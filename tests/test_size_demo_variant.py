"""Check the Run 3 placement request against the routed and pad-frame inputs."""

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "spec/run3-demo-sizing.json"


class DemoSizing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads(REPORT.read_text())

    def test_pad_counts_and_shuttle_floor(self):
        slot = self.report["standard_quarter_slot"]
        old_pads = json.loads((ROOT / "layout/run3_top/pad_table.json").read_text())[
            "pads"
        ]
        self.assertEqual(slot["physical_pads"], len(old_pads) + 8)
        self.assertEqual(slot["outline_um"], [1936, 2531])
        self.assertEqual(slot["die_area_um2"], 1936 * 2531)
        pads = self.report["demo_pads"]
        self.assertEqual(set(pads["dedicated"]), {"VPP", "VDDH_I", "VCLAMP", "IREF"})
        self.assertEqual(
            set(pads["host_signals"]), {"SCLK", "CS_N", "MOSI", "MISO", "clk", "rst_n"}
        )
        self.assertEqual(pads["used_physical_pads"], 10 + pads["host_power_pads"])
        self.assertEqual(self.report["standalone_bits_in_budget"], 0)

    def test_partition_budget_and_first_excluded_square(self):
        report = self.report
        pnr = json.loads(
            (ROOT / "rtl/pnr/antifuse_digital_top.pnr.report.json").read_text()
        )
        self.assertEqual(report["digital_die_area_um2"], pnr["die_area_um2"])
        self.assertEqual(report["target"]["n"], 2)
        capacity = report["largest_in_budget"]
        outside = report["first_over_budget"]
        self.assertEqual(outside["n"], capacity["n"] + 1)
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        for entry in [report["target"], capacity, outside]:
            w, h = entry["core_outline_um"]
            self.assertEqual(entry["bits"], entry["n"] ** 2)
            self.assertEqual(entry["charged_area_um2"], w * h + 4 * 104 * 350)
            self.assertIn(
                f"| {w} × {h} | {w * h:,} | {4 * 104 * 350:,} | "
                f"{entry['charged_area_um2'] / 1e6:.6f} |",
                record,
            )
        self.assertLessEqual(report["target"]["charged_area_um2"], report["budget_um2"])
        self.assertLessEqual(capacity["charged_area_um2"], report["budget_um2"])
        self.assertGreater(outside["charged_area_um2"], report["budget_um2"])

    @unittest.skipUnless(shutil.which("klt"), "regeneration needs klt stats")
    def test_regenerate_from_committed_gds(self):
        output = subprocess.check_output(
            [sys.executable, "-I", str(ROOT / "scripts/size_demo_variant.py")], cwd=ROOT
        )
        self.assertEqual(output, REPORT.read_bytes())


if __name__ == "__main__":
    unittest.main()
