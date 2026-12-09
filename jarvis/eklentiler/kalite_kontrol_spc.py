"""Kalite kontrol: Cp/Cpk süreç yeterliliği, Xbar-R ve p kontrol kartları, kabul örnekleme planı (S042)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "kalite_kontrol_spc",
    "description": (
        "İstatistiksel süreç kontrolü ön hesabı. islem=yetenek: ölçüm verisinden ya da ortalama ve standart sapmadan Cp, Cpk, tahmini hata oranı (ppm). "
        "islem=xbar_r: alt gruplardan Xbar-R kontrol kartı sınırları, kontrol dışı noktalar ve 7 noktalık seri kuralı. "
        "islem=p_karti: hatalı oranı (p) kontrol kartı sınırları. "
        "islem=ornekleme: tek örneklemeli kabul planı (n, c) için kabul olasılığı (OC eğrisi noktaları), ortalama çıkış kalitesi. "
        "Örnekler: 'toleranslar 9,85 ile 10,15, ölçümler şunlar Cpk', 'alt grup 5 parça, ortalamalar ve ranjlar Xbar-R sınırları', 'n 50, kabul 1, hata oranı yüzde 2 kabul olasılığı'. "
        "Tolerans sınırları, alt grup verileri, örnek sayısı ve kabul sayısı sendendir; uydurmam. Xbar-R katsayıları (A2, D3, D4, d2) standart SPC tablosundan, 2 ile 10 alt grup büyüklüğü için gömülüdür. "
        "Cp ve ppm hesabı normal dağılım ve kararlı süreç varsayar; kararlılığı kontrol kartıyla ayrıca doğrula. Ön hesaptır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["yetenek", "xbar_r", "p_karti", "ornekleme"], "description": "Yapılacak hesap."},
            "usl": {"type": "number", "description": "Üst tolerans sınırı."},
            "lsl": {"type": "number", "description": "Alt tolerans sınırı."},
            "veriler": {"type": "array", "description": "Ölçüm değerleri (yetenek için).", "items": {"type": "number"}},
            "ortalama": {"type": "number", "description": "Süreç ortalaması (veri yerine)."},
            "sigma": {"type": "number", "description": "Süreç standart sapması (veri yerine)."},
            "altgruplar": {"type": "array", "description": "Alt gruplar: her biri ölçüm listesi (xbar_r).", "items": {"type": "array", "items": {"type": "number"}}},
            "hatali_sayilari": {"type": "array", "description": "Her örnekteki hatalı sayısı (p_karti).", "items": {"type": "number"}},
            "ornek_buyuklugu": {"type": "number", "description": "Her örnekteki parça sayısı (p_karti)."},
            "n": {"type": "number", "description": "Örnek büyüklüğü n (ornekleme)."},
            "c": {"type": "number", "description": "Kabul sayısı c (en çok c hatalı olunca parti kabul)."},
            "hata_oranlari": {"type": "array", "description": "Parti hata oranları (0-1 arası ya da yüzde), kabul olasılığı bulunacak.", "items": {"type": "number"}},
            "parti_buyuklugu": {"type": "number", "description": "Parti büyüklüğü N (ortalama çıkış kalitesi için, isteğe bağlı)."},
        },
        "required": ["islem"],
    },
}

# Standart SPC katsayıları: n -> (A2, D3, D4, d2)
_KATSAYI = {
    2: (1.880, 0.0, 3.267, 1.128), 3: (1.023, 0.0, 2.574, 1.693), 4: (0.729, 0.0, 2.282, 2.059),
    5: (0.577, 0.0, 2.114, 2.326), 6: (0.483, 0.0, 2.004, 2.534), 7: (0.419, 0.076, 1.924, 2.704),
    8: (0.373, 0.136, 1.864, 2.847), 9: (0.337, 0.184, 1.816, 2.970), 10: (0.308, 0.223, 1.777, 3.078),
}


class _Hata(Exception):
    pass


def _n(p: dict, ad: str, etiket: str, *, zorunlu: bool = False, varsayilan=None, alt=None, ust=None):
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
    if (alt is not None and x <= alt) or (ust is not None and x > ust):
        raise _Hata(f"{etiket} {alt} değerinden büyük ve en çok {ust} olmalı; hesap yapılamadı.")
    return x


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _sayilar(p: dict, ad: str, en_az: int, etiket: str) -> list:
    v = p.get(ad)
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            v = [x for x in v.replace(";", " ").replace(",", ".").split()]
    if not isinstance(v, list) or len(v) < en_az:
        raise _Hata(f"{etiket} için en az {en_az} değer gerekli; hesap yapılamadı.")
    try:
        out = [float(str(x).replace(",", ".")) if isinstance(x, str) else float(x) for x in v]
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} sayılardan oluşmalı; hesap yapılamadı.")
    if any(not math.isfinite(x) for x in out):
        raise _Hata(f"{etiket} sayılardan oluşmalı; hesap yapılamadı.")
    return out


def _phi(z: float) -> float:
    return 0.5 * math.erfc(-z / math.sqrt(2.0))


def _yetenek(p: dict) -> str:
    usl = _n(p, "usl", "Üst tolerans sınırı")
    lsl = _n(p, "lsl", "Alt tolerans sınırı")
    if usl is None and lsl is None:
        raise _Hata("En az bir tolerans sınırı (usl ya da lsl) gerekli; hesap yapılamadı.")
    if usl is not None and lsl is not None and usl <= lsl:
        raise _Hata("Üst sınır alt sınırdan büyük olmalı; hesap yapılamadı.")
    if p.get("veriler") not in (None, "", []):
        x = _sayilar(p, "veriler", 2, "Ölçümler")
        n = len(x)
        mu = sum(x) / n
        sg = math.sqrt(sum((v - mu) ** 2 for v in x) / (n - 1))
        kaynak = f"{n} ölçüm, ortalama {_f(mu, 4)}, standart sapma {_f(sg, 4)} (n-1)"
        if sg == 0:
            raise _Hata("Ölçümlerin hepsi aynı; standart sapma sıfır, yeterlilik hesaplanamaz.")
    else:
        mu = _n(p, "ortalama", "Ortalama", zorunlu=True)
        sg = _n(p, "sigma", "Standart sapma", zorunlu=True, alt=0, ust=1e12)
        kaynak = f"ortalama {_f(mu, 4)}, sigma {_f(sg, 4)} (verilen)"
    parca = []
    cpu = (usl - mu) / (3.0 * sg) if usl is not None else None
    cpl = (mu - lsl) / (3.0 * sg) if lsl is not None else None
    cp = (usl - lsl) / (6.0 * sg) if usl is not None and lsl is not None else None
    cpk = min(v for v in (cpu, cpl) if v is not None)
    if cp is not None:
        parca.append(f"Cp {_f(cp, 3)}")
    parca.append(f"Cpk {_f(cpk, 3)}")
    if cpu is not None:
        parca.append(f"CPU {_f(cpu, 3)}")
    if cpl is not None:
        parca.append(f"CPL {_f(cpl, 3)}")
    ppm = 0.0
    if usl is not None:
        ppm += (1.0 - _phi((usl - mu) / sg)) * 1e6
    if lsl is not None:
        ppm += _phi((lsl - mu) / sg) * 1e6
    yorum = ("yeterli (1,33 ve üstü)" if cpk >= 1.33 else ("sınırda, iyileştirme gerekir (1,00 ile 1,33)" if cpk >= 1.0 else "yetersiz (1,00 altı)"))
    s = f"{kaynak}: " + ", ".join(parca) + f". Normal dağılımla tahmini sınır dışı oranı {_f(ppm, 0)} ppm. Cpk {yorum}"
    if cp is not None and cp - cpk > 0.1:
        s += "; Cp ile Cpk farkı süreç ortalamasının tolerans ortasından kaydığını gösterir"
    return s + ". 1,33 ve 1,00 eşikleri yaygın genel kriterlerdir, müşteri şartnamesi farklı olabilir. Normal dağılım ve kararlı süreç varsayıldı. Ön hesaptır."


def _xbar_r(p: dict) -> str:
    g = p.get("altgruplar")
    if isinstance(g, str):
        try:
            g = json.loads(g)
        except ValueError:
            raise _Hata("Alt gruplar geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(g, list) or len(g) < 2:
        raise _Hata("En az 2 alt grup gerekli; hesap yapılamadı.")
    boyut = {len(x) if isinstance(x, list) else -1 for x in g}
    if len(boyut) != 1:
        raise _Hata("Tüm alt grupların büyüklüğü aynı olmalı; hesap yapılamadı.")
    n = boyut.pop()
    if n not in _KATSAYI:
        raise _Hata("Alt grup büyüklüğü 2 ile 10 arasında olmalı; hesap yapılamadı.")
    try:
        gr = [[float(v) for v in x] for x in g]
    except (TypeError, ValueError):
        raise _Hata("Alt grup değerleri sayı olmalı; hesap yapılamadı.")
    if any(not math.isfinite(v) for x in gr for v in x):
        raise _Hata("Alt grup değerleri sayı olmalı; hesap yapılamadı.")
    a2, d3, d4, d2 = _KATSAYI[n]
    xb = [sum(x) / n for x in gr]
    rr = [max(x) - min(x) for x in gr]
    xx = sum(xb) / len(xb)
    rb = sum(rr) / len(rr)
    ux, lx = xx + a2 * rb, xx - a2 * rb
    ur, lr = d4 * rb, d3 * rb
    dis = []
    for i, v in enumerate(xb, 1):
        if v > ux or v < lx:
            dis.append(f"{i}. alt grup ortalaması {_f(v, 4)}")
    for i, v in enumerate(rr, 1):
        if v > ur or v < lr:
            dis.append(f"{i}. alt grup ranjı {_f(v, 4)}")
    seri = ""
    ust = alt = 0
    for i, v in enumerate(xb, 1):
        ust = ust + 1 if v > xx else 0
        alt = alt + 1 if v < xx else 0
        if ust >= 7 or alt >= 7:
            seri = f" {i}. noktada ortalamanın aynı tarafında 7 ardışık nokta var (kayma işareti)."
            break
    sg = rb / d2
    s = (f"{len(gr)} alt grup, büyüklük {n}. Xbar kartı: merkez {_f(xx, 4)}, UCL {_f(ux, 4)}, LCL {_f(lx, 4)}. R kartı: merkez {_f(rb, 4)}, UCL {_f(ur, 4)}, LCL {_f(lr, 4)}. "
         f"Rbar/d2 ile tahmini süreç sigması {_f(sg, 4)}. ")
    s += ("Kontrol dışı: " + "; ".join(dis) + ". " if dis else "Sınır dışı nokta yok. ") + (seri.strip() + " " if seri else "")
    return s + "Sınırlar ±3 sigma üzerindendir, tolerans sınırları değildir. Kontrol dışı nokta varsa sınırları o noktaları inceleyip çıkararak yeniden hesapla. Ön hesaptır."


def _p_karti(p: dict) -> str:
    d = _sayilar(p, "hatali_sayilari", 2, "Hatalı sayıları")
    n = _n(p, "ornek_buyuklugu", "Örnek büyüklüğü", zorunlu=True, alt=0, ust=1e9)
    if any(x < 0 or x > n for x in d):
        raise _Hata("Hatalı sayısı 0 ile örnek büyüklüğü arasında olmalı; hesap yapılamadı.")
    pb = sum(d) / (len(d) * n)
    sg = math.sqrt(pb * (1.0 - pb) / n)
    u, l = pb + 3.0 * sg, max(0.0, pb - 3.0 * sg)
    dis = [f"{i}. örnek {_f(x / n, 4)}" for i, x in enumerate(d, 1) if x / n > u or x / n < l]
    s = (f"{len(d)} örnek, her biri {_f(n, 0)} parça: ortalama hatalı oranı p {_f(pb, 4)} (yüzde {_f(pb * 100, 2)}), UCL {_f(u, 4)}, LCL {_f(l, 4)}" + (" (negatif çıkan alt sınır 0 alındı)" if pb - 3.0 * sg < 0 else "") + ". ")
    s += ("Kontrol dışı: " + "; ".join(dis) + ". " if dis else "Sınır dışı nokta yok. ")
    return s + "Örnek büyüklükleri eşit varsayıldı; değişkense her örnek için ayrı sınır gerekir. Ön hesaptır."


def _orani(v: float) -> float:
    if v < 0 or v > 100:
        raise _Hata("Hata oranı 0 ile 1 (ya da 0 ile 100 yüzde) arasında olmalı; hesap yapılamadı.")
    return v / 100.0 if v > 1.0 else v


def _ornekleme(p: dict) -> str:
    n = int(_n(p, "n", "Örnek büyüklüğü n", zorunlu=True, alt=0, ust=1e6))
    c = int(_n(p, "c", "Kabul sayısı c", zorunlu=True, alt=-1, ust=1e6))
    if c >= n:
        raise _Hata("Kabul sayısı c, örnek büyüklüğünden küçük olmalı; hesap yapılamadı.")
    pl = _sayilar(p, "hata_oranlari", 1, "Hata oranları")
    N = _n(p, "parti_buyuklugu", "Parti büyüklüğü", alt=0, ust=1e9)
    if N is not None and N < n:
        raise _Hata("Parti büyüklüğü örnek büyüklüğünden küçük olamaz; hesap yapılamadı.")
    parca = []
    for v in pl:
        q = _orani(v)
        pa = sum(math.comb(n, k) * q ** k * (1.0 - q) ** (n - k) for k in range(c + 1))
        t = f"hata yüzde {_f(q * 100, 2)}: kabul olasılığı {_f(pa, 4)}"
        if N is not None:
            t += f", ortalama çıkış kalitesi yüzde {_f(q * pa * (N - n) / N * 100, 3)}"
        parca.append(t)
    return (f"Tek örneklemeli plan n {n}, c {c} (en çok {c} hatalı çıkarsa parti kabul), binom dağılımla: " + "; ".join(parca) +
            ". Reddedilen partide yüzde yüz muayene ve hatalıların sağlamla değişimi varsayılarak çıkış kalitesi hesaplandı. AQL ve LTPD'ye göre plan seçimi senin şartnamene bağlıdır. Ön hesaptır.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"yetenek": _yetenek, "xbar_r": _xbar_r, "p_karti": _p_karti, "ornekleme": _ornekleme}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: yetenek, xbar_r, p_karti, ornekleme."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
