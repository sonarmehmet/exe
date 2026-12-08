"""Buhar ön hesapları (buhar tablosu değerleri kullanıcıdan): yaş ve kızgın buhar entalpisi, buhar ısı yükü, flaş buhar, kazan verimi (S027)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "buhar_termodinamik_tablo",
    "description": (
        "Buhar ve kazan ön hesapları. Doymuş buhar özellikleri (hf, hfg, hg, doyma sıcaklığı) buhar tablosundan senin verdiğin değerlerdir, ben tablo uydurmam. "
        "islem=entalpi: kuruluk derecesi x ile yaş buhar entalpisi h = hf + x hfg; kızgın buhar için h = hg + cp (T - Tdoyma). "
        "islem=isi_yuku: buhar debisi ve giriş-çıkış entalpisinden ısıl güç kW. "
        "islem=flas: yüksek basınçlı yoğuşmuş suyun düşük basınca düşünce oluşturduğu flaş buhar oranı. "
        "islem=kazan_verimi: direkt yöntem (buhar ısı çıkışı / yakıt ısı girişi) ya da dolaylı yöntem (100 eksi kayıplar). "
        "Örnekler: 'x 0,9 kuruluk entalpisi', '5 ton/saat buhar için ısı yükü', 'flaş buhar yüzdesi', 'kazan verimi direkt yöntem'. "
        "Entalpi birimi kJ/kg, debi kg/s ya da kg/h ya da ton/h. Yakıt alt ısıl değeri ve kayıp yüzdeleri sen verirsin. Sonuç ön hesaptır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["entalpi", "isi_yuku", "flas", "kazan_verimi"], "description": "Yapılacak hesap."},
            "hf_kj_kg": {"type": "number", "description": "Doymuş sıvı entalpisi hf kJ/kg (buhar tablosundan)."},
            "hfg_kj_kg": {"type": "number", "description": "Buharlaşma entalpisi hfg kJ/kg (tablodan)."},
            "hg_kj_kg": {"type": "number", "description": "Doymuş buhar entalpisi hg kJ/kg (tablodan; hf + hfg de verilebilir)."},
            "kuruluk": {"type": "number", "description": "Kuruluk derecesi x, 0-1."},
            "kizgin_c": {"type": "number", "description": "Kızgın buhar sıcaklığı °C."},
            "doyma_c": {"type": "number", "description": "Doyma sıcaklığı °C (tablodan)."},
            "cp_buhar": {"type": "number", "description": "Kızgın buharın ortalama özgül ısısı kJ/kgK (tablodan ya da yaklaşık; kabaca 2-2,3)."},
            "debi": {"type": "number", "description": "Buhar ya da akışkan debisi."},
            "debi_birimi": {"type": "string", "enum": ["kg_s", "kg_h", "ton_h"], "description": "Debi birimi. Varsayılan kg_h."},
            "h_cikis_kj_kg": {"type": "number", "description": "Buharın entalpisi kJ/kg."},
            "h_giris_kj_kg": {"type": "number", "description": "Besleme suyu ya da giriş entalpisi kJ/kg."},
            "hf_yuksek_kj_kg": {"type": "number", "description": "Flaş için yüksek basınçtaki doymuş sıvı hf kJ/kg."},
            "hf_dusuk_kj_kg": {"type": "number", "description": "Flaş basıncındaki doymuş sıvı hf kJ/kg."},
            "hfg_dusuk_kj_kg": {"type": "number", "description": "Flaş basıncındaki hfg kJ/kg."},
            "yakit_debisi": {"type": "number", "description": "Yakıt debisi (birimi yakit_birimi)."},
            "yakit_birimi": {"type": "string", "enum": ["kg_h", "m3_h"], "description": "Yakıt debisi birimi."},
            "alt_isil_deger_kj": {"type": "number", "description": "Yakıt alt ısıl değeri kJ/kg ya da kJ/m3 (yakıt birimine uygun)."},
            "kayiplar_yuzde": {"type": "array", "items": {"type": "number"}, "description": "Dolaylı yöntem için kayıp yüzdeleri (baca gazı, yanmamış, ışınım, blöf vb.)."},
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


def _kgs(p, ad="debi"):
    d = _n(p, ad, "Debi", zorunlu=True, alt=1e-9, ust=1e9)
    b = str(p.get("debi_birimi") or "kg_h").strip().lower()
    if b == "kg_s":
        return d
    if b == "kg_h":
        return d / 3600.0
    if b == "ton_h":
        return d * 1000.0 / 3600.0
    raise _Hata("Debi birimi kg_s, kg_h ya da ton_h olmalı; hesap yapılamadı.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = _params(parameters)
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "entalpi":
            hf = _n(p, "hf_kj_kg", "hf", zorunlu=True, alt=0, ust=3000)
            hfg = _n(p, "hfg_kj_kg", "hfg", alt=0, ust=3000)
            hg = _n(p, "hg_kj_kg", "hg", alt=0, ust=4000)
            if hfg is None and hg is not None:
                hfg = hg - hf
            if hfg is None:
                raise _Hata("hfg ya da hg değeri gerekli; hesap yapılamadı.")
            if hg is None:
                hg = hf + hfg
            tk = _n(p, "kizgin_c", "Kızgın buhar sıcaklığı", alt=0, ust=1500)
            if tk is not None:
                ts = _n(p, "doyma_c", "Doyma sıcaklığı", zorunlu=True, alt=0, ust=400)
                cp = _n(p, "cp_buhar", "Kızgın buhar cp", zorunlu=True, alt=1, ust=5)
                if tk <= ts:
                    raise _Hata("Kızgın buhar sıcaklığı doyma sıcaklığından yüksek olmalı; hesap yapılamadı.")
                h = hg + cp * (tk - ts)
                return (f"Kızgın buhar: hg {_f(hg, 1)} kJ/kg, {_f(tk - ts, 1)} K kızgınlık, cp {_f(cp, 2)}: entalpi yaklaşık {_f(h, 1)} kJ/kg. "
                        "Sabit cp kabulü yaklaşıktır; kesin değer için kızgın buhar tablosunu kullan. Ön hesaptır.")
            x = _n(p, "kuruluk", "Kuruluk derecesi", zorunlu=True, alt=0, ust=1)
            h = hf + x * hfg
            return (f"hf {_f(hf, 1)}, hfg {_f(hfg, 1)} kJ/kg, kuruluk {_f(x, 2)}: yaş buhar entalpisi {_f(h, 1)} kJ/kg (doymuş buhar hg {_f(hg, 1)}). "
                    "Tablo değerleri senin verdiğin değerlerdir. Ön hesaptır.")

        if islem == "isi_yuku":
            m = _kgs(p)
            h2 = _n(p, "h_cikis_kj_kg", "Çıkış entalpisi", zorunlu=True, alt=0, ust=5000)
            h1 = _n(p, "h_giris_kj_kg", "Giriş entalpisi", zorunlu=True, alt=0, ust=5000)
            if h2 <= h1:
                raise _Hata("Çıkış entalpisi giriş entalpisinden büyük olmalı; hesap yapılamadı.")
            q = m * (h2 - h1)
            return (f"Debi {_f(m, 4)} kg/s ({_f(m * 3600, 0)} kg/h), entalpi farkı {_f(h2 - h1, 1)} kJ/kg: ısıl güç {_f(q, 1)} kW ({_f(q * 3.6, 0)} MJ/h). "
                    "Boru ve blöf kayıpları ayrıca eklenir. Ön hesaptır.")

        if islem == "flas":
            hy = _n(p, "hf_yuksek_kj_kg", "Yüksek basınç hf", zorunlu=True, alt=0, ust=3000)
            hd = _n(p, "hf_dusuk_kj_kg", "Düşük basınç hf", zorunlu=True, alt=0, ust=3000)
            hfg = _n(p, "hfg_dusuk_kj_kg", "Düşük basınç hfg", zorunlu=True, alt=1, ust=3000)
            if hy <= hd:
                raise _Hata("Yüksek basınçtaki hf, düşük basınçtakinden büyük olmalı; hesap yapılamadı.")
            x = (hy - hd) / hfg
            s = f"Flaş buhar oranı yüzde {_f(x * 100, 2)} ((hf yüksek - hf düşük) / hfg düşük)."
            if p.get("debi") is not None:
                m = _kgs(p)
                s += f" Yoğuşma suyu {_f(m * 3600, 1)} kg/h için flaş buhar {_f(m * 3600 * x, 1)} kg/h."
            return s + " Ön hesaptır."

        if islem == "kazan_verimi":
            kay = p.get("kayiplar_yuzde")
            if isinstance(kay, list) and kay:
                try:
                    top = sum(float(str(k).replace(",", ".")) for k in kay)
                except (TypeError, ValueError):
                    raise _Hata("Kayıplar sayı listesi olmalı; hesap yapılamadı.")
                if top < 0 or top >= 100:
                    raise _Hata("Kayıpların toplamı 0 ile 100 arasında olmalı; hesap yapılamadı.")
                return f"Dolaylı yöntem: kayıplar toplamı yüzde {_f(top, 2)}, kazan verimi yüzde {_f(100 - top, 2)}. Kayıp yüzdeleri senin verdiğin değerlerdir. Ön hesaptır."
            m = _kgs(p)
            h2 = _n(p, "h_cikis_kj_kg", "Buhar entalpisi", zorunlu=True, alt=0, ust=5000)
            h1 = _n(p, "h_giris_kj_kg", "Besleme suyu entalpisi", zorunlu=True, alt=0, ust=5000)
            fy = _n(p, "yakit_debisi", "Yakıt debisi", zorunlu=True, alt=1e-6, ust=1e9)
            hu = _n(p, "alt_isil_deger_kj", "Alt ısıl değer", zorunlu=True, alt=1, ust=1e6)
            cikti = m * (h2 - h1)
            girdi = fy / 3600.0 * hu
            eta = cikti / girdi
            s = f"Direkt yöntem: buhar ısı çıkışı {_f(cikti, 1)} kW, yakıt ısı girişi {_f(girdi, 1)} kW, kazan verimi yüzde {_f(eta * 100, 1)}."
            if eta > 1:
                s += " Verim yüzde 100'ü aşıyor, debi, entalpi ya da ısıl değer birimlerini kontrol et."
            return s + " Direkt yöntemde ölçüm hatası büyüktür, blöf ve kuruluk dikkate alınmadı. Ön hesaptır."

        return "Geçerli bir işlem belirlenemedi. İşlemler: entalpi, isi_yuku, flas, kazan_verimi."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
