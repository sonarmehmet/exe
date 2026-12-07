"""Geri derlemede bozulmuş ve elle düzeltilmiş yerlerin testi.

Çalıştırma (proje kökünden):  python -m unittest discover -s tests -v
"""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


class EkTesti(unittest.TestCase):
    """brand._suffix: parantez hatası ve eksik 'ins' eki."""

    def test_ekler(self):
        from jarvis import brand

        s = lambda t, c: brand.suffixed(t, c, upper_case=False)
        self.assertEqual(s("Mehmet", "gen"), "Mehmet'in")
        self.assertEqual(s("Mehmet", "ins"), "Mehmet'le")
        self.assertEqual(s("Mehmet", "abl"), "Mehmet'ten")
        self.assertEqual(s("Ali", "gen"), "Ali'nin")
        self.assertEqual(s("Ali", "ins"), "Ali'yle")
        self.assertEqual(s("Ali", "dat"), "Ali'ye")


class SesEfektiTesti(unittest.TestCase):
    """audio.fx.RoboticFX: varsayılan değerler yoktu, for_persona('robotic') hata veriyordu."""

    def test_robotik(self):
        import numpy as np
        from jarvis.audio import fx

        efekt = fx.for_persona("robotic")
        pcm = (np.random.default_rng(0).standard_normal(1600) * 3000).astype(np.int16).tobytes()
        self.assertEqual(len(efekt.process(pcm)), len(pcm))


class GundemTesti(unittest.TestCase):
    def test_soon_tum_gun_olmayanlar(self):
        from jarvis import agenda

        snap = {"events": [
            {"all_day": True, "start_ts": 1000},
            {"all_day": False, "start_ts": 1100},
            {"all_day": False, "start_ts": 5000},
        ]}
        sonuc = agenda.soon(snap, within=300, now=1000)
        self.assertEqual([e["start_ts"] for e in sonuc], [1100])

    def test_snapshot_force_yeniler(self):
        from jarvis import agenda

        cagri = []
        with mock.patch.object(agenda, "_events", lambda: cagri.append("e") or []), \
             mock.patch.object(agenda, "_reminders", lambda: []):
            agenda.snapshot(force=True)
            agenda.snapshot(force=True)
        self.assertEqual(len(cagri), 2)


class GuncellemeTesti(unittest.TestCase):
    def test_schedule_swap_yeni_surumu_kopyalar(self):
        from jarvis import updates

        with tempfile.TemporaryDirectory() as d, mock.patch.object(updates.subprocess, "Popen"):
            updates.CACHE = Path(d)
            updates.schedule_swap(Path("/yeni/JARVIS.app"), Path("/Uygulamalar/JARVIS.app"))
            betik = (Path(d) / "kur.sh").read_text(encoding="utf-8")
        self.assertIn("ditto /yeni/JARVIS.app /Uygulamalar/JARVIS.app", betik)
        self.assertNotIn("ditto /Uygulamalar/JARVIS.app.eski", betik)


class HakkindaTesti(unittest.TestCase):
    def test_yapimci_ve_kredi(self):
        from jarvis import about

        self.assertEqual(about.CREATOR, "Mehmet Sonar")
        kredi = [i["who"] for g in about.CREDITS for i in g["items"]]
        self.assertIn("Alp Ünlü", kredi)  # özgün yapımcı kredisi korunmalı
        self.assertTrue(about.asked("seni kim yaptı?"))
        self.assertTrue(about.other_person("Alp'e WhatsApp'tan yaz"))
        self.assertFalse(about.asked("hava nasıl"))


if __name__ == "__main__":
    unittest.main()
