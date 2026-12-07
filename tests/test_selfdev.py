"""Kendi kendini geliştirme (jarvis/selfdev.py): kayıt klasörü, geri alma, açılış koruması, tarama, araçlar.

Gemini çağrısı, onay penceresi ve araç sınıfı sahtelerle değiştirilir; gerçek ağ/Windows gerekmez.
Çalıştırma (proje kökünden):  python -m unittest discover -s tests -v
"""

import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import paths, selfdev, win_input  # noqa: E402

GOOD_PLUGIN = '''PLUGIN = {
    "name": "kelime_say",
    "description": "Metindeki kelime sayısını söyler. 'Kaç kelime var' gibi isteklerde kullan.",
    "parameters": {"type": "OBJECT", "properties": {"text": {"type": "STRING"}}, "required": ["text"]},
}


def run(parameters, player=None, session_memory=None):
    return f"{len(str(parameters.get('text', '')).split())} kelime."
'''


class FakeRegistry:
    def __init__(self, names=()):
        self.tools = {n: types.SimpleNamespace(name=n) for n in names}

    def add(self, tool):
        self.tools[tool.name] = tool


class Temel(unittest.TestCase):
    """Her test kendi geçici veri klasöründe ve proje klasöründe çalışır."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.data = root / "veri"
        self.pkg = root / "proje" / "jarvis"
        self.pkg.mkdir(parents=True)
        self.work = root / "calisma"
        self.work.mkdir()
        for target, value in (
            (paths, ("DATA_DIR", self.data)),
            (paths, ("PACKAGE_DIR", self.pkg)),
            (paths, ("FROZEN", False)),
            (selfdev, ("_REGISTRY", None)),
        ):
            p = mock.patch.object(target, value[0], value[1])
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(selfdev, "bundled_plugins_dir", lambda: root / "paketli_yok")  # gerçek jarvis/eklentiler testi karıştırmasın
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(selfdev, "_make_tool", lambda **kw: types.SimpleNamespace(**kw))
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.object(selfdev.atexit, "register", lambda *a, **k: None)
        p.start()
        self.addCleanup(p.stop)

    def say(self, name, text):
        f = self.pkg / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, "utf-8")
        return f


class ModelSecimiTesti(unittest.TestCase):
    def test_pro_once_sonra_yeni_surum(self):
        names = ["gemini-2.5-flash", "gemini-3.8-pro", "gemini-3.8-flash", "gemini-2.5-pro", "gemini-3.8-live", "gemini-3.8-pro-preview-tts"]
        self.assertEqual(selfdev.rank_models(names), ["gemini-3.8-pro", "gemini-2.5-pro", "gemini-3.8-flash"])

    def test_ses_resim_gomme_elenir(self):
        names = ["gemini-embedding-001", "gemini-3.8-live", "gemini-2.5-flash-image", "gemma-3-27b", "text-bison"]
        self.assertEqual(selfdev.rank_models(names), [])

    def test_bos(self):
        self.assertEqual(selfdev.rank_models([]), [])


class TaramaTesti(unittest.TestCase):
    def test_temiz_kod(self):
        blocking, caps = selfdev.scan_code(GOOD_PLUGIN)
        self.assertEqual((blocking, caps), ([], []))

    def test_yasaklar(self):
        for code, needle in (
            ("eval('1')", "eval"),
            ("exec('x=1')", "exec"),
            ("__import__('os')", "__import__"),
            ("x = 'C:/a/settings.json'", "settings.json"),
            ("import keyring", None),
            ("k = 'GEMINI_API_KEY'", "api_key"),
            ("from jarvis import settings", "iç modül"),
            ("import jarvis.computer", "iç modül"),
            ("from jarvis.win_input import confirm", "iç modül"),
            ("from . import x", "iç modül"),
            ("p = 'computer.json'", "computer.json"),
            ("p = 'degisiklikler'", "degisiklikler"),
        ):
            blocking, _ = selfdev.scan_code(code)
            if needle is None:
                continue  # keyring yalnızca içe aktarma: metin değil, bu satır engellenmez
            self.assertTrue(blocking, code)
            self.assertTrue(any(needle in b for b in blocking), (code, blocking))

    def test_izinli_jarvis_modulleri(self):
        self.assertEqual(selfdev.scan_code("from jarvis import paths, log")[0], [])
        self.assertEqual(selfdev.scan_code("import jarvis.paths")[0], [])
        self.assertTrue(selfdev.scan_code("from jarvis import paths, settings")[0])

    def test_yetenek_ozeti(self):
        _, caps = selfdev.scan_code("import subprocess, requests\nimport os\nos.remove('x')\nos.system('y')")
        self.assertIn("komut/süreç başlatma", caps)
        self.assertIn("internet", caps)
        self.assertIn("dosya silme/taşıma", caps)
        self.assertIn("komut/uygulama başlatma", caps)

    def test_sozdizimi_hatasi(self):
        blocking, _ = selfdev.scan_code("def x(:\n")
        self.assertTrue(blocking and "Sözdizimi" in blocking[0])


class EklentiOzellikTesti(unittest.TestCase):
    def test_gecerli(self):
        spec, errs = selfdev.extract_plugin_spec(GOOD_PLUGIN)
        self.assertEqual(errs, [])
        self.assertEqual(spec["name"], "kelime_say")
        self.assertEqual(spec["parameters"]["type"], "object")  # OBJECT → object (Mark-LVIII biçimi de kabul)
        self.assertEqual(spec["parameters"]["properties"]["text"]["type"], "string")

    def test_hatalar(self):
        cases = {
            "run yok": 'PLUGIN = {"name": "abc", "description": "yeterince uzun bir açıklama"}\n',
            "plugin yok": "def run(p): return 'x'\n",
            "hesaplamalı": 'N = "abc"\nPLUGIN = {"name": N + "d", "description": "yeterince uzun bir açıklama"}\ndef run(p): return "x"\n',
            "kötü ad": 'PLUGIN = {"name": "Kötü Ad", "description": "yeterince uzun bir açıklama"}\ndef run(p): return "x"\n',
            "kısa açıklama": 'PLUGIN = {"name": "abc", "description": "kısa"}\ndef run(p): return "x"\n',
        }
        for label, code in cases.items():
            spec, errs = selfdev.extract_plugin_spec(code)
            self.assertIsNone(spec, label)
            self.assertTrue(errs, label)

    def test_parametresiz_varsayilan(self):
        spec, _ = selfdev.extract_plugin_spec('PLUGIN = {"name": "abc", "description": "yeterince uzun bir açıklama"}\ndef run(p): return "x"\n')
        self.assertEqual(spec["parameters"], {"type": "object", "properties": {}})

    def test_kod_bloku_ayiklama(self):
        self.assertEqual(selfdev.extract_code("açıklama\n```python\nx = 1\n```\nson"), "x = 1\n")
        self.assertEqual(selfdev.extract_code("x = 2"), "x = 2\n")


class KayitVeGeriAlmaTesti(Temel):
    def test_kayit_klasoru_icerigi(self):
        f = self.work / "a.txt"
        f.write_text("eski", "utf-8")
        rec = selfdev.apply_files("kaynak", "deneme", "kullanıcı isteği", "neden", {f: b"yeni"})
        d = selfdev.changes_dir() / rec["_dir"]
        self.assertEqual(f.read_bytes(), b"yeni")
        for name in ("aciklama.md", "fark.diff", "durum.json"):
            self.assertTrue((d / name).is_file(), name)
        self.assertIn("-eski", (d / "fark.diff").read_text("utf-8"))
        self.assertIn("+yeni", (d / "fark.diff").read_text("utf-8"))
        self.assertEqual(next((d / "onceki").rglob("a.txt")).read_bytes(), b"eski")
        self.assertEqual(next((d / "sonraki").rglob("a.txt")).read_bytes(), b"yeni")
        md = (d / "aciklama.md").read_text("utf-8")
        self.assertIn("kullanıcı isteği", md)
        self.assertIn("geri-al 0001", md)
        self.assertIn("deneme", (selfdev.changes_dir() / "GUNLUK.md").read_text("utf-8"))

    def test_numaralar_artar(self):
        f = self.work / "a.txt"
        f.write_text("0", "utf-8")
        ids = [selfdev.apply_files("kaynak", "t", "i", "", {f: str(i).encode()})["id"] for i in range(1, 4)]
        self.assertEqual(ids, ["0001", "0002", "0003"])

    def test_geri_al_ve_yeni_dosya_silinir(self):
        old, new = self.work / "old.txt", self.work / "new.txt"
        old.write_text("A", "utf-8")
        selfdev.apply_files("kaynak", "t", "i", "", {old: b"B", new: b"C"})
        ok, msg = selfdev.revert("son")
        self.assertTrue(ok, msg)
        self.assertEqual(old.read_bytes(), b"A")
        self.assertFalse(new.exists())  # değişiklikle oluşan dosya geri almada kalkar
        self.assertEqual(selfdev._records()[-1]["status"], "geri_alindi")
        self.assertFalse(selfdev.revert("son")[0])  # ikinci kez geri alınacak bir şey yok

    def test_sonradan_degisen_dosya_korunur(self):
        f = self.work / "a.txt"
        f.write_text("A", "utf-8")
        selfdev.apply_files("kaynak", "t", "i", "", {f: b"B"})
        f.write_text("kullanıcı yazdı", "utf-8")
        ok, msg = selfdev.revert("son")
        self.assertFalse(ok)
        self.assertEqual(f.read_text("utf-8"), "kullanıcı yazdı")
        self.assertTrue(selfdev.revert("son", force=True)[0])  # --zorla ile geri alınabilir
        self.assertEqual(f.read_text("utf-8"), "A")

    def test_numarayla_geri_al(self):
        a, b = self.work / "a.txt", self.work / "b.txt"
        a.write_text("a0", "utf-8")
        b.write_text("b0", "utf-8")
        selfdev.apply_files("kaynak", "t1", "i", "", {a: b"a1"})
        selfdev.apply_files("kaynak", "t2", "i", "", {b: b"b1"})
        self.assertTrue(selfdev.revert("1")[0])
        self.assertEqual((a.read_text("utf-8"), b.read_text("utf-8")), ("a0", "b1"))
        self.assertFalse(selfdev.revert("9")[0])

    def test_yarida_kalan_yazma_geri_sarilir(self):
        a, b = self.work / "a.txt", self.work / "b.txt"
        a.write_text("a0", "utf-8")
        b.write_text("b0", "utf-8")
        real = selfdev._write_atomic
        calls = {"n": 0}

        def flaky(path, data):
            if path in (a, b):
                calls["n"] += 1
                if calls["n"] == 2:
                    raise OSError("disk dolu")
            real(path, data)

        with mock.patch.object(selfdev, "_write_atomic", flaky):
            with self.assertRaises(OSError):
                selfdev.apply_files("kaynak", "t", "i", "", {a: b"a1", b: b"b1"})
        self.assertEqual((a.read_text("utf-8"), b.read_text("utf-8")), ("a0", "b0"))  # ilk dosya da eski hâline döndü
        self.assertEqual(selfdev._records()[-1]["status"], "basarisiz")

    def test_komut_satiri(self):
        f = self.work / "a.txt"
        f.write_text("A", "utf-8")
        selfdev.apply_files("kaynak", "t", "i", "", {f: b"B"})
        with mock.patch("builtins.print") as pr:
            self.assertEqual(selfdev.main(["liste"]), 0)
            self.assertIn("#0001", " ".join(str(c.args[0]) for c in pr.call_args_list))
        self.assertEqual(selfdev.main(["geri-al"]), 0)
        self.assertEqual(f.read_text("utf-8"), "A")
        self.assertEqual(selfdev.main(["geri-al"]), 1)
        self.assertEqual(selfdev.main(["bilinmeyen"]), 2)


class AcilisKorumasiTesti(Temel):
    """Bir değişiklik çöken açılışa yol açtıysa bir sonraki açılışta kendiliğinden geri alınır."""

    def new_session(self, boot_id):
        p = mock.patch.object(selfdev, "_BOOT_ID", boot_id)
        p.start()
        self.addCleanup(p.stop)

    def boot(self):
        with mock.patch.object(selfdev, "VERIFY_AFTER", 0.05):
            selfdev.boot_check()
            time.sleep(0.4)  # doğrulama zamanlayıcısı

    def test_cokus_sonrasi_otomatik_geri_alma(self):
        f = self.work / "a.txt"
        f.write_text("saglam", "utf-8")
        self.new_session("OTURUM-1")
        selfdev.apply_files("kaynak", "bozuk degisiklik", "i", "", {f: b"bozuk"})
        # OTURUM-1 normal kapandı → boot.json ok:true. OTURUM-2 açılırken değişikliği yükler ve ÇÖKER (ok:false kalır):
        self.new_session("OTURUM-2")
        selfdev._boot_file().write_text(json.dumps({"boot": "OTURUM-2", "ok": False}))
        self.new_session("OTURUM-3")
        selfdev.boot_check()
        self.assertEqual(f.read_text("utf-8"), "saglam")
        self.assertEqual(selfdev._records()[-1]["status"], "geri_alindi")
        self.assertIn("OTOMATİK GERİ ALMA", (selfdev.changes_dir() / "GUNLUK.md").read_text("utf-8"))

    def test_saglam_acilista_dokunulmaz_ve_dogrulanir(self):
        f = self.work / "a.txt"
        f.write_text("A", "utf-8")
        self.new_session("OTURUM-1")
        selfdev.apply_files("kaynak", "iyi degisiklik", "i", "", {f: b"B"})
        self.new_session("OTURUM-2")
        selfdev._boot_file().write_text(json.dumps({"boot": "OTURUM-1", "ok": True}))
        self.boot()  # sağlam açılış: 45 sn (burada 0.05) ayakta kaldı
        self.assertEqual(f.read_text("utf-8"), "B")
        rec = selfdev._records()[-1]
        self.assertTrue(rec["verified"])
        self.assertEqual(json.loads(selfdev._boot_file().read_text())["ok"], True)
        # artık doğrulanmış: sonraki bir çöküş onu geri almaz
        self.new_session("OTURUM-3")
        selfdev._boot_file().write_text(json.dumps({"boot": "OTURUM-2", "ok": False}))
        selfdev.boot_check()
        self.assertEqual(f.read_text("utf-8"), "B")

    def test_degisiklik_yapildigi_oturum_onu_dogrulamaz(self):
        # Değişikliğin yapıldığı oturum ayakta kalsa bile o değişiklik henüz yüklenip denenmedi: doğrulanmış sayılmaz.
        f = self.work / "a.txt"
        f.write_text("A", "utf-8")
        self.new_session("OTURUM-1")
        self.boot()
        selfdev.apply_files("kaynak", "yeni", "i", "", {f: b"B"})
        self.boot()  # aynı oturumda ikinci doğrulama
        self.assertFalse(selfdev._records()[-1]["verified"])

    def test_ilk_acilista_ve_bozuk_boot_dosyasinda_zarar_yok(self):
        selfdev.boot_check()  # boot.json yok
        self.assertTrue(selfdev._boot_file().exists())
        selfdev._boot_file().write_text("{bozuk")
        selfdev.boot_check()  # bozuk dosya uygulamayı düşürmez

    def test_koruma_asla_firlatmaz(self):
        with mock.patch.object(selfdev.paths, "DATA_DIR", Path("/proc/yazilamaz/x")):
            selfdev.boot_check()


class KaynakDuzenlemeTesti(Temel):
    def setUp(self):
        super().setUp()
        p = mock.patch.object(selfdev, "_confirm_code", return_value=True)
        self.confirm = p.start()
        self.addCleanup(p.stop)

    def mod(self, **kw):
        return selfdev.modify_source({"reason": "deneme", **kw}, None)

    def test_basarili(self):
        f = self.say("ui/ayar.py", "A = 1\nB = 2\n")
        msg = self.mod(path="jarvis/ui/ayar.py", find="B = 2", replace="B = 3")
        self.assertIn("değiştirildi", msg)
        self.assertEqual(f.read_text("utf-8"), "A = 1\nB = 3\n")
        self.assertEqual(selfdev._records()[-1]["kind"], "kaynak")
        self.assertTrue(selfdev.revert("son")[0])
        self.assertEqual(f.read_text("utf-8"), "A = 1\nB = 2\n")

    def test_sozdizimi_hatasi_yazilmaz(self):
        f = self.say("a.py", "x = 1\n")
        msg = self.mod(path="jarvis/a.py", find="x = 1", replace="x = (")
        self.assertIn("sözdizimi", msg.lower())
        self.assertEqual(f.read_text("utf-8"), "x = 1\n")
        self.assertEqual(selfdev._records(), [])

    def test_korumali_dosyalar(self):
        for rel in ("selfdev.py", "computer.py", "win_input.py", "__main__.py", "tools/__init__.py", "tools/registry.py", "prompts/selfdev_rules.md"):
            f = self.say(rel, "x = 1\n")
            msg = self.mod(path=f"jarvis/{rel}", find="x = 1", replace="x = 2")
            self.assertIn("Güvenlik", msg, rel)
            self.assertEqual(f.read_text("utf-8"), "x = 1\n", rel)

    def test_birden_cok_ya_da_hic_eslesme(self):
        f = self.say("a.py", "x = 1\nx = 1\n")
        self.assertIn("2 yerde", self.mod(path="jarvis/a.py", find="x = 1", replace="x = 2"))
        self.assertIn("bulunamadı", self.mod(path="jarvis/a.py", find="y = 9", replace="y = 8"))
        self.assertEqual(f.read_text("utf-8"), "x = 1\nx = 1\n")

    def test_onaylanmazsa_dokunmaz(self):
        self.confirm.return_value = False
        f = self.say("a.py", "x = 1\n")
        msg = self.mod(path="jarvis/a.py", find="x = 1", replace="x = 2")
        self.assertIn("onaylamadı", msg)
        self.assertEqual(f.read_text("utf-8"), "x = 1\n")
        self.assertEqual(selfdev._records(), [])

    def test_paket_disi_ve_pyc_ve_uzanti(self):
        self.say("a.pyc", "x")
        outside = self.work / "disarida.py"
        outside.write_text("x = 1\n")
        self.assertIn("bulunamadı", self.mod(path="../calisma/disarida.py", find="x", replace="y"))
        self.assertIn("pyc", self.mod(path="jarvis/a.pyc", find="x", replace="y").lower())
        self.say("b.exe", "x")
        self.assertIn("düzenlenemez", self.mod(path="jarvis/b.exe", find="x", replace="y"))
        self.assertEqual(outside.read_text(), "x = 1\n")

    def test_paketlenmis_exe_kaynagi_degistiremez(self):
        self.say("a.py", "x = 1\n")
        with mock.patch.object(paths, "FROZEN", True):
            self.assertIn("paketlenmiş", self.mod(path="jarvis/a.py", find="x = 1", replace="x = 2"))
            self.assertIn("paketlenmiş", selfdev.read_source({"path": "jarvis/a.py"}, None))

    def test_acil_durdurma(self):
        self.say("a.py", "x = 1\n")
        win_input.abort_now()
        self.addCleanup(lambda: setattr(win_input, "_abort_until", 0.0))
        self.assertIn("acil durdur", self.mod(path="jarvis/a.py", find="x = 1", replace="x = 2"))

    def test_okuma(self):
        self.say("m/a.py", "".join(f"satir{i}\n" for i in range(1, 301)))
        out = selfdev.read_source({"path": "jarvis/m/a.py", "start_line": 3, "end_line": 5}, None)
        self.assertIn("3: satir3", out)
        self.assertIn("5: satir5", out)
        self.assertNotIn("6: satir6", out)
        self.assertIn("a.py", selfdev.read_source({"path": "jarvis/m"}, None))
        self.assertIn("bulunamadı", selfdev.read_source({"path": "jarvis/yok.py"}, None))


class YetenekEklemeTesti(Temel):
    def setUp(self):
        super().setUp()
        self.reg = FakeRegistry(["open_app", "web_search"])
        selfdev._REGISTRY = self.reg
        p = mock.patch.object(selfdev, "_confirm_code", return_value=True)
        self.confirm = p.start()
        self.addCleanup(p.stop)

    def gen(self, *replies):
        seq = iter(replies)
        p = mock.patch.object(selfdev, "_generate", side_effect=lambda prompt: next(seq))
        self.generate = p.start()
        self.addCleanup(p.stop)

    def add(self, request="kelime sayan bir yetenek ekle"):
        return selfdev.add_ability({"request": request}, None)

    def test_basarili_ekleme(self):
        self.gen((f"```python\n{GOOD_PLUGIN}```", ""))
        msg = self.add()
        self.assertIn("kelime_say", msg)
        self.assertIn("#0001", msg)
        self.assertTrue((selfdev.plugins_dir() / "kelime_say.py").is_file())
        tool = self.reg.tools["kelime_say"]  # hemen kayıtlı
        self.assertEqual(tool.parameters["type"], "object")
        self.assertEqual(tool.win({"text": "bir iki üç"}, None), "3 kelime.")
        rec = selfdev._records()[-1]
        self.assertEqual((rec["kind"], rec["tool"], rec["request"]), ("yetenek", "kelime_say", "kelime sayan bir yetenek ekle"))

    def test_geri_alinca_arac_kayittan_cikar(self):
        self.gen((f"```python\n{GOOD_PLUGIN}```", ""))
        self.add()
        ok, _ = selfdev.revert("son")
        self.assertTrue(ok)
        self.assertNotIn("kelime_say", self.reg.tools)
        self.assertFalse((selfdev.plugins_dir() / "kelime_say.py").exists())

    def test_ilk_deneme_yasakli_ikincide_duzelir(self):
        bad = GOOD_PLUGIN.replace("return f", "eval('1'); return f")
        self.gen((f"```python\n{bad}```", ""), (f"```python\n{GOOD_PLUGIN}```", ""))
        msg = self.add()
        self.assertIn("eklendi", msg)
        self.assertEqual(self.generate.call_count, 2)
        second_prompt = self.generate.call_args_list[1].args[0]
        self.assertIn("eval", second_prompt)  # ikinci istek, ilkinin neden reddedildiğini taşıyor
        self.assertIn("ÖNCEKİ DENEMEN REDDEDİLDİ", second_prompt)

    def test_iki_deneme_de_kotuyse_hicbir_sey_yazilmaz(self):
        bad = GOOD_PLUGIN.replace("return f", "eval('1'); return f")
        self.gen((f"```python\n{bad}```", ""), (f"```python\n{bad}```", ""))
        msg = self.add()
        self.assertIn("hiçbir şeye dokunmadım", msg)
        self.assertFalse(selfdev.plugins_dir().exists() and list(selfdev.plugins_dir().glob("*.py")))
        self.assertNotIn("kelime_say", self.reg.tools)
        notes = list((selfdev.changes_dir() / "reddedilenler").glob("*.txt"))
        self.assertEqual(len(notes), 1)  # ne denendiği ve neden reddedildiği saklandı
        self.assertIn("eval", notes[0].read_text("utf-8"))
        self.assertIn("REDDEDİLDİ", (selfdev.changes_dir() / "GUNLUK.md").read_text("utf-8"))

    def test_onaylanmazsa(self):
        self.confirm.return_value = False
        self.gen((f"```python\n{GOOD_PLUGIN}```", ""))
        msg = self.add()
        self.assertIn("onaylamadı", msg)
        self.assertNotIn("kelime_say", self.reg.tools)
        self.assertFalse((selfdev.plugins_dir() / "kelime_say.py").exists())
        self.assertEqual(selfdev._records(), [])

    def test_onay_penceresi_ozeti_gosterir(self):
        code = GOOD_PLUGIN.replace("PLUGIN", "import requests\nPLUGIN", 1)
        self.gen((f"```python\n{code}```", ""))
        self.add()
        title, body = self.confirm.call_args.args
        self.assertIn("kelime_say", body)
        self.assertIn("internet", body)  # eklentinin erişimleri kullanıcıya gösterilir
        self.assertIn("kelime sayan bir yetenek ekle", body)

    def test_yerlesik_arac_adi_reddedilir(self):
        code = GOOD_PLUGIN.replace("kelime_say", "open_app")
        self.gen((f"```python\n{code}```", ""), (f"```python\n{code}```", ""))
        self.assertIn("hiçbir şeye dokunmadım", self.add())
        self.assertNotIn("kelime_say", self.reg.tools)

    def test_gemini_hatasi_kullaniciya_soylenir(self):
        self.gen((None, "Gemini anahtarı bulunamadı; ayarlardan anahtarı gir."))
        self.assertIn("anahtarı bulunamadı", self.add())
        self.assertEqual(selfdev._records(), [])

    def test_kisa_istek(self):
        self.gen()
        self.assertIn("Hangi yeteneği", self.add("x"))

    def test_yuklenemeyen_eklenti_geri_alinir(self):
        broken = GOOD_PLUGIN.replace("def run(", "raise RuntimeError('yükleme çöktü')\n\ndef run(")
        self.gen((f"```python\n{broken}```", ""))
        msg = self.add()
        self.assertIn("geri aldım", msg)
        self.assertFalse((selfdev.plugins_dir() / "kelime_say.py").exists())
        self.assertNotIn("kelime_say", self.reg.tools)
        self.assertEqual(selfdev._records()[-1]["status"], "geri_alindi")

    def test_eklenti_calisirken_cokerse_konusma_cokmez(self):
        crashing = GOOD_PLUGIN.replace("return f", "raise ValueError('x'); return f")
        self.gen((f"```python\n{crashing}```", ""))
        self.add()
        out = self.reg.tools["kelime_say"].win({"text": "a"}, None)
        self.assertIn("tamamlanamadı", out)

    def test_mevcut_eklentinin_ustune_yazma_yedeklenir(self):
        self.gen((f"```python\n{GOOD_PLUGIN}```", ""), (f"```python\n{GOOD_PLUGIN.replace('kelime.', 'sözcük.')}```", ""))
        self.add()
        self.add("kelime sayanı güncelle, sözcük desin")
        self.assertIn("sözcük.", (selfdev.plugins_dir() / "kelime_say.py").read_text("utf-8"))
        self.assertTrue(selfdev.revert("son")[0])
        self.assertIn("kelime.", (selfdev.plugins_dir() / "kelime_say.py").read_text("utf-8"))
        self.assertEqual(self.reg.tools["kelime_say"].win({"text": "a b"}, None), "2 kelime.")  # eski sürüm yeniden yüklendi


class EklentiYuklemeTesti(Temel):
    def test_acilista_yuklenir_bozuk_olan_atlanir(self):
        d = selfdev.plugins_dir()
        d.mkdir(parents=True)
        (d / "iyi.py").write_text(GOOD_PLUGIN.replace("kelime_say", "iyi_arac"), "utf-8")
        (d / "bozuk.py").write_text("def x(:\n", "utf-8")
        (d / "_yardimci.py").write_text(GOOD_PLUGIN.replace("kelime_say", "gizli_arac"), "utf-8")
        (d / "yasakli.py").write_text(GOOD_PLUGIN.replace("kelime_say", "yasakli_arac").replace("return f", "eval('1'); return f"), "utf-8")
        reg = FakeRegistry()
        selfdev.load_plugins(reg)  # fırlatmaz
        self.assertEqual(sorted(reg.tools), ["iyi_arac"])
        log = (selfdev.changes_dir() / "GUNLUK.md").read_text("utf-8")
        self.assertIn("bozuk.py", log)
        self.assertIn("yasakli.py", log)

    def test_register_bes_arac_ekler(self):
        reg = FakeRegistry()
        selfdev.register(reg)
        self.assertEqual(sorted(reg.tools), ["add_ability", "list_changes", "modify_source", "read_source", "revert_change"])
        for t in reg.tools.values():
            self.assertEqual(t.parameters["type"], "object")


class GecmisAraclariTesti(Temel):
    def test_listeleme_ve_geri_alma_araci(self):
        self.assertIn("Henüz", selfdev.list_changes({}, None))
        f = self.work / "a.txt"
        f.write_text("A", "utf-8")
        selfdev.apply_files("kaynak", "ilk", "i", "", {f: b"B"})
        out = selfdev.list_changes({"count": 5}, None)
        self.assertIn("#0001", out)
        self.assertIn("ilk", out)
        self.assertIn("geri al", selfdev.revert_change({"id": "1"}, None).lower())
        self.assertEqual(f.read_text("utf-8"), "A")
        self.assertIn("geri alındı", selfdev.list_changes({}, None))

    def test_semalar(self):
        for name, spec in selfdev.SCHEMAS.items():
            self.assertEqual(spec["parameters"]["type"], "object", name)
            self.assertTrue(callable(spec["handler"]), name)
            for req in spec["parameters"].get("required", []):
                self.assertIn(req, spec["parameters"]["properties"], f"{name}.{req}")
        for name in ("add_ability", "modify_source"):
            self.assertIn("KULLANICI", selfdev.SCHEMAS[name]["description"], name)

    def test_kural_dosyasi_ornegi_gecerli(self):
        """Modele verilen örnek eklentinin kendisi taramadan ve doğrulamadan geçmeli."""
        text = (Path(__file__).resolve().parent.parent / "jarvis" / "prompts" / "selfdev_rules.md").read_text("utf-8")
        code = selfdev.extract_code(text.split("Örnek (tam ve geçerli)")[1])
        spec, errs = selfdev.extract_plugin_spec(code)
        self.assertEqual(errs, [])
        self.assertEqual(selfdev.scan_code(code)[0], [])
        self.assertEqual(spec["name"], "kelime_say")

    def test_prompt_kurallari_ve_istegi_icerir(self):
        with mock.patch.object(paths, "PROMPTS_DIR", Path(__file__).resolve().parent.parent / "jarvis" / "prompts"):
            prompt = selfdev.build_prompt("dolar kurunu söyle", ["open_app", "web_search"])
        for needle in ("dolar kurunu söyle", "open_app, web_search", "ASLA istisna fırlatma", "```python"):
            self.assertIn(needle, prompt)


if __name__ == "__main__":
    unittest.main()


class PaketliEklentiTesti(unittest.TestCase):
    """jarvis/eklentiler/ klasörü ve plugins_durum.json."""

    def _kayit(self):
        class R:
            tools: dict = {}

            def add(self, t):
                self.tools[t.name] = t

        r = R()
        r.tools = {}
        return r

    def test_paketli_ve_kullanici_eklentisi_ve_durum(self):
        import json
        import tempfile
        from pathlib import Path
        from unittest import mock

        from jarvis import selfdev

        kod = 'PLUGIN = {"name": "%s", "description": "Deneme eklentisi.", "parameters": {"type": "object", "properties": {}}}\n\n\ndef run(parameters, player=None, session_memory=None):\n    return "%s"\n'
        with tempfile.TemporaryDirectory() as td:
            t = Path(td)
            (t / "k").mkdir()
            (t / "p").mkdir()
            (t / "k" / "ortak.py").write_text(kod % ("ortak", "kullanici"), "utf-8")
            (t / "p" / "ortak.py").write_text(kod % ("ortak", "paket"), "utf-8")
            (t / "p" / "sadece_paket.py").write_text(kod % ("sadece_paket", "p"), "utf-8")
            (t / "p" / "bozuk.py").write_text("PLUGIN = 1\n", "utf-8")
            (t / "p" / "yerlesik.py").write_text(kod % ("yerlesik", "x"), "utf-8")
            reg = self._kayit()
            reg.tools["yerlesik"] = object()
            with mock.patch.object(selfdev, "plugins_dir", return_value=t / "k"), mock.patch.object(selfdev, "bundled_plugins_dir", return_value=t / "p"), mock.patch.object(selfdev.paths, "DATA_DIR", t):
                selfdev.load_plugins(reg)
            durum = json.loads((t / "plugins_durum.json").read_text("utf-8"))
        self.assertEqual({x["ad"] for x in durum["yuklenen"]}, {"ortak", "sadece_paket"})
        self.assertEqual({x["dosya"] for x in durum["atlanan"]}, {"ortak.py", "bozuk.py", "yerlesik.py"})
        self.assertEqual(reg.tools["ortak"].handler()({}, None), "kullanici")
