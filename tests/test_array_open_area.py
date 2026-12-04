"""Regression checks for projected empty area of the unfilled addressed array."""

import hashlib
import importlib.util
import json
from pathlib import Path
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
        cls.rotation = evidence["native_drc"]["array_rotation_control"]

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

    def test_rotated_array_rebuilds_to_the_recorded_hash(self):
        import tempfile

        with tempfile.TemporaryDirectory() as temp:
            gds = Path(temp) / "rotated.gds"
            self.control.build_rotated_array(gds)
            fingerprint = hashlib.sha256(gds.read_bytes()).hexdigest()
        self.assertEqual(fingerprint, self.rotation["rotated_gds_sha256"])

    def test_rotating_the_array_moves_the_markers_to_other_transistors(self):
        compact = ARRAY / "compact"
        for key in ("as_committed", "rotated_90"):
            run = self.rotation[key]
            self.assertEqual(self.control.markers(compact / run["database"]), run["MDN.10d_marker_cells"])
        before = set(self.rotation["as_committed"]["MDN.10d_marker_cells"])
        after = set(self.rotation["rotated_90"]["MDN.10d_marker_cells"])
        self.assertEqual(len(before), 4)
        self.assertTrue(all(cell.startswith("cell_candidate2") for cell in before))
        self.assertFalse(before & after)


if __name__ == "__main__":
    unittest.main()
