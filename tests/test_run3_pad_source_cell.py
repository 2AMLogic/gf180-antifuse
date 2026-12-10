"""Offline checks for sim/run3-pad-source-cell (issue #770).

The experiment re-measures the three PR #640 review findings on the Run 3
`array_3x3` cell as drawn with the VPP pad as source. These tests pin what the
evidence rests on and cannot check for itself:

- the drawn geometry is read from the LVS reference of the committed GDS, and
  the control width is the schematic netlist's own placeholder default;
- every deck wraps the committed cell (one breakdown event per endpoint
  deck), the pad-path decks are the committed program leg and selectors around
  the nine drawn cells, and every swept supply key names a top-level element
  (the check `klt sim` refuses a request on);
- the requests use only `.meas` cards, DC-source supply sweeps, process
  bundles and the `monte_carlo` block, with the fleet's standing capacity wait;
- the statistical helpers and the record's verdicts: typed from saved
  measurements, "(no data)" when a deck saved nothing, and every table
  well-formed for scripts/check_markdown_tables.py.

unittest; also runs under pytest. No simulator is invoked. Deck-building
tests need the pinned gf180mcuD install (sim/harness/pdk.py) and are skipped
without it; everything else runs anywhere.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(ROOT / "scripts"))
from harness.modload import load_module  # noqa: E402
import check_markdown_tables as CMT  # noqa: E402

RE = load_module(ROOT / "sim" / "run3-pad-source-cell" / "run_experiment.py", "rps_run_experiment")
M, DECKS, RENDER = RE.M, RE.DECKS, RE.RENDER
REQUEST_KEYS = {"netlist", "engine", "backend", "batch", "measurements", "options", "models", "corners",
                "analysis", "monte_carlo"}
RECORD_ID = "20261205-000000-abcdef0"
HOOKS = ("inputs", "provenance_extras", "evidence_problem", "request_units", "saved_results", "run", "finish",
         "publish", "run_dir_for_rendering", "render_only")


def try_pdk():
    try:
        return M.BM.P.resolve_pdk()
    except M.BM.P.PDKNotFoundError:
        return None


class Geometry(unittest.TestCase):
    def test_drawn_geometry_is_the_committed_gds(self):
        """The two leaves of layout/array_3x3 at the dimensions its README records."""
        geo = M.drawn_geometry()
        self.assertEqual(set(geo), {"gmin", "g2x"})
        for leaf in geo.values():
            self.assertEqual(leaf["access_model"], "nfet_06v0")
            self.assertEqual(leaf["cap_model"], "cap_nmos_03v3")
            self.assertAlmostEqual(leaf["wacc"], 0.42e-6, places=15)
            self.assertAlmostEqual(leaf["lacc"], 0.70e-6, places=15)
            self.assertAlmostEqual(leaf["lcap"], 0.28e-6, places=15)
        self.assertAlmostEqual(geo["gmin"]["wcap"], 1.0e-6, places=15)
        self.assertAlmostEqual(geo["g2x"]["wcap"], 2.0e-6, places=15)

    def test_bench030_is_the_schematic_placeholder_default(self):
        """PR #640's bench width is the schematic netlist's default, and it is not the drawn one."""
        widths = M.access_widths()
        self.assertAlmostEqual(widths["bench030"], 0.30e-6, places=15)
        self.assertAlmostEqual(widths["drawn"], 0.42e-6, places=15)
        self.assertNotEqual(widths["bench030"], widths["drawn"])

    def test_parse_layout_reference_skips_blocks_and_rejects_a_lone_capacitor(self):
        text = ("* ref\n.subckt pg A G B VB\nXM1 A G B VB nfet_06v0 L=0.70u W=20u nf=1\n.ends\n"
                ".subckt leaf BL WL PL VB\nXM1 BL WL CN VB nfet_06v0 L=0.7u W=0.42u nf=1 m=1\n"
                "XC1 CN PL cap_nmos_03v3 c_width=1.0u c_length=0.28u m=1\n.ends\n"
                ".subckt top a b\nX1 a b 0 0 leaf\n.ends\n")
        leaves = M.parse_layout_reference(text)
        self.assertEqual(list(leaves), ["leaf"])
        self.assertAlmostEqual(leaves["leaf"]["wacc"], 0.42e-6)
        with self.assertRaises(ValueError):
            M.parse_layout_reference(".subckt lone a b\nXC1 a b cap_nmos_03v3 c_width=1.0u c_length=0.28u\n.ends\n")

    def test_one_ohm_is_the_first_ladder_rung_of_the_assumed_filament_distribution(self):
        params = M.breakdown_params()
        z = M.filament_z(1.0, params)
        self.assertAlmostEqual(M.filament_ohms(z, params), 1.0, places=9)
        self.assertEqual(M.z_grid(params)[0], z)
        self.assertAlmostEqual(M.filament_ohms(0.0, params), params["bd_rf_med"]["value"])
        self.assertEqual(M.z_grid(params)[-1], 0.0)
        self.assertEqual(params["bd_rf_med"]["provenance"], "assumed")


class Staging(unittest.TestCase):
    """The driver stages a deck write-once under a saved report (needs the pinned PDK)."""

    def test_stage_is_write_once_under_a_saved_report(self):
        pdk = try_pdk()
        if pdk is None:
            self.skipTest("pinned gf180mcuD install not found (sim/harness/pdk.py)")
        params = M.breakdown_params()
        with tempfile.TemporaryDirectory(prefix="rps-stage-") as tmp:
            rep = lambda d, sfx, mc: d / f"report{sfx}.json{'.gz' if mc else ''}"  # noqa: E731
            for deck in M.plan():
                bdir = Path(tmp) / deck.name
                reqs = RE.stage(deck, pdk, params, bdir)
                self.assertEqual(sorted(reqs), sorted(p.name[len("request"):-len(".json")] for p in bdir.glob("request*.json")))
                self.assertEqual(RE.stage(deck, pdk, params, bdir), reqs)            # no report: staged afresh
                sfxs = sorted(reqs)
                rep(bdir, sfxs[0], deck.mc).write_text("{}")
                (bdir / f"request{sfxs[-1]}.json").unlink()
                self.assertEqual(RE.stage(deck, pdk, params, bdir), reqs)            # only the missing request returns
                self.assertTrue((bdir / f"request{sfxs[-1]}.json").is_file() and rep(bdir, sfxs[0], deck.mc).is_file())
                (bdir / "body.spice").write_text("changed\n")
                self.assertIsNone(RE.stage(deck, pdk, params, bdir))                # never under a saved report
            self.assertFalse(RE.has_report(Path(tmp) / "hold_pl", "", True))
            self.assertTrue(RE.has_report(Path(tmp) / "hold_pl", "", False))


class Analysis(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(M.classify(1.0), "ok")
        self.assertEqual(M.classify(M.LATCHED), "ok")
        self.assertEqual(M.classify(0.0), "fail")
        self.assertEqual(M.classify(M.INTACT), "fail")
        self.assertEqual(M.classify(0.5), "inconclusive")
        self.assertEqual(M.classify(None), "inconclusive")

    def test_latch_time_interpolates_and_reports_never(self):
        self.assertIsNone(M.latch_time([(0.0, 0.0), (1e-9, 0.5), (2e-9, 0.98)]))
        self.assertAlmostEqual(M.latch_time([(0.0, 0.0), (1e-9, 0.0), (2e-9, 1.0)]), 1.98e-9)
        self.assertEqual(M.latch_time([(0.0, 1.0)]), 0.0)
        self.assertIsNone(M.latch_time([(0.0, None), (1e-9, None)]))

    def test_wilson(self):
        lo, hi = M.wilson(0, 10)
        self.assertEqual((lo, hi), (0.0, hi))
        self.assertLess(hi, 0.35)
        lo, hi = M.wilson(50, 100)
        self.assertAlmostEqual(lo, 0.4038, places=3)
        self.assertAlmostEqual(hi, 0.5962, places=3)
        self.assertTrue(all(x != x for x in M.wilson(0, 0)))      # n = 0: no interval

    def test_rows_of_reads_the_draws_the_state_and_the_sample_index(self):
        report = {"corners": [
            {"corner_id": "ff/10.000V/-40C/mc3", "process": "ff", "temperature_c": -40.0,
             "supply_v": {"vtrps": 10.0}, "status": "pass",
             "measurements": [{"name": "st_p50", "value": 1.0}, {"name": "ubd", "value": 0.25},
                              {"name": "tc", "value": None}]},
            {"corner_id": "ss/9.500V/125C", "process": "ss", "temperature_c": 125.0,
             "supply_v": {"vset": 9.5}, "status": "pass",
             "measurements": [{"name": "st_p50", "value": 0.0}]},
        ]}
        rows = M.rows_of("d", report)
        self.assertEqual(rows[0].mc, 3)
        self.assertIsNone(rows[1].mc)
        self.assertEqual(rows[0].supply, {"vtrps": 10.0})
        self.assertEqual(rows[0].corner, "ff/-40C")
        self.assertEqual(rows[0].get("ubd"), 0.25)
        self.assertIsNone(rows[0].get("tc"))

    def test_deck_names_are_unique_and_the_monte_carlo_decks_split_per_process(self):
        names = [d.name for d in M.plan()]
        self.assertEqual(len(names), len(set(names)))
        by_name = {d.name: d for d in M.plan()}
        self.assertEqual(sum(1 for d in M.plan() if d.mc), 2)
        self.assertEqual([n for n in names if "bench030" in n and n.startswith("end_bl")], [])
        self.assertEqual(len(DECKS.request_suffix("ff")), 3)
        self.assertEqual(DECKS.request_suffix(None), "")
        self.assertEqual(by_name["pad_mc_end"].name, "pad_mc_end")
        self.assertEqual([d.name for d in M.plan() if d.artifacts], ["hold_pl", "hold_bl", "pad_end", "pad_hold"])


class Decks(unittest.TestCase):
    """Every deck of the plan, built as the run builds it (needs the pinned PDK)."""

    @classmethod
    def setUpClass(cls):
        cls.pdk = try_pdk()
        if cls.pdk is None:
            raise unittest.SkipTest("pinned gf180mcuD install not found (sim/harness/pdk.py)")
        cls.params = M.breakdown_params()
        cls.tmp = tempfile.TemporaryDirectory(prefix="rps-decks-")
        cls.built = {}
        for deck in M.plan():
            cls.built[deck.name] = DECKS.build(deck, cls.pdk, Path(cls.tmp.name) / deck.name, cls.params)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def body(self, name):
        return "\n".join(l for l in self.built[name][0].splitlines() if not l.startswith("*"))

    def cells(self, name):
        return [l for l in self.body(name).splitlines() if " cell_candidate1_bd " in l]

    def test_every_deck_wraps_the_committed_cell_and_the_breakdown_element(self):
        for name in self.built:
            body = self.body(name)
            self.assertRegex(body, r"(?m)^\.include \S*design/breakdown/cell_candidates_bd\.spice$", name)
            self.assertIn(f".param bd_ebd = {M.VBD_EBD:.9g}", body, name)
            self.assertIn(".options gmin=1.000000e-13", body, name)
            self.assertNotIn("PWL(", body, name)      # swept sources are DC; klt refuses an alter on a waveform
            soft = len(self.cells(name)) + 1 if name.startswith("hold") else 0   # one pin per instance, one bias
            self.assertEqual(body.count("v(soft)"), soft, name)

    def test_hold_decks_are_a_forced_filament_ladder_at_both_widths(self):
        z = M.z_grid(self.params)
        for orient in M.ORIENTS:
            body, meas, supply = self.built[f"hold_{orient}"]
            cells = self.cells(f"hold_{orient}")
            self.assertEqual(len(cells), len(M.ACCESS_SETS) * len(M.GEOMS) * len(z))
            self.assertEqual(sum("prog=1 dyn=0" in c for c in cells), len(cells))
            self.assertEqual(sum("wacc=4.200000e-07" in c for c in cells), len(M.GEOMS) * len(z))
            self.assertEqual(sum("wacc=3.000000e-07" in c for c in cells), len(M.GEOMS) * len(z))
            self.assertIn(f"zrf={z[0]:.6f}", body)
            self.assertEqual(len(meas), len(cells) * 10)
            self.assertEqual(supply["vset"], [p for p in M.PIN_V for _ in M.WL_V] if orient == "pl" else list(M.PIN_V))
            if orient == "pl":
                self.assertEqual(supply["vwl"], [w for _ in M.PIN_V for w in M.WL_V])
                self.assertIn("VWL vwl 0 DC 3.3", body)
                self.assertIn("BWL wlg 0 V = 'v(vwl)*v(soft)'", body)
                self.assertTrue(all(" wlg drv" in c for c in cells))
            else:
                self.assertNotIn("vwl", supply)
                self.assertIn("BVDD vdd 0 V = 'v(vddset)*v(soft)'", body)
                self.assertEqual(body.count("V = 'v(vdd) + v(pin"), len(cells))      # the committed `ride` gate drive
        self.assertEqual(sum(l.startswith("RB") for l in self.body("hold_pl").splitlines()),
                         len(z) * len(M.GEOMS) * len(M.ACCESS_SETS))

    def test_endpoint_decks_hold_one_breakdown_event_and_sample_the_state(self):
        for deck in M.plan():
            if deck.kind != "end":
                continue
            body, meas, supply = self.built[deck.name]
            cells = self.cells(deck.name)
            self.assertEqual(len(cells), 1, deck.name)
            self.assertIn(" bden=1 prog=0 dyn=1", cells[0])
            self.assertIn(" rb=1.061000e+04 ", body)
            self.assertIn(" rb=1.061000e+04 cp=7.500000e-14\n", body)
            names = [m["name"] for m in meas]
            for t in M.ST_SAMPLES_NS:
                self.assertIn(f"st_{RENDER.ttag(t)}", names)
            self.assertEqual(names.count("st_p50"), 1)
            self.assertFalse(any(" WHEN " in m["spice"] for m in meas), deck.name)   # fleet-runner safe
            self.assertEqual(supply, {"vtrps": [float(t) for t in (M.TRP_PS_MC if deck.mc else M.TRP_PS_FIXED)]})
            if deck.mc:
                self.assertIn("ubd={ubd_s} zrf={zrf_s}", cells[0])
                self.assertIn(f".param ubd_s={{min(max(aunif(0.5,0.5),{M.UB_FLOOR:g}),{1 - M.UB_FLOOR:g})}}", body)
                self.assertIn(".param zrf_s={agauss(0,1,1)}", body)
                self.assertTrue({"ubd", "zrf"} <= set(names))
            else:
                self.assertIn(f"ubd={M.Q_HI:g}", cells[0])
                self.assertEqual(deck.geom in M.GEOMS, True)

    def test_swept_supply_keys_name_top_level_elements(self):
        """klt refuses a key that names no element; the source is the card's first token."""
        for deck in M.plan():
            body, _meas, supply = self.built[deck.name]
            elements = {l.split()[0].lower() for l in body.splitlines() if l and not l.startswith(".")}
            for key in supply:
                self.assertIn(key.lower(), elements, f"{deck.name}: {key}")

    def test_requests_use_only_what_the_fleet_runner_has(self):
        for deck in M.plan():
            body, meas, supply = self.built[deck.name]
            reqs = DECKS.requests(deck, self.pdk, meas, supply, deck.t0)
            self.assertEqual(len(reqs), 5 if deck.mc else 1, deck.name)
            for suffix, req in reqs.items():
                self.assertLessEqual(set(req), REQUEST_KEYS, deck.name)
                self.assertEqual(req["backend"], "batch")
                self.assertGreaterEqual(req["batch"]["capacity_wait_s"], 600)
                self.assertEqual(req["engine"], "ngspice")
                self.assertTrue(all(set(m) == {"name", "spice", "unit"} and m["spice"].startswith(".meas tran ")
                                    for m in req["measurements"]), deck.name)
                self.assertEqual(req["corners"]["temperature_c"], list(M.TEMPS))
                self.assertEqual(req["corners"]["supply_v"], supply)
                self.assertEqual(req["analysis"], {"kind": "tran", "args": f"{M.fmt(M.TSTEP)} {M.fmt(DECKS.t_stop(deck.t0))} uic"})
                self.assertEqual(len({p["name"] for p in req["corners"]["process"]}), 5 if not deck.mc else 1)
                for p in req["corners"]["process"]:
                    self.assertEqual(p["sections"][1], f"moscap_{p['name']}" if p["name"] in ("typical", "ff", "ss")
                                     else {"fs": "moscap_ff", "sf": "moscap_ss"}[p["name"]])
                if deck.mc:
                    self.assertEqual(req["monte_carlo"], {"n": M.MC_N, "seed": M.proc_seed(suffix[1:]), "vary": M.MC_VARY})
                else:
                    self.assertNotIn("monte_carlo", req)
                self.assertEqual(req["options"]["keep_artifacts"], deck.artifacts)
            if deck.mc:
                seeds = {r["monte_carlo"]["seed"] for r in reqs.values()}
                self.assertEqual(len(seeds), 5)

    def test_pad_decks_are_the_committed_path_around_the_nine_drawn_cells(self):
        for formed in (False, True):
            name = "pad_hold" if formed else "pad_end"
            body, _meas, supply = self.built[name]
            for net in M.PAD_NETLISTS:
                self.assertRegex(body, rf"(?m)^\.include \S*design/netlists/{net}\.spice$")
            self.assertIn("XLEGS prog_en read_en vdd 0 blg vpp rbt program_leg", body)
            self.assertIn("BVDDH vddh 0 V = 'v(vdd) + v(vpp)'", body)            # `ride`: the drive that reaches the cell
            self.assertIn("BPEN prog_en 0 V = 'v(vdd)*v(ramp)'", body)           # the sequencer's step, not a pin edge
            for i in range(3):
                self.assertIn(f"XPR_{i} pl_{i} wl_{i} 0 0 pg_n06", body)         # the plate return is VSS (committed)
                self.assertIn(f"XPC_{i} blg cg_{i} bl_{i} 0 pg_n06", body)
                self.assertIn(f"XLR_{i} rsel{i} vddl 0 wl_{i} rgb_{i} vddh ls_hv06", body)
            cells = [l for l in body.splitlines() if l.startswith("Xc_")]
            self.assertEqual(len(cells), 9)
            self.assertEqual([c.split()[0] for c in cells if "cell_candidate1_bd" in c], ["Xc_1_1"])
            self.assertEqual(sum("wacc=4.200000e-07" in c for c in cells), 9)
            for r in range(3):
                for c in range(3):
                    line = next(x for x in cells if x.startswith(f"Xc_{r}_{c} "))
                    self.assertIn(f"wcap={M.fmt(1.0e-6 if (r + c) % 2 == 0 else 2.0e-6)}", line)
            self.assertIn("prog=1 dyn=0" if formed else "prog=0 dyn=1", next(c for c in cells if "cell_candidate1_bd" in c))
            pins = M.PIN_V if formed else M.PIN_PAD_END
            # klt zips supply arrays by index: every array repeats to the full cross product
            self.assertEqual(len(supply["vdd"]), len(supply["vpp"]))
            pairs = sorted({(v, p) for v in M.VDD_V for p in pins})
            self.assertEqual(sorted(set(zip(supply["vdd"], supply["vpp"], strict=True))), pairs)   # the cross product
            self.assertEqual(len(supply["vdd"]), len(pairs))
            mc_body, _mc_meas, mc_supply = self.built["pad_mc_end"]
            self.assertEqual(sorted(set(zip(mc_supply["vdd"], mc_supply["vpp"], strict=True))),
                             sorted((M.VDD_NOM, p) for p in M.PIN_PAD_END))
            self.assertEqual(supply["vpp"], list(pins) * len(M.VDD_V))


def _hold_rows(deck, pairs, current=300e-6):
    """15 PVT rows of one hold deck at both static WL biases, one (pair -> volts) map on every instance."""
    z1 = M.ztag(M.filament_z(1.0, M.breakdown_params()))
    rows = []
    for vwl in M.WL_V:
        for proc in ("typical", "ff", "ss", "fs", "sf"):
            for temp in M.TEMPS:
                values = {}
                for tag in (f"bench030_gmin_{z1}", f"bench030_g2x_{z1}", "drawn_gmin_" + z1, "drawn_g2x_" + z1,
                            "drawn_gmin_zp00000", "drawn_g2x_zp00000", "bench030_gmin_zp00000", "bench030_g2x_zp00000"):
                    values.update({f"{tag}_i": current, f"{tag}_vcn": 8.0, f"{tag}_vdrv": 8.3})
                    values.update({f"{tag}_{k}": volts for k, volts in pairs.items()})
                rows.append(M.Row(deck, f"{proc}_x", proc, temp, {"vset": M.PIN_HOLD_REF, "vwl": vwl}, "pass", values))
    return rows


def _end_rows(deck, latched_at):
    """Rows of one fixed endpoint deck: 15 PVT x both leaves at each rise, latched per ``latched_at``."""
    rows = []
    for trp in M.TRP_PS_FIXED:
        on = latched_at(trp)
        for proc in ("typical", "ff", "ss", "fs", "sf"):
            for temp in M.TEMPS:
                values = {f"st_{RENDER.ttag(t)}": (1.0 if on and t >= 49 else 0.0) for t in M.ST_SAMPLES_NS}
                values.update(st_p50=values["st_p50"], ubd=M.Q_HI, zrf=0.0)
                rows.append(M.Row(deck, f"{proc}_y", proc, temp, {"vtrps": float(trp)}, "pass", values))
    return rows


class Record(unittest.TestCase):
    PROV = {"git_sha": "abcdef0", "dirty": False, "breakdown_params": M.breakdown_params(),
            "inputs": {"design/breakdown/breakdown_params.spice": "0" * 64}}

    @staticmethod
    def _states(latch_ns):
        """st samples that step 0 -> 1 just before ``latch_ns`` (None: never latch)."""
        out = {}
        for t in M.ST_EARLY_NS + M.ST_SAMPLES_NS:
            out[f"st_{RENDER.ttag(t)}"] = 0.0 if latch_ns is None or t < latch_ns else 1.0
        return out

    def results(self, pairs=(("bc", 8.0), ("cj", 8.0)), current=300e-6, latch=lambda trp: trp <= 1000):
        res = {}
        for orient in M.ORIENTS:
            deck = f"hold_{orient}"
            res[deck] = M.DeckResult(deck, "pass", [{"status": "pass", "remote": None, "error": None, "engine": "47"}],
                                     _hold_rows(deck, dict(pairs), current))
        for orient, access in (("pl", "bench030"), ("pl", "drawn"), ("bl", "drawn")):
            for geom in M.GEOMS:
                for pin in (M.PIN_END_REF, M.PIN_END_CONTROL):
                    deck = f"end_{orient}_{access}_{geom}_v{('%g' % pin).replace('.', 'p')}"
                    res[deck] = M.DeckResult(deck, "pass", [], _end_rows(deck, latch if pin == M.PIN_END_REF
                                                                          else lambda _t: False))
        pvt = [(p, t) for p in ("typical", "ff", "ss", "fs", "sf") for t in M.TEMPS]
        mc = []
        for trp in M.TRP_PS_MC:
            for proc, temp in pvt:
                for k in range(10):
                    ok = k < (10 if trp < 3000 else 4)
                    values = {**self._states(48.5 if ok else None), "ubd": 0.1 * k, "zrf": 0.0}
                    mc.append(M.Row("end_mc_pl_drawn_gmin_v9p65", f"x/mc{k}", proc, temp, {"vtrps": float(trp)},
                                    "pass", values, k))
        res["end_mc_pl_drawn_gmin_v9p65"] = M.DeckResult("end_mc_pl_drawn_gmin_v9p65", "pass", [], mc)
        pad, pad_mc, hold = [], [], []
        for pin in M.PIN_PAD_END:
            for proc, temp in pvt:
                for k in range(10):
                    ok = k < (10 if pin >= M.PIN_END_REF else 3)
                    pad_mc.append(M.Row("pad_mc_end", "y", proc, temp, {"vdd": M.VDD_NOM, "vpp": pin}, "pass",
                                        {**self._states(25.0 if ok else None), "ubd": 0.05 * k, "zrf": 0.0}, k))
                for vdd in M.VDD_V:
                    pad.append(M.Row("pad_end", "y", proc, temp, {"vdd": vdd, "vpp": pin}, "pass",
                                     {**self._states(24.0 if pin >= M.PIN_END_REF else None), "ubd": M.Q_HI, "zrf": 0.0,
                                      "blg_p2": 7.3, "blg_p5": 9.3, "blg_pre": 2.9}))
        for pin in M.PIN_V:
            for proc, temp in pvt:
                for vdd in M.VDD_V:
                    hold.append(M.Row("pad_hold", "z", proc, temp, {"vdd": vdd, "vpp": pin}, "pass",
                                      {"ipin_dead": 0.8e-3, "ipin_mx": 1.9e-3, "vbl_dead": 3.8,
                                       **{f"sel_{k}": 13.0 for k in M.ACCESS_PAIRS}}))
        res["pad_end"] = M.DeckResult("pad_end", "pass", [], pad)
        res["pad_mc_end"] = M.DeckResult("pad_mc_end", "pass", [], pad_mc)
        res["pad_hold"] = M.DeckResult("pad_hold", "pass", [], hold)
        return res

    def test_control_that_reproduces_pr640_types_reproduced(self):
        text = RENDER.findings(self.results(current=M.PR640["drawn_hold_supply_a"]), M.breakdown_params())
        self.assertIn("30/30 at 10 ps", text)
        self.assertIn("PL-driven: 307.583 uA (typical/-40C); 15/15 PVT points over 270 uA, 0/15 over 1 mA", text)
        self.assertIn("The control reproduces PR #640 (30/30 to 0/30)", text)
        self.assertIn("**REPRODUCED** in both orientations", text)
        self.assertIn("**REPRODUCED** as a measurement", text)
        self.assertIn("not a limit on `main`", text)

    def test_a_control_that_differs_from_pr640_says_so(self):
        text = RENDER.findings(self.results(latch=lambda trp: trp <= 3000), M.breakdown_params())
        self.assertNotIn("The control reproduces PR #640", text)
        self.assertIn("The control reads 30/30 at 10 ps and 30/30 at 3 ns (PR #640: 30/30 and 0/30)", text)
        self.assertIn("Monte Carlo, PL-driven drawn: 150/150 at 10 ps", text)

    def test_a_cell_within_every_limit_is_refuted(self):
        text = RENDER.findings(self.results(pairs=(("bc", 1.0), ("cj", 1.0)), current=100e-6), M.breakdown_params())
        self.assertIn("**REFUTED**: no access terminal pair exceeds 6.0 V", text)
        self.assertIn("**REFUTED**: the drawn cell stays under 270 uA", text)

    def test_changed_input_refuses_render_and_resume_before_reusing_or_staging_decks(self):
        with tempfile.TemporaryDirectory() as tmp:
            exp = Path(tmp)
            root = exp / "corners" / RECORD_ID
            root.mkdir(parents=True)
            inputs = RE.input_hashes()
            inputs["design/netlists/program_leg.spice"] = "a" * 64
            (root / "run-provenance.json").write_text(json.dumps({"decks": ["hold_pl"], "inputs": inputs}))
            args = Namespace(resume=RECORD_ID, only=None, workers=1)
            pdk = Namespace(variant="gf180mcuD", revision="pinned", variant_dir=exp / "gf180mcuD")
            with mock.patch.object(RE, "THIS_DIR", exp), mock.patch.dict(os.environ), \
                    mock.patch.object(RE, "stage") as stage, mock.patch.object(RE, "submit") as submit, \
                    redirect_stderr(StringIO()) as err:
                self.assertNotEqual(RE.render_only(RECORD_ID, None), 0)
                self.assertNotEqual(RE.run(pdk, {}, args), 0)
            self.assertEqual(err.getvalue().count("input hashes differ for design/netlists/program_leg.spice"), 2)
            stage.assert_not_called()
            submit.assert_not_called()
            self.assertFalse((exp / "netlist-snapshots").exists())
            self.assertFalse((exp / "records").exists())

    def test_missing_decks_read_no_data(self):
        text = RENDER.findings({}, M.breakdown_params())
        rows = [l for l in text.splitlines() if l.startswith("| ") and not l.startswith("| ---")]
        self.assertEqual(len(rows), 4)                      # the header and the three findings
        for row in rows[1:]:
            self.assertTrue(row.endswith("| (no data) |"), row)
        record = RENDER.render("20261205-000000-abcdef0", {}, self.PROV, None, complete=False)
        self.assertEqual(list(CMT.mismatches(record)), [])
        self.assertIn("PARTIAL record", record)

    def test_record_tables_are_well_formed_and_carry_the_record_fields(self):
        results = self.results()
        for res in results.values():
            res.jobs = [{"status": "pass", "remote": {"job_id": "klt-sim-x", "runner_klt_version": "0.9.0"},
                         "error": None, "engine": "47"}]
        record = RENDER.render("20261205-000000-abcdef0", results, self.PROV, "a note", complete=False)
        self.assertEqual(list(CMT.mismatches(record)), [])
        for field in ("- **Record ID**", "- **Claim**", "- **Netlist provenance**", "- **Run note**: a note",
                      "- **Statistical convention**", "- **Corner matrix run**", "## Result", "## Links",
                      "- **Supersedes**: (none)", "- **Timestamp / author**", "PROVENANCE BANNER"):
            self.assertIn(field, record)
        self.assertIn("nfet_06v0 0.42 x 0.7 um", record)
        self.assertIn("cap_nmos_03v3 1 x 0.28 um", record)
        self.assertIn("klt-sim-x", record)
        self.assertIn("0.9.0", record)
        detail = record[record.index("### Control:"):record.index("## Limits of these decks")]
        self.assertNotIn("(no data)", detail)
        self.assertIn("0/30 at 3000 ps", record)
        for block in ("### Finding 1", "### Finding 2", "### Finding 3",
                      "### The committed path: pad, program leg, selectors, drawn cell", "## Limits of these decks"):
            self.assertIn(block, record)

    def test_hold_tables_read_the_worst_pair_and_count_the_budget(self):
        res = M.DeckResult("hold_pl", "pass", [], _hold_rows("hold_pl", {"bc": 8.2, "cj": 8.2, "gb": 3.3}))
        block = RENDER.stress_block(res, "pl", M.breakdown_params(), M.PIN_HOLD_REF, M.WL_V[0])
        self.assertIn("| `drawn` | gmin | 1 |", block)
        self.assertIn("| bc | 8.200 | typical/-40C | **over** |", block)       # a tie reads the first PVT point
        self.assertIn("| `drawn` | gmin | 10000 |", block)
        self.assertEqual(RENDER.stress_block(res, "bl", M.breakdown_params(), M.PIN_V[0], M.WL_V[1]), "(no data)")
        self.assertEqual(RENDER.stress_block(None, "bl", M.breakdown_params(), M.PIN_HOLD_REF, None), "(no data)")
        self.assertEqual(RENDER.current_block(None, "pl", M.breakdown_params()), "(no data)")
        self.assertEqual(RENDER.pin_ladder_block(None, None, M.breakdown_params()), "(no data)")
        self.assertEqual(RENDER.pad_fixed_block(None), "(no data)")
        self.assertEqual(RENDER.pad_hold_block(None), "(no data)")
        self.assertEqual(RENDER.mc_block(None, "x"), "(no data)")
        cur = RENDER.current_block(res, "pl", M.breakdown_params())
        # both leaves are pooled: the maximum is over the 15 PVT x 2 leaf points
        self.assertIn(f"| {M.PIN_HOLD_REF:g} | {M.WL_V[0]:g} | `drawn` | 1 ohm | 300.000 | typical/-40C | 30/30 | 0/30 |", cur)
        self.assertEqual(cur.count("| `drawn` |"), 2 * len({r.supply["vset"] for r in res.rows}) * len(M.WL_V))

    def test_latch_tables_pool_both_leaves(self):
        results = self.results()
        block = RENDER.endpoint_fixed(results, "pl", "drawn", M.PIN_END_REF)
        t = M.latch_time([(t * 1e-9, 0.0 if t < 49 else 1.0) for t in M.ST_SAMPLES_NS]) * 1e9
        self.assertIn(f"| 10 | 30/30 | 0 | 0 | {t:.2f} / {t:.2f} / {t:.2f} | 30/30 | 30/30 | 30/30 | 30/30 |", block)
        self.assertIn("| 2000 | 0/30 | 30 | 0 | none | 0/30 | 0/30 | 0/30 | 0/30 |", block)
        mc = RENDER.mc_block(results.get("end_mc_pl_drawn_gmin_v9p65"), "rise [ps]")
        lo = M.wilson(150, 150)[0]
        self.assertIn(f"| 10 | **all PVT pooled** | 150 | 150 | 0 | 1.000 | [{100 * lo:.1f}, 100.0] | 1.000 |", mc)
        lo, hi = M.wilson(60, 150)
        self.assertIn(f"| 3000 | **all PVT pooled** | 150 | 60 | 0 | 0.400 | [{100 * lo:.1f}, {100 * hi:.1f}] | 0.400 |", mc)
        self.assertIn("| 3000 | ff/27C | 10 | 4 | 0 | 0.400 |", mc)
        self.assertEqual(RENDER.endpoint_fixed(results, "bl", "bench030", M.PIN_END_REF), "(no data)")


class Facade(unittest.TestCase):
    def test_dir_lists_the_library_surface(self):
        d = dir(RE)
        for n in ("wilson", "latch_time", "Deck", "plan", "drawn_geometry", "build", "requests", "snapshot",
                  "render", "findings", "probe", "run", "finish", "publish", "render_only", "main"):
            self.assertIn(n, d, n)
        for n in HOOKS:                                      # what sim/harness/deck_runner.py calls on the driver
            self.assertIn(n, d, n)

    def test_library_names_resolve_live(self):
        self.assertIs(RE.wilson, M.wilson)
        self.assertIs(RE.build, DECKS.build)
        self.assertIs(RE.render, RENDER.render)
        for n in ("wilson", "build", "render"):
            self.assertNotIn(n, vars(RE))

    def test_no_process_outlives_a_deferred_run(self):
        """--defer returns before the record is written; the finish is a separate step."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ), redirect_stdout(io.StringIO()):
            for defer in (True, False):
                exp = Path(tmp) / str(defer)
                pdk = Namespace(variant="gf180mcuD", revision="pinned", variant_dir=exp / "gf180mcuD")
                args = Namespace(resume=None, only=None, workers=1, note=None, defer=defer)
                with mock.patch.object(RE, "THIS_DIR", exp), \
                        mock.patch.object(RE, "provenance", return_value="{}"), \
                        mock.patch.object(RE, "stage", return_value={"": {}}), \
                        mock.patch.object(RE, "submit", return_value=("pass", None)), \
                        mock.patch.object(RE.M, "report_paths", return_value=[]), \
                        mock.patch.object(RE.M, "load_deck", return_value=M.DeckResult("deck", "pass")), \
                        mock.patch.object(RE, "finish", return_value=0) as finish, \
                        redirect_stderr(StringIO()):
                    self.assertEqual(RE.run(pdk, {}, args), 0)
                self.assertEqual(finish.call_count, 0 if defer else 1, "--defer" if defer else "a full run")


if __name__ == "__main__":
    unittest.main()
