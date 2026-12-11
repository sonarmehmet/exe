"""Sistem bakım ve temizlik: disk durumu, geçici dosya taraması, onaylı temizlik, büyük dosyalar, başlangıç programları (S071)."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

PLUGIN = {
    "name": "sistem_bakim_temizlik",
    "description": (
        "Bilgisayar bakımı. islem=disk: sürücülerin toplam/kullanılan/boş alanı (yol verilirse o sürücü). "
        "islem=tara: geçici dosya klasörlerinin (kullanıcı temp ve istenirse ek klasör) boyutunu ve eski dosya sayısını gösterir, hiçbir şey silmez. "
        "islem=temizle: geçici klasördeki en az gun (varsayılan 7) gündür değişmemiş dosyaları siler; onay true verilmedikçe yalnız ne silineceğini söyler. "
        "Yalnızca temp klasörleri ve kullanıcının açıkça verdiği klasör (klasor) içinde çalışır; kullanımda olan dosyalar atlanır; klasörler silinmez, sadece dosyalar. "
        "islem=buyuk: bir klasördeki en büyük dosyalar (adet, varsayılan 15; klasor gerekli). "
        "islem=baslangic: bilgisayar açılırken başlayan programların listesi (Windows kayıt defteri Run ve Başlangıç klasörü; Linux autostart); sadece listeler. "
        "Örnekler: 'diskte ne kadar yer var', 'geçici dosyaları tara', 'temp'i temizle onaylıyorum', 'Downloads içindeki en büyük dosyalar', 'açılışta ne başlıyor'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["disk", "tara", "temizle", "buyuk", "baslangic"], "description": "Yapılacak işlem."},
            "yol": {"type": "string", "description": "disk için sürücü ya da klasör yolu."},
            "klasor": {"type": "string", "description": "tara/temizle için ek klasör, buyuk için taranacak klasör."},
            "gun": {"type": "number", "description": "Bu kadar günden eski dosyalar (varsayılan 7)."},
            "adet": {"type": "number", "description": "buyuk için kaç dosya (1-100)."},
            "onay": {"type": "boolean", "description": "temizle için silme onayı."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _boyut(n: float) -> str:
    n = float(n)
    for b in ("bayt", "KB", "MB", "GB", "TB"):
        if n < 1024 or b == "TB":
            return (f"{int(n)} {b}" if b == "bayt" else f"{n:.1f} {b}".replace(".", ","))
        n /= 1024
    return str(n)


def _sayi(v, varsayilan, alt, ust, ad):
    if v in (None, ""):
        return varsayilan
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        raise _Hata(f"{ad} sayı olmalı; işlem yapılmadı.")
    if not alt <= x <= ust:
        raise _Hata(f"{ad} {alt} ile {ust} arasında olmalı; işlem yapılmadı.")
    return x


def _bool(v) -> bool:
    return v is True or (v not in (None, "", False) and str(v).strip().lower() in ("true", "evet", "1", "yes"))


def _t(v, n=150) -> str:
    return "".join(c if c not in "|#*\t\r\n" else " " for c in str(v))[:n].strip()


def _templer() -> list:
    adaylar = [tempfile.gettempdir(), os.environ.get("TEMP"), os.environ.get("TMP")]
    sonuc, gor = [], set()
    for a in adaylar:
        if a and Path(a).is_dir():
            r = str(Path(a).resolve())
            if r not in gor:
                gor.add(r)
                sonuc.append(Path(r))
    return sonuc


def _kokler(p: dict) -> list:
    k = _templer()
    ek = str(p.get("klasor") or "").strip()
    if ek:
        d = Path(ek).expanduser()
        if not d.is_dir():
            raise _Hata("Verilen klasör bulunamadı; işlem yapılmadı.")
        r = d.resolve()
        if len(r.parts) <= 2:
            raise _Hata("Sürücü ya da üst düzey klasör taranamaz/temizlenemez; daha özel bir klasör ver. İşlem yapılmadı.")
        if r not in k:
            k.append(r)
    return k


def _dosyalar(kok: Path):
    for d, _alt, dosyalar in os.walk(kok, followlinks=False):
        for f in dosyalar:
            yol = Path(d) / f
            try:
                if yol.is_symlink():
                    continue
                st = yol.stat()
                yield yol, st.st_size, st.st_mtime
            except OSError:
                continue


def _disk(p: dict) -> str:
    yol = str(p.get("yol") or "").strip()
    if yol:
        yollar = [yol]
    elif sys.platform.startswith("win"):
        yollar = [f"{c}:\\" for c in "CDEFGH" if Path(f"{c}:\\").exists()]
    else:
        yollar = ["/"]
    sat = []
    for y in yollar:
        try:
            u = shutil.disk_usage(y)
        except OSError:
            if yol:
                raise _Hata("Yol okunamadı; işlem yapılmadı.")
            continue
        oran = u.used * 100 / u.total if u.total else 0
        sat.append(f"{_t(y, 60)}: toplam {_boyut(u.total)}, kullanılan {_boyut(u.used)} (%{oran:.0f}), boş {_boyut(u.free)}")
    if not sat:
        return "Disk bilgisi alınamadı."
    uyari = " Boş alan az; temizlik önerilir." if any(shutil.disk_usage(y).free * 100 / max(shutil.disk_usage(y).total, 1) < 10 for y in yollar if Path(y).exists()) else ""
    return "Disk durumu:\n" + "\n".join(sat) + uyari


def _tara(p: dict) -> str:
    gun = _sayi(p.get("gun"), 7, 0, 3650, "Gün")
    sinir = time.time() - gun * 86400
    sat = []
    tp = te = 0
    for k in _kokler(p):
        n = bs = en = eb = 0
        for _y, s, m in _dosyalar(k):
            n += 1
            bs += s
            if m < sinir:
                en += 1
                eb += s
        tp += bs
        te += eb
        sat.append(f"{_t(k, 80)}: {n} dosya, {_boyut(bs)}; {int(gun)} günden eski {en} dosya ({_boyut(eb)})")
    return ("Tarama sonucu (hiçbir şey silinmedi):\n" + "\n".join(sat) +
            f"\nToplam {_boyut(tp)}; temizlenebilecek (eski) yaklaşık {_boyut(te)}. Silmek için islem=temizle ve onay true kullan.")


def _temizle(p: dict) -> str:
    gun = _sayi(p.get("gun"), 7, 1, 3650, "Gün")
    sinir = time.time() - gun * 86400
    aday = []
    for k in _kokler(p):
        for y, s, m in _dosyalar(k):
            if m < sinir:
                aday.append((y, s))
    toplam = sum(s for _y, s in aday)
    if not aday:
        return f"{int(gun)} günden eski silinecek dosya yok."
    if not _bool(p.get("onay")):
        return (f"Önizleme (hiçbir şey silinmedi): {int(gun)} günden eski {len(aday)} dosya, toplam {_boyut(toplam)} silinecek. "
                "Silinenler geri dönüşüm kutusuna gitmez. Onaylıyorsan onay true ile tekrar iste.")
    silinen = atlanan = kazanc = 0
    for y, s in aday:
        try:
            y.unlink()
            silinen += 1
            kazanc += s
        except OSError:
            atlanan += 1
    return f"{silinen} dosya silindi, {_boyut(kazanc)} yer açıldı; {atlanan} dosya kullanımda ya da izin yok olduğu için atlandı."


def _buyuk(p: dict) -> str:
    k = str(p.get("klasor") or "").strip()
    if not k:
        raise _Hata("Klasör (klasor) gerekli; işlem yapılmadı.")
    d = Path(k).expanduser()
    if not d.is_dir():
        raise _Hata("Klasör bulunamadı; işlem yapılmadı.")
    n = int(_sayi(p.get("adet"), 15, 1, 100, "Adet"))
    liste = sorted(((s, y) for y, s, _m in _dosyalar(d)), key=lambda x: -x[0])[:n]
    if not liste:
        return "Klasörde dosya yok."
    kok = d.resolve()
    sat = []
    for s, y in liste:
        try:
            goreli = y.resolve().relative_to(kok)
        except ValueError:
            goreli = y
        sat.append(f"{_boyut(s)}  {_t(goreli, 120)}")
    return f"{d.name} içindeki en büyük {len(liste)} dosya:\n" + "\n".join(sat)


def _baslangic(p: dict) -> str:
    sat = []
    if sys.platform.startswith("win"):
        try:
            import winreg  # type: ignore
            for ad, kok in (("Kullanıcı", winreg.HKEY_CURRENT_USER), ("Sistem", winreg.HKEY_LOCAL_MACHINE)):
                try:
                    with winreg.OpenKey(kok, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
                        i = 0
                        while True:
                            try:
                                a, v, _t2 = winreg.EnumValue(k, i)
                            except OSError:
                                break
                            sat.append(f"{ad}: {_t(a, 50)} -> {_t(v, 100)}")
                            i += 1
                except OSError:
                    continue
        except ImportError:
            pass
        ap = os.environ.get("APPDATA")
        if ap:
            kl = Path(ap) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"
            if kl.is_dir():
                for f in sorted(kl.iterdir()):
                    sat.append(f"Başlangıç klasörü: {_t(f.name, 80)}")
    else:
        kl = Path.home() / ".config" / "autostart"
        if kl.is_dir():
            for f in sorted(kl.glob("*.desktop")):
                sat.append(f"Autostart: {_t(f.name, 80)}")
    if not sat:
        return "Başlangıçta çalışan kayıt bulunamadı."
    return f"Açılışta başlayan {len(sat)} kayıt (yalnız listelendi, değiştirilmedi; kapatmak için Görev Yöneticisi > Başlangıç sekmesi):\n" + "\n".join(sat)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"disk": _disk, "tara": _tara, "temizle": _temizle, "buyuk": _buyuk, "baslangic": _baslangic}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: disk, tara, temizle, buyuk, baslangic."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
