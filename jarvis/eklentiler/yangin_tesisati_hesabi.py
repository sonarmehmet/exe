"""Yangın tesisatı ön hesapları: sprinkler debisi, baş basıncı, boru kaybı, yangın dolabı, hidrant, depo hacmi, pompa gücü (S012)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "yangin_tesisati_hesabi",
    "description": (
        "Yangın tesisatı ön hesapları. islem=sprinkler_debisi: tasarım yoğunluğu ve alandan debi, baş sayısı, baş başına debi ve basınç. "
        "islem=bas_basinci: K faktörüyle debi ve basınç dönüşümü. islem=boru_kaybi: Hazen-Williams ile boru basınç kaybı. "
        "islem=yangin_dolabi: eş zamanlı dolap debisi. islem=hidrant: hidrant debisi. islem=depo_hacmi: debi ve süreden su deposu hacmi. islem=pompa_gucu: debi ve basınçtan pompa gücü. "
        "Örnekler: '5 mm/dk yoğunlukla 140 m2 için sprinkler debisi', 'K 80 baş 0,5 bar kaç litre verir', 'DN80 boruda 40 metre kayıp', 'yangın deposu kaç m3 olsun'. "
        "Tasarım yoğunluğu, tehlike sınıfı değerleri, süre ve birim debiler TS EN 12845, NFPA 13 ve ilgili yönetmelikten gelir, sen ver; uydurmam. "
        "Sonuç ön boyutlandırmadır, resmî hidrolik hesabın yerine geçmez."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["sprinkler_debisi", "bas_basinci", "boru_kaybi", "yangin_dolabi", "hidrant", "depo_hacmi", "pompa_gucu"], "description": "Yapılacak hesap."},
            "yogunluk_mm_dk": {"type": "number", "description": "Tasarım yoğunluğu mm/dk (standarttan)."},
            "alan_m2": {"type": "number", "description": "Tasarım (hesap) alanı m2 (standarttan)."},
            "bas_basina_alan_m2": {"type": "number", "description": "Baş başına en büyük koruma alanı m2 (standarttan, isteğe bağlı)."},
            "k_faktoru": {"type": "number", "description": "Sprinkler K faktörü L/dk/karekök(bar) (katalogdan)."},
            "debi_lpm": {"type": "number", "description": "Debi L/dk."},
            "basinc_bar": {"type": "number", "description": "Basınç bar."},
            "dn": {"type": "number", "description": "Sch40 çelik boru anma çapı DN (25, 32, 40, 50, 65, 80, 100, 125, 150, 200)."},
            "ic_cap_mm": {"type": "number", "description": "Boru iç çapı mm (dn yerine)."},
            "uzunluk_m": {"type": "number", "description": "Boru boyu m."},
            "c_faktoru": {"type": "number", "description": "Hazen-Williams C katsayısı. Varsayılan 120."},
            "adet": {"type": "number", "description": "Eş zamanlı çalışan dolap ya da hidrant sayısı."},
            "birim_debi_lpm": {"type": "number", "description": "Her dolap ya da hidrantın debisi L/dk (standarttan)."},
            "sure_dk": {"type": "number", "description": "Su besleme süresi dakika (standarttan)."},
            "ek_debi_lpm": {"type": "number", "description": "Depo için ek debi L/dk (örn. dolap debisi)."},
            "verim": {"type": "number", "description": "Pompa verimi 0,1-0,95. Varsayılan 0,6."},
        },
        "required": ["islem"],
    },
}

# Sch40 çelik boru iç çapları (mm), ASME B36.10: DN -> iç çap
SCH40_IC = {25: 26.64, 32: 35.04, 40: 40.90, 50: 52.50, 65: 62.71, 80: 77.92, 100: 102.26, 125: 128.19, 150: 154.05, 200: 202.72}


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


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "sprinkler_debisi":
            yog = _n(p, "yogunluk_mm_dk", "Tasarım yoğunluğu", zorunlu=True, alt=0.1, ust=100)
            alan = _n(p, "alan_m2", "Tasarım alanı", zorunlu=True, alt=1, ust=100000)
            q = yog * alan
            s = f"Yoğunluk {_f(yog, 1)} mm/dk, alan {_f(alan, 0)} m2: toplam debi {_f(q, 0)} L/dk = {_f(q * 0.06, 1)} m3/h."
            ba = _n(p, "bas_basina_alan_m2", "Baş başına alan", alt=0.5, ust=100)
            if ba:
                nb = math.ceil(alan / ba - 1e-9)
                qb = q / nb
                s += f" Baş başına en çok {_f(ba, 1)} m2 ile en az {nb} baş; baş başına ortalama {_f(qb, 1)} L/dk."
                k = _n(p, "k_faktoru", "K faktörü", alt=1, ust=1000)
                if k:
                    pb = (qb / k) ** 2
                    s += f" K {_f(k, 0)} için baş basıncı yaklaşık {_f(pb, 2)} bar (en az bu basınç gerekir; hidrolik olarak en uzak başta aranır)."
            return s + " Değerler verdiğin standart verileridir. Ön boyutlandırmadır."
        if islem == "bas_basinci":
            k = _n(p, "k_faktoru", "K faktörü", zorunlu=True, alt=1, ust=1000)
            q = _n(p, "debi_lpm", "Debi", alt=0.1, ust=100000)
            b = _n(p, "basinc_bar", "Basınç", alt=0.01, ust=100)
            if b is not None:
                return f"K {_f(k, 0)}, basınç {_f(b, 2)} bar: baş debisi {_f(k * math.sqrt(b), 1)} L/dk (Q = K x karekök P). Ön hesaptır."
            if q is not None:
                return f"K {_f(k, 0)}, debi {_f(q, 1)} L/dk: gereken baş basıncı {_f((q / k) ** 2, 2)} bar (P = (Q/K) karesi). Ön hesaptır."
            raise _Hata("Debi ya da basınç gerekli; hesap yapılamadı.")
        if islem == "boru_kaybi":
            q = _n(p, "debi_lpm", "Debi", zorunlu=True, alt=0.1, ust=1000000)
            l = _n(p, "uzunluk_m", "Boru boyu", zorunlu=True, alt=0.01, ust=100000)
            c = _n(p, "c_faktoru", "C katsayısı", varsayilan=120.0, alt=40, ust=160)
            d = _n(p, "ic_cap_mm", "İç çap", alt=5, ust=2000)
            etiket = f"iç çap {_f(d or 0, 1)} mm"
            if d is None:
                dn = _n(p, "dn", "Boru çapı (DN)", zorunlu=True, alt=1, ust=1000)
                if int(dn) not in SCH40_IC:
                    raise _Hata(f"DN{_f(dn, 0)} tabloda yok (DN{', '.join(str(x) for x in SCH40_IC)}); iç çapı ic_cap_mm ile ver. Hesap yapılamadı.")
                d = SCH40_IC[int(dn)]
                etiket = f"DN{_f(dn, 0)} Sch40 (iç Ø{_f(d, 2)} mm)"
            pm = 6.05e5 * q ** 1.85 / (c ** 1.85 * d ** 4.87)
            v = q / 60000.0 / (math.pi * (d / 1000.0) ** 2 / 4.0)
            return (
                f"{etiket}, {_f(q, 0)} L/dk, C {_f(c, 0)}: hız {_f(v, 2)} m/s, birim kayıp {_f(pm, 4)} bar/m, {_f(l, 1)} m boruda {_f(pm * l, 3)} bar. "
                "Hazen-Williams, yalnızca sürtünme: armatür, kot farkı ve baş basıncı ayrıca eklenir. Hız sınırı için şartnameye bak. Ön hesaptır."
            )
        if islem in ("yangin_dolabi", "hidrant"):
            ad = "yangın dolabı" if islem == "yangin_dolabi" else "hidrant"
            n = _n(p, "adet", "Eş zamanlı adet", zorunlu=True, alt=1, ust=1000)
            bd = _n(p, "birim_debi_lpm", "Birim debi", zorunlu=True, alt=1, ust=100000)
            t = n * bd
            s = f"{_f(n, 0)} {ad} x {_f(bd, 0)} L/dk = {_f(t, 0)} L/dk = {_f(t * 0.06, 1)} m3/h."
            sure = _n(p, "sure_dk", "Süre", alt=1, ust=100000)
            if sure:
                s += f" {_f(sure, 0)} dakika için su ihtiyacı {_f(t * sure / 1000, 1)} m3."
            return s + " Adet, debi ve süre verdiğin standart değerleridir. Ön hesaptır."
        if islem == "depo_hacmi":
            q = _n(p, "debi_lpm", "Debi", zorunlu=True, alt=0.1, ust=10000000)
            sure = _n(p, "sure_dk", "Süre", zorunlu=True, alt=1, ust=100000)
            ek = _n(p, "ek_debi_lpm", "Ek debi", varsayilan=0.0, alt=0, ust=10000000)
            v = (q + ek) * sure / 1000.0
            return f"Debi {_f(q, 0)} L/dk" + (f" ve ek {_f(ek, 0)} L/dk" if ek else "") + f", süre {_f(sure, 0)} dakika: su hacmi {_f(v, 1)} m3. Besleme kaynağı ve ikinci kaynak şartı standarttan kontrol edilmelidir. Ön hesaptır."
        if islem == "pompa_gucu":
            q = _n(p, "debi_lpm", "Debi", zorunlu=True, alt=0.1, ust=10000000)
            b = _n(p, "basinc_bar", "Basınç", zorunlu=True, alt=0.1, ust=100)
            eta = _n(p, "verim", "Verim", varsayilan=0.6, alt=0.1, ust=0.95)
            hid = q / 60000.0 * b * 1e5
            mil = hid / eta
            return (
                f"Debi {_f(q, 0)} L/dk, basınç {_f(b, 2)} bar, verim {_f(eta, 2)}: hidrolik güç {_f(hid / 1000, 2)} kW, mil gücü {_f(mil / 1000, 2)} kW. "
                "Motor için bir üst standart güce yuvarla ve pompa eğrisini kontrol et. Ön boyutlandırmadır."
            )
        return "Geçerli bir işlem belirlenemedi. İşlemler: sprinkler_debisi, bas_basinci, boru_kaybi, yangin_dolabi, hidrant, depo_hacmi, pompa_gucu."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
