"""interface.py on damaged copies of the delivered streams (unittest; needs klayout, skips without).

Each case removes or adds geometry in one block and leaves every label in place. The other block's
metal overlaps the pin, so the check has to probe inside the damaged block to see the break.
"""
import importlib.util
import sys
import unittest
from pathlib import Path

try:
    import klayout.db as db
except ImportError:
    db = None

BLOCK = Path(__file__).resolve().parents[1] / "layout" / "compact_macro_periphery"
sys.path.insert(0, str(BLOCK.parent))


@unittest.skipIf(db is None, "klayout is not installed")
class DamagedInterface(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("periphery_interface_geometry", BLOCK / "interface.py")
        self.interface = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.interface)
        self.periphery = self.interface.read(self.interface.periphery_stream())
        self.bl_x = next(x for n, x, _, _ in self.interface.labels(self.periphery) if n == "BL_0")

    def cut(self, x0, y0, x1, y1):
        """Erase the periphery's own Metal2 in a window (its stubs are top-cell shapes)."""
        layer = self.periphery.layer(*self.interface.METALS["m2"])
        shapes = self.periphery.top_cell().shapes(layer)
        window = db.Region(db.Box(*(round(v * 1000) for v in (x0, y0, x1, y1))))
        region = db.Region(shapes)
        self.assertFalse((region & window).is_empty(), "nothing to cut")
        shapes.clear()
        shapes.insert(region - window)

    def assert_refused(self, message):
        with self.assertRaisesRegex(ValueError, message):
            self.interface.measure(periphery_layout=self.periphery)

    def test_cut_bit_line_stub(self):
        self.cut(self.bl_x - 0.5, -8.0, self.bl_x + 0.5, -7.0)
        self.assert_refused("periphery BL_0 is open")

    def test_deleted_substrate_return_stub(self):
        self.cut(-8.5, -15.5, -7.5, -2.0)
        self.assert_refused(r"no m2 at \(-8\.0, -15\.0\)|periphery VB is open")

    def test_duplicated_array_label(self):
        found = self.interface.labels(self.interface.read(self.interface.ARRAY))
        twice = found + [next(label for label in found if label[0] == "BL_0")]
        with self.assertRaisesRegex(ValueError, "BL_0"):
            self.interface.array_pins(twice)


if __name__ == "__main__":
    unittest.main()
