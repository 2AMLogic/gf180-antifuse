"""Offline unit tests for sim/demo-pump-integration (#639)."""

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim/demo-pump-integration"))
import run_experiment as pi  # noqa: E402


class DemoPumpIntegrationTests(unittest.TestCase):
    def test_vendored_pump_netlist_matches_pinned_sha256(self):
        self.assertTrue(pi.PUMP_NETLIST.is_file())
        digest = hashlib.sha256(pi.PUMP_NETLIST.read_bytes()).hexdigest()
        self.assertEqual(digest, pi.PUMP_PROVENANCE["sha256"])
        text = pi.PUMP_NETLIST.read_text()
        self.assertIn(".subckt charge_pump_hv vdd vss en vout pgood", text)

    def test_render_matrix_produces_40_decks_and_valid_request(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            req = pi.render_matrix(td)
            self.assertEqual(len(req["decks"]), len(pi.BENCHES) * len(pi.SENTINELS))
            self.assertEqual(len(req["decks"]), 40)
            self.assertEqual(req["backend"], "batch")
            self.assertEqual(req["models"]["pdk"], "gf180mcuD")
            self.assertGreaterEqual(req["batch"]["capacity_wait_s"], 600)
            for d in req["decks"]:
                deck_path = td / d["deck"]
                self.assertTrue(deck_path.is_file(), d["id"])
                deck_text = deck_path.read_text()
                self.assertNotIn("../", deck_text, "klt sim forbids parent-dir includes")
                for inc in d["inputs"]:
                    self.assertTrue((td / inc).is_file(), (d["id"], inc))

    def test_parse_log_and_summarize_roles(self):
        sample = """
        vpp_pre = 8.57132
        leg_mx_sw_db = 8.736
        leg_mn_sw_db = -0.12
        leg_mx_sw_gs = 0.05
        leg_mn_sw_gs = -8.50
        leg_mx_cl_db = 3.47
        leg_mn_cl_db = 0.0
        """
        parsed = pi.parse_log(sample)
        self.assertAlmostEqual(parsed["vpp_pre"], 8.57132)
        roles = pi.summarize_roles({
            "leg_mx_sw_db_f0": 8.736, "leg_mn_sw_db_f0": -0.12,
            "leg_mx_sw_gs_f0": 0.05, "leg_mn_sw_gs_f0": -8.50,
            "leg_mx_cl_db_f0": 3.47, "leg_mn_cl_db_f0": 0.0,
        })
        self.assertEqual(roles["sw"]["worst_pair"], "db")
        self.assertTrue(roles["sw"]["over_limit"])
        self.assertEqual(roles["cl"]["worst_pair"], "db")
        self.assertTrue(roles["cl"]["over_limit"])

    def test_committed_record_matches_renderer_and_provenance(self):
        self.assertTrue(pi.RECORD_JSON.is_file(), "committed pump-integration.json missing")
        self.assertTrue(pi.RECORD_MD.is_file(), "committed pump-integration.md missing")
        rec = json.loads(pi.RECORD_JSON.read_text())
        self.assertEqual(rec["schema"], "demo-pump-integration/1")
        self.assertEqual(rec["vendored_pump_sha256"], pi.PUMP_PROVENANCE["sha256"])
        self.assertEqual(rec["extracted_analog_sha256"], pi.sha256_file(pi.DL.EXTRACTED))
        self.assertEqual(rec["execution"]["unit_count"], 40)
        self.assertEqual(rec["execution"]["passed_count"], 40)
        self.assertEqual(pi.RECORD_MD.read_text(), pi.render_markdown(rec))
        # Backfeed at 10 V must be measured and exceed 50 uA across every sentinel (ungated shunt clamp)
        for corner in pi.SENTINELS:
            bf = rec["results"]["backfeed_en_low"][corner]["measurements"]["i_backfeed_10v_ss"] * 1e6
            self.assertGreater(bf, pi.WORKING_CONTRACT["backfeed_max_ua"], corner)
        # External 9.60 V must break down the typ 9 V cell under ride drive and flag 6 V leg exceedances
        for corner in pi.SENTINELS:
            ext = rec["results"]["ext_vpp9p6_ride_b1m_vbd9"][corner]
            self.assertGreater(ext["measurements"]["st_end"], 0.9, corner)
            self.assertTrue(ext["leg_roles"]["sw"]["over_limit"], corner)
            self.assertTrue(ext["leg_roles"]["lsn1"]["over_limit"], corner)
        # Candidate pump must miss breakdown against typ 9 V (voltage-miss case)
        for corner in pi.SENTINELS:
            miss = rec["results"]["pump_ride_b1m_vbd9"][corner]
            self.assertLess(miss["measurements"]["vpp_pre"], pi.WORKING_CONTRACT["vpp_light_load_min_v"], corner)
            self.assertLess(miss["measurements"]["st_end"], 0.1, corner)


if __name__ == "__main__":
    unittest.main()
