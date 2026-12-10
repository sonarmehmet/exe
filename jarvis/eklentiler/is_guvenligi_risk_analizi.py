"""İş güvenliği risk analizi: 5x5 risk matrisi, kalan risk, KKD listesi ve iş izin formu şablonu (S050)."""

from __future__ import annotations

import json

PLUGIN = {
    "name": "is_guvenligi_risk_analizi",
    "description": (
        "İş sağlığı ve güvenliği için yardımcı. islem=risk_matrisi: tehlike listesinden (ad, olasılık 1-5, şiddet 1-5, isteğe bağlı kontrol sonrası olasılık ve şiddet) 5x5 matrise göre risk skoru, seviye, öncelik sırası ve aksiyon süresi önerisi. "
        "islem=kkd_listesi: tehlike türlerine (gürültü, düşme, kimyasal, toz, elektrik, sıcak iş, kesici, ezilme, göz, el, ayak, trafik) göre önerilen kişisel koruyucu donanım türleri. "
        "islem=is_izni: sıcak iş, yüksekte çalışma, kapalı alan, elektrik ya da genel iş için iş izin formu şablonu (alanlar, kontrol maddeleri, imzalar). "
        "Örnekler: 'forklift çarpması olasılık 3 şiddet 5 risk', 'yüksekte çalışma ve gürültü için KKD', 'kapalı alan iş izni formu'. "
        "Olasılık ve şiddet puanlarını sen verirsin, tesisinin risk değerlendirme yöntemine göre; seviye eşikleri verilmezse 4, 9, 16 kullanılır (düşük 1-4, orta 5-9, yüksek 10-16, çok yüksek 17-25) ve çıktıda yazar, kurumun kendi eşiğini esikler ile verebilirsin. "
        "Sonuç hazırlık amaçlıdır; resmî risk değerlendirmesi, iş izni ve KKD seçimi yetkili iş güvenliği uzmanı ve geçerli mevzuat ile standartlara göre yapılır ve imzalanır."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["risk_matrisi", "kkd_listesi", "is_izni"], "description": "Yapılacak iş."},
            "tehlikeler": {"type": "array", "description": "Tehlikeler: [{ad, olasilik, siddet, sonra_olasilik, sonra_siddet, kontrol}]. Puanlar 1 ile 5 arası.", "items": {"type": "object"}},
            "esikler": {"type": "array", "description": "Üç eşik [düşük_üst, orta_üst, yüksek_üst]. Varsayılan [4, 9, 16].", "items": {"type": "number"}},
            "turler": {"type": "array", "description": "KKD için tehlike türleri listesi.", "items": {"type": "string"}},
            "tur": {"type": "string", "enum": ["sicak_is", "yukseklik", "kapali_alan", "elektrik", "genel"], "description": "İş izni türü."},
        },
        "required": ["islem"],
    },
}

_TR = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "İ": "i", "ö": "o", "ş": "s", "ü": "u", "Ç": "c", "Ğ": "g", "Ö": "o", "Ş": "s", "Ü": "u", "I": "i"})

_AKSIYON = {
    "Düşük": "kabul edilebilir, mevcut kontroller sürdürülür ve izlenir",
    "Orta": "makul sürede (örneğin bir kaç ay içinde) iyileştirme planı yapılır",
    "Yüksek": "kısa sürede (örneğin günler ile haftalar içinde) önlem alınır, o zamana kadar geçici kontroller uygulanır",
    "Çok yüksek": "faaliyet önlem alınana kadar durdurulur ya da başlatılmaz, acil önlem gerekir",
}

# tür -> (ad, [KKD türleri])
_KKD = {
    "gurultu": ("Gürültü", ["kulak tıkacı ya da kulaklık (gürültü seviyesine uygun)"]),
    "dusme": ("Yüksekten düşme", ["emniyet kemeri (tam vücut) ve bağlantı halatı", "baret (çene bağlantılı)", "kaymaz tabanlı ayakkabı"]),
    "kimyasal": ("Kimyasal", ["kimyasala dayanıklı eldiven (kimyasala göre malzeme seçilir)", "koruyucu gözlük ya da yüz siperi", "koruyucu önlük ya da tulum", "gerekirse solunum maskesi (filtre tipi güvenlik bilgi formuna göre)"]),
    "toz": ("Toz ve duman", ["toz maskesi ya da yarım yüz maskesi (partikül filtreli)", "koruyucu gözlük"]),
    "elektrik": ("Elektrik", ["yalıtkan eldiven (gerilim sınıfına uygun)", "yalıtkan tabanlı ayakkabı", "yüz siperi (ark için)", "yalıtkan el aletleri"]),
    "sicak_is": ("Sıcak iş (kaynak, taşlama)", ["kaynak maskesi ya da yüz siperi", "kaynak eldiveni", "alev geciktirici tulum ve önlük", "çelik burunlu ayakkabı"]),
    "kesici": ("Kesici ve delici", ["kesilmeye dayanıklı eldiven", "koruyucu gözlük", "çelik burunlu ayakkabı"]),
    "ezilme": ("Ezilme ve düşen cisim", ["baret", "çelik burunlu ayakkabı", "koruyucu eldiven"]),
    "goz": ("Göze çarpan parçacık ve ışın", ["koruyucu gözlük (yan korumalı)", "yüz siperi"]),
    "el": ("El yaralanmaları", ["işe uygun koruyucu eldiven (mekanik, termal ya da kimyasal)"]),
    "ayak": ("Ayak yaralanmaları", ["çelik burunlu, kaymaz tabanlı iş ayakkabısı"]),
    "trafik": ("İş sahası trafiği", ["reflektörlü uyarı yeleği", "baret", "gerekirse ayak koruyucu"]),
}
_ANAHTAR = {
    "gurultu": ["gurultu", "ses", "kulak"], "dusme": ["dusme", "yuksek", "iskele", "cati", "merdiven"], "kimyasal": ["kimyasal", "asit", "boya", "cozucu", "solvent"],
    "toz": ["toz", "duman", "tozlu", "silis", "partikul"], "elektrik": ["elektrik", "enerji", "akim", "gerilim", "pano"], "sicak_is": ["sicak is", "kaynak", "taslama", "kesim", "alev"],
    "kesici": ["kesici", "bicak", "testere", "delici", "kesme"], "ezilme": ["ezil", "sikis", "dusen cisim", "agir yuk", "forklift"], "goz": ["goz", "isin", "parcacik", "talas"],
    "el": ["el ", "eldiven", "yanik"], "ayak": ["ayak", "ayakkabi"], "trafik": ["trafik", "arac", "forklift trafigi", "saha"],
}

_IZIN = {
    "genel": ("Genel İş İzin Formu", ["İşin tanımı ve yeri", "Tehlikeler ve riskler belirlendi", "Gerekli önlemler alındı", "KKD hazır ve uygun", "Çalışanlar iş ve tehlikeler hakkında bilgilendirildi", "Acil durum çıkışı ve ilk yardım biliniyor"]),
    "sicak_is": ("Sıcak İş İzin Formu (kaynak, kesme, taşlama)", ["Çalışma alanındaki yanıcı malzeme uzaklaştırıldı ya da yangına dayanıklı örtüyle kapatıldı", "Yangın söndürücü hazır ve işin yanında", "Yangın gözcüsü atandı (iş bitiminden sonra da izleme süresi belirlendi)", "Yanıcı gaz ve buhar ölçümü yapıldı (gerekiyorsa)", "Kaynak ekipmanı ve kabloları kontrol edildi", "Havalandırma ve duman tahliyesi sağlandı", "Kaynak, taşlama KKD'si hazır (maske, eldiven, tulum)", "Alt katlara kıvılcım düşme riski önlendi"]),
    "yukseklik": ("Yüksekte Çalışma İzin Formu", ["Çalışma platformu, iskele ya da merdiven kontrol edildi ve sağlam", "Düşmeye karşı toplu koruma (korkuluk, ağ) kuruldu", "Gerekiyorsa emniyet kemeri ve bağlantı noktası kontrol edildi", "Aşağıdaki alan işaretlendi ve girişe kapatıldı", "Alet düşmesini önleyen tedbir alındı", "Hava durumu (rüzgar, yağmur, buzlanma) uygun", "Çalışanların yüksekte çalışma eğitimi ve sağlık uygunluğu var"]),
    "kapali_alan": ("Kapalı Alan İzin Formu", ["Alan izole edildi (enerji ve akışkan hatları kapatıldı, kilitlendi ve etiketlendi)", "Oksijen, yanıcı gaz ve zehirli gaz ölçümü yapıldı ve kaydedildi", "Havalandırma sağlandı", "Dışarıda sürekli gözcü bulunuyor", "Kurtarma planı ve ekipmanı hazır (tripod, halat, solunum cihazı)", "Giriş çıkış kişi kaydı tutuluyor", "Haberleşme yöntemi belirlendi", "KKD ve gerekirse solunum cihazı hazır"]),
    "elektrik": ("Elektrik İş İzin Formu", ["Enerji kesildi ve ayırıcı açık konuma alındı", "Kilitleme ve etiketleme uygulandı", "Gerilim yokluğu uygun cihazla ölçülerek doğrulandı", "Gerekiyorsa topraklama ve kısa devre bağlantısı yapıldı", "Yalıtkan KKD ve aletler hazır", "Yetkili ve eğitimli kişi görevlendirildi", "Çevre kişiler bilgilendirildi, alan işaretlendi", "İş bitince kilit ve etiketler yalnızca uygulayan kişi tarafından kaldırılır"]),
}


def _norm(s: str) -> str:
    return str(s).translate(_TR).lower().strip()


def _esikler(p: dict) -> tuple:
    e = p.get("esikler")
    if e in (None, "", []):
        return (4, 9, 16), False
    if isinstance(e, str):
        try:
            e = json.loads(e)
        except ValueError:
            raise ValueError("Eşikler geçerli bir liste olmalı; hesap yapılamadı.")
    try:
        a, b, c = (float(x) for x in e)
    except (TypeError, ValueError):
        raise ValueError("Eşikler üç sayıdan oluşmalı (örn. [4, 9, 16]); hesap yapılamadı.")
    if not (0 < a < b < c <= 25):
        raise ValueError("Eşikler artan olmalı ve 25'i aşmamalı (örn. [4, 9, 16]); hesap yapılamadı.")
    return (a, b, c), True


def _seviye(skor: float, esik: tuple) -> str:
    return "Düşük" if skor <= esik[0] else "Orta" if skor <= esik[1] else "Yüksek" if skor <= esik[2] else "Çok yüksek"


def _puan(v, ad: str) -> int:
    try:
        x = float(str(v).replace(",", ".")) if isinstance(v, str) else float(v)
    except (TypeError, ValueError):
        raise ValueError(f"{ad} 1 ile 5 arasında bir tam sayı olmalı; hesap yapılamadı.")
    if x != int(x) or not 1 <= x <= 5:
        raise ValueError(f"{ad} 1 ile 5 arasında bir tam sayı olmalı; hesap yapılamadı.")
    return int(x)


def _risk(p: dict) -> str:
    t = p.get("tehlikeler")
    if isinstance(t, str):
        try:
            t = json.loads(t)
        except ValueError:
            raise ValueError("Tehlikeler geçerli bir liste olmalı; hesap yapılamadı.")
    if not isinstance(t, list) or not t:
        raise ValueError("Tehlike listesi gerekli ([{ad, olasilik, siddet}]); hesap yapılamadı.")
    esik, ozel = _esikler(p)
    sat = []
    for i, h in enumerate(t, 1):
        if not isinstance(h, dict):
            raise ValueError(f"{i}. tehlike geçersiz; hesap yapılamadı.")
        ad = str(h.get("ad") or f"{i}. tehlike")
        o = _puan(h.get("olasilik"), f"{ad} olasılığı")
        s = _puan(h.get("siddet"), f"{ad} şiddeti")
        sk = o * s
        sonra = None
        if h.get("sonra_olasilik") not in (None, "") or h.get("sonra_siddet") not in (None, ""):
            so = _puan(h.get("sonra_olasilik", o), f"{ad} kontrol sonrası olasılığı")
            ss = _puan(h.get("sonra_siddet", s), f"{ad} kontrol sonrası şiddeti")
            sonra = (so, ss, so * ss)
        sat.append((sk, ad, o, s, sonra, str(h.get("kontrol") or "")))
    sat.sort(key=lambda x: -x[0])
    parca = []
    for sk, ad, o, s, sonra, kt in sat:
        lv = _seviye(sk, esik)
        x = f"{ad}: olasılık {o} x şiddet {s} = {sk}, {lv}"
        if sonra:
            so, ss, sks = sonra
            x += f"; kontrol sonrası {so} x {ss} = {sks}, {_seviye(sks, esik)}" + ("" if sks < sk else " (azalma yok, kontroller yetersiz)")
        if kt:
            x += f" (kontrol: {kt})"
        parca.append(x)
    en = sat[0]
    lv = _seviye(en[0], esik)
    eg = f"{'verilen eşikler' if ozel else 'varsayılan eşikler'} {int(esik[0]) if esik[0] == int(esik[0]) else esik[0]}, {int(esik[1]) if esik[1] == int(esik[1]) else esik[1]}, {int(esik[2]) if esik[2] == int(esik[2]) else esik[2]}"
    return (f"{len(sat)} tehlike, risk = olasılık x şiddet (5x5), {eg}. Büyük risk sırasıyla: " + "; ".join(parca)
            + f". En yüksek risk {en[1]} ({en[0]}, {lv}): {_AKSIYON[lv]}. Aksiyon süreleri genel öneridir, kurumun prosedürü geçerlidir. Puanları ve kontrol yeterliliğini yetkili uzman onaylamalıdır.")


def _kkd(p: dict) -> str:
    t = p.get("turler")
    if isinstance(t, str):
        try:
            t = json.loads(t)
        except ValueError:
            t = [x for x in t.replace(";", ",").split(",")]
    if not isinstance(t, list) or not t:
        raise ValueError("Tehlike türleri listesi gerekli (örn. gürültü, düşme, kimyasal); hesap yapılamadı.")
    sec, bilinmeyen = [], []
    for x in t:
        n = _norm(x) + " "
        bulunan = [k for k, an in _ANAHTAR.items() if any(a in n for a in an)] + [k for k in _KKD if k == _norm(x)]
        if not bulunan:
            bilinmeyen.append(str(x))
            continue
        for k in dict.fromkeys(bulunan):
            if k not in sec:
                sec.append(k)
    if not sec:
        return "Tehlike türleri tanınmadı. Tanımlı türler: " + ", ".join(v[0] for v in _KKD.values()) + "."
    parca = [f"{_KKD[k][0]}: " + ", ".join(_KKD[k][1]) for k in sec]
    s = "Önerilen KKD türleri. " + "; ".join(parca) + ". "
    toplam = list(dict.fromkeys(x for k in sec for x in _KKD[k][1]))
    s += f"Toplam {len(toplam)} farklı donanım türü. "
    if bilinmeyen:
        s += "Tanınmayan türler: " + ", ".join(bilinmeyen) + ". "
    return s + "KKD, riski kaynağında azaltmanın yetmediği durumda son önlemdir; ürünün CE işareti, standardı, beden ve sınıfı iş güvenliği uzmanıyla işe göre seçilmelidir."


def _izin(p: dict) -> str:
    t = _norm(p.get("tur") or "genel").replace(" ", "_")
    if t not in _IZIN:
        raise ValueError("İzin türü sicak_is, yukseklik, kapali_alan, elektrik ya da genel olmalı; hesap yapılamadı.")
    ad, maddeler = _IZIN[t]
    alanlar = ["İzin no", "Tarih ve saat (başlangıç ve bitiş)", "İş yeri ve bölüm", "İşin tanımı", "İşi yapacak kişi ve firma", "Belirlenen tehlikeler", "Alınan önlemler", "Gerekli KKD"]
    imza = ["İzni isteyen", "İzni veren (yetkili)", "İş güvenliği uzmanı (onay)", "İş bitişi ve alanın teslimi (imza, saat)"]
    return (f"{ad} şablonu. Form alanları: " + "; ".join(alanlar) + ". Kontrol maddeleri (her biri evet, hayır ya da uygulanamaz olarak işaretlenir): "
            + " ".join(f"{i}. {m}." for i, m in enumerate(maddeler, 1)) + " İmzalar: " + "; ".join(imza)
            + ". İzin yalnızca belirtilen süre ve iş için geçerlidir, koşullar değişirse iş durdurulur ve izin yenilenir. Şablon örnektir, kurumun prosedürü ve mevzuat gereklerine göre uyarlanıp yetkili uzmanca onaylanmalıdır.")


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = str(p.get("islem") or "").strip().lower()
        fn = {"risk_matrisi": _risk, "kkd_listesi": _kkd, "is_izni": _izin}.get(islem)
        if fn is None:
            return "Geçerli bir işlem belirlenemedi. İşlemler: risk_matrisi, kkd_listesi, is_izni."
        return fn(p)
    except ValueError as e:
        return str(e)
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
