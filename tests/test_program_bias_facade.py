"""Facade introspection tests for sim/program-bias-scheme (issues #503, #688).

The #503 split moved the library surface into model.py + render.py and left
run_experiment.py as the CLI facade re-exporting both through a module
``__getattr__`` / ``__dir__`` pair only: the CLI qualifies its own calls
``M.*`` / ``RENDER.*`` and re-binds nothing eagerly (#688, continuing #678).
These tests pin the names the facade must keep listed (the pre-split single
file exposed all of them), that the former eager re-bindings stay gone, that
the report decoding, deck helpers and CLI preflight this experiment shares
with sim/cell-breakdown-model are that module's (not parallel copies), the
parameters #688 dropped, and the per-level statistics both render.py and
compare_vbd.py format. They also pin that the cell-breakdown-model module
state render.py's common_header reads at call time still reads through to the
owning module. The ``dir()`` / ``__getattr__`` mechanism is tested once in
sim/harness/tests/test_modload.py and its binding to every runner in
tests/test_runner_facades.py. unittest; also runs under pytest. No
simulator is invoked.
"""
import contextlib
import inspect
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402


def _load():
    return load_module(ROOT / "sim" / "program-bias-scheme" / "run_experiment.py", "pbs_facade_run_experiment")


RE = _load()
BY_N = {c.n: c for c in RE.CHAR.CANDIDATES}
PARAMS, _ERR = RE.CB.CHECK.parse_params((RE.CB.BD_DIR / "breakdown_params.spice").read_text())

# The sibling names the CLI re-bound eagerly before #688, by the sibling that
# defines them: each must still resolve, now read through the facade.
EAGER_ALIASES = {
    "CB": "M", "CHAR": "M", "BENCHES": "M", "LEGACY_BENCHES": "M", "GWD_BENCHES": "M", "body_pl": "M",
    "make_request": "M", "collect": "M", "load_saved": "M", "render_retab": "RENDER", "render_pl": "RENDER",
}


class DirParity(unittest.TestCase):
    def test_dir_lists_reexported_library_names(self):
        d = dir(RE)
        self.assertIn("off_level", d)          # model.py's
        self.assertIn("EXISTING_PROGC", d)     # model.py's, read by compare_vbd.py
        self.assertIn("sci", d)                # render.py's number formatter
        self.assertIn("gwd_verdict", d)        # render.py's
        self.assertIn("level_stats", d)        # model.py's, formatted by render.py and compare_vbd.py

    def test_own_facade_names_stay_listed(self):
        for n in ("main", "smoke", "render_only", "M", "RENDER", "shutil", "THIS_DIR"):
            self.assertIn(n, dir(RE), n)


class NoEagerRebindings(unittest.TestCase):
    def test_sibling_surface_is_read_through_not_rebound(self):
        self.assertEqual(len(EAGER_ALIASES), 11)
        for name, src in EAGER_ALIASES.items():
            with self.subTest(name=name):
                self.assertNotIn(name, vars(RE), f"{name} is eagerly re-bound again")
                self.assertIn(name, dir(RE))
                self.assertIs(getattr(RE, name), getattr(getattr(RE, src), name))


class ReadThrough(unittest.TestCase):
    def test_vbd_override_reads_through_cb(self):
        # render.py's common_header reads CB.VBD_EBD_OVERRIDE at call time;
        # the override is armed in place on cell-breakdown-model's model.py
        # by apply_vbd_case, and the CB facade re-exports it dynamically.
        # The facade here must keep resolving CB to that one module object,
        # never a frozen copy of its attributes.
        owner = RE.CB.M
        old = owner.VBD_EBD_OVERRIDE
        try:
            owner.VBD_EBD_OVERRIDE = 3.5
            self.assertIs(RE.CB, RE.M.CB)
            self.assertEqual(RE.CB.VBD_EBD_OVERRIDE, 3.5)
        finally:
            owner.VBD_EBD_OVERRIDE = old
        self.assertEqual(RE.CB.VBD_EBD_OVERRIDE, old)


class SharedWithCellBreakdownModel(unittest.TestCase):
    """What #688 stopped duplicating: these are cell-breakdown-model's objects, bound
    once, so a change to report decoding or the one-cell probe deck reaches both."""

    def test_report_decoding_is_cell_breakdown_models(self):
        self.assertIs(RE.collect, RE.CB.collect)
        self.assertIs(RE.collect, RE.CB.M.collect)
        self.assertNotIn("fill", vars(RE.M))

    def test_deck_helpers_are_cell_breakdown_models(self):
        self.assertIs(RE.CB.geometry, RE.CB.DECKS.geometry)
        self.assertIs(RE.CB.single_cell_probes, RE.CB.DECKS.single_cell_probes)

    def test_check_environment_sets_klt_cmd_and_returns_the_parsed_params(self):
        try:
            with mock.patch.object(RE.CB.P, "resolve_pdk", return_value="pdk"), \
                 mock.patch.object(RE.CB.shutil, "which", return_value="/bin/klt"), \
                 contextlib.redirect_stdout(io.StringIO()):
                pdk, params, rc = RE.CB.check_environment("uvx --from klt==1 klt", None)
            self.assertEqual((pdk, rc), ("pdk", 0))
            self.assertEqual(RE.CB.KLT_CMD, ["uvx", "--from", "klt==1", "klt"])
            self.assertEqual(params["bd_ebd"]["value"], 1.0e9)
        finally:
            RE.CB.KLT_CMD[:] = ["klt"]

    def test_check_environment_reports_each_missing_prerequisite(self):
        err = io.StringIO()
        with mock.patch.object(RE.CB.P, "resolve_pdk", side_effect=RE.CB.P.PDKNotFoundError("no pdk")), \
             contextlib.redirect_stderr(err):
            self.assertEqual(RE.CB.check_environment("klt", None), (None, {}, 3))
        self.assertIn("ERROR: no pdk", err.getvalue())
        err = io.StringIO()
        with mock.patch.object(RE.CB.P, "resolve_pdk", return_value=None), \
             mock.patch.object(RE.CB.shutil, "which", return_value=None), contextlib.redirect_stderr(err):
            self.assertEqual(RE.CB.check_environment("nope", None), (None, {}, 3))
        self.assertIn("ERROR: nope not on PATH", err.getvalue())

    def test_submit_bench_stages_persists_and_collects(self):
        log = Path(tempfile.mkdtemp()) / "x.log"
        log.write_text("ngspice-46 done\n")
        cid = "moscap_typical_27c_pl-8p00v"
        report = {"status": "pass", "environment": {"remote": {"job_id": "j1"}},
                  "corners": [{"process": "moscap_typical", "temperature_c": 27.0, "supply_v": {"vamp": -8.0},
                               "status": "pass", "measurements": [{"name": "MX_WC", "value": 1.5}],
                               "diagnostics": [], "artifacts": {"log": str(log)}}]}
        text, full_sha = RE.R.klt_report_payload(report, indent=2)
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(RE.CB, "run_klt", return_value=(report, "")), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            res = RE.CB.submit_bench("plb_b1m", Path(td), "* body\n", {"netlist": "body.spice"})
            self.assertEqual((Path(td) / "body.spice").read_text(), "* body\n")
            self.assertEqual(json.loads((Path(td) / "request.json").read_text()), {"netlist": "body.spice"})
            self.assertEqual((Path(td) / "report.json").read_text(), text)
            self.assertEqual((Path(td) / "report.json.sha256").read_text(), full_sha + "\n")
            self.assertEqual((Path(td) / f"{cid}.log").read_text(), "ngspice-46 done\n")
            self.assertFalse((Path(td) / "submit-error.txt").exists())
        self.assertEqual((res.status, res.remote, res.values[cid], res.outcome[cid]["kind"]),
                         ("pass", {"job_id": "j1"}, {"mx_wc": 1.5}, "pass"))
        self.assertEqual(out.getvalue(), f"   plb_b1m: pass (1 corners, 0s, job j1)\n")

    def test_submit_bench_persists_a_submit_error(self):
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(RE.CB, "run_klt", return_value=(None, "boom")), \
             contextlib.redirect_stdout(io.StringIO()) as out:
            res = RE.CB.submit_bench("plb_b1m", Path(td), "* body\n", {"netlist": "body.spice"})
            self.assertEqual((Path(td) / "submit-error.txt").read_text(), "boom\n")
            self.assertFalse((Path(td) / "report.json").exists())
        self.assertEqual((res.status, res.error), ("submit-error", "boom"))
        self.assertEqual(out.getvalue(), "   plb_b1m: submit-error (0 corners, 0s, job None) ERROR boom\n")


class DroppedParameters(unittest.TestCase):
    def test_unused_parameters_are_gone(self):
        for fn, params in ((RE.load_saved, ("rid", "base_dir")),
                           (RE.make_request, ("cand", "pdk", "ms", "params")),
                           (RE.render_retab, ("cand", "rid", "params", "note", "src"))):
            with self.subTest(fn=fn.__name__):
                self.assertEqual(tuple(inspect.signature(fn).parameters), params)

    def test_compare_vbd_has_no_parallel_level_statistics(self):
        with mock.patch.dict(sys.modules):
            cmp = load_module(ROOT / "sim" / "program-bias-scheme" / "compare_vbd.py", "pbs_facade_compare_vbd")
        self.assertFalse(hasattr(cmp, "level_stats"))
        self.assertNotIn("level_stats", vars(RE.RENDER))
        self.assertIs(RE.LEVELS, RE.M.LEVELS)


class LevelStats(unittest.TestCase):
    """The one per-level calculation render.py's level_summary / gwd_verdict and
    compare_vbd.py's tables format: per level, never merged across levels, a
    non-converged corner in the denominator and never in rating."""

    @staticmethod
    def _result():
        res = RE.CB.BenchResult(bench="plb_b1m", status="pass", remote=None)
        full = {f"{s}_{k}": v for k in RE.ACCESS_PAIRS for s, v in (("mx", 2.0), ("mn", -1.0))}
        res.values["moscap_typical_27c_pl-8p00v"] = {"st": 1.0, "mx_wc": 5.0, "mn_wc": -1.0, "mx_gb": 7.0, "mn_gb": 0.0}
        res.values["moscap_ff_125c_pl-8p00v"] = {"st": 0.0, **full}
        res.values["moscap_ss_-40c_pl-8p00v"] = {"st": None}
        res.values["moscap_typical_27c_pl-3p30v"] = dict(full)
        for cid in res.values:
            res.outcome[cid] = {"kind": "pass"}
        res.outcome["moscap_ss_-40c_pl-8p00v"] = {"kind": "timestep"}
        return res

    def test_per_level_counts_extremes_and_in_rating_corners(self):
        st = RE.level_stats(BY_N[1], PARAMS, self._result(), "trigc", 6.0)
        self.assertEqual(list(st), ["rated", "0.9x", "0.95x", "1x", "1.1x"])
        self.assertEqual(st["1x"], {"att": 3, "ok": 2, "prog": 1, "in_rating": 1, "vlevel": 8.0,
                                    "mx": {"wc": 5.0, "wb": 2.0, "bc": 2.0, "cj": 2.0, "bj": 2.0, "gb": 7.0},
                                    "over": ["gb"]})
        self.assertEqual(st["rated"]["att"], 1)
        self.assertIsNone(st["rated"]["prog"])            # no converged corner carries a state
        self.assertEqual(st["rated"]["in_rating"], 1)
        self.assertEqual(st["rated"]["over"], [])

    def test_an_empty_level_is_not_a_number(self):
        st = RE.level_stats(BY_N[1], PARAMS, self._result(), "trigc", 6.0)
        self.assertEqual(st["0.9x"], {"att": 0, "ok": 0, "prog": None, "in_rating": 0, "vlevel": None,
                                      "mx": {k: None for k in RE.ACCESS_PAIRS}, "over": []})


if __name__ == "__main__":
    unittest.main()
