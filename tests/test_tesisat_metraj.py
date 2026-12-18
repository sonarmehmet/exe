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
        self.assertIn("Pis su borusu", [r["kalem"] for r in self.m.kurallari_yukle()])
        self.m.KURAL_DOSYASI.write_text(json.dumps({"kurallar": [{"disiplin": "x"}, "abc", {"disiplin": "mekanik", "kalem": "A", "anahtar": []}]}), "utf-8")
        self.assertIn("Pis su borusu", [r["kalem"] for r in self.m.kurallari_yukle()])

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


def yazi(katman, x, y, metin):
    return [(0, "TEXT"), (8, katman), (10, x), (20, y), (1, metin)]


def insert(katman, ad, x, y):
    return [(0, "INSERT"), (8, katman), (2, ad), (10, x), (20, y)]


def oda():
    """Ana hat DN50 (x 0-5 m), 5 m'de DN42 dış çaplı devam, 2 m'de T branşman 1" ve dirsekli devamı, boru üzerinde yanıltıcı adlı blok."""
    return [
        cizgi("M-ISITMA", 0, 0, 5000, 0),
        cizgi("M-ISITMA", 5000, 0, 8000, 0),
        cizgi("M-ISITMA", 2000, 0, 2000, 3000),
        poli("M-ISITMA", [(2000, 3000), (2000, 3500), (4000, 3500)]),
        yazi("YAZI", 1000, 300, "DN50"), yazi("YAZI", 6500, 300, "%%c42"), yazi("YAZI", 2300, 1500, '1"'),
        yazi("YAZI", 500, 2500, "101"),
        insert("0", "PRIZ", 1000, 0), insert("0", "KURESEL VANA", 3500, 0), insert("0", "MASA", 9000, 9000),
    ]


class MalzemeListesiTesti(unittest.TestCase):
    def setUp(self):
        self.m = yukle()
        self.t = tempfile.TemporaryDirectory()
        self.tp = Path(self.t.name)
        self.m.CIKTI = self.tp / "metraj"
        self.m.KLASOR = self.tp / "cad"
        self.m.KURAL_DOSYASI = self.tp / "cad" / "kurallar.json"

    def tearDown(self):
        self.t.cleanup()

    def _d(self, v, ins=4):
        f = self.tp / "oda.dxf"
        f.write_text(dxf(v, ins), "utf-8")
        return str(f)

    def _xlsx(self, r):
        import re
        import zipfile

        yol = Path(re.search(r"Excel: (\S+\.xlsx)", r).group(1))
        with zipfile.ZipFile(yol) as z:
            sayfalar = {n: z.read(n).decode("utf-8") for n in z.namelist()}
        return yol, sayfalar

    def test_oda_cikti(self):
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(oda())})
        self.assertTrue(r.startswith("Tamamlandı"), r)
        self.assertIn("toplam 13,5 m boru", r)  # 5+3+3+0,5+2
        self.assertIn("Isıtma borusu DN25: 5,5 m", r)  # branşman: 1" yazısı + dirsekli devam komşudan
        self.assertIn("Isıtma borusu DN50: 5,0 m", r)
        self.assertIn("Ø42: 3,0 m", r)
        self.assertIn("1 te (redüksiyonlu)", r)
        self.assertIn("1 redüksiyon", r)
        self.assertIn("1 dirsek 90°", r)
        self.assertNotIn("101", r)  # oda numarası çap sayılmadı
        self.assertIn("Çaplar karışık", r)  # DN ile Ø birlikte: uyar

    def test_xlsx_icerik_ve_formul(self):
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(oda()), "fire_yuzde": 10})
        yol, sf = self._xlsx(r)
        self.assertTrue(yol.exists())
        self.assertEqual(sorted(n for n in sf if n.startswith("xl/worksheets/")), [f"xl/worksheets/sheet{i}.xml" for i in range(1, 6)])
        ml = sf["xl/worksheets/sheet1.xml"]
        self.assertIn("Malzeme", ml)
        self.assertIn("<f>E2*I2</f>", ml)  # tutar formülü
        self.assertIn("<v>6.05</v>", ml)  # 5,5 m x 1,10 fire
        self.assertIn("Çubuk adedi", ml)
        self.assertIn("Bloklar (kontrol)", sf["xl/workbook.xml"])

    def test_yaniltici_blok_adi_sessizce_dusmez(self):
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(oda())})
        _, sf = self._xlsx(r)
        tum = "".join(sf.values())
        self.assertIn("adı &apos;Priz&apos; ama boru üzerinde: KONTROL ET".replace("&apos;", "'"), tum)
        self.assertIn("SINIFI KONTROL ET", sf["xl/worksheets/sheet1.xml"])
        self.assertIn("KURESEL VANA", sf["xl/worksheets/sheet1.xml"])
        self.assertIn("DN50", sf["xl/worksheets/sheet4.xml"])  # vana kendi adına değil boru üzerinde: borunun çapını alır
        self.assertIn("boruya değmiyor", sf["xl/worksheets/sheet4.xml"])  # MASA kontrol sayfasında
        self.assertNotIn("MASA", sf["xl/worksheets/sheet1.xml"])  # ama malzeme listesini kirletmez

    def test_elektrik_blogu_boruya_degmiyorsa_listeye_girmez(self):
        v = [cizgi("M-ISITMA-DN25", 0, 0, 1000, 0), insert("E-PRIZ", "PRIZ", 50000, 50000)]
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)})
        _, sf = self._xlsx(r)
        self.assertNotIn("PRIZ", "".join(sf.values()))

    def test_birimsiz_cizim_tahmin_yok(self):
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(oda(), ins=0)})
        self.assertTrue(r.startswith("Yapılamadı"), r)
        self.assertIn("mm mi cm mi", r)
        self.assertTrue(self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(oda(), ins=0), "birim_carpan": 0.001}).startswith("Tamamlandı"))

    def test_boru_katmani_taninmiyorsa_istenir(self):
        v = [cizgi("KATMAN-X", 0, 0, 3000, 0), yazi("Y", 500, 200, "DN32")]
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)})
        self.assertIn("boru_katmanlari", r)
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v), "boru_katmanlari": "katman-x", "sistem": "Kazan dairesi"})
        self.assertIn("Kazan dairesi DN32: 3,0 m", r)

    def test_yazi_menzil_disindaysa_capsiz(self):
        v = [cizgi("M-ISITMA", 0, 0, 3000, 0), yazi("Y", 500, 5000, "DN32")]
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)})
        self.assertIn("çap belirtilmemiş", r)
        _, sf = self._xlsx(r)
        self.assertIn("ÇAP BULUNAMADI", sf["xl/worksheets/sheet1.xml"])
        self.assertIn("DN32", self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v), "metin_mesafe_m": 6}))

    def test_katman_adindaki_cap_yazidan_once_gelir(self):
        v = [cizgi("M-ISITMA-DN25", 0, 0, 3000, 0), yazi("Y", 500, 200, "DN80")]
        self.assertIn("DN25: 3,0 m", self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)}))

    def test_t_baglanti_ve_cap_yayilimi(self):
        v = [cizgi("M-ISITMA", 0, 0, 6000, 0), cizgi("M-ISITMA", 3000, 0, 3000, 2000), yazi("Y", 1000, 200, "DN50"), yazi("Y", 3300, 1000, "DN25")]
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)})
        self.assertIn("DN50: 6,0 m", r)  # ana hat tek yazıyla tümü; T'deki düz geçişte çap yayılır
        self.assertIn("DN25: 2,0 m", r)  # branşman ana hattın çapını almaz
        self.assertIn("1 te (redüksiyonlu)", r)

    def test_dirsekte_cap_degismez_ve_cizgiler_birlesir(self):
        v = [cizgi("M-ISITMA", 0, 0, 2000, 0), cizgi("M-ISITMA", 2005, 0, 2005, 3000), yazi("Y", 500, 200, "DN32")]  # 5 mm boşluk: birleşme toleransı içinde
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)})
        self.assertIn("DN32: 5,0 m", r)
        self.assertIn("1 dirsek 90°", r)
        r2 = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v), "birlesme_toleransi_mm": 1})
        self.assertNotIn("dirsek", r2)  # tolerans daraltılınca birleşmez

    def test_dirsek_45_ve_serbest_uc(self):
        v = [cizgi("M-ISITMA-DN20", 0, 0, 1000, 0), cizgi("M-ISITMA-DN20", 1000, 0, 2000, 1000)]
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)})
        self.assertIn("1 dirsek 45°", r)

    def test_pencere_ve_ince_ayar(self):
        v = [cizgi("M-ISITMA-DN25", 0, 0, 1000, 0), cizgi("M-ISITMA-DN25", 50000, 0, 51000, 0)]
        self.assertIn("toplam 1,0 m", self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v), "pencere": "-10,-10,2000,10"}))
        self.assertIn("toplam 2,0 m", self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)}))
        self.assertTrue(self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v), "pencere": "1,2,3"}).startswith("Yapılamadı"))
        self.assertIn("seçilen alanda", self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v), "pencere": "900000,0,900001,1"}))
        for kotu in ({"fire_yuzde": 99}, {"metin_mesafe_m": 0}, {"birlesme_toleransi_mm": 0}, {"cubuk_boyu_m": 50}):
            self.assertTrue(self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v), **kotu}).startswith("Yapılamadı"), kotu)

    def test_iki_boru_arasindaki_yazi_uyarilir(self):
        v = [cizgi("M-ISITMA", 0, 0, 4000, 0), cizgi("M-ISITMA", 0, 400, 4000, 400), yazi("Y", 2000, 200, "DN25")]
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)})
        self.assertIn("iki ayrı borunun arasında kaldı", r)

    def test_pencere_ondalik_virgul(self):
        v = [cizgi("M-ISITMA-DN25", 0, 0, 1000, 0)]
        self.assertIn("toplam 1,0 m", self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v), "pencere": "-0,5; -0,5; 2000,5; 10,5"}))

    def test_cubuk_hesabi(self):
        v = [cizgi("M-ISITMA-DN25", 0, 0, 13000, 0)]
        _, sf = self._xlsx(self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)}))
        self.assertIn("<v>3</v>", sf["xl/worksheets/sheet1.xml"])  # 13 m / 6 m -> 3 çubuk
        _, sf = self._xlsx(self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v), "cubuk_boyu_m": 4}))
        self.assertIn("<v>4</v>", sf["xl/worksheets/sheet1.xml"])

    def test_blok_niteliginden_cap_ve_boru_uzeri(self):
        v = [cizgi("M-ISITMA-DN25", 0, 0, 2000, 0)] + [blok("0", "POMPA", nitelik="DN40") + [(10, 1000), (20, 100)]]
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)})
        _, sf = self._xlsx(r)
        self.assertIn("POMPA", sf["xl/worksheets/sheet1.xml"])
        self.assertIn("DN40", sf["xl/worksheets/sheet1.xml"])

    def test_cizgi_olmadan(self):
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d([insert("0", "X", 0, 0)])})
        self.assertIn("boru olarak sınıflanan parça bulunamadı", r)

    def test_yazi_temizleme(self):
        y = self.m.yazi_temizle
        self.assertEqual(y("%%c25"), "Ø25")
        self.assertEqual(y("{\\fArial|b0;DN25}\\PGİDİŞ"), "DN25 GİDİŞ")
        self.assertEqual(self.m.cap_oku("101", "boru", kesin=True), "")
        self.assertEqual(self.m.cap_oku("101", "boru"), "101 mm")  # katman adında eski davranış
        self.assertEqual(self.m.cap_norm('3/4" (DN20)'), "DN20")

    def test_ag_t_bolme_ve_cap_yayma(self):
        ag = self.m.Ag(10.0, 1000.0)
        ag.ekle((0, 0), (1000, 0), "S", "DN50", "k")
        ag.ekle((500, 0), (500, 400), "S", "", "k")
        self.assertEqual(ag.t_bol(), 1)
        self.assertEqual(len(ag.seg), 3)
        self.m.cap_yay(ag)
        self.assertEqual(sorted(s["cap"] for s in ag.seg), ["", "DN50", "DN50"])  # branşman ana hattın çapını almaz
        f, serbest = self.m.fitting_cikar(ag)
        self.assertEqual(serbest, 3)
        self.assertEqual(sum(f.values()), 1)

    def test_xlsx_ozel_karakter_ve_dogrulama(self):
        yol = self.tp / "x.xlsx"
        self.m.xlsx_yaz(yol, [{"ad": "A/B*?", "basliklar": ["Ad", "Tutar"], "satirlar": [["<&>\"'ğüş", 1.5], ["=", 2], [3, "=B{r}*2"]]}])
        self.assertTrue(self.m.xlsx_dogrula(yol, 3))
        self.assertFalse(self.m.xlsx_dogrula(yol, 4))
        self.assertFalse(self.m.xlsx_dogrula(self.tp / "yok.xlsx", 1))

    @unittest.skipUnless(__import__("shutil").which("soffice"), "LibreOffice yok")
    def test_excel_gercekten_acilir(self):
        import subprocess

        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(oda())})
        yol, _ = self._xlsx(r)
        cikis = self.tp / "csv"
        s = subprocess.run(["soffice", "--headless", "--convert-to", "csv", "--outdir", str(cikis), str(yol)], capture_output=True, timeout=120)
        csv_ = cikis / (yol.stem + ".csv")
        self.assertTrue(csv_.exists(), s.stderr[-300:])
        ic = csv_.read_text("utf-8")
        self.assertIn("Isıtma borusu,Boru,DN50,5,m", ic)
        self.assertIn("Te (redüksiyonlu) (tahmini)", ic)


def dikdortgen(katman, x0, y0, x1, y1):
    return poli(katman, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)], kapali=True)


def iki_plan(cerceveli=True):
    """İki plan (mm): A x 0-30 m, B x 42-72 m. Pis su borusu A'da, temiz su B'de. A'nın başlığı iki plan arasındaki boşlukta, B'ye daha yakın."""
    v = []
    for x0 in (0, 42000):
        v += [dikdortgen("MIMARI", x0, 0, x0 + 30000, 20000)]
    v += [cizgi("M-PISSU", 2000, 2000, 20000, 2000), cizgi("M-TEMIZ SU", 44000, 2000, 60000, 2000)]
    v += [yazi("YAZI", 39000, -500, "ZEMİN KAT PLANI - ÖLÇEK : 1/50"), yazi("YAZI", 79000, -500, "1. KAT PLANI - ÖLÇEK : 1/50"),
          yazi("YAZI", 100, 100, "PLAN PROJE VE YATIRIM MÜDÜRLÜĞÜ")]
    if cerceveli:
        v += [dikdortgen("hanne_antet2", -1000, -1000, 40000, 22000), dikdortgen("hanne_antet2", 40000, -1000, 80000, 22000)]
    return v


class ProjeListesiTesti(MalzemeListesiTesti):
    def _zip(self, adlar):
        import zipfile
        z = self.tp / "proje.zip"
        with zipfile.ZipFile(z, "w") as zf:
            for ad in adlar:
                zf.writestr(ad, dxf(oda(), 4) if ad.endswith(".dxf") else "x")
            zf.writestr("../kacis.dxf", dxf(oda(), 4))
        return str(z)

    def test_zip_birlestirir_ve_dwg_atlar(self):
        r = self.m.run({"islem": "proje_listesi", "dosya_yolu": self._zip(["a.dxf", "b.dxf", "c.dwg"])})
        self.assertIn("2 DXF birleştirildi", r)
        self.assertIn("c.dwg", r)
        yol = r.split("Birleşik Excel: ")[1].split(" Dosya başına")[0].rstrip(".")
        self.assertTrue(Path(yol).is_file())
        self.assertFalse(list(self.m.CIKTI.glob("_proje-*")))  # geçici klasör silindi
        self.assertFalse((self.tp / "kacis.dxf").exists())

    def test_miktar_iki_dosyanin_toplami(self):
        r1 = self.m.run({"islem": "malzeme_listesi", "kaynak": "dxf", "dosya_yolu": self._d(oda())})
        tek = float(self.m._SON["toplam_m"])
        r = self.m.run({"islem": "proje_listesi", "dosya_yolu": self._zip(["a.dxf", "b.dxf"])})
        self.assertIn(self.m._fm(tek * 2), r)

    def test_dwg_sahte_cevirici_ile(self):
        import os, stat, sys, zipfile
        dxf_metin = dxf(oda(), 4)
        cev = self.tp / "oda_sahte.py"
        cev.write_text(
            f"#!{sys.executable}\nimport sys, pathlib\ng, c = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])\n"
            f"for f in g.glob('*.dwg'): (c / (f.stem + '.dxf')).write_text({dxf_metin!r}, 'utf-8')\n", "utf-8")
        cev.chmod(cev.stat().st_mode | stat.S_IEXEC)
        z = self.tp / "d.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("kat1.dwg", "x")
            zf.writestr("kat2.dwg", "x")
        eski = os.environ.get("ODA_CONVERTER")
        os.environ["ODA_CONVERTER"] = str(cev)
        try:
            r = self.m.run({"islem": "proje_listesi", "dosya_yolu": str(z)})
        finally:
            os.environ.pop("ODA_CONVERTER", None)
            if eski:
                os.environ["ODA_CONVERTER"] = eski
        self.assertIn("2 DXF birleştirildi", r)

    def test_dwg_cevirici_yoksa_net_mesaj(self):
        import os, zipfile
        z = self.tp / "d.zip"
        with zipfile.ZipFile(z, "w") as zf:
            zf.writestr("kat1.dwg", "x")
        os.environ.pop("ODA_CONVERTER", None)
        if self.m._oda_bul():
            self.skipTest("ODA kurulu")
        r = self.m.run({"islem": "proje_listesi", "dosya_yolu": str(z)})
        self.assertIn("ODA File Converter", r)

    def test_rar_ve_bos_klasor(self):
        rar = self.tp / "x.rar"
        rar.write_bytes(b"Rar!")
        self.assertIn("Yapılamadı", self.m.run({"islem": "proje_listesi", "dosya_yolu": str(rar)}))
        bos = self.tp / "bos"
        bos.mkdir()
        self.assertIn("DXF bulunamadı", self.m.run({"islem": "proje_listesi", "dosya_yolu": str(bos)}))


class GercekProjeOgrenmeTesti(MalzemeListesiTesti):
    """araban toplu.dxf'ten öğrenilenler: etiket katmanı, VRF çifti, birim çelişkisi, kanal, Türkçe/İngilizce katman adları."""

    def test_katman_adlari(self):
        k = self.m.kurallari_yukle()
        ad = lambda n, o="uzunluk": (self.m.siniflandir(n, "", o, k) or {}).get("kalem")
        self.assertEqual(ad("xx Mm Mech SA-SE Water Potable-PPRC"), "Temiz su borusu")
        self.assertEqual(ad("xx Mm Mech SA-SE Water Hot-PPRC"), "Sıcak su borusu")
        self.assertEqual(ad("xx Mm Mech SA-SE Water Gray-PPRC"), "Gri su borusu")
        self.assertEqual(ad("xx Mm Mech SA-SE Water Waste"), "Pis su borusu")
        self.assertEqual(ad("xx Mm Mech SA-SE Vrf Bakır Boru"), "VRF bakır boru (sıvı+gaz)")
        self.assertEqual(ad("xx Mm Mech SA-SE Havalandima Ufleme kanalı-Galvaniz Ceilk 2"), "Havalandırma kanalı")
        self.assertEqual(ad("xx Mm Mech SA-SE Havalandırma Dagitici Menfez1"), "Menfez / difüzör (sembol çizgisi)")
        self.assertEqual(ad("xx Mm Mech SA-SE Sprink (pendant+upright)", "adet"), "Sprinkler başlığı")

    def test_etiketler(self):
        o = lambda t: self.m.cap_norm(self.m.cap_oku(self.m.yazi_temizle(t), "boru", kesin=True))
        self.assertEqual(o("S.S Ø25-1,5 yb"), "Ø25")
        self.assertEqual(o('1 1/4"-3 SPR'), "DN32")
        self.assertEqual(o("Ø100-10 SB"), "Ø100")
        self.assertEqual(o('8"'), "DN200")
        self.assertEqual(self.m.vrf_cift('156,7 kW-3/4"-1 5/8"'), '3/4"+1 5/8"')
        self.assertEqual(self.m.vrf_cift("Qs:7,1 Kw."), "")

    def test_etiket_ve_sembol_katmani_boru_degil(self):
        self.assertTrue(self.m.anotasyon_katmani("xx Mm Mech SA-SE Temiz Su Boru capi"))
        self.assertFalse(self.m.anotasyon_katmani("xx Mm Mech SA-SE Water Hot-PPRC"))

    def test_birim_celiskisi(self):
        # 1/50 ölçekli paftalar 5450 birim aralıkta: mm olamaz (kâğıt 11 cm), cm doğru (1,09 m)
        kay = [{"tur": "yazi", "katman": "0", "metin": "ZEMİN KAT PLANI ÖLÇEK: 1/50", "nokta": (x, 0.0)} for x in (0, 5450, 10900)]
        oner, _ = self.m.birim_kontrol(kay, 0.001)
        self.assertEqual(oner, 0.01)
        self.assertEqual(self.m.birim_kontrol(kay, 0.01)[0], None)

    def test_pafta_aralikli_alt_alta_projeler(self):
        def cerceve(x0, y0, x1, y1):
            return {"tur": "polyline", "katman": "0", "noktalar": [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], "uzunluk": 2 * (x1 - x0 + y1 - y0), "kapali": True}
        kay = []
        for i, sayfa in enumerate(("SIHHI TESISAT PROJESI", "ISITMA TESISATI PROJESI")):
            y = -i * 5000.0
            kay.append(cerceve(-1000, y - 4500, 11000, y))
            for j, kat in enumerate(("ZEMIN KAT PLANI", "1. KAT PLANI")):
                x = j * 5500.0
                kay.append(cerceve(x + 50, y - 4450, x + 5450, y - 50))
                kay.append({"tur": "yazi", "katman": "0", "metin": kat + " OLCEK: 1/50", "nokta": (x + 4000, y - 4000)})
            kay.append({"tur": "yazi", "katman": "Antet", "metin": sayfa, "nokta": (-500.0, y - 300)})
        b = self.m.bolgeleri_bul(kay, 0.01)
        self.assertEqual(len(b), 4)
        self.assertEqual({x["ad"].split(" / ")[0] for x in b}, {"SIHHI TESISAT PROJESI", "ISITMA TESISATI PROJESI"})

    def test_kanal_cift_cizgi_eksen(self):
        k = self.m.kurallari_yukle()
        kay = [{"tur": "cizgi", "katman": "Mech Ufleme kanal", "noktalar": [(0, 0), (1000, 0)], "uzunluk": 1000.0},
               {"tur": "cizgi", "katman": "Mech Ufleme kanal", "noktalar": [(0, 40), (1000, 40)], "uzunluk": 1000.0},
               {"tur": "yazi", "katman": "Y", "metin": "40x20", "nokta": (500.0, 20.0)}]
        r = self.m.kanal_cikar(kay, k, 0.01, 3.0)
        (sistem, ebat), g = next(iter(r.items()))
        self.assertEqual((sistem, ebat), ("Üfleme kanalı", "40x20"))
        self.assertAlmostEqual(g["kenar_m"] / 2, 10.0)

    def test_ayni_kat_tekrar_blok_bir_kez(self):
        hedef = [{"ad": "SIHHI / ZEMIN", "pencere": (0, 0, 100, 100)}, {"ad": "YANGIN / ZEMIN", "pencere": (200, 0, 300, 100)}]
        kay = [{"tur": "blok", "katman": "Sprink", "blok": "S", "nokta": (10.0, 10.0)}, {"tur": "blok", "katman": "Sprink", "blok": "S", "nokta": (210.0, 10.0)}]
        yeni, n = self.m.blok_tekrar_ayikla(kay, hedef, 0.01)
        self.assertEqual((len(yeni), n), (1, 1))
        self.assertGreaterEqual(yeni[0]["nokta"][0], 200)  # sprinkler yangın paftasında kalır


class BolgeTesti(unittest.TestCase):
    def setUp(self):
        self.m = yukle()
        self.t = tempfile.TemporaryDirectory()
        self.tp = Path(self.t.name)
        self.m.CIKTI = self.tp / "metraj"
        self.m.KURAL_DOSYASI = self.tp / "kurallar.json"

    def tearDown(self):
        self.t.cleanup()

    def _d(self, v, ins=4):
        f = self.tp / "sayfa.dxf"
        f.write_text(dxf(v, ins), "utf-8")
        return str(f)

    def _kayit(self, v):
        return self.m.dxf_oku(dxf(v, 4))["kayitlar"]

    def test_cerceve_basligi_kendi_planina_baglar(self):
        b = self.m.bolgeleri_bul(self._kayit(iki_plan()), 0.001)
        adlar = {x["ad"]: x["pencere"][0] for x in b}
        self.assertEqual(set(adlar), {"ZEMİN KAT PLANI", "1. KAT PLANI"})
        self.assertLess(adlar["ZEMİN KAT PLANI"], adlar["1. KAT PLANI"])  # boşlukta B'ye yakın durmasına rağmen A'nın adı
        self.assertTrue(all(x["tur"] == "plan" for x in b))

    def test_cerceve_yoksa_belirsiz_baslik_yanlis_plana_baglanmaz(self):
        b = self.m.bolgeleri_bul(self._kayit(iki_plan(cerceveli=False)), 0.001)
        self.assertEqual(len(b), 2)
        ad = {x["pencere"][0] < 36000: x["ad"] for x in b}
        self.assertTrue(ad[True].startswith("Başlıksız"), ad)  # A'nın başlığı iki plan arasında: eşleşme belirsiz, yanlış ad verilmez
        self.assertEqual(ad[False], "1. KAT PLANI")  # B'nin başlığı açıkça B'nin yanında

    def test_kurum_adi_baslik_sayilmaz(self):
        self.assertEqual(self.m._baslik_turu("PLAN PROJE VE YATIRIM İNŞAAT MÜDÜRLÜĞÜ"), "")
        self.assertEqual(self.m._baslik_turu("PLAN"), "")
        self.assertEqual(self.m._baslik_turu("KAT PLANLARI"), "")
        self.assertEqual(self.m._baslik_turu("BODRUM KAT PLANI - ÖLÇEK : 1/50"), "plan")
        self.assertEqual(self.m._baslik_turu("SIHHİ TESİSAT KOLON ŞEMASI"), "kolon")
        self.assertEqual(self.m._baslik_turu("LAVABO DETAYI 1/20"), "detay")

    def test_bolgeler_islemi(self):
        r = self.m.run({"islem": "bolgeler", "dosya_yolu": self._d(iki_plan())})
        self.assertIn("2 bölge", r)
        self.assertIn("ZEMİN KAT PLANI [plan]", r)
        self.assertTrue(self.m.run({"islem": "bolgeler", "dosya_yolu": self._d(iki_plan(), ins=0)}).startswith("Yapılamadı"))

    def test_bolge_secimi_ve_kat_dokumu(self):
        d = self._d(iki_plan())
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": d, "bolge": "zemin"})
        self.assertIn("Pis su borusu", r)
        self.assertNotIn("Temiz su", r)
        self.assertIn("toplam 18,0 m", r)
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": d, "bolge": "planlar"})
        self.assertIn("toplam 34,0 m", r)
        import re
        import zipfile

        yol = Path(re.search(r"Excel: (\S+\.xlsx)", r).group(1))
        with zipfile.ZipFile(yol) as z:
            wb = z.read("xl/workbook.xml").decode("utf-8")
            kat = z.read("xl/worksheets/sheet5.xml").decode("utf-8")
        self.assertIn("Bölgelere göre boru", wb)
        self.assertIn("ZEMİN KAT PLANI", kat)
        self.assertIn("1. KAT PLANI", kat)
        self.assertIn("<v>18</v>", kat.replace(".0<", "<"))  # pis su A'da 18 m

    def test_bolge_verilmezse_uyarir(self):
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(iki_plan())})
        self.assertIn("2 ayrı bölge", r)
        self.assertIn("BİRLİKTE sayıldı", r)
        self.assertIn("toplam 34,0 m", r)

    def test_bolge_adi_yanlissa_listeler(self):
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(iki_plan()), "bolge": "çatı"})
        self.assertTrue(r.startswith("Yapılamadı"))
        self.assertIn("ZEMİN KAT PLANI", r)

    def test_tek_plan_icin_uyari_yok(self):
        v = [dikdortgen("MIMARI", 0, 0, 30000, 20000), cizgi("M-PISSU-DN100", 2000, 2000, 20000, 2000)]
        self.assertNotIn("ayrı bölge", self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)}))

    def test_varsayilan_cap(self):
        v = [cizgi("M-SICAK SU", 0, 0, 10000, 0), cizgi("M-TEMIZ SU", 0, 1000, 5000, 1000)]
        d = self._d(v)
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": d})
        self.assertIn("çap belirtilmemiş", r)
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": d, "varsayilan_cap": "sıcak=DN20; temiz=DN25"})
        self.assertIn("Sıcak su borusu DN20: 10,0 m", r)
        self.assertIn("Temiz su borusu DN25: 5,0 m", r)
        self.assertNotIn("belirtilmemiş m", r)
        import re
        import zipfile

        yol = Path(re.search(r"Excel: (\S+\.xlsx)", r).group(1))
        with zipfile.ZipFile(yol) as z:
            self.assertIn("VARSAYILAN kabul edildi", z.read("xl/worksheets/sheet1.xml").decode("utf-8"))

    def test_yazi_sistem_ipucu(self):
        v = [cizgi("M-TEMIZ SU", 0, 0, 5000, 0), cizgi("M-PISSU", 0, 600, 5000, 600), yazi("Y", 2500, 300, "PVC BORU _ Ø100")]
        r = self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)})
        self.assertIn("Pis su borusu Ø100: 5,0 m", r)  # PVC yazısı pis suya gider
        self.assertNotIn("Temiz su borusu Ø100", r)
        self.assertEqual(self.m.yazi_sistemi("0", "PVC BORU _ Ø70", self.m.kurallari_yukle()), "Pis su borusu")
        self.assertEqual(self.m.yazi_sistemi("t-pissu", "Ø100", self.m.kurallari_yukle()), "Pis su borusu")
        self.assertEqual(self.m.yazi_sistemi("0", "Ø20", self.m.kurallari_yukle()), "")

    def test_supheli_cap_isaretlenir(self):
        self.assertTrue(self.m._supheli("Temiz su borusu", "Ø200"))
        self.assertTrue(self.m._supheli("Pis su borusu", "Ø32"))
        self.assertFalse(self.m._supheli("Pis su borusu", "Ø100"))
        self.assertFalse(self.m._supheli("Temiz su borusu", "çap belirtilmemiş"))
        v = [cizgi("M-TEMIZ SU-DN150", 0, 0, 5000, 0)]
        self.assertIn("Şüpheli çaplar", self.m.run({"islem": "malzeme_listesi", "dosya_yolu": self._d(v)}))

    def test_gercek_katman_takma_adlari(self):
        kr = self.m.kurallari_yukle()
        s = lambda k: (self.m.siniflandir(k, "", "uzunluk", kr) or {}).get("kalem")  # noqa: E731
        self.assertEqual(s("t-sicak"), "Sıcak su borusu")
        self.assertEqual(s("SOĞUKSU"), "Temiz su borusu")
        self.assertEqual(s("TEMIZ"), "Temiz su borusu")
        self.assertEqual(s("t-pissu"), "Pis su borusu")
        self.assertEqual(s("TS.PPRC-GALVANİZ SOĞUK SU BORUSU"), "Temiz su borusu")
        self.assertEqual(s("boru"), "Boru (sistemi belirsiz)")
        for yok in ("mimari_altlık", "TEFRIS", "ST1", "hanne_antet2", "SICAKLIK"):
            self.assertIsNone(s(yok), yok)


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
            self.PickfirstSelectionSet = SahteAutoCadTesti.Ms([])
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

    def test_secili_alan_kullanilir_ve_yazi_blok_okunur(self):
        V = self.V
        tum = [V("AcDbLine", "M-ISITMA", Length=50000.0, StartPoint=(0, 0, 0), EndPoint=(50000, 0, 0))]
        secili = [
            V("AcDbLine", "M-ISITMA", Length=4000.0, StartPoint=(0, 0, 0), EndPoint=(4000, 0, 0)),
            V("AcDbText", "YAZI", TextString="%%c32", InsertionPoint=(1000.0, 200.0, 0.0)),
            V("AcDbBlockReference", "0", EffectiveName="VANA", HasAttributes=False, InsertionPoint=(2000.0, 0.0, 0.0)),
        ]
        yama, doc = self._kur(tum)
        doc.PickfirstSelectionSet = self.Ms(secili)
        with yama, mock.patch.object(self.m.sys, "platform", "win32"):
            r = self.m.run({"islem": "malzeme_listesi", "kaynak": "autocad"})
            tam = self.m.run({"islem": "malzeme_listesi", "kaynak": "autocad", "secim_kullan": False})
        self.assertIn("toplam 4,0 m", r)
        self.assertIn("Ø32: 4,0 m", r)
        self.assertIn("1 blok", r)
        self.assertIn("toplam 50,0 m", tam)  # seçim kullanma denince tüm çizim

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
