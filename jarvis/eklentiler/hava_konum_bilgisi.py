"""Gerçek sayılı hava durumu (MET Norway), yer arama (OpenStreetMap Nominatim), kuş uçuşu mesafe, saat dilimi ve yerel saat (S109).

Uyarlama: FatihMakes/Mark-LVIII actions/weather_report.py ve core/weather_met.py (CC BY-NC 4.0); değişiklikler: yalnız standart kütüphane (urllib), Mark'ın önbellek/cloud/tzfpy bağımlılıkları çıkarıldı, durum kodları Türkçeleştirildi, mesafe ve saat dilimi işlemleri eklendi, saat dilimi yalnız kullanıcı IANA adı verirse hesaplanır.
"""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

PLUGIN = {
    "name": "hava_konum_bilgisi",
    "description": (
        "Gerçek sayı veren hava durumu ve yer bilgisi (MET Norway tahmini, OpenStreetMap yer arama). "
        "islem=simdi: şu anki sıcaklık, rüzgar, durum. islem=bugun: bugünün kalanı için en düşük/en yüksek sıcaklık, rüzgar, yağış. "
        "islem=gelecek_gunler: sonraki 2 gün için aynı özet. islem=mesafe: iki yer arası kuş uçuşu km. "
        "islem=saat_dilimi: yerin saat dilimi (yalnız IANA adı verilirse bilinir, yoksa 'bilinmiyor' denir). islem=yerel_saat: IANA adı verilen yerde saat kaç. "
        "Yerleşik get_weather (wttr.in) hızlı bir özet verir; bu eklenti ise saatlik tahmin verisinden gerçek sayılar verir. "
        "Örnekler: 'Ankara yarın kaç derece', 'Berlin'de yağmur var mı', 'İstanbul ile Ankara arası kaç km', 'Tokyo'da saat kaç (Asia/Tokyo)'. "
        "Yer adı Nominatim'in ilk sonucuna çözülür ve sonuçta o sonucun tam adı söylenir; yanlış yere çözülürse daha ayrıntılı yazın (il, ülke)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["simdi", "bugun", "gelecek_gunler", "mesafe", "saat_dilimi", "yerel_saat"], "description": "Yapılacak işlem."},
            "yer": {"type": "string", "description": "Yer adı (şehir, ilçe, adres). mesafe için birinci yer."},
            "yer2": {"type": "string", "description": "mesafe için ikinci yer."},
            "iana_adi": {"type": "string", "description": "IANA saat dilimi adı (Europe/Istanbul gibi). Yalnız kullanıcı söylerse ya da kesin biliniyorsa verilir."},
        },
        "required": ["islem"],
    },
}

_UA = "JARVIS-V4/1.0 github.com/sonarmehmet/exe"
_MET = "https://api.met.no/weatherapi/locationforecast/2.0/compact"
_NOMINATIM = "https://nominatim.openstreetmap.org/search"
_KAYNAK = "Veri: MET Norway (CC BY 4.0); yer: OpenStreetMap katkıcıları (ODbL)."
_son_arama = [0.0]
_YER_ONBELLEK: dict = {}


class _Hata(Exception):
    pass


def _http_json(url: str):
    """Tek ağ noktası: URL'den JSON okur (HTTPS, zorunlu User-Agent). Testte değiştirilir."""
    if not url.startswith("https://"):
        raise _Hata("yalnız HTTPS adresleri kullanılır")
    req = urllib.request.Request(url, headers={"User-Agent": _UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.loads(r.read(5_000_000).decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise _Hata(f"servis {e.code} kodu döndürdü")
    except (urllib.error.URLError, OSError):
        raise _Hata("servise ulaşılamadı")
    except ValueError:
        raise _Hata("servis geçersiz yanıt verdi")


# ---- saf yardımcılar ----
_DURUM = {
    "clearsky": "açık", "fair": "az bulutlu", "partlycloudy": "parçalı bulutlu", "cloudy": "bulutlu", "fog": "sisli",
    "lightrain": "hafif yağmurlu", "rain": "yağmurlu", "heavyrain": "şiddetli yağmurlu",
    "lightrainshowers": "hafif sağanaklı", "rainshowers": "sağanaklı", "heavyrainshowers": "şiddetli sağanaklı",
    "lightsleet": "hafif karla karışık yağmurlu", "sleet": "karla karışık yağmurlu", "heavysleet": "yoğun karla karışık yağmurlu",
    "lightsleetshowers": "hafif karla karışık sağanaklı", "sleetshowers": "karla karışık sağanaklı", "heavysleetshowers": "yoğun karla karışık sağanaklı",
    "lightsnow": "hafif karlı", "snow": "karlı", "heavysnow": "yoğun karlı",
    "lightsnowshowers": "hafif kar sağanaklı", "snowshowers": "kar sağanaklı", "heavysnowshowers": "yoğun kar sağanaklı",
}


def durum_turkce(kod: str) -> str:
    """MET sembol kodu ('lightrainshowers_day', 'rainandthunder') -> Türkçe."""
    k = str(kod or "")
    for ek in ("_day", "_night", "_polartwilight"):
        if k.endswith(ek):
            k = k[: -len(ek)]
    gok = ""
    if k.endswith("andthunder"):
        k, gok = k[: -len("andthunder")], " gök gürültülü"
    elif k.endswith("showersandthunder"):
        k, gok = k[: -len("andthunder")], " gök gürültülü"
    ad = _DURUM.get(k)
    if ad is None:
        return "durum bilinmiyor" if not k else f"durum kodu {k}"
    return ad + gok if gok else ad


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0088
    f1, f2 = math.radians(lat1), math.radians(lat2)
    df, dl = f2 - f1, math.radians(lon2 - lon1)
    a = math.sin(df / 2) ** 2 + math.cos(f1) * math.cos(f2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(min(1.0, math.sqrt(a)))


def _f(x, nd: int = 1) -> str:
    return f"{x:.{nd}f}".replace(".", ",")


def _zaman(s: str) -> datetime:
    return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)


def _blok(d: dict) -> tuple:
    """(sembol, yağış mm, süre saat): 1 saatlik varsa o, yoksa 6 saatlik."""
    for ad, sure in (("next_1_hours", 1), ("next_6_hours", 6)):
        b = d.get(ad)
        if b:
            return (str((b.get("summary") or {}).get("symbol_code") or ""), (b.get("details") or {}).get("precipitation_amount"), sure)
    return ("", None, 1)


def gun_ozetleri(seri: list, zone, simdi: datetime, gun_sayisi: int) -> list:
    """Zaman serisinden gün gün özet. Saf fonksiyon. Her öğe: tarih, min, max, rüzgar km/s, yağış mm, sembol."""
    gunler: dict = {}
    for r in seri:
        t = _zaman(r["time"])
        if t < simdi - timedelta(hours=1):
            continue
        yerel = t.astimezone(zone)
        d = r.get("data") or {}
        ic = (d.get("instant") or {}).get("details") or {}
        g = gunler.setdefault(yerel.date(), {"t": [], "ruzgar": [], "yagis": 0.0, "yagis_var": False, "semboller": []})
        if ic.get("air_temperature") is not None:
            g["t"].append(float(ic["air_temperature"]))
        if ic.get("wind_speed") is not None:
            g["ruzgar"].append(float(ic["wind_speed"]) * 3.6)
        sembol, mm, _ = _blok(d)
        if mm is not None:
            g["yagis"] += float(mm)
            g["yagis_var"] = True
        if sembol:
            g["semboller"].append((abs(yerel.hour - 13), sembol))
    out = []
    for tarih in sorted(gunler)[:gun_sayisi]:
        g = gunler[tarih]
        if not g["t"]:
            continue
        out.append({
            "tarih": tarih, "min": min(g["t"]), "max": max(g["t"]),
            "ruzgar": max(g["ruzgar"]) if g["ruzgar"] else None,
            "yagis": g["yagis"] if g["yagis_var"] else None,
            "sembol": min(g["semboller"])[1] if g["semboller"] else "",
        })
    return out


# ---- ağ ----
def _yer_ara(ad: str) -> dict:
    anahtar = " ".join(str(ad or "").split()).casefold()
    if not anahtar:
        raise _Hata("yer adı verilmedi")
    if anahtar in _YER_ONBELLEK:
        return _YER_ONBELLEK[anahtar]
    bekle = 1.1 - (time.monotonic() - _son_arama[0])
    if bekle > 0:
        time.sleep(bekle)
    _son_arama[0] = time.monotonic()
    q = urllib.parse.urlencode({"q": ad.strip()[:120], "format": "jsonv2", "limit": 1, "accept-language": "tr"})
    satirlar = _http_json(_NOMINATIM + "?" + q)
    if not isinstance(satirlar, list) or not satirlar:
        raise _Hata(f"'{ad}' adında bir yer bulunamadı")
    r = satirlar[0]
    try:
        yer = {"tam_ad": str(r.get("display_name") or r.get("name") or ad), "lat": round(float(r["lat"]), 4), "lon": round(float(r["lon"]), 4), "arama": ad}
    except (KeyError, TypeError, ValueError):
        raise _Hata("yer servisi geçersiz koordinat döndürdü")
    _YER_ONBELLEK[anahtar] = yer
    return yer


def _tahmin(lat: float, lon: float) -> list:
    veri = _http_json(_MET + "?" + urllib.parse.urlencode({"lat": f"{lat:.4f}", "lon": f"{lon:.4f}"}))
    seri = ((veri or {}).get("properties") or {}).get("timeseries") if isinstance(veri, dict) else None
    if not seri:
        raise _Hata("tahmin verisi boş geldi")
    return seri


def _bolge(iana: str):
    """(zoneinfo, ad) ya da (None, '') — yalnız kullanıcının verdiği IANA adı."""
    iana = str(iana or "").strip()
    if not iana:
        return (None, "")
    try:
        from zoneinfo import ZoneInfo

        return (ZoneInfo(iana), iana)
    except Exception:
        raise _Hata(f"'{iana}' geçerli bir IANA saat dilimi adı değil ya da bu bilgisayarda saat dilimi verisi yok")


def _yer_baslik(y: dict) -> str:
    return f"'{y['arama']}' için bulunan ilk sonuç: {y['tam_ad']} ({_f(y['lat'], 2)} enlem, {_f(y['lon'], 2)} boylam)"


def _hava(p: dict, islem: str) -> str:
    yer = _yer_ara(p.get("yer"))
    seri = _tahmin(yer["lat"], yer["lon"])
    zone, ad = _bolge(p.get("iana_adi"))
    not_tz = f"Gün sınırları {ad} saatine göre." if zone else "Yerin saat dilimi bilinmiyor; gün sınırları UTC'ye göre alındı."
    zone = zone or timezone.utc
    simdi = _zaman(seri[0]["time"])
    bas = _yer_baslik(yer) + ". "
    if islem == "simdi":
        d = seri[0].get("data") or {}
        ic = (d.get("instant") or {}).get("details") or {}
        if ic.get("air_temperature") is None:
            return "Doğrulanamadı: tahmin verisinde sıcaklık yok."
        sembol, mm, sure = _blok(d)
        parca = [f"Sıcaklık {_f(ic['air_temperature'])} derece"]
        if ic.get("wind_speed") is not None:
            parca.append(f"rüzgar {_f(float(ic['wind_speed']) * 3.6, 0)} kilometre/saat")
        if ic.get("relative_humidity") is not None:
            parca.append(f"nem yüzde {_f(ic['relative_humidity'], 0)}")
        if mm is not None:
            parca.append(f"önümüzdeki {sure} saatte {_f(mm)} milimetre yağış")
        return bas + f"Tahmin zamanı {simdi.astimezone(zone).strftime('%d.%m.%Y %H:%M')}. Durum {durum_turkce(sembol)}. " + ", ".join(parca) + ". " + _KAYNAK
    sayi = 1 if islem == "bugun" else 3
    gunler = gun_ozetleri(seri, zone, simdi, sayi)
    if islem == "gelecek_gunler":
        gunler = gunler[1:]
    if not gunler:
        return "Doğrulanamadı: istenen günler için tahmin verisi yok."
    satir = []
    for g in gunler:
        s = f"{g['tarih'].strftime('%d.%m.%Y')}: {durum_turkce(g['sembol'])}, en düşük {_f(g['min'])}, en yüksek {_f(g['max'])} derece"
        if g["ruzgar"] is not None:
            s += f", rüzgar en çok {_f(g['ruzgar'], 0)} kilometre/saat"
        if g["yagis"] is not None:
            s += f", yağış {_f(g['yagis'])} milimetre"
        satir.append(s)
    etiket = "Bugünün kalanı" if islem == "bugun" else "Sonraki günler"
    return bas + etiket + ". " + ". ".join(satir) + ". " + not_tz + " " + _KAYNAK


def _mesafe(p: dict) -> str:
    a, b = _yer_ara(p.get("yer")), _yer_ara(p.get("yer2"))
    km = haversine_km(a["lat"], a["lon"], b["lat"], b["lon"])
    return (f"Kuş uçuşu mesafe yaklaşık {_f(km, 0)} kilometre (karayolu daha uzundur). Birinci yer: {a['tam_ad']}. İkinci yer: {b['tam_ad']}. "
            "Yer: OpenStreetMap katkıcıları (ODbL).")


def _saat_dilimi(p: dict) -> str:
    zone, ad = _bolge(p.get("iana_adi"))
    if zone is None:
        yer = str(p.get("yer") or "").strip()
        ek = ""
        if yer:
            y = _yer_ara(yer)
            ek = f" Aranan yer {y['tam_ad']} olarak bulundu, ama yer servisi de tahmin servisi de saat dilimi vermiyor."
        return "Saat dilimi bilinmiyor: IANA adı (örneğin Europe/Istanbul) verilmedi." + ek
    simdi = datetime.now(zone)
    fark = simdi.utcoffset() or timedelta(0)
    dk = int(fark.total_seconds() // 60)
    isaret = "+" if dk >= 0 else "-"
    return f"Saat dilimi {ad}, UTC{isaret}{abs(dk) // 60:02d}:{abs(dk) % 60:02d} ({simdi.tzname()})."


def _yerel_saat(p: dict) -> str:
    zone, ad = _bolge(p.get("iana_adi"))
    utc = datetime.now(timezone.utc)
    if zone is None:
        return f"Yerel saat bilinmiyor: saat dilimi (IANA adı) verilmedi. Bilinen tek şey UTC saati: {utc.strftime('%H:%M')}."
    yerel = utc.astimezone(zone)
    return f"{ad} saati {yerel.strftime('%d.%m.%Y %H:%M')}."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "").strip().lower()
        if islem in ("simdi", "bugun", "gelecek_gunler"):
            if not str(p.get("yer") or "").strip():
                return "Yapılamadı: yer adı (yer) verilmedi."
            return _hava(p, islem)
        if islem == "mesafe":
            if not str(p.get("yer") or "").strip() or not str(p.get("yer2") or "").strip():
                return "Yapılamadı: mesafe için iki yer (yer ve yer2) gerekli."
            return _mesafe(p)
        if islem == "saat_dilimi":
            return _saat_dilimi(p)
        if islem == "yerel_saat":
            return _yerel_saat(p)
        return "Geçerli bir işlem belirlenemedi: simdi, bugun, gelecek_gunler, mesafe, saat_dilimi ya da yerel_saat."
    except _Hata as exc:
        return f"Yapılamadı: {exc}."
    except Exception as exc:
        return f"Yapılamadı: işlem tamamlanamadı ({type(exc).__name__})."
