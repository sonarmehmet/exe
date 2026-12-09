"""Geri alma: dosya_yonetimi, masaustu_kontrol ve benzeri eklentilerin ortak geri alma günlüğünden son işlemleri listeler ve geri alır (S063).

Uyarlama: FatihMakes/Mark-LVIII core/undo.py (CC BY-NC 4.0); değişiklikler: bellek içi yığın yerine kalıcı JSONL günlüğü ve yedek klasörü, her geri almadan sonra gerçek durum doğrulaması, çakışmada üzerine yazmama, stdlib ile yeniden yazım.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import time
from datetime import datetime
from pathlib import Path

try:
    from jarvis.paths import DATA_DIR
except Exception:
    DATA_DIR = Path(os.path.expanduser("~")) / ".jarvis_veri"

PLUGIN = {
    "name": "geri_al",
    "description": (
        "Son dosya ve masaüstü değişikliklerini geri alır. islem=listele: son kayıtları okunur biçimde sayar (taşıma, yeniden adlandırma, oluşturma, yazma, duvar kağıdı, silme). "
        "islem=son: henüz geri alınmamış en son kaydı geri alır. islem=no: verilen kayıt numarasını (listede görünen kimlik) geri alır. "
        "Her geri almadan sonra gerçek durum kontrol edilir; dosya geri geldi mi söyler, doğrulayamazsa 'Doğrulanamadı' der. "
        "Hedefte aynı ada sahip bir şey varsa üzerine yazmaz, durumu söyler. Silinen dosyalar kalıcı silinmez, yedekten geri getirilir. "
        "Örnekler: 'son yaptığını geri al', 'dosyayı geri getir', 'taşıdıklarımı eski yerine koy', 'geri alma geçmişini söyle', 'duvar kağıdını eskisine döndür'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["listele", "son", "no"], "description": "listele, en son kaydı geri al, ya da kimlikle geri al."},
            "no": {"type": "string", "description": "islem=no için kayıt kimliği (listeden); başındaki birkaç karakter de yeter."},
            "adet": {"type": "integer", "description": "listele için kaç kayıt gösterileceği, varsayılan 10."},
        },
        "required": ["islem"],
    },
}

GUNLUK_AD = "geri_al_gunlugu.jsonl"
YEDEK_AD = "geri_al_yedek"
TUR_ADI = {"tasi": "taşıma", "yeniden_adlandir": "yeniden adlandırma", "olustur": "oluşturma", "yaz": "dosyaya yazma",
           "duvar_kagidi": "duvar kağıdı değiştirme", "sil_cop": "silme (yedeğe taşıma)"}
_WIN_YASAK = ("c:\\windows", "c:\\program files", "c:\\program files (x86)", "c:\\programdata")
_POSIX_YASAK = ("/etc", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/boot", "/dev", "/proc", "/sys")


# ---- günlük ------------------------------------------------------------------------------------------
def _gunluk_yolu() -> Path:
    return Path(DATA_DIR) / GUNLUK_AD


def _yedek_dizini() -> Path:
    return Path(DATA_DIR) / YEDEK_AD


def _kayitlari_oku() -> list[dict]:
    yol = _gunluk_yolu()
    if not yol.exists():
        return []
    sonuc = []
    for satir in yol.read_text("utf-8", errors="replace").splitlines():
        satir = satir.strip()
        if not satir:
            continue
        try:
            k = json.loads(satir)
        except ValueError:
            continue
        if isinstance(k, dict) and k.get("id") and isinstance(k.get("ayrinti"), dict):
            sonuc.append(k)
    return sonuc


def _kayitlari_yaz(kayitlar: list[dict]) -> None:
    yol = _gunluk_yolu()
    gecici = yol.with_name(yol.name + ".gecici")
    with open(gecici, "w", encoding="utf-8", newline="\n") as f:
        for k in kayitlar:
            f.write(json.dumps(k, ensure_ascii=False) + "\n")
    os.replace(str(gecici), str(yol))


def _isaretle(kid: str) -> bool:
    try:
        kayitlar = _kayitlari_oku()
        for k in kayitlar:
            if k["id"] == kid:
                k["geri_alindi"] = True
                k["geri_alma_zamani"] = datetime.now().isoformat(timespec="seconds")
        _kayitlari_yaz(kayitlar)
        return True
    except Exception:
        return False


# ---- güvenlik ------------------------------------------------------------------------------------------
def _yasak_neden(p: Path) -> str | None:
    try:
        r = p.resolve()
    except Exception:
        r = p
    ham = str(r)
    s = ham.replace("/", "\\").lower().rstrip("\\")
    adaylar = set(_WIN_YASAK)
    for ev in ("WINDIR", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "ProgramData"):
        v = os.environ.get(ev)
        if v:
            adaylar.add(v.replace("/", "\\").lower().rstrip("\\"))
    for a in adaylar:
        if s == a or s.startswith(a + "\\"):
            return "sistem klasörü"
    for a in _POSIX_YASAK:
        if ham == a or ham.startswith(a + "/"):
            return "sistem klasörü"
    if r.parent == r:
        return "sürücü kökü"
    try:
        v = Path(DATA_DIR).resolve()
        if r == v or v in r.parents:
            return "JARVIS veri klasörü"
    except Exception:
        pass
    return None


def _yedek_icinde(p: Path) -> bool:
    try:
        return _yedek_dizini().resolve() in p.resolve().parents
    except Exception:
        return False


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for blok in iter(lambda: f.read(1 << 20), b""):
            h.update(blok)
    return h.hexdigest()


def _var(p: Path) -> bool:
    return os.path.lexists(str(p))


# ---- Windows duvar kağıdı (testte taklit edilir) -----------------------------------------------------
def _duvar_kagidi_oku() -> str:
    import ctypes

    tampon = ctypes.create_unicode_buffer(520)
    ctypes.windll.user32.SystemParametersInfoW(0x73, 520, tampon, 0)
    return tampon.value


def _duvar_kagidi_yaz(yol: str) -> bool:
    import ctypes

    return bool(ctypes.windll.user32.SystemParametersInfoW(0x14, 0, yol, 0x01 | 0x02))


# ---- geri alma işleyicileri: (tamam_mi, mesaj) ------------------------------------------------------
def _ciftleri(a: dict) -> list[tuple[str, str]]:
    if isinstance(a.get("ciftler"), list):
        return [(str(c[0]), str(c[1])) for c in a["ciftler"] if isinstance(c, (list, tuple)) and len(c) == 2]
    k = a.get("kaynak") or a.get("eski")
    h = a.get("hedef") or a.get("yeni")
    return [(str(k), str(h))] if k and h else []


def _geri_tasi(kid: str, a: dict) -> tuple[bool, str]:
    ciftler = _ciftleri(a)
    if not ciftler:
        return False, "Yapılamadı: kayıtta taşıma bilgisi yok."
    tamam, cakisma, eksik, hata = 0, [], [], []
    for kaynak, hedef in reversed(ciftler):
        k, h = Path(kaynak), Path(hedef)
        try:
            if _var(k) and not _var(h):
                tamam += 1  # zaten geri alınmış
                continue
            if not _var(h):
                eksik.append(h.name)
                continue
            if _var(k):
                cakisma.append(k.name)
                continue
            n = _yasak_neden(k) or _yasak_neden(h)
            if n:
                hata.append(f"{k.name}: {n}")
                continue
            k.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(h), str(k))
            if _var(k) and not _var(h):
                tamam += 1
            else:
                hata.append(f"{k.name} doğrulanamadı")
        except Exception as exc:
            hata.append(f"{k.name}: {type(exc).__name__}")
    toplam = len(ciftler)
    notlar = []
    if cakisma:
        notlar.append(f"{len(cakisma)} dosyanın eski yerinde aynı adla başka bir şey var, üzerine yazılmadı ({', '.join(cakisma[:3])})")
    if eksik:
        notlar.append(f"{len(eksik)} dosya şu an bulunamadı ({', '.join(eksik[:3])})")
    notlar += hata[:3]
    if tamam == toplam:
        return True, f"{toplam} öğe eski yerine geri getirildi ve doğrulandı."
    return False, f"{tamam} öğe geri getirildi, {toplam - tamam} öğe getirilemedi: {'; '.join(notlar)}."


def _geri_olustur(kid: str, a: dict) -> tuple[bool, str]:
    yol = a.get("yol")
    if not yol:
        return False, "Yapılamadı: kayıtta yol yok."
    p = Path(str(yol))
    if not _var(p):
        return True, f"{p.name} zaten yok; oluşturma geri alınmış sayıldı."
    n = _yasak_neden(p)
    if n:
        return False, f"Yapılamadı: {p.name} {n} içinde, dokunulmadı."
    d = _yedek_dizini()
    d.mkdir(parents=True, exist_ok=True)
    hedef = d / f"{kid}_{p.name}"
    if _var(hedef):
        return False, "Yapılamadı: yedek klasöründe aynı adlı bir öğe var, üzerine yazılmadı."
    shutil.move(str(p), str(hedef))
    if not _var(p) and _var(hedef):
        return True, f"{p.name} kaldırıldı (kalıcı silinmedi, yedek klasörüne taşındı) ve doğrulandı."
    return False, "Doğrulanamadı: taşıma sonrası durum beklenen gibi değil."


def _geri_yaz(kid: str, a: dict) -> tuple[bool, str]:
    yol = a.get("yol")
    if not yol:
        return False, "Yapılamadı: kayıtta yol yok."
    p = Path(str(yol))
    n = _yasak_neden(p)
    if n:
        return False, f"Yapılamadı: {p.name} {n} içinde, dokunulmadı."
    yedek = a.get("onceki_yedek")
    if not yedek:
        return _geri_olustur(kid, a)  # dosya yazmadan önce yoktu: kaldır
    y = Path(str(yedek))
    if not _yedek_icinde(y) or not y.is_file():
        return False, "Yapılamadı: önceki içeriğin yedeği bulunamadı."
    yazilan = a.get("yazilan_sha256")
    if not p.is_file():
        return False, f"Yapılamadı: {p.name} artık yok; yedek yerinde duruyor, üzerine bir şey yazılmadı."
    if yazilan and _sha(p) != yazilan:
        return False, f"Yapılamadı: {p.name} yazıldıktan sonra başka biçimde değiştirilmiş, değişiklikleri ezmemek için dokunulmadı."
    shutil.copy2(str(y), str(p))
    beklenen = a.get("onceki_sha256") or _sha(y)
    if _sha(p) == beklenen:
        return True, f"{p.name} yazmadan önceki içeriğine döndürüldü ve içerik özeti doğrulandı."
    return False, f"Doğrulanamadı: {p.name} geri yüklendi ama içerik özeti eşleşmedi."


def _geri_duvar(kid: str, a: dict) -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Yapılamadı: Bu özellik yalnız Windows'ta çalışır."
    onceki = str(a.get("onceki") or "")
    if not onceki:
        return False, "Yapılamadı: önceki duvar kağıdı kayda geçmemiş, geri alınamaz."
    if not Path(onceki).is_file():
        return False, "Yapılamadı: önceki duvar kağıdı dosyası artık yok."
    if not _duvar_kagidi_yaz(onceki):
        return False, "Yapılamadı: Windows duvar kağıdı değişikliğini kabul etmedi."
    simdi = _duvar_kagidi_oku()
    if simdi and os.path.normcase(os.path.normpath(simdi)) == os.path.normcase(os.path.normpath(onceki)):
        return True, "Önceki duvar kağıdı geri yüklendi ve sistemden geri okunarak doğrulandı."
    return False, "Doğrulanamadı: duvar kağıdı ayarlandı ama sistemden okunan yol eşleşmedi."


def _geri_sil(kid: str, a: dict) -> tuple[bool, str]:
    orijinal, yedek = a.get("orijinal"), a.get("yedek")
    if not orijinal or not yedek:
        return False, "Yapılamadı: kayıtta yol bilgisi eksik."
    o, y = Path(str(orijinal)), Path(str(yedek))
    if not _yedek_icinde(y):
        return False, "Yapılamadı: yedek yolu yedek klasörünün dışında, güvenlik için dokunulmadı."
    if _var(o) and not _var(y):
        return True, f"{o.name} zaten yerinde."
    if not _var(y):
        return False, "Yapılamadı: yedek bulunamadı."
    if _var(o):
        return False, f"Yapılamadı: {o} yolunda zaten bir şey var, üzerine yazılmadı; yedek {y} konumunda duruyor."
    n = _yasak_neden(o)
    if n:
        return False, f"Yapılamadı: {o.name} {n} içine geri konamaz."
    o.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(y), str(o))
    if _var(o) and not _var(y):
        return True, f"{o.name} geri getirildi ve doğrulandı."
    return False, "Doğrulanamadı: geri taşıma sonrası durum beklenen gibi değil."


_ISLEYICI = {"tasi": _geri_tasi, "yeniden_adlandir": _geri_tasi, "olustur": _geri_olustur, "yaz": _geri_yaz,
             "duvar_kagidi": _geri_duvar, "sil_cop": _geri_sil}


def _tanim(k: dict) -> str:
    a = k.get("ayrinti", {})
    tur = k.get("tur")
    if tur in ("tasi", "yeniden_adlandir"):
        c = _ciftleri(a)
        if len(c) == 1:
            return f"{Path(c[0][0]).name} için {TUR_ADI[tur]}"
        return f"{len(c)} öğe için {TUR_ADI.get(tur, tur)}"
    if tur in ("olustur", "yaz"):
        return f"{Path(str(a.get('yol', '?'))).name} için {TUR_ADI[tur]}"
    if tur == "sil_cop":
        return f"{Path(str(a.get('orijinal', '?'))).name} {TUR_ADI[tur]}"
    return TUR_ADI.get(tur, str(tur))


def _geri_al(k: dict) -> str:
    isleyici = _ISLEYICI.get(k.get("tur"))
    if isleyici is None:
        return f"Yapılamadı: '{k.get('tur')}' türü geri alınamıyor."
    if k.get("geri_alindi"):
        return f"Yapılamadı: {k['id']} kaydı zaten geri alınmış."
    try:
        tamam, mesaj = isleyici(k["id"], k["ayrinti"])
    except Exception as exc:
        return f"Yapılamadı: geri alma sırasında hata oldu ({type(exc).__name__}); durum doğrulanamadı."
    if tamam:
        isaret = _isaretle(k["id"])
        return f"Tamamlandı: {_tanim(k)} geri alındı. {mesaj}" + ("" if isaret else " Uyarı: kayıt geri alındı olarak işaretlenemedi.")
    basla = "Doğrulanamadı" if mesaj.startswith("Doğrulanamadı") else "Yapılamadı"
    govde = mesaj.split(": ", 1)[1] if mesaj.startswith(("Doğrulanamadı: ", "Yapılamadı: ")) else mesaj
    return f"{basla}: {_tanim(k)} tam geri alınamadı. {govde}"


def _listele(p: dict) -> str:
    try:
        adet = max(1, min(50, int(p.get("adet") or 10)))
    except (TypeError, ValueError):
        adet = 10
    kayitlar = _kayitlari_oku()
    if not kayitlar:
        return "Tamamlandı: geri alma günlüğü boş, geri alınabilecek kayıt yok."
    son = kayitlar[-adet:][::-1]
    satirlar = []
    for i, k in enumerate(son, 1):
        durum = "geri alınmış" if k.get("geri_alindi") else "geri alınabilir"
        satirlar.append(f"{i}) kimlik {k['id']}, {str(k.get('zaman', ''))[:16].replace('T', ' ')}, {_tanim(k)}, {durum}")
    bekleyen = sum(1 for k in kayitlar if not k.get("geri_alindi"))
    return f"Tamamlandı: toplam {len(kayitlar)} kayıt, {bekleyen} tanesi geri alınabilir. Son {len(son)} kayıt:\n" + "\n".join(satirlar)


def _son(p: dict) -> str:
    for k in reversed(_kayitlari_oku()):
        if not k.get("geri_alindi"):
            return _geri_al(k)
    return "Tamamlandı: geri alınacak kayıt yok."


def _no(p: dict) -> str:
    kimlik = str(p.get("no") or "").strip()
    if not kimlik:
        return "Yapılamadı: geri alınacak kayıt kimliği gerekli; önce listele ile bak."
    kayitlar = _kayitlari_oku()
    tam = [k for k in kayitlar if k["id"] == kimlik]
    adaylar = tam or [k for k in kayitlar if k["id"].startswith(kimlik)]
    if not adaylar:
        return f"Yapılamadı: {kimlik} kimlikli kayıt bulunamadı."
    if len(adaylar) > 1:
        return f"Yapılamadı: {kimlik} birden fazla kayıtla eşleşiyor, kimliği uzat."
    return _geri_al(adaylar[0])


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "").strip().lower()
        if islem == "listele":
            return _listele(p)
        if islem == "son":
            return _son(p)
        if islem == "no":
            return _no(p)
        return "Yapılamadı: geçerli bir işlem belirtilmedi. İşlemler: listele, son, no."
    except Exception as exc:
        return f"Yapılamadı: işlem tamamlanamadı ({type(exc).__name__})."
