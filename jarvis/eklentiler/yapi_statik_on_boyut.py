"""Yapı statik ön boyutlandırma: yük birleştirme, kiriş, kolon, döşeme kalınlığı (S018)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "yapi_statik_on_boyut",
    "description": (
        "Betonarme yapı elemanlarını ön boyutlandırır. islem=yuk_birlestirme: karakteristik sabit ve hareketli yükten tasarım yükü. "
        "islem=kiris_on_boyut: açıklıktan pratik kuralla kiriş yüksekliği ve genişliği, istenirse tasarım yükünden eğilme için gereken faydalı yükseklik. "
        "islem=kolon_on_boyut: yük alanı, kat sayısı ve kat yükünden kolon eksenel yükü ve gereken kolon alanı. "
        "islem=doseme_kalinligi: kısa açıklık ve mesnet durumundan pratik kuralla döşeme kalınlığı. "
        "Örnekler: '6 metre açıklıklı sürekli kiriş boyutu', '5 katlı binada 25 m2 yük alanlı kolon', '4 metre döşeme kalınlığı', 'g 5 q 2 için tasarım yükü'. "
        "Malzeme dayanımları, yük katsayıları, açıklık/yükseklik oranları ve eksenel yük sınırı ilgili yönetmelikten (TS 500, TBDY, TS EN 1992) gelir; "
        "verilmezse yalnızca belirtilen yaygın varsayılanlar kullanılır ve sonuçta yazılır. Sonuç ön boyutlandırmadır, statik proje ve deprem hesabının yerine geçmez."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["yuk_birlestirme", "kiris_on_boyut", "kolon_on_boyut", "doseme_kalinligi"], "description": "Yapılacak hesap."},
            "sabit_yuk": {"type": "number", "description": "Karakteristik sabit yük: kN/m (kiriş) ya da kN/m2 (alan yükü)."},
            "hareketli_yuk": {"type": "number", "description": "Karakteristik hareketli yük, sabit yükle aynı birimde."},
            "kombinasyon": {"type": "string", "enum": ["ts500", "ec0"], "description": "Yük katsayıları: ts500 = 1,4 G + 1,6 Q, ec0 = 1,35 G + 1,5 Q. Varsayılan ts500."},
            "gama_g": {"type": "number", "description": "Sabit yük katsayısı (kombinasyon yerine)."},
            "gama_q": {"type": "number", "description": "Hareketli yük katsayısı."},
            "aciklik_m": {"type": "number", "description": "Kiriş ya da döşeme açıklığı metre."},
            "mesnet": {"type": "string", "enum": ["basit", "bir_uc_surekli", "iki_uc_surekli", "konsol"], "description": "Mesnet durumu. Varsayılan iki_uc_surekli."},
            "aciklik_yukseklik_orani": {"type": "number", "description": "Açıklık/yükseklik oranı (pratik kural yerine kendi değerin)."},
            "genislik_yukseklik_orani": {"type": "number", "description": "Kiriş genişlik/yükseklik oranı. Varsayılan 0,5."},
            "tasarim_yuku_kn_m": {"type": "number", "description": "Kirişe gelen tasarım yükü kN/m (faydalı yükseklik kontrolü için)."},
            "fcd_mpa": {"type": "number", "description": "Beton tasarım basınç dayanımı MPa."},
            "genislik_mm": {"type": "number", "description": "Kiriş genişliği mm (faydalı yükseklik kontrolü için; yoksa hesaplanan genişlik)."},
            "ksi_limit": {"type": "number", "description": "Sınır tarafsız eksen oranı x/d. Varsayılan 0,45."},
            "lambda_blok": {"type": "number", "description": "Dikdörtgen gerilim bloğu derinlik katsayısı. Varsayılan 0,8."},
            "eta_blok": {"type": "number", "description": "Gerilim bloğu dayanım katsayısı. Varsayılan 1,0."},
            "yuk_alani_m2": {"type": "number", "description": "Kolonun taşıdığı kat başına yük alanı m2."},
            "kat_sayisi": {"type": "integer", "description": "Kolonun üstündeki kat sayısı."},
            "kat_yuku_kn_m2": {"type": "number", "description": "Kat başına tasarım yükü kN/m2 (döşeme, kiriş, duvar, tesisat dahil; tasarım düzeyi)."},
            "normalize_eksenel_sinir": {"type": "number", "description": "Normalize eksenel yük sınırı Nd/(Ac fcd). Varsayılan 0,5 (yönetmelikteki sınırı sen kontrol et)."},
        },
        "required": ["islem"],
    },
}

# Pratik kurallar (yaklaşık): açıklık / yükseklik
KIRIS_ORAN = {"basit": 10.0, "bir_uc_surekli": 12.0, "iki_uc_surekli": 14.0, "konsol": 6.0}
DOSEME_ORAN = {"basit": 25.0, "bir_uc_surekli": 30.0, "iki_uc_surekli": 35.0, "konsol": 10.0}
# Eğilme momenti katsayısı: M = w L2 / k
AD = {"basit": "basit", "bir_uc_surekli": "bir ucu sürekli", "iki_uc_surekli": "iki ucu sürekli", "konsol": "konsol"}
MOMENT_K = {"basit": 8.0, "bir_uc_surekli": 10.0, "iki_uc_surekli": 12.0, "konsol": 2.0}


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


def _yuk_katsayilari(p: dict) -> tuple[float, float, str]:
    kb = str(p.get("kombinasyon") or "ts500").strip().lower()
    if kb not in ("ts500", "ec0"):
        raise _Hata("Kombinasyon ts500 ya da ec0 olmalı; hesap yapılamadı.")
    g0, q0 = (1.4, 1.6) if kb == "ts500" else (1.35, 1.5)
    g = _n(p, "gama_g", "Sabit yük katsayısı", varsayilan=g0, alt=1.0, ust=2.0)
    q = _n(p, "gama_q", "Hareketli yük katsayısı", varsayilan=q0, alt=1.0, ust=2.5)
    ad = f"{_f(g)} G + {_f(q)} Q" + (" (kombinasyon varsayılanı)" if p.get("gama_g") is None and p.get("gama_q") is None else " (senin katsayıların)")
    return g, q, ad


def _mesnet(p: dict) -> str:
    m = str(p.get("mesnet") or "iki_uc_surekli").strip().lower()
    if m not in KIRIS_ORAN:
        raise _Hata("Mesnet basit, bir_uc_surekli, iki_uc_surekli ya da konsol olmalı; hesap yapılamadı.")
    return m


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "yuk_birlestirme":
            g_k = _n(p, "sabit_yuk", "Sabit yük", zorunlu=True, alt=0, ust=1e6)
            q_k = _n(p, "hareketli_yuk", "Hareketli yük", varsayilan=0.0, alt=0, ust=1e6)
            g, q, ad = _yuk_katsayilari(p)
            wd = g * g_k + q * q_k
            return f"Sabit {_f(g_k)} ve hareketli {_f(q_k)} için {ad}: tasarım yükü {_f(wd)} (aynı birimde). Hizmet düzeyi yükü {_f(g_k + q_k)}. Deprem ve rüzgar kombinasyonları dahil değildir. Ön hesaptır."
        if islem == "kiris_on_boyut":
            l = _n(p, "aciklik_m", "Açıklık", zorunlu=True, alt=0.3, ust=100)
            m = _mesnet(p)
            oran = _n(p, "aciklik_yukseklik_orani", "Açıklık/yükseklik oranı", varsayilan=KIRIS_ORAN[m], alt=2, ust=40)
            kendi = p.get("aciklik_yukseklik_orani") is None
            h = l * 1000.0 / oran
            bh = _n(p, "genislik_yukseklik_orani", "Genişlik/yükseklik oranı", varsayilan=0.5, alt=0.2, ust=1.5)
            b = h * bh
            s = (f"Açıklık {_f(l, 2)} m, {AD[m]} mesnet, açıklık/yükseklik {_f(oran, 1)}" + (" (yaygın pratik kural, yaklaşık)" if kendi else " (senin değerin)")
                 + f": kiriş yüksekliği yaklaşık {_f(h, 0)} mm, genişliği yaklaşık {_f(b, 0)} mm (genişlik/yükseklik {_f(bh)}).")
            w = _n(p, "tasarim_yuku_kn_m", "Tasarım yükü", alt=0.01, ust=1e6)
            if w is not None:
                fcd = _n(p, "fcd_mpa", "fcd", zorunlu=True, alt=1, ust=100)
                bm = _n(p, "genislik_mm", "Kiriş genişliği", varsayilan=b, alt=50, ust=5000)
                lam = _n(p, "lambda_blok", "Gerilim bloğu lambda", varsayilan=0.8, alt=0.5, ust=1.0)
                eta = _n(p, "eta_blok", "Gerilim bloğu eta", varsayilan=1.0, alt=0.5, ust=1.2)
                xi = _n(p, "ksi_limit", "Sınır x/d", varsayilan=0.45, alt=0.1, ust=0.8)
                mu = lam * xi * (1 - lam * xi / 2.0)
                mmom = w * l * l / MOMENT_K[m]  # kNm
                d = math.sqrt(mmom * 1e6 / (eta * fcd * bm * mu))
                s += (f" Eğilme kontrolü: yaklaşık moment w L kare / {_f(MOMENT_K[m], 0)} = {_f(mmom, 1)} kNm; fcd {_f(fcd, 1)} MPa, genişlik {_f(bm, 0)} mm, x/d sınırı {_f(xi)} "
                      f"(tek donatılı sınır katsayısı {_f(mu, 3)}) için en az faydalı yükseklik {_f(d, 0)} mm, yani toplam yükseklik yaklaşık {_f(d + 50, 0)} mm (paspayı ve donatı payı 50 mm varsayıldı). "
                      + ("Pratik kuralla bulunan yükseklik bunu karşılıyor." if h >= d + 50 else "Pratik kuralın verdiği yükseklik yetmiyor; kiriş yüksekliğini büyüt."))
            return s + " Moment katsayısı sürekli kirişte yaklaşıktır; sehim, kesme ve deprem kontrolü ayrıca gerekir. Ön boyutlandırmadır."
        if islem == "kolon_on_boyut":
            a = _n(p, "yuk_alani_m2", "Yük alanı", zorunlu=True, alt=0.1, ust=10000)
            n = _n(p, "kat_sayisi", "Kat sayısı", zorunlu=True, alt=1, ust=200)
            w = _n(p, "kat_yuku_kn_m2", "Kat yükü", zorunlu=True, alt=0.1, ust=1000)
            fcd = _n(p, "fcd_mpa", "fcd", zorunlu=True, alt=1, ust=100)
            nu = _n(p, "normalize_eksenel_sinir", "Normalize eksenel yük sınırı", varsayilan=0.5, alt=0.05, ust=1.0)
            nd = a * n * w
            ac = nd * 1000.0 / (nu * fcd)  # mm2
            k = math.sqrt(ac)
            return (
                f"Yük alanı {_f(a, 1)} m2, {_f(n, 0)} kat, kat yükü {_f(w, 1)} kN/m2: tasarım eksenel yükü yaklaşık {_f(nd, 0)} kN. fcd {_f(fcd, 1)} MPa, Nd/(Ac fcd) sınırı {_f(nu)}"
                + (" (varsayılan, yönetmelik sınırını kontrol et)" if p.get("normalize_eksenel_sinir") is None else "")
                + f": gereken kolon alanı {_f(ac / 100, 0)} cm2, yani kare kesit için en az {_f(k / 10, 0)} cm kenar. Eğilme, narinlik, deprem ve süneklik kontrolü ayrıca gerekir. Ön boyutlandırmadır."
            )
        if islem == "doseme_kalinligi":
            l = _n(p, "aciklik_m", "Kısa açıklık", zorunlu=True, alt=0.3, ust=30)
            m = _mesnet(p)
            oran = _n(p, "aciklik_yukseklik_orani", "Açıklık/yükseklik oranı", varsayilan=DOSEME_ORAN[m], alt=5, ust=60)
            kendi = p.get("aciklik_yukseklik_orani") is None
            h = l * 1000.0 / oran
            return (
                f"Kısa açıklık {_f(l, 2)} m, {AD[m]} mesnet, açıklık/kalınlık {_f(oran, 0)}" + (" (yaygın pratik kural, yaklaşık)" if kendi else " (senin değerin)")
                + f": döşeme kalınlığı yaklaşık {_f(h, 0)} mm. Yönetmeliğin en küçük kalınlık şartı, sehim, titreşim ve yangın şartı ayrıca kontrol edilmelidir; bir üst 10 mm katına yuvarla. Ön boyutlandırmadır."
            )
        return "Geçerli bir işlem belirlenemedi. İşlemler: yuk_birlestirme, kiris_on_boyut, kolon_on_boyut, doseme_kalinligi."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
