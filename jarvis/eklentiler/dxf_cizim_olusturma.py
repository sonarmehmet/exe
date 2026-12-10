"""DXF çizim oluşturma: çizgi, daire, yay, yazı, polyline, katman ve basit oda planı; ASCII DXF R12, yalnızca standart kütüphane (S051)."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path

PLUGIN = {
    "name": "dxf_cizim_olusturma",
    "description": (
        "Basit 2B çizimi DXF dosyası (ASCII, R12 biçimi, AutoCAD ve çoğu CAD programı açar) olarak oluşturur; harici paket gerektirmez. "
        "islem=olustur: elemanlar listesinden (tur cizgi, daire, yay, yazi, polyline, dikdortgen; her biri için katman) ve katman listesinden (ad, renk) dosya yazar. "
        "islem=oda_plani: odalar listesinden (ad, x, y, en, boy) dikdörtgen oda konturları, oda adı ve alan yazısı içeren basit bir plan çizer. "
        "Örnekler: '5x4 m oda planı çiz, mutfak ve salon', 'x 0 y 0 den 1000 0 a çizgi ve yarıçapı 50 daire içeren DXF'. "
        "Koordinatlar ve birimler sendendir (DXF birimsizdir; oda planı için birim mm, cm ya da m ver). "
        "Dosya dosya_yolu ile verilen yere ya da varsayılan olarak ana klasördeki JARVIS_cizimler klasörüne yazılır; var olan dosyanın üzerine uzerine_yaz verilmedikçe yazmaz. "
        "Yazılar DXF uyumluluğu için Türkçe harfler çevrilerek (ş yerine s gibi) ASCII yazılır. Üretilen çizim ön taslaktır, CAD programında kontrol et."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["olustur", "oda_plani"], "description": "Yapılacak iş."},
            "dosya_yolu": {"type": "string", "description": "Çıktı dosyası (.dxf). Yalnızca ad verilirse ana klasördeki JARVIS_cizimler içine yazılır."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan dosyanın üzerine yaz. Varsayılan hayır."},
            "katmanlar": {"type": "array", "description": "Katmanlar: [{ad, renk}]. renk: AutoCAD renk numarası (1-255) ya da kirmizi, sari, yesil, camgobegi, mavi, eflatun, beyaz, gri.", "items": {"type": "object"}},
            "elemanlar": {"type": "array", "description": "Çizim elemanları: [{tur, katman, ...}]. cizgi: x1 y1 x2 y2. daire: x y r. yay: x y r baslangic_aci bitis_aci (derece). yazi: x y yukseklik metin. polyline: noktalar [[x,y],...] kapali. dikdortgen: x y en boy.", "items": {"type": "object"}},
            "odalar": {"type": "array", "description": "Oda planı için odalar: [{ad, x, y, en, boy}].", "items": {"type": "object"}},
            "birim": {"type": "string", "enum": ["mm", "cm", "m"], "description": "Oda planı koordinat birimi (alan yazısı için). Varsayılan mm."},
            "yazi_yuksekligi": {"type": "number", "description": "Oda yazısı yüksekliği (çizim birimiyle). Varsayılan en küçük oda kenarının yüzde 8'i."},
        },
        "required": ["islem"],
    },
}

_RENK = {"kirmizi": 1, "sari": 2, "yesil": 3, "camgobegi": 4, "mavi": 5, "eflatun": 6, "beyaz": 7, "gri": 8}
_TR = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "İ": "I", "ö": "o", "ş": "s", "ü": "u", "Ç": "C", "Ğ": "G", "Ö": "O", "Ş": "S", "Ü": "U"})
_BIRIM = {"mm": 1e-6, "cm": 1e-4, "m": 1.0}


class _Hata(Exception):
    pass


def _sayi(v, etiket: str, *, alt=None, pozitif=False) -> float:
    if v is None or (isinstance(v, str) and not v.strip()):
        raise _Hata(f"{etiket} gerekli; DXF oluşturulamadı.")
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; DXF oluşturulamadı.")
    if not math.isfinite(x):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; DXF oluşturulamadı.")
    if pozitif and x <= 0:
        raise _Hata(f"{etiket} sıfırdan büyük olmalı; DXF oluşturulamadı.")
    return x


def _ascii(s) -> str:
    t = str(s).translate(_TR)
    return re.sub(r"[^\x20-\x7e]", "?", t).replace("\r", " ").replace("\n", " ")[:250]


def _katman_adi(s) -> str:
    t = _ascii(s).strip().upper()
    t = re.sub(r"[<>/\\\":;?*|=`]", "_", t)
    if not t:
        raise _Hata("Katman adı boş olamaz; DXF oluşturulamadı.")
    return t[:31]


def _renk(v) -> int:
    if v is None or v == "":
        return 7
    if isinstance(v, str) and v.strip().lower().translate(_TR) in _RENK:
        return _RENK[v.strip().lower().translate(_TR)]
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        raise _Hata(f"Renk '{v}' tanınmadı (1-255 ya da kirmizi, sari, yesil, camgobegi, mavi, eflatun, beyaz, gri); DXF oluşturulamadı.")
    if not 1 <= n <= 255:
        raise _Hata("Renk numarası 1 ile 255 arasında olmalı; DXF oluşturulamadı.")
    return n


def _fmt(x: float) -> str:
    s = f"{x:.6f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


class _Dxf:
    def __init__(self):
        self.katman = {"0": 7}
        self.ent: list = []
        self.say: dict = {}
        self.xs: list = []
        self.ys: list = []

    def _k(self, ad) -> str:
        k = _katman_adi(ad) if ad not in (None, "") else "0"
        if k not in self.katman:
            self.katman[k] = 7
        return k

    def _g(self, kod, deger):
        self.ent.append(f"{kod}\n{deger}")

    def _say(self, ad):
        self.say[ad] = self.say.get(ad, 0) + 1

    def _nokta(self, x, y):
        self.xs.append(x)
        self.ys.append(y)

    def cizgi(self, k, x1, y1, x2, y2):
        for g in ((0, "LINE"), (8, k), (10, _fmt(x1)), (20, _fmt(y1)), (30, "0"), (11, _fmt(x2)), (21, _fmt(y2)), (31, "0")):
            self._g(*g)
        self._nokta(x1, y1)
        self._nokta(x2, y2)
        self._say("çizgi")

    def daire(self, k, x, y, r):
        for g in ((0, "CIRCLE"), (8, k), (10, _fmt(x)), (20, _fmt(y)), (30, "0"), (40, _fmt(r))):
            self._g(*g)
        self._nokta(x - r, y - r)
        self._nokta(x + r, y + r)
        self._say("daire")

    def yay(self, k, x, y, r, a1, a2):
        for g in ((0, "ARC"), (8, k), (10, _fmt(x)), (20, _fmt(y)), (30, "0"), (40, _fmt(r)), (50, _fmt(a1)), (51, _fmt(a2))):
            self._g(*g)
        self._nokta(x - r, y - r)
        self._nokta(x + r, y + r)
        self._say("yay")

    def yazi(self, k, x, y, h, metin):
        for g in ((0, "TEXT"), (8, k), (10, _fmt(x)), (20, _fmt(y)), (30, "0"), (40, _fmt(h)), (1, _ascii(metin))):
            self._g(*g)
        self._nokta(x, y)
        self._say("yazı")

    def polyline(self, k, pts, kapali):
        for g in ((0, "POLYLINE"), (8, k), (66, "1"), (70, "1" if kapali else "0"), (10, "0"), (20, "0"), (30, "0")):
            self._g(*g)
        for x, y in pts:
            for g in ((0, "VERTEX"), (8, k), (10, _fmt(x)), (20, _fmt(y)), (30, "0")):
                self._g(*g)
            self._nokta(x, y)
        self._g(0, "SEQEND")
        self._g(8, k)
        self._say("polyline")

    def metin(self) -> str:
        s = ["0\nSECTION\n2\nHEADER\n9\n$ACADVER\n1\nAC1009\n0\nENDSEC"]
        s.append("0\nSECTION\n2\nTABLES\n0\nTABLE\n2\nLTYPE\n70\n1\n0\nLTYPE\n2\nCONTINUOUS\n70\n0\n3\nSolid line\n72\n65\n73\n0\n40\n0.0\n0\nENDTAB")
        kat = "".join(f"\n0\nLAYER\n2\n{ad}\n70\n0\n62\n{renk}\n6\nCONTINUOUS" for ad, renk in self.katman.items())
        s.append(f"0\nTABLE\n2\nLAYER\n70\n{len(self.katman)}{kat}\n0\nENDTAB\n0\nENDSEC")
        s.append("0\nSECTION\n2\nENTITIES\n" + "\n".join(self.ent) + ("\n" if self.ent else "") + "0\nENDSEC\n0\nEOF")
        return "\r\n".join("\n".join(s).split("\n")) + "\r\n"


def _liste(p: dict, ad: str, zorunlu: bool) -> list:
    v = p.get(ad)
    if v is None or v == "":
        if zorunlu:
            raise _Hata(f"{ad} listesi gerekli; DXF oluşturulamadı.")
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata(f"{ad} geçerli bir liste olmalı; DXF oluşturulamadı.")
    if not isinstance(v, list) or (zorunlu and not v) or any(not isinstance(i, dict) for i in v):
        raise _Hata(f"{ad} dolu bir nesne listesi olmalı; DXF oluşturulamadı.")
    return v


def _yol(p: dict) -> Path:
    ham = str(p.get("dosya_yolu") or "cizim.dxf").strip()
    yol = Path(ham)
    if yol.suffix.lower() != ".dxf":
        yol = yol.with_name(yol.name + ".dxf")
    if yol.parent == Path("."):
        ad = re.sub(r"[^\w.\- ]", "_", yol.name)
        klasor = Path.home() / "JARVIS_cizimler"
        try:
            klasor.mkdir(parents=True, exist_ok=True)
        except OSError:
            raise _Hata("Varsayılan çizim klasörü oluşturulamadı; dosya_yolu olarak tam yol ver. DXF oluşturulamadı.")
        yol = klasor / ad
    elif not yol.parent.is_dir():
        raise _Hata(f"Klasör bulunamadı: {yol.parent}; DXF oluşturulamadı.")
    uy = p.get("uzerine_yaz")
    uy = uy if isinstance(uy, bool) else str(uy).strip().lower() in ("1", "true", "evet")
    if yol.exists() and not uy:
        raise _Hata(f"{yol} zaten var; üzerine yazmak için uzerine_yaz ver ya da başka ad seç. DXF oluşturulamadı.")
    return yol


def _eleman_ekle(d: _Dxf, i: int, e: dict):
    tur = str(e.get("tur") or "").strip().lower().translate(_TR)
    k = d._k(e.get("katman"))
    et = f"{i}. eleman ({tur})"
    if tur == "cizgi":
        d.cizgi(k, *(_sayi(e.get(a), f"{et} {a}") for a in ("x1", "y1", "x2", "y2")))
    elif tur == "daire":
        d.daire(k, _sayi(e.get("x"), f"{et} x"), _sayi(e.get("y"), f"{et} y"), _sayi(e.get("r"), f"{et} r", pozitif=True))
    elif tur == "yay":
        d.yay(k, _sayi(e.get("x"), f"{et} x"), _sayi(e.get("y"), f"{et} y"), _sayi(e.get("r"), f"{et} r", pozitif=True),
              _sayi(e.get("baslangic_aci"), f"{et} başlangıç açısı"), _sayi(e.get("bitis_aci"), f"{et} bitiş açısı"))
    elif tur == "yazi":
        d.yazi(k, _sayi(e.get("x"), f"{et} x"), _sayi(e.get("y"), f"{et} y"), _sayi(e.get("yukseklik"), f"{et} yükseklik", pozitif=True), str(e.get("metin") or ""))
    elif tur == "polyline":
        n = e.get("noktalar")
        if not isinstance(n, list) or len(n) < 2:
            raise _Hata(f"{et}: en az 2 nokta gerekli; DXF oluşturulamadı.")
        pts = []
        for j, q in enumerate(n, 1):
            if isinstance(q, dict):
                q = (q.get("x"), q.get("y"))
            if not isinstance(q, (list, tuple)) or len(q) != 2:
                raise _Hata(f"{et}: {j}. nokta [x, y] olmalı; DXF oluşturulamadı.")
            pts.append((_sayi(q[0], f"{et} {j}. nokta x"), _sayi(q[1], f"{et} {j}. nokta y")))
        kap = e.get("kapali")
        d.polyline(k, pts, kap if isinstance(kap, bool) else str(kap).strip().lower() in ("1", "true", "evet"))
    elif tur == "dikdortgen":
        x, y = _sayi(e.get("x"), f"{et} x"), _sayi(e.get("y"), f"{et} y")
        w, h = _sayi(e.get("en"), f"{et} en", pozitif=True), _sayi(e.get("boy"), f"{et} boy", pozitif=True)
        d.polyline(k, [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)
    else:
        raise _Hata(f"{i}. elemanın türü cizgi, daire, yay, yazi, polyline ya da dikdortgen olmalı ('{tur}'); DXF oluşturulamadı.")


def _yaz(d: _Dxf, yol: Path) -> str:
    try:
        yol.write_text(d.metin(), encoding="ascii", newline="")
    except OSError as exc:
        raise _Hata(f"Dosya yazılamadı ({type(exc).__name__}); DXF oluşturulamadı.")
    ozet = ", ".join(f"{v} {k}" for k, v in d.say.items())
    if d.xs:
        sinir = f"; çizim sınırları X {_fmt(min(d.xs))} ile {_fmt(max(d.xs))}, Y {_fmt(min(d.ys))} ile {_fmt(max(d.ys))}"
    else:
        sinir = ""
    return f"DXF yazıldı: {yol}. Elemanlar: {ozet or 'yok'}; katmanlar: {', '.join(d.katman)}{sinir}"


def _olustur(p: dict) -> str:
    kat = _liste(p, "katmanlar", False)
    ele = _liste(p, "elemanlar", True)
    yol = _yol(p)
    d = _Dxf()
    for i, k in enumerate(kat, 1):
        ad = _katman_adi(k.get("ad"))
        d.katman[ad] = _renk(k.get("renk"))
    for i, e in enumerate(ele, 1):
        _eleman_ekle(d, i, e)
    return _yaz(d, yol) + ". Birimsiz DXF; CAD programında birimi sen ayarla. Ön taslaktır."


def _oda_plani(p: dict) -> str:
    odalar = _liste(p, "odalar", True)
    birim = str(p.get("birim") or "mm").strip().lower()
    if birim not in _BIRIM:
        raise _Hata("Birim mm, cm ya da m olmalı; DXF oluşturulamadı.")
    yol = _yol(p)
    d = _Dxf()
    d.katman["ODALAR"] = 7
    d.katman["YAZI"] = 2
    ad_l = []
    toplam = 0.0
    for i, o in enumerate(odalar, 1):
        ad = str(o.get("ad") or f"Oda {i}")
        x, y = _sayi(o.get("x", 0), f"{ad} x"), _sayi(o.get("y", 0), f"{ad} y")
        w, h = _sayi(o.get("en"), f"{ad} eni", pozitif=True), _sayi(o.get("boy"), f"{ad} boyu", pozitif=True)
        d.polyline("ODALAR", [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], True)
        alan = w * h * _BIRIM[birim]
        toplam += alan
        yh = _sayi(p.get("yazi_yuksekligi"), "Yazı yüksekliği", pozitif=True) if p.get("yazi_yuksekligi") not in (None, "") else min(w, h) * 0.08
        etiket = f"{ad} {alan:.2f} m2"
        d.yazi("YAZI", x + w * 0.1, y + h / 2.0, yh, etiket)
        ad_l.append(f"{ad} {alan:.2f} m2".replace(".", ","))
    top = f"{toplam:.2f}".replace(".", ",")
    return (_yaz(d, yol) + f". Odalar: {'; '.join(ad_l)}; toplam {top} m2 ({birim} birimi varsayıldı). "
            "Plan yalnızca oda dikdörtgenleridir; duvar kalınlığı, kapı ve pencere yoktur. Ön taslaktır.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "olustur":
            return _olustur(p)
        if islem == "oda_plani":
            return _oda_plani(p)
        return "Geçerli bir işlem belirlenemedi. İşlemler: olustur, oda_plani."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
