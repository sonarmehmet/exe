"""Mekanik tesisat hesapları (jarvis/mep.py): formüller bağımsız elle hesaplarla ve bilinen değerlerle karşılaştırılır.
Çalıştırma (proje kökünden):  python -m unittest discover -s tests -v
"""

import math
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jarvis import mep  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
call = lambda fn, **kw: fn(kw, None)  # noqa: E731


class SuOzellikleriTesti(unittest.TestCase):
    def test_bilinen_degerler(self):
        self.assertAlmostEqual(mep.water_density(4), 1000.0, delta=0.01)
        self.assertAlmostEqual(mep.water_density(20), 998.2, delta=0.1)
        self.assertAlmostEqual(mep.water_density(80), 971.8, delta=0.3)
        self.assertAlmostEqual(mep.water_viscosity(20) * 1000, 1.002, delta=0.01)
        self.assertAlmostEqual(mep.water_viscosity(60) * 1000, 0.466, delta=0.01)

    def test_surtunme_katsayisi(self):
        self.assertAlmostEqual(mep.friction_factor(1000, 0.001), 0.064)  # laminer 64/Re
        # Colebrook ile iç tutarlılık: Swamee-Jain %2 içinde
        for re, rr in ((1e4, 1e-3), (1e5, 5e-4), (1e6, 1e-4)):
            f = mep.friction_factor(re, rr)
            x = 1 / math.sqrt(f)
            colebrook = -2 * math.log10(rr / 3.7 + 2.51 * x / re)
            self.assertAlmostEqual(x, colebrook, delta=0.02 * x)

    def test_darcy_elle_hesap(self):
        r = mep.darcy_drop(10 / 3600, 53.0, 100.0, 0.045, 20.0, k_sum=5.0)
        v = (10 / 3600) / (math.pi * 0.053**2 / 4)
        self.assertAlmostEqual(r["v"], v)
        dyn = 998.2336 * v * v / 2
        expect = r["f"] / 0.053 * dyn * 100 + 5 * dyn
        self.assertAlmostEqual(r["dp_pa"], expect, delta=1)
        self.assertTrue(250 < r["pa_per_m"] < 450)  # DN50, 10 m³/h: yaklaşık 0,3 kPa/m (çizelgelerle uyumlu)

    def test_hazen_williams(self):
        # 1000 L/dk, DN100 Sch40 (iç 102,3), C=120 -> yaklaşık 0,005 bar/m (hız ~2 m/s)
        self.assertAlmostEqual(mep.hazen_williams_bar_per_m(1000, 102.3, 120), 0.00504, delta=0.0002)
        self.assertGreater(mep.hazen_williams_bar_per_m(1000, 102.3, 100), mep.hazen_williams_bar_per_m(1000, 102.3, 120))  # C düşük -> kayıp yüksek


class BoruTesti(unittest.TestCase):
    def test_boru_boyutlandirma(self):
        msg = call(mep._pipe_size, flow_m3h=10)
        self.assertIn("Öneri: DN50", msg)
        self.assertIn("hız sınırı 1,5", msg)
        self.assertIn("ön boyutlandırma", msg)

    def test_guc_ve_delta_t(self):
        # 80 kW, ΔT 20 -> 3,43 m³/h @ 70 °C ~ 3,5 m³/h
        q, desc = mep.flow_m3s({"power_kw": 80, "delta_t": 20, "temp": 70})
        self.assertAlmostEqual(q * 3600, 80000 / (4186 * 20) / mep.water_density(70) * 3600, places=6)
        self.assertAlmostEqual(q * 3600, 3.52, delta=0.05)
        self.assertIn("delta_t", call(mep._pipe_size, power_kw=80))  # ΔT yoksa sorar
        self.assertIn("Debi bulunamadı", call(mep._pipe_size))

    def test_birim_donusumleri_tutarli(self):
        a = mep.flow_m3s({"flow_m3h": 36})[0]
        self.assertAlmostEqual(a, mep.flow_m3s({"flow_lps": 10})[0])
        self.assertAlmostEqual(a, mep.flow_m3s({"flow_lpm": 600})[0])

    def test_turkce_sayi_girdisi(self):
        self.assertIn("DN50", call(mep._pipe_size, flow_m3h="10,0"))

    def test_hiz_siniri_ve_kullanim(self):
        self.assertIn("DN65", call(mep._pipe_size, flow_m3h=10, max_velocity=1.0))
        self.assertIn("hız sınırı 6", call(mep._pipe_size, flow_m3h=100, usage="sprinkler"))
        self.assertIn("bilinen bir kullanım değil", call(mep._pipe_size, flow_m3h=10, usage="uçak"))
        self.assertIn("seçenek bulunamadı", call(mep._pipe_size, flow_m3h=100000, max_velocity=1))

    def test_malzemeler(self):
        self.assertIn("PPR PN20", call(mep._pipe_size, flow_m3h=2, material="ppr"))
        self.assertIn("Bakır", call(mep._pipe_size, flow_m3h=1, material="bakır"))
        self.assertIn("bilinen bir boru türü değil", call(mep._pipe_size, flow_m3h=2, material="beton"))

    def test_basinc_kaybi(self):
        msg = call(mep._pressure_drop, flow_m3h=10, dn=50, length_m=100, k_sum=5)
        for needle in ("hız 1,26", "toplam kayıp", "kPa", "bar", "mSS", "K toplamı 5"):
            self.assertIn(needle, msg)
        # eşdeğer boy, aynı etkiyi verir
        m2 = call(mep._pressure_drop, flow_m3h=10, dn=50, length_m=100, equivalent_length_m=10)
        self.assertIn("110 m", m2)
        self.assertIn("Hız yüksek", call(mep._pressure_drop, flow_m3h=20, dn=40, length_m=10))
        self.assertIn("DN55 bu boru türünde yok", call(mep._pressure_drop, flow_m3h=10, dn=55, length_m=10))

    def test_hatali_girdiler_cokertmez(self):
        for fn, kw in ((mep._pressure_drop, {"flow_m3h": 10, "dn": 50}), (mep._pressure_drop, {"flow_m3h": 10, "dn": 50, "length_m": -5}),
                       (mep._pressure_drop, {"flow_m3h": -3, "dn": 50, "length_m": 5}), (mep._pipe_size, {"flow_m3h": "abc"}),
                       (mep._pipe_size, {"flow_m3h": 10, "temp": 150}), (mep._pump_calc, {"flow_m3h": 10}), (mep._pump_calc, {"flow_m3h": 10, "head_m": 20, "efficiency": 5}),
                       (mep._expansion_tank, {}), (mep._expansion_tank, {"system_volume_l": 100, "max_temp": 80, "fill_pressure_bar": 3, "max_pressure_bar": 2}),
                       (mep._sprinkler_calc, {"action": "uç"}), (mep._sprinkler_calc, {"hazard": "xx"}), (mep._duct_size, {}), (mep._duct_size, {"airflow_m3h": 100, "velocity_ms": 99})):
            msg = fn(kw, None).lower()
            self.assertTrue(any(m in msg for m in ("yapılamadı", "bulunamadı", "geçersiz", "bilinmeyen", "olmalı")), (kw, msg))
            self.assertNotIn("traceback", msg)


class PompaTankTesti(unittest.TestCase):
    def test_pompa_elle_hesap(self):
        # 20 m³/h, 25 mSS: P = ρ g Q H = 998,2·9,80665·(20/3600)·25 = 1,36 kW
        msg = call(mep._pump_calc, flow_m3h=20, head_m=25)
        self.assertIn("hidrolik güç 1,36 kW", msg)
        self.assertIn("mil gücü 2,27 kW", msg)
        self.assertIn("standart motor 3 kW", msg)
        self.assertIn("varsayım", msg)
        # bar ile aynı sonuç
        bar = 25 * mep.water_density(20) * mep.G / 1e5
        self.assertIn("hidrolik güç 1,36 kW", call(mep._pump_calc, flow_m3h=20, head_bar=bar))

    def test_motor_serisi(self):
        self.assertEqual(mep.motor_size(2.61), 3)
        self.assertEqual(mep.motor_size(3.0), 3)
        self.assertEqual(mep.motor_size(0.1), 0.18)
        self.assertIsNone(mep.motor_size(10000))

    def test_genlesme_tanki(self):
        msg = call(mep._expansion_tank, system_volume_l=500, max_temp=80, fill_pressure_bar=1.5, max_pressure_bar=3)
        self.assertIn("genleşme 2,88%", msg)  # 10 -> 80 °C
        self.assertIn("≈ 46 L", msg)
        # daha geniş basınç aralığı tankı küçültür
        small = call(mep._expansion_tank, system_volume_l=500, max_temp=80, fill_pressure_bar=1.0, max_pressure_bar=6)
        self.assertIn("≈ 24 L", small)


class SprinklerTesti(unittest.TestCase):
    def test_talep(self):
        msg = call(mep._sprinkler_calc, action="demand", hazard="oh1", k_factor=80)
        self.assertIn("360 L/dk", msg)  # 5 mm/dk × 72 m²
        self.assertIn("≈ 6 baş", msg)
        self.assertIn("0,56 bar", msg)  # (60/80)^2
        self.assertIn("teyit et", msg)  # tipik değer uyarısı
        m = call(mep._sprinkler_calc, action="demand", density_mm_min=10, area_m2=100)
        self.assertIn("1.000 L/dk", m)
        self.assertNotIn("tipik", m)  # kullanıcı değer verdiyse sınıf uyarısı yok
        self.assertIn("LH".lower(), call(mep._sprinkler_calc, hazard="LH").lower().replace("hafif (lh)", "lh"))

    def test_baş_basinci(self):
        self.assertIn("0,56 bar", call(mep._sprinkler_calc, action="head_pressure", k_factor=80, flow_lpm=60))
        self.assertIn("80 L/dk", call(mep._sprinkler_calc, action="head_pressure", k_factor=80, pressure_bar=1))  # q = K√p

    def test_boru_kaybi(self):
        msg = call(mep._sprinkler_calc, action="pipe_loss", flow_lpm=1000, dn=100, length_m=50)
        self.assertIn("hız 2,03 m/s", msg)
        self.assertIn("0,249 bar", msg)  # 0,004986 × 50 (elle hesap)
        self.assertIn("6 m/s üstü", call(mep._sprinkler_calc, action="pipe_loss", flow_lpm=3000, dn=100, length_m=10))


class KanalTesti(unittest.TestCase):
    def test_yuvarlak_ve_dikdortgen(self):
        msg = call(mep._duct_size, airflow_m3h=3000, height_mm=300, total_pressure_pa=400)
        self.assertIn("Ø500 mm", msg)
        self.assertIn("750×300", msg)
        self.assertIn("mil gücü 0,56 kW", msg)  # 0,8333 · 400 / 0,6
        self.assertIn("0,75 kW", msg)
        # dikdörtgenin eşdeğer çapı yuvarlak çapı karşılar
        de = 1.3 * (750 * 300) ** 0.625 / (750 + 300) ** 0.25
        self.assertGreaterEqual(de, 440)

    def test_kucuk_debi(self):
        self.assertIn("Ø", call(mep._duct_size, airflow_m3h=100))


class KabaKuralTesti(unittest.TestCase):
    """Değerler teknikmuhendis.com sayfalarındaki örneklerle karşılaştırılır."""

    def test_kombi_site_ornekleri(self):
        m = call(mep._quick_estimate, kind="kombi", area_m2=140, ceiling_m=2.7, condition="yalitimli_korunakli")
        self.assertIn("378 m³", m)
        self.assertIn("9.072 kcal/h", m)
        self.assertIn("10,5 kW", m)
        m = call(mep._quick_estimate, kind="kombi", area_m2=140, condition="yalitimsiz_acik")
        self.assertIn("17.388 kcal/h", m)
        self.assertIn("20,2 kW", m)
        self.assertIn("24 kW", m)

    def test_kombi_dis_sicaklik_olcegi_ve_pay(self):
        warm = call(mep._quick_estimate, kind="kombi", area_m2=100, outdoor_temp=0)  # (20-0)/32 = 0,625 oran
        cold = call(mep._quick_estimate, kind="kombi", area_m2=100)
        self.assertIn("15 kcal/h·m³", warm)
        self.assertIn("24 kcal/h·m³", cold)
        self.assertIn("%10 paylı", call(mep._quick_estimate, kind="kombi", area_m2=100, margin_pct=10))
        self.assertIn("aşıyor", call(mep._quick_estimate, kind="kombi", area_m2=500, condition="yalitimsiz_acik"))

    def test_isi_pompasi_tablosu(self):
        m = call(mep._quick_estimate, kind="isi_pompasi", area_m2=120, zone=2, insulation="orta")
        self.assertIn("90 W/m²", m)
        self.assertIn("10,8 kW", m)  # site örneği: 120 × 90 = 10.800 W
        self.assertIn("60 W/m²", call(mep._quick_estimate, kind="isi_pompasi", area_m2=100, zone=1, insulation="iyi"))
        self.assertIn("150 W/m²", call(mep._quick_estimate, kind="isi_pompasi", area_m2=100, zone=5, insulation="kotu"))
        self.assertIn("1-5", call(mep._quick_estimate, kind="isi_pompasi", area_m2=100, zone=9))

    def test_klima_btu(self):
        m = call(mep._quick_estimate, kind="klima_btu", area_m2=20)
        self.assertIn("10.000 BTU/h", m)  # 20 m² × 500
        self.assertIn("12.000 BTU/h (3,5 kW)", m)  # site: 20 m² -> 12.000 BTU
        self.assertIn("2,6 kW", call(mep._quick_estimate, kind="klima_btu", area_m2=18))  # 9.000 BTU ≈ 2,6 kW

    def test_sicak_su_site_tablosu(self):
        for kw, lpm in ((24, "9,8"), (30, "12,3"), (35, "14,3")):
            self.assertIn(f"{lpm} L/dk", call(mep._quick_estimate, kind="sicak_su", power_kw=kw))

    def test_boyler_denge_kaskad(self):
        self.assertIn("120-150 L", call(mep._quick_estimate, kind="boyler"))
        self.assertIn("DN150", call(mep._quick_estimate, kind="denge_kabi", pipe_dn=50))
        self.assertIn("= 4 kazan", call(mep._quick_estimate, kind="kaskad", load_kw=400))  # 400 / 115 -> 4
        self.assertIn("1725", call(mep._quick_estimate, kind="kaskad", load_kw=2000).replace(".", ""))  # 15 × 115
        self.assertIn("kind", call(mep._quick_estimate, kind="uçak"))

    def test_hatali_girdi(self):
        for kw in ({"kind": "kombi"}, {"kind": "kombi", "area_m2": 100, "condition": "x"}, {"kind": "kombi", "area_m2": 100, "outdoor_temp": -90}, {"kind": "kaskad"}, {"kind": "klima_btu", "area_m2": -4}):
            msg = mep._quick_estimate(kw, None).lower()
            self.assertTrue(any(m in msg for m in ("yapılamadı", "olmalı")), (kw, msg))


class RadyatorIsiKaybiTesti(unittest.TestCase):
    def test_radyator_elle_hesap(self):
        # 70/50, oda 20 -> ΔT 40; E = 1200·(40/50)^1,3 = 897,7 W/m; 1500·1,1 = 1650 W -> 1,84 m
        m = call(mep._radiator_calc, heat_loss_w=1500, catalog_w_at_dt50=1200)
        self.assertIn("ΔT=40 K", m)
        self.assertIn("898 W/m", m)
        self.assertIn("1,84 m", m)
        e = 1200 * (40 / 50) ** 1.3
        self.assertAlmostEqual(1650 / e, 1.838, places=2)

    def test_dilim_ve_coklu_mahal(self):
        m = call(mep._radiator_calc, rooms=[{"name": "Salon", "q_w": 2200}, {"name": "Yatak", "q_w": 1100, "room_c": 22}], catalog_w_at_dt50=95, unit="dilim", supply_c=55, return_c=45)
        self.assertIn("ΔT=30 K", m)
        self.assertIn("ΔT=28 K", m)  # mahalin kendi oda sıcaklığı
        self.assertIn("Salon: 2.200 W → 2.420 W", m)
        self.assertIn("dilim", m)
        import json

        self.assertIn("Salon", call(mep._radiator_calc, rooms=json.dumps([{"name": "Salon", "q_w": 1000}]), catalog_w_at_dt50=800))

    def test_radyator_katalog_degeri_uydurmaz(self):
        self.assertIn("catalog_w_at_dt50", call(mep._radiator_calc, heat_loss_w=1000))
        for kw in ({"heat_loss_w": 1000, "catalog_w_at_dt50": 800, "return_c": 80}, {"heat_loss_w": 1000, "catalog_w_at_dt50": 800, "room_c": 70}, {"heat_loss_w": 1000, "catalog_w_at_dt50": 800, "n": 3}, {"heat_loss_w": -5, "catalog_w_at_dt50": 800}):
            self.assertTrue(any(w in mep._radiator_calc(kw, None) for w in ("yapılamadı", "olmalı")), kw)

    def test_isi_kaybi_elle_hesap(self):
        m = call(mep._heat_loss, outdoor_c=-3, elements=[{"name": "Dış duvar", "u": 0.5, "area_m2": 12}, {"name": "Pencere", "u": 2.4, "area_m2": 3}], volume_m3=40, air_changes_per_h=0.5, surcharge_pct=10)
        self.assertIn("0,5×12×23 = 138 W", m)
        self.assertIn("2,4×3×23 = 166 W", m)
        self.assertIn("İletim 304 W (zamlı 334 W)", m)
        self.assertIn("= 156 W", m)  # 0,34·0,5·40·23
        self.assertIn("toplam 490 W", m)
        self.assertIn("emniyet dahil", call(mep._heat_loss, outdoor_c=-3, elements=[{"u": 1, "area_m2": 10}], safety_pct=10))

    def test_isi_kaybi_ozel_dt_ve_hata(self):
        m = call(mep._heat_loss, outdoor_c=-10, elements=[{"name": "Komşu duvar", "u": 1.0, "area_m2": 10, "dt": 5}])
        self.assertIn("50 W", m)  # 1·10·5
        for kw in ({}, {"outdoor_c": -3}, {"outdoor_c": 25, "elements": [{"u": 1, "area_m2": 1}]}, {"outdoor_c": -3, "elements": [{"u": 0, "area_m2": 1}]}, {"outdoor_c": -3, "elements": [{"u": 1, "area_m2": "x"}]}):
            self.assertTrue(any(w in mep._heat_loss(kw, None) for w in ("yapılamadı", "gerekli")), kw)


class KanalHatTesti(unittest.TestCase):
    def test_hat_elle_hesap(self):
        m = call(mep._duct_pressure, sections=[{"flow_m3h": 3000, "shape": "kutu", "w_cm": 60, "h_cm": 30, "length_m": 20, "zeta_sum": 1.5}, {"flow_m3h": 1500, "d_cm": 35, "length_m": 10}], equipment_pa=120)
        v = 3000 / 3600 / 0.18
        self.assertIn(f"v={str(round(v, 2)).replace('.', ',')}", m)
        self.assertIn("ek parça 19,3 Pa", m)  # ζ·ρv²/2 = 1,5 · 1,2 · 4,63² / 2
        self.assertIn("toplam 171 Pa", m)  # (35,6 + 120) · 1,10
        self.assertIn("17,5 mmSS", m)

    def test_kanal_hatasi(self):
        for kw in ({}, {"sections": [{"flow_m3h": 0, "length_m": 5, "d_cm": 30}]}, {"sections": [{"flow_m3h": 100, "length_m": 5}]}, {"sections": [{"flow_m3h": 100, "length_m": 5, "shape": "kutu", "w_cm": 30}]}, {"sections": [{"flow_m3h": 100, "length_m": 5, "d_cm": 20}], "equipment_pa": -5}):
            self.assertTrue(any(w in mep._duct_pressure(kw, None) for w in ("yapılamadı", "gerekli")), kw)


class BirimTesti(unittest.TestCase):
    def test_bilinen_donusumler(self):
        for args, expect in (
            (dict(value=100, **{"from": "kW"}, to="kcal/h"), "85.984,5228"), (dict(value=1, **{"from": "TR"}, to="kW"), "3,5169"), (dict(value=12000, **{"from": "BTU/h"}, to="kW"), "3,5169"),
            (dict(value=1, **{"from": "bar"}, to="mSS"), "10,1972"), (dict(value=10, **{"from": "mmSS"}, to="Pa"), "98,0665"), (dict(value=36, **{"from": "m3/h"}, to="L/s"), "10"),
            (dict(value=1, **{"from": "kWh"}, to="MJ"), "3,6"), (dict(value=1, **{"from": "inç"}, to="mm"), "25,4"),
        ):
            self.assertIn(expect, call(mep._unit_convert, **args), args)

    def test_hatali_birim(self):
        self.assertIn("çevrilemedi", call(mep._unit_convert, value=1, **{"from": "kW"}, to="bar"))  # farklı tür
        self.assertIn("çevrilemedi", call(mep._unit_convert, value=1, **{"from": "xyz"}, to="kW"))
        self.assertIn("çevrilemedi", call(mep._unit_convert, **{"from": "kW"}, to="W"))  # sayı yok

    def test_tersi_ayni_sayiyi_verir(self):
        q = 123.456
        for cat, table in mep.UNITS.items():
            for a_, b_ in ((u, v) for u in table for v in table if u != v):
                there = q * table[a_] / table[b_]
                back = there * table[b_] / table[a_]
                self.assertAlmostEqual(back, q, places=6)


class IlIklimTesti(unittest.TestCase):
    def test_tablo_butunlugu(self):
        from jarvis import climate_tr as ct

        self.assertEqual(len(ct.CITIES), 80)
        for c in ct.CITIES.values():
            self.assertEqual(c["winter_c"] % 3, 0, c["name"])  # TS 2164 tasarım sıcaklıkları 3'ün katları
            self.assertTrue(-30 <= c["winter_c"] <= 5, c["name"])
            self.assertTrue(c["summer_wet_c"] <= c["summer_dry_c"], c["name"])  # yaş termometre kuru termometreyi aşamaz
            self.assertTrue(0 <= c["altitude_m"] < 2500 and 35 < c["latitude"] < 43, c["name"])

    def test_bilinen_il_degerleri(self):
        from jarvis import climate_tr as ct

        for name, winter in (("Ankara", -12), ("İstanbul", -3), ("Kars", -27), ("Antalya", 3), ("Erzurum", -21), ("İzmir", 0), ("Sivas", -18)):
            self.assertEqual(ct.lookup(name)["winter_c"], winter, name)
        self.assertEqual(ct.lookup("Ankara")["altitude_m"], 895)

    def test_turkce_karakter_ve_buyuk_kucuk_harf(self):
        from jarvis import climate_tr as ct

        for q in ("istanbul", "ISTANBUL", "İstanbul", "Istanbul", " İstanbul "):
            self.assertEqual(ct.lookup(q)["name"], "İstanbul", q)
        for q, n in (("igdir", "Iğdır"), ("IĞDIR", "Iğdır"), ("sanliurfa", "Şanlıurfa"), ("Diyarbakir", "Diyarbakır"), ("canakkale", "Çanakkale"), ("kirklareli", "Kırklareli")):
            self.assertEqual(ct.lookup(q)["name"], n, q)
        self.assertIsNone(ct.lookup("düzce"))  # tabloda yok
        self.assertIsNone(ct.lookup(""))
        self.assertIsNone(ct.lookup("kir"))  # Kırıkkale / Kırklareli / Kırşehir: belirsiz, tahmin etme

    def test_arac_ve_hesaplara_baglanti(self):
        m = call(mep._city_climate, city="şanlıurfa")
        self.assertIn("-6 °C", m)
        self.assertIn("43 °C", m)
        self.assertIn("bulunamadı", call(mep._city_climate, city="Düzce"))
        h = call(mep._heat_loss, city="Erzurum", elements=[{"name": "Duvar", "u": 0.5, "area_m2": 10}])
        self.assertIn("ΔT=41 K", h)  # 20 - (-21)
        self.assertIn("205 W", h)
        self.assertIn("Erzurum", h)
        self.assertIn("-12", call(mep._heat_loss, city="Erzurum", outdoor_c=-12, elements=[{"u": 1, "area_m2": 1}]))  # açık değer şehri geçersiz kılar
        self.assertIn("ya da şehir", call(mep._heat_loss, elements=[{"u": 1, "area_m2": 1}]))
        k = call(mep._quick_estimate, kind="kombi", area_m2=100, city="Antalya")
        self.assertIn("dış 3 °C", k)
        self.assertIn("bulunamadı", call(mep._quick_estimate, kind="kombi", area_m2=100, city="Atlantis"))


class KayitTesti(unittest.TestCase):
    def test_semalar_ve_kayit(self):
        self.assertEqual(sorted(mep.SCHEMAS), ["city_climate", "duct_pressure", "duct_size", "expansion_tank", "heat_loss", "pipe_size", "pressure_drop", "pump_calc", "quick_estimate", "radiator_calc", "sprinkler_calc", "unit_convert"])
        for name, spec in mep.SCHEMAS.items():
            self.assertEqual(spec["parameters"]["type"], "object", name)
            for req in spec["parameters"].get("required", []):
                self.assertIn(req, spec["parameters"]["properties"], f"{name}.{req}")
        added = []
        fake = types.SimpleNamespace(Tool=lambda **kw: types.SimpleNamespace(**kw))
        with mock.patch.dict(sys.modules, {"jarvis.tools": types.SimpleNamespace(), "jarvis.tools.registry": fake}):
            mep.register(types.SimpleNamespace(add=added.append))
        self.assertEqual(len(added), 12)

    def test_baglantilar(self):
        self.assertIn("_mep.register(registry)", (ROOT / "jarvis/tools/__init__.py").read_text("utf-8"))
        base = (ROOT / "jarvis/prompts/base.md").read_text("utf-8")
        for name in mep.SCHEMAS:
            self.assertIn(name, base)

    def test_tablo_tutarliligi(self):
        for key, mat in mep.PIPES.items():
            ids = list(mat["id"].values())
            self.assertEqual(ids, sorted(ids), key)  # çap büyüdükçe iç çap büyür
            self.assertTrue(all(i > 0 for i in ids))


if __name__ == "__main__":
    unittest.main()
