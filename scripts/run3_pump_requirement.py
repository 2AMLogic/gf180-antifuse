#!/usr/bin/env python3
"""Print the Run 3 demo on-die program-supply requirement (issue #638).

Stdlib only. Every input is embedded below with its provenance so a clean
checkout reproduces every number quoted in spec/run3-pump-requirement.md
without fetching the open #599 branch. ``--check`` re-verifies the #599
baseline totals from the embedded inputs; ``--json`` / ``--markdown`` print
the derived tables. The two spec files are checked against this script by
tests/test_run3_pump_requirement.py.
"""
from __future__ import annotations

import argparse
import json
import math
import sys

# ---------------------------------------------------------------------------
# Pinned demo inputs: #599 commit 5a79b9e77ddc91c6b57421dd0953a81877014070,
# spec/run3-demo-variant.md (line numbers at that commit) and
# scripts/size_demo_variant.py at the same commit.
# ---------------------------------------------------------------------------
DEMO_REVISION = "5a79b9e77ddc91c6b57421dd0953a81877014070"
T_CLK = 50e-9                 # s, 20 MHz clock (run3-demo-variant.md:82)
PULSE_MIN = 1                 # clk cycles, PULSE_WIDTH legal minimum (:86-87)
PULSE_MAX = 255               # clk cycles, PULSE_WIDTH legal maximum (:86-87)
READ_SETTLE_CYCLES = 8        # clk, READ_SETTLE (:88-89)
ARM_TIMEOUT_CYCLES = 4096     # clk, ARM_TIMEOUT (spi-register-implementation-decision.md:51)
SPI_FRAME_CYCLES_FAST = 128   # clk per 16-edge frame at f_SCLK = f_clk/8 (same record:58)
AREA_BUDGET_UM2 = 250_000     # 0.25 mm^2 (:17)
CORE_BL_UM2 = 93_632          # 308 x 304 um BL-driven core (:17)
CORE_PL_UM2 = 110_352         # 363 x 304 um PL-driven 10 V-tier core (:171)
RING_PITCH_UM = 104           # full ring pitch per site (:21)
PAD_DEPTH_UM = 350            # LEF cell depth (:21)
LEF_WIDTH_UM = 75             # LEF cell width (:28)
SITE_FULL_UM2 = RING_PITCH_UM * PAD_DEPTH_UM   # 36,400 (:22)
SITE_LEF_UM2 = LEF_WIDTH_UM * PAD_DEPTH_UM     # 26,250 (:28)
HOST_SIGNALS = 6              # SCLK, CS_N, MOSI, MISO, clk, rst_n (:211)
HOST_POWER = 8                # 4 DVDD + 4 DVSS (:212)
DEDICATED_4PAD = ("VPP", "VDDH_I", "VCLAMP", "IREF")   # (:213-214)
DEDICATED_5PAD = DEDICATED_4PAD + ("GATE_BIAS",)       # (:157, :213)
PL_DRIVER_UM = (62, 27)       # ls_hv10 footprint, ceil of 61.72 x 26.07 (:167)
PL_INHIBIT_UM = (9, 24)       # pg_n10 footprint, ceil of 8.75 x 23.18 (:168)
LEG_RESERVE_UM = (200, 50)    # unrouted leg allowance (size_demo_variant.py LEG_WIDTH/HEIGHT)

READ_SETTLE_S = READ_SETTLE_CYCLES * T_CLK
ARM_TIMEOUT_S = ARM_TIMEOUT_CYCLES * T_CLK
SPI_FRAME_S = SPI_FRAME_CYCLES_FAST * T_CLK

# ---------------------------------------------------------------------------
# Program-leg inputs: spec/leg-design-record.md sections 1-3 (main).
# ---------------------------------------------------------------------------
LEG_TIER_V = 6.0              # pfet_06v0 / nfet_06v0 rating (cell-candidates.md)
BALLAST_OHM = {"ff_125C": 5476, "typ_27C": 7838, "ss_-40C": 10610}   # section 2, rb 2 x 7.5 um
BALLAST_RB_L_UM = 7.5
LEG_EXAMPLE_VPP_V = 6.0       # section 2 sizing example
LEG_EXAMPLE_VCOMP_V = 1.0
LEG_EXAMPLE_ITARGET_A = 1e-3

# ---------------------------------------------------------------------------
# Breakdown model inputs: design/breakdown/breakdown_params.spice (main).
# Every one is labelled `assumed` or `literature` there; none is measured.
# ---------------------------------------------------------------------------
TOX = {"c1": 8.0e-9, "c2": 15.2e-9, "c3": 7.9e-9}   # c1/c2/c3_bd_tox
BD_TREF = 1.0e-6              # bd_tref
BD_GAM = 6.9e-8               # bd_gam, m/V
BD_BETA = 1.5                 # bd_beta
BD_TCOMP = 1.0e-8             # bd_tcomp, s
BD_RF_MED = 1.0e4             # bd_rf_med, ohm
BD_RF_SIG = 0.7               # bd_rf_sig, ln-units
# Sourced BVox sensitivity points read as V_bd(1 us): docs/breakdown-vbd-sources.md S1.
VBD_FLOOR_1US = {"c1": 7.0, "c2": 12.0, "c3": 7.0}
VBD_TYP_1US = {"c1": 9.0, "c2": 16.0, "c3": 8.8}

# ---------------------------------------------------------------------------
# Device and place-holder inputs.
# ---------------------------------------------------------------------------
CAP_CVAR = (0.002003, 0.00198, 6.25, -3.9375)   # cap_nmos_03v3, sm141064.ngspice (moscap lib)
CAP_CORNER_FF = 1.1
CELL_CAP_UM = {"Gmin": (1.0, 0.28), "G2x": (2.0, 0.28)}   # run3-demo-variant.md:53-54
C_NET_PLACEHOLDER_F = 100e-15  # sim/program-bias-scheme C_PL_SHUNT (numerical place-holder)
EDGE_NS = 100                  # bench pulse edge (record 20261015-100043-ff07fee)
MIM_20V_FF_PER_UM2 = 1.0       # cap_mim_1f0fF, usable <= 20 V (sm141064.ngspice:90)
MIM_6V_FF_PER_UM2 = 2.0        # cap_mim_2f0fF, usable <= 6 V (sm141064.ngspice:91)
PL_TIER_V = 10.0               # nfet_10v0_asym / pfet_10v0_asym rating (cell-candidates.md)

# Derived requirement points.
V_TARGET_V = 9.4               # ceil(V_bd,typ at 50 ns = 9.347 V) to 0.1 V
HOLD_DROOP_V = 0.5             # place-holder: droop if a reservoir carried the whole pulse
RIPPLE_V = 0.1                 # place-holder: tight (pre-breakdown, leakage-only) regulation
POST_DROOP_V = 1.0             # place-holder: loose (post-breakdown) regulation, 10.6 % of target
I_LEAK_PLACEHOLDER_A = 10e-6   # place-holder: intact-cell / off-state DC load

SUPPLIER_BEGIN = "<!-- loom:supplier-block-begin -->"
SUPPLIER_END = "<!-- loom:supplier-block-end -->"


# ---------------------------------------------------------------------------
# Pulse timing
# ---------------------------------------------------------------------------
def pulse_width_s(cycles: int) -> float:
    return cycles * T_CLK


# ---------------------------------------------------------------------------
# E-model and Weibull (design/breakdown/README.md, breakdown_params.spice)
# ---------------------------------------------------------------------------
def vbd_median(t_pw: float, vbd_ref_1us: float, cand: str = "c1") -> float:
    """Oxide voltage at which the median instance breaks down at exactly t_pw."""
    tox = TOX[cand]
    ebd = vbd_ref_1us / tox
    return (ebd - math.log(t_pw / BD_TREF) / BD_GAM) * tox


def weibull_tq(u: float) -> float:
    return (math.log(1.0 / (1.0 - u)) / math.log(2.0)) ** (1.0 / BD_BETA)


def vbd_quantile(t_pw: float, vbd_ref_1us: float, u: float, cand: str = "c1") -> float:
    """Oxide voltage at which the instance at quantile u breaks down at t_pw."""
    tox = TOX[cand]
    ebd = vbd_ref_1us / tox
    return (ebd - math.log(t_pw / (weibull_tq(u) * BD_TREF)) / BD_GAM) * tox


def tbd_s(v_ox: float, vbd_ref_1us: float, u: float = 0.5) -> float:
    """Time to breakdown of the C1 instance at quantile u under a fixed v_ox."""
    e = v_ox / TOX["c1"]
    ebd = vbd_ref_1us / TOX["c1"]
    return weibull_tq(u) * BD_TREF * math.exp(-BD_GAM * (e - ebd))


# ---------------------------------------------------------------------------
# Loads
# ---------------------------------------------------------------------------
def filament_ohm(z: float) -> float:
    return BD_RF_MED * math.exp(BD_RF_SIG * z)


def iprog_a(vpp: float, rb: float, z: float | None) -> float:
    """Post-breakdown current with the access device taken as a short.

    z=None is a dead-short filament (the hard bound); z selects a filament
    quantile in sigmas. The access device can only lower the result.
    """
    rf = 0.0 if z is None else filament_ohm(z)
    return vpp / (rb + rf)


def cell_cap_f(l_um: float, w_um: float, v: float, corner: float = 1.0) -> float:
    """Stock cap_nmos_03v3 C(V) at |v| across the oxide."""
    cvar1, cvar2, cvar3, cvar4 = CAP_CVAR
    return corner * l_um * 1e-6 * w_um * 1e-6 * (
        cvar1 + cvar2 * math.tanh(cvar3 * abs(v) + cvar4))


def mim_area_um2(cap_f: float, density_ff_per_um2: float = MIM_20V_FF_PER_UM2) -> float:
    """Plate area a capacitance needs at a MIM density given in fF/um^2."""
    return cap_f / (density_ff_per_um2 * 1e-15)


def cap_for(i_a: float, period_s: float, dv_v: float) -> float:
    """Output capacitance that holds dv_v over period_s at a load i_a."""
    return i_a * period_s / dv_v


def pl_tau_s(rb: float, c_pl: float) -> float:
    return rb * c_pl


def effective_stress_s(cycles: int, rb: float, c_pl: float) -> float:
    """Pulse time left after the PL node has reached 90 % of VPP (2.303 tau)."""
    return pulse_width_s(cycles) - 2.303 * pl_tau_s(rb, c_pl)


# ---------------------------------------------------------------------------
# Area
# ---------------------------------------------------------------------------
def _total(core: int, dedicated: int, probe: int, shared: int) -> dict:
    full = core + (dedicated + probe) * SITE_FULL_UM2
    lef = core + (dedicated + probe) * SITE_LEF_UM2
    return {
        "dedicated_count": dedicated,
        "probe_only_count": probe,
        "host_shared_count": shared,
        "host_shared_um2": 0,
        "dedicated_full_um2": (dedicated + probe) * SITE_FULL_UM2,
        "dedicated_lef_um2": (dedicated + probe) * SITE_LEF_UM2,
        "full_um2": full,
        "lef_um2": lef,
        "margin_full_um2": AREA_BUDGET_UM2 - full,
        "margin_lef_um2": AREA_BUDGET_UM2 - lef,
    }


def area_table() -> dict:
    shared = HOST_SIGNALS + HOST_POWER
    out = {
        "bl_4pad": _total(CORE_BL_UM2, 4, 0, shared),
        "bl_5pad": _total(CORE_BL_UM2, 5, 0, shared),
        "pl_4pad": _total(CORE_PL_UM2, 4, 0, shared),
        "pl_5pad": _total(CORE_PL_UM2, 5, 0, shared),
        "bl_pump_3pad": _total(CORE_BL_UM2, 3, 0, shared),
        "pl_pump_3pad": _total(CORE_PL_UM2, 3, 0, shared),
        "bl_pump_3pad_probe": _total(CORE_BL_UM2, 3, 1, shared),
        "pl_pump_3pad_probe": _total(CORE_PL_UM2, 3, 1, shared),
        "pl_pump_4pad_gate_bias": _total(CORE_PL_UM2, 4, 0, shared),
        "no_sharing_10_sites": {
            "full_um2": 10 * SITE_FULL_UM2, "lef_um2": 10 * SITE_LEF_UM2},
        "pad_saving_full_um2": SITE_FULL_UM2,
        "pad_saving_lef_um2": SITE_LEF_UM2,
        "probe_site_full_um2": SITE_FULL_UM2,
        "probe_site_lef_um2": SITE_LEF_UM2,
    }
    for key in ("bl_pump_3pad", "pl_pump_3pad", "bl_pump_3pad_probe",
                "pl_pump_3pad_probe", "pl_pump_4pad_gate_bias"):
        row = out[key]
        row["budget_full_um2"] = row["margin_full_um2"]
        row["budget_lef_um2"] = row["margin_lef_um2"]
    return out


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------
def report() -> dict:
    t_short, t_long = pulse_width_s(PULSE_MIN), pulse_width_s(PULSE_MAX)
    env = {}
    for cand in ("c1", "c2", "c3"):
        env[cand] = {
            "tox_nm": TOX[cand] * 1e9,
            "floor_1us_v": VBD_FLOOR_1US[cand],
            "typ_1us_v": VBD_TYP_1US[cand],
            "floor_50ns_v": round(vbd_median(t_short, VBD_FLOOR_1US[cand], cand), 3),
            "typ_50ns_v": round(vbd_median(t_short, VBD_TYP_1US[cand], cand), 3),
            "floor_12p75us_v": round(vbd_median(t_long, VBD_FLOOR_1US[cand], cand), 3),
            "typ_12p75us_v": round(vbd_median(t_long, VBD_TYP_1US[cand], cand), 3),
        }
    env["c1"]["typ_p999_50ns_v"] = round(vbd_quantile(t_short, VBD_TYP_1US["c1"], 0.999), 3)
    env["c1"]["floor_p001_50ns_v"] = round(vbd_quantile(t_short, VBD_FLOOR_1US["c1"], 0.001), 3)
    env["c1"]["tbd_typ_at_target_ns"] = round(tbd_s(V_TARGET_V, VBD_TYP_1US["c1"]) * 1e9, 1)
    env["c1"]["tbd_typ_p999_at_target_ns"] = round(
        tbd_s(V_TARGET_V, VBD_TYP_1US["c1"], 0.999) * 1e9, 1)
    env["c1"]["tbd_floor_median_at_target_s"] = tbd_s(V_TARGET_V, VBD_FLOOR_1US["c1"])
    env["c1"]["tbd_typ_at_floor_50ns_s"] = tbd_s(env["c1"]["floor_50ns_v"], VBD_TYP_1US["c1"])

    rb_min = min(BALLAST_OHM.values())
    rb_max = max(BALLAST_OHM.values())
    bound_corner = min(BALLAST_OHM, key=BALLAST_OHM.get)
    current = {
        "v_target_v": V_TARGET_V,
        "hard_short_max_a": iprog_a(V_TARGET_V, rb_min, None),
        "filament_m3s_max_a": iprog_a(V_TARGET_V, rb_min, -3),
        "filament_median_typ_a": iprog_a(V_TARGET_V, BALLAST_OHM["typ_27C"], 0),
        "filament_p3s_min_a": iprog_a(V_TARGET_V, rb_max, 3),
        "filament_m3s_ohm": filament_ohm(-3),
        "filament_p3s_ohm": filament_ohm(3),
        "bound_corner": bound_corner,
    }
    hold = {
        "t_long_s": t_long,
        "charge_hard_short_nc": current["hard_short_max_a"] * t_long * 1e9,
        "charge_m3s_nc": current["filament_m3s_max_a"] * t_long * 1e9,
        "charge_median_typ_nc": current["filament_median_typ_a"] * t_long * 1e9,
        # nC / V = nF: a reservoir that carries the whole pulse without recharge.
        "reservoir_hold_nf": cap_for(current["hard_short_max_a"], t_long, HOLD_DROOP_V) * 1e9,
        "reservoir_hold_area_um2": mim_area_um2(
            cap_for(current["hard_short_max_a"], t_long, HOLD_DROOP_V)),
        "reservoir_ripple_pf": cap_for(current["hard_short_max_a"], T_CLK, RIPPLE_V) * 1e12,
        "reservoir_ripple_area_um2": mim_area_um2(
            cap_for(current["hard_short_max_a"], T_CLK, RIPPLE_V)),
        "t_comp_ns": BD_TCOMP * 1e9,
        "di_dt_a_per_ns": current["hard_short_max_a"] / (BD_TCOMP * 1e9),
    }
    # Capacitance C = I * T / dV that must sit on the output for each hold
    # current, pump period and allowed droop; area at the 20 V MIM density.
    trade = []
    for label, amps in (("hard short", current["hard_short_max_a"]),
                        ("filament -3s", current["filament_m3s_max_a"]),
                        ("filament median", current["filament_median_typ_a"]),
                        ("filament +3s", current["filament_p3s_min_a"])):
        for period_ns in (50.0, 5.0):
            for dv in (RIPPLE_V, POST_DROOP_V):
                cap_f = cap_for(amps, period_ns * 1e-9, dv)
                trade.append({
                    "case": label, "i_a": amps, "period_ns": period_ns, "dv_v": dv,
                    "c_pf": cap_f * 1e12, "area_um2": mim_area_um2(cap_f),
                })
    hold["trade"] = trade
    i6 = (LEG_EXAMPLE_VPP_V - LEG_EXAMPLE_VCOMP_V) / rb_min
    i_t = (V_TARGET_V - LEG_EXAMPLE_VCOMP_V) / rb_min
    rb_needed = (V_TARGET_V - LEG_EXAMPLE_VCOMP_V) / LEG_EXAMPLE_ITARGET_A
    sizing = {
        "i_max_at_6v_ff_ma": i6 * 1e3,
        "i_max_at_target_ff_ma": i_t * 1e3,
        "rb_needed_ohm": rb_needed,
        "rb_l_needed_um": BALLAST_RB_L_UM * rb_needed / rb_min,
    }
    c_cells = {k: cell_cap_f(v[0], v[1], V_TARGET_V) for k, v in CELL_CAP_UM.items()}
    c_cells_ff = {k: cell_cap_f(v[0], v[1], V_TARGET_V, CAP_CORNER_FF) for k, v in CELL_CAP_UM.items()}
    c_pl = C_NET_PLACEHOLDER_F + max(c_cells_ff.values())
    ramp = {
        "c_cell_f": c_cells,
        "c_cell_ff_f": c_cells_ff,
        "c_net_placeholder_f": C_NET_PLACEHOLDER_F,
        "c_pl_f": c_pl,
        "startup_i_1us_a": C_NET_PLACEHOLDER_F * V_TARGET_V / 1e-6,
        "startup_i_100ns_a": C_NET_PLACEHOLDER_F * V_TARGET_V / (EDGE_NS * 1e-9),
        "inrush_peak_a": V_TARGET_V / rb_min,
        "inrush_charge_pc": c_pl * V_TARGET_V * 1e12,
        "inrush_tau_ff_ns": pl_tau_s(rb_min, c_pl) * 1e9,
        "inrush_tau_ss_ns": pl_tau_s(rb_max, c_pl) * 1e9,
        "i_leak_placeholder_a": I_LEAK_PLACEHOLDER_A,
        "vdrop_leak_ff_v": I_LEAK_PLACEHOLDER_A * rb_min,
    }
    stress = {}
    for label, c in (("100 fF", 100e-15), ("1 pF", 1e-12), ("10 pF", 10e-12)):
        stress[label] = {
            "tau_ff_ns": pl_tau_s(rb_min, c) * 1e9,
            "tau_ss_ns": pl_tau_s(rb_max, c) * 1e9,
            "eff_1cyc_ff_ns": effective_stress_s(1, rb_min, c) * 1e9,
            "eff_1cyc_ss_ns": effective_stress_s(1, rb_max, c) * 1e9,
            "eff_20cyc_ss_ns": effective_stress_s(20, rb_max, c) * 1e9,
            "min_cycles_90pct_half_ss": 2 * 2.303 * pl_tau_s(rb_max, c) / T_CLK,
        }
    return {
        "timing": {
            "t_clk_ns": T_CLK * 1e9,
            "pulse_1_ns": t_short * 1e9,
            "pulse_255_us": t_long * 1e6,
            "read_settle_ns": READ_SETTLE_S * 1e9,
            "arm_timeout_us": ARM_TIMEOUT_S * 1e6,
            "spi_frame_us": SPI_FRAME_S * 1e6,
        },
        "envelope": env,
        "overlap": {
            "leg_max_v": LEG_TIER_V,
            "ballast_rating": "OPEN (6.0 V area designation, spec/leg-design-record.md section 3)",
            "demo_floor_v": env["c1"]["floor_50ns_v"],
            "demo_typ_v": env["c1"]["typ_50ns_v"],
            "gap_v": round(env["c1"]["floor_50ns_v"] - LEG_TIER_V, 3),
            "overlap": env["c1"]["floor_50ns_v"] <= LEG_TIER_V,
            "pl_tier_v": PL_TIER_V,
        },
        "current": current,
        "hold": hold,
        "sizing": sizing,
        "ramp": ramp,
        "stress": stress,
        "area": area_table(),
        "revision": DEMO_REVISION,
    }


def supplier_block(record_text: str) -> str:
    """The exact supplier draft between its markers (empty if not found)."""
    if SUPPLIER_BEGIN not in record_text or SUPPLIER_END not in record_text:
        return ""
    return record_text.split(SUPPLIER_BEGIN, 1)[1].split(SUPPLIER_END, 1)[0]


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------
def _f(x, nd):
    return f"{x:.{nd}f}"


def render_markdown(rep: dict) -> str:
    t, env, ov, cur, hold, siz, ramp, st, area = (
        rep["timing"], rep["envelope"], rep["overlap"], rep["current"],
        rep["hold"], rep["sizing"], rep["ramp"], rep["stress"], rep["area"])
    c1 = env["c1"]
    out = []
    out.append("## Pulse timing (reproduced)\n")
    out.append("| PULSE_WIDTH (clk) | Width |")
    out.append("|---:|---:|")
    for cyc in (1, 2, 5, 10, 20, 50, 100, 255):
        w = pulse_width_s(cyc)
        out.append(f"| {cyc} | {w * 1e9:.0f} ns |" if w < 1e-6 else f"| {cyc} | {w * 1e6:.2f} µs |")
    out.append(f"\nREAD_SETTLE = {t['read_settle_ns']:.0f} ns; ARM_TIMEOUT = {t['arm_timeout_us']:.1f} µs; "
               f"one SPI frame at f_SCLK = f_clk/8 = {t['spi_frame_us']:.1f} µs.\n")
    out.append("## Oxide envelope at the pulse edges (V at the cell)\n")
    out.append("| Point | 1 µs | 50 ns | 12.75 µs |")
    out.append("|---|---:|---:|---:|")
    for cand in ("c1", "c2", "c3"):
        e = env[cand]
        out.append(f"| {cand} floor | {e['floor_1us_v']:.1f} | {e['floor_50ns_v']:.2f} | {e['floor_12p75us_v']:.2f} |")
        out.append(f"| {cand} typ | {e['typ_1us_v']:.1f} | {e['typ_50ns_v']:.2f} | {e['typ_12p75us_v']:.2f} |")
    out.append(f"| c1 typ, Weibull 99.9 % | - | {c1['typ_p999_50ns_v']:.2f} | - |")
    out.append(f"| c1 floor, Weibull 0.1 % | - | {c1['floor_p001_50ns_v']:.2f} | - |\n")
    out.append(f"Leg rating {ov['leg_max_v']:.1f} V vs demo floor {ov['demo_floor_v']:.2f} V: "
               f"overlap = {ov['overlap']}, gap {ov['gap_v']:.2f} V.\n")
    out.append("## Load (reproduced)\n")
    out.append("| Quantity | Value |")
    out.append("|---|---:|")
    out.append(f"| V_target | {cur['v_target_v']:.1f} V |")
    out.append(f"| I hard-short, R_B,min ({cur['bound_corner']}) | {cur['hard_short_max_a'] * 1e3:.2f} mA |")
    out.append(f"| I filament -3σ, R_B,min | {cur['filament_m3s_max_a'] * 1e3:.2f} mA |")
    out.append(f"| I filament median, R_B,typ | {cur['filament_median_typ_a'] * 1e3:.2f} mA |")
    out.append(f"| I filament +3σ, R_B,max | {cur['filament_p3s_min_a'] * 1e3:.2f} mA |")
    out.append(f"| Charge, 255 cycles, hard short | {hold['charge_hard_short_nc']:.1f} nC |")
    out.append(f"| Reservoir to carry the whole pulse, no recharge ({HOLD_DROOP_V} V) | {hold['reservoir_hold_nf']:.1f} nF = {hold['reservoir_hold_area_um2'] / 1e6:.1f} mm² |")
    out.append(f"| Reservoir, hard short, T_clk ripple ({RIPPLE_V} V) | {hold['reservoir_ripple_pf']:.0f} pF = {hold['reservoir_ripple_area_um2'] / 1e6:.2f} mm² |")
    out.append(f"| Inrush peak / charge / τ(ff..ss) | {ramp['inrush_peak_a'] * 1e3:.2f} mA / {ramp['inrush_charge_pc']:.2f} pC / {ramp['inrush_tau_ff_ns']:.2f}..{ramp['inrush_tau_ss_ns']:.2f} ns |")
    out.append(f"| Cell cap Gmin / G2x (typ, ff) | {ramp['c_cell_f']['Gmin'] * 1e15:.2f} / {ramp['c_cell_f']['G2x'] * 1e15:.2f} fF ({ramp['c_cell_ff_f']['Gmin'] * 1e15:.2f} / {ramp['c_cell_ff_f']['G2x'] * 1e15:.2f} fF) |")
    out.append(f"| R_B needed for 1 mA at target (ff) | {siz['rb_needed_ohm'] / 1e3:.1f} kΩ ≈ rb_l {siz['rb_l_needed_um']:.1f} µm |\n")
    out.append("## Output capacitance C = I × T / ΔV (area at 1 fF/µm², the 20 V MIM variant)\n")
    out.append("| Case | I | T = 50 ns, ΔV 0.1 V | T = 50 ns, ΔV 1 V | T = 5 ns, ΔV 0.1 V | T = 5 ns, ΔV 1 V |")
    out.append("|---|---:|---:|---:|---:|---:|")
    for label in ("hard short", "filament -3s", "filament median", "filament +3s"):
        rows = [r for r in hold["trade"] if r["case"] == label]
        cells = []
        for r in rows:
            fit = "fits" if r["area_um2"] <= area["pl_pump_3pad"]["budget_full_um2"] else "over"
            cells.append(f"{r['c_pf']:.0f} pF / {r['area_um2'] / 1e3:.0f}k µm² ({fit})")
        out.append(f"| {label} | {rows[0]['i_a'] * 1e3:.2f} mA | " + " | ".join(cells) + " |")
    out.append("")
    out.append("## PL settle vs pulse width (time above 90 % of VPP)\n")
    out.append("| C_PL | τ ff / ss (ns) | 1 cycle ff / ss (ns) | 20 cycles ss (ns) | cycles for ≥ 90 % over half the pulse (ss) |")
    out.append("|---|---:|---:|---:|---:|")
    for label, s in st.items():
        out.append(f"| {label} | {s['tau_ff_ns']:.2f} / {s['tau_ss_ns']:.2f} | {s['eff_1cyc_ff_ns']:.1f} / {s['eff_1cyc_ss_ns']:.1f} | {s['eff_20cyc_ss_ns']:.0f} | {s['min_cycles_90pct_half_ss']:.1f} |")
    out.append("")
    out.append("## Area (µm²)\n")
    out.append("| Row | Dedicated | Probe-only | Host-shared | Full pitch | LEF | Margin full | Margin LEF |")
    out.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for key in ("bl_4pad", "bl_5pad", "pl_4pad", "pl_5pad", "bl_pump_3pad",
                "pl_pump_3pad", "bl_pump_3pad_probe", "pl_pump_3pad_probe",
                "pl_pump_4pad_gate_bias"):
        r = area[key]
        out.append(f"| {key} | {r['dedicated_count']} | {r['probe_only_count']} | {r['host_shared_count']} | "
                   f"{r['full_um2']:,} | {r['lef_um2']:,} | {r['margin_full_um2']:+,} | {r['margin_lef_um2']:+,} |")
    out.append(f"| no host sharing, 10 sites | 10 | 0 | 0 | {area['no_sharing_10_sites']['full_um2']:,} | {area['no_sharing_10_sites']['lef_um2']:,} | | |\n")
    return "\n".join(out)


def check() -> list[str]:
    """Re-verify the #599 baseline totals from the embedded inputs."""
    errs = []
    a = area_table()
    expect = {
        "bl_4pad": (239232, 198632), "pl_4pad": (255952, 215352),
        "pl_5pad": (292352, 241602), "bl_5pad": (275632, 224882),
    }
    for key, (full, lef) in expect.items():
        if a[key]["full_um2"] != full or a[key]["lef_um2"] != lef:
            errs.append(f"{key}: {a[key]['full_um2']}/{a[key]['lef_um2']} != {full}/{lef}")
    if pulse_width_s(1) != 50e-9 or pulse_width_s(255) != 12.75e-6:
        errs.append("pulse width conversion")
    if abs(vbd_median(50e-9, 7.0) - 7.347) > 1e-3 or abs(vbd_median(50e-9, 9.0) - 9.347) > 1e-3:
        errs.append("E-model shift")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--json", action="store_true", help="print the full report as JSON")
    ap.add_argument("--markdown", action="store_true", help="print the derived tables")
    ap.add_argument("--check", action="store_true", help="re-verify the #599 baselines; exit 1 on drift")
    args = ap.parse_args()
    if args.check:
        errs = check()
        for e in errs:
            print("MISMATCH:", e, file=sys.stderr)
        print("OK: #599 baselines reproduced from embedded inputs" if not errs
              else f"{len(errs)} mismatch(es)")
        return 1 if errs else 0
    rep = report()
    if args.json:
        print(json.dumps(rep, indent=1, sort_keys=True))
    if args.markdown or not args.json:
        print(render_markdown(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
