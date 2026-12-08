"""Fan ve kanal ön hesapları: eşdeğer çap, kanal basınç kaybı, fan gücü, fan ve sistem eğrisi çalışma noktası (S024)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "fan_kanal_secimi",
    "description": (
        "Fan ve hava kanalı ön hesapları. islem=esdeger_cap: dikdörtgen kanalın eşdeğer dairesel çapı. "
        "islem=kanal_kaybi: debi, kanal ölçüsü ve uzunluktan hız, Reynolds, sürtünme ve yerel kayıpla basınç kaybı Pa. "
        "islem=fan_gucu: debi, toplam basınç ve fan verimiyle mil gücü. "
        "islem=calisma_noktasi: fan eğrisi noktalarının sistem eğrisiyle kesişimi (debi ve basınç). "
        "Örnekler: '1000x400 kanalın eşdeğer çapı', '5000 m3/h kanalda 30 metrede basınç kaybı', 'fan 2000 Pa ve 8000 m3/h kaç kW', 'fan eğrisi ile sistemin çalışma noktası'. "
        "Kanal pürüzlülüğü (varsayılan 0,09 mm, galvaniz için tipik), hava yoğunluğu (1,2) ve kinematik viskozite (1,5e-5) varsayılandır, sonuçta belirtilir. "
        "Yerel kayıp katsayıları, fan verimi ve fan eğrisi üretici kataloğundan sen verirsin. Sonuç ön boyutlandırmadır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["esdeger_cap", "kanal_kaybi", "fan_gucu", "calisma_noktasi"], "description": "Yapılacak hesap."},
            "en_mm": {"type": "number", "description": "Dikdörtgen kanal genişliği mm."},
            "boy_mm": {"type": "number", "description": "Dikdörtgen kanal yüksekliği mm."},
            "cap_mm": {"type": "number", "description": "Dairesel kanal iç çapı mm."},
            "debi_m3h": {"type": "number", "description": "Hava debisi m3/h."},
            "uzunluk_m": {"type": "number", "description": "Düz kanal uzunluğu m."},
            "yerel_kayip_k": {"type": "number", "description": "Yerel kayıp katsayıları toplamı K (dirsek, geçiş, menfez; katalogdan). Varsayılan 0."},
            "puruzluluk_mm": {"type": "number", "description": "Mutlak pürüzlülük mm. Varsayılan 0,09."},
            "hava_yogunlugu": {"type": "number", "description": "Hava yoğunluğu kg/m3. Varsayılan 1,2."},
            "viskozite_m2_s": {"type": "number", "description": "Kinematik viskozite m2/s. Varsayılan 1,5e-5."},
            "basinc_pa": {"type": "number", "description": "Fan toplam basıncı Pa."},
            "fan_verimi": {"type": "number", "description": "Fan toplam verimi 0,1-0,95 (katalogdan)."},
            "motor_verimi": {"type": "number", "description": "Motor ve aktarma verimi 0,3-1 (isteğe bağlı, elektrik gücü için)."},
            "fan_egrisi": {"type": "array", "items": {"type": "object", "properties": {"debi_m3h": {"type": "number"}, "basinc_pa": {"type": "number"}}}, "description": "Fan eğrisi noktaları (katalogdan), en az 2 nokta."},
            "sistem_debi_m3h": {"type": "number", "description": "Sistem eğrisi için bilinen nokta debisi m3/h."},
            "sistem_basinc_pa": {"type": "number", "description": "Sistem eğrisi için o debideki kayıp Pa (basınç debi karesiyle artar varsayılır)."},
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


def _kesisim(egri, k, statik=0.0):
    """Azalan eğri noktaları (x, y) ile y = statik + k x^2 sistem eğrisinin kesişimi; (x, y) ya da None."""
    pts = sorted(egri)
    f = lambda x, y: y - (statik + k * x * x)
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        a, b = f(x1, y1), f(x2, y2)
        if a == 0:
            return x1, y1
        if a * b < 0:
            lo, hi = 0.0, 1.0
            for _ in range(80):
                t = (lo + hi) / 2
                x = x1 + (x2 - x1) * t
                y = y1 + (y2 - y1) * t
                if f(x1, y1) * f(x, y) <= 0:
                    hi = t
                else:
                    lo = t
            t = (lo + hi) / 2
            return x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
        if b == 0:
            return x2, y2
    return None


def _noktalar(p, xad, yad, etiket):
    e = p.get("fan_egrisi")
    if not isinstance(e, list) or len(e) < 2:
        raise _Hata(f"{etiket} için en az 2 nokta gerekli; hesap yapılamadı.")
    out = []
    for s in e:
        try:
            out.append((float(str(s[xad]).replace(",", ".")), float(str(s[yad]).replace(",", "."))))
        except (KeyError, TypeError, ValueError):
            raise _Hata(f"{etiket} noktaları {xad} ve {yad} sayılarını içermeli; hesap yapılamadı.")
    return out


def _de(a, b):
    return 1.3 * (a * b) ** 0.625 / (a + b) ** 0.25


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = _params(parameters)
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "esdeger_cap":
            a = _n(p, "en_mm", "Kanal genişliği", zorunlu=True, alt=20, ust=5000)
            b = _n(p, "boy_mm", "Kanal yüksekliği", zorunlu=True, alt=20, ust=5000)
            return (f"{_f(a, 0)} x {_f(b, 0)} mm kanal: eşdeğer dairesel çap {_f(_de(a, b), 0)} mm (aynı debi ve sürtünme için, Huebscher bağıntısı), "
                    f"gerçek kesit {_f(a * b / 100.0, 0)} cm2. Hız hesabında gerçek kesit kullanılır. Ön hesaptır.")

        if islem == "kanal_kaybi":
            q = _n(p, "debi_m3h", "Debi", zorunlu=True, alt=1, ust=1e6)
            l = _n(p, "uzunluk_m", "Uzunluk", zorunlu=True, alt=0.1, ust=10000)
            a, b = _n(p, "en_mm", "Kanal genişliği", alt=20, ust=5000), _n(p, "boy_mm", "Kanal yüksekliği", alt=20, ust=5000)
            cap = _n(p, "cap_mm", "Kanal çapı", alt=20, ust=5000)
            if a and b:
                alan = a * b / 1e6
                d = _de(a, b) / 1000.0
                tanim = f"{_f(a, 0)} x {_f(b, 0)} mm kanal (eşdeğer çap {_f(d * 1000, 0)} mm)"
            elif cap:
                d = cap / 1000.0
                alan = math.pi * d * d / 4
                tanim = f"{_f(cap, 0)} mm çaplı kanal"
            else:
                raise _Hata("Kanal ölçüsü (en_mm ve boy_mm ya da cap_mm) gerekli; hesap yapılamadı.")
            rho = _n(p, "hava_yogunlugu", "Hava yoğunluğu", varsayilan=1.2, alt=0.5, ust=2)
            nu = _n(p, "viskozite_m2_s", "Kinematik viskozite", varsayilan=1.5e-5, alt=1e-6, ust=1e-4)
            eps = _n(p, "puruzluluk_mm", "Pürüzlülük", varsayilan=0.09, alt=0, ust=10) / 1000.0
            k = _n(p, "yerel_kayip_k", "Yerel kayıp K", varsayilan=0.0, alt=0, ust=1000)
            v = q / 3600.0 / alan
            dyn = rho * v * v / 2
            re = v * d / nu
            if re < 2300:
                f = 64.0 / re
            else:
                f = 0.25 / math.log10(eps / (3.7 * d) + 5.74 / re ** 0.9) ** 2
            sur = f * l / d * dyn
            yer = k * dyn
            s = (f"{tanim}, {_f(q, 0)} m3/h, {_f(l, 1)} m: hız {_f(v, 2)} m/s, Reynolds {_f(re, 0)}, sürtünme katsayısı {_f(f, 4)}. "
                 f"Sürtünme kaybı {_f(sur, 1)} Pa ({_f(sur / l, 2)} Pa/m), dinamik basınç {_f(dyn, 1)} Pa")
            if k:
                s += f", yerel kayıp (K {_f(k, 2)}) {_f(yer, 1)} Pa"
            s += f"; toplam {_f(sur + yer, 1)} Pa."
            return s + f" Varsayımlar: yoğunluk {_f(rho, 2)}, pürüzlülük {_f(eps * 1000, 3)} mm, viskozite {nu:.2e} m2/s. Hız sınırı için ilgili tasarım kuralına bak. Ön hesaptır."

        if islem == "fan_gucu":
            q = _n(p, "debi_m3h", "Debi", zorunlu=True, alt=1, ust=1e6)
            dp = _n(p, "basinc_pa", "Fan basıncı", zorunlu=True, alt=1, ust=20000)
            eta = _n(p, "fan_verimi", "Fan verimi", zorunlu=True, alt=0.1, ust=0.95)
            hid = q / 3600.0 * dp / 1000.0
            mil = hid / eta
            s = f"{_f(q, 0)} m3/h ve {_f(dp, 0)} Pa: hava gücü {_f(hid, 3)} kW, fan verimi {_f(eta, 2)} ile mil gücü {_f(mil, 3)} kW"
            em = _n(p, "motor_verimi", "Motor verimi", alt=0.3, ust=1)
            if em:
                s += f", motor verimi {_f(em, 2)} ile elektrik gücü {_f(mil / em, 3)} kW"
            return s + ". Motoru seçerken yeterli yedek pay bırak. Verimler senin verdiğin katalog değerleridir. Ön hesaptır."

        if islem == "calisma_noktasi":
            pts = _noktalar(p, "debi_m3h", "basinc_pa", "Fan eğrisi")
            qs, dps = _n(p, "sistem_debi_m3h", "Sistem debisi", zorunlu=True, alt=1, ust=1e6), _n(p, "sistem_basinc_pa", "Sistem basıncı", zorunlu=True, alt=0.1, ust=1e5)
            k = dps / (qs * qs)
            r = _kesisim(pts, k)
            if r is None:
                return "Fan eğrisi ile sistem eğrisi verilen aralıkta kesişmiyor; daha büyük ya da küçük bir fan gerekebilir ya da eğri noktalarını genişlet."
            return (f"Sistem eğrisi {_f(qs, 0)} m3/h noktasında {_f(dps, 0)} Pa kayıpla geçiyor. Çalışma noktası yaklaşık {_f(r[0], 0)} m3/h ve {_f(r[1], 0)} Pa "
                    f"(eğri noktaları arası doğrusal ara değerleme). Noktanın fan veriminin yüksek olduğu bölgede olmasına bak. Ön hesaptır.")

        return "Geçerli bir işlem belirlenemedi. İşlemler: esdeger_cap, kanal_kaybi, fan_gucu, calisma_noktasi."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
