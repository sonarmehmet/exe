"""Yorulma ön analizi: yorulma sınırı (Marin), Goodman, Gerber ve Soderberg emniyet katsayısı, S-N eğrisinden ömür, Miner kümülatif hasar (S036)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "yorulma_omur_analizi",
    "description": (
        "Yorulma ön analizi. islem=sinir_hesabi: çekme dayanımından ve Marin faktörlerinden düzeltilmiş yorulma sınırı Se. "
        "islem=emniyet_katsayisi: genlik ve ortalama gerilmeden Goodman, Gerber ya da Soderberg ile sonsuz ömür emniyet katsayısı, çentik faktörü ve ilk çevrim akma kontrolü (Langer). "
        "islem=omur_hesabi: S-N eğrisinden verilen gerilme genliğinde çevrim sayısı, ya da verilen ömürde dayanılabilen gerilme. "
        "islem=miner: farklı gerilme düzeylerindeki çevrimlerden Miner kümülatif hasar oranı ve kalan ömür. "
        "Örnekler: 'Sut 600 MPa için yorulma sınırı', 'genlik 80 ortalama 100 MPa Goodman emniyet katsayısı', '250 MPa genlikte kaç çevrim', '10 bin çevrim 250 MPa ve 50 bin çevrim 180 MPa Miner'. "
        "Çekme ve akma dayanımı ile Marin faktörleri (yüzey, boyut, yükleme, sıcaklık, güvenilirlik), çentik faktörü Kt ve duyarlılık q, S-N eğrisi sabiti f malzeme ve yüzey tablolarından gelir, sen ver; uydurmam. "
        "Yorulma sınırı için verilmezse çelikte Se' = 0,5 Sut kuralı kullanılır (Sut 1400 MPa üstünde 700 MPa). "
        "Sonuç ön boyutlandırmadır, kritik parçalarda deney ve standartlara göre doğrulama gerekir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["sinir_hesabi", "emniyet_katsayisi", "omur_hesabi", "miner"], "description": "Yapılacak hesap."},
            "sut_mpa": {"type": "number", "description": "Çekme dayanımı Sut, MPa."},
            "sy_mpa": {"type": "number", "description": "Akma dayanımı Sy, MPa (Soderberg ve akma kontrolü için)."},
            "se_mpa": {"type": "number", "description": "Düzeltilmiş yorulma sınırı Se, MPa (verilmezse sinir_hesabi ile bulunur)."},
            "se_ham_mpa": {"type": "number", "description": "Numune yorulma sınırı Se', MPa (verilmezse çelik için 0,5 Sut)."},
            "ka": {"type": "number", "description": "Yüzey faktörü ka (tablodan). Varsayılan 1."},
            "kb": {"type": "number", "description": "Boyut faktörü kb. Varsayılan 1."},
            "kc": {"type": "number", "description": "Yükleme faktörü kc. Varsayılan 1."},
            "kd": {"type": "number", "description": "Sıcaklık faktörü kd. Varsayılan 1."},
            "ke": {"type": "number", "description": "Güvenilirlik faktörü ke. Varsayılan 1."},
            "kdiger": {"type": "number", "description": "Diğer etkiler faktörü. Varsayılan 1."},
            "genlik_mpa": {"type": "number", "description": "Gerilme genliği sigma_a, MPa."},
            "ortalama_mpa": {"type": "number", "description": "Ortalama gerilme sigma_m, MPa. Varsayılan 0."},
            "maks_mpa": {"type": "number", "description": "En büyük gerilme, MPa (genlik ve ortalama yerine, min ile birlikte)."},
            "min_mpa": {"type": "number", "description": "En küçük gerilme, MPa."},
            "kriter": {"type": "string", "enum": ["goodman", "gerber", "soderberg"], "description": "Ortalama gerilme kriteri. Varsayılan goodman."},
            "kt": {"type": "number", "description": "Teorik gerilme yığılma faktörü Kt."},
            "q": {"type": "number", "description": "Çentik duyarlılığı q, 0-1 (Kt ile birlikte)."},
            "kf": {"type": "number", "description": "Yorulma çentik faktörü Kf (Kt ve q yerine doğrudan)."},
            "f": {"type": "number", "description": "S-N eğrisi 1000 çevrim dayanım oranı f, 0,5-1. Varsayılan 0,9 (düşük ve orta mukavemetli çelik için yaklaşık; yüksek mukavemette daha düşüktür, sen ver)."},
            "cevrim": {"type": "number", "description": "İstenen ömür, çevrim sayısı (dayanılabilen gerilme için)."},
            "bloklar": {
                "type": "array",
                "description": "Miner için yük blokları. Her biri: ad, tekrar (uygulanan çevrim), omur (o düzeydeki ömür) ya da genlik_mpa (tam değişken eşdeğer gerilme genliği) ve isteğe bağlı ortalama_mpa.",
                "items": {
                    "type": "object",
                    "properties": {
                        "ad": {"type": "string", "description": "Blok adı."},
                        "tekrar": {"type": "number", "description": "Uygulanan çevrim sayısı n."},
                        "omur": {"type": "number", "description": "O gerilme düzeyindeki ömür N."},
                        "genlik_mpa": {"type": "number", "description": "Gerilme genliği, MPa (omur yerine)."},
                        "ortalama_mpa": {"type": "number", "description": "Ortalama gerilme, MPa (isteğe bağlı)."},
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


def _se_ham(p: dict, sut: float) -> tuple[float, str]:
    sh = _n(p, "se_ham_mpa", "Numune yorulma sınırı", alt=10, ust=3000)
    if sh is not None:
        return sh, "verilen numune yorulma sınırı"
    return (0.5 * sut if sut <= 1400.0 else 700.0), ("0,5 Sut kuralı" if sut <= 1400.0 else "700 MPa üst sınırı (Sut 1400 MPa üstü)")


def _marin(p: dict) -> tuple[float, list[float]]:
    adlar = ("ka", "kb", "kc", "kd", "ke", "kdiger")
    degerler = [_n(p, a, f"Faktör {a}", varsayilan=1.0, alt=0.05, ust=2.0) for a in adlar]
    carpim = 1.0
    for d in degerler:
        carpim *= d
    return carpim, degerler


def _sinir(p: dict) -> tuple[float, float, str]:
    """(Se, Sut, açıklama)."""
    se = _n(p, "se_mpa", "Yorulma sınırı Se", alt=10, ust=3000)
    sut = _n(p, "sut_mpa", "Çekme dayanımı Sut", zorunlu=se is None, alt=50, ust=5000)
    if se is not None:
        return se, sut or 0.0, "verilen Se"
    sh, kaynak = _se_ham(p, sut)
    c, _d = _marin(p)
    return sh * c, sut, f"Se' {_f(sh, 1)} MPa ({kaynak}) x Marin çarpımı {_f(c, 3)}"


def _kf(p: dict) -> tuple[float, str]:
    kf = _n(p, "kf", "Kf", alt=1.0, ust=20)
    if kf is not None:
        return kf, f"Kf {_f(kf, 2)}"
    kt = _n(p, "kt", "Kt", alt=1.0, ust=20)
    if kt is None:
        return 1.0, ""
    q = _n(p, "q", "Çentik duyarlılığı q", zorunlu=True, alt=0, ust=1)
    kf = 1.0 + q * (kt - 1.0)
    return kf, f"Kf {_f(kf, 2)} (Kt {_f(kt, 2)}, q {_f(q, 2)})"


def _sn_sabitleri(sut: float, se: float, f: float) -> tuple[float, float]:
    if f * sut <= se:
        raise _Hata("f x Sut değeri Se'den büyük olmalı (S-N eğrisi için); f ya da Se'yi kontrol et. Hesap yapılamadı.")
    a = (f * sut) ** 2 / se
    b = -math.log10(f * sut / se) / 3.0
    return a, b


def _esdeger_tam_degisken(sa: float, sm: float, sut: float) -> tuple[float, str]:
    """Goodman'a göre tam değişken eşdeğer genlik."""
    if sm <= 0:
        return sa, " Ortalama gerilme basma ya da sıfır olduğundan etkisi ihmal edildi."
    if sm >= sut:
        raise _Hata("Ortalama gerilme çekme dayanımına eşit ya da büyük; yorulma ömrü tanımsız, hesap yapılamadı.")
    return sa / (1.0 - sm / sut), ""


def _genlik_ortalama(p: dict) -> tuple[float, float]:
    sa = _n(p, "genlik_mpa", "Gerilme genliği", alt=0, ust=1e5)
    mx = _n(p, "maks_mpa", "En büyük gerilme", alt=-1e5, ust=1e5)
    mn = _n(p, "min_mpa", "En küçük gerilme", alt=-1e5, ust=1e5)
    if sa is None and mx is not None and mn is not None:
        if mx < mn:
            raise _Hata("En büyük gerilme en küçüğünden küçük olamaz; hesap yapılamadı.")
        return (mx - mn) / 2.0, (mx + mn) / 2.0
    if sa is None:
        raise _Hata("Gerilme genliği ya da en büyük ve en küçük gerilme gerekli; hesap yapılamadı.")
    sm = _n(p, "ortalama_mpa", "Ortalama gerilme", varsayilan=0.0, alt=-1e5, ust=1e5)
    return sa, sm


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()

        if islem == "sinir_hesabi":
            sut = _n(p, "sut_mpa", "Çekme dayanımı Sut", zorunlu=True, alt=50, ust=5000)
            sh, kaynak = _se_ham(p, sut)
            c, d = _marin(p)
            se = sh * c
            return (f"Sut {_f(sut, 0)} MPa: numune yorulma sınırı Se' {_f(sh, 1)} MPa ({kaynak}). Marin faktörleri ka {_f(d[0], 3)}, kb {_f(d[1], 3)}, kc {_f(d[2], 3)}, kd {_f(d[3], 3)}, ke {_f(d[4], 3)}, diğer {_f(d[5], 3)}, "
                    f"çarpım {_f(c, 3)}: düzeltilmiş yorulma sınırı Se {_f(se, 1)} MPa. Faktörler senin verdiğin tablo değerleridir, verilmeyen 1 alındı. 0,5 Sut kuralı yalnızca çelik içindir. Ön hesaptır.")

        if islem == "emniyet_katsayisi":
            se, sut, ac = _sinir(p)
            if sut <= 0:
                sut = _n(p, "sut_mpa", "Çekme dayanımı Sut", zorunlu=True, alt=50, ust=5000)
            sa, sm = _genlik_ortalama(p)
            kf, kf_ac = _kf(p)
            sa_e, sm_e = sa * kf, sm * kf
            kriter = str(p.get("kriter") or "goodman").strip().lower()
            if kriter not in ("goodman", "gerber", "soderberg"):
                raise _Hata("Kriter goodman, gerber ya da soderberg olmalı; hesap yapılamadı.")
            if sa_e <= 0 and sm_e <= 0:
                raise _Hata("Gerilme genliği sıfırdan büyük olmalı; hesap yapılamadı.")
            if kriter == "goodman":
                n = 1.0 / (sa_e / se + max(sm_e, 0.0) / sut)
            elif kriter == "soderberg":
                sy = _n(p, "sy_mpa", "Akma dayanımı Sy", zorunlu=True, alt=20, ust=5000)
                n = 1.0 / (sa_e / se + max(sm_e, 0.0) / sy)
            else:
                if sm_e <= 0:
                    n = se / sa_e
                else:
                    n = 0.5 * (sut / sm_e) ** 2 * (sa_e / se) * (-1.0 + math.sqrt(1.0 + (2.0 * sm_e * se / (sut * sa_e)) ** 2))
            s = (f"Genlik {_f(sa, 1)} MPa, ortalama {_f(sm, 1)} MPa" + (f", {kf_ac}" if kf_ac else "") + f", Se {_f(se, 1)} MPa ({ac}), Sut {_f(sut, 0)} MPa: "
                 f"{kriter.capitalize()} emniyet katsayısı {_f(n, 2)}" + (" (yetersiz, 1'in altında)." if n < 1.0 else "."))
            sy2 = _n(p, "sy_mpa", "Akma dayanımı Sy", alt=20, ust=5000)
            if sy2 is not None:
                ny = sy2 / (sa_e + sm_e) if (sa_e + sm_e) > 0 else float("inf")
                s += f" İlk çevrimde akma emniyet katsayısı {_f(ny, 2)} (Langer)" + (", akma riski var." if ny < 1.0 else ".")
            return s + " Çentik faktörü hem genliğe hem ortalamaya uygulandı (basit yaklaşım). Sonsuz ömür kontrolüdür. Ön hesaptır."

        if islem == "omur_hesabi":
            se, sut, ac = _sinir(p)
            if sut <= 0:
                sut = _n(p, "sut_mpa", "Çekme dayanımı Sut", zorunlu=True, alt=50, ust=5000)
            f = _n(p, "f", "f", varsayilan=0.9, alt=0.5, ust=1.0)
            a, b = _sn_sabitleri(sut, se, f)
            baslik = f"Sut {_f(sut, 0)} MPa, Se {_f(se, 1)} MPa ({ac}), f {_f(f, 2)}: S-N eğrisi S = {_f(a, 1)} x N üzeri {_f(b, 4)}. "
            cev = _n(p, "cevrim", "İstenen ömür", alt=1e3, ust=1e6)
            if cev is not None:
                sf = a * cev ** b
                return baslik + f"{_f(cev, 0)} çevrimde dayanılabilen tam değişken gerilme genliği {_f(sf, 1)} MPa. Eğri 1000 ile 1 milyon çevrim arasında geçerlidir. Ön hesaptır."
            sa, sm = _genlik_ortalama(p)
            kf, kf_ac = _kf(p)
            sa_e, sm_e = sa * kf, sm * kf
            srev, not_ = _esdeger_tam_degisken(sa_e, sm_e, sut)
            s = baslik + f"Genlik {_f(sa, 1)} MPa, ortalama {_f(sm, 1)} MPa" + (f", {kf_ac}" if kf_ac else "") + f": tam değişken eşdeğer genlik {_f(srev, 1)} MPa.{not_} "
            if srev <= se:
                return s + "Bu gerilme yorulma sınırının altında: sonsuz ömür beklenir. Ön hesaptır."
            if srev >= f * sut:
                return s + "Bu gerilme 1000 çevrim dayanımını (f x Sut) aşıyor: ömür 1000 çevrimin altında, bu eğri geçerli değil; düşük çevrim yorulması ve statik dayanım ayrıca incelenmeli."
            n = (srev / a) ** (1.0 / b)
            return s + f"Tahmini ömür {_f(n, 0)} çevrim." + (" Bu değer 1 milyonun üzerinde, yorulma sınırına yakın bölgede belirsizlik büyüktür." if n > 1e6 else "") + " Ön hesaptır."

        if islem == "miner":
            liste = _liste(p, "bloklar")
            if not liste:
                raise _Hata("Blok listesi gerekli (tekrar ve omur ya da genlik_mpa); hesap yapılamadı.")
            sn = None
            toplam = 0.0
            parcalar = []
            for i, b_ in enumerate(liste, 1):
                if not isinstance(b_, dict):
                    raise _Hata(f"{i}. blok bilgisi geçersiz; hesap yapılamadı.")
                ad = str(b_.get("ad") or f"{i}. blok")
                n_i = _n(b_, "tekrar", f"{ad} çevrim sayısı", zorunlu=True, alt=0, ust=1e12)
                omur = _n(b_, "omur", f"{ad} ömrü", alt=1, ust=1e15)
                if omur is None:
                    if sn is None:
                        se, sut, _ac = _sinir(p)
                        if sut <= 0:
                            sut = _n(p, "sut_mpa", "Çekme dayanımı Sut", zorunlu=True, alt=50, ust=5000)
                        f = _n(p, "f", "f", varsayilan=0.9, alt=0.5, ust=1.0)
                        a, b = _sn_sabitleri(sut, se, f)
                        sn = (a, b, se, sut, f)
                    a, b, se, sut, f = sn
                    sa = _n(b_, "genlik_mpa", f"{ad} genliği", zorunlu=True, alt=0, ust=1e5)
                    sm = _n(b_, "ortalama_mpa", f"{ad} ortalama gerilmesi", varsayilan=0.0, alt=-1e5, ust=1e5)
                    srev, _n2 = _esdeger_tam_degisken(sa, sm, sut)
                    if srev <= se:
                        parcalar.append(f"{ad} hasar 0 (yorulma sınırı altında)")
                        continue
                    if srev >= f * sut:
                        raise _Hata(f"{ad} gerilmesi 1000 çevrim dayanımını aşıyor; Miner bu bölgede kullanılamaz. Hesap yapılamadı.")
                    omur = (srev / a) ** (1.0 / b)
                hasar = n_i / omur
                toplam += hasar
                parcalar.append(f"{ad} {_f(hasar, 4)}")
            s = f"Kümülatif hasar oranı D {_f(toplam, 4)} ({'; '.join(parcalar)}). "
            if toplam <= 0:
                return s + "Hasar yok. Ön hesaptır."
            s += (f"D 1'e ulaşınca kırılma beklenir: bu yük bloğu yaklaşık {_f(1.0 / toplam, 1)} kez tekrarlanabilir" + (", yani şu an kırılma sınırı aşılmış." if toplam >= 1.0 else f", kalan ömür oranı yüzde {_f((1.0 - toplam) * 100, 1)}."))
            return s + " Miner kuralı yük sırasını ve ortalama gerilmeyi hesaba katmaz, kritik parçalarda D için 1 yerine daha küçük bir sınır seçilebilir. Ön hesaptır."

        return "Geçerli bir işlem belirlenemedi. İşlemler: sinir_hesabi, emniyet_katsayisi, omur_hesabi, miner."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
