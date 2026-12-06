"""Offline verification tests for layout/run3_standalone/ (issue #779)."""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "layout/run3_standalone"
sys.path.insert(0, str(STANDALONE))
sys.path.insert(0, str(STANDALONE / "padring"))

import build_padring  # noqa: E402
import pad_config as cfg  # noqa: E402


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class TestRun3Standalone(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pad_table = json.loads((STANDALONE / "pad_table.json").read_text())
        cls.sizing = json.loads((STANDALONE / "sizing_record.json").read_text())
        cls.padring_meta = json.loads((STANDALONE / "padring/padring_meta.json").read_text())
        cls.reports = {
            v: json.loads((STANDALONE / "variants" / v / "floorplan_report.json").read_text())
            for v in cfg.VARIANTS
        }
        cls.verifications = {
            v: json.loads((STANDALONE / "variants" / v / "verification.json").read_text())
            for v in cfg.VARIANTS
        }

    def test_padring_inputs_match_pad_config(self) -> None:
        self.assertEqual(
            (STANDALONE / "padring/slot_0p5x0p5_standalone.yaml").read_text(),
            build_padring.render_slot_yaml(),
        )
        self.assertEqual(
            (STANDALONE / "padring/padring_top.v").read_text(),
            build_padring.render_padring_verilog(),
        )

    def test_pad_table_counts_and_invariants(self) -> None:
        pt = self.pad_table
        self.assertEqual(pt["slot"], "0p5x0p5")
        self.assertEqual(pt["die_area_um"], [0.0, 0.0, 1936.0, 2531.0])
        self.assertEqual(pt["core_area_um"], [442.0, 442.0, 1494.0, 2089.0])
        self.assertEqual(len(pt["pads"]), 56)
        self.assertEqual(pt["standalone_counts"]["total"], 56)
        self.assertEqual(pt["standalone_counts"]["power_ground_pairs"], 4)
        self.assertEqual(pt["standalone_counts"]["power_pads"], 8)
        self.assertTrue(pt["standalone_counts"]["power_ground_unchanged"])

        # Side counts match slot_0p5x0p5.yaml
        side_counts = {}
        for p in pt["pads"]:
            side_counts[p["side"]] = side_counts.get(p["side"], 0) + 1
        self.assertEqual(side_counts, {"SOUTH": 11, "EAST": 17, "NORTH": 11, "WEST": 17})

        # Every retyped pad is listed in retyped_pads and no power/ground pad is retyped
        retyped_from_pads = [p for p in pt["pads"] if p["retyped"]]
        self.assertEqual(len(retyped_from_pads), len(pt["retyped_pads"]))
        self.assertEqual(len(pt["retyped_pads"]), 17)
        self.assertEqual(
            [p["slot_id"] for p in retyped_from_pads],
            [p["slot_id"] for p in pt["retyped_pads"]],
        )
        for p in pt["pads"]:
            if p["domain"] == "power":
                self.assertFalse(p["retyped"])

        # Dedicated VPP in every variant, no set point baked in
        inv = pt["invariants"]
        self.assertTrue(inv["pad_positions_fixed_across_variants"])
        self.assertTrue(inv["vpp_dedicated_in_every_variant"])
        self.assertFalse(inv["vpp_set_point_baked_in"])
        self.assertTrue(inv["on_die_pump_board_joined"])
        vpp = next(p for p in pt["pads"] if p["signal"] == "VPP")
        self.assertEqual(vpp["active_variants"], list(cfg.VARIANTS))

        # On-die pump gets its own reserved pads separate from VPP
        pump_pads = {p["signal"] for p in pt["pads"] if p["domain"] == "reserved_pump"}
        self.assertIn("PUMP_OUT_RSVD", pump_pads)
        self.assertNotIn("VPP", pump_pads)

    def test_reserved_current_adc_site(self) -> None:
        site = self.pad_table["reserved_current_adc_site"]
        self.assertEqual(site["block"], "gf180-current-adc")
        self.assertEqual(site["rect_um"], list(cfg.CURRENT_ADC_SITE_UM))
        self.assertEqual(site["size_um"], [400.0, 300.0])
        self.assertEqual(len(site["pins"]), 12)
        cadc_pads = {p["signal"] for p in self.pad_table["pads"] if p["domain"] == "reserved_cadc"}
        self.assertEqual(len(cadc_pads), 11)
        for pin in site["pins"]:
            if pin["pin"] == "BLG_SENSE":
                self.assertEqual(pin["connected_pad"], "BLG_I_MON")
            else:
                self.assertIn(pin["connected_pad"], cadc_pads)

    def test_variants_share_same_frame_and_non_overlapping_core(self) -> None:
        padring_sha = _sha256(STANDALONE / "padring/padring_0p5x0p5.oas")
        self.assertEqual(self.padring_meta["padring_oas_sha256"], padring_sha)
        self.assertEqual(self.pad_table["padring_oas_sha256"], padring_sha)

        cx0, cy0, cx1, cy1 = cfg.CORE_AREA_UM
        for v in cfg.VARIANTS:
            rep = self.reports[v]
            vdir = STANDALONE / "variants" / v
            oas_path = vdir / rep["output_oas"]
            cdl_path = vdir / "reference.cdl"
            self.assertEqual(rep["padring_oas_sha256"], padring_sha)
            self.assertEqual(rep["die_area_um"], list(cfg.DIE_AREA_UM))
            self.assertEqual(rep["core_area_um"], list(cfg.CORE_AREA_UM))
            self.assertEqual(rep["dbu_um"], 0.001)
            self.assertEqual(rep["pad_openings_count"], 56)
            self.assertEqual(rep["output_oas_sha256"], _sha256(oas_path))
            self.assertEqual(rep["reference_cdl_sha256"], _sha256(cdl_path))

            # Fixed legs and reserved current_adc_site coordinates across all variants
            boxes = rep["blocks_bbox_um"]
            self.assertEqual(boxes["current_adc_site"], list(cfg.CURRENT_ADC_SITE_UM))
            self.assertEqual(boxes["legs"][:2], list(cfg.LEGS_ORIGIN_UM))
            self.assertEqual(boxes["digital"][:2], list(cfg.DIGITAL_ORIGIN_UM))

            # Non-overlapping and strictly inside CORE_AREA
            names = list(boxes.keys())
            for name, (x0, y0, x1, y1) in boxes.items():
                self.assertGreaterEqual(x0, cx0, f"{v}.{name}")
                self.assertGreaterEqual(y0, cy0, f"{v}.{name}")
                self.assertLessEqual(x1, cx1, f"{v}.{name}")
                self.assertLessEqual(y1, cy1, f"{v}.{name}")
            for i in range(len(names)):
                for j in range(i + 1, len(names)):
                    a, b = boxes[names[i]], boxes[names[j]]
                    overlaps = a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
                    self.assertFalse(overlaps, f"{v}: {names[i]} overlaps {names[j]}")

    def test_sizing_record_per_measurement_cell(self) -> None:
        sz = self.sizing
        self.assertEqual(len(sz["measurement_cells"]), 12)
        self.assertEqual(sz["variants"]["array_32x32"]["total_cells"], 1024)
        self.assertEqual(sz["variants"]["array_32x32"]["cells_by_region"], {"I": 352, "II": 352, "III": 320})
        self.assertEqual(sz["variants"]["array_32x32"]["distinct_measurement_cells_populated"], 12)

        self.assertEqual(sz["variants"]["region_i"]["total_cells"], 352)
        self.assertEqual(sz["variants"]["region_i"]["cells_by_region"], {"I": 352, "II": 0, "III": 0})
        self.assertEqual(sz["variants"]["region_i"]["distinct_measurement_cells_populated"], 4)

        self.assertEqual(sz["variants"]["demo_top"]["total_cells"], 9)
        self.assertEqual(sz["variants"]["demo_top"]["cells_by_region"], {"I": 9, "II": 0, "III": 0})
        self.assertEqual(sz["variants"]["demo_top"]["distinct_measurement_cells_populated"], 2)

        # Re-check each measurement cell's drawn geometry against layout/cell_*/lvs_reference.spice
        by_cell = {m["cell"]: m for m in sz["measurement_cells"]}
        for subckt, _cand, _reg, _acc, _cap in cfg.MEASUREMENT_CELLS:
            geom = cfg.cell_geometry(subckt)
            for k, val in geom.items():
                self.assertEqual(by_cell[subckt][k], val, f"{subckt}.{k}")

        # Sum across rows equals variant totals (no averaging)
        for v in cfg.VARIANTS:
            total = sum(m["counts_by_variant"][v] for m in sz["measurement_cells"])
            self.assertEqual(total, sz["variants"][v]["total_cells"])

    def test_per_variant_integrated_die_drc_and_lvs_records(self) -> None:
        for v in cfg.VARIANTS:
            ver = self.verifications[v]
            rep = self.reports[v]
            vdir = STANDALONE / "variants" / v

            # Digest binding to the committed integrated die OASIS and CDL
            self.assertEqual(ver["oas_sha256"], rep["output_oas_sha256"])
            self.assertEqual(ver["reference_cdl_sha256"], rep["reference_cdl_sha256"])
            self.assertEqual(ver["platform"], "linux-x86_64")

            # Physical probe passed on all 56 CoB pads
            probe = ver["physical_probe"]
            self.assertTrue(probe["pass"])
            self.assertEqual(probe["cob_pad_openings_matched"], 56)
            self.assertEqual(probe["opens"], [])
            self.assertEqual(probe["shorts"], [])

            # Full-die native GF180D LVS matched with zero blackboxing
            lvs = ver["native_lvs"]
            self.assertEqual(lvs["verdict"], "match")
            self.assertEqual(lvs["top_status"], "Match")
            self.assertEqual(lvs["blackboxed_cells"], [])
            self.assertTrue(all(c["status"] == "Match" for c in lvs["circuits"].values()))

            # Native GF180D DRC recorded on Ubuntu x86-64 + gzipped geometry RDB exists
            drc = ver["native_drc"]
            self.assertEqual(drc["platform"], "linux-x86_64")
            self.assertEqual(drc["variant"], "D")
            rdb_gz = vdir / "drc_geometry.lyrdb.gz"
            self.assertTrue(rdb_gz.exists())
            self.assertIn(b"<report-database>", gzip.decompress(rdb_gz.read_bytes())[:256])

            geom = drc["suites"]["geometry"]
            ant = drc["suites"]["antenna"]
            if v in ("region_i", "demo_top"):
                self.assertEqual(geom["verdict"], "clean")
                self.assertEqual(geom["total_markers"], 0)
                self.assertEqual(ant["verdict"], "clean")
                self.assertEqual(ant["total_markers"], 0)
            else:
                # array_32x32: exact 252 inherited Region II geometry markers, 0 top-level geometry markers
                self.assertEqual(geom["total_markers"], 252)
                self.assertNotIn("run3_standalone_array_32x32", geom["by_cell"])
                self.assertNotIn("antifuse_digital_top", geom["by_cell"])
                self.assertNotIn("demo_legs", geom["by_cell"])


if __name__ == "__main__":
    unittest.main()
