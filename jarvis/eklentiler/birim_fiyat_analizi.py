"""Birim fiyat analizi: malzeme, işçilik, makine, nakliye girdilerinden poz birim fiyatı; genel gider ve kâr (S058)."""

from __future__ import annotations

import json
import math
import re

PLUGIN = {
    "name": "birim_fiyat_analizi",
    "description": (
        "Birim fiyat analiz formu hesaplar. Girdi grupları: malzeme, iscilik, makine, nakliye; her satır {ad, birim, miktar, fiyat, fire} (fiyat birim başına; işçilik ve makinede miktar saat, fiyat saat ücreti; fire yüzdesi miktarı artırır). "
        "Doğrudan maliyet = tüm grupların toplamı; genel gider yüzdesi doğrudan maliyete, kâr yüzdesi (doğrudan maliyet + genel gider) toplamına uygulanır; birim fiyat bunların toplamıdır. "
        "analiz_miktari (ör. 1 m3, 100 m2) için hazırlanan analiz formu çıkar; is_miktari verilirse toplam tutar da hesaplanır. Grupların payı yüzde olarak verilir. "
        "Örnekler: 'C25 beton 1 m3 çimento 350 kg, kum, çakıl, işçilik 1,2 saat, genel gider 10 kâr 15', 'duvar örme analizi', 'tuğla fire yüzde 5'. "
        "Tüm fiyatlar, işçilik ve makine saat ücretleri, genel gider ve kâr yüzdeleri sendendir (kurum birim fiyat kitabı, teklif ya da piyasa araştırması); hiçbir fiyatı ya da oranı uydurmam, verilmeyen yüzde uygulanmaz. "
        "Girilen miktarlar (rendiman, sarfiyat) analiz birimi içindir; ön maliyettir, ihale ve hakediş için resmi analizle karşılaştır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["analiz"], "description": "İşlem; yalnız analiz (varsayılan)."},
            "poz_adi": {"type": "string", "description": "Poz adı, ör. C25 hazır beton dökümü."},
            "analiz_birimi": {"type": "string", "description": "Analiz birimi, ör. m3, m2, adet."},
            "analiz_miktari": {"type": "number", "description": "Analizin yapıldığı miktar (varsayılan 1)."},
            "malzeme": {"type": "array", "description": "Malzeme satırları [{ad, birim, miktar, fiyat, fire}].", "items": {"type": "object"}},
            "iscilik": {"type": "array", "description": "İşçilik satırları [{ad, miktar (saat), fiyat (saat ücreti)}].", "items": {"type": "object"}},
            "makine": {"type": "array", "description": "Makine satırları [{ad, miktar (saat), fiyat (saat ücreti)}].", "items": {"type": "object"}},
            "nakliye": {"type": "array", "description": "Nakliye satırları [{ad, birim, miktar, fiyat}].", "items": {"type": "object"}},
            "genel_gider": {"type": "number", "description": "Genel gider yüzdesi (verilmezse uygulanmaz)."},
            "kar": {"type": "number", "description": "Kâr yüzdesi (verilmezse uygulanmaz)."},
            "is_miktari": {"type": "number", "description": "İş miktarı (analiz birimi cinsinden); verilirse toplam tutar hesaplanır."},
            "para_birimi": {"type": "string", "description": "Para birimi, ör. TL."},
        },
        "required": [],
    },
}


class _Hata(Exception):
    pass


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _s(v, etiket: str, *, alt=0.0, ust=1e12, zorunlu=False, varsayilan=None, pozitif=False):
    if v is None or (isinstance(v, str) and not v.strip()):
        if zorunlu:
            raise _Hata(f"{etiket} gerekli; hesap yapılamadı.")
        return varsayilan
    if isinstance(v, bool):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    try:
        x = float(str(v).strip().replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if not math.isfinite(x) or x > ust or x < alt or (pozitif and x <= 0):
        raise _Hata(f"{etiket} geçerli aralıkta olmalı; hesap yapılamadı.")
    return x


def _temiz(t) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(t or "")).strip()[:60]


def _liste(v, ad: str):
    if v is None or v == "":
        return []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata(f"{ad} geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(v, list) or len(v) > 500:
        raise _Hata(f"{ad} en çok 500 satırlık bir liste olmalı; hesap yapılamadı.")
    return v


_GRUPLAR = [("malzeme", "Malzeme"), ("iscilik", "İşçilik"), ("makine", "Makine"), ("nakliye", "Nakliye")]


def _analiz(p: dict) -> str:
    ad = _temiz(p.get("poz_adi")) or "Poz"
    birim = _temiz(p.get("analiz_birimi")) or "birim"
    am = _s(p.get("analiz_miktari"), "Analiz miktarı", varsayilan=1.0, pozitif=True)
    gg = _s(p.get("genel_gider"), "Genel gider yüzdesi", ust=1000.0)
    kar = _s(p.get("kar"), "Kâr yüzdesi", ust=1000.0)
    pb = re.sub(r"[^A-Za-zÇĞİÖŞÜçğıöşü€$£ ]", "", str(p.get("para_birimi") or "")).strip()[:8]
    pbk = (" " + pb) if pb else ""
    satirlar = []
    toplamlar = {}
    adet = 0
    for anahtar, etiket in _GRUPLAR:
        t = 0.0
        for i, r in enumerate(_liste(p.get(anahtar), etiket), 1):
            if not isinstance(r, dict):
                raise _Hata(f"{etiket} {i}. satır {{ad, birim, miktar, fiyat}} biçiminde olmalı; hesap yapılamadı.")
            rad = _temiz(r.get("ad")) or f"{etiket} {i}"
            et = f"{etiket} {i}. satır ({rad})"
            mik = _s(r.get("miktar"), f"{et} miktar", zorunlu=True)
            fiy = _s(r.get("fiyat") if r.get("fiyat") not in (None, "") else r.get("birim_fiyat"), f"{et} fiyat", zorunlu=True)
            fire = _s(r.get("fire"), f"{et} fire", ust=100.0, varsayilan=0.0)
            mk = mik * (1.0 + fire / 100.0)
            tut = mk * fiy
            t += tut
            adet += 1
            rb = _temiz(r.get("birim"))
            satirlar.append(f"{etiket} {rad}: {_f(mk, 3)} {rb}".rstrip() + f" x {_f(fiy)} = {_f(tut)}" + (f" (fire yüzde {_f(fire, 1)} dahil)" if fire else ""))
        toplamlar[anahtar] = t
    if adet == 0:
        raise _Hata("En az bir malzeme, işçilik, makine ya da nakliye satırı gerekli; hesap yapılamadı.")
    dogrudan = sum(toplamlar.values())
    ggt = dogrudan * gg / 100.0 if gg else 0.0
    kt = (dogrudan + ggt) * kar / 100.0 if kar else 0.0
    toplam = dogrudan + ggt + kt
    bf = toplam / am
    pay = ", ".join(f"{e} yüzde {_f(toplamlar[a] / dogrudan * 100.0, 1)}" for a, e in _GRUPLAR if toplamlar[a] > 0) if dogrudan > 0 else "maliyet sıfır"
    s = f"{ad} birim fiyat analizi ({_f(am, 3)} {birim} için):\n" + "\n".join(satirlar) + "\n"
    s += "Gruplar: " + ", ".join(f"{e} {_f(toplamlar[a])}" for a, e in _GRUPLAR if a in toplamlar and toplamlar[a] > 0) + f". Doğrudan maliyet {_f(dogrudan)}{pbk}. Payları: {pay}.\n"
    s += (f"Genel gider yüzde {_f(gg, 2)}: {_f(ggt)}. " if gg else "Genel gider yüzdesi verilmedi, uygulanmadı. ")
    s += (f"Kâr yüzde {_f(kar, 2)} (doğrudan maliyet + genel gider üzerinden): {_f(kt)}. " if kar else "Kâr yüzdesi verilmedi, uygulanmadı. ")
    s += f"Analiz toplamı {_f(toplam)}{pbk}; birim fiyat {_f(bf)}{pbk} / {birim}."
    im = _s(p.get("is_miktari"), "İş miktarı", pozitif=True)
    if im is not None:
        s += f" İş miktarı {_f(im, 3)} {birim}: tutar {_f(im * bf)}{pbk}."
    return s + " Fiyatlar ve oranlar girdiğin değerlerdir, ön maliyettir."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        return _analiz(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
