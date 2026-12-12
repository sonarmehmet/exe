"""REST API istemcisi: istek gönderme, JSON biçimlendirme ve alan çıkarma, başlık ve yetki yönetimi (S082)."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

PLUGIN = {
    "name": "api_istemcisi",
    "description": (
        "REST API'lerine HTTP isteği gönderir ve yanıtı okunur hale getirir. islem=istek: url ve yontem (GET, HEAD, POST, PUT, PATCH, DELETE; varsayılan GET) ile istek atar. "
        "GET ve HEAD hemen çalışır; POST, PUT, PATCH, DELETE sunucuda veri değiştirebileceği için onay true verilmedikçe yalnız isteğin özetini gösterir. "
        "govde: JSON nesnesi/listesi ya da metin; başlıklar: {ad: değer}; sorgu: {ad: değer} adres parametreleri; yetki: Bearer belirteci (yetki_turu bearer, basic için 'kullanici:parola', anahtar için başlık adı yetki_basligi). "
        "Yetki bilgisi çıktıda ve adreste görünmez, kaydedilmez. alan: yanıt JSON'unda nokta yoluyla alan seç (ör. veri.0.ad). "
        "islem=bicimlendir: verilen JSON metnini düzgün girintili yazar, geçersizse hatanın yerini söyler; alan ile bir kısmı seçilir. "
        "Yalnız http ve https adresleri; yanıt en çok 1 MB okunur, zaman aşımı 20 sn. Örnekler: 'şu adrese GET at', 'bu JSON u düzenle', 'POST ile bu gövdeyi gönder onaylıyorum'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["istek", "bicimlendir"], "description": "Yapılacak işlem."},
            "url": {"type": "string", "description": "http veya https adresi."},
            "yontem": {"type": "string", "description": "GET, HEAD, POST, PUT, PATCH, DELETE."},
            "govde": {"type": ["object", "array", "string", "number", "boolean", "null"], "description": "İstek gövdesi (JSON ya da metin)."},
            "basliklar": {"type": "object", "description": "Ek HTTP başlıkları."},
            "sorgu": {"type": "object", "description": "Adrese eklenecek sorgu parametreleri."},
            "yetki": {"type": "string", "description": "Belirteç, 'kullanici:parola' ya da anahtar değeri."},
            "yetki_turu": {"type": "string", "description": "bearer (varsayılan), basic ya da anahtar."},
            "yetki_basligi": {"type": "string", "description": "anahtar türü için başlık adı, ör. X-API-Key."},
            "alan": {"type": "string", "description": "Yanıt JSON'unda seçilecek nokta yolu."},
            "metin": {"type": "string", "description": "bicimlendir için JSON metni."},
            "onay": {"type": "boolean", "description": "POST/PUT/PATCH/DELETE için onay."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_YONTEM = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE")
_MAX = 1024 * 1024


def _bool(v) -> bool:
    return v is True or (v not in (None, "", False) and str(v).strip().lower() in ("true", "evet", "1", "yes"))


def _alan(veri, yol: str):
    for parca in [x for x in str(yol).split(".") if x != ""]:
        if isinstance(veri, list):
            try:
                veri = veri[int(parca)]
            except (ValueError, IndexError):
                raise _Hata(f"'{parca}' listede bulunamadı (liste {len(veri)} öğeli).")
        elif isinstance(veri, dict):
            if parca not in veri:
                raise _Hata(f"'{parca}' alanı yok. Mevcut alanlar: {', '.join(list(veri)[:15])}.")
            veri = veri[parca]
        else:
            raise _Hata(f"'{parca}' alanına inilemiyor (değer bir nesne ya da liste değil).")
    return veri


def _goster(v, sinir=6000) -> str:
    s = json.dumps(v, ensure_ascii=False, indent=2) if isinstance(v, (dict, list)) else str(v)
    return s if len(s) <= sinir else s[:sinir] + f"\n... ({len(s) - sinir} karakter daha)"


def _bicimlendir(p: dict) -> str:
    m = str(p.get("metin") or "").strip()
    if not m:
        raise _Hata("JSON metni (metin) gerekli; işlem yapılmadı.")
    try:
        v = json.loads(m)
    except json.JSONDecodeError as e:
        raise _Hata(f"Geçersiz JSON: satır {e.lineno}, sütun {e.colno}: {e.msg}. Sık nedenler: tek tırnak, sondaki virgül, tırnaksız alan adı.")
    if p.get("alan"):
        v = _alan(v, p["alan"])
    return _goster(v)


def _url(p: dict) -> str:
    u = str(p.get("url") or "").strip()
    if not u:
        raise _Hata("Adres (url) gerekli; işlem yapılmadı.")
    pr = urllib.parse.urlsplit(u)
    if pr.scheme not in ("http", "https") or not pr.netloc:
        raise _Hata("Yalnız http ve https adresleri kabul edilir; işlem yapılmadı.")
    q = p.get("sorgu")
    if q:
        if not isinstance(q, dict):
            raise _Hata("sorgu bir nesne olmalı; işlem yapılmadı.")
        ek = urllib.parse.urlencode({str(k): str(v) for k, v in q.items()})
        u = urllib.parse.urlunsplit((pr.scheme, pr.netloc, pr.path, (pr.query + "&" if pr.query else "") + ek, pr.fragment))
    return u


def _basliklar(p: dict) -> dict:
    h = {"User-Agent": "JARVIS-api-istemcisi", "Accept": "application/json, */*;q=0.5"}
    ek = p.get("basliklar")
    if ek:
        if not isinstance(ek, dict):
            raise _Hata("basliklar bir nesne olmalı; işlem yapılmadı.")
        for k, v in ek.items():
            if not re.fullmatch(r"[A-Za-z0-9-]{1,60}", str(k)) or re.search(r"[\r\n]", str(v)):
                raise _Hata("Başlık adı ya da değeri geçersiz; işlem yapılmadı.")
            h[str(k)] = str(v)
    y = str(p.get("yetki") or "")
    if y:
        if re.search(r"[\r\n]", y):
            raise _Hata("Yetki değeri geçersiz; işlem yapılmadı.")
        tur = str(p.get("yetki_turu") or "bearer").lower()
        if tur == "bearer":
            h["Authorization"] = "Bearer " + y
        elif tur == "basic":
            import base64
            h["Authorization"] = "Basic " + base64.b64encode(y.encode("utf-8")).decode("ascii")
        elif tur == "anahtar":
            ad = str(p.get("yetki_basligi") or "X-API-Key")
            if not re.fullmatch(r"[A-Za-z0-9-]{1,60}", ad):
                raise _Hata("yetki_basligi geçersiz; işlem yapılmadı.")
            h[ad] = y
        else:
            raise _Hata("yetki_turu bearer, basic ya da anahtar olmalı; işlem yapılmadı.")
    return h


def _istek(p: dict) -> str:
    yontem = str(p.get("yontem") or "GET").strip().upper()
    if yontem not in _YONTEM:
        raise _Hata("Yöntem GET, HEAD, POST, PUT, PATCH ya da DELETE olmalı; işlem yapılmadı.")
    url = _url(p)
    h = _basliklar(p)
    govde = p.get("govde")
    veri = None
    if govde is not None and yontem not in ("GET", "HEAD"):
        if isinstance(govde, str):
            veri = govde.encode("utf-8")
        else:
            veri = json.dumps(govde, ensure_ascii=False).encode("utf-8")
            h.setdefault("Content-Type", "application/json")
    gorunen = urllib.parse.urlsplit(url)
    adres = f"{gorunen.scheme}://{gorunen.netloc}{gorunen.path}" + ("?..." if gorunen.query else "")
    if yontem not in ("GET", "HEAD") and not _bool(p.get("onay")):
        return (f"Önizleme (istek gönderilmedi): {yontem} {adres}" + (f", gövde {len(veri)} bayt" if veri else "") +
                ". Bu istek sunucuda veri değiştirebilir. Onaylıyorsan onay true ile tekrar iste.")
    req = urllib.request.Request(url, data=veri, headers=h, method=yontem)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            kod, ct, ham = r.status, r.headers.get("Content-Type", ""), r.read(_MAX + 1)
    except urllib.error.HTTPError as e:
        kod, ct = e.code, (e.headers.get("Content-Type", "") if e.headers else "")
        ham = e.read(_MAX + 1) if hasattr(e, "read") else b""
    except urllib.error.URLError as e:
        return f"{yontem} {adres}: bağlantı kurulamadı ({type(e.reason).__name__}); adresi ve internet bağlantısını kontrol et."
    ms = (time.perf_counter() - t0) * 1000
    kesik = len(ham) > _MAX
    ham = ham[:_MAX]
    durum = "başarılı" if 200 <= kod < 300 else "yönlendirme" if 300 <= kod < 400 else "istemci hatası" if kod < 500 else "sunucu hatası"
    ipucu = {401: " (yetki eksik ya da hatalı)", 403: " (erişim izni yok)", 404: " (adres bulunamadı)", 429: " (çok fazla istek, bekle)"}.get(kod, "")
    ust = f"{yontem} {adres}: HTTP {kod} {durum}{ipucu}, {ms:.0f} ms, {len(ham)} bayt" + (" (1 MB sınırında kesildi)" if kesik else "")
    if yontem == "HEAD" or not ham:
        return ust + "."
    metin = ham.decode("utf-8", errors="replace")
    if "json" in ct.lower() or metin.lstrip()[:1] in "{[":
        try:
            v = json.loads(metin)
            if p.get("alan"):
                v = _alan(v, p["alan"])
            return ust + ". Yanıt:\n" + _goster(v)
        except json.JSONDecodeError:
            pass
        except _Hata as e:
            return ust + f". Alan seçilemedi: {e}"
    return ust + ". Yanıt:\n" + metin[:3000].replace("\r", "")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "istek":
            return _istek(p)
        if islem == "bicimlendir":
            return _bicimlendir(p)
        return "Geçerli bir işlem belirlenemedi. İşlemler: istek, bicimlendir."
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
