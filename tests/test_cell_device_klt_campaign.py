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

Stdlib unittest (``tests/`` is discovered by ``npm run check:ci``).
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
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
                  "TOL_REL", "FAST_HOT", "SLOW_COLD", "close", "sci"):
            self.assertIn(n, d, n)

    def test_every_public_sibling_name_is_listed_and_resolves(self):
        d = dir(self.mod)
        for n in dir(self.mod.M) + dir(self.mod.RENDER):
            if n.startswith("_"):
                continue
            self.assertIn(n, d, n)
            self.assertTrue(hasattr(self.mod, n), n)

    def test_own_facade_names_stay_listed(self):
        for n in ("main", "ingest", "submit_request", "submit_jobs", "submit_one", "submit_all",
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


if __name__ == "__main__":
    unittest.main()
