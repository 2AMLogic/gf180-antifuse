#!/usr/bin/env python3
"""sim/cell-device-characterization/klt/model.py -- the klt campaign's library.

Report decoding (``load_report``, ``meas``, ``ioff_points``, ``ron_points``;
for the capacitor C-V bench ``cv_leak_points``, ``cv_cap_points``), the grid
reductions (``worst_ioff``, ``grid_ioff``, ``grid_ron``), the read-only legacy
harness comparison (``legacy_record_for``, ``legacy_scalar``, ``legacy_grid``,
``legacy_cv_grid``) and ``compute_summary`` / ``compute_cv_summary`` behind
``klt/runs/<run-id>/summary.json``. The Markdown record renderer is the
sibling render.py; the CLI entry point is run_klt_campaign.py, which loads
this module (and render.py) via harness.modload and re-exports this surface,
so consumers keep loading run_klt_campaign as the library
(klt/post-layout/run_post_layout_campaign.py does, as ``RK``). render.py
imports one-way from this module; nothing here imports it or the CLI.

The grid axes are not restated here: process and temperature come from
``harness.corners``; N_GRID, the sizing and geometry levels, the candidate
table and the C-V bias points come from ``../run_experiment.py``, the library
the retired legacy harness left behind -- so the klt campaign and the
committed legacy logs it compares against cannot drift apart.
"""

from __future__ import annotations

import json
import math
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
MOSCAP = C.MOSCAP_CORNERS
TEMPS = C.TEMPS_C
N_GRID = RE.N_GRID
TOL_REL = 1e-2   # stated reproduction tolerance (relative), see README
FAST_HOT = ("ff", 125, 1.1)
SLOW_COLD = ("ss", -40, 0.9)
#: The request pair each bench submits per sub-configuration.
BENCH_REQS = {"access": ("ioff", "ron"), "cv": ("ilk", "cval")}
CV_AC_HZ = 1e3   # tb_moscap_cv.spice's `ac lin 1 1e3 1e3`, AC 1 on vpl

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
# Capacitor C-V bench (issue #603): report decoding
# ---------------------------------------------------------------------------


def cv_bias(c: dict) -> float:
    """The capacitor's gate(CN)-to-plate(PL) bias of a C-V corner: with BL at
    0 V and the access device on, V(CN)-V(PL) ~= -V(PL)."""
    return -c["supply_v"]["vpl"]


def cv_leak_points(rep) -> list[dict]:
    """-> [{process,temp,vpl,bias,leak,status}]; `leak` is |I(vpl)| at the operating point."""
    out = []
    for c in rep["corners"]:
        v = meas(c).get("ipl")
        out.append({
            "process": c["process"], "temp": c["temperature_c"],
            "vpl": c["supply_v"]["vpl"], "bias": cv_bias(c),
            "leak": None if v is None else abs(v), "status": c["status"],
        })
    return out


def cv_cap_points(rep) -> list[dict]:
    """-> [{process,temp,vpl,bias,cap,status}]; C = |I(vpl)| / (2 pi f) at CV_AC_HZ, AC 1 on vpl."""
    out = []
    for c in rep["corners"]:
        m = meas(c)
        cap = None
        if None not in (m.get("ire"), m.get("iim")):
            cap = math.hypot(m["ire"], m["iim"]) / (2 * math.pi * CV_AC_HZ)
        out.append({
            "process": c["process"], "temp": c["temperature_c"],
            "vpl": c["supply_v"]["vpl"], "bias": cv_bias(c),
            "cap": cap, "status": c["status"],
        })
    return out


def cv_key(p):
    return (p["process"], p["temp"], round(p["bias"], 6))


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


def prior_cv_record(n: int, rid: str):
    """Latest earlier capacitor C-V record for candidate n (the one this run supersedes)."""
    prior = sorted(r.stem for r in (EXP / "records").glob(f"2*-c{n}-cv.md") if r.stem != rid)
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


def legacy_cv_grid(rec_id: str, sub: str):
    """sub like c1_access-min_cap-min -> ({(proc,temp): [C at the five biases, F]},
    {(proc,temp): [leakage at the five biases, A]}) off the legacy C-V logs."""
    s = sub.split("_", 1)[1]
    d = EXP / "corners" / rec_id / s
    cg, lg = {}, {}
    for proc in MOSCAP:
        for t in TEMPS:
            log = d / f"{C.corner_id(proc, t, 'nosupply')}.log"
            caps = [legacy_scalar(log, f"cval_{i}") for i in range(1, 6)]
            if None not in caps:
                cg[(proc, t)] = caps
            lk = [legacy_scalar(log, f"ilk_{i}") for i in range(1, 6)]
            if None not in lk:
                lg[(proc, t)] = lk
    return cg, lg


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


def _extreme(points, key, pick):
    best = pick(points, key=lambda p: p[key]) if points else None
    if best is None:
        return None, None
    return best[key], [best["process"], best["temp"], best["bias"]]


def compute_cv_summary(rundir: Path, cands: list[int]) -> dict:
    """`klt/runs/<run-id>/summary.json` of a capacitor C-V run (issue #603).

    Per region and per sub-configuration: the smallest and largest 1 kHz
    capacitance and the largest operating-point leakage, each naming its
    corner and bias -- nothing is averaged. The reproduction check compares
    every klt capacitance with the legacy harness's `cval_n` at the same
    process / temperature / bias; the legacy leakage is not compared (every
    legacy `ilk_n` is the stock model's structural zero) but its largest
    magnitude is reported beside the klt one.
    """
    summary = {"regions": {}}
    for n in cands:
        cand = next(c for c in RE.CANDIDATES if c.n == n)
        leg_id, _ = legacy_record_for(n)
        devc, ncmp, complete = [], 0, True
        subs = {}
        for sub in sub_names(n):
            rl, rc = load_report(rundir, sub, "ilk"), load_report(rundir, sub, "cval")
            s = sub.split("_", 1)[1]
            if rl is None or rc is None or rl["errored"] or rc["errored"]:
                complete = False
                subs[s] = {"resolved": False}
                continue
            pl, pc = cv_leak_points(rl), cv_cap_points(rc)
            expected = {(proc, t, round(b, 6)) for proc in MOSCAP for t in TEMPS
                        for b in RE.cv_bias_points(cand)}
            bad = (sum(1 for p in pl if p["status"] != "pass" or p["leak"] is None)
                   + sum(1 for p in pc if p["status"] != "pass" or p["cap"] is None))
            missing = len(expected - {cv_key(p) for p in pl}) + len(expected - {cv_key(p) for p in pc})
            if bad or missing:
                complete = False
            caps = [p for p in pc if p["cap"] is not None]
            leaks = [p for p in pl if p["leak"] is not None]
            leg_c, leg_l = legacy_cv_grid(leg_id, sub)
            kc = {cv_key(p): p["cap"] for p in caps}
            for (proc, temp), lv in leg_c.items():
                for i, b in enumerate(RE.cv_bias_points(cand)):
                    k = (proc, temp, round(b, 6))
                    if k in kc and lv[i]:
                        ncmp += 1
                        devc.append(abs(kc[k] - lv[i]) / lv[i])
            cmin, cmin_at = _extreme(caps, "cap", min)
            cmax, cmax_at = _extreme(caps, "cap", max)
            lmax, lmax_at = _extreme(leaks, "leak", max)
            subs[s] = {
                "resolved": True, "unresolved": bad, "missing": missing,
                "c_min_f": cmin, "c_min_at": cmin_at,
                "c_max_f": cmax, "c_max_at": cmax_at,
                "max_abs_leak_a": lmax, "max_abs_leak_at": lmax_at,
                "legacy_max_abs_leak_a": max(abs(x) for v in leg_l.values() for x in v) if leg_l else None,
            }
        grid_ok = complete and bool(devc) and max(devc) <= TOL_REL
        summary["regions"][str(n)] = {
            "complete": complete, "legacy_record": leg_id, "n_compared": ncmp,
            "max_dev_cap": f"{max(devc):.2e}" if devc else "n/a",
            "grid_ok": bool(grid_ok), "tolerance_rel": TOL_REL,
            "sub_configs": subs,
        }
    return summary
