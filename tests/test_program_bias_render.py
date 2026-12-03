"""Tests for program-bias-scheme --render on a consumed (store-held) run (issue #356),
for the --retabulate empty-source refusal (issue #362), and for a saved run in
which one bench's klt submission failed with a structured error (issue #720).

After the evidence store removes a run's in-tree sources, --render must (a) read
through run_dir_for_reading so the stored copy is fetched back, and (b) refuse to
write a record when no reports can be found anywhere: write_once is append-only,
so an empty-convergence record minted from a store/fetch miss could never be
corrected in place. The same refusal applies to --retabulate --retab-src naming
a source record with neither a manifest nor a run dir.
"""
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402


def _load():
    return load_module(ROOT / "sim" / "program-bias-scheme" / "run_experiment.py", "pbs_render_run_experiment")


RE = _load()
BY_N = {c.n: c for c in RE.CHAR.CANDIDATES}
PARAMS, _ERR = RE.CB.CHECK.parse_params((RE.CB.BD_DIR / "breakdown_params.spice").read_text())
RID = "19700101-000000-nosuchrun"
PDK = types.SimpleNamespace(variant="gf180mcuD", revision="test-revision-0000")


class LoadSavedBaseDir(unittest.TestCase):
    def test_load_saved_honors_base_dir(self):
        base = Path(tempfile.mkdtemp()) / "fetched"
        (base / "plb_st").mkdir(parents=True)
        (base / "plb_st" / "submit-error.txt").write_text("boom\n")
        res = RE.load_saved(RID, base_dir=base)
        self.assertEqual(set(res), {"plb_st"})
        self.assertEqual(res["plb_st"].status, "submit-error")
        self.assertIn("boom", res["plb_st"].error)

    def test_load_saved_missing_base_returns_empty(self):
        with tempfile.TemporaryDirectory() as td:
            res = RE.load_saved(RID, base_dir=Path(td) / "fetched")
        self.assertEqual(res, {})


class StructuredKltError(unittest.TestCase):
    """A bench whose klt submission failed with a structured error (issue #720)."""

    PASSING = {"status": "pass", "environment": {"remote": {"job_id": "j1"}},
               "corners": [{"process": "moscap_typical", "temperature_c": 27.0, "supply_v": {"vamp": -8.0},
                            "status": "pass", "measurements": [{"name": "MX_WC", "value": 1.5}],
                            "diagnostics": [], "artifacts": {}}]}

    @staticmethod
    def _submit(root: Path, bench: str, run_klt: tuple) -> None:
        bdir = root / "corners" / RID / bench
        bdir.mkdir(parents=True)
        with mock.patch.object(RE.CB, "run_klt", return_value=run_klt), contextlib.redirect_stdout(io.StringIO()):
            RE.CB.submit_bench(bench, bdir, "* body\n", {"netlist": "body.spice"})

    def test_render_names_the_failed_bench_beside_a_passing_one(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._submit(root, "plb_st", ({"error": "failed"}, ""))
            self._submit(root, "plb_b1m", (self.PASSING, ""))
            self.assertEqual(sorted(p.name for p in (root / "corners" / RID / "plb_st").iterdir()),
                             ["body.spice", "report.json", "report.json.sha256", "request.json", "submit-error.txt"])
            self.assertFalse((root / "corners" / RID / "plb_b1m" / "submit-error.txt").exists())
            with mock.patch.object(RE, "THIS_DIR", root), \
                 mock.patch.object(RE.CB, "check_environment", return_value=(PDK, PARAMS, 0)), \
                 contextlib.redirect_stdout(io.StringIO()):
                rc = RE.main(["--render", RID, "--candidates", "1"])
            self.assertEqual(rc, 0)
            record = (root / "records" / f"{RID}.md").read_text()
        rows = {ln.split("|")[1].strip().strip("`"): ln for ln in record.splitlines()
                if ln.startswith("    | `plb_")}
        self.assertEqual(set(rows), {"plb_st", "plb_b1m"})
        self.assertRegex(rows["plb_st"], r"\| 0 \| 0 \| 0 \| 0 \| 0 \| 0 \| `submit-error` \| `submit-error` \|$")
        self.assertRegex(rows["plb_b1m"], r"\| 1 \| 1 \| 0 \| 0 \| 0 \| 0 \| `pass` \| `j1` \|$")
        errors = [ln for ln in record.splitlines() if "ERROR:" in ln]
        self.assertEqual(len(errors), 1)
        self.assertIn("ERROR: '\"failed\"\\n'", errors[0])

    def test_reader_decodes_a_present_empty_corners_list_and_never_an_error_document(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            for bench, report in (("plb_st", {"status": "pass_partial", "corners": []}),
                                  ("plb_b1m", {"error": "failed"})):
                (base / bench).mkdir()
                (base / bench / "report.json").write_text(json.dumps(report))
            (base / "plb_b1m" / "submit-error.txt").write_text('"failed"\n')
            before = sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())
            res = RE.load_saved(RID, base_dir=base)
            after = sorted(p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file())
        self.assertEqual(after, before)
        self.assertEqual(set(res), {"plb_st", "plb_b1m"})
        self.assertEqual((res["plb_st"].status, res["plb_st"].values, res["plb_st"].outcome),
                         ("pass_partial", {}, {}))
        self.assertEqual((res["plb_b1m"].status, res["plb_b1m"].error), ("submit-error", '"failed"\n'))


class RenderOnlyGuard(unittest.TestCase):
    def test_render_only_refuses_empty_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            old_this, RE.THIS_DIR = RE.THIS_DIR, Path(td)
            try:
                rc = RE.render_only(None, BY_N[1], RID, PARAMS)
            finally:
                RE.THIS_DIR = old_this
            self.assertEqual(rc, 2)
            self.assertFalse((Path(td) / "records" / f"{RID}.md").exists())


class RetabGuard(unittest.TestCase):
    def test_retabulate_refuses_empty_source_and_writes_no_record(self):
        # --retab-src naming a record with neither a manifest nor a run dir:
        # no progc_* reports anywhere, so the retabulation must return 2 and
        # write no record (write_once is append-only; an empty one could
        # never be corrected in place).
        with tempfile.TemporaryDirectory() as td:
            old_this, RE.THIS_DIR = RE.THIS_DIR, Path(td)
            try:
                # the CLI environment preflight (klt on PATH, PDK, parameter file) is
                # cell-breakdown-model's check_environment, reached through the facade's CB
                with mock.patch.object(RE.CB.P, "resolve_pdk", return_value=None), \
                     mock.patch.object(RE.CB.shutil, "which", return_value="/usr/bin/true"), \
                     contextlib.redirect_stderr(io.StringIO()) as err:
                    rc = RE.main(["--retabulate", "--candidates", "1", "--retab-src", RID])
            finally:
                RE.THIS_DIR = old_this
            self.assertEqual(rc, 2)
            self.assertEqual(list((Path(td) / "records").glob("*.md")), [])
            self.assertIn(f"no saved progc_* reports for {RID}", err.getvalue())


if __name__ == "__main__":
    unittest.main()
