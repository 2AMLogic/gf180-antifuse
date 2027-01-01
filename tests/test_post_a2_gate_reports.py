"""The committed post-A2 gate-level reports (issue #820) check out offline, and
the check rejects a changed input, a report bound to another route, an
annotated run without SDF annotation and an N = 32 SDF report that the
signoff manifest does not pin for 7.digital. No simulator. Stdlib only.
"""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rtl"))
import check_gate_report_a2 as gate  # noqa: E402

LEGS = [(n, mode) for n in gate.BUILDS for mode in gate.MODES]


class PostA2GateReportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for n, mode in LEGS:
            p = gate.paths(n, mode)
            extra = [p["sums"], p["sta_pins"], p["netlist"], p["def"], p["spef"]]
            for name in gate.pinned_files(n, mode) + extra + [gate.MANIFEST]:
                (self.root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, self.root / name)

    def edit_report(self, n, mode, change):
        """Change a report and re-pin it, so only the report check can object."""
        p = gate.paths(n, mode)
        path = self.root / p["report"]
        report = json.loads(path.read_text())
        change(report)
        path.write_text(json.dumps(report))
        sums = self.root / p["sums"]
        sums.write_text("".join(f"{gate.sha256(self.root / f)}  {f}\n"
                                for f in gate.pinned_files(n, mode)))

    def rejects(self, n, mode, message):
        with self.assertRaisesRegex(gate.CheckError, message):
            gate.check(self.root, n, mode)

    def test_committed_reports_pass(self):
        for n, mode in LEGS:
            with self.subTest(n=n, mode=mode):
                self.assertEqual(gate.check(self.root, n, mode)["test_count"], 27)

    def test_changed_input_is_rejected(self):
        for n, mode in LEGS:
            with self.subTest(n=n, mode=mode):
                suite = gate.paths(n, mode)["suites"][0]
                original = (self.root / suite).read_bytes()
                (self.root / suite).write_bytes(original + b"\n")
                self.rejects(n, mode, "input digest mismatch")
                (self.root / suite).write_bytes(original)

    def test_dropped_pin_is_rejected(self):
        sums = self.root / gate.paths(32, "sdf")["sums"]
        sums.write_text("".join(sums.read_text().splitlines(True)[:-1]))
        self.rejects(32, "sdf", "does not name exactly")

    def test_report_of_another_route_is_rejected(self):
        for mode in gate.MODES:
            with self.subTest(mode=mode):
                other = json.loads((ROOT / gate.paths(3, mode)["report"]).read_text())
                repo = next(s for s in other["environment"]["sources"] if s["scope"] == "repo")

                def rebind(report):
                    sources = report["environment"]["sources"]
                    sources[[s["scope"] for s in sources].index("repo")] = repo

                self.edit_report(32, mode, rebind)
                self.rejects(32, mode, "not bound to the route")

    def test_route_differing_from_the_sta_pins_is_rejected(self):
        p = gate.paths(32, "sdf")
        with (self.root / p["def"]).open("a") as handle:
            handle.write("\n")
        self.edit_report(32, "sdf", lambda report: None)
        self.rejects(32, "sdf", "differs from rtl/sta/a2/inputs.sha256")

    def test_missing_annotation_is_rejected(self):
        for n in gate.BUILDS:
            for annotation in (None, {"annotated": False}):
                with self.subTest(n=n, annotation=annotation):
                    self.edit_report(n, "sdf", lambda r: r["environment"].update(sdf=annotation))
                    self.rejects(n, "sdf", "missing SDF annotation")

    def test_n32_sdf_report_must_be_the_signoff_citation(self):
        path = self.root / gate.MANIFEST
        committed = json.loads(path.read_text())
        historical = committed["historical_evidence"]["7.digital"]
        for change in (lambda m: m["evidence"].pop("7.digital"),
                       lambda m: m["evidence"].update({"7.digital": historical}),
                       lambda m: m["evidence"]["7.digital"].update(sdf_sha256="0" * 64)):
            with self.subTest(change=change):
                manifest = json.loads(json.dumps(committed))
                change(manifest)
                path.write_text(json.dumps(manifest))
                self.rejects(32, "sdf", "7.digital does not cite")
                # the N = 3 route and the zero-delay leg carry no signoff pin
                self.assertEqual(gate.check(self.root, 3, "sdf")["test_count"], 27)
                self.assertEqual(gate.check(self.root, 32, "zero-delay")["test_count"], 27)

    def test_drifted_live_sdf_is_rejected(self):
        p = gate.paths(32, "sdf")
        sdf = self.root / "other.sdf"
        sdf.write_text("(DELAYFILE)\n")
        with self.assertRaisesRegex(gate.CheckError, "regenerated SDF differs"):
            gate.check_report(self.root, 32, "sdf", self.root / p["report"], sdf)


if __name__ == "__main__":
    unittest.main()
