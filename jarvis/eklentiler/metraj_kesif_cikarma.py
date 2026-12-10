"""Metraj ve keşif: kalem kalem miktar (adet x boy x en x yükseklik), düşülen boşluklar, poz toplamları, birim fiyat çarpımı, CSV (S057)."""

from __future__ import annotations

import csv
import json
import math
import re
from pathlib import Path

PLUGIN = {
    "name": "metraj_kesif_cikarma",
    "description": (
        "Metraj cetveli ve keşif özeti hazırlar. islem=miktar: tek kalem için adet x boy x en x yükseklik (benzer sayısı, fire yüzdesi) miktarı. "
        "islem=kesif: kalemler listesi [{poz, ad, birim, adet, boy, en, yukseklik, benzer, miktar, dus, fire, birim_fiyat}] ile aynı poz altında toplanan miktar, "
        "düşülecek boşluk (kapı, pencere: dus=true), birim fiyatla tutar, toplam, isteğe bağlı KDV ve CSV çıktısı (Excel'de açılır, noktalı virgül ayraçlı). "
        "Örnekler: 'duvar 12 m boy 3 m yükseklik 0,2 m kalınlık beton miktarı', 'kalemler poz 1 radye beton m3 10x8x0,5 birim fiyat 3000 keşif', "
        "'pencere boşluğu düş 2 adet 1,2 x 1,4'. "
        "Birim fiyatlar, fire oranı ve KDV oranı sendendir (güncel birim fiyat kitabı, teklif ya da tedarikçi fiyatı); fiyat ya da vergi oranı uydurmam, verilmeyen kalem için tutar hesaplamam. "
        "Boy, en ve yükseklik metre, alan metrekare, hacim metreküptür; birimle ölçü sayısı uyuşmuyorsa uyarı veririm. Çıktı ön metrajdır, projeden kontrol edilmelidir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["miktar", "kesif"], "description": "Tek kalem miktarı ya da kalemli keşif."},
            "adet": {"type": "number", "description": "miktar işleminde adet (varsayılan 1)."},
            "boy": {"type": "number", "description": "miktar işleminde boy, m."},
            "en": {"type": "number", "description": "miktar işleminde en ya da kalınlık, m."},
            "yukseklik": {"type": "number", "description": "miktar işleminde yükseklik, m."},
            "benzer": {"type": "number", "description": "miktar işleminde benzer (aynı) eleman sayısı."},
            "fire": {"type": "number", "description": "miktar işleminde fire yüzdesi."},
            "kalemler": {"type": "array", "description": "Keşif kalemleri: [{poz, ad, birim, adet, boy, en, yukseklik, benzer, miktar, dus, fire, birim_fiyat}].", "items": {"type": "object"}},
            "kdv_orani": {"type": "number", "description": "KDV yüzdesi (verirsen genel toplama eklenir; vermezsen eklenmez)."},
            "para_birimi": {"type": "string", "description": "Tutar yanında yazılacak para birimi, ör. TL."},
            "csv_dosya": {"type": "string", "description": "Keşif tablosunu yazmak için CSV dosya adı ya da yolu (isteğe bağlı)."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan CSV nin üzerine yazmaya izin ver. Varsayılan hayır."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _say(v, etiket: str, *, alt=None, ust=1e12, zorunlu=False, varsayilan=None, pozitif=False):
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
    if not math.isfinite(x) or abs(x) > ust or (pozitif and x <= 0) or (alt is not None and x < alt):
        raise _Hata(f"{etiket} geçerli aralıkta olmalı; hesap yapılamadı.")
    return x


_BIRIM_OLCU = {"m": 1, "mt": 1, "m2": 2, "m²": 2, "m3": 3, "m³": 3, "adet": 0, "ad": 0, "ad.": 0, "takim": 0, "takım": 0, "kg": None, "ton": None, "lt": None, "sa": None, "gün": None, "gun": None}


def _norm_birim(b) -> str:
    return str(b or "").strip().lower().replace("²", "2").replace("³", "3")


def _miktar_hesapla(k: dict, etiket: str):
    """(net miktar, kullanılan ölçü sayısı, uyarılar) döndürür. Düşme işareti burada uygulanmaz."""
    uyar = []
    dogrudan = _say(k.get("miktar"), f"{etiket} miktar", alt=0.0)
    adet = _say(k.get("adet"), f"{etiket} adet", alt=0.0)
    benzer = _say(k.get("benzer"), f"{etiket} benzer", alt=0.0)
    olc = []
    for ad in ("boy", "en", "yukseklik"):
        v = _say(k.get(ad), f"{etiket} {ad}", alt=0.0)
        if v is not None:
            olc.append(v)
    if dogrudan is not None:
        q = dogrudan * (adet if adet is not None else 1.0) * (benzer if benzer is not None else 1.0)
        n = 0
    else:
        if not olc and adet is None and benzer is None:
            raise _Hata(f"{etiket} için miktar, adet ya da ölçü (boy, en, yükseklik) gerekli; hesap yapılamadı.")
        q = (adet if adet is not None else 1.0) * (benzer if benzer is not None else 1.0)
        for v in olc:
            q *= v
        n = len(olc)
    fire = _say(k.get("fire"), f"{etiket} fire", alt=0.0, ust=100.0)
    if fire:
        q *= 1.0 + fire / 100.0
    return q, n, uyar


def _miktar(p: dict) -> str:
    k = {a: p.get(a) for a in ("adet", "boy", "en", "yukseklik", "benzer", "fire")}
    q, n, _u = _miktar_hesapla(k, "Kalem")
    parcalar = []
    if k["adet"] is not None:
        parcalar.append(f"adet {_f(float(str(k['adet']).replace(',', '.')), 3)}")
    if k["benzer"] is not None:
        parcalar.append(f"benzer {_f(float(str(k['benzer']).replace(',', '.')), 3)}")
    for ad in ("boy", "en", "yukseklik"):
        if k[ad] is not None:
            parcalar.append(f"{ad} {_f(float(str(k[ad]).replace(',', '.')), 3)} m")
    if k["fire"]:
        parcalar.append(f"fire yüzde {_f(float(str(k['fire']).replace(',', '.')), 1)}")
    tur = {0: "adet ya da sayı", 1: "uzunluk m", 2: "alan m2", 3: "hacim m3"}.get(n, "sayı")
    return f"Miktar {_f(q, 3)} ({tur}); hesap: " + " x ".join(parcalar) + ". Ön metrajdır, projeden kontrol et."


def _liste(v, ad: str):
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata(f"{ad} geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(v, list) or not v:
        raise _Hata(f"{ad} listesi gerekli; hesap yapılamadı.")
    if len(v) > 2000:
        raise _Hata(f"{ad} listesi en çok 2000 kalem olabilir; hesap yapılamadı.")
    return v


def _kesif(p: dict) -> str:
    kal = _liste(p.get("kalemler"), "Kalemler")
    kdv = _say(p.get("kdv_orani"), "KDV oranı", alt=0.0, ust=100.0)
    pb = re.sub(r"[^A-Za-zÇĞİÖŞÜçğıöşü€$£ ]", "", str(p.get("para_birimi") or "")).strip()[:8]
    pbk = (" " + pb) if pb else ""
    gruplar: dict = {}
    sira = []
    uyarilar = []
    for i, k in enumerate(kal, 1):
        if not isinstance(k, dict):
            raise _Hata(f"{i}. kalem {{poz, ad, birim, ...}} biçiminde olmalı; hesap yapılamadı.")
        poz = str(k.get("poz") if k.get("poz") not in (None, "") else f"K{i}").strip()[:30]
        ad = re.sub(r"[|#*\t\n]+", " ", str(k.get("ad") or "").strip())[:80]
        birim = _norm_birim(k.get("birim"))
        et = f"{i}. kalem ({ad or poz})"
        q, n, _u = _miktar_hesapla(k, et)
        dus = bool(k.get("dus")) and str(k.get("dus")).strip().lower() not in ("false", "hayır", "hayir", "0", "no")
        if dus:
            q = -q
        bf = _say(k.get("birim_fiyat"), f"{et} birim fiyat", alt=0.0)
        beklenen = _BIRIM_OLCU.get(birim, "?")
        if k.get("miktar") in (None, "") and beklenen not in (None, "?") and n != beklenen:
            uyarilar.append(f"{et}: birim {birim or 'belirtilmedi'} için {beklenen} ölçü beklenir, {n} ölçü verilmiş (adet ve benzer sayılmaz)")
        g = gruplar.get(poz)
        if g is None:
            g = {"poz": poz, "ad": ad, "birim": birim, "q": 0.0, "bf": bf, "satir": 0, "dus": 0.0}
            gruplar[poz] = g
            sira.append(poz)
        else:
            if birim and g["birim"] and birim != g["birim"]:
                raise _Hata(f"Poz {poz} için farklı birimler var ({g['birim']} ve {birim}); aynı pozu aynı birimle gir. Hesap yapılamadı.")
            if not g["birim"] and birim:
                g["birim"] = birim
            if not g["ad"] and ad:
                g["ad"] = ad
            if bf is not None:
                if g["bf"] is not None and abs(g["bf"] - bf) > 1e-9:
                    raise _Hata(f"Poz {poz} için farklı birim fiyatlar var ({_f(g['bf'])} ve {_f(bf)}); tek fiyat ver. Hesap yapılamadı.")
                g["bf"] = bf
        g["q"] += q
        if dus:
            g["dus"] += -q
        g["satir"] += 1
    satirlar = []
    toplam = 0.0
    fiyatsiz = []
    negatif = []
    for poz in sira:
        g = gruplar[poz]
        q = round(g["q"], 6)
        if q < -1e-9:
            negatif.append(poz)
        s = f"Poz {poz} {g['ad']}: {_f(q, 3)} {g['birim']}".rstrip()
        if g["dus"]:
            s += f" (düşülen {_f(g['dus'], 3)})"
        if g["bf"] is not None:
            tut = q * g["bf"]
            g["tutar"] = tut
            toplam += tut
            s += f", birim fiyat {_f(g['bf'])}, tutar {_f(tut)}{pbk}"
        else:
            g["tutar"] = None
            fiyatsiz.append(poz)
        satirlar.append(s)
    cikti = f"Keşif özeti, {len(sira)} poz ({len(kal)} satırdan):\n" + "\n".join(satirlar)
    fiyatli = len(sira) - len(fiyatsiz)
    if fiyatli:
        cikti += f"\nToplam (fiyatı verilen {fiyatli} poz): {_f(toplam)}{pbk}"
        if kdv is not None:
            kk = toplam * kdv / 100.0
            cikti += f"\nKDV yüzde {_f(kdv, 1)}: {_f(kk)}{pbk}; KDV dahil genel toplam {_f(toplam + kk)}{pbk}"
    if fiyatsiz:
        cikti += "\nBirim fiyatı verilmediği için tutarı hesaplanmayan pozlar: " + ", ".join(fiyatsiz) + "."
    if negatif:
        cikti += "\nUyarı: toplamı eksiye düşen pozlar: " + ", ".join(negatif) + " (düşülen miktar fazla olabilir)."
    for u in uyarilar[:10]:
        cikti += "\nUyarı: " + u + "."
    csv_yol = str(p.get("csv_dosya") or "").strip()
    if csv_yol:
        yol = Path(csv_yol).expanduser()
        if not yol.suffix:
            yol = yol.with_suffix(".csv")
        if not yol.is_absolute() and yol.parent == Path("."):
            yol = Path.home() / "JARVIS_kesif" / yol.name
        if yol.exists() and not p.get("uzerine_yaz"):
            raise _Hata(f"{yol.name} zaten var; üzerine yazmadım. Farklı ad ver ya da üzerine yazmayı iste.")
        yol.parent.mkdir(parents=True, exist_ok=True)
        with open(yol, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh, delimiter=";")
            w.writerow(["Poz", "Ad", "Birim", "Miktar", "Birim fiyat", "Tutar"])
            for poz in sira:
                g = gruplar[poz]
                w.writerow([poz, g["ad"], g["birim"], _f(round(g["q"], 6), 3), "" if g["bf"] is None else _f(g["bf"]), "" if g["tutar"] is None else _f(g["tutar"])])
            if fiyatli:
                w.writerow(["", "Toplam", "", "", "", _f(toplam)])
        cikti += f"\nTablo CSV olarak yazıldı: {yol}"
    return cikti + "\nÖn metrajdır; ölçüler projeden, birim fiyatlar güncel kaynaktan kontrol edilmelidir."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"miktar": _miktar, "kesif": _kesif, "keşif": _kesif}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: miktar, kesif."
        return fn(p)
    except _Hata as e:
        return str(e)
    except OSError as exc:
        return f"Dosya yazılamadı: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
