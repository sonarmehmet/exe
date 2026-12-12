"""Regex üretme, test etme ve toplu metin dönüştürme (S083)."""

from __future__ import annotations

import json
import re

PLUGIN = {
    "name": "regex_metin_isleme",
    "description": (
        "Düzenli ifade (regex) ve metin dönüştürme. islem=test: desen ile metni dener, eşleşmeleri, konumları ve grupları gösterir (bayrak: i çok satır m nokta-satır s; örn 'im'). "
        "islem=degistir: desene uyanları yerine ile değiştirir (geri başvuru \\1 ya da \\g<ad>), önce kaç yer değişeceğini söyler; adet ile sınırlanır. "
        "islem=uret: ihtiyaca göre hazır desen verir; tur: eposta, telefon_tr, tarih_gg_aa_yyyy, saat, url, ip4, sayi, tam_sayi, iban_tr, plaka_tr, hex_renk, kelime, bosluk_fazla (hangisinin seçileceğini bilmiyorsan ornek metin ver, uygun olanı bulurum). "
        "islem=bol: metni desene göre parçalar. islem=donustur: toplu metin işlemi: kucuk, buyuk (Türkçe i/İ kurallı), baslik, bosluk_temizle, satir_sirala, tekrar_sil, satir_numarala, ters_satir, ascii (Türkçe karakterleri sadeleştir). "
        "Güvenlik: desen en çok 500, metin en çok 200000 karakter; iç içe sonsuz tekrar (ör. (a+)+) gibi takılma riski taşıyan desenler reddedilir. "
        "Örnekler: 'bu metinde e-posta adreslerini bul', 'tarihleri gg.aa.yyyy den yyyy-aa-gg ye çevir', 'satırları sırala ve tekrarları sil', 'telefon numarası için regex ver'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["test", "degistir", "uret", "bol", "donustur"], "description": "Yapılacak işlem."},
            "desen": {"type": "string", "description": "Düzenli ifade."},
            "metin": {"type": "string", "description": "İşlenecek metin."},
            "yerine": {"type": "string", "description": "degistir için yerine konacak metin."},
            "bayrak": {"type": "string", "description": "i, m, s harfleri (i: büyük/küçük harf, m: çok satır, s: nokta satır sonunu da eşler)."},
            "adet": {"type": "number", "description": "degistir için en çok değişiklik, 0 hepsi."},
            "tur": {"type": "string", "description": "uret için desen türü; donustur için işlem adı."},
            "ornek": {"type": "string", "description": "uret için örnek metin."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_HAZIR = {
    "eposta": (r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", "ad@alanadi.com"),
    "telefon_tr": (r"(?:\+90|0)?\s?\(?5\d{2}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}", "0532 123 45 67 ya da +90 532 123 4567 (cep)"),
    "tarih_gg_aa_yyyy": (r"(0[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2])\.(\d{4})", "25.12.2026 (gün ve ay aralığını denetler, ayın gün sayısını değil)"),
    "saat": (r"(?:[01]\d|2[0-3]):[0-5]\d", "14:30"),
    "url": (r"https?://[^\s<>\"']+", "http ve https adresleri"),
    "ip4": (r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b", "192.168.1.10"),
    "sayi": (r"[-+]?\d{1,3}(?:\.\d{3})*(?:,\d+)?|[-+]?\d+(?:[.,]\d+)?", "1.234,56 ya da 12.5"),
    "tam_sayi": (r"[-+]?\d+", "42 ya da -7"),
    "iban_tr": (r"TR\d{2}\s?(?:\d{4}\s?){5}\d{2}", "TR33 0006 1005 1978 6457 8413 26 (yalnız biçim, doğrulama değil)"),
    "plaka_tr": (r"\b(?:0[1-9]|[1-7]\d|8[01])\s?[A-Z]{1,3}\s?\d{2,4}\b", "34 ABC 123 (yalnız biçim)"),
    "hex_renk": (r"#(?:[0-9a-fA-F]{3}){1,2}\b", "#1a2b3c"),
    "kelime": (r"[^\W\d_]+", "harflerden oluşan sözcükler (Türkçe harfler dahil)"),
    "bosluk_fazla": (r"[ \t]{2,}", "ardışık birden çok boşluk"),
}

_TR = {"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "Ç": "C", "Ğ": "G", "İ": "I", "Ö": "O", "Ş": "S", "Ü": "U"}


def _bayrak(p: dict) -> int:
    f = 0
    for c in str(p.get("bayrak") or "").lower():
        if c == "i":
            f |= re.I
        elif c == "m":
            f |= re.M
        elif c == "s":
            f |= re.S
        elif c.strip():
            raise _Hata("Bayrak yalnız i, m, s harflerinden oluşabilir; işlem yapılmadı.")
    return f | re.U


def _metin(p: dict) -> str:
    m = p.get("metin")
    if m is None or str(m) == "":
        raise _Hata("Metin (metin) gerekli; işlem yapılmadı.")
    m = str(m)
    if len(m) > 200000:
        raise _Hata("Metin 200000 karakterden uzun; işlem yapılmadı.")
    return m


def _desen(p: dict):
    d = str(p.get("desen") or "")
    if not d:
        raise _Hata("Desen (desen) gerekli; işlem yapılmadı.")
    if len(d) > 500:
        raise _Hata("Desen 500 karakterden uzun; işlem yapılmadı.")
    if re.search(r"\((?:[^()\\]|\\.)*[+*](?:[^()\\]|\\.)*\)\s*(?:[+*]|\{\d+,\d*\})", d):
        raise _Hata("Bu desen iç içe tekrar içeriyor (ör. (a+)+) ve metin büyüdükçe takılabilir; daha basit yaz. İşlem yapılmadı.")
    try:
        return re.compile(d, _bayrak(p))
    except re.error as e:
        raise _Hata(f"Desen hatalı: {e.msg}" + (f" (konum {e.pos})" if e.pos is not None else "") + ".")


def _t(v, n=80) -> str:
    return re.sub(r"[|#*\t\r\n]+", " ", str(v))[:n]


def _test(p: dict) -> str:
    r, m = _desen(p), _metin(p)
    es = list(r.finditer(m))
    if not es:
        return "Eşleşme yok."
    sat = []
    for i, x in enumerate(es[:20], 1):
        s = f"{i}) '{_t(x.group())}' konum {x.start()}-{x.end()}"
        if r.groups:
            adli = {v: k for k, v in r.groupindex.items()}
            g = [f"{adli.get(n, n)}={_t(v) if v is not None else 'yok'}" for n, v in enumerate(x.groups(), 1)]
            s += "; gruplar: " + ", ".join(g)
        sat.append(s)
    return f"{len(es)} eşleşme" + (" (ilk 20 gösterildi)" if len(es) > 20 else "") + ":\n" + "\n".join(sat)


def _degistir(p: dict) -> str:
    r, m = _desen(p), _metin(p)
    yerine = str(p.get("yerine") if p.get("yerine") is not None else "")
    n = 0
    if p.get("adet") not in (None, ""):
        try:
            n = max(0, int(float(str(p["adet"]).replace(",", "."))))
        except ValueError:
            raise _Hata("Adet sayı olmalı; işlem yapılmadı.")
    toplam = len(r.findall(m))
    if toplam == 0:
        return "Eşleşme yok; metin değişmedi."
    try:
        sonuc, k = r.subn(yerine, m, count=n)
    except (re.error, IndexError) as e:
        raise _Hata(f"Yerine metni hatalı (geri başvuru için \\1 ya da \\g<ad>): {_t(e, 80)}. İşlem yapılmadı.")
    gos = sonuc if len(sonuc) <= 6000 else sonuc[:6000] + f"\n... ({len(sonuc) - 6000} karakter daha)"
    return f"{k} yer değiştirildi (toplam eşleşme {toplam}). Sonuç:\n{gos}"


def _bol(p: dict) -> str:
    r, m = _desen(p), _metin(p)
    parca = [x for x in r.split(m) if x is not None]
    gor = "\n".join(f"{i}) {_t(x, 120)}" for i, x in enumerate(parca[:50], 1))
    return f"{len(parca)} parça" + (" (ilk 50)" if len(parca) > 50 else "") + ":\n" + gor


def _uret(p: dict) -> str:
    tur = str(p.get("tur") or "").strip().lower()
    if not tur and p.get("ornek"):
        o = str(p["ornek"])
        for ad, (d, _a) in _HAZIR.items():
            if ad in ("kelime", "bosluk_fazla", "tam_sayi"):
                continue
            if re.fullmatch(d, o.strip()):
                tur = ad
                break
        if not tur:
            return "Örneğe uyan hazır desen bulunamadı; türler: " + ", ".join(_HAZIR) + ". Desen yazıp islem=test ile deneyebilirim."
    if tur not in _HAZIR:
        raise _Hata("tur şunlardan biri olmalı: " + ", ".join(_HAZIR) + ". İşlem yapılmadı.")
    d, a = _HAZIR[tur]
    s = f"{tur}: {d}\nÖrnek: {a}. Python re biçimindedir; sınır için başa ve sona ^ $ ya da \\b ekleyebilirsin."
    if p.get("ornek"):
        s += f"\nVerdiğin örnek {'uyuyor' if re.fullmatch(d, str(p['ornek']).strip()) else 'tam uymuyor (parçalı eşleşme olabilir)'}."
    return s


def _kucuk(s: str) -> str:
    return s.replace("I", "ı").replace("İ", "i").lower()


def _buyuk(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def _donustur(p: dict) -> str:
    m = _metin(p)
    t = str(p.get("tur") or "").strip().lower()
    sat = m.split("\n")
    if t == "kucuk":
        o = _kucuk(m)
    elif t == "buyuk":
        o = _buyuk(m)
    elif t == "baslik":
        o = re.sub(r"[^\W\d_]+", lambda x: _buyuk(x.group()[0]) + _kucuk(x.group()[1:]), m, flags=re.U)
    elif t == "bosluk_temizle":
        o = "\n".join(re.sub(r"[ \t]+", " ", s).strip() for s in sat)
    elif t == "satir_sirala":
        o = "\n".join(sorted(sat, key=lambda s: _kucuk(s).translate(str.maketrans("çğıöşü", "cgiosu"))))
    elif t == "tekrar_sil":
        gor, c = set(), []
        for s in sat:
            if s not in gor:
                gor.add(s)
                c.append(s)
        o = "\n".join(c)
    elif t == "satir_numarala":
        o = "\n".join(f"{i}. {s}" for i, s in enumerate(sat, 1))
    elif t == "ters_satir":
        o = "\n".join(reversed(sat))
    elif t == "ascii":
        o = "".join(_TR.get(c, c) for c in m)
    else:
        raise _Hata("tur: kucuk, buyuk, baslik, bosluk_temizle, satir_sirala, tekrar_sil, satir_numarala, ters_satir, ascii olmalı; işlem yapılmadı.")
    return o if len(o) <= 8000 else o[:8000] + f"\n... ({len(o) - 8000} karakter daha)"


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"test": _test, "degistir": _degistir, "uret": _uret, "bol": _bol, "donustur": _donustur}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: test, degistir, uret, bol, donustur."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
