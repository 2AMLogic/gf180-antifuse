"""Smoke-probe tests for sim/programming-yield (issues #476, #717).

run_experiment.py is the CLI driver over model.py + render.py. #717 adds the
--smoke entry point, which stages and runs its one sample through
cell-breakdown-model's ``run_local_smoke`` (KLT mocked at K.run_klt).
unittest; also runs under pytest. No simulator is invoked.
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
BY_N = {c.n: c for c in RE.M.CHAR.CANDIDATES}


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
        cls.pdk = RE.M.BM.P.resolve_pdk()

    def _smoke(self, report, diag=""):
        with tempfile.TemporaryDirectory() as td:
            old, RE.THIS_DIR = RE.THIS_DIR, Path(td)
            out = io.StringIO()
            try:
                with mock.patch.object(RE.M.BM.P, "resolve_pdk", return_value=self.pdk), \
                     mock.patch.object(RE.M.BM.shutil, "which", return_value="/bin/klt"), \
                     mock.patch.object(RE.M.BM.K, "run_klt", return_value=(report, diag)) as klt, \
                     contextlib.redirect_stdout(out):
                    rc = RE.main(["--smoke", "1", "--klt", "uvx --from klt==1 klt"])
                cmd = list(klt.call_args.kwargs["klt_cmd"])
            finally:
                RE.THIS_DIR = old
                RE.M.BM.KLT_CMD[:] = ["klt"]
            work, = (Path(td) / ".work").iterdir()
            staged = {p.name: p.read_text() for p in work.iterdir()}
            _pdk_line, printed = out.getvalue().split("\n", 1)
            return rc, printed, klt, cmd, work, staged

    def _assert_one_local_submission(self, klt, cmd, work, staged):
        klt.assert_called_once()
        self.assertEqual(klt.call_args.args, (work / "request.json", work / "klt", "local"))
        self.assertEqual(cmd, ["uvx", "--from", "klt==1", "klt"])
        self.assertIs(klt.call_args.kwargs["retry"], RE.M.BM.K.BACKOFF)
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
