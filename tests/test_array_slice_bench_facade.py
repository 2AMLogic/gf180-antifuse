"""Facade introspection tests for sim/array-slice-bench (issues #517, #690).

The #517 split moved the grading and aggregation library into model.py and
the Markdown/CSV renderers into render.py, leaving run_bench.py as the CLI
facade re-exporting both. #690 finished that: the facade re-exports the
library surface through a module ``__getattr__`` / ``__dir__`` pair ONLY --
the CLI qualifies its own calls ``M.*`` / ``RENDER.*`` and re-binds nothing
eagerly -- and render.py reads model.py's thresholds and aggregation through
``M.*`` instead of re-binding them. These tests pin the names the facade
must keep listed, that the former eager re-bindings stay gone, the
parameters #690 dropped, that fullband.py shares -- not re-declares -- the
selected-path thresholds from model.py and ``REGION_NAME`` / ``BAND_ORDER``
/ the number formatter from render.py, and that the split retired the
mutable module-global ``_CELLS`` cache and the unused ``per_slice_summary``
plumbing. The ``dir()``/``__getattr__`` mechanism is tested once in
sim/harness/tests/test_modload.py and its binding to every runner in
tests/test_runner_facades.py. unittest; also runs under pytest. No
simulator is invoked.
"""
import inspect
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

ASB = ROOT / "sim" / "array-slice-bench"


def _load():
    return load_module(ASB / "run_bench.py", "asb_facade_run_bench")


RB = _load()

# The sibling names the CLI re-bound eagerly before #690, by the sibling that
# defines them: each must still resolve, now read through the facade.
EAGER_ALIASES = {
    "analyze": "M",
    "slice_section": "RENDER", "write_records": "RENDER", "slice_measurement_view": "RENDER",
    "_jobs_line": "RENDER", "fullband_record_body": "RENDER", "fullband_measurement_view": "RENDER",
    "fullband_csv": "RENDER",
}
# ...and the model.py names render.py re-bound at import before #690.
RENDER_EAGER_ALIASES = ("ETA_MIN", "RETURN_MIN", "BL_MIN", "PL_MAX", "ISO_MAX", "R_FIL", "region_tables")


class DirParity(unittest.TestCase):
    def test_dir_lists_reexported_library_names(self):
        d = dir(RB)
        self.assertIn("grade_corner", d)        # model.py's grading
        self.assertIn("load_netlist_cells", d)  # model.py's committed-cell map
        self.assertIn("region_tables", d)       # model.py's aggregation
        self.assertIn("fmt_e", d)               # render.py's number formatter
        self.assertIn("REGION_NAME", d)         # render.py's region names
        self.assertIn("slice_section", d)       # render.py's slice renderer

    def test_own_facade_names_stay_listed(self):
        for n in ("main", "run_full_band", "finish_full_band", "run_klt", "merge_reports",
                  "slim_payload", "write_report_and_digest", "git", "M", "RENDER",
                  "G", "B", "ES", "K", "R", "HERE", "REPO"):
            self.assertIn(n, dir(RB), n)

    def test_pre_split_names_still_resolve_through_the_facade(self):
        # the pre-split single file exposed these; library callers (and the
        # sim-level tests) keep resolving them on run_bench.
        for n in ("ETA_MIN", "RETURN_MIN", "BL_MIN", "PL_MAX", "ISO_MAX", "R_FIL",
                  "sub_combo", "grade_corner", "analyze", "region_tables",
                  "REGION_NAME", "fmt_e", "slice_section", "orientation_section",
                  "write_records", "_jobs_line"):
            self.assertTrue(hasattr(RB, n), n)


class NoEagerRebindings(unittest.TestCase):
    def test_sibling_surface_is_read_through_not_rebound(self):
        self.assertEqual(len(EAGER_ALIASES), 8)
        for name, src in EAGER_ALIASES.items():
            with self.subTest(name=name):
                self.assertNotIn(name, vars(RB), f"{name} is eagerly re-bound again")
                # dir() advertises the public names only; _jobs_line resolves through __getattr__ alone
                self.assertEqual(name in dir(RB), not name.startswith("_"), name)
                self.assertIs(getattr(RB, name), getattr(getattr(RB, src), name))

    def test_render_py_reads_model_py_s_surface_through(self):
        for name in RENDER_EAGER_ALIASES:
            with self.subTest(name=name):
                self.assertNotIn(name, vars(RB.RENDER), f"render.py eagerly re-binds M.{name} again")


class DroppedParameters(unittest.TestCase):
    def test_unused_parameters_are_gone(self):
        for fn, params in ((RB.M.region_tables, ("per",)),
                           (RB.finish_full_band, ("F", "record_id", "clean", "now", "bands", "reports"))):
            with self.subTest(fn=fn.__name__):
                self.assertEqual(tuple(inspect.signature(fn).parameters), params)


class FullBandSharesTheLibrary(unittest.TestCase):
    """fullband.py must import the shared constants/formatter, not re-declare
    them (the duplicate declarations the split retired)."""

    @classmethod
    def setUpClass(cls):
        cls.F = load_module(ASB / "fullband.py", "asb_facade_fullband")
        # other test modules re-register the fixed sim_asb_* names, so compare
        # against the copies fullband.py actually bound, not RB's.
        cls.M = cls.F.ASB_M
        cls.R = cls.F.ASB_R

    def test_thresholds_are_model_py_s_objects(self):
        self.assertIs(self.F.ETA_MIN, self.M.ETA_MIN)
        self.assertIs(self.F.BL_MIN, self.M.BL_MIN)
        self.assertIs(self.F.RETURN_MIN, self.M.RETURN_MIN)
        self.assertEqual((self.F.ETA_MIN, self.F.BL_MIN, self.F.RETURN_MIN), (0.80, 0.98, 0.95))

    def test_region_name_and_formatter_are_render_py_s_objects(self):
        self.assertIs(self.F.REGION_NAME, self.R.REGION_NAME)
        self.assertIs(self.F.e, self.R.fmt_e)

    def test_band_order_is_render_py_s_object(self):
        self.assertIs(self.F.BAND_ORDER, self.R.BAND_ORDER)
        self.assertEqual(self.F.BAND_ORDER, ["I", "II", "III"])

    def test_fullband_still_owns_its_analysis_surface(self):
        for n in ("AnalysisError", "budget", "analyze_pgoff", "analyze_nat", "analyze_sel",
                  "budget_table", "pvt_table", "sel_table", "summary_lines"):
            self.assertTrue(hasattr(self.F, n), n)


class RetiredStateAndPlumbing(unittest.TestCase):
    def test_no_mutable_cell_cache_exists(self):
        self.assertFalse(hasattr(RB, "_CELLS"))
        self.assertFalse(hasattr(RB.M, "_CELLS"))
        self.assertNotIn("_CELLS", (ASB / "model.py").read_text())
        self.assertNotIn("_CELLS", (ASB / "render.py").read_text())

    def test_grade_corner_carries_the_sub_combination(self):
        # sub_combo's ("cap", "acc") now travels inside each graded corner,
        # so region_tables never needs a pre-populated slice-global cache.
        self.assertTrue("cells" in inspect.signature(RB.M.sub_combo).parameters)

    def test_write_records_drops_unused_per_slice_summary(self):
        params = inspect.signature(RB.write_records).parameters
        self.assertNotIn("per_slice_summary", params)
        for p in ("record_id", "sections", "clean", "now", "repo"):
            self.assertIn(p, params)

    def test_repo_is_a_parameter_not_a_frozen_constant(self):
        # the CLI passes its own REPO at call time; the library default only
        # serves standalone use.
        for fn in (RB.M.load_netlist_cells, RB.M.analyze, RB.RENDER.orientation_section, RB.RENDER.write_records):
            self.assertIn("repo", inspect.signature(fn).parameters, fn.__name__)


if __name__ == "__main__":
    unittest.main()
