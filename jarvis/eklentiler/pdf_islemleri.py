"""PDF işlemleri: sayfa sayısı, birleştirme, bölme, sayfa seçme, döndürme ve sıkıştırma (S064). pypdf, pypdfium2 ya da qpdf programı kullanılır."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

PLUGIN = {
    "name": "pdf_islemleri",
    "description": (
        "PDF dosyalarıyla çalışır. islem=bilgi: sayfa sayısı, dosya boyutu, şifreli mi. "
        "islem=birlestir: dosyalar listesini sırayla tek PDF yapar. "
        "islem=bol: sayfalar (ör. 1-3,5,8-) ile seçilen sayfaları yeni PDF yapar; her_sayfa true ise her sayfa ayrı dosya olur. "
        "islem=dondur: derece (90, 180, 270 ya da -90) ile tüm sayfaları ya da sayfalar ile seçilenleri döndürür. "
        "islem=sikistir: PDF yapısını yeniden sıkıştırır (qpdf ya da pypdf ile); resim çözünürlüğünü düşürmez, taranmış PDF çok küçülmeyebilir. "
        "Çıktı adı verilmezse kaynağın yanına _birlesik, _secim, _dondurulmus, _kucuk eki ile yazılır; var olan dosyanın üzerine yazılmaz (uzerine_yaz true ise yazar). Kaynak dosya değişmez, hiçbir şey silinmez. "
        "Yöntem sırası: pypdf, pypdfium2, qpdf programı; hiçbiri yoksa söylerim. Şifreli PDF işlenmez. Metin çıkarma için pdf_cizim_okuma kullanılır. "
        "Örnekler: 'a.pdf ve b.pdf yi birleştir', 'rapor.pdf nin 2 ile 5. sayfalarını ayır', 'taranmış.pdf 90 derece döndür', 'büyük.pdf küçült'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["bilgi", "birlestir", "bol", "dondur", "sikistir"], "description": "Yapılacak işlem."},
            "dosya": {"type": "string", "description": "Kaynak PDF yolu (bilgi, bol, dondur, sikistir)."},
            "dosyalar": {"type": "array", "description": "Birleştirilecek PDF yolları (sırayla).", "items": {"type": "string"}},
            "sayfalar": {"type": "string", "description": "Sayfa aralığı, 1'den başlar, ör. 1-3,5,8- (8 ve sonrası)."},
            "her_sayfa": {"type": "boolean", "description": "bol işleminde her sayfayı ayrı dosya yap."},
            "derece": {"type": "number", "description": "Döndürme açısı: 90, 180, 270 ya da -90."},
            "cikti": {"type": "string", "description": "Çıktı dosya yolu (isteğe bağlı)."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan çıktının üzerine yazmaya izin ver. Varsayılan hayır."},
            "yontem": {"type": "string", "enum": ["otomatik", "pypdf", "pypdfium2", "qpdf"], "description": "Kullanılacak yöntem. Varsayılan otomatik."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


MAKS_BOYUT = 500 * 1024 * 1024
MAKS_BIRLESTIRME = 200


def _boyut(n: float) -> str:
    for b in ("bayt", "KB", "MB", "GB"):
        if n < 1024 or b == "GB":
            return f"{int(n)} {b}" if b == "bayt" else f"{n:.1f} {b}".replace(".", ",")
        n /= 1024.0
    return ""


def _bool(v) -> bool:
    return v not in (None, "") and str(v).strip().lower() not in ("false", "hayır", "hayir", "0", "no")


def _qpdf():
    return shutil.which("qpdf")


def _arka_uc(yontem: str):
    """Kullanılabilir arka uç adı."""
    sira = ["pypdf", "pypdfium2", "qpdf"] if yontem in ("", "otomatik") else [yontem]
    for a in sira:
        if a == "pypdf":
            try:
                import pypdf  # type: ignore  # noqa: F401
                return a
            except Exception:
                continue
        if a == "pypdfium2":
            try:
                import pypdfium2  # type: ignore  # noqa: F401
                return a
            except Exception:
                continue
        if a == "qpdf" and _qpdf():
            return a
    raise _Hata("PDF işlemek için pypdf, pypdfium2 ya da qpdf programından biri gerekli, hiçbiri bulunamadı; işlem yapılmadı.")


def _kaynak(yol) -> Path:
    s = str(yol or "").strip()
    if not s:
        raise _Hata("PDF dosya yolu gerekli; işlem yapılmadı.")
    p = Path(s).expanduser()
    if not p.is_file():
        raise _Hata(f"{p.name} bulunamadı; işlem yapılmadı.")
    if p.stat().st_size > MAKS_BOYUT:
        raise _Hata(f"{p.name} 500 MB üstünde; işlem yapılmadı.")
    with open(p, "rb") as fh:
        if not fh.read(1024).lstrip().startswith(b"%PDF"):
            raise _Hata(f"{p.name} PDF görünmüyor; işlem yapılmadı.")
    return p


def _cikti(p: dict, kaynak: Path, ek: str, uzanti=".pdf") -> Path:
    c = str(p.get("cikti") or "").strip()
    yol = Path(c).expanduser() if c else kaynak.with_name(kaynak.stem + ek + uzanti)
    if yol.suffix.lower() != ".pdf":
        yol = yol.with_suffix(".pdf")
    if yol.exists() and not _bool(p.get("uzerine_yaz")):
        raise _Hata(f"{yol.name} zaten var; üzerine yazmadım. Farklı bir çıktı adı ver ya da üzerine yazmayı iste.")
    if yol.resolve() == kaynak.resolve():
        raise _Hata("Çıktı kaynak dosyayla aynı olamaz; işlem yapılmadı.")
    yol.parent.mkdir(parents=True, exist_ok=True)
    return yol


def _sayfa_sayisi(yol: Path, ab: str):
    """(sayfa_sayısı, şifreli_mi)"""
    if ab == "pypdf":
        import pypdf  # type: ignore
        try:
            r = pypdf.PdfReader(str(yol))
            if r.is_encrypted:
                return None, True
            return len(r.pages), False
        except Exception:
            raise _Hata(f"{yol.name} okunamadı (bozuk ya da desteklenmeyen PDF).")
    if ab == "pypdfium2":
        import pypdfium2 as pdfium  # type: ignore
        try:
            d = pdfium.PdfDocument(str(yol))
            n = len(d)
            d.close()
            return n, False
        except Exception as e:
            if "password" in str(e).lower():
                return None, True
            raise _Hata(f"{yol.name} okunamadı (bozuk, şifreli ya da desteklenmeyen PDF).")
    r = subprocess.run([_qpdf(), "--show-npages", str(yol)], capture_output=True, timeout=60)
    if r.returncode == 0:
        return int(r.stdout.decode().strip()), False
    if b"password" in r.stderr.lower() or b"encrypt" in r.stderr.lower():
        return None, True
    raise _Hata(f"{yol.name} okunamadı (bozuk ya da desteklenmeyen PDF).")


def _sayfa_listesi(metin: str, n: int):
    """'1-3,5,8-' -> 0 tabanlı sayfa dizini listesi."""
    s = str(metin or "").strip().replace(" ", "")
    if not s:
        raise _Hata("Sayfa aralığı gerekli (ör. 1-3,5,8-); işlem yapılmadı.")
    sonuc = []
    for parca in s.split(","):
        m = re.fullmatch(r"(\d*)(-?)(\d*)", parca)
        if not parca or not m or (not m.group(1) and not m.group(3)):
            raise _Hata(f"'{parca}' sayfa aralığı anlaşılamadı (ör. 1-3,5,8-); işlem yapılmadı.")
        a, tire, b = m.group(1), m.group(2), m.group(3)
        if not tire:
            lo = hi = int(a)
        else:
            lo = int(a) if a else 1
            hi = int(b) if b else n
        if lo < 1 or hi > n or lo > hi:
            raise _Hata(f"Sayfa aralığı {parca} geçersiz; belgede {n} sayfa var; işlem yapılmadı.")
        sonuc.extend(range(lo - 1, hi))
    return sonuc


def _sifreli_kontrol(yol: Path, ab: str) -> int:
    n, sifreli = _sayfa_sayisi(yol, ab)
    if sifreli:
        raise _Hata(f"{yol.name} şifreli; şifreli PDF işlenmiyor.")
    return n


def _yaz_secim(kaynaklar, hedef: Path, ab: str, dondur=None, sikistir=False):
    """kaynaklar: [(Path, [indeksler] ya da None=hepsi)]. dondur: derece. Tek çıktı yazar."""
    gecici = hedef.with_name(hedef.name + ".kismi")
    try:
        if ab == "pypdf":
            import pypdf  # type: ignore
            w = pypdf.PdfWriter()
            for yol, idx in kaynaklar:
                r = pypdf.PdfReader(str(yol))
                sayfalar = r.pages
                for i in (idx if idx is not None else range(len(sayfalar))):
                    pg = w.add_page(sayfalar[i])
                    if dondur:
                        pg.rotate(dondur % 360)
            if sikistir:
                for pg in w.pages:
                    try:
                        pg.compress_content_streams()
                    except Exception:
                        pass
                try:
                    w.compress_identical_objects(remove_identicals=True, remove_orphans=True)
                except Exception:
                    pass
            with open(gecici, "wb") as fh:
                w.write(fh)
        elif ab == "pypdfium2":
            import pypdfium2 as pdfium  # type: ignore
            yeni = pdfium.PdfDocument.new()
            for yol, idx in kaynaklar:
                d = pdfium.PdfDocument(str(yol))
                yeni.import_pages(d, idx)
                d.close()
            if dondur:
                for pg in yeni:
                    pg.set_rotation((pg.get_rotation() + dondur) % 360)
            yeni.save(str(gecici))
            yeni.close()
        else:
            q = _qpdf()
            args = [q]
            tek = len(kaynaklar) == 1
            if sikistir:
                args += ["--object-streams=generate", "--compress-streams=y", "--recompress-flate", "--compression-level=9"]
            if tek and kaynaklar[0][1] is None and not dondur:
                args += [str(kaynaklar[0][0]), str(gecici)]
            else:
                if tek:
                    yol, idx = kaynaklar[0]
                    args += [str(yol)]
                    sec = "1-z" if idx is None else ",".join(str(i + 1) for i in idx)
                    args += ["--pages", ".", sec, "--"]
                else:
                    args += ["--empty", "--pages"]
                    for yol, idx in kaynaklar:
                        args += [str(yol), "1-z" if idx is None else ",".join(str(i + 1) for i in idx)]
                    args += ["--"]
                if dondur:
                    args += [f"--rotate=+{dondur % 360}"]
                args += [str(gecici)]
            r = subprocess.run(args, capture_output=True, timeout=300)
            if r.returncode not in (0, 3):
                raise _Hata("qpdf işlemi tamamlayamadı (bozuk ya da şifreli PDF olabilir).")
        os.replace(gecici, hedef)
    except _Hata:
        _sil(gecici)
        raise
    except subprocess.TimeoutExpired:
        _sil(gecici)
        raise _Hata("İşlem zaman aşımına uğradı.")
    except Exception as e:
        _sil(gecici)
        raise _Hata(f"PDF işlenemedi ({type(e).__name__}); dosya bozuk ya da desteklenmeyen biçimde olabilir.")


def _sil(yol: Path):
    try:
        if yol.exists():
            yol.unlink()
    except OSError:
        pass


def _bilgi(p: dict) -> str:
    y = _kaynak(p.get("dosya"))
    ab = _arka_uc(str(p.get("yontem") or ""))
    n, sifreli = _sayfa_sayisi(y, ab)
    if sifreli:
        return f"{y.name}: {_boyut(y.stat().st_size)}, şifreli PDF; sayfa sayısı okunamadı ve işlem yapılamaz."
    return f"{y.name}: {n} sayfa, {_boyut(y.stat().st_size)} ({ab} ile okundu)."


def _birlestir(p: dict) -> str:
    ds = p.get("dosyalar")
    if isinstance(ds, str):
        ds = [x.strip() for x in ds.split(",") if x.strip()]
    if not isinstance(ds, list) or len(ds) < 2:
        raise _Hata("Birleştirmek için en az iki PDF yolu gerekli; işlem yapılmadı.")
    if len(ds) > MAKS_BIRLESTIRME:
        raise _Hata(f"En çok {MAKS_BIRLESTIRME} dosya birleştirilebilir; işlem yapılmadı.")
    ab = _arka_uc(str(p.get("yontem") or ""))
    yollar = [_kaynak(d) for d in ds]
    toplam = 0
    for y in yollar:
        toplam += _sifreli_kontrol(y, ab)
    hedef = _cikti(p, yollar[0], "_birlesik")
    _yaz_secim([(y, None) for y in yollar], hedef, ab)
    return f"{len(yollar)} PDF birleştirildi: {toplam} sayfa, {_boyut(hedef.stat().st_size)}. Dosya: {hedef}. Kaynaklar değişmedi ({ab} ile)."


def _bol(p: dict) -> str:
    y = _kaynak(p.get("dosya"))
    ab = _arka_uc(str(p.get("yontem") or ""))
    n = _sifreli_kontrol(y, ab)
    if _bool(p.get("her_sayfa")):
        if n > 500:
            raise _Hata("Her sayfayı ayrı dosya yapmak için sayfa sayısı 500 ya da daha az olmalı; işlem yapılmadı.")
        hedefler = []
        for i in range(n):
            h = y.with_name(f"{y.stem}_sayfa{i + 1}.pdf")
            if h.exists() and not _bool(p.get("uzerine_yaz")):
                raise _Hata(f"{h.name} zaten var; üzerine yazmadım. Hiçbir dosya yazılmadı.")
            hedefler.append(h)
        for i, h in enumerate(hedefler):
            _yaz_secim([(y, [i])], h, ab)
        return f"{y.name} {n} ayrı dosyaya bölündü ({y.stem}_sayfa1.pdf ... {y.stem}_sayfa{n}.pdf), klasör {y.parent}. Kaynak değişmedi."
    idx = _sayfa_listesi(p.get("sayfalar"), n)
    hedef = _cikti(p, y, "_secim")
    _yaz_secim([(y, idx)], hedef, ab)
    return f"{y.name} içinden {len(idx)} sayfa ayrıldı ({n} sayfadan). Dosya: {hedef}, {_boyut(hedef.stat().st_size)}. Kaynak değişmedi ({ab} ile)."


def _dondur(p: dict) -> str:
    y = _kaynak(p.get("dosya"))
    try:
        d = int(float(str(p.get("derece")).replace(",", ".")))
    except (TypeError, ValueError):
        raise _Hata("Döndürme açısı (90, 180, 270 ya da -90) gerekli; işlem yapılmadı.")
    if d % 90 != 0 or d % 360 == 0:
        raise _Hata("Döndürme açısı 90, 180, 270 ya da -90 olmalı; işlem yapılmadı.")
    d %= 360
    ab = _arka_uc(str(p.get("yontem") or ""))
    n = _sifreli_kontrol(y, ab)
    hedef = _cikti(p, y, "_dondurulmus")
    sec = str(p.get("sayfalar") or "").strip()
    if not sec:
        _yaz_secim([(y, None)], hedef, ab, dondur=d)
        return f"{y.name} tüm sayfalar {d} derece (saat yönünde) döndürüldü: {n} sayfa. Dosya: {hedef}. Kaynak değişmedi ({ab} ile)."
    idx = set(_sayfa_listesi(sec, n))
    # seçilenleri döndürmek için: dönenleri ve dönmeyenleri sırayla yaz
    gecici_parcalar = []
    try:
        if ab == "pypdf":
            import pypdf  # type: ignore
            r = pypdf.PdfReader(str(y))
            w = pypdf.PdfWriter()
            for i, pg in enumerate(r.pages):
                q = w.add_page(pg)
                if i in idx:
                    q.rotate(d)
            gecici = hedef.with_name(hedef.name + ".kismi")
            with open(gecici, "wb") as fh:
                w.write(fh)
            os.replace(gecici, hedef)
        elif ab == "pypdfium2":
            import pypdfium2 as pdfium  # type: ignore
            doc = pdfium.PdfDocument(str(y))
            for i in idx:
                pg = doc[i]
                pg.set_rotation((pg.get_rotation() + d) % 360)
            gecici = hedef.with_name(hedef.name + ".kismi")
            doc.save(str(gecici))
            doc.close()
            os.replace(gecici, hedef)
        else:
            gecici = hedef.with_name(hedef.name + ".kismi")
            aralik = ",".join(str(i + 1) for i in sorted(idx))
            r = subprocess.run([_qpdf(), f"--rotate=+{d}:{aralik}", str(y), str(gecici)], capture_output=True, timeout=300)
            if r.returncode not in (0, 3):
                raise _Hata("qpdf işlemi tamamlayamadı.")
            os.replace(gecici, hedef)
    except _Hata:
        _sil(hedef.with_name(hedef.name + ".kismi"))
        raise
    except Exception as e:
        _sil(hedef.with_name(hedef.name + ".kismi"))
        raise _Hata(f"PDF işlenemedi ({type(e).__name__}).")
    return f"{y.name} içinde {len(idx)} sayfa {d} derece (saat yönünde) döndürüldü ({n} sayfadan). Dosya: {hedef}. Kaynak değişmedi ({ab} ile)."


def _sikistir(p: dict) -> str:
    y = _kaynak(p.get("dosya"))
    ab = _arka_uc(str(p.get("yontem") or ""))
    if ab == "pypdfium2":
        # pypdfium2 sıkıştırma yapamaz: qpdf ya da pypdf dene
        ab = _arka_uc("pypdf") if _try("pypdf") else (_arka_uc("qpdf") if _qpdf() else None)
        if ab is None:
            raise _Hata("Sıkıştırma için pypdf ya da qpdf gerekli (pypdfium2 sıkıştıramaz); işlem yapılmadı.")
    _sifreli_kontrol(y, ab)
    hedef = _cikti(p, y, "_kucuk")
    _yaz_secim([(y, None)], hedef, ab, sikistir=True)
    onc, son = y.stat().st_size, hedef.stat().st_size
    s = f"{y.name} {_boyut(onc)} iken {hedef.name} {_boyut(son)} oldu"
    if son < onc:
        s += f" (yüzde {(1 - son / onc) * 100.0:.1f} küçüldü)".replace(".", ",")
    else:
        s += " (küçülmedi, dosya zaten sıkışık ya da resim ağırlıklı; kaynağı kullan)"
    return s + f". Dosya: {hedef}. Resim kalitesi değiştirilmedi ({ab} ile). Kaynak değişmedi."


def _try(ad: str) -> bool:
    try:
        if ad == "pypdf":
            import pypdf  # type: ignore  # noqa: F401
        return True
    except Exception:
        return False


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"bilgi": _bilgi, "birlestir": _birlestir, "bol": _bol, "dondur": _dondur, "sikistir": _sikistir}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: bilgi, birlestir, bol, dondur, sikistir."
        return fn(p)
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "İşlem zaman aşımına uğradı."
    except OSError as exc:
        return f"Dosya işlemi tamamlanamadı: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
