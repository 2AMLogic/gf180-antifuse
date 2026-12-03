"""Facade introspection tests for sim/cell-breakdown-model (issues #465, #688).

The #464 split moved the library surface into model.py + render.py and left
run_experiment.py as the CLI facade re-exporting both through a module
``__getattr__``. These tests pin the names the facade must keep listed (the
pre-split single file exposed all of them), that module state the
library mutates in place still reads through to the owning module, and
(#688) that render.py re-exports render_conv.py's surface through the same
``__getattr__`` / ``__dir__`` pair rather than by hand, plus the parameters
#688 dropped. The ``dir()``/``__getattr__`` mechanism is tested once in
sim/harness/tests/test_modload.py and its binding to every runner in
tests/test_runner_facades.py. unittest; also runs under pytest. No
simulator is invoked.
"""
import inspect
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402


def _load():
    return load_module(ROOT / "sim" / "cell-breakdown-model" / "run_experiment.py", "bdm_facade_run_experiment")


RE = _load()


class DirParity(unittest.TestCase):
    def test_dir_lists_reexported_library_names(self):
        d = dir(RE)
        self.assertIn("derive", d)             # model.py's, read by the CLI's smoke()
        self.assertIn("sensitivity_block", d)  # model.py's, called by the CLI
        self.assertIn("render_any", d)         # render.py's, called by the CLI
        self.assertIn("make_request", d)       # benches.py's, called by the CLI

    def test_own_facade_names_stay_listed(self):
        for n in ("main", "smoke", "run_klt", "KLT_CMD", "M", "BIAS", "DECKS", "RENDER"):
            self.assertIn(n, dir(RE), n)


class ReadThrough(unittest.TestCase):
    def test_read_bias_names_resolve_live(self):
        for name in ("ReadBias", "BIAS_SCENARIOS", "CHOSEN_C3_SCENARIO", "PFET06_RATING_V",
                     "JUNCTION_FWD_LIMIT_V", "CAP_RATING_C3_V", "bias_stats", "bias_voltages",
                     "render_bias_record"):
            with self.subTest(name=name):
                self.assertIn(name, dir(RE))
                with mock.patch.object(RE.BIAS, name, mock.sentinel.replacement):
                    self.assertIs(getattr(RE, name), mock.sentinel.replacement)

    def test_each_runner_uses_its_own_read_bias_study(self):
        with mock.patch.dict(sys.modules):
            second = _load()
        self.assertIsNot(RE.BIAS, second.BIAS)
        for runner in (RE, second):
            self.assertIs(runner.BIAS.M, runner.M)
            scenarios = inspect.signature(runner.body_bias).parameters["scenarios"].default
            self.assertIs(scenarios, runner.BIAS.BIAS_SCENARIOS)
            with mock.patch.object(runner.BIAS, "render_bias_record") as render:
                args = (None, None, "record", {runner.BIAS_BENCH: None}, {}, None, None)
                self.assertIs(runner.render_any(*args), render.return_value)
                render.assert_called_once_with(*args)

    def test_vbd_override_reads_through_facade(self):
        # `VBD_EBD_OVERRIDE` is armed in place in model.py (apply_vbd_case);
        # the facade must neither freeze it at load time nor hide it from dir().
        old = RE.M.VBD_EBD_OVERRIDE
        try:
            RE.M.VBD_EBD_OVERRIDE = 3.5
            self.assertIn("VBD_EBD_OVERRIDE", dir(RE))
            self.assertEqual(RE.VBD_EBD_OVERRIDE, 3.5)
        finally:
            RE.M.VBD_EBD_OVERRIDE = old
        self.assertEqual(RE.VBD_EBD_OVERRIDE, old)


class ConvRendererSurface(unittest.TestCase):
    """render.py re-exports render_conv.py's public surface through facade_hooks, not by
    hand (#688): every name stays listed and resolves on the renderer AND the runner,
    and none of them is bound eagerly in render.py's own namespace."""
    RENDER_CONV_NAMES = ("ORIGINAL_TRIGGER_RECORDS", "CELL_QUANTITIES", "conv_ok", "render_conv_record",
                         "render_conv_matrix", "render_control", "control_role", "render_attribution",
                         "render_opstart", "render_conv_trigger", "compare_decks", "render_conv_regression",
                         "render_device_limits", "render_prog_current")

    def test_render_conv_names_read_through_render_into_the_runner(self):
        # the renderer this runner holds (not sys.modules: later-collected test modules
        # re-register that name with their own copies)
        conv = RE.RENDER._CONV
        self.assertEqual(len(self.RENDER_CONV_NAMES), 14)
        for name in self.RENDER_CONV_NAMES:
            with self.subTest(name=name):
                self.assertNotIn(name, vars(RE.RENDER), f"{name} is eagerly re-bound in render.py")
                self.assertIn(name, dir(RE.RENDER))
                self.assertIn(name, dir(RE))
                self.assertIs(getattr(RE, name), getattr(conv, name))


class DroppedParameters(unittest.TestCase):
    """#688: the candidate and parameter objects the report decoders threaded through to
    corner_key (which read neither), geometry's candidate, and render_attribution's record id
    are gone; every caller reaches these through the facade."""

    def test_unused_parameters_are_gone(self):
        for fn, params in ((RE.corner_key, ("bench", "corner")),
                           (RE.collect, ("bench", "report", "err", "bench_dir")),
                           (RE.results_from_reports, ("rid", "benches", "base_dir")),
                           (RE.geometry, ("defaults", "sizing", "geom")),
                           (RE.render_attribution, ("a", "results"))):
            with self.subTest(fn=fn.__name__):
                self.assertEqual(tuple(inspect.signature(fn).parameters), params)


if __name__ == "__main__":
    unittest.main()
