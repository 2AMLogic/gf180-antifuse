"""Offline checks for the compact macro periphery and top (issue #932)."""

import contextlib
import copy
import gzip
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness import corners, deck_runner, klt, pdk, report  # noqa: E402
from harness.modload import load_module

bench = load_module(ROOT / "sim/compact-macro-periphery/run_experiment.py", "compact_periphery")
record = load_module(ROOT / "sim/compact-macro-periphery/record.py", "compact_periphery_record")
check = load_module(ROOT / "design/compact_macro/check_periphery.py", "compact_check")
GEN = ROOT / "design/compact_macro/gen_compact_periphery.py"
VARIANT = "/models/gf180mcuD"
TOP_PORTS = (["VDD", "VSS", "VPP"] + [f"A_{i}" for i in range(9)] + [f"B_{i}" for i in range(5)] +
             ["PROG", "RD", "BUSY"] + [f"DOUT_{i}" for i in range(22)])


def corner(process, temp, vdd, vpp, values, status="pass"):
    measurements = [{"name": n, "value": v, "status": "pass" if v is not None else "fail"} for n, v in values.items()]
    return {"process": process, "temperature_c": temp, "supply_v": {"vdd": vdd, "vpp": vpp}, "status": status,
            "measurements": measurements, "diagnostics": []}


def passing_values():
    """Every measurement of the deck at a value that passes every check."""
    body, request, limits = bench.deck("typical", VARIANT, "local", [27])
    values = {m["name"]: 0.0 for m in request["measurements"]}
    values.update({name: 1.0 for name, lim in limits.items() if lim is not None and lim >= 4.0})
    values.update({"trd_1": 3e-6, "tbry_r": 5e-9, "tbry_p": 5e-9, "trel": 2.6e-6, "sel_rise": 500e-9,
                   "sel_fall": 330e-9, "sel_ddt_max": 5e6, "sel_ddt_min": -3e6, "sel_before": 0.0,
                   "sello_min_pulse": 0.02, "pl_pulse": 8.4,
                   "busy_min_pulse": 3.2, "pl_rel": 0.0, "bl_pulse": 0.0, "inh_min": 2.6,
                   "ox_sel_pre": 8.5, "ox_peer_pre": 6.9, "pl_idle": 0.01, "pl_u_max": 0.07, "wl_idle": 0.0,
                   "pl_ign1": 0.0, "busy_ign1": 0.0, "rdg_pulse": 0.0, "busy_bvalid": 0.0, "pl_bvalid": 0.0,
                   "busy_skew0": 0.0, "pl_skew0": 0.0, "pl_skew2": 0.0, "xlok1": 0.0, "xlok2": 0.0,
                   "dall_max_1": 0.0, "dout5_3": 3.3, "doth_max_3": 0.0, "dnew_max_4": 0.0, "tdout_rise": 5e-9, "tdout_fall": 5e-9, "busy_ign0": 0.0, "pl_ign0": 0.0, "pl_again": 0.0,
                   "psel_again": 0.0, **{f"tbry_{k}": 5e-9 for k in range(1, 8)},
                   "rowsel_min": 3.3, "gsel_min": 3.3,
                   "bitsel_min": 3.3, "dout5_5": 3.3,
                   "doth_max_5": 0.0, "dout5_6": 0.0, "doth_max_6": 0.0, "dout5_8": 3.3, "doth_max_8": 0.0,
                   "busy_skew2": 3.3, "lat_open_r": 3e-9, "lat_close_r": 11e-9, "lat_open_p": 3e-9,
                   "lat_close_p": 11e-9})
    for k in range(2, len(bench.RD_EDGES) + 1):
        values[f"trd_{k}"] = 3e-6
    return request, limits, values


class Design(unittest.TestCase):
    def test_generator_reproduces_the_committed_sources(self):
        out = subprocess.run([sys.executable, "-I", str(GEN), "--check"], capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_structure_check_passes_and_reads_the_records(self):
        check.failures.clear()
        self.assertEqual(check.main(), 0, check.failures)
        self.assertEqual((ROOT / "design/netlists/compact_macro.spice").read_text().splitlines()[3].split()[2:],
                         TOP_PORTS)
        bias = (ROOT / "spec/compact-macro-bias-decision.md").read_text()
        self.assertIn("Three equal 80 sections", bias)
        self.assertIn("three 40 sections", bias)
        self.assertIn("One global string of four 300 sections", bias)

    def test_structure_check_catches_a_shared_plate_and_a_bad_decode(self):
        text = (ROOT / "design/netlists/compact_periphery.spice").read_text()
        self.assertEqual(check.main(), 0, check.failures)
        rows = text.splitlines()
        hit = next(i for i, ln in enumerate(rows) if ln.startswith("Xwd_0_1 "))
        rows[hit] = rows[hit].replace(" PL_0_1 ", " PL_0_0 ")
        check.cache.clear()
        check.failures.clear()
        original = check.read
        check.read = lambda name: "\n".join(rows) if name == "compact_periphery" else original(name)
        try:
            self.assertEqual(check.main(), 1)
            self.assertTrue(any("share a plate" in f for f in check.failures), check.failures)
        finally:
            check.read = original
        dec = original("compact_decode").splitlines()
        hit = next(i for i, ln in enumerate(dec) if ln.startswith("Xn_row_7 "))
        dec[hit] = dec[hit].replace(" P0B_7 ", " P0B_6 ")
        check.cache.clear()
        check.failures.clear()
        check.read = lambda name: "\n".join(dec) if name == "compact_decode" else original(name)
        try:
            self.assertEqual(check.main(), 1)
            self.assertTrue(any("decodes to rows" in f for f in check.failures), check.failures)
        finally:
            check.read = original
            check.cache.clear()

    def test_structure_check_catches_swapped_decode_outputs_and_a_floating_bulk(self):
        original = check.read

        def swapped(text):
            rows = text.splitlines()
            hit = next(i for i, ln in enumerate(rows) if ln.startswith("Xdec "))
            end = hit + 1
            while end < len(rows) and rows[end].startswith("+"):
                end += 1
            card = " ".join([rows[hit]] + [ln[1:] for ln in rows[hit + 1:end]]).split()
            a, b = card.index("GSEL_2"), card.index("GSEL_5")
            card[a], card[b] = card[b], card[a]
            return "\n".join(rows[:hit] + [" ".join(card)] + rows[end:])

        for block, edit, message in (
                ("compact_periphery", swapped, "the decode's GSEL_2 drives GSEL_5"),
                ("compact_macro", lambda t: re.sub(r"(?m)^(Xarr[\s\S]*?)\bVSS\b(?=(?:\n\+)?[^\n]*compact_array)",
                                                   r"\1VB", t), "VB is not tied to VSS")):
            check.cache.clear()
            check.failures.clear()
            check.read = lambda name, block=block, edit=edit: edit(original(name)) if name == block else original(name)
            try:
                self.assertEqual(check.main(), 1, block)
                self.assertTrue(any(message in f for f in check.failures), check.failures)
            finally:
                check.read = original
                check.cache.clear()

    def test_an_ignored_edge_cannot_open_the_address_latches(self):
        ctl = (ROOT / "design/netlists/compact_control.spice").read_text()
        self.assertIn("\nXn_aen VDD VSS ENLB BUSY_I AEN cm_nor2", ctl)
        for k in range(9):
            self.assertIn(f"\nXlat_A_{k} VDD VSS A_{k} AEN AENB LA_{k} cm_dlat", ctl)
        self.assertIn("\nXlat_IGN_R VDD VSS IGN_R ENL ENLB LIGN_R cm_dlat", ctl)
        for x in "PR":                  # nothing is accepted while the latches are still moving
            self.assertIn(f"\nXn_gate{x.lower()} VDD VSS ACC_{x}B ENL ACC_{x} cm_nor2", ctl)
        body, _, _ = bench.deck("typical", VARIANT, "local", [27])
        self.assertIn(" 37.8u 0 37.805u 1 ", next(ln for ln in body.splitlines() if ln.startswith("Vrd rd ")))

    def test_structure_check_catches_swapped_address_pins_and_an_undrawable_mim(self):
        original = check.read

        def swapped(text):
            out = re.sub(r"(?m)^Xctl [^\n]*(\n\+[^\n]*)*",
                         lambda m: re.sub(r"\bA_([01])\b", lambda a: f"A_{1 - int(a[1])}", m[0]), text)
            self.assertNotEqual(out, text)
            return out

        for block, edit, message in (
                ("compact_periphery", swapped, "the control's A_0 is on A_1"),
                ("cm_bit", lambda t: t.replace("c_length=5u", "c_length=1u"), "outside the MIM rule")):
            check.cache.clear()
            check.failures.clear()
            check.read = lambda name, block=block, edit=edit: edit(original(name)) if name == block else original(name)
            try:
                self.assertEqual(check.main(), 1, block)
                self.assertTrue(any(message in f for f in check.failures), check.failures)
            finally:
                check.read = original
                check.cache.clear()

    def test_a_drifted_netlist_does_not_consume_the_record_id(self):
        warning = "committed netlists changed since the run: ['x.spice']"
        with mock.patch.object(record, "load", return_value=({}, [], [warning])), \
                mock.patch.object(record, "render", return_value=""), \
                mock.patch.object(record.report, "write_once") as write, \
                mock.patch.object(sys, "argv", ["record.py", "x", "--publish"]):
            self.assertEqual(record.main(), 1)
        write.assert_not_called()

    def test_slew_stage_and_state_bit_are_built_as_designed(self):
        slew = (ROOT / "design/netlists/cm_slew.spice").read_text()
        self.assertEqual(slew.count("L=32u"), 2)                     # two 32 um NMOS in series
        self.assertIn("L=16u", slew)
        self.assertIn("cap_mim_2f0_m4m5_noshield c_width=5u c_length=10u", slew)   # 100 fF
        bit = (ROOT / "design/netlists/cm_bit.spice").read_text()
        self.assertIn("Xq VDD VSS NB Q cm_inv", bit)                  # Q is the storage node, buffered
        ctl = (ROOT / "design/netlists/compact_control.spice").read_text()
        for name in ("Xbit_pact", "Xbit_ract", "Xbit_pendp", "Xbit_pendr", "Xbit_rel1", "Xbit_end"):
            self.assertIn(f"\n{name} ", ctl)
        self.assertEqual(sum(ln.startswith("Xi_pdp") for ln in ctl.splitlines()), bench_edge_stages())
        self.assertIn("XRsello ", ctl)


def bench_edge_stages():
    return 40


class Deck(unittest.TestCase):
    def setUp(self):
        self.body, self.request, self.limits = bench.deck("typical", VARIANT, "batch", [27, 125])

    def test_request_covers_the_corners_grid_and_zips_the_supplies(self):
        grid = self.request["corners"]
        self.assertEqual(grid["process"][0]["sections"], ["typical", "moscap_typical", "res_typical", "diode_typical"])
        self.assertEqual(grid["temperature_c"], [27, 125])
        self.assertEqual(grid["supply_v"], {"vdd": [3.0, 3.0, 3.6, 3.6, 3.3], "vpp": [8.09, 8.75, 8.09, 8.75, 8.5]})
        self.assertEqual(len(bench.planned(self.request)), 10)
        self.assertEqual(self.request["analysis"], {"kind": "tran", "args": "10n 112u"})
        self.assertEqual(self.request["options"]["require_pdk_match"], True)
        self.assertEqual(self.request["netlist"], "body.spice")

    def test_every_committed_block_is_instantiated_once_where_meant(self):
        lines = self.body.splitlines()
        for inst, block in (("Xctl", "compact_control"), ("Xdec", "compact_decode"), ("Xcas", "compact_cas"),
                            ("Xpd_s", "compact_predecoder"), ("Xpd_u", "compact_predecoder"),
                            ("Xwd_s", "compact_word_driver"), ("Xwd_u", "compact_word_driver"),
                            ("Xbl_s", "compact_bl_driver"), ("Xbl_i", "compact_bl_driver"),
                            ("Xbl_o", "compact_bl_driver"), ("Xbl_oi", "compact_bl_driver"),
                            ("Xbank", "compact_sense")):
            found = [ln for ln in lines if ln.startswith(inst + " ")]
            self.assertEqual(len(found), 1, inst)
            self.assertTrue(found[0].endswith(" " + block), found[0])
        for sub in bench.NETLISTS:
            self.assertIn(f'.include "{sub}.spice"', lines)
        self.assertEqual(sum(ln.startswith("Xoffsw_") for ln in lines), 12)   # 6 off switches beside 2 drivers per live SIN
        self.assertEqual(sum(ln.startswith("Ecopy") for ln in lines), 20)     # the other bits follow slice 0's sin_i
        bank = next(ln for ln in lines if ln.startswith("Xbank ")).split()
        self.assertEqual(bank[1], "sin_i")

    def test_the_selected_word_and_column_are_the_records_addresses(self):
        lines = self.body.splitlines()
        pd = next(ln for ln in lines if ln.startswith("Xpd_s "))
        self.assertIn(f" rowsel_{bench.R_SEL} ", pd)                 # row = A[8:3]
        self.assertIn(" gsel_4 gsel_5 gsel_6 gsel_7 ", pd)           # block 1 holds groups 4 to 7
        wd = next(ln for ln in lines if ln.startswith("Xwd_s "))
        self.assertIn(f" sel_s_{bench.G_SEL - 4} ", wd)              # its second group
        bl = next(ln for ln in lines if ln.startswith("Xbl_s "))
        self.assertIn(f" gsel_{bench.G_SEL} bitsel_{bench.B_SEL} ", bl)
        self.assertEqual(bench.A_PROG, bench.R_SEL * 8 + bench.G_SEL)
        self.assertIn(" wl pl compact_word_driver", wd)
        self.assertIn("Xbit cn wl bl 0", "\n".join(lines))           # the addressed cell on that word line

    def test_both_read_words_have_a_bit_line_path_to_the_sense_inputs(self):
        lines = self.body.splitlines()
        for group in (bench.G_SEL, bench.G_OFF):
            sins = sorted(ln.split()[-2] for ln in lines
                          if ln.startswith("Xbl_") and f" gsel_{group} " in ln)
            self.assertEqual(sins, ["sin_i", "sin_sel"], group)

    def test_the_simultaneous_request_raises_both_strobes(self):
        lines = self.body.splitlines()
        for source in ("Vrd rd ", "Vprog prog "):
            card = next(ln for ln in lines if ln.startswith(source))
            self.assertIn(" 97u 0 97.005u 1 ", card, source)

    def test_replicas_and_supply_senses(self):
        lines = self.body.splitlines()
        for card in ("Vufeed vpp urail 0", "Fbank vpp 0 Vufeed 509", "Vucasg cas ucasg 0", "Fcas cas 0 Vucasg 509",
                     "Vfeed vpp srail 0", "Vbleeder vpp casvpp 0",
                     "Btotal total 0 V='i(vfeed)+510*i(vufeed)+i(vbleeder)'", "Fpeer pl 0 Vpeerpl 20",
                     "Fcol bl 0 Vcolbl 62", "Cblcap bl 0 300f"):
            self.assertIn(card, lines)
        self.assertIn(f"Vgfil gfil 0 PWL(0u 0 37.5u 0 37.51u {1 / bench.RF_TAIL:g})", lines)

    def test_the_interlock_and_dout_probes(self):
        lines = self.body.splitlines()
        self.assertIn("Bxlok1 xlok1 0 V='v(pl)>1 ? v(rdg) : 0'", lines)
        self.assertIn("Bxlok2 xlok2 0 V='v(rdg)>1 ? v(prel) : 0'", lines)
        self.assertTrue(any(ln.startswith("Bdall dall 0 V=") and ln.count("v(dout_") == 22 for ln in lines))
        self.assertTrue(any(ln.startswith("Bdoth doth 0 V=") and "v(dout_5)" not in ln for ln in lines))

    def test_measurements_carry_the_screens_and_the_delay_on_both_clauses(self):
        spice = {m["name"]: m["spice"] for m in self.request["measurements"]}
        self.assertEqual(self.limits["wd_s_Mshift_ds"], 10.0)
        self.assertEqual(self.limits["wd_s_Mshift_gs"], 4.0)
        self.assertEqual(self.limits["wd_s_Rfeedr2_bc"], 6.0)
        self.assertEqual(bench.PROTOCOL_MAX["pl_idle"], 0.3)
        self.assertFalse(set(bench.PROTOCOL_MAX) & set(self.limits))      # protocol levels are not device screens
        for key in ("cell_bit_rev", "cell_ibit_gdrev"):
            self.assertEqual(self.limits[key], 4.0)
        self.assertNotIn("castop_v", self.limits)                    # the MIM has no screen
        self.assertEqual(self.limits["s_sel_MNO_ds"], 6.0)
        for name in ("trd_1", "trd_7", "trel", "tbry_p", "lat_close_r", "sel_rise"):
            self.assertEqual(spice[name].count("TD="), 2, spice[name])
        self.assertIn("MAX v(cas_Ccastop0_ab)", spice["castop_v"])
        self.assertIn("MAX v(cas_Ccasbot_ab)", spice["casbot_v"])

    def test_supplies_are_named_for_klt_and_start_at_zero(self):
        lines = self.body.splitlines()
        self.assertIn("Vdd vddraw 0 DC 3.3", lines)                  # the supply_v key is `vdd`
        self.assertIn("Vpp vppraw 0 DC 8.5", lines)                  # and `vpp`
        self.assertIn("Vpup pup 0 PWL(0u 0 2u 1)", lines)
        self.assertIn("Srail drive vpp connected 0 connect", lines)  # VPP floating


class Grading(unittest.TestCase):
    def request(self):
        request, limits, values = passing_values()
        return request, limits, values

    def result(self, values_by_corner):
        return {"corners": [corner(*c) for c in values_by_corner], "environment": {}}

    def test_a_passing_corner(self):
        request, limits, values = self.request()
        rows = bench.decode(request, limits, self.result([("typical", 27, 3.3, 8.5, values)]), "local")
        self.assertEqual([r["status"] for r in rows], ["missing"] * 4 + ["pass"])

    def test_every_planned_corner_stays_with_missing_ones(self):
        request, limits, values = self.request()
        rows = bench.decode(request, limits, self.result([("typical", 27, 3.3, 8.5, values)]), "local")
        self.assertEqual([r["status"] for r in rows], ["missing"] * 4 + ["pass"])   # (3.3, 8.5) is planned last

    def test_over_fail_and_incomplete(self):
        request, limits, values = self.request()
        over = dict(values, wd_s_Mshift_ds=10.5)
        failed = dict(values, dout5_3=0.0)
        broken = dict(values, trd_1=15.5e-6)
        fast = dict(values, sel_fall=100e-9)
        incomplete = dict(values, pl_pulse=None)
        request["corners"]["process"] = [{"name": "typical", "sections": []}]
        rows = bench.decode(request, limits, self.result([
            ("typical", 27, 3.0, 8.09, over), ("typical", 27, 3.0, 8.75, failed), ("typical", 27, 3.6, 8.09, broken),
            ("typical", 27, 3.6, 8.75, fast), ("typical", 27, 3.3, 8.5, incomplete)]), "local")
        self.assertEqual([r["status"] for r in rows], ["over", "fail", "fail", "fail", "incomplete"])
        self.assertEqual(rows[0]["over"], ["wd_s_Mshift_ds"])
        self.assertIn("the programmed bit did not read 1 after the pulse", rows[1]["failed"])
        self.assertTrue(any("15 us" in f for f in rows[2]["failed"]))
        self.assertTrue(any("under 200 ns" in f for f in rows[3]["failed"]))

    def test_a_busy_fall_before_its_rise_and_a_late_dout_fail(self):
        _, _, values = self.request()
        for name, value in (("trd_7", -0.11e-6), ("tbry_3", -1e-9), ("trel", -1e-6), ("trel", 5.5e-6),
                            ("tdout_fall", 250e-9)):
            broken = [n for n, bad in bench.electrical(dict(values, **{name: value}), 3.3, 8.5) if bad]
            self.assertEqual(len(broken), 1, (name, broken))

    def test_dout_moving_with_or_after_busy_passes(self):
        _, _, values = self.request()
        for lead in (0.0, -1e-9):
            moved = dict(values, tdout_rise=lead, tdout_fall=lead)
            self.assertEqual([n for n, bad in bench.electrical(moved, 3.3, 8.5) if bad], [], lead)

    def test_a_disabled_inhibit_and_a_missing_program_handshake_fail(self):
        _, _, values = self.request()
        for changes, message in (
                ({"inh_min": 0.0, "ox_peer_pre": 8.5}, "not inhibited"),
                ({"ox_peer_pre": 8.5}, "oxide bias"),
                ({"bl_pulse": 2.0}, "not returned"),
                # BUSY dead during the pulse: both edges come from the next read.
                ({"tbry_p": 12e-6, "trel": 11.7e-6, "busy_min_pulse": 0.0}, "rise then fall for the program pulse")):
            broken = [n for n, bad in bench.electrical(dict(values, **changes), 3.3, 8.5) if bad]
            self.assertTrue(any(message in n for n in broken), (changes, broken))

    def test_a_batch_worker_without_an_attested_model_is_unverified(self):
        request, limits, values = self.request()
        stamp = {"pdk_stamp_comparison": {"status": "match"}}
        for models, expected in ((None, "unverified"), ({"status": "not_comparable"}, "unverified"),
                                 ({"status": "mismatch"}, "unverified"), ({"status": "match"}, "pass")):
            result = self.result([("typical", 27, 3.3, 8.5, values)])
            entry = {"worker_environment": stamp, "models_lib_comparison": models}
            result["environment"] = {"remote": {"fleet": [entry]}}
            rows = bench.decode(request, limits, result, "batch")
            self.assertEqual(rows[-1]["status"], expected, models)

    def test_structure_check_holds_every_control_pin_and_the_busy_capture(self):
        original = check.read
        for block, edit, message in (
                ("compact_periphery", lambda t: re.sub(r"(?m)^(Xctl [^\n]*) RDY ", r"\1 VSS ", t),
                 "the control's RDY is on VSS"),
                ("compact_control", lambda t: t.replace("LBUSY SEEN_R IGN_PN", "BUSY SEEN_R IGN_PN"),
                 "does not take the captured BUSY")):
            check.cache.clear()
            check.failures.clear()
            check.read = lambda name, block=block, edit=edit: edit(original(name)) if name == block else original(name)
            try:
                self.assertEqual(check.main(), 1, block)
                self.assertTrue(any(message in f for f in check.failures), check.failures)
            finally:
                check.read = original
                check.cache.clear()

    def test_a_repeated_corner_is_refused(self):
        request, limits, values = self.request()
        with self.assertRaises(ValueError):
            bench.decode(request, limits, self.result([("typical", 27, 3.3, 8.5, values),
                                                       ("typical", 27, 3.3, 8.5, values)]), "local")

    def test_an_unverified_batch_keeps_its_corners_without_values(self):
        request, limits, values = self.request()
        result = self.result([("typical", 27, 3.3, 8.5, values)])
        result["environment"] = {"remote": {"fleet": [{"worker_environment": {"pdk_stamp_comparison": {"status": "mismatch"}}}]}}
        rows = bench.decode(request, limits, result, "batch")
        self.assertEqual(rows[0]["status"], "unverified")
        self.assertNotIn("values", rows[0])


class Record(unittest.TestCase):
    def test_render_names_every_planned_corner_and_the_extremes(self):
        request, limits, values = passing_values()
        fast = dict(values, trd_1=1.5e-6, sel_rise=300e-9, sel_fall=250e-9)
        request["corners"]["temperature_c"] = [27, 125]
        request["corners"]["process"] = [{"name": "typical", "sections": []}]
        rows = bench.decode(request, limits, {"corners": [corner("typical", 27, 3.3, 8.5, values),
                                                            corner("typical", 125, 3.6, 8.75, fast)],
                                               "environment": {}}, "local")
        rows = [{**r, "process": ("ff" if r["temp"] == 125 else r["process"])} for r in rows]
        prov = {"run": "x", "backend": "batch", "klt": "k", "revision": "r" * 40, "driver": "d" * 64, "dirty": False,
                "processes": ["typical"], "models": {}, "netlists": {}, "supplies": bench.SUPPLIES,
                "temperatures_c": [27, 125], "variant_dir": VARIANT}
        text = record.render(prov, rows, [])
        self.assertIn("| pass | 2 |", text)
        over = [{**r, "status": "over"} if "values" in r else r for r in rows]
        self.assertIn("0 of %d planned corners pass every check. The claims below are not established." % len(over),
                      record.render(prov, over, []))
        self.assertIn("| `t_RD` read 1 | 1.50 | ff 125 °C 3.6/8.75 V | 3.00 | typical 27 °C 3.3/8.5 V |", text)
        self.assertIn("| typical 27 °C 3/8.09 V | missing |", text)
        self.assertIn("| `t_REL`, PROG fall to `BUSY` low | 2.60 |", text)
        self.assertIn("| typical 27 °C 3.3/8.5 V | pass |", text)
        self.assertIn("| Tightest pair |", text)
        self.assertNotIn("Supersedes", text)
        self.assertNotIn("rebuilt", text)
        noted = record.render({**prov, "supersedes": "`old`.", "reconstructed": True}, rows, [])
        self.assertIn("Supersedes `old`.", noted)
        self.assertIn("`provenance.json` was rebuilt on the collecting host", noted)

    def test_the_reducer_releases_each_parsed_report_once_it_is_decoded(self):
        _, _, values = passing_values()
        processes, temps = ["typical", "ff", "ss"], [27]
        stamps = {"remote": {"worker_environment": {"pdk_stamp_comparison": {"status": "match"}},
                             "models_lib_comparison": {"status": "match"}}}
        prov = {"run": "x", "backend": "batch", "klt": "k", "revision": "r" * 40, "driver": "d" * 64, "dirty": False,
                "processes": processes, "models": {}, "netlists": {}, "supplies": bench.SUPPLIES,
                "temperatures_c": temps, "variant_dir": VARIANT}
        live, held = [], []                         # the parsed reports not yet released; their count when sampled

        class Report(dict):
            """A parsed report that says when it is released."""

            def __init__(self, data):
                super().__init__(data)
                live.append(None)

            def __del__(self):
                live.pop()

        read_json, render = record.read_json, record.render

        def read(path):
            data = read_json(path)
            if path.name != "report.json.gz":
                return data
            held.append(len(live))                  # the reports still held as this one arrives
            return Report(data)

        def rendering(*args):
            held.append(len(live))                  # and the ones held through rendering
            return render(*args)

        with tempfile.TemporaryDirectory() as tmp:
            for process in processes:
                directory = Path(tmp) / ".work" / "x" / f"top-{process}"
                directory.mkdir(parents=True)
                _, staged, _ = bench.deck(process, VARIANT, "batch", temps, max_workers=bench.BATCH_WORKERS)
                (directory / "request.json").write_text(json.dumps(staged))
                with gzip.open(directory / "report.json.gz", "wt") as fh:
                    json.dump({"corners": [corner(process, t, vdd, vpp, values) for t in temps
                                           for vdd, vpp in bench.SUPPLIES], "environment": stamps}, fh)
            (Path(tmp) / ".work" / "x" / "provenance.json").write_text(json.dumps(prov))
            output = io.StringIO()
            with mock.patch.object(record, "HERE", Path(tmp)), mock.patch.object(record, "read_json", read), \
                    mock.patch.object(record, "render", rendering), \
                    mock.patch.object(sys, "argv", ["record.py", "x"]), contextlib.redirect_stdout(output):
                code = record.main()
        text = output.getvalue()
        self.assertEqual(code, 0, text)
        self.assertEqual(held, [0, 0, 0, 0])        # three reports read, then the render
        self.assertIn("15 of 15 planned corners pass every check.", text)
        for process in processes:
            self.assertIn(f"| {process} 27 °C 3.3/8.5 V | pass | 3.00 | 3.00 | 2.60 | 500 | 330 |", text)

    def test_record_says_when_the_committed_netlists_changed(self):
        request, limits, values = passing_values()
        rows = bench.decode(request, limits, {"corners": [corner("typical", 27, 3.3, 8.5, values)],
                                               "environment": {}}, "local")
        prov = {"run": "x", "backend": "batch", "klt": "k", "revision": "r" * 40, "driver": "d" * 64, "dirty": True,
                "processes": ["typical"], "models": {}, "netlists": {}, "supplies": bench.SUPPLIES,
                "temperatures_c": [27], "variant_dir": VARIANT}
        text = record.render(prov, rows, ["committed netlists changed since the run: ['compact_control.spice']"])
        self.assertIn("**changed since**", text)
        self.assertIn("the tree was dirty", text)


DIAGNOSTIC = "exit 1 (stand-in fleet)"
#: What klt reports of a batch job whose worker ran the submitter's PDK and model bytes.
ATTESTED = {"backend": {"resolved": "batch"},
            "remote": {"fleet": [{"job_id": "job-1", "models_lib_comparison": {"status": "match"},
                                  "worker_environment": {"pdk_stamp_comparison": {"status": "match"}}}]}}


class SerialPool:
    """One process at a time, in the order given."""

    def __init__(self, workers):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def map(self, campaign, jobs):
        return [campaign(job) for job in jobs]


class Dispatch(unittest.TestCase):
    """The driver against a stand-in fleet and a clock that reads what it is told, then the reducer on what it staged.

    Every deck goes through ``deck_runner.submit_and_persist``; its own policy is
    checked in sim/harness/tests/test_deck_runner.py. Here: what the driver
    stages around it, the bytes each fleet reply leaves, the run's exit code
    and the corners the reducer then counts.
    """

    START, BUDGET = 1000.0, 60.0
    DEADLINE = START + BUDGET
    #: The clock of a one-deck run: the run's start, the deck's turn, then the retry budget's read with 3 s left.
    SENT = (START, DEADLINE - 1, DEADLINE - 3)
    SPENT = {"error": None, "diagnostic": "submit budget spent before this request was sent"}

    @classmethod
    def setUpClass(cls):
        _, _, cls.values = passing_values()
        cls.netlists = {f"{sub}.spice": (bench.NETLIST_DIR / f"{sub}.spice").read_bytes() for sub in bench.NETLISTS}

    def report(self, path, status="pass", keep=None, changed=None, **extra):
        """A batch report of the request staged at ``path``: every planned corner passing, unless told otherwise.

        ``keep`` is the planned corners reported, by position (default all);
        ``changed`` replaces readings of the first; ``status`` is klt's own.
        """
        request = json.loads(path.read_text())
        values = {m["name"]: self.values[m["name"]] for m in request["measurements"]}
        rows = [corner(*key, dict(values, **(changed or {})) if i == 0 else values)
                for i, key in enumerate(bench.planned(request)) if keep is None or i in keep]
        return {"status": status, "corners": rows, "environment": ATTESTED, **extra}

    @staticmethod
    def staged(process):
        """``(body, request)`` as the driver builds them for one process of a 27 °C batch run."""
        body, request, _ = bench.deck(process, Path(VARIANT), "batch", [27], max_workers=bench.BATCH_WORKERS)
        return body, request

    def campaign(self, reply, reads=SENT, processes=None):
        """Run at 27 °C (``processes`` default the driver's own). ``reads`` is the clock, in order; the fleet
        answers ``(reply(request path), DIAGNOSTIC)``."""
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        tmp = Path(td.name).resolve()
        model = tmp / "model"
        model.write_text("model")
        paths = SimpleNamespace(variant="gf180mcuD", variant_dir=Path(VARIANT), revision="x",
                                design_ngspice=model, sm141064=model, smbb000149=model)
        replies, handed = {}, {}
        submit_and_persist = deck_runner.submit_and_persist

        def answer(path, work, backend, **options):
            replies[path.parent.name] = reply(path)
            return replies[path.parent.name], DIAGNOSTIC

        def shared(directory, *args):
            handed[directory.name] = {p.name for p in directory.iterdir()}
            return submit_and_persist(directory, *args)

        clock = mock.Mock(side_effect=list(reads))
        told = SimpleNamespace(monotonic=clock)
        fleet = mock.Mock(side_effect=answer)
        output = io.StringIO()
        selected = {} if processes is None else {"processes": list(processes)}
        with mock.patch.object(bench, "HERE", tmp), \
                mock.patch.object(bench, "ThreadPoolExecutor", side_effect=SerialPool) as pool, \
                mock.patch.object(bench, "time", told), \
                mock.patch.object(deck_runner, "time", told), \
                mock.patch.object(bench.pdk, "resolve_pdk", return_value=paths), \
                mock.patch.object(deck_runner.subprocess, "check_output", return_value="klt test"), \
                mock.patch.object(deck_runner, "submit_and_persist", side_effect=shared) as helper, \
                mock.patch.object(klt, "run_klt", fleet), \
                contextlib.redirect_stdout(output):
            code = bench.run([27], submit_budget_s=self.BUDGET, **selected)
        (root,) = (tmp / ".work").iterdir()
        *_, rows, warnings = record.load(root)
        return SimpleNamespace(code=code, output=output.getvalue(), root=root, fleet=fleet, clock=clock, pool=pool,
                               helper=helper, handed=handed, replies=replies, env=bench.sim_env(paths),
                               counts=record.counts(rows), warnings=warnings)

    @staticmethod
    def files(directory):
        return {p.relative_to(directory).as_posix(): p.read_bytes() for p in directory.rglob("*") if p.is_file()}

    def retry(self, budget_s):
        return klt.RetryPolicy(max_submits=10_000, base_s=60, max_s=600, budget_s=budget_s, backoff=True)

    def launch(self, run, process, budget_s):
        """The one launch of a deck: its staged request, its own scratch, the 600 s capacity wait, the budget left."""
        directory = run.root / f"top-{process}"
        return mock.call(directory / "request.json", directory / ".work", "batch",
                         env=run.env, capacity_wait_s=600, retry=self.retry(budget_s))

    def test_each_fleet_reply_leaves_its_bytes_its_exit_code_and_its_ledger(self):
        body, request = self.staged("typical")
        staged = {**self.netlists, "body.spice": body.encode(), "request.json": json.dumps(request, indent=2).encode()}
        refusal = {"status": "error", "error": {"code": "batch_no_capacity"}, "corners": []}
        d = DIAGNOSTIC
        cases = (
            # label, clock reads, reply, -> marker, the deck's stdout, exit code, the reducer's corner counts
            ("spent", (self.START, self.DEADLINE + 0.5), self.report, self.SPENT,
             "top-typical not sent: submit budget spent\n", 1, {"missing": 5}),
            ("no report", self.SENT, lambda path: None, {"error": None, "diagnostic": d},
             f"top-typical submission failed:\n{d}\n", 1, {"missing": 5}),
            ("refused", self.SENT, lambda path: refusal, {"error": refusal["error"], "diagnostic": d},
             f"top-typical submission failed:\n{d}\n" + json.dumps(refusal["error"], indent=2) + "\n",
             1, {"missing": 5}),
            ("pass", self.SENT, self.report, None, "top-typical 5/5 pass\n", 0, {"pass": 5}),
            ("empty error", self.SENT, lambda path: self.report(path, error={}), None,
             "top-typical 5/5 pass\n", 0, {"pass": 5}),
            ("missing corners", self.SENT, lambda path: self.report(path, keep={0, 2, 4}), None,
             "top-typical 3/5 pass\n", 1, {"pass": 3, "missing": 2}),
            ("partial", self.SENT, lambda path: self.report(path, "pass_partial", keep={0, 1}), None,
             "top-typical 2/5 pass\n", 1, {"pass": 2, "missing": 3}),
            ("failed", self.SENT, lambda path: self.report(path, "fail", changed={"pl_pulse": None}), None,
             "top-typical 4/5 pass\n", 1, {"incomplete": 1, "pass": 4}),
            # klt's own verdict fails the run even where every corner it reported grades as passing
            ("failed status only", self.SENT, lambda path: self.report(path, "fail"), None,
             "top-typical 5/5 pass\n", 1, {"pass": 5}),
        )
        for label, reads, reply, marker, stdout, code, counts in cases:
            with self.subTest(label):
                run = self.campaign(reply, reads, processes=["typical"])
                rid = run.root.name
                self.assertEqual(run.code, code)
                self.assertEqual(run.output, f"Run {rid}\n{stdout}Done {rid}: "
                                 + ("FAILED" if code else "all corners pass") + "\n")
                self.assertEqual(run.counts, counts)
                files = self.files(run.root / "top-typical")
                if marker is not None:      # a refusal: the marker keeps why, no report is saved, the reducer says so
                    self.assertEqual(files, {**staged, bench.SUBMIT_ERROR: json.dumps(marker, indent=2).encode()})
                    self.assertEqual(run.warnings, [f"typical: not run ({marker['diagnostic']})"])
                else:                       # saved in the committed form with the full text's digest, then graded
                    text, full_sha = report.klt_report_payload(run.replies["top-typical"], indent=2)
                    self.assertEqual(set(files), set(staged) | {"report.json.gz", "report.json.sha256"})
                    self.assertEqual({name: files[name] for name in staged}, staged)
                    self.assertEqual(gzip.decompress(files["report.json.gz"]), text.encode())
                    self.assertEqual(files["report.json.sha256"], (full_sha + "\n").encode())
                    self.assertEqual(run.warnings, [])
                if label == "spent":        # the deck's turn came after the deadline: the fleet is never asked
                    self.assertEqual(run.clock.call_count, 2)
                    run.fleet.assert_not_called()
                else:
                    self.assertEqual(run.clock.call_count, 3)
                    self.assertEqual(run.fleet.call_args_list, [self.launch(run, "typical", budget_s=3.0)])

    def test_a_deck_whose_turn_is_at_the_deadline_is_sent_with_no_retry_budget(self):
        """The deadline is the run's start plus its budget, and strict; the budget left is never negative."""
        for reads in ((self.START, self.DEADLINE, self.DEADLINE), (self.START, self.DEADLINE - 1, self.DEADLINE + 1)):
            with self.subTest(reads=reads):
                run = self.campaign(self.report, reads, processes=["typical"])
                self.assertEqual((run.code, run.counts, run.warnings), (0, {"pass": 5}, []))
                self.assertEqual(run.fleet.call_args_list, [self.launch(run, "typical", budget_s=0.0)])
                self.assertEqual(run.clock.call_count, 3)

    def test_a_refused_process_and_an_unsent_one_leave_the_others_graded(self):
        refusal = {"status": "error", "error": {"code": "batch_no_capacity"}, "corners": []}
        reads = (self.START, self.START + 10, self.START + 11, self.START + 20, self.START + 21, self.DEADLINE + 1)
        run = self.campaign(lambda path: refusal if path.parent.name == "top-ff" else self.report(path), reads,
                            processes=["typical", "ff", "ss"])
        rid = run.root.name
        self.assertEqual(run.code, 1)
        self.assertEqual(run.output, f"Run {rid}\ntop-typical 5/5 pass\n"
                         f"top-ff submission failed:\n{DIAGNOSTIC}\n" + json.dumps(refusal["error"], indent=2) + "\n"
                         f"top-ss not sent: submit budget spent\nDone {rid}: FAILED\n")
        self.assertEqual(run.fleet.call_args_list, [self.launch(run, "typical", budget_s=49.0),
                                                    self.launch(run, "ff", budget_s=39.0)])
        self.assertEqual(run.counts, {"pass": 5, "missing": 10})
        self.assertEqual(run.warnings, [f"ff: not run ({DIAGNOSTIC})",
                                        f"ss: not run ({self.SPENT['diagnostic']})"])
        files = self.files(run.root)
        self.assertEqual({name for name in files if "/" in name} - {f"top-{p}/{n}" for p in ("typical", "ff", "ss")
                                                                    for n in (*self.netlists, "body.spice", "request.json")},
                         {"top-typical/report.json.gz", "top-typical/report.json.sha256",
                          "top-ff/submit-error.json", "top-ss/submit-error.json"})
        self.assertEqual(files["top-ff/submit-error.json"],
                         json.dumps({"error": refusal["error"], "diagnostic": DIAGNOSTIC}, indent=2).encode())
        self.assertEqual(files["top-ss/submit-error.json"], json.dumps(self.SPENT, indent=2).encode())

    def test_every_process_reaches_the_shared_policy_staged_and_unsent(self):
        """One deck per process by default, each handed to ``submit_and_persist`` with the run's one deadline."""
        run = self.campaign(self.report, (self.START, *[self.START + 1] * 2 * len(corners.MOS_CORNERS)))
        self.assertEqual(run.code, 0)
        self.assertEqual(run.counts, {"pass": 5 * len(corners.MOS_CORNERS)})
        self.assertEqual(run.pool.call_args_list, [mock.call(min(len(corners.MOS_CORNERS), bench.IN_FLIGHT))])
        self.assertEqual(run.helper.call_args_list, [
            mock.call(run.root / f"top-{process}", self.staged(process)[1], "batch", run.env, self.DEADLINE,
                      bench.SUBMIT_ERROR) for process in corners.MOS_CORNERS])
        for process in corners.MOS_CORNERS:     # the netlists and the deck are beside it; the request is the policy's
            self.assertEqual(run.handed[f"top-{process}"], {*self.netlists, "body.spice"}, process)
            self.assertEqual((run.root / f"top-{process}" / "body.spice").read_text(), self.staged(process)[0], process)
        provenance = json.loads((run.root / "provenance.json").read_text())
        self.assertEqual((provenance["run"], provenance["processes"], provenance["temperatures_c"]),
                         (run.root.name, list(corners.MOS_CORNERS), [27]))
        self.assertEqual(provenance["driver"], deck_runner.sha256(Path(bench.__file__)))
        self.assertEqual(provenance["netlists"], {name: deck_runner.sha256(bench.NETLIST_DIR / name)
                                                  for name in self.netlists})


if __name__ == "__main__":
    unittest.main()
