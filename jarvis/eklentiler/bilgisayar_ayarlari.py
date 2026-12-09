"""Bilgisayar ayarları: ses artır/azalt/ayarla/sessiz, ekran parlaklığı, Wi-Fi aç/kapat, kilitle, uyku, yeniden başlat, kapat (yerleşik media_control/set_microphone ile örtüşenler yok).

Uyarlama: FatihMakes/Mark-LVIII actions/computer_settings.py (CC BY-NC 4.0); değişiklikler: yalnız eksik işlemler, pyautogui/çekirdek bağımlılıkları atıldı, ses pycaw ya da keybd_event ile, parlaklık WMI ile, değişiklikler geri okunur, güç işlemleri gerçek MessageBox onayı ister.
"""

from __future__ import annotations

import re
import sys

PLUGIN = {
    "name": "bilgisayar_ayarlari",
    "description": (
        "Bilgisayar ayarları. islem=ses_ver: sesi adım kadar yükseltir (yüzde 'adim', varsayılan 10). ses_kis: sesi azaltır. ses_ayarla: sesi yüzde 'yuzde' yapar. sessiz: sesi kapatır ya da açar (durum=ac/kapat/degistir). "
        "parlaklik: ekran parlaklığını yüzde 'yuzde' yapar, 'adim' ile artırır/azaltır ya da yalnız okur (dizüstü ekranlar için). "
        "wifi_ac, wifi_kapat: Wi-Fi bağdaştırıcısını açar/kapatır (yönetici yetkisi gerekir; kapatmak internet bağlantısını, asistanı da keser, onay kutusu çıkar). "
        "kilitle: ekranı kilitler (onaysız). uyku, yeniden_baslat, kapat: ekranda gerçek onay kutusu çıkar, kullanıcı tıklamazsa yapılmaz. "
        "Örnekler: 'sesi biraz aç', 'sesi yüzde 40 yap', 'parlaklığı azalt', 'wifi kapat', 'bilgisayarı kilitle', 'bilgisayarı kapat'. Yalnız Windows'ta çalışır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["ses_ver", "ses_kis", "ses_ayarla", "sessiz", "parlaklik", "wifi_ac", "wifi_kapat", "kilitle", "uyku", "yeniden_baslat", "kapat"], "description": "Yapılacak işlem."},
            "yuzde": {"type": "number", "description": "ses_ayarla ve parlaklik için hedef yüzde, 0-100."},
            "adim": {"type": "number", "description": "ses_ver, ses_kis ve parlaklik için yüzde adımı. Varsayılan 10. Parlaklıkta işaret yönü verir (artı artırır)."},
            "durum": {"type": "string", "enum": ["ac", "kapat", "degistir"], "description": "sessiz için: ac sesi açar, kapat susturur, degistir tersine çevirir."},
            "arayuz_adi": {"type": "string", "description": "wifi için ağ bağdaştırıcı adı. Varsayılan Wi-Fi."},
        },
        "required": ["islem"],
    },
}

WIN_ONLY = "Bu özellik yalnız Windows'ta çalışır."
FLAGS = 0x08000000


def sinirla(x, alt: float = 0, ust: float = 100) -> float:
    return max(alt, min(ust, float(x)))


def sayi(v, ad: str):
    """(değer | None, hata)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, ""
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        return None, f"{ad} geçerli bir sayı olmalı."
    if x != x or x in (float("inf"), float("-inf")):
        return None, f"{ad} geçerli bir sayı olmalı."
    return x, ""


def tus_sayisi(hedef: float, simdiki: float) -> tuple:
    """Windows ses tuşu adımı yaklaşık yüzde 2'dir. (yön 'yukari'|'asagi', basış sayısı)."""
    fark = hedef - simdiki
    return ("yukari" if fark >= 0 else "asagi"), int(round(abs(fark) / 2.0))


def netsh_durum(metin: str):
    """netsh interface show interface çıktısından yönetici durumu: True etkin, False devre dışı, None bilinmiyor."""
    for satir in str(metin or "").splitlines():
        s = satir.lower()
        if ("admin state" in s) or ("yönetici durumu" in s) or ("yonetici durumu" in s) or ("administrativer status" in s):
            deger = s.split(":", 1)[-1].strip()
            if deger.startswith(("disabled", "devre", "deaktiviert", "deshabilitado")):
                return False
            if deger.startswith(("enabled", "etkin", "aktiviert", "habilitado")):
                return True
    return None


def parlaklik_ayristir(metin: str):
    m = re.search(r"\d+", str(metin or ""))
    return int(m.group()) if m else None


# ---- Windows katmanı ---------------------------------------------------------------------------
def _ps(komut: str, sure: int = 20) -> tuple:
    import subprocess

    c = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", komut], capture_output=True, timeout=sure, creationflags=FLAGS)
    return c.returncode, c.stdout.decode("utf-8", "replace").strip(), c.stderr.decode("utf-8", "replace").strip()


_COM_CS = r'''
using System.Runtime.InteropServices;
[Guid("5CDF2C82-841E-4546-9722-0CF74078229A"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IAudioEndpointVolume { int f(); int g(); int h(); int i(); int SetMasterVolumeLevelScalar(float l, System.Guid c); int j(); int GetMasterVolumeLevelScalar(out float l); int k(); int l(); int m(); int n(); int SetMute([MarshalAs(UnmanagedType.Bool)] bool b, System.Guid c); int GetMute(out bool b); }
[Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDevice { int Activate(ref System.Guid id, int ctx, int p, out IAudioEndpointVolume v); }
[Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IMMDeviceEnumerator { int f(); int GetDefaultAudioEndpoint(int flow, int role, out IMMDevice d); }
[ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class MMDeviceEnumeratorComObject { }
public class Ses {
  static IAudioEndpointVolume V() { var e = new MMDeviceEnumeratorComObject() as IMMDeviceEnumerator; IMMDevice d; e.GetDefaultAudioEndpoint(0, 1, out d); var g = typeof(IAudioEndpointVolume).GUID; IAudioEndpointVolume v; d.Activate(ref g, 23, 0, out v); return v; }
  public static int Seviye() { float l; V().GetMasterVolumeLevelScalar(out l); return (int)System.Math.Round(l * 100); }
  public static bool Sessiz() { bool b; V().GetMute(out b); return b; }
}
'''


def _ses_oku_ps():
    """(yüzde, sessiz mi) ya da (None, None). PowerShell + Core Audio COM; Windows'ta denenmemiş yol, başarısızsa None döner."""
    try:
        kod = "Add-Type -TypeDefinition @'\n" + _COM_CS + "\n'@; Write-Output ([Ses]::Seviye().ToString() + ',' + [Ses]::Sessiz().ToString())"
        rc, out, _e = _ps(kod, 30)
        if rc == 0 and "," in out:
            a, b = out.splitlines()[-1].split(",", 1)
            return int(a), b.strip().lower() == "true"
    except Exception:
        pass
    return None, None


def _pycaw_ses():
    try:
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume  # type: ignore
        from comtypes import CLSCTX_ALL  # type: ignore
        from ctypes import POINTER, cast

        hop = AudioUtilities.GetSpeakers()
        ep = getattr(hop, "EndpointVolume", None)
        if ep is not None:
            return ep
        dev = hop.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(dev, POINTER(IAudioEndpointVolume))
    except Exception:
        return None


def _ses_oku():
    ep = _pycaw_ses()
    if ep is not None:
        try:
            return round(ep.GetMasterVolumeLevelScalar() * 100), bool(ep.GetMute()), "pycaw"
        except Exception:
            pass
    y, s = _ses_oku_ps()
    return y, s, "PowerShell"


def _tus(vk: int, kez: int = 1) -> None:
    import ctypes
    import time

    u = ctypes.windll.user32
    for _ in range(kez):
        u.keybd_event(vk, 0, 0, 0)
        u.keybd_event(vk, 0, 2, 0)
        time.sleep(0.01)


def _ses_ayarla_mutlak(hedef: float) -> str:
    import time

    hedef = sinirla(hedef)
    ep = _pycaw_ses()
    if ep is not None:
        try:
            ep.SetMasterVolumeLevelScalar(hedef / 100.0, None)
            time.sleep(0.15)
            gercek = round(ep.GetMasterVolumeLevelScalar() * 100)
            return _ses_sonuc(hedef, gercek, "pycaw")
        except Exception:
            pass
    simdiki, _s, _k = _ses_oku()
    if simdiki is None:
        # okuma yok: önce tabana in, sonra çık; sonucu söyleyemeyiz
        _tus(0xAE, 50)
        _tus(0xAF, int(round(hedef / 2.0)))
        time.sleep(0.4)
        gercek, _s2, _k2 = _ses_oku()
        if gercek is None:
            return f"Doğrulanamadı: ses tuşlarıyla yaklaşık yüzde {int(hedef)} hedeflendi ama geri okunamadı."
        return _ses_sonuc(hedef, gercek, "ses tuşları")
    yon, kez = tus_sayisi(hedef, simdiki)
    _tus(0xAF if yon == "yukari" else 0xAE, kez)
    time.sleep(0.4)
    gercek, _s2, _k2 = _ses_oku()
    if gercek is None:
        return f"Doğrulanamadı: ses tuşuna {kez} kez basıldı ama geri okunamadı."
    return _ses_sonuc(hedef, gercek, "ses tuşları")


def _ses_sonuc(hedef: float, gercek: int, yol: str) -> str:
    if abs(gercek - hedef) <= 2.5:
        return f"Tamamlandı: ses yüzde {gercek} (geri okundu, yöntem: {yol})."
    return f"Doğrulanamadı: hedef yüzde {int(hedef)} idi, geri okunan gerçek ses yüzde {gercek} (yöntem: {yol})."


def _sessiz(durum: str) -> str:
    import time

    simdiki, sessiz, _k = _ses_oku()
    if durum == "degistir" or sessiz is None:
        istenen = None if sessiz is None else (not sessiz)
    else:
        istenen = (durum == "kapat")
    ep = _pycaw_ses()
    if ep is not None and istenen is not None:
        try:
            ep.SetMute(1 if istenen else 0, None)
            time.sleep(0.1)
            son = bool(ep.GetMute())
            return f"Tamamlandı: ses {'kapalı' if son else 'açık'} (geri okundu)." if son == istenen else f"Doğrulanamadı: istenen durum oluşmadı, ses şu an {'kapalı' if son else 'açık'}."
        except Exception:
            pass
    if sessiz is not None and istenen == sessiz:
        return f"Tamamlandı: ses zaten {'kapalı' if sessiz else 'açık'}."
    _tus(0xAD)
    time.sleep(0.3)
    _y, son, _k2 = _ses_oku()
    if son is None:
        return "Doğrulanamadı: sessiz tuşuna basıldı ama durum geri okunamadı."
    if istenen is None or son == istenen:
        return f"Tamamlandı: ses {'kapalı' if son else 'açık'} (geri okundu)."
    return f"Doğrulanamadı: ses şu an {'kapalı' if son else 'açık'}, istenen durum oluşmadı."


def _parlaklik_oku():
    try:
        rc, out, _e = _ps("(Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness")
        return parlaklik_ayristir(out) if rc == 0 else None
    except Exception:
        return None


def _parlaklik(p: dict) -> str:
    import time

    yuzde, h1 = sayi(p.get("yuzde"), "Yüzde")
    adim, h2 = sayi(p.get("adim"), "Adım")
    if h1 or h2:
        return "Yapılamadı: " + (h1 or h2)
    simdiki = _parlaklik_oku()
    if yuzde is None and adim is None:
        if simdiki is None:
            return "Yapılamadı: parlaklık okunamadı; bu ekran WMI ile parlaklık desteklemiyor olabilir (masaüstü monitörler genelde desteklemez)."
        return f"Tamamlandı: ekran parlaklığı yüzde {simdiki} (okundu)."
    if yuzde is not None:
        hedef = sinirla(yuzde)
    else:
        if simdiki is None:
            return "Yapılamadı: mevcut parlaklık okunamadığı için adım uygulanamadı; yüzde vererek dene."
        hedef = sinirla(simdiki + adim)
    rc, _o, err = _ps(f"Get-CimInstance -Namespace root/WMI -ClassName WmiMonitorBrightnessMethods | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={int(round(hedef))}}} | Out-Null")
    if rc != 0:
        return "Yapılamadı: parlaklık ayarlanamadı; bu ekran desteklemiyor ya da yetki yok."
    time.sleep(0.6)
    gercek = _parlaklik_oku()
    if gercek is None:
        return "Doğrulanamadı: parlaklık komutu verildi ama geri okunamadı."
    if abs(gercek - hedef) <= 3:
        return f"Tamamlandı: parlaklık yüzde {gercek} (geri okundu)."
    return f"Doğrulanamadı: hedef yüzde {int(hedef)} idi, geri okunan parlaklık yüzde {gercek}."


def _onay_sor(metin: str) -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    r = ctypes.windll.user32.MessageBoxW(None, metin, "JARVIS onayı", 0x4 | 0x20 | 0x100 | 0x10000 | 0x40000)
    return r == 6


def _wifi(ac: bool, ad: str) -> str:
    import subprocess
    import time

    ad = ad.strip() or "Wi-Fi"
    if re.search(r'["&|<>^%\r\n]', ad):
        return "Yapılamadı: bağdaştırıcı adında geçersiz karakter var."
    if not ac and not _onay_sor(f"'{ad}' kapatılsın mı?\n\nİnternet bağlantısı ve sesli asistan kesilir."):
        return "Yapılamadı: onay verilmedi ya da onay kutusu açılamadı; Wi-Fi'ye dokunulmadı."
    durum = "enabled" if ac else "disabled"
    c = subprocess.run(["netsh", "interface", "set", "interface", f"name={ad}", f"admin={durum}"], capture_output=True, timeout=20, creationflags=FLAGS)
    cikti = (c.stdout + c.stderr).decode("utf-8", "replace").strip()
    time.sleep(1.0)
    k = subprocess.run(["netsh", "interface", "show", "interface", f"name={ad}"], capture_output=True, timeout=20, creationflags=FLAGS)
    son = netsh_durum(k.stdout.decode("utf-8", "replace"))
    if son is ac:
        return f"Tamamlandı: '{ad}' {'açıldı' if ac else 'kapatıldı'} (geri okundu)."
    if c.returncode != 0:
        return f"Yapılamadı: netsh reddetti; yönetici yetkisi gerekir ya da '{ad}' adlı bağdaştırıcı yok. Ayrıntı: {cikti[:120]}"
    if son is None:
        return f"Doğrulanamadı: komut kabul edildi ama '{ad}' durumu okunamadı."
    return f"Doğrulanamadı: komut verildi ama '{ad}' hâlâ {'kapalı' if ac else 'açık'} görünüyor; yönetici yetkisi gerekir."


def _guc(islem: str) -> str:
    import ctypes
    import subprocess

    if islem == "kilitle":
        ok = ctypes.windll.user32.LockWorkStation()
        return "Doğrulanamadı: kilitleme komutu sistem tarafından kabul edildi, kilit ekranının geldiği ayrıca okunamıyor." if ok else "Yapılamadı: Windows kilitleme komutunu reddetti."
    soru = {"uyku": "Bilgisayar uykuya alınsın mı?", "yeniden_baslat": "Bilgisayar yeniden başlatılsın mı? Kaydedilmemiş işler kaybolabilir.", "kapat": "Bilgisayar kapatılsın mı? Kaydedilmemiş işler kaybolabilir."}[islem]
    if not _onay_sor(soru):
        return "Yapılamadı: onay verilmedi ya da onay kutusu açılamadı; hiçbir şey yapılmadı."
    if islem == "uyku":
        ok = ctypes.windll.powrprof.SetSuspendState(False, False, False)
        return "Doğrulanamadı: uyku komutu verildi; sistem uyuduğu için sonucu okunamaz (hazırda bekletme açıksa o moda geçebilir)." if ok else "Yapılamadı: Windows uyku komutunu reddetti."
    bayrak = "/r" if islem == "yeniden_baslat" else "/s"
    c = subprocess.run(["shutdown", bayrak, "/t", "10", "/c", "JARVIS: kullanıcı onayıyla"], capture_output=True, timeout=20, creationflags=FLAGS)
    if c.returncode == 0:
        return f"Tamamlandı: {'yeniden başlatma' if islem == 'yeniden_baslat' else 'kapatma'} 10 saniye sonra başlayacak (shutdown komutu kabul etti); iptal için komut satırında shutdown /a yazılabilir."
    return "Yapılamadı: shutdown komutu reddedildi."


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else {}
        islem = str(p.get("islem") or "").strip().lower()
        if islem not in PLUGIN["parameters"]["properties"]["islem"]["enum"]:
            return "Geçerli bir işlem belirlenemedi."
        if sys.platform != "win32":
            return WIN_ONLY
        if islem in ("ses_ver", "ses_kis"):
            adim, h = sayi(p.get("adim"), "Adım")
            if h:
                return "Yapılamadı: " + h
            adim = abs(adim) if adim else 10.0
            simdiki, _s, _k = _ses_oku()
            if simdiki is None:
                return "Yapılamadı: mevcut ses okunamadı, adım hesaplanamıyor; yüzde vererek ses_ayarla dene."
            return _ses_ayarla_mutlak(simdiki + (adim if islem == "ses_ver" else -adim))
        if islem == "ses_ayarla":
            y, h = sayi(p.get("yuzde"), "Yüzde")
            if h or y is None:
                return "Yapılamadı: " + (h or "Ses için yüzde söylemelisin.")
            return _ses_ayarla_mutlak(y)
        if islem == "sessiz":
            d = str(p.get("durum") or "degistir").strip().lower()
            return _sessiz(d if d in ("ac", "kapat", "degistir") else "degistir")
        if islem == "parlaklik":
            return _parlaklik(p)
        if islem in ("wifi_ac", "wifi_kapat"):
            return _wifi(islem == "wifi_ac", str(p.get("arayuz_adi") or ""))
        return _guc(islem)
    except Exception as exc:
        return f"Yapılamadı: ayar işlemi tamamlanamadı ({type(exc).__name__})."
