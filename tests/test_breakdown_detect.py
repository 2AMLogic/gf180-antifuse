"""Offline checks for sim/breakdown-detect (issue #813).

The experiment records what a detector on the program leg would see at
breakdown, on the committed path, over the assumed filament distribution and
PVT: the intact-cell and the post-breakdown value of V(RB_TOP), V(BL), the
switch drop, the ballast drop and the leg current, and the separation between
the two states. These tests pin what the evidence rests on and cannot check
for itself:

- the bench is the reference `pad` decks' PVT matrix inside the 9.85 V pin
  bound, the filament draws are the assumed distribution's, and every deck
  wraps the committed netlists, the drawn cell and the breakdown wrapper;
- the leg drives the wired side (`BLG_I`) in `sig_bl` and the swapped side
  (`PLG_I`, the PL-driven comparison) in `sig_pl`, with the other side held
  at 0 V, `READ_EN` low and the `ride` drive; the selected site alone carries
  the element, inert in the intact copy and forced formed in the others;
- every swept supply key names a top-level element (the check `klt sim`
  refuses a request on), every process bundle carries its MOS section, the
  requests use only `.meas` cards, DC-source sweeps and process bundles with
  the fleet's standing capacity wait;
- a current is never a point reading (the trapezoidal ring), a voltage is;
- the settling and separation rules are typed from saved measurements: a
  missing reading is no verdict, never a pass; "separates at every corner"
  and "one common threshold" are different statements; "none separates" is a
  valid result; and every table is well-formed for scripts/check_markdown_tables.py.

unittest; also runs under pytest. No simulator is invoked. Deck-building
tests need the pinned gf180mcuD install (sim/harness/pdk.py) and are skipped
without it; everything else runs anywhere.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import re
import sys
import tempfile
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from io import StringIO
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
sys.path.insert(0, str(ROOT / "scripts"))
from harness import evidence_store as ES  # noqa: E402
from harness import report as R  # noqa: E402
from harness.modload import load_module  # noqa: E402
from harness.tests.test_evidence_store import GET_STUB  # noqa: E402
from harness.tests.test_klt import REPORT_09, remote_block  # noqa: E402
import check_markdown_tables as CMT  # noqa: E402

EXP = ROOT / "sim" / "breakdown-detect"
RE = load_module(EXP / "run_experiment.py", "bd_run_experiment")
CAPTURE = load_module(EXP / "capture.py", "sim_bd_capture")
M, DECKS, RENDER = RE.M, RE.DECKS, RE.RENDER
REQUEST_KEYS = {"netlist", "engine", "backend", "batch", "measurements", "options", "models", "corners", "analysis", "remote"}
DECK_NAMES = ("sig_bl", "sig_pl")
RECORD_ID = "20261205-000000-abcdef0"
WRAPPED = ("design/breakdown/cell_candidates_bd.spice", "design/netlists/leg_interlock.spice",
           "design/netlists/program_leg.spice", "design/netlists/ls_hv06.spice", "design/netlists/pg_n06.spice")
PROV = {"git_sha": "abcdef0", "dirty": False, "decks": list(DECK_NAMES), "inputs": {}}
PROCS = ("typical", "ff", "ss", "fs", "sf")
TEMPS = (-40.0, 27.0, 125.0)


def try_pdk():
    try:
        return M.BM.P.resolve_pdk()
    except M.BM.P.PDKNotFoundError:
        return None


# ---------------------------------------------------------------------------
# Synthetic readings: one unit's copies from a closed-form model
# ---------------------------------------------------------------------------

def spike(s: float, tau: float) -> float:
    """A decaying edge transient that peaks at 1 when s = tau."""
    return s * math.exp(-s / tau) / (tau * math.exp(-1))


def deadline_values(process: str, temp: float, vpp: float, formed: bool, z: float | None) -> dict:
    """The deadline values of one copy: a formed cell sags the line and draws current, an intact one does not."""
    pi, ti = PROCS.index(process), TEMPS.index(temp)
    if formed:
        drop = (3.0, 2.5, 2.0, 1.5, 1.2, 0.9, 0.6)[M.Z_SIGMAS.index(z)] * (1 + 0.01 * pi + 0.005 * ti)
        cur = drop / 7500.0 * (1 - 0.02 * pi) * (1 + 0.001 * ti)
    else:
        drop, cur = 1e-4 * (1 + pi), 1e-12 * (1 + pi) * (1 + ti)
    d = {"vrbt": vpp - cur * 150.0, "dbal": drop, "dsw": cur * 150.0, "ivpp": cur * 1.001, "ibl": cur}
    d["vbl"] = d["vrbt"] - drop
    return d


def sig_values(process: str, temp: float, supply: dict) -> dict:
    """Every reading of one unit: the node voltages rise, the drops and currents spike then decay."""
    vpp, v = supply["vpp"], {}
    for tag, formed, z in M.copies():
        d = deadline_values(process, temp, vpp, formed, z)
        tau = 1.0 if formed else 0.5                       # a formed line rises no faster than an intact one
        for o in M.OBS:
            base = f"{tag}_{o.key}_"

            def x(s: float, o=o, d=d, tau=tau) -> float:
                if o.key in ("vrbt", "vbl"):
                    return d[o.key] * (1 - math.exp(-s / tau))
                return d[o.key] + (1.0 if o.unit == "V" else 1e-3) * spike(s, tau)

            v[base + "pre"] = 0.0
            for s in M.SAMPLES_NS:
                v[base + M.ttag(s)] = x(s)
            v[base + "emn"] = min(0.0, min(x(s) for s in M.SAMPLES_NS if s <= 10.0))
            v[base + "emx"] = max(x(s) for s in M.SAMPLES_NS if s <= 10.0)
            v[base + "smn"], v[base + "smx"] = min(x(s) for s in M.SAMPLES_NS if s >= 40.0), max(x(s) for s in M.SAMPLES_NS if s >= 40.0)
            if o.unit == "A":                              # the settled mean, and the ring the window's extremes show
                v[base + "sav"] = d[o.key]
                v[base + "smn"], v[base + "smx"] = d[o.key] - 1e-6, d[o.key] + 1e-6
        v[f"{tag}_vcn"], v[f"{tag}_vcell"] = (0.0 if not formed else d["dbal"]), d["vbl"]
    return v


def rows(deck: str, values=sig_values) -> list:
    """One passing row per PVT point and supply setting of a deck."""
    out = []
    for proc in M.PROCESS:
        for temp in M.TEMPS:
            for supply in M.points():
                out.append(M.Row(deck, f"{proc[0]}/{temp:g}C", proc[0], temp, dict(supply), "pass",
                                 values(proc[0], temp, supply)))
    return out


def results(**overrides):
    res = {name: rows(name) for name in DECK_NAMES}
    res.update(overrides)
    return {name: M.DeckResult(name, "pass", [{"status": "pass", "remote": {"job_id": "klt-sim-x",
                                                           "runner_klt_version": "0.9.0"}, "error": None, "engine": "47"}], r)
            for name, r in res.items()}


def overlapping_rows(deck: str) -> list:
    """Every copy reads as the intact one does, so no observable separates anywhere."""
    out = []
    for proc in M.PROCESS:
        for temp in M.TEMPS:
            for supply in M.points():
                intact = {k: v for k, v in sig_values(proc[0], temp, supply).items() if k.startswith(M.INTACT + "_")}
                values = dict(intact)
                for tag, _formed, _z in M.copies()[1:]:            # every formed copy reads as the intact one
                    values.update({k.replace(M.INTACT + "_", tag + "_", 1): v for k, v in intact.items()})
                out.append(M.Row(deck, f"{proc[0]}/{temp:g}C", proc[0], temp, dict(supply), "pass", values))
    return out


# ---------------------------------------------------------------------------
# The model
# ---------------------------------------------------------------------------

class Model(unittest.TestCase):
    def test_plan_names_the_signature_front_end_and_capture_decks(self):
        self.assertEqual([d.name for d in M.plan()],
                         [*DECK_NAMES, "fe_det", "fe_lat", "fe_stress", "fe_intact", "fe_idle", "fe_mc"])
        self.assertEqual([d.orient for d in M.plan() if d.kind == "sig"], ["bl", "pl"])
        self.assertEqual(RENDER.DECKS, DECK_NAMES)

    def test_the_bench_is_the_reference_pad_decks_matrix_inside_the_pin_bound(self):
        self.assertEqual(M.PAD_V, (9.50, 9.60, 9.65, 9.75, 9.85))        # the reference ladder minus its 10.0 V rung
        self.assertLessEqual(max(M.PAD_V), M.PAD_BOUND_V)
        self.assertEqual((M.PAD_BOUND_V, M.VDD_V, M.VDD_NOM), (9.85, (2.97, 3.30, 3.63), 3.3))
        self.assertEqual([p[0] for p in M.PROCESS], list(PROCS))
        for mos, cap, res in M.PROCESS:
            self.assertEqual(cap, {"typical": "moscap_typical", "ff": "moscap_ff", "ss": "moscap_ss",
                                   "fs": "moscap_ff", "sf": "moscap_ss"}[mos])
            self.assertEqual(res, {"typical": "res_typical", "ff": "res_ff", "ss": "res_ss",
                                   "fs": "res_ff", "sf": "res_ss"}[mos])
        self.assertEqual(M.TEMPS, TEMPS)
        points = M.points()
        self.assertEqual(len(points), 3 * 5)                               # x 15 PVT points = 225 units to a deck
        self.assertEqual((points[0], points[4], points[5]), ({"vdd": 2.97, "vpp": 9.5}, {"vdd": 2.97, "vpp": 9.85},
                                                              {"vdd": 3.3, "vpp": 9.5}))   # VDD is the outer axis

    def test_the_filament_draws_are_the_assumed_distributions(self):
        params = M.RPSM.breakdown_params()
        ohms = M.formed_ohms(params)
        self.assertEqual((params["bd_rf_med"]["value"], params["bd_rf_sig"]["value"]), (1e4, 0.7))
        self.assertAlmostEqual(ohms["zm3"], 1e4 * math.exp(-2.1), places=6)      # about 1.22 kohm
        self.assertEqual(ohms["zp0"], 1e4)                                      # the median
        self.assertAlmostEqual(ohms["zp3"], 1e4 * math.exp(2.1), places=6)       # about 81.7 kohm, bd_zrf_wc
        self.assertEqual(params["bd_zrf_wc"]["value"], 3.0)
        self.assertEqual(M.Z_SIGMAS, (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0))
        self.assertEqual(M.Z_TAGS, ("zm3", "zm2", "zm1", "zp0", "zp1", "zp2", "zp3"))
        self.assertEqual([c[0] for c in M.copies()], [M.INTACT, *M.Z_TAGS])
        self.assertTrue(all(c[1] for c in M.copies()[1:]) and not M.copies()[0][1])
        self.assertEqual(M.state(False), "bden=1 prog=0 dyn=0")
        self.assertEqual(M.state(True, -3.0), "bden=1 prog=1 dyn=0 zrf=-3.000000")
        self.assertNotIn("dyn=1", " ".join(M.state(f, z) for _, f, z in M.copies()))   # no copy integrates damage

    def test_the_sample_grid_and_the_windows(self):
        self.assertEqual(M.SAMPLES_NS, (0.5, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 25, 30, 40, 50))
        self.assertEqual((M.DEADLINE_NS, M.DEADLINE_TAG, M.ttag(0.5), M.ttag(12)), (50.0, "p50", "p0p5", "p12"))
        self.assertEqual((M.T0, M.T_OBS, M.T_EDGE, M.T_SET, M.T_STOP), (100e-9, 50e-9, 10e-9, 40e-9, 151e-9))
        self.assertEqual((M.TRP_PS, M.TSTEP, M.CP_PAD, M.GMIN, M.AVG_NS, M.SETTLE_FRACTION),
                         (10, 20e-12, 100e-15, 1e-13, 0.5, 0.01))
        self.assertEqual(M.SETTLED, {"V": ("smn", "smx"), "A": ("sav", "sav")})

    def test_the_observables_are_the_issues_list_with_the_current_in_both_branches(self):
        self.assertEqual([o.name for o in M.OBS],
                         ["V(RB_TOP)", "V(BL)", "V(VPP) - V(RB_TOP)", "V(RB_TOP) - V(BL)",
                          "leg current, VPP feed", "leg current, BL branch"])
        self.assertEqual([o.key for o in M.OBS if o.unit == "A"], ["ivpp", "ibl"])
        self.assertEqual(M.FORMED_ABOVE, {"vrbt": False, "vbl": False, "dsw": True, "dbal": True, "ivpp": True, "ibl": True})

    def test_a_unit_ngspice_did_not_converge_on_is_not_evidence(self):
        good = rows("sig_bl")
        self.assertTrue(M.DeckResult("sig_bl", "pass", [], good).ok)
        self.assertEqual(good[0].flags, ())
        flagged = M.DeckResult("sig_bl", "pass", [], good)
        worst = next(r for r in flagged.rows if r.process == "ff" and r.temp_c == 27.0)
        worst.values["in_vbl_p50"], worst.flags = 1.0, ("warning:nonconvergence",)
        self.assertEqual(flagged.unconverged, [worst.corner_id])
        self.assertEqual(flagged.flagged, [worst])
        self.assertFalse(flagged.ok)
        self.assertIn("**1 unit(s) did not converge and are not evidence**: " + worst.corner_id + ".",
                      RENDER.deck_status("sig_bl", {"sig_bl": flagged}))
        self.assertIn(f"**1 unit(s) carry an engine diagnostic**: `{worst.corner_id}` (warning:nonconvergence)",
                      RENDER.deck_status("sig_bl", {"sig_bl": flagged}))
        report = {"corners": [{"corner_id": "c", "process": "ff", "temperature_c": 27.0, "status": "pass",
                               "diagnostics": [{"severity": "warning", "code": "timestep_too_small", "message": "x"}],
                               "measurements": [{"name": "in_vbl_p50", "value": 1.0}]}]}
        self.assertEqual(M.rows_of("d", report)[0].flags, ("warning:timestep_too_small",))
        listed = M.DeckResult("sig_bl", "pass", [], M.rows_of("sig_bl", report))
        self.assertEqual(listed.unconverged, [])
        self.assertTrue(listed.ok)                                     # another diagnostic is listed, not refused
        self.assertIn("carry an engine diagnostic**: `c` (warning:timestep_too_small)", RENDER.deck_status("sig_bl", {"sig_bl": listed}))

    def test_render_only_refuses_a_deck_with_an_unconverged_unit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sig_bl").mkdir()
            (root / "run-provenance.json").write_text(json.dumps({"decks": ["sig_bl"], "inputs": RE.input_hashes()}))
            bad = M.DeckResult("sig_bl", "pass", [], rows("sig_bl"))
            bad.rows[0].flags = ("warning:nonconvergence",)
            wrote = []
            with mock.patch.object(RE, "run_dir_for_rendering", return_value=root), \
                    mock.patch.object(RE.M, "load_deck", return_value=bad), \
                    mock.patch.object(R, "write_once", side_effect=lambda *a: wrote.append(a)), \
                    mock.patch.object(RE, "THIS_DIR", root):
                self.assertEqual(RE.render_only(RECORD_ID, None), 1)
            self.assertEqual(wrote, [])


# ---------------------------------------------------------------------------
# The rules, on synthetic readings
# ---------------------------------------------------------------------------

class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = results()["sig_bl"]

    def test_the_settle_time_holds_through_the_deadline(self):
        row = self.res.rows[0]
        self.assertEqual((M.settle_ns(row, "vrbt"), M.settle_ns(row, "vbl")), (3.0, 3.0))   # within 1 % of a 1 - exp(-2s) rise
        self.assertEqual((M.settle_ns(row, "dsw"), M.settle_ns(row, "ivpp")), (4.0, 4.0))   # a decaying spike
        late = M.Row("d", "x", "typical", 27.0, {}, "pass", dict(row.values))
        late.values["in_vbl_p20"] = late.values["in_vbl_p50"] * 0.5                       # a late excursion
        self.assertEqual(M.settle_ns(late, "vbl"), 25.0)
        late.values["in_vbl_p40"] = None
        self.assertIsNone(M.settle_ns(late, "vbl"))
        self.assertIsNone(M.settle_ns(M.Row("d", "x", "typical", 27.0, {}, "pass", {}), "vbl"))

    def test_the_separation_is_signed_and_names_the_binding_readings(self):
        sep = M.gap(self.res.rows, "ibl", "p50", "p50", True)
        self.assertAlmostEqual(sep.value, 7.6544e-05, places=10)        # the smallest formed current over the largest intact one
        self.assertEqual(sep.intact.at, "sf/125C, VDD 2.97 V, VPP 9.5 V")
        self.assertEqual(sep.formed.at, "sf/-40C, VDD 2.97 V, VPP 9.5 V, z = +3")
        sep = M.gap(self.res.rows, "vbl", "smn", "smx", False)
        self.assertAlmostEqual(sep.value, 0.2615, places=6)             # the lowest intact line over the highest formed one
        self.assertEqual((sep.intact.at, sep.formed.at),
                         ("sf/125C, VDD 2.97 V, VPP 9.5 V", "typical/-40C, VDD 2.97 V, VPP 9.85 V, z = +3"))
        at9 = M.gap(RENDER.select(self.res.rows, vpp=9.5), "vbl", "smn", "smx", False)
        self.assertAlmostEqual(at9.value, 0.6115, places=6)
        self.assertEqual(at9.formed.at, "typical/-40C, VDD 2.97 V, VPP 9.5 V, z = +3")
        one = M.gap(self.res.rows[:1], "dbal", "smn", "smx", True)
        self.assertAlmostEqual(one.value, deadline_values("typical", -40.0, 9.5, True, 3.0)["dbal"]
                               - deadline_values("typical", -40.0, 9.5, False, None)["dbal"], places=12)
        blind = M.gap(self.res.rows, "ibl", M.SAMPLE_TAGS[0], M.SAMPLE_TAGS[0], True).value
        self.assertLess(blind, 0)                                       # at 0.5 ns the intact charging current is on the formed side
        self.assertGreater(M.gap(self.res.rows, "ibl", M.SAMPLE_TAGS[1], M.SAMPLE_TAGS[1], True).value, 0)

    def test_a_missing_reading_is_no_separation(self):
        hole = M.Row("d", "x", "typical", 27.0, {"vdd": 3.3, "vpp": 9.5}, "pass", dict(self.res.rows[0].values))
        del hole.values[f"{M.INTACT}_ibl_p50"]
        self.assertIsNone(M.gap([hole], "ibl", "p50", "p50", True).value)
        self.assertIsNone(M.earliest_sustained([hole], "ibl")[0])
        self.assertEqual(M.gap([hole], "ibl", "p50", "p50", True).intact.at, "-")
        self.assertTrue(M.corner_separates(hole, "ibl"))           # the settled reading is still there
        hole.values["zp3_ibl_sav"] = None
        self.assertIsNone(M.corner_separates(hole, "ibl"))
        self.assertIsNone(M.settled_gap([hole], "ibl", True).value)

    def test_separating_at_every_corner_and_a_common_threshold_are_different_statements(self):
        """V(RB_TOP) follows the pad: every corner separates on its own, the ladder as a whole does not."""
        self.assertTrue(all(M.corner_separates(r, "vrbt") for r in self.res.rows))
        self.assertLess(M.gap(self.res.rows, "vrbt", "smn", "smx", False).value, 0)
        for vpp in M.PAD_V:
            self.assertGreater(M.gap(RENDER.select(self.res.rows, vpp=vpp), "vrbt", "smn", "smx", False).value, 0)
        self.assertTrue(all(M.corner_separates(r, "vbl") for r in self.res.rows))
        self.assertGreater(M.gap(self.res.rows, "vbl", "smn", "smx", False).value, 0)

    def test_sustained_means_every_later_sample(self):
        self.assertEqual(M.sustained([-1.0, 1.0, 1.0]), 1)
        self.assertEqual(M.sustained([1.0, -1.0, 1.0]), 2)
        self.assertIsNone(M.sustained([-1.0, -1.0]))
        self.assertIsNone(M.sustained([1.0, None]))
        first, gaps = M.earliest_sustained(self.res.rows, "ibl")
        self.assertEqual(first, 4.0)
        self.assertEqual(len(gaps), len(M.SAMPLES_NS))
        self.assertEqual(M.earliest_sustained(self.res.rows, "dsw")[0], 5.0)
        self.assertEqual(M.earliest_sustained(self.res.rows, "vbl")[0], 3.0)
        first, _gaps = M.earliest_sustained(self.res.rows, "vrbt")
        self.assertIsNone(first)                                       # the ladder overlaps at the deadline

    def test_fixed_midpoint_rejects_a_moving_gap_in_both_polarities(self):
        row = M.Row("sig_bl", "test", "ss", 125, {"vdd": 2.97, "vpp": 9.5}, "pass", {})
        for o, sign in (("ibl", 1), ("vbl", -1)):
            for tag, formed, _ in M.copies():
                base = sign * (10.0e-6 if formed else 0.0)
                for suffix in M.SETTLED[M.OBS_UNITS[o]]:
                    row.values[f"{tag}_{o}_{suffix}"] = base
                for t in M.SAMPLES_NS:
                    row.values[f"{tag}_{o}_{M.ttag(t)}"] = base + (90e-6 if t < 5 else 0)
            timing = M.fixed_timing([row], o)
            self.assertAlmostEqual(timing.threshold, sign * 5e-6)
            self.assertTrue(all(g > 0 for g in timing.gaps))
            self.assertEqual(timing.first, 5.0)
            # Equality at an intermediate sample also breaks the valid interval.
            row.values[f"in_{o}_p20"] = timing.threshold
            self.assertEqual(M.fixed_timing([row], o).first, 25.0)

    def test_the_settled_reading_of_a_current_is_its_window_mean_and_its_ring_is_measured(self):
        row = self.res.rows[0]
        self.assertEqual(M.settled(row, M.INTACT, M.OBS[1]), (row.get("in_vbl_smn"), row.get("in_vbl_smx")))
        self.assertEqual(M.settled(row, "zp3", M.OBS[4]), (row.get("zp3_ivpp_sav"), row.get("zp3_ivpp_sav")))
        self.assertAlmostEqual(M.ring(row, M.INTACT, M.OBS[4]), 1e-6, places=12)
        self.assertIsNone(M.ring(row, M.INTACT, M.OBS[1]))


# ---------------------------------------------------------------------------
# The decks
# ---------------------------------------------------------------------------

class Decks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pdk = try_pdk()
        if cls.pdk is None:
            raise unittest.SkipTest("pinned gf180mcuD install not found (sim/harness/pdk.py)")
        cls.tmp = tempfile.TemporaryDirectory(prefix="bd-decks-")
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

    def test_front_end_requests_match_the_record_columns(self):
        for name in ("fe_det", "fe_lat", "fe_stress"):
            _, files, measurements, _ = self.built[name]
            self.assertIn("bd_detect.spice", files["body.spice"])
            self.assertEqual({m["name"] for m in measurements}, M.expected_names(name))
        with self.assertRaises(KeyError):
            M.fe_deck("fe_typo")

    def test_latency_shards_fit_the_job_budget_and_decks_submit_one_at_a_time(self):
        units = 225                                     # fe_lat's PVT units
        unit_ns = M.FE_T0 * 1e9 + M.FE_LAT_STOP_NS
        self.assertLessEqual(units * unit_ns / M.FE_HOSTS["fe_lat"], 110_000)
        with mock.patch.object(RE, "run", return_value=0) as run, \
                mock.patch.object(RE.M.BM, "check_environment", return_value=(self.pdk, None, 0)), \
                redirect_stdout(StringIO()):
            self.assertEqual(RE.main([]), 0)
        self.assertEqual(run.call_args.args[1].workers, 1)

    def test_capture_shards_fit_the_job_ceiling(self):
        # fe_intact and fe_idle: the measured mean seconds a unit, eight units at a time, twice over. fe_intact is
        # one copy to a unit: a unit a copy at each of the 225 points
        for name in ("fe_intact", "fe_idle"):
            units = math.ceil(len(M.FAULTS) * 225 / M.FE_HOSTS[name]) if name == "fe_intact" else math.ceil(225 / M.FE_HOSTS[name])
            self.assertLessEqual(2 * units * M.CAPTURE_UNIT_S[name] / M.JOB_WORKERS + 120, 3600, name)
        # fe_mc: 45 settings a request by MC_N draws, sized for serial units of 30 s, over twice its fleet unit time
        self.assertLessEqual(2 * M.CAPTURE_UNIT_S["fe_mc"], 30)
        self.assertLessEqual(math.ceil(45 * M.MC_N / M.FE_HOSTS["fe_mc"]) * 30 + 120, 3600)

    def test_front_end_solver_options_and_shards(self):
        for name in ("fe_det", "fe_lat", "fe_stress"):
            body = self.body(name)
            self.assertIn(f".options gmin={M.fmt(M.FE_GMIN)}", body)
            self.assertNotIn("cshunt", body, name)
            self.assertNotIn("reltol", body, name)
            deck = M.fe_deck(name)
            req = DECKS.request(self.pdk, deck, self.built[name][2], self.built[name][3])
            self.assertEqual(req["remote"], {"hosts": M.FE_HOSTS[name]})
        self.assertIn(".options rshunt=1e13", self.body("fe_det"))
        self.assertIn("RPEN prog_en_s prog_en 1", self.body("fe_det"))
        self.assertIn(".options rshunt=1e13 itl4=100 abstol=1e-8", self.body("fe_stress"))
        self.assertIn("RPEN prog_en_s prog_en 1", self.body("fe_stress"))
        self.assertIn("RPEN_OIB pen_oib_s pen_oib 1", self.body("fe_stress"))

    def test_capture_decks_pin_their_stimuli_and_columns(self):
        for name in M.CAPTURE_DECKS:
            _, files, measurements, _ = self.built[name]
            self.assertIn("bd_detect.spice", files["body.spice"])
            expected = M.FE_INTACT_UNIT_NAMES if name == "fe_intact" else M.expected_names(name)
            self.assertEqual({m["name"] for m in measurements}, expected)
        intact, idle, mc = (self.body(n) for n in M.CAPTURE_DECKS)
        # the published fe_stress deck's itl4 and abstol, rshunt = 1 GOhm and trtol = 1e5: rshunt = 1e13 lost 24
        # of 137 fleet units to the timestep, rshunt = 1e9 alone 5 of 112, both to the ring (README)
        self.assertEqual(M.CAPTURE_OPTIONS, "rshunt=1e9 itl4=100 abstol=1e-8 trtol=1e5")
        for body in (intact, idle, mc):
            self.assertIn(f".options {M.CAPTURE_OPTIONS}\n", body)
            self.assertNotIn("cshunt", body)       # a 10 aF shunt still lost 1 of 9 local units; 1 fF loads the front end
        self.assertIn(".options rshunt=1e13 itl4=100 abstol=1e-8\n", self.body("fe_stress"))
        self.assertNotIn("cshunt", self.body("fe_stress"))
        self.assertIn(".options rshunt=1e13\n", self.body("fe_det"))
        # fe_intact: one copy to a unit, the structure that converges (four copies to a unit lost units on every
        # fleet run; fe_mc, one copy, lost none of 4,500). Its sources, supplies and PROG_EN step are fe_mc's, so
        # the control is the pulse the breakdown deck sees; the shunt across the cell is one swept parameter.
        self.assertEqual(intact.count(" bd_detect\n"), 1)
        self.assertIn(f".param {M.FAULT_AXIS}={M.FAULT_OPEN_OHM:g}\n", intact)
        self.assertIn(f"RFLT_IN bl_in_1 pl_in_1 {{{M.FAULT_AXIS}}}\n", intact)
        for tag, _ohms in M.FAULTS[1:]:
            self.assertNotIn(f"RFLT_{tag.upper()}", intact)
        self.assertNotIn("exp(-1/", intact)                           # no C-infinity edge
        self.assertIn(f"BPEN prog_en_s 0 V = 'v(vdd)*({DECKS.step(M.T0)} - {DECKS.step(M.T0 + M.FI_PULSE_NS * 1e-9)})'\n",
                      intact)
        self.assertIn("RPEN prog_en_s prog_en 1\n", intact)
        for line in ("ECSEL1 csel1 0 vddl 0 1", "EVDDL vddl 0 vdd 0 1", "VREAD read_en 0 DC 0",
                     "XLEG_IN prog_en read_en vdd 0 blg_in vpp_in rbt_in program_leg",
                     "XFE_IN prog_en top_in bot_in vddf_in 0 det_in bd_detect"):
            self.assertEqual(intact.count(line + "\n"), 1, line)
        for suffixed in ("ECSEL1_", "EVDDL_", "VREAD_", "RPEN_", "BPEN_"):
            self.assertNotIn("\n" + suffixed, intact, suffixed)
        for name in ("fe_intact", "fe_idle", "fe_mc", "fe_det", "fe_stress"):
            self.assertIn(DECKS.VDDH_RIDE + "\n", self.body(name), name)
        self.assertIn("VDD vdd 0 DC", intact)                      # the swept levels stay one source each
        self.assertIn("VPP vpp_pad 0 DC", intact)
        self.assertIn("EVDDL vddl 0 vdd 0 1\n", mc)                # the one-copy decks keep the shared set
        self.assertNotIn("dyn=1", intact)
        self.assertIn("bden=1 prog=0 dyn=0", intact)               # every unit is the intact cell
        self.assertIn("VPEN prog_en 0 DC 0", idle)
        self.assertNotIn("BPEN", idle)
        for _tag, ps in M.IDLE_RAMPS[1:]:
            self.assertIn(f"min(max((time-1.000000e-07)/{M.fmt(ps * 1e-12)},0),1)", idle)
        self.assertIn("bden=1 prog=0 dyn=1 ubd={ubd_s} zrf={zrf_s}", mc)
        self.assertEqual(mc.count(" bd_detect\n"), 1)
        # fe_mc's pulse is fe_intact's, and it stamps the ballast drop at the nominal trip point
        self.assertEqual(M.FM_PULSE_NS, M.FI_PULSE_NS)
        self.assertEqual(M.MC_STAMPS, ("bd", "hi", "hd", "tr", "ht"))
        for key in M.MC_STAMPS:
            self.assertEqual(mc.count(f"BTL_{key} tl_{key} 0 V = "), 1, key)
            self.assertEqual(mc.count(f"BTF_{key} tf_{key} 0 V = "), 1, key)
        trip = f"v(dbal_mc) >= {M.MC_TRIP_V:g} && v(xc_mc_1_1.xbd.st) >= 0.5"
        stop = M.fmt(M.T0 + M.FM_PULSE_NS * 1e-9)
        self.assertIn(f"BTL_tr tl_tr 0 V = '({trip}) ? time*1e9 : 0'\n", mc)
        self.assertIn(f"BTF_tr tf_tr 0 V = '({trip}) ? ({stop}-time)*1e9 : 0'\n", mc)
        self.assertIn(f"BTL_ht tl_ht 0 V = '({DECKS.high('mc')} && {trip}) ? time*1e9 : 0'\n", mc)
        self.assertIn(f"BTF_ht tf_ht 0 V = '({DECKS.high('mc')} && {trip}) ? ({stop}-time)*1e9 : 0'\n", mc)
        self.assertEqual({m["name"] for m in self.built["fe_mc"][2]}, M.FE_MC_NAMES)
        # every level at the pulse's end is read at one instant, where the stamps' window closes, inside the run
        for name, keys in (("fe_mc", ("det_end", "cmp_end", "dbal_end", "st_end")),
                           ("fe_intact", ("in_det_end", "in_dbal_end"))):
            cards = {m["name"]: m["spice"] for m in self.built[name][2]}
            for key in keys:
                self.assertTrue(cards[key].endswith(f"AT={stop}"), cards[key])
            self.assertGreater(DECKS.stop_of(M.fe_deck(name)), float(stop))
        deck = M.fe_deck("fe_mc")
        for suffix, proc in zip(deck.request_suffixes, PROCS):
            req = DECKS.request(self.pdk, deck, self.built["fe_mc"][2], self.built["fe_mc"][3], proc=proc)
            self.assertEqual([c["name"] for c in req["corners"]["process"]], [proc], suffix)
            self.assertEqual(req["monte_carlo"], {"n": M.MC_N, "seed": M.mc_seed(proc), "vary": "mismatch"})
            self.assertEqual(req["backend"], "batch")
            self.assertEqual(req["batch"]["capacity_wait_s"], 600)

    def test_capture_requests_start_their_shards_a_few_at_a_time(self):
        # Launched together the shards share one run-wide capacity wait and the refused ones are lost.
        self.assertEqual(M.CAPTURE_BATCH, {"max_concurrent_jobs": 3, "interrupted_grace_s": 1800,
                                           "capacity_retries": 8})
        for name in M.CAPTURE_DECKS:
            deck = M.fe_deck(name)
            proc = PROCS[0] if deck.mc else None
            req = DECKS.request(self.pdk, deck, self.built[name][2], self.built[name][3], proc=proc)
            if deck.mc:                                 # the cap binds the deck that is still many jobs
                self.assertLess(req["batch"]["max_concurrent_jobs"], req["remote"]["hosts"], name)
            self.assertEqual(req["batch"]["capacity_retries"], 8, name)
            self.assertEqual(req["batch"]["interrupted_grace_s"], 1800, name)
            self.assertEqual(req["batch"]["capacity_wait_s"], 600, name)
        for name in M.FE815_DECKS:                      # the published #815 requests are unchanged
            req = DECKS.request(self.pdk, M.fe_deck(name), self.built[name][2], self.built[name][3])
            self.assertNotIn("max_concurrent_jobs", req["batch"], name)
            self.assertNotIn("interrupted_grace_s", req["batch"], name)

    def test_stress_uses_actual_instance_and_ports(self):
        body = self.body("fe_stress").lower()
        self.assertIn("xfe_in.mp", body)
        self.assertNotIn("xfe.", body)
        self.assertNotIn("v(pen)", body)
        self.assertNotIn("v(rbt)", body)
        cards = [line.split() for line in M.FE_NETLIST.read_text().lower().splitlines() if line.startswith("x")]
        self.assertEqual({p.device for p in M.TERMINALS}, {card[0][1:] for card in cards})
        limits = {(p.device, p.pins): p.limit for p in M.TERMINALS}
        self.assertEqual(limits["mxswp", "dg"], 10.0)
        self.assertIsNone(limits["minp", "dg"])
        self.assertIsNone(limits["minp", "sb"])
        self.assertIn("etp_mp_rb_top tp_mp_rb_top 0 xfe_in.mp top_in 1", body)
        self.assertIn("xfe_oib pen_oib vpp_pad vpp_pad vdd 0 det_oib bd_detect", body)
        self.assertIn("soib_swp vpp_pad xfe_oib.swp oib_chg 0 oib_sw", body)
        self.assertIn("etp_oib_mp_rb_top tp_oib_mp_rb_top 0 xfe_oib.mp vpp_pad 1", body)
        names = {m["name"] for m in self.built["fe_stress"][2]}
        self.assertTrue({"max_mp_rb_top", "min_mp_rb_top", "rbp_p2_max", "rbp_s2_p200", "rbp_idle"} <= names)
        self.assertTrue({"in_pre_rb_top", "in_pre_swp", "oib_pre_vpp", "oib_pre_swp",
                         "oib_min_sdp_swp", "oib_rbp_min", "oib_rbp_s_p200"} <= names)
        self.assertTrue({"iq_vpp", "iq_vdd", "ion_vpp", "ion_vdd"} <= names)

    def test_front_end_stimuli_and_provenance(self):
        self.assertNotIn(M.FE_NETLIST, RE.inputs_for_decks(self.pdk, DECK_NAMES).values())
        for name in M.FE_DECKS:
            self.assertIn(M.FE_NETLIST, RE.inputs_for_decks(self.pdk, [name]).values())
        det = self.body("fe_det").lower()
        lat = self.body("fe_lat").lower()
        self.assertEqual(len(M.unit_keys("fe_det")), 225)
        self.assertEqual(len(M.unit_keys("fe_lat")), 225)
        self.assertEqual(len(M.unit_keys("fe_stress")), 135)
        self.assertAlmostEqual(DECKS.stop_of(M.fe_deck("fe_det")) * 1e9, 221)
        self.assertEqual(det.count(" bd_detect\n"), 8)
        self.assertEqual(det.count("3.933300e-14"), 8)
        for tag in M.Z_TAGS:
            self.assertIn(f"xfe_{tag} pen vpp_pad bl_{tag} vdd 0 det_{tag} bd_detect", lat)
        self.assertIn("sseen vdd seen hfrac 0 high_seen", lat)
        names = {m["name"]: m["spice"] for m in self.built["fe_lat"][2]}
        self.assertIn("min(2.000000e+05*max(time-1.200000e-06,0), 0.65)", lat)
        for probe in ("r_cmp_p3250", "r_d_p3250"):
            self.assertIn("AT=4.450000e-06", names[probe])
        self.assertGreater(DECKS.stop_of(M.fe_deck("fe_lat")), 4.45e-6)
        for name, node in (("r_vdd", "vdd"), ("r_vpp", "vpp_pad"), ("r_bl", "bl_r")):
            self.assertIn(f"FIND v({node})", names[name])

    def test_fe_stress_intact_path_uses_the_stock_cell_at_site_11(self):
        """`path(..., cell11=None)` must build the stock cell; it once emitted the subckt name `none`."""
        with tempfile.TemporaryDirectory(prefix="bd-fe-") as tmp:
            files, _meas, _supply = DECKS.build(M.fe_deck("fe_stress"), self.pdk, Path(tmp))
        cards = [l.split() for l in files["body.spice"].splitlines() if l.lower().startswith("xc_in_1_1 ")]
        self.assertEqual(len(cards), 1)
        self.assertEqual(cards[0][5], "cell_candidate1")
        self.assertNotIn("none", [t.lower() for t in cards[0]])

    def test_swept_supply_keys_name_top_level_elements(self):
        """klt refuses a key that names no element; the source is the card's first token."""
        for name, (_bdir, files, _meas, supply) in self.built.items():
            elements = {l.split()[0].lower() for l in files["body.spice"].splitlines() if l and not l.startswith(".")}
            self.assertEqual(sorted(supply), ["vdd", "vpp"], name)
            for key in supply:
                self.assertIn(key, elements, f"{name}: {key}")
            self.assertEqual(len({len(v) for v in supply.values()}), 1, name)     # index-zipped: equal lengths
            if name == "fe_stress":
                self.assertEqual(supply["vpp"], [v for vdd in M.VDD_V for v in (vdd, 9.50, 9.85)])
                continue
            self.assertEqual(len(supply["vpp"]), len(M.VDD_V) * len(M.PAD_V))
            self.assertEqual((supply["vdd"][:5], supply["vpp"][:6]),
                             ([2.97] * 5, [9.5, 9.6, 9.65, 9.75, 9.85, 9.5]))    # the pad ladder is the inner axis
            self.assertEqual(list(files), ["body.spice"])

    def test_resume_preserves_a_gzipped_single_request_report_without_resubmitting(self):
        report = {"status": "pass", "corners": [{"corner_id": "ss/27C", "status": "pass"}]}
        args = Namespace(resume=None, only="sig_bl", workers=1, defer=True)
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(RE, "THIS_DIR", Path(tmp)), \
                mock.patch.dict(os.environ), mock.patch.object(R, "allocate_record_id", return_value=RECORD_ID), \
                mock.patch.object(RE.K, "run_klt", return_value=(report, None)) as fleet, redirect_stdout(StringIO()):
            self.assertEqual(RE.run(self.pdk, args), 0)
            fleet.assert_called_once()
            bdir = Path(tmp) / "corners" / RECORD_ID / "sig_bl"
            plain = bdir / "report.json"
            compressed = gzip.compress(plain.read_bytes(), mtime=0)
            saved = bdir / "report.json.gz"
            saved.write_bytes(compressed)
            plain.unlink()
            self.assertTrue(M.load_deck("sig_bl", bdir).ok)

            args.resume = RECORD_ID
            fleet.reset_mock()
            self.assertEqual(RE.run(self.pdk, args), 0)
            fleet.assert_not_called()
            self.assertEqual(saved.read_bytes(), compressed)
            self.assertFalse(plain.exists())

    def test_requests_use_only_what_the_fleet_runner_has(self):
        for deck in M.plan():
            _bdir, _files, meas, supply = self.built[deck.name]
            req = DECKS.request(self.pdk, deck, meas, supply)
            self.assertLessEqual(set(req), REQUEST_KEYS, deck.name)
            self.assertEqual((req["backend"], req["engine"]), ("batch", "ngspice"))
            self.assertGreaterEqual(req["batch"]["capacity_wait_s"], 600)
            self.assertEqual(req["corners"]["temperature_c"], list(M.TEMPS))
            self.assertEqual(req["corners"]["supply_v"], supply)
            # fe_intact alone carries a parameter row: the shunt across the cell, one value a copy, innermost
            # under process, supplies and temperature, so 5 x 15 x 3 x 4 = 900 units, one copy to a unit
            params = req["corners"].get("params")
            if deck.name == "fe_intact":
                self.assertEqual(params, {M.FAULT_AXIS: [1e12, 1.0e4, 8.17e4, 1.0e6]})
                self.assertEqual(list(params[M.FAULT_AXIS]).index(M.FAULT_OHMS["in"]), 0)
            else:
                self.assertIsNone(params, deck.name)
            self.assertEqual(set(req["corners"]) - {"process", "temperature_c", "supply_v", "params"}, set(), deck.name)
            self.assertTrue(all(set(m) == {"name", "spice", "unit"} and m["spice"].startswith(".meas tran ") for m in meas))
            self.assertEqual(len({m["name"] for m in meas}), len(meas), deck.name)    # names are unique
            self.assertEqual(req["analysis"], {"kind": "tran", "args": f"{M.fmt(M.TSTEP)} {M.fmt(DECKS.stop_of(deck))} uic"})
            procs = req["corners"]["process"]
            self.assertEqual(len(procs), 5)
            for p in procs:
                self.assertEqual(p["sections"][0], p["name"], deck.name)  # the MOS section is never dropped
                self.assertTrue(p["sections"][1].startswith("moscap_") and p["sections"][2].startswith("res_"))
            self.assertEqual(req["models"]["lib"], "libs.tech/ngspice/sm141064.ngspice")
            self.assertEqual(req["netlist"], "body.spice")
            self.assertTrue(req["options"]["keep_artifacts"])

    def test_each_deck_wraps_the_committed_path(self):
        for name in DECK_NAMES:
            body = self.body(name)
            includes = re.findall(r"(?m)^\.include (\S+)$", body)
            for target in WRAPPED:                       # a relative path from the deck's own directory
                self.assertEqual(sum(i.endswith("/" + target) for i in includes), 1, (name, target))
            self.assertEqual(len(includes), len(WRAPPED))
            self.assertNotIn("bd_ebd", body)             # the checked-in parameter file, no sensitivity override
            for line in ("VDD vdd 0 DC 3.3", "VPP vpp_pad 0 DC 9.5", "EVDDL vddl 0 vdd 0 1",
                         "BVDDH vddh 0 V = 'v(vdd) + v(vpp_pad)'",                   # VDDH_I rides on the pad
                         "BPEN prog_en 0 V = 'v(vdd)*v(ramp)'",
                         "VREAD read_en 0 DC 0",                                  # READ_EN low: the section 1.2 interlock
                         "ERSEL1 rsel1 0 vddl 0 1", "ECSEL1 csel1 0 vddl 0 1",     # site (1,1) selected
                         "VRSEL0 rsel0 0 DC 0", "VRSEL2 rsel2 0 DC 0", "VCSEL0 csel0 0 DC 0", "VCSEL2 csel2 0 DC 0",
                         ".options gmin=1.000000e-13", ".param t0=1.000000e-07", "VTRPS trps 0 DC 10"):
                self.assertEqual(body.splitlines().count(line), 1, (name, line))
            self.assertIn("design.ngspice", body)         # the global switches, inlined from the resolved PDK

    def test_the_leg_drives_the_wired_side_and_the_other_side_is_held_at_zero(self):
        for tag, _formed, _z in M.copies():
            u = tag.upper()
            for name, blg, plg in (("sig_bl", f"line_{tag}", "0"), ("sig_pl", "0", f"line_{tag}")):
                body = self.body(name)
                for i in range(3):
                    self.assertIn(f"XPC_{u}_{i} {blg} cg_{tag}_{i} bl_{tag}_{i} 0 pg_n06", body)   # the column pass gate
                    self.assertIn(f"XPR_{u}_{i} pl_{tag}_{i} wl_{tag}_{i} {plg} 0 pg_n06", body)   # the row pass gate
                self.assertIn(f"XLEG_{u} prog_en read_en vdd 0 blg_{tag} vpp_{tag} rbt_{tag} program_leg", body)
                self.assertIn(f"CBLG_{u} line_{tag} 0 1.000000e-13", body)
                for i in range(3):                       # the committed selector subcircuits, shared selects
                    self.assertIn(f"XLC_{u}_{i} csel{i} vddl 0 cg_{tag}_{i} cgb_{tag}_{i} vddh ls_hv06", body)
                    self.assertIn(f"XLR_{u}_{i} rsel{i} vddl 0 wl_{tag}_{i} rgb_{tag}_{i} vddh ls_hv06", body)
        self.assertIn("XPC_IN_1 line_in cg_in_1 bl_in_1 0 pg_n06", self.body("sig_bl"))
        self.assertIn("XPR_IN_1 pl_in_1 wl_in_1 0 0 pg_n06", self.body("sig_bl"))
        self.assertIn("XPC_IN_1 0 cg_in_1 bl_in_1 0 pg_n06", self.body("sig_pl"))
        self.assertIn("XPR_IN_1 pl_in_1 wl_in_1 line_in 0 pg_n06", self.body("sig_pl"))
        for name in DECK_NAMES:
            self.assertNotIn("array_3x3", self.body(name))     # expanded, so the selected cell can carry the element

    def test_the_selected_site_alone_carries_the_element_at_the_drawn_geometry(self):
        geo, width = M.RPSM.drawn_geometry(), M.RPSM.access_widths()["drawn"]
        self.assertAlmostEqual(width, 0.42e-6, places=15)
        self.assertEqual((geo["gmin"]["wcap"], geo["g2x"]["wcap"]), (1.0e-6, 2.0e-6))
        dims = f"wcap={{}} lcap={M.fmt(2.8e-7)} wacc={M.fmt(0.42e-6)} lacc={M.fmt(7.0e-7)}"
        for name in DECK_NAMES:
            body = self.body(name)
            self.assertEqual(body.count("cell_candidate1_bd "), len(M.copies()))
            for tag, formed, z in M.copies():
                u = tag.upper()
                cells = [l for l in body.splitlines() if l.startswith(f"Xc_{u}_")]
                self.assertEqual(len(cells), 9, tag)
                for r in range(3):
                    for c in range(3):
                        leaf = dims.format(M.fmt(1.0e-6 if (r + c) % 2 == 0 else 2.0e-6))
                        site = f"Xc_{u}_{r}_{c} bl_{tag}_{c} wl_{tag}_{r} pl_{tag}_{r} 0 "
                        if (r, c) == (1, 1):
                            self.assertIn(site + "cell_candidate1_bd " + leaf + " " + M.state(formed, z), cells)
                        else:
                            self.assertIn(site + "cell_candidate1 " + leaf, cells)
                self.assertNotIn(f"Xc_{u}_1_1 bl_{tag}_1 wl_{tag}_1 pl_{tag}_1 0 cell_candidate1 ", body)

    def test_a_top_level_expression_never_reaches_a_port_node_through_the_instance(self):
        """`xleg_in.bl` outside the expanded subcircuit is a new, isolated node: the run fails with a singular
        matrix. A port is named where it lives, on the wire the deck gives it. Since issue #815 the leg's
        RB_TOP is its seventh port, so the tap is `rbt_<copy>`, not an internal net through `xleg_`."""
        for name in DECK_NAMES:
            body = self.body(name)
            self.assertNotRegex(body, r"xleg_\w+\.(bl|vpp|rb_top|prog_en|read_en|vdd|vss)\b")
            for tag, _formed, _z in M.copies():
                self.assertIn(f"XLEG_{tag.upper()} prog_en read_en vdd 0 blg_{tag} vpp_{tag} rbt_{tag} program_leg", body)
                self.assertIn(f"BDSW_{tag.upper()} dsw_{tag} 0 V = 'v(vpp_{tag})-v(rbt_{tag})'", body)
                self.assertIn(f"BDBAL_{tag.upper()} dbal_{tag} 0 V = 'v(rbt_{tag})-v(blg_{tag})'", body)
                self.assertIn(f"VAMM_{tag.upper()} vpp_pad vpp_{tag} 0 DC 0", body)      # the leg's VPP feed
                self.assertIn(f"VLEG_{tag.upper()} blg_{tag} line_{tag} 0 DC 0", body)   # the leg's BL branch
            self.assertEqual(body.count("vpp_pad"), 2 + len(M.copies()))    # the pad source, the ride drive, each copy's feed

    def test_a_current_is_never_a_point_reading_and_a_voltage_is(self):
        for name in DECK_NAMES:
            meas = {m["name"]: m for m in self.built[name][2]}
            currents = [m for m in meas.values() if re.search(r"\bi\(v(amm|leg)_", m["spice"])]
            self.assertEqual(len(currents), 2 * len(M.copies()) * (len(M.SAMPLES_NS) + 6))
            for m in currents:
                q = m["spice"]
                if " AVG " in q:
                    frm, to = (float(x) for x in re.search(r"FROM=(\S+) TO=(\S+)$", q).groups())
                    windows = [(M.T0 + s * 1e-9, M.AVG_NS * 1e-9) for s in M.SAMPLES_NS]
                    windows += [(M.T0 - 1e-9, M.AVG_NS * 1e-9), (M.T0 + M.T_OBS, M.T_OBS - M.T_SET)]   # before the pulse; settled
                    self.assertTrue(any(abs(to - end) < 1e-15 and abs((to - frm) - width) < 1e-15 for end, width in windows), q)
                else:
                    self.assertRegex(q, r"^\.meas tran \S+ (MIN|MAX) i\(v(amm|leg)_\S+\) FROM=\S+ TO=\S+$")  # a window extreme
                self.assertNotIn("FIND", q)
            self.assertEqual(meas["in_ivpp_p1"]["spice"],
                             f".meas tran in_ivpp_p1 AVG i(vamm_in) FROM={M.fmt(M.T0 + 0.5e-9)} TO={M.fmt(M.T0 + 1e-9)}")
            self.assertEqual(meas["in_ivpp_pre"]["spice"],
                             f".meas tran in_ivpp_pre AVG i(vamm_in) FROM={M.fmt(M.T0 - 1.5e-9)} TO={M.fmt(M.T0 - 1e-9)}")
            self.assertEqual(meas["in_ivpp_sav"]["spice"],
                             f".meas tran in_ivpp_sav AVG i(vamm_in) FROM={M.fmt(M.T0 + 40e-9)} TO={M.fmt(M.T0 + 50e-9)}")
            self.assertEqual(meas["in_ivpp_emx"]["spice"],
                             f".meas tran in_ivpp_emx MAX i(vamm_in) FROM={M.fmt(M.T0)} TO={M.fmt(M.T0 + 10e-9)}")
            voltages = [m for m in meas.values() if re.search(r"\bi\(", m["spice"]) is None and re.search(r"\bv\(", m["spice"])]
            self.assertTrue(all(("FIND" in m["spice"]) or re.search(r" (MIN|MAX) ", m["spice"]) for m in voltages))
            self.assertFalse(any("AVG" in m["spice"] for m in voltages))
            self.assertEqual(meas["in_vbl_p50"]["spice"], f".meas tran in_vbl_p50 FIND v(blg_in) AT={M.fmt(M.T0 + 50e-9)}")
            self.assertEqual(meas["zp3_dsw_emx"]["spice"],
                             f".meas tran zp3_dsw_emx MAX v(dsw_zp3) FROM={M.fmt(M.T0)} TO={M.fmt(M.T0 + 10e-9)}")
            self.assertEqual(meas["zp3_dsw_smn"]["spice"],
                             f".meas tran zp3_dsw_smn MIN v(dsw_zp3) FROM={M.fmt(M.T0 + 40e-9)} TO={M.fmt(M.T0 + 50e-9)}")

    def test_every_copy_observable_and_instant_is_read(self):
        for name in DECK_NAMES:
            meas = [m["name"] for m in self.built[name][2]]
            for tag, _formed, _z in M.copies():
                for o in M.OBS:
                    self.assertEqual([n for n in meas if n.startswith(f"{tag}_{o.key}_")],
                                     [f"{tag}_{o.key}_pre", *(f"{tag}_{o.key}_{M.ttag(s)}" for s in M.SAMPLES_NS),
                                      f"{tag}_{o.key}_emn", f"{tag}_{o.key}_emx", f"{tag}_{o.key}_smn", f"{tag}_{o.key}_smx"]
                                     + ([f"{tag}_{o.key}_sav"] if o.unit == "A" else []), (tag, o.key))
                self.assertIn(f"{tag}_vcn", meas)                             # the selected cell's own nodes at the deadline
                self.assertIn(f"{tag}_vcell", meas)
            per_copy = len(M.OBS) * (len(M.SAMPLES_NS) + 5) + 2 + 2   # x (pre, 16 samples, 4 window extremes), 2 means, 2 cell nodes
            self.assertEqual(len(meas), len(M.copies()) * per_copy)
            self.assertEqual(len(meas), 1040)
            self.assertEqual(set(meas), M.MEASUREMENT_NAMES)

    def test_the_snapshot_wraps_every_committed_input(self):
        snap = DECKS.snapshot()
        for path in M.INPUTS:
            self.assertIn(f"* ===== {path.relative_to(ROOT)} =====", snap)
        self.assertEqual(len(M.INPUTS), 9)
        self.assertEqual(sorted(p.name for p in M.INPUTS),
                         sorted(["cell_candidate1.spice", "cell_candidates_bd.spice", "af_breakdown.spice",
                                 "breakdown_params.spice", "reference.spice", "leg_interlock.spice", "program_leg.spice",
                                 "ls_hv06.spice", "pg_n06.spice"]))


# ---------------------------------------------------------------------------
# The record
# ---------------------------------------------------------------------------

def capture_row(deck: str, values: dict, vdd: float = 3.3, sample: int | None = None) -> object:
    return M.Row(deck, "tt", "typical", 27, {"vdd": vdd, "vpp": 9.85}, "pass", values, sample=sample)


def stamped(deck: str, key: str, first: float | None, last: float | None) -> dict:
    """The stamp readings of a condition held from `first` to `last` ns after PROG_EN (None: never).

    They come with the levels that go with them: at the pulse's end and, in fe_intact, over its last 50 ns.
    """
    end = CAPTURE.STOP_NS[deck] - CAPTURE.T0_NS
    levels = {}
    if deck != "fe_idle" and (key == "hi" or key.endswith("_hi")):
        tag = key.removesuffix("hi")
        levels[f"{tag}det_end"] = 3.63 if last == end else 0.0
        if tag:
            levels[f"{tag}mx_end"] = 3.63 if last is not None and last > end - 50.0 else 0.0
    if key == "bd":                                     # latched: broken down to the end, whatever `last` says
        levels["st_end"] = 0.0 if first is None else 1.0
    if key == "tr":
        levels["dbal_end"] = 0.5 if last == end else 0.0
    if first is None:
        return {f"{key}_first": 0.0, f"{key}_last": 0.0, **levels}
    return {f"{key}_first": end - first, f"{key}_last": CAPTURE.T0_NS + last, **levels}


class CaptureClient(unittest.TestCase):
    """The capture requests rest on client behavior an older klt drops without a message."""

    OLD = ("klt 0.9.2.dev111+g978f7464fae1", "klt 0.9.2", "klt 0.10.0.dev40+gabcdef0", "", "unknown",
           "Python 3.12.3", "1.0.0")                       # another program's version is not a klt client's
    GOOD = ("klt 0.10.0", "klt 0.10.14", "klt 0.10.19.dev244+g557ca43addf5", "klt 1.0.0")
    ALL = [d.name for d in M.plan()]

    def main(self, version, argv, code=0, recorded=None):
        """`run_experiment.py ARGV` with a client that prints `version` and exits `code`, the fleet mocked.

        `recorded` is the deck list of a run to resume. -> (exit code, stderr, the decks submitted)
        """
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            stub = tmp / "klt"
            stub.write_text(f"#!/bin/sh\n[ \"$1\" = --version ] && echo '{version}'\nexit {code}\n")
            stub.chmod(0o755)
            pdk = Namespace(variant="v", variant_dir=tmp / "pdk" / "v", revision="r")
            if recorded:
                root = tmp / "corners" / RECORD_ID
                root.mkdir(parents=True)
                (root / "run-provenance.json").write_text(json.dumps(
                    {**PROV, "decks": recorded, "pdk": {"variant": "v", "revision": "r"}}))
            with mock.patch.object(RE.M.BM, "KLT_CMD", [str(stub)]), mock.patch.dict(os.environ), \
                    mock.patch.object(RE.M.BM, "check_environment", return_value=(pdk, {}, 0)), \
                    mock.patch.object(RE, "THIS_DIR", tmp), mock.patch.object(RE, "provenance", return_value="{}"), \
                    mock.patch.object(R, "allocate_record_id", return_value=RECORD_ID), \
                    mock.patch.object(RE.DR, "checked_snapshot"), \
                    mock.patch.object(RE, "stage", side_effect=lambda deck, *_: {x: {} for x in deck.request_suffixes}), \
                    mock.patch.object(RE, "submit", return_value=("pass", None)) as submit, \
                    redirect_stdout(StringIO()), redirect_stderr(StringIO()) as err:
                status = RE.main(argv)
            submitted = list(dict.fromkeys(call.args[0].name for call in submit.call_args_list))
            if not recorded:                               # a refused run leaves no run directory
                self.assertEqual((tmp / "corners").exists(), bool(submitted))
            return status, err.getvalue(), submitted

    def test_a_client_that_ignores_the_shard_retries_is_refused_before_submission(self):
        for version in self.OLD:
            for argv in (["--check-env"], ["--defer"], ["--only", "fe_mc", "--defer"],
                         ["--only", "fe_lat,fe_idle", "--defer"]):
                with self.subTest(version=version, argv=argv):
                    code, err, submitted = self.main(version, argv)
                    self.assertEqual((code, submitted), (3, []))
                    self.assertIn("0.10.0 or later", err)

    def test_a_client_whose_version_command_fails_is_refused(self):
        for argv in (["--check-env"], ["--only", "fe_mc", "--defer"]):
            code, err, submitted = self.main("klt 0.10.15", argv, code=1)
            self.assertEqual((code, submitted), (3, []))
            self.assertIn("cannot read the klt client's version", err)

    def test_a_client_that_honors_them_is_accepted(self):
        for version in self.GOOD:
            self.assertEqual(self.main(version, ["--check-env"]), (0, "", []), version)
            self.assertEqual(self.main(version, ["--only", "fe_mc", "--defer"]), (0, "", ["fe_mc"]), version)
        self.assertEqual(self.main(self.GOOD[0], ["--defer"]), (0, "", self.ALL))

    def test_the_other_decks_do_not_need_it(self):
        self.assertEqual(self.main(self.OLD[0], ["--only", "fe_lat", "--defer"]), (0, "", ["fe_lat"]))

    def test_a_selection_that_names_no_deck_submits_nothing(self):
        # Read as absent, it ran the whole plan past a client check that saw no capture deck.
        for version in (self.OLD[0], self.GOOD[0]):
            for only in (",", "", " , "):
                with self.subTest(version=version, only=only):
                    code, err, submitted = self.main(version, ["--only", only, "--defer"])
                    self.assertEqual((code, submitted), (2, []))
                    self.assertIn("names no deck", err)

    def test_a_resumed_run_is_checked_on_its_recorded_decks(self):
        resume = ["--resume", RECORD_ID, "--defer"]
        code, err, submitted = self.main(self.OLD[0], resume, recorded=["fe_lat", "fe_mc"])
        self.assertEqual((code, submitted), (3, []))
        self.assertIn("0.10.0 or later", err)
        self.assertEqual(self.main(self.GOOD[0], resume, recorded=["fe_lat", "fe_mc"]), (0, "", ["fe_lat", "fe_mc"]))
        self.assertEqual(self.main(self.OLD[0], resume, recorded=["fe_lat"]), (0, "", ["fe_lat"]))
        # the decks this resume submits, not every recorded one
        self.assertEqual(self.main(self.OLD[0], [*resume, "--only", "fe_lat"], recorded=["fe_lat", "fe_mc"]),
                         (0, "", ["fe_lat"]))


class Capture(unittest.TestCase):
    """Issue #816: what the capture needs stated."""

    def test_stamps_read_back_as_instants_after_prog_en(self):
        row = capture_row("fe_intact", stamped("fe_intact", "in_hi", 40.0, 250.0))
        self.assertAlmostEqual(CAPTURE.first_ns(row, "in_hi"), 40.0)
        self.assertAlmostEqual(CAPTURE.last_ns(row, "in_hi"), 250.0)
        self.assertFalse(CAPTURE.high_at_end(row, "in"))
        self.assertTrue(CAPTURE.false_detect(row))
        self.assertTrue(CAPTURE.late_false_detect(row))
        quiet = capture_row("fe_intact", stamped("fe_intact", "in_hi", None, None))
        self.assertIsNone(CAPTURE.first_ns(quiet, "in_hi"))
        self.assertFalse(CAPTURE.false_detect(quiet) or CAPTURE.late_false_detect(quiet))
        held = capture_row("fe_intact", stamped("fe_intact", "in_hi", 40.0, M.FI_PULSE_NS))
        self.assertTrue(CAPTURE.high_at_end(held, "in"))

    def test_an_assertion_at_the_windows_end_alone_is_not_read_as_never(self):
        end = M.FI_PULSE_NS
        values = stamped("fe_intact", "in_hi", end, end)
        self.assertEqual(values["in_hi_first"], 0.0)        # the same first stamp as a condition that never held
        row = capture_row("fe_intact", values)
        self.assertEqual((CAPTURE.first_ns(row, "in_hi"), CAPTURE.last_ns(row, "in_hi")), (end, end))
        self.assertTrue(CAPTURE.false_detect(row) and CAPTURE.high_at_end(row, "in"))
        # the finding and the table read the same unit the same way
        res = capture_matrix("fe_intact")
        res.rows[0].values.update(values)
        label = CAPTURE.point_label(CAPTURE.point(res.rows[0]))
        self.assertIn(f"False detect on the intact cell: 1 of 225 units** assert (target 0), at the points marked "
                      f"1 of 1 in the table below. Earliest first high: 500 ns at {label}.",
                      "\n".join(CAPTURE.intact_findings(res)))
        table = "\n".join(CAPTURE.point_table({"fe_intact": res}))
        self.assertIn(f"| {label} | 1 of 1 | 500 | ≥500 | ≥10.00 |", table)
        self.assertEqual((table.count("| 1 of 1 |"), table.count("| 0 of 1 |")), (1, 224))
        # the other decks share the decoder: a draw that is first high at the end of its pulse is a detection
        draw = stamped("fe_mc", "tr", None, None)
        for key, t in (("bd", 150.0), ("hi", M.FM_PULSE_NS), ("hd", M.FM_PULSE_NS)):
            draw.update(stamped("fe_mc", key, t, M.FM_PULSE_NS))
        counts = CAPTURE.mc_counts([capture_row("fe_mc", draw, sample=0)])
        self.assertEqual((len(counts["events"]), len(counts["held"])), (1, 1))
        self.assertAlmostEqual(counts["delay"][0], M.FM_PULSE_NS - 150.0)

    def test_contradictory_stamps_are_refused_before_a_record_is_written(self):
        idle = {"dc_mx": 2.97}
        start = CAPTURE.START_NS["fe_idle"]
        stop = CAPTURE.STOP_NS["fe_idle"]
        for first, last in ((475.0, 0.0),                     # a first instant without a last one
                            (0.0, stop - 50.0),               # first held at the window's end, last before it
                            (100.0, stop - 200.0),            # first held after it last held
                            (stop - start + 50.0, stop),      # held before the window opens
                            (100.0, stop + 50.0)):            # held after it closes
            with self.subTest(first=first, last=last):
                res = capture_matrix("fe_idle")
                self.assertIsNone(RE.evidence_problem(res))
                res.rows[0].values.update(idle, dc_hi_first=first, dc_hi_last=last)
                self.assertIn("fe_idle ", RE.evidence_problem(res))
                self.assertIn("contradictory stamps dc_hi_first", RE.evidence_problem(res))
                with self.assertRaisesRegex(ValueError, "contradictory stamps"):
                    CAPTURE.findings({"fe_idle": res})
        # the whole window, its first instant alone and its last instant alone are readings
        for first, last in ((stop - start, stop), (stop - start, start), (0.0, stop), (0.0, 0.0)):
            res = capture_matrix("fe_idle")
            res.rows[0].values.update(dc_hi_first=first, dc_hi_last=last)
            self.assertIsNone(RE.evidence_problem(res), (first, last))
        # every stamp of every capture deck is checked, a Monte Carlo draw's that no table reads among them
        for name, key in (("fe_intact", "r1m_hi"), *(("fe_mc", k) for k in M.MC_STAMPS)):
            res = capture_matrix(name)
            res.rows[-1].values[f"{key}_first"] = 100.0
            self.assertIn(f"contradictory stamps {key}_first", RE.evidence_problem(res))

    def test_render_refuses_contradictory_stamps(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(RE, "THIS_DIR", Path(tmp)), \
                redirect_stderr(StringIO()) as err:
            res = capture_matrix("fe_idle")
            res.rows[0].values.update(dc_hi_first=475.0, dc_hi_last=0.0, dc_mx=2.97)
            root = Path(tmp) / "corners" / RECORD_ID
            root.mkdir(parents=True)
            (root / "run-provenance.json").write_text(json.dumps(
                {**PROV, "decks": ["fe_idle"], "inputs": RE.DR.input_hashes(RE, None, ["fe_idle"])}))
            with mock.patch.object(RE, "saved_results", return_value={"fe_idle": res}):
                self.assertNotEqual(RE.render_only(RECORD_ID, None), 0)
            self.assertIn("contradictory stamps dc_hi_first", err.getvalue())
            self.assertFalse((Path(tmp) / "records").exists())
            self.assertFalse((Path(tmp) / "netlist-snapshots").exists())

    @staticmethod
    def draw(n=0, bd=None, hi=None, hd=None, tr=None, ht=None, **at):
        """One draw's stamps as (first, last) pairs; a bare `bd` or `tr` holds from there to the pulse's end."""
        values = {}
        for key, pair in (("bd", bd), ("hi", hi), ("hd", hd), ("tr", tr), ("ht", ht)):
            pair = (pair, M.FM_PULSE_NS) if isinstance(pair, float) else pair
            values.update(stamped("fe_mc", key, *(pair or (None, None))))
        row = capture_row("fe_mc", {**dict.fromkeys(M.FE_MC_NAMES, 0.0), **values, **at}, sample=n)
        CAPTURE.check_stamps(row)                       # every fixture is one the deck can leave
        return row

    @staticmethod
    def mc_matrix(*draws):
        """A complete fe_mc matrix, no rupture but in the first point's first draws, which take `draws`' readings."""
        res = capture_matrix("fe_mc")
        for row, draw in zip(res.rows, draws):
            row.values.update(draw.values)
        return res

    def test_an_output_high_before_the_transition_is_counted_and_left_out_of_the_delay(self):
        end = M.FM_PULSE_NS
        counts = CAPTURE.mc_counts([
            self.draw(0, 10.0, (40.0, end), (40.0, end), tr=12.0, ht=(40.0, end)),    # rose after the rupture, held
            self.draw(1, 50.0, (30.0, 150.0), (50.0, 150.0)),                         # already high: not caused by it
            self.draw(2, 10.0, tr=12.0),                                              # crossed, never high
            self.draw(3, 3.0, (5.0, 150.0), (5.0, 150.0), tr=12.0, ht=(12.0, 150.0)),     # high at the crossing: masked
            self.draw(4, 10.0),                                                       # never reached the trip point
            self.draw(5)])                                                            # no event
        self.assertEqual((counts["n"], len(counts["events"]), len(counts["held"]), len(counts["early"])), (6, 5, 1, 1))
        self.assertEqual((len(counts["after"]), len(counts["trips"]), len(counts["crossed"])), (3, 3, 3))
        self.assertEqual({k: [r.sample for r in v] for k, v in counts["kinds"].items()},
                         {"rise": [0], "masked": [3], "absent": [2], "unresolved": []})
        self.assertEqual([round(x, 6) for x in counts["delay"]], [30.0, 2.0])    # rupture to rise, the masked draw included
        self.assertEqual([round(x, 6) for x in counts["d_rc"]], [2.0, 2.0, 9.0])
        self.assertEqual([round(x, 6) for x in counts["d_dec"]], [28.0])         # the masked draw has no rise of its own

    def test_a_drop_already_above_the_trip_point_at_the_rupture_is_not_a_crossing(self):
        # the fixed-input probe of the review: both stamps start together, the drop never under 0.658 V
        end = M.FM_PULSE_NS
        draw = self.draw(0, 4.759, (23.319, end), (23.319, end), tr=4.759, ht=(23.319, end))
        self.assertIsNone(CAPTURE.crossing_ns(draw))
        counts = CAPTURE.mc_counts([draw])
        self.assertEqual([len(counts[k]) for k in ("trips", "above", "crossed", "d_rc", "d_dec")], [1, 1, 0, 0, 0])
        self.assertAlmostEqual(counts["delay"][0], 18.56)               # rupture to rise needs no crossing
        text = "\n".join(CAPTURE.mc_findings(self.mc_matrix(draw)))
        self.assertIn("In 0 the drop is seen to rise through it. In 1 it was already there at the rupture: no "
                      "crossing was observed", text)
        self.assertIn("rupture to crossing `d_rc` none ns over 0 events", text)
        # one 20 ps step later the drop was seen below the trip point first
        self.assertAlmostEqual(CAPTURE.crossing_ns(self.draw(0, 4.759, tr=4.779)), 4.779)

    def test_a_rise_after_a_crossing_is_timed_from_the_joint_stamps_not_the_high_span(self):
        end = M.FM_PULSE_NS
        late = self.draw(0, 238.0, (18.0, end), (280.0, end), tr=240.0, ht=(280.0, end))     # low from 218 to 280 ns
        gone = self.draw(1, 238.0, (18.0, 218.0), tr=240.0)                                  # no second high
        fell = self.draw(2, 238.0, (250.0, 300.0), (250.0, 300.0), tr=(240.0, 245.0))        # rose once the drop had fallen
        masked = self.draw(3, 238.0, (18.0, 300.0), (238.0, 300.0), tr=240.0, ht=(240.0, 300.0))
        # low at the crossing, the drop down and back by 260 ns: a next rise at 210 or at 260 ns leaves these same stamps
        between = self.draw(4, 100.0, (15.0, 300.0), (100.0, 300.0), tr=200.0, ht=(260.0, 300.0))
        untimed = self.draw(5, 100.0, (110.0, 300.0), (110.0, 300.0), tr=(200.0, 210.0))     # high again with the drop down
        cut = self.draw(6, 470.0, tr=490.0)                                                  # ends 10 ns after the crossing
        on_time = self.draw(7, 470.0, (495.0, end), (495.0, end), tr=490.0, ht=(495.0, end))
        for row, expected in ((late, ("rise", 280.0)), (gone, ("absent", None)), (fell, ("rise", 250.0)),
                              (masked, ("masked", None)), (between, ("unresolved", None)), (untimed, ("unresolved", None)),
                              (cut, ("absent", None)), (on_time, ("rise", 495.0))):
            kind, rise = CAPTURE.rise_after(row, CAPTURE.crossing_ns(row))
            self.assertEqual((kind, rise and round(rise, 6)), expected, row.sample)
        draws = [late, gone, fell, masked, between, untimed, cut, on_time]
        counts = CAPTURE.mc_counts(draws)
        self.assertEqual({k: [r.sample for r in v] for k, v in counts["proxy"].items()},
                         {"met": [2, 7], "late": [0], "absent": [1], "cut": [6], "masked": [3], "unresolved": [4, 5]})
        self.assertEqual(round(CAPTURE.mc_counts([late])["delay"][0], 6), 42.0)
        self.assertEqual(round(CAPTURE.mc_counts([late])["d_dec"][0], 6), 40.0)
        self.assertEqual([len(CAPTURE.mc_counts([between])[k]) for k in ("d_dec", "delay")], [0, 0])
        res = self.mc_matrix(*draws)
        label = CAPTURE.point_label(CAPTURE.point(res.rows[0]))
        text = "\n".join(CAPTURE.mc_findings(res))
        self.assertIn("8 crossings follow the interval. **2 miss the deadline, at 1 of 225 points**: 1 rise late and 1 "
                      "never rise; 2 meet it. Not evaluated: 1 already high at the crossing, 1 whose pulse ends before "
                      f"the deadline, 2 untimed. The slowest rise takes 40 ns at {label}.", text)
        row, = (x for x in CAPTURE.point_table({"fe_mc": res}) if x.startswith(f"| {label} |"))
        self.assertTrue(row.endswith("| 2 of 4 (1 late, 1 absent) | 4 |"), row)
        # a missing rise alone is a miss too
        self.assertIn("**1 miss the deadline, at 1 of 225 points**: 0 rise late and 1 never rise",
                      "\n".join(CAPTURE.mc_findings(self.mc_matrix(gone))))

    def test_the_breakdown_findings_read_the_level_at_the_pulse_end_and_the_timing(self):
        end = M.FM_PULSE_NS
        res = self.mc_matrix(
            self.draw(0, 8.0, (20.0, end), (20.0, end), tr=9.0, ht=(20.0, end), cmp_end=3.63),
            self.draw(1, 8.0, (60.0, end), (60.0, end), tr=9.0, ht=(60.0, end), cmp_end=3.63),
            self.draw(2, 8.0, (20.0, 300.0), (20.0, 300.0), tr=9.0, ht=(20.0, 300.0)),      # output low at the end
            self.draw(3, 8.0))                                                              # never reached the trip point
        text = "\n".join(CAPTURE.mc_findings(res))
        self.assertIn("**`BD_DET` at the pulse's end**: 2 of 4 rupture events (4500 draws at 225 points) hold it high "
                      "through the end of the 500 ns pulse; 2 do not. 3 of the 4 are high at some instant at or after "
                      "the rupture, and 0 are high before it.", text)
        # an output that is low at the end is no failure for that: only the draw never high is known not to be detected
        self.assertNotIn("below target", text)
        self.assertIn("**Detection efficiency: no verdict.** Section 6 asks for an output high for at least 100 ns", text)
        self.assertIn("Of the 4 ruptures, 0 are shown detected (high at the end, intact control low); 1 are never high "
                      "at or after the rupture, at 1 of 225 points, and are not detected (0 of them rupture in the last "
                      "20 ns of the pulse); 3 are undetermined, 2 high at the end without a low control and 1 high at or "
                      "after the rupture but not at the end.", text)
        self.assertIn("**224 of 225 points have no rupture event**", text)
        self.assertIn("behind the rupture in 3 of 4 events; 1 never reach it, at 1 points, marked in the table. In 3 the "
                      "drop is seen to rise through it.", text)
        self.assertIn("The comparator is still tripped at the pulse's end in 2 events; in 0 of those", text)
        self.assertIn("rupture to crossing `d_rc` 1 .. 1 ns over 3 events; crossing to a new rise `d_dec` 11 .. 51 ns "
                      "over 3 events; rupture to a new rise 12 .. 52 ns over 3 events.", text)
        self.assertIn("1 ruptures are never followed by a high output.", text)
        # nominal trip and blind interval only: no section 6 verdict, and a decision may be in flight at the release
        self.assertIn("**The section 6 latency and rupture-to-rise bounds are not evaluated.**", text)
        self.assertIn("In 3 of 3 crossings the drop crosses within 30 ns of `PROG_EN`: the rise can then wait for the "
                      "release, or follow a decision still in flight at it.", text)
        self.assertIn("**Proxy for the latency** (nominal 0.3 V trip, 30 ns blind interval): not exercised", text)

    def test_a_rise_at_the_intact_cells_first_high_is_not_a_response_to_the_rupture(self):
        end = M.FM_PULSE_NS
        # one point, ruptures at 3.5 and 4.7 ns, the output up at 20.7 ns in both: the intact cell's own first high
        with_turn_on = [self.draw(n, bd, (20.7, end), (20.7, end), tr=bd, ht=(20.7, end)) for n, bd in enumerate((3.5, 4.7))]

        def timing(draws, first):
            mc, intact = self.mc_matrix(*draws), capture_matrix("fe_intact")
            row, = (r for r in intact.rows if CAPTURE.point(r) == CAPTURE.point(mc.rows[0]))
            row.values.update(stamped("fe_intact", "in_hi", first, None if first is None else 250.0))
            line, = (x for x in CAPTURE.mc_findings(mc, intact) if x.startswith("- **Timing**"))
            return line

        line = timing(with_turn_on, 20.7)
        self.assertIn("rupture to a new rise 16 .. 17.2 ns over 2 events", line)
        self.assertIn("**2 of the 2 rises come at the intact cell's own first high** at the same point", line)
        self.assertIn("**This run measures no rise delay caused by a breakdown.**", line)
        # two steps of 20 ps are the same instant, three are not
        self.assertIn("**2 of the 2 rises", timing(with_turn_on, 20.74))
        self.assertIn("**0 of the 2 rises", timing(with_turn_on, 20.76))
        # a rise of its own is told apart, and then the run does measure one
        own = self.draw(1, 300.0, (350.0, end), (350.0, end), tr=300.0, ht=(350.0, end))
        line = timing([with_turn_on[0], own], 20.7)
        self.assertIn("**1 of the 2 rises come at the intact cell's own first high**", line)
        self.assertIn("1 rise apart from it and 0 at a point whose intact cell is never high.", line)
        self.assertNotIn("measures no rise delay", line)
        self.assertIn("0 rise apart from it and 2 at a point whose intact cell is never high.", timing(with_turn_on, None))
        # without the control nothing says whose the rise is
        line, = (x for x in CAPTURE.mc_findings(self.mc_matrix(*with_turn_on)) if x.startswith("- **Timing**"))
        self.assertIn("**The rupture-to-rise interval is not attributed to the rupture**", line)

    def test_a_high_level_is_the_filaments_only_beside_a_low_intact_control(self):
        end = M.FM_PULSE_NS
        mc = self.mc_matrix(self.draw(0, 8.0, (20.0, end), (20.0, end), tr=9.0, ht=(20.0, end)))
        label = CAPTURE.point_label(CAPTURE.point(mc.rows[0]))

        def read(last, **levels):
            """The findings and the point's table line; the point's intact cell high until `last`, None for no fe_intact."""
            results = {"fe_mc": mc}
            if last is not None:
                results["fe_intact"] = intact = capture_matrix("fe_intact")
                row, = (r for r in intact.rows if CAPTURE.point(r) == CAPTURE.point(mc.rows[0]))
                row.values.update({**stamped("fe_intact", "in_hi", 16.0, last), **levels})
                self.assertIsNone(RE.evidence_problem(intact))
            line, = (x for x in CAPTURE.point_table(results) if x.startswith(f"| {label} |"))
            return "\n".join(CAPTURE.findings(results)), line

        text, line = read(204.0)
        self.assertIn("1 of the 1 high levels are at points whose intact cell (`fe_intact`) is a measured low", text)
        self.assertIn("Of the 1 ruptures, 1 are shown detected", text)
        self.assertIn("**Control for `fe_mc`**: the intact cell is a measured low, at most 0.3 V through the last 50 ns "
                      "of the pulse, at 225 of 225 points.", text)
        self.assertIn("| 1 of 1 |", line)
        text, line = read(end)
        self.assertIn("0 of the 1 high levels are at points whose intact cell (`fe_intact`) is a measured low", text)
        self.assertIn("1 are at points whose intact cell is still high at the end and 0 at points where it is neither: "
                      "ambiguous, not detections.", text)
        self.assertIn("| 1 of 1 (ambiguous: intact high) |", line)
        # not high is not low: an intact cell at 1.2 V through the last 50 ns is no control
        text, line = read(204.0, in_mn_end=1.2, in_mx_end=1.2, in_det_end=1.2)
        self.assertIn("0 are at points whose intact cell is still high at the end and 1 at points where it is neither", text)
        self.assertIn("Of the 1 ruptures, 0 are shown detected", text)
        self.assertIn("at 224 of 225 points. At the other 1 a high output", text)
        self.assertIn("| 1 of 1 (ambiguous: intact not low) |", line)
        text, line = read(None)
        self.assertIn("**No intact control in this record**", text)
        self.assertIn("none of the 1 high levels is attributed to the filament", text)
        self.assertIn("| 1 of 1 (no intact control) |", line)

    def test_joint_stamps_outside_their_conditions_are_refused(self):
        end = M.FM_PULSE_NS
        good = {"bd": (238.0, end), "hi": (18.0, end), "hd": (280.0, end), "tr": (240.0, end), "ht": (280.0, end)}
        cases = ({}, {"tr": (210.0, end)}, {"hd": (230.0, end)}, {"hi": (18.0, 400.0)}, {"ht": (250.0, end)},
                 {"tr": (240.0, 300.0)}, {"bd": None}, {"tr": None}, {"hd": None})
        for change in cases:
            with self.subTest(change):
                res = capture_matrix("fe_mc")
                for key, pair in {**good, **change}.items():
                    res.rows[0].values.update(stamped("fe_mc", key, *(pair or (None, None))))
                problem = RE.evidence_problem(res)
                if change:
                    self.assertIn("contradictory stamps: ", problem or "accepted")
                else:
                    self.assertIsNone(problem)

    def test_a_joint_stamp_missing_where_both_conditions_held_is_refused(self):
        end = M.FM_PULSE_NS

        def problem(**pairs):
            res = capture_matrix("fe_mc")
            for key, pair in pairs.items():
                res.rows[0].values.update(stamped("fe_mc", key, *(pair or (None, None))))
            return RE.evidence_problem(res)

        good = {"bd": (238.0, end), "tr": (240.0, end), "hi": (280.0, end), "hd": (280.0, end), "ht": (280.0, end)}
        self.assertIsNone(problem(**good))
        self.assertIn("hi and bd both held at 280 ns after PROG_EN, and hd, which holds whenever they do, never held",
                      problem(**{**good, "hd": None, "ht": None}))
        self.assertIn("tr and hd both held at 500 ns after PROG_EN, and ht, which holds whenever they do, never held",
                      problem(**{**good, "ht": None}))
        # a joint stamp that ends before its shared last instant, and one that starts after a rise behind the rupture
        self.assertIn("hd, which holds whenever they do, held from 280 to 400 ns",
                      problem(**{**good, "hd": (280.0, 400.0), "ht": (280.0, 400.0)}))
        self.assertIn("hd, which holds whenever they do, held from 300 to 500 ns",
                      problem(**{**good, "hd": (300.0, end), "ht": (300.0, end)}))
        # no shared instant, no demand: the drop and the output can take turns, one 5 ps step apart
        self.assertIsNone(problem(bd=(238.0, end), tr=(240.0, 250.0), hi=(250.005, 300.0), hd=(250.005, 300.0)))

    def test_a_fall_in_the_pulses_last_nanosecond_is_low_at_its_end(self):
        end = M.FM_PULSE_NS
        # falls in the pulse's last nanosecond: the comparator at 499.5 ns, the output at 499.94 ns, both 0 V at the end
        fell = self.draw(0, 238.0, (280.0, 499.94), (280.0, 499.94), tr=240.0, ht=(280.0, 499.94))
        counts = CAPTURE.mc_counts([fell])
        self.assertEqual((len(counts["held"]), len(counts["tripped"])), (0, 0))
        held = CAPTURE.mc_counts([self.draw(0, 238.0, (280.0, end), (280.0, end), tr=240.0, ht=(280.0, end), cmp_end=3.63)])
        self.assertEqual((len(held["held"]), len(held["tripped"])), (1, 1))
        intact = capture_row("fe_intact", stamped("fe_intact", "in_hi", 16.0, 499.94))
        self.assertFalse(CAPTURE.high_at_end(intact, "in"))
        self.assertEqual(list(CAPTURE.controls(Namespace(rows=[intact])).values()), ["unsettled"])
        # a level that contradicts the stamps of the same output is no reading
        for name, key, level in (("fe_mc", "hi", "det_end"), ("fe_intact", "r1m_hi", "r1m_det_end")):
            for last, volts in ((300.0, 3.63), (None, 3.63), (end, 0.0)):
                res = capture_matrix(name)
                res.rows[0].values.update({**stamped(name, key, last and 280.0, last), level: volts})
                self.assertIn(f"contradictory stamps: {level} = {volts:g} V", RE.evidence_problem(res) or "accepted")

    def test_a_truncated_latch_or_a_high_end_without_its_joint_stamp_writes_no_record(self):
        end = M.FM_PULSE_NS
        # the review's draw: the latch lapses at 200 ns, high from 250 ns, no high behind the rupture on record
        lapsed = {"bd": (100.0, 200.0), "hi": (250.0, end), "hd": None}
        good = {"bd": (100.0, end), "hi": (250.0, end), "hd": (250.0, end)}
        cases = (("bd last held at 200 ns after PROG_EN with st_end = 1", lapsed, {}),
                 ("bd last held at 500 ns after PROG_EN with st_end = 0.2", good, {"st_end": 0.2}),
                 # the last stamps of one sample apart by more than one instant: no common instant, still one end
                 ("det_end is high and bd held at the pulse's end, and hd",
                  {"bd": (100.0, 499.95), "hi": (499.97, end), "hd": None}, {}),
                 ("st_end = 1 at the pulse's end, and bd never held", {}, {"st_end": 1.0}),
                 ("dbal_end = 1 V at the pulse's end, and tr did not hold", good, {"dbal_end": 1.0}),
                 ("dbal_end = 0 V at the pulse's end, and tr held up to it",
                  {**good, "tr": (120.0, end), "ht": (250.0, end)}, {"dbal_end": 0.0}))
        for why, pairs, levels in cases:
            with self.subTest(why), tempfile.TemporaryDirectory() as tmp, mock.patch.object(RE, "THIS_DIR", Path(tmp)), \
                    redirect_stderr(StringIO()) as err:
                res = capture_matrix("fe_mc")
                for key, pair in pairs.items():
                    res.rows[0].values.update(stamped("fe_mc", key, *(pair or (None, None))))
                res.rows[0].values.update(levels)
                root = Path(tmp) / "corners" / RECORD_ID
                root.mkdir(parents=True)
                (root / "run-provenance.json").write_text(json.dumps(
                    {**PROV, "decks": ["fe_mc"], "inputs": RE.DR.input_hashes(RE, None, ["fe_mc"])}))
                with mock.patch.object(RE, "saved_results", return_value={"fe_mc": res}):
                    self.assertNotEqual(RE.render_only(RECORD_ID, None), 0)
                self.assertIn(why, err.getvalue())
                self.assertFalse((Path(tmp) / "records").exists())
        # the last sample lies up to a step before the end
        self.draw(0, (100.0, end - 0.02), (250.0, end - 0.02), (250.0, end - 0.02), det_end=3.3)

    def test_what_only_the_end_level_shows_is_reported_without_an_instant(self):
        # the review's ramps, 1 ns long: the state reads 0.5005 and the drop 0.3005 V at 500 ns, a step behind the last sample
        end = M.FM_PULSE_NS
        late = self.draw(0, hi=(20.0, end), st_end=0.5005)
        drop = self.draw(1, 100.0, dbal_end=0.3005)
        below = self.draw(2, 100.0, dbal_end=0.2995)
        counts = CAPTURE.mc_counts([late, drop, below])
        self.assertEqual({k: [r.sample for r in counts[k]] for k in ("at_end", "events", "held", "trips", "trip_end", "above", "crossed")},
                         {"at_end": [0], "events": [1, 2], "held": [], "trips": [1], "trip_end": [1], "above": [], "crossed": []})
        self.assertEqual((counts["d_rc"], counts["d_dec"], counts["delay"]), ([], [], []))
        res = self.mc_matrix(late, drop, below)
        self.assertIsNone(RE.evidence_problem(res))
        text = "\n".join(CAPTURE.mc_findings(res))
        self.assertIn("**1 more draws reach the broken-down state only at the pulse's end**", text)
        self.assertIn("in 1 of 2 events; 1 never reach it", text)
        self.assertIn("In 1 it is there only at the pulse's end, inside the last time step: a crossing without an instant", text)
        label = CAPTURE.point_label(CAPTURE.point(res.rows[0]))
        line, = (x for x in CAPTURE.point_table({"fe_mc": res}) if x.startswith(f"| {label} |"))
        self.assertIn(f"| 2 of {M.MC_N} (+1 at the end only) |", line)

    def test_an_intact_level_is_low_or_high_through_the_end_only_with_the_end_itself(self):
        # the review's 100 ps ramp: the window's last sample is under 0.3 V, the level at 500 ns is not
        def state(**levels):
            row = capture_row("fe_intact", {**dict.fromkeys(M.FE_INTACT_NAMES, 0.0), **levels})
            CAPTURE.check_stamps(row)
            return CAPTURE.controls(Namespace(rows=[row]))[CAPTURE.point(row)]

        self.assertEqual(state(in_mx_end=0.2871, in_det_end=0.2999), "low")
        self.assertEqual(state(in_mx_end=0.2871, in_det_end=0.3135), "unsettled")
        self.assertEqual(state(in_mx_end=0.3135, in_det_end=0.2871), "unsettled")
        res = capture_matrix("fe_intact")
        for row in res.rows:
            row.values.update({**stamped("fe_intact", "r10k_hi", 16.0, M.FI_PULSE_NS), "r10k_mn_end": 3.63})
        res.rows[0].values.update(r10k_det_end=2.0, r1m_mx_end=0.2871, r1m_det_end=0.3135)    # both leave in the last step
        self.assertIsNone(RE.evidence_problem(res))
        self.assertIn("10 kohm asserts on 225 of 225 units and is high through the last 50 ns on 224",
                      "\n".join(CAPTURE.intact_findings(res)))
        rows = CAPTURE.fault_table({"fe_intact": res})
        self.assertIn("| 10 kohm across the cell | 225 of 225 | 224 of 225 | 0 of 225 |", "\n".join(rows))
        self.assertIn("| 1000 kohm across the cell | 0 of 225 | 0 of 225 | 224 of 225 |", "\n".join(rows))
        # the window's largest level and the stamps read one output
        for last, peak in ((480.0, 0.1), (300.0, 3.3), (None, 3.3)):
            res = capture_matrix("fe_intact")
            res.rows[0].values.update({**stamped("fe_intact", "in_hi", last and 16.0, last), "in_mx_end": peak})
            self.assertIn(f"contradictory stamps: in_mx_end = {peak:g} V", RE.evidence_problem(res) or "accepted")

    def test_monte_carlo_units_are_keyed_by_draw_and_requests_split_by_process(self):
        self.assertEqual(len(M.unit_keys("fe_intact")), 225)
        self.assertEqual(len(M.unit_keys("fe_idle")), 225)
        self.assertEqual(len(M.unit_keys("fe_mc")), 225 * M.MC_N)
        deck = M.fe_deck("fe_mc")
        self.assertTrue(deck.mc)
        self.assertEqual(deck.request_suffixes, tuple(f"_{p}" for p in PROCS))
        self.assertEqual(M.fe_deck("fe_idle").request_suffixes, ("",))
        self.assertEqual(len({M.mc_seed(p) for p in PROCS}), 5)
        report = {"corners": [{"corner_id": "typical/vdd=3.3/27C/mc7", "process": "typical", "temperature_c": 27,
                               "supply_v": {"vdd": 3.3, "vpp": 9.5}, "status": "pass", "measurements": []}]}
        row, = M.rows_of("fe_mc", report)
        self.assertEqual(row.unit_key, ("typical", 27.0, 3.3, 9.5, 7))

    def test_the_intact_units_are_joined_by_point_under_each_copys_prefix(self):
        """One copy to a unit: a point's four units become the row the four-copy deck reported, or no evidence."""
        def unit(proc, temp, vdd, vpp, tag, status="pass", ohms=None, **values):
            ohms = M.FAULT_OHMS[tag] if ohms is None else ohms
            vals = dict.fromkeys(M.FE_INTACT_UNIT_NAMES, 0.0)
            vals.update({f"{M.FAULT_TAGS[0]}_{k}": v for k, v in values.items()})
            return {"corner_id": f"{proc}/vdd={vdd:.3f}_vpp={vpp:.3f}V/{temp:g}C/params:rflt={ohms:g}", "process": proc,
                    "temperature_c": temp, "supply_v": {"vdd": vdd, "vpp": vpp}, "params": {"rflt": ohms}, "status": status,
                    "measurements": [{"name": n, "value": v} for n, v in vals.items()]}

        def point(proc="fs", temp=125, vdd=3.3, vpp=9.65, **units):
            """The point's units: a keyword a copy tag whose value is the unit's own arguments to `unit`."""
            return [unit(proc, temp, vdd, vpp, tag, **args) for tag, args in units.items()]

        report = {"corners": point(**{"in": {}, "r10k": {"hi_last": 800.0}, "r82k": {}, "r1m": {"det_end": 2.0}})
                  + point(vpp=9.75, **{"in": {}})}
        rows = M.rows_of_intact("fe_intact", report)
        self.assertEqual(len(rows), 2)
        row = rows[0]
        self.assertEqual((row.process, row.temp_c, row.supply, row.unit_key), ("fs", 125.0, {"vdd": 3.3, "vpp": 9.65},
                                                                              ("fs", 125.0, 3.3, 9.65)))
        self.assertEqual((row.status, row.units), ("pass", 4))
        self.assertEqual(set(row.values), set(M.FE_INTACT_NAMES))
        self.assertEqual((row.get("in_hi_last"), row.get("r10k_hi_last"), row.get("r10k_hi_first"), row.get("r1m_det_end")),
                         (0.0, 800.0, 0.0, 2.0))                  # each unit's readings under its own copy's prefix
        self.assertNotIn("rflt", row.supply)
        self.assertEqual(row.corner_id.count("params:rflt="), 4)
        self.assertTrue(row.has_readings)
        self.assertEqual({r.unit_key for r in rows}, {("fs", 125.0, 3.3, 9.65), ("fs", 125.0, 3.3, 9.75)})
        # a point's missing unit, one that did not pass, a repeated one and one whose shunt names no copy
        three, = M.rows_of_intact("fe_intact", {"corners": point(**{"in": {}, "r10k": {}, "r82k": {}})})
        self.assertEqual((three.status, three.units), ("incomplete", 3))
        self.assertFalse(three.has_readings)
        self.assertIn("1 non-passing", M.DeckResult("fe_intact", "pass", [], [three]).matrix_problem())
        failed, = M.rows_of_intact("fe_intact", {"corners": point(**{"in": {}, "r10k": {"status": "fail"}, "r82k": {}, "r1m": {}})})
        self.assertEqual((failed.status, failed.units, failed.has_readings), ("fail", 4, True))
        self.assertIsNotNone(M.DeckResult("fe_intact", "pass", [], [failed]).matrix_problem())
        repeated, = M.rows_of_intact("fe_intact", {"corners": point(**{"in": {}, "r10k": {}}) + point(**{"in": {}})})
        self.assertEqual(repeated.status, "repeated")
        odd = M.rows_of_intact("fe_intact", {"corners": point(**{"in": {}, "r10k": {}, "r82k": {}, "r1m": {}, "extra": {"ohms": 5.0}})})
        self.assertEqual(len(odd), 2)                           # kept as it read, under the copy tag, with its shunt
        self.assertEqual((odd[1].values["in_hi_last"], odd[1].supply["rflt"], odd[0].status), (0.0, 5.0, "pass"))
        self.assertIn("1 repeated", M.DeckResult("fe_intact", "pass", [], odd).matrix_problem())
        # the record's run conditions count the simulated units, not the lines
        conditions = "\n".join(CAPTURE.conditions({"fe_intact": M.DeckResult("fe_intact", "pass", [], rows)}))
        self.assertIn("| 5 (2 lines, 1, 4 units a point) | not read |", conditions)

    def test_idle_exceptions_and_false_detects_are_findings(self):
        def complete(name, values):
            keys = sorted(M.unit_keys(name))
            return M.DeckResult(name, "pass", [{"status": "pass"}],
                                [M.Row(name, "c", p, t, {"vdd": vdd, "vpp": vpp}, "pass", dict(values))
                                 for p, t, vdd, vpp in keys])

        intact = {n: 0.0 for n in M.FE_INTACT_NAMES}
        intact.update(stamped("fe_intact", "in_hi", 40.0, 250.0))
        idle = {n: 0.0 for n in M.FE_IDLE_NAMES}
        text = "\n".join(CAPTURE.findings({"fe_intact": complete("fe_intact", intact),
                                           "fe_idle": complete("fe_idle", idle)}))
        self.assertIn("False detect on the intact cell: 225 of 225 units", text)
        self.assertIn("At every point the intact cell stops reading high before the end of its 500 ns pulse, its last high at "
                      "most 250 ns after `PROG_EN`", text)
        self.assertIn(f"0 asserted detects over {225 * len(M.IDLE_RAMPS)} cases", text)

    def test_a_finding_names_its_corner_and_the_conducting_path(self):
        keys = sorted(M.unit_keys("fe_intact"))
        base = {n: 0.0 for n in M.FE_INTACT_NAMES}
        rows = []
        for i, (proc, temp, vdd, vpp) in enumerate(keys):
            values = dict(base)
            # one point never asserts, one falls inside the blind target, one holds to the end of the pulse
            first, last = {0: (None, None), 1: (20.0, 28.0), 2: (22.0, M.FI_PULSE_NS)}.get(i, (25.0, 250.0))
            values.update(stamped("fe_intact", "in_hi", first, last))
            values.update(stamped("fe_intact", "r10k_hi", 25.0, M.FI_PULSE_NS))
            values["r10k_mn_end"] = vdd
            rows.append(M.Row("fe_intact", "c", proc, temp, {"vdd": vdd, "vpp": vpp}, "pass", values))
        text = "\n".join(CAPTURE.intact_findings(M.DeckResult("fe_intact", "pass", [], rows)))
        label = lambda i: CAPTURE.point_label(keys[i])  # noqa: E731
        self.assertIn("False detect on the intact cell: 224 of 225 units** assert (target 0), at the points "
                      "marked 1 of 1", text)
        self.assertIn(f"Earliest first high: 20 ns at {label(1)}.", text)
        self.assertIn(f"Latest first high: 25 ns at {label(3)}.", text)        # the slow end is a finding too
        self.assertIn(f"Latest last high: at least 500 ns at {label(2)}. 1 of them are still high", text)
        self.assertIn("Blind interval over target: 223 of 225 units", text)
        self.assertIn(f"longest, at least 500 ns at {label(2)} (10.00 `clk`)", text)
        self.assertIn("At 1 of 225 points the intact cell is still high at the end of its 500 ns pulse, the length "
                       "of the `fe_mc` pulse", text)
        self.assertIn("its last high there is a lower bound, and a high output of that deck at its pulse's end does "
                       "not show a breakdown at those points", text)
        self.assertNotIn("is not the intact cell's", text)
        self.assertNotIn("the intact cell stops reading high before the end", text)
        self.assertIn("10 kohm asserts on 225 of 225 units and is high through the last 50 ns on 225; "
                      "81.7 kohm asserts on 0 of 225 units", text)


def capture_matrix(name: str) -> object:
    """A complete synthetic matrix of one capture deck: every reading 0 (nothing ever asserts)."""
    values = {n: 0.0 for n in M.expected_names(name)}
    rows = [M.Row(name, "c", key[0], key[1], {"vdd": key[2], "vpp": key[3]}, "pass", dict(values),
                  sample=key[4] if len(key) > 4 else None) for key in sorted(M.unit_keys(name))]
    return M.DeckResult(name, "pass", [], rows)


class CaptureRecord(unittest.TestCase):
    """The capture record itself, rendered through the shared entry point."""

    def render(self, results):
        return RENDER.render(RECORD_ID, results, {**PROV, "decks": list(M.CAPTURE_DECKS)}, None)

    def test_a_complete_matrix_renders_every_section(self):
        record = self.render({n: capture_matrix(n) for n in M.CAPTURE_DECKS})
        self.assertIn("No false detect on the intact cell: 0 of 225 units", record)
        self.assertIn("### Per PVT point and pad voltage", record)
        self.assertIn("10 kohm across the cell", record)
        self.assertIn("No case exceeds 0.3 V.", record)
        self.assertIn(f"Readings start {M.FQ_SETTLED_NS:g} ns into the transient", record)
        self.assertNotIn("{M.", record)
        self.assertEqual(list(CMT.mismatches(record)), [])

    def test_a_record_without_fe_mc_says_what_it_does_not_measure(self):
        decks = ["fe_intact", "fe_idle"]
        record = RENDER.render(RECORD_ID, {n: capture_matrix(n) for n in decks}, {**PROV, "decks": decks}, None)
        self.assertIn("# Breakdown detector: intact cell and idle pad — record", record)
        self.assertIn("### A fault that is not an oxide event", record)
        self.assertIn("### Idle and waiting", record)
        self.assertIn("**`fe_mc` was not run**", record)
        self.assertIn("### Not measured in this record", record)
        self.assertIn("The 99.87 % target is neither demonstrated nor refuted here.", record)
        self.assertIn("The 7-of-7 fixed-draw target was not evaluated.", record)
        self.assertIn("The breakdown columns read `not run`", record)
        self.assertNotIn("draws per line", record)
        self.assertNotIn("one seed per process bundle", record)
        self.assertIn("Every number is conditional on the ASSUMED breakdown model", record)
        self.assertEqual(list(CMT.mismatches(record)), [])
        full = self.render({n: capture_matrix(n) for n in M.CAPTURE_DECKS})
        self.assertIn("breakdown during the pulse — record", full)
        self.assertIn("one seed per process bundle", full)
        self.assertNotIn("Not measured in this record", full)

    def test_a_one_deck_record_renders_only_what_it_ran(self):
        def render(name):
            return RENDER.render(RECORD_ID, {name: capture_matrix(name)}, {**PROV, "decks": [name]}, None)

        intact = render("fe_intact")
        self.assertIn("# Breakdown detector: intact cell — record", intact)
        self.assertIn("### Per PVT point and pad voltage", intact)
        self.assertIn("### A fault that is not an oxide event", intact)
        self.assertNotIn("### Idle and waiting", intact)
        self.assertNotIn("has no complete matrix", intact)
        self.assertIn("- `fe_idle` was not run: no result with `PROG_EN` low", intact)
        self.assertIn("The 7-of-7 fixed-draw target was not evaluated.", intact)
        idle = render("fe_idle")
        self.assertIn("# Breakdown detector: idle pad — record", idle)
        self.assertIn("### Idle and waiting", idle)
        self.assertNotIn("### Per PVT point and pad voltage", idle)
        self.assertNotIn("### A fault that is not an oxide event", idle)
        self.assertIn("- `fe_intact` was not run: no false-detect count on an intact cell", idle)
        for record in (intact, idle):
            self.assertIn("Every number is conditional on the ASSUMED breakdown model", record)
            self.assertEqual(list(CMT.mismatches(record)), [])

    def test_every_record_with_fe_mc_says_the_fixed_draws_were_not_evaluated(self):
        for decks in (["fe_mc"], ["fe_intact", "fe_mc"], ["fe_idle", "fe_mc"], list(M.CAPTURE_DECKS)):
            with self.subTest(decks):
                record = RENDER.render(RECORD_ID, {n: capture_matrix(n) for n in decks}, {**PROV, "decks": decks}, None)
                convention, = (x for x in record.splitlines() if x.startswith("- **Statistical convention**"))
                self.assertIn(f"{M.MC_N} of {M.MC_N} does not demonstrate the 99.87 % target", convention)
                self.assertIn("The 7-of-7 fixed-draw target was not evaluated", convention)
                self.assertEqual("The other decks are deterministic." in convention, len(decks) > 1)
                # the intact cell's unit is described only where one was simulated
                ran = "fe_intact" in decks
                self.assertEqual("The intact cell (`fe_intact`) is one deterministic unit per line" in record, ran)
                self.assertEqual(f"{M.FI_PULSE_NS:g} ns long" in record, ran)
                self.assertEqual("The false-detect and blind-interval columns read `not run`" in record, not ran)
                self.assertIn(f"take {M.MC_N} draws per line", record)
                self.assertEqual(list(CMT.mismatches(record)), [])

    def test_a_mixed_record_keeps_the_capture_findings_and_convention(self):
        """A capture deck beside #815 or signature decks is stated as it is in a record of its own."""
        fe815, sig = list(M.FE815_DECKS), list(DECK_NAMES)
        everything = [d.name for d in M.plan()]
        for decks in (["fe_det", "fe_idle"], ["fe_det", "fe_mc"], ["fe_lat", "fe_intact", "fe_mc"],
                      [*fe815, *M.CAPTURE_DECKS], [*sig, "fe_idle"], [*sig, "fe_mc"], everything):
            with self.subTest(decks):
                res = {n: capture_matrix(n) for n in decks if n not in sig}
                res.update({n: r for n, r in results().items() if n in decks})
                if "fe_idle" in decks:                          # one exception, at a named point
                    bad = res["fe_idle"].rows[0]
                    bad.values.update(stamped("fe_idle", "dc_hi", 10.0, 20.0), dc_mx=2.97)
                prov = {**PROV, "decks": decks}
                record = RENDER.render(RECORD_ID, res, prov, None)
                convention, = (x for x in record.splitlines() if x.startswith("- **Statistical convention**"))
                own = {n: res[n] for n in M.CAPTURE_DECKS if n in res}
                for line in (*CAPTURE.conditions(own), *CAPTURE.findings(own)):
                    self.assertIn(line, record)
                if "fe_idle" in decks:
                    self.assertIn("**1 asserted detects over 1800 cases**", record)
                    self.assertIn(f"- {CAPTURE.point_label(CAPTURE.point(bad))}, dc: peak 2.97 V", record)
                if "fe_mc" in decks:
                    self.assertNotIn("no Monte Carlo.", convention)
                    self.assertIn(f"{M.MC_N} of {M.MC_N} does not demonstrate the 99.87 % target", convention)
                    self.assertIn("The 7-of-7 fixed-draw target was not evaluated", convention)
                else:
                    self.assertIn("**`fe_mc` was not run**", convention)
                    self.assertIn("### Not measured in this record", record)
                for name in decks:
                    self.assertEqual(record.count(f"**{name}**: "), 1, name)
                self.assertEqual("it is not a complete run of `plan()`" in record,
                                 bool(set(decks) & set(sig)) and decks != everything)
                self.assertEqual(list(CMT.mismatches(record)), [])

    def test_a_record_without_a_capture_deck_keeps_its_convention(self):
        fe = RENDER.render(RECORD_ID, {"fe_det": capture_matrix("fe_det")}, {**PROV, "decks": ["fe_det"]}, None)
        self.assertIn("- **Statistical convention**: seven fixed draws of the assumed log-normal filament "
                      "distribution, no Monte Carlo.\n", fe)
        sig = RENDER.render(RECORD_ID, results(), PROV, None)
        self.assertIn("- **Statistical convention**: no Monte Carlo. The filament is a fixed draw", sig)
        for record in (fe, sig):
            self.assertNotIn("Capture decks (#816)", record)

    def test_a_record_states_the_conditions_its_run_was_simulated_under(self):
        # A deferred run can predate the renderer: its saved options, not today's CAPTURE_OPTIONS, are the record's.
        records = {}
        for options in ("gmin=1e-13 rshunt=1e13", "gmin=1e-12 rshunt=1e13 itl4=100 abstol=1e-8"):
            with tempfile.TemporaryDirectory() as tmp:
                bdir = Path(tmp) / "fe_idle"
                bdir.mkdir()
                first, _, rest = options.partition(" ")
                body = f".options {first}\n.options {rest}\n".encode()
                (bdir / "body.spice").write_bytes(body)
                corners = [{"corner_id": f"c{i}", "process": p, "temperature_c": t, "supply_v": {"vdd": vdd, "vpp": vpp},
                            "status": "pass", "measurements": [{"name": n, "value": 0.0} for n in M.FE_IDLE_NAMES]}
                           for i, (p, t, vdd, vpp) in enumerate(sorted(M.unit_keys("fe_idle")))]
                (bdir / "report.json").write_text(json.dumps({
                    "status": "pass", "corners": corners,
                    "environment": {"netlist_sha256": hashlib.sha256(body).hexdigest()}}))
                results = RE.saved_results(Path(tmp), ["fe_idle"])
            self.assertIsNone(RE.evidence_problem(results["fe_idle"]))
            record = RENDER.render(RECORD_ID, results, {**PROV, "decks": ["fe_idle"]}, None)
            self.assertIn("- **Corner matrix run**:", record)
            self.assertIn("| `fe_idle` | ff, fs, sf, ss, typical | -40, 27, 125 | 2.97, 3.3, 3.63 | "
                          f"{', '.join(f'{v:g}' for v in M.PAD_V)} | 225 | `{options}` |", record)
            self.assertEqual(list(CMT.mismatches(record)), [])
            records[options] = record
        self.assertEqual(len(set(records.values())), 2)

    def test_the_conditions_are_the_simulated_units_not_the_planned_axes(self):
        res = capture_matrix("fe_idle")
        res.rows = [r for r in res.rows if r.process == "ss" and r.temp_c == 27.0 and r.supply["vdd"] == 3.3]
        self.assertIn(f"| `fe_idle` | ss | 27 | 3.3 | {', '.join(f'{v:g}' for v in M.PAD_V)} | 5 | not read |",
                      "\n".join(CAPTURE.conditions({"fe_idle": res})))
        mc = "\n".join(CAPTURE.conditions({"fe_mc": capture_matrix("fe_mc")}))
        self.assertIn(f"| {225 * M.MC_N} ({M.MC_N} draws a point) |", mc)

    def test_a_missing_reading_withholds_that_decks_verdict(self):
        for name, key in (("fe_intact", "r10k_mn_end"), ("fe_idle", "dc_mx"), ("fe_mc", "pre_mx")):
            with self.subTest(name):
                results = {n: capture_matrix(n) for n in M.CAPTURE_DECKS}
                results[name].rows[0].values[key] = None
                record = self.render(results)
                self.assertIn(f"**No verdict from `{name}`**", record)


class Record(unittest.TestCase):
    def test_runner_warning_uses_the_displayed_jobs_across_reports(self):
        partial = remote_block(REPORT_09)
        empty = {"fleet": [], "job_id": "unlaunched", "runner_compatibility": "mismatch"}
        res = M.DeckResult("sig_bl", jobs=[{"remote": partial}, {"remote": empty}])
        status = RENDER.deck_status("sig_bl", {"sig_bl": res})
        self.assertIn("fleet job `klt-sim-25aa612ecc7f`, runner klt `0.9.0`.", status)
        self.assertNotIn("runner_version_check: warn", status)

        res.jobs.append({"remote": {"job_id": "older", "runner_klt_version": "0.7.0",
                                    "runner_compatibility": "mismatch"}})
        status = RENDER.deck_status("sig_bl", {"sig_bl": res})
        self.assertIn("fleet job `klt-sim-25aa612ecc7f, older`, runner klt `0.9.0, 0.7.0` "
                      "(`runner_version_check: warn`", status)

    def test_extended_ramp_resolves_large_step_delays_above_the_old_ceiling(self):
        row = M.Row("fe_lat", "sf", "sf", -40, {"vdd": 3.63, "vpp": 9.85}, "pass",
                    dict.fromkeys(M.FE_LAT_NAMES, 0.0))
        for ns in M.FE_RAMP_SAMPLES_NS:
            row.values[f"r_cmp_{M.ttag(ns)}"] = 3.63 if ns >= 2800 else 0.0
        for ns in M.FE_LAT_SAMPLE_NS:
            row.values[f"l_zm3_bd_{M.ttag(ns)}"] = 3.63 if ns >= 51 else 0.0
        timing, delays = RENDER.timing_rows(row)
        self.assertAlmostEqual(float(timing[1].split()[0]), 0.559)
        self.assertEqual(delays[1], "50.8 **MISS** / 1.016")
        self.assertEqual(delays[-1], "step below measured threshold; no rise by 450 ns after step")

        # A step below the measured trip can still raise the output: keep both observations.
        for ns in M.FE_LAT_SAMPLE_NS:
            row.values[f"l_zp3_bd_{M.ttag(ns)}"] = 3.63 if ns >= 425 else 0.0
        _, below = RENDER.timing_rows(row)
        self.assertEqual(below[-1], "step below measured threshold; rise 424 ns after step / 8.480 cycles")

        del row.values["r_cmp_p2800"]
        self.assertFalse(row.has_readings)
        timing, delays = RENDER.timing_rows(row)
        self.assertEqual(timing[1], "missing")
        no_rise = "trip threshold unavailable; no rise by 450 ns after step"
        self.assertEqual(delays[1], "trip threshold unavailable; rise 50.8 ns after step / 1.016 cycles")
        self.assertEqual(delays[2:-1], [no_rise] * 5)
        self.assertEqual(delays[-1], "trip threshold unavailable; rise 424 ns after step / 8.480 cycles")

    def test_original_saved_ramp_uses_its_own_sample_window(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bdir = root / "fe_lat"
            bdir.mkdir()
            body = ".options gmin=1e-12\nBRB_R bl_r 0 V = 'v(vpp_pad) - min(2e5*max(time-1.2e-6,0), 0.52)'\n"
            (bdir / "body.spice").write_text(body)
            report = {"status": "pass", "corners": [{"supply_v": {"vdd": 3.63, "vpp": 9.85},
                      "measurements": [{"name": key, "value": 0.0} for key in M.FE_LAT_052_NAMES]}]}
            (bdir / "report.json").write_text(json.dumps(report))
            row, = RE.saved_results(root, ["fe_lat"])["fe_lat"].rows
            self.assertTrue(row.has_readings)
            timing, delays = RENDER.timing_rows(row)
            self.assertEqual(timing[1], "no trip through 0.52 V **MISS**")
            self.assertEqual(delays[1:], ["trip threshold unavailable; no rise by 450 ns after step"] * 7)

    def test_front_end_timing_distinguishes_target_misses_from_absent_readings(self):
        row = M.Row("fe_lat", "tt", "typical", 27, {"vdd": 3.3, "vpp": 9.85}, "pass",
                    dict.fromkeys(M.FE_LAT_NAMES, 0.0))
        for ns in M.FE_RAMP_SAMPLES_NS:
            row.values[f"r_cmp_{M.ttag(ns)}"] = 3.3 if ns >= 1500 else 0.0
        for ns in M.FE_HOLD_SAMPLES_NS:
            row.values[f"h_bd_{M.ttag(ns)}"] = 3.3 if 10 <= ns < 90 else 0.0
        row.values["h_seen_end"] = 3.3
        del row.values["l_zm3_bd_p5"]
        timing, delays = RENDER.timing_rows(row)
        self.assertAlmostEqual(float(timing[1]), 0.299)
        self.assertIn("MISS", timing[3])
        self.assertEqual(delays[1], "missing")
        self.assertIn("no rise", delays[2])
        self.assertIn("MISS", delays[2])
        with mock.patch.object(M.DeckResult, "matrix_problem", return_value=None):
            res = M.DeckResult("fe_lat", "pass", [], [row])
            self.assertIn("l_zm3_bd_p5", RE.evidence_problem(res))
            row.values.update(l_zm3_bd_p5=0, r_vdd=3.3, r_vpp=9.85, r_bl=9.50)
            self.assertIn("r_bl differs from requested vpp", RE.evidence_problem(res))

    def test_record_reports_solver_conditions_from_each_saved_front_end_deck(self):
        # A deferred run can predate the renderer. Use different gmin values to
        # catch a record that substitutes today's settings for the saved deck.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, cards in {
                "fe_det": [".options gmin=1e-13"],
                "fe_lat": [".options gmin=1e-12"],
                "fe_stress": [".options gmin=1e-12", ".options rshunt=1e13 itl4=100 cshunt=1e-15 reltol=0.003"],
            }.items():
                (root / name).mkdir()
                body = "\n".join(cards).encode()
                (root / name / "body.spice").write_bytes(body)
                report = {"status": "pass", "environment": {"netlist_sha256": hashlib.sha256(body).hexdigest()}}
                (root / name / "report.json").write_text(json.dumps(report))
            for names in (M.FE815_DECKS, ("sig_bl", *M.FE815_DECKS)):
                record = RENDER.render(RECORD_ID, RE.saved_results(root, names), {**PROV, "decks": names}, None)
                self.assertIn("| `fe_det` | `gmin=1e-13` |", record)
                self.assertIn("| `fe_lat` | `gmin=1e-12` |", record)
                self.assertIn("| `fe_stress` | `gmin=1e-12 rshunt=1e13 itl4=100 cshunt=1e-15 reltol=0.003` |", record)
                self.assertIn("cshunt defaults to 0 F and reltol to 1e-3", record)
                if "sig_bl" in names:
                    self.assertIn("signature decks (`sig_bl`, `sig_pl`) use gmin = 1e-13 S", record)

            (root / "fe_stress" / "body.spice").write_text(".options gmin=1e-13")
            with self.assertRaisesRegex(ValueError, "differs from the simulated netlist"):
                RE.saved_results(root, ["fe_stress"])

    def test_correction_fetches_the_front_end_body_with_its_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "run-provenance.json").write_text(json.dumps({**PROV, "decks": ["fe_stress"]}))
            manifest = root / "manifest.json"
            names = ("run-provenance.json", "fe_stress/body.spice", "fe_stress/report.json", "fe_stress/request.json")
            manifest.write_text(json.dumps({"entries": [{"name": n} for n in names]}))
            with mock.patch.object(ES, "manifest_path", return_value=manifest), \
                    mock.patch.object(ES, "fetch_run", return_value=root) as fetch:
                RE.run_dir_for_rendering(RECORD_ID, store_dest=root)
            self.assertEqual([call.kwargs["names"] for call in fetch.call_args_list],
                             [{"run-provenance.json"}, {"fe_stress/report.json", "fe_stress/body.spice"}])

    def test_stress_record_compares_absolute_peaks_and_identifies_unknown_ratings(self):
        row = M.Row("fe_stress", "tt", "typical", 27, {"vdd": 3.3, "vpp": 9.85}, "pass",
                    dict.fromkeys(M.FE_STRESS_NAMES, 0.0))
        row.values["min_sdp_swp"] = -7.5
        row.values["oib_pre_vpp"] = 9.85
        row.values["oib_pre_sdp"] = 9.848
        row.values["oib_rbp_min"] = -9.78
        row.values["oib_min_sdp_swp"] = -9.78
        row.values["oib_max_swp_vss"] = 11.58
        res = M.DeckResult("fe_stress", "pass", [], [row], solver_options="gmin=1e-12 rshunt=1e13 itl4=100 abstol=1e-8")
        record = RENDER.render(RECORD_ID, {"fe_stress": res}, {**PROV, "decks": ["fe_stress"]}, None)
        self.assertIn("pn 7.5 **MISS** / 6 V", record)
        self.assertIn("pn 9.78 **MISS** / 6 V", record)
        self.assertIn("ds 11.58 **MISS** / 10 V", record)
        self.assertIn("OI-B charged-chain re-enable at 9.85 V", record)
        self.assertIn("rating unknown", record)
        self.assertEqual(list(CMT.mismatches(record)), [])
        self.assertAlmostEqual(RENDER.time_over([(0, -8), (8, 8)], 6), 2)

    def test_partial_reports_cannot_publish_full_matrix_verdicts(self):
        with tempfile.TemporaryDirectory() as tmp:
            exp = Path(tmp)
            root = exp / "corners" / RECORD_ID
            root.mkdir(parents=True)
            (root / "run-provenance.json").write_text(json.dumps({**PROV, "inputs": RE.input_hashes()}))
            results = {}
            for name in DECK_NAMES:
                directory = root / name
                directory.mkdir()
                supply = {"vdd": 2.97, "vpp": 9.5}
                values = sig_values("ss", 125, supply)
                corner = {"process": "ss", "temperature_c": 125, "supply_v": supply, "status": "pass",
                          "measurements": [{"name": k, "value": v} for k, v in values.items()]}
                (directory / "report.json").write_text(json.dumps({"status": "pass_partial", "corners": [corner]}))
                results[name] = M.load_deck(name, directory)
            with mock.patch.object(RE, "THIS_DIR", exp), redirect_stderr(StringIO()) as err:
                self.assertNotEqual(RE.render_only(RECORD_ID, None), 0)
            self.assertIn("224 missing", err.getvalue())
            self.assertFalse((exp / "records").exists())
            self.assertFalse((exp / "netlist-snapshots").exists())
            self.assertIn("Full-matrix verdicts are unavailable", "\n".join(RENDER.verdict_text(results["sig_bl"], "bl")))
            self.assertIn("comparison is unavailable", "\n".join(RENDER.compare(results)))

    def test_matrix_checks_keys_and_unit_status_even_when_count_matches(self):
        units = rows("sig_bl")
        res = M.DeckResult("sig_bl", "pass_partial", [], units)
        self.assertIsNone(res.matrix_problem())
        units[0] = units[1]
        self.assertIn("1 missing, 0 unexpected, 1 repeated", res.matrix_problem())
        units[-1].supply["vpp"] = 99
        units[-1].status = "fail"
        self.assertIn("2 missing, 1 unexpected, 1 repeated, 1 non-passing", res.matrix_problem())

    def test_missing_timing_sample_is_distinct_from_a_measured_overlap(self):
        result = results()
        bl = result["sig_bl"]
        del bl.rows[0].values["in_ibl_p2"]
        self.assertIn("224 with every reading", RENDER.deck_status("sig_bl", result))
        text = "\n".join(RENDER.verdict_text(bl, "bl"))
        summary = next(l for l in text.splitlines() if l.startswith("| leg current, BL branch | above"))
        self.assertIn("7.7e-05 | 3.827201e-05", summary)
        self.assertTrue(summary.endswith(RENDER.MISSING + " |"))
        self.assertIn("| leg current, BL branch | " + RENDER.MISSING + " | 4 ns at", text)
        self.assertIn("Timing evidence is incomplete", text)
        comparison = "\n".join(RENDER.compare(result))
        self.assertIn("| leg current, BL branch | 7.7e-05 | 7.7e-05 | " + RENDER.MISSING + " | 4 ns", comparison)

    def test_correct_appends_a_record_linked_to_the_verified_original_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            exp = repo / "sim" / M.EXPERIMENT
            source = exp / "records" / f"{RECORD_ID}.md"
            R.write_once(source, "first record")
            snapshot = exp / "netlist-snapshots" / f"{RECORD_ID}.spice"
            R.write_once(snapshot, DECKS.snapshot())
            manifest = ES.manifest_path(repo, M.EXPERIMENT, RECORD_ID)
            R.write_once(manifest, "{}")
            prov = {**PROV, "inputs": RE.input_hashes(), "decks": ["sig_bl"]}
            (exp / "run-provenance.json").write_text(json.dumps(prov))
            R.write_once(exp / "sig_bl" / "report.json", "{}")  # load_deck supplies the parsed fixture below
            res = M.DeckResult("sig_bl", "pass", [], rows("sig_bl"))
            new_id = "20261206-000000-1234567"
            with mock.patch.object(RE, "THIS_DIR", exp), mock.patch.object(ES, "manifest_path", return_value=manifest), \
                    mock.patch.object(RE, "run_dir_for_rendering", return_value=exp), \
                    mock.patch.object(RE.M, "load_deck", return_value=res), \
                    mock.patch.object(R, "allocate_record_id", return_value=new_id):
                self.assertEqual(RE.main(["--correct", RECORD_ID]), 0)
                text = (exp / "records" / f"{new_id}.md").read_text()
                self.assertIn(f"**Supersedes**: `{RECORD_ID}`", text)
                self.assertIn(manifest.name, text)
                self.assertIn(f"netlist-snapshots/{RECORD_ID}.spice", text)
                del res.rows[0].values["in_ibl_p2"]
                with redirect_stderr(StringIO()) as err:
                    self.assertNotEqual(RE.main(["--correct", RECORD_ID]), 0)
                self.assertIn("1 missing measurement(s): in_ibl_p2", err.getvalue())
            self.assertEqual(source.read_text(), "first record")
            self.assertEqual(snapshot.read_text(), DECKS.snapshot())

    def test_correct_fetches_only_the_request_report_in_either_encoding(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            exp = repo / "sim" / M.EXPERIMENT
            source = exp / "records" / f"{RECORD_ID}.md"
            R.write_once(source, "first record")
            R.write_once(exp / "netlist-snapshots" / f"{RECORD_ID}.spice", DECKS.snapshot())
            manifest = ES.manifest_path(repo, M.EXPERIMENT, RECORD_ID)
            manifest.parent.mkdir(parents=True)
            stub = repo / "get-artifact.py"
            stub.write_text(GET_STUB)
            objects = repo / "objects"
            objects.mkdir()

            def entry(name, data):
                digest = hashlib.sha256(data).hexdigest()
                (objects / digest).write_bytes(data)
                return {"name": name, "sha256": digest}

            measurements = [{"name": name, "value": value}
                            for name, value in sig_values("typical", 27.0, {"vpp": 9.5}).items()]
            corners = [{"corner_id": row.corner_id, "process": row.process, "temperature_c": row.temp_c,
                        "supply_v": row.supply, "status": row.status, "measurements": measurements}
                       for row in rows("sig_bl", values=lambda *_: {})]

            def report(job):
                return json.dumps({"status": "pass", "corners": corners,
                                   "environment": {"remote": {"job_id": job}}}).encode()

            prov = entry("run-provenance.json", json.dumps({**PROV, "inputs": RE.input_hashes(),
                                                           "decks": ["sig_bl"]}).encode())
            data = report("klt-sim-store")
            plain = entry("sig_bl/report.json", data)
            compressed = entry("sig_bl/report.json.gz", gzip.compress(data, mtime=0))
            backup = entry("sig_bl/report_backup.json", report("klt-sim-backup"))
            fetch = partial(ES.fetch_run, klt_cmd=[sys.executable, str(stub)], env={"STUB_OBJECT_DIR": str(objects)})
            cache = ES.scratch_dir(repo, M.EXPERIMENT, RECORD_ID) / "fetched"
            R.write_once(cache / "sig_bl" / "report.json", report("klt-sim-cache").decode())
            R.write_once(exp / "corners" / RECORD_ID / "sig_bl" / "report.json", report("klt-sim-local").decode())

            cases = (
                ("request only", [plain], 0),
                ("backup only", [backup], 1),
                ("request and backup", [plain, backup], 0),
                ("gzip and backup", [compressed, backup], 0),
            )
            with mock.patch.object(RE, "THIS_DIR", exp), mock.patch.object(ES, "manifest_path", return_value=manifest), \
                    mock.patch.object(ES, "fetch_run", wraps=fetch) as fetch_run:
                for i, (case, entries, expected) in enumerate(cases):
                    with self.subTest(case=case):
                        manifest.write_text(json.dumps({"entries": [prov, *entries]}))
                        new_id = f"20261206-00000{i}-1234567"
                        corrected = source.with_name(f"{new_id}.md")
                        fetch_run.reset_mock()
                        with mock.patch.object(R, "allocate_record_id", return_value=new_id), \
                                redirect_stdout(StringIO()), redirect_stderr(StringIO()) as err:
                            self.assertEqual(RE.main(["--correct", RECORD_ID]), expected, err.getvalue())
                        fetched = set().union(*(call.kwargs["names"] for call in fetch_run.call_args_list))
                        if expected:
                            self.assertEqual(fetched, {"run-provenance.json"})
                            self.assertIn("sig_bl: missing request report", err.getvalue())
                            self.assertFalse(corrected.exists())
                        else:
                            self.assertEqual(fetched, {"run-provenance.json", entries[0]["name"]})
                            text = corrected.read_text()
                            self.assertIn("klt-sim-store", text)
                            self.assertIn("225 simulated units", text)
                            for job in ("klt-sim-backup", "klt-sim-local", "klt-sim-cache"):
                                self.assertNotIn(job, text)
            self.assertEqual(source.read_text(), "first record")

    def test_each_draw_is_recoverable_at_each_vdd_in_a_single_pvt_row(self):
        units = rows("sig_pl")
        target = next(r for r in units if r.unit_key == ("ss", 125, 2.97, 9.5))
        target.values.update(zp2_vbl_smn=1.234, zp2_vbl_smx=2.345)
        lines = RENDER.corner_table(M.DeckResult("sig_pl", "pass", [], units), RENDER.OBS["vbl"])[0].splitlines()
        self.assertEqual(len(lines[2:]), 225)
        self.assertTrue(all(f"Formed, z = {RENDER.zs(z)}" in lines[0] for z in M.Z_SIGMAS))
        index = lines[0].split(" | ").index("Formed, z = +2")
        matched = [line for line in lines if line.startswith("| 9.5 | ss / 125 C |")]
        self.assertEqual(len(matched), 3)
        self.assertEqual(matched[0].split(" | ")[index], "1.234 .. 2.345")
        self.assertNotIn("1.234 .. 2.345", matched[1])

    def test_changed_input_refuses_render_and_resume_before_reusing_or_staging_decks(self):
        with tempfile.TemporaryDirectory() as tmp:
            exp = Path(tmp)
            root = exp / "corners" / RECORD_ID
            root.mkdir(parents=True)
            inputs = RE.input_hashes()
            inputs["design/netlists/program_leg.spice"] = "a" * 64
            (root / "run-provenance.json").write_text(json.dumps({**PROV, "inputs": inputs}))
            args = Namespace(resume=RECORD_ID, only=None)
            pdk = Namespace(variant_dir=exp / "gf180mcuD")
            with mock.patch.object(RE, "THIS_DIR", exp), mock.patch.dict(os.environ), \
                    mock.patch.object(RE, "stage") as stage, mock.patch.object(RE, "submit") as submit, \
                    redirect_stderr(StringIO()) as err:
                self.assertNotEqual(RE.render_only(RECORD_ID, None), 0)
                self.assertNotEqual(RE.run(pdk, args), 0)
            self.assertEqual(err.getvalue().count("input hashes differ for design/netlists/program_leg.spice"), 2)
            stage.assert_not_called()
            submit.assert_not_called()
            self.assertFalse((exp / "netlist-snapshots").exists())
            self.assertFalse((exp / "records").exists())

    def test_the_verdicts_are_typed_from_the_readings(self):
        text = "\n".join(RENDER.verdict_text(results()["sig_bl"], "bl"))
        for row in ("| V(RB_TOP) | below | 9.500 .. 9.850 | 9.439 .. 9.839 | -0.339 | unavailable | - | yes, 225 of 225 | none (settled ranges overlap) |",
                    "| V(BL) | below | 9.499 .. 9.850 | 6.292 .. 9.238 | 0.261 | 9.36875 | - | yes, 225 of 225 | 3 ns |",
                    "| V(VPP) - V(RB_TOP) | above | 0.0000 .. 0.0000 | 0.0115 .. 0.0607 | 0.0115 | 0.005740801 | - | yes, 225 of 225 | 5 ns |",
                    "| V(RB_TOP) - V(BL) | above | 0.0001 .. 0.0005 | 0.6000 .. 3.1500 | 0.5995 | 0.30025 | - | yes, 225 of 225 | 2 ns |",
                    "| leg current, VPP feed | above | 1.0e-12 .. 1.5e-11 | 7.7e-05 .. 4.1e-04 | 7.7e-05 | 3.831028e-05 | 5.1e+06x | yes, 225 of 225 | 4 ns |",
                    "| leg current, BL branch | above | 1.0e-12 .. 1.5e-11 | 7.7e-05 .. 4.0e-04 | 7.7e-05 | 3.827201e-05 | 5.1e+06x | yes, 225 of 225 | 4 ns |"):
            self.assertIn(row, text)
        self.assertIn("| V(RB_TOP) | 0.011 | 0.011 | 0.011 | 0.011 | 0.011 | -0.339 |", text)       # per pad voltage, then the ladder
        self.assertIn("| V(RB_TOP) | 4 ns at 9.494259 | 4 ns at 9.594259 | 4 ns at 9.644259 | 4 ns at 9.744259 | 4 ns at 9.844259 | none (settled ranges overlap) |", text)
        self.assertIn("| V(RB_TOP) | 9.500 | sf/125C, VDD 2.97 V, VPP 9.5 V | 9.839 | sf/-40C, VDD 2.97 V, VPP 9.85 V, z = +3 |", text)
        self.assertIn("**Reading.** 6 of the 6 observables separate at every corner and quantile by the deadline: V(RB_TOP), "
                      "V(BL), switch drop, ballast drop, leg current, VPP feed, leg current, BL branch. One common threshold "
                      "over the whole 9.5 .. 9.85 V pad ladder holds for 5 of them: V(BL), switch drop, ballast drop, leg "
                      "current, VPP feed, leg current, BL branch; it fails for V(RB_TOP), whose intact and formed ranges overlap "
                      "across pad voltages or corners even where a single pad voltage may separate on its own", text)
        self.assertIn("from 2 ns after `PROG_EN` at the soonest (ballast drop) and 5 ns at the latest (switch drop)", text)

    def test_none_separates_is_a_valid_result(self):
        res = M.DeckResult("sig_bl", "pass", [], overlapping_rows("sig_bl"))
        text = "\n".join(RENDER.verdict_text(res, "bl"))
        self.assertIn("| V(BL) | below | 9.499 .. 9.850 | 9.499 .. 9.850 | -0.350 | unavailable | - | no: 225 of 225 overlap | none (settled ranges overlap) |", text)
        self.assertIn("| leg current, VPP feed | above | 1.0e-12 .. 1.5e-11 | 1.0e-12 .. 1.5e-11 | -1.4e-11 | unavailable | 0.0667x | "
                      "no: 225 of 225 overlap | none (settled ranges overlap) |", text)
        self.assertIn("**Reading.** 0 of the 6 observables separate at every corner and quantile by the deadline: none. "
                      "V(RB_TOP), V(BL), switch drop, ballast drop, leg current, VPP feed, leg current, BL branch do not: "
                      "225 unit(s) overlap, the first typical/-40C, VDD 2.97 V, VPP 9.5 V; typical/-40C, VDD 2.97 V, VPP 9.6 V; "
                      "typical/-40C, VDD 2.97 V, VPP 9.65 V.", text)
        self.assertIn("\"None separates\" is this orientation's result.", text)
        self.assertIn("No fixed threshold is valid through the deadline over the whole ladder.", text)
        self.assertNotIn("One common threshold", text)
        record = RENDER.render(RECORD_ID, {"sig_bl": res}, {**PROV, "decks": ["sig_bl"]}, None)
        self.assertEqual(list(CMT.mismatches(record)), [])

    def test_a_missing_reading_is_no_verdict_never_a_pass(self):
        blank = rows("sig_bl")
        for r in blank:
            del r.values["zp3_ibl_sav"]
        res = M.DeckResult("sig_bl", "pass", [], blank)
        text = "\n".join(RENDER.verdict_text(res, "bl"))
        self.assertIn("| leg current, BL branch | above | 1.0e-12 .. 1.5e-11 | a reading is missing; no verdict | "
                      "a reading is missing; no verdict | a reading is missing; no verdict | - | a reading is missing; no verdict | "
                      "a reading is missing; no verdict |", text)
        self.assertIn("At least one reading a verdict needs is missing: no verdict is stated for this orientation.", text)
        self.assertNotIn("**Reading.**", text)
        hole = rows("sig_bl")
        del hole[0].values["in_vbl_p20"]
        text = "\n".join(RENDER.intact_table(M.DeckResult("sig_bl", "pass", [], hole)))
        self.assertIn("| V(BL) | 0.000 .. 0.000 | 0.000 .. 9.850 | 9.499 .. 9.850 | - | a reading is missing; no verdict | n/a | - |", text)

    def test_a_unit_that_carries_a_diagnostic_is_listed_in_the_record(self):
        res = results()
        worst = next(r for r in res["sig_pl"].rows if r.process == "ss" and r.temp_c == 125.0)
        worst.values["in_vbl_p50"], worst.flags = 1.0, ("warning:timestep_too_small",)
        record = RENDER.render(RECORD_ID, res, PROV, None)
        self.assertIn("**sig_pl**: pass, 225 simulated units, 225 with every reading, **1 unit(s) carry an engine diagnostic**: "
                      f"`{worst.corner_id}` (warning:timestep_too_small); fleet job `klt-sim-x`, runner klt `0.9.0`.",
                      record)
        self.assertIn("**2 deck(s), 450 simulated units, 1 carrying an engine diagnostic, each listed above.**", record)
        self.assertEqual(list(CMT.mismatches(record)), [])

    def test_missing_decks_read_not_run(self):
        record = RENDER.render(RECORD_ID, {}, PROV, None, complete=False)
        self.assertEqual(list(CMT.mismatches(record)), [])
        self.assertIn("**sig_bl**: not run in this record.", record)
        self.assertIn("it is not a complete run of `plan()`.", record)
        self.assertEqual(record.count("Not run in this record."), 10)
        self.assertIn("**0 deck(s), 0 simulated units, none carrying an engine diagnostic.**", record)
        one = RENDER.render(RECORD_ID, {"sig_bl": results()["sig_bl"]}, {**PROV, "decks": ["sig_bl"]}, None)
        self.assertEqual(list(CMT.mismatches(one)), [])
        pl = one[one.index("## 5. PL-driven"):]
        self.assertTrue(pl.startswith("## 5. PL-driven, bench swap (`sig_pl`): one table per observable\n\nNot run in this record."))
        self.assertNotIn("### PL-driven, bench swap: ", one)
        self.assertIn("## 4. BL-driven, as wired (`sig_bl`): one table per observable", one)
        self.assertEqual(one.count("### BL-driven, as wired: "), 6)

    def test_record_tables_are_well_formed_and_carry_the_record_fields(self):
        record = RENDER.render(RECORD_ID, results(), PROV, "a note")
        self.assertEqual(list(CMT.mismatches(record)), [])
        for field in ("- **Record ID**: `" + RECORD_ID + "`", "- **Claim**: issue #813", "- **Netlist provenance**",
                      "Working tree clean at run time, commit `abcdef0`.", "- **Statistical convention**: no Monte Carlo.",
                      "1.225 kohm, 2.466 kohm, 4.966 kohm, 10 kohm, 20.14 kohm, 40.55 kohm, 81.66 kohm",
                      "- **Corner matrix run**: `sig_bl`: 5 MOS sections x 3 temperatures x 3 VDD x 5 pad voltages",
                      "- **Note**: a note", "## Decks", "## 1. What is measured", "## 2. Verdicts",
                      "## 3. The intact cell through the edge (`in` copies)",
                      "## 4. BL-driven, as wired (`sig_bl`): one table per observable",
                      "## 5. PL-driven, bench swap (`sig_pl`): one table per observable",
                      "## 6. The separation against time", "## 7. The selected cell at the deadline",
                      "## Assumptions and limits", "- **Supersedes**: (none)", "klt-sim-x", "runner klt `0.9.0`",
                      "**sig_bl**: pass, 225 simulated units, 225 with every reading, none carrying an engine diagnostic;",
                      "**2 deck(s), 450 simulated units, none carrying an engine diagnostic.**",
                      "> **PROVENANCE BANNER -- READ FIRST.** Every voltage and current below is **conditional on the ASSUMED "
                      "breakdown statistics**",
                      "`sig_pl` is the PL-driven comparison and is labeled apart from it in every table below",
                      "`VDDH_I = VDD + VPP`, the `ride` drive that reaches the cell. `READ_EN` stays at 0 V for the whole run",
                      "A current is never a point reading", "nothing here selects a pad voltage, a sensed quantity or a "
                      "threshold, and nothing relaxes a limit",
                      f"`manifests/artifacts/breakdown-detect-{RECORD_ID}.manifest.json`"):
            self.assertIn(field, record)
        self.assertNotIn("n/a", record)
        self.assertNotIn("{dirty}", record)
        for draw in ("z = +0", "| +0 |", ", +0,"):         # the median draw reads 0, never +0
            self.assertNotIn(draw, record)
        self.assertEqual(record.count("### BL-driven, as wired: "), 6)      # one table per observable
        self.assertEqual(record.count("### PL-driven, bench swap: "), 6)
        bl = record[record.index("## 4. BL-driven"):record.index("## 5. PL-driven")]
        self.assertEqual(bl.count("| 9.5 | typical / -40 C |"), 18)  # 3 VDD values x 6 observables
        self.assertEqual(bl.count("\n| 9.85 | sf / 125 C |"), 18)
        self.assertIn("| V(BL) [V] | +3 | 8.858 .. 8.888 | 8.958 .. 8.988 | 9.008 .. 9.038 | 9.108 .. 9.138 | 9.208 .. 9.238 |", bl)
        self.assertIn("| leg current, BL branch [A] | -3 | 3.8e-04 .. 4.0e-04 | 3.8e-04 .. 4.0e-04 | 3.8e-04 .. 4.0e-04 | "
                      "3.8e-04 .. 4.0e-04 | 3.8e-04 .. 4.0e-04 |", bl)
        intact = record[record.index("## 3. The intact cell"):record.index("## 4. BL-driven")]
        self.assertIn("| V(BL) | 0.000 .. 0.000 | 0.000 .. 9.850 | 9.499 .. 9.850 | - | 3 .. 3 | 3 ns | typical/-40C, VDD 2.97 V, VPP 9.5 V |", intact)
        self.assertIn("| leg current, VPP feed | 0.0e+00 .. 0.0e+00 | 0.0e+00 .. 1.0e-03 | 1.0e-12 .. 1.5e-11 | 1.0e-06 .. 1.0e-06 | 4 .. 4 | 4 ns | typical/-40C, VDD 2.97 V, VPP 9.5 V |", intact)
        time = record[record.index("## 6. The separation against time"):record.index("## 7. The selected cell")]
        self.assertIn("| 0.5 | 2.134 | 2.370 | -0.1642 | 0.4239 | -9.9e-05 | -9.9e-05 |", time)
        self.assertIn("| 50 | -0.339 | 0.261 | 0.0115 | 0.5995 | 7.7e-05 | 7.7e-05 |", time)
        cell = record[record.index("## 7. The selected cell"):record.index("## Assumptions and limits")]
        self.assertIn("| 9.5 | intact | - | 0.000 .. 0.000 | 9.499 .. 9.500 |", cell)
        self.assertIn("| 9.5 | formed, z = 0 | 10000 | 1.500 .. 1.575 | 7.896 .. 7.970 |", cell)
        self.assertIn("| 9.5 | formed, z = +3 | 81662 | 0.600 .. 0.630 | 8.858 .. 8.888 |", cell)
        self.assertIn("V(PL_1) at the deadline [V]", cell)


if __name__ == "__main__":
    unittest.main()
