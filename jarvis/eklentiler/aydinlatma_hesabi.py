"""Aydınlatma ön hesapları: oda indeksi, armatür sayısı, lüks kontrolü, güç yoğunluğu, yerleşim (S009)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "aydinlatma_hesabi",
    "description": (
        "Aydınlatma ön hesapları (lümen yöntemi). islem=oda_indeksi: oda indeksi k. islem=armatur_sayisi: hedef lüks için gereken armatür sayısı. "
        "islem=lux_kontrol: verilen armatür sayısıyla ortalama lüks. islem=guc_yogunlugu: W/m2 ve 100 lüks başına W/m2. islem=yerlesim: armatürleri ızgaraya dizme ve aralık kontrolü. "
        "Örnekler: '6x8 metre ofise kaç armatür', 'bu odada kaç lüks olur', 'armatür aralığı ne olsun'. "
        "Hedef lüks, armatür ışık akısı ve kullanım faktörü (CU) katalog ve standarttan gelir, sen ver; uydurmam. Sonuç ön boyutlandırmadır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["oda_indeksi", "armatur_sayisi", "lux_kontrol", "guc_yogunlugu", "yerlesim"], "description": "Yapılacak hesap."},
            "en_m": {"type": "number", "description": "Oda eni metre."},
            "boy_m": {"type": "number", "description": "Oda boyu metre."},
            "yukseklik_m": {"type": "number", "description": "Armatür ile çalışma düzlemi arası yükseklik metre."},
            "hedef_lux": {"type": "number", "description": "Hedef ortalama aydınlık düzeyi lüks (standarttan)."},
            "armatur_lumen": {"type": "number", "description": "Bir armatürün toplam ışık akısı lümen (katalogdan)."},
            "kullanim_faktoru": {"type": "number", "description": "Kullanım faktörü CU, 0,05-1 (armatür kataloğunun oda indeksi tablosundan)."},
            "bakim_faktoru": {"type": "number", "description": "Bakım faktörü MF, 0,1-1. Varsayılan 0,8."},
            "armatur_adedi": {"type": "integer", "description": "Armatür sayısı (lux_kontrol, guc_yogunlugu, yerlesim için)."},
            "armatur_gucu_w": {"type": "number", "description": "Bir armatürün gücü watt (guc_yogunlugu için)."},
            "max_aralik_yukseklik_orani": {"type": "number", "description": "Katalogdaki en büyük aralık/yükseklik oranı (yerlesim kontrolü için, isteğe bağlı)."},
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


def _oda(p: dict) -> tuple[float, float, float]:
    a = _n(p, "en_m", "Oda eni", zorunlu=True, alt=0.5, ust=1000)
    b = _n(p, "boy_m", "Oda boyu", zorunlu=True, alt=0.5, ust=1000)
    h = _n(p, "yukseklik_m", "Armatür-çalışma düzlemi yüksekliği", zorunlu=True, alt=0.3, ust=50)
    return a, b, h


def _k(a: float, b: float, h: float) -> float:
    return a * b / (h * (a + b))


def _lm(p: dict) -> tuple[float, float, float]:
    phi = _n(p, "armatur_lumen", "Armatür ışık akısı", zorunlu=True, alt=1, ust=1000000)
    cu = _n(p, "kullanim_faktoru", "Kullanım faktörü (CU)", zorunlu=True, alt=0.05, ust=1)
    mf = _n(p, "bakim_faktoru", "Bakım faktörü", varsayilan=0.8, alt=0.1, ust=1)
    return phi, cu, mf


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "oda_indeksi":
            a, b, h = _oda(p)
            k = _k(a, b, h)
            return f"{_f(a, 1)} x {_f(b, 1)} m oda, yükseklik {_f(h, 2)} m: oda indeksi k = {_f(k)}. Bu değerle armatür kataloğundaki kullanım faktörü (CU) tablosundan okuma yapılır. Ön boyutlandırmadır."
        if islem == "armatur_sayisi":
            a, b, h = _oda(p)
            e = _n(p, "hedef_lux", "Hedef lüks", zorunlu=True, alt=1, ust=100000)
            phi, cu, mf = _lm(p)
            alan = a * b
            n = e * alan / (phi * cu * mf)
            adet = math.ceil(n - 1e-9)
            gercek = adet * phi * cu * mf / alan
            return (
                f"Alan {_f(alan, 1)} m2, oda indeksi {_f(_k(a, b, h))}, hedef {_f(e, 0)} lüks, armatür {_f(phi, 0)} lümen, CU {_f(cu)}, MF {_f(mf)}: "
                f"gereken {_f(n)} armatür, yukarı yuvarlayınca {adet} adet. {adet} armatürle ortalama yaklaşık {_f(gercek, 0)} lüks. Lümen yöntemi ön boyutlandırmadır; yerleşimle birlikte aydınlatma programıyla doğrulanmalıdır."
            )
        if islem == "lux_kontrol":
            a, b, h = _oda(p)
            n = _n(p, "armatur_adedi", "Armatür adedi", zorunlu=True, alt=1, ust=100000)
            phi, cu, mf = _lm(p)
            e = n * phi * cu * mf / (a * b)
            hedef = _n(p, "hedef_lux", "Hedef lüks", alt=1, ust=100000)
            durum = ""
            if hedef:
                durum = " Hedefi karşılıyor." if e >= hedef else f" Hedefin ({_f(hedef, 0)} lüks) altında kalıyor."
            return f"{_f(n, 0)} armatür, {_f(a * b, 1)} m2, CU {_f(cu)}, MF {_f(mf)}: ortalama yaklaşık {_f(e, 0)} lüks.{durum} Ön boyutlandırmadır."
        if islem == "guc_yogunlugu":
            a, b = _n(p, "en_m", "Oda eni", zorunlu=True, alt=0.5, ust=1000), _n(p, "boy_m", "Oda boyu", zorunlu=True, alt=0.5, ust=1000)
            n = _n(p, "armatur_adedi", "Armatür adedi", zorunlu=True, alt=1, ust=100000)
            w = _n(p, "armatur_gucu_w", "Armatür gücü", zorunlu=True, alt=0.1, ust=100000)
            toplam = n * w
            yog = toplam / (a * b)
            s = f"Toplam {_f(toplam, 0)} W, alan {_f(a * b, 1)} m2: güç yoğunluğu {_f(yog)} W/m2."
            e = _n(p, "hedef_lux", "Hedef lüks", alt=1, ust=100000)
            if e:
                s += f" 100 lüks başına {_f(yog / e * 100)} W/m2."
            return s + " Ön boyutlandırmadır."
        if islem == "yerlesim":
            a, b, h = _oda(p)
            n = int(_n(p, "armatur_adedi", "Armatür adedi", zorunlu=True, alt=1, ust=10000))
            r = max(1, round(math.sqrt(n * b / a)))
            c = math.ceil(n / r)
            sx, sy = a / c, b / r
            s = (
                f"{n} armatür için {r} sıra x {c} sütun ızgara ({r * c} yer): enine aralık {_f(sx)} m, boyuna aralık {_f(sy)} m; "
                f"duvara uzaklıklar yaklaşık {_f(sx / 2)} m ve {_f(sy / 2)} m."
            )
            if r * c != n:
                s += f" Izgara {r * c} yer verdiği için {r * c - n} armatür fazla çıkar; sayıyı ızgaraya uyacak şekilde ayarlamak daha düzenli olur."
            oran = _n(p, "max_aralik_yukseklik_orani", "Aralık/yükseklik oranı", alt=0.1, ust=10)
            if oran:
                m = max(sx, sy) / h
                s += f" En büyük aralık/yükseklik oranı {_f(m)}; katalog sınırı {_f(oran)}: " + ("uygun." if m <= oran else "aşılıyor, armatür sayısını artır ya da yüksekliği düşür.")
            return s + " Ön boyutlandırmadır."
        return "Geçerli bir işlem belirlenemedi. İşlemler: oda_indeksi, armatur_sayisi, lux_kontrol, guc_yogunlugu, yerlesim."
    except _Hata as exc:
        return str(exc)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
