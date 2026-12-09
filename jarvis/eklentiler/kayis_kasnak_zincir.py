"""Kayış-kasnak ve zincir ön hesapları: devir oranı, kayış boyu, sarım açısı, eksen mesafesi, iletilen güç, zincir boyu, hız ve emniyet (S034)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "kayis_kasnak_zincir",
    "description": (
        "Kayış-kasnak ve zincir ön hesapları. islem=devir_orani: kasnak çapı ve devirden çıkış devri, oran ve kayma payı. "
        "islem=kayis_uzunlugu: açık ya da çapraz kayış için kayış boyu ve küçük kasnaktaki sarım açısı. "
        "islem=merkez_mesafesi: verilen kayış boyundan eksen mesafesi. "
        "islem=kayis_gucu: izin verilen kayış çekmesi, sürtünme katsayısı ve sarım açısından iletilebilen güç, tork ve gevşek kol kuvveti (merkezkaç etkisi dahil). "
        "islem=zincir_uzunlugu: diş sayıları, adım ve eksen mesafesinden zincir boyu (mafsal sayısı, çift sayıya yuvarlanır) ve gerçek eksen mesafesi. "
        "islem=zincir_hiz_kuvvet: zincir hızı, taksim çapı, çekme kuvveti ve kopma yüküne göre emniyet katsayısı. "
        "Örnekler: '100 mm kasnak 1450 devir, 250 mm kasnak kaç devir', '500 mm eksende kayış boyu', 'kayış kaç kW iletir', '19 ve 57 dişli zincir kaç mafsal', '3 kW zincir kuvveti'. "
        "Sürtünme katsayısı, izin verilen kayış çekmesi, kayışın metre kütlesi, zincir adımı ve kopma yükü katalogdan gelir, sen ver; uydurmam. "
        "Sonuç ön boyutlandırmadır, kayış ve zincir seçimi üretici kataloğundaki güç tablolarıyla doğrulanmalıdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["devir_orani", "kayis_uzunlugu", "merkez_mesafesi", "kayis_gucu", "zincir_uzunlugu", "zincir_hiz_kuvvet"], "description": "Yapılacak hesap."},
            "d1_mm": {"type": "number", "description": "Sürücü (küçük) kasnak çapı, mm."},
            "d2_mm": {"type": "number", "description": "Sürülen kasnak çapı, mm."},
            "n1_devir": {"type": "number", "description": "Sürücü devri, dev/dk."},
            "n2_devir": {"type": "number", "description": "Sürülen devri, dev/dk (d2 yerine verilebilir)."},
            "kayma_yuzde": {"type": "number", "description": "Kayış kayma payı yüzde. Varsayılan 0."},
            "eksen_mm": {"type": "number", "description": "Eksen mesafesi C, mm."},
            "kayis_boyu_mm": {"type": "number", "description": "Kayış boyu, mm (eksen mesafesi hesabı için)."},
            "kayis_tipi": {"type": "string", "enum": ["acik", "capraz"], "description": "Kayış düzeni. Varsayılan acik."},
            "izin_cekme_n": {"type": "number", "description": "Kayışın izin verilen en büyük çekme kuvveti F1, N (katalogdan)."},
            "surtunme": {"type": "number", "description": "Kayış kasnak sürtünme katsayısı (V kayışta etkin değer, katalogdan)."},
            "sarim_acisi_derece": {"type": "number", "description": "Küçük kasnaktaki sarım açısı, derece (verilmezse çaplardan ve eksenden hesaplanır)."},
            "hiz_ms": {"type": "number", "description": "Kayış hızı m/s (verilmezse d1 ve n1'den)."},
            "metre_kutlesi_kg_m": {"type": "number", "description": "Kayışın metre başına kütlesi kg/m (merkezkaç etkisi için; verilmezse sıfır)."},
            "z1": {"type": "number", "description": "Küçük zincir dişlisinin diş sayısı."},
            "z2": {"type": "number", "description": "Büyük zincir dişlisinin diş sayısı."},
            "adim_mm": {"type": "number", "description": "Zincir adımı p, mm (katalogdan)."},
            "mafsal": {"type": "number", "description": "Zincirin mafsal sayısı (gerçek eksen mesafesi için; verilmezse hesaplanan çift sayı alınır)."},
            "guc_kw": {"type": "number", "description": "İletilecek güç, kW."},
            "kopma_yuku_n": {"type": "number", "description": "Zincirin kopma yükü, N (katalogdan)."},
        },
        "required": ["islem"],
    },
}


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


def _caplar(p: dict) -> tuple[float, float]:
    d1 = _n(p, "d1_mm", "Sürücü kasnak çapı", zorunlu=True, alt=5, ust=10000)
    d2 = _n(p, "d2_mm", "Sürülen kasnak çapı", zorunlu=True, alt=5, ust=10000)
    return d1, d2


def _tip(p: dict) -> str:
    t = str(p.get("kayis_tipi") or "acik").strip().lower()
    if t not in ("acik", "capraz"):
        raise _Hata("Kayış tipi acik ya da capraz olmalı; hesap yapılamadı.")
    return t


def _kayis_boyu(d1: float, d2: float, c: float, tip: str) -> float:
    fark = (d2 - d1) if tip == "acik" else (d2 + d1)
    return 2.0 * c + math.pi * (d1 + d2) / 2.0 + fark ** 2 / (4.0 * c)


def _sarim_acisi(d1: float, d2: float, c: float, tip: str) -> float:
    """Küçük kasnaktaki sarım açısı, radyan."""
    kucuk, buyuk = min(d1, d2), max(d1, d2)
    if tip == "acik":
        x = (buyuk - kucuk) / (2.0 * c)
        if x >= 1.0:
            raise _Hata("Eksen mesafesi bu çaplar için çok küçük; hesap yapılamadı.")
        return math.pi - 2.0 * math.asin(x)
    x = (buyuk + kucuk) / (2.0 * c)
    if x >= 1.0:
        raise _Hata("Eksen mesafesi bu çaplar için çok küçük; hesap yapılamadı.")
    return math.pi + 2.0 * math.asin(x)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "devir_orani":
            d1 = _n(p, "d1_mm", "Sürücü kasnak çapı", zorunlu=True, alt=5, ust=10000)
            n1 = _n(p, "n1_devir", "Sürücü devri", zorunlu=True, alt=0.1, ust=1e6)
            kayma = _n(p, "kayma_yuzde", "Kayma payı", varsayilan=0.0, alt=0, ust=20)
            d2 = _n(p, "d2_mm", "Sürülen kasnak çapı", alt=5, ust=10000)
            n2 = _n(p, "n2_devir", "Sürülen devri", alt=0.1, ust=1e6)
            if d2 is None and n2 is None:
                raise _Hata("Sürülen kasnak çapı ya da istenen sürülen devri gerekli; hesap yapılamadı.")
            k = 1.0 - kayma / 100.0
            if d2 is not None:
                n2 = n1 * d1 / d2 * k
                s = f"Sürücü {_f(d1, 1)} mm {_f(n1, 0)} dev/dk, sürülen {_f(d2, 1)} mm: sürülen devri {_f(n2, 1)} dev/dk"
            else:
                d2 = n1 * d1 * k / n2
                s = f"Sürücü {_f(d1, 1)} mm {_f(n1, 0)} dev/dk, istenen sürülen devri {_f(n2, 1)} dev/dk: sürülen kasnak çapı {_f(d2, 1)} mm"
            oran = d2 / d1
            v = math.pi * d1 / 1000.0 * n1 / 60.0
            return s + f" (kayma yüzde {_f(kayma, 1)}). Çap oranı {_f(oran, 3)}, kayış hızı {_f(v, 2)} m/s. Hız katalogdaki en büyük kayış hızını aşmamalı. Ön hesaptır."

        if islem == "kayis_uzunlugu":
            d1, d2 = _caplar(p)
            c = _n(p, "eksen_mm", "Eksen mesafesi", zorunlu=True, alt=10, ust=100000)
            tip = _tip(p)
            if tip == "acik" and c < (max(d1, d2) - min(d1, d2)) / 2.0 + 1:
                raise _Hata("Eksen mesafesi bu çaplar için çok küçük; hesap yapılamadı.")
            l = _kayis_boyu(d1, d2, c, tip)
            th = _sarim_acisi(d1, d2, c, tip)
            s = (f"{'Açık' if tip == 'acik' else 'Çapraz'} kayış, kasnaklar {_f(d1, 1)} ve {_f(d2, 1)} mm, eksen {_f(c, 1)} mm: kayış boyu {_f(l, 1)} mm, "
                 f"küçük kasnakta sarım açısı {_f(math.degrees(th), 1)} derece.")
            if th < math.radians(120.0):
                s += " Sarım açısı 120 derecenin altında; kayma riski artar, eksen mesafesini büyüt ya da gergi kasnağı kullan."
            return s + " Kayışı katalogdaki en yakın standart boya yuvarlayıp gerçek eksen mesafesini merkez_mesafesi ile kontrol et. Ön hesaptır."

        if islem == "merkez_mesafesi":
            d1, d2 = _caplar(p)
            l = _n(p, "kayis_boyu_mm", "Kayış boyu", zorunlu=True, alt=50, ust=1e6)
            tip = _tip(p)
            fark = (d2 - d1) if tip == "acik" else (d2 + d1)
            a = l - math.pi * (d1 + d2) / 2.0
            disk = a * a - 2.0 * fark * fark
            if a <= 0 or disk < 0:
                raise _Hata("Bu kayış boyu verilen kasnak çapları için çok kısa; hesap yapılamadı.")
            c = (a + math.sqrt(disk)) / 4.0
            th = _sarim_acisi(d1, d2, c, tip)
            return (f"Kayış boyu {_f(l, 1)} mm, kasnaklar {_f(d1, 1)} ve {_f(d2, 1)} mm ({'açık' if tip == 'acik' else 'çapraz'}): eksen mesafesi {_f(c, 1)} mm, "
                    f"küçük kasnakta sarım açısı {_f(math.degrees(th), 1)} derece. Ön hesaptır.")

        if islem == "kayis_gucu":
            f1 = _n(p, "izin_cekme_n", "İzin verilen kayış çekmesi", zorunlu=True, alt=1, ust=1e7)
            mu = _n(p, "surtunme", "Sürtünme katsayısı", zorunlu=True, alt=0.05, ust=1.5)
            th_d = _n(p, "sarim_acisi_derece", "Sarım açısı", alt=30, ust=360)
            if th_d is None:
                d1, d2 = _caplar(p)
                c = _n(p, "eksen_mm", "Eksen mesafesi (ya da sarım açısı)", zorunlu=True, alt=10, ust=100000)
                th = _sarim_acisi(d1, d2, c, _tip(p))
            else:
                th = math.radians(th_d)
            v = _n(p, "hiz_ms", "Kayış hızı", alt=0.1, ust=100)
            if v is None:
                d1 = _n(p, "d1_mm", "Sürücü kasnak çapı (ya da kayış hızı)", zorunlu=True, alt=5, ust=10000)
                n1 = _n(p, "n1_devir", "Sürücü devri (ya da kayış hızı)", zorunlu=True, alt=0.1, ust=1e6)
                v = math.pi * d1 / 1000.0 * n1 / 60.0
            m = _n(p, "metre_kutlesi_kg_m", "Metre kütlesi", varsayilan=0.0, alt=0, ust=100)
            fc = m * v * v
            if fc >= f1:
                raise _Hata("Merkezkaç çekmesi izin verilen çekmeyi aşıyor; hız çok yüksek, hesap yapılamadı.")
            oran = math.exp(mu * th)
            df = (f1 - fc) * (1.0 - 1.0 / oran)
            f2 = fc + (f1 - fc) / oran
            guc = df * v
            return (f"İzin verilen çekme {_f(f1, 1)} N, sürtünme {_f(mu, 2)}, sarım {_f(math.degrees(th), 1)} derece, hız {_f(v, 2)} m/s, merkezkaç çekmesi {_f(fc, 1)} N: "
                    f"gevşek kol {_f(f2, 1)} N, etkin çekme {_f(df, 1)} N, iletilebilen güç {_f(guc / 1000.0, 3)} kW. "
                    "Bu bir tek kayışın en çok iletebileceği güçtür; servis katsayısı ve ömür kataloğa göre ayrıca uygulanmalı. Ön hesaptır.")

        if islem == "zincir_uzunlugu":
            z1 = _n(p, "z1", "Küçük dişli diş sayısı", zorunlu=True, alt=6, ust=200)
            z2 = _n(p, "z2", "Büyük dişli diş sayısı", zorunlu=True, alt=6, ust=400)
            pt = _n(p, "adim_mm", "Zincir adımı", zorunlu=True, alt=2, ust=200)
            c = _n(p, "eksen_mm", "Eksen mesafesi", zorunlu=True, alt=10, ust=100000)
            s_ = (z1 + z2) / 2.0
            k = (z2 - z1) / (2.0 * math.pi)
            lp = 2.0 * c / pt + s_ + k * k * pt / c
            mafsal = math.ceil(lp - 1e-9)
            if mafsal % 2:
                mafsal += 1
            mf = _n(p, "mafsal", "Mafsal sayısı", alt=10, ust=1e5)
            yuvarlama = f"çift sayıya yuvarlanınca {_f(mafsal, 0)} mafsal"
            if mf is not None:
                mafsal = mf
                yuvarlama = f"verdiğin {_f(mafsal, 0)} mafsal"
            a = mafsal - s_
            disk = a * a - 8.0 * k * k
            if disk < 0:
                raise _Hata("Bu mafsal sayısı verilen dişli sayıları için çok kısa; hesap yapılamadı.")
            c2 = pt / 4.0 * (a + math.sqrt(disk))
            d1 = pt / math.sin(math.pi / z1)
            d2 = pt / math.sin(math.pi / z2)
            return (f"Dişliler {_f(z1, 0)} ve {_f(z2, 0)} diş, adım {_f(pt, 2)} mm, eksen {_f(c, 1)} mm: hesaplanan zincir boyu {_f(lp, 2)} adım, "
                    f"{yuvarlama}; bu boyla gerçek eksen mesafesi {_f(c2, 1)} mm. Taksim çapları {_f(d1, 1)} ve {_f(d2, 1)} mm. "
                    "Tek sayılı mafsal için bağlantı (ofset) halkası gerekir, çift sayı tercih edilir. Ön hesaptır.")

        if islem == "zincir_hiz_kuvvet":
            z1 = _n(p, "z1", "Küçük dişli diş sayısı", zorunlu=True, alt=6, ust=200)
            pt = _n(p, "adim_mm", "Zincir adımı", zorunlu=True, alt=2, ust=200)
            n1 = _n(p, "n1_devir", "Küçük dişli devri", zorunlu=True, alt=0.1, ust=1e5)
            v = z1 * pt * n1 / 60000.0
            d = pt / math.sin(math.pi / z1)
            s = f"{_f(z1, 0)} diş, adım {_f(pt, 2)} mm, {_f(n1, 0)} dev/dk: zincir hızı {_f(v, 2)} m/s, taksim çapı {_f(d, 1)} mm."
            guc = _n(p, "guc_kw", "Güç", alt=0.001, ust=1e5)
            if guc is not None:
                f = guc * 1000.0 / v
                tork = guc * 1000.0 * 60.0 / (2.0 * math.pi * n1)
                s += f" {_f(guc, 2)} kW iletirken zincir çekme kuvveti {_f(f, 0)} N, küçük dişli torku {_f(tork, 1)} N.m."
                kopma = _n(p, "kopma_yuku_n", "Kopma yükü", alt=1, ust=1e8)
                if kopma is not None:
                    s += f" Kopma yükü {_f(kopma, 0)} N ile emniyet katsayısı {_f(kopma / f, 1)}."
            return s + " Hız katalogdaki yağlama türüne göre izin verilen sınırı aşmamalı; servis katsayısı ve ömür için kataloğun güç tablosuna bak. Ön hesaptır."

        return "Geçerli bir işlem belirlenemedi. İşlemler: devir_orani, kayis_uzunlugu, merkez_mesafesi, kayis_gucu, zincir_uzunlugu, zincir_hiz_kuvvet."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
