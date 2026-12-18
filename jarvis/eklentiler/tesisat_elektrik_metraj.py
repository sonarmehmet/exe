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
import shutil as _sh
import subprocess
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
        "islem=malzeme_listesi: MEKANİK ODA için malzeme listesi (Excel .xlsx). Boru çapını katman adından, çizimdeki çap yazılarından (DN25, Ø20, 3/4\") ve aynı hat boyunca komşu parçalardan okur; her sistem ve çap için kaç metre boru olduğunu, tahmini fittings'i (dirsek 90/45, te, redüksiyon, çapraz) ve blokları (vana, pompa...) çıkarır. Blok adına güvenmez: boru üzerindeki blok o borunun çapını alır, sınıflanamayan bloklar 'Bloklar (kontrol)' sayfasında gösterilir. Kullanıcı AutoCAD'de mekanik odayı seçip istemelidir (yoksa tüm çizim); DXF için pencere verilebilir. "
        "islem=proje_listesi: KULLANICI PROJEYİ (zip, klasör ya da DXF) VERİNCE bunu kullan: dosya_yolu'ndaki tüm DXF'leri okur, sayfada plan+detay varsa yalnız planları sayar, her dosya için ayrıntılı Excel ve hepsini toplayan tek birleşik malzeme listesi (Excel) üretir. DWG için ODA File Converter, RAR/7z için 7-Zip kuruluysa kendisi çevirir/açar; yoksa DXF ya da zip iste. "
        "islem=bolgeler: aynı çizim sayfasındaki kat planlarını, kolon şemalarını ve detayları başlıklarından ayırıp listeler (bir sayfada hepsi bir arada olabilir; plan, şema ve detay üst üste sayılmasın diye malzeme_listesi'ne bolge ver). "
        "islem=katmanlar: katmanları, eleman sayılarını ve hangi kalemde sayıldıklarını gösterir (sınıflanamayanları da; metrajdan önce bununla kontrol et). "
        "islem=kurallar: geçerli sınıflama kuralları. islem=kural_ekle: kullanıcının katman adına göre yeni kural (anahtar, disiplin, kalem, olcu=uzunluk/adet, cap=boru/kablo/tava/kanal). islem=kural_sifirla: kullanıcı kurallarını sil (onay penceresiyle). "
        "Uzunluk birimi çizimden okunur (INSUNITS); bilinmiyorsa birim_carpan ver (mm için 0,001, cm için 0,01). Çap ya da kesit katman/blok adında yazmıyorsa 'çap belirtilmemiş' satırında toplanır. "
        "Sınırlar: bloğun içindeki geometri açılmaz, ayrı LINE'ların birleşim köşeleri dirsek sayılmaz, çizimdeki yazılardan çap okunmaz, ikili DXF ve DWG doğrudan okunmaz (DWG için AutoCAD açık olmalı). "
        "Örnekler: 'açık çizimin tesisat metrajını çıkar', 'elektrik metrajı yap', 'bu DXF'teki kablo uzunlukları'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["metraj", "malzeme_listesi", "proje_listesi", "bolgeler", "katmanlar", "kurallar", "kural_ekle", "kural_sifirla"], "description": "Yapılacak iş."},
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
            "bolge": {"type": "string", "description": "malzeme_listesi: aynı sayfadaki planlardan hangisi: 'planlar' (hepsi, kat kat döküm) ya da başlıktan bir parça ('zemin kat', 'bodrum'). bolgeler işlemi listeyi verir."},
            "varsayilan_cap": {"type": "string", "description": "malzeme_listesi: çizimde çapı yazılmamış hatlar için kabul edilen çap, 'sistem=çap; ...' (örn. 'sıcak=DN20; temiz=DN25'). Bu metreler Excel'de VARSAYILAN diye işaretlenir; kullanıcıdan almadan tahmin etme."},
            "boru_katmanlari": {"type": "string", "description": "malzeme_listesi: boru sayılacak katmanlar, virgülle (katman adı tanınmıyorsa)."},
            "sistem": {"type": "string", "description": "malzeme_listesi: boru_katmanlari için sistem adı (örn. 'Kazan dairesi borusu')."},
            "metin_mesafe_m": {"type": "number", "description": "malzeme_listesi: çap yazısı boruya en çok kaç metre uzaklıktan eşleşsin. Varsayılan 1,5."},
            "birlesme_toleransi_mm": {"type": "number", "description": "malzeme_listesi: uç uca değen parçalar kaç mm'ye kadar birleşik sayılsın. Varsayılan 20."},
            "cubuk_boyu_m": {"type": "number", "description": "malzeme_listesi: boru çubuk boyu metre (varsayılan 6; 0 = çubuk hesabı yok)."},
            "pencere": {"type": "string", "description": "malzeme_listesi: yalnız bu dikdörtgendeki elemanlar, 'x1,y1,x2,y2' (çizim birimi). AutoCAD'de önceden seçim yapılmışsa o seçim kullanılır."},
            "secim_kullan": {"type": "boolean", "description": "malzeme_listesi (AutoCAD): kullanıcının AutoCAD'de seçtiği alanı kullan (varsayılan evet)."},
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
    K("mekanik", "Menfez / difüzör (sembol çizgisi)", ["menfez", "difuzor", "anemostat", "swirl"], cap="yok"),  # çizgileri kanal/boru değil, sembol
    K("mekanik", "Gri su borusu", ["gri su", "gray$", "grey$", "gri$"], cap="boru", dirsek=True),
    K("mekanik", "VRF bakır boru (sıvı+gaz)", ["vrf bakir", "bakir boru", "refrigerant", "gaz sivi"], cap="boru", dirsek=True),
    K("mekanik", "Klima yoğuşma (drenaj) borusu", ["yogusma", "kondens", "drenaj boru"], cap="boru", dirsek=True),
    K("mekanik", "Yumuşak su borusu", ["yumusak su", "yumusaksu", "softener"], cap="boru", dirsek=True),
    K("mekanik", "Pex boru (döşeme/ısıtma)", ["pex"], cap="boru", dirsek=True),
    K("mekanik", "Güneş enerjisi borusu", ["gunes gidis", "gunes donus", "gunes kolektor hatti"], cap="boru", dirsek=True),
    K("mekanik", "Pis su borusu", ["waste$"], cap="boru", dirsek=True),
    K("mekanik", "Yangın tesisatı borusu", ["fire$", "fire pipe", "yangin dolabi kolon"], cap="boru", dirsek=True),
    K("mekanik", "Temiz su borusu", ["potable$", "water cold", "cold$"], cap="boru", dirsek=True),
    K("mekanik", "Sıcak su borusu", ["water hot", "hot$", "sirc$"], cap="boru", dirsek=True),
    K("mekanik", "Havalandırma kanalı", ["ufleme", "emme", "galvaniz kanal", "egzoz kanal", "taze hava kanal", "atik hava kanal"], cap="kanal"),
    K("mekanik", "Pis su borusu", ["pis su", "atik su", "atik", "kanalizasyon", "pissu", "kirli su", "kirlisu", "dwpipe", "pis$"], cap="boru", dirsek=True),
    K("mekanik", "Yağmur suyu borusu", ["yagmur", "yagmur suyu"], cap="boru", dirsek=True),
    K("mekanik", "Yangın tesisatı borusu", ["yangin", "sprinkler", "sprink", "hidrant", "itfaiye", "su alma agzi"], cap="boru", dirsek=True),
    K("mekanik", "Doğalgaz borusu", ["dogalgaz", "dogal gaz", "gaz hatti", "gaz$"], cap="boru", dirsek=True),
    K("mekanik", "Sıcak su borusu", ["sicak su", "sicaksu", "sicak kullanma", "sirkulasyon", "sicak$", "sirk$"], cap="boru", dirsek=True),
    K("mekanik", "Temiz su borusu", ["temiz su", "soguk su", "kullanma suyu", "sebeke", "temizsu", "soguksu", "soguk$", "temiz$"], cap="boru", dirsek=True),
    K("mekanik", "Isıtma borusu", ["isitma", "kalorifer", "radyator hatti", "gidis", "donus", "kolektor"], cap="boru", dirsek=True),
    K("mekanik", "Sulama borusu", ["sulama", "bahce sulama"], cap="boru", dirsek=True),
    K("mekanik", "Soğutma borusu", ["sogutma", "chiller", "fancoil", "fan coil"], cap="boru", dirsek=True),
    K("mekanik", "Boru (sistemi belirsiz)", ["boru$", "pipe$"], cap="boru", dirsek=True),
    K("mekanik", "Havalandırma kanalı", ["havalandirma", "klima kanal", "hava kanal", "egzoz", "besleme havasi", "davlumbaz"], cap="kanal"),
    K("mekanik", "Radyatör", ["radyator", "panel radyator", "havlupan"], olcu="adet"),
    K("mekanik", "Vana / armatür", ["vana", "klape", "damper", "sibop", "filtre", "sayac", "pompa", "kazan", "boyler", "eşanjor", "esanjor", "hidrofor"], olcu="adet"),
    K("mekanik", "Sıhhi cihaz", ["klozet", "lavabo", "eviye", "dus$", "batarya", "rogar", "yer sifon", "pisuar", "musluk"], olcu="adet"),
    K("mekanik", "Sprinkler başlığı", ["sprink basligi", "spr bas", "yangin basligi", "sprinkleri", "sprink pendant", "sprink upright"], olcu="adet"),
    K("mekanik", "VRF iç ünite", ["vrf ic unite", "spac indoor", "kaset tipi"], olcu="adet"),
    K("mekanik", "VRF joint (branşman)", ["vrf joint", "joint$"], olcu="adet"),
    K("mekanik", "Yangın dolabı", ["yangin dolabi", "fire hose"], olcu="adet"),
    K("mekanik", "Müdahale kapağı", ["mudahale kapagi"], olcu="adet"),
    K("mekanik", "Pislik tutucu", ["pislik tutucu"], olcu="adet"),
    K("mekanik", "Çekvalf", ["cekvana", "cek valf", "cekvalf", "geri tepme"], olcu="adet"),
    K("mekanik", "Bağlantı musluğu", ["ara musluk", "temiz su baglanti"], olcu="adet"),
    K("mekanik", "Güneş kolektörü", ["gunes kollektoru", "gunes panel", "gunes kolektoru"], olcu="adet"),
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


_INC = {"1/4": 8, "3/8": 10, "1/2": 15, "3/4": 20, "1": 25, "1 1/4": 32, "1 1/2": 40, "2": 50, "2 1/2": 65, "3": 80, "4": 100, "5": 125, "6": 150, "8": 200, "10": 250, "12": 300}


_VRF_INC = r"(\d\s+\d/\d|\d/\d|\d)\s*[\"”]"


def vrf_cift(metin: str) -> str:
    """'7,1 kW-3/8"-5/8"' -> '3/8"+5/8"' (bakır boru çifti: sıvı + gaz). Yoksa ''."""
    t = (metin or "").replace(",", ".")
    if not re.search(r"k\s*w", t, re.I):
        return ""
    m = re.findall(_VRF_INC, t)
    return f'{re.sub(chr(32)+"+", " ", m[-2])}"+{re.sub(chr(32)+"+", " ", m[-1])}"' if len(m) >= 2 else ""


def cap_oku(metin: str, tur: str, kesin: bool = False) -> str:
    """Katman/blok/yazıdan çap, kesit ya da genişlik. Bulunamazsa ''. kesin=True: yalnız DN, Ø, inç ya da mm işaretli değerler (çizimdeki serbest yazılar için; '101' oda numarası çap sayılmaz)."""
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
        n = [] if kesin else re.findall(r"(?<![\dX.])(\d{2,3})(?![\dX.])", t)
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


def yazi_temizle(t: str) -> str:
    """AutoCAD yazı kodlarını sadeleştirir: %%c -> Ø, \\P -> boşluk, {\\f...;} biçim kodları atılır."""
    t = str(t or "")
    t = re.sub(r"%%[cC]|\\U\+(?:00D8|2205|00F8)", "Ø", t)
    t = re.sub(r"%%[dD]", "°", t)
    t = re.sub(r"\\[Pp]", " ", t)
    t = re.sub(r"\\[A-Za-z][^;\\]*;", "", t)
    t = t.replace("{", "").replace("}", "").replace("\\~", " ")
    return re.sub(r"\s+", " ", t).strip()[:200]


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
            out.append({"tur": "yay", "katman": kat, "uzunluk": _g(r, 40) * math.radians(dt if dt else 360.0), "noktalar": [], "nokta": (_g(r, 10), _g(r, 20))})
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
        elif t in ("TEXT", "MTEXT"):
            ham = ("".join(v for k, v in r if k == 3) + _gs(r, 1)) if t == "MTEXT" else _gs(r, 1)
            out.append({"tur": "yazi", "katman": kat, "metin": yazi_temizle(ham), "nokta": (_g(r, 10), _g(r, 20))})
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
            out.append({"tur": "blok", "katman": kat, "blok": _gs(r, 2, "?"), "adet": adet, "nitelik": " ".join(nit), "nokta": (_g(r, 10), _g(r, 20))})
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


def _com_kayit(v) -> dict | None:
    on = str(_oku(lambda: v.ObjectName, "") or "").lower()
    kat = str(_oku(lambda: v.Layer, "0") or "0")
    if "acdbline" in on:
        uz = _oku(lambda: float(v.Length), 0.0)
        a, b = _oku(lambda: tuple(v.StartPoint)), _oku(lambda: tuple(v.EndPoint))
        return {"tur": "cizgi", "katman": kat, "uzunluk": uz, "noktalar": [a[:2], b[:2]] if a and b else []}
    if "polyline" in on:
        uz = _oku(lambda: float(v.Length), 0.0)
        kor = _oku(lambda: list(v.Coordinates), []) or []
        adim = 3 if ("3d" in on) else 2
        nk = [(kor[j], kor[j + 1]) for j in range(0, len(kor) - adim + 1, adim)]
        if _oku(lambda: bool(v.Closed), False) and nk:
            nk.append(nk[0])
        return {"tur": "polyline", "katman": kat, "uzunluk": uz, "noktalar": nk}
    if "acdbarc" in on:
        c = _oku(lambda: tuple(v.Center))
        return {"tur": "yay", "katman": kat, "uzunluk": _oku(lambda: float(v.ArcLength), 0.0), "noktalar": [], "nokta": tuple(c[:2]) if c else (0.0, 0.0)}
    if "acdbtext" in on or "acdbmtext" in on:
        ip = _oku(lambda: tuple(v.InsertionPoint))
        return {"tur": "yazi", "katman": kat, "metin": yazi_temizle(_oku(lambda: str(v.TextString), "")), "nokta": tuple(ip[:2]) if ip else (0.0, 0.0)}
    if "blockreference" in on:
        ad = _oku(lambda: str(v.EffectiveName), None) or _oku(lambda: str(v.Name), "?")
        nit = ""
        if _oku(lambda: bool(v.HasAttributes), False):
            at = _oku(lambda: list(v.GetAttributes()), []) or []
            nit = " ".join(str(_oku(lambda a=a: a.TextString, "")) for a in at[:12])
        ip = _oku(lambda: tuple(v.InsertionPoint))
        return {"tur": "blok", "katman": kat, "blok": ad, "adet": 1, "nitelik": nit, "nokta": tuple(ip[:2]) if ip else (0.0, 0.0)}
    return None


def autocad_oku(sinir: int, secim: bool = False) -> dict:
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
    kume = _com_dene(lambda: doc.ModelSpace)
    secildi = False
    if secim:  # kullanıcı AutoCAD'de mekanik odayı seçtiyse yalnız onu oku (salt okuma)
        ss = _oku(lambda: doc.PickfirstSelectionSet)
        if ss is not None and (_oku(lambda: int(ss.Count), 0) or 0) > 0:
            kume, secildi = ss, True
    toplam = _oku(lambda: int(kume.Count))
    if toplam is None:
        raise _Hata("Varlık sayısı okunamadı; AutoCAD meşgul olabilir (komut ya da pencere açıksa Esc'ye bas).")
    ins = _oku(lambda: int(doc.GetVariable("INSUNITS")))
    out: list[dict] = []
    okunan = min(toplam, sinir)
    for i in range(okunan):
        v = _oku(lambda i=i: kume.Item(i))
        if v is None:
            continue
        k = _com_kayit(v)
        if k is not None:
            out.append(k)
    return {"kayitlar": out, "insunits": ins, "toplam": toplam, "okunan": okunan, "belge": str(_oku(lambda: doc.Name, "adsız")), "secim": secildi}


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


_OLCEK = re.compile(r"[ÖO]L[ÇC]EK\s*[:=]?\s*1\s*/\s*(\d{2,4})", re.I)


def birim_kontrol(kayitlar: list[dict], carpan: float) -> tuple[float | None, str]:
    """Çizimin bildirdiği birim (INSUNITS) ile 'ÖLÇEK: 1/N' başlıklı paftaların aralığı çelişiyor mu bakar.
    Aynı ölçekli komşu başlıklar arası uzaklık ≈ bir pafta genişliği: kâğıt üstünde 0,25–1,35 m olmalı.
    Döndürür: (önerilen çarpan ya da None, açıklama). Yalnız kanıt varsa öneri verir."""
    gruplar: dict[int, list[tuple[float, float]]] = {}
    for k in kayitlar:
        if k["tur"] == "yazi":
            m = _OLCEK.search(k["metin"] or "")
            if m and k.get("nokta"):
                gruplar.setdefault(int(m.group(1)), []).append((k["nokta"][0], k["nokta"][1]))
    oneriler: list[tuple[float, float]] = []
    for n, pts in gruplar.items():
        if len(pts) < 2:
            continue
        d = min(math.dist(a, b) for i, a in enumerate(pts) for b in pts[i + 1:] if math.dist(a, b) > 1e-6) if len(pts) > 1 else 0
        if d:
            oneriler.append((n, d))
    if not oneriler:
        return None, ""
    n, d = min(oneriler, key=lambda x: x[1])
    kagit = d * carpan / n
    if 0.25 <= kagit <= 1.35:
        return None, ""
    uygun = [c for c in (0.001, 0.01, 1.0) if 0.25 <= d * c / n <= 1.35]
    if len(uygun) == 1:
        return uygun[0], f"Çizim birimi (INSUNITS) ile pafta aralığı çelişiyor: 1/{n} ölçekli paftalar {_fm(d, 0)} birim aralıklı; bu birimle kâğıt {_fm(kagit * 100, 0)} cm çıkıyor (olası değil)."
    return None, ""


_ANOT = re.compile(r"\b(capi|yazi|yazisi|etiket|text|olcu|kot)\b")


def anotasyon_katmani(katman: str) -> bool:
    """'Boru capi', 'Yazı' gibi katmanlar çap etiketi taşır; üzerindeki çizgiler boru değil, ok/çıkma çizgisidir."""
    return bool(_ANOT.search(fold(katman)))


def sembol_katmanlari(kayitlar: list[dict], carpan: float) -> set[str]:
    """Çok sayıda çok kısa çizgiden oluşan katmanlar (sprinkler sembolü gibi): boru değil, sembol."""
    import statistics
    uz: dict[str, list[float]] = {}
    for k in kayitlar:
        if k["tur"] in ("cizgi", "polyline") and k.get("uzunluk"):
            uz.setdefault(k["katman"], []).append(k["uzunluk"] * carpan)
    return {kt for kt, l in uz.items() if len(l) >= 20 and statistics.median(l) < 0.05}


_EBAT = re.compile(r"(?<![\d.])(\d{2,3})\s*[xX*]\s*(\d{2,3})(?![\d.])")


_SAYFA_ANAHTAR = (("sprink", "yangin"), ("fire", "yangin"), ("itfaiye", "yangin"), ("vrf", "vrf"), ("havalandirma", "havalandirma"), ("menfez", "havalandirma"),
                  ("klape", "havalandirma"), ("air handling", "havalandirma"), ("isitma", "isitma"), ("kazan", "isitma"), ("gunes", "isitma"))


def blok_tekrar_ayikla(kayit: list[dict], hedef: list[dict], carpan: float) -> tuple[list[dict], int]:
    """Aynı katın planı farklı paftalarda (sıhhi, yangın, VRF...) referans olarak tekrar çizilmiş olabilir: aynı katman+blok adı+kat içi konumdaki
    bloğu bir kez sayar; hangi paftada kalacağını katman adına göre seçer (sprinkler → yangın paftası, menfez → havalandırma...)."""
    if len(hedef) < 2:
        return kayit, 0
    bolge_of: dict[int, int] = {}
    for i, b in enumerate(hedef):
        bolge_of[i] = i
    kat = lambda ad: ad.split(" / ")[-1]
    gruplar: dict[tuple, list[tuple[int, int]]] = {}
    for ki, k in enumerate(kayit):
        if k["tur"] != "blok" or not k.get("nokta"):
            continue
        bi = bolge_idx(hedef, k["nokta"])
        if bi < 0:
            continue
        x0, y0 = hedef[bi]["pencere"][0], hedef[bi]["pencere"][1]
        anahtar = (fold(kat(hedef[bi]["ad"])), k["katman"], k["blok"], round((k["nokta"][0] - x0) * carpan * 50), round((k["nokta"][1] - y0) * carpan * 50))
        gruplar.setdefault(anahtar, []).append((ki, bi))
    sil: set[int] = set()
    for anahtar, uyeler in gruplar.items():
        sayfalar = {hedef[bi]["ad"].split(" / ")[0] for _, bi in uyeler}
        if len(sayfalar) < 2:
            continue
        f = fold(anahtar[1] + " " + anahtar[2])
        ist = next((v for a, v in _SAYFA_ANAHTAR if a in f), "")
        tercih = [u for u in uyeler if ist and ist in fold(hedef[u[1]]["ad"].split(" / ")[0])]
        tut = (tercih or uyeler)[0]
        sil |= {ki for ki, _ in uyeler if ki != tut[0]}
    return [k for ki, k in enumerate(kayit) if ki not in sil], len(sil)


def kanal_cikar(kayit: list[dict], kurallar: list[dict], carpan: float, mesafe: float) -> dict:
    """Havalandırma kanalı (çift çizgi): eksen uzunluğu ≈ kenar çizgileri toplamı / 2. Ebat, en yakın 'AxB' yazısından (cm kabul edilir).
    Döndürür {(sistem, ebat): {'kenar_m', 'n'}}."""
    yaz = []
    for k in kayit:
        if k["tur"] == "yazi" and k.get("nokta"):
            if re.search(r"m\s*[³3]|kw|[ØΦ]", k["metin"] or "", re.I):
                continue
            m = _EBAT.search(k["metin"] or "")
            if m and not re.search(r"(E|U|G)\.?[AM]\.?\s*:", k["metin"] or "", re.I):  # E.A.:60x60 gibi menfez boyunları kanal ebadı değil
                yaz.append((k["nokta"], f"{int(m.group(1))}x{int(m.group(2))}"))
    out: dict = {}
    for k in kayit:
        if k["tur"] in ("yazi", "blok") or not k.get("uzunluk"):
            continue
        r = siniflandir(k["katman"], "", "uzunluk", kurallar)
        if r is None or r["cap"] != "kanal" or r["disiplin"] != "mekanik":
            continue
        nk = k.get("noktalar") or []
        mid = ((nk[0][0] + nk[-1][0]) / 2, (nk[0][1] + nk[-1][1]) / 2) if nk else None
        ebat = "ebat belirtilmemiş"
        if mid and yaz:
            d, e = min((math.dist(mid, y[0][:2]), y[1]) for y in yaz)
            if d <= mesafe / carpan:
                ebat = e
        f = fold(k["katman"])
        sistem = "Üfleme kanalı" if "ufleme" in f else "Emme kanalı" if "emme" in f else "Egzoz kanalı" if "egzoz" in f else r["kalem"]
        g = out.setdefault((sistem, ebat), {"kenar_m": 0.0, "n": 0})
        g["kenar_m"] += k["uzunluk"] * carpan
        g["n"] += 1
    return out


def hesapla(veri: dict, kurallar: list[dict], disiplin: str, carpan: float, fire: float) -> dict:
    grup: dict[tuple, dict] = {}
    sinifsiz: dict[tuple, dict] = {}
    for k in veri["kayitlar"]:
        if k["tur"] == "yazi":
            continue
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


# ---- boru ağı, çap atama, fittings (malzeme listesi) ----------------------------------------------
def _nokta_dogru(p, a, b) -> tuple[float, float]:
    """(p noktasının a-b doğru parçasına uzaklığı, doğru üstündeki konum t 0..1)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n2 = dx * dx + dy * dy
    if n2 <= 1e-18:
        return math.dist(p, a), 0.0
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n2))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy)), t


def cap_norm(c: str) -> str:
    """Çapı tek yazıma getirir: '3/4" (DN20)' -> 'DN20'; boşsa ''. Ø ve mm değerleri olduğu gibi kalır."""
    m = re.search(r"DN\d+", c or "")
    return m.group(0) if m else (c or "")


def _supheli(sistem: str, cap: str) -> bool:
    """Alışılmadık sistem/çap eşleşmesi (çizimdeki yazı yanlış boruya bağlanmış olabilir)."""
    d = cap_deger(cap)
    if not d or cap == "çap belirtilmemiş":
        return False
    f = fold(sistem)
    if ("temiz su" in f or "sicak su" in f) and d >= 125:
        return True
    if "pis su" in f and d < 40:
        return True
    return False


def cap_deger(c: str) -> int:
    m = re.search(r"\d+", c or "")
    return int(m.group(0)) if m else 0


class Ag:
    """Boru parçalarını düğümlerle birleştirir. Birim: çizim birimi; tol de çizim biriminde."""

    def __init__(self, tol: float, hucre: float) -> None:
        self.tol = max(tol, 1e-9)
        self.xy: list[tuple[float, float]] = []
        self._h: dict[tuple[int, int], list[int]] = {}
        self.hucre = max(hucre, self.tol * 10)
        self.seg: list[dict] = []

    def dugum(self, p) -> int:
        p = (float(p[0]), float(p[1]))  # LWPOLYLINE noktalarında üçüncü değer bulge olabilir
        cx, cy = int(p[0] // self.tol), int(p[1] // self.tol)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for i in self._h.get((cx + dx, cy + dy), ()):
                    if math.dist(self.xy[i], p) <= self.tol:
                        return i
        self.xy.append((float(p[0]), float(p[1])))
        self._h.setdefault((cx, cy), []).append(len(self.xy) - 1)
        return len(self.xy) - 1

    def ekle(self, a, b, sistem: str, cap: str, kat: str) -> None:
        """Ham parça ekler (T bölme sonra yapılır)."""
        if math.dist(a[:2], b[:2]) < self.tol * 0.5:
            return
        self.seg.append({"a": self.dugum(a), "b": self.dugum(b), "sistem": sistem, "cap": cap, "kaynak": "katman" if cap else "", "kat": kat})

    def izgara(self, pay: float) -> tuple[dict, list[int]]:
        """Parçaları hücrelere dizer (her parça, sınır kutusunun pay kadar dışındaki hücrelere de yazılır). Çok hücreye yayılanlar 'uzun' listesine gider."""
        izg: dict[tuple[int, int], list[int]] = {}
        uzun: list[int] = []
        h = self.hucre
        for i, s in enumerate(self.seg):
            a, b = self.xy[s["a"]], self.xy[s["b"]]
            x0, x1 = sorted((a[0], b[0]))
            y0, y1 = sorted((a[1], b[1]))
            cx0, cx1, cy0, cy1 = int((x0 - pay) // h), int((x1 + pay) // h), int((y0 - pay) // h), int((y1 + pay) // h)
            if (cx1 - cx0 + 1) * (cy1 - cy0 + 1) > 2500:
                uzun.append(i)
                continue
            for cx in range(cx0, cx1 + 1):
                for cy in range(cy0, cy1 + 1):
                    izg.setdefault((cx, cy), []).append(i)
        return izg, uzun

    def t_bol(self) -> int:
        """Başka bir parçanın ortasına değen düğümlerde o parçayı böler (T bağlantılar). Bölünen yer sayısını döndürür."""
        izgara, uzun = self.izgara(self.tol)
        h = self.hucre
        bolumler: dict[int, list[tuple[float, int]]] = {}
        for nid, p in enumerate(self.xy):
            aday = set(izgara.get((int(p[0] // h), int(p[1] // h)), ())) | set(uzun)
            for i in aday:
                s = self.seg[i]
                if nid in (s["a"], s["b"]):
                    continue
                d, t = _nokta_dogru(p, self.xy[s["a"]], self.xy[s["b"]])
                if d <= self.tol and 0.0 < t < 1.0:
                    bolumler.setdefault(i, []).append((t, nid))
        if not bolumler:
            return 0
        yeni = []
        sayi = 0
        for i, s in enumerate(self.seg):
            if i not in bolumler:
                yeni.append(s)
                continue
            zincir = [s["a"]] + [n for _, n in sorted(set(bolumler[i]))] + [s["b"]]
            sayi += len(zincir) - 2
            for u, v in zip(zincir, zincir[1:]):
                if u != v:
                    yeni.append(dict(s, a=u, b=v))
        self.seg = yeni
        return sayi

    def uzunluk(self, s: dict) -> float:
        return math.dist(self.xy[s["a"]], self.xy[s["b"]])

    def komsu(self) -> dict[int, list[int]]:
        d: dict[int, list[int]] = {}
        for i, s in enumerate(self.seg):
            d.setdefault(s["a"], []).append(i)
            d.setdefault(s["b"], []).append(i)
        return d

    def yon(self, i: int, dugum: int) -> tuple[float, float]:
        s = self.seg[i]
        o = s["b"] if s["a"] == dugum else s["a"]
        p, q = self.xy[dugum], self.xy[o]
        n = math.dist(p, q) or 1.0
        return ((q[0] - p[0]) / n, (q[1] - p[1]) / n)


def _sapma(d1, d2) -> float:
    """İki yön (düğümden dışarı) arasında düz devamdan sapma, derece: 0 = düz, 90 = dik."""
    c = max(-1.0, min(1.0, d1[0] * d2[0] + d1[1] * d2[1]))
    return 180.0 - math.degrees(math.acos(c))


def yazi_sistemi(katman: str, metin: str, kurallar: list[dict]) -> str:
    """Çap yazısının hangi sisteme ait olduğuna dair ipucu ('' = belirsiz): yazının katmanı ya da metni ('PVC BORU Ø70' -> pis su)."""
    r = siniflandir(katman, "", "uzunluk", kurallar)
    if r is not None and r["disiplin"] == "mekanik" and r["cap"] == "boru" and r["kalem"] != "Boru (sistemi belirsiz)":
        return r["kalem"]
    f = fold(metin)
    if re.search(r"\bpvc\b|\bpis su\b|\batik\b|\bkanalizasyon\b", f):
        return "Pis su borusu"
    if re.search(r"\byagmur\b", f):
        return "Yağmur suyu borusu"
    if re.search(r"\byangin\b", f):
        return "Yangın tesisatı borusu"
    return ""


def _aile(sistem: str) -> str:
    """Aynı çap yazısı katmanını paylaşabilen sistemler (ev suyu: temiz, sıcak, sirkülasyon, yumuşak)."""
    f = fold(sistem)
    if any(x in f for x in ("temiz su", "sicak su", "yumusak su")):
        return "ev suyu"
    if "pis su" in f or "gri su" in f:
        return "atık su"
    return sistem


def yazidan_cap_ata(ag: Ag, yazilar: list[tuple], menzil: float) -> int:
    """Her çap yazısını YALNIZ en yakın (menzil içindeki) boru parçasına bağlar (kaynak='yazı'); öteki parçalar çapı komşudan alır.
    Yazı iki ayrı boru arasında kaldıysa (ikinci boru en yakının %30'u kadar yakınsa) sayılır ve döndürülür."""
    if not yazilar or not ag.seg:
        return 0
    izg, uzun = ag.izgara(menzil)
    h = ag.hucre
    en_iyi: dict[int, tuple[float, str]] = {}
    belirsiz = 0
    for yz in yazilar:
        p, cap = yz[0], yz[1]
        ipucu = yz[2] if len(yz) > 2 else ""
        aday = set(izg.get((int(p[0] // h), int(p[1] // h)), ())) | set(uzun)
        if ipucu:  # yazı bir sisteme aitse yalnız o sistemin borusuna bağlanır (pis su Ø100 yazısı yandaki temiz su borusunu etkilemesin)
            aday = {i for i in aday if _aile(ag.seg[i]["sistem"]) == _aile(ipucu)}
        olc = sorted((d, i) for i in aday for d in [_nokta_dogru(p, ag.xy[ag.seg[i]["a"]], ag.xy[ag.seg[i]["b"]])[0]] if d <= menzil)
        if not olc:
            continue
        d0, i0 = olc[0]
        dugumler = {ag.seg[i0]["a"], ag.seg[i0]["b"]}
        for d1, i1 in olc[1:]:
            if not dugumler & {ag.seg[i1]["a"], ag.seg[i1]["b"]} and d1 <= d0 * 1.3 + ag.tol:
                belirsiz += 1
                break
        if ag.seg[i0]["kaynak"] == "katman":
            continue  # katman adındaki çap yazıdan güçlüdür
        if i0 not in en_iyi or d0 < en_iyi[i0][0]:
            en_iyi[i0] = (d0, cap)
    for i, (_, cap) in en_iyi.items():
        ag.seg[i]["cap"], ag.seg[i]["kaynak"] = cap, "yazı"
    return belirsiz


def cap_yay(ag: Ag) -> None:
    """Bilinen çapı, çap değişmeyen bağlantılar üzerinden komşu parçalara yayar (dirsekte çap değişmez; T'de yalnız düz geçişte).
    Yayılanlar kaynak='komşu' olur."""
    kom = ag.komsu()
    degisti = True
    tur = 0
    while degisti and tur < 200:
        degisti = False
        tur += 1
        for nid, idler in kom.items():
            if len(idler) == 2:
                ciftler = [(idler[0], idler[1])]
            elif len(idler) in (3, 4):
                ciftler = []
                for x in range(len(idler)):
                    for y in range(x + 1, len(idler)):
                        if _sapma(ag.yon(idler[x], nid), ag.yon(idler[y], nid)) < 20.0:
                            ciftler.append((idler[x], idler[y]))
            else:
                continue
            for i, j in ciftler:
                si, sj = ag.seg[i], ag.seg[j]
                if si["cap"] and not sj["cap"]:
                    sj["cap"], sj["kaynak"], degisti = si["cap"], "komşu", True
                elif sj["cap"] and not si["cap"]:
                    si["cap"], si["kaynak"], degisti = sj["cap"], "komşu", True


def fitting_cikar(ag: Ag, bolge_fn=None, bolge_sonuc: dict | None = None) -> tuple[dict, int]:
    """Düğümlerden tahmini fittings: {(sistem, malzeme, çap): adet}, serbest uç sayısı. bolge_fn(xy)->ad ve bolge_sonuc verilirse
    {(bölge, sistem, malzeme, çap): adet} de doldurulur."""
    kom = ag.komsu()
    f: dict[tuple[str, str, str], int] = {}
    serbest = 0

    nid_ = [0]

    def ekle(sistem, ad, cap):
        c = cap or "çap belirtilmemiş"
        f[(sistem, ad, c)] = f.get((sistem, ad, c), 0) + 1
        if bolge_fn is not None and bolge_sonuc is not None:
            kk = (bolge_fn(ag.xy[nid_[0]]), sistem, ad, c)
            bolge_sonuc[kk] = bolge_sonuc.get(kk, 0) + 1

    for nid, idler in kom.items():
        nid_[0] = nid
        seg = [ag.seg[i] for i in idler]
        sistem = seg[0]["sistem"]
        caps = [x["cap"] for x in seg]
        bil = [c for c in caps if c]
        en_buyuk = max(bil, key=cap_deger) if bil else ""
        if len(idler) == 1:
            serbest += 1
        elif len(idler) == 2:
            sp = _sapma(ag.yon(idler[0], nid), ag.yon(idler[1], nid))
            if sp >= 67.5:
                ekle(sistem, "Dirsek 90°", en_buyuk)
            elif sp >= 20.0:
                ekle(sistem, "Dirsek 45°", en_buyuk)
            if caps[0] and caps[1] and caps[0] != caps[1]:
                a, b = sorted((caps[0], caps[1]), key=cap_deger, reverse=True)
                ekle(sistem, "Redüksiyon", f"{a} → {b}")
        elif len(idler) == 3:
            en = min(((_sapma(ag.yon(idler[x], nid), ag.yon(idler[y], nid)), x, y) for x in range(3) for y in range(x + 1, 3)))
            _, x, y = en
            k = ({0, 1, 2} - {x, y}).pop()
            ana = [c for c in (caps[x], caps[y]) if c]
            ana_c = max(ana, key=cap_deger) if ana else ""
            dal = caps[k]
            if ana_c and dal and ana_c != dal:
                ekle(sistem, "Te (redüksiyonlu)", f"{ana_c} x {dal}")
            else:
                ekle(sistem, "Te", ana_c or dal)
            if caps[x] and caps[y] and caps[x] != caps[y]:
                a, b = sorted((caps[x], caps[y]), key=cap_deger, reverse=True)
                ekle(sistem, "Redüksiyon", f"{a} → {b}")
        elif len(idler) == 4:
            ekle(sistem, "Çapraz bağlantı (4 yollu)", en_buyuk)
        else:
            ekle(sistem, f"Karma bağlantı ({len(idler)} yollu) - elle kontrol", en_buyuk)
    return f, serbest


# ---- Excel (.xlsx) yazıcı: yalnız standart kütüphane --------------------------------------------
def _xml(t) -> str:
    t = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(t))
    return t.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _sutun(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def xlsx_yaz(yol: Path, sayfalar: list[dict]) -> None:
    """sayfalar: [{'ad', 'basliklar', 'satirlar', 'genislik': [..], 'formul': {sutun_no: '=E{r}*H{r}'}}]. Sayılar sayı, '=' ile başlayanlar formül."""
    import zipfile

    ct = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>', '<Default Extension="xml" ContentType="application/xml"/>',
          '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
          '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>']
    wb = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>']
    rel = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    dosyalar: dict[str, str] = {}
    for n, sf in enumerate(sayfalar, 1):
        ct.append(f'<Override PartName="/xl/worksheets/sheet{n}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
        ad = re.sub(r"[\\/*?:\[\]]", " ", sf["ad"])[:31]
        wb.append(f'<sheet name="{_xml(ad)}" sheetId="{n}" r:id="rId{n}"/>')
        rel.append(f'<Relationship Id="rId{n}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{n}.xml"/>')
        x = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>', '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
             '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>']
        if sf.get("genislik"):
            x.append("<cols>" + "".join(f'<col min="{i + 1}" max="{i + 1}" width="{w}" customWidth="1"/>' for i, w in enumerate(sf["genislik"])) + "</cols>")
        x.append("<sheetData>")
        x.append('<row r="1">' + "".join(f'<c r="{_sutun(i)}1" t="inlineStr" s="1"><is><t>{_xml(b)}</t></is></c>' for i, b in enumerate(sf["basliklar"])) + "</row>")
        for r, satir in enumerate(sf["satirlar"], 2):
            hucre = []
            for i, v in enumerate(satir):
                ref = f"{_sutun(i)}{r}"
                if isinstance(v, str) and v.startswith("="):
                    hucre.append(f'<c r="{ref}" s="2"><f>{_xml(v[1:].replace("{r}", str(r)))}</f></c>')
                elif isinstance(v, bool) or v is None or v == "":
                    continue
                elif isinstance(v, (int, float)):
                    hucre.append(f'<c r="{ref}" s="{2 if isinstance(v, float) else 0}"><v>{v}</v></c>')
                else:
                    hucre.append(f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">{_xml(v)}</t></is></c>')
            x.append(f'<row r="{r}">' + "".join(hucre) + "</row>")
        x.append("</sheetData></worksheet>")
        dosyalar[f"xl/worksheets/sheet{n}.xml"] = "".join(x)
    ct.append("</Types>")
    wb.append("</sheets></workbook>")
    rel.append(f'<Relationship Id="rId{len(sayfalar) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    stil = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00"/></numFmts>'
            '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
            '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
            '<fill><patternFill patternType="solid"><fgColor rgb="FFD9E2F3"/><bgColor indexed="64"/></patternFill></fill></fills>'
            '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
            '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
            '<cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
            '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
            '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs></styleSheet>')
    kok = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
           '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    yol.parent.mkdir(parents=True, exist_ok=True)
    gecici = yol.with_name(yol.name + ".tmp")
    with zipfile.ZipFile(gecici, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "".join(ct))
        z.writestr("_rels/.rels", kok)
        z.writestr("xl/workbook.xml", "".join(wb))
        z.writestr("xl/_rels/workbook.xml.rels", "".join(rel))
        z.writestr("xl/styles.xml", stil)
        for ad, ic in dosyalar.items():
            z.writestr(ad, ic)
    os.replace(gecici, yol)


def xlsx_dogrula(yol: Path, beklenen_satir: int) -> bool:
    """Yazılan dosyayı geri açıp ilk sayfadaki satır sayısını kontrol eder."""
    import zipfile

    try:
        with zipfile.ZipFile(yol) as z:
            if z.testzip() is not None:
                return False
            ic = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        return len(re.findall(r"<row ", ic)) == beklenen_satir + 1
    except Exception:
        return False


_BASLIK = re.compile(r"\b(KAT|CATI|BODRUM|ZEMIN|TAVAN|KOLON|SEMA|SEMASI|DETAY|DETAYI|DETAYLARI|KESIT|PLANI)\b")
_CERCEVE = re.compile(r"antet|cerceve|pafta|kroki|layout|defpoints|kenar")


def _baslik_turu(metin: str) -> str:
    f = fold(metin).upper()
    if len(metin) > 80 or not _BASLIK.search(f) or "PLANLARI" in f:
        return ""
    if re.search(r"\b(KOLON|SEMA|SEMASI)\b", f):
        return "kolon"
    if re.search(r"\b(DETAY|DETAYI|DETAYLARI|KESIT)\b", f):
        return "detay"
    return "plan" if re.search(r"\bPLANI\b", f) else ""


def _dikdortgenler(kayitlar: list[dict], carpan: float) -> list[tuple[float, float, float, float]]:
    """Herhangi bir katmandaki büyük (≥20×10 m) eksen hizalı kapalı dikdörtgenler (pafta/plan çerçevesi)."""
    out = set()
    for k in kayitlar:
        nk = k.get("noktalar") or []
        if k["tur"] != "polyline" or not 4 <= len(nk) <= 6 or math.dist(nk[0][:2], nk[-1][:2]) > 1e-6:
            continue
        xs, ys = [q[0] for q in nk], [q[1] for q in nk]
        x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
        if (x1 - x0) * carpan < 20 or (y1 - y0) * carpan < 10:
            continue
        if all(abs(q[0] - x0) < 1e-6 or abs(q[0] - x1) < 1e-6 for q in nk) and all(abs(q[1] - y0) < 1e-6 or abs(q[1] - y1) < 1e-6 for q in nk):
            out.add((round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)))
    return sorted(out)


def _plan_cerceveleri(kayitlar: list[dict], carpan: float) -> list[dict]:
    """Her plan başlığı kendi dikdörtgen çerçevesinin içindeyse (tam bir plan çerçevesi) bölgeleri doğrudan çerçevelerden kurar.
    Aynı dosyada birden çok pafta (sıhhi, ısıtma, havalandırma...) üst üste dizilmişse bölge adına paftanın adı eklenir.
    En az 2 plan çerçevesi bulunamazsa [] döner (ızgara yöntemi kullanılır)."""
    rects = _dikdortgenler(kayitlar, carpan)
    if len(rects) < 3:
        return []
    basl = [(k["nokta"], k["metin"], _baslik_turu(k["metin"])) for k in kayitlar if k["tur"] == "yazi" and k.get("nokta")]
    plan_b = [b for b in basl if b[2] == "plan"]
    alan = lambda r: (r[2] - r[0]) * (r[3] - r[1])
    iceri = lambda r, q: r[0] <= q[0] <= r[2] and r[1] <= q[1] <= r[3]
    planlar = []
    for r in rects:
        ic = [b for b in plan_b if iceri(r, b[0])]
        if len(ic) == 1 and not any(o != r and iceri(r, ((o[0] + o[2]) / 2, (o[1] + o[3]) / 2)) and alan(o) < alan(r) and any(iceri(o, b[0]) for b in ic) for o in rects):
            planlar.append((r, ic[0]))
    if len(planlar) < 2:
        return []
    sayfa_ad = re.compile(r"TESISATI\b|PROJESI\b|INSTALASYONU\b")
    sayfa_yok = re.compile(r"MUELLIF|ADI SOYADI|PROJE ADI|KULLAN|SEMBOL|CIHAZ")
    out = []
    for r, (nk, metin, tur) in planlar:
        dis = [o for o in rects if o != r and o[0] <= r[0] and o[1] <= r[1] and o[2] >= r[2] and o[3] >= r[3] and alan(o) > alan(r)]
        ad = re.sub(r"\s*[-–]?\s*[ÖO]L[ÇC]EK.*$", "", metin, flags=re.I).strip()
        if dis:
            o = min(dis, key=alan)
            adaylar = [k for k in kayitlar if k["tur"] == "yazi" and k.get("nokta") and iceri(o, k["nokta"]) and not iceri(r, k["nokta"])
                       and len(k["metin"]) < 60 and _CERCEVE.search(fold(k["katman"])) and sayfa_ad.search(fold(k["metin"]).upper()) and not sayfa_yok.search(fold(k["metin"]).upper())]
            if adaylar:
                a = min(adaylar, key=lambda k: abs(k["nokta"][1] - (r[1] + r[3]) / 2))
                ad = f"{a['metin'].strip()} / {ad}"
        out.append({"ad": ad, "tur": "plan", "pencere": r})
    return sorted(out, key=lambda c: (-c["pencere"][3], c["pencere"][0]))


def bolgeleri_bul(kayitlar: list[dict], carpan: float) -> list[dict]:
    """Aynı sayfadaki planları, kolon şemalarını ve detayları ayırır: geometriyi 2 m'lik ızgarada kümeler (planlar arasındaki
    boşluk kümeyi böler), her kümeyi en yakın başlık yazısıyla adlandırır ('ZEMİN KAT PLANI'). Çerçeve/antet katmanları atlanır.
    Döndürür: [{'ad', 'tur': plan|kolon|detay|diger, 'pencere': (x0,y0,x1,y1)}]."""
    cb = _plan_cerceveleri(kayitlar, carpan)
    if cb:
        return cb
    hucre = 2.0 / carpan
    dolu: set[tuple[int, int]] = set()
    for k in kayitlar:
        if k["tur"] == "yazi" or _CERCEVE.search(fold(k["katman"])):
            continue
        nk = k.get("noktalar") or ([k["nokta"]] if k.get("nokta") else [])
        for a, b in zip(nk, nk[1:]) if len(nk) > 1 else [(nk[0], nk[0])] if nk else []:
            n = max(1, int(math.dist(a[:2], b[:2]) / hucre))
            if n > 4000:
                continue
            for i in range(n + 1):
                t = i / n
                dolu.add((int((a[0] + (b[0] - a[0]) * t) // hucre), int((a[1] + (b[1] - a[1]) * t) // hucre)))
        if len(dolu) > 800000:
            break
    komsu = [(dx, dy) for dx in range(-3, 4) for dy in range(-3, 4)]
    gorulen: set = set()
    kumeler: list[list[tuple[int, int]]] = []
    for c in dolu:
        if c in gorulen:
            continue
        yigin, g = [c], []
        gorulen.add(c)
        while yigin:
            a = yigin.pop()
            g.append(a)
            for dx, dy in komsu:
                b = (a[0] + dx, a[1] + dy)
                if b in dolu and b not in gorulen:
                    gorulen.add(b)
                    yigin.append(b)
        if len(g) >= 40:  # 2 m'lik en az 40 hücre (küçük yığınlar atılır)
            kumeler.append(g)
    bol = []
    for g in kumeler:
        xs, ys = [c[0] for c in g], [c[1] for c in g]
        bol.append({"ad": "", "tur": "diger", "pencere": (min(xs) * hucre, min(ys) * hucre, (max(xs) + 1) * hucre, (max(ys) + 1) * hucre)})
    basliklar = [(k["nokta"], k["metin"], _baslik_turu(k["metin"])) for k in kayitlar if k["tur"] == "yazi"]
    basliklar = [b for b in basliklar if b[2]]
    cerceveler = []  # sayfa çerçeveleri: çerçeve/antet katmanındaki büyük kapalı polyline'lar
    for k in kayitlar:
        nk = k.get("noktalar") or []
        if k["tur"] == "polyline" and len(nk) >= 4 and _CERCEVE.search(fold(k["katman"])) and math.dist(nk[0][:2], nk[-1][:2]) < 1e-6:
            xs, ys = [q[0] for q in nk], [q[1] for q in nk]
            if (max(xs) - min(xs)) * carpan >= 20 and (max(ys) - min(ys)) * carpan >= 10:
                cerceveler.append((min(xs), min(ys), max(xs), max(ys)))
    kullanilan_c: set = set()
    kullanilan_b: set = set()
    for bi, (nk, metin, tur) in enumerate(basliklar):  # başlık, kendi çerçevesindeki TEK kümeyi adlandırır (boşluktaki belirsizliği çözer)
        icerenler = [f for f in cerceveler if f[0] <= nk[0] <= f[2] and f[1] <= nk[1] <= f[3]]
        if not icerenler:
            continue
        f = min(icerenler, key=lambda f: (f[2] - f[0]) * (f[3] - f[1]))
        iceri = [ci for ci, c in enumerate(bol) if f[0] <= (c["pencere"][0] + c["pencere"][2]) / 2 <= f[2] and f[1] <= (c["pencere"][1] + c["pencere"][3]) / 2 <= f[3]]
        if len(iceri) == 1 and iceri[0] not in kullanilan_c:
            ci = iceri[0]
            kullanilan_c.add(ci)
            kullanilan_b.add(bi)
            bol[ci]["ad"] = re.sub(r"\s*[-–]?\s*[ÖO]L[ÇC]EK.*$", "", metin, flags=re.I).strip()
            bol[ci]["tur"] = tur
    adaylar = []
    for bi, (nk, metin, tur) in enumerate(basliklar):
        if bi in kullanilan_b:
            continue
        olc = []
        for ci, c in enumerate(bol):
            x0, y0, x1, y1 = c["pencere"]
            d = math.hypot(max(x0 - nk[0], 0, nk[0] - x1), max(y0 - nk[1], 0, nk[1] - y1))
            if d <= 25.0 / carpan:
                olc.append((d, ci))
        olc.sort()
        if len(olc) >= 2 and olc[1][0] < 4.0 * max(olc[0][0], 1.0 / carpan):
            continue  # başlık iki bölgenin arasında kaldı (çerçeve de yok): yanlış plana bağlamaktansa başlıksız bırak
        if olc:
            adaylar.append((olc[0][0], bi, olc[0][1]))
    for d, bi, ci in sorted(adaylar):
        if ci in kullanilan_c or bi in kullanilan_b:
            continue
        kullanilan_c.add(ci)
        kullanilan_b.add(bi)
        bol[ci]["ad"] = re.sub(r"\s*[-–]?\s*[ÖO]L[ÇC]EK.*$", "", basliklar[bi][1], flags=re.I).strip()
        bol[ci]["tur"] = basliklar[bi][2]
    for c in bol:
        if c["tur"] != "plan":
            x0, y0, x1, y1 = c["pencere"]
            n = sum(1 for nk, _, t in basliklar if x0 <= nk[0] <= x1 and y0 <= nk[1] <= y1 and t != "plan")
            if n >= 2:
                c["ad"], c["tur"] = f"Kolon şemaları ve detaylar ({n} başlık)", "diger"
    for i, c in enumerate(sorted(bol, key=lambda c: (round(-c["pencere"][3] / (10.0 / carpan)), c["pencere"][0]))):
        if not c["ad"]:
            c["ad"] = f"Başlıksız bölge {i + 1}"
    return sorted(bol, key=lambda c: (c["tur"] != "plan", c["pencere"][0], c["pencere"][1]))


def bolge_idx(bolgeler: list[dict], pt) -> int:
    for i, b in enumerate(bolgeler):
        x0, y0, x1, y1 = b["pencere"]
        if x0 <= pt[0] <= x1 and y0 <= pt[1] <= y1:
            return i
    return -1


def _pencere(p: dict) -> tuple[float, float, float, float] | None:
    ham = str(p.get("pencere") or "").strip()
    if not ham:
        return None
    try:
        ayr = r"\s*;\s*" if ";" in ham else r"[,\s]+"  # ';' varsa ondalık virgül olabilir; yoksa virgül ayırıcıdır (ondalık için nokta)
        v = [float(x.replace(",", ".")) for x in re.split(ayr, ham) if x]
    except ValueError:
        raise _Hata("pencere 'x1,y1,x2,y2' biçiminde (çizim birimi) olmalı.")
    if len(v) != 4:
        raise _Hata("pencere 4 sayı olmalı: x1 y1 x2 y2.")
    return (min(v[0], v[2]), min(v[1], v[3]), max(v[0], v[2]), max(v[1], v[3]))


def _ici(k: dict, w) -> bool:
    nk = k.get("noktalar") or ([k["nokta"]] if k.get("nokta") else [])
    if not nk:
        return True
    return any(w[0] <= q[0] <= w[2] and w[1] <= q[1] <= w[3] for q in nk)


_SON: dict = {}  # son malzeme_listesi sonucu (proje_listesi birleştirir)


def malzeme_listesi(p: dict) -> str:
    try:
        def sayi(ad, vars):
            v = p.get(ad)
            return vars if v is None or v == "" else float(v)  # 0 verilirse 0 kalır (varsayılana dönmez), sınır denetimi aşağıda

        fire, mesafe_m, tol_mm, cubuk = sayi("fire_yuzde", 0.0), sayi("metin_mesafe_m", 1.5), sayi("birlesme_toleransi_mm", 20.0), sayi("cubuk_boyu_m", 6.0)
    except (TypeError, ValueError):
        raise _Hata("fire_yuzde, metin_mesafe_m, birlesme_toleransi_mm ve cubuk_boyu_m sayı olmalı.")
    if not (0 <= fire <= 30 and 0.1 <= mesafe_m <= 10 and 1 <= tol_mm <= 200 and 0 <= cubuk <= 12):
        raise _Hata("Değerler sınır dışı: fire 0-30, metin_mesafe_m 0,1-10, birlesme_toleransi_mm 1-200, cubuk_boyu_m 0-12.")
    kaynak = str(p.get("kaynak") or ("dxf" if p.get("dosya_yolu") else "autocad")).lower()
    if kaynak == "dxf":
        veri, ad = dxf_oku(_dxf_metni(str(p.get("dosya_yolu") or ""))), Path(str(p.get("dosya_yolu"))).stem
    else:
        try:
            sinir = max(1000, min(int(p.get("tarama_siniri") or 30000), 100000))
        except (TypeError, ValueError):
            sinir = 30000
        veri = autocad_oku(sinir, secim=p.get("secim_kullan") is not False)
        ad = Path(veri.get("belge", "cizim")).stem
    carpan, kaynak_c = carpan_bul(veri.get("insunits"), p.get("birim_carpan"))
    if carpan is None:
        return "Yapılamadı: çizimde birim bilgisi yok. Kullanıcıya mm mi cm mi diye sor ve birim_carpan ver (mm: 0,001; cm: 0,01; m: 1); tahmin etme."
    uyari: list[str] = []
    birim_notu = ""
    oner, neden = birim_kontrol(veri["kayitlar"], carpan)
    if oner is not None:
        if p.get("birim_carpan") in (None, ""):
            birim_notu = f"BİRİM DÜZELTİLDİ: {neden} Paftalara göre {_fm(oner, 3)} çarpanı kullanıldı (çizim birimi yanlış girilmiş görünüyor). Yanlışsa birim_carpan ile ver."
            carpan, kaynak_c = oner, f"pafta ölçeğinden çıkarıldı (çarpan {oner})"
        else:
            uyari.append(neden + " Verdiğin birim_carpan kullanıldı; emin ol.")
    if birim_notu:
        uyari.append(birim_notu)
    w = _pencere(p)
    kayit = [k for k in veri["kayitlar"] if w is None or _ici(k, w)]
    if not kayit:
        return "Yapılamadı: seçilen alanda okunabilen eleman yok."
    tum_bolge = bolgeleri_bul(veri["kayitlar"], carpan) if w is None else []
    isim = fold(str(p.get("bolge") or ""))
    hedef: list[dict] | None = None
    if isim:
        hedef = [b for b in tum_bolge if b["tur"] == "plan"] if isim in ("plan", "planlar", "tum planlar") else [b for b in tum_bolge if isim in fold(b["ad"])]
        if not hedef:
            return "Yapılamadı: bu adda bölge bulunamadı. Bölgeler: " + "; ".join(b["ad"] for b in tum_bolge) + "."
        kayit = [k for k in kayit if any(_ici(k, b["pencere"]) for b in hedef)]
        kayit, tekrar_blok = blok_tekrar_ayikla(kayit, hedef, carpan)
        if tekrar_blok:
            uyari.append(f"{tekrar_blok} blok başka paftada aynı yerde referans olarak tekrar çizilmiş (aynı kat planı); bir kez sayıldı.")
    elif len(tum_bolge) > 1:
        uyari.append(f"Çizimde {len(tum_bolge)} ayrı bölge var ({', '.join(b['ad'] for b in tum_bolge[:8])}); hepsi BİRLİKTE sayıldı, plan ile detay/şema üst üste biner. bolge=planlar ya da bolge='zemin kat' ver.")
    kurallar = kurallari_yukle()
    elle = {fold(x) for x in re.split(r"[,;]", str(p.get("boru_katmanlari") or "")) if fold(x)}
    sistem_adi = str(p.get("sistem") or "").strip()[:40]
    ag = Ag(tol_mm / 1000.0 / carpan, 1.0 / carpan)
    yazilar: list[tuple[tuple[float, float], str]] = []
    bloklar: list[dict] = []
    yay_m: dict[tuple[str, str], float] = {}
    boru_katman: set[str] = set()
    sayilmayan: dict[str, float] = {}
    sembol = sembol_katmanlari(kayit, carpan)
    atlanan_anot: dict[str, float] = {}
    for k in kayit:
        if k["tur"] not in ("yazi", "blok") and (anotasyon_katmani(k["katman"]) or k["katman"] in sembol):
            atlanan_anot[k["katman"]] = atlanan_anot.get(k["katman"], 0.0) + (k.get("uzunluk") or 0.0) * carpan
            continue
        if k["tur"] == "yazi":
            c = vrf_cift(k["metin"]) or cap_norm(cap_oku(k["metin"], "boru", kesin=True))
            ys = yazi_sistemi(k["katman"], k["metin"], kurallar)
            if not c and ys and re.fullmatch(r"\s*\d{2,3}\s*", k["metin"] or "") and 15 <= int(k["metin"]) <= 315:
                c = f"Ø{int(k['metin'])}"  # boru katmanındaki yalın sayı (örn. yoğuşma hattında '50') mm çap kabul edilir
            if c:
                yazilar.append((k["nokta"], c, ys or ("VRF bakır boru (sıvı+gaz)" if "+" in c else "")))
            continue
        if k["tur"] == "blok":
            bloklar.append(k)
            continue
        r = siniflandir(k["katman"], "", "uzunluk", kurallar)
        if fold(k["katman"]) in elle:
            sistem = sistem_adi or k["katman"]
        elif r is not None and r["disiplin"] == "mekanik" and r["cap"] == "boru":
            sistem = r["kalem"]
        else:
            if k["uzunluk"] > 0 and not (r is not None and r["cap"] == "kanal" and r["disiplin"] == "mekanik"):
                sayilmayan[k["katman"]] = sayilmayan.get(k["katman"], 0.0) + k["uzunluk"] * carpan
            continue
        boru_katman.add(k["katman"])
        cap = cap_norm(cap_oku(k["katman"], "boru"))
        if k["tur"] == "yay":
            yay_m[(sistem, cap or "çap belirtilmemiş")] = yay_m.get((sistem, cap or "çap belirtilmemiş"), 0.0) + k["uzunluk"] * carpan
            continue
        nk = k["noktalar"]
        for a, b in zip(nk, nk[1:]):
            ag.ekle(a, b, sistem, cap, k["katman"])
    if atlanan_anot:
        uyari.append("Boru sayılmayan etiket/sembol katmanları: " + ", ".join(f"{kt.split('SA-SE')[-1].strip() or kt} ({_fm(v)} m)" for kt, v in sorted(atlanan_anot.items(), key=lambda x: -x[1])[:5]) + " (çap yazısı çıkma çizgileri ya da sembol, boru değil).")
    if not ag.seg and not yay_m:
        return ("Tamamlandı: boru olarak sınıflanan parça bulunamadı. Boru katmanlarının adını boru_katmanlari ile ver (virgülle) ya da kural_ekle ile tanıt."
                + (" Sayılmayan katmanlar: " + ", ".join(sorted(sayilmayan)[:8]) + "." if sayilmayan else ""))
    bolunen = ag.t_bol()
    belirsiz_yazi = yazidan_cap_ata(ag, yazilar, mesafe_m / carpan)
    if belirsiz_yazi:
        uyari.append(f"{belirsiz_yazi} çap yazısı iki ayrı borunun arasında kaldı (hangisine ait olduğu net değil); yakın boruları çizimde kontrol et.")
    cap_yay(ag)
    varsayilan: dict[str, str] = {}
    for parca in re.split(r"[;]", str(p.get("varsayilan_cap") or "")):
        if "=" in parca:
            a_, c_ = parca.split("=", 1)
            cc = cap_norm(cap_oku(c_.strip(), "boru", kesin=True))
            if fold(a_) and cc:
                varsayilan[fold(a_)] = cc
    for sg in ag.seg:
        if not sg["cap"]:
            for anahtar, cc in varsayilan.items():
                if anahtar in fold(sg["sistem"]):
                    sg["cap"], sg["kaynak"] = cc, "varsayılan"
                    break
    bolge_ad = (lambda xy: (hedef[bolge_idx(hedef, xy)]["ad"] if bolge_idx(hedef, xy) >= 0 else "?")) if hedef else None
    fit_bolge: dict = {}
    fit, serbest = fitting_cikar(ag, bolge_ad, fit_bolge)
    # boru metrajı
    boru: dict[tuple[str, str], dict] = {}
    boru_bolge: dict[tuple, float] = {}
    for s in ag.seg:
        key = (s["sistem"], s["cap"] or "çap belirtilmemiş")
        g = boru.setdefault(key, {"m": 0.0, "katman": 0.0, "yazı": 0.0, "komşu": 0.0, "varsayılan": 0.0, "yok": 0.0, "n": 0})
        m = ag.uzunluk(s) * carpan
        g["m"] += m
        g[s["kaynak"] or "yok"] += m
        g["n"] += 1
        if bolge_ad is not None:
            a_, b_ = ag.xy[s["a"]], ag.xy[s["b"]]
            kk = (bolge_ad(((a_[0] + b_[0]) / 2, (a_[1] + b_[1]) / 2)), s["sistem"], s["cap"] or "çap belirtilmemiş")
            boru_bolge[kk] = boru_bolge.get(kk, 0.0) + m
    for key, m in yay_m.items():
        g = boru.setdefault(key, {"m": 0.0, "katman": 0.0, "yazı": 0.0, "komşu": 0.0, "varsayılan": 0.0, "yok": 0.0, "n": 0})
        g["m"] += m
        g["katman" if key[1] != "çap belirtilmemiş" else "yok"] += m
        g["n"] += 1
    # bloklar: boru üzerindeyse o borunun çapını alır
    blok_satir: dict[tuple, dict] = {}
    for b in bloklar:
        r = siniflandir(b["katman"], b["blok"], "adet", kurallar)
        en = None
        for s in ag.seg:
            d, _ = _nokta_dogru(b["nokta"], ag.xy[s["a"]], ag.xy[s["b"]])
            if d <= 0.3 / carpan and (en is None or d < en[0]):
                en = (d, s)
        boruda = en is not None
        yaniltici = ""
        if r is not None and r["disiplin"] != "mekanik":
            if not boruda:
                continue  # boruya değmeyen elektrik bloğu mekanik listeyi ilgilendirmez
            yaniltici = f"adı '{r['kalem']}' ama boru üzerinde: KONTROL ET"  # blok adı yanıltıcı olabilir, sessizce atlama
            r = None
        cap = ""
        if boruda:
            cap = en[1]["cap"]
        nc = cap_norm(cap_oku(b.get("nitelik", ""), "boru", kesin=True))
        cap = nc or cap
        sistem = en[1]["sistem"] if boruda else ""
        if r is None:
            kalem, durum = "Tanımsız blok", (yaniltici or ("boru üzerinde, sınıfı belirsiz" if boruda else "boruya değmiyor"))
        else:
            kalem, durum = r["kalem"], ("boru üzerinde" if boruda else "boru dışında")
        key = (kalem, cap or ("çap belirtilmemiş" if boruda else ""), b["blok"], b["katman"], sistem, durum)
        g = blok_satir.setdefault(key, {"adet": 0})
        g["adet"] += b.get("adet", 1)
    # --- tablolar
    liste: list[list] = []
    sira = 0

    def satir(sistem, malzeme, cap, miktar, birim, not_="", cubuk_=""):
        nonlocal sira
        sira += 1
        liste.append([sira, sistem, malzeme, cap, miktar, birim, cubuk_, not_, "", "=E{r}*I{r}"])

    for (sistem, cap), g in sorted(boru.items()):
        m = g["m"] * (1 + fire / 100.0)
        notlar = []
        if g["yazı"] > 0.005:
            notlar.append(f"{_fm(g['yazı'] * (1 + fire / 100.0))} m çapı yazıdan atandı")
        if g["komşu"] > 0.005:
            notlar.append(f"{_fm(g['komşu'] * (1 + fire / 100.0))} m çapı komşu parçadan yayıldı")
        if g["varsayılan"] > 0.005:
            notlar.append(f"{_fm(g['varsayılan'] * (1 + fire / 100.0))} m çapı VARSAYILAN kabul edildi (çizimde yazılı değil)")
        if cap == "çap belirtilmemiş":
            notlar.append("ÇAP BULUNAMADI, elle kontrol et")
        if _supheli(sistem, cap):
            notlar.append("ŞÜPHELİ çap: bu sistem için alışılmadık, yazı başka sisteme ait olabilir")
        if "+" in cap:  # VRF bakır boru çifti: aynı güzergâhta sıvı ve gaz hattı
            sv, gz = cap.split("+", 1)
            satir(sistem, "Bakır boru, sıvı hattı", sv, round(m, 2), "m", "; ".join(notlar + ["VRF çifti: aynı güzergâh"]))
            satir(sistem, "Bakır boru, gaz hattı", gz, round(m, 2), "m", "; ".join(notlar + ["VRF çifti: aynı güzergâh"]))
        else:
            satir(sistem, "Boru", cap, round(m, 2), "m", "; ".join(notlar), (math.ceil(m / cubuk) if cubuk else ""))
    for (sistem, ad_, cap), n in sorted(fit.items()):
        satir(sistem, ad_ + " (tahmini)", cap, n, "adet", "2B plandan düğüm sayımı")
    kanal = kanal_cikar(kayit, kurallar, carpan, max(mesafe_m, 3.0))
    for (sistem, ebat), g in sorted(kanal.items()):
        eksen = g["kenar_m"] / 2.0 * (1 + fire / 100.0)
        alan = ""
        if ebat != "ebat belirtilmemiş":
            a_, b_ = (int(x) for x in ebat.split("x"))
            alan = f"; sac alanı ≈ {_fm(eksen * 2 * (a_ + b_) / 100.0)} m²"
        satir(sistem, "Galvaniz sac kanal (tahmini)", ebat + (" cm" if ebat[0].isdigit() else ""), round(eksen, 2), "m",
              f"çift çizgi: kenar çizgileri toplamı {_fm(g['kenar_m'])} m ÷ 2 = eksen uzunluğu{alan}. Ebat en yakın yazıdan; KONTROL ET")
    toplu_tur = {"Sprinkler başlığı", "Müdahale kapağı", "VRF iç ünite", "Yangın dolabı", "Menfez / difüzör", "Sıhhi cihaz", "Güneş kolektörü", "Bağlantı musluğu", "Pislik tutucu", "Çekvalf", "Radyatör"}
    toplu: dict[tuple, int] = {}
    for (kalem, cap, bad, kat, sistem, durum), g in sorted(blok_satir.items()):
        if kalem == "Tanımsız blok" and not durum.startswith(("boru üzerinde", "adı ")):
            continue
        if kalem in toplu_tur and not durum.startswith("adı "):  # çapı olmayan donatılar boru çapına bölünmeden tek satırda toplanır
            toplu[(kalem, bad)] = toplu.get((kalem, bad), 0) + g["adet"]
            continue
        satir(sistem, f"{kalem}: {bad}", cap, g["adet"], "adet", "SINIFI KONTROL ET" if kalem == "Tanımsız blok" else durum)
    for (kalem, bad), n in sorted(toplu.items()):
        satir("", f"{kalem}: {bad}", "", n, "adet", "çizimdeki blok sayısı")
    boru_sf = [[s, c, round(g["m"], 2), round(g["katman"], 2), round(g["yazı"], 2), round(g["komşu"], 2), round(g["varsayılan"], 2), round(g["yok"], 2), g["n"]] for (s, c), g in sorted(boru.items())]
    fit_sf = [[s, a, c, n] for (s, a, c), n in sorted(fit.items())]
    blok_sf = [[bad, kat, kalem, cap, durum, g["adet"], sistem] for (kalem, cap, bad, kat, sistem, durum), g in sorted(blok_satir.items(), key=lambda x: (x[0][5], x[0][2]))]
    aileler = {("DN" if c.startswith("DN") else "Ø" if c.startswith("Ø") else "mm") for (_, c) in boru if c != "çap belirtilmemiş"}
    if len(aileler) > 1:
        uyari.append("Çaplar karışık yazılmış (" + ", ".join(sorted(aileler)) + "): DN ile Ø/mm aynı şey değildir (örn. Ø42 dış çap, DN40 anma çapı); bağlantıdaki redüksiyonlar yanlış çıkabilir, birleştirip kontrol et.")
    supheli = [(s, c) for (s, c) in boru if _supheli(s, c)]
    if supheli:
        uyari.append("Şüpheli çaplar: " + ", ".join(f"{s} {c}" for s, c in supheli[:6]) + " (bu sistem için alışılmadık; çap yazısı başka sisteme ait olabilir).")
    belirsiz_m = sum(g["m"] for (s, c), g in boru.items() if c == "çap belirtilmemiş")
    toplam_m = sum(g["m"] for g in boru.values())
    notlar_sf = [
        ["Kaynak", f"{kaynak} ({ad})" + (" — AutoCAD'de seçili alan" if veri.get("secim") else "")],
        ["Tarih", datetime.now().strftime("%Y-%m-%d %H:%M")],
        ["Birim", kaynak_c], ["Fire", f"%{_fm(fire, 0)} (yalnız boru metrajına)"],
        ["Çubuk boyu", f"{_fm(cubuk, 1)} m" if cubuk else "kapalı"],
        ["Birleşme toleransı", f"{_fm(tol_mm, 0)} mm"], ["Yazıdan çap menzili", f"{_fm(mesafe_m, 1)} m"],
        ["T bağlantı olarak bölünen yer", bolunen], ["Serbest boru ucu (bilgi)", serbest],
        ["ÖNEMLİ", "Fittings 2B plandaki düğümlerden TAHMİNİ sayılır: düşey (kolon) borular, planda görünmeyen bağlantılar ve bloğun içindeki parçalar yoktur. Ön listedir; sipariş öncesi kontrol et."],
        ["Çap kaynağı", "Önce katman adı, sonra çizimdeki en yakın çap yazısı (DN, Ø, inç), sonra aynı hat boyunca komşu parçadan. Yazı yanlış boruya yakınsa çap yanlış atanabilir; 'Boru Metrajı' sayfasında kaynak dağılımına bak."],
        ["Bloklar", "Blok adı yanıltıcı olabilir: 'Bloklar (kontrol)' sayfasında tüm blokları gör; yanlışsa kural_ekle ile blok adını doğru kaleme bağla."],
    ]
    if "toplam" in veri and veri["okunan"] < veri["toplam"]:
        uyari.append(f"Çizimde {veri['toplam']} varlık var, yalnız ilk {veri['okunan']} okundu; liste eksik (tarama_siniri artır).")
        notlar_sf.append(["UYARI", uyari[-1]])
    if kanal:
        uyari.append("Havalandırma kanalı çift çizgi kabul edildi (eksen = kenar çizgileri ÷ 2); ebatlar en yakın AxB yazısından alındı, kontrol et.")
    if sayilmayan:
        top = sorted(sayilmayan.items(), key=lambda x: -x[1])[:6]
        uyari.append("Boru sayılmayan katmanlar: " + ", ".join(f"{k} ({_fm(v)} m)" for k, v in top) + ". Boruysa boru_katmanlari ile ver.")
        notlar_sf.append(["Boru sayılmayan katmanlar", "; ".join(f"{k} ({_fm(v)} m)" for k, v in sorted(sayilmayan.items(), key=lambda x: -x[1])[:40])])
    if len(aileler) > 1:
        notlar_sf.append(["UYARI", uyari[-1] if "karışık" in uyari[-1] else next(u for u in uyari if "karışık" in u)])
    if belirsiz_m > 0.005:
        uyari.append(f"{_fm(belirsiz_m)} m borunun çapı bulunamadı (yazı menzilde değil ya da hiç yok).")
    sayfalar_ek: list[dict] = []
    if hedef:
        bs = [[b, sis, c, round(m * (1 + fire / 100.0), 2)] for (b, sis, c), m in sorted(boru_bolge.items())]
        fs = [[b, sis, a_, c, n] for (b, sis, a_, c), n in sorted(fit_bolge.items())]
        sayfalar_ek = [{"ad": "Bölgelere göre boru", "basliklar": ["Bölge", "Sistem", "Çap", "Metre"], "satirlar": bs, "genislik": [34, 26, 18, 12]},
                       {"ad": "Bölgelere göre fittings", "basliklar": ["Bölge", "Sistem", "Fitting", "Çap", "Adet (tahmini)"], "satirlar": fs, "genislik": [34, 26, 34, 24, 14]}]
        notlar_sf.append(["Bölgeler", "; ".join(b["ad"] for b in hedef)])
    CIKTI.mkdir(parents=True, exist_ok=True)
    guv = re.sub(r"[^A-Za-z0-9_-]+", "_", fold(ad).replace(" ", "_"))[:40] or "cizim"
    yol = CIKTI / f"malzeme-{guv}-{datetime.now():%Y%m%d-%H%M%S}.xlsx"
    xlsx_yaz(yol, [
        {"ad": "Malzeme Listesi", "basliklar": ["Sıra", "Sistem", "Malzeme", "Çap", "Miktar", "Birim", "Çubuk adedi", "Not", "Birim fiyat", "Tutar"],
         "satirlar": liste, "genislik": [6, 24, 40, 16, 12, 8, 12, 60, 12, 14]},
        {"ad": "Boru Metrajı", "basliklar": ["Sistem", "Çap", "Toplam m", "Katmandan m", "Yazıdan m", "Komşudan m", "Varsayılandan m", "Çapsız m", "Parça sayısı"], "satirlar": boru_sf, "genislik": [26, 18, 12, 14, 12, 14, 16, 12, 12]},
        {"ad": "Fittings", "basliklar": ["Sistem", "Fitting", "Çap", "Adet (tahmini)"], "satirlar": fit_sf, "genislik": [26, 34, 24, 14]},
        {"ad": "Bloklar (kontrol)", "basliklar": ["Blok adı", "Katman", "Sınıf", "Çap", "Durum", "Adet", "Sistem"], "satirlar": blok_sf, "genislik": [30, 24, 26, 16, 30, 8, 24]},
    ] + sayfalar_ek + [
        {"ad": "Notlar", "basliklar": ["Konu", "Açıklama"], "satirlar": notlar_sf, "genislik": [30, 120]},
    ])
    dogru = xlsx_dogrula(yol, len(liste))
    _SON.clear()
    _SON.update({"ad": ad, "yol": yol, "liste": [list(r) for r in liste], "cubuk": cubuk, "uyari": list(uyari), "toplam_m": toplam_m, "dogru": dogru})
    ozet = []
    for (sistem, cap), g in sorted(boru.items(), key=lambda x: -x[1]["m"])[:10]:
        ozet.append(f"{sistem} {cap}: {_fm(g['m'] * (1 + fire / 100.0))} m")
    fsay: dict[str, int] = {}
    for (s, a, c), n in fit.items():
        fsay[a] = fsay.get(a, 0) + n
    fozet = ", ".join(f"{n} {a.lower()}" for a, n in sorted(fsay.items(), key=lambda x: -x[1])[:6])
    tanimsiz = sum(g["adet"] for (kalem, *_), g in blok_satir.items() if kalem == "Tanımsız blok")
    durum_s = "Tamamlandı" if dogru else "Doğrulanamadı"
    r = (f"{durum_s}: '{ad}' malzeme listesi ({kaynak_c}): toplam {_fm(toplam_m)} m boru. " + "; ".join(ozet) + ". "
         f"Tahmini fittings: {fozet or 'yok'}. {sum(g['adet'] for g in blok_satir.values())} blok ({tanimsiz} tanesi sınıflanamadı). Excel: {yol}.")
    if not dogru:
        r += " Dosya yazıldı ama geri açıp doğrulayamadım; Excel'de açılıp açılmadığını kontrol et."
    if uyari:
        r += " Uyarı: " + " ".join(uyari)
    return r + " Ön listedir; fittings plandan tahmin edilir, sipariş öncesi kontrol et."


# ---- proje: zip / klasör / tek dosya -> tek birleşik malzeme listesi --------------------------------------
MAX_DOSYA = 60
MAX_ACILMIS = 400 * 1024 * 1024
_DESTEK_YOK = (".pdf", ".dwf")


def _arac_bul(adlar: list[str], ek_yollar: list[str]) -> str | None:
    """PATH'te ya da bilinen Windows kurulum klasörlerinde bir programı arar."""
    for a in adlar:
        yol = _sh.which(a)
        if yol:
            return yol
    for y in ek_yollar:
        for g in sorted(Path(y).parent.glob(Path(y).name)) if "*" in y else [Path(y)]:
            if g.is_file():
                return str(g)
    return None


def _oda_bul() -> str | None:
    pf = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
    return os.environ.get("ODA_CONVERTER") if os.environ.get("ODA_CONVERTER") and Path(os.environ["ODA_CONVERTER"]).is_file() else _arac_bul(
        ["ODAFileConverter", "ODAFileConverter.exe"], [str(Path(x) / "ODA" / "ODAFileConverter*" / "ODAFileConverter.exe") for x in pf])


def _arsiv_bul() -> str | None:
    pf = [os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")]
    return _arac_bul(["7z", "7za", "7zz", "unrar", "UnRAR.exe"], [str(Path(x) / "7-Zip" / "7z.exe") for x in pf] + [str(Path(x) / "WinRAR" / "UnRAR.exe") for x in pf])


def _arsiv_ac(yol: Path, hedef: Path) -> None:
    arac = _arsiv_bul()
    if not arac:
        raise _Hata(f"{yol.suffix} açmak için 7-Zip (ya da WinRAR) gerekli, bulunamadı. 7-Zip kur ya da dosyayı zip yap.")
    ad = Path(arac).name.lower()
    komut = [arac, "x", "-y", str(yol), f"-o{hedef}"] if ad.startswith("7z") else [arac, "x", "-y", str(yol), str(hedef) + os.sep]
    try:
        r = subprocess.run(komut, capture_output=True, timeout=300)
    except (OSError, subprocess.SubprocessError):
        raise _Hata("Arşiv açılamadı (süre aşıldı ya da program çalışmadı).")
    if r.returncode != 0:
        raise _Hata("Arşiv açılamadı (şifreli ya da bozuk olabilir).")


def _dwg_cevir(dwgler: list[Path], hedef: Path) -> tuple[list[Path], list[str]]:
    """DWG'leri ODA File Converter ile ASCII DXF'e çevirir. (çıkan dxf'ler, çevrilemeyenler)"""
    if not dwgler:
        return [], []
    oda = _oda_bul()
    if not oda:
        return [], [f"{d.name} (DWG: ODA File Converter kurulu değil)" for d in dwgler]
    girdi = hedef / "dwg_girdi"
    cikti = hedef / "dwg_cikti"
    girdi.mkdir(parents=True, exist_ok=True)
    cikti.mkdir(parents=True, exist_ok=True)
    for i, d in enumerate(dwgler):
        _sh.copyfile(d, girdi / f"{i:03d}-{d.name}")
    try:
        subprocess.run([oda, str(girdi), str(cikti), "ACAD2018", "DXF", "0", "1", "*.DWG"], capture_output=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        return [], [f"{d.name} (DWG çevrilemedi)" for d in dwgler]
    uretilen = sorted(cikti.glob("*.dxf")) + sorted(cikti.glob("*.DXF"))
    bulunan = {re.sub(r"^\d{3}-", "", x.stem).lower() for x in uretilen}
    yok = [f"{d.name} (DWG çevrilemedi)" for d in dwgler if d.stem.lower() not in bulunan]
    return uretilen, yok


def _proje_dosyalari(yol: str) -> tuple[list[Path], list[str], Path | None]:
    """DXF dosyalarını bulur. zip ise güvenli şekilde geçici klasöre açar. (dosyalar, atlananlar, geçici klasör)"""
    f = Path(str(yol or "").strip())
    if not str(yol or "").strip():
        raise _Hata("dosya_yolu gerekli (klasör, .zip ya da .dxf).")
    if not f.exists():
        raise _Hata(f"Bulunamadı: {f}.")
    atlanan: list[str] = []
    gecici = CIKTI / f"_proje-{datetime.now():%Y%m%d-%H%M%S}"
    try:
        dxfler, dwgler = _proje_topla(f, gecici, atlanan)
        if dwgler:
            gecici.mkdir(parents=True, exist_ok=True)
            uretilen, yok = _dwg_cevir(dwgler, gecici)
            dxfler += uretilen
            atlanan += yok
    except BaseException:
        _sh.rmtree(gecici, ignore_errors=True)
        raise
    if not gecici.exists():
        gecici = None
    dosyalar = sorted(dxfler)
    if not dosyalar:
        if gecici is not None:
            _sh.rmtree(gecici, ignore_errors=True)
        raise _Hata("DXF bulunamadı." + (" Atlananlar: " + ", ".join(atlanan[:8]) + "." if atlanan else ""))
    if len(dosyalar) > MAX_DOSYA:
        atlanan += [f"{x.name} (ilk {MAX_DOSYA} dosyadan sonrası)" for x in dosyalar[MAX_DOSYA:]]
        dosyalar = dosyalar[:MAX_DOSYA]
    return dosyalar, atlanan, gecici


def _proje_topla(f: Path, gecici: Path, atlanan: list[str]) -> tuple[list[Path], list[Path]]:
    """f: .dxf, .dwg, .zip, .rar/.7z ya da klasör. (dxf listesi, dwg listesi) döner."""
    import zipfile
    uz = f.suffix.lower()
    if f.is_file() and uz == ".dxf":
        return [f], []
    if f.is_file() and uz == ".dwg":
        return [], [f]
    if f.is_file() and uz in (".rar", ".7z"):
        (gecici / "ac").mkdir(parents=True, exist_ok=True)
        _arsiv_ac(f, gecici / "ac")
        f = gecici / "ac"
    elif f.is_file() and uz == ".zip":
        (gecici / "ac").mkdir(parents=True, exist_ok=True)
        hedef_k = gecici / "ac"
        try:
            with zipfile.ZipFile(f) as z:
                toplam = 0
                for i in z.infolist():
                    ad = Path(i.filename.replace("\\", "/")).name
                    if i.is_dir() or not ad or ".." in i.filename.replace("\\", "/").split("/"):
                        continue
                    if ad.lower().endswith((".dxf", ".dwg")):
                        toplam += i.file_size
                        if toplam > MAX_ACILMIS or i.file_size > MAX_BAYT:
                            atlanan.append(f"{ad} (çok büyük)")
                            continue
                        hedef = hedef_k / f"{len(list(hedef_k.iterdir())):03d}-{ad}"
                        with z.open(i) as kaynak, open(hedef, "wb") as cikti:
                            _sh.copyfileobj(kaynak, cikti, 1024 * 1024)
                    elif ad.lower().endswith(_DESTEK_YOK):
                        atlanan.append(f"{ad} (bu biçim okunamıyor)")
        except zipfile.BadZipFile:
            raise _Hata("Zip dosyası bozuk.")
        f = hedef_k
    elif not f.is_dir():
        raise _Hata("Klasör, .zip, .rar, .7z, .dxf ya da .dwg ver.")
    tum = [x for x in sorted(f.rglob("*")) if x.is_file()]
    atlanan += [f"{x.name} (bu biçim okunamıyor)" for x in tum if x.suffix.lower() in _DESTEK_YOK][:20]
    return [x for x in tum if x.suffix.lower() == ".dxf"], [x for x in tum if x.suffix.lower() == ".dwg"]


def proje_listesi(p: dict) -> str:
    """Bir projedeki tüm DXF'leri okur, her birinin malzeme listesini çıkarır, tek Excel'de birleştirir."""
    import shutil
    dosyalar, atlanan, gecici = _proje_dosyalari(str(p.get("dosya_yolu") or ""))
    try:
        sonuclar: list[dict] = []
        sorunlu: list[str] = []
        for d in dosyalar:
            q = dict(p)
            q.update({"islem": "malzeme_listesi", "kaynak": "dxf", "dosya_yolu": str(d)})
            q.pop("pencere", None)
            _SON.clear()
            r = malzeme_listesi(q)
            if "ayrı bölge var" in r and not p.get("bolge"):  # sayfada plan + detay var: yalnız planları say
                if _SON.get("yol"):
                    try:
                        Path(_SON["yol"]).unlink()
                    except OSError:
                        pass
                _SON.clear()
                q["bolge"] = "planlar"
                r = malzeme_listesi(q)
                if not _SON.get("liste"):  # plan bulunamadı: bölgesiz sonucu geri getir
                    q.pop("bolge")
                    r = malzeme_listesi(q)
            if _SON.get("liste"):
                sonuclar.append({"dosya": re.sub(r"^\d{3}-", "", d.name), "liste": _SON["liste"], "yol": _SON["yol"], "cubuk": _SON["cubuk"],
                                 "uyari": _SON["uyari"], "toplam_m": _SON["toplam_m"], "bolgeli": bool(q.get("bolge"))})
            else:
                sorunlu.append(f"{d.name}: {r[:160]}")
        if not sonuclar:
            raise _Hata("Hiçbir dosyadan liste çıkmadı. " + " | ".join(sorunlu[:4]))
        # birleştir: aynı sistem+malzeme+çap+birim toplanır
        top: dict[tuple, dict] = {}
        for s in sonuclar:
            for r in s["liste"]:
                _, sistem, malzeme, cap, miktar, birim, _cub, _not, *_ = r
                if not isinstance(miktar, (int, float)):
                    continue
                g = top.setdefault((sistem, malzeme, cap, birim), {"m": 0.0, "dosyalar": [], "cubuk": s["cubuk"]})
                g["m"] += miktar
                g["dosyalar"].append(s["dosya"])
        birlesik: list[list] = []
        for i, ((sistem, malzeme, cap, birim), g) in enumerate(sorted(top.items(), key=lambda x: (x[0][0], x[0][1], x[0][2])), 1):
            cub = math.ceil(g["m"] / g["cubuk"]) if (malzeme == "Boru" and g["cubuk"]) else ""
            dos = sorted(set(g["dosyalar"]))
            birlesik.append([i, sistem, malzeme, cap, round(g["m"], 2) if birim == "m" else int(round(g["m"])), birim, cub,
                             f"{len(dos)} dosya: " + ", ".join(dos[:4]) + ("…" if len(dos) > 4 else ""), "", f"=E{i + 1}*I{i + 1}"])
        dosya_sf = [[s["dosya"], round(s["toplam_m"], 1), "planlar" if s["bolgeli"] else "tüm çizim", "; ".join(s["uyari"])[:900], Path(s["yol"]).name] for s in sonuclar]
        dosya_sf += [[a, "", "ATLANDI", "", ""] for a in atlanan] + [[x.split(":")[0], "", "LİSTE ÇIKMADI", x[:300], ""] for x in sorunlu]
        CIKTI.mkdir(parents=True, exist_ok=True)
        ad = re.sub(r"[^A-Za-z0-9_-]+", "_", fold(Path(str(p.get("dosya_yolu"))).stem).replace(" ", "_"))[:40] or "proje"
        yol = CIKTI / f"proje-{ad}-{datetime.now():%Y%m%d-%H%M%S}.xlsx"
        xlsx_yaz(yol, [
            {"ad": "Malzeme Listesi", "basliklar": ["Sıra", "Sistem", "Malzeme", "Çap", "Miktar", "Birim", "Çubuk adedi", "Not", "Birim fiyat", "Tutar"],
             "satirlar": birlesik, "genislik": [6, 24, 44, 16, 12, 8, 12, 60, 12, 14]},
            {"ad": "Dosyalar", "basliklar": ["Dosya", "Boru toplam m", "Kapsam", "Uyarılar", "Ayrıntılı Excel"], "satirlar": dosya_sf, "genislik": [44, 14, 14, 100, 44]},
            {"ad": "Notlar", "basliklar": ["Konu", "Açıklama"], "genislik": [30, 120], "satirlar": [
                ["Kaynak", f"{len(sonuclar)} DXF dosyası birleştirildi"],
                ["Dikkat", "Aynı pafta iki dosyada ya da aynı çizimin farklı revizyonları varsa miktarlar ÇİFT sayılır. 'Dosyalar' sayfasından kontrol et."],
                ["ÖNEMLİ", "Fittings 2B plandan tahminidir; çapı yazılmamış borular 'çap belirtilmemiş' satırındadır. Ön listedir, sipariş öncesi kontrol et."],
            ]},
        ])
        dogru = xlsx_dogrula(yol, len(birlesik))
        metre = sum(s["toplam_m"] for s in sonuclar)
        r = (f"{'Tamamlandı' if dogru else 'Doğrulanamadı'}: {len(sonuclar)} DXF birleştirildi, toplam {_fm(metre)} m boru, {len(birlesik)} kalem. Birleşik Excel: {yol}. "
             "Dosya başına ayrıntılı Excel'ler 'Dosyalar' sayfasında adı yazılı, hepsi " + str(CIKTI) + " klasöründe.")
        if atlanan:
            r += f" Atlanan {len(atlanan)} dosya (DWG/RAR vb.): " + ", ".join(atlanan[:5]) + "; DXF olarak ver."
        if sorunlu:
            r += f" {len(sorunlu)} dosyadan liste çıkmadı (Dosyalar sayfasında)."
        if sum(1 for s in sonuclar if s["uyari"]):
            r += f" {sum(1 for s in sonuclar if s['uyari'])} dosyada uyarı var (çapsız metre, şüpheli çap vb.), Dosyalar sayfasına bak."
        return r + " Aynı pafta iki dosyada varsa çift sayılır; ön listedir."
    finally:
        if gecici is not None:
            shutil.rmtree(gecici, ignore_errors=True)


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


def bolgeler(p: dict) -> str:
    veri, ad = _veri(p)
    carpan, _ = carpan_bul(veri.get("insunits"), p.get("birim_carpan"))
    if carpan is None:
        return "Yapılamadı: çizimde birim yok; birim_carpan ver (mm: 0,001; cm: 0,01; m: 1). Kullanıcıya sor, tahmin etme."
    b = bolgeleri_bul(veri["kayitlar"], carpan)
    if not b:
        return "Çizimde ayrı bölge bulunamadı."
    sat = [f"{x['ad']} [{x['tur']}] {_fm((x['pencere'][2] - x['pencere'][0]) * carpan, 0)}x{_fm((x['pencere'][3] - x['pencere'][1]) * carpan, 0)} m" for x in b]
    return f"Tamamlandı: '{ad}' çiziminde {len(b)} bölge: " + "; ".join(sat) + ". Metraj için bolge=planlar ya da bolge='<ad parçası>' ver."


def katmanlar(p: dict) -> str:
    veri, ad = _veri(p)
    carpan, _ = carpan_bul(veri.get("insunits"), p.get("birim_carpan"))
    kurallar = kurallari_yukle()
    kat: dict[str, dict] = {}
    for k in veri["kayitlar"]:
        if k["tur"] == "yazi":
            continue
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
        tablo = {"metraj": metraj, "malzeme_listesi": malzeme_listesi, "proje_listesi": proje_listesi, "bolgeler": bolgeler, "katmanlar": katmanlar, "kurallar": kurallar, "kural_ekle": kural_ekle, "kural_sifirla": kural_sifirla}
        if islem not in tablo:
            return "Yapılamadı: geçerli bir işlem belirtilmedi. İşlemler: " + ", ".join(tablo) + "."
        return tablo[islem](p)
    except _Hata as exc:
        return f"Yapılamadı: {exc}"
    except Exception as exc:
        return f"Yapılamadı: işlem tamamlanamadı ({type(exc).__name__})."
