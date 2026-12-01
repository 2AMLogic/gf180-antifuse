"""Import-smoke tests for the native_deck users no other test loads (issue #667).

layout/native_deck.py serves six scripts, but tests/test_guard_spacing_sweep.py
loads only two of them (the sweep's check.py and mechanism.py): the array
replay, the sweep runner and both native_lvs.py runners were loaded by nothing,
so a moved script or a renamed shared module broke them unnoticed. Each one is
loaded here in a fresh interpreter with klayout.db stubbed, as
tests/test_demo_legs.py stubs it for the generator. A subprocess per script is
what keeps the check honest: in the test process tests/test_native_deck.py
already puts layout/ on sys.path and leaves native_deck in sys.modules, and the
first script loaded would do the same for the rest, so a script whose own path
setup broke would still import. The stub and the sibling modules the runners
import by bare name (check, generate) never reach the test process either. No
klayout wheel and no PDK are needed: the scripts do their work under
`if __name__ == "__main__"`. Stdlib unittest; also runs under pytest.
"""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAYOUT = ROOT / "layout"
ARRAY = LAYOUT / "array_32x32"
DECK = LAYOUT / "native_deck.py"

SCRIPTS = (
    (ARRAY / "replay.py", None, ("digest", "load_gzip_json", "run", "scrub")),
    (ARRAY / "guard-spacing/sweep/sweep.py", None, ("digest", "load_gzip_json", "run", "scrub",
                                                     "write_gzip_json")),
    (ARRAY / "native_lvs.py", ARRAY, ("digest", "read_xref")),
    (LAYOUT / "demo_legs/native_lvs.py", None, ("digest", "read_xref")),
)

PROBE = """\
import sys
import types
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from harness.modload import load_module
for name in ("klayout", "klayout.db"):
    sys.modules.setdefault(name, types.ModuleType(name))
if sys.argv[3]:
    sys.path.insert(0, sys.argv[3])
script = load_module(sys.argv[2], "native_deck_import_smoke")
deck = sys.modules["native_deck"]
assert Path(deck.__file__).resolve() == Path(sys.argv[4]), deck.__file__
for name in sys.argv[5:]:
    assert getattr(script, name) is getattr(deck, name), name
"""


class NativeDeckImports(unittest.TestCase):
    def test_each_script_binds_its_native_deck_names_to_the_shared_module(self):
        """The second table column is the directory a script needs on sys.path before it
        loads: array_32x32/native_lvs.py imports its sibling check by bare name before it
        touches sys.path itself, and its launcher puts the script directory there."""
        for script, sibling_dir, names in SCRIPTS:
            with self.subTest(script=script.relative_to(ROOT).as_posix()):
                result = subprocess.run(
                    [sys.executable, "-I", "-B", "-c", PROBE, str(ROOT / "sim"), str(script),
                     str(sibling_dir or ""), str(DECK), *names],
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
