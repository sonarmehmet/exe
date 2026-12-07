# Modül durumu

`jarvis/` altında 81 modül var: **34** tanesi okunabilir kaynak (`.py`), **47** tanesi yalnızca derlenmiş (`.pyc`).

`.pyc` modüller Python 3.12 ile doğrudan çalışır ve uygulamanın asıl çalışan kodudur; ama düzenlenemez. Bunları değiştirmek için modülü yeniden yazmak gerekir. Geri derlemesi başarısız olan kaynak kalıntıları `referans/decompile_basarisiz/` altında, yeniden yazarken bakmak için durur.

| Modül | Durum | Platform | Ne yapar |
|---|---|---|---|
| `(paket)` | kaynak | ortak | JARVIS V4 — Gemini Live ile konuşan, kişilik seçilebilen masaüstü asistanı. |
| `__main__` | kaynak | ortak | `python -m jarvis` ile başlatır. |
| `about` | kaynak | ortak | Ayarlar › Hakkında sekmesinin ve TAKİP ET penceresinin içeriği: yapan, profiller, teşekkürler. |
| `actions` | kaynak | ortak |  |
| `actions.browser` | kaynak | ortak | Tarayıcı kontrolü — macOS 'open' komutu ile çalışır. |
| `actions.calendar` | yalnız .pyc | ortak | Apple Calendar okuma araci. |
| `actions.media` | kaynak | ortak | Medya oynatma — YouTube, Spotify Desktop ve Apple Music/Music uygulaması. |
| `actions.open_app` | kaynak | ortak | Uygulama açma — macOS 'open' komutu ile çalışır. |
| `actions.reminders` | yalnız .pyc | ortak | Apple Reminders tools for JARVIS. |
| `actions.screen_vision` | yalnız .pyc | ortak |  |
| `actions.shell` | yalnız .pyc | ortak | Terminal komutu çalıştırma — macOS bash |
| `actions.sys_info` | yalnız .pyc | ortak | Sistem bilgisi — macOS'a özel psutil + subprocess |
| `actions.weather` | kaynak | ortak | Hava durumu özeti (wttr.in): şimdi, bugünün kalanı ve önümüzdeki iki gün. |
| `actions.whatsapp` | yalnız .pyc | ortak | WhatsApp mesaj gönderme — macOS'ta WhatsApp Desktop (yoksa Web) üzerinden. |
| `actions.win_apps` | yalnız .pyc | Windows | Uygulama açma ve kapatma (Windows): open_app ve close_app araçları. |
| `actions.win_browser` | yalnız .pyc | Windows | Tarayıcı kontrolü (Windows): Mac'teki browser.py ile aynı eylemler ve cevaplar; `open` yerine varsayılan |
| `actions.win_media` | yalnız .pyc | Windows | Medya (Windows): play_media (Spotify, YouTube) ve media_control (duraklat/sonraki/ne çalıyor, ses düzeyi). |
| `actions.win_screen` | yalnız .pyc | Windows | Ekranı görme (Windows): analyze_screen için etkin pencerenin görüntüsü. |
| `actions.win_shell` | kaynak | Windows | PowerShell (Windows): shell_run aracı ve araçların ortak çalıştırıcısı. |
| `actions.win_sys_info` | yalnız .pyc | Windows | Sistem bilgisi (Windows): sys_info aracı ve Sistem ayrıntısındaki bilgisayar bilgileri. |
| `actions.win_whatsapp` | yalnız .pyc | Windows | WhatsApp (Windows): Mağaza'daki WhatsApp masaüstü uygulaması (WinUI kabuğunda WebView2 ile WhatsApp Web). |
| `computer` | kaynak | Windows | Bilgisayara müdahale araçları: dosyada/ekranda yazı değiştirme (yedekli, geri alınabilir), yazma, kısayol, kaydırma. |
| `win_input` | kaynak | Windows | Düşük seviye giriş: SendInput, pano, pencere odağı, onay penceresi, acil durdurma (Ctrl+Alt+End). |
| `selfdev` | kaynak | ortak | Kendi kendini geliştirme: yetenek ekleme (eklenti), kaynak düzenleme, değişiklik kaydı, açılışta otomatik geri alma. |
| `cards` | kaynak | ortak | Ekran kart paneli: haber (RSS), son dosyalar, genel kartlar; elle/tuşla/sesle gezinme, güvenli eylemler. Arayüzü `ui/hud/cards.js` + `cards.css`. |
| `office` | kaynak | ortak | Word/Excel/PowerPoint oluşturma, okuma, düzenleme (create_word, create_excel, create_powerpoint, read_office, excel_edit, office_replace). Ek paket yok: OOXML'i zipfile+XML ile yazar; düzenlemeler yedekli. |
| `dxf` | kaynak | ortak | Kütüphanesiz ASCII DXF okuyucu: katman uzunlukları (yay/bulge dahil), blok adetleri, yazılar, birim ölçeği, kolon şeması sıkışık küme sezgisi. |
| `takeoff` | kaynak | ortak | Metraj/teklif araçları: dxf_summary, dxf_texts, dxf_takeoff, create_quote, price_list_update. Fiyat uydurmaz; uyarıları bildirir. |
| `mep` | kaynak | ortak | Mekanik tesisat ön hesapları: pipe_size, pressure_drop, pump_calc, expansion_tank, sprinkler_calc, duct_size (Darcy-Weisbach, Hazen-Williams). Varsayımlar cevapta söylenir. |
| `forms` | kaynak | ortak | Ekran form paneli (open_form): hesap kartında seçim düğmeleri ve sayı kutuları, sonuç aynı kartta; 15 hazır hesap (ısı pompası, kombi, boru, pompa…), sesle doldurma (cards_control fill/calculate). Doğrulama ve araç seçimi Python'da. |
| `agenda` | kaynak | ortak | Kişisel gündem: bugünün ve bu haftanın takvimi, anımsatıcılar, notlar. |
| `akis` | yalnız .pyc | ortak | MESAJ kutusu: unlualp.com/akis/'deki imzalı mesaj listesi (Yayın/araclar/AKIS-SEMA.md §8–§11). |
| `akis_cekirdek` | yalnız .pyc | ortak | akış v1 çekirdeği (MESAJ kutusu) — Yayın/araclar/akis_cekirdek.py'nin masaüstü kopyası. |
| `akis_keys` | kaynak | ortak |  |
| `akis_rules` | kaynak | ortak |  |
| `app` | yalnız .pyc | ortak | JARVIS V4 — uygulamanın kendisi. |
| `attachments` | yalnız .pyc | ortak | Dosya ve fotoğraf gönderme: yazma satırındaki ataç, sürükle-bırak ya da ⌘V. |
| `audio` | kaynak | ortak | Ses giriş/çıkışı ve kişilik efektleri. |
| `audio.barge` | kaynak | ortak | Asistan konuşurken sözünü kesme (yalnızca yankı engelleme açıkken, bkz. devices). |
| `audio.devices` | yalnız .pyc | ortak | Mikrofon ve hoparlör. |
| `audio.fx` | kaynak | ortak | Kişiliğe özel ses efektleri. |
| `audio.win_aec` | yalnız .pyc | Windows | Windows'ta yankı engellemeli mikrofon: Windows'un yerleşik Voice Capture DSP'si (W3, WINDOWS.md). |
| `awakening` | yalnız .pyc | ortak | ULTRON'un ilk uyanışı: Alp'in sahnesi (sade hâli; iPhone'daki Brain/Awakening.swift ile aynı akış). |
| `brain` | kaynak | ortak | Beyin sağlayıcıları. Bugün: Gemini Live. İleride: Claude. |
| `brain.base` | kaynak | ortak | Beyin arayüzü. |
| `brain.gemini_live` | yalnız .pyc | ortak | Gemini Live beyni: gerçek zamanlı ses ↔ ses. |
| `brain.models` | kaynak | ortak | Canlı modeller ve Gemini anahtarının hesap hataları (beyin, internet araması ve anahtar doğrulaması birlikte |
| `brain.web_search` | yalnız .pyc | ortak | İnternet araması (web_search aracı): ana Gemini Live oturumunun yanında, arkada. |
| `brand` | kaynak | ortak | Çip adları: kullanıcı JARVIS ile FRIDAY'e kendi adını verebilir (Ayarlar › Genel › ÇİP ADLARI). |
| `camera` | yalnız .pyc | ortak | Kamera: bir kez yakala, iki farklı hızda kullan. |
| `camstream` | yalnız .pyc | ortak | Kamera önizlemesi için yerel MJPEG akışı. |
| `chains` | yalnız .pyc | ortak | Devre Dışı Bırak: ULTRON'un JARVIS ve FRIDAY'i öldürdüğü sahne. |
| `details` | yalnız .pyc | ortak | Panellerin büyük görünümleri için ayrıntılı veri (panele dokununca açılan pencere). |
| `diagnostics` | kaynak | ortak | TEŞHİSİ KOPYALA (Ayarlar › HAKKINDA): test eden kişi sorunu tek mesajla anlatsın (9 Ekim 2026, 20 kişilik dene |
| `files` | yalnız .pyc | ortak | Asistanın kullanıcıya dosya göndermesi: Mac'te dosya bulmak, okumak, hazırlamak. |
| `geo` | yalnız .pyc | ortak | Konum, adres arama ve yol tarifi. |
| `language` | kaynak | ortak | Konuşma dili: Ayarlar › Genel › Dil. |
| `log` | kaynak | ortak | Basit günlük: DATA_DIR/jarvis.log + konsol. |
| `memory` | yalnız .pyc | ortak | Kalıcı bellek — JSON dosyasına kaydedilir. |
| `notes` | kaynak | ortak | Hızlı notlar — sesle ("not al: yarın süt al") ya da Notlar panelinden. |
| `panels` | yalnız .pyc | ortak | Ana ekrandaki panellerin verisi. |
| `paths` | kaynak | ortak | Nerede ne durur. |
| `permissions` | yalnız .pyc | ortak | macOS izinleri: bir özellik izne takılınca doğru Sistem Ayarları sayfasını açar. |
| `personas` | yalnız .pyc | ortak | JARVIS, FRIDAY, ULTRON: üç kişilik. |
| `phone` | yalnız .pyc | ortak | Telefon: JARVIS'e telefondan bağlan (V3'teki telefonun V4 hâli). |
| `proactive` | kaynak | ortak | Kendiliğinden konuşma: sessizlikte söz, yaklaşan etkinlik, su ve mola. |
| `selftest` | kaynak | ortak | Sessiz bağlantı testi: `python -m jarvis.selftest [kişilik ...]` |
| `settings` | yalnız .pyc | ortak | Kullanıcı ayarları ve API anahtarları. |
| `story` | yalnız .pyc | ortak | ULTRON'U SERBEST BIRAK: ULTRON'un gizli hikâyesi (Alp'in kurgusu; ayrıntısı HIKAYE.md'de). |
| `timers` | kaynak | ortak | Zamanlayıcılar ve kronometre — sesle ("on dakikalık zamanlayıcı kur") ya da panelden. |
| `tools` | kaynak | ortak | Araç kaydı: `from jarvis.tools import registry`. |
| `tools.builtin` | yalnız .pyc | ortak | Yerleşik araçlar: şema (schemas.py) + her platformdaki uygulaması. |
| `tools.registry` | kaynak | ortak | Yapay zekadan ve işletim sisteminden bağımsız araç kaydı. |
| `tools.schemas` | kaynak | ortak | Araçların JSON şemaları — standart JSON Schema, hiçbir yapay zeka sağlayıcısına özel değil. |
| `tools.win_schemas` | kaynak | Windows | Araç açıklamalarının Windows metinleri (schemas.py Mac'le ortak; burada yalnızca Windows'ta farklı olanlar). |
| `ui` | kaynak | ortak | Uygulama penceresi ve HUD. |
| `ui.branding` | yalnız .pyc | ortak | Dock'ta ve menü çubuğunda "Python" yerine "JARVIS" görünsün. |
| `ui.win_window` | yalnız .pyc | Windows | Windows penceresi: siyah başlık çubuğu, simge, görev çubuğu kimliği, tek örnek, konsolsuz çalışma. |
| `ui.window` | yalnız .pyc | macOS | Uygulama penceresi: pywebview. |
| `updates` | kaynak | ortak | Güncelleme: yeni sürüm var mı, indir, doğrula, kur (yalnızca paketlenmiş uygulamada: JARVIS.app, Windows kurul |
| `win_agenda` | yalnız .pyc | Windows | Yerel takvim ve anımsatıcılar (Windows): JARVIS'in kendi ajandası. |
| `win_diag` | yalnız .pyc | Windows | Windows teşhis günlüğü: açılışta bir kez, ses sorunlarını uzaktan anlamak için (9 Ekim 2026 takipçi raporu). |
| `win_docs` | yalnız .pyc | Windows | Belgeler (Windows): PDF, Office/ODF/RTF/HTML okuma, Word belgesi yazma, Excel'in liste ayırıcısı. |
| `win_files` | yalnız .pyc | Windows | Dosyalar (Windows): bilinen klasörler, gizli dosyalar, Gezgin'de gösterme, panoya dosya, küçük resim. |
| `win_idle` | kaynak | Windows | Windows: klavye ve fare kaç saniyedir durgun (proactive.system_idle'ın karşılığı; izin gerektirmez). |
| `win_permissions` | yalnız .pyc | Windows | Windows izinleri: mikrofon ve kamera (Ayarlar › Gizlilik ve güvenlik). |
| `win_phone` | yalnız .pyc | Windows | Telefon bağlantısı (Windows): phone.py'nin Mac'e özgü parçalarının karşılıkları. |
| `win_uia` | yalnız .pyc | Windows | UI Automation (Windows, ctypes): başka bir uygulamanın penceresindeki yazı kutularını okumak. |
| `win_update` | yalnız .pyc | Windows | Windows güncelleyicisi: indirilen kurulumu denetler, JARVIS kapanınca sessizce kurdurur (W3, WINDOWS.md). |
| `wx` | yalnız .pyc | macOS | Hava durumu verisi (wttr.in, anahtar gerekmez) — panel, büyük görünüm ve sesli araç için. |
