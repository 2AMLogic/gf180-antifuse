"""Bind the routed demo analog assembly (issue #634) to its generator, reports and extraction.

The generator imports klayout.db at module level, so it is loaded with that
module stubbed: only its netlist-side functions run here. The committed GDS,
DRC, LVS and extraction artifacts are checked by hash and content without
KLayout; ``layout/demo_analog/check.py`` is the physical and LVS oracle and runs
in CI on its own. unittest; also runs under pytest.
"""
import json
import sys
import types
import unittest
from collections import Counter
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ANALOG = ROOT / "layout" / "demo_analog"
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

DENSITY = {"DCF.1b", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3"}
INTERFACE = {"PROG_EN", "READ_EN", "RSEL_0", "RSEL_1", "RSEL_2", "CSEL_0", "CSEL_1", "CSEL_2", "BLG_I", "VDD", "VPP",
             "VCLAMP", "IREF", "RDATA", "VDDH_I", "VDDL", "VSS"}
INPUTS = {"demo_legs": ROOT / "layout/demo_legs/nine_port", "array_3x3": ROOT / "layout/array_3x3"}


def load_without_klayout(path, name):
    for module in ("klayout", "klayout.db"):
        sys.modules.setdefault(module, types.ModuleType(module))
    return load_module(path, name)


GEN = load_without_klayout(ANALOG / "generate.py", "demo_analog_generate")


def read(name):
    return json.loads((ANALOG / name).read_text())


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


class Generator(unittest.TestCase):
    def test_interface_is_the_legs_the_array_and_the_shared_line(self):
        self.assertEqual(set(GEN.INTERFACE), INTERFACE)
        self.assertEqual(set(GEN.LEG_INTERFACE), {"PROG_EN", "READ_EN", "VDD", "VSS", "BLG_I", "VPP", "VCLAMP", "IREF", "RDATA"})
        self.assertEqual(set(GEN.ARRAY_INTERFACE), {"RSEL_0", "RSEL_1", "RSEL_2", "CSEL_0", "CSEL_1", "CSEL_2", "BLG_I", "PLG_I",
                                                     "VDDH_I", "VDDL", "VSS"})
        self.assertNotIn("PLG_I", GEN.INTERFACE)
        self.assertEqual(GEN.BLOCKS["demo_legs"], INPUTS["demo_legs"] / "demo_legs.gds")
        self.assertEqual(GEN.BLOCKS["array_3x3"], ROOT / "layout/array_3x3/array_3x3.gds")

    def test_block_references_are_kept_verbatim_and_the_assembly_adds_its_own_subcircuit(self):
        text = (ANALOG / "reference.spice").read_text().splitlines()
        self.assertEqual(text[0], ".subckt demo_analog " + " ".join(GEN.INTERFACE))
        self.assertEqual(text[1], "XLEGS PROG_EN READ_EN VDD VSS BLG_I VPP VCLAMP IREF RDATA demo_legs")
        # the array's PLG_I port lands on VSS: the selected row's plate return reaches VSS through PLG_I
        self.assertEqual(text[2], "XARRAY RSEL_0 RSEL_1 RSEL_2 CSEL_0 CSEL_1 CSEL_2 BLG_I VSS VDDH_I VDDL VSS array_3x3")
        self.assertEqual(text[3], ".ends")
        legs = [line for line in text[4:] if line.strip()]
        expected = [line for block in ("demo_legs", "array_3x3")
                    for line in (INPUTS[block] / "reference.spice").read_text().splitlines() if line.strip()]
        self.assertEqual(legs, expected)
        with self.assertRaises(ValueError):
            GEN.channel_text(".subckt other x\n.ends", "demo_legs")


class Outline(unittest.TestCase):
    def setUp(self):
        self.outline = read("outline.json")

    def test_inputs_match_the_committed_blocks(self):
        for block, item in self.outline["inputs"].items():
            self.assertEqual(digest(ROOT / item["gds"]), item["sha256"], block)
            self.assertEqual(digest(ROOT / item["reference"]), item["reference_sha256"], block)
            self.assertEqual(ROOT / item["gds"], INPUTS[block] / f"{block}.gds")
            self.assertEqual(ROOT / item["reference"], INPUTS[block] / "reference.spice")

    def test_blocks_placements_and_box_are_consistent(self):
        o, legs, array = self.outline, self.outline["blocks"]["demo_legs"], self.outline["blocks"]["array_3x3"]
        legs_fp = json.loads((INPUTS["demo_legs"] / "footprint.json").read_text())["block"]
        array_o = json.loads((ROOT / "layout/array_3x3/outline.json").read_text())
        self.assertEqual((legs["width_um"], legs["height_um"]), (legs_fp["width_um"], legs_fp["height_um"]))
        self.assertEqual((array["width_um"], array["height_um"]), (array_o["width_um"], array_o["height_um"]))
        self.assertEqual(legs["bbox_um"][0], 0.0)                       # the legs' west edge at x = 0
        self.assertEqual(array["bbox_um"][1], 0.0)                       # the array's south edge at y = 0
        self.assertAlmostEqual(array["bbox_um"][0] - legs["bbox_um"][2], o["gap_um"], places=3)
        self.assertAlmostEqual(legs["offset_um"][0], -0.79, places=3)
        self.assertAlmostEqual(array["offset_um"][1], -18.77, places=3)
        box = o["bbox_um"]
        self.assertEqual(box, [0.0, 0.0, round(array["bbox_um"][2], 3), round(array["bbox_um"][3], 3)])
        self.assertAlmostEqual(o["width_um"], box[2] - box[0], places=3)
        self.assertAlmostEqual(o["height_um"], box[3] - box[1], places=3)
        self.assertAlmostEqual(o["area_um2"], o["width_um"] * o["height_um"], places=2)
        self.assertAlmostEqual(o["connection_space_um2"], o["area_um2"] - legs["area_um2"] - array["area_um2"], places=2)

    def test_routes_are_the_three_connections_and_seven_stubs_on_metal5(self):
        routes = {r["net"]: r["segments_um"] for r in self.outline["routes"]}
        self.assertEqual(set(routes), set(GEN.LEG_INTERFACE) | {"PLG_I"})
        self.assertIn("Metal5 (81/0)", self.outline["routing_metal"])
        for net in ("BLG_I", "VSS"):
            (x0, y0, x1, y1), (hx0, hy0, hx1, hy1) = routes[net]
            self.assertEqual(x0, x1)                                        # the riser is vertical
            self.assertEqual((y1, hx0), (hy0, x0))                          # and meets the run at its top
            self.assertLess(x0, self.outline["blocks"]["demo_legs"]["bbox_um"][2])
            self.assertGreater(hx1, self.outline["blocks"]["array_3x3"]["bbox_um"][0])
        (px0, py0, px1, py1), = routes["PLG_I"]
        self.assertEqual(px0, px1)
        self.assertEqual(routes["VSS"][1][1], py1)                          # the plate return lands on the VSS run's y
        for net in set(GEN.LEG_INTERFACE) - {"BLG_I", "VSS"}:
            (x0, y0, x1, y1), = routes[net]
            self.assertEqual((x0, x1), (x0, x0))
            self.assertEqual(y1, 472.57)

    def test_pins_are_the_interface_at_the_documented_spots(self):
        pins = self.outline["pins"]
        self.assertEqual(set(pins), INTERFACE)
        self.assertEqual(self.outline["pin_layer"], "81/10")
        for net in ("BLG_I", "VSS", "VDDH_I", "VDDL"):
            self.assertEqual(pins[net], [round(v, 3) for v in self._array_pin(net)])
        for net in ("PROG_EN", "READ_EN", "VDD", "VPP", "VCLAMP", "IREF", "RDATA"):
            self.assertEqual(pins[net][1], 472.57)

    @staticmethod
    def _array_pin(net):
        table = {"BLG_I": (204.13, 493.88), "VSS": (77.00, 525.13), "VDDH_I": (203.13, 522.63), "VDDL": (199.13, 523.88)}
        x, y = table[net]
        return x + 87.17, y - 18.77


class VerificationReports(unittest.TestCase):
    def test_curated_deck_is_clean(self):
        report = read("drc_report.json")
        self.assertEqual((report["status"], report["violation_count"]), ("clean", 0))
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + digest(ANALOG / "demo_analog.gds"))

    def test_native_deck_finds_only_die_level_density_minimums(self):
        report = read("drc_native_report.json")
        self.assertEqual(len(report["coverage"]["rule_categories"]), 771)
        self.assertEqual(set(Counter(m["rule"] for m in report["violations"])), DENSITY)
        self.assertEqual(report["environment"]["klayout_binary"], "/usr/bin/klayout")
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + digest(ANALOG / "demo_analog.gds"))

    def test_klt_lvs_matches_with_every_pin_paired_by_name(self):
        report = read("lvs_report.json")
        self.assertEqual((report["status"], report["error_count"]), ("match", 0))
        self.assertEqual(report["counts"], {"nets": {"layout": 70, "reference": 70, "matched": 70},
                                            "devices": {"layout": 110, "reference": 110, "matched": 110},
                                            "pins": {"layout": 17, "reference": 17, "matched": 17}})
        self.assertEqual({(p["layout"], p["reference"]) for p in report["net_correspondence"] if p["pin"]},
                         {(n, n) for n in INTERFACE})
        self.assertTrue(all(m["severity"] == "warning" for m in report["mismatches"]))
        request = read("lvs_request.json")
        self.assertEqual(request["reference"]["device_map"]["ppolyf_u_2k_6p0"], {"kind": "resistor", "class": "ppolyf_u_2k"})
        self.assertEqual(request["layout"]["deck_options"], {"poly_res": "2k"})
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + digest(ANALOG / "demo_analog.gds"))

    def test_reports_carry_no_host_paths(self):
        for name in ("lvs_report.json", "drc_report.json", "drc_native_report.json", "pex/pex_report.json"):
            self.assertNotIn("/home/", (ANALOG / name).read_text(), name)
            self.assertNotIn("/tmp/", (ANALOG / name).read_text(), name)


class Extraction(unittest.TestCase):
    def test_report_binds_the_committed_layout_and_biases_every_body(self):
        report = read("pex/pex_report.json")
        self.assertEqual(report["status"], "not_checked")
        self.assertEqual(report["measurement"]["mode"], "extract-only")
        self.assertEqual((report["extraction"]["device_count"], report["extraction"]["net_count"]), (110, 70))
        self.assertEqual(report["body_bias"]["status"], "biased")
        self.assertEqual(report["body_bias"]["unbiased_device_count"], 0)
        self.assertEqual(report["provenance"]["input"]["content_hash"], "sha256:" + digest(ANALOG / "demo_analog.gds"))
        self.assertEqual(report["extraction"]["netlist_sha256"], digest(ANALOG / "pex/extracted.spice"))
        self.assertEqual(report["provenance"]["deck"]["options"]["poly_res"], "2k")

    def test_extracted_deck_holds_both_blocks_and_their_parasitics(self):
        text = (ANALOG / "pex/extracted.spice").read_text()
        self.assertTrue(text.startswith("* extracted by klt extract --deck gf180mcu\n"))
        lines = text.splitlines()
        start = next(i for i, line in enumerate(lines) if line.startswith(".SUBCKT demo_analog "))
        head = [lines[start].split()[2:]]
        for line in lines[start + 1:]:
            if not line.startswith("+"):
                break
            head.append(line[1:].split())
        self.assertEqual(sum(head, []), sorted(INTERFACE))
        cards = [line for line in text.splitlines() if line.startswith("X$")]
        self.assertEqual(len(cards), 101)                              # the legs' 49 fingers + ballast, the array's 51
        self.assertEqual(sum(line.startswith("C$") for line in text.splitlines()), 9)
        self.assertEqual(sum(line.startswith("R") for line in text.splitlines()), 422)
        self.assertEqual(sum(line.startswith("C") for line in text.splitlines()), 753)
        self.assertEqual(sum(" ppolyf_u_2k " in line for line in cards), 1)
        self.assertEqual(sum("nfet_06v0" in line for line in cards), 7 + 27)
        self.assertEqual(sum("pfet_06v0" in line for line in cards), 7 + 12)
        self.assertEqual(Counter(line.split()[-1] for line in text.splitlines() if line.startswith("C$")),
                         {"1.232e-15": 5, "2.464e-15": 4})


class CiWiring(unittest.TestCase):
    def test_ci_rebuilds_and_checks_the_assembly(self):
        ci = (ROOT / ".github/workflows/ci.yml").read_text()
        for command in ("uv run --no-project --script layout/demo_analog/generate.py --check",
                        "uv run --no-project --script layout/demo_analog/check.py"):
            self.assertIn(command, ci)


class Readme(unittest.TestCase):
    def test_readme_quotes_the_outline(self):
        readme = (ANALOG / "README.md").read_text()
        o = read("outline.json")
        self.assertIn(f"| `demo_analog` | -- | 0 .. {o['width_um']:.2f}, 0 .. {o['height_um']:.2f} | "
                      f"{o['width_um']:.2f} x {o['height_um']:.2f} | {o['area_um2']:,.1f} |", readme)
        for net, (x, y) in o["pins"].items():
            self.assertIn(f"`{net}` | {x:.2f} | {y:.2f} ", readme, net)
        self.assertIn(f"{o['connection_space_um2']:,.1f} um^2", readme)


if __name__ == "__main__":
    unittest.main()
