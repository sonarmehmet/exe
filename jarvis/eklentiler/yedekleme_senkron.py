"""Klasör yedekleme: artımlı kopya, önizleme, doğrulama ve geri yükleme (S062). Silme yapmaz, üzerine yazılan dosyanın eski sürümünü saklar."""

from __future__ import annotations

import datetime as _dt
import fnmatch
import hashlib
import json
import os
import shutil
from pathlib import Path

PLUGIN = {
    "name": "yedekleme_senkron",
    "description": (
        "Klasör yedekleme ve doğrulama. islem=onizleme: kaynaktan hedefe artımlı yedekte neyin kopyalanacağını (yeni, değişen, aynı) dosya yazmadan gösterir. "
        "islem=yedekle: yeni ve değişen dosyaları hedefe kopyalar (boyut ve değişiklik zamanı farkına göre; icerik_karsilastir true ise SHA-256 ile); hedefte değişen bir dosya ezilirse eski sürüm hedef klasördeki _eski_surumler altına tarihle saklanır. "
        "islem=dogrula: kaynak ile hedefi SHA-256 ile karşılaştırır, eksik, farklı ve hedefte fazla dosyaları listeler. "
        "islem=geri_yukle: yedek klasöründen bir hedef klasöre geri kopyalar; var olan dosyanın üzerine yazmaz (uzerine_yaz true ise yazar). "
        "haric listesi (ör. *.tmp, node_modules) dosya ve klasör adlarına uygulanır. Hiçbir işlem dosya silmez; kaynak dosyalar değişmez; sembolik bağlar atlanır. "
        "Örnekler: 'Belgelerim klasörünü D:\\\\Yedek e yedekle', 'yedeği doğrula', 'önce neyin kopyalanacağını göster', 'yedekten geri yükle'. "
        "Yedek, aynı disk dışına (harici disk ya da bulut) da alınmadıkça tam koruma sağlamaz; bunu hatırlatırım."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["onizleme", "yedekle", "dogrula", "geri_yukle"], "description": "Yapılacak işlem."},
            "kaynak": {"type": "string", "description": "Kaynak klasör (geri_yukle için yedek klasörü)."},
            "hedef": {"type": "string", "description": "Hedef klasör (geri_yukle için geri yüklenecek klasör)."},
            "haric": {"type": "array", "description": "Hariç tutulacak ad kalıpları, ör. *.tmp.", "items": {"type": "string"}},
            "icerik_karsilastir": {"type": "boolean", "description": "Değişikliği SHA-256 ile belirle (yavaş ama kesin). Varsayılan hayır."},
            "eski_surum_sakla": {"type": "boolean", "description": "Ezilen dosyanın eski sürümünü sakla. Varsayılan evet."},
            "uzerine_yaz": {"type": "boolean", "description": "geri_yukle işleminde var olan dosyanın üzerine yazmaya izin ver. Varsayılan hayır."},
        },
        "required": ["islem", "kaynak", "hedef"],
    },
}


class _Hata(Exception):
    pass


MAKS_DOSYA = 100000
ESKI = "_eski_surumler"


def _f(x: float, nd: int = 1) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _boyut(n: float) -> str:
    for b in ("bayt", "KB", "MB", "GB", "TB"):
        if n < 1024 or b == "TB":
            return f"{int(n)} {b}" if b == "bayt" else f"{_f(n)} {b}"
        n /= 1024.0
    return ""


def _bool(v, vars_=False) -> bool:
    if v is None or v == "":
        return vars_
    return str(v).strip().lower() not in ("false", "hayır", "hayir", "0", "no", "hayir")


def _hash(yol: Path) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as fh:
        for blok in iter(lambda: fh.read(1 << 20), b""):
            h.update(blok)
    return h.hexdigest()


def _haric_mi(ad: str, kal) -> bool:
    return any(fnmatch.fnmatch(ad.lower(), k.lower()) for k in kal)


def _tara(kok: Path, haric, atla_klasor=None):
    """kok altındaki dosyaları {göreli_yol: Path} olarak döndürür."""
    sonuc = {}
    for dp, dn, fn in os.walk(kok, followlinks=False):
        dpp = Path(dp)
        dn[:] = [d for d in dn if not _haric_mi(d, haric) and not (dpp / d).is_symlink() and (atla_klasor is None or (dpp / d) != atla_klasor) and d != ESKI]
        for f in fn:
            yol = dpp / f
            if _haric_mi(f, haric) or yol.is_symlink():
                continue
            sonuc[yol.relative_to(kok).as_posix()] = yol
            if len(sonuc) > MAKS_DOSYA:
                raise _Hata(f"Dosya sayısı {MAKS_DOSYA} üstünde; işlem yapılmadı. Daha küçük bir klasör seç.")
    return sonuc


def _yollar(p: dict, hedef_olusabilir: bool):
    k = str(p.get("kaynak") or "").strip()
    h = str(p.get("hedef") or "").strip()
    if not k or not h:
        raise _Hata("Kaynak ve hedef klasör gerekli; işlem yapılmadı.")
    kp = Path(k).expanduser().resolve()
    hp = Path(h).expanduser().resolve()
    if not kp.is_dir():
        raise _Hata("Kaynak klasör bulunamadı; işlem yapılmadı.")
    if kp == hp:
        raise _Hata("Kaynak ve hedef aynı klasör olamaz; işlem yapılmadı.")
    if hp in kp.parents or kp in hp.parents:
        # hedef kaynağın içindeyse tara-atla ile yönetilir; kaynak hedefin içindeyse tehlikeli
        if hp in kp.parents:
            raise _Hata("Kaynak, hedef klasörün içinde; yedekleme kendini kopyalar. Farklı bir hedef seç; işlem yapılmadı.")
    if not hedef_olusabilir and not hp.is_dir():
        raise _Hata("Hedef klasör bulunamadı; işlem yapılmadı.")
    return kp, hp


def _haric(p: dict):
    h = p.get("haric") or []
    if isinstance(h, str):
        h = [x.strip() for x in h.split(",") if x.strip()]
    if not isinstance(h, list):
        raise _Hata("Hariç listesi geçerli bir liste olmalı; işlem yapılmadı.")
    return [str(x) for x in h][:50]


def _degisti(src: Path, dst: Path, icerik: bool) -> bool:
    if not dst.exists():
        return True
    ss, ds = src.stat(), dst.stat()
    if ss.st_size != ds.st_size:
        return True
    if icerik:
        return _hash(src) != _hash(dst)
    return abs(ss.st_mtime - ds.st_mtime) > 2.0


def _plan(p: dict):
    kp, hp = _yollar(p, True)
    haric = _haric(p)
    ic = _bool(p.get("icerik_karsilastir"))
    atla = hp if kp in hp.parents else None
    kaynak = _tara(kp, haric, atla)
    yeni, degisen, ayni = [], [], []
    for rel, src in sorted(kaynak.items()):
        dst = hp / rel
        if not dst.exists():
            yeni.append(rel)
        elif _degisti(src, dst, ic):
            degisen.append(rel)
        else:
            ayni.append(rel)
    return kp, hp, kaynak, yeni, degisen, ayni


def _ozet_liste(l, n=8):
    return ", ".join(l[:n]) + (f" ve {len(l) - n} dosya daha" if len(l) > n else "")


def _onizleme(p: dict) -> str:
    kp, hp, kaynak, yeni, degisen, ayni = _plan(p)
    toplam = sum(kaynak[r].stat().st_size for r in yeni + degisen)
    s = f"Önizleme (dosya yazılmadı): kaynakta {len(kaynak)} dosya; yeni {len(yeni)}, değişen {len(degisen)}, aynı {len(ayni)}. Kopyalanacak toplam {_boyut(toplam)}."
    if yeni:
        s += f" Yeni: {_ozet_liste(yeni)}."
    if degisen:
        s += f" Değişen: {_ozet_liste(degisen)}."
    return s + " Yedeklemek için islem=yedekle kullan."


def _yedekle(p: dict) -> str:
    kp, hp, kaynak, yeni, degisen, ayni = _plan(p)
    sakla = _bool(p.get("eski_surum_sakla"), True)
    hp.mkdir(parents=True, exist_ok=True)
    damga = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    kopya = 0
    bayt = 0
    saklanan = 0
    hatalar = []
    for rel in yeni + degisen:
        src = kaynak[rel]
        dst = hp / rel
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if rel in degisen and sakla and dst.exists():
                eski = hp / ESKI / damga / rel
                eski.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dst, eski)
                saklanan += 1
            shutil.copy2(src, dst)
            kopya += 1
            bayt += src.stat().st_size
        except OSError as e:
            hatalar.append(f"{rel} ({type(e).__name__})")
    s = (f"Yedekleme tamam: kaynak {kp}, hedef {hp}. Kaynakta {len(kaynak)} dosya; kopyalanan {kopya} (yeni {len(yeni)}, değişen {len(degisen)}), {_boyut(bayt)}; aynı olduğu için atlanan {len(ayni)}.")
    if saklanan:
        s += f" Ezilen {saklanan} dosyanın eski sürümü {ESKI}/{damga} altında saklandı."
    if hatalar:
        s += f" Kopyalanamayan {len(hatalar)} dosya: {_ozet_liste(hatalar, 5)}."
    return s + " Hiçbir dosya silinmedi. Yedek aynı diskteyse disk arızasına karşı koruma sağlamaz; harici diske ya da buluta da kopyala. Doğrulamak için islem=dogrula."


def _dogrula(p: dict) -> str:
    kp, hp = _yollar(p, False)
    haric = _haric(p)
    atla = hp if kp in hp.parents else None
    k = _tara(kp, haric, atla)
    h = _tara(hp, haric)
    eksik = [r for r in sorted(k) if r not in h]
    farkli = []
    for r in sorted(k):
        if r in h:
            if k[r].stat().st_size != h[r].stat().st_size or _hash(k[r]) != _hash(h[r]):
                farkli.append(r)
    fazla = [r for r in sorted(h) if r not in k]
    tamam = len(k) - len(eksik) - len(farkli)
    s = f"Doğrulama (SHA-256): kaynakta {len(k)} dosya, hedefte aynı olan {tamam}, eksik {len(eksik)}, farklı {len(farkli)}, hedefte fazla {len(fazla)}."
    if eksik:
        s += f" Eksik: {_ozet_liste(eksik)}."
    if farkli:
        s += f" Farklı: {_ozet_liste(farkli)}."
    if fazla:
        s += f" Fazla (kaynakta yok): {_ozet_liste(fazla)}."
    s += " Yedek kaynakla birebir aynı." if not (eksik or farkli) else " Yedek eksik ya da farklı; islem=yedekle ile tamamlanabilir."
    return s


def _geri_yukle(p: dict) -> str:
    yedek, hedef = _yollar(p, True)
    haric = _haric(p)
    uz = _bool(p.get("uzerine_yaz"))
    dosyalar = _tara(yedek, haric)
    kopya = atla = 0
    bayt = 0
    hatalar = []
    for rel, src in sorted(dosyalar.items()):
        dst = hedef / rel
        try:
            if dst.exists() and not uz:
                atla += 1
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
            kopya += 1
            bayt += src.stat().st_size
        except OSError as e:
            hatalar.append(f"{rel} ({type(e).__name__})")
    s = f"Geri yükleme: yedek {yedek} içinden {hedef} içine {kopya} dosya kopyalandı ({_boyut(bayt)}), var olduğu için atlanan {atla}."
    if hatalar:
        s += f" Kopyalanamayan {len(hatalar)}: {_ozet_liste(hatalar, 5)}."
    if atla and not uz:
        s += " Var olan dosyaların üzerine yazmak için uzerine_yaz true ver."
    return s + " Hiçbir dosya silinmedi."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"onizleme": _onizleme, "yedekle": _yedekle, "dogrula": _dogrula, "geri_yukle": _geri_yukle}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: onizleme, yedekle, dogrula, geri_yukle."
        return fn(p)
    except _Hata as e:
        return str(e)
    except OSError as exc:
        return f"Dosya işlemi tamamlanamadı: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
