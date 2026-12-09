"""Hidrolik ve pnömatik ön hesapları: silindir kuvveti ve çapı, silindir debisi, pompa gücü, hava tüketimi, valf Kv, boru çapı (S035)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "hidrolik_pnomatik",
    "description": (
        "Hidrolik ve pnömatik ön hesaplar. islem=silindir_kuvveti: piston çapı, mil çapı ve basınçtan itme ve çekme kuvveti, verimle. "
        "islem=silindir_capi: istenen kuvvet ve basınçtan en küçük piston çapı. "
        "islem=silindir_debisi: hız (ya da strok ve süre) için silindirin istediği debi, itme ve çekmede. "
        "islem=pompa_gucu: debi ve basınçtan hidrolik ve mil gücü, ya da geçiş hacmi ve devirden pompa debisi. "
        "islem=hava_tuketimi: pnömatik silindirin çevrim başına ve dakikadaki serbest hava tüketimi. "
        "islem=valf_kv: sıvı için debi ve basınç düşümünden gereken Kv. "
        "islem=boru_capi: debi ve hız sınırından en küçük boru iç çapı. "
        "Örnekler: '63 mm piston 25 mm mil 100 bar kaç N', '20 kN için kaç mm silindir', '100 mm/s hızda kaç litre', '18 L/dk 100 bar pompa gücü', '6 bar 200 mm strok hava tüketimi'. "
        "Verim, izin verilen hız, yağ yoğunluğu ve atmosfer basıncı varsayılan ya da senin verdiğin değerdir; sonuç metninde belirtirim. "
        "Sonuç ön boyutlandırmadır, standart silindir ölçüsü, valf ve boru seçimi katalogdan yapılmalıdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["silindir_kuvveti", "silindir_capi", "silindir_debisi", "pompa_gucu", "hava_tuketimi", "valf_kv", "boru_capi"], "description": "Yapılacak hesap."},
            "piston_mm": {"type": "number", "description": "Piston (silindir) çapı, mm."},
            "mil_mm": {"type": "number", "description": "Piston mili çapı, mm."},
            "basinc_bar": {"type": "number", "description": "Çalışma basıncı, bar (etkin, manometre)."},
            "verim": {"type": "number", "description": "Silindirin mekanik verimi 0,3-1. Varsayılan 0,9."},
            "kuvvet_n": {"type": "number", "description": "İstenen kuvvet, N."},
            "hiz_mms": {"type": "number", "description": "Piston hızı, mm/s."},
            "strok_mm": {"type": "number", "description": "Strok, mm."},
            "sure_s": {"type": "number", "description": "Bir strokun süresi, saniye (hız yerine)."},
            "debi_lpm": {"type": "number", "description": "Debi, L/dk."},
            "gecis_hacmi_cm3": {"type": "number", "description": "Pompa geçiş hacmi, cm3/devir."},
            "devir": {"type": "number", "description": "Pompa devri, dev/dk."},
            "hacimsel_verim": {"type": "number", "description": "Pompa hacimsel verimi 0,5-1. Varsayılan 0,95."},
            "toplam_verim": {"type": "number", "description": "Pompa toplam verimi 0,3-1. Varsayılan 0,85."},
            "cevrim_dk": {"type": "number", "description": "Dakikadaki tam çevrim sayısı (ileri ve geri)."},
            "atmosfer_bar": {"type": "number", "description": "Atmosfer basıncı, bar. Varsayılan 1,013."},
            "kacak_payi": {"type": "number", "description": "Kaçak ve emniyet payı 0-1 (hava tüketimine eklenir). Varsayılan 0."},
            "basinc_dususu_bar": {"type": "number", "description": "Valf üzerindeki basınç düşümü, bar."},
            "bagil_yogunluk": {"type": "number", "description": "Akışkanın suya göre bağıl yoğunluğu. Varsayılan 0,87 (hidrolik yağı için yaklaşık)."},
            "hiz_ms": {"type": "number", "description": "Borudaki akış hızı sınırı, m/s (emme, basınç ya da dönüş hattı için sen ver)."},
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


def _alanlar(p: dict) -> tuple[float, float, float, float]:
    """(piston mm, mil mm, piston alanı mm2, halka alanı mm2)."""
    d = _n(p, "piston_mm", "Piston çapı", zorunlu=True, alt=5, ust=2000)
    r = _n(p, "mil_mm", "Mil çapı", zorunlu=True, alt=0, ust=2000)
    if r >= d:
        raise _Hata("Mil çapı piston çapından küçük olmalı; hesap yapılamadı.")
    a1 = math.pi * d * d / 4.0
    a2 = math.pi * (d * d - r * r) / 4.0
    return d, r, a1, a2


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "silindir_kuvveti":
            d, r, a1, a2 = _alanlar(p)
            bar = _n(p, "basinc_bar", "Basınç", zorunlu=True, alt=0.1, ust=1000)
            v = _n(p, "verim", "Verim", varsayilan=0.9, alt=0.3, ust=1.0)
            f_it = bar * a1 / 10.0 * v      # 1 bar = 0,1 N/mm2
            f_ce = bar * a2 / 10.0 * v
            return (f"Piston {_f(d, 1)} mm, mil {_f(r, 1)} mm, {_f(bar, 1)} bar, verim {_f(v, 2)}: itme kuvveti {_f(f_it, 0)} N ({_f(f_it / 1000.0, 2)} kN), "
                    f"çekme kuvveti {_f(f_ce, 0)} N ({_f(f_ce / 1000.0, 2)} kN). Piston alanı {_f(a1, 1)} mm2, halka alanı {_f(a2, 1)} mm2. "
                    "Karşı basınç ve sürtünme verimle temsil edildi; sönümleme ve ivmelenme kuvveti hesaba katılmadı. Ön hesaptır.")

        if islem == "silindir_capi":
            f = _n(p, "kuvvet_n", "Kuvvet", zorunlu=True, alt=1, ust=1e9)
            bar = _n(p, "basinc_bar", "Basınç", zorunlu=True, alt=0.1, ust=1000)
            v = _n(p, "verim", "Verim", varsayilan=0.9, alt=0.3, ust=1.0)
            d = math.sqrt(4.0 * f / (math.pi * (bar / 10.0) * v))
            return (f"Kuvvet {_f(f, 0)} N, {_f(bar, 1)} bar, verim {_f(v, 2)}: itmede en küçük piston çapı {_f(d, 1)} mm. "
                    "Bundan büyük en yakın standart çapı seç; çekme yönünde de kuvvet gerekiyorsa mil çapını silindir_kuvveti ile kontrol et. Ön hesaptır.")

        if islem == "silindir_debisi":
            d, r, a1, a2 = _alanlar(p)
            hiz = _n(p, "hiz_mms", "Piston hızı", alt=0.1, ust=100000)
            if hiz is None:
                strok = _n(p, "strok_mm", "Strok (ya da hız)", zorunlu=True, alt=1, ust=100000)
                sure = _n(p, "sure_s", "Strok süresi (ya da hız)", zorunlu=True, alt=0.01, ust=100000)
                hiz = strok / sure
            q_it = a1 * hiz * 60.0 / 1e6
            q_ce = a2 * hiz * 60.0 / 1e6
            return (f"Piston {_f(d, 1)} mm, mil {_f(r, 1)} mm, hız {_f(hiz, 1)} mm/s: itmede silindire giren debi {_f(q_it, 2)} L/dk, çekmede {_f(q_ce, 2)} L/dk. "
                    f"İtmede dönüş hattından çıkan debi {_f(q_ce, 2)} L/dk. Pompa debisi bu değerlerin büyüğünden az olmamalı. Ön hesaptır.")

        if islem == "pompa_gucu":
            bar = _n(p, "basinc_bar", "Basınç", zorunlu=True, alt=0.1, ust=1000)
            q = _n(p, "debi_lpm", "Debi", alt=0.01, ust=1e6)
            kaynak = f"Debi {_f(q, 2)} L/dk" if q is not None else ""
            if q is None:
                vg = _n(p, "gecis_hacmi_cm3", "Geçiş hacmi (ya da debi)", zorunlu=True, alt=0.1, ust=1e5)
                n = _n(p, "devir", "Devir (ya da debi)", zorunlu=True, alt=1, ust=1e5)
                ev = _n(p, "hacimsel_verim", "Hacimsel verim", varsayilan=0.95, alt=0.5, ust=1.0)
                q = vg * n / 1000.0 * ev
                kaynak = f"Geçiş hacmi {_f(vg, 1)} cm3, {_f(n, 0)} dev/dk, hacimsel verim {_f(ev, 2)}: debi {_f(q, 2)} L/dk"
            et = _n(p, "toplam_verim", "Toplam verim", varsayilan=0.85, alt=0.3, ust=1.0)
            ph = q * bar / 600.0
            return (f"{kaynak}, {_f(bar, 1)} bar: hidrolik güç {_f(ph, 3)} kW. Toplam verim {_f(et, 2)} ile pompa mil gücü {_f(ph / et, 3)} kW. "
                    "Motor gücünü bu değerden büyük standart değere yuvarla; basınç sınırlama ve soğutma kayıpları hesaba katılmadı. Ön hesaptır.")

        if islem == "hava_tuketimi":
            d, r, a1, a2 = _alanlar(p)
            bar = _n(p, "basinc_bar", "Basınç", zorunlu=True, alt=0.1, ust=40)
            strok = _n(p, "strok_mm", "Strok", zorunlu=True, alt=1, ust=100000)
            cev = _n(p, "cevrim_dk", "Dakikadaki çevrim sayısı", zorunlu=True, alt=0.01, ust=10000)
            atm = _n(p, "atmosfer_bar", "Atmosfer basıncı", varsayilan=1.013, alt=0.5, ust=1.1)
            kp = _n(p, "kacak_payi", "Kaçak payı", varsayilan=0.0, alt=0, ust=1)
            oran = (bar + atm) / atm
            v_hacim = (a1 + a2) * strok / 1e6   # litre, sıkışmamış
            v_serbest = v_hacim * oran
            q = v_serbest * cev * (1.0 + kp)
            return (f"Piston {_f(d, 1)} mm, mil {_f(r, 1)} mm, strok {_f(strok, 0)} mm, {_f(bar, 1)} bar, {_f(cev, 1)} çevrim/dk: çevrim başına serbest hava {_f(v_serbest, 2)} NL, "
                    f"tüketim {_f(q, 1)} NL/dk = {_f(q * 0.06, 2)} Nm3/h (kaçak payı yüzde {_f(kp * 100, 0)}). Hortum ve valf ölü hacimleri hesaba katılmadı; kompresör debisi bunun üzerinde seçilmeli. Ön hesaptır.")

        if islem == "valf_kv":
            q = _n(p, "debi_lpm", "Debi", zorunlu=True, alt=0.01, ust=1e6)
            dp = _n(p, "basinc_dususu_bar", "Basınç düşümü", zorunlu=True, alt=0.01, ust=500)
            rho = _n(p, "bagil_yogunluk", "Bağıl yoğunluk", varsayilan=0.87, alt=0.5, ust=2.0)
            q_m3h = q * 60.0 / 1000.0
            kv = q_m3h / math.sqrt(dp / rho)
            return (f"Debi {_f(q, 2)} L/dk = {_f(q_m3h, 3)} m3/h, basınç düşümü {_f(dp, 2)} bar, bağıl yoğunluk {_f(rho, 2)}: gereken Kv {_f(kv, 3)} (m3/h, 1 bar için). "
                    "Katalogdaki Kv değeri bundan büyük olan valfi seç; Cv için Kv'yi yaklaşık 1,156 ile çarp. Bu bağıntı sıvılar içindir, hava için geçerli değildir. Ön hesaptır.")

        if islem == "boru_capi":
            q = _n(p, "debi_lpm", "Debi", zorunlu=True, alt=0.01, ust=1e6)
            v = _n(p, "hiz_ms", "Hız sınırı", zorunlu=True, alt=0.1, ust=60)
            d = math.sqrt(4.0 * (q / 60000.0) / (math.pi * v)) * 1000.0
            return (f"Debi {_f(q, 2)} L/dk, hız sınırı {_f(v, 2)} m/s: en küçük iç çap {_f(d, 1)} mm. "
                    "Hız sınırı senin verdiğin değerdir (emme, basınç ve dönüş hatları için farklı olur); bundan büyük iç çaplı en yakın boruyu seç. Ön hesaptır.")

        return "Geçerli bir işlem belirlenemedi. İşlemler: silindir_kuvveti, silindir_capi, silindir_debisi, pompa_gucu, hava_tuketimi, valf_kv, boru_capi."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
