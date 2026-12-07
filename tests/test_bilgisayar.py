"""Bilgisayara müdahale araçlarının (jarvis/computer.py, jarvis/win_input.py) platformdan bağımsız mantığı.

SendInput, pano, onay penceresi ve UI Automation yalnızca Windows'ta çalışır; burada sınanmazlar.
Çalıştırma (proje kökünden):  python -m unittest discover -s tests -v
"""

import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import computer, paths, win_input  # noqa: E402


def make_docx(paragraphs: list[list[str]]) -> bytes:
    body = ""
    for runs in paragraphs:
        body += "<w:p>" + "".join(f"<w:r><w:t>{r}</w:t></w:r>" for r in runs) + "</w:p>"
    xml = f'<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="x"><w:body>{body}</w:body></w:document>'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", xml)
    return out.getvalue()


def docx_text(data: bytes) -> str:
    return zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf-8")


class DegistirmeTesti(unittest.TestCase):
    def test_birebir_hepsi(self):
        self.assertEqual(computer.sub_text("a b a", "a", "x"), ("x b x", 2, False))

    def test_yalniz_ilk(self):
        self.assertEqual(computer.sub_text("a b a", "a", "x", replace_all=False), ("x b a", 1, False))

    def test_harf_boyu_yok_sayilir(self):
        self.assertEqual(computer.sub_text("Merhaba DÜNYA", "dünya", "Ali"), ("Merhaba Ali", 1, True))

    def test_bulunamazsa_dokunmaz(self):
        self.assertEqual(computer.sub_text("abc", "z", "y"), ("abc", 0, False))
        self.assertEqual(computer.sub_text("abc", "", "y"), ("abc", 0, False))

    def test_ozel_karakterler_duz_metindir(self):
        # regex değil düz metin: nokta, yıldız vb. başka şeyle eşleşmemeli
        self.assertEqual(computer.sub_text("1.5 ve 125", "1.5", "2"), ("2 ve 125", 1, False))
        self.assertEqual(computer.sub_text("A.B axb", "a.b", "X"), ("X axb", 1, True))

    def test_silme(self):
        self.assertEqual(computer.sub_text("a-b", "-", "")[0], "ab")


class DocxTesti(unittest.TestCase):
    def test_parcalanmis_eslesme(self):
        # Word yazıyı çoğu zaman parçalara böler: "20" + "25" ayrı run
        data = make_docx([["Rapor 20", "25 yılı"], ["başka satır"]])
        new, n, _ = computer.docx_replace(data, "2025", "2026")
        self.assertEqual(n, 1)
        xml = docx_text(new)
        self.assertIn("Rapor 2026 yılı", xml)
        self.assertIn("başka satır", xml)
        self.assertNotIn("2025", xml)

    def test_yalniz_ilk(self):
        data = make_docx([["x"], ["x"]])
        new, n, _ = computer.docx_replace(data, "x", "y", replace_all=False)
        self.assertEqual(n, 1)
        xml = docx_text(new)
        self.assertEqual(xml.count(">y</w:t>"), 1)  # yalnızca ilk paragraf değişti
        self.assertEqual(xml.count(">x</w:t>"), 1)  # ikincisi olduğu gibi
        self.assertIn('xml:space="preserve">y<', xml)  # baştaki/sondaki boşluk silinmesin diye

    def test_ozel_karakter_kacisi(self):
        data = make_docx([["a"]])
        new, n, _ = computer.docx_replace(data, "a", "Tom & <Jerry>")
        self.assertEqual(n, 1)
        self.assertIn("Tom &amp; &lt;Jerry&gt;", docx_text(new))

    def test_bulunamazsa_ayni_bayt(self):
        data = make_docx([["abc"]])
        new, n, _ = computer.docx_replace(data, "zzz", "y")
        self.assertEqual((new, n), (data, 0))

    def test_diger_dosyalar_korunur(self):
        data = make_docx([["abc"]])
        new, _, _ = computer.docx_replace(data, "abc", "d")
        self.assertEqual(zipfile.ZipFile(io.BytesIO(new)).read("[Content_Types].xml"), b"<Types/>")


class DosyaDuzenlemeTesti(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data = root / "veri"
        self.work = root / "calisma"
        self.work.mkdir()
        p1 = mock.patch.object(paths, "DATA_DIR", self.data)
        p1.start()
        self.addCleanup(p1.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_duzenle_ve_geri_al(self):
        f = self.work / "not.txt"
        f.write_bytes("Ali geldi. Ali gitti.\r\nSon satır".encode("utf-8"))
        ok, msg = computer.edit_file(f, "Ali", "Veli")
        self.assertTrue(ok, msg)
        self.assertIn("2 yerde", msg)
        self.assertEqual(f.read_bytes(), "Veli geldi. Veli gitti.\r\nSon satır".encode("utf-8"))  # satır sonu korundu
        ok, msg = computer.undo_last()
        self.assertTrue(ok, msg)
        self.assertEqual(f.read_bytes(), "Ali geldi. Ali gitti.\r\nSon satır".encode("utf-8"))
        self.assertFalse(computer.undo_last()[0])  # geri alınacak bir şey kalmadı

    def test_eski_turkce_kodlama(self):
        f = self.work / "eski.txt"
        f.write_bytes("Çok güzel şehir".encode("cp1254"))
        ok, msg = computer.edit_file(f, "güzel", "büyük")
        self.assertTrue(ok, msg)
        self.assertEqual(f.read_bytes().decode("cp1254"), "Çok büyük şehir")

    def test_bom_korunur(self):
        f = self.work / "bom.txt"
        f.write_bytes(b"\xef\xbb\xbf" + "merhaba".encode("utf-8"))
        self.assertTrue(computer.edit_file(f, "merhaba", "selam")[0])
        self.assertEqual(f.read_bytes(), b"\xef\xbb\xbf" + "selam".encode("utf-8"))

    def test_bulunamazsa_dosyaya_ve_gunluge_dokunmaz(self):
        f = self.work / "a.txt"
        f.write_text("abc", "utf-8")
        ok, msg = computer.edit_file(f, "zzz", "y")
        self.assertFalse(ok)
        self.assertIn("bulunamadı", msg)
        self.assertEqual(f.read_text("utf-8"), "abc")
        self.assertEqual(computer._journal(), [])

    def test_sonradan_degisen_dosya_geri_alinmaz(self):
        f = self.work / "b.txt"
        f.write_text("abc", "utf-8")
        computer.edit_file(f, "abc", "xyz")
        f.write_text("kullanici sonradan yazdi", "utf-8")
        ok, msg = computer.undo_last()
        self.assertFalse(ok)
        self.assertEqual(f.read_text("utf-8"), "kullanici sonradan yazdi")  # üstüne yazılmadı

    def test_desteklenmeyen_tur(self):
        f = self.work / "a.exe"
        f.write_bytes(b"MZ")
        ok, _ = computer.edit_file(f, "M", "N")
        self.assertFalse(ok)
        self.assertEqual(f.read_bytes(), b"MZ")

    def test_jarvis_kendi_verisi_korunur(self):
        self.data.mkdir(parents=True)
        f = self.data / "settings.json"
        f.write_text('{"a": 1}', "utf-8")
        ok, msg = computer.edit_file(f, "1", "2")
        self.assertFalse(ok)
        self.assertIn("Güvenlik", msg)
        self.assertEqual(f.read_text("utf-8"), '{"a": 1}')

    def test_docx_dosyasi(self):
        f = self.work / "r.docx"
        f.write_bytes(make_docx([["Tarih: 5 Aralık"]]))
        ok, msg = computer.edit_file(f, "5 Aralık", "6 Aralık")
        self.assertTrue(ok, msg)
        self.assertIn("6 Aralık", docx_text(f.read_bytes()))
        self.assertTrue(computer.undo_last()[0])
        self.assertIn("5 Aralık", docx_text(f.read_bytes()))

    def test_bozuk_docx(self):
        f = self.work / "k.docx"
        f.write_bytes(b"zip degil")
        ok, msg = computer.edit_file(f, "a", "b")
        self.assertFalse(ok)
        self.assertEqual(f.read_bytes(), b"zip degil")

    def test_gunluk_sinirli(self):
        f = self.work / "c.txt"
        for i in range(computer.KEEP_UNDO + 5):
            f.write_text(f"v{i}", "utf-8")
            self.assertTrue(computer.edit_file(f, f"v{i}", f"v{i + 1}")[0])
        self.assertEqual(len(computer._journal()), computer.KEEP_UNDO)
        backups = [p for p in computer.undo_dir().iterdir() if p.name != "journal.json"]
        self.assertEqual(len(backups), computer.KEEP_UNDO)  # eski yedekler diskte birikmez


class DosyaBulmaTesti(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        p = mock.patch.object(computer, "search_roots", lambda: [self.root])
        p.start()
        self.addCleanup(p.stop)

    def test_adla_bulur(self):
        (self.root / "alt").mkdir()
        (self.root / "alt" / "Rapor.docx").write_bytes(b"x")
        p, msg = computer.resolve_file("rapor")
        self.assertEqual(p.name, "Rapor.docx")

    def test_birden_cok_aday_sorar(self):
        (self.root / "a").mkdir()
        (self.root / "b").mkdir()
        (self.root / "a" / "not.txt").write_text("1")
        (self.root / "b" / "not.txt").write_text("2")
        p, msg = computer.resolve_file("not.txt")
        self.assertIsNone(p)
        self.assertIn("Birden çok", msg)

    def test_bulunamazsa(self):
        p, msg = computer.resolve_file("yok.txt")
        self.assertIsNone(p)
        self.assertIn("bulunamadı", msg)

    def test_duzenlenemez_tur_aranmaz(self):
        (self.root / "program.exe").write_bytes(b"x")
        self.assertIsNone(computer.resolve_file("program")[0])

    def test_tam_yol(self):
        f = self.root / "x.txt"
        f.write_text("1")
        self.assertEqual(computer.resolve_file(str(f))[0], f)
        self.assertIsNone(computer.resolve_file(str(self.root / "yok.txt"))[0])


class KisayolTesti(unittest.TestCase):
    def test_ayristirma(self):
        self.assertEqual(win_input.parse_keys("Ctrl + S"), ["ctrl", "s"])
        self.assertEqual(win_input.parse_keys("ctrl+shift+t"), ["ctrl", "shift", "t"])
        self.assertEqual(win_input.parse_keys("F5"), ["f5"])
        self.assertIsNone(win_input.parse_keys(""))
        self.assertIsNone(win_input.parse_keys("ctrl+ğ"))
        self.assertIsNone(win_input.parse_keys("ctrl+blah"))
        self.assertIsNone(win_input.parse_keys("a+b+c+d+e"))

    def test_engelliler(self):
        for spec in ("alt+f4", "win+r", "windows+d", "ctrl+alt+delete", "ctrl+alt+del", "ctrl+shift+esc"):
            self.assertIsNotNone(computer.blocked_reason(win_input.parse_keys(spec)), spec)
        for spec in ("ctrl+s", "ctrl+z", "enter", "f5", "ctrl+shift+t", "alt+tab"):
            self.assertIsNone(computer.blocked_reason(win_input.parse_keys(spec)), spec)


class AyarVeDurdurmaTesti(unittest.TestCase):
    def test_varsayilan_ekran_onayli_dosya_onaysiz(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(paths, "DATA_DIR", Path(d)):
            self.assertEqual(computer.prefs(), {"confirm_screen": True, "confirm_file": False, "confirm_code": True})

    def test_kullanici_ayari_ve_bozuk_dosya(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(paths, "DATA_DIR", Path(d)):
            (Path(d) / "computer.json").write_text(json.dumps({"confirm_screen": False, "confirm_file": "evet"}))
            self.assertEqual(computer.prefs(), {"confirm_screen": False, "confirm_file": False, "confirm_code": True})  # str yok sayılır
            (Path(d) / "computer.json").write_text("{bozuk")
            self.assertEqual(computer.prefs()["confirm_screen"], True)  # bozuk dosyada güvenli varsayılan

    def test_acil_durdurma_eylemi_engeller(self):
        win_input.abort_now()
        self.addCleanup(lambda: setattr(win_input, "_abort_until", 0.0))
        self.assertTrue(win_input.aborted())
        for fn, args in (
            (computer._file_edit, {"path": "a.txt", "find": "a", "replace": "b"}),
            (computer._type, {"text": "merhaba"}),
            (computer._hotkey, {"keys": "ctrl+s"}),
            (computer._scroll, {"direction": "down"}),
            (computer._screen_edit, {"find": "a", "replace": "b"}),
        ):
            self.assertEqual(fn(args, None), computer.ABORT_TEXT, fn.__name__)

    def test_onay_kapaliysa_pencere_cikmaz(self):
        with mock.patch.object(computer, "prefs", return_value={"confirm_screen": False, "confirm_file": False}):
            with mock.patch.object(win_input, "confirm", side_effect=AssertionError("sormamalıydı")):
                self.assertTrue(computer._ask("t", "m", "confirm_screen"))

    def test_onay_acikken_kullanicinin_cevabi_gecerli(self):
        with mock.patch.object(computer, "prefs", return_value={"confirm_screen": True, "confirm_file": False}):
            with mock.patch.object(win_input, "confirm", return_value=False):
                self.assertFalse(computer._ask("t", "m", "confirm_screen"))

    def test_windows_disinda_onay_hayir_sayilir(self):
        if not win_input.IS_WIN:
            self.assertFalse(win_input.confirm("t", "m"))  # kapı sessizce açılmaz


class SonucSiniflamaTesti(unittest.TestCase):
    """Uygulama (ok, metin) çiftindeki `ok`u metne bakarak kurar: başarısızlık cümleleri hata sayılmalı."""

    def setUp(self):
        try:
            from jarvis.tools.registry import looks_like_error
        except ImportError:  # .pyc modülleri yalnızca Python 3.12'de yüklenir
            self.skipTest("registry bu Python sürümünde yüklenemiyor (3.12 gerekir)")
        self.err = looks_like_error

    def test_basari_hata_sayilmaz(self):
        for m in (
            "not.txt dosyasında 2 yerde değiştirildi. Yedek alındı; 'geri al' dersen eski hâline dönerim.",
            "not.txt dosyası eski hâline döndü.",
            "2 yerde değiştirildi ve doğruladım. Geri almak için o uygulamada Ctrl+Z.",
            "'Not Defteri' penceresine yazıldı ve Enter basıldı.",
            "'Chrome' penceresinde Ctrl+S basıldı.",
            "Aşağı 3 adım kaydırıldı (fare imlecinin altındaki pencere).",
        ):
            self.assertFalse(self.err(m), m)

    def test_basarisizlik_hata_sayilir(self):
        for m in (
            "'x' dosyada bulunamadı; hiçbir şeye dokunmadım.",
            "Pencere öne alınamadı; yazmadım.",
            "Panoya erişim alınamadı; yazmadım.",
            "Düzenlenecek bir pencere bulunamadı.",
            "Geri alma tamamlanamadı: dosya açık olabilir. Kapatıp yeniden dene.",
        ):
            self.assertTrue(self.err(m), m)


class SemaTesti(unittest.TestCase):
    def test_semalar_gecerli(self):
        for name, spec in computer.SCHEMAS.items():
            self.assertEqual(spec["parameters"]["type"], "object", name)
            self.assertTrue(callable(spec["handler"]), name)
            for req in spec["parameters"].get("required", []):
                self.assertIn(req, spec["parameters"]["properties"], f"{name}.{req}")
            # modelin sesle söylediği sonuçlar "hata" işaretlerine takılmasın diye açıklama boş olmasın
            self.assertGreater(len(spec["description"]), 30, name)

    def test_ekrana_dokunan_araclar_uyari_tasir(self):
        for name in ("file_edit", "screen_edit_text", "computer_type", "computer_hotkey"):
            self.assertIn("KULLANICI", computer.SCHEMAS[name]["description"], name)


if __name__ == "__main__":
    unittest.main()
