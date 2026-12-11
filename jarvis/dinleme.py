"""Arkada dinleme: "Jarvis" deyince cevap, "Jarvis uyu / uyan", sürekli yerel yazıya dökme ve notlar.

Nasıl çalışır (arayüze ve .pyc modüllerine dokunmaz):
  1. install() mikrofon kuyruğunun önüne bir KAPI koyar (devices.Microphone sarılır). Ses ancak kapı AÇIKKEN Gemini'ye gider.
  2. Ayrı bir iş parçacığı kendi mikrofon akışıyla (uygulama uyurken de) dinler, konuşmayı parçalara böler ve
     YEREL Whisper (faster-whisper) ile yazıya döker. Ham ses saklanmaz; yalnızca yazı diske gider.
  3. Kapı kararını dinleme_cekirdek.Kapi verir: PASIF (cevap yok) / AKTIF (konuşma açık) / UYKU (yalnız "Jarvis uyan").
  4. Yazılar DATA_DIR/dinleme/kayit-GÜN.jsonl dosyasına eklenir; konuşma durunca ve kapanışta günlük not
     (DATA_DIR/dinleme/notlar/GÜN.md) yazılır; ayarlandıysa Obsidian kasasına (kasa/JARVIS/GÜN.md) da kopyalanır.
  5. Her hatada kapı AÇIK kalır: dinleme bozulursa JARVIS eskisi gibi çalışır.

faster-whisper kurulu değilse ya da dinleme kapatıldıysa (ayar.json: "aktif": false) hiçbir şey değişmez.
Notlar üzerinde işlem (arama, durdurma, Obsidian bağlama) eklentisi: jarvis/eklentiler/dinleme_notlari.py.
"""

from __future__ import annotations

import asyncio
import atexit
import datetime as dt
import json
import os
import queue as _queue
import sys
import threading
import time
from pathlib import Path
from typing import Any

from . import dinleme_cekirdek as C
from . import paths
from .log import log

KLASOR = paths.DATA_DIR / "dinleme"
AYAR = KLASOR / "ayar.json"
DURUM = KLASOR / "durum.json"
NOTLAR = KLASOR / "notlar"

VARSAYILAN: dict[str, Any] = {
    "aktif": True,            # false: dinleme hiç kurulmaz (açılışta okunur)
    "duraklat": False,        # true: yazıya dökme durur, kapı yine çalışır
    "model": "small",         # faster-whisper: tiny, base, small, medium
    "dil": "tr",              # "" = otomatik
    "aktif_sure": 45,         # son konuşmadan kaç saniye sonra tekrar PASIF
    "toplama_dk": 10,         # konuşma kaç dakika durunca not yazılsın
    "obsidian_klasor": "",    # Obsidian kasasının yolu; boşsa Obsidian'a yazılmaz
    "saklama_gun": 0,         # 0 = süresiz; N = N günden eski kayıt ve notlar silinir
    "kisayol": "ctrl+alt+j",  # bas-konuş: basılı tutunca kapı açılır, bırakınca kapanır ("" = kapalı)
}

D: "Dinleyici | None" = None


# ---- ayar ve dosyalar ---------------------------------------------------------------------------
def _atomik_yaz(yol: Path, metin: str) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_name(yol.name + ".tmp")
    gecici.write_text(metin, "utf-8", newline="\n")
    os.replace(gecici, yol)


def ayar_oku() -> dict[str, Any]:
    cfg = dict(VARSAYILAN)
    try:
        if AYAR.exists():
            ham = json.loads(AYAR.read_text("utf-8"))
            if isinstance(ham, dict):
                cfg.update({k: v for k, v in ham.items() if k in VARSAYILAN})
        else:
            _atomik_yaz(AYAR, json.dumps(cfg, ensure_ascii=False, indent=1))
    except (OSError, ValueError) as exc:
        log("dinleme ayarı okunamadı:", repr(exc)[:100])
    return cfg


def _gun(simdi: dt.datetime | None = None) -> str:
    return (simdi or dt.datetime.now()).strftime("%Y-%m-%d")


def kayitlari_oku(gun: str) -> list[dict[str, Any]]:
    yol = KLASOR / f"kayit-{gun}.jsonl"
    out: list[dict[str, Any]] = []
    try:
        for satir in yol.read_text("utf-8").splitlines():
            try:
                k = json.loads(satir)
            except ValueError:
                continue
            if isinstance(k, dict):
                out.append(k)
    except OSError:
        pass
    return out


# ---- kapı ---------------------------------------------------------------------------------------
class KapiliKuyruk:
    """asyncio.Queue gibi görünür (full / get_nowait / put_nowait); ses yalnızca kapı açıkken geçer."""

    def __init__(self, gercek: Any, d: "Dinleyici") -> None:
        self._q = gercek
        self._d = d

    def full(self) -> bool:
        return self._q.full()

    def get_nowait(self) -> Any:
        return self._q.get_nowait()

    def put_nowait(self, data: bytes) -> None:
        try:
            self._d.kuyruk_ses(data)
        except Exception:
            pass
        if self._d.kapi_acik():
            self._q.put_nowait(data)

    def __getattr__(self, ad: str) -> Any:
        return getattr(self._q, ad)


class KonusanSarmal:
    """Hoparlör nesnesi: Jarvis'in konuşma süresini izler (kendi sesini not almasın / kendini çağırmasın)."""

    def __init__(self, gercek: Any, d: "Dinleyici") -> None:
        object.__setattr__(self, "_s", gercek)
        object.__setattr__(self, "_d", d)

    def write(self, pcm: bytes) -> Any:
        try:
            self._d.model_konusuyor(len(pcm))
        except Exception:
            pass
        return self._s.write(pcm)

    def __getattr__(self, ad: str) -> Any:
        return getattr(self._s, ad)

    def __setattr__(self, ad: str, deger: Any) -> None:
        setattr(self._s, ad, deger)


# ---- dinleyici ----------------------------------------------------------------------------------
class Dinleyici:
    def __init__(self, cfg: dict[str, Any]) -> None:
        self.cfg = cfg
        self.kapi = C.Kapi(float(cfg.get("aktif_sure", 45)))
        self.kapi.duraklatildi = bool(cfg.get("duraklat"))
        self.parcalayici = C.Parcalayici()
        self.kilit = threading.RLock()
        self.hazir = False       # model yüklendi mi (değilse kapı hep açık)
        self.hata = ""
        self.kaynak = "yok"      # "kendi" (kendi akışı) | "kuyruk" (uygulamanın mikrofonundan)
        self.oynatiyor = False
        self.durdur = False
        self.konusma_bitis = 0.0
        self.loop: Any = None
        self.gercek: Any = None
        self.app: Any = None
        self.model: Any = None
        self._ham: _queue.Queue = _queue.Queue(maxsize=400)
        self._is: _queue.Queue = _queue.Queue()
        self._sonrasi: list[bytes] = []
        self._akis: Any = None
        self._kirli: set[str] = set()
        self._son_kayit = 0.0
        self._son_ayar_t = 0.0
        self._son_ayar_mtime = 0.0
        self._son_durum_t = 0.0
        self._son_metin = ""
        self.iplikler: list[threading.Thread] = []

    # -- kapı ------------------------------------------------------------------------------------
    def kapi_acik(self) -> bool:
        if not self.cfg.get("aktif", True) or not self.hazir or self.hata:
            return True  # dinleme çalışmıyorsa JARVIS eskisi gibi davranır
        if self.oynatiyor:
            return False
        return self.kapi.acik_mi(time.monotonic())

    def kuyruk_ses(self, data: bytes) -> None:
        if self.kaynak != "kendi":
            self._ham_ekle(data)

    def model_konusuyor(self, n_bayt: int, rate: int = 24000) -> None:
        simdi = time.monotonic()
        self.konusma_bitis = max(self.konusma_bitis, simdi) + n_bayt / 2.0 / rate
        self.kapi.model_konustu(simdi)

    def _ham_ekle(self, pcm: bytes) -> None:
        try:
            self._ham.put_nowait(bytes(pcm))
        except _queue.Full:
            pass

    # -- başlatma --------------------------------------------------------------------------------
    def baslat(self) -> None:
        for hedef, ad in ((self._ses_dongusu, "dinleme-ses"), (self._cevir_dongusu, "dinleme-yazi")):
            t = threading.Thread(target=hedef, name=ad, daemon=True)
            t.start()
            self.iplikler.append(t)
        self._akis_ac()
        if sys.platform == "win32" and str(self.cfg.get("kisayol") or "").strip():
            t = threading.Thread(target=self._kisayol_dongusu, name="dinleme-kisayol", daemon=True)
            t.start()
            self.iplikler.append(t)

    # -- bas-konuş kısayolu (Windows, ek paket gerekmez) -----------------------------------------
    def _kisayol_dongusu(self) -> None:
        try:
            import ctypes
            tuslar = C.kisayol_tuslari(str(self.cfg.get("kisayol")))
            if not tuslar:
                return
            durum = ctypes.windll.user32.GetAsyncKeyState
        except Exception as exc:
            log("dinleme: kısayol kurulamadı:", repr(exc)[:80])
            return
        basili = False
        while not self.durdur:
            try:
                simdi_basili = all(durum(k) & 0x8000 for k in tuslar)
            except Exception:
                return
            if simdi_basili and not basili:
                self._kisayol_bas()
            elif simdi_basili:
                self.kapi.zorla_ac(time.monotonic())
            elif basili:
                self.kapi.birak(time.monotonic(), 1.5)
            basili = simdi_basili
            time.sleep(0.05)

    def _kisayol_bas(self) -> None:
        self.kapi.zorla_ac(time.monotonic())
        with self.kilit:
            self._sonrasi.clear()  # tuşa basmadan önceki ortam sesi Gemini'ye gitmesin
        if self._uyuyor_mu():
            threading.Thread(target=self._uyan, args=(b"",), name="dinleme-uyan", daemon=True).start()

    def _akis_ac(self) -> None:
        try:
            import sounddevice as sd

            cihaz = None
            try:
                from .audio import devices

                cihaz = devices.selected_mic()
            except Exception:
                cihaz = None

            def cb(indata, _frames, _time, _status):
                self._ham_ekle(bytes(indata))

            kw: dict[str, Any] = {"samplerate": C.MIC_RATE, "channels": 1, "dtype": "int16", "blocksize": C.CHUNK, "callback": cb}
            if isinstance(cihaz, (int, str)) and cihaz != "":
                kw["device"] = cihaz
            self._akis = sd.InputStream(**kw)
            self._akis.start()
            self.kaynak = "kendi"
        except Exception as exc:
            self._akis = None
            self.kaynak = "kuyruk"
            log("dinleme: kendi mikrofon akışı açılamadı, uygulamanın mikrofonu kullanılacak:", repr(exc)[:120])

    # -- ses iş parçacığı ------------------------------------------------------------------------
    def _ses_dongusu(self) -> None:
        while not self.durdur:
            try:
                pcm = self._ham.get(timeout=0.5)
            except _queue.Empty:
                self._tick()
                continue
            try:
                simdi = time.monotonic()
                if simdi < self.konusma_bitis + 0.5:  # Jarvis konuşurken kendi sesini dinleme
                    self.parcalayici.sifirla()
                    continue
                with self.kilit:
                    self._sonrasi.append(pcm)
                    if len(self._sonrasi) > 400:
                        del self._sonrasi[:100]
                for parca in self.parcalayici.besle(pcm):
                    with self.kilit:
                        self._sonrasi.clear()
                    self._is.put((parca, dt.datetime.now()))
                self._tick()
            except Exception as exc:
                log("dinleme ses döngüsü:", repr(exc)[:120])

    def _tick(self) -> None:
        simdi = time.monotonic()
        if simdi - self._son_ayar_t > 3.0:
            self._son_ayar_t = simdi
            try:
                mt = AYAR.stat().st_mtime
            except OSError:
                mt = 0.0
            if mt != self._son_ayar_mtime:
                self._son_ayar_mtime = mt
                self.cfg = ayar_oku()
                self.kapi.aktif_sure = float(self.cfg.get("aktif_sure", 45))
                self.kapi.duraklatildi = bool(self.cfg.get("duraklat"))
        self.kapi.zaman_asimi(simdi)
        if self._kirli and self._son_kayit and simdi - self._son_kayit > float(self.cfg.get("toplama_dk", 10)) * 60.0:
            self.topla()
        if simdi - self._son_durum_t > 5.0:
            self._son_durum_t = simdi
            self._durum_yaz()

    # -- yazıya dökme iş parçacığı ---------------------------------------------------------------
    def _model_yukle(self) -> None:
        try:
            from faster_whisper import WhisperModel

            ad = str(self.cfg.get("model") or "small")
            self.model = WhisperModel(ad, device="cpu", compute_type="int8", download_root=str(KLASOR / "model"))
            self.hazir = True
            log(f"dinleme hazır: model {ad}, kaynak {self.kaynak}")
        except Exception as exc:
            self.hata = repr(exc)[:160]
            log("dinleme modeli yüklenemedi (kapı açık kalır):", self.hata)
        self._durum_yaz()

    def _cevir_dongusu(self) -> None:
        self._model_yukle()
        while not self.durdur:
            try:
                parca, zaman = self._is.get(timeout=0.5)
            except _queue.Empty:
                continue
            if not self.hazir:
                continue
            try:
                metin = self._yazi(parca)
                if not metin or C.halusinasyon_mu(metin):
                    continue
                self._isle(metin, parca, zaman)
            except Exception as exc:
                log("dinleme yazıya dökme:", repr(exc)[:120])

    def _yazi(self, pcm: bytes) -> str:
        import numpy as np

        a = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
        dil = str(self.cfg.get("dil") or "") or None
        parcalar, _ = self.model.transcribe(
            a, language=dil, beam_size=1, vad_filter=False, condition_on_previous_text=False,
            initial_prompt="Jarvis. Jarvis uyan. Jarvis uyu.",
        )
        return " ".join(p.text.strip() for p in parcalar).strip()

    def _isle(self, metin: str, parca: bytes, zaman: dt.datetime) -> None:
        simdi = time.monotonic()
        karar = self.kapi.konusma_bitti(metin, simdi)
        self._son_metin = metin
        if karar.yaz:
            self._kaydet(metin, zaman)
        if karar.eylem in ("duraklat", "devam"):
            self._ayar_yaz({"duraklat": karar.eylem == "duraklat"})
        elif karar.eylem == "uyudu":
            self._uyut()
        elif karar.eylem == "uyandi" or (karar.eylem == "cagri" and self._uyuyor_mu()):
            threading.Thread(target=self._uyan, args=(parca,), name="dinleme-uyan", daemon=True).start()
        elif karar.eylem == "cagri":
            self._ileri(parca)

    # -- uygulama ile ----------------------------------------------------------------------------
    def _uyuyor_mu(self) -> bool:
        try:
            return bool(self.app is not None and self.app.brain.asleep)
        except Exception:
            return False

    def _uyut(self) -> None:
        app = self.app
        if app is None:
            return
        try:
            app.hud.call("sleep", True)
        except Exception as exc:
            log("dinleme: arayüz uyku işareti:", repr(exc)[:80])
        try:
            app.brain.set_sleep(True)
        except Exception as exc:
            log("dinleme: uyutma başarısız:", repr(exc)[:80])

    def _uyan(self, parca: bytes) -> None:
        app = self.app
        if app is not None:
            try:
                app.phone_wake()
            except Exception as exc:
                log("dinleme: uyandırma başarısız:", repr(exc)[:80])
            for _ in range(20):
                if not self._uyuyor_mu():
                    break
                time.sleep(0.5)
            time.sleep(2.5)  # bağlantının yeniden kurulması için
        self._ileri(parca)

    def _ileri(self, parca: bytes) -> None:
        """Konuşma parçasını (ve sonrasında gelen sesi) sırayla Gemini'ye verir, sonra kapıyı açar."""
        loop, gercek = self.loop, self.gercek
        if loop is None or gercek is None:
            return
        self.oynatiyor = True

        async def oynat() -> None:
            try:
                with self.kilit:
                    ek = list(self._sonrasi)
                    self._sonrasi.clear()
                for c in C.parcala(parca) + ek:
                    await asyncio.wait_for(gercek.put(c), 3.0)
            except Exception as exc:
                log("dinleme: ses ileri verilemedi:", repr(exc)[:80])
            finally:
                self.oynatiyor = False

        try:
            asyncio.run_coroutine_threadsafe(oynat(), loop)
        except Exception as exc:
            self.oynatiyor = False
            log("dinleme: ileri verme planlanamadı:", repr(exc)[:80])

    # -- notlar ----------------------------------------------------------------------------------
    def _kaydet(self, metin: str, zaman: dt.datetime) -> None:
        gun = _gun(zaman)
        satir = {"t": zaman.strftime("%Y-%m-%dT%H:%M:%S"), "metin": metin, "durum": self.kapi.durum}
        try:
            KLASOR.mkdir(parents=True, exist_ok=True)
            with open(KLASOR / f"kayit-{gun}.jsonl", "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(satir, ensure_ascii=False) + "\n")
            self._kirli.add(gun)
            self._son_kayit = time.monotonic()
        except OSError as exc:
            log("dinleme: kayıt yazılamadı:", repr(exc)[:80])

    def topla(self) -> None:
        """Kirli günlerin notlarını yazar (konuşma durunca ve kapanışta)."""
        for gun in sorted(self._kirli):
            try:
                metin = C.satirlari_topla(gun, kayitlari_oku(gun))
                _atomik_yaz(NOTLAR / f"{gun}.md", metin)
                self._obsidian(gun, metin)
            except Exception as exc:
                log("dinleme: not yazılamadı:", repr(exc)[:100])
        self._kirli.clear()
        self._temizle()

    def _obsidian(self, gun: str, metin: str) -> None:
        kasa = str(self.cfg.get("obsidian_klasor") or "").strip()
        if not kasa:
            return
        yol = Path(kasa)
        if not yol.is_dir():
            log("dinleme: Obsidian klasörü yok, yazılmadı:", kasa[:80])
            return
        _atomik_yaz(yol / "JARVIS" / f"{gun}.md", metin)

    def _temizle(self) -> None:
        try:
            n = int(self.cfg.get("saklama_gun") or 0)
        except (TypeError, ValueError):
            n = 0
        if n <= 0:
            return
        sinir = (dt.datetime.now() - dt.timedelta(days=n)).strftime("%Y-%m-%d")
        for p in list(KLASOR.glob("kayit-*.jsonl")) + list(NOTLAR.glob("*.md")):
            gun = p.stem.replace("kayit-", "")
            if len(gun) == 10 and gun < sinir:
                try:
                    p.unlink()
                except OSError:
                    pass

    def _ayar_yaz(self, degisen: dict[str, Any]) -> None:
        try:
            cfg = ayar_oku()
            cfg.update(degisen)
            _atomik_yaz(AYAR, json.dumps(cfg, ensure_ascii=False, indent=1))
            self.cfg = cfg
            self.kapi.duraklatildi = bool(cfg.get("duraklat"))
        except OSError as exc:
            log("dinleme: ayar yazılamadı:", repr(exc)[:80])

    def _durum_yaz(self) -> None:
        try:
            _atomik_yaz(DURUM, json.dumps({
                "durum": self.kapi.durum, "hazir": self.hazir, "hata": self.hata, "kaynak": self.kaynak,
                "duraklatildi": self.kapi.duraklatildi, "model": self.cfg.get("model"),
                "guncelleme": dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
            }, ensure_ascii=False, indent=1))
        except OSError:
            pass

    def kapat(self) -> None:
        self.durdur = True
        try:
            if self._akis is not None:
                self._akis.stop()
                self._akis.close()
        except Exception:
            pass
        try:
            self.topla()
        except Exception:
            pass


# ---- kurulum ------------------------------------------------------------------------------------
def install() -> None:
    """__main__ tarafından uygulama içe aktarılmadan önce çağrılır. Hata verirse hiçbir şeyi değiştirmez."""
    global D
    try:
        cfg = ayar_oku()
        if not cfg.get("aktif", True):
            return
        try:
            import faster_whisper  # noqa: F401
        except ImportError:
            log("dinleme kapalı: faster-whisper kurulu değil (pip install faster-whisper)")
            return
        from .audio import devices

        d = Dinleyici(cfg)
        asil_mik = devices.Microphone
        asil_hop = devices.Speaker

        def Microphone(*a: Any, **k: Any) -> Any:
            a = list(a)
            if "queue" in k:
                gercek = k["queue"]
                k["queue"] = KapiliKuyruk(gercek, d)
            elif len(a) >= 2:
                gercek = a[1]
                a[1] = KapiliKuyruk(gercek, d)
            else:
                return asil_mik(*a, **k)
            d.gercek = gercek
            d.loop = k.get("loop") if "loop" in k else (a[0] if a else None)
            return asil_mik(*a, **k)

        def Speaker(*a: Any, **k: Any) -> Any:
            return KonusanSarmal(asil_hop(*a, **k), d)

        devices.Microphone = Microphone
        devices.Speaker = Speaker
        D = d
        atexit.register(d.kapat)
        d.baslat()
    except Exception as exc:
        log("dinleme kurulamadı (JARVIS eskisi gibi çalışır):", repr(exc)[:160])


def app_baglan(modul: Any) -> None:
    """Uyutma/uyandırma için App örneğini yakalar (uygulama modülü içe aktarıldıktan sonra çağrılır)."""
    try:
        if D is None or modul is None:
            return
        cls = getattr(modul, "App", None)
        if cls is None:
            return
        asil = cls.__init__

        def init(self: Any, *a: Any, **k: Any) -> None:
            asil(self, *a, **k)
            if D is not None:
                D.app = self

        cls.__init__ = init
    except Exception as exc:
        log("dinleme: uygulama bağlanamadı:", repr(exc)[:100])
