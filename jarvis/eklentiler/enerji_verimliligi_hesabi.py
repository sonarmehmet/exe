"""Bina enerji verimliliği ön hesapları: yıllık ısıtma ihtiyacı, birim alan değeri ve sınıf, birincil enerji ve CO2, iyileştirme geri ödemesi (S023)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "enerji_verimliligi_hesabi",
    "description": (
        "Bina enerji verimliliği ön hesapları. islem=yillik_isitma: toplam ısı kaybı katsayısından (UA ve havalandırma) ve derece-gün sayısından yıllık ısıtma enerjisi. "
        "islem=birim_alan_sinif: yıllık enerjiyi alana bölüp, senin verdiğin sınıf üst sınırlarına göre sınıfı söyler. "
        "islem=primer_enerji: nihai enerjiden primer enerji ve CO2, senin verdiğin katsayılarla. "
        "islem=iyilestirme: bir iyileştirmenin (yalıtım, pencere, verim) yıllık tasarrufu ve geri ödeme süresi. "
        "Örnekler: 'UA 250 W/K, 2500 derece gün yıllık ısıtma', 'bina kaç kWh/m2 yıl', 'çatı yalıtımı kaç yılda geri öder'. "
        "Derece-gün, sınıf sınırları, primer enerji ve emisyon katsayıları, fiyatlar ve yatırım bedeli koda gömülü değildir, ilgili yönetmelikten ve tekliften sen ver. "
        "Havalandırma ısı kaybında hava ısıl kapasitesi varsayılan 0,33 Wh/m3K alınır. Sonuç ön değerlendirmedir, resmi enerji kimlik belgesi yetkili uzman tarafından düzenlenir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["yillik_isitma", "birim_alan_sinif", "primer_enerji", "iyilestirme"], "description": "Yapılacak hesap."},
            "ua_w_k": {"type": "number", "description": "Zarf toplam iletim ısı kaybı katsayısı W/K (U x A toplamı)."},
            "hacim_m3": {"type": "number", "description": "Isıtılan iç hacim m3."},
            "hava_degisim_1_h": {"type": "number", "description": "Hava değişim sayısı 1/saat."},
            "hava_isil_kapasitesi_wh_m3k": {"type": "number", "description": "Hava hacimsel ısıl kapasitesi Wh/m3K. Varsayılan 0,33."},
            "derece_gun": {"type": "number", "description": "Yıllık ısıtma derece-gün sayısı (şehir ve iç sıcaklık tabanına göre sen ver)."},
            "kazanc_kwh": {"type": "number", "description": "Yıllık iç ve güneş kazancı kWh (düşülür). Varsayılan 0."},
            "sistem_verimi": {"type": "number", "description": "Isıtma sistemi mevsimsel verimi (0,1-6; ısı pompasında 1'den büyük olabilir). Verilirse nihai enerji hesaplanır."},
            "enerji_kwh": {"type": "number", "description": "Yıllık enerji kWh."},
            "alan_m2": {"type": "number", "description": "Kullanım alanı m2."},
            "siniflar": {"type": "array", "items": {"type": "object", "properties": {"ad": {"type": "string"}, "ust_kwh_m2": {"type": "number"}}}, "description": "Sınıf üst sınırları, küçükten büyüğe: [{ad:'A', ust_kwh_m2: 50}, ...]. Yönetmelikten sen ver."},
            "yakit_kwh": {"type": "object", "description": "Yakıt ya da enerji türüne göre nihai enerji kWh, örn {doğalgaz: 20000, elektrik: 3000}."},
            "primer_katsayilari": {"type": "object", "description": "Aynı anahtarlarla primer enerji katsayısı."},
            "emisyon_katsayilari": {"type": "object", "description": "Aynı anahtarlarla kg CO2/kWh katsayısı (isteğe bağlı)."},
            "tasarruf_orani": {"type": "number", "description": "Beklenen enerji tasarruf oranı 0-1 (yıllık enerji üzerinden)."},
            "yeni_ua_w_k": {"type": "number", "description": "İyileştirme sonrası UA W/K (tasarruf oranı yerine)."},
            "birim_fiyat_tl_kwh": {"type": "number", "description": "Enerjinin birim fiyatı, TL/kWh (güncel faturadan sen ver)."},
            "yatirim_tl": {"type": "number", "description": "İyileştirme yatırım bedeli TL (tekliften sen ver)."},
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


def _hl(p):
    ua = _n(p, "ua_w_k", "İletim ısı kaybı katsayısı UA", zorunlu=True, alt=0.1, ust=1e6)
    v = _n(p, "hacim_m3", "Hacim", alt=1, ust=1e7)
    n = _n(p, "hava_degisim_1_h", "Hava değişim sayısı", alt=0, ust=20)
    cp = _n(p, "hava_isil_kapasitesi_wh_m3k", "Hava ısıl kapasitesi", varsayilan=0.33, alt=0.2, ust=0.5)
    hv = cp * n * v if (v is not None and n is not None) else 0.0
    return ua, hv


def _sinif(p, deger):
    sn = p.get("siniflar")
    if not isinstance(sn, list) or not sn:
        return None
    liste = []
    for s in sn:
        if not isinstance(s, dict):
            raise _Hata("Sınıflar ad ve ust_kwh_m2 içeren kayıtlar olmalı; hesap yapılamadı.")
        ad = str(s.get("ad") or "").strip()
        try:
            ust = float(str(s.get("ust_kwh_m2")).replace(",", "."))
        except (TypeError, ValueError):
            raise _Hata("Sınıf üst sınırı geçerli bir sayı olmalı; hesap yapılamadı.")
        liste.append((ust, ad))
    liste.sort()
    for ust, ad in liste:
        if deger <= ust:
            return ad
    return "sınıf sınırlarının üstünde"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = _params(parameters)
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "yillik_isitma":
            ua, hv = _hl(p)
            dg = _n(p, "derece_gun", "Derece-gün", zorunlu=True, alt=1, ust=10000)
            kaz = _n(p, "kazanc_kwh", "Kazanç", varsayilan=0.0, alt=0, ust=1e9)
            h = ua + hv
            ihtiyac = max(h * dg * 24.0 / 1000.0 - kaz, 0.0)
            s = (f"Toplam ısı kaybı katsayısı {_f(h, 1)} W/K (iletim {_f(ua, 1)}, havalandırma {_f(hv, 1)}), {_f(dg, 0)} derece-gün: "
                 f"yıllık ısıtma ihtiyacı {_f(ihtiyac, 0)} kWh")
            if kaz:
                s += f" ({_f(kaz, 0)} kWh kazanç düşüldü)"
            s += "."
            vim = _n(p, "sistem_verimi", "Sistem verimi", alt=0.1, ust=6)
            if vim:
                s += f" Sistem verimi {_f(vim, 2)} ile nihai enerji {_f(ihtiyac / vim, 0)} kWh."
            a = _n(p, "alan_m2", "Alan", alt=1, ust=1e7)
            if a:
                s += f" Birim alan ihtiyacı {_f(ihtiyac / a, 1)} kWh/m2 yıl."
            return s + " Derece-gün değeri senin verdiğin değerdir; sıcak su, soğutma ve aydınlatma bu hesapta yok. Ön hesaptır."

        if islem == "birim_alan_sinif":
            e = _n(p, "enerji_kwh", "Yıllık enerji", zorunlu=True, alt=0, ust=1e10)
            a = _n(p, "alan_m2", "Alan", zorunlu=True, alt=1, ust=1e7)
            b = e / a
            s = f"Yıllık enerji {_f(e, 0)} kWh, alan {_f(a, 0)} m2: birim alan değeri {_f(b, 1)} kWh/m2 yıl."
            sn = _sinif(p, b)
            if sn is None:
                return s + " Sınıfı bulmak için yönetmeliğin sınıf üst sınırlarını (siniflar) ver; ben tablo uydurmam. Ön hesaptır."
            return s + f" Verdiğin sınırlara göre sınıf: {sn}. Resmi sınıf, referans binaya göre yetkili uzman hesabıyla belirlenir. Ön hesaptır."

        if islem == "primer_enerji":
            yk, pk = p.get("yakit_kwh"), p.get("primer_katsayilari")
            if not isinstance(yk, dict) or not yk or not isinstance(pk, dict):
                raise _Hata("Yakıt bazında enerji (yakit_kwh) ve primer katsayıları (primer_katsayilari) gerekli; hesap yapılamadı.")
            ek = p.get("emisyon_katsayilari") if isinstance(p.get("emisyon_katsayilari"), dict) else {}
            top, prim, co2, parca = 0.0, 0.0, 0.0, []
            for ad, v in yk.items():
                try:
                    kwh = float(str(v).replace(",", "."))
                    fp = float(str(pk[ad]).replace(",", "."))
                except (KeyError, TypeError, ValueError):
                    raise _Hata(f"{ad} için enerji ve primer katsayısı sayı olmalı; hesap yapılamadı.")
                top += kwh
                prim += kwh * fp
                parca.append(f"{ad} {_f(kwh, 0)} kWh")
                if ad in ek:
                    try:
                        co2 += kwh * float(str(ek[ad]).replace(",", "."))
                    except (TypeError, ValueError):
                        raise _Hata(f"{ad} için emisyon katsayısı sayı olmalı; hesap yapılamadı.")
            s = f"Nihai enerji {_f(top, 0)} kWh ({'; '.join(parca)}), primer enerji {_f(prim, 0)} kWh."
            if ek:
                s += f" CO2 yaklaşık {_f(co2, 0)} kg."
            a = _n(p, "alan_m2", "Alan", alt=1, ust=1e7)
            if a:
                s += f" Birim alan primer enerji {_f(prim / a, 1)} kWh/m2 yıl."
            return s + " Katsayılar senin verdiğin değerlerdir. Ön hesaptır."

        if islem == "iyilestirme":
            e = _n(p, "enerji_kwh", "Yıllık enerji", zorunlu=True, alt=1, ust=1e10)
            oran = _n(p, "tasarruf_orani", "Tasarruf oranı", alt=0, ust=1)
            yeni = _n(p, "yeni_ua_w_k", "Yeni UA", alt=0.1, ust=1e6)
            if oran is None:
                if yeni is None:
                    raise _Hata("Tasarruf oranı ya da yeni UA değeri gerekli; hesap yapılamadı.")
                ua, hv = _hl(p)
                oran = max(0.0, 1.0 - (yeni + hv) / (ua + hv))
            tas = e * oran
            s = f"Yıllık enerji {_f(e, 0)} kWh, tasarruf oranı yüzde {_f(oran * 100, 1)}: yıllık tasarruf {_f(tas, 0)} kWh."
            fy = _n(p, "birim_fiyat_tl_kwh", "Birim fiyat", alt=0.0001, ust=1e6)
            yat = _n(p, "yatirim_tl", "Yatırım", alt=0, ust=1e12)
            if fy:
                para = tas * fy
                s += f" Yıllık kazanç {_f(para, 0)} TL."
                if yat and para > 0:
                    s += f" Yatırım {_f(yat, 0)} TL için basit geri ödeme {_f(yat / para, 1)} yıl (fiyat artışı ve iskonto yok)."
            else:
                s += " Geri ödeme için birim fiyat ve yatırım bedelini ver."
            return s + " Ön hesaptır."

        return "Geçerli bir işlem belirlenemedi. İşlemler: yillik_isitma, birim_alan_sinif, primer_enerji, iyilestirme."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
