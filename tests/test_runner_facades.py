"""Binding check for the runners that re-export their siblings through
``harness.modload.facade_hooks``.

The mechanism itself -- sorted ``dir()``, the live namespace, live read-through,
first-source precedence, the ``AttributeError`` text -- is tested once in
sim/harness/tests/test_modload.py. This file pins that each runner is actually
*bound* to it with the right sources: a runner that regresses to a hand-rolled
``__dir__`` or drops a source from its ``facade_hooks(...)`` call fails here,
for its own row only. A new runner adds one row; it does not copy the block.
Each row is (runner, path under the repo, source attribute names bound into its
``facade_hooks(...)`` call).

The same table pins that a runner re-binds nothing eagerly off its sources
(``X = M.X`` at module level): a runner is to qualify its own calls ``M.X`` /
``RENDER.X`` and leave the bare name to the live ``__getattr__``. Checked on
the parsed source, so it holds for every runner whether or not it loads.

Every load runs under ``patch.dict(sys.modules)``: the runners and their
siblings register fixed names (``sim_cr_model`` & co.) and reuse them through
``sys.modules.get(...) or load_module(...)``, which sibling test modules then
compare against references captured at import time -- so nothing this file
loads may outlive its subTest.
"""
import ast
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

RUNNERS = (
    ("array-slice-bench", "sim/array-slice-bench/run_bench.py", ("M", "RENDER")),
    ("cell-breakdown-model", "sim/cell-breakdown-model/run_experiment.py", ("M", "BIAS", "DECKS", "RENDER")),
    ("demo-legs-post-layout", "sim/demo-legs-post-layout/run_experiment.py", ("M", "DECKS", "RENDER")),
    ("demo-pump-integration", "sim/demo-pump-integration/run_experiment.py", ("M", "DECKS", "RENDER")),
    ("klt-campaign", "sim/cell-device-characterization/klt/run_klt_campaign.py", ("M", "RENDER")),
    ("post-layout-campaign", "sim/cell-device-characterization/klt/post-layout/run_post_layout_campaign.py",
     ("M", "RENDER")),
    ("characterization-report", "sim/characterization-report/build_report.py", ("M", "LOADERS", "RENDER")),
    ("hv-pad-protection", "sim/hv-pad-protection/run_experiment.py", ("M", "RENDER")),
    ("integrated-transition", "sim/integrated-transition/run_bench.py", ("RENDER",)),
    ("program-bias-scheme", "sim/program-bias-scheme/run_experiment.py", ("M", "RENDER")),
    ("program-read-legs", "sim/program-read-legs/run_experiment.py", ("M", "RENDER")),
    ("programming-yield", "sim/programming-yield/run_experiment.py", ("M", "RENDER")),
    ("run3-pad-source-cell", "sim/run3-pad-source-cell/run_experiment.py", ("M", "DECKS", "RENDER")),
    ("run3-test-path", "sim/run3-test-path/run_experiment.py", ("M", "DECKS", "RENDER")),
    ("breakdown-detect", "sim/breakdown-detect/run_experiment.py", ("M", "DECKS", "RENDER")),
)


class RunnerFacades(unittest.TestCase):
    def test_every_public_source_name_is_listed_and_resolves(self):
        for runner, rel, sources in RUNNERS:
            with self.subTest(runner=runner), mock.patch.dict(sys.modules):
                mod = load_module(ROOT / rel, "runner_facades_" + runner.replace("-", "_"))
                listed = dir(mod)
                for src in sources:
                    for name in dir(getattr(mod, src)):
                        if name.startswith("_"):
                            continue
                        self.assertIn(name, listed, f"{runner}.{name}")
                        self.assertTrue(hasattr(mod, name), f"{runner}.{name}")

    def test_no_eager_sibling_rebindings(self):
        """An eager ``X = M.X`` copies the reference at import time, so a later rebind in
        the source (a test's ``mock.patch.object``, a state the library swaps in place)
        never reaches the runner's own name, and the runner's namespace entry shadows the
        live lookup on every ``getattr``. Each runner's own row fails; the others pass."""
        for runner, rel, sources in RUNNERS:
            with self.subTest(runner=runner):
                tree = ast.parse((ROOT / rel).read_text(), filename=rel)
                eager = []
                for node in tree.body:
                    targets = node.targets if isinstance(node, ast.Assign) else (
                        [node.target] if isinstance(node, ast.AnnAssign) and node.value is not None else [])
                    if not (isinstance(node, (ast.Assign, ast.AnnAssign)) and targets
                            and all(isinstance(t, ast.Name) for t in targets)):
                        continue
                    value = node.value
                    if isinstance(value, ast.Attribute) and isinstance(value.value, ast.Name) \
                            and value.value.id in sources:
                        eager.append(f"{node.lineno}: {' = '.join(t.id for t in targets)} = "
                                     f"{value.value.id}.{value.attr}")
                self.assertEqual(eager, [], f"{rel} re-binds off its facade sources: {eager}")


if __name__ == "__main__":
    unittest.main()
