"""Offline unit tests for sim/demo-pump-integration (#639)."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402
from harness.pdk import PINNED_OPEN_PDKS, PDKRevisionMismatchError  # noqa: E402

# The CLI facade over model.py/benches.py/render.py, loaded under a fixed unique
# name (never a bare `import run_experiment`, which collides in sys.modules with
# every other experiment's run_experiment.py during discovery).
pi = load_module(ROOT / "sim/demo-pump-integration/run_experiment.py", "sim_dpi_runner")


def includes(deck_text):
    return [line.split('"')[1] for line in deck_text.splitlines() if line.startswith(".include ")]


def fake_pdk(root, revision=PINNED_OPEN_PDKS):
    variant = root / "gf180mcuD"
    models = variant / "libs.tech/ngspice"
    models.mkdir(parents=True)
    (variant / "SOURCES").write_text(f"open_pdks {revision}\n")
    for name in ("design.ngspice", "sm141064.ngspice", "sm141064.spice",
                 "sm141064_mim.spice", "smbb000149.ngspice", "smbb000149.spice"):
        (models / name).write_text(f"* fixture {name}\n")
    return variant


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
            variant = fake_pdk(td / "pdk")
            with patch.dict("os.environ", {"GF180_PDK_PATH": str(variant), "PDK": "gf180mcuD"}):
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
            inputs = json.loads((td / "inputs.json").read_text())
            self.assertEqual(inputs["open_pdks_revision"], PINNED_OPEN_PDKS)
            self.assertEqual(inputs["extracted_analog_sha256"], pi.sha256_file(pi.DL.EXTRACTED))
            self.assertEqual(inputs["declared_inputs"], ["decks/models/SOURCES"])
            expected_paths = set(inputs["declared_inputs"])
            for deck in inputs["decks"].values():
                expected_paths.update(deck["includes"])
            self.assertEqual(inputs["staged_input_sha256"], {
                name: pi.sha256_file(td / name) for name in expected_paths
            })
            self.assertIn(inputs["extracted_analog_sha256"], (td / "decks/extracted.spice").read_text())

    def test_render_refuses_unpinned_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            variant = fake_pdk(td / "pdk", "wrong-revision")
            with patch.dict("os.environ", {"GF180_PDK_PATH": str(variant), "PDK": "gf180mcuD"}):
                with self.assertRaises(PDKRevisionMismatchError):
                    pi.render_matrix(td)
            self.assertFalse((td / "request.json").exists())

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
            variant = fake_pdk(td / "pdk")
            with patch.dict("os.environ", {"GF180_PDK_PATH": str(variant), "PDK": "gf180mcuD"}):
                req = pi.render_matrix(td)
            for d in req["decks"]:
                bench, corner = d["id"].split("__")
                self.assertEqual((td / d["deck"]).read_text(),
                                 pi.build_deck(bench, corner, "models", nodes), d["id"])

    def test_collect_checks_executed_inputs_against_render(self):
        uid = "ext_vpp9p6_ride_b1m_vbd9__nominal"
        unit = {"id": uid, "deck_sha256": "rendered-deck"}
        rendered = {
            "decks": {uid: {"sha256": "rendered-deck", "includes": ["decks/extracted.spice"]}},
            "declared_inputs": ["decks/models/SOURCES"],
            "staged_input_sha256": {
                "decks/extracted.spice": "rendered-input",
                "decks/models/SOURCES": "rendered-stamp",
            },
        }
        key = {
            "deck_sha256": "rendered-deck",
            "inputs": {"SOURCES": "rendered-stamp"},
            "includes": {"extracted.spice": "rendered-input"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / uid).mkdir()
            completion = run / uid / "unit.json"
            completion.write_text(json.dumps({"key": key}))
            pi.verify_unit_inputs(run, unit, rendered)
            with self.assertRaisesRegex(ValueError, "executed deck"):
                pi.verify_unit_inputs(run, {**unit, "deck_sha256": "old-deck"}, rendered)
            key["includes"]["extracted.spice"] = "old-input"
            completion.write_text(json.dumps({"key": key}))
            with self.assertRaisesRegex(ValueError, "executed inputs"):
                pi.verify_unit_inputs(run, unit, rendered)

    def test_collection_associates_each_unit_with_its_fleet_job(self):
        units = [{"id": "first"}, {"id": "second"}]
        remote = {"job_id": "single-job"}
        report = {"backend": "batch", "environment": {"remote": remote}}
        self.assertEqual(pi.batch_unit_jobs(report, units), {"first": "single-job", "second": "single-job"})

        remote.clear()
        with self.assertRaisesRegex(ValueError, "first: missing batch job ID"):
            pi.batch_unit_jobs(report, units)
        remote["shards"] = [{"job_id": "job-a", "unit_ids": ["first"]}]
        with self.assertRaisesRegex(ValueError, "second: missing batch job ID"):
            pi.batch_unit_jobs(report, units)
        remote["shards"].append({"job_id": "job-b", "unit_ids": ["second"]})
        self.assertEqual(pi.batch_unit_jobs(report, units), {"first": "job-a", "second": "job-b"})

        with self.assertRaisesRegex(ValueError, "requires a batch fleet report"):
            pi.batch_unit_jobs({"backend": "local-parallel"}, units)

    def test_collection_rejects_cached_unit_in_mixed_batch_report(self):
        resume = {"resumed_units": 1, "resumed_ids": ["cached"]}
        for cached_fields, resume_info in [({"resumed": True}, resume), ({"resumed": True}, {}), ({}, resume)]:
            with self.subTest(cached_fields=cached_fields, resume_info=resume_info):
                units = [{"id": "fresh", "resumed": False}, {"id": "cached", **cached_fields}]
                env = {"remote": {"job_id": "new-job"}, "resume": resume_info}
                report = {"backend": "batch", "environment": env, "units": units}
                with self.assertRaisesRegex(ValueError, "cached: resumed"):
                    pi.batch_unit_jobs(report, report["units"])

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

    def test_clamp_findings_compare_transient_maximum_to_inclusive_limit(self):
        rec = json.loads(pi.RECORD_JSON.read_text())
        bench = "pump_ride_b1m_vbd9"
        corner = "nominal"
        meas = rec["results"][bench][corner]["measurements"]
        limit = rec["working_contract"]["vpp_clamp_max_v"]
        meas["vpp_pre"] = 8.5
        meas["vpp_peak"] = limit + 0.1
        case = f"`{bench}` at `{corner}` peaked"
        self.assertIn(f"{case} at **{meas['vpp_peak']:.4f} V**. The 1.2 µs sample was 8.50000 V.",
                      pi.render_markdown(rec))
        meas["vpp_peak"] = limit
        self.assertNotIn(case, pi.render_markdown(rec))

    def test_breakdown_finding_uses_selected_oxide_extrema(self):
        rec = json.loads(pi.RECORD_JSON.read_text())
        corners = rec["results"]["pump_ride_b1m_vbd9"]
        for case in corners.values():
            case["measurements"].update(sel_mx_ox=8.75, sel_mn_ox=-0.2)
        meas = corners["high_cold"]["measurements"]
        meas.update(vpp_peak=10.12, sel_mx_ox=8.25, sel_mn_ox=-8.30)
        finding = next(line for line in pi.render_markdown(rec).splitlines() if "**Voltage-miss case" in line)
        self.assertIn("rail peaked at 10.1200 V", finding)
        self.assertIn("oxide peaked at 8.3000 V", finding)
        self.assertIn("oxide peaks were **8.300–8.750 V**", finding)
        self.assertIn("5 of 5 corners", finding)
        del meas["sel_mx_ox"]
        with self.assertRaisesRegex(KeyError, "sel_mx_ox"):
            pi.render_markdown(rec)

    @staticmethod
    def finding(md, prefix):
        return next(line for line in md.splitlines() if line.startswith(prefix))

    def test_record_labels_the_read_clamp_peak_as_a_screening_hit(self):
        rec = json.loads(pi.RECORD_JSON.read_text())
        clamp = [rec["results"][b][c]["leg_roles"]["cl"] for b in pi.HOOKUP_BENCHES for c in pi.SENTINELS]
        self.assertEqual({pair for role in clamp for pair in role["pairs_over_limit"]}, {"db"})
        md = pi.render_markdown(rec)
        device_limits = self.finding(md, "2. **Device-limit failures**")
        self.assertNotIn("`XMCL`", device_limits)
        screening = self.finding(md, "3. **Screening-threshold exceedance")
        self.assertIn(", not a device-limit failure**: the read clamp (`XMCL`, `nfet_03v3`)", screening)
        self.assertIn("on `db` (drain-to-bulk) in 11 of 25 hookup cases", screening)
        self.assertIn("its worst peak is **4.0334 V** drain-to-bulk (`pump_ride_b1m_vbd9`, `high_hot`)", screening)
        self.assertIn("OI-11 (`spec/supply-domains-decision.md#oi-11`) leaves the clamp's reverse "
                      "drain-junction rating open", screening)
        self.finding(md, "4. **Modeled cell behavior")
        bullet = self.finding(md, "- **Candidate pump through breakdown (`pump_ride_b1m_vbd8`)**")
        self.assertIn("the read clamp `XMCL` reaches 4.03 V on drain-to-bulk, over the 3.3 V screening "
                      "threshold in 3 of 5 corners, a screening hit and not a device-limit failure.", bullet)
        self.assertNotIn("(> 3.3 V)", bullet)
        self.assertIn("| `XMCL` peak (3.3 V screening) |", md)
        self.assertIn("| `XMCL` (3.3 V screening) |", md)

    def test_read_clamp_class_follows_the_record_and_keeps_gate_pairs_as_device_limits(self):
        rec = json.loads(pi.RECORD_JSON.read_text())
        for b in pi.HOOKUP_BENCHES:
            for c in pi.SENTINELS:
                rec["results"][b][c]["leg_roles"]["cl"].update(over_limit=False, pairs_over_limit=[])
        md = pi.render_markdown(rec)
        self.assertNotIn("`XMCL`", self.finding(md, "2. **Device-limit failures**"))
        self.assertIn("stays within the campaign's 3.3 V comparison limit on every junction pair",
                      self.finding(md, "3. **Screening-threshold check**"))
        rec["results"]["pump_vdd_b1m_vbd9"]["release"]["leg_roles"]["cl"].update(
            max_v=5.0, worst_pair="db", pairs_over_limit=["db", "gd"], over_limit=True)
        md = pi.render_markdown(rec)
        self.assertIn("and 3.3 V gate-terminal exceedances on read clamp (`XMCL`: `gd`)",
                      self.finding(md, "2. **Device-limit failures**"))
        screening = self.finding(md, "3. **Screening-threshold exceedance")
        self.assertIn("on `db` (drain-to-bulk) in 1 of 25 hookup cases", screening)
        self.assertIn("its worst peak is **5.0000 V** drain-to-bulk (`pump_vdd_b1m_vbd9`, `release`)", screening)

    def test_load_decks_hold_full_current_for_one_edge_less_than_255_cycles(self):
        _extraction, nodes = pi.DL.extracted_text((1, 1))
        for bench in pi.LOAD_BENCHES:
            with self.subTest(bench=bench):
                deck = pi.build_deck(bench, "nominal", "/models", nodes)
                pwl = next(line for line in deck.splitlines() if line.startswith("IL vout 0 PWL("))
                points = [float(v) for v in pwl[len("IL vout 0 PWL("):-1].split()]
                times, currents = points[0::2], points[1::2]
                self.assertEqual(len(times), 5)
                for got, want in zip(times, (0.0, pi.T_LOAD_START, pi.T_LOAD_START + pi.T_LOAD_EDGE,
                                             pi.T_LOAD_END - pi.T_LOAD_EDGE, pi.T_LOAD_END)):
                    self.assertAlmostEqual(got, want, delta=1e-15)
                self.assertEqual(currents[2], currents[3])
                self.assertGreater(currents[2], 0.0)
                self.assertEqual([currents[0], currents[1], currents[4]], [0.0, 0.0, 0.0])
                self.assertAlmostEqual(times[3] - times[2], pi.T_LOAD_PLATEAU, delta=1e-15)
                self.assertAlmostEqual(pi.T_LOAD_PLATEAU * 1e6, 12.740, places=9)
                self.assertAlmostEqual(pi.T_LOAD_EDGE * 1e9, 10.0)
                self.assertAlmostEqual((pi.T_LOAD_PLATEAU + pi.T_LOAD_EDGE) / pi.T_CLK_20MHZ, 255.0)
                rec = next(line for line in deck.splitlines() if line.startswith(".meas tran vout_rec_6p4"))
                self.assertAlmostEqual(float(rec.split("AT=")[1]), pi.T_LOAD_REC, delta=1e-15)
                self.assertAlmostEqual(pi.T_LOAD_REC - pi.T_LOAD_END,
                                       pi.WORKING_CONTRACT["recovery_us"] * 1e-6, delta=1e-15)

    def test_record_and_readme_report_the_load_plateau_the_decks_hold(self):
        rec = json.loads(pi.RECORD_JSON.read_text())
        note = self.finding(pi.render_markdown(rec), "Load waveform (both load benches)")
        self.assertIn("rises from 1.500 µs to full current at 1.510 µs (10 ns edge)", note)
        self.assertIn("holds full current for **12.740 µs** (to 14.250 µs; 254.8 cycles at 20 MHz)", note)
        self.assertIn("is back at zero at 14.260 µs (10 ns edge)", note)
        self.assertIn("half-current points are 12.750 µs apart (255 cycles at 20 MHz)", note)
        self.assertIn("the full-current plateau is one edge shorter", note)
        self.assertIn("`vout_rec_6p4` is sampled at 20.66 µs", note)
        readme = (ROOT / "sim/demo-pump-integration" / "README.md").read_text()
        self.assertEqual(readme.count("12.740 µs at full current (10 ns edges) / 6.4 µs recovery"), 2)
        self.assertNotIn("12.75 µs on", readme)
        doc = " ".join((pi.build_load_deck.__doc__ or "").split())
        self.assertIn("holds full current for ``M.T_LOAD_PLATEAU`` (12.740 us", doc)

    def test_committed_record_matches_renderer_and_provenance(self):
        self.assertTrue(pi.RECORD_JSON.is_file(), "committed pump-integration.json missing")
        self.assertTrue(pi.RECORD_MD.is_file(), "committed pump-integration.md missing")
        rec = json.loads(pi.RECORD_JSON.read_text())
        self.assertEqual(rec["schema"], "demo-pump-integration/1")
        self.assertEqual(rec["vendored_pump_sha256"], pi.PUMP_PROVENANCE["sha256"])
        # The record predates issue #1000's P+ heads: it binds to the extraction it simulated, kept beside it.
        self.assertEqual(rec["extracted_analog_sha256"],
                         pi.sha256_file(pi.RECORD_JSON.parent / "extracted-analog-23cfc2f2.spice"))
        self.assertEqual(rec["open_pdks_revision"], PINNED_OPEN_PDKS)
        self.assertEqual(rec["staged_input_sha256"]["decks/charge_pump_hv.spice"],
                         rec["vendored_pump_sha256"])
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
            self.assertLess(pi.cell_pair_peak(miss["measurements"], "ox"), 9.0, corner)
            self.assertLess(miss["measurements"]["st_end"], 0.1, corner)


if __name__ == "__main__":
    unittest.main()
