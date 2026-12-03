"""Regression checks for the N = 3 routed digital macro record (REPORT_N3.md)."""

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rtl/characterization"))
sys.path.insert(0, str(ROOT / "tests"))
import report_n3 as n3  # noqa: E402
from test_digital_characterization import CharacterizationTestCase  # noqa: E402


class DigitalCharacterizationN3(CharacterizationTestCase):
    report = n3
    paths = (
        n3.SYNTH,
        n3.PNR,
        n3.STA,
        n3.STA_REQ,
        n3.SDF_STA_REQ,
        n3.SDF_REQ,
        n3.FV,
        n3.SDF,
        n3.N32_FV,
        n3.PNR_REQ,
    )

    def test_committed_record_is_fresh(self):
        self.assertEqual((ROOT / n3.REPORT).read_text(), n3.render())

    def test_render_checks_the_measured_n32_suite(self):
        read = n3.read
        path32 = ROOT / "verification/cocotb/report_digital_top.json"
        fv32 = read(path32)
        original = fv32["tests"][0]

        def read_evidence(path):
            return fv32 if ROOT / path == path32 else read(path)

        with mock.patch.object(n3, "read", side_effect=read_evidence):
            for change, diagnostic in (
                ({"status": "failed"}, "skipped or failed"),
                ({"status": "skipped"}, "skipped or failed"),
                ({"name": "renamed_passing_case"}, "case sets differ"),
            ):
                with self.subTest(change=change), self.assertRaisesRegex(ValueError, diagnostic):
                    fv32["tests"][0] = {**original, **change}
                    n3.render()

    def test_record_states_closure_at_the_tightest_corner(self):
        # the route is closed: every corner meets setup, and the record says so with the measured slack
        text = n3.render()
        sta = self.evidence[2]
        failing = [c for c in sta["corners"] if c["setup_violation_count"] or c["worst_slack_ns"] < 0]
        self.assertEqual(failing, [], "the committed STA fails setup; the record claims closure")
        tightest = min(sta["corners"], key=lambda c: c["worst_slack_ns"])
        self.assertIn("**Setup is met at every corner.**", text)
        self.assertIn(f"tightest setup slack is {tightest['worst_slack_ns']:+.3f} ns at `{tightest['corner']}`", text)
        self.assertNotIn("fails setup", text)
        self.assertNotIn("returns to the operator", text)

    def test_not_synthesized_or_routed_at_n3(self):
        self.check_bad(0, lambda s: s["parameters"].update(N=32), "N = 3")
        self.check_bad(0, lambda s: s["structural"].update(latches=1), "latches")
        self.check_bad(1, lambda p: p.__setitem__("stage_reached", "cts"), "completed routed")
        self.check_bad(2, lambda s: s.update(clock_mode="propagated"), "ideal-clock")

    def test_provenance_must_match_the_committed_netlist_and_def(self):
        self.check_bad(1, lambda p: p["provenance"]["input"].update(content_hash="sha256:" + "0" * 64), "committed")
        self.check_bad(2, lambda s: s["provenance"]["input"].update(content_hash="sha256:" + "0" * 64), "committed")

    def test_constraints_corner_set_and_clean_route(self):
        self.check_bad(3, lambda r: r["constraints"].update(clock_period_ns=25), "constraints")
        self.check_bad(2, lambda s: s["corners"].pop(), "15 distinct")
        self.check_bad(1, lambda p: p["corners"].pop(), "corner sets differ")
        self.check_bad(1, lambda p: p.update(route_drc_violation_count=1), "route DRC")
        self.check_bad(1, lambda p: p.update(antenna_violation_count=1), "antenna")

    def test_hold_and_electrical_checks_must_be_clean(self):
        self.check_bad(2, lambda s: s["corners"][0].update(hold_violation_count=1), "hold violation")
        self.check_bad(2, lambda s: s["corners"][0]["electrical_checks"]["max_transition"].update(violation_count=1),
                       "max_transition")
        self.check_bad(2, lambda s: s["corners"][0]["electrical_checks"]["max_capacitance"].update(violation_count=1),
                       "max_capacitance")
        self.check_bad(2, lambda s: s["corners"][0]["spef_annotation"].update(design_nets_annotated=1), "annotation")
        self.check_bad(2, lambda s: s["corners"][0]["spef_annotation"].update(floating_driver_count=8), "differ across")

    def test_functional_envelope_must_be_complete_and_the_same_cases(self):
        self.check_bad(6, lambda r: r["tests"][0].update(status="failed"), "skipped or failed")
        self.check_bad(6, lambda r: r.update(passed_count=20), "skipped or failed")
        self.check_bad(7, lambda r: r["tests"].pop(), "case sets differ")
        self.check_bad(6, lambda r: r["environment"].update(sdf={"annotated": True}), "not plain")
        self.check_bad(7, lambda r: r["environment"]["sdf"].update(annotated=False), "not annotated")
        self.check_bad(7, lambda r: r["environment"]["env"].update(ANTIFUSE_GATE_CLOCK_NS="25"), "differs from the STA")
        self.check_bad(5, lambda r: r["options"]["sdf"].update(corner="slow"), "SDF corner")
        self.check_bad(4, lambda r: r["pdk"]["corners"].append("ss_125C_1v62"), "SDF corner")

    def test_setup_failure_must_not_render_as_closed(self):
        # the record is a closure claim: a committed STA that fails setup at any corner must not render
        def fail(corner):
            def modify(sta):
                c = next(c for c in sta["corners"] if c["corner"] == corner)
                c.update(worst_slack_ns=-0.429, setup_violation_count=3)
            return modify
        self.check_bad(2, fail("ss_125C_1v62"), "ss_125C_1v62: setup fails")
        self.check_bad(2, fail("tt_025C_1v80"), "tt_025C_1v80: setup fails")

    def test_request_report_and_pin_must_carry_the_closing_margin(self):
        # the STA request keeps the true clock; the margin lives in the P&R request and its echo
        self.assertEqual(self.evidence[3]["constraints"], n3.CONSTRAINTS)
        self.assertEqual(
            self.evidence[9]["constraints"], {**n3.CONSTRAINTS, "setup_margin_ns": n3.SETUP_MARGIN_NS}
        )
        self.check_bad(9, lambda r: r["constraints"].update(setup_margin_ns=4.0), "P&R timing constraints")
        self.check_bad(9, lambda r: r["constraints"].pop("setup_margin_ns"), "P&R timing constraints")
        self.assertEqual(self.evidence[1]["timing_repair"],
                         {"setup_margin_ns": n3.SETUP_MARGIN_NS, "hold_margin_ns": None, "parasitic_basis": "placement"})
        self.check_bad(1, lambda p: p["timing_repair"].update(setup_margin_ns=None), "setup_margin_ns")
        self.check_bad(1, lambda p: p.pop("timing_repair"), "setup_margin_ns")
        # both reports must come from the klayout-tools build that carries the margin (issue #8464)
        for index, name in ((1, "P&R"), (2, "STA")):
            self.assertTrue(self.evidence[index]["provenance"]["klt_version"].endswith("+" + n3.KLT_SHORT), name)
            self.check_bad(index, lambda r: r["provenance"].update(klt_version="0.8.0"), "pin")

    def test_seed_sweep_is_recorded_as_history(self):
        # the five-attempt sweep of the first ruling did not close the corner; none of its routes is kept
        text = n3.render()
        self.assertIn("### Bounded seed sweep (first ruling, klayout-tools 0.8.0)", text)
        self.assertEqual(len(n3.SWEEP), 5)
        for row in n3.SWEEP:
            self.assertIn(f"| {row['attempt']} | seed {row['seed']}, {row['utilization_pct']} %", text)
            self.assertLess(row["slack_ns"], 0)
            self.assertNotEqual(row["kept"], "committed route")
        best = max(n3.SWEEP, key=lambda r: r["slack_ns"])
        self.assertEqual(best["attempt"], 2)
        self.assertIn(f"best {best['slack_ns']:.3f} ns (attempt {best['attempt']})", text)
        self.assertIn(f"The route committed by #647 failed setup at `ss_125C_1v62` by {-n3.SWEEP[0]['slack_ns']:.3f} ns", text)

    def test_margin_bracket_anchors_to_the_committed_reports(self):
        # the setup_margin_ns re-run closed the corner; its committed row is the committed P&R and STA route
        text = n3.render()
        sta, pnr = self.evidence[2], self.evidence[1]
        self.assertIn("### Setup-margin re-run (second ruling, klayout-tools", text)
        self.assertIn(n3.SWEEP_GAP, text)
        self.assertIn(f"git rev `{n3.KLT_PIN}`", text)
        committed = [r for r in n3.MARGIN if r["kept"] == "committed route"]
        self.assertEqual(len(committed), 1)
        row = committed[0]
        self.assertEqual(row["setup_margin_ns"], n3.SETUP_MARGIN_NS)
        worst = min(sta["corners"], key=lambda c: c["worst_slack_ns"])
        self.assertEqual((round(row["slack_ns"], 3), round(row["tns_ns"], 3), row["paths"]),
                         (round(worst["worst_slack_ns"], 3), round(worst["total_negative_slack_ns"], 3),
                          worst["setup_violation_count"]))
        place = next(s for s in pnr["stages"] if s["name"] == "place")
        inflow = next(c for c in pnr["corners"] if c["name"] == worst["corner"])["setup_slack_ns"]
        self.assertEqual((round(row["place_wns_ns"], 3), round(row["inflow_ns"], 3)),
                         (round(place["worst_slack_ns"], 3), round(inflow, 3)))
        for r in n3.MARGIN:
            self.assertIn(f"| {r['setup_margin_ns']:.1f} | {r['place_wns_ns']:+.3f} | {r['inflow_ns']:+.3f} | "
                          f"{r['slack_ns']:+.3f} |", text)
        self.assertLess(n3.MARGIN[0]["slack_ns"], 0, "the bracket must still show the 4.0 ns trial failing")
        self.assertEqual([r["kept"] for r in n3.MARGIN].count("committed route"), 1)

    def test_margin_committed_row_must_match_the_committed_reports(self):
        # a transcribed committed row that no longer agrees with the committed reports must not render
        drifted = list(n3.MARGIN)
        index = [r["kept"] for r in drifted].index("committed route")
        drifted[index] = dict(drifted[index], slack_ns=0.5)
        with mock.patch.object(n3, "MARGIN", drifted):
            with self.assertRaisesRegex(ValueError, "committed setup_margin_ns row"):
                n3.render()
        drifted[index] = dict(drifted[index], place_wns_ns=3.9)
        with mock.patch.object(n3, "MARGIN", drifted):
            with self.assertRaisesRegex(ValueError, "committed setup_margin_ns row"):
                n3.render()


if __name__ == "__main__":
    unittest.main()
