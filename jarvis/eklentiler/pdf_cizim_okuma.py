"""PDF çizimden metin, antet bilgisi ve tablo çıkarma (S056). pdftotext, pypdf ya da PyMuPDF varsa onları, yoksa yerleşik basit çözücüyü kullanır."""

from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import zlib
from pathlib import Path

PLUGIN = {
    "name": "pdf_cizim_okuma",
    "description": (
        "PDF teknik resim ya da dokümandan metin, antet (başlık bloğu) bilgisi ve tablo çıkarır. "
        "islem=metin: sayfa metnini düzeni koruyarak verir (sayfa belirtilebilir). "
        "islem=antet: çizim no, parça adı, malzeme, ölçek, tarih, çizen, kontrol, onay, revizyon, ağırlık, sayfa, proje, genel tolerans gibi alanları bulur; bulunamayanı söyler. "
        "islem=tablo: parça listesi ya da metraj gibi sütunlu satırları ayırır (poz, ad, adet, malzeme vb.). "
        "islem=bilgi: sayfa sayısı ve metin katmanı olup olmadığı. "
        "Örnekler: 'cizim.pdf antet bilgisi', 'PDF 2. sayfa metni', 'parça listesi tablosu çıkar'. "
        "Yöntem sırası: pdftotext, pypdf, PyMuPDF, yoksa yerleşik çözücü (yalnız sade kodlamalı, sıkıştırılmış ya da düz metin katmanı). "
        "Taranmış (resim) PDF de metin katmanı yoktur; bu durumda OCR gerekir ve bunu söylerim. Vektör çizimin içindeki yazı çizgiye çevrilmişse okunamaz. Alan eşleştirme etiket yazımına dayanır, çıkan değeri resimle kontrol et."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["metin", "antet", "tablo", "bilgi"], "description": "Yapılacak işlem."},
            "dosya": {"type": "string", "description": "PDF dosya yolu."},
            "sayfa": {"type": "number", "description": "Tek sayfa numarası (1'den başlar). Boşsa tüm sayfalar."},
            "en_fazla_satir": {"type": "number", "description": "Metin ve tabloda en çok kaç satır dönsün. Varsayılan 60."},
            "yontem": {"type": "string", "enum": ["otomatik", "pdftotext", "pypdf", "pymupdf", "yerlesik"], "description": "Okuma yöntemi. Varsayılan otomatik."},
        },
        "required": ["islem", "dosya"],
    },
}


class _Hata(Exception):
    pass


MAKS_BOYUT = 120 * 1024 * 1024
MAKS_SAYFA = 300


def _f(x: float, nd: int = 0) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


# ---------- yerleşik çözücü ----------

_NESNE = re.compile(rb"(\d+)\s+(\d+)\s+obj\b(.*?)\bendobj", re.S)
_AKIS = re.compile(rb"stream\r?\n(.*?)\r?\nendstream", re.S)


def _pdf_dize(b: bytes) -> str:
    """Parantezli PDF dizesini çöz (bayt dizisi, kaçışlar işlenmiş) ve cp1252 olarak oku."""
    out = bytearray()
    i = 0
    n = len(b)
    while i < n:
        c = b[i]
        if c == 0x5C and i + 1 < n:  # ters bölü
            d = b[i + 1]
            esk = {ord("n"): 10, ord("r"): 13, ord("t"): 9, ord("b"): 8, ord("f"): 12, ord("("): 40, ord(")"): 41, 0x5C: 0x5C}
            if d in esk:
                out.append(esk[d])
                i += 2
                continue
            if 48 <= d <= 55:
                j = i + 1
                k = 0
                while j < n and k < 3 and 48 <= b[j] <= 55:
                    j += 1
                    k += 1
                out.append(int(b[i + 1:j], 8) & 0xFF)
                i = j
                continue
            if d in (10, 13):
                i += 2
                continue
            out.append(d)
            i += 2
            continue
        out.append(c)
        i += 1
    if out[:2] == b"\xfe\xff":
        return out[2:].decode("utf-16-be", errors="ignore")
    return out.decode("cp1252", errors="ignore")


def _dizeleri_ayir(s: bytes):
    """Bir TJ dizisi ya da Tj işleneninden (metin, ayar) listesi; sayısal ayar -1000'de bir em."""
    sonuc = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == 0x28:  # (
            depth = 1
            j = i + 1
            while j < n and depth:
                if s[j] == 0x5C:
                    j += 2
                    continue
                if s[j] == 0x28:
                    depth += 1
                elif s[j] == 0x29:
                    depth -= 1
                j += 1
            sonuc.append(("t", _pdf_dize(s[i + 1:j - 1])))
            i = j
        elif c == 0x3C and i + 1 < n and s[i + 1] != 0x3C:  # <hex>
            j = s.find(b">", i)
            if j < 0:
                break
            hx = re.sub(rb"\s+", b"", s[i + 1:j])
            if len(hx) % 2:
                hx += b"0"
            try:
                raw = bytes.fromhex(hx.decode("ascii"))
            except ValueError:
                raw = b""
            sonuc.append(("t", raw.decode("cp1252", errors="ignore") if all(32 <= x < 127 or x >= 160 or x in (9, 10, 13) for x in raw) else ""))
            i = j + 1
        elif c in b"-+.0123456789":
            m = re.match(rb"[-+]?\d*\.?\d+", s[i:])
            if m:
                sonuc.append(("n", float(m.group(0))))
                i += len(m.group(0))
            else:
                i += 1
        else:
            i += 1
    return sonuc


def _jetonlar(govde: bytes):
    """Sade bir jetonlayıcı: işleçler ve işlenenler."""
    i = 0
    n = len(govde)
    yigin = []
    while i < n:
        c = govde[i]
        if c in b" \t\r\n\x00\x0c":
            i += 1
        elif c == 0x25:  # yorum
            while i < n and govde[i] not in b"\r\n":
                i += 1
        elif c == 0x28:
            depth = 1
            j = i + 1
            while j < n and depth:
                if govde[j] == 0x5C:
                    j += 2
                    continue
                if govde[j] == 0x28:
                    depth += 1
                elif govde[j] == 0x29:
                    depth -= 1
                j += 1
            yigin.append(("s", govde[i + 1:j - 1]))
            i = j
        elif c == 0x5B:
            depth = 1
            j = i + 1
            while j < n and depth:
                if govde[j] == 0x28:
                    d2 = 1
                    j += 1
                    while j < n and d2:
                        if govde[j] == 0x5C:
                            j += 2
                            continue
                        if govde[j] == 0x28:
                            d2 += 1
                        elif govde[j] == 0x29:
                            d2 -= 1
                        j += 1
                    continue
                if govde[j] == 0x5B:
                    depth += 1
                elif govde[j] == 0x5D:
                    depth -= 1
                j += 1
            yigin.append(("a", govde[i:j]))
            i = j
        elif c == 0x3C and i + 1 < n and govde[i + 1] == 0x3C:
            j = govde.find(b">>", i)
            i = n if j < 0 else j + 2
            yigin = []
        elif c == 0x3C:
            j = govde.find(b">", i)
            if j < 0:
                break
            yigin.append(("h", govde[i:j + 1]))
            i = j + 1
        else:
            j = i
            while j < n and govde[j] not in b" \t\r\n\x00\x0c()[]<>/%":
                j += 1
            if c == 0x2F:  # ad
                j = i + 1
                while j < n and govde[j] not in b" \t\r\n\x00\x0c()[]<>/%":
                    j += 1
                yigin.append(("ad", govde[i:j]))
            elif j == i:
                i += 1
                continue
            else:
                tok = govde[i:j]
                if re.fullmatch(rb"[-+]?(\d+\.?\d*|\.\d+)", tok):
                    yigin.append(("n", float(tok)))
                else:
                    yield tok, yigin
                    yigin = []
            i = max(j, i + 1)


def _icerik_ogeleri(akis: bytes):
    ogeler = []
    x = y = lx = ly = 0.0
    fs = 10.0
    lead = 0.0
    bt = False
    for op, args in _jetonlar(akis):
        if op == b"BT":
            bt = True
            x = y = lx = ly = 0.0
        elif op == b"ET":
            bt = False
        elif op == b"Tf" and args and args[-1][0] == "n":
            fs = abs(args[-1][1]) or fs
        elif op == b"TL" and args and args[-1][0] == "n":
            lead = args[-1][1]
        elif op in (b"Td", b"TD") and len(args) >= 2 and args[-1][0] == "n" and args[-2][0] == "n":
            lx += args[-2][1]
            ly += args[-1][1]
            x, y = lx, ly
            if op == b"TD":
                lead = -args[-1][1]
        elif op == b"Tm" and len(args) >= 6 and all(a[0] == "n" for a in args[-6:]):
            lx, ly = args[-2][1], args[-1][1]
            x, y = lx, ly
            sz = abs(args[-6][1])
            if sz and sz != 1.0:
                fs = fs * sz if fs < 2 else fs
        elif op == b"T*":
            ly -= lead or fs
            x, y = lx, ly
        elif op in (b"Tj", b"TJ", b"'", b'"') and args:
            if op in (b"'", b'"'):
                ly -= lead or fs
                x, y = lx, ly
            a = args[-1]
            metin = ""
            if a[0] == "s":
                metin = _pdf_dize(a[1])
            elif a[0] == "h":
                metin = "".join(v for k, v in _dizeleri_ayir(a[1]) if k == "t")
            elif a[0] == "a":
                parcalar = []
                for k, v in _dizeleri_ayir(a[1][1:-1]):
                    if k == "t":
                        parcalar.append(v)
                    elif v < -250:
                        parcalar.append(" ")
                metin = "".join(parcalar)
            if metin.strip():
                ogeler.append((x, y, fs, metin))
            x += len(metin) * fs * 0.5
    return ogeler


def _satirlara(ogeler) -> str:
    if not ogeler:
        return ""
    ogeler = sorted(ogeler, key=lambda o: (-round(o[1] / 2.0), o[0]))
    satirlar = []
    cur_y = None
    cur = []
    for x, y, fs, t in ogeler:
        yk = round(y / 2.0)
        if cur_y is None or yk != cur_y:
            if cur:
                satirlar.append(cur)
            cur = []
            cur_y = yk
        cur.append((x, fs, t))
    if cur:
        satirlar.append(cur)
    cikti = []
    for sat in satirlar:
        s = ""
        son_x = None
        for x, fs, t in sat:
            if son_x is not None:
                bosluk = x - son_x
                if bosluk > fs * 1.2:
                    s += "   "
                elif bosluk > fs * 0.05 and not s.endswith(" ") and not t.startswith(" "):
                    s += " "
            s += t
            son_x = x + len(t) * fs * 0.5
        cikti.append(s.rstrip())
    return "\n".join(cikti)


def _yerlesik_sayfalar(veri: bytes):
    if not veri.startswith(b"%PDF"):
        raise _Hata("Dosya PDF görünmüyor; okunamadı.")
    if b"/Encrypt" in veri[-4096:] or b"/Encrypt" in veri[:4096]:
        raise _Hata("PDF şifreli görünüyor; okunamadı.")
    nesneler = {}
    for m in _NESNE.finditer(veri):
        no = int(m.group(1))
        govde = m.group(3)
        sozluk = govde
        akis = None
        a = _AKIS.search(govde)
        if a:
            sozluk = govde[:a.start()]
            ham = a.group(1)
            if b"FlateDecode" in sozluk:
                try:
                    ham = zlib.decompress(ham)
                except zlib.error:
                    try:
                        ham = zlib.decompressobj().decompress(ham)
                    except zlib.error:
                        ham = b""
            elif re.search(rb"/Filter\s*[\[/]", sozluk):
                ham = b""  # desteklenmeyen süzgeç
            akis = ham
        nesneler[no] = (sozluk, akis)
    sayfalar = []
    for no in sorted(nesneler):
        sozluk, _a = nesneler[no]
        if re.search(rb"/Type\s*/Page\b(?!s)", sozluk):
            c = re.search(rb"/Contents\s*(\[[^\]]*\]|\d+\s+\d+\s+R)", sozluk)
            refs = [int(x) for x in re.findall(rb"(\d+)\s+\d+\s+R", c.group(1))] if c else []
            sayfalar.append(refs)
    if len(sayfalar) > MAKS_SAYFA:
        raise _Hata(f"Sayfa sayısı {MAKS_SAYFA} üstünde; okunamadı.")
    metinler = []
    if sayfalar:
        for refs in sayfalar:
            oge = []
            for r in refs:
                if r in nesneler and nesneler[r][1]:
                    oge += _icerik_ogeleri(nesneler[r][1])
            metinler.append(_satirlara(oge))
    else:
        # nesne akışı içinde gizli sayfa ağacı olabilir: tüm içerik akışlarını sırayla tek sayfa say
        oge = []
        for no in sorted(nesneler):
            ak = nesneler[no][1]
            if ak and b"BT" in ak and b"ET" in ak:
                oge += _icerik_ogeleri(ak)
        metinler.append(_satirlara(oge))
    return metinler


# ---------- dış yöntemler ----------

def _pdftotext(yol: str):
    exe = shutil.which("pdftotext")
    if not exe:
        raise _Hata("pdftotext bulunamadı.")
    r = subprocess.run([exe, "-layout", "-enc", "UTF-8", yol, "-"], capture_output=True, timeout=60)
    if r.returncode != 0:
        raise _Hata("pdftotext okuyamadı.")
    metin = r.stdout.decode("utf-8", errors="replace")
    sayfalar = metin.split("\f")
    if sayfalar and not sayfalar[-1].strip():
        sayfalar = sayfalar[:-1]
    return [s.rstrip() for s in sayfalar]


def _pypdf(yol: str):
    try:
        import pypdf  # type: ignore
    except Exception:
        raise _Hata("pypdf yüklü değil.")
    rd = pypdf.PdfReader(yol)
    if getattr(rd, "is_encrypted", False):
        raise _Hata("PDF şifreli; okunamadı.")
    return [(pg.extract_text() or "") for pg in rd.pages[:MAKS_SAYFA]]


def _pymupdf(yol: str):
    try:
        import fitz  # type: ignore
    except Exception:
        raise _Hata("PyMuPDF yüklü değil.")
    doc = fitz.open(yol)
    try:
        return [pg.get_text() for pg in list(doc)[:MAKS_SAYFA]]
    finally:
        doc.close()


def _sayfalari_oku(p: dict):
    yol = str(p.get("dosya") or "").strip()
    if not yol:
        raise _Hata("PDF dosya yolu gerekli; okunamadı.")
    pth = Path(yol).expanduser()
    if not pth.is_file():
        raise _Hata("PDF dosyası bulunamadı; okunamadı.")
    if pth.stat().st_size > MAKS_BOYUT:
        raise _Hata("PDF dosyası çok büyük (120 MB üstü); okunamadı.")
    veri = pth.read_bytes()
    if not veri.startswith(b"%PDF"):
        raise _Hata("Dosya PDF görünmüyor; okunamadı.")
    yontem = str(p.get("yontem") or "otomatik").strip().lower()
    sira = {
        "otomatik": ["pdftotext", "pypdf", "pymupdf", "yerlesik"],
        "pdftotext": ["pdftotext"], "pypdf": ["pypdf"], "pymupdf": ["pymupdf"], "yerlesik": ["yerlesik"],
    }.get(yontem)
    if sira is None:
        raise _Hata("Yöntem otomatik, pdftotext, pypdf, pymupdf ya da yerlesik olmalı; okunamadı.")
    son = None
    for y in sira:
        try:
            if y == "pdftotext":
                s = _pdftotext(str(pth))
            elif y == "pypdf":
                s = _pypdf(str(pth))
            elif y == "pymupdf":
                s = _pymupdf(str(pth))
            else:
                s = _yerlesik_sayfalar(veri)
        except _Hata as e:
            son = e
            continue
        except Exception:
            son = _Hata("PDF bu yöntemle okunamadı.")
            continue
        if any(x.strip() for x in s) or y == sira[-1]:
            return s, y
    raise son or _Hata("PDF okunamadı.")


def _sayfa_sec(sayfalar, p):
    v = p.get("sayfa")
    if v is None or v == "":
        return list(enumerate(sayfalar, 1))
    try:
        k = int(float(str(v).replace(",", ".")))
    except (TypeError, ValueError):
        raise _Hata("Sayfa numarası geçerli bir sayı olmalı; okunamadı.")
    if k < 1 or k > len(sayfalar):
        raise _Hata(f"Sayfa numarası 1 ile {len(sayfalar)} arasında olmalı; okunamadı.")
    return [(k, sayfalar[k - 1])]


def _limit(p):
    v = p.get("en_fazla_satir")
    if v is None or v == "":
        return 60
    try:
        k = int(float(v))
    except (TypeError, ValueError):
        raise _Hata("En fazla satır geçerli bir sayı olmalı; okunamadı.")
    return max(5, min(k, 500))


_YONTEM_AD = {"pdftotext": "pdftotext", "pypdf": "pypdf", "pymupdf": "PyMuPDF", "yerlesik": "yerleşik çözücü"}
_BOS_UYARI = "Metin katmanı bulunamadı: PDF büyük olasılıkla taranmış (resim) ya da yazılar çizgiye çevrilmiş; OCR gerekir (ocr_metin_cikarma)."


def _temiz(t: str) -> str:
    t = t.replace("\t", " ").replace("|", "/").replace("#", "no ").replace("*", "x")
    return re.sub(r"[  ]+$", "", t)


def _bilgi(p: dict) -> str:
    sayfalar, y = _sayfalari_oku(p)
    dolu = sum(1 for s in sayfalar if s.strip())
    toplam = sum(len(s.split()) for s in sayfalar)
    s = f"PDF {len(sayfalar)} sayfa, metin bulunan sayfa {dolu}, toplam yaklaşık {toplam} kelime ({_YONTEM_AD[y]} ile okundu). "
    if dolu == 0:
        s += _BOS_UYARI
    elif dolu < len(sayfalar):
        s += "Bazı sayfalarda metin yok, taranmış olabilir."
    return s


def _metin(p: dict) -> str:
    sayfalar, y = _sayfalari_oku(p)
    sec = _sayfa_sec(sayfalar, p)
    lim = _limit(p)
    if not any(s.strip() for _k, s in sec):
        return _BOS_UYARI
    cikti = []
    kalan = lim
    kesildi = False
    for no, s in sec:
        sat = [_temiz(x) for x in s.splitlines() if x.strip()]
        if kalan <= 0:
            kesildi = True
            break
        al = sat[:kalan]
        if len(sat) > kalan:
            kesildi = True
        kalan -= len(al)
        cikti.append(f"--- Sayfa {no} ---\n" + "\n".join(al))
    son = "\n".join(cikti)
    return son + f"\n({_YONTEM_AD[y]} ile okundu" + (f", ilk {lim} satır gösterildi, sayfa ya da en_fazla_satir ile devam et" if kesildi else "") + ".)"


# ---------- antet ----------

_ALANLAR = [
    ("Çizim no", r"(?:çizim\s*no|resim\s*no|çizim\s*numarası|drawing\s*(?:no|number)|dwg\s*no|doküman\s*no|document\s*no)"),
    ("Parça no", r"(?:parça\s*no|part\s*(?:no|number)|stok\s*no|malzeme\s*no)"),
    ("Parça adı", r"(?:parça\s*adı|parça\s*ismi|resim\s*adı|çizim\s*adı|başlık|title|part\s*name|description|tanım)"),
    ("Malzeme", r"(?:malzeme|material|mat\.)"),
    ("Ölçek", r"(?:ölçek|scale)"),
    ("Tarih", r"(?:tarih|date)"),
    ("Çizen", r"(?:çizen|çizim\s*yapan|hazırlayan|drawn(?:\s*by)?|designer|draftsman)"),
    ("Kontrol", r"(?:kontrol(?:\s*eden)?|checked(?:\s*by)?)"),
    ("Onay", r"(?:onay(?:layan)?|approved(?:\s*by)?)"),
    ("Revizyon", r"(?:revizyon|rev\.?|revision)"),
    ("Ağırlık", r"(?:ağırlık|kütle|weight|mass)"),
    ("Sayfa", r"(?:sayfa|sheet|pafta)"),
    ("Proje", r"(?:proje|project)"),
    ("Firma", r"(?:firma|şirket|company|müşteri|customer)"),
    ("Genel tolerans", r"(?:genel\s*tolerans|general\s*tolerance|tolerans|tolerance)"),
    ("Yüzey işlemi", r"(?:yüzey\s*işlemi|kaplama|finish|surface\s*treatment|ısıl\s*işlem)"),
]


def _deger_temizle(v: str) -> str:
    v = v.strip(" :.- ")
    return v


def _antet_bul(metin: str):
    satirlar = [s.rstrip() for s in metin.splitlines()]
    bulunan = {}
    for ad, kalip in _ALANLAR:
        rx = re.compile(r"(?<![\wçğıöşüÇĞİÖŞÜ])" + kalip + r"(?![\wçğıöşüÇĞİÖŞÜ])\s*[:：]?\s*", re.I)
        for i, sat in enumerate(satirlar):
            m = rx.search(sat)
            if not m:
                continue
            kalan = sat[m.end():]
            # değer: iki ve fazla boşluğa ya da bir sonraki etikete kadar
            parca = re.split(r"\s{3,}", kalan.strip())[0] if kalan.strip() else ""
            for _ad2, k2 in _ALANLAR:
                if _ad2 == ad:
                    continue
                m2 = re.search(r"(?<![\wçğıöşüÇĞİÖŞÜ])" + k2 + r"(?![\wçğıöşüÇĞİÖŞÜ])\s*[:：]", parca, re.I)
                if m2:
                    parca = parca[:m2.start()]
            parca = _deger_temizle(parca)
            if not parca:
                # değer alt satırda
                for j in range(i + 1, min(i + 3, len(satirlar))):
                    if satirlar[j].strip():
                        parca = _deger_temizle(re.split(r"\s{3,}", satirlar[j].strip())[0])
                        break
            if parca and len(parca) <= 80:
                bulunan[ad] = parca
                break
    return bulunan


def _antet(p: dict) -> str:
    sayfalar, y = _sayfalari_oku(p)
    sec = _sayfa_sec(sayfalar, p)
    if not any(s.strip() for _k, s in sec):
        return _BOS_UYARI
    tum = "\n".join(s for _k, s in sec)
    bulunan = _antet_bul(tum)
    if "Ölçek" not in bulunan:
        m = re.search(r"(?<!\d)(\d{1,3}\s*:\s*\d{1,4})(?!\d)", tum)
        if m:
            bulunan["Ölçek"] = m.group(1).replace(" ", "") + " (etiketsiz oran olarak bulundu)"
    if "Tarih" not in bulunan:
        m = re.search(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{4}-\d{2}-\d{2})\b", tum)
        if m:
            bulunan["Tarih"] = m.group(1) + " (etiketsiz tarih olarak bulundu)"
    if "Genel tolerans" not in bulunan:
        m = re.search(r"(ISO\s*2768[-\w ]*|DIN\s*7168[-\w ]*)", tum, re.I)
        if m:
            bulunan["Genel tolerans"] = m.group(1).strip()
    if not bulunan:
        return "Antet alanı bulunamadı; etiketler (çizim no, malzeme, ölçek vb.) metinde yok ya da okunamadı. Metin için islem=metin dene."
    eksik = [a for a, _k in _ALANLAR[:14] if a not in bulunan and a in ("Çizim no", "Parça adı", "Malzeme", "Ölçek", "Tarih", "Revizyon")]
    s = "Antet bilgisi: " + "; ".join(f"{a} {_temiz(v)}" for a, v in bulunan.items()) + ". "
    if eksik:
        s += "Bulunamayan: " + ", ".join(eksik) + ". "
    return s + f"({_YONTEM_AD[y]} ile okundu.) Etiket eşleştirmesi otomatiktir, değerleri çizim üzerinden kontrol et."


# ---------- tablo ----------

_BASLIK = re.compile(r"\b(poz|sıra|sira|no|adet|miktar|qty|parça|part|ad[ıi]|malzeme|material|ölçü|boyut|tanım|description|item|birim|unit)\b", re.I)


def _tablo(p: dict) -> str:
    sayfalar, y = _sayfalari_oku(p)
    sec = _sayfa_sec(sayfalar, p)
    if not any(s.strip() for _k, s in sec):
        return _BOS_UYARI
    lim = _limit(p)
    satirlar = []
    for no, s in sec:
        for ln in s.splitlines():
            hucre = [h.strip() for h in re.split(r"\s{2,}|\t", ln.strip()) if h.strip()]
            if len(hucre) >= 3:
                satirlar.append((no, [_temiz(h) for h in hucre]))
    if not satirlar:
        return "Sütunlu tablo satırı bulunamadı (satırlarda en az üç sütun aranır). Metin için islem=metin dene."
    # Birbirini izleyen ve sütun sayısı en yaygın olan satırları al
    from collections import Counter
    en = Counter(len(h) for _n, h in satirlar).most_common(1)[0][0]
    secili = [(no, h) for no, h in satirlar if abs(len(h) - en) <= 1]
    baslik = None
    if secili and sum(1 for h in secili[0][1] if _BASLIK.search(h)) >= 2:
        baslik = secili[0][1]
        govde = secili[1:]
    else:
        govde = secili
    cikti = []
    for i, (no, h) in enumerate(govde[:lim], 1):
        if baslik and len(baslik) == len(h):
            cikti.append(f"Satır {i}: " + "; ".join(f"{b} {v}" for b, v in zip(baslik, h)))
        else:
            cikti.append(f"Satır {i}: " + "; ".join(h))
    s = (f"Tabloda {len(govde)} satır bulundu, sütun sayısı {en}" + (f", başlık: {'; '.join(baslik)}" if baslik else ", başlık satırı seçilemedi") + ". ")
    s += "\n".join(cikti)
    if len(govde) > lim:
        s += f"\n(İlk {lim} satır gösterildi.)"
    return s + f"\n({_YONTEM_AD[y]} ile okundu. Sütun ayrımı boşluk aralığına dayanır; hücreler birleşikse ya da boşsa kaymış olabilir, kontrol et.)"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"metin": _metin, "antet": _antet, "tablo": _tablo, "bilgi": _bilgi}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: metin, antet, tablo, bilgi."
        return fn(p)
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "PDF okuma zaman aşımına uğradı."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
