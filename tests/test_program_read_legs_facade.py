"""Orchestration tests for sim/program-read-legs (issues #476, #678).

run_experiment.py is the CLI driver over model.py + render.py. These tests
cover the orchestration helpers the corner and Monte Carlo paths share (bench
selection, response classification, request snapshot normalisation) plus the
parameters #678 dropped. unittest; also runs under pytest. No simulator is
invoked.
"""
import inspect
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402


def _load():
    return load_module(ROOT / "sim" / "program-read-legs" / "run_experiment.py", "prl_facade_run_experiment")


RE = _load()

PREAMBLE_LIB = "sim/program-read-legs/models/preamble.lib"


class DroppedParameters(unittest.TestCase):
    def test_unused_parameters_are_gone(self):
        for fn, params in ((RE.M.B.common_sources, ()),
                           (RE.RENDER.render_mc_margin, ("per_point",)),
                           (RE.RENDER.render_record, ("record_id", "pdk", "dirty", "sections", "unevidenced", "failures"))):
            with self.subTest(fn=fn.__name__):
                self.assertEqual(tuple(inspect.signature(fn).parameters), params)


class SharedHelpers(unittest.TestCase):
    def test_select_benches_accepts_known_names(self):
        defs = {"offset": None, "margin1": None}
        self.assertEqual(RE._select_benches(SimpleNamespace(benches=" offset, margin1 ,,"), defs, "MC benches"),
                         ["offset", "margin1"])

    def test_select_benches_reports_unknown_names(self):
        err = io.StringIO()
        with redirect_stderr(err):
            out = RE._select_benches(SimpleNamespace(benches="margin1,nope"), {"offset": None, "margin1": None},
                                     "MC benches")
        self.assertIsNone(out)
        self.assertEqual(err.getvalue(), "ERROR: unknown MC benches ['nope']; known: ['margin1', 'offset']\n")

    def test_classify_response_pass(self):
        self.assertEqual(RE._classify_response({"corners": [], "passed": True}, "", "corner"), (None, True))

    def test_classify_response_no_report(self):
        self.assertEqual(RE._classify_response(None, "", "corner"), ("no response", False))
        self.assertEqual(RE._classify_response({"error": "x"}, "  boom \n", "corner"), ("boom", False))
        self.assertEqual(RE._classify_response(None, "x" * 1600, "corner"), ("x" * 1500, False))

    def test_classify_response_nothing_resolved_keeps_the_fleet_fields(self):
        unresolved = {"corners": [], "passed": False, "diagnostic_counts": {"by_code": {"no_convergence": 3}},
                      "environment": {"remote": {"job_id": "klt-sim-1", "runner_compatibility": "match",
                                                 "runner_klt_version": "0.7.0", "client_klt_version": "0.7.0"}}}
        msg, reported = RE._classify_response(unresolved, "", "corner")
        self.assertTrue(reported)
        self.assertEqual(msg, "no corner resolved; diagnostics={'no_convergence': 3}; job=klt-sim-1 "
                              "runner_compat=match runner_klt=0.7.0 client_klt=0.7.0")
        self.assertIn("no sample resolved", RE._classify_response(unresolved, "", "sample")[0])

    def test_normalised_request_rewrites_only_the_preamble_path(self):
        req = {"netlist": "m.sp", "corners": {"process": [
            {"name": "typical", "sections": [{"lib": "/host/.work/preamble.lib", "section": "design"}, "typical"]},
            {"name": "ff", "sections": [{"lib": "/host/.work/preamble.lib", "section": "design_mm"},
                                        {"lib": "libs.tech/ngspice/x.ngspice", "section": "ff"}]}]}}
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "m.typ.mc.request.json"
            p.write_text(json.dumps(req))
            text = RE._normalised_request(p)
        out = json.loads(text)
        self.assertEqual(text, json.dumps(out, indent=1) + "\n")
        self.assertEqual(out["netlist"], "m.sp")
        procs = out["corners"]["process"]
        self.assertEqual([s["lib"] for s in procs[0]["sections"] if isinstance(s, dict)], [PREAMBLE_LIB])
        self.assertEqual(procs[0]["sections"][0]["section"], "design")
        self.assertEqual(procs[0]["sections"][1], "typical")
        self.assertEqual([s["lib"] if isinstance(s, dict) else s for s in procs[1]["sections"]],
                         [PREAMBLE_LIB, "libs.tech/ngspice/x.ngspice"])

    def test_margin_benches_are_defined_once_for_both_paths(self):
        mc, corner = RE.M.mc_bench_defs(), RE.M.bench_defs()
        self.assertEqual(list(mc), ["offset", "margin1", "margin2", "margin3", "margin3_lowiref"])
        self.assertEqual(list(corner), ["exclusion", "ballast", "margin1", "margin2", "margin3", "margin3_lowiref"])
        for name in ("margin1", "margin2", "margin3", "margin3_lowiref"):
            self.assertEqual(mc[name], corner[name], name)
        self.assertEqual([mc[n][2] for n in ("margin1", "margin2", "margin3", "margin3_lowiref")],
                         [False, True, False, False])
        self.assertEqual([mc[n][3] for n in ("margin1", "margin2", "margin3", "margin3_lowiref")], [1, 2, 3, 3])


if __name__ == "__main__":
    unittest.main()
