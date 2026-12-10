"""Steam ve Epic oyunları: kurulu oyun listesi, güncelleme bekleyenler, kur, doğrula/güncelle, başlat (S0xx).

Uyarlama: FatihMakes/Mark-LVIII actions/game_updater.py (CC BY-NC 4.0); değişiklikler: kayıt defteri, pencere/ekran otomasyonu, zamanlanmış görev ve kapatma kaldırıldı; Steam yolu klasör varsayılanlarından ve vdf/acf dosyalarından okunur, komutlar steam:// adresiyle verilir; Epic yalnız manifest listesi okur.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

PLUGIN = {
    "name": "oyun_guncelleyici",
    "description": (
        "Steam ve Epic Games oyunlarını yönetir (yalnız Windows). islem=listele: kurulu oyunları sayar. "
        "islem=guncelleme_durumu: Steam'de güncelleme bekleyen oyunları söyler. "
        "islem=kur: Steam'de oyun kurulumunu başlatır (uygulama kimliği gerekir). "
        "islem=guncelle: kurulu oyunu Steam üzerinden doğrulatıp güncellemeyi tetikler. "
        "islem=baslat: kurulu oyunu açar. "
        "Örnekler: 'Steam'de hangi oyunlarım kurulu', 'güncelleme bekleyen oyun var mı', 'Counter-Strike'ı güncelle', 'Rust'ı başlat'. "
        "Epic'te kurulum ve güncelleme elle başlatılır; yalnız launcher açılır. Steam isteği gönderildikten sonra indirmenin başladığı ayrıca görülmelidir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["listele", "guncelleme_durumu", "kur", "guncelle", "baslat"], "description": "Yapılacak işlem."},
            "oyun": {"type": "string", "description": "Oyun adı (kısmi olabilir) ya da Steam uygulama kimliği."},
            "uygulama_kimligi": {"type": "string", "description": "Steam uygulama kimliği (yalnız rakam). Kurulu olmayan oyunu kurmak için gerekli."},
            "platform": {"type": "string", "enum": ["steam", "epic", "hepsi"], "description": "Varsayılan hepsi (listele) ya da steam."},
            "steam_klasoru": {"type": "string", "description": "Steam kurulum klasörü; boşsa varsayılan yerler denenir."},
        },
        "required": ["islem"],
    },
}


# ---- saf fonksiyonlar (platformdan bağımsız) -----------------------------------------------------
def _vdf_yollari(metin: str) -> list:
    """libraryfolders.vdf içindeki kütüphane yollarını döndürür."""
    sonuc = []
    for ham in re.findall(r'"path"\s+"([^"]+)"', metin or ""):
        sonuc.append(ham.replace("\\\\", "\\"))
    return sonuc


def _acf_ayikla(metin: str) -> dict | None:
    def al(ad: str):
        m = re.search(r'"%s"\s+"([^"]*)"' % ad, metin or "", re.IGNORECASE)
        return m.group(1) if m else None

    appid, ad = al("appid"), al("name")
    if not appid or not ad or not appid.isdigit():
        return None

    def sayi(x):
        try:
            return int(x)
        except (TypeError, ValueError):
            return 0

    return {
        "id": appid,
        "ad": ad,
        "durum": sayi(al("StateFlags")),
        "indirilecek": sayi(al("BytesToDownload")),
        "indirilen": sayi(al("BytesDownloaded")),
    }


def _guncelleme_bekliyor(oyun: dict) -> bool:
    durum = oyun.get("durum", 0)
    if durum & 2:  # UpdateRequired
        return True
    return oyun.get("indirilecek", 0) > oyun.get("indirilen", 0) and oyun.get("indirilecek", 0) > 0


def _oyun_eslestir(oyunlar: list, istek: str) -> list:
    istek = (istek or "").strip().lower()
    if not istek:
        return []
    tam = [o for o in oyunlar if o["id"] == istek or o["ad"].lower() == istek]
    if tam:
        return tam
    return [o for o in oyunlar if istek in o["ad"].lower()]


def _epic_ayikla(metin: str) -> dict | None:
    try:
        veri = json.loads(metin)
    except (ValueError, TypeError):
        return None
    if not isinstance(veri, dict):
        return None
    ad = veri.get("DisplayName") or veri.get("AppName")
    if not ad:
        return None
    return {"ad": str(ad), "id": str(veri.get("AppName") or ""), "klasor": str(veri.get("InstallLocation") or "")}


def _kimlik_gecerli(x: str) -> bool:
    return bool(x) and x.isdigit() and len(x) <= 10


# ---- dosya okuma (yol parametreli, testte geçici klasörle denenir) --------------------------------
def _steam_kokleri(ozel: str = "") -> list:
    adaylar = []
    if ozel:
        adaylar.append(Path(ozel))
    for ortam in ("ProgramFiles(x86)", "ProgramFiles"):
        v = os.environ.get(ortam)
        if v:
            adaylar.append(Path(v) / "Steam")
    adaylar.append(Path("C:/Program Files (x86)/Steam"))
    gorulen, sonuc = set(), []
    for a in adaylar:
        if str(a) not in gorulen and a.is_dir():
            gorulen.add(str(a))
            sonuc.append(a)
    return sonuc


def _steam_kutuphaneleri(kok: Path) -> list:
    kutuphaneler = [kok / "steamapps"]
    for vdf in (kok / "steamapps" / "libraryfolders.vdf", kok / "config" / "libraryfolders.vdf"):
        try:
            metin = vdf.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for yol in _vdf_yollari(metin):
            k = Path(yol) / "steamapps"
            if k not in kutuphaneler and k.is_dir():
                kutuphaneler.append(k)
    return [k for k in kutuphaneler if k.is_dir()]


def _steam_oyunlari(ozel: str = "") -> tuple:
    """(oyunlar, steam_bulundu)"""
    kokler = _steam_kokleri(ozel)
    oyunlar, gorulen = [], set()
    for kok in kokler:
        for kut in _steam_kutuphaneleri(kok):
            for acf in sorted(kut.glob("appmanifest_*.acf")):
                try:
                    o = _acf_ayikla(acf.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    continue
                if o and o["id"] not in gorulen:
                    gorulen.add(o["id"])
                    oyunlar.append(o)
    return oyunlar, bool(kokler)


def _epic_manifest_klasoru() -> Path:
    return Path(os.environ.get("PROGRAMDATA", "C:/ProgramData")) / "Epic" / "EpicGamesLauncher" / "Data" / "Manifests"


def _epic_oyunlari() -> list:
    klasor = _epic_manifest_klasoru()
    oyunlar = []
    if not klasor.is_dir():
        return oyunlar
    for f in sorted(klasor.glob("*.item")):
        try:
            o = _epic_ayikla(f.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
        if o:
            oyunlar.append(o)
    return oyunlar


# ---- sistem etkisi (testte taklit edilir) ---------------------------------------------------------
def _adres_ac(adres: str) -> None:
    if sys.platform != "win32":
        raise OSError("Bu özellik yalnız Windows'ta çalışır")
    if not (adres.startswith("steam://") or adres.startswith("com.epicgames.launcher://")):
        raise ValueError("izin verilmeyen adres")
    os.startfile(adres)  # type: ignore[attr-defined]


def _ozet_liste(adlar: list, sinir: int = 15) -> str:
    gosterilen = ", ".join(adlar[:sinir])
    return gosterilen + (f" ve {len(adlar) - sinir} tane daha" if len(adlar) > sinir else "")


def _steam_secim(p: dict, oyunlar: list):
    istek = str(p.get("oyun") or p.get("uygulama_kimligi") or "").strip()
    if not istek:
        return None, "Hangi oyun? Oyun adını ya da Steam uygulama kimliğini söyler misiniz."
    bulunan = _oyun_eslestir(oyunlar, istek)
    if not bulunan:
        return None, f"Yapılamadı: '{istek}' kurulu Steam oyunları arasında yok."
    if len(bulunan) > 1:
        return None, "Birden fazla oyun eşleşti: " + _ozet_liste([o["ad"] for o in bulunan], 6) + ". Hangisi?"
    return bulunan[0], ""


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else None
        if p is None:
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        platform = str(p.get("platform") or "").strip().lower()
        ozel = str(p.get("steam_klasoru") or "").strip()

        if islem not in ("listele", "guncelleme_durumu", "kur", "guncelle", "baslat"):
            return "Geçerli bir işlem belirlenemedi. Listele, güncelleme durumu, kur, güncelle ya da başlat diyebilirsiniz."

        if islem == "listele":
            parcalar = []
            if platform in ("", "steam", "hepsi"):
                oyunlar, bulundu = _steam_oyunlari(ozel)
                if not bulundu:
                    parcalar.append("Steam klasörü bulunamadı.")
                elif not oyunlar:
                    parcalar.append("Steam'de kurulu oyun görünmüyor.")
                else:
                    parcalar.append(f"Steam'de {len(oyunlar)} kurulu oyun var: " + _ozet_liste([o["ad"] for o in oyunlar]) + ".")
            if platform in ("", "epic", "hepsi"):
                epic = _epic_oyunlari()
                if epic:
                    parcalar.append(f"Epic'te {len(epic)} kurulu oyun var: " + _ozet_liste([o["ad"] for o in epic]) + ".")
                else:
                    parcalar.append("Epic manifest klasöründe kurulu oyun bulunamadı.")
            return "Tamamlandı: " + " ".join(parcalar)

        if platform == "epic":
            if islem in ("kur", "guncelle", "baslat"):
                try:
                    _adres_ac("com.epicgames.launcher://")
                except Exception as exc:
                    return f"Yapılamadı: Epic Games Launcher açılamadı ({_neden(exc)})."
                return ("Doğrulanamadı: Epic Games Launcher'ı açma isteği gönderildi. Epic'te kurulum, güncelleme ve oyun başlatma "
                        "otomatik yapılamaz; lütfen oyunu launcher içinden elle başlatın.")
            return "Epic için güncelleme durumu okunamıyor; launcher'dan bakın."

        oyunlar, bulundu = _steam_oyunlari(ozel)

        if islem == "guncelleme_durumu":
            if not bulundu:
                return "Yapılamadı: Steam klasörü bulunamadı."
            bekleyen = [o["ad"] for o in oyunlar if _guncelleme_bekliyor(o)]
            if not bekleyen:
                return f"Tamamlandı: {len(oyunlar)} Steam oyununun hiçbirinde bekleyen güncelleme görünmüyor. Bu bilgi Steam'in disk kayıtlarına dayanır."
            return f"Tamamlandı: {len(bekleyen)} oyunda güncelleme bekliyor: " + _ozet_liste(bekleyen) + "."

        if islem == "kur":
            kimlik = str(p.get("uygulama_kimligi") or "").strip()
            if not kimlik:
                ad = str(p.get("oyun") or "").strip()
                kimlik = ad if ad.isdigit() else ""
            if not _kimlik_gecerli(kimlik):
                return "Kurulum için Steam uygulama kimliği (yalnız rakam) gerekli; adı bilmem yetmiyor, kimliği mağaza adresinden alabilirsiniz."
            if any(o["id"] == kimlik for o in oyunlar):
                return "Bu oyun zaten kurulu görünüyor; güncellemek için güncelle diyebilirsiniz."
            try:
                _adres_ac(f"steam://install/{kimlik}")
            except Exception as exc:
                return f"Yapılamadı: Steam isteği gönderilemedi ({_neden(exc)})."
            return "Doğrulanamadı: Steam'e kurulum isteği gönderildi, indirme başladığı ayrıca görülmeli. Kurulum penceresinde onay istenebilir."

        if not bulundu:
            return "Yapılamadı: Steam klasörü bulunamadı."
        oyun, mesaj = _steam_secim(p, oyunlar)
        if oyun is None:
            return mesaj

        if islem == "guncelle":
            try:
                _adres_ac(f"steam://validate/{oyun['id']}")
            except Exception as exc:
                return f"Yapılamadı: Steam isteği gönderilemedi ({_neden(exc)})."
            return f"Doğrulanamadı: Steam'e {oyun['ad']} için dosya doğrulama ve güncelleme isteği gönderildi, indirme başladığı ayrıca görülmeli."

        if islem == "baslat":
            try:
                _adres_ac(f"steam://run/{oyun['id']}")
            except Exception as exc:
                return f"Yapılamadı: Steam isteği gönderilemedi ({_neden(exc)})."
            return f"Doğrulanamadı: Steam'e {oyun['ad']} için başlatma isteği gönderildi, oyunun açıldığı ayrıca görülmeli."
        return "Geçerli bir işlem belirlenemedi."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."


def _neden(exc: Exception) -> str:
    s = str(exc)
    return s if s and len(s) < 120 else type(exc).__name__
