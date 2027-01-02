"""Tests for sim/harness/deck_runner.py on a stand-in experiment: no PDK, no klt, no fleet.

    python3 -I -m unittest discover -s sim/harness/tests

The stand-in driver is assembled the way the real ones are (sim/run3-pad-source-cell,
sim/run3-test-path, sim/breakdown-detect): a module carrying M, DECKS, RENDER,
THIS_DIR and REPO_ROOT, the five content hooks, and `provenance`, `stage`,
`submit`, `finish` and `run_dir_for_rendering` as thin wrappers over this
module. The real drivers' staging and submission are covered in
`tests/test_runner_facades.py`.
"""

import gzip
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from functools import partial
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from harness import deck_runner as DR  # noqa: E402
from harness import evidence_store as ES  # noqa: E402
from harness import klt as K  # noqa: E402
from harness import report as R  # noqa: E402
from harness.tests.test_evidence_store import GET_STUB  # noqa: E402

RID = "20261205-000000-abcdef0"
NEW_ID = "20261206-000000-1234567"


def fleet_report(job="job-1", unconverged=()):
    """A parsed `klt sim` report: one passing unit, or one klt passed with a `nonconvergence` diagnostic."""
    diagnostics = [{"severity": "warning", "code": "nonconvergence"}] if unconverged else []
    corner = {"corner_id": "typical/27C", "status": "pass", "measurements": [], "diagnostics": diagnostics}
    return {"status": "pass", "corners": [corner], "environment": {"remote": {"job_id": job}}}


class Deck:
    def __init__(self, name, mc=False):
        self.name, self.mc = name, mc
        self.request_suffixes = ("_ff", "_ss") if mc else ("",)


class Result:
    """The stand-in's saved-report reading: a unit klt passed with a diagnostic is not evidence."""

    def __init__(self, name):
        self.name, self.status, self.rows, self.unconverged, self.job = name, "missing", [], [], None

    @property
    def ok(self):
        return bool(self.rows) and self.status in ("pass", "pass_partial") and not self.unconverged


def load_deck(name, bdir):
    res = Result(name)
    suffixes = Deck(name, mc=name == "many").request_suffixes
    for path in R.report_paths(bdir, suffixes=suffixes):
        report = R.read_report(path)
        res.status = report["status"]
        res.job = report.get("environment", {}).get("remote", {}).get("job_id")
        res.rows.extend(report["corners"])
    flagged = [c for c in res.rows if any(d.get("code") == "nonconvergence" for d in c.get("diagnostics") or [])]
    res.unconverged = sorted({c["corner_id"] for c in flagged})
    return res


def request_units(deck, pdk, bdir):
    """One circuit body for every deck; a Monte Carlo deck splits its request per process corner."""
    files = {"body.spice": f"* body of {deck.name}\n", "shared.spice": "* shared\n"}
    if deck.mc:
        return files, {sfx: {"netlist": "body.spice", "process": sfx[1:]} for sfx in deck.request_suffixes}
    return files, {"": {"netlist": "body.spice"}}


def evidence_problem(res):
    if res.unconverged:
        return f"{res.name}: unconverged units {', '.join(res.unconverged)}"
    return None


def saved_results(root, names):
    return {name: load_deck(name, root / name) for name in names}


def render(rid, results, prov, note, complete=True, supersedes=None):
    decks = ", ".join(f"{name}:{res.status}" for name, res in results.items())
    jobs = ", ".join(str(r.job) for r in results.values())
    return f"# probe record {rid}\ndecks: {decks}\njobs: {jobs}\ncomplete: {complete}\nsupersedes: {supersedes}\nnote: {note}\n"


class DeckRunnerTest(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.repo = Path(td.name).resolve()
        self.sources = {"design/a.spice": "* a\n", "design/b.spice": "* b\n"}
        for rel, text in self.sources.items():
            R.write_once(self.repo / rel, text)
        self.exp = self.repo / "sim" / "probe"
        self.exp.mkdir(parents=True)
        self.pdk = SimpleNamespace(variant="gf180mcuD", revision="pinned", variant_dir=self.repo / "pdk" / "gf180mcuD")
        r = self.runner = ModuleType("deck_runner_probe")
        r.THIS_DIR, r.REPO_ROOT = self.exp, self.repo
        r.M = ModuleType("deck_runner_probe_model")
        r.M.ISSUE, r.M.EXPERIMENT, r.M.BM = 827, "probe", SimpleNamespace(KLT_CMD=["klt"])
        r.M.plan = lambda: (Deck("one"), Deck("many", mc=True))
        r.M.report_paths, r.M.load_deck = R.report_paths, load_deck
        r.DECKS = ModuleType("deck_runner_probe_benches")
        r.DECKS.snapshot = lambda inputs: "".join(f"* ===== {p.relative_to(self.repo)} =====\n{data.decode()}"
                                                  for p, data in inputs.items())
        r.RENDER = ModuleType("deck_runner_probe_render")
        r.RENDER.render = render
        r.inputs = lambda pdk=None: {rel: self.repo / rel for rel in self.sources}
        r.provenance_extras = lambda pdk: {"extra": "probe"}
        r.evidence_problem, r.request_units, r.saved_results = evidence_problem, request_units, saved_results
        r.provenance = lambda pdk, decks: DR.provenance(r, pdk, decks=decks)
        r.stage = lambda deck, pdk, bdir: DR.stage(r, deck, pdk, bdir=bdir)
        r.submit = lambda deck, bdir, suffix="": DR.submit(r, deck, bdir, suffix)
        r.finish = lambda rid, note, complete=True, *, pdk=None: DR.finish(r, rid, note, complete, pdk=pdk)
        r.run_dir_for_rendering = lambda rid, **kw: DR.run_dir_for_rendering(r, rid, **kw)
        self.real_klt_version = DR.klt_version
        for patcher in (mock.patch.object(R, "allocate_record_id", return_value=RID),
                        mock.patch.object(DR, "klt_version", return_value="0.9.0")):
            patcher.start()
            self.addCleanup(patcher.stop)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)

    def args(self, **overrides):
        args = Namespace(resume=None, only=None, workers=1, note="a note", defer=False)
        vars(args).update(overrides)
        return args

    def staged_run(self):
        """A run directory holding a provenance and every deck's passing report."""
        root = self.exp / "corners" / RID
        R.write_once(root / "run-provenance.json", self.runner.provenance(self.pdk, self.runner.M.plan()))
        for deck in self.runner.M.plan():
            for suffix in deck.request_suffixes:
                R.write_once(root / deck.name / f"report{suffix}.json", json.dumps(fleet_report()))
        return root

    # -- staging and submitting ---------------------------------------------------------

    def test_stage_writes_a_deck_once_and_restages_an_interrupted_attempt(self):
        one, many = self.runner.M.plan()
        root = self.exp / "corners" / RID
        units = DR.stage(self.runner, one, self.pdk, bdir=root / "one")
        self.assertEqual(units, {"": {"netlist": "body.spice"}})
        self.assertEqual(json.loads((root / "one" / "request.json").read_text()), units[""])
        self.assertEqual(sorted(p.name for p in (root / "one").iterdir()), ["body.spice", "request.json", "shared.spice"])
        split = DR.stage(self.runner, many, self.pdk, bdir=root / "many")
        self.assertEqual(sorted(split), ["_ff", "_ss"])
        self.assertEqual(sorted(p.name for p in (root / "many").iterdir()),
                         ["body.spice", "request_ff.json", "request_ss.json", "shared.spice"])
        (root / "one" / "stale.txt").write_text("left by an interrupted attempt\n")
        self.assertEqual(DR.stage(self.runner, one, self.pdk, bdir=root / "one"), units)   # no report: staged afresh
        self.assertFalse((root / "one" / "stale.txt").exists())
        self.assertEqual((root / "one" / "body.spice").read_text(), "* body of one\n")

    def test_stage_never_rewrites_a_saved_report(self):
        one, _ = self.runner.M.plan()
        bdir = self.exp / "corners" / RID / "one"
        units = DR.stage(self.runner, one, self.pdk, bdir=bdir)
        R.write_once(bdir / "report.json", "{}")
        self.assertEqual(DR.stage(self.runner, one, self.pdk, bdir=bdir), units)      # identical: the request comes back
        (bdir / "body.spice").write_text("* changed\n")
        self.assertIsNone(DR.stage(self.runner, one, self.pdk, bdir=bdir))
        self.assertEqual((bdir / "body.spice").read_text(), "* changed\n")             # neither rewritten nor removed
        (bdir / "body.spice").write_text("* body of one\n")
        (bdir / "shared.spice").unlink()
        self.assertIsNone(DR.stage(self.runner, one, self.pdk, bdir=bdir))             # a missing file is a changed deck
        self.assertFalse((bdir / "shared.spice").exists())

    def test_stage_fill_saved_adds_only_a_missing_file(self):
        _, many = self.runner.M.plan()
        bdir = self.exp / "corners" / RID / "many"
        units = DR.stage(self.runner, many, self.pdk, bdir=bdir)
        R.write_once(bdir / "report_ff.json.gz", "{}")                                 # one unit collected
        (bdir / "request_ss.json").unlink()
        self.assertIsNone(DR.stage(self.runner, many, self.pdk, bdir=bdir))
        self.assertFalse((bdir / "request_ss.json").exists())
        self.assertEqual(DR.stage(self.runner, many, self.pdk, bdir=bdir, fill_saved=True), units)
        self.assertEqual((bdir / "request_ss.json").read_text(), json.dumps(units["_ss"], indent=2) + "\n")
        (bdir / "body.spice").write_text("* changed\n")
        self.assertIsNone(DR.stage(self.runner, many, self.pdk, bdir=bdir, fill_saved=True))   # never a changed file
        self.assertEqual((bdir / "body.spice").read_text(), "* changed\n")

    def test_stage_rejects_a_directory_in_place_of_a_saved_deck_file(self):
        one, _ = self.runner.M.plan()
        bdir = self.exp / "corners" / RID / "one"
        DR.stage(self.runner, one, self.pdk, bdir=bdir)
        R.write_once(bdir / "report.json", "{}")
        body = bdir / "body.spice"
        body.unlink()
        body.mkdir()
        for fill_saved in (False, True):
            with self.subTest(fill_saved=fill_saved):
                self.assertIsNone(DR.stage(self.runner, one, self.pdk, bdir=bdir, fill_saved=fill_saved))
                self.assertTrue(body.is_dir())

    def test_submit_saves_each_report_in_its_stored_form_and_names_the_job(self):
        one, many = self.runner.M.plan()
        d1, d2, d3 = (self.exp / n for n in ("one", "many", "three"))
        for d in (d1, d2, d3):
            d.mkdir()
        DR.stage(self.runner, one, self.pdk, bdir=d1)
        DR.stage(self.runner, many, self.pdk, bdir=d2)
        DR.stage(self.runner, one, self.pdk, bdir=d3)
        reports = [fleet_report("job-7"), fleet_report("job-8"), None]
        out = io.StringIO()
        with mock.patch.object(DR.K, "run_klt", side_effect=[(reports[0], None), (reports[1], None), (None, "exit 1")]) as klt, \
                redirect_stdout(out):
            self.assertEqual(DR.submit(self.runner, one, d1), ("pass", None))
            self.assertEqual(DR.submit(self.runner, many, d2, "_ff"), ("pass", None))
            self.assertEqual(DR.submit(self.runner, one, d3), ("submit-error", "exit 1"))
        self.assertEqual(klt.call_args_list, [
            mock.call(d1 / "request.json", d1 / ".work" / "klt", None, klt_cmd=["klt"], retry=DR.K.BACKOFF),
            mock.call(d2 / "request_ff.json", d2 / ".work" / "klt_ff", None, klt_cmd=["klt"], retry=DR.K.BACKOFF),
            mock.call(d3 / "request.json", d3 / ".work" / "klt", None, klt_cmd=["klt"], retry=DR.K.BACKOFF)])
        text, full_sha = R.klt_report_payload(reports[0], indent=2)
        self.assertEqual((d1 / "report.json").read_text(), text)
        self.assertEqual((d1 / "report.json.sha256").read_text(), full_sha + "\n")
        self.assertEqual(gzip.open(d2 / "report_ff.json.gz", "rt").read(), R.klt_report_payload(reports[1], indent=2)[0])
        self.assertEqual((d3 / "submit-error.txt").read_text(), "exit 1\n")
        self.assertIn("   one: pass (", out.getvalue())
        self.assertIn(", job job-7)", out.getvalue())
        self.assertIn("   many_ff: pass (", out.getvalue())
        self.assertIn("   one: submit-error (", out.getvalue())
        self.assertIn(" ERROR exit 1", out.getvalue())

    # -- running ------------------------------------------------------------------------

    def test_run_records_the_provenance_then_finishes_the_record(self):
        out = io.StringIO()
        with mock.patch.object(DR.K, "run_klt", return_value=(fleet_report(), None)) as klt, \
                mock.patch.object(self.runner, "finish", return_value=0) as finish, redirect_stdout(out):
            self.assertEqual(DR.run(self.runner, self.pdk, self.args()), 0)
        root = self.exp / "corners" / RID
        prov = json.loads((root / "run-provenance.json").read_text())
        self.assertEqual(sorted(prov), ["decks", "dirty", "extra", "git_sha", "inputs", "issue", "klt_version", "pdk"])
        self.assertEqual(prov["decks"], ["one", "many"])
        self.assertEqual(prov["issue"], 827)
        self.assertEqual(prov["extra"], "probe")
        self.assertEqual(prov["klt_version"], "0.9.0")
        self.assertEqual(prov["pdk"], {"variant": "gf180mcuD", "revision": "pinned"})
        self.assertEqual(prov["inputs"], {rel: hashlib.sha256(text.encode()).hexdigest() for rel, text in self.sources.items()})
        self.assertEqual(klt.call_count, 3)                                  # one, and one per process corner of many
        finish.assert_called_once_with(RID, "a note", complete=True, pdk=self.pdk)
        self.assertEqual(os.environ["PDK_ROOT"], str(self.pdk.variant_dir.parent))
        self.assertTrue((root / "many" / "report_ss.json.gz").is_file())

    def test_run_only_stages_the_named_decks_and_marks_the_record_partial(self):
        with mock.patch.object(DR.K, "run_klt", return_value=(fleet_report(), None)) as klt, \
                mock.patch.object(self.runner, "finish", return_value=0) as finish, redirect_stdout(io.StringIO()):
            self.assertEqual(DR.run(self.runner, self.pdk, self.args(only="many")), 0)
        self.assertEqual(klt.call_count, 2)
        finish.assert_called_once_with(RID, "a note", complete=False, pdk=self.pdk)
        self.assertEqual(json.loads((self.exp / "corners" / RID / "run-provenance.json").read_text())["decks"], ["many"])

    def test_run_refuses_an_unknown_deck_or_an_existing_record(self):
        with mock.patch.object(self.runner, "stage") as stage, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.run(self.runner, self.pdk, self.args(only="ghost")), 2)
        self.assertIn("unknown deck(s) ['ghost']", err.getvalue())
        R.write_once(self.exp / "records" / f"{RID}.md", "# record\n")
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.run(self.runner, self.pdk, self.args()), 2)
        self.assertIn(f"record {RID} already exists", err.getvalue())
        stage.assert_not_called()

    def test_run_refuses_a_selection_that_names_no_deck(self):
        for only in ("", ",", " , "):
            with self.subTest(only=only), mock.patch.object(self.runner, "stage") as stage, \
                    redirect_stderr(io.StringIO()) as err:
                self.assertEqual(DR.run(self.runner, self.pdk, self.args(only=only)), 2)
                self.assertIn("names no deck", err.getvalue())
                stage.assert_not_called()
        self.assertFalse((self.exp / "corners").exists())

    def test_the_preflight_hook_sees_the_decks_to_submit_and_can_refuse_them(self):
        seen = []
        self.runner.preflight = lambda decks: seen.append([d.name for d in decks]) or 3
        with mock.patch.object(self.runner, "stage") as stage, mock.patch.object(self.runner, "submit") as submit:
            for only in (None, "many"):
                self.assertEqual(DR.run(self.runner, self.pdk, self.args(only=only)), 3)
        stage.assert_not_called()
        submit.assert_not_called()
        self.assertEqual(seen, [["one", "many"], ["many"]])
        self.assertFalse((self.exp / "corners").exists())

    def test_a_client_whose_version_command_fails_is_unknown(self):
        for command, want in ((["sh", "-c", "echo klt 1.2.3"], "klt 1.2.3"),
                              (["sh", "-c", "echo klt 1.2.3; exit 1"], "unknown"),
                              (["/nonexistent/klt"], "unknown")):
            self.runner.M.BM.KLT_CMD = command
            self.assertEqual(self.real_klt_version(self.runner), want)

    def test_defer_returns_before_the_finish(self):
        with mock.patch.object(DR.K, "run_klt", return_value=(fleet_report(), None)), \
                mock.patch.object(self.runner, "finish") as finish, redirect_stdout(io.StringIO()):
            self.assertEqual(DR.run(self.runner, self.pdk, self.args(defer=True)), 0)
        finish.assert_not_called()
        self.assertFalse((self.exp / "records").exists())
        self.assertTrue((self.exp / "corners" / RID / "many" / "report_ff.json.gz").is_file())   # the reports are on disk

    def test_resume_refuses_before_a_deck_is_staged(self):
        root = self.exp / "corners" / RID
        root.mkdir(parents=True)
        good = json.loads(self.runner.provenance(self.pdk, self.runner.M.plan()))
        good["inputs"] = DR.input_hashes(self.runner)

        def variant(**changes):
            prov = json.loads(json.dumps(good))
            for key, value in changes.items():
                prov[key] = value
            return prov

        changed = variant(inputs={**good["inputs"], "design/a.spice": "0" * 64})
        other_pdk = SimpleNamespace(variant="gf180mcuD", revision="other", variant_dir=self.pdk.variant_dir)
        cases = [("input hashes differ for design/a.spice", changed, self.pdk, None),
                 ("PDK differs from the recorded PDK", good, other_pdk, None),
                 ("expected a nonempty list of distinct experiment decks", variant(decks=["one", "ghost"]), self.pdk, None),
                 ("requested deck is outside the recorded plan", variant(decks=["one"]), self.pdk, "many"),
                 ("No such file or directory", None, self.pdk, None)]
        for message, prov, pdk, only in cases:
            with self.subTest(message=message):
                shutil.rmtree(root, ignore_errors=True)
                root.mkdir(parents=True)
                if prov is not None:
                    R.write_once(root / "run-provenance.json", json.dumps(prov))
                with mock.patch.object(self.runner, "stage") as stage, mock.patch.object(self.runner, "submit") as submit, \
                        redirect_stderr(io.StringIO()) as err:
                    self.assertEqual(DR.run(self.runner, pdk, self.args(resume=RID, only=only)), 2)
                self.assertIn(f"ERROR: cannot resume {RID}: ", err.getvalue())
                self.assertIn(message, err.getvalue())
                stage.assert_not_called()
                submit.assert_not_called()
        self.assertFalse((self.exp / "records").exists())
        self.assertFalse((self.exp / "netlist-snapshots").exists())

    def test_resume_reuses_a_saved_report_and_resubmits_only_a_missing_unit(self):
        with mock.patch.object(DR.K, "run_klt", return_value=(fleet_report(), None)), \
                mock.patch.object(self.runner, "finish", return_value=0), redirect_stdout(io.StringIO()):
            self.assertEqual(DR.run(self.runner, self.pdk, self.args(defer=True)), 0)
        bdir = self.exp / "corners" / RID / "many"
        backup = bdir / "report_backup.json.gz"
        (bdir / "report_ss.json.gz").rename(backup)     # the original checksum stays at the request's name
        original_backup = backup.read_bytes()
        gz = bdir / "report_ff.json.gz"
        (bdir / "report_ff.json").write_bytes(gzip.decompress(gz.read_bytes()))
        gz.unlink()
        out = io.StringIO()
        with mock.patch.object(DR.K, "run_klt", return_value=(fleet_report("job-9"), None)) as klt, \
                mock.patch.object(self.runner, "finish", return_value=0) as finish, redirect_stdout(out):
            self.assertEqual(DR.run(self.runner, self.pdk, self.args(resume=RID)), 0)
        self.assertEqual(klt.call_count, 1)
        self.assertIn("request_ss.json", str(klt.call_args.args[0]))
        self.assertEqual(backup.read_bytes(), original_backup)
        self.assertEqual(R.read_report(bdir / "report_ss.json.gz"), fleet_report("job-9"))
        _, digest = R.klt_report_payload(fleet_report("job-9"), indent=2)
        self.assertEqual((bdir / "report_ss.json.sha256").read_text(), digest + "\n")
        self.assertEqual(len(load_deck("many", bdir).rows), 2)
        self.assertIn("   one: pass (saved report reused)", out.getvalue())
        finish.assert_called_once_with(RID, "a note", complete=True, pdk=self.pdk)

    def test_resume_never_rewrites_or_reuses_a_report_that_is_not_evidence(self):
        with mock.patch.object(DR.K, "run_klt", return_value=(fleet_report(), None)), \
                mock.patch.object(self.runner, "finish", return_value=0), redirect_stdout(io.StringIO()):
            self.assertEqual(DR.run(self.runner, self.pdk, self.args(defer=True)), 0)
        root = self.exp / "corners" / RID
        (root / "many" / "body.spice").write_text("* changed since the report was saved\n")
        with mock.patch.object(self.runner, "submit") as submit, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.run(self.runner, self.pdk, self.args(resume=RID)), 2)
        self.assertIn("many holds a saved report whose deck or request would change", err.getvalue())
        submit.assert_not_called()
        (root / "many" / "body.spice").write_text("* body of many\n")
        failed = root / "one" / "report.json"
        report = json.dumps({"status": "error", "corners": fleet_report()["corners"]})
        failed.write_text(report)
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.run(self.runner, self.pdk, self.args(resume=RID)), 2)
        self.assertIn("one holds a report that did not pass (error)", err.getvalue())
        self.assertEqual(failed.read_text(), report)  # the request's original evidence is still intact

    def test_run_flags_a_deck_with_an_unconverged_unit_and_writes_no_record(self):
        reports = [(fleet_report(unconverged=True), None), (fleet_report(), None), (fleet_report(), None)]
        with mock.patch.object(DR.K, "run_klt", side_effect=reports), \
                mock.patch.object(self.runner, "finish") as finish, redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.run(self.runner, self.pdk, self.args()), 1)
        self.assertIn("ERROR: deck(s) without a passing report: one; the record is NOT written", err.getvalue())
        finish.assert_not_called()
        self.assertFalse((self.exp / "records").exists())

    def test_run_flags_a_deck_whose_submit_failed_and_writes_no_record(self):
        with mock.patch.object(DR.K, "run_klt", return_value=(None, "broker down")), \
                mock.patch.object(self.runner, "finish") as finish, redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.run(self.runner, self.pdk, self.args()), 1)
        self.assertIn("deck(s) without a passing report: many, one", err.getvalue())
        finish.assert_not_called()

    # -- rendering and publishing -------------------------------------------------------

    def test_render_writes_the_record_and_a_snapshot_built_from_the_hashed_bytes(self):
        self.staged_run()
        snapshot = self.runner.DECKS.snapshot
        out = io.StringIO()
        with mock.patch.object(self.runner.DECKS, "snapshot", wraps=snapshot) as hashed, redirect_stdout(out):
            self.assertEqual(DR.render_only(self.runner, RID, "a note"), 0)
        self.assertEqual({p.relative_to(self.repo).as_posix(): data for p, data in hashed.call_args.args[0].items()},
                         {rel: text.encode() for rel, text in self.sources.items()})
        self.assertEqual((self.exp / "netlist-snapshots" / f"{RID}.spice").read_text(), snapshot(
            {self.repo / rel: text.encode() for rel, text in self.sources.items()}))
        record = (self.exp / "records" / f"{RID}.md").read_text()
        self.assertIn("decks: one:pass, many:pass", record)
        self.assertIn("complete: True", record)
        self.assertIn("supersedes: None", record)
        self.assertIn("note: a note", record)
        self.assertIn(str(self.exp / "records" / f"{RID}.md"), out.getvalue())
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.render_only(self.runner, RID, None), 2)
        self.assertIn(f"ERROR: record {RID} already exists", err.getvalue())

    def test_render_refuses_a_changed_input_and_writes_nothing(self):
        root = self.exp / "corners" / RID
        root.mkdir(parents=True)
        prov = json.loads(self.runner.provenance(self.pdk, self.runner.M.plan()))
        prov["inputs"]["design/b.spice"] = "0" * 64
        R.write_once(root / "run-provenance.json", json.dumps(prov))
        R.write_once(root / "one" / "report.json", json.dumps(fleet_report()))
        unhashed = {k: v for k, v in prov.items() if k != "inputs"}
        for message, bad in (("run-provenance.json input hashes differ for design/b.spice", prov),
                             ("missing input hashes in run-provenance.json", unhashed)):
            with self.subTest(message=message), redirect_stderr(io.StringIO()) as err:
                (root / "run-provenance.json").write_text(json.dumps(bad))
                self.assertEqual(DR.render_only(self.runner, RID, None), 1)
            self.assertIn(f"ERROR: cannot render {RID}: {message}", err.getvalue())
            self.assertFalse((self.exp / "netlist-snapshots").exists())
            self.assertFalse((self.exp / "records").exists())
        with mock.patch.object(self.runner, "inputs", side_effect=ValueError("the pad library needs the resolved PDK")), \
                redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.render_only(self.runner, RID, None, pdk=self.pdk), 1)
        self.assertIn("ERROR: cannot render " + RID + ": the pad library needs the resolved PDK", err.getvalue())

    def test_render_hands_every_recorded_deck_to_the_evidence_hook(self):
        self.staged_run()
        shutil.rmtree(self.exp / "corners" / RID / "many")              # never staged: the record names it, the run lacks it
        seen = []

        def refuse(res):
            seen.append((res.name, res.status))
            return f"{res.name}: no unit saved" if res.status == "missing" else None

        with mock.patch.object(self.runner, "evidence_problem", side_effect=refuse), \
                redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.render_only(self.runner, RID, None), 1)
        self.assertEqual(seen, [("one", "pass"), ("many", "missing")])
        self.assertIn(f"ERROR: cannot render {RID}: many: no unit saved", err.getvalue())
        self.assertFalse((self.exp / "records").exists())
        with mock.patch.object(self.runner, "saved_results", return_value={}), redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.render_only(self.runner, RID, None), 1)
        self.assertIn(f"ERROR: cannot render {RID}: no deck report", err.getvalue())

    def test_render_refuses_a_recorded_deck_outside_the_plan(self):
        root = self.staged_run()
        prov = json.loads((root / "run-provenance.json").read_text())
        prov["decks"] = ["one", "ghost"]
        (root / "run-provenance.json").write_text(json.dumps(prov))
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.render_only(self.runner, RID, None), 1)
        self.assertIn("expected a nonempty list of distinct experiment decks", err.getvalue())
        self.assertFalse((self.exp / "records").exists())

    def test_render_marks_a_record_partial_when_a_recorded_deck_was_not_run(self):
        self.staged_run()
        (self.exp / "corners" / RID / "many").rename(self.exp / "elsewhere")
        with mock.patch.object(self.runner, "saved_results", side_effect=lambda root, names: {"one": load_deck("one", root / "one")}), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(DR.render_only(self.runner, RID, None), 0)
        self.assertIn("complete: False", (self.exp / "records" / f"{RID}.md").read_text())

    def test_correction_cites_the_source_run_and_checks_its_frozen_snapshot(self):
        self.staged_run()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(DR.render_only(self.runner, RID, None), 0)         # the record the run published
        R.write_once(ES.manifest_path(self.repo, "probe", RID), json.dumps({"entries": []}))
        local = mock.patch.object(self.runner, "run_dir_for_rendering", return_value=self.exp / "corners" / RID)
        local.start()
        self.addCleanup(local.stop)
        with mock.patch.object(R, "allocate_record_id", return_value=NEW_ID), redirect_stdout(io.StringIO()) as out:
            self.assertEqual(DR.render_only(self.runner, RID, None, correction=True), 0)
        corrected = (self.exp / "records" / f"{NEW_ID}.md").read_text()
        self.assertIn(f"# probe record {NEW_ID}", corrected)
        self.assertIn(f"supersedes: {RID}", corrected)
        self.assertIn(str(self.exp / "records" / f"{NEW_ID}.md"), out.getvalue())
        self.assertTrue((self.exp / "records" / f"{RID}.md").is_file())
        self.assertFalse((self.exp / "netlist-snapshots" / f"{NEW_ID}.spice").exists())
        snap = self.exp / "netlist-snapshots" / f"{RID}.spice"
        frozen = snap.read_text()
        snap.write_text("* drifted from the verified inputs\n")
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.render_only(self.runner, RID, None, correction=True), 1)
        self.assertIn(f"ERROR: cannot render {RID}: snapshot for {RID} differs from the verified run inputs", err.getvalue())
        snap.write_text(frozen)
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(DR.render_only(self.runner, "20261205-000000-0000000", None, correction=True), 2)
        self.assertIn("correction requires a published record and manifest", err.getvalue())

    def test_correction_uses_only_the_current_manifest_even_with_local_and_cached_files(self):
        root = self.staged_run()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(DR.render_only(self.runner, RID, None), 0)
        source = self.exp / "records" / f"{RID}.md"
        original = source.read_bytes()
        cache = ES.scratch_dir(self.repo, "probe", RID) / "fetched"
        shutil.copytree(root, cache)
        R.write_once(cache / "one/report_z.json", json.dumps(fleet_report("job-cache")))

        klt = self.repo / "klt"
        klt.write_text(GET_STUB)
        objects = self.repo / "objects"
        objects.mkdir()
        entries = []
        for name in ("run-provenance.json", "one/report.json", "many/report_ff.json", "many/report_ss.json"):
            data = (root / name).read_bytes()
            if name != "run-provenance.json":
                data = json.dumps(fleet_report("job-stored")).encode()
                (root / name).write_text(json.dumps(fleet_report("job-local")))
            digest = hashlib.sha256(data).hexdigest()
            (objects / digest).write_bytes(data)
            entries.append({"name": name, "sha256": digest})
        # An unneeded object is unavailable. Fetching anything beyond render inputs would fail.
        entries.append({"name": "one/body.spice", "sha256": "0" * 64})
        manifest = ES.manifest_path(self.repo, "probe", RID)
        manifest.parent.mkdir(parents=True)
        fetch = partial(ES.fetch_run, klt_cmd=[sys.executable, str(klt)], env={"STUB_OBJECT_DIR": str(objects)})
        with mock.patch.object(ES, "fetch_run", wraps=fetch):
            for i, omitted in enumerate(("run-provenance.json", "many/report_ss.json", None)):
                new_id = f"20261206-00000{i}-1234567"
                corrected = source.with_name(f"{new_id}.md")
                manifest.write_text(json.dumps({"entries": [e for e in entries if e["name"] != omitted]}))
                with self.subTest(omitted=omitted), mock.patch.object(R, "allocate_record_id", return_value=new_id), \
                        redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
                    rc = DR.render_only(self.runner, RID, None, correction=True)
                    if omitted:
                        self.assertEqual(rc, 1, err.getvalue())
                        self.assertFalse(corrected.exists())
                    else:
                        self.assertEqual(rc, 0, err.getvalue())
                        self.assertIn("jobs: job-stored, job-stored", corrected.read_text())
                    self.assertEqual(source.read_bytes(), original)

    def test_finish_renders_then_publishes_the_run_directory(self):
        self.staged_run()
        with mock.patch.object(ES, "publish_for_runner", return_value=0) as publish, redirect_stdout(io.StringIO()):
            self.assertEqual(DR.finish(self.runner, RID, "a note"), 0)
        publish.assert_called_once_with("probe", RID, self.exp / "corners" / RID, self.repo)
        with mock.patch.object(ES, "publish_for_runner") as publish, redirect_stderr(io.StringIO()):
            self.assertEqual(DR.finish(self.runner, "20261205-000000-0000000", None), 1)   # nothing to render
        publish.assert_not_called()
        self.assertEqual(DR.publish(self.runner, "20261205-000000-0000000"), 2)              # --render first

    def test_run_dir_for_rendering_reads_the_run_directory_then_only_the_entries_a_render_needs(self):
        root = self.exp / "corners" / RID
        root.mkdir(parents=True)
        self.assertEqual(DR.run_dir_for_rendering(self.runner, RID), root)                    # never published
        stored = ["run-provenance.json", "one/report.json", "one/report.json.sha256", "many/report_ff.json.gz",
                  "one/.work/klt/ngspice.log", "one/request.json", "many/body.spice", "one/deck/report.json"]
        R.write_once(ES.manifest_path(self.repo, "probe", RID), json.dumps({"entries": [{"name": n} for n in stored]}))
        R.write_once(root / "run-provenance.json", "{}")
        self.assertEqual(DR.run_dir_for_rendering(self.runner, RID), root)                    # still holds named files
        (root / "run-provenance.json").unlink()
        R.write_once(root / "one" / ".work" / "klt" / "ngspice.log", "scratch\n")              # a published run's leftover
        with mock.patch.object(ES, "run_dir_for_reading", return_value=self.repo / "fetched") as read:
            self.assertEqual(DR.run_dir_for_rendering(self.runner, RID), self.repo / "fetched")
        read.assert_called_once_with("probe", RID, self.repo, root,
                                     names={"run-provenance.json", "one/report.json", "many/report_ff.json.gz"})

    # -- the small pieces ---------------------------------------------------------------

    def test_recorded_decks_must_name_distinct_decks_of_the_plan(self):
        for decks in (None, "one", [], ["one", "one"], ["one", "ghost"]):
            with self.subTest(decks=decks), self.assertRaises(ValueError):
                DR.recorded_decks(self.runner, {"decks": decks})
        self.assertEqual(DR.recorded_decks(self.runner, {"decks": ["many"]}), ["many"])

    def test_a_deck_says_whether_its_reports_are_gzipped(self):
        self.assertFalse(DR.gzipped(Deck("one")))
        self.assertTrue(DR.gzipped(Deck("many", mc=True)))
        self.assertFalse(DR.gzipped(object()))
        bdir = self.exp / "many"
        bdir.mkdir()
        (bdir / "report_ff.json.gz").write_text("")
        self.assertTrue(DR.has_report(bdir, "_ff", True))
        self.assertFalse(DR.has_report(bdir, "_ff", False))
        self.assertFalse(DR.has_report(bdir, "", True))

    def test_klt_version_reads_the_configured_command_and_falls_back_to_unknown(self):
        with mock.patch.object(DR.subprocess, "run", return_value=SimpleNamespace(stdout=" 0.9.0\n")) as run:
            self.assertEqual(self.real_klt_version(self.runner), "0.9.0")
        run.assert_called_once_with(["klt", "--version"], capture_output=True, text=True, timeout=30, check=True)
        with mock.patch.object(DR.subprocess, "run", side_effect=OSError("no klt")):
            self.assertEqual(self.real_klt_version(self.runner), "unknown")


class FinalizeStoppedTest(unittest.TestCase):
    """``finalize_stopped`` on a stand-in driver: what a stopped run's decks become, written once."""

    UNSENT = {"error": None, "diagnostic": "the driver ended before this request was sent"}
    REFUSAL = {"error": {"code": "batch_no_capacity"}, "diagnostic": ""}
    PROCESSES = ("typical", "ff", "ss", "fs", "sf")

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve() / "run"
        self.paths = SimpleNamespace(variant_dir="/models/gf180mcuD")
        self.provenance = {"benches": ["one", "two"], "variant_dir": "/models/gf180mcuD", "backend": "batch",
                           "temperatures_c": [27]}
        self.bench = ModuleType("finalize_stopped_probe_driver")
        self.bench.SUBMIT_ERROR = "submit-error.json"
        self.bench.deck = mock.Mock(side_effect=self.deck)

    def deck(self, process, kind, variant_dir, backend, temperatures, paths):
        return f"* {kind} {process} {variant_dir} {backend} {temperatures}\n", {"kind": kind, "process": process}

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def built(self):
        """``(kind, process)`` of every deck the stand-in driver was asked to build, in order."""
        return [(call.args[1], call.args[0]) for call in self.bench.deck.call_args_list]

    def stopped(self):
        """The decks a stopped driver leaves behind: one saved report, one refusal of its own, one staged request."""
        saved = self.root / "one-typical"
        for name, text in (("body.spice", "* saved\n"), ("request.json", '{"saved": true}'),
                           ("report.json.gz", "gz"), ("report.json.sha256", "sha\n")):
            R.write_once(saved / name, text)
        refused = self.root / "one-ff"
        for name, text in (("body.spice", "* refused\n"), ("request.json", '{"refused": true}'),
                           ("submit-error.json", json.dumps(self.REFUSAL, indent=2))):
            R.write_once(refused / name, text)
        staged = self.root / "one-ss"
        for name, text in (("body.spice", "* staged\n"), ("request.json", '{"staged": true}')):
            R.write_once(staged / name, text)

    def finalize(self, bench=None, report_digest="report.json.sha256"):
        DR.finalize_stopped(self.root, self.provenance, self.paths, bench or self.bench, report_digest)

    def test_a_saved_report_and_the_drivers_own_submit_error_are_left_as_they_are(self):
        self.stopped()
        before = self.files()
        self.finalize()
        after = self.files()
        for name, data in before.items():
            self.assertEqual(after[name], data, name)
        self.assertNotIn("one-typical/submit-error.json", after)
        self.assertEqual(self.built(), [("one", "fs"), ("one", "sf")] + [("two", p) for p in self.PROCESSES])
        added = {f"{kind}-{process}/{name}" for kind, process in self.built() for name in ("body.spice", "request.json", "submit-error.json")}
        self.assertEqual(set(after) - set(before), added | {"one-ss/submit-error.json"})

    def test_a_staged_request_gets_only_the_unsent_marker(self):
        self.stopped()
        self.finalize()
        after = self.files()
        self.assertEqual(sorted(n for n in after if n.startswith("one-ss/")),
                         ["one-ss/body.spice", "one-ss/request.json", "one-ss/submit-error.json"])
        self.assertEqual(after["one-ss/submit-error.json"], json.dumps(self.UNSENT, indent=2).encode())
        self.assertNotIn(("one", "ss"), self.built())

    def test_an_absent_request_is_staged_by_the_drivers_deck_builder_as_the_driver_stages_it(self):
        self.stopped()
        self.finalize()
        after = self.files()
        for kind, process in self.built():
            self.bench.deck.assert_any_call(process, kind, "/models/gf180mcuD", "batch", [27], self.paths)
            body, request = self.deck(process, kind, "/models/gf180mcuD", "batch", [27], self.paths)
            self.assertEqual(after[f"{kind}-{process}/body.spice"], body.encode())
            self.assertEqual(after[f"{kind}-{process}/request.json"], json.dumps(request, indent=2).encode())
            self.assertEqual(after[f"{kind}-{process}/submit-error.json"], json.dumps(self.UNSENT, indent=2).encode())
        for name in ("request.json", "submit-error.json"):
            self.assertFalse(after[f"two-fs/{name}"].endswith(b"\n"), name)

    def test_repeating_writes_nothing_and_leaves_every_byte_as_it_was(self):
        self.stopped()
        self.finalize()
        first = self.files()
        with mock.patch.object(R, "write_once", side_effect=AssertionError("rewrote a finalized deck")) as write:
            self.finalize()
        write.assert_not_called()
        self.assertEqual(self.files(), first)

    def test_the_digest_and_the_marker_are_the_names_the_caller_passes(self):
        R.write_once(self.root / "one-typical" / "report.json.sha256", "sha\n")
        R.write_once(self.root / "one-ff" / "submit-error.json", "{}")
        R.write_once(self.root / "one-ss" / "request.json", "{}")
        other = ModuleType("finalize_stopped_probe_driver_other")
        other.SUBMIT_ERROR, other.deck = "refused.json", self.bench.deck
        self.finalize(bench=other, report_digest="report.json.md5")
        after = self.files()
        decks = [(kind, process) for kind in ("one", "two") for process in self.PROCESSES]
        self.assertEqual({n for n in after if n.endswith("refused.json")}, {f"{k}-{p}/refused.json" for k, p in decks})
        self.assertEqual([n for n in after if n.endswith("submit-error.json")], ["one-ff/submit-error.json"])
        self.assertEqual(after["one-ff/submit-error.json"], b"{}")
        self.assertEqual(self.built(), [d for d in decks if d != ("one", "ss")])
        self.assertNotIn("one-ss/body.spice", after)


class SubmitAndPersistTest(unittest.TestCase):
    """``submit_and_persist`` under a clock that reads what it is told and a stand-in fleet."""

    DEADLINE = 100.0
    DIAGNOSTIC = "exit 1 (stand-in fleet)"
    SPENT = {"error": None, "diagnostic": "submit budget spent before this request was sent"}
    GZIP_HEADER = b"\x1f\x8b\x08\x08\x00\x00\x00\x00\x02\xffreport.json\x00"    # deflate, FNAME report.json, mtime 0

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve() / "run"
        self.request = {"netlist": "body.spice", "corners": {"process": [{"name": "typical"}]}}
        self.request_bytes = json.dumps(self.request, indent=2).encode()
        self.env = {"PDK_ROOT": "/models"}

    def submit(self, reads, reply, name, submit_error="submit-error.json"):
        """One deck under this policy: ``reads`` is the clock, in order; the fleet answers ``(reply, DIAGNOSTIC)``.

        -> (result, stdout, clock, fleet, {deck-relative file: bytes}).
        """
        directory = self.root / name
        clock = mock.Mock(side_effect=reads)
        fleet = mock.Mock(return_value=(reply, self.DIAGNOSTIC))
        output = io.StringIO()
        with (mock.patch.object(DR, "time", SimpleNamespace(monotonic=clock)),
              mock.patch.object(DR.K, "run_klt", fleet),
              redirect_stdout(output)):
            result = DR.submit_and_persist(directory, self.request, "batch", self.env, self.DEADLINE, submit_error)
        files = {p.relative_to(directory).as_posix(): p.read_bytes() for p in directory.rglob("*") if p.is_file()}
        return result, output.getvalue(), clock, fleet, files

    def assert_launched_once(self, name, fleet, budget_s):
        """The one launch: the staged request, the deck's own scratch, the 600 s capacity wait and the retry budget left."""
        call, = fleet.call_args_list
        directory = self.root / name
        self.assertEqual(call.args, (directory / "request.json", directory / ".work", "batch"))
        self.assertEqual(call.kwargs, {
            "env": self.env, "capacity_wait_s": 600,
            "retry": K.RetryPolicy(max_submits=10_000, base_s=60, max_s=600, budget_s=budget_s, backoff=True),
        })

    def test_each_fleet_reply_leaves_its_own_record(self):
        """The return signal, the exact marker or report bytes, the launch and the stdout for every kind of reply."""
        passing = fleet_report()
        refused = {"status": "error", "error": {"code": "batch_no_capacity"}, "corners": []}
        partial, failed, empty_error = ({**passing, "status": "pass_partial"}, {**passing, "status": "fail"},
                                        {**passing, "error": {}})
        d = self.DIAGNOSTIC
        cases = (
            # label, clock reads, reply, -> result, marker, stdout
            ("spent", [self.DEADLINE + 1], None, None, self.SPENT, "spent not sent: submit budget spent\n"),
            ("none", [99.0, 97.0], None, None, {"error": None, "diagnostic": d}, f"none submission failed:\n{d}\n"),
            ("refused", [99.0, 97.0], refused, None, {"error": refused["error"], "diagnostic": d},
             f"refused submission failed:\n{d}\n" + json.dumps(refused["error"], indent=2) + "\n"),
            ("pass", [99.0, 97.0], passing, passing, None, ""),
            ("pass_partial", [99.0, 97.0], partial, partial, None, ""),
            ("fail", [99.0, 97.0], failed, failed, None, ""),
            ("empty_error", [99.0, 97.0], empty_error, empty_error, None, ""),
        )
        for label, reads, reply, expected, marker, stdout in cases:
            with self.subTest(label):
                result, out, clock, fleet, files = self.submit(reads, reply, name=label)
                self.assertEqual(result, expected)
                self.assertEqual(out, stdout)
                self.assertEqual(files["request.json"], self.request_bytes)
                if marker is not None:      # a refusal: the marker keeps why, and no report is saved
                    self.assertEqual(files, {"request.json": self.request_bytes,
                                             "submit-error.json": json.dumps(marker, indent=2).encode()})
                else:                       # saved, gzipped with its digest, before the caller grades it
                    text, full_sha = R.klt_report_payload(reply, indent=2)
                    self.assertEqual(set(files), {"request.json", "report.json.gz", "report.json.sha256"})
                    self.assertTrue(files["report.json.gz"].startswith(self.GZIP_HEADER))
                    self.assertEqual(gzip.decompress(files["report.json.gz"]), text.encode())
                    self.assertEqual(files["report.json.sha256"], (full_sha + "\n").encode())
                if label == "spent":        # the deadline is read once and the fleet is never asked
                    self.assertEqual(clock.call_count, 1)
                    fleet.assert_not_called()
                else:                       # once for the deadline, once for the budget left: 100 - 97
                    self.assertEqual(clock.call_count, 2)
                    self.assert_launched_once(label, fleet, budget_s=3.0)

    def test_the_deadline_is_strict_and_the_budget_left_is_never_negative(self):
        """A request staged exactly at the deadline is still sent; the second clock read sets a budget of at least 0."""
        for i, (reads, budget_s) in enumerate((([self.DEADLINE, self.DEADLINE], 0.0), ([99.0, self.DEADLINE + 1], 0.0))):
            with self.subTest(reads=reads):
                name = f"deck{i}"
                result, _, clock, fleet, files = self.submit(reads, fleet_report(), name)
                self.assertEqual(result, fleet_report())
                self.assertEqual(clock.call_count, 2)
                self.assert_launched_once(name, fleet, budget_s=budget_s)
                self.assertIn("report.json.gz", files)

    def test_the_marker_is_written_under_the_drivers_own_name(self):
        result, out, _, fleet, files = self.submit([self.DEADLINE + 1], fleet_report(), "deck", submit_error="refused.json")
        self.assertIsNone(result)
        fleet.assert_not_called()
        self.assertEqual(files, {"request.json": self.request_bytes,
                                "refused.json": json.dumps(self.SPENT, indent=2).encode()})
        self.assertEqual(out, "deck not sent: submit budget spent\n")

    def test_every_write_is_write_once(self):
        """A repeated call on a staged deck rewrites none of its bytes."""
        self.submit([99.0, 97.0], fleet_report(), "deck")
        before = {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        with self.assertRaises(FileExistsError):
            self.submit([99.0, 97.0], fleet_report(), "deck")
        self.assertEqual({p.relative_to(self.root).as_posix(): p.read_bytes()
                          for p in self.root.rglob("*") if p.is_file()}, before)


if __name__ == "__main__":
    unittest.main()
