"""Regression checks for the N = 3 routed digital macro record (REPORT_N3.md)."""

import copy
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rtl/characterization"))
import report_n3 as n3  # noqa: E402


class DigitalCharacterizationN3(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.paths = (n3.SYNTH, n3.PNR, n3.STA, n3.STA_REQ, n3.SDF_STA_REQ, n3.SDF_REQ, n3.FV, n3.SDF,
                     n3.N32_SYNTH, n3.N32_PNR, n3.N32_FV)
        cls.evidence = [n3.read(ROOT / p) for p in cls.paths]

    def check_bad(self, index, modify, diagnostic):
        evidence = list(self.evidence)
        evidence[index] = copy.deepcopy(evidence[index])
        modify(evidence[index])
        with self.assertRaisesRegex((KeyError, ValueError), diagnostic):
            n3.measure(*evidence)

    def test_committed_record_is_fresh(self):
        self.assertEqual((ROOT / n3.REPORT).read_text(), n3.render())

    def test_record_states_the_failing_corner_as_measured(self):
        text = n3.render()
        sta = self.evidence[2]
        failing = [c for c in sta["corners"] if c["setup_violation_count"]]
        self.assertTrue(failing, "the committed STA no longer has a setup failure; update the record's wording")
        for c in failing:
            self.assertIn(f"`{c['corner']}` fails setup", text)
            self.assertIn(f"{c['setup_violation_count']} paths", text)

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

    def test_setup_failure_is_reported_not_required(self):
        # the record must not silently depend on setup passing: a clean STA renders too
        evidence = list(self.evidence)
        evidence[2] = copy.deepcopy(evidence[2])
        for c in evidence[2]["corners"]:
            c["setup_violation_count"] = 0
        n3.measure(*evidence)

    def test_sweep_record_lists_every_attempt_and_anchors_to_the_committed_sta(self):
        # the record carries the bounded five-attempt sweep (issue #646); its first row is the committed route
        text = n3.render()
        self.assertIn("five attempts", text)
        self.assertEqual(len(n3.SWEEP), 5)
        for row in n3.SWEEP:
            self.assertIn(f"| {row['attempt']} | seed {row['seed']}, {row['utilization_pct']} %", text)
        worst = min(self.evidence[2]["corners"], key=lambda c: c["worst_slack_ns"])
        baseline = n3.SWEEP[0]
        self.assertEqual((round(baseline["slack_ns"], 3), round(baseline["tns_ns"], 3), baseline["paths"]),
                         (round(worst["worst_slack_ns"], 3), round(worst["total_negative_slack_ns"], 3),
                          worst["setup_violation_count"]))
        best = max(n3.SWEEP, key=lambda r: r["slack_ns"])
        self.assertIn(f"best {best['slack_ns']:.3f} ns (attempt {best['attempt']})", text)
        self.assertEqual(best["attempt"], 2)
        self.assertIn("2026-12-01 operator ruling", text)
        self.assertIn(f"fixed upstream in {n3.SWEEP_GAP}", text)
        self.assertNotIn("returns to the operator", text)

    def test_sweep_baseline_row_must_match_the_committed_sta(self):
        # a transcribed first row that no longer agrees with the committed STA must not render
        drifted = list(n3.SWEEP)
        drifted[0] = dict(drifted[0], slack_ns=-0.5)
        with mock.patch.object(n3, "SWEEP", drifted):
            with self.assertRaisesRegex(ValueError, "attempt 1"):
                n3.render()


if __name__ == "__main__":
    unittest.main()
