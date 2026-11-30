"""sim/cell-device-characterization routes klt submissions through the shared harness.

Issue #301 (operator ruling 2026-11-23, option a): the campaign's ``submit_one``
calls ``K.run_klt(..., retry=K.BACKOFF)`` instead of a hand-rolled ``klt sim``
subprocess, and ``--resume`` stays, re-expressed on top of the harness call.
No simulator and no fleet: the shared ``K.run_klt`` is replaced by a recorder,
so these tests pin the campaign-specific contract -- launcher parsing, report
and digest bytes, failure evidence, selective resubmission -- while the harness
policy itself stays covered by ``sim/harness/tests/test_klt.py``.

Issue #588 split ``run_klt_campaign.py`` into model.py + render.py behind a
``__getattr__`` / ``__dir__`` facade and factored the batched submission loop
into ``submit_jobs``. The facade-parity, ``submit_jobs`` and committed-evidence
regression classes below pin that split: every public sibling name resolves
through the facade, the helpers and grid axes are the shared ``harness`` /
``run_experiment.py`` objects rather than restated copies, and
``compute_summary`` / ``render_record`` reproduce the committed
``summary.json`` files and records byte-for-byte, offline.

Issue #603 added the capacitor C-V bench (``--bench cv``: the ``ilk`` / ``cval``
request pair, ``cv_leak_points`` / ``cv_cap_points`` decoding,
``compute_cv_summary`` / ``render_cv_record`` and the ``-cv`` records); the
``CvBenchTest`` and ``CommittedCv*Regression`` classes pin it the same way.

Issue #608 made ``mk_klt_requests.py`` stage ``requests/design.ngspice`` only
when it is absent: the committed copy is what every run report's
``netlist_closure`` pins by sha256, so a regeneration must not rewrite it from
the host's PDK build. ``RequestGeneratorTest`` regenerates into a temporary
request directory, with no host PDK, and pins that no-op.

Stdlib unittest (``tests/`` is discovered by ``npm run check:ci``).
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SIM = Path(__file__).resolve().parent.parent / "sim"
sys.path.insert(0, str(SIM))

from harness import corners as C  # noqa: E402
from harness import klt as K  # noqa: E402
from harness import numfmt as NF  # noqa: E402
from harness import report as R  # noqa: E402
from harness.modload import load_module  # noqa: E402

EXP = SIM / "cell-device-characterization"
CAMPAIGN = EXP / "klt" / "run_klt_campaign.py"
RUNS = EXP / "klt" / "runs"
RECORDS = EXP / "records"
MK_REQUESTS = EXP / "klt" / "mk_klt_requests.py"
REQUESTS = EXP / "klt" / "requests"
DESIGN_NGSPICE = Path("design.ngspice")

#: (run id, candidates) of the committed klt runs whose ``summary.json`` the
#: model must reproduce byte-for-byte -- complete runs and the 20261009 run,
#: whose Candidate 2 never produced a usable report, alike.
COMMITTED_RUNS = (
    ("20261009-014137-8d6e70b", [1, 2, 3]),
    ("20261106-041630-f3fc70a", [1]),
    ("20261106-042145-f3fc70a", [3]),
    ("20261106-042521-f3fc70a", [2]),
)
#: (run id, candidate) of the current re-qualified records the renderer must
#: reproduce byte-for-byte.
REQUALIFIED = (("20261106-041630-f3fc70a", 1), ("20261106-042145-f3fc70a", 3), ("20261106-042521-f3fc70a", 2))
#: The first `klt sim` capacitor C-V campaign (issue #603): its summary.json and
#: per-region `-cv` records are the golden output of compute_cv_summary / render_cv_record.
CV_RUN = "20261129-205033-429d0c3"
#: The legacy first-run record whose `cval_n` / `ilk_n` logs the C-V campaign compares against.
LEGACY_RECORDS = {1: "20260909-232140-b6035cb", 2: "20260909-232141-b6035cb", 3: "20260909-232143-b6035cb"}

#: A minimal corners report with populated coverage id lists, so the committed
#: form differs from the full dump and the sidecar attests something.
GOOD_REPORT = {
    "corner_count": 2,
    "passed": 2,
    "corners": [
        {"corner_id": "typical_27c", "status": "pass",
         "measurements": [{"name": "ibl", "value": 1.0e-12}]},
        {"corner_id": "ff_125c", "status": "pass",
         "measurements": [{"name": "ibl", "value": 2.0e-12}]},
    ],
    "coverage": {"checked": ["a/observation", "b/observation"], "n_checked": 2},
}

CV_W = 2 * 3.141592653589793 * 1e3
CV_ILK_REPORT = {
    "corner_count": 3, "passed": 2, "errored": False,
    "corners": [
        {"corner_id": "moscap_typical/3.300V/27C", "process": "moscap_typical", "temperature_c": 27,
         "supply_v": {"vpl": 3.3}, "status": "pass", "measurements": [{"name": "ipl", "value": -3.3e-15}]},
        {"corner_id": "moscap_ff/0.000V/-40C", "process": "moscap_ff", "temperature_c": -40,
         "supply_v": {"vpl": 0.0}, "status": "error", "measurements": []},
        {"corner_id": "moscap_ss/-3.300V/125C", "process": "moscap_ss", "temperature_c": 125,
         "supply_v": {"vpl": -3.3}, "status": "pass", "measurements": [{"name": "ipl", "value": 3.3e-15}]},
    ],
}
CV_CVAL_REPORT = {
    "corner_count": 3, "passed": 2, "errored": False,
    "corners": [
        {"corner_id": "moscap_typical/3.300V/27C", "process": "moscap_typical", "temperature_c": 27,
         "supply_v": {"vpl": 3.3}, "status": "pass",
         "measurements": [{"name": "ire", "value": -1e-15}, {"name": "iim", "value": -CV_W * 2.3e-17}]},
        {"corner_id": "moscap_ff/0.000V/-40C", "process": "moscap_ff", "temperature_c": -40,
         "supply_v": {"vpl": 0.0}, "status": "pass",
         "measurements": [{"name": "ire", "value": 0.0}, {"name": "iim", "value": 0.0}]},
        {"corner_id": "moscap_ss/-3.300V/125C", "process": "moscap_ss", "temperature_c": 125,
         "supply_v": {"vpl": -3.3}, "status": "pass",
         "measurements": [{"name": "ire", "value": -1e-15}, {"name": "iim", "value": -CV_W * 3.983e-15}]},
    ],
}

ERROR_REPORT = {"error": {"code": "batch_job_failed", "message": "job command exited 1"}}

DIAG = "exit 1 (attempt 2)\nstdout:\nnot json\nstderr:\nkaput\n"


def committed_bytes(report: dict) -> tuple[str, str]:
    """The bytes the pre-#301 writer produced for the same parsed report.

    The old ``write_report`` parsed klt's stdout and called the shared
    serializer; feeding it ``json.dumps(report)`` as stdout yields exactly
    ``R.klt_report_payload`` of the round-tripped dict.
    """
    return R.klt_report_payload(json.loads(json.dumps(report)), indent=2)


class CampaignTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module(CAMPAIGN, "cdc_klt_campaign_test")

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name).resolve()

    def _record(self, result_for=None):
        """Swap ``K.run_klt`` for a recorder; ``result_for(req) -> (rep, diag)``."""
        seen: list[dict] = []

        def fake(request, outdir, backend=None, **kw):
            seen.append({"request": Path(request), "outdir": Path(outdir),
                         "backend": backend, **kw})
            if result_for is None:
                return GOOD_REPORT, ""
            return result_for(Path(request))

        original = K.run_klt
        K.run_klt = fake
        self.addCleanup(setattr, K, "run_klt", original)
        return seen

    def _env(self, **values):
        """Pin env vars for one test; missing keys are removed."""
        for k in ("KLT_CMD", "KLT_SIM_BACKEND"):
            original = os.environ.get(k)
            if original is None:
                self.addCleanup(os.environ.pop, k, None)
            else:
                self.addCleanup(os.environ.__setitem__, k, original)
        for k, v in values.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


class HarnessRoutingTest(CampaignTestCase):
    def test_submit_one_uses_shared_backoff_and_quoted_launcher(self):
        self._env(KLT_CMD="uvx --from 'klayout-tools==0.7.0' klt", KLT_SIM_BACKEND="batch")
        seen = self._record()
        self.mod.submit_one(self.tmp, "c1_access-min_cap-min", "ioff")
        self.assertEqual(len(seen), 1)
        self.assertEqual(seen[0]["klt_cmd"], ["uvx", "--from", "klayout-tools==0.7.0", "klt"])
        self.assertIs(seen[0]["retry"], K.BACKOFF)
        # backend stays env-selected: klt itself reads KLT_SIM_BACKEND.
        self.assertIsNone(seen[0]["backend"])
        sub = "c1_access-min_cap-min"
        self.assertEqual(seen[0]["request"], self.mod.REQ_DIR / sub / "ioff.json")
        self.assertEqual(seen[0]["outdir"], self.tmp / sub / "ioff")

    def test_submit_one_defaults_to_the_klt_launcher(self):
        self._env(KLT_CMD=None)
        seen = self._record()
        self.mod.submit_one(self.tmp, "c1_access-min_cap-min", "ron")
        self.assertEqual(seen[0]["klt_cmd"], ["klt"])


class ReportPersistenceTest(CampaignTestCase):
    def _run_one(self, result):
        self._record(lambda req: result)
        return self.mod.submit_one(self.tmp, "c1_access-min_cap-min", "ioff")[2]

    def _files(self):
        out = self.tmp / "c1_access-min_cap-min" / "ioff"
        return (out / "report.json", out / "report.json.sha256", out / "stderr.txt")

    def test_success_bytes_match_the_old_writer(self):
        ok = self._run_one((GOOD_REPORT, ""))
        self.assertTrue(ok)
        rep, side, err = self._files()
        text, sha = committed_bytes(GOOD_REPORT)
        self.assertEqual(rep.read_text(), text)
        self.assertEqual(side.read_text(), sha + "\n")
        self.assertFalse(err.exists())

    def test_success_preserves_nonempty_stderr(self):
        self._run_one((GOOD_REPORT, "warning: something\n"))
        _, _, err = self._files()
        self.assertEqual(err.read_text(), "warning: something\n")

    def test_parsed_error_saved_as_json_with_empty_stderr(self):
        ok = self._run_one((ERROR_REPORT, ""))
        self.assertFalse(ok)
        rep, side, err = self._files()
        self.assertEqual(rep.read_text(), json.dumps(ERROR_REPORT, indent=2) + "\n")
        self.assertFalse(side.exists())
        self.assertFalse(err.exists())

    def test_none_report_saves_the_harness_diagnostic(self):
        ok = self._run_one((None, DIAG))
        self.assertFalse(ok)
        rep, side, _ = self._files()
        self.assertEqual(rep.read_text(), DIAG)
        self.assertFalse(side.exists())


class SubmitErrorsTest(CampaignTestCase):
    def test_failures_are_named_with_details_in_submit_errors(self):
        def result_for(req: Path):
            if req.name == "ioff.json" and req.parent.name == "c1_access-min_cap-min":
                return None, DIAG
            if req.name == "ron.json" and req.parent.name == "c1_access-min_cap-min":
                return ERROR_REPORT, ""
            return GOOD_REPORT, ""

        self._record(result_for)
        self.mod.submit_all(self.tmp, [1], parallel=1)
        errs = (self.tmp / "submit-errors.txt").read_text()
        self.assertIn("== c1_access-min_cap-min/ioff", errs)
        self.assertIn(DIAG, errs)
        self.assertIn("== c1_access-min_cap-min/ron", errs)
        self.assertIn("batch_job_failed", errs)
        self.assertNotIn("== c1_access-min_cap-2x_cap-min", errs)


class ResumeTest(CampaignTestCase):
    def _seed(self, rundir: Path):
        """A mixed run: one valid, one missing, one diagnostic, one error JSON."""
        valid_text, valid_sha = committed_bytes(GOOD_REPORT)
        for sub in self.mod.sub_names(1):
            for w in ("ioff", "ron"):
                out = rundir / sub / w
                out.mkdir(parents=True)
                if (sub, w) in (("c1_access-min_cap-min", "ioff"), ("c1_access-min_cap-2x", "ioff"),
                                ("c1_access-min_cap-2x", "ron")):
                    (out / "report.json").write_text(valid_text)
                    (out / "report.json.sha256").write_text(valid_sha + "\n")
                elif (sub, w) == ("c1_access-2x_cap-min", "ioff"):
                    (out / "report.json").write_text(DIAG)
                elif (sub, w) == ("c1_access-2x_cap-min", "ron"):
                    (out / "report.json").write_text(json.dumps(ERROR_REPORT, indent=2) + "\n")
                # c1_access-min_cap-min/ron and both c1_access-2x_cap-2x stay absent.

    def test_resume_skips_usable_reports_and_resubmits_the_rest(self):
        rundir = self.tmp / "runs" / "20261123-000000-deadbee"
        self._seed(rundir)
        valid_text, valid_sha = committed_bytes(GOOD_REPORT)
        seen = self._record()
        self.mod.submit_all(rundir, [1], parallel=1, only_missing=True)

        submitted = {f"{s['request'].parent.name}/{s['request'].stem}" for s in seen}
        self.assertEqual(submitted, {
            "c1_access-min_cap-min/ron",        # no report at all
            "c1_access-2x_cap-min/ioff",        # saved diagnostic: not a report
            "c1_access-2x_cap-min/ron",         # error object without corners
            "c1_access-2x_cap-2x/ioff",
            "c1_access-2x_cap-2x/ron",
        })
        kept = rundir / "c1_access-min_cap-min" / "ioff"
        self.assertEqual((kept / "report.json").read_text(), valid_text)
        self.assertEqual((kept / "report.json.sha256").read_text(), valid_sha + "\n")

    def test_ingest_only_submits_nothing(self):
        rundir = self.tmp / "runs" / "20261123-000000-deadbee"
        self._seed(rundir)
        seen = self._record()
        ingested = []
        original = self.mod.ingest
        self.mod.ingest = lambda rd, cands: ingested.append((rd, cands))
        self.addCleanup(setattr, self.mod, "ingest", original)
        rc = self.mod.main(["--ingest-only", str(rundir), "--candidates", "1"])
        self.assertEqual(rc, 0)
        self.assertEqual(seen, [])
        self.assertEqual(ingested, [(rundir.resolve(), [1])])


class SubmitJobsTest(CampaignTestCase):
    """`submit_jobs` is the one batch / resume / error loop both campaigns share."""

    def test_runs_the_given_fn_and_names_failures_in_job_order(self):
        seen = []

        def fn(rundir, sub, which):
            seen.append((rundir, sub, which))
            return sub, which, which == "ioff", "" if which == "ioff" else "boom"

        jobs = [("c1_a", "ioff"), ("c1_a", "ron"), ("c1_b", "ron")]
        self.mod.submit_jobs(self.tmp, jobs, 2, fn)
        self.assertEqual(sorted(seen), sorted((self.tmp, s, w) for s, w in jobs))
        self.assertEqual((self.tmp / "submit-errors.txt").read_text(),
                         "== c1_a/ron: klt sim failed\nboom\n== c1_b/ron: klt sim failed\nboom\n")

    def test_all_ok_writes_no_error_file(self):
        self.mod.submit_jobs(self.tmp, [("c1_a", "ioff"), ("c1_a", "ron")], 2,
                             lambda rundir, sub, which: (sub, which, True, ""))
        self.assertFalse((self.tmp / "submit-errors.txt").exists())

    def test_only_missing_skips_usable_reports(self):
        valid_text, _ = committed_bytes(GOOD_REPORT)
        out = self.tmp / "c1_a" / "ioff"
        out.mkdir(parents=True)
        (out / "report.json").write_text(valid_text)
        (self.tmp / "c1_b" / "ioff").mkdir(parents=True)
        (self.tmp / "c1_b" / "ioff" / "report.json").write_text(DIAG)
        seen = []

        def fn(rundir, sub, which):
            seen.append((sub, which))
            return sub, which, True, ""

        self.mod.submit_jobs(self.tmp, [("c1_a", "ioff"), ("c1_a", "ron"), ("c1_b", "ioff")], 1, fn, only_missing=True)
        self.assertEqual(seen, [("c1_a", "ron"), ("c1_b", "ioff")])


class CvBenchTest(CampaignTestCase):
    """`--bench cv` (issue #603): the capacitor C-V request pair and its decoding."""

    def test_bench_reqs_pair_each_bench_with_its_requests(self):
        self.assertEqual(self.mod.BENCH_REQS, {"access": ("ioff", "ron"), "cv": ("ilk", "cval")})
        self.assertEqual(self.mod.CV_AC_HZ, 1e3)

    def test_cv_points_follow_the_bench_sign_convention(self):
        leak = self.mod.cv_leak_points(CV_ILK_REPORT)
        self.assertEqual([(p["process"], p["temp"], p["vpl"], p["bias"]) for p in leak],
                         [("moscap_typical", 27, 3.3, -3.3), ("moscap_ff", -40, 0.0, -0.0),
                          ("moscap_ss", 125, -3.3, 3.3)])
        self.assertEqual([p["leak"] for p in leak], [3.3e-15, None, 3.3e-15])   # |ipl|; error corner has none
        self.assertEqual([p["status"] for p in leak], ["pass", "error", "pass"])
        cap = self.mod.cv_cap_points(CV_CVAL_REPORT)
        self.assertEqual([p["status"] for p in cap], ["pass", "pass", "pass"])
        self.assertAlmostEqual(cap[0]["cap"], math.hypot(1e-15, CV_W * 2.3e-17) / CV_W, delta=1e-31)   # |I| / (2 pi f)
        self.assertAlmostEqual(cap[1]["cap"], 0.0, delta=1e-30)
        self.assertAlmostEqual(cap[2]["cap"], math.hypot(1e-15, CV_W * 3.983e-15) / CV_W, delta=1e-26)
        self.assertEqual(cap[0]["bias"], -3.3)

    def test_cv_cap_point_without_both_parts_is_unresolved(self):
        rep = json.loads(json.dumps(CV_CVAL_REPORT))
        rep["corners"][1]["measurements"] = []   # neither part
        rep["corners"][2]["measurements"].pop()  # real part only
        cap = self.mod.cv_cap_points(rep)
        self.assertEqual([p["cap"] for p in cap][1:], [None, None])

    def test_cv_key_rounds_the_bias_so_zero_and_negative_zero_match(self):
        self.assertEqual(self.mod.cv_key({"process": "p", "temp": 27, "bias": -0.0}),
                         self.mod.cv_key({"process": "p", "temp": 27, "bias": 0.0}))

    def test_legacy_cv_grid_finds_every_legacy_log_by_corner_id(self):
        """The legacy C-V log filename is the `nosupply` corner id (``moscap_ff_27c_nosupply.log``)."""
        cg, lg = self.mod.legacy_cv_grid("20260909-232140-b6035cb", "c1_access-min_cap-min")
        want = sorted((p, t) for p in C.MOSCAP_CORNERS for t in C.TEMPS_C)
        self.assertEqual(sorted(cg), want)
        self.assertEqual(sorted(lg), want)
        self.assertEqual(len(cg[("moscap_typical", 27)]), 5)
        self.assertEqual(cg[("moscap_typical", 27)][0], 2.300000e-17)   # cval_1, the model's tanh floor
        self.assertEqual(cg[("moscap_typical", 27)][4], 3.983000e-15)   # cval_5, accumulation
        self.assertEqual(set(lg[("moscap_typical", 27)]), {0.0})        # every legacy ilk_n is the structural zero

    def test_submit_all_cv_submits_the_ilk_cval_pair_with_the_capacity_wait(self):
        self._env(KLT_CMD=None, KLT_SIM_BACKEND="batch")
        seen = self._record()
        self.mod.submit_all(self.tmp, [1], parallel=1, bench="cv", backend="batch", capacity_wait_s=600)
        submitted = sorted(f"{s['request'].parent.name}/{s['request'].stem}" for s in seen)
        self.assertEqual(submitted, sorted(f"{sub}/{w}" for sub in self.mod.sub_names(1) for w in ("cval", "ilk")))
        self.assertTrue(all(s["backend"] == "batch" and s["capacity_wait_s"] == 600 for s in seen))
        self.assertTrue(all(s["outdir"] == self.tmp / s["request"].parent.name / s["request"].stem for s in seen))

    def test_main_cv_passes_backend_and_capacity_wait_and_ingests_cv(self):
        run_id = "20261129-000000-deadbee"
        self._env(KLT_CMD=None, KLT_SIM_BACKEND="batch")
        seen = self._record()
        ingested = []
        original = self.mod.ingest_cv
        self.mod.ingest_cv = lambda rd, cands: ingested.append((rd, cands))
        self.addCleanup(setattr, self.mod, "ingest_cv", original)
        with mock.patch.object(R, "allocate_record_id", return_value=run_id), \
                mock.patch.object(self.mod, "RUNS_DIR", self.tmp):
            rc = self.mod.main(["--bench", "cv", "--candidates", "1", "--parallel", "1", "--backend", "batch",
                                "--wait-for-capacity", "600"])
        self.assertEqual(rc, 0)
        self.assertEqual(len(seen), 8)
        self.assertTrue(all(s["backend"] == "batch" and s["capacity_wait_s"] == 600 for s in seen))
        self.assertEqual(ingested, [((self.tmp / run_id).resolve(), [1])])
        self.assertTrue(all((self.tmp / run_id / s["request"].parent.name / s["request"].stem).is_dir() for s in seen))

    def test_main_access_default_keeps_the_env_selected_backend(self):
        seen = self._record()
        self.mod.submit_all(self.tmp, [1], parallel=1)
        self.assertEqual(len(seen), 8)
        self.assertTrue(all(s["backend"] is None and s["capacity_wait_s"] is None for s in seen))

    def _main_seen(self, argv, **env):
        """Run main() with K.run_klt recorded; the run dir and ingest are kept out of the repo."""
        self._env(**env)
        seen = self._record()
        original = self.mod.ingest
        self.mod.ingest = lambda rd, cands: None
        self.addCleanup(setattr, self.mod, "ingest", original)
        run_id = f"20261129-0000{len(list(self.tmp.iterdir())):02d}-deadbee"
        with mock.patch.object(R, "allocate_record_id", return_value=run_id), \
                mock.patch.object(self.mod, "RUNS_DIR", self.tmp):
            rc = self.mod.main(argv)
        self.assertEqual(rc, 0)
        return seen

    def test_capacity_wait_reaches_klt_only_when_the_backend_is_batch(self):
        seen = self._main_seen(["--candidates", "1", "--parallel", "1"], KLT_CMD=None, KLT_SIM_BACKEND="batch")
        self.assertTrue(all(s["backend"] is None and s["capacity_wait_s"] == 600 for s in seen))
        seen = self._main_seen(["--candidates", "1", "--parallel", "1", "--backend", "local"],
                               KLT_CMD=None, KLT_SIM_BACKEND=None)
        self.assertTrue(all(s["backend"] == "local" and s["capacity_wait_s"] is None for s in seen))
        seen = self._main_seen(["--candidates", "1", "--parallel", "1", "--backend", "local"],
                               KLT_CMD=None, KLT_SIM_BACKEND="batch")
        self.assertTrue(all(s["backend"] == "local" and s["capacity_wait_s"] is None for s in seen))
        seen = self._main_seen(["--candidates", "1", "--parallel", "1", "--wait-for-capacity", "0"],
                               KLT_CMD=None, KLT_SIM_BACKEND="batch")
        self.assertTrue(all(s["capacity_wait_s"] == 0 for s in seen))


class FacadeParityTest(CampaignTestCase):
    """run_klt_campaign.py is the CLI facade over model.py + render.py (#588):
    ``dir()`` does not consult ``__getattr__``, so every public sibling name
    must be listed by ``__dir__`` and resolve through the facade, as the
    pre-split single file exposed all of them."""

    def test_dir_does_not_raise_and_is_sorted(self):
        d = dir(self.mod)
        self.assertIsInstance(d, list)
        self.assertEqual(d, sorted(d))

    def test_dir_lists_reexported_library_names(self):
        d = dir(self.mod)
        for n in ("compute_summary", "load_report", "ioff_points", "ron_points", "meas", "legacy_grid",
                  "render_record", "sub_names", "CANDS", "MOS", "TEMPS", "N_GRID", "SIZING", "GEOM",
                  "TOL_REL", "FAST_HOT", "SLOW_COLD", "close", "sci",
                  "compute_cv_summary", "cv_leak_points", "cv_cap_points", "legacy_cv_grid",
                  "render_cv_record", "BENCH_REQS", "MOSCAP", "CV_AC_HZ"):
            self.assertIn(n, d, n)

    def test_every_public_sibling_name_is_listed_and_resolves(self):
        d = dir(self.mod)
        for n in dir(self.mod.M) + dir(self.mod.RENDER):
            if n.startswith("_"):
                continue
            self.assertIn(n, d, n)
            self.assertTrue(hasattr(self.mod, n), n)

    def test_own_facade_names_stay_listed(self):
        for n in ("main", "ingest", "ingest_cv", "submit_request", "submit_jobs", "submit_one", "submit_all",
                  "REQ_DIR", "RUNS_DIR", "M", "RENDER", "K", "R", "HERE", "EXP", "REPO"):
            self.assertIn(n, dir(self.mod), n)

    def test_library_names_resolve_to_the_owning_sibling(self):
        self.assertIs(self.mod.compute_summary, self.mod.M.compute_summary)
        self.assertIs(self.mod.load_report, self.mod.M.load_report)
        self.assertIs(self.mod.render_record, self.mod.RENDER.render_record)
        self.assertIs(self.mod.RENDER.M, self.mod.M)
        self.assertEqual(Path(self.mod.M.RE.__file__).resolve(), EXP / "run_experiment.py")

    def test_helpers_and_axes_are_the_shared_ones_not_restated(self):
        M = self.mod.M
        self.assertIs(self.mod.close, NF.close)
        self.assertIs(self.mod.sci, NF.sci)
        self.assertIs(self.mod.MOS, C.MOS_CORNERS)
        self.assertIs(self.mod.TEMPS, C.TEMPS_C)
        self.assertIs(self.mod.SIZING, M.RE.SIZING_LEVELS)
        self.assertIs(self.mod.GEOM, M.RE.GEOM_LEVELS)
        self.assertEqual(self.mod.N_GRID, M.RE.N_GRID)
        self.assertEqual(self.mod.CANDS, {c.n: c.region for c in M.RE.CANDIDATES})
        self.assertEqual(self.mod.sub_names(1), M.sub_names(1))

    def test_legacy_grid_finds_every_legacy_log_by_corner_id(self):
        """The legacy log filename is the shared corner id (``ff_125c_bl1p10v.log``);
        a wrong name would leave that grid point out of the comparison."""
        ig, rg = self.mod.legacy_grid("20260909-232140-b6035cb", "c1_access-min_cap-min")
        want = sorted((p, t, v) for p in C.MOS_CORNERS for t in C.TEMPS_C for v in (0.9, 1.0, 1.1))
        self.assertEqual(sorted(ig), want)
        self.assertEqual(sorted(rg), want)


class CommittedSummaryRegression(CampaignTestCase):
    def test_compute_summary_reproduces_the_committed_summaries(self):
        for rid, cands in COMMITTED_RUNS:
            with self.subTest(run=rid):
                got = json.dumps(self.mod.compute_summary(RUNS / rid, cands), indent=2) + "\n"
                self.assertEqual(got, (RUNS / rid / "summary.json").read_text())


class CommittedRecordRegression(CampaignTestCase):
    """``render_record`` takes the PDK field, the clock and (pinned here) the
    prior-record lookup as inputs, so the committed record is the golden: a
    later re-qualification appending a new record cannot switch the baseline."""

    @staticmethod
    def _committed(rid, n):
        text = (RECORDS / f"{rid}-c{n}.md").read_text()
        pdk = re.search(r"^- \*\*PDK revision\*\*: (.*?); fleet runner image", text, re.M).group(1)
        ts = re.search(r"^- \*\*Timestamp / author\*\*: (\S+), agent-builder", text, re.M).group(1)
        prior = re.search(r"^- \*\*Supersedes\*\*: `([^`]+)`", text, re.M).group(1)
        return text, pdk, ts, prior

    def test_render_record_reproduces_the_requalified_records(self):
        for rid, n in REQUALIFIED:
            with self.subTest(record=f"{rid}-c{n}"):
                text, pdk, ts, prior = self._committed(rid, n)
                summary = self.mod.compute_summary(RUNS / rid, [n])
                with mock.patch.object(self.mod.M, "prior_klt_record", return_value=prior):
                    out = self.mod.render_record(RUNS / rid, rid, n, summary, pdk_text=pdk, timestamp=ts)
                self.assertEqual(text, out)

    def test_without_the_parameters_the_live_pdk_field_and_clock_are_used(self):
        rid, n = REQUALIFIED[0]
        summary = self.mod.compute_summary(RUNS / rid, [n])
        frozen = time.struct_time((2026, 11, 6, 4, 21, 41, 4, 310, 0))
        with mock.patch.object(self.mod.M, "pdk_field", return_value="open_pdks `deadbeef`") as pf, \
                mock.patch.object(self.mod.M, "prior_klt_record", return_value=None), \
                mock.patch("time.gmtime", return_value=frozen):
            out = self.mod.render_record(RUNS / rid, rid, n, summary)
        pf.assert_called_once_with()
        self.assertIn("- **PDK revision**: open_pdks `deadbeef`; fleet runner image", out)
        self.assertIn("- **Timestamp / author**: 2026-11-06T04:21:41Z, agent-builder", out)
        self.assertIn("- **Supersedes**: (none)", out)

    def test_legacy_id_comes_from_the_summary_without_rescanning_records(self):
        rid, n = REQUALIFIED[0]
        summary = self.mod.compute_summary(RUNS / rid, [n])
        leg = summary["regions"][str(n)]["legacy_record"]
        with mock.patch.object(self.mod.M, "legacy_record_for") as scan, \
                mock.patch.object(self.mod.M, "prior_klt_record", return_value=None):
            out = self.mod.render_record(RUNS / rid, rid, n, summary, pdk_text="p", timestamp="t")
        scan.assert_not_called()
        self.assertIn(f"**Reproduction check against the legacy harness** (`{leg}`)", out)

    def test_summary_without_the_legacy_id_falls_back_to_the_records_scan(self):
        rid, n = REQUALIFIED[0]
        with mock.patch.object(self.mod.M, "legacy_record_for", return_value=("legacy-id", "unused")) as scan, \
                mock.patch.object(self.mod.M, "prior_klt_record", return_value=None):
            out = self.mod.render_record(RUNS / rid, rid, n, {"regions": {}}, pdk_text="p", timestamp="t")
        scan.assert_called_once_with(n)
        self.assertIn("**Reproduction check against the legacy harness** (`legacy-id`)", out)


class CommittedCvSummaryRegression(CampaignTestCase):
    def test_compute_cv_summary_reproduces_the_committed_summary(self):
        got = json.dumps(self.mod.compute_cv_summary(RUNS / CV_RUN, [1, 2, 3]), indent=2) + "\n"
        self.assertEqual(got, (RUNS / CV_RUN / "summary.json").read_text())

    def test_committed_cv_summary_reproduces_the_legacy_c_v_logs_within_tolerance(self):
        summary = self.mod.compute_cv_summary(RUNS / CV_RUN, [1, 2, 3])
        for n, r in summary["regions"].items():
            with self.subTest(candidate=n):
                self.assertTrue(r["complete"])
                self.assertTrue(r["grid_ok"])
                self.assertEqual(r["n_compared"], 180)   # 3 moscap x 3 temps x 5 biases x 4 sub-configurations
                self.assertLessEqual(float(r["max_dev_cap"]), r["tolerance_rel"])
                self.assertEqual(r["legacy_record"], LEGACY_RECORDS[int(n)])
                for s, v in r["sub_configs"].items():
                    self.assertEqual((v["unresolved"], v["missing"]), (0, 0), s)
                    self.assertEqual(v["legacy_max_abs_leak_a"], 0.0)   # ngspice 46: the structural zero
                    self.assertAlmostEqual(v["max_abs_leak_a"], 1e-15 * (6.0 if n == "2" else 3.3), delta=1e-25)


class CommittedCvRecordRegression(CampaignTestCase):
    """``render_cv_record`` takes the PDK field, the clock and the prior-record lookup
    as inputs, so the committed capacitor record is the golden."""

    @staticmethod
    def _committed(n):
        text = (RECORDS / f"{CV_RUN}-c{n}-cv.md").read_text()
        pdk = re.search(r"^- \*\*PDK revision\*\*: (.*?); fleet runner image", text, re.M).group(1)
        ts = re.search(r"^- \*\*Timestamp / author\*\*: (\S+), agent-builder", text, re.M).group(1)
        return text, pdk, ts

    def test_render_cv_record_reproduces_the_committed_cv_records(self):
        summary = self.mod.compute_cv_summary(RUNS / CV_RUN, [1, 2, 3])
        for n in (1, 2, 3):
            with self.subTest(record=f"{CV_RUN}-c{n}-cv"):
                text, pdk, ts = self._committed(n)
                with mock.patch.object(self.mod.M, "prior_cv_record", return_value=None):
                    out = self.mod.render_cv_record(RUNS / CV_RUN, CV_RUN, n, summary, pdk_text=pdk, timestamp=ts)
                self.assertEqual(text, out)

    def test_cv_record_cites_the_batch_job_ids_and_keeps_regions_separate(self):
        for n in (1, 2, 3):
            text = (RECORDS / f"{CV_RUN}-c{n}-cv.md").read_text()
            jobs = re.findall(r"batch jobs `([^`]+)` / `([^`]+)`", text)
            self.assertEqual(len(jobs), 4)
            for sub in self.mod.sub_names(n):
                for w in ("ilk", "cval"):
                    rep = self.mod.load_report(RUNS / CV_RUN, sub, w)
                    self.assertIn((rep.get("environment") or {}).get("remote", {}).get("job_id"),
                                  {j for pair in jobs for j in pair})
            self.assertIn("- **Supersedes**: (none)", text)
            self.assertIn(f"Region {self.mod.CANDS[n]} / Candidate {n} ", text)
            self.assertNotIn(f"Candidate {n % 3 + 1} (`spec/", text)
            self.assertIn("model-structural / numerical floor value, not a measurement of oxide leakage", text)
            self.assertIn("max relative deviation over 180 compared capacitance values", text)

    def test_cv_summary_without_the_legacy_id_falls_back_to_the_records_scan(self):
        with mock.patch.object(self.mod.M, "legacy_record_for", return_value=("legacy-id", "unused")) as scan, \
                mock.patch.object(self.mod.M, "prior_cv_record", return_value=None):
            out = self.mod.render_cv_record(RUNS / CV_RUN, CV_RUN, 1, {"regions": {}}, pdk_text="p", timestamp="t")
        scan.assert_called_once_with(1)
        self.assertIn("**Reproduction check against the legacy harness** (`legacy-id`)", out)
        self.assertIn(f"# Record {CV_RUN}-c1-cv", out)


class RequestGeneratorTest(CampaignTestCase):
    """`mk_klt_requests.py` regeneration is a no-op for the committed set (#608):
    `requests/design.ngspice` is pinned by sha256 in every run report's
    `netlist_closure`, so it is staged only when absent and never rewritten from
    the host's PDK copy."""

    #: A resolved PDK `design.ngspice` that differs from the committed, report-pinned copy.
    HOST_PDK = b"* host PDK copy\ncosmetically different from the committed one\n.param sw_stat_global=0\n"

    @classmethod
    def setUpClass(cls):
        cls.mk = load_module(MK_REQUESTS, "cdc_klt_mk_requests_test")
        cls.committed = {p.relative_to(REQUESTS): p.read_bytes() for p in REQUESTS.rglob("*") if p.is_file()}

    def _generate(self, pdk_text: bytes, seeded: bytes | None):
        """Run the generator into a temporary REQ_DIR whose `design.ngspice` is
        ``seeded`` (None: absent), with the resolved PDK's copy replaced by
        ``pdk_text``. A seeded file is given epoch mtime, so a rewrite shows.
        Returns (rc, stdout, staged path, {relative path: bytes})."""
        req = self.tmp / "requests"
        req.mkdir()
        staged = req / DESIGN_NGSPICE
        if seeded is not None:
            staged.write_bytes(seeded)
            os.utime(staged, ns=(1, 1))
        pdk_design = self.tmp / "pdk" / DESIGN_NGSPICE
        pdk_design.parent.mkdir()
        pdk_design.write_bytes(pdk_text)
        fake_pdk = SimpleNamespace(design_ngspice=pdk_design)
        out = io.StringIO()
        with mock.patch.object(self.mk, "REQ_DIR", req), \
                mock.patch.object(self.mk.P, "resolve_pdk", return_value=fake_pdk), \
                contextlib.redirect_stdout(out):
            rc = self.mk.main()
        generated = {p.relative_to(req): p.read_bytes() for p in req.rglob("*") if p.is_file()}
        return rc, out.getvalue(), staged, generated

    def _assert_requests_match_committed(self, generated: dict):
        """Every file but the staged `design.ngspice` is byte-identical to the
        committed set, and neither set has a file the other lacks."""
        self.assertEqual(set(generated), set(self.committed))
        self.assertEqual(len(generated), 73)   # 12 sub-configurations x (2 bodies + 4 requests) + design.ngspice
        for rel, data in self.committed.items():
            if rel != DESIGN_NGSPICE:
                self.assertEqual(generated[rel], data, rel)

    def test_differing_staged_design_ngspice_is_kept_and_the_requests_reproduce_the_committed_set(self):
        pinned = self.committed[DESIGN_NGSPICE]
        self.assertNotEqual(pinned, self.HOST_PDK)
        rc, out, staged, generated = self._generate(self.HOST_PDK, pinned)
        self.assertEqual(rc, 0)
        self.assertEqual(staged.read_bytes(), pinned)
        self.assertEqual(staged.stat().st_mtime_ns, 1)   # never rewritten
        self._assert_requests_match_committed(generated)
        pinned_sha, pdk_sha = (hashlib.sha256(b).hexdigest() for b in (pinned, self.HOST_PDK))
        self.assertEqual(len([l for l in out.splitlines() if pinned_sha in l and pdk_sha in l]), 1)

    def test_absent_design_ngspice_is_staged_verbatim_from_the_resolved_pdk(self):
        rc, out, staged, generated = self._generate(self.HOST_PDK, None)
        self.assertEqual(rc, 0)
        self.assertEqual(staged.read_bytes(), self.HOST_PDK)
        self._assert_requests_match_committed(generated)

    def test_identical_staged_design_ngspice_is_neither_rewritten_nor_reported(self):
        rc, out, staged, generated = self._generate(self.HOST_PDK, self.HOST_PDK)
        self.assertEqual(rc, 0)
        self.assertEqual(staged.read_bytes(), self.HOST_PDK)
        self.assertEqual(staged.stat().st_mtime_ns, 1)
        self.assertNotIn(hashlib.sha256(self.HOST_PDK).hexdigest(), out)
        self._assert_requests_match_committed(generated)


if __name__ == "__main__":
    unittest.main()
