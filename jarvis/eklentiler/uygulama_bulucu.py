"""Uygulama bulucu: Başlat Menüsü kısayolları ve Store uygulamalarını (AUMID) bulur, çok dilli takma adlarla ve bulanık eşleşmeyle eşler, açar; zaten çalışıyorsa ikinci kopya açmaz, penceresini öne getirir.

Uyarlama: FatihMakes/Mark-LVIII actions/open_app.py + core/installed_apps.py (CC BY-NC 4.0); değişiklikler: yalnız Windows, çekirdek bağımlılıkları atıldı, Başlat Menüsü .lnk + Get-StartApps okuması stdlib ile yeniden yazıldı, takma ad tablosu, belirsizse sorma ve 'çalışıyorsa öne getir' kuralı eklendi.
"""

from __future__ import annotations

import difflib
import json
import os
import re
import sys

PLUGIN = {
    "name": "uygulama_bulucu",
    "description": (
        "Windows'ta kurulu programları bulur ve açar. islem=bul: adı (Türkçe, İngilizce, Almanca, İspanyolca takma adlar dahil) kurulu programlarla eşleştirir, eşleşmeleri ve güven puanını söyler. "
        "islem=ac: programı açar; zaten çalışıyorsa ikinci kopya açmaz, mevcut penceresini öne getirir; eşleşme belirsizse tahmin yürütmez, adayları sorar. "
        "islem=listele: kurulu programları sayar ve örnek adları verir (filtre verilebilir). "
        "Örnekler: 'hesap makinesini aç', 'vs code var mı', 'Taschenrechner', 'kurulu programlarda foto geçenleri say'. Yalnız Windows'ta çalışır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["bul", "ac", "listele"], "description": "bul, ac ya da listele."},
            "ad": {"type": "string", "description": "Programın adı ya da takma adı. Adaylardan biri seçildiyse onun tam adı."},
            "filtre": {"type": "string", "description": "listele için ad içinde aranacak parça."},
        },
        "required": ["islem"],
    },
}

WIN_ONLY = "Bu özellik yalnız Windows'ta çalışır."
_TR = str.maketrans({"İ": "i", "I": "i", "ı": "i", "ş": "s", "Ş": "s", "ç": "c", "Ç": "c", "ğ": "g", "Ğ": "g", "ö": "o", "Ö": "o", "ü": "u", "Ü": "u", "é": "e", "á": "a", "í": "i", "ó": "o", "ú": "u", "ñ": "n", "ä": "a", "ß": "ss"})

GRUPLAR = [
    ["hesap makinesi", "hesap makinasi", "calculator", "taschenrechner", "calculadora", "calculatrice", "calcolatrice", "calc"],
    ["visual studio code", "vs code", "vscode", "vs kod"],
    ["not defteri", "notepad", "bloc de notas", "editor", "notizblock"],
    ["paint", "mspaint", "boya"],
    ["dosya gezgini", "file explorer", "explorer", "datei explorer", "explorador de archivos", "windows explorer"],
    ["denetim masasi", "control panel", "systemsteuerung", "panel de control"],
    ["gorev yoneticisi", "task manager", "taskmgr", "task manager", "administrador de tareas", "task-manager"],
    ["ayarlar", "settings", "einstellungen", "configuracion"],
    ["komut istemi", "command prompt", "cmd", "eingabeaufforderung", "simbolo del sistema"],
    ["windows powershell", "powershell"],
    ["terminal", "windows terminal"],
    ["google chrome", "chrome", "krom"],
    ["microsoft edge", "edge"],
    ["mozilla firefox", "firefox"],
    ["microsoft word", "word"],
    ["microsoft excel", "excel"],
    ["microsoft powerpoint", "powerpoint", "power point"],
    ["microsoft outlook", "outlook"],
    ["takvim", "calendar", "kalender", "calendario"],
    ["saat", "clock", "alarms clock", "uhr", "reloj"],
    ["fotograflar", "photos", "fotos", "microsoft photos"],
    ["kamera", "camera"],
    ["posta", "mail", "correo"],
    ["haritalar", "maps", "karten", "mapas"],
    ["ekran alintisi araci", "snipping tool", "ausschneidetool", "recortes"],
    ["whatsapp", "vatsap"],
    ["spotify"],
    ["discord"],
]


def katla(s) -> str:
    t = str(s or "").translate(_TR).lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def esdegerler(ad: str) -> list:
    """Adın kendisi ve (varsa) takma ad grubundaki tüm eşdeğerleri; katlanmış."""
    k = katla(ad)
    sonuc = [k] if k else []
    for g in GRUPLAR:
        gk = [katla(x) for x in g]
        if k in gk:
            sonuc += [x for x in gk if x not in sonuc]
    return sonuc


def puanla(sorgu: str, uygulama_adi: str) -> int:
    """0-100. 100 = aynı ad; 92 = takma ad eşleşmesi; altı parça/bulanık."""
    ad = katla(uygulama_adi)
    if not ad or not katla(sorgu):
        return 0
    sorgular = esdegerler(sorgu)
    en = 0
    for i, q in enumerate(sorgular):
        taban = 100 if i == 0 else 92
        if q == ad:
            en = max(en, taban)
            continue
        qk, ak = q.split(), ad.split()
        if qk and all(w in ak for w in qk):
            en = max(en, min(taban, 85))
        elif len(q) >= 4 and q in ad:
            en = max(en, min(taban, 78))
        elif len(ad) >= 4 and ad in q:
            en = max(en, 70)
        oran = difflib.SequenceMatcher(None, q, ad).ratio()
        if oran >= 0.6:
            en = max(en, int(oran * 80))
    return en


def siralama(sorgu: str, uygulamalar: list) -> list:
    """[(puan, uygulama)] iyiden kötüye; 50 altı atılır."""
    sonuc = [(puanla(sorgu, a["ad"]), a) for a in uygulamalar]
    sonuc = [x for x in sonuc if x[0] >= 50]
    sonuc.sort(key=lambda x: (-x[0], len(x[1]["ad"])))
    # aynı ad birden çok kaynaktan gelebilir: tekilleştir
    gorulen, tekil = set(), []
    for pn, a in sonuc:
        k = katla(a["ad"])
        if k not in gorulen:
            gorulen.add(k)
            tekil.append((pn, a))
    return tekil


def karar(sirali: list) -> tuple:
    """('kesin', uyg) | ('belirsiz', [uyg..]) | ('yok', None)."""
    if not sirali:
        return "yok", None
    ilk = sirali[0][0]
    ikinci = sirali[1][0] if len(sirali) > 1 else 0
    if ilk >= 90 and ilk - ikinci >= 10:
        return "kesin", sirali[0][1]
    if ilk >= 85 and len(sirali) == 1:
        return "kesin", sirali[0][1]
    return "belirsiz", [a for _p, a in sirali[:4]]


def startapps_ayristir(metin: str) -> list:
    out = []
    try:
        satirlar = json.loads(metin or "[]")
    except ValueError:
        return out
    if isinstance(satirlar, dict):
        satirlar = [satirlar]
    for r in satirlar if isinstance(satirlar, list) else []:
        if not isinstance(r, dict):
            continue
        ad, aid = str(r.get("Name") or "").strip(), str(r.get("AppID") or "").strip()
        if ad and aid and not re.match(r"https?://", aid, re.I):
            out.append({"ad": ad, "tur": "aumid", "hedef": aid})
    return out


def lnk_tara(klasorler: list) -> list:
    out = []
    for kl in klasorler:
        if not kl or not os.path.isdir(kl):
            continue
        for kok, _d, dosyalar in os.walk(kl):
            for f in dosyalar:
                if not f.lower().endswith(".lnk"):
                    continue
                ad = f[:-4]
                dusuk = ad.lower()
                if "uninstall" in dusuk or "kaldır" in dusuk or "kaldir" in dusuk:
                    continue
                out.append({"ad": ad, "tur": "lnk", "hedef": os.path.join(kok, f)})
    return out


def pencere_eslesir(uyg_adi: str, hedef_exe: str, pen: dict) -> bool:
    """Çalışan pencere bu uygulamaya ait mi: exe adı aynı ya da başlık adla birebir ya da " - ad" ile bitmeli (gevşek içerme yok)."""
    exe = str(pen.get("exe") or "").lower()
    if hedef_exe and exe == hedef_exe.lower():
        return True
    ad, baslik = katla(uyg_adi), katla(pen.get("baslik"))
    if not ad or not baslik:
        return False
    return baslik == ad or baslik.endswith(" " + ad)


def aday_cumlesi(adaylar: list) -> str:
    return ", ".join(a["ad"] for a in adaylar)


# ---- Windows katmanı --------------------------------------------------------------------------
def _okunan_uygulamalar() -> list:
    import subprocess

    liste = []
    klasorler = [os.path.join(os.environ.get("ProgramData", ""), "Microsoft", "Windows", "Start Menu", "Programs"),
                 os.path.join(os.environ.get("APPDATA", ""), "Microsoft", "Windows", "Start Menu", "Programs")]
    liste += lnk_tara(klasorler)
    try:
        cikti = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | Select-Object Name,AppID | ConvertTo-Json -Compress"],
            capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        liste += startapps_ayristir(cikti.stdout.decode("utf-8", "replace"))
    except Exception:
        pass
    return liste


def _lnk_hedef_exe(yol: str) -> str:
    import subprocess

    try:
        komut = "(New-Object -ComObject WScript.Shell).CreateShortcut($args[0]).TargetPath"
        c = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", komut, yol], capture_output=True, timeout=10,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return os.path.basename(c.stdout.decode("utf-8", "replace").strip())
    except Exception:
        return ""


def _pencereler() -> list:
    import ctypes
    from ctypes import wintypes

    u = ctypes.WinDLL("user32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    vp = ctypes.c_void_p
    cb_t = ctypes.WINFUNCTYPE(wintypes.BOOL, vp, wintypes.LPARAM)
    u.EnumWindows.argtypes = [cb_t, wintypes.LPARAM]
    u.IsWindowVisible.argtypes = [vp]
    u.GetWindowTextW.argtypes = [vp, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [vp, ctypes.POINTER(wintypes.DWORD)]
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = vp
    k.CloseHandle.argtypes = [vp]
    k.QueryFullProcessImageNameW.argtypes = [vp, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    ben = os.getpid()
    out = []

    def ziyaret(hwnd, _lp):
        try:
            if not u.IsWindowVisible(hwnd):
                return True
            b = ctypes.create_unicode_buffer(512)
            u.GetWindowTextW(hwnd, b, 512)
            if not b.value.strip():
                return True
            pid = wintypes.DWORD(0)
            u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == ben:
                return True
            exe = ""
            h = k.OpenProcess(0x1000, False, pid.value)
            if h:
                try:
                    yol = ctypes.create_unicode_buffer(520)
                    n = wintypes.DWORD(520)
                    if k.QueryFullProcessImageNameW(h, 0, yol, ctypes.byref(n)):
                        exe = os.path.basename(yol.value)
                finally:
                    k.CloseHandle(h)
            out.append({"hwnd": int(hwnd), "baslik": b.value.strip(), "exe": exe, "pid": int(pid.value)})
        except Exception:
            pass
        return True

    cb = cb_t(ziyaret)
    u.EnumWindows(cb, 0)
    return out


def _one_getir(hwnd: int) -> bool:
    import ctypes
    import time

    u = ctypes.WinDLL("user32", use_last_error=True)
    vp = ctypes.c_void_p
    u.IsIconic.argtypes = [vp]
    u.ShowWindow.argtypes = [vp, ctypes.c_int]
    u.SetForegroundWindow.argtypes = [vp]
    u.GetForegroundWindow.restype = vp
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
    u.SetForegroundWindow(hwnd)
    time.sleep(0.3)
    return int(u.GetForegroundWindow() or 0) == hwnd


def _baslat(uyg: dict) -> None:
    import subprocess

    if uyg["tur"] == "lnk":
        os.startfile(uyg["hedef"])  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + uyg["hedef"]])


def _ac(uyg: dict) -> str:
    import time

    hedef_exe = _lnk_hedef_exe(uyg["hedef"]) if uyg["tur"] == "lnk" else ""
    for pen in _pencereler():
        if pencere_eslesir(uyg["ad"], hedef_exe, pen):
            if _one_getir(pen["hwnd"]):
                return f"Tamamlandı: {uyg['ad']} zaten çalışıyordu, ikinci kopya açmadım; penceresi öne getirildi."
            return f"Doğrulanamadı: {uyg['ad']} zaten çalışıyor, ikinci kopya açmadım ama penceresi öne gelmedi; Windows izin vermemiş olabilir."
    _baslat(uyg)
    for _ in range(14):
        time.sleep(0.5)
        for pen in _pencereler():
            if pencere_eslesir(uyg["ad"], hedef_exe, pen):
                return f"Tamamlandı: {uyg['ad']} açıldı, penceresi görüldü."
    return f"Doğrulanamadı: {uyg['ad']} için başlatma komutu verildi ama 7 saniye içinde penceresi görünmedi."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "").strip().lower()
        if islem not in ("bul", "ac", "listele"):
            return "Geçerli bir işlem belirlenemedi."
        if sys.platform != "win32":
            return WIN_ONLY
        ad = str(p.get("ad") or "").strip()
        apps = _okunan_uygulamalar()
        if not apps:
            return "Yapılamadı: kurulu program listesi okunamadı."
        if islem == "listele":
            f = katla(p.get("filtre"))
            adlar = sorted({a["ad"] for a in apps if not f or f in katla(a["ad"])}, key=str.lower)
            if not adlar:
                return "Tamamlandı: filtreye uyan program yok."
            return f"Tamamlandı: {len(adlar)} program var. Örnekler: " + ", ".join(adlar[:15]) + "."
        if not ad:
            return "Hangi programı? Bir ad söylemelisin."
        sirali = siralama(ad, apps)
        k, sonuc = karar(sirali)
        if islem == "bul":
            if not sirali:
                return f"Tamamlandı: '{ad}' için kurulu program bulamadım."
            return "Tamamlandı: " + ", ".join(f"{a['ad']} güven yüzde {pn}" for pn, a in sirali[:5]) + "."
        if k == "yok":
            return f"Yapılamadı: '{ad}' adlı kurulu program bulamadım, hiçbir şey açmadım."
        if k == "belirsiz":
            return f"Yapılamadı: '{ad}' belirsiz, tahminle açmadım. Hangisi: {aday_cumlesi(sonuc)}?"
        return _ac(sonuc)
    except Exception as exc:
        return f"Yapılamadı: uygulama işlemi tamamlanamadı ({type(exc).__name__})."
