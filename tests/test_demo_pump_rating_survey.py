"""Offline checks of sim/demo-pump-integration/rating_survey.py (#957)."""
import re
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "sim"))
from harness.modload import load_module  # noqa: E402

S = load_module(REPO / "sim/demo-pump-integration/rating_survey.py", "sim_dpi_survey")


class DemoPumpRatingSurveyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.extraction, cls.nodes = S.extraction_and_nodes()

    def test_every_mos_instance_of_the_extraction_is_probed(self):
        devices = S.mos_devices(self.extraction)
        raw = (REPO / "layout/demo_analog/pex/extracted.spice").read_text()
        found = re.findall(r" [np]fet_0[36]v[03] ", raw.replace("\n+", " "))
        self.assertEqual(len(devices), len(found))
        self.assertEqual(len(devices), S.MOS_COUNT)
        lines, index = S.probes(devices)
        for dev in devices:
            for pair in S.M.DL.MOS_PAIRS:
                self.assertIn((dev["pins"][pair[0]].lower(), dev["pins"][pair[1]].lower()), index)
        self.assertEqual(sum(line.startswith(".meas") for line in lines), 2 * len(index))

    def test_deck_applies_only_the_case_bias(self):
        for case, (vpp, drive, vbd, _why) in S.CASES.items():
            with self.subTest(case=case):
                deck = S.build_deck(case, "nominal", "models", self.extraction, self.nodes)
                self.assertIn(f"VVPP_EXT vpp_src 0 DC {vpp:.4f}", deck)
                self.assertIn(f".param bd_ebd={vbd / S.M.C1_TOX:.6e}", deck)
                expected = {"ride": "BVDDH vddh", "vdd": "EVDDH vddh"}.get(drive, "VVDDH vddh 0 DC")
                selector = [line for line in deck.splitlines() if " vddh 0 " in line][0]
                self.assertTrue(selector.startswith(expected), selector)
                self.assertNotIn("charge_pump_hv", deck)

    def test_a_missing_measurement_is_an_error(self):
        devices = S.mos_devices(self.extraction)
        with self.assertRaises(KeyError):
            S.summarize({}, devices)

    def test_over_rating_grades_each_device_against_its_own_class(self):
        devices = {"a": {"rating_v": 6.0, "peaks_v": {"ds": 6.5}},
                   "b": {"rating_v": 3.3, "peaks_v": {"gs": 3.2}}}
        self.assertEqual(S.over_rating(devices), [(0.5, "a", "ds", 6.5)])


if __name__ == "__main__":
    unittest.main()
