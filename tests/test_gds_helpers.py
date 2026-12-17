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
Stdlib unittest; also runs under pytest.
"""
import contextlib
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
BGNLIB, BGNSTR, BOUNDARY, ENDEL = 0x01, 0x05, 0x08, 0x11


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


if __name__ == "__main__":
    unittest.main()
