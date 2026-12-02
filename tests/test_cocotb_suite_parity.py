"""The N = 3 digital-top suite exposes exactly the N = 32 suite's 21 cases.

verification/cocotb/test_antifuse_digital_top_n3.py reuses the N = 32 suite
(bench, helpers and the cases that hold no N = 32 index) instead of editing it:
that file is a pinned input of the committed N = 32 SDF campaign. These checks
keep the two modules in step without importing cocotb.
"""
import ast
import hashlib
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COCOTB = ROOT / "verification/cocotb"
N32 = COCOTB / "test_antifuse_digital_top.py"
N3 = COCOTB / "test_antifuse_digital_top_n3.py"
CAMPAIGN = ROOT / "rtl/characterization/sdf-campaign.json"
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def _is_test(node):
    """`@cocotb.test` or `@cocotb.test()` (the suites use the call form)."""
    for decorator in node.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if (isinstance(target, ast.Name) and target.id == "test") or (
            isinstance(target, ast.Attribute) and target.attr == "test"
        ):
            return True
    return False


def decorated_tests(path):
    return {n.name for n in ast.parse(path.read_text()).body if isinstance(n, FUNCTIONS) and _is_test(n)}


def n3_cases():
    tree = ast.parse(N3.read_text())
    base = decorated_tests(N32)
    defined = {n.name for n in tree.body if isinstance(n, FUNCTIONS) and _is_test(n)}
    imported = set()
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == "test_antifuse_digital_top":
            imported |= {alias.name for alias in node.names} & base
    return defined, imported


class SuiteParity(unittest.TestCase):
    def test_same_case_names(self):
        defined, imported = n3_cases()
        self.assertEqual(defined | imported, decorated_tests(N32))

    def test_no_case_is_both_imported_and_redefined(self):
        defined, imported = n3_cases()
        self.assertFalse(defined & imported, sorted(defined & imported))

    def test_twenty_one_cases(self):
        self.assertEqual(len(decorated_tests(N32)), 21)

    def test_reused_suite_is_the_campaign_pinned_file(self):
        # The premise of importing rather than editing: the N = 32 suite is
        # hash-bound by the committed SDF campaign (rtl/characterization/report.py
        # verifies the same digest).
        pinned = json.loads(CAMPAIGN.read_text())["source_sha256"][N32.relative_to(ROOT).as_posix()]
        self.assertEqual(hashlib.sha256(N32.read_bytes()).hexdigest(), pinned)


if __name__ == "__main__":
    unittest.main()
