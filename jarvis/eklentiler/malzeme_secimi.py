"""Malzeme seçimi: parça ağırlığı ve maliyeti, Ashby performans indeksleri, filtre ve ağırlıklı puanlama (S043)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "malzeme_secimi",
    "description": (
        "Malzeme seçimi ön hesabı. islem=agirlik: plaka, dikdörtgen çubuk, mil, boru ya da verilen hacimden parça kütlesi ve maliyeti. "
        "islem=karsilastir: senin verdiğin malzeme listesinden (ad, yogunluk_kg_m3, akma_mpa, e_mpa, fiyat_kg ve istediğin başka özellikler) "
        "filtre (en az, en çok), Ashby özgül indeksleri (özgül dayanım, özgül rijitlik, hafif kiriş ve plaka indeksleri, fiyat varsa maliyete göre) "
        "ve ağırlıklı puanlama ile sıralama yapar. "
        "Örnekler: '1000x500x10 mm çelik plaka kaç kg', 'çelik, alüminyum ve titanyumu akma ve yoğunluğa göre karşılaştır', 'akması en az 250 olanlar arasında en ucuz'. "
        "Malzeme özellikleri ve fiyatlar sendendir, kataloglardan ya da tedarikçiden alınmalıdır; uydurmam ve içeride malzeme tablosu yoktur. "
        "Sonuç ön elemedir; yorulma, korozyon, işlenebilirlik, tedarik ve standart uygunluğu ayrıca incelenmelidir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["agirlik", "karsilastir"], "description": "Yapılacak hesap."},
            "sekil": {"type": "string", "enum": ["plaka", "cubuk", "mil", "boru", "hacim"], "description": "Parça şekli (agirlik için). plaka ve cubuk: en, boy ve kalinlik/yukseklik; mil: cap ve boy; boru: dis cap, et kalinligi ve boy."},
            "en_mm": {"type": "number", "description": "Plaka ya da çubuk eni, mm."},
            "boy_mm": {"type": "number", "description": "Boy, mm."},
            "kalinlik_mm": {"type": "number", "description": "Plaka kalınlığı ya da çubuk yüksekliği, mm."},
            "cap_mm": {"type": "number", "description": "Mil çapı ya da boru dış çapı, mm."},
            "et_mm": {"type": "number", "description": "Boru et kalınlığı, mm."},
            "hacim_cm3": {"type": "number", "description": "Doğrudan hacim, cm3."},
            "adet": {"type": "number", "description": "Parça adedi. Varsayılan 1."},
            "yogunluk_kg_m3": {"type": "number", "description": "Malzeme yoğunluğu, kg/m3."},
            "fiyat_kg": {"type": "number", "description": "Birim kütle fiyatı (para birimi/kg)."},
            "fire_yuzde": {"type": "number", "description": "Talaş ya da kesim firesi, yüzde. Varsayılan 0."},
            "malzemeler": {"type": "array", "description": "Aday malzemeler: ad ve özellikler (sayısal alanlar).", "items": {"type": "object"}},
            "filtreler": {"type": "array", "description": "Elemeler: [{ozellik, en_az, en_cok}].", "items": {"type": "object"}},
            "kriterler": {"type": "array", "description": "Puanlama: [{ozellik, agirlik, yon}] yon enb (büyük iyi) ya da enk (küçük iyi).", "items": {"type": "object"}},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _n(p: dict, ad: str, etiket: str, *, zorunlu: bool = False, varsayilan=None, alt=None, ust=None):
    v = p.get(ad)
    if v is None or (isinstance(v, str) and not v.strip()):
        if zorunlu:
            raise _Hata(f"{etiket} gerekli; hesap yapılamadı.")
        return varsayilan
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if not math.isfinite(x):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if (alt is not None and x <= alt) or (ust is not None and x > ust):
        raise _Hata(f"{etiket} {alt} değerinden büyük ve en çok {ust} olmalı; hesap yapılamadı.")
    return x


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _liste(p: dict, ad: str, zorunlu: bool = True) -> list:
    v = p.get(ad)
    if v is None or v == "":
        if zorunlu:
            raise _Hata(f"{ad} listesi gerekli; hesap yapılamadı.")
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata(f"{ad} geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(v, list) or any(not isinstance(i, dict) for i in v):
        raise _Hata(f"{ad} nesne listesi olmalı; hesap yapılamadı.")
    return v


def _agirlik(p: dict) -> str:
    sekil = str(p.get("sekil") or "").strip().lower()
    rho = _n(p, "yogunluk_kg_m3", "Yoğunluk", zorunlu=True, alt=0, ust=30000)
    adet = _n(p, "adet", "Adet", varsayilan=1.0, alt=0, ust=1e9)
    fire = _n(p, "fire_yuzde", "Fire", varsayilan=0.0, alt=-1, ust=99)
    if sekil in ("plaka", "cubuk"):
        a = _n(p, "en_mm", "En", zorunlu=True, alt=0, ust=1e6)
        b = _n(p, "boy_mm", "Boy", zorunlu=True, alt=0, ust=1e6)
        c = _n(p, "kalinlik_mm", "Kalınlık (yükseklik)", zorunlu=True, alt=0, ust=1e6)
        v = a * b * c
        ac = f"{sekil} {_f(a, 1)} x {_f(b, 1)} x {_f(c, 1)} mm"
    elif sekil == "mil":
        d = _n(p, "cap_mm", "Çap", zorunlu=True, alt=0, ust=1e6)
        L = _n(p, "boy_mm", "Boy", zorunlu=True, alt=0, ust=1e6)
        v = math.pi / 4.0 * d * d * L
        ac = f"mil çap {_f(d, 1)} mm, boy {_f(L, 1)} mm"
    elif sekil == "boru":
        d = _n(p, "cap_mm", "Dış çap", zorunlu=True, alt=0, ust=1e6)
        t = _n(p, "et_mm", "Et kalınlığı", zorunlu=True, alt=0, ust=1e6)
        L = _n(p, "boy_mm", "Boy", zorunlu=True, alt=0, ust=1e6)
        if 2 * t >= d:
            raise _Hata("Et kalınlığı çapın yarısından küçük olmalı; hesap yapılamadı.")
        v = math.pi / 4.0 * (d * d - (d - 2 * t) ** 2) * L
        ac = f"boru dış çap {_f(d, 1)} mm, et {_f(t, 2)} mm, boy {_f(L, 1)} mm"
    elif sekil == "hacim":
        v = _n(p, "hacim_cm3", "Hacim", zorunlu=True, alt=0, ust=1e12) * 1000.0
        ac = f"hacim {_f(v / 1000.0, 2)} cm3"
    else:
        raise _Hata("Şekil plaka, cubuk, mil, boru ya da hacim olmalı; hesap yapılamadı.")
    kg = v * 1e-9 * rho
    s = f"{ac}, yoğunluk {_f(rho, 0)} kg/m3: hacim {_f(v / 1000.0, 2)} cm3, parça kütlesi {_f(kg, 3)} kg"
    if adet != 1:
        s += f", {_f(adet, 0)} adet toplam {_f(kg * adet, 3)} kg"
    fiyat = _n(p, "fiyat_kg", "Fiyat", alt=-1, ust=1e12)
    if fire:
        kgf = kg / (1.0 - fire / 100.0)
        s += f". Yüzde {_f(fire, 1)} fire ile tedarik edilecek ham kütle {_f(kgf, 3)} kg (parça başına)"
        kg = kgf
    if fiyat is not None:
        s += f". Fiyat {_f(fiyat, 2)} /kg ile parça başına malzeme maliyeti {_f(kg * fiyat, 2)}" + (f", toplam {_f(kg * fiyat * adet, 2)}" if adet != 1 else "")
    return s + ". Ön hesaptır."


_INDEKS = (
    ("ozgul_dayanim", "özgül dayanım akma/yoğunluk", ("akma_mpa",), lambda r, y, e: y / r * 1000.0, "kN m/kg"),
    ("ozgul_rijitlik", "özgül rijitlik E/yoğunluk", ("e_mpa",), lambda r, y, e: e / r * 1000.0 / 1000.0, "MN m/kg"),
    ("hafif_kiris_rijitlik", "hafif rijit kiriş E üssü 1/2 / yoğunluk", ("e_mpa",), lambda r, y, e: math.sqrt(e / 1000.0) / (r / 1000.0), "GPa^0,5 / (Mg/m3)"),
    ("hafif_plaka_rijitlik", "hafif rijit plaka E üssü 1/3 / yoğunluk", ("e_mpa",), lambda r, y, e: (e / 1000.0) ** (1.0 / 3.0) / (r / 1000.0), "GPa^(1/3) / (Mg/m3)"),
    ("hafif_kiris_dayanim", "hafif dayanıklı kiriş akma üssü 2/3 / yoğunluk", ("akma_mpa",), lambda r, y, e: y ** (2.0 / 3.0) / (r / 1000.0), "MPa^(2/3) / (Mg/m3)"),
)


def _sayi(m: dict, ad: str, etiket: str):
    v = m.get(ad)
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if not math.isfinite(x):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    return x


def _karsilastir(p: dict) -> str:
    mal = _liste(p, "malzemeler")
    if len(mal) < 2:
        raise _Hata("En az iki aday malzeme gerekli; hesap yapılamadı.")
    flt = _liste(p, "filtreler", zorunlu=False)
    krt = _liste(p, "kriterler", zorunlu=False)
    adlar = []
    for i, m in enumerate(mal, 1):
        ad = str(m.get("ad") or f"{i}. malzeme").strip()
        if ad in adlar:
            raise _Hata(f"'{ad}' adı birden fazla; adlar benzersiz olmalı. Hesap yapılamadı.")
        adlar.append(ad)
    elenen = []
    kalan = []
    for ad, m in zip(adlar, mal):
        ok = True
        for j, f in enumerate(flt, 1):
            oz = str(f.get("ozellik") or "").strip()
            if not oz:
                raise _Hata(f"{j}. filtrede özellik adı gerekli; hesap yapılamadı.")
            v = _sayi(m, oz, f"{ad} {oz}")
            lo = _sayi(f, "en_az", "en_az")
            hi = _sayi(f, "en_cok", "en_cok")
            if v is None:
                elenen.append(f"{ad} ({oz} verilmemiş)")
                ok = False
                break
            if (lo is not None and v < lo) or (hi is not None and v > hi):
                elenen.append(f"{ad} ({oz} {_f(v, 2)})")
                ok = False
                break
        if ok:
            kalan.append((ad, m))
    if not kalan:
        return "Filtrelere uyan malzeme yok. Elenenler: " + "; ".join(elenen) + ". Filtreleri gevşetmeyi dene."
    s = f"{len(mal)} aday, {len(kalan)} malzeme filtreden geçti" + (". Elenenler: " + "; ".join(elenen) if elenen else "") + ". "
    # Ashby indeksleri
    satir = []
    for ad, m in kalan:
        r = _sayi(m, "yogunluk_kg_m3", f"{ad} yoğunluk")
        y = _sayi(m, "akma_mpa", f"{ad} akma")
        e = _sayi(m, "e_mpa", f"{ad} E")
        fy = _sayi(m, "fiyat_kg", f"{ad} fiyat")
        if r is not None and r <= 0:
            raise _Hata(f"{ad} yoğunluğu pozitif olmalı; hesap yapılamadı.")
        t = []
        if r:
            for kod, ac, gerek, fn, birim in _INDEKS:
                deger = {"akma_mpa": y, "e_mpa": e}
                if all(deger[g] is not None and deger[g] > 0 for g in gerek):
                    t.append((kod, fn(r, y if y else 0.0, e if e else 0.0)))
        satir.append((ad, r, y, e, fy, dict(t)))
    ind_ad = {k: (ac, b) for k, ac, g, fn, b in _INDEKS}
    metin = []
    for kod in ind_ad:
        degerler = [(a, d[kod]) for a, _r, _y, _e, _f2, d in satir if kod in d]
        if len(degerler) >= 2 or (len(degerler) == 1 and len(satir) == 1):
            degerler.sort(key=lambda x: -x[1])
            metin.append(f"{ind_ad[kod][0]} ({ind_ad[kod][1]}): " + ", ".join(f"{a} {_f(v, 2)}" for a, v in degerler))
    if metin:
        s += "Özgül indeksler (büyük iyi): " + "; ".join(metin) + ". "
    # maliyete göre
    mk = []
    for a, r, y, e, fy, d in satir:
        if fy and fy > 0 and y and r:
            mk.append((a, y / r * 1000.0 / fy))
    if len(mk) >= 2:
        mk.sort(key=lambda x: -x[1])
        s += "Birim fiyat başına özgül dayanım (kN m/kg ÷ fiyat/kg, büyük iyi): " + ", ".join(f"{a} {_f(v, 2)}" for a, v in mk) + ". "
    # ağırlıklı puan
    if krt:
        for j, k in enumerate(krt, 1):
            if not str(k.get("ozellik") or "").strip():
                raise _Hata(f"{j}. kriterde özellik adı gerekli; hesap yapılamadı.")
        puan = {a: 0.0 for a, _ in kalan}
        wt = 0.0
        for k in krt:
            oz = str(k["ozellik"]).strip()
            w = _sayi(k, "agirlik", "ağırlık")
            w = 1.0 if w is None else w
            if w < 0:
                raise _Hata("Kriter ağırlıkları negatif olamaz; hesap yapılamadı.")
            yon = str(k.get("yon") or "enb").strip().lower()
            if yon not in ("enb", "enk"):
                raise _Hata("Kriter yönü enb ya da enk olmalı; hesap yapılamadı.")
            vals = {}
            for ad, m in kalan:
                v = _sayi(m, oz, f"{ad} {oz}")
                if v is None:
                    raise _Hata(f"{ad} için '{oz}' değeri verilmemiş; puanlama yapılamadı.")
                if v <= 0:
                    raise _Hata(f"'{oz}' değerleri puanlama için pozitif olmalı ({ad}); hesap yapılamadı.")
                vals[ad] = v
            en = max(vals.values()) if yon == "enb" else min(vals.values())
            for ad, v in vals.items():
                puan[ad] += w * ((v / en) if yon == "enb" else (en / v))
            wt += w
        if wt <= 0:
            raise _Hata("Ağırlıkların toplamı pozitif olmalı; hesap yapılamadı.")
        sira = sorted(puan.items(), key=lambda x: -x[1])
        s += "Ağırlıklı puan (en iyi değere oranla, 100 üzerinden): " + ", ".join(f"{a} {_f(v / wt * 100.0, 1)}" for a, v in sira) + f". En yüksek puan {sira[0][0]}. "
    elif not metin and not mk:
        s += "İndeks ya da puan için yoğunluk, akma, E ya da kriter ver. "
    return s + "Puanlar oranla normalizasyona ve senin verdiğin ağırlıklara bağlıdır, sıralama ağırlıklar değişince değişir. Ön hesaptır."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "agirlik":
            return _agirlik(p)
        if islem == "karsilastir":
            return _karsilastir(p)
        return "Geçerli bir işlem belirlenemedi. İşlemler: agirlik, karsilastir."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
