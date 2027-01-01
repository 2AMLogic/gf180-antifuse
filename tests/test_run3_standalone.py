"""Offline verification tests for layout/run3_standalone/ (issue #779)."""
from __future__ import annotations

import gzip
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
STANDALONE = ROOT / "layout/run3_standalone"
sys.path.insert(0, str(STANDALONE))
sys.path.insert(0, str(STANDALONE / "padring"))
sys.path.insert(0, str(STANDALONE.parent))
sys.path.insert(0, str(ROOT / "tests"))

import acceptance  # noqa: E402
import build_padring  # noqa: E402
import native_deck  # noqa: E402
import pad_config as cfg  # noqa: E402
import reference_cdl as refcdl  # noqa: E402
from def_faults import DEF_FAULTS  # noqa: E402


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _xarray_line(cdl_text: str) -> str:
    return next(line for line in cdl_text.splitlines() if line.startswith("XARRAY "))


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

    def test_each_variant_places_and_references_one_post_a2_build(self) -> None:
        for v in cfg.VARIANTS:
            with self.subTest(variant=v):
                build = cfg.DIGITAL_N3_DIR if v == "demo_top" else cfg.DIGITAL_N32_DIR
                self.assertIn("a2", Path(build).parts)
                self.assertEqual(self.reports[v]["digital_macro"], f"{build}/antifuse_digital_top.gds")

                cdl = (STANDALONE / "variants" / v / "reference.cdl").read_text()
                routed = (ROOT / build / "antifuse_digital_top_routed.v").read_text()
                used = set(re.findall(r"^\s*(gf180mcu_fd_sc_mcu7t5v0__\w+)\s", routed, re.M))
                defined = set(re.findall(r"^\.SUBCKT (gf180mcu_fd_sc_mcu7t5v0__\w+) ", cdl, re.M))
                self.assertLessEqual(used, defined)

                pins = re.search(r"^\.SUBCKT antifuse_digital_top (.*)$", cdl, re.M)[1].split()
                call = next(line for line in cdl.splitlines() if line.startswith("XDIGITAL ")).split()[1:-1]
                nets = dict(zip(pins, call, strict=True))
                self.assertEqual({nets[p] for p in cfg.DIGITAL_TIED_LOW}, {"VSS"})
                self.assertEqual(nets["pump_en"], "nc_dig_pump_en")

                # A port driven through ``assign`` is on its driver's net, not dangling.
                body = cdl[cdl.index(".SUBCKT antifuse_digital_top ") :]
                body = body[: body.index(".ENDS antifuse_digital_top")].splitlines()[1:]
                on_instances = {net for line in body for net in line.split()[1:-1]}
                for port, net in re.findall(r"^\s*assign (\w+) = (\w+);", routed, re.M):
                    self.assertIn(port, on_instances)
                    self.assertNotIn(net, on_instances)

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
                self.assertLessEqual(ant["total_markers"], 64)
                # array_32x32: exact 252 inherited Region II geometry markers, 0 top-level geometry markers
                self.assertEqual(geom["total_markers"], 252)
                self.assertNotIn("run3_standalone_array_32x32", geom["by_cell"])
                self.assertNotIn("antifuse_digital_top", geom["by_cell"])
                self.assertNotIn("demo_legs", geom["by_cell"])


class TestFleetGate(unittest.TestCase):
    @staticmethod
    def _record(variant: str) -> dict:
        return json.loads((STANDALONE / "variants" / variant / "verification.json").read_text())

    def test_committed_records_pass(self) -> None:
        for v in cfg.VARIANTS:
            with self.subTest(variant=v):
                self.assertEqual(acceptance.gate_failures(v, self._record(v)), [])

    def test_lvs_mismatch_fails(self) -> None:
        record = self._record("region_i")
        record["native_lvs"]["verdict"] = "mismatch"
        self.assertEqual(acceptance.gate_failures("region_i", record), ["region_i: LVS verdict is mismatch"])

    def test_markers_over_the_limit_fail(self) -> None:
        for variant, suite, rule in (
            ("region_i", "geometry", "M2.2a"),
            ("demo_top", "antenna", "ANT.16_i_ANT.6"),
            ("array_32x32", "geometry", "CO.4"),
            ("array_32x32", "antenna", "ANT.16_i_ANT.6"),
        ):
            with self.subTest(variant=variant, suite=suite):
                record = self._record(variant)
                by_rule = record["native_drc"]["suites"][suite]["by_rule"]
                by_rule[rule] = by_rule.get(rule, 0) + 1
                (failure,) = acceptance.gate_failures(variant, record)
                self.assertIn(f"{suite} {rule}", failure)

    def test_fleet_wrapper_rejects_a_bad_variant_before_removing_records(self) -> None:
        # Run a copy in a scratch tree, so a regression cannot delete committed records.
        with tempfile.TemporaryDirectory() as tmp:
            standalone = Path(tmp) / "layout/run3_standalone"
            records = [
                standalone / "variants" / v / name
                for v in (*cfg.VARIANTS, "all")
                for name in ("verification.json", "drc_geometry.lyrdb.gz")
            ]
            for path in records:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("kept")
            script = shutil.copy(STANDALONE / "fleet_verify.sh", standalone)
            for bad in ("region_i/", "all", "../variants/region_i", ""):
                with self.subTest(variant=bad):
                    run = subprocess.run(["bash", script, "--variant", bad], capture_output=True, text=True)
                    self.assertEqual(run.returncode, 2, run.stderr)
                    self.assertTrue(all(path.exists() for path in records))


class TestReferenceCdlTranslator(unittest.TestCase):
    def test_constant_assign_is_rejected(self) -> None:
        source = ROOT / cfg.DIGITAL_N3_DIR
        with tempfile.TemporaryDirectory() as tmp:
            routed = (source / "antifuse_digital_top_routed.v").read_text()
            routed, n = re.subn(r"(assign\s+pump_en\s*=\s*)\S+?;", r"\g<1>1'b0;", routed)
            self.assertEqual(n, 1)
            (Path(tmp) / "antifuse_digital_top_routed.v").write_text(routed)
            shutil.copy(source / "antifuse_digital_top.def", tmp)
            with self.assertRaisesRegex(ValueError, "Unsupported assign"):
                refcdl.digital_cdl_subckt(Path(tmp))

    def test_malformed_def_is_rejected_by_the_shared_binding_check(self) -> None:
        """Issue #1026: the DEF check is native_deck's, the one the demo_top SPICE generator runs
        too; each fault is told apart and the DEF is named."""
        source = ROOT / cfg.DIGITAL_N3_DIR
        for mutate, message in DEF_FAULTS:
            with self.subTest(message), tempfile.TemporaryDirectory() as tmp:
                shutil.copy(source / "antifuse_digital_top_routed.v", tmp)
                Path(tmp, "antifuse_digital_top.def").write_text(
                    mutate((source / "antifuse_digital_top.def").read_text())
                )
                with self.assertRaisesRegex(ValueError, message) as raised:
                    refcdl.digital_cdl_subckt(Path(tmp))
                self.assertIn(str(Path(tmp) / "antifuse_digital_top.def"), str(raised.exception))


    def test_resistor_and_transistor_cards_take_the_shared_translation(self) -> None:
        for card, cdl in (
            ("XRB BL RB_TOP VSS ppolyf_u_2k_6p0 r_width=2u r_length=7.5u m=1",
             "RRB BL RB_TOP VSS ppolyf_u_2k_6p0 W=2u L=7.5u R=7500 A=15 P=19"),
            ("XM1 BL WL CN VB nfet_10v0_asym L=0.60u W=8u nf=2 m=1",
             "MM1 BL WL CN VB nfet_10v0_asym L=0.60u W=8u"),
        ):
            with self.subTest(card=card):
                self.assertEqual(refcdl.translate_analog_spice_to_cdl(card), cdl)

    def test_sheet_resistance_follows_the_shared_constant(self) -> None:
        card = "XRB BL RB_TOP VSS ppolyf_u_2k_6p0 r_width=2u r_length=4u m=1"
        self.assertEqual(
            refcdl.translate_analog_spice_to_cdl(card),
            "RRB BL RB_TOP VSS ppolyf_u_2k_6p0 W=2u L=4u R=4000 A=8 P=12",
        )
        with mock.patch.object(native_deck, "RES_SHEET_OHM_PER_SQUARE", 1000.0):
            self.assertEqual(
                refcdl.translate_analog_spice_to_cdl(card),
                "RRB BL RB_TOP VSS ppolyf_u_2k_6p0 W=2u L=4u R=2000 A=8 P=12",
            )

    def test_capacitors_and_hierarchical_instances_stay_local_to_the_translator(self) -> None:
        """cdl_line reads every instance but a poly resistor as a transistor, so it cannot take these."""
        cap = "XC1 CN PL cap_nmos_03v3 c_width=1.0u c_length=0.28u m=1"
        call = "XPG PROG_EN READ_EN VDD VSS BLG_I VPP program_leg"
        self.assertEqual(
            refcdl.translate_analog_spice_to_cdl(cap), "CC1 CN PL cap_nmos_03v3 w=1.0u l=0.28u m=1"
        )
        self.assertEqual(refcdl.translate_analog_spice_to_cdl(call), call)
        for card in (cap, call):
            with self.subTest(card=card), self.assertRaisesRegex(ValueError, "Unrecognized transistor multiplicity"):
                native_deck.cdl_line(card)

    def test_transistor_card_without_finger_multiplicity_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unrecognized transistor multiplicity"):
            refcdl.translate_analog_spice_to_cdl("XM1 BL WL CN VB nfet_10v0_asym L=0.60u W=8u m=2")

    def test_deck_lines_and_blank_lines_pass_through_without_the_trailing_newline(self) -> None:
        text = ".subckt demo_legs PROG_EN READ_EN\n\n.ends\n"
        self.assertEqual(
            refcdl.translate_analog_spice_to_cdl(text), ".subckt demo_legs PROG_EN READ_EN\n\n.ends"
        )

    def test_full_die_references_regenerate_byte_for_byte(self) -> None:
        """array_32x32 and demo_top read committed array references; the region_i macro is a KLayout build."""
        pad_meta = json.loads((STANDALONE / "padring/padring_meta.json").read_text())
        for variant, array_ref in (
            ("array_32x32", ROOT / "layout/array_32x32/reference.spice"),
            ("demo_top", ROOT / "layout/array_3x3/reference.spice"),
        ):
            with self.subTest(variant=variant):
                committed = (STANDALONE / "variants" / variant / "reference.cdl").read_bytes()
                regenerated = refcdl.build_variant_cdl(variant, array_ref.read_text(), pad_meta)
                self.assertEqual(regenerated.encode("utf-8"), committed)

    def test_xarray_line_matches_each_committed_reference(self) -> None:
        """CDL calls are positional, so the complete XARRAY line must match for every variant.

        region_i has no byte-for-byte regeneration test (its array reference needs a KLayout
        build). The array reference text never reaches the XARRAY line, so an empty stand-in
        covers that variant's selector list without the build.
        """
        pad_meta = json.loads((STANDALONE / "padring/padring_meta.json").read_text())
        for variant in cfg.VARIANTS:
            with self.subTest(variant=variant):
                committed = (STANDALONE / "variants" / variant / "reference.cdl").read_text()
                regenerated = refcdl.build_variant_cdl(variant, "", pad_meta)
                self.assertEqual(_xarray_line(regenerated), _xarray_line(committed))


if __name__ == "__main__":
    unittest.main()
