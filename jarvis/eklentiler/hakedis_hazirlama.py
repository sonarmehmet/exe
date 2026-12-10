"""Hakediş hazırlama: kümülatif hakediş cetveli, kesintiler, net ödeme ve fiyat farkı (S059)."""

from __future__ import annotations

import json
import math
import re

PLUGIN = {
    "name": "hakedis_hazirlama",
    "description": (
        "Yapım işi hakediş hesabı. islem=cetvel: kalemler [{poz, ad, birim, sozlesme_miktari, birim_fiyat, onceki_miktar, bu_donem_miktari}] ile kümülatif miktar, "
        "bu dönem ve önceki tutarlar, sözleşme miktarını aşan kalem uyarısı; isteğe bağlı fiyat_farki tutarı, kdv_orani, kesintiler [{ad, oran (bu dönem tutarının yüzdesi) ya da tutar}] ve avans_mahsubu ile net ödenecek tutar. "
        "islem=fiyat_farki: Fark = hakediş tutarı x (Pn - 1), Pn = a + b1 x (I1/Io1) + b2 x (I2/Io2) + ... ; a sabit katsayı, b katsayıları ve endeksler (güncel ve temel) sendendir, katsayı toplamı 1 olmalıdır. "
        "Örnekler: 'beton 120 m3 sözleşme önceki 40 bu dönem 30 birim fiyat 3000 hakediş', 'a 0,10 b1 0,40 işçilik endeksi 120 temel 100 b2 0,50 demir 130 temel 100 hakediş tutarı 500000 fiyat farkı'. "
        "Birim fiyatlar sözleşmeden, KDV, damga, stopaj ve teminat kesinti oranları ve fiyat farkı katsayıları ihale dokümanından gelir; hiçbir oran ya da fiyatı uydurmam, verilmeyen kesinti uygulanmaz. "
        "Hesap ön kontroldür; resmi hakediş raporu için idarenin formatı ve mevzuat esas alınmalıdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["cetvel", "fiyat_farki"], "description": "Yapılacak işlem."},
            "kalemler": {"type": "array", "description": "Hakediş kalemleri.", "items": {"type": "object"}},
            "fiyat_farki": {"type": "number", "description": "Cetvelde bu dönem fiyat farkı tutarı (isteğe bağlı)."},
            "kdv_orani": {"type": "number", "description": "KDV yüzdesi (verilmezse eklenmez); bu dönem tutarı ve fiyat farkı üzerinden."},
            "kesintiler": {"type": "array", "description": "Kesintiler [{ad, oran} ya da {ad, tutar}]; oran bu dönem tutarının (fiyat farkı hariç) yüzdesidir.", "items": {"type": "object"}},
            "avans_mahsubu": {"type": "number", "description": "Bu hakedişte mahsup edilecek avans tutarı."},
            "onceki_odeme": {"type": "number", "description": "Bilgi için: önceki hakedişlerde ödenen toplam net tutar."},
            "a": {"type": "number", "description": "Fiyat farkında sabit katsayı a."},
            "katsayilar": {"type": "array", "description": "Fiyat farkı girdileri [{ad, b, endeks, temel_endeks}].", "items": {"type": "object"}},
            "hakedis_tutari": {"type": "number", "description": "Fiyat farkı hesaplanacak dönem hakediş tutarı."},
            "para_birimi": {"type": "string", "description": "Para birimi, ör. TL."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _s(v, etiket: str, *, alt=0.0, ust=1e13, zorunlu=False, varsayilan=None, pozitif=False):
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


def _t(v) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(v or "")).strip()[:60]


def _liste(v, ad: str):
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata(f"{ad} geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(v, list) or not v:
        raise _Hata(f"{ad} listesi gerekli; hesap yapılamadı.")
    if len(v) > 1000:
        raise _Hata(f"{ad} en çok 1000 satır olabilir; hesap yapılamadı.")
    for i, r in enumerate(v, 1):
        if not isinstance(r, dict):
            raise _Hata(f"{ad} {i}. satır nesne biçiminde olmalı; hesap yapılamadı.")
    return v


def _pb(p) -> str:
    pb = re.sub(r"[^A-Za-zÇĞİÖŞÜçğıöşü€$£ ]", "", str(p.get("para_birimi") or "")).strip()[:8]
    return (" " + pb) if pb else ""


def _cetvel(p: dict) -> str:
    kal = _liste(p.get("kalemler"), "Kalemler")
    pbk = _pb(p)
    satirlar = []
    uyar = []
    bu_toplam = onceki_toplam = 0.0
    for i, k in enumerate(kal, 1):
        poz = _t(k.get("poz")) or f"K{i}"
        ad = _t(k.get("ad"))
        et = f"Kalem {poz}"
        bf = _s(k.get("birim_fiyat"), f"{et} birim fiyat", zorunlu=True)
        onc = _s(k.get("onceki_miktar"), f"{et} önceki miktar", varsayilan=0.0)
        bu = _s(k.get("bu_donem_miktari"), f"{et} bu dönem miktarı", varsayilan=0.0, alt=-1e13)
        soz = _s(k.get("sozlesme_miktari"), f"{et} sözleşme miktarı")
        kum = onc + bu
        if kum < -1e-9:
            raise _Hata(f"{et} için kümülatif miktar eksiye düşüyor; hesap yapılamadı.")
        bt, ot = bu * bf, onc * bf
        bu_toplam += bt
        onceki_toplam += ot
        birim = _t(k.get("birim"))
        s = f"{poz} {ad}: kümülatif {_f(kum, 3)} {birim}".rstrip() + f" (önceki {_f(onc, 3)}, bu dönem {_f(bu, 3)}), birim fiyat {_f(bf)}, bu dönem tutarı {_f(bt)}, kümülatif tutar {_f(kum * bf)}"
        if soz is not None:
            s += f", gerçekleşme yüzde {_f(kum / soz * 100.0, 1)}" if soz > 0 else ""
            if soz > 0 and kum > soz + 1e-9:
                uyar.append(f"{poz} kalemi sözleşme miktarını aşıyor (kümülatif {_f(kum, 3)}, sözleşme {_f(soz, 3)}); iş artışı onayı gerekebilir")
        satirlar.append(s)
    cikti = f"Hakediş cetveli, {len(kal)} kalem:\n" + "\n".join(satirlar) + "\n"
    cikti += f"Önceki hakedişler toplamı {_f(onceki_toplam)}{pbk}; bu dönem tutarı {_f(bu_toplam)}{pbk}; kümülatif {_f(onceki_toplam + bu_toplam)}{pbk}."
    ff = _s(p.get("fiyat_farki"), "Fiyat farkı", alt=-1e13, varsayilan=0.0)
    brut = bu_toplam + ff
    if ff:
        cikti += f" Fiyat farkı {_f(ff)}{pbk}; fiyat farkı dahil {_f(brut)}{pbk}."
    kdv = _s(p.get("kdv_orani"), "KDV oranı", ust=100.0)
    kdvt = brut * kdv / 100.0 if kdv else 0.0
    if kdv:
        cikti += f"\nKDV yüzde {_f(kdv, 1)}: {_f(kdvt)}{pbk}; KDV dahil {_f(brut + kdvt)}{pbk}."
    else:
        cikti += "\nKDV oranı verilmedi, eklenmedi."
    kes_top = 0.0
    kl = p.get("kesintiler")
    if kl not in (None, "", []):
        for i, r in enumerate(_liste(kl, "Kesintiler"), 1):
            ad = _t(r.get("ad")) or f"Kesinti {i}"
            oran = _s(r.get("oran"), f"{ad} oranı", ust=100.0)
            tut = _s(r.get("tutar"), f"{ad} tutarı")
            if oran is None and tut is None:
                raise _Hata(f"{ad} için oran ya da tutar gerekli; hesap yapılamadı.")
            v = tut if tut is not None else bu_toplam * oran / 100.0
            kes_top += v
            cikti += f"\nKesinti {ad}: {_f(v)}{pbk}" + (f" (bu dönem tutarının yüzde {_f(oran, 3)} i)" if tut is None else "")
    av = _s(p.get("avans_mahsubu"), "Avans mahsubu", varsayilan=0.0)
    if av:
        cikti += f"\nAvans mahsubu: {_f(av)}{pbk}"
    net = brut + kdvt - kes_top - av
    cikti += f"\nNet ödenecek tutar: {_f(net)}{pbk} (fiyat farkı dahil tutar + KDV - kesintiler - avans)."
    onc = _s(p.get("onceki_odeme"), "Önceki ödeme", varsayilan=None)
    if onc is not None:
        cikti += f" Önceki hakedişlerde ödenen {_f(onc)}{pbk} ile toplam ödeme {_f(onc + net)}{pbk}."
    if net < 0:
        cikti += " Uyarı: net tutar eksi, kesintiler ve avans mahsubu bu dönem tutarını aşıyor."
    for u in uyar[:10]:
        cikti += "\nUyarı: " + u + "."
    return cikti + "\nÖn kontrol hesabıdır; resmi hakediş raporu için idarenin formatı ve mevzuat esas alınmalıdır."


def _fiyat_farki(p: dict) -> str:
    a = _s(p.get("a"), "Sabit katsayı a", zorunlu=True, ust=1.0)
    kat = _liste(p.get("katsayilar"), "Katsayılar")
    A = _s(p.get("hakedis_tutari"), "Hakediş tutarı", zorunlu=True)
    pbk = _pb(p)
    toplam_b = 0.0
    pn = a
    satirlar = []
    for i, r in enumerate(kat, 1):
        ad = _t(r.get("ad")) or f"Girdi {i}"
        b = _s(r.get("b"), f"{ad} katsayısı b", zorunlu=True, ust=1.0)
        e = _s(r.get("endeks"), f"{ad} güncel endeks", zorunlu=True, pozitif=True)
        e0 = _s(r.get("temel_endeks"), f"{ad} temel endeks", zorunlu=True, pozitif=True)
        toplam_b += b
        pn += b * e / e0
        satirlar.append(f"{ad}: b {_f(b, 3)}, endeks oranı {_f(e / e0, 4)}, katkı {_f(b * e / e0, 4)}")
    if abs(a + toplam_b - 1.0) > 0.005:
        raise _Hata(f"a ile b katsayılarının toplamı 1 olmalı (şimdi {_f(a + toplam_b, 3)}); hesap yapılamadı.")
    fark = A * (pn - 1.0)
    return ("Fiyat farkı hesabı:\n" + "\n".join(satirlar) + f"\na {_f(a, 3)}; Pn = {_f(pn, 4)}; Pn - 1 = {_f(pn - 1.0, 4)}. "
            f"Hakediş tutarı {_f(A)}{pbk}: fiyat farkı {_f(fark)}{pbk}" + (" (eksi: fiyat farkı kesintisi)" if fark < 0 else "") + ". "
            "Formül Fark = An x (Pn - 1); katsayılar ve endeksler sözleşme ve ihale dokümanından alınmalı, endeks ayı ve fiyat farkı esasları (ör. sınır değer) idarenin hükmüne göre kontrol edilmelidir. Ön hesaptır.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"cetvel": _cetvel, "fiyat_farki": _fiyat_farki}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: cetvel, fiyat_farki."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
