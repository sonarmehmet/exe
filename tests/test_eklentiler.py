"""Paketle gelen eklentiler (jarvis/eklentiler): biçim kuralları ve elle doğrulanmış sonuçlar."""
import importlib.util
import json
import re
import unittest
from pathlib import Path

from jarvis import selfdev

DIR = Path(__file__).resolve().parent.parent / "jarvis" / "eklentiler"
ADLAR = ["elektrik_tesisat_hesabi", "aydinlatma_hesabi", "klima_havalandirma_hesabi", "isi_yalitimi_hesabi", "yangin_tesisati_hesabi"]
_CACHE = {}


def yukle(ad):
    if ad not in _CACHE:
        spec = importlib.util.spec_from_file_location("ekl_" + ad, DIR / f"{ad}.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _CACHE[ad] = m
    return _CACHE[ad]


def cagir(ad, **kw):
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
        self.assertEqual({x["ad"] for x in durum["yuklenen"]}, set(ADLAR))
        self.assertEqual(durum["atlanan"], [])
        self.assertIn("16,98", reg.tools["elektrik_tesisat_hesabi"].handler()({"islem": "akim", "guc_kw": 10}, None))


if __name__ == "__main__":
    unittest.main()
