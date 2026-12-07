"""Bilgisayara müdahale (Windows): klavye, pano, kaydırma, onay penceresi, acil durdurma.

Yalnızca ctypes kullanır (yeni paket yok). Bu dosya Windows dışında da içe aktarılabilir (testler için):
Windows API'sine ilk gerçek çağrıda dokunulur, içe aktarmada değil.

Güvenlik kuralları burada, modelin elinden çıkarılmış durumda:
- confirm(): gerçek bir Windows penceresi; modelin "evet" demesiyle geçilemez, kullanıcı tıklar.
- Acil durdurma: Ctrl+Alt+End. Basılınca 10 sn boyunca hiçbir bilgisayar eylemi çalışmaz.
"""

from __future__ import annotations
import ctypes
import os
import sys
import threading
import time
from ctypes import wintypes

from .log import log

IS_WIN = sys.platform == "win32"

# ---- acil durdurma -------------------------------------------------------------------------------
ABORT_SECONDS = 10.0
ABORT_HOTKEY_TEXT = "Ctrl+Alt+End"
_abort_until = 0.0
_guard_started = False


def abort_now() -> None:
    global _abort_until
    _abort_until = time.monotonic() + ABORT_SECONDS


def aborted() -> bool:
    return time.monotonic() < _abort_until


def start_guard() -> None:
    """Ctrl+Alt+End'i genel kısayol olarak kaydeder (kendi iş parçacığında, ileti döngüsüyle)."""
    global _guard_started
    if not IS_WIN or _guard_started:
        return
    _guard_started = True

    def loop() -> None:
        try:
            u = _user32()
            MOD_ALT, MOD_CONTROL, MOD_NOREPEAT, VK_END, WM_HOTKEY = 0x1, 0x2, 0x4000, 0x23, 0x0312
            if not u.RegisterHotKey(None, 0x4A56, MOD_ALT | MOD_CONTROL | MOD_NOREPEAT, VK_END):
                log("acil durdurma kısayolu kaydedilemedi (başka uygulama kullanıyor olabilir)")
                return
            msg = wintypes.MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY:
                    abort_now()
                    log("ACİL DURDURMA: bilgisayar eylemleri", int(ABORT_SECONDS), "sn durduruldu")
        except Exception as exc:
            log("acil durdurma döngüsü çöktü:", exc)

    threading.Thread(target=loop, name="jarvis-abort-guard", daemon=True).start()


# ---- Windows API ---------------------------------------------------------------------------------
_U = None
_K = None


def _user32():
    global _U
    if _U is None:
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.OpenClipboard.argtypes = [wintypes.HWND]
        u.OpenClipboard.restype = wintypes.BOOL
        u.CloseClipboard.restype = wintypes.BOOL
        u.EmptyClipboard.restype = wintypes.BOOL
        u.GetClipboardData.argtypes = [wintypes.UINT]
        u.GetClipboardData.restype = ctypes.c_void_p
        u.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
        u.SetClipboardData.restype = ctypes.c_void_p
        u.GetForegroundWindow.restype = wintypes.HWND
        u.SetForegroundWindow.argtypes = [wintypes.HWND]
        u.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        u.GetWindow.restype = wintypes.HWND
        u.IsWindowVisible.argtypes = [wintypes.HWND]
        u.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        u.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        u.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        u.GetWindowLongW.restype = ctypes.c_long
        u.IsIconic.argtypes = [wintypes.HWND]
        u.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        u.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        u.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
        _U = u
    return _U


def _kernel32():
    global _K
    if _K is None:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        k.GlobalAlloc.restype = ctypes.c_void_p
        k.GlobalLock.argtypes = [ctypes.c_void_p]
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalUnlock.argtypes = [ctypes.c_void_p]
        k.GlobalFree.argtypes = [ctypes.c_void_p]
        _K = k
    return _K


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


_KEYUP, _EXTENDED, _WHEEL = 0x2, 0x1, 0x0800

# ---- tuşlar --------------------------------------------------------------------------------------
_VK = {
    "ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B,
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
}
_VK.update({f"f{i}": 0x6F + i for i in range(1, 13)})
_EXT = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28}
_MODS = {"ctrl", "control", "shift", "alt", "win", "windows"}


def parse_keys(spec: str) -> list[str] | None:
    """'Ctrl + S' → ['ctrl', 's']. Tanınmayan tuş varsa None."""
    parts = [p.strip().lower() for p in (spec or "").replace(" ", "+").split("+") if p.strip()]
    if not parts or len(parts) > 4:
        return None
    for p in parts:
        if p not in _VK and not (len(p) == 1 and (p.isalnum() and p.isascii())):
            return None
    return parts


def _vk(name: str) -> int:
    return _VK[name] if name in _VK else ord(name.upper())


def _send(inputs: list[_INPUT]) -> None:
    arr = (_INPUT * len(inputs))(*inputs)
    sent = _user32().SendInput(len(inputs), arr, ctypes.sizeof(_INPUT))
    if sent != len(inputs):
        raise OSError("tuş gönderilemedi (yönetici yetkili bir pencere olabilir)")


def _key(vk: int, up: bool = False) -> _INPUT:
    flags = (_KEYUP if up else 0) | (_EXTENDED if vk in _EXT else 0)
    i = _INPUT()
    i.type = 1
    i.u.ki = _KEYBDINPUT(vk, 0, flags, 0, 0)
    return i


def hotkey(parts: list[str]) -> None:
    """Tuş birleşimini basar: değiştiriciler aşağı, tuş bas-bırak, değiştiriciler yukarı."""
    mods = [p for p in parts if p in _MODS]
    keys = [p for p in parts if p not in _MODS]
    seq = [_key(_vk(m)) for m in mods]
    for k in keys:
        seq += [_key(_vk(k)), _key(_vk(k), up=True)]
    seq += [_key(_vk(m), up=True) for m in reversed(mods)]
    _send(seq)
    time.sleep(0.05)


def scroll(notches: int) -> None:
    """Fare imlecinin altındaki pencereyi kaydırır (artı: yukarı, eksi: aşağı)."""
    i = _INPUT()
    i.type = 0
    i.u.mi = _MOUSEINPUT(0, 0, (notches * 120) & 0xFFFFFFFF, _WHEEL, 0, 0)
    _send([i])


# ---- pano ----------------------------------------------------------------------------------------
_CF_UNICODETEXT, _GMEM_MOVEABLE = 13, 0x2


def _open_clipboard() -> bool:
    u = _user32()
    for _ in range(20):
        if u.OpenClipboard(None):
            return True
        time.sleep(0.025)
    return False


def get_clipboard() -> str | None:
    if not _open_clipboard():
        return None
    try:
        h = _user32().GetClipboardData(_CF_UNICODETEXT)
        if not h:
            return None
        k = _kernel32()
        p = k.GlobalLock(h)
        if not p:
            return None
        try:
            return ctypes.wstring_at(p)
        finally:
            k.GlobalUnlock(h)
    finally:
        _user32().CloseClipboard()


def set_clipboard(text: str) -> bool:
    data = (text + "\0").encode("utf-16-le")
    k, u = _kernel32(), _user32()
    h = k.GlobalAlloc(_GMEM_MOVEABLE, len(data))
    if not h:
        return False
    p = k.GlobalLock(h)
    if not p:
        k.GlobalFree(h)
        return False
    ctypes.memmove(p, data, len(data))
    k.GlobalUnlock(h)
    if not _open_clipboard():
        k.GlobalFree(h)
        return False
    try:
        u.EmptyClipboard()
        if not u.SetClipboardData(_CF_UNICODETEXT, h):
            k.GlobalFree(h)
            return False
        return True
    finally:
        u.CloseClipboard()


def paste_text(text: str) -> bool:
    """Metni odaktaki yere yapıştırır (Ctrl+V) ve panonun önceki metnini geri koyar.

    Tuş tuş yazmaktan hızlı ve Türkçe karakterde klavye düzenine bağlı değil. Panoda metin dışı bir şey
    (resim, dosya) varsa o kaybolur: yalnızca metin geri konabilir.
    """
    old = get_clipboard()
    if not set_clipboard(text):
        return False
    time.sleep(0.05)
    hotkey(["ctrl", "v"])
    time.sleep(0.3)
    if old is not None:
        set_clipboard(old)
    return True


# ---- pencereler ----------------------------------------------------------------------------------
def _title(hwnd) -> str:
    u = _user32()
    n = u.GetWindowTextLengthW(hwnd)
    if n <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(n + 1)
    u.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def _pid(hwnd) -> int:
    pid = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _usable(hwnd) -> bool:
    u = _user32()
    GWL_EXSTYLE, WS_EX_TOOLWINDOW = -20, 0x80
    if not hwnd or not u.IsWindowVisible(hwnd) or u.IsIconic(hwnd):
        return False
    if u.GetWindowLongW(hwnd, GWL_EXSTYLE) & WS_EX_TOOLWINDOW:
        return False
    title = _title(hwnd)
    return bool(title) and title not in ("Program Manager", "Settings", "Windows Input Experience")


def target_window() -> tuple[int | None, str]:
    """Kullanıcının üzerinde çalıştığı pencere: öndeki pencere; o JARVIS'in kendisiyse Z sırasında bir alttaki."""
    if not IS_WIN:
        return (None, "")
    u = _user32()
    own = os.getpid()
    hwnd = u.GetForegroundWindow()
    for _ in range(40):
        if hwnd and _usable(hwnd) and _pid(hwnd) != own:
            return (int(hwnd), _title(hwnd))
        hwnd = u.GetWindow(hwnd, 2) if hwnd else None  # GW_HWNDNEXT
    return (None, "")


def focus_window(hwnd: int) -> bool:
    """Pencereyi öne getirir ve gerçekten öne geldiğini doğrular."""
    u = _user32()
    if u.IsIconic(hwnd):
        u.ShowWindow(hwnd, 9)  # SW_RESTORE
    # Windows, arka plandan odak çalınmasına yalnızca süreç yakın zamanda girdi göndermişse izin verir.
    # Alt değil Shift: Alt'a tek başına basmak hedef uygulamanın menü çubuğunu etkinleştirir.
    hotkey(["shift"])
    u.SetForegroundWindow(hwnd)
    for _ in range(10):
        if u.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.05)
    return False


# ---- onay penceresi ------------------------------------------------------------------------------
def confirm(title: str, text: str, timeout_s: int = 45) -> bool:
    """Gerçek Windows onay penceresi (her şeyin üstünde, varsayılan HAYIR). Evet → True; hayır/süre doldu → False.

    Çağıran iş parçacığı kullanıcı cevaplayana kadar bekler. Modelin bu kapıyı "evet" diyerek geçmesi mümkün değil.
    """
    if not IS_WIN:
        return False
    MB_YESNO, MB_ICONQUESTION, MB_DEFBUTTON2, MB_SETFOREGROUND, MB_TOPMOST = 0x4, 0x20, 0x100, 0x10000, 0x40000
    flags = MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON2 | MB_SETFOREGROUND | MB_TOPMOST
    text = f"{text}\n\n(Acil durdurma: {ABORT_HOTKEY_TEXT})"
    u = _user32()
    try:
        fn = u.MessageBoxTimeoutW  # belgelenmemiş ama onlarca yıldır var; yoksa süresiz MessageBoxW
        fn.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT, wintypes.WORD, wintypes.DWORD]
        answer = fn(None, text, title, flags, 0, int(timeout_s * 1000))
    except AttributeError:
        answer = u.MessageBoxW(None, text, title, flags)
    return answer == 6  # IDYES
