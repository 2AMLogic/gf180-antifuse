"""Pad-free orthogonal router for ``antifuse_macro``.

Composes ``antifuse_digital_top``, ``demo_legs``, and the selected array macro
(``region_i``, ``array_32x32``, or ``demo_top``) inside the fixed
``(0, 0)-(896, 1274) um`` core macro outline with:
  * zero ``37/0`` bondpad glass openings,
  * drawn + pin-purpose (``46/10``, ``81/10``) shapes and texts for all 25
    perimeter boundary pins at identical coordinates across all variants,
  * non-stacked vias everywhere,
  * antenna-jumpered ``M4 -> M3 -> M2 -> M3 -> M4`` paths on bare gate inputs
    (the 5 digital inputs and ``VCLAMP``) so even standalone ``antifuse_macro``
    without pad ESD diodes has massive margin against ``ANT.1``..``ANT.16``.
"""
from __future__ import annotations

import klayout.db as db

import macro_config as mcfg

M1, VIA1, M2, VIA2, M3, VIA3, M4, VIA4, M5 = 34, 35, 36, 38, 42, 40, 46, 41, 81
M2_W, M3_W, M4_W, M5_W = 0.28, 0.42, 0.50, 0.50
PWR_W = 4.00
SUPPLY_W = 1.60
VPP_W = 3.20
VIA_CUT = 0.26
VIA_PAD = 0.50


def _r(v: float) -> float:
    """Snap to the GF180D 0.005 um (5 nm) manufacturing grid."""
    return round(round(float(v) / 0.005) * 0.005, 3)


class MacroRouter:
    """Orthogonal geometry emitter on the ``antifuse_macro`` top cell."""

    def __init__(self, layout: db.Layout, top: db.Cell):
        self.layout = layout
        self.top = top
        self.dbu = layout.dbu

    def rect(self, layer: int, x0: float, y0: float, x1: float, y1: float, datatype: int = 0) -> None:
        bx = db.DBox(_r(min(x0, x1)), _r(min(y0, y1)), _r(max(x0, x1)), _r(max(y0, y1)))
        self.top.shapes(self.layout.layer(layer, datatype)).insert(bx)

    def seg(self, layer: int, x0: float, y0: float, x1: float, y1: float, width: float) -> None:
        x0, y0, x1, y1 = _r(x0), _r(y0), _r(x1), _r(y1)
        if abs(x0 - x1) > 1e-6 and abs(y0 - y1) > 1e-6:
            raise ValueError(f"Non-orthogonal segment on layer {layer}: ({x0},{y0})->({x1},{y1})")
        h = width / 2.0
        self.rect(layer, min(x0, x1) - h, min(y0, y1) - h, max(x0, x1) + h, max(y0, y1) + h)

    def via(self, bot: int, cut: int, top: int, x: float, y: float, pad: float = VIA_PAD) -> None:
        x, y = _r(x), _r(y)
        self.seg(bot, x, y, x, y, pad)
        self.seg(cut, x, y, x, y, VIA_CUT)
        self.seg(top, x, y, x, y, pad)

    def via2(self, x: float, y: float) -> None:
        self.via(M2, VIA2, M3, x, y)

    def via3(self, x: float, y: float) -> None:
        self.via(M3, VIA3, M4, x, y)

    def via4(self, x: float, y: float) -> None:
        self.via(M4, VIA4, M5, x, y)

    def via_array(
        self,
        bot: int,
        cut: int,
        top: int,
        x: float,
        y: float,
        pitch: float = 0.64,
        cols: int = 2,
        rows: int = 2,
    ) -> None:
        x, y = _r(x), _r(y)
        x0 = x - (cols - 1) * pitch / 2.0
        y0 = y - (rows - 1) * pitch / 2.0
        w = (cols - 1) * pitch + VIA_PAD
        h = (rows - 1) * pitch + VIA_PAD
        self.rect(bot, x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        self.rect(top, x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        for ci in range(cols):
            for ri in range(rows):
                cx = _r(x0 + ci * pitch)
                cy = _r(y0 + ri * pitch)
                self.seg(cut, cx, cy, cx, cy, VIA_CUT)

    def label(self, layer: int, text: str, x: float, y: float) -> None:
        x, y = _r(x), _r(y)
        self.top.shapes(self.layout.layer(layer, 10)).insert(db.DText(text, x, y))


def emit_boundary_frame_and_pins(rt: MacroRouter) -> None:
    """Emit the ``0/0`` ``PR_bndry`` box and all 25 drawn + pin-purpose boundary ports."""
    rt.rect(mcfg.PR_BNDRY[0], *mcfg.MACRO_BBOX_UM, datatype=mcfg.PR_BNDRY[1])
    for pin in mcfg.BOUNDARY_PINS:
        for layer_name, rect in pin.all_ports:
            gds_l = mcfg.GDS_LAYER_OF_METAL[layer_name]
            rt.rect(gds_l, *rect, datatype=0)
            rt.rect(gds_l, *rect, datatype=10)
        rt.label(pin.gds_layer, pin.name, *pin.label_um)


def read_subcell_pins(
    cell: db.Cell,
    layout: db.Layout,
    trans: db.DTrans,
    layers: tuple[int, ...],
) -> dict[str, tuple[float, float, int]]:
    """Return ``{pin_name: (macro_x, macro_y, metal_layer)}`` for all text labels on ``layers``."""
    dbu = layout.dbu
    pins: dict[str, tuple[float, float, int]] = {}
    for layer in layers:
        for s in cell.shapes(layout.layer(layer, 10)).each():
            if s.is_text():
                pt = trans * db.DPoint(s.text.x * dbu, s.text.y * dbu)
                pins[s.text.string] = (_r(pt.x), _r(pt.y), layer)
    return pins


def escape_array_pins(
    rt: MacroRouter,
    array_cell: db.Cell,
    array_trans: db.DTrans,
    needed_pins: list[str],
) -> dict[str, tuple[str, float, float, float]]:
    """Obstacle-aware escape for all needed Metal5 pins of the placed array macro."""
    ly = rt.layout
    dbu = ly.dbu
    m4 = db.Region(array_cell.begin_shapes_rec(ly.layer(M4, 0))).merged()
    m5 = db.Region(array_cell.begin_shapes_rec(ly.layer(M5, 0))).merged()
    v4 = db.Region(array_cell.begin_shapes_rec(ly.layer(VIA4, 0))).merged()
    ab = array_cell.dbbox()
    y_south, y_north = _r(ab.bottom - 3.0), _r(ab.top + 3.0)
    x_west, x_east = _r(ab.left - 3.0), _r(ab.right + 3.0)

    local_pins = {}
    for s in array_cell.shapes(ly.layer(M5, 10)).each():
        if s.is_text():
            local_pins[s.text.string] = (_r(s.text.x * dbu), _r(s.text.y * dbu))

    used_m4 = db.Region()
    used_m5 = db.Region()
    used_v4 = db.Region()
    escaped: dict[str, tuple[str, float, float, float]] = {}

    def preferred_dirs(name: str) -> tuple[str, ...]:
        if name.startswith(("VDD", "VSS")):
            return ("N", "S")
        if name.startswith(("BLG_", "PLG_")):
            return ("N", "E", "W", "S")
        return ("S", "N")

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
        cy = _r((ib.bottom + ib.top) / 2.0)
        pref_w = SUPPLY_W if name.startswith(("VDD", "VSS", "BLG_", "PLG_")) else M4_W
        widths_to_try = (pref_w, M4_W) if pref_w > M4_W else (M4_W,)
        m5_w = max(M5_W, min(pref_w, ib.height()))
        half_m5 = m5_w / 2.0
        m4_clear = round(0.30 / dbu)
        m5_clear = round(0.48 / dbu)
        v4_clear = round(0.28 / dbu)

        other_m4 = m4 + used_m4
        other_m5 = (m5 - island) + used_m5

        xl = ib.left + half_m5
        while xl - 0.5 >= x_west:
            test = db.Region(
                db.DBox(xl - 0.5 - half_m5, cy - half_m5, ib.left + half_m5, cy + half_m5).to_itype(dbu)
            ).sized(m5_clear)
            if (other_m5 & test).is_empty():
                xl = _r(xl - 0.5)
            else:
                break
        xr = ib.right - half_m5
        while xr + 0.5 <= x_east:
            test = db.Region(
                db.DBox(ib.right - half_m5, cy - half_m5, xr + 0.5 + half_m5, cy + half_m5).to_itype(dbu)
            ).sized(m5_clear)
            if (other_m5 & test).is_empty():
                xr = _r(xr + 0.5)
            else:
                break

        found = None
        cands = []
        x_scan = _r(xl)
        while x_scan <= xr + 1e-6:
            cands.append(_r(x_scan))
            x_scan = _r(x_scan + 0.2)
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
            escaped[name] = (direction, _r(end_pt.x), _r(end_pt.y), w_used)
            continue

        if xl <= x_west + 0.6:
            m5_box = db.DBox(x_west - half_m5, cy - half_m5, ib.left + half_m5, cy + half_m5)
            p0 = array_trans * db.DPoint(x_west, cy)
            p1 = array_trans * db.DPoint(ib.left + half_m5, cy)
            rt.seg(M5, p0.x, p0.y, p1.x, p1.y, m5_w)
            used_m5 += db.Region(m5_box.to_itype(dbu))
            escaped[name] = ("W", _r(p0.x), _r(p0.y), m5_w)
            continue
        if xr >= x_east - 0.6:
            m5_box = db.DBox(ib.right - half_m5, cy - half_m5, x_east + half_m5, cy + half_m5)
            p0 = array_trans * db.DPoint(ib.right - half_m5, cy)
            p1 = array_trans * db.DPoint(x_east, cy)
            rt.seg(M5, p0.x, p0.y, p1.x, p1.y, m5_w)
            used_m5 += db.Region(m5_box.to_itype(dbu))
            escaped[name] = ("E", _r(p1.x), _r(p1.y), m5_w)
            continue

        raise RuntimeError(f"Could not escape array pin {name} at local ({px},{py}) in {array_cell.name}")

    return escaped


def route_macro(
    rt: MacroRouter,
    variant: str,
    digital_cell: db.Cell,
    digital_trans: db.DTrans,
    legs_cell: db.Cell,
    legs_trans: db.DTrans,
    array_cell: db.Cell,
    array_trans: db.DTrans,
) -> dict:
    """Route ``antifuse_macro`` for ``variant`` and return route metadata."""
    emit_boundary_frame_and_pins(rt)

    dig_pins = read_subcell_pins(digital_cell, rt.layout, digital_trans, (M2, M5))
    legs_pins = read_subcell_pins(legs_cell, rt.layout, legs_trans, (M3,))
    dig_bbox = digital_trans * digital_cell.dbbox()
    legs_bbox = legs_trans * legs_cell.dbbox()
    arr_bbox = array_trans * array_cell.dbbox()

    # 1. Connect all 4 digital M5 supply straps (2 VSS + 2 VDD) to BOTH the West M4 PDN bars
    #    (via non-stacked M4 -> M3 bridges so x=0..16.32 has zero M5) AND the South-East M5 bars!
    _, y_vss_lo, _ = dig_pins["VSS"]
    _, y_vdd_lo, _ = dig_pins["VDD"]
    y_vss_hi = _r(y_vss_lo + 89.600)
    y_vdd_hi = _r(y_vdd_lo + 89.600)
    x_strap_l = _r(dig_bbox.left + 11.000)
    x_strap_r = _r(dig_bbox.right - 11.000)

    for y_s in (y_vss_lo, y_vss_hi):
        rt.seg(M5, 43.000, y_s, x_strap_l, y_s, 3.60)
        rt.via_array(M4, VIA4, M5, 43.000, y_s, pitch=0.70, cols=4, rows=4)
        rt.seg(M4, 43.000, _r(y_s - 4.000), 43.000, y_s, PWR_W)
        rt.via_array(M3, VIA3, M4, 43.000, _r(y_s - 4.000), pitch=0.70, cols=4, rows=4)
        rt.seg(M3, 3.920, _r(y_s - 4.000), 43.000, _r(y_s - 4.000), PWR_W)
        rt.via_array(M3, VIA3, M4, 3.920, _r(y_s - 4.000), pitch=0.70, cols=4, rows=4)

    for y_s in (y_vdd_lo, y_vdd_hi):
        rt.seg(M5, 50.000, y_s, x_strap_l, y_s, 3.60)
        rt.via_array(M4, VIA4, M5, 50.000, y_s, pitch=0.70, cols=4, rows=4)
        rt.seg(M4, 50.000, _r(y_s - 4.000), 50.000, y_s, PWR_W)
        rt.via_array(M3, VIA3, M4, 50.000, _r(y_s - 4.000), pitch=0.70, cols=4, rows=4)
        rt.seg(M3, 12.320, _r(y_s - 4.000), 50.000, _r(y_s - 4.000), PWR_W)
        rt.via_array(M3, VIA3, M4, 12.320, _r(y_s - 4.000), pitch=0.70, cols=4, rows=4)

    # Stitch East side of digital lower VSS / VDD straps into South-East M5 bars (y=36.0, y=72.0)
    rt.seg(M5, x_strap_r, y_vss_lo, 308.000, y_vss_lo, 3.60)
    rt.via_array(M4, VIA4, M5, 308.000, y_vss_lo, pitch=0.70, cols=4, rows=4)
    rt.seg(M4, 308.000, 36.000, 308.000, y_vss_lo, PWR_W)
    rt.via_array(M4, VIA4, M5, 308.000, 36.000, pitch=0.70, cols=4, rows=4)
    rt.seg(M5, 308.000, 36.000, 340.000, 36.000, PWR_W)

    rt.seg(M5, x_strap_r, y_vdd_lo, 316.000, y_vdd_lo, 3.60)
    rt.via_array(M4, VIA4, M5, 316.000, y_vdd_lo, pitch=0.70, cols=4, rows=4)
    rt.seg(M4, 316.000, 72.000, 316.000, y_vdd_lo, PWR_W)
    rt.via_array(M4, VIA4, M5, 316.000, 72.000, pitch=0.70, cols=4, rows=4)
    rt.seg(M5, 316.000, 72.000, 340.000, 72.000, PWR_W)

    # 2. Step all used digital north M2 pins up to M4 north of the digital macro.
    if variant == "array_32x32":
        n_rows, n_cols = 32, 32
    elif variant == "region_i":
        n_rows, n_cols = 32, 11
    else:
        n_rows, n_cols = 3, 3

    host_order = ("clk", "rst_n", "sclk", "mosi", "miso", "miso_oe", "cs_n", "busy")
    legs_dig = ("prog_en", "read_en", "sense_in")
    arr_row_dig = [f"row_onehot[{i}]" for i in range(n_rows)]
    arr_col_dig = [f"col_onehot[{i}]" for i in range(n_cols)]
    used_dig = list(host_order) + list(legs_dig) + arr_row_dig + arr_col_dig

    used_dig_sorted = sorted(used_dig, key=lambda n: dig_pins[n][0])
    dig_m4: dict[str, tuple[float, float]] = {}
    y_dig_clear = _r(dig_bbox.top + 1.800)
    for idx, name in enumerate(used_dig_sorted):
        px, _py, layer = dig_pins[name]
        if layer != M2:
            raise ValueError(f"Expected digital.{name} on M2, got {layer}")
        y_start = _r(dig_bbox.top - M2_W / 2.0)
        y_v2 = _r(y_dig_clear + (0.0 if idx % 2 == 0 else 2.2))
        y_v3 = _r(y_v2 + 1.1)
        rt.seg(M2, px, y_start, px, y_v2, M2_W)
        rt.via2(px, y_v2)
        rt.seg(M3, px, y_v2, px, y_v3, M3_W)
        rt.via3(px, y_v3)
        dig_m4[name] = (px, y_v3)

    # 3. Route 8 host digital signals to South Metal4 boundary pins using antenna-jumpered
    #    M4 (short jumper) -> M3 (west) -> M2 (south drop under West PDN M3) -> M3 (east) -> M4 (pin).
    for idx, dpin in enumerate(host_order):
        dx, dy = dig_m4[dpin]
        pin_x = mcfg.PINS_BY_NAME[dpin].label_um[0]
        y_bus = _r(299.000 + idx * 2.400)
        x_west_tr = _r(20.000 + idx * 2.400)
        y_south_bus = _r(15.000 + idx * 2.400)
        rt.seg(M4, dx, dy, dx, y_bus, M4_W)
        rt.via3(dx, y_bus)
        rt.seg(M3, x_west_tr, y_bus, dx, y_bus, M3_W)
        rt.via2(x_west_tr, y_bus)
        rt.seg(M2, x_west_tr, y_south_bus, x_west_tr, y_bus, 0.40)
        rt.via2(x_west_tr, y_south_bus)
        rt.seg(M3, x_west_tr, y_south_bus, pin_x, y_south_bus, M3_W)
        rt.via3(pin_x, y_south_bus)
        rt.seg(M4, pin_x, 4.000, pin_x, y_south_bus, 1.12)

    # 4. Escape all 9 demo_legs M4 pins cleanly north to y_legs_top = 451.800.
    y_legs_top = _r(legs_bbox.top + 3.000)
    legs_m4: dict[str, tuple[float, float]] = {}
    for pname, (px, py, _layer) in sorted(legs_pins.items()):
        rt.seg(M4, px, py, px, y_legs_top, 0.42)
        legs_m4[pname] = (px, y_legs_top)

    # 5. Route Digital <-> demo_legs (prog_en, read_en, sense_in) via gap x = 248..260.
    for dpin, lpin, y_bot, x_gap, y_top in (
        ("prog_en", "PROG_EN", 324.000, 248.000, 456.000),
        ("read_en", "READ_EN", 328.000, 254.000, 460.000),
        ("sense_in", "RDATA", 332.000, 260.000, 464.000),
    ):
        dx, dy = dig_m4[dpin]
        lx, ly = legs_m4[lpin]
        rt.seg(M4, dx, dy, dx, y_bot, M4_W)
        rt.via4(dx, y_bot)
        rt.seg(M5, dx, y_bot, x_gap, y_bot, M5_W)
        rt.via4(x_gap, y_bot)
        rt.seg(M4, x_gap, y_bot, x_gap, y_top, M4_W)
        rt.via4(x_gap, y_top)
        rt.seg(M5, x_gap, y_top, lx, y_top, M5_W)
        rt.via4(lx, y_top)
        rt.seg(M4, lx, y_top, lx, ly, M4_W)

    # 6. Route demo_legs-only East supplies (VPP, VCLAMP, IREF, LEG_VDD) directly across the
    #    open East quadrant (y <= 490) to their East Metal5 boundary pins.
    # 6a. VPP (3.20 um wide low-resistance HV feed to East pin at y = 144.000)
    lx_vpp, ly_vpp = legs_m4["VPP"]
    rt.seg(M4, lx_vpp, ly_vpp, lx_vpp, 472.000, M4_W)
    rt.via4(lx_vpp, 472.000)
    rt.seg(M5, lx_vpp, 472.000, 838.000, 472.000, VPP_W)
    rt.via_array(M4, VIA4, M5, 838.000, 472.000)
    rt.seg(M4, 838.000, 144.000, 838.000, 472.000, VPP_W)
    rt.via_array(M4, VIA4, M5, 838.000, 144.000)
    rt.seg(M5, 838.000, 144.000, 892.000, 144.000, VPP_W)

    # 6b. VCLAMP (antenna-jumpered M4 -> M3 -> M2 -> M3 -> M4 -> M5 to East pin at y = 288.000)
    lx_vcl, ly_vcl = legs_m4["VCLAMP"]
    rt.seg(M4, lx_vcl, ly_vcl, lx_vcl, 478.000, M4_W)
    rt.via3(lx_vcl, 478.000)
    rt.seg(M3, lx_vcl, 478.000, 845.000, 478.000, 1.00)
    rt.via2(845.000, 478.000)
    rt.seg(M2, 845.000, 290.500, 845.000, 478.000, 1.00)
    rt.via2(845.000, 290.500)
    rt.seg(M3, 845.000, 290.500, 885.000, 290.500, 1.00)
    rt.via3(885.000, 290.500)
    rt.seg(M4, 885.000, 288.000, 885.000, 290.500, 1.00)
    rt.via4(885.000, 288.000)
    rt.seg(M5, 885.000, 288.000, 892.000, 288.000, 1.80)

    # 6c. IREF (y_pin = 324.000) and LEG_VDD (y_pin = 360.000)
    for lpin, y_leg_m5, x_e_col, y_pin in (
        ("IREF", 484.000, 850.000, 324.000),
        ("VDD", 490.000, 855.000, 360.000),
    ):
        lx, ly = legs_m4[lpin]
        rt.seg(M4, lx, ly, lx, y_leg_m5, M4_W)
        rt.via4(lx, y_leg_m5)
        rt.seg(M5, lx, y_leg_m5, x_e_col, y_leg_m5, SUPPLY_W)
        rt.via_array(M4, VIA4, M5, x_e_col, y_leg_m5)
        rt.seg(M4, x_e_col, y_pin, x_e_col, y_leg_m5, SUPPLY_W)
        rt.via_array(M4, VIA4, M5, x_e_col, y_pin)
        rt.seg(M5, x_e_col, y_pin, 892.000, y_pin, 1.80)

    # 7. Escape all active array pins using the obstacle-aware router.
    array_needed = (
        [f"RSEL_{i}" for i in range(n_rows)]
        + [f"CSEL_{i}" for i in range(n_cols)]
        + ["BLG_I", "PLG_I", "VDDH_I", "VDDL", "VSS"]
    )
    if variant == "array_32x32":
        array_needed += ["BLG_II", "PLG_II", "BLG_III", "PLG_III", "VDDH_II", "VDDH_III"]
    arr_esc = escape_array_pins(rt, array_cell, array_trans, array_needed)

    # 8. Route all row_onehot[i] -> RSEL_i and col_onehot[j] -> CSEL_j using Metal3
    #    horizontal trunks (0.54 um thick) instead of 1.19 um-thick Metal5 top-metal
    #    trunks so RSEL/CSEL nets stay well below the ANT.16_i_ANT.6 400 ratio limit.
    select_pairs = (
        [(f"row_onehot[{i}]", f"RSEL_{i}") for i in range(n_rows)]
        + [(f"col_onehot[{i}]", f"CSEL_{i}") for i in range(n_cols)]
    )
    y_chan_base = 512.000
    y_chan_step = 1.800
    x_wrap_w = 68.000
    x_wrap_e = 830.000
    y_wrap_n = 1118.000
    dig_xs = [dig_m4[dpin][0] for dpin, _ in select_pairs]
    used_drop_xs: list[float] = list(dig_xs)
    y_shelf_jog = 530.000 if variant == "demo_top" else 632.000
    x_shelf_col = 228.000

    def alloc_clear_drop_x() -> float:
        nonlocal x_shelf_col
        while any(abs(x_shelf_col - ux) < 1.1 for ux in used_drop_xs):
            x_shelf_col = _r(x_shelf_col + 1.2)
        val = x_shelf_col
        used_drop_xs.append(val)
        x_shelf_col = _r(x_shelf_col + 1.2)
        return val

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
    for _dpin, apin in select_pairs:
        side, ax, _ay, _w = arr_esc[apin]
        if side == "S" and apin not in south_direct_xs:
            used_drop_xs.append(ax)

    for idx, (dpin, apin) in enumerate(select_pairs):
        y_ch = _r(y_chan_base + idx * y_chan_step)
        dx, dy = dig_m4[dpin]
        side, ax, ay, _aw = arr_esc[apin]
        rt.seg(M4, dx, dy, dx, y_ch, M4_W)
        rt.via3(dx, y_ch)
        if side == "S":
            if apin in south_direct_xs:
                rt.seg(M3, dx, y_ch, ax, y_ch, M3_W)
                rt.via3(ax, y_ch)
                rt.seg(M4, ax, y_ch, ax, ay, M4_W)
            else:
                yj = _r(y_shelf_jog)
                y_shelf_jog = _r(y_shelf_jog + 1.1)
                xm = alloc_clear_drop_x()
                rt.seg(M4, ax, yj, ax, ay, M4_W)
                rt.via3(ax, yj)
                rt.seg(M3, ax, yj, xm, yj, M3_W)
                rt.via3(xm, yj)
                rt.seg(M4, xm, y_ch, xm, yj, M4_W)
                rt.via3(xm, y_ch)
                rt.seg(M3, dx, y_ch, xm, y_ch, M3_W)
        elif side == "W":
            xw = _r(x_wrap_w)
            x_wrap_w = _r(x_wrap_w - 1.8)
            rt.seg(M3, dx, y_ch, xw, y_ch, M3_W)
            rt.via3(xw, y_ch)
            rt.seg(M4, xw, y_ch, xw, ay, M4_W)
            rt.via4(xw, ay)
            rt.seg(M5, xw, ay, ax, ay, M5_W)
        elif side == "E":
            xe = _r(x_wrap_e)
            x_wrap_e = _r(x_wrap_e + 1.8)
            rt.seg(M3, dx, y_ch, xe, y_ch, M3_W)
            rt.via3(xe, y_ch)
            rt.seg(M4, xe, y_ch, xe, ay, M4_W)
            rt.via4(xe, ay)
            rt.seg(M5, xe, ay, ax, ay, M5_W)
        else:
            xe = _r(x_wrap_e)
            x_wrap_e = _r(x_wrap_e + 1.8)
            yn = _r(y_wrap_n)
            y_wrap_n = _r(y_wrap_n + 1.2)
            rt.seg(M3, dx, y_ch, xe, y_ch, M3_W)
            rt.via3(xe, y_ch)
            rt.seg(M4, xe, y_ch, xe, yn, M4_W)
            rt.via3(xe, yn)
            rt.seg(M3, xe, yn, ax, yn, M3_W)
            rt.via3(ax, yn)
            rt.seg(M4, ax, yn, ax, ay, M4_W)

    # 9. Array supplies & global buses -> East M5 pins and North M4 pins.
    north_m4_xs: list[tuple[float, float]] = [
        (mcfg.PINS_BY_NAME[sig].label_um[0], 1.68)
        for sig in ("PLG_I", "BLG_I_MON", "PLG_II", "BLG_II", "PLG_III", "BLG_III")
    ]
    for _dpin, apin in select_pairs:
        s_dir, ax_s, _ay_s, aw_s = arr_esc[apin]
        if s_dir == "N":
            north_m4_xs.append((ax_s, aw_s))
    y_north_jog = [1132.000]
    x_detour_ref = [846.000]

    def connect_arr_to_m5_trunk(apin: str, y_trunk: float, w: float = SUPPLY_W) -> float:
        side, ax, ay, aw = arr_esc[apin]
        if side == "N":
            if all(abs(ax - nx) >= (aw + nw) / 2.0 + 0.5 for nx, nw in north_m4_xs):
                north_m4_xs.append((ax, aw))
                rt.seg(M4, ax, ay, ax, y_trunk, aw)
                rt.via4(ax, y_trunk)
                return ax
            yj = _r(y_north_jog[0])
            y_north_jog[0] = _r(y_north_jog[0] + 2.4)
            xd = _r(x_detour_ref[0])
            x_detour_ref[0] = _r(x_detour_ref[0] + 3.0)
            rt.seg(M4, ax, ay, ax, yj, aw)
            rt.via4(ax, yj)
            rt.seg(M5, ax, yj, xd, yj, aw)
            rt.via4(xd, yj)
            rt.seg(M4, xd, yj, xd, y_trunk, w)
            rt.via4(xd, y_trunk)
            return xd
        if side == "S":
            xd = _r(x_detour_ref[0])
            x_detour_ref[0] = _r(x_detour_ref[0] + 3.0)
            y_s = _r(ay - 4.0)
            rt.seg(M4, ax, ay, ax, y_s, aw)
            rt.via4(ax, y_s)
            rt.seg(M5, ax, y_s, xd, y_s, aw)
            rt.via4(xd, y_s)
            rt.seg(M4, xd, y_s, xd, y_trunk, w)
            rt.via4(xd, y_trunk)
            return xd
        if side == "E":
            xd = _r(x_detour_ref[0])
            x_detour_ref[0] = _r(x_detour_ref[0] + 3.0)
            rt.seg(M5, ax, ay, xd, ay, aw)
            rt.via4(xd, ay)
            rt.seg(M4, xd, ay, xd, y_trunk, w)
            rt.via4(xd, y_trunk)
            return xd
        xd = _r(x_wrap_w - 4.0)
        rt.seg(M5, ax, ay, xd, ay, aw)
        rt.via4(xd, ay)
        rt.seg(M4, xd, ay, xd, y_trunk, w)
        rt.via4(xd, y_trunk)
        return xd

    # 9a. VSS_ANALOG (joins demo_legs.VSS + array.VSS + East pin at y = 432.000 via x = 860.000)
    lx_vss, ly_vss = legs_m4["VSS"]
    rt.seg(M4, lx_vss, ly_vss, lx_vss, 496.000, M4_W)
    rt.via4(lx_vss, 496.000)
    rt.seg(M5, lx_vss, 496.000, 860.000, 496.000, SUPPLY_W)
    rt.via_array(M4, VIA4, M5, 860.000, 496.000)
    ax_vss = connect_arr_to_m5_trunk("VSS", 1152.000, w=SUPPLY_W)
    rt.seg(M5, min(ax_vss, 860.000), 1152.000, max(ax_vss, 860.000), 1152.000, SUPPLY_W)
    rt.via_array(M4, VIA4, M5, 860.000, 1152.000)
    rt.seg(M4, 860.000, 432.000, 860.000, 1152.000, SUPPLY_W)
    rt.via_array(M4, VIA4, M5, 860.000, 432.000)
    rt.seg(M5, 860.000, 432.000, 892.000, 432.000, 1.80)

    # 9b. Array-only East supplies: VDDL, VDDH_I (+ VDDH_II, VDDH_III in array_32x32)
    east_arr_supplies = [
        ("VDDL", 1160.000, 864.000, 396.000),
        ("VDDH_I", 1168.000, 868.000, 180.000),
    ]
    if variant == "array_32x32":
        east_arr_supplies += [
            ("VDDH_II", 1176.000, 872.000, 216.000),
            ("VDDH_III", 1184.000, 876.000, 252.000),
        ]
    for apin, y_tr, x_e_col, y_pin in east_arr_supplies:
        ax_t = connect_arr_to_m5_trunk(apin, y_tr, w=SUPPLY_W)
        rt.seg(M5, min(ax_t, x_e_col), y_tr, max(ax_t, x_e_col), y_tr, SUPPLY_W)
        rt.via_array(M4, VIA4, M5, x_e_col, y_tr)
        rt.seg(M4, x_e_col, y_pin, x_e_col, y_tr, SUPPLY_W)
        rt.via_array(M4, VIA4, M5, x_e_col, y_pin)
        rt.seg(M5, x_e_col, y_pin, 892.000, y_pin, 1.80)

    # 9c. BLG_I_MON (joins demo_legs.BLG_I + array.BLG_I + North pin at x = 700.000)
    lx_blg, ly_blg = legs_m4["BLG_I"]
    rt.seg(M4, lx_blg, ly_blg, lx_blg, 502.000, M4_W)
    rt.via4(lx_blg, 502.000)
    rt.seg(M5, lx_blg, 502.000, 880.000, 502.000, SUPPLY_W)
    rt.via_array(M4, VIA4, M5, 880.000, 502.000)
    rt.seg(M4, 880.000, 502.000, 880.000, 1192.000, SUPPLY_W)
    rt.via_array(M4, VIA4, M5, 880.000, 1192.000)
    ax_blg = connect_arr_to_m5_trunk("BLG_I", 1192.000, w=SUPPLY_W)
    pin_blg_x = mcfg.PINS_BY_NAME["BLG_I_MON"].label_um[0]
    rt.seg(M5, min(ax_blg, pin_blg_x, 880.000), 1192.000, max(ax_blg, pin_blg_x, 880.000), 1192.000, SUPPLY_W)
    rt.via_array(M4, VIA4, M5, pin_blg_x, 1192.000)
    rt.seg(M4, pin_blg_x, 1192.000, pin_blg_x, 1270.000, 1.68)

    # 9d. North plate-line / bit-line buses: PLG_I (+ PLG_II, BLG_II, PLG_III, BLG_III in array_32x32)
    north_buses = [("PLG_I", "PLG_I", 1200.000)]
    if variant == "array_32x32":
        north_buses += [
            ("PLG_II", "PLG_II", 1208.000),
            ("BLG_II", "BLG_II", 1216.000),
            ("PLG_III", "PLG_III", 1224.000),
            ("BLG_III", "BLG_III", 1232.000),
        ]
    for apin, pin_name, y_tr in north_buses:
        px_n = mcfg.PINS_BY_NAME[pin_name].label_um[0]
        ax_t = connect_arr_to_m5_trunk(apin, y_tr, w=SUPPLY_W)
        rt.seg(M5, min(ax_t, px_n), y_tr, max(ax_t, px_n), y_tr, SUPPLY_W)
        rt.via_array(M4, VIA4, M5, px_n, y_tr)
        rt.seg(M4, px_n, y_tr, px_n, 1270.000, 1.68)

    return {
        "variant": variant,
        "macro_bbox_um": list(mcfg.MACRO_BBOX_UM),
        "digital_bbox_um": [
            round(dig_bbox.left, 3),
            round(dig_bbox.bottom, 3),
            round(dig_bbox.right, 3),
            round(dig_bbox.top, 3),
        ],
        "legs_bbox_um": [
            round(legs_bbox.left, 3),
            round(legs_bbox.bottom, 3),
            round(legs_bbox.right, 3),
            round(legs_bbox.top, 3),
        ],
        "array_bbox_um": [
            round(arr_bbox.left, 3),
            round(arr_bbox.bottom, 3),
            round(arr_bbox.right, 3),
            round(arr_bbox.top, 3),
        ],
        "routed_select_lines": {"rows": n_rows, "cols": n_cols, "total": n_rows + n_cols},
        "array_escapes": {k: {"side": v[0], "macro_um": [v[1], v[2]]} for k, v in sorted(arr_esc.items())},
    }
