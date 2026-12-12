"""tesisat_elektrik_metraj: DXF ve sahte AutoCAD (COM) ile. Gerçek AutoCAD yok."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from jarvis import selfdev  # noqa: E402

YOL = ROOT / "jarvis" / "eklentiler" / "tesisat_elektrik_metraj.py"


def yukle():
    spec = importlib.util.spec_from_file_location("_t_tem", YOL)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def dxf(varliklar: list[list[tuple[int, object]]], insunits: int | None = 4) -> str:
    s: list[str] = []

    def y(k, v):
        s.append(str(k))
        s.append(str(v))

    y(0, "SECTION"); y(2, "HEADER")
    if insunits is not None:
        y(9, "$INSUNITS"); y(70, insunits)
    y(0, "ENDSEC"); y(0, "SECTION"); y(2, "ENTITIES")
    for v in varliklar:
        for k, x in v:
            y(k, x)
    y(0, "ENDSEC"); y(0, "EOF")
    return "\n".join(s) + "\n"


def cizgi(katman, x1, y1, x2, y2):
    return [(0, "LINE"), (8, katman), (10, x1), (20, y1), (11, x2), (21, y2)]


def poli(katman, pts, kapali=False):
    v = [(0, "LWPOLYLINE"), (8, katman), (90, len(pts)), (70, 1 if kapali else 0)]
    for x, y_ in pts:
        v += [(10, x), (20, y_)]
    return v


def blok(katman, ad, nitelik=None):
    v = [(0, "INSERT"), (8, katman), (2, ad), (10, 0), (20, 0)]
    if nitelik:
        v.append((66, 1))
    out = v
    if nitelik:
        out += [(0, "ATTRIB"), (8, katman), (1, nitelik), (0, "SEQEND")]
    return out


class SaflikTesti(unittest.TestCase):
    def setUp(self):
        self.m = yukle()

    def test_bicim(self):
        kod = YOL.read_text("utf-8")
        spec, hata = selfdev.extract_plugin_spec(kod)
        self.assertFalse(hata)
        self.assertEqual(spec["name"], "tesisat_elektrik_metraj")
        self.assertEqual(selfdev.scan_code(kod)[0], [])
        self.assertNotIn("\r", kod)
        json.dumps(self.m.PLUGIN)

    def test_bos_parametre_metin_doner(self):
        self.assertIsInstance(self.m.run({}), str)
        self.assertIsInstance(self.m.run(None), str)
        self.assertTrue(self.m.run({"islem": "yok"}).startswith("Yapılamadı"))

    def test_siniflama(self):
        kr = self.m.kurallari_yukle()
        s = lambda k, o="uzunluk", b="": (self.m.siniflandir(k, b, o, kr) or {}).get("kalem")  # noqa: E731
        self.assertEqual(s("M-ISITMA-GIDIS-DN25"), "Isıtma borusu")
        self.assertEqual(s("PIS SU"), "Pis su borusu")
        self.assertEqual(s("E-PRIZ", "adet"), "Priz")
        self.assertEqual(s("0", "adet", "KURESEL VANA"), "Vana / armatür")
        # yanlış pozitif tuzakları
        for k in ("TAVAN", "HATCH", "GAZETE", "DUSUNCE", "0", "Defpoints", "DIM"):
            self.assertIsNone(s(k), k)

    def test_cap_okuma(self):
        c = self.m.cap_oku
        self.assertEqual(c("ISITMA-DN25", "boru"), "DN25")
        self.assertEqual(c("TEMIZ SU Ø20", "boru"), "Ø20")
        self.assertEqual(c('SU 3/4"', "boru"), '3/4" (DN20)')
        self.assertEqual(c('SU 1 1/2"', "boru"), '1 1/2" (DN40)')
        self.assertEqual(c("PIS SU 110", "boru"), "110 mm")
        self.assertEqual(c("ISITMA", "boru"), "")
        self.assertEqual(c("NYM 3x2,5", "kablo"), "3x2,5")
        self.assertEqual(c("KABLO 5X16", "kablo"), "5x16")
        self.assertEqual(c("TAVA 300x60", "tava"), "300x60")
        self.assertEqual(c("TAVA 200", "tava"), "200 mm")
        self.assertEqual(c("HAVA 400x300", "kanal"), "400x300")

    def test_dirsek(self):
        self.assertEqual(self.m.dirsek_say([(0, 0), (10, 0), (10, 10), (20, 20), (20, 40)]), (1, 2))
        self.assertEqual(self.m.dirsek_say([(0, 0), (10, 0), (20, 0)]), (0, 0))  # düz
        self.assertEqual(self.m.dirsek_say([(0, 0), (10, 0), (10, 0), (20, 0)]), (0, 0))  # çakışık nokta

    def test_carpan(self):
        self.assertEqual(self.m.carpan_bul(4, None)[0], 0.001)
        self.assertEqual(self.m.carpan_bul(6, None)[0], 1.0)
        self.assertIsNone(self.m.carpan_bul(0, None)[0])
        self.assertIsNone(self.m.carpan_bul(None, None)[0])
        self.assertEqual(self.m.carpan_bul(0, 0.01)[0], 0.01)  # verilen çarpan çizim birimini ezer
        with self.assertRaises(self.m._Hata):
            self.m.carpan_bul(4, "abc")
        with self.assertRaises(self.m._Hata):
            self.m.carpan_bul(4, 0)


class DxfMetrajTesti(unittest.TestCase):
    def setUp(self):
        self.m = yukle()
        self.t = tempfile.TemporaryDirectory()
        tp = Path(self.t.name)
        self.m.CIKTI = tp / "metraj"
        self.m.KLASOR = tp / "cad"
        self.m.KURAL_DOSYASI = tp / "cad" / "kurallar.json"
        self.tp = tp

    def tearDown(self):
        self.t.cleanup()

    def _dosya(self, varliklar, insunits=4) -> str:
        f = self.tp / "plan.dxf"
        f.write_text(dxf(varliklar, insunits), "utf-8")
        return str(f)

    def test_tam_metraj(self):
        v = [
            cizgi("M-ISITMA-DN25", 0, 0, 5000, 0),
            poli("M-ISITMA-DN25", [(0, 1000), (3000, 1000), (3000, 4000)]),  # 6000 mm, 1 dirsek
            poli("M-ISITMA-DN32", [(0, 2000), (2000, 2000)]),
            cizgi("M-PIS SU-DN100", 0, 0, 0, 2500),
            cizgi("E-KABLO NYM 3x2,5", 0, 0, 10000, 0),
            blok("E-PRIZ", "PRIZ"),
            blok("E-PRIZ", "PRIZ"),
            blok("M-ISITMA-DN25", "KURESEL VANA"),
            cizgi("TAVAN", 0, 0, 99999, 0),  # sınıflanamaz, sayılmaz
        ]
        r = self.m.run({"islem": "metraj", "dosya_yolu": self._dosya(v)})
        self.assertTrue(r.startswith("Tamamlandı"), r)
        self.assertIn("Isıtma borusu DN25 11,0 m", r)  # 5 + 6 m
        self.assertIn("Isıtma borusu DN32 2,0 m", r)
        self.assertIn("Pis su borusu DN100 2,5 m", r)
        self.assertIn("kuvvet hattı 3x2,5 10,0 m", r.replace("Güç / ", ""))
        self.assertIn("Priz (PRIZ) 2 adet", r)
        self.assertIn("(KURESEL VANA) 1 adet", r)
        self.assertIn("dirsek 90° (tahmini)", r)
        self.assertIn("TAVAN", r)  # sınıflanamayan katman uyarısı
        self.assertIn("Ön metrajdır", r)
        csvler = list((self.tp / "metraj").glob("*.csv"))
        self.assertEqual(len(csvler), 1)
        ic = csvler[0].read_text("utf-8-sig")
        self.assertIn("Disiplin;Kalem;", ic)
        self.assertIn("11,0", ic)

    def test_disiplin_suzgeci(self):
        v = [cizgi("M-ISITMA-DN25", 0, 0, 1000, 0), cizgi("E-KABLO 3x2,5", 0, 0, 2000, 0)]
        d = self._dosya(v)
        mek = self.m.run({"islem": "metraj", "dosya_yolu": d, "disiplin": "mekanik"})
        self.assertIn("Isıtma", mek)
        self.assertNotIn("kablo", mek.lower().split("uyarı")[0])
        ele = self.m.run({"islem": "metraj", "dosya_yolu": d, "disiplin": "elektrik"})
        self.assertNotIn("Isıtma borusu DN25 1,0", ele)

    def test_fire(self):
        d = self._dosya([cizgi("M-ISITMA-DN25", 0, 0, 10000, 0)])
        r = self.m.run({"islem": "metraj", "dosya_yolu": d, "fire_yuzde": 10})
        self.assertIn("11,0 m", r)
        self.assertIn("%10 fire", r)
        self.assertTrue(self.m.run({"islem": "metraj", "dosya_yolu": d, "fire_yuzde": 50}).startswith("Yapılamadı"))

    def test_birimsiz_cizimde_tahmin_etmez(self):
        d = self._dosya([cizgi("M-ISITMA-DN25", 0, 0, 10000, 0)], insunits=0)
        r = self.m.run({"islem": "metraj", "dosya_yolu": d})
        self.assertTrue(r.startswith("Yapılamadı"), r)
        self.assertIn("birim_carpan", r)
        self.assertIn("10,0 m", self.m.run({"islem": "metraj", "dosya_yolu": d, "birim_carpan": 0.001}))

    def test_cap_belirtilmemis_uyarisi(self):
        d = self._dosya([cizgi("M-ISITMA", 0, 0, 1000, 0)])
        r = self.m.run({"islem": "metraj", "dosya_yolu": d})
        self.assertIn("çap/kesit belirtilmemiş", r)
        self.assertIn("yazılardan okumuyorum", r)

    def test_nitelikten_cap(self):
        d = self._dosya([blok("0", "RADYATOR", nitelik="DN15")])
        r = self.m.run({"islem": "metraj", "dosya_yolu": d})
        self.assertIn("Radyatör", r)

    def test_dizilimli_blok_sayilir(self):
        b = blok("E-PRIZ", "PRIZ") + [(70, 3), (71, 2)]
        r = self.m.run({"islem": "metraj", "dosya_yolu": self._dosya([b])})
        self.assertIn("6 adet", r)

    def test_katmanlar_ve_siniflanamayan(self):
        d = self._dosya([cizgi("M-ISITMA-DN25", 0, 0, 1000, 0), cizgi("XYZ", 0, 0, 500, 0)])
        r = self.m.run({"islem": "katmanlar", "dosya_yolu": d})
        self.assertIn("M-ISITMA-DN25: 1 çizgi, 1,0 m", r)
        self.assertIn("XYZ", r)
        self.assertIn("SINIFLANAMADI", r)

    def test_kural_ekle_ve_kullanilir(self):
        d = self._dosya([cizgi("XYZ-HAT", 0, 0, 2000, 0)])
        self.assertNotIn("Tesis", self.m.run({"islem": "metraj", "dosya_yolu": d}).split("Uyarı")[0])
        self.assertTrue(self.m.run({"islem": "kural_ekle", "disiplin": "mekanik", "kalem": "Tesis hattı", "anahtar": "xyz", "olcu": "uzunluk"}).startswith("Tamamlandı"))
        r = self.m.run({"islem": "metraj", "dosya_yolu": d})
        self.assertIn("Tesis hattı 2,0 m", r)
        self.assertIn("Tesis hattı", self.m.run({"islem": "kurallar"}))

    def test_kural_ekle_hatalari(self):
        self.assertTrue(self.m.run({"islem": "kural_ekle", "kalem": "x", "anahtar": "y"}).startswith("Yapılamadı"))
        self.assertTrue(self.m.run({"islem": "kural_ekle", "disiplin": "mekanik", "kalem": "x"}).startswith("Yapılamadı"))
        self.assertTrue(self.m.run({"islem": "kural_ekle", "disiplin": "mekanik", "kalem": "x", "anahtar": "y", "olcu": "kilo"}).startswith("Yapılamadı"))

    def test_bozuk_kural_dosyasi_cokertmez(self):
        (self.tp / "cad").mkdir()
        self.m.KURAL_DOSYASI.write_text("{bozuk", "utf-8")
        self.assertEqual(self.m.kurallari_yukle()[0]["kalem"], "Pis su borusu")
        self.m.KURAL_DOSYASI.write_text(json.dumps({"kurallar": [{"disiplin": "x"}, "abc", {"disiplin": "mekanik", "kalem": "A", "anahtar": []}]}), "utf-8")
        self.assertEqual(self.m.kurallari_yukle()[0]["kalem"], "Pis su borusu")

    def test_kural_sifirla_onaysiz_silmez(self):
        self.m.run({"islem": "kural_ekle", "disiplin": "mekanik", "kalem": "A", "anahtar": "b"})
        with mock.patch.object(self.m, "_onay", return_value=False):
            self.assertIn("onay alınamadı", self.m.run({"islem": "kural_sifirla"}))
        self.assertTrue(self.m.KURAL_DOSYASI.exists())
        with mock.patch.object(self.m, "_onay", return_value=True):
            self.assertTrue(self.m.run({"islem": "kural_sifirla"}).startswith("Tamamlandı"))
        self.assertFalse(self.m.KURAL_DOSYASI.exists())

    def test_dosya_hatalari(self):
        self.assertIn("bulunamadı", self.m.run({"islem": "metraj", "dosya_yolu": str(self.tp / "yok.dxf")}))
        dwg = self.tp / "a.dwg"
        dwg.write_bytes(b"AC1027")
        self.assertIn("DWG", self.m.run({"islem": "metraj", "dosya_yolu": str(dwg)}))
        ikili = self.tp / "b.dxf"
        ikili.write_bytes(b"AutoCAD Binary DXF\r\n\x1a\x00")
        self.assertIn("ikili", self.m.run({"islem": "metraj", "dosya_yolu": str(ikili)}))
        bozuk = self.tp / "c.dxf"
        bozuk.write_text("merhaba\ndünya\n", "utf-8")
        self.assertTrue(self.m.run({"islem": "metraj", "dosya_yolu": str(bozuk)}).startswith("Yapılamadı"))

    def test_hicbir_sey_siniflanmazsa_durust_soyler(self):
        r = self.m.run({"islem": "metraj", "dosya_yolu": self._dosya([cizgi("ABC", 0, 0, 100, 0)])})
        self.assertIn("sınıflanan eleman bulunamadı", r)
        self.assertIn("ABC", r)

    def test_yay_ve_kapali_polyline_uzunlugu(self):
        yay = [(0, "ARC"), (8, "M-ISITMA-DN25"), (10, 0), (20, 0), (40, 1000), (50, 0), (51, 180)]
        r = self.m.run({"islem": "metraj", "dosya_yolu": self._dosya([yay])})
        self.assertIn("3,1 m", r)  # pi * 1000 mm
        kare = poli("M-ISITMA-DN25", [(0, 0), (1000, 0), (1000, 1000), (0, 1000)], kapali=True)
        self.assertIn("4,0 m", self.m.run({"islem": "metraj", "dosya_yolu": self._dosya([kare])}))


class SahteAutoCadTesti(unittest.TestCase):
    """win32com yerine sahte nesneler: AutoCAD yolu, salt okuma, sınır ve hata durumları."""

    class V:
        def __init__(self, on, katman, **kw):
            self.ObjectName = on
            self.Layer = katman
            self.__dict__.update(kw)

    class Ms:
        def __init__(self, ogeler):
            self.o = ogeler
            self.Count = len(ogeler)

        def Item(self, i):
            return self.o[i]

    class Doc:
        def __init__(self, ms, ins=4):
            self.ModelSpace = ms
            self.Name = "kat1.dwg"
            self._ins = ins
            self.yazildi = []

        def GetVariable(self, ad):
            return self._ins

    def _kur(self, ogeler, ins=4, doc_yok=False, app_yok=False):
        doc = self.Doc(self.Ms(ogeler), ins)

        class App:
            ActiveDocument = None if doc_yok else doc

        def get_active(pid):
            if app_yok:
                raise OSError("çalışmıyor")
            return App()

        w = types.ModuleType("win32com")
        c = types.ModuleType("win32com.client")
        c.GetActiveObject = get_active
        w.client = c
        return mock.patch.dict(sys.modules, {"win32com": w, "win32com.client": c}), doc

    def setUp(self):
        self.m = yukle()
        self.t = tempfile.TemporaryDirectory()
        self.m.CIKTI = Path(self.t.name) / "metraj"

    def tearDown(self):
        self.t.cleanup()

    def _oge(self):
        V = self.V
        return [
            V("AcDbLine", "M-ISITMA-DN25", Length=5000.0, StartPoint=(0, 0, 0), EndPoint=(5000, 0, 0)),
            V("AcDbPolyline", "M-ISITMA-DN25", Length=6000.0, Coordinates=[0, 0, 3000, 0, 3000, 3000], Closed=False),
            V("AcDbBlockReference", "E-PRIZ", EffectiveName="PRIZ", HasAttributes=False),
            V("AcDbBlockReference", "0", EffectiveName="KURESEL VANA", HasAttributes=True, GetAttributes=lambda: [types.SimpleNamespace(TextString="DN25")]),
            V("AcDbText", "YAZI"),
        ]

    def test_autocad_metraj(self):
        yama, doc = self._kur(self._oge())
        with yama, mock.patch.object(self.m.sys, "platform", "win32"):
            r = self.m.run({"islem": "metraj", "kaynak": "autocad"})
        self.assertTrue(r.startswith("Tamamlandı"), r)
        self.assertIn("kat1", r)
        self.assertIn("Isıtma borusu DN25 11,0 m", r)
        self.assertIn("(PRIZ) 1 adet", r)
        self.assertIn("(KURESEL VANA) 1 adet", r)
        self.assertEqual(doc.yazildi, [])

    def test_tarama_siniri_uyarisi(self):
        yama, _ = self._kur(self._oge() * 400)  # 2000 varlık
        with yama, mock.patch.object(self.m.sys, "platform", "win32"):
            r = self.m.run({"islem": "metraj", "kaynak": "autocad", "tarama_siniri": 1000})
        self.assertIn("yalnız ilk 1000 okundu", r)
        self.assertIn("metraj eksik", r)

    def test_autocad_yok_ve_cizim_yok(self):
        yama, _ = self._kur([], app_yok=True)
        with yama, mock.patch.object(self.m.sys, "platform", "win32"):
            self.assertIn("AutoCAD çalışmıyor", self.m.run({"islem": "metraj"}))
        yama, _ = self._kur([], doc_yok=True)
        with yama, mock.patch.object(self.m.sys, "platform", "win32"):
            self.assertIn("açık çizim yok", self.m.run({"islem": "metraj"}))

    def test_windows_disinda_dxf_ister(self):
        with mock.patch.object(self.m.sys, "platform", "linux"):
            self.assertIn("DXF dosyası ver", self.m.run({"islem": "metraj"}))

    def test_com_meşgulse_tekrar_dener_sonra_vazgecer(self):
        n = [0]

        def f():
            n[0] += 1
            raise Exception("Call was rejected by callee")

        with mock.patch("time.sleep"):
            with self.assertRaises(Exception):
                self.m._com_dene(f, toplam=0.0)
        self.assertEqual(n[0], 1)


if __name__ == "__main__":
    unittest.main()
