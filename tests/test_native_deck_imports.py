"""Import-smoke tests for every native_deck consumer (issues #667, #671).

Loading a script in a fresh interpreter checks its own sys.path setup before
another script can import and cache native_deck. Each consumer must bind the
helpers it uses to the corresponding objects in layout/native_deck.py. The
probe stubs klayout.db so these checks can also run without the wheel or PDK.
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
    (ARRAY / "guard-spacing/sweep/pex.py", None, ("digest", "run", "write_gzip_json")),
    (ARRAY / "density/build.py", None, ("digest",)),
    (LAYOUT / "array_core/check_matrix.py", LAYOUT / "array_core", ("digest", "run_klt_lvs")),
    (LAYOUT / "array_3x3/check.py", None, ("digest", "run_klt_lvs")),
    (LAYOUT / "demo_analog/check.py", None, ("run_klt_lvs",)),
    (LAYOUT / "demo_analog/generate.py", None, ("digest",)),
    (LAYOUT / "array_addressing/generate.py", None, ("mos_seed_params", "mos_terminals", "run_klt_seed")),
    (LAYOUT / "demo_legs/generate.py", None, ("digest", "mos_seed_params", "mos_terminals", "run_klt_seed")),
    (ARRAY / "replay.py", None, ("digest", "load_gzip_json", "run", "scrub")),
    (ARRAY / "guard-spacing/sweep/sweep.py", None, ("digest", "load_gzip_json", "run", "scrub",
                                                     "write_gzip_json")),
    (ARRAY / "guard-spacing/sweep/check.py", None, ("digest", "load_gzip_json")),
    (ARRAY / "guard-spacing/sweep/mechanism.py", None, ("run", "scrub", "write_gzip_json")),
    (ARRAY / "native_lvs.py", ARRAY, ("digest", "read_xref")),
    (LAYOUT / "demo_legs/native_lvs.py", None, ("RES_SHEET_OHM_PER_SQUARE", "cdl_line", "deck_dir", "digest", "read_xref",
                                                  "run_native_lvs", "write_summary")),
    (LAYOUT / "test_path/native_lvs.py", None, ("RES_SHEET_OHM_PER_SQUARE", "cdl_line", "deck_dir", "digest", "read_xref",
                                                 "run_native_lvs", "write_summary")),
    (LAYOUT / "run3_standalone/reference_cdl.py", LAYOUT / "run3_standalone", ("cdl_line",)),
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
        loads. Some runners import siblings by bare name, so their launchers
        supply the script directory."""
        for script, sibling_dir, names in SCRIPTS:
            with self.subTest(script=script.relative_to(ROOT).as_posix()):
                result = subprocess.run(
                    [sys.executable, "-I", "-B", "-c", PROBE, str(ROOT / "sim"), str(script),
                     str(sibling_dir or ""), str(DECK), *names],
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
