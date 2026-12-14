"""Regression checks for projected empty area of the unfilled addressed array."""

from collections import Counter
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

ROOT = Path(__file__).resolve().parents[1]
ARRAY = ROOT / "layout/array_32x32"
REPEAT = ARRAY / "compact/repeats/linux-x86_64"
ORIENTATION_REPEAT = ARRAY / "compact/orientation-repeats/linux-x86_64"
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

    def test_run_lvs_resolves_relative_paths_against_the_caller(self):
        import os
        import subprocess
        import sys
        import tempfile
        from unittest import mock

        report = {"category_counts": {}}
        seen = {}

        def fake_run(command, cwd, **kwargs):
            out = Path(command[command.index("-o") + 1])
            seen["out"], seen["request"], seen["cwd"] = out, Path(command[2]), cwd
            with gzip.open(out, "wt") as stream:
                json.dump(report, stream)
            return subprocess.CompletedProcess(command, 0, "", "")

        with tempfile.TemporaryDirectory() as work:
            old = os.getcwd()
            os.chdir(work)
            try:
                with mock.patch.object(self.runner.subprocess, "run", fake_run):
                    result = self.runner.run_lvs(
                        Path("req.json"), Path("out.json.gz"), [sys.executable]
                    )
                expected = Path(work).resolve()
            finally:
                os.chdir(old)
            self.assertEqual(result, report)
            self.assertEqual(seen["out"], expected / "out.json.gz")
            self.assertEqual(seen["request"], expected / "req.json")
            self.assertNotEqual(seen["cwd"], expected)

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
        bodies = self.fix["body_verification"]
        self.assertEqual(bodies["status"], "verified")
        self.assertEqual(recorded["body_verification"], bodies["status"])
        self.assertEqual(recorded["inspected_bodies"], bodies["inspected_count"])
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

    def test_released_0_10_0_lacks_the_fix_and_its_combining_can_fail(self):
        released = self.separate["release_0_10_0"]
        combined = self.report(released["combined"])
        incomplete = self.report(released["combine_incomplete"])
        self.assertEqual(
            released["combined"]["report"], self.runner.REPORTS["release_0_10_0"]
        )
        for report, status in ((combined, "mismatch"), (incomplete, "inconclusive")):
            self.assertEqual(report["provenance"]["klt_version"], "0.10.0")
            self.assertEqual(report["status"], status)
            self.assertEqual(report["options"]["combine_devices"], True)
            self.assertEqual(report["body_verification"]["status"], "unverified")
            for key in ("layout_sha256", "reference_sha256"):
                self.assertEqual(
                    report["environment"][key], self.combined["environment"][key]
                )
        for key in ("counts", "category_counts"):
            self.assertEqual(combined[key], released["combined"][key])
            self.assertEqual(incomplete[key], released["combine_incomplete"][key])
        self.assertEqual(combined["counts"], self.combined["counts"])
        self.assertNotIn("device.combine_incomplete", combined["category_counts"])
        self.assertEqual(incomplete["category_counts"]["device.combine_incomplete"], 1)
        self.assertEqual(incomplete["counts"], self.separate["counts"])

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


class OrientationRepeatHelperTest(unittest.TestCase):
    """The orientation summary and the limits check read what the deck reports, nothing else."""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "orientation_repeat", ARRAY / "compact/orientation_repeat.py"
        )
        cls.repeater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.repeater)

    def test_orientation_comes_from_the_variant_or_the_listed_reference(self):
        database = (
            "<report-database><cells>"
            "<cell><name>top</name><variant/><references></references></cell>"
            "<cell><name>dev</name><variant>r0</variant><layout-name>dev</layout-name>"
            "<references><ref><parent>top</parent><trans>r0 *1 0,0</trans></ref></references></cell>"
            "<cell><name>dev</name><variant>r90</variant><layout-name>dev$VAR1</layout-name>"
            "<references><ref><parent>top</parent><trans>r90 *1 30,0</trans></ref></references></cell>"
            "<cell><name>pair</name><variant/><layout-name>pair</layout-name>"
            "<references><ref><parent>top</parent><trans>r180 *1 0,0</trans></ref>"
            "<ref><parent>top</parent><trans>r270 *1 5,0</trans></ref></references></cell>"
            "</cells><items/></report-database>"
        )
        placed = self.repeater.rotations(database)
        self.assertEqual(placed, {"top": [], "dev:r0": ["r0"], "dev:r90": ["r90"],
                                  "pair": ["r180", "r270"]})
        polygon = ("polygon: (0.11,-2;0.11,2;0.27,2;0.27,-2)",)
        markers = Counter({("MDN.10d", "dev:r90", polygon): 2,
                           ("MDN.10d", "pair", ("edge: (0,0;1,0)",)): 1,
                           ("MDN.17", "dev:r90", ("edge: (0,0;1,0)",)): 3})
        self.assertEqual(self.repeater.by_orientation(markers, placed),
                         {"dev": {"r0": 0, "r90": 2}, "pair": {"r180/r270": 1}})
        self.assertEqual(self.repeater.mdn10d({"markers": markers}),
                         Counter({("MDN.10d", "dev:r90", polygon): 2,
                                  ("MDN.10d", "pair", ("edge: (0,0;1,0)",)): 1}))
        self.assertEqual(self.repeater.mdn10d_summary({"markers": markers, "text": database}),
                         {"by_cell": {"dev:r90": 2, "pair": 1},
                          "by_orientation": {"dev": {"r0": 0, "r90": 2}, "pair": {"r180/r270": 1}},
                          "total": 3})

    def test_limits_sort_the_markers_of_both_array_controls(self):
        masters = {cell: 2 for cell in self.repeater.EXCEPTED}
        broke = self.repeater.exception_limits({**masters, "ldn20": 1}, {**masters, "ldn20": 2})
        self.assertEqual(broke["as_committed"],
                         {"on_excepted_masters": masters, "outside_the_exception": {"ldn20": 1}})
        self.assertEqual(broke["rotated_90"],
                         {"on_excepted_masters": masters, "on_other_cells": {"ldn20": 2}})
        self.assertFalse(broke["rotation_control_holds"])
        holds = self.repeater.exception_limits(masters, {"ldn20": 2, "ldn25": 2})
        self.assertEqual(holds["as_committed"]["outside_the_exception"], {})
        self.assertEqual(holds["rotated_90"]["on_excepted_masters"], {})
        self.assertEqual(holds["rotated_90"]["on_other_cells"], {"ldn20": 2, "ldn25": 2})
        self.assertTrue(holds["rotation_control_holds"])
        self.assertEqual(holds["record"], "spec/mdn-10d-orientation-exception-decision.md")
        self.assertEqual(holds["excepted_masters"], list(self.repeater.EXCEPTED))


class UbuntuOrientationRepeatTest(unittest.TestCase):
    """The Ubuntu orientation controls are bound to their databases, their logs and the macOS controls."""

    STEM = {"isolated": "orientation-control", "as_committed": "rotation-control-r0",
            "rotated_90": "rotation-control-r90"}

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location(
            "orientation_repeat", ARRAY / "compact/orientation_repeat.py"
        )
        cls.repeater = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.repeater)
        cls.record = json.loads((ORIENTATION_REPEAT / "evidence.json").read_text())
        cls.native_drc = json.loads((ARRAY / "compact/evidence.json").read_text())["native_drc"]

    def reports(self, control):
        """Both databases of one control when macOS is present, else (None, rerun)."""
        rerun = self.repeater.read(ORIENTATION_REPEAT / control["rerun"]["raw_report"])
        if control["macos_arm64"].get("status") == "pending_macos_arm64_recapture":
            return None, rerun
        return self.repeater.read(ORIENTATION_REPEAT / control["macos_arm64"]["database"]), rerun

    def test_mdn10d_markers_match_macos_marker_by_marker(self):
        self.assertEqual(sorted(self.record["controls"]), ["as_committed", "isolated", "rotated_90"])
        for key, control in self.record["controls"].items():
            macos, rerun = self.reports(control)
            if macos is None:
                self.assertEqual(control["macos_arm64"]["status"], "pending_macos_arm64_recapture", key)
                self.assertEqual(self.native_drc["macos_arm64"]["status"], "pending_macos_arm64_recapture")
                self.assertTrue(set(DISPUTED).isdisjoint(rule for rule, _, _ in rerun["markers"]), key)
                continue
            self.assertEqual(self.repeater.mdn10d(macos), self.repeater.mdn10d(rerun), key)
            comparison = control["comparison"]
            self.assertEqual(comparison, self.repeater.compare(macos, rerun), key)
            self.assertEqual(comparison["only_in_rerun"], 0, key)
            self.assertEqual(control["rules_only_on_this_host"], {}, key)
            self.assertTrue(set(control["rules_only_in_macos"]) <= set(DISPUTED), key)
            self.assertEqual(sum(control["rules_only_in_macos"].values()), comparison["only_in_first"], key)
            self.assertTrue(control["MDN.10d"]["markers_identical"], key)
            self.assertTrue(control["MDN.10d"]["counts_identical"], key)

    def test_mdn10d_counts_by_cell_and_orientation_match_macos(self):
        for key, control in self.record["controls"].items():
            macos, rerun = self.reports(control)
            sides = (("rerun", rerun),) if macos is None else (("macos_arm64", macos), ("rerun", rerun))
            for side, report in sides:
                counted = control["MDN.10d"][side]
                self.assertEqual(counted["by_orientation"],
                                 self.repeater.by_orientation(report["markers"],
                                                              self.repeater.rotations(report["text"])),
                                 (key, side))
                by_cell = Counter(cell for (_, cell, _) in self.repeater.mdn10d(report).elements())
                self.assertEqual(counted["by_cell"], dict(sorted(by_cell.items())), (key, side))
                self.assertEqual(counted["total"], sum(counted["by_cell"].values()))
            if macos is not None:
                self.assertEqual(control["MDN.10d"]["macos_arm64"], control["MDN.10d"]["rerun"], key)
        recorded = {"isolated": self.native_drc["orientation_control"]["MDN.10d_marker_cells"]}
        for key in ("as_committed", "rotated_90"):
            recorded[key] = self.native_drc["array_rotation_control"][key]["MDN.10d_marker_cells"]
        for key, control in self.record["controls"].items():
            self.assertEqual(control["MDN.10d"]["rerun"]["by_cell"], recorded[key], key)
        rerun = {key: control["MDN.10d"]["rerun"]["by_orientation"]
                 for key, control in self.record["controls"].items()}
        self.assertEqual(rerun["isolated"], {"nfet_10v0_asym": {"r0": 0, "r90": 2}})
        self.assertEqual(rerun["as_committed"], {cell: {"r90": 2} for cell in self.repeater.EXCEPTED})
        self.assertEqual(rerun["rotated_90"], {"ldn20": {"r90": 2}, "ldn25": {"r270": 2}})

    def test_exception_limits_hold_on_ubuntu(self):
        limits = self.record["exception_limits"]
        totals = {key: {cell: sum(turns.values())
                        for cell, turns in control["MDN.10d"]["rerun"]["by_orientation"].items()}
                  for key, control in self.record["controls"].items()}
        self.assertEqual(limits,
                         self.repeater.exception_limits(totals["as_committed"], totals["rotated_90"]))
        self.assertEqual(limits["as_committed"]["on_excepted_masters"],
                         {cell: 2 for cell in self.repeater.EXCEPTED})
        self.assertEqual(limits["as_committed"]["outside_the_exception"], {})
        self.assertEqual(limits["rotated_90"]["on_excepted_masters"], {})
        self.assertEqual(limits["rotated_90"]["on_other_cells"], {"ldn20": 2, "ldn25": 2})
        self.assertTrue(limits["rotation_control_holds"])

    def test_excepted_masters_are_the_ones_the_decision_record_names(self):
        text = (ROOT / "spec/mdn-10d-orientation-exception-decision.md").read_text()
        decision = text.split("## Decision")[1].split("## Limits")[0]
        named = re.findall(r"`(cell_candidate2\w*)`", decision)
        self.assertEqual(sorted(self.repeater.EXCEPTED), sorted(named))

    def test_as_committed_control_agrees_with_the_ubuntu_production_run(self):
        control = self.record["controls"]["as_committed"]
        production = self.repeater.read(ARRAY / "compact" / self.native_drc["ubuntu_x86_64"]["database"])
        rerun = self.reports(control)[1]
        self.assertFalse(rerun["markers"] - production["markers"])
        self.assertEqual(self.repeater.mdn10d(production), self.repeater.mdn10d(rerun))

    def test_record_is_bound_to_the_committed_files(self):
        binary = self.record["klayout_binary"]
        self.assertRegex(binary["version"], r"^KLayout \d+\.\d+\.\d+")
        self.assertTrue(binary["same_as_ubuntu_production_run"])
        self.assertEqual(binary["sha256"], self.native_drc["ubuntu_x86_64"]["klayout_binary_sha256"])
        self.assertEqual(self.record["host"]["machine"], "x86_64")
        self.assertEqual(self.record["host"]["system"], "Linux")

        def fingerprint(path):
            return hashlib.sha256((ORIENTATION_REPEAT / path).read_bytes()).hexdigest()

        for key, control in self.record["controls"].items():
            macos, rerun = control["macos_arm64"], control["rerun"]
            for name, digested in (("raw_report", "raw_report_sha256"), ("log", "log_sha256")):
                self.assertEqual(fingerprint(rerun[name]), rerun[digested], (key, name))
            self.assertEqual(rerun["deck_exit_status"], 0, key)
            self.assertEqual(rerun["deck_sha256"], self.native_drc["deck_sha256"], key)
            self.assertEqual(rerun["deck"],
                             {"variant": "D", "decks": "all" if key == "isolated" else "ldnmos",
                              "threads": "1"}, key)
            self.assertEqual(rerun["input_sha256"], self.record["inputs"][key]["gds_sha256"], key)
            if macos.get("status") != "pending_macos_arm64_recapture":
                self.assertEqual(fingerprint(macos["database"]), macos["database_sha256"], key)
                self.assertNotEqual(macos["generator"], rerun["generator"], key)
                self.assertEqual(macos["klayout_binary_sha256"],
                                 self.native_drc["macos_arm64"]["klayout_binary_sha256"], key)
        inputs = self.record["inputs"]
        self.assertEqual(inputs["isolated"]["gds_sha256"],
                         self.native_drc["orientation_control"]["gds_sha256"])
        self.assertEqual(inputs["as_committed"]["gds_sha256"], self.native_drc["gds_sha256"])
        self.assertEqual(inputs["as_committed"]["gds_sha256"],
                         hashlib.sha256((ARRAY / "array_32x32.gds").read_bytes()).hexdigest())
        self.assertEqual(inputs["rotated_90"]["gds_sha256"],
                         self.native_drc["array_rotation_control"]["rotated_gds_sha256"])
        self.assertEqual(self.record["ldnmos_rule_sha256"],
                         self.native_drc["orientation_control"]["deck_rule"]["sha256"])

    def test_evidence_summary_links_the_ubuntu_databases(self):
        binary = self.record["klayout_binary"]
        prefix = "orientation-repeats/linux-x86_64/"
        linked = self.native_drc["orientation_control"]["ubuntu_x86_64"]
        rerun = self.record["controls"]["isolated"]["rerun"]
        self.assertEqual((linked["database"], linked["log"], linked["record"]),
                         (prefix + "orientation-control.lyrdb.gz", prefix + "orientation-control.log.gz",
                          prefix + "evidence.json"))
        self.assertEqual(linked["date"], rerun["date"])
        self.assertEqual(linked["klayout_binary_sha256"], binary["sha256"])
        self.assertEqual(linked["klayout_cli"], binary["version"].removeprefix("KLayout "))
        self.assertEqual(linked["declared_categories"], rerun["category_count"])
        self.assertEqual(linked["marker_count"], rerun["total"])
        self.assertEqual(linked["rule_counts"], rerun["rule_counts"])
        self.assertEqual(linked["MDN.10d_marker_cells"],
                         self.record["controls"]["isolated"]["MDN.10d"]["rerun"]["by_cell"])
        self.assertEqual(linked["MDN.10d_markers"], {"rotated_original": 2, "unrotated_original": 0})
        if self.native_drc["macos_arm64"].get("status") != "pending_macos_arm64_recapture":
            self.assertTrue(linked["MDN.10d_markers_identical_to_macos"])
        linked = self.native_drc["array_rotation_control"]["ubuntu_x86_64"]
        self.assertEqual(linked["record"], prefix + "evidence.json")
        self.assertEqual(linked["date"], self.record["controls"]["as_committed"]["rerun"]["date"])
        self.assertEqual(linked["klayout_binary_sha256"], binary["sha256"])
        if self.native_drc["macos_arm64"].get("status") != "pending_macos_arm64_recapture":
            self.assertTrue(linked["MDN.10d_markers_identical_to_macos"])
        for key in ("as_committed", "rotated_90"):
            control = self.record["controls"][key]
            self.assertEqual(linked[key]["database"], prefix + self.STEM[key] + ".lyrdb.gz")
            self.assertEqual(linked[key]["log"], prefix + self.STEM[key] + ".log.gz")
            self.assertEqual(linked[key]["rule_counts"], control["rerun"]["rule_counts"])
            self.assertEqual(linked[key]["MDN.10d_marker_cells"], control["MDN.10d"]["rerun"]["by_cell"])

    def test_logs_show_each_deck_running_to_completion(self):
        for key, control in self.record["controls"].items():
            rerun = control["rerun"]
            with gzip.open(ORIENTATION_REPEAT / rerun["log"], "rt") as stream:
                log = stream.read()
            self.assertIn("Number of threads for DRC functions: 1", log, key)
            self.assertIn("Run mode: deep", log, key)
            self.assertIn("Executing rule MDN.10d", log, key)
            self.assertIn(f"DRC RESULT: FAILURE ({rerun['total']} violation(s))", log, key)
            self.assertIn("DRC Total Run time", log, key)
            self.assertNotRegex(log, r"(?m)^ERROR")
            selected = set(re.search(r"(?m)^.*Selected decks: (.*)$", log).group(1).split(", "))
            if rerun["deck"]["decks"] == "ldnmos":
                self.assertEqual(selected, {"ldnmos"}, key)
            else:
                self.assertTrue({"ldnmos", "ldpmos"} <= selected, key)
            self.assertIn("DRC Run Report: " + self.STEM[key] + ".lyrdb", log, key)


if __name__ == "__main__":
    unittest.main()
