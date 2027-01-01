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
Issue #944: the same two routers each kept a private orthogonal geometry
emitter and ``escape_array_pins``; both are the one copy here, with the
layer numbers, widths and via dimensions they name.
Issue #967: the same two routers each kept a private copy of the select-channel
routing that follows the escape and of the array-pin-to-M5-trunk hookup;
``route_select_channels`` and ``connect_arr_to_m5_trunk`` are the one copy of
each, over the channel layer, channel pitch, wrap columns and jog shelf each
target names.
Issue #968: the antifuse_macro and run3_standalone physical verifiers each
kept a copy of the stack registration over a hierarchical stream, a placed-pin
lookup and the open/short grouping; ``metal_stack_graph`` reads a caller's
DeepShapeStore and a slice of the stack for the first, and ``placed_pins``
and ``opens_and_shorts`` are the one copy of the other two.
Issue #1016: the compact-macro periphery and assembly generators each set the
same stream options (no timestamp, polygons cut at 4,000 vertices), wrote an
``out.gds`` to a temporary directory and read it back; ``gds_bytes`` is the
one copy of those settings, and it serializes in memory.

This module needs ``klayout.db`` at import time, which is why it is a sibling
of ``native_deck.py`` rather than part of it: that module stays importable on a
host without the wheel. Import this one by putting ``layout/`` on ``sys.path``
from the script that uses it.
"""
from __future__ import annotations

import klayout.db as db

# GF180 5LM Metal1..Metal5 and Via1..Via4, bottom to top.
METALS = (34, 36, 42, 46, 81)
VIAS = (35, 38, 40, 41)
# The upper four metals and three vias the top-level routes are drawn on, and
# the widths (um) and via dimensions the two routers name.
M2, M3, M4, M5 = METALS[1:]
VIA2, VIA3, VIA4 = VIAS[1:]
M4_W, M5_W = 0.50, 0.50
SUPPLY_W = 1.60
VIA_CUT = 0.26
VIA_PAD = 0.50
DUALGATE = 55
DUALGATE_ENCLOSURE = 0.4
# The most vertices ``gds_bytes`` leaves in one polygon: the compact periphery's
# Dualgate with its holes would overrun a GDS record.
GDS_MAX_VERTICES = 4000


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


def placed_pins(layout, top):
    """``pin_point(cell_name, layer, pin_name) -> (x, y)`` over the cells placed in ``top``.

    A lookup takes the first text of the pin name drawn on the cell itself,
    on (layer, 10), moves it by the placement of that cell's instance in
    ``top`` and rounds to three decimals; a cell placed in ``top`` more than
    once is read at its last placement. A missing pin text raises.
    """
    dbu = layout.dbu
    trans = {inst.cell.name: inst.dtrans for inst in top.each_inst()}

    def pin_point(cell_name, layer, pin_name):
        if cell_name not in trans:
            raise ValueError(f"No {cell_name} instance in {top.name}")
        for s in layout.cell(cell_name).shapes(layout.layer(layer, 10)).each():
            if s.is_text() and s.text.string == pin_name:
                pt = trans[cell_name] * db.DPoint(s.text.x * dbu, s.text.y * dbu)
                return round(pt.x, 3), round(pt.y, 3)
        raise ValueError(f"Missing pin {cell_name}.{pin_name} on layer {layer}")

    return pin_point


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


def gds_bytes(layout) -> bytes:
    """The byte-deterministic GDS2 stream of layout: no timestamp, polygons cut at GDS_MAX_VERTICES.

    Serialized in memory, the bytes are the ones ``layout.write`` gives a file under these options.
    """
    options = db.SaveLayoutOptions()
    options.format = "GDS2"
    options.gds2_write_timestamps = False
    options.gds2_max_vertex_count = GDS_MAX_VERTICES
    return layout.write_bytes(options)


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


def place_bbox_origin(top, cell, target_xy, *, mirror_x_axis=False):
    """Place ``cell`` so its bounding-box lower-left lands at ``target_xy`` (um).

    ``mirror_x_axis`` flips the cell about the x-axis (south edge to north) first.
    """
    mirror = db.DTrans(db.DTrans.M0 if mirror_x_axis else db.DTrans.R0)
    b = mirror * cell.dbbox()
    dx = round(target_xy[0] - b.left, 3)
    dy = round(target_xy[1] - b.bottom, 3)
    trans = db.DTrans(dx, dy) * mirror
    top.insert(db.DCellInstArray(cell.cell_index(), trans))
    return trans


class OrthogonalEmitter:
    """Orthogonal geometry emitter on a top cell: every coordinate it takes snaps to the 5 nm grid."""

    def __init__(self, layout: db.Layout, top: db.Cell):
        self.layout = layout
        self.top = top
        self.dbu = layout.dbu

    def rect(self, layer: int, x0: float, y0: float, x1: float, y1: float, datatype: int = 0) -> None:
        bx = db.DBox(snap_grid(min(x0, x1)), snap_grid(min(y0, y1)),
                     snap_grid(max(x0, x1)), snap_grid(max(y0, y1)))
        self.top.shapes(self.layout.layer(layer, datatype)).insert(bx)

    def seg(self, layer: int, x0: float, y0: float, x1: float, y1: float, width: float) -> None:
        x0, y0, x1, y1 = snap_grid(x0), snap_grid(y0), snap_grid(x1), snap_grid(y1)
        if abs(x0 - x1) > 1e-6 and abs(y0 - y1) > 1e-6:
            raise ValueError(f"Non-orthogonal segment on layer {layer}: ({x0},{y0})->({x1},{y1})")
        h = width / 2.0
        self.rect(layer, min(x0, x1) - h, min(y0, y1) - h, max(x0, x1) + h, max(y0, y1) + h)

    def via(self, bot: int, cut: int, top: int, x: float, y: float, pad: float = VIA_PAD) -> None:
        x, y = snap_grid(x), snap_grid(y)
        self.seg(bot, x, y, x, y, pad)
        self.seg(cut, x, y, x, y, VIA_CUT)
        self.seg(top, x, y, x, y, pad)

    def via2(self, x: float, y: float) -> None:
        self.via(M2, VIA2, M3, x, y)

    def via3(self, x: float, y: float) -> None:
        self.via(M3, VIA3, M4, x, y)

    def via4(self, x: float, y: float) -> None:
        self.via(M4, VIA4, M5, x, y)

    def via_array(self, bot: int, cut: int, top: int, x: float, y: float, pitch: float = 0.64, cols: int = 2, rows: int = 2) -> None:
        x0 = x - (cols - 1) * pitch / 2.0
        y0 = y - (rows - 1) * pitch / 2.0
        w = (cols - 1) * pitch + VIA_PAD
        h = (rows - 1) * pitch + VIA_PAD
        self.rect(bot, x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        self.rect(top, x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        for ci in range(cols):
            for ri in range(rows):
                self.seg(cut, x0 + ci * pitch, y0 + ri * pitch, x0 + ci * pitch, y0 + ri * pitch, VIA_CUT)

    def label(self, layer: int, text: str, x: float, y: float) -> None:
        x, y = snap_grid(x), snap_grid(y)
        self.top.shapes(self.layout.layer(layer, 10)).insert(db.DText(text, x, y))


def escape_array_pins(
    rt: OrthogonalEmitter,
    array_cell: db.Cell,
    array_trans: db.DTrans,
    needed_pins: list[str],
) -> dict[str, tuple[str, float, float, float]]:
    """Obstacle-aware escape for all needed Metal5 pins of the placed array macro.

    Returns ``{pin_name: (side, die_x, die_y, width)}``, the width being that of the
    drop or stub, where:
      * ``side == "S"``: escaped vertically on M4 to ``y = arr_bottom - 3.0``
      * ``side == "N"``: escaped vertically on M4 to ``y = arr_top + 3.0``
      * ``side == "W"``: escaped horizontally on M5 to ``x = arr_left - 3.0``
      * ``side == "E"``: escaped horizontally on M5 to ``x = arr_right + 3.0``
    """
    ly = rt.layout
    dbu = ly.dbu
    m4 = db.Region(array_cell.begin_shapes_rec(ly.layer(M4, 0))).merged()
    m5 = db.Region(array_cell.begin_shapes_rec(ly.layer(M5, 0))).merged()
    v4 = db.Region(array_cell.begin_shapes_rec(ly.layer(VIA4, 0))).merged()
    ab = array_cell.dbbox()
    y_south, y_north = snap_grid(ab.bottom - 3.0), snap_grid(ab.top + 3.0)
    x_west, x_east = snap_grid(ab.left - 3.0), snap_grid(ab.right + 3.0)

    local_pins = {}
    for s in array_cell.shapes(ly.layer(M5, 10)).each():
        if s.is_text():
            local_pins[s.text.string] = (snap_grid(s.text.x * dbu), snap_grid(s.text.y * dbu))

    used_m4 = db.Region()
    used_m5 = db.Region()
    used_v4 = db.Region()
    escaped: dict[str, tuple[str, float, float, float]] = {}

    # Prefer routing supply/bus pins north/east and RSEL/CSEL pins south/west/east.
    def preferred_dirs(name: str) -> tuple[str, ...]:
        if name.startswith(("VDD", "VSS")):
            return ("N", "S")
        if name.startswith(("BLG_", "PLG_")):
            return ("N", "E", "W", "S")
        return ("S", "N")

    # Escape shorter islands first so wide horizontal buses don't consume narrow lanes
    pin_items = []
    for name in needed_pins:
        if name not in local_pins:
            raise ValueError(f"Missing pin {name} in array cell {array_cell.name}")
        px, py = local_pins[name]
        probe = db.Region(db.DBox(px - 0.05, py - 0.05, px + 0.05, py + 0.05).to_itype(dbu))
        island = m5.interacting(probe)
        if island.is_empty():
            raise ValueError(f"Pin {name} at ({px},{py}) does not sit on Metal5 in {array_cell.name}")
        pin_items.append((island.bbox().width(), name, px, py, island))
    pin_items.sort(key=lambda item: (item[0], item[1]))

    for _w, name, px, py, island in pin_items:
        ib = island.bbox().to_dtype(dbu)
        cy = snap_grid((ib.bottom + ib.top) / 2.0)
        pref_w = SUPPLY_W if name.startswith(("VDD", "VSS", "BLG_", "PLG_")) else M4_W
        widths_to_try = (pref_w, M4_W) if pref_w > M4_W else (M4_W,)
        m5_w = max(M5_W, min(pref_w, ib.height()))
        half_m5 = m5_w / 2.0
        m4_clear = round(0.30 / dbu)
        m5_clear = round(0.48 / dbu)
        v4_clear = round(0.28 / dbu)

        # Stay >= 0.30 um clear of ALL existing M4 (including own_m4, so we never create
        # a <0.28 um same-net M4.2a notch beside an internal array trunk!).
        other_m4 = m4 + used_m4
        other_m5 = (m5 - island) + used_m5

        # Check horizontal M5 reach left and right from the island
        xl = ib.left + half_m5
        while xl - 0.5 >= x_west:
            test = db.Region(
                db.DBox(xl - 0.5 - half_m5, cy - half_m5, ib.left + half_m5, cy + half_m5).to_itype(dbu)
            ).sized(m5_clear)
            if (other_m5 & test).is_empty():
                xl = snap_grid(xl - 0.5)
            else:
                break
        xr = ib.right - half_m5
        while xr + 0.5 <= x_east:
            test = db.Region(
                db.DBox(ib.right - half_m5, cy - half_m5, xr + 0.5 + half_m5, cy + half_m5).to_itype(dbu)
            ).sized(m5_clear)
            if (other_m5 & test).is_empty():
                xr = snap_grid(xr + 0.5)
            else:
                break

        # Try vertical M4 escape along [xl, xr] on a fine 0.2 um scan grid
        found = None
        cands = []
        x_scan = snap_grid(xl)
        while x_scan <= xr + 1e-6:
            cands.append(snap_grid(x_scan))
            x_scan = snap_grid(x_scan + 0.2)
        cands.sort(key=lambda v: abs(v - px))

        for w in widths_to_try:
            half_m4 = w / 2.0
            for direction in preferred_dirs(name):
                if direction in ("W", "E"):
                    continue
                y0, y1 = (y_south, cy) if direction == "S" else (cy, y_north)
                for cx in cands:
                    m4_box = db.DBox(cx - half_m4, min(y0, y1) - half_m4, cx + half_m4, max(y0, y1) + half_m4)
                    if not (other_m4 & db.Region(m4_box.to_itype(dbu)).sized(m4_clear)).is_empty():
                        continue
                    v4_box = db.DBox(cx - VIA_CUT / 2, cy - VIA_CUT / 2, cx + VIA_CUT / 2, cy + VIA_CUT / 2)
                    if not ((v4 + used_v4) & db.Region(v4_box.to_itype(dbu)).sized(v4_clear)).is_empty():
                        continue
                    m5_x0, m5_x1 = min(cx, ib.left + half_m5), max(cx, ib.right - half_m5)
                    m5_box = db.DBox(m5_x0 - half_m5, cy - half_m5, m5_x1 + half_m5, cy + half_m5)
                    if not (other_m5 & db.Region(m5_box.to_itype(dbu)).sized(m5_clear)).is_empty():
                        continue
                    found = (direction, cx, cy, y0, y1, m5_x0, m5_x1, w, m4_box, m5_box, v4_box)
                    break
                if found:
                    break
            if found:
                break

        if found:
            direction, cx, cy_val, y0, y1, m5_x0, m5_x1, w_used, m4_box, m5_box, v4_box = found
            p0 = array_trans * db.DPoint(m5_x0, cy_val)
            p1 = array_trans * db.DPoint(m5_x1, cy_val)
            rt.seg(M5, p0.x, p0.y, p1.x, p1.y, m5_w)
            vp = array_trans * db.DPoint(cx, cy_val)
            rt.via4(vp.x, vp.y)
            m0 = array_trans * db.DPoint(cx, y0)
            m1 = array_trans * db.DPoint(cx, y1)
            rt.seg(M4, m0.x, m0.y, m1.x, m1.y, w_used)
            used_m4 += db.Region(m4_box.to_itype(dbu))
            used_m5 += db.Region(m5_box.to_itype(dbu))
            used_v4 += db.Region(v4_box.to_itype(dbu))
            end_pt = array_trans * db.DPoint(cx, y_south if direction == "S" else y_north)
            escaped[name] = (direction, snap_grid(end_pt.x), snap_grid(end_pt.y), w_used)
            continue

        # Fallback: direct horizontal M5 escape out the West or East boundary of the array
        if xl <= x_west + 0.6:
            m5_box = db.DBox(x_west - half_m5, cy - half_m5, ib.left + half_m5, cy + half_m5)
            p0 = array_trans * db.DPoint(x_west, cy)
            p1 = array_trans * db.DPoint(ib.left + half_m5, cy)
            rt.seg(M5, p0.x, p0.y, p1.x, p1.y, m5_w)
            used_m5 += db.Region(m5_box.to_itype(dbu))
            escaped[name] = ("W", snap_grid(p0.x), snap_grid(p0.y), m5_w)
            continue
        if xr >= x_east - 0.6:
            m5_box = db.DBox(ib.right - half_m5, cy - half_m5, x_east + half_m5, cy + half_m5)
            p0 = array_trans * db.DPoint(ib.right - half_m5, cy)
            p1 = array_trans * db.DPoint(x_east, cy)
            rt.seg(M5, p0.x, p0.y, p1.x, p1.y, m5_w)
            used_m5 += db.Region(m5_box.to_itype(dbu))
            escaped[name] = ("E", snap_grid(p1.x), snap_grid(p1.y), m5_w)
            continue

        raise RuntimeError(f"Could not escape array pin {name} at local ({px},{py}) in {array_cell.name}")

    return escaped


def route_select_channels(
    rt: OrthogonalEmitter,
    select_pairs: list[tuple[str, str]],
    dig_m4: dict[str, tuple[float, float]],
    arr_esc: dict[str, tuple[str, float, float, float]],
    *,
    channel: int,
    channel_w: float,
    y_chan_base: float,
    y_chan_step: float,
    x_wrap_w: float,
    x_wrap_e: float,
    y_wrap_n: float,
    wrap_n_step: float,
    shelf_jog_step: float,
    y_shelf_jog: float,
    x_shelf_col: float,
    reserve_indirect_south: bool,
) -> float:
    """Route each select riser from ``dig_m4`` to its escaped array pin on one horizontal channel.

    ``select_pairs`` are ``(digital_pin, array_pin)`` in channel order. The
    ``dig_m4[digital_pin]`` Metal4 riser runs north to channel ``i``, at
    ``y_chan_base + i * y_chan_step``, and meets ``arr_esc[array_pin]`` there on
    ``channel`` (Metal3 or Metal5), ``channel_w`` wide, joined to the Metal4
    risers and drops by Via3 or Via4. A south escape whose column stays 1.1 um
    clear of every riser and reserved drop is met on its own column; any other
    south escape rises to the next jog line from ``y_shelf_jog``, stepping by
    ``shelf_jog_step``, runs on the channel to a column allocated from
    ``x_shelf_col`` clear of them all, and drops to its channel. A west or an
    east escape is met at the next wrap column of ``x_wrap_w`` or ``x_wrap_e``,
    1.8 um apart; a north one also wraps at the next line of ``y_wrap_n``,
    ``wrap_n_step`` apart, before it runs west to the escape on the channel.

    Returns the west wrap x the escapes have left, for the trunk hookup of a
    west-escaped supply. ``reserve_indirect_south`` holds the columns of the
    jogging south escapes as well, whose drops reach up to the jog lines.
    """
    channel_via = {M3: rt.via3, M5: rt.via4}[channel]
    dig_xs = [dig_m4[dpin][0] for dpin, _ in select_pairs]
    used_drop_xs: list[float] = list(dig_xs)
    south_direct_xs: set[str] = set()
    for _dpin, apin in select_pairs:
        side, ax, _ay, _w = arr_esc[apin]
        if (
            side == "S"
            and all(abs(ax - dx) >= 1.1 for dx in dig_xs)
            and all(abs(ax - ux) >= 1.1 for ux in used_drop_xs)
        ):
            south_direct_xs.add(apin)
            used_drop_xs.append(ax)
    if reserve_indirect_south:
        for _dpin, apin in select_pairs:
            side, ax, _ay, _w = arr_esc[apin]
            if side == "S" and apin not in south_direct_xs:
                used_drop_xs.append(ax)

    def alloc_clear_drop_x() -> float:
        nonlocal x_shelf_col
        while any(abs(x_shelf_col - ux) < 1.1 for ux in used_drop_xs):
            x_shelf_col = snap_grid(x_shelf_col + 1.2)
        val = x_shelf_col
        used_drop_xs.append(val)
        x_shelf_col = snap_grid(x_shelf_col + 1.2)
        return val

    for idx, (dpin, apin) in enumerate(select_pairs):
        y_ch = snap_grid(y_chan_base + idx * y_chan_step)
        dx, dy = dig_m4[dpin]
        side, ax, ay, _aw = arr_esc[apin]
        rt.seg(M4, dx, dy, dx, y_ch, M4_W)
        channel_via(dx, y_ch)
        if side == "S":
            if apin in south_direct_xs:
                rt.seg(channel, dx, y_ch, ax, y_ch, channel_w)
                channel_via(ax, y_ch)
                rt.seg(M4, ax, y_ch, ax, ay, M4_W)
            else:
                yj = snap_grid(y_shelf_jog)
                y_shelf_jog = snap_grid(y_shelf_jog + shelf_jog_step)
                xm = alloc_clear_drop_x()
                rt.seg(M4, ax, yj, ax, ay, M4_W)
                channel_via(ax, yj)
                rt.seg(channel, ax, yj, xm, yj, channel_w)
                channel_via(xm, yj)
                rt.seg(M4, xm, y_ch, xm, yj, M4_W)
                channel_via(xm, y_ch)
                rt.seg(channel, dx, y_ch, xm, y_ch, channel_w)
        elif side == "W":
            xw = snap_grid(x_wrap_w)
            x_wrap_w = snap_grid(x_wrap_w - 1.8)
            rt.seg(channel, dx, y_ch, xw, y_ch, channel_w)
            channel_via(xw, y_ch)
            rt.seg(M4, xw, y_ch, xw, ay, M4_W)
            rt.via4(xw, ay)
            rt.seg(M5, xw, ay, ax, ay, M5_W)
        elif side == "E":
            xe = snap_grid(x_wrap_e)
            x_wrap_e = snap_grid(x_wrap_e + 1.8)
            rt.seg(channel, dx, y_ch, xe, y_ch, channel_w)
            channel_via(xe, y_ch)
            rt.seg(M4, xe, y_ch, xe, ay, M4_W)
            rt.via4(xe, ay)
            rt.seg(M5, xe, ay, ax, ay, M5_W)
        else:
            xe = snap_grid(x_wrap_e)
            x_wrap_e = snap_grid(x_wrap_e + 1.8)
            yn = snap_grid(y_wrap_n)
            y_wrap_n = snap_grid(y_wrap_n + wrap_n_step)
            rt.seg(channel, dx, y_ch, xe, y_ch, channel_w)
            channel_via(xe, y_ch)
            rt.seg(M4, xe, y_ch, xe, yn, M4_W)
            channel_via(xe, yn)
            rt.seg(channel, xe, yn, ax, yn, channel_w)
            channel_via(ax, yn)
            rt.seg(M4, ax, yn, ax, ay, M4_W)
    return x_wrap_w


def connect_arr_to_m5_trunk(
    rt: OrthogonalEmitter,
    arr_esc: dict[str, tuple[str, float, float, float]],
    apin: str,
    y_trunk: float,
    *,
    north_m4_xs: list[tuple[float, float]],
    y_north_jog: list[float],
    x_detour_ref: list[float],
    x_wrap_w: float,
    w: float = SUPPLY_W,
) -> float:
    """Join escaped array pin ``apin`` to the horizontal Metal5 trunk at ``y_trunk``.

    Returns the x of the Metal4 column, ``w`` wide, that reaches the trunk. A
    north escape whose column clears every ``(x, width)`` of ``north_m4_xs``
    rises on its own escape width and joins the list; any other escape runs on
    Metal5 to the next detour column of ``x_detour_ref``, 3.0 um on per call,
    and rises from there. A north one jogs at the next line of ``y_north_jog``,
    2.4 um on per call, and a south one 4.0 um below its escape. A west escape
    takes the column 4.0 um west of ``x_wrap_w``, the west wrap x
    ``route_select_channels`` returns. The jog and detour cursors are
    one-element lists the caller keeps between its calls.
    """
    side, ax, ay, aw = arr_esc[apin]
    if side == "N":
        if all(abs(ax - nx) >= (aw + nw) / 2.0 + 0.5 for nx, nw in north_m4_xs):
            north_m4_xs.append((ax, aw))
            rt.seg(M4, ax, ay, ax, y_trunk, aw)
            rt.via4(ax, y_trunk)
            return ax
        yj = snap_grid(y_north_jog[0])
        y_north_jog[0] = snap_grid(y_north_jog[0] + 2.4)
        xd = snap_grid(x_detour_ref[0])
        x_detour_ref[0] = snap_grid(x_detour_ref[0] + 3.0)
        rt.seg(M4, ax, ay, ax, yj, aw)
        rt.via4(ax, yj)
        rt.seg(M5, ax, yj, xd, yj, aw)
        rt.via4(xd, yj)
        rt.seg(M4, xd, yj, xd, y_trunk, w)
        rt.via4(xd, y_trunk)
        return xd
    if side == "S":
        xd = snap_grid(x_detour_ref[0])
        x_detour_ref[0] = snap_grid(x_detour_ref[0] + 3.0)
        y_s = snap_grid(ay - 4.0)
        rt.seg(M4, ax, ay, ax, y_s, aw)
        rt.via4(ax, y_s)
        rt.seg(M5, ax, y_s, xd, y_s, aw)
        rt.via4(xd, y_s)
        rt.seg(M4, xd, y_s, xd, y_trunk, w)
        rt.via4(xd, y_trunk)
        return xd
    if side == "E":
        xd = snap_grid(x_detour_ref[0])
        x_detour_ref[0] = snap_grid(x_detour_ref[0] + 3.0)
        rt.seg(M5, ax, ay, xd, ay, aw)
        rt.via4(xd, ay)
        rt.seg(M4, xd, ay, xd, y_trunk, w)
        rt.via4(xd, y_trunk)
        return xd
    xd = snap_grid(x_wrap_w - 4.0)
    rt.seg(M5, ax, ay, xd, ay, aw)
    rt.via4(xd, ay)
    rt.seg(M4, xd, ay, xd, y_trunk, w)
    rt.via4(xd, y_trunk)
    return xd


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


def metal_stack_graph(layout, top, *, extract=True, store=None, first=METALS[0]):
    """Register top's metal and via layers in a LayoutToNetlist over the GF180 stack.

    The stack is read from ``first``, a number of METALS: M1 registers the
    five metals and four vias, M2 the four metals and three vias the
    top-level routes are drawn on. Returns ``(graph, conductors, island)``:
    ``conductors`` maps a layer number to its region and ``island(number,
    point)`` is the cluster id of the conductor there. A caller that
    registers device layers passes ``extract=False``, adds them to
    ``conductors`` and calls ``graph.extract_netlist()`` itself; ``island``
    reads the live dict, so it probes those additions too.

    The regions are merged flat unless ``store``, a ``db.DeepShapeStore``,
    is given: then they are deep, and a large hierarchical stream probes in
    seconds rather than minutes. The netlist borrows the store instead of
    owning it, so the caller keeps the store alive until it has probed its
    last point.
    """
    bottom = METALS.index(first)
    metals, vias = METALS[bottom:], VIAS[bottom:]
    if store is None:
        graph = db.LayoutToNetlist(top.name, layout.dbu)

        def region(number):
            return db.Region(top.begin_shapes_rec(layout.layer(number, 0))).merged()
    else:
        graph = db.LayoutToNetlist(store)

        def region(number):
            return db.Region(top.begin_shapes_rec(layout.layer(number, 0)), store)

    conductors = {}
    for number in metals:
        layer = region(number)
        graph.register(layer, f"metal_{number}")
        graph.connect(layer)
        conductors[number] = layer
    for lower, number, upper in zip(metals, vias, metals[1:]):
        layer = region(number)
        graph.register(layer, f"via_{number}")
        graph.connect(layer)
        graph.connect(conductors[lower], layer)
        graph.connect(layer, conductors[upper])
    if extract:
        graph.extract_netlist()

    def island(number, point):
        net = graph.probe_net(conductors[number], point)
        if net is None:
            raise ValueError(f"No {number}/0 conductor at {point}")
        return net.cluster_id

    return graph, conductors, island


def net_leaves_cell(graph, conductor, point, cell_name):
    """Whether the net under ``point`` um reaches beyond the placed ``cell_name``.

    ``graph`` and ``conductor`` come from a hierarchical ``metal_stack_graph``
    (one with a store), where ``probe_net`` returns the net of the highest
    circuit it reaches: a pin left open stays in its own cell's circuit. A
    missing conductor raises.
    """
    net = graph.probe_net(conductor, point)
    if net is None:
        raise ValueError(f"No conductor at {point}")
    return net.circuit().name != cell_name


def opens_and_shorts(expected_nets, cluster_at):
    """The opens and shorts among ``expected_nets``, ``{net: [(layer, x, y), ...]}``.

    ``cluster_at(layer, x, y)`` gives the cluster id of the conductor under a
    point in um. A net whose points fall on more than one cluster is an open,
    ``{"net": name, "clusters": [the id at each point]}``; nets that share a
    cluster are a short, their names listed together. Nets are read in name
    order, and so are the opens and the shorts.
    """
    opens = []
    cluster_to_net = {}
    for net_name, pts in sorted(expected_nets.items()):
        cids = [cluster_at(layer, x, y) for layer, x, y in pts]
        if len(set(cids)) != 1:
            opens.append({"net": net_name, "clusters": cids})
        else:
            cluster_to_net.setdefault(cids[0], []).append(net_name)
    shorts = [names for names in cluster_to_net.values() if len(names) > 1]
    return opens, shorts
