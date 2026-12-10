"""Physical floorplan of the run3 chip assembly (issue #211, part of #203).

The record of the chip's geometry: template slot dimensions, the pad ring,
the composed-frame pin and bundle tables, the placement, and the pad-ring and
cell block models the compose request is built from. Pure geometry -- nothing
here runs a tool or writes a file; ``assemble_run3_top.py`` composes it and is
the documented entry point (CLI, ``--check`` contract; README.md has the
prose). The constant blocks carry the measured findings each answers.
"""
from __future__ import annotations

from pathlib import Path

import generate_run3_top as gen

HERE = Path(__file__).resolve().parent

# --- template slot geometry -------------------------------------------------
#
# Quarter slot 0p5x0p5_def_all of the shuttle template (mith.ro
# gf180mcu-project-template, "Generated: 24 Oct 2026 01:02 UTC"; slots.json
# carries generated_at 2026-10-24T01:02:29Z and no revision number). Seal ring
# is 26 um per template edge and is added by the shuttle flow, not drawn here.
DIE_W_UM = 1936.0
DIE_H_UM = 2531.0

# --- pad ring ---------------------------------------------------------------
PAD_SIDE_UM = 80.0          # Metal5 (81/0) pad square
PAD_OPEN_UM = 60.0          # 37/0 pad opening, enclosed 10 um (PAD.4 >= 2 um)
SIGNAL_PAD_X_LEFT = 130.0   # left/right edge pad centres
SIGNAL_PAD_X_RIGHT = DIE_W_UM - SIGNAL_PAD_X_LEFT
SIGNAL_PAD_Y0 = 240.0       # L01..L24 (left) / L25..L48 (right), bottom-up
SIGNAL_PAD_PITCH = 85.0
SIGNAL_PADS_PER_EDGE = 24
POWER_PAD_Y = DIE_H_UM - 130.0   # top edge: 4 DVDD + 4 DVSS, unconnected
POWER_PAD_XS = (250.0, 455.0, 660.0, 865.0, 1070.0, 1275.0, 1480.0, 1685.0)
BUNDLE_PAD_Y = 130.0        # bottom edge: L37..L48

# Cell columns (cell origin x; instances spread over their pads' y, so each
# private-plate route is one straight Metal5 run at its pad's y).
COL_X_LEFT = 600.0    # instances whose pad is on the left edge (L01..L24)
COL_X_RIGHT = 1000.0  # instances whose pad is on the right edge (L25..L48)

# Composed-frame pin offsets (x, y) in um and escape directions, read from
# the committed cell GDS. BL/WL/PL points are the centres of the pins' own
# 0.42 um Metal1 pads (the Metal1 text labels sit there for BL/WL/PL; the VB
# label does not: its conductor is the cell's tap-ring outline, so the VB
# point is the midpoint of the ring's top-wall metal, chosen so a full
# 0.42 um landing window fits inside the conductor with the deck's
# metal1.space.1 (0.23 um) kept to every other net's metal -- derived from
# the committed GDS). tests/test_run3_top_assembly.py asserts this table's
# key set and the PL pad-y alignment, not the offset values against the GDS;
# the values themselves are verified end-to-end by gen-compose's per-leg
# landed_on_block assertion below and by the LVS compare.
# Regenerated cells must keep these or the plate-route alignment below
# breaks (the compose asserts it).
# The 31-instance GDS still omits this five-sample split. Its complete-array
# Region II master needs independent integration and verification on this die.
PENDING_ASSEMBLY = {"cell_candidate2_Amin_G2x"}

PIN_OFFSET_UM = {
    "cell_candidate1": {"PL": (0.21, 0.36), "BL": (5.69, 0.21),
                        "WL": (5.05, 1.38), "VB": (1.99, 3.385)},
    "cell_candidate1_A2x_G2x": {"PL": (0.21, 0.36), "BL": (5.69, 0.42),
                                "WL": (5.05, 1.80), "VB": (1.99, 4.385)},
    "cell_candidate1_A2x_Gmin": {"PL": (0.21, 0.36), "BL": (5.69, 0.42),
                                 "WL": (5.05, 1.80), "VB": (1.99, 3.385)},
    "cell_candidate1_Amin_G2x": {"PL": (0.21, 0.36), "BL": (5.69, 0.21),
                                 "WL": (5.05, 1.38), "VB": (1.99, 4.385)},
    "cell_candidate2": {"PL": (5.71, 1.0), "BL": (0.00, 0.00),
                        "WL": (0.00, 2.91), "VB": (3.99, 2.99)},
    "cell_candidate3": {"PL": (5.01, 0.36), "BL": (0.21, 0.21),
                        "WL": (0.775, 1.38), "VB": (2.655, 2.99)},
    "cell_candidate3_Amin_G2x": {"PL": (5.01, 0.36), "BL": (0.21, 0.21),
                                 "WL": (0.775, 1.38), "VB": (3.50, 4.28)},
}

# Escape direction (deg) per pin: the way the route leaves the pin. Ports
# face their routing side so gen-compose's own-block escape margins cover
# the approach: left-column pins face west (180), their east-side BL/WL face
# east (0); right-column pins face west (toward their trunks), C3's PL faces
# east (toward the right-edge plate pads).
PIN_DIRECTION = {
    "cell_candidate1": {"PL": 180, "BL": 0, "WL": 0, "VB": 180},
    "cell_candidate1_A2x_G2x": {"PL": 180, "BL": 0, "WL": 0, "VB": 180},
    "cell_candidate1_A2x_Gmin": {"PL": 180, "BL": 0, "WL": 0, "VB": 180},
    "cell_candidate1_Amin_G2x": {"PL": 180, "BL": 0, "WL": 0, "VB": 180},
    "cell_candidate2": {"PL": 0, "BL": 180, "WL": 180, "VB": 180},
    "cell_candidate3": {"PL": 0, "BL": 180, "WL": 180, "VB": 180},
    "cell_candidate3_Amin_G2x": {"PL": 0, "BL": 180, "WL": 180, "VB": 180},
}

BUNDLE_WIDTH_UM = 0.42
PIN_LADDER_CLEAR_UM = 3.3  # pad-leg run y sits this far below the lowest pin
PL_ROUTE_WIDTH_UM = 5.0
PAD_ROUTE_PORT_WIDTH_UM = 5.0  # port width drives the own-block escape margin

# Shared-net trunk x per bundle net (um). Each net lands on the bottom-edge
# pad labelled with its signal; the pad's position is read from the drawn pad
# records (BOTTOM_PAD_X), never restated here. Pad id -> net:
#   L37 BL_C1_Amin | L38 BL_C1_A2x | L39 BL_C2_Amin
#   L40 BL_C3_Amin | L41 WL_C1_Amin | L42 WL_C1_A2x
#   L43 WL_C2_Amin | L44 WL_C3_Amin | L45 VBW_C3
# Left-driven groups connect their trunk at the group's lowest pin; the C3
# trunks (right column) are the pads' own verticals rising to the group's
# highest pin. Trunk x per metal keeps same-plane paths keep-clear (the
# constructor asserts every pair below).
BUNDLE_NETS = {
    # signal: (route role, trunk x, connects-at)
    "BL_C1_Amin": ("metal4", 615.0, "low"),
    "BL_C1_A2x": ("metal4", 615.0, "low"),
    "BL_C2_Amin": ("metal4", 588.0, "low"),
    "BL_C3_Amin": ("metal4", 760.0, "high"),
    "WL_C1_Amin": ("metal3", 617.0, "low"),
    "WL_C1_A2x": ("metal3", 617.0, "low"),
    "WL_C2_Amin": ("metal3", 586.0, "low"),
    "WL_C3_Amin": ("metal3", 880.0, "high"),
    "VBW_C3": ("metal2", 640.0, "high"),
}
SUBSTRATE_NET = gen.SUBSTRATE_NET          # VSS_ANALOG (generator placeholder)
SUBSTRATE_TRUNK_X = 570.0                  # metal2, left of the left column

# --- WL antenna remedy (evaluated, deferred) + the C3 substrate tap ---------
#
# The precheck's gating antenna stage reports the shared WL trunks over the
# ANT.16_ii_ANT.4 limit (Metal3 perimeter area vs thick gate oxide area,
# 400): measured ratios 429-1035 at gf180mcuD. The deck's diode filtering
# divides the ratio by (gate + 15*(n_diode + p_diode + nwell))
# (antenna.rb, antenna_check_gf180mcu), so one n-diode per WL net would
# clear every violation: the worst net needs >= 0.245 um^2 of diode area --
# a 0.6 um COMP body in NPLUS outside NWELL with one contact and a Metal1
# landing, enclosures taken from the drawn cells' own tap ring (NPLUS over
# COMP 0.16 um; the PDK contact 0.22 um square with 0.10 um COMP/Metal1
# enclosure, above the CO.4 floor). That remedy is evaluated here and
# deliberately NOT drawn: the WL pads are bench-driven program-path pads
# whose bias record is unratified (OPEN-B3; the proposed gate/well-drive
# benches hold WL at -3.3 V and -6.0 V), and the clamp is an n+/p-substrate
# junction rated bv = 11 V (spec/hv-pad-protection-decision.md) that
# forward-conducts for any WL below the substrate -- on silicon it would
# hold WL to roughly -0.6 .. +11 V and sink bench current into VSS_ANALOG
# beside the C3 column. Per the #210 record's standard for the HV program
# legs, whether a junction may hang on a program pad is an operator
# decision, not a layout edit (README.md, "Precheck applicability"); the
# findings are recorded in drc_antenna_report.json on the shared WL trunks.
# The private pad on capacitor diffusion has zero markers after #539.
DIODE_COMP_UM = 0.6            # sizes the substrate tap body (and the
DIODE_ENC_UM = 0.16            # evaluated, unapplied WL diode remedy above)
DIODE_CONTACT_UM = 0.22        # the PDK contact square
DIODE_M1_UM = 0.42             # Metal1 landing over the contact
# The C3 cells carry no substrate tap at all (their tap ring is NPLUS in
# NWELL), so this file draws the C3 column's only p-substrate tie: one
# PCOMP in PPLUS outside NWELL beside the C3 column's top, tied to the
# substrate net VSS_ANALOG with its own Metal2 branch: NOT to a signal
# net -- a substrate tap on a signal net extracts as an ohmic substrate
# tie, and the LVS run against one merged WL_C3_Amin into the substrate
# net (measured 2026-11-18; a bare diode body extracts as nothing at all,
# which is what the reference expects). The branch runs at a y above
# every band, where the only Metal2 is net-own geometry or ended trunks.
TAP_TRUNK_OFFSET_UM = 8.0      # tap body centre x, east of the C3 WL trunk
TAP_RISE_UM = 8.0              # tap body centre y, above the group's top pin
C3_TAP_BRANCH_LIFT_UM = 16.0   # branch y, above the tap and every band

# Which instance-table group each shared net serves.
GROUP_OF_NET = {
    "BL_C1_Amin": "C1-Amin", "BL_C1_A2x": "C1-A2x", "BL_C2_Amin": "C2-Amin",
    "BL_C3_Amin": "C3-Amin", "WL_C1_Amin": "C1-Amin", "WL_C1_A2x": "C1-A2x",
    "WL_C2_Amin": "C2-Amin", "WL_C3_Amin": "C3-Amin", "VBW_C3": "C3-Amin",
}


# --- placement --------------------------------------------------------------
def pad_block(pad_signal: str, pads: list[dict]) -> str:
    """Which padring strip block carries a connected pad, by its signal."""
    for pad in pads:
        if pad["label"] == pad_signal:
            for strip_id, keep in PADRING_STRIPS.items():
                if keep(pad):
                    return strip_id
    raise KeyError(pad_signal)


# Bottom-edge x per pad id (the shared/tie pads and the three unused slots;
# physical mapping recorded here and in README.md -- see BUNDLE_NETS for the
# net each bundle pad serves).
BOTTOM_PAD_X = {"L37": 540.0, "L38": 450.0, "L39": 360.0, "L40": 760.0,
                "L41": 270.0, "L42": 180.0, "L43": 90.0, "L44": 880.0,
                "L45": 640.0, "L46": 1150.0, "L47": 1260.0, "L48": 1370.0}


def pad_centre(pad_id: str) -> tuple[float, float]:
    """Centre of a logical pad id: L01..L24 left edge and L25..L36 right edge
    bottom-up at SIGNAL_PAD_PITCH; L37..L48 along the bottom edge at
    BOTTOM_PAD_X."""
    n = int(pad_id[1:])
    if n <= SIGNAL_PADS_PER_EDGE:
        return SIGNAL_PAD_X_LEFT, SIGNAL_PAD_Y0 + (n - 1) * SIGNAL_PAD_PITCH
    if n <= 36:
        return SIGNAL_PAD_X_RIGHT, SIGNAL_PAD_Y0 + (n - 25) * SIGNAL_PAD_PITCH
    return BOTTOM_PAD_X[pad_id], BUNDLE_PAD_Y


def bundle_pad(net: str, pads: list[dict]) -> dict:
    """The pad record a bundle net lands on: the pad labelled with the net's
    signal. The landing patch and the pad leg take the pad's position from
    here, so a BOTTOM_PAD_X edit moves the pad and its patch together."""
    found = [p for p in pads if p["label"] == net]
    assert len(found) == 1, net
    return found[0]


def build_placement() -> list[dict]:
    """One row per instance-table instance: the placed ones carry their cell,
    column origin and the pad-aligned plate pin; the five rows whose cell
    awaits integration into this direct-pad assembly are carried as excluded."""
    rows: list[dict] = []
    for inst in gen.build_instances():
        cell = gen.cell_name(inst["candidate"], inst["access"], inst["capacitor"])
        row = dict(inst, cell=cell, placed=cell not in PENDING_ASSEMBLY)
        if row["placed"]:
            px, py = PIN_OFFSET_UM[cell]["PL"]
            pad_x, pad_y = pad_centre(inst["pad"])
            col = COL_X_LEFT if pad_x < DIE_W_UM / 2.0 else COL_X_RIGHT
            row["origin"] = (col, round(pad_y - py, 4))
            row["pin_um"] = (round(col + px, 4), round(pad_y, 4))
            assert row["pin_um"][1] == pad_y
        rows.append(row)
    placed = [r for r in rows if r["placed"]]
    assert len(placed) == 31 and len(rows) == 36
    return rows


def instance_ports(rows: list[dict], port: str) -> list[tuple[dict, tuple[float, float]]]:
    """(row, composed-frame pin) for every placed instance's `port` pin."""
    out = []
    for row in rows:
        if not row["placed"]:
            continue
        ox, oy = row["origin"]
        px, py = PIN_OFFSET_UM[row["cell"]][port]
        out.append((row, (round(ox + px, 4), round(oy + py, 4))))
    return out


def c3_tap_branch(rows: list[dict]) -> dict:
    """The C3 substrate tap's placement and its branch geometry (see the
    constant block): tap body centre east of the C3 WL trunk and above the
    group's highest pin, the Metal2 branch y above the C3 group's top stub,
    and the left-column VB pin the branch lands on -- the highest one below
    the branch whose descent corridor is free of other cells."""
    _role, trunk_x, _connect_at = BUNDLE_NETS["WL_C3_Amin"]
    pins = [(r, p) for r, p in instance_ports(rows, "WL")
            if r["group"] == GROUP_OF_NET["WL_C3_Amin"]
            and r["origin"][0] == COL_X_RIGHT]
    assert pins, "WL_C3_Amin"
    pins.sort(key=lambda rp: rp[1][1])
    _top_row, top_pt = pins[-1]
    tap_x = round(trunk_x + TAP_TRUNK_OFFSET_UM, 4)
    tap_y = round(top_pt[1] + TAP_RISE_UM, 4)
    branch_y = round(tap_y + C3_TAP_BRANCH_LIFT_UM, 4)
    vb_pins = instance_ports(rows, "VB")
    left_vb = [(r, p) for r, p in vb_pins
               if r["origin"][0] == COL_X_LEFT and p[1] <= branch_y - 5.0]
    left_vb.sort(key=lambda rp: rp[1][1])
    assert left_vb, "no left-column VB pin below the C3 tap branch"
    vbx_row, vbx_pt = left_vb[-1]
    above = [p[1] for r, p in vb_pins if r["origin"][0] == COL_X_LEFT
             and vbx_pt[1] < p[1] < branch_y - 2.0]
    assert not above, f"left-column cells inside the tap-branch descent: {above}"
    return {"tap_x": tap_x, "tap_y": tap_y, "branch_y": branch_y,
            "block": vbx_row["name"], "pin": vbx_pt}


# --- pad ring ---------------------------------------------------------------
def build_pads(pad_table: dict) -> list[dict]:
    """48 signal pads from pad_table.json (labelled only when this assembly
    connects them) plus the template's 8 unconnected power pads."""
    placed_ids = {r["pad"] for r in build_placement() if r["placed"]}
    pads = []
    for entry in pad_table["pads"]:
        x, y = pad_centre(entry["pad"])
        labelled = entry["signal"] in BUNDLE_NETS or entry["pad"] in placed_ids
        pads.append(dict(entry, x=x, y=y, label=entry["signal"] if labelled else None))
    assert len(pads) == 48
    assert sum(1 for p in pads if p["label"]) == 40
    for i, x in enumerate(POWER_PAD_XS):
        pads.append({"pad": f"PWR_{i + 1}", "signal": None,
                     "x": x, "y": POWER_PAD_Y, "label": None})
    return pads


def cell_block(row: dict, facing: dict) -> dict:
    cell = row["cell"]
    return {
        "id": row["name"],
        "cell": {
            "gds_path": str(HERE.parent / cell / f"{cell}.gds"),
            "cell_name": cell,
            "ports": [
                {"name": name,
                 "x_um": PIN_OFFSET_UM[cell][name][0],
                 "y_um": PIN_OFFSET_UM[cell][name][1],
                 "layer": {"layer": 34, "datatype": 0},
                 "direction_deg": facing.get((row["name"], name),
                                             PIN_DIRECTION[cell][name]),
                 "width_um": 0.42}
                for name in ("BL", "WL", "PL", "VB")
            ],
        },
    }


def pad_port_direction(pad: dict) -> int:
    """Bond pads face the die interior: left-edge pads east (0 deg), right-edge
    pads west (180), bottom-edge pads north (90) -- the direction the routes
    approach from, so gen-compose's own-block escape margins cover them."""
    y = pad["y"]
    if y == BUNDLE_PAD_Y:
        return 90
    return 0 if pad["x"] < DIE_W_UM / 2.0 else 180


PADRING_STRIPS = {
    # strip id -> filter over the pad list; four slim blocks so every route
    # crosses a strip's bounding box only at its own pad's approach (a
    # die-sized block bbox would push the router onto die-scale detour
    # lanes, which then collide with each other outside the die).
    "pads_left": lambda pad: pad["x"] < DIE_W_UM / 2.0 and pad["y"] != BUNDLE_PAD_Y,
    "pads_right": lambda pad: pad["x"] > DIE_W_UM / 2.0 and pad["y"] != BUNDLE_PAD_Y,
    "pads_bottom": lambda pad: pad["y"] == BUNDLE_PAD_Y,
    "pads_top": lambda pad: pad["y"] == POWER_PAD_Y,
}


def padring_block(strip_pads: list[dict], strip_id: str) -> dict:
    # this strip's piece of the die outline (quarter-slot template border):
    # four slim bars, one per strip, so no block ever spans the whole die
    bars = {"pads_left": [0.0, 0.0, 10.0, DIE_H_UM],
            "pads_right": [DIE_W_UM - 10.0, 0.0, DIE_W_UM, DIE_H_UM],
            "pads_bottom": [0.0, 0.0, DIE_W_UM, 10.0],
            "pads_top": [0.0, DIE_H_UM - 10.0, DIE_W_UM, DIE_H_UM]}
    shapes: list[dict] = [{"layer": [0, 0], "name": "BORDER",
                           "rect_um": bars[strip_id]}]
    labels: list[dict] = []
    half = PAD_SIDE_UM / 2.0
    open_half = PAD_OPEN_UM / 2.0
    for pad in strip_pads:
        x, y = pad["x"], pad["y"]
        shapes.append({"layer": [81, 0], "name": "Metal5",
                       "rect_um": [x - half, y - half, x + half, y + half]})
        shapes.append({"layer": [37, 0], "name": "Pad",
                       "rect_um": [x - open_half, y - open_half,
                                   x + open_half, y + open_half]})
        if pad["label"]:
            labels.append({"layer": [81, 10], "text": pad["label"],
                           "at_um": [x, y]})
    return {"shapes": shapes, "labels": labels}


def padring_ports(pads: list[dict]) -> list[dict]:
    """Explicit padring ports: one per connected pad, at its centre, facing
    the interior. Port names are the pad signals (== the net names)."""
    def port_xy(pad: dict) -> tuple[float, float]:
        """Port at the pad's inner edge: the route leaves from there and its
        drawn metal overlaps only the tail of its own pad, so no route ever
        crosses its strip block's interior."""
        x, y = pad["x"], pad["y"]
        if y == BUNDLE_PAD_Y:
            return x, y + PAD_SIDE_UM / 2.0
        if x < DIE_W_UM / 2.0:
            return x + PAD_SIDE_UM / 2.0, y
        return x - PAD_SIDE_UM / 2.0, y

    return [{"name": pad["label"], "x_um": port_xy(pad)[0],
             "y_um": port_xy(pad)[1],
             "layer": {"layer": 81, "datatype": 0},
             "direction_deg": pad_port_direction(pad),
             "width_um": PAD_ROUTE_PORT_WIDTH_UM}
            for pad in pads if pad["label"]]
