"""Parametrik 3B model üretici: temel parçalardan ASCII STL çıktısı, hacim, yüzey alanı ve kütle (S054). Yalnız standart kütüphane."""

from __future__ import annotations

import json
import math
import os
import re
from pathlib import Path

PLUGIN = {
    "name": "model_3b_uretici",
    "description": (
        "Parametrik 3B parça üretir ve STL (ASCII, milimetre) dosyası yazar; 3B yazıcı, dilimleyici ya da CAD programında açılır. "
        "sekil=kutu (x, y, z), silindir (cap, yukseklik), boru (dis_cap, ic_cap, yukseklik), kesik_koni (alt_cap, ust_cap, yukseklik; ust_cap 0 ise koni), kure (cap), "
        "profil (noktalar [[x,y],...] kapalı çokgen ve yukseklik; L, T, U profil gibi kesitlerin ekstrüzyonu, delik içermez). "
        "Çıktıda hacim, yüzey alanı, sınır kutusu, üçgen sayısı, ağın kapalı olup olmadığı ve yogunluk (g/cm3) verilirse kütle bulunur. "
        "Örnekler: '40x30x10 kutu STL', 'çap 20 yükseklik 50 silindir', 'dış çap 30 iç çap 20 boy 15 boru', 'noktalar 0,0 40,0 40,10 10,10 10,40 0,40 yükseklik 5 L profil'. "
        "Parça tabanı z=0 düzleminde, x ve y eksenlerinde merkezdedir (profilde verilen koordinatlar aynen kalır). "
        "Dosya varsayılan olarak kullanıcı klasörü altındaki JARVIS_modeller klasörüne yazılır ve var olan dosyanın üzerine yazılmaz. "
        "Yuvarlak şekiller çokgenle yaklaşıklanır (segment sayısı ayarlanabilir), hacim bu yüzden analitik değerden biraz küçüktür. Boolean (delik açma) işlemi yoktur. Ön modeldir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["uret"], "description": "İşlem; yalnız uret (varsayılan)."},
            "sekil": {"type": "string", "enum": ["kutu", "silindir", "boru", "kesik_koni", "kure", "profil"], "description": "Üretilecek şekil."},
            "x": {"type": "number", "description": "Kutu genişliği, mm."},
            "y": {"type": "number", "description": "Kutu derinliği, mm."},
            "z": {"type": "number", "description": "Kutu yüksekliği, mm."},
            "cap": {"type": "number", "description": "Silindir ya da küre çapı, mm."},
            "dis_cap": {"type": "number", "description": "Boru dış çapı, mm."},
            "ic_cap": {"type": "number", "description": "Boru iç çapı, mm."},
            "alt_cap": {"type": "number", "description": "Kesik koni alt çapı, mm."},
            "ust_cap": {"type": "number", "description": "Kesik koni üst çapı, mm (0 ise koni)."},
            "yukseklik": {"type": "number", "description": "Yükseklik ya da boy, mm."},
            "noktalar": {"type": "array", "description": "Profil köşe noktaları [[x,y],...] mm.", "items": {"type": "array", "items": {"type": "number"}}},
            "segment": {"type": "number", "description": "Yuvarlak şekillerde çevre bölme sayısı, 8 ile 360. Varsayılan 64."},
            "yogunluk": {"type": "number", "description": "Malzeme yoğunluğu g/cm3 (kütle hesabı için, isteğe bağlı; sen verirsin)."},
            "dosya_adi": {"type": "string", "description": "Dosya adı (uzantısız ya da .stl)."},
            "cikti_klasoru": {"type": "string", "description": "Çıktı klasörü."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan dosyanın üzerine yazmaya izin ver. Varsayılan hayır."},
        },
        "required": ["sekil"],
    },
}


class _Hata(Exception):
    pass


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _sayi(p: dict, ad: str, etiket: str, *, zorunlu: bool = True, varsayilan=None, alt=0.0, ust=1e5, alt_dahil=False):
    v = p.get(ad)
    if v is None or (isinstance(v, str) and not v.strip()):
        if zorunlu:
            raise _Hata(f"{etiket} gerekli; model üretilemedi.")
        return varsayilan
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; model üretilemedi.")
    if not math.isfinite(x) or x > ust or (x < alt if alt_dahil else x <= alt):
        raise _Hata(f"{etiket} {('en az ' + _f(alt, 0)) if alt_dahil else 'sıfırdan büyük'} ve en çok {_f(ust, 0)} olmalı; model üretilemedi.")
    return x


# ---- ağ yardımcıları: üçgen = (a, b, c) noktaları, dışa bakan, saat yönünün tersi ----

def _halka_yan(r: float, z0: float, z1: float, n: int, dis: bool):
    t = []
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = 2 * math.pi * (i + 1) / n
        p0 = (r * math.cos(a0), r * math.sin(a0))
        p1 = (r * math.cos(a1), r * math.sin(a1))
        if dis:
            t.append(((p0[0], p0[1], z0), (p1[0], p1[1], z0), (p1[0], p1[1], z1)))
            t.append(((p0[0], p0[1], z0), (p1[0], p1[1], z1), (p0[0], p0[1], z1)))
        else:
            t.append(((p0[0], p0[1], z0), (p1[0], p1[1], z1), (p1[0], p1[1], z0)))
            t.append(((p0[0], p0[1], z0), (p0[0], p0[1], z1), (p1[0], p1[1], z1)))
    return t


def _kutu(x, y, z):
    hx, hy = x / 2.0, y / 2.0
    v = [(-hx, -hy, 0), (hx, -hy, 0), (hx, hy, 0), (-hx, hy, 0), (-hx, -hy, z), (hx, -hy, z), (hx, hy, z), (-hx, hy, z)]
    q = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    t = []
    for a, b, c, d in q:
        t.append((v[a], v[b], v[c]))
        t.append((v[a], v[c], v[d]))
    return t


def _kesik_koni(r0, r1, h, n):
    t = []
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = 2 * math.pi * (i + 1) / n
        b0 = (r0 * math.cos(a0), r0 * math.sin(a0), 0.0)
        b1 = (r0 * math.cos(a1), r0 * math.sin(a1), 0.0)
        u0 = (r1 * math.cos(a0), r1 * math.sin(a0), h)
        u1 = (r1 * math.cos(a1), r1 * math.sin(a1), h)
        t.append(((0.0, 0.0, 0.0), b1, b0))
        if r1 > 1e-12:
            t.append((b0, b1, u1))
            t.append((b0, u1, u0))
            t.append(((0.0, 0.0, h), u0, u1))
        else:
            t.append((b0, b1, (0.0, 0.0, h)))
    return t


def _boru(R, r, h, n):
    t = _halka_yan(R, 0.0, h, n, True) + _halka_yan(r, 0.0, h, n, False)
    for i in range(n):
        a0 = 2 * math.pi * i / n
        a1 = 2 * math.pi * (i + 1) / n
        o0 = (R * math.cos(a0), R * math.sin(a0))
        o1 = (R * math.cos(a1), R * math.sin(a1))
        i0 = (r * math.cos(a0), r * math.sin(a0))
        i1 = (r * math.cos(a1), r * math.sin(a1))
        # üst yüz (+z), saat yönünün tersi
        t.append(((o0[0], o0[1], h), (o1[0], o1[1], h), (i1[0], i1[1], h)))
        t.append(((o0[0], o0[1], h), (i1[0], i1[1], h), (i0[0], i0[1], h)))
        # alt yüz (-z)
        t.append(((o0[0], o0[1], 0.0), (i1[0], i1[1], 0.0), (o1[0], o1[1], 0.0)))
        t.append(((o0[0], o0[1], 0.0), (i0[0], i0[1], 0.0), (i1[0], i1[1], 0.0)))
    return t


def _kure(r, n):
    m = max(4, n // 2)
    halka = []
    for j in range(m + 1):
        th = math.pi * j / m
        halka.append([(r * math.sin(th) * math.cos(2 * math.pi * i / n), r * math.sin(th) * math.sin(2 * math.pi * i / n), r * (1 - math.cos(th)))
                      for i in range(n)])
    # z: 0 (alt kutup) ... 2r (üst kutup); merkez z=r. Alt kutup için th=0 dikkat: z = r - r*cos(th)
    t = []
    for j in range(m):
        for i in range(n):
            i2 = (i + 1) % n
            a, b = halka[j][i], halka[j][i2]
            c, d = halka[j + 1][i2], halka[j + 1][i]
            if j == 0:
                t.append((a, c, d))
            elif j == m - 1:
                t.append((a, b, c))
            else:
                t.append((a, b, c))
                t.append((a, c, d))
    return t


def _alan2(pts):
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1] for i in range(len(pts)))


def _icinde(pt, a, b, c):
    def cr(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    d1, d2, d3 = cr(a, b, pt), cr(b, c, pt), cr(c, a, pt)
    return d1 >= -1e-12 and d2 >= -1e-12 and d3 >= -1e-12


def _ucgenle(pts):
    """Basit çokgeni (saat yönünün tersi sıralı) kulak kırpma ile üçgenlere böler; indeks üçlüleri döndürür."""
    idx = list(range(len(pts)))
    sonuc = []
    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        kesildi = False
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]) <= 1e-12:
                continue
            if any(_icinde(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            sonuc.append((i0, i1, i2))
            idx.pop(k)
            kesildi = True
            break
        if not kesildi:
            raise _Hata("Profil çokgeni basit (kendini kesmeyen) olmalı; model üretilemedi.")
    sonuc.append((idx[0], idx[1], idx[2]))
    return sonuc


def _profil(pts, h):
    if _alan2(pts) < 0:
        pts = pts[::-1]
    n = len(pts)
    t = []
    for i0, i1, i2 in _ucgenle(pts):
        a, b, c = pts[i0], pts[i1], pts[i2]
        t.append(((a[0], a[1], h), (b[0], b[1], h), (c[0], c[1], h)))
        t.append(((a[0], a[1], 0.0), (c[0], c[1], 0.0), (b[0], b[1], 0.0)))
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        t.append(((a[0], a[1], 0.0), (b[0], b[1], 0.0), (b[0], b[1], h)))
        t.append(((a[0], a[1], 0.0), (b[0], b[1], h), (a[0], a[1], h)))
    return t


# ---- ölçüler ----

def _olc(t):
    vol = 0.0
    alan = 0.0
    mn = [1e30] * 3
    mx = [-1e30] * 3
    kenar: dict = {}
    for a, b, c in t:
        vol += (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6.0
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        alan += 0.5 * math.sqrt((uy * vz - uz * vy) ** 2 + (uz * vx - ux * vz) ** 2 + (ux * vy - uy * vx) ** 2)
        for q in (a, b, c):
            for k in range(3):
                mn[k] = min(mn[k], q[k])
                mx[k] = max(mx[k], q[k])
        for u, w in ((a, b), (b, c), (c, a)):
            ku = tuple(round(x, 6) for x in u)
            kw = tuple(round(x, 6) for x in w)
            kenar[(ku, kw)] = kenar.get((ku, kw), 0) + 1
    kapali = all(kenar.get((w, u), 0) == s for (u, w), s in kenar.items())
    return vol, alan, mn, mx, kapali


def _ad_temizle(s: str) -> str:
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    s = str(s).translate(tr)
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("._")
    return s[:60]


def _yaz(t, yol: Path, ad: str):
    satir = [f"solid {ad}"]
    for a, b, c in t:
        ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
        vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        L = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
        satir.append(f"  facet normal {nx / L:.6e} {ny / L:.6e} {nz / L:.6e}")
        satir.append("    outer loop")
        for q in (a, b, c):
            satir.append(f"      vertex {q[0]:.6f} {q[1]:.6f} {q[2]:.6f}")
        satir.append("    endloop")
        satir.append("  endfacet")
    satir.append(f"endsolid {ad}")
    yol.write_text("\n".join(satir) + "\n", encoding="ascii", newline="\n")


def _uret(p: dict) -> str:
    sekil = str(p.get("sekil") or "").strip().lower().replace("ı", "i").replace("ş", "s").replace("ü", "u").replace("ç", "c").replace("ö", "o")
    seg = int(_sayi(p, "segment", "Segment sayısı", zorunlu=False, varsayilan=64, alt=8, ust=360, alt_dahil=True))
    analitik = None
    if sekil == "kutu":
        x, y, z = (_sayi(p, k, e) for k, e in (("x", "Kutu x ölçüsü"), ("y", "Kutu y ölçüsü"), ("z", "Kutu z ölçüsü")))
        t = _kutu(x, y, z)
        analitik = x * y * z
        tarif = f"kutu {_f(x, 2)} x {_f(y, 2)} x {_f(z, 2)} mm"
    elif sekil == "silindir":
        d = _sayi(p, "cap", "Çap")
        h = _sayi(p, "yukseklik", "Yükseklik")
        t = _kesik_koni(d / 2.0, d / 2.0, h, seg)
        analitik = math.pi * (d / 2.0) ** 2 * h
        tarif = f"silindir çap {_f(d, 2)} mm, yükseklik {_f(h, 2)} mm, {seg} segment"
    elif sekil == "boru":
        D = _sayi(p, "dis_cap", "Dış çap")
        d = _sayi(p, "ic_cap", "İç çap")
        h = _sayi(p, "yukseklik", "Yükseklik")
        if d >= D:
            raise _Hata("İç çap dış çaptan küçük olmalı; model üretilemedi.")
        t = _boru(D / 2.0, d / 2.0, h, seg)
        analitik = math.pi * ((D / 2.0) ** 2 - (d / 2.0) ** 2) * h
        tarif = f"boru dış çap {_f(D, 2)} mm, iç çap {_f(d, 2)} mm, boy {_f(h, 2)} mm, {seg} segment"
    elif sekil == "kesik_koni":
        r0 = _sayi(p, "alt_cap", "Alt çap") / 2.0
        r1 = _sayi(p, "ust_cap", "Üst çap", zorunlu=False, varsayilan=0.0, alt=0.0, alt_dahil=True) / 2.0
        h = _sayi(p, "yukseklik", "Yükseklik")
        t = _kesik_koni(r0, r1, h, seg)
        analitik = math.pi * h / 3.0 * (r0 * r0 + r0 * r1 + r1 * r1)
        tarif = f"{'koni' if r1 == 0 else 'kesik koni'} alt çap {_f(2 * r0, 2)} mm, üst çap {_f(2 * r1, 2)} mm, yükseklik {_f(h, 2)} mm, {seg} segment"
    elif sekil == "kure":
        d = _sayi(p, "cap", "Çap")
        t = _kure(d / 2.0, seg)
        analitik = 4.0 / 3.0 * math.pi * (d / 2.0) ** 3
        tarif = f"küre çap {_f(d, 2)} mm, {seg} segment"
    elif sekil == "profil":
        h = _sayi(p, "yukseklik", "Yükseklik")
        ham = p.get("noktalar")
        if isinstance(ham, str):
            try:
                ham = json.loads(ham)
            except ValueError:
                raise _Hata("Noktalar [[x,y],...] biçiminde olmalı; model üretilemedi.")
        if not isinstance(ham, list) or len(ham) < 3 or len(ham) > 500:
            raise _Hata("Profil için 3 ile 500 arası [x,y] noktası gerekli; model üretilemedi.")
        pts = []
        for q in ham:
            try:
                a, b = float(q[0]), float(q[1])
            except (TypeError, ValueError, IndexError, KeyError):
                raise _Hata("Noktalar [x,y] sayı çifti olmalı; model üretilemedi.")
            if not (math.isfinite(a) and math.isfinite(b)) or abs(a) > 1e5 or abs(b) > 1e5:
                raise _Hata("Nokta koordinatları geçerli ve 100000 mm altında olmalı; model üretilemedi.")
            pts.append((a, b))
        if abs(_alan2(pts)) < 1e-9:
            raise _Hata("Profilin alanı sıfır; model üretilemedi.")
        t = _profil(pts, h)
        analitik = abs(_alan2(pts)) * h
        tarif = f"profil ({len(pts)} köşe), kesit alanı {_f(abs(_alan2(pts)), 2)} mm2, yükseklik {_f(h, 2)} mm"
    else:
        raise _Hata("Geçerli bir şekil belirlenemedi. Şekiller: kutu, silindir, boru, kesik_koni, kure, profil.")
    if len(t) > 200000:
        raise _Hata("Model çok büyük; segment sayısını düşür.")
    vol, alan, mn, mx, kapali = _olc(t)
    yog = _sayi(p, "yogunluk", "Yoğunluk", zorunlu=False, varsayilan=None, alt=0.0, ust=30.0)

    ad = _ad_temizle(str(p.get("dosya_adi") or "").strip())
    if ad.lower().endswith(".stl"):
        ad = ad[:-4]
    if not ad:
        ad = sekil
    klasor = Path(str(p.get("cikti_klasoru") or "").strip() or (Path.home() / "JARVIS_modeller")).expanduser()
    yol = klasor / (ad + ".stl")
    if yol.exists() and not p.get("uzerine_yaz"):
        raise _Hata(f"{yol.name} zaten var; üzerine yazmadım. Farklı bir dosya adı ver ya da üzerine yazmayı iste.")
    klasor.mkdir(parents=True, exist_ok=True)
    _yaz(t, yol, ad)

    s = (f"{tarif} üretildi, dosya {yol}. Üçgen sayısı {len(t)}, ağ {'kapalı' if kapali else 'kapalı değil'}. "
         f"Sınır kutusu x {_f(mx[0] - mn[0], 2)}, y {_f(mx[1] - mn[1], 2)}, z {_f(mx[2] - mn[2], 2)} mm. "
         f"Hacim {_f(vol / 1000.0, 3)} cm3 ({_f(vol, 1)} mm3), yüzey alanı {_f(alan / 100.0, 2)} cm2.")
    if analitik and abs(analitik - vol) / analitik > 1e-3:
        s += f" Çokgen yaklaşımı nedeniyle hacim analitik değerin ({_f(analitik / 1000.0, 3)} cm3) yüzde {_f((analitik - vol) / analitik * 100.0, 2)} altında."
    if yog is not None:
        s += f" Verdiğin yoğunlukla ({_f(yog, 3)} g/cm3) kütle {_f(vol / 1000.0 * yog, 2)} g."
    return s + " Birim milimetredir; parça tabanı z=0 düzlemindedir. Ön modeldir, boolean işlemi yoktur."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        return _uret(p)
    except _Hata as e:
        return str(e)
    except OSError as exc:
        return f"Dosya yazılamadı: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
