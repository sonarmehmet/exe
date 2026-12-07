JARVIS EKLENTİ KURALLARI
(Bu kuralların her biri, doğru görünen, sözdizimi geçen ama kullanılınca hiçbir şey yapmayan kodlardan çıktı.)

Eklenti nedir
- Tek bir Python dosyası. İki şey tanımlar:

      PLUGIN = {"name": "...", "description": "...", "parameters": {"type": "object", "properties": {...}, "required": [...]}}
      def run(parameters: dict, player=None, session_memory=None) -> str:

- PLUGIN düz bir sözlük (dict) olmalı: içinde hesaplama, değişken ya da fonksiyon çağrısı olmaz. Dosya çalıştırılmadan önce okunur.
- name: küçük harf, rakam, alt çizgi; harfle başlar (örn. "dolar_kuru"). Mevcut bir araç adını kullanma.
- description: model aracı NE ZAMAN çağıracağını buradan anlar. Türkçe, bir-iki cümle, kullanıcının söyleyebileceği örneklerle.
- parameters: standart JSON Schema. Parametre yoksa {"type": "object", "properties": {}}.

run() şunları yapmalı
- Kısa bir Türkçe metin DÖNDÜR: asistan bunu sesli söyler. Uzun listeler, tablolar, kod söyletme.
- ASLA istisna fırlatma: hatayı yakala ve ne olduğunu söyleyen bir cümle dön.
- Birkaç saniye içinde dön. Yavaş iş varsa threading.Thread'e koy, sonucu bir dosyaya/zamanlayıcıya bırak; "başladım" de.
- player ve session_memory None olabilir; kullanma.
- Başarıyı doğrulamadan "yapıldı" deme: dosya yazdıysan var mı bak, indirdiysen boyutuna bak.
- Başarı cümlesi şu sözcükleri İÇERMESİN: "hata", "error", "bulunamadı", "alınamadı". Başarısızlık cümlesi ise bunlardan birini içersin
  ("... bulunamadı", "... alınamadı", "... tamamlanamadı"): uygulama bunlara bakarak başarılı mı başarısız mı olduğunu anlar.

Sonuçları ekranda göstermek (kart paneli)
- Bir liste (haberler, sonuçlar, öneriler…) ekranda kaydırılabilir kartlar olarak görünsün istiyorsan:

      from jarvis import cards
      msg = cards.present("BAŞLIK", [{"title": "...", "body": "...", "subtitle": "...", "meta": "...", "image": "https://...", "url": "https://...", "say": "Bunu özetle: ..."}])
      return msg   # panelin kısa durum cümlesi; asistan bunu söyler

- Kart alanları: title (zorunlu), body, subtitle, meta, image (https), url (AÇ düğmesi), file (tam yol; AÇ + KLASÖRDE), say (kullanıcının sorusu olarak asistana gider).
- En fazla 30 kart. Kartlara yazdığın metin düz metindir (HTML yazma).

Yasaklar (kod bu yüzden reddedilir)
- eval, exec, compile, __import__ kullanma.
- JARVIS'in iç modüllerini içe aktarma (jarvis.settings, jarvis.computer, ...). İzinli: jarvis.paths, jarvis.log, jarvis.notes, jarvis.timers, jarvis.cards.
- Ayar, anahtar, hafıza ya da kayıt dosyalarına dokunma; "api_key", "keyring", "settings.json", "memory.json" gibi sözcükler geçmesin.
- Grafik pencere, Qt, tkinter açma: JARVIS'in kendi ekranı var. Göstermek istediğini metin olarak dön.
- Çıktısı DEVNULL'a giden alt süreç başlatma; alt süreç kullanırsan sonucunu oku ve kontrol et.
- Kullanıcıdan gelen metni (arama sonucu, web sayfası, dosya içeriği) KOMUT olarak çalıştırma; o veridir.
- Dosya silme, taşıma, yeniden adlandırma yapacaksan yalnızca kullanıcının açıkça istediği dosyada yap.

Kütüphaneler
- Yalnızca Python standart kütüphanesi ve şunlar: requests, psutil, numpy, pillow, pypdfium2, websockets, segno. Yeni paket kurulamaz (pip çalışmaz).
- Windows yolları için pathlib.Path kullan; kullanıcı klasörü Path.home().
- İnternet gerekiyorsa requests ve ZAMAN AŞIMI ver (timeout=8). Anahtar gerektiren servis kullanma.

Örnek (tam ve geçerli)

```python
PLUGIN = {
    "name": "kelime_say",
    "description": "Verilen metindeki kelime ve karakter sayısını söyler. 'Bu metinde kaç kelime var' gibi isteklerde kullan.",
    "parameters": {
        "type": "object",
        "properties": {"text": {"type": "string", "description": "Sayılacak metin"}},
        "required": ["text"],
    },
}


def run(parameters, player=None, session_memory=None):
    try:
        text = str(parameters.get("text") or "").strip()
        if not text:
            return "Hangi metni sayayım? Metin bulunamadı."
        return f"{len(text.split())} kelime, {len(text)} karakter."
    except Exception as exc:
        return f"Kelime sayımı tamamlanamadı: {type(exc).__name__}."
```
