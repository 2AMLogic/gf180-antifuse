"""Bind the Run 3 demo legs (issue 634) to their generator, reports and extraction.

The generator and the native LVS runner import klayout.db at module level, so
they are loaded with that module stubbed: only their netlist-side functions
run here. The committed GDS, DRC, LVS and extraction artifacts are checked by
hash and content without KLayout. unittest; also runs under pytest.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
LEGS = ROOT / "layout" / "demo_legs"
SIM = ROOT / "sim" / "demo-legs-post-layout"
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

DENSITY = {"DCF.1b", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT.3"}
NATIVE_CELLS = {"demo_legs": 42, "program_leg": 20, "read_leg": 22}


def load_without_klayout(path, name):
    for module in ("klayout", "klayout.db"):
        sys.modules.setdefault(module, types.ModuleType(module))
    return load_module(path, name)


GEN = load_without_klayout(LEGS / "generate.py", "demo_legs_generate")


def read(name):
    return json.loads((LEGS / name).read_text())


class NetlistFlattening(unittest.TestCase):
    def test_interlock_is_inlined_once_per_leg_with_its_own_nets(self):
        rows = GEN.devices("program_leg")
        self.assertEqual(len(rows), 20)
        interlock = [row for row in rows if row[0].startswith("IL_")]
        self.assertEqual(len(interlock), 12)
        nets = {net for row in interlock for net in row[1]}
        self.assertEqual(nets, {"IL_PENB", "IL_RENB", "IL_3_MID", "IL_4_MID", "PROG_EN", "READ_EN",
                                "VDD", "VSS", "PON", "RON_nc"})
        # the read leg binds the same interlock to its own enable polarity
        nets = {net for row in GEN.devices("read_leg") if row[0].startswith("IL_") for net in row[1]}
        self.assertEqual(nets, {"IL_PENB", "IL_RENB", "IL_3_MID", "IL_4_MID", "PROG_EN", "READ_EN",
                                "VDD", "VSS", "PON_nc", "RON"})

    def test_leg_devices_carry_the_committed_defaults(self):
        rows = {row[0]: row for row in GEN.devices("program_leg")}
        self.assertEqual(rows["RB"][1:], (["BL", "RB_TOP", "VSS"], "ppolyf_u_2k_6p0", 7.5, 2.0))
        self.assertEqual(rows["MSW"][1:], (["RB_TOP", "PG", "VPP", "VPP"], "pfet_06v0", 0.7, 20.0))
        self.assertEqual(rows["MLSP1"][2:], ("pfet_06v0", 0.7, 0.5))
        self.assertEqual(rows["MN5"][2:], ("nfet_03v3", 0.28, 1.0))
        self.assertEqual(len(GEN.devices("read_leg")), 22)

    def test_wide_switches_are_folded_and_everything_else_is_one_finger(self):
        self.assertEqual(GEN.leaf_of("pfet_06v0", 0.7, 20.0)[1], 5)
        self.assertEqual(GEN.leaf_of("nfet_06v0", 0.7, 10.0)[1], 5)
        for model, length, width in (("nfet_03v3", 0.28, 1.0), ("pfet_03v3", 1.0, 4.0), ("nfet_06v0", 0.7, 2.0)):
            self.assertEqual(GEN.leaf_of(model, length, width)[1], 1)
        with self.assertRaises(ValueError):
            GEN.leaf_of("nfet_03v3", 0.28, 99.0)

    def test_reference_cards_state_the_drawn_size(self):
        self.assertEqual(GEN.reference_line("MSW", ["RB_TOP", "PG", "VPP", "VPP"], "pfet_06v0", 0.7, 20.0, 5),
                         "XMSW RB_TOP PG VPP VPP pfet_06v0 L=0.7u W=20u nf=5 m=1")
        self.assertEqual(GEN.reference_line("RB", ["BL", "RB_TOP", "VSS"], "ppolyf_u_2k_6p0", 7.5, 2.0),
                         "XRB BL RB_TOP VSS ppolyf_u_2k_6p0 r_width=2u r_length=7.5u m=1")
        self.assertEqual([GEN.tag(v) for v in (0.28, 0.5, 0.7, 1.0, 7.5, 20.0)],
                         ["028", "05", "07", "1", "7p5", "20"])

    def test_committed_references_carry_the_folded_fingers_and_interface(self):
        program = (LEGS / "program_leg" / "reference.spice").read_text().splitlines()
        self.assertEqual(program[0], ".subckt program_leg PROG_EN READ_EN VDD VSS BL VPP")
        self.assertEqual(program[-1], ".ends")
        self.assertEqual(sum(line.endswith("nf=5 m=1") for line in program), 1)
        self.assertEqual(len(program), 22)
        top = (LEGS / "reference.spice").read_text()
        self.assertIn(".subckt demo_legs PROG_EN READ_EN VDD VSS BLG_I VPP VCLAMP IREF RDATA", top)
        self.assertIn("XPG PROG_EN READ_EN VDD VSS BLG_I VPP program_leg", top)
        self.assertIn("XRD PROG_EN READ_EN VCLAMP IREF VDD VSS BLG_I SENSE RDATA read_leg", top)


class Footprint(unittest.TestCase):
    def test_record_matches_the_committed_streams(self):
        record = read("footprint.json")
        for item in (record["block"], *record["legs"].values()):
            self.assertEqual(sha256((LEGS / item["gds"]).read_bytes()).hexdigest(), item["sha256"])
            self.assertAlmostEqual(item["width_um"] * item["height_um"], item["area_um2"], places=2)
        self.assertEqual(record["allowance"]["width_um"], 200)
        self.assertEqual(record["allowance"]["height_um"], 50)
        self.assertEqual(record["allowance"]["area_um2"], 10000)
        block = record["block"]
        self.assertEqual(record["delta"]["width_um"], round(block["width_um"] - 200, 3))
        self.assertEqual(record["delta"]["height_um"], round(block["height_um"] - 50, 3))
        self.assertEqual(record["delta"]["area_um2"], round(block["area_um2"] - 10000, 3))
        # the block stacks both legs with one gap and is as wide as the wider leg
        legs = record["legs"]
        self.assertEqual(block["width_um"], max(leg["width_um"] for leg in legs.values()))
        self.assertGreater(block["height_um"], sum(leg["height_um"] for leg in legs.values()))


class VerificationReports(unittest.TestCase):
    def test_curated_deck_is_clean_on_every_cell(self):
        for name in ("program_leg", "read_leg", "demo_legs"):
            report = read(f"{name}/drc_report.json") if name != "demo_legs" else read("drc_report.json")
            self.assertEqual(report["status"], "clean", name)
            self.assertEqual(report["violation_count"], 0, name)
            self.assertEqual(report["provenance"]["input"]["content_hash"],
                             "sha256:" + sha256((LEGS / name / f"{name}.gds" if name != "demo_legs"
                                                else LEGS / "demo_legs.gds").read_bytes()).hexdigest())

    def test_native_deck_finds_only_die_level_density_minimums(self):
        for name in ("program_leg/drc_native_report.json", "read_leg/drc_native_report.json",
                     "drc_native_report.json"):
            report = read(name)
            self.assertEqual(len(report["coverage"]["rule_categories"]), 771, name)
            rules = Counter(marker["rule"] for marker in report["violations"])
            self.assertEqual(set(rules), DENSITY, name)
            self.assertEqual(report["environment"]["klayout_binary"], "/usr/bin/klayout", name)

    def test_klt_deck_matches_every_cell(self):
        for name in ("program_leg", "read_leg", "demo_legs"):
            report = read(f"{name}/lvs_report.json") if name != "demo_legs" else read("lvs_report.json")
            self.assertEqual(report["status"], "match", name)
            self.assertEqual(report["error_count"], 0, name)
            self.assertEqual(report["power_connectivity"]["status"], "unchecked", name)
        ballast = read("program_leg/lvs_report.json")
        self.assertEqual(ballast["reference_conversion"]["device_map"]["ppolyf_u_2k_6p0"],
                         {"kind": "resistor", "class": "ppolyf_u_2k"})
        self.assertEqual(ballast["provenance"]["deck"]["options"]["poly_res"], "2k")

    def test_native_deck_strictly_matches_the_cells_and_rejects_the_controls(self):
        summary = read("native_results.json")
        self.assertEqual(summary["open_pdks"], "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7")
        self.assertEqual(summary["variant"], "D")
        self.assertEqual(summary["poly_res"], "2k")
        self.assertEqual(set(summary["cases"]), set(NATIVE_CELLS) | {"ballast_open", "enable_swap"})
        for name, devices in NATIVE_CELLS.items():
            case = summary["cases"][name]
            self.assertTrue(case["strict_match"], name)
            self.assertEqual(case["pairs"]["device"], {"Match": devices}, name)
            self.assertEqual(case["layout_devices"].get("ppolyf_u_2k_6p0", 0), 0 if name == "read_leg" else 1)
            self.assertEqual(case["pairs"]["pin"], {"Match": len(GEN.INTERFACE) if name == "demo_legs"
                                                    else len(GEN.subckt(name)[0])}, name)
            self.assertEqual(case["source_gds_sha256"], case["tested_gds_sha256"], name)
        self.assertFalse(summary["cases"]["ballast_open"]["strict_match"])
        self.assertEqual(summary["cases"]["ballast_open"]["pairs"]["device"], {"Match": 41, "Mismatch": 1})
        swap = summary["cases"]["enable_swap"]
        self.assertEqual(swap["circuit"], "Match")
        self.assertEqual(sorted(swap["pin_name_differences"]), [["PROG_EN", "READ_EN"], ["READ_EN", "PROG_EN"]])
        self.assertFalse(swap["strict_match"])

    def test_cross_reference_databases_are_kept(self):
        for case in NATIVE_CELLS:
            path = LEGS / "native" / case / f"{case}.lvsdb.gz"
            with gzip.open(path, "rb") as stream:
                self.assertEqual(stream.read(15), b"#%lvsdb-klayout")
            self.assertTrue((LEGS / "native" / case / "reference.cdl").is_file())
        cdl = (LEGS / "native" / "demo_legs" / "reference.cdl").read_text().splitlines()
        self.assertEqual(cdl[0], ".subckt demo_legs PROG_EN READ_EN VDD VSS BLG_I VPP VCLAMP IREF RDATA")
        self.assertEqual(len(cdl), 44)
        self.assertTrue(all(line[0] in "MR." for line in cdl[1:-1]))
        ballast, = [line for line in cdl if line.startswith("R")]
        self.assertEqual(ballast, "RRB_PG BLG_I PG_RB_TOP VSS ppolyf_u_2k_6p0 W=2u L=7.5u R=7500 A=15 P=19")
        # only the interface nets are shared between the legs
        self.assertIn("MIL_MN1_PG PG_IL_PENB PROG_EN VSS VSS nfet_03v3 L=0.28u W=1u", cdl)
        self.assertIn("MIL_MN1_RD RD_IL_PENB PROG_EN VSS VSS nfet_03v3 L=0.28u W=1u", cdl)
        self.assertIn("MMSW_PG PG_RB_TOP PG_PG VPP VPP pfet_06v0 L=0.7u W=20u", cdl)


class Extraction(unittest.TestCase):
    def test_report_binds_the_committed_layout_and_biases_every_body(self):
        report = read("pex/pex_report.json")
        self.assertEqual(report["status"], "not_checked")
        self.assertEqual(report["measurement"]["mode"], "extract-only")
        self.assertEqual(report["extraction"]["device_count"], 50)
        self.assertEqual(report["extraction"]["net_count"], 29)
        self.assertEqual(report["body_bias"]["status"], "biased")
        self.assertEqual(report["body_bias"]["unbiased_device_count"], 0)
        self.assertEqual(report["provenance"]["input"]["content_hash"],
                         "sha256:" + sha256((LEGS / "demo_legs.gds").read_bytes()).hexdigest())
        self.assertEqual(report["extraction"]["netlist_sha256"],
                         sha256((LEGS / "pex" / "extracted.spice").read_bytes()).hexdigest())
        self.assertEqual(report["provenance"]["deck"]["options"]["poly_res"], "2k")

    def test_extracted_deck_has_its_parasitics(self):
        text = (LEGS / "pex" / "extracted.spice").read_text()
        self.assertTrue(text.startswith("* extracted by klt extract --deck gf180mcu\n"))
        self.assertIn(".SUBCKT demo_legs BLG_I IREF PROG_EN RDATA READ_EN VCLAMP VDD VPP VSS", text)
        cards = [line for line in text.splitlines() if line.startswith("X$")]
        self.assertEqual(len(cards), 50)
        self.assertEqual(sum(line.startswith("R") for line in text.splitlines()), 200)
        self.assertEqual(sum(line.startswith("C") for line in text.splitlines()), 284)
        self.assertEqual(sum(" ppolyf_u_2k " in line for line in cards), 1)
        self.assertEqual(sum("nfet_06v0" in line for line in cards), 7)
        self.assertEqual(sum("pfet_06v0" in line for line in cards), 7)


class PostLayoutDeck(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.DL = load_module(SIM / "run_experiment.py", "demo_legs_post_layout_lib")
        # every program-bench deck, rendered (no SPICE run) against a stub PDK
        cls.PROG_DECKS = {}
        with tempfile.TemporaryDirectory() as td:
            design = Path(td) / "design.ngspice"
            design.write_text(".option temp=27\n")
            pdk = types.SimpleNamespace(variant="gf180mcuD", design_ngspice=design, revision="test-revision-0000")
            for bench, variants in cls.DL.VARIANTS.items():
                for variant in variants:
                    if bench.startswith("prog"):
                        body_dir = Path(td) / f"{bench}.{variant}"
                        body_dir.mkdir()
                        cls.PROG_DECKS[bench, variant] = cls.DL.build(bench, variant, pdk, body_dir, "/opt/pdk/gf180mcuD")

    def test_anonymous_nets_resolve_by_device_identity(self):
        text, nodes = self.DL.extracted_text()
        devices = self.DL.cards(text)
        self.assertEqual(len(devices), 50)
        for key in self.DL.NAMED:
            self.assertEqual(nodes[key], "N_" + key)
            self.assertNotRegex(text, r"\\\$" + {"RB_TOP": "16", "PG": "12", "PGB": "15", "PON": "9",
                                                "PONB": "7", "CS": "25", "RON": "22", "PIN": "27",
                                                "SENSE": "28"}[key] + r"(?!\d)")
        self.assertEqual(text.count(" ppolyf_u_2k_6p0 "), 1)
        self.assertEqual(self.DL.cards(text)[0]["model"], "nfet_03v3")
        # the star resistors the leg currents are read across
        self.assertEqual(nodes["PROG_CURRENT"][0], "BLG_I__t0")
        self.assertEqual(nodes["READ_CURRENT"][0], "BLG_I__t1")
        self.assertAlmostEqual(nodes["PROG_CURRENT"][1], 40.67, delta=0.05)
        self.assertAlmostEqual(nodes["READ_CURRENT"][1], 9.70, delta=0.05)

    def test_demo_bias_and_study_pulse_are_the_recorded_ones(self):
        self.assertEqual(self.DL.VPP_DEMO, 6.0)
        self.assertEqual([round(v, 4) for v in self.DL.VDD_POINTS], [2.97, 3.3, 3.63])
        self.assertEqual(self.DL.TEMPS, (-40, 27, 125))
        self.assertEqual((self.DL.T1, self.DL.TR, self.DL.TW), (1e-6, 100e-9, 10e-6))
        self.assertEqual(self.DL.RATING_V, 6.0)
        self.assertEqual(self.DL.I_TARGET_MAX_ASSUMED, 1e-3)
        self.assertEqual(self.DL.R_PROG_ASSUMED, {"p10k": 1e4, "p100k": 1e5})
        self.assertEqual(self.DL.ADDRESSES, {"prog_a11_vdd": (1, 1), "prog_a11_ride": (1, 1), "prog_a10_ride": (1, 0)})
        self.assertEqual(self.DL.BATCH_OPTS["capacity_wait_s"], 1800)
        self.assertGreaterEqual(self.DL.BATCH_OPTS["capacity_wait_s"], 600)

    def test_request_spans_45_corners_on_the_batch_backend(self):
        request = self.DL.make_request("prog_a11_ride", [{"name": "x", "spice": ".meas tran x MAX v(x)", "unit": "V"}], 45)
        self.assertEqual(request["backend"], "batch")
        self.assertEqual(len(request["corners"]["process"]), 5)
        self.assertEqual(len(request["corners"]["temperature_c"]), 3)
        self.assertEqual(len(request["corners"]["supply_v"]["VDD"]), 3)
        self.assertEqual(len(request["corners"]["supply_v"]["VCLAMP"]), 3)
        self.assertEqual(request["analysis"], {"kind": "tran", "args": "1.000000e-08 2.000000e-05 uic"})
        self.assertEqual(request["remote"], {"hosts": 5})
        self.assertEqual(self.DL.make_request("read", [], 45)["analysis"], {"kind": "op", "args": ""})

    def test_leg_current_is_read_across_the_terminal_resistor(self):
        expr = self.DL.current("xmleg", "mblg", ("blg_i__t0", 40.6698))
        self.assertEqual(expr, "(v(xmleg.blg_i__t0)-v(mblg))/40.6698")
        self.assertEqual(self.DL.hub("BLG_I__t3"), "BLG_I")
        self.assertEqual(self.DL.hub("\\$16__t2"), "$16")

    def test_selected_cell_current_is_read_through_its_own_bit_line_ammeter(self):
        """Every program-bench variant puts a 0 V source between the selected
        column's BL node and the selected cell's own BL pin, with nothing else on
        that branch; isel_* read it and ipg_mid/ird_mid read the leg currents."""
        self.assertEqual(set(self.PROG_DECKS), {("prog_a11_vdd", "b1m"), ("prog_a11_ride", "st"),
                                               ("prog_a11_ride", "b1m"), ("prog_a10_ride", "st"),
                                               ("prog_a10_ride", "b1m")})
        _, nodes = self.DL.extracted_text()
        at = f" AT={self.DL.CB.fmt(self.DL.TMID)}"
        for (bench, variant), (body, meas) in self.PROG_DECKS.items():
            with self.subTest(bench=bench, variant=variant):
                r, c = self.DL.ADDRESSES[bench]
                lines = body.splitlines()
                cards = [line.split() for line in lines if line and line[0] not in "*."]
                by_name = {words[0]: words for words in cards}
                # column BL node mbl<c> -> ammeter -> mblc -> the selected cell's BL pin
                self.assertEqual([w for w in cards if w[0].upper() == "VMAMC"],
                                 [["VMAMC", f"mbl{c}", "mblc", "DC", "0"]])
                self.assertEqual(by_name[f"XMPC{c}"][1:], ["mblg", f"mcg{c}", f"mbl{c}", "0", "pg_n06"])
                self.assertEqual(by_name[f"XMC{r}{c}"][1:5], ["mblc", f"mwl{r}", f"mpl{r}", "0"])
                # nothing but the selected cell hangs off the ammeter's cell side
                self.assertEqual(sorted(w[0] for w in cards if "mblc" in w[1:]), sorted(["VMAMC", f"XMC{r}{c}"]))
                for rr in range(3):
                    if rr != r:
                        self.assertEqual(by_name[f"XMC{rr}{c}"][1], f"mbl{c}")
                spice = {m["name"]: m["spice"] for m in meas}
                units = {m["name"]: m["unit"] for m in meas}
                currents = ("isel_mx", "isel_mn", "isel_mid", "ipg_mid", "ird_mid")
                self.assertEqual([units[n] for n in currents], ["A"] * 5)
                self.assertEqual([spice[n] for n in ("isel_mx", "isel_mn", "isel_mid")],
                                 [".meas tran isel_mx MAX i(vmamc)", ".meas tran isel_mn MIN i(vmamc)",
                                  ".meas tran isel_mid FIND i(vmamc)" + at])
                self.assertEqual([spice[n] for n in ("ipg_mid", "ird_mid")],
                                 [".meas tran ipg_mid FIND v(ipg)" + at, ".meas tran ird_mid FIND v(ird)" + at])
                self.assertIn(f"BIPG ipg 0 V = '{self.DL.current('xmleg', 'mblg', nodes['PROG_CURRENT'])}'", lines)
                self.assertIn(f"BIRD ird 0 V = '{self.DL.current('xmleg', 'mblg', nodes['READ_CURRENT'])}'", lines)


if __name__ == "__main__":
    unittest.main()
