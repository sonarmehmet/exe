"""Pencere yönetimi: listele, küçült, büyüt, geri yükle, sola/sağa yasla, öne al, monitöre taşı, dışındakileri nazikçe kapat, uygulama başına ses (S068).

Uyarlama: FatihMakes/Mark-LVIII actions/window_control.py + core/platform_support.py (CC BY-NC 4.0); değişiklikler: PyQt6/çekirdek bağımlılıkları atıldı, yalnız ctypes user32 ile yeniden yazıldı, asistanın kendi süreç ağacı korumalı, her değişiklik geri okunur, kapatma için gerçek MessageBox onayı eklendi.
"""

from __future__ import annotations

import json
import os
import sys

PLUGIN = {
    "name": "pencere_yonetimi",
    "description": (
        "Windows pencerelerini yönetir. islem=listele: açık pencereleri sayar. kucult, buyut, geri_yukle, sola_yasla, saga_yasla, odakla: bir uygulamanın pencerelerinde (ad verilirse) ya da asistan dışındaki en öndeki pencerede işlem yapar. "
        "monitore_tasi: pencereyi sonraki, onceki ya da numaralı monitöre taşır. disindakileri_kapat: adı verilen uygulama dışındaki pencereleri, kullanıcı ekrandaki onay kutusuna tıklarsa, nazikçe kapatır. "
        "uygulama_sesi: bir uygulamanın kendi ses düzeyini okur ya da ayarlar (pycaw gerekir). "
        "Örnekler: 'Chrome'u sola yasla', 'bu pencereyi ikinci monitöre taşı', 'Excel'i küçült', 'Word dışındakileri kapat', 'Spotify sesini yüzde 30 yap'. "
        "Asistanın kendi penceresi hiçbir zaman hedef olmaz. Yalnız Windows'ta çalışır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["listele", "kucult", "buyut", "geri_yukle", "sola_yasla", "saga_yasla", "odakla", "monitore_tasi", "disindakileri_kapat", "uygulama_sesi"], "description": "Yapılacak işlem."},
            "ad": {"type": "string", "description": "Uygulama adı ya da pencere başlığından bir parça (örn. chrome, excel). Boşsa asistan dışındaki en öndeki pencere."},
            "monitor": {"type": "string", "description": "monitore_tasi için: sonraki, onceki ya da 1 tabanlı monitör numarası."},
            "ses_yuzde": {"type": "number", "description": "uygulama_sesi için hedef ses düzeyi, 0-100. Boşsa yalnız mevcut düzey okunur."},
        },
        "required": ["islem"],
    },
}

WIN_ONLY = "Bu özellik yalnız Windows'ta çalışır."
KABUK_SINIFLARI = {"progman", "shell_traywnd", "workerw", "shell_secondarytraywnd", "windows.ui.core.corewindow"}
KORUNAN_EXE = {"jarvis.exe", "python.exe", "pythonw.exe", "py.exe", "pyw.exe"}
DURAK_EXE = {"explorer.exe", "services.exe", "svchost.exe", "winlogon.exe", "userinit.exe", "wininit.exe", "system", "csrss.exe", "smss.exe"}

_TR = str.maketrans({"İ": "i", "I": "i", "ı": "i", "ş": "s", "Ş": "s", "ç": "c", "Ç": "c", "ğ": "g", "Ğ": "g", "ö": "o", "Ö": "o", "ü": "u", "Ü": "u"})


def katla(s) -> str:
    return str(s or "").translate(_TR).lower().strip()


# ---- platformdan bağımsız saf mantık ----------------------------------------------------------
def agac_pidleri(surecler: dict, ben: int) -> set:
    """surecler: {pid: (ana_pid, exe_adı)}. Kendisi, torunları ve (kabuk/servis durağına kadar) ataları."""
    sonuc = {ben}
    cocuklar: dict = {}
    for pid, (ana, _ad) in surecler.items():
        cocuklar.setdefault(ana, []).append(pid)
    yigin = [ben]
    while yigin:
        p = yigin.pop()
        for c in cocuklar.get(p, []):
            if c not in sonuc:
                sonuc.add(c)
                yigin.append(c)
    p = ben
    for _ in range(32):
        kayit = surecler.get(p)
        if not kayit:
            break
        ana = kayit[0]
        ana_k = surecler.get(ana)
        if not ana_k or ana == p or ana in sonuc or str(ana_k[1]).lower() in DURAK_EXE:
            break
        sonuc.add(ana)
        p = ana
    return sonuc


def korunan_mu(pen: dict, yasak_pidler: set) -> bool:
    exe = str(pen.get("exe") or "").lower()
    if pen.get("pid") in yasak_pidler or exe in KORUNAN_EXE:
        return True
    return "jarvis" in katla(pen.get("baslik"))


def ad_eslesir(ad: str, exe: str, baslik: str) -> bool:
    a = katla(ad)
    if not a:
        return False
    kok = katla(exe)
    if kok.endswith(".exe"):
        kok = kok[:-4]
    return a == kok or (len(a) >= 3 and (a in kok or a in katla(baslik)))


def hedefleri_sec(pencereler: list, ad: str, yasak_pidler: set) -> tuple:
    """(hedefler, mesaj). pencereler ön sıradan arkaya doğru."""
    if ad and str(ad).strip():
        eslesen = [p for p in pencereler if ad_eslesir(ad, p.get("exe"), p.get("baslik"))]
        serbest = [p for p in eslesen if not korunan_mu(p, yasak_pidler)]
        if not serbest:
            if eslesen:
                return [], "Bu pencere asistanın kendisine ait, ona dokunmam."
            return [], f"'{ad}' adıyla açık bir pencere bulamadım."
        return serbest, ""
    serbest = [p for p in pencereler if not korunan_mu(p, yasak_pidler)]
    if not serbest:
        return [], "Asistan dışında açık pencere bulamadım."
    return serbest[:1], ""


def sol_alan(w: tuple) -> tuple:
    l, t, r, b = w
    return (l, t, l + (r - l) // 2, b)


def sag_alan(w: tuple) -> tuple:
    l, t, r, b = w
    return (l + (r - l) // 2, t, r, b)


def monitor_sec(mevcut: int, adet: int, istek: str) -> tuple:
    """(indeks 0 tabanlı | None, hata)."""
    if adet < 1:
        return None, "Monitör bilgisi okunamadı."
    s = katla(istek)
    if s in ("sonraki", "sonra", "next", "diger", "digeri"):
        if adet < 2:
            return None, "Yalnız bir monitör var, taşınacak yer yok."
        return (mevcut + 1) % adet, ""
    if s in ("onceki", "once", "prev", "previous"):
        if adet < 2:
            return None, "Yalnız bir monitör var, taşınacak yer yok."
        return (mevcut - 1) % adet, ""
    try:
        n = int(float(s.replace(",", ".")))
    except ValueError:
        return None, "Monitör için sonraki, önceki ya da bir numara söylemelisin."
    if n < 1 or n > adet:
        return None, f"{n}. monitör yok; bağlı monitör sayısı {adet}."
    return n - 1, ""


def goreli_tasi(rect: tuple, eski: tuple, yeni: tuple) -> tuple:
    """Pencereyi eski çalışma alanındaki göreli yerine yeni alanda koyar, sığmıyorsa küçültür."""
    l, t, r, b = rect
    ew, eh = max(1, eski[2] - eski[0]), max(1, eski[3] - eski[1])
    nw, nh = yeni[2] - yeni[0], yeni[3] - yeni[1]
    w = min(r - l, nw)
    h = min(b - t, nh)
    x = yeni[0] + int(round((l - eski[0]) / ew * nw))
    y = yeni[1] + int(round((t - eski[1]) / eh * nh))
    x = max(yeni[0], min(x, yeni[2] - w))
    y = max(yeni[1], min(y, yeni[3] - h))
    return (x, y, x + w, y + h)


def yakin_mi(a: tuple, b: tuple, tol: int = 24) -> bool:
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def kisa_liste(adlar: list, en_cok: int = 12) -> str:
    adlar = [str(a) for a in adlar]
    if len(adlar) <= en_cok:
        return ", ".join(adlar)
    return ", ".join(adlar[:en_cok]) + f" ve {len(adlar) - en_cok} tane daha"


# ---- Windows katmanı (Linux'ta çalıştırılamaz) -----------------------------------------------
_API = {}


def _api():
    if _API:
        return _API
    import ctypes
    from ctypes import wintypes

    u = ctypes.WinDLL("user32", use_last_error=True)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        dwm = ctypes.WinDLL("dwmapi")
    except OSError:
        dwm = None
    vp = ctypes.c_void_p

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT), ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD), ("cntThreads", wintypes.DWORD),
                    ("th32ParentProcessID", wintypes.DWORD), ("pcPriClassBase", wintypes.LONG), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", wintypes.WCHAR * 260)]

    ENUMWIN = ctypes.WINFUNCTYPE(wintypes.BOOL, vp, wintypes.LPARAM)
    ENUMMON = ctypes.WINFUNCTYPE(wintypes.BOOL, vp, vp, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    u.EnumWindows.argtypes = [ENUMWIN, wintypes.LPARAM]
    u.IsWindowVisible.argtypes = [vp]
    u.IsWindow.argtypes = [vp]
    u.IsIconic.argtypes = [vp]
    u.IsZoomed.argtypes = [vp]
    u.GetWindowTextW.argtypes = [vp, wintypes.LPWSTR, ctypes.c_int]
    u.GetClassNameW.argtypes = [vp, wintypes.LPWSTR, ctypes.c_int]
    u.GetWindowLongW.argtypes = [vp, ctypes.c_int]
    u.GetWindowThreadProcessId.argtypes = [vp, ctypes.POINTER(wintypes.DWORD)]
    u.GetWindowRect.argtypes = [vp, ctypes.POINTER(wintypes.RECT)]
    u.ShowWindow.argtypes = [vp, ctypes.c_int]
    u.SetWindowPos.argtypes = [vp, vp, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
    u.SetForegroundWindow.argtypes = [vp]
    u.GetForegroundWindow.restype = vp
    u.MonitorFromWindow.argtypes = [vp, wintypes.DWORD]
    u.MonitorFromWindow.restype = vp
    u.GetMonitorInfoW.argtypes = [vp, ctypes.POINTER(MONITORINFO)]
    u.EnumDisplayMonitors.argtypes = [vp, vp, ENUMMON, wintypes.LPARAM]
    u.PostMessageW.argtypes = [vp, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    u.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.OpenProcess.restype = vp
    k.CloseHandle.argtypes = [vp]
    k.QueryFullProcessImageNameW.argtypes = [vp, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.CreateToolhelp32Snapshot.restype = vp
    k.Process32FirstW.argtypes = [vp, ctypes.POINTER(PROCESSENTRY32W)]
    k.Process32NextW.argtypes = [vp, ctypes.POINTER(PROCESSENTRY32W)]
    k.GetCurrentThreadId.restype = wintypes.DWORD
    if dwm is not None:
        dwm.DwmGetWindowAttribute.argtypes = [vp, wintypes.DWORD, vp, wintypes.DWORD]
    _API.update(dict(ct=ctypes, wt=wintypes, u=u, k=k, dwm=dwm, MONITORINFO=MONITORINFO, PE=PROCESSENTRY32W, ENUMWIN=ENUMWIN, ENUMMON=ENUMMON))
    return _API


def _surecler() -> dict:
    a = _api()
    k, ct = a["k"], a["ct"]
    snap = k.CreateToolhelp32Snapshot(2, 0)
    sonuc: dict = {}
    if not snap or snap in (-1, 0xFFFFFFFFFFFFFFFF):
        return sonuc
    try:
        e = a["PE"]()
        e.dwSize = ct.sizeof(e)
        ok = k.Process32FirstW(snap, ct.byref(e))
        while ok:
            sonuc[int(e.th32ProcessID)] = (int(e.th32ParentProcessID), e.szExeFile)
            ok = k.Process32NextW(snap, ct.byref(e))
    finally:
        k.CloseHandle(snap)
    return sonuc


def _yasak_pidler() -> set:
    try:
        return agac_pidleri(_surecler(), os.getpid())
    except Exception:
        return {os.getpid()}


def _exe_adi(pid: int) -> str:
    a = _api()
    k, ct, wt = a["k"], a["ct"], a["wt"]
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    try:
        buf = ct.create_unicode_buffer(520)
        n = wt.DWORD(520)
        if k.QueryFullProcessImageNameW(h, 0, buf, ct.byref(n)):
            return os.path.basename(buf.value)
    finally:
        k.CloseHandle(h)
    return ""


def _pencereler() -> list:
    a = _api()
    u, ct, wt, dwm = a["u"], a["ct"], a["wt"], a["dwm"]
    sonuc: list = []

    def ziyaret(hwnd, _lp):
        try:
            if not u.IsWindowVisible(hwnd):
                return True
            if u.GetWindowLongW(hwnd, -20) & 0x80:  # WS_EX_TOOLWINDOW
                return True
            n = ct.create_unicode_buffer(512)
            u.GetWindowTextW(hwnd, n, 512)
            baslik = n.value.strip()
            if not baslik:
                return True
            c = ct.create_unicode_buffer(256)
            u.GetClassNameW(hwnd, c, 256)
            if c.value.lower() in KABUK_SINIFLARI:
                return True
            if dwm is not None:
                gizli = wt.DWORD(0)
                if dwm.DwmGetWindowAttribute(hwnd, 14, ct.byref(gizli), 4) == 0 and gizli.value:
                    return True
            pid = wt.DWORD(0)
            u.GetWindowThreadProcessId(hwnd, ct.byref(pid))
            sonuc.append({"hwnd": int(hwnd), "baslik": baslik, "pid": int(pid.value), "exe": _exe_adi(int(pid.value))})
        except Exception:
            pass
        return True

    cb = a["ENUMWIN"](ziyaret)
    u.EnumWindows(cb, 0)
    return sonuc


def _rect(hwnd: int) -> tuple:
    a = _api()
    r = a["wt"].RECT()
    a["u"].GetWindowRect(hwnd, a["ct"].byref(r))
    return (r.left, r.top, r.right, r.bottom)


def _kenar_payi(hwnd: int) -> tuple:
    """Görünmez gölge kenarları (Windows 10/11): (sol, üst, sağ, alt) payları."""
    a = _api()
    if a["dwm"] is None:
        return (0, 0, 0, 0)
    r = a["wt"].RECT()
    if a["dwm"].DwmGetWindowAttribute(hwnd, 9, a["ct"].byref(r), 16) != 0:
        return (0, 0, 0, 0)
    w = _rect(hwnd)
    return (r.left - w[0], r.top - w[1], w[2] - r.right, w[3] - r.bottom)


def _monitorler() -> list:
    """[(hmon, (izlenen alan), (çalışma alanı), birincil mi)] sol-üst sırasıyla."""
    a = _api()
    u, ct, wt = a["u"], a["ct"], a["wt"]
    sonuc: list = []

    def ziyaret(hmon, _dc, _rc, _lp):
        info = a["MONITORINFO"]()
        info.cbSize = ct.sizeof(info)
        if u.GetMonitorInfoW(hmon, ct.byref(info)):
            m, w = info.rcMonitor, info.rcWork
            sonuc.append((int(hmon), (m.left, m.top, m.right, m.bottom), (w.left, w.top, w.right, w.bottom), bool(info.dwFlags & 1)))
        return True

    cb = a["ENUMMON"](ziyaret)
    u.EnumDisplayMonitors(None, None, cb, 0)
    sonuc.sort(key=lambda m: (m[1][0], m[1][1]))
    return sonuc


def _monitor_indeksi(hwnd: int, monitorler: list) -> int:
    hm = int(_api()["u"].MonitorFromWindow(hwnd, 2) or 0)
    for i, m in enumerate(monitorler):
        if m[0] == hm:
            return i
    return 0


def _yerlestir(hwnd: int, alan: tuple) -> None:
    u = _api()["u"]
    if u.IsZoomed(hwnd) or u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
    ml, mt, mr, mb = _kenar_payi(hwnd)
    l, t, r, b = alan
    u.SetWindowPos(hwnd, None, l - ml, t - mt, (r - l) + ml + mr, (b - t) + mt + mb, 0x0004 | 0x0010)  # NOZORDER|NOACTIVATE


def _gercek_alan(hwnd: int) -> tuple:
    ml, mt, mr, mb = _kenar_payi(hwnd)
    l, t, r, b = _rect(hwnd)
    return (l + ml, t + mt, r - mr, b - mb)


def _one_getir(hwnd: int) -> bool:
    import time

    a = _api()
    u, k = a["u"], a["k"]
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)
    for _ in range(2):
        on = u.GetForegroundWindow()
        if on:
            pid = a["wt"].DWORD(0)
            t1 = u.GetWindowThreadProcessId(on, a["ct"].byref(pid))
            t0 = k.GetCurrentThreadId()
            u.AttachThreadInput(t0, t1, True)
            u.SetForegroundWindow(hwnd)
            u.AttachThreadInput(t0, t1, False)
        else:
            u.SetForegroundWindow(hwnd)
        time.sleep(0.25)
        if int(u.GetForegroundWindow() or 0) == hwnd:
            return True
    return False


def _tek_islem(islem: str, pen: dict, monitor: str) -> str:
    a = _api()
    u = a["u"]
    h = pen["hwnd"]
    ad = pen["baslik"][:60]
    if not u.IsWindow(h):
        return f"Yapılamadı: '{ad}' penceresi artık yok."
    if islem == "kucult":
        u.ShowWindow(h, 6)
        return f"Tamamlandı: '{ad}' küçültüldü." if u.IsIconic(h) else f"Doğrulanamadı: '{ad}' küçülmedi."
    if islem == "buyut":
        u.ShowWindow(h, 3)
        return f"Tamamlandı: '{ad}' büyütüldü." if u.IsZoomed(h) else f"Doğrulanamadı: '{ad}' büyümedi."
    if islem == "geri_yukle":
        u.ShowWindow(h, 9)
        ok = not u.IsIconic(h) and not u.IsZoomed(h)
        return f"Tamamlandı: '{ad}' eski boyutuna döndü." if ok else f"Doğrulanamadı: '{ad}' eski boyutuna dönmedi."
    if islem == "odakla":
        return f"Tamamlandı: '{ad}' öne geldi." if _one_getir(h) else f"Doğrulanamadı: '{ad}' öne gelmedi, Windows izin vermemiş olabilir."
    if islem in ("sola_yasla", "saga_yasla"):
        mons = _monitorler()
        if not mons:
            return "Yapılamadı: monitör bilgisi okunamadı."
        m = mons[_monitor_indeksi(h, mons)]
        hedef = sol_alan(m[2]) if islem == "sola_yasla" else sag_alan(m[2])
        _yerlestir(h, hedef)
        son = _gercek_alan(h)
        yon = "sola" if islem == "sola_yasla" else "sağa"
        if yakin_mi(son, hedef):
            return f"Tamamlandı: '{ad}' ekranın {yon} yarısına yaslandı."
        return f"Doğrulanamadı: '{ad}' tam oturmadı, taşınmadı ya da pencere en küçük boyutuna takıldı."
    if islem == "monitore_tasi":
        mons = _monitorler()
        mevcut = _monitor_indeksi(h, mons) if mons else 0
        yeni_i, hata = monitor_sec(mevcut, len(mons), monitor)
        if yeni_i is None:
            return "Yapılamadı: " + hata
        buyuk = bool(u.IsZoomed(h))
        if buyuk or u.IsIconic(h):
            u.ShowWindow(h, 9)
        r = _gercek_alan(h)
        yeni = goreli_tasi(r, mons[mevcut][2], mons[yeni_i][2])
        _yerlestir(h, yeni)
        if buyuk:
            u.ShowWindow(h, 3)
        son = _monitor_indeksi(h, mons)
        if son == yeni_i:
            return f"Tamamlandı: '{ad}' {yeni_i + 1}. monitöre taşındı."
        return f"Doğrulanamadı: '{ad}' taşınmadı, hâlâ {son + 1}. monitörde görünüyor."
    return "Geçerli bir işlem belirlenemedi."


def _onay_sor(metin: str) -> bool:
    """Gerçek Windows MessageBox'ı: Evet/Hayır, varsayılan Hayır, her zaman üstte."""
    if sys.platform != "win32":
        return False
    import ctypes

    sonuc = ctypes.windll.user32.MessageBoxW(None, metin, "JARVIS onayı", 0x4 | 0x20 | 0x100 | 0x10000 | 0x40000)
    return sonuc == 6


def _kapat_digerleri(ad: str) -> str:
    import time

    a = _api()
    u = a["u"]
    yasak = _yasak_pidler()
    tum = _pencereler()
    if ad and str(ad).strip():
        tut = [p for p in tum if ad_eslesir(ad, p["exe"], p["baslik"])]
        if not [p for p in tut if not korunan_mu(p, yasak)]:
            return f"Yapılamadı: '{ad}' adıyla açık pencere yok; hiçbir şey kapatmadım."
    else:
        serbest = [p for p in tum if not korunan_mu(p, yasak)]
        if not serbest:
            return "Yapılamadı: asistan dışında pencere yok."
        tut = serbest[:1]
    tut_idler = {p["hwnd"] for p in tut}
    kapanacak = [p for p in tum if p["hwnd"] not in tut_idler and not korunan_mu(p, yasak)]
    if not kapanacak:
        return "Tamamlandı: kapatılacak başka pencere yok."
    tut_adi = tut[0]["baslik"][:40]
    liste = kisa_liste([p["baslik"][:40] for p in kapanacak], 15)
    if not _onay_sor(f"Şu {len(kapanacak)} pencere kapatılacak ('{tut_adi}' kalacak):\n\n{liste}\n\nKaydedilmemiş işler sorulabilir. Devam edilsin mi?"):
        return f"Yapılamadı: onay verilmedi ya da onay kutusu açılamadı; hiçbir pencere kapatılmadı. Kapatılacaklardı: {liste}."
    for p in kapanacak:
        u.PostMessageW(p["hwnd"], 0x0010, 0, 0)  # WM_CLOSE
    time.sleep(1.5)
    kalan = [p for p in kapanacak if u.IsWindow(p["hwnd"]) and u.IsWindowVisible(p["hwnd"])]
    kapanan = len(kapanacak) - len(kalan)
    if not kalan:
        return f"Tamamlandı: {kapanan} pencere nazikçe kapatıldı."
    return f"Doğrulanamadı: {kapanan} pencere kapandı, {len(kalan)} tanesi hâlâ açık (kaydet sorusu bekliyor olabilir): {kisa_liste([p['baslik'][:40] for p in kalan], 8)}."


def _uygulama_sesi(ad: str, yuzde) -> str:
    if not str(ad or "").strip():
        return "Hangi uygulamanın sesi? Uygulama adını söylemelisin."
    try:
        from pycaw.pycaw import AudioUtilities  # type: ignore
    except Exception:
        return "Yapılamadı: pycaw paketi kurulu olmalı."
    try:
        hedef = None
        if yuzde not in (None, ""):
            hedef = float(str(yuzde).replace(",", "."))
            if not 0 <= hedef <= 100:
                return "Yapılamadı: ses düzeyi 0 ile 100 arasında olmalı."
        satirlar = []
        for s in AudioUtilities.GetAllSessions():
            p = getattr(s, "Process", None)
            if p is None:
                continue
            exe = p.name()
            if not ad_eslesir(ad, exe, ""):
                continue
            v = s.SimpleAudioVolume
            if hedef is not None:
                v.SetMasterVolume(hedef / 100.0, None)
            gercek = round(v.GetMasterVolume() * 100)
            satirlar.append((exe, gercek))
        if not satirlar:
            return f"Yapılamadı: '{ad}' için ses oturumu yok; uygulama şu an ses çalmıyor olabilir."
        if hedef is None:
            return "Tamamlandı: " + ", ".join(f"{e} sesi yüzde {g}" for e, g in satirlar) + " (okundu)."
        ok = all(abs(g - hedef) <= 1.5 for _e, g in satirlar)
        durum = "Tamamlandı" if ok else "Doğrulanamadı"
        return f"{durum}: " + ", ".join(f"{e} sesi geri okunan yüzde {g}" for e, g in satirlar) + "."
    except Exception as exc:
        return f"Yapılamadı: uygulama sesi okunamadı ({type(exc).__name__})."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "").strip().lower()
        if islem not in PLUGIN["parameters"]["properties"]["islem"]["enum"]:
            return "Geçerli bir işlem belirlenemedi."
        if sys.platform != "win32":
            return WIN_ONLY
        ad = str(p.get("ad") or "").strip()
        if islem == "listele":
            yasak = _yasak_pidler()
            pens = [x for x in _pencereler() if not korunan_mu(x, yasak)]
            if ad:
                pens = [x for x in pens if ad_eslesir(ad, x["exe"], x["baslik"])]
            if not pens:
                return "Tamamlandı: eşleşen açık pencere yok."
            return f"Tamamlandı: {len(pens)} pencere açık: " + kisa_liste([f"{x['baslik'][:40]} ({x['exe']})" for x in pens], 12) + "."
        if islem == "disindakileri_kapat":
            return _kapat_digerleri(ad)
        if islem == "uygulama_sesi":
            return _uygulama_sesi(ad, p.get("ses_yuzde"))
        yasak = _yasak_pidler()
        hedefler, mesaj = hedefleri_sec(_pencereler(), ad, yasak)
        if not hedefler:
            return "Yapılamadı: " + mesaj
        if islem == "monitore_tasi" and not str(p.get("monitor") or "").strip():
            return "Hangi monitöre? Sonraki, önceki ya da bir numara söylemelisin."
        sonuclar = [_tek_islem(islem, x, str(p.get("monitor") or "")) for x in hedefler[:8]]
        return " ".join(sonuclar)
    except Exception as exc:
        return f"Yapılamadı: pencere işlemi tamamlanamadı ({type(exc).__name__})."

