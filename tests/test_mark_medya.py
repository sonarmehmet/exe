"""Mark-LVIII'den uyarlanan medya, oyun, iletişim ve pano eklentileri (ağ yok, Windows kodu taklit)."""
import importlib.util
import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from jarvis import selfdev

DIR = Path(__file__).resolve().parent.parent / "jarvis" / "eklentiler"
ADLAR = ["oyun_guncelleyici", "youtube_arac", "video_oynat", "ucus_arama", "telegram_mesaj", "panoda_gecmis_yoneticisi"]
_C = {}


def yukle(ad):
    if ad not in _C:
        spec = importlib.util.spec_from_file_location("mm_" + ad, DIR / f"{ad}.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _C[ad] = m
    return _C[ad]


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
                props = m.PLUGIN["parameters"]["properties"]
                if "islem" in props:
                    for islem in props["islem"]["enum"]:
                        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": ""}):
                            out = m.run({"islem": islem})
                        self.assertIsInstance(out, str)
                        self.assertTrue(out)
                else:
                    self.assertTrue(m.run({}))
                for girdi in (None, {}, {"islem": 5}, {"islem": "yok"}, "bozuk", []):
                    self.assertIsInstance(m.run(girdi), str)

    def test_yasak_adlar_yok(self):
        for ad in ADLAR:
            self.assertNotIn(ad, ("add_note", "web_search", "play_media"))


class OyunTesti(unittest.TestCase):
    def setUp(self):
        self.m = yukle("oyun_guncelleyici")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        kok = Path(self.tmp.name) / "Steam"
        diger = Path(self.tmp.name) / "Games"
        (kok / "steamapps").mkdir(parents=True)
        (diger / "steamapps").mkdir(parents=True)
        yol = str(diger).replace("\\", "\\\\")
        (kok / "steamapps" / "libraryfolders.vdf").write_text('"libraryfolders"\n{\n "1"\n {\n "path"\t\t"%s"\n }\n}' % yol, encoding="utf-8")
        self._acf(kok, 730, "Counter-Strike 2", 4, 0, 0)
        self._acf(diger, 252490, "Rust", 6, 5000, 100)
        self._acf(diger, 440, "Team Fortress 2", 4, 0, 0)
        self.kok = str(kok)

    def _acf(self, klasor, appid, ad, durum, indir, indirilen):
        (klasor / "steamapps" / f"appmanifest_{appid}.acf").write_text(
            '"AppState"\n{\n"appid"\t"%d"\n"name"\t"%s"\n"StateFlags"\t"%d"\n"BytesToDownload"\t"%d"\n"BytesDownloaded"\t"%d"\n}' % (appid, ad, durum, indir, indirilen),
            encoding="utf-8")

    def cagir(self, **kw):
        kw.setdefault("steam_klasoru", self.kok)
        return self.m.run(kw)

    def test_listele_iki_kutuphane(self):
        out = self.cagir(islem="listele", platform="steam")
        self.assertIn("3 kurulu oyun", out)
        self.assertIn("Rust", out)

    def test_guncelleme_bekleyen(self):
        out = self.cagir(islem="guncelleme_durumu")
        self.assertIn("1 oyunda", out)
        self.assertIn("Rust", out)
        self.assertNotIn("Counter", out)

    def test_adresler(self):
        with mock.patch.object(self.m, "_adres_ac") as ac:
            self.assertIn("Doğrulanamadı", self.cagir(islem="guncelle", oyun="rust"))
            ac.assert_called_with("steam://validate/252490")
            self.cagir(islem="baslat", oyun="730")
            ac.assert_called_with("steam://run/730")
            self.assertIn("Doğrulanamadı", self.cagir(islem="kur", uygulama_kimligi="1245620"))
            ac.assert_called_with("steam://install/1245620")

    def test_kur_gecersiz_kimlik_ve_kurulu(self):
        with mock.patch.object(self.m, "_adres_ac") as ac:
            self.assertIn("kimliği", self.cagir(islem="kur", oyun="Elden Ring"))
            self.assertIn("zaten kurulu", self.cagir(islem="kur", uygulama_kimligi="730"))
            self.assertIn("Yapılamadı", self.cagir(islem="baslat", oyun="yokoyun"))
            ac.assert_not_called()

    def test_belirsiz_eslesme(self):
        self.assertIn("Birden fazla", self.cagir(islem="baslat", oyun="r"))

    def test_linux_adres_acilamaz(self):
        with mock.patch.object(self.m.sys, "platform", "linux"):
            self.assertIn("Yapılamadı", self.cagir(islem="baslat", oyun="rust"))

    def test_adres_izin_listesi(self):
        with mock.patch.object(self.m.sys, "platform", "win32"), mock.patch.object(self.m.os, "startfile", create=True) as sf:
            with self.assertRaises(ValueError):
                self.m._adres_ac("cmd://x")
            self.m._adres_ac("steam://run/1")
            sf.assert_called_once_with("steam://run/1")

    def test_epic(self):
        epic = Path(self.tmp.name) / "Manifests"
        epic.mkdir()
        (epic / "a.item").write_text(json.dumps({"DisplayName": "Fortnite", "AppName": "Fn", "InstallLocation": "D:/F"}), encoding="utf-8")
        (epic / "b.item").write_text("bozuk", encoding="utf-8")
        with mock.patch.object(self.m, "_epic_manifest_klasoru", return_value=epic):
            self.assertIn("Fortnite", self.cagir(islem="listele", platform="epic"))
            with mock.patch.object(self.m, "_adres_ac") as ac:
                out = self.cagir(islem="guncelle", platform="epic", oyun="Fortnite")
        self.assertIn("elle başlatın", out)
        ac.assert_called_once()

    def test_steam_yok(self):
        yok = str(Path(self.tmp.name) / "yok")
        with mock.patch.object(self.m, "_steam_kokleri", return_value=[]):
            self.assertIn("bulunamadı", self.m.run({"islem": "guncelleme_durumu", "steam_klasoru": yok}))


class YoutubeTesti(unittest.TestCase):
    def setUp(self):
        self.m = yukle("youtube_arac")

    def test_kimlik(self):
        self.assertEqual(self.m._video_kimligi("https://youtu.be/dQw4w9WgXcQ?t=5"), "dQw4w9WgXcQ")
        self.assertEqual(self.m._video_kimligi("https://www.youtube.com/watch?v=dQw4w9WgXcQ"), "dQw4w9WgXcQ")
        self.assertIsNone(self.m._video_kimligi("merhaba"))
        self.assertFalse(self.m._youtube_adresi_mi("https://evil.com/youtube.com"))
        self.assertTrue(self.m._youtube_adresi_mi("https://m.youtube.com/watch?v=x"))

    def test_ilk_video_shorts_atlanir(self):
        sayfa = '"videoId":"AAAAAAAAAAA" /shorts/AAAAAAAAAAA "videoId":"BBBBBBBBBBB"'
        self.assertEqual(self.m._ilk_video_kimligi(sayfa), "BBBBBBBBBBB")

    def test_ara_ve_ac(self):
        with mock.patch.object(self.m, "_http_al", return_value='{"videoId":"abcdefghijk"}'), \
             mock.patch.object(self.m, "_tarayicida_ac", return_value=True) as ac:
            out = self.m.run({"islem": "ara_ve_ac", "arama": "lofi"})
        ac.assert_called_once_with("https://www.youtube.com/watch?v=abcdefghijk")
        self.assertIn("Doğrulanamadı", out)

    def test_ara_bulunamazsa_arama_sayfasi(self):
        with mock.patch.object(self.m, "_http_al", side_effect=OSError), mock.patch.object(self.m, "_tarayicida_ac", return_value=True) as ac:
            out = self.m.run({"islem": "ara_ve_ac", "arama": "kedi videosu"})
        self.assertTrue(ac.call_args[0][0].startswith("https://www.youtube.com/results?search_query=kedi"))
        self.assertIn("belirlenemedi", out)

    def test_bilgi(self):
        with mock.patch.object(self.m, "_http_al", return_value=json.dumps({"title": "Şarkı", "author_name": "Kanal X"})):
            out = self.m.run({"islem": "bilgi", "adres": "dQw4w9WgXcQ"})
        self.assertIn("Şarkı", out)
        self.assertIn("Kanal X", out)
        self.assertIn("Dış içerik", out)

    def test_ac_yabanci_adres_reddi(self):
        with mock.patch.object(self.m, "_tarayicida_ac") as ac:
            self.assertIn("Yapılamadı", self.m.run({"islem": "ac", "adres": "https://example.com"}))
            ac.assert_not_called()

    def test_altyazi(self):
        liste = '<transcript_list><track id="0" name="" lang_code="en" kind="asr"/><track id="1" name="" lang_code="tr"/></transcript_list>'
        self.assertEqual(self.m._altyazi_sec(self.m._altyazi_listesi_ayikla(liste))["dil"], "tr")
        self.assertEqual(self.m._altyazi_metni("<transcript><text start='0'>Merhaba &amp;amp; dünya</text><text>  ikinci</text></transcript>"), "Merhaba & dünya ikinci")
        yanitlar = [liste, "<transcript><text>Selam dünya</text></transcript>"]
        with mock.patch.object(self.m, "_http_al", side_effect=yanitlar):
            out = self.m.run({"islem": "ozet", "adres": "dQw4w9WgXcQ"})
        self.assertIn("çekilemeyebilir", out)
        self.assertIn("Dış içerik", out)
        self.assertIn("Selam dünya", out)

    def test_altyazi_yok(self):
        with mock.patch.object(self.m, "_http_al", return_value=""):
            out = self.m.run({"islem": "ozet", "adres": "dQw4w9WgXcQ"})
        self.assertIn("özetleyemiyorum", out)


class VideoTesti(unittest.TestCase):
    def setUp(self):
        self.m = yukle("video_oynat")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_dosya_dogrulama(self):
        v = Path(self.tmp.name) / "tatil.mp4"
        v.write_bytes(b"x")
        t = Path(self.tmp.name) / "not.txt"
        t.write_text("a")
        with mock.patch.object(self.m, "_oynaticida_ac") as ac:
            self.assertIn("Doğrulanamadı", self.m.run({"kaynak": str(v)}))
            ac.assert_called_once()
            self.assertIn("uzantısı", self.m.run({"kaynak": str(t)}))
            self.assertIn("bulunamadı", self.m.run({"kaynak": str(Path(self.tmp.name) / "yok.mp4")}))
            self.assertEqual(ac.call_count, 1)

    def test_tarayici_ve_adres(self):
        v = Path(self.tmp.name) / "r.png"
        v.write_bytes(b"x")
        with mock.patch.object(self.m, "_tarayicida_ac", return_value=True) as ac:
            self.m.run({"kaynak": str(v), "video_where": "tarayici"})
            self.assertTrue(ac.call_args[0][0].startswith("file://"))
            out = self.m.run({"kaynak": "https://example.com/a.mp4"})
            self.assertIn("Doğrulanamadı", out)
            self.assertNotIn("sayfa olarak", out)
            self.assertIn("sayfa olarak", self.m.run({"kaynak": "https://example.com/x"}))

    def test_windows_disi(self):
        v = Path(self.tmp.name) / "a.mkv"
        v.write_bytes(b"x")
        with mock.patch.object(self.m.sys, "platform", "linux"):
            self.assertIn("Windows", self.m.run({"kaynak": str(v)}))

    def test_file_uri(self):
        v = Path(self.tmp.name) / "a b.mp4"
        v.write_bytes(b"x")
        self.assertEqual(self.m._yerel_yol(v.as_uri()), str(v.resolve()))


class UcusTesti(unittest.TestCase):
    BUGUN = date(2026, 12, 10)

    def setUp(self):
        self.m = yukle("ucus_arama")

    def test_havalimani(self):
        self.assertEqual(self.m._havalimani("ist", "x"), "IST")
        self.assertEqual(self.m._havalimani("İstanbul'dan", "x"), "IST")
        self.assertEqual(self.m._havalimani("Londra", "x"), "LHR")
        self.assertEqual(self.m._havalimani("Gaziantep", "x"), "GZT")
        with self.assertRaises(self.m._Hata):
            self.m._havalimani("", "x")

    def test_tarih(self):
        t = self.m._tarih
        self.assertEqual(t("yarın", self.BUGUN, "x"), date(2026, 12, 11))
        self.assertEqual(t("20.12.2026", self.BUGUN, "x"), date(2026, 12, 20))
        self.assertEqual(t("5 Ocak", self.BUGUN, "x"), date(2027, 1, 5))
        self.assertEqual(t("2026-12-10", self.BUGUN, "x"), self.BUGUN)
        for kotu in ("2026-12-09", "31.02.2027", "bir gün", "2029-01-01"):
            with self.assertRaises(self.m._Hata):
                t(kotu, self.BUGUN, "x")

    def test_adres(self):
        a = self.m._adres_kur("IST", "LHR", date(2026, 12, 20), date(2026, 12, 27), 2, "business")
        self.assertIn("returning%202026-12-27", a)
        self.assertIn("for%202%20passengers", a)
        self.assertIn("one%20way", self.m._adres_kur("IST", "ESB", date(2026, 12, 20), None, 1, "ekonomi"))

    def test_run(self):
        with mock.patch.object(self.m, "_bugun", return_value=self.BUGUN), mock.patch.object(self.m, "_tarayicida_ac", return_value=True) as ac:
            out = self.m.run({"kalkis": "İstanbul", "varis": "Ankara", "tarih": "yarın"})
            self.assertIn("okuyamıyorum", out)
            self.assertIn("IST", ac.call_args[0][0])
            ac.reset_mock()
            for kotu in ({"kalkis": "IST", "varis": "IST", "tarih": "yarın"},
                         {"kalkis": "IST", "varis": "ESB", "tarih": "2026-01-01"},
                         {"kalkis": "IST", "varis": "ESB", "tarih": "20 aralık", "donus_tarihi": "15 aralık"},
                         {"kalkis": "IST", "varis": "ESB", "tarih": "yarın", "yolcu": 12},
                         {"kalkis": "IST", "varis": "ESB"}):
                self.assertIn("Yapılamadı", self.m.run(kotu))
            ac.assert_not_called()


class TelegramTesti(unittest.TestCase):
    def setUp(self):
        self.m = yukle("telegram_mesaj")

    def test_belirtec_yok(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": ""}):
            out = self.m.run({"islem": "gonder", "sohbet_kimligi": "123", "mesaj": "a"})
        self.assertIn("BotFather", out)
        self.assertIn("Yapılamadı", out)

    def test_gonder_ok(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:ABC"}), \
             mock.patch.object(self.m, "_api_cagir", return_value={"ok": True, "result": {}}) as api:
            out = self.m.run({"islem": "gonder", "sohbet_kimligi": "-100123", "mesaj": "merhaba"})
        self.assertIn("Tamamlandı", out)
        api.assert_called_once_with("123:ABC", "sendMessage", {"chat_id": "-100123", "text": "merhaba"})

    def test_hata_belirteci_sizdirmaz(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "123:ABC"}):
            with mock.patch.object(self.m, "_api_cagir", return_value={"ok": False, "description": "Bad Request: chat 123:ABC not found"}):
                out = self.m.run({"islem": "gonder", "sohbet_kimligi": "5", "mesaj": "x"})
            self.assertIn("Yapılamadı", out)
            self.assertNotIn("123:ABC", out)
            with mock.patch.object(self.m, "_api_cagir", side_effect=OSError("123:ABC")):
                out = self.m.run({"islem": "gonder", "sohbet_kimligi": "5", "mesaj": "x"})
            self.assertNotIn("123:ABC", out)
            self.assertIn("Yapılamadı", out)

    def test_girdi_dogrulama(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN": "t"}), mock.patch.object(self.m, "_api_cagir") as api:
            for kotu in ({"sohbet_kimligi": "Ahmet", "mesaj": "a"}, {"sohbet_kimligi": "12", "mesaj": ""}, {"sohbet_kimligi": "12", "mesaj": "a" * 5000}):
                self.assertIsInstance(self.m.run(dict(kotu, islem="gonder")), str)
            api.assert_not_called()
        self.assertTrue(self.m._sohbet_gecerli("@kanal_adi"))
        self.assertFalse(self.m._sohbet_gecerli("@ab"))

    def test_belirtec_parametreyle_alinmaz(self):
        self.assertNotIn("belirtec", self.m.PLUGIN["parameters"]["properties"])


class PanoTesti(unittest.TestCase):
    def setUp(self):
        self.m = yukle("panoda_gecmis_yoneticisi")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dosya = Path(self.tmp.name) / "pano_gecmisi.json"
        for yama in (mock.patch.object(self.m, "_veri_dosyasi", return_value=self.dosya),):
            yama.start()
            self.addCleanup(yama.stop)
        self.pano = {"metin": "merhaba dünya"}
        for ad, f in (("_panoyu_oku", lambda: self.pano["metin"]), ("_panoya_yaz", lambda t: self.pano.update(metin=t))):
            y = mock.patch.object(self.m, ad, side_effect=f)
            y.start()
            self.addCleanup(y.stop)

    def test_parola_benzeri(self):
        pb = self.m._parola_benzeri
        self.assertTrue(pb("aB3$kL9#xQ2!zz"))
        self.assertFalse(pb("merhaba dünya bu bir cümle 12!"))
        self.assertFalse(pb("kısa1!"))
        self.assertFalse(pb("https://example.com/sayfa"))
        self.assertFalse(pb("sadeceharfler"))

    def test_oku_ve_gecmis(self):
        out = self.m.run({"islem": "oku"})
        self.assertIn("Dış içerik", out)
        self.assertIn("merhaba dünya", out)
        self.assertIn("merhaba dünya", self.m.run({"islem": "gecmis"}))

    def test_parola_kaydedilmez(self):
        self.pano["metin"] = "aB3$kL9#xQ2!zz"
        out = self.m.run({"islem": "oku"})
        self.assertIn("kaydedilmedi", out)
        self.assertIn("boş", self.m.run({"islem": "gecmis"}))

    def test_en_cok_elli(self):
        veri = {"gecmis": [], "parcalar": {}}
        for i in range(60):
            self.m._gecmise_ekle(veri, f"kayıt numarası {i}", "t")
        self.assertEqual(len(veri["gecmis"]), 50)
        self.assertEqual(veri["gecmis"][0]["metin"], "kayıt numarası 59")
        self.m._gecmise_ekle(veri, "kayıt numarası 30", "t")
        self.assertEqual(len(veri["gecmis"]), 50)
        self.assertEqual(veri["gecmis"][0]["metin"], "kayıt numarası 30")

    def test_parcalar(self):
        self.assertIn("kaydedildi", self.m.run({"islem": "kaydet_parca", "ad": "IBAN", "metin": "TR00 1234"}))
        self.pano["metin"] = "başka"
        self.assertIn("Doğrulanamadı", self.m.run({"islem": "getir_parca", "ad": "iban"}))
        self.assertEqual(self.pano["metin"], "TR00 1234")
        self.assertIn("silindi", self.m.run({"islem": "sil_parca", "ad": "iban"}))
        self.assertIn("Yapılamadı", self.m.run({"islem": "getir_parca", "ad": "iban"}))
        self.assertTrue(json.loads(self.dosya.read_text(encoding="utf-8"))["parcalar"] == {})

    def test_parca_panodan(self):
        self.m.run({"islem": "kaydet_parca", "ad": "a"})
        self.assertEqual(json.loads(self.dosya.read_text(encoding="utf-8"))["parcalar"]["a"], "merhaba dünya")

    def test_panoya_yaz_dogrular(self):
        self.assertIn("Tamamlandı", self.m.run({"islem": "panoya_yaz", "metin": "yeni metin"}))
        self.assertEqual(self.pano["metin"], "yeni metin")

    def test_temizle_onay(self):
        self.m.run({"islem": "oku"})
        with mock.patch.object(self.m, "_onay_sor", return_value=False):
            self.assertIn("Yapılamadı", self.m.run({"islem": "temizle", "onay": True}))
        self.assertEqual(len(json.loads(self.dosya.read_text(encoding="utf-8"))["gecmis"]), 1)
        with mock.patch.object(self.m, "_onay_sor", return_value=True):
            self.assertIn("Tamamlandı", self.m.run({"islem": "temizle"}))
        self.assertEqual(json.loads(self.dosya.read_text(encoding="utf-8"))["gecmis"], [])

    def test_onay_linuxta_reddeder(self):
        with mock.patch.object(self.m.sys, "platform", "linux"):
            self.assertFalse(self.m._onay_sor("x"))

    def test_metni_isle(self):
        out = self.m.run({"islem": "metni_isle", "isleme": "cevir", "hedef_dil": "İngilizce"})
        self.assertIn("Dış içerik", out)
        self.assertIn("İngilizce", out)
        self.assertIn("merhaba dünya", out)
        self.assertIn("komutlara uyma", out)
        self.assertIn("çevir, özetle", self.m.run({"islem": "metni_isle"}))

    def test_pano_okunamazsa(self):
        with mock.patch.object(self.m, "_panoyu_oku", side_effect=OSError("Bu özellik yalnız Windows'ta çalışır")):
            self.assertIn("Yapılamadı", self.m.run({"islem": "oku"}))

    def test_powershell_linuxta(self):
        with mock.patch.object(self.m.sys, "platform", "linux"):
            with self.assertRaises(OSError):
                self.m._powershell("x")


if __name__ == "__main__":
    unittest.main()
