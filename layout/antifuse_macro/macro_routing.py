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

import sys

import klayout.db as db

import macro_config as mcfg

if str(mcfg.LAYOUT_DIR) not in sys.path:
    sys.path.insert(0, str(mcfg.LAYOUT_DIR))

from gds_helpers import (  # noqa: E402
    M2,
    M3,
    M4,
    M4_W,
    M5,
    M5_W,
    SUPPLY_W,
    VIA3,
    VIA4,
    OrthogonalEmitter as MacroRouter,
    connect_arr_to_m5_trunk as m5_trunk_hookup,
    escape_array_pins,
    read_subcell_pins,
    route_select_channels,
    snap_grid as _r,
)

M1, VIA1 = 34, 35
M2_W, M3_W = 0.28, 0.42
STRAP_PITCH_UM = 44.800
DIG_STRAP_MIN_UM = 200.0
TIE_ABOVE_DIGITAL_UM = 6.000  # Metal5 tie bar for mcfg.DIGITAL_TIED_LOW
PWR_W = 4.00
VPP_W = 3.20


def emit_boundary_frame_and_pins(rt: MacroRouter) -> None:
    """Emit the ``0/0`` ``PR_bndry`` box and all 25 drawn + pin-purpose boundary ports."""
    rt.rect(mcfg.PR_BNDRY[0], *mcfg.MACRO_BBOX_UM, datatype=mcfg.PR_BNDRY[1])
    for pin in mcfg.BOUNDARY_PINS:
        for layer_name, rect in pin.all_ports:
            gds_l = mcfg.GDS_LAYER_OF_METAL[layer_name]
            rt.rect(gds_l, *rect, datatype=0)
            rt.rect(gds_l, *rect, datatype=10)
        rt.label(pin.gds_layer, pin.name, *pin.label_um)


def _digital_m5_straps(cell: db.Cell, layout: db.Layout, trans: db.DTrans) -> dict[str, list[float]]:
    """Return ``{"VSS": [y, ...], "VDD": [y, ...]}`` of the placed macro's Metal5 straps, ascending.

    The route labels one strap per net; all straps alternate VSS/VDD from the
    lowest, so they are read from the drawn Metal5 and checked against the labels.
    """
    boxes = db.Region(cell.begin_shapes_rec(layout.layer(M5, 0))).merged()
    ys = sorted(
        _r((trans * p.bbox().to_dtype(layout.dbu)).center().y)
        for p in boxes.each()
        if p.bbox().width() * layout.dbu > DIG_STRAP_MIN_UM
    )
    labels = read_subcell_pins(cell, layout, trans, (M5,))
    straps = {net: [y for y in ys if round((y - labels[net][1]) / STRAP_PITCH_UM) % 2 == 0] for net in ("VSS", "VDD")}
    if sorted(straps["VSS"] + straps["VDD"]) != ys or any(labels[n][1] not in straps[n] for n in straps):
        raise ValueError(f"Unexpected digital Metal5 strap pattern: {ys}, labels {labels}")
    return straps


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

    # 1. Connect all 5 digital M5 supply straps (3 VSS + 2 VDD) to the West M4 PDN bars
    #    (via non-stacked M4 -> M3 bridges so x=0..16.32 has zero M5), and the lowest VSS
    #    and VDD straps to the South-East M5 bars.
    straps = _digital_m5_straps(digital_cell, rt.layout, digital_trans)
    x_strap_l = _r(dig_bbox.left + 11.000)
    x_strap_r = _r(dig_bbox.right - 11.000)

    for net, x_col, x_bar in (("VSS", 43.000, 3.920), ("VDD", 50.000, 12.320)):
        for y_s in straps[net]:
            rt.seg(M5, x_col, y_s, x_strap_l, y_s, 3.60)
            rt.via_array(M4, VIA4, M5, x_col, y_s, pitch=0.70, cols=4, rows=4)
            rt.seg(M4, x_col, _r(y_s - 4.000), x_col, y_s, PWR_W)
            rt.via_array(M3, VIA3, M4, x_col, _r(y_s - 4.000), pitch=0.70, cols=4, rows=4)
            rt.seg(M3, x_bar, _r(y_s - 4.000), x_col, _r(y_s - 4.000), PWR_W)
            rt.via_array(M3, VIA3, M4, x_bar, _r(y_s - 4.000), pitch=0.70, cols=4, rows=4)

    # Stitch the East ends into the South-East M5 bars (y=36.0, y=72.0). The Metal4
    # drops stand east of the digital macro's Metal4 and west of the PDN window.
    for net, x_col, y_bar in (("VSS", 326.000, 36.000), ("VDD", 331.500, 72.000)):
        y_s = straps[net][0]
        rt.seg(M5, x_strap_r, y_s, x_col, y_s, 3.60)
        rt.via_array(M4, VIA4, M5, x_col, y_s, pitch=0.70, cols=4, rows=4)
        rt.seg(M4, x_col, y_bar, x_col, y_s, PWR_W)
        rt.via_array(M4, VIA4, M5, x_col, y_bar, pitch=0.70, cols=4, rows=4)
        rt.seg(M5, x_col, y_bar, 340.000, y_bar, PWR_W)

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
    used_dig = list(host_order) + list(legs_dig) + arr_row_dig + arr_col_dig + list(mcfg.DIGITAL_TIED_LOW)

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

    # Levels below are heights above the digital macro's north edge, so a macro
    # of another size carries them with it.
    y_top_dig = _r(dig_bbox.top)

    # Tie the unsourced digital inputs to the west VSS column on one Metal5 bar.
    y_tie = _r(y_top_dig + TIE_ABOVE_DIGITAL_UM)
    for name in mcfg.DIGITAL_TIED_LOW:
        dx, dy = dig_m4[name]
        rt.seg(M4, dx, dy, dx, y_tie, M4_W)
        rt.via4(dx, y_tie)
    rt.seg(M5, 43.000, y_tie, max(dig_m4[n][0] for n in mcfg.DIGITAL_TIED_LOW), y_tie, M5_W)
    rt.via4(43.000, y_tie)
    rt.seg(M4, 43.000, straps["VSS"][-1], 43.000, y_tie, M4_W)

    # 3. Route 8 host digital signals to South Metal4 boundary pins using antenna-jumpered
    #    M4 (short jumper) -> M3 (west) -> M2 (south drop under West PDN M3) -> M3 (east) -> M4 (pin).
    for idx, dpin in enumerate(host_order):
        dx, dy = dig_m4[dpin]
        pin_x = mcfg.PINS_BY_NAME[dpin].label_um[0]
        y_bus = _r(y_top_dig + 10.000 + idx * 2.400)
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

    # 5. Route Digital <-> demo_legs (prog_en, read_en, sense_in) via gap x = 254..266 (east of the digital signal pins).
    for dpin, lpin, y_bot, x_gap, y_top in (
        ("prog_en", "PROG_EN", _r(y_top_dig + 30.000), 254.000, 456.000),
        ("read_en", "READ_EN", _r(y_top_dig + 34.000), 260.000, 460.000),
        ("sense_in", "RDATA", _r(y_top_dig + 38.000), 266.000, 464.000),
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
    x_wrap_w = route_select_channels(
        rt, select_pairs, dig_m4, arr_esc,
        channel=M3, channel_w=M3_W,
        y_chan_base=512.000, y_chan_step=1.800,
        x_wrap_w=68.000, x_wrap_e=830.000, y_wrap_n=1118.000,
        wrap_n_step=1.2, shelf_jog_step=1.1,
        y_shelf_jog=530.000 if variant == "demo_top" else 632.000, x_shelf_col=228.000,
        reserve_indirect_south=True,
    )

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
        return m5_trunk_hookup(rt, arr_esc, apin, y_trunk, north_m4_xs=north_m4_xs, y_north_jog=y_north_jog,
                               x_detour_ref=x_detour_ref, x_wrap_w=x_wrap_w, w=w)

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
