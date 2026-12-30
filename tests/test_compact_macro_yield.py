"""Offline checks for the compact macro programming-yield experiment."""

import contextlib
import io
import json
import math
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness import corners, deck_runner, klt
from harness.modload import load_module

bench = load_module(ROOT / "sim/compact-macro-yield/run_experiment.py", "compact_yield")
M = load_module(ROOT / "sim/compact-macro-yield/model.py", "compact_yield_model")
record = load_module(ROOT / "sim/compact-macro-yield/record.py", "compact_yield_record")
table_mismatches = load_module(ROOT / "scripts/check_markdown_tables.py", "markdown_tables").mismatches
VARIANT = "/models/gf180mcuD"
WIDTHS = bench.WIDTHS_S
LABELS = [bench.label(w) for w in WIDTHS]


def lines(body, prefix):
    return [line for line in body.splitlines() if line.startswith(prefix)]


def synthetic(process, temp, vdd, vpp, kind, step_limited=1.0, oxide_scale=1.0):
    """A corner row of one bench under a synthetic stress: the oxide ramps over
    the 200 ns edge and holds, the damage grows at the settled rate from 0.3 us."""
    v = vpp * oxide_scale
    rate = M.rate(v, M.model("nominal", 1.5))

    def ox(w):
        return v

    def dmg(w):
        return rate * max(0.0, w - 1e-7) * (step_limited if w <= bench.FINE_S else 1.0)

    values = {}
    for w, lab in zip(WIDTHS, LABELS):
        if bench.EDGE_S + w > bench.SPECS[kind]["stop_ns"] * 1e-9:
            break
        values[f"ox_{lab}"], values[f"dmg_{lab}"] = ox(w), dmg(w)
    for w in bench.PROTOCOL_WIDTHS_S:
        if bench.EDGE_S + w > bench.SPECS[kind]["stop_ns"] * 1e-9:
            break
        lab = bench.label(w)
        for node in ("pl", "cn", "wl", "bl", "inh", "rail", "top"):
            values[f"{node}_{lab}"] = v if node == "pl" else 0.0
        for name in ("ivpp", "ipin", "iball", "ipeer", "ibit"):
            values[f"{name}_{lab}"] = 1e-5 if name == "ivpp" else 0.0
    request = bench.deck(process, kind, VARIANT)[1]
    return {"process": process, "temp": temp, "vdd": vdd, "vpp": vpp, "status": "pass", "values": values,
            "_expected": set(m["name"] for m in request["measurements"])}


def synthetic_results(kinds, **kw):
    out = {}
    for kind in kinds:
        rows = []
        for v, a in bench.SUPPLIES:
            for t in bench.bench.GRID_TEMPS_C:
                for p in ("typical", "ff", "ss", "fs", "sf"):
                    rows.append(synthetic(p, t, v, a, kind, **kw))
        out[kind] = rows
    return out


class Deck(unittest.TestCase):
    def test_every_bench_is_the_parent_circuit_with_one_pulse(self):
        self.assertEqual(bench.SELECT_OFF_NS, 7_000 + 1_000_000_000)
        for kind in bench.KINDS:
            spec = bench.SPECS[kind]
            body, request = bench.deck("ss", kind, VARIANT)
            self.assertTrue(body.startswith("* Compact macro bias, ss "), kind)
            self.assertIn('\n.include "/models/gf180mcuD/libs.tech/ngspice/design.ngspice"\n', body, kind)
            self.assertIn("Xbit cn wl bl 0 nfet_10v0_asym w=8u nf=2 l=0.6u", body, kind)
            self.assertIn(f"Vsel sel 0 PWL(0 0 7u 0 7200n 1 {bench.SELECT_OFF_NS}n 1 {bench.SELECT_OFF_NS + 200}n 0)", body, kind)
            self.assertIn("Vramp ramp 0 PWL(0 0 500n 0 6.5u 1)", body, kind)
            self.assertNotIn("18u 0)", body, kind)
            self.assertIn(".options gmin=1e-13 method=gear itl4=100", body, kind)
            self.assertEqual(len(lines(body, ".options ")), 1, kind)
            self.assertEqual(request["corners"]["supply_v"], {"vdd": [3.0] * 3 + [3.3] * 3 + [3.6] * 3,
                                                              "vamp": [8.09, 8.49, 8.75] * 3}, kind)
            self.assertEqual(request["corners"]["temperature_c"], list(bench.bench.GRID_TEMPS_C))
            self.assertEqual(request["analysis"]["args"], f"1u {spec['stop_ns'] * 1e-9:g} 0 {spec['tmax']}", kind)
            self.assertEqual(request["options"]["timeout_s"], bench.TIMEOUT_S[spec["tmax"]], kind)
            self.assertTrue(request["options"]["require_pdk_match"], kind)
            self.assertIn("Vrun run 0 PWL(0 0 1n 0 2n 1)", body, kind)
            (rate,) = lines(body, "Bratebit")
            self.assertEqual(rate, "Bratebit ratebit 0 V='exp(min(bd_gam*(v(ox)/c1_bd_tox - bd_ebd), bd_num_xmax))/bd_tref'")
            # One oxide probe: the parent's; a second would be a duplicate device.
            self.assertEqual(len(lines(body, "Box ")), 1, kind)
            self.assertIn(".param bd_gam = 6.9e-8", body, kind)
            names = [m["name"] for m in request["measurements"]]
            self.assertEqual(len(names), len(set(names)), kind)
            spices = {m["name"]: m["spice"] for m in request["measurements"]}
            for w, lab in zip(WIDTHS, LABELS):
                expected = bench.EDGE_S + w <= spec["stop_ns"] * 1e-9
                self.assertEqual(f"dmg_{lab}" in spices, expected, (kind, lab))
                if expected:
                    self.assertEqual(spices[f"ox_{lab}"], f".meas tran ox_{lab} FIND v(ox) AT={bench.EDGE_S + w:g}")
            self.assertIn("ivpp_1u", names, kind)
            self.assertIn("ibit_100u", names, kind)
            self.assertEqual("pl_1000m" in names, spec["tmax"] == "1m", kind)

    def test_fine_benches_stop_after_the_stitching_sample(self):
        self.assertEqual(bench.FINE_S, 2e-4)
        for kind in ("intact_fine", "peers_fine"):
            request = bench.deck("ss", kind, VARIANT)[1]
            names = [m["name"] for m in request["measurements"]]
            self.assertIn(f"dmg_{bench.label(bench.FINE_S)}", names)
            self.assertNotIn(f"dmg_{bench.label(bench.WIDTHS_S[WIDTHS.index(bench.FINE_S) + 1])}", names)
            self.assertEqual(request["analysis"]["args"], "1u 0.000217 0 10n")
        self.assertEqual(bench.KINDS, ("intact_fine", "peers_fine", "intact", "peers", "model"))

    def test_states(self):
        for kind in ("intact", "intact_fine"):
            body = bench.deck("ss", kind, VARIANT)[0]
            self.assertIn("Vused used 0 0", body, kind)
            self.assertIn("Vgfil gfil 0 0", body, kind)
            self.assertNotIn("Bfmodel", body, kind)
            (dmg,) = lines(body, "Bdmgbit")
            self.assertEqual(dmg, "Bdmgbit 0 dmgbit I='v(run)*(v(ratebit))'")
        for kind in ("peers", "peers_fine"):
            body = bench.deck("ss", kind, VARIANT)[0]
            self.assertIn("Vused used 0 1", body, kind)
            self.assertIn("Vgfil gfil 0 0", body, kind)
            self.assertNotIn("Bfmodel", body, kind)
            self.assertIn("Fpeer pl 0 Vpeerpl 20", body, kind)
        model = bench.deck("ss", "model", VARIANT)[0]
        self.assertIn("Vused used 0 0", model)
        self.assertIn("Vgfil gfil 0 0", model)
        (dmg,) = lines(model, "Bdmgbit")
        self.assertIn("/bd_tcomp)'", dmg)
        (fil,) = lines(model, "Bfmodel")
        self.assertIn(f"{1 / bench.bench.RF_LOW:.10g}*(v(plate)-v(cn))", fil)

    def test_unknown_kind_and_bad_grid_fail_loudly(self):
        with self.assertRaises(ValueError):
            bench.deck("ss", "lossb", VARIANT)
        with self.assertRaises(ValueError):
            bench.deck("ss", "intact", VARIANT, temperatures=[-20])
        self.assertEqual(tuple(bench.check_kinds(("intact",))), ("intact",))
        for bad in ((), ("intact", "intact"), ("lossb",)):
            with self.assertRaises(ValueError):
                bench.check_kinds(bad)
        with self.assertRaises(ValueError):
            bench.disturb.replace_once(["a", "b"], "c", "d")

    def test_concurrent_decks_do_not_share_stimulus(self):
        stock = bench.disturb.stimulus
        kinds = ("intact", "peers", "model", "intact_fine")
        serial = {kind: bench.deck("ss", kind, VARIANT)[0] for kind in kinds}
        parent = bench.bench.deck
        barrier = threading.Barrier(len(kinds), timeout=30)

        def together(*args, **kwargs):
            barrier.wait()
            self.assertIs(bench.disturb.stimulus, stock)
            return parent(*args, **kwargs)

        with mock.patch.object(bench.bench, "deck", together):
            with ThreadPoolExecutor(len(kinds)) as pool:
                bodies = list(pool.map(lambda kind: bench.deck("ss", kind, VARIANT)[0], kinds))
        self.assertEqual(dict(zip(kinds, bodies)), serial)
        self.assertIs(bench.disturb.stimulus, stock)


class Model(unittest.TestCase):
    def test_reference_quantiles_reproduce_or_correct_the_issue(self):
        at = lambda case, b, g=None: M.tail_time(8.09, M.model(case, b, g))
        # The issue's caption names the committed bd_gam; these are its figures at that gamma.
        self.assertAlmostEqual(at("nominal", 3.2) * 1e6, 1.033, places=3)
        self.assertAlmostEqual(at("nominal", 1.5) * 1e6, 2.581, places=3)
        self.assertAlmostEqual(at("E0+2", 3.2), 1.017, places=3)
        self.assertAlmostEqual(at("E0+2", 1.5), 2.542, places=3)
        self.assertAlmostEqual(at("variant B", 3.2), 666.8, delta=0.5)
        self.assertAlmostEqual(at("variant B", 1.5), 1666.8, delta=0.5)
        # The issue's own table (1.032 / 2.579 us, 681.6 / 1703.7 s) was at about 3 decades
        # per MV/cm; gamma of exactly 3 lands within half a per cent of it.
        self.assertAlmostEqual(at("nominal", 3.2, 3.0) * 1e6, 1.032, delta=0.005)
        self.assertAlmostEqual(at("nominal", 1.5, 3.0) * 1e6, 2.579, delta=0.015)
        self.assertAlmostEqual(at("variant B", 3.2, 3.0), 681.6, delta=10)
        self.assertAlmostEqual(at("variant B", 1.5, 3.0), 1703.7, delta=25)
        # #922's gamma sensitivity: E0 + 2 at 3.27 and 4, variant B re-anchored at each.
        self.assertAlmostEqual(at("E0+2", 1.5, 3.27), 8.34, delta=0.02)
        self.assertAlmostEqual(at("E0+2", 1.5, 4.0), 199, delta=1)
        self.assertAlmostEqual(at("variant B", 1.5, 3.27) / 60, 52.1, delta=0.2)
        self.assertAlmostEqual(at("variant B", 1.5, 4.0) / 3600, 4.80, delta=0.02)
        self.assertAlmostEqual(M.committed_decades(), 2.9966, places=4)
        self.assertAlmostEqual(M.model("variant B", 1.5).e0 / M.OX.MVCM, 12.93998, places=5)

    def test_variant_b_anchor_follows_gamma_and_ramp(self):
        e0 = {g: M.model("variant B", 1.5, g).e0 / M.OX.MVCM for g in (3.0, 3.27, 4.0)}
        self.assertLess(e0[4.0], e0[3.27])
        self.assertLess(e0[3.27], e0[3.0])
        with mock.patch.object(M.OX, "RAMP_S1", 0.01):
            slower = M.model("variant B", 1.5).e0 / M.OX.MVCM
        # A slower anchor ramp raises E0: the same median voltage then takes longer at a fixed field.
        self.assertGreater(slower, e0[3.0])

    def test_weibull_conversion_and_tail_arithmetic(self):
        self.assertEqual(M.initiate(0, 1.5), 0)
        self.assertAlmostEqual(M.initiate(1, 1.5), 0.5)
        self.assertAlmostEqual(M.initiate(0.1, 1.5), 1 - 2 ** (-0.1 ** 1.5))
        # A tiny probability survives: variant B's formed-peer 1 us cell is not zero.
        m = M.model("nominal", 1.5)
        tiny = M.initiate(M.scale_e0(0.00469, m, M.model("variant B", 1.5)), 1.5)
        self.assertAlmostEqual(100 * tiny / 1.36e-15, 1.0, delta=0.02)
        self.assertAlmostEqual(M.initiate(1, 3.2), 0.5)
        # tq is the damage at which quantile u initiates: P(tq <= D) is initiate(D).
        self.assertAlmostEqual(M.tq(0.5, 1.5), 1.0)
        self.assertAlmostEqual(M.initiate(M.tq(0.9999, 1.5), 1.5), 0.9999)
        self.assertAlmostEqual(M.initiate(M.tq(0.3, 3.2), 3.2), 0.3)
        lo, hi = M.wilson(900, 900)
        self.assertAlmostEqual(lo, 0.99575, places=5)
        self.assertEqual(hi, 1.0)
        self.assertAlmostEqual(M.zero_failure_n(0.9999), 38411, delta=1)
        lo, hi = M.wilson(0, 1000)
        self.assertAlmostEqual(lo, 0.0, places=12)

    def test_rate_is_the_deck_s_e_model(self):
        m = M.model("nominal", 1.5)
        self.assertAlmostEqual(M.rate(8.0, m), 1 / M.OX.TREF)
        self.assertAlmostEqual(M.rate(8.8, m) / M.rate(8.0, m), 10 ** M.committed_decades(), delta=1)
        self.assertAlmostEqual(M.rate(8.75, m), 6.4468e8, delta=1e4)
        self.assertEqual(M.rate(100, m), math.exp(50) / M.OX.TREF)
        # E0 + 2 at the same gamma is a pure scale of the committed integral.
        self.assertAlmostEqual(M.scale_e0(1.0, m, M.model("E0+2", 1.5)), 10 ** (-2 * M.committed_decades()), places=12)
        with self.assertRaises(ValueError):
            M.scale_e0(1.0, m, M.model("nominal", 1.5, 4.0))

    def test_loglinear_integral_is_exact_for_an_exponential(self):
        r = lambda t: 2.0 * math.exp(3.0 * t)
        t1, t2 = 1e-6, 7e-6
        exact = (r(t2) - r(t1)) / 3.0
        self.assertAlmostEqual(M.loglinear_integral(t1, r(t1), t2, r(t2)) / exact, 1.0, places=9)
        self.assertEqual(M.loglinear_integral(t1, 5, t1, 5), 0)
        self.assertAlmostEqual(M.loglinear_integral(0, 0, 1e-6, 5), 2.5e-6)
        self.assertAlmostEqual(M.loglinear_integral(0, 5, 1e-6, 5), 5e-6)

    def test_reconstruction_of_a_held_voltage_is_rate_times_time(self):
        m = M.model("nominal", 1.5)
        times = [bench.EDGE_S + w for w in WIDTHS if w <= bench.FINE_S]
        got = M.reconstruct(times, [8.5] * len(times), m)
        self.assertAlmostEqual(got[-1], M.rate(8.5, m) * (times[-1] - times[0]), delta=1e-9 * got[-1])
        # A voltage below E0's 1 us point still integrates, only slowly.
        self.assertGreater(M.reconstruct([0, 1], [7.0, 7.0], m)[-1], 0)

    def test_extension_and_seeds(self):
        m = M.model("nominal", 1.5)
        self.assertAlmostEqual(M.extend(10.0, 8.75, 11.0, m), 10.0 + 10.0 * M.rate(8.75, m))
        with self.assertRaises(ValueError):
            M.extend(10.0, 8.75, 0.5, m)
        a, b = M.Corner("ss", -40, 3.0, 8.75), M.Corner("ff", 125, 3.6, 8.09)
        self.assertNotEqual(M.corner_seed(a), M.corner_seed(b))
        grid = [M.Corner(p, t, v, pin) for p in record.corners.MOS_CORNERS
                for t in bench.bench.GRID_TEMPS_C for v, pin in bench.SUPPLIES]
        self.assertEqual(len(grid), 180)
        self.assertEqual(len({M.corner_seed(c) for c in grid}), len(grid))
        for beta in M.BETAS:
            self.assertEqual(len({tuple(M.draws(c, beta)) for c in grid}), len(grid))
        self.assertEqual(M.draws(a, 1.5), M.draws(a, 1.5))
        self.assertEqual(M.mc_frequency([0.5, 2.0], 1.0), (1, 2))
        self.assertEqual(M.mc_frequency([0.5], None), (0, 0))
        tqs = M.draws(a, 1.5)
        self.assertAlmostEqual(sum(t <= 1 for t in tqs) / len(tqs), 0.5, delta=0.05)


class Formatting(unittest.TestCase):
    def test_probabilities_are_per_cent_at_every_magnitude(self):
        for p in (8.8e-10, 7.2e-05, 9.999e-05, 1e-4, 1.0001e-4, 2.267e-3, 0.5, 0.995, 0.99995):
            self.assertAlmostEqual(float(record.fmt_p_mantissa(p)) / (100 * p), 1.0, delta=0.05)
            self.assertEqual(record.fmt_p(p), record.fmt_p_mantissa(p) + " %")
        self.assertEqual(record.fmt_p(8.8e-10), "8.8e-08 %")
        self.assertEqual(record.fmt_p(7.2e-05), "0.0072 %")
        self.assertEqual(record.fmt_p(1.0), "> 99.9999 %")
        self.assertEqual((record.fmt_p(None), record.fmt_p_mantissa(None)), ("—", "—"))


class Record(unittest.TestCase):
    PROV = {"run": "test", "dirty": False, "klt": "klt test", "backend": "batch",
            "revision": "x", "driver": "d", "disturb_driver": "dd", "bias_driver": "b", "params": "p",
            "benches": list(bench.KINDS), "temperatures_c": list(bench.bench.GRID_TEMPS_C)}

    def test_ledger_keeps_every_planned_corner(self):
        results = synthetic_results(bench.KINDS)
        text = record.render(self.PROV, results, ["47"], {}, {}, record.params())
        self.assertIn("| intact_fine | as `intact`, to 210 µs at a 10 ns step | 180 | 0 | 0 | 180 |", text)
        self.assertIn("| model | peers intact, cell forms at D = 1, 1 s | 180 | 0 | 0 | 180 |", text)
        self.assertNotIn("Corners not measured", text)
        self.assertEqual(list(table_mismatches(text)), [])
        # With nothing sent, every bench is 0 / 0 / 180 / 180 and the missing list names each.
        text = record.render(self.PROV, {}, ["47"], {}, {}, record.params())
        self.assertIn("| intact | peers intact, cell never forms, 1 s | 0 | 0 | 180 | 180 |", text)
        self.assertIn("- **intact**: no request was sent (180 corners)", text)
        self.assertIn("- **model**: no request was sent", text)
        self.assertIn("Stitched curves, intact peers: 0 complete, 0 partial, 180 none.", text)
        self.assertIn("Not measured in this run.", text)
        self.assertEqual(list(table_mismatches(text)), [])

    def test_partial_benches_are_named(self):
        rows = synthetic_results(("intact",))["intact"]
        del rows[0]["values"]["dmg_1u"]
        rows[0]["status"] = "incomplete"
        text = record.render(dict(self.PROV, benches=["intact"]), {"intact": rows}, ["47"], {}, {}, record.params())
        self.assertIn("| intact | peers intact, cell never forms, 1 s | 179 | 1 | 0 | 180 |", text)
        self.assertIn("- **intact**: incomplete or unverified: typical -40 °C 3/8.09 V", text)
        self.assertIn("Stitched curves, intact peers: 0 complete, 179 partial, 1 none.", text)
        text = record.render(dict(self.PROV, benches=["intact"]), {"intact": [r for r in rows if r["process"] == "ff"]},
                             ["47"], {}, {}, record.params())
        self.assertIn("| intact | peers intact, cell never forms, 1 s | 36 | 0 | 144 | 180 |", text)
        self.assertIn("- **intact**: no report for intact-typical (36 corners)", text)
        self.assertIn("- **intact**: no report for intact-sf (36 corners)", text)
        self.assertNotIn("no report for intact-ff", text)
        self.assertNotIn("incomplete or unverified", text)
        self.assertEqual(list(table_mismatches(text)), [])

    def test_stitching_takes_the_settling_from_the_fine_bench(self):
        fine = synthetic("ss", -40, 3.0, 8.75, "intact_fine")
        long = synthetic("ss", -40, 3.0, 8.75, "intact", step_limited=1.04)
        planned = record.curves({"intact_fine": [fine], "intact": [long]}, "intact")
        self.assertEqual(len(planned), 180)
        self.assertEqual(sum(c.status == "pass" for c in planned.values()), 1)
        curve = planned[("ss", -40, 3.0, 8.75)]
        self.assertEqual(curve.status, "pass")
        self.assertAlmostEqual(curve.resolution[0], 0.04, places=6)
        self.assertAlmostEqual(curve.resolution_1u, 0.04, places=6)
        for w in WIDTHS:
            if w <= bench.FINE_S:
                self.assertEqual(curve.damage(w), fine["values"][f"dmg_{bench.label(w)}"])
            else:
                shift = fine["values"][f"dmg_{bench.label(bench.FINE_S)}"] - long["values"][f"dmg_{bench.label(bench.FINE_S)}"]
                self.assertAlmostEqual(curve.damage(w), long["values"][f"dmg_{bench.label(w)}"] + shift)
        fine_only = record.Curve(("ss", -40, 3.0, 8.75), fine, None, WIDTHS)
        self.assertEqual((fine_only.status, fine_only.source), ("partial", "fine only, to 200 µs"))
        self.assertIsNone(fine_only.damage(1e-3))
        long_only = record.Curve(("ss", -40, 3.0, 8.75), None, long, WIDTHS)
        self.assertEqual(long_only.source, "long only, step-limited settling")
        self.assertEqual(record.Curve(("ss", -40, 3.0, 8.75), None, None, WIDTHS).status, "missing")
        bad = dict(fine, status="incomplete")
        self.assertEqual(record.Curve(("ss", -40, 3.0, 8.75), bad, None, WIDTHS).status, "missing")

    def test_damage_under_each_model_and_beyond_the_pulse(self):
        fine = synthetic("ss", -40, 3.0, 8.75, "intact_fine")
        long = synthetic("ss", -40, 3.0, 8.75, "intact")
        curve = record.Curve(("ss", -40, 3.0, 8.75), fine, long, WIDTHS)
        d = record.damage_at(curve, 1e-3, "nominal", 1.5, None)
        self.assertAlmostEqual(d, curve.damage(1e-3))
        self.assertAlmostEqual(record.damage_at(curve, 1e-3, "E0+2", 1.5, None),
                               d * 10 ** (-2 * M.committed_decades()), places=12)
        # Beyond the recorded pulse the settled rate carries the integral, scaled to the E0 case.
        m = M.model("E0+2", 1.5)
        self.assertAlmostEqual(record.damage_at(curve, 100.0, "E0+2", 1.5, None),
                               d * 10 ** (-2 * M.committed_decades()) + (100.0 - 1e-3) * M.rate(curve.v_ss, m), places=6)
        # Another gamma is rebuilt from the oxide samples; at the committed gamma it is the deck's integral.
        recon = record.damage_at(curve, 1e-4, "nominal", 1.5, M.committed_decades())
        self.assertAlmostEqual(recon / curve.damage(1e-4), 1.0, delta=0.02)
        self.assertIsNone(record.damage_at(record.Curve(("ss", -40, 3.0, 8.75), None, None, WIDTHS), 1e-3, "nominal", 1.5, None))
        partial = record.Curve(("ss", -40, 3.0, 8.75), fine, None, WIDTHS)
        self.assertIsNone(record.damage_at(partial, 1e-3, "nominal", 1.5, None))
        self.assertIsNone(record.damage_at(partial, 100.0, "nominal", 1.5, None))

    def test_yield_rows_pool_the_corners_of_a_pin(self):
        results = synthetic_results(("intact_fine", "intact"))
        curve_map = record.curves(results, "intact")
        for c in curve_map.values():
            c.tqs = {beta: M.draws(c.corner, beta) for beta in M.BETAS}
        rows = record.yield_rows(curve_map, "nominal", 1.5, None)
        self.assertEqual([v for v, _ in rows], [8.09, 8.49, 8.75])
        cells = rows[2][1]
        self.assertEqual(len(cells), 9)
        self.assertEqual((cells[0]["n"], cells[0]["no_reading"]), (60 * M.MC_N, 0))
        self.assertGreater(cells[0]["worst"], 0.99)  # 8.75 V breaks the median in under a microsecond
        self.assertAlmostEqual(cells[0]["k"] / cells[0]["n"], cells[0]["mean"], delta=0.02)
        self.assertEqual(record.WIDTH_LABELS[record.WIDTHS.index(cells[6]["width"])], "1 s")
        self.assertEqual(cells[7]["width"], 10.0)
        slow = record.yield_rows(curve_map, "variant B", 1.5, None)[0][1]
        self.assertLess(slow[0]["worst"], 1e-9)
        self.assertEqual(slow[0]["k"], 0)

    def test_crossing_brackets_and_solves_the_extension(self):
        results = synthetic_results(("intact_fine", "intact"))
        curve_map = record.curves(results, "intact")
        subset = [c for c in curve_map.values() if c.key[3] == 8.09]
        # Already there at the first sample: an upper bound only.
        self.assertEqual(record.crossing([c for c in curve_map.values() if c.key[3] == 8.75], "nominal", 1.5, None, 0.5),
                         "≤ 1 µs")
        # Inside the pulse: the two samples around the crossing.
        self.assertEqual(record.crossing(subset, "nominal", 1.5, None, 0.9999), "2 µs to 5 µs")
        # Past the last sample: solved on the settled rate, not rounded up to the next protocol width.
        curve = subset[0]
        t = record.extended_crossing(curve, "E0+2", 1.5, None, 0.9999)
        self.assertGreater(t, bench.WIDTHS_S[-1])
        self.assertLess(t, 10.0)
        self.assertAlmostEqual(M.initiate(record.damage_at(curve, t, "E0+2", 1.5, None), 1.5), 0.9999)
        self.assertEqual(record.crossing(subset, "E0+2", 1.5, None, 0.9999), record.fmt_time(t))
        late = record.crossing(subset, "variant B", 1.5, None, 0.9999)
        self.assertRegex(late, r"^[\d.]+ (min|h) \(beyond the 100 s interface; [^)]+ % at 100 s\)$")

    def test_a_partial_grid_certifies_no_full_grid_figure(self):
        results = synthetic_results(("intact_fine", "intact"))
        for rows in results.values():
            for r in rows:
                if (r["process"], r["temp"], r["vdd"]) != ("typical", -40, 3.0) or r["vpp"] != 8.09:
                    r["status"] = "unverified"
        text = record.render(dict(self.PROV, benches=["intact_fine", "intact"]), results, ["47"], {}, {}, record.params())
        self.assertEqual(list(table_mismatches(text)), [])
        (row, *_) = [line for line in lines(text, "| 8.09 V |") if "(1/60 corners)" in line]
        self.assertEqual(row.count("(1/60 corners)"), 9)
        (tail,) = lines(text, "| nominal | 1.5 | 2.997 | intact | 8.09 V |")
        self.assertEqual(tail.count("incomplete grid; 1/60 corners measured: "), 3)
        (compare,) = lines(text, "| 1.5 | 2.997 |")
        self.assertIn("incomplete grid; 1/60 corners measured: ", compare)

    def test_monte_carlo_covers_both_peer_states(self):
        text = record.render(self.PROV, synthetic_results(bench.KINDS), ["47"], {}, {}, record.params())
        for title in ("Monte Carlo check, intact peers.", "Monte Carlo check, 21 formed peers.",
                      "Monte Carlo check, E0 + 2 MV/cm, 21 formed peers.", "Monte Carlo check, variant B, 21 formed peers."):
            self.assertIn(title, text)
        curve_map = record.curves(synthetic_results(bench.KINDS), "intact")
        for c in curve_map.values():
            c.tqs = {beta: M.draws(c.corner, beta) for beta in M.BETAS}
        self.assertEqual(record.mc_agreement(curve_map, curve_map)[0], 2 * record.mc_agreement(curve_map)[0])

    def test_record_body_drops_only_the_publication_footer(self):
        footer = record.report.stored_objects(Path("/r/m.json"), Path("/r"), [])
        self.assertEqual(record.record_body("body\n" + footer), "body\n")

    def test_render_tables_and_checks(self):
        results = synthetic_results(bench.KINDS)
        text = record.render(self.PROV, results, ["47"], {}, {"intact-ss": {("ss", -40, 3, 8.75): ["timestep_too_small (warning)"]}}, record.params())
        self.assertEqual(list(table_mismatches(text)), [])
        for heading in ("## 1. Grid and ledgers", "## 3. Pin against cell voltage", "## 4. Yield against width",
                        "## 5. E0 variants", "## 6. Where each curve reaches its tail", "## 7. Constant-field reference quantiles",
                        "## 8. Checks", "## 9. Initiation against completion", "## 10. Model limits"):
            self.assertIn(heading, text)
        self.assertIn("Engine warnings on corners that completed: intact-ss: 1 corner(s).", text)
        self.assertIn("every probability here is arithmetic on them, not a measured yield", text)
        self.assertIn("| E0+2 | 2.997 | 2.54 s | 1.02 s |", text)
        self.assertIn("| variant B | 3.27 | 52.1 min | 20.8 min |", text)
        self.assertIn("| variant B | 1.5 | 2.997 | intact | 8.09 V |", text)
        self.assertIn("was computed at γ of about 3 decades per MV/cm, not the committed", text)
        self.assertIn("99.99 % needs about 3.841e+04", text)
        self.assertIn("read 100 ms after the edge with the pulse still up", text)
        self.assertIn("**Time resolution, intact peers.**", text)
        self.assertIn("at 1 µs the long bench's 1 ms step over-reads the fine bench's damage by at most 0 %", text)
        self.assertIn("| Filament current through the bit, µA | 0 (", text)
        self.assertIn("| Same, before any event (`intact`), µA | 10 | 10 |", text)
        self.assertIn("**Monte Carlo against the model.**", text)
        self.assertNotIn("Not measured in this run.", text)
        # A probability next to one keeps its distance from one in print.
        self.assertEqual(record.fmt_p(0.9999), "99.9900 %")
        self.assertEqual(record.fmt_p(0.99999), "99.9990 %")
        self.assertEqual(record.fmt_p(0.999999), "99.9999 %")
        self.assertEqual(record.fmt_p(0.999999), "99.9999 %")
        self.assertEqual(record.fmt_p(0.9999999), "> 99.9999 %")
        self.assertEqual(record.fmt_p(1.0), "> 99.9999 %")
        self.assertEqual(record.fmt_p_mantissa(1.0), "> 99.9999")
        self.assertEqual(record.fmt_p(0.005), "0.5 %")
        self.assertEqual(record.fmt_p(1e-7), "1e-05 %")
        self.assertEqual(record.fmt_p_mantissa(0.9999), "99.9900")
        self.assertIn("> 99.9999 %", text)
        self.assertNotIn("100.0000 %", text)
        self.assertNotIn("nan", text)
        self.assertNotIn("None", text)

    def test_checks_report_the_synthetic_truth(self):
        results = synthetic_results(("intact_fine", "intact"), step_limited=1.04)
        curve_map = record.curves(results, "intact")
        (worst, where, n), (early, early_at, early_n) = record.reconstruction_error(curve_map)
        self.assertLess(worst, 0.05)
        self.assertLess(early, 0.05)
        s_err, s_at, _ = record.steady_state_check(curve_map)
        self.assertLess(s_err, 1e-6)
        lo, hi, _ = record.constant_field_check(curve_map)
        self.assertLess(lo, 1.0)
        self.assertGreater(lo, 0.99)
        self.assertLessEqual(lo, hi)
        for c in curve_map.values():
            c.tqs = {beta: M.draws(c.corner, beta) for beta in M.BETAS}
        compared, dev = record.mc_agreement(curve_map)
        self.assertGreater(compared, 0)
        self.assertLess(dev, 0.03)

    def test_a_failed_upload_can_be_published_again(self):
        store = record.evidence_store
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "record.md"
            with mock.patch.object(store, "publish_run", side_effect=[store.EvidenceStoreError("down"), []]):
                with self.assertRaises(store.EvidenceStoreError):
                    record.publish("body\n", path, "id", Path(td), Path(td))
                self.assertFalse(path.exists())
                record.publish("body\n", path, "id", Path(td), Path(td))
            self.assertEqual(record.record_body(path.read_text()), "body\n")

    def test_a_stored_run_without_a_record_is_finished_from_the_store(self):
        store = record.evidence_store
        run_id = "20000101-000000-abcdef0"
        with tempfile.TemporaryDirectory() as td:
            here = Path(td) / "sim" / "compact-macro-yield"
            (here / "records").mkdir(parents=True)
            manifest = store.manifest_path(Path(td), here.name, run_id)
            manifest.parent.mkdir(parents=True)
            manifest.write_text('{"entries": [{"name": "provenance.json", "size": 2, "sha256": "ab"}]}')
            with mock.patch.object(record, "HERE", here), \
                    mock.patch.object(sys, "argv", ["record.py", run_id, "--publish"]), \
                    mock.patch.object(record.pdk, "resolve_pdk"), \
                    mock.patch.object(store, "fetch_run", side_effect=lambda *a, **k: k["dest"]), \
                    mock.patch.object(store, "publish_run") as upload, \
                    mock.patch.object(record, "load", return_value=()), \
                    mock.patch.object(record, "render", return_value="body\n"):
                record.main()
            upload.assert_not_called()
            text = (here / "records" / f"{run_id}.md").read_text()
            self.assertEqual(record.record_body(text), "body\n")
            self.assertIn("| provenance.json | 2 | `ab` |", text)

    def test_captions_follow_the_requested_temperatures(self):
        results = synthetic_results(bench.KINDS)
        results = {k: [r for r in rows if r["temp"] == 85] for k, rows in results.items()}
        text = record.render(dict(self.PROV, temperatures_c=[85]), results, ["47"], {}, {}, record.params())
        self.assertIn("sf at 85 °C with", text)
        self.assertIn("8.75 V: 45 corners.", text)
        self.assertIn("each pin's 15 requested corners (five processes, 85 °C, three VDD)", text)
        self.assertIn("45 of 45 corners measured, read 100 ms", text)
        self.assertNotIn("180 corners", text)
        self.assertNotIn("60 corners", text)
        self.assertEqual(list(table_mismatches(text)), [])

    def test_empty_checks_are_unavailable(self):
        # One corner whose damage is immaterial at 1 us but material later.
        row = ("ss", -40, 3.0, 8.09)
        fine = synthetic(*row, "intact_fine")
        long = synthetic(*row, "intact", step_limited=1.04)
        fine["values"]["dmg_1u"] = long["values"]["dmg_1u"] = 0.005
        prov = dict(self.PROV, benches=["intact_fine", "intact"])
        text = record.render(prov, {"intact_fine": [fine], "intact": [long]}, ["47"], {}, {}, record.params())
        self.assertIn("the check at 1 µs is unavailable", text)
        self.assertIn("formed peers: unavailable (no eligible corner)", text)
        model_only = {"model": synthetic_results(("model",))["model"]}
        text = record.render(dict(self.PROV, benches=["model"]), model_only, ["47"], {}, {}, record.params())
        self.assertIn("intact peers: unavailable (no eligible sample)", text)
        self.assertIn("intact peers: unavailable (no eligible corner)", text)
        self.assertIn("**Constant-field limit.** Unavailable", text)
        self.assertIn("**Monte Carlo against the model.** Unavailable", text)
        self.assertNotIn("0 % at worst", text)
        self.assertEqual(list(table_mismatches(text)), [])

    def test_corner_export_covers_every_corner_and_width(self):
        results = synthetic_results(("intact_fine", "intact"))
        results = {k: [r for r in rows if r["temp"] == 85] for k, rows in results.items()}
        rows = [dict(zip(record.CORNER_COLUMNS, r)) for r in record.corner_rows(results, [85])]
        self.assertEqual(len(rows), 2 * 3 * 2 * 3 * 45 * 9)
        first = rows[0]
        self.assertEqual((first["state"], first["mc_trials"]), ("intact", M.MC_N))
        self.assertAlmostEqual(first["p_initiate"], M.initiate(first["damage"], first["beta"]))
        tqs = M.draws(M.Corner(*(first[c] for c in ("process", "temp_c", "vdd_v", "vpp_v"))), first["beta"])
        self.assertEqual(first["mc_successes"], M.mc_frequency(tqs, first["damage"])[0])
        absent = [r for r in rows if r["state"] == "peers"]
        self.assertTrue(all(r["damage"] == "" and r["mc_trials"] == 0 for r in absent))

    def test_params_come_from_the_labelled_file(self):
        P = record.params()
        self.assertEqual(P["bd_beta"], "assumed")
        self.assertEqual(P["c1_bd_tox"], "literature")
        self.assertEqual(P["bd_gam=value"], 6.9e-8)
        self.assertEqual(P["bd_beta=value"], 1.5)


class StoppedRun(unittest.TestCase):
    """A temporary run of the driver against a stand-in fleet, stopped in flight, then the recorder on it."""

    KIND = "intact"
    UNSENT = {"error": None, "diagnostic": "the driver ended before this request was sent"}
    REFUSED = {"error": None, "diagnostic": "exit 1 (stand-in fleet)"}

    def stopped_run(self, tmp):
        """Run one bench at 27 °C: ``typical`` saved, ``ff`` refused, ``ss`` in flight when the driver was stopped,
        ``fs`` and ``sf`` never started; -> ``(run root, PDK stand-in)``."""
        model = Path(tmp) / "model"
        model.write_text("model")
        paths = SimpleNamespace(variant="gf180mcuD", variant_dir=Path(VARIANT), revision="x",
                                design_ngspice=model, sm141064=model, smbb000149=model)

        def fleet(request, work, backend, **options):
            name = request.parent.name
            if name.endswith("-typical"):
                return {"status": "pass", "corners": [], "environment": {
                    "backend": {"resolved": backend},
                    "netlist_sha256": deck_runner.sha256(request.parent / "body.spice"),
                    "remote": {"worker_environment": {"pdk_stamp_comparison": {"status": "match"}}},
                }}, ""
            if name.endswith("-ff"):
                return None, self.REFUSED["diagnostic"]
            raise KeyboardInterrupt

        class Pool:
            """One job at a time, in order: the job that raises keeps the ones after it from starting."""

            def __init__(self, workers):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def map(self, campaign, jobs):
                return [campaign(job) for job in jobs]

        with mock.patch.object(bench, "HERE", Path(tmp)), \
                mock.patch.object(bench, "ThreadPoolExecutor", Pool), \
                mock.patch.object(bench.pdk, "resolve_pdk", return_value=paths), \
                mock.patch.object(deck_runner.subprocess, "check_output", return_value="klt test"), \
                mock.patch.object(klt, "run_klt", side_effect=fleet), \
                contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(KeyboardInterrupt):
                bench.run([self.KIND], submit_budget_s=60, temperatures=[27])
        (root,) = (Path(tmp) / ".work").iterdir()
        return root, paths

    @staticmethod
    def files(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def test_the_recorder_finalizes_a_stopped_run_once_through_the_shared_policy(self):
        kind = self.KIND
        with tempfile.TemporaryDirectory() as tmp:
            root, paths = self.stopped_run(tmp)
            stopped = self.files(root)
            self.assertEqual(set(stopped), {"provenance.json"}
                             | {f"{kind}-typical/{n}" for n in ("body.spice", "request.json", "report.json.gz", "report.json.sha256")}
                             | {f"{kind}-ff/{n}" for n in ("body.spice", "request.json", "submit-error.json")}
                             | {f"{kind}-ss/{n}" for n in ("body.spice", "request.json")})
            with mock.patch.object(deck_runner, "finalize_stopped", wraps=deck_runner.finalize_stopped) as shared:
                provenance, results, versions, hashes, warnings = record.load(root, paths, stopped=True)
            shared.assert_called_once_with(root, provenance, paths, record.bench, record.REPORT_DIGEST)
            self.assertFalse(hasattr(record, "finalize_stopped"))
            final = self.files(root)
            # A saved report and the driver's own refusal are left as they were.
            for name, data in stopped.items():
                self.assertEqual(final[name], data, name)
            self.assertEqual(set(final), set(stopped) | {f"{kind}-ss/submit-error.json"}
                             | {f"{kind}-{p}/{n}" for p in ("fs", "sf") for n in ("body.spice", "request.json", "submit-error.json")})
            # A staged request gets only the unsent marker.
            marker = json.dumps(self.UNSENT, indent=2).encode()
            self.assertEqual(final[f"{kind}-ss/submit-error.json"], marker)
            # A request never staged is built by the driver's own deck builder, as the driver stages it.
            for process in ("fs", "sf"):
                body, request = bench.deck(process, kind, VARIANT, "batch", [27], paths)
                self.assertEqual(final[f"{kind}-{process}/body.spice"], body.encode())
                self.assertEqual(final[f"{kind}-{process}/request.json"], json.dumps(request, indent=2).encode())
                self.assertEqual(final[f"{kind}-{process}/submit-error.json"], marker)
            # The marker keeps the driver's own JSON formatting.
            self.assertEqual(final[f"{kind}-ff/submit-error.json"], json.dumps(self.REFUSED, indent=2).encode())
            self.assertFalse(marker.endswith(b"\n"))
            # The saved deck is noted by its report, every deck without one by its own marker.
            self.assertEqual(sorted(hashes), sorted(f"{kind}-{p}" for p in corners.MOS_CORNERS))
            self.assertEqual(hashes[f"{kind}-typical"], (deck_runner.sha256(root / f"{kind}-typical" / "body.spice"),
                                                         deck_runner.sha256(root / f"{kind}-typical" / "report.json.gz")))
            for process in ("ff", "ss", "fs", "sf"):
                deck = root / f"{kind}-{process}"
                self.assertEqual(hashes[deck.name], (deck_runner.sha256(deck / "body.spice"),
                                                     f"no report; submit-error.json {deck_runner.sha256(deck / 'submit-error.json')}"))
            # Repeating the finalization writes nothing: every byte is as the first pass left it.
            record.load(root, paths, stopped=True)
            self.assertEqual(self.files(root), final)

    def test_without_the_flag_the_recorder_writes_nothing_into_a_stopped_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            root, paths = self.stopped_run(tmp)
            stopped = self.files(root)
            with self.assertRaises(OSError):   # the staged request has no report to read
                record.load(root, paths)
            self.assertEqual(self.files(root), stopped)

    def test_the_read_only_modes_refuse_to_finalize_a_stopped_run(self):
        run_id = "20000101-000000-abcdef0"
        for flag in ("--replay", "--corners"):
            with self.subTest(flag), tempfile.TemporaryDirectory() as td:
                here = Path(td)
                with mock.patch.object(record, "HERE", here), \
                        mock.patch.object(sys, "argv", ["record.py", run_id, flag, "--finalize-stopped"]), \
                        mock.patch.object(record, "load") as load, \
                        contextlib.redirect_stderr(io.StringIO()) as err, \
                        self.assertRaises(SystemExit) as stop:
                    record.main()
                self.assertEqual(stop.exception.code, 2)
                self.assertIn("read only", err.getvalue())
                load.assert_not_called()
                self.assertEqual(list(here.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
