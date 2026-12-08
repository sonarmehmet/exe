"""Eşanjör ön hesapları: ısıl kapasite, LMTD, gerekli alan ve plaka sayısı, etkinlik-NTU ile çıkış sıcaklıkları (S026)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "esanjor_hesabi",
    "description": (
        "Eşanjör (ısı değiştirici) ön hesapları. islem=kapasite: akışkan debisi, özgül ısı ve sıcaklık farkından ısıl güç kW. "
        "islem=lmtd: dört sıcaklıktan logaritmik ortalama sıcaklık farkı (karşı akış ya da paralel akış). "
        "islem=alan: güç, toplam ısı geçiş katsayısı U ve LMTD'den gerekli yüzey alanı; plaka alanı verilirse plaka sayısı. "
        "islem=ntu: eşanjör alanı, U ve debilerden etkinlik, ısıl güç ve çıkış sıcaklıkları (etkinlik-NTU yöntemi). "
        "Örnekler: '90/70 sıcak su, 60/80 ısıtılan su LMTD', '500 kW plakalı eşanjör alanı U 3000', 'eşanjör çıkış sıcaklıkları kaç olur'. "
        "Isı geçiş katsayısı U, kirlenme payı, düzeltme katsayısı F ve plaka alanı üretici verisinden sen verirsin, uydurmam. "
        "Su için özgül ısı varsayılan 4,186 kJ/kgK alınır, farklı akışkanda sen ver. Sonuç ön boyutlandırmadır, kesin seçim üretici yazılımıyla yapılır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["kapasite", "lmtd", "alan", "ntu"], "description": "Yapılacak hesap."},
            "akis": {"type": "string", "enum": ["karsi", "paralel"], "description": "Akış düzeni. Plakalı eşanjörde genelde karşı akış; varsayılan karsi."},
            "sicak_giris_c": {"type": "number", "description": "Sıcak taraf giriş sıcaklığı °C."},
            "sicak_cikis_c": {"type": "number", "description": "Sıcak taraf çıkış sıcaklığı °C."},
            "soguk_giris_c": {"type": "number", "description": "Soğuk taraf giriş sıcaklığı °C."},
            "soguk_cikis_c": {"type": "number", "description": "Soğuk taraf çıkış sıcaklığı °C."},
            "debi_sicak_kg_s": {"type": "number", "description": "Sıcak taraf kütlesel debi kg/s."},
            "debi_soguk_kg_s": {"type": "number", "description": "Soğuk taraf kütlesel debi kg/s."},
            "debi_sicak_m3h": {"type": "number", "description": "Sıcak taraf hacimsel debi m3/h (su için 1000 kg/m3 alınır, yogunluk_kg_m3 ile değişir)."},
            "debi_soguk_m3h": {"type": "number", "description": "Soğuk taraf hacimsel debi m3/h."},
            "yogunluk_kg_m3": {"type": "number", "description": "Akışkan yoğunluğu kg/m3 (iki taraf için). Varsayılan 1000."},
            "cp_sicak": {"type": "number", "description": "Sıcak taraf özgül ısı kJ/kgK. Varsayılan 4,186."},
            "cp_soguk": {"type": "number", "description": "Soğuk taraf özgül ısı kJ/kgK. Varsayılan 4,186."},
            "guc_kw": {"type": "number", "description": "Isıl güç kW (alan hesabı için; verilmezse sıcaklık ve debiden hesaplanır)."},
            "u_w_m2k": {"type": "number", "description": "Toplam ısı geçiş katsayısı U W/m2K (üreticiden, kirlenme dahil)."},
            "duzeltme_f": {"type": "number", "description": "LMTD düzeltme katsayısı F 0,5-1. Karşı akış plakalıda 1; varsayılan 1."},
            "alan_m2": {"type": "number", "description": "Eşanjör ısı transfer alanı m2 (ntu için)."},
            "plaka_alani_m2": {"type": "number", "description": "Tek plakanın etkin ısı transfer alanı m2 (plaka sayısı için)."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _n(p, ad, etiket, *, zorunlu=False, varsayilan=None, alt=None, ust=None):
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


def _f(x, nd=2):
    return f"{x:.{nd}f}".replace(".", ",")


def _params(parameters):
    p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
    if not isinstance(p, dict):
        raise _Hata("Parametreler anlaşılamadı.")
    return p


def _debiler(p):
    rho = _n(p, "yogunluk_kg_m3", "Yoğunluk", varsayilan=1000.0, alt=300, ust=2500)
    out = []
    for yon in ("sicak", "soguk"):
        m = _n(p, f"debi_{yon}_kg_s", f"{yon} debi", alt=1e-6, ust=1e6)
        if m is None:
            v = _n(p, f"debi_{yon}_m3h", f"{yon} hacimsel debi", alt=1e-6, ust=1e6)
            m = None if v is None else v * rho / 3600.0
        cp = _n(p, f"cp_{yon}", f"{yon} özgül ısı", varsayilan=4.186, alt=0.5, ust=10)
        out.append((m, cp))
    return out


def _lmtd(p):
    th1 = _n(p, "sicak_giris_c", "Sıcak giriş", zorunlu=True, alt=-50, ust=400)
    th2 = _n(p, "sicak_cikis_c", "Sıcak çıkış", zorunlu=True, alt=-50, ust=400)
    tc1 = _n(p, "soguk_giris_c", "Soğuk giriş", zorunlu=True, alt=-50, ust=400)
    tc2 = _n(p, "soguk_cikis_c", "Soğuk çıkış", zorunlu=True, alt=-50, ust=400)
    if th1 <= th2 or tc2 <= tc1:
        raise _Hata("Sıcak taraf soğumalı, soğuk taraf ısınmalı; sıcaklıkları kontrol et, hesap yapılamadı.")
    akis = str(p.get("akis") or "karsi").strip().lower()
    if akis not in ("karsi", "paralel"):
        raise _Hata("Akış karsi ya da paralel olmalı; hesap yapılamadı.")
    if akis == "karsi":
        d1, d2 = th1 - tc2, th2 - tc1
    else:
        d1, d2 = th1 - tc1, th2 - tc2
    if d1 <= 0 or d2 <= 0:
        raise _Hata("Uçlardaki sıcaklık farkı sıfır ya da eksi çıkıyor (sıcaklık çaprazlaması); bu akış düzeninde ısı transferi mümkün değil, hesap yapılamadı.")
    l = d1 if abs(d1 - d2) < 1e-9 else (d1 - d2) / math.log(d1 / d2)
    return l, d1, d2, akis, (th1, th2, tc1, tc2)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = _params(parameters)
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "kapasite":
            (mh, cph), (mc, cpc) = _debiler(p)
            s = ""
            qs = []
            for ad, m, cp, a, b in (("Sıcak taraf", mh, cph, p.get("sicak_giris_c"), p.get("sicak_cikis_c")), ("Soğuk taraf", mc, cpc, p.get("soguk_giris_c"), p.get("soguk_cikis_c"))):
                if m is not None and a is not None and b is not None:
                    dt = abs(_n({"x": a}, "x", "Sıcaklık", zorunlu=True) - _n({"x": b}, "x", "Sıcaklık", zorunlu=True))
                    q = m * cp * dt
                    qs.append(q)
                    s += f"{ad}: {_f(m, 3)} kg/s, cp {_f(cp, 3)}, fark {_f(dt, 1)} K, güç {_f(q, 1)} kW. "
            if not qs:
                raise _Hata("Bir taraf için debi ve iki sıcaklık gerekli; hesap yapılamadı.")
            if len(qs) == 2 and abs(qs[0] - qs[1]) > 0.05 * max(qs):
                s += "İki tarafın gücü yüzde 5'ten fazla farklı: ısı dengesi tutmuyor, debi ya da sıcaklıkları kontrol et. "
            return s + "Ön hesaptır."

        if islem == "lmtd":
            l, d1, d2, akis, _t = _lmtd(p)
            return (f"{'Karşı' if akis == 'karsi' else 'Paralel'} akış: uç sıcaklık farkları {_f(d1, 1)} ve {_f(d2, 1)} K, LMTD {_f(l, 2)} K. "
                    "Çok geçişli ve çapraz akışlı tiplerde düzeltme katsayısı F ayrıca uygulanır. Ön hesaptır.")

        if islem == "alan":
            l, d1, d2, akis, (th1, th2, tc1, tc2) = _lmtd(p)
            u = _n(p, "u_w_m2k", "Isı geçiş katsayısı U", zorunlu=True, alt=10, ust=50000)
            f = _n(p, "duzeltme_f", "Düzeltme katsayısı F", varsayilan=1.0, alt=0.5, ust=1.0)
            q = _n(p, "guc_kw", "Güç", alt=0.01, ust=1e7)
            kaynak = "verilen güç"
            if q is None:
                (mh, cph), _ = _debiler(p)
                if mh is None:
                    raise _Hata("Güç (guc_kw) ya da sıcak taraf debisi gerekli; hesap yapılamadı.")
                q = mh * cph * (th1 - th2)
                kaynak = "sıcak taraf debisinden hesaplanan güç"
            a = q * 1000.0 / (u * f * l)
            s = f"Güç {_f(q, 1)} kW ({kaynak}), LMTD {_f(l, 2)} K, U {_f(u, 0)} W/m2K, F {_f(f, 2)}: gerekli ısı transfer alanı {_f(a, 2)} m2."
            pa = _n(p, "plaka_alani_m2", "Plaka alanı", alt=0.005, ust=10)
            if pa:
                n = math.ceil(a / pa)
                s += f" Plaka alanı {_f(pa, 3)} m2 ile en az {n} etkin plaka (toplam plaka sayısı iki uç plaka ve geçiş düzenine göre üreticiden netleşir)."
            return s + " U değeri senin verdiğin değerdir; kirlenme payı için alanı artırmak gerekebilir (genelde yüzde 10-20 üreticiye sor). Ön hesaptır."

        if islem == "ntu":
            (mh, cph), (mc, cpc) = _debiler(p)
            if mh is None or mc is None:
                raise _Hata("Sıcak ve soğuk taraf debileri gerekli; hesap yapılamadı.")
            u = _n(p, "u_w_m2k", "Isı geçiş katsayısı U", zorunlu=True, alt=10, ust=50000)
            a = _n(p, "alan_m2", "Alan", zorunlu=True, alt=0.001, ust=1e5)
            th1 = _n(p, "sicak_giris_c", "Sıcak giriş", zorunlu=True, alt=-50, ust=400)
            tc1 = _n(p, "soguk_giris_c", "Soğuk giriş", zorunlu=True, alt=-50, ust=400)
            if th1 <= tc1:
                raise _Hata("Sıcak giriş soğuk girişten yüksek olmalı; hesap yapılamadı.")
            akis = str(p.get("akis") or "karsi").strip().lower()
            if akis not in ("karsi", "paralel"):
                raise _Hata("Akış karsi ya da paralel olmalı; hesap yapılamadı.")
            ch, cc = mh * cph, mc * cpc
            cmin, cmax = min(ch, cc), max(ch, cc)
            cr = cmin / cmax
            ntu = u * a / (cmin * 1000.0)
            if akis == "paralel":
                eps = (1 - math.exp(-ntu * (1 + cr))) / (1 + cr)
            elif abs(1 - cr) < 1e-9:
                eps = ntu / (1 + ntu)
            else:
                e = math.exp(-ntu * (1 - cr))
                eps = (1 - e) / (1 - cr * e)
            q = eps * cmin * (th1 - tc1)
            th2, tc2 = th1 - q / ch, tc1 + q / cc
            return (f"C min {_f(cmin, 2)} kW/K, Cr {_f(cr, 3)}, NTU {_f(ntu, 3)} ({'karşı' if akis == 'karsi' else 'paralel'} akış): etkinlik {_f(eps, 3)}, ısıl güç {_f(q, 1)} kW. "
                    f"Sıcak çıkış {_f(th2, 1)}, soğuk çıkış {_f(tc2, 1)} derece. Ön hesaptır.")

        return "Geçerli bir işlem belirlenemedi. İşlemler: kapasite, lmtd, alan, ntu."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
