"""Betonarme donatı ön hesapları: eğilme donatısı, donatı seçimi, etriye aralığı, faydalı yükseklik, donatı listesi (S019)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "betonarme_donati_hesabi",
    "description": (
        "Betonarme kiriş ve döşeme donatısı ön hesapları. islem=egilme_donatisi: eğilme momentinden gereken çekme donatısı alanı (dikdörtgen kesit, tek donatılı). "
        "islem=donati_secimi: gereken alana göre çap ve adet seçenekleri, tek sıraya sığma kontrolü. islem=etriye_araligi: kesme kuvvetinden etriye aralığı. "
        "islem=faydali_yukseklik: kesit yüksekliği, paspayı ve donatıdan faydali yükseklik d. islem=donati_listesi: poz, çap, adet ve boydan donatı ağırlığı. "
        "Örnekler: '150 kNm momente 30x50 kiriş donatısı', '820 mm2 için kaç çubuk', '120 kN kesmeye 8'lik etriye aralığı', 'donatı listesi toplam kaç kilo'. "
        "Beton ve çelik tasarım dayanımları (fcd, fyd, fywd), katsayılar, en küçük donatı oranı ve paspayı yönetmelikten (TS 500, TBDY, TS EN 1992) gelir, sen ver; uydurmam. "
        "Sonuç ön boyutlandırmadır, betonarme proje ve deprem detaylandırması ruhsatlı mühendis tarafından yapılmalıdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["egilme_donatisi", "donati_secimi", "etriye_araligi", "faydali_yukseklik", "donati_listesi"], "description": "Yapılacak hesap."},
            "moment_knm": {"type": "number", "description": "Tasarım eğilme momenti kNm."},
            "genislik_mm": {"type": "number", "description": "Kesit genişliği mm."},
            "faydali_yukseklik_mm": {"type": "number", "description": "Faydalı yükseklik d mm."},
            "fcd_mpa": {"type": "number", "description": "Beton tasarım basınç dayanımı MPa."},
            "fyd_mpa": {"type": "number", "description": "Donatı tasarım akma dayanımı MPa."},
            "lambda_blok": {"type": "number", "description": "Gerilim bloğu derinlik katsayısı. Varsayılan 0,8."},
            "eta_blok": {"type": "number", "description": "Gerilim bloğu dayanım katsayısı. Varsayılan 1,0."},
            "ksi_limit": {"type": "number", "description": "Sınır x/d. Varsayılan 0,45."},
            "min_oran": {"type": "number", "description": "En küçük donatı oranı As/(b d) (yönetmelikten, isteğe bağlı). Örn. 0,0035."},
            "as_mm2": {"type": "number", "description": "Gereken donatı alanı mm2 (donati_secimi)."},
            "paspayi_mm": {"type": "number", "description": "Net paspayı mm."},
            "etriye_cap_mm": {"type": "number", "description": "Etriye çapı mm."},
            "min_aralik_mm": {"type": "number", "description": "Çubuklar arası en az net aralık mm (yönetmelikten). Verilmezse max(çap, 25) alınır ve belirtilir."},
            "kesme_kn": {"type": "number", "description": "Tasarım kesme kuvveti kN."},
            "beton_kesme_kn": {"type": "number", "description": "Betonun taşıdığı kesme kuvveti kN (isteğe bağlı). Verilmezse 0 alınır, yani tüm kesme etriyeye bırakılır."},
            "fywd_mpa": {"type": "number", "description": "Etriye tasarım akma dayanımı MPa."},
            "kol_sayisi": {"type": "integer", "description": "Etriye kol sayısı. Varsayılan 2."},
            "azami_aralik_mm": {"type": "number", "description": "Yönetmeliğin izin verdiği en büyük etriye aralığı mm (isteğe bağlı)."},
            "yukseklik_mm": {"type": "number", "description": "Kesit toplam yüksekliği h mm."},
            "boyuna_cap_mm": {"type": "number", "description": "Boyuna donatı çapı mm."},
            "sira_sayisi": {"type": "integer", "description": "Çekme donatısı sıra sayısı 1 ya da 2. Varsayılan 1."},
            "sira_araligi_mm": {"type": "number", "description": "İki sıra arası net aralık mm (iki sırada)."},
            "kalemler": {
                "type": "array",
                "description": "Donatı listesi kalemleri.",
                "items": {
                    "type": "object",
                    "properties": {
                        "poz": {"type": "string", "description": "Poz numarası."},
                        "cap_mm": {"type": "number", "description": "Çap mm."},
                        "adet": {"type": "number", "description": "Adet."},
                        "boy_m": {"type": "number", "description": "Bir çubuğun açık boyu metre (kanca ve büküm payı dahil)."},
                    },
                    "required": ["cap_mm", "adet", "boy_m"],
                },
            },
            "fire_yuzde": {"type": "number", "description": "Fire yüzdesi (isteğe bağlı, varsayılan 0)."},
        },
        "required": ["islem"],
    },
}

CAPLAR = [8, 10, 12, 14, 16, 18, 20, 22, 25, 28, 32]
CELIK_YOGUNLUK = 7850.0  # kg/m3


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


def _alan(cap: float) -> float:
    return math.pi * cap * cap / 4.0


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "egilme_donatisi":
            m = _n(p, "moment_knm", "Moment", zorunlu=True, alt=0.001, ust=1e7)
            b = _n(p, "genislik_mm", "Kesit genişliği", zorunlu=True, alt=50, ust=10000)
            d = _n(p, "faydali_yukseklik_mm", "Faydalı yükseklik", zorunlu=True, alt=50, ust=10000)
            fcd = _n(p, "fcd_mpa", "fcd", zorunlu=True, alt=1, ust=100)
            fyd = _n(p, "fyd_mpa", "fyd", zorunlu=True, alt=100, ust=1000)
            lam = _n(p, "lambda_blok", "Gerilim bloğu lambda", varsayilan=0.8, alt=0.5, ust=1.0)
            eta = _n(p, "eta_blok", "Gerilim bloğu eta", varsayilan=1.0, alt=0.5, ust=1.2)
            xi_lim = _n(p, "ksi_limit", "Sınır x/d", varsayilan=0.45, alt=0.1, ust=0.8)
            mu = m * 1e6 / (eta * fcd * b * d * d)
            mu_lim = lam * xi_lim * (1 - lam * xi_lim / 2.0)
            if mu > mu_lim:
                return (
                    f"Moment {_f(m, 1)} kNm, kesit {_f(b, 0)} x d {_f(d, 0)} mm: boyutsuz moment {_f(mu, 3)}, tek donatılı sınır {_f(mu_lim, 3)}. "
                    "Kesit tek donatılı olarak yetersiz; kesiti büyüt ya da basınç donatısı (çift donatılı kesit) hesabı yap. Hesap yapılamadı."
                )
            lx = 1 - math.sqrt(1 - 2 * mu)  # lambda * xi
            xi = lx / lam
            asm = eta * fcd * b * d * lx / fyd
            s = f"Moment {_f(m, 1)} kNm, b {_f(b, 0)} mm, d {_f(d, 0)} mm, fcd {_f(fcd, 1)}, fyd {_f(fyd, 1)} MPa: boyutsuz moment {_f(mu, 4)}, x/d {_f(xi, 3)}, gereken çekme donatısı {_f(asm, 0)} mm2 ({_f(asm / 100, 2)} cm2), oran {_f(asm / (b * d) * 100, 3)} yüzde."
            mo = _n(p, "min_oran", "En küçük oran", alt=0, ust=0.2)
            if mo:
                amin = mo * b * d
                s += f" Verdiğin en küçük oranla ({_f(mo * 100, 3)} yüzde) alt sınır {_f(amin, 0)} mm2; " + ("hesap alt sınırı aşıyor." if asm >= amin else f"alt sınır esas alınmalı: {_f(amin, 0)} mm2.")
            return s + " Dikdörtgen gerilim bloğu ve tek donatılı kesit varsayıldı; en büyük donatı oranı, süneklik ve deprem detayları ayrıca kontrol edilmelidir. Ön boyutlandırmadır."
        if islem == "donati_secimi":
            a = _n(p, "as_mm2", "Gereken donatı alanı", zorunlu=True, alt=1, ust=1e7)
            b = _n(p, "genislik_mm", "Kesit genişliği", alt=50, ust=10000)
            c = _n(p, "paspayi_mm", "Paspayı", varsayilan=30.0, alt=10, ust=100)
            w = _n(p, "etriye_cap_mm", "Etriye çapı", varsayilan=8.0, alt=0, ust=32)
            smin_user = _n(p, "min_aralik_mm", "En az aralık", alt=0, ust=200)
            sec = []
            for cap in CAPLAR:
                n = max(2, math.ceil(a / _alan(cap) - 1e-9))
                top = n * _alan(cap)
                smin = smin_user if smin_user is not None else max(float(cap), 25.0)
                need = 2 * (c + w) + n * cap + (n - 1) * smin
                sec.append((cap, n, top, need, b is None or need <= b))
            uygun = [x for x in sec if x[4]][:5]
            if not uygun:
                return f"{_f(a, 0)} mm2 için tek sıraya sığan seçenek yok (genişlik {_f(b or 0, 0)} mm); iki sıra donatı ya da daha büyük kesit gerekir. Hesap yapılamadı."
            satir = "; ".join(f"{n} adet {cap} mm ({_f(top, 0)} mm2, tek sıra için gereken genişlik {_f(need, 0)} mm)" for cap, n, top, need, _ in uygun)
            s = f"{_f(a, 0)} mm2 için seçenekler: {satir}."
            s += f" Paspayı {_f(c, 0)} mm, etriye {_f(w, 0)} mm" + (f", en az net aralık {_f(smin_user, 0)} mm (senin değerin)." if smin_user is not None else ", en az net aralık max(çap, 25 mm) varsayıldı; yönetmelik değerini kontrol et.")
            if b is None:
                s += " Genişlik verilmediği için sığma kontrolü yapılmadı."
            return s + " Çap ve adet seçiminde süneklik ve ankraj detayları ayrıca değerlendirilmelidir. Ön boyutlandırmadır."
        if islem == "etriye_araligi":
            v = _n(p, "kesme_kn", "Kesme kuvveti", zorunlu=True, alt=0.001, ust=1e7)
            d = _n(p, "faydali_yukseklik_mm", "Faydalı yükseklik", zorunlu=True, alt=50, ust=10000)
            fy = _n(p, "fywd_mpa", "Etriye fywd", zorunlu=True, alt=100, ust=1000)
            cap = _n(p, "etriye_cap_mm", "Etriye çapı", zorunlu=True, alt=4, ust=32)
            kol = _n(p, "kol_sayisi", "Kol sayısı", varsayilan=2.0, alt=1, ust=8)
            vc = _n(p, "beton_kesme_kn", "Betonun kesmesi", varsayilan=0.0, alt=0, ust=1e7)
            vs = v - vc
            if vs <= 0:
                return f"Betonun kesmesi ({_f(vc, 1)} kN) tasarım kesmesini ({_f(v, 1)} kN) karşılıyor; hesap gereği etriye gerekmez, yönetmeliğin en az etriye şartı geçerlidir."
            asw = kol * _alan(cap)
            z = 0.9 * d
            s_hesap = asw * fy * z / (vs * 1000.0)
            s = (f"Kesme {_f(v, 1)} kN" + (f", beton payı {_f(vc, 1)} kN" if vc else " (beton payı 0 alındı, tüm kesme etriyeye bırakıldı)") + f", {_f(kol, 0)} kollu {_f(cap, 0)} mm etriye (Asw {_f(asw, 1)} mm2), z = 0,9 d = {_f(z, 0)} mm, fywd {_f(fy, 0)} MPa: hesap aralığı {_f(s_hesap, 0)} mm.")
            azami = _n(p, "azami_aralik_mm", "En büyük aralık", alt=10, ust=1000)
            if azami:
                s += f" Verdiğin en büyük aralık {_f(azami, 0)} mm; uygulanacak aralık {_f(min(s_hesap, azami), 0)} mm." if s_hesap > azami else f" Hesap aralığı verdiğin üst sınırın ({_f(azami, 0)} mm) altında."
            return s + " Basit kafes (45 derece) modeliyle bulunan aralıktır; yönetmeliğin sıklaştırma bölgesi ve en küçük etriye şartı ayrıca uygulanmalıdır. Ön boyutlandırmadır."
        if islem == "faydali_yukseklik":
            h = _n(p, "yukseklik_mm", "Kesit yüksekliği", zorunlu=True, alt=50, ust=10000)
            c = _n(p, "paspayi_mm", "Paspayı", zorunlu=True, alt=5, ust=200)
            w = _n(p, "etriye_cap_mm", "Etriye çapı", varsayilan=0.0, alt=0, ust=32)
            cap = _n(p, "boyuna_cap_mm", "Boyuna donatı çapı", zorunlu=True, alt=6, ust=40)
            sira = int(_n(p, "sira_sayisi", "Sıra sayısı", varsayilan=1, alt=1, ust=2))
            off = c + w + cap / 2.0
            if sira == 2:
                aralik = _n(p, "sira_araligi_mm", "Sıra aralığı", zorunlu=True, alt=10, ust=200)
                off += (cap + aralik) / 2.0
            d = h - off
            if d <= 0:
                raise _Hata("Hesaplanan faydalı yükseklik sıfır ya da eksi; ölçüleri kontrol et. Hesap yapılamadı.")
            return f"Yükseklik {_f(h, 0)} mm, paspayı {_f(c, 0)}, etriye {_f(w, 0)}, boyuna donatı {_f(cap, 0)} mm, {sira} sıra: donatı ağırlık merkezi alt yüzden {_f(off, 1)} mm, faydalı yükseklik d = {_f(d, 1)} mm. Ön hesaptır."
        if islem == "donati_listesi":
            ham = p.get("kalemler")
            if isinstance(ham, str):
                try:
                    ham = json.loads(ham)
                except ValueError:
                    raise _Hata("Kalemler geçerli bir liste olmalı; hesap yapılamadı.")
            if not isinstance(ham, list) or not ham:
                raise _Hata("En az bir kalem (cap_mm, adet, boy_m) gerekli; hesap yapılamadı.")
            tek: dict[float, float] = {}
            parcalar = []
            for i, k in enumerate(ham, 1):
                if not isinstance(k, dict):
                    raise _Hata(f"{i}. kalem geçerli değil; hesap yapılamadı.")
                cap = _n(k, "cap_mm", f"{i}. kalem çapı", zorunlu=True, alt=4, ust=50)
                ad = _n(k, "adet", f"{i}. kalem adedi", zorunlu=True, alt=0, ust=1e6)
                bo = _n(k, "boy_m", f"{i}. kalem boyu", zorunlu=True, alt=0.01, ust=1000)
                kg = _alan(cap) * 1e-6 * CELIK_YOGUNLUK * bo * ad
                tek[cap] = tek.get(cap, 0.0) + kg
                parcalar.append(f"{str(k.get('poz') or i)[:12]}: {_f(ad, 0)} x {_f(bo, 2)} m {_f(cap, 0)} mm = {_f(kg, 1)} kg")
            fire = _n(p, "fire_yuzde", "Fire", varsayilan=0.0, alt=0, ust=50)
            top = sum(tek.values())
            cap_satir = ", ".join(f"{_f(c, 0)} mm {_f(v, 1)} kg" for c, v in sorted(tek.items()))
            s = "Donatı listesi: " + "; ".join(parcalar) + f". Çapa göre toplam: {cap_satir}. Genel toplam {_f(top, 1)} kg = {_f(top / 1000, 3)} ton."
            if fire:
                s += f" Yüzde {_f(fire, 1)} fireyle {_f(top * (1 + fire / 100), 1)} kg."
            return s + " Birim ağırlık çelik yoğunluğu 7850 kg/m3 ile hesaplandı. Ön hesaptır."
        return "Geçerli bir işlem belirlenemedi. İşlemler: egilme_donatisi, donati_secimi, etriye_araligi, faydali_yukseklik, donati_listesi."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
