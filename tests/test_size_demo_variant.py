"""Check the Run 3 placement request against the routed and pad-frame inputs."""

import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "spec/run3-demo-sizing.json"
sys.path.insert(0, str(ROOT / "sim/harness"))
sys.path.insert(0, str(ROOT / "scripts"))
import pdk as pdk_pin
import size_demo_variant as sdv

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

    def test_host_request_uses_placed_baseline(self):
        target = self.report["target"]
        self.assertEqual(target["source"], "layout/demo_top/pad_table.json")
        table = json.loads((ROOT / target["source"]).read_text())
        placed = table["area"]["measured_with_array_3x3"]
        self.assertEqual(target["n"], 3)
        self.assertEqual(target["bits"], len(table["site_assignment"]["sites"]))
        self.assertEqual(target["bits"], target["n"] ** 2)
        self.assertEqual(target["core_outline_um"], placed["core_outline_um"])
        self.assertEqual(target["core_area_um2"], math.prod(placed["core_outline_um"]))
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        for field, basis in (
            ("charged_area_um2", "full_ring_pitch"),
            ("lef_cell_charged_area_um2", "lef_cell_footprint"),
        ):
            self.assertEqual(target[field], placed[basis]["total_um2"])
            self.assertEqual(
                target[field], target["core_area_um2"] + placed[basis]["pad_area_um2"]
            )
            excess = target[field] - self.report["budget_um2"]
            self.assertGreater(excess, 0)
            self.assertIn(
                f"| **{target[field] / 1e6:.6f} mm²** | {excess:,} µm² |", record
            )
        self.assertIsNone(self.report["program_read_path"]["committed_area_um2"])

    def test_candidates_target_assignment_and_markdown_table(self):
        report = self.report
        pnr = json.loads(
            (ROOT / "rtl/pnr/a2/antifuse_digital_top.pnr.report.json").read_text()
        )
        self.assertEqual(report["digital_die_area_um2"], pnr["die_area_um2"])
        bboxes = report["measured_gds_bbox_wh_um"]
        self.assertEqual(bboxes["A2x_Gmin"], bboxes["Gmin"])
        self.assertEqual(bboxes["A2x_G2x"], bboxes["G2x"])

        compact = report["compact_repacking_estimate"]
        candidates = compact["candidates"]
        self.assertEqual([c["n"] for c in candidates], list(range(2, 33)))
        by_n = {c["n"]: c for c in candidates}

        target = compact["target"]
        self.assertEqual(target["n"], 3)
        self.assertEqual(target["bits"], 9)
        self.assertEqual(target, by_n[3])
        self.assertEqual(by_n[2]["core_outline_um"], target["core_outline_um"])
        self.assertEqual(by_n[2]["charged_area_um2"], target["charged_area_um2"])
        self.assertEqual(target["left_column_height_um"], 368)
        self.assertEqual(target["right_column_height_um"], 242)
        self.assertAlmostEqual(target["right_column_height_fill"], 242 / 368, places=6)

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

        budget = report["budget_um2"]
        lef_four_pads = 4 * math.prod(report["demo_pads"]["lef_cell_um"])
        self.assertIsNone(compact["largest_in_budget"])
        outside = compact["first_over_budget"]
        self.assertEqual(outside, by_n[2])
        lef_capacity, lef_outside = by_n[4], by_n[5]
        self.assertLessEqual(lef_capacity["core_area_um2"] + lef_four_pads, budget)
        self.assertGreater(lef_outside["core_area_um2"] + lef_four_pads, budget)

        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        for entry in [by_n[2], target, lef_capacity, lef_outside]:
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
        self.assertGreater(target["charged_area_um2"], budget)
        self.assertGreater(outside["charged_area_um2"], budget)

    def test_record_cites_the_measured_digital_route(self):
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        inputs = record.split("- **Measured compact-model inputs.**")[1]
        inputs = " ".join(inputs.split("- **Measured pad inputs.**")[0].split())
        link = re.search(r"\[Routed digital report\]\(\.\./([^)]+)\)", inputs)
        self.assertIsNotNone(link)
        self.assertEqual(link[1], sdv.AUX_INPUTS["pnr_report"])
        pnr = json.loads((ROOT / link[1]).read_text())
        self.assertIn(f"full {pnr['die_area_um2']:,} µm² die", inputs)
        self.assertIn(f"internal core {pnr['core_area_um2']:,} µm²", inputs)

    def test_record_describes_full_pitch_boundaries(self):
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        reproduce = record.split("## Reproduce the area budget")[1]
        reproduce = " ".join(reproduce.split("```sh")[0].split())
        compact = self.report["compact_repacking_estimate"]
        self.assertIsNone(compact["largest_in_budget"])
        n = compact["first_over_budget"]["n"]
        self.assertIn(
            "`largest_in_budget` is `null` and its `first_over_budget` is the "
            f"{n} × {n}.",
            reproduce,
        )

    def test_n_comparison_states_route_differences(self):
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        caveat = record.split("Both macros are post-A2 routes")[1]
        caveat = " ".join(caveat.split("At the placed route's density")[0].split())
        variants = self.report["compact_repacking_estimate"]["pl_driven_8v_estimates"][
            "by_digital_macro"
        ]
        delta = variants["N=32"]["core_area_um2"] - variants["N=3"]["core_area_um2"]
        self.assertIn(f"{delta:,} µm² larger", caveat)

        def load(path):
            return json.loads((ROOT / path).read_text())

        stem = "antifuse_digital_top"
        margins, sta = {}, {}
        for macro, tree in (("N=32", "a2"), ("N=3", "n3/a2")):
            request = load(f"rtl/pnr/{tree}/{stem}.pnr.json")
            self.assertEqual(request["floorplan"]["utilization_pct"], 35)
            margins[macro] = request["constraints"].get("setup_margin_ns")
            stages = load(f"rtl/pnr/{tree}/{stem}.pnr.report.json")["stages"]
            self.assertEqual(stages[0]["name"], "floorplan")
            self.assertEqual(len({s["die_area_um2"] for s in stages}), 1)
            sta[macro] = load(f"rtl/sta/{tree}/{stem}.sta.report.json")["corners"]
        self.assertIsNone(margins["N=32"])
        self.assertIn(f"a {margins['N=3']:g} ns setup-repair margin", caveat)

        failing = [c for c in sta["N=32"] if c["setup_violation_count"]]
        self.assertEqual(len(failing), 1)
        self.assertIn(
            f"misses setup at `{failing[0]['corner']}` by "
            f"{-failing[0]['worst_slack_ns']:.3f} ns "
            f"({failing[0]['setup_violation_count']} violations)",
            caveat,
        )
        self.assertFalse([c for c in sta["N=3"] if c["setup_violation_count"]])
        self.assertIn(f"any of its {len(sta['N=3'])} STA corners", caveat)

    def test_measured_legs_block_counted_once(self):
        block = self.report["legs_block"]
        self.assertEqual(block["measured_bbox_wh_um"], [143.92, 68.8])
        self.assertEqual(block["placed_wh_um"], [144, 69])
        self.assertEqual(block["gds"], "layout/demo_legs/nine_port/demo_legs.gds")
        prov = self.report["provenance"]
        self.assertEqual(prov["paths"]["demo_legs"]["path"], block["gds"])
        self.assertEqual(
            prov["input_hashes"]["demo_legs"], "sha256:" + block["gds_sha256"]
        )
        self.assertEqual(
            self.report["measured_gds_bbox_wh_um"]["demo_legs"],
            block["measured_bbox_wh_um"],
        )
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        self.assertIn("**143.92 × 68.80 µm, `9,901.696 µm²`**", record)
        self.assertIn(block["gds_sha256"][:8], record)

        bboxes = self.report["measured_gds_bbox_wh_um"]
        digital_w, digital_h = map(math.ceil, bboxes["digital"])
        ls_w, _ = map(math.ceil, bboxes["level_shifter"])
        pg_w, _ = map(math.ceil, bboxes["pass_gate"])
        for entry in self.report["compact_repacking_estimate"]["candidates"]:
            n = entry["n"]
            # One strip under the digital macro: its 69 um in the left column
            # height, nothing in the core width.
            self.assertEqual(entry["left_column_height_um"], digital_h + 10 + 69)
            self.assertEqual(
                entry["core_outline_um"][0],
                10 + max(digital_w, 144) + 10 + max(ls_w + 5 + pg_w, n * 12 + 5),
            )

    @unittest.skipUnless(shutil.which("klt"), "alternate GDS measurement needs klt")
    def test_replacing_legs_stream_updates_hash_and_both_placements(self):
        # Use the larger analog assembly as a stand-in to exercise both dimensions.
        alternate = "layout/demo_analog/demo_analog.gds"
        with patch.dict(sdv.GDS_MASTERS, demo_legs=alternate):
            report = sdv.report()

        block = report["legs_block"]
        outline = json.loads((ROOT / "layout/demo_analog/outline.json").read_text())
        measured = [outline["width_um"], outline["height_um"]]
        width, height = map(math.ceil, measured)
        self.assertEqual(block["gds"], alternate)
        self.assertEqual(
            block["gds_sha256"],
            hashlib.sha256((ROOT / alternate).read_bytes()).hexdigest(),
        )
        self.assertEqual(block["measured_bbox_wh_um"], measured)
        self.assertEqual(block["placed_wh_um"], [width, height])
        masters = report["measured_gds_bbox_wh_um"]
        compact = report["compact_repacking_estimate"]
        digital_h = math.ceil(masters["digital"][1])
        self.assertEqual(
            compact["target"]["core_outline_um"],
            [10 + width + 10 + 54, 10 + digital_h + 10 + height],
        )
        variants = compact["pl_driven_8v_estimates"]["by_digital_macro"]
        for macro, master in (("N=32", "digital"), ("N=3", "digital_n3")):
            digital_height = math.ceil(masters[master][1])
            self.assertEqual(
                variants[macro]["core_outline_um"],
                [10 + width + 10 + 109, 10 + digital_height + 10 + height],
            )

    def test_lef_footprint_capacity(self):
        pads = self.report["demo_pads"]
        self.assertEqual(pads["charged_site_um"], [104, 350])
        self.assertEqual(pads["lef_cell_um"], [75, 350])
        cell_area = math.prod(pads["lef_cell_um"])
        four_cells = len(pads["dedicated"]) * cell_area
        budget = self.report["budget_um2"]
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        fitting = [
            c["n"]
            for c in self.report["compact_repacking_estimate"]["candidates"]
            if c["core_area_um2"] + four_cells <= budget
        ]
        self.assertEqual(fitting, [2, 3, 4])
        for c in self.report["compact_repacking_estimate"]["candidates"]:
            if c["n"] in (3, 5, 6):
                area = c["core_area_um2"] + four_cells
                self.assertIn(f"{area / 1e6:.6f} mm²", record)

    def test_no_headroom_conclusions_name_the_placed_density(self):
        """The compact core tracks the macro bbox, so "no room" holds only for
        the placed route's floorplan; both records must say so."""
        route = ROOT / "rtl/pnr/n3/a2/antifuse_digital_top.pnr"
        placed = json.loads(Path(f"{route}.report.json").read_text())["utilization_pct"]
        target = json.loads(Path(f"{route}.json").read_text())["floorplan"]["utilization_pct"]
        margin = self.report["compact_repacking_estimate"]["pl_driven_8v_estimates"][
            "by_digital_macro"
        ]["N=3"]["four_pads"]["lef_cell_margin_um2"]
        variant, detect = (
            " ".join((ROOT / f"spec/{name}.md").read_text().split())
            for name in ("run3-demo-variant", "breakdown-detect-decision")
        )
        self.assertIn("At the placed route's floorplan, no headroom remains", variant)
        self.assertIn(
            f"placed at {placed} % utilization (`rtl/pnr/n3/a2`, {target} % target)",
            variant,
        )
        self.assertIn(f"four-pad LEF row is only {-margin:,} µm² over", variant)
        self.assertIn(
            "no room for the block on the compact demo as this macro is placed today "
            f"({placed} % P&R utilization",
            detect,
        )

    def test_density_needed_for_each_compact_n3_row(self):
        """Both pad conventions' misses depend on the placed density; the
        record names the macro side and utilization each row would need."""
        route = ROOT / "rtl/pnr/n3/a2/antifuse_digital_top.pnr"
        pnr = json.loads(Path(f"{route}.report.json").read_text())
        cell = pnr["core_area_um2"] * pnr["utilization_pct"] / 100
        die_side = pnr["die_area_um2"] ** 0.5
        margin = (die_side - pnr["core_area_um2"] ** 0.5) / 2
        masters = dict(self.report["measured_gds_bbox_wh_um"])
        variant = " ".join((ROOT / "spec/run3-demo-variant.md").read_text().split())
        self.assertIn(
            f"{cell:,.0f} µm² cell area and its {margin:.0f} µm die margin", variant
        )

        def fits(side, pads, total):
            masters["digital_n3"] = [side, side]
            estimate = sdv.pl_driven_10v_placement(
                sdv.TARGET_N, masters, "digital_n3"
            )
            return estimate[pads][total] >= 0

        for pads, total, label in (
            ("four_pads", "lef_cell_margin_um2", "4 pads, LEF cell footprint"),
            ("four_pads", "full_pitch_margin_um2", "4 pads, full ring pitch"),
            ("five_pads", "lef_cell_margin_um2", "5 pads, LEF cell footprint"),
            ("five_pads", "full_pitch_margin_um2", "5 pads, full ring pitch"),
        ):
            side = max(s for s in range(100, 400) if fits(s, pads, total))
            needed = 100 * cell / (side - 2 * margin) ** 2
            density = (
                f"{needed:.1f} %"
                if needed <= 100
                else "above 100 % (not reachable at this cell area)"
            )
            self.assertIn(f"| {label} | {side} µm | {density} |", variant)

    def test_program_path_pad_budget_sensitivity(self):
        variants = self.report["compact_repacking_estimate"]["pl_driven_8v_estimates"][
            "by_digital_macro"
        ]
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        program_path, pad_allocation = record.split(
            "## Pad allocation and shuttle floor"
        )
        pads = self.report["demo_pads"]
        for macro, gds, outline, four_pad_margin in (
            ("N=32", "rtl/pnr/a2/antifuse_digital_top.gds", [418, 378], -53604),
            ("N=3", "rtl/pnr/n3/a2/antifuse_digital_top.gds", [404, 364], -42656),
        ):
            with self.subTest(macro=macro):
                estimate = variants[macro]
                self.assertEqual(estimate["digital_gds"], gds)
                self.assertEqual(estimate["core_outline_um"], outline)
                self.assertEqual(estimate["core_area_um2"], math.prod(outline))
                self.assertEqual(
                    estimate["four_pads"]["full_pitch_margin_um2"], four_pad_margin
                )
                for count, key in ((4, "four_pads"), (5, "five_pads")):
                    route = {"N=32": "post-A2", "N=3": "post-A2"}[macro]
                    cells = [macro, route, str(count)]
                    for basis, dimensions in (
                        ("full_pitch", pads["charged_site_um"]),
                        ("lef_cell", pads["lef_cell_um"]),
                    ):
                        total = math.prod(outline) + count * math.prod(dimensions)
                        margin = self.report["budget_um2"] - total
                        self.assertEqual(estimate[key][f"{basis}_total_um2"], total)
                        self.assertEqual(estimate[key][f"{basis}_margin_um2"], margin)
                        direction = "under" if margin >= 0 else "over"
                        cells.append(
                            f"{total / 1e6:.6f} mm² ({abs(margin):,} µm² {direction})"
                        )
                    self.assertIn("| " + " | ".join(cells) + " |", program_path)
        for basis in ("charged_site_um", "lef_cell_um"):
            area = self.report["target"]["core_area_um2"] + 5 * math.prod(pads[basis])
            margin = area - self.report["budget_um2"]
            self.assertIn(
                f"`{area / 1e6:.6f} mm²` ({margin:,} µm² over)", pad_allocation
            )

    def test_dense_trial_rows_match_the_record(self):
        dense = self.report["compact_repacking_estimate"]["pl_driven_8v_estimates"][
            "by_digital_macro"
        ]["N=3 dense trial"]
        self.assertEqual(
            dense["digital_gds"], "rtl/pnr/n3/a2_u70/antifuse_digital_top.gds"
        )
        record = (ROOT / "spec/run3-demo-variant.md").read_text()
        w, h = dense["core_outline_um"]
        self.assertIn(f"**{w} × {h} µm ({dense['core_area_um2']:,} µm²)**", record)
        for count, key in ((4, "four_pads"), (5, "five_pads")):
            for basis, label in (
                ("full_pitch", "Full ring pitch"),
                ("lef_cell", "LEF footprint"),
            ):
                margin = dense[key][f"{basis}_margin_um2"]
                sign, verdict = ("+", "fits") if margin >= 0 else ("−", "**over**")
                self.assertIn(
                    f"| {count} | {label} | {dense[key][f'{basis}_total_um2']:,} | "
                    f"{sign}{abs(margin):,} | {verdict} |",
                    record,
                )

    def test_dense_trial_detector_pads_in_both_bias_cases(self):
        """BD_DET is the fifth pad with shared WL bias, the sixth without."""
        dense = self.report["compact_repacking_estimate"]["pl_driven_8v_estimates"][
            "by_digital_macro"
        ]["N=3 dense trial"]
        pads = self.report["demo_pads"]
        record = " ".join(
            (ROOT / "spec/breakdown-detect-decision.md").read_text().split()
        )
        lef = dense["five_pads"]["lef_cell_margin_um2"]
        self.assertIn(f"{lef:,} µm² under it with LEF-footprint pads", record)
        self.assertIn(f"{lef - 15000:,} µm² more than the block's 15,000", record)
        for basis, label in (
            ("charged_site_um", "full-pitch"),
            ("lef_cell_um", "LEF-footprint"),
        ):
            total = dense["core_area_um2"] + 6 * math.prod(pads[basis])
            over = total - self.report["budget_um2"]
            self.assertGreater(over, 0)
            self.assertIn(f"{total:,} µm² with {label} pads, {over:,} µm²", record)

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
                "digital_n3",
                "digital_n3_dense",
                "dense_pnr_report",
                "demo_legs",
                "pnr_report",
                "economy_report",
                "pad_table",
                "placed_pad_table",
                "pl_driver",
                "column_inhibit",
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

    @unittest.skipUnless(shutil.which("klt"), "provenance needs klt")
    def test_local_pdk_observation(self):
        def install(root, name):
            base = Path(root) / name
            models = base / "libs.tech/ngspice"
            models.mkdir(parents=True)
            for model in ("design.ngspice", "sm141064.ngspice", "smbb000149.ngspice"):
                (models / model).touch()
            (base / "SOURCES").write_text(f"open_pdks {pdk_pin.PINNED_OPEN_PDKS}\n")
            return base

        pinned = pdk_pin.PINNED_OPEN_PDKS
        with tempfile.TemporaryDirectory() as tmp:
            d = install(tmp, "gf180mcuD")
            c = install(tmp, "gf180mcuC")
            other = install(tmp, "stray")
            with patch.dict(os.environ, {"GF180_PDK_PATH": str(d), "PDK": "gf180mcuD"}):
                prov = sdv.provenance_block()
                self.assertEqual(
                    prov["local_pdk"], {"variant": "gf180mcuD", "open_pdks": pinned}
                )
                # PDK setting alone must not relabel the directory actually read.
                with patch.dict(os.environ, {"GF180_PDK_PATH": str(c)}):
                    wrong = sdv.provenance_block()
                self.assertEqual(wrong["local_pdk"]["variant"], "gf180mcuC")
                with self.assertRaisesRegex(ValueError, "declared pin"):
                    sdv.strip_env_stamp({"provenance": wrong})
                mismatch = subprocess.run(
                    [
                        sys.executable,
                        "-I",
                        str(ROOT / "scripts/size_demo_variant.py"),
                        "--check",
                    ],
                    env={**os.environ, "GF180_PDK_PATH": str(c)},
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(mismatch.returncode, 1)
                self.assertIn("differs from the declared pin", mismatch.stderr)
                self.assertNotIn("Traceback", mismatch.stderr)
                # A directory that does not name a variant leaves it unverified.
                with patch.dict(os.environ, {"GF180_PDK_PATH": str(other)}):
                    unnamed = sdv.provenance_block()
                self.assertEqual(
                    unnamed["local_pdk"], {"variant": None, "open_pdks": pinned}
                )
                sdv.strip_env_stamp({"provenance": unnamed})
                (d / "SOURCES").write_text("open_pdks wrong-revision\n")
                with self.assertRaises(pdk_pin.PDKRevisionMismatchError):
                    sdv.provenance_block()

    @unittest.skipUnless(shutil.which("klt"), "regeneration needs klt")
    def test_regenerate_from_committed_gds(self):
        cmd = [sys.executable, "-I", str(ROOT / "scripts/size_demo_variant.py")]
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "GF180_PDK_PATH": tmp, "PDK": "gf180mcuC"}
            check = subprocess.check_output(
                [*cmd, "--check"], cwd=ROOT, env=env, text=True
            )
            fresh = json.loads(subprocess.check_output(cmd, cwd=ROOT, env=env))
        self.assertIn("unverified", check)
        self.assertIsNone(fresh["provenance"]["local_pdk"])
        committed = json.loads(REPORT.read_text())
        for doc in (committed, fresh):
            doc["provenance"].pop("local_pdk")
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
