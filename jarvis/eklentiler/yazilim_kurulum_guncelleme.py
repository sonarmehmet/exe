"""Yazılım kurulum ve güncelleme (winget): ara, kurulu listesi, güncellemeler, onaylı kur/güncelle (S073)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys

PLUGIN = {
    "name": "yazilim_kurulum_guncelleme",
    "description": (
        "Windows'ta winget ile yazılım yönetir. islem=ara: paket arar (sorgu). islem=kurulu: kurulu programları listeler (sorgu ile süzülür). "
        "islem=guncellemeler: güncellenebilir programları listeler. islem=kur: paketi kurar (paket_id gerekli); islem=guncelle: paketi günceller (paket_id; 'hepsi' tüm güncellemeleri yapar). "
        "kur ve guncelle için onay true verilmedikçe yalnız ne yapılacağını söyler, hiçbir şey kurmaz. Kaldırma işlemi yoktur. "
        "Yalnız Windows ve winget kuruluysa çalışır; aksi halde bunu söyler. Paket kimliği harf, rakam, nokta, tire ve alt çizgiden oluşur (ör. Mozilla.Firefox). "
        "Örnekler: 'winget ile vlc ara', 'kurulu programlar', 'hangi programların güncellemesi var', 'Mozilla.Firefox kur onaylıyorum'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["ara", "kurulu", "guncellemeler", "kur", "guncelle"], "description": "Yapılacak işlem."},
            "sorgu": {"type": "string", "description": "Arama ya da süzme metni."},
            "paket_id": {"type": "string", "description": "winget paket kimliği (kur/guncelle); guncelle için 'hepsi' de olur."},
            "onay": {"type": "boolean", "description": "kur/guncelle için onay."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{1,100}$")
_SORGU_RE = re.compile(r"^[\w .+#-]{1,60}$", re.U)


def _bool(v) -> bool:
    return v is True or (v not in (None, "", False) and str(v).strip().lower() in ("true", "evet", "1", "yes"))


def _winget() -> str:
    if not sys.platform.startswith("win"):
        raise _Hata("Bu özellik yalnız Windows'ta çalışır (winget gerekir); işlem yapılmadı.")
    w = shutil.which("winget")
    if not w:
        raise _Hata("winget bulunamadı; Microsoft Store'dan Uygulama Yükleyicisi'ni güncelle; işlem yapılmadı.")
    return w


def _sorgu(p: dict, zorunlu: bool) -> str:
    s = str(p.get("sorgu") or "").strip()
    if not s:
        if zorunlu:
            raise _Hata("Arama metni (sorgu) gerekli; işlem yapılmadı.")
        return ""
    if s.startswith("-") or not _SORGU_RE.fullmatch(s):
        raise _Hata("Sorgu geçersiz karakter içeriyor; işlem yapılmadı.")
    return s


def _paket(p: dict, hepsi_ok=False) -> str:
    s = str(p.get("paket_id") or "").strip()
    if hepsi_ok and s.lower() == "hepsi":
        return "hepsi"
    if not s:
        raise _Hata("Paket kimliği (paket_id) gerekli; önce islem=ara ile bul; işlem yapılmadı.")
    if not _ID_RE.fullmatch(s):
        raise _Hata("Paket kimliği geçersiz; işlem yapılmadı.")
    return s


def _args(islem: str, p: dict) -> list:
    """Çalıştırılacak winget argümanlarını üretir (test edilebilir)."""
    ortak = ["--accept-source-agreements", "--disable-interactivity"]
    if islem == "ara":
        return ["search", _sorgu(p, True), "--count", "15"] + ortak
    if islem == "kurulu":
        s = _sorgu(p, False)
        return ["list"] + ([s] if s else []) + ortak
    if islem == "guncellemeler":
        return ["upgrade"] + ortak
    if islem == "kur":
        return ["install", "--id", _paket(p), "--exact", "--silent", "--accept-package-agreements"] + ortak
    if islem == "guncelle":
        pid = _paket(p, True)
        if pid == "hepsi":
            return ["upgrade", "--all", "--silent", "--accept-package-agreements"] + ortak
        return ["upgrade", "--id", pid, "--exact", "--silent", "--accept-package-agreements"] + ortak
    raise _Hata("Geçerli bir işlem belirlenemedi.")


def _calistir(args: list, zaman: int):
    r = subprocess.run([_winget()] + args, capture_output=True, timeout=zaman)
    c = (r.stdout + b"\n" + r.stderr).decode("utf-8", errors="replace")
    return r.returncode, c


def _temiz(c: str, n: int = 30) -> str:
    sat = []
    for s in c.replace("\r", "\n").split("\n"):
        s = s.strip()
        if not s or set(s) <= set("-\\|/ ") or re.fullmatch(r"[▀-▟\s%\d.,/KMGB]+", s):
            continue
        sat.append(re.sub(r"[|#*\t]+", " ", s)[:140])
    gor = sat[:n]
    return "\n".join(gor) + (f"\n... {len(sat) - n} satır daha" if len(sat) > n else "")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        if islem not in ("ara", "kurulu", "guncellemeler", "kur", "guncelle"):
            return "Geçerli bir işlem belirlenemedi. İşlemler: ara, kurulu, guncellemeler, kur, guncelle."
        args = _args(islem, p)
        if islem in ("kur", "guncelle"):
            hedef = _paket(p, islem == "guncelle")
            if not _bool(p.get("onay")):
                _winget()
                eylem = "kurulacak" if islem == "kur" else ("tüm güncellenebilir programlar güncellenecek" if hedef == "hepsi" else "güncellenecek")
                return f"Önizleme (hiçbir şey yapılmadı): {hedef if hedef != 'hepsi' else 'hepsi'} {eylem if hedef != 'hepsi' else eylem}. Yönetici izni isteyebilir. Onaylıyorsan onay true ile tekrar iste."
            kod, c = _calistir(args, 1800)
            ok = kod == 0
            son = _temiz(c, 6)
            return (f"{hedef}: işlem tamamlandı." if ok else f"{hedef}: işlem başarısız (kod {kod}); yönetici izni ya da paket kimliği sorunu olabilir.") + "\n" + son
        kod, c = _calistir(args, 120)
        t = _temiz(c)
        if not t:
            return "Sonuç bulunamadı."
        return t
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "winget zaman aşımına uğradı."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
