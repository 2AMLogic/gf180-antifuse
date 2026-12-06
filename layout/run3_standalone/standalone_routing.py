"""Top-level orthogonal HV router and reserved-site builder for run3_standalone (issue #779).

Routes all three array variants (``array_32x32``, ``region_i``, ``demo_top``)
inside the identical 0p5x0p5 ``librelane-padring`` frame using a strict
Metal4-vertical / Metal5-horizontal discipline outside the blocks, non-stacked
vias, and an obstacle-aware escape from whichever array macro occupies the
swappable bay.
"""
from __future__ import annotations

import klayout.db as db

import pad_config as cfg

# GF180D 5LM layers (all widths chosen as multiples of 0.010 um so half-widths stay on the 5 nm grid)
PR_BNDRY = (0, 0)
M2, VIA2, M3, VIA3, M4, VIA4, M5 = 36, 38, 42, 40, 46, 41, 81
M2_W, M3_W, M4_W, M5_W = 0.28, 0.42, 0.50, 0.50
PWR_RING_W = 4.0
SUPPLY_W = 1.60
VIA_CUT = 0.26
VIA_PAD = 0.50

# Core power ring coordinates in the 66 um pad-to-core halo (376..442 / 1494..1560 / 376..442 / 2089..2155)
VSS_RING_X = (394.0, 1542.0)  # M4 vertical (392..396, 1540..1544)
VSS_RING_Y = (394.0, 2137.0)  # M5 horizontal (392..396, 2135..2139)
VDD_RING_X = (402.0, 1534.0)  # M4 vertical (400..404, 1532..1536)
VDD_RING_Y = (402.0, 2129.0)  # M5 horizontal (400..404, 2127..2131)


def _r(v: float) -> float:
    """Snap to the GF180D 0.005 um (5 nm) manufacturing grid."""
    return round(round(float(v) / 0.005) * 0.005, 3)


class Router:
    """Thin orthogonal geometry emitter on the top cell."""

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
        x, y = _r(x), _r(y)
        self.top.shapes(self.layout.layer(layer, 10)).insert(db.DText(text, x, y))

    def m2_to_m4_step(self, x: float, y: float, dx: float, dy: float, via_w: float = M4_W) -> tuple[float, float]:
        """Step from M2 at (x, y) to M4 with non-stacked Via2 -> M3 -> Via3."""
        x1, y1 = _r(x + dx), _r(y + dy)
        self.via2(x, y)
        self.seg(M3, x, y, x1, y1, max(M3_W, via_w if via_w <= 0.6 else M3_W))
        self.via3(x1, y1)
        return x1, y1

    def m2_to_m5_step(self, x: float, y: float, dx: float, dy: float) -> tuple[float, float]:
        """Step from M2 at (x, y) to M5 with non-stacked Via2 -> M3 -> Via3 -> M4 -> Via4."""
        x1, y1 = self.m2_to_m4_step(x, y, dx, dy)
        x2, y2 = _r(x1 + dx), _r(y1 + dy)
        self.seg(M4, x1, y1, x2, y2, M4_W)
        self.via4(x2, y2)
        return x2, y2


def build_current_adc_site(layout: db.Layout) -> db.Cell:
    """Create the placed, pinned empty site cell for ``gf180-current-adc``."""
    cell = layout.create_cell("current_adc_site")
    w = _r(cfg.CURRENT_ADC_SITE_UM[2] - cfg.CURRENT_ADC_SITE_UM[0])
    h = _r(cfg.CURRENT_ADC_SITE_UM[3] - cfg.CURRENT_ADC_SITE_UM[1])
    # 0/0 PR boundary reservation outline (no active/poly/devices inside)
    cell.shapes(layout.layer(*PR_BNDRY)).insert(db.DBox(0.0, 0.0, w, h))
    cell.shapes(layout.layer(0, 10)).insert(db.DText("RESERVED: gf180-current-adc", w / 2.0, h / 2.0))
    # Pinned interface stubs on the site perimeter:
    # East pins land on M5 horizontal stubs; South & North pins land on M4 vertical stubs.
    for name, side, lx, ly, _pad, dom, _purp in cfg.CURRENT_ADC_PINS_LOCAL:
        width = SUPPLY_W if dom == "analog" else M4_W
        if side == "E":
            layer = M5
            cell.shapes(layout.layer(layer, 0)).insert(
                db.DBox(_r(lx - 4.0), _r(ly - width / 2), _r(w), _r(ly + width / 2))
            )
        elif side == "S":
            layer = M4
            cell.shapes(layout.layer(layer, 0)).insert(
                db.DBox(_r(lx - width / 2), 0.0, _r(lx + width / 2), _r(ly + 4.0))
            )
        else:  # North (BLG_SENSE)
            layer = M4
            cell.shapes(layout.layer(layer, 0)).insert(
                db.DBox(_r(lx - width / 2), _r(ly - 4.0), _r(lx + width / 2), _r(h))
            )
        cell.shapes(layout.layer(layer, 10)).insert(db.DText(name, _r(lx), _r(ly)))
    return cell


def build_power_ring_and_pad_ties(rt: Router, pad_meta: dict) -> dict[str, dict[str, tuple[float, float]]]:
    """Draw the halo VSS/VDD power ring, tie all pad control pins, and return core entry points.

    Returns ``entry[signal][pin_name] = (x, y)`` where the signal enters the core
    corridor on its orthogonal layer (M4 vertical on N/S, M5 horizontal on E/W).
    """
    # 1. Core power ring in the halo (M4 vertical on W/E, M5 horizontal on S/N)
    for x in VSS_RING_X:
        rt.seg(M4, x, VSS_RING_Y[0], x, VSS_RING_Y[1], PWR_RING_W)
    for y in VSS_RING_Y:
        rt.seg(M5, VSS_RING_X[0], y, VSS_RING_X[1], y, PWR_RING_W)
    for x in VSS_RING_X:
        for y in VSS_RING_Y:
            rt.via_array(M4, VIA4, M5, x, y, pitch=0.70, cols=4, rows=4)

    for x in VDD_RING_X:
        rt.seg(M4, x, VDD_RING_Y[0], x, VDD_RING_Y[1], PWR_RING_W)
    for y in VDD_RING_Y:
        rt.seg(M5, VDD_RING_X[0], y, VDD_RING_X[1], y, PWR_RING_W)
    for x in VDD_RING_X:
        for y in VDD_RING_Y:
            rt.via_array(M4, VIA4, M5, x, y, pitch=0.70, cols=4, rows=4)

    def side_vec(side: str) -> tuple[float, float]:
        # Unit vector pointing INWARD from the pad edge toward the core
        return {"SOUTH": (0.0, 1.0), "NORTH": (0.0, -1.0), "WEST": (1.0, 0.0), "EAST": (-1.0, 0.0)}[side]

    def tie_point_to_ring(side: str, x: float, y: float, rail: str) -> None:
        """Connect an M2 pad control pin at (x, y) straight inward to the VSS/VDD ring."""
        dx, dy = side_vec(side)
        if side in ("SOUTH", "NORTH"):
            # Ring is M5 horizontal; step M2 -> M3 -> M4 -> Via4 onto M5 ring
            ring_y = (VSS_RING_Y if rail == "VSS" else VDD_RING_Y)[0 if side == "SOUTH" else 1]
            rt.seg(M2, x, y, x, y + dy * 1.5, M2_W)
            x1, y1 = rt.m2_to_m4_step(x, y + dy * 1.5, 0.0, dy * 1.2)
            rt.seg(M4, x1, y1, x1, ring_y, M4_W)
            rt.via4(x1, ring_y)
        else:
            # Ring is M4 vertical; step M2 -> M3 -> Via3 onto M4 ring
            ring_x = (VSS_RING_X if rail == "VSS" else VDD_RING_X)[0 if side == "WEST" else 1]
            rt.seg(M2, x, y, x + dx * 1.5, y, M2_W)
            rt.via2(x + dx * 1.5, y)
            rt.seg(M3, x + dx * 1.5, y, ring_x, y, M3_W)
            rt.via3(ring_x, y)

    def tie_bar_to_ring(side: str, pts: list[tuple[float, float]], rail: str) -> None:
        """Short multiple adjacent M2 pins on one pad edge with one M2 bar and tie to ring."""
        dx, dy = side_vec(side)
        if side in ("SOUTH", "NORTH"):
            # All pts share nearly identical y at the pad edge; extend 1.5 um inward and bar in x
            y_bar = _r(pts[0][1] + dy * 1.5)
            xs = sorted(p[0] for p in pts)
            for px, py in pts:
                rt.seg(M2, px, py, px, y_bar, M2_W)
            rt.seg(M2, xs[0], y_bar, xs[-1], y_bar, M2_W)
            mid_x = _r((xs[0] + xs[-1]) / 2.0)
            ring_y = (VSS_RING_Y if rail == "VSS" else VDD_RING_Y)[0 if side == "SOUTH" else 1]
            x1, y1 = rt.m2_to_m4_step(mid_x, y_bar, 0.0, dy * 1.2)
            rt.seg(M4, x1, y1, x1, ring_y, M4_W)
            rt.via4(x1, ring_y)
        else:
            x_bar = _r(pts[0][0] + dx * 1.5)
            ys = sorted(p[1] for p in pts)
            for px, py in pts:
                rt.seg(M2, px, py, x_bar, py, M2_W)
            rt.seg(M2, x_bar, ys[0], x_bar, ys[-1], M2_W)
            mid_y = _r((ys[0] + ys[-1]) / 2.0)
            ring_x = (VSS_RING_X if rail == "VSS" else VDD_RING_X)[0 if side == "WEST" else 1]
            rt.via2(x_bar, mid_y)
            rt.seg(M3, x_bar, mid_y, ring_x, mid_y, M3_W)
            rt.via3(ring_x, mid_y)

    def pad_signal_escape(side: str, px: float, py: float, stub_d: float, width: float = M4_W, wide_analog: bool = False) -> tuple[float, float]:
        """Bring a pad M2 pin across the halo power ring on the orthogonal layer to the core edge.

        On SOUTH/NORTH: crosses the M5 power ring on vertical M4, ending at y = 412 / 2119.
        On WEST/EAST:   crosses the M4 power ring on horizontal M5, ending at x = 412 / 1524.
        """
        dx, dy = side_vec(side)
        if side in ("SOUTH", "NORTH"):
            y_core = 412.0 if side == "SOUTH" else 2119.0
            if wide_analog:
                # 68 um wide ASIG5V M2 pad -> drop 2x2 Via2 -> M3 -> 2x2 Via3 -> wide M4 across M5 ring
                y_v2 = _r(py + dy * 2.5)
                y_v3 = _r(py + dy * 5.0)
                rt.seg(M2, px, py, px, y_v2, width)
                rt.via_array(M2, VIA2, M3, px, y_v2)
                rt.seg(M3, px, y_v2, px, y_v3, width)
                rt.via_array(M3, VIA3, M4, px, y_v3)
                rt.seg(M4, px, y_v3, px, y_core, width)
                return _r(px), y_core
            y_v2 = _r(py + dy * stub_d)
            rt.seg(M2, px, py, px, y_v2, M2_W)
            x1, y1 = rt.m2_to_m4_step(px, y_v2, 0.0, dy * 1.2)
            rt.seg(M4, x1, y1, x1, y_core, width)
            return x1, y_core
        else:
            x_core = 412.0 if side == "WEST" else 1524.0
            if wide_analog:
                x_v2 = _r(px + dx * 2.5)
                x_v3 = _r(px + dx * 5.0)
                x_v4 = _r(px + dx * 7.5)
                rt.seg(M2, px, py, x_v2, py, width)
                rt.via_array(M2, VIA2, M3, x_v2, py)
                rt.seg(M3, x_v2, py, x_v3, py, width)
                rt.via_array(M3, VIA3, M4, x_v3, py)
                rt.seg(M4, x_v3, py, x_v4, py, width)
                rt.via_array(M4, VIA4, M5, x_v4, py)
                rt.seg(M5, x_v4, py, x_core, py, width)
                return x_core, _r(py)
            x_v2 = _r(px + dx * stub_d)
            rt.seg(M2, px, py, x_v2, py, M2_W)
            x2, y2 = rt.m2_to_m5_step(x_v2, py, dx * 1.2, 0.0)
            rt.seg(M5, x2, y2, x_core, y2, width)
            return x_core, y2

    entries: dict[str, dict[str, tuple[float, float]]] = {}

    for p in cfg.PADS:
        pm = pad_meta["pads"][p.slot_id]
        pins = pm["core_m2_pins_um"]
        cx, cy = pm["pad_centre_um"]
        # Top-level Metal5 bondpad label (for LVS pin promotion):
        # All four DVDD/VDD pads share net VDD; all four DVSS/VSS pads share net VSS.
        if p.standalone_type == "dvdd":
            rt.label(M5, "VDD", cx, cy)
        elif p.standalone_type == "dvss":
            rt.label(M5, "VSS", cx, cy)
        else:
            rt.label(M5, p.signal, cx, cy)

        # Connect power pads to the halo ring
        if p.standalone_type in ("dvdd", "dvss"):
            rail = "VDD" if p.standalone_type == "dvdd" else "VSS"
            ring_key = "DVDD" if rail == "VDD" else "DVSS"
            pts = pins[ring_key]
            # Use the centermost M2 power tap on the pad inner edge
            px, py = pts[len(pts) // 2]
            dx, dy = side_vec(p.side)
            if p.side in ("SOUTH", "NORTH"):
                ring_y = (VDD_RING_Y if rail == "VDD" else VSS_RING_Y)[0 if p.side == "SOUTH" else 1]
                y_v2 = _r(py + dy * 2.5)
                y_v3 = _r(py + dy * 5.0)
                rt.seg(M2, px, py, px, y_v2, PWR_RING_W)
                rt.via_array(M2, VIA2, M3, px, y_v2, pitch=0.70, cols=4, rows=3)
                rt.seg(M3, px, y_v2, px, y_v3, PWR_RING_W)
                rt.via_array(M3, VIA3, M4, px, y_v3, pitch=0.70, cols=4, rows=3)
                rt.seg(M4, px, y_v3, px, ring_y, PWR_RING_W)
                rt.via_array(M4, VIA4, M5, px, ring_y, pitch=0.70, cols=4, rows=4)
            else:
                ring_x = (VDD_RING_X if rail == "VDD" else VSS_RING_X)[0 if p.side == "WEST" else 1]
                x_v2 = _r(px + dx * 2.5)
                rt.seg(M2, px, py, x_v2, py, PWR_RING_W)
                rt.via_array(M2, VIA2, M3, x_v2, py, pitch=0.70, cols=3, rows=4)
                rt.seg(M3, x_v2, py, ring_x, py, PWR_RING_W)
                rt.via_array(M3, VIA3, M4, ring_x, py, pitch=0.70, cols=4, rows=4)
            continue

        # Analog pads: ASIG5V finger center tap (each of the 8 ASIG5V M2 fingers is 2.54 um wide)
        if p.standalone_type == "asig_5p0":
            pts = pins["ASIG5V"]
            ax, ay = pts[len(pts) // 2]
            entries[p.signal] = {
                "ASIG5V": pad_signal_escape(p.side, ax, ay, 2.5, width=SUPPLY_W, wide_analog=True)
            }
            continue

        # Input pads (in_s, in_c): tie PU=0, PD=0 to VSS ring; escape Y if used
        if p.standalone_type in ("in_s", "in_c"):
            tie_bar_to_ring(p.side, [tuple(pins["PU"][0]), tuple(pins["PD"][0])], "VSS")
            if p.signal in ("CLK", "RST_N", "SCLK", "CS_N", "MOSI"):
                yx, yy = pins["Y"][0]
                entries[p.signal] = {"Y": pad_signal_escape(p.side, yx, yy, 2.0)}
            continue

        # Bidirectional pads (bi_24t):
        # Always tie CS, PU, PD, IE to VSS via one clean M2 bar!
        tie_bar_to_ring(
            p.side,
            [tuple(pins["CS"][0]), tuple(pins["PU"][0]), tuple(pins["PD"][0]), tuple(pins["IE"][0])],
            "VSS",
        )
        if p.signal == "MISO":
            # SL=0 (jog left by 2.0 um), A=miso, OE=miso_oe (jog right by 2.0 um so M4 clears A!)
            slx, sly = pins["SL"][0]
            ax, ay = pins["A"][0]
            oex, oey = pins["OE"][0]
            rt.seg(M2, slx, sly, slx, sly + 1.5, M2_W)
            rt.seg(M2, slx, sly + 1.5, slx - 2.0, sly + 1.5, M2_W)
            x1, y1 = rt.m2_to_m4_step(slx - 2.0, sly + 1.5, 0.0, 1.2)
            rt.seg(M4, x1, y1, x1, VSS_RING_Y[0], M4_W)
            rt.via4(x1, VSS_RING_Y[0])
            # Escape A straight at stub_d=3.5; jog OE right +2.0 um at d=6.5 so A and OE M4 have >1.7 um clearance
            a_entry = pad_signal_escape(p.side, ax, ay, 3.5)
            rt.seg(M2, oex, oey, oex, oey + 6.5, M2_W)
            rt.seg(M2, oex, oey + 6.5, oex + 2.0, oey + 6.5, M2_W)
            ox1, oy1 = rt.m2_to_m4_step(oex + 2.0, oey + 6.5, 0.0, 1.2)
            rt.seg(M4, ox1, oy1, ox1, 412.0, M4_W)
            entries["MISO"] = {
                "A": a_entry,
                "OE": (ox1, 412.0),
            }
        elif p.signal == "BUSY":
            # SL=0 (jog left), A=busy, OE=VDD (tied to VDD ring!)
            slx, sly = pins["SL"][0]
            ax, ay = pins["A"][0]
            oex, oey = pins["OE"][0]
            rt.seg(M2, slx, sly, slx, sly + 1.5, M2_W)
            rt.seg(M2, slx, sly + 1.5, slx - 2.0, sly + 1.5, M2_W)
            x1, y1 = rt.m2_to_m4_step(slx - 2.0, sly + 1.5, 0.0, 1.2)
            rt.seg(M4, x1, y1, x1, VSS_RING_Y[0], M4_W)
            rt.via4(x1, VSS_RING_Y[0])
            entries["BUSY"] = {"A": pad_signal_escape(p.side, ax, ay, 3.5)}
            # Tie OE to VDD ring (jog right +2.0 um at d=6.5 um so clear of A and Y)
            rt.seg(M2, oex, oey, oex, oey + 6.5, M2_W)
            rt.seg(M2, oex, oey + 6.5, oex + 2.0, oey + 6.5, M2_W)
            ox1, oy1 = rt.m2_to_m4_step(oex + 2.0, oey + 6.5, 0.0, 1.2)
            rt.seg(M4, ox1, oy1, ox1, VDD_RING_Y[0], M4_W)
            rt.via4(ox1, VDD_RING_Y[0])
        else:
            # Unused / reserved bi_24t pads (SPARE_W*, PUMP_*_RSVD, CADC_* digital):
            # Tie SL, A, OE together to VSS so zero floating MOS gates exist anywhere on the die!
            tie_bar_to_ring(
                p.side,
                [tuple(pins["SL"][0]), tuple(pins["A"][0]), tuple(pins["OE"][0])],
                "VSS",
            )
            # For reserved CADC digital pads, also route Y into the reserved current_adc_site stub
            # (Y is an output of the pad input buffer, harmless when unconnected inside empty site).
            if p.domain == "reserved_cadc":
                yx, yy = pins["Y"][0]
                entries[p.signal] = {"Y": pad_signal_escape(p.side, yx, yy, 4.0)}

    return entries


def read_subcell_pins(cell: db.Cell, layout: db.Layout, trans: db.DTrans, layers: tuple[int, ...]) -> dict[str, tuple[float, float, int]]:
    """Return ``{pin_name: (die_x, die_y, metal_layer)}`` for all text labels on ``layers``."""
    dbu = layout.dbu
    pins: dict[str, tuple[float, float, int]] = {}
    for layer in layers:
        for s in cell.shapes(layout.layer(layer, 10)).each():
            if s.is_text():
                pt = trans * db.DPoint(s.text.x * dbu, s.text.y * dbu)
                pins[s.text.string] = (_r(pt.x), _r(pt.y), layer)
    return pins


def escape_array_pins(
    rt: Router,
    array_cell: db.Cell,
    array_trans: db.DTrans,
    needed_pins: list[str],
) -> dict[str, tuple[str, float, float]]:
    """Obstacle-aware escape for all needed Metal5 pins of the placed array macro.

    Returns ``{pin_name: (side, die_x, die_y)}`` where:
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
    y_south, y_north = _r(ab.bottom - 3.0), _r(ab.top + 3.0)
    x_west, x_east = _r(ab.left - 3.0), _r(ab.right + 3.0)

    local_pins = {}
    for s in array_cell.shapes(ly.layer(M5, 10)).each():
        if s.is_text():
            local_pins[s.text.string] = (_r(s.text.x * dbu), _r(s.text.y * dbu))

    used_m4 = db.Region()
    used_m5 = db.Region()
    used_v4 = db.Region()
    escaped: dict[str, tuple[str, float, float]] = {}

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
        cy = _r((ib.bottom + ib.top) / 2.0)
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

        # Try vertical M4 escape along [xl, xr] on a fine 0.2 um scan grid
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

        # Fallback: direct horizontal M5 escape out the West or East boundary of the array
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

        # Fallback 2: if w > M4_W failed, retry with M4_W = 0.50
        raise RuntimeError(f"Could not escape array pin {name} at local ({px},{py}) in {array_cell.name}")

    return escaped


def route_chip(
    rt: Router,
    variant: str,
    pad_meta: dict,
    digital_cell: db.Cell,
    digital_trans: db.DTrans,
    legs_cell: db.Cell,
    legs_trans: db.DTrans,
    array_cell: db.Cell,
    array_trans: db.DTrans,
) -> dict:
    """Route the complete integrated die for ``variant`` and return route summary."""
    entries = build_power_ring_and_pad_ties(rt, pad_meta)

    dig_pins = read_subcell_pins(digital_cell, rt.layout, digital_trans, (M2, M5))
    legs_pins = read_subcell_pins(legs_cell, rt.layout, legs_trans, (M3,))
    dig_bbox = digital_trans * digital_cell.dbbox()
    legs_bbox = legs_trans * legs_cell.dbbox()
    arr_bbox = array_trans * array_cell.dbbox()

    # 1. Connect digital macro VDD / VSS Metal5 straps straight west to the West M4 power ring!
    for rail, ring_x in (("VDD", VDD_RING_X[0]), ("VSS", VSS_RING_X[0])):
        px, py, _ = dig_pins[rail]
        # Digital M5 straps extend to local x = 10.08 -> die x = dig_bbox.left + 10.08
        strap_x = _r(dig_bbox.left + 11.0)
        rt.seg(M5, ring_x, py, strap_x, py, 3.2)
        rt.via_array(M4, VIA4, M5, ring_x, py, pitch=0.70, cols=4, rows=4)

    # 2. Step all used digital north M2 pins up to M4 north of the digital macro.
    if variant == "array_32x32":
        n_rows, n_cols = 32, 32
    elif variant == "region_i":
        n_rows, n_cols = 32, 11
    else:
        n_rows, n_cols = 3, 3

    host_dig = ("clk", "rst_n", "miso", "miso_oe", "busy", "sclk", "cs_n", "mosi")
    legs_dig = ("prog_en", "read_en", "sense_in")
    arr_row_dig = [f"row_onehot[{i}]" for i in range(n_rows)]
    arr_col_dig = [f"col_onehot[{i}]" for i in range(n_cols)]
    used_dig = list(host_dig) + list(legs_dig) + arr_row_dig + arr_col_dig

    # Sort used digital pins by x so staggered Via2/Via3 rows alternate cleanly (even/odd)
    used_dig_sorted = sorted(used_dig, key=lambda n: dig_pins[n][0])
    dig_m4: dict[str, tuple[float, float]] = {}
    y_dig_clear = _r(dig_bbox.top + 1.8)
    for idx, name in enumerate(used_dig_sorted):
        px, py, layer = dig_pins[name]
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

    # 3. Route host digital signals from dig_m4 to South and West pads!
    # Horizontal bus y = 864..888 -> West vertical corridor x = 432..474 -> pad entries!
    host_tracks = [
        ("sclk", "SCLK", "Y", 864.0, 432.0, None),
        ("cs_n", "CS_N", "Y", 867.0, 438.0, None),
        ("mosi", "MOSI", "Y", 870.0, 444.0, None),
        ("clk", "CLK", "Y", 873.0, 450.0, 420.0),
        ("rst_n", "RST_N", "Y", 876.0, 456.0, 424.0),
        ("miso", "MISO", "A", 879.0, 462.0, 428.0),
        ("miso_oe", "MISO", "OE", 882.0, 468.0, 432.0),
        ("busy", "BUSY", "A", 885.0, 474.0, 436.0),
    ]
    for dpin, pad_sig, pad_pin, y_bus, x_west_tr, y_south_bus in host_tracks:
        dx, dy = dig_m4[dpin]
        px, py = entries[pad_sig][pad_pin]
        rt.seg(M4, dx, dy, dx, y_bus, M4_W)
        rt.via4(dx, y_bus)
        rt.seg(M5, dx, y_bus, x_west_tr, y_bus, M5_W)
        rt.via4(x_west_tr, y_bus)
        if y_south_bus is None:
            # West pad: entry is on M5 horizontal at (412, py)
            rt.seg(M4, x_west_tr, y_bus, x_west_tr, py, M4_W)
            rt.via4(x_west_tr, py)
            rt.seg(M5, x_west_tr, py, px, py, M5_W)
        else:
            # South pad: entry is on M4 vertical at (px, 412)
            rt.seg(M4, x_west_tr, y_bus, x_west_tr, y_south_bus, M4_W)
            rt.via4(x_west_tr, y_south_bus)
            rt.seg(M5, x_west_tr, y_south_bus, px, y_south_bus, M5_W)
            rt.via4(px, y_south_bus)
            rt.seg(M4, px, y_south_bus, px, py, M4_W)

    # 4. Escape all 9 demo_legs M4 pins cleanly north to y = legs_bbox.top + 3.0 (= 1031.8)
    y_legs_top = _r(legs_bbox.top + 3.0)
    legs_m4: dict[str, tuple[float, float]] = {}
    for pname, (px, py, _layer) in sorted(legs_pins.items()):
        # demo_legs already has M4 pads centered at (px, py) with 3.0 um pitch!
        # Extend straight north on M4 to y_legs_top (0.42 um inside legs, 0.50 um clear above).
        rt.seg(M4, px, py, px, y_legs_top, 0.42)
        legs_m4[pname] = (px, y_legs_top)

    # 5. Route Digital <-> demo_legs (PROG_EN, READ_EN, RDATA/sense_in) via gap x = 732..744
    for (dpin, lpin, y_bot, x_gap, y_top) in (
        ("prog_en", "PROG_EN", 892.0, 732.0, 1036.0),
        ("read_en", "READ_EN", 896.0, 738.0, 1040.0),
        ("sense_in", "RDATA", 900.0, 744.0, 1044.0),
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

    # 6. Escape all active array pins cleanly using the obstacle-aware router
    array_needed = (
        [f"RSEL_{i}" for i in range(n_rows)]
        + [f"CSEL_{i}" for i in range(n_cols)]
        + ["BLG_I", "PLG_I", "VDDH_I", "VDDL", "VSS"]
    )
    if variant == "array_32x32":
        array_needed += ["BLG_II", "PLG_II", "BLG_III", "PLG_III", "VDDH_II", "VDDH_III"]
    arr_esc = escape_array_pins(rt, array_cell, array_trans, array_needed)

    # 7. Route all row_onehot[i] -> RSEL_i and col_onehot[j] -> CSEL_j!
    # Digital M4 risers sit inside x in [605, 706] and run north to y_ch in [1105, 1332].
    # Any south-escaped array pin whose x overlaps the digital riser band (x <= 708)
    # or collides with another south-escape jogs on M5 in the clear shelf y in [1345, 1392]
    # to a dedicated collision-free M4 column east of x = 710 before dropping to y_ch!
    select_pairs = (
        [(f"row_onehot[{i}]", f"RSEL_{i}") for i in range(n_rows)]
        + [(f"col_onehot[{i}]", f"CSEL_{i}") for i in range(n_cols)]
    )
    y_chan_base = 1105.0
    y_chan_step = 3.5
    x_wrap_w = 552.0
    x_wrap_e = 1360.0
    y_wrap_n = 1916.0
    # Collect all digital riser x coordinates in this variant
    dig_xs = [dig_m4[dpin][0] for dpin, _ in select_pairs]
    # Collect all array south-escape x coordinates to avoid M4 drop collisions
    used_drop_xs: list[float] = list(dig_xs)
    y_shelf_jog = 1345.0
    x_shelf_col = 712.0

    def alloc_clear_drop_x() -> float:
        nonlocal x_shelf_col
        while any(abs(x_shelf_col - ux) < 1.1 for ux in used_drop_xs):
            x_shelf_col = _r(x_shelf_col + 1.2)
        val = x_shelf_col
        used_drop_xs.append(val)
        x_shelf_col = _r(x_shelf_col + 1.2)
        return val

    # First reserve all south-escape x coordinates that sit strictly outside the digital riser band
    south_direct_xs: set[str] = set()
    for _dpin, apin in select_pairs:
        side, ax, _ay, _w = arr_esc[apin]
        if side == "S" and all(abs(ax - dx) >= 1.1 for dx in dig_xs) and all(abs(ax - ux) >= 1.1 for ux in used_drop_xs):
            south_direct_xs.add(apin)
            used_drop_xs.append(ax)

    for idx, (dpin, apin) in enumerate(select_pairs):
        y_ch = _r(y_chan_base + idx * y_chan_step)
        dx, dy = dig_m4[dpin]
        side, ax, ay, _aw = arr_esc[apin]
        rt.seg(M4, dx, dy, dx, y_ch, M4_W)
        rt.via4(dx, y_ch)
        if side == "S":
            if apin in south_direct_xs:
                rt.seg(M5, dx, y_ch, ax, y_ch, M5_W)
                rt.via4(ax, y_ch)
                rt.seg(M4, ax, y_ch, ax, ay, M4_W)
            else:
                # Jog above y_ch (in [1345..1395], strictly above all digital risers <=1332)
                # to a dedicated collision-free M4 drop column!
                yj = _r(y_shelf_jog)
                y_shelf_jog = _r(y_shelf_jog + 1.4)
                xm = alloc_clear_drop_x()
                rt.seg(M4, ax, yj, ax, ay, M4_W)
                rt.via4(ax, yj)
                rt.seg(M5, ax, yj, xm, yj, M5_W)
                rt.via4(xm, yj)
                rt.seg(M4, xm, y_ch, xm, yj, M4_W)
                rt.via4(xm, y_ch)
                rt.seg(M5, dx, y_ch, xm, y_ch, M5_W)
        elif side == "W":
            xw = _r(x_wrap_w)
            x_wrap_w = _r(x_wrap_w - 1.8)
            rt.seg(M5, dx, y_ch, xw, y_ch, M5_W)
            rt.via4(xw, y_ch)
            rt.seg(M4, xw, y_ch, xw, ay, M4_W)
            rt.via4(xw, ay)
            rt.seg(M5, xw, ay, ax, ay, M5_W)
        elif side == "E":
            xe = _r(x_wrap_e)
            x_wrap_e = _r(x_wrap_e + 1.8)
            rt.seg(M5, dx, y_ch, xe, y_ch, M5_W)
            rt.via4(xe, y_ch)
            rt.seg(M4, xe, y_ch, xe, ay, M4_W)
            rt.via4(xe, ay)
            rt.seg(M5, xe, ay, ax, ay, M5_W)
        else:  # side == "N"
            xe = _r(x_wrap_e)
            x_wrap_e = _r(x_wrap_e + 1.8)
            yn = _r(y_wrap_n)
            y_wrap_n = _r(y_wrap_n + 1.6)
            rt.seg(M5, dx, y_ch, xe, y_ch, M5_W)
            rt.via4(xe, y_ch)
            rt.seg(M4, xe, y_ch, xe, yn, M4_W)
            rt.via4(xe, yn)
            rt.seg(M5, xe, yn, ax, yn, M5_W)
            rt.via4(ax, yn)
            rt.seg(M4, ax, yn, ax, ay, M4_W)

    # Track North vertical M4 columns already claimed above the array (North pad entries + N-escaped selects)
    north_m4_xs: list[tuple[float, float]] = [
        (entries[sig]["ASIG5V"][0], SUPPLY_W)
        for sig in ("VPP", "VCLAMP", "IREF", "VSS_ANALOG", "VDDL", "LEG_VDD", "VDDH_I", "VDDH_II", "VDDH_III")
    ]
    for _dpin, apin in select_pairs:
        s_dir, ax_s, _ay_s, aw_s = arr_esc[apin]
        if s_dir == "N":
            north_m4_xs.append((ax_s, aw_s))
    y_north_jog = [1972.0]  # below 1984 (PLG_III) and above y_wrap_n!

    # Helper to connect any array escaped pin to a horizontal M5 trunk at y_trunk
    def connect_arr_to_m5_trunk(apin: str, y_trunk: float, x_detour_ref: list[float], w: float = SUPPLY_W) -> float:
        side, ax, ay, aw = arr_esc[apin]
        if side == "N":
            # Keep the escape's own width `aw` so we never widen into an adjacent escape pin!
            # Also check if `ax` collides with any North pad vertical M4 column above y_north_jog.
            if all(abs(ax - nx) >= (aw + nw) / 2.0 + 0.5 for nx, nw in north_m4_xs):
                north_m4_xs.append((ax, aw))
                rt.seg(M4, ax, ay, ax, y_trunk, aw)
                rt.via4(ax, y_trunk)
                return ax
            # Jog to a clear vertical M4 column in the East bus band!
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
        # side == "W"
        xd = _r(x_wrap_w - 4.0)
        rt.seg(M5, ax, ay, xd, ay, aw)
        rt.via4(xd, ay)
        rt.seg(M4, xd, ay, xd, y_trunk, w)
        rt.via4(xd, y_trunk)
        return xd

    # 8. Analog / HV supplies between North pads (N0..N10), demo_legs, and array!
    # West analog riser lanes x = 486, 492, 498, 504, 510 (all clear of digital west lanes 432..474 and wrap lanes!)
    # North horizontal M5 corridor y = 1990..2105 (115 um tall, 6 um pitch — zero overlap!)
    x_east_bus = [1438.0]

    # 8a. Legs-only North pads: VPP (N0), VCLAMP (N1), IREF (N4), LEG_VDD (N7)
    for lpin, pad_sig, y_leg_m5, x_w_riser, y_n_m5 in (
        ("VPP", "VPP", 1052.0, 486.0, 2108.0),
        ("VCLAMP", "VCLAMP", 1058.0, 492.0, 2100.0),
        ("IREF", "IREF", 1064.0, 498.0, 2092.0),
        ("VDD", "LEG_VDD", 1070.0, 504.0, 2084.0),
    ):
        lx, ly = legs_m4[lpin]
        px, py = entries[pad_sig]["ASIG5V"]  # M4 at y = 2119
        rt.seg(M4, lx, ly, lx, y_leg_m5, M4_W)
        rt.via4(lx, y_leg_m5)
        rt.seg(M5, lx, y_leg_m5, x_w_riser, y_leg_m5, SUPPLY_W)
        rt.via4(x_w_riser, y_leg_m5)
        rt.seg(M4, x_w_riser, y_leg_m5, x_w_riser, y_n_m5, SUPPLY_W)
        rt.via4(x_w_riser, y_n_m5)
        rt.seg(M5, x_w_riser, y_n_m5, px, y_n_m5, SUPPLY_W)
        rt.via4(px, y_n_m5)
        rt.seg(M4, px, y_n_m5, px, py, SUPPLY_W)

    # 8b. VSS_ANALOG (N5): joins demo_legs.VSS + array.VSS + VSS_ANALOG pad N5
    lx, ly = legs_m4["VSS"]
    px, py = entries["VSS_ANALOG"]["ASIG5V"]
    y_leg_vss, x_w_vss, y_n_vss = 1076.0, 510.0, 2076.0
    rt.seg(M4, lx, ly, lx, y_leg_vss, M4_W)
    rt.via4(lx, y_leg_vss)
    rt.seg(M5, lx, y_leg_vss, x_w_vss, y_leg_vss, SUPPLY_W)
    rt.via4(x_w_vss, y_leg_vss)
    rt.seg(M4, x_w_vss, y_leg_vss, x_w_vss, y_n_vss, SUPPLY_W)
    rt.via4(x_w_vss, y_n_vss)
    arr_vss_x = connect_arr_to_m5_trunk("VSS", y_n_vss, x_east_bus, w=SUPPLY_W)
    rt.seg(M5, min(x_w_vss, px, arr_vss_x), y_n_vss, max(x_w_vss, px, arr_vss_x), y_n_vss, SUPPLY_W)
    rt.via4(px, y_n_vss)
    rt.seg(M4, px, y_n_vss, px, py, SUPPLY_W)

    # 8c. Array-only North pads: VDDL (N6), VDDH_I (N8), and for array_32x32: VDDH_II (N9), VDDH_III (N10)
    north_arr_specs = [
        ("VDDL", "VDDL", 2068.0),
        ("VDDH_I", "VDDH_I", 2060.0),
    ]
    if variant == "array_32x32":
        north_arr_specs += [
            ("VDDH_II", "VDDH_II", 2052.0),
            ("VDDH_III", "VDDH_III", 2044.0),
        ]
    for apin, pad_sig, y_tr in north_arr_specs:
        px, py = entries[pad_sig]["ASIG5V"]
        ax_t = connect_arr_to_m5_trunk(apin, y_tr, x_east_bus, w=SUPPLY_W)
        rt.seg(M5, min(ax_t, px), y_tr, max(ax_t, px), y_tr, SUPPLY_W)
        rt.via4(px, y_tr)
        rt.seg(M4, px, y_tr, px, py, SUPPLY_W)

    # 8d. East Array Global Buses: BLG_I_MON (E16) + PLG_I (E11), and for array_32x32: BLG_II/PLG_II/BLG_III/PLG_III
    # BLG_I joins demo_legs.BLG_I + array.BLG_I + BLG_I_MON pad (E16) + current_adc_site.BLG_SENSE!
    blg_pad_x, blg_pad_y = entries["BLG_I_MON"]["ASIG5V"]  # M5 horizontal at x = 1524, y = 2085.35
    y_blg_n = 2036.0
    x_blg_e = 1472.0
    ax_blg = connect_arr_to_m5_trunk("BLG_I", y_blg_n, x_east_bus, w=SUPPLY_W)
    rt.seg(M5, min(ax_blg, x_blg_e), y_blg_n, max(ax_blg, x_blg_e), y_blg_n, SUPPLY_W)
    rt.via4(x_blg_e, y_blg_n)
    # Connect to East pad E16 (M5 at y = blg_pad_y)
    rt.seg(M4, x_blg_e, y_blg_n, x_blg_e, blg_pad_y, SUPPLY_W)
    rt.via4(x_blg_e, blg_pad_y)
    rt.seg(M5, x_blg_e, blg_pad_y, blg_pad_x, blg_pad_y, SUPPLY_W)
    # Drop down on M4 at x_blg_e to demo_legs.BLG_I (at y = 1082) AND to current_adc_site.BLG_SENSE!
    lx_blg, ly_blg = legs_m4["BLG_I"]
    y_blg_leg = 1082.0
    rt.seg(M4, x_blg_e, y_blg_leg, x_blg_e, y_blg_n, SUPPLY_W)
    rt.via4(x_blg_e, y_blg_leg)
    rt.seg(M5, lx_blg, y_blg_leg, x_blg_e, y_blg_leg, SUPPLY_W)
    rt.via4(lx_blg, y_blg_leg)
    rt.seg(M4, lx_blg, ly_blg, lx_blg, y_blg_leg, M4_W)
    # Tap from (x_blg_e, y_blg_leg) down to current_adc_site.BLG_SENSE at (1240, 820)
    y_blg_cadc = 840.0
    cadc_blg_x = _r(cfg.CURRENT_ADC_SITE_UM[0] + 200.0)
    cadc_top_y = _r(cfg.CURRENT_ADC_SITE_UM[3])
    rt.seg(M4, x_blg_e, y_blg_cadc, x_blg_e, y_blg_leg, SUPPLY_W)
    rt.via4(x_blg_e, y_blg_cadc)
    rt.seg(M5, cadc_blg_x, y_blg_cadc, x_blg_e, y_blg_cadc, SUPPLY_W)
    rt.via4(cadc_blg_x, y_blg_cadc)
    rt.seg(M4, cadc_blg_x, cadc_top_y, cadc_blg_x, y_blg_cadc, SUPPLY_W)

    # PLG_I (E11) + Region II/III global buses (array_32x32 only), all strictly above E15 (1983.35)
    east_arr_specs = [("PLG_I", "PLG_I", 2028.0, 1480.0)]
    if variant == "array_32x32":
        east_arr_specs += [
            ("BLG_II", "BLG_II", 2020.0, 1488.0),
            ("PLG_II", "PLG_II", 2012.0, 1496.0),
            ("BLG_III", "BLG_III", 2004.0, 1504.0),
            ("PLG_III", "PLG_III", 1996.0, 1512.0),
        ]
    for apin, pad_sig, y_tr, x_e_col in east_arr_specs:
        px, py = entries[pad_sig]["ASIG5V"]  # M5 at x = 1524
        ax_t = connect_arr_to_m5_trunk(apin, y_tr, x_east_bus, w=SUPPLY_W)
        rt.seg(M5, min(ax_t, x_e_col), y_tr, max(ax_t, x_e_col), y_tr, SUPPLY_W)
        rt.via4(x_e_col, y_tr)
        rt.seg(M4, x_e_col, min(y_tr, py), x_e_col, max(y_tr, py), SUPPLY_W)
        rt.via4(x_e_col, py)
        rt.seg(M5, x_e_col, py, px, py, SUPPLY_W)

    # 9. Reserved gf180-current-adc site <-> its 11 fixed pads (identical in ALL 3 variants!)
    # East side pins (I_IN, VREF, IBIAS, AVDD, AVSS, EN): connect M5 site stub at x=1440 to East pad M5 at x=1524
    # via staggered vertical M4 columns x = 1480..1510 in y = 420..970 (completely below East array buses y>=1534!)
    x_cadc_e = 1480.0
    for name, side, lx, ly, pad_sig, dom, _purp in cfg.CURRENT_ADC_PINS_LOCAL:
        if name == "BLG_SENSE":
            continue
        sx = _r(cfg.CURRENT_ADC_SITE_UM[0] + lx)
        sy = _r(cfg.CURRENT_ADC_SITE_UM[1] + ly)
        w = SUPPLY_W if dom == "analog" else M4_W
        pin_key = "ASIG5V" if dom == "analog" else "Y"
        px, py = entries[pad_sig][pin_key]
        if side == "E":
            site_edge_x = _r(cfg.CURRENT_ADC_SITE_UM[2])
            xc = _r(x_cadc_e)
            x_cadc_e = _r(x_cadc_e + 6.0)
            rt.seg(M5, site_edge_x, sy, xc, sy, w)
            rt.via4(xc, sy)
            rt.seg(M4, xc, min(sy, py), xc, max(sy, py), w)
            rt.via4(xc, py)
            rt.seg(M5, xc, py, px, py, w)
        else:  # side == "S": CADC_VALID..CADC_CLK (South pads S6..S10, M4 entry at y = 412)
            site_edge_y = _r(cfg.CURRENT_ADC_SITE_UM[1])
            idx_s = {"VALID": 0, "DOUT": 1, "CS_N": 2, "SCLK": 3, "CLK": 4}[name]
            y_jog = _r(455.0 + idx_s * 8.0)
            rt.seg(M4, sx, y_jog, sx, site_edge_y, w)
            rt.via4(sx, y_jog)
            rt.seg(M5, min(sx, px), y_jog, max(sx, px), y_jog, w)
            rt.via4(px, y_jog)
            rt.seg(M4, px, py, px, y_jog, w)

    return {
        "variant": variant,
        "digital_bbox_um": [round(dig_bbox.left, 3), round(dig_bbox.bottom, 3), round(dig_bbox.right, 3), round(dig_bbox.top, 3)],
        "legs_bbox_um": [round(legs_bbox.left, 3), round(legs_bbox.bottom, 3), round(legs_bbox.right, 3), round(legs_bbox.top, 3)],
        "array_bbox_um": [round(arr_bbox.left, 3), round(arr_bbox.bottom, 3), round(arr_bbox.right, 3), round(arr_bbox.top, 3)],
        "current_adc_site_um": list(cfg.CURRENT_ADC_SITE_UM),
        "routed_select_lines": {"rows": n_rows, "cols": n_cols, "total": n_rows + n_cols},
        "array_escapes": {k: {"side": v[0], "die_um": [v[1], v[2]]} for k, v in sorted(arr_esc.items())},
    }
