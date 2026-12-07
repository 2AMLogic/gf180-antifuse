"""Offline checks for sim/run3-test-path (issue #781).

The experiment answers the three "needs findings first" questions of the
bit-line test path -- the analog pad cell's leakage, what the test switch sees
through a program pulse, and the path's own series resistance and floor at
schematic and post-layout level -- and measures the on-die gate that keeps a
held enable from reaching the one-shot sites. These tests pin what the
evidence rests on and cannot check for itself:

- the committed pad-cell copy is the pad library's own two clamps;
- every deck wraps the committed netlists, every swept supply key names a
  top-level element (the check `klt sim` refuses a request on), every process
  bundle carries its MOS section, and the requests use only `.meas` cards,
  DC-source sweeps and process bundles with the fleet's standing capacity wait;
- a top-level expression reaches a test-path port by its outside name (a
  hierarchical reference to a port node isolates a node and fails the run), a
  pad current is a window average or an integral (a point reading is the
  trapezoidal ring), and the path copies follow each netlist's own port order;
- the record's verdicts are typed from saved measurements: a missing reading
  is no verdict, never a pass, and every table is well-formed for
  scripts/check_markdown_tables.py.

unittest; also runs under pytest. No simulator is invoked. Deck-building
tests need the pinned gf180mcuD install (sim/harness/pdk.py) and are skipped
without it; everything else runs anywhere.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stderr
from io import StringIO
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(ROOT / "scripts"))
from harness import report as R  # noqa: E402
from harness.modload import load_module  # noqa: E402
import check_markdown_tables as CMT  # noqa: E402

EXP = ROOT / "sim" / "run3-test-path"
RE = load_module(EXP / "run_experiment.py", "rtp_run_experiment")
M, DECKS, RENDER = RE.M, RE.DECKS, RE.RENDER
REQUEST_KEYS = {"netlist", "engine", "backend", "batch", "measurements", "options", "models", "corners", "analysis"}
DECK_NAMES = ("pad_leak", "sw_off", "sw_held", "path_sch", "path_pex")
RECORD_ID = "20261205-000000-abcdef0"
FIRST = "typical/-40.0C"        # the synthetic rows' first corner: where a tie's peak is read
PULSED = ("design/netlists/leg_interlock.spice", "design/netlists/program_leg.spice",
          "design/netlists/read_leg.spice", "layout/array_3x3/reference.spice", "design/netlists/test_path.spice")
PROV = {"git_sha": "abcdef0", "dirty": False, "decks": list(DECK_NAMES),
        "inputs": {"design/netlists/test_path.spice": "0" * 64}}
HOOKS = ("inputs", "provenance_extras", "evidence_problem", "request_units", "saved_results", "run", "finish",
         "publish", "run_dir_for_rendering", "render_only")


def try_pdk():
    try:
        return M.BM.P.resolve_pdk()
    except M.BM.P.PDKNotFoundError:
        return None


def rows(deck, values):
    """One passing row per PVT point and supply setting of a deck."""
    out = []
    for proc in (M.PAD_PROCESS if deck == "pad_leak" else M.PROCESS):
        for temp in M.TEMPS:
            if deck == "pad_leak":
                points = [{"vpad": v, "vd2m": v, "vd3m": v, "vdvdd": d} for v in M.PAD_V for d in M.VDD_V]
            elif deck.startswith("sw_"):
                points = [{"vdd": d, "vpp": v} for d in M.VDD_V for v in M.VPP_V]
            else:
                points = [{"vdd": d, **{f"v{t}_f": v for t, *_ in M.PATH_COPIES}} for d in M.VDD_V for v in M.VREAD_V]
            for supply in points:
                out.append(M.Row(deck, f"{proc[0]}/{temp}C", proc[0], temp, supply, "pass", values(proc[0], temp, supply)))
    return out


def pad_values(process, temp, supply):
    hot = temp > 27
    return {"i_pad": -(5e-11 * (1.1 if process == "ff" else 1.0)) if hot else -1e-16,
            "i_d2": -9e-11 if hot else -1e-16, "i_d3": 4e-11 if hot else 1e-16,
            "v_pad": supply["vpad"], "v_dvdd": supply["vdvdd"]}


def pulse_values(held, gate=0.01, pad=1e-9):
    def values(process, temp, supply):
        vpp = supply["vpp"]
        v = {"blg_pre": 0.7, "btf_pre": 0.0, "gate_t_pre": 3.3 if held else 1e-6, "blg_dead": vpp,
             "ipin_dead": -1e-7, "vbl_dead": 2.0, "vcg_dead": 3.3}
        for ns in M.RISE_NS:
            v[f"blg_p{('%g' % ns).replace('.', 'p')}"] = vpp * ns / 50
        for node in ("btf", "btp", "bts"):
            v.update({f"v{node}_dead": 0.0, f"i{node}_pulse": pad, f"i{node}_dump": 1e-12, f"i{node}_rel": 1e-7})
        for tag, _i, _p, _g, _o in (*M.SWITCHES, *M.LINE_SWITCHES):
            t = tag.lower()
            if tag == "PC":
                level = {"pg": 3.0, "po": 4.0, "pb": vpp, "og": -1.0, "ob": 2.0}
            elif tag == "P":
                level = dict.fromkeys(M.PAIR_NAMES, 0.0)           # behind the force node, which the bench holds
            else:
                level = {"pg": vpp + 0.1, "po": vpp, "pb": vpp, "og": 0.1, "ob": 0.1}
            for pair in M.PAIR_NAMES:
                v[f"{t}_{pair}"] = v[f"{t}_{pair}_mx"] = level[pair]
        if held:
            for tag, _i, _p, gate_node, _o in M.SWITCHES:
                v.update({f"{tag.lower()}_gate_dead": -1e-5, f"{tag.lower()}_gate_mx": gate,
                          f"{tag.lower()}_gate_rel": 3.3})
        return v
    return values


PATH_OHM = {"ts": 400.0, "sh": 700.0, "c1": 5000.0, "c2": 11000.0, "c3": 100000.0, "sn": 2200.0, "pt": 700.0}


def path_values(factor=1.0, floor=1e-12):
    def values(process, temp, supply):
        v = {}
        for tag, _on, _r, _t in M.PATH_COPIES:
            forced = supply[f"v{tag}_f"]
            if tag == "fl":
                v.update({f"{tag}_i": -floor, f"{tag}_v": forced, "fl_ip": -floor / 4, "fl_is": -floor / 8})
            else:
                v.update({f"{tag}_i": forced / (factor * PATH_OHM[tag]), f"{tag}_v": forced})
        v.update({"ts_gt": 3.3, "sn_gn": 3.3})
        return v
    return values


class PadCopy(unittest.TestCase):
    def test_copy_holds_the_two_pad_clamps_of_the_committed_netlist(self):
        copy = M.copy_pad_diodes()
        self.assertEqual(set(copy), {"d2", "d3"})
        self.assertEqual(copy["d2"], "d2 dvss pad diode_nd2ps_06v0 m=4.0 area=150e-12 pj=106e-6")
        self.assertEqual(copy["d3"], "d3 pad dvdd diode_pd2nw_06v0 m=4.0 area=150e-12 pj=106e-6")

    def test_library_and_copy_agree_on_the_pinned_pad_library(self):
        pdk = try_pdk()
        if pdk is None:
            self.skipTest("pinned gf180mcuD install not found (sim/harness/pdk.py)")
        text = (pdk.variant_dir / M.PDK_IO_SPICE).read_text()
        library = M.library_pad_diodes(text)
        self.assertEqual(library, M.copy_pad_diodes())
        self.assertNotIn("asig5v", " ".join(library.values()))
        M.check_pad_copy(text)                                   # the committed copy is the library's own

    def test_a_drifted_copy_is_refused(self):
        text = ("* io\n.SUBCKT gf180mcu_fd_io__asig_5p0 ASIG5V DVDD DVSS VDD VSS\n"
                "D2 DVSS ASIG5V diode_nd2ps_06v0 m=8.0 area=150e-12 pj=106e-6\n"
                "D3 ASIG5V DVDD diode_pd2nw_06v0 m=4.0 area=150e-12 pj=106e-6\n"
                "D0 DVSS DVDD diode_nd2ps_06v0 m=4.0 area=40e-12 pj=82e-6\n.ENDS\n")
        self.assertEqual(M.library_pad_diodes(text),
                         {"d2": "d2 dvss pad diode_nd2ps_06v0 m=8.0 area=150e-12 pj=106e-6",
                          "d3": "d3 pad dvdd diode_pd2nw_06v0 m=4.0 area=150e-12 pj=106e-6"})
        with self.assertRaises(ValueError):
            M.check_pad_copy(text)
        with self.assertRaises(ValueError):
            M.library_pad_diodes(".SUBCKT other a b\nD1 a b diode_x\n.ENDS\n")


class Model(unittest.TestCase):
    def test_plan_names_the_five_decks_once_each(self):
        self.assertEqual([d.name for d in M.plan()], list(DECK_NAMES))
        self.assertEqual(RENDER.DECKS, DECK_NAMES)

    def test_every_process_bundle_leads_with_its_mos_section_and_names_a_diode_section(self):
        self.assertEqual([p[0] for p in M.PROCESS], ["typical", "ff", "ss", "fs", "sf"])
        for mos, cap, res, diode in M.PROCESS:
            self.assertEqual(cap, {"typical": "moscap_typical", "ff": "moscap_ff", "ss": "moscap_ss",
                                   "fs": "moscap_ff", "sf": "moscap_ss"}[mos])
            self.assertEqual(res, {"typical": "res_typical", "ff": "res_ff", "ss": "res_ss",
                                   "fs": "res_ff", "sf": "res_ss"}[mos])
            self.assertEqual(diode, {"typical": "diode_typical", "ff": "diode_ff", "ss": "diode_ss",
                                     "fs": "diode_typical", "sf": "diode_typical"}[mos])
        self.assertEqual([p[0] for p in M.PAD_PROCESS], ["typical", "ff", "ss"])   # the diode library's three

    def test_the_vpp_ladder_is_the_committed_level_then_the_proposed_envelope(self):
        self.assertEqual(M.VPP_V, (6.0, 9.5, 9.6, 9.85, 10.0))
        self.assertEqual(M.VPP_COMMITTED, 6.0)
        self.assertEqual(M.VPP_ENVELOPE, (9.50, 9.60, 9.85, 10.00))
        self.assertEqual((M.SWITCH_LIMIT_V, M.GATE_LOW_V, M.HELD_CURRENT_A), (6.0, 0.30, 1e-6))
        self.assertEqual((M.INTACT_READ_A, M.RESOLUTION_A), (0.87e-12, 1e-15))
        self.assertEqual((M.T0, M.CLK, M.T_STOP), (100e-9, 50e-9, 160e-9))

    def test_the_switch_table_is_the_committed_netlist(self):
        text = M.SCHEMATIC_NETLIST.read_text()
        self.assertEqual(M.ENABLES, {"T": "TS_EN", "N": "SN_EN", "P": "PT_EN", "S": "CS_EN", "A": "C1_EN",
                                     "B": "C2_EN", "C": "C3_EN"})
        for tag, inst, pulse, gate, other in M.SWITCHES:
            line = next(l for l in text.splitlines() if l.startswith(f"X{inst} "))
            self.assertEqual(line.split()[1:6], [pulse, gate, other, "VSS", "nfet_06v0"], inst)
        self.assertEqual([t for t, *_ in M.SWITCHES], list("TNPSABC"))
        self.assertEqual([t for t, *_ in M.LINE_SWITCHES], ["RD", "PC"])
        self.assertEqual(M.PAIR_NAMES, ("pg", "po", "pb", "og", "ob"))

    def test_a_unit_ngspice_did_not_converge_on_is_not_evidence(self):
        """klt passes such a unit with a `nonconvergence` diagnostic and the engine's
        transient-assisted operating point in place of the DC one."""
        good = rows("path_pex", path_values())
        self.assertTrue(M.DeckResult("path_pex", "pass", [], good).ok)
        self.assertEqual(good[0].flags, ())
        flagged = M.DeckResult("path_pex", "pass", [], good)
        worst = next(r for r in flagged.rows if r.process == "ff" and r.temp_c == 27.0)
        worst.values["fl_i"], worst.flags = -1.09e-07, ("warning:nonconvergence",)
        self.assertEqual(flagged.unconverged, [worst.corner_id])
        self.assertFalse(flagged.ok)
        self.assertIn("**1 corner(s) did not converge and are not evidence**: " + worst.corner_id + ".",
                      RENDER.deck_status("path_pex", {"path_pex": flagged}))
        report = {"corners": [{"corner_id": "c", "process": "ff", "temperature_c": 27.0, "status": "pass",
                               "diagnostics": [{"severity": "warning", "code": "nonconvergence", "message": "x"}],
                               "measurements": [{"name": "fl_i", "value": -1e-7}]}]}
        self.assertEqual(M.rows_of("d", report)[0].flags, ("warning:nonconvergence",))

    def test_render_only_refuses_a_deck_with_an_unconverged_unit(self):
        pdk = try_pdk()
        if pdk is None:
            self.skipTest("pinned gf180mcuD install not found (sim/harness/pdk.py)")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pad_leak").mkdir()
            (root / "run-provenance.json").write_text(json.dumps({"decks": ["pad_leak"], "inputs": RE.input_hashes(pdk)}))
            bad = M.DeckResult("pad_leak", "pass", [], rows("pad_leak", pad_values))
            bad.rows[0].flags = ("warning:nonconvergence",)
            wrote = []
            with mock.patch.object(RE, "run_dir_for_rendering", return_value=root), \
                    mock.patch.object(RE.M, "load_deck", return_value=bad), \
                    mock.patch.object(R, "write_once", side_effect=lambda *a: wrote.append(a)), \
                    mock.patch.object(RE, "THIS_DIR", root), redirect_stderr(StringIO()) as err:
                self.assertEqual(RE.render_only(RECORD_ID, None, pdk=pdk), 1)
            self.assertIn(f"pad_leak: unconverged units {bad.rows[0].corner_id}", err.getvalue())   # not the input check
            self.assertEqual(wrote, [])

    def test_ranges_and_peaks(self):
        self.assertEqual(M.rng([None, 1.0, 3.0, 2.0]), (1.0, 3.0))
        self.assertEqual(M.rng([None]), (None, None))
        row = M.Row("d", "a/-40C", "typical", -40.0, {}, "pass", {"x": -5.0})
        other = M.Row("d", "b", "typical", 27.0, {}, "pass", {"x": 4.0})
        self.assertIs(M.argmax([row, other], "x"), row)
        self.assertIsNone(M.argmax([M.Row("d", "c", "ff", 27.0, {}, "pass", {"x": None})], "x"))
        self.assertIsNone(M.argmax([], "x"))
        self.assertEqual(RENDER.peak([row], "x"), (5.0, "a/-40C"))
        self.assertEqual(RENDER.peak([M.Row("d", "b", "typical", 27.0, {}, "pass", {})], "x"), (None, "-"))
        self.assertEqual(RENDER.resistance(M.Row("d", "b", "typical", 27.0, {"vts_f": 1.0}, "pass", {"ts_i": -2e-3}),
                                          "ts"), 500.0)


class Decks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdk = try_pdk()
        if cls.pdk is None:
            raise unittest.SkipTest("pinned gf180mcuD install not found (sim/harness/pdk.py)")
        cls.tmp = tempfile.TemporaryDirectory(prefix="rtp-decks-")
        cls.built = {}
        for deck in M.plan():
            bdir = Path(cls.tmp.name) / deck.name
            bdir.mkdir()
            cls.built[deck.name] = (bdir, *DECKS.build(deck, cls.pdk, bdir))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def body(self, name):
        return self.built[name][1]["body.spice"]

    def test_swept_supply_keys_name_top_level_elements(self):
        """klt refuses a key that names no element; the source is the card's first token."""
        for name, (_bdir, files, _meas, supply) in self.built.items():
            elements = {l.split()[0].lower() for l in files["body.spice"].splitlines() if l and not l.startswith(".")}
            self.assertTrue(supply, name)
            for key in supply:
                self.assertIn(key, elements, f"{name}: {key}")
            self.assertEqual(len({len(v) for v in supply.values()}), 1, name)     # index-zipped: equal lengths

    def test_requests_use_only_what_the_fleet_runner_has(self):
        for deck in M.plan():
            _bdir, _files, meas, supply = self.built[deck.name]
            req = DECKS.request(self.pdk, deck, meas, supply)
            self.assertLessEqual(set(req), REQUEST_KEYS, deck.name)
            self.assertEqual((req["backend"], req["engine"]), ("batch", "ngspice"))
            self.assertGreaterEqual(req["batch"]["capacity_wait_s"], 600)
            self.assertEqual(req["corners"]["temperature_c"], list(M.TEMPS))
            self.assertEqual(req["corners"]["supply_v"], supply)
            self.assertTrue(all(set(m) == {"name", "spice", "unit"} and m["spice"].startswith(".meas ") for m in meas))
            self.assertEqual(len({m["name"] for m in meas}), len(meas), deck.name)    # names are unique
            kind = "tran" if deck.kind == "pulse" else "dc"
            self.assertTrue(all(m["spice"].startswith(f".meas {kind} ") for m in meas), deck.name)
            self.assertEqual(req["analysis"], {"kind": "tran", "args": f"{M.fmt(M.TSTEP)} {M.fmt(M.T_STOP)} uic"}
                             if deck.kind == "pulse" else {"kind": "dc", "args": M.BM.M.DC_ARGS})
            procs = req["corners"]["process"]
            self.assertEqual(len(procs), 3 if deck.kind == "pad" else 5)
            for p in procs:
                self.assertEqual(p["sections"][0], p["name"], deck.name)  # the MOS section is never dropped
                self.assertTrue(p["sections"][-1].startswith("diode_"))
            self.assertEqual(req["models"]["lib"], "libs.tech/ngspice/sm141064.ngspice")

    def test_pulse_decks_wrap_the_committed_path_and_the_test_path(self):
        for name in ("sw_off", "sw_held"):
            body = self.body(name)
            includes = re.findall(r"(?m)^\.include (\S+)$", body)
            for target in PULSED:                        # a relative path from the deck's own directory
                self.assertEqual(sum(i.endswith("/" + target) for i in includes), 1, (name, target))
            self.assertEqual(len(includes), len(PULSED))
            self.assertIn("EVDDH vddh 0 vdd 0 1", body)                  # VDDH_I = VDD
            self.assertIn(".param t0=1.000000e-07 tclk=5.000000e-08", body)
            self.assertIn("BRAMP2 ramp2 0 V = 'min(max((time-t0-tclk)/(v(trps)*1p),0),1)'", body)
            self.assertIn("BPEN prog_en 0 V = 'v(vdd)*(v(ramp)-v(ramp2))'", body)   # the pulse falls
            self.assertIn("XARRAY rsel0 rsel1 rsel2 csel0 csel1 csel2 blg plg vddh vddl 0 array_3x3", body)
            self.assertIn("ERSEL1 rsel1 0 vddl 0 1", body)
            self.assertIn("ECSEL1 csel1 0 vddl 0 1", body)             # site (1,1) selected
            self.assertIn(".options gmin=1.000000e-15", body)
        self.assertRegex(self.body("sw_off"), r"(?m)^XTP prog_en ts_en sn_en pt_en cs_en c1_en c2_en c3_en vdd 0 blg btf btp bts test_path$")
        self.assertRegex(self.body("sw_held"), r"(?m)^XTP prog_en (vdd ){7}vdd 0 blg btf btp bts test_path$")
        for pad in ("BTF", "BTP", "BTS"):
            self.assertIn(f"V{pad} {pad.lower()} 0 DC 0", self.body("sw_off"))   # the bench holds the pads at 0 V

    def test_a_top_level_expression_never_reaches_a_port_node_through_the_instance(self):
        """`xtp.blg_i` outside the expanded subcircuit is a new, isolated node: the run fails with a
        singular matrix. A port is named where it lives; only an internal net goes through `xtp.`."""
        self.assertEqual(DECKS.node("BLG_I"), "blg")
        self.assertEqual(DECKS.node("VSS"), "0")
        self.assertEqual(DECKS.node("G_T"), "xtp.g_t")
        self.assertEqual(DECKS.node("CAL1"), "xtp.cal1")
        for name in ("sw_off", "sw_held"):
            body = self.body(name)
            self.assertNotRegex(body, r"xtp\.(blg_i|btf|btp|bts|vss)\b")
            self.assertIn("BDT_pg dt_pg 0 V = 'v(blg)-v(xtp.g_t)'", body)
            self.assertIn("BDT_pb dt_pb 0 V = 'v(blg)-v(0)'", body)
            self.assertIn("BDP_pg dp_pg 0 V = 'v(btf)-v(xtp.g_p)'", body)
            self.assertIn("BDS_po ds_po 0 V = 'v(blg)-v(0)'", body)
            self.assertIn("BDRD_pg drd_pg 0 V = 'v(blg)-v(xrd.ron)'", body)
            self.assertIn("BDPC_og dpc_og 0 V = 'v(xarray.bl_1)-v(xarray.cg_1)'", body)
            for tag, _i, _p, _g, _o in (*M.SWITCHES, *M.LINE_SWITCHES):
                for pair in M.PAIR_NAMES:
                    self.assertEqual(body.count(f"BD{tag}_{pair} "), 1, (name, tag, pair))

    def test_a_pad_current_is_an_average_or_an_integral_never_a_point_reading(self):
        for name in ("sw_off", "sw_held"):
            meas = self.built[name][2]
            pads = [m for m in meas if re.search(r"\bi\(v(btf|btp|bts)\)", m["spice"])]
            self.assertEqual(len(pads), 9, name)
            for m in pads:
                self.assertRegex(m["spice"], r"^\.meas tran \S+ (AVG|INTEG) i\(v(btf|btp|bts)\) FROM=\S+ TO=\S+$")
                self.assertEqual(m["unit"], "C" if " INTEG " in m["spice"] else "A")
            self.assertFalse(any(re.search(r"(FIND|MAX|MIN|PP) i\(v(btf|btp|bts)\)", m["spice"]) for m in meas))
            self.assertEqual(sorted(m["name"] for m in pads),
                             sorted(f"i{node}_{what}" for node in ("btf", "btp", "bts") for what in ("pulse", "dump", "rel")))
        meas = {m["name"]: m for m in self.built["sw_held"][2]}
        for tag, _i, _p, gate, _o in M.SWITCHES:
            self.assertEqual(meas[f"{tag.lower()}_gate_mx"]["spice"],
                             f".meas tran {tag.lower()}_gate_mx MAX v(xtp.{gate.lower()}) FROM=1.010000e-07 TO=1.500000e-07")
            self.assertEqual(meas[f"{tag.lower()}_gate_rel"]["spice"],
                             f".meas tran {tag.lower()}_gate_rel MAX v(xtp.{gate.lower()}) FROM=1.500000e-07 TO=1.600000e-07")
        self.assertEqual(meas["ibtf_pulse"]["spice"], ".meas tran ibtf_pulse AVG i(vbtf) FROM=1.400000e-07 TO=1.500000e-07")
        self.assertEqual(meas["ibtf_dump"]["spice"], ".meas tran ibtf_dump INTEG i(vbtf) FROM=1.500000e-07 TO=1.550000e-07")
        self.assertEqual(meas["ibtf_rel"]["spice"], ".meas tran ibtf_rel AVG i(vbtf) FROM=1.550000e-07 TO=1.600000e-07")
        self.assertNotIn("ibtf_mx", meas)
        self.assertNotIn("ibtf_dead", meas)

    def test_the_pad_deck_is_the_cell_and_its_two_clamps_apart(self):
        files, meas, supply = self.built["pad_leak"][1:]
        body = files["body.spice"]
        self.assertIn(".options gmin=1.000000e-18", body)
        self.assertEqual(files, {"body.spice": body})
        self.assertRegex(body, r"(?m)^\.include \S+/design/hv-pad/hv_pad_path\.spice$")
        self.assertIn("VDMY DMY 0 DC 0", body)
        for line in ("VPAD PAD 0 DC 1.0", "VDVDD DVDD 0 DC 3.3", "XASIG PAD DVDD 0 std_pad_asig5v",
                     "Vd2m pad2m 0 DC 1.0", "Vd2ma pad2m d2m 0 DC 0",      # ngspice names are case-insensitive
                     "d2x 0 d2m diode_nd2ps_06v0 m=4.0 area=150e-12 pj=106e-6",
                     "Vd3m pad3m 0 DC 1.0", "Vd3ma pad3m d3m 0 DC 0",
                     "d3x d3m dvdd diode_pd2nw_06v0 m=4.0 area=150e-12 pj=106e-6"):
            self.assertEqual(body.splitlines().count(line), 1, line)
        self.assertEqual(sorted(supply), ["vd2m", "vd3m", "vdvdd", "vpad"])
        self.assertEqual(len(supply["vpad"]), len(M.PAD_V) * len(M.VDD_V))
        self.assertEqual(supply["vpad"], supply["vd2m"])
        self.assertEqual((supply["vpad"][:len(M.VDD_V)], supply["vdvdd"][:len(M.VDD_V)]),
                         ([M.PAD_V[0]] * len(M.VDD_V), list(M.VDD_V)))     # DVDD is the inner axis
        self.assertEqual((supply["vpad"][len(M.VDD_V) * 4], supply["vpad"][-1]), (M.PAD_V[4], M.PAD_V[4]))
        self.assertEqual([m["name"] for m in meas], ["i_pad", "i_d2", "i_d3", "v_pad", "v_dvdd"])

    def test_the_path_copies_follow_each_netlist_s_own_port_order(self):
        """The schematic's port order and the extractor's differ; each copy is wired by name."""
        for name, extracted in (("path_sch", False), ("path_pex", True)):
            bdir, files, meas, supply = self.built[name]
            netlist = files["extracted_copy.spice"] if extracted else M.SCHEMATIC_NETLIST.read_text()
            ports = DECKS.ports(netlist)
            self.assertEqual(ports[0], "BLG_I" if extracted else "PROG_EN")
            self.assertEqual(sorted(ports), sorted([*M.ENABLES.values(), "PROG_EN", "VDD", "VSS", "BLG_I", "BTF", "BTP", "BTS"]))
            self.assertEqual(len(ports), 14)
            body = files["body.spice"]
            for tag, on, read_at, _text in M.PATH_COPIES:
                words = next(l for l in body.splitlines() if l.startswith(f"X{tag.upper()} ")).split()
                self.assertEqual((words[0], words[-1]), (f"X{tag.upper()}", "test_path"))
                nodes = dict(zip(ports, words[1:-1], strict=True))
                self.assertEqual(len(words), len(ports) + 2)
                self.assertEqual({k: nodes[k] for k in ("PROG_EN", "VDD", "VSS", "BLG_I")},
                                 {"PROG_EN": "0", "VDD": "vdd", "VSS": "0", "BLG_I": f"{tag}_blg"})
                self.assertEqual({t: nodes[M.ENABLES[t]] for t in "TNPSABC"},
                                 {t: "vdd" if t in on else "0" for t in "TNPSABC"}, tag)
                self.assertIn(f"V{tag.upper()}_F {tag}_{DECKS.COPY_SOURCE[tag]} 0 DC 1", body)
            self.assertIn("XTS 0 vdd 0 0 0 0 0 0 vdd 0 ts_blg ts_btf ts_btp ts_bts test_path" if not extracted
                          else "XTS ts_blg ts_btf ts_btp ts_bts 0 0 0 0 0 0 0 vdd vdd 0 test_path", body)
            for line in ("VDMY DMY 0 DC 0", "VDD vdd 0 DC 3.3", "VTS_R ts_blg 0 DC 0", "VSN_S sn_bts 0 DC 0",
                         "VPT_F pt_btp 0 DC 1", "VPT_R pt_blg 0 DC 0", "VPT_S pt_bts 0 DC 0",
                         "VTS_P ts_btp 0 DC 0", "VTS_S ts_bts 0 DC 0", "VSN_P sn_btp 0 DC 0", "VFL_P fl_btp 0 DC 0",
                         "VFL_S fl_bts 0 DC 0",
                         ".options gmin=1.000000e-15"):
                self.assertEqual(body.splitlines().count(line), 1, (name, line))
            self.assertNotIn("1.000000e+12", body)         # no pad is an open input: an undriven pad is held at 0 V
            self.assertEqual(sum(l.startswith("VSN_S ") for l in body.splitlines()), 1)   # the sense ammeter only
            self.assertFalse(any(l.startswith("VPT_P ") for l in body.splitlines()))      # BTP is the force node
            self.assertEqual([m["name"] for m in meas if m["name"].startswith("fl_")], ["fl_ip", "fl_is", "fl_i"])
            self.assertEqual(len(meas), 8 * 1 + 2 + (0 if extracted else 2))
            if extracted:
                self.assertEqual(sorted(files), ["body.spice", "extracted_copy.spice"])
                self.assertIn(".include extracted_copy.spice", body)
                self.assertNotIn("design/netlists/test_path.spice", body)
                self.assertNotIn("ts_gt", [m["name"] for m in meas])   # no internal net is named in an extraction
            else:
                self.assertEqual(sorted(files), ["body.spice"])
                self.assertRegex(body, r"(?m)^\.include \S+/design/netlists/test_path\.spice$")
                self.assertIn("ts_gt", [m["name"] for m in meas])
            forces = [k for k in supply if k.startswith("v") and k.endswith("_f")]
            self.assertEqual(len(forces), len(M.PATH_COPIES))
            self.assertEqual(len(supply["vts_f"]), len(M.VDD_V) * len(M.VREAD_V))
            self.assertTrue(all(supply[k] == supply["vts_f"] for k in forces))
            self.assertEqual(supply["vts_f"][:len(M.VREAD_V)], list(M.VREAD_V))

    def test_the_extraction_copy_is_named_for_ngspice_and_bound_to_the_6v_area_model(self):
        copy = self.built["path_pex"][1]["extracted_copy.spice"]
        self.assertNotIn("$", copy)
        self.assertIn(".GLOBAL vsubs", copy)
        self.assertRegex(copy, r"(?m)^X43 BLG_I__t0 an26__t0 BTS__t0 VSS__t53 nfet_06v0 L=0\.7U W=2U AS=1P AD=1P$")
        self.assertRegex(copy, r"(?m)^X76 an6__t0 VSS__t2 VSS__t31 ppolyf_u_2k_6p0 r_length=100U r_width=2U$")
        self.assertEqual(copy.count("ppolyf_u_2k_6p0 r_length="), 3)
        self.assertNotRegex(copy, r"ppolyf_u_2k r_length=")
        self.assertEqual(copy.count("\nX"), M.EXTRACTED.read_text().count("\nX$"))
        self.assertEqual(DECKS.ports(copy), ["BLG_I", "BTF", "BTP", "BTS", "C1_EN", "C2_EN", "C3_EN", "CS_EN", "PROG_EN",
                                             "PT_EN", "SN_EN", "TS_EN", "VDD", "VSS"])
        self.assertEqual(DECKS.extraction_copy("X$9 \\$1__t0 a b ppolyf_u_2k r_length=1U w x\n"),
                         "X9 an1__t0 a b ppolyf_u_2k_6p0 r_length=1U w x\n")

    def test_the_snapshot_wraps_every_committed_input(self):
        snap = DECKS.snapshot()
        for path in M.INPUTS:
            self.assertIn(f"* ===== {path.relative_to(ROOT)} =====", snap)
        self.assertEqual(len(M.INPUTS), 7)
        self.assertEqual(M.EXTRACTED.name, "extracted.spice")


class Record(unittest.TestCase):
    def results(self, **overrides):
        res = {"pad_leak": rows("pad_leak", pad_values),
               "sw_off": rows("sw_off", pulse_values(False)),
               "sw_held": rows("sw_held", pulse_values(True)),
               "path_sch": rows("path_sch", path_values()),
               "path_pex": rows("path_pex", path_values(1.05, 2e-12))}
        res.update(overrides)
        return {name: M.DeckResult(name, "pass", [{"status": "pass", "remote": {"job_id": "klt-sim-x",
                                                          "runner_klt_version": "0.9.0"}, "error": None, "engine": "47"}], r)
                for name, r in res.items()}

    def test_the_verdicts_are_typed_from_the_readings(self):
        text = "\n".join(RENDER.verdicts(self.results()))
        self.assertIn("1. The analog pad cell leaks at most 5.50e-11 at 125 C (63x the intact cell's read current) "
                      "and at most < 1e-15 at 27 C and below: the normally protected pad cannot resolve an intact "
                      "cell when hot, in the model.", text)
        self.assertIn("2. During a program pulse the test switch's pulse-to-gate and pulse-to-bulk pairs follow "
                      "the bit line: 6.100 V at most at the 6 V pad, over the 6 V tier; 10.100 V at most over the "
                      "proposed envelope, over the tier exactly as the bit line's own switches are. It needs the "
                      "bit-line path's rating.", text)
        self.assertIn("3. With every enable held high through the pulse no switch gate exceeds 0.010 V and no pad "
                      "carries more than 1.00e-09 A: the on-die gate holds (limits 0.3 V and 1e-06 A).", text)
        self.assertIn("4. `path_sch`: force switch 400 .. 400 ohm at 1.0 V and VDD 3.30 V over PVT; floor, sense and "
                      "protected pads held at 0 V: at most 1.00e-12 A at 1.0 V.", text)
        self.assertIn("4. `path_pex`: force switch 420 .. 420 ohm at 1.0 V and VDD 3.30 V over PVT; floor, sense and "
                      "protected pads held at 0 V: at most 2.00e-12 A at 1.0 V.", text)

    def test_a_gate_over_its_limit_or_a_pad_over_its_current_is_not_a_pass(self):
        text = "\n".join(RENDER.verdicts(self.results(sw_held=rows("sw_held", pulse_values(True, gate=0.4)))))
        self.assertIn("no switch gate exceeds 0.400 V and no pad carries more than 1.00e-09 A: the on-die gate DOES "
                      "NOT HOLD (limits 0.3 V and 1e-06 A).", text)
        section = "\n".join(RENDER.sw_held_section(self.results(sw_held=rows("sw_held", pulse_values(True, gate=0.4)))))
        self.assertIn("| 6 | 0.400 (`T`) | 1.00e-09 | 1.00e-09 | 1.00e-09 | NO |", section)
        self.assertIn("THE GATE DOES NOT HOLD: see the rows marked NO.", section)
        text = "\n".join(RENDER.verdicts(self.results(sw_held=rows("sw_held", pulse_values(True, pad=2e-6)))))
        self.assertIn("no pad carries more than 2.00e-06 A: the on-die gate DOES NOT HOLD", text)
        text = "\n".join(RENDER.sw_off_section(self.results(sw_off=rows("sw_off", pulse_values(False)))))
        self.assertIn("6.100 V, against 6.100 V on the bit line's own switches (at least one over the 6 V tier)", text)
        self.assertIn("| 10 | 1.00e-09 | 1.00e-09 | 1.00e-09 | " + FIRST + " |", text)

    def test_a_missing_reading_is_no_verdict_never_a_pass(self):
        """The renderer once graded a `None` as 0.0: an unmeasured gate read as forced low."""
        blank = rows("sw_held", pulse_values(True))
        for r in blank:
            del r.values["t_gate_mx"]
        results = self.results(sw_held=blank)
        text = "\n".join(RENDER.verdicts(results))
        self.assertIn("3. `sw_held`: a gate or pad-current reading is missing; no verdict.", text)
        self.assertNotIn("the on-die gate holds", text)
        held = "\n".join(RENDER.sw_held_section(results))
        self.assertIn("| 6 | n/a (`T`) | 1.00e-09 | 1.00e-09 | 1.00e-09 | NO |", held)
        self.assertIn("THE GATE DOES NOT HOLD: see the rows marked NO.", held)
        off = rows("sw_off", pulse_values(False))
        for r in off:
            r.values["t_pg_mx"] = None
        results = self.results(sw_off=off)
        text = "\n".join(RENDER.verdicts(results))
        self.assertIn("2. `sw_off`: a terminal-pair reading is missing; no verdict.", text)
        self.assertNotIn("It needs the bit-line path's rating.", text)
        self.assertIn("| MTSW (force) | n/a | 6.000 | 6.000 |", "\n".join(RENDER.pulse_tables(results, "sw_off")))
        self.assertNotIn("6.100 V at most at the 6 V pad", text)

    def test_the_other_terminal_peak_is_the_largest_over_every_switch_not_the_last(self):
        off = rows("sw_off", pulse_values(False))
        for r in off:
            r.values["n_og_mx"] = 0.29           # a switch listed before `c`, larger than every other
            r.values["c_og_mx"] = 0.15
        text = "\n".join(RENDER.pulse_tables(self.results(sw_off=off), "sw_off"))
        self.assertIn("stay at or below 0.290 V (largest: `n_og`", text)
        self.assertNotIn("stay at or below 0.150 V", text)

    def test_changed_input_refuses_render_and_resume_before_reusing_or_staging_decks(self):
        """The pad library is hashed beside the committed inputs, so both need the pinned PDK."""
        pdk = try_pdk()
        if pdk is None:
            self.skipTest("pinned gf180mcuD install not found (sim/harness/pdk.py)")
        with tempfile.TemporaryDirectory() as tmp:
            exp = Path(tmp)
            root = exp / "corners" / RECORD_ID
            root.mkdir(parents=True)
            inputs = RE.input_hashes(pdk)
            inputs["design/netlists/test_path.spice"] = "a" * 64
            (root / "run-provenance.json").write_text(json.dumps({**PROV, "inputs": inputs}))
            args = Namespace(resume=RECORD_ID, only=None, workers=1)
            with mock.patch.object(RE, "THIS_DIR", exp), mock.patch.dict(os.environ), \
                    mock.patch.object(RE, "stage") as stage, mock.patch.object(RE, "submit") as submit, \
                    redirect_stderr(StringIO()) as err:
                self.assertNotEqual(RE.render_only(RECORD_ID, None, pdk=pdk), 0)
                self.assertNotEqual(RE.run(pdk, args), 0)
            self.assertEqual(err.getvalue().count("input hashes differ for design/netlists/test_path.spice"), 2)
            stage.assert_not_called()
            submit.assert_not_called()
            self.assertFalse((exp / "netlist-snapshots").exists())
            self.assertFalse((exp / "records").exists())

    def test_missing_decks_read_not_run(self):
        record = RENDER.render(RECORD_ID, {}, PROV, None, complete=False)
        self.assertEqual(list(CMT.mismatches(record)), [])
        self.assertIn("**pad_leak**: not run in this record.", record)
        self.assertIn("it is not a complete run of `plan()`.", record)
        self.assertEqual(RENDER.verdicts({}), [])
        self.assertEqual(RENDER.pad_section({}), [])
        empty = M.DeckResult("sw_held", "pass", [], [])
        release = "\n".join(RENDER.release_table(empty))
        self.assertIn("| 6 | n/a | n/a | n/a | n/a | n/a | n/a |", release)
        self.assertIn("| 10 | n/a | n/a | n/a | n/a | n/a | n/a |", release)
        lone = RENDER.path_section({"path_sch": M.DeckResult("path_sch", "pass", [], [])})
        self.assertEqual(list(CMT.mismatches("# t\n\n" + "\n".join(lone))), [])
        self.assertIn("| force switch alone (BLG_I returned through an ammeter) | n/a | n/a | n/a | n/a | n/a |",
                      "\n".join(lone))
        self.assertNotIn("extracted", "\n".join(lone))

    def test_record_tables_are_well_formed_and_carry_the_record_fields(self):
        record = RENDER.render(RECORD_ID, self.results(), PROV, "a note")
        self.assertEqual(list(CMT.mismatches(record)), [])
        for field in ("- **Record ID**: `" + RECORD_ID + "`", "- **Claim**: issue #781", "- **Netlist provenance**",
                      "Working tree clean at run time.", "- **Corner matrix run**", "- **Note**: a note",
                      "## Decks", "## Assumptions and limits", "## Verdicts",
                      "## 1. The analog pad cell's leakage (`pad_leak`)", "## 2. What the test switch sees during a "
                      "program pulse (`sw_off`)", "## 3. The on-die gate with every enable held high (`sw_held`)",
                      "## 4. The test path's own series resistance and floor (`path_sch`, `path_pex`)",
                      "- **Supersedes**: (none)", "klt-sim-x", "runner klt `0.9.0`", "pad_leak**: pass, 135 simulated units",
                      "sw_off**: pass, 225 simulated units", "path_pex**: pass, 225 simulated units",
                      f"`manifests/artifacts/run3-test-path-{RECORD_ID}.manifest.json`"):
            self.assertIn(field, record)
        self.assertNotIn("{dirty}", record)
        self.assertNotIn("n/a", record)
        self.assertIn("Rating assumption of the test switch: `nfet_06v0`, the 6 V tier applied to every terminal pair (",
                      record)
        self.assertIn("nothing here relaxes a limit.", record)
        self.assertIn("### path_sch", record)
        self.assertIn("### path_pex", record)
        pad = record[record.index("## 1. The analog pad cell"):record.index("## 2. What the test switch sees")]
        self.assertIn("| typical | < 1e-15 | < 1e-15 | 5.00e-11 |", pad)
        self.assertIn("| ff | < 1e-15 | < 1e-15 | 5.50e-11 |", pad)
        self.assertIn("| ss | < 1e-15 | < 1e-15 | 5.00e-11 |", pad)
        self.assertIn("| D2, pad to DVSS (`diode_nd2ps_06v0`, m=4, area 150 um^2) | < 1e-15 | < 1e-15 | 9.00e-11 |", pad)
        self.assertIn("| D3, DVDD to pad (`diode_pd2nw_06v0`, m=4, area 150 um^2) | < 1e-15 | < 1e-15 | 4.00e-11 |", pad)
        self.assertIn("63x that current, and at most < 1e-15 at 27 C and below, 0.000x it.", pad)
        off = record[record.index("## 2. What the test switch sees"):record.index("## 3. The on-die gate")]
        self.assertEqual(off.count("### sw_off at VPP = "), 5)
        self.assertIn("| MTSW (force) | 6.100 | 6.000 | 6.000 | yes: pg | " + FIRST + " |", off)
        self.assertIn("| MNSW (sense) | 6.100 | 6.000 | 6.000 | yes: pg | " + FIRST + " |", off)
        self.assertIn("| MPSW (protected pad) | 0.000 | 0.000 | 0.000 | no | " + FIRST + " |", off)
        self.assertIn("| array_3x3 XPC_1 (selected column) | 3.000 | 4.000 | 6.000 | no | " + FIRST + " |",
                      off[off.index("### sw_off at VPP = 6 V"):off.index("### sw_off at VPP = 9.5 V")])
        self.assertIn("| read_leg XMSW (the bit line's own) | 10.100 | 10.000 | 10.000 | yes: pg, po, pb | " + FIRST + " |",
                      off[off.index("### sw_off at VPP = 10 V"):])
        self.assertIn("| array_3x3 XPC_1 (selected column) | 3.000 | 4.000 | 10.000 | yes: pb | " + FIRST + " |",
                      off[off.index("### sw_off at VPP = 10 V"):])
        self.assertIn("the test-path switches reach 10.100 V and the bit line's own switches 10.100 V", off)
        self.assertIn("| 9.85 | 1.00e-09 | 1.00e-09 | 1.00e-09 | " + FIRST + " |", off)
        held = record[record.index("## 3. The on-die gate"):record.index("## 4. The test path's own")]
        self.assertIn("| 6 | 0.010 (`T`) | 1.00e-09 | 1.00e-09 | 1.00e-09 | yes |", held)
        self.assertIn("| 10 | 0.010 (`T`) | 1.00e-09 | 1.00e-09 | 1.00e-09 | yes |", held)
        self.assertIn("the gate holds every switch off through the pulse at every rung.", held)
        self.assertIn("| 10 | 10.000 | 3.300 | 1.00e-12 | 1.00e-12 | 1.00e-12 | 1.00e-07 |", held)
        path = record[record.index("## 4. The test path's own"):]
        self.assertEqual(path.count("| range over process and VDD | 1.00e-12 .. 1.00e-12 | 1.00e-12 .. 1.00e-12 | "
                                   "1.00e-12 .. 1.00e-12 |"), 1)
        self.assertIn("| range over process and VDD | 2.00e-12 .. 2.00e-12 | 2.00e-12 .. 2.00e-12 | 2.00e-12 .. 2.00e-12 |",
                      path)
        self.assertIn("| at the force node (A) | 1.00e-12 .. 1.00e-12 | 1.00e-12 .. 1.00e-12 |", path)
        self.assertIn("| through the protected pad (A) | 2.50e-13 .. 2.50e-13 |", path)
        self.assertIn("| through the sense pad (A) | 1.25e-13 .. 1.25e-13 |", path)
        self.assertIn("| force switch alone (BLG_I returned through an ammeter) | 400 .. 400 |", path)

    def test_the_route_table_and_the_floor_by_temperature(self):
        section = "\n".join(RENDER.path_section(self.results()))
        self.assertEqual(list(CMT.mismatches("# t\n\n" + section)), [])
        self.assertIn("| force switch alone (BLG_I returned through an ammeter) | 400 | 420 | 20 |", section)
        self.assertIn("| rung 3: 2 x 100 um, nominal 100 kohm | 100000 | 105000 | 5000 |", section)
        self.assertIn("Floor at the same corner: 1.00e-12 (schematic), 2.00e-12 (extracted).", section)
        self.assertEqual(section.count("### path_"), 2)
        self.assertIn("### path_pex", section)

    def test_dirty_and_partial_records_say_so(self):
        record = RENDER.render(RECORD_ID, {"pad_leak": self.results()["pad_leak"]}, {**PROV, "dirty": True},
                               None, complete=False)
        self.assertIn("Working tree dirty at run time.", record)
        self.assertEqual(record.count("not run in this record."), 4)
        self.assertEqual(list(CMT.mismatches(record)), [])


class Committed(unittest.TestCase):
    def test_the_committed_records_are_well_formed_and_keep_their_verdicts(self):
        records = sorted((EXP / "records").glob("*.md"))
        if not records:
            self.skipTest("no committed record yet")
        for path in records:
            text = path.read_text()
            self.assertEqual(list(CMT.mismatches(text)), [], path.name)
            self.assertTrue(text.startswith(f"# sim/run3-test-path record `{path.stem}`"))
            self.assertIn(f"- **Record ID**: `{path.stem}`", text)
            self.assertIn("- **Supersedes**: (none)", text)
            self.assertIn("## Verdicts", text)
            self.assertNotIn("{dirty}", text)
            self.assertNotIn("n/a", text)
            self.assertTrue((EXP / "netlist-snapshots" / f"{path.stem}.spice").is_file())
            manifest = ROOT / "manifests" / "artifacts" / f"run3-test-path-{path.stem}.manifest.json"
            self.assertTrue(manifest.is_file(), manifest.name)
            entries = json.loads(manifest.read_text())["entries"]
            self.assertTrue(entries)
            self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", e["sha256"]) and e["size"] > 0 for e in entries))
            self.assertTrue(any(e["name"].endswith("run-provenance.json") for e in entries))
            self.assertTrue(any(e["name"].endswith("sw_held/report.json") for e in entries))
            left = EXP / "corners" / path.stem
            self.assertEqual([q for q in left.rglob("*") if q.is_file() and ".work" not in q.parts] if left.exists() else [],
                             [])                                             # the store holds the only copy


class Facade(unittest.TestCase):
    def test_dir_lists_the_library_surface(self):
        listing = dir(RE)
        for name in ("SWITCHES", "plan", "build", "request", "render", "verdicts", "provenance", "stage", "submit",
                     "extraction_copy", "peak"):
            self.assertIn(name, listing)
        for name in HOOKS:                                   # what sim/harness/deck_runner.py calls on the driver
            self.assertIn(name, listing)

    def test_library_names_resolve_live(self):
        self.assertIs(RE.M, M)
        self.assertIs(RE.DECKS, DECKS)
        self.assertIs(RE.RENDER, RENDER)
        self.assertEqual(RE.SWITCH_LIMIT_V, 6.0)


if __name__ == "__main__":
    unittest.main()
