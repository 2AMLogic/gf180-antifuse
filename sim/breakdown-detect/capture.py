#!/usr/bin/env python3
"""sim/breakdown-detect capture.py -- the record of the capture decks (issue #816).

Reads the saved reports of `fe_intact`, `fe_idle` and `fe_mc` and states, per
PVT point and pad voltage, what `spec/time-to-breakdown-decision.md` section
7.7 asks of the detector. Every count is a count of simulated units.

A time comes from the stamps of benches.stamps: `<key>_last` is the latest
instant [ns] a condition held, `<key>_first` is the window's end less the
earliest. Both read 0 when it never held. A condition that first holds at the
window's end also reads `<key>_first` = 0, with `<key>_last` at the window's
end. Any other pair must put the first instant no later than the last, both
inside the window; a pair that does not is no reading, and no record is
written from it.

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
#: The window of each deck's stamps [ns, simulator time]: benches.py watches fe_idle from its settled start.
START_NS = {"fe_intact": T0_NS, "fe_idle": M.FQ_SETTLED_NS, "fe_mc": T0_NS}
STOP_NS = {"fe_intact": T0_NS + M.FI_PULSE_NS, "fe_idle": T0_NS + M.FQ_WATCH_NS, "fe_mc": T0_NS + M.FM_PULSE_NS}

#: The rounding allowed between two stamps of one instant [ns].
STAMP_TOL_NS = 0.01


def table(header: list[str], rows: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
            *("| " + " | ".join(r) + " |" for r in rows)]


def held_ns(row, key: str) -> tuple[float, float] | None:
    """The first and the last instant after PROG_EN [ns] the condition `key` held; None if it never did.

    Raises ValueError on a pair no condition can leave.
    """
    first, last = row.get(f"{key}_first"), row.get(f"{key}_last")
    if first is None or last is None or first == last == 0:
        return None
    start, stop, begin = START_NS[row.deck], STOP_NS[row.deck], STOP_NS[row.deck] - first
    if not (start - STAMP_TOL_NS <= begin <= last + STAMP_TOL_NS and last <= stop + STAMP_TOL_NS):
        raise ValueError(f"{row.deck} {M.setting(row)}: contradictory stamps {key}_first = {first:g} and "
                         f"{key}_last = {last:g}: first held at {begin:g} ns and last at {last:g} ns in a window "
                         f"of {start:g} to {stop:g} ns")
    return begin - T0_NS, last - T0_NS


def check_stamps(row) -> None:
    """Raise ValueError if any stamp pair of a unit is contradictory."""
    suffix = "_last"
    for name in sorted(row.required_names):
        if name.endswith(suffix):
            held_ns(row, name.removesuffix(suffix))


def first_ns(row, key: str) -> float | None:
    """The earliest instant after PROG_EN [ns] the condition `key` held; None if it never did."""
    held = held_ns(row, key)
    return held and held[0]


def last_ns(row, key: str) -> float | None:
    """The latest instant after PROG_EN [ns] the condition `key` held; None if it never did."""
    held = held_ns(row, key)
    return held and held[1]


def held_to_end(row, key: str) -> bool:
    """Whether the condition still held at the window's end."""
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
    """The Monte Carlo draws of one PVT point and pad voltage.

    ``events`` are the draws whose model state reaches 0.5 inside the pulse (the
    ruptures). A draw is ``detected`` if `BD_DET` is still high at the pulse's
    end: the intact cell's own assertion has ended by then at every point, so
    the level there is the filament's. ``after`` counts the looser reading, high
    at any instant at or after the rupture, which the intact cell's turn-on
    transient also produces. ``early`` is high before the rupture. ``trips`` are
    the events whose ballast drop reached `MC_TRIP_V`; in ``masked`` the output
    was already high at that crossing and stayed so, so the crossing has no
    rise of its own. ``d_rc`` is rupture to crossing, ``d_dec`` crossing to rise
    (unmasked draws only), ``delay`` rupture to rise.
    """
    events = [r for r in rows if first_ns(r, "bd") is not None]
    after = [r for r in events if first_ns(r, "hd") is not None]
    early = [r for r in events if first_ns(r, "hi") is not None and first_ns(r, "hi") < first_ns(r, "bd")]
    early_draws = {r.sample for r in early}
    trips = [r for r in events if first_ns(r, "tr") is not None]
    masked = [r for r in trips if first_ns(r, "hi") is not None and first_ns(r, "hi") <= first_ns(r, "tr")
              and (last_ns(r, "hi") or -1.0) >= first_ns(r, "tr")]
    masked_draws = {r.sample for r in masked}
    clean = [r for r in trips if r.sample not in masked_draws and first_ns(r, "ht") is not None]
    return {"n": len(rows), "events": events, "after": after, "early": early, "trips": trips, "masked": masked,
            "detected": [r for r in events if held_to_end(r, "hi")],
            "tripped": [r for r in events if (r.get("cmp_end") or 0.0) >= M.BD_HIGH_FRAC * r.supply["vdd"]],
            "bd": [first_ns(r, "bd") for r in events],
            "trip": [first_ns(r, "tr") for r in trips],
            "d_rc": [first_ns(r, "tr") - first_ns(r, "bd") for r in trips],
            "d_dec": [first_ns(r, "ht") - first_ns(r, "tr") for r in clean],
            "delay": [first_ns(r, "hd") - first_ns(r, "bd") for r in after if r.sample not in early_draws],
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


def at(row, ns: float) -> str:
    return f"{ns:.4g} ns at {point_label(point(row))}"


def intact_findings(intact) -> list[str]:
    """The intact cell against the false-detect and blind-interval targets, and the conducting path."""
    n = len(intact.rows)
    bad = [r for r in intact.rows if false_detect(r)]
    if not bad:
        out = [f"- No false detect on the intact cell: 0 of {n} units."]
    else:
        first = min(bad, key=lambda r: first_ns(r, "in_hi"))
        last = max(bad, key=lambda r: last_ns(r, "in_hi"))
        held = sum(held_to_end(r, "in_hi") for r in bad)
        where = ("every PVT point and pad voltage" if len(bad) == n
                 else "the points marked 1 of 1 in the table below")
        out = [f"- **False detect on the intact cell: {len(bad)} of {n} units** assert (target 0), at {where}. "
               f"Earliest first high: {at(first, first_ns(first, 'in_hi'))}. Latest last high: "
               f"{at(last, last_ns(last, 'in_hi'))}. {held} of them are still high at the end of the "
               f"{M.FI_PULSE_NS:g} ns pulse."]
        late = [r for r in bad if late_false_detect(r)]
        if late:
            short = min(late, key=lambda r: last_ns(r, "in_hi"))
            out.append(f"- **Blind interval over target: {len(late)} of {n} units** read high later than "
                       f"{M.BLIND_TARGET_NS:g} ns after `PROG_EN` (target at most {M.BLIND_TARGET_NS:g} ns). "
                       f"Among them the last high is shortest at {at(short, last_ns(short, 'in_hi'))} "
                       f"({cycles(last_ns(short, 'in_hi'))} `clk` at 20 MHz) and longest at "
                       f"{at(last, last_ns(last, 'in_hi'))} ({cycles(last_ns(last, 'in_hi'))} `clk`). "
                       "The table below gives every point.")
        masked = sum(held_to_end(r, "in_hi") for r in bad)
        out.append(f"- While the intact cell reads high, a high output does not separate a cell that has broken "
                   f"down from one that has not. At {masked} of {n} points the intact cell is still high at the "
                   f"end of its {M.FI_PULSE_NS:g} ns pulse, the length of the `fe_mc` pulse: at those points a high "
                   "output of that deck at its pulse's end would not by itself show a breakdown.")
        latest = max(last_ns(r, "in_hi") for r in bad)
        out.append(f"- The intact cell's last high is at most {latest:.4g} ns after `PROG_EN` "
                   f"({cycles(latest)} `clk`): `fe_mc`, whose pulse is {M.FM_PULSE_NS:g} ns, reads its output "
                   "through that pulse, so a `BD_DET` that is still high at its end is not the intact cell's.")
    paths = []
    for tag, ohms in M.FAULTS[1:]:
        asserted = sum(first_ns(r, f"{tag}_hi") is not None for r in intact.rows)
        high = sum(r.get(f"{tag}_mn_end") >= M.BD_HIGH_FRAC * r.supply["vdd"] for r in intact.rows)
        paths.append(f"{ohms / 1e3:g} kohm asserts on {asserted} of {n} units and is high through the last "
                     f"50 ns on {high}")
    out.append("- A conducting path beside a cell with its oxide intact: " + "; ".join(paths) + ". The detector "
               "reports conduction through the ballast, not the oxide event.")
    return out


#: What each capture deck is, for a record's title.
SCOPE = {"fe_intact": "intact cell", "fe_idle": "idle pad", "fe_mc": "breakdown during the pulse"}


def fixed_draws(decks) -> str:
    """What the record says of the 7-of-7 target: no capture deck evaluates it."""
    forced = "fe_det" in decks
    return ("**The 7-of-7 fixed-draw target was not evaluated"
            + (" on a cell that breaks down during the pulse" if forced else "")
            + "**: `fe_mc` draws the filament at random and does not simulate the seven fixed draws (z = -3 .. +3) "
            "of section 6." + (" `fe_det` holds those draws formed from the start." if forced else ""))


def convention(decks) -> str:
    """The statistical convention of the capture decks among a record's `decks`."""
    if "fe_mc" not in decks:
        return ("every deck of this record is deterministic, one simulated unit per PVT "
                "point and pad voltage. A count is a count of units, and k of 1 at a point is not a rate. **`fe_mc` was "
                "not run**: this record measures no detection efficiency and no delay from breakdown to `BD_DET` rising.")
    return (f"`fe_mc` draws the breakdown-time quantile (uniform) and the filament "
            f"(normal, in sigmas) by klt `monte_carlo`, {M.MC_N} draws per PVT point and pad voltage, one seed per "
            f"process bundle from {M.MC_SEED}. **{M.MC_N} of {M.MC_N} does not demonstrate the 99.87 % target**: "
            f"its 95 % lower bound is about {100 * 0.05 ** (1 / M.MC_N):.0f} %. {fixed_draws(decks)}"
            + (" The other decks are deterministic." if len(decks) > 1 else ""))


def not_measured(results: dict) -> list[str]:
    """What a record without one of the capture decks leaves open."""
    out = []
    if "fe_intact" not in results:
        out.append("- `fe_intact` was not run: no false-detect count on an intact cell, no blind interval, and "
                   "no reading of a conducting path beside an intact oxide.")
    if "fe_idle" not in results:
        out.append("- `fe_idle` was not run: no result with `PROG_EN` low, the pad at its DC level or ramping.")
    if "fe_mc" not in results:
        out += ["- `fe_mc`, the deck in which the cell breaks down during the pulse, was not run: no detection "
                "efficiency at any PVT point or pad voltage. The 99.87 % target is neither demonstrated nor "
                f"refuted here. As committed, `fe_mc` takes {M.MC_N} draws per point, and {M.MC_N} of {M.MC_N} "
                f"bounds efficiency at about {100 * 0.05 ** (1 / M.MC_N):.0f} % (95 % confidence), so that "
                "sample would not demonstrate it either.",
                "- For the same reason: no delay from the model's transition to `BD_DET` rising, and no "
                "rupture-to-rise extremum.",
                "- The 7-of-7 fixed-draw target was not evaluated"
                + (" on a cell that breaks down during the pulse; `fe_det` holds the seven draws formed from the start"
                   if "fe_det" in results else "")
                + ". `fe_mc` draws the filament at random and would not evaluate it either."]
    return ["### Not measured in this record", "", *out, ""] if out else []


def mc_findings(mc) -> list[str]:
    """The breakdown deck against the efficiency and the timing targets, and what the sample can show."""
    groups = {k: mc_counts(v) for k, v in by_point(mc).items()}
    counts = list(groups.values())
    draws = len(mc.rows)
    events = sum(len(c["events"]) for c in counts)
    held = sum(len(c["detected"]) for c in counts)
    after = sum(len(c["after"]) for c in counts)
    early = sum(len(c["early"]) for c in counts)
    trips = sum(len(c["trips"]) for c in counts)
    masked = sum(len(c["masked"]) for c in counts)
    points = len(counts)
    out = [f"- **Detection efficiency by the level at the pulse's end**: {held} of {events} rupture events "
           f"({draws} draws at {points} points) hold `BD_DET` high through the end of the {M.FM_PULSE_NS:g} ns "
           f"pulse; {events - held} do not. {after} of the {events} are high at some instant at or after the "
           f"rupture, and {early} are high before it. A high at or after the rupture is not by itself a detection: "
           "the intact cell's turn-on transient raises the output at the same points (`fe_intact`)."]
    short = [k for k, c in groups.items() if len(c["detected"]) < len(c["events"])]
    out.append(f"- **Efficiency below target**: {len(short)} of {points} points have a rupture event whose output "
               "is not high at the pulse's end (target at least 99.87 % per point, 7 of 7 fixed draws)."
               + ("" if not short else " The table below gives each."))
    empty = sum(not c["events"] for c in counts)
    if empty:
        out.append(f"- **{empty} of {points} points have no rupture event** inside the pulse: efficiency is "
                   "unmeasured there.")
    untripped = [k for k, c in groups.items() if len(c["trips"]) < len(c["events"])]
    out.append(f"- The ballast drop reaches the nominal trip point ({M.MC_TRIP_V:g} V) in {trips} of {events} "
               f"events; {events - trips} never reach it, a filament weaker than the point the decision record's "
               "detection claim covers (section 6)."
               + ("" if not untripped else f" {len(untripped)} points have such a draw, marked in the table."))
    pending = sum(1 for c in counts for r in c["events"] if r in c["tripped"] and r not in c["detected"])
    out.append(f"- The comparator is still tripped at the pulse's end in {sum(len(c['tripped']) for c in counts)} "
               f"events; in {pending} of those the output is not high there, a decision still in flight or a "
               "hold that has run out.")
    d_rc = [x for c in counts for x in c["d_rc"]]
    d_dec = [x for c in counts for x in c["d_dec"]]
    delay = [x for c in counts for x in c["delay"]]
    out.append(f"- **Timing** (section 6): rupture to the trip crossing `d_rc` {span(d_rc)} ns over {len(d_rc)} "
               f"events; crossing to a new rise `d_dec` {span(d_dec)} ns over {len(d_dec)} events whose output was "
               f"not already high at the crossing; rupture to rise {span(delay)} ns over {len(delay)} events. In "
               f"{masked} events the output was already high at the crossing and stayed so: the crossing has no rise "
               "of its own to time. Where the crossing precedes the blank release, the rise is bound below by "
               "`t_release + t_gate`, and the measured release of #815 (14.49 to 34.30 ns) is the floor the table's "
               "rupture-to-rise extrema sit on.")
    in_blind = [r for c in counts for r in c["trips"] if first_ns(r, "tr") <= M.BLIND_TARGET_NS]
    out.append(f"- In {len(in_blind)} of {trips} crossings the ballast drop reaches the trip point within the "
               f"{M.BLIND_TARGET_NS:g} ns blind interval: there the rise is the release's, `t_release + t_gate`, and "
               "the latency of section 6 (a crossing after the blind interval) is not exercised. "
               + ("No crossing of this record follows the blind interval." if len(in_blind) == trips else
                  f"{trips - len(in_blind)} crossings follow it."))
    # The 20 ns limit is for a crossing after the blind interval; a crossing inside it rises at the release.
    latency = [(k, r) for k, c in groups.items() for r in c["trips"] if first_ns(r, "tr") > M.BLIND_TARGET_NS]
    unmasked = [(k, r) for k, r in latency if first_ns(r, "ht") is not None and r not in groups[k]["masked"]]
    late = sorted({k for k, r in unmasked if first_ns(r, "ht") - first_ns(r, "tr") > M.LATENCY_TARGET_NS})
    if not latency:
        out.append(f"- **Latency against the 20 ns target**: not exercised. No crossing of this record follows the "
                   f"{M.BLIND_TARGET_NS:g} ns blind interval, and the target is for a crossing after it.")
    else:
        out.append(f"- **Latency against the 20 ns target**: {len(unmasked)} unmasked crossings follow the blind "
                   f"interval, crossing to rise {span([first_ns(r, 'ht') - first_ns(r, 'tr') for _k, r in unmasked])} ns; "
                   f"**{len(late)} of {points} points** have one over {M.LATENCY_TARGET_NS:g} ns (target at most "
                   f"{M.LATENCY_TARGET_NS:g} ns from the crossing).")
    return out


def findings(results: dict) -> list[str]:
    out = []
    intact, idle, mc = (usable(results, n) for n in M.CAPTURE_DECKS)
    out += [f"- **No verdict from `{n}`**: it has no complete matrix with every reading."
            for n in M.CAPTURE_DECKS if n in results and not usable(results, n)]
    if intact:
        out += intact_findings(intact)
    if mc:
        out += mc_findings(mc)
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


MC_COLUMNS = 9          # the breakdown columns of the per-point table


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
            cells += [f"{len(c['events'])} of {c['n']}", f"{len(c['detected'])} of {len(c['events'])}",
                      f"{len(c['after'])}", f"{len(c['early'])}", f"{len(c['trips'])}",
                      span(c["bd"]), span(c["d_rc"]), span(c["d_dec"]), span(c["delay"])]
        else:
            cells += ["not run"] * MC_COLUMNS
        rows.append(cells)
    return table(["PVT point and pad", "False detect, k of N", "Intact: first high [ns]",
                  "Blind interval: intact last high [ns]", "Blind interval [clk at 20 MHz]",
                  "Ruptures, k of N draws", "High at the pulse's end, k of ruptures", "High at or after the rupture",
                  "High before the rupture", "Trip point reached, k of ruptures", "Rupture after PROG_EN [ns]",
                  "Rupture to crossing `d_rc` [ns]", "Crossing to rise `d_dec` [ns]", "Rupture to rise [ns]"],
                 rows) + [""]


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


def axis(values) -> str:
    return ", ".join(f"{v:g}" for v in sorted(set(values)))


def conditions(results: dict) -> list[str]:
    """What each deck ran under: the axes of its simulated units and the options of its saved circuit body.

    Read from the run, never from model.py: a deferred run can predate this renderer.
    """
    rows = []
    for name in M.CAPTURE_DECKS:
        res = results.get(name)
        if res is None or not res.rows:
            continue
        draws = {r.sample for r in res.rows if r.sample is not None}
        rows.append([f"`{name}`", ", ".join(dict.fromkeys(r.process for r in res.rows)),
                     axis(r.temp_c for r in res.rows), axis(r.supply["vdd"] for r in res.rows),
                     axis(r.supply["vpp"] for r in res.rows),
                     f"{len(res.rows)}" + (f" ({len(draws)} draws a point)" if draws else ""),
                     f"`{res.solver_options}`" if res.solver_options else "not read"])
    if not rows:
        return []
    return ["### Run conditions", "",
            "The axes are those of the simulated units. The ngspice options are those of the circuit body saved "
            "with the run.", "",
            *table(["Deck", "Process", "Temperature [°C]", "VDD [V]", "Pad voltage VPP [V]", "Units",
                    "ngspice options"], rows), ""]


def sections(results: dict) -> list[str]:
    head = ["## Capture decks (#816)", "", *conditions(results),
            "### Findings", "", *findings(results), *pre_level(results), ""]
    if "fe_intact" not in results and "fe_mc" not in results:
        intact = head
    else:
        intact = head + per_point_section(results)
    if "fe_intact" in results:
        intact += [
            "### A fault that is not an oxide event", "",
            "A resistor from the selected bit line to its plate line, beside a cell with its oxide intact "
            "(`fe_intact`). The detector senses conduction through the ballast and has no input that could tell "
            "this from a formed cell (`spec/breakdown-detect-decision.md` section 10).", "",
            *fault_table(results)]
    if "fe_idle" in results:
        intact += [
            "### Idle and waiting", "",
            f"`PROG_EN` low, the intact path, the pad watched for {M.FQ_WATCH_NS:g} ns after the ramp starts "
            f"(`fe_idle`). Readings start {M.FQ_SETTLED_NS:g} ns into the transient: the "
            "simulation starts with every node at 0 V under supplies already at their DC level, and that start-up "
            "is not a state the die passes through. The ramp times are the pin rise times of "
            "`sim/run3-pad-source-cell`. A slower ramp, such as a supply's own start-up, is not simulated.", "",
            *idle_table(results)]
    return intact + not_measured(results)


def per_point_section(results: dict) -> list[str]:
    intact = ["### Per PVT point and pad voltage", "",
              f"`BD_DET` is **high** at or above {M.BD_HIGH_FRAC:g} VDD.", "",
              *(["The intact cell (`fe_intact`) is one deterministic unit per line, so its count is k of 1. "
                 f"Its pulse is {M.FI_PULSE_NS:g} ns long. **First high** and **last high** are the earliest and "
                 "latest instants after `PROG_EN` at which `BD_DET` is high. The blind "
                 "interval is the last high: the output is not evidence of breakdown before it has fallen. "
                 "A ≥ marks an output still high at the end of the pulse."]
                if "fe_intact" in results else
                ["The false-detect and blind-interval columns read `not run`: `fe_intact` is not part of this "
                 "record, so neither was measured."]), "",
              *([f"The breakdown columns (`fe_mc`) take {M.MC_N} draws per line over a pulse of {M.FM_PULSE_NS:g} ns, "
                 "the length of `fe_intact`'s. A **rupture** is a draw whose model state reaches 0.5 inside the "
                 "pulse. A rupture is **high at the pulse's end** if `BD_DET` is still high there: the intact "
                 "cell's own assertion has ended by then at every point (`fe_intact`), so that level is the "
                 "filament's, and it is the efficiency reading. **High at or after the rupture** is the looser "
                 "reading, which the intact cell's turn-on transient also produces; **high before the rupture** "
                 "cannot be caused by it. **Trip point reached** counts the ruptures whose ballast drop comes to "
                 f"the nominal trip point, {M.MC_TRIP_V:g} V. `d_rc` is rupture to that crossing, `d_dec` the "
                 "crossing to a rise of the output's own (a draw already high at the crossing has none), against "
                 "the 20 ns latency limit, and rupture to rise the whole interval. A `-` is a column with no draw "
                 "to read."]
                if "fe_mc" in results else
                ["The breakdown columns read `not run`: `fe_mc` is not part of this record."]), "",
              *point_table(results)]
    return intact


def render(rid: str, results: dict, prov: dict, note: str | None, supersedes: str | None,
           status: list[str]) -> str:
    source = supersedes or rid
    parts = [SCOPE[n] for n in M.CAPTURE_DECKS if n in prov["decks"]]
    scope = parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]
    out = [f"# Breakdown detector: {scope} — record `{rid}`", "",
           f"- **Record ID**: `{rid}`",
           f"- **Timestamp / author**: {rid[:15]} / {'Doctor' if supersedes else 'Builder'}.",
           "- **Claim**: issue #816, part 4 of #783. Targets are from section 6 of "
           "`spec/breakdown-detect-decision.md`.",
           f"- **Netlist provenance**: schematic at `{prov['git_sha']}` "
           f"({'dirty' if prov['dirty'] else 'clean'} tree). Frozen DUTs in "
           f"`sim/breakdown-detect/netlist-snapshots/{source}.spice`.",
           "- **Links**: decks in `sim/breakdown-detect/benches.py`; raw fleet evidence in "
           f"`manifests/artifacts/breakdown-detect-{source}.manifest.json`.",
           f"- **Statistical convention**: {convention(prov['decks'])}",
           "- **Corner matrix run**: process, temperature, VDD and pad voltage of each deck are under \"Run "
           "conditions\" below, with its solver options.",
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
