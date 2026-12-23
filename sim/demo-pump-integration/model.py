#!/usr/bin/env python3
"""sim/demo-pump-integration model.py -- the experiment's shared library.

Bench constants and assumptions (the pinned pump candidate, the working
contract, the five PVT sentinel corners, the bench lists, the hookup transient
schedule, the breakdown parameters and the per-role device limits), the batch
log parser and the pure per-run analysis (``summarize_roles``,
``cell_pair_peak``). The SPICE deck and `klt sim` request builders live in the
sibling benches.py, the Markdown record renderer in render.py. The CLI entry
point is run_experiment.py, which loads this module (and benches.py, render.py)
via harness.modload and re-exports this surface, so consumers keep loading
run_experiment.py as the library. benches.py and render.py import one-way from
this module; nothing here imports them or the CLI.

stdlib only; the harness (sim/harness) and sim/demo-legs-post-layout are used
as libraries.
"""

from __future__ import annotations

import math
import re
import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

DL = sys.modules.get("sim_dl_model") or load_module(SIM_DIR / "demo-legs-post-layout" / "model.py", "sim_dl_model")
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

# Benches on the extracted demo_analog assembly (leg and cell monitors apply)
HOOKUP_BENCHES = (
    "pump_vdd_b1m_vbd9",
    "pump_ride_b1m_vbd9",
    "pump_ride_b1m_vbd8",
    "ext_vpp9p6_ride_b1m_vbd9",
    "ext_vpp9p6_vdd_b1m_vbd9",
)
# Benches on the standalone pump with a switched load
LOAD_BENCHES = ("pump_load_1p8m", "pump_load_pl113u")
BENCHES = (*HOOKUP_BENCHES, "backfeed_en_low", *LOAD_BENCHES)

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

T_CLK_20MHZ = 50e-9
T_LOAD_START = 1.5e-6
T_LOAD_EDGE = 10e-9
T_LOAD_PLATEAU = 12.74e-6
T_LOAD_END = T_LOAD_START + T_LOAD_EDGE + T_LOAD_PLATEAU + T_LOAD_EDGE
T_LOAD_REC = T_LOAD_END + WORKING_CONTRACT["recovery_us"] * 1e-6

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

GATE_PAIRS = frozenset(("gd", "gs", "gb"))
PAIR_NAME = {
    "ds": "drain-to-source", "gs": "gate-to-source", "gd": "gate-to-drain",
    "gb": "gate-to-bulk", "db": "drain-to-bulk", "sb": "source-to-bulk",
}

MEAS_RE = re.compile(r"^\s*([a-z0-9_]+)\s*=\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)\b")


def sha256_file(path: Path) -> str:
    return CB.sha256(path)


def parse_log(text: str) -> dict[str, float]:
    out: dict[str, float] = {}
    for line in text.splitlines():
        m = MEAS_RE.match(line)
        if m:
            key, val = m.group(1), float(m.group(2))
            if math.isfinite(val):
                out[key] = val
    return out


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
    return max(abs(meas[f"sel_mx_{key}"]), abs(meas[f"sel_mn_{key}"]))
