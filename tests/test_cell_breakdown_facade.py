"""Facade introspection tests for sim/cell-breakdown-model (issues #465, #688, #717).

The #464 split moved the library surface into model.py + render.py and left
run_experiment.py as the CLI facade re-exporting both through a module
``__getattr__``. These tests pin the names the facade must keep listed (the
pre-split single file exposed all of them), that module state the
library mutates in place still reads through to the owning module, and
(#688) that render.py re-exports render_conv.py's surface through the same
``__getattr__`` / ``__dir__`` pair rather than by hand, plus the parameters
#688 dropped. #717 adds the plumbing the cell-breakdown-model-family drivers
now share through this runner -- the fleet ``Execution:`` bullet and
10-column convergence table (render_conv.py), the per-bench stage / submit
pair and the one-corner local probe -- each unit-tested here at its own
boundary (K.run_klt for the probe). The ``dir()``/``__getattr__`` mechanism
is tested once in sim/harness/tests/test_modload.py and its binding to every
runner in tests/test_runner_facades.py. unittest; also runs under pytest. No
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
    return load_module(ROOT / "sim" / "cell-breakdown-model" / "run_experiment.py", "bdm_facade_run_experiment")


RE = _load()
markdown_cells = load_module(ROOT / "scripts" / "check_markdown_tables.py", "check_markdown_tables").cells
BY_N = {c.n: c for c in RE.CHAR.CANDIDATES}
PARAMS, _ERR = RE.CHECK.parse_params((RE.BD_DIR / "breakdown_params.spice").read_text())


class DirParity(unittest.TestCase):
    def test_dir_lists_reexported_library_names(self):
        d = dir(RE)
        self.assertIn("derive", d)             # model.py's, read by the CLI's smoke()
        self.assertIn("sensitivity_block", d)  # model.py's, called by the CLI
        self.assertIn("render_any", d)         # render.py's, called by the CLI
        self.assertIn("make_request", d)       # benches.py's, called by the CLI

    def test_own_facade_names_stay_listed(self):
        for n in ("main", "smoke", "run_klt", "KLT_CMD", "M", "BIAS", "DECKS", "RENDER",
                  "submit_bench", "stage_and_run_bench", "persist_report", "run_local_smoke"):
            self.assertIn(n, dir(RE), n)


class ReadThrough(unittest.TestCase):
    def test_read_bias_names_resolve_live(self):
        for name in ("ReadBias", "BIAS_SCENARIOS", "CHOSEN_C3_SCENARIO", "PFET06_RATING_V",
                     "JUNCTION_FWD_LIMIT_V", "CAP_RATING_C3_V", "bias_stats", "bias_voltages",
                     "render_bias_record"):
            with self.subTest(name=name):
                self.assertIn(name, dir(RE))
                with mock.patch.object(RE.BIAS, name, mock.sentinel.replacement):
                    self.assertIs(getattr(RE, name), mock.sentinel.replacement)

    def test_each_runner_uses_its_own_read_bias_study(self):
        with mock.patch.dict(sys.modules):
            second = _load()
        self.assertIsNot(RE.BIAS, second.BIAS)
        for runner in (RE, second):
            self.assertIs(runner.BIAS.M, runner.M)
            scenarios = inspect.signature(runner.body_bias).parameters["scenarios"].default
            self.assertIs(scenarios, runner.BIAS.BIAS_SCENARIOS)
            with mock.patch.object(runner.BIAS, "render_bias_record") as render:
                args = (None, None, "record", {runner.BIAS_BENCH: None}, {}, None, None)
                self.assertIs(runner.render_any(*args), render.return_value)
                render.assert_called_once_with(*args)

    def test_vbd_override_reads_through_facade(self):
        # `VBD_EBD_OVERRIDE` is armed in place in model.py (apply_vbd_case);
        # the facade must neither freeze it at load time nor hide it from dir().
        old = RE.M.VBD_EBD_OVERRIDE
        try:
            RE.M.VBD_EBD_OVERRIDE = 3.5
            self.assertIn("VBD_EBD_OVERRIDE", dir(RE))
            self.assertEqual(RE.VBD_EBD_OVERRIDE, 3.5)
        finally:
            RE.M.VBD_EBD_OVERRIDE = old
        self.assertEqual(RE.VBD_EBD_OVERRIDE, old)


class ConvRendererSurface(unittest.TestCase):
    """render.py re-exports render_conv.py's public surface through facade_hooks, not by
    hand (#688): every name stays listed and resolves on the renderer AND the runner,
    and none of them is bound eagerly in render.py's own namespace."""
    RENDER_CONV_NAMES = ("ORIGINAL_TRIGGER_RECORDS", "CELL_QUANTITIES", "conv_ok", "render_conv_record",
                         "render_conv_matrix", "render_control", "control_role", "render_attribution",
                         "render_opstart", "render_conv_trigger", "compare_decks", "render_conv_regression",
                         "render_device_limits", "render_prog_current",
                         # #717: shared with sim/program-bias-scheme's render_pl
                         "render_execution_line", "render_convergence_table")

    def test_render_conv_names_read_through_render_into_the_runner(self):
        # the renderer this runner holds (not sys.modules: later-collected test modules
        # re-register that name with their own copies)
        conv = RE.RENDER._CONV
        self.assertEqual(len(self.RENDER_CONV_NAMES), 16)
        for name in self.RENDER_CONV_NAMES:
            with self.subTest(name=name):
                self.assertNotIn(name, vars(RE.RENDER), f"{name} is eagerly re-bound in render.py")
                self.assertIn(name, dir(RE.RENDER))
                self.assertIn(name, dir(RE))
                self.assertIs(getattr(RE, name), getattr(conv, name))


class ExecutionLine(unittest.TestCase):
    """#717: the fleet ``Execution:`` bullet of a record, read off the first bench that
    carries a klt environment; nothing when no bench does."""

    ENV = {"engine_version": "46", "models_lib_sha256": "abc123",
           "remote": {"runner_klt_version": "0.9", "client_klt_version": "0.9", "runner_compatibility": "ok"}}

    def test_first_environment_bearing_bench_supplies_the_versions(self):
        bare = RE.BenchResult(bench="a", status="pass", remote={"job_id": "j1"})
        env = RE.BenchResult(bench="b", status="pass", remote={"job_id": "j1"}, klt_env=self.ENV)
        lines = []
        RE.render_execution_line(lines.append, {"a": bare, "b": env, "c": bare})
        self.assertEqual(lines, ["- **Execution**: engine ngspice 46 on the batch fleet (runner klt 0.9, "
                                 "submitting client 0.9, `runner_compatibility: ok`); models_lib sha256 `abc123`."])

    def test_no_environment_renders_nothing(self):
        lines = []
        RE.render_execution_line(lines.append, {"a": RE.BenchResult(bench="a", status="pass", remote=None)})
        self.assertEqual(lines, [])


class ConvergenceTable(unittest.TestCase):
    """#717: the per-bench convergence tally is one helper behind the renderer and the
    runner facades. Its header, separator, rows and ``ERROR:`` sub-row all carry ten cells
    -- program-bias-scheme's own copy of the table once rendered the sub-row with nine."""

    HEADER = ("    | Bench | Stimulus / variant | Attempted | Pass | Timeout | Timestep | Missing | "
              "Other | klt | Job |")
    SEPARATOR = "    |---|---|---|---|---|---|---|---|---|---|"
    ERROR_ROW = "    | | ERROR: 'boom' | | | | | | | | |"

    def test_error_sub_row_has_the_header_cell_count(self):
        res = RE.BenchResult(bench="trig1_st", status="submit-error", remote=None, error="boom")
        lines = []
        RE.render_convergence_table(lines.append, [("trig1_st", "trig1 / stock cell (no breakdown element)", res)])
        self.assertEqual(lines, [self.HEADER, self.SEPARATOR,
                                 "    | `trig1_st` | trig1 / stock cell (no breakdown element) | 0 | 0 | 0 | 0 | 0 | 0 "
                                 "| `submit-error` | `submit-error` |", self.ERROR_ROW, ""])
        self.assertEqual([len(markdown_cells(ln.strip())) for ln in (lines[0], lines[1], lines[3])], [10, 10, 10])

    def test_rows_tally_every_attempted_corner_and_take_the_description_header(self):
        res = RE.BenchResult(bench="plb_st", status="pass", remote={"job_id": "j1"})
        res.outcome["moscap_typical_27c_pl-8p00v"] = {"kind": "pass"}
        res.outcome["moscap_ff_125c_pl-8p00v"] = {"kind": "timestep"}
        lines = []
        RE.render_convergence_table(lines.append, [("plb_st", "PL-driven through ballast", res)],
                                    desc_header="Description")
        self.assertEqual(lines, [
            "    | Bench | Description | Attempted | Pass | Timeout | Timestep | Missing | Other | klt | Job |",
            self.SEPARATOR,
            "    | `plb_st` | PL-driven through ballast | 2 | 1 | 0 | 1 | 0 | 0 | `pass` | `j1` |", ""])
        self.assertEqual(len(markdown_cells(lines[2].strip())), 10)

    def test_no_rows_is_just_the_header(self):
        lines = []
        RE.render_convergence_table(lines.append, [])
        self.assertEqual(lines, [self.HEADER, self.SEPARATOR, ""])

    def test_conv_matrix_feeds_its_benches_to_the_shared_table(self):
        conv = RE.RENDER._CONV
        res = RE.BenchResult(bench=RE.CONTROL_BENCH, status="submit-error", remote=None, error="boom")
        with mock.patch.object(conv, "render_convergence_table",
                               wraps=conv.render_convergence_table) as table:
            lines = []
            conv.render_conv_matrix(lines.append, BY_N[1], PARAMS, {RE.CONTROL_BENCH: res})
        table.assert_called_once()
        self.assertEqual(table.call_args.args[1],
                         [(RE.CONTROL_BENCH, "control: #62 two-instance bench, unchanged", res)])
        self.assertEqual((lines[2], lines[3]), (self.HEADER, self.SEPARATOR))
        self.assertEqual(lines[5], self.ERROR_ROW)
        self.assertEqual(len(markdown_cells(lines[5].strip())), len(markdown_cells(lines[2].strip())))


class SharedStaging(unittest.TestCase):
    """#717: the per-bench stage / submit pair (stage_and_run_bench) and the one-corner local
    probe runner (run_local_smoke) that the four cell-breakdown-model-family drivers share.
    Both return K.run_klt's (report, diagnostic) pair untouched so the caller keeps what it
    prints and how it grades; a bench stages write-once, a probe stages plain."""

    def test_stage_and_run_bench_stages_once_and_returns_the_klt_pair(self):
        pair = ({"corners": []}, "klt stderr")
        req = {"netlist": "body.spice"}
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(RE, "run_klt", return_value=pair) as klt:
            bdir = Path(td) / "bench"          # the caller created and already wrote nothing else here
            self.assertIs(RE.stage_and_run_bench(bdir, "* body\n", req), pair)
            klt.assert_called_once_with(bdir / "request.json", bdir / ".work" / "klt", None)
            self.assertEqual((bdir / "body.spice").read_text(), "* body\n")
            self.assertEqual((bdir / "request.json").read_text(), json.dumps(req, indent=2) + "\n")
            self.assertEqual(sorted(p.relative_to(bdir).as_posix() for p in bdir.rglob("*")),
                             ["body.spice", "request.json"])
            # write-once: a second staging of the same bench refuses before submitting anything
            with self.assertRaises(FileExistsError):
                RE.stage_and_run_bench(bdir, "* body\n", req)
            klt.assert_called_once()

    def test_persist_report_writes_the_elided_report_and_the_full_digest_once(self):
        report = {"corners": [], "coverage": {"checked": ["a", "b"], "inapplicable": []}}
        with tempfile.TemporaryDirectory() as td:
            bdir = Path(td)
            RE.persist_report(bdir, report)
            text, full_sha = RE.R.klt_report_payload(report, indent=2)
            self.assertEqual((bdir / "report.json").read_text(), text)
            self.assertEqual((bdir / "report.json.sha256").read_text(), full_sha + "\n")
            with self.assertRaises(FileExistsError):
                RE.persist_report(bdir, report)

    def test_run_local_smoke_defaults_to_the_backoff_policy_under_the_active_klt_cmd(self):
        pair = ({"corners": [{"status": "pass"}]}, "klt stderr")
        req = {"netlist": "body.spice", "backend": "local", "corners": {"process": [{"name": "typical"}]}}
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(RE.K, "run_klt", return_value=pair) as klt:
            work = Path(td) / "smoke"
            work.mkdir()
            RE.KLT_CMD[:] = ["uvx", "--from", "klt==1", "klt"]   # what --klt made check_environment record
            try:
                self.assertIs(RE.run_local_smoke(work, "* body\n", req), pair)
                kwargs = klt.call_args.kwargs
            finally:
                RE.KLT_CMD[:] = ["klt"]
            klt.assert_called_once()
            self.assertEqual(klt.call_args.args, (work / "request.json", work / "klt", "local"))
            self.assertIs(kwargs["klt_cmd"], RE.KLT_CMD)        # the live list, never a copy
            self.assertIs(kwargs["retry"], RE.K.BACKOFF)
            self.assertEqual((work / "body.spice").read_text(), "* body\n")
            self.assertEqual((work / "request.json").read_text(), json.dumps(req, indent=2))
            self.assertEqual(sorted(p.name for p in work.iterdir()), ["body.spice", "request.json"])

    def test_run_local_smoke_takes_the_callers_retry_policy_and_outdir(self):
        # sim/hv-pad-protection's probe: one submission (K.NO_RETRY) into `out`
        pair = ({"corners": []}, "")
        with tempfile.TemporaryDirectory() as td, \
             mock.patch.object(RE.K, "run_klt", return_value=pair) as klt:
            work = Path(td) / "smoke"
            work.mkdir()
            self.assertIs(RE.run_local_smoke(work, "* b\n", {"netlist": "body.spice"},
                                             retry=RE.K.NO_RETRY, outdir="out"), pair)
            klt.assert_called_once_with(work / "request.json", work / "out", "local",
                                        klt_cmd=RE.KLT_CMD, retry=RE.K.NO_RETRY)


class SmokeProbe(unittest.TestCase):
    """#717: --smoke stages and runs its one corner through run_local_smoke. KLT is mocked at
    K.run_klt: the fleet-refusal BACKOFF policy on the local backend under the active KLT_CMD
    (the --klt the preflight recorded), the deck and the one-corner request staged once under
    the work dir, and the full (report, diagnostic) pair handed back for the CLI to print its
    first-corner details and pick its exit code."""

    PASS = {"corners": [{"corner_id": "moscap_typical_27c_bl1p00v", "status": "pass",
                         "measurements": [{"name": "i_off_st_min_min", "value": -1.5e-12}],
                         "diagnostics": ["d1"]}]}

    @classmethod
    def setUpClass(cls):
        cls.pdk = RE.P.resolve_pdk()

    def _smoke(self, report, diag=""):
        """main(['--smoke', '1:access_op', '--klt', ...]) against a temporary experiment dir
        -> (rc, stdout after the preflight's PDK line, the K.run_klt mock, work dir, staged files)."""
        with tempfile.TemporaryDirectory() as td:
            old, RE.THIS_DIR = RE.THIS_DIR, Path(td)
            out = io.StringIO()
            try:
                with mock.patch.object(RE.P, "resolve_pdk", return_value=self.pdk), \
                     mock.patch.object(RE.shutil, "which", return_value="/bin/klt"), \
                     mock.patch.object(RE.K, "run_klt", return_value=(report, diag)) as klt, \
                     contextlib.redirect_stdout(out):
                    rc = RE.main(["--smoke", "1:access_op", "--klt", "uvx --from klt==1 klt"])
                cmd = list(klt.call_args.kwargs["klt_cmd"])
            finally:
                RE.THIS_DIR = old
                RE.KLT_CMD[:] = ["klt"]
            work, = (Path(td) / ".work").iterdir()
            staged = {p.name: p.read_text() for p in work.iterdir()}
            _pdk_line, printed = out.getvalue().split("\n", 1)
            return rc, printed, klt, cmd, work, staged

    def _assert_one_local_submission(self, klt, cmd, work):
        klt.assert_called_once()
        self.assertEqual(klt.call_args.args, (work / "request.json", work / "klt", "local"))
        self.assertEqual(cmd, ["uvx", "--from", "klt==1", "klt"])
        self.assertIs(klt.call_args.kwargs["retry"], RE.K.BACKOFF)

    def test_passing_corner_prints_its_details_and_returns_zero(self):
        rc, printed, klt, cmd, work, staged = self._smoke(self.PASS, "klt stderr")
        self.assertEqual(rc, 0)
        self._assert_one_local_submission(klt, cmd, work)
        self.assertEqual(sorted(staged), ["body.spice", "request.json"])
        self.assertIn("* gf180-antifuse sim/cell-breakdown-model -- Candidate 1 access bench (access_op)",
                      staged["body.spice"])
        req = json.loads(staged["request.json"])
        self.assertEqual((req["netlist"], req["backend"]), ("body.spice", "local"))
        self.assertEqual((len(req["corners"]["process"]), req["corners"]["temperature_c"],
                          req["corners"]["supply_v"]),
                         (1, [27.0], {"vbl": [round(RE.CHAR.V_READ_NOM, 6)]}))
        self.assertEqual(printed, f"smoke c1 access_op: moscap_typical_27c_bl1p00v status=pass 1/1 measurements; "
                                  f"work dir {work}\n   ioff_off_st_min_min = 1.5e-12\n   diag: d1\n")

    def test_non_passing_corner_prints_its_details_and_returns_one(self):
        report = {"corners": [{"corner_id": "cx", "status": "error",
                               "measurements": [{"name": "i_off_st_min_min", "value": None}], "diagnostics": []}]}
        rc, printed, klt, cmd, work, staged = self._smoke(report)
        self.assertEqual(rc, 1)
        self._assert_one_local_submission(klt, cmd, work)
        self.assertEqual(printed, f"smoke c1 access_op: cx status=error 0/1 measurements; work dir {work}\n"
                                  "   ioff_off_st_min_min = None\n")

    def test_missing_report_or_corners_key_takes_the_failure_path(self):
        for report, diag, line in ((None, "boom", "smoke access_op: klt failed: boom"),
                                   ({"error": "failed"}, "", "smoke access_op: klt failed: {'error': 'failed'}")):
            with self.subTest(report=report):
                rc, printed, klt, cmd, work, staged = self._smoke(report, diag)
                self.assertEqual(rc, 1)
                self._assert_one_local_submission(klt, cmd, work)
                self.assertEqual(printed, line + "\n")
                self.assertEqual(sorted(staged), ["body.spice", "request.json"])


class DroppedParameters(unittest.TestCase):
    """#688: the candidate and parameter objects the report decoders threaded through to
    corner_key (which read neither), geometry's candidate, and render_attribution's record id
    are gone; every caller reaches these through the facade."""

    def test_unused_parameters_are_gone(self):
        for fn, params in ((RE.corner_key, ("bench", "corner")),
                           (RE.collect, ("bench", "report", "err", "bench_dir")),
                           (RE.results_from_reports, ("rid", "benches", "base_dir")),
                           (RE.geometry, ("defaults", "sizing", "geom")),
                           (RE.render_attribution, ("a", "results"))):
            with self.subTest(fn=fn.__name__):
                self.assertEqual(tuple(inspect.signature(fn).parameters), params)


if __name__ == "__main__":
    unittest.main()
