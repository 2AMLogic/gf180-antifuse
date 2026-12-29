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
        expected = rs["m2"] * 99.13 / 2 + via + rs["m3"] * 50.0 / 2 + via + via    # v2, v2, v1
        self.assertAlmostEqual(ohms, expected, delta=0.2)

    def test_the_terminal_cut_carries_the_current_and_is_checked(self):
        network = self.network(99000)
        (tap, _, _), = network.taps
        volts = network.solve({tap: 1.0})
        current = abs(volts[network.a] - volts[network.b]) * network.g
        (cut,) = [c for c, (layer, _) in zip(current, network.kinds) if layer == "v1"]
        self.assertAlmostEqual(cut, 1.0, places=6)
        self.assertAlmostEqual(network.resistance([tap])[tap], volts[tap], places=6)

    def test_two_cuts_on_one_landing_share_one_load(self):
        boxes = {"m2": [(0, 0, 100000, 2000)], "m3": [], "m4": [], "m5": []}
        cuts = [(99000, 500, 99260, 760), (99520, 500, 99780, 760)]
        regions = {}
        for layer in ("m1", "m2", "m3", "m4", "m5", "v1", "v2", "v3", "v4"):
            regions[layer] = db.Region()
            for box in {"m1": [(98900, 400, 99900, 900)], "v1": cuts}.get(layer, boxes.get(layer, [])):
                regions[layer].insert(db.Box(*box))
        network = self.supply.Network(boxes, regions, ("m2", 0, 1000))
        (tap, _, _), = network.taps
        volts = network.solve({tap: 0.110})
        current = abs(volts[network.a] - volts[network.b]) * network.g
        each = [c for c, (layer, _) in zip(current, network.kinds) if layer == "v1"]
        self.assertEqual(len(each), 2)
        for value in each:
            self.assertAlmostEqual(value, 0.055, places=6)
        wire = self.supply.R_SHEET["m2"] * 99.13 / 2
        self.assertAlmostEqual(network.resistance([tap])[tap], wire + self.supply.R_VIA / 2, delta=0.2)

    def test_an_open_rail_is_refused(self):
        with self.assertRaises((ValueError, TypeError)):
            self.network(120000)


@unittest.skipIf(db is None, "klayout or scipy is not installed")
class WorstTap(unittest.TestCase):
    """A branched rail: ten taps at the end of one branch, one tap alone at the end of a longer one."""

    def test_a_concentrated_load_is_not_ranked_by_a_spread_one(self):
        supply = load_supply()
        boxes = {"m2": [(0, 0, 102000, 2000), (0, 0, 2000, 130000)], "m3": [], "m4": [], "m5": []}
        cuts = [(99000 + 300 * k, 500, 99260 + 300 * k, 760) for k in range(10)] + [(500, 129000, 760, 129260)]
        regions = {}
        for layer in ("m1", "m2", "m3", "m4", "m5", "v1", "v2", "v3", "v4"):
            regions[layer] = db.Region()
            for box in boxes.get(layer, cuts if layer == "v1" else []):
                regions[layer].insert(db.Box(*box))
        network = supply.Network(boxes, regions, ("m2", 1000, 1000))
        nodes = [n for n, _, _ in network.taps]
        (alone,) = [n for n, _, y in network.taps if y > 100]
        spread = network.solve({n: 1.0 / len(nodes) for n in nodes})
        self.assertNotEqual(max(nodes, key=lambda n: spread[n]), alone)
        resistance = network.resistance(nodes)
        self.assertEqual(supply.worst_tap(nodes, resistance, 1.0), alone)
        # exhaustive: no other placement of the load beside the spread one gives a higher voltage
        picked = supply.worst_tap(nodes, resistance, 1.0, spread)
        highest = {n: max((spread + network.solve({n: 1.0}))[nodes]) for n in nodes}
        self.assertAlmostEqual(highest[picked], max(highest.values()), places=6)


@unittest.skipIf(db is None, "klayout or scipy is not installed")
class Loads(unittest.TestCase):
    """Where a block's current is drawn, and what comes back on VSS."""

    def test_pinned_current_stays_at_its_terminals(self):
        supply = load_supply()
        drawn = {1: 0.0, 2: 0.0, 3: 0.0, 4: 0.0}
        supply.spread_load(drawn, list(drawn), 1.0, {1: 0.4, 2: 0.2})
        for node, value in {1: 0.5, 2: 0.3, 3: 0.1, 4: 0.1}.items():
            self.assertAlmostEqual(drawn[node], value)

    def test_vss_returns_every_sustained_load(self):
        supply = load_supply()
        groups = {k: {"peak": 1.0, "sustained": 1.0} for k in ("control", "decode")}
        loads = supply.load_groups({"broadcast_by_driver_ma": groups})
        total = {rail: sum(part["sustained"] * (supply.BITS if kind == "bl" else 1)
                           for kind, part in loads[rail].items()) for rail in loads}
        self.assertAlmostEqual(total["VSS"], total["VDD"] + total["VPP"])
        # the sense block returns its mirror legs; the cell legs go back through the selected word
        cell = supply.BITS * supply.SENSE_LEG_MA
        self.assertAlmostEqual(loads["VSS"]["cell"]["sustained"], cell)
        self.assertAlmostEqual(loads["VSS"]["sense"]["sustained"], loads["VDD"]["sense"]["sustained"] - cell)


@unittest.skipIf(db is None, "klayout or scipy is not installed")
class CommittedStream(unittest.TestCase):
    """Extraction and solving on the committed periphery stream."""

    def setUp(self):
        self.supply = load_supply()

    def network(self, rail, layout):
        nets, pins = self.supply.extract_nets(layout)
        boxes = {layer: self.supply.drawn_boxes(layout, self.supply.METALS[layer]) for layer in self.supply.WIRES}
        return self.supply.Network(boxes, nets[rail], pins[rail])

    def test_the_selected_words_clamp_carries_the_whole_cell_return(self):
        import numpy as np
        supply = self.supply
        layout = supply.read_layout()
        clamps = supply.clamp_sources(layout)            # before extraction flattens the hierarchy
        network = self.network("VSS", layout)
        supply.require_terminals("VSS", network)
        returns = supply.cell_returns(network, clamps)
        self.assertEqual(len({node for word in returns for node in word}), 2 * supply.WORDS)
        self.assertAlmostEqual(sum(returns[0].values()), supply.BITS * supply.SENSE_LEG_MA)
        unloaded = np.zeros(network.size)
        via1 = np.array([layer == "v1" for layer, _ in network.kinds])
        for word in (returns[0], returns[-1]):
            _, current, _ = supply.envelope(network, unloaded, [word])
            # each of the clamp's two terminal cuts carries half, and no other terminal cut carries any
            loaded = current[via1][current[via1] > 1e-6]
            np.testing.assert_allclose(loaded, [supply.CELL_RETURN_MA / 2] * 2, rtol=1e-6)
        # over several words the envelope holds each word's own branch, not their sum
        _, current, _ = supply.envelope(network, unloaded, [returns[0], returns[-1]])
        self.assertEqual(int((current[via1] > 1e-6).sum()), 4)
        self.assertAlmostEqual(float(current[via1].max()), supply.CELL_RETURN_MA / 2, places=6)

    def test_a_severed_supply_branch_is_refused(self):
        supply = self.supply
        layout = supply.read_layout()
        top = layout.cell(supply.TOP)
        pin, = [s.text for layer in ("m3",) for s in top.shapes(layout.layer(supply.METALS[layer][0], 10)).each()
                if s.is_text() and s.text.string == "VPP"]
        # the Via2 array joining the east VPP strip to the bus, at the far end of the bus from the pin
        shapes = top.shapes(layout.layer(*supply.METALS["v2"]))
        near = [s for s in shapes.each() if abs(s.bbox().center().y - pin.y) < 5000 and s.bbox().center().x > 0]
        east = max(s.bbox().center().x for s in near)
        cuts = [s for s in near if east - s.bbox().center().x < 5000]
        self.assertEqual(len(cuts), 18)
        for shape in cuts:
            shapes.erase(shape)
        network = self.network("VPP", layout)             # no floating tap: the lost ones are off the net
        with self.assertRaisesRegex(ValueError, "VPP: 1027 device terminals"):
            supply.require_terminals("VPP", network)

    def test_a_disconnected_capacitor_plate_is_refused(self):
        supply = self.supply
        layout = supply.read_layout()
        network = self.network("VPP", layout)
        supply.require_terminals("VPP", network)
        self.assertEqual(len(network.plates), len(supply.plate_ramp_ma()))
        flat = layout.cell(supply.TOP)
        plate = db.Region(flat.begin_shapes_rec(layout.layer(*supply.FUSETOP)))
        cuts = [s for s in flat.shapes(layout.layer(*supply.METALS["v4"])).each()
                if plate.merged().interacting(db.Region(s.bbox())).count()]
        def cuts_of(plate_node):
            x, y = next((x, y) for n, x, y in network.taps if n == plate_node)
            return sorted((s for s in cuts if abs(s.bbox().center().x / 1000 - x) < 3
                           and abs(s.bbox().center().y / 1000 - y) < 3), key=lambda s: s.bbox().center().x)

        first, second = cuts_of(network.plates[0]), cuts_of(network.plates[1])
        self.assertEqual((len(first), len(second)), (3, 3))
        v4 = flat.shapes(layout.layer(*supply.METALS["v4"]))
        # the middle cut of one plate: the two left are 1.6 um apart and still one electrode
        v4.erase(second[1])
        damaged = self.network("VPP", layout)
        supply.require_terminals("VPP", damaged)
        self.assertEqual(len(damaged.plates), 2)
        # and then every cut of the other: the surviving cuts must not count as two plates
        for shape in first:
            v4.erase(shape)
        with self.assertRaisesRegex(ValueError, "VPP: 1 capacitor top plates"):
            supply.require_terminals("VPP", self.network("VPP", layout))

    def test_a_disconnected_capacitor_bottom_plate_is_refused(self):
        supply = self.supply
        layout = supply.read_layout()
        cell, = [c for c in layout.each_cell() if c.name.split("$")[0] == "mim_5_10"]
        shapes = cell.shapes(layout.layer(*supply.METALS["v4"]))
        # the bottom plate's Via4, west of the plate
        cut, = [s for s in shapes.each() if s.bbox().center() == db.Point(-1300, 1000)]
        shapes.erase(cut)
        with self.assertRaisesRegex(ValueError, "VSS: 11 capacitor bottom plates"):
            supply.require_terminals("VSS", self.network("VSS", layout))


@unittest.skipIf(db is None, "klayout or scipy is not installed")
class InverseDiagonal(unittest.TestCase):
    """The driving-point resistances of a meshed network, against a dense inverse."""

    def test_selected_inversion_matches_a_dense_inverse(self):
        import numpy as np
        from scipy.sparse import coo_matrix
        from scipy.sparse.linalg import splu

        supply = load_supply()
        rng, side = np.random.default_rng(1), 12
        dense = np.zeros((side * side, side * side))
        for n in range(side * side):
            for m in ([n + 1] if n % side < side - 1 else []) + ([n + side] if n + side < side * side else []):
                g = rng.uniform(0.1, 10.0)
                dense[[n, m], [n, m]] += g
                dense[[n, m], [m, n]] -= g
        dense[0, 0] += 1.0                            # the tie to the pin
        factor = splu(coo_matrix(dense).tocsc(), permc_spec="MMD_AT_PLUS_A", diag_pivot_thresh=0.0,
                      options={"SymmetricMode": True})
        np.testing.assert_allclose(supply.inverse_diagonal(factor), np.diag(np.linalg.inv(dense)), rtol=1e-9)


@unittest.skipIf(db is None, "klayout or scipy is not installed")
class Margins(unittest.TestCase):
    """A value just over a limit or budget never rounds up to a pass."""

    def test_just_over_each_boundary_is_below_one(self):
        supply = load_supply()
        for limit in (30.0, 50.0, 75.0, 100.0, supply.I_VIA_DC * supply.EM_DERATE,
                      supply.J_DC["m4"] * supply.EM_DERATE):
            self.assertLess(supply.margin(limit, limit * (1 + 1e-9)), 1.0, limit)
            self.assertGreaterEqual(supply.margin(limit, limit), 1.0, limit)
        self.assertEqual(supply.margin(30.0, 30.10), 0.99)


if __name__ == "__main__":
    unittest.main()
