import json
import unittest
from unittest import mock

from jarvis import cards, forms


class SayiTesti(unittest.TestCase):
    def test_turkce_sayilar(self):
        self.assertEqual(forms.parse_number("1.250,5"), 1250.5)
        self.assertEqual(forms.parse_number("12,5"), 12.5)
        self.assertEqual(forms.parse_number("1,250.5"), 1250.5)
        self.assertEqual(forms.parse_number("1.250.000"), 1250000.0)
        for bad in ("", "abc", "nan", "inf", "1e5", "--3"):
            self.assertIsNone(forms.parse_number(bad), bad)


class DogrulamaTesti(unittest.TestCase):
    def test_zorunlu_ve_sinir(self):
        _, err = forms.clean_values("isi_pompasi", {"zone": "3"})
        self.assertIn("gerekli", err)
        _, err = forms.clean_values("isi_pompasi", {"area_m2": "-5"})
        self.assertIn("arasında", err)
        _, err = forms.clean_values("isi_pompasi", {"area_m2": "120", "zone": "99"})
        self.assertIn("seçenek", err)

    def test_gecerli(self):
        v, err = forms.clean_values("isi_pompasi", {"area_m2": "120", "zone": "3", "insulation": "orta", "fazlalik": "x"})
        self.assertEqual(err, "")
        self.assertEqual(v, {"area_m2": 120.0, "zone": "3", "insulation": "orta"})

    def test_bilinmeyen_form(self):
        self.assertIn("Bilinmeyen", forms.submit("yok", {})[0])

    def test_onceden_doldurma_gecersizi_atar(self):
        spec = forms.page_spec("isi_pompasi", {"area_m2": 120, "zone": 9, "insulation": "iyi"})
        vals = {f["name"]: f["value"] for f in spec["fields"]}
        self.assertEqual(vals["area_m2"], "120")
        self.assertEqual(vals["zone"], "3")  # 9 geçersiz → varsayılan kalır
        self.assertEqual(vals["insulation"], "iyi")

    def test_sayfaya_arac_adi_gitmez(self):
        spec = forms.page_spec("kombi")
        self.assertNotIn("tool", json.dumps(spec))
        self.assertNotIn("quick_estimate", json.dumps(spec))


class HesapTesti(unittest.TestCase):
    def test_isi_pompasi(self):
        text, ok = forms.submit("isi_pompasi", {"area_m2": "120", "zone": "3", "insulation": "orta"})
        self.assertTrue(ok, text)
        self.assertIn("kW", text)

    def test_kombi_il_ile(self):
        text, ok = forms.submit("kombi", {"area_m2": "100", "city": "Erzurum"})
        self.assertTrue(ok, text)
        self.assertIn("-21", text)

    def test_isi_kaybi_eksik_eleman(self):
        text, ok = forms.submit("isi_kaybi", {"city": "Ankara", "wall_u": "0.5"})
        self.assertFalse(ok)
        self.assertIn("alanı", text)
        text, ok = forms.submit("isi_kaybi", {"city": "Ankara", "wall_u": "0.5", "wall_a": "30", "volume_m3": "60"})
        self.assertTrue(ok, text)
        self.assertIn("W", text)

    def test_birim(self):
        text, ok = forms.submit("birim", {"value": "10", "from": "kw", "to": "kcal/h"})
        self.assertTrue(ok, text)
        self.assertIn("8", text)

    def test_her_form_ornek_degerle_calisir(self):
        samples = {
            "isi_pompasi": {"area_m2": "100"}, "kombi": {"area_m2": "100"}, "klima": {"area_m2": "20"}, "sicak_su": {"power_kw": "24"},
            "kaskad": {"load_kw": "300"}, "isi_kaybi": {"outdoor_c": "-3", "wall_u": "0.6", "wall_a": "25"},
            "radyator": {"heat_loss_w": "1200", "catalog_w_at_dt50": "1000"}, "boru_capi": {"flow_m3h": "10"},
            "basinc_kaybi": {"flow_m3h": "10", "dn": "50", "length_m": "30"}, "pompa": {"flow_m3h": "10", "head_m": "15"},
            "genlesme": {"system_volume_l": "500", "max_temp": "80", "fill_pressure_bar": "1.5", "max_pressure_bar": "3"},
            "kanal": {"airflow_m3h": "2000"}, "sprinkler": {"hazard": "oh1"}, "iklim": {"city": "Ankara"}, "birim": {"value": "1"},
        }
        self.assertEqual(set(samples), set(forms.FORMS))
        for fid, vals in samples.items():
            text, ok = forms.submit(fid, vals)
            self.assertTrue(ok, f"{fid}: {text}")


class KartTesti(unittest.TestCase):
    def test_model_kartinda_form_yok(self):
        out = cards.normalize([{"title": "x", "form": {"id": "kombi"}}], trusted=False)
        self.assertNotIn("form", out[0])

    def test_guvenilir_kartta_form_var_bilinmeyen_atilir(self):
        out = cards.normalize([forms.form_card("kombi"), {"title": "y", "form": {"id": "olmayan"}}], trusted=True)
        self.assertEqual(out[0]["form"]["id"], "kombi")
        self.assertNotIn("form", out[1])

    def test_model_form_eylemi_veremez(self):
        out = cards.normalize([{"title": "x", "actions": [{"label": "A", "kind": "form", "id": "kombi"}]}], trusted=False)
        self.assertEqual(out[0]["actions"], [])

    def test_menu_kartlari_acilir(self):
        out = cards.normalize(forms.menu_cards(), trusted=True)
        self.assertEqual(len(out), len(forms.FORMS))
        self.assertTrue(all(c["actions"][0]["kind"] == "form" for c in out))

    def test_submit_sonucu_karta_yazilir(self):
        calls = []
        with mock.patch.object(cards, "_run", side_effect=lambda js: calls.append(js) or True):
            cards.present("T", [forms.form_card("klima")], trusted=True)
            cards._GEN += 1  # yoklama iş parçacığı kendiliğinden bitsin
            txt = cards.run_submit(0, {"area_m2": "20"})
        self.assertIn("BTU", txt)
        self.assertTrue(any("JarvisCards.result(0," in c for c in calls))
        self.assertEqual(cards._DECK["cards"][0]["result"], txt)

    def test_sayfadan_gecersiz_deger_reddedilir(self):
        with mock.patch.object(cards, "_run", return_value=True):
            cards.present("T", [forms.form_card("klima")], trusted=True)
            cards._GEN += 1
            txt = cards.run_submit(0, {"area_m2": "abc"})
        self.assertIn("sayı", txt)

    def test_sesle_doldur_ve_hesapla(self):
        calls = []
        with mock.patch.object(cards, "_run", side_effect=lambda js: calls.append(js) or True):
            cards.present("T", [forms.form_card("klima")], trusted=True)
            cards._GEN += 1
            with mock.patch.object(cards, "_eval", return_value={"open": True, "index": 0}):
                self.assertIn("dolduruldu", cards.tool_control({"action": "fill", "field": "area_m2", "value": "25"}, None))
                self.assertIn("alan", cards.tool_control({"action": "fill", "field": "yok", "value": "1"}, None))
                self.assertIn("sayı", cards.tool_control({"action": "fill", "field": "area_m2", "value": "abc"}, None))
                self.assertIn("Hesaplan", cards.tool_control({"action": "calculate"}, None))
        self.assertTrue(any("setField(0,\"area_m2\",\"25\")" in c for c in calls))
        self.assertTrue(any("JarvisCards.submit(0)" in c for c in calls))

    def test_open_form_arac(self):
        with mock.patch.object(cards, "_run", return_value=True):
            msg = forms.tool_form({"form": "ısı pompası", "values": '{"area_m2": 120}'}, None)
            cards._GEN += 1
        self.assertIn("formu ekranda", msg)
        self.assertIn("area_m2", msg)
        self.assertIn("bulunamadı", forms.tool_form({"form": "uçak motoru"}, None))


if __name__ == "__main__":
    unittest.main()
