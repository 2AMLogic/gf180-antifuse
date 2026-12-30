"""Offline checks for the compact macro read bench (issue #928)."""

import contextlib
import copy
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness import corners, deck_runner, klt, pdk
from harness.modload import load_module

bench = load_module(ROOT / "sim/compact-macro-read/run_experiment.py", "compact_read")
record = load_module(ROOT / "sim/compact-macro-read/record.py", "compact_read_record")
table_mismatches = load_module(ROOT / "scripts/check_markdown_tables.py", "markdown_tables").mismatches
VARIANT = "/models/gf180mcuD"
PORTS = {"compact_sense": "SIN_0 SIN_1 SIN_2 SIN_3 SIN_4 SIN_5 SIN_6 SIN_7 SIN_8 SIN_9 SIN_10 SIN_11 SIN_12 SIN_13 "
                          "SIN_14 SIN_15 SIN_16 SIN_17 SIN_18 SIN_19 SIN_20 SIN_21 VDD VSS RD DO_0 DO_1 DO_2 DO_3 "
                          "DO_4 DO_5 DO_6 DO_7 DO_8 DO_9 DO_10 DO_11 DO_12 DO_13 DO_14 DO_15 DO_16 DO_17 DO_18 DO_19 "
                          "DO_20 DO_21 RDY"}


def lines(body, prefix):
    return [line for line in body.splitlines() if line.startswith(prefix)]


def one(body, prefix):
    found = lines(body, prefix)
    return found[0] if len(found) == 1 else None


def installed_pdk():
    try:
        paths = pdk.resolve_pdk()
    except pdk.PDKNotFoundError:
        return None
    return paths if shutil.which("klt") and shutil.which("ngspice") and paths.variant == "gf180mcuD" else None


class Netlists(unittest.TestCase):
    def test_generator_reproduces_the_committed_sources(self):
        out = subprocess.run([sys.executable, "-I", str(ROOT / "design/compact_macro/gen_compact_sense.py"), "--check"],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_bank_has_only_supply_and_logic_ports(self):
        header = (ROOT / "design/netlists/compact_sense.spice").read_text().splitlines()[3]
        self.assertEqual(header, ".subckt compact_sense " + PORTS["compact_sense"])
        for banned in ("IREF", "VCLAMP", "TEST", "VPP"):
            self.assertNotIn(banned, header)

    def test_every_bank_port_reaches_an_instance(self):
        """RDY was once left off the reference instance, so the public pin never rose."""
        text = (ROOT / "design/netlists/compact_sense.spice").read_text()
        used = {n for line in lines(text, "X") for n in line.split()[1:-1]}
        self.assertEqual(set(PORTS["compact_sense"].split()) - used, set())
        self.assertEqual(one(text, "Xref "), "Xref VDD VSS RD VCLAMP IREFG RDY compact_sense_reference")

    def test_reference_gate_drives_every_comparator(self):
        """IREFG, the gate of every bit's MNO and of the timer, is the MNI diode (a wiring bug once left it floating)."""
        text = (ROOT / "design/netlists/compact_sense_reference.spice").read_text()
        self.assertIn("\nXMNI IREFG IREFG VSS VSS nfet_06v0", text)
        self.assertIn("\nXMPOR IREFG PINR VDD VDD pfet_06v0", text)
        self.assertIn("\nXMNT TRD IREFG VSS VSS nfet_06v0", text)
        self.assertNotIn("IREFN", text)
        slice_text = (ROOT / "design/netlists/compact_sense_slice.spice").read_text()
        self.assertIn("\nXMNO SENSE IREFG VSS VSS nfet_06v0", slice_text)

    def test_every_device_is_6v_with_the_reference_resistor(self):
        models = {d[3] for d in bench.sense_devices()}
        self.assertEqual(models, {"nfet_06v0", "pfet_06v0", "ppolyf_u_1k_6p0", "cap_mim_2f0_m4m5_noshield"})
        for name, count in ((bench.SLICE, 8), (bench.REFERENCE, 13)):
            text = (bench.NETLIST_DIR / f"{name}.spice").read_text()
            self.assertEqual(sum(line.startswith("X") for line in text.splitlines()), count, name)
        self.assertEqual(len(bench.sense_devices()), 8 + 13)
        rref = next(d for d in bench.sense_devices() if d[1] == "RREF")
        self.assertEqual(rref[2], ["VSS", "REFBL", "VSS"])   # the symbol's order is M, P, B

    def test_nodes_map_ports_and_keep_internals_hierarchical(self):
        mno = next(d for d in bench.sense_devices() if d[1] == "MNO")
        self.assertEqual(bench.nodes_of(mno, "Xs0", bench.WIRING["Xs0"]), ["Xs0.SENSE", "Xbank.IREFG", "0", "0"])
        rd1 = next(d for d in bench.sense_devices() if d[1] == "RD1")
        self.assertEqual(bench.nodes_of(rd1, "Xref", bench.WIRING["Xref"]), ["Xbank.VCLAMP", "vdd", "vdd"])
        self.assertEqual(bench.pairs_of("nfet_06v0", ["d", "g", "s", "b"])[0], ("ds", "d", "s"))
        self.assertEqual(bench.pairs_of("ppolyf_u_1k_6p0", ["p", "m", "b"]), [("ab", "p", "m"), ("ac", "p", "b"), ("bc", "m", "b")])


class Decks(unittest.TestCase):
    def deck(self, kind, **kw):
        kw.setdefault("mc", False)
        return bench.deck("typical", kind, VARIANT, "local", None, kw.pop("point", None), **kw)

    def test_no_ideal_bias_source_and_the_netlists_included(self):
        for kind in bench.KINDS:
            body, request, limits = self.deck(kind)
            for source in bench.TEST_SOURCES:
                self.assertNotIn(source + "\n", body)
            self.assertTrue(one(body, '.include "compact_sense_slice.spice"'), kind)
            self.assertTrue(one(body, '.include "compact_sense_reference.spice"'), kind)
            self.assertTrue(one(body, '.include "compact_sense.spice"'), kind)
            bank = one(body, "Xbank ").split()
            self.assertEqual(bank[1:-1], [f"sin{b}" for b in range(22)] + ["vdd", "0", "rd"]
                             + [f"do{b}" for b in range(22)] + ["rdy"], kind)
            read = kind != "dist"
            self.assertEqual(len(lines(body, "Ecopy")), 19 if read else 20, kind)
            # The word is 22 cells: the addressed bit, the formed peer, its
            # copies and, in the read, the intact peer.
            copies = 19 if read else 20
            for source in bench.REPLICAS:
                self.assertEqual(one(body, source + " "), f"{source} {copies}", kind)
            self.assertEqual(len(lines(body, "Xintact ")), int(read), kind)
            for tap in bench.TAPS[:3 if read else 2]:
                off = lines(body, f"Xoffsw_{tap}_")
                self.assertEqual(len(off), 7, kind)
                self.assertTrue(all(ln.split()[2:5] == ["0", tap, "0"] for ln in off))
            if read:
                self.assertEqual(one(body, "Xintact ").split()[1:4], ["intcn", "wl", "intb"])
                self.assertEqual(one(body, "Xother_int ").split()[1:4], ["intothercn", "uwl", "intcol"])
                self.assertEqual(one(body, "Fintcol "), "Fintcol intb 0 Vintcol 62")
            self.assertNotIn(" vss ", body)
            self.assertTrue(any(line.endswith("mimcap_typical") for line in lines(body, ".lib ")), kind)
            self.assertEqual(len(limits), (3 if read else 2) * 48 + 63)
            self.assertTrue(all(v == 6.0 for v in limits.values()))
            self.assertEqual(request["corners"]["supply_v"], {"vdd": [3.0, 3.3, 3.6, 3.0, 3.3, 3.6], "vamp": [0.0, 0.0, 0.0, 8.5, 8.5, 8.5]})
            self.assertNotIn("monte_carlo", request)

    def test_mismatch_switch_only_on_mc_decks(self):
        body, request, _ = self.deck("dist", mc=True, point=("typical", 27, 3.3, 0.0))
        self.assertEqual(lines(body, ".param sw_stat_mismatch=1"), [".param sw_stat_mismatch=1"])
        self.assertLess(body.index(".include "), body.index(".param sw_stat_mismatch=1"))
        self.assertEqual(request["monte_carlo"], {"n": bench.MC_N, "seed": bench.MC_SEED, "vary": "mismatch"})
        self.assertEqual(request["corners"]["temperature_c"], [27])
        self.assertEqual(request["corners"]["supply_v"], {"vdd": [3.3], "vamp": [0.0]})
        body, _, _ = self.deck("dist")
        self.assertEqual(lines(body, ".param sw_stat_mismatch"), [])

    def test_bit_line_capacitance_and_current_sensors(self):
        body, request, _ = self.deck("read")
        self.assertEqual(lines(body, "Cblcap bl 0 "), ["Cblcap bl 0 300f"])
        self.assertEqual(lines(body, "Cinhcap inh 0 "), ["Cinhcap inh 0 300f"])
        self.assertEqual(lines(body, "Vsin0 blsense sin0 0"), ["Vsin0 blsense sin0 0"])
        self.assertEqual(lines(body, "Viref vdd irefp 0"), ["Viref vdd irefp 0"])
        self.assertEqual(lines(body, "Xmnop irefp Xbank.IREFG 0 0 nfet_06v0 W=20u L=4.0u"),
                         ["Xmnop irefp Xbank.IREFG 0 0 nfet_06v0 W=20u L=4.0u"])

    def test_read_sequence_keeps_the_release_order(self):
        body, request, _ = self.deck("read")
        tokens = [t.strip("PWL()") for t in one(body, "Vr r 0 ").split()[3:]]
        at = {float(v[:-1]): float(tokens[i + 1]) for i, v in enumerate(tokens) if v.endswith("u")}
        self.assertEqual(at[0.0], 1.0)                       # the run starts with the read asserted
        self.assertLess(bench.R0_OFF, bench.R1_ON)
        self.assertLess(bench.R1_OFF, bench.R2_ON)
        self.assertLess(bench.R2_OFF, bench.PULSE[0])        # the read is released before the pulse
        self.assertLess(bench.PULSE[1], bench.R3_ON)
        self.assertLess(bench.CLEAR_AT, bench.CLAMP_AT)      # clear the word line, then clamp the plate
        self.assertLess(bench.RD_EDGES[2] + 7.0, bench.R3_OFF)
        self.assertGreater(bench.RD_EDGES[3], bench.FLOAT_AT + 0.01)   # read 4 starts with the pin floating
        self.assertLess(bench.R3_OFF, bench.R4_ON)
        for k, (edge, end) in enumerate(zip(bench.RD_EDGES, bench.READ_ENDS), start=1):
            self.assertIn({"name": f"trd_{k}", "spice": f".meas tran trd_{k} TRIG v(rd) VAL=1.5 RISE={k} TARG v(rdy) VAL=1.5 RISE={k}", "unit": "s"}, request["measurements"])
            self.assertGreaterEqual(end, edge + bench.T_RD_LIMIT * 1e6 - 8.0)
        self.assertEqual(request["analysis"], {"kind": "tran", "args": f"5n {bench.R4_OFF + 0.5:g}u"})

    def test_requests_carry_physical_units_and_the_tail_is_formed(self):
        for kind in bench.KINDS:
            body, request, _ = self.deck(kind)
            for m in request["measurements"]:
                name = m["name"]
                want = ("A" if name.startswith(("ibit", "iref_")) or name == "iref" else "s" if name.startswith("trd")
                        else "sigma" if name == "strip" else "V")
                self.assertEqual(m["unit"], want, name)
        self.assertIn(f"{1 / bench.RF_TAIL:g}", one(self.deck("read")[0], "Vgfil "))
        self.assertAlmostEqual(bench.RF_TAIL, 138e3, delta=1e3)

    def test_cold_bench_powers_up_with_the_read_released(self):
        for kind, gfil in (("read-cold", 0.0), ("read-cold-tail", 1 / bench.RF_TAIL)):
            body, request, _ = self.deck(kind)
            self.assertEqual(lines(body, "Evdd "), [])
            self.assertEqual(one(body, "Bvdd "), "Bvdd vdd 0 V='v(pin)*v(pup)'")
            self.assertTrue(one(body, "Vr r 0 PWL(0u 0 22u 0 22.02u 1 37u 1"))
            self.assertAlmostEqual(float(one(body, "Vgfil ").split()[-1]), gfil, places=9)
            self.assertTrue(one(body, "Vused used 0 0"))
            self.assertGreaterEqual(bench.COLD_ENDS[0] - bench.COLD_EDGES[0], bench.T_RD_LIMIT * 1e6)

    def test_dist_sweep_reads_the_trip_point_and_the_leakage(self):
        body, request, _ = self.deck("dist")
        self.assertEqual(request["analysis"], {"kind": "dc", "args": "vstate -1 6.5 0.05"})
        self.assertEqual(lines(body, ".meas"), [])             # klt writes the cards from the request
        self.assertIn({"name": "strip", "spice": ".meas dc strip WHEN v(do0)=1.5 FALL=1", "unit": "sigma"}, request["measurements"])
        self.assertIn({"name": "ibit_leak", "spice": ".meas dc ibit_leak FIND i(vsin0) AT=-1", "unit": "A"}, request["measurements"])
        self.assertIn({"name": "do_3.75", "spice": ".meas dc do_3.75 FIND v(do0) AT=3.75", "unit": "V"}, request["measurements"])
        self.assertTrue(one(body, "Vused used 0 1"))           # formed neighbours: the worst unprogrammed pattern
        self.assertTrue(one(body, "Bramp ramp 0 V='v(amp)>1 ? 1 : 0'"))


def row(proc, temp, vdd, vpp, values, status="pass"):
    return {"process": proc, "temp": temp, "vdd": vdd, "vpp": vpp, "status": status, "values": values}


def fake_result(request, values_by_corner):
    names = [m["name"] for m in request["measurements"]]
    return {"corners": [{"process": p, "temperature_c": t, "supply_v": {"vdd": v, "vamp": a}, "status": "pass",
                         "measurements": [{"name": n, "value": values_by_corner(p, t, v, a).get(n), "status": "pass"}
                                          for n in names]}
                        for p in ("typical",) for t in request["corners"]["temperature_c"]
                        for v, a in zip(request["corners"]["supply_v"]["vdd"], request["corners"]["supply_v"]["vamp"])],
            "environment": {"backend": {"resolved": "local"}}}


JOB = "klt-sim-0123456789ab"


def submit_receipt(directory, request, job=JOB):
    """klt's receipt for ``request``, where the driver's outdir would hold it."""
    path = directory / record.RECEIPT
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"job_id": job, "request_sha256": record.submitted_digests(request)[0]}))


def report_env(directory):
    """A batch report's environment for the deck staged in ``directory``, and its receipt."""
    submit_receipt(directory, json.loads((directory / "request.json").read_text()))
    sha = record.deck_runner.sha256
    closure = [{"path": None, "scope": "external", "sha256": sha(directory / f)}
               for f in ["body.spice", *(f"{sub}.spice" for sub in bench.NETLISTS)]]
    return {"backend": {"resolved": "batch"}, "remote": {"job_id": JOB},
            "netlist_sha256": sha(directory / "body.spice"),
            "netlist_closure": closure}


class Grading(unittest.TestCase):
    @staticmethod
    def values(request):
        base = {m["name"]: 1.0 for m in request["measurements"]}
        if request["analysis"]["kind"] == "tran":
            base.update({"trd_4": 3e-6, "do0_4": 3.3, "do0_rdy_4": 3.3, "do1_4": 3.3, "do1_rdy_4": 3.3,
                         **{f"do2{s}_{k}": 0.0 for s in ("", "_rdy") for k in (1, 2, 3, 4)}})
            base.update({"trd_1": 3e-6, "trd_2": 3e-6, "trd_3": 3e-6, "do0_1": 0.0, "do0_2": 0.0, "do0_3": 3.3,
                         "do0_3a": 3.3, "do0_rdy_1": 0.0, "do0_rdy_2": 0.0, "do0_rdy_3": 3.3,
                         "do1_1": 3.3, "do1_2": 3.3, "do1_3": 3.3, "do1_rdy_1": 3.3, "do1_rdy_2": 3.3, "do1_rdy_3": 3.3})
        else:
            base.update({"strip": 5.2, "do_3.75": 3.3, "do_leak": 0.0, "do1": 3.3, "do2": 0.0})
        return base

    def test_cold_checks_the_data_and_the_time(self):
        for kind, tail in (("read-cold", 0.0), ("read-cold-tail", 1 / bench.RF_TAIL)):
            _, request, limits = bench.deck("typical", kind, VARIANT, "local", [27], ("typical", 27, 3.3, 0.0), False)
            good = {m["name"]: 1.0 for m in request["measurements"]}
            good.update({"tail": tail, "used": 0.0, "trd_1": 8e-6, "trd_2": 5e-6})
            good.update({f"do{b}{s}_{k}": 3.3 if b == 0 and tail else 0.0
                         for b in (0, 1, 2) for s in ("", "_rdy") for k in (1, 2)})
            row_of = lambda v: record.decode(request, limits, fake_result(request, lambda *c: v), "local")[0]
            self.assertEqual(row_of(good)["status"], "pass", row_of(good).get("failed"))
            self.assertIn("trd_1 > 15 us", row_of({**good, "trd_1": 16e-6})["failed"])
            self.assertEqual(row_of({**good, "do0_rdy_1": 0.0 if tail else 3.3})["status"], "fail")

    def test_passing_and_failing_corners(self):
        for kind in [k for k in bench.KINDS if k not in bench.COLD_KINDS]:
            body, request, limits = bench.deck("typical", kind, VARIANT, "local", [27], ("typical", 27, 3.3, 0.0), False)
            result = fake_result(request, lambda *c: self.values(request))
            rows = record.decode(request, limits, result, "local")
            self.assertEqual([r["status"] for r in rows], ["pass"])
            if kind == "dist":
                for m in result["corners"][0]["measurements"]:
                    if m["name"] == "do_3.75":
                        m["value"] = 0.5                          # the tail reads unprogrammed
                rows = record.decode(request, limits, result, "local")
                self.assertEqual(rows[0]["failed"], ["3.75 sigma tail read as unprogrammed"])
            else:
                for m in result["corners"][0]["measurements"]:
                    if m["name"] == "trd_2":
                        m["value"] = 16e-6
                    if m["name"] == "Xs0_MPO_ds":
                        m["value"] = 6.5
                rows = record.decode(request, limits, result, "local")
                self.assertEqual(rows[0]["status"], "over")
                for m in result["corners"][0]["measurements"]:
                    if m["name"] == "Xs0_MPO_ds":
                        m["value"] = 3.0
                    if m["name"] == "do0_1":
                        m["value"] = 3.3
                rows = record.decode(request, limits, result, "local")
                self.assertEqual(sorted(rows[0]["failed"]),
                             ["decision changed between RDY and the end of the read", "intact bit read as programmed", "trd_2 > 15 us"])
            result["corners"][0]["measurements"][0]["status"] = "error"
            rows = record.decode(request, limits, result, "local")
            self.assertEqual(rows[0]["status"], "incomplete")

    def test_unverified_worker_keeps_corners_without_values(self):
        body, request, limits = bench.deck("typical", "dist", VARIANT, "batch", [27], ("typical", 27, 3.3, 0.0), False)
        result = fake_result(request, lambda *c: self.values(request))
        result["environment"]["remote"] = {"fleet": [{"worker_environment": {"pdk_stamp_comparison": {"status": "mismatch"}}}]}
        rows = record.decode(request, limits, result, "batch")
        self.assertEqual(rows[0]["status"], "unverified")
        self.assertNotIn("values", rows[0])

    def test_worker_with_other_model_bytes_keeps_no_values(self):
        def env(status):
            return {"remote": {"fleet": [{"models_lib_comparison": {"status": "match"}},
                                         {"models_lib_comparison": {"status": status}}]}}

        with mock.patch.object(record.bench.bench, "worker_pdk", return_value="match"):
            _, request, limits = bench.deck("typical", "dist", VARIANT, "batch", [27], ("typical", 27, 3.3, 0.0), False)
            result = fake_result(request, lambda *c: self.values(request))
            _, mc_request, mc_limits, mc_result = (None, *self.mc_case())
            for status in ("match", "mismatch"):
                result["environment"] = mc_result["environment"] = env(status)
                for rows in (record.decode(request, limits, result, "batch"),
                             record.bench.mc_rows(mc_request, mc_limits, mc_result, "batch")):
                    kept = status == "match"
                    self.assertEqual({r["status"] for r in rows}, {"pass" if kept else "unverified"})
                    self.assertEqual(any("values" in r for r in rows), kept)
            # A single job reports on ``remote`` itself.
            result["environment"] = {"remote": {"models_lib_comparison": {"status": "mismatch"}}}
            self.assertEqual(record.decode(request, limits, result, "batch")[0]["worker_pdk"], record.bench.MODELS_MISMATCH)

    def mc_case(self):
        body, request, limits = bench.deck("typical", "dist", VARIANT, "local", [27], ("typical", 27, 3.3, 0.0), True)
        one_corner = fake_result(request, lambda *c: self.values(request))["corners"][0]
        result = {"corners": [], "environment": {}}
        for i in range(bench.MC_N):
            c = copy.deepcopy(one_corner)
            c["monte_carlo"] = {"sample_index": i}
            result["corners"].append(c)
        return request, limits, result

    def test_mc_grades_every_planned_sample(self):
        request, limits, result = self.mc_case()
        c = result["corners"]
        c[0]["status"] = "error"
        c[1]["diagnostics"] = [{"code": "nonconvergence", "severity": "error"}]
        for i, name, value in ((2, "strip", 3.0), (3, "Xs0_MPO_ds", 6.5), (4, "do_leak", 3.3)):
            next(m for m in c[i]["measurements"] if m["name"] == name)["value"] = value
        del c[5]
        rows = bench.mc_rows(request, limits, result, "local")
        self.assertEqual([r["status"] for r in rows[:7]],
                         ["incomplete", "incomplete", "fail", "over", "fail", "missing", "pass"])
        self.assertEqual(len(rows), bench.MC_N)

    def test_mc_rejects_repeats_foreign_pvt_and_unverified_workers(self):
        request, limits, result = self.mc_case()
        repeated = {**result, "corners": [result["corners"][0]] * bench.MC_N}
        with self.assertRaises(ValueError):
            bench.mc_rows(request, limits, repeated, "local")
        result["environment"] = {"remote": {"fleet": [{"worker_environment": {"pdk_stamp_comparison": {"status": "mismatch"}}}]}}
        self.assertEqual({r["status"] for r in bench.mc_rows(request, limits, result, "batch")}, {"unverified"})
        result["corners"][0]["temperature_c"] = 125
        with self.assertRaises(ValueError):
            bench.mc_rows(request, limits, result, "local")

    def test_unsent_batch_deck_keeps_its_planned_rows(self):
        for mc, rows_of in ((False, lambda *a: record.decode(*a)), (True, bench.mc_rows)):
            _, request, limits = bench.deck("typical", "dist", VARIANT, "batch", [27], ("typical", 27, 3.3, 0.0), mc)
            rows = rows_of(request, limits, {"corners": []}, "batch")
            self.assertEqual({r["status"] for r in rows}, {"missing"})
            self.assertEqual(len(rows), bench.MC_N if mc else 1)

    def test_intact_peer_word_has_its_own_checks(self):
        body, request, limits = bench.deck("typical", "read-intact", VARIANT, "local", [27], ("typical", 27, 3.3, 0.0), False)
        self.assertTrue(one(body, "Vused used 0 0"))
        intact = {**self.values(request), "used": 0.0, **{f"do1{s}_{k}": 0.0 for s in ("", "_rdy") for k in (1, 2, 3, 4)}}
        row = record.decode(request, limits, fake_result(request, lambda *c: intact), "local")[0]
        self.assertEqual(row["status"], "pass", row.get("failed"))
        wrong = {**intact, "do1_rdy_3": 3.3}
        row = record.decode(request, limits, fake_result(request, lambda *c: wrong), "local")[0]
        self.assertIn("intact peer read as programmed", row["failed"])

    def test_nonpositive_delay_fails(self):
        _, request, limits = bench.deck("typical", "read", VARIANT, "local", [27], ("typical", 27, 3.3, 0.0), False)
        values = {**self.values(request), "trd_1": -5e-6}
        row = record.decode(request, limits, fake_result(request, lambda *c: values), "local")[0]
        self.assertEqual((row["status"], row["failed"]), ("fail", ["trd_1 not positive"]))


CAMPAIGN_KINDS = ("read", "dist")
#: The decks a run of ``CAMPAIGN_KINDS`` at one temperature sends: one per (kind, process), then one per mismatch point.
CAMPAIGN_PLAIN = {f"{kind}-{p}" for kind in CAMPAIGN_KINDS for p in corners.MOS_CORNERS}
CAMPAIGN_MC = {f"dist-{point[0]}-mc{i}" for i, point in enumerate(bench.MC_POINTS)}


class Campaign(unittest.TestCase):
    """The driver against a stand-in fleet: every deck goes through the shared submission policy, then its own grading."""

    KINDS, PLAIN, MC = CAMPAIGN_KINDS, CAMPAIGN_PLAIN, CAMPAIGN_MC

    def campaign(self, tmp, refused=(), mc=True):
        """Run both kinds at 27 °C with passing reports, except for the decks ``refused`` names."""
        model = Path(tmp) / "model"
        model.write_text("model")
        paths = SimpleNamespace(variant="gf180mcuD", variant_dir=Path(VARIANT), revision="x",
                                design_ngspice=model, sm141064=model, smbb000149=model)
        sent = []

        def fleet(request, work, backend, **options):
            name = request.parent.name
            sent.append((name, work, options))
            if name in refused:
                return None, "exit 1 (stand-in fleet)"
            request = json.loads(request.read_text())
            values = Grading.values(request)
            corner = {"status": "pass",
                      "measurements": [{"name": m["name"], "value": values.get(m["name"]), "status": "pass"}
                                       for m in request["measurements"]]}
            corners_ = [{**corner, "process": p, "temperature_c": t, "supply_v": {"vdd": v, "vamp": a}}
                        for p, t, v, a in bench.planned(request)]
            if "monte_carlo" in request:
                corners_ = [{**c, "monte_carlo": {"sample_index": i}} for c in corners_
                            for i in range(request["monte_carlo"]["n"])]
            return {"status": "pass", "corners": corners_, "environment": {
                "backend": {"resolved": backend},
                "remote": {"job_id": JOB, "worker_environment": {"pdk_stamp_comparison": {"status": "match"}}}}}, ""

        class Pool:
            """One job at a time, in order."""

            def __init__(self, workers):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def map(self, campaign, jobs):
                return [campaign(job) for job in jobs]

        output = io.StringIO()
        with mock.patch.object(bench, "HERE", Path(tmp)), \
                mock.patch.object(bench, "ThreadPoolExecutor", Pool), \
                mock.patch.object(bench.pdk, "resolve_pdk", return_value=paths), \
                mock.patch.object(deck_runner.subprocess, "check_output", return_value="klt test"), \
                mock.patch.object(klt, "run_klt", side_effect=fleet), \
                mock.patch.object(bench, "decode", wraps=bench.decode) as decode, \
                mock.patch.object(bench, "mc_rows", wraps=bench.mc_rows) as mc_rows, \
                contextlib.redirect_stdout(output):
            code = bench.run(list(self.KINDS), submit_budget_s=60, temperatures=[27], mc=mc)
        (root,) = (Path(tmp) / ".work").iterdir()
        return SimpleNamespace(code=code, output=output.getvalue(), root=root, sent=sent, decode=decode, mc_rows=mc_rows)

    @staticmethod
    def sent_names(run):
        return sorted(name for name, _, _ in run.sent)

    @staticmethod
    def files(root):
        return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}

    def test_deterministic_decks_are_decoded_and_monte_carlo_points_are_sampled(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.campaign(tmp)
            files = self.files(run.root)
        self.assertEqual(self.sent_names(run), sorted(self.PLAIN | self.MC))
        self.assertEqual(run.code, 0)
        for deck in self.PLAIN | self.MC:
            self.assertTrue({f"{deck}/report.json.gz", f"{deck}/report.json.sha256", f"{deck}/request.json"} <= files, deck)
            self.assertFalse([n for n in files if n.startswith(f"{deck}/submit-error")], deck)
        for name, work, _ in run.sent:                  # each request's scratch is its own deck's
            self.assertEqual(work, run.root / name / ".work", name)
        self.assertEqual(run.mc_rows.call_count, len(self.MC))
        self.assertEqual(run.decode.call_count, len(self.PLAIN))
        for call in run.decode.call_args_list:          # a plain deck's request has no Monte Carlo plan
            self.assertNotIn("monte_carlo", call.args[0])
            self.assertEqual(call.args[2]["status"], "pass")
        for call in run.mc_rows.call_args_list:         # a mismatch point's does, and every sample is graded
            self.assertEqual(call.args[0]["monte_carlo"]["n"], bench.MC_N)
            self.assertEqual(len(call.args[2]["corners"]), bench.MC_N)
        lines = {line.split()[0]: line for line in run.output.splitlines() if line.split()[0] in self.PLAIN | self.MC}
        for deck in self.PLAIN:
            self.assertRegex(lines[deck], rf"^{deck} \d+/\d+ pass$")
        for deck in self.MC:
            self.assertEqual(lines[deck], f"{deck} {bench.MC_N}/{bench.MC_N} samples in margin")

    def test_every_launch_waits_for_capacity_within_the_campaign_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.campaign(tmp)
        for name, _, options in run.sent:
            self.assertEqual(options["capacity_wait_s"], 600, name)
            retry = options["retry"]
            self.assertTrue(retry.backoff, name)
            self.assertEqual((retry.max_submits, retry.base_s, retry.max_s), (10_000, 60, 600), name)
            self.assertTrue(0 <= retry.budget_s <= 60, (name, retry.budget_s))
        self.assertTrue(set(self.MC) <= set(self.sent_names(run)))

    def test_a_refused_deck_is_marked_and_the_others_are_still_graded(self):
        refused = {"read-ff", "dist-ss-mc1"}
        with tempfile.TemporaryDirectory() as tmp:
            run = self.campaign(tmp, refused=refused)
            files = self.files(run.root)
        self.assertEqual(run.code, 1)
        for deck in refused:
            self.assertIn(f"{deck}/submit-error.json", files, deck)
            self.assertFalse([n for n in files if n.startswith(f"{deck}/report")], deck)
            self.assertIn(f"{deck} submission failed:\nexit 1 (stand-in fleet)", run.output, deck)
        for deck in (self.PLAIN | self.MC) - refused:
            self.assertIn(f"{deck}/report.json.gz", files, deck)
        self.assertEqual(run.decode.call_count, len(self.PLAIN) - 1)
        self.assertEqual(run.mc_rows.call_count, len(self.MC) - 1)

    def test_no_mc_leaves_out_the_monte_carlo_points(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = self.campaign(tmp, mc=False)
        self.assertEqual(self.sent_names(run), sorted(self.PLAIN))
        self.assertEqual(run.mc_rows.call_count, 0)


class Record(unittest.TestCase):
    def setUp(self):
        from unittest import mock
        # The fixtures' reports carry no worker PDK; that check has its own tests.
        patch = mock.patch.object(record.bench.bench, "worker_pdk", return_value="match")
        patch.start()
        self.addCleanup(patch.stop)

    def render(self):
        p = record.params()
        dist, read = [], []
        for proc, temp, vdd, vpp in (("ss", -40, 3.0, 0.0), ("ff", 125, 3.6, 8.5), ("typical", 27, 3.3, 0.0)):
            dist.append(row(proc, temp, vdd, vpp, {"strip": {"ss": 5.9, "ff": 5.1, "typical": 5.5}[proc], "ibit_leak": -2.4e-9 if proc == "ff" else -6e-12,
                                                   "iref": 6.2e-7, "ibit_trip": -6e-7, "ibit_3.75": -2.5e-6 if proc == "ff" else -3.5e-6, "bl": 1.0 if proc != "ff" else 1.2}))
            read.append(row(proc, temp, vdd, vpp, {"trd_1": 4.9e-6, "trd_2": 4.9e-6, "trd_3": 4.9e-6, "do0_1": 0.0, "do0_2": 0.0,
                                                   "do0_3": 3.0, "do0_3a": 3.0, "trd_4": 4.9e-6, "do0_4": 3.0, "do0_rdy_4": 3.0, "do2_rdy_4": 0.0, "do1_4": 3.0, "do1_1": 3.0, "do1_2": 3.0, "do1_3": 3.0,
                                                   "rail_float": 0.02, "Xref_CT_ab": 2.62, "Xs0_MPO_ds": 3.0, "Xref_MNI_ds": 0.8}))
        over = row("sf", 85, 3.3, 8.5, {**read[-1]["values"], "Xs0_MPO_ds": 6.5}, "over")
        read.append(over)
        dist.append(row("ss", 27, 3.3, 8.5, {}, "missing"))
        provenance = {"run": "20261227-000000-abcdef1", "benches": ["read", "dist"], "temperatures_c": bench.GRID_TEMPS_C,
                      "dirty": True, "models": {"sm141064.ngspice": "0" * 64}, "netlists": {"compact_sense_slice.spice": "1" * 64},
                      "klt": "0.10.1", "revision": "f6eeac7"}
        mc = {"dist-typical-mc0": [{"index": i, "status": "pass", "values": {"strip": 5.5 + 0.05 * (i % 3), "iref": 1.2e-6, "ibit_leak": -6e-12}} for i in range(4)],
              "dist-ss-mc1": [{"index": 0, "status": "missing"}], "dist-ff-mc2": [{"index": 0, "status": "fail", "values": {"strip": 3.0, "iref": 1e-6, "ibit_leak": -1e-12}}]}
        text = record.render(provenance, {"read": read, "dist": dist}, mc, ["47"], {"read-ff": ("2" * 64, "3" * 64)},
                             {"read-ff": {("ff", 125, 3.6, 8.5): ["nonconvergence (error)"]}}, p)
        return text, p

    def test_record_names_every_planned_corner_and_worst_corners(self):
        text, p = self.render()
        self.assertEqual(list(table_mismatches(text)), [])
        self.assertIn("| `read` |", text)
        self.assertIn("lowest at ff 125 °C 3.6/8.5 V", text)
        # Current ranges ascend in magnitude though the monitors read negative.
        self.assertIn("| Unprogrammed leakage `I_leak` | 6 pA to 2.4 nA | largest at ff 125 °C 3.6/8.5 V |", text)
        self.assertIn("| Current of the 3.75σ filament | 2.5 µA to 3.5 µA |", text)
        self.assertIn("Temperatures run: -40 °C, 27 °C, 85 °C, 125 °C.", text)
        self.assertIn("| 4 | 3 | 0 | 0 | 0 | 1 | 0 |", text)           # dist: three pass, one missing
        self.assertIn("| 4 | 3 | 1 | 0 | 0 | 0 | 0 |", text)           # read: the over corner is counted
        self.assertIn("| MPO | ds | 6.5 |", text)
        self.assertIn("Over a screen: Xs0_MPO_ds at sf 85", text)
        self.assertIn("| 6 | 4 | 0 | 1 | 0 | 1 | 0 |", text)           # MC: every planned sample accounted
        self.assertIn("| ff | 125 | 3.6 | 8.5 | 4.9 µs | 4.9 µs | 4.9 µs | 4.9 µs | 0 | 0 | 3 | 3 | 0 | 3 | — | 3 | pass |", text)
        self.assertIn("of 10 MV/cm", text)
        self.assertIn("2.25 MV/cm", text)
        self.assertIn("| ss | 27 | 3.3 | 8.5 | | | | | | | | | missing |", text)
        self.assertIn("not measured", text)
        self.assertNotIn("No pair of any sense device reaches its screen", text)
        self.assertIn("**Verdict: not established.**", text)
        self.assertIn("**Supersedes.** Nothing", text)
        self.assertIn("nonconvergence (error)", text)
        self.assertIn("damage", text)
        self.assertIn("1 sample(s)", text)
        self.assertIn("| Margin of the 3.75σ filament to the trip, in current | ×4.17 least |", text)
        self.assertIn("| Margin of the leakage to the trip, `I_trip / I_leak` | ×250 least |", text)
        self.assertIn("`VCLAMP = VDD / 2` ≤ 1.8 V", text)
        self.assertAlmostEqual(record.damage_rate(1.3, p) * record.TEN_YEARS_S, 2.525e-11, places=13)
        self.assertEqual(record.sigma_to_r(0.0), 1e4)

    def only(self, benches, values, temps=bench.GRID_TEMPS_C):
        """A render of every planned corner of ``benches`` at ``temps``, all passing, no Monte Carlo."""
        grid = [(p, t, v, a) for p in ("typical", "ff", "ss", "fs", "sf") for t in temps
                for v, a in bench.READ_SUPPLIES]
        results = {k: [row(*c, dict(values[k])) for c in grid] for k in benches}
        provenance = {"run": "20261227-000000-abcdef1", "benches": list(benches), "mc": False,
                      "temperatures_c": list(temps), "dirty": False, "models": {}, "netlists": {},
                      "klt": "0.10.1", "revision": "f6eeac7"}
        text = record.render(provenance, results, {}, [], {}, {}, record.params())
        self.assertEqual(list(table_mismatches(text)), [])
        return text

    def bench_values(self):
        dist = {"strip": 5.5, "ibit_leak": -6e-12, "iref": 6e-7, "ibit_trip": -6e-7, "ibit_3.75": -2e-6, "bl": 1.0}
        read = {**{f"trd_{k}": 5e-6 for k in (1, 2, 3, 4)}, **{f"do{b}{s}_{k}": 0.0 for b in (0, 1, 2)
                for s in ("", "_rdy") for k in (1, 2, 3, 4)}, "do0_3a": 0.0, "rail_float": 0.01}
        cold = {"trd_1": 8e-6, "trd_2": 5e-6}
        return {"dist": dist, "read": read, "read-intact": read, "read-cold": cold, "read-cold-tail": cold}

    def test_a_partial_run_claims_only_what_it_ran(self):
        values = self.bench_values()
        for benches in (["dist"], ["read"], ["read-intact"], ["read-cold"], ["dist", "read-intact"]):
            text = self.only(benches, values)
            claim = next(ln for ln in text.splitlines() if ln.startswith("**Claim.**"))
            for name, words in record.CLAIMS.items():
                self.assertEqual(words in claim, name in benches, (benches, name))
            self.assertIn("**Supersedes.** Nothing. This run supplements", text)
            self.assertNotIn("Verdict: not established", text)
            self.assertNotIn("No `read` corner completed", text)
            self.assertNotIn("No `dist` corner completed", text)
            self.assertEqual("current at the trip" in text.split("## 1.")[0], "dist" in benches)
        self.assertIn("| `read-cold` | 8 µs | 5 µs |", self.only(["read-cold"], values))
        self.assertIn("| 6.4 ms |", self.only(["read-cold"], values))

    def test_terminal_summary_covers_cold_start_rows(self):
        values = self.bench_values()
        cold = {**values["read-cold"], "Xs0_MPO_ds": 3.0}
        text = self.only(["read-cold"], {**values, "read-cold": cold})
        self.assertIn("| MPO | ds | 3 | 6 |", text)
        self.assertNotIn("No completed read transient", text)
        mixed = {**values, "read": {**values["read"], "Xs0_MPO_ds": 3.0},
                 "read-cold": {**cold, "Xs0_MPO_ds": 6.5}}
        text = self.only(["read", "read-cold"], mixed)
        self.assertIn("| MPO | ds | 6.5 | 6 |", text)
        self.assertIn("Over a screen: Xs0_MPO_ds", text)

    def test_completion_is_judged_against_the_requested_temperatures(self):
        values = self.bench_values()
        text = self.only(["read", "read-cold"], values, temps=[85])
        self.assertNotIn("Verdict: not established", text)
        self.assertIn("**Claim.** At 85 °C only, not the full temperature grid", text)
        self.assertIn("30 corners per bench", text)
        text = self.only(["dist", "read"], values, temps=[85])
        self.assertIn("**Supersedes.** Nothing", text)
        self.assertIn("**Claim.** Over PVT", self.only(["read"], values))

    def test_each_analysis_states_its_own_temperatures(self):
        values = self.bench_values()
        grid = [(p, 85, v, a) for p in ("typical", "ff", "ss", "fs", "sf") for v, a in bench.READ_SUPPLIES]
        provenance = {"run": "20261227-000000-abcdef1", "benches": ["dist"], "mc": True, "temperatures_c": [85],
                      "dirty": False, "models": {}, "netlists": {}, "klt": "0.10.1", "revision": "f6eeac7"}
        mc = {f"dist-{pt[0]}-mc{i}": [{"index": n, "status": "pass",
                                       "values": {"strip": 5.5, "iref": 1e-6, "ibit_leak": -6e-12}}
                                      for n in range(bench.MC_N)] for i, pt in enumerate(bench.MC_POINTS)}
        text = record.render(provenance, {"dist": [row(*c, dict(values["dist"])) for c in grid]}, mc, [], {}, {},
                             record.params())
        claim = next(ln for ln in text.splitlines() if ln.startswith("**Claim.**"))
        deterministic, mismatch = claim.split("Separately, ")
        self.assertIn("At 85 °C only", deterministic)
        self.assertNotIn(record.CLAIMS["mc"], deterministic)
        self.assertIn("(-40, 27, 125 °C): " + record.CLAIMS["mc"], mismatch)
        self.assertIn("Temperatures run: deterministic grid 85 °C; mismatch Monte Carlo -40, 27, 125 °C.", text)

    def stopped_run(self, root, **provenance):
        """A one-temperature ``dist`` run directory, nothing staged yet, and its planned decks."""
        plan = {"run": root.name, "benches": ["dist"], "mc": False, "temperatures_c": [27],
                "netlists": {f"{sub}.spice": record.deck_runner.sha256(bench.NETLIST_DIR / f"{sub}.spice")
                             for sub in bench.NETLISTS},
                "backend": "batch", "variant_dir": VARIANT, **provenance}
        decks = {name: bench.deck(process, kind, VARIANT, "batch", [27], point, mc=False)
                 for name, kind, process, point in record.decks(plan)}
        return plan, decks

    def test_stopped_run_keeps_partial_staging_and_saved_reports(self):
        import gzip
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "20261227-000000-abcdef1"
            plan, decks = self.stopped_run(root)
            partial, saved, truncated, launched = (f"dist-{p}" for p in ("ff", "typical", "ss", "fs"))
            # Stopped between staging the deck and writing the request.
            bench.stage(root / partial, decks[partial][0])
            for name in (saved, truncated, launched):
                body, request, _ = decks[name]
                bench.stage(root / name, body)
                (root / name / "request.json").write_text(json.dumps(request))
                (root / name / ".work").mkdir()
            # Stopped after the report was saved and before its digest.
            body, request, _ = decks[saved]
            values = {m["name"]: 1.0 for m in request["measurements"]}
            values.update({"strip": 5.2, "do_3.75": 3.3, "do_leak": 0.0, "do1": 3.3})
            result = fake_result(request, lambda *c: values)
            result["environment"] = report_env(root / saved)
            packed = gzip.compress(json.dumps(result).encode())
            (root / saved / record.REPORT).write_bytes(packed)
            (root / truncated / record.REPORT).write_bytes(packed[: len(packed) // 2])
            with mock.patch.object(record, "read_provenance", return_value=plan):
                with self.assertRaises(ValueError):   # ordinary loading stays strict
                    record.load(root, None)
                for _ in range(2):   # finalizing again changes nothing
                    _, results, _, _, hashes, _ = record.load(root, None, stopped=True)
                    status = {}
                    for r in results["dist"]:
                        status.setdefault(r["process"], set()).add(r["status"])
                    self.assertEqual(status["typical"], {"pass"})
                    self.assertEqual(status["ss"], {"unverified"})
                    self.assertEqual(status["ff"] | status["fs"] | status["sf"], {"missing"})
                    self.assertTrue(hashes[truncated][1].startswith(record.UNREADABLE))
            self.assertEqual((root / truncated / record.REPORT).read_bytes(), packed[: len(packed) // 2])
            why = lambda name: json.loads((root / name / bench.SUBMIT_ERROR).read_text())["diagnostic"]
            self.assertIn("before this request was sent", why(partial))
            self.assertIn("after launching", why(launched))
            for name in (saved, truncated):
                self.assertFalse((root / name / bench.SUBMIT_ERROR).exists())

    def test_stopped_run_recovers_klt_report_before_the_driver_saved_it(self):
        import gzip
        import tempfile
        from unittest import mock
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "20261227-000000-abcdef1"
            plan, decks = self.stopped_run(root)
            unsaved, damaged, errored, cut = (f"dist-{p}" for p in ("typical", "ss", "fs", "sf"))
            for name in (unsaved, damaged, errored, cut):
                body, request, _ = decks[name]
                bench.stage(root / name, body)
                (root / name / "request.json").write_text(json.dumps(request))
                (root / name / ".work").mkdir()

            def reported(name):
                body, request, limits = decks[name]
                values = {m["name"]: 1.0 for m in request["measurements"]}
                values.update({"strip": 5.2, "do_3.75": 3.3, "do_leak": 0.0, "do1": 3.3})
                screened = next(n for n, limit in limits.items() if limit is not None)
                result = fake_result(request, lambda p, t, v, a: {**values, screened: 6.5 if (v, a) == (3.6, 8.5) else 1.0})
                for c in result["corners"]:
                    c["process"] = name.split("-")[1]
                result["environment"] = report_env(root / name)
                return json.dumps(result)

            (root / unsaved / record.RAW_REPORT).write_text(reported(unsaved))
            (root / damaged / record.RAW_REPORT).write_text(reported(damaged))
            (root / damaged / record.REPORT).write_bytes(gzip.compress(reported(damaged).encode())[:20])
            (root / errored / record.RAW_REPORT).write_text(json.dumps({"error": {"code": "batch_no_capacity"}}))
            (root / cut / record.RAW_REPORT).write_text(reported(cut)[:100])
            with mock.patch.object(record, "read_provenance", return_value=plan):
                for _ in range(2):
                    _, results, _, _, hashes, _ = record.load(root, None, stopped=True)
                    status = {}
                    for r in results["dist"]:
                        status.setdefault(r["process"], []).append(r["status"])
                    for process in ("typical", "ss"):
                        self.assertEqual(sorted(status[process]), ["over"] + ["pass"] * 5)
                    self.assertEqual(set(status["fs"] + status["ff"]), {"missing"})
                    self.assertEqual(set(status["sf"]), {"unverified"})
                    self.assertTrue(hashes[unsaved][1].endswith(record.RAW_REPORT))
                # The same identity check as for the driver's copy.
                (root / unsaved / record.RAW_REPORT).write_text(
                    reported(unsaved).replace(record.deck_runner.sha256(root / unsaved / "body.spice"), "0" * 64))
                with self.assertRaises(ValueError):
                    record.load(root, None, stopped=True)

    def recovery(self, root, edit=lambda env: None, saved=False, marker=False, text=None):
        """Finalize a stopped run whose typical deck left one report; its rows and hash note."""
        import gzip
        from unittest import mock
        plan, decks = self.stopped_run(root)
        name = "dist-typical"
        body, request, _ = decks[name]
        bench.stage(root / name, body)
        (root / name / "request.json").write_text(json.dumps(request))
        (root / name / ".work").mkdir()
        values = {m["name"]: 1.0 for m in request["measurements"]}
        values.update({"strip": 5.2, "do_3.75": 3.3, "do_leak": 0.0, "do1": 3.3})
        result = fake_result(request, lambda *c: values)
        result["environment"] = report_env(root / name)
        edit(result["environment"])
        content = json.dumps(result) if text is None else text
        if saved:
            (root / name / record.REPORT).write_bytes(gzip.compress(content.encode()))
        else:
            (root / name / record.RAW_REPORT).write_text(content)
        if marker:
            (root / name / bench.SUBMIT_ERROR).write_text(json.dumps({"error": None, "diagnostic": "unparsed"}))
        with mock.patch.object(record, "read_provenance", return_value=plan):
            _, results, _, _, hashes, _ = record.load(root, None, stopped=True)
        return [r["status"] for r in results["dist"] if r["process"] == "typical"], hashes[name][1]

    def test_submitted_digests_follow_klt_canonical_forms(self):
        import hashlib
        sha = lambda text: hashlib.sha256(text.encode()).hexdigest()
        request = {"b": 1, "backend": "batch", "batch": {"capacity_wait_s": 600},
                   "options": {"timeout_s": 5, "temp": 2}}
        self.assertEqual(record.submitted_digests(request), (
            sha('{"b":1,"backend":"batch","options":{"temp":2,"timeout_s":5}}'),
            sha('{"b":1,"options":{"temp":2}}')))

    def test_reading_needs_the_request_that_produced_it(self):
        import copy
        import gzip
        import tempfile
        from unittest import mock
        name = "dist-typical"
        for saved in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "20261227-000000-abcdef1"
                plan, decks = self.stopped_run(root)
                body, request, _ = decks[name]
                d = root / name
                bench.stage(d, body)
                (d / "request.json").write_text(json.dumps(request))
                values = {m["name"]: 1.0 for m in request["measurements"]}
                values.update({"strip": 5.2, "do_3.75": 3.3, "do_leak": 0.0, "do1": 3.3})
                result = fake_result(request, lambda *c: values)
                result["environment"] = report_env(d)
                packed = json.dumps(result)
                if saved:
                    (d / record.REPORT).write_bytes(gzip.compress(packed.encode()))
                else:
                    (d / record.RAW_REPORT).write_text(packed)

                def loaded():
                    with mock.patch.object(record, "read_provenance", return_value=plan):
                        _, results, _, _, hashes, _ = record.load(root, None, stopped=True)
                    rows = [r for r in results["dist"] if r["process"] == "typical"]
                    return {r["status"] for r in rows}, any("values" in r for r in rows), hashes[name][1]

                self.assertEqual(loaded()[:2], ({"pass"}, True))
                # Same netlist, another sweep step, other measurements or Monte Carlo settings.
                coarse, fewer, sampled = (copy.deepcopy(request) for _ in range(3))
                coarse["analysis"]["args"] = "vstate -1 6.5 0.5"
                fewer["measurements"][-1]["spice"] += " "
                sampled["monte_carlo"] = {"n": 2, "seed": 1, "vary": "mismatch"}
                for other in (coarse, fewer, sampled):
                    submit_receipt(d, other)
                    status, values_kept, note = loaded()
                    self.assertEqual((status, values_kept), ({"unverified"}, False))
                    self.assertTrue(note.startswith(record.UNBOUND), note)
                # The right request under another job, and no receipt at all.
                submit_receipt(d, request, job="klt-sim-ffffffffffff")
                self.assertEqual(loaded()[0], {"unverified"})
                (d / record.RECEIPT).unlink()
                self.assertEqual(loaded()[0], {"unverified"})
                # A multi-job run keeps a completion record instead.
                (d / record.COMPLETION).write_text(json.dumps(
                    {"request_sha256": record.submitted_digests(request)[1], "remote": {"fleet": [{"job_id": JOB}]}}))
                self.assertEqual(loaded()[0], {"pass"})

    def test_another_requests_report_is_not_decoded(self):
        import gzip
        import tempfile
        from unittest import mock
        name = "dist-typical"
        for stopped in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "20261227-000000-abcdef1"
                plan, decks = self.stopped_run(root)
                body, request, _ = decks[name]
                if not stopped:   # ordinary loading needs every deck staged and reported
                    for other, (other_body, other_request, _) in decks.items():
                        bench.stage(root / other, other_body)
                        (root / other / "request.json").write_text(json.dumps(other_request))
                        (root / other / bench.SUBMIT_ERROR).write_text("{}")
                    (root / name / bench.SUBMIT_ERROR).unlink()
                else:
                    bench.stage(root / name, body)
                    (root / name / "request.json").write_text(json.dumps(request))
                d = root / name
                values = {m["name"]: 1.0 for m in request["measurements"]}
                values.update({"strip": 5.2, "do_3.75": 3.3, "do_leak": 0.0, "do1": 3.3})
                good = fake_result(request, lambda *c: values)
                good["environment"] = report_env(d)
                # The same SPICE body run at a temperature this plan lacks, under its own job.
                foreign = json.loads(json.dumps(good))
                for c in foreign["corners"]:
                    c["temperature_c"] = 999
                foreign["environment"]["remote"] = {"job_id": "klt-sim-ffffffffffff"}
                (d / record.REPORT).write_bytes(gzip.compress(json.dumps(foreign).encode()))
                other = json.loads(json.dumps(request))
                other["corners"]["temperature_c"] = [999]

                def loaded():
                    with mock.patch.object(record, "read_provenance", return_value=plan):
                        _, results, _, _, hashes, _ = record.load(root, None, stopped=stopped)
                    rows = [r for r in results["dist"] if r["process"] == "typical"]
                    return [r["status"] for r in rows], hashes[name][1]

                submit_receipt(d, other, job="klt-sim-ffffffffffff")
                statuses, note = loaded()
                self.assertEqual(statuses, ["unverified"] * len(statuses))
                self.assertTrue(statuses and note.startswith(record.UNBOUND), note)
                # A stopped run takes klt's own copy when that is the one the receipt names.
                if stopped:
                    (d / ".work").mkdir(exist_ok=True)
                    (d / record.RAW_REPORT).write_text(json.dumps(good))
                    submit_receipt(d, request)
                    statuses, note = loaded()
                    self.assertEqual(set(statuses), {"pass"})
                    self.assertTrue(note.endswith(record.RAW_REPORT), note)
                # A report that does answer the request is still held to the planned corners.
                foreign["environment"]["remote"] = {"job_id": JOB}
                (d / record.REPORT).write_bytes(gzip.compress(json.dumps(foreign).encode()))
                submit_receipt(d, request)
                with self.assertRaisesRegex(ValueError, "unplanned corner"):
                    loaded()

    def test_another_decks_report_leaves_the_other_decks_in_the_ledger(self):
        import gzip
        import tempfile
        from unittest import mock
        swapped, donor = "dist-typical", "dist-ff"
        for stopped in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp) / "20261227-000000-abcdef1"
                plan, decks = self.stopped_run(root)
                packed = {}
                for i, (name, (body, request, _)) in enumerate(decks.items()):
                    d, job = root / name, f"klt-sim-{i:012x}"
                    bench.stage(d, body)
                    (d / "request.json").write_text(json.dumps(request))
                    values = {m["name"]: 1.0 for m in request["measurements"]}
                    values.update({"strip": 5.2, "do_3.75": 3.3, "do_leak": 0.0, "do1": 3.3})
                    result = fake_result(request, lambda *c: values)
                    for c in result["corners"]:
                        c["process"] = name.split("-")[1]
                    result["environment"] = {**report_env(d), "remote": {"job_id": job}}
                    submit_receipt(d, request, job=job)
                    packed[name] = json.dumps(result)
                    (d / record.REPORT).write_bytes(gzip.compress(packed[name].encode()))
                d = root / swapped

                def loaded():
                    with mock.patch.object(record, "read_provenance", return_value=plan):
                        _, results, _, _, hashes, _ = record.load(root, None, stopped=stopped)
                    status = {}
                    for r in results["dist"]:
                        status.setdefault(r["process"], set()).add(r["status"])
                    others = set().union(*(v for k, v in status.items() if k != "typical"))
                    self.assertEqual(len(status), len(decks))
                    self.assertNotIn("unverified", others)
                    self.assertEqual(hashes[swapped][0], record.deck_runner.sha256(d / "body.spice"))
                    return status["typical"], hashes[swapped][1]

                # Another process deck's report, and a local one with no batch job.
                local = json.loads(packed[donor])
                local["environment"].update(backend={"resolved": "local"}, remote=None)
                for content in (packed[donor], json.dumps(local)):
                    (d / record.REPORT).write_bytes(gzip.compress(content.encode()))
                    status, note = loaded()
                    self.assertEqual(status, {"unverified"})
                    self.assertTrue(note.startswith(record.UNBOUND), note)
                if stopped:   # klt's own copy, named by the receipt, recovers the deck
                    (d / ".work").mkdir(exist_ok=True)
                    (d / record.RAW_REPORT).write_text(packed[swapped])
                    self.assertNotIn("unverified", loaded()[0])

    def test_report_must_show_the_submitted_sense_netlists(self):
        import tempfile

        def altered(env):
            reference = record.deck_runner.sha256(bench.NETLIST_DIR / f"{bench.REFERENCE}.spice")
            next(e for e in env["netlist_closure"] if e["sha256"] == reference)["sha256"] = "0" * 64

        edits = (altered, lambda env: env.pop("netlist_closure"),
                 lambda env: env["netlist_closure"].pop())
        for saved in (False, True):
            for edit in edits:
                with tempfile.TemporaryDirectory() as tmp:
                    with self.assertRaisesRegex(ValueError, "include closure"):
                        self.recovery(Path(tmp) / "20261227-000000-abcdef1", edit, saved=saved)

    def test_submit_error_marker_does_not_hide_klt_report(self):
        import tempfile
        cases = ((None, "pass"), (json.dumps({"error": {"code": "batch_no_capacity"}}), "missing"),
                 ('{"environment"', "unverified"))
        for text, status in cases:
            with tempfile.TemporaryDirectory() as tmp:
                statuses, note = self.recovery(Path(tmp) / "20261227-000000-abcdef1", marker=True, text=text)
                self.assertEqual(set(statuses), {status})
                self.assertIn(f"; {bench.SUBMIT_ERROR} ", note)

    def test_capacitor_is_reported_without_a_screen(self):
        text, _ = self.render()
        capacitor = next(name for _, name, _, model, _ in bench.sense_devices() if bench.SCREENS[model] is None)
        rows = [line for line in text.splitlines() if line.startswith(f"| {capacitor} | ab |")]
        self.assertEqual(len(rows), 1)
        self.assertIn(" | — | — | ", rows[0])

    def test_zero_denominators_keep_the_ledger(self):
        for name in ("ibit_leak", "ibit_trip", "iref"):
            values = self.bench_values()
            values["dist"][name] = 0.0
            text = self.only(["dist"], values)
            self.assertIn("undefined (120 corner(s) undefined", text)
            self.assertIn("## 8. Ledger", text)
        values = self.bench_values()
        values["read"] = {**values["read"], **{f"trd_{k}": 0.0 for k in (1, 2, 3, 4)}}
        self.assertIn("| `read` | 0 µs | 0 µs |", self.only(["read"], values))

    def test_stored_files_skip_the_committed_netlist_copies(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            for rel in ("read-ff/body.spice", "read-ff/compact_sense_slice.spice", "dist-ss/compact_sense_reference.spice",
                        "dist-ss/.work/report.json", "provenance.json"):
                (d / rel).parent.mkdir(parents=True, exist_ok=True)
                (d / rel).write_text(rel)
            self.assertEqual(sorted(record.stored_files(d)),
                             ["dist-ss/.work/report.json", "provenance.json", "read-ff/body.spice"])

    def test_publish_refuses_a_second_record(self):
        text, _ = self.render()
        tmp = ROOT / "sim/compact-macro-read/records/.tmp-record-test.md"
        try:
            from harness import report
            report.write_once(tmp, text)
            with self.assertRaises(FileExistsError):
                report.write_once(tmp, text)
        finally:
            tmp.unlink(missing_ok=True)


@unittest.skipIf(installed_pdk() is None, "klt, ngspice or the pinned gf180mcuD is not installed")
class LocalCorner(unittest.TestCase):
    def run_local(self, name, proc, temp, vdd, vpp, kind):
        import os
        import tempfile
        paths = installed_pdk()
        body, request, limits = bench.deck(proc, kind, str(paths.variant_dir), "local", [temp], (proc, temp, vdd, vpp), False)
        request["options"]["timeout_s"] = 600
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            bench.stage(d, body)
            (d / "request.json").write_text(json.dumps(request, indent=2))
            env = {**os.environ, "PDK_ROOT": str(paths.variant_dir.parent), "OMP_NUM_THREADS": "1", "KLT_SIM_BACKEND": "local"}
            out = subprocess.run(["klt", "sim", str(d / "request.json"), "-o", str(d / "out"), "--backend", "local", "--format", "json"],
                                 capture_output=True, text=True, env=env, cwd=d, timeout=900)
            self.assertEqual(out.returncode, 0, out.stdout[-2000:] + out.stderr[-2000:])
            result = json.loads(out.stdout)
            record.check_netlist_closure(result["environment"], {
                f"{sub}.spice": record.deck_runner.sha256(bench.NETLIST_DIR / f"{sub}.spice")
                for sub in bench.NETLISTS}, name)
        rows = record.decode(request, limits, result, "local")
        self.assertEqual(len(rows), 1, out.stdout[-2000:])
        return rows[0]

    def test_trip_point_clears_the_tail_at_the_nominal_point(self):
        r = self.run_local("dist", "typical", 27, 3.3, 0.0, "dist")
        self.assertEqual(r["status"], "pass", r.get("failed"))
        v = r["values"]
        self.assertGreater(v["strip"], bench.SIGMA_TAIL)
        self.assertLess(abs(v["ibit_leak"]), v["iref"] / 100)
        self.assertLess(abs(v["ibit_leak"]), 1e-6)
        self.assertTrue(0.5 < v["bl"] < 1.5, v["bl"])
        self.assertTrue(0.5 < v["vclamp"] < 2.0)

    def test_intact_peer_word_reads_and_times_itself(self):
        r = self.run_local("read-intact", "ss", -40, 3.0, 8.5, "read-intact")
        self.assertEqual(r["status"], "pass", r.get("failed"))

    def test_one_read_decides_and_times_itself(self):
        r = self.run_local("read", "typical", 27, 3.3, 8.5, "read")
        self.assertEqual(r["status"], "pass", r.get("failed"))
        v = r["values"]
        self.assertGreater(v["do0_rdy_4"], 2.5)
        self.assertLess(v["do2_rdy_4"], 0.5)
        for k in bench.READS_PER_RUN:
            self.assertLess(v[f"trd_{k}"], bench.T_RD_LIMIT)
            self.assertGreater(v[f"trd_{k}"], 0.2e-6)
        self.assertLess(v["do0_1"], 0.5)
        self.assertLess(v["do0_2"], 0.5)
        self.assertGreater(v["do0_3"], 2.5)
        self.assertGreater(v["do1_1"], 2.5)
        self.assertTrue(all(v[n] <= 6.0 for n in v if n.startswith(("Xs0_", "Xs1_", "Xs2_", "Xref_"))))


if __name__ == "__main__":
    unittest.main()
