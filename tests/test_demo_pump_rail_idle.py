"""Offline unit tests for sim/demo-pump-integration/rail_idle.py (#959)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

ri = load_module(ROOT / "sim/demo-pump-integration/rail_idle.py", "sim_dpi_rail_idle")


def deck():
    _text, nodes = ri.extraction_for_deck(ri.M.DL.EXTRACTED)
    return ri.build_deck("nominal", "models", nodes, inc_extracted="extracted.spice",
                         inc_pump="charge_pump_hv.spice")


class RailIdleDeck(unittest.TestCase):
    def test_pump_assembly_and_source_share_the_rail(self):
        text = deck()
        body = text[text.index(".subckt shared_rail"):text.index(".ends shared_rail")]
        self.assertIn("XPUMP vdd 0 en pout pgood charge_pump_hv", body)
        self.assertIn("VPUMP_EN en 0 DC 0", body)
        self.assertIn("demo_analog", body)
        self.assertIn("VAM_SRC ext rail_d DC 0", text)

    def test_undriven_copy_has_no_source(self):
        top = deck().split(".ends shared_rail")[1]
        # An E source loads only its two output nodes (fields 1 and 2); the difference monitors merely sense
        # rail_u. Any other element naming rail_u, or an E source driving it, is a connection.
        users = []
        for line in top.splitlines():
            f = line.split()
            if not f or f[0].startswith("."):
                continue
            nodes = f[1:3] if f[0][0].upper() == "E" else f[1:]
            if "rail_u" in nodes:
                users.append(line)
        self.assertEqual(users, ["XU rail_u vdd_u shared_rail"])


class RailIdleJudge(unittest.TestCase):
    def meas(self, isrc, delta):
        lines, _ = ri.monitors()
        vals = {f"{line.split()[0][1:].lower()}_{end}": 0.0 for line in lines for end in ("mx", "mn")}
        return {**vals, "d_isrc": isrc, "u_delta": delta}

    def test_verdicts_apply_the_limits_as_written(self):
        ok = ri.judge(self.meas(50e-6, 0.0))
        self.assertEqual((ok["source_verdict"], ok["idle_verdict"]), ("PASS", "PASS"))
        bad = ri.judge(self.meas(50.1e-6, -1e-6))
        self.assertEqual((bad["source_verdict"], bad["idle_verdict"]), ("FAIL", "FAIL"))


class RailIdleRatingText(unittest.TestCase):
    def results(self, drain, gate):
        def row(name):
            pairs = {p: 0.0 for p in ri.MOS_PAIRS}
            if name == "xkp":
                pairs.update(ds=drain, gs=gate)
            return {"pairs_v": pairs}
        devices = {name: row(name) for name, *_ in ri.MOSFETS}
        return {"nominal": {"devices": devices, "measurements": {"u_vdd": 3.3}}}

    def test_gate_and_drain_statements_follow_the_measured_peaks(self):
        drain, gate = ri.rating_statements(self.results(10.0, 5.398))
        self.assertIn("is **at** the 10 V drain-side rating", drain)
        self.assertIn("5.398 V (`xkp` `gs`, corner `nominal`, where `VDD` is 3.300 V)", gate)
        self.assertIn("**exceeds**", ri.rating_statements(self.results(10.1, 3.0))[0])
        self.assertIn("is below", ri.rating_statements(self.results(9.0, 3.0))[0])


class RailIdleRecord(unittest.TestCase):
    """The committed five-corner record and what the README states about it."""

    def setUp(self):
        self.records = ROOT / "sim/demo-pump-integration/records"
        self.rec = json.loads((self.records / f"{ri.RECORD_STEM}.json").read_text())
        self.res = self.rec["results"]

    def test_committed_record_matches_renderer_and_provenance(self):
        self.assertEqual(self.rec["schema"], "demo-pump-rail-idle/1")
        self.assertEqual((self.records / f"{ri.RECORD_STEM}.md").read_text(), ri.render_markdown(self.rec))
        # The record predates issue #1000's P+ heads: it binds to the extraction it simulated, kept beside it.
        self.assertEqual(self.rec["extracted_analog_sha256"],
                         ri.M.sha256_file(self.records / "extracted-analog-23cfc2f2.spice"))
        self.assertEqual(self.rec["staged_input_sha256"]["decks/charge_pump_hv.spice"],
                         ri.M.PUMP_PROVENANCE["sha256"])
        self.assertEqual(self.rec["execution"]["backend"], "batch")
        self.assertTrue(self.rec["execution"]["remote_job_id"])
        self.assertEqual(sorted(self.res), sorted(ri.M.SENTINELS))

    def test_every_corner_is_judged_against_the_limits_as_written(self):
        i_max = ri.M.WORKING_CONTRACT["backfeed_max_ua"]
        self.assertEqual(self.rec["limits"]["i_source_max_ua"], i_max)
        self.assertEqual(self.rec["limits"]["vpp_minus_vdd_min_v"], 0.0)
        for corner, r in self.res.items():
            self.assertEqual(r["source_verdict"], "PASS" if abs(r["i_source_ua"]) <= i_max else "FAIL", corner)
            self.assertEqual(r["idle_verdict"], "PASS" if r["vpp_minus_vdd_v"] >= 0.0 else "FAIL", corner)
            self.assertEqual(r, {**ri.judge(r["measurements"]), "job_id": r["job_id"],
                                 "deck_sha256": r["deck_sha256"], "measurements": r["measurements"]}, corner)
        self.assertEqual({r["source_verdict"] for r in self.res.values()}, {"PASS"})
        self.assertEqual({r["idle_verdict"] for r in self.res.values()}, {"FAIL"})

    def test_readme_states_the_committed_result(self):
        readme = " ".join((ROOT / "sim/demo-pump-integration/README.md").read_text().split())
        self.assertNotIn("No five-corner record is committed yet", readme)
        self.assertIn(f"`{self.rec['execution']['remote_job_id']}`", readme)
        self.assertIn("PASS in 5 of 5 corners", readme)
        self.assertIn("FAIL in 5 of 5 corners", readme)
        i_src = [r["i_source_ua"] for r in self.res.values()]
        below = [-r["vpp_minus_vdd_v"] * 1e3 for r in self.res.values()]
        keeper = [abs(r["measurements"]["u_i_kp"]) * 1e6 for r in self.res.values()]
        self.assertIn(f"{min(i_src):.2f}–{max(i_src):.2f} µA", readme)
        self.assertIn(f"{min(below):.2f}–{max(below):.2f} mV", readme)
        self.assertIn(f"{min(keeper):.1f}–{max(keeper):.1f} µA", readme)

    def test_readme_names_the_corner_whose_keeper_gate_is_over_the_screen(self):
        readme = " ".join((ROOT / "sim/demo-pump-integration/README.md").read_text().split())
        gs = {c: r["devices"]["xkp"]["pairs_v"]["gs"] for c, r in self.res.items()}
        self.assertIn("gs", self.res[max(gs, key=gs.get)]["devices"]["xkp"]["over_limit"])
        self.assertIn(f"sees {max(gs.values()):.3f} V gate-to-source in `{max(gs, key=gs.get)}`", readme)

    def test_junction_polarities_are_reported_separately(self):
        ext = ri.junction_extrema(self.res)
        # p-channel forward is the positive db excursion; it must not be folded into the reverse peak.
        self.assertEqual(ext["xkp", "db"]["forward"][0], 3.63)
        self.assertAlmostEqual(ext["xkp", "db"]["reverse"][0], 7.030, places=3)
        self.assertAlmostEqual(ext["xiso", "db"]["forward"][0], 0.78389)
        self.assertEqual(ext["xiso", "db"]["forward"][1:], ("release", "d"))
        # n-channel forward is the negative excursion.
        self.assertAlmostEqual(ext["xnen", "db"]["forward"][0], 0.0192894)
        md = (self.records / f"{ri.RECORD_STEM}.md").read_text()
        readme = " ".join((ROOT / "sim/demo-pump-integration/README.md").read_text().split())
        self.assertIn("**The forward-junction limit of these devices is open**", md)
        self.assertIn("**forward-junction limit is open**", readme)
        for name in ("xkp", "xiso"):
            self.assertIn(f"+{ext[name, 'db']['forward'][0]:.3f} V", readme)

    def test_replay_collects_to_a_fresh_directory_and_the_published_record_stays_guarded(self):
        logs = self.records / f"{ri.RECORD_STEM}-logs"
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "run"
            units = []
            for corner in ri.M.SENTINELS:
                uid = f"rail_idle__{corner}"
                (run / uid).mkdir(parents=True)
                (run / uid / "stdout.bin").write_bytes((logs / f"{uid}.log").read_bytes())
                units.append({"id": uid, "status": "pass"})
            (run / "report.json").write_text(json.dumps({"units": units}))
            inputs = {k: self.rec[k] for k in ("extracted_analog_sha256", "pdk_variant", "open_pdks_revision",
                                               "staged_input_sha256")}
            inputs["decks"] = {f"rail_idle__{c}": {"sha256": r["deck_sha256"]} for c, r in self.res.items()}
            (run.parent / "inputs.json").write_text(json.dumps(inputs))
            # Fleet provenance checks need the live job's artifacts; this test is about the output path.
            jobs = {f"rail_idle__{c}": r["job_id"] for c, r in self.res.items()}
            with mock.patch.object(ri.RUNNER, "batch_unit_jobs", return_value=jobs), \
                    mock.patch.object(ri.RUNNER, "verify_unit_inputs"):
                with self.assertRaisesRegex(ValueError, "append-only"):
                    ri.collect(run)
                out = Path(tmp) / "replay" / "records"
                replay = ri.collect(run, out)
                self.assertEqual(replay["results"], self.res)
                self.assertTrue((out / f"{ri.RECORD_STEM}.md").is_file())
                with self.assertRaisesRegex(ValueError, "append-only"):
                    ri.collect(run, out)
                # Any one of the three outputs alone blocks collection, leaving it as the only thing there.
                for name in (f"{ri.RECORD_STEM}.md", f"{ri.RECORD_STEM}.json", f"{ri.RECORD_STEM}-logs"):
                    partial = Path(tmp) / f"partial-{name}"
                    partial.mkdir()
                    (partial / name).write_bytes(b"old evidence\n")
                    with self.assertRaisesRegex(ValueError, "append-only"):
                        ri.collect(run, partial)
                    self.assertEqual((partial / name).read_bytes(), b"old evidence\n")
                    self.assertEqual([p.name for p in partial.iterdir()], [name])


if __name__ == "__main__":
    unittest.main()
