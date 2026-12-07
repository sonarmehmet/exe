"""Metraj ve teklif (jarvis/dxf.py + jarvis/takeoff.py): DXF okuma, uzunluk/bulge, blok sayımı, kolon şeması sezgisi, Excel çıktıları, teklif.
Çalıştırma (proje kökünden):  python -m unittest discover -s tests -v
"""

import json
import math
import random
import sys
import tempfile
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import computer, dxf, office, paths, takeoff  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def pair(c, v):
    return f"{c}\n{v}\n"


def ent(t, layer, *pairs):
    return pair(0, t) + pair(8, layer) + "".join(pair(c, v) for c, v in pairs)


def make_dxf(units=4, extra="") -> str:
    random.seed(1)
    out = pair(0, "SECTION") + pair(2, "HEADER") + pair(9, "$INSUNITS") + pair(70, units) + pair(0, "ENDSEC")
    out += pair(0, "SECTION") + pair(2, "BLOCKS") + pair(0, "BLOCK") + pair(8, "0") + pair(2, "SPR") + ent("LINE", "0", (10, 0), (20, 0), (11, 999), (21, 999)) + pair(0, "ENDBLK") + pair(0, "ENDSEC")
    out += pair(0, "SECTION") + pair(2, "ENTITIES")
    out += ent("LINE", "Mech Fire Pipe", (10, 0), (20, 0), (11, 3000), (21, 4000))  # 5000
    out += ent("LWPOLYLINE", "Mech Fire Pipe", (90, 3), (70, 0), (10, 0), (20, 0), (10, 1000), (20, 0), (42, 1), (10, 1000), (20, 2000))  # 1000 + yarım daire r=1000
    out += ent("ARC", "Mech Fire Pipe", (40, 1000), (50, 0), (51, 90))  # çeyrek daire
    out += pair(0, "POLYLINE") + pair(8, "Mech Old") + pair(70, 0) + "".join(pair(0, "VERTEX") + pair(8, "Mech Old") + pair(10, x) + pair(20, y) for x, y in [(0, 0), (1000, 0), (1000, 1000)]) + pair(0, "SEQEND")
    for i in range(100):
        out += ent("INSERT", "Mech Sprink", (2, "Sprink Upright" if i % 2 else "Sprink Pendant"), (10, random.uniform(0, 50000)), (20, random.uniform(0, 30000)))
    for i in range(12):  # kolon şeması: küçük kutuda sıkışık
        out += ent("INSERT", "Mech Vana", (2, f"Vana {i % 2 + 1}"), (10, 70000 + random.uniform(0, 300)), (20, 5000 + random.uniform(0, 600)))
    for i in range(8):
        out += ent("INSERT", "Mech Vana", (2, "Vana1"), (10, random.uniform(0, 50000)), (20, random.uniform(0, 30000)))
    out += ent("INSERT", "Mech Arr", (2, "Armatur"), (10, 0), (20, 0), (70, 3), (71, 2))
    out += ent("TEXT", "Equip List", (10, 0), (20, -5000), (40, 100), (1, "CİHAZ LİSTESİ"))
    out += ent("TEXT", "Equip List", (10, 0), (20, -5300), (40, 100), (1, "Sprinkler Upright"))
    out += ent("TEXT", "Equip List", (10, 4000), (20, -5300), (40, 100), (1, "342 adet"))
    out += ent("MTEXT", "Equip List", (10, 0), (20, -5600), (40, 100), (1, "{\\fArial|b1;Pendant}\\Pikinci satır %%c50"))
    out += ent("LINE", "Mech Paper", (10, 0), (20, 0), (11, 100), (21, 0), (67, 1))
    out += extra
    return out + pair(0, "ENDSEC") + pair(0, "EOF")


class Temel(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.home = self.dir / "home"
        (self.home / "Documents").mkdir(parents=True)
        self.data = self.dir / "data"
        self.data.mkdir()
        for target, name, value in ((Path, "home", classmethod(lambda cls: self.home)), (paths, "DATA_DIR", self.data)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch("jarvis.cards._open_path")
        self.opened = p.start()
        self.addCleanup(p.stop)
        self.ctx = types.SimpleNamespace(show_files=lambda p, m: None)
        p = mock.patch.object(computer, "search_roots", lambda: [self.dir])
        p.start()
        self.addCleanup(p.stop)

    def write(self, name: str, text: str | bytes, enc="utf-8") -> Path:
        p = self.dir / name
        p.write_bytes(text if isinstance(text, bytes) else text.encode(enc))
        return p


class OkumaTesti(Temel):
    def test_uzunluklar_elle_hesapla_ayni(self):
        r = dxf.analyze(self.write("a.dxf", make_dxf()))
        pipe = r["layers"]["Mech Fire Pipe"]
        expect = 5000 + 1000 + math.pi * 1000 + math.pi * 1000 / 2  # çizgi + düz parça + yarım daire (bulge=1) + çeyrek yay
        self.assertAlmostEqual(pipe["length"], expect, places=3)
        self.assertAlmostEqual(pipe["length_m"], expect / 1000, places=6)
        self.assertEqual(pipe["lines"], 3)
        self.assertAlmostEqual(r["layers"]["Mech Old"]["length"], 2000.0)  # eski POLYLINE+VERTEX
        self.assertEqual(r["unit"], "mm")
        self.assertFalse(r["unit_assumed"])

    def test_blok_sayimi_dizi_kagit_uzayi_blok_tanimi(self):
        r = dxf.analyze(self.write("a.dxf", make_dxf()))
        counts = {(b["block"], b["layer"]): b["count"] for b in r["blocks"]}
        self.assertEqual(counts[("Sprink Upright", "Mech Sprink")], 50)
        self.assertEqual(counts[("Sprink Pendant", "Mech Sprink")], 50)
        self.assertEqual(counts[("Armatur", "Mech Arr")], 6)  # 3 x 2 dizi
        self.assertEqual(r["skipped"]["paperspace"], 1)
        self.assertNotIn("Mech Paper", r["layers"])
        self.assertNotIn("SPR", {b["block"] for b in r["blocks"]})  # blok tanımının kendisi sayılmaz
        self.assertNotIn("0", r["layers"])  # blok tanımı içindeki çizgi sayılmaz

    def test_kolon_semasi_sikisik_kume(self):
        r = dxf.analyze(self.write("a.dxf", make_dxf()))
        vana = [b for b in r["blocks"] if b["layer"] == "Mech Vana"]
        self.assertEqual(sum(b["count"] for b in vana), 20)
        self.assertTrue(all(b["group_tight"] == 12 and b["group_spread"] == 8 for b in vana))  # Vana1 / Vana 1 / Vana 2 aynı grup
        spr = [b for b in r["blocks"] if b["layer"] == "Mech Sprink"]
        self.assertTrue(all(b["group_tight"] == 0 for b in spr))  # kat planına dağılmış: şüphe yok

    def test_yazilar_ve_tablo_satirlari(self):
        r = dxf.analyze(self.write("a.dxf", make_dxf()))
        rows = [t for _, t in dxf_rows(r)]
        self.assertEqual(rows[0], "CİHAZ LİSTESİ")
        self.assertEqual(rows[1], "Sprinkler Upright | 342 adet")  # aynı satırdakiler soldan sağa birleşir
        self.assertEqual(rows[2], "Pendant ikinci satır Ø50")  # MTEXT biçim kodları temizlendi

    def test_birim(self):
        self.assertEqual(dxf.analyze(self.write("a.dxf", make_dxf(units=6)))["unit"], "m")
        r = dxf.analyze(self.write("b.dxf", make_dxf(units=0)))
        self.assertTrue(r["unit_assumed"])  # bilinmiyorsa mm varsayılır ve belirtilir
        r = dxf.analyze(self.write("c.dxf", make_dxf(units=4)), unit="cm")
        self.assertAlmostEqual(r["layers"]["Mech Fire Pipe"]["length_m"], r["layers"]["Mech Fire Pipe"]["length"] / 100)
        with self.assertRaises(dxf.DxfError):
            dxf.analyze(self.write("d.dxf", make_dxf()), unit="parsek")

    def test_turkce_kodsayfasi(self):
        text = make_dxf().replace("CİHAZ LİSTESİ", "ÇELİK BORU ŞÖĞÜ").replace("0\nSECTION\n2\nHEADER\n", "0\nSECTION\n2\nHEADER\n9\n$DWGCODEPAGE\n3\nANSI_1254\n", 1)
        r = dxf.analyze(self.write("tr.dxf", text, enc="cp1254"))
        self.assertIn("ÇELİK BORU ŞÖĞÜ", [t[1] for t in r["texts"]])

    def test_ikili_dwg_ve_cop(self):
        with self.assertRaises(dxf.DxfError) as c:
            dxf.analyze(self.write("b.dxf", b"AutoCAD Binary DXF\r\n\x1a\x00"))
        self.assertIn("ikili", str(c.exception))
        with self.assertRaises(dxf.DxfError) as c:
            dxf.analyze(self.write("x.dxf", b"AC1032\x00\x00"))
        self.assertIn("DWG", str(c.exception))
        with self.assertRaises(dxf.DxfError):
            dxf.analyze(self.write("junk.dxf", "bu bir metin dosyasıdır\n" * 20))

    def test_bozuk_degerler_cokertmez(self):
        extra = ent("LINE", "L", (10, "abc"), (20, ""), (11, 1), (21, 1)) + ent("LWPOLYLINE", "L", (10, 1)) + ent("ARC", "L") + ent("INSERT", "L", (2, "X"), (70, "zz"))
        r = dxf.analyze(self.write("bad.dxf", make_dxf(extra=extra)))
        self.assertIn("L", r["layers"])

    def test_yardimcilar(self):
        self.assertAlmostEqual(dxf.bulge_length(0, 0, 2, 0, 1), math.pi)  # yarım daire, çap 2
        self.assertAlmostEqual(dxf.bulge_length(0, 0, 2, 0, -1), math.pi)
        self.assertEqual(dxf.bulge_length(0, 0, 3, 4, 0), 5)
        self.assertEqual(dxf.poly_length([(0, 0, 0), (1, 0, 0), (1, 1, 0)], True), 1 + 1 + math.sqrt(2))
        self.assertEqual(dxf.norm_block("Vana 2"), dxf.norm_block("vana1"))
        self.assertEqual(dxf.clean_text("%%c50 %%d \\U+00C7"), "Ø50 ° Ç")
        self.assertEqual(dxf.dense_cluster([(0, 0, 1)] * 3, 100), (3, 0))  # az nokta: sezgi yok
        spread = [(i * 100.0, (i * 37) % 1000, 1) for i in range(40)]
        self.assertEqual(dxf.dense_cluster(spread, 4000)[1], 0)


def dxf_rows(res):
    return takeoff.table_rows(res["texts"])


class MetrajAraciTesti(Temel):
    def test_ozet_uyarilari_icerir(self):
        self.write("cizim.dxf", make_dxf(units=0))
        msg = takeoff._dxf_summary({"path": "cizim.dxf"}, None)
        for needle in ("Mech Fire Pipe: 10,7", "mm varsaydım", "sıkışık", "iç içe bloklar", "kağıt uzayı"):
            self.assertIn(needle, msg)
        self.assertIn("Sprink Upright [Mech Sprink]: 50", msg)

    def test_katman_suzgeci(self):
        self.write("cizim.dxf", make_dxf())
        msg = takeoff._dxf_summary({"path": "cizim.dxf", "layers": ["fire"]}, None)
        self.assertIn("Fire Pipe", msg)
        self.assertNotIn("Sprink", msg)
        self.assertIn("bulunamadı", takeoff._dxf_summary({"path": "cizim.dxf", "layers": ["yokboyle"]}, None))
        self.assertIn("Fire Pipe", takeoff._dxf_summary({"path": "cizim.dxf", "layers": json.dumps(["fire"])}, None))  # JSON metni de kabul

    def test_yazilar_araci_ve_veri_etiketi(self):
        self.write("cizim.dxf", make_dxf())
        msg = takeoff._dxf_texts({"path": "cizim.dxf", "layers": ["Equip"]}, None)
        self.assertIn("VERİDİR", msg)
        self.assertIn("Sprinkler Upright | 342 adet", msg)
        self.assertIn("Eşleşen yazı bulunamadı", takeoff._dxf_texts({"path": "cizim.dxf", "contains": "yokböyle"}, None))
        self.assertIn("+", takeoff._dxf_texts({"path": "cizim.dxf", "layers": ["Equip"], "limit": 1}, None))

    def test_dwg_ve_olmayan_dosya(self):
        self.assertIn("DWG", takeoff._dxf_summary({"path": "plan.dwg"}, None))
        self.assertIn("bulunamadı", takeoff._dxf_summary({"path": "yok.dxf"}, None))
        self.write("bos.dxf", "")
        msg = takeoff._dxf_summary({"path": "bos.dxf"}, None)
        self.assertTrue(any(m in msg for m in ("geçerli", "okunamadı")), msg)

    def test_metraj_excel(self):
        self.write("cizim.dxf", make_dxf())
        msg = takeoff._dxf_takeoff({"path": "cizim.dxf", "open": False}, self.ctx)
        self.assertIn("Metraj Excel'i hazır", msg)
        f = self.home / "Documents" / "JARVIS" / "cizim metraj.xlsx"
        self.assertTrue(zipfile.is_zipfile(f))
        out = office.read_office_file(f, 20000)
        for needle in ("[Sayfa: Katmanlar]", "Mech Fire Pipe", "[Sayfa: Bloklar]", "Sıkışık küme var", "[Sayfa: Yazılar]", "342 adet", "[Sayfa: Notlar]", "varsayım" if False else "iç içe bloklar"):
            self.assertIn(needle, out)
        # ikinci çalıştırma üstüne yazmaz
        takeoff._dxf_takeoff({"path": "cizim.dxf", "open": False}, self.ctx)
        self.assertEqual(len(list((self.home / "Documents" / "JARVIS").glob("*.xlsx"))), 2)

    def test_metraj_bos_katman(self):
        self.write("cizim.dxf", make_dxf())
        self.assertIn("tamamlanamadı" if False else "oluşturulamadı", takeoff._dxf_takeoff({"path": "cizim.dxf", "layers": ["yok"]}, self.ctx))


class TeklifTesti(Temel):
    def test_sayi_cozumleme(self):
        n = takeoff._num
        self.assertEqual((n("1.250,75"), n("1,250.75"), n("3,5"), n(" 12 "), n(7), n("")), (1250.75, 1250.75, 3.5, 12.0, 7.0, None))
        self.assertIsNone(n("abc"))
        self.assertIsNone(n(True))
        self.assertIsNone(n(float("nan")))

    def test_teklif_formuller_ve_fiyatsiz_kalem(self):
        items = [{"desc": "DN50 çelik boru", "unit": "m", "qty": 120, "price": 185.5}, {"desc": "Küresel vana DN50", "unit": "adet", "qty": 7}, {"desc": "", "qty": 1}, "x"]
        msg = takeoff._create_quote({"title": "Sprinkler Teklifi", "customer": "ABC İnşaat", "items": items, "open": False}, self.ctx)
        self.assertIn("Teklif Excel'i hazır", msg)
        self.assertIn("Küresel vana DN50", msg)  # fiyatsız kalem bildirildi
        self.assertIn("uydurmadım", msg)
        f = next((self.home / "Documents" / "JARVIS").glob("*.xlsx"))
        sheet = zipfile.ZipFile(f).read("xl/worksheets/sheet1.xml").decode()
        for needle in ("<f>IF(OR(D2=&quot;&quot;,E2=&quot;&quot;),&quot;&quot;,D2*E2)</f>", "<f>SUM(F2:F3)</f>", "<f>F4*20.0/100</f>", "<f>F4+F5</f>"):
            self.assertIn(needle, sheet)
        out = office.read_office_file(f, 5000)
        self.assertIn("Fiyatı girilmeyen kalemler", out)
        self.assertIn("ABC İnşaat", out)

    def test_hesap_degerleri_dogru_libreoffice(self):
        import shutil, subprocess

        if not shutil.which("soffice"):
            self.skipTest("LibreOffice yok")
        items = [{"desc": "Boru", "unit": "m", "qty": 100, "price": 10}, {"desc": "Vana", "unit": "adet", "qty": 2, "price": 250}]
        takeoff._create_quote({"items": items, "vat_rate": 10, "filename": "q", "open": False}, self.ctx)
        f = self.home / "Documents" / "JARVIS" / "q.xlsx"
        out = self.dir / "csv"
        subprocess.run(["soffice", "--headless", "--convert-to", "csv", "--outdir", str(out), str(f)], capture_output=True, timeout=180)
        csv = (out / "q.csv").read_text("utf-8")
        self.assertIn("Ara Toplam", csv)
        self.assertIn("1500", csv.replace(",", "").replace(".00", ""))  # 1000 + 500
        self.assertIn("150", csv)  # KDV %10
        self.assertIn("1650", csv.replace(",", "").replace(".00", ""))

    def test_fiyat_listesi_kaydi_ve_kullanimi(self):
        self.assertIn("2 kalemin", takeoff._price_update({"items": [{"name": "DN50 çelik boru", "unit": "m", "price": 185}, {"name": "Kelebek vana DN100", "unit": "adet", "price": "1.250,50"}, {"name": "kötü", "price": "yok"}]}, None))
        saved = json.loads((self.data / "fiyat_listesi.json").read_text("utf-8"))
        self.assertEqual(saved["dn50 çelik boru"]["price"], 185.0)
        self.assertEqual(saved["kelebek vana dn100"]["price"], 1250.5)
        self.assertNotIn("kötü", saved)
        msg = takeoff._create_quote({"items": [{"desc": "DN50 Çelik Boru", "qty": 10}, {"desc": "Bilinmeyen kalem", "qty": 1}], "open": False}, self.ctx)
        self.assertIn("1 kalemin fiyatı kayıtlı fiyat listesinden", msg)
        self.assertIn("Bilinmeyen kalem", msg)

    def test_belirsiz_eslesmede_tahmin_yok(self):
        prices = {"dn50 boru": {"price": 1.0, "unit": "m"}, "dn50 boru galvaniz": {"price": 2.0, "unit": "m"}}
        self.assertIsNone(takeoff.find_price(prices, "dn50"))  # iki aday: seçmez
        self.assertEqual(takeoff.find_price(prices, "DN50 boru")["price"], 1.0)  # tam eşleşme önceliklidir
        self.assertEqual(takeoff.find_price({"dn50 boru": {"price": 1.0}}, "dn50")["price"], 1.0)  # tek aday

    def test_hata_cumleleri(self):
        for args in ({}, {"items": []}, {"items": [{"qty": 1}]}, {"items": [{"desc": "a"}], "vat_rate": 150}):
            msg = takeoff._create_quote(args, self.ctx).lower()
            self.assertTrue(any(m in msg for m in ("bulunamadı", "geçersiz", "oluşturulamadı")), msg)
            self.assertNotIn("hazır", msg)
        self.assertIn("bulunamadı", takeoff._price_update({}, None))
        self.assertIn("güncellenemedi", takeoff._price_update({"items": [{"name": "a", "price": -5}]}, None))


class KayitTesti(unittest.TestCase):
    def test_semalar_ve_kayit(self):
        self.assertEqual(sorted(takeoff.SCHEMAS), ["create_quote", "dxf_summary", "dxf_takeoff", "dxf_texts", "price_list_update"])
        for name, spec in takeoff.SCHEMAS.items():
            self.assertEqual(spec["parameters"]["type"], "object", name)
            for req in spec["parameters"].get("required", []):
                self.assertIn(req, spec["parameters"]["properties"], f"{name}.{req}")
        added = []
        fake = types.SimpleNamespace(Tool=lambda **kw: types.SimpleNamespace(**kw))
        with mock.patch.dict(sys.modules, {"jarvis.tools": types.SimpleNamespace(), "jarvis.tools.registry": fake}):
            takeoff.register(types.SimpleNamespace(add=added.append))
        self.assertEqual(len(added), 5)

    def test_baglantilar(self):
        init = (ROOT / "jarvis/tools/__init__.py").read_text("utf-8")
        self.assertIn("_takeoff.register(registry)", init)
        base = (ROOT / "jarvis/prompts/base.md").read_text("utf-8")
        for name in takeoff.SCHEMAS:
            self.assertIn(name, base)
        self.assertIn("FİYAT UYDURMA", base)


if __name__ == "__main__":
    unittest.main()
