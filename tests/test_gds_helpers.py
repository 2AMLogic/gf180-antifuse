"""Tests for layout/gds_helpers.py, the shared KLayout helpers behind the
scripts that draw, diff and probe the GF180 layouts (issues #683, #839).

The array_addressing, demo_legs and demo_analog generators, the addressed-array
composer and probe, the array_core matrix router and connectivity probe each
carried a private copy of these until this module. Two check_stream copies had
lost the per-mask XOR diagnostic, the matrix router's wire had lost its
orthogonality guard, and no copy had a test. Issue #839 moved the Dualgate
enclosure of the 6.0 V poly resistor leaf from two generator wrappers into
``add_leaf``. The tests here need the real klayout.db wheel and skip without
it, so `python3 -I -m unittest discover -s tests` stays green on a host with
only the standalone binary; the empty stub tests/test_demo_legs.py leaves in
sys.modules on such a host does not count as the wheel. Run them under `uv run
--no-project --with klayout==0.30.13 python -m unittest tests/test_gds_helpers.py`.
Issue #844: ``swap_texts`` is the one exchange of two pin labels behind the
test_path, demo_analog and demo_legs LVS controls, which had rolled it in two
record orders; tests/test_native_deck.py binds each control's stream to the
digest its evidence records.
Issue #894: ``import_cell`` and ``place_bbox_origin`` are the one cell-tree
import and bounding-box-origin placement behind the antifuse_macro and
run3_standalone generators, which each kept a copy.
Issue #897: ``read_subcell_pins`` and the 5 nm ``snap_grid`` behind it are the
one placed-pin lookup of the antifuse_macro and run3_standalone routers, which
each kept a copy of both.
Issue #944: ``OrthogonalEmitter`` and ``escape_array_pins`` are the one
geometry emitter and array-pin escape of the same two routers, which each kept
a copy of both. The escape returns (side, x, y, width) in the parent frame.
Issue #967: ``route_select_channels`` and ``connect_arr_to_m5_trunk`` are the
one select-channel router and array-pin-to-trunk hookup that follow the
escape, which the same two routers each kept a copy of.
Issue #968: ``metal_stack_graph`` reads a caller-owned DeepShapeStore and a
slice of the stack for the antifuse_macro and run3_standalone physical
verifiers, which each kept a copy of that registration, of the placed-pin
lookup ``placed_pins`` and of the open/short grouping ``opens_and_shorts``.
Issue #1016: ``gds_bytes`` is the one in-memory stream writer of the
compact-macro periphery and assembly generators, which each kept a copy of its
options and wrote a temporary file to read back.
Stdlib unittest; also runs under pytest.
"""
import contextlib
import gc
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LAYOUT = ROOT / "layout"
sys.path.insert(0, str(LAYOUT))
try:
    import klayout.db as db
except ImportError:
    db = None
KLAYOUT = getattr(db, "LayoutToNetlist", None)
BGNLIB, BGNSTR, BOUNDARY, XY, ENDEL = 0x01, 0x05, 0x08, 0x10, 0x11


def records(data):
    """(record type, data type, payload) of each GDS II record: four header bytes, then the payload."""
    offset = 0
    while offset < len(data):
        length, kind, datatype = struct.unpack(">HBB", data[offset:offset + 4])
        yield kind, datatype, data[offset + 4:offset + length]
        offset += length


def stream(items):
    return b"".join(struct.pack(">HBB", len(payload) + 4, kind, datatype) + payload
                    for kind, datatype, payload in items)


def timestamps(path):
    """Every time field of the library and structure records: year, month, day, hour, minute, second."""
    return [field for kind, _, payload in records(path.read_bytes()) if kind in (BGNLIB, BGNSTR)
            for field in struct.unpack(">12H", payload)]


def elements_swapped(data):
    """The stream with its first two drawing elements exchanged, a record order GDS II allows."""
    items = list(records(data))
    first, second = (i for i, (kind, _, _) in enumerate(items) if kind == BOUNDARY)
    first_end, second_end = [i for i, (kind, _, _) in enumerate(items) if kind == ENDEL][:2]
    return stream(items[:first] + items[second:second_end + 1] + items[first_end + 1:second]
                  + items[first:first_end + 1] + items[second_end + 1:])


@unittest.skipIf(KLAYOUT is None, "the klayout.db wheel is not installed")
class GdsHelpers(unittest.TestCase):
    def setUp(self):
        import gds_helpers
        self.helpers = gds_helpers
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.layout = db.Layout()
        self.layout.dbu = 0.001
        self.top = self.layout.create_cell("top")

    def boxes(self, layer):
        drawn = db.Region(self.top.shapes(self.layout.layer(layer, 0)))
        return drawn.count(), drawn.bbox()

    def drawn(self, layer):
        """(left, bottom, right, top) of each merged shape on (layer, 0) of the top cell, in database units."""
        return sorted((shape.bbox().left, shape.bbox().bottom, shape.bbox().right, shape.bbox().top)
                      for shape in db.Region(self.top.shapes(self.layout.layer(layer, 0))).merged().each())

    def array_cell(self, pins=(), drawing=(), texts=()):
        """An array cell outlined at (0, 0)-(20, 10) um. ``pins`` are (name, box) Metal5 islands
        labelled at their centre, ``drawing`` further (layer, box) shapes and ``texts`` bare
        (name, x, y) Metal5 pin labels."""
        cell = self.layout.create_cell("array")
        cell.shapes(self.layout.layer(0, 0)).insert(db.DBox(0, 0, 20, 10))
        for layer, (x0, y0, x1, y1) in drawing:
            cell.shapes(self.layout.layer(layer, 0)).insert(db.DBox(x0, y0, x1, y1))
        for name, (x0, y0, x1, y1) in pins:
            cell.shapes(self.layout.layer(81, 0)).insert(db.DBox(x0, y0, x1, y1))
            cell.shapes(self.layout.layer(81, 10)).insert(db.DText(name, (x0 + x1) / 2, (y0 + y1) / 2))
        for name, x, y in texts:
            cell.shapes(self.layout.layer(81, 10)).insert(db.DText(name, x, y))
        return cell

    def stream_of(self, name, boxes, text=None, master=False):
        """A stream of one top cell holding boxes on 34/0, an optional pin text and an optional spare master."""
        layout = db.Layout()
        layout.dbu = 0.001
        top = layout.create_cell("top")
        for box in boxes:
            top.shapes(layout.layer(34, 0)).insert(db.DBox(*box))
        if text:
            top.shapes(layout.layer(34, 10)).insert(db.DText(text, 0, 0))
        if master:
            layout.create_cell("extra")
        path = self.work / name
        self.helpers.write_gds(layout, path)
        return path

    def stack(self):
        """Metal1 and Metal2 joined by a Via1, a second Metal2 island over a lone Via1, a lone
        Metal1 pad, and a diffusion that reaches Metal1 only through a contact."""
        for layer, box in ((34, (0, 0, 2, 2)), (35, (0.9, 0.9, 1.1, 1.1)), (36, (0, 0, 2, 2)), (36, (5, 0, 7, 2)),
                           (34, (10, 0, 12, 2)), (33, (0.4, 0.4, 0.6, 0.6)), (22, (0, 0.5, 1, 1.5))):
            self.top.shapes(self.layout.layer(layer, 0)).insert(db.DBox(*box))

    def test_stack_is_the_gf180_five_metal_four_via_set(self):
        self.assertEqual(self.helpers.METALS, (34, 36, 42, 46, 81))
        self.assertEqual(self.helpers.VIAS, (35, 38, 40, 41))

    def test_wire_draws_the_centered_box_of_a_horizontal_segment_either_way_round(self):
        for x, end_x in ((10.0, 30.0), (30.0, 10.0)):
            with self.subTest(segment=(x, 20.0, end_x, 20.0)):
                self.top.clear_shapes()
                self.helpers.wire(self.layout, self.top, 42, x, 20.0, end_x, 20.0)
                self.assertEqual(self.boxes(42), (1, db.Box(9790, 19790, 30210, 20210)))

    def test_wire_draws_a_vertical_segment_and_a_square_at_the_width_given(self):
        self.helpers.wire(self.layout, self.top, 46, 5.0, 1.0, 5.0, 4.0)
        self.assertEqual(self.boxes(46), (1, db.Box(4790, 790, 5210, 4210)))
        self.helpers.wire(self.layout, self.top, 41, 5.0, 5.0, 5.0, 5.0, 0.26)
        self.assertEqual(self.boxes(41), (1, db.Box(4870, 4870, 5130, 5130)))

    def test_wire_rejects_a_diagonal_segment_and_draws_nothing(self):
        with self.assertRaisesRegex(ValueError, "orthogonal"):
            self.helpers.wire(self.layout, self.top, 42, 0.0, 0.0, 10.0, 10.0)
        self.assertTrue(self.top.shapes(self.layout.layer(42, 0)).is_empty())

    def test_via_keeps_the_same_cut_for_both_pad_widths(self):
        for kwargs, half_pad in (({}, 210), ({"width": 0.50}, 250)):
            with self.subTest(kwargs=kwargs):
                self.top.clear_shapes()
                self.helpers.via(self.layout, self.top, 36, 35, 1, 2, **kwargs)
                self.assertEqual(self.boxes(35), (1, db.Box(870, 1870, 1130, 2130)))
                self.assertEqual(self.boxes(36), (1, db.Box(1000 - half_pad, 2000 - half_pad,
                                                           1000 + half_pad, 2000 + half_pad)))

    def test_read_top_pins_can_clear_labels_and_preserves_child_labels(self):
        path = self.work / "pins.gds"
        child = self.layout.create_cell("child")
        child.shapes(self.layout.layer(34, 10)).insert(db.Text("internal", 0, 0))
        self.top.insert(db.CellInstArray(child.cell_index(), db.Trans()))
        self.top.shapes(self.layout.layer(34, 10)).insert(db.Text("A", 1000, 2000))
        self.top.shapes(self.layout.layer(81, 10)).insert(db.Text("B", -500, 250))
        self.helpers.write_gds(self.layout, path)
        for kwargs, remaining in (({}, 0), ({"clear": False}, 1)):
            with self.subTest(kwargs=kwargs):
                layout, top, pins = self.helpers.read_top_pins(path, "top", 0.001, **kwargs)
                self.assertEqual(pins, {"A": (34, 1, 2), "B": (81, -0.5, 0.25)})
                for metal in (34, 81):
                    self.assertEqual(top.shapes(layout.layer(metal, 10)).size(), remaining)
                self.assertEqual(layout.cell("child").shapes(layout.layer(34, 10)).size(), 1)

    def test_read_top_pins_checks_the_master_grid_name_and_duplicate_ports(self):
        path = self.stream_of("master.gds", [], text="A")
        for name, grid in (("other", 0.001), ("top", 0.0005)):
            with self.subTest(name=name, grid=grid), self.assertRaises(ValueError):
                self.helpers.read_top_pins(path, name, grid)
        for metal in (34, 81):
            self.top.shapes(self.layout.layer(metal, 10)).insert(db.Text("A", 0, 0))
        self.helpers.write_gds(self.layout, path)
        with self.assertRaisesRegex(ValueError, "Duplicate top port A"):
            self.helpers.read_top_pins(path, "top", 0.001)

    def test_net_leaves_cell_catches_a_parent_bridge_to_an_unlisted_pin(self):
        # Two pins of one placed macro, neither routed; a parent-level Metal2 box then joins them.
        for bridged in (False, True):
            with self.subTest(bridged=bridged):
                layout = db.Layout()
                layout.dbu = 0.001
                top, macro = layout.create_cell("top"), layout.create_cell("macro")
                metal2 = layout.layer(36, 0)
                for x in (0, 2):
                    macro.shapes(metal2).insert(db.DBox(x, 0, x + 1, 1))
                top.insert(db.DCellInstArray(macro.cell_index(), db.DTrans(db.DVector(10, 10))))
                if bridged:
                    top.shapes(metal2).insert(db.DBox(10.5, 10.2, 12.5, 10.8))
                store = db.DeepShapeStore()
                graph, conductors, _ = self.helpers.metal_stack_graph(layout, top, store=store, first=36)
                self.assertIs(
                    self.helpers.net_leaves_cell(graph, conductors[36], db.DPoint(10.2, 10.5), "macro"), bridged)
                with self.assertRaises(ValueError):
                    self.helpers.net_leaves_cell(graph, conductors[36], db.DPoint(50, 50), "macro")

    def test_snap_grid_rounds_to_the_nearest_5_nm_and_returns_a_float(self):
        self.assertEqual([self.helpers.snap_grid(v) for v in (1.002, 1.003, 1.007, 1.008, -0.501, 2)],
                         [1.0, 1.005, 1.005, 1.01, -0.5, 2.0])
        self.assertIs(type(self.helpers.snap_grid(2)), float)

    def test_read_subcell_pins_moves_each_direct_pin_text_by_the_placement_then_snaps_it(self):
        """A quarter turn and a 2 nm shift land (x, y) at (10.002 - y, 20 + x): the snap
        comes after the move. A name labelled on two layers keeps the later layer's
        position, which is the caller's layer order, not the label's."""
        block, inner = self.layout.create_cell("block"), self.layout.create_cell("inner")
        m2, m3, m5 = (self.layout.layer(metal, 10) for metal in (36, 42, 81))
        block.shapes(m2).insert(db.DText("CLK", 1.003, 2.007))
        block.shapes(m5).insert(db.DText("VDD", -0.501, 0.253))
        block.shapes(m5).insert(db.DText("CLK", 0.0, 0.0))
        block.shapes(m3).insert(db.DText("LEG", 1.0, 1.0))
        block.shapes(m2).insert(db.DBox(0, 0, 1, 1))
        block.shapes(self.layout.layer(36, 5)).insert(db.DText("LABEL", 1.0, 1.0))
        inner.shapes(m2).insert(db.DText("NESTED", 1.0, 1.0))
        block.insert(db.DCellInstArray(inner.cell_index(), db.DTrans()))
        placed = db.DTrans(db.DTrans.R90, db.DVector(10.002, 20.0))
        for layers, pins in (
            ((42,), {"LEG": (9.0, 21.0, 42)}),
            ((36, 42, 81), {"CLK": (10.0, 20.0, 81), "LEG": (9.0, 21.0, 42), "VDD": (9.75, 19.5, 81)}),
            ((81, 42, 36), {"CLK": (7.995, 21.005, 36), "LEG": (9.0, 21.0, 42), "VDD": (9.75, 19.5, 81)}),
        ):
            with self.subTest(layers=layers):
                self.assertEqual(self.helpers.read_subcell_pins(block, self.layout, placed, layers), pins)

    def test_swap_texts_renames_each_text_in_place_and_keeps_its_attributes(self):
        texts = self.layout.layer(46, 10)
        sized = db.Text("A", 1000, 2000)
        sized.size, sized.font = 7, 3
        self.top.shapes(texts).insert(sized).set_property("kind", "pin")
        self.top.shapes(texts).insert(db.Text("B", 3000, 4000))
        self.top.shapes(texts).insert(db.Text("C", 5000, 6000))
        self.top.shapes(self.layout.layer(46, 0)).insert(db.DBox(0, 0, 7000, 7000))
        self.top.shapes(self.layout.layer(81, 10)).insert(db.Text("A", 0, 0))
        self.helpers.swap_texts(self.top, texts, "A", "B")
        after = {(s.text.x, s.text.y): s for s in self.top.shapes(texts).each()}
        self.assertEqual(sorted((s.text.string, x, y) for (x, y), s in after.items()),
                         [("A", 3000, 4000), ("B", 1000, 2000), ("C", 5000, 6000)])
        self.assertEqual((after[1000, 2000].text.size, after[1000, 2000].text.font,
                          after[1000, 2000].property("kind")), (7, 3, "pin"))
        self.assertEqual((after[3000, 4000].text.size, after[3000, 4000].prop_id), (0, 0))
        self.assertEqual([s.text.string for s in self.top.shapes(self.layout.layer(81, 10)).each()], ["A"])

    def test_swap_texts_reinserts_fresh_texts_where_the_renaming_puts_them(self):
        texts = self.layout.layer(46, 10)
        sized = db.Text("A", 1000, 2000)
        sized.size = 7
        self.top.shapes(texts).insert(sized)
        self.top.shapes(texts).insert(db.Text("B", 3000, 4000))
        self.helpers.swap_texts(self.top, texts, "A", "B", reinsert=True)
        after = {(s.text.x, s.text.y): s for s in self.top.shapes(texts).each()}
        self.assertEqual(sorted((s.text.string, x, y) for (x, y), s in after.items()),
                         [("A", 3000, 4000), ("B", 1000, 2000)])
        self.assertEqual([s.text.size for s in after.values()], [0, 0])

    def test_swap_texts_names_the_layer_and_the_count_of_a_missing_or_duplicate_text(self):
        texts = self.layout.layer(46, 10)
        self.top.shapes(texts).insert(db.Text("A", 1000, 2000))
        with self.assertRaisesRegex(ValueError, "Expected one A and one B text on 46/10, found 1 and 0"):
            self.helpers.swap_texts(self.top, texts, "A", "B")
        self.top.shapes(texts).insert(db.Text("A", 3000, 4000))
        self.top.shapes(texts).insert(db.Text("B", 5000, 6000))
        with self.assertRaisesRegex(ValueError, "Expected one A and one B text on 46/10, found 2 and 1"):
            self.helpers.swap_texts(self.top, texts, "A", "B", reinsert=True)
        self.assertEqual(sorted((s.text.string, s.text.x) for s in self.top.shapes(texts).each()),
                         [("A", 1000), ("A", 3000), ("B", 5000)])

    def test_sort_instances_orders_by_y_then_x_and_keeps_properties(self):
        child = self.layout.create_cell("child")
        for x, y, label in ((-1, 2, "last"), (3, 0, "middle"), (1, 0, "first")):
            placed = self.top.insert(db.CellInstArray(child.cell_index(), db.Trans(x, y)))
            placed.set_property(1, label)
        self.helpers.sort_instances_yx(self.top)
        self.assertEqual([(i.trans.disp.x, i.trans.disp.y, i.property(1)) for i in self.top.each_inst()],
                         [(1, 0, "first"), (3, 0, "middle"), (-1, 2, "last")])

    def test_write_gds_leaves_every_timestamp_at_zero_and_keeps_or_sets_the_grid(self):
        self.helpers.wire(self.layout, self.top, 34, 0.0, 0.0, 5.0, 0.0, 1.0)
        first, again, coarse = (self.work / name for name in ("first.gds", "again.gds", "coarse.gds"))
        self.helpers.write_gds(self.layout, first)
        self.helpers.write_gds(self.layout, again)
        self.helpers.write_gds(self.layout, coarse, dbu=0.0005)
        self.assertEqual(first.read_bytes(), again.read_bytes())
        for path in (first, coarse):
            with self.subTest(stream=path.name):
                self.assertEqual(set(timestamps(path)), {0})
        for path, dbu, box in ((first, 0.001, db.Box(-500, -500, 5500, 500)),
                               (coarse, 0.0005, db.Box(-1000, -1000, 11000, 1000))):
            with self.subTest(stream=path.name):
                reread = db.Layout()
                reread.read(str(path))
                self.assertEqual((reread.dbu, reread.top_cell().bbox()), (dbu, box))

    def test_gds_bytes_is_the_stream_a_file_write_gives_without_a_timestamp_and_cuts_a_long_polygon(self):
        """The comb has two vertices more than ``GDS_MAX_VERTICES``: one polygon in a stream
        that allows them, and cut into shorter ones by the shared writer."""
        limit = self.helpers.GDS_MAX_VERTICES
        points = [db.Point(0, 0)]
        for x in range(0, 20 * (limit // 4), 20):
            points += [db.Point(x, 20), db.Point(x + 10, 20), db.Point(x + 10, 10), db.Point(x + 20, 10)]
        comb = db.Polygon([*points, db.Point(points[-1].x, 0)])
        self.assertEqual(comb.num_points(), limit + 2)
        self.top.shapes(self.layout.layer(55, 0)).insert(comb)
        data = self.helpers.gds_bytes(self.layout)
        self.assertIsInstance(data, bytes)
        self.assertEqual(self.helpers.gds_bytes(self.layout), data)

        def written(most):
            """The stream as a file, as both generators staged it, with at most ``most`` vertices a polygon."""
            options = db.SaveLayoutOptions()
            options.format = "GDS2"
            options.gds2_write_timestamps = False
            options.gds2_max_vertex_count = most
            path = self.work / f"{most}.gds"
            self.layout.write(str(path), options)
            return path

        def vertices(stream):
            """Of each polygon: its XY record ends on its first point again."""
            return [len(payload) // 8 - 1 for kind, _, payload in records(stream) if kind == XY]

        staged, whole = written(limit), written(limit + 2)
        self.assertEqual(staged.read_bytes(), data)
        self.assertEqual(set(timestamps(staged)), {0})
        self.assertEqual(vertices(whole.read_bytes()), [limit + 2])
        cut = vertices(data)
        self.assertGreater(len(cut), 1)
        self.assertLessEqual(max(cut), limit)
        reread = db.Layout()
        reread.read_bytes(data)
        pieces = db.Region(reread.top_cell().shapes(reread.layer(55, 0)))
        self.assertEqual((reread.dbu, (pieces ^ db.Region(comb)).is_empty()), (0.001, True))

    def test_add_leaf_copies_a_seed_flat_without_its_pin_texts_and_across_grids(self):
        seed = db.Layout()
        seed.dbu = 0.001
        top, inner = seed.create_cell("seed"), seed.create_cell("inner")
        top.shapes(seed.layer(34, 0)).insert(db.DBox(0, 0, 2, 2))
        top.shapes(seed.layer(34, 10)).insert(db.DText("A", 0, 0))
        inner.shapes(seed.layer(34, 0)).insert(db.DBox(0, 0, 1, 1))
        inner.shapes(seed.layer(34, 10)).insert(db.DText("B", 500, 500))
        top.insert(db.DCellInstArray(inner.cell_index(), db.DTrans()))
        path = self.work / "seed.gds"
        self.helpers.write_gds(seed, path)
        target = db.Layout()
        target.dbu = 0.0005
        leaf = self.helpers.add_leaf(target, path)
        self.assertIs(leaf, target.cell("seed"))
        self.assertEqual([cell.name for cell in target.each_cell()], ["seed"])
        self.assertEqual(sum(1 for _ in leaf.each_inst()), 0)
        self.assertEqual(db.Region(leaf.shapes(target.layer(34, 0))).bbox(), db.Box(0, 0, 4000, 4000))
        self.assertEqual([text.string for text in db.Texts(leaf.shapes(target.layer(34, 10))).each()], [])

    def test_add_leaf_gives_the_dualgate_enclosure_to_the_named_resistor_leaves_only(self):
        for name in ("fet", "res"):
            seed = db.Layout()
            seed.create_cell(name).shapes(seed.layer(30, 0)).insert(db.DBox(0, 0, 10, 2))
            self.helpers.write_gds(seed, self.work / f"{name}.gds")
        target = db.Layout()
        target.dbu = 0.0005
        fet = self.helpers.add_leaf(target, self.work / "fet.gds", resistors=("res",))
        res = self.helpers.add_leaf(target, self.work / "res.gds", resistors=("res",))
        self.assertEqual((self.helpers.DUALGATE, self.helpers.DUALGATE_ENCLOSURE), (55, 0.4))
        layer = target.layer(self.helpers.DUALGATE, 0)
        self.assertTrue(db.Region(fet.begin_shapes_rec(layer)).is_empty())
        # the 10 x 2 um poly2 grown by DV.8's 0.4 um on every side, on the target's 0.5 nm grid
        dualgate = db.Region(res.begin_shapes_rec(layer))
        self.assertEqual((dualgate.count(), dualgate.bbox()), (1, db.Box(-800, -800, 20800, 4800)))
        self.assertEqual([cell.name for cell in target.each_cell()], ["fet", "res"])

    def test_import_cell_copies_the_tree_under_a_new_name_with_its_pin_texts_and_across_grids(self):
        seed = db.Layout()
        seed.dbu = 0.001
        top, inner = seed.create_cell("seed"), seed.create_cell("inner")
        top.shapes(seed.layer(34, 0)).insert(db.DBox(0, 0, 2, 2))
        top.shapes(seed.layer(34, 10)).insert(db.DText("A", 0, 0))
        inner.shapes(seed.layer(34, 0)).insert(db.DBox(0, 0, 1, 1))
        inner.shapes(seed.layer(34, 10)).insert(db.DText("B", 0.5, 0.5))
        top.insert(db.DCellInstArray(inner.cell_index(), db.DTrans(2.0, 3.0)))
        path = self.work / "seed.gds"
        self.helpers.write_gds(seed, path)
        target = db.Layout()
        target.dbu = 0.0005
        cell = self.helpers.import_cell(target, path, "seed", "block")
        self.assertIs(cell, target.cell("block"))
        self.assertEqual([c.name for c in target.each_cell()], ["block", "inner"])
        self.assertEqual(cell.bbox(), db.Box(0, 0, 6000, 8000))
        self.assertEqual([(i.cell.name, i.trans.disp.x, i.trans.disp.y) for i in cell.each_inst()],
                         [("inner", 4000, 6000)])
        for holder, name in ((cell, "A"), (target.cell("inner"), "B")):
            self.assertEqual([text.string for text in db.Texts(holder.shapes(target.layer(34, 10))).each()], [name])

    def test_import_cell_names_a_missing_cell_and_a_copy_beyond_the_0_005_um_size_tolerance(self):
        path = self.stream_of("seed.gds", ((0, 0, 2, 2),))
        with self.assertRaisesRegex(ValueError, "Cell seed not found in .*seed\\.gds$"):
            self.helpers.import_cell(db.Layout(), path, "seed", "block")
        for width, accepted in ((4008, True), (4012, False)):
            with self.subTest(copied_width_um=width * 0.0005):
                target = db.Layout()
                target.dbu = 0.0005
                box = db.Box(0, 0, width, 4000)
                with mock.patch.object(db.Cell, "copy_tree", lambda cell, source, box=box: cell.shapes(cell.layout().layer(34, 0)).insert(box)):
                    if accepted:
                        self.assertIs(self.helpers.import_cell(target, path, "top", "block"), target.cell("block"))
                    else:
                        with self.assertRaisesRegex(ValueError, "DBU scale mismatch importing top: src=\\(0,0;2,2\\) dst=\\(0,0;2.006,2\\)$"):
                            self.helpers.import_cell(target, path, "top", "block")

    def test_place_bbox_origin_lands_the_bbox_lower_left_on_the_target_and_rounds_to_one_nanometre(self):
        child = self.layout.create_cell("child")
        child.shapes(self.layout.layer(34, 0)).insert(db.DBox(0.25, -1.5, 2.25, 0.5))
        trans = self.helpers.place_bbox_origin(self.top, child, (10.0006, 20.0004))
        self.assertEqual((trans.disp.x, trans.disp.y), (9.751, 21.5))
        self.assertEqual([(i.cell.name, i.trans.disp.x, i.trans.disp.y) for i in self.top.each_inst()],
                         [("child", 9751, 21500)])
        self.assertEqual(self.top.bbox(), db.Box(10001, 20000, 12001, 22000))

    def test_check_stream_accepts_identical_and_reordered_streams(self):
        boxes, text = ((0, 0, 1, 1), (5, 0, 6, 1)), "A"
        expected, same = self.stream_of("expected.gds", boxes, text=text), self.stream_of("same.gds", boxes, text=text)
        reordered = self.work / "reordered.gds"
        reordered.write_bytes(elements_swapped(expected.read_bytes()))
        self.assertEqual(same.read_bytes(), expected.read_bytes())
        self.assertNotEqual(reordered.read_bytes(), expected.read_bytes())
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertIsNone(self.helpers.check_stream(expected, same))
            self.assertIsNone(self.helpers.check_stream(expected, reordered))
        self.assertEqual(out.getvalue(), "expected.gds: identical hierarchy, masks and pin text in different record order\n")

    def test_check_stream_names_the_cell_mask_and_xor_of_a_geometry_difference(self):
        expected = self.stream_of("expected.gds", ((0, 0, 1, 1), (5, 0, 6, 1)), text="A")
        taller = self.stream_of("taller.gds", ((0, 0, 1, 1), (5, 0, 6, 2)), text="A")
        with self.assertRaises(ValueError) as caught:
            self.helpers.check_stream(expected, taller)
        self.assertEqual(str(caught.exception), "expected.gds: top mask 34/0 differs at (5000,1000;6000,2000) "
                         "with XOR area 1000000 square database units")

    def test_check_stream_names_a_missing_master_and_falls_back_for_a_text_difference(self):
        expected = self.stream_of("expected.gds", ((0, 0, 1, 1), (5, 0, 6, 1)), text="A")
        relabelled = self.stream_of("relabelled.gds", ((0, 0, 1, 1), (5, 0, 6, 1)), text="B")
        spare = self.stream_of("spare.gds", ((0, 0, 1, 1), (5, 0, 6, 1)), text="A", master=True)
        with self.assertRaisesRegex(ValueError, "expected.gds: hierarchy, shape properties or text differs$"):
            self.helpers.check_stream(expected, relabelled)
        with self.assertRaisesRegex(ValueError, "spare.gds: missing physical master extra$"):
            self.helpers.check_stream(spare, expected)

    def test_metal_stack_graph_follows_the_stack_and_separates_islands(self):
        self.stack()
        _, conductors, island = self.helpers.metal_stack_graph(self.layout, self.top)
        self.assertEqual(tuple(conductors), self.helpers.METALS)
        joined = island(34, db.Point(1000, 1000))
        self.assertEqual(joined, island(36, db.Point(1000, 1000)))
        self.assertNotEqual(joined, island(36, db.Point(6000, 1000)))
        self.assertNotEqual(joined, island(34, db.Point(11000, 1000)))
        with self.assertRaisesRegex(ValueError, "No 34/0 conductor"):
            island(34, db.Point(20000, 20000))

    def test_metal_stack_graph_leaves_device_layers_to_the_caller(self):
        self.stack()
        graph, conductors, island = self.helpers.metal_stack_graph(self.layout, self.top, extract=False)
        contacts = db.Region(self.top.begin_shapes_rec(self.layout.layer(33, 0))).merged()
        diffusion = db.Region(self.top.begin_shapes_rec(self.layout.layer(22, 0))).merged()
        graph.register(contacts, "contact")
        graph.connect(contacts)
        graph.connect(contacts, conductors[34])
        graph.register(diffusion, "device_22")
        graph.connect(diffusion)
        graph.connect(diffusion, contacts)
        conductors[22] = diffusion
        graph.extract_netlist()
        self.assertEqual(island(22, db.Point(500, 1000)), island(34, db.Point(1000, 1800)))

    def test_metal_stack_graph_reads_a_deep_store_like_the_flat_stack_while_the_caller_keeps_it(self):
        """Two leaves, each Metal1 over Via1 over Metal2, join only through the Via2 and
        Metal3 bridge of the top cell. The deep graph joins and separates the same
        points as the flat one; a store the caller frees before its last probe fails
        inside the netlist."""
        leaf = self.layout.create_cell("leaf")
        for layer, box in ((34, (0, 0, 2, 2)), (35, (0.9, 0.9, 1.1, 1.1)), (36, (0, 0, 2, 2))):
            leaf.shapes(self.layout.layer(layer, 0)).insert(db.DBox(*box))
        for x in (0, 10):
            self.top.insert(db.DCellInstArray(leaf.cell_index(), db.DTrans(db.DVector(x, 0))))
            self.top.shapes(self.layout.layer(38, 0)).insert(db.DBox(x + 0.9, 0.9, x + 1.1, 1.1))
            self.top.shapes(self.layout.layer(42, 0)).insert(db.DBox(x, 0, x + 2, 2))
        self.top.shapes(self.layout.layer(42, 0)).insert(db.DBox(0, 0.9, 12, 1.1))
        self.top.shapes(self.layout.layer(34, 0)).insert(db.DBox(20, 0, 22, 2))
        _, flat, flat_island = self.helpers.metal_stack_graph(self.layout, self.top)
        store = db.DeepShapeStore()
        _, deep, deep_island = self.helpers.metal_stack_graph(self.layout, self.top, store=store)
        self.assertEqual((flat[42].is_deep(), deep[42].is_deep()), (False, True))
        self.assertEqual(tuple(deep), self.helpers.METALS)
        points = ((34, 1.0, 1.0), (36, 11.0, 1.0), (42, 6.0, 1.0), (34, 21.0, 1.0))
        for islands in (flat_island, deep_island):
            first, second, bridge, lone = [islands(layer, db.DPoint(x, y)) for layer, x, y in points]
            self.assertEqual((first == second, first == bridge, first == lone), (True, True, False))
        self.assertEqual(deep_island(36, db.Point(11000, 1000)), deep_island(42, db.Point(6000, 1000)))
        with self.assertRaisesRegex(ValueError, "No 42/0 conductor"):
            deep_island(42, db.DPoint(15.0, 5.0))
        del store
        gc.collect()
        with self.assertRaises(RuntimeError):
            deep_island(36, db.DPoint(1.0, 1.0))

    def test_metal_stack_graph_slices_the_stack_from_the_metal_named(self):
        """``first=M2`` registers Metal2..Metal5 and Via2..Via4 only, flat or deep:
        Metal1 is no conductor of the graph, so a point on it is not a probe."""
        self.stack()
        layers = ["metal_36", "metal_42", "metal_46", "metal_81", "via_38", "via_40", "via_41"]
        store = db.DeepShapeStore()
        graphs = [self.helpers.metal_stack_graph(self.layout, self.top, first=self.helpers.M2),
                  self.helpers.metal_stack_graph(self.layout, self.top, store=store, first=self.helpers.M2)]
        for graph, conductors, island in graphs:
            with self.subTest(deep=conductors[36].is_deep()):
                self.assertEqual([graph.layer_name(i) for i in graph.layer_indexes()], layers)
                self.assertEqual(tuple(conductors), self.helpers.METALS[1:])
                self.assertEqual(island(36, db.Point(1000, 1000)), island(36, db.Point(1500, 1000)))
                self.assertNotEqual(island(36, db.Point(1000, 1000)), island(36, db.Point(6000, 1000)))
                with self.assertRaises(KeyError):
                    island(34, db.Point(1000, 1000))

    def test_opens_and_shorts_name_the_split_nets_and_the_joined_ones_over_the_stack(self):
        """A net read on the joined Metal1/Metal2 island and another read on that island
        alone are a short; a net read on two Metal2 islands is an open, carrying the
        cluster at each of its points; the lone pad is clean."""
        self.stack()
        _, _, island = self.helpers.metal_stack_graph(self.layout, self.top)

        def cluster_at(layer, x, y):
            return island(layer, db.DPoint(x, y))

        table = {
            "pad": [(34, 11.0, 1.0)],
            "split": [(36, 1.0, 1.0), (36, 6.0, 1.0)],
            "joined": [(34, 1.0, 1.0), (36, 1.0, 1.0)],
            "alone": [(34, 1.0, 1.0)],
        }
        self.assertEqual(self.helpers.opens_and_shorts(table, cluster_at),
                         ([{"net": "split", "clusters": [cluster_at(36, 1.0, 1.0), cluster_at(36, 6.0, 1.0)]}],
                          [["alone", "joined"]]))
        self.assertEqual(self.helpers.opens_and_shorts({"pad": table["pad"], "joined": table["joined"]}, cluster_at),
                         ([], []))

    def test_opens_and_shorts_read_nets_in_name_order_whatever_their_table_order(self):
        """Three nets share a cluster, whatever their layers: a short naming them in
        name order. Each of two nets spans two clusters: an open each, in name order,
        carrying the cluster under each point in the order given."""
        table = {
            "late": [(81, 4.0, 0.0), (81, 5.0, 0.0)],
            "b": [(36, 0.0, 0.0)],
            "a": [(36, 1.0, 0.0)],
            "early": [(42, 2.0, 0.0), (42, 3.0, 0.0)],
            "z": [(46, 0.0, 1.0)],
        }
        clusters = {(36, 0.0, 0.0): 9, (36, 1.0, 0.0): 9, (46, 0.0, 1.0): 9,
                    (42, 2.0, 0.0): 5, (42, 3.0, 0.0): 4, (81, 4.0, 0.0): 2, (81, 5.0, 0.0): 1}

        def cluster_at(layer, x, y):
            return clusters[layer, x, y]

        self.assertEqual(self.helpers.opens_and_shorts(table, cluster_at),
                         ([{"net": "early", "clusters": [5, 4]}, {"net": "late", "clusters": [2, 1]}],
                          [["a", "b", "z"]]))
        self.assertEqual(self.helpers.opens_and_shorts({}, cluster_at), ([], []))

    def test_placed_pins_moves_the_first_text_of_a_pin_by_its_cells_last_placement(self):
        """A quarter turn and a 2 nm shift land (x, y) at (10.002 - y, 20 + x), rounded
        to three decimals. Of two CLK texts on the layer asked for the first is read; a
        CLK on another layer, a text on another datatype and a text of a nested cell
        are not pins of the block, and a block placed again is read at its last
        placement."""
        block, inner = self.layout.create_cell("block"), self.layout.create_cell("inner")
        m2, m5 = self.layout.layer(36, 10), self.layout.layer(81, 10)
        block.shapes(m2).insert(db.DText("CLK", 1.003, 2.007))
        block.shapes(m2).insert(db.DText("CLK", 5.0, 5.0))
        block.shapes(m2).insert(db.DBox(0, 0, 1, 1))
        block.shapes(m5).insert(db.DText("CLK", 9.0, 9.0))
        block.shapes(self.layout.layer(36, 5)).insert(db.DText("LABEL", 1.0, 1.0))
        inner.shapes(m2).insert(db.DText("NESTED", 3.0, 3.0))
        block.insert(db.DCellInstArray(inner.cell_index(), db.DTrans()))
        self.top.insert(db.DCellInstArray(
            block.cell_index(), db.DTrans(db.DTrans.R90, db.DVector(10.002, 20.0))))
        pin_point = self.helpers.placed_pins(self.layout, self.top)
        self.assertEqual((pin_point("block", 36, "CLK"), pin_point("block", 81, "CLK")),
                         ((7.995, 21.003), (1.002, 29.0)))
        for layer, name in ((36, "LABEL"), (36, "NESTED"), (34, "CLK")):
            with self.subTest(pin=(layer, name)), self.assertRaisesRegex(
                    ValueError, f"Missing pin block.{name} on layer {layer}$"):
                pin_point("block", layer, name)
        with self.assertRaisesRegex(ValueError, "No inner instance in top$"):
            pin_point("inner", 36, "NESTED")
        self.top.insert(db.DCellInstArray(block.cell_index(), db.DTrans(db.DVector(1.0, 2.0))))
        self.assertEqual(self.helpers.placed_pins(self.layout, self.top)("block", 36, "CLK"), (2.003, 4.007))

    def test_emitter_snaps_to_the_grid_and_refuses_a_diagonal_segment(self):
        rt = self.helpers.OrthogonalEmitter(self.layout, self.top)
        rt.rect(46, 30.007, 5.003, 10.004, 20.006, datatype=10)
        self.assertEqual(db.Region(self.top.shapes(self.layout.layer(46, 10))).bbox(),
                         db.Box(10005, 5005, 30005, 20005))
        rt.seg(81, 10.003, 20.007, 30.0, 20.007, 0.5)
        rt.seg(46, 10.0, 20.0, 10.0, 20.0, 0.5)
        self.assertEqual((self.drawn(81), self.drawn(46)),
                         ([(9755, 19755, 30250, 20255)], [(9750, 19750, 10250, 20250)]))
        with self.assertRaisesRegex(ValueError, "Non-orthogonal segment on layer 81"):
            rt.seg(81, 0.0, 0.0, 10.0, 10.0, 0.5)
        rt.label(81, "VDD", 1.003, 2.007)
        self.assertEqual([(text.string, text.x, text.y)
                          for text in db.Texts(self.top.shapes(self.layout.layer(81, 10))).each()],
                         [("VDD", 1005, 2005)])

    def test_emitter_stacks_vias_one_metal_apart_and_fills_a_via_array_under_its_pads(self):
        rt = self.helpers.OrthogonalEmitter(self.layout, self.top)
        rt.via2(5.0, 5.0)
        rt.via3(6.0, 5.0)
        rt.via4(7.0, 5.0)
        for layer, count, box in ((36, 1, (4750, 4750, 5250, 5250)), (38, 1, (4870, 4870, 5130, 5130)),
                                  (42, 2, (4750, 4750, 6250, 5250)), (40, 1, (5870, 4870, 6130, 5130)),
                                  (46, 2, (5750, 4750, 7250, 5250)), (41, 1, (6870, 4870, 7130, 5130)),
                                  (81, 1, (6750, 4750, 7250, 5250))):
            with self.subTest(layer=layer):
                self.assertEqual(self.boxes(layer), (count, db.Box(*box)))
        self.top.clear_shapes()
        rt.via_array(46, 41, 81, 5.003, 5.0, pitch=0.70, cols=4, rows=3)
        self.assertEqual((self.boxes(46), self.boxes(81)),
                         ((1, db.Box(3705, 4050, 6305, 5950)), (1, db.Box(3705, 4050, 6305, 5950))))
        self.assertEqual(self.boxes(41), (12, db.Box(3825, 4170, 6185, 5830)))

    def test_escape_array_pins_drops_selects_south_and_supplies_north_in_the_parent_frame(self):
        """A select pin leaves on a 0.50 um Metal4 drop to 3 um below the array and a supply on a
        1.60 um one to 3 um above it, each on the 0.2 um scan's lane nearest its label; the
        placement turns the escape with the array."""
        rt = self.helpers.OrthogonalEmitter(self.layout, self.top)
        array = self.array_cell(pins=(("RSEL_0", (4, 4, 6, 6)), ("VSS", (8, 4, 10, 6))))
        escaped = self.helpers.escape_array_pins(rt, array, db.DTrans(), ["VSS", "RSEL_0"])
        for name, side, y, width, label_x in (("RSEL_0", "S", -3.0, 0.5, 5.0), ("VSS", "N", 13.0, 1.6, 9.0)):
            self.assertEqual((escaped[name][0], escaped[name][2:]), (side, (y, width)))
            self.assertLessEqual(abs(escaped[name][1] - label_x), 0.1 + 1e-9)
        select_x, supply_x = (round(escaped[name][1] * 1000) for name in ("RSEL_0", "VSS"))
        self.assertEqual(self.drawn(46), [(select_x - 250, -3250, select_x + 250, 5250),
                                          (supply_x - 800, 4200, supply_x + 800, 13800)])
        self.assertEqual(self.drawn(41), [(select_x - 130, 4870, select_x + 130, 5130),
                                          (supply_x - 130, 4870, supply_x + 130, 5130)])
        self.assertEqual(self.drawn(81), [(4000, 4750, 6000, 5250), (8000, 4200, 10000, 5800)])
        self.top.clear_shapes()
        turned = self.helpers.escape_array_pins(
            rt, array, db.DTrans(db.DTrans.R90, db.DVector(100.0, 200.0)), ["VSS", "RSEL_0"])
        self.assertEqual([(turned[name][0], turned[name][1], turned[name][3]) for name in ("RSEL_0", "VSS")],
                         [("S", 103.0, 0.5), ("N", 87.0, 1.6)])
        for name in ("RSEL_0", "VSS"):
            self.assertAlmostEqual(turned[name][2], 200.0 + escaped[name][1])
        self.assertEqual(self.drawn(46), [(86200, 200000 + supply_x - 800, 95800, 200000 + supply_x + 800),
                                          (94750, 200000 + select_x - 250, 103250, 200000 + select_x + 250)])

    def test_escape_array_pins_keeps_its_drop_clear_of_the_array_metal4(self):
        """Metal4 drawn inside the array pushes the drop to the first lane on the 0.2 um scan
        that stays 0.30 um clear of it: 1.05 um (half the obstacle, half the drop and the
        clearance) to 1.25 um (one scan step further) from the label, still south."""
        rt = self.helpers.OrthogonalEmitter(self.layout, self.top)
        array = self.array_cell(pins=(("RSEL_0", (4, 4, 6, 6)),), drawing=((46, (4.5, 4.5, 5.5, 5.5)),))
        (side, x, y, width), = self.helpers.escape_array_pins(rt, array, db.DTrans(), ["RSEL_0"]).values()
        self.assertEqual((side, y, width), ("S", -3.0, 0.5))
        self.assertGreaterEqual(abs(x - 5.0), 1.05 - 1e-9)
        self.assertLess(abs(x - 5.0), 1.25)
        self.assertEqual(self.drawn(46), [(round(x * 1000) - 250, -3250, round(x * 1000) + 250, 5250)])
        drops = db.Region(self.top.shapes(self.layout.layer(46, 0)))
        self.assertTrue((drops.sized(300) & db.Region(array.shapes(self.layout.layer(46, 0)))).is_empty())

    def test_escape_array_pins_falls_back_to_a_metal5_stub_west_when_no_drop_fits(self):
        """A Metal5 shape over the island's east half blocks the stub of every drop, since each
        reaches to the island's far edge, while the reach west of the island stays open: the pin
        leaves on a Metal5 stub to 3 um west of the array, on the island's centre line."""
        rt = self.helpers.OrthogonalEmitter(self.layout, self.top)
        array = self.array_cell(pins=(("RSEL_0", (4.0, 4.85, 6.0, 5.15)),),
                                drawing=((81, (4.8, 5.4, 5.4, 5.9)),))
        self.assertEqual(self.helpers.escape_array_pins(rt, array, db.DTrans(), ["RSEL_0"]),
                         {"RSEL_0": ("W", -3.0, 5.0, 0.5)})
        self.assertEqual((self.drawn(81), self.drawn(46), self.drawn(41)),
                         ([(-3250, 4750, 4500, 5250)], [], []))

    def test_escape_array_pins_names_a_missing_or_floating_pin_and_one_it_cannot_escape(self):
        """With the reach west of the island blocked as well, neither a drop nor a stub remains
        and the escape names the pin it could not place."""
        rt = self.helpers.OrthogonalEmitter(self.layout, self.top)
        array = self.array_cell(pins=(("RSEL_0", (4.0, 4.85, 6.0, 5.15)),), texts=(("FLOAT", 15.0, 5.0),),
                                drawing=((81, (4.8, 5.4, 5.4, 5.9)), (81, (3.2, 5.4, 3.7, 5.9))))
        for pins, error, message in ((["RSEL_1"], ValueError, "Missing pin RSEL_1 in array cell array$"),
                                     (["FLOAT"], ValueError,
                                      r"Pin FLOAT at \(15\.0,5\.0\) does not sit on Metal5 in array$"),
                                     (["RSEL_0"], RuntimeError,
                                      r"Could not escape array pin RSEL_0 at local \(5\.0,5\.0\) in array$")):
            with self.subTest(pins=pins), self.assertRaisesRegex(error, message):
                self.helpers.escape_array_pins(rt, array, db.DTrans(), pins)

    def route_selects(self, pairs, dig_m4, arr_esc, channel, channel_w, **overrides):
        """Route ``pairs`` on channels 2.0 um apart from y = 50, with a shelf from (70, 100) and
        the wrap columns at x = 5 and 190 and y = 110; returns the west wrap x."""
        rt = self.helpers.OrthogonalEmitter(self.layout, self.top)
        settings = dict(y_chan_base=50.0, y_chan_step=2.0, x_wrap_w=5.0, x_wrap_e=190.0, y_wrap_n=110.0,
                        wrap_n_step=1.2, shelf_jog_step=1.1, y_shelf_jog=70.0, x_shelf_col=100.0,
                        reserve_indirect_south=False)
        return self.helpers.route_select_channels(
            rt, pairs, dig_m4, arr_esc, channel=channel, channel_w=channel_w, **(settings | overrides))

    def test_route_select_channels_meets_each_escape_side_from_its_riser_channel(self):
        """Five risers at x = 10..50, 2.0 um apart in y: the south escape 2.0 um from its riser is
        met on its own column, the one 1.0 um from it jogs at y = 70 to the shelf column at
        x = 100, the west and east escapes at the wrap columns x = 5 and 190, and the north one
        at x = 191.8 and y = 110; the channel is 0.42 um Metal3 with Via3 under the risers."""
        dig_m4 = {f"d{i}": (10.0 * (i + 1), 20.0) for i in range(5)}
        arr_esc = {"a0": ("S", 12.0, 60.0, 0.5), "a1": ("S", 21.0, 60.0, 0.5), "a2": ("W", -3.0, 100.0, 0.5),
                   "a3": ("E", 203.0, 100.0, 0.5), "a4": ("N", 150.0, 113.0, 0.5)}
        pairs = [(f"d{i}", f"a{i}") for i in range(5)]
        self.assertEqual(self.route_selects(pairs, dig_m4, arr_esc, self.helpers.M3, 0.42), 3.2)
        self.assertEqual(self.drawn(46), [
            (4750, 53750, 5250, 100250), (9750, 19750, 10250, 50250), (11750, 49750, 12250, 60250),
            (19750, 19750, 20250, 52250), (20750, 59750, 21250, 70250), (29750, 19750, 30250, 54250),
            (39750, 19750, 40250, 56250), (49750, 19750, 50250, 58250), (99750, 51750, 100250, 70250),
            (149750, 109750, 150250, 113250), (189750, 55750, 190250, 100250), (191550, 57750, 192050, 110250)])
        self.assertEqual(self.drawn(42), [
            (4750, 53750, 30250, 54250), (9750, 49750, 12250, 50250), (19750, 51750, 100250, 52250),
            (20750, 69750, 100250, 70250), (39750, 55750, 190250, 56250), (49750, 57750, 192050, 58250),
            (149750, 109750, 192050, 110250)])
        self.assertEqual(self.drawn(81), [(-3250, 99750, 5250, 100250), (189750, 99750, 203250, 100250)])
        self.assertEqual((self.boxes(40)[0], self.boxes(41)[0]), (14, 2))

    def test_route_select_channels_follows_the_channel_layer_and_its_via(self):
        """The same five selects on a Metal5 channel draw every riser, drop and stub as before,
        with the channels, jogs and wrap lines moved from Metal3 to Metal5 and a Via4 in place
        of each Via3."""
        dig_m4 = {f"d{i}": (10.0 * (i + 1), 20.0) for i in range(5)}
        arr_esc = {"a0": ("S", 12.0, 60.0, 0.5), "a1": ("S", 21.0, 60.0, 0.5), "a2": ("W", -3.0, 100.0, 0.5),
                   "a3": ("E", 203.0, 100.0, 0.5), "a4": ("N", 150.0, 113.0, 0.5)}
        pairs = [(f"d{i}", f"a{i}") for i in range(5)]
        self.route_selects(pairs, dig_m4, arr_esc, self.helpers.M3, 0.42)
        m4, channels, stubs = self.drawn(46), self.drawn(42), self.drawn(81)
        self.top.clear_shapes()
        self.assertEqual(self.route_selects(pairs, dig_m4, arr_esc, self.helpers.M5, 0.42), 3.2)
        self.assertEqual((self.drawn(46), self.boxes(42)[0], self.boxes(40)[0], self.boxes(41)[0]),
                         (m4, 0, 0, 16))
        self.assertEqual(self.drawn(81), sorted(channels + stubs))

    def test_route_select_channels_keeps_the_shelf_column_off_the_jogging_south_drop(self):
        """One jogging south drop at x = 21 with the shelf column search starting at x = 20.5:
        the 1.1 um rule keeps the column off the riser at x = 20 but, unless the drop is
        reserved as well, lands it 0.2 um from the drop; reserved, the column lands 1.4 um from it."""
        for reserve, column in ((False, (21450, 49750, 21950, 70250)), (True, (22650, 49750, 23150, 70250))):
            with self.subTest(reserve_indirect_south=reserve):
                self.top.clear_shapes()
                self.route_selects([("d1", "a1")], {"d1": (20.0, 20.0)}, {"a1": ("S", 21.0, 60.0, 0.5)},
                                   self.helpers.M3, 0.42, x_shelf_col=20.5, reserve_indirect_south=reserve)
                self.assertEqual(self.drawn(46), [(19750, 19750, 20250, 50250), (20750, 59750, 21250, 70250), column])

    def test_connect_arr_to_m5_trunk_rises_on_its_own_north_column_or_the_next_detour_column(self):
        """Each escape on a fresh top with the trunk at y = 200, the claimed north column at
        x = 10, the jog cursor at 150, the detour cursor at 60 and the west wrap at 10: a north
        escape clear of the claimed columns rises on its own 0.50 um width and joins them; one
        that is not, like a south and an east escape, runs to the next detour column, 3.0 um on
        a call, and rises 1.60 um wide; a west escape rises 4.0 um west of the west wrap. The
        east escape rises 0.50 um wide at w = 0.5."""
        rt = self.helpers.OrthogonalEmitter(self.layout, self.top)
        escapes = {"N": ("N", 20.0, 100.0, 0.5), "N jog": ("N", 10.6, 100.0, 0.5), "S": ("S", 80.0, 100.0, 0.5),
                   "E": ("E", 150.0, 120.0, 0.5), "W": ("W", -3.0, 130.0, 0.5)}
        for name, x, m4, m5, cursors in (
            ("N", 20.0, [(19750, 99750, 20250, 200250)], [(19750, 199750, 20250, 200250)],
             ([(10.0, 1.6), (20.0, 0.5)], [150.0], [60.0])),
            ("N jog", 60.0, [(10350, 99750, 10850, 150250), (59200, 149200, 60800, 200800)],
             [(10350, 149750, 60250, 150250), (59750, 199750, 60250, 200250)],
             ([(10.0, 1.6)], [152.4], [63.0])),
            ("S", 60.0, [(59200, 95200, 60800, 200800), (79750, 95750, 80250, 100250)],
             [(59750, 95750, 80250, 96250), (59750, 199750, 60250, 200250)],
             ([(10.0, 1.6)], [150.0], [63.0])),
            ("E", 60.0, [(59200, 119200, 60800, 200800)],
             [(59750, 119750, 150250, 120250), (59750, 199750, 60250, 200250)],
             ([(10.0, 1.6)], [150.0], [63.0])),
            ("W", 6.0, [(5200, 129200, 6800, 200800)],
             [(-3250, 129750, 6250, 130250), (5750, 199750, 6250, 200250)],
             ([(10.0, 1.6)], [150.0], [60.0])),
        ):
            with self.subTest(escape=name):
                self.top.clear_shapes()
                north, jog, detour = [(10.0, 1.6)], [150.0], [60.0]
                xd = self.helpers.connect_arr_to_m5_trunk(
                    rt, escapes, name, 200.0, north_m4_xs=north, y_north_jog=jog,
                    x_detour_ref=detour, x_wrap_w=10.0)
                self.assertEqual((xd, self.drawn(46), self.drawn(81)), (x, m4, m5))
                self.assertEqual((north, jog, detour), cursors)
        self.top.clear_shapes()
        self.helpers.connect_arr_to_m5_trunk(rt, escapes, "E", 200.0, north_m4_xs=[], y_north_jog=[150.0],
                                             x_detour_ref=[60.0], x_wrap_w=10.0, w=0.5)
        self.assertEqual(self.drawn(46), [(59750, 119750, 60250, 200250)])

    def test_connect_arr_to_m5_trunk_steps_the_callers_jog_and_detour_cursors_between_calls(self):
        """Two jogged north escapes past the claimed column at x = 10, off one cursor pair, jog at
        y = 150.0 and 152.4 and rise at x = 60 and 63."""
        rt = self.helpers.OrthogonalEmitter(self.layout, self.top)
        escapes = {"N jog": ("N", 10.6, 100.0, 0.5)}
        jog, detour = [150.0], [60.0]
        for _ in range(2):
            self.helpers.connect_arr_to_m5_trunk(rt, escapes, "N jog", 200.0, north_m4_xs=[(10.0, 1.6)],
                                                 y_north_jog=jog, x_detour_ref=detour, x_wrap_w=10.0)
        self.assertEqual((jog, detour), ([154.8], [66.0]))
        self.assertEqual(self.drawn(81), [
            (10350, 149750, 60250, 150250), (10350, 152150, 63250, 152650),
            (59750, 199750, 60250, 200250), (62750, 199750, 63250, 200250)])
        self.assertEqual(self.drawn(46), [
            (10350, 99750, 10850, 152650), (59200, 149200, 60800, 200800), (62200, 151600, 63800, 200800)])


if __name__ == "__main__":
    unittest.main()
