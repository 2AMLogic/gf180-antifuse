"""External-vs-pump program-supply integration and the #636 handoff (#639).

Same-leg-topology area and pad comparison of the external VPP source and the
supplier's on-die pump candidate, on the measured core. Pure model -- nothing
here runs a tool or writes a file. Imports ``demo_floorplan`` one-way for the
pad-charging conventions, the dedicated pad table and the macro rounding;
``generate_demo_top.py`` composes and is the documented entry point.
"""
from __future__ import annotations

from demo_floorplan import DEDICATED, PAD_CONVENTIONS, cell_box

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


def supply_integration(pl: dict, masters: dict, dedicated_count: int, shared_count: int) -> dict:
    """Same-leg-topology external-vs-pump area/pad comparison and #636 handoff (#639).

    Every row holds the committed BL-driven leg topology and measured core
    (423 x 521 um = 220,383 um^2) fixed so pad and pump deltas never mix leg
    topologies. F1 retains the bonded VPP site and saves zero pads; pad removal
    is credited only to variants that actually omit the bonded VPP site.
    """
    core_um2 = pl["core_area_um2"]
    base = {name: core_um2 + dedicated_count * width * depth for name, width, depth in PAD_CONVENTIONS}

    iso_pg_w, iso_pg_h = cell_box(masters["iso_pass_gate"])
    iso_ls_w, iso_ls_h = cell_box(masters["iso_level_shifter"])
    iso_lb_um2 = iso_pg_w * iso_pg_h + iso_ls_w * iso_ls_h
    pr173_est = SUPPLIER_CANDIDATE_173["first_order_estimate_um2"]

    def per_convention(charged_sites: int, pump_add: int, iso_add: int) -> dict:
        """The area block of one row under each pad-charging convention."""
        block = {}
        for name, width, depth in PAD_CONVENTIONS:
            known = core_um2 + charged_sites * width * depth
            est = known + pump_add + iso_add
            block[name] = {
                "pad_area_um2": charged_sites * width * depth,
                "known_physical_total_um2": known,
                "known_physical_total_mm2": round(known / 1e6, 6),
                "known_physical_delta_vs_external_f1_um2": known - base[name],
                "provisional_total_with_pr173_est_and_iso_lb_um2": est,
                "provisional_delta_with_pr173_est_and_iso_lb_um2": est - base[name],
                "break_even_pump_plus_iso_plus_route_um2": base[name] - known,
            }
        return block

    def row(name: str, *, ded_pads: list[str], probe_pads: list[str], probe_charged: bool,
            extra_bias: int, has_pump: bool, needs_iso: bool, packaged_ext: bool, note: str) -> dict:
        charged_sites = len(ded_pads) + (len(probe_pads) if probe_charged else 0)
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
            "isolation_cell_footprint_lower_bound_um2": iso_lb_um2 if needs_iso else 0,
            "routing_area_status": "unmeasured (awaiting routed pump macro and top routing)" if has_pump else "0 um^2 (placement-only baseline)",
            **per_convention(charged_sites, pr173_est if has_pump else 0, iso_lb_um2 if needs_iso else 0),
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
                "Committed demo_analog/demo_legs uses 6 V-tier switch (pfet_06v0) and shifter (pfet_06v0/nfet_06v0): non-overlap with the 9.50-9.70 V working contract (gap >= 3.50 V; simulated 6 V leg peaks up to 10.65 V at 9.60 V external VPP and 10.22 V even with the 8.3-8.8 V candidate pump). A 10 V-tier leg redesign (out of scope for #639) is required before claiming device-compliant programming above 6.0 V.",
                "At external VPP = 9.60 V with VDDH_I = VDD, the selected pg_n06 passes less than 3 V to the bit line and C1 remains intact. "
                "At 2.15 µs in high_cold, the common drain BLG_I measures 9.60 V relative to VSS, above the 6 V drain-to-body limit on all three column selectors. "
                "Using nominal gate levels gives an estimated drain-to-gate voltage of 5.97 V on selected X$71 (gate at 3.63 V) and 9.60 V on unselected X$68 and X$74 (gates at 0 V). "
                "Riding VDDH_I = VDD + VPP reaches the cell and overstresses the 6 V row/column access and selector gates.",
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
