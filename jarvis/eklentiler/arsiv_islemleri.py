"""Arşiv işlemleri: zip, tar (gz, bz2, xz) listeleme, oluşturma ve güvenli çıkarma; 7z için sistemde 7z varsa (S063)."""

from __future__ import annotations

import fnmatch
import json
import os
import shutil
import subprocess
import tarfile
import zipfile
from pathlib import Path

PLUGIN = {
    "name": "arsiv_islemleri",
    "description": (
        "Arşiv dosyalarıyla çalışır. islem=listele: arşivin içeriği, dosya sayısı, açılmış toplam boyut ve sıkıştırma oranı. "
        "islem=olustur: dosya ve klasörlerden arşiv oluşturur; biçim çıktı adının uzantısından seçilir (.zip, .tar, .tar.gz, .tgz, .tar.bz2, .tar.xz, .7z yalnız sistemde 7z kuruluysa). "
        "islem=cikar: arşivi bir klasöre açar; yol sızdırma (../), mutlak yol ve sembolik bağ içeren girişleri reddeder, dosya sayısı ve açılmış boyut sınırını denetler, var olan dosyanın üzerine yazmaz (uzerine_yaz true ise yazar). "
        "haric listesi oluşturmada dosya adı kalıplarını (ör. *.tmp) atlar. Hiçbir işlem kaynak dosyayı silmez. "
        "Parolalı arşivler desteklenmez, parolalı zip açılmaz. "
        "Örnekler: 'proje.zip içinde ne var', 'Belgeler klasörünü yedek.tar.gz yap', 'arsivi masaüstüne aç'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["listele", "olustur", "cikar"], "description": "Yapılacak işlem."},
            "arsiv": {"type": "string", "description": "Arşiv dosya yolu (oluşturulacak ya da okunacak)."},
            "kaynaklar": {"type": "array", "description": "olustur için eklenecek dosya ve klasör yolları.", "items": {"type": "string"}},
            "hedef": {"type": "string", "description": "cikar için açılacak klasör (verilmezse arşiv adıyla aynı konumda klasör)."},
            "haric": {"type": "array", "description": "Oluştururken atlanacak ad kalıpları.", "items": {"type": "string"}},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan arşiv ya da dosyaların üzerine yazmaya izin ver. Varsayılan hayır."},
            "en_fazla_satir": {"type": "number", "description": "Listede en çok kaç giriş gösterilsin. Varsayılan 30."},
        },
        "required": ["islem", "arsiv"],
    },
}


class _Hata(Exception):
    pass


MAKS_GIRIS = 50000
MAKS_BOYUT = 8 * 1024 ** 3


def _f(x: float, nd: int = 1) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _boyut(n: float) -> str:
    for b in ("bayt", "KB", "MB", "GB", "TB"):
        if n < 1024 or b == "TB":
            return f"{int(n)} {b}" if b == "bayt" else f"{_f(n)} {b}"
        n /= 1024.0
    return ""


def _oran(arsiv: float, toplam: float) -> str:
    if toplam <= 0:
        return ""
    r = (1 - arsiv / toplam) * 100.0
    return f", sıkıştırma oranı yüzde {_f(r)}" if r >= 0 else ", arşiv veriden büyük (çok küçük dosyalarda normal)"


def _bool(v) -> bool:
    return v not in (None, "") and str(v).strip().lower() not in ("false", "hayır", "hayir", "0", "no")


def _tur(yol: Path) -> str:
    ad = yol.name.lower()
    if ad.endswith(".zip"):
        return "zip"
    if ad.endswith((".tar.gz", ".tgz")):
        return "tar.gz"
    if ad.endswith((".tar.bz2", ".tbz2")):
        return "tar.bz2"
    if ad.endswith((".tar.xz", ".txz")):
        return "tar.xz"
    if ad.endswith(".tar"):
        return "tar"
    if ad.endswith(".7z"):
        return "7z"
    raise _Hata("Arşiv uzantısı .zip, .tar, .tar.gz, .tgz, .tar.bz2, .tar.xz ya da .7z olmalı; işlem yapılmadı.")


def _yedi_z():
    return shutil.which("7z") or shutil.which("7za") or shutil.which("7zz")


def _giris_listesi(yol: Path):
    """[(ad, boyut, dizin_mi, bozuk_mu, sifreli_mi)]"""
    t = _tur(yol)
    if not yol.is_file():
        raise _Hata("Arşiv dosyası bulunamadı; işlem yapılmadı.")
    out = []
    if t == "zip":
        try:
            with zipfile.ZipFile(yol) as z:
                for i in z.infolist():
                    out.append((i.filename, i.file_size, i.is_dir(), False, bool(i.flag_bits & 0x1), i.compress_size))
        except zipfile.BadZipFile:
            raise _Hata("Zip dosyası bozuk ya da zip değil; okunamadı.")
    elif t == "7z":
        exe = _yedi_z()
        if not exe:
            raise _Hata("7z arşivleri için sistemde 7z programı gerekli, bulunamadı; işlem yapılmadı.")
        r = subprocess.run([exe, "l", "-slt", "-ba", str(yol)], capture_output=True, timeout=120)
        if r.returncode != 0:
            raise _Hata("7z arşivi okunamadı.")
        blok = {}
        for sat in r.stdout.decode("utf-8", errors="replace").splitlines() + [""]:
            if not sat.strip():
                if "Path" in blok:
                    out.append((blok["Path"], int(blok.get("Size") or 0), blok.get("Attributes", "").startswith("D"), False, blok.get("Encrypted") == "+", int(blok.get("Packed Size") or 0)))
                blok = {}
            elif " = " in sat:
                a, b = sat.split(" = ", 1)
                blok[a] = b
    else:
        try:
            with tarfile.open(yol, "r:*") as tf:
                for m in tf:
                    out.append((m.name, m.size, m.isdir(), m.issym() or m.islnk() or m.isdev(), False, m.size))
                    if len(out) > MAKS_GIRIS:
                        raise _Hata(f"Arşivde {MAKS_GIRIS} girişten fazla var; işlem yapılmadı.")
        except tarfile.TarError:
            raise _Hata("Tar arşivi bozuk ya da okunamadı.")
    if len(out) > MAKS_GIRIS:
        raise _Hata(f"Arşivde {MAKS_GIRIS} girişten fazla var; işlem yapılmadı.")
    return out


def _guvenli_ad(ad: str) -> bool:
    n = ad.replace("\\", "/")
    if n.startswith("/") or (len(n) > 1 and n[1] == ":"):
        return False
    return ".." not in n.split("/")


def _listele(p: dict) -> str:
    yol = Path(str(p.get("arsiv") or "").strip()).expanduser()
    giris = _giris_listesi(yol)
    lim = 30
    if p.get("en_fazla_satir") not in (None, ""):
        try:
            lim = max(1, min(int(float(p["en_fazla_satir"])), 500))
        except (TypeError, ValueError):
            raise _Hata("En fazla satır geçerli bir sayı olmalı; işlem yapılmadı.")
    dosyalar = [g for g in giris if not g[2]]
    toplam = sum(g[1] for g in dosyalar)
    sik = sum(g[5] for g in dosyalar)
    boyut_dosya = yol.stat().st_size
    s = (f"{yol.name}: {_tur(yol)} arşivi, {len(dosyalar)} dosya, {len(giris) - len(dosyalar)} klasör, açılmış toplam {_boyut(toplam)}, arşiv dosyası {_boyut(boyut_dosya)}"
         + _oran(boyut_dosya, toplam) + ". ")
    uyar = []
    if any(g[4] for g in giris):
        uyar.append("parolalı giriş var, açılamaz")
    if any(g[3] for g in giris):
        uyar.append("sembolik bağ ya da özel dosya var, açılırken atlanır")
    if any(not _guvenli_ad(g[0]) for g in giris):
        uyar.append("güvensiz yol (../ ya da mutlak yol) içeren giriş var, açılmaz")
    if uyar:
        s += "Uyarı: " + "; ".join(uyar) + ". "
    ad = [f"{g[0]} ({_boyut(g[1])})" for g in dosyalar[:lim]]
    if ad:
        s += "İçerik: " + ", ".join(ad) + (f" ve {len(dosyalar) - lim} dosya daha" if len(dosyalar) > lim else "") + "."
    return s


def _kaynak_dosyalari(kaynaklar, haric):
    liste = []
    for k in kaynaklar:
        kp = Path(str(k)).expanduser()
        if not kp.exists():
            raise _Hata(f"{kp.name} bulunamadı; işlem yapılmadı.")
        kok = kp.parent
        if kp.is_dir():
            for dp, dn, fn in os.walk(kp, followlinks=False):
                dn[:] = [d for d in dn if not any(fnmatch.fnmatch(d.lower(), h.lower()) for h in haric) and not (Path(dp) / d).is_symlink()]
                for f in fn:
                    y = Path(dp) / f
                    if y.is_symlink() or any(fnmatch.fnmatch(f.lower(), h.lower()) for h in haric):
                        continue
                    liste.append((y, y.relative_to(kok).as_posix()))
                    if len(liste) > MAKS_GIRIS:
                        raise _Hata(f"{MAKS_GIRIS} dosyadan fazlası eklenemez; işlem yapılmadı.")
            if not any(r.startswith(kp.name + "/") for _y, r in liste):
                liste.append((kp, kp.name + "/"))
        else:
            if not any(fnmatch.fnmatch(kp.name.lower(), h.lower()) for h in haric):
                liste.append((kp, kp.name))
    return liste


def _olustur(p: dict) -> str:
    yol = Path(str(p.get("arsiv") or "").strip()).expanduser()
    t = _tur(yol)
    kay = p.get("kaynaklar")
    if isinstance(kay, str):
        kay = [x.strip() for x in kay.split(",") if x.strip()]
    if not isinstance(kay, list) or not kay:
        raise _Hata("Eklenecek kaynaklar listesi gerekli; işlem yapılmadı.")
    haric = [str(x) for x in (p.get("haric") or [])][:50]
    if yol.exists() and not _bool(p.get("uzerine_yaz")):
        raise _Hata(f"{yol.name} zaten var; üzerine yazmadım. Farklı ad ver ya da üzerine yazmayı iste.")
    dos = _kaynak_dosyalari(kay, haric)
    # arşivin kendisini içine alma
    dos = [(y, r) for y, r in dos if y.resolve() != yol.resolve()]
    if not dos:
        raise _Hata("Eklenecek dosya bulunamadı (hepsi hariç tutulmuş olabilir); işlem yapılmadı.")
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_name(yol.name + ".kismi")
    try:
        if t == "zip":
            with zipfile.ZipFile(gecici, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for y, r in dos:
                    z.write(y, r)
        elif t == "7z":
            exe = _yedi_z()
            if not exe:
                raise _Hata("7z oluşturmak için sistemde 7z programı gerekli, bulunamadı; zip ya da tar.gz seç.")
            raise _Hata("7z oluşturma bu sürümde yalnız zip ve tar biçimleri için hazır; zip ya da tar.gz seç.")
        else:
            mod = {"tar": "w", "tar.gz": "w:gz", "tar.bz2": "w:bz2", "tar.xz": "w:xz"}[t]
            with tarfile.open(gecici, mod) as tf:
                for y, r in dos:
                    tf.add(y, arcname=r, recursive=False)
        os.replace(gecici, yol)
    except _Hata:
        raise
    except Exception:
        try:
            gecici.unlink()
        except OSError:
            pass
        raise
    dosya_say = sum(1 for y, r in dos if y.is_file())
    top = sum(y.stat().st_size for y, r in dos if y.is_file())
    az = yol.stat().st_size
    return (f"{yol.name} oluşturuldu ({t}): {dosya_say} dosya, {_boyut(top)} veri, arşiv {_boyut(az)}"
            + _oran(az, top) + f". Konum: {yol}. Kaynak dosyalar değişmedi.")


def _cikar(p: dict) -> str:
    yol = Path(str(p.get("arsiv") or "").strip()).expanduser()
    t = _tur(yol)
    giris = _giris_listesi(yol)
    if any(g[4] for g in giris):
        raise _Hata("Arşivde parolalı giriş var; parolalı arşivler desteklenmiyor, açılmadı.")
    toplam = sum(g[1] for g in giris if not g[2])
    if toplam > MAKS_BOYUT:
        raise _Hata(f"Açılmış toplam boyut {_boyut(toplam)}, sınır {_boyut(MAKS_BOYUT)}; açılmadı.")
    hedef = Path(str(p.get("hedef") or "").strip()).expanduser() if str(p.get("hedef") or "").strip() else yol.with_name(yol.name.split(".")[0])
    hedef = hedef.resolve()
    uz = _bool(p.get("uzerine_yaz"))
    hedef.mkdir(parents=True, exist_ok=True)
    acilan = atlanan = reddedilen = 0
    bayt = 0

    def yaz_hedef(ad: str):
        n = ad.replace("\\", "/")
        if not _guvenli_ad(n):
            return None
        h = (hedef / n).resolve()
        if hedef != h and hedef not in h.parents:
            return None
        return h

    if t == "7z":
        exe = _yedi_z()
        if not exe:
            raise _Hata("7z arşivleri için sistemde 7z programı gerekli, bulunamadı; işlem yapılmadı.")
        if any(not _guvenli_ad(g[0]) for g in giris):
            raise _Hata("Arşivde güvensiz yol içeren giriş var; açılmadı.")
        r = subprocess.run([exe, "x", "-y" if uz else "-aos", f"-o{hedef}", str(yol)], capture_output=True, timeout=600)
        if r.returncode not in (0, 1):
            raise _Hata("7z arşivi açılamadı.")
        return f"{yol.name} {hedef} klasörüne açıldı (7z ile, {len([g for g in giris if not g[2]])} dosya). " + ("Var olan dosyalar ezildi." if uz else "Var olan dosyalar atlandı.")
    if t == "zip":
        with zipfile.ZipFile(yol) as z:
            for i in z.infolist():
                h = yaz_hedef(i.filename)
                if h is None:
                    reddedilen += 1
                    continue
                if i.is_dir():
                    h.mkdir(parents=True, exist_ok=True)
                    continue
                if (i.external_attr >> 16) & 0o170000 == 0o120000:
                    reddedilen += 1
                    continue
                if h.exists() and not uz:
                    atlanan += 1
                    continue
                h.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as src, open(h, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                acilan += 1
                bayt += i.file_size
    else:
        with tarfile.open(yol, "r:*") as tf:
            for m in tf:
                if m.issym() or m.islnk() or m.isdev() or m.isfifo():
                    reddedilen += 1
                    continue
                h = yaz_hedef(m.name)
                if h is None:
                    reddedilen += 1
                    continue
                if m.isdir():
                    h.mkdir(parents=True, exist_ok=True)
                    continue
                if h.exists() and not uz:
                    atlanan += 1
                    continue
                h.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(m)
                if src is None:
                    continue
                with src, open(h, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                acilan += 1
                bayt += m.size
    s = f"{yol.name} {hedef} klasörüne açıldı: {acilan} dosya ({_boyut(bayt)}), var olduğu için atlanan {atlanan}."
    if reddedilen:
        s += f" Güvenlik nedeniyle (güvensiz yol, sembolik bağ ya da özel dosya) reddedilen {reddedilen} giriş."
    if atlanan and not uz:
        s += " Var olanların üzerine yazmak için uzerine_yaz true ver."
    return s


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        if not str(p.get("arsiv") or "").strip():
            return "Arşiv dosya yolu gerekli; işlem yapılmadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"listele": _listele, "olustur": _olustur, "cikar": _cikar}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: listele, olustur, cikar."
        return fn(p)
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "İşlem zaman aşımına uğradı."
    except OSError as exc:
        return f"Dosya işlemi tamamlanamadı: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
