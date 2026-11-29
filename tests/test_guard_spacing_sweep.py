"""Bind the guard-spacing sweep, mechanism and parasitic records to their reports."""

import csv
import importlib.util
import json
from pathlib import Path
import unittest


SWEEP = Path(__file__).resolve().parents[1] / "layout/array_32x32/guard-spacing/sweep"


def load(name):
    spec = importlib.util.spec_from_file_location(f"guard_spacing_{name}", SWEEP / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class GuardSpacingSweepTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.check = load("check")
        cls.mechanism = load("mechanism")

    def test_records_match_their_reports(self):
        self.assertEqual(self.check.problems_found(), [])

    def test_one_record_per_point(self):
        names = sorted(p.name for p in (SWEEP / "records").iterdir() if p.is_dir())
        self.assertEqual(names, ["0um", "10um", "15um", "2.5um", "5um"])
        for name in names:
            evidence = json.loads((SWEEP / "records" / name / "evidence.json").read_text())
            self.assertEqual(evidence["native_drc"]["tracked_counts"].keys(), {"MDN.5c", "MDP.4b"})
            self.assertNotIn("aggregate", evidence)

    def test_anchor_layouts_reproduce_and_mdn_deltas_are_declared(self):
        for name, delta in (("0um", {"MDN.10c": -6, "MDN.5c": -5, "MDP.4b": -3}),
                            ("15um", {"MDN.10c": -6, "MDN.5c": -1})):
            with self.subTest(point=name):
                evidence = json.loads((self.check.RECORDS / name / "evidence.json").read_text())
                comparison = evidence["anchor_comparison"]
                self.assertTrue(comparison["layout_reproduces"])
                self.assertFalse(comparison["counts_reproduce"])
                self.assertEqual(comparison["rule_delta_replay_minus_archive"], delta)

    def test_mechanism_finds_a_tap_beside_every_ncomp_edge(self):
        for name in ("0um", "10um", "15um", "2.5um", "5um"):
            with self.subTest(point=name):
                summary = json.loads((SWEEP / "mechanism" / name / "summary.json").read_text())
                self.assertEqual(summary["mdn5c"]["edges_without_tap_within_limit"], [])
                self.assertLessEqual(max(r["distance_um"] for r in summary["mdn5c"]["edge_table"]), 1.5)
                self.assertEqual(summary["mdn5c"]["error_edges_flat"], [])
                self.assertEqual(summary["mdn5c"]["error_edges_deep"], [])
                self.assertEqual(summary["mdp4b"]["error_edges_flat"], [])

    def _summary(self, pairs, centers):
        flat = {"MDN.5c": {"ncompsd_extents": [{"bbox": [0, 0, 1, 1]}], "centers": centers,
                           "separation_pairs_ncompsd_pcomp": pairs, "final": []},
                "MDP.4b": {"centers": centers, "separation_pairs_dnwell_pcomp": pairs, "final": []}}
        cell = {"status": "ok", "violation_count": 0, "rule_counts": {},
                "provenance": {"klt_version": "0.9.2"}}
        return self.mechanism.summarize({"rules": flat, "klayout_version": "x"},
                                        {"rules": flat}, cell, 0.0)

    def test_mechanism_replay_completes_when_edges_have_no_distance(self):
        centers = [[0, 0, 0, 4], [1, 0, 1, 4], [0, 4, 1, 4]]
        pair = {"first": [0, 0, 0, 4], "second": [-2, 0, -2, 4], "dist": 2.0}
        for label, pairs, nulls in (("all null", [], 3), ("partial", [pair], 2)):
            with self.subTest(case=label):
                summary = self._summary(pairs, centers)
                table = summary["mdn5c"]["edge_table"]
                self.assertEqual([row["distance_um"] is None for row in table].count(True), nulls)
                self.assertEqual([row["edge"] for row in table], centers)  # coordinates preserved
                for row in table:
                    if row["distance_um"] is None:
                        self.assertIsNone(row["nearest_pplus_edge"])
                        self.assertFalse(row["within_limit"])
                self.assertEqual(len(summary["mdn5c"]["edges_without_tap_within_limit"]), nulls)
                line = self.mechanism.progress_line(summary)  # raised TypeError before
                self.assertIn(f"(null): {nulls}", line)
        self.assertIn("nearest tap none", self.mechanism.progress_line(self._summary([], centers)))

    def test_parasitic_table_matches_rc_csv(self):
        table = {}
        readme = SWEEP.parents[3] / "measurements/guard-spacing-sweep/README.md"
        for line in readme.read_text().splitlines():
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            if len(cells) == 8 and cells[0].startswith("`") and cells[1] in {"0", "2.5", "5", "10", "15"}:
                table[(cells[0].strip("`"), cells[1])] = tuple(cells[2:])
        with open(SWEEP.parents[3] / "measurements/guard-spacing-sweep/pex/rc.csv", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual(len(rows), 35)
        for row in rows:
            with self.subTest(net=row["net"], spacing=row["spacing_um"]):
                self.assertEqual(table[(row["net"].replace("\\", ""), row["spacing_um"])],
                                 tuple(row[key] for key in ("legs", "sum_r_ohm", "max_leg_r_ohm",
                                                            "min_leg_r_ohm", "c_ground_ff", "c_coupling_ff")))


if __name__ == "__main__":
    unittest.main()
