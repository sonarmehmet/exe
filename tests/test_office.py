"""Office araçları (jarvis/office.py): Word/Excel/PowerPoint üretimi, okuma, hücre yazma, yazı değiştirme, araç kayıtları.
Çalıştırma (proje kökünden):  python -m unittest discover -s tests -v
"""

import io
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import computer, office, paths  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def parts(data: bytes) -> dict[str, bytes]:
    z = zipfile.ZipFile(io.BytesIO(data))
    return {n: z.read(n) for n in z.namelist()}


def assert_wellformed(tc: unittest.TestCase, data: bytes):
    p = parts(data)
    tc.assertIn("[Content_Types].xml", p)
    for name, body in p.items():
        if name.endswith((".xml", ".rels")):
            try:
                ET.fromstring(body)
            except ET.ParseError as exc:
                tc.fail(f"{name}: {exc}")
    # her ilişki hedefi pakette olmalı
    for name, body in p.items():
        if not name.endswith(".rels"):
            continue
        base = Path(name).parent.parent
        for rel in ET.fromstring(body):
            tgt = rel.get("Target")
            full = (base / tgt).as_posix() if not tgt.startswith("/") else tgt.lstrip("/")
            full = str(Path(full)).replace("\\", "/")
            parts_norm = []
            for seg in full.split("/"):
                if seg == "..":
                    parts_norm.pop()
                elif seg not in ("", "."):
                    parts_norm.append(seg)
            tc.assertIn("/".join(parts_norm), p, f"{name} -> {tgt}")


class UretimTesti(unittest.TestCase):
    def test_word(self):
        data = office.build_docx("Başlık & <Test>", [
            {"type": "heading", "text": "Bölüm", "level": 1}, {"type": "paragraph", "text": "Merhaba **dünya**\nikinci"},
            {"type": "bullets", "items": ["a", "b"]}, {"type": "numbered", "items": ["x"]}, {"type": "numbered", "items": ["y"]},
            {"type": "table", "rows": [["A", "B"], ["x", 1.5], ["y", 1200]]}, "düz metin", {"type": "pagebreak"}, 5, None,
        ])
        assert_wellformed(self, data)
        doc = parts(data)["word/document.xml"].decode()
        self.assertIn("Başlık &amp; &lt;Test&gt;", doc)
        self.assertIn("<w:b/>", doc)
        self.assertEqual(parts(data)["word/numbering.xml"].decode().count("<w:num "), 3)  # madde + 2 numaralı (her biri 1'den)
        self.assertIn("1,50", doc)

    def test_excel(self):
        data = office.build_xlsx([{"name": "Teklif/1", "rows": [["Kalem", "Tutar"], ["Boru", 12.5], ["Vana", 7], ["Toplam", "=SUM(B2:B3)"], ["x" * 99, True]]}, {"name": "Teklif 1", "rows": [[1]]}])
        assert_wellformed(self, data)
        p = parts(data)
        wb = p["xl/workbook.xml"].decode()
        self.assertIn('name="Teklif 1"', wb)
        self.assertIn('name="Teklif 1-2"', wb)  # çakışan ad benzersizleşir
        sh = p["xl/worksheets/sheet1.xml"].decode()
        self.assertIn("<f>SUM(B2:B3)</f>", sh)
        self.assertIn('t="inlineStr"', sh)
        self.assertIn("fullCalcOnLoad", wb)
        self.assertIn("<autoFilter", sh)
        self.assertIn('state="frozen"', sh)
        widths = [float(w) for w in __import__("re").findall(r'width="([\d.]+)"', sh)]
        self.assertTrue(all(8 <= w <= 60 for w in widths))

    def test_excel_sinirlar_ve_bos(self):
        data = office.build_xlsx([{"name": "A", "rows": []}, {"name": "B", "rows": [[None, "", float("nan")]]}])
        assert_wellformed(self, data)
        big = office.build_xlsx([{"name": "A", "rows": [[1] * 100] * 3}])
        self.assertLessEqual(parts(big)["xl/worksheets/sheet1.xml"].decode().count("<c "), 3 * office.MAX_COLS)

    def test_powerpoint(self):
        data = office.build_pptx("Sunum", [
            {"title": "Özet", "bullets": ["bir **iki**", "üç"]}, {"title": "Tablo", "rows": [["A", "B"], ["x", 2.5]]},
            {"title": "Düz", "text": "satır 1\nsatır 2"}, {"title": "Çok", "bullets": [f"madde {i}" for i in range(14)]}, "slayt değil",
        ])
        assert_wellformed(self, data)
        p = parts(data)
        self.assertEqual(len([n for n in p if n.startswith("ppt/slides/slide")]), 5)  # kapak + 4 geçerli slayt
        self.assertIn("ctrTitle", p["ppt/slides/slide1.xml"].decode())
        self.assertIn("a:tbl", p["ppt/slides/slide3.xml"].decode())
        self.assertIn('sz="1400"', p["ppt/slides/slide5.xml"].decode())  # çok madde -> küçük yazı

    def test_powerpoint_baslik_yoksa_ilk_slayt_kapak(self):
        data = office.build_pptx("", [{"title": "Sadece kapak"}])
        self.assertIn("ctrTitle", parts(data)["ppt/slides/slide1.xml"].decode())

    def test_xml_gecersiz_karakterler(self):
        data = office.build_docx("a\x00b\x0cc", [{"type": "paragraph", "text": "x\x1fy"}])
        assert_wellformed(self, data)

    def test_sutun_harfleri(self):
        self.assertEqual([office.col_letter(i) for i in (0, 25, 26, 27, 701, 702)], ["A", "Z", "AA", "AB", "ZZ", "AAA"])
        self.assertEqual([office.col_index(c) for c in ("A", "Z", "AA", "ZZ", "AAA")], [0, 25, 26, 701, 702])


class OkumaTesti(unittest.TestCase):
    def read(self, data: bytes, ext: str) -> str:
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ("f" + ext)
            p.write_bytes(data)
            return office.read_office_file(p)

    def test_gidis_donus(self):
        w = self.read(office.build_docx("Rapor", [{"type": "paragraph", "text": "Merhaba **dünya** & ğ"}, {"type": "bullets", "items": ["madde"]}]), ".docx")
        self.assertIn("Rapor", w)
        self.assertIn("Merhaba dünya & ğ", w)
        self.assertIn("madde", w)
        x = self.read(office.build_xlsx([{"name": "S", "rows": [["a", "b"], ["x", 5], ["y", "=B2*2"]]}]), ".xlsx")
        for needle in ("[Sayfa: S]", "A=x", "B=5", "=B2*2"):
            self.assertIn(needle, x)
        p = self.read(office.build_pptx("K", [{"title": "T1", "bullets": ["m1", "m2"]}]), ".pptx")
        self.assertIn("[Slayt 2] T1 / m1 / m2", p)

    def test_paylasilan_dizgeler(self):
        sst = (
            office.XML + '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><si><t>Boru</t></si><si><r><t>Va</t></r><r><t>na</t></r></si></sst>'
        )
        data = office.build_xlsx([{"name": "S", "rows": [["x"]]}])
        p = parts(data)
        p["xl/sharedStrings.xml"] = sst.encode()
        p["xl/worksheets/sheet1.xml"] = p["xl/worksheets/sheet1.xml"].decode().replace(
            "<sheetData>", '<sheetData><row r="9"><c r="A9" t="s"><v>0</v></c><c r="B9" t="s"><v>1</v></c></row>', 1).encode()
        buf = office._zip(list(p.items()))
        out = self.read(buf, ".xlsx")
        self.assertIn("A=Boru", out)
        self.assertIn("B=Vana", out)  # biçimli (r/t) parçalar birleşir


class DuzenlemeTesti(unittest.TestCase):
    def setUp(self):
        self.raw = office.build_xlsx([{"name": "Teklif", "rows": [["Kalem", "Miktar", "Fiyat", "Tutar"], ["Boru", 12, 3.5, "=B2*C2"], ["Toplam", "", "", "=SUM(D2:D2)"]]}, {"name": "Diğer", "rows": [["x"]]}])

    def cells(self, data: bytes, sheet=1) -> str:
        return parts(data)[f"xl/worksheets/sheet{sheet}.xml"].decode()

    def test_hucre_yazma_sira_ve_stil(self):
        new, n, sh = office.xlsx_edit(self.raw, "", {"B2": 20, "F2": "son", "A3": "Genel toplam", "B7": 1, "D2": "=B2*C2*2"})
        assert_wellformed(self, new)
        self.assertEqual((n, sh), (5, "Teklif"))
        xml = self.cells(new)
        import re

        rows = [int(x) for x in re.findall(r'<row r="(\d+)"', xml)]
        self.assertEqual(rows, sorted(rows))
        row2 = re.search(r'<row r="2".*?</row>', xml, re.S).group(0)
        refs = re.findall(r'<c r="([A-Z]+)2"', row2)
        self.assertEqual(refs, sorted(refs, key=office.col_index))  # sütun sırası bozulmaz (Excel ister)
        self.assertIn("<v>20</v>", row2)
        self.assertIn("<f>B2*C2*2</f>", row2)
        self.assertNotIn("<dimension", xml)
        self.assertIn("fullCalcOnLoad", parts(new)["xl/workbook.xml"].decode())
        # üstüne yazılan hücrenin biçimi korunur (3 numaralı kalın biçim 'Toplam' satırındaki A3'te)
        self.assertRegex(re.search(r'<c r="A3"[^>]*>', xml).group(0), r's="3"')
        # öteki sayfa dokunulmadı
        self.assertEqual(parts(new)["xl/worksheets/sheet2.xml"], parts(self.raw)["xl/worksheets/sheet2.xml"])

    def test_sayfa_secimi(self):
        new, n, sh = office.xlsx_edit(self.raw, "diğer", {"B1": 5})
        self.assertEqual(sh, "Diğer")
        self.assertIn("<v>5</v>", self.cells(new, 2))
        with self.assertRaises(KeyError):
            office.xlsx_edit(self.raw, "Yok", {"A1": 1})

    def test_calcchain_kaldirilir(self):
        p = parts(self.raw)
        p["xl/calcChain.xml"] = b'<calcChain xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><c r="D2" i="1"/></calcChain>'
        p["[Content_Types].xml"] = p["[Content_Types].xml"].replace(b"</Types>", b'<Override PartName="/xl/calcChain.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.calcChain+xml"/></Types>')
        p["xl/_rels/workbook.xml.rels"] = p["xl/_rels/workbook.xml.rels"].replace(b"</Relationships>", b'<Relationship Id="rId99" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/calcChain" Target="calcChain.xml"/></Relationships>')
        new, _, _ = office.xlsx_edit(office._zip(list(p.items())), "", {"D2": 1})
        q = parts(new)
        self.assertNotIn("xl/calcChain.xml", q)
        self.assertNotIn(b"calcChain", q["[Content_Types].xml"])
        self.assertNotIn(b"calcChain", q["xl/_rels/workbook.xml.rels"])
        assert_wellformed(self, new)

    def test_eski_hesap_degerleri_silinir(self):
        p = parts(self.raw)
        sh = p["xl/worksheets/sheet1.xml"].decode().replace("<f>B2*C2</f></c>", "<f>B2*C2</f><v>42</v></c>")
        self.assertIn("<v>42</v>", sh)
        p["xl/worksheets/sheet1.xml"] = sh.encode()
        new, _, _ = office.xlsx_edit(office._zip(list(p.items())), "", {"A1": "x"})
        out = parts(new)["xl/worksheets/sheet1.xml"].decode()
        self.assertNotIn("<v>42</v>", out)
        self.assertIn("<f>B2*C2</f>", out)
        assert_wellformed(self, new)

    def test_calcpr_var_olan(self):
        wb = '<workbook><sheets/><calcPr calcId="1"/></workbook>'
        self.assertEqual(office._set_calc_on_load(wb).count("fullCalcOnLoad"), 1)
        self.assertIn('fullCalcOnLoad="1"', office._set_calc_on_load("<workbook><sheets/></workbook>"))

    def test_yazi_degistirme(self):
        d = office.build_docx("Rapor 2025", [{"type": "paragraph", "text": "Yıl **2025** sonu 2025"}])
        out, n, _ = office.office_replace_bytes(d, ".docx", "2025", "2026", True)
        self.assertEqual(n, 3)
        assert_wellformed(self, out)
        out, n, _ = office.office_replace_bytes(d, ".docx", "2025", "2026", False)
        self.assertEqual(n, 1)
        p = office.build_pptx("Sunum 2025", [{"title": "Plan 2025", "bullets": ["2025 hedefi", "başka"]}])
        out, n, _ = office.office_replace_bytes(p, ".pptx", "2025", "2026", True)
        self.assertEqual(n, 3)
        assert_wellformed(self, out)
        out, n, _ = office.office_replace_bytes(self.raw, ".xlsx", "boru", "Pipe", True)
        self.assertEqual(n, 1)
        self.assertIn("Pipe", self.cells(out))
        out, n, _ = office.office_replace_bytes(self.raw, ".xlsx", "yok böyle", "x", True)
        self.assertEqual(n, 0)

    def test_ozel_karakter_degistirme(self):
        d = office.build_docx("", [{"type": "paragraph", "text": "A & B"}])
        out, n, _ = office.office_replace_bytes(d, ".docx", "A & B", "<C> & D", True)
        self.assertEqual(n, 1)
        assert_wellformed(self, out)


class AracTesti(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name) / "home"
        (self.home / "Documents").mkdir(parents=True)
        self.data = Path(self.tmp.name) / "data"
        self.data.mkdir()
        for target, name, value in (
            (Path, "home", classmethod(lambda cls: self.home)),
            (paths, "DATA_DIR", self.data),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.shown = []
        self.ctx = types.SimpleNamespace(show_files=lambda p, m: self.shown.append(p))
        p = mock.patch("jarvis.cards._open_path")
        self.opened = p.start()
        self.addCleanup(p.stop)

    def test_olustur_ve_ustune_yazmaz(self):
        a = {"title": "Rapor", "blocks": [{"type": "paragraph", "text": "x"}]}
        r1 = office._create_word(a, self.ctx)
        r2 = office._create_word(a, self.ctx)
        folder = self.home / "Documents" / "JARVIS"
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["Rapor-2.docx", "Rapor.docx"])
        self.assertIn("Rapor.docx", r1)
        self.assertIn("Rapor-2.docx", r2)
        self.assertEqual(self.opened.call_count, 2)
        self.assertEqual(len(self.shown), 2)
        self.assertTrue(zipfile.is_zipfile(folder / "Rapor.docx"))

    def test_acma_kapatilabilir(self):
        office._create_excel({"sheets": [{"name": "A", "rows": [[1]]}], "open": False, "filename": "t"}, self.ctx)
        self.opened.assert_not_called()

    def test_json_metni_kabul_ve_hata_cumleleri(self):
        import json

        r = office._create_ppt({"title": "S", "slides": json.dumps([{"title": "a", "bullets": ["b"]}])}, self.ctx)
        self.assertIn("hazır", r)
        for fn, args in ((office._create_word, {"blocks": "bozuk"}), (office._create_excel, {"sheets": []}), (office._create_ppt, {})):
            msg = fn(args, self.ctx).lower()
            self.assertTrue(any(m in msg for m in ("bulunamadı", "tamamlanamadı", "geçersiz")), msg)
            self.assertNotIn("hazır", msg)

    def test_dosya_adi_temizligi_ve_yol_guvenligi(self):
        self.assertEqual(office.safe_name('a<b>:c/d\\e|f?"*', "x"), "a b c d e f")
        self.assertEqual(office.safe_name("..", "Belge"), "Belge")
        office._create_excel({"filename": "../../kacis.xlsx", "sheets": [{"name": "A", "rows": [[1]]}], "open": False}, self.ctx)
        # göreli '..' içeren adlar yol sayılır ama yalnız izinli klasörlere yazılır
        evil = office.output_path(str(self.data / "x.docx"), ".docx")
        self.assertIsNone(evil[0])
        self.assertIn("Güvenlik", evil[1])

    def test_excel_edit_ve_geri_alma(self):
        office._create_excel({"filename": "teklif", "sheets": [{"name": "T", "rows": [["a", "b"], ["x", 1]]}], "open": False}, self.ctx)
        f = self.home / "Documents" / "JARVIS" / "teklif.xlsx"
        before = f.read_bytes()
        with mock.patch.object(computer, "search_roots", lambda: [self.home / "Documents"]), mock.patch.object(computer, "prefs", lambda: {"confirm_file": False, "confirm_screen": True, "confirm_code": True}):
            msg = office._excel_edit({"path": "teklif", "cells": {"B2": 99, "C2": "=B2*2"}}, None)
            self.assertIn("2 hücre", msg)
            self.assertIn("<v>99</v>", parts(f.read_bytes())["xl/worksheets/sheet1.xml"].decode())
            self.assertIn("bulunamadı", office._excel_edit({"path": "teklif", "sheet": "Yok", "cells": {"A1": 1}}, None))
            self.assertIn("Geçersiz", office._excel_edit({"path": "teklif", "cells": {"A": 1}}, None))
            self.assertEqual(f.read_bytes() != before, True)
            ok, text = computer.undo_last()
            self.assertTrue(ok, text)
            self.assertEqual(f.read_bytes(), before)

    def test_replace_aracı_onaysiz_degistirmez(self):
        office._create_word({"filename": "m", "blocks": [{"type": "paragraph", "text": "eski yazı"}], "open": False}, self.ctx)
        f = self.home / "Documents" / "JARVIS" / "m.docx"
        before = f.read_bytes()
        with mock.patch.object(computer, "search_roots", lambda: [self.home / "Documents"]), mock.patch.object(computer, "prefs", lambda: {"confirm_file": True}), mock.patch("jarvis.win_input.confirm", return_value=False):
            self.assertIn("onaylamadı", office._office_replace({"path": "m.docx", "find": "eski", "replace": "yeni"}, None))
        self.assertEqual(f.read_bytes(), before)
        with mock.patch.object(computer, "search_roots", lambda: [self.home / "Documents"]), mock.patch.object(computer, "prefs", lambda: {"confirm_file": False}):
            self.assertIn("1 yerde", office._office_replace({"path": "m.docx", "find": "eski", "replace": "yeni"}, None))
            self.assertIn("bulunamadı", office._office_replace({"path": "m.docx", "find": "yok", "replace": "x"}, None))
            self.assertIn("yeni yazı", office._read_office({"path": "m.docx"}, None))

    def test_okuma_veri_etiketi_ve_bozuk_dosya(self):
        bad = self.home / "Documents" / "bozuk.docx"
        bad.write_bytes(b"zip degil")
        with mock.patch.object(computer, "search_roots", lambda: [self.home / "Documents"]):
            msg = office._read_office({"path": "bozuk.docx"}, None)
        self.assertIn("okunamadı", msg)


class KayitTesti(unittest.TestCase):
    def test_semalar_ve_kayit(self):
        self.assertEqual(sorted(office.SCHEMAS), ["create_excel", "create_powerpoint", "create_word", "excel_edit", "office_replace", "read_office"])
        for name, spec in office.SCHEMAS.items():
            self.assertEqual(spec["parameters"]["type"], "object", name)
            for req in spec["parameters"].get("required", []):
                self.assertIn(req, spec["parameters"]["properties"], f"{name}.{req}")
        added = []
        fake = types.SimpleNamespace(Tool=lambda **kw: types.SimpleNamespace(**kw))
        with mock.patch.dict(sys.modules, {"jarvis.tools": types.SimpleNamespace(), "jarvis.tools.registry": fake}):
            office.register(types.SimpleNamespace(add=added.append))
        self.assertEqual(len(added), 6)
        for t in added:
            self.assertIs(t.mac, t.win)  # dosya tabanlı: iki platformda da

    def test_baglantilar(self):
        init = (ROOT / "jarvis/tools/__init__.py").read_text("utf-8")
        self.assertIn("_office.register(registry)", init)
        base = (ROOT / "jarvis/prompts/base.md").read_text("utf-8")
        for name in office.SCHEMAS:
            self.assertIn(name, base)


@unittest.skipUnless(shutil.which("soffice"), "LibreOffice yok")
class GercekUygulamaTesti(unittest.TestCase):
    """Üretilen dosyalar gerçek bir ofis programında açılıp dışa aktarılabiliyor mu (LibreOffice)."""

    def convert(self, data: bytes, ext: str, to: str) -> bytes:
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / f"f{ext}"
            src.write_bytes(data)
            out = Path(d) / "out"
            subprocess.run(["soffice", "--headless", "--convert-to", to, "--outdir", str(out), str(src)], capture_output=True, timeout=180, check=False)
            files = list(out.glob("*")) if out.exists() else []
            self.assertTrue(files, f"{ext} → {to} dönüştürülemedi")
            return files[0].read_bytes()

    def test_uretilenler_acilir(self):
        for data, ext in ((office.build_docx("T", [{"type": "table", "rows": [["a", "b"], [1, 2]]}]), ".docx"), (office.build_xlsx([{"name": "S", "rows": [["a"], [1]]}]), ".xlsx"), (office.build_pptx("T", [{"title": "a", "bullets": ["b"]}]), ".pptx")):
            self.assertTrue(self.convert(data, ext, "pdf").startswith(b"%PDF"), ext)

    def test_ofisin_kaydettigi_excel_duzenlenir(self):
        # LibreOffice'in yeniden yazdığı dosya paylaşılan dizge tablosu, farklı ad alanları vb. içerir: gerçek dünya biçimi
        saved = self.convert(office.build_xlsx([{"name": "Teklif", "rows": [["Kalem", "Tutar"], ["Boru", 5], ["Vana", 7], ["Toplam", "=SUM(B2:B3)"]]}]), ".xlsx", "xlsx")
        self.assertIn("xl/sharedStrings.xml", parts(saved))
        new, n, _ = office.xlsx_edit(saved, "", {"B2": 100, "A5": "Yeni", "B5": 1})
        self.assertEqual(n, 3)
        csv = self.convert(new, ".xlsx", "csv").decode("utf-8", "replace")
        self.assertIn("Boru,100", csv)
        self.assertIn("Yeni,1", csv)
        self.assertIn("Toplam,107", csv)  # formül yeniden hesaplandı


if __name__ == "__main__":
    unittest.main()
