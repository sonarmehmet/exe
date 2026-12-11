"""Parola gücü analizi, güvenli parola üretici, sızıntı kontrolü (k-anonimlik) ve hesap güvenliği kontrol listesi (S074). Parola kaydedilmez, çıktıya yazılmaz."""

from __future__ import annotations

import hashlib
import json
import math
import re
import secrets
import string
import urllib.error
import urllib.request

PLUGIN = {
    "name": "parola_guvenlik",
    "description": (
        "Parola güvenliği yardımcısı. islem=guc: verilen parolanın uzunluğu, karakter çeşitliliği, tahmini entropisi (bit), yaygın parola, ardışık ya da klavye dizilimi ve tekrar cezaları, "
        "tahmini kırılma süresi (çevrimdışı hızlı saldırı varsayımıyla) ve güçlendirme önerileri; parolanın kendisini çıktıda göstermez, kaydetmez. "
        "islem=uret: kriptografik rastgele parola (uzunluk 8-128, buyuk, kucuk, rakam, sembol seçenekleri, benzer_karakterleri_cikar, okunabilir=true heceli telaffuz edilebilir parola); adet 1-10. "
        "islem=sizinti: parolanın bilinen veri sızıntılarında geçip geçmediğini Have I Been Pwned aralık servisiyle (k-anonimlik: yalnız SHA-1 özetinin ilk 5 karakteri gönderilir, parola ağa çıkmaz) kontrol eder; internet gerekir. "
        "islem=kontrol_listesi: hesap güvenliği kontrol listesi (hesap_turu: genel, e_posta, banka, sosyal, is). "
        "Örnekler: 'bu parola güçlü mü', '16 karakterlik güçlü parola üret', 'parolam sızmış mı', 'hesap güvenliği listesi'. "
        "Güç hesabı tahmindir: gerçek güvenlik parolanın başka yerde kullanılmamasına, çok adımlı doğrulamaya ve sitenin parolayı nasıl sakladığına da bağlıdır. Parola yöneticisi kullanmayı öneririm."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["guc", "uret", "sizinti", "kontrol_listesi"], "description": "Yapılacak işlem."},
            "parola": {"type": "string", "description": "Analiz edilecek parola (guc ve sizinti için)."},
            "uzunluk": {"type": "number", "description": "uret: parola uzunluğu 8-128. Varsayılan 16."},
            "adet": {"type": "number", "description": "uret: kaç parola. Varsayılan 1, en çok 10."},
            "buyuk": {"type": "boolean", "description": "Büyük harf içersin. Varsayılan evet."},
            "kucuk": {"type": "boolean", "description": "Küçük harf içersin. Varsayılan evet."},
            "rakam": {"type": "boolean", "description": "Rakam içersin. Varsayılan evet."},
            "sembol": {"type": "boolean", "description": "Sembol içersin. Varsayılan evet."},
            "benzer_karakterleri_cikar": {"type": "boolean", "description": "0 O o 1 l I gibi karışan karakterleri çıkar. Varsayılan hayır."},
            "okunabilir": {"type": "boolean", "description": "Heceli, telaffuz edilebilir parola üret (sembol ve rakam sona eklenir). Varsayılan hayır."},
            "hesap_turu": {"type": "string", "enum": ["genel", "e_posta", "banka", "sosyal", "is"], "description": "kontrol_listesi türü."},
        },
        "required": ["islem"],
    },
}


class _Hata(Exception):
    pass


_YAYGIN = {
    "123456", "123456789", "12345678", "1234567", "12345", "1234", "111111", "000000", "123123", "654321", "666666", "121212", "112233", "1q2w3e4r", "1qaz2wsx",
    "password", "passw0rd", "p@ssw0rd", "p@ssword", "qwerty", "qwerty123", "qwertyuiop", "abc123", "abcd1234", "iloveyou", "admin", "admin123", "letmein", "welcome", "monkey",
    "dragon", "master", "login", "football", "baseball", "sunshine", "princess", "shadow", "superman", "trustno1", "azerty", "zaq12wsx",
    "sifre", "sifre123", "parola", "parola123", "sevgilim", "seni seviyorum", "benim", "fenerbahce", "galatasaray", "besiktas", "trabzonspor", "turkiye", "istanbul", "ankara",
    "mehmet", "ahmet", "mustafa", "ayse", "fatma", "kerem", "12345678910", "1234567890", "0123456789", "987654321", "55555555", "11111111", "00000000",
}
_KLAVYE = ["qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890", "qwertzuiop", "ertyuiopgu", "asdfghjklsi", "zxcvbnmoc"]
_SESLI = "aeiou"
_SESSIZ = "bcdfghjklmnprstvyz"
_BENZER = set("0Oo1lI|5S2Z8B")


_TR = {"ı": "i", "İ": "i", "ş": "s", "Ş": "s", "ğ": "g", "Ğ": "g", "ü": "u", "Ü": "u", "ö": "o", "Ö": "o", "ç": "c", "Ç": "c"}


def _norm(s: str) -> str:
    return "".join(_TR.get(c, c) for c in s).lower()


def _havuz(p: str) -> int:
    h = 0
    if re.search(r"[a-zçğıöşü]", p):
        h += 29
    if re.search(r"[A-ZÇĞİÖŞÜ]", p):
        h += 29
    if re.search(r"\d", p):
        h += 10
    if re.search(r"[^\w\s]|_", p):
        h += 33
    if re.search(r"\s", p):
        h += 1
    return max(h, 1)


def _desenler(p: str):
    """(ceza_bit, notlar): ardışık, klavye, tekrar, yıl desenleri."""
    n = _norm(p)
    notlar = []
    ceza = 0.0
    # ardışık (abc, 321)
    for i in range(len(n) - 2):
        a, b, c = ord(n[i]), ord(n[i + 1]), ord(n[i + 2])
        if (b - a == 1 and c - b == 1) or (a - b == 1 and b - c == 1):
            ceza += math.log2(_havuz(p))
            if "ardışık" not in " ".join(notlar):
                notlar.append("ardışık karakterler (abc, 123 gibi)")
    # klavye dizilimi
    for sira in _KLAVYE:
        for dizi in (sira, sira[::-1]):
            for i in range(len(dizi) - 3):
                if dizi[i:i + 4] in n:
                    ceza += 3 * math.log2(_havuz(p))
                    if not any("klavye" in x for x in notlar):
                        notlar.append("klavye dizilimi (qwer, asdf gibi)")
    # tekrar: aynı karakter 3+ ya da blok tekrarı
    if re.search(r"(.)\1\1", n):
        ceza += 2 * math.log2(_havuz(p))
        notlar.append("aynı karakterin tekrarı")
    m = re.fullmatch(r"(.{2,6}?)\1+", n)
    if m:
        ceza += (len(n) - len(m.group(1))) * math.log2(_havuz(p)) * 0.9
        notlar.append("kısa bir bloğun tekrarı")
    # yıl
    if re.search(r"(19|20)\d{2}", n):
        ceza += 4 * math.log2(10) - 6.5
        notlar.append("yıl biçiminde sayı (tahmin edilebilir)")
    return ceza, notlar


def _sure(saniye: float) -> str:
    if saniye < 1:
        return "bir saniyeden kısa"
    if saniye > 3.15e7 * 1e9:
        return "milyarlarca yıldan uzun (pratikte kırılamaz)"
    for ad, b in (("saniye", 60), ("dakika", 60), ("saat", 24), ("gün", 365), ("yıl", 1000), ("bin yıl", 1000), ("milyon yıl", 1000), ("milyar yıl", 1e30)):
        if saniye < b:
            return f"yaklaşık {saniye:.0f} {ad}"
        saniye /= b
    return "milyarlarca yıldan uzun"


def _guc(p: dict) -> str:
    par = p.get("parola")
    if par is None or par == "":
        raise _Hata("Analiz edilecek parola (parola) gerekli; işlem yapılmadı.")
    par = str(par)
    if len(par) > 256:
        raise _Hata("Parola en çok 256 karakter olabilir; işlem yapılmadı.")
    n = len(par)
    havuz = _havuz(par)
    ham = n * math.log2(havuz)
    ceza, notlar = _desenler(par)
    yaygin = _norm(par) in _YAYGIN or re.sub(r"[^a-z]", "", _norm(par)) in _YAYGIN and len(par) <= 12
    cesit = sum(bool(re.search(r, par)) for r in (r"[a-zçğıöşü]", r"[A-ZÇĞİÖŞÜ]", r"\d", r"[^\w\s]|_"))
    benzersiz = len(set(par))
    etkin = max(0.0, ham - ceza)
    if benzersiz <= max(2, n // 4):
        etkin = min(etkin, benzersiz * math.log2(havuz) + 2)
    if re.fullmatch(r"[A-Za-zçğıöşüÇĞİÖŞÜ ]+", par) and etkin > 64:
        etkin = 64.0
        notlar.append("yalnız harf ve boşluktan oluşuyor: sözcük temelli parola ifadelerinde güvenlik, sözcüklerin gerçekten rastgele seçilmesine bağlıdır, ünlü cümleler ve şarkı sözleri tahmin edilir (en çok 64 bit sayıldı)")
    if yaygin:
        etkin = min(etkin, 10.0)
        notlar.insert(0, "yaygın bir parola ya da ad/sözcük üzerine kurulu")
    if etkin < 28:
        seviye = "çok zayıf"
    elif etkin < 36:
        seviye = "zayıf"
    elif etkin < 60:
        seviye = "orta"
    elif etkin < 80:
        seviye = "güçlü"
    else:
        seviye = "çok güçlü"
    cevrimdisi = 2 ** etkin / 2 / 1e10
    cevrimici = 2 ** etkin / 2 / 1e3
    s = (f"Parola değerlendirmesi: {seviye}. Uzunluk {n}, karakter türü {cesit}/4, farklı karakter {benzersiz}; tahmini etkin entropi {etkin:.0f} bit "
         f"(ham {ham:.0f} bit, desen cezası {min(ceza, ham):.0f} bit). ")
    if notlar:
        s += "Bulunan zayıflıklar: " + "; ".join(notlar) + ". "
    s += (f"Tahmini kırılma süresi: saniyede 10 milyar denemeyle çevrimdışı saldırıda {_sure(cevrimdisi)}, sınırlı (saniyede 1000 deneme) çevrimiçi saldırıda {_sure(cevrimici)}. ")
    oneri = []
    if n < 12:
        oneri.append("en az 12, tercihen 16 karakter yap")
    if cesit < 3 and n < 16:
        oneri.append("büyük harf, rakam ya da sembol ekle ya da uzun bir parola ifadesi kullan")
    if notlar:
        oneri.append("tahmin edilebilir desenlerden (ardışık, klavye, yıl, kişisel ad) kaçın")
    oneri.append("bu parolayı başka hesapta kullanma ve çok adımlı doğrulamayı aç")
    return s + "Öneri: " + "; ".join(oneri) + ". Bu bir tahmindir; parola çıktıda gösterilmedi ve kaydedilmedi."


def _bool(v, vars_):
    if v in (None, ""):
        return vars_
    return str(v).strip().lower() not in ("false", "hayır", "hayir", "0", "no")


def _say(p, ad, etiket, vars_, lo, hi):
    v = p.get(ad)
    if v in (None, ""):
        return vars_
    try:
        x = int(float(str(v).replace(",", ".")))
    except (TypeError, ValueError):
        raise _Hata(f"{etiket} geçerli bir sayı olmalı; işlem yapılmadı.")
    if not lo <= x <= hi:
        raise _Hata(f"{etiket} {lo} ile {hi} arasında olmalı; işlem yapılmadı.")
    return x


def _heceli(uz: int, sembol: bool, rakam: bool, buyuk: bool) -> str:
    sonuc = ""
    ek = (2 if rakam else 0) + (1 if sembol else 0)
    govde = max(4, uz - ek)
    while len(sonuc) < govde:
        sonuc += secrets.choice(_SESSIZ) + secrets.choice(_SESLI)
    sonuc = sonuc[:govde]
    if buyuk:
        sonuc = sonuc[0].upper() + sonuc[1:]
    if rakam:
        sonuc += "".join(secrets.choice(string.digits) for _ in range(2))
    if sembol:
        sonuc += secrets.choice("!?+-=#%&*")
    return sonuc


def _uret(p: dict) -> str:
    uz = _say(p, "uzunluk", "Uzunluk", 16, 8, 128)
    adet = _say(p, "adet", "Adet", 1, 1, 10)
    buyuk, kucuk, rakam, sembol = (_bool(p.get(a), True) for a in ("buyuk", "kucuk", "rakam", "sembol"))
    ben = _bool(p.get("benzer_karakterleri_cikar"), False)
    oku = _bool(p.get("okunabilir"), False)
    if oku:
        liste = [_heceli(uz, sembol, rakam, buyuk) for _ in range(adet)]
        bit = (uz - (2 if rakam else 0) - (1 if sembol else 0)) / 2 * (math.log2(len(_SESSIZ)) + math.log2(len(_SESLI))) + (2 * math.log2(10) if rakam else 0) + (math.log2(9) if sembol else 0)
        return "Heceli parola" + ("lar" if adet > 1 else "") + ": " + "  ".join(liste) + f". Tahmini entropi yaklaşık {bit:.0f} bit. Bunları bir parola yöneticisine kaydet; sohbette paylaşılan parolayı gerçek hesapta kullanmak yerine yenisini üret."
    setler = []
    if kucuk:
        setler.append(string.ascii_lowercase)
    if buyuk:
        setler.append(string.ascii_uppercase)
    if rakam:
        setler.append(string.digits)
    if sembol:
        setler.append("!@#$%^&*()-_=+[]{};:,.?")
    if not setler:
        raise _Hata("En az bir karakter türü seçilmeli; işlem yapılmadı.")
    if ben:
        setler = ["".join(c for c in s if c not in _BENZER) for s in setler]
    havuz = "".join(setler)
    if uz < len(setler):
        raise _Hata("Uzunluk seçilen tür sayısından az olamaz; işlem yapılmadı.")
    liste = []
    for _ in range(adet):
        while True:
            par = [secrets.choice(s) for s in setler] + [secrets.choice(havuz) for _ in range(uz - len(setler))]
            secrets.SystemRandom().shuffle(par)
            sonuc = "".join(par)
            if all(any(c in s for c in sonuc) for s in setler):
                break
        liste.append(sonuc)
    bit = uz * math.log2(len(set(havuz)))
    return (f"Parola{'lar' if adet > 1 else ''} ({uz} karakter): " + "  ".join(liste) + f". Tahmini entropi yaklaşık {bit:.0f} bit. "
            "Kriptografik rastgele üretildi, hiçbir yerde kaydedilmedi; bir parola yöneticisine kaydet ve başka hesapta tekrar kullanma.")


def _sizinti(p: dict) -> str:
    par = p.get("parola")
    if par in (None, ""):
        raise _Hata("Kontrol edilecek parola gerekli; işlem yapılmadı.")
    h = hashlib.sha1(str(par).encode("utf-8")).hexdigest().upper()  # noqa: S324 (servis SHA-1 ister)
    pre, suf = h[:5], h[5:]
    try:
        istek = urllib.request.Request(f"https://api.pwnedpasswords.com/range/{pre}", headers={"User-Agent": "JARVIS-parola-kontrol", "Add-Padding": "true"})
        with urllib.request.urlopen(istek, timeout=10) as r:
            govde = r.read().decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError, ValueError):
        raise _Hata("Sızıntı servisine ulaşılamadı (internet ya da engel olabilir); kontrol yapılamadı. Parolanın kendisi ağa gönderilmez.")
    for sat in govde.splitlines():
        a, _, sayi = sat.partition(":")
        if a.strip().upper() == suf:
            try:
                n = int(sayi.strip())
            except ValueError:
                n = 0
            if n > 0:
                return f"Bu parola bilinen veri sızıntılarında {n} kez görülmüş; kullanma, bu parolayı kullandığın her hesapta değiştir. (Yalnızca özetin ilk 5 karakteri gönderildi, parola ağa çıkmadı.)"
    return "Bu parola Have I Been Pwned sızıntı kayıtlarında bulunmadı. Bu, parolanın güçlü olduğu anlamına gelmez; güç için islem=guc kullan. (Yalnızca özetin ilk 5 karakteri gönderildi.)"


_LISTE = {
    "genel": ["Her hesap için farklı ve uzun (en az 14 karakter) parola kullan; bir parola yöneticisi kullan.", "Çok adımlı doğrulamayı (2FA) aç; mümkünse SMS yerine uygulama ya da güvenlik anahtarı seç.",
              "Kurtarma e-postası ve telefon numarasını güncel tut; yedek kodları çevrimdışı sakla.", "Şüpheli bağlantı ve eklere tıklama; adres çubuğundaki alan adını kontrol et.",
              "Cihazını ve tarayıcını güncel tut, ekran kilidi kullan.", "Kullanmadığın hesapları kapat; hesap etkinliği ve oturum açılan cihazlar listesini düzenli gözden geçir."],
    "e_posta": ["E-posta tüm hesapların anahtarıdır: bu hesaba başka hiçbir yerde kullanmadığın en güçlü parolayı ver.", "2FA aç ve kurtarma seçeneklerini kontrol et.",
                "Yönlendirme (forwarding) ve filtre kurallarında senin eklemediğin bir kural var mı bak.", "Bağlı üçüncü taraf uygulama ve izinleri gözden geçir.", "Eski ve kullanılmayan oturumları kapat."],
    "banka": ["Bankacılık parolasını yalnız bankada kullan, bir yere yazma.", "Mobil bankacılıkta biyometrik ve bildirimleri aç; işlem limitlerini ihtiyacına göre düşür.",
              "Banka seni asla telefonla ya da mesajla parola, SMS kodu ya da kart bilgisi istemez; isteyene verme ve bankayı resmi numaradan ara.", "Yalnız resmi uygulama ve resmi adresi (yer imi) kullan.",
              "Hesap hareketleri için anlık bildirim aç."],
    "sosyal": ["Her platforma ayrı parola ver, 2FA aç.", "Gizlilik ayarlarını gözden geçir; konum ve telefon numarasını gereksiz paylaşma.", "Tanımadığın kişilerin mesajlarındaki bağlantılara tıklama; 'hesabın kapanacak' mesajlarına dikkat et.",
               "Bağlı uygulamaları ve oturum açılan cihazları düzenli kontrol et."],
    "is": ["İş hesabı parolasını kişisel hesaplarda kullanma.", "Şirketin parola ve 2FA politikasına uy; paylaşılan hesaplarda parola yöneticisinin paylaşım özelliğini kullan.", "Dosyaları yetkisiz bulut hizmetlerine yükleme.",
           "Ekrandan ayrılırken kilitle; halka açık Wi-Fi'de VPN kullan.", "Phishing şüphesini BT birimine hemen bildir."],
}


def _kontrol_listesi(p: dict) -> str:
    t = str(p.get("hesap_turu") or "genel").strip().lower()
    if t not in _LISTE:
        raise _Hata("Hesap türü genel, e_posta, banka, sosyal ya da is olmalı; işlem yapılmadı.")
    return f"Hesap güvenliği kontrol listesi ({t}): " + " ".join(f"{i}) {m}" for i, m in enumerate(_LISTE[t], 1))


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"guc": _guc, "uret": _uret, "sizinti": _sizinti, "kontrol_listesi": _kontrol_listesi}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: guc, uret, sizinti, kontrol_listesi."
        return fn(p)
    except _Hata as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
