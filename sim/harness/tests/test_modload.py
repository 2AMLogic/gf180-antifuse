"""Targeted tests for sim/harness/modload.py.  Run:

    python3 -m unittest discover -s sim/harness/tests
"""

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))
from harness.modload import facade_hooks, load_module  # noqa: E402


class LoadModule(unittest.TestCase):
    def _write(self, text):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = Path(d.name) / "m.py"
        p.write_text(text)
        return p

    def test_loads_and_registers(self):
        mod = load_module(self._write("X = 7\n"), "modload_probe_a")
        self.addCleanup(sys.modules.pop, "modload_probe_a", None)
        self.assertEqual(mod.X, 7)
        self.assertIs(sys.modules["modload_probe_a"], mod)

    def test_registered_before_exec(self):
        mod = load_module(self._write("import sys\nSELF = sys.modules[__name__]\n"), "modload_probe_b")
        self.addCleanup(sys.modules.pop, "modload_probe_b", None)
        self.assertIs(mod.SELF, mod)

    def test_missing_file_raises(self):
        with self.assertRaises(FileNotFoundError):
            load_module(HERE / "nope.py", "modload_probe_c")


class FacadeHooks(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)

        def source(name, text):
            p = Path(d.name) / f"{name}.py"
            p.write_text(text)
            self.addCleanup(sys.modules.pop, f"modload_facade_{name}", None)
            return load_module(p, f"modload_facade_{name}")

        self.first = source("first", "X = ['first']\nSHARED = 'first'\nSTATE = {}\n_PRI = 1\n")
        self.second = source("second", "Y = ['second']\nSHARED = 'second'\n")
        self.ns = {"__name__": "facade_probe_caller"}
        self.ns["__getattr__"], self.ns["__dir__"] = facade_hooks(self.ns, self.first, self.second)

    def _dir(self):
        return self.ns["__dir__"]()

    def _get(self, name):
        return self.ns["__getattr__"](name)

    def test_dir_is_sorted_and_advertises_the_namespace_plus_every_public_source_name(self):
        want = set(self.ns) | {"SHARED", "STATE", "X", "Y"}
        self.assertEqual(self._dir(), sorted(want))
        self.assertNotIn("_PRI", self._dir())

    def test_a_name_bound_after_the_call_is_seen_by_dir(self):
        self.assertNotIn("LATE", self._dir())
        self.ns["LATE"] = 1
        self.assertIn("LATE", self._dir())

    def test_lookups_read_through_to_the_live_source_objects(self):
        self.first.STATE["armed"] = True
        self.first.X = ["rebound"]
        self.first.ADDED = 3
        self.assertIs(self._get("STATE"), self.first.STATE)
        self.assertEqual(self._get("STATE"), {"armed": True})
        self.assertIs(self._get("X"), self.first.X)
        self.assertEqual(self._get("ADDED"), 3)

    def test_the_first_source_defining_a_name_wins(self):
        self.assertEqual(self._get("SHARED"), "first")
        self.assertIs(self._get("Y"), self.second.Y)

    def test_a_missing_name_raises_naming_the_calling_module(self):
        with self.assertRaisesRegex(AttributeError, "module 'facade_probe_caller' has no attribute 'nope'"):
            self._get("nope")


if __name__ == "__main__":
    unittest.main()
