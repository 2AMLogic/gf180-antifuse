#!/usr/bin/env python3
"""Print the Run 3 demo on-die program-supply requirement (issue #638).

Stdlib only. The pinned inputs and committed simulation reports in a clean
checkout reproduce every number quoted in spec/run3-pump-requirement.md
without fetching the open #599 branch. ``--check`` re-verifies the #599
baseline totals from the embedded inputs; ``--json`` / ``--markdown`` print
the derived tables. The two spec files are checked against this script by
tests/test_run3_pump_requirement.py.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
from pathlib import Path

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
# Corner multipliers of the PDK moscap libs: moscap_ff = 0.9, moscap_typical = 1.0,
# moscap_ss = 1.1 (sm141064.ngspice, .lib moscap_ff / moscap_ss).
CAP_CORNER = {"ff": 0.9, "typ": 1.0, "ss": 1.1}
CELL_CAP_UM = {"Gmin": (1.0, 0.28), "G2x": (2.0, 0.28)}   # run3-demo-variant.md:53-54
C_NET_PLACEHOLDER_F = 100e-15  # sim/program-bias-scheme C_PL_SHUNT (numerical place-holder)
EDGE_NS = 100                  # bench pulse edge (record 20261015-100043-ff07fee)
MIM_20V_FF_PER_UM2 = 1.0       # cap_mim_1f0fF, usable <= 20 V (sm141064.ngspice:90); NOT
                               # confirmed as a shuttle option: the Magic deck only offers the 2.0 fF PCell
MIM_6V_FF_PER_UM2 = 2.0        # cap_mim_2f0fF, usable <= 6 V (sm141064.ngspice:91)
# Two equal 6 V-rated MIM capacitors in series (each sees half the output, <= 5 V)
# need 2C each for a net C: the net density is a quarter of the plate density.
MIM_6V_STACK_FF_PER_UM2 = MIM_6V_FF_PER_UM2 / 4.0
LD_DRAIN_V = 10.0              # oriented, extended drain; separate gate and junction checks
LD_GATE_V = 6.0                # thick oxide on the 6 V process, GF180 DRM 14.1.4.2

# Requirement points. The loaded pin range is DERIVED (loaded_envelope()), not chosen.
SETPOINT_STEP_V = 0.05         # set points are rounded up to this step
PRIOR_NOMINAL_V = 9.4          # superseded nominal, kept only for the cross-check above
V_CLAMP_V = LD_DRAIN_V         # output ceiling; internal terminal stresses checked separately
COVER_TYPICAL_U = 0.5          # coverage: the median typical cell ...
COVER_HIGH_U = 0.999           # ... and, as the upper set point, the 99.9 % cell
HOLD_DROOP_V = 0.5             # place-holder: droop if a reservoir carried the whole pulse
RIPPLE_V = 0.1                 # place-holder: tight (pre-breakdown, leakage-only) regulation
POST_DROOP_V = 1.0             # place-holder: loose (post-breakdown) regulation
I_LEAK_PLACEHOLDER_A = 10e-6   # place-holder: intact-cell / off-state DC load
V_READ_RESIDUAL_V = 0.1        # PL node must be at or below this at the end of READ_SETTLE
# Legal-traffic repetition (rtl/antifuse_spi_regs.v:167-171, 229-233): all writes are
# rejected while BUSY, so the next ARM frame commits no earlier than the pulse end and
# the FIRE frame that follows is one further SPI frame at the fastest SCLK.
BENCH_ON_NS = 12750            # Icarus, sh=4, PW=255, back-to-back ARM/FIRE (review of #640)
BENCH_OFF_NS = 7650            # same run; includes the bench's own inter-frame idle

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
SIM = Path(__file__).resolve().parents[1] / "sim"
PL_RECORDS = ("20261015-100043-ff07fee", "20261028-024025-84a7179", "20261028-024305-84a7179")
ENDPOINT_RECORD = "20261202-194750-cf2ff73"


def pl_peak_currents() -> dict[str, float]:
    """Worst measured rail-current magnitude on a latched corner of each C1 sweep."""
    peaks = {}
    for run in PL_RECORDS:
        peaks[run] = 0.0
        for bench in ("plb_b1m", "plb_b1l"):
            path = SIM / "program-bias-scheme" / "corners" / run / bench / "report.json"
            report = json.loads(path.read_text())
            if report["passed"] != 45 or len(report["corners"]) != 45:
                raise ValueError(f"Incomplete PL current sweep: {path}")
            for corner in report["corners"]:
                values = {m["name"]: m["value"] for m in corner["measurements"]}
                if values["st"] >= 0.99:
                    peaks[run] = max(peaks[run], abs(values["ipl_mx"]), abs(values["ipl_mn"]))
    return peaks


def demo_hold_peaks() -> dict[str, float]:
    path = SIM / "run3-pump-requirement" / "corners" / ENDPOINT_RECORD / "endpoints.csv"
    with path.open() as stream:
        rows = list(csv.DictReader(stream))
    return {case: max(float(r["supply_a"]) for r in rows if r["case"] == case)
            for case in ("hold", "higher_wl")}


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
    """Stock cap_nmos_03v3 C(V) at the SIGNED v = v(1,2) = V(CN) - V(PL).

    The PDK model (sm141064.ngspice, subckt cap_nmos_03v3) uses the signed
    v(1,2), and the netlist connects ``XC1 CN PL`` (terminal 1 = CN). A
    PL-driven cell at CN = 0 V, PL = +V therefore has v = -V (depletion, a
    few aF); the BL-driven polarity has v = +V (accumulation, ~1 fF).
    """
    cvar1, cvar2, cvar3, cvar4 = CAP_CVAR
    return corner * l_um * 1e-6 * w_um * 1e-6 * (
        cvar1 + cvar2 * math.tanh(cvar3 * v + cvar4))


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


def discharge_limit_ohm(c_f: float, v0: float, v_end: float = V_READ_RESIDUAL_V,
                        t_s: float = READ_SETTLE_S) -> float:
    """Largest pull-down resistance that takes c_f from v0 to v_end within t_s."""
    return t_s / (c_f * math.log(v0 / v_end))


def _ceil_step(x: float, step: float = SETPOINT_STEP_V) -> float:
    return round(math.ceil(x / step - 1e-9) * step, 6)


def loaded_envelope() -> dict:
    """Guaranteed loaded pin range from coverage, path drop and regulation band.

    Coverage: the median typical cell (u = 0.5) must break down inside the
    shortest legal pulse; the 99.9 % cell is the upper set point. The cell sees
    the pin voltage minus the intact-cell leakage drop across the largest
    ballast, minus the lower regulation edge; the pulse time that counts is the
    shortest pulse less the 90 % settle of the PL node (worst corner: ss ballast,
    ss cell capacitance, the net place-holder).
    """
    rb_max = max(BALLAST_OHM.values())
    c_cell_ss = max(cell_cap_f(l, w, -V_CLAMP_V, CAP_CORNER["ss"]) for l, w in CELL_CAP_UM.values())
    c_pl = C_NET_PLACEHOLDER_F + c_cell_ss
    t_eff = pulse_width_s(PULSE_MIN) - 2.303 * pl_tau_s(rb_max, c_pl)
    drop = I_LEAK_PLACEHOLDER_A * rb_max
    v_cell_typ = vbd_median(t_eff, VBD_TYP_1US["c1"])
    v_cell_high = vbd_quantile(t_eff, VBD_TYP_1US["c1"], COVER_HIGH_U)
    exact_typ = v_cell_typ + drop + RIPPLE_V
    exact_high = v_cell_high + drop + RIPPLE_V
    nom = _ceil_step(exact_typ)
    nom_high = _ceil_step(exact_high)
    return {
        "t_eff_ns": t_eff * 1e9,
        "leak_drop_v": drop,
        "cell_req_typ_v": v_cell_typ,
        "cell_req_high_v": v_cell_high,
        "pin_min_exact_typ_v": exact_typ,
        "pin_min_exact_high_v": exact_high,
        "v_nom_v": nom,
        "v_pin_lo_v": round(nom - RIPPLE_V, 6),
        "v_pin_hi_v": round(nom + RIPPLE_V, 6),
        "v_nom_high_v": nom_high,
        "v_pin_lo_high_v": round(nom_high - RIPPLE_V, 6),
        "v_pin_max_ss_v": round(nom_high + RIPPLE_V, 6),
        "v_clamp_v": V_CLAMP_V,
        "overshoot_margin_v": round(V_CLAMP_V - (nom_high + RIPPLE_V), 6),
        "cell_min_typ_v": nom - RIPPLE_V - drop,
        "cell_min_high_v": nom_high - RIPPLE_V - drop,
    }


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
    lo = loaded_envelope()
    v_nom = lo["v_nom_v"]
    v_bound = lo["v_pin_max_ss_v"]   # highest steady-state pin voltage: bounds every load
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
    # Time to breakdown at the GUARANTEED lowest cell voltage of each set point.
    env["c1"]["tbd_typ_at_min_ns"] = round(tbd_s(lo["cell_min_typ_v"], VBD_TYP_1US["c1"]) * 1e9, 1)
    env["c1"]["tbd_typ_p999_at_min_ns"] = round(
        tbd_s(lo["cell_min_typ_v"], VBD_TYP_1US["c1"], COVER_HIGH_U) * 1e9, 1)
    env["c1"]["tbd_typ_p999_at_min_high_ns"] = round(
        tbd_s(lo["cell_min_high_v"], VBD_TYP_1US["c1"], COVER_HIGH_U) * 1e9, 1)
    # Cross-check of the superseded 9.4 V nominal (cell endpoint taken as the pin value).
    env["c1"]["tbd_typ_at_prior_nominal_ns"] = round(tbd_s(
        PRIOR_NOMINAL_V - RIPPLE_V - lo["leak_drop_v"], VBD_TYP_1US["c1"]) * 1e9, 1)
    env["c1"]["tbd_typ_at_floor_50ns_s"] = tbd_s(env["c1"]["floor_50ns_v"], VBD_TYP_1US["c1"])

    rb_min = min(BALLAST_OHM.values())
    rb_max = max(BALLAST_OHM.values())
    bound_corner = min(BALLAST_OHM, key=BALLAST_OHM.get)
    swept_peaks = pl_peak_currents()
    demo_peaks = demo_hold_peaks()
    # Size the 3.3 V bias contract to both sets of evidence, rounded UP to 10 uA.
    peak_ua = max(max(swept_peaks.values()), demo_peaks["hold"]) * 1e6
    hold_ua = 10 * math.ceil(peak_ua / 10)
    hold_a = hold_ua * 1e-6
    current = {
        "pl_sweep_peaks_a": swept_peaks,
        "demo_peaks_a": demo_peaks,
        "hold_a": hold_a,
        "v_bound_v": v_bound,
        "hard_short_max_a": iprog_a(v_bound, rb_min, None),
        "filament_m3s_max_a": iprog_a(v_bound, rb_min, -3),
        "filament_median_typ_a": iprog_a(v_bound, BALLAST_OHM["typ_27C"], 0),
        "filament_p3s_min_a": iprog_a(v_bound, rb_max, 3),
        "filament_m3s_ohm": filament_ohm(-3),
        "filament_p3s_ohm": filament_ohm(3),
        "bound_corner": bound_corner,
    }
    hold = {
        "t_long_s": t_long,
        "charge_nc": hold_a * t_long * 1e9,
        "reservoir_hold_nf": cap_for(hold_a, t_long, HOLD_DROOP_V) * 1e9,
        "reservoir_hold_area_um2": mim_area_um2(cap_for(hold_a, t_long, HOLD_DROOP_V)),
        "reservoir_ripple_pf": cap_for(hold_a, T_CLK, RIPPLE_V) * 1e12,
        "reservoir_ripple_area_um2": mim_area_um2(cap_for(hold_a, T_CLK, RIPPLE_V)),
        "t_comp_ns": BD_TCOMP * 1e9,
        "di_dt_a_per_ns": hold_a / (BD_TCOMP * 1e9),
    }
    i6 = (LEG_EXAMPLE_VPP_V - LEG_EXAMPLE_VCOMP_V) / rb_min
    i_t = (v_bound - LEG_EXAMPLE_VCOMP_V) / rb_min
    rb_needed = (v_bound - LEG_EXAMPLE_VCOMP_V) / LEG_EXAMPLE_ITARGET_A
    sizing = {
        "i_max_at_6v_ff_ma": i6 * 1e3,
        "i_max_at_target_ff_ma": i_t * 1e3,
        "rb_needed_ohm": rb_needed,
        "rb_l_needed_um": BALLAST_RB_L_UM * rb_needed / rb_min,
    }
    # PL-driven polarity: v(1,2) = V(CN) - V(PL) = -V. The opposite polarity (BL-driven,
    # accumulation) is kept only as a separately labelled upper bound.
    def _caps(v, corner):
        return {k: cell_cap_f(l, w, v, CAP_CORNER[corner]) for k, (l, w) in CELL_CAP_UM.items()}
    c_cells = _caps(-v_nom, "typ")
    c_cells_ff = _caps(-v_nom, "ff")
    c_cells_ss = _caps(-v_nom, "ss")
    c_cells_accum = _caps(+v_nom, "typ")
    c_cells_accum_ss = _caps(+v_nom, "ss")
    c_pl = C_NET_PLACEHOLDER_F + max(c_cells_ss.values())
    ramp = {
        "c_cell_f": c_cells,
        "c_cell_ff_f": c_cells_ff,
        "c_cell_ss_f": c_cells_ss,
        "c_cell_accum_f": c_cells_accum,
        "c_cell_accum_ss_f": c_cells_accum_ss,
        "c_net_placeholder_f": C_NET_PLACEHOLDER_F,
        "c_pl_f": c_pl,
        "startup_i_1us_a": C_NET_PLACEHOLDER_F * v_nom / 1e-6,
        "startup_i_100ns_a": C_NET_PLACEHOLDER_F * v_nom / (EDGE_NS * 1e-9),
        "inrush_peak_a": v_bound / rb_min,
        "inrush_charge_pc": c_pl * v_bound * 1e12,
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
    # Discharge of the PL node inside READ_SETTLE: the limit tightens monotonically with
    # the initial voltage, so the clamp (the highest supported plate voltage) bounds all.
    discharge = {}
    for label, c in (("100 fF", 100e-15), ("1 pF", 1e-12), ("10 pF", 10e-12)):
        discharge[label] = {
            "c_f": c,
            "r_max_at_clamp_ohm": discharge_limit_ohm(c, V_CLAMP_V),
            "r_max_at_bound_ohm": discharge_limit_ohm(c, v_bound),
            "r_max_at_nominal_ohm": discharge_limit_ohm(c, v_nom),
        }
    discharge["residual_1mohm_100ff_at_clamp_v"] = V_CLAMP_V * math.exp(
        -READ_SETTLE_S / (1e6 * 100e-15))
    # Output-capacitance footprint at the supplier-relevant corners, by MIM option.
    mim = {}
    for period_ns in (50, 5):
        for dv in (RIPPLE_V, POST_DROOP_V):
            cap = cap_for(hold_a, period_ns * 1e-9, dv)
            mim[f"{period_ns}ns_{dv:g}v"] = {
                "c_pf": cap * 1e12,
                "area_1f0_um2": mim_area_um2(cap),
                "area_2f0_stack_um2": mim_area_um2(cap, MIM_6V_STACK_FF_PER_UM2),
            }
    # Repetition under legal traffic.
    min_off_s = SPI_FRAME_S
    repetition = {
        "min_off_us": min_off_s * 1e6,
        "on_us": t_long * 1e6,
        "max_duty": t_long / (t_long + min_off_s),
        "bench_on_ns": BENCH_ON_NS,
        "bench_off_ns": BENCH_OFF_NS,
    }
    requirement = {
        "v_nom_v": v_nom,
        "v_pin_lo_v": lo["v_pin_lo_v"],
        "v_pin_hi_v": lo["v_pin_hi_v"],
        "v_nom_high_v": lo["v_nom_high_v"],
        "v_pin_lo_high_v": lo["v_pin_lo_high_v"],
        "v_pin_max_ss_v": lo["v_pin_max_ss_v"],
        "v_clamp_v": V_CLAMP_V,
        "i_hold_ma": hold_ua / 1000,
        "q_hold_nc": math.ceil(hold["charge_nc"] * 100) / 100,
        "recovery_us": repetition["min_off_us"],
        "footprint_mm2": 0.030,
    }
    return {
        "loaded": lo,
        "discharge": discharge,
        "mim": mim,
        "repetition": repetition,
        "requirement": requirement,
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
            "loaded_min_v": lo["v_pin_lo_v"],
            "gap_v": round(lo["v_pin_lo_v"] - LEG_TIER_V, 3),
            "overlap": lo["v_pin_lo_v"] <= LEG_TIER_V,
            "ld_drain_v": LD_DRAIN_V,
            "ld_gate_v": LD_GATE_V,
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
    lo = rep["loaded"]
    out.append("## Loaded pin range (derived)\n")
    out.append("| Quantity | Typical-cell coverage | 99.9 % coverage |")
    out.append("|---|---:|---:|")
    out.append(f"| Effective pulse after the 90 % PL settle (ss) | {lo['t_eff_ns']:.2f} ns | {lo['t_eff_ns']:.2f} ns |")
    out.append(f"| Cell voltage required at that time | {lo['cell_req_typ_v']:.3f} V | {lo['cell_req_high_v']:.3f} V |")
    out.append(f"| + intact-cell leakage drop, largest ballast ({I_LEAK_PLACEHOLDER_A * 1e6:.0f} µA) | {lo['leak_drop_v']:.4f} V | {lo['leak_drop_v']:.4f} V |")
    out.append(f"| + lower regulation edge ({RIPPLE_V} V) = nominal needed | {lo['pin_min_exact_typ_v']:.3f} V | {lo['pin_min_exact_high_v']:.3f} V |")
    out.append(f"| Nominal set point (up to {SETPOINT_STEP_V} V step) | **{lo['v_nom_v']:.2f} V** | **{lo['v_nom_high_v']:.2f} V** |")
    out.append(f"| Guaranteed loaded pin range, light load | {lo['v_pin_lo_v']:.2f} to {lo['v_pin_hi_v']:.2f} V | {lo['v_pin_lo_high_v']:.2f} to {lo['v_pin_max_ss_v']:.2f} V |")
    out.append(f"| Lowest cell voltage delivered | {lo['cell_min_typ_v']:.4f} V | {lo['cell_min_high_v']:.4f} V |")
    out.append(f"| Clamp / headroom above the range | {lo['v_clamp_v']:.1f} V / {lo['v_clamp_v'] - lo['v_pin_hi_v']:.2f} V | {lo['v_clamp_v']:.1f} V / {lo['overshoot_margin_v']:.2f} V |\n")
    out.append(f"Superseded 9.4 V nominal with the same drops: typical cell needs {c1['tbd_typ_at_prior_nominal_ns']:.1f} ns.\n")
    out.append("## Oxide envelope at the pulse edges (V at the cell)\n")
    out.append("| Point | 1 µs | 50 ns | 12.75 µs |")
    out.append("|---|---:|---:|---:|")
    for cand in ("c1", "c2", "c3"):
        e = env[cand]
        out.append(f"| {cand} floor | {e['floor_1us_v']:.1f} | {e['floor_50ns_v']:.2f} | {e['floor_12p75us_v']:.2f} |")
        out.append(f"| {cand} typ | {e['typ_1us_v']:.1f} | {e['typ_50ns_v']:.2f} | {e['typ_12p75us_v']:.2f} |")
    out.append(f"| c1 typ, Weibull 99.9 % | - | {c1['typ_p999_50ns_v']:.2f} | - |")
    out.append(f"| c1 floor, Weibull 0.1 % | - | {c1['floor_p001_50ns_v']:.2f} | - |\n")
    out.append(f"Leg rating {ov['leg_max_v']:.1f} V vs loaded pin minimum {ov['loaded_min_v']:.2f} V: "
               f"overlap = {ov['overlap']}, gap {ov['gap_v']:.2f} V.\n")
    out.append("## Load (reproduced)\n")
    out.append("| Quantity | Value |")
    out.append("|---|---:|")
    out.append(f"| Highest steady-state pin voltage | {cur['v_bound_v']:.2f} V |")
    out.append(f"| Bypassed access device, hard short, R_B,min ({cur['bound_corner']}) | {cur['hard_short_max_a'] * 1e3:.2f} mA |")
    out.append(f"| Bypassed access device, filament -3σ, R_B,min | {cur['filament_m3s_max_a'] * 1e3:.2f} mA |")
    out.append(f"| Bypassed access device, filament median, R_B,typ | {cur['filament_median_typ_a'] * 1e3:.2f} mA |")
    out.append(f"| Bypassed access device, filament +3σ, R_B,max | {cur['filament_p3s_min_a'] * 1e3:.2f} mA |")
    for run, peak in cur["pl_sweep_peaks_a"].items():
        out.append(f"| PL-driven latched peak, {run} | {peak * 1e6:.3f} µA |")
    for case, peak in cur["demo_peaks_a"].items():
        out.append(f"| Demo supply current, {case} | {peak * 1e6:.3f} µA |")
    out.append(f"| Active-compliance hold / charge over 255 cycles | {cur['hold_a'] * 1e6:.0f} µA / {hold['charge_nc']:.4f} nC |")
    out.append(f"| Reservoir to carry the whole pulse, no recharge ({HOLD_DROOP_V} V) | {hold['reservoir_hold_nf']:.3f} nF = {hold['reservoir_hold_area_um2'] / 1e6:.1f} mm² |")
    out.append(f"| Reservoir, active-compliance hold, T_clk ripple ({RIPPLE_V} V) | {hold['reservoir_ripple_pf']:g} pF = {hold['reservoir_ripple_area_um2'] / 1e6:.2f} mm² |")
    out.append(f"| Inrush peak / charge / τ(ff..ss) | {ramp['inrush_peak_a'] * 1e3:.2f} mA / {ramp['inrush_charge_pc']:.2f} pC / {ramp['inrush_tau_ff_ns']:.2f}..{ramp['inrush_tau_ss_ns']:.2f} ns |")
    out.append(f"| Cell cap Gmin / G2x, PL-driven polarity, typ (ff / ss) | {ramp['c_cell_f']['Gmin'] * 1e15:.5f} / {ramp['c_cell_f']['G2x'] * 1e15:.5f} fF ({ramp['c_cell_ff_f']['Gmin'] * 1e15:.5f} / {ramp['c_cell_ff_f']['G2x'] * 1e15:.5f} fF; {ramp['c_cell_ss_f']['Gmin'] * 1e15:.5f} / {ramp['c_cell_ss_f']['G2x'] * 1e15:.5f} fF) |")
    out.append(f"| Cell cap Gmin / G2x, opposite (accumulation) polarity, upper bound only, typ (ss) | {ramp['c_cell_accum_f']['Gmin'] * 1e15:.2f} / {ramp['c_cell_accum_f']['G2x'] * 1e15:.2f} fF ({ramp['c_cell_accum_ss_f']['Gmin'] * 1e15:.2f} / {ramp['c_cell_accum_ss_f']['G2x'] * 1e15:.2f} fF) |")
    out.append(f"| R_B needed for 1 mA at the highest pin voltage (ff) | {siz['rb_needed_ohm'] / 1e3:.2f} kΩ ≈ rb_l {siz['rb_l_needed_um']:.1f} µm |\n")
    out.append("## PL discharge inside READ_SETTLE: largest pull-down resistance\n")
    out.append("| C_PL | from the clamp (10.0 V) to 0.1 V | from the highest set point | from nominal |")
    out.append("|---|---:|---:|---:|")
    dis = rep["discharge"]
    for label in ("100 fF", "1 pF", "10 pF"):
        d = dis[label]
        out.append(f"| {label} | {d['r_max_at_clamp_ohm'] / 1e3:.1f} kΩ | {d['r_max_at_bound_ohm'] / 1e3:.1f} kΩ | {d['r_max_at_nominal_ohm'] / 1e3:.1f} kΩ |")
    out.append(f"\n1 MΩ at 100 fF leaves {dis['residual_1mohm_100ff_at_clamp_v']:.3f} V after READ_SETTLE from the clamp, above the 0.1 V target.\n")
    mim, rp = rep["mim"], rep["repetition"]
    out.append("## Output capacitance footprint by MIM option (active-compliance hold)\n")
    out.append("| Corner | C | 1.0 fF/µm² 20 V option (shuttle option NOT confirmed) | two 2.0 fF/µm² 6 V plates in series (0.5 fF/µm²) |")
    out.append("|---|---:|---:|---:|")
    for key, m in mim.items():
        label = key.replace("ns_", " ns / ").replace("v", " V")
        out.append(f"| {label} | {m['c_pf']:.1f} pF | {m['area_1f0_um2']:,.0f} µm² | {m['area_2f0_stack_um2']:,.0f} µm² |")
    out.append("")
    out.append("## Repetition under legal traffic\n")
    out.append(f"Minimum off-time = one SPI frame at the fastest SCLK = {rp['min_off_us']:.1f} µs; on-time {rp['on_us']:.2f} µs; maximum duty {rp['max_duty'] * 100:.1f} %. "
               f"Icarus bench (sh=4): {rp['bench_on_ns']} ns on, {rp['bench_off_ns']} ns off.\n")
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
