"""Ayarlar › Hakkında sekmesinin ve TAKİP ET penceresinin içeriği: yapan, profiller, teşekkürler.

Değiştirmek için yalnızca bu dosyayı düzenlemek yeter; HUD buradan okur.

Bu sürüm, Alp Ünlü'nün JARVIS V4 çalışmasına dayanır; özgün yapımcı krediler bölümünde
ve asistanın talimatında açıkça anılır. Bu sürümü geliştiren: Mehmet Sonar.
"""

from __future__ import annotations
import platform
import re
import unicodedata
from typing import Any
from urllib.parse import quote, urlencode
from . import VERSION, paths

MAINTAINER = "Mehmet Sonar"
ORIGINAL_AUTHOR = "Alp Ünlü"
CREATOR = MAINTAINER
FIRST = CREATOR.split()[0]
NAMES = (MAINTAINER, ORIGINAL_AUTHOR)
TAGLINE = (
    "Alp Ünlü'nün JARVIS V4 çalışmasına dayanan bu sürümü geliştiren kişi. Yeni özellikler ve sonraki sürümler burada."
)
LINKS = [
    {
        "name": "GitHub",
        "handle": "sonarmehmet/.exe",
        "url": "https://github.com/sonarmehmet/.exe",
        "note": "Kaynak kod ve sürümler",
        "at": "GitHub'da",
    }
]
REPORT_URL = "https://github.com/sonarmehmet/.exe/issues"
COMMUNITY_URL = ""
PRIVACY_URL = ""
SUPPORT_MAIL = ""
IPHONE_APP = False
INTRO = (
    "JARVIS V4, aşağıdaki kişilerin, projelerin ve açık kaynak topluluğunun emeği üzerine kuruldu. Hepsine teşekkürler."
)
CREDITS = [
    {
        "group": "ÖZGÜN YAPIM",
        "items": [
            {
                "who": "Alp Ünlü",
                "role": "JARVIS V4 özgün yapımcısı",
                "what": "Bu sürüm onun JARVIS V4 çalışmasına dayanır. Emeği ve kodu için teşekkürler.",
                "link": "Instagram @alppunlu",
                "url": "https://www.instagram.com/alppunlu/",
            }
        ],
    },
    {
        "group": "TASARIM VE MİMARİ",
        "items": [
            {
                "who": "Arthur Kes",
                "role": "Arayüz ilhamı",
                "what": "Arayüzün görsel dili ve hareket kuralları onun projesinden, Alp Ünlü'ye verdiği izinle uyarlandı.",
                "link": "Instagram @arthur_kes",
                "url": "https://www.instagram.com/arthur_kes/",
            },
            {
                "who": "Fatihmakes",
                "role": "İlk mimari",
                "what": "JARVIS'in ilk sürümlerinin mimarı.",
                "link": "github.com/FatihMakes",
                "url": "https://github.com/FatihMakes",
            },
        ],
    },
    {
        "group": "YAPAY ZEKÂ VE SES",
        "items": [
            {
                "who": "Google Gemini",
                "role": "Gemini Live API",
                "what": "Gerçek zamanlı ses, konuşma ve görme; üç çipin de beyni.",
            }
        ],
    },
    {
        "group": "HARİTA VE VERİ",
        "items": [
            {
                "who": "OpenStreetMap katkıcıları",
                "role": "Harita verisi · ODbL",
                "what": "Harita, yer arama ve yol tarifi.",
            },
            {"who": "Leaflet", "role": "Harita kütüphanesi · BSD-2", "what": "Paneldeki ve büyük haritadaki çizim."},
            {"who": "wttr.in", "role": "Hava durumu", "what": "Anlık hava ve üç günlük tahmin."},
            {
                "who": "Wikimedia Commons · NASA",
                "role": "Kamu malı arşiv",
                "what": "Hikâyedeki arşiv fotoğrafları ve gece ışıkları haritası.",
            },
        ],
    },
    {
        "group": "YAZILIM",
        "items": [
            {"who": "Cloudflare", "role": "cloudflared · Apache 2.0", "what": "Telefondan her yerden bağlanma tüneli."},
            {
                "who": "pywebview · PyObjC · sounddevice",
                "role": "Açık kaynak",
                "what": "Pencere, macOS köprüsü ve ses.",
            },
        ],
    },
    {
        "group": "İLHAM",
        "items": [{"who": "Marvel", "role": "Karakterler", "what": "JARVIS, FRIDAY ve ULTRON; bitmeyen ilham."}],
    },
]
DISCLAIMER = "JARVIS, FRIDAY ve ULTRON Marvel'ın karakterleridir. Bu proje resmî değildir; kâr amacı gütmeyen bir hayran yapımıdır."


def prompt_block() -> str:
    """Modelin talimatına: seni kim yaptı? (Kendiliğinden reklam yapılmaz.)"""
    handles = ", ".join((f"{l['at']} {l['handle']}" for l in LINKS))
    return f"""[YAPAN] Bu uygulamanın bu sürümünü {MAINTAINER} geliştirdi; {MAINTAINER}, uygulamanın sahibi ve geliştiricisidir, onu tanı ve ona ismiyle hitap et. Uygulama, {ORIGINAL_AUTHOR} tarafından tasarlanıp geliştirilen JARVIS V4 çalışmasına dayanır; özgün yapımcı: {ORIGINAL_AUTHOR}. Bunu saklama. Kullanıcı seni kimin yaptığını, uygulamanın kimin olduğunu ya da yapımcıyı nerede takip edebileceğini sorarsa ya da bu adlardan birini soyadıyla söylerse ÖNCE show_creator aracını çağır (ekranda kart açılır; sağ alttaki ⓘ düğmesinde de hep duruyor), sonra bu sürümü {MAINTAINER}'ın geliştirdiğini, özgün yapımcının {ORIGINAL_AUTHOR} olduğunu söyle ve bağlantıyı ver: {handles}. Tek başına "{FIRST}" ya da "{ORIGINAL_AUTHOR.split()[0]}" başka biri olabilir (kullanıcının rehberindeki bir kişi; "Alp'e yaz", "Mehmet'i ara"): onu yapanla ilişkilendirme, show_creator'ı çağırma, adına soyad ekleme. Bunu kendiliğinden açma, reklam yapma. (Karakterlerin kendisi Marvel'ındır; bu resmî olmayan bir hayran yapımı.)"""


def _fold(text: str) -> str:
    """Küçük harf, şapkasız, ı/İ → i (reminders._fold gibi)."""
    text = unicodedata.normalize("NFKD", (text or "").replace("ı", "i").replace("İ", "i"))
    return " ".join("".join((c for c in text if not unicodedata.combining(c))).casefold().split())


_ASKED = re.compile(
    "|".join(
        (
            "|".join(("\\s*".join(_fold(n).split()) for n in NAMES)),
            "\\bkim(ler)?\\s+(\\w+\\s+){0,2}(yapti|yapmis|yaratti|yaratmis|gelistir\\w*|tasarla\\w*|kodla\\w*|programla\\w*|uretti|uretmis|yazdi|yazmis)",
            "\\b(yapim|yarati|gelistiri|tasarim)ci\\w*",
            "\\b(yapan|yaratan|gelistiren|tasarlayan)\\w*\\s+(\\w+\\s+)?(kim|nere)",
            "\\bkimin\\s+(eseri|yapimi|uygulamasi|urunu)|\\buygulama\\w*\\s+(kimin|sahibi)|\\bkim\\s+tarafindan",
            "\\bwho\\s+(made|created|built|developed|designed)\\b|\\byour\\s+(creator|developer|maker)\\b",
        )
    )
)


def asked(said: str) -> bool:
    """Kullanıcının sözü yapanı soruyor mu: adı soyadıyla ya da "seni kim yaptı?", "yapımcın kim?",
    "bu uygulama kimin?" gibi."""
    return bool(_ASKED.search(_fold(said)))


def other_person(said: str) -> bool:
    """Sözde soyadsız bir "Alp" ya da "Mehmet" var mı ("Alp'e WhatsApp'tan yaz", "Mehmet'i ara"): o, rehberdeki
    biridir. Ek kesmesiz de yazılabildiği için bu adlarla başlayan her söz sayılır; yanılırsa yalnızca kart
    açılmaz."""
    firsts = {n.split()[0] for n in NAMES}
    hit = any((re.search("\\b" + re.escape(_fold(f)), _fold(said)) for f in firsts))
    return hit and (not asked(said))


def key_mail() -> str:
    """BANA YAZ: anahtar sorunu için e-posta taslağı. Altına yalnızca sürüm ve işletim sistemi eklenir;
    anahtar ya da kişisel bilgi yok. Satır sonları RFC 6068'e göre %0D%0A, Türkçe harfler yüzde kodlu."""
    system = f"Windows {platform.release()}" if paths.IS_WIN else f"macOS {platform.mac_ver()[0] or '?'}"
    body = f"Merhaba {FIRST},\n\nGemini anahtarını alırken takıldım.\n\nTakıldığım adım:\n(ör. AI Studio açılmadı / Create API key yok / anahtar geçersiz dedi)\n\n\nEkranda gördüğüm uyarı (varsa):\n\n\n(Anahtarını buraya yazma, gerekmez.)\n\n—\nJARVIS {VERSION} · {system}"
    enc = lambda t: quote(t.replace("\n", "\r\n"), safe="")
    return f"mailto:{SUPPORT_MAIL}?subject={enc('JARVIS · anahtar sorunu')}&body={enc(body)}"


def as_dict() -> dict[str, Any]:
    report = REPORT_URL and f"{REPORT_URL}?{urlencode({'p': 'windows' if paths.IS_WIN else 'mac', 'v': VERSION})}"
    view = {
        "creator": CREATOR,
        "tagline": TAGLINE,
        "links": LINKS,
        "report": report,
        "community": COMMUNITY_URL,
        "privacy": PRIVACY_URL,
        "intro": INTRO,
        "credits": CREDITS,
        "disclaimer": DISCLAIMER,
        "mail": SUPPORT_MAIL,
        "key_mail": key_mail(),
    }
    view["iphone_app"] = IPHONE_APP
    return view
