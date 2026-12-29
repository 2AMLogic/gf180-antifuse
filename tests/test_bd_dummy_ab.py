"""The dummy-finger A/B collector (sim/breakdown-detect/dummy_ab.py, issue #817) compares only complete runs.

Synthetic `klt sim` reports; nothing is submitted and no PDK is needed.
"""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

AB = load_module(ROOT / "sim" / "breakdown-detect" / "dummy_ab.py", "bd_dummy_ab")


def complete_report() -> dict:
    values = [{"name": name, "value": 0.0} for name in sorted(AB.M.expected_names("fe_lat"))]
    return {"status": "pass", "corners": [
        {"corner_id": f"{p}/{t}/{vdd}/{vpp}", "process": p, "temperature_c": t,
         "supply_v": {"vdd": vdd, "vpp": vpp}, "status": "pass", "measurements": values}
        for p, t, vdd, vpp in sorted(AB.expected_units())]}


class Collector(unittest.TestCase):
    def test_the_matrix_is_ninety_points_and_a_complete_report_passes(self):
        self.assertEqual(len(AB.expected_units()), 90)
        self.assertEqual(AB.problems(complete_report()), [])

    def test_no_report_and_no_corners_are_incomplete(self):
        self.assertEqual(AB.problems(None), ["no report"])
        self.assertIn("90 missing", AB.problems({"status": "error", "corners": []}))

    def test_one_point_repeated_is_not_ninety_points(self):
        report = complete_report()
        report["corners"] = report["corners"][:1] * 90
        self.assertEqual(AB.problems(report), ["89 missing", "89 repeated"])

    def test_a_failed_unconverged_or_partial_row_is_incomplete(self):
        for change, expected in (
                ({"status": "error"}, "1 non-passing"),
                ({"diagnostics": [{"severity": "warning", "code": "nonconvergence"}]}, "1 non-converged"),
                ({"measurements": []}, "1 without every reading")):
            report = complete_report()
            report["corners"][0].update(change)
            self.assertEqual(AB.problems(report), [expected])


if __name__ == "__main__":
    unittest.main()
