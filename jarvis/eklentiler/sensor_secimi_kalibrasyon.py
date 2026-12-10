"""Sensör seçimi ve kalibrasyon: aday uygunluğu, doğrusal kalibrasyon, çıkış ölçekleme, ölçüm belirsizliği (S047)."""

from __future__ import annotations

import json
import math

PLUGIN = {
    "name": "sensor_secimi_kalibrasyon",
    "description": (
        "Sensör seçimi ve kalibrasyon yardımcısı. islem=secim: istenen ölçüm aralığı ve doğrulukla aday sensörleri (aralik_min, aralik_max, dogruluk_fs_yuzde ya da dogruluk_mutlak) karşılaştırır; aralık kapsama, çalışma noktası (yüzde 20 ile 80 arası önerilir) ve doğruluk uygunluğunu söyler. "
        "islem=kalibrasyon: referans ve okunan değer noktalarından en küçük kareler doğrusu (kazanç, ofset), düzeltme formülü, düzeltme öncesi ve sonrası en büyük hata (tam skala yüzdesi) ve R kare. "
        "islem=olcekleme: 4-20 mA, 0-10 V gibi çıkış sinyalinden mühendislik birimine çevirme (arıza eşiği kontrolüyle) ya da ADC sayımından değere çevirme. "
        "islem=belirsizlik: bileşenlerden (doğruluk, çözünürlük, tekrarlanabilirlik, sıcaklık) birleşik standart ve genişletilmiş ölçüm belirsizliği. "
        "Örnekler: '0-8 bar ölçüm, 0,1 bar doğruluk, aday basınç sensörleri', 'referans 0,10,20,30,40 okunan 0,10,5,20,30,5,40 kalibrasyon', '4-20 mA 12 mA ölçek 0-10 bar', 'doğruluk 0,5 çözünürlük 0,1 tekrar 0,1 belirsizlik'. "
        "Sensör özellikleri, kalibratör doğruluğu ve izin verilen hata sendendir, katalogdan ve kalibrasyon sertifikasından alınmalıdır; uydurmam. "
        "Sonuç ön değerlendirmedir; izlenebilir kalibrasyon ve ölçüm belirsizliği için akredite laboratuvar prosedürü esastır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["secim", "kalibrasyon", "olcekleme", "belirsizlik"], "description": "Yapılacak hesap."},
            "olcum_min": {"type": "number", "description": "Ölçülecek en küçük değer."},
            "olcum_max": {"type": "number", "description": "Ölçülecek en büyük değer."},
            "istenen_dogruluk": {"type": "number", "description": "İzin verilen en büyük ölçüm hatası (mutlak, ölçüm biriminde)."},
            "adaylar": {"type": "array", "description": "Aday sensörler: [{ad, aralik_min, aralik_max, dogruluk_fs_yuzde veya dogruluk_mutlak}].", "items": {"type": "object"}},
            "noktalar": {"type": "array", "description": "Kalibrasyon noktaları: [{referans, okunan}].", "items": {"type": "object"}},
            "tam_skala": {"type": "number", "description": "Hata yüzdesi için tam skala (span). Verilmezse referans aralığı kullanılır."},
            "sinyal_tipi": {"type": "string", "enum": ["4-20mA", "0-20mA", "0-10V", "1-5V", "0-5V"], "description": "Çıkış sinyali tipi (olcekleme için)."},
            "sinyal": {"type": "number", "description": "Okunan sinyal değeri (mA ya da V)."},
            "alt_deger": {"type": "number", "description": "Sinyalin alt ucuna karşılık gelen değer (örn. 0 bar)."},
            "ust_deger": {"type": "number", "description": "Sinyalin üst ucuna karşılık gelen değer (örn. 10 bar)."},
            "adc_sayim": {"type": "number", "description": "ADC sayımı (sinyal yerine)."},
            "adc_bit": {"type": "number", "description": "ADC çözünürlüğü, bit. Varsayılan 12."},
            "adc_vref": {"type": "number", "description": "ADC referans gerilimi, V. Varsayılan 3,3."},
            "bilesenler": {"type": "array", "description": "Belirsizlik bileşenleri: [{ad, deger, dagilim, k}]. dagilim: dikdortgen (deger yarı genişlik), normal (deger genişletilmiş, k kapsama çarpanı, varsayılan 2) ya da standart.", "items": {"type": "object"}},
            "kapsama_k": {"type": "number", "description": "Genişletilmiş belirsizlik kapsama çarpanı k. Varsayılan 2."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


def _s(v, etiket: str, *, zorunlu: bool = True, varsayilan=None):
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
    return x


def _f(x: float, nd: int = 3) -> str:
    if abs(x) < 0.5 * 10 ** (-nd):
        x = 0.0
    return f"{x:.{nd}f}".replace(".", ",")


def _liste(p: dict, ad: str, en_az: int, etiket: str) -> list:
    v = p.get(ad)
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata(f"{etiket} geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(v, list) or len(v) < en_az or any(not isinstance(i, dict) for i in v):
        raise _Hata(f"{etiket} için en az {en_az} kayıt gerekli; hesap yapılamadı.")
    return v


def _secim(p: dict) -> str:
    lo = _s(p.get("olcum_min"), "Ölçüm alt sınırı")
    hi = _s(p.get("olcum_max"), "Ölçüm üst sınırı")
    ist = _s(p.get("istenen_dogruluk"), "İstenen doğruluk")
    if hi <= lo:
        raise _Hata("Ölçüm üst sınırı alt sınırdan büyük olmalı; hesap yapılamadı.")
    if ist <= 0:
        raise _Hata("İstenen doğruluk sıfırdan büyük olmalı; hesap yapılamadı.")
    ad = _liste(p, "adaylar", 1, "Adaylar")
    uygun, degil = [], []
    for i, a in enumerate(ad, 1):
        n = str(a.get("ad") or f"{i}. aday")
        amin = _s(a.get("aralik_min"), f"{n} aralık alt sınırı")
        amax = _s(a.get("aralik_max"), f"{n} aralık üst sınırı")
        if amax <= amin:
            raise _Hata(f"{n}: aralık üst sınırı alt sınırdan büyük olmalı; hesap yapılamadı.")
        span = amax - amin
        mut = _s(a.get("dogruluk_mutlak"), f"{n} mutlak doğruluk", zorunlu=False)
        fs = _s(a.get("dogruluk_fs_yuzde"), f"{n} tam skala doğruluğu", zorunlu=False)
        if mut is None and fs is None:
            raise _Hata(f"{n}: dogruluk_fs_yuzde ya da dogruluk_mutlak gerekli; hesap yapılamadı.")
        dg = mut if mut is not None else fs / 100.0 * span
        if dg < 0:
            raise _Hata(f"{n}: doğruluk negatif olamaz; hesap yapılamadı.")
        nedenler = []
        if amin > lo or amax < hi:
            nedenler.append(f"aralık {_f(amin, 2)} ile {_f(amax, 2)}, ölçüm {_f(lo, 2)} ile {_f(hi, 2)} aralığını kapsamıyor")
        if dg > ist:
            nedenler.append(f"doğruluk ±{_f(dg, 3)} istenen ±{_f(ist, 3)} değerinden kötü")
        kul = (hi - amin) / span * 100.0
        notlar = []
        if not nedenler:
            if kul > 80.0:
                notlar.append("üst ölçüm aralığın yüzde 80'inin üstünde, aşırı yükleme payı az")
            if kul < 20.0:
                notlar.append("ölçüm aralığın yüzde 20'sinin altında kullanılıyor, doğruluk kötüleşir")
            uygun.append((dg, n, amin, amax, kul, notlar))
        else:
            degil.append(f"{n}: " + "; ".join(nedenler))
    s = f"Ölçüm {_f(lo, 2)} ile {_f(hi, 2)}, istenen doğruluk ±{_f(ist, 3)}. "
    if uygun:
        uygun.sort(key=lambda x: (x[0], x[2] - x[3]))
        s += f"{len(uygun)} uygun aday: " + "; ".join(
            f"{n} (aralık {_f(a, 2)} ile {_f(b, 2)}, doğruluk ±{_f(dg, 3)}, ölçüm üst ucu aralığın yüzde {_f(k, 0)}'i, istenenin {_f(ist / dg if dg else float('inf'), 1)} katı marj)" + (" Not: " + ", ".join(nt) if nt else "")
            for dg, n, a, b, k, nt in uygun) + ". "
    else:
        s += "Uygun aday yok. "
    if degil:
        s += "Uygun olmayanlar: " + "; ".join(degil) + ". "
    return s + "Doğruluk yalnızca sensör katalog değeridir; kalibratör, sıcaklık etkisi, sürüklenme ve montaj etkileri belirsizliğe ayrıca eklenir. Ön değerlendirmedir."


def _kalibrasyon(p: dict) -> str:
    nk = _liste(p, "noktalar", 3, "Kalibrasyon noktaları")
    x, y = [], []
    for i, d in enumerate(nk, 1):
        x.append(_s(d.get("referans"), f"{i}. referans"))
        y.append(_s(d.get("okunan"), f"{i}. okunan"))
    n = len(x)
    sx, sy = sum(x), sum(y)
    sxx = sum(v * v for v in x)
    sxy = sum(a * b for a, b in zip(x, y))
    den = n * sxx - sx * sx
    if abs(den) < 1e-12:
        raise _Hata("Referans değerleri farklı olmalı; hesap yapılamadı.")
    a = (n * sxy - sx * sy) / den
    b = (sy - a * sx) / n
    if abs(a) < 1e-12:
        raise _Hata("Kazanç sıfır çıktı (sensör referansı izlemiyor); hesap yapılamadı.")
    span = _s(p.get("tam_skala"), "Tam skala", zorunlu=False)
    if span is None:
        span = max(x) - min(x)
    if span <= 0:
        raise _Hata("Tam skala pozitif olmalı; hesap yapılamadı.")
    ham = [yy - xx for xx, yy in zip(x, y)]
    kal = [(yy - b) / a - xx for xx, yy in zip(x, y)]
    ort = sy / n
    sst = sum((v - ort) ** 2 for v in y)
    ssr = sum((yy - (a * xx + b)) ** 2 for xx, yy in zip(x, y))
    r2 = 1.0 - ssr / sst if sst > 0 else 1.0
    mh, mk = max(abs(v) for v in ham), max(abs(v) for v in kal)
    return (f"{n} nokta, okunan = {_f(a, 5)} x referans + {_f(b, 5)} (en küçük kareler), R kare {_f(r2, 6)}. "
            f"Düzeltme formülü: gerçek değer = (okunan - {_f(b, 5)}) / {_f(a, 5)}. "
            f"Düzeltmeden önce en büyük hata {_f(mh, 4)} (tam skalanın yüzde {_f(mh / span * 100.0, 3)}'ü), düzeltmeden sonra kalan en büyük hata {_f(mk, 4)} (yüzde {_f(mk / span * 100.0, 3)}), "
            f"tam skala {_f(span, 3)}. Kalan hata doğrusal olmama ve tekrarlanabilirliği gösterir; artış ve azalış yönünde ayrı ölçüm (histerezis) bu hesaba dahil değildir. Ön değerlendirmedir.")


_SINYAL = {"4-20ma": (4.0, 20.0, "mA"), "0-20ma": (0.0, 20.0, "mA"), "0-10v": (0.0, 10.0, "V"), "1-5v": (1.0, 5.0, "V"), "0-5v": (0.0, 5.0, "V")}


def _olcekleme(p: dict) -> str:
    alt = _s(p.get("alt_deger"), "Alt değer")
    ust = _s(p.get("ust_deger"), "Üst değer")
    if ust == alt:
        raise _Hata("Alt ve üst değer farklı olmalı; hesap yapılamadı.")
    if p.get("adc_sayim") not in (None, ""):
        c = _s(p.get("adc_sayim"), "ADC sayımı")
        bit = int(_s(p.get("adc_bit"), "ADC bit", zorunlu=False, varsayilan=12))
        vref = _s(p.get("adc_vref"), "ADC referansı", zorunlu=False, varsayilan=3.3)
        if bit < 1 or bit > 32 or vref <= 0:
            raise _Hata("ADC bit 1 ile 32 arasında, referans pozitif olmalı; hesap yapılamadı.")
        tam = 2 ** bit - 1
        if c < 0 or c > tam:
            raise _Hata(f"ADC sayımı 0 ile {tam} arasında olmalı; hesap yapılamadı.")
        v = vref * c / tam
        deger = alt + (ust - alt) * c / tam
        return (f"{bit} bit ADC, referans {_f(vref, 2)} V, sayım {_f(c, 0)}: giriş gerilimi {_f(v, 4)} V, ölçek {_f(alt, 3)} ile {_f(ust, 3)} (sayım 0 ile {tam}): değer {_f(deger, 4)}. "
                f"Çözünürlük bir sayım başına {_f((ust - alt) / tam, 5)}. Sayım gerilim bölücü, kazanç ve ADC doğrusalsızlığını içermez, tam skala sayımı {tam} alındı. Ön değerlendirmedir.")
    tip = str(p.get("sinyal_tipi") or "").strip().lower().replace(" ", "")
    if tip not in _SINYAL:
        raise _Hata("Sinyal tipi 4-20mA, 0-20mA, 0-10V, 1-5V ya da 0-5V olmalı (ya da adc_sayim ver); hesap yapılamadı.")
    s0, s1, b = _SINYAL[tip]
    sg = _s(p.get("sinyal"), "Sinyal değeri")
    oran = (sg - s0) / (s1 - s0)
    deger = alt + (ust - alt) * oran
    s = f"{tip.upper().replace('MA', 'mA')} sinyal, okunan {_f(sg, 3)} {b}: ölçek {_f(alt, 3)} ile {_f(ust, 3)} üzerinden değer {_f(deger, 4)} (aralığın yüzde {_f(oran * 100.0, 2)}'i). "
    if tip == "4-20ma":
        if sg < 3.6:
            s += "Sinyal 3,6 mA altında: yaygın NAMUR NE43 eşiğine göre kopuk tel ya da sensör arızası olabilir, değer güvenilir değil. "
        elif sg > 21.0:
            s += "Sinyal 21 mA üstünde: yaygın NAMUR NE43 eşiğine göre arıza ya da kısa devre olabilir, değer güvenilir değil. "
        elif sg < 4.0 or sg > 20.0:
            s += "Sinyal normal aralığın dışında (aşım). "
    else:
        if sg < s0 or sg > s1:
            s += "Sinyal nominal aralığın dışında. "
    return s + "Doğrusal çıkış varsayıldı. Ön değerlendirmedir."


def _belirsizlik(p: dict) -> str:
    bl = _liste(p, "bilesenler", 1, "Bileşenler")
    k = _s(p.get("kapsama_k"), "Kapsama çarpanı", zorunlu=False, varsayilan=2.0)
    if k <= 0:
        raise _Hata("Kapsama çarpanı pozitif olmalı; hesap yapılamadı.")
    toplam = 0.0
    parca = []
    for i, d in enumerate(bl, 1):
        ad = str(d.get("ad") or f"{i}. bileşen")
        v = _s(d.get("deger"), f"{ad} değeri")
        if v < 0:
            raise _Hata(f"{ad} değeri negatif olamaz; hesap yapılamadı.")
        dag = str(d.get("dagilim") or "dikdortgen").strip().lower()
        if dag == "dikdortgen":
            u = v / math.sqrt(3.0)
        elif dag == "normal":
            kk = _s(d.get("k"), f"{ad} k", zorunlu=False, varsayilan=2.0)
            if kk <= 0:
                raise _Hata(f"{ad} için k pozitif olmalı; hesap yapılamadı.")
            u = v / kk
        elif dag == "standart":
            u = v
        else:
            raise _Hata(f"{ad} için dağılım dikdortgen, normal ya da standart olmalı; hesap yapılamadı.")
        toplam += u * u
        parca.append(f"{ad} {_f(u, 4)}")
    uc = math.sqrt(toplam)
    return (f"Standart belirsizlik bileşenleri: " + "; ".join(parca) + f". Birleşik standart belirsizlik (karelerin toplamının karekökü) {_f(uc, 4)}, k {_f(k, 2)} ile genişletilmiş belirsizlik ±{_f(uc * k, 4)} (yaklaşık yüzde 95 güvenle, normal dağılım varsayımıyla k=2). "
            "Bileşenlerin bağımsız olduğu varsayıldı; ilişkili bileşenler ve duyarlılık katsayıları (birim dönüşümü) hesaba katılmadı. Ön değerlendirmedir.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"secim": _secim, "kalibrasyon": _kalibrasyon, "olcekleme": _olcekleme, "belirsizlik": _belirsizlik}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: secim, kalibrasyon, olcekleme, belirsizlik."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
