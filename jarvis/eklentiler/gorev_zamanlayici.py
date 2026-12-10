"""Zamanlı görev ve tekrarlı rutin zamanlayıcısı: bir kez, haftalık, aylık, her N dakikada, açılışta ve boşta kalınca bildirim ya da arka plan görevi bırakır (S069).

Uyarlama: FatihMakes/Mark-LVIII actions/routines.py, core/routines/engine.py, core/routines/rules.py (CC BY-NC 4.0); değişiklikler: PyQt6, LLM ajanı ve bulut gövdesi çıkarıldı; kurallar stdlib ile yeniden yazıldı, durum DATA_DIR/zamanlayici altında JSON, bildirim toast + kart + bekleyen_bildirimler.jsonl kuyruğu, komut çalıştırma eylemi bilerek yok.

Dürüst not: eklenti asistanı kendiliğinden SESLİ konuşturamaz (çekirdekte böyle bir kanca yok). Zamanı gelen rutin Windows bildirimi, ekran kartı ve kuyruk olarak bırakılır; model bu eklentiyi (ya da kardeşlerini) bir sonraki çağırışında kuyruğu söyler.
"""

from __future__ import annotations

import calendar
import datetime as dt
import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

PLUGIN = {
    "name": "gorev_zamanlayici",
    "description": (
        "Zamanlı ve tekrarlı rutinler kurar; zamanı gelince bildirim verir ya da arka plan görevi başlatır. "
        "islem=ekle: tur=bir_kez (tarih_saat ya da dakika_sonra), haftalik (gunler + saat), aylik (ay_gunu + saat, 31 ay sonu demektir), "
        "her_n_dakika (aralik_dakika), acilista (asistan açılınca), sessizlikten_sonra (bosta_dakika kadar klavye/fare durgunsa, yalnız Windows). "
        "eylem=bildir (metin) ya da gorev_baslat (adimlar ile arka plan görevi kuyruğa bırakır). "
        "islem=listele, sil, duraklat, devam (id ya da ad ile). islem=sessiz_saatler_ayarla (baslangic ve bitis saat; ikisi boşsa kapatır): bu aralıkta rutinler ertelenir, belirli saate kurulan bir_kez rutin istisnadır. "
        "islem=simdi_kontrol zamanı gelenleri hemen işler. "
        "Örnekler: 'her gün sabah 9da su iç diye hatırlat', 'hafta içi 18:00 mola bildirimi', 'ayın son günü 17:00 rapor hatırlat', '45 dakika sonra beni uyar', 'bilgisayarda 20 dakika boşta kalırsam haber ver'. "
        "Komut çalıştırma yoktur. Asistan kendiliğinden sesli konuşamaz: bildirim ekranda ve kuyrukta görünür, sonraki çağrıda sesli söylenir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["ekle", "listele", "sil", "duraklat", "devam", "sessiz_saatler_ayarla", "simdi_kontrol"], "description": "Yapılacak işlem."},
            "ad": {"type": "string", "description": "Rutinin kısa adı (ekle için; sil/duraklat/devam için de aranabilir)."},
            "tur": {"type": "string", "enum": ["bir_kez", "haftalik", "aylik", "her_n_dakika", "acilista", "sessizlikten_sonra"], "description": "Rutin türü."},
            "eylem": {"type": "string", "enum": ["bildir", "gorev_baslat"], "description": "Zamanı gelince ne olsun. Varsayılan bildir."},
            "metin": {"type": "string", "description": "Bildirim metni. Boşsa ad kullanılır."},
            "tarih_saat": {"type": "string", "description": "bir_kez için yerel zaman: 2026-12-11 09:30, 11.12.2026 09:30, 'yarin 09:30' ya da 'bugun 18:00'."},
            "dakika_sonra": {"type": "number", "description": "bir_kez için şu andan kaç dakika sonra."},
            "gunler": {"type": "string", "description": "haftalik için günler: 'pazartesi,carsamba', '1,3,5' (1 pazartesi), 'hafta_ici', 'hafta_sonu', 'her_gun'."},
            "saat": {"type": "string", "description": "haftalik ve aylik için saat, SS:DD (örn 08:30)."},
            "ay_gunu": {"type": "number", "description": "aylik için ayın günü 1-31; 31 ayın son günü demektir (şubatta 28 ya da 29)."},
            "aralik_dakika": {"type": "number", "description": "her_n_dakika için dakika aralığı."},
            "bosta_dakika": {"type": "number", "description": "sessizlikten_sonra için kaç dakika klavye ve fare durgun kalınca."},
            "id": {"type": "string", "description": "Rutin numarası (örn r3)."},
            "baslangic": {"type": "string", "description": "Sessiz saatlerin başlangıcı SS:DD (örn 23:00)."},
            "bitis": {"type": "string", "description": "Sessiz saatlerin bitişi SS:DD (örn 07:00)."},
            "adimlar": {
                "type": "array",
                "description": "eylem=gorev_baslat için adımlar. tur=web_oku (url), dosya_ara (klasor, ad ve/veya icerik), bekle (saniye).",
                "items": {
                    "type": "object",
                    "properties": {
                        "tur": {"type": "string", "enum": ["web_oku", "dosya_ara", "bekle"], "description": "Adım türü."},
                        "url": {"type": "string", "description": "web_oku için adres."},
                        "klasor": {"type": "string", "description": "dosya_ara için klasör."},
                        "ad": {"type": "string", "description": "dosya_ara için dosya adında geçen metin."},
                        "icerik": {"type": "string", "description": "dosya_ara için dosya içinde geçen metin."},
                        "saniye": {"type": "number", "description": "bekle için saniye."},
                    },
                },
            },
        },
        "required": ["islem"],
    },
}

KONTROL_ARALIGI = 20.0
MAX_RUTIN = 50
ADIM_TURLERI = ("web_oku", "dosya_ara", "bekle")
_KILIT = threading.RLock()
_BOSTA_TETIK: set = set()
_ACILIS_BEKLEYEN: set = set()
_IS_THREAD = None
GUNLER = {
    "pazartesi": 1, "pzt": 1, "sali": 2, "sal": 2, "carsamba": 3, "car": 3, "persembe": 4, "per": 4,
    "cuma": 5, "cum": 5, "cumartesi": 6, "cmt": 6, "pazar": 7, "paz": 7,
}
GUN_ISIMLERI = {1: "pazartesi", 2: "salı", 3: "çarşamba", 4: "perşembe", 5: "cuma", 6: "cumartesi", 7: "pazar"}
TUR_ISIMLERI = {"bir_kez": "bir kez", "haftalik": "haftalık", "aylik": "aylık", "her_n_dakika": "her N dakikada", "acilista": "açılışta", "sessizlikten_sonra": "boşta kalınca"}


# ---- saf yardımcılar (platformdan bağımsız, test edilir) ---------------------------------------------
def _ascii(metin) -> str:
    s = str(metin or "").strip().lower().replace("̇", "")
    for a, b in (("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c"), ("â", "a"), ("î", "i"), ("û", "u")):
        s = s.replace(a, b)
    return s


def saat_ayristir(deger) -> tuple:
    metin = str(deger or "").strip().replace(".", ":")
    m = re.fullmatch(r"(\d{1,2})(?::(\d{1,2}))?", metin)
    if not m:
        raise ValueError(f"'{deger}' saat olarak anlaşılamadı, SS:DD biçiminde söyleyin")
    sa, dk = int(m.group(1)), int(m.group(2) or 0)
    if not (0 <= sa <= 23 and 0 <= dk <= 59):
        raise ValueError(f"'{deger}' geçerli bir saat değil")
    return sa, dk


def gunleri_ayristir(deger) -> list:
    if deger in (None, "", []):
        return [1, 2, 3, 4, 5, 6, 7]
    parcalar = deger if isinstance(deger, (list, tuple)) else re.split(r"[\s,;/]+", str(deger))
    gunler = set()
    for parca in parcalar:
        p = _ascii(parca).replace(" ", "")
        if not p:
            continue
        if p in ("hafta_ici", "haftaici"):
            gunler.update([1, 2, 3, 4, 5])
        elif p in ("hafta_sonu", "haftasonu"):
            gunler.update([6, 7])
        elif p in ("her_gun", "hergun", "gunluk", "hepsi"):
            gunler.update([1, 2, 3, 4, 5, 6, 7])
        elif p.isdigit() and 1 <= int(p) <= 7:
            gunler.add(int(p))
        elif p in GUNLER:
            gunler.add(GUNLER[p])
        elif p.rstrip("s") in GUNLER:
            gunler.add(GUNLER[p.rstrip("s")])
        else:
            raise ValueError(f"'{parca}' gün olarak anlaşılamadı")
    if not gunler:
        raise ValueError("Gün belirtilmedi")
    return sorted(gunler)


def zaman_ayristir(deger, simdi: dt.datetime):
    """'2026-12-11 09:30', '11.12.2026 09:30', 'yarin 09:30', 'bugun 18:00' -> datetime."""
    metin = str(deger or "").strip()
    if not metin:
        raise ValueError("Tarih ve saat verilmedi")
    kucuk = _ascii(metin)
    m = re.fullmatch(r"(bugun|yarin|obur gun)\s+(\d{1,2}[:.]\d{1,2})", kucuk)
    if m:
        sa, dk = saat_ayristir(m.group(2))
        ek = {"bugun": 0, "yarin": 1, "obur gun": 2}[m.group(1)]
        return (simdi + dt.timedelta(days=ek)).replace(hour=sa, minute=dk, second=0, microsecond=0)
    for bicim in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%d.%m.%Y %H:%M", "%d.%m.%Y %H.%M", "%d/%m/%Y %H:%M"):
        try:
            return dt.datetime.strptime(metin, bicim)
        except ValueError:
            continue
    raise ValueError(f"'{deger}' tarih ve saat olarak anlaşılamadı")


def _dt(deger):
    try:
        return dt.datetime.fromisoformat(str(deger)) if deger else None
    except ValueError:
        return None


def _iso(zaman) -> str:
    return zaman.replace(microsecond=0).isoformat() if zaman else ""


def sonraki_calisma(rutin: dict, sonra: dt.datetime):
    """`sonra` anından KESİNLİKLE sonraki ilk çalışma zamanı; olay tabanlı türlerde ve bitmiş bir_kez'de None."""
    tur = rutin.get("tur")
    ayar = rutin.get("ayar") or {}
    if tur == "bir_kez":
        at = _dt(ayar.get("tarih_saat"))
        return at if at and at > sonra else None
    if tur == "haftalik":
        sa, dk = saat_ayristir(ayar.get("saat"))
        gunler = set(ayar.get("gunler") or [1, 2, 3, 4, 5, 6, 7])
        for i in range(8):
            aday = (sonra + dt.timedelta(days=i)).replace(hour=sa, minute=dk, second=0, microsecond=0)
            if aday > sonra and aday.isoweekday() in gunler:
                return aday
        return None
    if tur == "aylik":
        sa, dk = saat_ayristir(ayar.get("saat"))
        istenen = int(ayar.get("ay_gunu") or 1)
        yil, ay = sonra.year, sonra.month
        for _ in range(14):
            gun = min(istenen, calendar.monthrange(yil, ay)[1])
            aday = dt.datetime(yil, ay, gun, sa, dk)
            if aday > sonra:
                return aday
            yil, ay = (yil + 1, 1) if ay == 12 else (yil, ay + 1)
        return None
    if tur == "her_n_dakika":
        return (sonra + dt.timedelta(minutes=max(1, int(ayar.get("aralik_dakika") or 1)))).replace(microsecond=0)
    return None


def sessiz_mi(simdi: dt.datetime, sessiz) -> bool:
    if not isinstance(sessiz, dict) or not sessiz.get("baslangic") or not sessiz.get("bitis"):
        return False
    try:
        b = saat_ayristir(sessiz["baslangic"])
        e = saat_ayristir(sessiz["bitis"])
    except ValueError:
        return False
    t = (simdi.hour, simdi.minute)
    if b == e:
        return False
    return (b <= t < e) if b < e else (t >= b or t < e)


# ---- dosya, kuyruk, bildirim ------------------------------------------------------------------------
def _veri_dizini() -> Path:
    try:
        from jarvis import paths

        return Path(paths.DATA_DIR)
    except Exception:
        return Path(os.environ.get("JARVIS_DATA_DIR") or (Path.home() / ".jarvis_veri"))


def _log(*parca) -> None:
    try:
        from jarvis.log import log

        log("gorev_zamanlayici:", *parca)
    except Exception:
        pass


def _atomik_yaz(yol: Path, metin: str) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_name(yol.name + ".tmp")
    gecici.write_text(metin, encoding="utf-8", newline="\n")
    os.replace(gecici, yol)


class _DosyaKilidi:
    """Üç eklentinin ortak kuyruk dosyasına aynı anda yazmasını önleyen basit kilit dosyası."""

    def __init__(self, yol: Path) -> None:
        self.yol = yol.with_name(yol.name + ".lock")
        self.fd = None

    def __enter__(self):
        bitis = time.time() + 3.0
        self.yol.parent.mkdir(parents=True, exist_ok=True)
        while True:
            try:
                self.fd = os.open(str(self.yol), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                return self
            except FileExistsError:
                try:
                    if time.time() - self.yol.stat().st_mtime > 10:
                        os.remove(self.yol)
                        continue
                except OSError:
                    pass
                if time.time() > bitis:
                    return self
                time.sleep(0.05)
            except OSError:
                return self

    def __exit__(self, *a):
        try:
            if self.fd is not None:
                os.close(self.fd)
                os.remove(self.yol)
        except OSError:
            pass


def _kuyruk_yolu() -> Path:
    return _veri_dizini() / "bekleyen_bildirimler.jsonl"


def kuyruga_ekle(kaynak: str, metin: str) -> None:
    yol = _kuyruk_yolu()
    satir = json.dumps({"zaman": _iso(dt.datetime.now()), "kaynak": kaynak, "metin": str(metin)[:600], "okundu": False}, ensure_ascii=False)
    with _DosyaKilidi(yol):
        yol.parent.mkdir(parents=True, exist_ok=True)
        with yol.open("a", encoding="utf-8", newline="\n") as f:
            f.write(satir + "\n")


def kuyruktan_oku(sinir: int = 5, isaretle: bool = True) -> tuple:
    """Okunmamış bildirimlerin ilk `sinir` tanesini döndürür ve okundu yapar. (liste, kalan_sayi)"""
    yol = _kuyruk_yolu()
    if not yol.exists():
        return [], 0
    with _DosyaKilidi(yol):
        kayitlar = []
        for satir in yol.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                k = json.loads(satir)
                if isinstance(k, dict):
                    kayitlar.append(k)
            except ValueError:
                continue
        okunmamis = [k for k in kayitlar if not k.get("okundu")]
        secilen = okunmamis[:sinir]
        if isaretle and secilen:
            for k in secilen:
                k["okundu"] = True
        if isaretle:
            _atomik_yaz(yol, "".join(json.dumps(k, ensure_ascii=False) + "\n" for k in kayitlar[-100:]))
        return secilen, len(okunmamis) - len(secilen)


def kuyruk_ozeti() -> str:
    try:
        liste, kalan = kuyruktan_oku(5, True)
    except Exception:
        return ""
    if not liste:
        return ""
    parca = [f"{k.get('kaynak', '')}: {k.get('metin', '')}" for k in liste]
    ek = f" Ayrıca {kalan} bildirim daha bekliyor." if kalan else ""
    return "Bekleyen bildirimler var, önce bunları söyle. " + " ".join(parca) + ek + " "


_TOAST_PS = (
    "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null;"
    "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] | Out-Null;"
    "$x = New-Object Windows.Data.Xml.Dom.XmlDocument;"
    "$x.LoadXml('<toast><visual><binding template=\"ToastGeneric\"><text id=\"1\"></text><text id=\"2\"></text></binding></visual></toast>');"
    "$t = $x.GetElementsByTagName('text');"
    "$t.Item(0).InnerText = $env:JARVIS_TOAST_BASLIK; $t.Item(1).InnerText = $env:JARVIS_TOAST_METIN;"
    "$n = New-Object Windows.UI.Notifications.ToastNotification $x;"
    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show($n)"
)


def _toast(baslik: str, metin: str) -> bool:
    """Windows toast (BurntToast'sız, Windows.UI.Notifications). Başlatıldı mı döner; gerçekten görüldüğü doğrulanamaz."""
    if sys.platform != "win32":
        return False
    try:
        env = dict(os.environ, JARVIS_TOAST_BASLIK=str(baslik)[:100], JARVIS_TOAST_METIN=str(metin)[:300])
        subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-WindowStyle", "Hidden", "-Command", _TOAST_PS],
            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000,
        )
        return True
    except Exception as exc:
        _log("toast", repr(exc))
        return False


def _kart(baslik: str, metin: str) -> bool:
    try:
        from jarvis import cards

        cards.present(baslik, [{"title": baslik, "body": metin, "badge": "BİLDİRİM"}])
        return True
    except Exception as exc:
        _log("kart", repr(exc))
        return False


def bildir(baslik: str, metin: str) -> None:
    """Kuyruk her zaman yazılır; toast ve kart en iyi çabayla."""
    try:
        kuyruga_ekle("zamanlayici", f"{baslik}: {metin}" if baslik and baslik != metin else metin)
    except Exception as exc:
        _log("kuyruk", repr(exc))
    _toast(baslik or "JARVIS", metin)
    _kart(baslik or "JARVIS", metin)


def _bosta_saniye():
    """Klavye/fare kaç saniyedir durgun (yalnız Windows, GetLastInputInfo). Okunamazsa None."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class _Son(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        bilgi = _Son(ctypes.sizeof(_Son), 0)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(bilgi)):
            return None
        simdi = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return ((simdi - bilgi.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return None


# ---- durum dosyası ----------------------------------------------------------------------------------
def _durum_yolu() -> Path:
    return _veri_dizini() / "zamanlayici" / "rutinler.json"


def _yukle() -> dict:
    bos = {"surum": 1, "sayac": 0, "rutinler": [], "sessiz": None}
    try:
        d = json.loads(_durum_yolu().read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("rutinler"), list):
            for k, v in bos.items():
                d.setdefault(k, v)
            return d
    except (OSError, ValueError):
        pass
    return bos


def _kaydet(d: dict) -> None:
    _atomik_yaz(_durum_yolu(), json.dumps(d, ensure_ascii=False, indent=1))


def _bul(d: dict, p: dict):
    rid = str(p.get("id") or "").strip().lower()
    ad = _ascii(p.get("ad"))
    if rid:
        return [r for r in d["rutinler"] if r["id"] == rid]
    if ad:
        tam = [r for r in d["rutinler"] if _ascii(r.get("ad")) == ad]
        return tam or [r for r in d["rutinler"] if ad in _ascii(r.get("ad"))]
    return []


# ---- eylemler ---------------------------------------------------------------------------------------
def _gorev_birak(r: dict) -> bool:
    """arka_plan_gorevleri'nin yoklayacağı kuyruk klasörüne iş dosyası bırakır."""
    adimlar = r.get("adimlar") or []
    if not adimlar:
        return False
    klasor = _veri_dizini() / "gorev_kuyrugu"
    dosya = klasor / f"zamanlayici_{r['id']}_{int(time.time() * 1000)}.json"
    _atomik_yaz(dosya, json.dumps({"kaynak": "zamanlayici", "ad": r.get("ad") or "zamanli_gorev", "adimlar": adimlar, "zaman": _iso(dt.datetime.now())}, ensure_ascii=False))
    return True


def _calistir(r: dict, gecikme_sn: float) -> str:
    ad = r.get("ad") or r["id"]
    metin = r.get("metin") or ad
    gec = f" (yaklaşık {int(gecikme_sn // 60)} dakika gecikmeyle)" if gecikme_sn > 300 else ""
    if r.get("eylem") == "gorev_baslat":
        if _gorev_birak(r):
            bildir(ad, f"Zamanlı görev başlatılmak üzere kuyruğa bırakıldı{gec}. Arka plan görevleri eklentisi sürüyorsa kendiliğinden başlar.")
            return f"{ad}: görev kuyruğa bırakıldı"
        bildir(ad, f"Görev adımı olmadığı için başlatılamadı{gec}.")
        return f"{ad}: adım yok"
    bildir(ad, f"{metin}{gec}")
    return f"{ad}: bildirildi"


def kontrol_et(simdi=None, bosta=None, acilis: bool = False) -> list:
    """Zamanı gelen rutinleri işler; işlenenlerin kısa özetlerini döndürür."""
    simdi = simdi or dt.datetime.now()
    islenen = []
    with _KILIT:
        d = _yukle()
        if acilis:
            _ACILIS_BEKLEYEN.update(r["id"] for r in d["rutinler"] if r.get("tur") == "acilista" and r.get("durum") == "aktif")
        if bosta is None:
            bosta = _bosta_saniye()
        if bosta is not None and bosta < 60:
            _BOSTA_TETIK.clear()
        sessiz = sessiz_mi(simdi, d.get("sessiz"))
        degisti = False
        for r in d["rutinler"]:
            if r.get("durum") != "aktif":
                continue
            tur = r.get("tur")
            gecikme = 0.0
            vakit = False
            if tur in ("bir_kez", "haftalik", "aylik", "her_n_dakika"):
                sn = _dt(r.get("sonraki"))
                if sn and sn <= simdi:
                    vakit, gecikme = True, (simdi - sn).total_seconds()
            elif tur == "acilista":
                vakit = r["id"] in _ACILIS_BEKLEYEN
            elif tur == "sessizlikten_sonra":
                esik = float((r.get("ayar") or {}).get("bosta_dakika") or 0) * 60
                vakit = bosta is not None and esik > 0 and bosta >= esik and r["id"] not in _BOSTA_TETIK
            if not vakit:
                continue
            if sessiz and tur != "bir_kez":
                continue  # sessiz saatte ertelenir, bitince çalışır
            islenen.append(_calistir(r, gecikme))
            r["son_calisma"] = _iso(simdi)
            r["calisma_sayisi"] = int(r.get("calisma_sayisi") or 0) + 1
            if tur == "bir_kez":
                r["durum"], r["sonraki"] = "bitti", ""
            elif tur == "acilista":
                _ACILIS_BEKLEYEN.discard(r["id"])
            elif tur == "sessizlikten_sonra":
                _BOSTA_TETIK.add(r["id"])
            else:
                r["sonraki"] = _iso(sonraki_calisma(r, simdi))
            degisti = True
        if degisti:
            _kaydet(d)
    return islenen


def _dongu(acilis: bool) -> None:
    ilk = acilis
    while True:
        try:
            kontrol_et(acilis=ilk)
        except Exception as exc:
            _log("dongu", repr(exc))
        ilk = False
        time.sleep(KONTROL_ARALIGI)


def _is_parcacigini_baslat(acilis: bool = False) -> None:
    global _IS_THREAD
    if os.environ.get("JARVIS_ARKA_PLAN") == "0":
        return
    with _KILIT:
        if _IS_THREAD is not None and _IS_THREAD.is_alive():
            return
        _IS_THREAD = threading.Thread(target=_dongu, args=(acilis,), name="gorev-zamanlayici", daemon=True)
        _IS_THREAD.start()


# ---- işlemler ---------------------------------------------------------------------------------------
def _adimlari_dogrula(adimlar) -> list:
    if not isinstance(adimlar, list) or not adimlar:
        raise ValueError("gorev_baslat için en az bir adım gerekir")
    temiz = []
    for a in adimlar[:20]:
        if not isinstance(a, dict) or str(a.get("tur") or "").strip().lower() not in ADIM_TURLERI:
            raise ValueError("Adım türü web_oku, dosya_ara ya da bekle olmalı; komut çalıştırma yoktur")
        temiz.append({k: v for k, v in a.items() if isinstance(v, (str, int, float)) and v != ""})
    return temiz


def _ekle(p: dict) -> str:
    tur = _ascii(p.get("tur")).replace(" ", "_")
    if tur not in TUR_ISIMLERI:
        return "Yapılamadı: rutin türü belirtilmedi ya da geçersiz (bir_kez, haftalik, aylik, her_n_dakika, acilista, sessizlikten_sonra)."
    eylem = _ascii(p.get("eylem")) or "bildir"
    if eylem not in ("bildir", "gorev_baslat"):
        return "Yapılamadı: eylem yalnız bildir ya da gorev_baslat olabilir; komut çalıştırma yoktur."
    ad = str(p.get("ad") or "").strip()[:60]
    metin = str(p.get("metin") or "").strip()[:300]
    if not ad:
        ad = (metin[:40] or TUR_ISIMLERI[tur] + " rutin")
    simdi = dt.datetime.now().replace(microsecond=0)
    ayar: dict = {}
    if tur == "bir_kez":
        if p.get("tarih_saat"):
            at = zaman_ayristir(p["tarih_saat"], simdi)
        elif p.get("dakika_sonra") not in (None, ""):
            at = simdi + dt.timedelta(minutes=float(p["dakika_sonra"]))
        else:
            return "Yapılamadı: bir_kez için tarih_saat ya da dakika_sonra gerekir."
        if at <= simdi:
            return "Yapılamadı: verilen zaman geçmişte kaldı."
        ayar["tarih_saat"] = _iso(at)
    elif tur == "haftalik":
        ayar["saat"] = "%02d:%02d" % saat_ayristir(p.get("saat"))
        ayar["gunler"] = gunleri_ayristir(p.get("gunler"))
    elif tur == "aylik":
        gun = int(float(p.get("ay_gunu") or 0))
        if not 1 <= gun <= 31:
            return "Yapılamadı: ay_gunu 1 ile 31 arasında olmalı."
        ayar["saat"] = "%02d:%02d" % saat_ayristir(p.get("saat"))
        ayar["ay_gunu"] = gun
    elif tur == "her_n_dakika":
        n = int(float(p.get("aralik_dakika") or 0))
        if n < 1:
            return "Yapılamadı: aralik_dakika en az 1 olmalı."
        ayar["aralik_dakika"] = n
    elif tur == "sessizlikten_sonra":
        n = float(p.get("bosta_dakika") or 0)
        if n <= 0:
            return "Yapılamadı: bosta_dakika verilmedi."
        if _bosta_saniye() is None:
            return "Yapılamadı: boşta kalma süresi bu makinede okunamıyor, bu rutin türü yalnız Windows'ta çalışır."
        ayar["bosta_dakika"] = n
    adimlar = []
    if eylem == "gorev_baslat":
        adimlar = _adimlari_dogrula(p.get("adimlar"))
    with _KILIT:
        d = _yukle()
        if len([r for r in d["rutinler"] if r.get("durum") != "bitti"]) >= MAX_RUTIN:
            return f"Yapılamadı: en fazla {MAX_RUTIN} etkin rutin tutulur, önce bazılarını silin."
        d["sayac"] = int(d.get("sayac") or 0) + 1
        r = {"id": f"r{d['sayac']}", "ad": ad, "tur": tur, "eylem": eylem, "metin": metin, "ayar": ayar, "adimlar": adimlar,
             "durum": "aktif", "olusturma": _iso(simdi), "son_calisma": "", "calisma_sayisi": 0, "sonraki": ""}
        sn = sonraki_calisma(r, simdi)
        r["sonraki"] = _iso(sn)
        if tur in ("bir_kez", "haftalik", "aylik", "her_n_dakika") and sn is None:
            return "Yapılamadı: bu kural için sonraki çalışma zamanı hesaplanamadı."
        d["rutinler"].append(r)
        _kaydet(d)
    _is_parcacigini_baslat(False)
    return f"Tamamlandı: '{ad}' ({r['id']}) kuruldu. {_tarif(r)}"


def _tarif(r: dict) -> str:
    ayar = r.get("ayar") or {}
    tur = r.get("tur")
    sn = _dt(r.get("sonraki"))
    ne = "Sonraki çalışma " + sn.strftime("%d.%m.%Y %H:%M") + "." if sn else ""
    if tur == "haftalik":
        return f"Her {', '.join(GUN_ISIMLERI[g] for g in ayar.get('gunler', []))} saat {ayar.get('saat')}. {ne}"
    if tur == "aylik":
        gun = "ayın son günü" if int(ayar.get("ay_gunu") or 0) == 31 else f"ayın {ayar.get('ay_gunu')}. günü"
        return f"Her {gun} saat {ayar.get('saat')}. {ne}"
    if tur == "her_n_dakika":
        return f"Her {ayar.get('aralik_dakika')} dakikada bir. {ne}"
    if tur == "acilista":
        return "Asistan her açıldığında çalışır."
    if tur == "sessizlikten_sonra":
        return f"Klavye ve fare {int(ayar.get('bosta_dakika') or 0)} dakika durgun kalınca çalışır."
    return ne


def _listele() -> str:
    with _KILIT:
        d = _yukle()
    rutinler = d["rutinler"]
    sessiz = d.get("sessiz")
    ek = f" Sessiz saatler {sessiz['baslangic']} ile {sessiz['bitis']} arası." if isinstance(sessiz, dict) and sessiz.get("baslangic") else ""
    if not rutinler:
        return "Kayıtlı rutin yok." + ek
    parca = []
    for r in rutinler:
        durum = {"aktif": "etkin", "duraklatildi": "duraklatılmış", "bitti": "bitmiş"}.get(r.get("durum"), r.get("durum"))
        parca.append(f"{r['id']}, {r.get('ad')}, {TUR_ISIMLERI.get(r.get('tur'), r.get('tur'))}, {durum}. {_tarif(r)}")
    return f"{len(rutinler)} rutin var. " + " ".join(parca) + ek


def _durum_degistir(p: dict, islem: str) -> str:
    with _KILIT:
        d = _yukle()
        bulunan = _bul(d, p)
        if not bulunan:
            return "Yapılamadı: bu id ya da adla rutin bulunamadı."
        if len(bulunan) > 1 and islem != "sil":
            return "Yapılamadı: birden çok rutin eşleşti, id ile söyleyin: " + ", ".join(r["id"] for r in bulunan) + "."
        if islem == "sil":
            ids = {r["id"] for r in bulunan}
            d["rutinler"] = [r for r in d["rutinler"] if r["id"] not in ids]
            _kaydet(d)
            return f"Tamamlandı: {len(ids)} rutin silindi."
        r = bulunan[0]
        if islem == "duraklat":
            r["durum"] = "duraklatildi"
        else:
            if r.get("durum") == "bitti":
                return "Yapılamadı: bu bir kerelik rutin zaten çalışıp bitti."
            r["durum"] = "aktif"
            if r.get("tur") in ("haftalik", "aylik", "her_n_dakika"):
                r["sonraki"] = _iso(sonraki_calisma(r, dt.datetime.now()))
            elif r.get("tur") == "bir_kez" and sonraki_calisma(r, dt.datetime.now()) is None:
                r["durum"] = "bitti"
                _kaydet(d)
                return "Yapılamadı: zamanı geçmiş, rutin bitmiş sayıldı."
        _kaydet(d)
        return f"Tamamlandı: '{r.get('ad')}' {'duraklatıldı' if islem == 'duraklat' else 'yeniden etkin'}."


def _sessiz_ayarla(p: dict) -> str:
    b, e = str(p.get("baslangic") or "").strip(), str(p.get("bitis") or "").strip()
    with _KILIT:
        d = _yukle()
        if not b and not e:
            d["sessiz"] = None
            _kaydet(d)
            return "Tamamlandı: sessiz saatler kapatıldı."
        if not (b and e):
            return "Yapılamadı: başlangıç ve bitiş birlikte verilmeli."
        d["sessiz"] = {"baslangic": "%02d:%02d" % saat_ayristir(b), "bitis": "%02d:%02d" % saat_ayristir(e)}
        _kaydet(d)
    return f"Tamamlandı: {d['sessiz']['baslangic']} ile {d['sessiz']['bitis']} arası rutinler ertelenir; belirli saate kurulan bir kerelik rutinler istisnadır."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = _ascii(p.get("islem"))
        onek = kuyruk_ozeti()
        if islem == "ekle":
            sonuc = _ekle(p)
        elif islem == "listele":
            sonuc = _listele()
        elif islem in ("sil", "duraklat", "devam"):
            sonuc = _durum_degistir(p, islem)
        elif islem == "sessiz_saatler_ayarla":
            sonuc = _sessiz_ayarla(p)
        elif islem == "simdi_kontrol":
            liste = kontrol_et()
            sonuc = ("Tamamlandı: " + "; ".join(liste) + ". Bildirimler ekrana ve kuyruğa bırakıldı.") if liste else "Tamamlandı: zamanı gelen rutin yok."
        else:
            sonuc = "Geçerli bir işlem belirlenemedi. İşlemler: ekle, listele, sil, duraklat, devam, sessiz_saatler_ayarla, simdi_kontrol."
        return onek + sonuc
    except ValueError as exc:
        return f"Yapılamadı: {exc}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."


def _oto_baslat() -> None:
    """Açılışta kayıtlı etkin rutin varsa zamanlayıcıyı sürdür (yeniden başlatma sonrası devam)."""
    try:
        if os.environ.get("JARVIS_ARKA_PLAN") == "0":
            return
        if any(r.get("durum") == "aktif" for r in _yukle()["rutinler"]):
            _is_parcacigini_baslat(True)
    except Exception:
        pass


_oto_baslat()
