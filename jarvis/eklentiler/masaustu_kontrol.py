"""Masaüstü kontrolü: duvar kağıdı ayarlama (yerel dosya ya da http/https adresi), masaüstündeki dosyaları türüne göre klasörlere ayırma, masaüstünü listeleme (S062).

Uyarlama: FatihMakes/Mark-LVIII actions/desktop.py (CC BY-NC 4.0); değişiklikler: görsel arama kısmı taşınmadı, indirme kontrollü (40 MB, yalnız http/https, sihirli bayt doğrulaması), değişiklikler geri alma günlüğüne yazılır, onay gerçek Windows penceresiyle alınır, stdlib ile yeniden yazım.
"""

from __future__ import annotations

import ipaddress
import json
import os
import shutil
import socket
import sys
import time
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

try:
    from jarvis.paths import DATA_DIR
except Exception:
    DATA_DIR = Path(os.path.expanduser("~")) / ".jarvis_veri"

PLUGIN = {
    "name": "masaustu_kontrol",
    "description": (
        "Windows masaüstünü yönetir. islem=duvar_kagidi_ayarla: kaynak olarak yerel bir görüntü dosyası yolu ya da http/https görüntü adresi alır; "
        "adres ise en çok 40 MB indirir, baytların gerçekten PNG, JPEG, BMP, GIF ya da WEBP olduğunu doğrular, duvar kağıdını ayarlar ve sistemden geri okuyarak doğrular; önceki duvar kağıdı geri alma günlüğüne yazılır (geri_al aracı). "
        "İnternette görsel aratıp duvar kağıdı yapmak bu aracın işi değildir: önce web_arastirma ya da web_search ile doğrudan görüntü adresini (.jpg, .png) bul, sonra o adresi kaynak olarak ver. "
        "islem=masaustunu_duzenle: masaüstündeki dosyaları Resimler, Belgeler, Videolar gibi klasörlere ayırır (kısayollar yerinde kalır); önce plan söylenir, uygula=true ile çağrılınca ekranda gerçek onay penceresi çıkar, Evet denmezse hiçbir şey yapılmaz; geri alınabilir. "
        "islem=masaustu_listele: masaüstündeki öğeleri sayar ve adlarını söyler. "
        "Onayı model veremez, yalnız kullanıcı pencerede tıklayarak verir. Duvar kağıdı ve onay penceresi yalnız Windows'ta çalışır. "
        "Örnekler: 'masaüstümü düzenle', 'masaüstünde ne var', 'bu resmi duvar kağıdı yap', 'şu adresteki görseli duvar kağıdı yap'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["duvar_kagidi_ayarla", "masaustunu_duzenle", "masaustu_listele"], "description": "Yapılacak işlem."},
            "kaynak": {"type": "string", "description": "duvar_kagidi_ayarla için yerel görüntü dosyası yolu ya da http/https görüntü adresi."},
            "uygula": {"type": "boolean", "description": "masaustunu_duzenle için true ise onay penceresi gösterilip uygulanır; yoksa yalnız plan söylenir."},
        },
        "required": ["islem"],
    },
}

GUNLUK_AD = "geri_al_gunlugu.jsonl"
YEDEK_AD = "geri_al_yedek"
EN_COK_BAYT = 40 * 1024 * 1024
ZAMAN_ASIMI = 20

KATEGORILER = {
    "Resimler": {"jpg", "jpeg", "png", "gif", "bmp", "webp", "tif", "tiff", "svg", "heic", "ico"},
    "Belgeler": {"pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "rtf", "odt", "ods", "odp", "csv", "md"},
    "Videolar": {"mp4", "mkv", "avi", "mov", "wmv", "flv", "webm", "m4v"},
    "Muzikler": {"mp3", "wav", "flac", "aac", "ogg", "m4a", "wma"},
    "Arsivler": {"zip", "rar", "7z", "tar", "gz", "bz2"},
    "Programlar": {"exe", "msi"},
}
ATLANAN_AD = {"desktop.ini", "thumbs.db"}
ATLANAN_UZANTI = {"lnk", "url", "tmp", "part", "crdownload"}
YALNIZ_WIN = "Bu özellik yalnız Windows'ta çalışır."


# ---- ortak: günlük ve onay -------------------------------------------------------------------------
def _gunluk_yolu() -> Path:
    return Path(DATA_DIR) / GUNLUK_AD


def _yeni_id() -> str:
    return time.strftime("%Y%m%d%H%M%S") + "-" + uuid.uuid4().hex[:6]


def _gunluge_yaz(tur: str, ayrinti: dict) -> str:
    try:
        kid = _yeni_id()
        kayit = {"id": kid, "zaman": datetime.now().isoformat(timespec="seconds"), "eklenti": "masaustu_kontrol",
                 "tur": tur, "ayrinti": ayrinti, "geri_alindi": False}
        Path(DATA_DIR).mkdir(parents=True, exist_ok=True)
        with open(_gunluk_yolu(), "a", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(kayit, ensure_ascii=False) + "\n")
        return kid
    except Exception:
        return ""


def _onay_sor(baslik: str, metin: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        sonuc = ctypes.windll.user32.MessageBoxW(None, str(metin)[:1800], str(baslik)[:100], 0x04 | 0x20 | 0x40000)
        return sonuc == 6
    except Exception:
        return False


ONAY_YOK = "Onay alınamadı, hiçbir şey değiştirilmedi. Onay penceresi yalnız Windows'ta gösterilir; Hayır denmiş ya da pencere açılamamış olabilir."


# ---- saf mantık --------------------------------------------------------------------------------------
def goruntu_turu(b: bytes) -> str | None:
    """Sihirli baytlara bakarak görüntü türünü döner; görüntü değilse None."""
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if b[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    if len(b) >= 14 and b[:2] == b"BM" and b[6:10] == b"\x00\x00\x00\x00":
        return "bmp"
    return None


def adres_guvenli_mi(url: str) -> str | None:
    """Sorun varsa nedenini, yoksa None döner: yalnız http/https ve genel (özel olmayan) adresler."""
    try:
        u = urlparse(str(url).strip())
    except Exception:
        return "adres okunamadı"
    if u.scheme not in ("http", "https"):
        return "yalnız http ve https adresleri kabul edilir"
    host = u.hostname
    if not host:
        return "adreste sunucu adı yok"
    try:
        adresler = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            adresler = [ipaddress.ip_address(i[4][0]) for i in socket.getaddrinfo(host, None)]
        except Exception:
            return "sunucu adı çözülemedi"
    for a in adresler:
        if a.is_private or a.is_loopback or a.is_link_local or a.is_reserved or a.is_multicast or a.is_unspecified:
            return "yerel ya da özel ağ adreslerine erişilmez"
    return None


def kategori_bul(ad: str) -> str | None:
    if ad.startswith(".") or ad.lower() in ATLANAN_AD:
        return None
    uz = ad.rsplit(".", 1)[-1].lower() if "." in ad else ""
    if not uz or uz in ATLANAN_UZANTI:
        return None
    for kat, uzlar in KATEGORILER.items():
        if uz in uzlar:
            return kat
    return None


def duzenleme_plani(klasor: Path) -> tuple[list[tuple[str, str]], int, int]:
    ciftler: list[tuple[str, str]] = []
    atlanan = cakisan = 0
    for e in sorted(klasor.iterdir(), key=lambda x: x.name.lower()):
        if not e.is_file():
            continue
        kat = kategori_bul(e.name)
        if kat is None:
            atlanan += 1
            continue
        hedef = klasor / kat / e.name
        if hedef.exists():
            cakisan += 1
            continue
        ciftler.append((str(e), str(hedef)))
    return ciftler, atlanan, cakisan


def _boyut(n: float) -> str:
    n = float(n)
    for birim in ("bayt", "KB", "MB", "GB"):
        if n < 1024 or birim == "GB":
            return f"{n:.0f} bayt" if birim == "bayt" else f"{n:.1f} {birim}".replace(".", ",")
        n /= 1024
    return str(n)


# ---- masaüstü yolu ve Windows çağrıları (testte taklit edilir) ------------------------------------
def _masaustu() -> Path:
    if sys.platform == "win32":
        try:
            import ctypes

            tampon = ctypes.create_unicode_buffer(520)
            # CSIDL_DESKTOPDIRECTORY = 0x10; OneDrive'a taşınmış masaüstünü de verir. Windows'ta denenmedi.
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, tampon) == 0 and tampon.value:
                return Path(tampon.value)
        except Exception:
            pass
    ev = Path(os.path.expanduser("~"))
    for a in (ev / "Desktop", ev / "OneDrive" / "Desktop"):
        if a.exists():
            return a
    return ev / "Desktop"


def _duvar_kagidi_oku() -> str:
    import ctypes

    tampon = ctypes.create_unicode_buffer(520)
    ctypes.windll.user32.SystemParametersInfoW(0x73, 520, tampon, 0)  # SPI_GETDESKWALLPAPER
    return tampon.value


def _duvar_kagidi_yaz(yol: str) -> bool:
    import ctypes

    return bool(ctypes.windll.user32.SystemParametersInfoW(0x14, 0, yol, 0x01 | 0x02))  # SPI_SETDESKWALLPAPER, güncelle + yayınla


def _indir(url: str) -> tuple[bytes | None, str]:
    """(bayt, hata). Yalnız http/https; yönlendirmeler de aynı denetimden geçer; 40 MB sınırı."""
    import urllib.error
    import urllib.request

    neden = adres_guvenli_mi(url)
    if neden:
        return None, neden

    class _Yonlendirme(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, req, fp, code, msg, headers, newurl):
            n = adres_guvenli_mi(newurl)
            if n:
                raise urllib.error.URLError("yönlendirme reddedildi: " + n)
            return super().redirect_request(req, fp, code, msg, headers, newurl)

    acici = urllib.request.build_opener(_Yonlendirme)
    istek = urllib.request.Request(url, headers={"User-Agent": "JARVIS-duvar-kagidi/1.0"})
    try:
        with acici.open(istek, timeout=ZAMAN_ASIMI) as yanit:
            uzunluk = yanit.headers.get("Content-Length")
            if uzunluk and uzunluk.isdigit() and int(uzunluk) > EN_COK_BAYT:
                return None, "dosya 40 MB sınırından büyük"
            parcalar, toplam = [], 0
            while True:
                blok = yanit.read(1 << 16)
                if not blok:
                    break
                toplam += len(blok)
                if toplam > EN_COK_BAYT:
                    return None, "dosya 40 MB sınırından büyük"
                parcalar.append(blok)
            return b"".join(parcalar), ""
    except Exception as exc:
        return None, f"indirilemedi ({type(exc).__name__})"


def _donustur_png(yol: Path) -> tuple[Path | None, str]:
    """GIF ve WEBP için Pillow ile PNG üretir (Windows bunları doğrudan duvar kağıdı yapamayabilir)."""
    try:
        from PIL import Image
    except Exception:
        return None, "GIF ve WEBP için Pillow paketi kurulu olmalı; PNG ya da JPEG ver"
    try:
        hedef = yol.with_suffix(".png")
        with Image.open(yol) as im:
            im.convert("RGB").save(hedef, "PNG")
        return hedef, ""
    except Exception as exc:
        return None, f"dönüştürülemedi ({type(exc).__name__})"


def _ayni_yol(a: str, b: str) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


# ---- işlemler ------------------------------------------------------------------------------------------
def _duvar_kagidi(p: dict) -> str:
    kaynak = str(p.get("kaynak") or "").strip().strip('"')
    if not kaynak:
        return "Yapılamadı: kaynak gerekli; yerel görüntü yolu ya da http/https adresi ver. İnternette görsel aranacaksa önce web_arastirma ya da web_search ile doğrudan görüntü adresini bul."
    if sys.platform != "win32":
        return "Yapılamadı: " + YALNIZ_WIN
    veri_dizini = Path(DATA_DIR) / "duvar_kagitlari"
    if kaynak.lower().startswith(("http://", "https://")):
        bayt, hata = _indir(kaynak)
        if bayt is None:
            return f"Yapılamadı: {hata}."
        tur = goruntu_turu(bayt[:64])
        if tur is None:
            return "Yapılamadı: indirilen içerik gerçek bir görüntü değil (PNG, JPEG, BMP, GIF, WEBP sihirli baytları yok); duvar kağıdı değiştirilmedi."
        veri_dizini.mkdir(parents=True, exist_ok=True)
        ad = f"duvar_{_yeni_id()}.{'jpg' if tur == 'jpeg' else tur}"
        gecici = veri_dizini / (ad + ".part")
        gecici.write_bytes(bayt)
        hedef = veri_dizini / ad
        os.replace(str(gecici), str(hedef))
    else:
        hedef = Path(os.path.expanduser(kaynak))
        if not hedef.is_absolute() or not hedef.is_file():
            return "Yapılamadı: yerel dosya bulunamadı; tam yol ver."
        if hedef.stat().st_size > EN_COK_BAYT:
            return "Yapılamadı: dosya 40 MB sınırından büyük."
        with open(hedef, "rb") as f:
            tur = goruntu_turu(f.read(64))
        if tur is None:
            return "Yapılamadı: dosya gerçek bir görüntü değil (sihirli baytlar PNG, JPEG, BMP, GIF, WEBP ile eşleşmedi); duvar kağıdı değiştirilmedi."
    if tur in ("gif", "webp"):
        donusen, hata = _donustur_png(hedef)
        if donusen is None:
            return f"Yapılamadı: {hata}."
        hedef = donusen
    onceki = ""
    try:
        onceki = _duvar_kagidi_oku()
    except Exception:
        pass
    if not _duvar_kagidi_yaz(str(hedef)):
        return "Yapılamadı: Windows duvar kağıdı değişikliğini kabul etmedi."
    try:
        simdi = _duvar_kagidi_oku()
    except Exception:
        simdi = ""
    kid = _gunluge_yaz("duvar_kagidi", {"onceki": onceki, "yeni": str(hedef)})
    ek = " Geri alınabilir." if kid else " Uyarı: günlüğe yazılamadığı için geri alınamaz."
    if simdi and _ayni_yol(simdi, str(hedef)):
        return f"Tamamlandı: duvar kağıdı ayarlandı ve sistemden geri okunarak doğrulandı ({hedef.name}).{ek}"
    return f"Doğrulanamadı: duvar kağıdı ayarlandı denildi ama sistemden geri okunan yol beklenenle eşleşmedi.{ek}"


def _listele(p: dict) -> str:
    m = _masaustu()
    if not m.is_dir():
        return f"Yapılamadı: masaüstü klasörü bulunamadı ({m})."
    ogeler = [e for e in sorted(m.iterdir(), key=lambda x: x.name.lower()) if e.name.lower() not in ATLANAN_AD and not e.name.startswith(".")]
    kl = [e.name for e in ogeler if e.is_dir()]
    dos = [e.name for e in ogeler if e.is_file()]
    parca = [f"Tamamlandı: masaüstünde {len(kl)} klasör, {len(dos)} dosya ya da kısayol var."]
    if kl:
        parca.append("Klasörler: " + ", ".join(kl[:30]) + ("..." if len(kl) > 30 else "") + ".")
    if dos:
        parca.append("Dosyalar: " + ", ".join(dos[:40]) + ("..." if len(dos) > 40 else "") + ".")
    return " ".join(parca)


def _duzenle(p: dict) -> str:
    m = _masaustu()
    if not m.is_dir():
        return f"Yapılamadı: masaüstü klasörü bulunamadı ({m})."
    ciftler, atlanan, cakisan = duzenleme_plani(m)
    if not ciftler:
        return f"Tamamlandı: taşınacak dosya yok ({atlanan} öğe kısayol ya da tanınmayan türde, {cakisan} dosya hedefte zaten var)."
    sayim: dict[str, int] = {}
    for _k, h in ciftler:
        ad = Path(h).parent.name
        sayim[ad] = sayim.get(ad, 0) + 1
    ozet = ", ".join(f"{k} klasörüne {n} dosya" for k, n in sorted(sayim.items()))
    kuyruk = f" {atlanan} öğe (kısayollar ve tanınmayan türler) yerinde kalır, {cakisan} dosya hedefte aynı ad olduğu için atlanır."
    if not p.get("uygula"):
        return f"Plan, henüz uygulanmadı: masaüstünde {ozet} taşınacak.{kuyruk} Uygulamak için uygula=true ile tekrar çağır; ekranda onay penceresi çıkar."
    if not _onay_sor("JARVIS masaüstü düzenleme", f"Masaüstünde {ozet} taşınacak. Sonradan geri alınabilir.\nDevam edilsin mi?"):
        return ONAY_YOK
    yapilan, hatalar = [], []
    for k, h in ciftler:
        try:
            kp, hp = Path(k), Path(h)
            if not kp.exists() or hp.exists():
                hatalar.append(f"{kp.name} atlandı")
                continue
            hp.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(kp), str(hp))
            if hp.exists() and not kp.exists():
                yapilan.append([k, h])
            else:
                hatalar.append(f"{kp.name} doğrulanamadı")
        except Exception as exc:
            hatalar.append(f"{Path(k).name}: {type(exc).__name__}")
    kid = _gunluge_yaz("tasi", {"ciftler": yapilan}) if yapilan else ""
    ek = " Geri alınabilir." if kid else (" Uyarı: günlüğe yazılamadığı için geri alınamaz." if yapilan else "")
    if hatalar:
        return f"Doğrulanamadı: {len(yapilan)} dosya taşındı, {len(hatalar)} sorun oldu: {'; '.join(hatalar[:3])}.{ek}"
    return f"Tamamlandı: masaüstündeki {len(yapilan)} dosya türüne göre taşındı ve her biri doğrulandı.{ek}"


_ISLEMLER = {"duvar_kagidi_ayarla": _duvar_kagidi, "masaustunu_duzenle": _duzenle, "masaustu_listele": _listele}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "").strip().lower()
        fn = _ISLEMLER.get(islem)
        if fn is None:
            return "Yapılamadı: geçerli bir işlem belirtilmedi. İşlemler: " + ", ".join(_ISLEMLER) + "."
        return fn(p)
    except PermissionError:
        return "Yapılamadı: erişim izni yok."
    except Exception as exc:
        return f"Yapılamadı: işlem tamamlanamadı ({type(exc).__name__})."
