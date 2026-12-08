"""Zemin ve temel ön hesapları: taşıma gücü, temel boyutu, taban basıncı dağılımı, oturma (S021)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "zemin_temel_on_hesap",
    "description": (
        "Zemin ve yüzeysel temel ön hesapları. islem=tasima_gucu: kohezyon, içsel sürtünme açısı ve birim hacim ağırlıktan sınır taşıma gücü (Vesic katsayıları, şekil ve derinlik düzeltmeli) ve emniyetli taşıma gücü. "
        "islem=temel_boyutu: yük ve emniyetli taşıma gücünden gereken temel alanı ve boyutları. islem=basinc_dagilimi: normal kuvvet ve momentten taban basıncı, dış merkezlik kontrolü. "
        "islem=elastik_oturma: elastik (ani) oturma. islem=konsolidasyon_oturma: normal konsolide kil tabakası için konsolidasyon oturması. "
        "Örnekler: 'fi 30 derece c 10 kPa 1,5 metre derinlikte 2 metrelik kare temelin taşıma gücü', '1500 kN kolon yükü için temel boyutu', 'temel altı basıncı', 'kilde oturma'. "
        "Zemin parametreleri sondaj ve laboratuvar raporundan gelir, sen ver; güvenlik sayısı, etki faktörü ve elastisite modülü de sendedir; uydurmam. "
        "Sonuç ön hesaptır; zemin etüdü ve temel projesi geoteknik mühendisi tarafından yapılmalıdır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["tasima_gucu", "temel_boyutu", "basinc_dagilimi", "elastik_oturma", "konsolidasyon_oturma"], "description": "Yapılacak hesap."},
            "kohezyon_kpa": {"type": "number", "description": "Zemin kohezyonu c, kPa (drenajlı etkin değer)."},
            "surtunme_acisi_derece": {"type": "number", "description": "İçsel sürtünme açısı fi, derece."},
            "birim_agirlik_kn_m3": {"type": "number", "description": "Temel altı zeminin birim hacim ağırlığı kN/m3."},
            "ust_birim_agirlik_kn_m3": {"type": "number", "description": "Temel seviyesi üstü zeminin birim hacim ağırlığı kN/m3 (verilmezse aynı değer)."},
            "doygun_birim_agirlik_kn_m3": {"type": "number", "description": "Doygun birim hacim ağırlığı kN/m3 (yeraltı suyu için)."},
            "su_derinligi_m": {"type": "number", "description": "Yeraltı suyu derinliği m (zemin yüzeyinden, isteğe bağlı)."},
            "genislik_m": {"type": "number", "description": "Temel genişliği B (kısa kenar) m."},
            "uzunluk_m": {"type": "number", "description": "Temel uzunluğu L m. Şerit temel için boş bırak."},
            "derinlik_m": {"type": "number", "description": "Temel derinliği Df m."},
            "guvenlik_sayisi": {"type": "number", "description": "Güvenlik sayısı (sınır taşıma gücünü bölen). Varsayılan 3 (kendi değerini ver)."},
            "yuk_kn": {"type": "number", "description": "Hizmet düzeyi toplam düşey yük kN."},
            "emniyetli_basinc_kpa": {"type": "number", "description": "Emniyetli taşıma gücü kPa."},
            "temel_agirligi_yuzde": {"type": "number", "description": "Temel ve üstü dolgu ağırlığı payı yüzde. Varsayılan 10."},
            "oran_l_b": {"type": "number", "description": "Dikdörtgen temelde L/B oranı. Varsayılan 1 (kare)."},
            "moment_knm": {"type": "number", "description": "Temel altına etkiyen moment kNm (B yönünde)."},
            "basinc_kpa": {"type": "number", "description": "Temel altı ortalama net basınç kPa (elastik oturma)."},
            "elastisite_modulu_kpa": {"type": "number", "description": "Zeminin elastisite modülü Es kPa."},
            "poisson": {"type": "number", "description": "Poisson oranı. Varsayılan 0,3."},
            "etki_faktoru": {"type": "number", "description": "Oturma etki (şekil ve rijitlik) faktörü I; kaynaktan sen ver."},
            "cc": {"type": "number", "description": "Sıkışma indisi Cc."},
            "e0": {"type": "number", "description": "Başlangıç boşluk oranı e0."},
            "tabaka_kalinligi_m": {"type": "number", "description": "Sıkışan kil tabakası kalınlığı m."},
            "efektif_gerilme_kpa": {"type": "number", "description": "Tabaka ortasında başlangıç efektif düşey gerilme kPa."},
            "gerilme_artisi_kpa": {"type": "number", "description": "Tabaka ortasında yükten gelen gerilme artışı kPa."},
        },
        "required": ["islem"],
    },
}

GAMA_W = 9.81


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


def faktorler(fi_derece: float) -> tuple[float, float, float]:
    """Nc, Nq, Ngamma (Vesic: Ngamma = 2 (Nq + 1) tan fi)."""
    if fi_derece <= 0:
        return 5.14, 1.0, 0.0
    fi = math.radians(fi_derece)
    nq = math.exp(math.pi * math.tan(fi)) * math.tan(math.radians(45 + fi_derece / 2)) ** 2
    nc = (nq - 1) / math.tan(fi)
    ng = 2 * (nq + 1) * math.tan(fi)
    return nc, nq, ng


def _tasima(p: dict) -> tuple[float, str, float]:
    c = _n(p, "kohezyon_kpa", "Kohezyon", varsayilan=0.0, alt=0, ust=2000)
    fi = _n(p, "surtunme_acisi_derece", "Sürtünme açısı", varsayilan=0.0, alt=0, ust=45)
    if not c and not fi:
        raise _Hata("Kohezyon ya da sürtünme açısı gerekli; hesap yapılamadı.")
    g = _n(p, "birim_agirlik_kn_m3", "Birim hacim ağırlığı", zorunlu=True, alt=5, ust=30)
    gu = _n(p, "ust_birim_agirlik_kn_m3", "Üst birim hacim ağırlığı", varsayilan=g, alt=5, ust=30)
    b = _n(p, "genislik_m", "Temel genişliği", zorunlu=True, alt=0.2, ust=100)
    l = _n(p, "uzunluk_m", "Temel uzunluğu", alt=0.2, ust=1000)
    df = _n(p, "derinlik_m", "Temel derinliği", varsayilan=0.0, alt=0, ust=50)
    if l is not None and l < b:
        raise _Hata("Uzunluk genişlikten küçük olamaz (B kısa kenar); hesap yapılamadı.")
    nc, nq, ng = faktorler(fi)
    # yeraltı suyu (Das): etkin q ve etkin gama
    gsat = _n(p, "doygun_birim_agirlik_kn_m3", "Doygun birim hacim ağırlığı", alt=10, ust=30)
    dw = _n(p, "su_derinligi_m", "Su derinliği", alt=0, ust=1000)
    q = gu * df
    geff = g
    su_notu = "yeraltı suyu yok varsayıldı"
    if dw is not None:
        if gsat is None:
            raise _Hata("Yeraltı suyu için doygun birim hacim ağırlığı gerekli; hesap yapılamadı.")
        gp = gsat - GAMA_W
        if dw <= df:
            q = gu * dw + gp * (df - dw)
            geff = gp
            su_notu = "su temel seviyesinin üstünde, batık birim ağırlık kullanıldı"
        elif dw < df + b:
            geff = gp + (dw - df) / b * (g - gp)
            su_notu = "su temel seviyesi ile B derinliği arasında, ağırlıklı birim ağırlık kullanıldı"
        else:
            su_notu = "su temelden B derinliğinden daha aşağıda, etkisi yok sayıldı"
    ob = 0.0 if l is None else b / l
    sc, sq, sg = (1 + ob * nq / nc if fi > 0 else 1 + 0.2 * ob), 1 + ob * math.tan(math.radians(fi)), max(0.6, 1 - 0.4 * ob)
    k = (df / b) if df / b <= 1 else math.atan(df / b)
    dq = 1 + 2 * math.tan(math.radians(fi)) * (1 - math.sin(math.radians(fi))) ** 2 * k
    dc = (dq - (1 - dq) / (nc * math.tan(math.radians(fi)))) if fi > 0 else 1 + 0.4 * k
    qult = (c or 0) * nc * sc * dc + q * nq * sq * dq + 0.5 * geff * b * ng * sg
    ozet = (
        f"c {_f(c or 0, 1)} kPa, fi {_f(fi, 1)} derece, B {_f(b, 2)} m" + (f", L {_f(l, 2)} m" if l else " (şerit)") + f", Df {_f(df, 2)} m: Nc {_f(nc, 2)}, Nq {_f(nq, 2)}, Ngama {_f(ng, 2)} (Vesic), "
        f"şekil faktörleri {_f(sc, 2)}, {_f(sq, 2)}, {_f(sg, 2)}, derinlik faktörleri {_f(dc, 2)}, {_f(dq, 2)}; temel seviyesinde örtü gerilmesi {_f(q, 1)} kPa; {su_notu}"
    )
    return qult, ozet, b


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "tasima_gucu":
            qult, ozet, _ = _tasima(p)
            fs = _n(p, "guvenlik_sayisi", "Güvenlik sayısı", varsayilan=3.0, alt=1.0, ust=10.0)
            return (
                f"{ozet}. Sınır taşıma gücü {_f(qult, 0)} kPa. Güvenlik sayısı {_f(fs, 1)}" + (" (varsayılan, kendi değerini ver)" if p.get("guvenlik_sayisi") is None else "")
                + f" ile emniyetli taşıma gücü yaklaşık {_f(qult / fs, 0)} kPa. Eğik ve dış merkezli yük, eğimli yüzey ve oturma kontrolü dahil değildir. Ön hesaptır."
            )
        if islem == "temel_boyutu":
            n = _n(p, "yuk_kn", "Düşey yük", zorunlu=True, alt=1, ust=1e8)
            qa = _n(p, "emniyetli_basinc_kpa", "Emniyetli taşıma gücü", zorunlu=True, alt=10, ust=100000)
            ag = _n(p, "temel_agirligi_yuzde", "Temel ağırlığı payı", varsayilan=10.0, alt=0, ust=100)
            r = _n(p, "oran_l_b", "L/B oranı", varsayilan=1.0, alt=1.0, ust=10.0)
            top = n * (1 + ag / 100.0)
            a = top / qa
            b = math.sqrt(a / r)
            return (
                f"Yük {_f(n, 0)} kN, temel ve dolgu payı yüzde {_f(ag, 0)} (toplam {_f(top, 0)} kN), emniyetli basınç {_f(qa, 0)} kPa: gereken taban alanı {_f(a, 2)} m2. "
                f"L/B = {_f(r, 1)} için B yaklaşık {_f(b, 2)} m, L yaklaşık {_f(b * r, 2)} m (bir üst 5 cm'e yuvarla). Oturma, dış merkezlik ve zımbalama kontrolü ayrıca gerekir. Ön hesaptır."
            )
        if islem == "basinc_dagilimi":
            n = _n(p, "yuk_kn", "Düşey yük", zorunlu=True, alt=1, ust=1e8)
            m = _n(p, "moment_knm", "Moment", varsayilan=0.0, alt=-1e8, ust=1e8)
            b = _n(p, "genislik_m", "Temel genişliği B (moment yönü)", zorunlu=True, alt=0.2, ust=100)
            l = _n(p, "uzunluk_m", "Temel uzunluğu L", zorunlu=True, alt=0.2, ust=1000)
            e = abs(m) / n
            a = b * l
            if e <= b / 6:
                qmax = n / a * (1 + 6 * e / b)
                qmin = n / a * (1 - 6 * e / b)
                return f"Yük {_f(n, 0)} kN, moment {_f(m, 1)} kNm: dış merkezlik e = {_f(e, 3)} m, B/6 = {_f(b / 6, 3)} m (çekirdek içinde). Taban basıncı en çok {_f(qmax, 1)} kPa, en az {_f(qmin, 1)} kPa. Ön hesaptır."
            if e >= b / 2:
                raise _Hata("Dış merkezlik temel yarı genişliğini aşıyor, temel devriliyor; hesap yapılamadı.")
            qmax = 2 * n / (3 * l * (b / 2 - e))
            return (
                f"Yük {_f(n, 0)} kN, moment {_f(m, 1)} kNm: dış merkezlik e = {_f(e, 3)} m, B/6 = {_f(b / 6, 3)} m'yi aşıyor; temel altında çekme oluşur, kısmen temas varsayımıyla basınç en çok {_f(qmax, 1)} kPa "
                f"(temas genişliği {_f(3 * (b / 2 - e), 2)} m). Temeli büyütmen önerilir. Ön hesaptır."
            )
        if islem == "elastik_oturma":
            q = _n(p, "basinc_kpa", "Temel altı basınç", zorunlu=True, alt=0.1, ust=100000)
            b = _n(p, "genislik_m", "Temel genişliği", zorunlu=True, alt=0.2, ust=100)
            es = _n(p, "elastisite_modulu_kpa", "Elastisite modülü", zorunlu=True, alt=100, ust=1e8)
            nu = _n(p, "poisson", "Poisson oranı", varsayilan=0.3, alt=0.0, ust=0.5)
            i = _n(p, "etki_faktoru", "Etki faktörü I", zorunlu=True, alt=0.1, ust=5)
            s = q * b * (1 - nu * nu) * i / es
            return f"Basınç {_f(q, 0)} kPa, B {_f(b, 2)} m, Es {_f(es, 0)} kPa, nu {_f(nu, 2)}, etki faktörü {_f(i, 2)}: elastik oturma yaklaşık {_f(s * 1000, 1)} mm (S = q B (1 - nu kare) I / Es). Etki faktörünü kaynağından sen verdin. Ön hesaptır."
        if islem == "konsolidasyon_oturma":
            cc = _n(p, "cc", "Sıkışma indisi Cc", zorunlu=True, alt=0.001, ust=5)
            e0 = _n(p, "e0", "Boşluk oranı e0", zorunlu=True, alt=0.05, ust=10)
            h = _n(p, "tabaka_kalinligi_m", "Tabaka kalınlığı", zorunlu=True, alt=0.1, ust=200)
            s0 = _n(p, "efektif_gerilme_kpa", "Başlangıç efektif gerilme", zorunlu=True, alt=0.1, ust=1e6)
            ds = _n(p, "gerilme_artisi_kpa", "Gerilme artışı", zorunlu=True, alt=0.01, ust=1e6)
            s = cc * h / (1 + e0) * math.log10((s0 + ds) / s0)
            return (
                f"Cc {_f(cc, 3)}, e0 {_f(e0, 2)}, H {_f(h, 1)} m, başlangıç gerilmesi {_f(s0, 0)} kPa, artış {_f(ds, 0)} kPa: birincil konsolidasyon oturması yaklaşık {_f(s * 1000, 0)} mm. "
                "Normal konsolide kil varsayımıdır; aşırı konsolide kil, ikincil sıkışma ve zaman hesabı yok. Ön hesaptır."
            )
        return "Geçerli bir işlem belirlenemedi. İşlemler: tasima_gucu, temel_boyutu, basinc_dagilimi, elastik_oturma, konsolidasyon_oturma."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
