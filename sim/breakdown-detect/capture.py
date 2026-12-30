#!/usr/bin/env python3
"""sim/breakdown-detect capture.py -- the record of the capture decks (issue #816).

Reads the saved reports of `fe_intact`, `fe_idle` and `fe_mc` and states, per
PVT point and pad voltage, what `spec/time-to-breakdown-decision.md` section
7.7 asks of the detector. Every count is a count of simulated units.

A time comes from the stamps of benches.stamps: `<key>_last` is the latest
instant [ns] a condition held, `<key>_first` is the window's end less the
earliest; both read 0 when it never held.

stdlib only; imports model.py one-way.
"""

from __future__ import annotations

import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR.parent))
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_bd_model") or load_module(THIS_DIR / "model.py", "sim_bd_model")

CLK_NS = M.CLK * 1e9
T0_NS = M.T0 * 1e9
#: The window's end of each deck's stamps [ns, simulator time].
STOP_NS = {"fe_intact": T0_NS + M.FI_PULSE_NS, "fe_idle": T0_NS + M.FQ_WATCH_NS, "fe_mc": T0_NS + M.FM_PULSE_NS}


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
            *("| " + " | ".join(r) + " |" for r in rows)]


def first_ns(row, key: str) -> float | None:
    """The earliest instant after PROG_EN [ns] the condition `key` held; None if it never did."""
    value = row.get(f"{key}_first")
    return None if value is None or value <= 0 else STOP_NS[row.deck] - value - T0_NS


def last_ns(row, key: str) -> float | None:
    """The latest instant after PROG_EN [ns] the condition `key` held; None if it never did."""
    value = row.get(f"{key}_last")
    return None if value is None or value <= 0 else value - T0_NS


def held_to_end(row, key: str) -> bool:
    """Whether the condition still held at the window's end.

    The two stamps are not symmetric here: a condition that first holds exactly
    at the window's end stamps `<key>_first` = 0 and reads as never held.
    """
    last = last_ns(row, key)
    return last is not None and last >= STOP_NS[row.deck] - T0_NS - 0.1


def point(row) -> tuple:
    """The PVT point and pad voltage of a unit."""
    return row.process, row.temp_c, row.supply.get("vdd"), row.supply.get("vpp")


def point_label(key: tuple) -> str:
    process, temp, vdd, vpp = key
    return f"{M.corner_label(process, temp)}, VDD {vdd:g} V, VPP {vpp:g} V"


def span(values: list[float]) -> str:
    return f"{min(values):.4g} .. {max(values):.4g}" if values else "none"


def cycles(ns: float) -> str:
    return f"{ns / CLK_NS:.2f}"


def false_detect(row) -> bool:
    """BD_DET read high at any time after PROG_EN on the intact copy."""
    return first_ns(row, "in_hi") is not None


def late_false_detect(row) -> bool:
    """High later than the latest blank release the decision record allows (30 ns after PROG_EN)."""
    last = last_ns(row, "in_hi")
    return last is not None and last > M.BLIND_TARGET_NS


def mc_counts(rows) -> dict:
    """The Monte Carlo draws of one PVT point and pad voltage."""
    events = [r for r in rows if first_ns(r, "bd") is not None]
    detected = [r for r in events if first_ns(r, "hd") is not None]
    early = [r for r in events if first_ns(r, "hi") is not None and first_ns(r, "hi") < first_ns(r, "bd")]
    early_draws = {r.sample for r in early}
    clean = [r for r in detected if r.sample not in early_draws]
    return {"n": len(rows), "events": events, "detected": detected, "early": early,
            "bd": [first_ns(r, "bd") for r in events],
            "delay": [first_ns(r, "hd") - first_ns(r, "bd") for r in clean],
            "rise": [first_ns(r, "hi") for r in events if first_ns(r, "hi") is not None]}


def usable(results: dict, name: str):
    """The deck's result if every expected unit passed with every reading, else None."""
    res = results.get(name)
    if res is None or res.matrix_problem() or not all(r.has_readings for r in res.rows):
        return None
    return res


def by_point(res) -> dict:
    out: dict = {}
    for row in sorted(res.rows, key=lambda r: (r.supply.get("vpp"), r.process, r.temp_c, r.supply.get("vdd"))):
        out.setdefault(point(row), []).append(row)
    return out


def findings(results: dict) -> list[str]:
    out = []
    intact, idle, mc = (usable(results, n) for n in M.CAPTURE_DECKS)
    out += [f"- **No verdict from `{n}`**: it has no complete matrix with every reading."
            for n in M.CAPTURE_DECKS if n in results and not usable(results, n)]
    if intact:
        bad = [r for r in intact.rows if false_detect(r)]
        if bad:
            late = sum(late_false_detect(r) for r in intact.rows)
            out.append(f"- **False detect on the intact cell: {len(bad)} of {len(intact.rows)} units** assert "
                       f"(target 0); {late} of them still read high after {M.BLIND_TARGET_NS:g} ns.")
        else:
            out.append(f"- No false detect on the intact cell: 0 of {len(intact.rows)} units.")
    if mc:
        groups = {k: mc_counts(v) for k, v in by_point(mc).items()}
        events = sum(len(c["events"]) for c in groups.values())
        detected = sum(len(c["detected"]) for c in groups.values())
        early = sum(len(c["early"]) for c in groups.values())
        short = [k for k, c in groups.items() if len(c["detected"]) < len(c["events"])]
        out.append(f"- Output high after the transition: {detected} of {events} breakdown events "
                   f"({len(mc.rows)} draws). In {early} of them the output was already high before the transition.")
        out += [f"- **Efficiency below target** at {point_label(k)}: {len(groups[k]['detected'])} of "
                f"{len(groups[k]['events'])}." for k in short]
        empty = sum(not c["events"] for c in groups.values())
        if empty:
            out.append(f"- **{empty} of {len(groups)} points have no breakdown event**: efficiency is unmeasured there.")
    if idle:
        bad = [(r, tag) for r in idle.rows for tag, _ in M.IDLE_RAMPS if first_ns(r, f"{tag}_hi") is not None]
        over = [(r, tag) for r in idle.rows for tag, _ in M.IDLE_RAMPS if r.get(f"{tag}_mx") > M.BD_LOW_V]
        cases = len(idle.rows) * len(M.IDLE_RAMPS)
        out.append(f"- Idle and waiting: **{len(bad)} asserted detects over {cases} cases**; {len(over)} cases "
                   f"exceed the {M.BD_LOW_V:g} V low level.")
    return out


def pre_level(results: dict) -> list[str]:
    """The level before the pulse of the two decks that pulse `PROG_EN`."""
    out = []
    intact, mc = usable(results, "fe_intact"), usable(results, "fe_mc")
    for name, values in (("fe_intact", [r.get(f"{t}_pre_mx") for r in intact.rows for t, _ in M.FAULTS] if intact else []),
                         ("fe_mc", [r.get("pre_mx") for r in mc.rows] if mc else [])):
        if values:
            over = sum(v > M.BD_LOW_V for v in values)
            out.append(f"- `{name}` before `PROG_EN`: largest `BD_DET` {max(values):.3g} V; {over} of {len(values)} "
                       f"copies above {M.BD_LOW_V:g} V.")
    return out


def point_table(results: dict) -> list[str]:
    """The record's main table: one line per PVT point and pad voltage."""
    intact, mc = usable(results, "fe_intact"), usable(results, "fe_mc")
    if not intact and not mc:
        return ["Neither deck has a complete matrix.", ""]
    ip = by_point(intact) if intact else {}
    mp = by_point(mc) if mc else {}
    rows = []
    for key in (ip or mp):
        cells = [point_label(key)]
        if key in ip:
            row = ip[key][0]
            last = last_ns(row, "in_hi")
            if last is None:
                cells += ["0 of 1", "-", "0", "0"]
            else:
                bound = "≥" if held_to_end(row, "in_hi") else ""
                cells += ["1 of 1", f"{first_ns(row, 'in_hi'):.4g}", bound + f"{last:.4g}", bound + cycles(last)]
        else:
            cells += ["not run"] * 4
        if key in mp:
            c = mc_counts(mp[key])
            cells += [f"{len(c['detected'])} of {len(c['events'])}", f"{len(c['early'])}", span(c["bd"]),
                      span(c["delay"])]
        else:
            cells += ["not run"] * 4
        rows.append(cells)
    return table(["PVT point and pad", "False detect, k of N", "Intact: first high [ns]",
                  "Blind interval: intact last high [ns]", "Blind interval [clk at 20 MHz]",
                  "Detected, k of N events", "High before the transition",
                  "Transition after PROG_EN [ns]", "Delay, transition to rise [ns]"], rows) + [""]


def fault_table(results: dict) -> list[str]:
    res = usable(results, "fe_intact")
    if not res:
        return ["`fe_intact` has no complete matrix.", ""]
    rows = []
    for tag, ohms in M.FAULTS:
        n = len(res.rows)
        asserted = sum(first_ns(r, f"{tag}_hi") is not None for r in res.rows)
        high = sum(r.get(f"{tag}_mn_end") >= M.BD_HIGH_FRAC * r.supply["vdd"] for r in res.rows)
        low = sum(r.get(f"{tag}_mx_end") <= M.BD_LOW_V for r in res.rows)
        rows.append(["none (intact cell)" if ohms is None else f"{ohms / 1e3:g} kohm across the cell",
                     f"{asserted} of {n}", f"{high} of {n}", f"{low} of {n}",
                     span([r.get(f"{tag}_dbal_end") for r in res.rows])])
    return table(["Path across the intact cell", "Asserted", "High through the last 50 ns",
                  "Low through the last 50 ns", "Ballast drop at the pulse's end [V]"], rows) + [""]


def idle_table(results: dict) -> list[str]:
    res = usable(results, "fe_idle")
    if not res:
        return ["`fe_idle` has no complete matrix.", ""]
    rows = []
    for tag, ps in M.IDLE_RAMPS:
        rows.append(["DC level from t = 0" if ps is None else f"0 to the pad level in {ps} ps",
                     f"{sum(first_ns(r, f'{tag}_hi') is not None for r in res.rows)} of {len(res.rows)}",
                     f"{max(r.get(f'{tag}_mx') for r in res.rows):.3g}",
                     span([r.get(f"{tag}_rbt_end") - r.get(f"{tag}_vpp_end") for r in res.rows])])
    out = table(["Pad", "Asserted detects", "Largest BD_DET [V]", "RB_TOP less pad at the end [V]"], rows)
    exceptions = [f"- {point_label(point(r))}, {tag}: peak {r.get(f'{tag}_mx'):.3g} V"
                  for r in res.rows for tag, _ in M.IDLE_RAMPS if r.get(f"{tag}_mx") > M.BD_LOW_V]
    return out + ["", *(["Cases above the low level:", "", *exceptions] if exceptions
                        else [f"No case exceeds {M.BD_LOW_V:g} V."]), ""]


def sections(results: dict) -> list[str]:
    intact = ["## Capture decks (#816)", "", "### Findings", "", *findings(results), *pre_level(results), "",
              "### Per PVT point and pad voltage", "",
              "The intact cell (`fe_intact`) is one deterministic unit per line, so its count is k of 1. "
              f"Its pulse is {M.FI_PULSE_NS:g} ns long. **First high** and **last high** are the earliest and "
              f"latest instants after `PROG_EN` at which `BD_DET` is at least {M.BD_HIGH_FRAC:g} VDD. The blind "
              "interval is the last high: the output is not evidence of breakdown before it has fallen. "
              "A ≥ marks an output still high at the end of the pulse.", "",
              f"The breakdown columns (`fe_mc`) take {M.MC_N} draws per line. An **event** is a draw whose model "
              f"state reaches 0.5 within {M.FM_PULSE_NS:g} ns; it is **detected** if `BD_DET` is high at any "
              "time at or after that instant. Where the output was already high before the transition the "
              "detection is not caused by it: such a draw counts as detected and is left out of the delay.", "",
              *point_table(results)]
    return intact + [
        "### A fault that is not an oxide event", "",
        "A resistor from the selected bit line to its plate line, beside a cell with its oxide intact "
        "(`fe_intact`). The detector senses conduction through the ballast and has no input that could tell "
        "this from a formed cell (`spec/breakdown-detect-decision.md` section 10).", "", *fault_table(results),
        "### Idle and waiting", "",
        f"`PROG_EN` low, the intact path, the pad watched for {M.FQ_WATCH_NS:g} ns after the ramp starts "
        f"(`fe_idle`). Readings start {M.FQ_SETTLED_NS:g} ns into the transient: the "
        "simulation starts with every node at 0 V under supplies already at their DC level, and that start-up is "
        "not a state the die passes through. The ramp times are the pin rise times of `sim/run3-pad-source-cell`. A slower ramp, such "
        "as a supply's own start-up, is not simulated.", "", *idle_table(results)]


def render(rid: str, results: dict, prov: dict, note: str | None, supersedes: str | None,
           status: list[str]) -> str:
    source = supersedes or rid
    out = [f"# Breakdown detector: intact cell, idle pad and breakdown during the pulse — record `{rid}`", "",
           f"- **Record ID**: `{rid}`",
           f"- **Timestamp / author**: {rid[:15]} / {'Doctor' if supersedes else 'Builder'}.",
           "- **Claim**: issue #816, part 4 of #783. Targets are from section 6 of "
           "`spec/breakdown-detect-decision.md`.",
           f"- **Netlist provenance**: schematic at `{prov['git_sha']}` "
           f"({'dirty' if prov['dirty'] else 'clean'} tree). Frozen DUTs in "
           f"`sim/breakdown-detect/netlist-snapshots/{source}.spice`.",
           "- **Links**: decks in `sim/breakdown-detect/benches.py`; raw fleet evidence in "
           f"`manifests/artifacts/breakdown-detect-{source}.manifest.json`.",
           f"- **Statistical convention**: `fe_mc` draws the breakdown-time quantile (uniform) and the filament "
           f"(normal, in sigmas) by klt `monte_carlo`, {M.MC_N} draws per PVT point and pad voltage, one seed per "
           f"process bundle from {M.MC_SEED}. **{M.MC_N} of {M.MC_N} does not demonstrate the 99.87 % target**: "
           "its 95 % lower bound is about "
           f"{100 * 0.05 ** (1 / M.MC_N):.0f} %. The other decks are deterministic.",
           f"- **Supersedes**: {supersedes or '(none)'}.", ""]
    if note:
        out += [note, ""]
    out += ["> **Every number is conditional on the ASSUMED breakdown model** of "
            "`design/breakdown/breakdown_params.spice`: the filament distribution and every kinetics number are "
            "`assumed`, nothing is `measured`. These are schematic simulations, not a prediction of gf180 "
            "silicon.", ""]
    for line in status:
        out += [line, ""]
    return "\n".join(out + sections(results)) + "\n"
