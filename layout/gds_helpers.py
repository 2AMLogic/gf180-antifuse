"""Shared KLayout helpers for the scripts that draw, diff and probe the GF180 layouts.

The array_addressing, demo_legs and demo_analog generators, the addressed-array
composer and probe, the array_core matrix router and connectivity probe, and
the two native_lvs.py fault writers each carried a private copy of these until
issue #683: ``wire`` draws one orthogonal
route segment, ``write_gds`` writes a stream without a timestamp, ``add_leaf``
copies a seed PCell without its pin texts, ``check_stream`` accepts a
regenerated stream byte for byte or in another record order, and
``metal_stack_graph`` builds the LayoutToNetlist over the GF180 five-metal,
four-via stack. The copies had drifted: two ``check_stream`` copies had lost
the per-mask XOR diagnostic, and the matrix router's ``wire`` had lost its
orthogonality guard. One implementation means the next change lands once, the
same ruling layout/native_deck.py (#663), layout/bitcell_gen.py (#280) and
rtl/scrub_report_paths.py (#285) established. Issue #839: the demo_legs and
test_path generators each wrapped ``add_leaf`` to give the 6.0 V poly
resistor leaf its Dualgate enclosure; the enclosure is ``add_leaf``'s own
now, drawn only for the leaves a generator names as its resistors.
Issue #844: the test_path, demo_analog and demo_legs LVS controls each rolled
the exchange of two pin labels by hand, in two record orders; ``swap_texts``
is the one copy. Issue #894: the antifuse_macro and run3_standalone generators
each kept a private ``import_cell`` and ``place_bbox_origin``; both are the one
copy here, and the standalone's ``place_bbox_origin`` took a ``dbu`` it never
read. Issue #897: the macro_routing and standalone_routing routers each kept a
private ``read_subcell_pins`` and 5 nm snap; both are the one copy here.

This module needs ``klayout.db`` at import time, which is why it is a sibling
of ``native_deck.py`` rather than part of it: that module stays importable on a
host without the wheel. Import this one by putting ``layout/`` on ``sys.path``
from the script that uses it.
"""
import klayout.db as db

# GF180 5LM Metal1..Metal5 and Via1..Via4, bottom to top.
METALS = (34, 36, 42, 46, 81)
VIAS = (35, 38, 40, 41)
DUALGATE = 55
DUALGATE_ENCLOSURE = 0.4


def wire(layout, cell, layer, x, y, end_x, end_y, width=0.42):
    """Insert the centered rectangle of one orthogonal route segment on (layer, 0)."""
    if x != end_x and y != end_y:
        raise ValueError("Routes must be orthogonal")
    half = width / 2
    bounds = db.DBox(min(x, end_x) - half, min(y, end_y) - half,
                     max(x, end_x) + half, max(y, end_y) + half)
    cell.shapes(layout.layer(layer, 0)).insert(bounds)


def via(layout, cell, upper, cut, x, y, width=0.42, cut_width=0.26):
    """Draw a via cut and its upper-metal pad at the same center."""
    wire(layout, cell, cut, x, y, x, y, cut_width)
    wire(layout, cell, upper, x, y, x, y, width)


def read_top_pins(path, name, dbu, *, clear=True):
    """Read master pin names, metal layers and coordinates in micrometers."""
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    if layout.dbu != dbu or top is None or top.name != name:
        raise ValueError(f"Different grid or master name in {name}")
    pins = {}
    for metal in METALS:
        shapes = top.shapes(layout.layer(metal, 10))
        for text in db.Texts(shapes).each():
            if text.string in pins:
                raise ValueError(f"Duplicate {name} port {text.string}")
            pins[text.string] = (metal, text.x * dbu, text.y * dbu)
        if clear:
            shapes.clear()
    return layout, top, pins


def snap_grid(v):
    """Snap a micrometre coordinate to the GF180D 0.005 um (5 nm) manufacturing grid."""
    return round(round(float(v) / 0.005) * 0.005, 3)


def read_subcell_pins(cell, layout, trans, layers):
    """Return ``{pin_name: (parent_x, parent_y, layer)}`` for a placed sub-block.

    Reads the pin texts drawn directly on ``cell`` (datatype 10) on ``layers``,
    in the order given. Each text moves by the placement ``trans`` before it
    snaps to the 5 nm grid. A name labelled on two layers keeps the later
    layer's position.
    """
    dbu = layout.dbu
    pins = {}
    for layer in layers:
        for s in cell.shapes(layout.layer(layer, 10)).each():
            if s.is_text():
                pt = trans * db.DPoint(s.text.x * dbu, s.text.y * dbu)
                pins[s.text.string] = (snap_grid(pt.x), snap_grid(pt.y), layer)
    return pins


def swap_texts(top, layer, a, b, *, reinsert=False):
    """Exchange the pin texts ``a`` and ``b`` on ``layer``, exactly one of each.

    Each shape keeps its position and takes the other's string, so a text's
    size, font and properties stay with it. ``reinsert`` erases the two and
    inserts fresh texts in their places instead: the test_path and demo_analog
    controls committed their fault streams in that record order, the demo_legs
    control in the renamed one.
    """
    shapes = top.shapes(layer)
    found = {a: [], b: []}
    for shape in shapes.each():
        if shape.is_text() and shape.text.string in found:
            found[shape.text.string].append(shape)
    if len(found[a]) != 1 or len(found[b]) != 1:
        info = top.layout().get_info(layer)
        raise ValueError(f"Expected one {a} and one {b} text on {info}, found {len(found[a])} and {len(found[b])}")
    first, second = found[a][0], found[b][0]
    if reinsert:
        (ax, ay), (bx, by) = (first.text.x, first.text.y), (second.text.x, second.text.y)
        shapes.erase(first)
        shapes.erase(second)
        shapes.insert(db.Text(a, bx, by))
        shapes.insert(db.Text(b, ax, ay))
    else:
        for shape, name in ((first, b), (second, a)):
            text = shape.text
            text.string = name
            shape.text = text


def sort_instances_yx(cell):
    """Restore row/column placement order before writing a copied master."""
    instances = sorted(((i.cell_inst, i.prop_id) for i in cell.each_inst()),
                       key=lambda row: (row[0].trans.disp.y, row[0].trans.disp.x))
    cell.clear_insts()
    for placement, properties in instances:
        cell.insert(placement, properties)


def write_gds(layout, path, *, dbu=None):
    """Write layout to path without a timestamp, on the given grid when one is named."""
    options = db.SaveLayoutOptions()
    if dbu is not None:
        options.dbu = dbu
    options.gds2_write_timestamps = False
    layout.write(str(path), options)


def add_leaf(layout, path, *, resistors=()):
    """Copy masks without the seed's internal pin texts; a resistor leaf gains its dualgate.

    A leaf named in ``resistors`` is a 6.0 V poly resistor: the LVS decks
    derive the ``_6p0`` device as poly2 & res_mk & resistor & dualgate, so the
    seed's poly2 gains the dualgate enclosure DV.8 asks for.
    """
    source = db.Layout()
    source.read(str(path))
    source.top_cell().flatten(-1, True)
    for index in source.layer_indices():
        if source.get_info(index).datatype == 10:
            source.top_cell().shapes(index).clear()
    leaf = layout.create_cell(path.stem)
    # The primitive-only PDK can emit 1 nm units while an installation with
    # technology LEF emits 0.5 nm. Copy the physical tree across these grids.
    leaf.copy_tree(source.top_cell())
    if path.stem in resistors:
        poly = db.Region(leaf.begin_shapes_rec(layout.layer(30, 0))).bbox()
        enclosure = round(DUALGATE_ENCLOSURE / layout.dbu)
        leaf.shapes(layout.layer(DUALGATE, 0)).insert(poly.enlarged(enclosure, enclosure))
    return leaf


def import_cell(dst_layout, src_path, src_top_name, dst_name):
    """Import ``src_top_name`` from ``src_path`` into ``dst_layout`` (KLayout ``copy_tree`` scales across DBU)."""
    src_ly = db.Layout()
    src_ly.read(str(src_path))
    src_cell = src_ly.cell(src_top_name)
    if src_cell is None:
        raise ValueError(f"Cell {src_top_name} not found in {src_path}")
    src_box = src_cell.dbbox()
    dst_cell = dst_layout.create_cell(dst_name)
    dst_cell.copy_tree(src_cell)
    dst_box = dst_cell.dbbox()
    if (
        abs(dst_box.width() - src_box.width()) > 0.005
        or abs(dst_box.height() - src_box.height()) > 0.005
    ):
        raise ValueError(
            f"DBU scale mismatch importing {src_top_name}: src={src_box} dst={dst_box}"
        )
    return dst_cell


def place_bbox_origin(top, cell, target_xy):
    """Place ``cell`` so its bounding-box lower-left lands at ``target_xy`` (um)."""
    b = cell.dbbox()
    dx = round(target_xy[0] - b.left, 3)
    dy = round(target_xy[1] - b.bottom, 3)
    trans = db.DTrans(dx, dy)
    top.insert(db.DCellInstArray(cell.cell_index(), trans))
    return trans


def check_stream(expected, generated):
    """Accept a regenerated GDS byte for byte, or in a different record order."""
    if expected.read_bytes() == generated.read_bytes():
        return
    # External PCell backends may emit identical shapes in a different GDS
    # record order. Compare the full hierarchy including properties and pin
    # texts with zero coordinate tolerance before accepting a reordered stream.
    first, second = db.Layout(), db.Layout()
    first.read(str(expected))
    second.read(str(generated))
    differ = db.LayoutDiff()
    if first.dbu == second.dbu and differ.compare(
            first, second, db.LayoutDiff.WithMetaInfo, 0):
        print(f"{expected.name}: identical hierarchy, masks and pin text in different record order")
        return
    for leaf in first.each_cell():
        other = second.cell(leaf.name)
        if other is None:
            raise ValueError(f"{expected.name}: missing physical master {leaf.name}")
        for index in first.layer_indices():
            mask = first.get_info(index)
            left = db.Region(leaf.begin_shapes_rec(index))
            right = db.Region(other.begin_shapes_rec(second.layer(mask)))
            delta = left ^ right
            if not delta.is_empty():
                raise ValueError(f"{expected.name}: {leaf.name} mask {mask} differs at {delta.bbox()} "
                                 f"with XOR area {delta.area()} square database units")
    raise ValueError(f"{expected.name}: hierarchy, shape properties or text differs")


def metal_stack_graph(layout, top, *, extract=True):
    """Register top's metal and via layers in a LayoutToNetlist over the GF180 stack.

    Returns ``(graph, conductors, island)``: ``conductors`` maps a layer number
    to its merged region and ``island(number, point)`` is the cluster id of the
    conductor there. A caller that registers device layers passes
    ``extract=False``, adds them to ``conductors`` and calls
    ``graph.extract_netlist()`` itself; ``island`` reads the live dict, so it
    probes those additions too.
    """
    graph = db.LayoutToNetlist(top.name, layout.dbu)
    conductors = {}
    for number in METALS:
        layer = db.Region(top.begin_shapes_rec(layout.layer(number, 0))).merged()
        graph.register(layer, f"metal_{number}")
        graph.connect(layer)
        conductors[number] = layer
    for i, number in enumerate(VIAS):
        layer = db.Region(top.begin_shapes_rec(layout.layer(number, 0))).merged()
        graph.register(layer, f"via_{number}")
        graph.connect(layer)
        graph.connect(conductors[METALS[i]], layer)
        graph.connect(layer, conductors[METALS[i + 1]])
    if extract:
        graph.extract_netlist()

    def island(number, point):
        net = graph.probe_net(conductors[number], point)
        if net is None:
            raise ValueError(f"No {number}/0 conductor at {point}")
        return net.cluster_id

    return graph, conductors, island
