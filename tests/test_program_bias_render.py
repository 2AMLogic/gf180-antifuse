"""Tests for program-bias-scheme --render on a consumed (store-held) run (issue #356),
for the --retabulate empty-source refusal (issue #362), and for the convergence
table a submission error lands in (issue #717).

After the evidence store removes a run's in-tree sources, --render must (a) read
through run_dir_for_reading so the stored copy is fetched back, and (b) refuse to
write a record when no reports can be found anywhere: write_once is append-only,
so an empty-convergence record minted from a store/fetch miss could never be
corrected in place. The same refusal applies to --retabulate --retab-src naming
a source record with neither a manifest nor a run dir.

#717: render_pl's convergence table is cell-breakdown-model's
render_convergence_table, shared rather than copied -- the copy had drifted to a
nine-cell ERROR row under a ten-column header.
"""
import contextlib
import io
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
markdown_cells = load_module(ROOT / "scripts" / "check_markdown_tables.py", "check_markdown_tables").cells
BY_N = {c.n: c for c in RE.CHAR.CANDIDATES}
PARAMS, _ERR = RE.CB.CHECK.parse_params((RE.CB.BD_DIR / "breakdown_params.spice").read_text())
RID = "19700101-000000-nosuchrun"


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


class ConvergenceErrorRow(unittest.TestCase):
    """#717: a submission error in render_pl lands in cell-breakdown-model's shared table
    (``Description`` as its second header), so its ERROR row carries as many Markdown cells
    as the header -- ten, where the per-driver copy of the table rendered nine."""

    PDK = types.SimpleNamespace(variant="gf180mcuD", revision="test-revision-0000")

    def _render(self, *results):
        return RE.RENDER.render_pl(self.PDK, BY_N[1], RID, PARAMS, {r.bench: r for r in results}, None)

    def test_submission_error_row_has_the_header_cell_count(self):
        res = RE.CB.BenchResult(bench="plb_st", status="submit-error", remote=None, error="expected local | batch")
        lines = self._render(res).split("\n")
        header, = [ln for ln in lines if ln.strip().startswith("| Bench |")]
        row, = [ln for ln in lines if ln.strip().startswith("| `plb_st` |")]
        error, = [ln for ln in lines if "ERROR: " in ln]
        self.assertEqual(header.strip(), "| Bench | Description | Attempted | Pass | Timeout | Timestep | "
                                        "Missing | Other | klt | Job |")
        self.assertEqual(row.strip(), "| `plb_st` | PL-driven through ballast, selected cell, stock cell (no "
                                      "breakdown element) | 0 | 0 | 0 | 0 | 0 | 0 | `submit-error` | `submit-error` |")
        self.assertEqual([len(markdown_cells(ln.strip())) for ln in (header, row, error)], [10, 10, 10])
        self.assertEqual(error.strip(), r"| | ERROR: 'expected local \| batch' | | | | | | | | |")

    def test_table_and_execution_line_are_cell_breakdown_models(self):
        conv = RE.CB.RENDER._CONV
        self.assertIs(RE.CB.render_convergence_table, conv.render_convergence_table)
        self.assertIs(RE.CB.render_execution_line, conv.render_execution_line)
        self.assertNotIn("render_convergence_table", vars(RE.RENDER))
        self.assertNotIn("render_execution_line", vars(RE.RENDER))
        self.assertNotIn("render_convergence_table", vars(RE.M))

    def test_execution_bullet_comes_from_the_first_environment_bearing_bench(self):
        env = {"engine_version": "46", "models_lib_sha256": "abc123",
               "remote": {"runner_klt_version": "0.9", "client_klt_version": "0.9", "runner_compatibility": "ok"}}
        ok = RE.CB.BenchResult(bench="plb_st", status="pass", remote={"job_id": "j1"}, klt_env=env)
        text = self._render(ok)
        self.assertIn("- **Execution**: engine ngspice 46 on the batch fleet (runner klt 0.9, submitting "
                      "client 0.9, `runner_compatibility: ok`); models_lib sha256 `abc123`.", text)
        self.assertNotIn("ERROR: ", text)


if __name__ == "__main__":
    unittest.main()
