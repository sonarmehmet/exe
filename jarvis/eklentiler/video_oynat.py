"""Yerel video/resim dosyasını ya da video/resim adresini varsayılan oynatıcıda veya tarayıcıda açar.

Uyarlama: FatihMakes/Mark-LVIII actions/video_player.py (CC BY-NC 4.0); değişiklikler: HUD'da avatarın yerinde oynatma, YouTube çözümleme ve zaman atlama kaldırıldı (HUD/çekirdek gerektirir); yalnız dosya doğrulama ve varsayılan uygulamayla açma kaldı.
"""

from __future__ import annotations

import os
import sys
import webbrowser
from pathlib import Path
from urllib.parse import unquote, urlparse

PLUGIN = {
    "name": "video_oynat",
    "description": (
        "Bilgisayardaki bir video ya da resim dosyasını varsayılan oynatıcıda, ya da bir video/resim adresini tarayıcıda açar. "
        "Örnekler: 'masaüstündeki tatil.mp4'ü oynat', 'bu video adresini tarayıcıda aç'. "
        "video_where=ekran: varsayılan oynatıcı (yalnız Windows, dosyalar için); video_where=tarayici: varsayılan tarayıcı. "
        "JARVIS arayüzünde avatarın yerinde oynatma desteklenmez. Önce dosyanın var olduğu ve uzantısının video ya da resim olduğu doğrulanır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "kaynak": {"type": "string", "description": "Dosya yolu (file:// de olur) ya da http/https adresi."},
            "video_where": {"type": "string", "enum": ["ekran", "tarayici"], "description": "ekran: varsayılan oynatıcı; tarayici: varsayılan tarayıcı. Varsayılan ekran."},
        },
        "required": [],
    },
}

_RESIM = {".jpg", ".jpeg", ".jfif", ".png", ".bmp", ".webp", ".gif", ".tif", ".tiff", ".avif", ".heic"}
_VIDEO = {".mp4", ".m4v", ".mkv", ".mov", ".avi", ".webm", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".3gp", ".ogv"}


def _adres_mi(metin: str) -> bool:
    return (metin or "").strip().lower().startswith(("http://", "https://"))


def _yerel_yol(metin: str) -> str:
    """Metni var olan bir dosya yoluna çevirir; yoksa boş döner."""
    ham = (metin or "").strip().strip('"').strip("'")
    if ham.lower().startswith("file://"):
        ham = unquote(urlparse(ham).path)
        if len(ham) > 2 and ham[0] == "/" and ham[2] == ":":
            ham = ham[1:]
    if not ham:
        return ""
    try:
        yol = Path(ham).expanduser()
        if yol.is_file():
            return str(yol.resolve())
    except (OSError, ValueError):
        pass
    return ""


def _tur(ad: str) -> str:
    uz = Path(ad.split("?")[0].split("#")[0]).suffix.lower()
    if uz in _VIDEO:
        return "video"
    if uz in _RESIM:
        return "resim"
    return ""


def _oynaticida_ac(yol: str) -> None:
    if sys.platform != "win32":
        raise OSError("Bu özellik yalnız Windows'ta çalışır")
    os.startfile(yol)  # type: ignore[attr-defined]


def _tarayicida_ac(adres: str) -> bool:
    return bool(webbrowser.open(adres))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else None
        if p is None:
            return "Parametreler anlaşılamadı."
        kaynak = str(p.get("kaynak") or "").strip()
        nerede = str(p.get("video_where") or "ekran").strip().lower()
        if nerede not in ("ekran", "tarayici"):
            nerede = "ekran"
        if not kaynak:
            return "Hangi dosyayı ya da adresi açayım?"

        if _adres_mi(kaynak):
            tur = _tur(urlparse(kaynak).path)
            if not tur and urlparse(kaynak).netloc.lower().rstrip("/") == "":
                return "Yapılamadı: Adres geçersiz."
            if not _tarayicida_ac(kaynak):
                return "Yapılamadı: Varsayılan tarayıcı açılamadı."
            ek = "" if tur else " Adresin uzantısı video ya da resim gibi görünmüyor, sayfa olarak açıldı."
            return "Doğrulanamadı: Adres varsayılan tarayıcıya gönderildi, oynatmanın başladığı ayrıca görülmeli." + ek

        yol = _yerel_yol(kaynak)
        if not yol:
            return f"Yapılamadı: '{kaynak}' diye bir dosya bulunamadı."
        tur = _tur(yol)
        if not tur:
            return "Yapılamadı: Dosya uzantısı bilinen bir video ya da resim biçimi değil."
        etiket = "Video" if tur == "video" else "Resim"
        if nerede == "tarayici":
            if not _tarayicida_ac(Path(yol).as_uri()):
                return "Yapılamadı: Varsayılan tarayıcı açılamadı."
            return f"Doğrulanamadı: {etiket} dosyası tarayıcıya gönderildi; tarayıcı bu biçimi oynatamayabilir, açıldığı ayrıca görülmeli."
        try:
            _oynaticida_ac(yol)
        except OSError as exc:
            return f"Yapılamadı: {exc}." if "Windows" in str(exc) else "Yapılamadı: Dosya varsayılan uygulamada açılamadı."
        return f"Doğrulanamadı: {etiket} dosyası varsayılan uygulamaya gönderildi, açıldığı ayrıca görülmeli."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
