"""Teknik resim okuma yardımcısı: ISO 286 tolerans/geçme, yüzey pürüzlülüğü, GD&T sembolleri, ölçü yazımı çözme (S053)."""

from __future__ import annotations

import json
import math
import re

PLUGIN = {
    "name": "teknik_resim_okuma",
    "description": (
        "Teknik resimdeki ölçü, tolerans ve işaretleri açıklar. islem=tolerans: anma ölçü ve sınıf (ör. 25 H7, 25 g6) için ISO 286 alt ve üst sapma, en büyük ve en küçük ölçü. "
        "islem=gecme: delik ve mil sınıfından (ör. H7/g6) boşluk ya da sıkılık sınırları ve geçme türü. "
        "islem=yuzey: Ra değerinden N sınıfı, tipik işleme yöntemi ve okunuşu; ya da N sınıfından Ra. "
        "islem=gdt: geometrik tolerans sembolünün (düzlemlik, silindiriklik, diklik, eş eksenlilik vb.) anlamı, referans gerekip gerekmediği ve ölçüsü. "
        "islem=olcu_coz: ölçü yazısını çözer (Ø25 H7, 25 ±0,05, 40 +0,1/-0,05, M8x1,25, 4xØ6 geçici, 45° gibi). "
        "Örnekler: 'Ø25 H7 toleransı ne', 'H7/g6 geçme', 'Ra 1,6 ne demek', 'eş eksenlilik sembolü', 'Ø12 +0,02/0 nasıl okunur'. "
        "Desteklenen anma ölçü 1 ile 500 mm. IT5 ile IT11 değerleri ISO 286-1 tablosundan; e, f, g, k, m, n ve E, F, G sapmaları formülle hesaplanır ve tablodan 1 ile 2 mikron farklı olabilir, kritik işte standart tablodan doğrula. "
        "Tipik yöntem aralıkları genel bilgidir, atölye imkanına göre değişir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["tolerans", "gecme", "yuzey", "gdt", "olcu_coz"], "description": "Yapılacak işlem."},
            "olcu": {"type": "number", "description": "Anma ölçü, mm (1 ile 500)."},
            "sinif": {"type": "string", "description": "Tolerans sınıfı, ör. H7, g6, js6, F8."},
            "delik": {"type": "string", "description": "Delik tolerans sınıfı, ör. H7."},
            "mil": {"type": "string", "description": "Mil tolerans sınıfı, ör. g6."},
            "ra": {"type": "number", "description": "Yüzey pürüzlülüğü Ra, mikrometre."},
            "n_sinifi": {"type": "string", "description": "Pürüzlülük sınıfı, ör. N7."},
            "sembol": {"type": "string", "description": "Geometrik tolerans sembolü adı, ör. düzlemlik."},
            "yazi": {"type": "string", "description": "Çözülecek ölçü yazısı."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


# ISO 286-1 temel tolerans değerleri, mikrometre (IT5..IT11).
_ARALIKLAR = [(1, 3), (3, 6), (6, 10), (10, 18), (18, 30), (30, 50), (50, 80), (80, 120), (120, 180), (180, 250), (250, 315), (315, 400), (400, 500)]
_IT = {
    5: [4, 5, 6, 8, 9, 11, 13, 15, 18, 20, 23, 25, 27],
    6: [6, 8, 9, 11, 13, 16, 19, 22, 25, 29, 32, 36, 40],
    7: [10, 12, 15, 18, 21, 25, 30, 35, 40, 46, 52, 57, 63],
    8: [14, 18, 22, 27, 33, 39, 46, 54, 63, 72, 81, 89, 97],
    9: [25, 30, 36, 43, 52, 62, 74, 87, 100, 115, 130, 140, 155],
    10: [40, 48, 58, 70, 84, 100, 120, 140, 160, 185, 210, 230, 250],
    11: [60, 75, 90, 110, 130, 160, 190, 220, 250, 290, 320, 360, 400],
}


def _f(x: float, nd: int = 2) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _s(x: float) -> str:
    """İşaretli mikrometre/mm metni."""
    return ("+" if x > 0 else "") + _f(x, 3)


def _aralik(d: float) -> int:
    if not (1 <= d <= 500):
        raise _Hata("Anma ölçü 1 ile 500 mm arasında olmalı; hesap yapılamadı.")
    for i, (a, b) in enumerate(_ARALIKLAR):
        if (d > a or (i == 0 and d >= a)) and d <= b:
            return i
    raise _Hata("Anma ölçü aralığı bulunamadı; hesap yapılamadı.")


def _sayi(v, etiket: str) -> float:
    if v is None or (isinstance(v, str) and not v.strip()):
        raise _Hata(f"{etiket} gerekli; hesap yapılamadı.")
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if not math.isfinite(x):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    return x


def _ayristir(sinif: str):
    m = re.fullmatch(r"\s*([A-Za-z]{1,2})\s*(\d{1,2})\s*", str(sinif or ""))
    if not m:
        raise _Hata("Tolerans sınıfı H7, g6, js6 gibi yazılmalı; hesap yapılamadı.")
    harf, kalite = m.group(1), int(m.group(2))
    if kalite not in _IT:
        raise _Hata("Desteklenen tolerans kaliteleri IT5 ile IT11; hesap yapılamadı.")
    delik = harf[0].isupper()
    h = harf.upper()
    if h not in ("H", "G", "F", "E", "JS") and delik:
        raise _Hata("Delik için desteklenen harfler H, G, F, E, JS; hesap yapılamadı.")
    if h not in ("H", "G", "F", "E", "JS", "K", "M", "N") and not delik:
        raise _Hata("Mil için desteklenen harfler h, g, f, e, js, k, m, n; hesap yapılamadı.")
    if (not delik) and h in ("K", "M", "N") and kalite > 7:
        raise _Hata("k, m, n harfleri IT7 e kadar desteklenir; hesap yapılamadı.")
    if (not delik) and h in ("K", "M", "N") and kalite < 5:
        raise _Hata("k, m, n harfleri IT5 ten başlar; hesap yapılamadı.")
    return h, kalite, delik


def _sapmalar(d: float, sinif: str):
    """(alt_sapma_um, ust_sapma_um, delik_mi, ad) döndürür."""
    h, kalite, delik = _ayristir(sinif)
    i = _aralik(d)
    it = _IT[kalite][i]
    a, b = _ARALIKLAR[i]
    gm = math.sqrt(a * b)
    if h == "H":
        return 0.0, float(it), delik, h + str(kalite)
    if h == "JS":
        return -it / 2.0, it / 2.0, delik, (h if delik else h.lower()) + str(kalite)
    # Temel sapma (mil için es ya da ei), formüller yaklaşıktır
    if h in ("G", "F", "E"):
        if h == "G":
            es = -round(2.5 * gm ** 0.34)
        elif h == "F":
            es = -round(5.5 * gm ** 0.41)
        else:
            es = -round(11 * gm ** 0.41)
        if gm < 3:
            raise _Hata("E, F, G sapmaları 3 mm üstü ölçülerde desteklenir; hesap yapılamadı.")
        ei_delik = -es  # delik alt sapması = - mil üst sapması
        if delik:
            return float(ei_delik), float(ei_delik + it), True, h + str(kalite)
        return float(es - it), float(es), False, h.lower() + str(kalite)
    if h == "K":
        ei = round(0.6 * gm ** (1 / 3)) if kalite <= 7 else 0
        return float(ei), float(ei + it), False, "k" + str(kalite)
    if h == "M":
        ei = _IT[7][i] - _IT[6][i]
        return float(ei), float(ei + it), False, "m" + str(kalite)
    if h == "N":
        ei = round(5 * gm ** 0.34)
        return float(ei), float(ei + it), False, "n" + str(kalite)
    raise _Hata("Tolerans harfi desteklenmiyor; hesap yapılamadı.")


def _su(x: float) -> str:
    return ("+" if x > 0 else "") + (f"{x:.0f}" if abs(x - round(x)) < 1e-9 else _f(x, 1))


def _alan_metni(d: float, alt: float, ust: float) -> str:
    return f"en küçük {_f(d + alt / 1000.0, 3)} mm, en büyük {_f(d + ust / 1000.0, 3)} mm"


def _tolerans(p: dict) -> str:
    d = _sayi(p.get("olcu"), "Anma ölçü")
    sinif = str(p.get("sinif") or "").strip()
    if not sinif:
        raise _Hata("Tolerans sınıfı gerekli (ör. H7, g6); hesap yapılamadı.")
    alt, ust, delik, ad = _sapmalar(d, sinif)
    tur = "delik" if delik else "mil"
    return (f"Ø{_f(d, 2)} {ad} ({tur}): alt sapma {_su(alt)} µm, üst sapma {_su(ust)} µm, tolerans alanı {_f(ust - alt, 0)} µm. "
            f"Ölçü sınırları: {_alan_metni(d, alt, ust)}. "
            "IT değeri ISO 286-1 tablosundan; temel sapma H, h, js dışında formülle hesaplandı, standart tablodan 1 ile 2 µm farklı olabilir. Ön bilgidir.")


def _gecme(p: dict) -> str:
    d = _sayi(p.get("olcu"), "Anma ölçü")
    dk = str(p.get("delik") or "").strip()
    ml = str(p.get("mil") or "").strip()
    if not dk or not ml:
        raise _Hata("Delik ve mil sınıfı gerekli (ör. H7 ve g6); hesap yapılamadı.")
    a1, u1, d1, n1 = _sapmalar(d, dk)
    a2, u2, d2, n2 = _sapmalar(d, ml)
    if not d1:
        raise _Hata("Delik sınıfı büyük harfle yazılmalı (ör. H7); hesap yapılamadı.")
    if d2:
        raise _Hata("Mil sınıfı küçük harfle yazılmalı (ör. g6); hesap yapılamadı.")
    maks = u1 - a2   # en büyük boşluk
    mins = a1 - u2   # en küçük boşluk (negatifse sıkılık)
    if mins >= 0:
        tur = "boşluklu geçme"
        s = f"en küçük boşluk {_f(mins, 0)} µm, en büyük boşluk {_f(maks, 0)} µm."
    elif maks <= 0:
        tur = "sıkı geçme"
        s = f"en küçük sıkılık {_f(-maks, 0)} µm, en büyük sıkılık {_f(-mins, 0)} µm."
    else:
        tur = "ara geçme"
        s = f"en büyük boşluk {_f(maks, 0)} µm, en büyük sıkılık {_f(-mins, 0)} µm."
    return (f"Ø{_f(d, 2)} {n1}/{n2}: {tur}, {s} Delik {_alan_metni(d, a1, u1)}; mil {_alan_metni(d, a2, u2)}. "
            "Delik esaslı sistemde delik H seçilir. Sapmalar formüle dayanır, kritik geçmede standart tablodan doğrula. Ön bilgidir.")


_N = [("N1", 0.025), ("N2", 0.05), ("N3", 0.1), ("N4", 0.2), ("N5", 0.4), ("N6", 0.8), ("N7", 1.6), ("N8", 3.2), ("N9", 6.3), ("N10", 12.5), ("N11", 25.0), ("N12", 50.0)]

# (Ra üst sınırı, tipik yöntem, tipik kullanım)
_YONTEM = [
    (0.1, "lepleme, süper finiş, parlatma", "ölçü blokları, hassas sızdırmazlık yüzeyleri"),
    (0.4, "honlama, ince taşlama", "hidrolik silindir içi, yüksek hassasiyetli rulman yatakları"),
    (0.8, "taşlama, ince tornalama", "rulman oturma yüzeyleri, kayar yüzeyler"),
    (1.6, "ince tornalama ve frezeleme, ince taşlama", "geçme yüzeyleri, mil muyluları, dişli yüzeyleri"),
    (3.2, "normal tornalama ve frezeleme", "genel işlenmiş yüzeyler, hareketsiz geçmeler"),
    (6.3, "kaba tornalama ve frezeleme", "önemsiz işlenmiş yüzeyler, gövde yüzeyleri"),
    (25.0, "kaba işleme, testere, dövme", "bağlantı gerektirmeyen kaba yüzeyler"),
]


def _yuzey(p: dict) -> str:
    ns = str(p.get("n_sinifi") or "").strip().upper()
    ra = p.get("ra")
    if ra is None and ns:
        m = re.fullmatch(r"N(\d{1,2})", ns)
        if not m or not (1 <= int(m.group(1)) <= 12):
            raise _Hata("Pürüzlülük sınıfı N1 ile N12 arasında olmalı; hesap yapılamadı.")
        ra = _N[int(m.group(1)) - 1][1]
        ad = ns
    else:
        ra = _sayi(ra, "Ra değeri")
        if ra <= 0 or ra > 100:
            raise _Hata("Ra değeri 0 ile 100 µm arasında olmalı; hesap yapılamadı.")
        ad = next((n for n, v in _N if abs(v - ra) < 1e-9), None)
    ust = next((y for y in _YONTEM if ra <= y[0] + 1e-9), None)
    if ust is None:
        yon, kul = "kaba işleme, dökümün ham yüzeyi", "işlenmeyen yüzeyler"
    else:
        yon, kul = ust[1], ust[2]
    sinif = ad if ad else "standart N sınıfı değil, en yakın " + min(_N, key=lambda t: abs(math.log(t[1] / ra)))[0]
    return (f"Ra {_f(ra, 3).rstrip('0').rstrip(',')} µm: {sinif}. Ortalama pürüzlülük sapması (Ra), profilin ortalama çizgiden mutlak sapmalarının ortalamasıdır; değer ne kadar küçükse yüzey o kadar düzgündür. "
            f"Tipik yöntem: {yon}. Tipik kullanım: {kul}. "
            "Yüzey işaretinde sayı en büyük izin verilen Ra dır; işaretin üstüne yatay çizgi eklenmişse talaş kaldırma zorunludur, içine daire konmuşsa yüzey talaş kaldırılmadan (ham) kalmalıdır. "
            "Yöntem aralıkları genel bilgidir, atölye ve malzemeye göre değişir.")


_GDT = {
    "düzlemlik": ("şekil", False, "yüzeyin iki paralel düzlem arasında kalması, tolerans bu düzlemler arası mesafedir", "conta ve temas yüzeyleri"),
    "doğrusallık": ("şekil", False, "bir çizginin ya da eksenin iki paralel doğru ya da bir silindir içinde kalması", "uzun miller, kılavuz yüzeyleri"),
    "yuvarlaklık": ("şekil", False, "her kesitte çevrenin iki eş merkezli daire arasında kalması", "rulman muylusu, piston"),
    "silindiriklik": ("şekil", False, "yüzeyin iki eş eksenli silindir arasında kalması, yuvarlaklık, doğrusallık ve koniklik birlikte sınırlanır", "hidrolik silindir, hassas miller"),
    "profil çizgi": ("şekil", None, "bir kesit profilinin teorik profil çevresindeki tolerans bandında kalması; referanslı ya da referanssız olabilir", "eğrisel kesitler, kam"),
    "profil yüzey": ("şekil", None, "bir yüzeyin teorik yüzey çevresindeki tolerans bandında kalması; referanslı ya da referanssız olabilir", "serbest formlu yüzeyler"),
    "paralellik": ("yön", True, "yüzey ya da ekseni referansa paralel iki düzlem ya da silindir içinde kalması", "paralel yüzeyler, delik eksenleri"),
    "diklik": ("yön", True, "yüzey ya da ekseni referansa dik iki düzlem ya da silindir içinde kalması", "montaj yüzeyleri, delik ekseni ile yüzey"),
    "eğimlilik": ("yön", True, "yüzey ya da ekseni referansa belirtilen açıda iki düzlem içinde kalması", "eğik yüzeyler"),
    "konum": ("konum", True, "bir elemanın teorik doğru konumunu merkez alan tolerans bölgesi içinde kalması", "delik grubu, montaj delikleri"),
    "eş eksenlilik": ("konum", True, "bir eksenin referans eksenle aynı doğrultuda, belirtilen çaplı silindir içinde kalması", "kademeli miller, rulman yatakları"),
    "simetri": ("konum", True, "bir elemanın orta düzleminin referans orta düzleme göre simetrik iki düzlem içinde kalması", "kama yuvaları"),
    "dairesel salgı": ("salgı", True, "referans eksen etrafında bir tam dönüşte her kesitte gösterge okumasının farkı", "dönen miller, kasnaklar"),
    "toplam salgı": ("salgı", True, "referans eksen etrafında dönerken tüm yüzey boyunca gösterge okumasının farkı", "uzun miller, flanş yüzeyleri"),
}
_GDT_TAKMA = {"duzlemlik": "düzlemlik", "dogrusallik": "doğrusallık", "yuvarlaklik": "yuvarlaklık", "silindiriklik": "silindiriklik",
              "paralellik": "paralellik", "diklik": "diklik", "egimlilik": "eğimlilik", "konum": "konum", "es eksenlilik": "eş eksenlilik",
              "eş eksenlilik": "eş eksenlilik", "eksenlilik": "eş eksenlilik", "simetri": "simetri", "salgi": "dairesel salgı", "salgı": "dairesel salgı",
              "dairesel salgi": "dairesel salgı", "toplam salgi": "toplam salgı", "profil": "profil yüzey", "cizgi profili": "profil çizgi",
              "çizgi profili": "profil çizgi", "yüzey profili": "profil yüzey", "yuzey profili": "profil yüzey"}


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", str(t or "").lower().replace("İ", "i").replace("I", "ı").strip())


def _gdt(p: dict) -> str:
    sem = _norm(p.get("sembol"))
    if not sem:
        return "Geometrik toleranslar: " + ", ".join(_GDT) + ". Hangisini açıklamamı istersin?"
    anahtar = _GDT_TAKMA.get(sem) or (sem if sem in _GDT else None)
    if anahtar is None:
        for k in _GDT:
            if k in sem or sem in k:
                anahtar = k
                break
    if anahtar is None:
        raise _Hata("Bu sembolü tanımadım. Örnekler: " + ", ".join(list(_GDT)[:8]) + "; hesap yapılamadı.")
    grup, ref, anlam, kul = _GDT[anahtar]
    refm = {True: "referans (datum) gerekir", False: "referans gerekmez", None: "referanslı ya da referanssız kullanılabilir"}[ref]
    return (f"{anahtar} ({grup} toleransı): {anlam}. Bu sembol için {refm}. Tipik kullanım: {kul}. "
            "Çerçevede soldan sağa sembol, tolerans değeri (Ø varsa silindirik bölge) ve referans harfleri okunur. Ön bilgidir, ISO 1101 e bak.")


def _olcu_coz(p: dict) -> str:
    y = str(p.get("yazi") or "").strip()
    if not y:
        raise _Hata("Çözülecek ölçü yazısı gerekli; çözülemedi.")
    t = y.replace("ø", "Ø").replace("∅", "Ø").replace("phi", "Ø").replace("dia", "Ø")
    adet = ""
    m = re.match(r"^\s*(\d+)\s*[xX×]\s*(.+)$", t)
    if m and not re.match(r"^\s*M\d", t):
        adet = f"{m.group(1)} adet, "
        t = m.group(2)
    t = t.strip()
    # Metrik diş
    m = re.fullmatch(r"M\s*(\d+(?:[.,]\d+)?)\s*(?:[xX×]\s*(\d+(?:[.,]\d+)?))?\s*(?:[-–]?\s*(\d[HhGg]\d?[HhGg]?))?", t)
    if m:
        d = m.group(1).replace(",", ".")
        ad = f"M{d} metrik diş, nominal çap {d.replace('.', ',')} mm"
        ad += (f", hatve {m.group(2).replace('.', ',')} mm (ince diş)" if m.group(2) else ", hatve belirtilmemiş: standart kaba diş")
        if m.group(3):
            ad += f", tolerans sınıfı {m.group(3)}"
        return f"{adet}{ad}. Ön bilgidir."
    # Açı
    m = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*°\s*(?:([+-]?\d+(?:[.,]\d+)?)\s*'?)?", t)
    if m:
        return f"{adet}açı ölçüsü {m.group(1).replace('.', ',')} derece. Açı toleransı ayrıca verilmemişse genel tolerans tablosuna bakılır. Ön bilgidir."
    # Çap + sınıf
    m = re.fullmatch(r"(Ø|R)?\s*(\d+(?:[.,]\d+)?)\s*([A-Za-z]{1,2}\d{1,2})", t)
    if m:
        d = float(m.group(2).replace(",", "."))
        pre = {"Ø": "çap ", "R": "yarıçap ", None: "ölçü "}[m.group(1)]
        try:
            alt, ust, delik, ad = _sapmalar(d, m.group(3))
            return (f"{adet}{pre}{_f(d, 2)} mm, tolerans sınıfı {ad} ({'delik' if delik else 'mil'}): sapmalar {_su(alt)} / {_su(ust)} µm; "
                    f"{_alan_metni(d, alt, ust)}. Ön bilgidir.")
        except _Hata:
            return f"{adet}{pre}{_f(d, 2)} mm, tolerans sınıfı {m.group(3)}; bu sınıf için sapma hesabı desteklenmiyor, ISO 286 tablosuna bak."
    # Simetrik ±
    m = re.fullmatch(r"(Ø|R)?\s*(\d+(?:[.,]\d+)?)\s*(?:±|\+/-|\+-)\s*(\d+(?:[.,]\d+)?)", t)
    if m:
        d = float(m.group(2).replace(",", "."))
        tl = float(m.group(3).replace(",", "."))
        pre = {"Ø": "çap ", "R": "yarıçap ", None: "ölçü "}[m.group(1)]
        return f"{adet}{pre}{_f(d, 3)} mm, simetrik tolerans ±{_f(tl, 3)} mm: {_f(d - tl, 3)} ile {_f(d + tl, 3)} mm arası, toplam tolerans {_f(2 * tl, 3)} mm. Ön bilgidir."
    # Sapmalı +a/-b
    m = re.fullmatch(r"(Ø|R)?\s*(\d+(?:[.,]\d+)?)\s*([+-]\s*\d+(?:[.,]\d+)?)\s*/\s*([+-]?\s*\d+(?:[.,]\d+)?)", t)
    if m:
        d = float(m.group(2).replace(",", "."))
        u = float(m.group(3).replace(" ", "").replace(",", "."))
        a = float(m.group(4).replace(" ", "").replace(",", "."))
        if a > u:
            u, a = a, u
        pre = {"Ø": "çap ", "R": "yarıçap ", None: "ölçü "}[m.group(1)]
        return (f"{adet}{pre}{_f(d, 3)} mm, üst sapma {_s(u)} mm, alt sapma {_s(a)} mm: {_f(d + a, 3)} ile {_f(d + u, 3)} mm arası, "
                f"toplam tolerans {_f(u - a, 3)} mm. Ön bilgidir.")
    # Yalnız sayı
    m = re.fullmatch(r"(Ø|R)?\s*(\d+(?:[.,]\d+)?)", t)
    if m:
        pre = {"Ø": "çap ", "R": "yarıçap ", None: "ölçü "}[m.group(1)]
        return f"{adet}{pre}{m.group(2).replace('.', ',')} mm, tolerans belirtilmemiş: resmin genel tolerans notu (ör. ISO 2768) geçerlidir. Ön bilgidir."
    raise _Hata("Ölçü yazısı anlaşılamadı. Örnekler: Ø25 H7, 25 ±0,05, 40 +0,1/-0,05, M8x1,25, 4xØ6, 45°.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"tolerans": _tolerans, "gecme": _gecme, "yuzey": _yuzey, "gdt": _gdt, "olcu_coz": _olcu_coz}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: tolerans, gecme, yuzey, gdt, olcu_coz."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
