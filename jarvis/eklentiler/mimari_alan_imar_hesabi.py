"""Mimari alan ve imar ön hesapları: TAKS/KAKS, yapılaşma alanı, brüt-net alan, otopark, alan toplama (S022)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "mimari_alan_imar_hesabi",
    "description": (
        "Mimari alan ve imar ön hesapları. islem=taks_kaks: parsel alanı, TAKS ve KAKS'tan en çok taban alanı, emsal (toplam inşaat) alanı ve yaklaşık kat sayısı. "
        "islem=yapilasma_alani: parsel ölçüleri ve çekme mesafelerinden yapılabilir alan ve TAKS ile karşılaştırma. islem=brut_net: brüt ve net alan dönüşümü. "
        "islem=otopark: alan ya da birim sayısından gereken araç sayısı ve otopark alanı. islem=alan_toplama: kalem kalem alan toplamı, emsale dahil ve harici ayrımıyla. "
        "Örnekler: '500 m2 parselde TAKS 0,4 KAKS 1,2 ne kadar inşaat olur', 'çekme mesafeleri 5 3 3 ile yapılabilir alan', '1200 m2 brütün neti', '20 daire için otopark', 'alan tablosu topla'. "
        "TAKS, KAKS, çekme mesafeleri, otopark oranları ve emsal dışı alan kuralları imar planı ve yönetmelikten gelir, sen ver; uydurmam. "
        "Sonuç ön hesaptır; resmî değerler belediye imar durumu ve ilgili yönetmelikle doğrulanmalıdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["taks_kaks", "yapilasma_alani", "brut_net", "otopark", "alan_toplama"], "description": "Yapılacak hesap."},
            "parsel_alani_m2": {"type": "number", "description": "Parsel alanı m2."},
            "taks": {"type": "number", "description": "Taban alanı kat sayısı TAKS (0 ile 1 arası, örn. 0,4)."},
            "kaks": {"type": "number", "description": "Emsal (KAKS) değeri, örn. 1,2."},
            "kat_sayisi": {"type": "integer", "description": "Planlanan kat sayısı (kontrol için, isteğe bağlı)."},
            "emsal_harici_alan_m2": {"type": "number", "description": "Emsale girmeyen alan m2 (bodrum, sığınak, otopark vb.; yönetmelikten)."},
            "parsel_en_m": {"type": "number", "description": "Dikdörtgen parselin eni m (cephe)."},
            "parsel_boy_m": {"type": "number", "description": "Dikdörtgen parselin boyu m."},
            "on_cekme_m": {"type": "number", "description": "Ön bahçe çekme mesafesi m."},
            "arka_cekme_m": {"type": "number", "description": "Arka bahçe çekme mesafesi m."},
            "yan_cekme_m": {"type": "number", "description": "Yan bahçe çekme mesafesi m (her iki yan için aynı)."},
            "brut_m2": {"type": "number", "description": "Brüt alan m2."},
            "net_m2": {"type": "number", "description": "Net alan m2."},
            "net_brut_orani": {"type": "number", "description": "Net/brüt oranı (0 ile 1 arası, örn. 0,85). Projeden ya da hedefinden sen ver."},
            "alan_m2": {"type": "number", "description": "Otopark ihtiyacını belirleyen inşaat alanı m2."},
            "alan_basina_arac_m2": {"type": "number", "description": "Her kaç m2 için 1 araç (yönetmelikten), örn. 100."},
            "birim_sayisi": {"type": "number", "description": "Bağımsız bölüm (daire, ofis vb.) sayısı."},
            "birim_basina_arac": {"type": "number", "description": "Bağımsız bölüm başına araç sayısı (yönetmelikten)."},
            "park_yeri_alani_m2": {"type": "number", "description": "Bir park yerinin net alanı m2. Varsayılan 12,5 (2,5 x 5,0 m tipik ölçü)."},
            "arac_basi_toplam_alan_m2": {"type": "number", "description": "Manevra dahil araç başına brüt alan m2. Varsayılan 25 (yaklaşık planlama değeri)."},
            "kalemler": {
                "type": "array",
                "description": "Alan kalemleri.",
                "items": {
                    "type": "object",
                    "properties": {
                        "ad": {"type": "string", "description": "Kalem adı, örn. zemin kat."},
                        "alan_m2": {"type": "number", "description": "Bir adedin alanı m2."},
                        "adet": {"type": "number", "description": "Adet. Varsayılan 1."},
                        "emsal_harici": {"type": "boolean", "description": "Emsale girmiyorsa evet."},
                    },
                    "required": ["alan_m2"],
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


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "taks_kaks":
            a = _n(p, "parsel_alani_m2", "Parsel alanı", zorunlu=True, alt=1, ust=1e9)
            taks = _n(p, "taks", "TAKS", alt=0.01, ust=1.0)
            kaks = _n(p, "kaks", "KAKS", alt=0.01, ust=50)
            if taks is None and kaks is None:
                raise _Hata("TAKS ya da KAKS gerekli; hesap yapılamadı.")
            parcalar = [f"Parsel {_f(a, 1)} m2"]
            taban = a * taks if taks is not None else None
            emsal = a * kaks if kaks is not None else None
            if taban is not None:
                parcalar.append(f"TAKS {_f(taks)} ile en çok taban alanı {_f(taban, 1)} m2")
            if emsal is not None:
                parcalar.append(f"KAKS {_f(kaks)} ile emsal alanı {_f(emsal, 1)} m2")
            s = ", ".join(parcalar) + "."
            harici = _n(p, "emsal_harici_alan_m2", "Emsal harici alan", varsayilan=0.0, alt=0, ust=1e9)
            if emsal is not None and harici:
                s += f" Emsal harici {_f(harici, 1)} m2 eklenince toplam inşaat alanı {_f(emsal + harici, 1)} m2."
            if taban is not None and emsal is not None:
                kat = emsal / taban
                s += f" Taban alanının tamamı kullanılırsa emsal yaklaşık {_f(kat, 2)} kata yeter (tam kat sayısı {int(kat + 1e-9)})."
                ks = _n(p, "kat_sayisi", "Kat sayısı", alt=1, ust=200)
                if ks:
                    gerekli = emsal / ks
                    s += f" {int(ks)} katta kat başına ortalama {_f(gerekli, 1)} m2 düşer" + (" (taban alanı sınırının içinde)." if gerekli <= taban else f"; bu taban sınırını ({_f(taban, 1)} m2) aşıyor, kat sayısı artırılmalı.")
            return s + " Çıkma, bodrum ve emsal dışı alan kuralları imar planı notlarına bağlıdır. Ön hesaptır."
        if islem == "yapilasma_alani":
            en = _n(p, "parsel_en_m", "Parsel eni", zorunlu=True, alt=1, ust=10000)
            boy = _n(p, "parsel_boy_m", "Parsel boyu", zorunlu=True, alt=1, ust=10000)
            on = _n(p, "on_cekme_m", "Ön çekme", varsayilan=0.0, alt=0, ust=1000)
            arka = _n(p, "arka_cekme_m", "Arka çekme", varsayilan=0.0, alt=0, ust=1000)
            yan = _n(p, "yan_cekme_m", "Yan çekme", varsayilan=0.0, alt=0, ust=1000)
            e2, b2 = en - 2 * yan, boy - on - arka
            if e2 <= 0 or b2 <= 0:
                return f"Çekme mesafeleri parsel ölçülerine sığmıyor ({_f(en, 1)} x {_f(boy, 1)} m); yapılabilir alan kalmıyor. Hesap yapılamadı."
            yap = e2 * b2
            alan = en * boy
            s = f"Parsel {_f(en, 1)} x {_f(boy, 1)} m ({_f(alan, 1)} m2), çekmeler ön {_f(on, 1)}, arka {_f(arka, 1)}, yanlar {_f(yan, 1)} m: yapılabilir alan {_f(e2, 1)} x {_f(b2, 1)} = {_f(yap, 1)} m2."
            taks = _n(p, "taks", "TAKS", alt=0.01, ust=1.0)
            if taks is not None:
                tt = taks * alan
                s += f" TAKS {_f(taks)} ile taban alanı sınırı {_f(tt, 1)} m2; kullanılabilir taban alanı bu ikisinin küçüğü, yani {_f(min(tt, yap), 1)} m2 " + ("(çekme mesafeleri belirleyici)." if yap < tt else "(TAKS belirleyici).")
            return s + " Dikdörtgen parsel varsayıldı; köşe parsel, eğimli sınır ve ek çekmeler hesaba katılmadı. Ön hesaptır."
        if islem == "brut_net":
            b = _n(p, "brut_m2", "Brüt alan", alt=0.01, ust=1e9)
            nt = _n(p, "net_m2", "Net alan", alt=0.01, ust=1e9)
            r = _n(p, "net_brut_orani", "Net/brüt oranı", zorunlu=True, alt=0.3, ust=1.0)
            if b is not None:
                return f"Brüt {_f(b, 1)} m2, net/brüt oranı {_f(r)}: net alan yaklaşık {_f(b * r, 1)} m2, duvar, şaft ve ortak alan payı {_f(b * (1 - r), 1)} m2. Oran senin verdiğin değerdir. Ön hesaptır."
            if nt is not None:
                return f"Net {_f(nt, 1)} m2, net/brüt oranı {_f(r)}: gereken brüt alan yaklaşık {_f(nt / r, 1)} m2. Oran senin verdiğin değerdir. Ön hesaptır."
            raise _Hata("Brüt ya da net alan gerekli; hesap yapılamadı.")
        if islem == "otopark":
            a = _n(p, "alan_m2", "İnşaat alanı", alt=1, ust=1e9)
            ab = _n(p, "alan_basina_arac_m2", "Alan başına araç kuralı", alt=1, ust=1e6)
            u = _n(p, "birim_sayisi", "Birim sayısı", alt=1, ust=1e6)
            ub = _n(p, "birim_basina_arac", "Birim başına araç", alt=0.01, ust=100)
            adaylar, parca = [], []
            if a is not None and ab is not None:
                v = a / ab
                adaylar.append(v)
                parca.append(f"alana göre {_f(a, 0)} / {_f(ab, 0)} = {_f(v, 2)}")
            if u is not None and ub is not None:
                v = u * ub
                adaylar.append(v)
                parca.append(f"birime göre {_f(u, 0)} x {_f(ub, 2)} = {_f(v, 2)}")
            if not adaylar:
                raise _Hata("Alan ile alan başına kural ya da birim sayısı ile birim başına araç gerekli; hesap yapılamadı.")
            n = math.ceil(max(adaylar) - 1e-9)
            py = _n(p, "park_yeri_alani_m2", "Park yeri alanı", varsayilan=12.5, alt=5, ust=50)
            br = _n(p, "arac_basi_toplam_alan_m2", "Araç başı brüt alan", varsayilan=25.0, alt=10, ust=100)
            return (
                "Otopark: " + "; ".join(parca) + f". Gereken araç sayısı en büyüğüne göre yukarı yuvarlanarak {n}. Net park yeri alanı {_f(n * py, 1)} m2 (yer başına {_f(py, 1)} m2"
                + ("" if p.get("park_yeri_alani_m2") is not None else ", tipik ölçü") + f"), manevra dahil brüt alan yaklaşık {_f(n * br, 1)} m2 (araç başına {_f(br, 0)} m2"
                + ("" if p.get("arac_basi_toplam_alan_m2") is not None else ", yaklaşık planlama değeri") + "). Kural ve engelli, misafir payı yönetmelikten kontrol edilmelidir. Ön hesaptır."
            )
        if islem == "alan_toplama":
            ham = p.get("kalemler")
            if isinstance(ham, str):
                try:
                    ham = json.loads(ham)
                except ValueError:
                    raise _Hata("Kalemler geçerli bir liste olmalı; hesap yapılamadı.")
            if not isinstance(ham, list) or not ham:
                raise _Hata("En az bir kalem (alan_m2 ile) gerekli; hesap yapılamadı.")
            top = hr = 0.0
            satir = []
            for i, k in enumerate(ham, 1):
                if not isinstance(k, dict):
                    raise _Hata(f"{i}. kalem geçerli değil; hesap yapılamadı.")
                al = _n(k, "alan_m2", f"{i}. kalem alanı", zorunlu=True, alt=0, ust=1e9)
                ad = _n(k, "adet", f"{i}. kalem adedi", varsayilan=1.0, alt=0, ust=1e6)
                t = al * ad
                h = str(k.get("emsal_harici")).strip().lower() in ("true", "evet", "1")
                top += t
                hr += t if h else 0.0
                satir.append(f"{str(k.get('ad') or i)[:20]} {_f(t, 1)} m2" + (" (emsal harici)" if h else ""))
            return f"Alanlar: {'; '.join(satir)}. Toplam {_f(top, 1)} m2, bunun {_f(hr, 1)} m2'si emsal harici, emsale dahil {_f(top - hr, 1)} m2. Emsal dışı sayılan alanlar imar yönetmeliğine bağlıdır; işaretlemeyi sen yaptın. Ön hesaptır."
        return "Geçerli bir işlem belirlenemedi. İşlemler: taks_kaks, yapilasma_alani, brut_net, otopark, alan_toplama."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
