"""supply.py's resistor network on geometry with a known answer (unittest; skips without klayout/scipy)."""
import importlib.util
import unittest
from pathlib import Path

try:
    import klayout.db as db
    import scipy  # noqa: F401
except ImportError:
    db = None

BLOCK = Path(__file__).resolve().parents[1] / "layout" / "compact_macro_periphery"


@unittest.skipIf(db is None, "klayout or scipy is not installed")
class KnownNetwork(unittest.TestCase):
    """A pin on Metal2, a 100 x 2 um wire, a via cut, then a 50 x 2 um Metal3 wire to a device tap."""

    def setUp(self):
        spec = importlib.util.spec_from_file_location("periphery_supply", BLOCK / "supply.py")
        self.supply = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.supply)

    def network(self, second_wire_x):
        boxes = {"m2": [(0, 0, 100000, 2000), (149000, 0, 150200, 1200)],
                 "m3": [(second_wire_x, 0, 150000, 2000)], "m4": [], "m5": []}
        cuts = {"v1": [(149500, 500, 149760, 760)], "v2": [(99000, 500, 99260, 760), (149000, 500, 149260, 760)],
                "v3": [], "v4": []}
        regions = {}
        for layer, found in {**boxes, **cuts, "m1": []}.items():
            regions[layer] = db.Region()
            for box in found:
                regions[layer].insert(db.Box(*box))
        return self.supply.Network(boxes, regions, ("m2", 0, 1000))

    def test_resistance_is_wires_and_vias_in_series(self):
        network = self.network(99000)
        (tap, _, _), = network.taps
        ohms = network.solve({tap: 1.0})[tap]
        rs, via = self.supply.R_SHEET, self.supply.R_VIA
        expected = rs["m2"] * 99.13 / 2 + via + rs["m3"] * 50.0 / 2 + via
        self.assertAlmostEqual(ohms, expected, delta=0.2)

    def test_an_open_rail_is_refused(self):
        with self.assertRaises((ValueError, TypeError)):
            self.network(120000)


if __name__ == "__main__":
    unittest.main()
