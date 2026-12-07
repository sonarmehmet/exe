"""Elektrik tesisatı ön hesapları: yük akımı, kablo kesiti, gerilim düşümü, sigorta seçimi (S008)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "elektrik_tesisat_hesabi",
    "description": (
        "Elektrik tesisatı ön hesapları. islem=akim: güçten yük akımı. islem=kablo_kesiti: gerilim düşümüne göre en küçük standart kablo kesiti. "
        "islem=gerilim_dusumu: verilen kesitte gerilim düşümü. islem=sigorta_secimi: yük akımına göre standart sigorta değeri ve kablo akım taşıma kontrolü. "
        "Örnekler: '10 kW'lık trifaze motorun akımı kaç', '50 metre mesafeye kaç kesit kablo çekilir', '16 mm2 kabloda gerilim düşümü', 'bu yüke kaç amper sigorta'. "
        "Kablo akım taşıma kapasitesini (iz_a) katalogdan sen ver; uydurmam. Sonuç ön boyutlandırmadır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["akim", "kablo_kesiti", "gerilim_dusumu", "sigorta_secimi"], "description": "Yapılacak hesap."},
            "guc_kw": {"type": "number", "description": "Yük gücü kW (akım verilmediyse)."},
            "akim_a": {"type": "number", "description": "Yük akımı amper (güç yerine)."},
            "faz": {"type": "integer", "description": "1 (monofaz) ya da 3 (trifaze). Varsayılan 3."},
            "gerilim_v": {"type": "number", "description": "Şebeke gerilimi V (trifazede hat gerilimi). Varsayılan: 3 faz için 400, 1 faz için 230."},
            "cos_phi": {"type": "number", "description": "Güç faktörü 0,1-1. Varsayılan 0,85."},
            "verim": {"type": "number", "description": "Motor verimi 0,1-1 (güç mil gücüyse). Varsayılan 1."},
            "uzunluk_m": {"type": "number", "description": "Kablo boyu metre (tek yön)."},
            "iletken": {"type": "string", "enum": ["bakir", "aluminyum"], "description": "İletken malzemesi. Varsayılan bakır."},
            "kesit_mm2": {"type": "number", "description": "Kablo kesiti mm2 (gerilim_dusumu için)."},
            "izin_verilen_dusum_yuzde": {"type": "number", "description": "İzin verilen gerilim düşümü yüzde. Varsayılan 3 (şartnameye göre sen ver)."},
            "calisma_sicakligi_c": {"type": "number", "description": "İletken çalışma sıcaklığı °C. Varsayılan 70."},
            "reaktans_mohm_m": {"type": "number", "description": "Kablo reaktansı mΩ/m. Varsayılan 0,08."},
            "iz_a": {"type": "number", "description": "Kablonun döşeme koşulundaki akım taşıma kapasitesi A (katalogdan)."},
        },
        "required": ["islem"],
    },
}

KESITLER = [1.5, 2.5, 4, 6, 10, 16, 25, 35, 50, 70, 95, 120, 150, 185, 240, 300]
SIGORTALAR = [6, 10, 13, 16, 20, 25, 32, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250]
# 20 °C özdirenç (Ω·mm²/m) ve sıcaklık katsayısı
OZDIRENC = {"bakir": (1 / 56.0, 0.00393), "aluminyum": (1 / 35.0, 0.00403)}


class _Hata(Exception):
    pass


def _n(p: dict, ad: str, etiket: str, *, zorunlu: bool = False, varsayilan: float | None = None, alt: float | None = None, ust: float | None = None) -> float | None:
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
    if (alt is not None and x < alt) or (ust is not None and x > ust):
        raise _Hata(f"{etiket} {alt} ile {ust} arasında olmalı; hesap yapılamadı.")
    return x


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _ortak(p: dict) -> tuple[int, float, float]:
    faz = int(_n(p, "faz", "Faz sayısı", varsayilan=3, alt=1, ust=3) or 3)
    if faz not in (1, 3):
        raise _Hata("Faz sayısı 1 ya da 3 olmalı; hesap yapılamadı.")
    u = _n(p, "gerilim_v", "Gerilim", varsayilan=400.0 if faz == 3 else 230.0, alt=12, ust=36000)
    cos = _n(p, "cos_phi", "Güç faktörü", varsayilan=0.85, alt=0.1, ust=1)
    return faz, float(u), float(cos)


def _yuk_akimi(p: dict) -> tuple[float, str]:
    faz, u, cos = _ortak(p)
    a = _n(p, "akim_a", "Yük akımı", alt=0.001, ust=100000)
    if a is not None:
        return a, f"Yük akımı verilen değer: {_f(a)} A."
    kw = _n(p, "guc_kw", "Yük gücü", zorunlu=True, alt=0.001, ust=100000)
    verim = _n(p, "verim", "Verim", varsayilan=1.0, alt=0.1, ust=1)
    k = math.sqrt(3) if faz == 3 else 1.0
    i = kw * 1000.0 / (k * u * cos * verim)
    return i, f"{_f(kw)} kW, {faz} faz, {_f(u, 0)} V, cos fi {_f(cos)}, verim {_f(verim)} için yük akımı {_f(i)} A."


def _dusum(i: float, s: float, l: float, p: dict) -> tuple[float, float, str]:
    faz, u, cos = _ortak(p)
    ilet = str(p.get("iletken") or "bakir").strip().lower().replace("ı", "i").replace("ü", "u")
    if ilet not in OZDIRENC:
        raise _Hata("İletken bakır ya da alüminyum olmalı; hesap yapılamadı.")
    rho20, alfa = OZDIRENC[ilet]
    t = _n(p, "calisma_sicakligi_c", "Çalışma sıcaklığı", varsayilan=70.0, alt=20, ust=120)
    x = _n(p, "reaktans_mohm_m", "Reaktans", varsayilan=0.08, alt=0, ust=1) / 1000.0
    rho = rho20 * (1 + alfa * (t - 20.0))
    r = rho / s
    sin = math.sqrt(max(0.0, 1 - cos * cos))
    k = math.sqrt(3) if faz == 3 else 2.0
    du = k * i * l * (r * cos + x * sin)
    return du, du / u * 100.0, f"{'bakır' if ilet == 'bakir' else 'alüminyum'}, {_f(t, 0)} °C, reaktans {_f(x * 1000, 2)} mΩ/m"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "akim":
            i, ozet = _yuk_akimi(p)
            return ozet + " Ön hesaptır; kablo ve koruma seçimi için gerçek yük, kalkış akımı ve döşeme koşulları ayrıca değerlendirilmelidir."
        if islem == "gerilim_dusumu":
            i, ozet = _yuk_akimi(p)
            s = _n(p, "kesit_mm2", "Kablo kesiti", zorunlu=True, alt=0.5, ust=2000)
            l = _n(p, "uzunluk_m", "Kablo boyu", zorunlu=True, alt=0.1, ust=100000)
            du, yuzde, bilgi = _dusum(i, s, l, p)
            lim = _n(p, "izin_verilen_dusum_yuzde", "İzin verilen düşüm", varsayilan=3.0, alt=0.1, ust=20)
            durum = "izin verilen sınırın içinde" if yuzde <= lim else "izin verilen sınırı aşıyor, kesiti büyütmek gerekir"
            return (
                f"{ozet} {_f(s, 1)} mm2, {_f(l, 1)} m ({bilgi}): gerilim düşümü {_f(du)} V, yüzde {_f(yuzde)}. Sınır yüzde {_f(lim, 1)}; {durum}. "
                "Akım taşıma kapasitesi ayrıca kontrol edilmelidir. Ön boyutlandırmadır."
            )
        if islem == "kablo_kesiti":
            i, ozet = _yuk_akimi(p)
            l = _n(p, "uzunluk_m", "Kablo boyu", zorunlu=True, alt=0.1, ust=100000)
            lim = _n(p, "izin_verilen_dusum_yuzde", "İzin verilen düşüm", varsayilan=3.0, alt=0.1, ust=20)
            for s in KESITLER:
                du, yuzde, bilgi = _dusum(i, s, l, p)
                if yuzde <= lim:
                    iz = _n(p, "iz_a", "Akım taşıma kapasitesi", alt=0.1, ust=100000)
                    kontrol = " Akım taşıma kapasitesini (iz_a) kataloğa göre doğrulaman gerekir."
                    if iz is not None:
                        kontrol = f" Verdiğin {_f(iz, 0)} A akım taşıma kapasitesi yük akımını karşılıyor." if iz >= i else f" Dikkat: verdiğin {_f(iz, 0)} A kapasite yük akımının altında, kesit gerilim düşümüne göre uygun olsa da akıma göre büyütülmeli."
                    return (
                        f"{ozet} {_f(l, 1)} m ({bilgi}) için gerilim düşümü yüzde {_f(lim, 1)} sınırında en küçük standart kesit {_f(s, 1)} mm2: "
                        f"düşüm {_f(du)} V, yüzde {_f(yuzde)}.{kontrol} Ön boyutlandırmadır."
                    )
            return f"{ozet} {_f(l, 1)} m için 300 mm2 bile yüzde {_f(lim, 1)} sınırını sağlamıyor; paralel kablo ya da farklı gerilim düşünülmeli."
        if islem == "sigorta_secimi":
            i, ozet = _yuk_akimi(p)
            iz = _n(p, "iz_a", "Akım taşıma kapasitesi", alt=0.1, ust=100000)
            aday = [x for x in SIGORTALAR if x >= i]
            if not aday:
                return f"{ozet} Standart sigorta serisinin üstünde; özel koruma seçimi gerekir."
            in_ = aday[0]
            if iz is None:
                return f"{ozet} Ib ≤ In koşuluyla en yakın standart sigorta {in_} A. Kablonun In ≤ Iz koşulunu sağladığını doğrulamak için akım taşıma kapasitesini (iz_a) ver. Motor kalkış akımı ayrıca değerlendirilmelidir. Ön boyutlandırmadır."
            uygun = [x for x in aday if x <= iz]
            if not uygun:
                return f"{ozet} En yakın sigorta {in_} A, ama kablonun {_f(iz, 0)} A taşıma kapasitesini aşıyor; Ib ≤ In ≤ Iz sağlanmıyor. Kesiti büyütmek gerekir."
            return f"{ozet} Ib ≤ In ≤ Iz koşuluyla standart sigorta {uygun[0]} A (kablo kapasitesi {_f(iz, 0)} A). Motor kalkış akımı ve seçicilik ayrıca değerlendirilmelidir. Ön boyutlandırmadır."
        return "Geçerli bir işlem belirlenemedi. İşlemler: akim, kablo_kesiti, gerilim_dusumu, sigorta_secimi."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
