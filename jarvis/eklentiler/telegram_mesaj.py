"""Telegram Bot API ile mesaj gönderir; bot belirteci yalnız ortam değişkeninden okunur.

Uyarlama: FatihMakes/Mark-LVIII actions/send_message.py (CC BY-NC 4.0); değişiklikler: yalnız Telegram; masaüstü uygulamasında tuş otomasyonu yerine resmi Bot API sendMessage kullanılır, gönderim yanıtın ok alanıyla doğrulanır.
"""

from __future__ import annotations

import json
import os
import re
from urllib.request import Request, urlopen

PLUGIN = {
    "name": "telegram_mesaj",
    "description": (
        "Telegram'a bot üzerinden mesaj gönderir. islem=gonder: sohbet kimliğine metin yollar. islem=kurulum: bot kurulum adımlarını anlatır. "
        "Bot belirteci yalnız TELEGRAM_BOT_TOKEN ortam değişkeninden okunur; parametreyle alınmaz. "
        "Sohbet kimliği sayı (grup için eksi işaretli) ya da @kanaladi olmalı; kişi adıyla gönderilemez ve botun o sohbete yazma izni olmalıdır. "
        "Örnekler: 'Telegram'dan 123456789 kimliğine toplantı 3'te yaz', 'Telegram botu nasıl kurulur'. WhatsApp için yerleşik send_whatsapp_message kullanılır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["gonder", "kurulum"], "description": "gonder ya da kurulum."},
            "sohbet_kimligi": {"type": "string", "description": "Sayısal sohbet kimliği (-100... gruplar için) ya da @kanaladi."},
            "mesaj": {"type": "string", "description": "Gönderilecek metin, en çok 4096 karakter."},
        },
        "required": ["islem"],
    },
}

_ORTAM = "TELEGRAM_BOT_TOKEN"
_KURULUM = (
    "Telegram botu kurmak için: Telegram'da BotFather ile konuşup yeni bot oluşturun ve verdiği belirteci alın. "
    "Belirteci Windows'ta TELEGRAM_BOT_TOKEN adlı bir ortam değişkenine kaydedip JARVIS'i yeniden başlatın. "
    "Sonra botunuza bir kez mesaj yazın; sohbet kimliğinizi öğrenmek için kimlik botlarını kullanabilirsiniz. Belirteci kimseyle paylaşmayın."
)


def _sohbet_gecerli(x: str) -> bool:
    return bool(re.fullmatch(r"-?\d{1,20}", x) or re.fullmatch(r"@[A-Za-z][A-Za-z0-9_]{4,31}", x))


def _api_cagir(belirtec: str, yontem: str, yuk: dict) -> dict:
    """Bot API çağrısı; çözülmüş JSON döndürür. Hata mesajlarında belirteç asla geçmez."""
    from urllib.error import HTTPError

    veri = json.dumps(yuk).encode("utf-8")
    istek = Request(f"https://api.telegram.org/bot{belirtec}/{yontem}", data=veri, headers={"Content-Type": "application/json"})
    try:
        with urlopen(istek, timeout=15) as yanit:
            return json.loads(yanit.read().decode("utf-8", errors="replace"))
    except HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8", errors="replace"))
        except Exception:
            return {"ok": False, "description": f"HTTP {e.code}"}


def _belirtec() -> str:
    return (os.environ.get(_ORTAM) or "").strip()


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else None
        if p is None:
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "kurulum":
            return _KURULUM
        if islem != "gonder":
            return "Geçerli bir işlem belirlenemedi."
        belirtec = _belirtec()
        if not belirtec:
            return "Yapılamadı: Telegram bot belirteci tanımlı değil. " + _KURULUM
        sohbet = str(p.get("sohbet_kimligi") or "").strip()
        mesaj = str(p.get("mesaj") or "").strip()
        if not _sohbet_gecerli(sohbet):
            return "Yapılamadı: Geçerli bir sohbet kimliği gerekli (sayı ya da @kanaladi); kişi adıyla gönderemem."
        if not mesaj:
            return "Ne yazmamı istersiniz?"
        if len(mesaj) > 4096:
            return "Yapılamadı: Mesaj 4096 karakterden uzun."
        try:
            yanit = _api_cagir(belirtec, "sendMessage", {"chat_id": sohbet, "text": mesaj})
        except Exception as exc:
            return f"Yapılamadı: Telegram'a ulaşılamadı ({type(exc).__name__}); mesajın gitmediği varsayılmalı."
        if isinstance(yanit, dict) and yanit.get("ok") is True:
            return "Tamamlandı: Telegram mesajı gönderildi, Bot API gönderimi onayladı."
        neden = str(yanit.get("description") or "bilinmeyen neden")[:120] if isinstance(yanit, dict) else "bilinmeyen neden"
        neden = neden.replace(belirtec, "***")
        return f"Yapılamadı: Telegram mesajı kabul etmedi: {neden}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
