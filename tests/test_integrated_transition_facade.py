"""Facade and offline rendering tests for sim/integrated-transition (issues #524, #690).

render.py holds the Markdown/CSV renderers; run_bench.py is the CLI facade
re-exporting it through ``__getattr__`` / ``__dir__`` only -- the CLI
qualifies its own calls ``RENDER.*`` and re-binds nothing eagerly (#690).
The rendering test re-grades the committed report archives offline (no
simulator) and checks the rendered text is byte-identical to the committed
measurement files.
"""
import datetime as dt
import inspect
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402
from harness.tests.test_klt import REPORT_07, REPORT_09  # noqa: E402

IT = ROOT / "sim" / "integrated-transition"
RB = load_module(IT / "run_bench.py", "it_facade_run_bench")
RID = "20261016-054944-66fb0003"

# The render.py names the CLI re-bound eagerly before #690: each must still
# resolve, now read through the facade.
EAGER_ALIASES = {"summary_lines": "RENDER", "write_records": "RENDER"}


def _row_cells(line):
    """Cells of a GFM table row, split on unescaped pipes only."""
    parts = [p.strip() for p in re.split(r"(?<!\\)\|", line)]
    if line.lstrip().startswith("|"):
        parts = parts[1:]
    if line.rstrip().endswith("|") and not line.rstrip().endswith("\\|"):
        parts = parts[:-1]
    return parts


class Facade(unittest.TestCase):
    def test_dir_lists_render_and_facade_names(self):
        d = dir(RB)
        for n in ("table_armed", "csv_rows", "render_record", "render_measurement_md", "write_records",
                  "CHECKS", "STATEMENT", "main", "grade_slice", "compact", "RENDER"):
            self.assertIn(n, d, n)

    def test_dead_code_is_gone(self):
        self.assertFalse(hasattr(RB, "sub_name"))
        self.assertNotIn("report_paths", inspect.signature(RB.write_records).parameters)
        self.assertNotIn("hashlib", (IT / "run_bench.py").read_text())
        self.assertNotIn("defaultdict", (IT / "analyze.py").read_text())


class NoEagerRebindings(unittest.TestCase):
    def test_sibling_surface_is_read_through_not_rebound(self):
        self.assertEqual(len(EAGER_ALIASES), 2)
        for name, src in EAGER_ALIASES.items():
            with self.subTest(name=name):
                self.assertNotIn(name, vars(RB), f"{name} is eagerly re-bound again")
                self.assertIn(name, dir(RB))
                self.assertIs(getattr(RB, name), getattr(getattr(RB, src), name))

    def test_make_bench_stays_bound_directly(self):
        # analyze.py is not a facade_hooks source, so B = A.B is a real binding
        # the CLI needs (RB.B would not resolve through __getattr__).
        self.assertIs(RB.B, RB.A.B)


class DroppedParameters(unittest.TestCase):
    def test_unused_parameters_are_gone(self):
        self.assertEqual(tuple(inspect.signature(RB.A.stress_rows).parameters), ("corner", "d", "man"))


class TableShape(unittest.TestCase):
    def test_table_pulse_header_escapes_abs_value_pipes(self):
        header, delim = RB.table_pulse([])[:2]
        self.assertEqual(len(_row_cells(header)), len(_row_cells(delim)))
        self.assertEqual(header.count("max \\|avg\\| (A)"), 2)
        self.assertNotIn("max |avg|", header)

    def test_every_table_block_header_matches_its_delimiter_row(self):
        for name, lines in RB.build_blocks([], {}).items():
            with self.subTest(block=name):
                self.assertEqual(len(_row_cells(lines[0])), len(_row_cells(lines[1])))


class JobProvenance(unittest.TestCase):
    def test_partial_fleet_and_single_job_reports(self):
        for path, expected in (
            (REPORT_09, "45 units (pass 6, fail 0, error 39, inconclusive 0); 1 job(s) "
                        "`klt-sim-25aa612ecc7f` (aws-batch-fleet, c6i.4xlarge, spot, runner klt 0.9.0); engine ngspice 47"),
            (REPORT_07, "200 units (pass 200, fail 0, error 0, inconclusive 0); 1 job(s) "
                        "`klt-sim-09cbcd8c6b33` (aws-batch-fleet, c7i.8xlarge, spot, runner klt 0.7.0); engine ngspice 46"),
        ):
            with self.subTest(report=path):
                comp = RB.compact(json.loads(path.read_text()))
                self.assertEqual(RB.jobs_lines({"slice_i_ii": {("typical", "A"): comp}}),
                                 ["- `slice_i_ii` / `typical` / tier A: " + expected])

    def test_zero_jobs_keeps_coverage_and_engine(self):
        comp = RB.compact(json.loads(REPORT_09.read_text()))
        for remote in (None, {"fleet": [], "job_id": "unused"}, {"fleet": [None]}):
            with self.subTest(remote=remote):
                lines = RB.jobs_lines({"slice_i_ii": {("ss", "B"): {**comp, "remote": remote}}})
                self.assertEqual(lines, ["- `slice_i_ii` / `ss` / tier B: 45 units (pass 6, fail 0, error 39, "
                                         "inconclusive 0); 0 job(s) (details unavailable); engine ngspice 47"])


@unittest.skipUnless((IT / "reports" / RID).is_dir(), "committed report archives not staged")
class OfflineRender(unittest.TestCase):
    def test_regrade_renders_committed_measurements_byte_identical(self):
        comps = {sl: {(p, t): RB.load(IT / "reports" / RID / f"{sl}_{p}{'' if t == 'A' else '_x'}.report.json.gz")
                      for p in RB.B.PROCESS for t in RB.B.TIER_POINTS} for sl in RB.B.SLICE_CELLS}
        rows, stress, bad = [], {}, 0
        for sl, c in comps.items():
            r, st, b, _ = RB.grade_slice(sl, c)
            rows += r
            RB.A.merge_stress(stress, st)
            bad += b
        blocks = RB.build_blocks(rows, stress)
        meas = ROOT / "measurements" / "integrated-transition"
        self.assertEqual(RB.render_measurement_md(RID, blocks), (meas / f"{RID}.md").read_text())
        self.assertEqual("\n".join(RB.csv_rows(rows)) + "\n", (meas / f"{RID}.csv").read_text())
        n_units = sum(len(c["points"]) for cs in comps.values() for c in cs.values())
        rec = RB.render_record(RID, blocks, n_units, len(rows), bad, True,
                               dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc), "0" * 12, comps)
        self.assertIn(f"# Record {RID}", rec)
        saved = (IT / "records" / f"{RID}.md").read_text()
        self.assertEqual([line for line in rec.splitlines() if " job(s) " in line],
                         [line for line in saved.splitlines() if " job(s) " in line])
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            RB.write_records(RID, rows, stress, comps, bad, True, dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc),
                             "0" * 12, repo=td, here=td / "sim")
            self.assertEqual((td / "sim" / "records" / f"{RID}.md").read_text(), rec)


if __name__ == "__main__":
    unittest.main()
