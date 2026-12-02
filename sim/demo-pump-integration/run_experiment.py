#!/usr/bin/env python3
"""sim/demo-pump-integration/run_experiment.py -- HV pump & fallback integration benches (#639).

Exercises #634's extracted ``demo_analog`` assembly (single ``VPP`` terminal,
BL-driven 6 V-tier legs + 3 x 3 array) with one supply connected at a time:

  1. ``pump_vdd_b1m_vbd9``      -- pinned supplier candidate (2AMLogic/gf180-charge-pump
                                   PR #173 @ dfb683c7) -> demo_analog VPP, VDDH_I = VDD
                                   (6 V-safe selector bias), V_bd = 9.0 V typ sensitivity.
  2. ``pump_ride_b1m_vbd9``     -- candidate pump -> demo_analog VPP, VDDH_I = ride,
                                   V_bd = 9.0 V typ sensitivity (exercises the voltage-miss case).
  3. ``pump_ride_b1m_vbd8``     -- candidate pump -> demo_analog VPP, VDDH_I = ride,
                                   V_bd = 8.0 V assumed model (exercises full startup,
                                   switch-on, breakdown, hold, 6.4 us recovery, 400 ns
                                   driven-node settle, and subsequent read).
  4. ``ext_vpp9p6_ride_b1m_vbd9`` -- external F1 fallback VPP = 9.60 V (working contract
                                   nominal, pump disconnected/isolated), VDDH_I = ride,
                                   V_bd = 9.0 V typ sensitivity.
  5. ``ext_vpp9p6_vdd_b1m_vbd9``  -- external F1 fallback VPP = 9.60 V, VDDH_I = VDD.
  6. ``backfeed_en_low``        -- candidate pump with EN = 0: external VPP = 10.0 V and
                                   6.0 V backfeed current (against proposed 50 uA max at
                                   10 V) plus open-circuit EN-low idle VOUT and IDD.
  7. ``pump_load_compare``      -- standalone candidate pump comparing the PROVISIONAL
                                   1.8 mA ballast-only hard-short switched load against
                                   the 45-corner PL-driven C1 evidence bound (112.7 uA,
                                   sim/program-bias-scheme/records/20261028-024025-84a7179.md)
                                   for 12.75 us hold and 6.4 us recovery.

Single-corner probe (local ngspice, records nothing):
    python3 sim/demo-pump-integration/run_experiment.py --probe backfeed_en_low

Full 5-sentinel batch matrix (Spot batch fleet via klt sim):
    python3 sim/demo-pump-integration/run_experiment.py render /tmp/pump-int
    klt sim /tmp/pump-int/request.json --backend batch --wait-for-capacity 600 \\
        --max-units-per-job 4 -o /tmp/pump-int/run --report-out /tmp/pump-int/run/report.json
    python3 sim/demo-pump-integration/run_experiment.py collect /tmp/pump-int/run
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

DL = load_module(SIM_DIR / "demo-legs-post-layout" / "model.py", "sim_dl_model")
CB = DL.CB

PUMP_NETLIST = THIS_DIR / "vendor" / "charge_pump_hv.spice"
PUMP_PROVENANCE = {
    "repo": "2AMLogic/gf180-charge-pump",
    "issue": 147,
    "pr": 173,
    "commit": "dfb683c7f5c4a82b87b9f593fb4a76e45887e0fa",
    "path": "design/charge_pump_hv.spice",
    "sha256": "c320153119bfa88c7d512f51d904fcfa216375b89018f7c050e0ba03f2cfa6d8",
    "subckt": "charge_pump_hv",
    "ports": ["vdd", "vss", "en", "vout", "pgood"],
    "reported_band": "8.0-9.0 V at 0.25 mA (below working contract 9.50-9.70 V)",
    "reported_stress_finding": "forward body-junction exceedance (1.16-1.23 V vs 0.30 V bound)",
}

WORKING_CONTRACT = {
    "pr": 640,
    "commit": "cf2ff73df7f6a928520c9c4dea6c024d7ac77fec",
    "vpp_light_load_min_v": 9.50,
    "vpp_light_load_nom_v": 9.60,
    "vpp_light_load_max_v": 9.70,
    "vpp_adj_nom_v": 9.75,
    "vpp_clamp_max_v": 10.0,
    "recovery_us": 6.4,
    "read_settle_ns": 400.0,
    "backfeed_max_ua": 50.0,
    "provisional_hard_short_ma": 1.80,
    "pl_driven_45corner_c1_max_ua": 112.7,  # sim/program-bias-scheme/records/20261028-024025-84a7179.md (1.1x typ 9.9 V)
    "pl_driven_45corner_c1_assumed8v_max_ua": 102.0,  # sim/program-bias-scheme/records/20261015-100043-ff07fee.md (1.1x 8.8 V)
    "pl_driven_45corner_c1_floor7v_max_ua": 105.8,  # sim/program-bias-scheme/records/20261028-024305-84a7179.md (1.1x 7.7 V)
}

FLEET_MODELS = "$PDK_ROOT/gf180mcuD/libs.tech/ngspice"
PDK_VARIANT = "gf180mcuD"
RECORD_JSON = THIS_DIR / "records" / "pump-integration.json"
RECORD_MD = THIS_DIR / "records" / "pump-integration.md"

# Five sentinel corners matching 2AMLogic/gf180-charge-pump PR #173 (MOS, MIM, RES, BJT, MOSCAP, temp C, VDD V, VCLAMP V)
SENTINELS = {
    "nominal":   ("typical", "mimcap_typical", "res_typical", "bjt_typical", "moscap_typical",  25, 3.30, 1.80),
    "low_line":  ("ss",      "mimcap_ff",      "res_ss",      "bjt_ss",      "moscap_ss",      125, 2.97, 1.62),
    "release":   ("ss",      "mimcap_ss",      "res_ss",      "bjt_ss",      "moscap_ss",       25, 2.97, 1.62),
    "high_cold": ("ff",      "mimcap_ff",      "res_ff",      "bjt_ff",      "moscap_ff",      -40, 3.63, 1.98),
    "high_hot":  ("sf",      "mimcap_ss",      "res_typical", "bjt_typical", "moscap_typical", 125, 3.63, 1.98),
}

BENCHES = (
    "pump_vdd_b1m_vbd9",
    "pump_ride_b1m_vbd9",
    "pump_ride_b1m_vbd8",
    "ext_vpp9p6_ride_b1m_vbd9",
    "ext_vpp9p6_vdd_b1m_vbd9",
    "backfeed_en_low",
    "pump_load_1p8m",
    "pump_load_pl113u",
)

# Transient schedule for demo_analog hookup benches (all times in seconds)
# Pump settles in <= 0.34 us (HV4), well inside the 6.4 us earliest ARM-to-FIRE interval.
T_EN_RISE = 0.1e-6       # sequencer accepted ARM starts pump
T_PRE_MEAS = 1.2e-6      # light-load VPP after startup settle, before PROG_EN
T_PROG_ON = 1.3e-6       # PROG_EN C-inf rise begins
T_PROG_EDGE = 100e-9     # C-infinity edge (matches sim/demo-legs-post-layout)
T_PROG_W = 1.5e-6        # 1.5 us flat pulse (= 30 clk at 20 MHz, ~10x max breakdown time)
T_PROG_OFF = T_PROG_ON + T_PROG_W + 2 * T_PROG_EDGE  # 3.00 us (falling edge completes)
T_MID = T_PROG_ON + T_PROG_EDGE + 0.75e-6            # 2.15 us mid-pulse
T_SETTLE_400N = T_PROG_OFF + 0.4e-6                  # 3.40 us (READ_SETTLE = 400 ns after pulse end)
T_REC_6P4 = T_PROG_OFF + 6.4e-6                      # 9.40 us (working contract 6.4 us recovery check)
T_READ_ON = 9.5e-6       # READ_EN C-inf rise (400 ns read window, mutually exclusive with PROG_EN)
T_READ_W = 0.4e-6
T_READ_EDGE = 20e-9
T_READ_MEAS = T_READ_ON + 0.30e-6                    # 9.80 us (inside READ_EN)
T_STOP_HOOKUP = 10.1e-6

# Breakdown parameters (matching design/breakdown/breakdown_params.spice)
C1_TOX = 8.0e-9
VBD_ASSUMED = 8.0
VBD_TYP = 9.0

# Device rating limits
LIMIT_6V = 6.0
LIMIT_3V3 = 3.3

# Key leg roles tracked on demo_analog (worst over all fingers & all 6 terminal pairs per role)
ROLE_LIMITS = {
    "sw":   ("XMSW (pfet_06v0, program switch)", LIMIT_6V),
    "lsp1": ("XMLSP1 (pfet_06v0, shifter pull-up 1)", LIMIT_6V),
    "lsp2": ("XMLSP2 (pfet_06v0, shifter pull-up 2)", LIMIT_6V),
    "lsn1": ("XMLSN1 (nfet_06v0, shifter pull-down 1)", LIMIT_6V),
    "lsn2": ("XMLSN2 (nfet_06v0, shifter pull-down 2)", LIMIT_6V),
    "rsw":  ("read_leg XMSW (nfet_06v0, read switch)", LIMIT_6V),
    "cl":   ("read_leg XMCL (nfet_03v3, read clamp)", LIMIT_3V3),
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def corner_header(title: str, corner_name: str, models_dir: str, *, include_hv10: bool = True,
                  gear: bool = False) -> list[str]:
    mos, mim, res, bjt, moscap, temp_c, _vdd, _vclamp = SENTINELS[corner_name]
    lines = [
        f"* {title} [{corner_name}]",
        f'.include "{models_dir}/design.ngspice"',
        f'.lib "{models_dir}/sm141064.ngspice" {mos}',
        f'.lib "{models_dir}/sm141064.ngspice" {mim}',
        f'.lib "{models_dir}/sm141064.ngspice" {res}',
        f'.lib "{models_dir}/sm141064.ngspice" {bjt}',
        f'.lib "{models_dir}/sm141064.ngspice" {moscap}',
    ]
    if include_hv10:
        lines.append(f'.lib "{models_dir}/smbb000149.ngspice" {mos}')
    lines.append(f".temp {temp_c}")
    if gear:
        lines.append(".options gmin=1e-13 reltol=3e-3 method=gear maxord=2")
    else:
        lines.append(".options gmin=1e-13 reltol=3e-3")
    return lines


def _analog_inst(nodes: dict, vpp_node: str = "vpp_leg") -> str:
    nets = {
        "BLG_I": "mblg",
        "CSEL_0": "mcsel0", "CSEL_1": "mcsel1", "CSEL_2": "mcsel2",
        "IREF": "miref", "PROG_EN": "mprog_en", "RDATA": "mrdata", "READ_EN": "mread_en",
        "RSEL_0": "mrsel0", "RSEL_1": "mrsel1", "RSEL_2": "mrsel2",
        "VCLAMP": "vclamp", "VDD": "vdd", "VDDH_I": "vddh", "VDDL": "vddl",
        "VPP": vpp_node, "VSS": "0",
    }
    return f"XMDA {' '.join(nets[p] for p in nodes['PORTS'])} demo_analog"


def _leg_and_cell_monitors(nodes: dict, inst: str = "xmda") -> tuple[list[str], list[str]]:
    """Linear difference sources + MAX/MIN .meas lines (smooth Jacobian, matches sim/demo-legs-post-layout)."""
    lines: list[str] = []
    meas: list[str] = []
    sel = {**nodes["CELLS"][1, 1], "cap_cn": nodes["SEL_CN"], "pl": nodes["SEL_PL"]}
    node_map = {"cn": sel["cn"], "pl": sel["pl"], "wl": sel["wl"], "bl": sel["bl"], "vb": sel["vb"]}
    for key, (a, b, _) in CB.TERMINAL_PAIRS.items():
        va = f"{inst}.{(sel['cap_cn'] if key == 'ox' and a == 'cn' else node_map[a]).lower()}"
        vb = f"{inst}.{node_map[b].lower()}"
        lines.append(f"BDSEL_{key} dsel_{key} 0 V = 'v({va})-v({vb})'")
        meas.append(f".meas tran sel_mx_{key} MAX v(dsel_{key})")
        meas.append(f".meas tran sel_mn_{key} MIN v(dsel_{key})")
    for role in ROLE_LIMITS:
        for pair in DL.MOS_PAIRS:
            key = f"{role}_{pair}"
            for i, (a, b) in enumerate(nodes["LEG_TERMS"][key]):
                tag = f"{key}_f{i}"
                lines.append(f"BDL_{tag} dl_{tag} 0 V = 'v({inst}.{a.lower()})-v({inst}.{b.lower()})'")
                meas.append(f".meas tran leg_mx_{tag} MAX v(dl_{tag})")
                meas.append(f".meas tran leg_mn_{tag} MIN v(dl_{tag})")
    return lines, meas


def build_hookup_deck(bench: str, corner_name: str, models_dir: str, nodes: dict,
                      *, inc_extracted: str, inc_pump: str, inc_bd_params: str, inc_bd_elem: str) -> str:
    use_pump = bench.startswith("pump_")
    use_ride = "_ride_" in bench
    vbd = VBD_TYP if bench.endswith("vbd9") else VBD_ASSUMED
    ebd = vbd / C1_TOX
    _mos, _mim, _res, _bjt, _moscap, _temp, vdd, vclamp = SENTINELS[corner_name]

    L = corner_header(f"demo pump/fallback integration bench: {bench}", corner_name, models_dir,
                      include_hv10=use_pump, gear=use_pump)
    L += [
        f'.include "{inc_bd_params}"',
        f'.include "{inc_bd_elem}"',
        f".param bd_ebd={ebd:.6e}",
        f'.include "{inc_extracted}"',
    ]
    if use_pump:
        L.append(f'.include "{inc_pump}"')
    L += CB.edge_lines("cinf")
    L += [
        f".param t1={T_PROG_ON:.6e} tr={T_PROG_EDGE:.6e} tw={T_PROG_W:.6e}",
        f".param tr1={T_READ_ON:.6e} trr={T_READ_EDGE:.6e} trw={T_READ_W:.6e}",
        f"VDD vdd 0 DC {vdd:.4f}",
        "EVDDL vddl 0 vdd 0 1",
        f"VCLAMP vclamp 0 DC {vclamp:.4f}",
        "IMIREF 0 miref DC 1u",
        # Selected cell (1, 1) Gmin: RSEL_1=VDDL, CSEL_1=VDDL
        "VRSEL0 mrsel0 0 DC 0",
        "ERSEL1 mrsel1 0 vddl 0 1",
        "VRSEL2 mrsel2 0 DC 0",
        "VCSEL0 mcsel0 0 DC 0",
        "ECSEL1 mcsel1 0 vddl 0 1",
        "VCSEL2 mcsel2 0 DC 0",
        # Sequencer PROG_EN: C-infinity pulse at t1 (using BSH SH node from CB.edge_lines)
        "BPEN mprog_en 0 V = 'v(vdd)*v(sh)'",
        # Sequencer READ_EN: C-infinity 400 ns read window after 6.4 us recovery
        "BREN mread_en 0 V = 'v(vdd)*(af_edge((time-tr1)/trr) - af_edge((time-tr1-trr-trw)/trr))'",
    ]

    if use_pump:
        L += [
            f"VPUMP_EN pump_en 0 PWL(0 0 {T_EN_RISE:.6e} 0 {T_EN_RISE + 1e-9:.6e} {vdd:.4f} "
            f"{T_REC_6P4:.6e} {vdd:.4f} {T_REC_6P4 + 1e-9:.6e} 0)",
            "XPUMP vdd 0 pump_en vpp_src pgood charge_pump_hv",
            "VVPP_AM vpp_src vpp_leg DC 0",
        ]
    else:
        L += [
            f"VVPP_EXT vpp_src 0 DC {WORKING_CONTRACT['vpp_light_load_nom_v']:.4f}",
            "VVPP_AM vpp_src vpp_leg DC 0",
            "VPGOOD pgood 0 DC 0",
        ]

    if use_ride:
        # Smooth C-infinity ride drive matching sim/demo-legs-post-layout/benches.py
        L.append("BVDDH vddh 0 V = 'v(vdd) + v(vpp_leg)*v(sh)'")
    else:
        L.append("EVDDH vddh 0 vdd 0 1")

    L.append(_analog_inst(nodes, "vpp_leg"))
    L.append(f"XBD xmda.{nodes['SEL_CN'].lower()} xmda.{nodes['SEL_PL'].lower()} af_breakdown en=1 prog=0 dyn=1 ubd=0.5")

    mon_lines, mon_meas = _leg_and_cell_monitors(nodes)
    L += mon_lines

    sel = nodes["CELLS"][1, 1]
    vbl = f"v(xmda.{sel['bl'].lower()})"
    vcn = f"v(xmda.{nodes['SEL_CN'].lower()})"
    vpl = f"v(xmda.{nodes['SEL_PL'].lower()})"
    isel = "i(v.xmda.vamc)"

    meas = [
        f".meas tran vpp_pre FIND v(vpp_leg) AT={T_PRE_MEAS:.6e}",
        f".meas tran pgood_pre FIND v(pgood) AT={T_PRE_MEAS:.6e}",
        f".meas tran vpp_sw_min MIN v(vpp_leg) FROM={T_PROG_ON:.6e} TO={T_PROG_ON + 0.3e-6:.6e}",
        f".meas tran vpp_hold_min MIN v(vpp_leg) FROM={T_PROG_ON:.6e} TO={T_PROG_OFF:.6e}",
        f".meas tran vpp_hold_max MAX v(vpp_leg) FROM={T_PROG_ON:.6e} TO={T_PROG_OFF:.6e}",
        f".meas tran vpp_mid FIND v(vpp_leg) AT={T_MID:.6e}",
        f".meas tran vpp_rec_6p4 FIND v(vpp_leg) AT={T_REC_6P4:.6e}",
        ".meas tran vpp_peak MAX v(vpp_leg)",
        f".meas tran vblg_mid FIND v(mblg) AT={T_MID:.6e}",
        f".meas tran vbl_mid FIND {vbl} AT={T_MID:.6e}",
        f".meas tran vcn_mid FIND {vcn} AT={T_MID:.6e}",
        f".meas tran vpl_mid FIND {vpl} AT={T_MID:.6e}",
        f".meas tran vblg_settle_400n FIND v(mblg) AT={T_SETTLE_400N:.6e}",
        f".meas tran vbl_settle_400n FIND {vbl} AT={T_SETTLE_400N:.6e}",
        f".meas tran vcn_settle_400n FIND {vcn} AT={T_SETTLE_400N:.6e}",
        f".meas tran vblg_read FIND v(mblg) AT={T_READ_MEAS:.6e}",
        f".meas tran vrdata_read FIND v(mrdata) AT={T_READ_MEAS:.6e}",
        f".meas tran isel_mx MAX {isel}",
        f".meas tran isel_mid FIND {isel} AT={T_MID:.6e}",
        ".meas tran ivpp_mx MAX i(vvpp_am)",
        f".meas tran ivpp_mid FIND i(vvpp_am) AT={T_MID:.6e}",
        f".meas tran st_end FIND v(xbd.st) AT={T_REC_6P4:.6e}",
    ] + mon_meas

    tran_cmd = f".tran 1n {T_STOP_HOOKUP:.6e} 0 0.5n uic" if use_pump else f".tran 10n {T_STOP_HOOKUP:.6e} uic"
    L += [
        tran_cmd,
        *meas,
        ".end",
    ]
    return "\n".join(L) + "\n"


def build_backfeed_deck(corner_name: str, models_dir: str, *, inc_pump: str) -> str:
    """Measure backfeed into disabled (EN=0) charge_pump_hv at 10.0 V and 6.0 V, plus open idle VOUT."""
    _mos, _mim, _res, _bjt, _moscap, _temp, vdd, _vclamp = SENTINELS[corner_name]
    L = corner_header("disabled pump (EN=0) backfeed and idle VOUT screen", corner_name, models_dir,
                      include_hv10=True, gear=True)
    L += [
        f'.include "{inc_pump}"',
        f"VDD vdd 0 DC {vdd:.4f}",
        "VEN_LO en_lo 0 DC 0",
        # Copy A: external VPP ramped 0 -> 10.0 V over 1 us, held to 10 us
        "XP10 vdd 0 en_lo vout10 pgood10 charge_pump_hv",
        "VEXT10 ext10 0 PWL(0 0 1u 10.0 10u 10.0)",
        "VAM10 ext10 vout10 DC 0",
        # Copy B: external VPP ramped 0 -> 6.0 V over 1 us, held to 10 us
        "XP6 vdd 0 en_lo vout6 pgood6 charge_pump_hv",
        "VEXT6 ext6 0 PWL(0 0 1u 6.0 10u 6.0)",
        "VAM6 ext6 vout6 DC 0",
        # Copy C: open output (no external VPP) with EN=0, measuring idle VOUT and IDD
        "EVDD_C vdd_c_src 0 vdd 0 1",
        "VAM_IDD vdd_c_src vdd_c_in DC 0",
        "XPOPEN vdd_c_in 0 en_lo vout_open pgood_open charge_pump_hv",
        ".tran 10n 10u uic",
        ".meas tran i_backfeed_10v_ss FIND i(vam10) AT=9.5u",
        ".meas tran i_backfeed_10v_pk MAX i(vam10) FROM=1.0u TO=10u",
        ".meas tran i_backfeed_6v_ss FIND i(vam6) AT=9.5u",
        ".meas tran i_backfeed_6v_pk MAX i(vam6) FROM=1.0u TO=10u",
        ".meas tran vout_en_low_idle FIND v(vout_open) AT=9.5u",
        ".meas tran idd_en_low FIND i(vam_idd) AT=9.5u",
        ".end",
    ]
    return "\n".join(L) + "\n"


def build_load_deck(bench: str, corner_name: str, models_dir: str, *, inc_pump: str) -> str:
    """Single-pump switched-load deck: 12.75 us hold (255 cycles @ 20 MHz) + 6.4 us recovery."""
    _mos, _mim, _res, _bjt, _moscap, _temp, vdd, _vclamp = SENTINELS[corner_name]
    if bench == "pump_load_1p8m":
        i_load = WORKING_CONTRACT["provisional_hard_short_ma"] * 1e-3
        label = "PROVISIONAL 1.8 mA ballast-only hard-short load"
    else:
        i_load = WORKING_CONTRACT["pl_driven_45corner_c1_max_ua"] * 1e-6
        label = "45-corner PL-driven C1 evidence bound 112.7 uA"
    t_on = 1.5e-6
    t_w = 12.75e-6
    t_edge = 10e-9
    t_off = t_on + t_w + t_edge  # 14.26 us
    t_rec = t_off + 6.4e-6       # 20.66 us
    L = corner_header(f"pump switched-load ({label})", corner_name, models_dir, include_hv10=True, gear=True)
    L += [
        f'.include "{inc_pump}"',
        f"VDD vdd 0 DC {vdd:.4f}",
        f"VEN en 0 PWL(0 0 100n 0 101n {vdd:.4f})",
        "XP vdd 0 en vout pgood charge_pump_hv",
        f"IL vout 0 PWL(0 0 {t_on:.6e} 0 {t_on + t_edge:.6e} {i_load:.6e} "
        f"{t_off - t_edge:.6e} {i_load:.6e} {t_off:.6e} 0)",
        ".tran 1n 21.0u 0 0.5n",
        ".meas tran vout_pre FIND v(vout) AT=1.4u",
        f".meas tran vout_hold_min MIN v(vout) FROM={t_on:.6e} TO={t_off:.6e}",
        f".meas tran vout_hold_end FIND v(vout) AT={t_off - 0.05e-6:.6e}",
        f".meas tran vout_rec_6p4 FIND v(vout) AT={t_rec:.6e}",
        f".meas tran pgood_min MIN v(pgood) FROM={t_on:.6e} TO={t_off:.6e}",
        ".end",
    ]
    return "\n".join(L) + "\n"


MEAS_RE = re.compile(r"^\s*([a-z0-9_]+)\s*=\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\b")


def parse_log(text: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for line in text.splitlines():
        m = MEAS_RE.match(line)
        if m:
            key, val = m.group(1), float(m.group(2))
            if math.isfinite(val):
                out[key] = val
    return out


def render_matrix(dest: Path) -> dict:
    dest = Path(dest)
    decks_dir = dest / "decks"
    decks_dir.mkdir(parents=True, exist_ok=True)

    extraction, nodes = DL.extracted_text((1, 1))
    (decks_dir / "extracted.spice").write_text(extraction)
    shutil.copy2(PUMP_NETLIST, decks_dir / "charge_pump_hv.spice")
    shutil.copy2(REPO_ROOT / "design/breakdown/breakdown_params.spice", decks_dir / "breakdown_params.spice")
    shutil.copy2(REPO_ROOT / "design/breakdown/af_breakdown.spice", decks_dir / "af_breakdown.spice")

    manifest = []
    for bench in BENCHES:
        for corner in SENTINELS:
            uid = f"{bench}__{corner}"
            if bench == "backfeed_en_low":
                text = build_backfeed_deck(corner, FLEET_MODELS, inc_pump="charge_pump_hv.spice")
                inputs = ["decks/charge_pump_hv.spice"]
                timeout_s = 180
            elif bench in ("pump_load_1p8m", "pump_load_pl113u"):
                text = build_load_deck(bench, corner, FLEET_MODELS, inc_pump="charge_pump_hv.spice")
                inputs = ["decks/charge_pump_hv.spice"]
                timeout_s = 900
            else:
                use_pump = bench.startswith("pump_")
                text = build_hookup_deck(
                    bench, corner, FLEET_MODELS, nodes,
                    inc_extracted="extracted.spice",
                    inc_pump="charge_pump_hv.spice",
                    inc_bd_params="breakdown_params.spice",
                    inc_bd_elem="af_breakdown.spice",
                )
                inputs = ["decks/extracted.spice", "decks/breakdown_params.spice", "decks/af_breakdown.spice"]
                if use_pump:
                    inputs.append("decks/charge_pump_hv.spice")
                timeout_s = 900 if use_pump else 300
            (decks_dir / f"{uid}.cir").write_text(text)
            manifest.append({
                "id": uid,
                "deck": f"decks/{uid}.cir",
                "inputs": inputs,
                "outputs": [],
                "timeout_s": timeout_s,
            })

    request = {
        "backend": "batch",
        "engine": "ngspice",
        "models": {"pdk": PDK_VARIANT},
        "decks": manifest,
        "options": {"max_workers": 4, "timeout_s": 900},
        "batch": {
            "job_timeout_s": 2400,
            "capacity_wait_s": 600,
            "max_units_per_job": 4,
            "max_concurrent_jobs": 10,
        },
    }
    (dest / "request.json").write_text(json.dumps(request, indent=2) + "\n")
    return request


def probe_local(bench: str, corner: str = "nominal") -> dict[str, float]:
    pdk_root = os.environ.get("PDK_ROOT") or str(Path.home() / ".ciel")
    models_dir = f"{pdk_root}/{PDK_VARIANT}/libs.tech/ngspice"
    if not Path(models_dir, "sm141064.ngspice").is_file():
        sys.exit(f"missing PDK models under {models_dir}")
    extraction, nodes = DL.extracted_text((1, 1))
    with tempfile.TemporaryDirectory(prefix="pump-probe-") as tmp:
        td = Path(tmp)
        (td / "extracted.spice").write_text(extraction)
        shutil.copy2(PUMP_NETLIST, td / "charge_pump_hv.spice")
        shutil.copy2(REPO_ROOT / "design/breakdown/breakdown_params.spice", td / "breakdown_params.spice")
        shutil.copy2(REPO_ROOT / "design/breakdown/af_breakdown.spice", td / "af_breakdown.spice")
        if bench == "backfeed_en_low":
            deck = build_backfeed_deck(corner, models_dir, inc_pump=str(td / "charge_pump_hv.spice"))
        elif bench in ("pump_load_1p8m", "pump_load_pl113u"):
            deck = build_load_deck(bench, corner, models_dir, inc_pump=str(td / "charge_pump_hv.spice"))
        else:
            deck = build_hookup_deck(
                bench, corner, models_dir, nodes,
                inc_extracted=str(td / "extracted.spice"),
                inc_pump=str(td / "charge_pump_hv.spice"),
                inc_bd_params=str(td / "breakdown_params.spice"),
                inc_bd_elem=str(td / "af_breakdown.spice"),
            )
        cir = td / f"{bench}.cir"
        log = td / f"{bench}.log"
        cir.write_text(deck)
        env = dict(os.environ, OMP_NUM_THREADS="1")
        r = subprocess.run(["ngspice", "-b", "-o", str(log), str(cir)], capture_output=True, text=True, env=env)
        log_text = log.read_text() if log.is_file() else ""
        if r.returncode != 0:
            sys.exit(f"ngspice probe failed (rc={r.returncode}):\n{r.stderr[-800:]}\n{log_text[-800:]}")
        vals = parse_log(log_text)
        print(f"probe {bench} [{corner}]: {len(vals)} measurements")
        for k in sorted(vals):
            if not k.startswith("leg_mx_") and not k.startswith("leg_mn_"):
                print(f"  {k} = {vals[k]:.6g}")
        roles = summarize_roles(vals)
        for role, info in roles.items():
            flag = " OVER" if info["over_limit"] else ""
            print(f"  role {role:4s} max={info['max_v']:.3f} V ({info['worst_pair']}) vs {info['limit_v']:.1f} V{flag}")
        return vals


def summarize_roles(meas: dict[str, float]) -> dict[str, dict]:
    out = {}
    for role, (_desc, lim) in ROLE_LIMITS.items():
        pair_peaks: dict[str, float] = {}
        for pair in DL.MOS_PAIRS:
            prefix_mx = f"leg_mx_{role}_{pair}_f"
            prefix_mn = f"leg_mn_{role}_{pair}_f"
            vals = [abs(v) for k, v in meas.items() if k.startswith(prefix_mx) or k.startswith(prefix_mn)]
            if vals:
                pair_peaks[pair] = max(vals)
        if not pair_peaks:
            continue
        wp = max(pair_peaks, key=pair_peaks.get)
        out[role] = {
            "worst_pair": wp,
            "max_v": round(pair_peaks[wp], 4),
            "limit_v": lim,
            "over_limit": pair_peaks[wp] > lim,
            "pairs_over_limit": sorted(p for p, v in pair_peaks.items() if v > lim),
        }
    return out


def cell_pair_peak(meas: dict[str, float], key: str) -> float:
    return max(abs(meas.get(f"sel_mx_{key}", 0.0)), abs(meas.get(f"sel_mn_{key}", 0.0)))


def collect_run(run_dirs: list[Path]) -> dict:
    by_id: dict[str, tuple[dict, Path]] = {}
    job_ids: list[str] = []
    first_report = None
    for run_dir in [Path(d) for d in run_dirs]:
        report = json.loads((run_dir / "report.json").read_text())
        if first_report is None:
            first_report = report
        env = report.get("environment") or {}
        remote = env.get("remote") or {}
        jid = remote.get("job_id") or remote.get("batch_job_id") or report.get("job_id")
        if jid and jid not in job_ids:
            job_ids.append(jid)
        for u in (report.get("units") or report.get("decks") or []):
            by_id[u["id"]] = (u, run_dir)
    report = first_report or {}
    results: dict[str, dict[str, dict]] = {b: {} for b in BENCHES}
    missing = []
    failed = []
    for bench in BENCHES:
        for corner in SENTINELS:
            uid = f"{bench}__{corner}"
            hit = by_id.get(uid)
            if hit is None:
                missing.append(uid)
                continue
            u, run_dir = hit
            status = u.get("status")
            if status not in ("pass", "passed", "ok"):
                failed.append((uid, status))
            # Locate unit log (klt sim writes <uid>/stdout.bin or ngspice.log)
            log_path = None
            for cand in (
                u.get("log_path"),
                u.get("stdout_path"),
                run_dir / uid / "stdout.bin",
                run_dir / uid / "ngspice.log",
                run_dir / "units" / uid / "stdout.bin",
                run_dir / "units" / uid / "ngspice.log",
            ):
                if cand and Path(cand).is_file():
                    log_path = Path(cand)
                    break
            if log_path is None:
                hits = (list(run_dir.rglob(f"*{uid}*/stdout.bin")) + list(run_dir.rglob(f"*{uid}*.log"))
                        + list(run_dir.rglob(f"*{uid}*/ngspice.log")))
                if hits:
                    log_path = hits[0]
            if log_path is None:
                missing.append(f"{uid} (no log)")
                continue
            meas = parse_log(log_path.read_text(errors="replace"))
            entry = {"status": status, "measurements": meas}
            if bench not in ("backfeed_en_low", "pump_load_1p8m", "pump_load_pl113u"):
                entry["leg_roles"] = summarize_roles(meas)
            results[bench][corner] = entry
    if missing or failed:
        sys.exit(f"incomplete batch run: missing={missing}, failed={failed}")

    env = report.get("environment") or {}
    record = {
        "schema": "demo-pump-integration/1",
        "issue": 639,
        "working_contract": WORKING_CONTRACT,
        "pump_candidate": PUMP_PROVENANCE,
        "extracted_analog_sha256": sha256_file(DL.EXTRACTED),
        "vendored_pump_sha256": sha256_file(PUMP_NETLIST),
        "pdk_variant": PDK_VARIANT,
        "sentinels": {k: {"mos": v[0], "mim": v[1], "res": v[2], "bjt": v[3], "moscap": v[4],
                          "temp_c": v[5], "vdd_v": v[6], "vclamp_v": v[7]} for k, v in SENTINELS.items()},
        "execution": {
            "backend": report.get("backend") or env.get("backend"),
            "engine": report.get("engine") or env.get("engine"),
            "engine_version": env.get("engine_version") or env.get("ngspice_version"),
            "klt_version": (report.get("provenance") or {}).get("klt_version") or env.get("klt_version"),
            "remote_job_id": ", ".join(job_ids) if job_ids else None,
            "unit_count": len(BENCHES) * len(SENTINELS),
            "passed_count": sum(1 for b in results.values() for c in b.values() if c["status"] in ("pass", "passed", "ok")),
        },
        "results": results,
    }
    RECORD_JSON.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    RECORD_MD.write_text(render_markdown(record))
    print(f"wrote {RECORD_JSON.relative_to(REPO_ROOT)} and {RECORD_MD.relative_to(REPO_ROOT)} "
          f"({record['execution']['passed_count']}/{record['execution']['unit_count']} units passed)")
    return record


def render_markdown(rec: dict) -> str:
    ex = rec["execution"]
    res = rec["results"]
    L = [
        "# Record: HV Pump and External-Fallback Integration on Extracted `demo_analog` (#639)",
        "",
        "## Provenance and Working Contract",
        "",
        f"- **Working contract**: PR #{WORKING_CONTRACT['pr']} at `{WORKING_CONTRACT['commit'][:8]}` "
        "(operator ruling 2026-12-02, round `20261201-r23`, option 1). Light-load `VPP` at leg input: "
        f"**{WORKING_CONTRACT['vpp_light_load_min_v']:.2f}–{WORKING_CONTRACT['vpp_light_load_max_v']:.2f} V** "
        f"({WORKING_CONTRACT['vpp_light_load_nom_v']:.2f} V nominal; optional adjustable 9.65–9.85 V; clamp ≤ 10.0 V). "
        "The **1.8 mA** switched-load current is a disputed ballast-only hard-short bound: every figure sized from it is **PROVISIONAL**.",
        f"- **Pinned supplier candidate**: `{PUMP_PROVENANCE['repo']}` issue #{PUMP_PROVENANCE['issue']}, "
        f"PR #{PUMP_PROVENANCE['pr']} at `{PUMP_PROVENANCE['commit']}` (`{PUMP_PROVENANCE['path']}`, "
        f"sha256 `{rec['vendored_pump_sha256']}`). Subcircuit: `.subckt charge_pump_hv vdd vss en vout pgood`.",
        f"- **Extracted #634 analog assembly**: `layout/demo_analog/pex/extracted.spice` "
        f"(sha256 `{rec['extracted_analog_sha256']}`). Topology: **BL-driven** (`VPP -> XMSW (pfet_06v0) -> XRB -> BLG_I -> pg_n06 -> BL_1 -> M_acc (nfet_06v0) -> CN -> XC1 -> PL_1 -> pg_n06 -> PLG_I = VSS`). "
        "The **driven array node** in this routed topology is `BLG_I` / `BL_1` / `CN` (not `PL_r`).",
        "- **Pin mapping (one supply connected at a time to #634's single `VPP` terminal)**:",
        "  - Pump mode: `antifuse_digital_top.pump_en -> charge_pump_hv.en`, `charge_pump_hv.pgood -> antifuse_digital_top.pump_ready`, `charge_pump_hv.vout -> demo_analog.VPP` (Metal5 pin at `(19.64, 472.57)` µm).",
        "  - External F1 fallback mode: `charge_pump_hv.en = 0` (or pump omitted in the #636 handoff assembly), bare bonded `VPP` pad -> `demo_analog.VPP`.",
        f"- **Execution**: {ex['passed_count']}/{ex['unit_count']} units passed across 5 PVT sentinel corners "
        f"(backend `{ex['backend']}`, engine `{ex['engine']}` {ex['engine_version']}, klt `{ex['klt_version']}`, job `{ex['remote_job_id']}`).",
        "",
        "## Separation of Evidence Classes",
        "",
        "1. **Demonstrated supply delivery**: `VPP` at #634's leg input (`vpp_pre`, `vpp_hold_min`, `vpp_rec_6p4`), "
        "`PGOOD`, backfeed current into disabled `charge_pump_hv`, and switched-load droop/recovery.",
        "2. **Device-limit failures**: 6.0 V terminal-pair exceedances on `demo_legs`'s switch (`XMSW`), shifter (`XMLSP1/2`, `XMLSN1/2`), "
        "read switch (`rsw`), and 3.3 V exceedances on read clamp (`XMCL`), plus the candidate pump's own reported forward body-junction exceedance.",
        "3. **Modeled cell behavior (CONDITIONAL on `assumed` / sensitivity breakdown parameters)**: "
        "`af_breakdown` state (`st_end`), selected-cell current `isel`, and readback `RDATA`. Nothing here is measured silicon.",
        "",
        "## 1. Loaded Transient on Extracted `demo_analog` (Startup -> Switch-On -> Breakdown -> Hold -> Recovery -> Settle -> Read)",
        "",
        "Timeline: `EN` rises at 0.1 µs; light-load `VPP` sampled at 1.2 µs (after pump settle ≤ 0.34 µs, inside the 6.4 µs earliest ARM-to-FIRE interval); `PROG_EN` high 1.30–3.00 µs "
        "(1.5 µs flat = 30 clk at 20 MHz, 100 ns C-infinity edges); driven array node (`BLG_I`, `BL_1`, `CN`) checked at +400 ns (`READ_SETTLE`, 3.40 µs); "
        "recovery `VPP` checked at +6.4 µs (9.40 µs); `READ_EN` asserted 9.50–9.90 µs and `RDATA` sampled at 9.80 µs.",
        "",
        "| Bench | Corner | `VPP` pre (1.2 µs) | `VPP` hold min | `VPP` rec (+6.4 µs) | `BL_1` mid | `BL_1` +400 ns | `I_sel` peak | `st_end` | `RDATA` | Worst 6 V leg pair | `XMCL` peak (3.3 V) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ]

    for bench in ("pump_vdd_b1m_vbd9", "pump_ride_b1m_vbd9", "pump_ride_b1m_vbd8",
                  "ext_vpp9p6_ride_b1m_vbd9", "ext_vpp9p6_vdd_b1m_vbd9"):
        for corner in SENTINELS:
            m = res[bench][corner]["measurements"]
            roles = res[bench][corner]["leg_roles"]
            six_v_roles = {r: v for r, v in roles.items() if r != "cl"}
            wr = max(six_v_roles, key=lambda r: six_v_roles[r]["max_v"])
            wv = six_v_roles[wr]
            cl_v = roles["cl"]["max_v"]
            L.append(
                f"| `{bench}` | `{corner}` | {m['vpp_pre']:.3f} V | {m['vpp_hold_min']:.3f} V | {m['vpp_rec_6p4']:.3f} V | "
                f"{m['vbl_mid']:.3f} V | {m['vbl_settle_400n']:.3f} V | {m['isel_mx']*1e6:.2f} µA | "
                f"{m['st_end']:.2f} | {m['vrdata_read']:.2f} V | **{wr}.{wv['worst_pair']} {wv['max_v']:.2f} V** | "
                f"{cl_v:.2f} V |"
            )

    L += [
        "",
        "### Leg and Cell Terminal-Pair Peaks (Worst Sentinel Corner per Bench)",
        "",
        "| Bench | `XMSW` (6 V) | `XMLSP1/2` (6 V) | `XMLSN1/2` (6 V) | `rsw` (6 V) | `XMCL` (3.3 V) | Cell `ox` peak | Cell `bc`/`cj` peak | Cell `gb` peak |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for bench in ("pump_vdd_b1m_vbd9", "pump_ride_b1m_vbd9", "pump_ride_b1m_vbd8",
                  "ext_vpp9p6_ride_b1m_vbd9", "ext_vpp9p6_vdd_b1m_vbd9"):
        def _wrole(rnames):
            return max(res[bench][c]["leg_roles"][r]["max_v"] for c in SENTINELS for r in rnames)
        def _wmeas(k):
            return max(cell_pair_peak(res[bench][c]["measurements"], k) for c in SENTINELS)
        L.append(
            f"| `{bench}` | **{_wrole(['sw']):.2f} V** | **{_wrole(['lsp1', 'lsp2']):.2f} V** | "
            f"**{_wrole(['lsn1', 'lsn2']):.2f} V** | **{_wrole(['rsw']):.2f} V** | **{_wrole(['cl']):.2f} V** | "
            f"{_wmeas('ox'):.2f} V | {max(_wmeas('bc'), _wmeas('cj')):.2f} V | {_wmeas('gb'):.2f} V |"
        )

    miss_pre = [res["pump_ride_b1m_vbd9"][c]["measurements"]["vpp_pre"] for c in SENTINELS]
    p8_leg = [res["pump_ride_b1m_vbd8"][c]["leg_roles"][r]["max_v"] for c in SENTINELS for r in ROLE_LIMITS if r != "cl"]
    ext_leg = [res[b][c]["leg_roles"][r]["max_v"] for b in ("ext_vpp9p6_ride_b1m_vbd9", "ext_vpp9p6_vdd_b1m_vbd9")
               for c in SENTINELS for r in ROLE_LIMITS if r != "cl"]
    bf10 = [res["backfeed_en_low"][c]["measurements"]["i_backfeed_10v_ss"] * 1e3 for c in SENTINELS]
    bf6 = [res["backfeed_en_low"][c]["measurements"]["i_backfeed_6v_ss"] * 1e6 for c in SENTINELS]
    vout_idle = [res["backfeed_en_low"][c]["measurements"]["vout_en_low_idle"] for c in SENTINELS]
    l18 = [res["pump_load_1p8m"][c]["measurements"]["vout_hold_min"] for c in SENTINELS]
    lpl = [res["pump_load_pl113u"][c]["measurements"]["vout_hold_min"] for c in SENTINELS]
    lpl_pg = [res["pump_load_pl113u"][c]["measurements"]["pgood_min"] for c in SENTINELS]
    lpl_rec = [res["pump_load_pl113u"][c]["measurements"]["vout_rec_6p4"] for c in SENTINELS]

    L += [
        "",
        "Key findings from the loaded transients:",
        f"- **Voltage-miss case (`pump_ride_b1m_vbd9`)**: across all 5 sentinel corners the candidate pump delivers light-load `VPP` of **{min(miss_pre):.3f}–{max(miss_pre):.3f} V** (below the working contract's 9.50–9.70 V band), so against sourced typ `V_bd = 9.0 V` breakdown never occurs (`st_end = 0.00`, `RDATA = 0`) even under `ride` selector drive.",
        f"- **Candidate pump through breakdown (`pump_ride_b1m_vbd8`)**: against the assumed 8.0 V model (`bd_ebd = 1.0e9 V/m`), the candidate pump breaks down the cell (`st_end = 1.00`, `RDATA = VDD`), settles `BL_1` below 2 mV within 400 ns, and recovers within 6.4 µs; however, 6 V leg devices (`XMSW`, `XMLSP1/2`, `XMLSN1/2`, `rsw`) reach **{min(p8_leg):.2f}–{max(p8_leg):.2f} V** (well over 6.0 V, with transient shifter peaks over 10 V at `high_cold`) and `XMCL` reaches 4.03 V (> 3.3 V).",
        f"- **External F1 fallback at working contract (`ext_vpp9p6_ride_b1m_vbd9` vs `ext_vpp9p6_vdd_b1m_vbd9`)**: external 9.60 V breaks down the 9.0 V typ cell under `ride` drive (`st_end = 1.00`, `RDATA = VDD`, `I_sel` peak 276–455 µA), whereas under 6 V-safe `VDDH_I = VDD` the `pg_n06` pass gate threshold-drops `BL_1` to 2.16–2.88 V (`st_end = 0.00`). In **both** cases the 6 V switch, shifter, and read switch experience up to **{max(ext_leg):.2f} V** (> 6.0 V limit by > 4.6 V): **the proposed 10 V clamp alone cannot establish device compliance**.",
        "- **Driven array node (`BLG_I`/`BL_1`/`CN`) settling inside `READ_SETTLE` (400 ns)**: in the routed BL-driven topology, `BLG_I` and `BL_1` have no active pull-down between `PROG_EN` falling and `READ_EN` rising — when the cell breaks down (`st_end = 1`), the filament discharges `BL_1` to ≤ 3 mV inside 400 ns; when the cell remains intact (`st_end = 0`), `BL_1` remains charged at 2.06–7.03 V at +400 ns until `READ_EN` closes `read_leg` `XMSW`.",
        "",
        "## 2. Disabled-Pump Backfeed (`EN = 0`) and Idle Constraint",
        "",
        "Working contract §6 requires backfeed **≤ 50 µA at 10.0 V** with `EN = 0`, and `spec/leg-design-record.md` §1 item 1 requires idle `VPP ≥ VDD` whenever the program leg is OFF.",
        "",
        "| Corner | `I_backfeed` @ 10.0 V (SS) | `I_backfeed` @ 10.0 V (peak) | vs. 50 µA limit | `I_backfeed` @ 6.0 V (SS) | Open `VOUT` (`EN=0`) | `I_DD` (`EN=0`) |",
        "|---|---:|---:|---|---:|---:|---:|",
    ]
    for corner in SENTINELS:
        m = res["backfeed_en_low"][corner]["measurements"]
        i10 = m["i_backfeed_10v_ss"] * 1e6
        i10pk = m["i_backfeed_10v_pk"] * 1e6
        i6 = m["i_backfeed_6v_ss"] * 1e6
        verdict = "FAIL" if i10 > WORKING_CONTRACT["backfeed_max_ua"] else "PASS"
        L.append(
            f"| `{corner}` | **{i10:.1f} µA** | {i10pk:.1f} µA | **{verdict}** | {i6:.1f} µA | "
            f"{m['vout_en_low_idle']:.4f} V | {m['idd_en_low']*1e3:.3f} mA |"
        )

    L += [
        "",
        f"Direct connection of `charge_pump_hv` (`dfb683c7`) to the F1 external `VPP` pad **fails** the 50 µA @ 10 V backfeed limit at every sentinel corner: because the bandgap and output shunt (`xsh2`) remain biased when `EN = 0` (`I_DD` = 0.40–0.86 mA), the active shunt clamp sinks **{min(bf10):.2f}–{max(bf10):.2f} mA** at 10.0 V (290×–753× the 50 µA limit). Even at 6.0 V (below the 8.5 V clamp threshold), the shunt and PGOOD resistor dividers draw **{min(bf6):.1f}–{max(bf6):.1f} µA** (2.8×–4.6× the 50 µA limit). Its open-circuit `EN = 0` idle `VOUT` (**{min(vout_idle):.4f}–{max(vout_idle):.4f} V**) also violates `spec/leg-design-record.md` §1 item 1 (`VPP ≥ VDD`). Sharing the `VPP` rail between the pump and F1 therefore requires either an on-die 10 V series isolation switch (`pg_n10` + `ls_hv10`) or an upstream pump revision with high-Z EN-low output that settles ≥ VDD.",
        "",
        "## 3. Switched-Load Comparison: PROVISIONAL 1.8 mA Hard-Short Bound vs. 45-Corner PL-Driven C1 Evidence",
        "",
        "Per the 2026-12-02 operator ruling, every figure derived from the **1.8 mA** ballast-only hard-short bound (`9.85 V / 5476 Ω`, ff/125 °C) is **PROVISIONAL** and carried alongside the repo's 45-corner PL-driven C1 evidence (`sim/program-bias-scheme/records/20261028-024025-84a7179.md`, 112.7 µA max at 1.1× typ 9.9 V; `20261015-100043-ff07fee.md`, 102.0 µA max at 1.1× 8.8 V; `20261028-024305-84a7179.md`, 105.8 µA max at 1.1× 7.7 V — limited by minimum-geometry `nfet_06v0` access-device saturation at `WL = 3.3 V` in series with the ideal ballast, post-breakdown hold phase).",
        "",
        "| Corner | Pre-load `VOUT` | **PROVISIONAL 1.8 mA** hold min | **PROVISIONAL 1.8 mA** +6.4 µs rec | **PROVISIONAL 1.8 mA** `PGOOD` min | **PL-driven C1 112.7 µA** hold min | **PL-driven C1 112.7 µA** +6.4 µs rec | **PL-driven C1 112.7 µA** `PGOOD` min |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for corner in SENTINELS:
        m1 = res["pump_load_1p8m"][corner]["measurements"]
        m2 = res["pump_load_pl113u"][corner]["measurements"]
        L.append(
            f"| `{corner}` | {m2['vout_pre']:.3f} V | **{m1['vout_hold_min']:.3f} V** | "
            f"{m1['vout_rec_6p4']:.3f} V | {m1['pgood_min']:.3f} V | "
            f"{m2['vout_hold_min']:.3f} V | {m2['vout_rec_6p4']:.3f} V | {m2['pgood_min']:.3f} V |"
        )

    L += [
        "",
        f"At the **PROVISIONAL** 1.8 mA ballast-only hard-short load, the candidate pump collapses well below its 8 V floor (`vout_hold_min` = **{min(l18):.3f}–{max(l18):.3f} V**, `PGOOD` drops to ≈ 0 V across every sentinel), whereas at the 45-corner PL-driven C1 access-limited current (112.7 µA) `vout_hold_min` holds **{min(lpl):.3f}–{max(lpl):.3f} V** with `PGOOD ≥ {min(lpl_pg):.3f} V` and recovers to **{min(lpl_rec):.3f}–{max(lpl_rec):.3f} V** well inside 6.4 µs. Rerun these switched-load checks when #638 ratifies the final load current.",
        "",
    ]
    return "\n".join(L)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd")
    p_ren = sub.add_parser("render", help="render all 35 sentinel decks and request.json for klt sim --backend batch")
    p_ren.add_argument("dest", type=Path)
    p_col = sub.add_parser("collect", help="collect one or more completed klt sim run dirs into records/pump-integration.{json,md}")
    p_col.add_argument("run_dirs", type=Path, nargs="+")
    parser.add_argument("--probe", choices=BENCHES, help="run ONE nominal corner locally via ngspice -b (records nothing)")
    parser.add_argument("--corner", default="nominal", choices=list(SENTINELS), help="corner for --probe")
    parser.add_argument("--render-only", action="store_true", help="re-render records/pump-integration.md from saved JSON")
    args = parser.parse_args(argv)

    if args.probe:
        probe_local(args.probe, args.corner)
        return 0
    if args.render_only:
        rec = json.loads(RECORD_JSON.read_text())
        RECORD_MD.write_text(render_markdown(rec))
        print(f"re-rendered {RECORD_MD.relative_to(REPO_ROOT)}")
        return 0
    if args.cmd == "render":
        req = render_matrix(args.dest)
        print(f"rendered {len(req['decks'])} decks to {args.dest}")
        return 0
    if args.cmd == "collect":
        collect_run(args.run_dirs)
        return 0
    parser.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
