"""Titreşim ve dengeleme ön hesabı: doğal frekans, mil kritik hızı, balans kalitesi (ISO 1940 G sınıfı), titreşim izolasyonu (S037)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "titresim_dengeleme",
    "description": (
        "Titreşim ve dengeleme ön hesabı. islem=dogal_frekans: kütle-yay (rijitlik ve kütleden) ya da statik çökmeden doğal frekans. "
        "islem=kritik_hiz: iki yatakta basit mesnetli, ortada diskli milin kritik hızı (devir/dk), isteğe bağlı çalışma hızına oranı ve ayrılma payı. "
        "islem=balans: ISO 1940 G sınıfı ve devirden izin verilen artık özgül dengesizlik (µm) ve toplam artık dengesizlik (g mm). "
        "islem=izolasyon: zorlama frekansı, doğal frekans ve sönüm oranından geçirgenlik ve izolasyon verimi. "
        "Örnekler: 'rijitlik 200 N/mm kütle 50 kg doğal frekans', 'mil çapı 30 mm boyu 600 mm disk 20 kg kritik hız', 'G6.3 3000 devir rotor 15 kg balans', 'makine 1500 devir doğal frekans 5 Hz izolasyon'. "
        "Malzeme elastiklik modülü, G sınıfı, sönüm oranı gibi değerler tablolardan gelir, sen ver; verilmezse çelik E 210000 MPa, yoğunluk 7850 kg/m3, sönüm oranı 0,05 varsayılır ve sonuçta belirtilir. "
        "Sonuç ön boyutlandırmadır, kritik makinelerde ayrıntılı rotor dinamiği ve ölçüm gerekir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["dogal_frekans", "kritik_hiz", "balans", "izolasyon"], "description": "Yapılacak hesap."},
            "rijitlik_n_mm": {"type": "number", "description": "Yay rijitliği k, N/mm."},
            "kutle_kg": {"type": "number", "description": "Titreşen kütle, kg (balans için rotor kütlesi)."},
            "statik_cokme_mm": {"type": "number", "description": "Statik çökme, mm (rijitlik yerine)."},
            "mil_capi_mm": {"type": "number", "description": "Mil çapı, mm."},
            "mesnet_mesafesi_mm": {"type": "number", "description": "Yataklar arası mesafe L, mm."},
            "disk_kutlesi_kg": {"type": "number", "description": "Ortadaki disk kütlesi, kg."},
            "disk_konumu_mm": {"type": "number", "description": "Diskin sol yataktan uzaklığı a, mm. Varsayılan ortası."},
            "elastiklik_mpa": {"type": "number", "description": "Elastiklik modülü E, MPa. Varsayılan 210000."},
            "yogunluk_kg_m3": {"type": "number", "description": "Mil yoğunluğu, kg/m3 (mil kütlesi için). Varsayılan 7850."},
            "mil_kutlesini_say": {"type": "boolean", "description": "Mil kendi kütlesini Rayleigh ile hesaba kat. Varsayılan evet."},
            "calisma_devri": {"type": "number", "description": "Çalışma devri, devir/dk."},
            "g_sinifi": {"type": "number", "description": "ISO 1940 balans kalite sınıfı G (mm/s), örneğin 6,3 ya da 2,5."},
            "balans_duzlemi": {"type": "integer", "description": "Balans düzlemi sayısı, 1 ya da 2. Varsayılan 1."},
            "dogal_frekans_hz": {"type": "number", "description": "Sistemin doğal frekansı, Hz (izolasyon için)."},
            "sonum_orani": {"type": "number", "description": "Sönüm oranı zeta, 0 ile 1. Varsayılan 0,05."},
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


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "dogal_frekans":
            m = _n(p, "kutle_kg", "Kütle", zorunlu=True, alt=1e-6, ust=1e9)
            k = _n(p, "rijitlik_n_mm", "Rijitlik", alt=1e-6, ust=1e9)
            cok = _n(p, "statik_cokme_mm", "Statik çökme", alt=1e-9, ust=1e6)
            if k is None and cok is None:
                raise _Hata("Rijitlik ya da statik çökme gerekli; hesap yapılamadı.")
            if k is not None:
                w = math.sqrt(k * 1000.0 / m)
                kaynak = f"k {_f(k, 2)} N/mm, m {_f(m, 2)} kg"
            else:
                w = math.sqrt(9.81 / (cok / 1000.0))
                kaynak = f"statik çökme {_f(cok, 3)} mm (g 9,81 m/s2)"
            fn = w / (2.0 * math.pi)
            return (f"{kaynak}: açısal doğal frekans {_f(w, 2)} rad/s, doğal frekans {_f(fn, 2)} Hz, yani {_f(fn * 60.0, 0)} devir/dk, periyot {_f(1.0 / fn, 4)} s. "
                    "Tek serbestlik dereceli, sönümsüz sistem varsayıldı. Ön hesaptır.")

        if islem == "kritik_hiz":
            d = _n(p, "mil_capi_mm", "Mil çapı", zorunlu=True, alt=0.1, ust=5000)
            L = _n(p, "mesnet_mesafesi_mm", "Yataklar arası mesafe", zorunlu=True, alt=1, ust=1e5)
            M = _n(p, "disk_kutlesi_kg", "Disk kütlesi", zorunlu=True, alt=1e-6, ust=1e7)
            a = _n(p, "disk_konumu_mm", "Disk konumu", varsayilan=L / 2.0, alt=0, ust=L)
            if a <= 0 or a >= L:
                raise _Hata("Disk konumu iki yatağın arasında olmalı; hesap yapılamadı.")
            E = _n(p, "elastiklik_mpa", "Elastiklik modülü", varsayilan=210000.0, alt=1e3, ust=1e6)
            rho = _n(p, "yogunluk_kg_m3", "Yoğunluk", varsayilan=7850.0, alt=100, ust=25000)
            say = p.get("mil_kutlesini_say")
            say = True if say is None else (say if isinstance(say, bool) else str(say).strip().lower() not in ("0", "hayir", "hayır", "false", "yok"))
            dm, Lm, am = d / 1000.0, L / 1000.0, a / 1000.0
            bm = Lm - am
            I = math.pi * dm ** 4 / 64.0
            EI = E * 1e6 * I
            k = 3.0 * EI * Lm / (am ** 2 * bm ** 2)
            ms = rho * math.pi * dm ** 2 / 4.0 * Lm
            ek = 0.0
            if say:
                ek = 0.4857 * ms if abs(a - L / 2.0) < 1e-9 else 0.5 * ms
            me = M + ek
            w = math.sqrt(k / me)
            fn = w / (2.0 * math.pi)
            nk = fn * 60.0
            s = (f"Mil çapı {_f(d, 1)} mm, L {_f(L, 0)} mm, disk {_f(M, 2)} kg" + (" ortada" if abs(a - L / 2.0) < 1e-9 else f", sol yataktan {_f(a, 0)} mm") + f", E {_f(E, 0)} MPa: "
                 f"mil rijitliği {_f(k / 1000.0, 1)} N/mm, mil kütlesi {_f(ms, 2)} kg" + (f", eşdeğer kütleye {_f(ek, 2)} kg katkı eklendi (Rayleigh, {'0,4857' if abs(a - L / 2.0) < 1e-9 else '0,5, yaklaşık'} x mil kütlesi)" if say else ", mil kütlesi ihmal edildi")
                 + f". Birinci kritik hız {_f(nk, 0)} devir/dk ({_f(fn, 2)} Hz). ")
            n = _n(p, "calisma_devri", "Çalışma devri", alt=1, ust=1e6)
            if n is not None:
                r = n / nk
                pay = abs(n - nk) / nk * 100.0
                s += f"Çalışma devri {_f(n, 0)} devir/dk, kritik hıza oranı {_f(r, 3)}. "
                if pay < 20.0:
                    s += f"Kritik hıza yalnızca yüzde {_f(pay, 0)} uzaklık var; genellikle en az yüzde 20 ayrılma payı aranır, rezonans riski yüksek. "
                else:
                    s += f"Kritik hızdan yüzde {_f(pay, 0)} uzaklıkta ({'kritik altı' if r < 1 else 'kritik üstü'}). "
            return s + "Yatak esnekliği ve jiroskopik etki ihmal edildi, bu yüzden kritik hız gerçekte daha düşük çıkar. Ön hesaptır."

        if islem == "balans":
            g = _n(p, "g_sinifi", "G sınıfı", zorunlu=True, alt=0.1, ust=1e4)
            n = _n(p, "calisma_devri", "Çalışma devri", zorunlu=True, alt=1, ust=1e6)
            m = _n(p, "kutle_kg", "Rotor kütlesi", zorunlu=True, alt=1e-6, ust=1e7)
            pl = int(_n(p, "balans_duzlemi", "Balans düzlemi", varsayilan=1, alt=1, ust=2))
            w = 2.0 * math.pi * n / 60.0
            e = g / w * 1000.0
            u = e * m
            s = (f"G {_f(g, 1)} sınıfı, {_f(n, 0)} devir/dk (ω {_f(w, 2)} rad/s), rotor {_f(m, 2)} kg: izin verilen özgül artık dengesizlik e {_f(e, 2)} µm (g mm/kg), "
                 f"toplam artık dengesizlik {_f(u, 1)} g mm.")
            if pl == 2:
                s += f" İki düzlem için düzlem başına yaklaşık {_f(u / 2.0, 1)} g mm (kütle merkezi yataklar arasında ortadaysa, aksi halde paylar kütle merkezi konumuna göre değişir)."
            return s + " G sınıfı seçimi ISO 1940 tablosundan gelir. Ön hesaptır."

        if islem == "izolasyon":
            n = _n(p, "calisma_devri", "Zorlama devri", zorunlu=True, alt=1, ust=1e6)
            fn = _n(p, "dogal_frekans_hz", "Doğal frekans", zorunlu=True, alt=0.01, ust=1e5)
            z = _n(p, "sonum_orani", "Sönüm oranı", varsayilan=0.05, alt=0, ust=1)
            fz = n / 60.0
            r = fz / fn
            t = math.sqrt((1.0 + (2.0 * z * r) ** 2) / ((1.0 - r ** 2) ** 2 + (2.0 * z * r) ** 2)) if abs(1.0 - r ** 2) > 1e-12 or z > 0 else float("inf")
            s = f"Zorlama {_f(fz, 2)} Hz, doğal frekans {_f(fn, 2)} Hz, frekans oranı {_f(r, 3)}, sönüm oranı {_f(z, 3)}: geçirgenlik {_f(t, 3)}. "
            if not math.isfinite(t):
                return s + "Rezonanstadır, sönümsüz sistemde geçirgenlik sonsuzdur."
            if r < math.sqrt(2.0):
                return s + "Frekans oranı 1,414'ün altında: izolasyon yok, kuvvet büyüyerek geçer" + (" (rezonansa çok yakın)." if abs(r - 1.0) < 0.2 else ".")
            return s + f"İzolasyon verimi yüzde {_f((1.0 - t) * 100.0, 1)}. Oran 1,414'ün üstünde olduğundan izolasyon çalışıyor; sönüm arttıkça bu bölgede geçirgenlik biraz yükselir. Ön hesaptır."

        return "Geçerli bir işlem belirlenemedi. İşlemler: dogal_frekans, kritik_hiz, balans, izolasyon."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
