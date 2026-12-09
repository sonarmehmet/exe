"""Helisel yay ön hesapları: basma ve çekme yayı sertliği, Wahl gerilmesi, sarım sayısı, boy ve blok boyu, burkulma, doğal frekans, burulma yayı (S033)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "yay_hesabi",
    "description": (
        "Helisel yay ön hesapları. islem=sertlik: basma ya da çekme yayının sertliği (N/mm), verilen sehimde kuvvet, çekme yayında ön gerilmeli kuvvet. "
        "islem=gerilme: Wahl faktörüyle kesme gerilmesi ve emniyet katsayısı. "
        "islem=sarim_sayisi: istenen sertlik için aktif sarım sayısı. "
        "islem=boy_ve_blok: uç tipine göre toplam sarım, blok boyu ve serbest boy. "
        "islem=burkulma: basma yayı için burkulma kararlılığı (mutlak kararlı mı, kritik sehim). "
        "islem=dogal_frekans: yayın kendi dalgalanma (surge) frekansı. "
        "islem=burulma_yayi: burulma yayının açı başına sertliği, verilen momentte dönme açısı ve iç lif eğilme gerilmesi. "
        "Örnekler: 'tel 2 mm, sarım çapı 16 mm, 8 sarım yayın sertliği', '50 N kuvvette yay gerilmesi', '10 N/mm için kaç sarım', 'yay boyu ne olmalı', 'bu yay burkulur mu'. "
        "Kayma modülü G, elastisite modülü E, emniyet gerilmesi ve yoğunluk malzeme tablosundan ve tel kataloğundan gelir, sen ver; uydurmam. "
        "Sonuç ön boyutlandırmadır, yorulma ve ayar (set) kontrolü ayrıca yapılmalıdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["sertlik", "gerilme", "sarim_sayisi", "boy_ve_blok", "burkulma", "dogal_frekans", "burulma_yayi"], "description": "Yapılacak hesap."},
            "tel_cap_mm": {"type": "number", "description": "Tel çapı d, mm."},
            "sarim_cap_mm": {"type": "number", "description": "Ortalama sarım çapı D, mm (dış çap eksi tel çapı)."},
            "aktif_sarim": {"type": "number", "description": "Aktif sarım sayısı Na."},
            "g_mpa": {"type": "number", "description": "Kayma modülü G, MPa (malzemeden)."},
            "e_mpa": {"type": "number", "description": "Elastisite modülü E, MPa (burkulma ve burulma yayı için)."},
            "kuvvet_n": {"type": "number", "description": "Yay kuvveti F, N."},
            "sehim_mm": {"type": "number", "description": "Yay sehimi y, mm."},
            "on_gerilme_n": {"type": "number", "description": "Çekme yayının ön gerilme kuvveti Fi, N. Varsayılan 0."},
            "emniyet_gerilmesi_mpa": {"type": "number", "description": "Emniyet kesme gerilmesi, MPa (malzeme ve yükleme türünden)."},
            "istenen_sertlik": {"type": "number", "description": "İstenen yay sertliği k, N/mm."},
            "uc_tipi": {"type": "string", "enum": ["duz", "duz_taslanmis", "kapali", "kapali_taslanmis"], "description": "Basma yayı uç tipi. Varsayılan kapali_taslanmis."},
            "max_sehim_mm": {"type": "number", "description": "En büyük çalışma sehimi, mm (serbest boy için)."},
            "bosluk_orani": {"type": "number", "description": "Blok boyuna çarpmamak için sehime eklenen pay, 0-1. Varsayılan 0,15."},
            "serbest_boy_mm": {"type": "number", "description": "Yayın serbest boyu L0, mm."},
            "alfa": {"type": "number", "description": "Uç koşulu sabiti: 0,5 iki uç ankastre, 0,707 bir uç ankastre bir uç mafsal, 1 iki uç mafsal, 2 bir uç ankastre bir uç serbest."},
            "yogunluk_kg_m3": {"type": "number", "description": "Tel yoğunluğu kg/m3 (malzemeden)."},
            "moment_nmm": {"type": "number", "description": "Burulma yayına uygulanan moment, N.mm."},
        },
        "required": ["islem"],
    },
}

UC_TIPLERI = {
    "duz": (0.0, 1.0),                # Nt = Na + 0; Ls = d (Nt + 1)
    "duz_taslanmis": (1.0, 0.0),      # Nt = Na + 1; Ls = d Nt
    "kapali": (2.0, 1.0),             # Nt = Na + 2; Ls = d (Nt + 1)
    "kapali_taslanmis": (2.0, 0.0),   # Nt = Na + 2; Ls = d Nt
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


def _geometri(p: dict) -> tuple[float, float, float]:
    """Tel çapı d, sarım çapı D, yay indeksi C."""
    d = _n(p, "tel_cap_mm", "Tel çapı", zorunlu=True, alt=0.05, ust=100)
    dd = _n(p, "sarim_cap_mm", "Sarım çapı", zorunlu=True, alt=0.2, ust=1000)
    if dd <= d:
        raise _Hata("Sarım çapı tel çapından büyük olmalı; hesap yapılamadı.")
    return d, dd, dd / d


def _wahl(c: float) -> float:
    return (4.0 * c - 1.0) / (4.0 * c - 4.0) + 0.615 / c


def _indeks_notu(c: float) -> str:
    if c < 4.0 or c > 12.0:
        return f" Yay indeksi C {_f(c, 2)}; genellikle 4 ile 12 arası önerilir, bu aralığın dışında imalat ve gerilme güçleşir."
    return ""


def _sertlik(d: float, dd: float, na: float, g: float) -> float:
    return g * d ** 4 / (8.0 * dd ** 3 * na)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "sertlik":
            d, dd, c = _geometri(p)
            na = _n(p, "aktif_sarim", "Aktif sarım sayısı", zorunlu=True, alt=0.5, ust=1000)
            g = _n(p, "g_mpa", "Kayma modülü G", zorunlu=True, alt=1000, ust=200000)
            k = _sertlik(d, dd, na, g)
            s = f"Tel {_f(d, 2)} mm, sarım çapı {_f(dd, 2)} mm, {_f(na, 2)} aktif sarım, G {_f(g, 0)} MPa: yay sertliği {_f(k, 3)} N/mm = {_f(k * 1000, 1)} N/m."
            y = _n(p, "sehim_mm", "Sehim", alt=0, ust=100000)
            fi = _n(p, "on_gerilme_n", "Ön gerilme", varsayilan=0.0, alt=0, ust=1e7)
            if y is not None:
                f_ = fi + k * y
                s += f" {_f(y, 2)} mm sehimde kuvvet {_f(f_, 2)} N" + (f" ({_f(fi, 2)} N ön gerilme dahil, F = Fi + k y)." if fi else ".")
            return s + _indeks_notu(c) + " Sertlik formülü k = G d4 / (8 D3 Na). Ön boyutlandırmadır."

        if islem == "gerilme":
            d, dd, c = _geometri(p)
            f_ = _n(p, "kuvvet_n", "Kuvvet", zorunlu=True, alt=0, ust=1e8)
            kw = _wahl(c)
            tau = kw * 8.0 * f_ * dd / (math.pi * d ** 3)
            tau0 = 8.0 * f_ * dd / (math.pi * d ** 3)
            s = (f"Kuvvet {_f(f_, 2)} N, C {_f(c, 2)}: Wahl faktörü {_f(kw, 3)}, kesme gerilmesi {_f(tau, 1)} MPa "
                 f"(düzeltmesiz {_f(tau0, 1)} MPa).")
            em = _n(p, "emniyet_gerilmesi_mpa", "Emniyet gerilmesi", alt=1, ust=5000)
            if em is not None:
                n_ = em / tau if tau > 0 else float("inf")
                s += f" Emniyet gerilmesi {_f(em, 0)} MPa ile emniyet katsayısı {_f(n_, 2)}" + (", yetersiz." if n_ < 1.0 else ".")
            return s + _indeks_notu(c) + " Yalnızca statik kesme gerilmesidir, yorulma için ayrıca Goodman ve Miner ile kontrol et. Ön boyutlandırmadır."

        if islem == "sarim_sayisi":
            d, dd, c = _geometri(p)
            g = _n(p, "g_mpa", "Kayma modülü G", zorunlu=True, alt=1000, ust=200000)
            k = _n(p, "istenen_sertlik", "İstenen sertlik", zorunlu=True, alt=1e-4, ust=1e6)
            na = g * d ** 4 / (8.0 * dd ** 3 * k)
            yuv = max(0.5, round(na * 2.0) / 2.0)
            k2 = _sertlik(d, dd, yuv, g)
            return (f"Tel {_f(d, 2)} mm, sarım çapı {_f(dd, 2)} mm, G {_f(g, 0)} MPa, istenen {_f(k, 3)} N/mm: aktif sarım {_f(na, 2)}. "
                    f"Yarım sarıma yuvarlanırsa {_f(yuv, 1)} sarım olur ve sertlik {_f(k2, 3)} N/mm çıkar (fark yüzde {_f(abs(k2 - k) / k * 100, 1)})." + _indeks_notu(c) + " Ön boyutlandırmadır.")

        if islem == "boy_ve_blok":
            d = _n(p, "tel_cap_mm", "Tel çapı", zorunlu=True, alt=0.05, ust=100)
            na = _n(p, "aktif_sarim", "Aktif sarım sayısı", zorunlu=True, alt=0.5, ust=1000)
            tip = str(p.get("uc_tipi") or "kapali_taslanmis").strip().lower()
            if tip not in UC_TIPLERI:
                raise _Hata("Uç tipi duz, duz_taslanmis, kapali ya da kapali_taslanmis olmalı; hesap yapılamadı.")
            ek, bir = UC_TIPLERI[tip]
            nt = na + ek
            ls = d * (nt + bir)
            s = f"Uç tipi {tip}, aktif sarım {_f(na, 2)}: toplam sarım {_f(nt, 2)}, blok boyu {_f(ls, 2)} mm."
            ym = _n(p, "max_sehim_mm", "En büyük çalışma sehimi", alt=0, ust=100000)
            if ym is not None:
                xi = _n(p, "bosluk_orani", "Boşluk oranı", varsayilan=0.15, alt=0, ust=1)
                l0 = ls + (1.0 + xi) * ym
                s += f" En büyük sehim {_f(ym, 2)} mm ve yüzde {_f(xi * 100, 0)} boşlukla serbest boy en az {_f(l0, 2)} mm."
            return s + " Uç tipi sarım ve blok boyu bağıntıları Shigley kabulüdür. Ön boyutlandırmadır."

        if islem == "burkulma":
            d, dd, _c = _geometri(p)
            l0 = _n(p, "serbest_boy_mm", "Serbest boy", zorunlu=True, alt=1, ust=100000)
            e = _n(p, "e_mpa", "Elastisite modülü E", zorunlu=True, alt=1000, ust=500000)
            g = _n(p, "g_mpa", "Kayma modülü G", zorunlu=True, alt=1000, ust=200000)
            alfa = _n(p, "alfa", "Uç koşulu sabiti alfa", zorunlu=True, alt=0.3, ust=3)
            if e <= g:
                raise _Hata("E, G'den büyük olmalı; hesap yapılamadı.")
            c1 = e / (2.0 * (e - g))
            c2 = 2.0 * math.pi ** 2 * (e - g) / (2.0 * e + g)
            lam = alfa * l0 / dd
            s = f"Serbest boy {_f(l0, 1)} mm, sarım çapı {_f(dd, 1)} mm, alfa {_f(alfa, 3)}: etkin narinlik {_f(lam, 2)}, mutlak kararlılık sınırı {_f(math.sqrt(c2), 2)}."
            if c2 / lam ** 2 > 1.0:
                return s + " Yay mutlak kararlı: hangi sehimde olursa olsun burkulmaz. Ön kontroldür."
            ycr = l0 * c1 * (1.0 - math.sqrt(1.0 - c2 / lam ** 2))
            return s + f" Mutlak kararlı değil: kritik sehim {_f(ycr, 2)} mm (serbest boyun yüzde {_f(ycr / l0 * 100, 1)}); çalışma sehimi bunun altında kalmalı ya da yay kılavuzla desteklenmeli. Ön kontroldür."

        if islem == "dogal_frekans":
            d, dd, _c = _geometri(p)
            na = _n(p, "aktif_sarim", "Aktif sarım sayısı", zorunlu=True, alt=0.5, ust=1000)
            g = _n(p, "g_mpa", "Kayma modülü G", zorunlu=True, alt=1000, ust=200000)
            rho = _n(p, "yogunluk_kg_m3", "Yoğunluk", zorunlu=True, alt=500, ust=25000)
            k = _sertlik(d, dd, na, g) * 1000.0  # N/m
            kutle = rho * math.pi * (d / 1000.0) ** 2 / 4.0 * math.pi * (dd / 1000.0) * na  # kg, aktif sarımlar
            f = 0.5 * math.sqrt(k / kutle)
            return (f"Sertlik {_f(k / 1000.0, 3)} N/mm, aktif sarım kütlesi {_f(kutle * 1000, 2)} g: iki ucu sabit yayın kendi frekansı {_f(f, 0)} Hz. "
                    "Çalışma frekansının bu değerin en az 13 katı altında tutulması önerilir (rezonans ve dalgalanma için). Yalnızca aktif sarım kütlesi alındı. Ön hesaptır.")

        if islem == "burulma_yayi":
            d, dd, c = _geometri(p)
            na = _n(p, "aktif_sarim", "Aktif sarım sayısı", zorunlu=True, alt=0.5, ust=1000)
            e = _n(p, "e_mpa", "Elastisite modülü E", zorunlu=True, alt=1000, ust=500000)
            m = _n(p, "moment_nmm", "Moment", zorunlu=True, alt=0, ust=1e9)
            tur_basina = d ** 4 * e / (10.8 * dd * na)  # N.mm / devir
            devir = m / tur_basina
            ki = (4.0 * c * c - c - 1.0) / (4.0 * c * (c - 1.0))
            sigma = ki * 32.0 * m / (math.pi * d ** 3)
            s = (f"Tel {_f(d, 2)} mm, sarım çapı {_f(dd, 2)} mm, {_f(na, 2)} sarım, E {_f(e, 0)} MPa: sertlik {_f(tur_basina, 1)} N.mm/devir = {_f(tur_basina / 360.0, 3)} N.mm/derece. "
                 f"Moment {_f(m, 1)} N.mm için dönme {_f(devir * 360.0, 1)} derece ({_f(devir, 3)} devir). İç lif faktörü Ki {_f(ki, 3)}, eğilme gerilmesi {_f(sigma, 1)} MPa.")
            return s + _indeks_notu(c) + " Sertlik formülü 10,8 katsayısıyla sürtünme ve uç etkisini içerir (Shigley). Yay dönüşü sarımı sıkıştıracak yönde olmalı. Ön boyutlandırmadır."

        return "Geçerli bir işlem belirlenemedi. İşlemler: sertlik, gerilme, sarim_sayisi, boy_ve_blok, burkulma, dogal_frekans, burulma_yayi."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
