"""Targeted tests for sim/harness/stats.py.  The exact values are what the three
per-experiment copies returned before they became this one function, so the
shared interval stays bit-identical to what the committed records were rendered
from.  Run:

    python3 -m unittest discover -s sim/harness/tests
"""

import ast
import hashlib
import math
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent
sys.path.insert(0, str(HERE.parent.parent))
from harness import stats as S  # noqa: E402
from harness.modload import load_module  # noqa: E402

#: The experiments whose model exposes the interval as its own ``wilson`` / ``CONF_Z``.
MODELS = ("compact-macro-yield", "programming-yield", "run3-pad-source-cell")
#: SHA-256 over both limits, as little-endian doubles, of every count k <= n <= 200 at the
#: default multiplier and at 1.0 and 2.575829: taken from each of the three per-experiment
#: copies (all three agreed) at the commit before they became this one function.
GRID_DIGEST = "a8971216bb5b42fbde9ef6efe7ad0035fd93d70a93cd460b6e24d0262ee9c3a4"


class Wilson(unittest.TestCase):
    def test_default_is_the_95_percent_two_sided_multiplier(self):
        self.assertEqual(S.CONF_Z, 1.959964)
        self.assertEqual(S.wilson.__defaults__, (S.CONF_Z,))
        self.assertEqual(S.wilson(60, 150), S.wilson(60, 150, S.CONF_Z))

    def test_values_are_bit_identical_to_the_per_experiment_copies(self):
        for (k, n), want in (((50, 100), (0.40383152963549296, 0.596168470364507)),
                             ((60, 150), (0.3250432068046245, 0.4799508421458083)),
                             ((3, 300), (0.003406618411240462, 0.02898349358180666)),
                             ((299, 300), (0.9813633061033494, 0.9994113422846503))):
            self.assertEqual(S.wilson(k, n), want, (k, n))

    def test_the_order_of_operations_is_pinned_over_a_grid(self):
        """A handful of values misses a reordering: ``h = z / d * sqrt(...)`` moves the last bits of
        6,208 of these 60,900 intervals and of none of the ten values this file pins one by one. A
        moved bit can re-render a committed record differently, so a deliberate change to the
        interval updates this digest in the same commit."""
        digest, count = hashlib.sha256(), 0
        for z in ((), (1.0,), (2.575829,)):
            for n in range(1, 201):
                for k in range(n + 1):
                    digest.update(struct.pack("<2d", *S.wilson(k, n, *z)))
                    count += 1
        self.assertEqual(count, 60_900)
        self.assertEqual(digest.hexdigest(), GRID_DIGEST)

    def test_no_successes_and_no_failures_are_clipped_to_the_unit_interval(self):
        self.assertEqual(S.wilson(0, 10), (0.0, 0.2775328030260577))
        self.assertEqual(S.wilson(150, 150), (0.9750297552478355, 1.0))
        self.assertEqual(S.wilson(900, 900), (0.9957498532031818, 1.0))
        # The lower limit at k = 0 is the rounding residue of c - h, not an exact zero: the
        # records were rendered from it, so it is pinned rather than tidied.
        self.assertEqual(S.wilson(0, 1000), (2.168404344971009e-19, 0.0038267585456940676))
        for n in range(1, 61):
            for k in range(n + 1):
                lo, hi = S.wilson(k, n)
                self.assertTrue(0.0 <= lo <= hi <= 1.0, (k, n))
                self.assertTrue(lo - 1e-12 <= k / n <= hi + 1e-12, (k, n))

    def test_an_empty_sample_has_no_interval(self):
        for k in (0, 5):
            lo, hi = S.wilson(k, 0)
            self.assertTrue(math.isnan(lo) and math.isnan(hi), k)

    def test_a_caller_supplied_multiplier_replaces_the_default(self):
        self.assertEqual(S.wilson(60, 150, 1.0), (0.3607894219245289, 0.4405350813867295))
        self.assertEqual(S.wilson(60, 150, z=2.575829), (0.3033196012533354, 0.5051521955779691))
        narrow, default, wide = S.wilson(60, 150, 1.0), S.wilson(60, 150), S.wilson(60, 150, 2.575829)
        self.assertTrue(wide[0] < default[0] < narrow[0] < narrow[1] < default[1] < wide[1])


class OneImplementation(unittest.TestCase):
    def test_every_model_exposes_the_shared_interval_and_constant(self):
        for experiment in MODELS:
            # patch.dict: a model registers its siblings under fixed names other tests compare against.
            with self.subTest(experiment=experiment), mock.patch.dict(sys.modules):
                M = load_module(REPO / "sim" / experiment / "model.py", "stats_probe_" + experiment.replace("-", "_"))
                self.assertIs(M.wilson, S.wilson)
                self.assertIs(M.CONF_Z, S.CONF_Z)
                self.assertIn("wilson", dir(M))
                self.assertIn("CONF_Z", dir(M))

    def test_the_wald_trial_count_keeps_its_formula_on_the_shared_constant(self):
        with mock.patch.dict(sys.modules):
            M = load_module(REPO / "sim" / "compact-macro-yield" / "model.py", "stats_probe_wald")
            self.assertIs(M.zero_failure_n.__defaults__[0], S.CONF_Z)
            self.assertEqual(M.zero_failure_n(0.9999), S.CONF_Z * S.CONF_Z * 0.9999 / (1 - 0.9999))
            self.assertEqual(M.zero_failure_n(0.99, 1.0), 0.99 / (1 - 0.99))

    def test_nothing_else_defines_the_interval_or_the_constant(self):
        """A second ``def wilson`` or ``CONF_Z = ...`` is the duplication this module removed."""
        own = HERE.parent / "stats.py"
        found = []
        for path in sorted((*REPO.glob("sim/**/*.py"), *REPO.glob("scripts/**/*.py"))):
            if path == own:
                continue
            for node in ast.walk(ast.parse(path.read_text(), filename=str(path))):
                targets = node.targets if isinstance(node, ast.Assign) else (
                    [node.target] if isinstance(node, (ast.AnnAssign, ast.AugAssign)) else [])
                names = {n.id for t in targets for n in ast.walk(t) if isinstance(n, ast.Name)}
                if (isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "wilson") \
                        or "CONF_Z" in names:
                    found.append(f"{path.relative_to(REPO).as_posix()}:{node.lineno}")
        self.assertEqual(found, [])


if __name__ == "__main__":
    unittest.main()
