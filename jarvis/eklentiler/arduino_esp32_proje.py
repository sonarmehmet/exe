"""Arduino Uno ve ESP32 proje yardımcısı: pin planı, sensör/aktüatör taslak kodu, devre notları (S046)."""

from __future__ import annotations

import json
import math
import re

PLUGIN = {
    "name": "arduino_esp32_proje",
    "description": (
        "Arduino Uno/Nano ve ESP32 (DevKit tipi, ESP32-WROOM) proje yardımcısı. islem=pin_plani: cihaz listesinden (ad, tip, isteğe bağlı pin) pin atar ya da verilen pinleri kart kısıtlarına göre denetler. "
        "islem=kod_uret: pin tanımları, setup ve millis tabanlı döngüyle Arduino taslak kodu, isteğe bağlı eşik ve histerezis kuralı. "
        "islem=devre_notu: bağlantı notları (LED direnci, buton, röle, analog giriş gerilim sınırı, I2C) ve LED seri direnç hesabı. "
        "Cihaz tipleri: dijital_giris (buton, anahtar), dijital_cikis (LED, röle), analog_giris (potansiyometre, sıcaklık sensörü), pwm_cikis (motor hızı, dimmer), i2c (I2C sensör ya da ekran). "
        "Örnekler: 'ESP32 ile buton, LED ve analog sıcaklık sensörü pin planı', 'sıcaklık 30 derece üstünde röleyi aç kodu', 'LED direnci 3,3 V'. "
        "Cihaz adlarını, pinleri ve eşikleri sen verirsin; verilmeyen pinler kartın güvenli pinlerinden otomatik atanır ve çıktıda yazar. "
        "ESP32 kodu Arduino-ESP32 çekirdek 3.x içindir (ledcAttach). Sensör kütüphaneleri ve kalibrasyon sana aittir. "
        "Kod taslaktır, kartta derleyip denemeden ve akım, gerilim sınırlarını kontrol etmeden bağlama; 220 V yükler için yetkili kişi ve uygun röle gerekir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["pin_plani", "kod_uret", "devre_notu"], "description": "Yapılacak iş."},
            "kart": {"type": "string", "enum": ["esp32", "uno"], "description": "Kart. Varsayılan esp32. Nano için uno seç."},
            "cihazlar": {"type": "array", "description": "Cihazlar: [{ad, tip, pin, ters, pull}]. tip: dijital_giris, dijital_cikis, analog_giris, pwm_cikis, i2c. ters: çıkış mantığı ters. pull: giriş için up (varsayılan), down ya da yok.", "items": {"type": "object"}},
            "kurallar": {"type": "array", "description": "Eşik kuralları: [{giris, cikis, esik, histerezis, yon}] yon ustunde ya da altinda. Giriş analog_giris, çıkış dijital_cikis olmalı.", "items": {"type": "object"}},
            "ornekleme_ms": {"type": "number", "description": "Döngü okuma aralığı, ms. Varsayılan 100."},
            "seri_hizi": {"type": "number", "description": "Seri port hızı. Varsayılan 115200."},
            "besleme_v": {"type": "number", "description": "LED hesabı için lojik gerilimi, V. Varsayılan kartın gerilimi (ESP32 3,3, Uno 5)."},
            "led_vf": {"type": "number", "description": "LED ileri gerilimi Vf, V. Varsayılan 2."},
            "led_akimi_ma": {"type": "number", "description": "LED akımı, mA. Varsayılan 10."},
        },
        "required": ["islem"],
    },
}

_AD = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_TIPLER = ("dijital_giris", "dijital_cikis", "analog_giris", "pwm_cikis", "i2c")
_E12 = [10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82]

_KART = {
    "esp32": {
        "ad": "ESP32", "gerilim": 3.3, "i2c": ("21", "22"),
        "havuz": {"dijital_giris": ["13", "14", "16", "17", "18", "19", "23", "25", "26", "27", "32", "33", "34", "35", "36", "39", "4"],
                  "dijital_cikis": ["16", "17", "18", "19", "23", "25", "26", "27", "32", "33", "13", "14", "4"],
                  "pwm_cikis": ["16", "17", "18", "19", "23", "25", "26", "27", "32", "33", "13", "14", "4"],
                  "analog_giris": ["36", "39", "34", "35", "32", "33"]},
    },
    "uno": {
        "ad": "Arduino Uno", "gerilim": 5.0, "i2c": ("A4", "A5"),
        "havuz": {"dijital_giris": ["2", "3", "4", "7", "8", "12", "13", "5", "6", "9", "10", "11"],
                  "dijital_cikis": ["4", "7", "8", "12", "13", "2", "3", "5", "6", "9", "10", "11"],
                  "pwm_cikis": ["3", "5", "6", "9", "10", "11"],
                  "analog_giris": ["A0", "A1", "A2", "A3"]},
    },
}


class _Hata(Exception):
    pass


def _kart(p: dict) -> tuple:
    k = str(p.get("kart") or "esp32").strip().lower()
    if k == "nano":
        k = "uno"
    if k not in _KART:
        raise _Hata("Kart esp32 ya da uno olmalı; hesap yapılamadı.")
    return k, _KART[k]


def _pin_str(v) -> str:
    s = str(v).strip().upper()
    if s.startswith("GPIO"):
        s = s[4:]
    if s.startswith("D") and s[1:].isdigit():
        s = s[1:]
    return s


def _pin_kontrol(kart: str, tip: str, pin: str, ad: str) -> list:
    """Hata için _Hata, uyarılar için liste döner."""
    uy = []
    if kart == "esp32":
        if not pin.isdigit():
            raise _Hata(f"{ad}: ESP32 pini sayı olmalı (GPIO numarası), '{pin}' geçersiz; hesap yapılamadı.")
        n = int(pin)
        if n > 39 or n in (20, 24, 28, 29, 30, 31):
            raise _Hata(f"{ad}: GPIO{n} DevKit kartında bulunmuyor; hesap yapılamadı.")
        if 6 <= n <= 11:
            raise _Hata(f"{ad}: GPIO{n} dahili flash belleğe bağlı, kullanılamaz; hesap yapılamadı.")
        if n in (34, 35, 36, 39) and tip in ("dijital_cikis", "pwm_cikis"):
            raise _Hata(f"{ad}: GPIO{n} yalnızca giriştir, çıkış olarak kullanılamaz; hesap yapılamadı.")
        if tip == "analog_giris" and n not in (0, 2, 4, 12, 13, 14, 15, 25, 26, 27, 32, 33, 34, 35, 36, 39):
            raise _Hata(f"{ad}: GPIO{n} analog girişe sahip değil; hesap yapılamadı.")
        if tip == "analog_giris" and n in (0, 2, 4, 12, 13, 14, 15, 25, 26, 27):
            uy.append(f"{ad}: GPIO{n} ADC2 üzerinde, Wi-Fi açıkken analog okuma çalışmaz")
        if n in (0, 2, 5, 12, 15):
            uy.append(f"{ad}: GPIO{n} açılış (strapping) pinidir, açılışta bağlı devre durumu boot'u etkileyebilir")
        if n in (1, 3):
            uy.append(f"{ad}: GPIO{n} seri port (USB) pinidir, seri izleme ve yükleme ile çakışır")
    else:
        if pin.startswith("A") and pin[1:].isdigit() and 0 <= int(pin[1:]) <= 5:
            if tip == "pwm_cikis":
                raise _Hata(f"{ad}: {pin} PWM çıkışı değil; hesap yapılamadı.")
            if pin in ("A4", "A5"):
                uy.append(f"{ad}: {pin} aynı zamanda I2C (SDA ve SCL) pinidir")
            return uy
        if not pin.isdigit() or int(pin) > 13:
            raise _Hata(f"{ad}: Uno pini 0 ile 13 ya da A0 ile A5 olmalı, '{pin}' geçersiz; hesap yapılamadı.")
        n = int(pin)
        if tip == "analog_giris":
            raise _Hata(f"{ad}: analog giriş için A0 ile A5 pinlerini kullan; hesap yapılamadı.")
        if tip == "pwm_cikis" and n not in (3, 5, 6, 9, 10, 11):
            raise _Hata(f"{ad}: Uno'da PWM pinleri 3, 5, 6, 9, 10, 11; {n} PWM değil. Hesap yapılamadı.")
        if n in (0, 1):
            uy.append(f"{ad}: pin {n} seri port (USB) pinidir, seri izleme ve yükleme ile çakışır")
        if n == 13:
            uy.append(f"{ad}: pin 13'te kart üstü LED vardır")
    return uy


def _planla(p: dict) -> tuple:
    kart, kd = _kart(p)
    v = p.get("cihazlar")
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            raise _Hata("Cihazlar geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(v, list) or not v:
        raise _Hata("Cihaz listesi gerekli ([{ad, tip, pin}]); hesap yapılamadı.")
    if len(v) > 30:
        raise _Hata("En çok 30 cihaz desteklenir; hesap yapılamadı.")
    cih = []
    adlar = set()
    kullanilan = {}
    uyarilar = []
    for i, d in enumerate(v, 1):
        if not isinstance(d, dict):
            raise _Hata(f"{i}. cihaz geçersiz; hesap yapılamadı.")
        ad = str(d.get("ad") or "").strip()
        if not _AD.match(ad):
            raise _Hata(f"{i}. cihazın adı geçerli değil ('{ad}'); harf ya da alt çizgiyle başlayan, yalnızca harf, rakam ve alt çizgi içeren ad ver. Hesap yapılamadı.")
        if ad.lower() in adlar:
            raise _Hata(f"'{ad}' adı birden fazla cihazda kullanılmış; hesap yapılamadı.")
        adlar.add(ad.lower())
        tip = str(d.get("tip") or "").strip().lower()
        if tip not in _TIPLER:
            raise _Hata(f"{ad} için tip {', '.join(_TIPLER)} olmalı; hesap yapılamadı.")
        cih.append({"ad": ad, "tip": tip, "pin": None, "ters": bool(d.get("ters")) if isinstance(d.get("ters"), bool) else str(d.get("ters") or "").lower() in ("1", "true", "evet"),
                    "pull": str(d.get("pull") or "up").strip().lower(), "istek": d.get("pin")})
        if cih[-1]["pull"] not in ("up", "down", "yok"):
            raise _Hata(f"{ad} için pull up, down ya da yok olmalı; hesap yapılamadı.")
    i2c_var = any(c["tip"] == "i2c" for c in cih)
    rezerve = set(kd["i2c"]) if i2c_var else set()
    for c in cih:
        if c["tip"] == "i2c":
            c["pin"] = f"SDA {kd['i2c'][0]}, SCL {kd['i2c'][1]}"
            continue
        if c["istek"] is not None and str(c["istek"]).strip() != "":
            pin = _pin_str(c["istek"])
            uyarilar += _pin_kontrol(kart, c["tip"], pin, c["ad"])
            if pin in rezerve:
                raise _Hata(f"{c['ad']}: {pin} I2C cihazı için ayrıldı (SDA, SCL); başka pin seç. Hesap yapılamadı.")
            if pin in kullanilan:
                raise _Hata(f"{c['ad']}: {pin} pini {kullanilan[pin]} tarafından zaten kullanılıyor; hesap yapılamadı.")
            kullanilan[pin] = c["ad"]
            c["pin"] = pin
    for c in cih:
        if c["pin"] is not None:
            continue
        aday = next((x for x in kd["havuz"][c["tip"]] if x not in kullanilan and x not in rezerve), None)
        if aday is None:
            raise _Hata(f"{c['ad']} için {kd['ad']} kartında boş uygun pin kalmadı; cihaz sayısını azalt ya da pin ver. Hesap yapılamadı.")
        kullanilan[aday] = c["ad"]
        c["pin"] = aday
        c["oto"] = True
    return kart, kd, cih, uyarilar


def _pin_tablosu(kd: dict, cih: list, uyarilar: list) -> str:
    sat = [f"{c['ad']}; {c['tip']}; {c['pin'] if c['tip'] == 'i2c' else ('pin ' + c['pin'])}" + (" (otomatik atandı)" if c.get("oto") else "") for c in cih]
    s = f"{kd['ad']}, {len(cih)} cihaz. Ad; tip; pin:\n" + "\n".join(sat)
    if uyarilar:
        s += "\nUyarılar: " + "; ".join(uyarilar) + "."
    return s


def _pin_plani(p: dict) -> str:
    kart, kd, cih, uy = _planla(p)
    return _pin_tablosu(kd, cih, uy) + "\nPin planı kart varyantına bağlıdır; DevKit üzerindeki pin etiketlerini ve kullandığın modülü kontrol et."


def _num(p: dict, ad: str, varsayilan: float, alt: float, ust: float, etiket: str) -> float:
    v = p.get(ad)
    if v is None or (isinstance(v, str) and not v.strip()):
        return varsayilan
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; hesap yapılamadı.")
    if not (math.isfinite(x) and alt < x <= ust):
        raise _Hata(f"{etiket} {alt} değerinden büyük ve en çok {ust} olmalı; hesap yapılamadı.")
    return x


def _sayi(x: float) -> str:
    return f"{x:.4f}".rstrip("0").rstrip(".")


def _kod(p: dict) -> str:
    kart, kd, cih, uy = _planla(p)
    ms = int(_num(p, "ornekleme_ms", 100, 0, 600000, "Örnekleme aralığı"))
    hiz = int(_num(p, "seri_hizi", 115200, 0, 4000000, "Seri hız"))
    ks = p.get("kurallar") or []
    if isinstance(ks, str):
        try:
            ks = json.loads(ks)
        except ValueError:
            raise _Hata("Kurallar geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(ks, list):
        raise _Hata("Kurallar bir liste olmalı; hesap yapılamadı.")
    by = {c["ad"]: c for c in cih}
    kural = []
    for i, k in enumerate(ks, 1):
        if not isinstance(k, dict):
            raise _Hata(f"{i}. kural geçersiz; hesap yapılamadı.")
        g, c = str(k.get("giris") or ""), str(k.get("cikis") or "")
        if g not in by or by[g]["tip"] != "analog_giris":
            raise _Hata(f"{i}. kuralın girişi cihaz listesinde analog_giris olmalı ('{g}'); hesap yapılamadı.")
        if c not in by or by[c]["tip"] != "dijital_cikis":
            raise _Hata(f"{i}. kuralın çıkışı cihaz listesinde dijital_cikis olmalı ('{c}'); hesap yapılamadı.")
        try:
            es = float(str(k.get("esik")).replace(",", "."))
            hs = float(str(k.get("histerezis", 0)).replace(",", ".")) if k.get("histerezis") not in (None, "") else 0.0
        except (TypeError, ValueError):
            raise _Hata(f"{i}. kuralın eşik ve histerezis değerleri sayı olmalı; hesap yapılamadı.")
        if not (math.isfinite(es) and math.isfinite(hs)) or hs < 0:
            raise _Hata(f"{i}. kuralın eşiği sayı, histerezisi sıfır ya da pozitif olmalı; hesap yapılamadı.")
        yon = str(k.get("yon") or "ustunde").strip().lower()
        if yon not in ("ustunde", "altinda"):
            raise _Hata(f"{i}. kuralın yönü ustunde ya da altinda olmalı; hesap yapılamadı.")
        kural.append((g, c, es, hs, yon))
    esp = kart == "esp32"
    L = [f"// {kd['ad']} taslak kod (otomatik üretildi, derleyip dene)"]
    if any(c["tip"] == "i2c" for c in cih):
        L.append("#include <Wire.h>")
    L.append("")
    for c in cih:
        if c["tip"] == "i2c":
            continue
        pin = c["pin"]
        L.append(f"const int PIN_{c['ad'].upper()} = {pin};")
    L.append(f"const unsigned long OKUMA_ARALIGI_MS = {ms};")
    L.append("unsigned long sonOkuma = 0;")
    for c in cih:
        if c["tip"] == "dijital_giris":
            L.append(f"bool durum_{c['ad']} = false;")
        elif c["tip"] == "analog_giris":
            L.append(f"int ham_{c['ad']} = 0;")
        elif c["tip"] == "dijital_cikis":
            L.append(f"bool acik_{c['ad']} = false;")
    L += ["", "void setup() {", f"  Serial.begin({hiz});"]
    if any(c["tip"] == "i2c" for c in cih):
        L.append("  Wire.begin();")
    for c in cih:
        a, pn = c["ad"], f"PIN_{c['ad'].upper()}"
        if c["tip"] == "dijital_giris":
            mod = {"up": "INPUT_PULLUP", "down": "INPUT_PULLDOWN" if esp else "INPUT", "yok": "INPUT"}[c["pull"]]
            L.append(f"  pinMode({pn}, {mod});")
        elif c["tip"] == "dijital_cikis":
            L.append(f"  pinMode({pn}, OUTPUT);")
            L.append(f"  digitalWrite({pn}, {'HIGH' if c['ters'] else 'LOW'});  // başlangıçta kapalı")
        elif c["tip"] == "pwm_cikis":
            if esp:
                L.append(f"  ledcAttach({pn}, 5000, 8);  // 5 kHz, 8 bit (Arduino-ESP32 3.x)")
            else:
                L.append(f"  pinMode({pn}, OUTPUT);")
        elif c["tip"] == "analog_giris" and esp:
            L.append(f"  // {pn} analog giriş: analogRead 0-4095, en çok 3,3 V")
    L += ["}", "", "void loop() {", "  unsigned long simdi = millis();", "  if (simdi - sonOkuma < OKUMA_ARALIGI_MS) return;", "  sonOkuma = simdi;", ""]
    for c in cih:
        a, pn = c["ad"], f"PIN_{c['ad'].upper()}"
        if c["tip"] == "dijital_giris":
            aktif = "HIGH" if c["pull"] == "down" or c["pull"] == "yok" else "LOW"
            L.append(f"  durum_{a} = (digitalRead({pn}) == {aktif});  // {'pull-up: basılınca LOW' if aktif == 'LOW' else 'aktif HIGH'}")
        elif c["tip"] == "analog_giris":
            L.append(f"  ham_{a} = analogRead({pn});")
    for g, cc, es, hs, yon in kural:
        a = f"acik_{cc}"
        if yon == "ustunde":
            L.append(f"  if (ham_{g} >= {_sayi(es)}) {a} = true; else if (ham_{g} <= {_sayi(es - hs)}) {a} = false;")
        else:
            L.append(f"  if (ham_{g} <= {_sayi(es)}) {a} = true; else if (ham_{g} >= {_sayi(es + hs)}) {a} = false;")
    for c in cih:
        if c["tip"] == "dijital_cikis":
            on, off = ("LOW", "HIGH") if c["ters"] else ("HIGH", "LOW")
            L.append(f"  digitalWrite(PIN_{c['ad'].upper()}, acik_{c['ad']} ? {on} : {off});")
    L.append("")
    veri = [c for c in cih if c["tip"] in ("dijital_giris", "analog_giris")]
    if veri:
        parts = []
        for c in veri:
            v = f"durum_{c['ad']}" if c["tip"] == "dijital_giris" else f"ham_{c['ad']}"
            parts.append(f'  Serial.print("{c["ad"]}="); Serial.print({v}); Serial.print(" ");')
        L += parts + ["  Serial.println();"]
    L.append("}")
    ek = []
    if kural:
        ek.append("Eşik kuralları ham ADC sayımına göredir (" + ("0-4095" if esp else "0-1023") + "); fiziksel değere çevirmek için kalibrasyon ve sensör formülü sana aittir")
    if any(c["tip"] == "pwm_cikis" for c in cih):
        ek.append("PWM çıkışına " + ("ledcWrite(pin, 0-255)" if esp else "analogWrite(pin, 0-255)") + " ile değer yaz, taslakta döngüde yazılmıyor")
    s = _pin_tablosu(kd, cih, uy) + "\n" + ("Notlar: " + "; ".join(ek) + ". " if ek else "") + "Arduino kodu:\n" + "\n".join(L)
    return s


def _devre(p: dict) -> str:
    kart, kd, cih, uy = _planla(p)
    vcc = _num(p, "besleme_v", kd["gerilim"], 0, 24, "Besleme gerilimi")
    vf = _num(p, "led_vf", 2.0, 0, 12, "LED Vf")
    ima = _num(p, "led_akimi_ma", 10.0, 0, 1000, "LED akımı")
    n = []
    if any(c["tip"] == "dijital_cikis" for c in cih):
        if vcc <= vf:
            raise _Hata("Besleme gerilimi LED ileri geriliminden büyük olmalı; hesap yapılamadı.")
        r = (vcc - vf) / (ima / 1000.0)
        std = next((e * 10 ** d for d in range(0, 7) for e in _E12 if e * 10 ** d >= r - 1e-9), None)
        gercek = (vcc - vf) / std * 1000.0
        n.append(f"LED için seri direnç: ({_sayi(vcc)} V - {_sayi(vf)} V) / {_sayi(ima)} mA = {_sayi(r)} ohm; bir sonraki E12 değeri {std} ohm, gerçek akım yaklaşık {gercek:.1f} mA".replace(".", ","))
        n.append("Röle modülü ya da motor çıkışını pine doğrudan bağlama: pin akımı sınırlıdır (tipik olarak birkaç yüz mA altında, yük için transistör ya da hazır röle kartı kullan), röle bobinine ters diyot gerekir, modülün giriş mantığı (aktif LOW olabilir) için 'ters' seçeneğini kullan")
    if any(c["tip"] == "dijital_giris" for c in cih):
        n.append("Buton: bir ucu pine, diğer ucu GND; kodda dahili pull-up açık, basılınca pin LOW okunur. Mekanik buton sıçraması için okuma aralığı ya da yazılım debounce kullan")
    if any(c["tip"] == "analog_giris" for c in cih):
        n.append(("ESP32 analog girişine en çok 3,3 V uygula, 5 V sensör çıkışını gerilim bölücüyle düşür; ADC doğrusal değildir, hassas ölçümde kalibre et" if kart == "esp32"
                  else "Uno analog girişine en çok 5 V uygula; ADC 10 bit (0-1023)"))
    if any(c["tip"] == "pwm_cikis" for c in cih):
        n.append("PWM çıkışı güç sürmez: motor ya da güçlü LED için MOSFET/sürücü kullan, ortak GND bağla, motorda ters diyot ve ayrı besleme kullan")
    if any(c["tip"] == "i2c" for c in cih):
        n.append(f"I2C: SDA pin {kd['i2c'][0]}, SCL pin {kd['i2c'][1]}; hatta 4,7 kohm pull-up gerekebilir (çoğu modülde var), cihazın adresi ve gerilimi ({_sayi(kd['gerilim']).replace('.', ',')} V uyumu) kontrol edilmeli")
    if kart == "esp32":
        n.append("ESP32 pinleri 3,3 V mantıktır ve 5 V toleranslı değildir; 5 V sinyal için seviye dönüştürücü kullan")
    n.append("Tüm modüllerin GND'sini ortak bağla ve kartın USB akım sınırını aşan yükleri harici beslemeyle sür")
    return _pin_tablosu(kd, cih, uy) + "\nBağlantı notları:\n" + "\n".join(f"{i}. {x}." for i, x in enumerate(n, 1))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"pin_plani": _pin_plani, "kod_uret": _kod, "devre_notu": _devre}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: pin_plani, kod_uret, devre_notu."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
