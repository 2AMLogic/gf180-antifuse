"""Regression checks for projected empty area of the unfilled addressed array."""

import gzip
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import unittest

try:
    import klayout.db as db
except ImportError:
    db = None

ARRAY = Path(__file__).resolve().parents[1] / "layout/array_32x32"


class EvidenceTest(unittest.TestCase):
    def test_evidence_identifies_the_delivered_layout(self):
        record = json.loads((ARRAY / "compact/evidence.json").read_text())
        fingerprint = hashlib.sha256(
            (ARRAY / "array_32x32.gds").read_bytes()
        ).hexdigest()
        self.assertEqual(record["compact"]["gds_sha256"], fingerprint)
        self.assertEqual(record["native_drc"]["gds_sha256"], fingerprint)
        result = record["native_lvs"]["cases"]["array"]
        self.assertEqual(result["tested_gds_sha256"], fingerprint)
        self.assertTrue(result["strict_match"])


class CuratedLvsTest(unittest.TestCase):
    """The released-deck LVS record is bound to the committed stream and its reports."""

    @classmethod
    def setUpClass(cls):
        cls.record = json.loads((ARRAY / "compact/evidence.json").read_text())
        cls.separate = cls.record["curated_lvs"]
        cls.combined = cls.report(cls.separate["combined"])
        cls.control = cls.report(cls.separate["two_finger_control"])
        cls.fix = cls.report(cls.separate["fix_commit"])
        spec = importlib.util.spec_from_file_location(
            "klt_lvs", ARRAY / "compact/klt_lvs.py"
        )
        cls.runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.runner)

    @staticmethod
    def report(case):
        with gzip.open(ARRAY / "compact" / case["report"], "rt") as stream:
            return json.load(stream)

    @staticmethod
    def digest(path):
        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_combined_report_is_bound_to_the_committed_stream(self):
        for key in ("counts", "category_counts"):
            self.assertEqual(self.combined[key], self.separate["combined"][key])
        self.assertEqual(self.combined["status"], "mismatch")
        self.assertEqual(self.combined["options"]["combine_devices"], True)
        request = json.loads((ARRAY / "compact/lvs_request.json").read_text())
        self.assertEqual(request["options"]["combine_devices"], True)
        self.assertEqual(
            self.combined["environment"]["layout_sha256"],
            self.digest(ARRAY / "array_32x32.gds"),
        )
        self.assertEqual(
            self.combined["environment"]["reference_sha256"],
            self.digest(ARRAY / "reference.spice"),
        )
        self.assertEqual(self.combined["provenance"]["klt_version"], "0.9.2")

    def test_combined_run_extracts_the_native_device_count(self):
        native = self.record["native_lvs"]["cases"]["array"]
        self.assertTrue(native["strict_match"])
        devices = sum(native["layout_devices"].values())
        self.assertEqual(
            self.combined["counts"]["devices"],
            {"layout": devices, "reference": devices, "matched": devices - 86},
        )

    def test_separate_run_differs_by_one_finger_per_folded_gate(self):
        recorded = self.separate["counts"]["devices"]
        self.assertEqual(self.separate["options"]["combine_devices"], False)
        self.assertEqual(recorded, {"layout": 3596, "reference": 3511, "matched": 1910})
        lines = (ARRAY / "reference.spice").read_text().splitlines()
        folded = sum(line.endswith(" pg_n06") for line in lines)
        self.assertEqual(recorded["layout"] - recorded["reference"], folded)
        self.assertEqual(
            self.control["counts"]["devices"]["reference"], recorded["layout"]
        )

    def test_two_finger_control_changes_only_the_pass_gate_subcircuit(self):
        self.assertEqual(self.control["options"]["combine_devices"], False)
        self.assertEqual(
            self.control["environment"]["layout_sha256"],
            self.combined["environment"]["layout_sha256"],
        )
        source = (ARRAY / "reference.spice").read_text()
        drawn = self.runner.two_finger_reference(source)
        self.assertEqual(
            drawn.replace(self.runner.TWO_FINGER, self.runner.ONE_FINGER), source
        )
        self.assertEqual(
            self.control["environment"]["reference_sha256"],
            hashlib.sha256(drawn.encode()).hexdigest(),
        )
        for key in ("counts", "category_counts"):
            self.assertEqual(
                self.control[key], self.separate["two_finger_control"][key]
            )
        with self.assertRaises(ValueError):
            self.runner.two_finger_reference("")

    def test_build_with_the_body_fix_matches_with_fingers_combined(self):
        recorded = self.separate["fix_commit"]
        self.assertEqual(recorded["report"], self.runner.REPORTS["fix_commit"])
        self.assertEqual(recorded["klt_git_commit"], self.runner.FIX_COMMIT)
        self.assertEqual(
            self.fix["provenance"]["klt_git_commit"], self.runner.FIX_COMMIT
        )
        self.assertEqual(self.fix["options"]["combine_devices"], True)
        self.assertEqual(self.fix["status"], "match")
        self.assertEqual(self.fix["body_verification"]["status"], "verified")
        for key in ("counts", "category_counts", "category_error_counts"):
            self.assertEqual(self.fix[key], recorded[key])
        for key in ("layout_sha256", "reference_sha256"):
            self.assertEqual(
                self.fix["environment"][key], self.combined["environment"][key]
            )
        native = self.record["native_lvs"]["cases"]["array"]
        self.assertEqual(
            self.fix["counts"]["devices"]["matched"],
            sum(native["layout_devices"].values()),
        )
        self.assertEqual(
            self.fix["counts"]["nets"]["matched"], native["pairs"]["net"]["Match"]
        )
        self.assertEqual(
            self.fix["counts"]["pins"]["matched"], native["pairs"]["pin"]["Match"]
        )

    def test_residual_is_the_archived_floorplan_residual(self):
        archived = json.loads((ARRAY / "lvs_report.json").read_text())
        for report, fingers in ((self.combined, 1), (self.control, 2), (archived, 2)):
            unmatched = {
                m["device"]["reference"]
                for m in report["mismatches"]
                if m["category"] == "device.unmatched"
            }
            self.assertEqual(len(unmatched), 86 * fingers)
            self.assertEqual(
                len({re.sub(r"_F\d+$", "", name) for name in unmatched}), 86
            )
            self.assertEqual(
                report["category_counts"]["device.unmatched"], 86 * fingers
            )
            nets = report["counts"]["nets"]
            self.assertEqual(
                (nets["layout"], nets["reference"], nets["matched"]), (1697, 1611, 1524)
            )
            merged = [
                m["net"]["reference"]
                for m in report["mismatches"]
                if m["category"] == "net.merged"
            ]
            self.assertEqual(merged, ["VDDH_II"])
            split = [
                m["net"]["layout"]
                for m in report["mismatches"]
                if m["category"] == "net.split"
            ]
            self.assertEqual(
                [name for name in split if not name.startswith("\\$")], ["VDDH_II"]
            )
            self.assertEqual(len(split), 87)


@unittest.skipIf(db is None, "requires Python KLayout")
class OpenAreaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "open_area", ARRAY / "compact/area.py"
        )
        cls.metric = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.metric)

    def test_union_clipping_hierarchy_and_strict_threshold(self):
        layout = db.Layout()
        top = layout.create_cell("test")
        device = layout.create_cell("tap")
        device.shapes(layout.layer(22, 0)).insert(db.Box(0, 0, 10, 100))
        top.insert(db.CellInstArray(device.cell_index(), db.Trans()))
        top.insert(db.CellInstArray(device.cell_index(), db.Trans(90, 0)))
        top.shapes(layout.layer(34, 0)).insert(db.Box(-20, 0, 80, 100))
        top.shapes(layout.layer(46, 0)).insert(db.Box(0, 0, 80, 100))
        top.shapes(layout.layer(22, 4)).insert(db.Box(-50, -50, 150, 150))
        self.assertEqual(self.metric.areas(layout), (db.Box(0, 0, 100, 100), 1000))
        with self.assertRaisesRegex(ValueError, "below 10%"):
            self.metric.require_compact(layout)
        top.shapes(layout.layer(34, 0)).insert(db.Box(80, 0, 81, 100))
        self.metric.require_compact(layout)

    def test_delivered_streams(self):
        before = self.metric.measure(ARRAY / "baseline/array_32x32.gds")
        after = self.metric.measure(ARRAY / "array_32x32.gds")
        self.assertAlmostEqual(before["empty_percent"], 79.45576438, places=6)
        self.assertLess(after["empty_percent"], 10)
        evidence = json.loads((ARRAY / "compact/evidence.json").read_text())
        for measured, recorded in (
            (before, evidence["original"]),
            (after, evidence["compact"]),
        ):
            self.assertEqual(measured, {key: recorded[key] for key in measured})
        self.assertLess(after["device_box_area_um2"], before["device_box_area_um2"])
        self.assertLess(after["full_macro_area_um2"], before["full_macro_area_um2"])


@unittest.skipIf(db is None, "requires Python KLayout")
class OrientationControlTest(unittest.TestCase):
    """The MDN.10d control record is bound to a rebuildable layout and its report."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "orientation_control", ARRAY / "compact/orientation_control.py"
        )
        cls.control = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.control)
        evidence = json.loads((ARRAY / "compact/evidence.json").read_text())
        cls.record = evidence["native_drc"]["orientation_control"]

    def test_control_layout_rebuilds_to_the_recorded_hash(self):
        import tempfile

        with tempfile.TemporaryDirectory() as temp:
            gds = Path(temp) / "orientation_control.gds"
            self.control.build(gds)
            fingerprint = hashlib.sha256(gds.read_bytes()).hexdigest()
        self.assertEqual(fingerprint, self.record["gds_sha256"])

    def test_committed_report_marks_only_the_rotated_copy(self):
        counted = self.control.markers(ARRAY / "compact" / self.record["database"])
        self.assertEqual(counted, self.record["MDN.10d_marker_cells"])
        self.assertEqual(sum(counted.values()), 2)
        self.assertTrue(all(cell.endswith(":r90") for cell in counted))
        self.assertEqual(
            self.record["MDN.10d_markers"],
            {"rotated_original": 2, "unrotated_original": 0},
        )


if __name__ == "__main__":
    unittest.main()
