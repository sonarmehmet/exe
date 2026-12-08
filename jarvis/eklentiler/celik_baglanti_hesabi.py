"""Çelik bağlantı ön hesapları: cıvata kapasitesi ve adedi, köşe kaynağı, bağlantı levhası (S020)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "celik_baglanti_hesabi",
    "description": (
        "Çelik birleşim ön hesapları (TS EN 1993-1-8 tarzı kısmi katsayı yaklaşımı). islem=civata_kapasite: bir cıvatanın kesme, çekme ve ezilme kapasitesi. "
        "islem=civata_adedi: verilen kesme ve çekme kuvveti için gereken cıvata adedi (birleşik etki dahil). "
        "islem=kaynak_kapasite: köşe kaynağının birim boy kapasitesi ve gereken kaynak boyu. islem=levha_kontrol: bağlantı levhasının brüt ve net kesit çekme kapasitesi. "
        "Örnekler: 'M20 8.8 cıvata kapasitesi', '150 kN kesmeye kaç M16 cıvata', '5 mm kaynak boğaz kalınlığında 200 kN için kaynak boyu', 'levhada net kesit kapasitesi'. "
        "Malzeme kalitesi, kısmi katsayılar ve kenar mesafeleri ilgili standarttan gelir; verilmezse belirtilen varsayılanlar kullanılır ve sonuçta yazılır. "
        "Sonuç ön boyutlandırmadır; ulusal ek, yük kombinasyonu ve ayrıntılı kontroller proje mühendisi tarafından yapılır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["civata_kapasite", "civata_adedi", "kaynak_kapasite", "levha_kontrol"], "description": "Yapılacak hesap."},
            "civata_cap_mm": {"type": "number", "description": "Cıvata nominal çapı mm: 12, 16, 20, 22, 24, 27 ya da 30."},
            "sinif": {"type": "string", "enum": ["4.6", "5.6", "6.8", "8.8", "10.9"], "description": "Cıvata sınıfı. Varsayılan 8.8."},
            "kesme_duzlemi": {"type": "integer", "description": "Kesme düzlemi sayısı. Varsayılan 1."},
            "disli_kesilir": {"type": "boolean", "description": "Kesme düzlemi dişli kısımdan geçiyor mu. Varsayılan evet."},
            "gama_m2": {"type": "number", "description": "Kısmi katsayı gamma M2. Varsayılan 1,25."},
            "levha_kalinligi_mm": {"type": "number", "description": "Ezilme kontrolü için en ince levha kalınlığı mm."},
            "levha_fu_mpa": {"type": "number", "description": "Levha çekme dayanımı MPa (malzeme yerine)."},
            "malzeme": {"type": "string", "enum": ["S235", "S275", "S355"], "description": "Çelik kalitesi (kalınlık 40 mm ve altı nominal değerler)."},
            "kenar_e1_mm": {"type": "number", "description": "Kuvvet doğrultusunda uç mesafesi e1 mm (ezilme için, isteğe bağlı)."},
            "aralik_p1_mm": {"type": "number", "description": "Kuvvet doğrultusunda cıvata aralığı p1 mm (isteğe bağlı)."},
            "kenar_e2_mm": {"type": "number", "description": "Kuvvete dik kenar mesafesi e2 mm (isteğe bağlı)."},
            "delik_capi_mm": {"type": "number", "description": "Delik çapı mm. Verilmezse normal boşluk: 12-14 için +1, 16-24 için +2, 27 ve üstü için +3."},
            "kesme_kn": {"type": "number", "description": "Bağlantıya gelen toplam kesme kuvveti kN."},
            "cekme_kn": {"type": "number", "description": "Bağlantıya gelen toplam çekme kuvveti kN."},
            "bogaz_mm": {"type": "number", "description": "Köşe kaynağı boğaz kalınlığı a mm."},
            "bacak_mm": {"type": "number", "description": "Köşe kaynağı bacak boyu z mm (boğaz yerine; a = z / karekök 2)."},
            "fu_mpa": {"type": "number", "description": "Çelik çekme dayanımı MPa (malzeme yerine)."},
            "fy_mpa": {"type": "number", "description": "Çelik akma dayanımı MPa (malzeme yerine)."},
            "beta_w": {"type": "number", "description": "Kaynak korelasyon katsayısı (malzeme yerine)."},
            "kuvvet_kn": {"type": "number", "description": "Kaynağın taşıyacağı kuvvet kN (gereken boy için)."},
            "genislik_mm": {"type": "number", "description": "Levha genişliği mm."},
            "kalinlik_mm": {"type": "number", "description": "Levha kalınlığı mm."},
            "delik_adedi": {"type": "integer", "description": "Kritik kesitte delik adedi."},
            "gama_m0": {"type": "number", "description": "Kısmi katsayı gamma M0. Varsayılan 1,0."},
        },
        "required": ["islem"],
    },
}

# ISO 898 / ISO 724: gerilme alanı As (mm2)
AS = {12: 84.3, 16: 157.0, 20: 245.0, 22: 303.0, 24: 353.0, 27: 459.0, 30: 561.0}
# sınıf -> (fub, fyb) MPa
SINIF = {"4.6": (400.0, 240.0), "5.6": (500.0, 300.0), "6.8": (600.0, 480.0), "8.8": (800.0, 640.0), "10.9": (1000.0, 900.0)}
# malzeme -> (fy, fu, beta_w)  (EN 10025, t <= 40 mm; EN 1993-1-8 Tablo 4.1)
MALZEME = {"S235": (235.0, 360.0, 0.80), "S275": (275.0, 430.0, 0.85), "S355": (355.0, 490.0, 0.90)}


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


def _malzeme(p: dict, fu_gerekli: bool = True) -> tuple[float | None, float | None, float | None, str]:
    ad = str(p.get("malzeme") or "").strip().upper()
    if ad:
        if ad not in MALZEME:
            raise _Hata("Malzeme S235, S275 ya da S355 olmalı; hesap yapılamadı.")
        fy, fu, bw = MALZEME[ad]
        return fy, fu, bw, ad
    fy = _n(p, "fy_mpa", "Akma dayanımı fy", alt=50, ust=2000)
    fu = _n(p, "fu_mpa", "Çekme dayanımı fu", alt=100, ust=2500)
    bw = _n(p, "beta_w", "Beta w", alt=0.5, ust=1.5)
    return fy, fu, bw, "verilen dayanımlar"


def _civata(p: dict) -> dict:
    cap = int(_n(p, "civata_cap_mm", "Cıvata çapı", zorunlu=True, alt=1, ust=100))
    if cap not in AS:
        raise _Hata(f"Cıvata çapı {', '.join(str(x) for x in AS)} mm'den biri olmalı; hesap yapılamadı.")
    sinif = str(p.get("sinif") or "8.8").strip()
    if sinif not in SINIF:
        raise _Hata("Cıvata sınıfı 4.6, 5.6, 6.8, 8.8 ya da 10.9 olmalı; hesap yapılamadı.")
    fub, _ = SINIF[sinif]
    ns = int(_n(p, "kesme_duzlemi", "Kesme düzlemi sayısı", varsayilan=1, alt=1, ust=4))
    disli = p.get("disli_kesilir")
    disli = True if disli is None else (str(disli).strip().lower() not in ("false", "hayır", "hayir", "0", "no"))
    g2 = _n(p, "gama_m2", "Gamma M2", varsayilan=1.25, alt=1.0, ust=2.0)
    a_alan = AS[cap] if disli else math.pi * cap * cap / 4.0
    av = 0.5 if (disli and sinif in ("6.8", "10.9")) else 0.6
    fv = av * fub * a_alan / g2 / 1000.0 * ns  # kN
    ft = 0.9 * fub * AS[cap] / g2 / 1000.0
    out = {"cap": cap, "sinif": sinif, "fub": fub, "ns": ns, "disli": disli, "g2": g2, "av": av, "fv": fv, "ft": ft, "d0": None, "fb": None, "ezme_notu": ""}
    d0 = _n(p, "delik_capi_mm", "Delik çapı", alt=cap, ust=cap + 10)
    if d0 is None:
        d0 = cap + (1 if cap <= 14 else 2 if cap <= 24 else 3)
    out["d0"] = d0
    t = _n(p, "levha_kalinligi_mm", "Levha kalınlığı", alt=1, ust=200)
    if t is not None:
        fu = _n(p, "levha_fu_mpa", "Levha fu", alt=100, ust=2500)
        if fu is None:
            fu = _malzeme(p)[1]
        if fu is None:
            raise _Hata("Ezilme için malzeme ya da levha_fu_mpa gerekli; hesap yapılamadı.")
        e1, p1, e2 = _n(p, "kenar_e1_mm", "e1", alt=1, ust=1000), _n(p, "aralik_p1_mm", "p1", alt=1, ust=1000), _n(p, "kenar_e2_mm", "e2", alt=1, ust=1000)
        ab = [fub / fu, 1.0]
        k1 = 2.5
        if e1 is not None:
            ab.append(e1 / (3 * d0))
        if p1 is not None:
            ab.append(p1 / (3 * d0) - 0.25)
        if e2 is not None:
            k1 = min(2.8 * e2 / d0 - 1.7, 2.5)
        alfa_b = min(ab)
        if alfa_b <= 0 or k1 <= 0:
            raise _Hata("Kenar ya da aralık mesafeleri ezilme kapasitesi için çok küçük; hesap yapılamadı.")
        out["fb"] = k1 * alfa_b * fu * cap * t / g2 / 1000.0
        eksik = [ad for ad, v in (("uç mesafesi e1", e1), ("aralık p1", p1), ("kenar e2", e2)) if v is None]
        out["ezme_notu"] = f"k1 {_f(k1)}, alfa b {_f(alfa_b)}" + (f" ({', '.join(eksik)} verilmedi: üst sınır değer, gerçek kapasite daha düşük olabilir)" if eksik else "")
    return out


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "civata_kapasite":
            c = _civata(p)
            s = (
                f"M{c['cap']} sınıf {c['sinif']}, fub {_f(c['fub'], 0)} MPa, {c['ns']} kesme düzlemi ({'dişli' if c['disli'] else 'gövde'} kısımdan), alfa v {_f(c['av'])}, gamma M2 {_f(c['g2'])}: "
                f"kesme kapasitesi {_f(c['fv'], 1)} kN, çekme kapasitesi {_f(c['ft'], 1)} kN (0,9 fub As / gamma M2, As {_f(AS[c['cap']], 1)} mm2)."
            )
            if c["fb"] is not None:
                s += f" Delik {_f(c['d0'], 1)} mm için ezilme kapasitesi {_f(c['fb'], 1)} kN ({c['ezme_notu']}); kesmede belirleyici değer {_f(min(c['fv'], c['fb']), 1)} kN."
            else:
                s += " Ezilme için levha kalınlığı ve malzeme ver."
            return s + " Sürtünme birleşimi, ankraj ve çıkma hesabı yok. Ön boyutlandırmadır."
        if islem == "civata_adedi":
            c = _civata(p)
            v = _n(p, "kesme_kn", "Kesme kuvveti", varsayilan=0.0, alt=0, ust=1e8)
            t = _n(p, "cekme_kn", "Çekme kuvveti", varsayilan=0.0, alt=0, ust=1e8)
            if not v and not t:
                raise _Hata("Kesme ya da çekme kuvveti gerekli; hesap yapılamadı.")
            fv = min(c["fv"], c["fb"]) if c["fb"] is not None else c["fv"]
            n = 1
            while n < 10000:
                oran = (v / n) / fv + (t / n) / (1.4 * c["ft"])
                if (v / n) / fv <= 1 and (t / n) / c["ft"] <= 1 and oran <= 1:
                    break
                n += 1
            s = (
                f"M{c['cap']} sınıf {c['sinif']}: bir cıvatanın kesme kapasitesi {_f(fv, 1)} kN" + (" (ezilme dahil)" if c["fb"] is not None else " (ezilme hesaba katılmadı)")
                + f", çekme kapasitesi {_f(c['ft'], 1)} kN. Kesme {_f(v, 1)} kN ve çekme {_f(t, 1)} kN için en az {n} cıvata"
                + (f" (birleşik etki kontrolü: kesme oranı + çekme oranı / 1,4 = {_f((v / n) / fv + (t / n) / (1.4 * c['ft']), 2)} en çok 1)" if v and t else "")
                + ". Cıvatalar arası kuvvet dağılımı eşit varsayıldı; moment etkisi ve grup etkisi yok. Ön boyutlandırmadır."
            )
            return s
        if islem == "kaynak_kapasite":
            fy, fu, bw, ad = _malzeme(p)
            if fu is None or bw is None:
                raise _Hata("Malzeme (S235, S275, S355) ya da fu_mpa ve beta_w gerekli; hesap yapılamadı.")
            a = _n(p, "bogaz_mm", "Boğaz kalınlığı", alt=1, ust=50)
            z = _n(p, "bacak_mm", "Bacak boyu", alt=1, ust=70)
            if a is None and z is None:
                raise _Hata("Boğaz kalınlığı (bogaz_mm) ya da bacak boyu (bacak_mm) gerekli; hesap yapılamadı.")
            if a is None:
                a = z / math.sqrt(2.0)
            g2 = _n(p, "gama_m2", "Gamma M2", varsayilan=1.25, alt=1.0, ust=2.0)
            fvw = fu / math.sqrt(3.0) / (bw * g2)
            fw = fvw * a  # N/mm
            s = f"{ad}: fu {_f(fu, 0)} MPa, beta w {_f(bw)}, gamma M2 {_f(g2)}, boğaz a = {_f(a, 2)} mm: kaynak dayanımı {_f(fvw, 1)} MPa, birim boy kapasitesi {_f(fw, 1)} N/mm = {_f(fw, 1)} kN/m."
            F = _n(p, "kuvvet_kn", "Kuvvet", alt=0.001, ust=1e8)
            if F is not None:
                L = F * 1000.0 / fw
                s += f" {_f(F, 1)} kN için toplam etkin kaynak boyu en az {_f(L, 0)} mm."
            s += f" Etkin boyu 30 mm ya da 6 a'dan (hangisi büyükse, burada {_f(max(30.0, 6 * a), 0)} mm) kısa olan kaynaklar taşıyıcı sayılmaz. Yönlü yöntem yerine basitleştirilmiş birim boy kapasitesi kullanıldı. Ön boyutlandırmadır."
            return s
        if islem == "levha_kontrol":
            b = _n(p, "genislik_mm", "Levha genişliği", zorunlu=True, alt=5, ust=5000)
            t = _n(p, "kalinlik_mm", "Levha kalınlığı", zorunlu=True, alt=1, ust=200)
            n = int(_n(p, "delik_adedi", "Kritik kesitte delik adedi", varsayilan=0, alt=0, ust=100))
            fy, fu, _, ad = _malzeme(p)
            if fy is None or fu is None:
                raise _Hata("Malzeme (S235, S275, S355) ya da fy_mpa ve fu_mpa gerekli; hesap yapılamadı.")
            d0 = _n(p, "delik_capi_mm", "Delik çapı", alt=1, ust=200)
            if n and d0 is None:
                cap = _n(p, "civata_cap_mm", "Cıvata çapı", zorunlu=True, alt=1, ust=100)
                d0 = cap + (1 if cap <= 14 else 2 if cap <= 24 else 3)
            g0 = _n(p, "gama_m0", "Gamma M0", varsayilan=1.0, alt=1.0, ust=2.0)
            g2 = _n(p, "gama_m2", "Gamma M2", varsayilan=1.25, alt=1.0, ust=2.0)
            ag = b * t
            an = (b - n * (d0 or 0)) * t
            if an <= 0:
                raise _Hata("Net kesit sıfır ya da eksi; delik sayısı ve çapı levha genişliğine sığmıyor. Hesap yapılamadı.")
            npl = ag * fy / g0 / 1000.0
            nu = 0.9 * an * fu / g2 / 1000.0
            s = (
                f"{ad}, levha {_f(b, 0)} x {_f(t, 0)} mm, {n} delik" + (f" (d0 {_f(d0, 1)} mm)" if n else "") + f": brüt kesit {_f(ag, 0)} mm2, net kesit {_f(an, 0)} mm2. "
                f"Akma kapasitesi {_f(npl, 1)} kN (A fy / gamma M0), kopma kapasitesi {_f(nu, 1)} kN (0,9 Anet fu / gamma M2); belirleyici {_f(min(npl, nu), 1)} kN."
            )
            return s + " Blok kopma, ofsetli delikler ve eksantriklik kontrol edilmedi. Ön boyutlandırmadır."
        return "Geçerli bir işlem belirlenemedi. İşlemler: civata_kapasite, civata_adedi, kaynak_kapasite, levha_kontrol."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
