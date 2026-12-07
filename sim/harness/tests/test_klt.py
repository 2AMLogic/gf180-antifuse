"""Targeted tests for sim/harness/klt.py: retry only on fleet refusal, absolute
outdir, reading the job records of a report's `environment.remote` in both
klt shapes, and the deck-level readers over the records of several reports.
Stdlib unittest; fake `klt` scripts in a temp dir. Run:

    python3 -m unittest discover -s sim/harness/tests
"""

import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent
sys.path.insert(0, str(HERE.parent.parent))
from harness import klt as K  # noqa: E402

# Committed klt reports, one per `environment.remote` shape. klt 0.9 lists the
# fleet under `remote["fleet"]`, one record per shard and None for a shard that
# never launched (the 0.9 report here is a failure report, so it has both); the
# 0.7 report carries its single job's fields at the top level of `remote`.
REPORT_09 = (REPO / "sim" / "demo-legs-post-layout" / "corners" / "20261130-221823-69d10df"
             / "prog_a11_vdd.b1m" / "report.json")
REPORT_07 = REPO / "sim" / "program-read-legs" / "corners" / "20261016-010943-88897b2" / "margin1.typ.report.json"


def remote_block(path: Path) -> dict:
    return json.loads(path.read_text())["environment"]["remote"]


class RunKltTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name).resolve()

    def fake(self, name: str, stdout: str) -> list[str]:
        p = self.tmp / name
        p.write_text(f"#!/bin/sh\necho '{stdout}'\necho \"$@\" >> {self.tmp}/{name}.args\n")
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
        return [str(p)]

    def calls(self, name: str) -> list[str]:
        return (self.tmp / f"{name}.args").read_text().splitlines()

    def test_success_and_absolute_outdir(self):
        cmd = self.fake("ok", '{"corners": []}')
        cwd = os.getcwd()
        os.chdir(self.tmp)
        self.addCleanup(os.chdir, cwd)
        rep, _ = K.run_klt(Path("r.json"), Path("rel/out"), "local", klt_cmd=cmd)
        self.assertEqual(rep, {"corners": []})
        args = self.calls("ok")[0].split()
        self.assertEqual(args[args.index("-o") + 1], str(self.tmp / "rel" / "out"))
        self.assertEqual(args[-2:], ["--backend", "local"])

    def test_refusal_retried_up_to_max_submits(self):
        cmd = self.fake("busy", '{"error": "BATCH_MAX_CONCURRENT_INSTANCES"}')
        rep, _ = K.run_klt(self.tmp / "r.json", self.tmp / "o", "batch", klt_cmd=cmd,
                           retry=K.RetryPolicy(max_submits=3, base_s=0))
        self.assertIn("error", rep)
        self.assertEqual(len(self.calls("busy")), 3)

    def test_other_error_not_retried(self):
        cmd = self.fake("bad", '{"error": "boom"}')
        K.run_klt(self.tmp / "r.json", self.tmp / "o", "batch", klt_cmd=cmd,
                  retry=K.RetryPolicy(max_submits=3, base_s=0))
        self.assertEqual(len(self.calls("bad")), 1)

    def test_no_json_returns_none(self):
        cmd = self.fake("junk", "not json")
        rep, diag = K.run_klt(self.tmp / "r.json", self.tmp / "o", None, klt_cmd=cmd)
        self.assertIsNone(rep)
        self.assertIn("not json", diag)

    def test_capacity_wait_forwarded_when_given(self):
        cmd = self.fake("cap", '{"corners": []}')
        K.run_klt(self.tmp / "r.json", self.tmp / "o", "batch", klt_cmd=cmd, capacity_wait_s=600)
        args = self.calls("cap")[0].split()
        self.assertEqual(args[args.index("--wait-for-capacity") + 1], "600")

    def test_capacity_wait_omitted_by_default(self):
        cmd = self.fake("nocap", '{"corners": []}')
        K.run_klt(self.tmp / "r.json", self.tmp / "o", "batch", klt_cmd=cmd)
        self.assertNotIn("--wait-for-capacity", self.calls("nocap")[0])


class RemoteJobsTest(unittest.TestCase):
    def test_fleet_shape_klt_0_9(self):
        remote = remote_block(REPORT_09)
        self.assertNotIn("job_id", remote)      # the pre-0.9 top-level key is gone
        jobs = K.remote_jobs(remote)
        self.assertEqual([j["job_id"] for j in jobs], remote["job_ids"])
        self.assertEqual(jobs[0]["runner_klt_version"], "0.9.0")

    def test_unlaunched_shards_are_skipped(self):
        remote = remote_block(REPORT_09)
        self.assertIn(None, remote["fleet"])
        self.assertEqual(K.remote_jobs(remote), [j for j in remote["fleet"] if j is not None])

    def test_all_shards_launched_fleet(self):
        # sim/program-read-legs/records/20261129-212237-1f18403.md: 5 of 5 shards ran.
        jobs = [{"job_id": f"klt-sim-{i:012x}", "runner_klt_version": "0.9.0",
                 "client_klt_version": "0.9.3.dev6072+g02dcf6424599", "runner_compatibility": "match"}
                for i in range(5)]
        remote = {"fleet": jobs, "job_ids": [j["job_id"] for j in jobs], "runner_compatibility": "match"}
        self.assertEqual(K.remote_jobs(remote), jobs)

    def test_single_job_shape_klt_0_7(self):
        remote = remote_block(REPORT_07)
        self.assertNotIn("fleet", remote)
        self.assertEqual(len(K.remote_jobs(remote)), 1)
        self.assertIs(K.remote_jobs(remote)[0], remote)

    def test_no_job_record(self):
        for remote in (None, {}, {"fleet": []}, {"fleet": [None, None]}, {"provider": "aws-batch-fleet"}, "local"):
            with self.subTest(remote=remote):
                self.assertEqual(K.remote_jobs(remote), [])

    def test_null_fleet_falls_back_to_the_top_level_job(self):
        remote = {"fleet": None, "job_id": "klt-sim-09cbcd8c6b33"}
        self.assertEqual(K.remote_jobs(remote), [remote])


class DeckReadersTest(unittest.TestCase):
    """The deck-level readers over the `remote` blocks of a deck's several reports."""

    DECK = [{"fleet": [{"job_id": "klt-sim-c", "runner_klt_version": "0.9.1"}, None,
                       {"job_id": "klt-sim-a", "runner_klt_version": "0.9.0"}],
             "job_ids": ["klt-sim-c", "klt-sim-a"]},
            {"job_id": "klt-sim-b", "runner_klt_version": "0.9.0"},
            {"job_id": "klt-sim-a", "runner_klt_version": "0.9.1"}]

    def test_first_seen_order_and_deduplication_across_a_decks_job_records(self):
        self.assertEqual(K.remote_job_ids(self.DECK), ["klt-sim-c", "klt-sim-a", "klt-sim-b"])
        self.assertEqual(K.remote_runner_versions(self.DECK), ["0.9.1", "0.9.0"])

    def test_a_one_shot_iterable_of_remotes_is_read_once(self):
        self.assertEqual(K.remote_job_ids(iter(self.DECK)), ["klt-sim-c", "klt-sim-a", "klt-sim-b"])
        self.assertEqual(K.remote_runner_versions(r for r in self.DECK), ["0.9.1", "0.9.0"])

    def test_no_job_record(self):
        for remotes in ([], [None], [{}], [{"fleet": [None, None]}], ["local"], [None, {}, {"provider": "aws-batch-fleet"}]):
            with self.subTest(remotes=remotes):
                self.assertEqual(K.remote_job_ids(remotes), [])
                self.assertEqual(K.remote_runner_versions(remotes), [])

    def test_a_block_without_a_job_record_contributes_nothing(self):
        remotes = [{"runner_klt_version": "0.9.0"}, {"job_id": None, "runner_klt_version": "0.9.0"}]
        self.assertEqual(K.remote_job_ids(remotes), [])
        self.assertEqual(K.remote_runner_versions(remotes), [])

    def test_committed_reports(self):
        fleet = remote_block(REPORT_09)
        self.assertEqual(K.remote_job_ids([fleet]), fleet["job_ids"])
        self.assertEqual(K.remote_runner_versions([fleet]), ["0.9.0"])
        single = remote_block(REPORT_07)
        self.assertEqual(K.remote_job_ids([single]), [single["job_id"]])
        self.assertEqual(K.remote_runner_versions([single]), [single["runner_klt_version"]])
        self.assertEqual(K.remote_job_ids([fleet, None, single]), [*fleet["job_ids"], single["job_id"]])


if __name__ == "__main__":
    unittest.main()
