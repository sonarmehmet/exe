"""Güneş enerjisi (PV) ön tasarımı: panel sayısı, invertör gücü, string dizilimi, üretim tahmini, geri ödeme (S015)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "gunes_enerjisi_tasarimi",
    "description": (
        "Güneş enerjisi (PV) ön tasarımı. islem=panel_sayisi: yıllık ya da günlük tüketimden gereken DC güç (kWp), panel adedi ve yaklaşık çatı alanı. "
        "islem=invertor_secimi: DC güç ve DC/AC oranından invertör AC gücü. "
        "islem=string_dizilimi: panel gerilimlerinden ve soğuk, sıcak sıcaklıktan string başına en az ve en çok panel sayısı. "
        "islem=uretim_tahmini: kWp, günlük tepe güneş saati ve performans oranından günlük, aylık, yıllık üretim ve yıllara göre azalma. "
        "islem=geri_odeme: yatırım bedeli, üretim ve elektrik birim fiyatından basit ve birikimli geri ödeme süresi. "
        "Örnekler: 'yıllık 6000 kWh tüketim için kaç panel', '10 kWp için invertör', 'string başına kaç panel', 'bu sistem yılda ne kadar üretir', 'kaç yılda geri öder'. "
        "Tepe güneş saati, panel gücü, performans oranı, sıcaklık katsayıları, invertör gerilim aralığı, yatırım bedeli ve elektrik fiyatı konuma ve ürüne bağlıdır, sen ver; uydurmam. "
        "Sonuç ön tasarımdır, gölgelenme, eğim, yön, mevzuat ve şebeke bağlantı şartları ayrıca incelenmelidir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["panel_sayisi", "invertor_secimi", "string_dizilimi", "uretim_tahmini", "geri_odeme"], "description": "Yapılacak hesap."},
            "yillik_tuketim_kwh": {"type": "number", "description": "Yıllık elektrik tüketimi kWh."},
            "gunluk_tuketim_kwh": {"type": "number", "description": "Günlük elektrik tüketimi kWh (yıllık yerine)."},
            "karsilama_orani": {"type": "number", "description": "Tüketimin PV ile karşılanacak oranı 0-1. Varsayılan 1."},
            "gunes_saati": {"type": "number", "description": "Günlük ortalama tepe güneş saati (kWh/kWp/gün), konuma ve eğime göre sen ver."},
            "performans_orani": {"type": "number", "description": "Sistem performans oranı PR, 0,5-0,95. Varsayılan 0,8 (kablo, invertör, sıcaklık, kir kayıpları dahil)."},
            "panel_gucu_wp": {"type": "number", "description": "Bir panelin gücü Wp (katalogdan)."},
            "panel_alani_m2": {"type": "number", "description": "Bir panelin alanı m2 (katalogdan, isteğe bağlı)."},
            "dc_guc_kwp": {"type": "number", "description": "Sistemin DC gücü kWp."},
            "dc_ac_orani": {"type": "number", "description": "DC/AC oranı. Varsayılan 1,15."},
            "voc_v": {"type": "number", "description": "Panel açık devre gerilimi Voc V (STC)."},
            "vmp_v": {"type": "number", "description": "Panel maksimum güç noktası gerilimi Vmp V (STC)."},
            "isc_a": {"type": "number", "description": "Panel kısa devre akımı Isc A (isteğe bağlı)."},
            "voc_katsayi_yuzde_c": {"type": "number", "description": "Voc sıcaklık katsayısı %/°C (katalogdan; işaret önemli değil, eksi alınır)."},
            "vmp_katsayi_yuzde_c": {"type": "number", "description": "Vmp sıcaklık katsayısı %/°C (katalogdan; eksi alınır). Verilmezse Voc katsayısı kullanılır."},
            "en_dusuk_sicaklik_c": {"type": "number", "description": "Bölgedeki en düşük hava sıcaklığı °C."},
            "sicak_hucre_c": {"type": "number", "description": "Sıcak gün panel hücre sıcaklığı °C. Varsayılan 70."},
            "invertor_vmax_v": {"type": "number", "description": "İnvertör en yüksek DC giriş gerilimi V."},
            "mppt_min_v": {"type": "number", "description": "İnvertör MPPT alt gerilimi V."},
            "mppt_max_v": {"type": "number", "description": "İnvertör MPPT üst gerilimi V (isteğe bağlı)."},
            "mppt_akim_a": {"type": "number", "description": "İnvertör MPPT girişi en yüksek akım A (isteğe bağlı, paralel string sayısı için)."},
            "yillik_azalma_yuzde": {"type": "number", "description": "Panel yıllık verim kaybı yüzde. Varsayılan 0,5."},
            "yil": {"type": "number", "description": "Kaç yıllık hesap. Varsayılan 25."},
            "yatirim_bedeli": {"type": "number", "description": "Toplam yatırım bedeli (kendi para biriminde)."},
            "birim_fiyat": {"type": "number", "description": "Şebekeden alınan elektrik birim fiyatı, para birimi/kWh (güncel faturadan sen ver)."},
            "ozuketim_orani": {"type": "number", "description": "Üretimin kendin tükettiğin oranı 0-1. Varsayılan 1."},
            "satis_fiyati": {"type": "number", "description": "Şebekeye satış birim fiyatı, para birimi/kWh. Varsayılan 0."},
            "fiyat_artisi_yuzde": {"type": "number", "description": "Elektrik fiyatının yıllık artışı yüzde. Varsayılan 0."},
            "yillik_isletme_gideri": {"type": "number", "description": "Yıllık bakım ve işletme gideri (para birimi). Varsayılan 0."},
            "uretim_kwh": {"type": "number", "description": "İlk yıl üretim kWh (verilmezse dc_guc_kwp ve güneş saatinden hesaplanır)."},
        },
        "required": ["islem"],
    },
}

AYLAR = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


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


def _ilk_yil_uretim(p: dict) -> tuple[float, str]:
    q = _n(p, "uretim_kwh", "İlk yıl üretim", alt=1, ust=1e9)
    if q is not None:
        return q, f"ilk yıl üretim {_f(q, 0)} kWh"
    kwp = _n(p, "dc_guc_kwp", "DC güç", zorunlu=True, alt=0.1, ust=100000)
    gs = _n(p, "gunes_saati", "Günlük tepe güneş saati", zorunlu=True, alt=0.5, ust=10)
    pr = _n(p, "performans_orani", "Performans oranı", varsayilan=0.8, alt=0.5, ust=0.95)
    q = kwp * gs * 365.0 * pr
    return q, f"{_f(kwp, 2)} kWp, {_f(gs, 2)} saat, PR {_f(pr, 2)} ile ilk yıl üretim {_f(q, 0)} kWh"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "panel_sayisi":
            yil_t = _n(p, "yillik_tuketim_kwh", "Yıllık tüketim", alt=1, ust=1e9)
            gun_t = _n(p, "gunluk_tuketim_kwh", "Günlük tüketim", alt=0.1, ust=1e7)
            if yil_t is None and gun_t is None:
                raise _Hata("Yıllık ya da günlük tüketim gerekli; hesap yapılamadı.")
            gunluk = gun_t if gun_t is not None else yil_t / 365.0
            oran = _n(p, "karsilama_orani", "Karşılama oranı", varsayilan=1.0, alt=0.05, ust=1.5)
            gs = _n(p, "gunes_saati", "Günlük tepe güneş saati", zorunlu=True, alt=0.5, ust=10)
            pr = _n(p, "performans_orani", "Performans oranı", varsayilan=0.8, alt=0.5, ust=0.95)
            wp = _n(p, "panel_gucu_wp", "Panel gücü", zorunlu=True, alt=50, ust=1000)
            kwp = gunluk * oran / (gs * pr)
            adet = math.ceil(kwp * 1000.0 / wp - 1e-9)
            gercek = adet * wp / 1000.0
            s = (f"Günlük tüketim {_f(gunluk, 2)} kWh, karşılama {_f(oran * 100, 0)} yüzde, {_f(gs, 2)} saat, PR {_f(pr, 2)}: gereken DC güç {_f(kwp, 2)} kWp. "
                 f"{_f(wp, 0)} Wp panelle en az {adet} panel, toplam {_f(gercek, 2)} kWp, yıllık yaklaşık {_f(gercek * gs * 365 * pr, 0)} kWh üretim.")
            alan = _n(p, "panel_alani_m2", "Panel alanı", alt=0.5, ust=10)
            if alan:
                s += f" Panel yüzey alanı toplam {_f(adet * alan, 1)} m2; sıra aralıkları ve geçiş boşlukları için bunun yaklaşık 2 katı çatı alanı gerekebilir."
            return s + " Güneş saati ve PR senin verdiğin ya da varsayılan değerdir. Ön tasarımdır."

        if islem == "invertor_secimi":
            kwp = _n(p, "dc_guc_kwp", "DC güç", zorunlu=True, alt=0.1, ust=100000)
            r = _n(p, "dc_ac_orani", "DC/AC oranı", varsayilan=1.15, alt=0.8, ust=2.0)
            ac = kwp / r
            return (f"DC güç {_f(kwp, 2)} kWp, DC/AC oranı {_f(r, 2)}: invertör AC gücü yaklaşık {_f(ac, 2)} kW. "
                    "Katalogdan bu değere en yakın, MPPT gerilim ve akım aralığı paneller ve stringlerle uyumlu invertörü seç. "
                    "Oran 1,3 ve üzerinde tepe üretimde kırpma kaybı artar. Ön tasarımdır.")

        if islem == "string_dizilimi":
            voc = _n(p, "voc_v", "Voc", zorunlu=True, alt=5, ust=200)
            vmp = _n(p, "vmp_v", "Vmp", zorunlu=True, alt=5, ust=200)
            kv = -abs(_n(p, "voc_katsayi_yuzde_c", "Voc sıcaklık katsayısı", zorunlu=True, alt=-2, ust=2))
            km = -abs(_n(p, "vmp_katsayi_yuzde_c", "Vmp sıcaklık katsayısı", varsayilan=abs(kv), alt=-2, ust=2))
            tmin = _n(p, "en_dusuk_sicaklik_c", "En düşük sıcaklık", zorunlu=True, alt=-60, ust=40)
            thot = _n(p, "sicak_hucre_c", "Sıcak hücre sıcaklığı", varsayilan=70.0, alt=30, ust=100)
            vmax = _n(p, "invertor_vmax_v", "İnvertör en yüksek giriş gerilimi", zorunlu=True, alt=50, ust=2000)
            mmin = _n(p, "mppt_min_v", "MPPT alt gerilim", zorunlu=True, alt=10, ust=2000)
            mmax = _n(p, "mppt_max_v", "MPPT üst gerilim", alt=10, ust=2000)
            if mmax is not None and mmax < mmin:
                raise _Hata("MPPT üst gerilimi alt geriliminden küçük olamaz; hesap yapılamadı.")
            voc_soguk = voc * (1.0 + kv / 100.0 * (tmin - 25.0))
            vmp_soguk = vmp * (1.0 + km / 100.0 * (tmin - 25.0))
            vmp_sicak = vmp * (1.0 + km / 100.0 * (thot - 25.0))
            nmax = math.floor(vmax / voc_soguk + 1e-9)
            if mmax is not None:
                nmax = min(nmax, math.floor(mmax / vmp_soguk + 1e-9))
            nmin = math.ceil(mmin / vmp_sicak - 1e-9)
            s = (f"Panel Voc {_f(voc, 1)} V ve Vmp {_f(vmp, 1)} V. En düşük sıcaklık {_f(tmin, 0)} derecede Voc {_f(voc_soguk, 2)} V, Vmp {_f(vmp_soguk, 2)} V. "
                 f"Hücre {_f(thot, 0)} derecede Vmp {_f(vmp_sicak, 2)} V. ")
            if nmax < nmin or nmax < 1:
                return s + (f"Gerilim sınırına göre en çok {max(nmax, 0)} panel bağlanabilir, MPPT alt sınırı için en az {nmin} panel gerekiyor: "
                            "bu panel ve invertör birlikte uyumlu bir string vermiyor. Farklı invertör ya da panel seç.")
            s += f"String başına en az {nmin}, en çok {nmax} panel seri bağlanabilir."
            isc = _n(p, "isc_a", "Isc", alt=0.5, ust=100)
            imax = _n(p, "mppt_akim_a", "MPPT akım sınırı", alt=1, ust=1000)
            if isc and imax:
                paralel = math.floor(imax / (isc * 1.25) + 1e-9)
                s += f" Isc {_f(isc, 2)} A için (yüzde 25 güvenlik payıyla) MPPT girişine yaklaşık {max(paralel, 0)} paralel string bağlanabilir."
            return s + " Katalog katsayıları senin verdiğin değerlerdir. Seçtiğin sayının invertör anma güç aralığına da uyduğunu kontrol et. Ön tasarımdır."

        if islem == "uretim_tahmini":
            q, aciklama = _ilk_yil_uretim(p)
            az = _n(p, "yillik_azalma_yuzde", "Yıllık azalma", varsayilan=0.5, alt=0, ust=5)
            yil = int(_n(p, "yil", "Yıl sayısı", varsayilan=25, alt=1, ust=40))
            gunluk = q / 365.0
            aylik = [q * g / 365.0 for g in AYLAR]
            toplam = sum(q * (1 - az / 100.0) ** t for t in range(yil))
            son = q * (1 - az / 100.0) ** (yil - 1)
            return (f"{aciklama[0].upper() + aciklama[1:]}. Günlük ortalama {_f(gunluk, 1)} kWh, aylık ortalama {_f(q / 12, 0)} kWh. "
                    f"Gün sayısına göre en az {_f(min(aylik), 0)}, en çok {_f(max(aylik), 0)} kWh. Yıllık yüzde {_f(az, 2)} azalmayla {yil}. yıl üretimi {_f(son, 0)} kWh, "
                    f"{yil} yılda toplam {_f(toplam, 0)} kWh. Mevsimsel değişim güneş verisine bağlıdır, aylar yalnızca gün sayısıyla paylaştırıldı. Ön tahmindir.")

        if islem == "geri_odeme":
            yatirim = _n(p, "yatirim_bedeli", "Yatırım bedeli", zorunlu=True, alt=1, ust=1e12)
            fiyat = _n(p, "birim_fiyat", "Elektrik birim fiyatı", zorunlu=True, alt=0, ust=1e6)
            q, aciklama = _ilk_yil_uretim(p)
            oz = _n(p, "ozuketim_orani", "Özüketim oranı", varsayilan=1.0, alt=0, ust=1)
            sat = _n(p, "satis_fiyati", "Satış fiyatı", varsayilan=0.0, alt=0, ust=1e6)
            artis = _n(p, "fiyat_artisi_yuzde", "Fiyat artışı", varsayilan=0.0, alt=-20, ust=100)
            az = _n(p, "yillik_azalma_yuzde", "Yıllık azalma", varsayilan=0.5, alt=0, ust=5)
            gider = _n(p, "yillik_isletme_gideri", "Yıllık işletme gideri", varsayilan=0.0, alt=0, ust=1e12)
            yil = int(_n(p, "yil", "Yıl sayısı", varsayilan=25, alt=1, ust=40))
            birikim = 0.0
            geri = None
            ilk_net = None
            for t in range(yil):
                uretim = q * (1 - az / 100.0) ** t
                k = (1 + artis / 100.0) ** t
                kazanc = uretim * (oz * fiyat * k + (1 - oz) * sat * k) - gider
                if t == 0:
                    ilk_net = kazanc
                onceki = birikim
                birikim += kazanc
                if geri is None and birikim >= yatirim:
                    geri = t + (yatirim - onceki) / kazanc if kazanc > 0 else float(t + 1)
            s = (f"Yatırım {_f(yatirim, 0)}, {aciklama}, özüketim {_f(oz * 100, 0)} yüzde, birim fiyat {_f(fiyat, 3)}. "
                 f"İlk yıl net kazanç {_f(ilk_net, 0)}. ")
            if ilk_net <= 0:
                return s + "İlk yıl net kazanç sıfır ya da eksi; sistem kendini geri ödemiyor. Fiyatı, üretimi ya da gideri kontrol et."
            basit = yatirim / ilk_net
            if geri is not None:
                s += f"Basit geri ödeme {_f(basit, 1)} yıl; azalma, fiyat artışı ve gider dahil birikimli geri ödeme {_f(geri, 1)} yıl. "
            else:
                s += f"Basit geri ödeme {_f(basit, 1)} yıl; ancak birikimli kazanç {yil} yılda yatırımı karşılamıyor. "
            return s + f"{yil} yılda toplam net kazanç {_f(birikim, 0)} (yatırım düşülmeden). İskonto, kredi faizi, vergi ve teşvik hesaba katılmadı; fiyat ve bedeller senin verdiğin değerlerdir. Ön değerlendirmedir."

        return "Geçerli bir işlem belirlenemedi. İşlemler: panel_sayisi, invertor_secimi, string_dizilimi, uretim_tahmini, geri_odeme."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
