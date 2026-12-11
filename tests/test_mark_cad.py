"""cad_cizim eklentisi: biçim, saf fonksiyonlar, sahte COM ile çizim akışı, sahte soket sunucusuyla köprü ve onay kutusu. Windows/AutoCAD gerekmez."""
import copy
import importlib.util
import json
import math
import os
import socket
import tempfile
import threading
import unittest
import zlib
from pathlib import Path
from unittest import mock

from jarvis import selfdev

DIR = Path(__file__).resolve().parent.parent / "jarvis" / "eklentiler"
_M = {}


def yukle():
    if "m" not in _M:
        spec = importlib.util.spec_from_file_location("mark_cad_cizim", DIR / "cad_cizim.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _M["m"] = m
    return _M["m"]


class BicimTesti(unittest.TestCase):
    def test_bicim(self):
        raw = (DIR / "cad_cizim.py").read_bytes()
        self.assertNotIn(b"\r", raw)
        code = raw.decode("utf-8")
        self.assertIn("Uyarlama: ayoubmep/omnibridge-mcp", code)
        self.assertIn("Copyright (c) 2026 OmniBridge contributors", code)
        spec, errs = selfdev.extract_plugin_spec(code)
        self.assertEqual(errs, [])
        self.assertEqual(spec["name"], "cad_cizim")
        blocking, _ = selfdev.scan_code(code)
        self.assertEqual(blocking, [])
        m = yukle()
        json.dumps(m.PLUGIN)
        self.assertEqual(m.PLUGIN["parameters"]["type"], "object")

    def test_bos_ve_bozuk_parametre(self):
        m = yukle()
        for girdi in (None, {}, "x", [], {"islem": 5}, {"islem": "yok"}, {"islem": "oku", "uygulama": "bilinmeyen"}):
            self.assertIsInstance(m.run(girdi), str)
        for islem in m.ISLEMLER:
            for win in (False, True):
                with mock.patch.object(m, "_windows", return_value=win), mock.patch.object(m, "_com_baglan", side_effect=m._Hata("bağlanılamadı")):
                    out = m.run({"islem": islem})
                    self.assertIsInstance(out, str)
                    self.assertTrue(out)

    def test_windows_disi(self):
        m = yukle()
        with mock.patch.object(m, "_windows", return_value=False):
            for islem in ("uygulamalar", "oku", "degistir", "ekran_goruntusu", "cizgi_ciz"):
                self.assertEqual(m.run({"islem": islem}), "Bu özellik yalnız Windows'ta çalışır.")
            self.assertIn("kurulum gerekmez", m.run({"islem": "rehber"}))


class SafTest(unittest.TestCase):
    def setUp(self):
        self.m = yukle()

    def test_sayi(self):
        m = self.m
        self.assertEqual(m.sayi_oku("1,5", "x"), 1.5)
        for kotu in (float("nan"), float("inf"), -float("inf"), 1e12, "abc", True, None, ""):
            with self.assertRaises(m._Hata):
                m.sayi_oku(kotu, "x")
        with self.assertRaises(m._Hata):
            m.sayi_oku(0, "r", alt=0, kesin_alt=True)

    def test_katman(self):
        m = self.m
        self.assertEqual(m.katman_temizle("BORU 1"), ("BORU_1", True))
        self.assertEqual(m.katman_temizle("A-WALL"), ("A-WALL", False))
        self.assertEqual(m.katman_temizle('a<b>|c"'), ("abc", True))
        self.assertEqual(m.katman_temizle("*;?")[0], "")
        self.assertEqual(len(m.katman_temizle("a" * 100)[0]), 60)

    def test_noktalar(self):
        m = self.m
        self.assertEqual(m.noktalari_ayristir("0,0; 5.5,3"), [(0.0, 0.0, None), (5.5, 3.0, None)])
        self.assertEqual(m.noktalari_ayristir("0,0 5,5"), [(0.0, 0.0, None), (5.0, 5.0, None)])
        self.assertEqual(m.noktalari_ayristir("0 0 5 5")[1], (5.0, 5.0, None))
        self.assertEqual(m.noktalari_ayristir([[1, 2, 3], {"x": 4, "y": 5}])[0], (1.0, 2.0, 3.0))
        self.assertEqual(m.noktalari_ayristir([1, 2, 3, 4])[1], (3.0, 4.0, None))
        for kotu in ("", None, "1,2,3,4; 5,6", "a,b; 1,2", "0,0; nan,1", "0 0 5", "1e99,0; 1,1", 5):
            with self.assertRaises(m._Hata):
                m.noktalari_ayristir(kotu, en_az=2)
        with self.assertRaises(m._Hata):
            m.noktalari_ayristir(";".join("1,1" for _ in range(502)))

    def test_plan(self):
        m = self.m
        pl = m.plan_olustur("dikdortgen", {"x1": 0, "y1": 0, "x2": 10, "y2": 5})
        self.assertEqual(pl["adet"], 1)
        self.assertTrue(pl["ogeler"][0][2])
        self.assertEqual(m.plan_olustur("cizgi", {"noktalar": "0,0;1,0;1,1"})["adet"], 2)
        self.assertEqual(m.plan_olustur("boru_hatti", {"noktalar": "0,0;1,0"})["katman"], "BORU")
        self.assertEqual(m.plan_olustur("polyline", {"noktalar": "0,0,5;1,0,6"})["ogeler"][0][0], "poly3d")
        self.assertEqual(m.plan_olustur("yay", {"merkez_x": 0, "merkez_y": 0, "yaricap": 2, "baslangic_acisi": 0, "bitis_acisi": 90})["ogeler"][0][4], math.radians(90))
        self.assertEqual(m.plan_olustur("daire", {"noktalar": ";".join(f"{i},0" for i in range(500)), "yaricap": 1})["adet"], 500)
        kotu = [
            ("daire", {"noktalar": ";".join(f"{i},0" for i in range(501)), "yaricap": 1}),
            ("daire", {"merkez_x": 0, "merkez_y": 0, "yaricap": -1}),
            ("daire", {"merkez_x": float("nan"), "merkez_y": 0, "yaricap": 1}),
            ("cizgi", {"x1": 0, "y1": 0, "x2": float("inf"), "y2": 0}),
            ("dikdortgen", {"x1": 0, "y1": 0, "x2": 0, "y2": 5}),
            ("metin", {"metin": "x" * 501, "merkez_x": 0, "merkez_y": 0, "yukseklik": 1}),
            ("katman_olustur", {}),
            ("katman_olustur", {"katman": "*?"}),
            ("polyline", {"noktalar": "0,0"}),
            ("cizgi", {"noktalar": "0,0;1,1", "renk": 300}),
            ("silme", {}),
        ]
        for eylem, p in kotu:
            with self.subTest(eylem=eylem, p=str(p)[:40]):
                with self.assertRaises(m._Hata):
                    m.plan_olustur(eylem, p)

    def test_kopru_istegi_ve_onay_metni(self):
        m = self.m
        r = m.kopru_istegi_olustur("tk", "exec", "result = 1", "modify", 9999, "JARVIS: x")
        self.assertEqual((r["token"], r["op"], r["code"], r["mode"], r["timeout"]), ("tk", "exec", "result = 1", "modify", 300))
        self.assertEqual(m.kopru_istegi_olustur("tk", "exec", "x", "garip")["mode"], "read")
        self.assertEqual(set(m.kopru_istegi_olustur("tk", "ping")), {"token", "op"})
        kutu = m.onay_metni("Blender", "a" * 1000, "küp ekle")
        self.assertIn("a" * 600, kutu)
        self.assertNotIn("a" * 601, kutu)
        self.assertIn("400 karakter daha", kutu)
        self.assertIn("küp ekle", kutu)

    def test_oku_riski(self):
        m = self.m
        self.assertIsNone(m.oku_kodu_riskli_mi("result = [o.name for o in bpy.data.objects]"))
        for k in ("import os", "open('x','w')", "bpy.ops.object.delete()", "doc.Save()", "subprocess.run(['a'])"):
            self.assertIsNotNone(m.oku_kodu_riskli_mi(k), k)

    def test_birim_ve_png(self):
        m = self.m
        self.assertEqual(m.birim_adi(4), "milimetre")
        self.assertIn("milimetre", m.birim_cumlesi(4))
        self.assertIn("teyit", m.birim_cumlesi(0))
        self.assertIn("okunamadı", m.birim_cumlesi(None))
        png = m.png_olustur(2, 1, bytes([255, 0, 0, 0, 255, 0]))
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        i = png.index(b"IDAT")
        n = int.from_bytes(png[i - 4:i], "big")
        self.assertEqual(zlib.decompress(png[i + 4:i + 4 + n]), bytes([0, 255, 0, 0, 0, 255, 0]))

    def test_token_yolu(self):
        m = self.m
        with tempfile.TemporaryDirectory() as t, mock.patch.dict(os.environ, {"OMNIBRIDGE_HOME": t}, clear=False):
            os.environ.pop("OMNIBRIDGE_TOKEN", None)
            self.assertEqual(m.token_yolu(), Path(t) / "token")
            self.assertIsNone(m.token_oku())
            (Path(t) / "token").write_text("abc123\n")
            self.assertEqual(m.token_oku(), "abc123")


# ---------------------------------------------------------------- sahte COM
class SahteVarlik:
    def __init__(self, ad, **kw):
        self.ObjectName = ad
        self.Layer = "0"
        self.color = 256
        self.Closed = False
        self.__dict__.update(kw)


class SahteMs:
    def __init__(self):
        self.items = []
        self.cagrilar = []
        self.sinir = None

    @property
    def Count(self):
        return len(self.items)

    def Item(self, i):
        return self.items[i]

    def _ekle(self, ad, **kw):
        if self.sinir is not None and len(self.items) >= self.sinir:
            raise RuntimeError("sahte hata")
        v = SahteVarlik(ad, **kw)
        self.items.append(v)
        return v

    def AddLine(self, a, b):
        self.cagrilar.append(("line", a, b))
        return self._ekle("AcDbLine", Length=math.dist(a[:2], b[:2]))

    def AddLightWeightPolyline(self, d):
        self.cagrilar.append(("lw", d))
        return self._ekle("AcDbPolyline", Length=10.0, Area=6.0)

    def Add3DPoly(self, d):
        self.cagrilar.append(("3d", d))
        return self._ekle("AcDb3dPolyline")

    def AddCircle(self, c, r):
        self.cagrilar.append(("circle", c, r))
        return self._ekle("AcDbCircle", Circumference=2 * math.pi * r, Area=math.pi * r * r)

    def AddArc(self, c, r, a, b):
        self.cagrilar.append(("arc", c, r, a, b))
        return self._ekle("AcDbArc", ArcLength=r * (b - a))

    def AddText(self, s, p, h):
        self.cagrilar.append(("text", s))
        return self._ekle("AcDbText", TextString=s)


class SahteKatmanlar:
    def __init__(self):
        self.liste = [type("K", (), {"Name": "0"})()]

    @property
    def Count(self):
        return len(self.liste)

    def Item(self, i):
        return self.liste[i]

    def Add(self, ad):
        for k in self.liste:
            if k.Name == ad:
                return k
        k = type("K", (), {"Name": ad, "color": 7})()
        self.liste.append(k)
        return k


class SahteDoc:
    Name = "plan.dwg"

    def __init__(self, birim=4, undo=True):
        self.ModelSpace = SahteMs()
        self.Layers = SahteKatmanlar()
        self.birim = birim
        self.olaylar = []
        if undo:
            self.StartUndoMark = lambda: self.olaylar.append("basla")
            self.EndUndoMark = lambda: self.olaylar.append("bitti")

    def GetVariable(self, ad):
        return self.birim


class CizimTesti(unittest.TestCase):
    def kur(self, **kw):
        m = yukle()
        self.doc = SahteDoc(**kw)
        for p in (
            mock.patch.object(m, "_windows", return_value=True),
            mock.patch.object(m, "_com_baglan", return_value=(object(), self.doc)),
            mock.patch.object(m, "_doubles", side_effect=lambda v: tuple(float(x) for x in v)),
        ):
            p.start()
            self.addCleanup(p.stop)
        return m

    def test_cizgi_ciz(self):
        m = self.kur()
        out = m.run({"islem": "cizgi_ciz", "x1": 0, "y1": 0, "x2": 3000, "y2": 4000, "katman": "BORU 1"})
        self.assertIn("Tamamlandı: 1 varlık eklendi, çizimde toplam 1", out)
        self.assertIn("milimetre", out)
        self.assertIn("BORU_1", out)
        self.assertEqual(self.doc.ModelSpace.cagrilar[0], ("line", (0.0, 0.0, 0.0), (3000.0, 4000.0, 0.0)))
        self.assertEqual(self.doc.ModelSpace.items[0].Layer, "BORU_1")
        self.assertEqual(self.doc.olaylar, ["basla", "bitti"])
        self.assertIn("Ctrl+Z", out)

    def test_daire_cok_ve_renk(self):
        m = self.kur()
        out = m.run({"islem": "degistir", "eylem": "daire", "noktalar": "0,0; 100,0; 200,0", "yaricap": 25, "katman": "SPR", "renk": 1})
        self.assertIn("3 varlık eklendi", out)
        self.assertTrue(all(v.color == 1 and v.Layer == "SPR" for v in self.doc.ModelSpace.items))

    def test_diger_eylemler(self):
        m = self.kur()
        for p, adet in (
            ({"eylem": "polyline", "noktalar": "0,0;10,0;10,5", "kapali": True}, 1),
            ({"eylem": "dikdortgen", "x1": 0, "y1": 0, "x2": 4, "y2": 3}, 1),
            ({"eylem": "boru_hatti", "noktalar": "0,0;10,0;10,5"}, 1),
            ({"eylem": "yay", "merkez_x": 0, "merkez_y": 0, "yaricap": 5, "baslangic_acisi": 0, "bitis_acisi": 90}, 1),
            ({"eylem": "metin", "metin": "DN50", "merkez_x": 1, "merkez_y": 1, "yukseklik": 2.5}, 1),
            ({"eylem": "polyline", "noktalar": "0,0,1;5,5,2"}, 1),
        ):
            with self.subTest(p["eylem"]):
                out = m.run(dict(p, islem="degistir"))
                self.assertIn(f"Tamamlandı: {adet} varlık eklendi", out)
        self.assertEqual(self.doc.ModelSpace.Count, 6)

    def test_katman_olustur(self):
        m = self.kur()
        out = m.run({"islem": "degistir", "eylem": "katman_olustur", "katman": "SU", "renk": 5})
        self.assertIn("SU katmanı hazır", out)
        self.assertEqual(self.doc.Layers.Item(1).color, 5)

    def test_gecersiz_girdi_com_a_dokunmaz(self):
        m = self.kur()
        out = m.run({"islem": "degistir", "eylem": "daire", "merkez_x": 0, "merkez_y": 0, "yaricap": float("nan")})
        self.assertIn("sayı", out)
        self.assertEqual(self.doc.ModelSpace.Count, 0)
        self.assertEqual(self.doc.olaylar, [])
        self.assertIn("kod çalıştırılmaz", m.run({"islem": "degistir", "kod": "x=1"}))

    def test_undo_yoksa_durust(self):
        m = self.kur(undo=False)
        out = m.run({"islem": "cizgi_ciz", "x1": 0, "y1": 0, "x2": 1, "y2": 1})
        self.assertIn("Geri alma grubu kurulamadı", out)
        self.assertIn("Tamamlandı", out)

    def test_yarida_kalan_cizim(self):
        m = self.kur()
        self.doc.ModelSpace.sinir = 2
        out = m.run({"islem": "degistir", "eylem": "daire", "noktalar": "0,0;1,1;2,2;3,3", "yaricap": 1})
        self.assertIn("yarıda kaldı: 2 varlık", out)
        self.assertEqual(self.doc.olaylar, ["basla", "bitti"])

    def test_dogrulanamadi(self):
        m = self.kur()
        sayac = {"n": 0}
        ms = self.doc.ModelSpace

        def say(self_):
            sayac["n"] += 1
            if sayac["n"] > 1:
                raise RuntimeError("okunamadı")
            return len(self_.items)

        with mock.patch.object(type(ms), "Count", property(say)):
            out = m.run({"islem": "cizgi_ciz", "x1": 0, "y1": 0, "x2": 1, "y2": 1})
        self.assertIn("Doğrulanamadı", out)

    def test_birim_belirsiz_uyarisi(self):
        m = self.kur(birim=0)
        self.assertIn("teyit", m.run({"islem": "cizgi_ciz", "x1": 0, "y1": 0, "x2": 1, "y2": 1}))

    def test_okuma(self):
        m = self.kur(birim=6)
        m.run({"islem": "degistir", "eylem": "cizgi", "noktalar": "0,0;3,4", "katman": "A"})
        m.run({"islem": "degistir", "eylem": "daire", "merkez_x": 0, "merkez_y": 0, "yaricap": 1, "katman": "B"})
        ozet = m.run({"islem": "oku"})
        self.assertIn("2 varlık", ozet)
        self.assertIn("metre", ozet)
        self.assertIn("plan.dwg", ozet)
        self.assertIn("1 adet Line", ozet)
        v = m.run({"islem": "oku", "eylem": "varliklari_oku", "tur": "cizgi"})
        self.assertIn("1 varlık bulundu", v)
        self.assertIn("uzunluk 5,00", v)
        v = m.run({"islem": "oku", "eylem": "varliklari_oku", "katman": "b"})
        self.assertIn("daire", v)
        self.assertIn("alan 3,14", v)
        self.assertIn("islem=degistir", m.run({"islem": "oku", "eylem": "cizgi"}))

    def test_200_sinir(self):
        m = self.kur()
        for i in range(250):
            self.doc.ModelSpace.items.append(SahteVarlik("AcDbLine", Length=1.0))
        out = m.run({"islem": "oku", "eylem": "varliklari_oku", "liste_sayisi": 3})
        self.assertIn("200 varlık bulundu", out)
        self.assertIn("3: çizgi", out)
        self.assertNotIn("4: çizgi", out)

    def test_mesgul_yeniden_dene(self):
        m = yukle()

        class E(Exception):
            hresult = -2147418111

        n = {"i": 0}

        def f():
            n["i"] += 1
            if n["i"] < 3:
                raise E()
            return "ok"

        with mock.patch.object(m.time, "sleep"):
            self.assertEqual(m._dene(f), "ok")
        with self.assertRaises(ValueError):
            m._dene(lambda: (_ for _ in ()).throw(ValueError("x")))


# ---------------------------------------------------------------- sahte köprü sunucusu
class SahteSunucu:
    def __init__(self, token="gizli"):
        self.token = token
        self.istekler = []
        self.s = socket.socket()
        self.s.bind(("127.0.0.1", 0))
        self.s.listen(5)
        self.s.settimeout(0.2)
        self.port = self.s.getsockname()[1]
        self.calisiyor = True
        self.t = threading.Thread(target=self._dongu, daemon=True)
        self.t.start()

    def _dongu(self):
        while self.calisiyor:
            try:
                c, _ = self.s.accept()
            except (socket.timeout, OSError):
                continue
            try:
                veri = b""
                while b"\n" not in veri:
                    k = c.recv(65536)
                    if not k:
                        break
                    veri += k
                istek = json.loads(veri.split(b"\n", 1)[0].decode())
                self.istekler.append(istek)
                if istek.get("token") != self.token:
                    y = {"ok": False, "error": "bad token"}
                elif istek.get("op") == "ping":
                    y = {"ok": True, "result": {"app": "blender", "port": self.port}}
                elif istek.get("op") == "exec":
                    y = {"ok": True, "result": 42, "stdout": "merhaba\n"}
                else:
                    y = {"ok": False, "error": "unknown op"}
                c.sendall(json.dumps(y).encode() + b"\n")
            finally:
                c.close()

    def kapat(self):
        self.calisiyor = False
        self.s.close()


class KopruTesti(unittest.TestCase):
    def kur(self, token_dosya="gizli", sunucu_token="gizli"):
        m = yukle()
        self.m = m
        self.sunucu = SahteSunucu(sunucu_token)
        self.addCleanup(self.sunucu.kapat)
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        if token_dosya is not None:
            (Path(self.t.name) / "token").write_text(token_dosya)
        tablo = copy.deepcopy(m.UYGULAMALAR)
        tablo["blender"]["port"] = self.sunucu.port
        for p in (
            mock.patch.object(m, "_windows", return_value=True),
            mock.patch.dict(os.environ, {"OMNIBRIDGE_HOME": self.t.name}),
            mock.patch.object(m, "UYGULAMALAR", tablo),
        ):
            p.start()
            self.addCleanup(p.stop)
        os.environ.pop("OMNIBRIDGE_TOKEN", None)
        return m

    def execler(self):
        return [i for i in self.sunucu.istekler if i.get("op") == "exec"]

    def test_oku_gonderir(self):
        m = self.kur()
        with mock.patch.object(m, "_onay_sor", side_effect=AssertionError("oku onay istemez")):
            out = m.run({"islem": "oku", "uygulama": "blender", "kod": "result = len(bpy.data.objects)"})
        self.assertIn("Sonuç: 42", out)
        self.assertIn("merhaba", out)
        e = self.execler()
        self.assertEqual(len(e), 1)
        self.assertEqual((e[0]["mode"], e[0]["code"], e[0]["token"]), ("read", "result = len(bpy.data.objects)", "gizli"))

    def test_oku_riskli_kod_gonderilmez(self):
        m = self.kur()
        out = m.run({"islem": "oku", "uygulama": "blender", "kod": "bpy.ops.object.delete()"})
        self.assertIn("islem=degistir", out)
        self.assertEqual(self.sunucu.istekler, [])

    def test_degistir_onayli(self):
        m = self.kur()
        with mock.patch.object(m, "_onay_sor", return_value=True) as onay:
            out = m.run({"islem": "degistir", "uygulama": "blender", "kod": "bpy.ops.mesh.primitive_cube_add()", "ozet": "küp ekle"})
        self.assertIn("kod çalıştırıldı", out)
        self.assertIn("bpy.ops.mesh.primitive_cube_add()", onay.call_args[0][0])
        e = self.execler()
        self.assertEqual(len(e), 1)
        self.assertEqual(e[0]["mode"], "modify")

    def test_onay_reddedilince_hicbir_sey_gonderilmez(self):
        m = self.kur()
        with mock.patch.object(m, "_onay_sor", return_value=False):
            out = m.run({"islem": "degistir", "uygulama": "blender", "kod": "bpy.ops.mesh.primitive_cube_add()"})
        self.assertIn("hiçbir şey gönderilmedi", out)
        self.assertEqual(self.execler(), [])

    def test_onay_windows_disi_false(self):
        m = yukle()
        with mock.patch.object(m, "_windows", return_value=False):
            self.assertFalse(m._onay_sor("x"))

    def test_yanlis_token_reddedilir(self):
        m = self.kur(token_dosya="yanlis")
        with mock.patch.object(m, "_onay_sor", return_value=True):
            out = m.run({"islem": "degistir", "uygulama": "blender", "kod": "x = 1"})
        self.assertIn("belirteci reddetti", out)
        self.assertEqual(self.execler(), [])

    def test_token_dosyasi_yok(self):
        m = self.kur(token_dosya=None)
        out = m.run({"islem": "oku", "uygulama": "blender", "kod": "result = 1"})
        self.assertIn("Köprü kurulu değil", out)
        self.assertEqual(self.sunucu.istekler, [])

    def test_kopru_kapali(self):
        m = self.kur()
        self.sunucu.kapat()
        self.sunucu.t.join(2)
        out = m.run({"islem": "oku", "uygulama": "blender", "kod": "result = 1"})
        self.assertIn("ulaşılamadı", out)

    def test_uygulamalar_listesi_ve_rehber(self):
        m = self.kur()
        with mock.patch.object(m, "_com_var_mi", return_value="kurulu değil"):
            out = m.run({"islem": "uygulamalar"})
        self.assertIn("Blender: köprü açık", out)
        r = m.run({"islem": "rehber", "uygulama": "blender"})
        self.assertIn("omnibridge install blender", r)
        self.assertIn("onay kutusu", r)

    def test_autocad_kod_gonderilmez(self):
        m = self.kur()
        with mock.patch.object(m, "_com_baglan", side_effect=AssertionError("dokunma")):
            out = m.run({"islem": "oku", "uygulama": "autocad", "eylem": "cizgi"})
        self.assertIn("islem=degistir", out)


if __name__ == "__main__":
    unittest.main()
