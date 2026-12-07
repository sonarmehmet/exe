# .exe — JARVIS tabanlı masaüstü sesli asistanı

Gemini Live ile konuşan, karakter (JARVIS / FRIDAY / ULTRON) seçilebilen masaüstü asistanı.
Bu proje, **Alp Ünlü**'nün tasarlayıp geliştirdiği **JARVIS V4** çalışmasına dayanır; özgün yapımcıya teşekkürler.
Bu sürümü geliştiren: **Mehmet Sonar**. Krediler ve üçüncü taraf teşekkürleri: `jarvis/about.py`.

> JARVIS, FRIDAY ve ULTRON Marvel'ın karakterleridir. Proje resmî değildir, kâr amacı gütmeyen bir hayran yapımıdır.

## Hızlı başlangıç (Windows)

1. **Python 3.12** kurun (python.org; kurulumda "Add to PATH" kutusunu işaretleyin). Başka sürüm olmaz: `.pyc` modülleri 3.12 ister.
2. **`calistir.bat`** dosyasına çift tıklayın: ortamı kurar, paketleri yükler, JARVIS'i açar.
3. **`.exe` yapmak için `exe_yap.bat`** dosyasına çift tıklayın. Çıktı: `dist\JARVIS\JARVIS.exe`
   (tek dosya için komut satırından `exe_yap.bat --onefile`).

## Elle kurulum (Windows, Python 3.12)

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m jarvis
```

İlk açılışta Gemini API anahtarı istenir. Tek dosyalık `JARVIS.exe` üretmek için:
`pip install pyinstaller` ardından `python scripts/build_win.py` (çıktı: `dist/JARVIS/JARVIS.exe`).

Testler: `python -m unittest discover -s tests -v`

## 47 `.pyc` modülünü düzenlemek

Bu modülleri kaynağa çeviren güvenilir bir araç yok (Python 3.12 için pycdc 47 modülün hiçbirini çeviremedi).
`tools/pyc_araclari.py` bunun yerine şunları yapar:

- `python tools/pyc_araclari.py dis` : her modülün okunabilir bayt kodu dökümünü `referans/disassembly/` altına yazar
  (bir modülü yeniden yazarken şartname olarak kullanılır).
- `python tools/pyc_araclari.py bul METIN` : tüm `.pyc` içinde metin arar.
- `python tools/pyc_araclari.py yama --dry` ve `yama` : `tools/yamalar.json` içindeki "şunu şununla değiştir"
  kurallarını `.pyc` içindeki metinlere uygular (adres, mesaj, ad). Özgün dosyalar `referans/pyc_yedek/` altına
  yedeklenir; `geri-al` ile geri gelir.

Mantığı (kodu) değiştirmek için modülün `dis` dökümüne bakarak `.py` olarak yeniden yazmak gerekir; aynı yola
`.py` konunca Python onu `.pyc`'den önce yükler.

## Klasör yapısı

```
.
├── jarvis/               uygulama paketi
│   ├── __main__.py       `python -m jarvis` giriş noktası
│   ├── about.py          yapımcı, krediler, "seni kim yaptı?" içeriği
│   ├── app.pyc ...       asıl uygulama (derlenmiş; bkz. docs/MODULLER.md)
│   ├── actions/          araçlar: tarayıcı, medya, kabuk, hava, WhatsApp, sistem bilgisi...
│   ├── audio/            ses cihazları, yankı giderme, ses efekti
│   ├── brain/            Gemini Live bağlantısı, modeller, web araması
│   ├── tools/            modelin çağırabildiği araçların şemaları ve kaydı
│   ├── prompts/          karakter talimatları (base.md, ultron.md)
│   └── ui/               HUD (hud/), telefon arayüzü (phone/), pencere
├── calistir.bat          çift tıkla: kur ve çalıştır
├── exe_yap.bat           çift tıkla: JARVIS.exe üret
├── scripts/build_win.py  JARVIS.exe üretir (PyInstaller)
├── tools/                pyc_araclari.py (oku, ara, yamala), yamalar.json
├── tests/                düzeltilen yerlerin testleri
├── docs/MODULLER.md      hangi modül okunabilir kaynak, hangisi yalnız derlenmiş
├── referans/             geri derlemesi başarısız kaynak kalıntıları (yeniden yazarken bakmak için)
├── win_entry.py          PyInstaller giriş noktası
└── requirements.txt
```

## Bilinmesi gerekenler

- `jarvis/` içindeki **47 modül yalnızca derlenmiş `.pyc`** olarak duruyor (Python 3.12 ile çalışır, düzenlenemez).
  34 modül okunabilir kaynak. Ayrıntı: `docs/MODULLER.md`.
- Okunabilir kaynakların geri derlemeden gelen 12 hatası düzeltildi (ör. kendiliğinden konuşmayı kilitleyen
  bir kilit, yanlış çalışan koşullar, Türkçe ek hesabı). Testleri: `tests/`.
- Bazı modüller yalnızca macOS içindir (`actions/media.py`, `actions/open_app.py`, `ui/window.pyc`...);
  Windows karşılıkları `win_` önekiyle durur.
