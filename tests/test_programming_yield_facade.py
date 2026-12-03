"""Facade introspection tests for sim/programming-yield (issues #476, #717).

The #466 split moved the library surface into model.py + render.py and left
run_experiment.py as the CLI facade re-exporting both through a module
``__getattr__``. These tests pin the names the facade must keep listed (the
pre-split single file exposed all of them), that the ``PARAMS`` dict
main() updates in place still reads through to model.py, and that the
cell-breakdown-model aliases (``BM``, ``CHAR``, ``CHECK``, ``BD_DIR``) resolve
live rather than from eager copies taken at load time. #717 adds the --smoke
entry point, which stages and runs its one sample through cell-breakdown-model's
``run_local_smoke`` (KLT mocked at K.run_klt). The ``dir()`` / ``__getattr__``
mechanism is tested once in sim/harness/tests/test_modload.py and its binding
to every runner in tests/test_runner_facades.py. unittest; also runs under
pytest. No simulator is invoked.
"""
import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402


def _load():
    return load_module(ROOT / "sim" / "programming-yield" / "run_experiment.py", "py_facade_run_experiment")


RE = _load()
BY_N = {c.n: c for c in RE.CHAR.CANDIDATES}


class DirParity(unittest.TestCase):
    def test_dir_lists_reexported_library_names(self):
        d = dir(RE)
        self.assertIn("wilson", d)          # model.py's binomial interval helper
        self.assertIn("load_run", d)        # model.py's, called by the CLI's render_only()
        self.assertIn("render_record", d)   # render.py's, called by the CLI

    def test_own_facade_names_stay_listed(self):
        for n in ("main", "smoke", "render_only", "run_group", "snapshot",
                  "KLT_CMD", "M", "RENDER", "BM", "CHAR", "CHECK", "BD_DIR"):
            self.assertIn(n, dir(RE), n)

    def test_sibling_aliases_resolve_live_through_getattr(self):
        for n in ("BM", "CHAR", "CHECK", "BD_DIR"):
            self.assertNotIn(n, vars(RE), f"{n} must not be an eager copy in the runner namespace")
            self.assertIs(getattr(RE, n), getattr(RE.M, n), n)
        self.assertIs(RE.KLT_CMD, RE.M.BM.KLT_CMD,
                      "--klt reaches run_klt through this one shared, in-place-rewritten list")


class ReadThrough(unittest.TestCase):
    def test_params_update_reads_through_facade(self):
        # main() updates model.py's PARAMS dict in place; the facade must
        # keep resolving PARAMS through __getattr__ to that same dict, not
        # freeze a copy at load time.
        RE.M.PARAMS["_facade_probe"] = 1.25
        try:
            self.assertIn("PARAMS", dir(RE))
            self.assertIs(RE.PARAMS, RE.M.PARAMS)
            self.assertEqual(RE.PARAMS["_facade_probe"], 1.25)
        finally:
            del RE.M.PARAMS["_facade_probe"]
        self.assertNotIn("_facade_probe", RE.PARAMS)


class SmokeProbe(unittest.TestCase):
    """#717: --smoke stages and runs its one sample through cell-breakdown-model's
    run_local_smoke. KLT is mocked at K.run_klt: the fleet-refusal BACKOFF policy on the
    local backend under the active KLT_CMD (the --klt the shared preflight recorded), the
    deck and the one-sample request staged once under the work dir, and the full (report,
    diagnostic) pair handed back for the CLI to print its measurements and pick its exit."""

    PASS = {"corners": [{"corner_id": "moscap_typical_27c_pl-8p00v", "status": "pass",
                         "measurements": [{"name": "ST_END", "value": 1.0}]}]}

    @classmethod
    def setUpClass(cls):
        cls.pdk = RE.BM.P.resolve_pdk()

    def _smoke(self, report, diag=""):
        with tempfile.TemporaryDirectory() as td:
            old, RE.THIS_DIR = RE.THIS_DIR, Path(td)
            out = io.StringIO()
            try:
                with mock.patch.object(RE.BM.P, "resolve_pdk", return_value=self.pdk), \
                     mock.patch.object(RE.BM.shutil, "which", return_value="/bin/klt"), \
                     mock.patch.object(RE.BM.K, "run_klt", return_value=(report, diag)) as klt, \
                     contextlib.redirect_stdout(out):
                    rc = RE.main(["--smoke", "1", "--klt", "uvx --from klt==1 klt"])
                cmd = list(klt.call_args.kwargs["klt_cmd"])
            finally:
                RE.THIS_DIR = old
                RE.KLT_CMD[:] = ["klt"]
            work, = (Path(td) / ".work").iterdir()
            staged = {p.name: p.read_text() for p in work.iterdir()}
            _pdk_line, printed = out.getvalue().split("\n", 1)
            return rc, printed, klt, cmd, work, staged

    def _assert_one_local_submission(self, klt, cmd, work, staged):
        klt.assert_called_once()
        self.assertEqual(klt.call_args.args, (work / "request.json", work / "klt", "local"))
        self.assertEqual(cmd, ["uvx", "--from", "klt==1", "klt"])
        self.assertIs(klt.call_args.kwargs["retry"], RE.BM.K.BACKOFF)
        self.assertEqual(sorted(staged), ["body.spice", "request.json"])
        req = json.loads(staged["request.json"])
        self.assertEqual((req["netlist"], req["backend"]), ("body.spice", "local"))
        corners = req["corners"]
        self.assertEqual(([p["name"] for p in corners["process"]], corners["temperature_c"],
                          [len(v) for v in corners["supply_v"].values()]), (["moscap_typical"], [27.0], [1]))

    def test_passing_sample_prints_its_measurements_and_returns_zero(self):
        rc, printed, klt, cmd, work, staged = self._smoke(self.PASS, "klt stderr")
        self.assertEqual(rc, 0)
        self._assert_one_local_submission(klt, cmd, work, staged)
        self.assertIn("Candidate 1 programming-yield bench (tran), access min,", staged["body.spice"])
        head, measurements = printed.split("\n", 1)
        self.assertRegex(head, rf"^smoke c1: moscap_typical_27c_pl-8p00v status=pass [0-9.]+s wall; "
                                rf"work dir {re.escape(str(work))}$")
        self.assertEqual(measurements, "   ST_END = 1.0\n")

    def test_non_passing_sample_returns_one(self):
        report = {"corners": [{"corner_id": "cx", "status": "timeout",
                               "measurements": [{"name": "ST_END", "value": None}]}]}
        rc, printed, klt, cmd, work, staged = self._smoke(report)
        self.assertEqual(rc, 1)
        self._assert_one_local_submission(klt, cmd, work, staged)
        self.assertIn("status=timeout ", printed.split("\n", 1)[0] + " ")
        self.assertTrue(printed.endswith("   ST_END = None\n"))

    def test_missing_report_or_corners_key_takes_the_failure_path(self):
        for report, diag, line in ((None, "boom", "smoke: klt failed: boom"),
                                   ({"error": "failed"}, "", "smoke: klt failed: {'error': 'failed'}")):
            with self.subTest(report=report):
                rc, printed, klt, cmd, work, staged = self._smoke(report, diag)
                self.assertEqual(rc, 1)
                self._assert_one_local_submission(klt, cmd, work, staged)
                self.assertEqual(printed, line + "\n")


if __name__ == "__main__":
    unittest.main()
