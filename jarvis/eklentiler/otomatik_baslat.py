"""Otomatik başlat: JARVIS'i Windows oturum açılışında başlatan tek kayıt değerini (HKCU Run, "JARVIS") açar, kapatır ya da durumunu söyler.

Uyarlama: FatihMakes/Mark-LVIII "Auto-Start on Boot" özelliği (CC BY-NC 4.0); değişiklikler: yalnız HKCU\\...\\Run altındaki "JARVIS" değerine dokunur, açma/kapatma gerçek MessageBox onayı ister, yazılan komut sonuçta söylenir.
"""

from __future__ import annotations

import os
import sys

PLUGIN = {
    "name": "otomatik_baslat",
    "description": (
        "JARVIS'in Windows açılışında kendiliğinden başlamasını yönetir. islem=durum: açık mı kapalı mı, hangi komutla, söyler. "
        "islem=ac: açılışta başlatmayı kurar. islem=kapat: kaldırır. Açma ve kapatma için ekranda gerçek bir onay kutusu çıkar, kullanıcı tıklamadan işlem yapılmaz. "
        "Örnekler: 'bilgisayar açılınca JARVIS kendiliğinden başlasın', 'otomatik başlatmayı kapat', 'açılışta başlıyor mu'. Başka hiçbir kayıt defteri değerine dokunmaz. Yalnız Windows'ta çalışır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["durum", "ac", "kapat"], "description": "durum, ac ya da kapat."},
        },
        "required": ["islem"],
    },
}

WIN_ONLY = "Bu özellik yalnız Windows'ta çalışır."
ANAHTAR = r"Software\Microsoft\Windows\CurrentVersion\Run"
DEGER = "JARVIS"


def komut_olustur(frozen: bool, exe: str, kok: str, exists=os.path.exists) -> tuple:
    """(komut, açıklama). Donmuş .exe ise yalnız exe; değilse pythonw.exe ile paketi çalıştırır.

    Run değeri System32'de başlar; bu yüzden 'pythonw -m jarvis' yerine paket kökü sys.path'e eklenip runpy ile çalıştırılır (konsol penceresi de açılmaz)."""
    if frozen:
        return f'"{exe}"', "donmuş .exe olduğu için doğrudan sys.executable"
    klasor = os.path.dirname(exe)
    pyw = os.path.join(klasor, "pythonw.exe")
    if exists(pyw):
        yorumlayici, aciklama = pyw, "pythonw.exe (konsolsuz)"
    else:
        yorumlayici, aciklama = exe, "python.exe (pythonw.exe bulunamadı, açılışta kısa süre konsol görünebilir)"
    kod = f"import sys,runpy;sys.path.insert(0,r'{kok}');runpy.run_module('jarvis',run_name='__main__',alter_sys=True)"
    return f'"{yorumlayici}" -c "{kod}"', aciklama + " ile jarvis paketi"


def _onay_sor(metin: str) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    r = ctypes.windll.user32.MessageBoxW(None, metin, "JARVIS onayı", 0x4 | 0x20 | 0x100 | 0x10000 | 0x40000)
    return r == 6


def _oku():
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ANAHTAR, 0, winreg.KEY_READ) as k:
            v, _t = winreg.QueryValueEx(k, DEGER)
            return str(v)
    except FileNotFoundError:
        return None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "").strip().lower()
        if islem not in ("durum", "ac", "kapat"):
            return "Geçerli bir işlem belirlenemedi."
        if sys.platform != "win32":
            return WIN_ONLY
        import winreg

        mevcut = _oku()
        if islem == "durum":
            if mevcut is None:
                return "Tamamlandı: açılışta başlatma kapalı, kayıt defterinde JARVIS değeri yok."
            return f"Tamamlandı: açılışta başlatma açık. Kayıtlı komut: {mevcut}"
        if islem == "ac":
            from pathlib import Path

            kok = str(Path(__file__).resolve().parents[2])
            komut, aciklama = komut_olustur(bool(getattr(sys, "frozen", False)), sys.executable, kok)
            if mevcut == komut:
                return "Tamamlandı: açılışta başlatma zaten açık, aynı komutla."
            if not _onay_sor(f"JARVIS Windows açılışında kendiliğinden başlasın mı?\n\nKayıt: HKCU\\{ANAHTAR}\\{DEGER}\n{aciklama}"):
                return "Yapılamadı: onay verilmedi ya da onay kutusu açılamadı; kayıt defterine dokunulmadı."
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, ANAHTAR, 0, winreg.KEY_SET_VALUE) as k:
                winreg.SetValueEx(k, DEGER, 0, winreg.REG_SZ, komut)
            son = _oku()
            if son == komut:
                return f"Tamamlandı: açılışta başlatma açıldı ve kayıt geri okundu. Yazılan: {aciklama}. Komut: {komut}"
            return "Doğrulanamadı: değer yazıldı ama geri okunan komut beklenenle aynı değil."
        # kapat
        if mevcut is None:
            return "Tamamlandı: açılışta başlatma zaten kapalı."
        if not _onay_sor(f"JARVIS'in Windows açılışında başlaması kapatılsın mı?\n\nKaldırılacak: HKCU\\{ANAHTAR}\\{DEGER}"):
            return "Yapılamadı: onay verilmedi ya da onay kutusu açılamadı; kayıt defterine dokunulmadı."
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, ANAHTAR, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, DEGER)
        if _oku() is None:
            return "Tamamlandı: açılışta başlatma kapatıldı, değerin silindiği geri okundu."
        return "Doğrulanamadı: değer silindi görünmüyor, hâlâ kayıtlı."
    except Exception as exc:
        return f"Yapılamadı: otomatik başlatma işlemi tamamlanamadı ({type(exc).__name__})."
