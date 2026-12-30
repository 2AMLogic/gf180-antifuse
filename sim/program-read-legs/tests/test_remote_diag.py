"""Offline tests for the job identity program-read-legs reports when a klt
request resolves nothing (no simulator, no klt, no PDK): the failure message
and the Monte Carlo `remotes` map must name the real job ids and klt versions
from either `environment.remote` shape -- klt 0.9's `fleet[]` or klt 0.7's
single job at the top level -- and `None` only when there is no job record.
Run:

    python3 -m unittest discover -s sim/program-read-legs/tests
"""

import argparse
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import run_experiment as RE  # noqa: E402

REPO = HERE.parents[2]
# Real `environment.remote` blocks of both shapes: the committed klt 0.9 failure
# report (fleet: four unlaunched shards as None + one failed job) and the
# committed klt 0.7 report (one job at the top level).
REPORT_09 = (REPO / "sim" / "demo-legs-post-layout" / "corners" / "20261130-221823-69d10df"
             / "prog_a11_vdd.b1m" / "report.json")
REPORT_07 = HERE.parent / "corners" / "20261016-010943-88897b2" / "margin1.typ.report.json"
# The fleet of records/20261129-212237-1f18403.md, in fleet order.
FLEET_09_IDS = ["klt-sim-0acbdb8fb13e", "klt-sim-5cdbdc8995e6", "klt-sim-553d164b37de",
                "klt-sim-e64de132b1f7", "klt-sim-299e7da59508"]
FLEET_09_JOINED = ("klt-sim-0acbdb8fb13e,klt-sim-299e7da59508,klt-sim-553d164b37de,"
                   "klt-sim-5cdbdc8995e6,klt-sim-e64de132b1f7")
CODES = {"batch_job_timeout": 45}


def remote_block(path: Path) -> dict:
    return json.loads(path.read_text())["environment"]["remote"]


def fleet_09(ids=FLEET_09_IDS, runner_versions=("0.9.0",)) -> dict:
    """A klt 0.9 `remote` block with every shard launched; runner versions cycle
    through `runner_versions` across the fleet."""
    jobs = [{"job_id": i, "runner_klt_version": runner_versions[n % len(runner_versions)],
             "client_klt_version": "0.9.3.dev6072+g02dcf6424599", "runner_compatibility": "match"}
            for n, i in enumerate(ids)]
    return {"fleet": jobs, "job_ids": list(ids), "runner_compatibility": "match"}


def report(remote, passed=False) -> dict:
    """A klt report with a real-shaped `remote` under a stub top level: nothing
    resolved (``passed=False``), or one unit resolved."""
    return {"status": "pass" if passed else "error", "corners": [], "corner_count": 0,
            "passed": passed, "errored": 0, "diagnostic_counts": {"by_code": CODES},
            "environment": {"remote": remote}}


class RemoteDiag(unittest.TestCase):
    """The helpers behind the failure message and the MC `remotes` map."""

    def test_fleet_09_names_every_job(self):
        self.assertEqual(RE.remote_diag(fleet_09()),
                         f"job={FLEET_09_JOINED} runner_compat=match runner_klt=0.9.0 "
                         "client_klt=0.9.3.dev6072+g02dcf6424599")

    def test_real_09_failure_report(self):
        self.assertEqual(RE.remote_diag(remote_block(REPORT_09)),
                         "job=klt-sim-25aa612ecc7f runner_compat=match runner_klt=0.9.0 "
                         "client_klt=0.9.3.dev6161+g1694822dfcd9")

    def test_real_07_report(self):
        self.assertEqual(RE.remote_diag(remote_block(REPORT_07)),
                         "job=klt-sim-09cbcd8c6b33 runner_compat=match runner_klt=0.7.0 "
                         "client_klt=0.7.1.dev593+g644d1aca1766")

    def test_mixed_runner_versions_stay_visible(self):
        self.assertEqual(RE.remote_diag(fleet_09(runner_versions=("0.9.1", "0.9.0"))),
                         f"job={FLEET_09_JOINED} runner_compat=match runner_klt=0.9.0,0.9.1 "
                         "client_klt=0.9.3.dev6072+g02dcf6424599")

    def test_values_are_distinct_and_sorted(self):
        fleet = fleet_09(ids=["klt-sim-b", "klt-sim-a", "klt-sim-b"])
        self.assertEqual(RE.remote_values(fleet, "job_id"), ["klt-sim-a", "klt-sim-b"])
        self.assertEqual(RE.remote_values(fleet, "runner_klt_version"), ["0.9.0"])

    def test_none_only_without_a_job_record(self):
        for remote in (None, {}, {"fleet": []}, {"fleet": [None, None]}):
            with self.subTest(remote=remote):
                self.assertEqual(RE.remote_diag(remote),
                                 "job=None runner_compat=None runner_klt=None client_klt=None")
                self.assertIsNone(RE.remote_ids(remote))

    def test_remote_ids_joins_the_fleet(self):
        self.assertEqual(RE.remote_ids(fleet_09()), FLEET_09_JOINED)
        self.assertEqual(RE.remote_ids(remote_block(REPORT_07)), "klt-sim-09cbcd8c6b33")


class DrivenRunner(unittest.TestCase):
    """The CLI's own failure path: ``main()`` / ``run_mc()`` with klt, the PDK
    lookup and the evidence store stubbed, and every scratch location (the
    driver's own ``THIS_DIR`` and ``WORK``) redirected to a temp dir."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name).resolve()
        (self.tmp / "models").mkdir()
        (self.tmp / ".work").mkdir()     # main() creates it before run_mc(); run_mc() is driven directly here
        shutil.copy(HERE.parent / "models" / "preamble.lib", self.tmp / "models" / "preamble.lib")
        self.err = io.StringIO()

    @contextlib.contextmanager
    def stubbed(self, report: dict):
        pdk = SimpleNamespace(variant="gf180mcuD", variant_dir=self.tmp / "pdk", revision="test")
        with mock.patch.object(RE, "run_klt", return_value=(report, "")), \
                mock.patch.object(RE.P, "resolve_pdk", return_value=pdk), \
                mock.patch.object(RE, "THIS_DIR", self.tmp), \
                mock.patch.object(RE, "WORK", self.tmp / ".work"), \
                mock.patch.dict(os.environ, {"KLT": sys.executable}), \
                mock.patch.object(RE.ES, "publish_for_runner", return_value=0):
            yield pdk

    @contextlib.contextmanager
    def quiet(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(self.err):
            yield

    def run_mc(self, pdk):
        args = argparse.Namespace(benches="offset", backend="batch", probe=False, mc_n=4)
        return RE.run_mc(args, pdk, self.tmp / "preamble.lib")

    def test_main_failure_message_names_the_fleet_jobs(self):
        with self.stubbed(report(fleet_09())), self.quiet():
            rc = RE.main(["--benches", "ballast"])
        self.assertEqual(rc, 1)
        self.assertIn(f"   FAILED: no corner resolved; diagnostics={CODES}; "
                      f"job={FLEET_09_JOINED} runner_compat=match runner_klt=0.9.0 "
                      "client_klt=0.9.3.dev6072+g02dcf6424599\n", self.err.getvalue())
        self.assertNotIn("None", self.err.getvalue())

    def test_main_failure_message_on_the_real_09_failure_report(self):
        with self.stubbed(report(remote_block(REPORT_09))), self.quiet():
            rc = RE.main(["--benches", "ballast"])
        self.assertEqual(rc, 1)
        self.assertIn(f"   FAILED: no corner resolved; diagnostics={CODES}; "
                      "job=klt-sim-25aa612ecc7f runner_compat=match runner_klt=0.9.0 "
                      "client_klt=0.9.3.dev6161+g1694822dfcd9\n", self.err.getvalue())
        self.assertNotIn("None", self.err.getvalue())

    def test_main_failure_message_on_the_real_07_report(self):
        with self.stubbed(report(remote_block(REPORT_07))), self.quiet():
            rc = RE.main(["--benches", "ballast"])
        self.assertEqual(rc, 1)
        self.assertIn(f"   FAILED: no corner resolved; diagnostics={CODES}; "
                      "job=klt-sim-09cbcd8c6b33 runner_compat=match runner_klt=0.7.0 "
                      "client_klt=0.7.1.dev593+g644d1aca1766\n", self.err.getvalue())

    def test_main_failure_message_without_a_remote_block(self):
        with self.stubbed({"corners": [], "passed": False}), self.quiet():
            rc = RE.main(["--benches", "ballast"])
        self.assertEqual(rc, 1)
        self.assertIn("   FAILED: no corner resolved; diagnostics={}; "
                      "job=None runner_compat=None runner_klt=None client_klt=None\n", self.err.getvalue())

    def test_mc_failure_message_names_the_fleet_jobs(self):
        with self.stubbed(report(fleet_09())) as pdk, self.quiet():
            rc = self.run_mc(pdk)
        self.assertEqual(rc, 1)
        for pt in RE.M.MC_POINTS:
            self.assertIn(f"   FAILED ('offset', '{pt[0]}'): no sample resolved; diagnostics={CODES}; "
                          f"job={FLEET_09_JOINED} runner_compat=match runner_klt=0.9.0 "
                          "client_klt=0.9.3.dev6072+g02dcf6424599\n", self.err.getvalue())
        self.assertNotIn("None", self.err.getvalue())

    def fleet_ids_line(self) -> str:
        """The record's fleet-job-ids line (keys in the record's sorted order)."""
        rec = next((self.tmp / "records").glob("*.md")).read_text()
        return next(l for l in rec.splitlines() if "Fleet job ids" in l)

    def test_mc_remotes_map_lists_every_fleet_job(self):
        with self.stubbed(report(fleet_09(), passed=1)) as pdk, self.quiet():
            self.run_mc(pdk)
        self.assertEqual(self.fleet_ids_line(),
                         "- **Fleet job ids** (`job_id` of each `environment.remote` job record, per request): "
                         + ", ".join(f"`offset/{pt}` {FLEET_09_JOINED}" for pt in sorted(p[0] for p in RE.M.MC_POINTS)))

    def test_mc_remotes_map_on_the_real_07_report(self):
        with self.stubbed(report(remote_block(REPORT_07), passed=1)) as pdk, self.quiet():
            self.run_mc(pdk)
        self.assertEqual(self.fleet_ids_line(),
                         "- **Fleet job ids** (`job_id` of each `environment.remote` job record, per request): "
                         + ", ".join(f"`offset/{pt}` klt-sim-09cbcd8c6b33" for pt in sorted(p[0] for p in RE.M.MC_POINTS)))


if __name__ == "__main__":
    unittest.main()
