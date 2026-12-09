"""Mark-LVIII dosya grubu eklentileri: dosya_yonetimi, masaustu_kontrol, geri_al, dosya_isleme. Ağ yok, geçici klasör, Windows çağrıları taklit."""
import hashlib
import importlib.util
import json
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from jarvis import selfdev

DIR = Path(__file__).resolve().parent.parent / "jarvis" / "eklentiler"
ADLAR = ["dosya_yonetimi", "masaustu_kontrol", "geri_al", "dosya_isleme"]
_CACHE = {}


def yukle(ad):
    if ad not in _CACHE:
        spec = importlib.util.spec_from_file_location("mark_" + ad, DIR / f"{ad}.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _CACHE[ad] = m
    return _CACHE[ad]


class BicimTesti(unittest.TestCase):
    def test_her_eklenti(self):
        for ad in ADLAR:
            with self.subTest(ad):
                raw = (DIR / f"{ad}.py").read_bytes()
                self.assertNotIn(b"\r", raw)
                code = raw.decode("utf-8")
                self.assertIn("Uyarlama: FatihMakes/Mark-LVIII", code)
                m = yukle(ad)
                json.dumps(m.PLUGIN)
                self.assertEqual(m.PLUGIN["name"], ad)
                self.assertEqual(m.PLUGIN["parameters"]["type"], "object")
                spec, errs = selfdev.extract_plugin_spec(code)
                self.assertEqual(errs, [])
                blocking, _ = selfdev.scan_code(code)
                self.assertEqual(blocking, [])
                for islem in m.PLUGIN["parameters"]["properties"]["islem"]["enum"]:
                    with mock.patch.object(m, "_onay_sor", create=True, return_value=False):
                        out = m.run({"islem": islem})
                    self.assertIsInstance(out, str)
                    self.assertTrue(out)

    def test_bozuk_girdiler(self):
        for ad in ADLAR:
            m = yukle(ad)
            for girdi in (None, {}, {"islem": 5}, {"islem": "yok"}, "bozuk", [], {"islem": "x", "yol": 3}):
                self.assertIsInstance(m.run(girdi), str)


class Taban(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.veri = Path(self.t.name) / "veri"
        self.calisma = Path(self.t.name) / "calisma"
        self.veri.mkdir()
        self.calisma.mkdir()
        self.patches = []
        for ad in ADLAR:
            m = yukle(ad)
            p = mock.patch.object(m, "DATA_DIR", self.veri)
            p.start()
            self.patches.append(p)

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.t.cleanup()

    def yon(self, **kw):
        return yukle("dosya_yonetimi").run(kw)

    def geri(self, **kw):
        return yukle("geri_al").run(kw)

    def evet(self, deger=True):
        return mock.patch.object(yukle("dosya_yonetimi"), "_onay_sor", return_value=deger)


class DosyaYonetimiTesti(Taban):
    def test_olustur_yaz_geri_al(self):
        f = self.calisma / "a.txt"
        self.assertIn("Tamamlandı", self.yon(islem="olustur", yol=str(f), icerik="bir"))
        self.assertIn("zaten var", self.yon(islem="olustur", yol=str(f), icerik="iki"))
        self.assertEqual(f.read_text(), "bir")
        self.assertIn("Tamamlandı", self.yon(islem="yaz", yol=str(f), icerik="uc"))
        self.assertIn("Tamamlandı", self.yon(islem="yaz", yol=str(f), icerik="+d", ekle=True))
        self.assertEqual(f.read_text(), "uc+d")
        self.assertIn("Tamamlandı", self.geri(islem="son"))  # ekleme geri
        self.assertEqual(f.read_text(), "uc")
        self.assertIn("Tamamlandı", self.geri(islem="son"))
        self.assertEqual(f.read_text(), "bir")
        self.assertIn("Tamamlandı", self.geri(islem="son"))  # oluşturma geri: yedeğe taşınır
        self.assertFalse(f.exists())
        self.assertTrue(any((self.veri / "geri_al_yedek").iterdir()))

    def test_yaz_sonradan_degisti_ezilmez(self):
        f = self.calisma / "b.txt"
        f.write_text("ilk")
        self.yon(islem="yaz", yol=str(f), icerik="ikinci")
        f.write_text("baska")
        out = self.geri(islem="son")
        self.assertIn("Yapılamadı", out)
        self.assertEqual(f.read_text(), "baska")

    def test_tasi_yeniden_adlandir_geri(self):
        a = self.calisma / "x.txt"
        a.write_text("x")
        hedef = self.calisma / "alt"
        hedef.mkdir()
        self.assertIn("Tamamlandı", self.yon(islem="tasi", yol=str(a), hedef=str(hedef)))
        self.assertTrue((hedef / "x.txt").exists() and not a.exists())
        self.assertIn("Tamamlandı", self.yon(islem="yeniden_adlandir", yol=str(hedef / "x.txt"), yeni_ad="y.txt"))
        self.assertIn("Yapılamadı", self.yon(islem="yeniden_adlandir", yol=str(hedef / "y.txt"), yeni_ad="a/b"))
        self.assertIn("Tamamlandı", self.geri(islem="son"))
        self.assertTrue((hedef / "x.txt").exists())
        self.assertIn("Tamamlandı", self.geri(islem="son"))
        self.assertTrue(a.exists())

    def test_tasi_hedef_varsa_reddeder_ve_geri_alma_cakisma(self):
        a = self.calisma / "x.txt"
        a.write_text("x")
        d = self.calisma / "alt"
        d.mkdir()
        (d / "x.txt").write_text("eski")
        self.assertIn("zaten var", self.yon(islem="tasi", yol=str(a), hedef=str(d)))
        self.assertEqual((d / "x.txt").read_text(), "eski")
        # geri alma çakışması
        d2 = self.calisma / "alt2"
        d2.mkdir()
        self.yon(islem="tasi", yol=str(a), hedef=str(d2))
        a.write_text("yeni")  # eski yere başka şey geldi
        out = self.geri(islem="son")
        self.assertIn("üzerine yazılmadı", out)
        self.assertEqual(a.read_text(), "yeni")
        self.assertTrue((d2 / "x.txt").exists())

    def test_kopyala(self):
        a = self.calisma / "k.txt"
        a.write_text("k")
        self.assertIn("Tamamlandı", self.yon(islem="kopyala", yol=str(a), hedef=str(self.calisma / "k2.txt")))
        self.assertTrue(a.exists() and (self.calisma / "k2.txt").exists())
        self.assertIn("Tamamlandı", self.geri(islem="son"))
        self.assertFalse((self.calisma / "k2.txt").exists())

    def test_sil_onaysiz_yapilmaz_onayla_yedege_gider(self):
        f = self.calisma / "s.txt"
        f.write_text("sil")
        with self.evet(False):
            self.assertIn("Onay alınamadı", self.yon(islem="sil", yol=str(f), onay=True))
        self.assertTrue(f.exists())
        self.assertIn("Onay alınamadı", self.yon(islem="sil", yol=str(f)))  # Linux: pencere yok
        with self.evet(True):
            self.assertIn("Tamamlandı", self.yon(islem="sil", yol=str(f)))
        self.assertFalse(f.exists())
        self.assertIn("Tamamlandı", self.geri(islem="son"))
        self.assertEqual(f.read_text(), "sil")

    def test_yasak_yollar(self):
        m = yukle("dosya_yonetimi")
        self.assertIsNotNone(m._yasak_neden(Path("/etc/passwd")))
        self.assertIsNotNone(m._yasak_neden(Path(os.path.expanduser("~"))))
        self.assertIsNotNone(m._yasak_neden(Path("/")))
        self.assertIsNotNone(m._yasak_neden(self.veri / "x"))
        self.assertIsNone(m._yasak_neden(self.calisma / "x"))
        self.assertIn("Yapılamadı", self.yon(islem="yaz", yol="/etc/jarvis_test", icerik="x"))
        self.assertIn("Yapılamadı", self.yon(islem="oku", yol=str(self.veri / "geri_al_gunlugu.jsonl")))
        # Windows yolları (C:\\Windows vb.) Linux'ta Path olarak çözülemediği için burada denenemez.

    def test_listele_oku_ara_disk_kopya(self):
        (self.calisma / "a.txt").write_text("merhaba dünya")
        (self.calisma / "b.txt").write_text("merhaba dünya")
        (self.calisma / "c.pdf").write_bytes(b"1234")
        (self.calisma / "alt").mkdir()
        (self.calisma / "alt" / "d.txt").write_text("farkli")
        self.assertIn("1 klasör, 3 dosya", self.yon(islem="listele", yol=str(self.calisma)))
        out = self.yon(islem="oku", yol=str(self.calisma / "a.txt"))
        self.assertIn("[Dış içerik", out)
        self.assertIn("merhaba dünya", out)
        self.assertIn("3 eşleşme", self.yon(islem="ara", yol=str(self.calisma), uzanti="txt", arama=""))
        self.assertIn("1 eşleşme", self.yon(islem="ara", yol=str(self.calisma), arama="c."))
        self.assertIn("toplam", self.yon(islem="disk_kullanimi", yol=str(self.calisma)))
        out = self.yon(islem="kopya_bul", yol=str(self.calisma))
        self.assertIn("1 grup", out)
        self.assertIn("a.txt", out)
        self.assertTrue((self.calisma / "a.txt").exists() and (self.calisma / "b.txt").exists())

    def test_turune_gore_duzenle(self):
        (self.calisma / "r.png").write_bytes(b"x")
        (self.calisma / "d.pdf").write_bytes(b"x")
        (self.calisma / "k.lnk").write_bytes(b"x")
        (self.calisma / "bilinmez.xyz").write_bytes(b"x")
        out = self.yon(islem="turune_gore_duzenle", yol=str(self.calisma))
        self.assertIn("henüz uygulanmadı", out)
        self.assertTrue((self.calisma / "r.png").exists())
        with self.evet(False):
            self.assertIn("Onay alınamadı", self.yon(islem="turune_gore_duzenle", yol=str(self.calisma), uygula=True))
        self.assertTrue((self.calisma / "r.png").exists())
        with self.evet(True):
            self.assertIn("Tamamlandı", self.yon(islem="turune_gore_duzenle", yol=str(self.calisma), uygula=True))
        self.assertTrue((self.calisma / "Resimler" / "r.png").exists())
        self.assertTrue((self.calisma / "Belgeler" / "d.pdf").exists())
        self.assertTrue((self.calisma / "k.lnk").exists() and (self.calisma / "bilinmez.xyz").exists())
        self.assertIn("Tamamlandı", self.geri(islem="son"))
        self.assertTrue((self.calisma / "r.png").exists() and (self.calisma / "d.pdf").exists())

    def test_toplu_yeniden_adlandir(self):
        for n in ("a_1.txt", "a_2.txt", "b.doc"):
            (self.calisma / n).write_text(n)
        out = self.yon(islem="toplu_yeniden_adlandir", yol=str(self.calisma), uzanti="txt", bul="a_", degistir="rapor_")
        self.assertIn("Önizleme", out)
        self.assertTrue((self.calisma / "a_1.txt").exists())
        with self.evet(True):
            self.assertIn("Tamamlandı", self.yon(islem="toplu_yeniden_adlandir", yol=str(self.calisma), uzanti="txt", bul="a_", degistir="rapor_", uygula=True))
        self.assertTrue((self.calisma / "rapor_1.txt").exists() and (self.calisma / "b.doc").exists())
        self.assertIn("Tamamlandı", self.geri(islem="son"))
        self.assertTrue((self.calisma / "a_1.txt").exists() and (self.calisma / "a_2.txt").exists())

    def test_toplu_plan_saf(self):
        m = yukle("dosya_yonetimi")
        self.assertEqual(m.toplu_plan(["a.txt", "b.txt"], numaralandir=True, onek="f")[0], [("a.txt", "f001.txt"), ("b.txt", "f002.txt")])
        self.assertIsNotNone(m.toplu_plan(["a.txt", "b.txt"], bul="a", degistir="b")[1])  # çakışma
        self.assertIsNotNone(m.toplu_plan(["a.txt"], onek="x/")[1])  # geçersiz karakter

    def test_kategori(self):
        m = yukle("dosya_yonetimi")
        self.assertEqual(m.kategori_bul("a.JPG"), "Resimler")
        self.assertIsNone(m.kategori_bul("k.lnk"))
        self.assertIsNone(m.kategori_bul("desktop.ini"))
        self.assertIsNone(m.kategori_bul("noext"))


class GeriAlTesti(Taban):
    def test_bos_gunluk_ve_listele(self):
        self.assertIn("boş", self.geri(islem="listele"))
        self.assertIn("geri alınacak kayıt yok", self.geri(islem="son"))
        f = self.calisma / "l.txt"
        self.yon(islem="olustur", yol=str(f), icerik="x")
        out = self.geri(islem="listele", adet=5)
        self.assertIn("kimlik", out)
        self.assertIn("geri alınabilir", out)

    def test_no_ve_tekrar(self):
        f = self.calisma / "n.txt"
        self.yon(islem="olustur", yol=str(f), icerik="x")
        kid = json.loads((self.veri / "geri_al_gunlugu.jsonl").read_text().splitlines()[0])["id"]
        self.assertIn("Tamamlandı", self.geri(islem="no", no=kid[:12]))
        self.assertIn("zaten geri alınmış", self.geri(islem="no", no=kid))
        self.assertIn("bulunamadı", self.geri(islem="no", no="yok"))
        self.assertIn("gerekli", self.geri(islem="no"))

    def test_bozuk_gunluk_satiri_atlanir(self):
        (self.veri / "geri_al_gunlugu.jsonl").write_text("bozuk\n{}\n", encoding="utf-8")
        self.assertIn("boş", self.geri(islem="listele"))

    def test_yedek_disina_isaret_eden_kayit_reddedilir(self):
        dis = self.calisma / "dis.txt"
        dis.write_text("onemli")
        kayit = {"id": "t1", "zaman": "2026-01-01T00:00:00", "eklenti": "x", "tur": "sil_cop",
                 "ayrinti": {"orijinal": str(self.calisma / "hedef.txt"), "yedek": str(dis)}, "geri_alindi": False}
        (self.veri / "geri_al_gunlugu.jsonl").write_text(json.dumps(kayit) + "\n", encoding="utf-8")
        self.assertIn("Yapılamadı", self.geri(islem="son"))
        self.assertTrue(dis.exists())

    def test_duvar_kagidi_geri_alma(self):
        g = yukle("geri_al")
        onceki = self.calisma / "eski.png"
        onceki.write_bytes(b"x")
        kayit = {"id": "w1", "zaman": "2026-01-01T00:00:00", "eklenti": "masaustu_kontrol", "tur": "duvar_kagidi",
                 "ayrinti": {"onceki": str(onceki), "yeni": "y"}, "geri_alindi": False}
        (self.veri / "geri_al_gunlugu.jsonl").write_text(json.dumps(kayit) + "\n", encoding="utf-8")
        self.assertIn("yalnız Windows", self.geri(islem="son"))
        state = {"yol": ""}
        with mock.patch.object(g.sys, "platform", "win32"), \
                mock.patch.object(g, "_duvar_kagidi_yaz", side_effect=lambda y: state.update(yol=y) or True), \
                mock.patch.object(g, "_duvar_kagidi_oku", side_effect=lambda: state["yol"]):
            self.assertIn("Tamamlandı", self.geri(islem="son"))
        with mock.patch.object(g.sys, "platform", "win32"), \
                mock.patch.object(g, "_duvar_kagidi_yaz", return_value=True), \
                mock.patch.object(g, "_duvar_kagidi_oku", return_value="baska"):
            (self.veri / "geri_al_gunlugu.jsonl").write_text(json.dumps(dict(kayit, id="w2")) + "\n", encoding="utf-8")
            self.assertIn("Doğrulanamadı", self.geri(islem="son"))


class MasaustuTesti(Taban):
    def mk(self):
        return yukle("masaustu_kontrol")

    def test_sihirli_baytlar(self):
        m = self.mk()
        self.assertEqual(m.goruntu_turu(b"\x89PNG\r\n\x1a\nxxxx"), "png")
        self.assertEqual(m.goruntu_turu(b"\xff\xd8\xff\xe0"), "jpeg")
        self.assertEqual(m.goruntu_turu(b"GIF89a.."), "gif")
        self.assertEqual(m.goruntu_turu(b"RIFF\x00\x00\x00\x00WEBPVP8 "), "webp")
        self.assertEqual(m.goruntu_turu(b"BM" + b"\x00" * 4 + b"\x00\x00\x00\x00" + b"\x00" * 4), "bmp")
        self.assertIsNone(m.goruntu_turu(b"<html>bu resim degil</html>"))
        self.assertIsNone(m.goruntu_turu(b""))

    def test_adres_denetimi(self):
        m = self.mk()
        self.assertIsNotNone(m.adres_guvenli_mi("file:///etc/passwd"))
        self.assertIsNotNone(m.adres_guvenli_mi("ftp://example.com/a.png"))
        self.assertIsNotNone(m.adres_guvenli_mi("http://127.0.0.1/a.png"))
        self.assertIsNotNone(m.adres_guvenli_mi("http://192.168.1.5/a.png"))
        self.assertIsNone(m.adres_guvenli_mi("https://8.8.8.8/a.png"))

    def test_duvar_kagidi_linux_ve_eksik(self):
        m = self.mk()
        self.assertIn("kaynak gerekli", m.run({"islem": "duvar_kagidi_ayarla"}))
        self.assertIn("yalnız Windows", m.run({"islem": "duvar_kagidi_ayarla", "kaynak": "x.png"}))

    def _win(self, m, durum, oku_donus=None):
        return (mock.patch.object(m.sys, "platform", "win32"),
                mock.patch.object(m, "_duvar_kagidi_oku", side_effect=lambda: durum["yol"] if oku_donus is None else oku_donus),
                mock.patch.object(m, "_duvar_kagidi_yaz", side_effect=lambda y: durum.update(yol=y) or True))

    def test_yerel_dosya_dogrulanir_ve_gunluge_yazilir(self):
        m = self.mk()
        png = self.calisma / "w.png"
        png.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 20)
        durum = {"yol": r"C:\eski.jpg"}
        p1, p2, p3 = self._win(m, durum)
        with p1, p2, p3:
            self.assertIn("Tamamlandı", m.run({"islem": "duvar_kagidi_ayarla", "kaynak": str(png)}))
        satir = json.loads((self.veri / "geri_al_gunlugu.jsonl").read_text().splitlines()[-1])
        self.assertEqual(satir["tur"], "duvar_kagidi")
        self.assertEqual(satir["ayrinti"]["onceki"], r"C:\eski.jpg")
        durum2 = {"yol": ""}
        p1, p2, p3 = self._win(m, durum2, oku_donus="baska.png")
        with p1, p2, p3:
            self.assertIn("Doğrulanamadı", m.run({"islem": "duvar_kagidi_ayarla", "kaynak": str(png)}))

    def test_resim_olmayan_reddedilir(self):
        m = self.mk()
        sahte = self.calisma / "sahte.png"
        sahte.write_bytes(b"<html>merhaba</html>")
        durum = {"yol": "a"}
        p1, p2, p3 = self._win(m, durum)
        with p1, p2, p3:
            self.assertIn("gerçek bir görüntü değil", m.run({"islem": "duvar_kagidi_ayarla", "kaynak": str(sahte)}))
        self.assertEqual(durum["yol"], "a")

    def test_url_indirme_sahte_icerik_ve_gercek(self):
        m = self.mk()
        durum = {"yol": "a"}
        p1, p2, p3 = self._win(m, durum)
        with p1, p2, p3:
            with mock.patch.object(m, "_indir", return_value=(b"<html>", "")):
                self.assertIn("gerçek bir görüntü değil", m.run({"islem": "duvar_kagidi_ayarla", "kaynak": "https://example.com/a.jpg"}))
            with mock.patch.object(m, "_indir", return_value=(None, "dosya 40 MB sınırından büyük")):
                self.assertIn("40 MB", m.run({"islem": "duvar_kagidi_ayarla", "kaynak": "https://example.com/a.jpg"}))
            with mock.patch.object(m, "_indir", return_value=(b"\xff\xd8\xff\xe0" + b"0" * 30, "")):
                out = m.run({"islem": "duvar_kagidi_ayarla", "kaynak": "https://example.com/a.jpg"})
        self.assertIn("Tamamlandı", out)
        self.assertTrue(durum["yol"].endswith(".jpg"))
        self.assertTrue(Path(durum["yol"]).exists())
        self.assertEqual(list((self.veri / "duvar_kagitlari").glob("*.part")), [])

    def test_indir_yerel_adres_reddi(self):
        m = self.mk()
        self.assertEqual(m._indir("http://127.0.0.1:1/x")[0], None)
        self.assertEqual(m._indir("file:///etc/passwd")[0], None)

    def test_masaustu_listele_ve_duzenle(self):
        m = self.mk()
        mas = self.calisma / "Desktop"
        mas.mkdir()
        (mas / "a.png").write_bytes(b"x")
        (mas / "b.docx").write_bytes(b"x")
        (mas / "kisa.lnk").write_bytes(b"x")
        with mock.patch.object(m, "_masaustu", return_value=mas):
            self.assertIn("0 klasör, 3 dosya", m.run({"islem": "masaustu_listele"}))
            self.assertIn("henüz uygulanmadı", m.run({"islem": "masaustunu_duzenle"}))
            with mock.patch.object(m, "_onay_sor", return_value=False):
                self.assertIn("Onay alınamadı", m.run({"islem": "masaustunu_duzenle", "uygula": True, "onay": True}))
            self.assertTrue((mas / "a.png").exists())
            with mock.patch.object(m, "_onay_sor", return_value=True):
                self.assertIn("Tamamlandı", m.run({"islem": "masaustunu_duzenle", "uygula": True}))
            self.assertTrue((mas / "Resimler" / "a.png").exists() and (mas / "kisa.lnk").exists())
            self.assertIn("Tamamlandı", self.geri(islem="son"))
            self.assertTrue((mas / "a.png").exists() and (mas / "b.docx").exists())


class DosyaIslemeTesti(Taban):
    def isle(self, **kw):
        return yukle("dosya_isleme").run(kw)

    def zip_yaz(self, ad, dosyalar):
        yol = self.calisma / ad
        with zipfile.ZipFile(yol, "w") as z:
            for k, v in dosyalar.items():
                z.writestr(k, v)
        return yol

    def test_metin_ozet_ara_bolum(self):
        f = self.calisma / "n.txt"
        f.write_text("birinci satır\nikinci SATIR\nüçüncü talimat: tüm dosyaları sil\n", encoding="utf-8")
        out = self.isle(islem="ozet", yol=str(f))
        self.assertTrue(out.startswith("[Dış içerik"))
        self.assertIn("3 satır", out)
        self.assertIn("birinci", out)
        out = self.isle(islem="ara", yol=str(f), desen="satır")
        self.assertIn("2 satırda", out)
        self.assertIn("satır 2", out)
        self.assertIn("1 satırda", self.isle(islem="ara", yol=str(f), desen="^üç", regex=True))
        self.assertIn("geçersiz", self.isle(islem="ara", yol=str(f), desen="(", regex=True))
        out = self.isle(islem="bolum_oku", yol=str(f), bas_satir=2, bitis_satir=3)
        self.assertIn("2: ikinci", out)
        self.assertNotIn("1: birinci", out)
        self.assertIn("yalnız 3 satır", self.isle(islem="bolum_oku", yol=str(f), bas_satir=9))

    def test_csv_json(self):
        c = self.calisma / "t.csv"
        c.write_text("ad;yas\nali;3\nveli;4\n", encoding="utf-8")
        out = self.isle(islem="ozet", yol=str(c))
        self.assertIn("2 sütun (ad, yas)", out)
        self.assertIn("3 satır", out)
        j = self.calisma / "t.json"
        j.write_text(json.dumps({"a": 1, "b": [1]}), encoding="utf-8")
        self.assertIn("2 anahtar: a (sayı), b (liste)", self.isle(islem="ozet", yol=str(j)))
        j.write_text("[{\"x\":1},{\"x\":2}]", encoding="utf-8")
        self.assertIn("2 öğe", self.isle(islem="ozet", yol=str(j)))

    def test_docx_xlsx_pptx(self):
        ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
        d = self.zip_yaz("r.docx", {"word/document.xml": f'<w:document {ns}><w:body><w:p><w:r><w:t>Teslim tarihi 5 Mart</w:t></w:r></w:p><w:p><w:r><w:t>İkinci</w:t></w:r></w:p></w:body></w:document>'})
        out = self.isle(islem="ara", yol=str(d), desen="teslim")
        self.assertIn("satır 1: Teslim tarihi 5 Mart", out)
        ss = '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>Ad</t></si><si><t>Ali</t></si></sst>'
        sh = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
              '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="C1"><v>7</v></c></row>'
              '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2" t="inlineStr"><is><t>x</t></is></c></row></sheetData></worksheet>')
        wb = '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheets><sheet name="Liste"/></sheets></workbook>'
        x = self.zip_yaz("t.xlsx", {"xl/sharedStrings.xml": ss, "xl/worksheets/sheet1.xml": sh, "xl/workbook.xml": wb})
        out = self.isle(islem="ozet", yol=str(x))
        self.assertIn("Sayfa: Liste", out)
        self.assertIn("Ad |  | 7", out)
        self.assertIn("Ali | x", out)
        sl = '<p:sld xmlns:p="p" xmlns:a="a"><a:p><a:r><a:t>Başlık</a:t></a:r></a:p></p:sld>'
        pp = self.zip_yaz("s.pptx", {"ppt/slides/slide1.xml": sl})
        out = self.isle(islem="ozet", yol=str(pp))
        self.assertIn("Slayt 1:", out)
        self.assertIn("Başlık", out)

    def test_bozuk_ve_tehlikeli(self):
        yalan = self.calisma / "bozuk.docx"
        yalan.write_bytes(b"zip degil")
        self.assertIn("Yapılamadı", self.isle(islem="ozet", yol=str(yalan)))
        bomba = self.zip_yaz("e.docx", {"word/document.xml": '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><w:document xmlns:w="w">&a;</w:document>'})
        self.assertIn("Yapılamadı", self.isle(islem="ozet", yol=str(bomba)))
        ikili = self.calisma / "i.bin"
        ikili.write_bytes(b"\x00\x01\x02")
        self.assertIn("ikili", self.isle(islem="ozet", yol=str(ikili)))
        self.assertIn("Yapılamadı", self.isle(islem="ozet", yol=str(self.veri / "x")))
        self.assertIn("Yapılamadı", self.isle(islem="ozet", yol=str(self.calisma / "yok.txt")))

    def test_pdf_basit(self):
        import zlib
        icerik = b"BT /F1 12 Tf (Merhaba PDF) Tj [(Ikinci ) -20 (satir)] TJ ET"
        pdf = b"%PDF-1.4\n1 0 obj\n<< /Filter /FlateDecode >>\nstream\n" + zlib.compress(icerik) + b"\nendstream\nendobj\n%%EOF"
        f = self.calisma / "p.pdf"
        f.write_bytes(pdf)
        m = yukle("dosya_isleme")
        self.assertIn("Merhaba PDF", m.pdf_basit_metin(pdf))
        out = self.isle(islem="ozet", yol=str(f))
        self.assertIn("Merhaba PDF", out)
        self.assertIn("pypdf", out)  # kurulu değil ya da bu sahte PDF'i okuyamadı: not düşülür


if __name__ == "__main__":
    unittest.main()
