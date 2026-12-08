"""Temiz su ve pis su tesisatı ön hesapları: armatür birim toplamı, tesisat debisi, temiz su boru çapı, pis su debisi, pis su boru çapı ve eğim (S013)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "temiz_pis_su_hesabi",
    "description": (
        "Temiz su ve pis su tesisatı ön hesapları. islem=birim_toplami: armatür adedi ve birim değerinden toplam birim değer (temiz su yükleme birimi ya da pis su tahliye birimi). "
        "islem=tesisat_debisi: temiz su hesap debisi, ya toplam birim değerden Q = a x BD üzeri b eksi c ile ya da armatür debilerinden eş zamanlılık katsayısıyla. "
        "islem=temiz_boru_capi: debi ve hız sınırından en küçük iç çap. "
        "islem=pis_su_debisi: tahliye birimlerinden pis su debisi, Q = K x karekök toplam DU. "
        "islem=pis_su_boru_capi: debi, eğim ve doluluk oranından Manning ile en küçük pis su borusu, gerçek doluluk ve hız. "
        "islem=egim_hesabi: verilen boru çapı ve debi için gereken en az eğim. "
        "Örnekler: '3 lavabo ve 2 klozetin birim değer toplamı', 'toplam DU 20, K 0,5 pis su debisi', '8 L/s pis su için yüzde 2 eğimle kaç mm boru', '2 L/s temiz su için boru çapı'. "
        "Armatür birim değerleri (BD, DU), K faktörü ve a, b, c katsayıları TS EN 806-3, TS EN 12056-2 ve ilgili yönetmelikten gelir, sen ver; uydurmam. "
        "Sonuç ön boyutlandırmadır, standartlara göre resmî hesabın yerine geçmez."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["birim_toplami", "tesisat_debisi", "temiz_boru_capi", "pis_su_debisi", "pis_su_boru_capi", "egim_hesabi"], "description": "Yapılacak hesap."},
            "armaturler": {
                "type": "array",
                "description": "Armatür listesi. Her biri: ad, adet, birim_deger (standart tablosundan BD ya da DU), isteğe bağlı debi_lps (armatürün anma debisi L/s).",
                "items": {
                    "type": "object",
                    "properties": {
                        "ad": {"type": "string", "description": "Armatür adı (lavabo, klozet...)."},
                        "adet": {"type": "number", "description": "Adet."},
                        "birim_deger": {"type": "number", "description": "Birim değer (BD ya da DU), standarttan."},
                        "debi_lps": {"type": "number", "description": "Armatür anma debisi L/s (isteğe bağlı)."},
                    },
                },
            },
            "toplam_birim": {"type": "number", "description": "Toplam birim değer (temiz su BD ya da pis su DU). armaturler verilirse gerekmez."},
            "a": {"type": "number", "description": "Temiz su debi formülü katsayısı a (standart tablosundan)."},
            "b": {"type": "number", "description": "Temiz su debi formülü üssü b (standart tablosundan)."},
            "c": {"type": "number", "description": "Temiz su debi formülü katsayısı c (standart tablosundan)."},
            "es_zamanlilik": {"type": "number", "description": "Eş zamanlılık katsayısı 0-1 (armatür debileriyle hesapta)."},
            "debi_lps": {"type": "number", "description": "Debi L/s."},
            "hiz_ms": {"type": "number", "description": "Temiz su boru hız sınırı m/s. Varsayılan 1,5."},
            "ic_cap_mm": {"type": "number", "description": "Boru iç çapı mm."},
            "k_faktoru": {"type": "number", "description": "Pis su kullanım sıklığı faktörü K (standarttan; örn. aralıklı kullanım için tablodaki değer)."},
            "en_buyuk_debi_lps": {"type": "number", "description": "Tek bir armatürün en büyük tahliye debisi L/s (isteğe bağlı; hesap debisi bundan küçük olamaz)."},
            "surekli_debi_lps": {"type": "number", "description": "Sürekli akış debisi L/s (isteğe bağlı)."},
            "pompa_debisi_lps": {"type": "number", "description": "Basınçlı tahliye (pompa) debisi L/s (isteğe bağlı)."},
            "egim_yuzde": {"type": "number", "description": "Boru eğimi yüzde (örn. 2 = metrede 2 cm)."},
            "doluluk": {"type": "number", "description": "Tasarım doluluk oranı y/D, 0,1-0,9. Varsayılan 0,5."},
            "manning_n": {"type": "number", "description": "Manning pürüzlülük katsayısı. Varsayılan 0,011."},
            "min_hiz_ms": {"type": "number", "description": "Kendini temizleme için en az hız m/s. Varsayılan 0,7."},
            "cap_serisi_mm": {"type": "array", "items": {"type": "number"}, "description": "Denenecek iç çaplar mm. Verilmezse 40, 50, 70, 100, 125, 150, 200, 250, 300."},
        },
        "required": ["islem"],
    },
}

VARSAYILAN_SERI = [40, 50, 70, 100, 125, 150, 200, 250, 300]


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


def _armatur_toplami(p: dict, alan: str = "birim_deger") -> tuple[float, list[str]]:
    liste = _liste(p, "armaturler")
    if not liste:
        raise _Hata("Armatür listesi ya da toplam birim değer gerekli; hesap yapılamadı.")
    toplam = 0.0
    parcalar = []
    for i, a in enumerate(liste, 1):
        if not isinstance(a, dict):
            raise _Hata(f"{i}. armatür bilgisi geçersiz; hesap yapılamadı.")
        ad = str(a.get("ad") or f"{i}. armatür")
        adet = _n(a, "adet", f"{ad} adedi", zorunlu=True, alt=0, ust=100000)
        bd = _n(a, alan, f"{ad} birim değeri", zorunlu=True, alt=0, ust=1000)
        toplam += adet * bd
        parcalar.append(f"{_f(adet, 0)} {ad} x {_f(bd, 2)}")
    return toplam, parcalar


def _toplam_birim(p: dict) -> float:
    t = _n(p, "toplam_birim", "Toplam birim değer", alt=0, ust=1000000)
    if t is not None:
        return t
    return _armatur_toplami(p)[0]


def _kesit(d_m: float, h: float) -> tuple[float, float]:
    """Kısmen dolu dairesel boru: dolgu oranı h = y/D için ıslak alan (m2) ve hidrolik yarıçap (m)."""
    th = 2.0 * math.acos(1.0 - 2.0 * h)
    alan = d_m * d_m / 8.0 * (th - math.sin(th))
    cevre = d_m * th / 2.0
    return alan, alan / cevre


def _manning_debi(d_m: float, h: float, egim: float, n: float) -> float:
    a, r = _kesit(d_m, h)
    return a * r ** (2.0 / 3.0) * math.sqrt(egim) / n


def _gercek_doluluk(d_m: float, q_m3s: float, egim: float, n: float) -> float | None:
    """Verilen debinin aktığı doluluk oranı (en çok y/D = 0,938, kapasitenin tepe noktası)."""
    ust = 0.938
    if _manning_debi(d_m, ust, egim, n) < q_m3s:
        return None
    alt = 0.001
    for _ in range(60):
        orta = (alt + ust) / 2.0
        if _manning_debi(d_m, orta, egim, n) < q_m3s:
            alt = orta
        else:
            ust = orta
    return (alt + ust) / 2.0


def _manning_girdileri(p: dict) -> tuple[float, float, float, float]:
    h = _n(p, "doluluk", "Doluluk oranı", varsayilan=0.5, alt=0.1, ust=0.9)
    n = _n(p, "manning_n", "Manning n", varsayilan=0.011, alt=0.005, ust=0.05)
    egim = _n(p, "egim_yuzde", "Eğim (yüzde)", zorunlu=True, alt=0.05, ust=50) / 100.0
    q = _n(p, "debi_lps", "Debi", zorunlu=True, alt=0.001, ust=100000) / 1000.0
    return h, n, egim, q


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "birim_toplami":
            toplam, parcalar = _armatur_toplami(p)
            return f"Toplam birim değer {_f(toplam, 2)}. Hesap: {'; '.join(parcalar)}. Birim değerler senin verdiğin standart tablosundandır."

        if islem == "tesisat_debisi":
            a = _n(p, "a", "Katsayı a", alt=0, ust=1000)
            b = _n(p, "b", "Üs b", alt=0.01, ust=5)
            c = _n(p, "c", "Katsayı c", alt=-1000, ust=1000)
            if a is not None and b is not None and c is not None:
                bd = _toplam_birim(p)
                if bd <= 0:
                    raise _Hata("Toplam birim değer sıfırdan büyük olmalı; hesap yapılamadı.")
                q = a * bd ** b - c
                if q <= 0:
                    raise _Hata("Formül sıfır ya da eksi debi verdi; a, b, c katsayılarını kontrol et.")
                return (f"Toplam birim değer {_f(bd, 1)}: hesap debisi {_f(q, 2)} L/s = {_f(q * 3.6, 2)} m3/h "
                        f"(Q = {_f(a, 3)} x BD üzeri {_f(b, 3)} eksi {_f(c, 3)}). Katsayılar senin verdiğin standart değerleridir. Ön hesaptır.")
            liste = _liste(p, "armaturler")
            if liste:
                psi = _n(p, "es_zamanlilik", "Eş zamanlılık katsayısı", zorunlu=True, alt=0.01, ust=1)
                toplam = 0.0
                for i, x in enumerate(liste, 1):
                    if not isinstance(x, dict):
                        raise _Hata(f"{i}. armatür bilgisi geçersiz; hesap yapılamadı.")
                    ad = str(x.get("ad") or f"{i}. armatür")
                    toplam += _n(x, "adet", f"{ad} adedi", zorunlu=True, alt=0, ust=100000) * _n(x, "debi_lps", f"{ad} debisi", zorunlu=True, alt=0, ust=1000)
                q = toplam * psi
                return (f"Armatürlerin toplam anma debisi {_f(toplam, 2)} L/s, eş zamanlılık {_f(psi, 2)}: hesap debisi {_f(q, 2)} L/s = {_f(q * 3.6, 2)} m3/h. "
                        "Eş zamanlılık katsayısı senin verdiğin değerdir. Ön hesaptır.")
            raise _Hata("a, b, c katsayıları ve toplam birim değer, ya da debili armatür listesi ve eş zamanlılık gerekli; hesap yapılamadı.")

        if islem == "temiz_boru_capi":
            q = _n(p, "debi_lps", "Debi", zorunlu=True, alt=0.001, ust=100000) / 1000.0
            v = _n(p, "hiz_ms", "Hız sınırı", varsayilan=1.5, alt=0.1, ust=10)
            d = math.sqrt(4.0 * q / (math.pi * v)) * 1000.0
            s = f"Debi {_f(q * 1000, 2)} L/s, hız sınırı {_f(v, 1)} m/s: en küçük iç çap {_f(d, 1)} mm. Bundan büyük iç çaplı en yakın boyutu malzeme kataloğundan seç."
            ic = _n(p, "ic_cap_mm", "İç çap", alt=5, ust=2000)
            if ic:
                gv = q / (math.pi * (ic / 1000.0) ** 2 / 4.0)
                s += f" İç çap {_f(ic, 1)} mm seçilirse gerçek hız {_f(gv, 2)} m/s olur" + (", sınırın üzerinde." if gv > v else ".")
            return s + " Hız sınırı varsayım ya da verdiğin değerdir. Ön boyutlandırmadır."

        if islem == "pis_su_debisi":
            k = _n(p, "k_faktoru", "K faktörü", zorunlu=True, alt=0.1, ust=5)
            toplam = _n(p, "toplam_birim", "Toplam DU", alt=0, ust=1000000)
            if toplam is None:
                toplam = _armatur_toplami(p)[0]
            if toplam <= 0:
                raise _Hata("Toplam DU sıfırdan büyük olmalı; hesap yapılamadı.")
            q = k * math.sqrt(toplam)
            s = f"Toplam DU {_f(toplam, 1)}, K {_f(k, 2)}: pis su debisi {_f(q, 2)} L/s (Q = K x karekök toplam DU)."
            enb = _n(p, "en_buyuk_debi_lps", "En büyük armatür debisi", alt=0, ust=100)
            if enb is not None and q < enb:
                q = enb
                s += f" Hesaplanan değer tek armatürün debisinden küçük olduğu için {_f(enb, 2)} L/s alındı."
            qc = _n(p, "surekli_debi_lps", "Sürekli debi", varsayilan=0.0, alt=0, ust=1000)
            qp = _n(p, "pompa_debisi_lps", "Pompa debisi", varsayilan=0.0, alt=0, ust=1000)
            if qc or qp:
                q += qc + qp
                s += f" Sürekli debi {_f(qc, 2)} ve pompa debisi {_f(qp, 2)} L/s eklenince toplam {_f(q, 2)} L/s."
            return s + " K ve DU değerleri senin verdiğin standart değerleridir. Ön hesaptır."

        if islem == "pis_su_boru_capi":
            h, n, egim, q = _manning_girdileri(p)
            vmin = _n(p, "min_hiz_ms", "En az hız", varsayilan=0.7, alt=0.1, ust=5)
            seri = _liste(p, "cap_serisi_mm") or VARSAYILAN_SERI
            seri = sorted(float(x) for x in seri)
            if not seri or seri[0] <= 0:
                raise _Hata("Çap serisi geçersiz; hesap yapılamadı.")
            secim = None
            for d in seri:
                if _manning_debi(d / 1000.0, h, egim, n) >= q:
                    secim = d
                    break
            if secim is None:
                return (f"Seride yeterli çap yok: {_f(seri[-1], 0)} mm bile tasarım doluluğunda ancak "
                        f"{_f(_manning_debi(seri[-1] / 1000.0, h, egim, n) * 1000, 1)} L/s taşır. Daha büyük çap ya da daha fazla eğim ver.")
            dm = secim / 1000.0
            kap = _manning_debi(dm, h, egim, n) * 1000.0
            gd = _gercek_doluluk(dm, q, egim, n)
            s = (f"Debi {_f(q * 1000, 2)} L/s, eğim yüzde {_f(egim * 100, 2)}, tasarım doluluğu {_f(h, 2)}: iç çap en az {_f(secim, 0)} mm. "
                 f"Bu çapın tasarım doluluğundaki kapasitesi {_f(kap, 1)} L/s.")
            if gd is not None:
                a, _r = _kesit(dm, gd)
                gv = q / a
                s += f" Gerçek akışta doluluk {_f(gd * 100, 0)} yüzde, hız {_f(gv, 2)} m/s"
                s += (f"; kendini temizleme için en az {_f(vmin, 2)} m/s gerekir, hız düşük kaldı, eğimi artır." if gv < vmin else ".")
            s += " Seri değerleri anma çapı olup iç çap gibi alındı; kataloğa göre gerçek iç çapı doğrula. Klozet bağlı hatlarda en küçük çap sınırını standarttan kontrol et."
            return s + f" Manning n {_f(n, 3)} kabul edildi. Ön boyutlandırmadır."

        if islem == "egim_hesabi":
            d = _n(p, "ic_cap_mm", "İç çap", zorunlu=True, alt=10, ust=3000) / 1000.0
            h = _n(p, "doluluk", "Doluluk oranı", varsayilan=0.5, alt=0.1, ust=0.9)
            n = _n(p, "manning_n", "Manning n", varsayilan=0.011, alt=0.005, ust=0.05)
            q = _n(p, "debi_lps", "Debi", zorunlu=True, alt=0.001, ust=100000) / 1000.0
            a, r = _kesit(d, h)
            egim = (q * n / (a * r ** (2.0 / 3.0))) ** 2
            return (f"İç çap {_f(d * 1000, 0)} mm, debi {_f(q * 1000, 2)} L/s, doluluk {_f(h, 2)}: gereken en az eğim yüzde {_f(egim * 100, 2)} (metrede {_f(egim * 1000, 1)} mm). "
                    f"Hız {_f(q / a, 2)} m/s. Manning n {_f(n, 3)} kabul edildi. Ön hesaptır; en küçük eğim için standarttaki sınırı da kontrol et.")

        return "Geçerli bir işlem belirlenemedi. İşlemler: birim_toplami, tesisat_debisi, temiz_boru_capi, pis_su_debisi, pis_su_boru_capi, egim_hesabi."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
