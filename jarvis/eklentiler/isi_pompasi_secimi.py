"""Isı pompası ön seçimi: kapasite, COP tahmini, sezonluk COP, tampon tankı, su debisi, işletme maliyeti karşılaştırması (S016)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "isi_pompasi_secimi",
    "description": (
        "Isı pompası ön seçimi. islem=kapasite: ısı kaybı (ya da alan ve W/m2) ile sıcak su ihtiyacından gereken ısıtma kapasitesi, güvenlik payı, buz çözme kaybı ve yedek ısıtıcı payı. "
        "islem=cop_tahmini: besleme ve kaynak sıcaklığından Carnot esaslı kaba COP tahmini. "
        "islem=sezonluk_cop: çalışma aralıklarındaki ısı miktarları ve COP değerlerinden sezonluk COP. "
        "islem=tampon_tanki: kapasite, en az çalışma süresi ve sıcaklık farkından tampon tankı hacmi. "
        "islem=su_debisi: kapasite ve sıcaklık farkından devir daim debisi. "
        "islem=isletme_maliyeti: yıllık ısı ihtiyacı, sezonluk COP ve elektrik fiyatından yıllık maliyet, kazanla karşılaştırma ve geri ödeme. "
        "Örnekler: '12 kW ısı kaybı için ısı pompası kapasitesi', 'A-7 W35 için COP kaç olur', 'tampon tankı kaç litre', '10 kW için su debisi', 'doğalgaz kazanına göre yıllık fark'. "
        "Gerçek COP, kapasite ve sıcaklık sınırları ürün kataloğundan gelir, sen ver; elektrik ve yakıt fiyatları güncel faturadan gelir, uydurmam. "
        "Sonuç ön seçimdir, üretici kataloğu ve resmî proje hesabının yerine geçmez."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["kapasite", "cop_tahmini", "sezonluk_cop", "tampon_tanki", "su_debisi", "isletme_maliyeti"], "description": "Yapılacak hesap."},
            "isi_kaybi_kw": {"type": "number", "description": "Binanın tasarım ısı kaybı kW."},
            "alan_m2": {"type": "number", "description": "Isıtılan alan m2 (isi_kaybi_kw yerine, w_m2 ile)."},
            "w_m2": {"type": "number", "description": "Alan başına ısı ihtiyacı W/m2 (kendi hesabından ya da ölçümden)."},
            "sicak_su_kw": {"type": "number", "description": "Sıcak kullanım suyu için eklenecek güç kW. Varsayılan 0."},
            "guvenlik_payi": {"type": "number", "description": "Güvenlik payı 0-0,5. Varsayılan 0,1."},
            "buz_cozme_faktoru": {"type": "number", "description": "Buz çözme ve düşük sıcaklık kapasite kaybı için çarpan, 1 ve üzeri (katalogdan). Varsayılan 1."},
            "karsilama_orani": {"type": "number", "description": "Isı pompasının tasarım yükünün karşıladığı oran 0,3-1 (bivalent işletme). Varsayılan 1."},
            "besleme_c": {"type": "number", "description": "Isıtma suyu besleme sıcaklığı °C (örn. 35 yerden ısıtma, 55 radyatör)."},
            "kaynak_c": {"type": "number", "description": "Kaynak sıcaklığı °C (hava için dış hava, toprak ya da su kaynağı için kaynak sıcaklığı)."},
            "carnot_verimi": {"type": "number", "description": "Gerçek COP'nin Carnot COP'ye oranı 0,2-0,7. Varsayılan 0,45 (genel bir kabul; ürün katalog COP'si daha doğrudur)."},
            "araliklar": {
                "type": "array",
                "description": "Sezonluk COP için çalışma aralıkları. Her biri: ad, isi_kwh (o aralıkta üretilen ısı), cop (o aralık COP'si, katalogdan).",
                "items": {
                    "type": "object",
                    "properties": {
                        "ad": {"type": "string", "description": "Aralık adı (örn. A-7, A2, A7)."},
                        "isi_kwh": {"type": "number", "description": "Aralıktaki ısı miktarı kWh."},
                        "cop": {"type": "number", "description": "Aralıktaki COP."},
                    },
                },
            },
            "kapasite_kw": {"type": "number", "description": "Isı pompası ısıtma kapasitesi kW."},
            "min_yuk_kw": {"type": "number", "description": "Tampon tankı için en küçük ısı yükü kW. Varsayılan 0."},
            "min_calisma_dk": {"type": "number", "description": "Kompresörün en az çalışma süresi dakika (üreticiden)."},
            "delta_t_k": {"type": "number", "description": "Suyun sıcaklık farkı K (tampon tankı için izin verilen sıcaklık bandı, su debisi için gidiş-dönüş farkı)."},
            "ozgul_isi_kj_kgk": {"type": "number", "description": "Akışkanın özgül ısısı kJ/kgK. Varsayılan 4,186 (su). Glikollü karışım için düşük verilmeli."},
            "yogunluk_kg_l": {"type": "number", "description": "Akışkan yoğunluğu kg/L. Varsayılan 1 (su)."},
            "yillik_isi_kwh": {"type": "number", "description": "Yıllık ısı ihtiyacı kWh."},
            "scop": {"type": "number", "description": "Sezonluk COP."},
            "elektrik_fiyati": {"type": "number", "description": "Elektrik birim fiyatı para birimi/kWh (güncel faturadan)."},
            "yakit_fiyati_kwh": {"type": "number", "description": "Karşılaştırılacak yakıtın ısıl enerji başına fiyatı para birimi/kWh (yakıt girişi, güncel faturadan)."},
            "kazan_verimi": {"type": "number", "description": "Karşılaştırılacak kazan verimi 0,3-1,1. Varsayılan 0,9."},
            "ek_yatirim": {"type": "number", "description": "Isı pompasının kazana göre ek yatırımı (isteğe bağlı, geri ödeme için)."},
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


def _liste(p: dict, ad: str) -> list | None:
    v = p.get(ad)
    if v is None or v == "":
        return None
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata(f"{ad} geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(v, list):
        raise _Hata(f"{ad} bir liste olmalı; hesap yapılamadı.")
    return v


def _akiskan(p: dict) -> tuple[float, float]:
    cp = _n(p, "ozgul_isi_kj_kgk", "Özgül ısı", varsayilan=4.186, alt=1.5, ust=5)
    rho = _n(p, "yogunluk_kg_l", "Yoğunluk", varsayilan=1.0, alt=0.7, ust=1.5)
    return cp, rho


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "kapasite":
            yuk = _n(p, "isi_kaybi_kw", "Isı kaybı", alt=0.1, ust=100000)
            tur = "verilen ısı kaybı"
            if yuk is None:
                alan = _n(p, "alan_m2", "Alan", alt=1, ust=1e7)
                w = _n(p, "w_m2", "Alan başına ısı ihtiyacı", alt=5, ust=500)
                if alan is None or w is None:
                    raise _Hata("Isı kaybı kW ya da alan ve W/m2 birlikte gerekli; hesap yapılamadı.")
                yuk = alan * w / 1000.0
                tur = f"{_f(alan, 0)} m2 x {_f(w, 0)} W/m2"
            shw = _n(p, "sicak_su_kw", "Sıcak su gücü", varsayilan=0.0, alt=0, ust=100000)
            pay = _n(p, "guvenlik_payi", "Güvenlik payı", varsayilan=0.1, alt=0, ust=0.5)
            buz = _n(p, "buz_cozme_faktoru", "Buz çözme faktörü", varsayilan=1.0, alt=1.0, ust=2.0)
            oran = _n(p, "karsilama_orani", "Karşılama oranı", varsayilan=1.0, alt=0.3, ust=1.0)
            toplam = (yuk + shw) * (1.0 + pay)
            katalog = toplam * buz
            hp = katalog * oran
            s = (f"Yük {_f(yuk, 2)} kW ({tur}), sıcak su {_f(shw, 2)} kW, güvenlik payı yüzde {_f(pay * 100, 0)}: toplam {_f(toplam, 2)} kW. "
                 f"Buz çözme çarpanı {_f(buz, 2)} ile tasarım koşulunda katalog kapasitesi en az {_f(katalog, 2)} kW olmalı.")
            if oran < 1.0:
                s += f" Isı pompası tasarım yükünün yüzde {_f(oran * 100, 0)} kadarını karşılarsa {_f(hp, 2)} kW, kalan {_f(katalog - hp, 2)} kW yedek ısıtıcı ya da kazan gerekir."
            return s + " Kapasiteyi tasarım dış sıcaklığı ve besleme suyu sıcaklığındaki katalog değeriyle karşılaştır, nominal değerle değil. Ön seçimdir."

        if islem == "cop_tahmini":
            th = _n(p, "besleme_c", "Besleme sıcaklığı", zorunlu=True, alt=20, ust=90)
            tc = _n(p, "kaynak_c", "Kaynak sıcaklığı", zorunlu=True, alt=-30, ust=40)
            if th <= tc:
                raise _Hata("Besleme sıcaklığı kaynak sıcaklığından yüksek olmalı; hesap yapılamadı.")
            eta = _n(p, "carnot_verimi", "Carnot verimi", varsayilan=0.45, alt=0.2, ust=0.7)
            carnot = (th + 273.15) / (th - tc)
            cop = eta * carnot
            return (f"Besleme {_f(th, 0)} derece, kaynak {_f(tc, 0)} derece: Carnot COP {_f(carnot, 2)}, verim oranı {_f(eta, 2)} ile tahmini COP {_f(cop, 2)}. "
                    "Bu kaba bir tahmindir, verim oranı genel bir kabuldür; ürünün katalog COP değeri bu koşul için daha doğrudur. Sıcaklık farkı büyüdükçe COP düşer.")

        if islem == "sezonluk_cop":
            liste = _liste(p, "araliklar")
            if not liste:
                raise _Hata("Aralık listesi gerekli (isi_kwh ve cop); hesap yapılamadı.")
            isi = 0.0
            elk = 0.0
            for i, a in enumerate(liste, 1):
                if not isinstance(a, dict):
                    raise _Hata(f"{i}. aralık bilgisi geçersiz; hesap yapılamadı.")
                ad = str(a.get("ad") or f"{i}. aralık")
                q = _n(a, "isi_kwh", f"{ad} ısı miktarı", zorunlu=True, alt=0, ust=1e9)
                c = _n(a, "cop", f"{ad} COP", zorunlu=True, alt=1.0, ust=15)
                isi += q
                elk += q / c
            if isi <= 0:
                raise _Hata("Toplam ısı miktarı sıfırdan büyük olmalı; hesap yapılamadı.")
            scop = isi / elk
            return (f"Toplam ısı {_f(isi, 0)} kWh, harcanan elektrik {_f(elk, 0)} kWh: sezonluk COP {_f(scop, 2)}. "
                    "Isı miktarları ağırlık olarak kullanıldı (ısıya göre ağırlıklı harmonik ortalama). COP değerleri senin verdiğin katalog değerleridir. Ön hesaptır.")

        if islem == "tampon_tanki":
            q = _n(p, "kapasite_kw", "Isı pompası kapasitesi", zorunlu=True, alt=0.1, ust=100000)
            qmin = _n(p, "min_yuk_kw", "En küçük ısı yükü", varsayilan=0.0, alt=0, ust=100000)
            t = _n(p, "min_calisma_dk", "En az çalışma süresi", zorunlu=True, alt=0.5, ust=120)
            dt = _n(p, "delta_t_k", "Sıcaklık bandı", zorunlu=True, alt=1, ust=40)
            if qmin >= q:
                raise _Hata("En küçük yük, ısı pompası kapasitesinden küçük olmalı; hesap yapılamadı.")
            cp, rho = _akiskan(p)
            v = (q - qmin) * t * 60.0 / (cp * rho * dt)
            return (f"Kapasite {_f(q, 1)} kW, en küçük yük {_f(qmin, 1)} kW, en az çalışma {_f(t, 1)} dakika, sıcaklık bandı {_f(dt, 0)} K: tampon tankı en az {_f(v, 0)} litre. "
                    "Süre ve bant üreticinin değerleridir; üretici tank önermişse onu esas al. Ön hesaptır.")

        if islem == "su_debisi":
            q = _n(p, "kapasite_kw", "Kapasite", zorunlu=True, alt=0.1, ust=100000)
            dt = _n(p, "delta_t_k", "Gidiş dönüş sıcaklık farkı", zorunlu=True, alt=1, ust=40)
            cp, rho = _akiskan(p)
            kg_s = q / (cp * dt)
            l_s = kg_s / rho
            return (f"Kapasite {_f(q, 1)} kW, sıcaklık farkı {_f(dt, 0)} K: debi {_f(l_s, 3)} L/s = {_f(l_s * 3.6, 2)} m3/h = {_f(l_s * 60, 1)} L/dk "
                    f"(özgül ısı {_f(cp, 3)} kJ/kgK, yoğunluk {_f(rho, 2)} kg/L). Pompa seçimi için boru basınç kaybını ayrıca hesapla. Ön hesaptır.")

        if islem == "isletme_maliyeti":
            qy = _n(p, "yillik_isi_kwh", "Yıllık ısı ihtiyacı", zorunlu=True, alt=1, ust=1e9)
            scop = _n(p, "scop", "Sezonluk COP", zorunlu=True, alt=1.0, ust=10)
            ef = _n(p, "elektrik_fiyati", "Elektrik fiyatı", zorunlu=True, alt=0, ust=1e6)
            elk = qy / scop
            maliyet = elk * ef
            s = f"Yıllık ısı {_f(qy, 0)} kWh, sezonluk COP {_f(scop, 2)}: elektrik {_f(elk, 0)} kWh, yıllık maliyet {_f(maliyet, 0)} (ısının kWh başına {_f(ef / scop, 3)})."
            yf = _n(p, "yakit_fiyati_kwh", "Yakıt fiyatı", alt=0, ust=1e6)
            if yf is not None:
                kv = _n(p, "kazan_verimi", "Kazan verimi", varsayilan=0.9, alt=0.3, ust=1.1)
                kazan = qy / kv * yf
                fark = kazan - maliyet
                s += f" Verimi {_f(kv, 2)} olan kazanla yıllık yakıt maliyeti {_f(kazan, 0)}; ısı pompasıyla yıllık fark {_f(abs(fark), 0)} " + ("tasarruf." if fark >= 0 else "daha pahalı.")
                ek = _n(p, "ek_yatirim", "Ek yatırım", alt=0, ust=1e12)
                if ek is not None and fark > 0:
                    s += f" Ek yatırım {_f(ek, 0)} için basit geri ödeme {_f(ek / fark, 1)} yıl."
                elif ek is not None:
                    s += " Yıllık tasarruf olmadığı için geri ödeme hesaplanamaz."
            return s + " Fiyatlar senin verdiğin değerlerdir; fiyat artışı, bakım ve teşvik hesaba katılmadı. Ön değerlendirmedir."

        return "Geçerli bir işlem belirlenemedi. İşlemler: kapasite, cop_tahmini, sezonluk_cop, tampon_tanki, su_debisi, isletme_maliyeti."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
