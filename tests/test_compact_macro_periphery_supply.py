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


def load_supply():
    spec = importlib.util.spec_from_file_location("periphery_supply", BLOCK / "supply.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipIf(db is None, "klayout or scipy is not installed")
class GateArea(unittest.TestCase):
    """The gate area on a named net, found through the hierarchy of the committed netlists."""

    def setUp(self):
        self.supply = load_supply()

    def area(self, nets):
        ports, _ = self.supply.netlist_cards(self.supply.TOP)
        return self.supply.gate_area(self.supply.TOP, ports, set(nets), [0.0, 0.0])

    def test_the_top_cells_internal_nets_are_followed_into_its_children(self):
        for net in self.supply.BROADCAST:
            self.assertGreater(self.area([net]), 0.0, net)

    def test_a_childs_internal_net_is_not_a_top_net(self):
        self.assertEqual(self.area(["no_such_net"]), 0.0)


@unittest.skipIf(db is None, "klayout or scipy is not installed")
class RequiredSizes(unittest.TestCase):
    """The width and cut count asked of an element over its DC limit."""

    def test_only_elements_over_the_limit_are_sized_for_their_worst_mode(self):
        supply = load_supply()

        class Elements:
            kinds = [("m4", 4.0), ("v2", None), ("m4", 4.0)]

        found = {}
        for current in ([4.5, 0.1, 1.0], [2.0, 0.3, 1.0]):
            supply.require_sizes(Elements, current, ["sense"] * 3, found)
        self.assertEqual(supply.required_sizes(found), [
            {"block": "sense", "layer": "m4", "current_ma": 4.5, "elements_over": 1,
             "width_um": 4.0, "required_width_um": 11.2},
            {"block": "sense", "layer": "v2", "current_ma": 0.3, "elements_over": 1, "required_cuts": 3},
        ])


@unittest.skipIf(db is None, "klayout or scipy is not installed")
class KnownNetwork(unittest.TestCase):
    """A pin on Metal2, a 100 x 2 um wire, a via cut, then a 50 x 2 um Metal3 wire to a device tap."""

    def setUp(self):
        self.supply = load_supply()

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
