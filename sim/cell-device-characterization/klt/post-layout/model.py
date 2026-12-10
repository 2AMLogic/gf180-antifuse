#!/usr/bin/env python3
"""sim/cell-device-characterization/klt/post-layout/model.py -- the post-layout
probe's library (issue #447).

Report validation (``dut_error`` pins a report to the leg's DUT by sha256,
``points_error`` to the request's bound points), metric decoding
(``leg_ioff_worst``, ``leg_ron``) and the per-cell summary ``collect`` behind
``runs/<run-id>/summary.json`` (one row per cell, per metric, per leg, at the
single bound corner -- nothing is averaged). The Markdown README renderer is the
sibling render.py; the CLI entry point is run_post_layout_campaign.py, which
loads this module (and render.py) via harness.modload and re-exports this
surface, so consumers keep loading run_post_layout_campaign as the library (the
tests do). render.py imports one-way from this module; nothing here imports it
or the CLI.

Report decoding (``load_report``, ``ioff_points``, ``ron_points``, ``meas``) and
the candidate table come from the parent campaign's ``klt/model.py``, loaded
under its fixed unique name and reused from ``sys.modules`` when the parent
facade already loaded it; the extraction gate and the sha256 helpers come from
``extraction_check.py``.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # .../klt/post-layout
KLT = HERE.parent
EXP = KLT.parent
REPO = EXP.parent.parent
sys.path.insert(0, str(REPO / "sim"))

from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_cdc_klt_model") or load_module(KLT / "model.py", "sim_cdc_klt_model")
XC = sys.modules.get("extraction_check") or load_module(HERE / "extraction_check.py", "extraction_check")

check_extraction = XC.check_extraction
REQ_DIR = HERE / "requests"
PROBE_ORDER = (1, 3, 2)      # issue #447's table order
CANDS = M.CANDS
MODEL_NOTE = {
    1: "nfet_06v0 (0.42 x 0.70 um, 1 finger)",
    3: "pfet_06v0 (0.42 x 0.55 um, 1 finger)",
    2: "nfet_10v0_asym (2 x 4 um fingers, total 8.0 x 0.60 um, drain on BL)",
}


def leg_names(n: int) -> list[str]:
    return [f"c{n}_schematic", f"c{n}_extracted"]


def expected_points(n: int, leg: str, which: str) -> list[tuple]:
    """(process, temp_c, vbl, vwl) tuples the committed request asks for."""
    q = json.loads((REQ_DIR / f"c{n}_{leg}" / f"{which}.json").read_text())["corners"]
    sv = q["supply_v"]
    return sorted((pr["name"], t, round(b, 6), round(w, 6))
                  for pr in q["process"] for t in q["temperature_c"]
                  for b, w in zip(sv["vbl"], sv["vwl"]))


def points_error(rep, n: int, leg: str, which: str):
    """None if the report's corners are exactly the request's expected points."""
    got = sorted((c["process"], c["temperature_c"], round(c["supply_v"]["vbl"], 6),
                  round(c["supply_v"]["vwl"], 6)) for c in rep["corners"])
    want = expected_points(n, leg, which)
    if got == want:
        return None
    miss = [w for w in want if w not in got]
    extra = [g for g in got if g not in want]
    return f"bound points mismatch (missing {miss}, unexpected {extra})"


def dut_error(rep, n: int, leg: str, *, run_dir: Path | None = None):
    """None if the report was produced from this leg's expected DUT.

    The PVT points are identical on both legs by design, so they cannot say
    which netlist ran.  `environment.netlist_closure` can: it must list the
    leg's DUT path and hash, and `netlist_source` must name the leg.
    A frozen run uses the request pins recorded before the extraction changed.
    A new run checks the current netlist bytes."""
    rel = "layout/cell_candidate{0}/{1}".format(
        n, "lvs_reference.spice" if leg == "schematic" else "pex/extracted.spice")
    pins = HERE / "dut-pins" / f"{run_dir.name}.json" if run_dir else None
    if pins and pins.is_file():
        want = XC.bare_sha256(json.loads(pins.read_text()).get(rel))
        if not want:
            return f"{leg} leg: archived run has no DUT pin for {rel}"
    else:
        path = REPO / rel
        if not path.is_file():
            return f"{leg} leg: expected DUT {rel} is missing"
        want = XC.sha256_hex(path)
    env = rep.get("environment") or {}
    got = [e for e in (env.get("netlist_closure") or []) if e.get("path") == rel]
    if not got:
        return f"{leg} leg: report's netlist_closure does not include the expected DUT {rel}"
    have = XC.bare_sha256(got[0].get("sha256") or "")
    if have != want:
        return (f"{leg} leg: DUT {rel} sha256 mismatch (report {have[:12]}, "
                f"expected {want[:12]})")
    if env.get("netlist_source") not in (None, leg):
        return f"{leg} leg: netlist_source is {env.get('netlist_source')!r}, expected {leg!r}"
    return None


def _load_verified_leg(rundir: Path, n: int, leg: str, which: str):
    """(report, error) for one leg's `which` report: the preflight both metrics
    share.  `report` is None when no report was produced; otherwise it is the
    parsed report, returned also when `error` is set (its job id stays citable)."""
    rep = M.load_report(rundir, f"c{n}_{leg}", which)
    if rep is None:
        return None, "no report (submit failed; see submit-errors.txt)"
    return rep, dut_error(rep, n, leg, run_dir=rundir) or points_error(rep, n, leg, which)


def leg_ioff_worst(rundir: Path, n: int, leg: str):
    """Worst |I_off| over the three OFF-gate biases at the bound corner."""
    rep, perr = _load_verified_leg(rundir, n, leg, "ioff")
    if perr:
        return None, rep, perr
    pts = M.ioff_points(rep)
    bad = [p for p in pts if p["status"] != "pass" or p["ioff"] is None]
    vals = [p["ioff"] for p in pts if p["ioff"] is not None]
    if bad or not vals:
        return None, rep, f"{len(bad)}/{len(pts)} units failed or missing"
    return max(vals), rep, None


def leg_ron(rundir: Path, n: int, leg: str):
    rep, perr = _load_verified_leg(rundir, n, leg, "ron")
    if perr:
        return None, None, rep, perr
    pts = M.ron_points(rep)
    bad = [p for p in pts if p["status"] != "pass" or p["ron"] is None]
    if bad or not pts:
        return None, None, None, f"{len(bad)}/{len(pts)} units failed or missing"
    m = M.meas(rep["corners"][0])
    z = complex(m["vre"], m["vim"]) / (-complex(m["ire"], m["iim"]))
    return pts[0]["ron"], z.imag, rep, None


def job_id(rep) -> str:
    return ((rep or {}).get("environment") or {}).get("remote", {}).get("job_id", "-")


def delta(a, b):
    if a is None or b is None:
        return None
    return b - a


def collect(rundir: Path) -> dict:
    out = {"run_id": rundir.name, "cells": {}}
    for n in PROBE_ORDER:
        i_s, ri_s, e_s = leg_ioff_worst(rundir, n, "schematic")
        i_e, ri_e, e_e = leg_ioff_worst(rundir, n, "extracted")
        r_s, zi_s, rr_s, re_s = leg_ron(rundir, n, "schematic")
        r_e, zi_e, rr_e, re_e = leg_ron(rundir, n, "extracted")
        finding = check_extraction(REPO, n)
        if finding:
            i_s = i_e = r_s = r_e = None
            e_s = e_e = re_s = re_e = "extraction unusable: " + "; ".join(finding)
        out["cells"][str(n)] = {
            "extraction_findings": finding,
            "ioff": {"schematic": i_s, "extracted": i_e, "delta": delta(i_s, i_e),
                     "schematic_error": e_s, "extracted_error": e_e,
                     "jobs": [job_id(ri_s), job_id(ri_e)]},
            "ron": {"schematic": r_s, "extracted": r_e, "delta": delta(r_s, r_e),
                    "schematic_error": re_s, "extracted_error": re_e,
                    "z_imag_schematic_ohm": zi_s, "z_imag_extracted_ohm": zi_e,
                    "model_mismatch_disclosed": bool(pex_report(n).get("model_mismatch")),
                    "jobs": [job_id(rr_s), job_id(rr_e)]},
        }
    return out


def pex_report(n: int) -> dict:
    try:
        return json.loads((REPO / "layout" / f"cell_candidate{n}" / "pex" / "pex_report.json").read_text())
    except (OSError, json.JSONDecodeError):
        return {}


def body_bias_status(n: int) -> str:
    return (pex_report(n).get("body_bias") or {}).get("status", "unreadable")
