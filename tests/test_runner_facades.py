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
import gzip
import io
import os
import sys
import tempfile
import unittest
from argparse import Namespace
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness import pdk as P  # noqa: E402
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


class DeckRunnerStaging(unittest.TestCase):
    def test_deferred_run_submits_each_staged_request_once(self):
        try:
            pdk = P.resolve_pdk()
        except P.PDKNotFoundError as exc:
            self.skipTest(str(exc))

        cases = (
            ("breakdown-detect", "sig_bl", ("",)),
            ("run3-test-path", "pad_leak", ("",)),
            ("run3-pad-source-cell", "pad_mc_end", ("_typical", "_ff", "_ss", "_fs", "_sf")),
        )
        for experiment, deck, suffixes in cases:
            with self.subTest(experiment=experiment), mock.patch.dict(sys.modules), \
                    mock.patch.dict(os.environ), tempfile.TemporaryDirectory() as tmp:
                mod = load_module(ROOT / "sim" / experiment / "run_experiment.py",
                                  "staging_" + experiment.replace("-", "_"))
                exp = Path(tmp)
                args = Namespace(resume=None, only=deck, workers=1, note=None, defer=True)
                extra = (mod.M.breakdown_params(),) if experiment == "run3-pad-source-cell" else ()
                with mock.patch.object(mod, "THIS_DIR", exp), redirect_stdout(io.StringIO()), \
                        mock.patch.object(mod.K, "run_klt", return_value=({"status": "pass"}, None)) as submit:
                    self.assertEqual(mod.run(pdk, *extra, args), 0)

                staged = list((exp / "corners").glob(f"*/{deck}/request*.json"))
                self.assertCountEqual([path.name for path in staged], [f"request{sfx}.json" for sfx in suffixes])
                self.assertCountEqual([call.args[0] for call in submit.call_args_list], staged)
                self.assertFalse((exp / "records").exists())

    def test_single_request_resume_retries_a_backup_and_reuses_the_gzip(self):
        try:
            pdk = P.resolve_pdk()
        except P.PDKNotFoundError as exc:
            self.skipTest(str(exc))

        cases = (
            ("breakdown-detect", "sig_bl"),
            ("run3-test-path", "pad_leak"),
            ("run3-pad-source-cell", "pad_end"),
        )
        report = {"status": "pass", "corners": [{"corner_id": "typical/27C", "status": "pass"}]}
        for experiment, deck in cases:
            with self.subTest(experiment=experiment), mock.patch.dict(sys.modules), \
                    mock.patch.dict(os.environ), tempfile.TemporaryDirectory() as tmp:
                mod = load_module(ROOT / "sim" / experiment / "run_experiment.py",
                                  "resume_" + experiment.replace("-", "_"))
                exp = Path(tmp)
                args = Namespace(resume=None, only=deck, workers=1, note=None, defer=True)
                extra = (mod.M.breakdown_params(),) if experiment == "run3-pad-source-cell" else ()
                with mock.patch.object(mod, "THIS_DIR", exp), redirect_stdout(io.StringIO()), \
                        redirect_stderr(io.StringIO()) as err, \
                        mock.patch.object(mod.K, "run_klt", return_value=(report, None)) as fleet:
                    self.assertEqual(mod.run(pdk, *extra, args), 0)
                    fleet.assert_called_once()
                    plain, = (exp / "corners").glob(f"*/{deck}/report.json")
                    args.resume = plain.parent.parent.name
                    backup = plain.with_name("report_backup.json")
                    plain.rename(backup)

                    fleet.reset_mock()
                    self.assertEqual(mod.run(pdk, *extra, args), 0)
                    fleet.assert_called_once()
                    self.assertEqual(fleet.call_args.args[0], plain.with_name("request.json"))
                    self.assertTrue(plain.is_file())
                    self.assertIn("report_backup.json", err.getvalue())

                    compressed = plain.with_suffix(".json.gz")
                    original = gzip.compress(plain.read_bytes(), mtime=0)
                    compressed.write_bytes(original)
                    plain.unlink()
                    backup.write_text("an unreadable backup")

                    fleet.reset_mock()
                    self.assertEqual(mod.run(pdk, *extra, args), 0)
                    fleet.assert_not_called()
                    self.assertEqual(compressed.read_bytes(), original)
                    self.assertEqual(backup.read_text(), "an unreadable backup")
                    self.assertFalse(plain.exists())


if __name__ == "__main__":
    unittest.main()
