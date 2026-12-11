"""Arkada dinleme: saf mantık (ses cihazı, Whisper ve pencere YOK; Linux'ta test edilir).

Bu modül yalnızca kararları verir:
  - parse(): bir cümlede "Jarvis" çağrısı ve komut (uyu, uyan, dinlemeyi durdur...) var mı?
  - Kapi: PASIF / AKTIF / UYKU durum makinesi (ses Gemini'ye gitsin mi?)
  - Parcalayici: sürekli sesi konuşma parçalarına böler (basit enerji tabanlı)
  - satirlari_topla(): yazıya dökülmüş satırları günlük not metnine çevirir
  - obsidian_kasalari(): Obsidian kasalarını (vault) bulur

Ham ses hiçbir yere kaydedilmez; yalnızca yazıya dökülmüş metin saklanır.
"""

from __future__ import annotations

import array
import difflib
import json
import math
import re
from collections import namedtuple
from pathlib import Path
from typing import Any, Iterable

PASIF, AKTIF, UYKU = "pasif", "aktif", "uyku"
MIC_RATE = 16000
CHUNK = 1024

_TR_KUCUK = str.maketrans({"I": "ı", "İ": "i"})
_TR_SADE = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_DOLGU = {"hey", "hay", "ey", "he", "peki", "tamam", "evet", "sayin", "merhaba", "selam"}

# Whisper'ın sessizlikte uydurduğu bilinen cümleler (not olarak yazılmaz)
_HALUSINASYON = (
    "altyazi m k", "abone ol", "izlediginiz icin tesekkur", "izlediginiz icin tesekkurler",
    "iyi seyirler", "bir sonraki videoda gorusmek uzere", "thanks for watching",
    "subtitles by", "amara org",
)


def fold(text: str) -> str:
    """Küçült, Türkçe harfleri sadeleştir, noktalamayı boşluğa çevir: 'Ç.arvis!' -> 'c arvis'."""
    t = (text or "").translate(_TR_KUCUK).lower().translate(_TR_SADE)
    t = re.sub(r"[^a-z0-9]+", " ", t)
    return t.strip()


def halusinasyon_mu(text: str) -> bool:
    f = fold(text)
    if len(f) < 2:
        return True
    return any(h in f for h in _HALUSINASYON)


def _wake_puani(tok: str) -> float:
    return difflib.SequenceMatcher(None, tok, "jarvis").ratio()


Cozum = namedtuple("Cozum", "cagri komut kalan")


def parse(text: str) -> Cozum:
    """'Hey Jarvis, uyan' -> Cozum(True, 'uyan', 'uyan'); 'bugün hava güzel' -> Cozum(False, None, '')."""
    toks = fold(text).split()
    i = 0
    while i < len(toks) and toks[i] in _DOLGU and i < 2:
        i += 1
    idx = None
    for k in (i, i + 1):  # çağrı cümlenin başında olmalı: arada 'Jarvis' geçen cümle çağrı sayılmaz
        if k < len(toks) and _wake_puani(toks[k]) >= 0.72:
            idx = k
            used = 1
            break
        if (k + 1 < len(toks) and len(toks[k]) <= 4 and len(toks[k + 1]) <= 4
                and _wake_puani(toks[k] + toks[k + 1]) >= 0.66):  # 'caz vis' (yalnız kısa parçalar)
            idx = k
            used = 2
            break
    if idx is None:
        return Cozum(False, None, "")
    rest = toks[idx + used:]
    kalan = " ".join(rest)
    komut = None
    if rest:
        r0 = rest[0]
        if r0.startswith("uyan") or r0 in ("kalk", "kalkin"):
            komut = "uyan"
        elif r0 == "uyu" or r0.startswith("uyuy") or r0.startswith("uyku") or r0.startswith("dinlen"):
            komut = "uyu"
        elif any(t.startswith("dinleme") for t in rest[:3]):
            if any(t.startswith(("durdur", "kapat", "birak", "kes")) for t in rest):
                komut = "duraklat"
            elif any(t.startswith(("baslat", "devam", "ac", "surdur")) for t in rest):
                komut = "devam"
    return Cozum(True, komut, kalan)


Karar = namedtuple("Karar", "eylem ileri yaz")
# eylem: None | "cagri" | "uyandi" | "uyudu" | "duraklat" | "devam"
# ileri: bu konuşma parçası Gemini'ye gitsin mi    yaz: not olarak saklansın mı


class Kapi:
    """Ses Gemini'ye ne zaman gitsin?

    PASIF : dinliyor, yazıya döküyor, cevap vermiyor. 'Jarvis ...' deyince AKTIF olur.
    AKTIF : konuşma açık; ses Gemini'ye akar. aktif_sure saniye kimse konuşmazsa PASIF'e döner.
    UYKU  : yalnızca 'Jarvis uyan' dinlenir; başka hiçbir şey Gemini'ye gitmez (yine de yazıya dökülür).
    """

    def __init__(self, aktif_sure: float = 45.0, durum: str = PASIF) -> None:
        self.durum = durum
        self.aktif_sure = float(aktif_sure)
        self.son_etkinlik = 0.0
        self.duraklatildi = False

    def acik_mi(self, simdi: float) -> bool:
        return self.durum == AKTIF and (simdi - self.son_etkinlik) <= self.aktif_sure

    def zaman_asimi(self, simdi: float) -> bool:
        """AKTIF süresi dolduysa PASIF'e döner; döndüyse True."""
        if self.durum == AKTIF and (simdi - self.son_etkinlik) > self.aktif_sure:
            self.durum = PASIF
            return True
        return False

    def zorla_ac(self, simdi: float) -> None:
        """Bas-konuş: tuş basılıyken kapı açık kalır (uykudaysa da AKTIF'e geçer)."""
        self.durum = AKTIF
        self.son_etkinlik = simdi

    def birak(self, simdi: float, kalan: float = 1.5) -> None:
        """Tuş bırakıldı: kapı `kalan` sn sonra kapanacak şekilde ayarlanır."""
        if self.durum == AKTIF:
            self.son_etkinlik = simdi - self.aktif_sure + kalan

    def model_konustu(self, simdi: float) -> None:
        if self.durum == AKTIF:
            self.son_etkinlik = max(self.son_etkinlik, simdi)

    def konusma_bitti(self, metin: str, simdi: float) -> Karar:
        c = parse(metin)
        yaz = not self.duraklatildi
        if c.komut == "duraklat":
            self.duraklatildi = True
            return Karar("duraklat", False, False)
        if c.komut == "devam":
            self.duraklatildi = False
            return Karar("devam", False, False)
        if self.durum == UYKU:
            if c.cagri and c.komut == "uyan":
                self.durum = AKTIF
                self.son_etkinlik = simdi
                return Karar("uyandi", True, False)
            return Karar(None, False, yaz)
        if c.cagri and c.komut == "uyu":
            self.durum = UYKU
            return Karar("uyudu", False, False)
        if self.durum == PASIF:
            if c.cagri:
                self.durum = AKTIF
                self.son_etkinlik = simdi
                return Karar("cagri", True, yaz and bool(c.kalan))
            return Karar(None, False, yaz)
        self.son_etkinlik = simdi  # AKTIF: her konuşma süreyi uzatır
        return Karar(None, True, yaz)


class Parcalayici:
    """Sürekli 16 kHz int16 sesi konuşma parçalarına böler. Gürültü tabanını kendisi öğrenir."""

    def __init__(self, rate: int = MIC_RATE, chunk: int = CHUNK, min_sn: float = 0.4,
                 sessizlik_sn: float = 0.8, max_sn: float = 25.0, once_sn: float = 0.3,
                 mutlak_esik: float = 300.0) -> None:
        self.dt = chunk / float(rate)
        self.min_n = max(1, int(min_sn / self.dt))
        self.sessiz_n = max(1, int(sessizlik_sn / self.dt))
        self.max_n = max(2, int(max_sn / self.dt))
        self.once_n = max(0, int(once_sn / self.dt))
        self.mutlak = mutlak_esik
        self.taban = 120.0
        self._once: list[bytes] = []
        self._parca: list[bytes] = []
        self._konusma_n = 0
        self._sessiz = 0

    @staticmethod
    def rms(pcm: bytes) -> float:
        a = array.array("h")
        a.frombytes(pcm[: len(pcm) // 2 * 2])
        if not a:
            return 0.0
        return math.sqrt(sum(x * x for x in a) / len(a))

    def sifirla(self) -> None:
        self._once.clear()
        self._parca.clear()
        self._konusma_n = 0
        self._sessiz = 0

    def konusuyor(self) -> bool:
        return bool(self._parca)

    def besle(self, pcm: bytes) -> list[bytes]:
        biten: list[bytes] = []
        r = self.rms(pcm)
        esik = max(self.mutlak, self.taban * 3.0)
        ses = r > esik
        if not self._parca:
            if ses:
                self._parca = list(self._once) + [pcm]
                self._konusma_n = 1
                self._sessiz = 0
            else:
                self.taban = min(1500.0, 0.95 * self.taban + 0.05 * max(r, 20.0))
                self._once.append(pcm)
                if len(self._once) > self.once_n:
                    self._once.pop(0)
            return biten
        self._parca.append(pcm)
        if ses:
            self._konusma_n += 1
            self._sessiz = 0
        else:
            self._sessiz += 1
        bitti = self._sessiz >= self.sessiz_n or len(self._parca) >= self.max_n
        if bitti:
            if self._konusma_n >= self.min_n:
                biten.append(b"".join(self._parca))
            self._parca = []
            self._once = []
            self._konusma_n = 0
            self._sessiz = 0
        return biten


def sessizlik(sn: float = 1.2, rate: int = MIC_RATE, chunk: int = CHUNK) -> list[bytes]:
    """Gemini'nin konuşma bitti algısı için sessiz parçalar."""
    n = max(1, int(sn * rate / chunk))
    return [b"\x00" * (chunk * 2) for _ in range(n)]


def parcala(pcm: bytes, chunk: int = CHUNK) -> list[bytes]:
    size = chunk * 2
    return [pcm[i:i + size] for i in range(0, len(pcm), size) if len(pcm[i:i + size]) == size] or ([pcm] if pcm else [])


# ---- notlar -------------------------------------------------------------------------------------
def _hm(iso: str) -> str:
    return iso[11:16] if len(iso) >= 16 else iso


def satirlari_topla(gun: str, kayitlar: Iterable[dict[str, Any]], bosluk_dk: int = 5) -> str:
    """Yazıya dökülmüş satırlardan günlük not metni (Markdown). Ardışık tekrar eden satırlar tek yazılır."""
    kayitlar = sorted((k for k in kayitlar if k.get("metin")), key=lambda k: str(k.get("t", "")))
    out = [f"# {gun} JARVIS dinleme notları", ""]
    if not kayitlar:
        out.append("Bu gün için kayıtlı konuşma yok.")
        return "\n".join(out) + "\n"
    blok: list[dict[str, Any]] = []
    bloklar: list[list[dict[str, Any]]] = []
    onceki = None
    for k in kayitlar:
        t = _dakika(str(k.get("t", "")))
        if onceki is not None and t is not None and t - onceki > bosluk_dk:
            bloklar.append(blok)
            blok = []
        blok.append(k)
        if t is not None:
            onceki = t
    bloklar.append(blok)
    for b in bloklar:
        out.append(f"## {_hm(str(b[0].get('t', '')))} - {_hm(str(b[-1].get('t', '')))}")
        son = ""
        for k in b:
            m = str(k["metin"]).strip()
            if fold(m) == son:
                continue
            son = fold(m)
            out.append(f"- {_hm(str(k.get('t', '')))} {m}")
        out.append("")
    out.append("Otomatik yazıya dökülmüştür; hatalı olabilir.")
    return "\n".join(out) + "\n"


def _dakika(iso: str) -> float | None:
    m = re.match(r"^\d{4}-\d{2}-\d{2}[T ](\d{2}):(\d{2})", iso)
    if not m:
        return None
    return int(m.group(1)) * 60.0 + int(m.group(2))


def obsidian_kasalari(obsidian_json: Path) -> list[dict[str, Any]]:
    """%APPDATA%\\obsidian\\obsidian.json içindeki kasalar: [{'yol', 'acik'}], en yeni önce."""
    try:
        data = json.loads(Path(obsidian_json).read_text("utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    vaults = data.get("vaults") if isinstance(data, dict) else None
    if not isinstance(vaults, dict):
        return []
    for v in vaults.values():
        if isinstance(v, dict) and isinstance(v.get("path"), str):
            out.append({"yol": v["path"], "acik": bool(v.get("open")), "ts": v.get("ts") or 0})
    out.sort(key=lambda x: (not x["acik"], -(x["ts"] or 0)))
    return out


_TUS = {"ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B, "space": 0x20, "bosluk": 0x20,
        "tab": 0x09, "caps": 0x14}


def kisayol_tuslari(spec: str) -> list[int]:
    """'ctrl+alt+j' -> sanal tuş kodları. Tanınmayan parça varsa boş liste (kısayol kapalı)."""
    kodlar: list[int] = []
    for parca in str(spec or "").lower().replace(" ", "").split("+"):
        if not parca:
            return []
        if parca in _TUS:
            kodlar.append(_TUS[parca])
        elif len(parca) == 1 and (parca.isalnum() and parca.isascii()):
            kodlar.append(ord(parca.upper()))
        elif parca.startswith("f") and parca[1:].isdigit() and 1 <= int(parca[1:]) <= 12:
            kodlar.append(0x70 + int(parca[1:]) - 1)
        else:
            return []
    return kodlar if len(kodlar) >= 2 or (kodlar and kodlar[0] >= 0x70) else []
