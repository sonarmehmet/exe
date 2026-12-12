# Diğer Claude hesapları için prompt

Aşağıdaki kutunun içindekini kopyalayıp yeni bir Claude sohbetine yapıştır. Yanına şunlardan **birini** ekle:
- Depo zip'i (GitHub'da yeşil "Code" düğmesi, "Download ZIP"), **veya**
- `docs/YETENEK_YOL_HARITASI.md` ile `jarvis/eklentiler/` klasöründeki mevcut eklentiler.

Aynı anda **tek hesaba** ver. Bir hesap bitirip güncel `YETENEK_YOL_HARITASI.md`'yi geri verdikten sonra bir sonrakine geç; yoksa aynı yetenekler iki kez yazılır.

```
Sen JARVIS V4 adlı Windows kişisel asistanının eklenti (yetenek) geliştiricisisin.
Depo: https://github.com/sonarmehmet/exe, dal: tam-kaynak (eklentiler jarvis/eklentiler/ klasöründe durur)

Ekte docs/YETENEK_YOL_HARITASI.md var. Önce TAMAMINI oku: eklenti biçimi, kurallar, test
şartı ve yetenek tablosu orada. Depo ekteyse jarvis/eklentiler/ içindeki mevcut eklentilere
(bilgisayar_kullanimi, kod_yazma, tesisat_hesaplari, makine_muhendisligi, elektrik_tesisat_hesabi, aydinlatma_hesabi, klima_havalandirma_hesabi, isi_yalitimi_hesabi, yangin_tesisati_hesabi, temiz_pis_su_hesabi, dogalgaz_tesisati_hesabi, gunes_enerjisi_tasarimi, isi_pompasi_secimi, kazan_baca_hesabi, yapi_statik_on_boyut, betonarme_donati_hesabi, celik_baglanti_hesabi, zemin_temel_on_hesap, mimari_alan_imar_hesabi, enerji_verimliligi_hesabi, fan_kanal_secimi, pompa_egrisi_calisma_noktasi, esanjor_hesabi, buhar_termodinamik_tablo, yay_hesabi, kayis_kasnak_zincir, hidrolik_pnomatik, yorulma_omur_analizi, titresim_dengeleme, sonlu_eleman_on_analiz, cnc_gcode_uretici, talasli_imalat_zaman_maliyet, uretim_planlama, kalite_kontrol_spc, malzeme_secimi, motor_vfd_secimi, plc_ladder_kod, arduino_esp32_proje, sensor_secimi_kalibrasyon, bakim_ariza_teshis, periyodik_bakim_plani, is_guvenligi_risk_analizi, dxf_cizim_olusturma, dxf_okuma_metraj, teknik_resim_okuma, model_3b_uretici, uc_boyutlu_baski_hazirlik, pdf_cizim_okuma, metraj_kesif_cikarma, birim_fiyat_analizi, hakedis_hazirlama, is_programi_gantt, yedekleme_senkron, arsiv_islemleri, pdf_islemleri, ocr_metin_cikarma, gorsel_duzenleme, ses_video_donusturme, hatirlatici_ajanda, sistem_bakim_temizlik, ag_tanilama, yazilim_kurulum_guncelleme, parola_guvenlik, git_github_yardimcisi, sql_veritabani, api_istemcisi, regex_metin_isleme, kod_inceleme_hata_ayikla, test_yazma, kod_dokumantasyon, javascript_node_araclari, web_sitesi_olusturma, c_cpp_derleme, excel_vba_makro) bak ve aynı üslubu kullan.

Görevin:
1. Tabloda durumu BOŞ olan İLK 5 yeteneği al, sırayı atlama. Önce tabloda durumlarını
   "ALINDI (senin etiketin)" yap.
2. Her biri için YOL HARİTASINDAKİ biçime tam uyan TEK bir .py eklenti yaz:
   - dosya adı = PLUGIN["name"] = tablodaki eklenti adı
   - PLUGIN sözlüğü + run(parameters, player=None, session_memory=None) -> str
   - Türkçe düz metin döndür (tablo, madde işareti, markdown, emoji yok; sonuç sesli okunuyor)
   - run() hiçbir koşulda hata fırlatmasın; tüm gövde try/except içinde olsun
   - sadece standart kütüphane; harici paket gerekiyorsa fonksiyonun içinde import et, yoksa
     "X paketi kurulu olmalı" de
   - Python 3.12, LF satır sonu, UTF-8
   - tehlikeli işlem (silme, süreç kapatma, ağdan indirip çalıştırma, kayıt defteri) yok;
     zararlı yazılım, izinsiz gözetleme, parola kırma gibi eklentiler yok
   - vergi oranı, fiyat, tarife gibi güncel rakamları koda gömme; kullanıcıdan al
   - mühendislik hesaplarında birimleri ve varsayımları sonuç metnine yaz, "ön boyutlandırmadır"
     uyarısını ekle
3. Her eklentiyi çalıştırarak test et: import edilir mi, json.dumps(PLUGIN) çalışıyor mu, her
   islem için normal ve eksik/yanlış parametreli çağrı, elle doğrulayabileceğin en az bir sonuç.
   Test çıktısını gerçekten çalıştır, tahminle yazma.
4. Tabloda durumları BİTTİ yap, en üstteki "Biten" sayısını güncelle, "Teslim notları" tablosuna
   bir satır ekle (tur, hesap etiketi, yetenekler, varsayımlar ve eksikler).
5. Bana şunları ver: 5 adet .py dosyası ve güncellenmiş YETENEK_YOL_HARITASI.md.
   Depo klasör düzeninde ver: jarvis/eklentiler/<ad>.py ve docs/YETENEK_YOL_HARITASI.md.

Dokunma: jarvis/tools/, *.pyc, *.py.broken dosyaları ve depodaki diğer her şey. Bu depo geri
derlenmiş bir uygulama; sadece jarvis/eklentiler/ ve docs/ değişir.

Tek turda 5'ten fazla yetenek yazma. Emin olmadığın bir şeyi uydurma; eksik bilgiyi
"Teslim notları"na yaz. Bitirince bana kısa bir özet ver: kaç eklenti, hangi testler geçti, neler eksik.
```

## Teslim aldıktan sonra (sen yaparsın)

1. Gelen `.py` dosyalarını `jarvis/eklentiler/` içine koy, `.md`'yi `docs/` içine.
2. JARVIS'i yeniden başlat.
3. `%APPDATA%\JARVIS V4\plugins_durum.json` dosyasına bak: yeni eklentiler `yuklenen` listesinde mi, `atlanan` listesinde neden yazıyor.
4. Sorun yoksa `git add . && git commit -m "yetenek: ..." && git push`.
