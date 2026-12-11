"""Ağ tanılama: ping, DNS çözümleme, port denemesi, yerel ağ bilgisi, Wi-Fi durumu (S072). Yalnız kullanıcının verdiği adreslere bağlanır."""

from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
import sys
import time

PLUGIN = {
    "name": "ag_tanilama",
    "description": (
        "İnternet ve ağ sorunlarını tanılar. islem=ping: verilen adrese (ana) ping atar, kayıp ve ortalama gecikmeyi söyler (adet 1-10, varsayılan 4). "
        "islem=dns: bir alan adının IP adreslerini çözer ve süresini ölçer. "
        "islem=port: ana makinede bir TCP portunun açık olup olmadığını dener (port 1-65535). "
        "islem=yerel: bu bilgisayarın adı ve yerel IP adresleri. "
        "islem=wifi: Windows'ta bağlı Wi-Fi adı ve sinyal gücü (diğer sistemlerde desteklenmez). "
        "islem=teshis: ana verilirse sırayla DNS, ping ve (port verilirse) port dener ve sorunun nerede olduğunu söyler. "
        "Hiçbir adres kendiliğinden seçilmez; ana vermen gerekir. Örnekler: 'google.com ping at', 'example.com DNS çöz', '192.168.1.1 port 80 açık mı', 'internet neden yok, example.com test et'."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["ping", "dns", "port", "yerel", "wifi", "teshis"], "description": "Yapılacak işlem."},
            "ana": {"type": "string", "description": "Ana makine adı ya da IP adresi."},
            "port": {"type": "number", "description": "TCP port numarası."},
            "adet": {"type": "number", "description": "ping sayısı (1-10)."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_ANA_RE = re.compile(r"^[A-Za-z0-9]([A-Za-z0-9.-]{0,251}[A-Za-z0-9])?$")


def _ana(p: dict) -> str:
    a = str(p.get("ana") or "").strip()
    a = re.sub(r"^[a-z]+://", "", a, flags=re.I).split("/")[0]
    if not a:
        raise _Hata("Ana makine adı ya da IP adresi (ana) gerekli; işlem yapılmadı.")
    if not _ANA_RE.fullmatch(a) or a.startswith("-"):
        raise _Hata("Ana makine adı geçersiz; işlem yapılmadı.")
    return a


def _port(p: dict, zorunlu=True):
    v = p.get("port")
    if v in (None, ""):
        if zorunlu:
            raise _Hata("Port numarası (port) gerekli; işlem yapılmadı.")
        return None
    try:
        n = int(float(str(v).replace(",", ".")))
    except ValueError:
        raise _Hata("Port sayı olmalı; işlem yapılmadı.")
    if not 1 <= n <= 65535:
        raise _Hata("Port 1 ile 65535 arasında olmalı; işlem yapılmadı.")
    return n


def _ping_args(ana: str, adet: int) -> list:
    if sys.platform.startswith("win"):
        return ["ping", "-n", str(adet), "-w", "2000", ana]
    return ["ping", "-c", str(adet), "-W", "2", ana]


def _ping_ayrisr(cikti: str, adet: int):
    """(gonderilen, alinan, ortalama_ms) döndürür; okunamazsa None alanları."""
    alinan = None
    m = re.search(r"(\d+)\s+(?:packets )?received", cikti)
    if m:
        alinan = int(m.group(1))
    else:
        m = re.search(r"(?:Received|Alınan|Alinan)\s*=\s*(\d+)", cikti, re.I)
        if m:
            alinan = int(m.group(1))
    ort = None
    m = re.search(r"=\s*[\d.,]+/([\d.,]+)/[\d.,]+", cikti)
    if m:
        ort = float(m.group(1).replace(",", "."))
    else:
        m = re.search(r"(?:Average|Ortalama)\s*=\s*(\d+)\s*ms", cikti, re.I)
        if m:
            ort = float(m.group(1))
    return adet, alinan, ort


def _ping_calistir(ana: str, adet: int) -> str:
    if shutil.which("ping") is None:
        raise _Hata("Bu bilgisayarda ping komutu yok; işlem yapılmadı.")
    r = subprocess.run(_ping_args(ana, adet), capture_output=True, timeout=adet * 3 + 10)
    cikti = (r.stdout + r.stderr).decode("utf-8", errors="replace")
    g, a, ort = _ping_ayrisr(cikti, adet)
    if a is None:
        return f"{ana}: ping sonucu okunamadı ya da adres çözülemedi."
    kayip = (g - a) * 100 // g
    if a == 0:
        return f"{ana}: yanıt yok, {g} paketin hepsi kayıp (%100). Adres yanlış, makine kapalı ya da ping engelli olabilir."
    s = f"{ana}: {g} paket gönderildi, {a} yanıt alındı, kayıp %{kayip}"
    if ort is not None:
        s += f", ortalama gecikme {ort:.0f} ms".replace(".", ",")
        s += " (iyi)" if ort < 50 else " (orta)" if ort < 150 else " (yüksek)"
    return s + "."


def _ping(p: dict) -> str:
    adet = 4
    if p.get("adet") not in (None, ""):
        try:
            adet = int(float(str(p["adet"]).replace(",", ".")))
        except ValueError:
            raise _Hata("Adet sayı olmalı; işlem yapılmadı.")
        if not 1 <= adet <= 10:
            raise _Hata("Adet 1 ile 10 arasında olmalı; işlem yapılmadı.")
    return _ping_calistir(_ana(p), adet)


def _dns_coz(ana: str):
    t0 = time.perf_counter()
    bilgi = socket.getaddrinfo(ana, None, proto=socket.IPPROTO_TCP)
    ms = (time.perf_counter() - t0) * 1000
    ipler = []
    for b in bilgi:
        ip = b[4][0]
        if ip not in ipler:
            ipler.append(ip)
    return ipler, ms


def _dns(p: dict) -> str:
    ana = _ana(p)
    try:
        ipler, ms = _dns_coz(ana)
    except socket.gaierror:
        return f"{ana}: DNS çözümlenemedi. Alan adı yanlış olabilir ya da DNS sunucusuna ulaşılamıyor (internet/DNS ayarını kontrol et)."
    return f"{ana}: {len(ipler)} adres: {', '.join(ipler[:8])}; çözümleme {ms:.0f} ms".replace(".", ",") + "."


def _port_dene(ana: str, port: int, zaman=3.0):
    t0 = time.perf_counter()
    try:
        with socket.create_connection((ana, port), timeout=zaman):
            return "acik", (time.perf_counter() - t0) * 1000
    except socket.timeout:
        return "zaman", 0
    except ConnectionRefusedError:
        return "kapali", 0
    except OSError:
        return "hata", 0


def _port_islem(p: dict) -> str:
    ana, port = _ana(p), _port(p)
    d, ms = _port_dene(ana, port)
    if d == "acik":
        return f"{ana} portu {port}: açık, bağlantı {ms:.0f} ms".replace(".", ",") + "."
    if d == "kapali":
        return f"{ana} portu {port}: kapalı (makine ulaşılabilir ama bu portta dinleyen servis yok)."
    if d == "zaman":
        return f"{ana} portu {port}: yanıt yok (zaman aşımı); güvenlik duvarı engelliyor ya da makine kapalı olabilir."
    return f"{ana} portu {port}: bağlanılamadı (adres çözülemedi ya da ağ ulaşılamıyor)."


def _yerel(p: dict) -> str:
    ad = socket.gethostname()
    ipler = []
    try:
        for b in socket.getaddrinfo(ad, None):
            ip = b[4][0].split("%")[0]
            if ip not in ipler and not ip.startswith("127.") and ip != "::1":
                ipler.append(ip)
    except OSError:
        pass
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.5)
        s.connect(("10.255.255.255", 1))  # paket gönderilmez, yalnız çıkış arayüzü seçilir
        ip = s.getsockname()[0]
        s.close()
        if ip not in ipler and not ip.startswith("127."):
            ipler.insert(0, ip)
    except OSError:
        pass
    return f"Bilgisayar adı {ad}; yerel IP adresleri: " + (", ".join(ipler[:8]) if ipler else "bulunamadı (ağa bağlı değil olabilir)") + "."


def _wifi(p: dict) -> str:
    if not sys.platform.startswith("win"):
        return "Wi-Fi bilgisi yalnız Windows'ta desteklenir."
    r = subprocess.run(["netsh", "wlan", "show", "interfaces"], capture_output=True, timeout=15)
    c = r.stdout.decode("utf-8", errors="replace")
    ssid = re.search(r"^\s*SSID\s*:\s*(.+)$", c, re.M)
    sinyal = re.search(r"^\s*(?:Signal|Sinyal)\s*:\s*(\d+)%", c, re.M)
    durum = re.search(r"^\s*(?:State|Durum)\s*:\s*(.+)$", c, re.M)
    if not ssid:
        return "Wi-Fi bağlantısı bulunamadı (bağlı değil ya da Wi-Fi bağdaştırıcısı yok)."
    s = f"Wi-Fi ağı {ssid.group(1).strip()}"
    if durum:
        s += f", durum {durum.group(1).strip()}"
    if sinyal:
        n = int(sinyal.group(1))
        s += f", sinyal %{n} ({'çok iyi' if n >= 75 else 'orta' if n >= 50 else 'zayıf'})"
    return s + "."


def _teshis(p: dict) -> str:
    ana = _ana(p)
    port = _port(p, zorunlu=False)
    adim = []
    try:
        ipler, ms = _dns_coz(ana)
        adim.append(f"1) DNS tamam: {ipler[0]} ({ms:.0f} ms)".replace(".", ","))
    except socket.gaierror:
        return f"1) DNS başarısız: {ana} çözülemedi. Sorun büyük olasılıkla DNS ayarında ya da internet bağlantısında; yönlendiriciyi ve DNS sunucusunu kontrol et. Ping ve port denenmedi."
    ping = _ping_calistir(ana, 3)
    adim.append("2) " + ping)
    if port:
        d, _ms = _port_dene(ana, port)
        adim.append(f"3) Port {port}: " + {"acik": "açık", "kapali": "kapalı", "zaman": "yanıt yok", "hata": "bağlanılamadı"}[d])
        if d != "acik":
            adim.append("Sonuç: ağ çalışıyor ama bu servise ulaşılamıyor; servis kapalı ya da güvenlik duvarı engelliyor olabilir.")
            return "\n".join(adim)
    adim.append("Sonuç: DNS ve ağ yolu çalışıyor." if "yanıt yok" not in ping else "Sonuç: ad çözülüyor ama ping yanıtı yok; ping engelli olabilir, port ile dene.")
    return "\n".join(adim)


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"ping": _ping, "dns": _dns, "port": _port_islem, "yerel": _yerel, "wifi": _wifi, "teshis": _teshis}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: ping, dns, port, yerel, wifi, teshis."
        return fn(p)
    except _Hata as e:
        return str(e)
    except subprocess.TimeoutExpired:
        return "Komut zaman aşımına uğradı."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
