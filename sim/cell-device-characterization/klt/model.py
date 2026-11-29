#!/usr/bin/env python3
"""sim/cell-device-characterization/klt/model.py -- the klt campaign's library.

Report decoding (``load_report``, ``meas``, ``ioff_points``, ``ron_points``),
the grid reductions (``worst_ioff``, ``grid_ioff``, ``grid_ron``), the read-only
legacy harness comparison (``legacy_record_for``, ``legacy_scalar``,
``legacy_grid``) and ``compute_summary`` behind ``klt/runs/<run-id>/summary.json``.
The Markdown record renderer is the sibling render.py; the CLI entry point is
run_klt_campaign.py, which loads this module (and render.py) via
harness.modload and re-exports this surface, so consumers keep loading
run_klt_campaign as the library (klt/post-layout/run_post_layout_campaign.py
does, as ``RK``). render.py imports one-way from this module; nothing here
imports it or the CLI.

The grid axes are not restated here: process and temperature come from
``harness.corners``; N_GRID, the sizing and geometry levels and the candidate
table come from ``../run_experiment.py``, the library the retired legacy
harness left behind -- so the klt campaign and the committed legacy logs it
compares against cannot drift apart.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
sys.path.insert(0, str(EXP.parent))

from harness import corners as C  # noqa: E402
from harness import numfmt as NF  # noqa: E402
from harness import pdk as PDK  # noqa: E402
from harness.modload import load_module  # noqa: E402

RE = sys.modules.get("sim_char_lib") or load_module(EXP / "run_experiment.py", "sim_char_lib")

SIZING = RE.SIZING_LEVELS
GEOM = RE.GEOM_LEVELS
CANDS = {c.n: c.region for c in RE.CANDIDATES}
MOS = C.MOS_CORNERS
TEMPS = C.TEMPS_C
N_GRID = RE.N_GRID
TOL_REL = 1e-2   # stated reproduction tolerance (relative), see README
FAST_HOT = ("ff", 125, 1.1)
SLOW_COLD = ("ss", -40, 0.9)

close = NF.close


def sub_names(n):
    return [f"c{n}_access-{s}_cap-{g}" for s in SIZING for g in GEOM]


# ---------------------------------------------------------------------------
# Report decoding
# ---------------------------------------------------------------------------


def load_report(rundir: Path, sub: str, which: str):
    p = rundir / sub / which / "report.json"
    if not p.is_file():
        return None
    try:
        d = json.loads(p.read_text())
    except json.JSONDecodeError:
        return None
    return d if isinstance(d, dict) and "corners" in d else None


def meas(c: dict) -> dict:
    return {m["name"]: m["value"] for m in c["measurements"]}


def ioff_points(rep) -> list[dict]:
    """-> [{process,temp,vread,voff,ioff,status}]"""
    out = []
    for c in rep["corners"]:
        v = meas(c).get("ibl")
        out.append({
            "process": c["process"], "temp": c["temperature_c"],
            "vread": c["supply_v"]["vbl"], "voff": c["supply_v"]["vwl"],
            "ioff": None if v is None else abs(v), "status": c["status"],
        })
    return out


def ron_points(rep) -> list[dict]:
    out = []
    for c in rep["corners"]:
        m = meas(c)
        ron = None
        if None not in (m.get("ire"), m.get("iim"), m.get("vre"), m.get("vim")):
            v = complex(m["vre"], m["vim"])
            i = complex(m["ire"], m["iim"])
            ron = (v / (-i)).real
        out.append({"process": c["process"], "temp": c["temperature_c"],
                    "vread": c["supply_v"]["vbl"], "ron": ron, "status": c["status"]})
    return out


def worst_ioff(points, proc, temp, vread):
    vals = [p["ioff"] for p in points
            if p["process"] == proc and p["temp"] == temp and close(p["vread"], vread) and p["ioff"] is not None]
    return max(vals) if vals else None


def grid_ioff(points):
    """(process,temp,vread) -> worst |I_off| over the three OFF-gate biases"""
    g = {}
    for p in points:
        if p["ioff"] is None:
            continue
        k = (p["process"], p["temp"], round(p["vread"], 2))
        g[k] = max(g.get(k, 0.0), p["ioff"])
    return g


def grid_ron(points):
    return {(p["process"], p["temp"], round(p["vread"], 2)): p["ron"] for p in points if p["ron"] is not None}


# ---------------------------------------------------------------------------
# Legacy harness values (read-only)
# ---------------------------------------------------------------------------


def pdk_field() -> str:
    """Record field naming the open_pdks revision the local tree verifies as."""
    try:
        p = PDK.resolve_pdk()
        return f"open_pdks `{p.revision}` (verified from `{p.variant}/SOURCES`; pin `{PDK.PINNED_OPEN_PDKS}`)"
    except PDK.PDKNotFoundError as e:
        return f"UNVERIFIED -- pin `{PDK.PINNED_OPEN_PDKS}`, local tree not confirmed ({e})"


def prior_klt_record(n: int, rid: str):
    """Latest earlier klt-campaign record for candidate n (the one this run re-qualifies)."""
    prior = sorted(r.stem for r in (EXP / "records").glob(f"2*-c{n}.md") if r.stem != rid)
    return prior[-1] if prior else None


def legacy_record_for(n: int):
    """-> (record_id, record_text) of the legacy first-run record for candidate n."""
    for rec in sorted((EXP / "records").glob("2*.md")):
        if rec.stem.count("-") != 2:
            continue
        t = rec.read_text()
        if re.search(rf"Region \w+ / Candidate {n}\b", t):
            return rec.stem, t
    return None, None


def legacy_scalar(log: Path, name: str):
    return NF.parse_scalar(log.read_text(), name)


def legacy_grid(rec_id: str, sub: str):
    """sub like c1_access-min_cap-min -> ({(proc,temp,vread): max ioff}, {..: ron})"""
    s = sub.split("_", 1)[1]
    d = EXP / "corners" / rec_id / s
    ig, rg = {}, {}
    for proc in MOS:
        for t in TEMPS:
            for v in (0.9, 1.0, 1.1):
                log = d / f"{C.corner_id(proc, t, C.fmt_node_supply('bl', v))}.log"
                vals = [legacy_scalar(log, k) for k in ("ioff_lo", "ioff_mid", "ioff_hi")]
                if None in vals:
                    continue
                ig[(proc, t, v)] = max(vals)
                r = legacy_scalar(log, "ron")
                if r is not None:
                    rg[(proc, t, v)] = r
    return ig, rg


def compute_summary(rundir: Path, cands: list[int]) -> dict:
    summary = {"regions": {}}
    for n in cands:
        leg_id, leg_text = legacy_record_for(n)
        m_sn = re.search(r"\*\*I_sneak_max = ([0-9.e+-]+) A\*\*", leg_text or "")
        m_ro = re.search(r"\*\*R_on = ([0-9.e+-]+) ohm\*\*", leg_text or "")
        leg_sn = float(m_sn.group(1)) if m_sn else None
        leg_ro = float(m_ro.group(1)) if m_ro else None
        fh, sc = [], []
        devi, devr, ncmp, complete = [], [], 0, True
        for sub in sub_names(n):
            ri, rr = load_report(rundir, sub, "ioff"), load_report(rundir, sub, "ron")
            if ri is None or rr is None:
                complete = False
                continue
            pi, pr = ioff_points(ri), ron_points(rr)
            if any(p["status"] != "pass" for p in pi + pr):
                complete = False
            v = worst_ioff(pi, *FAST_HOT)
            if v is not None:
                fh.append(v)
            r = grid_ron(pr).get((SLOW_COLD[0], SLOW_COLD[1], SLOW_COLD[2]))
            if r is not None:
                sc.append(r)
            lig, lrg = legacy_grid(leg_id, sub)
            gi, gr = grid_ioff(pi), grid_ron(pr)
            for k, lv in lig.items():
                if k in gi:
                    ncmp += 1
                    devi.append(abs(gi[k] - lv) / lv)
            for k, lv in lrg.items():
                if k in gr:
                    devr.append(abs(gr[k] - lv) / lv)
        i_sn = (N_GRID - 1) * max(fh) if fh else None
        r_on = max(sc) if sc else None
        head_ok = (
            complete and len(fh) == 4 and len(sc) == 4 and leg_sn is not None and leg_ro is not None
            and abs(i_sn - leg_sn) / leg_sn <= TOL_REL and abs(r_on - leg_ro) / leg_ro <= TOL_REL
        )
        grid_ok = complete and bool(devi) and max(devi) <= TOL_REL and max(devr) <= TOL_REL
        summary["regions"][str(n)] = {
            "complete": complete, "i_sneak_max": i_sn, "r_on_worst": r_on,
            "legacy_record": leg_id, "legacy_i_sneak_max": leg_sn, "legacy_r_on": leg_ro,
            "n_compared": ncmp,
            "max_dev_ioff": f"{max(devi):.2e}" if devi else "n/a",
            "max_dev_ron": f"{max(devr):.2e}" if devr else "n/a",
            "headline_ok": bool(head_ok), "grid_ok": bool(grid_ok), "tolerance_rel": TOL_REL,
        }
    return summary
