"""Mekanik tesisat ve elektrik metrajı: açık AutoCAD çiziminden (COM, salt okuma) ya da ASCII DXF dosyasından.

Katman ve blok adlarını kurallarla sınıflar (ısıtma, temiz su, pis su, yangın, doğalgaz, havalandırma; aydınlatma, priz,
kablo, tava, pano...), boruyu çapa, kabloyu kesite göre ayırır, polyline köşelerinden tahmini dirsek sayar, blokları adet sayar
ve sonucu Excel'de açılan CSV olarak kaydeder. Çizime hiçbir şey yazmaz. Kurallar kullanıcının katman adlarına göre eklenebilir.
Metraj ön hesaptır; ihale metrajı CAD'de doğrulanmalıdır.
"""

from __future__ import annotations

import csv
import json
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path

try:
    from jarvis.paths import DATA_DIR
except Exception:
    DATA_DIR = Path(os.path.expanduser("~")) / ".jarvis_veri"

PLUGIN = {
    "name": "tesisat_elektrik_metraj",
    "description": (
        "AutoCAD çiziminden mekanik tesisat ve elektrik metrajı çıkarır (çizime yazmaz, yalnız okur). Kaynak: açık AutoCAD (kaynak=autocad) ya da ASCII DXF dosyası (dosya_yolu). "
        "islem=metraj: katman/blok adlarına göre sınıflar; boruyu çapa (DN32, Ø20, 1/2\"), kabloyu kesite (3x2,5), tavayı genişliğe göre ayırır; boruda tahmini dirsek sayar; blokları (vana, armatür, priz, pano...) adet sayar; "
        "sonucu özetler ve CSV dosyası olarak kaydeder (Excel'de açılır). disiplin=mekanik, elektrik ya da hepsi. fire_yuzde verilirse uzunluklara fire eklenir. "
        "islem=katmanlar: katmanları, eleman sayılarını ve hangi kalemde sayıldıklarını gösterir (sınıflanamayanları da; metrajdan önce bununla kontrol et). "
        "islem=kurallar: geçerli sınıflama kuralları. islem=kural_ekle: kullanıcının katman adına göre yeni kural (anahtar, disiplin, kalem, olcu=uzunluk/adet, cap=boru/kablo/tava/kanal). islem=kural_sifirla: kullanıcı kurallarını sil (onay penceresiyle). "
        "Uzunluk birimi çizimden okunur (INSUNITS); bilinmiyorsa birim_carpan ver (mm için 0,001, cm için 0,01). Çap ya da kesit katman/blok adında yazmıyorsa 'çap belirtilmemiş' satırında toplanır. "
        "Sınırlar: bloğun içindeki geometri açılmaz, ayrı LINE'ların birleşim köşeleri dirsek sayılmaz, çizimdeki yazılardan çap okunmaz, ikili DXF ve DWG doğrudan okunmaz (DWG için AutoCAD açık olmalı). "
        "Örnekler: 'açık çizimin tesisat metrajını çıkar', 'elektrik metrajı yap', 'bu DXF'teki kablo uzunlukları'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["metraj", "katmanlar", "kurallar", "kural_ekle", "kural_sifirla"], "description": "Yapılacak iş."},
            "kaynak": {"type": "string", "enum": ["autocad", "dxf"], "description": "Veri kaynağı. dosya_yolu verilmişse dxf, yoksa autocad."},
            "dosya_yolu": {"type": "string", "description": "ASCII .dxf dosyasının yolu."},
            "disiplin": {"type": "string", "enum": ["mekanik", "elektrik", "hepsi"], "description": "Hangi disiplin (metraj, kurallar). Varsayılan hepsi; kural_ekle'de zorunlu."},
            "birim_carpan": {"type": "number", "description": "Çizim biriminden metreye çarpan (mm: 0,001; cm: 0,01; m: 1). Çizimde birim yoksa gerekir."},
            "fire_yuzde": {"type": "number", "description": "Uzunluklara eklenecek fire yüzdesi (0-30). Varsayılan 0."},
            "tarama_siniri": {"type": "integer", "description": "AutoCAD'den en çok kaç varlık okunsun (1000-100000). Varsayılan 30000."},
            "anahtar": {"type": "string", "description": "kural_ekle: katman/blok adında aranacak sözcükler, virgülle ayrılmış (örn. 'gaz hatti, dogalgaz')."},
            "kalem": {"type": "string", "description": "kural_ekle: metrajda görünecek ad (örn. 'Doğalgaz borusu')."},
            "olcu": {"type": "string", "enum": ["uzunluk", "adet"], "description": "kural_ekle: uzunluk (çizgi/polyline) ya da adet (blok)."},
            "cap": {"type": "string", "enum": ["boru", "kablo", "tava", "kanal", "yok"], "description": "kural_ekle: çap/kesit türü. Varsayılan yok."},
            "dirsek": {"type": "boolean", "description": "kural_ekle: polyline köşelerinden tahmini dirsek sayılsın mı (boru için)."},
        },
        "required": ["islem"],
    },
}

KLASOR = DATA_DIR / "cad"
KURAL_DOSYASI = KLASOR / "metraj_kurallari.json"
CIKTI = DATA_DIR / "metraj"
MAX_BAYT = 80 * 1024 * 1024
_TR_KUCUK = str.maketrans({"I": "ı", "İ": "i"})
_TR_SADE = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_INSUNITS = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0, 7: 1000.0, 10: 0.9144, 14: 0.1}


def K(disiplin, kalem, anahtar, olcu="uzunluk", cap="yok", dirsek=False):
    return {"disiplin": disiplin, "kalem": kalem, "anahtar": anahtar, "olcu": olcu, "cap": cap, "dirsek": dirsek}


# Sıra önemlidir: özel olan önce. Katman adları projeden projeye değişir; bunlar yaygın Türkçe adlandırmalara göre başlangıç kurallarıdır.
VARSAYILAN_KURALLAR = [
    K("mekanik", "Pis su borusu", ["pis su", "atik su", "atik", "kanalizasyon", "pissu"], cap="boru", dirsek=True),
    K("mekanik", "Yağmur suyu borusu", ["yagmur", "yagmur suyu"], cap="boru", dirsek=True),
    K("mekanik", "Yangın tesisatı borusu", ["yangin", "sprinkler", "sprink", "hidrant", "itfaiye"], cap="boru", dirsek=True),
    K("mekanik", "Doğalgaz borusu", ["dogalgaz", "dogal gaz", "gaz hatti", "gaz$"], cap="boru", dirsek=True),
    K("mekanik", "Sıcak su borusu", ["sicak su", "sicak kullanma", "sirkulasyon"], cap="boru", dirsek=True),
    K("mekanik", "Temiz su borusu", ["temiz su", "soguk su", "kullanma suyu", "sebeke", "temizsu"], cap="boru", dirsek=True),
    K("mekanik", "Isıtma borusu", ["isitma", "kalorifer", "radyator hatti", "gidis", "donus", "kolektor"], cap="boru", dirsek=True),
    K("mekanik", "Soğutma borusu", ["sogutma", "chiller", "fancoil", "fan coil"], cap="boru", dirsek=True),
    K("mekanik", "Havalandırma kanalı", ["havalandirma", "klima kanal", "hava kanal", "egzoz", "besleme havasi", "davlumbaz"], cap="kanal"),
    K("mekanik", "Radyatör", ["radyator", "panel radyator", "havlupan"], olcu="adet"),
    K("mekanik", "Vana / armatür", ["vana", "klape", "damper", "sibop", "filtre", "sayac", "pompa", "kazan", "boyler", "eşanjor", "esanjor", "hidrofor"], olcu="adet"),
    K("mekanik", "Sıhhi cihaz", ["klozet", "lavabo", "eviye", "dus$", "batarya", "rogar", "yer sifon", "pisuar", "musluk"], olcu="adet"),
    K("mekanik", "Sprinkler başlığı", ["sprink basligi", "spr bas", "yangin basligi"], olcu="adet"),
    K("mekanik", "Menfez / difüzör", ["menfez", "difuzor", "anemostat", "fancoil unitesi"], olcu="adet"),
    K("elektrik", "Kablo tavası", ["kablo tavasi", "tava$", "kablo kanali", "busbar"], cap="tava"),
    K("elektrik", "Topraklama hattı", ["topraklama", "paratoner", "yildirim"], cap="kablo"),
    K("elektrik", "Zayıf akım hattı", ["zayif akim", "data", "telefon", "cctv", "yangin alarm hatti", "anons", "bina otomasyon"], cap="kablo"),
    K("elektrik", "Aydınlatma hattı", ["aydinlatma hatti", "aydinlatma kablo", "aydinlatma tesisati"], cap="kablo"),
    K("elektrik", "Güç / kuvvet hattı", ["priz hatti", "kuvvet", "guc hatti", "besleme kablo", "kablo", "hat$", "nym", "nyy"], cap="kablo"),
    K("elektrik", "Armatür", ["armatur", "aydinlatma", "spot", "led panel", "floresan", "avize", "led$"], olcu="adet"),
    K("elektrik", "Priz", ["priz", "topraklı priz", "prizli"], olcu="adet"),
    K("elektrik", "Anahtar / buton", ["anahtar", "buton", "dimmer", "komutator", "vavien"], olcu="adet"),
    K("elektrik", "Pano", ["pano", "dagitim", "sigorta", "sayac panosu"], olcu="adet"),
    K("elektrik", "Dedektör / alarm", ["dedektor", "alarm", "siren", "yangin ihbar", "duman"], olcu="adet"),
    K("elektrik", "Data / telefon prizi", ["data prizi", "telefon prizi", "rj45", "tv prizi", "uydu"], olcu="adet"),
    K("elektrik", "Acil aydınlatma", ["acil$", "exit", "cikis levha", "yonlendirme"], olcu="adet"),
]


# ---- yardımcılar --------------------------------------------------------------------------------
class _Hata(Exception):
    pass


def fold(t: str) -> str:
    x = (t or "").translate(_TR_KUCUK).lower().translate(_TR_SADE)
    return re.sub(r"[^a-z0-9]+", " ", x).strip()


def _fm(x: float, nd: int = 1) -> str:
    return f"{x:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def _atomik(yol: Path, metin: str) -> None:
    yol.parent.mkdir(parents=True, exist_ok=True)
    g = yol.with_name(yol.name + ".tmp")
    g.write_text(metin, "utf-8", newline="\n")
    os.replace(g, yol)


def _onay(baslik: str, metin: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        import ctypes

        return ctypes.windll.user32.MessageBoxW(None, str(metin)[:1500], str(baslik)[:100], 0x04 | 0x30 | 0x40000) == 6
    except Exception:
        return False


def kurallari_yukle() -> list[dict]:
    """Kullanıcı kuralları varsayılanların önüne gelir. Bozuk kural atlanır."""
    kul: list[dict] = []
    try:
        d = json.loads(KURAL_DOSYASI.read_text("utf-8"))
        for r in d.get("kurallar", []) if isinstance(d, dict) else []:
            if isinstance(r, dict) and r.get("disiplin") in ("mekanik", "elektrik") and r.get("kalem") and isinstance(r.get("anahtar"), list) and r["anahtar"]:
                kul.append(K(r["disiplin"], str(r["kalem"])[:60], [kw(a) for a in r["anahtar"] if kw(a)][:20],
                             r.get("olcu") if r.get("olcu") in ("uzunluk", "adet") else "uzunluk",
                             r.get("cap") if r.get("cap") in ("boru", "kablo", "tava", "kanal", "yok") else "yok", bool(r.get("dirsek"))))
    except (OSError, ValueError):
        pass
    return kul + [dict(r, anahtar=[kw(a) for a in r["anahtar"]]) for r in VARSAYILAN_KURALLAR]


def kw(a: str) -> str:
    """Anahtar sözcüğü katlar. Sonu '$' ise yalnız tam sözcük eşleşir (örn. 'tava$' TAVAN'ı yakalamaz)."""
    f = fold(str(a).rstrip("$"))
    return f + "$" if f and str(a).endswith("$") else f


def _anahtar_var(metin: str, jetonlar: list[str], kelime: str) -> bool:
    if not kelime:
        return False
    if kelime.endswith("$"):
        return kelime[:-1] in jetonlar
    if " " in kelime:
        return f" {kelime} " in f" {metin} "
    return any(j.startswith(kelime) for j in jetonlar)


def siniflandir(katman: str, blok: str, olcu: str, kurallar: list[dict]) -> dict | None:
    """Katman (ve blok) adına göre ilk eşleşen kuralı verir. olcu: 'uzunluk' | 'adet' (blok)."""
    metin = fold(f"{katman} {blok}")
    jet = metin.split()
    for r in kurallar:
        if r["olcu"] != olcu:
            continue
        if any(_anahtar_var(metin, jet, a) for a in r["anahtar"]):
            return r
    return None


_INC = {"1/4": 8, "3/8": 10, "1/2": 15, "3/4": 20, "1": 25, "1 1/4": 32, "1 1/2": 40, "2": 50, "2 1/2": 65, "3": 80, "4": 100, "5": 125, "6": 150}


def cap_oku(metin: str, tur: str) -> str:
    """Katman/blok adından çap, kesit ya da genişlik. Bulunamazsa ''."""
    t = (metin or "").upper().replace(",", ".")
    if tur == "boru":
        m = re.search(r"DN\s*[-_]?\s*(\d{2,3})", t) or re.search(r"[ØΦ∅]\s*(\d{1,3})", t)
        if m:
            return f"DN{m.group(1)}" if "DN" in m.group(0) else f"Ø{m.group(1)}"
        m = re.search(r"(\d)\s*[-_ ]?\s*(\d)\s*/\s*(\d)\s*[\"”']?", t)  # 1 1/2
        if m:
            f = f"{m.group(2)}/{m.group(3)}"
            k = f"{m.group(1)} {f}"
            return f"{k}\" (DN{_INC[k]})" if k in _INC else ""
        m = re.search(r"(?<!\d)(\d)\s*/\s*(\d)\s*[\"”']?", t)
        if m:
            k = f"{m.group(1)}/{m.group(2)}"
            return f"{k}\" (DN{_INC[k]})" if k in _INC else ""
        m = re.search(r"(?<!\d)(\d{1,2})\s*[\"”]", t)
        if m and m.group(1) in _INC:
            return f"{m.group(1)}\" (DN{_INC[m.group(1)]})"
        m = re.search(r"(?<![\d.])(\d{2,3})\s*MM", t)
        if m:
            return f"{m.group(1)} mm"
        n = re.findall(r"(?<![\dX.])(\d{2,3})(?![\dX.])", t)
        if len(n) == 1:
            return f"{n[0]} mm"
        return ""
    if tur == "kablo":
        m = re.search(r"(\d{1,2})\s*[X*]\s*(\d{1,3}(?:\.\d)?)", t)
        if m:
            return f"{m.group(1)}x{m.group(2).replace('.', ',')}"
        return ""
    if tur in ("tava", "kanal"):
        m = re.search(r"(\d{2,4})\s*[X*]\s*(\d{2,4})", t)
        if m:
            return f"{m.group(1)}x{m.group(2)}"
        if tur == "tava":
            m = re.search(r"(?<![\d.])(\d{2,3})(?![\d.])", t)
            if m:
                return f"{m.group(1)} mm"
    return ""


def dirsek_say(noktalar: list) -> tuple[int, int]:
    """Polyline köşelerinden tahmini (90 derece, 45 derece) dirsek sayısı."""
    n90 = n45 = 0
    pts = [p for i, p in enumerate(noktalar) if i == 0 or math.dist(p[:2], noktalar[i - 1][:2]) > 1e-9]
    for i in range(1, len(pts) - 1):
        a = (pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1])
        b = (pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        na, nb = math.hypot(*a), math.hypot(*b)
        if na < 1e-9 or nb < 1e-9:
            continue
        c = max(-1.0, min(1.0, (a[0] * b[0] + a[1] * b[1]) / (na * nb)))
        sapma = math.degrees(math.acos(c))
        if sapma >= 67.5:
            n90 += 1
        elif sapma >= 20:
            n45 += 1
    return n90, n45


# ---- DXF okuma (ASCII, standart kütüphane) --------------------------------------------------------
def _dxf_metni(yol: str) -> str:
    f = Path(str(yol or "").strip())
    if not str(yol or "").strip():
        raise _Hata("dosya_yolu gerekli.")
    if not f.is_file():
        raise _Hata(f"Dosya bulunamadı: {f}.")
    if f.suffix.lower() == ".dwg":
        raise _Hata("DWG doğrudan okunamaz: AutoCAD'de aç ve kaynak=autocad kullan, ya da ASCII DXF olarak kaydet.")
    if f.stat().st_size > MAX_BAYT:
        raise _Hata("Dosya 80 MB'tan büyük.")
    ham = f.read_bytes()
    if ham[:18].startswith(b"AutoCAD Binary DXF"):
        raise _Hata("Bu ikili DXF; AutoCAD'de ASCII DXF olarak kaydet.")
    for kod in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return ham.decode(kod)
        except UnicodeDecodeError:
            continue
    raise _Hata("Dosya kodlaması çözülemedi.")


def _grup_cift(metin: str) -> list[tuple[int, str]]:
    s = metin.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out = []
    for i in range(0, len(s) - 1, 2):
        try:
            out.append((int(s[i].strip()), s[i + 1].strip()))
        except ValueError:
            raise _Hata(f"{i + 1}. satırda geçersiz grup kodu; dosya DXF olmayabilir.")
    return out


def _bolum(cift: list, ad: str) -> list:
    for i in range(len(cift) - 1):
        if cift[i] == (0, "SECTION") and cift[i + 1] == (2, ad):
            j = i + 2
            while j < len(cift) and cift[j] != (0, "ENDSEC"):
                j += 1
            return cift[i + 2:j]
    return []


def _kayitlar(cift: list) -> list[list]:
    out, cur = [], None
    for k, v in cift:
        if k == 0:
            if cur is not None:
                out.append(cur)
            cur = [(0, v.upper())]
        elif cur is not None:
            cur.append((k, v))
    if cur is not None:
        out.append(cur)
    return out


def _g(r, kod, vars=0.0):
    for k, v in r:
        if k == kod:
            try:
                return float(v)
            except ValueError:
                return vars
    return vars


def _gs(r, kod, vars=""):
    for k, v in r:
        if k == kod:
            return v
    return vars


def _poli_uzunluk(pts: list, kapali: bool) -> float:
    n = len(pts)
    uz = 0.0
    for i in range(n if kapali else n - 1):
        a, b = pts[i], pts[(i + 1) % n]
        c = math.hypot(b[0] - a[0], b[1] - a[1])
        bl = a[2] if len(a) > 2 else 0.0
        if abs(bl) > 1e-12 and c > 0:
            th = 4.0 * math.atan(bl)
            uz += c / (2.0 * abs(math.sin(th / 2.0))) * abs(th)
        else:
            uz += c
    return uz


def dxf_oku(metin: str) -> dict:
    """{'kayitlar': [...], 'insunits': int|None}. Kayıt: {tur, katman, uzunluk, noktalar, blok, adet, nitelik}."""
    cift = _grup_cift(metin)
    if not any(c == (0, "SECTION") for c in cift):
        raise _Hata("DXF bölümleri bulunamadı; dosya DXF olmayabilir.")
    ent = _bolum(cift, "ENTITIES")
    if not ent:
        raise _Hata("ENTITIES bölümü yok ya da boş; çizimde eleman yok.")
    ins = None
    h = _bolum(cift, "HEADER")
    for i, (k, v) in enumerate(h):
        if k == 9 and v == "$INSUNITS" and i + 1 < len(h):
            try:
                ins = int(h[i + 1][1])
            except ValueError:
                pass
    kay = _kayitlar(ent)
    out: list[dict] = []
    i = 0
    while i < len(kay):
        r = kay[i]
        t = r[0][1]
        kat = _gs(r, 8, "0")
        if t == "LINE":
            p1, p2 = (_g(r, 10), _g(r, 20)), (_g(r, 11), _g(r, 21))
            out.append({"tur": "cizgi", "katman": kat, "uzunluk": math.dist(p1, p2), "noktalar": [p1, p2]})
        elif t == "ARC":
            dt = (_g(r, 51) - _g(r, 50)) % 360.0
            out.append({"tur": "yay", "katman": kat, "uzunluk": _g(r, 40) * math.radians(dt if dt else 360.0), "noktalar": []})
        elif t == "LWPOLYLINE":
            pts: list = []
            for kod, v in r:
                if kod == 10:
                    pts.append([float(v), 0.0, 0.0])
                elif kod == 20 and pts:
                    pts[-1][1] = float(v)
                elif kod == 42 and pts:
                    pts[-1][2] = float(v)
            kap = int(_g(r, 70)) & 1 == 1
            nk = [tuple(p) for p in pts]
            out.append({"tur": "polyline", "katman": kat, "uzunluk": _poli_uzunluk(nk, kap), "noktalar": nk + ([nk[0]] if kap and nk else [])})
        elif t == "POLYLINE":
            fl = int(_g(r, 70))
            pts = []
            j = i + 1
            while j < len(kay) and kay[j][0][1] == "VERTEX":
                pts.append((_g(kay[j], 10), _g(kay[j], 20), _g(kay[j], 42)))
                j += 1
            if j < len(kay) and kay[j][0][1] == "SEQEND":
                j += 1
            if not fl & (16 | 64):
                kap = fl & 1 == 1
                out.append({"tur": "polyline", "katman": kat, "uzunluk": _poli_uzunluk(pts, kap), "noktalar": pts + ([pts[0]] if kap and pts else [])})
            i = j
            continue
        elif t == "INSERT":
            adet = max(1, int(_g(r, 70, 1))) * max(1, int(_g(r, 71, 1)))
            nit: list[str] = []
            j = i + 1
            if int(_g(r, 66)) == 1:
                while j < len(kay) and kay[j][0][1] == "ATTRIB":
                    nit.append(_gs(kay[j], 1))
                    j += 1
                if j < len(kay) and kay[j][0][1] == "SEQEND":
                    j += 1
            out.append({"tur": "blok", "katman": kat, "blok": _gs(r, 2, "?"), "adet": adet, "nitelik": " ".join(nit)})
            i = j
            continue
        i += 1
    return {"kayitlar": out, "insunits": ins}


# ---- AutoCAD (COM, salt okuma) --------------------------------------------------------------------
def _com_dene(fn, toplam: float = 20.0):
    import time

    bitis = time.time() + toplam
    while True:
        try:
            return fn()
        except Exception as exc:
            s = str(exc).lower()
            if ("rejected" in s or "busy" in s or "-2147418111" in s or "-2147417846" in s) and time.time() < bitis:
                time.sleep(0.4)
                continue
            raise


def _oku(fn, vars=None):
    try:
        return _com_dene(fn, 8.0)
    except Exception:
        return vars


def autocad_oku(sinir: int) -> dict:
    if sys.platform != "win32":
        raise _Hata("AutoCAD'e yalnızca Windows'ta bağlanılır; DXF dosyası ver.")
    try:
        import win32com.client
    except ImportError:
        raise _Hata("pywin32 kurulu olmalı (pip install pywin32); AutoCAD'e bağlanılamadı.")
    app = None
    for progid in ("AutoCAD.Application", "AutoCAD.Application.24", "AutoCAD.Application.25", "AutoCAD.Application.23"):
        try:
            app = _com_dene(lambda pid=progid: win32com.client.GetActiveObject(pid))
            break
        except Exception:
            continue
    if app is None:
        raise _Hata("AutoCAD çalışmıyor, yanıt vermiyor ya da COM arayüzü yok (AutoCAD LT'de yoktur). Bir çizim açıp tekrar iste.")
    doc = _oku(lambda: app.ActiveDocument)
    if doc is None:
        raise _Hata("AutoCAD açık ama açık çizim yok.")
    ms = _com_dene(lambda: doc.ModelSpace)
    toplam = _oku(lambda: int(ms.Count))
    if toplam is None:
        raise _Hata("Varlık sayısı okunamadı; AutoCAD meşgul olabilir (komut ya da pencere açıksa Esc'ye bas).")
    ins = _oku(lambda: int(doc.GetVariable("INSUNITS")))
    out: list[dict] = []
    okunan = min(toplam, sinir)
    for i in range(okunan):
        v = _oku(lambda i=i: ms.Item(i))
        if v is None:
            continue
        on = str(_oku(lambda: v.ObjectName, "") or "").lower()
        kat = str(_oku(lambda: v.Layer, "0") or "0")
        if "acdbline" in on:
            uz = _oku(lambda: float(v.Length), 0.0)
            a, b = _oku(lambda: tuple(v.StartPoint)), _oku(lambda: tuple(v.EndPoint))
            out.append({"tur": "cizgi", "katman": kat, "uzunluk": uz, "noktalar": [a[:2], b[:2]] if a and b else []})
        elif "polyline" in on:
            uz = _oku(lambda: float(v.Length), 0.0)
            kor = _oku(lambda: list(v.Coordinates), []) or []
            adim = 3 if ("3d" in on) else 2
            nk = [(kor[j], kor[j + 1]) for j in range(0, len(kor) - adim + 1, adim)]
            if _oku(lambda: bool(v.Closed), False) and nk:
                nk.append(nk[0])
            out.append({"tur": "polyline", "katman": kat, "uzunluk": uz, "noktalar": nk})
        elif "acdbarc" in on:
            out.append({"tur": "yay", "katman": kat, "uzunluk": _oku(lambda: float(v.ArcLength), 0.0), "noktalar": []})
        elif "blockreference" in on:
            ad = _oku(lambda: str(v.EffectiveName), None) or _oku(lambda: str(v.Name), "?")
            nit = ""
            if _oku(lambda: bool(v.HasAttributes), False):
                at = _oku(lambda: list(v.GetAttributes()), []) or []
                nit = " ".join(str(_oku(lambda a=a: a.TextString, "")) for a in at[:12])
            out.append({"tur": "blok", "katman": kat, "blok": ad, "adet": 1, "nitelik": nit})
    return {"kayitlar": out, "insunits": ins, "toplam": toplam, "okunan": okunan, "belge": str(_oku(lambda: doc.Name, "adsız"))}


# ---- hesap ----------------------------------------------------------------------------------------
def carpan_bul(ins, verilen) -> tuple[float | None, str]:
    if verilen is not None and verilen != "":
        try:
            c = float(verilen)
        except (TypeError, ValueError):
            raise _Hata("birim_carpan sayı olmalı.")
        if not 1e-6 <= c <= 1000:
            raise _Hata("birim_carpan 0,000001 ile 1000 arasında olmalı.")
        return c, "verilen çarpan"
    if ins in _INSUNITS:
        return _INSUNITS[ins], f"çizim birimi (INSUNITS={ins})"
    return None, ""


def hesapla(veri: dict, kurallar: list[dict], disiplin: str, carpan: float, fire: float) -> dict:
    grup: dict[tuple, dict] = {}
    sinifsiz: dict[tuple, dict] = {}
    for k in veri["kayitlar"]:
        blok = k.get("blok", "")
        olcu = "adet" if k["tur"] == "blok" else "uzunluk"
        r = siniflandir(k["katman"], blok, olcu, kurallar)
        if r is None and olcu == "adet":  # bloğun kendi adı eşleşmedi ama katmanı bir uzunluk kuralına uyuyorsa armatür/vana olarak say
            r2 = siniflandir(k["katman"], "", "uzunluk", kurallar)
            if r2 is not None:
                r = K(r2["disiplin"], "Blok (" + r2["kalem"].lower() + " katmanında)", [], "adet")
        if r is None:
            if olcu == "uzunluk" and k["uzunluk"] <= 0:
                continue
            s = sinifsiz.setdefault((k["katman"], olcu), {"say": 0, "uz": 0.0})
            s["say"] += k.get("adet", 1)
            s["uz"] += k.get("uzunluk", 0.0)
            continue
        if disiplin != "hepsi" and r["disiplin"] != disiplin:
            continue
        metin = f"{k['katman']} {blok} {k.get('nitelik', '')}"
        cap = cap_oku(metin, r["cap"]) if r["cap"] != "yok" else ""
        if r["cap"] != "yok" and not cap:
            cap = "çap/kesit belirtilmemiş"
        ac = blok if olcu == "adet" else ""
        g = grup.setdefault((r["disiplin"], r["kalem"], cap, ac), {"olcu": olcu, "uz": 0.0, "adet": 0, "n90": 0, "n45": 0, "katmanlar": set()})
        g["katmanlar"].add(k["katman"])
        if olcu == "adet":
            g["adet"] += k.get("adet", 1)
        else:
            g["uz"] += k["uzunluk"] * carpan
            if r.get("dirsek") and k["tur"] == "polyline":
                a, b = dirsek_say(k["noktalar"])
                g["n90"] += a
                g["n45"] += b
    return {"grup": grup, "sinifsiz": sinifsiz}


def satirlar(sonuc: dict, fire: float) -> list[dict]:
    out = []
    for (dis, kalem, cap, ac), g in sorted(sonuc["grup"].items(), key=lambda x: (x[0][0], x[0][1], x[0][2], x[0][3])):
        if g["olcu"] == "adet":
            out.append({"disiplin": dis, "kalem": kalem, "cap": cap, "aciklama": ac, "miktar": g["adet"], "birim": "adet", "katmanlar": ", ".join(sorted(g["katmanlar"]))})
        else:
            m = g["uz"] * (1 + fire / 100.0)
            out.append({"disiplin": dis, "kalem": kalem, "cap": cap, "aciklama": "", "miktar": round(m, 2), "birim": "m", "katmanlar": ", ".join(sorted(g["katmanlar"]))})
            if g["n90"] or g["n45"]:
                if g["n90"]:
                    out.append({"disiplin": dis, "kalem": kalem + " - dirsek 90° (tahmini)", "cap": cap, "aciklama": "", "miktar": g["n90"], "birim": "adet", "katmanlar": ", ".join(sorted(g["katmanlar"]))})
                if g["n45"]:
                    out.append({"disiplin": dis, "kalem": kalem + " - dirsek 45° (tahmini)", "cap": cap, "aciklama": "", "miktar": g["n45"], "birim": "adet", "katmanlar": ", ".join(sorted(g["katmanlar"]))})
    return out


def csv_yaz(satir: list[dict], ad: str) -> Path:
    CIKTI.mkdir(parents=True, exist_ok=True)
    guvenli = re.sub(r"[^A-Za-z0-9_-]+", "_", fold(ad).replace(" ", "_"))[:40] or "cizim"
    yol = CIKTI / f"metraj-{guvenli}-{datetime.now():%Y%m%d-%H%M%S}.csv"
    with yol.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["Disiplin", "Kalem", "Çap/Kesit", "Açıklama", "Miktar", "Birim", "Katmanlar", "Birim fiyat", "Tutar"])
        for s in satir:
            w.writerow([s["disiplin"], s["kalem"], s["cap"], s["aciklama"], str(s["miktar"]).replace(".", ","), s["birim"], s["katmanlar"], "", ""])
    return yol


# ---- işlemler -------------------------------------------------------------------------------------
def _veri(p: dict) -> tuple[dict, str]:
    kaynak = str(p.get("kaynak") or ("dxf" if p.get("dosya_yolu") else "autocad")).lower()
    if kaynak == "dxf":
        yol = str(p.get("dosya_yolu") or "")
        return dxf_oku(_dxf_metni(yol)), Path(yol).stem
    try:
        sinir = max(1000, min(int(p.get("tarama_siniri") or 30000), 100000))
    except (TypeError, ValueError):
        sinir = 30000
    v = autocad_oku(sinir)
    return v, Path(v.get("belge", "cizim")).stem


def _disiplin(p: dict) -> str:
    d = str(p.get("disiplin") or "hepsi").lower()
    if d not in ("mekanik", "elektrik", "hepsi"):
        raise _Hata("disiplin mekanik, elektrik ya da hepsi olmalı.")
    return d


def metraj(p: dict) -> str:
    dis = _disiplin(p)
    try:
        fire = float(p.get("fire_yuzde") or 0)
    except (TypeError, ValueError):
        raise _Hata("fire_yuzde sayı olmalı.")
    if not 0 <= fire <= 30:
        raise _Hata("fire_yuzde 0 ile 30 arasında olmalı.")
    veri, ad = _veri(p)
    carpan, kaynak_c = carpan_bul(veri.get("insunits"), p.get("birim_carpan"))
    if carpan is None:
        return ("Yapılamadı: çizimde birim bilgisi yok, metreye çeviremem. Çizim milimetre ise birim_carpan 0,001, santimetre ise 0,01, metre ise 1 ver. "
                "Hangisi olduğunu kullanıcıya sor, tahmin etme.")
    if not veri["kayitlar"]:
        return "Yapılamadı: çizimde okunabilen eleman yok."
    sonuc = hesapla(veri, kurallari_yukle(), dis, carpan, fire)
    sat = satirlar(sonuc, fire)
    uyari = []
    if "toplam" in veri and veri["okunan"] < veri["toplam"]:
        uyari.append(f"Çizimde {veri['toplam']} varlık var, yalnız ilk {veri['okunan']} okundu (tarama_siniri ile artırılabilir); metraj eksik.")
    sinifsiz = sorted(sonuc["sinifsiz"].items(), key=lambda x: -(x[1]["uz"] + x[1]["say"]))
    if sinifsiz:
        uyari.append("Sınıflanamayan katmanlar sayılmadı: " + ", ".join(f"{k[0]} ({'adet ' + str(v['say']) if k[1] == 'adet' else _fm(v['uz'] * carpan) + ' m'})" for k, v in sinifsiz[:6])
                     + (f" ve {len(sinifsiz) - 6} tane daha" if len(sinifsiz) > 6 else "") + ". Gerekirse kural_ekle ile tanıt.")
    if not sat:
        return "Tamamlandı: sınıflanan eleman bulunamadı. " + (" ".join(uyari) or "Katman adları tanınan anahtar sözcükler içermiyor; islem=katmanlar ile bak, kural_ekle ile tanıt.")
    belirsiz = [s for s in sat if "belirtilmemiş" in s["cap"]]
    if belirsiz:
        uyari.append("Bazı kalemlerde çap/kesit katman ya da blok adında yok (satırda 'belirtilmemiş' yazar); çizimdeki yazılardan okumuyorum.")
    yol = None
    try:
        yol = csv_yaz(sat, ad)
    except OSError as exc:
        uyari.append(f"CSV yazılamadı ({type(exc).__name__}).")
    gorunen = []
    for s in sat[:14]:
        c = f" {s['cap']}" if s["cap"] else ""
        a = f" ({s['aciklama']})" if s["aciklama"] else ""
        gorunen.append(f"{s['disiplin']}: {s['kalem']}{c}{a} {_fm(s['miktar']) if s['birim'] == 'm' else int(s['miktar'])} {s['birim']}")
    ek = f" ({len(sat) - 14} satır daha CSV'de)" if len(sat) > 14 else ""
    ust = f"Tamamlandı: '{ad}' metrajı ({kaynak_c}" + (f", %{_fm(fire, 0)} fire" if fire else "") + "): " + "; ".join(gorunen) + ek + "."
    if yol is not None:
        ust += f" CSV: {yol}."
    return ust + (" Uyarı: " + " ".join(uyari) if uyari else "") + " Ön metrajdır; kritik işte CAD'de doğrula."


def katmanlar(p: dict) -> str:
    veri, ad = _veri(p)
    carpan, _ = carpan_bul(veri.get("insunits"), p.get("birim_carpan"))
    kurallar = kurallari_yukle()
    kat: dict[str, dict] = {}
    for k in veri["kayitlar"]:
        d = kat.setdefault(k["katman"], {"uz": 0.0, "cizgi": 0, "blok": 0})
        if k["tur"] == "blok":
            d["blok"] += k.get("adet", 1)
        else:
            d["cizgi"] += 1
            d["uz"] += k["uzunluk"]
    if not kat:
        return "Çizimde okunabilen eleman yok."
    sat = []
    for ad_, d in sorted(kat.items(), key=lambda x: -(x[1]["uz"] + x[1]["blok"]))[:40]:
        r = siniflandir(ad_, "", "uzunluk" if d["cizgi"] else "adet", kurallar)
        et = f"{r['disiplin']}/{r['kalem']}" if r else "SINIFLANAMADI"
        uz = f", {_fm(d['uz'] * carpan)} m" if carpan and d["cizgi"] else ""
        sat.append(f"{ad_}: {d['cizgi']} çizgi{uz}, {d['blok']} blok → {et}")
    return f"Tamamlandı: '{ad}' katmanları ({len(kat)}): " + "; ".join(sat) + "."


def kurallar(p: dict) -> str:
    dis = _disiplin(p)
    sat = [f"[{r['disiplin']}] {r['kalem']} ({r['olcu']}): " + ", ".join(r["anahtar"][:6]) for r in kurallari_yukle() if dis in ("hepsi", r["disiplin"])]
    kul = KURAL_DOSYASI.exists()
    return f"{len(sat)} kural" + (" (başta kullanıcı kuralların)" if kul else "") + ": " + " | ".join(sat[:30]) + ("..." if len(sat) > 30 else "")


def kural_ekle(p: dict) -> str:
    dis = str(p.get("disiplin") or "").lower()
    if dis not in ("mekanik", "elektrik"):
        return "Yapılamadı: kural için disiplin mekanik ya da elektrik olmalı."
    kalem = re.sub(r"\s+", " ", str(p.get("kalem") or "")).strip()[:60]
    anahtar = [a.strip() for a in re.split(r"[,;]", str(p.get("anahtar") or "")) if kw(a)][:20]
    if not kalem or not anahtar:
        return "Yapılamadı: kural için kalem ve anahtar gerekli."
    olcu = str(p.get("olcu") or "uzunluk").lower()
    cap = str(p.get("cap") or "yok").lower()
    if olcu not in ("uzunluk", "adet") or cap not in ("boru", "kablo", "tava", "kanal", "yok"):
        return "Yapılamadı: olcu uzunluk/adet, cap boru/kablo/tava/kanal/yok olmalı."
    try:
        d = json.loads(KURAL_DOSYASI.read_text("utf-8"))
        liste = d["kurallar"] if isinstance(d, dict) and isinstance(d.get("kurallar"), list) else []
    except (OSError, ValueError):
        liste = []
    liste = [r for r in liste if not (isinstance(r, dict) and r.get("kalem") == kalem and r.get("disiplin") == dis)]
    liste.insert(0, {"disiplin": dis, "kalem": kalem, "anahtar": anahtar, "olcu": olcu, "cap": cap, "dirsek": bool(p.get("dirsek"))})
    _atomik(KURAL_DOSYASI, json.dumps({"kurallar": liste[:100]}, ensure_ascii=False, indent=1))
    return f"Tamamlandı: '{kalem}' kuralı eklendi ({', '.join(anahtar)} → {olcu}); kullanıcı kuralları varsayılanlardan önce çalışır."


def kural_sifirla(p: dict) -> str:
    if not KURAL_DOSYASI.exists():
        return "Kullanıcı kuralı yok; varsayılanlar geçerli."
    if not _onay("JARVIS metraj kuralları", "Kendi eklediğin metraj kuralları silinecek, varsayılan kurallara dönülecek. Onaylıyor musun?"):
        return "Yapılamadı: onay alınamadı (Windows onay penceresi yok ya da Hayır seçildi); hiçbir şey silinmedi."
    try:
        KURAL_DOSYASI.unlink()
    except OSError as exc:
        return f"Yapılamadı: kural dosyası silinemedi ({type(exc).__name__})."
    return "Tamamlandı: kullanıcı kuralları silindi, varsayılanlar geçerli."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "").strip().lower()
        tablo = {"metraj": metraj, "katmanlar": katmanlar, "kurallar": kurallar, "kural_ekle": kural_ekle, "kural_sifirla": kural_sifirla}
        if islem not in tablo:
            return "Yapılamadı: geçerli bir işlem belirtilmedi. İşlemler: " + ", ".join(tablo) + "."
        return tablo[islem](p)
    except _Hata as exc:
        return f"Yapılamadı: {exc}"
    except Exception as exc:
        return f"Yapılamadı: işlem tamamlanamadı ({type(exc).__name__})."
