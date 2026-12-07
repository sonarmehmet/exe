"""Klima ve havalandırma ön hesapları: psikrometri, taze hava, besleme havası, soğutma yükü, karışım, kapasite seçimi (S010)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "klima_havalandirma_hesabi",
    "description": (
        "Klima ve havalandırma ön hesapları. islem=psikrometri: kuru termometre ve bağıl nemden mutlak nem, entalpi, çiğlenme ve yaş termometre. "
        "islem=taze_hava: kişi ve alan başına taze hava debisi. islem=hava_degisimi: hava değişim sayısı ile debi arası dönüşüm. "
        "islem=besleme_havasi: duyulur yükten besleme havası debisi. islem=sogutma_yuku: bileşenlerin toplamından soğutma yükü (kW, TR, BTU/h). "
        "islem=karisim: iki hava akımının karışım durumu. islem=kapasite_secimi: yükten standart split/VRF kapasitesi. "
        "Örnekler: '24 derece yüzde 50 nemde çiğlenme noktası', '5 kW duyulur yük için kaç m3/h hava', 'bu salonun soğutma yükü', 'kaç BTU klima alayım'. "
        "Kişi başı taze hava, kişi ısıları ve duvar-cam yükleri standarttan gelir, sen ver; uydurmam. Sonuç ön boyutlandırmadır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["psikrometri", "taze_hava", "hava_degisimi", "besleme_havasi", "sogutma_yuku", "karisim", "kapasite_secimi"], "description": "Yapılacak hesap."},
            "kuru_c": {"type": "number", "description": "Kuru termometre sıcaklığı °C."},
            "nem_yuzde": {"type": "number", "description": "Bağıl nem yüzde."},
            "rakim_m": {"type": "number", "description": "Rakım metre. Varsayılan 0."},
            "kisi_sayisi": {"type": "number", "description": "Kişi sayısı."},
            "kisi_basi_ls": {"type": "number", "description": "Kişi başına taze hava L/s (standarttan)."},
            "alan_m2": {"type": "number", "description": "Zemin alanı m2."},
            "alan_basi_ls_m2": {"type": "number", "description": "Alan başına taze hava L/s·m2 (standarttan)."},
            "hacim_m3": {"type": "number", "description": "Oda hacmi m3."},
            "hava_degisimi_1_h": {"type": "number", "description": "Saatte hava değişim sayısı."},
            "debi_m3h": {"type": "number", "description": "Hava debisi m3/h."},
            "duyulur_yuk_w": {"type": "number", "description": "Duyulur ısı yükü watt."},
            "oda_c": {"type": "number", "description": "Oda sıcaklığı °C."},
            "besleme_c": {"type": "number", "description": "Besleme havası sıcaklığı °C."},
            "kisi_duyulur_w": {"type": "number", "description": "Kişi başı duyulur ısı W (faaliyete göre kaynaktan)."},
            "kisi_gizli_w": {"type": "number", "description": "Kişi başı gizli ısı W."},
            "aydinlatma_w": {"type": "number", "description": "Aydınlatma gücü W."},
            "cihaz_w": {"type": "number", "description": "Cihaz ısı kazancı W."},
            "kabuk_w": {"type": "number", "description": "Duvar, cam, çatı ısı kazancı W (ayrı hesaplanmış)."},
            "taze_hava_m3h": {"type": "number", "description": "Taze hava debisi m3/h (soğutma yüküne dahil edilir)."},
            "dis_c": {"type": "number", "description": "Dış hava kuru sıcaklığı °C."},
            "dis_nem_yuzde": {"type": "number", "description": "Dış hava bağıl nemi yüzde."},
            "oda_nem_yuzde": {"type": "number", "description": "Oda bağıl nemi yüzde."},
            "guvenlik_yuzde": {"type": "number", "description": "Güvenlik payı yüzde (varsayılan 0, sonuçta ayrıca 10 örneği verilir)."},
            "kuru1_c": {"type": "number", "description": "Karışım: 1. akım kuru sıcaklık °C."},
            "nem1_yuzde": {"type": "number", "description": "Karışım: 1. akım bağıl nem yüzde."},
            "debi1_m3h": {"type": "number", "description": "Karışım: 1. akım debisi m3/h."},
            "kuru2_c": {"type": "number", "description": "Karışım: 2. akım kuru sıcaklık °C."},
            "nem2_yuzde": {"type": "number", "description": "Karışım: 2. akım bağıl nem yüzde."},
            "debi2_m3h": {"type": "number", "description": "Karışım: 2. akım debisi m3/h."},
            "yuk_kw": {"type": "number", "description": "Soğutma yükü kW (kapasite seçimi)."},
            "es_zamanlilik_yuzde": {"type": "number", "description": "Eş zamanlılık yüzde. Varsayılan 100."},
        },
        "required": ["islem"],
    },
}

RHO = 1.2  # kg/m3, hava yoğunluğu varsayımı
CP = 1006.0  # J/kgK
HFG = 2501000.0  # J/kg
TR_KW = 3.517
BTU_W = 0.29307107
BTU_SERISI = [9000, 12000, 18000, 24000, 30000, 36000, 48000, 60000]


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


# ---- psikrometri (Magnus yaklaşımı; ASHRAE hâl denklemleri) ---------------------------------------
def psat(t: float) -> float:
    """Doymuş buhar basıncı Pa (Alduchov-Eskridge Magnus katsayıları, -40..60 °C arası güvenilir)."""
    return 610.94 * math.exp(17.625 * t / (t + 243.04))


def basinc(rakim: float) -> float:
    return 101325.0 * (1 - 2.25577e-5 * rakim) ** 5.25588


def mutlak_nem(t: float, rh: float, p: float) -> float:
    pv = rh / 100.0 * psat(t)
    return 0.62198 * pv / (p - pv)


def entalpi(t: float, w: float) -> float:
    """kJ/kg kuru hava."""
    return 1.006 * t + w * (2501.0 + 1.86 * t)


def cigleme(t: float, rh: float) -> float:
    pv = rh / 100.0 * psat(t)
    x = math.log(pv / 610.94)
    return 243.04 * x / (17.625 - x)


def yas_termometre(t: float, w: float, p: float) -> float:
    def w_of(tw: float) -> float:
        ws = 0.62198 * psat(tw) / (p - psat(tw))
        return ((2501.0 - 2.326 * tw) * ws - 1.006 * (t - tw)) / (2501.0 + 1.86 * t - 4.186 * tw)

    lo, hi = -40.0, t
    for _ in range(80):
        mid = (lo + hi) / 2
        if w_of(mid) > w:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def _hal(p: dict, t_ad: str, rh_ad: str, etiket: str) -> tuple[float, float, float]:
    t = _n(p, t_ad, f"{etiket} kuru sıcaklık", zorunlu=True, alt=-40, ust=60)
    rh = _n(p, rh_ad, f"{etiket} bağıl nem", zorunlu=True, alt=1, ust=100)
    return t, rh, mutlak_nem(t, rh, basinc(_n(p, "rakim_m", "Rakım", varsayilan=0.0, alt=-400, ust=5000)))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "psikrometri":
            t = _n(p, "kuru_c", "Kuru termometre", zorunlu=True, alt=-40, ust=60)
            rh = _n(p, "nem_yuzde", "Bağıl nem", zorunlu=True, alt=1, ust=100)
            z = _n(p, "rakim_m", "Rakım", varsayilan=0.0, alt=-400, ust=5000)
            pa = basinc(z)
            w = mutlak_nem(t, rh, pa)
            return (
                f"{_f(t, 1)} °C, yüzde {_f(rh, 0)} bağıl nem, rakım {_f(z, 0)} m (basınç {_f(pa / 1000, 1)} kPa): mutlak nem {_f(w * 1000, 2)} g/kg kuru hava, "
                f"entalpi {_f(entalpi(t, w), 1)} kJ/kg, çiğlenme noktası {_f(cigleme(t, rh), 1)} °C, yaş termometre {_f(yas_termometre(t, w, pa), 1)} °C, "
                f"doymuş buhar basıncı {_f(psat(t), 0)} Pa. Magnus yaklaşımıdır, ön hesaptır."
            )
        if islem == "taze_hava":
            kisi, kb = _n(p, "kisi_sayisi", "Kişi sayısı", alt=0, ust=100000), _n(p, "kisi_basi_ls", "Kişi başı taze hava", alt=0, ust=1000)
            alan, ab = _n(p, "alan_m2", "Alan", alt=0, ust=10000000), _n(p, "alan_basi_ls_m2", "Alan başı taze hava", alt=0, ust=100)
            parca, toplam = [], 0.0
            if kisi is not None and kb is not None:
                v = kisi * kb
                toplam += v
                parca.append(f"kişi bileşeni {_f(kisi, 0)} x {_f(kb)} = {_f(v, 1)} L/s")
            if alan is not None and ab is not None:
                v = alan * ab
                toplam += v
                parca.append(f"alan bileşeni {_f(alan, 1)} x {_f(ab, 3)} = {_f(v, 1)} L/s")
            if not parca:
                raise _Hata("Kişi sayısı ile kişi başı değer ya da alan ile alan başı değer gerekli; hesap yapılamadı.")
            return "Taze hava: " + ", ".join(parca) + f". Toplam {_f(toplam, 1)} L/s = {_f(toplam * 3.6, 0)} m3/h. Birim değerler verdiğin standart değerleridir; hangi standart ve sınıfa göre olduğunu doğrula. Ön boyutlandırmadır."
        if islem == "hava_degisimi":
            v = _n(p, "hacim_m3", "Oda hacmi", zorunlu=True, alt=0.1, ust=10000000)
            ach = _n(p, "hava_degisimi_1_h", "Hava değişimi", alt=0, ust=1000)
            q = _n(p, "debi_m3h", "Debi", alt=0, ust=100000000)
            if ach is not None:
                return f"{_f(v, 1)} m3 hacim, saatte {_f(ach, 1)} değişim: {_f(v * ach, 0)} m3/h = {_f(v * ach / 3.6, 1)} L/s."
            if q is not None:
                return f"{_f(v, 1)} m3 hacim, {_f(q, 0)} m3/h debi: saatte {_f(q / v, 2)} hava değişimi."
            raise _Hata("Hava değişimi sayısı ya da debi gerekli; hesap yapılamadı.")
        if islem == "besleme_havasi":
            q = _n(p, "duyulur_yuk_w", "Duyulur yük", zorunlu=True, alt=1, ust=100000000)
            to = _n(p, "oda_c", "Oda sıcaklığı", zorunlu=True, alt=-20, ust=60)
            ts = _n(p, "besleme_c", "Besleme sıcaklığı", zorunlu=True, alt=-20, ust=60)
            dt = abs(to - ts)
            if dt < 1:
                raise _Hata("Oda ve besleme sıcaklığı farkı en az 1 °C olmalı; hesap yapılamadı.")
            v = q / (RHO * CP * dt)
            return (
                f"Duyulur yük {_f(q, 0)} W, oda {_f(to, 1)} °C, besleme {_f(ts, 1)} °C (fark {_f(dt, 1)} K): besleme havası {_f(v * 3600, 0)} m3/h = {_f(v * 1000, 0)} L/s "
                f"(yoğunluk {_f(RHO, 1)} kg/m3, özgül ısı {_f(CP, 0)} J/kgK varsayımı). Ön boyutlandırmadır."
            )
        if islem == "sogutma_yuku":
            kisi = _n(p, "kisi_sayisi", "Kişi sayısı", varsayilan=0.0, alt=0, ust=100000)
            ks, kg = _n(p, "kisi_duyulur_w", "Kişi duyulur ısı", varsayilan=0.0, alt=0, ust=1000), _n(p, "kisi_gizli_w", "Kişi gizli ısı", varsayilan=0.0, alt=0, ust=1000)
            isik, cihaz, kabuk = _n(p, "aydinlatma_w", "Aydınlatma", varsayilan=0.0, alt=0, ust=1e9), _n(p, "cihaz_w", "Cihaz", varsayilan=0.0, alt=0, ust=1e9), _n(p, "kabuk_w", "Kabuk", varsayilan=0.0, alt=0, ust=1e9)
            duy = kisi * ks + isik + cihaz + kabuk
            giz = kisi * kg
            satir = [f"kişiler duyulur {_f(kisi * ks, 0)} W, gizli {_f(giz, 0)} W", f"aydınlatma {_f(isik, 0)} W", f"cihazlar {_f(cihaz, 0)} W", f"kabuk {_f(kabuk, 0)} W"]
            tz = _n(p, "taze_hava_m3h", "Taze hava debisi", varsayilan=0.0, alt=0, ust=100000000)
            if tz:
                t0, rh0, w0 = _hal({**p, "kuru_c": p.get("dis_c"), "nem_yuzde": p.get("dis_nem_yuzde")}, "kuru_c", "nem_yuzde", "Dış hava")
                ti, rhi, wi = _hal({**p, "kuru_c": p.get("oda_c"), "nem_yuzde": p.get("oda_nem_yuzde")}, "kuru_c", "nem_yuzde", "Oda")
                m = tz / 3600.0 * RHO
                dv = max(0.0, m * CP * (t0 - ti))
                dg = max(0.0, m * HFG * (w0 - wi))
                duy += dv
                giz += dg
                satir.append(f"taze hava duyulur {_f(dv, 0)} W, gizli {_f(dg, 0)} W")
            toplam = duy + giz
            g = _n(p, "guvenlik_yuzde", "Güvenlik payı", varsayilan=0.0, alt=0, ust=100)
            son = toplam * (1 + g / 100.0)
            return (
                "Soğutma yükü: " + "; ".join(satir) + f". Duyulur toplam {_f(duy / 1000, 2)} kW, gizli toplam {_f(giz / 1000, 2)} kW, genel toplam {_f(toplam / 1000, 2)} kW"
                + (f", yüzde {_f(g, 0)} güvenlik payıyla {_f(son / 1000, 2)} kW" if g else "")
                + f" = {_f(son / 1000 / TR_KW, 2)} TR = {_f(son / BTU_W, 0)} BTU/h. Eş zamanlılık ve kabuk yükü hesabı bu eklentide yok; kabuk değerini sen verdin. Ön boyutlandırmadır."
            )
        if islem == "karisim":
            t1, rh1, w1 = _hal(p, "kuru1_c", "nem1_yuzde", "1. akım")
            t2, rh2, w2 = _hal(p, "kuru2_c", "nem2_yuzde", "2. akım")
            q1 = _n(p, "debi1_m3h", "1. akım debisi", zorunlu=True, alt=0.001, ust=100000000)
            q2 = _n(p, "debi2_m3h", "2. akım debisi", zorunlu=True, alt=0.001, ust=100000000)
            m1, m2 = q1 * RHO, q2 * RHO
            w = (m1 * w1 + m2 * w2) / (m1 + m2)
            h = (m1 * entalpi(t1, w1) + m2 * entalpi(t2, w2)) / (m1 + m2)
            t = (h - 2501.0 * w) / (1.006 + 1.86 * w)
            pa = basinc(_n(p, "rakim_m", "Rakım", varsayilan=0.0, alt=-400, ust=5000))
            rh = min(100.0, w * pa / (0.62198 + w) / psat(t) * 100.0)
            return (
                f"Karışım ({_f(q1, 0)} ve {_f(q2, 0)} m3/h): sıcaklık {_f(t, 1)} °C, bağıl nem yüzde {_f(rh, 0)}, mutlak nem {_f(w * 1000, 2)} g/kg, entalpi {_f(h, 1)} kJ/kg. "
                "Aynı yoğunluk varsayıldı; karışım sisli ya da doymuşsa (nem yüzde 100) hesap geçerli değildir. Ön hesaptır."
            )
        if islem == "kapasite_secimi":
            y = _n(p, "yuk_kw", "Soğutma yükü", zorunlu=True, alt=0.1, ust=100000)
            es = _n(p, "es_zamanlilik_yuzde", "Eş zamanlılık", varsayilan=100.0, alt=10, ust=100)
            g = _n(p, "guvenlik_yuzde", "Güvenlik payı", varsayilan=0.0, alt=0, ust=100)
            kw = y * es / 100.0 * (1 + g / 100.0)
            btu = kw * 1000.0 / BTU_W
            sec = next((x for x in BTU_SERISI if x >= btu), None)
            s = f"Yük {_f(y, 2)} kW, eş zamanlılık yüzde {_f(es, 0)}, güvenlik yüzde {_f(g, 0)}: gereken {_f(kw, 2)} kW = {_f(btu, 0)} BTU/h = {_f(kw / TR_KW, 2)} TR. "
            if sec:
                s += f"Piyasadaki tipik split serisinden ({', '.join(str(x) for x in BTU_SERISI)} BTU/h) uygun olan {sec} BTU/h ({_f(sec * BTU_W / 1000, 2)} kW). "
            else:
                s += "Tipik split serisinin üstünde; VRF ya da çok sayıda cihaz düşünülmeli. "
            return s + "Seri tipiktir; üretici kataloğundaki gerçek kapasite ve dış sıcaklık düşümüne bak. Ön boyutlandırmadır."
        return "Geçerli bir işlem belirlenemedi. İşlemler: psikrometri, taze_hava, hava_degisimi, besleme_havasi, sogutma_yuku, karisim, kapasite_secimi."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
