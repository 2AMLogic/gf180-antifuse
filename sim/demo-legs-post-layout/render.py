#!/usr/bin/env python3
"""sim/demo-legs-post-layout render.py -- Markdown record and table renderers.

The per-bench record sections (`render_prog`, `render_read`, `render_excl`),
the per-corner tables and the full record (`render`) from the `klt sim`
reports, shaped by model.py's `corners_of` and analysed by its `analyze_*`
helpers. Imports one-way from model.py (loaded via harness.modload under the
fixed unique name, reusing the copy the CLI facade already loaded); nothing in
model.py imports this module. Model constants and helpers are read live
through `M.` at call time.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness import report as R  # noqa: E402
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_dl_model") or load_module(THIS_DIR / "model.py", "sim_dl_model")


def voltage(v):
    if v is None:
        return "-"
    return M.sci(v) if abs(v) < 1e-3 else f"{v:.3f}"


def render_prog(name, a):
    r, c = a["selected"]
    L = [f"### `{name}`: selected ({r}, {c}) {a['geom']}, {a['drive']} gate drive, {a['n']} corners", "",
         "| quantity | worst | at corner | limit |", "|---|---:|---|---|"]
    v, at = a["compliance"]
    comparison = "-" if v is None else ("within" if v <= M.I_TARGET_MAX_ASSUMED else "EXCEEDED")
    L.append(f"| selected-cell current, peak | {M.sci(v)} A | `{at or '-'}` | "
             f"I_target_max {M.I_TARGET_MAX_ASSUMED:.0e} A: {comparison} |")
    lo, hi = a["isel_mid"]
    L.append(f"| selected-cell current, mid-pulse | {M.sci(lo)} .. {M.sci(hi)} A | -- | -- |")
    for key, label in (("vpp_mid", "VPP"), ("vddh_mid", "VDDH_I"), ("vblg_mid", "BLG_I"), ("vbl_mid", "selected BL"),
                       ("vpl_mid", "selected PL"), ("vwl_mid", "selected WL"), ("vcn_mid", "selected CN")):
        lo, hi = a["levels"][key]
        L.append(f"| {label}, mid-pulse | {voltage(lo)} .. {voltage(hi)} V | -- | -- |")
    if a["st_end"][0] is not None:
        L.append(f"| breakdown state after the pulse (`st_end`, max) | {a['st_end'][0]:.3f} | `{a['st_end'][1]}` | 1 = latched; "
                 f"V_bd = {M.V_BD_ASSUMED:g} V ASSUMED |")
    L += ["", "Terminal stresses (largest |V| over the pulse window and corners; `!` = over the 6.0 V access rating, "
          "`(ride)` = the word-line overstress the ride convention carries on every same-row access device):", "",
          "| device | " + " | ".join(M.PAIR_LABEL[k] for k in M.CELL_PAIRS) + " |",
          "|---|" + "---:|" * len(M.CELL_PAIRS)]

    def row(who, pairs):
        cells = []
        for k in M.CELL_PAIRS:
            v, _ = pairs[k]
            mark = "!" if k in M.ACCESS and v is not None and abs(v) > M.RATING_V else ""
            ride = " (ride)" if mark and k in ride_pairs else ""
            cells.append(f"{v:+.3f}{mark}{ride}" if v is not None else "-")
        return f"| {who} | " + " | ".join(cells) + " |"
    ride_pairs = {"gb", "wc", "wb"} if a["drive"] == "ride" else set()
    L.append(row(f"selected ({r}, {c}) {a['geom']}", a["sel"]))
    for who, nb in a["nb"].items():
        L.append(row(f"neighbour {who}", nb["pairs"]))
    L.append("")
    L.append("Peak and corner of every `!` cell: " + "; ".join(
        f"{who} {k} {pairs[k][0]:+.3f} V `{pairs[k][1]}`"
        for who, pairs in (("selected", a["sel"]), *((w, nb["pairs"]) for w, nb in a["nb"].items()))
        for k in M.ACCESS if pairs[k][0] is not None and abs(pairs[k][0]) > M.RATING_V) + ".")
    L += ["", "Same-row disturb by geometry (mid-pulse levels of the two unselected neighbours under their actual BL and PL biases):", "",
          "| neighbour | BL mid (V) | CN mid (V) | capacitor stress peak \\|PL - CN\\| (V) | access pair peak (V) |", "|---|---:|---:|---:|---:|"]
    for who, nb in a["nb"].items():
        ox = nb["pairs"]["ox"][0]
        acc = max((abs(nb["pairs"][k][0]) for k in M.ACCESS if nb["pairs"][k][0] is not None), default=None)
        bl_lo, bl_hi = nb["vbl_mid"]
        cn_lo, cn_hi = nb["vcn_mid"]
        L.append(f"| {who} | {voltage(bl_lo)} .. {voltage(bl_hi)} | {voltage(cn_lo)} .. {voltage(cn_hi)} | "
                 f"{voltage(ox)} | {voltage(acc)} |")
    L += ["", "Leg terminal stresses by finger (6.0 V switches and shifter, 3.3 V clamp):", "",
          "| pair | peak (V) | at corner | rating |", "|---|---:|---|---|"]
    for tag, (v, at) in a["legs"].items():
        limit = M.leg_limit(tag)
        L.append(f"| `{tag}` | {v:.3f} | `{at}` | {'over ' if v > limit else ''}{limit:g} V |"
                 if v is not None else f"| `{tag}` | - | - | {limit:g} V |")
    L += ["", "Failures against the limits: " + ("**none**." if not a["failures"] else "")]
    L += [f"  - {f}" for f in a["failures"]]
    return "\n".join(L)


def render_read(a):
    L = ["| side | read current, max (A) | read current, min (A) | BL (V) | SENSE (V) | margin I_read / I_ref, min | wrong RDATA |",
         "|---|---:|---:|---|---|---:|---|"]
    for row in a["rows"]:
        margin, corner = row["margin_min"]
        margin_text = f"{margin:.3g} at `{corner}`" if margin is not None else "-"
        L.append(f"| {row['side']} | {M.sci(row['ird_max'][0])} at `{row['ird_max'][1]}` | {M.sci(row['ird_min'][0])} at `{row['ird_min'][1]}` | "
                 f"{voltage(row['vbl'][0])} .. {voltage(row['vbl'][1])} | {voltage(row['vsense'][0])} .. {voltage(row['vsense'][1])} | "
                 f"{margin_text} | {len(row['wrong'])}/{a['n']} |")
    leak = a["leg_leak"]
    L += ["", f"- Program-leg leakage into the line during a read (max over corners): **{M.sci(leak['program'][0])} A** at `{leak['program'][1]}`.",
          "- Failures against the limits: " + ("**none**: RDATA is 0 on the intact site and 1 on both programmed sites at every corner."
                                                 if not a["failures"] else "")]
    L += [f"  - {f}" for f in a["failures"]]
    return "\n".join(L)


def render_excl(a):
    n_ok = sum(1 for _, ok in a["rows"] if ok)
    L = [f"- Corners where every state and bit-line level matched the exclusive-drive pattern: **{n_ok}/{len(a['rows'])}** "
         f"(8 cases per corner; a leg drives above {M.DRIVE_THRESHOLD:.0e} A sourced into the line).",
         f"- Largest absolute current through a disabled leg: **{M.sci(a['off_leak'][0])} A** at {a['off_leak'][1]}.",
         f"- Smallest current through a leg that should be ON with the line at 0 V: program **{M.sci(a['on_min']['program'][0])} A** at "
         f"{a['on_min']['program'][1]}; read **{M.sci(a['on_min']['read'][0])} A** at {a['on_min']['read'][1]}."]
    if a["bad"]:
        L.append("- **Violations / unresolved cases**:")
        L += [f"  - `{lab}` `{t}`: {msg}" for lab, t, msg in a["bad"][:40]]
        if len(a["bad"]) > 40:
            L.append(f"  - ... {len(a['bad']) - 40} more")
    else:
        L.append("- No violations: in no corner, state or bit-line level did both legs drive the line, and (PROG_EN, READ_EN) = (1, 1) "
                 "left both legs OFF.")
    return "\n".join(L)


def per_corner(table, columns, fmt=lambda v: M.sci(v)):
    L = ["| corner | " + " | ".join(columns) + " |", "|---|" + "---:|" * len(columns)]
    for lab, (_, v) in table.items():
        L.append(f"| `{lab}` | " + " | ".join(fmt(v[c]) if v.get(c) is not None else "-" for c in columns) + " |")
    return "\n".join(L)


def job_summary(remote):
    """The fleet job ids and run coverage of one deck's remote block, without the per-job records."""
    if not isinstance(remote, dict):
        return f"job `{remote}`"
    jobs = remote.get("job_ids") or [j.get("job_id") for j in remote.get("fleet") or []]
    run = remote.get("run") or {}
    done = f"{run.get('completed_units')}/{run.get('total_units')} units" if run else ""
    return f"jobs `{', '.join(jobs)}`" + (f", {done}" if done else "")


def render(rid, results, note, expected=None):
    sites = M.cells(M.cards(M.EXTRACTED.read_text()))
    out = [f"# Post-layout demo legs record `{rid}`", "",
           f"Generated {time.strftime('%Y-%m-%d %H:%M')} from `{R.git_short_sha(M.REPO_ROOT)} "
           f"{'(dirty)' if R.git_is_dirty(M.REPO_ROOT) else ''}` on `{os.uname().nodename}`.", ""]
    if note:
        out += [f"Note: {note}", ""]
    pex = json.loads((M.ANALOG / "pex/pex_report.json").read_text())
    ext = pex["extraction"]
    out += ["## Inputs", "",
            f"- Routed analog assembly: `{M.GDS.relative_to(M.REPO_ROOT)}` sha256 `{M.CB.sha256(M.GDS)}` (layout/demo_analog: the committed "
            f"`demo_legs` and `array_3x3` streams, legs' `BLG_I` joined to the array's `BLG_I` channel, legs' `VSS` to the array's "
            f"`VSS` channel, the array's `PLG_I` tied to `VSS` by one Metal5 riser; LVS match, 17/17 same-named pins)",
            f"- Extraction: `{M.EXTRACTED.relative_to(M.REPO_ROOT)}` sha256 `{M.CB.sha256(M.EXTRACTED)}` -- klt extract, deck gf180mcu, "
            f"poly_res = 2k, {ext['device_count']} devices, {ext['net_count']} nets, lumped series R per net terminal, net-to-substrate "
            f"and overlap coupling C, body_bias `{pex['body_bias']['status']}`",
            "- Deck copy of the extraction: anonymous nets renamed (`$` does not survive klt's print block); the ballast bound to "
            "`ppolyf_u_2k_6p0`; the nine extracted linear capacitor cards (4.4 fF/um^2 x W x L) re-bound to the PDK `cap_nmos_03v3` "
            "model at the drawn geometry (1.0 / 2.0 x 0.28 um), the committed cell model; a 0 V source in series with the selected "
            "cell's bit-line star resistor -- the branch ammeter, present in every variant; the selected capacitor's terminals "
            "exposed for the parallel breakdown element (`XBD`, as the schematic wrapper attaches it).",
            f"- Breakdown parameters: `{M.CB.BD_DIR.relative_to(M.REPO_ROOT) / 'breakdown_params.spice'}` sha256 "
            f"`{M.CB.sha256(M.CB.BD_DIR / 'breakdown_params.spice')}` (ASSUMED)", "",
            "## Assumptions", "",
            f"- Demo bias: BL-driven, VPP = {M.VPP_DEMO} V; pulse {M.TW*1e6:g} us after {M.T1*1e6:g} us with {M.TR*1e9:g} ns C-infinity edges "
            f"(the program-bias study's stress definition; equals SPI PULSE_WIDTH = {round(M.TW/50e-9)} clk cycles at 20 MHz).",
            "- Gate drive: `vdd` holds VDDH_I = VDD (3.3 V nominal), the only bias a 6 V-class level shifter can hold; `ride` "
            "raises VDDH_I to VDD + VPP over the pulse (the study's convention). The six `ls_hv06` shifters are the extracted "
            "devices, driven by ideal VDDL-level selects (the digital macro is not extracted); VDDL tracks VDD.",
            f"- Compliance: I_target_max = {M.I_TARGET_MAX_ASSUMED*1e3:g} mA (spec/leg-design-record.md section 2, ASSUMED).",
            f"- Access-device rating {M.RATING_V:g} V applied to every 6 V device terminal pair, cells and legs alike; "
            f"{M.RATING_33_V:g} V to the read clamp (nfet_03v3, the 3.3 V NMOS class in the pinned sm141064.ngspice model).",
            f"- Programmed state: ASSUMED filament of {', '.join(f'{v/1e3:g} kohm' for v in M.R_PROG_ASSUMED.values())}; "
            f"V_bd = {M.V_BD_ASSUMED:g} V for Candidate 1, ASSUMED.",
            f"- `I_ref` = {M.IREF*1e6:g} uA, `VCLAMP` = {M.VCLAMP_NOM:g} V, bench-supplied; no on-die reference.",
            "- Process corners only; no Monte Carlo.", ""]
    out += ["## Benches", ""]
    for name, res in results.items():
        out.append(f"- `{name}`: status **{res['status']}**, {res.get('coverage') or 'no report'}, "
                   f"{job_summary(res.get('remote'))}" + (f", error: {res['error']}" if res.get("error") else ""))
    out.append("")
    failed = [n for n, r in results.items() if r["status"] not in ("pass", "pass_partial")]
    if failed:
        out += ["## Outcome", "", f"**Incomplete: {', '.join(f'`{f}`' for f in failed)} did not pass every corner.** "
                                  "Sections below cover the corners that passed; the single-corner local probes (README) are "
                                  "debug aids, not evidence.", ""]
    else:
        # the coverage statement is derived from the decks that ran and the corners that completed
        absent = [n for n in (expected if expected is not None else M.expected_decks()) if n not in results]
        ran = sum(r["report"].get("passed", 0) for r in results.values() if r.get("report"))
        asked = sum(r["report"].get("corner_count", 0) for r in results.values() if r.get("report"))
        partial = [n for n, r in results.items() if r["status"] == "pass_partial"]
        text = f"Decks run: {len(results)} ({', '.join(f'`{n}`' for n in results)}); corners passed {ran} of {asked} requested."
        if absent:
            text += f" **Not run in this record: {', '.join(f'`{n}`' for n in absent)}.**"
        if partial:
            text += f" **Partial coverage (`pass_partial`): {', '.join(f'`{n}`' for n in partial)}.**"
        out += ["## Outcome", "", text + " Limits are those of `spec/leg-design-record.md` and the "
                                  "program-bias study; a failure is a finding to record, not a reason to widen a limit.", ""]
    for name, res in results.items():
        report = res.get("report")
        if not report:
            continue
        table = M.corners_of(report)
        out += [f"## `{name}`", "", M.coverage(report) + ".", ""]
        diagnostics = {}
        for corner in report.get("corners", []):
            for diag in corner.get("diagnostics") or []:
                code = diag.get("code", "diagnostic")
                diagnostics.setdefault(code, (corner["corner_id"], diag.get("message", "")))
        if report.get("error"):
            out += [f"Submission error: {report['error']}", ""]
        for code, (corner, message) in diagnostics.items():
            out.append(f"- `{code}` at `{corner}` (first occurrence): {message}")
        if not any(value is not None for _, values in table.values() for value in values.values()):
            out += ["No measurements from passing corners.", ""]
            continue
        if name.startswith("prog"):
            bench, _ = name.split(".")
            a = M.analyze_prog(table, sites, M.ADDRESSES[bench], bench.rsplit("_", 1)[1])
            out += [render_prog(name, a), "", "Per corner:", "",
                    per_corner(table, ["isel_mx", "isel_mid", "sel_mx_ox", "sel_mx_cj", "sel_mx_gb",
                                       *[f"nb{cc}_mx_ox" for cc in range(3) if cc != M.ADDRESSES[bench][1]], "st_end"]), ""]
        elif name == "read":
            a = M.analyze_read(table)
            out += [render_read(a), "", "Per corner:", "",
                    per_corner(table, ["u_ird", "p10k_ird", "p100k_ird", "u_vbl", "p10k_vbl", "p100k_vbl", "u_vsense", "p10k_vsense"]), ""]
        else:
            a = M.analyze_excl(table)
            out += [render_excl(a), "", "Per corner (currents into the line, A):", "",
                    per_corner(table, [f"p{p}r{r}_bl{level}_{leg}" for p, r in M.EXCL_STATES for level in (0, 6) for leg in ("ipg", "ird")]), ""]
    return "\n".join(out) + "\n"
