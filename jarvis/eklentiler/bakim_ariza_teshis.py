"""Bakım ve arıza teşhis: ekipman ve belirtiye göre muhtemel nedenler ile kontrol sırası (S048)."""

from __future__ import annotations

import json

PLUGIN = {
    "name": "bakim_ariza_teshis",
    "description": (
        "Arıza belirtisine göre muhtemel nedenleri ve kontrol sırasını verir. "
        "islem=teshis: ekipman (elektrik_motoru, pompa, kompresor, hidrolik, rulman, kayis_kasnak, reduktor) ve serbest metin belirtiden (örn. 'motor aşırı ısınıyor', 'pompa su basmıyor', 'kompresör basınç çıkarmıyor') nedenler ve her biri için kontrol adımı. "
        "islem=belirtiler: bir ekipman için tanımlı belirtileri listeler. islem=ekipmanlar: tanımlı ekipmanları listeler. "
        "Nedenler genel mühendislik bilgisine dayanır, yaygın sırayla verilir; ekipmanın katalog ve bakım kılavuzunun tablosu önceliklidir. "
        "Sonuç yönlendirmedir: ölçüm yapmadan neden kesinleşmez. Her kontrolden önce enerjiyi kes, kilitle ve etiketle; basınçlı ve dönen parçalar için ayrıca güvenlik prosedürünü uygula. "
        "Yetkisiz kişilerin elektrik panosuna ve basınçlı sisteme müdahalesi tehlikelidir."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["teshis", "belirtiler", "ekipmanlar"], "description": "Yapılacak iş."},
            "ekipman": {"type": "string", "description": "Ekipman: elektrik_motoru, pompa, kompresor, hidrolik, rulman, kayis_kasnak, reduktor."},
            "belirti": {"type": "string", "description": "Arızanın serbest metin tarifi."},
        },
        "required": ["islem"],
    },
}

# her belirti: (ad, anahtar kelimeler, [(neden, kontrol), ...])
_DB = {
    "elektrik_motoru": ("Elektrik motoru", [
        ("Motor kalkmıyor ya da hiç dönmüyor", ["kalkm", "calismiyor", "donmuyor", "calismaz", "hic ses", "ugult"], [
            ("Besleme yok ya da sigorta atmış", "Motor klemenslerinde üç faz arası gerilimi ölç; sigorta ve şalteri kontrol et"),
            ("Termik röle açmış", "Röleyi resetle, akım ayarını motor etiketiyle karşılaştır, neden atmış bul"),
            ("Kontaktör ya da kumanda devresi arızalı", "Kontaktör bobin gerilimini, yardımcı kontakları, durdur ve başlat butonlarını kontrol et"),
            ("Tek faza kalma (bir faz eksik)", "Üç faz gerilimini ayrı ayrı ölç; uğultu yapıp kalkmayan motor tek faz belirtisidir"),
            ("Mil sıkışmış (rulman ya da yük)", "Enerjisizken mili elle çevir; yükü ve redüktörü ayır, tekrar dene"),
        ]),
        ("Motor aşırı ısınıyor", ["isin", "sicak", "yaniyor", "kizdi", "koku"], [
            ("Aşırı yük", "Çekilen akımı ölç ve etiket akımıyla karşılaştır; yükü ve mekanik sürtünmeyi kontrol et"),
            ("Soğutma yetersiz", "Fan kapağı, soğutma kanatları ve havalandırma yollarının kir ve tozla tıkalı olup olmadığına bak"),
            ("Besleme gerilimi düşük, yüksek ya da dengesiz", "Üç faz gerilimini ve akım dengesini ölç"),
            ("Rulman sürtünmesi ya da yağlama sorunu", "Rulman bölgesi sıcaklığına, sesine ve yağlama durumuna bak"),
            ("Sık kalkma durma", "Çalışma düzenini ve kalkış sayısını motorun izin verdiği görev tipiyle karşılaştır"),
            ("Sargı arızası", "Enerjisizken sargı dirençlerini ve yalıtım direncini ölç"),
        ]),
        ("Motor titreşim ve gürültü yapıyor", ["titre", "gurultu", "ses yap", "vibrasyon", "tiril"], [
            ("Rulman aşınması", "Rulmanı dinle, titreşim ölç; boşluk ve sesli dönüşe bak"),
            ("Dengesizlik ya da hizalama bozukluğu", "Kaplin hizasını, mil ve kaplin dengesini kontrol et"),
            ("Gevşek ayak ya da temel bağlantısı", "Montaj cıvatalarını ve zemin ayak oturmasını kontrol et"),
            ("Tek faz ya da faz dengesizliği", "Akımları ölç; dengesizlik uğultu ve titreşim yapar"),
        ]),
        ("Termik röle sürekli atıyor", ["termik", "atiyor", "role at", "trip"], [
            ("Aşırı yük", "Çalışma akımını ölç, yük ve mekanik sürtünmeyi kontrol et"),
            ("Termik ayarı düşük", "Ayarı motor etiket akımıyla karşılaştır (yük ve bağlantıya göre doğru değeri kullan)"),
            ("Faz dengesizliği ya da düşük gerilim", "Gerilim ve akımları faz faz ölç"),
            ("Sargı ya da yalıtım arızası", "Yalıtım direncini ölç, sargı dirençlerini karşılaştır"),
            ("Sık yol verme", "Kalkış akımı ve kalkış sayısını gözden geçir, yol verme yöntemini değerlendir"),
        ]),
    ]),
    "pompa": ("Pompa", [
        ("Pompa su basmıyor ya da debisi düşük", ["su basm", "debi", "basinc dus", "basmiyor", "verim"], [
            ("Hava çekiyor ya da pompa susuz (ilk doldurma eksik)", "Pompa gövdesini ve emiş hattını doldur; emiş bağlantılarında hava kaçağı ara"),
            ("Dönüş yönü ters (üç fazlı motor)", "Ok yönüyle dönüş yönünü karşılaştır; gerekirse iki fazı değiştir"),
            ("Emiş filtresi ya da hattı tıkalı", "Filtreyi ve emiş vanasını kontrol et, ayrıca emiş hattında daralma ara"),
            ("Çark aşınmış ya da tıkanmış", "Pompayı açıp çarkı incele, boşlukları ölç"),
            ("Vana kapalı ya da kısılmış", "Emiş ve basma vanalarının açıklığını kontrol et"),
            ("Emiş yüksekliği fazla (NPSH yetersiz)", "Emiş basıncını ve akışkan sıcaklığını katalogdaki gerekli NPSH ile karşılaştır"),
        ]),
        ("Pompada kavitasyon gürültüsü (çakıl sesi)", ["kavit", "cakil", "gurultu", "ses"], [
            ("Emiş şartları yetersiz (NPSH düşük)", "Emiş seviyesini, boru çapını ve sıcaklığı gözden geçir"),
            ("Emiş hattı ya da filtre tıkalı", "Filtreyi temizle, emiş vanasını tam aç"),
            ("Debi çalışma noktasından fazla", "Basma vanasıyla debiyi katalog eğrisi içinde tut"),
            ("Akışkan çok sıcak", "Sıcaklığı ve buhar basıncını kontrol et"),
        ]),
        ("Pompa sızdırıyor", ["sizdir", "sizinti", "damla", "salmastra", "kacak"], [
            ("Salmastra ya da mekanik salmastra aşınmış", "Salmastra ve yüzeyleri incele, aşınmışsa değiştir"),
            ("Mil ya da mil manşonu aşınmış", "Mil yüzeyini ve mil salgısını kontrol et"),
            ("Contalar ya da bağlantılar gevşek", "Gövde cıvatalarını ve conta durumunu kontrol et"),
        ]),
        ("Pompa titreşim yapıyor", ["titre", "vibrasyon", "sallan"], [
            ("Kaplin hizalaması bozuk", "Pompa ve motor hizasını ölç ve düzelt"),
            ("Rulman aşınması", "Rulman sesini ve boşluğunu kontrol et"),
            ("Çark dengesiz ya da tıkanmış", "Çarkı temizle ve dengesini kontrol et"),
            ("Boru gerilmesi ya da gevşek ayak", "Boru bağlantıları pompaya yük bindirmemeli, ayak cıvatalarını kontrol et"),
            ("Kavitasyon", "Emiş şartlarını kontrol et"),
        ]),
    ]),
    "kompresor": ("Hava kompresörü", [
        ("Basınç yükselmiyor ya da geç doluyor", ["basinc", "dolmuyor", "yukselm", "gec dol", "cikarm"], [
            ("Hava kaçağı", "Bağlantıları ve hortumları köpükle ya da dinleyerek tara; tankı kapatıp basınç düşüşünü izle"),
            ("Emme filtresi tıkalı", "Filtreyi çıkar, temizle ya da değiştir"),
            ("Kayış gevşek ya da kayıyor", "Kayış gerginliğini kontrol et"),
            ("Valf ya da segman aşınmış", "Kompresör bloğunu, valf plakasını ve segmanları incele"),
            ("Çek valf ya da boşaltma valfi kaçırıyor", "Kapalı sistemde basınç düşüşünü ve valf sesini kontrol et"),
        ]),
        ("Kompresör aşırı ısınıyor", ["isin", "sicak", "kizdi", "termik"], [
            ("Yağ seviyesi düşük ya da yağ bozulmuş (yağlı tip)", "Yağ seviyesini ve rengini kontrol et"),
            ("Soğutma kanatları ve radyatör kirli", "Kanatları temizle, hava akışını kontrol et"),
            ("Ortam sıcaklığı ya da havalandırma yetersiz", "Kompresör odasının havalandırmasını kontrol et"),
            ("Sürekli yüklü çalışıyor (kapasite yetersiz ya da kaçak fazla)", "Çalışma oranını ve kaçakları değerlendir"),
        ]),
        ("Kompresör çok sık çalışıp duruyor", ["sik", "start", "stop", "surekli", "dur kalk"], [
            ("Hava kaçağı", "Kaçak testi yap, bağlantıları kontrol et"),
            ("Presostat farkı çok dar ya da tank küçük", "Aç-kapa basınçlarını ve diferansiyel ayarını kontrol et"),
            ("Çek valf kaçırıyor", "Tank basıncı düşerken çek valf hattını dinle"),
            ("Tüketim kapasiteden fazla", "Hava tüketimini kompresör kapasitesiyle karşılaştır"),
        ]),
    ]),
    "hidrolik": ("Hidrolik sistem", [
        ("Sistem basıncı yok ya da düşük", ["basinc yok", "basinc dus", "basinc", "kuvvet", "guc"], [
            ("Emniyet valfi düşük ayarlı ya da açık takılmış", "Valf ayarını ve ayar yayını kontrol et, yerine oturduğunu doğrula"),
            ("Pompa aşınmış ya da kavitasyon yapıyor", "Pompa debisini ölç, emiş hattını ve filtreyi kontrol et"),
            ("İç kaçak (silindir contası, valf)", "Silindirde ve valflerde iç kaçağı bölüm bölüm izole ederek ara"),
            ("Yağ seviyesi düşük ya da viskozite uygunsuz", "Tank seviyesini ve yağ sıcaklığıyla viskoziteyi kontrol et"),
        ]),
        ("Yağ aşırı ısınıyor", ["isin", "sicak", "yag isinm", "kizdi"], [
            ("Emniyet valfinden sürekli geçiş", "Pompa yük altında emniyet valfinden mi çalışıyor kontrol et; çalışma basıncını ayarla"),
            ("Yağ seviyesi düşük ya da soğutucu yetersiz", "Seviyeyi ve soğutucunun temizliğini kontrol et"),
            ("Yanlış viskozite ya da kirli yağ", "Yağ tipini ve durumunu kontrol et"),
            ("İç kaçaklar", "Kaçak yapan eleman ısınır; yüzey sıcaklıklarına bak"),
        ]),
        ("Silindir yavaş ya da hiç hareket etmiyor", ["yavas", "hareket", "silindir", "kalkmiyor", "sikis"], [
            ("Pompa debisi düşük", "Debiyi ölç, aşınma ve emiş sorunlarına bak"),
            ("Yön kontrol valfi sıkışmış ya da bobini arızalı", "Bobin gerilimini ve valf manuel kumandasını kontrol et"),
            ("Sistemde hava var", "Hatları ve silindiri havalandır, emiş hattında hava çekmesini ara"),
            ("Silindir iç kaçağı ya da mekanik sıkışma", "Silindiri yüksüz ve bağlantısız dene, mekanik bağlantıyı kontrol et"),
        ]),
        ("Pompada ya da sistemde gürültü", ["gurultu", "ses", "uultu", "ugultu"], [
            ("Emiş filtresi tıkalı ya da hava çekiyor (kavitasyon)", "Emiş filtresini ve emiş hattı bağlantılarını kontrol et"),
            ("Yağ içinde hava (köpük)", "Tank seviyesi, dönüş hattı ve yağ durumunu kontrol et"),
            ("Pompa aşınmış", "Pompa debisini ve sesini değerlendir"),
        ]),
    ]),
    "rulman": ("Rulman ve yatak", [
        ("Rulman gürültülü ya da titreşimli", ["gurultu", "ses", "titre", "vibrasyon", "tiril"], [
            ("Yağlama yetersiz ya da uygun değil", "Gres tipini, miktarını ve yağlama aralığını kontrol et"),
            ("Kirlenme (toz, su, parçacık)", "Rulman sızdırmazlığını ve ortam kirliliğini kontrol et"),
            ("Hizalama bozukluğu ya da yanlış ön yük", "Mil hizası ve montaj geçmelerini kontrol et"),
            ("Aşınma, yüzey yorulması ya da hasar", "Rulmanı sök, yuvarlanma yüzeylerini incele"),
            ("Aşırı yük", "Gerçek yükü tasarım yüküyle karşılaştır"),
        ]),
        ("Rulman aşırı ısınıyor", ["isin", "sicak", "kizdi", "yanik"], [
            ("Aşırı ya da yetersiz gres", "Gres miktarını katalog önerisine göre ayarla"),
            ("Çok sıkı geçme ya da yanlış ön yük", "Mil ve yuva toleranslarını ve ön yükü kontrol et"),
            ("Kirlenme ya da sızdırmazlık sürtünmesi", "Keçe ve ortam kirliliğini kontrol et"),
            ("Aşırı yük ya da hizasızlık", "Yükü ve hizayı kontrol et"),
        ]),
    ]),
    "kayis_kasnak": ("Kayış ve kasnak", [
        ("Kayış kayıyor ya da ıslık sesi çıkarıyor", ["kayiy", "kayma", "islik", "ses", "gicir"], [
            ("Gerginlik düşük", "Kayış gerginliğini üretici değerine göre ayarla"),
            ("Kayış ya da kasnak aşınmış", "Kasnak oluklarını ve kayış yan yüzeylerini incele"),
            ("Kayış yağlı ya da kirli", "Yağ kaçağını gider, kayışı değiştir"),
            ("Kayış tipi ya da kasnak uyumsuz", "Kayış ve kasnak profilini ve sayısını doğrula"),
        ]),
        ("Kayış çabuk kopuyor ya da aşınıyor", ["kopuyor", "kopt", "asin", "catl", "yirt"], [
            ("Kasnaklar hizalı değil", "Kasnak hizasını mastar ya da lazerle kontrol et"),
            ("Aşırı gerginlik ya da aşırı yük", "Gerginliği ve çekilen gücü kontrol et"),
            ("Kasnak çapı küçük ya da kayış eski", "Minimum kasnak çapını ve kayış ömrünü kontrol et"),
            ("Yabancı madde ya da sıcaklık", "Kasnak çevresini ve ortam sıcaklığını kontrol et"),
        ]),
        ("Kayış titreşim yapıyor", ["titre", "dalgalan", "sallan", "vibrasyon"], [
            ("Kasnak dengesiz ya da eğik", "Kasnak salgısını ve dengesini kontrol et"),
            ("Gerginlik uygunsuz ya da kayış hasarlı", "Gerginliği ayarla, kayışı incele"),
            ("Gevşek bağlantı", "Kasnak ve montaj bağlantılarını kontrol et"),
        ]),
    ]),
    "reduktor": ("Redüktör", [
        ("Redüktör aşırı ısınıyor", ["isin", "sicak", "kizdi"], [
            ("Yağ seviyesi fazla ya da düşük, yağ uygunsuz", "Seviyeyi ve yağ tipini üretici değerine göre kontrol et"),
            ("Aşırı yük", "Çekilen gücü ve yükü kontrol et"),
            ("Soğutma ya da havalandırma yetersiz", "Gövde yüzeyi ve ortam sıcaklığını kontrol et"),
            ("Rulman ya da dişli hasarı", "Gürültü ve titreşimi kontrol et, yağda metal parçacık ara"),
        ]),
        ("Redüktör yağ sızdırıyor", ["sizdir", "sizinti", "yag", "damla", "kacak"], [
            ("Keçe aşınmış", "Mil keçelerini ve mil yüzeyini incele"),
            ("Havalandırma tapası tıkalı (iç basınç artıyor)", "Nefeslik tapasını kontrol et"),
            ("Yağ seviyesi fazla", "Seviyeyi doğru değere getir"),
            ("Conta ya da gövde bağlantısı gevşek", "Cıvata ve contaları kontrol et"),
        ]),
        ("Redüktör gürültülü", ["gurultu", "ses", "titre", "vurma", "tiril"], [
            ("Dişli aşınması ya da hasarı", "Yağda metal parçacık ve dişli yüzeylerini incele"),
            ("Rulman aşınması", "Rulmanı dinle, boşluğu ölç"),
            ("Yağ yetersiz ya da uygunsuz", "Yağ seviyesini ve tipini kontrol et"),
            ("Montaj hizalaması bozuk", "Motor ve çıkış hizasını kontrol et"),
        ]),
    ]),
}

_TR = str.maketrans({"ç": "c", "ğ": "g", "ı": "i", "İ": "i", "ö": "o", "ş": "s", "ü": "u", "Ç": "c", "Ğ": "g", "Ö": "o", "Ş": "s", "Ü": "u", "I": "i"})
_GUVENLIK = "Her kontrolden önce enerjiyi kes, kilitle ve etiketle; basınçlı ve dönen parçalara güvenlik prosedürü olmadan müdahale etme."


def _norm(s: str) -> str:
    return str(s).translate(_TR).lower().strip()


def _ekipman(p: dict):
    e = _norm(p.get("ekipman") or "").replace(" ", "_").replace("-", "_")
    alias = {"motor": "elektrik_motoru", "elektrik": "elektrik_motoru", "kompresör": "kompresor", "kayis": "kayis_kasnak", "kasnak": "kayis_kasnak",
             "yatak": "rulman", "dişli": "reduktor", "dişli_kutusu": "reduktor", "hidrolik_sistem": "hidrolik", "hava_kompresoru": "kompresor"}
    e = alias.get(e, e)
    return e if e in _DB else None


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        p = parameters if isinstance(parameters, dict) else json.loads(str(parameters))
        if not isinstance(p, dict):
            return "Parametreler anlaşılamadı."
        islem = _norm(p.get("islem") or "")
        if islem == "ekipmanlar":
            return "Tanımlı ekipmanlar: " + ", ".join(f"{k} ({v[0]})" for k, v in _DB.items()) + ". " + _GUVENLIK
        e = _ekipman(p)
        if islem in ("belirtiler", "teshis") and e is None:
            return "Ekipman gerekli ve şunlardan biri olmalı: " + ", ".join(_DB) + "."
        if islem == "belirtiler":
            ad, bel = _DB[e]
            return f"{ad} için tanımlı belirtiler: " + "; ".join(b[0] for b in bel) + ". " + _GUVENLIK
        if islem != "teshis":
            return "Geçerli bir işlem belirlenemedi. İşlemler: teshis, belirtiler, ekipmanlar."
        metin = _norm(p.get("belirti") or "")
        if not metin:
            return "Belirti gerekli (örn. 'aşırı ısınıyor', 'titreşim yapıyor'); teşhis yapılamadı."
        ad, bel = _DB[e]
        puan = []
        for b in bel:
            sk = sum(1 for k in b[1] if k in metin)
            puan.append((sk, b))
        puan.sort(key=lambda x: -x[0])
        if puan[0][0] == 0:
            return (f"'{p.get('belirti')}' belirtisi {ad} için tanımlı belirtilerle eşleşmedi. Tanımlı belirtiler: " + "; ".join(b[0] for b in bel)
                    + ". Belirtiyi bunlardan birine yakın biçimde tarif et. " + _GUVENLIK)
        en = puan[0][0]
        secilen = [b for s, b in puan if s == en]
        s = f"{ad}, belirti: {secilen[0][0]}. Muhtemel nedenler ve kontrol sırası (yaygın sırayla, sahadaki duruma göre değişir): "
        s += " ".join(f"{i}. {n}: {k}." for i, (n, k) in enumerate(secilen[0][2], 1))
        if len(secilen) > 1:
            s += " Belirti birden fazla tanımla eşleşti, diğeri: " + "; ".join(b[0] for b in secilen[1:]) + "."
        return s + " " + _GUVENLIK + " Bu yönlendirmedir; ölçüm ve ekipman kılavuzuyla doğrula."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
