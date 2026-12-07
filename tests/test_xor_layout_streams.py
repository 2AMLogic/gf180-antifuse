"""CLI regression tests for scripts/xor_layout_streams.py (unittest; also pytest).

The script needs the `klayout` Python module, which is not a dependency of the
test environment, so each case builds tiny GDS fixtures and runs the script as
a subprocess through `uv run --with klayout==0.30.14` (the version the script's
PEP-723 header pins). Cases skip with an explicit message when `uv` is absent.

Two false matches the earlier rounding-based verdict reported as "identical"
are pinned here: a one-database-unit sliver whose area rounds to 0.0 um2, and a
pair of streams whose database-unit ratio is not an integer.
"""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "xor_layout_streams.py"
UV = shutil.which("uv")
KLAYOUT = "klayout==0.30.14"

WRITE_GDS = r"""
import sys
import klayout.db as db
path, dbu = sys.argv[1], float(sys.argv[2])
boxes = [tuple(int(v) for v in b.split(",")) for b in sys.argv[3:]]
ly = db.Layout()
ly.dbu = dbu
top = ly.create_cell("TOP")
idx = ly.layer(55, 0)
for b in boxes:
    top.shapes(idx).insert(db.Box(*b))
ly.write(path)
"""


@unittest.skipUnless(UV, "uv not on PATH; cannot provide the klayout module")
class XorCliTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        (self.tmp / "orig").mkdir()
        (self.tmp / "new").mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, side, dbu, *boxes):
        subprocess.run(
            [UV, "run", "--no-project", "--with", KLAYOUT, "python", "-I", "-c",
             WRITE_GDS, str(self.tmp / side / "a.gds"), str(dbu), *boxes],
            check=True, capture_output=True, text=True)

    def xor(self):
        return subprocess.run(
            [UV, "run", "--no-project", "--script", str(SCRIPT),
             "--orig-root", str(self.tmp / "orig"),
             "--new-root", str(self.tmp / "new"), "a.gds"],
            capture_output=True, text=True)

    def test_identical_across_dbus_exits_zero(self):
        self.write("orig", 0.0005, "0,0,20,20")
        self.write("new", 0.001, "0,0,10,10")
        r = self.xor()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("identical on every layer", r.stderr)

    def test_one_dbu_sliver_is_a_difference(self):
        # 1 x 1 database unit at 0.0005 um is 2.5e-7 um2, which rounded to six
        # decimals to 0.0 and let the stream read as identical.
        self.write("orig", 0.0005, "0,0,20,20", "20,0,21,1")
        self.write("new", 0.001, "0,0,10,10")
        r = self.xor()
        self.assertEqual(r.returncode, 1, r.stderr)
        rec = json.loads(r.stdout)[0]
        layer = rec["differing_layers"][0]
        self.assertTrue(layer["differs"])
        self.assertEqual(layer["xor_polys"], 1)
        self.assertEqual(layer["xor_area_grid_units2"], 1)
        self.assertGreater(layer["xor_um2"], 0.0)

    def test_non_integral_dbu_ratio_uses_exact_common_grid(self):
        # 20 units at 0.002 um = 0.040 um; 10 units at 0.003 um = 0.030 um.
        # The old integer rounding of the 1.5 ratio called these identical.
        self.write("orig", 0.002, "0,0,20,20")
        self.write("new", 0.003, "0,0,10,10")
        r = self.xor()
        self.assertEqual(r.returncode, 1, r.stderr)
        rec = json.loads(r.stdout)[0]
        self.assertEqual(rec["grid_um"], 0.001)
        self.assertAlmostEqual(rec["differing_layers"][0]["xor_um2"], 0.0007, places=9)

    def test_non_integral_dbu_ratio_that_matches_is_identical(self):
        self.write("orig", 0.002, "0,0,15,15")
        self.write("new", 0.003, "0,0,10,10")
        r = self.xor()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_unrepresentable_dbu_is_rejected(self):
        self.write("orig", 0.0000005, "0,0,20,20")
        self.write("new", 0.001, "0,0,10,10")
        r = self.xor()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("picometres", r.stderr)
        self.assertEqual(r.stdout.strip(), "")


if __name__ == "__main__":
    unittest.main()
