"""Tests for layout/native_deck.py, the shared helpers behind the scripts that
run the GF180 native decks and keep their evidence (issue #663).

layout/array_32x32/replay.py, both native_lvs.py runners and the guard-spacing
sweep scripts each carried a private copy of read_xref, scrub, digest, run and
the gzip-JSON pair until this module; the two native-LVS control sets judge
"match" through read_xref, and neither copy had a test. The verdict tests need
the real klayout.db wheel and skip without it, so `python3 -I -m unittest
discover -s tests` stays green on a host with only the standalone binary; the
empty stub tests/test_demo_legs.py leaves in sys.modules on such a host does
not count as the wheel. Issue #839: the demo_legs and test_path generators
each carried the SPICE subcircuit parser, the MOS leaf lookup, the seed loop
and the resistor terminals; they are native_deck's now, the leaf, seed and
terminal ones taking a block's device tables as arguments, and the tests here
state what each reads from them. Issue #844: the exchange of two pin labels
behind the three LVS controls is gds_helpers' ``swap_texts``; FaultStream
binds each control's fault stream to the digest its evidence records.
Issue #1018: the compact-macro array runner read every circuit pair with its
own copy of read_xref's loop; ``read_circuit_pairs`` is the one reader, and
read_xref its verdict on a flat run's single pair. Every committed archive is
flat, so ReadXref builds its two-pair database in the test: a two-cell layout
extracted and compared by the wheel alone.
Issue #1025: the bd_detect, test_path and demo_legs runners each checked a
case's verdict and wrote its record with a private copy of the same lines;
``run_native_case`` is the one copy. NativeCase states what it records and
that a verdict the case does not expect raises first, and RunnerReplay drives
each runner's own command line over its committed cross-reference databases.
Stdlib unittest; also runs under pytest.
"""
import contextlib
from hashlib import sha256
import gzip
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LAYOUT = ROOT / "layout"
ARRAY = LAYOUT / "array_32x32"
LEGS = LAYOUT / "demo_legs"
TEST_PATH = LAYOUT / "test_path"
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(LAYOUT))
import native_deck  # noqa: E402
from harness.modload import load_module  # noqa: E402
from def_faults import DEF_FAULTS  # noqa: E402

try:
    import klayout.db as db
except ImportError:
    db = None
KLAYOUT = getattr(db, "LayoutVsSchematic", None)
VERDICT = ("circuit", "pin_name_differences", "strict_match", "pairs", "layout_devices")
# One case's record in the order run_native_case writes it: the verdict, then its provenance.
RECORD = VERDICT + ("source_gds_sha256", "tested_gds_sha256", "source_reference_sha256", "tested_cdl_sha256",
                    "deck_sha256", "poly_res")
# Each flat runner's intact cases, then its controls: together, its case order.
RUNNERS = {"bd_detect": (("bd_detect",), ("riser_cut", "pin_swap")),
           "test_path": (("test_path",), ("lane_cut", "pin_swap")),
           "demo_legs": (("demo_legs", "program_leg", "read_leg"), ("ballast_open", "enable_swap"))}


def committed_verdict(archive):
    """read_xref on a committed cross-reference database, decompressed as the runners leave it."""
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / archive.name.removesuffix(".gz")
        path.write_bytes(gzip.decompress(archive.read_bytes()))
        return native_deck.read_xref(path)


def write_hierarchical_database(path):
    """Compare a ``top`` cell holding one ``leaf`` resistor cell with TOP and LEAF, and keep the database.

    ``top`` reaches the leaf's two contacts with Metal labelled IN and OUT; the
    schematic calls the second pin Q. Neither side is flattened, so the
    cross-reference holds a pair for the leaf and a pair for the top.
    """
    layout = db.Layout()
    layout.dbu = 0.001
    body, contact, metal = (layout.layer(number, 0) for number in (1, 2, 3))
    leaf, top = layout.create_cell("leaf"), layout.create_cell("top")
    leaf.shapes(body).insert(db.Box(0, 0, 10000, 1000))
    top.insert(db.CellInstArray(leaf.cell_index(), db.Trans()))
    for label, x in (("IN", -1000), ("OUT", 9500)):
        leaf.shapes(contact).insert(db.Box(x, 0, x + 1500, 1000))
        leaf.shapes(metal).insert(db.Box(x, 0, x + 1500, 1000))
        top.shapes(metal).insert(db.Box(x, 0, x + 1500, 2000))
        top.shapes(metal).insert(db.Text(label, db.Trans(x + 750, 1500)))
    lvs = db.LayoutVsSchematic(db.RecursiveShapeIterator(layout, top, []))
    res, cut, wire = (lvs.make_layer(index, name) for index, name in ((body, "R"), (contact, "C"), (metal, "M")))
    lvs.extract_devices(db.DeviceExtractorResistor("RES", 1000.0), {"R": res, "C": cut})
    lvs.connect(cut)
    lvs.connect(wire)
    lvs.connect(cut, wire)
    lvs.connect(wire, lvs.make_text_layer(metal, "labels"))
    lvs.extract_netlist()
    lvs.netlist().make_top_level_pins()

    reference = db.Netlist()
    reference.case_sensitive = False   # as the deck's SPICE reader leaves it: leaf pairs with LEAF
    resistor = db.DeviceClassResistor()
    resistor.name = "RES"
    reference.add(resistor)
    cell, block = db.Circuit(), db.Circuit()
    cell.name, block.name = "LEAF", "TOP"
    reference.add(cell)
    reference.add(block)
    device = cell.create_device(resistor, "R1")
    device.set_parameter("R", 10000.0)
    call = block.create_subcircuit(cell, "X1")
    for terminal, pin in (("A", "IN"), ("B", "Q")):
        inner, outer = cell.create_net(terminal), block.create_net(pin)
        cell.connect_pin(cell.create_pin(terminal), inner)
        device.connect_terminal(terminal, inner)
        block.connect_pin(block.create_pin(pin), outer)
        call.connect_pin(cell.pin_by_name(terminal), outer)
    lvs.reference = reference
    lvs.compare(db.NetlistComparer())
    lvs.write(str(path))


class Imports(unittest.TestCase):
    def test_module_imports_without_klayout(self):
        """replay.py, mechanism.py and sweep/check.py declare no KLayout dependency: only the
        cross-reference reader may import it."""
        code = ("import sys; sys.modules['klayout'] = sys.modules['klayout.db'] = None; "
                f"sys.path.insert(0, {str(LAYOUT)!r}); import native_deck")
        result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class KltHelpers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def test_lvs_rewrites_only_inputs_and_checks_the_callers_exit_policy(self):
        request = self.work / "template.json"
        template = {"layout": {"file": "old.gds", "top": "array"},
                    "reference": {"netlist": "old.spice"}, "options": {"flatten_layout": True}}
        request.write_text(json.dumps(template))
        gds, reference = self.work / "fault.gds", self.work / "ref.spice"
        command = ["klt", "lvs", self.work / "check.json", "--format", "json"]
        for expected in ((0,), (3,), (0, 3)):
            for code in (0, 3, 2):
                proc = subprocess.CompletedProcess(command, code, '{"status":"mismatch"}', "diagnostic")
                with self.subTest(expected=expected, code=code), mock.patch(
                        "native_deck.subprocess.run", return_value=proc) as invoke:
                    args = ("klt", request, gds, reference, self.work)
                    if code in expected:
                        self.assertEqual(native_deck.run_klt_lvs(*args, expected_exit=expected), {"status": "mismatch"})
                    else:
                        with self.assertRaisesRegex(ValueError, f"LVS exit {code}.*diagnostic"):
                            native_deck.run_klt_lvs(*args, expected_exit=expected)
                    invoke.assert_called_once_with(command, check=False, capture_output=True, text=True)
        self.assertEqual(json.loads(request.read_text()), template)
        self.assertEqual(json.loads((self.work / "check.json").read_text()), {
            **template, "layout": {"file": str(gds), "top": "array"}, "reference": {"netlist": str(reference)}})

    def test_mos_seed_params_preserve_finger_width_and_voltage_options(self):
        common = {"l_um": 0.7, "rows": 1, "cols": 1, "dummy": 0, "gate_contact": True, "add_guard_ring": True,
                  "ring_gap_side": "E", "ring_gap_um": 1.0, "ring_gap_offset_um": -0.7}
        self.assertEqual(native_deck.mos_seed_params("pfet_03v3", 0.7, 10),
                         dict(common, flavor="pfet", w_um=10))
        self.assertEqual(native_deck.mos_seed_params("nfet_06v0", 0.7, 10, fingers=5),
                         dict(common, flavor="nfet", w_um=2, fingers=5, voltage_flavor="medium_voltage"))
        self.assertEqual(native_deck.mos_seed_params("pfet_06v0", 0.7, 10, fingers=1),
                         dict(common, flavor="pfet", w_um=10, fingers=1, voltage_flavor="medium_voltage",
                              ring_padding_um=1.29))

    def test_seed_cli_defaults_user_and_writes_the_port_report(self):
        params = {"w": 2.5}
        report = '{"ports": []}'
        for env, user, options in (({}, "fallback", {}), ({"USER": "operator"}, "operator", {"pdk": "gf180mcuD"})):
            with (self.subTest(env=env), mock.patch.dict(os.environ, env, clear=True),
                  mock.patch("getpass.getuser", return_value="fallback"),
                  mock.patch("native_deck.subprocess.run",
                             return_value=subprocess.CompletedProcess([], 0, report, "")) as invoke):
                native_deck.run_klt_seed("klt", self.work, ["--pdk-pcell", "external"], params, "seed", **options)
                self.assertEqual(invoke.call_args.args[0],
                                 ["klt", "gen", "--pdk-pcell", "external", "--pdk", options.get("pdk", "gf180mcuA"),
                                  "--params", json.dumps(params), "--cell-name", "seed",
                                  "-o", str(self.work / "seed.gds"), "--format", "json"])
                self.assertEqual(invoke.call_args.kwargs["env"]["USER"], user)
                self.assertEqual((self.work / "seed.json").read_text(), report)

    def test_failed_seed_does_not_publish_a_port_report(self):
        proc = subprocess.CompletedProcess([], 1, "", "bad seed")
        with mock.patch("native_deck.subprocess.run", return_value=proc), self.assertRaisesRegex(RuntimeError, "bad seed"):
            native_deck.run_klt_seed("klt", self.work, ["mos_array"], {}, "failed")
        self.assertFalse((self.work / "failed.json").exists())

    def test_mos_terminals_match_port_names_and_apply_escape_offsets(self):
        ports = [{"name": name, "x_um": x, "y_um": 2 * x}
                 for x, name in enumerate(("U0_D", "TAP_W", "U0_G", "U0_S"))]
        (self.work / "fet.json").write_text(json.dumps({"ports": ports}))
        self.assertEqual(native_deck.mos_terminals(self.work, "fet", ["D", "G", "S", "B"]),
                         [("S", 3, 6, 2.7), ("D", 0, 0, 0.32), ("G", 2, 4, 2), ("B", 1, 2, 1 - 0.55)])

    def test_res_terminals_match_port_names_and_apply_escape_offsets(self):
        ports = [{"name": name, "x_um": x, "y_um": 2 * x}
                 for x, name in enumerate(("R0_B", "R0_A"))]
        (self.work / "res.json").write_text(json.dumps({"ports": ports}))
        # the resistor card's third node is its body, not a terminal
        self.assertEqual(native_deck.res_terminals(self.work, "res", ["A", "B", "VSS"]),
                         [("A", 1, 2, 1 - 0.30), ("B", 0, 0, 0.32)])

    def test_device_terminals_pick_the_resistor_or_the_mos_ports_by_leaf_name(self):
        names = ("R0_A", "R0_B", "U0_S", "U0_D", "U0_G", "TAP_W")
        ports = [{"name": name, "x_um": x, "y_um": 0} for x, name in enumerate(names)]
        for kind in ("res", "fet"):
            (self.work / f"{kind}.json").write_text(json.dumps({"ports": ports}))
        res = {"res": ("ppolyf_u_2k_6p0", 4.0, 2.0)}
        self.assertEqual(native_deck.device_terminals("res", self.work, ["A", "B", "VSS"], res),
                         [("A", 0, 0, 0 - 0.30), ("B", 1, 0, 1 + 0.32)])
        self.assertEqual(native_deck.device_terminals("fet", self.work, ["D", "G", "S", "B"], res),
                         [("S", 2, 0, 2 - 0.30), ("D", 3, 0, 3 + 0.32), ("G", 4, 0, 4), ("B", 5, 0, 5 - 0.55)])

    def test_leaf_of_reads_a_block_table_and_rejects_a_size_the_block_does_not_draw(self):
        mos = {"nfet_06v0_w10_l07": ("nfet_06v0", 0.7, 10.0, 5), "nfet_06v0_w2_l07": ("nfet_06v0", 0.7, 2.0, 1)}
        self.assertEqual(native_deck.leaf_of("nfet_06v0", 0.7, 10, mos), ("nfet_06v0_w10_l07", 5))
        self.assertEqual(native_deck.leaf_of("nfet_06v0", 0.7, 2, mos), ("nfet_06v0_w2_l07", 1))
        with self.assertRaisesRegex(ValueError, "No nfet_06v0 W=99 L=0.7 leaf"):
            native_deck.leaf_of("nfet_06v0", 0.7, 99, mos)

    def test_generate_devices_seeds_the_mos_table_then_the_resistor_table(self):
        mos, res = {"nfet_06v0_w10_l07": ("nfet_06v0", 0.7, 10.0, 5)}, {"res": ("ppolyf_u_2k_6p0", 4.0, 2.0)}
        proc = subprocess.CompletedProcess([], 0, "{}", "")
        with mock.patch("native_deck.subprocess.run", return_value=proc) as invoke:
            native_deck.generate_devices("klt", self.work, mos, res)
        seeds = []
        for call in invoke.call_args_list:
            command = call.args[0]
            # the MOS come from the caller's klt, the resistors from the pinned later release
            launcher = command[:command.index("gen")]
            self.assertEqual(launcher, list(native_deck.RES_KLT) if "res_array" in command else ["klt"])
            seeds.append((command[len(launcher) + 1], command[command.index("--cell-name") + 1],
                          json.loads(command[command.index("--params") + 1])))
        self.assertEqual(seeds, [
            ("mos_array", "nfet_06v0_w10_l07", native_deck.mos_seed_params("nfet_06v0", 0.7, 10.0, fingers=5)),
            ("res_array", "res", dict(length_um=4.0, width_um=2.0, spacing_um=0.5, num=1, dummy=0, rows=1,
                                      series=False, flavor="2k", snap=True))])
        self.assertEqual(sorted(path.name for path in self.work.iterdir()),
                         ["nfet_06v0_w10_l07.json", "res.json"])


class Subckt(unittest.TestCase):
    def test_subckt_reads_the_ports_the_defaults_and_the_calls_of_a_committed_card(self):
        ports, defaults, calls = native_deck.subckt("leg_interlock")
        self.assertEqual(ports, ["PROG_EN", "READ_EN", "VDD", "VSS", "PON", "RON"])
        self.assertEqual(defaults, {"lg": 0.28, "wn": 1.0, "wp": 2.0})
        self.assertEqual(len(calls), 12)
        self.assertEqual(calls[0][:8], ["XMN1", "PENB", "PROG_EN", "VSS", "VSS", "nfet_03v3", "L=lg", "W=wn"])

    def test_sizes_keeps_the_drawn_parameters_and_binds_a_named_one_to_the_default(self):
        fields = ("L=lg W=wn nf=1 ad='int((nf+1)/2) * wn/nf * 0.18u' "
                  "as='int((nf+2)/2) * wn/nf * 0.18u' m=1").split()
        self.assertEqual(native_deck.sizes(fields, {"lg": 0.28, "wn": 1.0}), {"L": 0.28, "W": 1.0})
        self.assertEqual(native_deck.sizes("r_width=rb_w r_length=7.5u m=1".split(), {"rb_w": 2.0}),
                         {"r_width": 2.0, "r_length": 7.5})

    def test_model_of_finds_the_primitive_whatever_the_terminal_count(self):
        self.assertEqual(native_deck.model_of("XMN5 PONB PON VSS VSS nfet_03v3 L=lg W=wn".split()),
                         ("nfet_03v3", ["PONB", "PON", "VSS", "VSS"], ["L=lg", "W=wn"]))
        self.assertEqual(native_deck.model_of("XRB BL RB_TOP VSS ppolyf_u_2k_6p0 r_width=rb_w".split()),
                         ("ppolyf_u_2k_6p0", ["BL", "RB_TOP", "VSS"], ["r_width=rb_w"]))
        self.assertEqual(native_deck.model_of("Xil PROG_EN READ_EN VDD VSS PON RON_nc leg_interlock m=1".split()),
                         ("leg_interlock", ["PROG_EN", "READ_EN", "VDD", "VSS", "PON", "RON_nc"], ["m=1"]))
        with self.assertRaisesRegex(ValueError, "No primitive in XMID"):
            native_deck.model_of("XMID A B mid m=1".split())

    def test_cdl_line_supports_1k_and_2k_poly_sheet_resistance_and_explicit_override(self):
        self.assertEqual(
            native_deck.cdl_line("XRB BL RB_TOP VSS ppolyf_u_2k_6p0 r_width=2u r_length=7.5u m=1"),
            "RRB BL RB_TOP VSS ppolyf_u_2k_6p0 W=2u L=7.5u R=7500 A=15 P=19",
        )
        self.assertEqual(
            native_deck.cdl_line("XRB BL RB_TOP VSS ppolyf_u_1k_6p0 r_width=2u r_length=15u m=1"),
            "RRB BL RB_TOP VSS ppolyf_u_1k_6p0 W=2u L=15u R=7500 A=30 P=34",
        )
        self.assertEqual(
            native_deck.cdl_line("XRB BL RB_TOP VSS ppolyf_u_1k_6p0 r_width=2u r_length=15u m=1", sheet=2000.0),
            "RRB BL RB_TOP VSS ppolyf_u_1k_6p0 W=2u L=15u R=15000 A=30 P=34",
        )


class NativeDeckLvs(unittest.TestCase):
    """The deck directory, invocation and summary the demo_legs and test_path runners share (issue #831)."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.work = self.temp / "work"
        self.work.mkdir()
        self.native = self.temp / "pdk" / "gf180mcuD/libs.tech/klayout/tech/lvs"

    def test_deck_dir_is_the_gf180mcuD_lvs_directory_under_the_pdk_root(self):
        for root in (self.temp / "pdk", str(self.temp / "pdk")):
            with self.subTest(root=root):
                self.assertEqual(native_deck.deck_dir(root), self.native.resolve())

    def test_deck_runs_flat_with_23_switches_in_order_and_logs_to_the_work_directory(self):
        """The committed strict_match records are the deck's answer to this command line: 50 tokens."""
        top, layout, cdl = "demo_legs", self.work / "demo_legs.gds", self.work / "reference.cdl"
        switches = ["thr=2", "run_mode=flat", "lvs_sub=gf180mcu_gnd", "verbose=false",
                    "spice_net_names=true", "spice_comments=false", "scale=false",
                    "schematic_simplify=false", "net_only=false", "top_lvl_pins=true",
                    "combine=true", "purge=true", "purge_nets=true",
                    "metal_top=11K", "mim_option=B", "metal_level=5LM", "mim_cap=2",
                    "poly_res=2k", f"topcell={top}", f"input={layout}", f"schematic={cdl}",
                    f"report={self.work / (top + '.lvsdb')}", f"target_netlist={self.work / (top + '.cir')}"]
        self.assertEqual(len(switches), 23)
        argv = ["/usr/bin/klayout", "-b", "-r", str(self.native / "gf180mcu.lvs")]
        for switch in switches:
            argv += ["-rd", switch]
        self.assertEqual(len(argv), 50)
        with mock.patch("native_deck.subprocess.run") as invoke:
            native_deck.run_native_lvs("/usr/bin/klayout", self.native, self.work, top, layout, cdl)
        invoke.assert_called_once()
        self.assertEqual(invoke.call_args.args[0], argv)
        self.assertEqual(invoke.call_args.kwargs["cwd"], self.work)
        self.assertEqual(invoke.call_args.kwargs["stdout"].name, str(self.work / "run.log"))
        self.assertEqual(invoke.call_args.kwargs["stderr"], subprocess.STDOUT)
        self.assertIs(invoke.call_args.kwargs["check"], True)
        self.assertTrue((self.work / "run.log").exists())

    def test_summary_records_the_toolchain_and_every_case(self):
        pdk = self.native.parents[3]
        pdk.mkdir(parents=True)
        (pdk / "SOURCES").write_text("# generated\nopen_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7 "
                                     "https://github.com/efabless/open_pdks\n")
        results = {"demo_legs": {"strict_match": True}, "ballast_open": {"strict_match": False}}
        summary = self.work / "native_results.json"
        version = subprocess.CompletedProcess([], 0, "KLayout 0.30.12\n", "")
        with mock.patch("native_deck.subprocess.run", return_value=version) as invoke:
            native_deck.write_summary(summary, results, self.native, "/usr/bin/klayout", "0.30.13")
            self.assertEqual(native_deck.cli_version("/usr/bin/klayout"), "0.30.12")
        invoke.assert_called_with(["/usr/bin/klayout", "-v"], capture_output=True, text=True)
        self.assertEqual(invoke.call_count, 2)
        self.assertEqual(native_deck.open_pdks_pin(self.native), "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7")
        self.assertEqual(summary.read_text(), json.dumps({
            "open_pdks": "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7", "klayout_cli": "0.30.12",
            "klayout_python": "0.30.13", "variant": "D", "poly_res": "2k", "cases": results},
            indent=1, sort_keys=True) + "\n")


class NativeCase(unittest.TestCase):
    """The check and record of one case the bd_detect, test_path and demo_legs runners share (issue #1025).

    The deck run and the database read are replaced, so these run without KLayout or a PDK.
    """
    CDL = ".subckt block A B\nMN1 A B A A nfet_03v3 L=0.28u W=1u\n.ends\n"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.native = self.temp / "lvs"
        self.native.mkdir()
        for name in ("block.gds", "fault.gds", "reference.spice", "lvs/gf180mcu.lvs"):
            (self.temp / name).write_text("the bytes of " + name)

    def run_case(self, case, tested, verdict, expected):
        """run_native_case on one case with the deck run and the database read replaced; what it printed is kept."""
        self.work = self.temp / case
        self.work.mkdir()
        self.printed = io.StringIO()
        with (mock.patch.object(native_deck, "run_native_lvs") as self.deck,
              mock.patch.object(native_deck, "read_xref", return_value=dict(verdict)) as self.read,
              contextlib.redirect_stdout(self.printed)):
            return native_deck.run_native_case(
                "/usr/bin/klayout", self.native, self.work, case, "block", source_gds=self.temp / "block.gds",
                tested_gds=self.temp / tested, source_reference=self.temp / "reference.spice", cdl=self.CDL,
                expected=expected)

    def test_a_case_is_recorded_as_its_verdict_then_five_digests_and_poly_res(self):
        """An intact block names one stream twice; a control's record fingerprints the stream and its fault copy."""
        def sha(name):
            return sha256((self.temp / name).read_bytes()).hexdigest()

        for case, tested, strict in (("block", "block.gds", True), ("cut", "fault.gds", False)):
            with self.subTest(case=case):
                verdict = {"circuit": "Match" if strict else "NoMatch", "pin_name_differences": [],
                           "strict_match": strict, "pairs": {"device": {"Match": 1}},
                           "layout_devices": {"nfet_03v3": 1}}
                result = self.run_case(case, tested, verdict, strict)
                self.deck.assert_called_once_with("/usr/bin/klayout", self.native, self.work, "block",
                                                  self.temp / tested, self.work / "reference.cdl")
                self.read.assert_called_once_with(self.work / "block.lvsdb")
                self.assertEqual((self.work / "reference.cdl").read_text(), self.CDL)
                self.assertEqual(list(result), list(RECORD))
                self.assertEqual(result, {
                    **verdict, "source_gds_sha256": sha("block.gds"), "tested_gds_sha256": sha(tested),
                    "source_reference_sha256": sha("reference.spice"),
                    "tested_cdl_sha256": sha256(self.CDL.encode()).hexdigest(),
                    "deck_sha256": sha("lvs/gf180mcu.lvs"), "poly_res": "2k"})
                self.assertEqual(result["source_gds_sha256"] == result["tested_gds_sha256"], strict)
                self.assertEqual((self.work / "result.json").read_text(), json.dumps(result, indent=2) + "\n")
                self.assertEqual(self.printed.getvalue(), f"{case} {json.dumps(result)}\n")

    def test_a_verdict_the_case_does_not_expect_raises_before_its_result_is_written_or_printed(self):
        """Both ways round: a control the deck matches, and an intact block whose pin names it does not."""
        for case, tested, strict in (("cut", "fault.gds", True), ("block", "block.gds", False)):
            with self.subTest(case=case):
                verdict = {"circuit": "Match", "pin_name_differences": [] if strict else [["A", "B"], ["B", "A"]],
                           "strict_match": strict, "pairs": {}, "layout_devices": {}}
                with self.assertRaises(ValueError) as raised:
                    self.run_case(case, tested, verdict, not strict)
                self.assertEqual(str(raised.exception),
                                 f"{case} expected strict match {not strict}, found {verdict}")
                self.deck.assert_called_once()
                self.read.assert_called_once()
                self.assertEqual([entry.name for entry in self.work.iterdir()], ["reference.cdl"])
                self.assertEqual(self.printed.getvalue(), "")


class Scrub(unittest.TestCase):
    def test_drops_the_host_pdk_root_from_deck_paths(self):
        for host in ("/home/someone/.ciel", "/opt/pdk", "/Users/someone/.volare"):
            with self.subTest(host=host):
                self.assertEqual(native_deck.scrub(f"{host}/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"),
                                 "gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc")

    def test_leaves_strings_without_a_pdk_component_alone(self):
        for value in ("/usr/bin/klayout", "layout/array_32x32/array_32x32.gds", "gf180mcuD/libs.tech/x.rb",
                      "/opt/gf180mcuD-scratch/cache", "/opt/pdk/gf180mcuD_backup/libs.tech/x.rb"):
            with self.subTest(value=value):
                self.assertEqual(native_deck.scrub(value), value)

    def test_walks_nested_lists_and_dicts_and_passes_other_values_through(self):
        scrubbed = {
            "provenance": {"deck": {"path": "gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc",
                                    "tree": {"files": ["gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/a.rb"]}},
                           "klt_version": "0.9.2"},
            "environment": {"klayout_binary": "/usr/bin/klayout"},
            "untouched": [7, None, True, 2.5],
        }
        report = json.loads(json.dumps(scrubbed).replace("gf180mcuD/", "/home/someone/.ciel/gf180mcuD/"))
        self.assertEqual(native_deck.scrub(report), scrubbed)
        self.assertIn("/home/someone", report["provenance"]["deck"]["path"])


def load_drc_script(relative):
    """One compact-layout DRC script. None of what is tested here uses KLayout, so it is stubbed."""
    path = LAYOUT / relative
    spec = importlib.util.spec_from_file_location(f"markers_{path.parent.name}", path)
    module = importlib.util.module_from_spec(spec)
    stub = types.ModuleType("klayout")
    stub.db = types.ModuleType("klayout.db")
    stub.db.__getattr__ = lambda name: mock.MagicMock()   # tile.py builds layer constants on import
    with mock.patch.dict(sys.modules, {"klayout": stub, "klayout.db": stub.db}), \
            mock.patch.object(sys, "path", list(sys.path)):
        spec.loader.exec_module(module)
    return module


class SplitMarkers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sweep = load_drc_script("compact_cell_pitch/sweep.py")
        cls.array = load_drc_script("compact_macro_array/drc.py")
        cls.periphery = load_drc_script("compact_macro_periphery/verify.py")

    def test_density_rules_win_over_the_cell_and_repeats_are_counted(self):
        markers = {("M1.4", "nfet_10v0_asym", "a"): 3, ("M1.4", "top", "a"): 2,
                   ("CO.4", "nfet_10v0_asym", "a"): 16, ("CO.4", "nfet_10v0_asym", "b"): 4,
                   ("M2.1", "top", "a"): 5, ("CO.4", "top", "a"): 1}
        die, drawn, pcell = native_deck.split_markers(markers, self.array.is_pcell)
        self.assertEqual(die, {"M1.4": 5})
        self.assertEqual(list(drawn.items()), [("CO.4 top", 1), ("M2.1 top", 5)])
        self.assertEqual(pcell, {"CO.4 nfet_10v0_asym": 20})
        self.assertEqual(native_deck.split_markers({}, self.array.is_pcell), ({}, {}, {}))

    def test_each_caller_keeps_its_own_cell_name_policy(self):
        cells = ("cell_candidate1:2", "nfet_10v0_asym:1", "nfet_10v0_asym$1", "other")
        expected = {self.sweep: ["nfet_10v0_asym$1", "nfet_10v0_asym:1", "other"],   # not a repo cell
                    self.array: ["nfet_10v0_asym:1"],                                # the named master
                    self.periphery: ["nfet_10v0_asym$1", "nfet_10v0_asym:1"]}        # the name prefix
        for script, pcells in expected.items():
            with self.subTest(script=script.__name__):
                _, drawn, pcell = native_deck.split_markers({("CO.4", c): 1 for c in cells}, script.is_pcell)
                self.assertEqual(list(pcell), [f"CO.4 {c}" for c in pcells])
                self.assertEqual(list(drawn), [f"CO.4 {c}" for c in cells if c not in pcells])

    def test_the_archived_reports_give_their_recorded_buckets(self):
        def load(relative):
            return json.loads((LAYOUT / relative).read_text())

        def replay(report, record, is_pcell, pcell_key):
            markers = self.array.read(report)["markers"]
            die, drawn, pcell = native_deck.split_markers(markers, is_pcell)
            self.assertEqual(die, record["die_level_rule_counts"])
            self.assertEqual(drawn, record["drawn_rule_counts"])
            self.assertEqual(pcell, record[pcell_key])
            self.assertEqual(sum(markers.values()), record["total_markers"])
            return pcell

        pitch = LAYOUT / "compact_cell_pitch"
        tiles = load("compact_cell_pitch/pitch-sweep.json")["tiles"]
        self.assertEqual(len(tiles), 40)
        for name, row in tiles.items():
            with self.subTest(candidate=name):
                replay(pitch / row["native_drc"]["report"]["file"], row["native_drc"],
                       self.sweep.is_pcell, "pcell_class_rule_counts")
        array = load("compact_macro_array/drc/drc.json")
        pcell = replay(LAYOUT / "compact_macro_array/drc/native.lyrdb.gz", array,
                       self.array.is_pcell, "pcell_class_rule_counts")
        self.assertEqual(array["access_device_placements"] * sum(pcell.values()),
                         array["pcell_class_markers_per_placement"])
        for directory in ("compact_macro_periphery/drc", "compact_macro_periphery/drc/interface",
                          "compact_macro/drc"):
            with self.subTest(report=directory):
                replay(LAYOUT / directory / "native.lyrdb.gz", load(f"{directory}/drc.json"),
                       self.periphery.is_pcell, "pcell_rule_counts")


class Records(unittest.TestCase):
    def test_digest_hashes_the_bytes_of_a_path_or_a_string(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "array.gds"
            path.write_bytes(b"native deck\n")
            self.assertEqual(native_deck.digest(path), sha256(b"native deck\n").hexdigest())
            self.assertEqual(native_deck.digest(str(path)), native_deck.digest(path))

    def test_gzip_json_pair_round_trips_a_record(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "native-drc.json.gz"
            native_deck.write_gzip_json(path, {"violations": [], "count": 0})
            self.assertEqual(gzip.decompress(path.read_bytes()), b'{"violations": [], "count": 0}')
            self.assertEqual(native_deck.load_gzip_json(path), {"violations": [], "count": 0})

    def test_run_returns_stdout_and_passes_kwargs_to_subprocess(self):
        self.assertEqual(native_deck.run([sys.executable, "-c", "print('out')"]), "out\n")
        env = dict(os.environ, NATIVE_DECK_PROBE="passed")
        self.assertEqual(native_deck.run([sys.executable, "-c", "import os; print(os.environ['NATIVE_DECK_PROBE'])"],
                                         env=env), "passed\n")

    def test_run_raises_with_the_tail_of_stderr_on_a_failed_exit(self):
        with self.assertRaises(RuntimeError) as caught:
            native_deck.run([sys.executable, "-c",
                             "import sys; sys.stderr.write('e' * 5000 + 'boom'); sys.exit(3)"])
        head, tail = str(caught.exception).split("\n", 1)
        self.assertEqual(head, f"{sys.executable} failed (3):")
        self.assertEqual(tail, "e" * 3996 + "boom")


class CdlLine(unittest.TestCase):
    def test_states_the_sheet_resistance_law_on_the_poly_resistor_card(self):
        for length, law in (("4u", "R=4000 A=8 P=12"), ("7.5u", "R=7500 A=15 P=19"),
                            ("10u", "R=10000 A=20 P=24"), ("100u", "R=100000 A=200 P=204")):
            with self.subTest(length=length):
                self.assertEqual(native_deck.cdl_line(f"XRB A VSS VSS ppolyf_u_2k_6p0 r_width=2u r_length={length} m=1"),
                                 f"RRB A VSS VSS ppolyf_u_2k_6p0 W=2u L={length} {law}")

    def test_merges_the_drawn_fingers_of_a_transistor_card(self):
        for fingers in ("1", "5"):
            with self.subTest(fingers=fingers):
                self.assertEqual(native_deck.cdl_line(f"XMSW RB_TOP PG VPP VPP pfet_06v0 L=0.7u W=20u nf={fingers} m=1"),
                                 "MMSW RB_TOP PG VPP VPP pfet_06v0 L=0.7u W=20u")

    def test_passes_deck_lines_that_are_not_instance_cards_through(self):
        for line in (".subckt read_leg PROG_EN READ_EN VCLAMP IREF VDD VSS BL SENSE RDATA", ".ends", ""):
            with self.subTest(line=line):
                self.assertEqual(native_deck.cdl_line(line), line)

    def test_rejects_a_transistor_card_without_the_finger_multiplicity_it_merges(self):
        for tail in ("nf=1 m=2", "m=1", "nf=1"):
            with self.subTest(tail=tail), self.assertRaisesRegex(ValueError, "Unrecognized transistor multiplicity"):
                native_deck.cdl_line(f"XM1 d g s b nfet_03v3 L=0.28u W=1u {tail}")

    def test_translates_the_committed_references_into_their_committed_cdl(self):
        """The test_path block and each leg compare against this translation line by line (issue #788)."""
        for spice, cdl in ((TEST_PATH / "reference.spice", TEST_PATH / "native/test_path/reference.cdl"),
                           (LEGS / "program_leg/reference.spice", LEGS / "native/program_leg/reference.cdl"),
                           (LEGS / "read_leg/reference.spice", LEGS / "native/read_leg/reference.cdl")):
            with self.subTest(spice=spice.relative_to(ROOT).as_posix()):
                self.assertEqual("\n".join(native_deck.cdl_line(line) for line in spice.read_text().splitlines()) + "\n",
                                 cdl.read_text())


class ReadXrefCardinality(unittest.TestCase):
    def test_flat_verdict_counts_the_circuit_pairs_before_it_reads_one(self):
        """Needs no wheel: this cross-reference records what is asked of it, and a database
        with no pair or with two is rejected on the count alone."""
        for count in (0, 2):
            fake, package = types.ModuleType("klayout.db"), types.ModuleType("klayout")
            fake.LayoutVsSchematic = mock.Mock()
            package.db = fake
            xref = fake.LayoutVsSchematic.return_value.xref.return_value
            circuits = [mock.Mock() for _ in range(count)]
            xref.each_circuit_pair.return_value = iter(circuits)
            with self.subTest(pairs=count), mock.patch.dict(sys.modules, {"klayout": package, "klayout.db": fake}):
                with self.assertRaisesRegex(ValueError, "Expected exactly one flattened circuit pair"):
                    native_deck.read_xref("unread.lvsdb")
                self.assertEqual(xref.mock_calls, [mock.call.each_circuit_pair()])
                self.assertEqual([circuit.mock_calls for circuit in circuits], [[]] * count)


@unittest.skipIf(KLAYOUT is None, "the klayout.db wheel is not installed")
class ReadXref(unittest.TestCase):
    def test_addressed_array_archive_strictly_matches_its_committed_verdict(self):
        result = committed_verdict(ARRAY / "density/native.lvsdb.gz")
        self.assertTrue(result["strict_match"])
        self.assertEqual(result["pairs"], {"device": {"Match": 2944}, "net": {"Match": 1611}, "pin": {"Match": 75}})
        evidence = json.loads((ARRAY / "density/evidence.json").read_text())["native_lvs"]
        self.assertEqual(result, {key: evidence[key] for key in VERDICT})

    def test_demo_legs_archives_reproduce_their_committed_verdicts(self):
        """A device mismatch and a pin-name swap each reject their control on a different branch of strict_match."""
        cases = json.loads((LEGS / "native_results.json").read_text())["cases"]
        for case, circuit, strict in (("demo_legs", "Match", True), ("ballast_open", "NoMatch", False),
                                      ("enable_swap", "Match", False)):
            with self.subTest(case=case):
                result = committed_verdict(LEGS / "native" / case / "demo_legs.lvsdb.gz")
                self.assertEqual(result["circuit"], circuit)
                self.assertEqual(result["strict_match"], strict)
                self.assertEqual(result, {key: cases[case][key] for key in VERDICT})

    def test_hierarchical_database_gives_a_row_per_circuit_pair_and_no_flat_verdict(self):
        """Each pair is read on its own, in KLayout's order: the leaf's device and its unnamed
        extracted pins stay on the leaf's row, the renamed top-level pin on the top's."""
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "top.lvsdb"
            write_hierarchical_database(path)
            rows = native_deck.read_circuit_pairs(path)
            with self.assertRaisesRegex(ValueError, "Expected exactly one flattened circuit pair"):
                native_deck.read_xref(path)
        self.assertEqual(rows, [
            {"layout": "leaf", "schematic": "LEAF", "status": "Match",
             "pairs": {"device": {"Match": 1}, "net": {"MatchWithWarning": 2}, "pin": {"Match": 2}},
             "pin_name_differences": [["", "A"], ["", "B"]], "layout_devices": {"RES": 1}},
            {"layout": "top", "schematic": "TOP", "status": "Match",
             "pairs": {"device": {}, "net": {"Match": 2}, "pin": {"Match": 2}},
             "pin_name_differences": [["OUT", "Q"]], "layout_devices": {}}])


class DefRailBindings(unittest.TestCase):
    """Issue #1026: the SPECIALNETS check both reference generators run on their routed DEF."""
    N3 = ROOT / "rtl/pnr/n3/a2/antifuse_digital_top.def"
    N32 = ROOT / "rtl/pnr/a2/antifuse_digital_top.def"

    def test_both_post_a2_routes_bind_each_supply_and_well_pin_to_its_rail(self):
        for def_path in (self.N3, self.N32):
            with self.subTest(route=def_path):
                rails = native_deck.def_rail_bindings(def_path)
                self.assertEqual(rails, {"VDD": "VDD", "VNW": "VDD", "VSS": "VSS", "VPW": "VSS"})
                self.assertEqual(rails, native_deck.RAIL_BINDINGS)
                self.assertIsNot(rails, native_deck.RAIL_BINDINGS)

    def test_a_faulty_def_is_told_apart_and_named(self):
        """A missing section, a missing wildcard binding and a conflicting body pin are three faults."""
        text = self.N3.read_text()
        with tempfile.TemporaryDirectory() as temp:
            def_path = Path(temp) / "antifuse_digital_top.def"
            for mutate, message in DEF_FAULTS:
                with self.subTest(message):
                    def_path.write_text(mutate(text))
                    with self.assertRaisesRegex(ValueError, message) as raised:
                        native_deck.def_rail_bindings(def_path)
                    self.assertIn(str(def_path), str(raised.exception))


@unittest.skipIf(KLAYOUT is None, "the klayout.db wheel is not installed")
class RunnerReplay(unittest.TestCase):
    """Each flat runner's own command line, its committed cross-reference databases standing in for the deck run.

    Issue #1025: the cases, their order, the stream each one tests, its translated
    reference and the verdict it expects stay with the runner; what the runner
    records from them is the committed native_results.json, whose deck digest
    and KLayout versions alone come from the host. No PDK and no KLayout binary.
    """

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.native = native_deck.deck_dir(self.temp / "pdk")
        self.native.mkdir(parents=True)
        (self.native / "gf180mcu.lvs").write_text("# a stand-in for the deck\n")

    def replay(self, block, out, *options, answers=None, here=None):
        """Run layout/<block>/native_lvs.py into out and return the committed summary and what the run printed.

        A case named in ``answers`` reads the committed database of the case it is paired with, not its own.
        ``here`` stands in for the runner's own directory while it runs.
        """
        directory = LAYOUT / block
        committed = json.loads((directory / "native_results.json").read_text())
        (self.native.parents[3] / "SOURCES").write_text(f"open_pdks {committed['open_pdks']}\n")

        def deck(klayout, native, work, top, layout, cdl):
            archive = directory / "native" / (answers or {}).get(work.name, work.name) / (top + ".lvsdb.gz")
            (work / (top + ".lvsdb")).write_bytes(gzip.decompress(archive.read_bytes()))

        # `check` and `generate` are each block's own module, so one another test cached is another block's.
        with mock.patch.dict(sys.modules), mock.patch.object(sys, "path", list(sys.path)):
            for name in ("check", "generate"):
                sys.modules.pop(name, None)
            runner = load_module(directory / "native_lvs.py", f"{block}_native_lvs_replay")
        argv = ["native_lvs.py", "--output", str(out), "--summary", str(out / "summary.json"), *options]
        with (mock.patch.object(native_deck, "run_native_lvs", deck),
              mock.patch.object(native_deck, "cli_version", return_value=committed["klayout_cli"]),
              mock.patch.dict(os.environ, {"PDK_ROOT": str(self.temp / "pdk"), "KLAYOUT_BINARY": "klayout"}),
              mock.patch.object(runner, "HERE", here or runner.HERE), mock.patch.object(sys, "argv", argv),
              contextlib.redirect_stdout(io.StringIO()) as printed):
            runner.main()
        return committed, printed.getvalue()

    def test_each_runner_records_its_committed_results_in_its_case_order(self):
        stand_in = native_deck.digest(self.native / "gf180mcu.lvs")
        for block, (intact, controls) in RUNNERS.items():
            with self.subTest(block=block):
                out = self.temp / block
                committed, printed = self.replay(block, out)
                self.assertEqual(list(committed["cases"]), sorted(intact + controls))
                records = {case: dict(committed["cases"][case], deck_sha256=stand_in) for case in intact + controls}
                ordered = {case: {key: record[key] for key in RECORD} for case, record in records.items()}
                self.assertEqual(printed, "".join(f"{case} {json.dumps(ordered[case])}\n"
                                                  for case in intact + controls))
                for case in intact + controls:
                    self.assertEqual((out / case / "result.json").read_text(),
                                     json.dumps(ordered[case], indent=2) + "\n", case)
                    self.assertEqual(records[case]["strict_match"], case in intact, case)
                    self.assertEqual(records[case]["source_gds_sha256"] == records[case]["tested_gds_sha256"],
                                     case in intact, case)
                self.assertEqual((out / "summary.json").read_text(), json.dumps(
                    dict(committed, klayout_python=db.__version__, cases=records), indent=1, sort_keys=True) + "\n")

    def test_a_selected_case_is_recorded_as_it_is_in_the_full_run(self):
        """--case, repeatable, keeps the order it is given in; the legs runner reads --directory for its inputs.

        The legs' streams and references are copied elsewhere and the runner's own directory is
        one that does not exist, so an input the runner looked for beside itself is not found.
        """
        stand_in = native_deck.digest(self.native / "gf180mcu.lvs")
        copy = self.temp / "copy"
        for name in ("demo_legs.gds", "reference.spice", "program_leg/program_leg.gds",
                     "program_leg/reference.spice", "read_leg/read_leg.gds", "read_leg/reference.spice"):
            (copy / name).parent.mkdir(parents=True, exist_ok=True)
            (copy / name).write_bytes((LEGS / name).read_bytes())
        for block, selected, elsewhere in (
                ("bd_detect", ("pin_swap", "bd_detect"), {}), ("test_path", ("lane_cut",), {}),
                ("demo_legs", ("enable_swap", "read_leg", "program_leg"), {"here": self.temp / "nowhere"})):
            with self.subTest(block=block):
                out = self.temp / block
                options = [token for case in selected for token in ("--case", case)]
                if elsewhere:
                    options += ["--directory", str(copy)]
                committed, printed = self.replay(block, out, *options, **elsewhere)
                records = {case: dict(committed["cases"][case], deck_sha256=stand_in) for case in selected}
                self.assertEqual([line.split()[0] for line in printed.splitlines()], list(selected))
                self.assertEqual(sorted(entry.name for entry in out.iterdir()), sorted((*selected, "summary.json")))
                self.assertEqual(json.loads((out / "summary.json").read_text())["cases"], records)

    def test_a_verdict_the_case_does_not_expect_raises_before_its_result_is_written(self):
        """The intact block read against each control's database, and each control against the intact block's.

        A pin-swap control's circuit reads Match, so the intact block fails on that database by the pin names alone.
        """
        for block, ((top, *_), controls) in RUNNERS.items():
            for case, answer in [(top, control) for control in controls] + [(control, top) for control in controls]:
                with self.subTest(block=block, case=case, answer=answer):
                    out = self.temp / block / f"{case}_as_{answer}"
                    with self.assertRaisesRegex(ValueError, f"^{case} expected strict match {case == top}, found "):
                        self.replay(block, out, "--case", case, answers={case: answer})
                    # The deck ran and left its database; neither the case's result nor a summary follows it.
                    self.assertEqual(sorted(entry.name for entry in (out / case).iterdir()),
                                     sorted([f"{top}.lvsdb", "reference.cdl"] + ["fault.gds"] * (case != top)))
                    self.assertEqual([entry.name for entry in out.iterdir()], [case])


@unittest.skipIf(KLAYOUT is None, "the klayout.db wheel is not installed")
class FaultStream(unittest.TestCase):
    def test_test_path_lane_cut_reproduces_its_recorded_digest(self):
        """check.py's fault copy is written by the shared timestamp-free writer, so the stream a
        reviewer regenerates hashes to the tested_gds_sha256 native_lvs.py records (issue #795)."""
        check = load_module(TEST_PATH / "check.py", "test_path_check")
        with tempfile.TemporaryDirectory() as temp:
            digests = set()
            for i in range(2):
                path = Path(temp) / f"lane_cut_{i}.gds"
                check.fault_copy("lane_cut", path)
                digests.add(native_deck.digest(path))
        cut = json.loads((TEST_PATH / "native_results.json").read_text())["cases"]["lane_cut"]
        self.assertEqual(digests, {cut["tested_gds_sha256"]})
        self.assertNotEqual(cut["tested_gds_sha256"], cut["source_gds_sha256"])

    def test_test_path_pin_swap_reproduces_its_recorded_digest(self):
        """swap_texts reinserts the two texts for this control, the record order its digest was taken in."""
        native = load_module(TEST_PATH / "native_lvs.py", "test_path_native_lvs")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "pin_swap.gds"
            native.pin_swap(path)
            digest = native_deck.digest(path)
        swap = json.loads((TEST_PATH / "native_results.json").read_text())["cases"]["pin_swap"]
        self.assertEqual(digest, swap["tested_gds_sha256"])
        self.assertNotEqual(swap["tested_gds_sha256"], swap["source_gds_sha256"])

    def test_demo_legs_enable_swap_reproduces_its_recorded_digest(self):
        """swap_texts renames the two texts in place for this control, the record order its digest was taken in."""
        native = load_module(LEGS / "native_lvs.py", "demo_legs_native_lvs")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "enable_swap.gds"
            native.physical_fault(LEGS, "enable_swap", path)
            digest = native_deck.digest(path)
        swap = json.loads((LEGS / "native_results.json").read_text())["cases"]["enable_swap"]
        self.assertEqual(digest, swap["tested_gds_sha256"])
        self.assertNotEqual(swap["tested_gds_sha256"], swap["source_gds_sha256"])

    def test_demo_analog_pin_swap_exchanges_the_two_enable_texts_and_nothing_else(self):
        """check.py writes this control with a timestamp, so no digest binds it: every pin
        sits where it sat except the two exchanged, and the fault stream is the intact
        one once swap_texts renames the two texts back."""
        from gds_helpers import check_stream, swap_texts, write_gds
        check = load_module(LAYOUT / "demo_analog/check.py", "demo_analog_check")
        intact = LAYOUT / "demo_analog" / f"{check.TOP}.gds"
        committed = db.Layout()
        committed.read(str(intact))

        def pins(layout):
            return {s.text.string: (s.text.x, s.text.y)
                    for s in layout.cell(check.TOP).shapes(layout.layer(81, 10)).each()}

        before = pins(committed)
        with tempfile.TemporaryDirectory() as temp:
            fault = Path(temp) / "pin_swap.gds"
            check.pin_swap(fault)
            layout = db.Layout()
            layout.read(str(fault))
            self.assertEqual(pins(layout), {**before, "PROG_EN": before["READ_EN"], "READ_EN": before["PROG_EN"]})
            swap_texts(layout.cell(check.TOP), layout.layer(81, 10), "PROG_EN", "READ_EN")
            again = Path(temp) / "again.gds"
            write_gds(layout, again)
            with contextlib.redirect_stdout(io.StringIO()) as out:
                check_stream(intact, again)
        self.assertEqual(out.getvalue(), "demo_analog.gds: identical hierarchy, masks and pin text "
                         "in different record order\n")


if __name__ == "__main__":
    unittest.main()
