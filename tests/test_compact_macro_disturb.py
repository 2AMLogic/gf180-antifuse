"""Offline checks for the compact macro disturb experiment."""

import contextlib
import io
import json
import math
import re
import shutil
import subprocess
import shutil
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
from harness import corners, deck_runner, klt, pdk
from harness.modload import load_module

bench = load_module(ROOT / "sim/compact-macro-disturb/run_experiment.py", "compact_disturb")
record = load_module(ROOT / "sim/compact-macro-disturb/record.py", "compact_disturb_record")
table_mismatches = load_module(ROOT / "scripts/check_markdown_tables.py", "markdown_tables").mismatches
VARIANT = "/models/gf180mcuD"
END_NS = bench.SELECT_OFF_NS


def lines(body, prefix):
    return [line for line in body.splitlines() if line.startswith(prefix)]


def installed_pdk():
    try:
        paths = pdk.resolve_pdk()
    except pdk.PDKNotFoundError:
        return None
    return paths if shutil.which("klt") and shutil.which("ngspice") and paths.variant == "gf180mcuD" else None


class Deck(unittest.TestCase):
    def test_every_bench_is_the_parent_circuit_with_a_one_second_pulse(self):
        self.assertEqual(END_NS, 7_000 + 1_000_000_000)
        for kind in bench.KINDS:
            spec = bench.SPECS[kind]
            with mock.patch.object(bench, "leak_card", return_value=("* card\n", "nfet_10v0_asym_l10")):
                body, request = bench.deck("ss", kind, VARIANT)
            if spec["analysis"] == "tran":
                self.assertIn(f"Vsel sel 0 PWL(0 0 7u 0 7200n 1 {END_NS}n 1 {END_NS + 200}n 0)", body, kind)
            else:
                self.assertIn("Vstate state 0 DC 0", body, kind)
            self.assertTrue(body.startswith('* Compact macro bias, ss '), kind)
            self.assertIn('\n.include "/models/gf180mcuD/libs.tech/ngspice/design.ngspice"\n', body, kind)
            self.assertIn("Xbit cn wl bl 0 nfet_10v0_asym w=8u nf=2 l=0.6u", body)
            model = "nfet_10v0_asym_l10" if spec.get("leak") else "nfet_10v0_asym"
            gate = "wl inh 0" if spec.get("state") == "formed" else "wpeeri bpeeri 0"
            self.assertIn(f"Xpeeri cpi {gate} {model} w=8u nf=2 l=0.6u", body, kind)
            self.assertIn(f"Xfari farci 0 0 0 {model} w=8u nf=2 l=0.6u", body, kind)
            for cls, (cn, plate) in bench.CLASSES.items():
                self.assertIn(f"Box{cls} ox{cls} 0 V='abs(v({plate})-v({cn}))'", body)
                for card in (f"Brate{cls} rate{cls} 0 V='exp(min(bd_gam*(v(ox{cls})/c1_bd_tox - bd_ebd), bd_num_xmax))/bd_tref'",
                             f"Bdmg{cls} 0 dmg{cls} I='v(run)*(v(rate{cls}))'", f"Cdmg{cls} dmg{cls} 0 1", f"Rdmg{cls} dmg{cls} 0 1e15"):
                    self.assertEqual(card in body, spec["analysis"] == "tran", (kind, card))
            # Integrators are transient-only: a DC path through the exponential breaks the DC operating point.
            self.assertEqual("Rdmgbit dmgbit 0 1e15" in body, spec["analysis"] == "tran", kind)
            self.assertNotIn("Rdmg", body.split("* --- inlined")[0])
            self.assertEqual(len(lines(body, ".options ")), 1, kind)
            self.assertEqual(request["corners"]["supply_v"], {"vdd": [3, 3.3, 3.6], "vamp": [8.75, 8.5, 8.09]}
                             if spec["analysis"] == "tran" else
                             {"vdd": [3.0] * 4 + [3.3] * 4 + [3.6] * 4,
                              "vamp": [8.09, 8.49, 8.5, 8.75] * 3}, kind)
            names = [m["name"] for m in request["measurements"]]
            self.assertEqual(len(names), len(set(names)), kind)
            if spec["analysis"] == "tran":
                self.assertEqual(request["analysis"], {"kind": "tran", "args": f"1u {bench.STOP_NS * 1e-9:g} 0 1m"})
                self.assertEqual(request["options"]["timeout_s"], bench.TRAN_TIMEOUT_S)
                spices = {m["name"]: m["spice"] for m in request["measurements"]}
                for label, at in bench.TIMES:
                    self.assertEqual(spices[f"peer_ox_{label}"], f".meas tran peer_ox_{label} FIND v(oxpeer) AT={at:g}")
                    self.assertEqual(spices[f"peer_dmg_{label}"], f".meas tran peer_dmg_{label} FIND v(dmgpeer) AT={at:g}")
                self.assertIn("peer_ox_8u", names)
                self.assertIn("peer_dmg_end", names)
                self.assertIn("pl_end", names)
                self.assertIn("inh_8u", names)
                self.assertNotIn("pl_100u", names)
            else:
                self.assertEqual(request["analysis"], {"kind": "dc", "args": "vstate 0 1 1"})
                self.assertIn(".meas dc peer_ox_s0 FIND v(oxpeer) AT=0", [m["spice"] for m in request["measurements"]])
                self.assertNotIn("peer_rate_s1", names)
                self.assertNotIn("peer_ox_8u", names)

    def test_states(self):
        formed = bench.deck("ss", "p176_formed", VARIANT)[0]
        self.assertIn("Vused used 0 1", formed)
        self.assertIn(f"Vgfil gfil 0 PWL(0 0 9u 0 9.01u {1 / bench.bench.RF_LOW})", formed)
        self.assertIn(bench.RUN, formed)
        self.assertNotIn("Bfmodel", formed)
        for kind in ("p176_intact", "p176_intact_g12", "p128_intact"):
            intact = bench.deck("ss", kind, VARIANT)[0]
            self.assertIn("Vused used 0 0", intact)
            self.assertIn("Vgfil gfil 0 0", intact)
            self.assertNotIn("Bfmodel", intact)
        model = bench.deck("ss", "p176_model", VARIANT)[0]
        self.assertIn("Vused used 0 0", model)
        self.assertIn("Vgfil gfil 0 0", model)
        self.assertIn("Vrun run 0 PWL(0 0 1n 0 2n 1)", model)
        (dmg,) = lines(model, "Bdmgbit")
        self.assertIn("v(run)*(", dmg)
        self.assertIn("/bd_tcomp)'", dmg)
        (fil,) = lines(model, "Bfmodel")
        self.assertIn(f"{1 / bench.bench.RF_LOW:.10g}*(v(plate)-v(cn))", fil)
        # No node for the state: the ramp is inline.
        self.assertNotIn("sdbit", model)
        self.assertIn("Vramp ramp 0 PWL(0 0 500n 0 6.5u 1)", model)
        self.assertNotIn("18u 0)", model)

    def test_witnesses_do_not_load_the_shared_lines(self):
        for kind in ("p176_intact", "p176_model", "dc"):
            body = bench.deck("ss", kind, VARIANT)[0]
            for name, (inst, cn, wl, bl, pl) in bench.OBSERVED.items():
                (device,) = lines(body, f"X{inst} ")
                (capacitor,) = lines(body, f"C{inst} ")
                used = device.split()[2:4] + capacitor.split()[2:3]
                for tag, node, seen in zip("wbp", (wl, bl, pl), used):
                    if node == "0":
                        self.assertEqual(seen, "0")
                    else:
                        self.assertEqual(seen, f"{tag}{inst}")
                        self.assertIn(f"E{tag}{inst} {tag}{inst} 0 {node} 0 1", body)

    def test_organizations(self):
        for kind, n, fF in (("p176_intact", 21, 100), ("p128_formed", 127, 100 * 128 / 22)):
            body = bench.deck("ss", kind, VARIANT)[0]
            copies = n - 2 if kind.endswith("formed") else n - 1
            self.assertIn(f"Fpeer pl 0 Vpeerpl {copies}", body)
            self.assertIn(f"Fpeerwl wl 0 Vpeerwl {copies}", body)
            self.assertIn(f"Cline pl 0 {fF:g}f", body)
            self.assertIn(f"Culine upl 0 {fF:g}f", body)
            self.assertEqual("Vpeerpl 20" in body, n == 21)
        self.assertEqual(bench.PEERS, {176: 21, 128: 127})

    def test_solver_and_leakage_variants(self):
        self.assertIn(".options gmin=1e-12 method=gear itl4=100", bench.deck("ss", "p176_intact_g12", VARIANT)[0])
        self.assertIn(".options gmin=1e-13 method=gear itl4=100", bench.deck("ss", "p176_intact", VARIANT)[0])
        self.assertIn(".options gmin=1e-14 method=gear itl4=100", bench.deck("ss", "p176_intact_g14", VARIANT)[0])
        stock = ".options gmin=1e-13 itl1=300 itl2=300 abstol=1e-13 reltol=1e-4 bypass=0"
        self.assertIn(stock, bench.deck("ss", "dc", VARIANT)[0])
        self.assertIn(stock.replace("gmin=1e-13", "gmin=1e-14"), bench.deck("ss", "dc_g14", VARIANT)[0])
        self.assertIn(stock.replace("abstol=1e-13", "abstol=1e-14"), bench.deck("ss", "dc_a14", VARIANT)[0])
        self.assertNotIn("nfet_10v0_asym_l10", bench.deck("ss", "dc", VARIANT)[0])

    def test_unknown_kind_and_patch_fail_loudly(self):
        with self.assertRaises(ValueError):
            bench.deck("ss", "lossb", VARIANT)
        with self.assertRaises(ValueError):
            bench.deck("ss", "p176_intact", VARIANT, temperatures=[-20])
        with self.assertRaises(ValueError):
            bench.replace_once(["a", "b"], "c", "d")
        with self.assertRaises(ValueError):
            bench.replace_once(["a", "a"], "a", "d")
        target = ["a", "b"]
        bench.replace_once(target, "b", "c")
        self.assertEqual(target, ["a", "c"])
        self.assertEqual(tuple(bench.check_kinds(("dc",))), ("dc",))
        for bad in ((), ("dc", "dc"), ("lossb",)):
            with self.assertRaises(ValueError):
                bench.check_kinds(bad)

    def test_concurrent_decks_do_not_share_stimulus(self):
        stock = bench.bench.stimulus
        kinds = ("p176_intact", "p176_model", "p176_formed", "dc")
        serial = {kind: bench.deck("ss", kind, VARIANT)[0] for kind in kinds}
        parent = bench.bench.deck
        # Hold every thread inside the parent's ``deck`` until all four are there.
        barrier = threading.Barrier(len(kinds), timeout=30)

        def together(*args, **kwargs):
            barrier.wait()
            self.assertIs(bench.bench.stimulus, stock)
            return parent(*args, **kwargs)

        with mock.patch.object(bench.bench, "deck", together):
            with ThreadPoolExecutor(len(kinds)) as pool:
                bodies = list(pool.map(lambda kind: bench.deck("ss", kind, VARIANT)[0], kinds))
        self.assertEqual(dict(zip(kinds, bodies)), serial)
        self.assertIs(bench.bench.stimulus, stock)

    def test_the_stimulus_block_must_match_once(self):
        for target in (["a", "b"], ["x", "y", "x", "y"]):
            with self.assertRaises(ValueError):
                bench.replace_block(target, ["x", "y"], ["z"])
        target = ["a", "x", "y", "b"]
        bench.replace_block(target, ["x", "y"], ["z"])
        self.assertEqual(target, ["a", "z", "b"])

    def test_breakdown_params_are_inlined_from_the_labelled_file(self):
        text = bench.PARAMS.read_text()
        expected = [ln for ln in text.splitlines() if ln.startswith(".param ")]
        lines_, sha = bench.breakdown_params()
        self.assertEqual(lines_, expected)
        self.assertEqual(len(lines_), 15)
        self.assertIn(".param bd_ebd = 1.0e9", lines_)
        body = bench.deck("ss", "p176_intact", VARIANT)[0]
        self.assertIn(f"sha256 {sha}", body)
        for line in expected:
            self.assertIn(line, body)

    def test_sample_times_bracket_the_pulse(self):
        times = [at for _, at in bench.TIMES]
        self.assertEqual(times, sorted(times))
        self.assertEqual(times[0], 7.2e-6)
        self.assertEqual(times[-1], END_NS * 1e-9 - 1.5e-3)
        self.assertLess(times[-1] * 1e9, bench.STOP_NS)
        self.assertEqual(dict(bench.TIMES)["8u"], 8e-6)
        self.assertEqual(dict(bench.TIMES)["1m"], 1e-3)


class LeakCard(unittest.TestCase):
    def test_card_scales_only_the_junction_leakage(self):
        paths = installed_pdk()
        if paths is None:
            self.skipTest("needs the pinned gf180mcuD")
        source = (paths.variant_dir / "libs.tech" / "ngspice" / "smbb000149.spice").read_text()
        card, name = bench.leak_card(paths, 10)
        self.assertEqual(name, "nfet_10v0_asym_l10")
        self.assertIn(".subckt nfet_10v0_asym_l10 d g s b ", card)
        self.assertIn("\nm0 d1 g s b nfet_10v0_asym_core_l10 ad=ad", card)
        self.assertIn(".model nfet_10v0_asym_core_l10.1 nmos", card)
        self.assertIn(".ends nfet_10v0_asym_l10", card)
        self.assertEqual(card.count(".subckt "), 1)
        self.assertEqual(card.count(".model "), 1)
        for key, stock, scaled in (("jsd", "1.6119e-6", "1.6119e-05"), ("jss", "6.88e-7", "6.88e-06"),
                                   ("jswd", "4.824e-12", "4.824e-11"), ("jswgd", "4.824e-12", "4.824e-11"),
                                   ("jswgs", "4.88e-13", "4.88e-12"), ("jsws", "4.88e-13", "4.88e-12")):
            self.assertIn(f"+ {key}={stock}", source)
            self.assertIn(f"\n+ {key}={scaled}\n", card)
        # Every other line of the subcircuit and its model is the PDK's.
        block = re.search(r"^\.subckt nfet_10v0_asym d g s b .*?^\.ends nfet_10v0_asym\s*$", source, re.M | re.S).group(0)
        renamed = card.split("\n", 1)[1].rstrip("\n")
        for line in block.splitlines():
            if re.match(r"^\+ (jsd|jss|jswd|jswgd|jswgs|jsws)=", line):
                continue
            expected = line.replace("nfet_10v0_asym_core.", "nfet_10v0_asym_core_l10.", 1)
            expected = expected.replace(".subckt nfet_10v0_asym ", ".subckt nfet_10v0_asym_l10 ", 1)
            expected = expected.replace(" nfet_10v0_asym_core ", " nfet_10v0_asym_core_l10 ", 1)
            expected = expected.replace(".ends nfet_10v0_asym", ".ends nfet_10v0_asym_l10", 1)
            self.assertIn(expected, renamed)
        self.assertIn(".subckt nfet_10v0_asym_l100 d g s b ", bench.leak_card(paths, 100)[0])
        deck = bench.deck("ss", "dc_l10", VARIANT, pdk=paths)[0]
        for prefix in ("Xpeer cp", "Xpeeri cpi", "Xcol ", "Xother ", "Xfar ", "Xfari "):
            (line,) = [ln for ln in deck.splitlines() if ln.startswith(prefix)]
            self.assertIn(" nfet_10v0_asym_l10 ", line)
        (bit,) = lines(deck, "Xbit ")
        self.assertIn(" nfet_10v0_asym ", bit)
        self.assertNotIn("nfet_10v0_asym_l10", bench.deck("ss", "dc", VARIANT, pdk=paths)[0])


class Probability(unittest.TestCase):
    def test_weibull_conversion(self):
        p = record.p_disturb
        self.assertEqual(p(0, 1.5), 0)
        self.assertEqual(p(-1, 1.5), 0)
        self.assertAlmostEqual(p(1, 1.5), 0.5)
        self.assertAlmostEqual(p(0.1, 1.5), 1 - 2 ** (-0.1 ** 1.5))
        self.assertAlmostEqual(p(1000, 1.5), 1, places=12)
        self.assertTrue(all(p(a, 1.5) < p(b, 1.5) for a, b in ((0, 0.1), (0.1, 1), (1, 10), (10, 1000))))

    def test_rate_is_the_element_s_e_model(self):
        P = record.params()
        self.assertEqual(P["bd_beta"], "assumed")
        self.assertEqual(P["c1_bd_tox"], "literature")
        self.assertEqual(P["bd_ebd=value"] * P["c1_bd_tox=value"], 8.0)
        # t50 at the 1 us breakdown voltage is bd_tref; 3 decades per MV/cm.
        self.assertAlmostEqual(record.rate(8.0, P), 1 / P["bd_tref=value"])
        self.assertAlmostEqual(record.rate(8.8, P) / record.rate(8.0, P), 1000, delta=10)
        self.assertAlmostEqual(record.rate(6.46, P) ** -1, 0.6, delta=0.1)
        self.assertAlmostEqual(record.rate(8.17, P) ** -1, 0.23e-6, delta=0.03e-6)
        self.assertEqual(record.rate(100, P), math.exp(P["bd_num_xmax=value"]) / P["bd_tref=value"])


class Record(unittest.TestCase):
    PROV = {"run": "test", "dirty": False, "klt": "klt test", "backend": "batch",
            "revision": "x", "driver": "d", "bias_driver": "b", "params": "p", "models": {},
            "benches": list(bench.KINDS)}

    def request(self, kind):
        with mock.patch.object(bench, "leak_card", return_value=("* card\n", "nfet_10v0_asym_l10")):
            return bench.deck("ss", kind, VARIANT)[1]

    def rows(self, kind):
        return bench.bench.decode(self.request(kind), {}, {"corners": []})

    def test_ledger_keeps_every_planned_corner(self):
        results = {kind: self.rows(kind) for kind in bench.KINDS}
        text = record.render(self.PROV, results, ["47"], {}, {}, record.params())
        self.assertIn("| p176_intact | 22 cells on the plate line | bit never forms | 0 | 0 | 12 | 12 |", text)
        self.assertIn("| dc | parent grid | stock | 0 | 0 | 48 | 48 |", text)
        self.assertIn("| dc_l100 | parent grid | junction leakage ×100 | 0 | 0 | 48 | 48 |", text)
        self.assertIn("| p128_formed | 128 cells on the plate line | peers formed, bit forms at 9 µs | 0 | 0 | 12 | 12 |", text)
        self.assertIn("Corners not measured, kept in every denominator:", text)
        self.assertEqual(list(table_mismatches(text)), [])

    def test_corner_ledger_does_not_depend_on_the_intact_state(self):
        kind = "p176_model"
        rows = self.rows(kind)
        rows[0].update(status="pass", values={f"peer_{n}_{t}": 0.5 for n in ("ox", "dmg") for t, _ in bench.TIMES}
                       | {f"{c}_{n}_{t}": 0.5 for c in ("bit", "col", "other", "far") for n in ("ox", "dmg") for t, _ in bench.TIMES}
                       | {f"{node}_{t}": 1.0 for node in ("pl", "wl", "inh") for t in ("8u", "end")})
        text = record.render(dict(self.PROV, benches=[kind]), {kind: rows}, ["47"], {}, {}, record.params())
        self.assertIn("| ss -40 3 8.75 | not run | not run | not run | not run | — | 0.5 | not run | not run |", text)
        self.assertIn("| 64 × 176 | model | Other column groups (all lines low) | 9856 |", text)
        self.assertEqual(list(table_mismatches(text)), [])

    def test_a_missing_comparison_is_reported(self):
        rows = {}
        for kind, ox in (("dc", 7.0), ("dc_l10", 7.001)):
            rows[kind] = self.rows(kind)
            rows[kind][0].update(status="pass", values={"peer_ox_s0": ox})
        (text, _) = record.dc_reading(rows)
        self.assertIn("dc_l10 moves", text)
        self.assertIn("not compared (no corner paired with stock): dc_g12, dc_g14, dc_a14, dc_l100", text)
        self.assertEqual(record.DC_VARIANTS, ("dc_g12", "dc_g14", "dc_a14", "dc_l10", "dc_l100"))

    def test_the_transient_reading_pairs_gmin_variants_with_stock_only(self):
        rows = {kind: self.rows(kind) for kind in ("p176_intact", "p176_intact_g12", "p176_intact_g14")}
        for kind, (ox, dmg) in (("p176_intact", (7.0, 10.0)), ("p176_intact_g12", (7.05, 11.0))):
            for row in rows[kind][:2]:
                row.update(status="pass", values={"peer_ox_end": ox, "peer_dmg_end": dmg})
        rows["p176_intact_g12"][1]["status"] = "incomplete"
        (text, blank) = record.transient_reading(rows, record.rows_by(rows, "p176_intact"))
        self.assertEqual(blank, "")
        self.assertIn("p176_intact_g12 moves the same-word oxide at the end of the pulse by at most 0.05 V (ss -40 3 8.75), "
                      "and by more than 10 mV only at -40 °C, and leaves the damage at the end between 1.1 and 1.1 times stock", text)
        self.assertIn("not compared (no corner paired with stock): p176_intact_g14", text)
        self.assertIn("these are gmin only: no transient bench varies abstol or the junction leakage", text)
        ((change, paired,),) = record.transient_pairs(rows, record.rows_by(rows, "p176_intact"), "p176_intact_g12")
        self.assertAlmostEqual(change, 0.05)
        self.assertIs(paired, rows["p176_intact_g12"][0])

    def test_unsent_decks_are_named_by_why_they_were_not_sent(self):
        refusal = {"error": None, "diagnostic": "exit 1 (attempt 4)\nstderr:\nklt sim: waiting for capacity: "
                   "job klt-sim-00c7: launch refused [batch_no_capacity] -- shared vCPU budget exceeded"}
        self.assertEqual(record.why_unsent(refusal), "fleet refusal")
        self.assertEqual(record.why_unsent({"error": {"code": "BATCH_MAX_CONCURRENT_INSTANCES"}, "diagnostic": ""}), "fleet refusal")
        self.assertEqual(record.why_unsent({"error": None, "diagnostic": "submit budget spent before this request was sent"}),
                         "submit budget spent")
        self.assertEqual(record.why_unsent({"error": None, "diagnostic": "the driver ended before this request was sent"}),
                         "the driver ended")
        self.assertEqual(record.why_unsent({"error": {"code": "bad_request"}, "diagnostic": ""}), "klt error bad_request")
        self.assertEqual(record.why_unsent({"error": None, "diagnostic": "exit 1"}), "submission failed")
        self.assertEqual(record.why_unsent(None), "submission failed")

    def test_fleet_refusals_and_nonconvergence_are_listed_apart(self):
        def deck(kind, process, changes):
            rows = [{**r, "process": process, "status": "pass"} for r in self.rows(kind)]
            for r in rows:
                r.update(changes.get(r["temp"], {}))
            return rows

        every = {t: {"status": "missing"} for t in bench.bench.GRID_TEMPS_C}
        results = {
            "p176_formed": deck("p176_formed", "ss", every)
            + deck("p176_formed", "fs", {85: {"status": "incomplete"}}),
            "dc": deck("dc", "sf", every) + deck("dc", "ss", every) + deck("dc", "ff", {}),
        }
        formed, dc = results["p176_formed"], results["dc"]
        # The transient deck's ``ss`` request was refused by the fleet and its two hot ``fs`` corners
        # did not converge; the stock DC deck's ``sf`` never went out, its ``ss`` met the budget and
        # one ``ff`` corner timed out.
        (hot,) = [r for r in formed if r["process"] == "fs" and r["temp"] == 85 and r["vdd"] == 3]
        ff = results["dc"][96:]
        ff[24]["status"] = "incomplete"
        hashes = {f"{kind}-{process}": ("1", "no report; submit-error.json 2") for kind, process in
                  (("p176_formed", "ss"), ("dc", "sf"), ("dc", "ss"))}
        hashes.update({f"{kind}-{process}": ("1", "5") for kind, process in
                       (("p176_formed", "fs"), ("dc", "ff"))})
        failures = {"p176_formed-ss": {"error": None, "diagnostic": "launch refused [batch_no_capacity]"},
                    "dc-sf": {"error": None, "diagnostic": "the driver ended before this request was sent"},
                    "dc-ss": {"error": None, "diagnostic": "submit budget spent before this request was sent"}}
        warnings = {"p176_formed-fs": {record.key(hot): ["nonconvergence (warning)"]},
                    "dc-ff": {record.key(ff[24]): ["timeout"]}}
        engine = "engine: fs 85 3 8.75 (nonconvergence), fs 85 3.3 8.5 (incomplete), fs 85 3.6 8.09 (incomplete)"
        self.assertEqual(record.incomplete_list(results, hashes, warnings, failures), [
            f"**p176_formed**: fleet refusal: p176_formed-ss (12 corners); {engine}",
            "**dc**: submit budget spent: dc-ss (48 corners); the driver ended: dc-sf (48 corners); engine: ff 125 3 8.09 (timeout)",
        ])
        # Without the failures the decks are still named and counted; only the reason is plainer.
        self.assertEqual(record.incomplete_list(results, hashes, warnings, None), [
            f"**p176_formed**: submission failed: p176_formed-ss (12 corners); {engine}",
            "**dc**: submission failed: dc-sf, dc-ss (96 corners); engine: ff 125 3 8.09 (timeout)",
        ])
        unverified = dict(ff[25], status="unverified", worker_pdk="missing")
        self.assertEqual(record.engine_code(unverified, None), "unverified, worker PDK missing")
        self.assertEqual(record.engine_code(dict(ff[25], status="incomplete"), {}), "incomplete")

    def test_the_record_says_which_sensitivities_are_dc_only(self):
        results = {kind: self.rows(kind) for kind in bench.KINDS}
        results["p176_intact"][0].update(status="pass", values={"peer_ox_end": 7.0, "peer_dmg_end": 1.0, "bit_dmg_end": 1e3})
        # A variant beside a stock whose damage is noise has no ratio, and the record still renders.
        results["p176_intact_g12"][0].update(status="pass", values={"peer_ox_end": 7.0, "peer_dmg_end": 2.0})
        results["p176_intact"][1].update(status="pass", values={"peer_ox_end": 7.0, "peer_dmg_end": 0.0})
        results["p176_intact_g12"][1].update(status="pass", values={"peer_ox_end": 7.0, "peer_dmg_end": 2.0})
        self.assertIsNone(record.damage_ratio(results["p176_intact_g12"][1], results["p176_intact"][1]))
        self.assertEqual(record.damage_ratio(results["p176_intact_g12"][0], results["p176_intact"][0]), 2.0)
        text = record.render(self.PROV, results, ["47"], {}, {}, record.params())
        self.assertIn("The abstol and junction-leakage changes exist only as DC benches", text)
        self.assertIn("the transient's sensitivity to solver tolerance or to junction leakage is not established here", text)
        self.assertIn("since only the DC benches vary them", text)
        self.assertIn(f"Run by Loom agents for #{record.ISSUE}.", text)
        self.assertEqual(list(table_mismatches(text)), [])

    def test_a_failed_upload_still_writes_the_record(self):
        store = record.evidence_store
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "record.md"
            with mock.patch.object(store, "publish_run", side_effect=store.EvidenceStoreError("down")):
                with self.assertRaises(store.EvidenceStoreError):
                    record.publish("body\n", path, "id", Path(td), Path(td))
            self.assertEqual(path.read_text(), "body\n" + record.NOT_STORED)

    def test_a_cleanup_failure_does_not_claim_the_files_are_unstored(self):
        store = record.evidence_store
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "record.md"
            with mock.patch.object(store, "publish_run", side_effect=store.EvidenceCleanupError("left")):
                with self.assertRaises(store.EvidenceCleanupError):
                    record.publish("body\n", path, "id", Path(td), Path(td))
            self.assertFalse(path.exists())

    def test_a_probability_next_to_one_is_not_printed_as_one_minus_zero(self):
        self.assertEqual(record.fmt_p(1 - 1e-12), "≈ 1")
        self.assertEqual(record.fmt_p(1 - 3e-7), "1 − 3e-07")

    def test_measured_corners_render_tables_with_consistent_columns(self):
        results = {}
        for kind in bench.KINDS:
            rows = self.rows(kind)
            results[kind] = rows
            if bench.SPECS[kind]["analysis"] != "tran":
                continue
            for i, row in enumerate(rows):
                if i == 1:
                    row["status"] = "incomplete"
                    continue
                if i > 2:
                    break
                row.update(status="pass", values={})
                for label, at in bench.TIMES:
                    t = at - 7.2e-6
                    for name, value in (("peer_ox", 7.5), ("col_ox", 1e-7), ("other_ox", 1e-7), ("far_ox", 1e-12),
                                        ("bit_ox", 8.5), ("bit_dmg", 1e3 * t), ("col_dmg", 1e-24),
                                        ("other_dmg", 1e-24), ("far_dmg", 1e-24), ("peer_dmg", 1e3 * t + 1e-9)):
                        row["values"][f"{name}_{label}"] = value
                    if label in ("8u", "end"):
                        for node in ("pl", "wl", "inh", "bl", "rail", "cp", "cpi", "colcn", "colci", "othercn", "otherci", "farci", "ox"):
                            row["values"][f"{node}_{label}"] = 1.0
        text = record.render(self.PROV, results, ["47"], {"a-b": ("1", "2")}, {"p176_intact-ss": {("ss", -40, 3, 8.75): ["singular_matrix"]}}, record.params())
        self.assertIn("| 7.2 µs | 7.5 | 1e-09 | 2.19e-14 |  |  |  |", text)
        self.assertIn("| 998.5 ms | 7.5 | 998.5 | 1 | 1 | 1 | 1 |", text)
        self.assertIn("reaches 1 at 1.007 ms after the start of the run.", text)
        # The incomplete corner and the rest of the deck, each with its reason.
        self.assertIn("**p176_intact**: engine: ss -40 3.3 8.5 (incomplete), ss 27 3 8.75 (missing), ", text)
        self.assertIn("| ss -40 3.3 8.5 | incomplete | incomplete | incomplete | incomplete | — | incomplete | incomplete | incomplete |", text)
        self.assertIn("| ss -40 3 8.75 | 7.5 | 7.5 | 0.0008 | 998.5 | 1.007 ms | 998.5 | 7.5 | 998.5 |", text)
        self.assertIn("p176_intact-ss: 1 corner(s), singular_matrix", text)
        self.assertIn("| a-b | `1` | `2` |", text)
        self.assertEqual(list(table_mismatches(text)), [])


class StoppedRun(unittest.TestCase):
    """A temporary run of the driver against a stand-in fleet, stopped in flight, then the recorder on it."""

    KIND = "p176_intact"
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
                provenance, results, versions, hashes, warnings, failures = record.load(root, paths, stopped=True)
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
            self.assertEqual(sorted(n for n in final if n.startswith(f"{kind}-ss/")),
                             [f"{kind}-ss/body.spice", f"{kind}-ss/request.json", f"{kind}-ss/submit-error.json"])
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
            # Every deck without a report counts as missing, by its own reason.
            self.assertEqual(failures, {f"{kind}-ff": self.REFUSED} | {f"{kind}-{p}": self.UNSENT for p in ("ss", "fs", "sf")})
            self.assertEqual(sorted(hashes), sorted(f"{kind}-{p}" for p in corners.MOS_CORNERS))
            self.assertFalse(hashes[f"{kind}-typical"][1].startswith("no report;"))
            for name in failures:
                self.assertEqual(hashes[name], (deck_runner.sha256(root / name / "body.spice"),
                                                 f"no report; submit-error.json {deck_runner.sha256(root / name / 'submit-error.json')}"))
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

    def test_a_stopped_record_finalizes_its_stock_run_too(self):
        run_id, stock = "20000101-000000-abcdef0", "19991231-235959-abcdef0"
        with tempfile.TemporaryDirectory() as td:
            here = Path(td)
            (here / "records").mkdir()
            prov = dict(Record.PROV, run=run_id, benches=[self.KIND])
            loaded = (prov, {self.KIND: []}, ["47"], {}, {}, {})
            with mock.patch.object(record, "HERE", here), \
                    mock.patch.object(sys, "argv", ["record.py", run_id, "--stock-run", stock, "--finalize-stopped"]), \
                    mock.patch.object(record.pdk, "resolve_pdk"), \
                    mock.patch.object(record, "load", return_value=loaded) as load, \
                    mock.patch.object(record, "render", return_value="body\n"), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                record.main()
            self.assertEqual(load.call_args_list, [mock.call(here / ".work" / stock, mock.ANY, stopped=True),
                                                   mock.call(here / ".work" / run_id, mock.ANY, stopped=True)])


@unittest.skipUnless(shutil.which("ngspice"), "needs ngspice")
class Integrator(unittest.TestCase):
    def test_constant_rate_pulse_integrates_from_zero(self):
        deck = "\n".join([
            "* constant rate",
            bench.RUN,
            "Vrate rate 0 1e3",
            *bench.integrator("dmg", "v(rate)"),
            ".tran 1u 1m 0 1u",
            ".meas tran early FIND v(dmg) AT=1n",
            ".meas tran late FIND v(dmg) AT=1m",
            ".end",
        ])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rate.spice"
            path.write_text(deck + "\n")
            out = subprocess.run(["ngspice", "-b", str(path)], capture_output=True, text=True, cwd=tmp).stdout
        read = {m[1]: float(m[2]) for m in re.finditer(r"^(early|late)\s*=\s*(\S+)", out, re.M)}
        self.assertAlmostEqual(read["early"], 0, delta=1e-12)
        self.assertAlmostEqual(read["late"], 1.0, delta=1e-4)


@unittest.skipUnless(installed_pdk(), "needs klt, ngspice and gf180mcuD")
class Simulated(unittest.TestCase):
    """One local corner of each state: the pulse runs to its end and the readings agree with its story."""

    def simulated(self, kind, paths):
        body, request = bench.deck("typical", kind, paths.variant_dir, "local", [27], paths)
        request["backend"] = "local"
        request["corners"]["supply_v"] = {"vdd": [3.3], "vamp": [8.5]}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "body.spice").write_text(body)
            (directory / "request.json").write_text(json.dumps(request))
            result = klt.run_klt_or_exit(directory / "request.json", directory / ".work", "local",
                                         env=bench.bench.sim_env(paths))
        (row,) = [r for r in bench.grade(request, result, "local") if r["status"] != "missing"]
        self.assertEqual(row["status"], "pass", (kind, row.get("values")))
        self.assertEqual([d for c in result["corners"] for d in c.get("diagnostics") or []], [])
        return row["values"]

    def test_one_corner_of_each_state_runs_to_the_end(self):
        paths = installed_pdk()
        intact = self.simulated("p176_intact", paths)
        model = self.simulated("p176_model", paths)
        formed = self.simulated("p176_formed", paths)
        # The plate rises to VPP and stays there when the bit never forms.
        self.assertLess(intact["peer_ox_7u2"], intact["peer_ox_8u"])
        self.assertGreater(intact["pl_end"], 8.0)
        self.assertGreater(intact["peer_dmg_end"], 1)
        self.assertGreater(intact["bit_dmg_end"], intact["peer_dmg_end"])
        # The observed cell is the parent's peer in this state.
        self.assertEqual(intact["cp_8u"], intact["cpi_8u"])
        # Under the same model the bit forms within the first microsecond and the plate falls.
        self.assertGreater(model["peer_ox_7u3"], 6.0)
        self.assertGreater(model["bit_dmg_7u4"], 1)
        self.assertLess(model["pl_8u"], 1.0)
        self.assertLess(model["pl_end"], 0.3)
        self.assertLess(model["peer_dmg_end"], 0.01)
        self.assertEqual(model["peer_dmg_end"], model["peer_dmg_7u4"])
        # With formed peers the plate rises more slowly; the bit forms at 9 us as in the parent.
        self.assertLess(formed["peer_ox_7u2"], 5.0)
        self.assertGreater(formed["peer_ox_8u"], 6.5)
        self.assertLess(abs(formed["cp_8u"] - formed["pl_8u"]), 0.2)
        # The formed peers feed the collapsed plate from the inhibit line.
        self.assertLess(formed["pl_end"], 1.0)
        self.assertGreater(formed["pl_end"], 0.1)
        self.assertGreater(formed["peer_dmg_end"], model["peer_dmg_end"])
        # The other classes stay clear, and the operating point leaves about 1e-9 of damage
        # on every integrator through its DC path.
        for v in (intact, model, formed):
            for cls in ("col", "other", "far"):
                self.assertLess(v[f"{cls}_ox_end"], 0.01)
                self.assertLess(v[f"{cls}_dmg_end"], 1e-8)
            self.assertLess(abs(v["far_dmg_end"]), 1e-15)


if __name__ == "__main__":
    unittest.main()
