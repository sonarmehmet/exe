"""Doğalgaz tesisatı ön hesapları: cihaz gaz debisi, toplam debi, boru çapı, basınç düşümü, sayaç seçimi, gaz hızı (S014)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "dogalgaz_tesisati_hesabi",
    "description": (
        "Doğalgaz tesisatı ön hesapları. islem=cihaz_debisi: cihaz gücünden (kW) gaz debisi m3/h, alt ısıl değer ve verimle. "
        "islem=toplam_debi: cihaz listesinden toplam bağlı güç ve eş zamanlılık katsayısıyla hesap debisi. "
        "islem=boru_cap: debi, boru boyu, izin verilen basınç düşümü ve işletme basıncından en küçük iç çap. "
        "islem=basinc_dusumu: verilen boru için basınç düşümü ve gaz hızı. "
        "islem=gaz_hizi: debi ve iç çaptan gaz hızı. "
        "islem=sayac_secimi: hesap debisinden sayaç kapasite kontrolü, sayaç serisini sen verirsin. "
        "Örnekler: '24 kW kombi kaç m3/h gaz çeker', '30 metre boruda 6 m3/h için çap', 'DN25 boruda 20 metrede basınç kaybı', 'G4 sayaç yeter mi'. "
        "Alt ısıl değer, gaz yoğunluğu, işletme basıncı, izin verilen basınç düşümü, eş zamanlılık ve sayaç kapasiteleri dağıtım şirketi şartnamesinden ve ilgili standarttan gelir, sen ver; uydurmam. "
        "Sonuç ön boyutlandırmadır, dağıtım şirketi onaylı projenin yerine geçmez."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["cihaz_debisi", "toplam_debi", "boru_cap", "basinc_dusumu", "gaz_hizi", "sayac_secimi"], "description": "Yapılacak hesap."},
            "guc_kw": {"type": "number", "description": "Cihaz anma gücü kW."},
            "alt_isil_deger_kwh_m3": {"type": "number", "description": "Gazın alt ısıl değeri kWh/m3 (dağıtım şirketinden)."},
            "verim": {"type": "number", "description": "Cihaz verimi 0,1-1. Güç çıkış gücüyse verimle bölünür. Verilmezse güç, gaz giriş gücü sayılır."},
            "cihazlar": {
                "type": "array",
                "description": "Cihaz listesi. Her biri: ad, adet, guc_kw, isteğe bağlı verim.",
                "items": {
                    "type": "object",
                    "properties": {
                        "ad": {"type": "string", "description": "Cihaz adı (kombi, ocak...)."},
                        "adet": {"type": "number", "description": "Adet."},
                        "guc_kw": {"type": "number", "description": "Birim anma gücü kW."},
                        "verim": {"type": "number", "description": "Cihaz verimi (isteğe bağlı)."},
                    },
                },
            },
            "es_zamanlilik": {"type": "number", "description": "Eş zamanlılık katsayısı 0-1 (standarttan, varsayılan 1)."},
            "debi_m3h": {"type": "number", "description": "Gaz debisi m3/h (standart koşul)."},
            "uzunluk_m": {"type": "number", "description": "Eşdeğer boru boyu m (armatür ve dirsek eşdeğeri dahil)."},
            "ic_cap_mm": {"type": "number", "description": "Boru iç çapı mm."},
            "calisma_basinci_mbar": {"type": "number", "description": "Boru başındaki mutlak ya da etkin işletme basıncı mbar (verdiğin değer kullanılır)."},
            "izin_dusum_mbar": {"type": "number", "description": "İzin verilen basınç düşümü mbar (standart ya da şartnameden)."},
            "bagil_yogunluk": {"type": "number", "description": "Gazın havaya göre bağıl yoğunluğu (dağıtım şirketinden). Varsayılan 0,6."},
            "max_hiz_ms": {"type": "number", "description": "En yüksek gaz hızı m/s. Varsayılan 20."},
            "sayac_serisi": {
                "type": "array",
                "description": "Sayaç listesi. Her biri: ad, en_fazla_m3h (en büyük debi). Kataloğundan sen ver.",
                "items": {
                    "type": "object",
                    "properties": {
                        "ad": {"type": "string", "description": "Sayaç adı (G4, G6...)."},
                        "en_fazla_m3h": {"type": "number", "description": "En büyük debi m3/h."},
                        "en_az_m3h": {"type": "number", "description": "En küçük debi m3/h (isteğe bağlı)."},
                    },
                },
            },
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


def _debi(guc_kw: float, hd: float, verim: float | None) -> float:
    """Gaz giriş debisi m3/h = güç / (alt ısıl değer x verim)."""
    return guc_kw / (hd * (verim if verim else 1.0))


# Düşük basınç (kabaca 100 mbar altı) için Renouard doğrusal denklemi:
#   dP (mbar) = 23200 x d x L x Q^1.82 / D^4.82   (d bağıl yoğunluk, L m, Q m3/h, D mm)
# Orta basınç (100 mbar üstü) bu eklentide hesaplanmaz; uyarı verilir.
def _dusum_dogrusal(q: float, l: float, d_mm: float, dens: float) -> float:
    return 23200.0 * dens * l * q ** 1.82 / d_mm ** 4.82


def _cap_dogrusal(q: float, l: float, dp: float, dens: float) -> float:
    return (23200.0 * dens * l * q ** 1.82 / dp) ** (1.0 / 4.82)


def _hiz(q_m3h: float, d_mm: float, p_mbar: float | None) -> float:
    """Boru içindeki gerçek hız m/s: standart debi, işletme basıncına göre sıkıştırılır (mutlak basınç = 1013 mbar atmosfer + etkin)."""
    pabs = 1013.0 + (p_mbar or 0.0)
    q_gercek = q_m3h * 1013.0 / pabs / 3600.0
    return q_gercek / (math.pi * (d_mm / 1000.0) ** 2 / 4.0)


def _uyari(p_mbar: float | None) -> str:
    if p_mbar is not None and p_mbar > 100.0:
        return " İşletme basıncı 100 mbar üzerinde: bu eşitlik düşük basınç içindir, orta basınçta kare farkı yöntemiyle kontrol et."
    return ""


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "cihaz_debisi":
            guc = _n(p, "guc_kw", "Cihaz gücü", zorunlu=True, alt=0.1, ust=100000)
            hd = _n(p, "alt_isil_deger_kwh_m3", "Alt ısıl değer", zorunlu=True, alt=5, ust=15)
            v = _n(p, "verim", "Verim", alt=0.1, ust=1.0)
            q = _debi(guc, hd, v)
            s = f"Cihaz gücü {_f(guc, 1)} kW, alt ısıl değer {_f(hd, 2)} kWh/m3"
            s += f", verim {_f(v, 2)}" if v else ", güç gaz girişi sayıldı"
            return s + f": gaz debisi {_f(q, 3)} m3/h. Değerler senin verdiklerindir. Ön hesaptır."

        if islem == "toplam_debi":
            hd = _n(p, "alt_isil_deger_kwh_m3", "Alt ısıl değer", zorunlu=True, alt=5, ust=15)
            liste = _liste(p, "cihazlar")
            if not liste:
                raise _Hata("Cihaz listesi gerekli; hesap yapılamadı.")
            psi = _n(p, "es_zamanlilik", "Eş zamanlılık", varsayilan=1.0, alt=0.05, ust=1)
            toplam = 0.0
            parcalar = []
            for i, c in enumerate(liste, 1):
                if not isinstance(c, dict):
                    raise _Hata(f"{i}. cihaz bilgisi geçersiz; hesap yapılamadı.")
                ad = str(c.get("ad") or f"{i}. cihaz")
                adet = _n(c, "adet", f"{ad} adedi", zorunlu=True, alt=0, ust=100000)
                g = _n(c, "guc_kw", f"{ad} gücü", zorunlu=True, alt=0.1, ust=100000)
                v = _n(c, "verim", f"{ad} verimi", alt=0.1, ust=1.0)
                q = adet * _debi(g, hd, v)
                toplam += q
                parcalar.append(f"{_f(adet, 0)} {ad} {_f(q, 2)}")
            hesap = toplam * psi
            return (f"Bağlı toplam debi {_f(toplam, 2)} m3/h ({'; '.join(parcalar)}), eş zamanlılık {_f(psi, 2)}: hesap debisi {_f(hesap, 2)} m3/h. "
                    "Eş zamanlılık ve ısıl değer senin verdiğin değerlerdir. Ön hesaptır.")

        if islem == "boru_cap":
            q = _n(p, "debi_m3h", "Debi", zorunlu=True, alt=0.01, ust=1000000)
            l = _n(p, "uzunluk_m", "Boru boyu", zorunlu=True, alt=0.1, ust=100000)
            dp = _n(p, "izin_dusum_mbar", "İzin verilen basınç düşümü", zorunlu=True, alt=0.01, ust=1000)
            dens = _n(p, "bagil_yogunluk", "Bağıl yoğunluk", varsayilan=0.6, alt=0.4, ust=1.5)
            pr = _n(p, "calisma_basinci_mbar", "İşletme basıncı", alt=1, ust=100000)
            d = _cap_dogrusal(q, l, dp, dens)
            s = (f"Debi {_f(q, 2)} m3/h, eşdeğer boy {_f(l, 1)} m, izin verilen düşüm {_f(dp, 2)} mbar, bağıl yoğunluk {_f(dens, 2)}: "
                 f"en küçük iç çap {_f(d, 1)} mm (Renouard doğrusal denklem).")
            vmax = _n(p, "max_hiz_ms", "En yüksek hız", varsayilan=20.0, alt=1, ust=100)
            v = _hiz(q, d, pr)
            s += f" Bu çapta gaz hızı yaklaşık {_f(v, 1)} m/s" + (f", sınır {_f(vmax, 0)} m/s üzerinde; daha büyük çap seç." if v > vmax else ".")
            return s + " Bundan büyük iç çaplı en yakın standart boyutu kataloğdan seç." + _uyari(pr) + " Ön boyutlandırmadır."

        if islem == "basinc_dusumu":
            q = _n(p, "debi_m3h", "Debi", zorunlu=True, alt=0.01, ust=1000000)
            l = _n(p, "uzunluk_m", "Boru boyu", zorunlu=True, alt=0.1, ust=100000)
            d = _n(p, "ic_cap_mm", "İç çap", zorunlu=True, alt=5, ust=1000)
            dens = _n(p, "bagil_yogunluk", "Bağıl yoğunluk", varsayilan=0.6, alt=0.4, ust=1.5)
            pr = _n(p, "calisma_basinci_mbar", "İşletme basıncı", alt=1, ust=100000)
            dp = _dusum_dogrusal(q, l, d, dens)
            v = _hiz(q, d, pr)
            s = f"Debi {_f(q, 2)} m3/h, iç çap {_f(d, 1)} mm, eşdeğer boy {_f(l, 1)} m: basınç düşümü {_f(dp, 2)} mbar, gaz hızı yaklaşık {_f(v, 1)} m/s."
            izin = _n(p, "izin_dusum_mbar", "İzin verilen basınç düşümü", alt=0.01, ust=1000)
            if izin is not None:
                s += f" İzin verilen {_f(izin, 2)} mbar için " + ("uygundur." if dp <= izin else "YETERSİZ, daha büyük çap seç.")
            return s + _uyari(pr) + " Renouard doğrusal denklemiyle ön hesaptır."

        if islem == "gaz_hizi":
            q = _n(p, "debi_m3h", "Debi", zorunlu=True, alt=0.01, ust=1000000)
            d = _n(p, "ic_cap_mm", "İç çap", zorunlu=True, alt=5, ust=1000)
            pr = _n(p, "calisma_basinci_mbar", "İşletme basıncı", alt=0, ust=100000)
            v = _hiz(q, d, pr)
            vmax = _n(p, "max_hiz_ms", "En yüksek hız", varsayilan=20.0, alt=1, ust=100)
            return (f"Debi {_f(q, 2)} m3/h, iç çap {_f(d, 1)} mm, işletme basıncı {_f(pr or 0, 0)} mbar: gaz hızı yaklaşık {_f(v, 1)} m/s"
                    + (f", sınır {_f(vmax, 0)} m/s üzerinde." if v > vmax else f", sınır {_f(vmax, 0)} m/s altında.") + " Ön hesaptır.")

        if islem == "sayac_secimi":
            q = _n(p, "debi_m3h", "Hesap debisi", zorunlu=True, alt=0.01, ust=1000000)
            seri = _liste(p, "sayac_serisi")
            if not seri:
                raise _Hata("Sayaç serisi gerekli (ad ve en_fazla_m3h); kapasiteleri kataloğundan ver. Hesap yapılamadı.")
            adaylar = []
            for i, s_ in enumerate(seri, 1):
                if not isinstance(s_, dict):
                    raise _Hata(f"{i}. sayaç bilgisi geçersiz; hesap yapılamadı.")
                ad = str(s_.get("ad") or f"{i}. sayaç")
                adaylar.append((_n(s_, "en_fazla_m3h", f"{ad} en büyük debisi", zorunlu=True, alt=0.01, ust=1000000), ad, _n(s_, "en_az_m3h", f"{ad} en küçük debisi", alt=0, ust=1000000)))
            adaylar.sort()
            for emax, ad, emin in adaylar:
                if emax >= q:
                    s = f"Hesap debisi {_f(q, 2)} m3/h: {ad} sayaç yeterli (en büyük debi {_f(emax, 1)} m3/h, doluluk yüzde {_f(q / emax * 100, 0)})."
                    if emin is not None and q < emin:
                        s += f" Dikkat: debi sayacın en küçük debisinin ({_f(emin, 2)} m3/h) altında."
                    return s + " Kapasiteler senin verdiğin kataloğa aittir. Dağıtım şirketi sayaç seçimini kendi kurallarına göre onaylar."
            return f"Hesap debisi {_f(q, 2)} m3/h verdiğin sayaçların hiçbirine sığmıyor; en büyüğü {_f(adaylar[-1][0], 1)} m3/h ({adaylar[-1][1]}). Daha büyük sayaç ya da birden çok sayaç gerekir."

        return "Geçerli bir işlem belirlenemedi. İşlemler: cihaz_debisi, toplam_debi, boru_cap, basinc_dusumu, gaz_hizi, sayac_secimi."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
