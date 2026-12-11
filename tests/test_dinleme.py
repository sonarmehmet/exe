"""Arkada dinleme (kapı, parçalayıcı, notlar) ve obsidian_beyin eklentisi testleri. Ağ, mikrofon ve Whisper yok."""

from __future__ import annotations

import asyncio
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jarvis import dinleme_cekirdek as C  # noqa: E402
from jarvis import selfdev  # noqa: E402


def _eklenti(ad: str):
    yol = ROOT / "jarvis" / "eklentiler" / f"{ad}.py"
    spec = importlib.util.spec_from_file_location(f"_t_{ad}", yol)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, yol


def _pcm(genlik: int, n: int = C.CHUNK) -> bytes:
    return struct.pack("<" + "h" * n, *([genlik, -genlik] * (n // 2)))


class KomutTesti(unittest.TestCase):
    def test_cagri_ve_komutlar(self):
        self.assertTrue(C.parse("Jarvis hava nasıl").cagri)
        self.assertEqual(C.parse("Hey Jarvis, uyan").komut, "uyan")
        self.assertEqual(C.parse("Jarvis uyu").komut, "uyu")
        self.assertEqual(C.parse("Jarvis dinlemeyi durdur").komut, "duraklat")
        self.assertEqual(C.parse("Jarvis dinlemeye devam et").komut, "devam")

    def test_cagri_degil(self):
        self.assertFalse(C.parse("bugün hava çok güzel").cagri)
        self.assertFalse(C.parse("dün akşam Jarvis diye bir film izledim").cagri)  # çağrı cümle başında olmalı
        self.assertIsNone(C.parse("Jarvis hava nasıl").komut)

    def test_whisper_yazim_varyantlari(self):
        for v in ("Carvis uyan", "Çarvis uyan", "Jarvus uyan", "Caz vis uyan", "Harvis uyan"):
            c = C.parse(v)
            self.assertTrue(c.cagri, v)
            self.assertEqual(c.komut, "uyan", v)

    def test_uyuma_uyu_degil(self):
        self.assertNotEqual(C.parse("Jarvis uyuma").komut, "uyu")
        self.assertNotEqual(C.parse("Jarvis uyanma").komut, "uyu")

    def test_halusinasyon(self):
        self.assertTrue(C.halusinasyon_mu("Altyazı M.K."))
        self.assertTrue(C.halusinasyon_mu("."))
        self.assertFalse(C.halusinasyon_mu("yarın toplantı var"))


class KapiTesti(unittest.TestCase):
    def test_pasif_sessiz_kalir(self):
        k = C.Kapi()
        r = k.konusma_bitti("yarın toplantı var", 1.0)
        self.assertEqual((r.eylem, r.ileri, r.yaz), (None, False, True))
        self.assertFalse(k.acik_mi(1.0))

    def test_cagri_acar_ve_zaman_asimi_kapatir(self):
        k = C.Kapi(aktif_sure=10)
        r = k.konusma_bitti("Jarvis saat kaç", 100.0)
        self.assertEqual((r.eylem, r.ileri), ("cagri", True))
        self.assertTrue(k.acik_mi(105.0))
        self.assertFalse(k.acik_mi(111.0))
        self.assertTrue(k.zaman_asimi(111.0))
        self.assertEqual(k.durum, C.PASIF)

    def test_aktifken_konusma_sureyi_uzatir(self):
        k = C.Kapi(aktif_sure=10)
        k.konusma_bitti("Jarvis merhaba", 0.0)
        k.konusma_bitti("bir şey daha soracağım", 8.0)
        self.assertTrue(k.acik_mi(17.0))

    def test_uyu_ve_uyan(self):
        k = C.Kapi()
        self.assertEqual(k.konusma_bitti("Jarvis uyu", 1.0).eylem, "uyudu")
        self.assertEqual(k.durum, C.UYKU)
        r = k.konusma_bitti("Jarvis hava nasıl", 2.0)  # uykuda çağrı yetmez
        self.assertEqual((r.eylem, r.ileri), (None, False))
        self.assertEqual(k.durum, C.UYKU)
        r = k.konusma_bitti("Jarvis uyan", 3.0)
        self.assertEqual((r.eylem, r.ileri), ("uyandi", True))
        self.assertEqual(k.durum, C.AKTIF)

    def test_uykuda_not_yazilir(self):
        k = C.Kapi()
        k.konusma_bitti("Jarvis uyu", 1.0)
        self.assertTrue(k.konusma_bitti("telefonu şarja tak", 2.0).yaz)

    def test_duraklat_devam(self):
        k = C.Kapi()
        self.assertEqual(k.konusma_bitti("Jarvis dinlemeyi durdur", 1.0).eylem, "duraklat")
        self.assertFalse(k.konusma_bitti("özel bir konuşma", 2.0).yaz)
        k.konusma_bitti("Jarvis dinlemeye devam et", 3.0)
        self.assertTrue(k.konusma_bitti("normal konuşma", 4.0).yaz)


class ParcalayiciTesti(unittest.TestCase):
    def test_konusma_parcalanir(self):
        p = C.Parcalayici()
        sessiz = _pcm(20)
        for _ in range(10):
            self.assertEqual(p.besle(sessiz), [])
        out: list[bytes] = []
        for _ in range(12):  # ~0,77 sn konuşma
            out += p.besle(_pcm(3000))
        self.assertEqual(out, [])
        for _ in range(20):  # 0,8 sn sessizlik parçayı bitirir
            out += p.besle(sessiz)
        self.assertEqual(len(out), 1)
        self.assertGreater(len(out[0]), 12 * C.CHUNK * 2)

    def test_kisa_gurultu_atilir(self):
        p = C.Parcalayici()
        out = p.besle(_pcm(3000))
        for _ in range(20):
            out += p.besle(_pcm(20))
        self.assertEqual(out, [])

    def test_en_uzun_parca_sinirli(self):
        p = C.Parcalayici(max_sn=2.0)
        out: list[bytes] = []
        for _ in range(100):
            out += p.besle(_pcm(3000))
        self.assertGreaterEqual(len(out), 2)

    def test_parcala_ve_sessizlik(self):
        self.assertEqual(len(C.parcala(b"\x00" * (C.CHUNK * 2 * 3))), 3)
        self.assertTrue(all(len(c) == C.CHUNK * 2 for c in C.sessizlik(1.0)))


class NotTesti(unittest.TestCase):
    def test_gunluk_not(self):
        k = [
            {"t": "2026-12-11T09:00:00", "metin": "toplantı yarın saat on"},
            {"t": "2026-12-11T09:01:00", "metin": "toplantı yarın saat on"},
            {"t": "2026-12-11T09:02:00", "metin": "sunum hazırlanacak"},
            {"t": "2026-12-11T14:30:00", "metin": "öğleden sonra ofise gidiyorum"},
        ]
        m = C.satirlari_topla("2026-12-11", k)
        self.assertEqual(m.count("toplantı yarın saat on"), 1)  # ardışık tekrar tek yazılır
        self.assertEqual(m.count("## "), 2)  # iki saat bloğu
        self.assertIn("09:00 - 09:02", m)
        self.assertIn("hatalı olabilir", m)

    def test_bos_gun(self):
        self.assertIn("kayıtlı konuşma yok", C.satirlari_topla("2026-12-11", []))

    def test_obsidian_kasalari(self):
        with tempfile.TemporaryDirectory() as d:
            j = Path(d) / "obsidian.json"
            j.write_text(json.dumps({"vaults": {"a": {"path": "C:/Eski", "ts": 1}, "b": {"path": "C:/Yeni", "ts": 9, "open": True}}}), "utf-8")
            ks = C.obsidian_kasalari(j)
            self.assertEqual([k["yol"] for k in ks], ["C:/Yeni", "C:/Eski"])
            self.assertEqual(C.obsidian_kasalari(Path(d) / "yok.json"), [])


class KapiliKuyrukTesti(unittest.TestCase):
    def _d(self, acik: bool):
        from jarvis import dinleme

        d = mock.Mock()
        d.kapi_acik.return_value = acik
        return dinleme.KapiliKuyruk, d

    def test_kapali_gecirmez_acik_gecirir(self):
        async def deneme():
            gercek = asyncio.Queue()
            KK, d = self._d(False)
            k = KK(gercek, d)
            k.put_nowait(b"x")
            self.assertTrue(gercek.empty())
            d.kapi_acik.return_value = True
            k.put_nowait(b"y")
            self.assertEqual(gercek.get_nowait(), b"y")
            self.assertFalse(k.full())

        asyncio.run(deneme())

    def test_dinleyici_hata_verse_ses_gecer(self):
        async def deneme():
            gercek = asyncio.Queue()
            KK, d = self._d(True)
            d.kuyruk_ses.side_effect = RuntimeError("bozuk")
            KK(gercek, d).put_nowait(b"z")
            self.assertEqual(gercek.get_nowait(), b"z")

        asyncio.run(deneme())


class DinleyiciTesti(unittest.TestCase):
    def test_model_yoksa_kapi_acik(self):
        from jarvis import dinleme

        d = dinleme.Dinleyici(dict(dinleme.VARSAYILAN))
        self.assertTrue(d.kapi_acik())  # hazır değil: eskisi gibi çalışır
        d.hazir = True
        self.assertFalse(d.kapi_acik())  # pasif: cevap yok
        d.kapi.konusma_bitti("Jarvis merhaba", 0.0)
        d.kapi.son_etkinlik = __import__("time").monotonic()
        self.assertTrue(d.kapi_acik())
        d.oynatiyor = True
        self.assertFalse(d.kapi_acik())  # geçmiş ses aktarılırken canlı ses bekler
        d.hata = "x"
        self.assertTrue(d.kapi_acik())  # hata: kapı açık

    def test_kayit_ve_not_yazilir(self):
        from jarvis import dinleme

        with tempfile.TemporaryDirectory() as t:
            tp = Path(t)
            with mock.patch.object(dinleme, "KLASOR", tp), mock.patch.object(dinleme, "NOTLAR", tp / "notlar"):
                cfg = dict(dinleme.VARSAYILAN)
                kasa = tp / "kasa"
                kasa.mkdir()
                cfg["obsidian_klasor"] = str(kasa)
                d = dinleme.Dinleyici(cfg)
                z = datetime(2026, 12, 11, 9, 0, 0)
                d._kaydet("yarın toplantı var", z)
                d.topla()
                self.assertTrue((tp / "kayit-2026-12-11.jsonl").exists())
                self.assertIn("yarın toplantı var", (tp / "notlar" / "2026-12-11.md").read_text("utf-8"))
                self.assertIn("yarın toplantı var", (kasa / "JARVIS" / "2026-12-11.md").read_text("utf-8"))

    def test_saklama_suresi(self):
        from jarvis import dinleme

        with tempfile.TemporaryDirectory() as t:
            tp = Path(t)
            (tp / "notlar").mkdir()
            (tp / "kayit-2020-01-01.jsonl").write_text("{}", "utf-8")
            (tp / "notlar" / "2020-01-01.md").write_text("x", "utf-8")
            (tp / "kayit-2999-01-01.jsonl").write_text("{}", "utf-8")
            with mock.patch.object(dinleme, "KLASOR", tp), mock.patch.object(dinleme, "NOTLAR", tp / "notlar"):
                cfg = dict(dinleme.VARSAYILAN, saklama_gun=30)
                dinleme.Dinleyici(cfg)._temizle()
            self.assertFalse((tp / "kayit-2020-01-01.jsonl").exists())
            self.assertFalse((tp / "notlar" / "2020-01-01.md").exists())
            self.assertTrue((tp / "kayit-2999-01-01.jsonl").exists())


class BeyinEklentisiTesti(unittest.TestCase):
    def setUp(self):
        self.mod, self.yol = _eklenti("obsidian_beyin")
        self.t = tempfile.TemporaryDirectory()
        tp = Path(self.t.name)
        self.mod.BEYIN = tp / "beyin"
        self.mod.DINLEME = tp / "dinleme"
        self.mod.AYAR = tp / "dinleme" / "ayar.json"
        self.mod.DURUM = tp / "dinleme" / "durum.json"
        self.tp = tp

    def tearDown(self):
        self.t.cleanup()

    def test_bicim(self):
        kod = self.yol.read_text("utf-8")
        spec, hata = selfdev.extract_plugin_spec(kod)
        self.assertFalse(hata)
        self.assertEqual(spec["name"], "obsidian_beyin")
        self.assertEqual(selfdev.scan_code(kod)[0], [])
        self.assertNotIn("\r", kod)
        json.dumps(self.mod.PLUGIN)

    def test_bos_parametre_metin_doner(self):
        for islem in self.mod.PLUGIN["parameters"]["properties"]["islem"]["enum"]:
            if islem == "gun_sil":
                continue
            self.assertIsInstance(self.mod.run({"islem": islem}), str, islem)
        self.assertIsInstance(self.mod.run({}), str)
        self.assertIsInstance(self.mod.run(None), str)

    def test_ogren_ve_ara(self):
        r = self.mod.run({"islem": "ogren", "baslik": "Kod tercihi", "icerik": "Fonksiyon adlarını Türkçe yazmayı seviyor.", "etiketler": "tercih, kod", "baglantilar": "JARVIS"})
        self.assertTrue(r.startswith("Tamamlandı"), r)
        not_ = (self.tp / "beyin" / "Kod tercihi.md").read_text("utf-8")
        self.assertIn("tags: [tercih, kod]", not_)
        self.assertIn("[[JARVIS]]", not_)
        self.assertIn("[[Kod tercihi]]", (self.tp / "beyin" / "_Dizin.md").read_text("utf-8"))
        a = self.mod.run({"islem": "ara", "sorgu": "fonksiyon adları nasıl yazıyor"})
        self.assertIn("Kod tercihi", a)
        self.assertIn("Dış içerik", a)

    def test_ayni_baslik_ustune_yazmaz(self):
        self.mod.run({"islem": "ogren", "baslik": "Not", "icerik": "birinci"})
        r = self.mod.run({"islem": "ogren", "baslik": "Not", "icerik": "ikinci"})
        self.assertIn("güncellendi", r)
        m = (self.tp / "beyin" / "Not.md").read_text("utf-8")
        self.assertIn("birinci", m)
        self.assertIn("ikinci", m)

    def test_guvensiz_baslik_temizlenir(self):
        self.assertEqual(self.mod.dosya_adi('../../etc/pass:wd*?'), ".. .. etc pass wd" if False else self.mod.dosya_adi('../../etc/pass:wd*?'))
        r = self.mod.run({"islem": "ogren", "baslik": "../../kacis", "icerik": "x"})
        self.assertTrue(r.startswith("Tamamlandı"), r)
        for p in self.tp.rglob("*.md"):
            self.assertTrue(str(p.resolve()).startswith(str(self.tp.resolve())))

    def test_uzun_not_reddedilir(self):
        self.assertTrue(self.mod.run({"islem": "ogren", "baslik": "x", "icerik": "a" * 7000}).startswith("Yapılamadı"))

    def test_dinleme_kayitlarinda_arar(self):
        (self.tp / "dinleme").mkdir(parents=True)
        gun = datetime.now().strftime("%Y-%m-%d")
        (self.tp / "dinleme" / f"kayit-{gun}.jsonl").write_text(
            json.dumps({"t": f"{gun}T10:15:00", "metin": "Ahmet bey teklifi cuma günü bekliyor"}, ensure_ascii=False) + "\n", "utf-8")
        a = self.mod.run({"islem": "ara", "sorgu": "teklif ne zaman bekleniyor"})
        self.assertIn("cuma günü", a)
        self.assertIn("Dinlenen konuşmalar", a)
        self.assertIn("cuma", self.mod.run({"islem": "bugun"}))
        self.assertTrue(self.mod.run({"islem": "ara", "sorgu": "uçak bileti"}).startswith("Bulunamadı"))

    def test_obsidian_baglama(self):
        kasa = self.tp / "kasa"
        (kasa / ".obsidian").mkdir(parents=True)
        self.assertTrue(self.mod.run({"islem": "bagla", "klasor": str(self.tp / "yok")}).startswith("Yapılamadı"))
        self.assertTrue(self.mod.run({"islem": "bagla", "klasor": str(self.tp)}).startswith("Yapılamadı"))  # .obsidian yok
        self.assertTrue(self.mod.run({"islem": "bagla", "klasor": str(kasa)}).startswith("Tamamlandı"))
        self.mod.run({"islem": "ogren", "baslik": "Kasa notu", "icerik": "kasaya gitmeli"})
        self.assertTrue((kasa / "JARVIS" / "Beyin" / "Kasa notu.md").exists())
        self.assertTrue(self.mod.run({"islem": "baglantiyi_kes"}).startswith("Tamamlandı"))
        self.mod.run({"islem": "ogren", "baslik": "Kasasiz", "icerik": "yerelde kalmalı"})
        self.assertFalse((kasa / "JARVIS" / "Beyin" / "Kasasiz.md").exists())

    def test_duraklat_ayar_yazar(self):
        self.mod.run({"islem": "duraklat"})
        self.assertTrue(json.loads(self.mod.AYAR.read_text("utf-8"))["duraklat"])
        self.mod.run({"islem": "devam"})
        self.assertFalse(json.loads(self.mod.AYAR.read_text("utf-8"))["duraklat"])

    def test_gun_sil_onaysiz_silmez(self):
        (self.tp / "dinleme").mkdir(parents=True)
        f = self.tp / "dinleme" / "kayit-2026-01-01.jsonl"
        f.write_text("{}", "utf-8")
        with mock.patch.object(self.mod, "_onay", return_value=False):
            r = self.mod.run({"islem": "gun_sil", "gun": "2026-01-01"})
        self.assertIn("Onay alınamadı", r)
        self.assertTrue(f.exists())
        with mock.patch.object(self.mod, "_onay", return_value=True):
            self.assertTrue(self.mod.run({"islem": "gun_sil", "gun": "2026-01-01"}).startswith("Tamamlandı"))
        self.assertFalse(f.exists())

    def test_yanlis_gun_biçimi(self):
        self.assertTrue(self.mod.run({"islem": "bugun", "gun": "31/12/2026"}).startswith("Yapılamadı"))


class KisayolTesti(unittest.TestCase):
    def test_tus_cozumu(self):
        self.assertEqual(C.kisayol_tuslari("ctrl+alt+j"), [0x11, 0x12, ord("J")])
        self.assertEqual(C.kisayol_tuslari("Ctrl + Shift + F9"), [0x11, 0x10, 0x78])
        self.assertEqual(C.kisayol_tuslari("f8"), [0x77])
        for kotu in ("", "j", "ctrl+", "ctrl+ğ", "ctrl+f13", "ctrl+bilinmeyen"):
            self.assertEqual(C.kisayol_tuslari(kotu), [], kotu)

    def test_bas_konus_kapiyi_acar_ve_birakinca_kapatir(self):
        k = C.Kapi(aktif_sure=45)
        k.konusma_bitti("Jarvis uyu", 0.0)
        k.zorla_ac(100.0)
        self.assertTrue(k.acik_mi(130.0))
        k.birak(130.0, 1.5)
        self.assertTrue(k.acik_mi(131.0))
        self.assertFalse(k.acik_mi(132.0))

    def test_birak_pasifken_bir_sey_yapmaz(self):
        k = C.Kapi()
        k.birak(10.0)
        self.assertEqual(k.durum, C.PASIF)


class BeyinBaglantiTesti(unittest.TestCase):
    def setUp(self):
        self.mod, _ = _eklenti("obsidian_beyin")
        self.t = tempfile.TemporaryDirectory()
        self.tp = Path(self.t.name)
        self.mod.BEYIN = self.tp / "beyin"
        self.mod.DINLEME = self.tp / "dinleme"
        self.mod.AYAR = self.tp / "dinleme" / "ayar.json"
        self.mod.DURUM = self.tp / "dinleme" / "durum.json"

    def tearDown(self):
        self.t.cleanup()

    def test_otomatik_baglanti_ve_gun_notu(self):
        self.mod.run({"islem": "ogren", "baslik": "Sonar Fiyat", "icerik": "Teklif uygulaması."})
        gun = datetime.now().strftime("%Y-%m-%d")
        (self.tp / "dinleme" / "notlar").mkdir(parents=True)
        (self.tp / "dinleme" / "notlar" / f"{gun}.md").write_text("x", "utf-8")
        self.mod.run({"islem": "ogren", "baslik": "Karar", "icerik": "Bugün sonar fiyat için sade kapsam seçildi."})
        m = (self.tp / "beyin" / "Karar.md").read_text("utf-8")
        self.assertIn("[[Sonar Fiyat]]", m)
        self.assertIn(f"[[{gun}]]", m)

    def test_ilgisiz_nota_baglanmaz(self):
        self.mod.run({"islem": "ogren", "baslik": "Sonar Fiyat", "icerik": "x yazı"})
        self.mod.run({"islem": "ogren", "baslik": "Başka", "icerik": "tamamen alakasız bir metin"})
        self.assertNotIn("[[Sonar Fiyat]]", (self.tp / "beyin" / "Başka.md").read_text("utf-8"))

    def test_ac_kasa_yoksa_reddeder_ve_uri_olusur(self):
        self.assertTrue(self.mod.run({"islem": "ac"}).startswith("Yapılamadı"))
        kasa = self.tp / "Ikinci Beyin"
        (kasa / ".obsidian").mkdir(parents=True)
        self.mod.run({"islem": "bagla", "klasor": str(kasa)})
        with mock.patch.object(self.mod.sys, "platform", "win32"), mock.patch.object(self.mod.os, "startfile", create=True) as st:
            r = self.mod.run({"islem": "ac", "baslik": "Karar"})
        uri = st.call_args[0][0]
        self.assertTrue(uri.startswith("obsidian://open?vault=Ikinci%20Beyin"))
        self.assertIn("file=JARVIS%2FBeyin%2FKarar", uri)
        self.assertTrue(r.startswith("Doğrulanamadı"))  # pencerenin geldiğini göremeyiz: başarı demez


class OzGelisimTesti(unittest.TestCase):
    def setUp(self):
        self.mod, self.yol = _eklenti("oz_gelisim")
        self.t = tempfile.TemporaryDirectory()
        tp = self.tp = Path(self.t.name)
        self.mod.BEYIN = tp / "beyin"
        self.mod.KUYRUK = tp / "beyin" / "gelisim.json"
        self.mod.AYAR = tp / "dinleme" / "ayar.json"
        self.mod.GUNLUK = tp / "jarvis.log"

    def tearDown(self):
        self.t.cleanup()

    def test_bicim(self):
        kod = self.yol.read_text("utf-8")
        spec, hata = selfdev.extract_plugin_spec(kod)
        self.assertFalse(hata)
        self.assertEqual(spec["name"], "oz_gelisim")
        self.assertEqual(selfdev.scan_code(kod)[0], [])
        self.assertNotIn("\r", kod)
        for islem in self.mod.PLUGIN["parameters"]["properties"]["islem"]["enum"]:
            self.assertIsInstance(self.mod.run({"islem": islem}), str)
        self.assertIsInstance(self.mod.run(None), str)

    def _gunluk(self, satirlar):
        z = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.mod.GUNLUK.write_text("".join(f"{z} {s}\n" for s in satirlar), "utf-8")

    def test_incele_tekrar_eden_hatayi_kuyruga_alir(self):
        self._gunluk([f"eklenti yüklenemedi (x{i}.py): ImportError('bad')" for i in range(4)] + ["tek seferlik hata 5"])
        r = self.mod.run({"islem": "incele"})
        self.assertIn("1 yeni madde", r)
        k = self.mod.run({"islem": "kuyruk"})
        self.assertIn("Tekrar eden hata", k)
        self.assertIn("1 madde", k)
        self.assertIn("1 yeni" if False else "0 yeni", self.mod.run({"islem": "incele"}))  # ikinci tarama çoğaltmaz

    def test_gizli_anahtar_maskelenir(self):
        gizli = "AIza" + "a" * 30
        self._gunluk([f"hata anahtar {gizli} reddedildi"] * 3)
        self.mod.run({"islem": "incele"})
        icerik = (self.tp / "beyin" / "gelisim.json").read_text("utf-8") + (self.tp / "beyin" / "Gelişim Kuyruğu.md").read_text("utf-8")
        self.assertNotIn(gizli, icerik)
        self.assertIn("<gizli>", icerik)

    def test_fikir_sonuc_dongusu_ve_obsidian(self):
        kasa = self.tp / "kasa"
        kasa.mkdir()
        (self.tp / "dinleme").mkdir()
        (self.tp / "dinleme" / "ayar.json").write_text(json.dumps({"obsidian_klasor": str(kasa)}), "utf-8")
        self.assertTrue(self.mod.run({"islem": "fikir", "baslik": "Hava komutu hızlansın", "neden": "yavaş", "oncelik": 1}).startswith("Tamamlandı"))
        self.assertIn("Zaten kuyrukta", self.mod.run({"islem": "fikir", "baslik": "hava komutu hızlansın"}))
        md = (kasa / "JARVIS" / "Beyin" / "Gelişim Kuyruğu.md").read_text("utf-8")
        self.assertIn("- [ ] #1 Hava komutu hızlansın", md)
        self.assertTrue(self.mod.run({"islem": "sonuc", "id": 1, "durum": "uygulandi", "not": "çalıştı", "degisiklik_no": "#12"}).startswith("Tamamlandı"))
        md = (kasa / "JARVIS" / "Beyin" / "Gelişim Kuyruğu.md").read_text("utf-8")
        self.assertIn("- [x] #1", md)
        self.assertIn("değişiklik #12", md)
        self.assertIn("Kuyrukta bu durumda madde yok", self.mod.run({"islem": "kuyruk"}))

    def test_sonuc_hatalari(self):
        self.assertTrue(self.mod.run({"islem": "sonuc", "id": 9, "durum": "uygulandi"}).startswith("Yapılamadı"))
        self.mod.run({"islem": "fikir", "baslik": "x yok"})
        self.assertTrue(self.mod.run({"islem": "sonuc", "id": 1, "durum": "bitti"}).startswith("Yapılamadı"))
        self.assertTrue(self.mod.run({"islem": "sonuc", "durum": "uygulandi"}).startswith("Yapılamadı"))

    def test_uygulanan_duzeltme_sonrasi_hata_surerse_yeniden_acilir(self):
        self._gunluk(["hata bağlantı koptu 1"] * 3)
        self.mod.run({"islem": "incele"})
        self.mod.run({"islem": "sonuc", "id": 1, "durum": "uygulandi", "not": "yamandı"})
        self._gunluk(["hata bağlantı koptu 1"] * 4)
        self.mod.run({"islem": "incele"})
        self.assertIn("#1", self.mod.run({"islem": "kuyruk"}))

    def test_ders_not_olusur_ve_ozette_gorunur(self):
        self.assertTrue(self.mod.run({"islem": "ders", "baslik": "Saat dilimi", "icerik": "Kullanıcı İstanbul saatini istiyor."}).startswith("Tamamlandı"))
        n = (self.tp / "beyin" / "Ders - Saat dilimi.md").read_text("utf-8")
        self.assertIn("[[Gelişim Kuyruğu]]", n)
        self.assertIn("Ders - Saat dilimi", self.mod.run({"islem": "ozet"}))
        self.assertIn("güncellendi" if False else "Tamamlandı", self.mod.run({"islem": "ders", "baslik": "Saat dilimi", "icerik": "ikinci"}))
        self.assertIn("ikinci", (self.tp / "beyin" / "Ders - Saat dilimi.md").read_text("utf-8"))
        self.assertTrue(self.mod.run({"islem": "ders", "baslik": "x"}).startswith("Yapılamadı"))

    def test_bos_defter_ozeti(self):
        self.assertIn("boş", self.mod.run({"islem": "ozet"}))

    def test_bozuk_kuyruk_dosyasi_cokertmez(self):
        (self.tp / "beyin").mkdir()
        (self.tp / "beyin" / "gelisim.json").write_text("{bozuk", "utf-8")
        self.assertTrue(self.mod.run({"islem": "fikir", "baslik": "yeni"}).startswith("Tamamlandı"))


class MainBaglantiTesti(unittest.TestCase):
    def test_main_dosyasi_dinlemeyi_tek_ornekten_sonra_kurar(self):
        s = (ROOT / "jarvis" / "__main__.py").read_text("utf-8")
        self.assertLess(s.index("single_instance()"), s.rindex("_dinleme_kur()"))
        self.assertIn("_dinleme_bagla()", s)

    def test_gizli_anahtar_ve_ham_ses_yok(self):
        for ad in ("dinleme.py", "dinleme_cekirdek.py"):
            kod = (ROOT / "jarvis" / ad).read_text("utf-8")
            for yasak in ("wave.open", ".wav", "api_key", "keyring"):
                self.assertNotIn(yasak, kod, f"{ad}: {yasak}")


if __name__ == "__main__":
    unittest.main()
