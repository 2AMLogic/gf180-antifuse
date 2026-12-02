#!/usr/bin/env python3
# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Generate the nine-bit Run 3 demo top: demo_top.gds and its pad table (issue #635).

One core, top cell ``demo_top``, holding what the 3 x 3 SPI demo needs between
its pads:

  * the digital macro ``antifuse_digital_top`` routed at N = 3
    (rtl/pnr/n3/antifuse_digital_top.gds), top left;
  * the program and read legs, ``demo_legs`` (layout/demo_legs, issue #634),
    below the macro, placed as drawn: 143.92 x 68.80 um, the measured block in
    place of the 200 x 50 um allowance PR #599 reserved. The legs reach the
    array's selectors in layout/demo_analog; the chip-level routes between
    this block and the array are not drawn here;
  * the 3 x 3 array with its selectors, ``array_3x3`` (layout/array_3x3, issue
    #633), placed as drawn, on the right.

Below the core, four bare pad sites at the full ring pitch, one per dedicated
pad, drawn at the template's pad footprint like layout/run3_top (Metal5 pad,
pad opening, label) and left unconnected: they are the host's ring positions.
The 14 host-shared pads (six signals, eight power) are the host's own frame
pads and are not drawn.

Writes two committed artifacts beside this script:

  demo_top.gds     the composed top (klt draw + klt gen-compose, placement only)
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
pairs pack into a 54 um column; ``array_3x3`` as drawn is 190.63 x 510.36 um,
so this top places the real macro and the pad table states both cores. The
macro footprints are measured from the committed GDS with ``klt cells``. Area
is geometry; the only PVT-dependent input is the digital route's optimization
corner, and ``corner_basis`` in the pad table says so per number.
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

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "layout/run3_top"))
import generate_run3_top as run3  # noqa: E402  the ratified capacitor / drawn access geometry

N = 3
TOP = "demo_top"
KLT_RELEASE = "0.9.2"  # the stream the committed GDS was composed with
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
    "path": "layout/demo_legs/demo_legs.gds",
    "footprint": "layout/demo_legs/footprint.json",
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
PLACED_GDS = {"digital_n3": "rtl/pnr/n3/antifuse_digital_top.gds", "legs": LEGS["path"], "array_3x3": ARRAY["path"]}
# inputs of PR #599's compact placement model and #639 isolation lower bound only; nothing places these directly
MODEL_GDS = {"level_shifter": "layout/array_addressing/ls_hv06/ls_hv06.gds",
             "pass_gate": "layout/array_addressing/pg_n06/pg_n06.gds",
             "iso_pass_gate": "layout/array_addressing/pg_n10/pg_n10.gds",
             "iso_level_shifter": "layout/array_addressing/ls_hv10/ls_hv10.gds", **CELLS}
ON_DIE_PROGRAM_SUPPLY = {"issue": 637, "removes_dedicated_pad": "VPP"}

# Working contract (#640 @ cf2ff73d, operator ruling 2026-12-02) and pinned supplier candidate (#639)
WORKING_CONTRACT_640 = {
    "pr": 640,
    "commit": "cf2ff73df7f6a928520c9c4dea6c024d7ac77fec",
    "status": "provisional working contract under 2026-12-02 operator ruling (not yet ratified under #638)",
    "vpp_light_load_range_v": [9.50, 9.70],
    "vpp_nominal_v": 9.60,
    "provisional_hard_short_ma": 1.8,
    "pl_driven_45corner_c1_max_ua": 112.7,
}
SUPPLIER_CANDIDATE_173 = {
    "repo": "2AMLogic/gf180-charge-pump",
    "issue": 147,
    "pr": 173,
    "commit": "dfb683c7f5c4a82b87b9f593fb4a76e45887e0fa",
    "netlist_path": "design/charge_pump_hv.spice",
    "netlist_sha256": "c320153119bfa88c7d512f51d904fcfa216375b89018f7c050e0ba03f2cfa6d8",
    "routed_macro_gds": None,
    "first_order_estimate_um2": 419_164,
    "first_order_estimate_status": "non-physical schematic first-order model (94 pump + 26 periphery MIM units + active at 35% util); NOT a routed GDS macro",
    "reported_band_v": [8.0, 9.0],
    "reported_load_ma": 0.25,
    "gds_target_date": "2026-12-16",
}

CORNER_BASIS = {
    "digital_macro_bbox": "Geometry of the committed N = 3 route; that route was optimized at "
                          "ss_125C_1v62 (interconnect corner nom). Timing per corner: "
                          "rtl/characterization/REPORT_N3.md.",
    "array_macro_bbox": "Geometry of the committed array_3x3 stream; PVT-independent.",
    "legs_bbox": "Geometry of the committed demo_legs stream; PVT-independent.",
    "bitcell_selector_bbox": "Geometry of the committed GDS; PVT-independent (PR #599's model inputs).",
    "core_and_pad_area": "Geometry and public template dimensions; PVT-independent.",
    "site_assignment": "Split axes (capacitor geometry) recorded per site below; no averaging across sites.",
}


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
    sites = site_assignment()["sites"]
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


def _charged(core_area: int, dedicated: int) -> dict:
    full = dedicated * RING_PITCH * PAD_DEPTH
    lef = dedicated * PAD_WIDTH * PAD_DEPTH
    return {"core_area_um2": core_area,
            "full_ring_pitch": {"pad_um": [RING_PITCH, PAD_DEPTH], "pad_area_um2": full,
                                "total_um2": core_area + full, "total_mm2": round((core_area + full) / 1e6, 6)},
            "lef_cell_footprint": {"pad_um": [PAD_WIDTH, PAD_DEPTH], "pad_area_um2": lef,
                                   "total_um2": core_area + lef, "total_mm2": round((core_area + lef) / 1e6, 6)}}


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


def supply_integration(pl: dict, masters: dict, dedicated_count: int, shared_count: int) -> dict:
    """Same-leg-topology external-vs-pump area/pad comparison and #636 handoff (#639).

    Every row holds the committed BL-driven leg topology and measured core
    (423 x 521 um = 220,383 um^2) fixed so pad and pump deltas never mix leg
    topologies. F1 retains the bonded VPP site and saves zero pads; pad removal
    is credited only to variants that actually omit the bonded VPP site.
    """
    core_um2 = pl["core_area_um2"]
    full_site = RING_PITCH * PAD_DEPTH
    lef_site = PAD_WIDTH * PAD_DEPTH
    base_full = core_um2 + dedicated_count * full_site
    base_lef = core_um2 + dedicated_count * lef_site

    iso_pg_w, iso_pg_h = cell_box(masters["iso_pass_gate"])
    iso_ls_w, iso_ls_h = cell_box(masters["iso_level_shifter"])
    iso_lb_um2 = iso_pg_w * iso_pg_h + iso_ls_w * iso_ls_h
    pr173_est = SUPPLIER_CANDIDATE_173["first_order_estimate_um2"]

    def row(name: str, *, ded_pads: list[str], probe_pads: list[str], probe_charged: bool,
            extra_bias: int, has_pump: bool, needs_iso: bool, packaged_ext: bool, note: str) -> dict:
        charged_sites = len(ded_pads) + (len(probe_pads) if probe_charged else 0)
        known_full = core_um2 + charged_sites * full_site
        known_lef = core_um2 + charged_sites * lef_site
        iso_add = iso_lb_um2 if needs_iso else 0
        pump_add = pr173_est if has_pump else 0
        est_full = known_full + pump_add + iso_add
        est_lef = known_lef + pump_add + iso_add
        pad_credit_full = base_full - known_full
        pad_credit_lef = base_lef - known_lef
        return {
            "variant": name,
            "leg_topology": "BL-driven, committed 6 V-tier demo_legs + array_3x3 (same across all rows)",
            "dedicated_pads": ded_pads,
            "dedicated_count": len(ded_pads),
            "probe_only_pads": probe_pads,
            "probe_only_count": len(probe_pads),
            "probe_only_charged": probe_charged,
            "host_shared_count": shared_count,
            "extra_bias_pad_count": extra_bias,
            "vpp_pad_removed": "VPP" not in ded_pads and "VPP" not in probe_pads,
            "charged_pad_delta_vs_external_f1": charged_sites - dedicated_count,
            "packaged_external_programming": packaged_ext,
            "includes_pump": has_pump,
            "pump_area_status": "awaiting pinned routed GDS macro (no physical pump area exists yet)" if has_pump else "none (0 um^2)",
            "isolation_needed": needs_iso,
            "isolation_cell_footprint_lower_bound_um2": iso_add,
            "routing_area_status": "unmeasured (awaiting routed pump macro and top routing)" if has_pump else "0 um^2 (placement-only baseline)",
            "full_ring_pitch": {
                "pad_area_um2": charged_sites * full_site,
                "known_physical_total_um2": known_full,
                "known_physical_total_mm2": round(known_full / 1e6, 6),
                "known_physical_delta_vs_external_f1_um2": known_full - base_full,
                "provisional_total_with_pr173_est_and_iso_lb_um2": est_full,
                "provisional_delta_with_pr173_est_and_iso_lb_um2": est_full - base_full,
                "break_even_pump_plus_iso_plus_route_um2": pad_credit_full,
            },
            "lef_cell_footprint": {
                "pad_area_um2": charged_sites * lef_site,
                "known_physical_total_um2": known_lef,
                "known_physical_total_mm2": round(known_lef / 1e6, 6),
                "known_physical_delta_vs_external_f1_um2": known_lef - base_lef,
                "provisional_total_with_pr173_est_and_iso_lb_um2": est_lef,
                "provisional_delta_with_pr173_est_and_iso_lb_um2": est_lef - base_lef,
                "break_even_pump_plus_iso_plus_route_um2": pad_credit_lef,
            },
            "note": note,
        }

    base_ded = [p for p, _, _ in DEDICATED]
    no_vpp = [p for p in base_ded if p != "VPP"]
    configs = [
        row("external_f1", ded_pads=base_ded, probe_pads=[], probe_charged=False, extra_bias=0,
            has_pump=False, needs_iso=False, packaged_ext=True,
            note="Selected #636 handoff configuration for 2026-12-16 GDS: bare bonded VPP pad retained (F1), external source only."),
        row("external_f1_gate_bias", ded_pads=base_ded + ["GATE_BIAS"], probe_pads=[], probe_charged=False, extra_bias=1,
            has_pump=False, needs_iso=False, packaged_ext=True,
            note="External F1 with optional dedicated GATE_BIAS pad if WL compliance bias needs independent control."),
        row("pump_f1_bonded_fallback", ded_pads=base_ded, probe_pads=[], probe_charged=False, extra_bias=0,
            has_pump=True, needs_iso=True, packaged_ext=True,
            note="Working fallback F1 retains the bonded VPP site and saves ZERO pads; strictly increases total area by A_pump + A_iso + A_route."),
        row("pump_f2_probe_only_charged", ded_pads=no_vpp, probe_pads=["VPP"], probe_charged=True, extra_bias=0,
            has_pump=True, needs_iso=True, packaged_ext=False,
            note="F2 probe-only VPP pad charged like a dedicated site (#640 s4.1 default): saves zero area and loses packaged external programming."),
        row("pump_f2_probe_only_free", ded_pads=no_vpp, probe_pads=["VPP"], probe_charged=False, extra_bias=0,
            has_pump=True, needs_iso=True, packaged_ext=False,
            note="F2 probe-only VPP pad if host exempts unbonded sites (unconfirmed): pad credit is 36,400 / 26,250 um^2, still an area increase under PR #173's estimate; loses packaged external programming."),
        row("pump_only_f4", ded_pads=no_vpp, probe_pads=[], probe_charged=False, extra_bias=0,
            has_pump=True, needs_iso=False, packaged_ext=False,
            note="VPP pad actually omitted (F4): only variant credited with removing the dedicated VPP pad (-36,400 / -26,250 um^2). Still an area increase (+382,764 full / +392,914 LEF) under PR #173's non-physical estimate; no external fallback if pump misses voltage."),
        row("pump_only_f4_gate_bias", ded_pads=no_vpp + ["GATE_BIAS"], probe_pads=[], probe_charged=False, extra_bias=1,
            has_pump=True, needs_iso=False, packaged_ext=False,
            note="Pump-only (VPP omitted) plus dedicated GATE_BIAS pad: net pad count unchanged (4), total area increases by A_pump + A_route."),
    ]
    return {
        "issue": 639,
        "selected_for_636": {
            "configuration": "external_f1",
            "gds_target_date": "2026-12-16",
            "demo_top_gds": "layout/demo_top/demo_top.gds",
            "dedicated_pads": base_ded,
            "host_shared_count": shared_count,
            "used_physical_pads": dedicated_count + shared_count,
            "packaged_external_programming": True,
            "probe_programming": True,
            "rationale": (
                "No pinned routed GDS macro exists yet for the supplier's HV pump (2AMLogic/gf180-charge-pump#147, "
                "PR #173 @ dfb683c7 is a schematic netlist delivering 8.0-9.0 V at 0.25 mA with a forward body-junction "
                "exceedance, 14.5-37.6 mA backfeed at 10 V with EN=0, and a 0.419 mm^2 first-order area estimate). Hand off "
                "the external-source F1 configuration to #636 so DRC/LVS/precheck stay on the 2026-12-16 GDS schedule."
            ),
            "outstanding_pump_measurements": [
                "Pinned routed HV pump GDS macro (DRC/LVS clean) and physical macro area before any physical pump-area delta can be claimed.",
                "Upstream pump revision meeting the working contract 9.50-9.70 V light-load band, forward body-junction compliance, and <= 50 uA backfeed at 10 V with EN=0 (or on-die 10 V isolation switch layout).",
                "Re-run switched-load ripple/droop/recovery once #638 ratifies the post-breakdown load current (1.8 mA provisional hard-short bound vs 112.7 uA 45-corner PL-driven C1 evidence).",
                "Re-synthesize/re-P&R the N=3 digital macro (rtl/pnr/n3) if on-die pump_en/pump_ready ports (#639 RTL) are adopted in silicon instead of external-source mode.",
            ],
            "electrical_limits_on_programming": [
                "Committed demo_analog/demo_legs uses 6 V-tier switch (pfet_06v0) and shifter (pfet_06v0/nfet_06v0): non-overlap with the 9.50-9.70 V working contract (gap >= 3.50 V; simulated 6 V leg peaks up to 10.65 V at 9.60 V external VPP and 10.23 V even with the 8.3-8.8 V candidate pump). A 10 V-tier leg redesign (out of scope for #639) is required before claiming device-compliant programming above 6.0 V.",
                "Under 6 V-safe selector bias (VDDH_I = VDD), the pg_n06 column pass gate threshold-drops the bit line below 3 V so C1 cannot break down even at VPP = 9.60 V; riding VDDH_I = VDD + VPP reaches the cell but over-stresses the 6 V row/column access and selector gates.",
                "Ballast resistor ppolyf_u_2k_6p0 voltage rating above 6.0 V remains OPEN (OI-5).",
                "External F1 bare VPP pad has no on-die ESD clamp and inherits spec/hv-pad-protection-decision.md and spec/run3-bench-fixture-requirements.md (series resistor, compliance-limited source, HV-rated package/probe setup).",
            ],
        },
        "working_contract": WORKING_CONTRACT_640,
        "supplier_candidate": SUPPLIER_CANDIDATE_173,
        "isolation_lower_bound": {
            "cells": ["layout/array_addressing/pg_n10/pg_n10.gds", "layout/array_addressing/ls_hv10/ls_hv10.gds"],
            "pg_n10_ceil_um": [iso_pg_w, iso_pg_h],
            "ls_hv10_ceil_um": [iso_ls_w, iso_ls_h],
            "unrouted_cell_area_um2": iso_lb_um2,
            "note": "Unrouted cell-footprint lower bound only; needed when pump output shares VPP with F1/F2 external fallback because PR #173 draws 14.5-37.6 mA at 10 V with EN=0.",
        },
        "physical_comparison_status": "awaiting_routed_pump_macro",
        "configurations": configs,
    }


def build_pad_table(masters: dict, klt_ver: str) -> dict:
    assignment = site_assignment()
    pl = placement(masters)
    dedicated = pad_sites()
    shared = len(HOST_SIGNALS) + HOST_POWER_PADS
    return {
        "schema": "demo-top-pad-table/1",
        "top_cell": TOP,
        "digital_macro": {"n": N, "path": PLACED_GDS["digital_n3"], "bbox_wh_um": masters["digital_n3"]},
        "array_macro": {**ARRAY, "bbox_wh_um": masters["array_3x3"],
                        "note": "placed as drawn, selectors in six 80 um strips; its README's outline "
                                "is what this top must place"},
        "source": PR599,
        "measured_gds_bbox_wh_um": masters,
        "matrix_pitch_um": list(MATRIX_PITCH),
        "legs": {**LEGS, "bbox_wh_um": masters["legs"],
                 "rect_um": [*pl["legs_bbox_target_um"], round(pl["legs_bbox_target_um"][0] + masters["legs"][0], 3),
                             round(pl["legs_bbox_target_um"][1] + masters["legs"][1], 3)],
                 "status": "placed as drawn; routed to the array's selectors in layout/demo_analog (#634); "
                           "the chip-level routes between this block and array_3x3 are not drawn here (#636)"},
        "core": {k: pl[k] for k in ("core_outline_um", "core_area_um2", "left_column_height_um",
                                    "right_column_height_um")},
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
            "No routing: the pads, the digital macro and the array are placed, not connected.",
            "No routing between the legs and the array at this level: the legs are placed as drawn; "
            "their routed assembly with the array is layout/demo_analog.",
            "No pad cell, clamp or ESD structure: the dedicated sites are bare pads at the template footprint.",
            "No chip-level DRC or LVS of this top (follow-up issue).",
            "Programming yield, read margin and the electrical behavior of anything placed here.",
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


# --- GDS composition -----------------------------------------------------------
def draw_block(klt: list[str], work: Path, block_id: str, shapes: list, labels: list) -> tuple[dict, tuple]:
    gds = work / f"{block_id}.gds"
    req = {"shapes": shapes, "labels": labels}
    resp = json.loads(run_checked(klt + ["draw", "--params", json.dumps(req), "--cell-name", block_id,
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
    blocks, order, targets = [], [], {}

    def add(block_id, block, target):
        blocks.append({"id": block_id, **block})
        order.append(block_id)
        targets[block_id] = {"x": float(target[0]), "y": float(target[1])}

    for block_id, shapes, labels in (("reservations", outline_shapes, []), ("pads", pad_shapes, pad_labels)):
        block, anchor = draw_block(klt, work, block_id, shapes, labels)
        add(block_id, block, anchor)
    add("digital_n3", {"cell": {"gds_path": str(ROOT / PLACED_GDS["digital_n3"]),
                                "cell_name": boxes["digital_n3"]["cell_name"], "ports": []}},
        pl["digital_macro_bbox_target_um"])
    add("array_3x3", {"cell": {"gds_path": str(ROOT / PLACED_GDS["array_3x3"]),
                               "cell_name": boxes["array_3x3"]["cell_name"], "ports": []}},
        pl["array_macro_bbox_target_um"])
    add("legs", {"cell": {"gds_path": str(ROOT / PLACED_GDS["legs"]),
                          "cell_name": boxes["legs"]["cell_name"], "ports": []}},
        pl["legs_bbox_target_um"])
    return {
        "schema": "klt.gen_compose.request/1",
        "pdk": {"variant": "gf180mcuD"},
        "blocks": blocks,
        "placement": {"strategy": "explicit", "order": order, "target_bbox_um": targets},
        "connectivity": [],
        "options": {"cell_name": TOP, "output": str(work / "demo_top.gds"),
                    "boundary": {"bbox_um": {"x0": min(s["site_rect_um"][0] for s in sites),
                                             "y0": min(s["site_rect_um"][1] for s in sites),
                                             "x1": max(w, max(s["site_rect_um"][2] for s in sites)),
                                             "y1": h}}},
    }


def emit(table: dict) -> str:
    return json.dumps(table, indent=2, sort_keys=True) + "\n"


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
    if "__" in name and name.split("__")[1] in ("reservations", "pads"):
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
tb = top.dbbox()
assert [tb.left, tb.bottom, tb.right, tb.top] == req["top_bbox"], [tb.left, tb.bottom, tb.right, tb.top]
print(json.dumps({"instances": len(names), "top_bbox_um": req["top_bbox"]}))
"""


def verify_composed(gds: Path, table: dict, boxes: dict) -> dict:
    pl = table["placement"]
    masters = table["measured_gds_bbox_wh_um"]
    w, h = pl["core_outline_um"]
    expected, bboxes = [], {}
    for key, label in (("digital_macro_bbox_target_um", "digital_n3"), ("array_macro_bbox_target_um", "array_3x3"),
                       ("legs_bbox_target_um", "legs")):
        x, y = pl[key]
        expected.append(f"{label}__{boxes[label]['cell_name']}")  # gen-compose names a block <id>__<cell>
        bboxes[label] = [x, y, round(x + masters[label][0], 3), round(y + masters[label][1], 3)]
    reserved = table["demo_pads"]["dedicated"]
    req = {
        "top_cell": TOP, "core": [w, h], "expected": expected, "bbox": bboxes,
        "top_bbox": [min(s["site_rect_um"][0] for s in reserved), min(s["site_rect_um"][1] for s in reserved),
                     max(w, max(s["site_rect_um"][2] for s in reserved)), h],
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
