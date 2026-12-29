"""Bind the Run 3 bit-line test path (issue 781) to its generator, reports, extraction and pad table.

The generator and the probe import klayout.db at module level, so the
generator is loaded with that module stubbed: only its netlist-side functions
run here. The committed GDS, DRC, LVS, native-LVS and extraction artifacts
are checked by hash and content without KLayout. The pad table is generated
from one source and must match its committed copy and the decision record.
unittest; also runs under pytest.
"""
from collections import Counter
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BLOCK = ROOT / "layout" / "test_path"
NETLIST = ROOT / "design" / "netlists" / "test_path.spice"
DECISION = ROOT / "spec" / "run3-test-path-decision.md"
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

DENSITY = {"DCF.1b", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3"}
INTERFACE = ("PROG_EN", "TS_EN", "SN_EN", "PT_EN", "CS_EN", "C1_EN", "C2_EN", "C3_EN", "VDD", "VSS",
             "BLG_I", "BTF", "BTP", "BTS")


def load_without_klayout(path, name):
    for module in ("klayout", "klayout.db"):
        sys.modules.setdefault(module, types.ModuleType(module))
    return load_module(path, name)


PAD = load_without_klayout(BLOCK / "pad_table.py", "test_path_pad_table")
GEN = load_without_klayout(BLOCK / "generate.py", "test_path_generate")


def read(name):
    return json.loads((BLOCK / name).read_text())


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


class Generator(unittest.TestCase):
    def test_the_rows_are_the_committed_netlist_in_netlist_order(self):
        groups = GEN.devices()
        self.assertEqual({name: len(rows) for name, rows in groups.items()},
                         {"resistor": 3, "switch": 7, "logic_b": 18, "logic_a": 24})
        self.assertEqual([row[0] for row in groups["switch"]], ["MTSW", "MNSW", "MPSW", "MSSW", "MASW", "MBSW", "MCSW"])
        self.assertEqual([row[0] for row in groups["resistor"]], ["RA", "RB", "RC"])
        self.assertEqual(groups["resistor"][2][3:], (100.0, 2.0, 1))
        self.assertEqual(groups["switch"][0][1:], (["BLG_I", "G_T", "BTF", "VSS"], "nfet_06v0", 0.7, 10.0, 5))
        self.assertEqual(groups["switch"][1][1:], (["BLG_I", "G_N", "BTS", "VSS"], "nfet_06v0", 0.7, 2.0, 1))
        self.assertEqual(groups["switch"][2][1], ["BTF", "G_P", "BTP", "VSS"])
        self.assertEqual(groups["switch"][3][1], ["BLG_I", "G_S", "VSS", "VSS"])
        for tag, node in zip("ABC", ("CAL1", "CAL2", "CAL3"), strict=True):
            self.assertEqual(groups["switch"][4 + "ABC".index(tag)][1], ["BLG_I", f"G_{tag}", node, "VSS"])

    def test_every_gate_is_an_inverter_and_a_nor_per_switch(self):
        """The inverter takes the enable, the NOR takes the inverted enable and PROG_EN: EN & ~PROG_EN."""
        enables = {"T": "TS_EN", "N": "SN_EN", "P": "PT_EN", "S": "CS_EN", "A": "C1_EN", "B": "C2_EN", "C": "C3_EN"}
        logic = GEN.devices()["logic_a"] + GEN.devices()["logic_b"]
        self.assertEqual(Counter(row[2] for row in logic), {"nfet_03v3": 21, "pfet_03v3": 21})
        for tag, enable in enables.items():
            inverter = {row[0]: row for row in logic if row[0] in (f"MN{tag}I", f"MP{tag}I")}
            self.assertEqual(inverter[f"MN{tag}I"][1], [f"E{tag}B", enable, "VSS", "VSS"])
            self.assertEqual(inverter[f"MP{tag}I"][1], [f"E{tag}B", enable, "VDD", "VDD"])
            nor = {row[0]: row[1] for row in logic if row[0] in (f"MN{tag}1", f"MN{tag}2", f"MP{tag}1", f"MP{tag}2")}
            self.assertEqual(nor[f"MN{tag}1"], [f"G_{tag}", "PROG_EN", "VSS", "VSS"])        # PROG_EN pulls the gate low
            self.assertEqual(nor[f"MN{tag}2"], [f"G_{tag}", f"E{tag}B", "VSS", "VSS"])
            self.assertEqual(nor[f"MP{tag}1"], [f"G_{tag}", "PROG_EN", f"P{tag}_MID", "VDD"])     # the upper pull-up
            self.assertEqual(nor[f"MP{tag}2"], [f"P{tag}_MID", f"E{tag}B", "VDD", "VDD"])          # the lower pull-up
        self.assertEqual(len(logic), 42)

    def test_the_reference_is_the_committed_one(self):
        self.assertEqual(GEN.reference(GEN.devices()), (BLOCK / "reference.spice").read_text())
        lines = (BLOCK / "reference.spice").read_text().splitlines()
        self.assertEqual(lines[0], ".subckt test_path " + " ".join(INTERFACE))
        self.assertEqual(lines[-1], ".ends")
        self.assertEqual(len(lines), 54)                                     # 52 devices, the subckt and .ends
        self.assertIn("XMTSW BLG_I G_T BTF VSS nfet_06v0 L=0.7u W=10u nf=5 m=1", lines)
        self.assertIn("XMNSW BLG_I G_N BTS VSS nfet_06v0 L=0.7u W=2u nf=1 m=1", lines)
        self.assertIn("XRC CAL3 VSS VSS ppolyf_u_2k_6p0 r_width=2u r_length=100u m=1", lines)
        self.assertEqual(Counter(line.split()[4 if line.split()[1] in ("CAL1", "CAL2", "CAL3") else 5]
                                 for line in lines[1:-1]),
                         {"nfet_06v0": 7, "nfet_03v3": 21, "pfet_03v3": 21, "ppolyf_u_2k_6p0": 3})

    def test_the_leaves_are_the_committed_sizes(self):
        self.assertEqual(GEN.leaf_of("nfet_06v0", 0.7, 10.0, GEN.MOS), ("nfet_06v0_w10_l07", 5))
        self.assertEqual(GEN.leaf_of("nfet_06v0", 0.7, 2.0, GEN.MOS), ("nfet_06v0_w2_l07", 1))
        self.assertEqual(GEN.leaf_of("nfet_03v3", 0.28, 1.0, GEN.MOS), ("nfet_03v3_w1_l028", 1))
        self.assertEqual(GEN.leaf_of("pfet_03v3", 0.28, 2.0, GEN.MOS), ("pfet_03v3_w2_l028", 1))
        self.assertEqual(GEN.kind_of("ppolyf_u_2k_6p0", 100.0, 2.0), "ppolyf_u_2k_6p0_w2_l100")
        with self.assertRaises(ValueError):
            GEN.leaf_of("nfet_06v0", 0.7, 99.0, GEN.MOS)

    def test_the_netlist_is_the_drawn_circuit(self):
        calls = [l.split() for l in NETLIST.read_text().splitlines() if l.startswith("X")]
        self.assertEqual(len(calls), 52)
        self.assertEqual([c[0][1:] for c in calls][:6], ["MNTI", "MPTI", "MPT1", "MPT2", "MNT1", "MNT2"])
        model = lambda c: next(tok for tok in c if tok.startswith(("nfet_", "pfet_", "ppolyf_")))  # noqa: E731
        self.assertEqual({c[0][1:] for c in calls if model(c) == "nfet_06v0"},
                         {"MTSW", "MNSW", "MPSW", "MSSW", "MASW", "MBSW", "MCSW"})
        for c in calls:
            if c[0][1:] in ("RA", "RB", "RC"):
                self.assertEqual(c[4], "ppolyf_u_2k_6p0")


class PadTable(unittest.TestCase):
    def test_the_committed_table_is_a_fresh_generation(self):
        self.assertEqual((BLOCK / "pad_table.json").read_text(), PAD.emit())
        with mock.patch("sys.argv", ["pad_table.py", "--check"]), mock.patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(PAD.main(), 0)
        self.assertNotIn("PAD_TABLE_MARKDOWN", DECISION.read_text())

    def test_the_table_fits_the_frame_and_names_the_block_pins(self):
        table = PAD.table()
        self.assertEqual(table["frame"]["positions"], 56)
        self.assertEqual(table["totals"], {"pads": 11, "by_slot_type": {"bare site": 2, "analog site": 2,
                                                                         "input-only site": 6, "bidirectional site": 1},
                                          "baseline_positions": 18, "positions_used": 29, "positions_free": 27,
                                          "unprotected_sites": 2})
        self.assertLessEqual(table["totals"]["by_slot_type"]["analog site"], table["frame"]["site_types"]["analog"])
        self.assertLessEqual(table["totals"]["by_slot_type"]["input-only site"], table["frame"]["site_types"]["input-only"])
        ports = NETLIST.read_text().split(".subckt")[1].split("*")[0].split()[1:15]
        self.assertEqual(ports, list(INTERFACE))
        for pad in table["pads"]:
            if pad["block_pin"] is not None:
                self.assertIn(pad["block_pin"], ports, pad["signal"])
        self.assertEqual({p["signal"] for p in table["pads"] if p["pad"] in ("TP01", "TP02", "TP03", "TP04")},
                         {"BLT", "BGRD", "BLS", "BLP"})
        self.assertTrue(all(p["protection"].startswith("none") for p in table["pads"] if p["pad"] in ("TP01", "TP02")))
        self.assertTrue(all(p["protection"].startswith("standard") for p in table["pads"] if p["pad"] in ("TP03", "TP04")))
        self.assertIsNone(next(p for p in table["pads"] if p["signal"] == "BGRD")["block_pin"])
        self.assertEqual(table["reserved_core_site"]["node"].startswith("BTS"), True)

    def test_the_decision_record_carries_the_table(self):
        self.assertIn(PAD.markdown(), DECISION.read_text())


class Outline(unittest.TestCase):
    def test_the_outline_binds_the_stream_and_the_netlist(self):
        o = read("outline.json")
        self.assertEqual((o["width_um"], o["height_um"]), (196.78, 104.18))
        self.assertEqual(o["gds_sha256"], digest(BLOCK / "test_path.gds"))
        self.assertEqual(o["inputs"]["design/netlists/test_path.spice"], digest(NETLIST))
        self.assertEqual(o["inputs"]["design/cells/test_path.sch"],
                         digest(ROOT / "design" / "cells" / "test_path.sch"))
        self.assertEqual(len(o["pins"]), 14)
        self.assertEqual(sorted(o["pins"]), sorted(INTERFACE))
        self.assertEqual(len(o["lanes"]), 24)
        self.assertEqual(len(o["probes"]), 38)
        self.assertEqual([(r["name"], r["devices"], r["channels"]) for r in o["rows"]],
                         [("resistor", 3, 4), ("switch", 7, 15), ("logic_b", 18, 15), ("logic_a", 24, 19)])


class VerificationReports(unittest.TestCase):
    def test_curated_deck_is_clean(self):
        report = read("drc_report.json")
        self.assertEqual((report["status"], report["violation_count"]), ("clean", 0))
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + digest(BLOCK / "test_path.gds"))

    def test_native_deck_finds_only_die_level_density_minimums(self):
        report = read("drc_native_report.json")
        self.assertEqual(report["status"], "violations")
        self.assertEqual(len(report["coverage"]["rule_categories"]), 771)
        self.assertEqual(Counter(marker["rule"] for marker in report["violations"]), Counter(DENSITY))
        self.assertTrue(all(marker["cell"] == "test_path" for marker in report["violations"]))

    def test_klt_deck_matches_the_block(self):
        report = read("lvs_report.json")
        self.assertEqual((report["status"], report["error_count"]), ("match", 0))
        self.assertEqual(report["counts"], {"nets": {"layout": 38, "reference": 38, "matched": 38},
                                           "devices": {"layout": 76, "reference": 76, "matched": 76},
                                           "pins": {"layout": 14, "reference": 14, "matched": 14}})
        self.assertTrue(all(p["pin"] for p in report["net_correspondence"] if p["layout"] in INTERFACE))
        self.assertTrue(all(p["layout"] == p["reference"] for p in report["net_correspondence"] if p["pin"]))
        self.assertEqual(report["reference_conversion"]["device_map"]["ppolyf_u_2k_6p0"],
                         {"kind": "resistor", "class": "ppolyf_u_2k"})

    def test_native_deck_strictly_matches_the_block_and_rejects_the_controls(self):
        summary = read("native_results.json")
        self.assertEqual(summary["open_pdks"], "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7")
        self.assertEqual((summary["variant"], summary["poly_res"]), ("D", "2k"))
        self.assertEqual(set(summary["cases"]), {"test_path", "lane_cut", "pin_swap"})
        case = summary["cases"]["test_path"]
        self.assertTrue(case["strict_match"])
        self.assertEqual(case["pairs"], {"device": {"Match": 52}, "net": {"Match": 38}, "pin": {"Match": 14}})
        self.assertEqual(case["layout_devices"], {"nfet_03v3": 21, "nfet_06v0": 7, "pfet_03v3": 21,
                                                  "ppolyf_u_2k_6p0": 3})
        self.assertEqual(case["source_gds_sha256"], case["tested_gds_sha256"])
        cut = summary["cases"]["lane_cut"]
        self.assertEqual((cut["circuit"], cut["strict_match"]), ("NoMatch", False))
        self.assertEqual(cut["pairs"]["device"], {"Match": 49, "Mismatch": 3})
        swap = summary["cases"]["pin_swap"]
        self.assertEqual(swap["circuit"], "Match")
        self.assertEqual(swap["pin_name_differences"], [["SN_EN", "TS_EN"], ["TS_EN", "SN_EN"]])
        self.assertFalse(swap["strict_match"])

    def test_cross_reference_databases_are_kept(self):
        for case in ("test_path", "lane_cut", "pin_swap"):
            with gzip.open(BLOCK / "native" / case / "test_path.lvsdb.gz", "rb") as stream:
                self.assertEqual(stream.read(15), b"#%lvsdb-klayout")
            self.assertEqual(sorted(p.name for p in (BLOCK / "native" / case).iterdir()),
                             ["reference.cdl", "test_path.lvsdb.gz"])
        cdl = (BLOCK / "native" / "test_path" / "reference.cdl").read_text().splitlines()
        self.assertEqual(cdl[0], ".subckt test_path " + " ".join(INTERFACE))
        self.assertTrue(all(line[0] in "MR." for line in cdl))
        resistors = [line for line in cdl if line.startswith("R")]
        self.assertEqual(resistors, ["RRA CAL1 VSS VSS ppolyf_u_2k_6p0 W=2u L=4u R=4000 A=8 P=12",
                                     "RRB CAL2 VSS VSS ppolyf_u_2k_6p0 W=2u L=10u R=10000 A=20 P=24",
                                     "RRC CAL3 VSS VSS ppolyf_u_2k_6p0 W=2u L=100u R=100000 A=200 P=204"])


class Extraction(unittest.TestCase):
    def test_report_binds_the_committed_layout_and_biases_every_body(self):
        report = read("pex/pex_report.json")
        self.assertEqual(report["status"], "not_checked")
        self.assertEqual(report["measurement"]["mode"], "extract-only")
        self.assertEqual((report["extraction"]["device_count"], report["extraction"]["net_count"]), (76, 38))
        self.assertEqual(report["body_bias"]["status"], "biased")
        self.assertEqual(report["body_bias"]["unbiased_device_count"], 0)
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + digest(BLOCK / "test_path.gds"))
        self.assertEqual(report["extraction"]["netlist_sha256"], digest(BLOCK / "pex" / "extracted.spice"))
        self.assertEqual(report["provenance"]["deck"]["options"]["poly_res"], "2k")

    def test_extracted_deck_has_its_parasitics(self):
        text = (BLOCK / "pex" / "extracted.spice").read_text()
        self.assertTrue(text.startswith("* extracted by klt extract --deck gf180mcu\n"))
        self.assertIn(".SUBCKT test_path BLG_I BTF BTP BTS C1_EN C2_EN C3_EN CS_EN PROG_EN PT_EN SN_EN", text)
        cards = [line for line in text.splitlines() if line.startswith("X$")]
        self.assertEqual(len(cards), 76)
        self.assertEqual(Counter(line.split()[5] for line in cards if "ppolyf" not in line),
                         {"nfet_06v0": 31, "nfet_03v3": 21, "pfet_03v3": 21})
        self.assertEqual(sum(line.startswith("R") for line in text.splitlines()), 302)
        self.assertEqual(sum(line.startswith("C") for line in text.splitlines()), 376)
        self.assertEqual(sum(" ppolyf_u_2k " in line for line in text.splitlines()), 3)
        self.assertNotIn("\\$4__t0 VSS__t0 VSS__t29 ppolyf_u_2k_6p0", text)


class DecisionRecord(unittest.TestCase):
    def test_the_record_cites_the_committed_evidence(self):
        text = DECISION.read_text()
        self.assertIn("`sim/run3-test-path/records/20261206-001519-d7fa70c.md`", text)
        self.assertTrue((ROOT / "sim" / "run3-test-path" / "records" / "20261206-001519-d7fa70c.md").is_file())
        self.assertIn("**Status**: PROPOSED for operator ratification.", text)
        self.assertIn("## Per grid region served", text)
        self.assertIn("## Pad table: standalone quarter-slot frame", text)


if __name__ == "__main__":
    unittest.main()
