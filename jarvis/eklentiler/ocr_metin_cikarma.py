"""OCR: görselden ve taranmış PDF'den Tesseract ile metin çıkarma, güven oranı (S065). Tesseract programı gerekir; PDF için pypdfium2 ya da pdftoppm."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

PLUGIN = {
    "name": "ocr_metin_cikarma",
    "description": (
        "Görsellerden (png, jpg, jpeg, tif, tiff, bmp, gif, webp) ve taranmış PDF lerden OCR ile metin okur. "
        "islem=metin: dosya (görsel ya da PDF) için metni ve ortalama güven oranını verir; PDF için sayfa (tek sayfa) ya da en_fazla_sayfa (varsayılan 10) ile sınırlanır. "
        "islem=diller: kurulu OCR dillerini söyler. islem=kontrol: Tesseract kurulu mu, sürüm ve diller. "
        "dil verilmezse tur+eng (kuruluysa), yoksa eng, yoksa kurulu ilk dil kullanılır; Türkçe için 'tur' dil paketi kurulu olmalıdır. "
        "psm (sayfa bölümleme): 3 otomatik (varsayılan), 6 tek blok, 7 tek satır, 11 dağınık metin. kaydet verilirse metni .txt dosyasına yazar (var olanın üzerine yazmaz). "
        "Örnekler: 'fotoğraftaki yazıyı oku', 'taranmış sözleşme.pdf nin ilk 3 sayfasını oku', 'OCR dilleri'. "
        "Tesseract (programı) ayrıca kurulmalıdır (Windows için UB Mannheim sürümü); yoksa nasıl kurulacağını söylerim. El yazısı, düşük çözünürlük ve eğik taramada hata oranı yüksektir; güven oranı düşükse sonucu görselle kontrol et. Okunan metin ağ üzerinden gönderilmez."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["metin", "diller", "kontrol"], "description": "Yapılacak işlem."},
            "dosya": {"type": "string", "description": "Görsel ya da PDF yolu."},
            "dil": {"type": "string", "description": "OCR dili, ör. tur, eng, tur+eng."},
            "sayfa": {"type": "number", "description": "PDF için tek sayfa numarası (1'den başlar)."},
            "en_fazla_sayfa": {"type": "number", "description": "PDF için en çok kaç sayfa okunsun. Varsayılan 10, en çok 50."},
            "dpi": {"type": "number", "description": "PDF sayfalarını görsele çevirme çözünürlüğü. Varsayılan 200 (100 ile 400)."},
            "psm": {"type": "number", "description": "Sayfa bölümleme kipi (3, 4, 6, 7, 11, 12). Varsayılan 3."},
            "en_fazla_karakter": {"type": "number", "description": "Yanıtta gösterilecek en çok karakter. Varsayılan 4000."},
            "kaydet": {"type": "string", "description": "Metni yazmak için .txt dosya yolu (isteğe bağlı)."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_GORSEL = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".gif", ".webp"}
_TESS_YOLLARI = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]


def _tesseract() -> str:
    e = os.environ.get("TESSERACT_CMD")
    if e and Path(e).is_file():
        return e
    w = shutil.which("tesseract")
    if w:
        return w
    for y in _TESS_YOLLARI:
        if Path(y).is_file():
            return y
    raise _Hata("Tesseract OCR programı bulunamadı. Windows için UB Mannheim Tesseract sürümünü kur (Türkçe dil paketi dahil) ya da TESSERACT_CMD ortam değişkenini programın yoluna ayarla; okuma yapılmadı.")


def _calistir(args, giris=None, sure=180):
    return subprocess.run(args, capture_output=True, timeout=sure)


def _diller(exe: str):
    r = _calistir([exe, "--list-langs"], sure=30)
    metin = (r.stdout or b"").decode("utf-8", errors="replace") + (r.stderr or b"").decode("utf-8", errors="replace")
    return [s.strip() for s in metin.splitlines()[1:] if s.strip() and not s.startswith("List of") and " " not in s.strip()]


def _dil_sec(exe: str, istenen) -> str:
    kurulu = _diller(exe)
    if istenen:
        d = str(istenen).strip()
        if not re.fullmatch(r"[A-Za-z_]+(\+[A-Za-z_]+)*", d):
            raise _Hata("Dil kodu tur, eng ya da tur+eng gibi olmalı; okuma yapılmadı.")
        eksik = [x for x in d.split("+") if x not in kurulu]
        if eksik:
            raise _Hata(f"Dil paketi kurulu değil: {', '.join(eksik)}. Kurulu diller: {', '.join(kurulu) or 'yok'}; okuma yapılmadı.")
        return d
    if "tur" in kurulu and "eng" in kurulu:
        return "tur+eng"
    if "eng" in kurulu:
        return "eng"
    if kurulu:
        return kurulu[0]
    raise _Hata("Kurulu OCR dili bulunamadı; okuma yapılmadı.")


def _say(v, etiket, vars_, lo, hi):
    if v in (None, ""):
        return vars_
    try:
        x = int(float(str(v).replace(",", ".")))
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; okuma yapılmadı.")
    if x < lo or x > hi:
        raise _Hata(f"{etiket} {lo} ile {hi} arasında olmalı; okuma yapılmadı.")
    return x


def _tsv_metin(tsv: str):
    """Tesseract TSV çıktısından (metin, ortalama güven, kelime sayısı)."""
    satirlar = {}
    sira = []
    guvenler = []
    for sat in tsv.splitlines()[1:]:
        c = sat.split("\t")
        if len(c) < 12:
            continue
        try:
            seviye, blok, par, satir, conf = int(c[0]), int(c[2]), int(c[3]), int(c[4]), float(c[10])
        except ValueError:
            continue
        kelime = c[11].strip()
        if seviye != 5 or not kelime or conf < 0:
            continue
        k = (blok, par, satir)
        if k not in satirlar:
            satirlar[k] = []
            sira.append(k)
        satirlar[k].append(kelime)
        guvenler.append(conf)
    cikti = []
    onceki = None
    for k in sira:
        if onceki is not None and (k[0], k[1]) != (onceki[0], onceki[1]):
            cikti.append("")
        cikti.append(" ".join(satirlar[k]))
        onceki = k
    return "\n".join(cikti), (sum(guvenler) / len(guvenler) if guvenler else None), len(guvenler)


def _ocr_gorsel(exe: str, yol: Path, dil: str, psm: int):
    r = _calistir([exe, str(yol), "stdout", "-l", dil, "--psm", str(psm), "tsv"])
    if r.returncode != 0:
        raise _Hata("Tesseract görseli okuyamadı (görsel bozuk ya da desteklenmeyen biçimde olabilir).")
    return _tsv_metin(r.stdout.decode("utf-8", errors="replace"))


def _pdf_sayfalari(yol: Path, sayfalar, dpi: int, dizin: Path):
    """Verilen sayfaları (1 tabanlı) PNG olarak dizine yazar, [(sayfa_no, Path)] döndürür."""
    sonuc = []
    try:
        import pypdfium2 as pdfium  # type: ignore
    except Exception:
        pdfium = None
    if pdfium is not None:
        try:
            doc = pdfium.PdfDocument(str(yol))
        except Exception as e:
            if "password" in str(e).lower():
                raise _Hata("PDF şifreli; okunamadı.")
            raise _Hata("PDF açılamadı (bozuk ya da desteklenmeyen biçim).")
        try:
            n = len(doc)
            hedef = [s for s in sayfalar(n)]
            for s in hedef:
                bm = doc[s - 1].render(scale=dpi / 72.0)
                p = dizin / f"s{s}.png"
                bm.to_pil().save(p)
                sonuc.append((s, p))
        finally:
            doc.close()
        return sonuc, n
    ppm = shutil.which("pdftoppm")
    if ppm:
        r = _calistir(["pdfinfo", str(yol)], sure=30) if shutil.which("pdfinfo") else None
        n = 0
        if r is not None and r.returncode == 0:
            m = re.search(rb"Pages:\s+(\d+)", r.stdout)
            n = int(m.group(1)) if m else 0
        if not n:
            raise _Hata("PDF sayfa sayısı okunamadı; okuma yapılmadı.")
        for s in sayfalar(n):
            pre = dizin / f"s{s}"
            r = _calistir([ppm, "-r", str(dpi), "-f", str(s), "-l", str(s), "-png", str(yol), str(pre)], sure=120)
            if r.returncode != 0:
                raise _Hata("PDF sayfası görsele çevrilemedi.")
            bulunan = sorted(dizin.glob(f"s{s}-*.png"))
            if not bulunan:
                raise _Hata("PDF sayfası görsele çevrilemedi.")
            sonuc.append((s, bulunan[0]))
        return sonuc, n
    raise _Hata("PDF okumak için pypdfium2 paketi ya da pdftoppm (poppler) gerekli, ikisi de bulunamadı; okuma yapılmadı.")


def _metin(p: dict) -> str:
    exe = _tesseract()
    yol = Path(str(p.get("dosya") or "").strip()).expanduser()
    if not str(p.get("dosya") or "").strip():
        raise _Hata("Görsel ya da PDF dosya yolu gerekli; okuma yapılmadı.")
    if not yol.is_file():
        raise _Hata("Dosya bulunamadı; okuma yapılmadı.")
    if yol.stat().st_size > 200 * 1024 * 1024:
        raise _Hata("Dosya 200 MB üstünde; okuma yapılmadı.")
    dil = _dil_sec(exe, p.get("dil"))
    psm = _say(p.get("psm"), "psm", 3, 0, 13)
    lim = _say(p.get("en_fazla_karakter"), "En fazla karakter", 4000, 200, 50000)
    uz = yol.suffix.lower()
    parcalar = []
    guvenler = []
    kelime = 0
    ek = ""
    if uz == ".pdf":
        dpi = _say(p.get("dpi"), "dpi", 200, 100, 400)
        tek = _say(p.get("sayfa"), "Sayfa", None, 1, 100000)
        mx = _say(p.get("en_fazla_sayfa"), "En fazla sayfa", 10, 1, 50)

        def secim(n):
            if tek is not None:
                if tek > n:
                    raise _Hata(f"PDF {n} sayfa; {tek}. sayfa yok; okuma yapılmadı.")
                return [tek]
            return list(range(1, min(n, mx) + 1))

        with tempfile.TemporaryDirectory() as td:
            sayfalar, n = _pdf_sayfalari(yol, secim, dpi, Path(td))
            for no, img in sayfalar:
                t, g, k = _ocr_gorsel(exe, img, dil, psm)
                parcalar.append(f"--- Sayfa {no} ---\n{t}" if t.strip() else f"--- Sayfa {no} ---\n(metin bulunamadı)")
                if g is not None:
                    guvenler.append((g, k))
                kelime += k
        if tek is None and n > mx:
            ek = f" PDF {n} sayfa; ilk {mx} sayfa okundu, devamı için sayfa ya da en_fazla_sayfa ver."
        kaynak = f"PDF ({len(sayfalar)} sayfa okundu)"
    elif uz in _GORSEL:
        t, g, k = _ocr_gorsel(exe, yol, dil, psm)
        parcalar.append(t)
        if g is not None:
            guvenler.append((g, k))
        kelime = k
        kaynak = "görsel"
    else:
        raise _Hata("Dosya türü desteklenmiyor; png, jpg, tif, bmp, gif, webp ya da pdf olmalı; okuma yapılmadı.")
    metin = re.sub(r"\n{3,}", "\n\n", "\n".join(parcalar)).strip()
    if not metin or kelime == 0 or re.fullmatch(r"(--- Sayfa \d+ ---\n\(metin bulunamadı\)\n?)+", metin):
        return f"{yol.name} ({kaynak}, dil {dil}) içinde okunabilir metin bulunamadı. Çözünürlük düşük, görsel boş ya da dil yanlış olabilir; dpi ya da psm değerini değiştirip tekrar dene."
    ort = sum(g * k for g, k in guvenler) / max(1, sum(k for _g, k in guvenler))
    s = f"{yol.name} ({kaynak}, dil {dil}): {kelime} sözcük okundu, ortalama güven yüzde {ort:.0f}."
    if ort < 60:
        s += " Güven düşük, metni görselle kontrol et."
    s += ek
    kayit = str(p.get("kaydet") or "").strip()
    if kayit:
        ky = Path(kayit).expanduser()
        if ky.suffix.lower() != ".txt":
            ky = ky.with_suffix(".txt")
        if ky.exists():
            raise _Hata(f"{ky.name} zaten var; üzerine yazmadım. Farklı bir ad ver; okuma sonucu: {metin[:lim]}")
        ky.parent.mkdir(parents=True, exist_ok=True)
        ky.write_text(metin + "\n", encoding="utf-8", newline="\n")
        s += f" Metin {ky} dosyasına yazıldı."
    gorunen = metin[:lim]
    s += "\nMetin:\n" + gorunen + (f"\n(Metin {len(metin)} karakter, ilk {lim} karakter gösterildi.)" if len(metin) > lim else "")
    return s


def _diller_islem(p: dict) -> str:
    exe = _tesseract()
    d = _diller(exe)
    return "Kurulu OCR dilleri: " + (", ".join(d) if d else "yok") + (". Türkçe (tur) kurulu değil; Türkçe karakterler hatalı okunur." if "tur" not in d else ". Türkçe (tur) kurulu.")


def _kontrol(p: dict) -> str:
    try:
        exe = _tesseract()
    except _Hata as e:
        return str(e)
    r = _calistir([exe, "--version"], sure=30)
    sur = ((r.stdout or b"") + (r.stderr or b"")).decode("utf-8", errors="replace").splitlines()
    d = _diller(exe)
    try:
        import pypdfium2  # type: ignore  # noqa: F401
        pdf = "pypdfium2 ile"
    except Exception:
        pdf = "pdftoppm ile" if shutil.which("pdftoppm") else "yok (PDF okunamaz)"
    return f"Tesseract kurulu: {sur[0] if sur else 'sürüm okunamadı'}. Diller: {', '.join(d)}. PDF desteği: {pdf}."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"metin": _metin, "diller": _diller_islem, "kontrol": _kontrol}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: metin, diller, kontrol."
        return fn(p)
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "OCR zaman aşımına uğradı; dpi ya da sayfa sayısını düşür."
    except OSError as exc:
        return f"Dosya işlemi tamamlanamadı: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
