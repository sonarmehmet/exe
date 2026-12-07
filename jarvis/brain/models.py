"""Canlı modeller ve Gemini anahtarının hesap hataları (beyin, internet araması ve anahtar doğrulaması birlikte
kullanır).

Yedek model (2.5 native audio) en erken 17 Kasım 2026'da kapanıyor; Google 18 Eylül 2026'dan beri 2.5 modellerini
yalnızca önceden kullanan projelere açıyor (yeni anahtarda "no longer available to new users"). Yedek "yok" derse bu
anahtarla bir daha denenmez: beyin ana modelde (3.8) kalır, internet araması yedeğin yolunu atlar. Kayıtta anahtarın
kendisi değil, kısa parmak izi durur (settings.json "backup_gone"); anahtar değişince yedek yeniden denenir.

Hesap hataları Google'ın gerekçesinden, sırayla ayrılır (Live kapanış gerekçesi 123 baytta kesilir: kısa kalıplar):
erişim kapalı ("denied access", "free tier is not available"), ön ödemeli kredi bitti, bölge, geçersiz anahtar.
Ondan sonra kota ("billing" de kota sözcüğü, kalıcı sayılmaz), sonra "model yok" (GONE).

Bu dosya ağır modülleri (numpy, ses) yüklemez: internet araması ve testler de kullanır.
"""

from __future__ import annotations
import hashlib
import re
import threading
from .. import settings
from ..log import log

PRIMARY = "models/gemini-3.8-live"
BACKUP = "models/gemini-2.5-flash-native-audio-latest"
LIVE_MODELS = (PRIMARY, BACKUP)
GONE = re.compile(
    "no longer available|is not found|has been shut down|not supported for bidigeneratecontent|not supported for generatecontent",
    re.I,
)
DENIED = re.compile("denied access|free tier is not available", re.I)
CREDITS = re.compile("prepayment credits|credits are depleted", re.I)
REGION = re.compile("location is not supported", re.I)
BAD_KEY = re.compile("api key not valid|api_key_invalid|invalid api key|api key expired", re.I)
DENIED_TEXT = "Google bu anahtarın Gemini erişimini kapatmış. Bu çoğunlukla Google hesabı 18 yaşından küçükse ya da hesapta bir kısıt varsa olur; yeniden denemek düzeltmez. Başka bir Google hesabıyla aistudio.google.com/apikey'den yeni bir anahtar al, Ayarlar › Genel'e kaydet."
CREDITS_TEXT = 'Bu anahtarın Google projesi ön ödemeli (ücretli) kullanıma bağlı ve kredisi bitmiş ("prepayment credits are depleted"). Ücretsiz kullanmak için faturalandırma bağlı olmayan bir projeden yeni anahtar al; ücretli devam edeceksen ai.studio/projects\'ten kredi yükle.'
REGION_TEXT = "Google, bağlandığın bölgeden Gemini'ye izin vermiyor. VPN açıksa kapatıp tekrar dene."
_JUNK = re.compile("[\\s\\U0000200b-\\U0000200d\\U0000feff]+")
_gone_here: set[str] = set()
_lock = threading.Lock()


def clean_key(key: str) -> str:
    return _JUNK.sub("", str(key or ""))


def fingerprint(key: str) -> str:
    """Anahtarın kısa, geri çevrilemez parmak izi (kayıtta ve karşılaştırmada anahtarın kendisi durmaz)."""
    return hashlib.sha256(str(key).encode("utf-8")).hexdigest()[:16]


def _remembered(fp: str) -> bool:
    if not fp:
        return False
    else:
        return fp in _gone_here or settings.get("backup_gone", "") == fp


def backup_gone(key: str = "", fp: str = "") -> bool:
    """Yedek modelin bu anahtarda olmadığı görüldü mü (anahtar ya da parmak izi verilir)."""
    return _remembered(fp or (fingerprint(key) if key else ""))


def usable(key: str = "", fp: str = "") -> tuple[str, ...]:
    """Bu anahtarda kullanılabilen canlı modeller, sırayla (ilki ana model)."""
    if backup_gone(key, fp):
        return (PRIMARY,)
    else:
        return LIVE_MODELS


def mark_backup_gone(key: str) -> None:
    """Yedek model bu anahtarda yok: bir daha denenmez (anahtar değişene kadar). Anahtar ve parmak izi günlüğe
    yazılmaz."""
    if not key:
        return
    else:
        fp = fingerprint(key)
        with _lock:
            _gone_here.add(fp)
            try:
                if settings.get("backup_gone", "") != fp:
                    settings.save({"backup_gone": fp})
            except Exception as exc:
                log("yedek model kaydı yazılamadı:", type(exc).__name__)


def gone(reason: str) -> bool:
    """Gerekçe, modelin bu anahtarda hiç olmadığını mı söylüyor (kalıcı)."""
    return bool(GONE.search(reason or ""))


def account_problem(text: str) -> str:
    """Anahtarın ya da projesinin sorunu, sırayla: "denied", "credits", "region", "key" ya da "" (yok)."""
    text = text or ""
    if DENIED.search(text):
        return "denied"
    elif CREDITS.search(text):
        return "credits"
    elif REGION.search(text):
        return "region"
    elif BAD_KEY.search(text):
        return "key"
    else:
        return ""


def proxy_trouble() -> str:
    """Bilgisayarın proxy ayarı bozuksa nedeni, değilse "". Ortam değişkeninde ya da Windows'un proxy ayarında "::"
    gibi bir değer (bir VPN ya da eski bir ayar bırakmış olabilir) httpx'te "Invalid port: ':'" ile, websockets'te
    InvalidProxy ile bağlanmayı baştan düşürüyordu (W5 B3, Windows formu). Bozuksa Gemini'ye proxy'siz bağlanılır."""
    try:
        try:
            import httpx
        except ImportError:
            import httpx2 as httpx
        from websockets.proxy import get_proxy, parse_proxy
        from websockets.uri import parse_uri
    except ImportError:
        return ""
    try:
        httpx.Client(trust_env=True, verify=False).close()
        proxy = get_proxy(parse_uri("wss://generativelanguage.googleapis.com/ws"))
        if proxy:
            parse_proxy(proxy)
    except Exception as exc:
        return hide_auth(f"{type(exc).__name__}: {exc}")[:160]
    return ""


def hide_auth(text: str) -> str:
    """Adresteki kullanıcı adı ve şifre (http://ad:şifre@proxy:8080) günlüğe ve ekrana yazılmasın."""
    return re.sub("(//)[^/@\\s]+@", "\\1***@", text)


def http_options(api_version: str, timeout_ms: int | None = None, proxy_bad: str | None = None) -> dict:
    """genai.Client'ın http_options'ı. Proxy ayarı bozuksa (proxy_trouble) yalnızca Gemini bağlantısı proxy'siz: httpx
    ortamı okumasın, websockets proxy kullanmasın (async_client_args google-genai'de ws_connect'e de gider)."""
    options = {"api_version": api_version}
    if timeout_ms:
        options["timeout"] = int(timeout_ms)
    if proxy_trouble() if proxy_bad is None else proxy_bad:
        options.update(client_args={"trust_env": False}, async_client_args={"trust_env": False, "proxy": None})
    return options
