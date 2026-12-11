"""Görsel düzenleme (Pillow): bilgi, yeniden boyutlandırma, format çevirme, kırpma, döndürme/çevirme, filigran, kalite düşürme (S066)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

PLUGIN = {
    "name": "gorsel_duzenleme",
    "description": (
        "Görselleri düzenler (Pillow kuruluysa). islem=bilgi: boyut, biçim, renk kipi, dosya boyutu. "
        "islem=boyutlandir: genislik ve/veya yukseklik (piksel) ya da yuzde ile; yalnız biri verilirse oran korunur; ikisi verilirse sigdir true ise oran korunarak o kutuya sığar. "
        "islem=cevir: biçim (png, jpg, webp, bmp, gif, tiff); jpg ve webp için kalite (1-100, varsayılan 85). "
        "islem=kirp: sol, ust, sag, alt piksel sınırları ile ya da merkezden genislik x yukseklik ile. "
        "islem=dondur: derece (90, 180, 270 ya da serbest açı) ve/veya ayna: yatay ya da dikey. "
        "islem=filigran: metin ile köşeye (konum: sag_alt, sol_alt, sag_ust, sol_ust, orta) yarı saydam yazı; yazi_boyutu, opaklik (0-100). "
        "islem=sikistir: kalite ile JPEG/WebP olarak küçültür, genislik_siniri verilirse uzun kenarı küçültür. "
        "Çıktı adı verilmezse kaynağın yanına ek (_kucuk, _kirpik, _filigranli ...) ile yazılır; var olan dosyanın üzerine yazılmaz (uzerine_yaz true ise yazar). Kaynak değişmez. EXIF yönü uygulanır. "
        "Örnekler: 'foto.jpg yi 800 piksel genişliğe küçült', 'logo.png yi webp yap', 'resmin ortasından 500x500 kırp', 'foto.jpg ye Kopya filigranı koy'. "
        "Pillow yoksa söylerim; animasyonlu GIF ilk kareye indirgenir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["bilgi", "boyutlandir", "cevir", "kirp", "dondur", "filigran", "sikistir"], "description": "Yapılacak işlem."},
            "dosya": {"type": "string", "description": "Kaynak görsel yolu."},
            "cikti": {"type": "string", "description": "Çıktı dosya yolu (isteğe bağlı)."},
            "genislik": {"type": "number", "description": "Piksel genişlik."},
            "yukseklik": {"type": "number", "description": "Piksel yükseklik."},
            "yuzde": {"type": "number", "description": "boyutlandir için yüzde (ör. 50)."},
            "sigdir": {"type": "boolean", "description": "Genişlik ve yükseklik verildiğinde oranı koruyarak kutuya sığdır (varsayılan evet)."},
            "bicim": {"type": "string", "description": "cevir için hedef biçim: png, jpg, webp, bmp, gif, tiff."},
            "kalite": {"type": "number", "description": "JPEG/WebP kalitesi 1-100. Varsayılan 85."},
            "sol": {"type": "number", "description": "kirp: sol sınır, piksel."},
            "ust": {"type": "number", "description": "kirp: üst sınır, piksel."},
            "sag": {"type": "number", "description": "kirp: sağ sınır, piksel."},
            "alt": {"type": "number", "description": "kirp: alt sınır, piksel."},
            "derece": {"type": "number", "description": "dondur: saat yönünün tersine derece."},
            "ayna": {"type": "string", "enum": ["yatay", "dikey"], "description": "dondur: ayna çevirme."},
            "metin": {"type": "string", "description": "filigran metni."},
            "konum": {"type": "string", "enum": ["sag_alt", "sol_alt", "sag_ust", "sol_ust", "orta"], "description": "Filigran konumu. Varsayılan sag_alt."},
            "yazi_boyutu": {"type": "number", "description": "Filigran yazı yüksekliği, piksel. Varsayılan görselin yüzde 5 i."},
            "opaklik": {"type": "number", "description": "Filigran opaklığı 0-100. Varsayılan 50."},
            "genislik_siniri": {"type": "number", "description": "sikistir: uzun kenarı bu pikselle sınırla."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan çıktının üzerine yazmaya izin ver. Varsayılan hayır."},
        },
        "required": ["islem", "dosya"],
    },
}


class _Hata(Exception):
    pass


MAKS_PIKSEL = 150_000_000
_BICIM = {"png": ("PNG", ".png"), "jpg": ("JPEG", ".jpg"), "jpeg": ("JPEG", ".jpg"), "webp": ("WEBP", ".webp"), "bmp": ("BMP", ".bmp"), "gif": ("GIF", ".gif"), "tif": ("TIFF", ".tif"), "tiff": ("TIFF", ".tif")}
_UZANTI_BICIM = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP", ".bmp": "BMP", ".gif": "GIF", ".tif": "TIFF", ".tiff": "TIFF"}


def _pil():
    try:
        from PIL import Image, ImageDraw, ImageFont, ImageOps  # type: ignore
    except Exception:
        raise _Hata("Görsel düzenleme için Pillow paketi gerekli (pip install pillow), kurulu değil; işlem yapılmadı.")
    Image.MAX_IMAGE_PIXELS = MAKS_PIKSEL
    return Image, ImageDraw, ImageFont, ImageOps


def _boyut(n: float) -> str:
    for b in ("bayt", "KB", "MB", "GB"):
        if n < 1024 or b == "GB":
            return f"{int(n)} {b}" if b == "bayt" else f"{n:.1f} {b}".replace(".", ",")
        n /= 1024.0
    return ""


def _bool(v, vars_=False) -> bool:
    if v in (None, ""):
        return vars_
    return str(v).strip().lower() not in ("false", "hayır", "hayir", "0", "no")


def _say(p, ad, etiket, *, zorunlu=False, lo=1, hi=100000, tam=True):
    v = p.get(ad)
    if v in (None, ""):
        if zorunlu:
            raise _Hata(f"{etiket} gerekli; işlem yapılmadı.")
        return None
    try:
        x = float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; işlem yapılmadı.")
    if x != x or x < lo or x > hi:
        raise _Hata(f"{etiket} {lo} ile {hi} arasında olmalı; işlem yapılmadı.")
    return int(round(x)) if tam else x


def _ac(p: dict):
    Image, _D, _F, ImageOps = _pil()
    s = str(p.get("dosya") or "").strip()
    if not s:
        raise _Hata("Görsel dosya yolu gerekli; işlem yapılmadı.")
    yol = Path(s).expanduser()
    if not yol.is_file():
        raise _Hata("Görsel dosyası bulunamadı; işlem yapılmadı.")
    try:
        im = Image.open(yol)
        bicim = im.format
        im.load()
    except Image.DecompressionBombError:
        raise _Hata("Görsel çok büyük (150 milyon pikselden fazla); işlem yapılmadı.")
    except Exception:
        raise _Hata("Dosya görsel olarak açılamadı (bozuk ya da desteklenmeyen biçim); işlem yapılmadı.")
    try:
        im = ImageOps.exif_transpose(im)
    except Exception:
        pass
    return yol, im, bicim


def _cikti_yolu(p: dict, kaynak: Path, ek: str, uzanti: str) -> Path:
    c = str(p.get("cikti") or "").strip()
    yol = Path(c).expanduser() if c else kaynak.with_name(kaynak.stem + ek + uzanti)
    if yol.exists() and not _bool(p.get("uzerine_yaz")):
        raise _Hata(f"{yol.name} zaten var; üzerine yazmadım. Farklı bir çıktı adı ver ya da üzerine yazmayı iste.")
    if yol.resolve() == kaynak.resolve():
        raise _Hata("Çıktı kaynak dosyayla aynı olamaz; işlem yapılmadı.")
    yol.parent.mkdir(parents=True, exist_ok=True)
    return yol


def _kaydet(im, yol: Path, bicim: str, kalite: int):
    Image = _pil()[0]
    gecici = yol.with_name(yol.name + ".kismi")
    kw = {}
    if bicim in ("JPEG", "WEBP"):
        kw["quality"] = kalite
    if bicim == "JPEG":
        kw["optimize"] = True
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            zemin = Image.new("RGB", im.size, "white")
            zemin.paste(im, mask=im.split()[-1])
            im = zemin
        elif im.mode != "RGB":
            im = im.convert("RGB")
    if bicim == "BMP" and im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGB")
    try:
        im.save(gecici, format=bicim, **kw)
        os.replace(gecici, yol)
    except Exception:
        try:
            gecici.unlink()
        except OSError:
            pass
        raise _Hata("Görsel yazılamadı (bu biçim bu görsel kipini desteklemiyor olabilir).")


def _bicim_kaynak(yol: Path, bicim):
    return _UZANTI_BICIM.get(yol.suffix.lower()) or bicim or "PNG"


def _kalite(p) -> int:
    return _say(p, "kalite", "Kalite", lo=1, hi=100) or 85


def _bilgi(p: dict) -> str:
    yol, im, bicim = _ac(p)
    return f"{yol.name}: {im.width} x {im.height} piksel, biçim {bicim}, renk kipi {im.mode}, {_boyut(yol.stat().st_size)}, {('%.1f' % (im.width * im.height / 1e6)).replace('.', ',')} megapiksel."


def _boyutlandir(p: dict) -> str:
    Image = _pil()[0]
    yol, im, bicim = _ac(p)
    w0, h0 = im.size
    yz = _say(p, "yuzde", "Yüzde", lo=1, hi=1000, tam=False)
    g = _say(p, "genislik", "Genişlik", lo=1, hi=30000)
    y = _say(p, "yukseklik", "Yükseklik", lo=1, hi=30000)
    if yz is not None:
        w, h = max(1, round(w0 * yz / 100.0)), max(1, round(h0 * yz / 100.0))
    elif g and y:
        if _bool(p.get("sigdir"), True):
            k = min(g / w0, y / h0)
            w, h = max(1, round(w0 * k)), max(1, round(h0 * k))
        else:
            w, h = g, y
    elif g:
        w, h = g, max(1, round(h0 * g / w0))
    elif y:
        w, h = max(1, round(w0 * y / h0)), y
    else:
        raise _Hata("Genişlik, yükseklik ya da yüzde gerekli; işlem yapılmadı.")
    if w * h > MAKS_PIKSEL:
        raise _Hata("Hedef boyut çok büyük; işlem yapılmadı.")
    yeni = im.resize((w, h), Image.LANCZOS)
    b = _bicim_kaynak(yol, bicim)
    hedef = _cikti_yolu(p, yol, f"_{w}x{h}", yol.suffix or ".png")
    _kaydet(yeni, hedef, _UZANTI_BICIM.get(hedef.suffix.lower(), b), _kalite(p))
    return f"{yol.name} {w0} x {h0} iken {w} x {h} piksel yapıldı. Dosya: {hedef} ({_boyut(hedef.stat().st_size)}). Kaynak değişmedi."


def _cevir(p: dict) -> str:
    yol, im, bicim = _ac(p)
    ad = str(p.get("bicim") or "").strip().lower().lstrip(".")
    if ad not in _BICIM:
        raise _Hata("Biçim png, jpg, webp, bmp, gif ya da tiff olmalı; işlem yapılmadı.")
    pil_b, uz = _BICIM[ad]
    hedef = _cikti_yolu(p, yol, "_cevrilmis", uz)
    _kaydet(im, hedef, _UZANTI_BICIM.get(hedef.suffix.lower(), pil_b), _kalite(p))
    return f"{yol.name} ({bicim}) {hedef.name} ({_UZANTI_BICIM.get(hedef.suffix.lower(), pil_b)}) olarak kaydedildi: {_boyut(yol.stat().st_size)} iken {_boyut(hedef.stat().st_size)}. Dosya: {hedef}. Kaynak değişmedi." + (" Şeffaflık JPEG de beyaz zemine çevrilir." if pil_b == "JPEG" and im.mode in ("RGBA", "LA", "P") else "")


def _kirp(p: dict) -> str:
    yol, im, bicim = _ac(p)
    W, H = im.size
    g = _say(p, "genislik", "Genişlik", lo=1, hi=100000)
    y = _say(p, "yukseklik", "Yükseklik", lo=1, hi=100000)
    sol, ust, sag, alt = (_say(p, a, a.capitalize(), lo=0, hi=100000) for a in ("sol", "ust", "sag", "alt"))
    if None not in (sol, ust, sag, alt):
        kutu = (sol, ust, sag, alt)
    elif g and y:
        if g > W or y > H:
            raise _Hata(f"Kırpma boyutu görselden ({W} x {H}) büyük; işlem yapılmadı.")
        x0, y0 = (W - g) // 2, (H - y) // 2
        kutu = (x0, y0, x0 + g, y0 + y)
    else:
        raise _Hata("Kırpmak için sol, ust, sag, alt dörtlüsü ya da genislik ve yukseklik gerekli; işlem yapılmadı.")
    if kutu[0] >= kutu[2] or kutu[1] >= kutu[3] or kutu[2] > W or kutu[3] > H:
        raise _Hata(f"Kırpma sınırları geçersiz ya da görsel dışında (görsel {W} x {H}); işlem yapılmadı.")
    yeni = im.crop(kutu)
    hedef = _cikti_yolu(p, yol, "_kirpik", yol.suffix or ".png")
    _kaydet(yeni, hedef, _UZANTI_BICIM.get(hedef.suffix.lower(), _bicim_kaynak(yol, bicim)), _kalite(p))
    return f"{yol.name} kırpıldı: sınırlar sol {kutu[0]}, üst {kutu[1]}, sağ {kutu[2]}, alt {kutu[3]}; yeni boyut {yeni.width} x {yeni.height}. Dosya: {hedef}. Kaynak değişmedi."


def _dondur(p: dict) -> str:
    Image = _pil()[0]
    yol, im, bicim = _ac(p)
    d = _say(p, "derece", "Derece", lo=-360, hi=360, tam=False)
    ay = str(p.get("ayna") or "").strip().lower()
    if d is None and not ay:
        raise _Hata("Derece ya da ayna (yatay, dikey) gerekli; işlem yapılmadı.")
    yeni = im
    if d is not None and d % 360 != 0:
        if d % 90 == 0:
            yeni = yeni.transpose({90: Image.ROTATE_90, 180: Image.ROTATE_180, 270: Image.ROTATE_270}[int(d % 360)])
        else:
            yeni = yeni.rotate(d, expand=True, resample=Image.BICUBIC)
    if ay == "yatay":
        yeni = yeni.transpose(Image.FLIP_LEFT_RIGHT)
    elif ay == "dikey":
        yeni = yeni.transpose(Image.FLIP_TOP_BOTTOM)
    elif ay:
        raise _Hata("Ayna yatay ya da dikey olmalı; işlem yapılmadı.")
    hedef = _cikti_yolu(p, yol, "_dondurulmus", yol.suffix or ".png")
    _kaydet(yeni, hedef, _UZANTI_BICIM.get(hedef.suffix.lower(), _bicim_kaynak(yol, bicim)), _kalite(p))
    return f"{yol.name} işlendi ({'saat yönünün tersine ' + str(int(d) if d == int(d) else d) + ' derece' if d else ''}{' ' if d and ay else ''}{ay + ' ayna' if ay else ''}); yeni boyut {yeni.width} x {yeni.height}. Dosya: {hedef}. Kaynak değişmedi."


def _yazi_tipi(ImageFont, boyut: int):
    adaylar = [r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\segoeui.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf", "arial.ttf", "DejaVuSans.ttf"]
    for a in adaylar:
        try:
            return ImageFont.truetype(a, boyut)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=boyut)
    except Exception:
        return ImageFont.load_default()


def _filigran(p: dict) -> str:
    Image, ImageDraw, ImageFont, _O = _pil()
    yol, im, bicim = _ac(p)
    metin = re.sub(r"[\r\n\t]+", " ", str(p.get("metin") or "")).strip()[:100]
    if not metin:
        raise _Hata("Filigran metni gerekli; işlem yapılmadı.")
    konum = str(p.get("konum") or "sag_alt").strip().lower()
    if konum not in ("sag_alt", "sol_alt", "sag_ust", "sol_ust", "orta"):
        raise _Hata("Konum sag_alt, sol_alt, sag_ust, sol_ust ya da orta olmalı; işlem yapılmadı.")
    W, H = im.size
    boyut = _say(p, "yazi_boyutu", "Yazı boyutu", lo=6, hi=2000) or max(12, round(H * 0.05))
    opak = _say(p, "opaklik", "Opaklık", lo=0, hi=100, tam=False)
    opak = 50.0 if opak is None else opak
    taban = im.convert("RGBA")
    kat = Image.new("RGBA", taban.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(kat)
    font = _yazi_tipi(ImageFont, boyut)
    kutu = dr.textbbox((0, 0), metin, font=font)
    tw, th = kutu[2] - kutu[0], kutu[3] - kutu[1]
    kenar = max(8, round(min(W, H) * 0.02))
    x = {"sag_alt": W - tw - kenar, "sag_ust": W - tw - kenar, "sol_alt": kenar, "sol_ust": kenar, "orta": (W - tw) // 2}[konum]
    y = {"sag_alt": H - th - kenar, "sol_alt": H - th - kenar, "sag_ust": kenar, "sol_ust": kenar, "orta": (H - th) // 2}[konum]
    a = round(255 * opak / 100.0)
    dr.text((x - kutu[0] + 1, y - kutu[1] + 1), metin, font=font, fill=(0, 0, 0, a))
    dr.text((x - kutu[0], y - kutu[1]), metin, font=font, fill=(255, 255, 255, a))
    sonuc = Image.alpha_composite(taban, kat)
    hedef = _cikti_yolu(p, yol, "_filigranli", yol.suffix or ".png")
    _kaydet(sonuc, hedef, _UZANTI_BICIM.get(hedef.suffix.lower(), _bicim_kaynak(yol, bicim)), _kalite(p))
    return f"{yol.name} dosyasına '{metin}' filigranı eklendi (konum {konum}, opaklık yüzde {opak:.0f}, yazı yüksekliği {boyut} piksel). Dosya: {hedef}. Kaynak değişmedi."


def _sikistir(p: dict) -> str:
    Image = _pil()[0]
    yol, im, bicim = _ac(p)
    sin = _say(p, "genislik_siniri", "Genişlik sınırı", lo=16, hi=30000)
    if sin and max(im.size) > sin:
        k = sin / max(im.size)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.LANCZOS)
    uz = ".webp" if yol.suffix.lower() == ".webp" else ".jpg"
    hedef = _cikti_yolu(p, yol, "_kucuk", uz)
    b = _UZANTI_BICIM.get(hedef.suffix.lower(), "JPEG")
    if b not in ("JPEG", "WEBP"):
        raise _Hata("Sıkıştırma çıktısı jpg ya da webp olmalı; işlem yapılmadı.")
    _kaydet(im, hedef, b, _kalite(p))
    onc, son = yol.stat().st_size, hedef.stat().st_size
    s = f"{yol.name} {_boyut(onc)} iken {hedef.name} {_boyut(son)} oldu ({im.width} x {im.height}, kalite {_kalite(p)})"
    s += f" (yüzde {(1 - son / onc) * 100.0:.0f} küçüldü)".replace(".", ",") if son < onc else " (küçülmedi, kaliteyi ya da boyutu düşür)"
    return s + f". Dosya: {hedef}. Kaynak değişmedi."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"bilgi": _bilgi, "boyutlandir": _boyutlandir, "cevir": _cevir, "kirp": _kirp, "dondur": _dondur, "filigran": _filigran, "sikistir": _sikistir}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: bilgi, boyutlandir, cevir, kirp, dondur, filigran, sikistir."
        return fn(p)
    except _Hata as e:
        return str(e)
    except OSError as exc:
        return f"Dosya işlemi tamamlanamadı: {type(exc).__name__}."
    except MemoryError:
        return "Bellek yetmedi; daha küçük bir görsel dene."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
