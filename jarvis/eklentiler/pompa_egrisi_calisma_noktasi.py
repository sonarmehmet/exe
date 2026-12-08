"""Pompa ön hesapları: sistem eğrisi, pompa eğrisi ile çalışma noktası, paralel ve seri bağlantı, pompa gücü (S025)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "pompa_egrisi_calisma_noktasi",
    "description": (
        "Pompa ve sistem eğrisi hesapları. islem=sistem_egrisi: statik yükseklik ve bilinen bir nokta kaybından H = Hs + k Q2 eğrisini kurar, istenen debilerde yük verir. "
        "islem=calisma_noktasi: pompa eğrisi noktaları ile sistem eğrisinin kesişimi; adet ve baglanti (tek, paralel, seri) ile aynı pompalardan oluşan grup için. "
        "islem=pompa_gucu: debi, manometrik yük ve verimden hidrolik, mil ve elektrik gücü. "
        "Örnekler: 'pompa eğrisi ile sistem eğrisinin çalışma noktası', 'iki pompa paralel çalışırsa debi ne olur', '20 m3/h 30 mSS pompa kaç kW'. "
        "Pompa eğrisi ve verim üretici kataloğundan, statik yük ve kayıp noktası projeden sen verirsin. Sıvı yoğunluğu varsayılan 1000 kg/m3. "
        "Sonuç ön seçimdir; NPSH, kavitasyon ve motor seçimi ayrıca kontrol edilmelidir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["sistem_egrisi", "calisma_noktasi", "pompa_gucu"], "description": "Yapılacak hesap."},
            "statik_yuk_m": {"type": "number", "description": "Statik yük (kot farkı ve sabit basınç) mSS. Varsayılan 0."},
            "sistem_debi_m3h": {"type": "number", "description": "Sistem kaybı bilinen nokta debisi m3/h."},
            "sistem_kayip_m": {"type": "number", "description": "O debide dinamik kayıp mSS (statik yük hariç)."},
            "debiler_m3h": {"type": "array", "items": {"type": "number"}, "description": "Sistem eğrisinin hesaplanacağı debiler m3/h."},
            "pompa_egrisi": {"type": "array", "items": {"type": "object", "properties": {"debi_m3h": {"type": "number"}, "yuk_m": {"type": "number"}, "verim": {"type": "number"}}}, "description": "Tek pompanın eğri noktaları (katalogdan), en az 2 nokta, verim 0-1 isteğe bağlı."},
            "adet": {"type": "integer", "description": "Aynı pompadan adet 1-8. Varsayılan 1."},
            "baglanti": {"type": "string", "enum": ["tek", "paralel", "seri"], "description": "Bağlantı biçimi. Varsayılan tek."},
            "debi_m3h": {"type": "number", "description": "Debi m3/h (güç için)."},
            "yuk_m": {"type": "number", "description": "Manometrik yük mSS (güç için)."},
            "verim": {"type": "number", "description": "Pompa toplam verimi 0,1-0,9."},
            "motor_verimi": {"type": "number", "description": "Motor verimi 0,3-1 (isteğe bağlı)."},
            "yogunluk_kg_m3": {"type": "number", "description": "Sıvı yoğunluğu kg/m3. Varsayılan 1000."},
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


def _sistem(p):
    hs = _n(p, "statik_yuk_m", "Statik yük", varsayilan=0.0, alt=0, ust=2000)
    q = _n(p, "sistem_debi_m3h", "Sistem debisi", zorunlu=True, alt=0.01, ust=1e6)
    h = _n(p, "sistem_kayip_m", "Sistem kaybı", zorunlu=True, alt=0, ust=2000)
    return hs, h / (q * q), q, h


def _egri(p):
    e = p.get("pompa_egrisi")
    if not isinstance(e, list) or len(e) < 2:
        raise _Hata("Pompa eğrisi için en az 2 nokta gerekli; hesap yapılamadı.")
    pts = []
    for s in e:
        try:
            ver = s.get("verim")
            pts.append((float(str(s["debi_m3h"]).replace(",", ".")), float(str(s["yuk_m"]).replace(",", ".")),
                        None if ver is None else float(str(ver).replace(",", "."))))
        except (KeyError, TypeError, ValueError, AttributeError):
            raise _Hata("Pompa eğrisi noktaları debi_m3h ve yuk_m sayılarını içermeli; hesap yapılamadı.")
    pts.sort()
    return pts


def _kesisim(egri, k, statik):
    f = lambda x, y: y - (statik + k * x * x)
    for (x1, y1), (x2, y2) in zip(egri, egri[1:]):
        a, b = f(x1, y1), f(x2, y2)
        if a == 0:
            return x1, y1
        if a * b < 0:
            lo, hi = 0.0, 1.0
            for _ in range(80):
                t = (lo + hi) / 2
                if f(x1, y1) * f(x1 + (x2 - x1) * t, y1 + (y2 - y1) * t) <= 0:
                    hi = t
                else:
                    lo = t
            t = (lo + hi) / 2
            return x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
        if b == 0:
            return x2, y2
    return None


def _interp(pts, x):
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if x1 <= x <= x2:
            return y1 + (y2 - y1) * (x - x1) / (x2 - x1) if x2 != x1 else y1
    return None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = _params(parameters)
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "sistem_egrisi":
            hs, k, q0, h0 = _sistem(p)
            qs = p.get("debiler_m3h")
            if not isinstance(qs, list) or not qs:
                qs = [q0 * 0.5, q0, q0 * 1.5]
            parca = []
            for q in qs:
                q = float(str(q).replace(",", "."))
                parca.append(f"{_f(q, 1)} m3/h için {_f(hs + k * q * q, 1)} mSS")
            return (f"Sistem eğrisi H = {_f(hs, 1)} + {k:.3e} x Q2 (Q m3/h, H mSS; {_f(q0, 1)} m3/h noktasında {_f(h0, 1)} mSS dinamik kayıp). "
                    + "; ".join(parca) + ". Kayıp debinin karesiyle arttığı varsayıldı (tam türbülans). Ön hesaptır.")

        if islem == "calisma_noktasi":
            hs, k, q0, h0 = _sistem(p)
            pts = _egri(p)
            n = int(_n(p, "adet", "Adet", varsayilan=1, alt=1, ust=8))
            bag = str(p.get("baglanti") or "tek").strip().lower()
            if bag not in ("tek", "paralel", "seri"):
                raise _Hata("Bağlantı tek, paralel ya da seri olmalı; hesap yapılamadı.")
            if n == 1:
                bag = "tek"
            grup = [(q * n, h) if bag == "paralel" else (q, h * n) if bag == "seri" else (q, h) for q, h, _v in pts]
            r = _kesisim(grup, k, hs)
            if r is None:
                return "Pompa eğrisi ile sistem eğrisi verilen aralıkta kesişmiyor; pompa ya da eğri aralığı uygun değil."
            q, h = r
            s = (f"{n} pompa, bağlantı {bag}: çalışma noktası yaklaşık {_f(q, 2)} m3/h ve {_f(h, 1)} mSS "
                 f"(sistem H = {_f(hs, 1)} + {k:.3e} Q2).")
            if bag == "paralel":
                qp = q / n
                s += f" Her pompa {_f(qp, 2)} m3/h verir."
                tek = _kesisim([(a, b) for a, b, _v in pts], k, hs)
                if tek:
                    s += f" Tek pompa aynı sistemde {_f(tek[0], 2)} m3/h verirdi; paralel kazanç {_f(q / tek[0], 2)} kat."
                qh = qp
            elif bag == "seri":
                qh = q
                s += f" Her pompa {_f(h / n, 1)} mSS verir."
            else:
                qh = q
            vp = [(a, v) for a, _b, v in pts if v is not None]
            if len(vp) >= 2:
                ev = _interp(vp, qh)
                if ev is not None:
                    s += f" Bu noktada pompa verimi yaklaşık {_f(ev, 2)} (katalog noktalarından ara değer)."
            return s + " Eğri noktaları arası doğrusal ara değerleme yapıldı; NPSH ve izin verilen çalışma aralığını katalogdan kontrol et. Ön hesaptır."

        if islem == "pompa_gucu":
            q = _n(p, "debi_m3h", "Debi", zorunlu=True, alt=0.01, ust=1e6)
            h = _n(p, "yuk_m", "Manometrik yük", zorunlu=True, alt=0.1, ust=2000)
            eta = _n(p, "verim", "Pompa verimi", zorunlu=True, alt=0.1, ust=0.9)
            rho = _n(p, "yogunluk_kg_m3", "Yoğunluk", varsayilan=1000.0, alt=500, ust=2000)
            hid = rho * 9.81 * (q / 3600.0) * h / 1000.0
            mil = hid / eta
            s = f"{_f(q, 1)} m3/h, {_f(h, 1)} mSS: hidrolik güç {_f(hid, 3)} kW, verim {_f(eta, 2)} ile mil gücü {_f(mil, 3)} kW"
            em = _n(p, "motor_verimi", "Motor verimi", alt=0.3, ust=1)
            if em:
                s += f", motor verimi {_f(em, 2)} ile elektrik gücü {_f(mil / em, 3)} kW"
            return s + f". Yoğunluk {_f(rho, 0)} kg/m3. Motor seçiminde yedek pay bırak. Ön hesaptır."

        return "Geçerli bir işlem belirlenemedi. İşlemler: sistem_egrisi, calisma_noktasi, pompa_gucu."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
