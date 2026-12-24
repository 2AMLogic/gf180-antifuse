"""Floorplan, placement, pad sites and area model of the nine-bit demo top (issue #635).

The record of ``demo_top``'s geometry: PR #599's cited proposal, the host
and dedicated pad tables, the placement of the digital macro over the legs
and of ``array_3x3`` as drawn, the reserved ring positions and the core and
pad area under both pad-charging conventions. Pure geometry -- nothing here
runs a tool or writes a file; ``generate_demo_top.py`` composes it and is the
documented entry point (CLI, ``--check`` contract; README.md has the prose).
Stdlib only, besides ``layout/run3_top/generate_run3_top.py`` for the
ratified capacitor / drawn access geometry; ``demo_supply.py`` imports this
module one-way.
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "layout/run3_top"))
import generate_run3_top as run3  # noqa: E402  the ratified capacitor / drawn access geometry

N = 3
TOP = "demo_top"
BUDGET_UM2 = 250_000

# --- PR #599's proposal, cited from its branch --------------------------------
PR599 = {
    "pr": 599,
    "branch": "feature/issue-595",
    "commit": "5a79b9e77ddc91c6b57421dd0953a81877014070",
    "on_main": False,
    "status": "open under a champion ratification hold when this generator was written; cited, not ratified",
}
ARRAY = {
    "path": "layout/array_3x3/array_3x3.gds",
    "outline": "layout/array_3x3/outline.json",
    "source": "issue #633, PR #641: rows 0-2 x columns 0-2 of Region I with their six selector pairs, "
              "LVS-matched and physically probed on its own",
    "pins": ["RSEL_0", "RSEL_1", "RSEL_2", "CSEL_0", "CSEL_1", "CSEL_2", "BLG_I", "PLG_I", "VDDH_I", "VDDL", "VSS"],
}
HOST_SIGNALS = [
    # pad, direction, what the host must provide
    ("SCLK", "input", "SPI mode 0 clock, f_clk >= 8 x f_SCLK; changes MOSI on its falling edge"),
    ("CS_N", "input", "SPI frame select; >= 4 clk cycles of setup and hold around the frame"),
    ("MOSI", "input", "SPI data in, MSB first, stable around the SCLK rising edge"),
    ("MISO", "bidir", "SPI data out; tri-stated by the macro's miso_oe, so the host pad must honor it"),
    ("clk", "input", "free-running sequencer clock, 50 ns period at the characterized corner"),
    ("rst_n", "input", "active-low asynchronous reset; low for at least one clk edge"),
]
HOST_POWER_PADS = 8  # the standard quarter-slot frame's 4 DVDD + 4 DVSS
DEDICATED = [
    # pad, direction, purpose
    ("VPP", "bidir", "Program supply from the bench for the program leg's high-side switch; a bare, "
                     "isolated bond site. Clamp bypass and electrical rating are open (#210 record)."),
    ("VDDH_I", "bidir", "Region I level-shifters' high-side rail (supply inventory row 6): sets the row and "
                        "column select drive in the committed band."),
    ("VCLAMP", "bidir", "Read-leg clamp bias."),
    ("IREF", "bidir", "Read-leg reference current."),
]
RING_PITCH = 104  # larger edge pitch of the quarter-slot CoB mask (um)
PAD_WIDTH, PAD_DEPTH = 75, 350  # asig_5p0 5LM LEF cell footprint (um)
# The measured legs block in place of the allowance PR #599 reserved for it.
LEGS = {
    "path": "layout/demo_legs/nine_port/demo_legs.gds",
    "footprint": "layout/demo_legs/nine_port/footprint.json",
    "source": "issue #634, PR #650: both legs with their interlocks and join, LVS-matched on their own; "
              "routed to the array's selectors in layout/demo_analog (#634)",
    "pins": ["PROG_EN", "READ_EN", "VDD", "VSS", "BLG_I", "VPP", "VCLAMP", "IREF", "RDATA"],
}
# PR #599's unrouted allowance for both legs: an input of its placement model only.
PR599_LEG_WIDTH, PR599_LEG_HEIGHT = 200, 50
GAP, CHANNEL = 5, 10  # spacing within / between groups (um)
PAD_CHANNEL = 10  # between the core and the reserved ring positions
PAD_SIDE_UM, PAD_OPEN_UM = 80.0, 60.0  # the #210 record's bare pad, as layout/run3_top
MATRIX_PITCH = (12, 9)  # Region I routed bit pitch (layout/array_core/regions.py: I.pitch)
SITE_RULE = "checkerboard: (row + col) % 2 == 0 -> Gmin, odd -> G2x; access width held at Amin"
CELLS = {"Gmin": "layout/cell_candidate1/cell_candidate1.gds",
         "G2x": "layout/cell_candidate1_Amin_G2x/cell_candidate1_Amin_G2x.gds"}
PLACED_GDS = {"digital_n3": "rtl/pnr/n3/a2/antifuse_digital_top.gds", "legs": LEGS["path"], "array_3x3": ARRAY["path"]}
# The post-A2 N = 3 route brings its 24 Metal2 signal pins out on its south edge.
# The top-level routes leave the macro north, into the empty corridor above it, so
# the macro is placed mirror_y (gen-compose ``blocks[].orientation``) and every
# signal pin sits on the macro's north edge. A block named here is mirrored about
# its own origin before its target places it; the others are placed as drawn.
PLACED_ORIENTATION = {"digital_n3": "mirror_y"}
# The column in which the digital well's guard ring rises through Metal1-Metal5
# to the analog return's Metal5 run in the leg channel (isolate_digital.py);
# it must stand clear of the macro's own metal at the ring's south edge.
ISOLATION_STRAP_X_UM = 105
PLACED_TARGETS = (("digital_n3", "digital_macro_bbox_target_um"), ("array_3x3", "array_macro_bbox_target_um"),
                  ("legs", "legs_bbox_target_um"))
# inputs of PR #599's compact placement model and #639 isolation lower bound only; nothing places these directly
MODEL_GDS = {"level_shifter": "layout/array_addressing/ls_hv06/ls_hv06.gds",
             "pass_gate": "layout/array_addressing/pg_n06/pg_n06.gds",
             "iso_pass_gate": "layout/array_addressing/pg_n10/pg_n10.gds",
             "iso_level_shifter": "layout/array_addressing/ls_hv10/ls_hv10.gds", **CELLS}
ON_DIE_PROGRAM_SUPPLY = {"issue": 637, "removes_dedicated_pad": "VPP"}
# PR #599's two pad-charging conventions (name, pad width, pad depth) in um: the area model and demo_supply.py both walk it
PAD_CONVENTIONS = (("full_ring_pitch", RING_PITCH, PAD_DEPTH), ("lef_cell_footprint", PAD_WIDTH, PAD_DEPTH))

# The host boundary of demo_top (issue #723): the sixteen pins of the generated
# reference's ``demo_top`` subcircuit, in its order, each naming the block pin
# or dedicated pad whose metal carries it. The generator labels each pin in
# the composed boundary block for full and mixed-level extraction, and
# ``generate_reference.py`` writes the same names as the subcircuit's pins.
# Digital ``VDD``/``VSS`` stay the declaration PR #484 ruled (the DEF binds the
# library well pins to them); the legs' ``VDD`` and the analog return are the
# separate ``LEG_VDD`` and ``VSS_ANALOG`` the supply inventory leaves open
# (OI-2, OI-6, OI-8), so the labels distinguish what the blocks' own ``VDD``
# and ``VSS`` pin texts cannot.
BOUNDARY = (
    ("SCLK", "digital_n3", "sclk"),
    ("CS_N", "digital_n3", "cs_n"),
    ("MOSI", "digital_n3", "mosi"),
    ("MISO", "digital_n3", "miso"),
    ("MISO_OE", "digital_n3", "miso_oe"),
    ("CLK", "digital_n3", "clk"),
    ("RST_N", "digital_n3", "rst_n"),
    ("VDD", "digital_n3", "VDD"),
    ("VSS", "digital_n3", "VSS"),
    ("VPP", "pads", "VPP"),
    ("VDDH_I", "pads", "VDDH_I"),
    ("VCLAMP", "pads", "VCLAMP"),
    ("IREF", "pads", "IREF"),
    ("LEG_VDD", "legs", "VDD"),
    ("VDDL", "array_3x3", "VDDL"),
    ("VSS_ANALOG", "legs", "VSS"),
)
BOUNDARY_CELL = "boundary__boundary"  # gen-compose names the label block <id>__<cell>

CORNER_BASIS = {
    "digital_macro_bbox": "Geometry of the committed post-A2 N = 3 route (rtl/pnr/n3/a2), placed mirror_y; "
                          "PVT-independent. That route has no SPEF-annotated STA: its worst corner, "
                          "ss_125C_1v62 (interconnect corner nom), is OpenROAD's in-flow estimate of "
                          "+4.925 ns setup under the request's 6.0 ns margin. That estimator is biased "
                          "optimistic: on the post-A2 N = 32 route, at the same corner and flow, it reads "
                          "-0.131 ns where SPEF-annotated STA reads -1.798 ns, 1.667 ns more (rtl/README.md). "
                          "That is one measurement on another build, not a correction or a bound for this "
                          "route. rtl/characterization/REPORT_N3.md times the pre-A2 route only.",
    "array_macro_bbox": "Geometry of the committed array_3x3 stream; PVT-independent.",
    "legs_bbox": "Geometry of the committed demo_legs stream; PVT-independent.",
    "bitcell_selector_bbox": "Geometry of the committed GDS; PVT-independent (PR #599's model inputs).",
    "core_and_pad_area": "Geometry and public template dimensions; PVT-independent.",
    "site_assignment": "Split axes (capacitor geometry) recorded per site below; no averaging across sites.",
}


def cell_box(size: tuple[float, float]) -> tuple[int, int]:
    """Round each macro dimension up to whole um (PR #599's convention)."""
    return math.ceil(size[0]), math.ceil(size[1])


def site_assignment():
    """The nine sites, each with its own split-axis levels (no averaging)."""
    cand, caps = "C1", run3.CAP_RATIFIED["C1"][1]
    acc_dev, acc_l, acc_w, _ = run3.ACCESS_DRAWN[cand]["Amin"]
    sites = []
    for row in range(N):
        for col in range(N):
            level = "Gmin" if (row + col) % 2 == 0 else "G2x"
            cap_w, cap_l = caps[level]
            sites.append({
                "row": row, "col": col, "capacitor": level,
                "cell_um": [80 + MATRIX_PITCH[0] * col, 20 + MATRIX_PITCH[1] * row],  # in array_3x3
                "candidate": cand, "access": "Amin",
                "capacitor_device": run3.CAP_RATIFIED[cand][0], "capacitor_w_l_um": [cap_w, cap_l],
                "access_device": acc_dev, "access_l_w_um": [acc_l, acc_w],
            })
    counts = {level: {"total": sum(s["capacitor"] == level for s in sites), "intact_controls_min": 1,
                      "programmable_max": sum(s["capacitor"] == level for s in sites) - 1}
              for level in CELLS}
    return {"rule": SITE_RULE, "counts": counts, "sites": sites}


def placement(masters: dict) -> dict:
    """Digital macro over the legs on the left; array_3x3 as drawn on the right."""
    digital_w, digital_h = cell_box(masters["digital_n3"])
    leg_w, leg_h = cell_box(masters["legs"])
    array_w, array_h = cell_box(masters["array_3x3"])
    left_w = max(digital_w, leg_w)
    left_h = digital_h + CHANNEL + leg_h
    right_w, right_h = array_w, array_h
    width = 2 * GAP + left_w + CHANNEL + right_w
    height = 2 * GAP + max(left_h, right_h)
    leg_x = GAP + (left_w - leg_w) // 2
    return {
        "core_outline_um": [width, height],
        "core_area_um2": width * height,
        "left_column_height_um": left_h,
        "right_column_height_um": right_h,
        "digital_macro_bbox_target_um": [GAP, GAP + leg_h + CHANNEL],
        "legs_bbox_target_um": [leg_x, GAP],
        "array_macro_bbox_target_um": [2 * GAP + left_w + CHANNEL, GAP],
    }


def pr599_model(masters: dict) -> dict:
    """PR #599's placement: selectors stacked at their cell footprints over the matrix.

    Not what array_3x3 draws; kept so the pad table can state the assumption it
    made next to the measured macro (same arithmetic as scripts/size_demo_variant.py
    on the PR's branch)."""
    digital_w, digital_h = cell_box(masters["digital_n3"])
    ls_w, ls_h = cell_box(masters["level_shifter"])
    pg_w, pg_h = cell_box(masters["pass_gate"])
    site_w, site_h = [max(pitch, *(math.ceil(masters[level][axis]) for level in CELLS))
                      for axis, pitch in enumerate(MATRIX_PITCH)]
    left_w = max(digital_w, PR599_LEG_WIDTH)
    left_h = digital_h + CHANNEL + PR599_LEG_HEIGHT
    right_w = max(ls_w + GAP + pg_w, N * site_w + GAP)
    right_h = 2 * N * (max(ls_h, pg_h) + GAP) + N * site_h + GAP
    width = 2 * GAP + left_w + CHANNEL + right_w
    height = 2 * GAP + max(left_h, right_h)
    return {"core_outline_um": [width, height], "core_area_um2": width * height,
            "right_column_um": [right_w, right_h]}


def pad_sites() -> list[dict]:
    """One full ring position per dedicated pad, in a row below the core."""
    top = -PAD_CHANNEL
    return [{"pad": pad, "direction": direction, "purpose": purpose,
             "site_rect_um": [i * RING_PITCH, top - PAD_DEPTH, (i + 1) * RING_PITCH, top],
             "pad_centre_um": [i * RING_PITCH + RING_PITCH / 2, top - PAD_DEPTH / 2]}
            for i, (pad, direction, purpose) in enumerate(DEDICATED)]


def top_bbox_um(core_outline: list, sites: list[dict]) -> list:
    """The top cell's extent [x0, y0, x1, y1]: the core over the reserved pad strip."""
    w, h = core_outline
    return [min(s["site_rect_um"][0] for s in sites), min(s["site_rect_um"][1] for s in sites),
            max(w, max(s["site_rect_um"][2] for s in sites)), h]


def _charged(core_area: int, dedicated: int) -> dict:
    """The core's area with its dedicated sites charged under each pad-charging convention."""
    charged = {"core_area_um2": core_area}
    for name, width, depth in PAD_CONVENTIONS:
        pads = dedicated * width * depth
        charged[name] = {"pad_um": [width, depth], "pad_area_um2": pads,
                         "total_um2": core_area + pads, "total_mm2": round((core_area + pads) / 1e6, 6)}
    return charged


def area(pl: dict, model: dict, dedicated: int) -> dict:
    measured = _charged(pl["core_area_um2"], dedicated)
    assumed = _charged(model["core_area_um2"], dedicated)
    return {
        "budget_um2": BUDGET_UM2,
        "measured_with_array_3x3": {
            **measured, "core_outline_um": pl["core_outline_um"],
            "within_budget": {k: v["total_um2"] <= BUDGET_UM2 for k, v in measured.items() if isinstance(v, dict)},
        },
        "pr599_model_with_n3_macro": {
            **assumed, "core_outline_um": model["core_outline_um"],
            "note": "PR #599's placement model with the N = 3 digital macro: the six selector pairs "
                    "assumed to pack into a {} x {} um column. array_3x3 as drawn is not that shape, so "
                    "this core cannot be built from the committed macro.".format(*model["right_column_um"]),
        },
        "pr599_with_n32_macro": {
            **PR599,
            "digital_bbox_wh_um": [233.095, 233.095],
            "core_outline_um": [308, 304], "core_area_um2": 93_632,
            "full_ring_pitch_mm2": 0.239232, "lef_cell_footprint_mm2": 0.198632,
            "note": "PR #599 budgeted the N = 32 macro (234 um) at every N and a compact selector stack; "
                    "neither assumption survives the committed N = 3 route and array_3x3.",
        },
    }


def emit(table: dict) -> str:
    return json.dumps(table, indent=2, sort_keys=True) + "\n"
