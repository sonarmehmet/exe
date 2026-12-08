"""Kazan ve baca ön hesapları: yakma havası, kazan dairesi menfez alanı, baca gazı debisi, baca çapı, doğal çekiş (S017)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "kazan_baca_hesabi",
    "description": (
        "Kazan ve baca ön hesapları. islem=yakma_havasi: kazan gücünden yakıt debisi ve yakma havası debisi, hava fazlası katsayısıyla. "
        "islem=menfez_alani: kazan dairesi hava giriş menfezi için serbest alan, hız sınırı ya da standardın cm2/kW değeriyle. "
        "islem=baca_gazi_debisi: kazan gücünden baca gazı debisi (normal ve baca sıcaklığında). "
        "islem=baca_capi: baca gazı debisi ve hız sınırından en küçük baca çapı. "
        "islem=cekis: baca yüksekliği ve sıcaklıklardan teorik doğal çekiş, boru sürtünme kaybı ve net çekiş. "
        "Örnekler: '100 kW kazan için yakma havası', 'kazan dairesi menfezi kaç cm2', '150 derece baca gazında çap', '8 metre bacada çekiş kaç Pa'. "
        "Alt ısıl değer, verim, hava fazlası, menfez hızı ya da cm2/kW değeri, baca gazı hız sınırı ve sıcaklıkları kazan kataloğundan ve ilgili standarttan gelir, sen ver; uydurmam. "
        "Yakıt varsayılan olarak saf metan esaslı alınır, farklı yakıt için teorik hava ve baca gazı hacmini sen ver. "
        "Sonuç ön boyutlandırmadır, baca ve kazan dairesi projesi yetkili mühendis ve yönetmeliğe göre onaylanır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["yakma_havasi", "menfez_alani", "baca_gazi_debisi", "baca_capi", "cekis"], "description": "Yapılacak hesap."},
            "guc_kw": {"type": "number", "description": "Kazan anma gücü kW (faydalı ısıl güç)."},
            "verim": {"type": "number", "description": "Kazan verimi 0,5-1,1 (alt ısıl değere göre). Verilmezse güç, yakıt giriş gücü sayılır."},
            "alt_isil_deger_kwh_m3": {"type": "number", "description": "Yakıtın alt ısıl değeri kWh/m3 (normal koşul). Sıvı ve katı yakıtta hesap yapılmaz."},
            "hava_fazlasi": {"type": "number", "description": "Hava fazlası katsayısı lambda, 1-3 (kazan kataloğundan ya da ölçümden). Varsayılan 1,2."},
            "teorik_hava_m3_m3": {"type": "number", "description": "Yakıtın teorik hava ihtiyacı m3 hava/m3 yakıt. Varsayılan 9,524 (saf metan)."},
            "teorik_baca_gazi_m3_m3": {"type": "number", "description": "Yakıtın teorik yaş baca gazı hacmi m3/m3 yakıt. Varsayılan 10,524 (saf metan)."},
            "hava_debisi_m3h": {"type": "number", "description": "Yakma havası debisi m3/h (verilirse güçten hesaplanmaz)."},
            "menfez_hizi_ms": {"type": "number", "description": "Menfezden geçen hava hızı m/s (standart ya da tasarımdan)."},
            "cm2_kw": {"type": "number", "description": "Standardın istediği serbest alan cm2/kW (menfez hızı yerine)."},
            "baca_gazi_c": {"type": "number", "description": "Baca gazı sıcaklığı °C (kataloktan)."},
            "baca_gazi_debisi_m3h": {"type": "number", "description": "Baca sıcaklığındaki gerçek baca gazı debisi m3/h (verilirse güçten hesaplanmaz)."},
            "hiz_ms": {"type": "number", "description": "Baca içi gaz hızı m/s (doğal çekişli, fanlı ya da üretici değerine göre sen ver)."},
            "yukseklik_m": {"type": "number", "description": "Bacanın etkili yüksekliği m."},
            "dis_hava_c": {"type": "number", "description": "Dış hava sıcaklığı °C (çekiş için tasarım değeri)."},
            "baca_ort_c": {"type": "number", "description": "Baca gazının baca boyunca ortalama sıcaklığı °C. Verilmezse baca_gazi_c alınır."},
            "baca_gazi_yogunlugu_kg_m3": {"type": "number", "description": "Baca gazının 0 °C'deki yoğunluğu kg/m3. Varsayılan 1,25 (doğalgaz yanma ürünü için yaklaşık)."},
            "ic_cap_mm": {"type": "number", "description": "Baca iç çapı mm (sürtünme kaybı için)."},
            "surtunme_katsayisi": {"type": "number", "description": "Darcy sürtünme katsayısı f. Varsayılan 0,02 (kaba kabul; malzemeye göre sen ver)."},
            "yerel_kayip_k": {"type": "number", "description": "Dirsek, T, başlık gibi yerel kayıp katsayıları toplamı. Varsayılan 0."},
        },
        "required": ["islem"],
    },
}

HAVA_YOGUNLUK_0C = 1.293  # kg/m3, kuru hava, 0 °C ve 101325 Pa
T0 = 273.15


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


def _yakit_debisi(p: dict) -> tuple[float, str]:
    """Yakıt hacim debisi m3/h (normal koşul) ve açıklama."""
    guc = _n(p, "guc_kw", "Kazan gücü", zorunlu=True, alt=1, ust=1e6)
    hd = _n(p, "alt_isil_deger_kwh_m3", "Alt ısıl değer", zorunlu=True, alt=5, ust=120)
    v = _n(p, "verim", "Verim", alt=0.5, ust=1.1)
    q = guc / (hd * (v if v else 1.0))
    s = f"Kazan {_f(guc, 0)} kW, alt ısıl değer {_f(hd, 2)} kWh/m3" + (f", verim {_f(v, 2)}" if v else ", güç yakıt girişi sayıldı")
    return q, s


def _hava_ve_gaz(p: dict) -> tuple[float, float, float, float, str]:
    """(yakıt m3/h, hava m3n/h, baca gazı m3n/h, lambda, açıklama)."""
    qy, aciklama = _yakit_debisi(p)
    lam = _n(p, "hava_fazlasi", "Hava fazlası", varsayilan=1.2, alt=1.0, ust=3.0)
    va = _n(p, "teorik_hava_m3_m3", "Teorik hava", varsayilan=9.524, alt=1, ust=60)
    vg = _n(p, "teorik_baca_gazi_m3_m3", "Teorik baca gazı", varsayilan=10.524, alt=1, ust=70)
    hava = qy * va * lam
    gaz = qy * (vg + (lam - 1.0) * va)
    return qy, hava, gaz, lam, aciklama


def _yakit_notu(p: dict) -> str:
    if p.get("teorik_hava_m3_m3") is not None or p.get("teorik_baca_gazi_m3_m3") is not None:
        return "Teorik hava ve baca gazı hacmi senin verdiğin yakıt değerlerinden alındı."
    return "Yakıt bileşimi varsayılan olarak saf metan alındı."


def _kare_alan_dairesel(alan_m2: float) -> float:
    return math.sqrt(4.0 * alan_m2 / math.pi) * 1000.0


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "yakma_havasi":
            qy, hava, _gaz, lam, ac = _hava_ve_gaz(p)
            return (f"{ac}, hava fazlası {_f(lam, 2)}: yakıt debisi {_f(qy, 2)} m3/h, yakma havası {_f(hava, 1)} m3/h = {_f(hava / 3600.0, 4)} m3/s (normal koşul). "
                    f"{_yakit_notu(p)} Kazan dairesi havalandırması için bu değere ayrıca ortam havalandırma ihtiyacı eklenebilir. Ön hesaptır.")

        if islem == "menfez_alani":
            q = _n(p, "hava_debisi_m3h", "Hava debisi", alt=0.1, ust=1e7)
            guc = _n(p, "guc_kw", "Kazan gücü", alt=1, ust=1e6)
            cm2kw = _n(p, "cm2_kw", "Serbest alan cm2/kW", alt=0.1, ust=1000)
            hiz = _n(p, "menfez_hizi_ms", "Menfez hızı", alt=0.1, ust=20)
            if cm2kw is not None:
                if guc is None:
                    raise _Hata("cm2/kW ile hesap için kazan gücü gerekli; hesap yapılamadı.")
                alan_cm2 = cm2kw * guc
                return (f"Kazan {_f(guc, 0)} kW, standart değer {_f(cm2kw, 1)} cm2/kW: serbest menfez alanı en az {_f(alan_cm2, 0)} cm2. "
                        "Izgara ve kanatların kapattığı alanı ayrıca hesaba kat, katalogdaki serbest alan değerine bak. Değer senin verdiğin standart değeridir. Ön hesaptır.")
            if hiz is None:
                raise _Hata("Menfez hızı (menfez_hizi_ms) ya da standardın cm2/kW değeri gerekli; hesap yapılamadı.")
            if q is None:
                _qy, q, _g, _l, _a = _hava_ve_gaz(p)
            alan = q / 3600.0 / hiz
            return (f"Hava debisi {_f(q, 1)} m3/h, menfez hızı {_f(hiz, 2)} m/s: serbest alan en az {_f(alan * 10000, 0)} cm2 ({_f(alan, 4)} m2); "
                    f"eşdeğer daire çapı yaklaşık {_f(_kare_alan_dairesel(alan), 0)} mm. Izgara ve kanatların kapattığı alanı ayrıca hesaba kat. Hız senin verdiğin değerdir. Ön hesaptır.")

        if islem == "baca_gazi_debisi":
            qy, hava, gaz, lam, ac = _hava_ve_gaz(p)
            s = f"{ac}, hava fazlası {_f(lam, 2)}: baca gazı {_f(gaz, 1)} m3/h (normal koşul)"
            tb = _n(p, "baca_gazi_c", "Baca gazı sıcaklığı", alt=20, ust=1000)
            if tb is not None:
                gerc = gaz * (tb + T0) / T0
                s += f", {_f(tb, 0)} derecede {_f(gerc, 1)} m3/h = {_f(gerc / 3600.0, 4)} m3/s"
            return s + f". {_yakit_notu(p)} Ön hesaptır."

        if islem == "baca_capi":
            hiz = _n(p, "hiz_ms", "Baca gazı hızı", zorunlu=True, alt=0.3, ust=60)
            qg = _n(p, "baca_gazi_debisi_m3h", "Baca gazı debisi", alt=0.1, ust=1e7)
            if qg is None:
                tb = _n(p, "baca_gazi_c", "Baca gazı sıcaklığı", zorunlu=True, alt=20, ust=1000)
                _qy, _h, gaz, _l, _a = _hava_ve_gaz(p)
                qg = gaz * (tb + T0) / T0
                kaynak = f"Baca gazı {_f(tb, 0)} derecede {_f(qg, 1)} m3/h"
            else:
                kaynak = f"Verilen baca gazı debisi {_f(qg, 1)} m3/h"
            alan = qg / 3600.0 / hiz
            d = _kare_alan_dairesel(alan)
            return (f"{kaynak}, hız {_f(hiz, 1)} m/s: en küçük iç çap {_f(d, 0)} mm (kesit {_f(alan * 10000, 0)} cm2). "
                    "Bundan büyük iç çaplı en yakın standart baca ölçüsünü seç; kazan üreticisinin baca çapı ve bağlantı koşulu bağlayıcıdır. Hız sınırı senin verdiğin değerdir. Ön boyutlandırmadır.")

        if islem == "cekis":
            h = _n(p, "yukseklik_m", "Baca yüksekliği", zorunlu=True, alt=0.5, ust=500)
            td = _n(p, "dis_hava_c", "Dış hava sıcaklığı", zorunlu=True, alt=-50, ust=50)
            tb = _n(p, "baca_ort_c", "Baca ortalama sıcaklığı", alt=20, ust=1000)
            if tb is None:
                tb = _n(p, "baca_gazi_c", "Baca gazı sıcaklığı", zorunlu=True, alt=20, ust=1000)
            if tb <= td:
                raise _Hata("Baca gazı ortalama sıcaklığı dış havadan yüksek olmalı; hesap yapılamadı.")
            rg0 = _n(p, "baca_gazi_yogunlugu_kg_m3", "Baca gazı yoğunluğu", varsayilan=1.25, alt=0.8, ust=1.6)
            rho_hava = HAVA_YOGUNLUK_0C * T0 / (td + T0)
            rho_gaz = rg0 * T0 / (tb + T0)
            cekis = h * 9.81 * (rho_hava - rho_gaz)
            s = (f"Yükseklik {_f(h, 1)} m, dış hava {_f(td, 0)} derece, baca gazı ortalama {_f(tb, 0)} derece: hava yoğunluğu {_f(rho_hava, 3)}, gaz yoğunluğu {_f(rho_gaz, 3)} kg/m3, "
                 f"teorik doğal çekiş {_f(cekis, 1)} Pa.")
            d = _n(p, "ic_cap_mm", "İç çap", alt=20, ust=3000)
            hiz = _n(p, "hiz_ms", "Baca gazı hızı", alt=0.1, ust=60)
            if d and hiz:
                f_ = _n(p, "surtunme_katsayisi", "Sürtünme katsayısı", varsayilan=0.02, alt=0.005, ust=0.1)
                k = _n(p, "yerel_kayip_k", "Yerel kayıp katsayıları toplamı", varsayilan=0.0, alt=0, ust=100)
                kayip = (f_ * h / (d / 1000.0) + k) * rho_gaz * hiz * hiz / 2.0
                net = cekis - kayip
                s += f" Boru sürtünme ve yerel kayıp yaklaşık {_f(kayip, 1)} Pa (f {_f(f_, 3)}, yerel K {_f(k, 1)}); net çekiş {_f(net, 1)} Pa."
                if net <= 0:
                    s += " Net çekiş sıfır ya da eksi: doğal çekiş yetmez, fanlı sistem ya da daha yüksek ve geniş baca gerekir."
            else:
                s += " Net çekiş için baca iç çapı ve gaz hızını da ver."
            return s + " Kazanın istediği çekiş aralığını kataloğdan kontrol et; çekiş ayarı (baca klapesi, rüzgar etkisi) hesaba katılmadı. Ön hesaptır."

        return "Geçerli bir işlem belirlenemedi. İşlemler: yakma_havasi, menfez_alani, baca_gazi_debisi, baca_capi, cekis."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
