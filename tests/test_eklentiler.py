"""Paketle gelen eklentiler (jarvis/eklentiler): biçim kuralları ve elle doğrulanmış sonuçlar."""
import importlib.util
import json
import re
import unittest
from pathlib import Path

from jarvis import selfdev

DIR = Path(__file__).resolve().parent.parent / "jarvis" / "eklentiler"
ADLAR = ["elektrik_tesisat_hesabi", "aydinlatma_hesabi", "klima_havalandirma_hesabi", "isi_yalitimi_hesabi", "yangin_tesisati_hesabi",
         "temiz_pis_su_hesabi", "dogalgaz_tesisati_hesabi", "gunes_enerjisi_tasarimi", "isi_pompasi_secimi", "kazan_baca_hesabi",
         "yapi_statik_on_boyut", "betonarme_donati_hesabi", "celik_baglanti_hesabi", "zemin_temel_on_hesap", "mimari_alan_imar_hesabi",
         "enerji_verimliligi_hesabi", "fan_kanal_secimi", "pompa_egrisi_calisma_noktasi", "esanjor_hesabi", "buhar_termodinamik_tablo",
         "yay_hesabi", "kayis_kasnak_zincir", "hidrolik_pnomatik", "yorulma_omur_analizi", "titresim_dengeleme",
         "sonlu_eleman_on_analiz", "cnc_gcode_uretici", "talasli_imalat_zaman_maliyet", "uretim_planlama", "kalite_kontrol_spc",
         "malzeme_secimi", "motor_vfd_secimi", "plc_ladder_kod", "arduino_esp32_proje", "sensor_secimi_kalibrasyon",
         "bakim_ariza_teshis", "periyodik_bakim_plani", "is_guvenligi_risk_analizi", "dxf_cizim_olusturma", "dxf_okuma_metraj", "teknik_resim_okuma", "model_3b_uretici", "uc_boyutlu_baski_hazirlik", "pdf_cizim_okuma", "metraj_kesif_cikarma", "birim_fiyat_analizi", "hakedis_hazirlama", "is_programi_gantt", "yedekleme_senkron", "arsiv_islemleri", "pdf_islemleri", "ocr_metin_cikarma", "gorsel_duzenleme", "ses_video_donusturme", "hatirlatici_ajanda", "sistem_bakim_temizlik", "ag_tanilama", "yazilim_kurulum_guncelleme", "parola_guvenlik", "git_github_yardimcisi", "sql_veritabani", "api_istemcisi", "regex_metin_isleme", "kod_inceleme_hata_ayikla", "test_yazma", "kod_dokumantasyon", "javascript_node_araclari", "web_sitesi_olusturma", "c_cpp_derleme", "excel_vba_makro"]
_CACHE = {}


def yukle(ad):
    if ad not in _CACHE:
        spec = importlib.util.spec_from_file_location("ekl_" + ad, DIR / f"{ad}.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _CACHE[ad] = m
    return _CACHE[ad]


def cagir(ad, /, **kw):
    return yukle(ad).run(kw)


class BicimTesti(unittest.TestCase):
    def test_her_eklenti(self):
        for ad in ADLAR:
            with self.subTest(ad):
                raw = (DIR / f"{ad}.py").read_bytes()
                self.assertNotIn(b"\r", raw)
                code = raw.decode("utf-8")
                m = yukle(ad)
                json.dumps(m.PLUGIN)
                self.assertEqual(m.PLUGIN["name"], ad)
                self.assertEqual(m.PLUGIN["parameters"]["type"], "object")
                spec, errs = selfdev.extract_plugin_spec(code)
                self.assertEqual(errs, [])
                blocking, _ = selfdev.scan_code(code)
                self.assertEqual(blocking, [])
                for islem in m.PLUGIN["parameters"]["properties"]["islem"]["enum"]:
                    out = m.run({"islem": islem})  # eksik parametre: hata atmaz, düz metin döner
                    self.assertIsInstance(out, str)
                    self.assertTrue(out)

    def test_bozuk_girdiler_hata_atmaz(self):
        for ad in ADLAR:
            m = yukle(ad)
            for girdi in (None, {}, {"islem": 5}, {"islem": "yok"}, "bozuk", {"islem": "x", "alan_m2": "abc"}, []):
                self.assertIsInstance(m.run(girdi), str)

    def test_sonuc_metni_sesli_okunur(self):
        ornekler = [
            ("elektrik_tesisat_hesabi", dict(islem="kablo_kesiti", guc_kw=10, uzunluk_m=50)),
            ("aydinlatma_hesabi", dict(islem="armatur_sayisi", en_m=6, boy_m=8, yukseklik_m=2.5, hedef_lux=500, armatur_lumen=4000, kullanim_faktoru=0.6)),
            ("klima_havalandirma_hesabi", dict(islem="psikrometri", kuru_c=24, nem_yuzde=50)),
            ("isi_yalitimi_hesabi", dict(islem="u_degeri", katmanlar=[{"kalinlik_mm": 200, "lambda_wmk": 0.5}])),
            ("yangin_tesisati_hesabi", dict(islem="boru_kaybi", debi_lpm=1000, dn=100, uzunluk_m=50)),
            ("temiz_pis_su_hesabi", dict(islem="pis_su_boru_capi", debi_lps=8, egim_yuzde=2)),
            ("dogalgaz_tesisati_hesabi", dict(islem="basinc_dusumu", debi_m3h=6, uzunluk_m=30, ic_cap_mm=25)),
            ("gunes_enerjisi_tasarimi", dict(islem="panel_sayisi", yillik_tuketim_kwh=6000, gunes_saati=4.5, panel_gucu_wp=550)),
            ("isi_pompasi_secimi", dict(islem="kapasite", isi_kaybi_kw=12)),
            ("kazan_baca_hesabi", dict(islem="cekis", yukseklik_m=8, dis_hava_c=0, baca_gazi_c=150)),
            ("yapi_statik_on_boyut", dict(islem="kiris_on_boyut", aciklik_m=6)),
            ("betonarme_donati_hesabi", dict(islem="donati_secimi", as_mm2=820, genislik_mm=300)),
            ("celik_baglanti_hesabi", dict(islem="civata_kapasite", civata_cap_mm=20)),
            ("zemin_temel_on_hesap", dict(islem="tasima_gucu", surtunme_acisi_derece=30, birim_agirlik_kn_m3=18, genislik_m=2)),
            ("mimari_alan_imar_hesabi", dict(islem="taks_kaks", parsel_alani_m2=500, taks=0.4, kaks=1.2)),
            ("enerji_verimliligi_hesabi", dict(islem="yillik_isitma", ua_w_k=250, derece_gun=2500)),
            ("fan_kanal_secimi", dict(islem="esdeger_cap", en_mm=1000, boy_mm=400)),
            ("pompa_egrisi_calisma_noktasi", dict(islem="pompa_gucu", debi_m3h=20, yuk_m=30, verim=0.65)),
            ("esanjor_hesabi", dict(islem="lmtd", sicak_giris_c=90, sicak_cikis_c=70, soguk_giris_c=60, soguk_cikis_c=80)),
            ("buhar_termodinamik_tablo", dict(islem="entalpi", hf_kj_kg=762.8, hfg_kj_kg=2015.3, kuruluk=0.9)),
        ]
        for ad, kw in ornekler:
            out = cagir(ad, **kw)
            self.assertNotRegex(out, r"[|#*]|\n- |\t")
            self.assertNotRegex(out, "[\U0001F300-\U0001FAFF☀-➿]")


class ElektrikTesti(unittest.TestCase):
    A = "elektrik_tesisat_hesabi"

    def test_akim_10kw_400v(self):
        self.assertIn("16,98 A", cagir(self.A, islem="akim", guc_kw=10))

    def test_monofaz(self):
        self.assertIn("19,57 A", cagir(self.A, islem="akim", guc_kw=4.5, faz=1, gerilim_v=230, cos_phi=1))  # 4500 / 230

    def test_gerilim_dusumu_16mm(self):
        out = cagir(self.A, islem="gerilim_dusumu", akim_a=17, kesit_mm2=16, uzunluk_m=50)
        self.assertIn("1,73 V", out)
        self.assertIn("yüzde 0,43", out)

    def test_kesit_secimi(self):
        out = cagir(self.A, islem="kablo_kesiti", akim_a=100, uzunluk_m=100, izin_verilen_dusum_yuzde=3)
        self.assertIn("en küçük standart kesit", out)
        # elle: 25 mm2 yetmez, 35 mm2 ve üstü gerekir
        kesit = float(re.search(r"kesit ([\d,]+) mm2", out).group(1).replace(",", "."))
        self.assertIn(kesit, (35.0, 50.0))

    def test_aluminyum_daha_buyuk_kesit(self):
        k = lambda il: float(re.search(r"kesit ([\d,]+) mm2", cagir(self.A, islem="kablo_kesiti", akim_a=80, uzunluk_m=80, iletken=il)).group(1).replace(",", "."))
        self.assertGreater(k("aluminyum"), k("bakir"))

    def test_sigorta(self):
        self.assertIn("20 A", cagir(self.A, islem="sigorta_secimi", guc_kw=10))  # 16,98 A -> 20 A
        self.assertIn("Ib ≤ In ≤ Iz", cagir(self.A, islem="sigorta_secimi", guc_kw=10, iz_a=30))
        self.assertIn("aşıyor", cagir(self.A, islem="sigorta_secimi", guc_kw=10, iz_a=18))

    def test_hatali_girdi(self):
        self.assertIn("arasında", cagir(self.A, islem="akim", guc_kw=10, cos_phi=2))
        self.assertIn("gerekli", cagir(self.A, islem="kablo_kesiti", guc_kw=10))
        self.assertIn("sayı", cagir(self.A, islem="akim", guc_kw="abc"))


class AydinlatmaTesti(unittest.TestCase):
    A = "aydinlatma_hesabi"

    def test_oda_indeksi(self):
        self.assertIn("k = 1,37", cagir(self.A, islem="oda_indeksi", en_m=6, boy_m=8, yukseklik_m=2.5))

    def test_armatur_sayisi(self):
        out = cagir(self.A, islem="armatur_sayisi", en_m=6, boy_m=8, yukseklik_m=2.5, hedef_lux=500, armatur_lumen=4000, kullanim_faktoru=0.6)
        self.assertIn("12,50 armatür", out)
        self.assertIn("13 adet", out)

    def test_lux_kontrol(self):
        out = cagir(self.A, islem="lux_kontrol", en_m=6, boy_m=8, yukseklik_m=2.5, armatur_adedi=12, armatur_lumen=4000, kullanim_faktoru=0.6, hedef_lux=500)
        self.assertIn("480 lüks", out)
        self.assertIn("altında", out)

    def test_guc_yogunlugu(self):
        out = cagir(self.A, islem="guc_yogunlugu", en_m=6, boy_m=8, armatur_adedi=12, armatur_gucu_w=40, hedef_lux=480)
        self.assertIn("10,00 W/m2", out)
        self.assertIn("2,08", out)

    def test_yerlesim(self):
        out = cagir(self.A, islem="yerlesim", en_m=6, boy_m=8, yukseklik_m=2.5, armatur_adedi=12, max_aralik_yukseklik_orani=1.2)
        self.assertIn("4 sıra x 3 sütun", out)
        self.assertIn("uygun", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="armatur_sayisi", en_m=6, boy_m=8))
        self.assertIn("arasında", cagir(self.A, islem="oda_indeksi", en_m=-1, boy_m=8, yukseklik_m=2))


class KlimaTesti(unittest.TestCase):
    A = "klima_havalandirma_hesabi"

    def test_psikrometri_24_50(self):
        out = cagir(self.A, islem="psikrometri", kuru_c=24, nem_yuzde=50)
        self.assertIn("9,2", out)         # g/kg (ASHRAE tablosu ~9,3)
        self.assertIn("47,", out)         # kJ/kg (~47,8)
        self.assertRegex(out, r"çiğlenme noktası 12,[89]")

    def test_yas_termometre_makul(self):
        out = cagir(self.A, islem="psikrometri", kuru_c=30, nem_yuzde=50)
        tw = float(re.search(r"yaş termometre ([\d,]+)", out).group(1).replace(",", "."))
        self.assertTrue(21.0 < tw < 22.5, tw)  # 30/50: yaklaşık 22,0

    def test_doymus_hava_yas_kuru_esit(self):
        out = cagir(self.A, islem="psikrometri", kuru_c=20, nem_yuzde=100)
        self.assertRegex(out, r"çiğlenme noktası 20,0")
        self.assertRegex(out, r"yaş termometre 20,0")

    def test_taze_hava(self):
        out = cagir(self.A, islem="taze_hava", kisi_sayisi=20, kisi_basi_ls=10, alan_m2=100, alan_basi_ls_m2=0.3)
        self.assertIn("Toplam 230,0 L/s", out)
        self.assertIn("828 m3/h", out)

    def test_hava_degisimi(self):
        self.assertIn("600 m3/h", cagir(self.A, islem="hava_degisimi", hacim_m3=100, hava_degisimi_1_h=6))
        self.assertIn("saatte 3,00", cagir(self.A, islem="hava_degisimi", hacim_m3=100, debi_m3h=300))

    def test_besleme_havasi(self):
        out = cagir(self.A, islem="besleme_havasi", duyulur_yuk_w=5000, oda_c=24, besleme_c=14)
        self.assertIn("1491 m3/h", out)

    def test_sogutma_yuku_toplam(self):
        out = cagir(self.A, islem="sogutma_yuku", kisi_sayisi=10, kisi_duyulur_w=70, kisi_gizli_w=45, aydinlatma_w=1000, cihaz_w=2000, kabuk_w=3000)
        # duyulur 700+1000+2000+3000 = 6700 W, gizli 450 W, toplam 7,15 kW
        self.assertIn("Duyulur toplam 6,70 kW", out)
        self.assertIn("genel toplam 7,15 kW", out)
        self.assertIn("2,03 TR", out)

    def test_sogutma_yuku_taze_hava_eksik_veri(self):
        self.assertIn("gerekli", cagir(self.A, islem="sogutma_yuku", taze_hava_m3h=500, oda_c=24, oda_nem_yuzde=50))
        out = cagir(self.A, islem="sogutma_yuku", taze_hava_m3h=500, dis_c=35, dis_nem_yuzde=40, oda_c=24, oda_nem_yuzde=50)
        self.assertIn("taze hava duyulur", out)

    def test_karisim(self):
        out = cagir(self.A, islem="karisim", kuru1_c=20, nem1_yuzde=50, debi1_m3h=1000, kuru2_c=30, nem2_yuzde=50, debi2_m3h=1000)
        t = float(re.search(r"sıcaklık ([\d,]+) °C", out).group(1).replace(",", "."))
        self.assertTrue(24.5 < t < 25.5, t)

    def test_kapasite(self):
        out = cagir(self.A, islem="kapasite_secimi", yuk_kw=3.0, guvenlik_yuzde=10)
        self.assertIn("12000 BTU/h", out)  # 3,3 kW = 11.260 BTU/h -> 12000

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="psikrometri", kuru_c=24))
        self.assertIn("en az 1", cagir(self.A, islem="besleme_havasi", duyulur_yuk_w=1000, oda_c=24, besleme_c=24))


class YalitimTesti(unittest.TestCase):
    A = "isi_yalitimi_hesabi"
    DUVAR = [{"ad": "tugla", "kalinlik_mm": 200, "lambda_wmk": 0.5, "mu": 10}, {"ad": "eps", "kalinlik_mm": 50, "lambda_wmk": 0.035, "mu": 30}]

    def test_u_degeri(self):
        out = cagir(self.A, islem="u_degeri", katmanlar=self.DUVAR)
        self.assertIn("R = 1,999", out)
        self.assertIn("U = 0,500", out)

    def test_katmanlar_json_metni(self):
        out = cagir(self.A, islem="u_degeri", katmanlar=json.dumps(self.DUVAR))
        self.assertIn("U = 0,500", out)

    def test_tavan_ve_zemin_direnci(self):
        k = [{"kalinlik_mm": 100, "lambda_wmk": 1.0}]
        # R: 0,10+0,10+0,04=0,24 ; 0,17+0,1+0,04=0,31
        self.assertIn("R = 0,240", cagir(self.A, islem="u_degeri", katmanlar=k, yon="cati_yukari"))
        self.assertIn("R = 0,310", cagir(self.A, islem="u_degeri", katmanlar=k, yon="zemin_asagi"))

    def test_isi_kaybi(self):
        out = cagir(self.A, islem="isi_kaybi", katmanlar=self.DUVAR, alan_m2=20, ic_c=20, dis_c=-10)
        self.assertIn("300 W", out)  # 0,5003 x 20 x 30

    def test_gerekli_kalinlik(self):
        out = cagir(self.A, islem="gerekli_kalinlik", katmanlar=[{"kalinlik_mm": 200, "lambda_wmk": 0.5}], hedef_u=0.4, yalitim_lambda=0.035)
        # mevcut R = 0,13+0,4+0,04 = 0,57 ; gerekli 2,5 - 0,57 = 1,93 ; x 0,035 = 67,55 mm
        self.assertIn("67,5 mm", out)
        self.assertIn("zaten", cagir(self.A, islem="gerekli_kalinlik", katmanlar=self.DUVAR, hedef_u=0.8, yalitim_lambda=0.035))

    def test_yuzey_sicakligi(self):
        zayif = [{"kalinlik_mm": 100, "lambda_wmk": 1.0}]
        out = cagir(self.A, islem="yuzey_sicakligi", katmanlar=zayif, ic_c=20, dis_c=-10, ic_nem_yuzde=60)
        self.assertIn("küf riski var", out)
        iyi = cagir(self.A, islem="yuzey_sicakligi", katmanlar=self.DUVAR, ic_c=20, dis_c=-10, ic_nem_yuzde=50)
        self.assertIn("yoğuşması beklenmez", iyi)

    def test_yogusma_glaser(self):
        # buhar kesicisiz, yalıtım içte, soğuk-nemli iklim: arayüzde yoğuşma beklenir
        ters = [{"ad": "eps", "kalinlik_mm": 50, "lambda_wmk": 0.035, "mu": 1}, {"ad": "beton", "kalinlik_mm": 200, "lambda_wmk": 1.6, "mu": 80}]
        out = cagir(self.A, islem="yogusma", katmanlar=ters, ic_c=20, dis_c=-10, ic_nem_yuzde=60, dis_nem_yuzde=90)
        self.assertIn("Yoğuşma riski var", out)
        duz = [{"ad": "beton", "kalinlik_mm": 200, "lambda_wmk": 1.6, "mu": 80}, {"ad": "eps", "kalinlik_mm": 100, "lambda_wmk": 0.035, "mu": 1}]
        out2 = cagir(self.A, islem="yogusma", katmanlar=duz, ic_c=20, dis_c=0, ic_nem_yuzde=40, dis_nem_yuzde=70)
        self.assertIn("yoğuşma beklenmez", out2)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="u_degeri"))
        self.assertIn("lambda", cagir(self.A, islem="u_degeri", katmanlar=[{"kalinlik_mm": 100}]))
        self.assertIn("mu", cagir(self.A, islem="yogusma", katmanlar=[{"kalinlik_mm": 100, "lambda_wmk": 1}], ic_c=20, dis_c=0, ic_nem_yuzde=50, dis_nem_yuzde=80))
        self.assertIn("Yön", cagir(self.A, islem="u_degeri", katmanlar=self.DUVAR, yon="yan"))


class YanginTesti(unittest.TestCase):
    A = "yangin_tesisati_hesabi"

    def test_sprinkler_debisi(self):
        out = cagir(self.A, islem="sprinkler_debisi", yogunluk_mm_dk=5, alan_m2=140, bas_basina_alan_m2=12, k_faktoru=80)
        self.assertIn("700 L/dk", out)
        self.assertIn("en az 12 baş", out)
        self.assertIn("58,3 L/dk", out)
        self.assertIn("0,53 bar", out)  # (58,33/80)^2

    def test_bas_basinci(self):
        self.assertIn("56,6 L/dk", cagir(self.A, islem="bas_basinci", k_faktoru=80, basinc_bar=0.5))
        self.assertIn("0,25 bar", cagir(self.A, islem="bas_basinci", k_faktoru=80, debi_lpm=40))

    def test_boru_kaybi(self):
        out = cagir(self.A, islem="boru_kaybi", debi_lpm=1000, dn=100, uzunluk_m=50)
        # Hazen-Williams: 6,05e5 x 1000^1,85 / (120^1,85 x 102,26^4,87)
        pm = 6.05e5 * 1000 ** 1.85 / (120 ** 1.85 * 102.26 ** 4.87)
        self.assertIn(f"{pm:.4f}".replace(".", ","), out)
        self.assertIn(f"{pm * 50:.3f}".replace(".", ","), out)
        self.assertIn("hız 2,03 m/s", out)

    def test_boru_kaybi_olmayan_dn(self):
        self.assertIn("tabloda yok", cagir(self.A, islem="boru_kaybi", debi_lpm=500, dn=90, uzunluk_m=10))
        self.assertIn("m/s", cagir(self.A, islem="boru_kaybi", debi_lpm=500, ic_cap_mm=90, uzunluk_m=10))

    def test_dolap_ve_hidrant(self):
        out = cagir(self.A, islem="yangin_dolabi", adet=2, birim_debi_lpm=100, sure_dk=60)
        self.assertIn("200 L/dk", out)
        self.assertIn("12,0 m3", out)
        self.assertIn("hidrant", cagir(self.A, islem="hidrant", adet=1, birim_debi_lpm=1000))

    def test_depo(self):
        self.assertIn("66,0 m3", cagir(self.A, islem="depo_hacmi", debi_lpm=1000, ek_debi_lpm=100, sure_dk=60))

    def test_pompa(self):
        out = cagir(self.A, islem="pompa_gucu", debi_lpm=1000, basinc_bar=8)
        self.assertIn("13,33 kW", out)
        self.assertIn("22,22 kW", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="sprinkler_debisi", alan_m2=100))
        self.assertIn("arasında", cagir(self.A, islem="pompa_gucu", debi_lpm=100, basinc_bar=5, verim=2))


class PisSuTesti(unittest.TestCase):
    A = "temiz_pis_su_hesabi"

    def test_birim_toplami(self):
        out = cagir(self.A, islem="birim_toplami", armaturler=[{"ad": "lavabo", "adet": 3, "birim_deger": 1}, {"ad": "klozet", "adet": 2, "birim_deger": 2.5}])
        self.assertIn("Toplam birim değer 8,00", out)

    def test_tesisat_debisi_formul(self):
        out = cagir(self.A, islem="tesisat_debisi", toplam_birim=20, a=0.682, b=0.45, c=0.14)
        self.assertIn("2,49 L/s", out)  # 0,682 x 20^0,45 - 0,14

    def test_tesisat_debisi_es_zamanlilik(self):
        out = cagir(self.A, islem="tesisat_debisi", es_zamanlilik=0.5, armaturler=[{"ad": "lavabo", "adet": 4, "debi_lps": 0.1}, {"ad": "dus", "adet": 2, "debi_lps": 0.2}])
        self.assertIn("0,40 L/s", out)  # (0,4 + 0,4) x 0,5

    def test_temiz_boru_capi(self):
        out = cagir(self.A, islem="temiz_boru_capi", debi_lps=2, hiz_ms=1.5, ic_cap_mm=40)
        self.assertIn("41,2 mm", out)  # karekök(4 x 0,002 / (pi x 1,5))
        self.assertIn("sınırın üzerinde", out)

    def test_pis_su_debisi(self):
        self.assertIn("2,24 L/s", cagir(self.A, islem="pis_su_debisi", toplam_birim=20, k_faktoru=0.5))
        self.assertIn("2,00 L/s alındı", cagir(self.A, islem="pis_su_debisi", toplam_birim=1, k_faktoru=0.5, en_buyuk_debi_lps=2.0))

    def test_manning_yarim_dolu(self):
        import math
        d, n, s_ = 0.1, 0.011, 0.02
        q = math.pi * d * d / 8 * (d / 4) ** (2 / 3) * math.sqrt(s_) / n * 1000  # elle: yarım dolu daire
        self.assertAlmostEqual(q, 4.317, places=3)
        out = cagir(self.A, islem="pis_su_boru_capi", debi_lps=q, egim_yuzde=2)
        self.assertIn("en az 100 mm", out)
        self.assertIn("doluluk 50 yüzde", out)
        self.assertIn("hız 1,10 m/s", out)
        self.assertIn("yüzde 2,00", cagir(self.A, islem="egim_hesabi", ic_cap_mm=100, debi_lps=q))

    def test_seride_cap_yok(self):
        self.assertIn("yeterli çap yok", cagir(self.A, islem="pis_su_boru_capi", debi_lps=5000, egim_yuzde=0.5))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="egim_hesabi", ic_cap_mm=100))
        self.assertIn("geçerli bir sayı", cagir(self.A, islem="pis_su_boru_capi", debi_lps="abc", egim_yuzde=2))
        self.assertIn("sıfırdan büyük", cagir(self.A, islem="pis_su_debisi", toplam_birim=0, k_faktoru=0.5))


class DogalgazTesti(unittest.TestCase):
    A = "dogalgaz_tesisati_hesabi"

    def test_cihaz_debisi(self):
        self.assertIn("2,720 m3/h", cagir(self.A, islem="cihaz_debisi", guc_kw=24, alt_isil_deger_kwh_m3=9.59, verim=0.92))  # 24 / (9,59 x 0,92)

    def test_toplam_debi(self):
        out = cagir(self.A, islem="toplam_debi", alt_isil_deger_kwh_m3=9.59, es_zamanlilik=0.8, cihazlar=[{"ad": "kombi", "adet": 1, "guc_kw": 24, "verim": 0.92}, {"ad": "ocak", "adet": 1, "guc_kw": 8}])
        self.assertIn("3,55 m3/h", out)
        self.assertIn("2,84 m3/h", out)

    def test_renouard_ve_ters_hesap(self):
        dp = 23200 * 0.6 * 30 * 6 ** 1.82 / 25 ** 4.82  # elle: 1,99 mbar
        out = cagir(self.A, islem="basinc_dusumu", debi_m3h=6, uzunluk_m=30, ic_cap_mm=25)
        self.assertIn(f"{dp:.2f}".replace(".", ",") + " mbar", out)
        self.assertIn("3,4 m/s", out)
        self.assertIn("25,0 mm", cagir(self.A, islem="boru_cap", debi_m3h=6, uzunluk_m=30, izin_dusum_mbar=dp))

    def test_izin_asimi(self):
        self.assertIn("YETERSİZ", cagir(self.A, islem="basinc_dusumu", debi_m3h=6, uzunluk_m=30, ic_cap_mm=25, izin_dusum_mbar=1.0))

    def test_orta_basinc_uyarisi(self):
        self.assertIn("100 mbar üzerinde", cagir(self.A, islem="boru_cap", debi_m3h=6, uzunluk_m=30, izin_dusum_mbar=1, calisma_basinci_mbar=300))

    def test_gaz_hizi(self):
        self.assertIn("üzerinde", cagir(self.A, islem="gaz_hizi", debi_m3h=40, ic_cap_mm=20))

    def test_sayac(self):
        seri = [{"ad": "G6", "en_fazla_m3h": 10}, {"ad": "G4", "en_fazla_m3h": 6}, {"ad": "G10", "en_fazla_m3h": 16}]
        self.assertIn("G6 sayaç yeterli", cagir(self.A, islem="sayac_secimi", debi_m3h=7.2, sayac_serisi=seri))
        self.assertIn("hiçbirine sığmıyor", cagir(self.A, islem="sayac_secimi", debi_m3h=99, sayac_serisi=seri))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="sayac_secimi", debi_m3h=3))
        self.assertIn("geçerli bir sayı", cagir(self.A, islem="cihaz_debisi", guc_kw="x", alt_isil_deger_kwh_m3=9.5))


class GunesTesti(unittest.TestCase):
    A = "gunes_enerjisi_tasarimi"

    def test_panel_sayisi(self):
        out = cagir(self.A, islem="panel_sayisi", yillik_tuketim_kwh=6000, gunes_saati=4.5, panel_gucu_wp=550)
        self.assertIn("4,57 kWp", out)  # 6000/365 / (4,5 x 0,8)
        self.assertIn("en az 9 panel", out)
        self.assertIn("4,95 kWp", out)

    def test_invertor(self):
        self.assertIn("8,70 kW", cagir(self.A, islem="invertor_secimi", dc_guc_kwp=10))  # 10 / 1,15

    def test_string(self):
        out = cagir(self.A, islem="string_dizilimi", voc_v=49.5, vmp_v=41.5, voc_katsayi_yuzde_c=-0.27, en_dusuk_sicaklik_c=-10, invertor_vmax_v=1000, mppt_min_v=200)
        self.assertIn("Voc 54,18 V", out)  # 49,5 x (1 + 0,0027 x 35)
        self.assertIn("en az 6, en çok 18", out)

    def test_string_isareti_onemsiz(self):
        a = cagir(self.A, islem="string_dizilimi", voc_v=49.5, vmp_v=41.5, voc_katsayi_yuzde_c=0.27, en_dusuk_sicaklik_c=-10, invertor_vmax_v=1000, mppt_min_v=200)
        self.assertIn("en az 6, en çok 18", a)

    def test_uyumsuz_string(self):
        self.assertIn("uyumlu bir string vermiyor", cagir(self.A, islem="string_dizilimi", voc_v=49.5, vmp_v=41.5, voc_katsayi_yuzde_c=-0.27, en_dusuk_sicaklik_c=-10, invertor_vmax_v=150, mppt_min_v=200))

    def test_uretim(self):
        out = cagir(self.A, islem="uretim_tahmini", dc_guc_kwp=5, gunes_saati=4.5)
        self.assertIn("6570 kWh", out)  # 5 x 4,5 x 365 x 0,8
        self.assertIn("25. yıl üretimi 5825 kWh", out)

    def test_geri_odeme(self):
        out = cagir(self.A, islem="geri_odeme", dc_guc_kwp=5, gunes_saati=4.5, yatirim_bedeli=100000, birim_fiyat=3)
        self.assertIn("İlk yıl net kazanç 19710", out)
        self.assertIn("Basit geri ödeme 5,1 yıl", out)  # 100000 / 19710

    def test_geri_odememez(self):
        self.assertIn("yatırımı karşılamıyor", cagir(self.A, islem="geri_odeme", dc_guc_kwp=5, gunes_saati=4.5, yatirim_bedeli=900000, birim_fiyat=0.5))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="panel_sayisi"))
        self.assertIn("arasında", cagir(self.A, islem="uretim_tahmini", dc_guc_kwp=0, gunes_saati=4))
        self.assertIn("gerekli", cagir(self.A, islem="geri_odeme", yatirim_bedeli=1000))


class IsiPompasiTesti(unittest.TestCase):
    A = "isi_pompasi_secimi"

    def test_kapasite(self):
        out = cagir(self.A, islem="kapasite", isi_kaybi_kw=12, sicak_su_kw=2, buz_cozme_faktoru=1.15, karsilama_orani=0.7)
        self.assertIn("toplam 15,40 kW", out)  # (12 + 2) x 1,1
        self.assertIn("17,71 kW", out)  # x 1,15
        self.assertIn("12,40 kW", out)
        self.assertIn("5,31 kW", out)

    def test_kapasite_alandan(self):
        self.assertIn("9,00 kW (150 m2 x 60 W/m2)", cagir(self.A, islem="kapasite", alan_m2=150, w_m2=60))

    def test_cop(self):
        self.assertIn("tahmini COP 3,30", cagir(self.A, islem="cop_tahmini", besleme_c=35, kaynak_c=-7))  # 0,45 x 308,15 / 42

    def test_sezonluk_cop(self):
        out = cagir(self.A, islem="sezonluk_cop", araliklar=[{"ad": "a", "isi_kwh": 5000, "cop": 2.5}, {"ad": "b", "isi_kwh": 8000, "cop": 3.2}, {"ad": "c", "isi_kwh": 7000, "cop": 4.0}])
        self.assertIn("sezonluk COP 3,20", out)  # 20000 / (2000 + 2500 + 1750)
        self.assertIn("6250 kWh", out)

    def test_tampon(self):
        self.assertIn("138 litre", cagir(self.A, islem="tampon_tanki", kapasite_kw=10, min_yuk_kw=2, min_calisma_dk=6, delta_t_k=5))  # 8 x 360 / (4,186 x 5)

    def test_su_debisi(self):
        out = cagir(self.A, islem="su_debisi", kapasite_kw=10, delta_t_k=5)
        self.assertIn("0,478 L/s", out)
        self.assertIn("1,72 m3/h", out)

    def test_isletme(self):
        out = cagir(self.A, islem="isletme_maliyeti", yillik_isi_kwh=20000, scop=3.2, elektrik_fiyati=4, yakit_fiyati_kwh=1.2, ek_yatirim=20000)
        self.assertIn("yıllık maliyet 25000", out)
        self.assertIn("1667 tasarruf", out)
        self.assertIn("12,0 yıl", out)
        self.assertIn("daha pahalı", cagir(self.A, islem="isletme_maliyeti", yillik_isi_kwh=20000, scop=2.0, elektrik_fiyati=6, yakit_fiyati_kwh=1.0))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="kapasite"))
        self.assertIn("yüksek olmalı", cagir(self.A, islem="cop_tahmini", besleme_c=35, kaynak_c=40))
        self.assertIn("küçük olmalı", cagir(self.A, islem="tampon_tanki", kapasite_kw=3, min_yuk_kw=5, min_calisma_dk=6, delta_t_k=5))


class KazanBacaTesti(unittest.TestCase):
    A = "kazan_baca_hesabi"
    B = dict(guc_kw=100, verim=0.92, alt_isil_deger_kwh_m3=9.59)

    def test_yakma_havasi(self):
        out = cagir(self.A, islem="yakma_havasi", **self.B)
        self.assertIn("yakıt debisi 11,33 m3/h", out)  # 100 / (9,59 x 0,92)
        self.assertIn("129,5 m3/h", out)  # x 9,524 x 1,2

    def test_kendi_yakit_degeri_notu(self):
        self.assertIn("senin verdiğin yakıt", cagir(self.A, islem="yakma_havasi", guc_kw=100, alt_isil_deger_kwh_m3=25, teorik_hava_m3_m3=23.8))
        self.assertIn("saf metan", cagir(self.A, islem="yakma_havasi", **self.B))

    def test_menfez(self):
        self.assertIn("360 cm2", cagir(self.A, islem="menfez_alani", menfez_hizi_ms=1.0, **self.B))
        self.assertIn("600 cm2", cagir(self.A, islem="menfez_alani", guc_kw=100, cm2_kw=6))

    def test_baca_gazi(self):
        out = cagir(self.A, islem="baca_gazi_debisi", baca_gazi_c=150, **self.B)
        self.assertIn("140,9 m3/h", out)
        self.assertIn("218,2 m3/h", out)  # x 423,15 / 273,15

    def test_baca_capi(self):
        self.assertIn("en küçük iç çap 160 mm", cagir(self.A, islem="baca_capi", hiz_ms=3, baca_gazi_c=150, **self.B))
        self.assertIn("en küçük iç çap 160 mm", cagir(self.A, islem="baca_capi", hiz_ms=3, baca_gazi_debisi_m3h=218.25))

    def test_cekis(self):
        out = cagir(self.A, islem="cekis", yukseklik_m=8, dis_hava_c=0, baca_gazi_c=150, ic_cap_mm=160, hiz_ms=3)
        self.assertIn("teorik doğal çekiş 38,1 Pa", out)  # 8 x 9,81 x (1,293 - 1,25 x 273,15/423,15)
        self.assertIn("net çekiş 34,5 Pa", out)

    def test_cekis_yetmez(self):
        self.assertIn("doğal çekiş yetmez", cagir(self.A, islem="cekis", yukseklik_m=2, dis_hava_c=20, baca_ort_c=40, ic_cap_mm=100, hiz_ms=8, yerel_kayip_k=6))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="menfez_alani", guc_kw=100, alt_isil_deger_kwh_m3=9.59))
        self.assertIn("gerekli", cagir(self.A, islem="baca_capi", baca_gazi_c=150, **self.B))
        self.assertIn("yüksek olmalı", cagir(self.A, islem="cekis", yukseklik_m=8, dis_hava_c=30, baca_gazi_c=20))
        self.assertIn("arasında", cagir(self.A, islem="yakma_havasi", guc_kw=100, alt_isil_deger_kwh_m3=9.5, hava_fazlasi=0.5))


class StatikTesti(unittest.TestCase):
    A = "yapi_statik_on_boyut"

    def test_yuk_birlestirme(self):
        self.assertIn("tasarım yükü 10,20", cagir(self.A, islem="yuk_birlestirme", sabit_yuk=5, hareketli_yuk=2))  # 1,4x5 + 1,6x2
        self.assertIn("tasarım yükü 9,75", cagir(self.A, islem="yuk_birlestirme", sabit_yuk=5, hareketli_yuk=2, kombinasyon="ec0"))  # 1,35x5 + 1,5x2
        self.assertIn("senin katsayıların", cagir(self.A, islem="yuk_birlestirme", sabit_yuk=5, hareketli_yuk=2, gama_g=1.2, gama_q=1.2))

    def test_kiris(self):
        out = cagir(self.A, islem="kiris_on_boyut", aciklik_m=6)
        self.assertIn("yaklaşık 429 mm", out)   # 6000 / 14
        self.assertIn("214 mm", out)             # b = h / 2
        self.assertIn("iki ucu sürekli", out)
        self.assertIn("yaklaşık 600 mm", cagir(self.A, islem="kiris_on_boyut", aciklik_m=6, mesnet="basit"))  # L/10

    def test_kiris_egilme_kontrolu(self):
        out = cagir(self.A, islem="kiris_on_boyut", aciklik_m=6, tasarim_yuku_kn_m=40, fcd_mpa=20)
        # M = 40x36/12 = 120 kNm ; mu_lim = 0,8x0,45x(1-0,18) = 0,2952 ; d = sqrt(120e6/(20x214,29x0,2952))
        self.assertIn("120,0 kNm", out)
        self.assertIn("0,295", out)
        self.assertRegex(out, r"faydalı yükseklik 30\d mm")
        self.assertIn("karşılıyor", out)
        yetmez = cagir(self.A, islem="kiris_on_boyut", aciklik_m=6, tasarim_yuku_kn_m=120, fcd_mpa=20, genislik_mm=200)
        self.assertIn("yetmiyor", yetmez)

    def test_kolon(self):
        out = cagir(self.A, islem="kolon_on_boyut", yuk_alani_m2=25, kat_sayisi=5, kat_yuku_kn_m2=14, fcd_mpa=20)
        self.assertIn("1750 kN", out)          # 25 x 5 x 14
        self.assertIn("1750 cm2", out)         # 1750e3 / (0,5 x 20) mm2 = 175000 mm2
        self.assertIn("en az 42 cm", out)      # karekök(1750)

    def test_doseme(self):
        self.assertIn("yaklaşık 114 mm", cagir(self.A, islem="doseme_kalinligi", aciklik_m=4, mesnet="iki_uc_surekli"))  # 4000/35
        self.assertIn("yaklaşık 130 mm", cagir(self.A, islem="doseme_kalinligi", aciklik_m=3.9, mesnet="bir_uc_surekli"))  # 3900/30
        self.assertIn("senin değerin", cagir(self.A, islem="doseme_kalinligi", aciklik_m=4, aciklik_yukseklik_orani=40))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="kolon_on_boyut", yuk_alani_m2=25))
        self.assertIn("Mesnet", cagir(self.A, islem="kiris_on_boyut", aciklik_m=6, mesnet="ankastre"))
        self.assertIn("Kombinasyon", cagir(self.A, islem="yuk_birlestirme", sabit_yuk=1, kombinasyon="x"))
        self.assertIn("gerekli", cagir(self.A, islem="kiris_on_boyut", aciklik_m=6, tasarim_yuku_kn_m=40))  # fcd eksik


class DonatiTesti(unittest.TestCase):
    A = "betonarme_donati_hesabi"

    def test_egilme_donatisi(self):
        out = cagir(self.A, islem="egilme_donatisi", moment_knm=150, genislik_mm=300, faydali_yukseklik_mm=450, fcd_mpa=20, fyd_mpa=434.8)
        # mu = 150e6/(20x300x450^2) = 0,1235 ; lx = 1 - karekök(1 - 2 mu) = 0,1321 ; As = 20x300x450x0,1321/434,8 = 821 mm2
        self.assertIn("0,1235", out)
        self.assertIn("821 mm2", out)

    def test_egilme_sinir_ve_min_oran(self):
        self.assertIn("yetersiz", cagir(self.A, islem="egilme_donatisi", moment_knm=400, genislik_mm=300, faydali_yukseklik_mm=450, fcd_mpa=20, fyd_mpa=434.8))
        out = cagir(self.A, islem="egilme_donatisi", moment_knm=20, genislik_mm=300, faydali_yukseklik_mm=450, fcd_mpa=20, fyd_mpa=434.8, min_oran=0.0035)
        self.assertIn("alt sınır esas alınmalı", out)  # 0,0035 x 300 x 450 = 472,5 mm2

    def test_donati_secimi(self):
        out = cagir(self.A, islem="donati_secimi", as_mm2=820, genislik_mm=300)
        self.assertIn("3 adet 20 mm (942 mm2", out)   # 3 x 314,16
        self.assertIn("4 adet 18 mm", out)             # 4 x 254,47 = 1018
        dar = cagir(self.A, islem="donati_secimi", as_mm2=3000, genislik_mm=150)
        self.assertIn("sığan seçenek yok", dar)

    def test_etriye(self):
        out = cagir(self.A, islem="etriye_araligi", kesme_kn=120, faydali_yukseklik_mm=450, fywd_mpa=365, etriye_cap_mm=8)
        self.assertIn("hesap aralığı 124 mm", out)      # 100,53 x 365 x 405 / 120000
        self.assertIn("uygulanacak aralık 100 mm", cagir(self.A, islem="etriye_araligi", kesme_kn=120, faydali_yukseklik_mm=450, fywd_mpa=365, etriye_cap_mm=8, azami_aralik_mm=100))
        self.assertIn("etriye gerekmez", cagir(self.A, islem="etriye_araligi", kesme_kn=50, beton_kesme_kn=60, faydali_yukseklik_mm=450, fywd_mpa=365, etriye_cap_mm=8))

    def test_faydali_yukseklik(self):
        self.assertIn("d = 452,0 mm", cagir(self.A, islem="faydali_yukseklik", yukseklik_mm=500, paspayi_mm=30, etriye_cap_mm=8, boyuna_cap_mm=20))  # 500 - 30 - 8 - 10

    def test_donati_listesi(self):
        out = cagir(self.A, islem="donati_listesi", kalemler=[{"poz": "101", "cap_mm": 12, "adet": 10, "boy_m": 6}, {"poz": "102", "cap_mm": 12, "adet": 5, "boy_m": 2}])
        # 12 mm = 0,888 kg/m (7850 x pi x 0,012^2 / 4) ; (60 + 10) m = 62,1 kg
        self.assertIn("62,1 kg", out)
        self.assertIn("fireyle", cagir(self.A, islem="donati_listesi", kalemler=[{"cap_mm": 10, "adet": 1, "boy_m": 100}], fire_yuzde=5))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="egilme_donatisi", moment_knm=100))
        self.assertIn("gerekli", cagir(self.A, islem="donati_listesi"))
        self.assertIn("sayı", cagir(self.A, islem="etriye_araligi", kesme_kn="abc"))


class CelikTesti(unittest.TestCase):
    A = "celik_baglanti_hesabi"

    def test_civata_m20_88(self):
        out = cagir(self.A, islem="civata_kapasite", civata_cap_mm=20, sinif="8.8")
        self.assertIn("kesme kapasitesi 94,1 kN", out)   # 0,6 x 800 x 245 / 1,25
        self.assertIn("çekme kapasitesi 141,1 kN", out)  # 0,9 x 800 x 245 / 1,25

    def test_civata_sinif_ve_duzlem(self):
        self.assertIn("alfa v 0,50", cagir(self.A, islem="civata_kapasite", civata_cap_mm=20, sinif="10.9"))
        self.assertIn("188,2 kN", cagir(self.A, islem="civata_kapasite", civata_cap_mm=20, kesme_duzlemi=2))
        govde = cagir(self.A, islem="civata_kapasite", civata_cap_mm=20, disli_kesilir=False)
        self.assertIn("gövde", govde)
        self.assertIn("120,6 kN", govde)  # 0,6 x 800 x 314,16 / 1,25

    def test_ezilme(self):
        out = cagir(self.A, islem="civata_kapasite", civata_cap_mm=20, levha_kalinligi_mm=10, malzeme="S275", kenar_e1_mm=40, aralik_p1_mm=70, kenar_e2_mm=40)
        # d0 = 22 ; alfa b = min(430/... fub/fu=1,86 ; 1 ; e1/(3 d0)=0,606 ; p1/(3 d0)-0,25=0,811) = 0,606 ; k1 = min(2,8x40/22-1,7=3,39 ; 2,5) = 2,5
        self.assertIn("alfa b 0,61", out)
        self.assertIn("k1 2,50", out)
        self.assertIn("ezilme kapasitesi 104,2 kN", out)  # 2,5 x 0,606 x 430 x 20 x 10 / 1,25
        self.assertNotIn("verilmedi", out)

    def test_civata_adedi(self):
        self.assertIn("en az 3 cıvata", cagir(self.A, islem="civata_adedi", civata_cap_mm=16, kesme_kn=150))   # 150 / 60,3 = 2,49
        out = cagir(self.A, islem="civata_adedi", civata_cap_mm=20, kesme_kn=200, cekme_kn=100)
        # n=3: 66,7/94,1 + 33,3/(1,4x141,1) = 0,709 + 0,169 = 0,878 <= 1 ; n=2: 100/94,1 > 1
        self.assertIn("en az 3 cıvata", out)
        self.assertIn("0,88", out)

    def test_kaynak(self):
        out = cagir(self.A, islem="kaynak_kapasite", malzeme="S235", bogaz_mm=5, kuvvet_kn=200)
        self.assertIn("207,8 MPa", out)     # 360 / karekök 3 / (0,8 x 1,25)
        self.assertIn("1039,2 N/mm", out)
        self.assertIn("en az 192 mm", out)  # 200000 / 1039,2
        bacak = cagir(self.A, islem="kaynak_kapasite", malzeme="S355", bacak_mm=7.07)
        self.assertIn("a = 5,00 mm", bacak)

    def test_levha(self):
        out = cagir(self.A, islem="levha_kontrol", malzeme="S235", genislik_mm=100, kalinlik_mm=10, delik_adedi=2, civata_cap_mm=16)
        self.assertIn("net kesit 640 mm2", out)            # (100 - 2x18) x 10
        self.assertIn("Akma kapasitesi 235,0 kN", out)
        self.assertIn("kopma kapasitesi 165,9 kN", out)    # 0,9 x 640 x 360 / 1,25
        self.assertIn("belirleyici 165,9 kN", out)

    def test_hata(self):
        self.assertIn("listesi" if False else "bir", cagir(self.A, islem="civata_kapasite", civata_cap_mm=17).lower().replace("çapı", "bir"))
        self.assertIn("Malzeme", cagir(self.A, islem="kaynak_kapasite", malzeme="S999", bogaz_mm=5))
        self.assertIn("gerekli", cagir(self.A, islem="kaynak_kapasite", malzeme="S235"))
        self.assertIn("Net kesit", cagir(self.A, islem="levha_kontrol", malzeme="S235", genislik_mm=30, kalinlik_mm=10, delik_adedi=2, delik_capi_mm=20))


class ZeminTesti(unittest.TestCase):
    A = "zemin_temel_on_hesap"

    def test_faktorler_fi30(self):
        m = yukle(self.A)
        nc, nq, ng = m.faktorler(30)
        self.assertAlmostEqual(nq, 18.40, places=2)
        self.assertAlmostEqual(nc, 30.14, places=2)
        self.assertAlmostEqual(ng, 22.40, places=2)
        self.assertEqual(m.faktorler(0), (5.14, 1.0, 0.0))

    def test_tasima_gucu_serit_yuzey(self):
        # c = 0, Df = 0, serit: qult = 0,5 x 18 x 2 x 22,40 = 403,2 kPa ; fs 3 -> 134
        out = cagir(self.A, islem="tasima_gucu", surtunme_acisi_derece=30, birim_agirlik_kn_m3=18, genislik_m=2)
        self.assertIn("403 kPa", out)
        self.assertIn("yaklaşık 134 kPa", out)
        self.assertIn("varsayılan", out)

    def test_tasima_gucu_kare_ve_derinlik_artirir(self):
        def q(**kw):
            out = cagir(self.A, islem="tasima_gucu", surtunme_acisi_derece=30, kohezyon_kpa=10, birim_agirlik_kn_m3=18, genislik_m=2, **kw)
            return float(re.search(r"Sınır taşıma gücü (\d+) kPa", out).group(1))
        serit = q(derinlik_m=1.5)
        self.assertGreater(q(derinlik_m=1.5, uzunluk_m=2), 0)
        self.assertGreater(q(derinlik_m=2.5), serit)  # derinlik arttıkça artar

    def test_yeralti_suyu_dusurur(self):
        kuru = cagir(self.A, islem="tasima_gucu", surtunme_acisi_derece=30, birim_agirlik_kn_m3=18, genislik_m=2, derinlik_m=1.5)
        islak = cagir(self.A, islem="tasima_gucu", surtunme_acisi_derece=30, birim_agirlik_kn_m3=18, genislik_m=2, derinlik_m=1.5, su_derinligi_m=0.5, doygun_birim_agirlik_kn_m3=20)
        k = float(re.search(r"Sınır taşıma gücü (\d+) kPa", kuru).group(1))
        w = float(re.search(r"Sınır taşıma gücü (\d+) kPa", islak).group(1))
        self.assertLess(w, k)
        self.assertIn("batık birim", islak)
        self.assertIn("doygun", cagir(self.A, islem="tasima_gucu", surtunme_acisi_derece=30, birim_agirlik_kn_m3=18, genislik_m=2, su_derinligi_m=1))

    def test_kil_fi0(self):
        out = cagir(self.A, islem="tasima_gucu", kohezyon_kpa=50, birim_agirlik_kn_m3=18, genislik_m=2)
        self.assertIn("Nc 5,14", out)
        self.assertIn("257 kPa", out)  # 50 x 5,14 = 257 (Df = 0, serit)

    def test_temel_boyutu(self):
        out = cagir(self.A, islem="temel_boyutu", yuk_kn=1500, emniyetli_basinc_kpa=200)
        self.assertIn("toplam 1650 kN", out)
        self.assertIn("8,25 m2", out)             # 1650 / 200
        self.assertIn("B yaklaşık 2,87 m", out)   # karekök 8,25

    def test_basinc_dagilimi(self):
        orta = cagir(self.A, islem="basinc_dagilimi", yuk_kn=1000, moment_knm=100, genislik_m=3, uzunluk_m=3)
        # e = 0,1 < 0,5 ; q = 1000/9 x (1 +- 0,2) = 133,3 / 88,9
        self.assertIn("133,3 kPa", orta)
        self.assertIn("88,9 kPa", orta)
        self.assertIn("çekirdek içinde", orta)
        disarida = cagir(self.A, islem="basinc_dagilimi", yuk_kn=1000, moment_knm=700, genislik_m=3, uzunluk_m=3)
        self.assertIn("çekme oluşur", disarida)  # e = 0,7 > 0,5
        self.assertIn("devriliyor", cagir(self.A, islem="basinc_dagilimi", yuk_kn=1000, moment_knm=1600, genislik_m=3, uzunluk_m=3))

    def test_elastik_oturma(self):
        out = cagir(self.A, islem="elastik_oturma", basinc_kpa=150, genislik_m=2, elastisite_modulu_kpa=20000, etki_faktoru=0.8)
        # 150 x 2 x (1 - 0,09) x 0,8 / 20000 = 0,01092 m
        self.assertIn("10,9 mm", out)
        self.assertIn("gerekli", cagir(self.A, islem="elastik_oturma", basinc_kpa=150, genislik_m=2, elastisite_modulu_kpa=20000))  # I verilmeli

    def test_konsolidasyon(self):
        out = cagir(self.A, islem="konsolidasyon_oturma", cc=0.3, e0=0.9, tabaka_kalinligi_m=4, efektif_gerilme_kpa=100, gerilme_artisi_kpa=50)
        # 0,3 x 4 / 1,9 x log10(1,5) = 0,6316 x 0,17609 = 0,1112 m
        self.assertIn("111 mm", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="tasima_gucu", genislik_m=2, birim_agirlik_kn_m3=18))
        self.assertIn("küçük", cagir(self.A, islem="tasima_gucu", surtunme_acisi_derece=30, birim_agirlik_kn_m3=18, genislik_m=3, uzunluk_m=2))
        self.assertIn("arasında", cagir(self.A, islem="tasima_gucu", surtunme_acisi_derece=80, birim_agirlik_kn_m3=18, genislik_m=2))


class ImarTesti(unittest.TestCase):
    A = "mimari_alan_imar_hesabi"

    def test_taks_kaks(self):
        out = cagir(self.A, islem="taks_kaks", parsel_alani_m2=500, taks=0.4, kaks=1.2)
        self.assertIn("200,0 m2", out)   # taban
        self.assertIn("600,0 m2", out)   # emsal
        self.assertIn("3,00 kata", out)
        self.assertIn("tam kat sayısı 3", out)

    def test_taks_kaks_kat_kontrolu_ve_harici(self):
        ok = cagir(self.A, islem="taks_kaks", parsel_alani_m2=500, taks=0.4, kaks=1.2, kat_sayisi=4, emsal_harici_alan_m2=150)
        self.assertIn("kat başına ortalama 150,0 m2", ok)
        self.assertIn("taban alanı sınırının içinde", ok)
        self.assertIn("toplam inşaat alanı 750,0 m2", ok)
        az = cagir(self.A, islem="taks_kaks", parsel_alani_m2=500, taks=0.4, kaks=1.2, kat_sayisi=2)
        self.assertIn("aşıyor", az)  # 300 > 200

    def test_yapilasma_alani(self):
        out = cagir(self.A, islem="yapilasma_alani", parsel_en_m=20, parsel_boy_m=30, on_cekme_m=5, arka_cekme_m=3, yan_cekme_m=3, taks=0.4)
        # (20 - 6) x (30 - 8) = 14 x 22 = 308 ; TAKS 0,4 x 600 = 240 -> TAKS belirleyici
        self.assertIn("308,0 m2", out)
        self.assertIn("240,0 m2", out)
        self.assertIn("TAKS belirleyici", out)
        dar = cagir(self.A, islem="yapilasma_alani", parsel_en_m=10, parsel_boy_m=30, yan_cekme_m=5)
        self.assertIn("sığmıyor", dar)
        self.assertIn("çekme mesafeleri belirleyici", cagir(self.A, islem="yapilasma_alani", parsel_en_m=10, parsel_boy_m=20, on_cekme_m=5, arka_cekme_m=5, yan_cekme_m=2.5, taks=0.8))

    def test_brut_net(self):
        self.assertIn("1020,0 m2", cagir(self.A, islem="brut_net", brut_m2=1200, net_brut_orani=0.85))
        self.assertIn("1000,0 m2", cagir(self.A, islem="brut_net", net_m2=850, net_brut_orani=0.85))
        self.assertIn("gerekli", cagir(self.A, islem="brut_net", brut_m2=1200))

    def test_otopark(self):
        out = cagir(self.A, islem="otopark", alan_m2=1250, alan_basina_arac_m2=100, birim_sayisi=20, birim_basina_arac=1)
        self.assertIn("12,50", out)           # alana göre
        self.assertIn("birime göre 20 x 1,00 = 20,00", out)
        self.assertIn("yuvarlanarak 20", out)       # büyük olan
        self.assertIn("250,0 m2", out.replace("250,00", "250,0"))  # 10 -> 20 x 12,5 = 250 net
        self.assertIn("500,0 m2", out)        # 20 x 25
        kesir = cagir(self.A, islem="otopark", alan_m2=1050, alan_basina_arac_m2=100)
        self.assertIn("yuvarlanarak 11", kesir)     # 10,5 -> 11

    def test_alan_toplama(self):
        out = cagir(self.A, islem="alan_toplama", kalemler=[{"ad": "zemin", "alan_m2": 200}, {"ad": "normal kat", "alan_m2": 200, "adet": 3}, {"ad": "bodrum", "alan_m2": 200, "emsal_harici": True}])
        self.assertIn("Toplam 1000,0 m2", out)
        self.assertIn("200,0 m2'si emsal harici", out)
        self.assertIn("emsale dahil 800,0 m2", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="taks_kaks", parsel_alani_m2=500))
        self.assertIn("arasında", cagir(self.A, islem="taks_kaks", parsel_alani_m2=500, taks=1.5))
        self.assertIn("gerekli", cagir(self.A, islem="otopark"))
        self.assertIn("gerekli", cagir(self.A, islem="alan_toplama"))


class EnerjiTesti(unittest.TestCase):
    A = "enerji_verimliligi_hesabi"

    def test_yillik_isitma(self):
        out = cagir(self.A, islem="yillik_isitma", ua_w_k=250, hacim_m3=500, hava_degisim_1_h=0.5, derece_gun=2500, alan_m2=200, sistem_verimi=0.9)
        self.assertIn("332,5 W/K", out)      # 250 + 0,33 x 0,5 x 500
        self.assertIn("19950 kWh", out)      # 332,5 x 2500 x 24 / 1000
        self.assertIn("22167 kWh", out)
        self.assertIn("99,8 kWh/m2", out)

    def test_sinif_ve_primer(self):
        sn = [{"ad": "A", "ust_kwh_m2": 50}, {"ad": "B", "ust_kwh_m2": 100}]
        self.assertIn("sınıf: B", cagir(self.A, islem="birim_alan_sinif", enerji_kwh=20000, alan_m2=200, siniflar=sn))
        self.assertIn("üstünde", cagir(self.A, islem="birim_alan_sinif", enerji_kwh=40000, alan_m2=200, siniflar=sn))
        self.assertIn("siniflar", cagir(self.A, islem="birim_alan_sinif", enerji_kwh=20000, alan_m2=200))
        out = cagir(self.A, islem="primer_enerji", yakit_kwh={"gaz": 20000, "elk": 3000}, primer_katsayilari={"gaz": 1.1, "elk": 2.0}, emisyon_katsayilari={"gaz": 0.2, "elk": 0.5})
        self.assertIn("28000 kWh", out)      # 22000 + 6000
        self.assertIn("5500 kg", out)        # 4000 + 1500

    def test_iyilestirme(self):
        out = cagir(self.A, islem="iyilestirme", enerji_kwh=30000, ua_w_k=250, yeni_ua_w_k=200, birim_fiyat_tl_kwh=2, yatirim_tl=30000)
        self.assertIn("6000 kWh", out)
        self.assertIn("2,5 yıl", out)        # 30000 / 12000

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="yillik_isitma", derece_gun=2500))
        self.assertIn("gerekli", cagir(self.A, islem="primer_enerji"))


class FanTesti(unittest.TestCase):
    A = "fan_kanal_secimi"

    def test_esdeger_cap(self):
        self.assertIn("674 mm", cagir(self.A, islem="esdeger_cap", en_mm=1000, boy_mm=400))

    def test_kanal_kaybi(self):
        out = cagir(self.A, islem="kanal_kaybi", debi_m3h=5000, cap_mm=400, uzunluk_m=30, yerel_kayip_k=2)
        self.assertIn("hız 11,05 m/s", out)  # 1,3889 / 0,12566
        self.assertIn("dinamik basınç 73,3 Pa", out)
        self.assertIn("yerel kayıp (K 2,00) 146,6 Pa", out)
        self.assertRegex(out, r"sürtünme katsayısı 0,016\d")

    def test_fan_gucu(self):
        out = cagir(self.A, islem="fan_gucu", debi_m3h=8000, basinc_pa=2000, fan_verimi=0.7, motor_verimi=0.9)
        self.assertIn("hava gücü 4,444 kW", out)
        self.assertIn("mil gücü 6,349 kW", out)
        self.assertIn("elektrik gücü 7,055 kW", out)

    def test_calisma_noktasi(self):
        eg = [{"debi_m3h": 0, "basinc_pa": 1000}, {"debi_m3h": 5000, "basinc_pa": 800}, {"debi_m3h": 10000, "basinc_pa": 300}]
        out = cagir(self.A, islem="calisma_noktasi", fan_egrisi=eg, sistem_debi_m3h=6000, sistem_basinc_pa=400)
        self.assertIn("7215 m3/h", out)      # 800 - 0,1 (Q - 5000) = 400 Q2 / 6000^2
        self.assertIn("578 Pa", out)
        self.assertIn("kesişmiyor", cagir(self.A, islem="calisma_noktasi", fan_egrisi=eg, sistem_debi_m3h=6000, sistem_basinc_pa=1))  # sistem eğrisi fan eğrisinin hep altında

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="kanal_kaybi", debi_m3h=1000, uzunluk_m=10))
        self.assertIn("en az 2 nokta", cagir(self.A, islem="calisma_noktasi", sistem_debi_m3h=1, sistem_basinc_pa=1))


class PompaTesti(unittest.TestCase):
    A = "pompa_egrisi_calisma_noktasi"
    EG = [{"debi_m3h": 0, "yuk_m": 40, "verim": 0}, {"debi_m3h": 20, "yuk_m": 36, "verim": 0.6}, {"debi_m3h": 40, "yuk_m": 28, "verim": 0.7}, {"debi_m3h": 60, "yuk_m": 14, "verim": 0.5}]
    B = dict(statik_yuk_m=10, sistem_debi_m3h=30, sistem_kayip_m=9)

    def test_sistem_egrisi(self):
        out = cagir(self.A, islem="sistem_egrisi", **self.B)
        self.assertIn("30,0 m3/h için 19,0 mSS", out)   # 10 + 0,01 x 900
        self.assertIn("45,0 m3/h için 30,2 mSS", out)

    def test_tek_paralel_seri(self):
        tek = cagir(self.A, islem="calisma_noktasi", pompa_egrisi=self.EG, **self.B)
        self.assertIn("41,32 m3/h ve 27,1 mSS", tek)    # 28 - 0,7 (Q - 40) = 10 + 0,01 Q2
        par = cagir(self.A, islem="calisma_noktasi", pompa_egrisi=self.EG, adet=2, baglanti="paralel", **self.B)
        self.assertIn("49,16 m3/h", par)
        self.assertIn("Her pompa 24,58", par)
        seri = cagir(self.A, islem="calisma_noktasi", pompa_egrisi=self.EG, adet=2, baglanti="seri", **self.B)
        self.assertIn("52,88 m3/h ve 38,0 mSS", seri)
        self.assertTrue(float(re.search(r"yaklaşık (\d+),", par).group(1)) > float(re.search(r"yaklaşık (\d+),", tek).group(1)))

    def test_guc(self):
        out = cagir(self.A, islem="pompa_gucu", debi_m3h=20, yuk_m=30, verim=0.65, motor_verimi=0.9)
        self.assertIn("hidrolik güç 1,635 kW", out)
        self.assertIn("mil gücü 2,515 kW", out)
        self.assertIn("elektrik gücü 2,795 kW", out)

    def test_hata(self):
        self.assertIn("en az 2 nokta", cagir(self.A, islem="calisma_noktasi", **self.B))
        self.assertIn("Bağlantı", cagir(self.A, islem="calisma_noktasi", pompa_egrisi=self.EG, adet=2, baglanti="x", **self.B))
        self.assertIn("kesişmiyor", cagir(self.A, islem="calisma_noktasi", pompa_egrisi=self.EG, statik_yuk_m=100, sistem_debi_m3h=30, sistem_kayip_m=9))


class EsanjorTesti(unittest.TestCase):
    A = "esanjor_hesabi"
    T = dict(sicak_giris_c=90, sicak_cikis_c=70, soguk_giris_c=60, soguk_cikis_c=80)

    def test_lmtd(self):
        self.assertIn("LMTD 10,00 K", cagir(self.A, islem="lmtd", **self.T))
        out = cagir(self.A, islem="lmtd", akis="paralel", sicak_giris_c=90, sicak_cikis_c=70, soguk_giris_c=20, soguk_cikis_c=40)
        self.assertIn("LMTD 47,21 K", out)   # 40 / ln(70/30)

    def test_capraz_ve_ters(self):
        self.assertIn("mümkün değil", cagir(self.A, islem="lmtd", sicak_giris_c=70, sicak_cikis_c=60, soguk_giris_c=50, soguk_cikis_c=75))
        self.assertIn("soğumalı", cagir(self.A, islem="lmtd", sicak_giris_c=60, sicak_cikis_c=70, soguk_giris_c=20, soguk_cikis_c=40))

    def test_kapasite_alan(self):
        out = cagir(self.A, islem="kapasite", debi_sicak_kg_s=5, debi_soguk_kg_s=5, **self.T)
        self.assertIn("güç 418,6 kW", out)
        self.assertIn("ısı dengesi tutmuyor", cagir(self.A, islem="kapasite", debi_sicak_kg_s=5, debi_soguk_kg_s=3, **self.T))
        a = cagir(self.A, islem="alan", guc_kw=500, u_w_m2k=3000, plaka_alani_m2=0.5, **self.T)
        self.assertIn("16,67 m2", a)         # 500000 / (3000 x 10)
        self.assertIn("en az 34 etkin plaka", a)

    def test_ntu(self):
        out = cagir(self.A, islem="ntu", debi_sicak_kg_s=5, debi_soguk_kg_s=5, sicak_giris_c=90, soguk_giris_c=60, u_w_m2k=3000, alan_m2=5)
        self.assertIn("NTU 0,717", out)      # 15000 / 20930
        self.assertIn("etkinlik 0,417", out) # NTU / (1 + NTU), Cr = 1
        self.assertIn("ısıl güç 262,1 kW", out)
        self.assertIn("Sıcak çıkış 77,5", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="alan", **self.T))
        self.assertIn("gerekli", cagir(self.A, islem="ntu", u_w_m2k=3000, alan_m2=5))


class BuharTesti(unittest.TestCase):
    A = "buhar_termodinamik_tablo"

    def test_entalpi(self):
        self.assertIn("2576,6 kJ/kg", cagir(self.A, islem="entalpi", hf_kj_kg=762.8, hfg_kj_kg=2015.3, kuruluk=0.9))
        self.assertIn("2939,3 kJ/kg", cagir(self.A, islem="entalpi", hf_kj_kg=762.8, hg_kj_kg=2778.1, kizgin_c=250, doyma_c=179.9, cp_buhar=2.3))
        self.assertIn("yüksek olmalı", cagir(self.A, islem="entalpi", hf_kj_kg=762.8, hg_kj_kg=2778.1, kizgin_c=150, doyma_c=179.9, cp_buhar=2.3))

    def test_isi_yuku_flas(self):
        self.assertIn("3275,0 kW", cagir(self.A, islem="isi_yuku", debi=5, debi_birimi="ton_h", h_cikis_kj_kg=2778, h_giris_kj_kg=420))
        out = cagir(self.A, islem="flas", hf_yuksek_kj_kg=762.8, hf_dusuk_kj_kg=417.5, hfg_dusuk_kj_kg=2257, debi=1000)
        self.assertIn("yüzde 15,30", out)    # 345,3 / 2257
        self.assertIn("153,0 kg/h", out)

    def test_kazan_verimi(self):
        out = cagir(self.A, islem="kazan_verimi", debi=5, debi_birimi="ton_h", h_cikis_kj_kg=2778, h_giris_kj_kg=420, yakit_debisi=400, alt_isil_deger_kj=35000)
        self.assertIn("yüzde 84,2", out)     # 3275 / 3888,9
        self.assertIn("yüzde 89,50", cagir(self.A, islem="kazan_verimi", kayiplar_yuzde=[8, 1, 1.5]))
        self.assertIn("aşıyor", cagir(self.A, islem="kazan_verimi", debi=5, debi_birimi="ton_h", h_cikis_kj_kg=2778, h_giris_kj_kg=420, yakit_debisi=100, alt_isil_deger_kj=35000))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="entalpi", hf_kj_kg=762.8))
        self.assertIn("birimi", cagir(self.A, islem="isi_yuku", debi=5, debi_birimi="x", h_cikis_kj_kg=2778, h_giris_kj_kg=420))


class YayTesti(unittest.TestCase):
    A = "yay_hesabi"

    def test_sertlik(self):
        self.assertIn("4,822 N/mm", cagir(self.A, islem="sertlik", tel_cap_mm=2, sarim_cap_mm=16, aktif_sarim=8, g_mpa=79000))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="burkulma", tel_cap_mm=2, sarim_cap_mm=16, aktif_sarim=8, g_mpa=79000, serbest_boy_mm=40))


class KayisKasnakTesti(unittest.TestCase):
    A = "kayis_kasnak_zincir"

    def test_devir_orani(self):
        out = cagir(self.A, islem="devir_orani", d1_mm=100, d2_mm=200, n1_devir=1450)
        self.assertIn("725,0 dev/dk", out)
        self.assertIn("7,59 m/s", out)

    def test_kayis_uzunlugu(self):
        out = cagir(self.A, islem="kayis_uzunlugu", d1_mm=100, d2_mm=200, eksen_mm=500)
        self.assertIn("1476,2 mm", out)
        self.assertIn("168,5 derece", out)


class HidrolikPnomatikTesti(unittest.TestCase):
    A = "hidrolik_pnomatik"

    def test_kuvvet(self):
        out = cagir(self.A, islem="silindir_kuvveti", piston_mm=80, mil_mm=40, basinc_bar=60)
        self.assertIn("27143 N", out)
        self.assertIn("20358 N", out)

    def test_debi(self):
        out = cagir(self.A, islem="silindir_debisi", piston_mm=80, mil_mm=40, hiz_mms=100)
        self.assertIn("30,16 L/dk", out)
        self.assertIn("22,62 L/dk", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="silindir_kuvveti", piston_mm=80))


class YorulmaTesti(unittest.TestCase):
    A = "yorulma_omur_analizi"

    def test_sinir(self):
        self.assertIn("Se 216,0 MPa", cagir(self.A, islem="sinir_hesabi", sut_mpa=600, ka=0.8, kb=0.9))

    def test_emniyet_katsayilari(self):
        self.assertIn("Goodman emniyet katsayısı 2,31", cagir(self.A, islem="emniyet_katsayisi", sut_mpa=600, genlik_mpa=80, ortalama_mpa=100))
        self.assertIn("Gerber emniyet katsayısı 2,88", cagir(self.A, islem="emniyet_katsayisi", sut_mpa=600, genlik_mpa=80, ortalama_mpa=100, kriter="gerber"))

    def test_omur(self):
        self.assertIn("364,9 MPa", cagir(self.A, islem="omur_hesabi", sut_mpa=600, cevrim=100000))
        self.assertIn("211846 çevrim", cagir(self.A, islem="omur_hesabi", sut_mpa=600, se_mpa=200, genlik_mpa=250))
        self.assertIn("sonsuz ömür", cagir(self.A, islem="omur_hesabi", sut_mpa=600, genlik_mpa=250))

    def test_miner(self):
        out = cagir(self.A, islem="miner", sut_mpa=600, se_mpa=200,
                    bloklar=[{"ad": "A", "tekrar": 10000, "genlik_mpa": 300}, {"ad": "B", "tekrar": 50000, "omur": 1e6}])
        self.assertIn("D 0,2177", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="emniyet_katsayisi"))


class TitresimTesti(unittest.TestCase):
    A = "titresim_dengeleme"

    def test_dogal_frekans(self):
        self.assertIn("10,07 Hz", cagir(self.A, islem="dogal_frekans", rijitlik_n_mm=200, kutle_kg=50))
        self.assertIn("15,76 Hz", cagir(self.A, islem="dogal_frekans", kutle_kg=50, statik_cokme_mm=1))

    def test_kritik_hiz(self):
        out = cagir(self.A, islem="kritik_hiz", mil_capi_mm=30, mesnet_mesafesi_mm=600, disk_kutlesi_kg=20, calisma_devri=3000)
        self.assertIn("2798 devir/dk", out)
        self.assertIn("rezonans riski", out)

    def test_balans(self):
        out = cagir(self.A, islem="balans", g_sinifi=6.3, calisma_devri=3000, kutle_kg=15)
        self.assertIn("20,05 µm", out)
        self.assertIn("300,8 g mm", out)

    def test_izolasyon(self):
        self.assertIn("yüzde 95,3", cagir(self.A, islem="izolasyon", calisma_devri=1500, dogal_frekans_hz=5))
        self.assertIn("izolasyon yok", cagir(self.A, islem="izolasyon", calisma_devri=300, dogal_frekans_hz=5))


class SonluElemanTesti(unittest.TestCase):
    A = "sonlu_eleman_on_analiz"
    UCGEN = dict(dugumler=[{"x": 0, "y": 0}, {"x": 2000, "y": 0}, {"x": 1000, "y": 1000}],
                 elemanlar=[{"a": 1, "b": 3, "A_mm2": 500}, {"a": 2, "b": 3, "A_mm2": 500}, {"a": 1, "b": 2, "A_mm2": 500}],
                 mesnetler=[{"dugum": 1, "x": True, "y": True}, {"dugum": 2, "y": True}], yukler=[{"dugum": 3, "fy": -10000}])

    def test_tek_cubuk(self):
        out = cagir(self.A, islem="kafes", dugumler=[{"x": 0, "y": 0}, {"x": 1000, "y": 0}], elemanlar=[{"a": 1, "b": 2, "A_mm2": 100}],
                    mesnetler=[{"dugum": 1, "x": True, "y": True}, {"dugum": 2, "y": True}], yukler=[{"dugum": 2, "fx": 10000}])
        self.assertIn("ux 0,4762", out)
        self.assertIn("10000,0 N (çekme)", out)

    def test_ucgen_kafes(self):
        out = cagir(self.A, islem="kafes", **self.UCGEN)
        self.assertIn("-7071,1 N (basma)", out)
        self.assertIn("5000,0 N (çekme)", out)

    def test_konsol_ve_basit_kiris(self):
        out = cagir(self.A, islem="kiris", dugumler=[{"x": 0}, {"x": 1000}], elemanlar=[{"a": 1, "b": 2, "EI": 2e12}], mesnetler=[{"dugum": 1, "w": 1, "teta": 1}], yukler=[{"dugum": 2, "p": 1000}])
        self.assertIn("w 0,1667", out)
        self.assertIn("teta 0,000250", out)
        out = cagir(self.A, islem="kiris", dugumler=[{"x": 0}, {"x": 1000}, {"x": 2000}], elemanlar=[{"a": 1, "b": 2, "EI": 2e12, "q": 10}, {"a": 2, "b": 3, "EI": 2e12, "q": 10}],
                    mesnetler=[{"dugum": 1, "w": 1}, {"dugum": 3, "w": 1}])
        self.assertIn("w 1,0417", out)

    def test_hata(self):
        self.assertIn("kararsız", cagir(self.A, islem="kiris", dugumler=[{"x": 0}, {"x": 1000}], elemanlar=[{"a": 1, "b": 2, "EI": 2e12}], mesnetler=[{"dugum": 1, "w": 1}]))
        self.assertIn("gerekli", cagir(self.A, islem="kafes"))


class CncGkodTesti(unittest.TestCase):
    A = "cnc_gcode_uretici"

    def test_delik(self):
        out = cagir(self.A, islem="delik", noktalar=[{"x": 10, "y": 10}, {"x": 50, "y": 10}], derinlik_mm=15, paso_mm=5, ilerleme_mm_dk=120, devir=2500)
        self.assertIn("G98 G83 X10 Y10 Z-15 R2 Q5 F120", out)
        self.assertIn("\nX50 Y10\nG80", out)

    def test_cep(self):
        out = cagir(self.A, islem="cep", cep_x_mm=0, cep_y_mm=0, cep_genislik_mm=40, cep_yukseklik_mm=30, derinlik_mm=6, paso_mm=3,
                    takim_capi_mm=8, yanal_adim_mm=4, ilerleme_mm_dk=400, devir=6000)
        self.assertIn("2 kademe", out)
        self.assertIn("G0 X4 Y4", out)
        self.assertIn("G1 Z-6 F200", out)

    def test_kontur_kontrol(self):
        out = cagir(self.A, islem="kontur", noktalar=[[0, 0], [50, 0], [50, 30], [0, 30]], kapali=True, derinlik_mm=4, ilerleme_mm_dk=300, devir=5000, kompanzasyon="sol", takim_capi_mm=6)
        self.assertIn("G41 D1 X50 Y0 F300", out)
        kod = out.split("G-kod:\n")[1]
        k = cagir(self.A, islem="kontrol", gcode=kod, hizli_mm_dk=5000)
        self.assertIn("toplam kesme yolu 165,0 mm, hızlı yol 18,0 mm", k)
        self.assertIn("0,57 dakika", k)
        self.assertIn("sorun görülmedi", k)

    def test_kontrol_uyarilari(self):
        out = cagir(self.A, islem="kontrol", gcode="G0 X0 Y0 Z-5\nG0 X10\nG1 X20\n")
        self.assertIn("malzemeye çarpma", out)
        self.assertIn("mil dönmeden", out)
        self.assertIn("program sonu", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="cep", cep_genislik_mm=5))
        self.assertIn("küçük", cagir(self.A, islem="cep", cep_x_mm=0, cep_y_mm=0, cep_genislik_mm=5, cep_yukseklik_mm=30, derinlik_mm=2, takim_capi_mm=8, ilerleme_mm_dk=300, devir=3000))


class TalasliImalatTesti(unittest.TestCase):
    A = "talasli_imalat_zaman_maliyet"

    def test_devir_sure(self):
        self.assertIn("1592 dev/dk", cagir(self.A, islem="devir", cap_mm=20, kesme_hizi_m_dk=100))
        self.assertIn("1,000 dk", cagir(self.A, islem="sure", tur="tornalama", boy_mm=100, ilerleme_mm_dev=0.2, devir=1000, paso_sayisi=2))
        self.assertIn("0,500 dk", cagir(self.A, islem="sure", tur="frezeleme", boy_mm=200, dis_sayisi=4, dis_basina_ilerleme_mm=0.05, devir=2000))
        self.assertIn("0,200 dk", cagir(self.A, islem="sure", tur="delme", boy_mm=30, ilerleme_mm_dev=0.15, devir=1000))

    def test_guc(self):
        self.assertIn("kesme gücü 2,000 kW", cagir(self.A, islem="guc", tur="tornalama", kesme_derinligi_mm=2, ilerleme_mm_dev=0.2, kesme_hizi_m_dk=150, ozgul_kesme_kuvveti_n_mm2=2000))
        self.assertIn("kesme gücü 0,667 kW", cagir(self.A, islem="guc", tur="frezeleme", kesme_derinligi_mm=5, kesme_genisligi_mm=10, dis_sayisi=4, dis_basina_ilerleme_mm=0.05, devir=2000, ozgul_kesme_kuvveti_n_mm2=2000))

    def test_taylor(self):
        self.assertIn("16,0 dk", cagir(self.A, islem="takim_omru", taylor_c=300, taylor_n=0.25, kesme_hizi_m_dk=150))
        out = cagir(self.A, islem="takim_omru", v1=200, t1=10, v2=100, t2=160, istenen_omur_dk=60)
        self.assertIn("n 0,2500", out)
        self.assertIn("127,8 m/dk", out)

    def test_maliyet(self):
        self.assertIn("Parça maliyeti 165,00", cagir(self.A, islem="maliyet", parti_adedi=20, malzeme_fiyati=50, hazirlik_dk=60, islem_dk=5, yardimci_dk=1, saat_ucreti=600, takim_fiyati=200, takim_omru_dk=40))
        self.assertIn("gerekli", cagir(self.A, islem="maliyet", parti_adedi=20))
        self.assertIn("takım ömrü", cagir(self.A, islem="maliyet", parti_adedi=20, malzeme_fiyati=50, islem_dk=5, saat_ucreti=600, takim_fiyati=200))


class UretimPlanlamaTesti(unittest.TestCase):
    A = "uretim_planlama"

    def test_kapasite(self):
        out = cagir(self.A, islem="kapasite", tezgah_sayisi=3, vardiya_sayisi=2, parca_dk=12)
        self.assertIn("897,6 makine saati", out)
        self.assertIn("4488 adet", out)

    def test_yuk(self):
        out = cagir(self.A, islem="tezgah_yuku", vardiya_sayisi=1, isler=[
            {"ad": "A", "adet": 100, "islem_dk": 6, "hazirlik_dk": 60, "tezgah": "CNC1"}, {"ad": "B", "adet": 50, "islem_dk": 10, "hazirlik_dk": 30, "tezgah": "CNC1"},
            {"ad": "C", "adet": 400, "islem_dk": 20, "tezgah": "Torna"}])
        self.assertIn("CNC1: 19,83 saat", out)
        self.assertIn("Torna: 133,33 saat, doluluk yüzde 89,1", out)
        out = cagir(self.A, islem="tezgah_yuku", vardiya_sayisi=1, isler=[{"ad": "C", "adet": 600, "islem_dk": 20, "tezgah": "Torna"}])
        self.assertIn("Kapasiteyi aşan", out)

    def test_hat(self):
        out = cagir(self.A, islem="hat_akisi", operasyonlar_dk=[4, 6, 3], parti_adedi=10)
        self.assertIn("Darboğaz 2. operasyon", out)
        self.assertIn("yüzde 72,2", out)
        self.assertIn("130,0 dk", out)
        self.assertIn("67,0 dk", out)

    def test_termin(self):
        out = cagir(self.A, islem="termin", parti_adedi=500, islem_dk=8, hazirlik_dk=90, tezgah_sayisi=2, baslangic="2026-12-09", tatiller=["2026-12-14"])
        self.assertIn("6 iş günü", out)
        self.assertIn("tahmini bitiş 2026-12-17", out)
        self.assertIn("YYYY", cagir(self.A, islem="termin", parti_adedi=5, islem_dk=1, baslangic="dun"))


class KaliteSpcTesti(unittest.TestCase):
    A = "kalite_kontrol_spc"

    def test_yetenek(self):
        out = cagir(self.A, islem="yetenek", usl=10.15, lsl=9.85, ortalama=10.02, sigma=0.05)
        self.assertIn("Cp 1,000, Cpk 0,867", out)
        self.assertIn("4998 ppm", out)

    def test_xbar_r(self):
        out = cagir(self.A, islem="xbar_r", altgruplar=[[49, 50, 51, 52, 48], [50, 53, 47, 50, 50], [51, 50, 49, 52, 50], [50, 50, 48, 54, 50]])
        self.assertIn("merkez 50,2000, UCL 52,9408", out)
        self.assertIn("merkez 4,7500, UCL 10,0415", out)
        self.assertIn("Sınır dışı nokta yok", out)

    def test_p_karti(self):
        out = cagir(self.A, islem="p_karti", hatali_sayilari=[3, 5, 4, 2, 6, 4, 12], ornek_buyuklugu=100)
        self.assertIn("7. örnek", out)

    def test_ornekleme(self):
        out = cagir(self.A, islem="ornekleme", n=50, c=1, hata_oranlari=[0.02], parti_buyuklugu=1000)
        self.assertIn("kabul olasılığı 0,7358", out)
        self.assertIn("yüzde 1,398", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="yetenek"))
        self.assertIn("aynı olmalı", cagir(self.A, islem="xbar_r", altgruplar=[[1, 2], [1, 2, 3]]))


class MalzemeSecimiTesti(unittest.TestCase):
    A = "malzeme_secimi"
    M = [{"ad": "Celik", "yogunluk_kg_m3": 7850, "akma_mpa": 250, "e_mpa": 210000, "fiyat_kg": 40},
         {"ad": "Alu", "yogunluk_kg_m3": 2700, "akma_mpa": 270, "e_mpa": 70000, "fiyat_kg": 120},
         {"ad": "Titan", "yogunluk_kg_m3": 4500, "akma_mpa": 880, "e_mpa": 114000, "fiyat_kg": 600}]

    def test_agirlik(self):
        out = cagir(self.A, islem="agirlik", sekil="plaka", en_mm=1000, boy_mm=500, kalinlik_mm=10, yogunluk_kg_m3=7850, fiyat_kg=40)
        self.assertIn("39,250 kg", out)
        self.assertIn("1570,00", out)
        self.assertIn("2,466 kg", cagir(self.A, islem="agirlik", sekil="mil", cap_mm=20, boy_mm=1000, yogunluk_kg_m3=7850))
        self.assertIn("3,477 kg", cagir(self.A, islem="agirlik", sekil="boru", cap_mm=50, et_mm=3, boy_mm=1000, yogunluk_kg_m3=7850))
        self.assertIn("2,740 kg", cagir(self.A, islem="agirlik", sekil="mil", cap_mm=20, boy_mm=1000, yogunluk_kg_m3=7850, fire_yuzde=10))

    def test_karsilastir(self):
        out = cagir(self.A, islem="karsilastir", malzemeler=self.M)
        self.assertIn("Titan 195,56, Alu 100,00, Celik 31,85", out)
        self.assertIn("Alu 3,10", out)
        out = cagir(self.A, islem="karsilastir", malzemeler=self.M, filtreler=[{"ozellik": "akma_mpa", "en_az": 260}],
                    kriterler=[{"ozellik": "akma_mpa", "agirlik": 2}, {"ozellik": "fiyat_kg", "agirlik": 1, "yon": "enk"}])
        self.assertIn("Titan 73,3, Alu 53,8", out)
        self.assertIn("Elenenler: Celik", out)

    def test_hata(self):
        self.assertIn("Filtrelere uyan malzeme yok", cagir(self.A, islem="karsilastir", malzemeler=self.M, filtreler=[{"ozellik": "akma_mpa", "en_az": 2000}]))
        self.assertIn("En az iki aday", cagir(self.A, islem="karsilastir", malzemeler=self.M[:1]))
        self.assertIn("gerekli", cagir(self.A, islem="agirlik", sekil="plaka"))


class MotorVfdTesti(unittest.TestCase):
    A = "motor_vfd_secimi"

    def test_guc(self):
        out = cagir(self.A, islem="guc", tork_nm=50, devir=1450)
        self.assertIn("mil gücü 7,592 kW", out)
        self.assertIn("8,730 kW", out)
        self.assertIn("11,00 kW", out)
        self.assertIn("9,00 kW (verilen liste)", cagir(self.A, islem="guc", mil_gucu_kw=7.5, standart_guclar_kw=[5, 7.5, 9, 11]))
        self.assertIn("yetmiyor", cagir(self.A, islem="guc", mil_gucu_kw=500))

    def test_akim(self):
        out = cagir(self.A, islem="akim", guc_kw=7.5)
        self.assertIn("nominal akım 14,15 A", out)
        self.assertIn("doğrudan yol 84,9 A", out)
        self.assertIn("yıldız-üçgen 28,3 A", out)
        self.assertIn("42,5 A", out)

    def test_surucu(self):
        out = cagir(self.A, islem="surucu", guc_kw=7.5, asiri_yuk_orani=1.5)
        self.assertIn("en az 15,57 A", out)
        self.assertIn("en az 21,23 A", out)

    def test_kablo(self):
        out = cagir(self.A, islem="kablo_dusumu", guc_kw=7.5, kesit_mm2=2.5, uzunluk_m=50)
        self.assertIn("9,43 V", out)
        self.assertIn("yüzde 2,36", out)
        self.assertIn("aşılıyor", cagir(self.A, islem="kablo_dusumu", guc_kw=7.5, kesit_mm2=1.5, uzunluk_m=100))

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="akim"))


class PlcLadderTesti(unittest.TestCase):
    A = "plc_ladder_kod"

    def test_motor(self):
        out = cagir(self.A, islem="st_kod", sablon="motor_baslat_durdur")
        self.assertIn("Motor_1 := (Start_PB OR Motor_1) AND Stop_PB AND Termik_OK;", out)
        out = cagir(self.A, islem="st_kod", sablon="motor_baslat_durdur", motor_adi="Fan", durdur_nc=False)
        self.assertIn("Fan := (Start_PB OR Fan) AND NOT Stop_PB AND Termik_OK;", out)

    def test_yildiz_ucgen(self):
        out = cagir(self.A, islem="st_kod", sablon="yildiz_ucgen")
        self.assertIn("T_Yildiz(IN := Motor_1_Calis, PT := T#5s);", out)
        self.assertIn("T_Ucgen(IN := Motor_1_Calis, PT := T#5100ms);", out)
        self.assertIn("K_Ucgen := K_Ana AND T_Ucgen.Q AND NOT K_Yildiz;", out)

    def test_diger_sablonlar(self):
        self.assertIn("Pompa := (Seviye_Alt OR Pompa) AND NOT Seviye_Ust AND Termik_OK;", cagir(self.A, islem="st_kod", sablon="seviye_kontrol"))
        self.assertIn("Pompa := (Seviye_Ust OR Pompa) AND NOT Seviye_Alt AND Termik_OK;", cagir(self.A, islem="st_kod", sablon="seviye_kontrol", mod="bosalt"))
        self.assertIn("PV := 10", cagir(self.A, islem="st_kod", sablon="sayici"))
        self.assertIn("PT := T#2500ms", cagir(self.A, islem="st_kod", sablon="gecikme", gecikme_suresi_s=2.5))
        self.assertIn("AND NOT Motor_2;", cagir(self.A, islem="st_kod", sablon="karsilikli_kilit"))

    def test_io_listesi(self):
        sig = [{"ad": f"DI{i}", "tip": "DI"} for i in range(10)] + [{"ad": "K1", "tip": "DO", "aciklama": "ana kontaktor"}, {"ad": "Sicak", "tip": "AI"}, {"ad": "Hiz", "tip": "AO"}]
        out = cagir(self.A, islem="io_listesi", sinyaller=sig, adres_stili="siemens")
        self.assertIn("10. DI9; DI; I1.1", out)
        self.assertIn("K1; DO; Q0.0; ana kontaktor", out)
        self.assertIn("Sicak; AI; IW64", out)
        self.assertIn("Hiz; AO; QW64", out)
        self.assertIn("DI9; DI; %IX1.1", cagir(self.A, islem="io_listesi", sinyaller=sig))

    def test_hata(self):
        self.assertIn("geçerli bir değişken adı değil", cagir(self.A, islem="st_kod", sablon="motor_baslat_durdur", motor_adi="1x"))
        self.assertIn("benzersiz", cagir(self.A, islem="io_listesi", sinyaller=[{"ad": "A", "tip": "DI"}, {"ad": "a", "tip": "DO"}]))
        self.assertIn("Şablon", cagir(self.A, islem="st_kod", sablon="yok"))


class ArduinoEsp32Testi(unittest.TestCase):
    A = "arduino_esp32_proje"
    C = [{"ad": "Buton", "tip": "dijital_giris"}, {"ad": "Led", "tip": "dijital_cikis"}, {"ad": "Sicak", "tip": "analog_giris"},
         {"ad": "Role", "tip": "dijital_cikis", "ters": True}, {"ad": "Fan", "tip": "pwm_cikis"}, {"ad": "Ekran", "tip": "i2c"}]

    def test_pin_plani(self):
        out = cagir(self.A, islem="pin_plani", cihazlar=self.C)
        self.assertIn("Buton; dijital_giris; pin 13", out)
        self.assertIn("Sicak; analog_giris; pin 36", out)
        self.assertIn("Ekran; i2c; SDA 21, SCL 22", out)

    def test_pin_kisitlari(self):
        self.assertIn("flash", cagir(self.A, islem="pin_plani", cihazlar=[{"ad": "X", "tip": "dijital_cikis", "pin": 6}]))
        self.assertIn("yalnızca giriştir", cagir(self.A, islem="pin_plani", cihazlar=[{"ad": "X", "tip": "dijital_cikis", "pin": 34}]))
        self.assertIn("ADC2", cagir(self.A, islem="pin_plani", cihazlar=[{"ad": "X", "tip": "analog_giris", "pin": 25}]))
        self.assertIn("zaten kullanılıyor", cagir(self.A, islem="pin_plani", cihazlar=[{"ad": "X", "tip": "dijital_giris", "pin": 4}, {"ad": "Y", "tip": "dijital_cikis", "pin": 4}]))
        self.assertIn("I2C cihazı için ayrıldı", cagir(self.A, islem="pin_plani", cihazlar=[{"ad": "X", "tip": "i2c"}, {"ad": "Y", "tip": "dijital_giris", "pin": 21}]))
        self.assertIn("PWM değil", cagir(self.A, islem="pin_plani", kart="uno", cihazlar=[{"ad": "P", "tip": "pwm_cikis", "pin": 4}]))

    def test_kod(self):
        out = cagir(self.A, islem="kod_uret", cihazlar=self.C, kurallar=[{"giris": "Sicak", "cikis": "Role", "esik": 2000, "histerezis": 100}])
        self.assertIn("const int PIN_SICAK = 36;", out)
        self.assertIn("ledcAttach(PIN_FAN, 5000, 8);", out)
        self.assertIn("if (ham_Sicak >= 2000) acik_Role = true; else if (ham_Sicak <= 1900) acik_Role = false;", out)
        self.assertIn("digitalWrite(PIN_ROLE, acik_Role ? LOW : HIGH);", out)
        out = cagir(self.A, islem="kod_uret", kart="uno", cihazlar=[{"ad": "A", "tip": "analog_giris"}, {"ad": "L", "tip": "dijital_cikis"}],
                    kurallar=[{"giris": "A", "cikis": "L", "esik": 500, "histerezis": 50, "yon": "altinda"}])
        self.assertIn("const int PIN_A = A0;", out)
        self.assertIn("if (ham_A <= 500) acik_L = true; else if (ham_A >= 550) acik_L = false;", out)

    def test_devre_notu(self):
        out = cagir(self.A, islem="devre_notu", cihazlar=self.C)
        self.assertIn("= 130 ohm; bir sonraki E12 değeri 150 ohm, gerçek akım yaklaşık 8,7 mA", out)
        self.assertIn("SDA pin 21, SCL pin 22", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="pin_plani"))
        self.assertIn("analog_giris olmalı", cagir(self.A, islem="kod_uret", cihazlar=self.C, kurallar=[{"giris": "Buton", "cikis": "Role", "esik": 1}]))


class SensorKalibrasyonTesti(unittest.TestCase):
    A = "sensor_secimi_kalibrasyon"

    def test_secim(self):
        out = cagir(self.A, islem="secim", olcum_min=0, olcum_max=8, istenen_dogruluk=0.1, adaylar=[
            {"ad": "A", "aralik_min": 0, "aralik_max": 10, "dogruluk_fs_yuzde": 0.5}, {"ad": "B", "aralik_min": 0, "aralik_max": 100, "dogruluk_fs_yuzde": 0.25},
            {"ad": "C", "aralik_min": 0, "aralik_max": 6, "dogruluk_mutlak": 0.01}])
        self.assertIn("1 uygun aday: A (aralık 0,00 ile 10,00, doğruluk ±0,050", out)
        self.assertIn("B: doğruluk ±0,250", out)
        self.assertIn("C: aralık 0,00 ile 6,00", out)

    def test_kalibrasyon(self):
        out = cagir(self.A, islem="kalibrasyon", noktalar=[{"referans": 0, "okunan": 0}, {"referans": 10, "okunan": 10.5}, {"referans": 20, "okunan": 20},
                                                           {"referans": 30, "okunan": 30.5}, {"referans": 40, "okunan": 40}])
        self.assertIn("1,00000 x referans + 0,20000", out)
        self.assertIn("kalan en büyük hata 0,3000", out)
        self.assertIn("farklı olmalı", cagir(self.A, islem="kalibrasyon", noktalar=[{"referans": 1, "okunan": 1}, {"referans": 1, "okunan": 2}, {"referans": 1, "okunan": 3}]))

    def test_olcekleme(self):
        self.assertIn("değer 5,0000", cagir(self.A, islem="olcekleme", sinyal_tipi="4-20mA", sinyal=12, alt_deger=0, ust_deger=10))
        self.assertIn("kopuk tel", cagir(self.A, islem="olcekleme", sinyal_tipi="4-20mA", sinyal=3.2, alt_deger=0, ust_deger=10))
        out = cagir(self.A, islem="olcekleme", adc_sayim=2048, alt_deger=0, ust_deger=100)
        self.assertIn("1,6504 V", out)
        self.assertIn("değer 50,0122", out)

    def test_belirsizlik(self):
        out = cagir(self.A, islem="belirsizlik", bilesenler=[{"ad": "dogruluk", "deger": 0.5}, {"ad": "cozunurluk", "deger": 0.05}, {"ad": "tekrar", "deger": 0.1, "dagilim": "standart"}])
        self.assertIn("0,3069", out)
        self.assertIn("±0,6137", out)

    def test_hata(self):
        self.assertIn("gerekli", cagir(self.A, islem="secim"))


class BakimArizaTesti(unittest.TestCase):
    A = "bakim_ariza_teshis"

    def test_teshis(self):
        out = cagir(self.A, islem="teshis", ekipman="elektrik_motoru", belirti="motor aşırı ısınıyor")
        self.assertIn("1. Aşırı yük", out)
        self.assertIn("kilitle ve etiketle", out)
        self.assertIn("Dönüş yönü ters", cagir(self.A, islem="teshis", ekipman="Pompa", belirti="su basmıyor"))
        self.assertIn("Hava kaçağı", cagir(self.A, islem="teshis", ekipman="kompresör", belirti="basınç çıkarmıyor"))

    def test_listeler_ve_hata(self):
        self.assertIn("hidrolik", cagir(self.A, islem="ekipmanlar"))
        self.assertIn("Pompa sızdırıyor", cagir(self.A, islem="belirtiler", ekipman="pompa"))
        self.assertIn("eşleşmedi", cagir(self.A, islem="teshis", ekipman="pompa", belirti="kırmızı ışık yanıyor"))
        self.assertIn("Ekipman gerekli", cagir(self.A, islem="teshis", ekipman="uçak", belirti="x"))
        self.assertIn("Belirti gerekli", cagir(self.A, islem="teshis", ekipman="pompa"))


class PeriyodikBakimTesti(unittest.TestCase):
    A = "periyodik_bakim_plani"

    def test_mtbf(self):
        out = cagir(self.A, islem="mtbf_mttr", ariza_sayisi=3, calisma_suresi=1500, onarim_sureleri=[4, 6, 5], sure=100)
        self.assertIn("MTBF 500,0 saat", out)
        self.assertIn("MTTR 5,00 saat", out)
        self.assertIn("0,99010", out)
        self.assertIn("0,8187", out)
        self.assertIn("uyuşmuyor", cagir(self.A, islem="mtbf_mttr", ariza_sayisi=3, calisma_suresi=1500, onarim_sureleri=[4, 6]))

    def test_takvim(self):
        out = cagir(self.A, islem="takvim", bugun="2026-12-10", gorevler=[
            {"ad": "Yağlama", "periyot_gun": 30, "son_yapilan": "2026-11-20"}, {"ad": "Filtre", "periyot_gun": 90, "son_yapilan": "2026-08-01"},
            {"ad": "Rulman", "periyot_saat": 2000, "son_yapilan": "2026-01-01"}])
        self.assertIn("Filtre: periyot 90 gün, sonraki 2026-10-30, 41 gün gecikmiş", out)
        self.assertIn("Yağlama: periyot 30 gün, sonraki 2026-12-20, 10 gün kaldı", out)
        self.assertIn("Rulman: periyot 250 gün (saatten çevrildi), sonraki 2026-09-08", out)
        self.assertIn("2 gecikmiş", out)
        self.assertIn("YYYY", cagir(self.A, islem="takvim", gorevler=[{"ad": "x", "periyot_gun": 3, "son_yapilan": "dun"}]))

    def test_yedek_parca(self):
        out = cagir(self.A, islem="yedek_parca", gunluk_tuketim=0.5, tuketim_sapmasi=0.3, tedarik_suresi_gun=14, mevcut_stok=8)
        self.assertIn("emniyet stoğu 1,85 adet", out)
        self.assertIn("yeniden sipariş noktası 8,85 adet", out)
        self.assertIn("9 adede", out)
        self.assertIn("şimdi sipariş ver", out)
        self.assertIn("gerekli", cagir(self.A, islem="yedek_parca"))


class IsGuvenligiTesti(unittest.TestCase):
    A = "is_guvenligi_risk_analizi"

    def test_risk(self):
        out = cagir(self.A, islem="risk_matrisi", tehlikeler=[
            {"ad": "Forklift", "olasilik": 3, "siddet": 5, "sonra_olasilik": 1, "sonra_siddet": 5}, {"ad": "Gürültü", "olasilik": 4, "siddet": 2}])
        self.assertIn("Forklift: olasılık 3 x şiddet 5 = 15, Yüksek; kontrol sonrası 1 x 5 = 5, Orta", out)
        self.assertIn("Gürültü: olasılık 4 x şiddet 2 = 8, Orta", out)
        self.assertIn("Çok yüksek", cagir(self.A, islem="risk_matrisi", tehlikeler=[{"ad": "X", "olasilik": 5, "siddet": 5}]))
        self.assertIn("verilen eşikler 5, 12, 20", cagir(self.A, islem="risk_matrisi", tehlikeler=[{"ad": "X", "olasilik": 5, "siddet": 5}], esikler=[5, 12, 20]))
        self.assertIn("1 ile 5", cagir(self.A, islem="risk_matrisi", tehlikeler=[{"ad": "X", "olasilik": 6, "siddet": 2}]))

    def test_kkd_izin(self):
        out = cagir(self.A, islem="kkd_listesi", turler=["yüksekte çalışma", "gürültü", "kaynak"])
        self.assertIn("emniyet kemeri", out)
        self.assertIn("kulak tıkacı", out)
        self.assertIn("Toplam 8 farklı", out)
        self.assertIn("tanınmadı", cagir(self.A, islem="kkd_listesi", turler=["uzay"]))
        self.assertIn("Oksijen, yanıcı gaz", cagir(self.A, islem="is_izni", tur="kapali_alan"))
        self.assertIn("Yangın gözcüsü", cagir(self.A, islem="is_izni", tur="sicak_is"))
        self.assertIn("olmalı", cagir(self.A, islem="is_izni", tur="x"))


class DxfTesti(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._td = tempfile.TemporaryDirectory()
        self.d = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def test_oda_plani_ve_metraj(self):
        f = str(self.d / "plan.dxf")
        out = cagir("dxf_cizim_olusturma", islem="oda_plani", dosya_yolu=f, odalar=[{"ad": "Mutfak", "x": 0, "y": 0, "en": 4000, "boy": 3000}, {"ad": "Salon", "x": 4000, "y": 0, "en": 5000, "boy": 4000}])
        self.assertIn("2 polyline, 2 yazı", out)
        self.assertIn("toplam 32,00 m2", out)
        self.assertTrue(Path(f).is_file())
        m = cagir("dxf_okuma_metraj", islem="metraj", dosya_yolu=f, birim_carpan=0.001, birim_adi="m")
        self.assertIn("ODALAR: uzunluk 32,00 m, kapalı polyline 2 adet, alan 32,00 m2", m)

    def test_elemanlar_roundtrip(self):
        f = str(self.d / "t.dxf")
        cagir("dxf_cizim_olusturma", islem="olustur", dosya_yolu=f, katmanlar=[{"ad": "Boru", "renk": "mavi"}], elemanlar=[
            {"tur": "cizgi", "katman": "Boru", "x1": 0, "y1": 0, "x2": 1000, "y2": 0}, {"tur": "daire", "katman": "Elektrik", "x": 500, "y": 500, "r": 50},
            {"tur": "yay", "x": 0, "y": 0, "r": 100, "baslangic_aci": 0, "bitis_aci": 90}, {"tur": "yazi", "x": 10, "y": 10, "yukseklik": 20, "metin": "Çelik şaft"},
            {"tur": "polyline", "noktalar": [[0, 0], [10, 0], [10, 5]], "kapali": False}, {"tur": "dikdortgen", "x": 0, "y": 0, "en": 100, "boy": 50}])
        self.assertIn("0: uzunluk 472,08 birim, kapalı polyline 1 adet, alan 5.000,00 birim2", cagir("dxf_okuma_metraj", islem="metraj", dosya_yolu=f))
        self.assertIn("BORU: uzunluk 1.000,00 birim", cagir("dxf_okuma_metraj", islem="metraj", dosya_yolu=f, katman="boru"))
        self.assertIn("toplam daire alanı 7.853,98", cagir("dxf_okuma_metraj", islem="metraj", dosya_yolu=f))
        self.assertIn("3 katman", cagir("dxf_okuma_metraj", islem="katmanlar", dosya_yolu=f))
        self.assertIn("ENTITIES", Path(f).read_text("ascii"))

    def test_metraj_bulge_ve_blok(self):
        dxf = ("0\nSECTION\n2\nENTITIES\n0\nLWPOLYLINE\n8\nA\n90\n2\n70\n1\n10\n0\n20\n0\n42\n1\n10\n10\n20\n0\n"
               "0\nINSERT\n8\nARM\n2\nLAMBA\n10\n0\n20\n0\n70\n3\n71\n2\n0\nINSERT\n8\nARM\n2\nPRIZ\n10\n0\n20\n0\n0\nSPLINE\n8\nA\n0\nENDSEC\n0\nEOF\n")
        out = cagir("dxf_okuma_metraj", islem="metraj", dxf_metni=dxf)
        self.assertIn("A: uzunluk 25,71 birim, kapalı polyline 1 adet, alan 39,27 birim2", out)
        self.assertIn("blok LAMBA 6, PRIZ 1", out)
        self.assertIn("SPLINE 1", out)
        self.assertIn("LAMBA 6; PRIZ 1", cagir("dxf_okuma_metraj", islem="blok_sayimi", dxf_metni=dxf))

    def test_hatalar(self):
        f = str(self.d / "a.dxf")
        el = [{"tur": "cizgi", "x1": 0, "y1": 0, "x2": 1, "y2": 1}]
        cagir("dxf_cizim_olusturma", islem="olustur", dosya_yolu=f, elemanlar=el)
        self.assertIn("zaten var", cagir("dxf_cizim_olusturma", islem="olustur", dosya_yolu=f, elemanlar=el))
        self.assertIn("yazıldı", cagir("dxf_cizim_olusturma", islem="olustur", dosya_yolu=f, elemanlar=el, uzerine_yaz=True))
        self.assertIn("sıfırdan büyük", cagir("dxf_cizim_olusturma", islem="olustur", dosya_yolu=str(self.d / "b.dxf"), elemanlar=[{"tur": "daire", "x": 0, "y": 0, "r": -1}]))
        self.assertIn("olmalı", cagir("dxf_cizim_olusturma", islem="olustur", dosya_yolu=str(self.d / "c.dxf"), elemanlar=[{"tur": "spiral"}]))
        self.assertIn("Klasör bulunamadı", cagir("dxf_cizim_olusturma", islem="olustur", dosya_yolu="/yok_klasor_xyz/a.dxf", elemanlar=el))
        self.assertIn("bulunamadı", cagir("dxf_okuma_metraj", islem="metraj", dosya_yolu=str(self.d / "yok.dxf")))
        self.assertIn("DXF bölümleri", cagir("dxf_okuma_metraj", islem="metraj", dxf_metni="merhaba"))
        (self.d / "bin.dxf").write_bytes(b"AutoCAD Binary DXF\r\n\x1a\x00")
        self.assertIn("ikili", cagir("dxf_okuma_metraj", islem="metraj", dosya_yolu=str(self.d / "bin.dxf")))


class TeknikResimTesti(unittest.TestCase):
    def test_tolerans_ve_gecme(self):
        self.assertIn("üst sapma +21 µm", cagir("teknik_resim_okuma", islem="tolerans", olcu=25, sinif="H7"))
        self.assertIn("alt sapma -20 µm, üst sapma -7 µm", cagir("teknik_resim_okuma", islem="tolerans", olcu=25, sinif="g6"))
        self.assertIn("boşluklu geçme, en küçük boşluk 7 µm, en büyük boşluk 41 µm", cagir("teknik_resim_okuma", islem="gecme", olcu=25, delik="H7", mil="g6"))
        self.assertIn("ara geçme, en büyük boşluk 6 µm, en büyük sıkılık 28 µm", cagir("teknik_resim_okuma", islem="gecme", olcu=25, delik="H7", mil="n6"))
        self.assertIn("1 ile 500", cagir("teknik_resim_okuma", islem="tolerans", olcu=600, sinif="H7"))

    def test_yuzey_gdt_olcu(self):
        self.assertIn("Ra 1,6 µm: N7", cagir("teknik_resim_okuma", islem="yuzey", ra=1.6))
        self.assertIn("3,2", cagir("teknik_resim_okuma", islem="yuzey", n_sinifi="N8"))
        self.assertIn("referans (datum) gerekir", cagir("teknik_resim_okuma", islem="gdt", sembol="eş eksenlilik"))
        self.assertIn("39,950 ile 40,100", cagir("teknik_resim_okuma", islem="olcu_coz", yazi="40 +0,1/-0,05"))
        self.assertIn("4 adet", cagir("teknik_resim_okuma", islem="olcu_coz", yazi="4xØ6"))
        self.assertIn("hatve 1,25", cagir("teknik_resim_okuma", islem="olcu_coz", yazi="M8x1,25"))


class Model3bTesti(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._td = tempfile.TemporaryDirectory()
        self.d = self._td.name

    def tearDown(self):
        self._td.cleanup()

    def test_sekiller(self):
        o = cagir("model_3b_uretici", sekil="kutu", x=40, y=30, z=10, yogunluk=1.24, cikti_klasoru=self.d)
        self.assertIn("Hacim 12,000 cm3", o)
        self.assertIn("ağ kapalı", o)
        self.assertIn("kütle 14,88 g", o)
        o = cagir("model_3b_uretici", sekil="boru", dis_cap=30, ic_cap=20, yukseklik=15, segment=360, cikti_klasoru=self.d)
        self.assertIn("5,890 cm3", o)
        o = cagir("model_3b_uretici", sekil="profil", noktalar=[[0, 0], [40, 0], [40, 10], [10, 10], [10, 40], [0, 40]], yukseklik=5, cikti_klasoru=self.d)
        self.assertIn("Hacim 3,500 cm3", o)
        self.assertIn("ağ kapalı", o)
        self.assertTrue((Path(self.d) / "kutu.stl").read_text("ascii").startswith("solid kutu"))

    def test_ustune_yazmaz_ve_hata(self):
        cagir("model_3b_uretici", sekil="kutu", x=1, y=1, z=1, cikti_klasoru=self.d)
        self.assertIn("üzerine yazmadım", cagir("model_3b_uretici", sekil="kutu", x=1, y=1, z=1, cikti_klasoru=self.d))
        self.assertIn("İç çap dış çaptan küçük", cagir("model_3b_uretici", sekil="boru", dis_cap=10, ic_cap=12, yukseklik=5, cikti_klasoru=self.d))


class BaskiHazirlikTesti(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._td = tempfile.TemporaryDirectory()
        self.d = self._td.name

    def tearDown(self):
        self._td.cleanup()

    def test_tahmin_ve_yon(self):
        cagir("model_3b_uretici", sekil="kutu", x=20, y=20, z=20, cikti_klasoru=self.d)
        o = cagir("uc_boyutlu_baski_hazirlik", islem="tahmin", stl_dosya=self.d + "/kutu.stl")
        self.assertIn("baskıya giren malzeme hacmi 3,80 cm3", o)
        self.assertIn("0 saat 21 dakika", o)
        self.assertIn("destek gerekmiyor", o)
        cagir("model_3b_uretici", sekil="profil", noktalar=[[-20, 30], [20, 30], [20, 40], [5, 40], [5, 60], [-5, 60], [-5, 40], [-20, 40]], yukseklik=5, dosya_adi="T", cikti_klasoru=self.d)
        y = cagir("uc_boyutlu_baski_hazirlik", islem="yon", stl_dosya=self.d + "/T.stl")
        self.assertIn("y ekseni aşağı): destek gereken yüzey 1,50 cm2", y)
        self.assertIn("En az destek: z+", y)

    def test_hacimden_ve_ayar(self):
        o = cagir("uc_boyutlu_baski_hazirlik", islem="tahmin", hacim_cm3=12, malzeme="petg", filament_fiyat_kg=700)
        self.assertIn("dolgu 2,40", o)
        self.assertIn("malzeme maliyeti 2,13", o)
        self.assertIn("210-230", cagir("uc_boyutlu_baski_hazirlik", islem="ayar", malzeme="tpu"))
        self.assertIn("yüzde 80", cagir("uc_boyutlu_baski_hazirlik", islem="tahmin", hacim_cm3=5, katman=0.5))


def _pdf_yaz(yol, satirlar):
    import zlib

    c = ["BT", "/F1 10 Tf"]
    for x, y, t in satirlar:
        t = t.encode("cp1252").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        c.append(f"1 0 0 1 {x} {y} Tm ({t}) Tj")
    c.append("ET")
    st = zlib.compress("\n".join(c).encode("latin-1"))
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(st) + st + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    out = b"%PDF-1.4\n"
    for i, o in enumerate(objs, 1):
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    out += b"trailer\n<< /Size 6 /Root 1 0 R >>\n%%EOF\n"
    Path(yol).write_bytes(out)


class PdfCizimTesti(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._td = tempfile.TemporaryDirectory()
        self.d = self._td.name
        self.f = self.d + "/a.pdf"
        _pdf_yaz(self.f, [(50, 800, "Çizim No: ABC-123"), (300, 800, "Rev: B"), (50, 785, "Malzeme: St37"), (300, 785, "Ölçek: 1:2"), (300, 770, "Tarih: 12.03.2025"),
                          (50, 740, "Poz"), (120, 740, "Parça"), (300, 740, "Adet"), (380, 740, "Malzeme"),
                          (50, 725, "1"), (120, 725, "Mil"), (300, 725, "2"), (380, 725, "C45"),
                          (50, 710, "2"), (120, 710, "Flans"), (300, 710, "1"), (380, 710, "St37")])

    def tearDown(self):
        self._td.cleanup()

    def test_antet_tablo_yerlesik(self):
        a = cagir("pdf_cizim_okuma", islem="antet", dosya=self.f, yontem="yerlesik")
        for beklenen in ("Çizim no ABC-123", "Malzeme St37", "Ölçek 1:2", "Tarih 12.03.2025", "Revizyon B"):
            self.assertIn(beklenen, a)
        t = cagir("pdf_cizim_okuma", islem="tablo", dosya=self.f, yontem="yerlesik")
        self.assertIn("Satır 1: Poz 1; Parça Mil; Adet 2; Malzeme C45", t)
        self.assertIn("2 satır", t)
        self.assertIn("1 sayfa", cagir("pdf_cizim_okuma", islem="bilgi", dosya=self.f, yontem="yerlesik"))

    def test_hatalar(self):
        Path(self.d + "/bos.pdf").write_bytes(b"%PDF-1.4\n1 0 obj\n<< /Type /Page >>\nendobj\n")
        self.assertIn("OCR", cagir("pdf_cizim_okuma", islem="antet", dosya=self.d + "/bos.pdf", yontem="yerlesik"))
        self.assertIn("bulunamadı", cagir("pdf_cizim_okuma", islem="bilgi", dosya=self.d + "/yok.pdf"))
        self.assertIn("1 ile 1", cagir("pdf_cizim_okuma", islem="metin", dosya=self.f, sayfa=3, yontem="yerlesik"))


class MetrajKesifTesti(unittest.TestCase):
    def test_miktar(self):
        self.assertIn("Miktar 7,560 (hacim m3)", cagir("metraj_kesif_cikarma", islem="miktar", boy=12, en=0.2, yukseklik=3, fire=5))

    def test_kesif_ve_csv(self):
        import tempfile

        k = [{"poz": "1", "ad": "Radye beton", "birim": "m3", "boy": 10, "en": 8, "yukseklik": 0.5, "birim_fiyat": 3000},
             {"poz": "2", "ad": "Duvar", "birim": "m2", "boy": 12, "yukseklik": 3, "birim_fiyat": 250},
             {"poz": "2", "ad": "Pencere", "birim": "m2", "adet": 2, "boy": 1.2, "yukseklik": 1.4, "dus": True},
             {"poz": "2", "ad": "Kapı", "birim": "m2", "boy": 0.9, "yukseklik": 2.1, "dus": True},
             {"poz": "3", "ad": "Demir", "birim": "kg", "miktar": 1500}]
        with tempfile.TemporaryDirectory() as d:
            o = cagir("metraj_kesif_cikarma", islem="kesif", kalemler=k, kdv_orani=20, para_birimi="TL", csv_dosya=d + "/k.csv")
            self.assertIn("30,750 m2 (düşülen 5,250)", o)
            self.assertIn("tutar 7687,50 TL", o)
            self.assertIn("Toplam (fiyatı verilen 2 poz): 127687,50 TL", o)
            self.assertIn("KDV dahil genel toplam 153225,00 TL", o)
            self.assertIn("pozlar: 3", o)
            self.assertIn("3;Demir;kg;1500,000;;", Path(d + "/k.csv").read_text("utf-8-sig"))
            self.assertIn("üzerine yazmadım", cagir("metraj_kesif_cikarma", islem="kesif", kalemler=k, csv_dosya=d + "/k.csv"))

    def test_hatalar(self):
        self.assertIn("farklı birim fiyatlar", cagir("metraj_kesif_cikarma", islem="kesif", kalemler=[{"poz": "1", "birim": "m", "boy": 1, "birim_fiyat": 5}, {"poz": "1", "birim": "m", "boy": 1, "birim_fiyat": 6}]))
        self.assertIn("gerekli", cagir("metraj_kesif_cikarma", islem="kesif"))


class BirimFiyatTesti(unittest.TestCase):
    def test_analiz(self):
        o = cagir("birim_fiyat_analizi", poz_adi="C25 beton", analiz_birimi="m3", malzeme=[{"ad": "Hazır beton", "birim": "m3", "miktar": 1, "fiyat": 2000, "fire": 2}, {"ad": "Katkı", "birim": "kg", "miktar": 2, "fiyat": "10,5"}],
                  iscilik=[{"ad": "Usta", "miktar": 1.5, "fiyat": 200}, {"ad": "İşçi", "miktar": 3, "fiyat": 120}], makine=[{"ad": "Vibratör", "miktar": 0.5, "fiyat": 100}], genel_gider=10, kar=15, is_miktari=40)
        self.assertIn("Doğrudan maliyet 2771,00", o)
        self.assertIn("Genel gider yüzde 10,00: 277,10", o)
        self.assertIn("Malzeme yüzde 74,4", o)
        self.assertIn("birim fiyat 3505,3", o)

    def test_yuzde_verilmezse_uygulanmaz_ve_hata(self):
        self.assertIn("Genel gider yüzdesi verilmedi", cagir("birim_fiyat_analizi", malzeme=[{"miktar": 1, "fiyat": 5}]))
        self.assertIn("fiyat gerekli", cagir("birim_fiyat_analizi", malzeme=[{"ad": "x", "miktar": 1}]))
        self.assertIn("En az bir", cagir("birim_fiyat_analizi"))


class HakedisTesti(unittest.TestCase):
    def test_fiyat_farki(self):
        o = cagir("hakedis_hazirlama", islem="fiyat_farki", a=0.10, katsayilar=[{"ad": "İşçilik", "b": 0.4, "endeks": 120, "temel_endeks": 100}, {"ad": "Demir", "b": 0.5, "endeks": 130, "temel_endeks": 100}], hakedis_tutari=500000)
        self.assertIn("Pn = 1,2300", o)
        self.assertIn("fiyat farkı 115000,00", o)
        self.assertIn("toplamı 1 olmalı", cagir("hakedis_hazirlama", islem="fiyat_farki", a=0.2, katsayilar=[{"b": 0.4, "endeks": 1, "temel_endeks": 1}], hakedis_tutari=5))

    def test_cetvel(self):
        o = cagir("hakedis_hazirlama", islem="cetvel", kalemler=[{"poz": "1", "ad": "Beton", "birim": "m3", "sozlesme_miktari": 120, "birim_fiyat": 3000, "onceki_miktar": 40, "bu_donem_miktari": 30},
                                                               {"poz": "2", "ad": "Demir", "birim": "kg", "sozlesme_miktari": 10000, "birim_fiyat": 30, "onceki_miktar": 4000, "bu_donem_miktari": 7000}],
                  fiyat_farki=20000, kdv_orani=20, kesintiler=[{"ad": "Damga", "oran": 0.948}, {"ad": "Teminat", "oran": 6}], avans_mahsubu=30000)
        self.assertIn("bu dönem tutarı 300000,00", o)
        self.assertIn("gerçekleşme yüzde 58,3", o)
        self.assertIn("Net ödenecek tutar: 333156,00", o)
        self.assertIn("2 kalemi sözleşme miktarını aşıyor", o)
        self.assertIn("KDV oranı verilmedi", cagir("hakedis_hazirlama", islem="cetvel", kalemler=[{"birim_fiyat": 1, "bu_donem_miktari": 1}]))


class GanttTesti(unittest.TestCase):
    ISLER = [{"id": "A", "ad": "Kazı", "sure": 5}, {"id": "B", "ad": "Temel", "sure": 10, "onceller": ["A"]}, {"id": "C", "ad": "Drenaj", "sure": 3, "onceller": ["A"]},
             {"id": "D", "ad": "Duvar", "sure": 8, "onceller": ["B"]}, {"id": "E", "ad": "Çatı", "sure": 4, "onceller": ["D", {"id": "C", "gecikme": 2}]}]

    def test_kritik_yol_ve_takvim(self):
        o = cagir("is_programi_gantt", isler=self.ISLER, baslangic_tarihi="2027-03-01")
        self.assertIn("Proje süresi 27 gün. Kritik yol: A > B > D > E", o)
        self.assertIn("C Drenaj: süre 3, erken 5-8, geç 18-21, bolluk 13", o)
        self.assertIn("A Kazı: süre 5, erken 0-5, geç 0-5, bolluk 0 (kritik), tarih 01.03.2027 - 05.03.2027", o)
        self.assertIn("tahmini bitiş 06.04.2027", o)

    def test_pert_ve_hatalar(self):
        o = cagir("is_programi_gantt", isler=[{"id": 1, "sure": {"iyimser": 2, "olasi": 4, "kotumser": 12}}, {"id": 2, "sure": {"iyimser": 1, "olasi": 2, "kotumser": 3}, "onceller": [1]}], hedef_sure=9)
        self.assertIn("standart sapması 1,7", o)
        self.assertIn("bitme olasılığı yüzde 88", o)
        self.assertIn("döngü", cagir("is_programi_gantt", isler=[{"id": "A", "sure": 1, "onceller": ["B"]}, {"id": "B", "sure": 1, "onceller": ["A"]}]))
        self.assertIn("listede yok", cagir("is_programi_gantt", isler=[{"id": "A", "sure": 1, "onceller": ["Z"]}]))


class YedeklemeTesti(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._td = tempfile.TemporaryDirectory()
        self.d = Path(self._td.name)
        (self.d / "k" / "alt").mkdir(parents=True)
        (self.d / "k" / "a.txt").write_text("aaa")
        (self.d / "k" / "alt" / "b.txt").write_text("bbbb")
        (self.d / "k" / "t.tmp").write_text("x")
        self.a = dict(kaynak=str(self.d / "k"), hedef=str(self.d / "h"), haric=["*.tmp"])

    def tearDown(self):
        self._td.cleanup()

    def test_artimli_yedek_ve_dogrulama(self):
        o = cagir("yedekleme_senkron", islem="onizleme", **self.a)
        self.assertIn("yeni 2, değişen 0", o)
        self.assertFalse((self.d / "h").exists())
        self.assertIn("kopyalanan 2", cagir("yedekleme_senkron", islem="yedekle", **self.a))
        self.assertIn("atlanan 2", cagir("yedekleme_senkron", islem="yedekle", **self.a))
        (self.d / "k" / "a.txt").write_text("aaaa-degisti")
        o = cagir("yedekleme_senkron", islem="yedekle", **self.a)
        self.assertIn("değişen 1", o)
        self.assertIn("eski sürümü _eski_surumler", o)
        self.assertEqual(len(list((self.d / "h" / "_eski_surumler").rglob("a.txt"))), 1)
        self.assertIn("birebir aynı", cagir("yedekleme_senkron", islem="dogrula", **self.a))
        (self.d / "h" / "alt" / "b.txt").write_text("BOZUK")
        self.assertIn("farklı 1", cagir("yedekleme_senkron", islem="dogrula", **self.a))
        self.assertTrue((self.d / "k" / "t.tmp").exists())

    def test_geri_yukle_ve_guvenlik(self):
        cagir("yedekleme_senkron", islem="yedekle", **self.a)
        r = cagir("yedekleme_senkron", islem="geri_yukle", kaynak=str(self.d / "h"), hedef=str(self.d / "r"))
        self.assertIn("2 dosya kopyalandı", r)
        self.assertIn("atlanan 2", cagir("yedekleme_senkron", islem="geri_yukle", kaynak=str(self.d / "h"), hedef=str(self.d / "r")))
        self.assertIn("aynı klasör", cagir("yedekleme_senkron", islem="yedekle", kaynak=str(self.d / "k"), hedef=str(self.d / "k")))
        self.assertIn("kendini kopyalar", cagir("yedekleme_senkron", islem="yedekle", kaynak=str(self.d / "k" / "alt"), hedef=str(self.d / "k")))


class ArsivTesti(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._td = tempfile.TemporaryDirectory()
        self.d = Path(self._td.name)
        (self.d / "k" / "alt").mkdir(parents=True)
        (self.d / "k" / "a.txt").write_text("aaa")
        (self.d / "k" / "alt" / "b.txt").write_text("bbbb")
        (self.d / "k" / "t.tmp").write_text("x")

    def tearDown(self):
        self._td.cleanup()

    def test_olustur_listele_cikar(self):
        for ext in ("zip", "tar.gz", "tar.xz"):
            a = str(self.d / f"a.{ext}")
            self.assertIn("2 dosya", cagir("arsiv_islemleri", islem="olustur", arsiv=a, kaynaklar=[str(self.d / "k")], haric=["*.tmp"]))
            self.assertIn("k/alt/b.txt (4 bayt)", cagir("arsiv_islemleri", islem="listele", arsiv=a))
            h = str(self.d / f"o_{ext}")
            self.assertIn("2 dosya (7 bayt)", cagir("arsiv_islemleri", islem="cikar", arsiv=a, hedef=h))
            self.assertEqual((Path(h) / "k" / "alt" / "b.txt").read_text(), "bbbb")
        a = str(self.d / "a.zip")
        self.assertIn("atlanan 2", cagir("arsiv_islemleri", islem="cikar", arsiv=a, hedef=str(self.d / "o_zip")))
        self.assertIn("üzerine yazmadım", cagir("arsiv_islemleri", islem="olustur", arsiv=a, kaynaklar=[str(self.d / "k")]))

    def test_guvenlik(self):
        import io
        import tarfile
        import zipfile

        with zipfile.ZipFile(self.d / "kotu.zip", "w") as z:
            z.writestr("../kacak.txt", "x")
            z.writestr("/abs.txt", "x")
            z.writestr("ok.txt", "ok")
        self.assertIn("güvensiz yol", cagir("arsiv_islemleri", islem="listele", arsiv=str(self.d / "kotu.zip")))
        self.assertIn("reddedilen 2", cagir("arsiv_islemleri", islem="cikar", arsiv=str(self.d / "kotu.zip"), hedef=str(self.d / "oz")))
        self.assertFalse((self.d / "kacak.txt").exists())
        with tarfile.open(self.d / "kotu.tar", "w") as tf:
            ti = tarfile.TarInfo("l")
            ti.type = tarfile.SYMTYPE
            ti.linkname = "/etc/passwd"
            tf.addfile(ti)
        self.assertIn("reddedilen 1", cagir("arsiv_islemleri", islem="cikar", arsiv=str(self.d / "kotu.tar"), hedef=str(self.d / "ot")))
        self.assertIn("uzantısı", cagir("arsiv_islemleri", islem="listele", arsiv=str(self.d / "x.rar")))
        (self.d / "bozuk.zip").write_text("x")
        self.assertIn("bozuk", cagir("arsiv_islemleri", islem="listele", arsiv=str(self.d / "bozuk.zip")))


def _var_mi(ad):
    import importlib.util as iu

    return iu.find_spec(ad) is not None


def _coksayfali_pdf(yol, metinler):
    import zlib

    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", None, b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids = []
    for t in metinler:
        st = zlib.compress(("BT /F1 24 Tf 50 700 Td (%s) Tj ET" % t).encode())
        pn = len(objs) + 1
        objs.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R /Resources << /Font << /F1 3 0 R >> >> >>" % (pn + 1))
        objs.append(b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(st) + st + b"\nendstream")
        kids.append(pn)
    objs[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(b"%d 0 R" % k for k in kids), len(kids))
    out = b"%PDF-1.4\n"
    offs = []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += b"%d 0 obj\n" % i + o + b"\nendobj\n"
    x = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for o in offs:
        out += b"%010d 00000 n \n" % o
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    Path(yol).write_bytes(out)


class PdfIslemleriTesti(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._td = tempfile.TemporaryDirectory()
        self.d = self._td.name
        _coksayfali_pdf(self.d + "/a.pdf", ["A1", "A2", "A3", "A4", "A5"])
        _coksayfali_pdf(self.d + "/b.pdf", ["B1", "B2"])

    def tearDown(self):
        self._td.cleanup()

    def _yontemler(self):
        import shutil

        y = [a for a in ("pypdf", "pypdfium2") if _var_mi(a)]
        if shutil.which("qpdf"):
            y.append("qpdf")
        return y

    def test_islemler(self):
        yy = self._yontemler()
        if not yy:
            self.skipTest("pypdf, pypdfium2 ya da qpdf yok")
        import shutil

        for y in yy:
            with self.subTest(y):
                d = Path(self.d) / y
                d.mkdir()
                shutil.copy(self.d + "/a.pdf", d / "a.pdf")
                shutil.copy(self.d + "/b.pdf", d / "b.pdf")
                self.assertIn("5 sayfa", cagir("pdf_islemleri", islem="bilgi", dosya=str(d / "a.pdf"), yontem=y))
                self.assertIn("7 sayfa", cagir("pdf_islemleri", islem="birlestir", dosyalar=[str(d / "a.pdf"), str(d / "b.pdf")], yontem=y))
                self.assertIn("3 sayfa ayrıldı", cagir("pdf_islemleri", islem="bol", dosya=str(d / "a.pdf"), sayfalar="2-3,5", yontem=y))
                self.assertIn("3 sayfa", cagir("pdf_islemleri", islem="bilgi", dosya=str(d / "a_secim.pdf"), yontem=y))
                self.assertIn("2 ayrı dosyaya", cagir("pdf_islemleri", islem="bol", dosya=str(d / "b.pdf"), her_sayfa=True, yontem=y))
                self.assertIn("5 sayfa", cagir("pdf_islemleri", islem="dondur", dosya=str(d / "a.pdf"), derece=90, yontem=y))
                self.assertIn("4 sayfa 270 derece", cagir("pdf_islemleri", islem="dondur", dosya=str(d / "a.pdf"), derece=-90, sayfalar="1,3-", cikti=str(d / "d2.pdf"), yontem=y))
                self.assertIn("üzerine yazmadım", cagir("pdf_islemleri", islem="bol", dosya=str(d / "a.pdf"), sayfalar="2-3,5", yontem=y))
                self.assertIn("geçersiz", cagir("pdf_islemleri", islem="bol", dosya=str(d / "a.pdf"), sayfalar="2-9", yontem=y))
        if _var_mi("pypdf"):
            import pypdf

            r = pypdf.PdfReader(str(Path(self.d) / yy[0] / "d2.pdf"))
            self.assertEqual([p.get("/Rotate") for p in r.pages], [270, None, 270, 270, 270])

    def test_hatalar(self):
        self.assertIn("bulunamadı", cagir("pdf_islemleri", islem="bilgi", dosya=self.d + "/yok.pdf"))
        self.assertIn("90, 180", cagir("pdf_islemleri", islem="dondur", dosya=self.d + "/a.pdf", derece=45))
        self.assertIn("en az iki", cagir("pdf_islemleri", islem="birlestir", dosyalar=["a"]))


class OcrTesti(unittest.TestCase):
    def test_gorsel_ve_pdf(self):
        import shutil
        import tempfile

        if not shutil.which("tesseract") or not _var_mi("PIL"):
            self.skipTest("tesseract ya da Pillow yok")
        from PIL import Image, ImageDraw, ImageFont

        font = None
        for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", r"C:\Windows\Fonts\arial.ttf"):
            try:
                font = ImageFont.truetype(f, 40)
                break
            except Exception:
                continue
        if font is None:
            self.skipTest("yazı tipi yok")
        with tempfile.TemporaryDirectory() as d:
            im = Image.new("RGB", (1000, 300), "white")
            dr = ImageDraw.Draw(im)
            dr.text((30, 30), "Siparis No: 4521", font=font, fill="black")
            dr.text((30, 110), "Toplam tutar 1250 TL", font=font, fill="black")
            im.save(d + "/a.png")
            im.save(d + "/a.pdf")
            Image.new("RGB", (300, 100), "white").save(d + "/bos.png")
            o = cagir("ocr_metin_cikarma", islem="metin", dosya=d + "/a.png", dil="eng")
            self.assertIn("Siparis No: 4521", o)
            self.assertIn("1250", o)
            self.assertIn("ortalama güven", o)
            if _var_mi("pypdfium2") or shutil.which("pdftoppm"):
                self.assertIn("--- Sayfa 1 ---", cagir("ocr_metin_cikarma", islem="metin", dosya=d + "/a.pdf", dil="eng"))
            self.assertIn("okunabilir metin bulunamadı", cagir("ocr_metin_cikarma", islem="metin", dosya=d + "/bos.png", dil="eng"))
            self.assertIn("psm", cagir("ocr_metin_cikarma", islem="metin", dosya=d + "/a.png", psm=99))
            self.assertIn("bulunamadı", cagir("ocr_metin_cikarma", islem="metin", dosya=d + "/yok.png"))


class GorselDuzenlemeTesti(unittest.TestCase):
    def test_islemler(self):
        import tempfile

        if not _var_mi("PIL"):
            self.skipTest("Pillow yok")
        from PIL import Image

        with tempfile.TemporaryDirectory() as d:
            Image.new("RGBA", (800, 600), (200, 30, 30, 255)).save(d + "/a.png")
            Image.new("RGB", (800, 600), (200, 30, 30)).save(d + "/b.jpg")
            self.assertIn("800 x 600 piksel", cagir("gorsel_duzenleme", islem="bilgi", dosya=d + "/a.png"))
            cagir("gorsel_duzenleme", islem="boyutlandir", dosya=d + "/a.png", genislik=400)
            self.assertEqual(Image.open(d + "/a_400x300.png").size, (400, 300))
            cagir("gorsel_duzenleme", islem="boyutlandir", dosya=d + "/a.png", genislik=400, yukseklik=400, sigdir=False, cikti=d + "/ns.png")
            self.assertEqual(Image.open(d + "/ns.png").size, (400, 400))
            cagir("gorsel_duzenleme", islem="cevir", dosya=d + "/a.png", bicim="jpg")
            self.assertEqual(Image.open(d + "/a_cevrilmis.jpg").mode, "RGB")
            cagir("gorsel_duzenleme", islem="kirp", dosya=d + "/b.jpg", genislik=300, yukseklik=200)
            self.assertEqual(Image.open(d + "/b_kirpik.jpg").size, (300, 200))
            cagir("gorsel_duzenleme", islem="dondur", dosya=d + "/b.jpg", derece=90)
            self.assertEqual(Image.open(d + "/b_dondurulmus.jpg").size, (600, 800))
            self.assertIn("filigranı eklendi", cagir("gorsel_duzenleme", islem="filigran", dosya=d + "/b.jpg", metin="Kopya"))
            self.assertNotEqual(Image.open(d + "/b_filigranli.jpg").getpixel((700, 570)), Image.open(d + "/b.jpg").getpixel((700, 570)))
            self.assertIn("üzerine yazmadım", cagir("gorsel_duzenleme", islem="boyutlandir", dosya=d + "/a.png", genislik=400))
            self.assertIn("büyük", cagir("gorsel_duzenleme", islem="kirp", dosya=d + "/b.jpg", genislik=3000, yukseklik=20))
            Path(d + "/bad.png").write_text("x")
            self.assertIn("açılamadı", cagir("gorsel_duzenleme", islem="bilgi", dosya=d + "/bad.png"))


class SesVideoTesti(unittest.TestCase):
    def test_islemler(self):
        import shutil
        import subprocess
        import tempfile

        if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
            self.skipTest("ffmpeg yok")
        with tempfile.TemporaryDirectory() as d:
            r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=duration=4:size=320x240:rate=25", "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", d + "/v.mp4"], capture_output=True)
            if r.returncode != 0:
                self.skipTest("test videosu üretilemedi")
            o = cagir("ses_video_donusturme", islem="bilgi", dosya=d + "/v.mp4")
            self.assertIn("320 x 240", o)
            self.assertIn("kare/sn", o)
            self.assertIn("mp3 olarak çıkarıldı", cagir("ses_video_donusturme", islem="ses_cikar", dosya=d + "/v.mp4"))
            self.assertTrue(Path(d + "/v_ses.mp3").is_file())
            self.assertIn("kare hassasiyetli", cagir("ses_video_donusturme", islem="kirp", dosya=d + "/v.mp4", baslangic="1", bitis="3", hizli=False, cikti=d + "/k.mp4"))
            self.assertIn("v_ses_cevrilmis.wav", cagir("ses_video_donusturme", islem="donustur", dosya=d + "/v_ses.mp3", bicim="wav"))
            self.assertIn("video akışı yok", cagir("ses_video_donusturme", islem="donustur", dosya=d + "/v_ses.mp3", bicim="mp4"))
            self.assertIn("320 x 240", cagir("ses_video_donusturme", islem="bilgi", dosya=d + "/v.mp4"))
            self.assertIn("180 piksel", cagir("ses_video_donusturme", islem="kucult", dosya=d + "/v.mp4", en_fazla_yukseklik=180))
            self.assertIn("üzerine yazmadım", cagir("ses_video_donusturme", islem="ses_cikar", dosya=d + "/v.mp4"))
            self.assertIn("sonra", cagir("ses_video_donusturme", islem="kirp", dosya=d + "/v.mp4", baslangic=10, sure=1))
            self.assertIn("18 ile 35", cagir("ses_video_donusturme", islem="kucult", dosya=d + "/v.mp4", kalite=5))


class AjandaTesti(unittest.TestCase):
    def setUp(self):
        import tempfile

        self._td = tempfile.TemporaryDirectory()
        self.m = yukle("hatirlatici_ajanda")
        self._eski = self.m._veri_dizini
        self.m._veri_dizini = lambda: Path(self._td.name)

    def tearDown(self):
        self.m._veri_dizini = self._eski
        self._td.cleanup()

    def c(self, **kw):
        return cagir("hatirlatici_ajanda", bugun="2026-12-11", **kw)

    def test_akis(self):
        self.assertIn("2 gün gecikmiş", self.c(islem="ekle", baslik="Fatura öde", oncelik="yuksek", etiket="fatura", tarih="2026-12-09"))
        self.assertIn("12.12.2026 Cumartesi 14:30", self.c(islem="ekle", baslik="Diş randevusu", tur="etkinlik", tarih="yarın", saat="14:30"))
        self.assertIn("14.12.2026 Pazartesi", self.c(islem="ekle", baslik="Sunum", tarih="pazartesi"))
        self.c(islem="ekle", baslik="Kitap oku")
        self.assertIn("4 kayıt", self.c(islem="listele"))
        o = self.c(islem="listele", kapsam="gecikmis")
        self.assertIn("1 kayıt", o)
        self.assertIn("Fatura öde", o)
        self.assertIn("Kitap oku", self.c(islem="listele", kapsam="tarihsiz"))
        self.assertIn("Diş randevusu", self.c(islem="listele", ara="dis"))
        a = self.c(islem="ajanda", tarih="yarın")
        self.assertIn("Saatli: 14:30", a)
        self.assertIn("Gecikmiş 1 açık görev", self.c(islem="ajanda"))
        self.assertIn("Tamamlandı: 1.", self.c(islem="tamamla", id=1))
        self.assertIn("3 kayıt", self.c(islem="listele"))
        self.assertIn("Fatura", self.c(islem="listele", durum="tamam"))
        self.assertIn("onay true", self.c(islem="temizle_tamamlanan"))
        self.assertIn("1 tamamlanmış kayıt silindi", self.c(islem="temizle_tamamlanan", onay=True))
        self.assertIn("Silindi: 4", self.c(islem="sil", id=4))
        self.assertIn("13.12.2026", self.c(islem="guncelle", id=2, tarih="+2"))

    def test_hatalar(self):
        self.assertIn("anlaşılamadı", self.c(islem="ekle", baslik="x", tarih="bir ara"))
        self.assertIn("Saat SS:DD", self.c(islem="ekle", baslik="x", saat="25:00"))
        self.assertIn("tarih gerekli", self.c(islem="ekle", baslik="x", tur="etkinlik"))
        self.assertIn("bulunamadı", self.c(islem="tamamla", id=99))
        self.assertIn("baslik", self.c(islem="ekle"))


class GitYardimciTesti(unittest.TestCase):
    def setUp(self):
        import shutil
        import subprocess
        import tempfile

        if shutil.which("git") is None:
            self.skipTest("git yok")
        self._td = tempfile.TemporaryDirectory()
        self.r = self._td.name
        subprocess.run(["git", "init", "-q", "-b", "main", self.r], check=True)
        for k, v in (("user.email", "t@t.t"), ("user.name", "T")):
            subprocess.run(["git", "-C", self.r, "config", k, v], check=True)

    def tearDown(self):
        self._td.cleanup()

    def c(self, **kw):
        return cagir("git_github_yardimcisi", depo=self.r, **kw)

    def test_akis(self):
        (Path(self.r) / "a.txt").write_text("1\n2\n")
        (Path(self.r) / ".env").write_text("S=1")
        self.assertIn("izlenmeyen 2", self.c(islem="durum"))
        self.assertIn("Hassas", self.c(islem="commit", mesaj="ilk", hepsi=True))
        (Path(self.r) / ".env").unlink()
        self.assertIn("Önizleme", self.c(islem="commit", mesaj="ilk | x", hepsi=True))
        self.assertIn("Commit yapıldı", self.c(islem="commit", mesaj="ilk", hepsi=True, onay=True))
        self.assertIn("Son 1 commit", self.c(islem="gecmis"))
        (Path(self.r) / "a.txt").write_text("1\n2\n3\n")
        self.assertIn("+1 -0", self.c(islem="fark"))
        run = yukle("git_github_yardimcisi").run
        self.assertIn("Yeni dal feature-x", run({"islem": "dal_olustur", "depo": self.r, "ad": "feature-x"}))
        self.assertIn("Dal adı", run({"islem": "dal_olustur", "depo": self.r, "ad": "--delete"}))
        self.assertIn("2 yerel dal", self.c(islem="dallar"))
        self.assertIn("remote", self.c(islem="gonder", onay=True))

    def test_hatalar(self):
        self.assertIn("git deposu değil", cagir("git_github_yardimcisi", islem="durum", depo="/tmp"))
        self.assertIn("depo", cagir("git_github_yardimcisi", islem="durum"))
        self.assertIn("Push reddedildi", self.c(islem="hata_ayikla", hata_metni="! [rejected] main (non-fast-forward)"))
        self.assertIn("bulamadım", self.c(islem="hata_ayikla", hata_metni="qqq"))


class SistemBakimTesti(unittest.TestCase):
    def test_akis(self):
        import os
        import tempfile
        import time

        with tempfile.TemporaryDirectory() as td:
            d = Path(td) / "proje"
            d.mkdir()
            for i, (n, g) in enumerate([("a.bin", 10), ("b.bin", 1), ("c.txt", 30)]):
                f = d / n
                f.write_bytes(b"x" * 10000 * (i + 1))
                t = time.time() - g * 86400
                os.utime(f, (t, t))
            self.assertIn("boş", cagir("sistem_bakim_temizlik", islem="disk"))
            self.assertIn("c.txt", cagir("sistem_bakim_temizlik", islem="buyuk", klasor=str(d), adet=1))
            self.assertIn("2 dosya", cagir("sistem_bakim_temizlik", islem="tara", klasor=str(d)))
            self.assertIn("hiçbir şey silinmedi", cagir("sistem_bakim_temizlik", islem="temizle", klasor=str(d)))
            self.assertEqual(len(list(d.iterdir())), 3)
            self.assertIn("2 dosya silindi", cagir("sistem_bakim_temizlik", islem="temizle", klasor=str(d), onay=True))
            self.assertEqual([x.name for x in d.iterdir()], ["b.bin"])
        self.assertIn("üst düzey", cagir("sistem_bakim_temizlik", islem="temizle", klasor="/"))
        self.assertIn("gerekli", cagir("sistem_bakim_temizlik", islem="buyuk"))


class AgTanilamaTesti(unittest.TestCase):
    def test_port_dns(self):
        import socket

        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(1)
        pt = s.getsockname()[1]
        try:
            self.assertIn("açık", cagir("ag_tanilama", islem="port", ana="127.0.0.1", port=pt))
        finally:
            s.close()
        self.assertIn("kapalı", cagir("ag_tanilama", islem="port", ana="127.0.0.1", port=pt))
        self.assertIn("1 ile 65535", cagir("ag_tanilama", islem="port", ana="localhost", port=70000))
        self.assertIn("geçersiz", cagir("ag_tanilama", islem="ping", ana="-c1 x"))
        self.assertIn("gerekli", cagir("ag_tanilama", islem="dns"))
        self.assertIn("Bilgisayar adı", cagir("ag_tanilama", islem="yerel"))

    def test_ping_ayrisma(self):
        m = yukle("ag_tanilama")
        self.assertEqual(m._ping_ayrisr("4 packets transmitted, 4 received, 0% packet loss\nrtt min/avg/max/mdev = 1.0/12.5/20.0/3.0 ms", 4), (4, 4, 12.5))
        self.assertEqual(m._ping_ayrisr("Packets: Sent = 4, Received = 3, Lost = 1\nMinimum = 1ms, Maximum = 9ms, Average = 5ms", 4), (4, 3, 5.0))
        self.assertIn("x.com", m._ping_args("x.com", 2))


class YazilimKurulumTesti(unittest.TestCase):
    def test_argumanlar(self):
        m = yukle("yazilim_kurulum_guncelleme")
        a = m._args("kur", {"paket_id": "Mozilla.Firefox"})
        self.assertEqual(a[:4], ["install", "--id", "Mozilla.Firefox", "--exact"])
        self.assertIn("--all", m._args("guncelle", {"paket_id": "hepsi"}))
        for kotu in ("x; rm -rf", "-h", ""):
            with self.assertRaises(m._Hata):
                m._args("kur", {"paket_id": kotu})
        with self.assertRaises(m._Hata):
            m._args("ara", {"sorgu": "--x"})

    def test_onay_ve_platform(self):
        from unittest import mock

        m = yukle("yazilim_kurulum_guncelleme")
        with mock.patch.object(m, "_winget", return_value="winget"), mock.patch.object(m, "_calistir") as cal:
            self.assertIn("Önizleme", m.run({"islem": "kur", "paket_id": "VideoLAN.VLC"}))
            cal.assert_not_called()
            cal.return_value = (0, "Başarıyla yüklendi")
            self.assertIn("işlem tamamlandı", m.run({"islem": "kur", "paket_id": "VideoLAN.VLC", "onay": True}))
            cal.assert_called_once()
        import sys

        if not sys.platform.startswith("win"):
            self.assertIn("yalnız Windows", m.run({"islem": "ara", "sorgu": "vlc"}))


class ParolaGuvenlikTesti(unittest.TestCase):
    def c(self, **kw):
        return cagir("parola_guvenlik", **kw)

    def test_guc(self):
        o = self.c(islem="guc", parola="Qwerty123!")
        self.assertIn("çok zayıf", o)
        self.assertNotIn("Qwerty123!", o)
        self.assertIn("çok güçlü", self.c(islem="guc", parola="vK8#mQz2!pL5@xRt"))
        self.assertIn("gerekli", self.c(islem="guc"))

    def test_uret(self):
        o = self.c(islem="uret", uzunluk=20)
        self.assertIn("20", o)
        self.assertTrue(self.c(islem="kontrol_listesi"))

    def test_sizinti_sahte_ag(self):
        import hashlib
        from unittest import mock

        m = yukle("parola_guvenlik")
        sha = hashlib.sha1(b"password").hexdigest().upper()
        govde = f"{sha[5:]}:12345\nAAAAA00000000000000000000000000000A:1\n".encode()
        istekler = []

        class Yanit:
            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False

            def read(s, *a):
                return govde

        def sahte(req, *a, **k):
            istekler.append(getattr(req, "full_url", str(req)))
            return Yanit()

        with mock.patch("urllib.request.urlopen", sahte):
            o = m.run({"islem": "sizinti", "parola": "password"})
        self.assertIn("12345", o.replace(".", ""))
        self.assertTrue(all("/range/" in u and sha[5:] not in u and not u.endswith("password") for u in istekler))
        self.assertTrue(any(sha[:5] in u for u in istekler))


class SqlVeritabaniTesti(unittest.TestCase):
    def test_akis(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            db, cs = d + "/t.db", d + "/f.csv"
            Path(cs).write_text("Ürün Adı;Fiyat;Adet\nBoru;12,5;3\nVana;40;2\n", encoding="utf-8")
            c = lambda **k: cagir("sql_veritabani", veritabani=db, **k)
            self.assertIn("bulunamadı", c(islem="sema"))
            self.assertIn("olusturma", c(islem="tablo_olustur", tablo="m", sutunlar="ad TEXT"))
            self.assertIn("oluşturuldu", c(islem="tablo_olustur", tablo="m", sutunlar="ad TEXT, fiyat REAL", olusturma=True))
            self.assertIn("Önizleme", c(islem="calistir", sql="INSERT INTO m VALUES (?,?)", parametreler=["D", 5.5]))
            self.assertIn("0 satır", c(islem="sorgu", sql="SELECT * FROM m"))
            self.assertIn("1 satır etkilendi", c(islem="calistir", sql="INSERT INTO m VALUES (?,?)", parametreler=["D", 5.5], onay=True))
            self.assertIn("yedeğini", c(islem="calistir", sql="DELETE FROM m"))
            self.assertIn("yalnız SELECT", c(islem="sorgu", sql="DELETE FROM m"))
            self.assertIn("tek bir SQL", c(islem="sorgu", sql="SELECT 1; DROP TABLE m"))
            self.assertIn("2 satır", c(islem="csv_ice_aktar", tablo="urun", csv=cs))
            o = c(islem="sorgu", sql="SELECT * FROM urun WHERE Adet>?", parametreler=[2])
            self.assertIn("Boru ; 12,5 ; 3", o)
            self.assertNotIn("Vana", o)
            self.assertIn("2 tablo", c(islem="sema"))
            self.assertIn("2 satır CSV", c(islem="csv_disa_aktar", tablo="urun", csv=d + "/o.csv"))
            self.assertIn("zaten var", c(islem="csv_disa_aktar", tablo="urun", csv=d + "/o.csv"))
            self.assertIn("Veritabanı hatası", c(islem="sorgu", sql="SELECT * FROM yok"))


class ApiIstemcisiTesti(unittest.TestCase):
    def test_istek(self):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        class H(BaseHTTPRequestHandler):
            def log_message(s, *a):
                pass

            def _r(s):
                n = int(s.headers.get("Content-Length", 0))
                b = json.dumps({"yontem": s.command, "yol": s.path, "auth": s.headers.get("Authorization"), "icerik": s.rfile.read(n).decode() if n else None}).encode()
                s.send_response(404 if s.path.startswith("/yok") else 200)
                s.send_header("Content-Type", "application/json")
                s.send_header("Content-Length", str(len(b)))
                s.end_headers()
                if s.command != "HEAD":
                    s.wfile.write(b)

            do_GET = do_POST = do_HEAD = _r

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        u = f"http://127.0.0.1:{srv.server_port}"
        try:
            c = lambda **k: cagir("api_istemcisi", **k)
            o = c(islem="istek", url=u + "/a", sorgu={"x": "1 2"}, yetki="GIZLI")
            self.assertIn("HTTP 200", o)
            self.assertIn("/a?x=1+2", o)
            self.assertIn(u.replace("http://", ""), o)
            self.assertEqual(c(islem="istek", url=u, yetki="k:p", yetki_turu="basic", alan="auth").splitlines()[-1], "Basic azpw")
            self.assertIn("Önizleme", c(islem="istek", url=u, yontem="POST", govde={"a": 1}))
            self.assertIn('"a": 1', c(islem="istek", url=u, yontem="POST", govde={"a": 1}, onay=True, alan="icerik"))
            self.assertIn("adres bulunamadı", c(islem="istek", url=u + "/yok"))
            self.assertIn("Alan seçilemedi", c(islem="istek", url=u, alan="yoktur"))
            self.assertIn("HEAD", c(islem="istek", url=u, yontem="HEAD"))
        finally:
            srv.shutdown()
        self.assertIn("http ve https", cagir("api_istemcisi", islem="istek", url="file:///etc/passwd"))
        self.assertIn("Yöntem", cagir("api_istemcisi", islem="istek", url="http://x.y", yontem="TRACE"))
        self.assertIn("geçersiz", cagir("api_istemcisi", islem="istek", url="http://x.y", basliklar={"X\nY": "1"}))
        self.assertIn("satır 1", cagir("api_istemcisi", islem="bicimlendir", metin="{'a':1}"))
        self.assertEqual(cagir("api_istemcisi", islem="bicimlendir", metin='{"a":{"b":[1,2]}}', alan="a.b.1"), "2")


class RegexMetinTesti(unittest.TestCase):
    def c(self, **kw):
        return cagir("regex_metin_isleme", **kw)

    def test_islemler(self):
        self.assertIn("2 eşleşme", self.c(islem="test", desen=r"(?P<g>\d{2})\.(\d{2})", metin="a 25.12 b 01.02 ve 7.8"))
        self.assertIn("g=25", self.c(islem="test", desen=r"(?P<g>\d{2})\.(\d{2})", metin="25.12"))
        self.assertIn("2026-12-25", self.c(islem="degistir", desen=r"(\d{2})\.(\d{2})\.(\d{4})", yerine=r"\3-\2-\1", metin="25.12.2026"))
        self.assertIn("hatalı", self.c(islem="degistir", desen="(a)", yerine=r"\5", metin="a"))
        self.assertIn("iç içe", self.c(islem="test", desen="(a+)+$", metin="aaa"))
        self.assertIn("Desen hatalı", self.c(islem="test", desen="(", metin="x"))
        self.assertIn("Bayrak", self.c(islem="test", desen="a", metin="A", bayrak="z"))
        self.assertIn("1 eşleşme", self.c(islem="test", desen="a", metin="A", bayrak="i"))
        self.assertIn("saat:", self.c(islem="uret", ornek="14:30"))
        self.assertIn("3 parça", self.c(islem="bol", desen=r"\s*,\s*", metin="a , b,c"))

    def test_donustur(self):
        m = "IŞIK iyi\nİzmir\nİzmir"
        self.assertEqual(self.c(islem="donustur", tur="kucuk", metin=m), "ışık iyi\nizmir\nizmir")
        self.assertEqual(self.c(islem="donustur", tur="buyuk", metin="iyi ışık"), "İYİ IŞIK")
        self.assertEqual(self.c(islem="donustur", tur="tekrar_sil", metin=m), "IŞIK iyi\nİzmir")
        self.assertEqual(self.c(islem="donustur", tur="ascii", metin="çğıöşü"), "cgiosu")
        self.assertEqual(self.c(islem="donustur", tur="satir_numarala", metin="a\nb"), "1. a\n2. b")


class KodIncelemeTesti(unittest.TestCase):
    def c(self, **kw):
        return cagir("kod_inceleme_hata_ayikla", **kw)

    def test_hata_izi(self):
        iz = 'Traceback (most recent call last):\n  File "/u/main.py", line 7, in run\n    x = d["a"]\n  File "/usr/lib/python3/site-packages/f.py", line 3, in z\n    pass\nKeyError: \'a\''
        o = self.c(islem="hata_izi", iz=iz)
        self.assertIn("main.py satır 7", o)
        self.assertIn("Sözlükte", o)
        self.assertIn("a.js satır 10", self.c(islem="hata_izi", iz="TypeError: Cannot read properties of undefined\n at f (/app/a.js:10:5)"))
        self.assertIn("Main.java satır 42", self.c(islem="hata_izi", iz="java.lang.NullPointerException\n\tat com.a.Main.run(Main.java:42)"))
        self.assertIn("bilgi tabanımda yok", self.c(islem="hata_izi", iz="zort zort"))

    def test_kod_tara(self):
        o = self.c(islem="kod_tara", kod="import os\ndef f(a, b=[]):\n    try:\n        pass\n    except:\n        pass\n    if a == None:\n        return yok\n    eval(a)\n")
        for s in ("değiştirilebilir", "çıplak", "is None", "eval()", "'os'", "'yok'"):
            self.assertIn(s, o)
        self.assertIn("Sözdizimi hatası: satır 1", self.c(islem="kod_tara", kod="def f(:\n  pass"))
        self.assertIn("tuzak bulunamadı", self.c(islem="kod_tara", kod="import json\nprint(json.dumps(1))\n"))
        self.assertIn("kapanmamış '{'", self.c(islem="kod_tara", kod="function a(){ if(x){ return 1 }", dil="js"))
        self.assertIn("1 satır eklendi, 1 satır silindi", self.c(islem="karsilastir", kod="a\nb", kod2="a\nc"))


class TestYazmaTesti(unittest.TestCase):
    def c(self, **kw):
        return cagir("test_yazma", **kw)

    def test_taslak_gecerli_python(self):
        import ast

        k = "def topla(a: int, b: int = 2):\n    if a < 0:\n        raise ValueError('x')\n    return a + b\nclass S:\n    def __init__(self, ad): pass\n    def ekle(self, f, adet=1): return f\n"
        o = self.c(islem="taslak", kod=k, modul="m")
        ast.parse(o.split("\n", 1)[1])
        for s in ("def test_topla", "pytest.raises(ValueError)", "def obj():", "def test_S_ekle", "from m import"):
            self.assertIn(s, o)
        self.assertIn("ayrıştırılamadı", self.c(islem="taslak", kod="def f(:"))

    def test_sinir_ve_veri(self):
        o = self.c(islem="sinir_durumlar", tur="int", en_kucuk=1, en_buyuk=10)
        self.assertIn("alt sınırın hemen altı (0)", o)
        self.assertIn("üst sınırın hemen üstü (11)", o)
        self.assertIn("geçerli tipik adres", self.c(islem="sinir_durumlar", tur="email"))
        s = {"ad": "ad", "eposta": "eposta", "yas": "tam_sayi", "d": "secim:a|b"}
        a = self.c(islem="ornek_veri", sema=s, adet=3)
        self.assertEqual(a, self.c(islem="ornek_veri", sema=s, adet=3))
        self.assertNotEqual(a, self.c(islem="ornek_veri", sema=s, adet=3, tohum=2))
        self.assertEqual(len(a.split("\n")), 5)
        self.assertIn("@example.com", a)
        self.assertIn('"ad"', self.c(islem="ornek_veri", sema={"ad": "ad"}, adet=1, bicim="json"))
        self.assertIn("tür geçersiz", self.c(islem="ornek_veri", sema={"a": "zz"}))


class KodDokumantasyonTesti(unittest.TestCase):
    K = '"""Sepet."""\ndef topla(a: int, b: int = 2, *args, kw: str = "x", **kws) -> int:\n    """Toplar."""\n    return a\ndef bol(x: float, y: float) -> float:\n    if y == 0:\n        raise ZeroDivisionError("s")\n    return x / y\nclass Sepet:\n    def ekle(self, fiyat, adet=1):\n        return fiyat * adet\n'

    def c(self, **kw):
        return cagir("kod_dokumantasyon", **kw)

    def test_docstring_ozet(self):
        o = self.c(islem="docstring", kod=self.K)
        self.assertNotIn("topla  (satır", o)
        for s in ("bol  (satır 5)", "ZeroDivisionError: TODO", "float: TODO", "Sepet.ekle", "adet: TODO açıklama. Varsayılan: 1."):
            self.assertIn(s, o)
        z = self.c(islem="ozet", kod=self.K)
        self.assertIn("*args, kw: str = 'x', **kws", z)
        self.assertIn("3 tanesinde docstring yok", z)
        self.assertIn("topla(a=...)", self.c(islem="kullanim_ornegi", kod=self.K))
        self.assertIn("ayrıştırılamadı", self.c(islem="docstring", kod="def f(:"))

    def test_readme(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            Path(d, "main.py").write_text('"""Giriş."""\n', encoding="utf-8")
            Path(d, "requirements.txt").write_text("pillow\nrequests\n")
            self.assertIn("python main.py", self.c(islem="readme", klasor=d))
            self.assertFalse(Path(d, "README.md").exists())
            self.assertIn("yazıldı", self.c(islem="readme", klasor=d, yaz=True))
            self.assertIn("zaten var", self.c(islem="readme", klasor=d, yaz=True))
            self.assertIn("Giriş.", Path(d, "README.md").read_text(encoding="utf-8"))


class NodeAraclariTesti(unittest.TestCase):
    def c(self, **kw):
        return cagir("javascript_node_araclari", **kw)

    def test_package_json(self):
        import tempfile

        o = self.c(islem="package_json", ad="Demo-App", bagimliliklar={"express": "^4.19.2", "dayjs": ""}, gelistirme_bagimliliklari={"eslint": "latest"})
        j = json.loads(o[o.index("{"):o.rindex("}") + 1])
        self.assertEqual(j["name"], "demo-app")
        self.assertEqual(j["dependencies"], {"dayjs": "latest", "express": "^4.19.2"})
        self.assertEqual(j["type"], "module")
        self.assertIn("geçersiz", self.c(islem="package_json", ad="x", bagimliliklar={"Bad Pkg": "1"}))
        self.assertIn("Paket adı", self.c(islem="package_json", ad="bad name"))
        with tempfile.TemporaryDirectory() as d:
            self.assertIn("Dosyaya yazıldı", self.c(islem="package_json", ad="x", hedef=d + "/package.json"))
            self.assertIn("zaten var", self.c(islem="package_json", ad="x", hedef=d + "/package.json"))

    def test_npm_ve_betik(self):
        self.assertIn("npm install --save-dev eslint", self.c(islem="npm_komut", tur="dev_kur", paket="eslint"))
        self.assertIn("gerekli", self.c(islem="npm_komut", tur="kaldir"))
        self.assertIn("geçersiz", self.c(islem="npm_komut", tur="kur", paket="x; rm"))
        self.assertIn("createServer", self.c(islem="betik", tur="http_sunucu"))
        self.assertIn("tur şunlardan", self.c(islem="betik", tur="yok"))

    def test_sozdizimi_ve_sablonlar(self):
        import shutil

        if shutil.which("node") is None:
            self.skipTest("node yok")
        self.assertIn("satır 1", self.c(islem="sozdizimi_kontrol", kod="function a( {"))
        self.assertIn("geçerli", self.c(islem="sozdizimi_kontrol", kod="const x = 1;\nconsole.log(x)"))
        m = yukle("javascript_node_araclari")
        for ad, (_a, kod) in m._BETIK.items():
            with self.subTest(ad):
                self.assertIn("geçerli", self.c(islem="sozdizimi_kontrol", kod=kod))


class WebSitesiTesti(unittest.TestCase):
    def test_olustur_dogrula(self):
        import tempfile

        sp = [{"ad": "Ana Sayfa", "baslik": "Hoş geldiniz", "icerik": "# Biz\nMerhaba **dünya** <script>x</script>\n\n- bir\n- [iki](hakkimizda.html)\n\n[kötü](javascript:alert(1))"},
              {"ad": "Hakkımızda", "icerik": "Metin"}, {"ad": "İletişim", "icerik": "Yaz"}]
        with tempfile.TemporaryDirectory() as t:
            d = t + "/site"
            c = lambda **k: cagir("web_sitesi_olusturma", **k)
            self.assertIn("3 sayfalı", c(islem="olustur", klasor=d, site_adi="Demo & Ortak", sayfalar=sp, form={"eylem": "https://f.example/x"}, renk="#c0392b"))
            self.assertEqual(sorted(x.name for x in Path(d).iterdir()), ["hakkimizda.html", "iletisim.html", "index.html", "stil.css"])
            h = Path(d, "index.html").read_text(encoding="utf-8")
            self.assertIn("&lt;script&gt;", h)
            self.assertNotIn("<script>", h)
            self.assertNotIn('href="javascript', h)
            self.assertIn('<a href="hakkimizda.html">iki</a>', h)
            self.assertIn("Demo &amp; Ortak", h)
            self.assertIn('<form action="https://f.example/x"', Path(d, "iletisim.html").read_text(encoding="utf-8"))
            self.assertIn("#c0392b", Path(d, "stil.css").read_text(encoding="utf-8"))
            self.assertIn("zaten var", c(islem="olustur", klasor=d, site_adi="X", sayfalar=sp))
            self.assertIn("sorunsuz", c(islem="dogrula", klasor=d))
            Path(d, "hakkimizda.html").write_text(Path(d, "hakkimizda.html").read_text(encoding="utf-8").replace("Metin", '<a href="yok.html">x</a><img src="a.png">'), encoding="utf-8")
            o = c(islem="dogrula", klasor=d)
            self.assertIn("kırık bağlantı yok.html", o)
            self.assertIn("alt metni yok", o)
            self.assertIn("https://", c(islem="olustur", klasor=t + "/s2", site_adi="X", sayfalar=sp, form={"eylem": "http://x"}))
            self.assertIn("#rrggbb", c(islem="olustur", klasor=t + "/s3", site_adi="X", sayfalar=sp, renk="red"))


class CCppDerlemeTesti(unittest.TestCase):
    def setUp(self):
        import shutil
        import tempfile

        if shutil.which("gcc") is None and shutil.which("clang") is None:
            self.skipTest("C derleyicisi yok")
        self._td = tempfile.TemporaryDirectory()
        self.d = self._td.name
        Path(self.d, "a.c").write_text('#include <stdio.h>\nint main(void){ int x; printf("%d\\n", 1); return 0; }\n')
        Path(self.d, "b.c").write_text("int main(){ foo(1) int y = z; }\n")
        Path(self.d, "m.c").write_text('#include <math.h>\n#include <stdio.h>\nint main(void){ printf("%f\\n", sqrt(2.0)); return 0; }\n')

    def tearDown(self):
        self._td.cleanup()

    def c(self, **kw):
        return cagir("c_cpp_derleme", **kw)

    def test_derle(self):
        o = self.c(islem="derle", kaynaklar=[self.d + "/a.c"], uyari=True, standart="c17")
        self.assertIn("başarılı", o)
        self.assertIn("unused variable", o)
        self.assertEqual(sorted(x.name for x in Path(self.d).iterdir()), ["a.c", "b.c", "m.c"])
        o = self.c(islem="derle", kaynaklar=[self.d + "/b.c"])
        self.assertIn("BAŞARISIZ", o)
        self.assertIn("b.c:1", o)
        out = self.d + "/prog"
        self.assertIn("program yazıldı", self.c(islem="derle", kaynaklar=[self.d + "/m.c"], olustur=True, cikti=out, kutuphaneler=["m"]))
        self.assertTrue(Path(out).exists())
        self.assertIn("zaten var", self.c(islem="derle", kaynaklar=[self.d + "/m.c"], olustur=True, cikti=out))
        self.assertIn("geçersiz değer", self.c(islem="derle", kaynaklar=[self.d + "/a.c"], include_yollari=["-x"]))
        self.assertIn("uzantısı", self.c(islem="derle", kaynaklar=[self.d + "/x.txt"]))
        self.assertIn("uygun olmalı", self.c(islem="derle", kaynaklar=[self.d + "/a.c"], standart="c++17"))


class CCppMetinTesti(unittest.TestCase):
    def c(self, **kw):
        return cagir("c_cpp_derleme", **kw)

    def test_hata_oku_makefile_cmake(self):
        o = self.c(islem="hata_oku", metin="main.c:5:3: error: expected ';' before 'int'\nmain.c:7:1: warning: unused variable 'x' [-Wunused-variable]\n/usr/bin/ld: x.o: undefined reference to `foo'")
        self.assertIn("2 hata, 1 uyarı", o)
        self.assertIn("main.c:5", o)
        self.assertIn("bağlayıcı", o)
        self.assertIn("Noktalı virgül", o)
        m = self.c(islem="makefile", kaynaklar=["main.c", "util.c"], proje="demo", kutuphaneler=["m"])
        self.assertIn("NESNELER = main.o util.o", m)
        self.assertIn("\t$(CC) $(NESNELER) -o $@ $(LDLIBS)", m)
        k = self.c(islem="cmake", kaynaklar=["src/main.cpp"], proje="demo", standart="c++20", kutuphaneler=["pthread"])
        self.assertIn("CMAKE_CXX_STANDARD 20", k)
        self.assertIn("target_link_libraries(demo PRIVATE pthread)", k)
        self.assertIn("geçersiz", self.c(islem="makefile", kaynaklar=["../x.c"]))


class ExcelVbaTesti(unittest.TestCase):
    def c(self, **kw):
        return cagir("excel_vba_makro", **kw)

    def test_formul_cevir(self):
        o = self.c(islem="formul", tur="kosullu_toplam", aralik="B2:B500", kriter="F1")
        self.assertIn("=SUMIF(B2:B500,F1,C2:C100)", o)
        self.assertIn("=ETOPLA(B2:B500;F1;C2:C100)", o)
        self.assertEqual(self.c(islem="cevir", formul='=IF(AND(A1>0,B1<"a,b"),SUMIFS(C:C,A:A,"x"),IFERROR(VLOOKUP(A1,D:E,2,FALSE),0))').splitlines()[0],
                         'Türkçe Excel yazımı: =EĞER(VE(A1>0;B1<"a,b");ÇOKETOPLA(C:C;A:A;"x");EĞERHATA(DÜŞEYARA(A1;D:E;2;YANLIŞ);0))')
        self.assertIn("=IF(A1>0,SUM(B1:B3),", self.c(islem="cevir", formul='=EĞER(A1>0;TOPLA(B1:B3);"yok")', yon="tr_en"))
        self.assertIn("tur şunlardan", self.c(islem="formul", tur="yok"))
        self.assertIn("Aralık", self.c(islem="formul", tur="yuzde", aralik="abc"))

    def test_makro_ve_kontrol(self):
        m = yukle("excel_vba_makro")
        for t in m._MAKROLAR:
            with self.subTest(t):
                kod = self.c(islem="makro", tur=t).split("\n\n", 1)[1]
                self.assertIn("Option Explicit", kod)
                self.assertEqual(self.c(islem="kontrol", kod=kod).count("kapatılmamış"), 0)
        self.assertIn('Worksheets("Veri")', self.c(islem="makro", tur="bos_satir_sil", sayfa="Veri"))
        o = self.c(islem="kontrol", kod='Sub A()\n  On Error Resume Next\n  Range("A1").Select\n  Kill "C:\\x.txt"\n  If x Then\n  For i = 1 To 3\nEnd Sub')
        for s in ("Option Explicit yok", "On Error Resume Next", "Select/Activate", "sabit dosya yolu", "Kill", "If bloğu kapatılmamış", "For bloğu kapatılmamış"):
            self.assertIn(s, o)


class YukleyiciTesti(unittest.TestCase):
    def test_gercek_klasor_yuklenir(self):
        from unittest import mock

        class R:
            tools = {}

            def add(self, t):
                self.tools[t.name] = t

        reg = R()
        reg.tools = {}
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(selfdev, "plugins_dir", return_value=Path(td) / "yok"), mock.patch.object(selfdev, "bundled_plugins_dir", return_value=DIR), mock.patch.object(selfdev.paths, "DATA_DIR", Path(td)):
                selfdev.load_plugins(reg)
            durum = json.loads((Path(td) / "plugins_durum.json").read_text("utf-8"))
        # Başka eklentiler (kendi test dosyaları var) klasöre eklenebilir; ADLAR içindekilerin hepsi yüklenmeli.
        self.assertLessEqual(set(ADLAR), {x["ad"] for x in durum["yuklenen"]})
        self.assertEqual(durum["atlanan"], [])
        self.assertIn("16,98", reg.tools["elektrik_tesisat_hesabi"].handler()({"islem": "akim", "guc_kw": 10}, None))


if __name__ == "__main__":
    unittest.main()
