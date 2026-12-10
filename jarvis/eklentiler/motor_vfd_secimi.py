"""Elektrik motoru ve sürücü seçimi: güç, nominal ve yol verme akımı, VFD akımı, kablo gerilim düşümü (S044)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "motor_vfd_secimi",
    "description": (
        "Üç fazlı asenkron motor ve hız sürücü (VFD) ön seçimi. islem=guc: yük torku ve devrinden ya da doğrudan mil gücünden servis faktörüyle motor gücü ve standart kademe seçimi. "
        "islem=akim: motor gücünden nominal akım ve doğrudan yol, yıldız-üçgen, yumuşak yol verici için kalkış akımları. "
        "islem=surucu: motor nominal akımından sürücü (VFD) akım ve güç ön seçimi, aşırı yük payı ile. "
        "islem=kablo_dusumu: motor kablosunda gerilim düşümü, yüzde ve sınır kontrolü. "
        "Örnekler: '50 Nm 1450 devir motor gücü', '7,5 kW 400 V motor akımı ve yıldız üçgen kalkış', 'sürücü seçimi motor 14 A', '50 m 2,5 mm2 kablo gerilim düşümü'. "
        "Verim, güç faktörü, kalkış akım oranı, servis faktörü, kablo kesiti ve uzunluk sendendir, motor etiketinden ya da katalogdan alınmalıdır; verilmezse varsayılan alınır ve çıktıda yazar "
        "(gerilim 400 V, verim 0,9, güç faktörü 0,85, kalkış akım oranı 6, servis faktörü 1,15, sürücü payı 1,1, bakır 0,0225 ohm mm2/m, reaktans 0,08 ohm/km). "
        "Standart güç kademeleri verilmezse yaygın IEC kW serisi kullanılır, sen kendi listeni verebilirsin. "
        "Sonuç ön seçimdir; koruma, kablo akım taşıma kapasitesi, kısa devre ve yerel yönetmelikler ayrıca kontrol edilmelidir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["guc", "akim", "surucu", "kablo_dusumu"], "description": "Yapılacak hesap."},
            "tork_nm": {"type": "number", "description": "Yük torku, N m."},
            "devir": {"type": "number", "description": "Mil devri, dev/dk."},
            "mil_gucu_kw": {"type": "number", "description": "Yükün mil gücü, kW (tork ve devir yerine)."},
            "aktarma_verimi": {"type": "number", "description": "Aktarma (dişli, kayış) verimi, 0-1. Varsayılan 1."},
            "servis_faktoru": {"type": "number", "description": "Servis faktörü. Varsayılan 1,15."},
            "standart_guclar_kw": {"type": "array", "description": "Seçilecek standart motor güçleri, kW.", "items": {"type": "number"}},
            "guc_kw": {"type": "number", "description": "Motor nominal gücü, kW."},
            "gerilim_v": {"type": "number", "description": "Hat gerilimi, V. Varsayılan 400."},
            "verim": {"type": "number", "description": "Motor verimi, 0-1. Varsayılan 0,9."},
            "cos_phi": {"type": "number", "description": "Güç faktörü. Varsayılan 0,85."},
            "kalkis_orani": {"type": "number", "description": "Doğrudan kalkış akımı / nominal akım. Varsayılan 6."},
            "yumusak_yol_orani": {"type": "number", "description": "Yumuşak yol vericide akım sınırı, nominalin katı. Varsayılan 3."},
            "nominal_akim_a": {"type": "number", "description": "Motor etiket akımı, A (verilirse hesaplanmaz)."},
            "surucu_payi": {"type": "number", "description": "Sürücü akım payı (nominal akım çarpanı). Varsayılan 1,1."},
            "asiri_yuk_orani": {"type": "number", "description": "İstenen kısa süreli aşırı yük akımı, motor nominalinin katı (isteğe bağlı kontrol)."},
            "kesit_mm2": {"type": "number", "description": "Kablo kesiti, mm2."},
            "uzunluk_m": {"type": "number", "description": "Kablo uzunluğu, m."},
            "rezistivite": {"type": "number", "description": "İletken özdirenci, ohm mm2/m. Varsayılan 0,0225 (bakır)."},
            "reaktans_ohm_km": {"type": "number", "description": "Kablo reaktansı, ohm/km. Varsayılan 0,08."},
            "sinir_yuzde": {"type": "number", "description": "İzin verilen gerilim düşümü, yüzde. Varsayılan 3."},
        },
        "required": ["islem"],
    },
}

_IEC = [0.37, 0.55, 0.75, 1.1, 1.5, 2.2, 3, 4, 5.5, 7.5, 11, 15, 18.5, 22, 30, 37, 45, 55, 75, 90, 110, 132, 160, 200, 250, 315]


class _Hata(Exception):
    pass


def _n(p: dict, ad: str, etiket: str, *, zorunlu: bool = False, varsayilan=None, alt=None, ust=None):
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
    if (alt is not None and x <= alt) or (ust is not None and x > ust):
        raise _Hata(f"{etiket} {alt} değerinden büyük ve en çok {ust} olmalı; hesap yapılamadı.")
    return x


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _ortak(p: dict) -> tuple:
    u = _n(p, "gerilim_v", "Gerilim", varsayilan=400.0, alt=0, ust=1e5)
    eta = _n(p, "verim", "Verim", varsayilan=0.9, alt=0, ust=1.0)
    cos = _n(p, "cos_phi", "Güç faktörü", varsayilan=0.85, alt=0, ust=1.0)
    return u, eta, cos


def _nominal_akim(p: dict) -> tuple:
    u, eta, cos = _ortak(p)
    ia = _n(p, "nominal_akim_a", "Nominal akım", alt=0, ust=1e5)
    if ia is not None:
        return ia, f"etiket akımı {_f(ia, 2)} A"
    pk = _n(p, "guc_kw", "Motor gücü", zorunlu=True, alt=0, ust=1e5)
    i = pk * 1000.0 / (math.sqrt(3.0) * u * eta * cos)
    return i, f"{_f(pk, 2)} kW, {_f(u, 0)} V, verim {_f(eta, 2)}, cos phi {_f(cos, 2)}: nominal akım {_f(i, 2)} A"


def _guc(p: dict) -> str:
    pm = _n(p, "mil_gucu_kw", "Mil gücü", alt=0, ust=1e5)
    if pm is None:
        t = _n(p, "tork_nm", "Tork", zorunlu=True, alt=0, ust=1e7)
        n = _n(p, "devir", "Devir", zorunlu=True, alt=0, ust=1e6)
        pm = t * n / 9550.0
        ac = f"Tork {_f(t, 1)} N m, devir {_f(n, 0)} dev/dk: mil gücü {_f(pm, 3)} kW. "
    else:
        ac = f"Mil gücü {_f(pm, 3)} kW. "
    eta = _n(p, "aktarma_verimi", "Aktarma verimi", varsayilan=1.0, alt=0, ust=1.0)
    sf = _n(p, "servis_faktoru", "Servis faktörü", varsayilan=1.15, alt=0, ust=5)
    gerek = pm / eta * sf
    ser = p.get("standart_guclar_kw")
    ozel = isinstance(ser, list) and len(ser) > 0
    if ozel:
        try:
            liste = sorted(float(x) for x in ser)
        except (TypeError, ValueError):
            raise _Hata("Standart güç listesi sayılardan oluşmalı; hesap yapılamadı.")
    else:
        liste = _IEC
    secilen = next((x for x in liste if x >= gerek - 1e-9), None)
    s = ac + f"Aktarma verimi {_f(eta, 2)}, servis faktörü {_f(sf, 2)}: gerekli motor gücü {_f(gerek, 3)} kW. "
    if secilen is None:
        s += f"Listedeki en büyük güç {_f(liste[-1], 2)} kW yetmiyor; daha büyük motor ya da çoklu sürücü gerekir. "
    else:
        s += f"Seçilen standart kademe {_f(secilen, 2)} kW ({'verilen liste' if ozel else 'yaygın IEC serisi'}). "
    return s + "Kalkış torku, atalet ve görev çevrimi (sık kalkış) ayrıca kontrol edilmelidir. Ön hesaptır."


def _akim(p: dict) -> str:
    i, ac = _nominal_akim(p)
    k = _n(p, "kalkis_orani", "Kalkış akım oranı", varsayilan=6.0, alt=0, ust=20)
    ky = _n(p, "yumusak_yol_orani", "Yumuşak yol akım sınırı", varsayilan=3.0, alt=0, ust=20)
    return (f"{ac}. Kalkış akımı oranı {_f(k, 1)}: doğrudan yol {_f(i * k, 1)} A, yıldız-üçgen {_f(i * k / 3.0, 1)} A (hat akımı üçte bir, kalkış torku da üçte bir), "
            f"yumuşak yol verici sınırı {_f(ky, 1)} katı: {_f(i * ky, 1)} A. Yıldız-üçgen yalnızca motor üçgen bağlantıda o şebeke gerilimine uygunsa kullanılabilir ve geçişte ikinci bir akım darbesi olur. "
            "Koruma ve kablo seçimi için nominal akıma ayrıca marj eklenir. Ön hesaptır.")


def _surucu(p: dict) -> str:
    i, ac = _nominal_akim(p)
    pay = _n(p, "surucu_payi", "Sürücü payı", varsayilan=1.1, alt=0, ust=5)
    gerek = i * pay
    s = f"{ac}. Sürücü payı {_f(pay, 2)}: sürücünün sürekli çıkış akımı en az {_f(gerek, 2)} A olmalı. "
    ao = _n(p, "asiri_yuk_orani", "Aşırı yük oranı", alt=0, ust=10)
    if ao is not None:
        s += f"Kısa süreli {_f(ao, 2)} katı aşırı yük için sürücü aşırı yük akımı en az {_f(i * ao, 2)} A olmalı (süre ve oran katalogdan kontrol edilir). "
    u, eta, cos = _ortak(p)
    kva = math.sqrt(3.0) * u * gerek / 1000.0
    return s + (f"Bu akımda sürücü çıkış görünür gücü yaklaşık {_f(kva, 2)} kVA. Sürücüyü kW yerine akımla seç; "
                "çıkış kablosu uzunluğu, anahtarlama frekansı, ortam sıcaklığı ve rakım azaltması ile fren direnci ihtiyacı katalogdan kontrol edilmelidir. Ön hesaptır.")


def _kablo(p: dict) -> str:
    i, ac = _nominal_akim(p)
    u, eta, cos = _ortak(p)
    S = _n(p, "kesit_mm2", "Kesit", zorunlu=True, alt=0, ust=1e4)
    L = _n(p, "uzunluk_m", "Uzunluk", zorunlu=True, alt=0, ust=1e6)
    rho = _n(p, "rezistivite", "Özdirenç", varsayilan=0.0225, alt=0, ust=1.0)
    x = _n(p, "reaktans_ohm_km", "Reaktans", varsayilan=0.08, alt=-1, ust=10)
    lim = _n(p, "sinir_yuzde", "Gerilim düşümü sınırı", varsayilan=3.0, alt=0, ust=100)
    r = rho / S
    xm = x / 1000.0
    sin = math.sqrt(max(0.0, 1.0 - cos * cos))
    du = math.sqrt(3.0) * i * L * (r * cos + xm * sin)
    yz = du / u * 100.0
    s = (f"{ac}. Kablo {_f(S, 2)} mm2, {_f(L, 1)} m, özdirenç {_f(rho, 4)} ohm mm2/m, reaktans {_f(x, 3)} ohm/km: gerilim düşümü {_f(du, 2)} V, yüzde {_f(yz, 2)}. ")
    s += (f"Sınır yüzde {_f(lim, 1)} aşılıyor, kesiti büyüt ya da uzunluğu azalt. " if yz > lim else f"Sınır yüzde {_f(lim, 1)} içinde. ")
    return s + "Bu yalnızca nominal akımda gerilim düşümüdür; kalkış anındaki düşüm, kablonun akım taşıma kapasitesi ve kısa devre dayanımı ayrıca kontrol edilmelidir. Ön hesaptır."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"guc": _guc, "akim": _akim, "surucu": _surucu, "kablo_dusumu": _kablo}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: guc, akim, surucu, kablo_dusumu."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
