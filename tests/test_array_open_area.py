"""Regression checks for projected empty area of the unfilled addressed array."""

import gzip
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
REPEAT = ARRAY / "compact/repeats/linux-x86_64"
DISPUTED = ("MDN.10c", "MDN.5c", "MDP.4b")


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


class UbuntuRepeatTest(unittest.TestCase):
    """The second Ubuntu run is bound to its database, its log and the first run."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("native_repeat", ARRAY / "compact/repeat.py")
        cls.repeat = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.repeat)
        cls.record = json.loads((REPEAT / "evidence.json").read_text())
        cls.native_drc = json.loads((ARRAY / "compact/evidence.json").read_text())["native_drc"]

    def test_second_run_repeats_the_first_marker_by_marker(self):
        first = self.repeat.read(REPEAT / self.record["first_run"]["database"])
        rerun = self.repeat.read(REPEAT / self.record["rerun"]["raw_report"])
        self.assertEqual(first["markers"], rerun["markers"])
        comparison = self.repeat.compare(first, rerun)
        self.assertEqual(self.record["comparison"], comparison)
        self.assertTrue(comparison["markers_identical"])
        self.assertTrue(comparison["declared_categories_identical"])
        self.assertTrue(comparison["database_identical_except_generator"])
        self.assertEqual(comparison["only_in_first"], 0)
        self.assertEqual(comparison["only_in_rerun"], 0)
        self.assertEqual(comparison["rule_delta_rerun_minus_first"], {})
        for run in (self.record["first_run"], self.record["rerun"]):
            self.assertEqual(run["total"], 259)
            self.assertEqual(run["category_count"], 770)
            self.assertEqual(run["rule_counts"], self.native_drc["ubuntu_x86_64"]["rule_counts"])
        self.assertTrue(set(DISPUTED).isdisjoint(rule for rule, _, _ in rerun["markers"]))

    def test_record_is_bound_to_the_committed_files(self):
        first, rerun, binary = (self.record["first_run"], self.record["rerun"],
                                self.record["klayout_binary"])
        self.assertEqual(hashlib.sha256((REPEAT / first["database"]).read_bytes()).hexdigest(),
                         first["database_sha256"])
        for name, key in (("raw_report", "raw_report_sha256"), ("log", "log_sha256")):
            self.assertEqual(hashlib.sha256((REPEAT / rerun[name]).read_bytes()).hexdigest(), rerun[key])
        self.assertEqual(rerun["input_sha256"], self.native_drc["gds_sha256"])
        self.assertEqual(rerun["deck_sha256"], self.native_drc["deck_sha256"])
        self.assertEqual(rerun["input_sha256"],
                         hashlib.sha256((ARRAY / "array_32x32.gds").read_bytes()).hexdigest())
        self.assertEqual(rerun["deck"], {"variant": "D", "decks": "all", "threads": "1"})
        self.assertRegex(binary["version"], r"^KLayout \d+\.\d+\.\d+")
        self.assertTrue(binary["same_as_first_run"])
        self.assertEqual(first["klayout_binary_sha256"], binary["sha256"])
        self.assertNotEqual(first["generator"], rerun["generator"])

    def test_evidence_summary_agrees_with_the_record(self):
        rerun, binary = self.record["rerun"], self.record["klayout_binary"]
        for block in ("ubuntu_x86_64", "ubuntu_x86_64_rerun"):
            summary = self.native_drc[block]
            self.assertEqual(summary["klayout_binary_sha256"], binary["sha256"])
            self.assertEqual(summary["klayout_cli"], binary["version"].removeprefix("KLayout "))
            self.assertEqual(summary["declared_categories"], rerun["category_count"])
            self.assertEqual(summary["marker_count"], rerun["total"])
            self.assertEqual(summary["rule_counts"], rerun["rule_counts"])
        linked = self.native_drc["ubuntu_x86_64_rerun"]
        self.assertEqual(linked["date"], rerun["date"])
        self.assertEqual(linked["deck_sha256"], rerun["deck_sha256"])
        self.assertTrue(linked["markers_identical_to_first_run"])
        self.assertEqual((linked["database"], linked["log"], linked["record"]),
                         ("repeats/linux-x86_64/native.lyrdb.gz",
                          "repeats/linux-x86_64/native.log.gz",
                          "repeats/linux-x86_64/evidence.json"))

    def test_log_shows_the_disputed_rules_running_to_completion(self):
        rerun = self.record["rerun"]
        with gzip.open(REPEAT / rerun["log"], "rt") as stream:
            log = stream.read()
        self.assertEqual(rerun["deck_exit_status"], 0)
        for rule in DISPUTED:
            self.assertIn(f"Executing rule {rule}", log)
        self.assertIn("Starting running GF180MCU Klayout DRC runset on array_32x32.gds", log)
        self.assertIn("DRC RESULT: FAILURE (259 violation(s))", log)
        self.assertIn("DRC Total Run time", log)
        self.assertNotRegex(log, r"(?m)^ERROR")


if __name__ == "__main__":
    unittest.main()
