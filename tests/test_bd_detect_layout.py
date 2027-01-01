"""Bind the breakdown-detect front-end layout (issue #817) to its generator and reports.

The generator imports klayout.db at module level, so it is loaded with that
module stubbed: only its netlist-side functions run here. The committed GDS,
DRC, LVS and native-LVS artifacts are checked by hash and content without
KLayout. unittest; also runs under pytest.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
BLOCK = ROOT / "layout" / "bd_detect"
NETLIST = ROOT / "design" / "netlists" / "bd_detect.spice"
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

DENSITY = {"DCF.1b", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3"}
INTERFACE = ("PROG_EN", "RB_TOP", "BL", "VDD", "VSS", "BD_DET")
PCELLS = {"nfet_10v0_asym_w10_2f", "nfet_10v0_asym_w4_2f"}
AREA_BUDGET_UM2 = 15000.0    # spec/breakdown-detect-decision.md, section 6


def load_generator():
    """The generator with any missing KLayout module stubbed for the load only.

    A stub left in sys.modules would make later test files believe KLayout is installed.
    """
    with mock.patch.dict(sys.modules):
        for module in ("klayout", "klayout.db"):
            sys.modules.setdefault(module, types.ModuleType(module))
        return load_module(BLOCK / "generate.py", "bd_detect_generate")


GEN = load_generator()


def read(name):
    return json.loads((BLOCK / name).read_text())


def digest(path):
    return sha256(Path(path).read_bytes()).hexdigest()


class Generator(unittest.TestCase):
    def test_the_reference_is_the_committed_one(self):
        self.assertEqual(GEN.reference(GEN.cards()), (BLOCK / "reference.spice").read_text())

    def test_the_reference_is_the_netlist_as_drawn(self):
        cards = GEN.cards()
        lines = (BLOCK / "reference.spice").read_text().splitlines()
        self.assertEqual(lines[0], ".subckt bd_detect " + " ".join(INTERFACE))
        self.assertEqual(lines[-1], ".ends")
        drawn = {line.split()[0][1:]: line.split() for line in lines[1:-1]}
        self.assertEqual((len(cards), len(drawn)), (54, 101))
        for inst, nodes, model, sizes in cards:
            if model.startswith("ppolyf"):
                chain = [drawn[f"{inst}_{i}"] for i in range(GEN.SEGMENTS[inst])]
                lengths = [float(c[-2].split("=")[1].rstrip("u")) for c in chain]
                self.assertAlmostEqual(sum(lengths), sizes["r_length"], places=6, msg=inst)
                self.assertLessEqual(max(lengths) - min(lengths), 0.0051, inst)
                # end to end, from one of the card's nodes to the other, nothing in between shared
                self.assertEqual({chain[0][1], chain[-1][2]}, set(nodes[:2]), inst)
                self.assertTrue(all(a[2] == b[1] for a, b in zip(chain, chain[1:])), inst)
                self.assertTrue(all(c[3] == nodes[2] and c[4] == model for c in chain), inst)
            else:
                self.assertEqual(drawn[inst][1:1 + len(nodes) + 1], [*nodes, model], inst)
        self.assertEqual(drawn["MXSWP"][-3:], ["W=20u", "nf=2", "m=1"])
        self.assertEqual(drawn["MINP"][-3:], ["W=4u", "nf=1", "m=1"])
        # the second finger of each input PCell: off, gate on VSS, source on its drain
        for inst, node in (("MINP", "s1"), ("MINN", "s2")):
            self.assertEqual(drawn[f"{inst}_dum"][1:6], [node, "VSS", node, "VSS", "nfet_10v0_asym"])
            self.assertEqual(drawn[f"{inst}_dum"][-3:], ["W=4u", "nf=1", "m=1"])

    def test_segments_stay_on_the_grid(self):
        self.assertEqual(GEN.split_length(215.03, 4), [53.76, 53.76, 53.755, 53.755])
        with self.assertRaises(ValueError):
            GEN.split_length(1.001, 2)


class Recorder(GEN.router.Draw):
    """The periphery's Draw with its one KLayout call replaced: each box is listed, in nm."""

    def __init__(self):
        self.layout, self.boxes = self, []

    def create_cell(self, name):
        return name

    def box(self, cell, spec, x0, y0, x1, y1):
        self.boxes.append((spec, *(round(v * 1000) for v in (x0, y0, x1, y1))))


class SharedMosBody(unittest.TestCase):
    """Issue #1021: the detector's single-finger MOS is the periphery's drawing, with its own settings."""

    def drawn(self, builder, model, length, width):
        draw = Recorder()
        return builder(draw, model, length, width), draw.boxes

    def test_both_builders_draw_through_the_one_routine(self):
        router = GEN.router
        with mock.patch.object(router, "mos_body", wraps=router.mos_body) as body:
            GEN.mos(Recorder(), "pfet_03v3", 0.28, 0.42)
            router.mos(Recorder(), "pfet_06v0", 0.7, 4.0)
        detector, periphery = body.call_args_list
        self.assertEqual(detector.args[2:], (True, 0.28, 0.42))
        self.assertEqual(detector.kwargs, {"setback": 0.52, "well_west": -0.45, "snap": True})
        self.assertEqual((periphery.args[2:], periphery.kwargs), ((True, 0.7, 4.0), {}))

    def test_at_the_peripherys_setback_only_the_well_edge_and_the_dualgate_differ(self):
        router = GEN.router
        for flavor in ("nfet", "pfet"):
            with self.subTest(flavor):
                model = f"{flavor}_06v0"           # L >= 0.42 um: the detector's setback is 0.45 um too
                ours, boxes = self.drawn(GEN.mos, model, 0.7, 4.0)
                theirs, base = self.drawn(router.mos, model, 0.7, 4.0)
                if flavor == "pfet":
                    well = base.index((router.NWELL, -300, -700, 3700, 4700))
                    base[well] = (router.NWELL, -450, -700, 3700, 4700)
                # the Dualgate comes last, after the terminal vias, 0.5 um about the footprint
                self.assertEqual(boxes, base + [(router.DUALGATE, *(round(v * 1000) for v in ours.box))])
                self.assertEqual(ours.box, [round(v + d, 3) for v, d in zip(theirs.box, (-0.5, -0.5, 0.5, 0.5))]
                                 if flavor == "nfet" else [-0.95, -1.2, 4.2, 5.35])
                self.assertEqual([name for name, _, _ in ours.pins], list("DGSB"))
                self.assertEqual(ours.pins, [(name, round(x, 3), y) for name, x, y in theirs.pins])
                self.assertEqual((ours.gap, theirs.gap), (1.0, 1.8 if flavor == "pfet" else 1.0))
                self.assertEqual((ours.cell, theirs.cell), (f"{model}_l0p7_w4", f"{flavor[0]}_0p7_4"))

    def test_a_short_gate_sets_the_contacts_back_to_the_pin_pitch(self):
        item, boxes = self.drawn(GEN.mos, "pfet_03v3", 0.28, 0.42)
        self.assertEqual(item.pins, [("D", 2.5, 0.25), ("G", 1.84, 1.07), ("S", 1.18, 0.25), ("B", 0.19, 0.35)])
        self.assertAlmostEqual(item.pins[1][1] - item.pins[2][1], GEN.PIN_PITCH, places=9)
        # a 3.3 V device: no Dualgate, the n-well is the footprint in x, and the PFET keeps its gap
        self.assertNotIn(GEN.router.DUALGATE, {box[0] for box in boxes})
        self.assertEqual((item.box, item.gap), ([-0.45, -0.7, 3.42, 1.27], 1.8))
        self.assertIn((GEN.router.NWELL, -450, -700, 3420, 1300), boxes)


class Outline(unittest.TestCase):
    def test_the_outline_binds_the_stream_the_netlist_and_the_budget(self):
        o = read("outline.json")
        self.assertEqual((o["width_um"], o["height_um"]), (201.77, 73.5))
        self.assertLessEqual(o["area_um2"], AREA_BUDGET_UM2)
        self.assertEqual(o["gds_sha256"], digest(BLOCK / "bd_detect.gds"))
        self.assertEqual(o["inputs"]["design/netlists/bd_detect.spice"], digest(NETLIST))
        self.assertEqual(o["inputs"]["design/cells/bd_detect.sch"],
                         digest(ROOT / "design" / "cells" / "bd_detect.sch"))
        self.assertEqual(sorted(o["pins"]), sorted(INTERFACE))
        self.assertIn("201.77 x 73.50 um = 14,830 um²", (BLOCK / "README.md").read_text())


class VerificationReports(unittest.TestCase):
    def assert_binds_the_stream(self, report):
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + digest(BLOCK / "bd_detect.gds"))

    def test_curated_deck_markers_are_all_inside_the_stock_pcell(self):
        report = read("drc_report.json")
        self.assert_binds_the_stream(report)
        self.assertEqual(report["rule_counts"], {"comp.enclosing.contact.1": 116, "comp.width.mv.1": 4})
        self.assertTrue(all(marker["source_cell"] in PCELLS for marker in report["violations"]))

    def test_native_deck_markers_are_the_pcell_and_die_level_density(self):
        report = read("drc_native_report.json")
        self.assert_binds_the_stream(report)
        self.assertEqual(report["rule_counts"], {**dict.fromkeys(DENSITY, 1),
                                                 "CO.4": 58, "DF.6_MV": 4, "PL.4_MV": 4})
        for marker in report["violations"]:
            self.assertIn(marker["cell"], {"bd_detect"} if marker["rule"] in DENSITY else PCELLS)

    def test_klt_deck_matches_the_block(self):
        report = read("lvs_report.json")
        self.assertEqual((report["status"], report["error_count"]), ("match", 0))
        self.assertEqual(report["environment"]["layout_sha256"], digest(BLOCK / "bd_detect.gds"))
        self.assertEqual(report["environment"]["reference_sha256"], digest(BLOCK / "reference.spice"))
        self.assertEqual(report["counts"], {"nets": {"layout": 78, "reference": 78, "matched": 78},
                                            "devices": {"layout": 103, "reference": 103, "matched": 103},
                                            "pins": {"layout": 6, "reference": 6, "matched": 6}})
        self.assertTrue(all(p["layout"] == p["reference"] for p in report["net_correspondence"] if p["pin"]))

    def test_native_deck_strictly_matches_the_block_and_rejects_the_controls(self):
        summary = read("native_results.json")
        self.assertEqual(summary["open_pdks"], "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7")
        self.assertEqual((summary["variant"], summary["poly_res"]), ("D", "2k"))
        self.assertEqual(set(summary["cases"]), {"bd_detect", "riser_cut", "pin_swap"})
        case = summary["cases"]["bd_detect"]
        self.assertTrue(case["strict_match"])
        self.assertEqual(case["pairs"], {"device": {"Match": 54}, "net": {"Match": 31}, "pin": {"Match": 6}})
        self.assertEqual(case["layout_devices"], {"cap_mim_2f0fF": 2, "nfet_03v3": 19, "nfet_06v0": 1,
                                                  "nfet_10v0_asym": 6, "pfet_03v3": 19, "ppolyf_u_2k_6p0": 7})
        self.assertEqual(case["source_gds_sha256"], digest(BLOCK / "bd_detect.gds"))
        self.assertEqual(case["tested_gds_sha256"], case["source_gds_sha256"])
        self.assertEqual(case["source_reference_sha256"], digest(BLOCK / "reference.spice"))
        self.assertEqual((summary["cases"]["riser_cut"]["circuit"], summary["cases"]["riser_cut"]["strict_match"]),
                         ("NoMatch", False))
        swap = summary["cases"]["pin_swap"]
        self.assertEqual((swap["circuit"], swap["strict_match"]), ("Match", False))
        self.assertEqual(swap["pin_name_differences"], [["BD_DET", "PROG_EN"], ["PROG_EN", "BD_DET"]])

    def test_cross_reference_databases_are_kept(self):
        for case in ("bd_detect", "riser_cut", "pin_swap"):
            with gzip.open(BLOCK / "native" / case / "bd_detect.lvsdb.gz", "rb") as stream:
                self.assertEqual(stream.read(15), b"#%lvsdb-klayout")
        cdl = (BLOCK / "native" / "bd_detect" / "reference.cdl").read_text().splitlines()
        self.assertEqual(Counter(line[0] for line in cdl), {"M": 45, "R": 54, "C": 2, ".": 2})


if __name__ == "__main__":
    unittest.main()
