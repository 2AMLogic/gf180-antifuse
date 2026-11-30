"""The nine-bit demo top's placement model and pad table (layout/demo_top), offline.

No klt and no GDS regeneration: the committed pad table's own measured
footprints feed the pure model, which must rebuild the committed table. The
compose itself is checked by ``generate_demo_top.py --check``.
"""

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "layout/demo_top"))
import generate_demo_top as demo  # noqa: E402

TABLE = json.loads((ROOT / "layout/demo_top/pad_table.json").read_text())
MASTERS = TABLE["measured_gds_bbox_wh_um"]


def rebuild(**overrides):
    masters = {**MASTERS, **overrides}
    return demo.build_pad_table(masters, TABLE["provenance"]["klt_version"])


class DemoTopModel(unittest.TestCase):
    def test_committed_table_is_what_the_model_builds(self):
        rebuilt = rebuild()
        committed = {k: v for k, v in TABLE.items() if k != "verification"}
        self.assertEqual(rebuilt, committed)

    def test_pad_counts_match_pr599(self):
        pads = TABLE["demo_pads"]
        self.assertEqual([p["pad"] for p in pads["dedicated"]], ["VPP", "VDDH_I", "VCLAMP", "IREF"])
        self.assertEqual([p["pad"] for p in pads["host_signals"]],
                         ["SCLK", "CS_N", "MOSI", "MISO", "clk", "rst_n"])
        self.assertEqual(pads["host_power_pads"], 8)
        self.assertEqual((pads["dedicated_count"], pads["shared_count"], pads["used_physical_pads"]), (4, 14, 18))
        self.assertTrue(pads["counts_match_pr599"]["match"])
        self.assertEqual(rebuild(digital_n3=[233.095, 233.095])["demo_pads"]["counts_match_pr599"]["match"], True)

    def test_every_pad_states_its_purpose_or_what_the_host_provides(self):
        pads = TABLE["demo_pads"]
        for p in pads["dedicated"]:
            self.assertTrue(p["purpose"] and p["direction"] in ("input", "bidir"), p)
            x0, y0, x1, y1 = p["site_rect_um"]
            self.assertEqual((x1 - x0, y1 - y0), (104.0, 350.0))
            self.assertTrue(y1 <= -10, "a pad site overlaps the core")  # below the core's bottom edge
        for p in pads["host_signals"]:
            self.assertTrue(p["host_must_provide"], p)
        sites = [tuple(p["site_rect_um"]) for p in pads["dedicated"]]
        self.assertEqual(len(set(sites)), 4, "pad sites must not share a ring position")
        for a, b in zip(sites, sites[1:]):
            self.assertLessEqual(a[2], b[0])

    def test_on_die_program_supply_names_the_pad_it_removes(self):
        s = TABLE["demo_pads"]["on_die_program_supply"]
        self.assertEqual(s["removes_dedicated_pad"], "VPP")
        self.assertEqual(s["issue"], 637)
        self.assertEqual(s["dedicated_count_after"], 3)
        self.assertIn("VPP", s["statement"])

    def test_area_under_both_conventions(self):
        conv = TABLE["area"]["conventions"]
        core = TABLE["core"]["core_area_um2"]
        self.assertEqual(conv["full_ring_pitch"]["pad_area_um2"], 4 * 104 * 350)
        self.assertEqual(conv["lef_cell_footprint"]["pad_area_um2"], 4 * 75 * 350)
        for c in conv.values():
            self.assertEqual(c["total_um2"], core + c["pad_area_um2"])
            self.assertAlmostEqual(c["total_mm2"], c["total_um2"] / 1e6, places=6)
        pr = TABLE["area"]["pr599_with_n32_macro"]
        self.assertEqual((pr["full_ring_pitch_mm2"], pr["lef_cell_footprint_mm2"]), (0.239232, 0.198632))
        self.assertFalse(pr["on_main"])
        self.assertEqual(pr["commit"], demo.PR599["commit"])

    def test_model_reproduces_pr599_with_the_n32_macro(self):
        # PR #599 budgeted the N = 32 macro (233.095 um) and reports a 308 x 304 um core
        pl = demo.placement({**MASTERS, "digital_n3": [233.095, 233.095]}, demo.site_assignment()["sites"])
        self.assertEqual(pl["core_outline_um"], [308, 304])
        self.assertEqual(pl["core_area_um2"], 93_632)
        self.assertEqual((pl["left_column_height_um"], pl["right_column_height_um"]), (294, 242))

    def test_core_and_leg_reserve(self):
        pl = TABLE["placement"]
        self.assertEqual(pl["core_outline_um"], [286, 282])
        lx0, ly0, lx1, ly1 = pl["leg_reserve_rect_um"]
        self.assertEqual((lx1 - lx0, ly1 - ly0), (200, 50))
        dx, dy = pl["digital_macro_bbox_target_um"]
        self.assertLessEqual(ly1 + 10, dy, "leg reserve must sit one channel below the macro")
        left_w = max(-(-MASTERS["digital_n3"][0] // 1), 200)  # ceil to whole um, as the model does
        self.assertTrue(dx <= lx0 and lx1 <= dx + left_w, "leg reserve must lie within the left column")
        self.assertLessEqual(dx + MASTERS["digital_n3"][0], pl["matrix_origin_um"][0])
        self.assertIn("not laid out", TABLE["leg_reserve"]["status"])

    def test_checkerboard_recorded_per_site(self):
        a = TABLE["site_assignment"]
        self.assertEqual(len(a["sites"]), 9)
        self.assertEqual(len({(s["row"], s["col"]) for s in a["sites"]}), 9)
        for s in a["sites"]:
            level = "Gmin" if (s["row"] + s["col"]) % 2 == 0 else "G2x"
            self.assertEqual(s["capacitor"], level)
            self.assertEqual(s["capacitor_w_l_um"], {"Gmin": ["1.0", "0.28"], "G2x": ["2.0", "0.28"]}[level])
            self.assertEqual((s["access"], s["access_device"], s["access_l_w_um"]), ("Amin", "nfet_06v0", ["0.70", "0.42"]))
        self.assertEqual(a["counts"]["Gmin"], {"total": 5, "intact_controls_min": 1, "programmable_max": 4})
        self.assertEqual(a["counts"]["G2x"], {"total": 4, "intact_controls_min": 1, "programmable_max": 3})
        self.assertEqual(a["grid_row_col"][0], ["cell_candidate1", "cell_candidate1_Amin_G2x", "cell_candidate1"])

    def test_selectors_one_pair_per_row_and_column(self):
        pairs = TABLE["placement"]["selector_pairs"]
        self.assertEqual([(p["axis"], p["index"]) for p in pairs],
                         [(a, i) for a in ("row", "col") for i in range(3)])
        ys = [p["level_shifter_bbox_target_um"][1] for p in pairs]
        self.assertEqual([b - a for a, b in zip(ys, ys[1:])], [35] * 5)
        self.assertGreaterEqual(ys[0], TABLE["placement"]["matrix_origin_um"][1] + 3 * 9)
        for p in pairs:
            self.assertEqual(p["pass_gate_bbox_target_um"][0] - p["level_shifter_bbox_target_um"][0], 42 + 5)

    def test_every_number_group_carries_a_corner_basis(self):
        basis = TABLE["corner_basis"]
        self.assertEqual(set(basis), {"digital_macro_bbox", "bitcell_selector_bbox", "core_and_pad_area", "site_assignment"})
        self.assertIn("ss_125C_1v62", basis["digital_macro_bbox"])
        self.assertIn("REPORT_N3", basis["digital_macro_bbox"])

    def test_input_hashes_match_the_tree(self):
        for label, digest in TABLE["provenance"]["input_hashes"].items():
            path = ROOT / demo.GDS[label]
            self.assertEqual(digest, "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest(), label)
        self.assertEqual(demo.GDS["digital_n3"], "rtl/pnr/n3/antifuse_digital_top.gds")

    def test_gds_present(self):
        self.assertTrue((ROOT / "layout/demo_top/demo_top.gds").stat().st_size > 0)


if __name__ == "__main__":
    unittest.main()
