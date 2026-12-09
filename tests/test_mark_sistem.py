"""Mark-LVIII'den taşınan sistem eklentileri: biçim kontrolleri ve platformdan bağımsız mantık (ağ yok, Windows kodu mock'lanır)."""
import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jarvis import selfdev

DIR = Path(__file__).resolve().parent.parent / "jarvis" / "eklentiler"
ADLAR = ["pencere_yonetimi", "uygulama_bulucu", "bilgisayar_ayarlari", "otomatik_baslat"]
_C = {}


def yukle(ad):
    if ad not in _C:
        s = importlib.util.spec_from_file_location("mks_" + ad, DIR / f"{ad}.py")
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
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
                spec, errs = selfdev.extract_plugin_spec(code)
                self.assertEqual(errs, [])
                blocking, _ = selfdev.scan_code(code)
                self.assertEqual(blocking, [])
                for islem in m.PLUGIN["parameters"]["properties"]["islem"]["enum"]:
                    out = m.run({"islem": islem})
                    self.assertIsInstance(out, str)
                    self.assertTrue(out)
                for girdi in (None, {}, [], "x", {"islem": 5}, {"islem": "yok"}):
                    self.assertIsInstance(m.run(girdi), str)

    def test_linux_windows_mesaji(self):
        with mock.patch("sys.platform", "linux"):
            for ad in ADLAR:
                m = yukle(ad)
                for islem in m.PLUGIN["parameters"]["properties"]["islem"]["enum"]:
                    self.assertIn("yalnız Windows", m.run({"islem": islem}))


class PencereMantik(unittest.TestCase):
    m = yukle("pencere_yonetimi")

    def test_agac_ve_koruma(self):
        sur = {1: (0, "explorer.exe"), 5: (1, "cmd.exe"), 9: (5, "python.exe"), 10: (9, "x.exe"), 20: (1, "chrome.exe")}
        t = self.m.agac_pidleri(sur, 9)
        self.assertEqual(t, {9, 10, 5})
        self.assertTrue(self.m.korunan_mu({"pid": 5, "exe": "cmd.exe", "baslik": "a"}, t))
        self.assertTrue(self.m.korunan_mu({"pid": 99, "exe": "pythonw.exe", "baslik": "a"}, t))
        self.assertTrue(self.m.korunan_mu({"pid": 99, "exe": "x.exe", "baslik": "JARVIS HUD"}, t))
        self.assertFalse(self.m.korunan_mu({"pid": 20, "exe": "chrome.exe", "baslik": "Google"}, t))

    def test_hedef_secimi(self):
        pens = [{"pid": 9, "exe": "python.exe", "baslik": "JARVIS"}, {"pid": 20, "exe": "chrome.exe", "baslik": "Google"}, {"pid": 21, "exe": "EXCEL.EXE", "baslik": "Kitap1 - Excel"}]
        h, _ = self.m.hedefleri_sec(pens, "", {9})
        self.assertEqual(h[0]["pid"], 20)
        h, _ = self.m.hedefleri_sec(pens, "excel", {9})
        self.assertEqual(h[0]["pid"], 21)
        h, msg = self.m.hedefleri_sec(pens, "python", {9})
        self.assertEqual(h, [])
        self.assertIn("asistan", msg)
        h, msg = self.m.hedefleri_sec(pens, "word", {9})
        self.assertEqual(h, [])

    def test_monitor_ve_alan(self):
        self.assertEqual(self.m.monitor_sec(0, 2, "sonraki"), (1, ""))
        self.assertEqual(self.m.monitor_sec(0, 2, "onceki"), (1, ""))
        self.assertIsNone(self.m.monitor_sec(0, 2, "3")[0])
        self.assertIsNone(self.m.monitor_sec(0, 1, "sonraki")[0])
        self.assertEqual(self.m.monitor_sec(0, 2, "2")[0], 1)
        w = (0, 0, 1000, 800)
        self.assertEqual(self.m.sol_alan(w), (0, 0, 500, 800))
        self.assertEqual(self.m.sag_alan(w), (500, 0, 1000, 800))
        r = self.m.goreli_tasi((100, 100, 600, 500), (0, 0, 1000, 800), (1000, 0, 3000, 1600))
        self.assertTrue(r[0] >= 1000 and r[2] <= 3000)


class BulucuMantik(unittest.TestCase):
    m = yukle("uygulama_bulucu")
    apps = [{"ad": "Hesap Makinesi", "tur": "aumid", "hedef": "x!App"}, {"ad": "Visual Studio Code", "tur": "lnk", "hedef": "a.lnk"},
            {"ad": "Visual Studio 2022", "tur": "lnk", "hedef": "b.lnk"}, {"ad": "Google Chrome", "tur": "lnk", "hedef": "c.lnk"}, {"ad": "Fotoğraflar", "tur": "aumid", "hedef": "p"}]

    def test_takma_adlar(self):
        for q in ("calculator", "Taschenrechner", "calculadora", "hesap makinesi"):
            k, a = self.m.karar(self.m.siralama(q, self.apps))
            self.assertEqual((k, a["ad"]), ("kesin", "Hesap Makinesi"), q)
        k, a = self.m.karar(self.m.siralama("vs code", self.apps))
        self.assertEqual((k, a["ad"]), ("kesin", "Visual Studio Code"))

    def test_belirsiz_ve_yok(self):
        k, adaylar = self.m.karar(self.m.siralama("visual studio", self.apps))
        self.assertEqual(k, "belirsiz")
        self.assertGreaterEqual(len(adaylar), 2)
        self.assertEqual(self.m.karar(self.m.siralama("zzzqqq", self.apps))[0], "yok")

    def test_ayristirma_ve_tarama(self):
        j = json.dumps([{"Name": "Saat", "AppID": "Microsoft.Clock!App"}, {"Name": "Web", "AppID": "https://x.com"}])
        self.assertEqual([a["ad"] for a in self.m.startapps_ayristir(j)], ["Saat"])
        self.assertEqual(self.m.startapps_ayristir("bozuk"), [])
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "Alt"))
            for f in ("Alt/Foo.lnk", "Bar.lnk", "Foo Uninstall.lnk", "x.txt"):
                Path(d, f).write_text("")
            self.assertEqual(sorted(a["ad"] for a in self.m.lnk_tara([d, "/yok"])), ["Bar", "Foo"])

    def test_calisiyorsa_ikinci_kopya_acilmaz(self):
        uyg = {"ad": "Google Chrome", "tur": "lnk", "hedef": "c.lnk"}
        pen = [{"hwnd": 7, "baslik": "Yeni sekme - Google Chrome", "exe": "chrome.exe", "pid": 1}]
        with mock.patch.object(self.m, "_lnk_hedef_exe", return_value="chrome.exe"), mock.patch.object(self.m, "_pencereler", return_value=pen), \
                mock.patch.object(self.m, "_one_getir", return_value=True), mock.patch.object(self.m, "_baslat") as b:
            out = self.m._ac(uyg)
        b.assert_not_called()
        self.assertIn("ikinci kopya açmadım", out)

    def test_pencere_eslesmesi_gevsek_degil(self):
        self.assertFalse(self.m.pencere_eslesir("Chrome", "", {"exe": "msedge.exe", "baslik": "chrome ipuçları - Edge"}))


class AyarMantik(unittest.TestCase):
    m = yukle("bilgisayar_ayarlari")

    def test_saf(self):
        self.assertEqual(self.m.tus_sayisi(50, 30), ("yukari", 10))
        self.assertEqual(self.m.tus_sayisi(10, 30), ("asagi", 10))
        self.assertEqual(self.m.sinirla(150), 100)
        self.assertEqual(self.m.sayi("abc", "x")[0], None)
        self.assertTrue(self.m.sayi("abc", "x")[1])
        self.assertIs(self.m.netsh_durum("Admin State: Enabled"), True)
        self.assertIs(self.m.netsh_durum("Yönetici Durumu: Devre dışı"), False)
        self.assertIsNone(self.m.netsh_durum("hiç"))
        self.assertEqual(self.m.parlaklik_ayristir("\r\n55\r\n"), 55)

    def test_onaysiz_guc_islemi_yapilmaz(self):
        with mock.patch("sys.platform", "win32"), mock.patch.object(self.m, "_onay_sor", return_value=False):
            for islem in ("uyku", "yeniden_baslat", "kapat"):
                out = self.m.run({"islem": islem, "onay": True})
                self.assertIn("onay verilmedi", out)
            self.assertIn("onay verilmedi", self.m.run({"islem": "wifi_kapat"}))


class OtomatikMantik(unittest.TestCase):
    m = yukle("otomatik_baslat")

    def test_komut(self):
        k, a = self.m.komut_olustur(True, r"C:\J\JARVIS.exe", r"C:\J")
        self.assertEqual(k, r'"C:\J\JARVIS.exe"')
        k, a = self.m.komut_olustur(False, r"C:\Py\python.exe", r"C:\J", exists=lambda p: True)
        self.assertIn("pythonw.exe", k)
        self.assertIn("runpy", k)
        k, a = self.m.komut_olustur(False, r"C:\Py\python.exe", r"C:\J", exists=lambda p: False)
        self.assertIn("python.exe", a)

    def test_onaysiz_yazmaz(self):
        with mock.patch("sys.platform", "win32"), mock.patch.object(self.m, "_onay_sor", return_value=False), \
                mock.patch.dict("sys.modules", {"winreg": mock.MagicMock()}), mock.patch.object(self.m, "_oku", return_value=None):
            self.assertIn("onay verilmedi", self.m.run({"islem": "ac"}))
        with mock.patch("sys.platform", "win32"), mock.patch.object(self.m, "_onay_sor", return_value=False), \
                mock.patch.dict("sys.modules", {"winreg": mock.MagicMock()}), mock.patch.object(self.m, "_oku", return_value="x"):
            self.assertIn("onay verilmedi", self.m.run({"islem": "kapat"}))


if __name__ == "__main__":
    unittest.main()
