#!/usr/bin/env python3
# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Generate the nine-bit Run 3 demo top: demo_top.gds and its pad table (issue #635).

One core, top cell ``demo_top``, holding what the 3 x 3 SPI demo needs between
its pads:

  * the post-A2 digital macro ``antifuse_digital_top`` routed at N = 3
    (rtl/pnr/n3/a2/antifuse_digital_top.gds), top left, placed ``mirror_y``:
    that route brings its 24 Metal2 signal pins out on its south edge, and the
    routes here leave the macro north into the empty corridor above it, so the
    macro is flipped and every signal pin sits on its north edge;
  * the program and read legs, ``demo_legs`` (layout/demo_legs, issue #634),
    below the macro, placed as drawn: 143.92 x 68.80 um, the measured block in
    place of the 200 x 50 um allowance PR #599 reserved;
  * the 3 x 3 array with its selectors, ``array_3x3`` (layout/array_3x3, issue
    #633), placed as drawn, on the right.

Below the core, four bare pad sites at the full ring pitch, one per dedicated
pad, drawn at the template's pad footprint like layout/run3_top (Metal5 pad,
pad opening, label). The 16 intra-core and dedicated-pad connections (issue
#722) are routed on top-level Metal2-Metal5 and Via2-Via4 while preserving all
three block placements, pad sites and external supply boundaries. The 14
host-shared pads (six signals, eight power) are the host's own frame pads and
are not drawn. A label-only ``boundary`` block names the sixteen nets of the
host interface where the host reaches them (issue #723), so intended-top LVS
promotes exactly that interface. The macro's ``bd_detect`` input is tied to
digital ``VSS`` (issue #946): this top carries no breakdown front end, and
spec/breakdown-detect-decision.md section 8 records its capture input as tied
low. The post-A2 ports ``pump_en`` and ``pump_ready`` are macro pins this top
does not connect: the selected external-VPP configuration (F1) has no pump to
drive or listen to.

Writes two committed artifacts beside this script:

  demo_top.gds     the composed top (klt draw + klt gen-compose, with the 16
                   intra-core and dedicated-pad routes and the bd_detect tie)
  pad_table.json   machine-readable pad table, placement, per-site split
                   axes and area under both pad-charging conventions

``--check`` regenerates both into a scratch directory and byte-compares them
against the committed copies; like layout/run3_top/assemble_run3_top.py it
stops under any klt release other than the recorded one before composing.
The PEP-723 header pins that release (``KLT_RELEASE``), so

    uv run --no-project --script layout/demo_top/generate_demo_top.py --check

runs under it whatever ``klt`` the host has on PATH -- the form CI runs; the
read-back check below still needs the ``klayout`` binary.

Where the numbers come from. Pad counts and the two charging conventions follow
PR #599 (``feature/issue-595`` at the commit recorded in ``PR599``), which was
open under a ratification hold and not on ``main`` when this was written: its
figures are cited from that branch, not restated as ratified, and this file
depends on nothing from it. PR #599's placement model assumed the six selector
pairs pack into a 54 um column; ``array_3x3`` as drawn is 190.71 x 510.44 um,
so this top places the real macro and the pad table states both cores. The
macro footprints are measured from the committed GDS with ``klt cells``. Area
is geometry; the one corner-dependent input is the digital route's timing
corner, recorded from the SPEF-annotated STA of the post-A2 route, and
``corner_basis`` in the pad table says so per number.

Module layout: this file is the compose driver (``klt draw`` + ``klt
gen-compose``), the ``klayout -b`` read-back check and the CLI; the model the
pad table is built from lives in two sibling modules it imports and
re-exports, so ``import generate_demo_top as demo`` (tests/test_demo_top.py)
keeps every model name:

    demo_floorplan.py  floorplan, placement, pad sites and area model
    demo_supply.py     external-vs-pump supply comparison and #636 handoff
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
KLT_RELEASE = "0.9.2"  # the stream the committed GDS was composed with
sys.path.insert(0, str(HERE))

from demo_floorplan import (  # noqa: E402,F401  facade re-exports
    ARRAY, BOUNDARY, BOUNDARY_CELL, BUDGET_UM2, CELLS, CHANNEL, CORNER_BASIS, DEDICATED, GAP,
    HOST_POWER_PADS, HOST_SIGNALS, ISOLATION_STRAP_X_UM, LEGS, MATRIX_PITCH, MODEL_GDS, N,
    ON_DIE_PROGRAM_SUPPLY, PAD_CHANNEL, PAD_CONVENTIONS, PAD_DEPTH, PAD_OPEN_UM,
    PAD_SIDE_UM, PAD_WIDTH, PLACED_GDS, PLACED_ORIENTATION, PLACED_TARGETS, PR599, PR599_LEG_HEIGHT,
    PR599_LEG_WIDTH, RING_PITCH, ROOT, SITE_RULE, TOP, area, cell_box, emit,
    pad_sites, placement, pr599_model, site_assignment, top_bbox_um)
from demo_supply import (  # noqa: E402,F401  facade re-exports
    SUPPLIER_CANDIDATE_173, WORKING_CONTRACT_640, supply_integration)


def run_checked(cmd: list[str], what: str) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"{what} failed ({r.returncode}):\n{r.stdout}{r.stderr}")
    return r.stdout


def klt_version(klt: list[str]) -> str:
    return run_checked(klt + ["--version"], "klt --version").strip().split()[-1]


def measure(klt: list[str], rel: str) -> dict:
    """A cell's drawn bounding box, in um, straight from the stream."""
    cells = json.loads(run_checked(klt + ["cells", rel, "--top", "--format", "json"], f"klt cells {rel}"))
    top = cells["cells"][0]
    return {"cell_name": top["name"], "bbox_um": top["bbox_um"]}


def wh(box: dict) -> list[float]:
    """Whole dbu of the box's width and height; the subtraction leaves float noise."""
    return [round(box["bbox_um"]["right"] - box["bbox_um"]["left"], 3),
            round(box["bbox_um"]["top"] - box["bbox_um"]["bottom"], 3)]


def build_pad_table(masters: dict, klt_ver: str) -> dict:
    assignment = site_assignment()
    pl = placement(masters)
    dedicated = pad_sites()
    shared = len(HOST_SIGNALS) + HOST_POWER_PADS
    return {
        "schema": "demo-top-pad-table/1",
        "top_cell": TOP,
        "digital_macro": {"n": N, "path": PLACED_GDS["digital_n3"],
                          "orientation": PLACED_ORIENTATION.get("digital_n3", "none"),
                          "bbox_wh_um": masters["digital_n3"]},
        "array_macro": {**ARRAY, "bbox_wh_um": masters["array_3x3"],
                        "note": "placed as drawn, selectors in six 80 um strips; its README's outline "
                                "is what this top must place"},
        "source": PR599,
        "measured_gds_bbox_wh_um": masters,
        "matrix_pitch_um": list(MATRIX_PITCH),
        "legs": {**LEGS, "bbox_wh_um": masters["legs"],
                 "rect_um": [*pl["legs_bbox_target_um"], round(pl["legs_bbox_target_um"][0] + masters["legs"][0], 3),
                             round(pl["legs_bbox_target_um"][1] + masters["legs"][1], 3)],
                 "status": "placed as drawn; routed to the array's selectors in layout/demo_analog (#634), "
                           "and joined to digital_n3, array_3x3 and its dedicated pads here (#722)"},
        "core": {k: pl[k] for k in ("core_outline_um", "core_area_um2", "left_column_height_um",
                                    "right_column_height_um")},
        "digital_isolation": {
            "strap_um": [ISOLATION_STRAP_X_UM,
                         round(route_levels({"placement": pl, "measured_gds_bbox_wh_um": masters})["y_leg_ch"]["VSS"]
                               - M5_W / 2, 3)],
            "note": "isolate_digital.py draws the digital macro's DNWELL and P+ guard ring from the "
                    "placed wells; the ring's Metal1-Metal5 stack rises in the strap column down to the "
                    "analog return's Metal5 run. verification.isolation reads the drawn ring back.",
        },
        "placement": pl,
        "site_assignment": assignment,
        "demo_pads": {
            "dedicated": dedicated,
            "host_signals": [{"pad": p, "direction": d, "host_must_provide": w} for p, d, w in HOST_SIGNALS],
            "host_power_pads": HOST_POWER_PADS,
            "host_power": ["DVDD x4", "DVSS x4"],
            "dedicated_count": len(dedicated),
            "shared_count": shared,
            "used_physical_pads": len(dedicated) + shared,
            "counts_match_pr599": {"dedicated": 4, "shared": 14, "match": len(dedicated) == 4 and shared == 14},
            "charge_basis": "one full CoB ring pitch per dedicated site, at LEF cell depth",
            "charged_site_um": [RING_PITCH, PAD_DEPTH],
            "lef_cell_um": [PAD_WIDTH, PAD_DEPTH],
            "charged_pad_area_um2": len(dedicated) * RING_PITCH * PAD_DEPTH,
            "lef_pad_area_um2": len(dedicated) * PAD_WIDTH * PAD_DEPTH,
            "on_die_program_supply": {
                **ON_DIE_PROGRAM_SUPPLY,
                "statement": "If the on-die program supply (issue #637, gf180-charge-pump) lands, the "
                             "dedicated VPP pad is removed and the dedicated count drops to 3; the 14 "
                             "host-shared pads are unchanged.",
                "dedicated_count_after": len(dedicated) - 1,
            },
        },
        "area": area(pl, pr599_model(masters), len(dedicated)),
        "supply_integration": supply_integration(pl, masters, len(dedicated), shared),
        "corner_basis": CORNER_BASIS,
        "not_claimed": [
            "No host-owned pad wiring: the 14 host-shared pads (SCLK, CS_N, MOSI, MISO, clk, rst_n, "
            "DVDD x4, DVSS x4), digital VDD/VSS, legs VDD, array VDDL and the analog-return host pad "
            "assignment remain open (#724).",
            "No pad cell, clamp or ESD structure: the dedicated sites are bare pads at the template footprint.",
            "No final density fill (#725); the full demo_top LVS request (#723) compares the digital "
            "macro, legs and array together on this stream.",
            "Programming yield, read margin and the electrical behavior of anything placed here.",
            "No propagated-clock STA or gate-level simulation of the post-A2 route: its SPEF-annotated STA uses "
            "an ideal clock (corner_basis.digital_macro_bbox).",
            "No breakdown front end: the macro's bd_detect input is tied to digital VSS (#946), as "
            "spec/breakdown-detect-decision.md section 8 records for this demo, so the no-detect code it "
            "returns gives no lower bound on oxide survival.",
            "No connection for the post-A2 ports pump_en and pump_ready: pins of the placed macro and "
            "nothing else here (the external F1 configuration has no pump).",
            "PR #599's figures are a citation from its branch, not a ratified sizing.",
        ],
        "provenance": {
            "klt_version": klt_ver,
            "input_hashes": {label: "sha256:" + hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
                             for label, rel in {**PLACED_GDS, **MODEL_GDS}.items()},
            "geometry_basis": "capacitor W/L: spec/capacitor-geometry-decision.md; access W/L: the drawn "
                              "XM1 literals of layout/cell_*/lvs_reference.spice (layout/run3_top/generate_run3_top.py)",
        },
    }


# --- Top-level routing (issue #722) --------------------------------------------
# GF180 5LM layers (Metal2..Metal5 and Via2..Via4) and conservative widths/pads.
M2, VIA2, M3, VIA3, M4, VIA4, M5 = 36, 38, 42, 40, 46, 41, 81
M2_W, M3_W, M4_W, M5_W = 0.28, 0.42, 0.42, 0.50
VIA_CUT = 0.26
VIA_PAD_M2 = VIA_PAD_M3 = VIA_PAD_M4 = 0.42
VIA_PAD_M5 = 0.50

# Read placed pin positions and array_3x3 Metal5 channel spans using `klayout -b`
# so the generator works both under `python3 -I` (no klayout wheel) and `uv run`.
PIN_READ_SCRIPT = """
import json
import pya

METALS = (34, 36, 42, 46, 81)
M5 = 81
M5_W = 0.50
out = {"pins": {}, "array_channels": {}}
for block_id, spec in REQUEST.items():
    ly = pya.Layout()
    ly.read(spec["gds"])
    top = ly.cell(spec["cell"])
    dbu = ly.dbu
    tb = top.bbox()
    # gen-compose applies blocks[].orientation about the block's own origin
    # before the target places it; the same flip puts each pin in the top frame.
    orientation = spec.get("orientation", "none")
    flip_x = -1 if orientation in ("mirror_x", "rotate_180") else 1
    flip_y = -1 if orientation in ("mirror_y", "rotate_180") else 1
    ox0 = min(flip_x * tb.left, flip_x * tb.right)
    oy0 = min(flip_y * tb.bottom, flip_y * tb.top)
    tx = spec["target"][0] - ox0 * dbu
    ty = spec["target"][1] - oy0 * dbu
    pins = {}
    for num in METALS:
        for text in pya.Texts(top.shapes(ly.layer(num, 10))).each():
            if text.string in pins:
                raise ValueError(f"Duplicate pin {block_id}.{text.string}")
            pins[text.string] = [round(flip_x * text.x * dbu + tx, 4), round(flip_y * text.y * dbu + ty, 4), num]
    out["pins"][block_id] = pins
    if block_id == "array_3x3":
        if orientation != "none":
            raise ValueError("array_3x3 channel spans are read as drawn")
        metal = pya.Region(top.begin_shapes_rec(ly.layer(M5, 0))).merged()
        for name, (px, py, _) in pins.items():
            lx, ly_um = px - tx, py - ty
            probe = pya.Region(pya.DBox(lx - 0.01, ly_um - 0.01, lx + 0.01, ly_um + 0.01).to_itype(dbu))
            under = metal.interacting(probe)
            ub = under.bbox()
            if under.count() != 1 or abs(ub.bottom * dbu - (ly_um - M5_W / 2)) > 1e-6:
                raise ValueError(f"array_3x3.{name} does not sit on one Metal5 channel")
            out["array_channels"][name] = [
                round(ub.left * dbu + M5_W / 2 + tx, 4),
                round(ub.right * dbu - M5_W / 2 + tx, 4),
            ]
print(json.dumps(out))
"""


def read_placed_pins(table: dict, boxes: dict, work: Path) -> dict:
    pl = table["placement"]
    req = {
        block_id: {
            "gds": str(ROOT / PLACED_GDS[block_id]),
            "cell": boxes[block_id]["cell_name"],
            "orientation": PLACED_ORIENTATION.get(block_id, "none"),
            "target": pl[target_key],
        }
        for block_id, target_key in PLACED_TARGETS
    }
    script = work / "read_pins.py"
    script.write_text(f"REQUEST = {json.dumps(req)}\n" + PIN_READ_SCRIPT)
    return json.loads(run_checked(["klayout", "-b", "-r", str(script)], "klayout -b read_pins"))


def _seg(layer: int, x0: float, y0: float, x1: float, y1: float, width: float) -> dict:
    if x0 != x1 and y0 != y1:
        raise ValueError(f"Non-orthogonal route segment: ({x0}, {y0}) -> ({x1}, {y1})")
    half = width / 2
    return {
        "layer": [layer, 0],
        "rect_um": [
            round(min(x0, x1) - half, 4),
            round(min(y0, y1) - half, 4),
            round(max(x0, x1) + half, 4),
            round(max(y0, y1) + half, 4),
        ],
    }


def _via3(x: float, y: float) -> list[dict]:
    return [
        _seg(M3, x, y, x, y, VIA_PAD_M3),
        _seg(VIA3, x, y, x, y, VIA_CUT),
        _seg(M4, x, y, x, y, VIA_PAD_M4),
    ]


def _via4(x: float, y: float) -> list[dict]:
    return [
        _seg(M4, x, y, x, y, VIA_PAD_M4),
        _seg(VIA4, x, y, x, y, VIA_CUT),
        _seg(M5, x, y, x, y, VIA_PAD_M5),
    ]


def route_levels(table: dict) -> dict:
    """The three corridors' track levels, derived from the placed blocks' edges.

    Every level follows from the floorplan, so re-placing a block moves its
    routes with it instead of leaving them at the old coordinates:
      * ``y_v2``/``y_v3``: the non-stacked M2 -> M3 -> M4 staircase one whole
        micrometre above the digital macro's north edge;
      * ``y_leg_ch``: five Metal5 tracks at 1.5 um pitch in the channel between
        the legs' top and the digital macro's bottom;
      * ``x_east_ch``: six Metal4 tracks at 2.0 um pitch in the channel between
        the digital macro's east edge and array_3x3.
    """
    pl = table["placement"]
    masters = table["measured_gds_bbox_wh_um"]
    dig_top = pl["digital_macro_bbox_target_um"][1] + masters["digital_n3"][1]
    dig_right = pl["digital_macro_bbox_target_um"][0] + masters["digital_n3"][0]
    arr_left = pl["array_macro_bbox_target_um"][0]
    legs_top = pl["legs_bbox_target_um"][1] + masters["legs"][1]
    dig_bottom = pl["digital_macro_bbox_target_um"][1]

    y_v2 = math.ceil(dig_top) + 1.0
    y_v3 = y_v2 + 1.0
    if not (y_v2 > dig_top + 1.5 and y_v3 == y_v2 + 1.0):
        raise ValueError(f"Digital staircase collides with digital_n3 top {dig_top}")

    y_leg_ch = {name: round(legs_top + 2.2 + 1.5 * i, 3)
                for i, name in enumerate(("PROG_EN", "READ_EN", "RDATA", "BLG_I", "VSS"))}
    if not (min(y_leg_ch.values()) > legs_top + 1.5 and max(y_leg_ch.values()) < dig_bottom - 1.5):
        raise ValueError("Horizontal leg channel does not clear legs and digital_n3")

    x_east_ch = {name: round(math.floor(dig_right) + 2.5 + 2.0 * i, 3)
                 for i, name in enumerate(("VDDH_I", "PROG_EN", "READ_EN", "RDATA", "BLG_I", "VSS"))}
    if not (min(x_east_ch.values()) > dig_right + 1.5 and max(x_east_ch.values()) < arr_left - 2.0):
        raise ValueError("Vertical east channel does not clear digital_n3 and array_3x3")
    return {"y_v2": y_v2, "y_v3": y_v3, "y_leg_ch": y_leg_ch, "x_east_ch": x_east_ch}


def build_route_shapes(table: dict, pin_info: dict) -> list[dict]:
    """Build orthogonal Metal2-Metal5 + Via2-Via4 shapes: all 16 measured opens and the bd_detect tie.

    Routing follows a strict HV discipline (Metal4 vertical, Metal5 horizontal)
    through the empty corridors outside the three placed blocks so no two nets
    share a layer at a crossing and no vias are stacked:
      * digital_n3 top M2 pins step up M2 -> Via2 -> M3 -> Via3 -> M4 north of
        the macro; the six row/col onehot nets run straight north on M4 to
        their array_3x3 Metal5 channel rows and turn east on M5;
      * legs north-going pins (PROG_EN, READ_EN, RDATA, BLG_I, VSS) extend on
        M4 into the gap between legs and digital_n3, run east on M5 to the
        channel between digital_n3 and array_3x3, rise on M4, and land on
        digital_n3 (via M5 return) or array_3x3 (east on M5);
      * array_3x3 PLG_I joins array_3x3 VSS by one east-end M5 riser, matching
        layout/demo_analog/generate.py;
      * dedicated pads (VPP, VDDH_I, VCLAMP, IREF) enter on M5 outside their
        pad openings and connect via the empty pad channel below the core;
      * digital_n3 bd_detect steps up like the selects, returns south on M4
        over the macro and lands on the macro's Metal5 VSS strap.
    """
    pins = pin_info["pins"]
    channels = pin_info["array_channels"]
    pads = {s["pad"]: s for s in table["demo_pads"]["dedicated"]}
    levels = route_levels(table)
    y_v2, y_v3, y_leg_ch, x_east_ch = levels["y_v2"], levels["y_v3"], levels["y_leg_ch"], levels["x_east_ch"]

    shapes: list[dict] = []

    def dig_to_m4(pin_name: str) -> tuple[float, float]:
        x, y, layer = pins["digital_n3"][pin_name]
        if layer != M2:
            raise ValueError(f"Expected digital_n3.{pin_name} on M2, got {layer}")
        shapes.extend([
            _seg(M2, x, y, x, y_v2, M2_W),
            _seg(M2, x, y_v2, x, y_v2, VIA_PAD_M2),
            _seg(VIA2, x, y_v2, x, y_v2, VIA_CUT),
            _seg(M3, x, y_v2, x, y_v3, M3_W),
            _seg(VIA3, x, y_v3, x, y_v3, VIA_CUT),
            _seg(M4, x, y_v3, x, y_v3, VIA_PAD_M4),
        ])
        return x, y_v3

    def pad_stub_north(pad_name: str, entry_x: float) -> tuple[float, float]:
        cx, cy = pads[pad_name]["pad_centre_um"]
        half = PAD_SIDE_UM / 2
        if not (cx - half + 1.0 <= entry_x <= cx + half - 1.0):
            raise ValueError(f"Pad {pad_name} entry x={entry_x} outside pad metal [{cx - half}, {cx + half}]")
        pad_top = cy + half
        y_in = pad_top - 1.0   # 1.0 um into the 10 um M5 pad rim, 9.0 um clear of the pad opening
        y_via = pad_top + 5.0  # 5.0 um north of the wide pad metal
        shapes.append(_seg(M5, entry_x, y_in, entry_x, y_via, M5_W))
        shapes.extend(_via4(entry_x, y_via))
        return entry_x, y_via

    # 1. Six row/col onehot selects: digital_n3 -> array_3x3 (straight M4 north, Via4, straight M5 east)
    select_pairs = (
        ("row_onehot[0]", "RSEL_0"),
        ("row_onehot[1]", "RSEL_1"),
        ("row_onehot[2]", "RSEL_2"),
        ("col_onehot[0]", "CSEL_0"),
        ("col_onehot[1]", "CSEL_1"),
        ("col_onehot[2]", "CSEL_2"),
    )
    for dig_pin, arr_pin in select_pairs:
        dx, dy = dig_to_m4(dig_pin)
        _, ay, _ = pins["array_3x3"][arr_pin]
        arr_west = channels[arr_pin][0]
        shapes.append(_seg(M4, dx, dy, dx, ay, M4_W))
        shapes.extend(_via4(dx, ay))
        shapes.append(_seg(M5, dx, ay, arr_west, ay, M5_W))

    # 2. Three digital <-> legs routes (PROG_EN, READ_EN, RDATA): the M5 return
    #    runs above the select routes' staircase, one level per net
    dig_leg_routes = (
        ("prog_en", "PROG_EN", y_v3 + 4.0),
        ("read_en", "READ_EN", y_v3 + 6.0),
        ("sense_in", "RDATA", y_v3 + 8.0),
    )
    for dig_pin, leg_pin, y_ret in dig_leg_routes:
        dx, dy = dig_to_m4(dig_pin)
        lx, ly, _ = pins["legs"][leg_pin]
        yc = y_leg_ch[leg_pin]
        xe = x_east_ch[leg_pin]
        shapes.append(_seg(M4, lx, ly, lx, yc, M4_W))
        shapes.extend(_via4(lx, yc))
        shapes.append(_seg(M5, lx, yc, xe, yc, M5_W))
        shapes.extend(_via4(xe, yc))
        shapes.append(_seg(M4, xe, yc, xe, y_ret, M4_W))
        shapes.extend(_via4(xe, y_ret))
        shapes.append(_seg(M5, xe, y_ret, dx, y_ret, M5_W))
        shapes.extend(_via4(dx, y_ret))
        shapes.append(_seg(M4, dx, y_ret, dx, dy, M4_W))

    # 3. Legs BLG_I -> array BLG_I, and legs VSS -> array VSS
    for pin_name in ("BLG_I", "VSS"):
        lx, ly, _ = pins["legs"][pin_name]
        _, ay, _ = pins["array_3x3"][pin_name]
        arr_west = channels[pin_name][0]
        yc = y_leg_ch[pin_name]
        xe = x_east_ch[pin_name]
        shapes.append(_seg(M4, lx, ly, lx, yc, M4_W))
        shapes.extend(_via4(lx, yc))
        shapes.append(_seg(M5, lx, yc, xe, yc, M5_W))
        shapes.extend(_via4(xe, yc))
        shapes.append(_seg(M4, xe, yc, xe, ay, M4_W))
        shapes.extend(_via4(xe, ay))
        shapes.append(_seg(M5, xe, ay, arr_west, ay, M5_W))

    # 4. Array PLG_I -> array VSS: east-end M5 riser (as layout/demo_analog/generate.py)
    plg_east = channels["PLG_I"][1]
    vss_east = channels["VSS"][1]
    if not plg_east < vss_east:
        raise ValueError("array_3x3.PLG_I east end does not fall inside array_3x3.VSS channel")
    shapes.append(_seg(M5, plg_east, pins["array_3x3"]["PLG_I"][1], plg_east, pins["array_3x3"]["VSS"][1], M5_W))

    # 5. Four dedicated pads: VPP, VDDH_I, VCLAMP, IREF
    # VPP: straight M4 south from legs.VPP into pads.VPP
    vpp_x, vpp_y, _ = pins["legs"]["VPP"]
    _, y_vpp_via = pad_stub_north("VPP", vpp_x)
    shapes.append(_seg(M4, vpp_x, vpp_y, vpp_x, y_vpp_via, M4_W))

    # VDDH_I: north from pads.VDDH_I on M4 -> M5 east at y=-20 -> M4 north in east channel -> M5 east to array
    vddh_cx = pads["VDDH_I"]["pad_centre_um"][0]
    _, y_vddh_via = pad_stub_north("VDDH_I", vddh_cx)
    y_vddh_ch = -20.0
    xe_vddh = x_east_ch["VDDH_I"]
    _, ay_vddh, _ = pins["array_3x3"]["VDDH_I"]
    shapes.append(_seg(M4, vddh_cx, y_vddh_via, vddh_cx, y_vddh_ch, M4_W))
    shapes.extend(_via4(vddh_cx, y_vddh_ch))
    shapes.append(_seg(M5, vddh_cx, y_vddh_ch, xe_vddh, y_vddh_ch, M5_W))
    shapes.extend(_via4(xe_vddh, y_vddh_ch))
    shapes.append(_seg(M4, xe_vddh, y_vddh_ch, xe_vddh, ay_vddh, M4_W))
    shapes.extend(_via4(xe_vddh, ay_vddh))
    shapes.append(_seg(M5, xe_vddh, ay_vddh, channels["VDDH_I"][0], ay_vddh, M5_W))

    # VCLAMP: use M3 for the pad-channel horizontal bridge so only the bare M5
    # pad and its 5 um stub contribute to Metal5 thin-gate antenna ratio
    # (ANT.16_i_ANT.6 <= 400 on legs.VCLAMP's 0.28 x 4.0 um clamp gate).
    lx, ly, _ = pins["legs"]["VCLAMP"]
    pcx = pads["VCLAMP"]["pad_centre_um"][0]
    _, y_pad_via = pad_stub_north("VCLAMP", pcx)
    y_vclamp_ch = -40.0
    shapes.append(_seg(M4, lx, ly, lx, y_vclamp_ch, M4_W))
    shapes.extend(_via3(lx, y_vclamp_ch))
    shapes.append(_seg(M3, lx, y_vclamp_ch, pcx, y_vclamp_ch, M3_W))
    shapes.extend(_via3(pcx, y_vclamp_ch))
    shapes.append(_seg(M4, pcx, y_vclamp_ch, pcx, y_pad_via, M4_W))

    # IREF: M4 south from legs -> M5 east in pad channel -> M4 south into pad stub
    lx, ly, _ = pins["legs"]["IREF"]
    pcx = pads["IREF"]["pad_centre_um"][0]
    _, y_pad_via = pad_stub_north("IREF", pcx)
    y_iref_ch = -60.0
    shapes.append(_seg(M4, lx, ly, lx, y_iref_ch, M4_W))
    shapes.extend(_via4(lx, y_iref_ch))
    shapes.append(_seg(M5, lx, y_iref_ch, pcx, y_iref_ch, M5_W))
    shapes.extend(_via4(pcx, y_iref_ch))
    shapes.append(_seg(M4, pcx, y_iref_ch, pcx, y_pad_via, M4_W))

    # 6. bd_detect tied low (#946): up the staircase, then M4 south over the
    #    macro (no macro Metal4 in that column) onto its northern VSS strap
    dx, dy = dig_to_m4("bd_detect")
    _, y_vss, vss_layer = pins["digital_n3"]["VSS"]
    if vss_layer != M5:
        raise ValueError(f"Expected digital_n3.VSS on M5, got {vss_layer}")
    shapes.append(_seg(M4, dx, dy, dx, y_vss, M4_W))
    shapes.extend(_via4(dx, y_vss))

    return shapes


def build_boundary_labels(table: dict, pin_info: dict) -> list[dict]:
    """Mark each boundary pin on its metal for both full and mixed-level extraction.

    A block pin's label sits at that pin's own drawn text position; a pad's at
    the pad centre. The texts name the sixteen nets the generated reference
    declares as ``demo_top`` pins, so ``klt lvs`` can promote exactly them
    (``layout.pin_source_cells``) and anchor each to its same-named reference
    pin, whatever other labels the placed blocks carry on the same metal.
    """
    pads = {s["pad"]: s for s in table["demo_pads"]["dedicated"]}
    labels = []
    for name, block, pin in BOUNDARY:
        if block == "pads":
            x, y = pads[pin]["pad_centre_um"]
            layer = M5
        else:
            x, y, layer = pin_info["pins"][block][pin]
        # The complete-block extraction reads only these drawing-purpose texts.
        # Standard label-purpose texts also serve the boxed diagnostics and probe.
        for purpose in (0, 10):
            labels.append({"layer": [layer, purpose], "text": name, "at_um": [x, y]})
    return labels


def build_boundary_shapes(table: dict) -> list[dict]:
    """The boundary block's one shape: the core outline as an annotation box.

    ``klt draw`` writes no labels-only cell, so the block carries the same
    kind of 0/0 reservation box ``reservations`` does -- outside every deck's
    connectivity graph and every DRC rule.
    """
    w, h = table["placement"]["core_outline_um"]
    return [{"layer": [0, 0], "name": "BOUNDARY", "rect_um": [0, 0, w, h]}]


# --- GDS composition -----------------------------------------------------------
def draw_block(klt: list[str], work: Path, block_id: str, shapes: list, labels: list) -> tuple[dict, tuple]:
    gds = work / f"{block_id}.gds"
    req_file = work / f"{block_id}_draw.json"
    req_file.write_text(json.dumps({"shapes": shapes, "labels": labels}))
    resp = json.loads(run_checked(klt + ["draw", "--params", str(req_file), "--cell-name", block_id,
                                         "-o", str(gds), "--format", "json"], "klt draw"))
    # a drawn block's own bbox corner: anchoring there is the identity translation
    anchor = (resp["bbox_um"]["x0"], resp["bbox_um"]["y0"])
    return {"id": block_id, "cell": {"gds_path": str(gds), "cell_name": block_id, "ports": []}}, anchor


def compose_request(klt: list[str], table: dict, boxes: dict, work: Path) -> dict:
    pl = table["placement"]
    w, h = pl["core_outline_um"]
    sites = table["demo_pads"]["dedicated"]
    outline_shapes = [
        {"layer": [0, 0], "name": "CORE", "rect_um": [0, 0, w, h]},
    ] + [{"layer": [0, 0], "name": f"SITE_{s['pad']}", "rect_um": s["site_rect_um"]} for s in sites]
    pad_shapes, pad_labels = [], []
    half, open_half = PAD_SIDE_UM / 2, PAD_OPEN_UM / 2
    for s in sites:
        cx, cy = s["pad_centre_um"]
        pad_shapes += [
            {"layer": [81, 0], "name": "Metal5", "rect_um": [cx - half, cy - half, cx + half, cy + half]},
            {"layer": [37, 0], "name": "Pad", "rect_um": [cx - open_half, cy - open_half, cx + open_half, cy + open_half]},
        ]
        pad_labels.append({"layer": [81, 10], "text": s["pad"], "at_um": [cx, cy]})
    pin_info = read_placed_pins(table, boxes, work)
    route_shapes = build_route_shapes(table, pin_info)
    boundary_labels = build_boundary_labels(table, pin_info)
    blocks, order, targets = [], [], {}

    def add(block_id, block, target):
        blocks.append({"id": block_id, **block})
        order.append(block_id)
        targets[block_id] = {"x": float(target[0]), "y": float(target[1])}

    for block_id, shapes, labels in (
        ("reservations", outline_shapes, []),
        ("pads", pad_shapes, pad_labels),
        ("routes", route_shapes, []),
        ("boundary", build_boundary_shapes(table), boundary_labels),
    ):
        block, anchor = draw_block(klt, work, block_id, shapes, labels)
        add(block_id, block, anchor)
    for block_id, target_key in PLACED_TARGETS:
        add(block_id, {"cell": {"gds_path": str(ROOT / PLACED_GDS[block_id]),
                                "cell_name": boxes[block_id]["cell_name"], "ports": []},
                       "orientation": PLACED_ORIENTATION.get(block_id, "none")},
            pl[target_key])
    x0, y0, x1, y1 = top_bbox_um(pl["core_outline_um"], sites)
    return {
        "schema": "klt.gen_compose.request/1",
        "pdk": {"variant": "gf180mcuD"},
        "blocks": blocks,
        "placement": {"strategy": "explicit", "order": order, "target_bbox_um": targets},
        "connectivity": [],
        "options": {"cell_name": TOP, "output": str(work / "demo_top.gds"),
                    "boundary": {"bbox_um": {"x0": x0, "y0": y0, "x1": x1, "y1": y1}}},
    }


# Independent of gen-compose: read the written stream back with KLayout and
# check the floorplan the pad table claims (the repo has no klayout Python
# module, so this runs `klayout -b`, as scripts/check_layout_geometry_claims.py does).
VERIFY_SCRIPT = """
import json
import pya
ly = pya.Layout()
ly.read(GDS_PATH)
req = REQUEST
dbu = ly.dbu
top = ly.top_cell()
assert top.name == req["top_cell"], top.name
core = pya.Box(0, 0, round(req["core"][0] / dbu), round(req["core"][1] / dbu))
boxes, names = [], []
for inst in top.each_inst():
    name = inst.cell.name
    if "__" in name and name.split("__")[1] in ("reservations", "pads", "routes", "boundary"):
        continue
    b = inst.bbox()
    assert b.inside(core), ("outside the core", name, str(b))
    for other, ob in zip(names, boxes):
        assert not b.overlaps(ob), ("overlap", name, other)
    boxes.append(b)
    names.append(name)
assert sorted(names) == sorted(req["expected"]), sorted(names)
def um(b):
    return [round(b.left * dbu, 3), round(b.bottom * dbu, 3), round(b.right * dbu, 3), round(b.top * dbu, 3)]
for name, expected in zip(names, boxes):
    assert um(expected) == req["bbox"][name.split("__")[0]], (name, um(expected))
# each placed block carries its declared orientation: mirror_y carries a point
# above the x-axis to one below it (less the instance's own displacement),
# and "none" leaves it above
oriented = {}
for inst in top.each_inst():
    block_id = inst.cell.name.split("__")[0]
    if block_id in req["orientation"]:
        probe = inst.trans * pya.Point(0, 1000) - inst.trans.disp
        mirrored = probe.y < 0
        assert mirrored == (req["orientation"][block_id] == "mirror_y"), (block_id, str(inst.trans))
        oriented[block_id] = req["orientation"][block_id]
# the isolation isolate_digital.py drew: the top cell's own DNWELL and the
# guard ring's Metal1, which must be the deep well grown by 3.5 + 0.3 um
dnwell = pya.Region(top.shapes(ly.layer(12, 0))).merged().bbox()
ring = pya.Region(top.shapes(ly.layer(34, 0))).merged().bbox()
assert dnwell.enlarged(round(3.8 / dbu)) == ring, (um(dnwell), um(ring))
dualgate = pya.Region(top.shapes(ly.layer(55, 0))).merged().bbox()
assert dnwell.enlarged(round(0.6 / dbu)) == dualgate, (um(dnwell), um(dualgate))
tb = top.dbbox()
assert [tb.left, tb.bottom, tb.right, tb.top] == req["top_bbox"], [tb.left, tb.bottom, tb.right, tb.top]
print(json.dumps({"instances": len(names), "top_bbox_um": req["top_bbox"], "orientation": oriented,
                  "isolation": {"deep_well_um": um(dnwell), "guard_ring_um": um(ring)}}))
"""


def verify_composed(gds: Path, table: dict, boxes: dict) -> dict:
    pl = table["placement"]
    masters = table["measured_gds_bbox_wh_um"]
    w, h = pl["core_outline_um"]
    expected, bboxes = [], {}
    for block_id, target_key in PLACED_TARGETS:
        x, y = pl[target_key]
        expected.append(f"{block_id}__{boxes[block_id]['cell_name']}")  # gen-compose names a block <id>__<cell>
        bboxes[block_id] = [x, y, round(x + masters[block_id][0], 3), round(y + masters[block_id][1], 3)]
    req = {
        "top_cell": TOP, "core": [w, h], "expected": expected, "bbox": bboxes,
        "orientation": {block_id: PLACED_ORIENTATION.get(block_id, "none") for block_id, _ in PLACED_TARGETS},
        "top_bbox": top_bbox_um(pl["core_outline_um"], table["demo_pads"]["dedicated"]),
    }
    # klayout -b takes no script arguments: the paths ride inside the script
    script = gds.parent / "verify.py"
    script.write_text(f"GDS_PATH = {str(gds)!r}\nREQUEST = {json.dumps(req)}\n" + VERIFY_SCRIPT)
    return json.loads(run_checked(["klayout", "-b", "-r", str(script)], "klayout -b verify"))


def generate(klt: list[str], work: Path) -> tuple[Path, str]:
    boxes = {label: measure(klt, rel) for label, rel in {**PLACED_GDS, **MODEL_GDS}.items()}
    masters = {label: wh(box) for label, box in boxes.items()}
    table = build_pad_table(masters, klt_version(klt))
    req = compose_request(klt, table, boxes, work)
    req_path = work / "compose_request.json"
    req_path.write_text(json.dumps(req, indent=2) + "\n")
    resp = run_checked(klt + ["gen-compose", str(req_path), "--format", "json"], "klt gen-compose")
    parsed = json.loads(resp)
    if parsed.get("unrouted_nets") or parsed.get("status") not in (None, "ok", "unrouted"):
        sys.exit(f"unexpected compose status: {resp[:400]}")
    gds = Path(parsed["gds_path"])
    strap = table["digital_isolation"]["strap_um"]
    run_checked(["klayout", "-b", "-rd", f"gds_path={gds}", "-rd", f"strap_x={strap[0]}",
                 "-rd", f"return_y={strap[1]}", "-r", str(HERE / "isolate_digital.py")],
                "klayout -b isolate digital return")
    table["verification"] = verify_composed(gds, table, boxes)
    return gds, emit(table)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="byte-compare against the committed files; write nothing")
    parser.add_argument("--klt", default="klt", help="klt launcher (default: klt on PATH)")
    args = parser.parse_args(argv)
    klt = args.klt.split()
    version = klt_version(klt)
    if version != KLT_RELEASE:
        sys.exit(f"recorded stream is klt {KLT_RELEASE}; PATH reports {version}. "
                 "Run under: uv run --no-project --script layout/demo_top/generate_demo_top.py --check")
    with tempfile.TemporaryDirectory() as tmp:
        gds, table = generate(klt, Path(tmp))
        fresh = {"demo_top.gds": gds.read_bytes(), "pad_table.json": table.encode()}
    if args.check:
        for name, content in fresh.items():
            if (HERE / name).read_bytes() != content:
                print(f"demo_top: {name} differs from the committed copy", file=sys.stderr)
                return 1
        print(f"demo_top: demo_top.gds and pad_table.json match (klt {version})")
        return 0
    (HERE / "demo_top.gds").write_bytes(fresh["demo_top.gds"])
    (HERE / "pad_table.json").write_bytes(fresh["pad_table.json"])
    print(f"demo_top: wrote demo_top.gds and pad_table.json (klt {version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
