"""Ses ve video dönüştürme (ffmpeg): bilgi, biçim çevirme, kırpma, ses çıkarma, video küçültme, GIF (S067). ffmpeg ve ffprobe programları gerekir."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

PLUGIN = {
    "name": "ses_video_donusturme",
    "description": (
        "ffmpeg ile ses ve video dosyalarını işler. islem=bilgi: süre, boyut, video ve ses akışları (codec, çözünürlük, kare hızı, örnekleme). "
        "islem=donustur: biçim (mp4, mkv, webm, mov, avi, mp3, wav, flac, ogg, m4a, gif) ile çevirir. "
        "islem=kirp: baslangic ve sure (ya da bitis) ile parça keser; hizli true (varsayılan) yeniden kodlamadan keser, hızlıdır ama başlangıç en yakın anahtar kareye kayabilir; hizli false kare hassasiyetli keser. "
        "islem=ses_cikar: videodan sesi mp3, wav, flac, m4a ya da ogg olarak çıkarır. "
        "islem=kucult: videoyu yeniden kodlayıp küçültür (kalite crf 18-35 düşük sayı daha iyi, varsayılan 28; en_fazla_yukseklik ile çözünürlük sınırı). "
        "islem=kontrol: ffmpeg kurulu mu, sürüm. Zamanlar saniye (90, 12,5) ya da ss:dd:ss (1:30, 00:01:30) yazılır. "
        "Çıktı adı verilmezse kaynağın yanına ek ile yazılır; var olan dosyanın üzerine yazılmaz (uzerine_yaz true ise yazar). Kaynak değişmez. "
        "Örnekler: 'video.mp4 ü mp3 yap', 'filmin 1:30 dan 45 saniyesini kes', 'klibi küçült', 'ses dosyası bilgisi'. "
        "ffmpeg ayrıca kurulmalıdır (Windows: winget install Gyan.FFmpeg); yoksa söylerim. Uzun videolar dakikalar sürebilir, işlem süre sınırı 30 dakikadır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["bilgi", "donustur", "kirp", "ses_cikar", "kucult", "kontrol"], "description": "Yapılacak işlem."},
            "dosya": {"type": "string", "description": "Kaynak ses ya da video yolu."},
            "bicim": {"type": "string", "description": "Hedef biçim: mp4, mkv, webm, mov, avi, mp3, wav, flac, ogg, m4a, gif."},
            "baslangic": {"type": "string", "description": "kirp: başlangıç zamanı."},
            "sure": {"type": "string", "description": "kirp: parça süresi."},
            "bitis": {"type": "string", "description": "kirp: bitiş zamanı (sure yerine)."},
            "hizli": {"type": "boolean", "description": "kirp: yeniden kodlamadan hızlı kesim. Varsayılan evet."},
            "kalite": {"type": "number", "description": "kucult ve mp4/webm çevirme için crf (18-35). Varsayılan 28 (küçült), 23 (mp4)."},
            "en_fazla_yukseklik": {"type": "number", "description": "kucult: en çok video yüksekliği (ör. 720)."},
            "cikti": {"type": "string", "description": "Çıktı dosya yolu (isteğe bağlı)."},
            "uzerine_yaz": {"type": "boolean", "description": "Var olan çıktının üzerine yazmaya izin ver. Varsayılan hayır."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


SURE_SINIRI = 1800
_VIDEO = {"mp4", "mkv", "webm", "mov", "avi"}
_SES = {"mp3", "wav", "flac", "ogg", "m4a"}


def _bul(ad: str, ortam: str) -> str:
    e = os.environ.get(ortam)
    if e and Path(e).is_file():
        return e
    w = shutil.which(ad)
    if w:
        return w
    for y in (rf"C:\ffmpeg\bin\{ad}.exe", rf"C:\Program Files\ffmpeg\bin\{ad}.exe", rf"C:\ProgramData\chocolatey\bin\{ad}.exe"):
        if Path(y).is_file():
            return y
    raise _Hata("ffmpeg bulunamadı. Windows'ta 'winget install Gyan.FFmpeg' ile kur ve oturumu yeniden aç (ya da FFMPEG_CMD ortam değişkenini ayarla); işlem yapılmadı.")


def _boyut(n: float) -> str:
    for b in ("bayt", "KB", "MB", "GB"):
        if n < 1024 or b == "GB":
            return f"{int(n)} {b}" if b == "bayt" else f"{n:.1f} {b}".replace(".", ",")
        n /= 1024.0
    return ""


def _bool(v, vars_=False) -> bool:
    if v in (None, ""):
        return vars_
    return str(v).strip().lower() not in ("false", "hayır", "hayir", "0", "no")


def _zaman(v, etiket: str):
    """Saniye (float) döndürür; None = verilmedi."""
    if v in (None, ""):
        return None
    s = str(v).strip().replace(",", ".")
    try:
        if ":" in s:
            parca = s.split(":")
            if len(parca) > 3:
                raise ValueError
            t = 0.0
            for x in parca:
                t = t * 60 + float(x)
        else:
            t = float(s)
    except ValueError:
        raise _Hata(f"{etiket} saniye (90) ya da dakika:saniye (1:30) biçiminde olmalı; işlem yapılmadı.")
    if t != t or t < 0 or t > 86400 * 2:
        raise _Hata(f"{etiket} geçerli aralıkta olmalı; işlem yapılmadı.")
    return t


def _fmt(t: float) -> str:
    return f"{t:.3f}".rstrip("0").rstrip(".")


def _fk(t: float) -> str:
    return _fmt(t).replace(".", ",")


def _kaynak(p: dict) -> Path:
    s = str(p.get("dosya") or "").strip()
    if not s:
        raise _Hata("Ses ya da video dosya yolu gerekli; işlem yapılmadı.")
    y = Path(s).expanduser()
    if not y.is_file():
        raise _Hata("Dosya bulunamadı; işlem yapılmadı.")
    return y


def _cikti(p: dict, kaynak: Path, ek: str, uzanti: str) -> Path:
    c = str(p.get("cikti") or "").strip()
    yol = Path(c).expanduser() if c else kaynak.with_name(kaynak.stem + ek + "." + uzanti)
    if yol.exists() and not _bool(p.get("uzerine_yaz")):
        raise _Hata(f"{yol.name} zaten var; üzerine yazmadım. Farklı bir çıktı adı ver ya da üzerine yazmayı iste.")
    if yol.resolve() == kaynak.resolve():
        raise _Hata("Çıktı kaynak dosyayla aynı olamaz; işlem yapılmadı.")
    yol.parent.mkdir(parents=True, exist_ok=True)
    return yol


def _probe(kaynak: Path):
    pr = _bul("ffprobe", "FFPROBE_CMD")
    r = subprocess.run([pr, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(kaynak)], capture_output=True, timeout=60)
    if r.returncode != 0:
        raise _Hata("Dosya okunamadı (bozuk ya da ses/video olmayan dosya).")
    try:
        return json.loads(r.stdout.decode("utf-8", errors="replace"))
    except ValueError:
        raise _Hata("Dosya bilgisi çözümlenemedi.")


def _calistir(args, hedef: Path):
    ff = _bul("ffmpeg", "FFMPEG_CMD")
    gecici = hedef.with_name(hedef.stem + ".kismi" + hedef.suffix)
    komut = [ff, "-hide_banner", "-nostdin", "-loglevel", "error", "-y"] + args[0] + ["-i", args[1]] + args[2] + [str(gecici)]
    try:
        r = subprocess.run(komut, capture_output=True, timeout=SURE_SINIRI)
    except subprocess.TimeoutExpired:
        _sil(gecici)
        raise _Hata("İşlem 30 dakika sınırını aştı ve durduruldu; daha kısa bir parça ya da düşük çözünürlük dene.")
    if r.returncode != 0 or not gecici.exists() or gecici.stat().st_size == 0:
        _sil(gecici)
        hata = (r.stderr or b"").decode("utf-8", errors="replace").strip().splitlines()
        son = re.sub(r"[|#*\t]+", " ", hata[-1])[:160] if hata else "bilinmeyen hata"
        raise _Hata(f"ffmpeg dönüştüremedi: {son}")
    os.replace(gecici, hedef)


def _sil(y: Path):
    try:
        if y.exists():
            y.unlink()
    except OSError:
        pass


def _kontrol(p: dict) -> str:
    try:
        ff = _bul("ffmpeg", "FFMPEG_CMD")
        _bul("ffprobe", "FFPROBE_CMD")
    except _Hata as e:
        return str(e)
    r = subprocess.run([ff, "-version"], capture_output=True, timeout=30)
    ilk = (r.stdout or b"").decode("utf-8", errors="replace").splitlines()
    return f"ffmpeg kurulu: {ilk[0][:80] if ilk else 'sürüm okunamadı'}."


def _bilgi(p: dict) -> str:
    y = _kaynak(p)
    d = _probe(y)
    f = d.get("format", {})
    sure = float(f.get("duration") or 0)
    dk, sn = divmod(sure, 60)
    sa, dk = divmod(int(dk), 60)
    s = f"{y.name}: süre {sa} saat {dk} dakika " + f"{sn:.1f}".replace(".", ",") + f" saniye, {_boyut(y.stat().st_size)}"
    if f.get("bit_rate"):
        s += f", toplam bit hızı {int(f['bit_rate']) // 1000} kb/s"
    s += ". "
    for st in d.get("streams", []):
        if st.get("codec_type") == "video" and not (st.get("disposition", {}).get("attached_pic")):
            fps = st.get("r_frame_rate", "0/1").split("/")
            try:
                fp = float(fps[0]) / float(fps[1])
            except (ValueError, ZeroDivisionError, IndexError):
                fp = 0
            s += (f"Video: {st.get('codec_name')}, {st.get('width')} x {st.get('height')}, " + f"{fp:.2f}".replace(".", ",") + " kare/sn. ") if fp else f"Video: {st.get('codec_name')}, {st.get('width')} x {st.get('height')}. "
        elif st.get("codec_type") == "audio":
            s += f"Ses: {st.get('codec_name')}, {st.get('sample_rate')} Hz, {st.get('channels')} kanal. "
    return s.strip()


def _bicim(p: dict, zorunlu=True):
    b = str(p.get("bicim") or "").strip().lower().lstrip(".")
    if b == "mpeg4":
        b = "mp4"
    if b not in _VIDEO | _SES | {"gif"}:
        raise _Hata("Biçim mp4, mkv, webm, mov, avi, mp3, wav, flac, ogg, m4a ya da gif olmalı; işlem yapılmadı.")
    return b


def _crf(p: dict, vars_: int) -> int:
    v = p.get("kalite")
    if v in (None, ""):
        return vars_
    try:
        x = int(float(str(v).replace(",", ".")))
    except ValueError:
        raise _Hata("Kalite (crf) 18 ile 35 arasında bir sayı olmalı; işlem yapılmadı.")
    if not 18 <= x <= 35:
        raise _Hata("Kalite (crf) 18 ile 35 arasında olmalı; işlem yapılmadı.")
    return x


def _kodek_arg(b: str, crf: int, yuk=None):
    """Hedef biçime göre ffmpeg çıktı seçenekleri."""
    vf = []
    if yuk:
        vf = ["-vf", f"scale=-2:'min({yuk},ih)'"]
    if b in ("mp4", "mkv", "mov", "avi"):
        a = ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf), "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k"] + vf
        if b in ("mp4", "mov"):
            a += ["-movflags", "+faststart"]
        return a
    if b == "webm":
        return ["-c:v", "libvpx-vp9", "-crf", str(max(crf + 5, 30)), "-b:v", "0", "-row-mt", "1", "-c:a", "libopus", "-b:a", "96k"] + vf
    if b == "mp3":
        return ["-vn", "-c:a", "libmp3lame", "-q:a", "2"]
    if b == "wav":
        return ["-vn", "-c:a", "pcm_s16le"]
    if b == "flac":
        return ["-vn", "-c:a", "flac"]
    if b == "ogg":
        return ["-vn", "-c:a", "libvorbis", "-q:a", "5"]
    if b == "m4a":
        return ["-vn", "-c:a", "aac", "-b:a", "192k"]
    if b == "gif":
        return ["-an", "-vf", "fps=12,scale=480:-1:flags=lanczos,split[s0][s1];[s0]palettegen[p];[s1][p]paletteuse"]
    raise _Hata("Biçim desteklenmiyor.")


def _sonuc(kaynak: Path, hedef: Path, ne: str) -> str:
    return f"{kaynak.name} {ne}: {hedef.name} ({_boyut(kaynak.stat().st_size)} -> {_boyut(hedef.stat().st_size)}). Dosya: {hedef}. Kaynak değişmedi."


def _donustur(p: dict) -> str:
    y = _kaynak(p)
    b = _bicim(p)
    d = _probe(y)
    video_var = any(s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic") for s in d.get("streams", []))
    ses_var = any(s.get("codec_type") == "audio" for s in d.get("streams", []))
    if (b in _VIDEO or b == "gif") and not video_var:
        raise _Hata("Kaynakta video akışı yok; video biçimine çevrilemez. Ses biçimi seç; işlem yapılmadı.")
    if b in _SES and not ses_var:
        raise _Hata("Kaynakta ses akışı yok; işlem yapılmadı.")
    hedef = _cikti(p, y, "_cevrilmis", b)
    _calistir(([], str(y), _kodek_arg(b, _crf(p, 23))), hedef)
    return _sonuc(y, hedef, f"{b} biçimine çevrildi")


def _ses_cikar(p: dict) -> str:
    y = _kaynak(p)
    b = str(p.get("bicim") or "mp3").strip().lower().lstrip(".")
    if b not in _SES:
        raise _Hata("Ses biçimi mp3, wav, flac, m4a ya da ogg olmalı; işlem yapılmadı.")
    d = _probe(y)
    if not any(s.get("codec_type") == "audio" for s in d.get("streams", [])):
        raise _Hata("Kaynakta ses akışı yok; işlem yapılmadı.")
    hedef = _cikti(p, y, "_ses", b)
    _calistir(([], str(y), _kodek_arg(b, 23)), hedef)
    return _sonuc(y, hedef, f"içindeki ses {b} olarak çıkarıldı")


def _kirp(p: dict) -> str:
    y = _kaynak(p)
    bas = _zaman(p.get("baslangic"), "Başlangıç") or 0.0
    sure = _zaman(p.get("sure"), "Süre")
    bit = _zaman(p.get("bitis"), "Bitiş")
    if sure is None and bit is None:
        raise _Hata("Süre ya da bitiş zamanı gerekli; işlem yapılmadı.")
    if sure is None:
        sure = bit - bas
    if sure <= 0:
        raise _Hata("Bitiş başlangıçtan sonra olmalı, süre sıfırdan büyük olmalı; işlem yapılmadı.")
    d = _probe(y)
    toplam = float(d.get("format", {}).get("duration") or 0)
    if toplam and bas >= toplam:
        raise _Hata(f"Başlangıç ({_fk(bas)} sn) dosya süresinden ({_fk(toplam)} sn) sonra; işlem yapılmadı.")
    uz = y.suffix.lstrip(".").lower() or "mp4"
    hedef = _cikti(p, y, "_kesit", uz)
    hizli = _bool(p.get("hizli"), True)
    if hizli:
        ar = (["-ss", _fmt(bas)], str(y), ["-t", _fmt(sure), "-c", "copy", "-avoid_negative_ts", "make_zero"])
    else:
        b = uz if uz in (_VIDEO | _SES) else "mp4"
        ar = (["-ss", _fmt(bas)], str(y), ["-t", _fmt(sure)] + _kodek_arg(b, 23))
    _calistir(ar, hedef)
    return _sonuc(y, hedef, f"{_fk(bas)}. saniyeden {_fk(sure)} saniye kesildi" + (" (hızlı, anahtar kareye kayma olabilir)" if hizli else " (kare hassasiyetli)"))


def _kucult(p: dict) -> str:
    y = _kaynak(p)
    crf = _crf(p, 28)
    yuk = None
    if p.get("en_fazla_yukseklik") not in (None, ""):
        try:
            yuk = int(float(str(p["en_fazla_yukseklik"]).replace(",", ".")))
        except ValueError:
            raise _Hata("En fazla yükseklik geçerli bir sayı olmalı; işlem yapılmadı.")
        if not 120 <= yuk <= 4320:
            raise _Hata("En fazla yükseklik 120 ile 4320 arasında olmalı; işlem yapılmadı.")
    d = _probe(y)
    if not any(s.get("codec_type") == "video" for s in d.get("streams", [])):
        raise _Hata("Kaynakta video akışı yok; küçültülemez; işlem yapılmadı.")
    hedef = _cikti(p, y, "_kucuk", "mp4")
    _calistir(([], str(y), _kodek_arg("mp4", crf, yuk)), hedef)
    return _sonuc(y, hedef, f"H.264 ile küçültüldü (crf {crf}" + (f", en çok {yuk} piksel yükseklik" if yuk else "") + ")")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"bilgi": _bilgi, "donustur": _donustur, "kirp": _kirp, "ses_cikar": _ses_cikar, "kucult": _kucult, "kontrol": _kontrol}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: bilgi, donustur, kirp, ses_cikar, kucult, kontrol."
        return fn(p)
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "İşlem zaman aşımına uğradı."
    except OSError as exc:
        return f"Dosya işlemi tamamlanamadı: {type(exc).__name__}."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
