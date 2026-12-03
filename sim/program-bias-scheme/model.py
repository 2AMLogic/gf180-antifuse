#!/usr/bin/env python3
"""sim/program-bias-scheme model.py -- the experiment's shared library.

Bench and drive constants (the legacy PL-driven benches, the Candidate 3
gate/well-drive schemes), the SPICE deck-body and ``klt sim`` request
builders, and the per-level summary statistics, everything reusing
sim/cell-breakdown-model as a library so the stimulus levels, the 45-corner
grid and the assumed breakdown parameters are identical by construction; the
report decoding (collect) and the saved-report loader (results_from_reports,
behind load_saved) are that module's too. The CLI entry point is
run_experiment.py, which loads this module (and render.py) via
harness.modload and re-exports this surface, so consumers keep loading
run_experiment.py as the library. render.py imports one-way from this
module; nothing here imports render.py or the CLI.
"""

from __future__ import annotations

import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent
CB_DIR = SIM_DIR / "cell-breakdown-model"

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

# sim/cell-breakdown-model's CLI facade, loaded under the fixed unique name
# every downstream driver of it in sim/ uses (never a bare `import`, which
# under python3 -I has no script dir on sys.path and would collide in
# sys.modules between experiments).
CB = load_module(CB_DIR / "run_experiment.py", "sim_cb_lib")
CHAR = CB.CHAR

# Existing BL-driven fleet records (cell-breakdown-model, C-infinity edges,
# "progc" = BL-driven program leg), per candidate.
EXISTING_PROGC = {1: "20261014-001717-86afd07", 2: "20261014-001720-86afd07", 3: "20261014-001723-86afd07"}

LEGACY_BENCHES = ("plb_st", "plb_b1m", "plb_b1l", "plu_st")
# Candidate 3 gate/well-drive benches (#129): the PL-driven leg of `plb`, with the access device's
# gate (WL) and n-well tie (VB) levels set per scheme instead of the #62 "on" bias. Static levels
# [V], Candidate 3 only (PMOS access, rating 6 V); the pulse is the same signed PL level.
GWD_DRIVE = {
    "gwa": {"wl": -3.3, "vb": 0.0, "desc": "WL -3.3 V (the #62 on level), n-well tie lowered from +3.3 V to 0 V (the BL return level)"},
    "gwb": {"wl": -6.0, "vb": 0.0, "desc": "WL -6.0 V (stronger gate drive), n-well tie 0 V (the BL return level)"},
}
GWD_VARIANTS = ("st", "b1m", "b1l")
GWD_BENCHES = tuple(f"{s}_{v}" for s in GWD_DRIVE for v in GWD_VARIANTS)
BENCHES = LEGACY_BENCHES + GWD_BENCHES
BENCH_DESC = {
    "plb_st": "PL-driven through ballast, selected cell, stock cell (no breakdown element)",
    "plb_b1m": "PL-driven through ballast, selected cell, element enabled, median quantile (ubd=0.5)",
    "plb_b1l": f"PL-driven through ballast, selected cell, element enabled, low quantile (ubd={CB.UBD_LOW})",
    "plu_st": "PL pulse on an UNSELECTED stock cell (WL at OFF level, BL = 0 V, CN floating)",
}
_VAR_DESC = {"st": "stock cell (no breakdown element)", "b1m": "element enabled, median quantile (ubd=0.5)",
             "b1l": f"element enabled, low quantile (ubd={CB.UBD_LOW})"}
for _s, _d in GWD_DRIVE.items():
    for _v in GWD_VARIANTS:
        BENCH_DESC[f"{_s}_{_v}"] = f"gate/well drive `{_s}` ({_d['desc']}), {_VAR_DESC[_v]}"
ACCESS_PAIRS = CB.ACCESS_PAIRS
PAIR_LABEL = {k: f"{k}: {CB.TERMINAL_PAIRS[k][0].upper()}-{CB.TERMINAL_PAIRS[k][1].upper()}" for k in CB.TERMINAL_PAIRS}
TRIGC_KEY = "trigc_st"   # the #74 bench whose request (signed level on VAMP, 45 corners, tran uic) every bench here reuses
LEVELS = ["rated"] + [f"{f:g}x" for f in CB.TRIG_FRACTIONS]   # the stress levels, never merged


def off_level(cand) -> float:
    """WL level that holds the access device OFF with BL = 0 V: the bulk
    level (0 V for the NMOS candidates, the n-well tie for the PMOS one)."""
    return cand.vb


# ---------------------------------------------------------------------------
# Deck bodies
# ---------------------------------------------------------------------------


C_PL_SHUNT = 100e-15   # PLACEHOLDER plate-line shunt capacitance [F]


def body_pl(pdk, cand, defaults, body_dir: Path, lib_root: str, bench: str, params: dict):
    scheme, var = bench.split("_", 1)
    out = [CB.body_header(pdk, body_dir, f"Candidate {cand.n} {bench} (tran, #90)", cand, "trigger", lib_root)]
    out.append(f".param t1={CB.fmt(CB.TRIG_T1)} tr={CB.fmt(CB.TRIG_TR)} tw={CB.fmt(CB.TRIG_TW)}")
    out += CB.edge_lines("cinf")
    out.append("VAMP AMP 0 DC 0")                      # klt's supply axis sets this (signed level)
    out.append("BVPP VPP 0 V = 'v(amp)*v(sh)'")
    out.append(f"RBAL VPP PLM {CB.fmt(CB.prog_rballast(cand, params))}")
    out.append("VPLM PLM PL DC 0")                     # ammeter: program (return-side) current
    out.append("VBL BL 0 DC 0")                        # bit line at the 0 V return, through an ammeter
    if scheme in GWD_DRIVE:
        if cand.n != 3:
            raise ValueError(f"bench {bench} is defined for Candidate 3 only")
        wl, vb = GWD_DRIVE[scheme]["wl"], GWD_DRIVE[scheme]["vb"]
    else:
        wl = cand.moscap_wl_on if scheme == "plb" else off_level(cand)
        vb = cand.vb
    out.append(f"VWL WL 0 DC {CB.fmt(wl)}")
    out.append(f"VVB VB 0 DC {CB.fmt(vb)}")
    # Plate-line (pad / routing) shunt capacitance. Without it the ballasted PL node is a
    # high-impedance node that stalls the `uic` start of the moscap macro (timestep collapse at
    # -40 C and at the slow corner on the fleet; found in #90). 100 fF is a PLACEHOLDER.
    out.append(f"CPL PL 0 {CB.fmt(C_PL_SHUNT)}")
    ms: list[dict] = []
    CB.single_cell_probes(out, ms, cand, defaults, var, "ipl", "vplm")
    return "\n".join(out) + "\n", ms


def make_request(cand, pdk, ms: list[dict], params: dict) -> dict:
    # the PL-driven #74 request (signed level on VAMP, 45 corners, tran uic)
    return CB.make_request(TRIGC_KEY, cand, pdk, ms, params)


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------

# Every bench here is a one-cell transient whose corner id carries the signed PL level on
# VAMP -- the convention cell-breakdown-model's corner_key gives any PL-driven VAMP bench --
# so its report decoder names these corners as the #74 trigc decks' own.
collect = CB.collect


def load_saved(rid: str, base_dir: Path | None = None) -> dict:
    """This experiment's saved reports of `rid` (its BENCHES only), from `base_dir` or
    corners/<rid>/; a bench whose report.json carries corners is decoded, a failed submission
    (its submit-error.txt, whether or not klt also returned an error document) is a submit-error result."""
    return CB.results_from_reports(rid, benches=BENCHES,
                                   base_dir=Path(base_dir) if base_dir is not None else THIS_DIR / "corners" / rid)


def level_stats(cand, params, res, stim: str, rating: float) -> dict[str, dict]:
    """Per stress level (levels are never merged): `att` attempted corners, `ok` converged ones,
    `prog` how many of those programmed (st=1; None when no converged corner carries a state),
    `mx` the largest |V| of each access-device pair over the level's converged corners (the
    worst corner within the level; None when unmeasured), `over` the pairs whose extreme
    exceeds the rating, `in_rating` the converged corners with EVERY pair within the rating (a
    non-converged corner is never in rating), and `vlevel` the level's voltage. One calculation
    behind render.py's level_summary / gwd_verdict and compare_vbd.py's tables."""
    out = {}
    for h in LEVELS:
        cids = [c for c in res.values if CB.level_label(cand, params, stim, CB.corner_level(c)) == h]
        ok = [c for c in cids if res.outcome[c]["kind"] == "pass"]
        sts = [res.values[c].get("st") for c in ok]
        mx = {}
        for k in ACCESS_PAIRS:
            xs = [CB.abs_extreme(res.values[c], k) for c in ok]
            mx[k] = max((x for x in xs if x is not None), default=None)
        out[h] = {"att": len(cids), "ok": len(ok),
                  "prog": sum(1 for s in sts if s is not None and s > 0.5) if any(s is not None for s in sts) else None,
                  "mx": mx,
                  "over": [k for k, v in mx.items() if v is not None and v > rating],
                  "in_rating": sum(1 for c in ok if all(x is not None and x <= rating for x in (
                      CB.abs_extreme(res.values[c], k) for k in ACCESS_PAIRS))),
                  "vlevel": abs(CB.corner_level(cids[0])) if cids else None}
    return out
