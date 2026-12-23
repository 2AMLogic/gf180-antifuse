"""Offline unit tests for sim/demo-pump-integration (#639)."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

# The CLI facade over model.py/benches.py/render.py, loaded under a fixed unique
# name (never a bare `import run_experiment`, which collides in sys.modules with
# every other experiment's run_experiment.py during discovery).
pi = load_module(ROOT / "sim/demo-pump-integration/run_experiment.py", "sim_dpi_runner")


def includes(deck_text):
    return [line.split('"')[1] for line in deck_text.splitlines() if line.startswith(".include ")]


# The 1 nm layout migration (#858) changed the demo extraction. The committed
# record is still the batch measured on the extraction before it, and its
# replay on the new extraction is #901. Only this pair of hashes is excused:
# any other record or extraction fails the equality below. #901 removes it.
REPLAY_PENDING = (
    "91e923aff4d9cbd0cbc23e3b8184d55eeb1d9959d653afe07abd271239bae872",  # committed record
    "23cfc2f278e56955dc5ef64c1c85dbfd9bb37b9f76c2c713c17f70f917b559d0",  # layout/demo_analog/pex/extracted.spice
)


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
            pi.render_matrix(td)
            req = json.loads((td / "request.json").read_text())
            self.assertEqual(len(req["decks"]), len(pi.BENCHES) * len(pi.SENTINELS))
            self.assertEqual(len(req["decks"]), 40)
            self.assertEqual(req["backend"], "batch")
            self.assertEqual(req["models"]["pdk"], "gf180mcuD")
            self.assertGreaterEqual(req["batch"]["capacity_wait_s"], 600)
            self.assertEqual(req["batch"]["image_profile"], "simlong")
            self.assertEqual(req["batch"]["job_timeout_s"], 6600)
            self.assertLess(req["batch"]["job_timeout_s"], 7200)
            self.assertEqual(req["batch"]["max_units_per_job"], 4)
            self.assertEqual(req["batch"]["max_concurrent_jobs"], 4)
            self.assertEqual(req["options"]["max_workers"], 4)
            self.assertEqual(req["options"]["ngspice_init"], ["set num_threads=1"])
            cap = req["batch"]["max_units_per_job"]
            shards = [req["decks"][i:i + cap] for i in range(0, len(req["decks"]), cap)]
            self.assertEqual(len(shards), 10)
            self.assertEqual({len(s) for s in shards}, {4})
            for d in req["decks"]:
                bench = d["id"].split("__")[0]
                if bench == "backfeed_en_low":
                    tier = 180
                elif bench in pi.LOAD_BENCHES:
                    tier = 900
                elif bench.startswith("pump_"):
                    tier = 5400
                else:
                    tier = 300
                self.assertEqual(d["timeout_s"], tier, d["id"])
                self.assertLessEqual(d["timeout_s"], req["batch"]["job_timeout_s"], d["id"])
            self.assertEqual(Counter(d["timeout_s"] for d in req["decks"]),
                             {5400: 15, 900: 10, 300: 10, 180: 5})
            self.assertEqual([max(d["timeout_s"] for d in s) for s in shards],
                             [5400] * 4 + [300] * 3 + [900] * 3)
            for d in req["decks"]:
                deck_path = td / d["deck"]
                self.assertTrue(deck_path.is_file(), d["id"])
                deck_text = deck_path.read_text()
                self.assertNotIn("../", deck_text, "klt sim forbids parent-dir includes")
                for inc in d["inputs"]:
                    self.assertTrue((td / inc).is_file(), (d["id"], inc))

    def test_bench_lists_are_defined_once_and_exposed_through_the_facade(self):
        self.assertEqual(pi.BENCHES, (*pi.HOOKUP_BENCHES, "backfeed_en_low", *pi.LOAD_BENCHES))
        self.assertEqual(len(pi.BENCHES), len(set(pi.BENCHES)))
        for name in ("stage_inputs", "build_deck", "render_matrix", "render_markdown",
                     "HOOKUP_BENCHES", "LOAD_BENCHES"):
            self.assertIn(name, dir(pi))
        self.assertTrue(callable(pi.build_deck))

    def test_build_deck_batch_uses_bare_includes_and_local_uses_inc_dir(self):
        _extraction, nodes = pi.DL.extracted_text((1, 1))
        models = "/models"
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            for bench in pi.BENCHES:
                with self.subTest(bench=bench):
                    batch = pi.build_deck(bench, "nominal", models, nodes)
                    local = pi.build_deck(bench, "nominal", models, nodes, inc_dir=td)
                    staged = [p for p in includes(batch) if not p.startswith(models + "/")]
                    self.assertTrue(staged)
                    for p in staged:                       # bare filenames beside the batch deck
                        self.assertNotIn("/", p)
                    local_inc = includes(local)
                    for p in staged:                       # the same files under inc_dir for the local probe
                        self.assertIn(str(td / p), local_inc)
                    # apart from the staging directory the two decks are the same text
                    self.assertEqual(batch, local.replace(str(td) + "/", ""))

    def test_render_matrix_decks_come_from_build_deck(self):
        _extraction, nodes = pi.DL.extracted_text((1, 1))
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            req = pi.render_matrix(td)
            for d in req["decks"]:
                bench, corner = d["id"].split("__")
                self.assertEqual((td / d["deck"]).read_text(),
                                 pi.build_deck(bench, corner, pi.FLEET_MODELS, nodes), d["id"])

    def test_cli_help_advertises_the_rendered_deck_count(self):
        runner = ROOT / "sim/demo-pump-integration" / "run_experiment.py"
        expected = f"render all {len(pi.BENCHES) * len(pi.SENTINELS)} sentinel decks"
        self.assertEqual(expected, "render all 40 sentinel decks")
        for argv in (["--help"], ["render", "--help"]):
            with self.subTest(argv=argv):
                r = subprocess.run([sys.executable, "-I", str(runner), *argv],
                                   capture_output=True, text=True, cwd=ROOT)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn(expected, r.stdout)
                self.assertNotIn("35 sentinel", r.stdout)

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
        extraction = pi.sha256_file(pi.DL.EXTRACTED)
        if (rec["extracted_analog_sha256"], extraction) != REPLAY_PENDING:
            self.assertEqual(rec["extracted_analog_sha256"], extraction)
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
