"""Uçuş arama: Google Flights arama adresini kurar ve varsayılan tarayıcıda açar.

Uyarlama: FatihMakes/Mark-LVIII actions/flight_finder.py (CC BY-NC 4.0); değişiklikler: tarayıcı otomasyonu, sayfa metni okuma ve Gemini ile fiyat ayrıştırma kaldırıldı; yalnız doğal dilli Google Flights adresi kurulur, tarih doğrulaması ve havalimanı ayrıştırması saf fonksiyondur.
"""

from __future__ import annotations

import re
import webbrowser
from datetime import date, datetime, timedelta
from urllib.parse import quote

PLUGIN = {
    "name": "ucus_arama",
    "description": (
        "Uçuş aramak için Google Flights sayfasını hazırlayıp varsayılan tarayıcıda açar. "
        "Kalkış ve varış havalimanı kodu (IST, SAW, ESB, LHR) ya da şehir adı, tarih, yolcu sayısı ve gidiş-dönüş bilgisi alır. "
        "Örnekler: 'yarın İstanbul'dan Ankara'ya uçuş bak', '20 aralıkta İzmir Londra gidiş dönüş 27 aralık', '2 kişi Antalya'dan Berlin'e'. "
        "Fiyatlar tarayıcıda görünür; sayfadan okuyamam, bu yüzden fiyat söyleyemem. Geçmiş tarihler reddedilir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "kalkis": {"type": "string", "description": "Kalkış havalimanı kodu ya da şehir adı."},
            "varis": {"type": "string", "description": "Varış havalimanı kodu ya da şehir adı."},
            "tarih": {"type": "string", "description": "Gidiş tarihi: 2026-12-20, 20.12.2026, 20 aralık, yarın, bugün."},
            "donus_tarihi": {"type": "string", "description": "Dönüş tarihi; verilirse gidiş-dönüş aranır, boşsa tek yön."},
            "yolcu": {"type": "integer", "description": "Yolcu sayısı, 1 ile 9 arası. Varsayılan 1."},
            "kabin": {"type": "string", "enum": ["ekonomi", "premium", "business", "birinci"], "description": "Kabin sınıfı. Varsayılan ekonomi."},
        },
        "required": [],
    },
}

_SEHIRLER = {
    "istanbul": "IST", "ankara": "ESB", "izmir": "ADB", "antalya": "AYT", "bodrum": "BJV", "dalaman": "DLM",
    "trabzon": "TZX", "adana": "ADA", "gaziantep": "GZT", "kayseri": "ASR", "samsun": "SZF", "diyarbakir": "DIY",
    "erzurum": "ERZ", "van": "VAN", "konya": "KYA", "mugla": "DLM", "sabiha gokcen": "SAW", "sabiha": "SAW",
    "londra": "LHR", "london": "LHR", "paris": "CDG", "berlin": "BER", "frankfurt": "FRA", "munih": "MUC",
    "amsterdam": "AMS", "roma": "FCO", "madrid": "MAD", "barselona": "BCN", "viyana": "VIE", "zurih": "ZRH",
    "dubai": "DXB", "doha": "DOH", "kahire": "CAI", "atina": "ATH", "moskova": "SVO", "new york": "JFK",
    "nyc": "JFK", "los angeles": "LAX", "tokyo": "HND", "pekin": "PEK", "singapur": "SIN", "bakü": "GYD", "baku": "GYD",
}
_AYLAR = {
    "ocak": 1, "subat": 2, "mart": 3, "nisan": 4, "mayis": 5, "haziran": 6, "temmuz": 7, "agustos": 8,
    "eylul": 9, "ekim": 10, "kasim": 11, "aralik": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}
_KABIN = {"ekonomi": "", "premium": "premium economy", "business": "business class", "birinci": "first class"}


class _Hata(Exception):
    pass


def _sadelestir(metin: str) -> str:
    tablo = str.maketrans("çğıöşüâîûÇĞİÖŞÜ", "cgiosuaiucgiosu")
    return (metin or "").translate(tablo).lower().strip()


def _havalimani(metin: str, etiket: str) -> str:
    """Havalimanı kodu (3 harf) ya da bilinen şehir adı; aksi halde şehir adı olduğu gibi döner."""
    ham = (metin or "").strip()
    if not ham:
        raise _Hata(f"{etiket} belirtilmedi.")
    ham = re.sub(r"['’](?:dan|den|tan|ten|a|e|ya|ye|na|ne)$", "", ham, flags=re.IGNORECASE).strip()
    if re.fullmatch(r"[A-Za-z]{3}", ham):
        return ham.upper()
    anahtar = _sadelestir(ham)
    if anahtar in _SEHIRLER:
        return _SEHIRLER[anahtar]
    if not re.fullmatch(r"[A-Za-zÇĞİÖŞÜçğıöşüÂâ .\-]{2,40}", ham):
        raise _Hata(f"{etiket} anlaşılamadı.")
    return ham


def _tarih(metin: str, bugun: date, etiket: str) -> date:
    ham = (metin or "").strip()
    if not ham:
        raise _Hata(f"{etiket} belirtilmedi.")
    s = _sadelestir(ham)
    if s in ("bugun", "today"):
        return bugun
    if s in ("yarin", "tomorrow"):
        return bugun + timedelta(days=1)
    if s in ("obur gun", "ertesi gun"):
        return bugun + timedelta(days=2)
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        y, a, g = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = re.fullmatch(r"(\d{1,2})[./\-](\d{1,2})[./\-](\d{4})", s)
        if m:
            g, a, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        else:
            m = re.fullmatch(r"(\d{1,2})\s+([a-z]+)(?:\s+(\d{4}))?", s)
            if not m or m.group(2) not in _AYLAR:
                raise _Hata(f"{etiket} anlaşılamadı.")
            g, a = int(m.group(1)), _AYLAR[m.group(2)]
            y = int(m.group(3)) if m.group(3) else bugun.year
            if not m.group(3):
                try:
                    if date(y, a, g) < bugun:
                        y += 1
                except ValueError:
                    pass
    try:
        d = date(y, a, g)
    except ValueError:
        raise _Hata(f"{etiket} geçerli bir tarih değil.")
    if d < bugun:
        raise _Hata(f"{etiket} geçmişte kalıyor, uçuş aranamaz.")
    if d > bugun + timedelta(days=365):
        raise _Hata(f"{etiket} bir yıldan uzak; havayolları bu kadar ileri tarih açmaz.")
    return d


def _adres_kur(kalkis: str, varis: str, gidis: date, donus: date | None, yolcu: int, kabin: str) -> str:
    cumle = f"Flights from {kalkis} to {varis} on {gidis.isoformat()}"
    if donus:
        cumle += f" returning {donus.isoformat()}"
    else:
        cumle += " one way"
    if yolcu > 1:
        cumle += f" for {yolcu} passengers"
    ek = _KABIN.get(kabin, "")
    if ek:
        cumle += f" {ek}"
    return "https://www.google.com/travel/flights?hl=tr&q=" + quote(cumle)


def _bugun() -> date:
    return datetime.now().date()


def _tarayicida_ac(adres: str) -> bool:
    return bool(webbrowser.open(adres))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else None
        if p is None:
            return "Parametreler anlaşılamadı."
        if not any(str(p.get(k) or "").strip() for k in ("kalkis", "varis", "tarih")):
            return "Uçuş için kalkış, varış ve tarih gerekli. Nereden nereye ve hangi gün uçmak istiyorsunuz?"
        try:
            bugun = _bugun()
            kalkis = _havalimani(str(p.get("kalkis") or ""), "Kalkış yeri")
            varis = _havalimani(str(p.get("varis") or ""), "Varış yeri")
            if _sadelestir(kalkis) == _sadelestir(varis):
                raise _Hata("Kalkış ve varış aynı olamaz.")
            gidis = _tarih(str(p.get("tarih") or ""), bugun, "Gidiş tarihi")
            donus = None
            if str(p.get("donus_tarihi") or "").strip():
                donus = _tarih(str(p.get("donus_tarihi")), bugun, "Dönüş tarihi")
                if donus < gidis:
                    raise _Hata("Dönüş tarihi gidiş tarihinden önce olamaz.")
            try:
                yolcu = int(p.get("yolcu") or 1)
            except (TypeError, ValueError):
                raise _Hata("Yolcu sayısı geçerli bir sayı olmalı.")
            if not 1 <= yolcu <= 9:
                raise _Hata("Yolcu sayısı 1 ile 9 arasında olmalı.")
            kabin = _sadelestir(str(p.get("kabin") or "ekonomi"))
            if kabin not in _KABIN:
                kabin = "ekonomi"
        except _Hata as h:
            return f"Yapılamadı: {h}"
        adres = _adres_kur(kalkis, varis, gidis, donus, yolcu, kabin)
        if not _tarayicida_ac(adres):
            return "Yapılamadı: Varsayılan tarayıcı açılamadı."
        tur = f"gidiş-dönüş, dönüş {donus.isoformat()}" if donus else "tek yön"
        return (f"Doğrulanamadı: {kalkis} ile {varis} arası {gidis.isoformat()} için {tur}, {yolcu} yolcu Google Flights araması tarayıcıya gönderildi. "
                "Fiyatlar tarayıcıda görünür, sayfadan okuyamıyorum; arama sonucunun doğru geldiğini ekrandan kontrol edin.")
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
