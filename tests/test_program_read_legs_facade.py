"""Facade introspection tests for sim/program-read-legs (issue #476).

run_experiment.py is the CLI facade over model.py + render.py, re-exporting
their surface through a module ``__getattr__`` (plus a subset eagerly at
import). These tests pin that the library names other scripts read and the
facade's own names (eagerly re-exported or defined here) stay listed. The
``dir()``/``__getattr__`` mechanism is tested once in
sim/harness/tests/test_modload.py and its binding to every runner in
tests/test_runner_facades.py. unittest; also runs under pytest. No
simulator is invoked.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402


def _load():
    return load_module(ROOT / "sim" / "program-read-legs" / "run_experiment.py", "prl_facade_run_experiment")


RE = _load()


class DirParity(unittest.TestCase):
    def test_dir_lists_reexported_library_names(self):
        d = dir(RE)
        self.assertIn("corner_label", d)   # model.py's, not eagerly re-exported
        self.assertIn("cp_lower", d)       # model.py's Clopper-Pearson lower bound
        self.assertIn("sci", d)            # render.py's number formatter

    def test_own_facade_names_stay_listed(self):
        for n in ("main", "run_klt", "run_mc", "WORK", "M", "RENDER", "B", "MC_N", "bench_defs"):
            self.assertIn(n, dir(RE), n)


if __name__ == "__main__":
    unittest.main()
