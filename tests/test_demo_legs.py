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
from unittest import mock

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
        self.assertEqual(GEN.leaf_of("pfet_06v0", 0.7, 20.0, GEN.MOS)[1], 5)
        self.assertEqual(GEN.leaf_of("nfet_06v0", 0.7, 10.0, GEN.MOS)[1], 5)
        for model, length, width in (("nfet_03v3", 0.28, 1.0), ("pfet_03v3", 1.0, 4.0), ("nfet_06v0", 0.7, 2.0)):
            self.assertEqual(GEN.leaf_of(model, length, width, GEN.MOS)[1], 1)
        with self.assertRaises(ValueError):
            GEN.leaf_of("nfet_03v3", 0.28, 99.0, GEN.MOS)

    def test_reference_cards_state_the_drawn_size(self):
        self.assertEqual(GEN.reference_line("MSW", ["RB_TOP", "PG", "VPP", "VPP"], "pfet_06v0", 0.7, 20.0, 5),
                         "XMSW RB_TOP PG VPP VPP pfet_06v0 L=0.7u W=20u nf=5 m=1")
        self.assertEqual(GEN.reference_line("RB", ["BL", "RB_TOP", "VSS"], "ppolyf_u_2k_6p0", 7.5, 2.0),
                         "XRB BL RB_TOP VSS ppolyf_u_2k_6p0 r_width=2u r_length=7.5u m=1")

    def test_committed_references_carry_the_folded_fingers_and_interface(self):
        program = (LEGS / "program_leg" / "reference.spice").read_text().splitlines()
        self.assertEqual(program[0], ".subckt program_leg PROG_EN READ_EN VDD VSS BL VPP RB_TOP")
        self.assertEqual(program[-1], ".ends")
        self.assertEqual(sum(line.endswith("nf=5 m=1") for line in program), 1)
        self.assertEqual(len(program), 22)
        top = (LEGS / "reference.spice").read_text().splitlines()
        self.assertIn(".subckt demo_legs PROG_EN READ_EN VDD VSS BLG_I VPP VCLAMP IREF RDATA RB_TOP", top)
        self.assertIn("XPG PROG_EN READ_EN VDD VSS BLG_I VPP RB_TOP program_leg", top)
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
            directory = LEGS if name == "demo_legs" else LEGS / name
            digest = sha256((directory / f"{name}.gds").read_bytes()).hexdigest()
            self.assertEqual(case["source_gds_sha256"], digest, name)
            drc = json.loads((directory / "drc_native_report.json").read_text())
            self.assertEqual(drc["provenance"]["input"]["content_hash"], "sha256:" + digest, name)
            self.assertEqual(case["source_reference_sha256"],
                             sha256((directory / "reference.spice").read_bytes()).hexdigest(), name)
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
        self.assertEqual(cdl[0], ".subckt demo_legs PROG_EN READ_EN VDD VSS BLG_I VPP VCLAMP IREF RDATA RB_TOP")
        self.assertEqual(len(cdl), 44)
        self.assertTrue(all(line[0] in "MR." for line in cdl[1:-1]))
        ballast, = [line for line in cdl if line.startswith("R")]
        self.assertEqual(ballast, "RRB_PG BLG_I RB_TOP VSS ppolyf_u_2k_6p0 W=2u L=7.5u R=7500 A=15 P=19")
        # only the interface nets are shared between the legs
        self.assertIn("MIL_MN1_PG PG_IL_PENB PROG_EN VSS VSS nfet_03v3 L=0.28u W=1u", cdl)
        self.assertIn("MIL_MN1_RD RD_IL_PENB PROG_EN VSS VSS nfet_03v3 L=0.28u W=1u", cdl)
        self.assertIn("MMSW_PG RB_TOP PG_PG VPP VPP pfet_06v0 L=0.7u W=20u", cdl)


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
        self.assertIn(".SUBCKT demo_legs BLG_I IREF PROG_EN RB_TOP RDATA READ_EN VCLAMP VDD VPP VSS", text)
        cards = [line for line in text.splitlines() if line.startswith("X$")]
        self.assertEqual(len(cards), 50)
        self.assertEqual(sum(line.startswith("R") for line in text.splitlines()), 200)
        self.assertEqual(sum(line.startswith("C") for line in text.splitlines()), 284)
        self.assertEqual(sum(" ppolyf_u_2k " in line for line in cards), 1)
        self.assertEqual(sum("nfet_06v0" in line for line in cards), 7)
        self.assertEqual(sum("pfet_06v0" in line for line in cards), 7)


class PostLayoutDeck(unittest.TestCase):
    """The decks drive the routed demo_analog assembly's extraction (layout/demo_analog), not the
    standalone legs': every device comes from that extraction, and the deck copy only renames,
    re-binds, instruments and exposes."""

    @classmethod
    def setUpClass(cls):
        cls.DL = load_module(SIM / "run_experiment.py", "demo_legs_post_layout_lib")
        # every program-bench deck, rendered (no SPICE run) against a stub PDK
        cls.PROG_DECKS = {}
        with tempfile.TemporaryDirectory() as td:
            design = Path(td) / "design.ngspice"
            design.write_text(".option temp=27\n")
            pdk = types.SimpleNamespace(variant="gf180mcuD", variant_dir=Path(td), design_ngspice=design)
            for bench, variants in cls.DL.M.VARIANTS.items():
                for variant in variants:
                    if bench.startswith("prog"):
                        body_dir = Path(td) / f"{bench}.{variant}"
                        body_dir.mkdir()
                        files = cls.DL.DECKS.deck_files(bench, variant, pdk, body_dir)
                        cls.PROG_DECKS[bench, variant] = files["body.spice"], json.loads(files["request.json"])["measurements"]

    def test_the_decks_read_the_assembly_extraction(self):
        self.assertEqual(self.DL.M.EXTRACTED, ROOT / "layout/demo_analog/pex/extracted.spice")
        self.assertEqual(self.DL.M.GDS, ROOT / "layout/demo_analog/demo_analog.gds")
        self.assertEqual(self.DL.M.CAP_VALUE, {"Gmin": 1.232e-15, "G2x": 2.464e-15})
        self.assertAlmostEqual(self.DL.M.V_BD_ASSUMED, 8.0)
        self.assertEqual(self.DL.M.ADDRESSES, {"prog_a11_vdd": (1, 1), "prog_a11_ride": (1, 1), "prog_a10_ride": (1, 0),
                                             "read": (1, 1), "excl": (1, 1)})

    def test_anonymous_nets_resolve_by_device_identity_and_position(self):
        text, nodes = self.DL.M.extracted_text((1, 1))
        self.assertEqual(len(self.DL.M.cards(self.DL.M.EXTRACTED.read_text())), 110)
        self.assertEqual(sum(line.startswith("X$") for line in text.splitlines()), 110)
        self.assertNotIn("\\$", text)
        self.assertEqual(text.count(" ppolyf_u_2k_6p0 "), 1)
        for key in self.DL.M.NAMED:
            self.assertEqual(nodes[key], "N_" + key)
        self.assertEqual(sorted(nodes["PORTS"]), ["BLG_I", "CSEL_0", "CSEL_1", "CSEL_2", "IREF", "PROG_EN", "RDATA", "READ_EN",
                                                  "RSEL_0", "RSEL_1", "RSEL_2", "VCLAMP", "VDD", "VDDH_I", "VDDL", "VPP", "VSS"])
        sites = nodes["CELLS"]
        self.assertEqual(len(sites), 9)
        for (r, c), site in sites.items():
            self.assertEqual(site["geom"], "Gmin" if (r + c) % 2 == 0 else "G2x")
            self.assertEqual(site["position_um"], [172.22 + 12 * c, 1.52 + 9 * r])
        # the nine extracted linear capacitors re-bound to the PDK model at the drawn width
        bound = [line for line in text.splitlines() if " cap_nmos_03v3 " in line]
        self.assertEqual(len(bound), 9)
        self.assertEqual(sum("c_width=1.0u" in line for line in bound), 5)
        self.assertEqual(sum("c_width=2.0u" in line for line in bound), 4)
        self.assertTrue(all("c_length=0.28u m=1" in line for line in bound))
        self.assertFalse(any(line.startswith("C$") for line in text.splitlines()))

    def test_the_selected_cell_gets_its_branch_ammeter_and_exposed_capacitor(self):
        text, nodes = self.DL.M.extracted_text((1, 1))
        sel = nodes["CELLS"][1, 1]
        self.assertEqual(sel["geom"], "Gmin")
        self.assertIn(f"R_8_t2 N_AMC N8 {nodes['AMMETER_OHMS']}", text)
        self.assertIn(f"VAMC N_AMC {sel['bl']} DC 0", text)
        self.assertEqual((sel["bl"], nodes["SEL_CN"], nodes["SEL_PL"]), ("N8__t2", "N_SEL_CN", "N_SEL_PL"))
        self.assertEqual(nodes["AMMETER"], "vamc")
        self.assertEqual(self.DL.DECKS.ammeter("xmda"), "i(v.xmda.vamc)")
        text10, nodes10 = self.DL.M.extracted_text((1, 0))
        self.assertEqual(nodes10["CELLS"][1, 0]["geom"], "G2x")
        self.assertIn(f"VAMC N_AMC {nodes10['CELLS'][1, 0]['bl']} DC 0", text10)
        self.assertNotIn("N_SEL_CN", nodes10["CELLS"][1, 1]["cap_cn"])
        with self.assertRaises(ValueError):            # a deck copy must find exactly one base-class ballast card
            self._wrong_extraction()

    def _wrong_extraction(self):
        with tempfile.TemporaryDirectory() as td:       # never the tracked extraction
            copy = Path(td) / "extracted.spice"
            copy.write_text(self.DL.M.EXTRACTED.read_text().replace(" ppolyf_u_2k ", " ppolyf_u_2k_6p0 "))
            return self.DL.M.extracted_text((1, 1), source=copy)

    def test_leg_currents_are_summed_over_their_star_branches(self):
        text, nodes = self.DL.M.extracted_text((1, 1))
        self.assertEqual(nodes["PROG_CURRENT"], [("BLG_I__t1", 18.8461867235)])
        self.assertEqual(len(nodes["READ_CURRENT"]), 5)              # one branch per read-switch finger
        self.assertEqual(sorted(t for t, _ in nodes["READ_CURRENT"]), [f"BLG_I__t{k}" for k in (2, 5, 6, 7, 8)])
        self.assertAlmostEqual(nodes["AMMETER_OHMS"], 30.2117, delta=1e-3)
        self.assertEqual(self.DL.DECKS.current("xmleg", "mblg", [("blg_i__t0", 40.6698)]), "(v(xmleg.blg_i__t0)-v(mblg))/40.6698")
        self.assertEqual(self.DL.DECKS.current("x", "b", [("t1", 1.0), ("t2", 2.0)]), "(v(x.t1)-v(b))/1+(v(x.t2)-v(b))/2")
        self.assertEqual(self.DL.M.hub("N3__t0"), "N3")

    def test_demo_bias_and_study_pulse_are_the_recorded_ones(self):
        self.assertEqual(self.DL.M.VPP_DEMO, 6.0)
        self.assertEqual([round(v, 4) for v in self.DL.M.VDD_POINTS], [2.97, 3.3, 3.63])
        self.assertEqual(self.DL.M.TEMPS, (-40, 27, 125))
        self.assertEqual((self.DL.M.T1, self.DL.M.TR, self.DL.M.TW), (1e-6, 100e-9, 10e-6))
        self.assertEqual(self.DL.M.RATING_V, 6.0)
        self.assertEqual(self.DL.M.RATING_33_V, 3.3)
        self.assertEqual(self.DL.M.I_TARGET_MAX_ASSUMED, 1e-3)
        self.assertEqual(self.DL.M.R_PROG_ASSUMED, {"p10k": 1e4, "p100k": 1e5})
        self.assertEqual(self.DL.M.BATCH_OPTS["capacity_wait_s"], 1800)
        self.assertGreaterEqual(self.DL.M.BATCH_OPTS["capacity_wait_s"], 600)

    def test_request_spans_45_corners_on_the_batch_backend(self):
        request = self.DL.DECKS.make_request("prog_a11_ride", [{"name": "x", "spice": ".meas tran x MAX v(x)", "unit": "V"}], 45)
        self.assertEqual(request["backend"], "batch")
        self.assertEqual(len(request["corners"]["process"]), 5)
        self.assertEqual(len(request["corners"]["temperature_c"]), 3)
        self.assertEqual(len(request["corners"]["supply_v"]["VDD"]), 3)
        self.assertEqual(len(request["corners"]["supply_v"]["VCLAMP"]), 3)
        self.assertEqual(request["analysis"], {"kind": "tran", "args": "1.000000e-08 2.000000e-05 uic"})
        self.assertEqual(request["remote"], {"hosts": 5})
        self.assertEqual(self.DL.DECKS.make_request("read", [], 45)["analysis"], {"kind": "op", "args": ""})

    def test_one_assembly_instance_per_copy_with_ideal_selects(self):
        ports = ["BLG_I", "CSEL_0", "CSEL_1", "CSEL_2", "IREF", "PROG_EN", "RDATA", "READ_EN", "RSEL_0", "RSEL_1", "RSEL_2",
                 "VCLAMP", "VDD", "VDDH_I", "VDDL", "VPP", "VSS"]
        card = self.DL.DECKS.analog("U", ports, "ublg")
        words = card.split()
        self.assertEqual((words[0], words[-1]), ("XUDA", "demo_analog"))
        mapping = dict(zip(ports, words[1:-1], strict=True))
        self.assertEqual(mapping["BLG_I"], "ublg")
        self.assertEqual((mapping["VDD"], mapping["VDDL"], mapping["VDDH_I"], mapping["VPP"], mapping["VSS"], mapping["VCLAMP"]),
                         ("vdd", "vddl", "vddh", "vpp", "0", "vclamp"))
        self.assertEqual((mapping["PROG_EN"], mapping["READ_EN"], mapping["RDATA"], mapping["IREF"]),
                         ("uprog_en", "uread_en", "urdata", "uiref"))
        with self.assertRaises(ValueError):
            self.DL.DECKS.analog("U", ports[:-1], "ublg")
        selects = self.DL.DECKS.selects("M", (1, 0))
        self.assertIn("EMRSEL1 mrsel1 0 vddl 0 1", selects)
        self.assertIn("EMCSEL0 mcsel0 0 vddl 0 1", selects)
        self.assertIn("VMCSEL1 mcsel1 0 DC 0", selects)
        self.assertEqual(sum(line.startswith("E") for line in selects), 2)
        self.assertEqual(len(selects), 6)
        self.assertIn("EVDDL vddl 0 vdd 0 1", self.DL.DECKS.shared_supplies())
        self.assertIn("BVDDH vddh 0 V = 'v(vdd) + v(vpp)*(af_edge((time-t1)/tr) - af_edge((time-t1-tr-tw)/tr))'", self.DL.DECKS.ride())
        self.assertEqual(self.DL.DECKS.enables("U", 0.0, 1.0), ["IUIREF 0 uiref DC 1.000000e-06", "EUREN uread_en 0 vdd 0 1.000000e+00",
                                                        "EUPEN uprog_en 0 vdd 0 0.000000e+00"])

    def test_leg_pairs_cover_the_6v_devices_and_the_33v_clamp(self):
        pairs = {"ds", "gs", "gd", "gb", "db", "sb"}
        groups = ("sw", "lsp1", "lsp2", "lsn1", "lsn2", "rsw", "cl")
        self.assertEqual(set(self.DL.M.LEG_PAIRS), {f"{group}_{pair}" for group in groups for pair in pairs})
        self.assertEqual(self.DL.M.CB.TERMINAL_PAIRS["ox"], ("cn", "pl", self.DL.M.CB.TERMINAL_PAIRS["ox"][2]))
        self.assertEqual(self.DL.M.CELL_PAIRS, ("ox",) + tuple(self.DL.M.CB.ACCESS_PAIRS))

    def test_analysis_reports_failures_and_keeps_the_ride_overstress_apart(self):
        base = {"isel_mx": 4e-6}
        for tag in ("sel", "nb0", "nb2"):
            for key in self.DL.M.CELL_PAIRS:
                base[f"{tag}_mx_{key}"] = 9.3 if key == "gb" else 6.2 if key in ("cj", "bj") else 2.0
                base[f"{tag}_mn_{key}"] = -0.1
        for key in self.DL.M.LEG_PAIRS:
            base[f"leg_mx_{key}_f0"] = {"lsp1_ds": 6.5, "cl_db": 3.49}.get(key, 1.0)
            base[f"leg_mn_{key}_f0"] = -0.1
        base.update({"nb0_vbl_mid": 2.1, "nb0_vcn_mid": 2.1, "nb2_vbl_mid": 2.1, "nb2_vcn_mid": 2.1})
        sites = self.DL.M.cells(self.DL.M.cards(self.DL.M.EXTRACTED.read_text()))
        table = {"c1": ({}, dict(base)), "c2": ({}, {**base, "isel_mx": 2e-3, "st_end": 1.0})}
        a = self.DL.M.analyze_prog(table, sites, (1, 1), "ride")
        self.assertEqual(a["n"], 2)
        self.assertEqual(a["compliance"], (2e-3, "c2"))
        self.assertEqual(a["nb"].keys(), {"(1, 0) G2x", "(1, 2) G2x"})
        text = " ".join(a["failures"])
        self.assertIn("compliance", text)
        self.assertIn("breakdown", text)
        self.assertIn("selected cj", text)
        self.assertNotIn("selected gb", text)                       # the ride convention's own overstress
        self.assertNotIn("wc", text)
        self.assertIn("lsp1_ds_f0 +6.500 V", text)
        self.assertIn("cl_db_f0 +3.490 V > 3.3 V", text)
        self.assertEqual(len(a["legs"]), 90)
        self.assertEqual(a["legs"]["lsp1_ds_f0"][0], 6.5)
        a_vdd = self.DL.M.analyze_prog({"c1": ({}, dict(base, st_end=None))}, sites, (1, 1), "vdd")
        self.assertIn("access rating: selected gb reaches 9.300 V", " ".join(a_vdd["failures"]))
        read = self.DL.M.analyze_read({"c1": ({"VDD": 3.3}, {"u_ird": 1e-12, "p10k_ird": 3e-5, "p100k_ird": 8e-6, "u_vrdata": 0.0,
                                                                 "p10k_vrdata": 3.3, "p100k_vrdata": 0.1}),
                                     "c2": ({"VDD": 3.3}, {"u_ird": 1e-12, "p10k_ird": 3e-5, "p100k_ird": 8e-6, "u_vrdata": 0.0,
                                                          "p10k_vrdata": 3.3, "p100k_vrdata": 3.3})})
        self.assertEqual([r["wrong"] for r in read["rows"]], [[], [], ["c1"]])
        self.assertIn("100 kohm (ASSUMED) decided wrong at 1/2", read["failures"][0])
        excl_row = {"p0r0_bl0_ipg": 1e-12, "p0r0_bl0_ird": 1e-14, "p0r0_bl6_ipg": 1e-15, "p0r0_bl6_ird": -1e-12,
                    "p1r0_bl0_ipg": 7e-4, "p1r0_bl0_ird": 1e-14, "p1r0_bl6_ipg": 0.0, "p1r0_bl6_ird": -1e-12,
                    "p0r1_bl0_ipg": 1e-12, "p0r1_bl0_ird": 4.7e-5, "p0r1_bl6_ipg": 1e-15, "p0r1_bl6_ird": -1e-12,
                    "p1r1_bl0_ipg": 6e-12, "p1r1_bl0_ird": 2e-14, "p1r1_bl6_ipg": 1e-15, "p1r1_bl6_ird": -1e-12}
        excl = self.DL.M.analyze_excl({"c1": ({}, excl_row), "c2": ({}, {**excl_row, "p1r1_bl0_ipg": 1e-3})})
        self.assertEqual([ok for _, ok in excl["rows"]], [True, False])
        self.assertEqual(excl["bad"], [("c2", "p1r1_bl0", "prog=1.000e-03 read=2.000e-14")])
        self.assertEqual(excl["on_min"]["program"], (7e-4, "`c1` p1r0_bl0"))
        self.assertEqual(excl["off_leak"], (1e-3, "`c2` p1r1_bl0 program leg"))
        # a disabled leg sinking current is as much a violation as one sourcing it
        sink = self.DL.M.analyze_excl({"c1": ({}, {**excl_row, "p1r1_bl6_ird": -1e-3})})
        self.assertEqual([ok for _, ok in sink["rows"]], [False])
        self.assertEqual(sink["bad"], [("c1", "p1r1_bl6", "prog=1.000e-15 read=-1.000e-03")])
        self.assertEqual(sink["off_leak"][0], 1e-3)

    def test_probes_sit_on_the_extracted_device_terminals(self):
        text, nodes = self.DL.M.extracted_text((1, 1))
        cards = {line.split()[0]: line.split() for line in text.splitlines() if line.startswith("X$")}
        terms = nodes["LEG_TERMS"]
        # Resolve D/S from the schematic drain on each finger. The bulk is
        # always card terminal four, including when D or S shares its hub.
        drain = {"sw": "N_RB_TOP", "rsw": "N_CS", "lsn1": "N_PG", "lsn2": "N_PGB",
                 "lsp1": "N_PG", "lsp2": "N_PGB", "cl": "N_PIN"}
        for role, devices in nodes["ROLES"].items():
            for suffix in ("ds", "gs", "gd", "db", "gb", "sb"):
                expected = []
                for device in devices:
                    d, g, s, b = cards[device["name"]][1:5]
                    if d.split("__")[0] != drain[role]:
                        d, s = s, d
                    self.assertEqual(d.split("__")[0], drain[role])
                    pins = {"d": d, "g": g, "s": s, "b": b}
                    expected.append(tuple(pins[t] for t in suffix))
                self.assertEqual(terms[f"{role}_{suffix}"], expected)
        # each shifter pull-up's drain-source pair is its own drain (PG / PGB) to the VPP source terminal, not PG to PGB
        for key, drain in (("lsp1_ds", "N_PG__"), ("lsp2_ds", "N_PGB__")):
            (a, b), = terms[key]
            self.assertTrue(a.startswith(drain) and b.startswith("VPP__"), (key, a, b))
        (a, b), = terms["cl_gs"]            # the clamp's gate to its source CS, never to ground
        self.assertTrue(a.startswith("VCLAMP__") and b.startswith("N_CS__"), (a, b))
        # every terminal pair belongs to one card, and no probe uses a hub name
        for key, pairs in terms.items():
            for a, b in pairs:
                self.assertIn("__t", a)
                self.assertIn("__t", b)
                self.assertNotEqual(a, b)
                self.assertTrue(any(a in w and b in w for w in cards.values()), (key, a, b))
        sel = nodes["SELECTED_CELL"]
        access, = [w for w in cards.values() if w[1] == sel["bl"]]
        self.assertEqual((access[3], access[4]), (sel["cn"], sel["vb"]))
        self.assertNotEqual(sel["cap_cn"], sel["cn"])
        body, meas = self.PROG_DECKS["prog_a11_ride", "b1m"]
        lines = body.splitlines()
        self.assertIn("BDsel_ox dsel_ox 0 V = 'v(xmda.n_sel_cn)-v(xmda.n_sel_pl)'", lines)
        self.assertIn(f"BDsel_cj dsel_cj 0 V = 'v(xmda.{sel['cn'].lower()})-v(xmda.{sel['vb'].lower()})'", lines)
        self.assertIn(f"BDsel_gb dsel_gb 0 V = 'v(xmda.{sel['wl'].lower()})-v(xmda.{sel['vb'].lower()})'", lines)
        self.assertFalse([l for l in lines if l.startswith("BD") and "v(0)" in l])
        for key, pairs in terms.items():
            for i, (a, b) in enumerate(pairs):
                self.assertIn(f"BDL_{key}_f{i} dl_{key}_f{i} 0 V = 'v(xmda.{a.lower()})-v(xmda.{b.lower()})'", lines)

    def test_record_inputs_are_verified_and_committed_evidence_is_kept(self):
        # Both an unverified partial and a historical committed record are refused
        # before deck generation, storage or deletion.
        self.assertEqual(self.DL.run(None, None, "20261201-015920-be2fefb", []), 2)
        self.assertEqual(self.DL.run(None, None, "00000000-000000-nothing", []), 2)
        self.assertEqual(self.DL.render_only(None, "00000000-000000-nothing", None), 2)
        self.assertTrue(self.DL.tracked("sim/demo-legs-post-layout/run_experiment.py"))
        self.assertFalse(self.DL.tracked("sim/demo-legs-post-layout/no-such-file"))

    def test_resume_binds_the_generated_deck_request_models_and_saved_report(self):
        dl = self.DL
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            model = root / "libs.tech/ngspice/sm141064.ngspice"
            model.parent.mkdir(parents=True)
            include = model.parent / "nested.spice"
            model.write_text(".lib 'nested.spice' typical\n")
            include.write_text("* device model\n")
            design = root / "design.ngspice"
            design.write_text(".option temp=27\n")
            pdk = types.SimpleNamespace(variant_dir=root, revision="pinned",
                                        variant="gf180mcuD", design_ngspice=design)
            def inputs():
                decks = dl.deck_plan(pdk, "run")
                return decks, dl.input_fingerprint(pdk, decks)

            decks, original = inputs()
            (root / "inputs.json").write_text(json.dumps(original))
            bench = root / "read"
            bench.mkdir()
            for name, content in decks["read"].items():
                (bench / name).write_text(content)
            report = bench / "report.json"
            report.write_text('{"status":"pass"}')
            receipt = dl.report_receipt(original, "read", report)
            (bench / "report-inputs.json").write_text(json.dumps(receipt))
            self.assertIsNone(dl.check_inputs(root, inputs()[1]))
            for setting, value in (("VPP_DEMO", 4), ("TEMPS", (27,))):
                with mock.patch.object(dl.M, setting, value):
                    self.assertIsNotNone(dl.check_inputs(root, inputs()[1]))
            include.write_text("* changed model under same revision\n")
            self.assertIsNotNone(dl.check_inputs(root, inputs()[1]))
            for filename in decks["read"]:
                path = bench / filename
                path.write_text("changed")
                self.assertIn(filename, dl.check_inputs(root, original))
                path.write_text(decks["read"][filename])
            report.write_text('{"status":"pass_partial"}')
            self.assertIn("receipt", dl.check_inputs(root, original))

    def test_failed_decks_render_counts_and_diagnostics_without_electrical_conclusions(self):
        dl = self.DL
        error = {"corner_id": "ff", "status": "error",
                 "diagnostics": [{"code": "engine_aborted", "message": "no transient solution"}]}
        report = {"corner_count": 45, "passed": 0, "failed": 0, "errored": 45,
                  "inconclusive": 0, "corners": [error]}
        results = {name: {"status": "error", "report": report} for name in dl.M.expected_decks()}
        text = dl.RENDER.render("failed", results, None)
        for fragment in ("passed 0, failed 0, errored 45", "No measurements from passing corners",
                         "`engine_aborted` at `ff`", "no transient solution"):
            self.assertEqual(text.count(fragment), 7)
        self.assertNotIn("Failures against the limits", text)

    def test_failed_rerender_keeps_uncommitted_summary_and_never_publishes(self):
        dl = self.DL
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            exp = root / "sim" / "demo"
            run = exp / "corners" / "interrupted"
            run.mkdir(parents=True)
            (run / "inputs.json").write_text('{"decks": {}}')
            record = exp / "records" / "interrupted.md"
            record.parent.mkdir()
            record.write_text("previous summary")
            pdk = types.SimpleNamespace(variant_dir=root)
            with (mock.patch.object(dl, "REPO_ROOT", root), mock.patch.object(dl, "THIS_DIR", exp),
                  mock.patch.object(dl, "deck_plan", return_value={}),
                  mock.patch.object(dl, "input_fingerprint", return_value={"decks": {}}),
                  mock.patch.object(dl.RENDER, "render", side_effect=ValueError("bad report")),
                  mock.patch.object(dl.ES, "publish_for_runner") as publish, mock.patch.dict(dl.os.environ)):
                with self.assertRaisesRegex(ValueError, "bad report"):
                    dl.run(pdk, None, "interrupted", [])
                publish.assert_not_called()
            self.assertEqual(record.read_text(), "previous summary")

    def test_outcome_states_the_coverage_it_has(self):
        report = {"status": "pass_partial", "corner_count": 45, "passed": 40, "failed": 0, "errored": 5, "inconclusive": 0, "corners": []}
        pex = json.loads((ROOT / "layout/demo_analog/pex/pex_report.json").read_text())
        self.assertTrue(pex)
        text = self.DL.RENDER.render("rid", {"excl": {"status": "pass_partial", "remote": None, "error": None, "report": report}}, None,
                              expected=["excl", "read"])
        self.assertNotIn("Every bench passed", text)
        self.assertIn("corners passed 40 of 45 requested", text)
        self.assertIn("Not run in this record: `read`", text)
        self.assertIn("Partial coverage (`pass_partial`): `excl`", text)

    def test_selected_cell_current_is_read_through_its_own_bit_line_ammeter(self):
        """Every program-bench variant splits the selected cell's bit-line star resistor around a
        0 V source inside the extracted subcircuit, + toward the column net, with nothing else on
        that branch; isel_* read it and ipg_mid/ird_mid read the leg currents."""
        self.assertEqual(set(self.PROG_DECKS), {("prog_a11_vdd", "b1m"), ("prog_a11_ride", "st"),
                                               ("prog_a11_ride", "b1m"), ("prog_a10_ride", "st"),
                                               ("prog_a10_ride", "b1m")})
        at = f" AT={self.DL.M.CB.fmt(self.DL.M.TMID)}"
        for (bench, variant), (body, meas) in self.PROG_DECKS.items():
            with self.subTest(bench=bench, variant=variant):
                r, c = self.DL.M.ADDRESSES[bench]
                _, nodes = self.DL.M.extracted_text((r, c))
                sel = nodes["CELLS"][r, c]
                lines = body.splitlines()
                deck = self.DL.M.extracted_text((r, c))[0]
                cards = [line.split() for line in deck.splitlines() if line and line[0] not in "*.+"]
                # the column net's hub -> star resistor -> N_AMC -> ammeter -> the selected cell's BL terminal
                self.assertEqual([w for w in cards if w[0] == "VAMC"], [["VAMC", "N_AMC", sel["bl"], "DC", "0"]])
                resistor, = [w for w in cards if w[0].startswith("R") and "N_AMC" in w[1:]]
                self.assertEqual(resistor[:3], [f"R_{self.DL.M.hub(sel['bl'])[1:]}_t{sel['bl'].split('__t')[1]}", "N_AMC", self.DL.M.hub(sel["bl"])])
                self.assertEqual(resistor[3], f"{nodes['AMMETER_OHMS']}")
                self.assertEqual(sorted(w[0] for w in cards if "N_AMC" in w[1:]), sorted(["VAMC", resistor[0]]))
                # the selected cell's access device is the one card whose drain is that terminal
                access, = [w for w in cards if len(w) > 4 and w[1] == sel["bl"]]
                self.assertEqual((access[2], access[3], access[5]), (sel["wl"], sel["cn"], "nfet_06v0"))
                spice = {m["name"]: m["spice"] for m in meas}
                units = {m["name"]: m["unit"] for m in meas}
                currents = ("isel_mx", "isel_mn", "isel_mid", "ipg_mid", "ird_mid")
                self.assertEqual([units[n] for n in currents], ["A"] * 5)
                ammeter = self.DL.DECKS.ammeter("xmda")
                self.assertEqual([spice[n] for n in ("isel_mx", "isel_mn", "isel_mid")],
                                 [f".meas tran isel_mx MAX {ammeter}", f".meas tran isel_mn MIN {ammeter}",
                                  f".meas tran isel_mid FIND {ammeter}" + at])
                self.assertEqual([spice[n] for n in ("ipg_mid", "ird_mid")],
                                 [".meas tran ipg_mid FIND v(ipg)" + at, ".meas tran ird_mid FIND v(ird)" + at])
                self.assertIn(f"BIPG ipg 0 V = '{self.DL.DECKS.current('xmda', 'mblg', nodes['PROG_CURRENT'])}'", lines)
                self.assertIn(f"BIRD ird 0 V = '{self.DL.DECKS.current('xmda', 'mblg', nodes['READ_CURRENT'])}'", lines)
                self.assertIn("XMDA mblg mcsel0 mcsel1 mcsel2 miref mprog_en mrdata mread_en mrsel0 mrsel1 mrsel2 vclamp vdd vddh vddl vpp 0 demo_analog", lines)

if __name__ == "__main__":
    unittest.main()
