"""Check the Run 3 placement request against the routed and pad-frame inputs."""

import hashlib
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "spec/run3-demo-sizing.json"
sys.path.insert(0, str(ROOT / "sim/harness"))
import pdk as pdk_pin

ENV_STAMP_KEYS = {"host_id", "os", "python_version", "klt_version", "klayout_version"}
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
HOST_ID_RE = re.compile(r"^host-[0-9a-f]{8}$")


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

    def test_candidates_target_assignment_and_markdown_table(self):
        report = self.report
        pnr = json.loads(
            (ROOT / "rtl/pnr/antifuse_digital_top.pnr.report.json").read_text()
        )
        self.assertEqual(report["digital_die_area_um2"], pnr["die_area_um2"])
        bboxes = report["measured_gds_bbox_wh_um"]
        self.assertEqual(bboxes["A2x_Gmin"], bboxes["Gmin"])
        self.assertEqual(bboxes["A2x_G2x"], bboxes["G2x"])

        candidates = report["candidates"]
        self.assertEqual([c["n"] for c in candidates], list(range(2, 33)))
        by_n = {c["n"]: c for c in candidates}

        target = report["target"]
        self.assertEqual(target["n"], 3)
        self.assertEqual(target["bits"], 9)
        self.assertEqual(target, by_n[3])
        self.assertEqual(by_n[2]["core_outline_um"], target["core_outline_um"])
        self.assertEqual(by_n[2]["charged_area_um2"], target["charged_area_um2"])
        self.assertEqual(target["left_column_height_um"], 294)
        self.assertEqual(target["right_column_height_um"], 242)
        self.assertAlmostEqual(target["right_column_height_fill"], 242 / 294, places=6)

        assign = report["target_site_assignment"]
        grid = assign["grid_row_col"]
        self.assertEqual(len(grid), 3)
        for r in range(3):
            self.assertEqual(len(grid[r]), 3)
            self.assertEqual({grid[r][c] for c in range(3)}, {"Gmin", "G2x"})
            self.assertEqual({grid[c][r] for c in range(3)}, {"Gmin", "G2x"})
        flat = [cell for row in grid for cell in row]
        self.assertEqual(flat.count("Gmin"), 5)
        self.assertEqual(flat.count("G2x"), 4)
        self.assertEqual(
            assign["counts"]["Gmin"],
            {"total": 5, "intact_controls_min": 1, "programmable_max": 4},
        )
        self.assertEqual(
            assign["counts"]["G2x"],
            {"total": 4, "intact_controls_min": 1, "programmable_max": 3},
        )

        capacity = report["largest_in_budget"]
        outside = report["first_over_budget"]
        self.assertEqual(capacity, by_n[4])
        self.assertEqual(outside, by_n[5])
        self.assertEqual(outside["n"], capacity["n"] + 1)

        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        for entry in [by_n[2], target, capacity, outside]:
            w, h = entry["core_outline_um"]
            lh = entry["left_column_height_um"]
            rh = entry["right_column_height_um"]
            pct = entry["right_column_height_fill"] * 100
            self.assertEqual(entry["bits"], entry["n"] ** 2)
            self.assertEqual(entry["charged_area_um2"], w * h + 4 * 104 * 350)
            self.assertIn(
                f"| {w} × {h} | {w * h:,} | {4 * 104 * 350:,} | "
                f"{entry['charged_area_um2'] / 1e6:.6f} | "
                f"{rh} / {lh} µm ({pct:.1f}%) |",
                record,
            )
        self.assertLessEqual(target["charged_area_um2"], report["budget_um2"])
        self.assertLessEqual(capacity["charged_area_um2"], report["budget_um2"])
        self.assertGreater(outside["charged_area_um2"], report["budget_um2"])

    @unittest.skipUnless(shutil.which("klt"), "needs klt")
    def test_pl_driven_10v_fix_exceeds_budget(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import size_demo_variant as sdv

        def wh(cell):
            return sdv.bbox(f"layout/array_addressing/{cell}/{cell}.gds")

        masters = self.report["measured_gds_bbox_wh_um"]
        fix = sdv.pl_driven_10v_placement(3, masters, wh("ls_hv10"), wh("pg_n10"))
        self.assertEqual(fix["core_outline_um"], [363, 304])
        self.assertEqual(fix["core_area_um2"], 110352)
        self.assertEqual(fix["charged_area_um2"], 255952)
        self.assertEqual(fix["over_budget_um2"], 5952)
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        self.assertIn("363 × 304", record)
        self.assertIn("0.255952 mm²", record)

    def test_provenance_pins_and_input_hashes(self):
        prov = self.report["provenance"]
        self.assertEqual(prov["schema_version"], 1)
        self.assertRegex(prov["host_id"], HOST_ID_RE)
        self.assertTrue(prov["klt_version"])
        self.assertTrue(prov["python_version"])
        self.assertEqual(prov["pdk"]["variant"], "gf180mcuD")
        self.assertEqual(prov["pdk"]["open_pdks"], pdk_pin.PINNED_OPEN_PDKS)

        paths = prov["paths"]
        hashes = prov["input_hashes"]
        self.assertEqual(set(paths), set(hashes))
        self.assertGreaterEqual(
            set(paths),
            {
                "Gmin",
                "G2x",
                "A2x_Gmin",
                "A2x_G2x",
                "level_shifter",
                "pass_gate",
                "digital",
                "pnr_report",
                "economy_report",
                "pad_table",
                "regions",
            },
        )
        for label, entry in paths.items():
            self.assertEqual(entry["scope"], "repo")
            rel = entry["path"]
            self.assertFalse(rel.startswith("/"))
            digest = hashes[label]
            self.assertRegex(digest, SHA256_RE)
            actual = "sha256:" + hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
            self.assertEqual(digest, actual, label)

    @unittest.skipUnless(shutil.which("klt"), "regeneration needs klt")
    def test_regenerate_from_committed_gds(self):
        subprocess.run(
            [
                sys.executable,
                "-I",
                str(ROOT / "scripts/size_demo_variant.py"),
                "--check",
            ],
            cwd=ROOT,
            check=True,
        )
        fresh = json.loads(
            subprocess.check_output(
                [sys.executable, "-I", str(ROOT / "scripts/size_demo_variant.py")],
                cwd=ROOT,
            )
        )
        committed = json.loads(REPORT.read_text())
        for doc in (committed, fresh):
            for key in ENV_STAMP_KEYS:
                self.assertIn(key, doc["provenance"])
                doc["provenance"].pop(key)
        self.assertEqual(fresh, committed)
        subprocess.run(
            ["klt", "env-provenance", "lint-envelope", str(REPORT)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )


if __name__ == "__main__":
    unittest.main()
