# JARVIS V4 — Ortak Yetenek Yol Haritası

Bu dosya, JARVIS'e yetenek (eklenti) yazan **tüm Claude hesaplarının ortak sıra listesidir**.
Herkes sırayla, sıradaki boş yeteneği alır, yazar, test eder, bu dosyayı günceller ve geri verir.

- Toplam hedef: **115 yetenek**
- Biten: **27** (S001–S027) ve S033–S060, S062–S067, S070–S074, S079, S080 ve S082–S090 (toplam 78; S028–S032 başka hesapta)
- Depo: `https://github.com/sonarmehmet/exe`
- Eklenti klasörü (depoda): `jarvis/eklentiler/`
- Kullanıcı eklenti klasörü (isteğe bağlı, depodakinin üstüne yazar): `%APPDATA%\JARVIS V4\plugins\`
- Yükleyici: `jarvis/selfdev.py` içindeki `load_plugins` (önce kullanıcı klasörü, sonra `jarvis/eklentiler/`)

---

## 1. Çalışma düzeni (sırayla, çakışmasız)

1. Kullanıcı bu dosyayı **tek bir Claude'a** verir. Aynı anda iki hesaba verilmez, yoksa aynı numaralar çakışır.
2. Claude, tablodan **durumu `BOŞ` olan ilk 5 yeteneği** alır (sıra numarasına göre, atlamadan).
3. Almadan önce bu dosyada o satırların durumunu `ALINDI (hesap etiketi)` yapar.
4. Her yetenek için bir `.py` yazar, `jarvis/eklentiler/` içine koyar ve test eder.
5. Bittiğinde durumu `BİTTİ` yapar, "Biten" sayısını günceller, güncel dosyayı kullanıcıya geri verir.
6. Kullanıcı dosyayı sıradaki Claude hesabına verir. Bir hesap bir turda en fazla 5 yetenek yazar.

---

## 2. Eklenti biçimi (zorunlu)

Her yetenek **tek bir `.py` dosyası**dır. Dosya adı = `PLUGIN["name"]` = tablodaki eklenti adı.

```python
PLUGIN = {
    "name": "eklenti_adi",
    "description": "Ne yaptığı ve hangi isteklerde kullanılacağı. Türkçe örnek cümleler ver.",
    "parameters": {
        "type": "object",
        "properties": {
            "islem": {"type": "string", "enum": ["islem_a", "islem_b"], "description": "Yapılacak işlem."},
            "deger": {"type": "number", "description": "Birimiyle birlikte açıkla."},
        },
        "required": ["islem"],
    },
}


def run(parameters: dict, player=None, session_memory=None) -> str:
    try:
        islem = str(parameters.get("islem") or "").strip().lower()
        if islem == "islem_a":
            return "Türkçe, sesli okunabilir sonuç."
        return "Geçerli bir işlem belirlenemedi."
    except Exception as exc:
        return f"İşlem tamamlanamadı: {type(exc).__name__}."
```

### Kurallar

- `run()` her zaman **Türkçe düz metin** döndürür. Tablo, markdown, emoji kullanma; sonuç sesli okunuyor.
- `run()` **asla hata fırlatmaz**; her şey `try/except` içinde, hata mesajı kısa ve anlaşılır.
- Dosya **LF** satır sonuyla ve **UTF-8** kaydedilir (CRLF olmaz, hash buna göre alınıyor).
- Sadece standart kütüphane tercih et. Harici paket gerekiyorsa **fonksiyonun içinde** import et ve eksikse `"X paketi kurulu olmalı"` de. Dosya başında harici import olmaz.
- Python 3.9 uyumlu yaz (`str | None` kullanacaksan dosyanın en üstüne `from __future__ import annotations`).
- Tehlikeli işlemleri (silme, süreç kapatma, ağdan indirip çalıştırma, kayıt defteri) **yapma**; gerekiyorsa onay mesajı döndür ve sınırla.
- Güvenlik/yasa açısından sorunlu eklenti yazma: zararlı yazılım, izinsiz gözetleme, parola kırma vb. yok.
- Güncel veri isteyen konularda (vergi oranları, fiyatlar, mevzuat) rakam **gömme**; kullanıcıdan al veya "güncel kaynaktan doğrulayın" notu ekle.
- Mühendislik hesaplarında **birimleri açıkça yaz**, varsayımları sonuç metnine ekle, "ön boyutlandırmadır" uyarısını ver.
- Aynı işi yapan eklenti varsa yenisini yazma; mevcutlara bak (S001–S007) ve tabloda "Not" sütununa yaz.

### Yükleme kontrolü

JARVIS eklentileri `jarvis/selfdev.py` içindeki yükleyiciyle açılışta tarar. Yükleyici şunları arar:
- `PLUGIN` sözlüğü, `name` alanı **dosya adıyla birebir aynı** olmalı
- `PLUGIN["parameters"]["type"] == "object"`
- `run()` çağrılabilir olmalı
- Yerleşik bir aracın adını kullanma (`open_app`, `weather` vb.); çakışan eklenti atlanır

Açılıştan sonra `%APPDATA%\JARVIS V4\plugins_durum.json` dosyası hangi eklentinin yüklendiğini ve atlananların nedenini gösterir.

### Test (zorunlu)

Her eklenti teslimden önce şu üç şeyle denenir:
1. `import` edilir, `PLUGIN` JSON'a çevrilebilir (`json.dumps(PLUGIN)`).
2. Her `islem` için en az bir normal ve bir eksik/yanlış parametreli çağrı yapılır; hiçbirinde hata fırlamamalı.
3. Elle hesaplanabilir en az bir sonuç doğrulanır (hesap eklentilerinde).

---

## 3. Kayıt klasörü üretimi (isteğe bağlı)

Kaynaktan çalışan sürümde `selfdev` vardır ve kendi kaydını (`değişiklikler` klasörü) kendisi tutar; elle kayıt üretmek gerekmez.
Gerekirse:

```
python scripts/kayit_olustur.py jarvis/eklentiler/eklenti_adi.py --istek "Kullanıcı isteği" --gerekce "Eklenti ne yapar"
```

---

## 4. Diğer Claude hesaplarına verilecek prompt

Hazır prompt: **`docs/DIGER_HESAPLAR_PROMPT.md`**. İçeriğini kopyala, bu dosyayla birlikte (veya depo zip'iyle) ver.

---

## 5. Yetenek listesi (sıra numarasıyla alınır)

Durumlar: `BOŞ`, `ALINDI (etiket)`, `BİTTİ`.

### A) Tamamlananlar

| No | Eklenti adı | Kapsam | Durum |
|---|---|---|---|
| S001 | office_asistani | Word, Excel, PowerPoint bilgi ve işlemleri | BİTTİ |
| S002 | ofis_belge_islemleri | Ofis belgesi oluşturma ve düzenleme | BİTTİ |
| S003 | mekanik_tesisat_tahmin | Kanal kesiti, ısı yükü, boru maliyeti, CAD standardı | BİTTİ |
| S004 | bilgisayar_kullanimi | Uygulama aç, sistem durumu, ekran görüntüsü, klavye, dosya ara | BİTTİ |
| S005 | kod_yazma | Kod yaz, kaydet, söz dizimi denetle, çalıştır, şablon | BİTTİ |
| S006 | tesisat_hesaplari | Boru çapı, basınç kaybı, pompa, genleşme tankı, sıcak su, yakıt | BİTTİ |
| S007 | makine_muhendisligi | Tork, mil, kiriş, dişli, kesme, cıvata, rulman, birim | BİTTİ |

### B) Mühendislik: tesisat, enerji, yapı

| No | Eklenti adı | Kapsam | Durum |
|---|---|---|---|
| S008 | elektrik_tesisat_hesabi | Kablo kesiti, gerilim düşümü, akım taşıma, sigorta seçimi | BİTTİ |
| S009 | aydinlatma_hesabi | Lüks seviyesi, armatür sayısı, kullanım faktörü | BİTTİ |
| S010 | klima_havalandirma_hesabi | Soğutma yükü, taze hava, psikrometri, split/VRF kapasite | BİTTİ |
| S011 | isi_yalitimi_hesabi | U değeri, katman hesabı, ısı kaybı, yoğuşma kontrolü | BİTTİ |
| S012 | yangin_tesisati_hesabi | Sprinkler, yangın dolabı, hidrant debisi ön hesabı | BİTTİ |
| S013 | temiz_pis_su_hesabi | Armatür birim değeri, tesisat debisi, pis su boru çapı | BİTTİ |
| S014 | dogalgaz_tesisati_hesabi | Gaz debisi, boru çapı, basınç düşümü, sayaç seçimi | BİTTİ |
| S015 | gunes_enerjisi_tasarimi | PV panel sayısı, invertör, üretim tahmini, geri ödeme | BİTTİ |
| S016 | isi_pompasi_secimi | Kapasite, COP, tampon tankı, işletme maliyeti | BİTTİ |
| S017 | kazan_baca_hesabi | Baca çapı, çekiş, yakma havası, kazan dairesi havalandırma | BİTTİ |
| S018 | yapi_statik_on_boyut | Kiriş, kolon, döşeme ön boyutlandırma | BİTTİ |
| S019 | betonarme_donati_hesabi | Eğilme donatısı, etriye, paspayı, donatı listesi | BİTTİ |
| S020 | celik_baglanti_hesabi | Cıvatalı ve kaynaklı birleşim, bağlantı levhası | BİTTİ |
| S021 | zemin_temel_on_hesap | Taşıma gücü, oturma, temel boyutu ön hesabı | BİTTİ |
| S022 | mimari_alan_imar_hesabi | TAKS, KAKS, brüt/net alan, otopark sayısı | BİTTİ |
| S023 | enerji_verimliligi_hesabi | Bina enerji ihtiyacı, sınıf tahmini, iyileştirme önerisi | BİTTİ |
| S024 | fan_kanal_secimi | Fan seçimi, kanal basınç kaybı, çalışma noktası | BİTTİ |
| S025 | pompa_egrisi_calisma_noktasi | Pompa ve sistem eğrisi kesişimi, paralel/seri pompa | BİTTİ |
| S026 | esanjor_hesabi | LMTD, NTU, plakalı eşanjör alanı, kapasite | BİTTİ |
| S027 | buhar_termodinamik_tablo | Doymuş/kızgın buhar özellikleri, entalpi, kazan verimi | BİTTİ |
| S028 | soguk_hava_deposu_hesabi | Soğutma yükü, evaporatör, kompresör ön seçimi | ALINDI (Claude geliştirici hesabı) |
| S029 | hidrofor_depo_hesabi | Hidrofor kapasitesi, su deposu hacmi, basınç ayarı | ALINDI (Claude geliştirici hesabı) |
| S030 | sihhi_tesisat_metraj | Boru, fittings, armatür metrajı ve malzeme listesi | ALINDI (Claude geliştirici hesabı) |

### C) Mühendislik: makine, imalat, otomasyon

| No | Eklenti adı | Kapsam | Durum |
|---|---|---|---|
| S031 | tolerans_gecme_hesabi | ISO 286 tolerans ve geçme tabloları, sıkı/gevşek geçme | ALINDI (Claude geliştirici hesabı) |
| S032 | kaynak_hesabi | Köşe kaynağı boyutu, dayanım, kaynak sembolleri | ALINDI (Claude geliştirici hesabı) |
| S033 | yay_hesabi | Basma, çekme, burulma yayı; sertlik ve gerilme | BİTTİ |
| S034 | kayis_kasnak_zincir | Kasnak çapı, kayış uzunluğu, zincir adım ve güç | BİTTİ |
| S035 | hidrolik_pnomatik | Silindir kuvveti, debi, pompa, hava tüketimi, valf seçimi | BİTTİ |
| S036 | yorulma_omur_analizi | S-N eğrisi, Goodman, Miner kümülatif hasar | BİTTİ |
| S037 | titresim_dengeleme | Doğal frekans, kritik hız, balans sınıfı | BİTTİ |
| S038 | sonlu_eleman_on_analiz | Basit kafes ve kiriş çözümü (matris yöntemi) | BİTTİ |
| S039 | cnc_gcode_uretici | Delik, cep, kontur için G-kod üretimi ve kontrolü | BİTTİ |
| S040 | talasli_imalat_zaman_maliyet | İşleme süresi, takım ömrü, parça maliyeti | BİTTİ |
| S041 | uretim_planlama | İş akışı, tezgah yükü, kapasite ve termin hesabı | BİTTİ |
| S042 | kalite_kontrol_spc | Cp/Cpk, kontrol kartı, örnekleme planı | BİTTİ |
| S043 | malzeme_secimi | Özellik karşılaştırma, ağırlık, maliyet ve uygunluk | BİTTİ |
| S044 | motor_vfd_secimi | Elektrik motoru, sürücü, şalt ve kablo seçimi | BİTTİ |
| S045 | plc_ladder_kod | Ladder/ST mantık üretimi, adres tablosu, I/O listesi | BİTTİ |
| S046 | arduino_esp32_proje | Sensör/aktüatör kodu, pin planı, devre notu | BİTTİ |
| S047 | sensor_secimi_kalibrasyon | Sensör tipi, aralık, doğruluk, kalibrasyon tablosu | BİTTİ |
| S048 | bakim_ariza_teshis | Arıza belirtisine göre muhtemel neden ve kontrol listesi | BİTTİ |
| S049 | periyodik_bakim_plani | Makine bakım takvimi, yedek parça listesi, MTBF/MTTR | BİTTİ |
| S050 | is_guvenligi_risk_analizi | Risk matrisi, 5x5, KKD listesi, iş izin formu | BİTTİ |

### D) CAD, çizim, 3B

| No | Eklenti adı | Kapsam | Durum |
|---|---|---|---|
| S051 | dxf_cizim_olusturma | `ezdxf` ile çizgi, daire, yazı, katman; basit plan çizimi | BİTTİ |
| S052 | dxf_okuma_metraj | DXF'ten uzunluk, alan, blok sayısı çıkarma | BİTTİ |
| S053 | teknik_resim_okuma | Çizim notları, ölçü, tolerans ve yüzey işareti açıklama | BİTTİ |
| S054 | model_3b_uretici | CadQuery/trimesh ile parametrik parça, STL çıktısı | BİTTİ |
| S055 | uc_boyutlu_baski_hazirlik | Dilimleme ayarı, malzeme, destek ve süre tahmini | BİTTİ |
| S056 | pdf_cizim_okuma | PDF çizimden metin ve tablo çıkarma, antet bilgisi | BİTTİ |
| S057 | metraj_kesif_cikarma | Kalem kalem metraj, birim fiyat çarpımı, kesif tablosu | BİTTİ |
| S058 | birim_fiyat_analizi | Analiz formu: malzeme + işçilik + makine + genel gider | BİTTİ |
| S059 | hakedis_hazirlama | Hakediş cetveli, kesintiler, fiyat farkı hesabı | BİTTİ |
| S060 | is_programi_gantt | Gantt, kritik yol, bağımlılık ve süre hesabı | BİTTİ |

### E) Bilgisayar, dosya, otomasyon

| No | Eklenti adı | Kapsam | Durum |
|---|---|---|---|
| S061 | dosya_yonetimi | Toplu yeniden adlandırma, türe göre düzenleme, kopya bulma | BOŞ |
| S062 | yedekleme_senkron | Klasör yedekleme, artımlı kopya, geri yükleme kontrolü | BİTTİ |
| S063 | arsiv_islemleri | Zip/7z/tar oluşturma ve çıkarma, arşiv içeriği listeleme | BİTTİ |
| S064 | pdf_islemleri | PDF birleştir/böl/döndür, metin çıkar, sıkıştır | BİTTİ |
| S065 | ocr_metin_cikarma | Görselden ve taranmış PDF'den metin çıkarma | BİTTİ |
| S066 | gorsel_duzenleme | Boyutlandırma, format çevirme, kırpma, filigran | BİTTİ |
| S067 | ses_video_donusturme | ffmpeg ile format çevirme, kırpma, ses çıkarma | BİTTİ |
| S068 | pencere_yonetimi | Pencere listele, odakla, yerleştir, ekranlar arası taşı | BOŞ |
| S069 | gorev_zamanlayici | Zamanlı görev, tekrarlı iş, geri sayım | BOŞ |
| S070 | hatirlatici_ajanda | Hatırlatıcı, yapılacaklar, takvim notları | BİTTİ |
| S071 | sistem_bakim_temizlik | Geçici dosya, disk analizi, başlangıç programları (silme onaylı) | BİTTİ |
| S072 | ag_tanilama | Ping, DNS, port, hız, Wi-Fi sorun giderme | BİTTİ |
| S073 | yazilim_kurulum_guncelleme | winget ile arama, kurma, güncelleme listesi (onaylı) | BİTTİ |
| S074 | parola_guvenlik | Parola gücü, güvenli parola üretici, güvenlik kontrol listesi | BİTTİ |
| S075 | ekran_kaydi_alinti | Ekran kaydı, bölge alıntısı, kayıt klasörü yönetimi | BOŞ |
| S076 | panoda_gecmis_yoneticisi | Pano geçmişi, sık kullanılan metin parçaları | BOŞ |
| S077 | sesli_komut_ayarlari | Ses, mikrofon, konuşma hızı, uyandırma ayarları | BOŞ |
| S078 | medya_kontrol | Müzik/video oynat, durdur, ses seviyesi, çalma listesi | BOŞ |

### F) Yazılım ve veri

| No | Eklenti adı | Kapsam | Durum |
|---|---|---|---|
| S079 | git_github_yardimcisi | Durum, commit, dal, fark özeti, hata ayıklama | BİTTİ |
| S080 | sql_veritabani | SQLite sorgu, tablo oluşturma, CSV'den içe aktarma | BİTTİ |
| S081 | web_arastirma | Sayfa özeti, bağlantı çıkarma, çoklu kaynak karşılaştırma | BOŞ |
| S082 | api_istemcisi | REST isteği, JSON biçimlendirme, başlık ve yetki yönetimi | BİTTİ |
| S083 | regex_metin_isleme | Regex üretme ve test, toplu metin dönüştürme | BİTTİ |
| S084 | kod_inceleme_hata_ayiklama | Hata izi okuma, olası neden, düzeltme önerisi | BİTTİ |
| S085 | test_yazma | pytest taslağı, sınır durum listesi, örnek veri üretimi | BİTTİ |
| S086 | kod_dokumantasyon | Docstring, README, işlev özeti, kullanım örnekleri | BİTTİ |
| S087 | javascript_node_araclari | Node betiği, npm komutları, paket.json oluşturma | BİTTİ |
| S088 | web_sitesi_olusturma | Çok sayfalı statik site, form, stil, yerel önizleme | BİTTİ |
| S089 | c_cpp_derleme | Derleme, hata okuma, Makefile/CMake taslağı | BİTTİ |
| S090 | excel_vba_makro | VBA makro yazma, formül önerisi, otomasyon betiği | BİTTİ |
| S091 | veri_analizi_pandas | CSV/Excel özet, temizleme, gruplama, korelasyon | ALINDI (Claude-3) |
| S092 | grafik_gorsellestirme | Çizgi/çubuk/dağılım grafiği üretip PNG kaydetme | ALINDI (Claude-3) |
| S093 | istatistik_hesaplari | Ortalama, sapma, güven aralığı, regresyon, hipotez testi | ALINDI (Claude-3) |
| S094 | matematik_cozucu | Denklem, türev, integral, matris, adım adım çözüm | ALINDI (Claude-3) |
| S095 | fizik_formul_kutuphanesi | Mekanik, ısı, elektrik formülleri ve sabitler | ALINDI (Claude-3) |

### G) İş, günlük yaşam, bilgi

| No | Eklenti adı | Kapsam | Durum |
|---|---|---|---|
| S096 | eposta_taslak_ozet | E-posta taslağı, ton ayarı, uzun yazışma özeti | BOŞ |
| S097 | toplanti_notu_aksiyon | Toplantı notundan karar ve aksiyon listesi çıkarma | BOŞ |
| S098 | ceviri_cok_dilli | Türkçe-İngilizce-Almanca çeviri, teknik terim sözlüğü | BOŞ |
| S099 | uzun_metin_ozetleme | Belge özeti, madde madde çıkarım, anahtar kelime | BOŞ |
| S100 | rapor_yazim_sablonlari | Teknik rapor, ön rapor, şartname ve fizibilite iskeleti | BOŞ |
| S101 | teklif_sozlesme_taslagi | Teklif mektubu, iş sözleşmesi ve şartname taslağı | BOŞ |
| S102 | fatura_gider_takip | Gider kaydı, KDV ayrıştırma, aylık özet | BOŞ |
| S103 | butce_finans_hesaplari | Bütçe, kredi taksidi, faiz, geri ödeme, nakit akışı | BOŞ |
| S104 | vergi_sgk_hesaplari_tr | KDV, stopaj, brütten nete; oranlar kullanıcıdan alınır | BOŞ |
| S105 | proje_yonetimi_risk | WBS, risk kaydı, kaynak planı, ilerleme yüzdesi | BOŞ |
| S106 | sunum_konusma_metni | Slayt akışı, konuşma notu, süre planı | BOŞ |
| S107 | cv_ozgecmis_hazirlama | Özgeçmiş, ön yazı, mülakat hazırlık soruları | BOŞ |
| S108 | ogrenme_plani_ders | Çalışma planı, konu özeti, test soruları, tekrar takvimi | BOŞ |
| S109 | hava_konum_bilgisi | Hava durumu, yol tarifi mantığı, saat dilimi, mesafe | BOŞ |
| S110 | haber_rss_ozet | RSS ve haber sayfalarından günlük özet | BOŞ |
| S111 | yemek_alisveris_listesi | Tarif, porsiyon ölçekleme, alışveriş listesi, kalori tahmini | BOŞ |
| S112 | seyahat_planlama | Rota, süre, bütçe, kontrol listesi (güncel fiyatlar kullanıcıdan) | BOŞ |
| S113 | saglik_spor_takip | Antrenman planı, su/uyku takibi (tıbbi tavsiye vermez) | BOŞ |
| S114 | akilli_ev_kontrol | Ev otomasyonu komutları, sahne ve zamanlayıcı mantığı | BOŞ |
| S115 | mevzuat_standart_arama | TS, EN, ISO ve yönetmelik arama, madde özeti, güncellik uyarısı | BOŞ |

---

## 6. Teslim notları

Her Claude, bitirdiği turda buraya kısa bir not ekler.

| Tur | Hesap etiketi | Yetenekler | Notlar / varsayımlar / eksikler |
|---|---|---|---|
| 0 | Claude (ilk tur) | S004–S007 | Windows'ta denenmedi. `bilgisayar_kullanimi` için pyautogui ve Pillow gerekebilir. |
| 1 | Claude (geliştirici hesabı) | S008–S012 | Yalnızca standart kütüphane; Linux'ta 44 testle denendi, Windows'ta denenmedi. Standart tablolarından gelen değerler (kişi başı taze hava, tasarım yoğunluğu, CU, kablo akım taşıma kapasitesi, lambda ve mu) koda gömülmedi, kullanıcıdan alınır. Gömülü olanlar: standart kablo kesiti ve sigorta serileri, Sch40 boru iç çapları, ISO 6946 yüzey dirençleri, tipik split BTU serisi (kataloğa bakılmalı). Çakışma notu: `klima_havalandirma_hesabi` (kapasite) ve `yangin_tesisati_hesabi` (sprinkler, Hazen-Williams) uygulamadaki yerleşik `quick_estimate` ve `sprinkler_calc` araçlarıyla kısmen örtüşür; eklentiler ek olarak psikrometri, yoğuşma, yangın dolabı, depo ve pompa hesaplarını getirir. Eksikler: kısa devre ve seçicilik, UGR, yıllık yoğuşma dengesi, ayrıntılı soğutma yükü (kabuk yükü hesabı yok), hidrolik ağ (döngü) hesabı. |
| 2 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S013–S017 | Yalnızca standart kütüphane; Linux'ta Python 3.12 ile 85 eklenti testi (önceki 44 + yeni 41) ve `tests/` altındaki tüm modüller (345 test) geçti, 5 dosya Python 3.11 ile de derlendi ve her işlem boş girdiyle çağrıldı; Windows'ta denenmedi. Her işlemin en az bir sonucu bağımsız formülle elle doğrulandı (Manning yarım dolu DN100 yüzde 2 = 4,317 L/s; Renouard 6 m3/h, 30 m, 25 mm = 1,99 mbar; 4,566 kWp ve 9 panel; Voc soğuk 54,18 V ve string 6–18; COP 3,30, SCOP 3,20; baca çapı 160 mm, çekiş 38,1 Pa). Kullanıcıdan alınır, koda gömülmedi: armatür BD ve DU değerleri, K faktörü, tesisat debisi a, b, c katsayıları, gazın alt ısıl değeri ve yoğunluğu (yoğunluk için 0,6 yalnızca varsayılan), izin verilen basınç düşümü, eş zamanlılık, sayaç kapasiteleri, tepe güneş saati, panel ve invertör katalog verileri, bütün fiyatlar, yatırım bedeli, katalog COP ve kapasiteleri, ısı pompası tampon süresi ve bandı, menfez hızı ya da cm2/kW, baca gazı hızı ve sıcaklıkları. Gömülü varsayılanlar (parametreyle değişir, sonuç metninde belirtilir): Manning n 0,011, doluluk 0,5, en az hız 0,7 m/s, çap serisi 40–300 mm; Renouard katsayısı 23200 (yalnızca düşük basınç, 100 mbar üstünde uyarı verir); PR 0,8, DC/AC 1,15, yıllık azalma yüzde 0,5, sıcak hücre 70 derece; güvenlik payı 0,1, Carnot verimi 0,45, su özgül ısısı 4,186; saf metan stokiyometrisi (teorik hava 9,524 ve baca gazı 10,524 m3/m3), hava fazlası 1,2, baca gazı yoğunluğu 1,25 kg/m3, sürtünme katsayısı 0,02. Çakışma notu: yerleşik `quick_estimate` (kind=isi_pompasi) alan ve iklim bölgesinden kaba kapasite verir; `isi_pompasi_secimi` ısı kaybından kapasite, COP, sezonluk COP, tampon tankı, debi ve işletme maliyetini ekler. `temiz_pis_su_hesabi` temiz su boru çapını yalnızca hız sınırıyla bulur; basınç kaybı için yerleşik `pressure_drop` kullanılmalı. Eksikler: pis su havalandırma borusu, çok kollu yatay hat ağı, yağmur suyu; doğalgaz orta basınç (kare farkı) yöntemi, regülatör ve havalandırma seçimi; güneş gölgelenme, eğim ve yön, aylık ışınım verisi, iskonto, vergi, teşvik, akü; ısı pompasında bivalent denge noktası (iklim verisi gerekir) ve sondaj boyutlandırma; kazan tarafında yoğuşmalı kazan ve baca yoğuşması, kaskad, sıvı ve katı yakıt, rüzgar etkisi. |
| 3 | Claude (geliştirici hesabı, `tam-kaynak` dalı) | S018–S022 | Yalnızca standart kütüphane; Linux'ta Python 3.12 ile 122 eklenti testi geçti, Windows'ta denenmedi. Elle doğrulananlar: 150 kNm, 300x450, fcd 20, fyd 434,8 için As 821 mm2; 120 kN, d 450, phi8 etriye aralığı 124 mm; M20 8.8 kesme 94,1 kN ve çekme 141,1 kN; 5 mm kaynak 1039,2 N/mm; levha kopma 165,9 kN; phi 30 derece için Nq 18,40, Nc 30,14, Ngama 22,40; 500 m2 parsel, TAKS 0,4 için 200 m2. Kullanıcıdan alınır: beton ve çelik dayanımları, yükler, kat yükü, zemin parametreleri, TAKS, KAKS, çekme mesafeleri, otopark yönetmelik oranı. Gömülü varsayılanlar (sonuçta belirtilir): yük katsayıları TS500 1,4G+1,6Q ve EC0 1,35G+1,5Q, açıklık/yükseklik oranları, kolon nü 0,5, standart donatı çapları, çelik yoğunluğu 7850, ISO 898 gerilme alanları, S235/S275/S355 tablosu, taşıma gücü güvenlik katsayısı 3, park yeri 12,5 m2 ve araç başı brüt 25 m2 (tipik, planlama değeri). Eksikler: sismik yük, kolon donatısı, çerçeve çözümü, kayma-burulma, sürtünme birleşimi, kazık temel, sıvılaşma, imar planı notları ve yönetmelik tabloları. |
| 4 | Claude (geliştirici hesabı, `tam-kaynak` dalı) | S023–S027 | Yalnızca standart kütüphane; Linux'ta Python 3.12 ile 144 eklenti testi geçti, Windows'ta denenmedi. Elle doğrulananlar: UA 250 + havalandırma 82,5 = 332,5 W/K, 2500 derece-gün için 19950 kWh; 1000x400 kanal eşdeğer çap 674 mm; 400 mm kanalda 5000 m3/h için 11,05 m/s ve 73,3 Pa dinamik basınç; fan 8000 m3/h, 2000 Pa, verim 0,7 için 6,349 kW; pompa 20 m3/h, 30 mSS, verim 0,65 için 1,635 kW hidrolik güç; tek pompa çalışma noktası 41,32 m3/h; 90/70 ve 60/80 için LMTD 10 K; paralel akış 90/70 ve 20/40 için 47,21 K; NTU 0,717 ve etkinlik 0,417; yaş buhar 2576,6 kJ/kg; flaş buhar yüzde 15,3. Kullanıcıdan alınır: derece-gün, sınıf sınırları, primer ve emisyon katsayıları, fiyat ve yatırım; fan ve pompa eğrileri, verimler, yerel kayıp K; eşanjör U, F ve plaka alanı; buhar tablosu değerleri (hf, hfg, hg, doyma sıcaklığı, cp), yakıt alt ısıl değeri ve kayıp yüzdeleri. Gömülü varsayılanlar (sonuçta belirtilir): hava ısıl kapasitesi 0,33 Wh/m3K, hava yoğunluğu 1,2, viskozite 1,5e-5, kanal pürüzlülüğü 0,09 mm (Swamee-Jain), su cp 4,186, su yoğunluğu 1000, sistem eğrisi debi karesiyle. Buhar için tablo gömülmedi (kasıtlı): özellikler kullanıcıdan alınır. Eksikler: aylık yöntem ve soğutma ihtiyacı, kanal ağı (dallı) hesabı, fan yasaları ve devir değişimi, NPSH, kavitasyon, kirlenme payı ve çok geçişli F hesabı, kızgın buhar tablosu ve basınçtan doyma özelliği, blöf ve ekonomizer. |
| 5 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S033–S037 | Yalnızca standart kütüphane; her işlem elle hesaplanan değerlerle doğrulandı (yay k 4,822 N/mm, kayış boyu 1476,2 mm, silindir itme 27143 N, Goodman 2,31 ve 211846 çevrim, kritik hız 2798 devir/dk). Varsayılanlar çıktıda yazar: hidrolik verim 0,9, hacimsel 0,95, atmosfer 1,013 bar; yorulmada Se' = 0,5 Sut ve f = 0,9; titreşimde E 210000 MPa, sönüm 0,05. Malzeme, G sınıfı, Marin ve Kt değerleri kullanıcıdan gelir. Eksikler: jiroskopik etki, yatak esnekliği, Windows'ta deneme. |
| 6 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S038–S042 | Yalnızca standart kütüphane; Linux'ta Python 3.12 ile 182 eklenti testi geçti, Windows'ta denenmedi. Elle doğrulananlar: kafes tek çubuk ux 0,4762 mm, üçgen kafes ±7071 ve 5000 N, konsol 0,1667 mm, basit kiriş 1,0417 mm; G-kod kontrolü 165 mm kesme, 18 mm hızlı, 0,57 dk; Taylor n 0,25, C 355,7; maliyet 165,00; kapasite 897,6 saat, 4488 adet; Cpk 0,867, 4998 ppm, UCL 52,94; kabul olasılığı 0,7358. Varsayılanlar çıktıda yazar (E 210000 MPa, güvenli Z 5, R 2, günde 8 saat, kullanım yüzde 85). Kesme hızı, kc, Taylor, ücret ve fiyatlar kullanıcıdan gelir; Xbar-R katsayıları (n 2-10) gömülüdür. G-kod genel dildir, post-prosesör ve simülasyonla doğrulanmalı. Eksikler: kafeste burkulma ve 3B yok, G-kodda daire (G2/G3) ve helis dalma yok, çizelgelemede iş sıralaması yok. |
| 7 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S043–S047 | Yalnızca standart kütüphane; Linux'ta Python 3.12 ile 205 eklenti testi geçti, Windows'ta denenmedi. Elle doğrulananlar: 1000x500x10 çelik plaka 39,25 kg ve 1570 maliyet, Ashby özgül dayanım ve ağırlıklı puan (Titan 73,3 / Alu 53,8); motor 7,5 kW 400 V nominal 14,15 A, doğrudan yol 84,9 A, yıldız-üçgen 28,3 A, sürücü 15,57 A, 50 m 2,5 mm2 gerilim düşümü yüzde 2,36; yıldız-üçgen zamanlaması (0-5 s yıldız, 5-5,1 s ölü, sonra üçgen); LED direnci 130 ohm, E12 150 ohm; kalibrasyon eğimi 1,0 ofset 0,2 kalan hata 0,3; belirsizlik 0,3069, genişletilmiş 0,6137. Malzeme özellikleri ve fiyatlar kullanıcıdan gelir (içeride malzeme tablosu yok). Motor için varsayılanlar çıktıda yazar (400 V, verim 0,9, cos 0,85, kalkış 6, SF 1,15, bakır 0,0225); standart kW serisi IEC yaygın kademeleridir ve kullanıcı kendi listesini verebilir. PLC ve Arduino kodları şablondur, hedef ortamda derlenip simüle edilmedi (bu ortamda derleyici yok); acil durdurma ve donanım kilidi uyarıları çıktıda var. ESP32 kodu Arduino-ESP32 3.x içindir (ledcAttach). Eksikler: ladder gerçek grafik ya da dosya (L5X, AWL) üretmiyor, Arduino sensör kütüphaneleri yok, malzeme için yorulma ve korozyon yok. |
| 8 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S048–S052 | Yalnızca standart kütüphane; Linux'ta Python 3.12 ile 216 eklenti testi geçti, Windows'ta denenmedi. S051 ve S052 `ezdxf` kullanmaz: ASCII DXF R12 yazar ve okur (paket kurulu olmayan makinede de çalışır); üretilen dosya bağımsız olarak `ezdxf` ile açılıp denetlendi (AC1009, denetim hatası 0). Elle doğrulananlar: MTBF 500, MTTR 5, hazır bulunurluk 0,99010, güvenilirlik 0,8187; filtre bakımı 41 gün gecikmiş; yeniden sipariş noktası 8,85 (z 1,645); risk 3x5=15 Yüksek, kontrol sonrası 5 Orta; oda planı 32,00 m2 ve 32,00 m çevre; yay 157,08 + polyline 15 + dikdörtgen 300 = 472,08; yarım daire bulge alanı 39,27 ve uzunluk 25,71; dizilimli blok 3x2=6. Varsayılanlar çıktıda yazar (risk eşikleri 4, 9, 16; hizmet seviyesi 0,95; günlük 8 saat). Arıza teşhis tablosu ve KKD listesi genel mühendislik bilgisidir (7 ekipman, belirti bazlı), üretici kılavuzu önceliklidir; iş izin formları örnek şablondur. DXF yazısı Türkçe harfler ASCII'ye çevrilerek yazılır. Eksikler: DXF'te SPLINE, ELLIPSE, HATCH, blok içi geometri ve ikili DXF okunmaz; oda planında duvar, kapı, pencere yok; arıza teşhisi puanlamalı değil, anahtar kelime eşleşmesidir. |
| 9 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S053–S057 | Yalnızca standart kütüphane (CadQuery, trimesh, PyMuPDF kurulu değil, kullanılmaz); Linux'ta Python 3.12 ile 227 eklenti testi geçti, Windows'ta denenmedi. Elle doğrulananlar: Ø25 H7 0/+21 µm, g6 -20/-7, H7/g6 boşluk 7-41 µm, H7/n6 ara geçme 28 µm sıkılık (IT5-IT11 ISO 286-1 tablosu gömülü, e/f/g/k/m/n sapmaları formüldür ve tablodan 1-2 µm farklı olabilir); STL: kutu 12,000 cm3, silindir 15,707, boru 5,890, kesik koni 5,498, küre 4,184 (analitik 4,189), L profil 3,500 cm3 ve 22,00 cm2, ağ kapalı denetimi; baskı tahmini 20x20x20 küp 3,80 cm3 malzeme, 3,08 mm3/s, 21 dk, T profilinde sarkan yüzey 1,50 cm2; PDF: sıkıştırılmış ve düz sayfa akışı yerleşik çözücü ve pdftotext ile aynı antet ve tablo sonucunu verdi; keşif: sıva 36-3,36-1,89=30,75 m2, 7687,50, toplam 127687,50, KDV dahil 153225,00. Fiyat, KDV ve yoğunluk kullanıcıdan gelir; malzeme yoğunlukları ve yazıcı ayarları tipik aralıklardır. Eksikler: STL ağında delik/boolean yok; baskı süresi dilimleyici yerine kaba model (yüzde 20-40 sapma); yerleşik PDF çözücü yalnız sade kodlamalı metni okur (Türkçe ş, ğ, ı gömülü yazı tipinde okunamayabilir, o zaman pdftotext ya da pypdf gerekir); taranmış PDF için OCR yok; metrajda ölçüler elle girilir, DXF'ten otomatik alınmaz. |
| 10 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S058–S060, S062–S063 (S061 dosya_yonetimi başka hesapta zaten var, atlandı) | Yalnızca standart kütüphane; Linux'ta Python 3.12 ile 237 eklenti testi geçti, Windows'ta denenmedi. Elle doğrulananlar: C25 beton analizi doğrudan maliyet 2771,00, genel gider 277,10, kâr (doğrudan+genel gider üzerinden) 457,2, 40 m3 tutar 140212,6; hakediş kümülatif 70 m3 (yüzde 58,3), bu dönem 300000, fiyat farkı Pn 1,23 → 115000, KDV 20 ile net 333156,00; CPM 27 gün, kritik yol A>B>D>E, bolluk 13 gün, takvimle 01.03.2027 - 06.04.2027 (hafta sonu hariç, tatil atlanır), PERT sapma 1,7 gün ve yüzde 88 olasılık; yedekleme: artımlı kopya, ezilen dosyanın eski sürümü _eski_surumler altında, SHA-256 doğrulama, geri yükleme var olanı ezmez, kaynak hedefin içindeyken reddeder, hiçbir yerde silme yok; arşiv: zip, tar, tar.gz, tar.bz2, tar.xz oluşturma/listeleme/açma, ../ ve mutlak yol, sembolik bağ reddi (zip slip testi). Fiyat, işçilik ve makine ücreti, genel gider, kâr, KDV, kesinti oranları ve fiyat farkı katsayıları kullanıcıdan gelir (içeride oran yok). Eksikler: birim fiyat analizinde resmi poz kitabı yok; hakedişte fiyat farkı sınır değer ve mevzuat ayrıntıları yok; Gantt yalnız bitiş-başlangıç ilişkisi ve kaynak kısıtsız; yedekte zamanlama yok (zamanlayıcı ile bağlanır), hedefte fazla dosya silinmez; 7z yalnız sistemde 7z varsa listeler ve açar, oluşturmaz; parolalı arşiv desteklenmez. |
| 11 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S064–S067, S070 (S068 pencere_yonetimi ve S069 gorev_zamanlayici başka hesapta zaten var, atlandı) | Linux'ta Python 3.12 ile 244 eklenti testi geçti, Windows'ta denenmedi. Bu beşi dış araç ister, hepsi yoksa açıkça söyler ve çökmez: pdf_islemleri sırayla pypdf, pypdfium2 (requirements.txt te var), qpdf programı (üçü de gerçek PDF ile denendi: birleştirme 7 sayfa, bölme, döndürme /Rotate 270, sıkıştırma); ocr_metin_cikarma Tesseract programı ister (Windows kurulumu ayrıca yapılmalı, TESSERACT_CMD ya da standart Program Files yolu aranır; Türkçe için tur dil paketi), PDF için pypdfium2 ya da pdftoppm, TSV çıktısından sözcük güveni hesaplar (denendi: 7 sözcük yüzde 96); gorsel_duzenleme Pillow ister (requirements.txt te var; boyut, kırpma, döndürme, filigran, biçim ve boyut sonuçları doğrulandı); ses_video_donusturme ffmpeg ve ffprobe ister (winget install Gyan.FFmpeg; mp3 çıkarma süresi 6,06 sn, kare hassasiyetli kesim 3,52 sn, 320x180 küçültme doğrulandı). hatirlatici_ajanda yalnız standart kütüphane, kayıt DATA_DIR/ajanda.json; tarih ifadeleri (yarın, pazartesi, 25.12, +3), gecikme günü, ajanda ve onaylı toplu silme denendi; bildirim üretmez, gorev_zamanlayici ile birlikte kullanılır. Hiçbiri kaynak dosyayı değiştirmez ya da var olan çıktının üzerine yazmaz (uzerine_yaz olmadan). Eksikler: hızlı (copy) video kesimi anahtar kareye kaydığı için süre biraz uzun çıkabilir; OCR ön işleme (eğiklik düzeltme, eşikleme) yok; PDF sıkıştırma resimleri yeniden örneklemez; ajanda tekrar eden etkinlik tutmaz; 7z oluşturma yok. |
| 12 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S071, S072, S073, S074, S079 | Linux'ta Python 3.12 ile eklenti testleri geçti, Windows'ta denenmedi. sistem_bakim_temizlik: disk, temp tarama, büyük dosyalar; silme yalnız temp ya da verilen klasörde, gun'den eski dosyalar, onay true olmadan silmez, üst düzey klasörü reddeder; başlangıç programları yalnız listelenir. ag_tanilama: ping, DNS, port, yerel IP, Wi-Fi (yalnız Windows netsh), teshis; adresi kullanıcı verir, hiçbir adres sabit değil; ping çıktısı Linux ve Windows biçiminde ayrıştırılır. yazilim_kurulum_guncelleme: winget (yalnız Windows; burada argüman üretimi ve onay akışı sahte çağrıyla denendi, gerçek kurulum denenmedi), kaldırma yok. parola_guvenlik: entropi tabanlı güç tahmini (desen cezaları), secrets ile üretici, sızıntı sorgusu HIBP k-anonimlik (yalnız SHA-1 ilk 5 karakteri gider; canlı sorgu ağ engeli yüzünden denenemedi, sahte yanıtla denendi), parola çıktıda gösterilmez ve kaydedilmez. git_github_yardimcisi: durum, fark, geçmiş, dallar, onaylı commit (hassas dosya adlarını reddeder), dal aç/geç, onaylı push (force yok), hata_ayikla bilgi tabanı; gerçek geçici git deposuyla denendi; GitHub API ve pull request yok. |
| 13 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S080, S082, S083, S084, S085 (S075, S077, S078 Windows ses/ekran donanımı gerektirdiği için burada doğrulanamadığından atlandı, boş duruyor) | Linux'ta Python 3.12 ile eklenti testleri geçti, Windows'ta denenmedi. sql_veritabani: yalnız standart sqlite3; sorgu salt okunur açılır, tek komut, yazma ve silme onay true ister, CSV içe aktarımda tüm sütunlar metin, dışa aktarımda üzerine yazmaz. api_istemcisi: urllib; yerel test sunucusuyla GET, POST, HEAD, yetki türleri, hata kodları denendi, GET dışı istekler onay ister, yetki bilgisi çıktıda görünmez, yalnız http/https. regex_metin_isleme: iç içe tekrar içeren desenler takılmasın diye reddedilir, Türkçe i/İ kurallı büyük-küçük harf. kod_inceleme_hata_ayikla: kod çalıştırmaz; Python, Node, Java, C# izleri için kalıp tabanlı bilgi tabanı ve ast ile statik tarama, yanlış alarm olabilir. test_yazma: pytest taslağı (beklenen değerler TODO bırakılır), sınır durum listesi, tohumlu sahte veri. |
| 14 | Claude-3 (Claude Code oturumu, `tam-kaynak` dalı) | S086, S087, S088, S089, S090 | Linux'ta Python 3.12 ile eklenti testleri geçti, Windows'ta denenmedi. Hiçbiri üretilen kodu ya da derlenen programı çalıştırmaz. kod_dokumantasyon: ast ile docstring taslağı (açıklamalar TODO), özet, kullanım örneği, README iskeleti (yaz true ile, var olanı ezmez). javascript_node_araclari: package.json üretimi (sürüm verilmeyen paket 'latest' yazılır, sürümleri kullanıcı belirler), 8 Node betik şablonu (hepsi gerçek Node ile çalıştırılıp denendi), npm komut önerisi, node --check ile sözdizimi denetimi. web_sitesi_olusturma: çok sayfalı statik site (tek CSS, JavaScript yok), içerik HTML kaçırılır, tehlikeli bağlantı şemaları atılır, form eylemi yalnız https/mailto, var olan dosyayı ezmez, bağlantı ve alt metin doğrulaması. c_cpp_derleme: gcc/g++/clang ile derleme denetimi (varsayılan -fsyntax-only), olustur ile program yazma (çalıştırmaz), hata ayıklama ve Türkçe açıklama, Makefile ve CMake taslağı; Windows'ta MinGW/MSYS2 kurulu olmalı, MSVC cl derlemesi yok. excel_vba_makro: 10 VBA şablonu, 13 formül şablonu (İngilizce ve Türkçe Excel adlarıyla), İngilizce-Türkçe formül çevirisi (yaklaşık 80 işlev), VBA statik denetimi (yanlış alarm olabilir); gerçek Excel te denenmedi. |
|   |   |   |   |

---

## 7. Sık yapılan hatalar

- Dosya adı ile `PLUGIN["name"]` farklı olmak.
- `run()` içinde yakalanmamış hata (özellikle `float(None)`, sıfıra bölme, boş liste).
- Sonuçta tablo, madde işareti, markdown. JARVIS bunu sesli okuyor.
- Dosyayı CRLF ile kaydetmek (kayıt hash'i ve fark dosyası bozulur).
- Harici paketi dosya başında import edip paket yoksa eklentinin hiç yüklenmemesi.
- Eklentiyi `jarvis/eklentiler/` yerine başka bir klasöre koymak (yükleyici orayı ve `%APPDATA%\JARVIS V4\plugins` klasörünü tarar).
- Mevcut `jarvis/tools/` veya `*.pyc` / `*.py.broken` dosyalarını düzenlemek. Bu depo geri derlenmiş; sadece `jarvis/eklentiler/` ve `docs/` değişir.
- Güncel oranları (vergi, fiyat, tarife) koda gömmek.
