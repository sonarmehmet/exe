"""Ekran kart paneli (jarvis/cards.py + ui/hud/cards.js): temizleme, güvenlik, haber ayrıştırma, deste yönetimi, sesle gezinme.

HUD penceresi sahtedir (run_js / evaluate_js kaydeder); gerçek tarayıcı denetimi için tests/ui/cards_ui_check.js.
Çalıştırma (proje kökünden):  python -m unittest discover -s tests -v
"""

import json
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import cards, paths, selfdev  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


class FakeWindow:
    def __init__(self, count=3):
        self.js: list[str] = []
        self.state = {"open": True, "index": 0, "count": count, "title": "T"}
        self.events: list[dict] = []

    def run_js(self, js):
        self.js.append(js)

    def evaluate_js(self, js):
        if "state()" in js:
            return dict(self.state)
        if "drain()" in js:
            e, self.events = self.events, []
            return e
        return None


class Temel(unittest.TestCase):
    def setUp(self):
        self.win = FakeWindow()
        for target, name, value in (
            (cards, "_window", lambda: self.win),
            (cards, "POLL_EVERY", 0.01),
            (cards, "_DECK", None),
        ):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.stop_poll)
        self.opened: list[str] = []
        p = mock.patch.object(cards.webbrowser, "open", side_effect=lambda u: self.opened.append(u) or True)
        p.start()
        self.addCleanup(p.stop)

    def stop_poll(self):
        with cards._lock:
            cards._GEN += 1
        time.sleep(0.05)

    def sample(self, n=3, **extra):
        return [{"title": f"Kart {i + 1}", "body": f"gövde {i + 1}", "url": f"https://ornek.com/{i}", "say": f"Özetle {i}", **extra} for i in range(n)]


class TemizlemeTesti(unittest.TestCase):
    def test_kisa_yollar_dugmeye_donusur(self):
        (c,) = cards.normalize([{"title": "T", "url": "https://a.com/x", "file": "C:/a/b.pdf", "say": "Bunu özetle: x"}])
        kinds = [a["kind"] for a in c["actions"]]
        self.assertEqual(kinds, ["file", "reveal", "url", "say"][: len(kinds)])
        self.assertLessEqual(len(c["actions"]), 4)
        self.assertEqual([a["label"] for a in c["actions"] if a["kind"] == "say"], ["ÖZETLE"])

    def test_gecersizler_elenir(self):
        out = cards.normalize([
            {"body": "başlıksız"}, "metin", None, 5, {"title": ""},
            {"title": "Tamam", "image": "javascript:alert(1)", "url": "javascript:alert(1)"},
            {"title": "Tamam 2", "image": "http://a.com/x.png", "url": "file:///C:/x.exe"},
        ])
        self.assertEqual([c["title"] for c in out], ["Tamam", "Tamam 2"])
        self.assertEqual(out[0]["image"], "")
        self.assertEqual(out[0]["actions"], [])  # javascript: adresi düğme olmaz
        self.assertEqual(out[1]["actions"], [])  # file:// adresi de olmaz
        self.assertEqual(out[1]["image"], "http://a.com/x.png")

    def test_sinirlar(self):
        out = cards.normalize([{"title": "x" * 500, "body": "y" * 9000, "subtitle": "z" * 500} for _ in range(50)])
        self.assertEqual(len(out), cards.MAX_CARDS)
        self.assertLessEqual(len(out[0]["title"]), 160)
        self.assertLessEqual(len(out[0]["body"]), 3000)
        self.assertEqual(cards.normalize("liste değil"), [])

    def test_arac_eylemi_yalniz_guvenilir_ve_guvenli_listede(self):
        act = {"label": "X", "kind": "tool", "name": "web_search", "args": {"query": "a"}}
        evil = {"label": "X", "kind": "tool", "name": "computer_type", "args": {"text": "a"}}
        self.assertEqual(cards.normalize([{"title": "T", "actions": [act]}])[0]["actions"], [])  # model kartında yok
        self.assertEqual(len(cards.normalize([{"title": "T", "actions": [act]}], trusted=True)[0]["actions"]), 1)
        self.assertEqual(cards.normalize([{"title": "T", "actions": [evil]}], trusted=True)[0]["actions"], [])
        for name in ("computer_type", "computer_hotkey", "file_edit", "add_ability", "modify_source", "shell_run", "send_whatsapp_message", "revert_change"):
            self.assertNotIn(name, cards.SAFE_ACTION_TOOLS, name)

    def test_sayfaya_giden_veri_adres_ve_yol_tasimaz(self):
        deck = {"title": "T", "start": 0, "cards": cards.normalize([{"title": "A", "url": "https://gizli.com/x", "file": "C:/gizli/yol.docx", "say": "Sor"}], trusted=True)}
        page = json.dumps(cards._for_page(deck))
        for secret in ("gizli.com", "C:/gizli", "yol.docx"):
            self.assertNotIn(secret, page)
        self.assertIn("Sor", page)  # say metni sayfada: sohbete o gönderilir

    def test_js_cagrisi_guvenli_kacis(self):
        js = cards._call("show", {"title": "</script><script>alert(1)//", "x": "\u2028"})
        self.assertNotIn("</script>", js)
        self.assertNotIn("\u2028", js)


class HaberAyristirmaTesti(unittest.TestCase):
    RSS = """<?xml version="1.0"?><rss version="2.0" xmlns:media="http://search.yahoo.com/mrss/" xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>
      <item><title>Faiz kararı</title><link>https://a.com/1</link>
        <description>&lt;p&gt;Kurul faizi &lt;b&gt;sabit&lt;/b&gt; tuttu.&lt;/p&gt;&lt;img src="https://a.com/i1.jpg"&gt;</description>
        <media:content url="https://a.com/m1.jpg" medium="image"/>
        <pubDate>Sat, 05 Dec 2026 10:00:00 +0300</pubDate></item>
      <item><title>Sadece enclosure</title><link>https://a.com/2</link><description>Özet 2</description>
        <enclosure url="https://a.com/e2.jpg" type="image/jpeg" length="1"/></item>
      <item><title>Linksiz</title><description>x</description></item>
      <item><description>başlıksız</description></item>
    </channel></rss>""".encode()

    def test_rss(self):
        items = cards.parse_feed(self.RSS, "Kaynak")
        self.assertEqual([i["title"] for i in items], ["Faiz kararı", "Sadece enclosure", "Linksiz"])
        first = items[0]
        self.assertEqual(first["summary"], "Kurul faizi sabit tuttu.")  # HTML temizlendi
        self.assertEqual(first["link"], "https://a.com/1")
        self.assertEqual(first["source"], "Kaynak")
        self.assertEqual(first["when"].utcoffset(), timedelta(hours=3))
        self.assertEqual(items[1]["image"], "https://a.com/e2.jpg")
        self.assertEqual(items[2]["link"], "")

    def test_media_content_ozeti_ezmez(self):
        # Gerçek hata: metni boş <media:content url=...> öğesi özeti boş metinle eziyordu
        items = cards.parse_feed(self.RSS, "K")
        self.assertTrue(items[0]["summary"])
        self.assertIn("a.com", items[0]["image"])

    def test_rdf_dw_bicimi(self):
        rdf = """<?xml version="1.0"?><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#" xmlns="http://purl.org/rss/1.0/" xmlns:dc="http://purl.org/dc/elements/1.1/">
          <item><title>DW haberi</title><link>https://dw.com/1</link><description>DW özeti</description><dc:date>2026-12-05T08:00:00Z</dc:date></item></rdf:RDF>""".encode()
        (i,) = cards.parse_feed(rdf, "DW")
        self.assertEqual((i["title"], i["link"], i["summary"]), ("DW haberi", "https://dw.com/1", "DW özeti"))
        self.assertEqual(i["when"], datetime(2026, 12, 5, 8, 0, tzinfo=timezone.utc))

    def test_atom(self):
        atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Atom</title><link href="https://x.com/a"/><summary>Özet</summary><updated>2026-12-05T08:00:00+00:00</updated></entry></feed>""".encode()
        (i,) = cards.parse_feed(atom, "A")
        self.assertEqual((i["title"], i["link"], i["summary"]), ("Atom", "https://x.com/a", "Özet"))

    def test_bozuk_xml_ve_tehlikeli_adresler(self):
        self.assertEqual(cards.parse_feed(b"<rss><item", "X"), [])
        self.assertEqual(cards.parse_feed(b"", "X"), [])
        bad = b"<rss><channel><item><title>T</title><link>javascript:alert(1)</link><enclosure url='file:///c/x.png' type='image/png'/></item></channel></rss>"
        (i,) = cards.parse_feed(bad, "X")
        self.assertEqual((i["link"], i["image"]), ("", ""))

    def test_temizleme_ve_sure(self):
        self.assertEqual(cards.clean_html("a<br>b &amp; c<script>x</script>"), "a\nb & cx")
        self.assertTrue(cards.clean_html("x" * 2000, 100).endswith("…"))
        now = datetime(2026, 12, 5, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(cards.ago(now - timedelta(minutes=5), now), "5 dk önce")
        self.assertEqual(cards.ago(now - timedelta(hours=3), now), "3 sa önce")
        self.assertEqual(cards.ago(now - timedelta(days=2), now), "2 gün önce")
        self.assertEqual(cards.ago(None, now), "")
        self.assertEqual(cards.ago(now + timedelta(hours=1), now), "")


class HaberToplamaTesti(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(paths, "DATA_DIR", Path(self.tmp.name))
        p.start()
        self.addCleanup(p.stop)

    def item(self, title, mins, summary="", src="K"):
        return {"title": title, "summary": summary, "link": "https://a.com/" + title[:3], "when": datetime.now(timezone.utc) - timedelta(minutes=mins), "image": "", "source": src}

    def test_siralama_tekillestirme_ve_hata_bildirimi(self):
        data = {"A": ([self.item("Eski haber", 90), self.item("Yeni haber", 5)], ""), "B": ([self.item("YENİ haber!", 6, src="B")], ""), "C": ([], "ConnectionError")}

        def fetch(name, url):
            items, err = data[name]
            return (name, items, err)

        with mock.patch.object(cards, "feeds_for", return_value=[("A", "https://a"), ("B", "https://b"), ("C", "https://c")]):
            items, failed = cards.collect_news("genel", "", 10, fetch=fetch)
        self.assertEqual([i["title"] for i in items], ["Yeni haber", "Eski haber"])  # yeniden eskiye, yinelenen başlık tek
        self.assertEqual(failed, ["C"])

    def test_konu_suzgeci_ve_adet(self):
        items = [self.item(f"Haber {i}", i, "deprem" if i % 2 else "spor") for i in range(1, 9)]
        with mock.patch.object(cards, "feeds_for", return_value=[("A", "u")]):
            got, _ = cards.collect_news("genel", "Deprem", 3, fetch=lambda n, u: (n, items, ""))
        self.assertEqual(len(got), 3)
        self.assertTrue(all("deprem" in i["summary"] for i in got))

    def test_hepsi_cokerse_bos_doner(self):
        with mock.patch.object(cards, "feeds_for", return_value=[("A", "u"), ("B", "v")]):
            got, failed = cards.collect_news("genel", "", 5, fetch=lambda n, u: (n, [], "Timeout"))
        self.assertEqual((got, sorted(failed)), ([], ["A", "B"]))

    def test_kategori_cozumleme(self):
        r = cards.resolve_category
        self.assertEqual(r("", "spor"), ("spor", ""))
        self.assertEqual(r("spor", ""), ("spor", ""))
        self.assertEqual(r("futbol", ""), ("spor", ""))
        self.assertEqual(r("dolar", ""), ("ekonomi", ""))
        self.assertEqual(r("Galatasaray", ""), ("genel", "Galatasaray"))
        self.assertEqual(r("Galatasaray", "genel"), ("genel", "Galatasaray"))
        self.assertEqual(r("deprem", "spor"), ("spor", "deprem"))
        self.assertEqual(r("", ""), ("genel", ""))

    def test_kullanici_kaynaklari(self):
        (paths.DATA_DIR / "cards_sources.json").write_text(json.dumps({"spor": [{"ad": "Benim", "url": "https://benim.com/rss"}, {"ad": "kötü", "url": "ftp://x"}]}))
        self.assertEqual(cards.feeds_for("spor"), [("Benim", "https://benim.com/rss")])
        self.assertEqual(cards.feeds_for("genel"), cards.DEFAULT_FEEDS["genel"])  # tanımsız kategori varsayılana döner
        (paths.DATA_DIR / "cards_sources.json").write_text("{bozuk")
        self.assertEqual(cards.feeds_for("spor"), cards.DEFAULT_FEEDS["spor"])
        (paths.DATA_DIR / "cards_sources.json").write_text(json.dumps({"spor": [{"ad": "x", "url": "ftp://x"}]}))
        self.assertEqual(cards.feeds_for("spor"), cards.DEFAULT_FEEDS["spor"])  # hiç geçerli adres yoksa varsayılan

    def test_varsayilan_adresler_http(self):
        for cat, feeds in cards.DEFAULT_FEEDS.items():
            self.assertTrue(feeds, cat)
            for name, url in feeds:
                self.assertTrue(url.startswith("https://"), (cat, name))

    def test_kartlara_cevirme(self):
        (c,) = cards.news_to_cards([self.item("Başlık", 5, "Özet")])
        self.assertEqual((c["title"], c["body"], c["url"]), ("Başlık", "Özet", "https://a.com/Baş"))
        self.assertIn("5 dk önce", c["subtitle"])
        self.assertIn("Başlık", c["say"])


class DesteTesti(Temel):
    def test_present_sayfaya_gonderir_ve_cumle_doner(self):
        msg = cards.present("HABERLER", self.sample(3))
        self.assertIn("3 kart", msg)
        self.assertIn("Kart 1", msg)
        self.assertEqual(len(self.win.js), 1)
        self.assertIn("JarvisCards.show(", self.win.js[0])
        self.assertNotIn("ornek.com", self.win.js[0])  # adresler sayfaya gitmez
        self.assertEqual(len(cards._DECK["cards"]), 3)

    def test_bos_ve_pencere_yok(self):
        self.assertIn("bulunamadı", cards.present("T", [{"body": "başlıksız"}]))
        with mock.patch.object(cards, "_window", lambda: None):
            self.assertIn("açılamadı", cards.present("T", self.sample(2)))

    def test_start_sinirlanir(self):
        cards.present("T", self.sample(3), start=99)
        self.assertEqual(cards._DECK["start"], 2)

    def test_yoklama_dugme_olayini_isler_ve_kapaninca_biter(self):
        cards.present("T", self.sample(2))
        self.win.events = [{"t": "action", "card": 1, "action": 0}]
        time.sleep(0.2)
        self.assertEqual(self.opened, ["https://ornek.com/1"])  # url eylemi Python'daki kopyadan bulundu
        self.assertTrue(any("toast" in j for j in self.win.js))
        self.win.events = [{"t": "close"}]
        time.sleep(0.15)
        n = len(self.win.js)
        self.win.events = [{"t": "action", "card": 0, "action": 0}]
        time.sleep(0.15)
        self.assertEqual(self.opened, ["https://ornek.com/1"])  # kapandıktan sonra olay işlenmez
        self.assertEqual(len(self.win.js), n)

    def test_yeni_deste_eski_yoklamayi_durdurur(self):
        cards.present("A", self.sample(2))
        gen_a = cards._GEN
        cards.present("B", self.sample(2))
        self.assertGreater(cards._GEN, gen_a)
        self.win.events = [{"t": "action", "card": 0, "action": 0}]
        time.sleep(0.2)
        self.assertEqual(len(self.opened), 1)  # iki yoklama iş parçacığı olsa olay iki kez işlenirdi

    def test_bozuk_olaylar_zarar_vermez(self):
        cards.present("T", self.sample(2))
        self.win.events = ["x", {"t": "action", "card": "a", "action": None}, {"t": "action", "card": 99, "action": 0}, {"t": "action", "card": 0, "action": 99}, {"t": "action", "card": -1, "action": 0}]
        time.sleep(0.15)
        self.assertEqual(self.opened, [])


class EylemTesti(Temel):
    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def present(self, cs, trusted=False):
        with mock.patch.object(cards.threading.Thread, "start", lambda self_: None):  # yoklama gerekmez
            cards.present("T", cs, trusted=trusted)

    def test_dosya_ac_ve_tehlikeli_tur(self):
        ok, exe = self.dir / "a.pdf", self.dir / "x.exe"
        ok.write_bytes(b"x")
        exe.write_bytes(b"x")
        self.present([{"title": "a", "file": str(ok)}, {"title": "b", "actions": [{"label": "AÇ", "kind": "file", "path": str(exe)}]}])
        with mock.patch.object(cards, "_open_path") as op, mock.patch.object(cards, "_reveal") as rv:
            self.assertIn("a.pdf açıldı", cards.run_action(0, 0))
            op.assert_called_once()
            self.assertIn("Klasörde", cards.run_action(0, 1))
            rv.assert_called_once()
            op.reset_mock()
            self.assertIn("Güvenlik", cards.run_action(1, 0))  # .exe açılmaz
            op.assert_not_called()

    def test_olmayan_dosya(self):
        self.present([{"title": "a", "file": str(self.dir / "yok.pdf")}])
        with mock.patch.object(cards, "_open_path") as op:
            self.assertIn("bulunamadı", cards.run_action(0, 0))
            op.assert_not_called()

    def test_arac_eylemi_guvenli_listeden_calisir(self):
        calls = []
        fake_reg = types.SimpleNamespace(call=lambda name, args, ctx: (calls.append((name, args)) or ("Aranıyor.", True)))
        fake_tools = types.SimpleNamespace(registry=fake_reg, ToolContext=lambda: object())
        self.present([{"title": "a", "actions": [{"label": "ARA", "kind": "tool", "name": "web_search", "args": {"query": "deprem"}}]}], trusted=True)
        with mock.patch.dict(sys.modules, {"jarvis.tools": fake_tools}):
            self.assertEqual(cards.run_action(0, 0), "Aranıyor.")
        self.assertEqual(calls, [("web_search", {"query": "deprem"})])

    def test_say_sayfaya_yaptirilir(self):
        self.present([{"title": "a", "say": "Özetle"}])
        self.assertEqual(cards.run_action(0, 0), "")
        self.assertIn("activate(0,0)", self.win.js[-1])

    def test_deste_yok_ya_da_indeks_disi(self):
        self.assertEqual(cards.run_action(0, 0), "")
        self.present([{"title": "a", "url": "https://x.com"}])
        for c, a in ((5, 0), (0, 5), (-1, 0), (0, -1)):
            self.assertEqual(cards.run_action(c, a), "")
        self.assertEqual(self.opened, [])

    def test_eylem_cokerse_cumle_doner(self):
        self.present([{"title": "a", "url": "https://x.com"}])
        with mock.patch.object(cards.webbrowser, "open", side_effect=RuntimeError("tarayıcı yok")):
            self.assertIn("tamamlanamadı", cards.run_action(0, 0))


class SesleGezinmeTesti(Temel):
    def setUp(self):
        super().setUp()
        with mock.patch.object(cards.threading.Thread, "start", lambda self_: None):
            cards.present("T", [
                {"title": "Birinci", "subtitle": "Kaynak 1", "body": "Birinci gövde", "url": "https://a.com/1", "say": "Özetle 1"},
                {"title": "İkinci", "body": "İkinci gövde"},
                {"title": "Üçüncü", "url": "https://a.com/3"},
            ])
        self.win.js.clear()

    def ctl(self, action, **kw):
        return cards.tool_control({"action": action, **kw}, None)

    def test_sonraki_onceki_sinirlari(self):
        self.assertIn("2/3: İkinci", self.ctl("next"))
        self.assertIn("move(1)", self.win.js[-1])
        self.win.state["index"] = 2
        self.assertIn("Son karttasın", self.ctl("next"))
        self.win.state["index"] = 0
        self.assertIn("İlk karttasın", self.ctl("prev"))
        self.win.state["index"] = 1
        self.assertIn("1/3: Birinci", self.ctl("prev"))
        self.assertIn("move(-1)", self.win.js[-1])

    def test_kullanici_elle_kaydirdiysa_gercek_konum_esas(self):
        self.win.state["index"] = 1  # kullanıcı elle ikinciye geldi
        self.assertIn("3/3: Üçüncü", self.ctl("next"))

    def test_git_ilk_son(self):
        self.assertIn("3/3: Üçüncü", self.ctl("goto", index=3))
        self.assertIn("goto(2)", self.win.js[-1])
        self.assertIn("3/3: Üçüncü", self.ctl("goto", index=99))  # aralık dışı sınırlanır
        self.assertIn("1/3: Birinci", self.ctl("first"))
        self.assertIn("3/3: Üçüncü", self.ctl("last"))

    def test_oku_ve_liste(self):
        out = self.ctl("read")
        for needle in ("1/3", "Birinci", "Kaynak 1", "Birinci gövde"):
            self.assertIn(needle, out)
        self.assertEqual(self.ctl("list"), "1) Birinci; 2) İkinci; 3) Üçüncü")

    def test_ac_url_say_ve_eylemsiz_kart(self):
        self.assertEqual(self.ctl("open"), "Tarayıcıda açıldı.")
        self.assertEqual(self.opened, ["https://a.com/1"])
        self.assertIn("soruldu", self.ctl("open", button=2))  # ÖZETLE düğmesi
        self.assertIn("activate(0,1)", self.win.js[-1])
        self.win.state["index"] = 1
        self.assertIn("eylem yok", self.ctl("open"))

    def test_kapat_bilinmeyen_ve_panel_yok(self):
        self.assertIn("kapatıldı", self.ctl("close"))
        self.assertIn("close()", self.win.js[-1])
        self.assertIn("Bilinmeyen", self.ctl("uçur"))
        self.win.state["open"] = False  # kullanıcı Esc ile kapattı
        self.assertIn("açık bir kart paneli yok", self.ctl("next"))

    def test_turkce_eylem_adlari(self):
        self.assertIn("2/3", self.ctl("sonraki"))
        self.win.state["index"] = 1
        self.assertIn("1/3", self.ctl("önceki"))
        self.win.state["index"] = 0
        self.assertIn("Birinci", self.ctl("oku"))


class AracTesti(Temel):
    def test_show_cards_json_metni_kabul_eder(self):
        with mock.patch.object(cards.threading.Thread, "start", lambda self_: None):
            msg = cards.tool_show({"title": "SEÇENEKLER", "cards": json.dumps(self.sample(2))}, None)
        self.assertIn("2 kart", msg)
        self.assertIn("kart", cards.tool_show({"title": "T", "cards": "bozuk json"}, None))

    def test_news_araci(self):
        items = [{"title": f"Haber {i}", "summary": "s", "link": "https://a.com/x", "when": datetime.now(timezone.utc), "image": "", "source": "K"} for i in range(4)]
        with mock.patch.object(cards, "collect_news", return_value=(items, ["Bozuk"])), mock.patch.object(cards.threading.Thread, "start", lambda self_: None):
            msg = cards.tool_news({"category": "spor", "count": 4}, None)
        self.assertIn("4 kart", msg)
        self.assertIn("HABERLER · SPOR", msg)
        self.assertIn("1 kaynağa ulaşılamadı", msg)

    def test_news_bos_donerse_hata_cumlesi(self):
        with mock.patch.object(cards, "collect_news", return_value=([], ["A", "B"])):
            msg = cards.tool_news({"category": "spor"}, None)
        self.assertTrue(any(m in msg.lower() for m in ("bulunamadı", "alınamadı", "açılamadı")), msg)


class DosyaKartiTesti(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def touch(self, rel, age_s=0, data=b"x"):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        t = time.time() - age_s
        import os

        os.utime(p, (t, t))
        return p

    def test_en_yeniler_once_ve_gurultu_elenir(self):
        self.touch("eski.txt", 1000)
        self.touch("yeni.docx", 1)
        self.touch("orta.pdf", 100)
        self.touch("~$gecici.docx", 0)
        self.touch("desktop.ini", 0)
        self.touch("indirilen.crdownload", 0)
        self.touch(".gizli", 0)
        self.touch("derin/a/b/c/cok_derin.txt", 0)  # 2 seviyeden derin: taranmaz
        names = [p.name for p in cards.recent_files([self.root], 10)]
        self.assertEqual(names, ["yeni.docx", "orta.pdf", "eski.txt"])

    def test_sorgu_ve_adet(self):
        for i in range(6):
            self.touch(f"rapor{i}.txt", i)
        self.touch("baska.txt", 0)
        got = cards.recent_files([self.root], 3, "RAPOR")
        self.assertEqual([p.name for p in got], ["rapor0.txt", "rapor1.txt", "rapor2.txt"])
        self.assertEqual(cards.recent_files([self.root / "yok"], 3), [])

    def test_kartlar_calistirilabilirde_ac_dugmesi_yok(self):
        a, b = self.touch("a.pdf"), self.touch("kurulum.exe")
        ca, cb = cards.files_to_cards([a, b])
        self.assertEqual([x["kind"] for x in ca["actions"]], ["file", "reveal", "say"])
        self.assertEqual([x["kind"] for x in cb["actions"]], ["reveal", "say"])
        self.assertEqual(ca["badge"], "PDF")
        self.assertTrue(ca["meta"])

    def test_boyut_bicimi(self):
        self.assertEqual(cards._size(512), "512 B")
        self.assertEqual(cards._size(2048), "2.0 KB")
        self.assertEqual(cards._size(5 * 1024 * 1024), "5.0 MB")


class KayitVeEntegrasyonTesti(unittest.TestCase):
    def test_semalar(self):
        self.assertEqual(sorted(cards.SCHEMAS), ["cards_control", "news_cards", "recent_files_cards", "show_cards"])
        for name, spec in cards.SCHEMAS.items():
            self.assertEqual(spec["parameters"]["type"], "object", name)
            self.assertTrue(callable(spec["handler"]), name)
            for req in spec["parameters"].get("required", []):
                self.assertIn(req, spec["parameters"]["properties"], f"{name}.{req}")
        items = cards.SCHEMAS["show_cards"]["parameters"]["properties"]["cards"]["items"]
        self.assertEqual(items["required"], ["title"])
        # modelin kartlarında araç eylemi alanı yok (yalnızca url / file / say)
        self.assertNotIn("actions", items["properties"])
        self.assertNotIn("tool", items["properties"])

    def test_register(self):
        added = []
        fake_reg_mod = types.SimpleNamespace(Tool=lambda **kw: types.SimpleNamespace(**kw))
        with mock.patch.dict(sys.modules, {"jarvis.tools": types.SimpleNamespace(), "jarvis.tools.registry": fake_reg_mod}):
            cards.register(types.SimpleNamespace(add=added.append))
        self.assertEqual(sorted(t.name for t in added), ["cards_control", "news_cards", "recent_files_cards", "show_cards"])
        for t in added:
            self.assertIs(t.mac, t.win)  # iki platformda da

    def test_eklentiler_cards_kullanabilir(self):
        code = (
            'PLUGIN = {"name": "ornek_kart", "description": "Örnek bir kart gösterir, test için."}\n'
            "from jarvis import cards\n"
            "def run(parameters, player=None, session_memory=None):\n"
            '    return cards.present("T", [{"title": "A"}])\n'
        )
        self.assertEqual(selfdev.scan_code(code)[0], [])
        self.assertTrue(selfdev.scan_code("from jarvis import settings")[0])  # öteki iç modüller hâlâ yasak

    def test_baglantilar(self):
        index = (ROOT / "jarvis/ui/hud/index.html").read_text("utf-8")
        self.assertIn('href="cards.css"', index)
        self.assertIn('src="cards.js"', index)
        self.assertLess(index.index('src="hud.js"'), index.index('src="cards.js"'))  # cards.js, hud.js'in send()'ini kullanır
        init = (ROOT / "jarvis/tools/__init__.py").read_text("utf-8")
        self.assertIn("_cards.register(registry)", init)
        base = (ROOT / "jarvis/prompts/base.md").read_text("utf-8")
        for name in cards.SCHEMAS:
            self.assertIn(name, base)

    def test_js_sozdizimi(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node yok")
        r = subprocess.run([node, "--check", str(ROOT / "jarvis/ui/hud/cards.js")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_js_guvenlik_kurallari(self):
        js = (ROOT / "jarvis/ui/hud/cards.js").read_text("utf-8")
        self.assertNotIn("innerHTML", js)  # yazılar yalnızca textContent ile basılır
        self.assertNotIn("eval(", js)
        self.assertIn("img.src = c.image", js)  # (geçmişte unutulmuştu: resimler hiç görünmüyordu)
        self.assertIn("^https?:", js)


if __name__ == "__main__":
    unittest.main()
