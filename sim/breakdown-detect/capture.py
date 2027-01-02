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
written from it. Nor is one written from a joint stamp of `fe_mc` that held
outside one of the conditions it joins (SUBSETS) or is missing at an instant
both of them held (JOINTS), or from a level at the pulse's end that
contradicts the stamps of the same quantity.

A stamp is the MAX over the solver's samples, and the last of them lies up to
one time step before the window's end. An end level is interpolated at the end
itself. The model state and the ballast drop can therefore reach their
threshold at the end and leave no stamp: check_ends refuses what one step
cannot explain, and mc_counts reports the rest apart, without an instant.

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

#: Two stamps nearer than this are one instant [ns]: under any time step, over the seven digits ngspice prints.
SAME_NS = 0.001

#: A rise of `fe_mc` this near the intact cell's first high comes with the intact turn-on [ns]: two 20 ps steps.
SAME_RISE_NS = 0.04

#: The relative rounding of a printed level: seven digits.
LEVEL_TOL = 1e-5

#: How far before the pulse's end a level read there can have been stamped last [ns]: a few 20 ps steps.
END_TOL_NS = 0.1

#: The model state from which the cell counts as broken down: the `bd` stamp's condition (benches.fe_mc_body).
RUPTURE_ST = 0.5
#: An end level one 20 ps step cannot reach from below its threshold. The state's completion term alone needs about
#: 0.25 ns from 0.5 to 1; the ballast drop would have to rise by the whole trip voltage in the step.
ST_CLEAR, DROP_CLEAR_V = 0.75, 2 * M.MC_TRIP_V

#: fe_mc's joint stamps and the conditions each one joins (benches.fe_mc_body): it can hold only while they do.
SUBSETS = {"fe_mc": (("tr", "bd"), ("hd", "hi"), ("hd", "bd"), ("ht", "tr"), ("ht", "hd"))}
#: Each joint stamp of two stamped conditions: it holds at every instant both of them do.
JOINTS = {"fe_mc": (("hd", "hi", "bd"), ("ht", "tr", "hd"))}
#: Conditions that never lapse once they hold: the model latches its breakdown state.
LATCHED = {"bd"}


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
    """Raise ValueError if a stamp pair of a unit is contradictory, or two pairs contradict each other."""
    suffix = "_last"
    for name in sorted(row.required_names):
        if name.endswith(suffix):
            held_ns(row, name.removesuffix(suffix))
    for part, whole in SUBSETS.get(row.deck, ()):
        inner, outer = held_ns(row, part), held_ns(row, whole)
        if inner is None:
            continue
        if outer is None or inner[0] < outer[0] - STAMP_TOL_NS or inner[1] > outer[1] + STAMP_TOL_NS:
            held = "never held" if outer is None else f"held from {outer[0]:g} to {outer[1]:g} ns"
            raise ValueError(f"{row.deck} {M.setting(row)}: contradictory stamps: {part} held from {inner[0]:g} to "
                             f"{inner[1]:g} ns after PROG_EN and can hold only while {whole} does, which {held}")
    for joint, a, b in JOINTS.get(row.deck, ()):
        held = held_ns(row, joint)
        for t in common_instants(row, a, b):
            if held is None or not held[0] - STAMP_TOL_NS <= t <= held[1] + STAMP_TOL_NS:
                seen = "never held" if held is None else f"held from {held[0]:g} to {held[1]:g} ns"
                raise ValueError(f"{row.deck} {M.setting(row)}: contradictory stamps: {a} and {b} both held at {t:g} ns "
                                 f"after PROG_EN, and {joint}, which holds whenever they do, {seen}")
    for tag in {"fe_intact": [t for t, _ in M.FAULTS], "fe_mc": [None]}.get(row.deck, ()):
        key, end = f"{tag}_hi" if tag else "hi", STOP_NS[row.deck] - T0_NS
        last, level = last_ns(row, key), row.get(end_name(tag))
        stamped = last is not None and last >= end - END_TOL_NS
        if (high_at_end(row, tag) and not stamped) or (level <= M.BD_LOW_V and last is not None and last >= end - SAME_NS):
            raise ValueError(f"{row.deck} {M.setting(row)}: contradictory stamps: {end_name(tag)} = {level:g} V at the "
                             f"pulse's end, and {key} " + ("never held" if last is None else f"last held at {last:g} ns"))
        if tag:
            peak, high, opens = row.get(f"{tag}_mx_end"), M.BD_HIGH_FRAC * row.supply["vdd"], end - 50.0
            if ((last is not None and last > opens + END_TOL_NS and peak < high * (1 - LEVEL_TOL))
                    or ((last is None or last < opens - END_TOL_NS) and peak > high * (1 + LEVEL_TOL))):
                raise ValueError(f"{row.deck} {M.setting(row)}: contradictory stamps: {tag}_mx_end = {peak:g} V over the "
                                 f"last 50 ns, and {key} " + ("never held" if last is None else f"last held at {last:g} ns"))
    if row.deck == "fe_mc":
        check_ends(row)


def check_ends(row) -> None:
    """Raise ValueError where `fe_mc`'s state and ballast drop at the pulse's end contradict its stamps."""
    end, state, drop = STOP_NS[row.deck] - T0_NS, row.get("st_end"), row.get("dbal_end")

    def near(key: str, tol: float = END_TOL_NS) -> bool:
        last = last_ns(row, key)
        return last is not None and last >= end - tol

    def refuse(why: str) -> None:
        raise ValueError(f"{row.deck} {M.setting(row)}: contradictory stamps: {why}")

    bd = held_ns(row, "bd")
    if bd and not (near("bd") and state >= RUPTURE_ST):
        refuse(f"bd last held at {bd[1]:g} ns after PROG_EN with st_end = {state:g}, and the model latches its "
               "breakdown state to the pulse's end")
    if not bd and state >= ST_CLEAR:
        refuse(f"st_end = {state:g} at the pulse's end, and bd never held")
    if bd and drop >= DROP_CLEAR_V and not near("tr"):
        refuse(f"dbal_end = {drop:g} V at the pulse's end, and tr did not hold in the steps before it")
    if near("tr", SAME_NS) and drop <= M.MC_TRIP_V / 2:
        refuse(f"dbal_end = {drop:g} V at the pulse's end, and tr held up to it")
    # the last stamps can differ by a step, which common_instants does not join: at the end the levels show the overlap
    for joint, part in (("hd", "bd"), ("ht", "tr")):
        if high_at_end(row) and near(part) and (part == "bd" or drop >= M.MC_TRIP_V) and not near(joint):
            refuse(f"det_end is high and {part} held at the pulse's end, and {joint}, which holds whenever both do, did not")


def common_instants(row, a: str, b: str) -> list[float]:
    """The instants [ns after PROG_EN] the stamps show conditions `a` and `b` both held.

    A stamp pair shows its condition at its first and last instant only, and a
    latched one at every instant between.
    """
    one, two = held_ns(row, a), held_ns(row, b)
    if one is None or two is None:
        return []

    def shown(t: float, key: str, held: tuple[float, float]) -> bool:
        return (held[0] - SAME_NS <= t <= held[1] + SAME_NS if key in LATCHED
                else any(abs(t - x) <= SAME_NS for x in held))

    return [t for t in one if shown(t, b, two)] + [t for t in two if shown(t, a, one)]


def first_ns(row, key: str) -> float | None:
    """The earliest instant after PROG_EN [ns] the condition `key` held; None if it never did."""
    held = held_ns(row, key)
    return held and held[0]


def last_ns(row, key: str) -> float | None:
    """The latest instant after PROG_EN [ns] the condition `key` held; None if it never did."""
    held = held_ns(row, key)
    return held and held[1]


def end_name(tag: str | None) -> str:
    """The reading of `BD_DET` at the pulse's end: of copy ``tag`` of `fe_intact`, or of `fe_mc`'s one copy (None)."""
    return f"{tag}_det_end" if tag else "det_end"


def high_at_end(row, tag: str | None = None) -> bool:
    """Whether `BD_DET` is high at the pulse's end: the level there, not a last stamp near it."""
    return (row.get(end_name(tag)) or 0.0) >= M.BD_HIGH_FRAC * row.supply["vdd"]


def low_through_end(row, tag: str) -> bool:
    """Whether copy ``tag`` of `fe_intact` is at most `BD_LOW_V` over the last 50 ns and at the pulse's end.

    The window's MAX stops at its last sample, up to a step before the end, so the level at the end is read too.
    """
    return max(row.get(f"{tag}_mx_end"), row.get(end_name(tag))) <= M.BD_LOW_V


def high_through_end(row, tag: str) -> bool:
    """Whether copy ``tag`` of `fe_intact` is high over the last 50 ns and at the pulse's end."""
    return high_at_end(row, tag) and row.get(f"{tag}_mn_end") >= M.BD_HIGH_FRAC * row.supply["vdd"]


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


def crossing_ns(row) -> float | None:
    """The instant [ns] the ballast drop is seen to rise through `MC_TRIP_V` behind the rupture, else None.

    `tr` stamps the first instant the drop is at or above the trip point behind
    the rupture, which is a crossing only if the drop was below it at the
    rupture. A `tr` that starts with `bd` is a drop already there (the line's
    own charging holds it there first): no crossing was observed.
    """
    bd, tr = first_ns(row, "bd"), first_ns(row, "tr")
    return tr if bd is not None and tr is not None and tr > bd + STAMP_TOL_NS else None


def rise_after(row, cross: float) -> tuple[str, float | None]:
    """What the output did after a crossing: ("rise", its instant [ns]), or ("masked" | "absent" | "unresolved", None).

    `hd` and `ht` are compared with the crossing itself: the span from first to
    last high may hold a gap. ``masked`` is high at the crossing. An output first
    high behind the rupture after the crossing rose there, whatever the drop did
    since. An output high between the rupture and the crossing and low at the
    crossing was either never high again (``absent``) or rose at an instant no
    stamp holds (``unresolved``): `ht` needs the drop above the trip point too, so
    where the drop fell and came back its first instant can be long after the rise.
    """
    hd, ht = held_ns(row, "hd"), held_ns(row, "ht")
    if hd is None:
        return "absent", None
    if hd[0] > cross + STAMP_TOL_NS:
        return "rise", hd[0]
    if ht is not None and ht[0] <= cross + STAMP_TOL_NS:
        return "masked", None
    return ("unresolved", None) if hd[1] > cross + STAMP_TOL_NS else ("absent", None)


def proxy_latency(cross: float, kind: str, rise: float | None) -> str:
    """One crossing after `BLIND_TARGET_NS` against `LATENCY_TARGET_NS`: met, late, absent, cut, masked or unresolved.

    ``absent`` is no rise with the whole deadline observed; ``cut`` is no rise
    before a pulse that ends ahead of the deadline, which misses nothing.
    """
    if kind == "rise":
        return "late" if rise - cross > M.LATENCY_TARGET_NS + STAMP_TOL_NS else "met"
    if kind == "absent" and cross + M.LATENCY_TARGET_NS > M.FM_PULSE_NS + STAMP_TOL_NS:
        return "cut"
    return kind


def mc_counts(rows) -> dict:
    """The Monte Carlo draws of one PVT point and pad voltage.

    ``events`` are the draws whose model state is stamped at 0.5 or above inside
    the pulse (the ruptures). ``at_end`` are those that reach it only at the
    pulse's end, behind the last stamp: no instant and no output after it was
    seen, so they enter no other count. ``held`` are those with `BD_DET` still high at the pulse's end:
    a count of levels, the filament's only where the intact control is low
    there (controls). ``after`` counts high at any instant at or after the
    rupture, ``early`` high before it. ``trips`` are the events whose ballast
    drop is at `MC_TRIP_V` or above behind the rupture, ``above`` those already
    there at the rupture, ``crossed`` those seen to cross it and ``trip_end``
    those there only at the pulse's end, whose crossing has no instant. ``d_rc`` is
    rupture to crossing, ``d_dec`` crossing to rise, ``delay`` rupture to rise
    (an output high at the rupture has none). ``proxy`` holds the draws whose
    crossing follows `BLIND_TARGET_NS`, by proxy_latency.
    """
    events = [r for r in rows if first_ns(r, "bd") is not None]
    after = [r for r in events if first_ns(r, "hd") is not None]
    stamped = [r for r in events if first_ns(r, "tr") is not None]
    trip_end = [r for r in events if first_ns(r, "tr") is None and r.get("dbal_end") >= M.MC_TRIP_V]
    crossed = [(r, crossing_ns(r)) for r in stamped if crossing_ns(r) is not None]
    rises = [(r, cross, *rise_after(r, cross)) for r, cross in crossed]
    proxy: dict = {k: [] for k in ("met", "late", "absent", "cut", "masked", "unresolved")}
    for r, cross, kind, rise in rises:
        if cross > M.BLIND_TARGET_NS:
            proxy[proxy_latency(cross, kind, rise)].append(r)
    return {"n": len(rows), "events": events, "after": after, "trips": stamped + trip_end, "trip_end": trip_end,
            "at_end": [r for r in rows if first_ns(r, "bd") is None and r.get("st_end") >= RUPTURE_ST],
            "early": [r for r in events if first_ns(r, "hi") is not None and first_ns(r, "hi") < first_ns(r, "bd")],
            "above": [r for r in stamped if crossing_ns(r) is None],
            "crossed": [r for r, _cross in crossed],
            "kinds": {k: [r for r, _c, kind, _t in rises if kind == k] for k in ("rise", "masked", "absent", "unresolved")},
            "proxy": proxy,
            "held": [r for r in events if high_at_end(r)],
            "tripped": [r for r in events if (r.get("cmp_end") or 0.0) >= M.BD_HIGH_FRAC * r.supply["vdd"]],
            "bd": [first_ns(r, "bd") for r in events],
            "d_rc": [cross - first_ns(r, "bd") for r, cross in crossed],
            "d_dec": [rise - cross for _r, cross, kind, rise in rises if kind == "rise"],
            "delay": [first_ns(r, "hd") - first_ns(r, "bd") for r in after
                      if first_ns(r, "hd") > first_ns(r, "bd") + STAMP_TOL_NS]}


def controls(intact) -> dict:
    """Per PVT point and pad voltage, the intact cell of a complete `fe_intact` at the pulse's end.

    ``low`` is a measured low, at most `BD_LOW_V` through the last 50 ns, the end
    included; ``high`` is high at the end; ``unsettled`` is neither. A level of
    `fe_mc` is attributed to the filament only at a ``low`` point. A point that
    is not a key has no control.
    """
    return {point(r): "high" if high_at_end(r, "in") else "low" if low_through_end(r, "in") else "unsettled"
            for r in intact.rows} if intact else {}


def rises_beside_intact(mc, intact) -> tuple[list[float], int, int]:
    """Each new rise behind a rupture, against the intact cell's first high at the same point.

    -> (the rise less the intact cell's first high [ns], for the rises within
    `SAME_RISE_NS` of it; the rises apart from it; the rises at a point whose
    intact cell is never high, or that has no intact control). A rise in the
    first group comes when the output would have risen with no rupture, so its
    delay from the rupture is not the detector's response to it.
    """
    first = {point(r): first_ns(r, "in_hi") for r in intact.rows} if intact else {}
    same, apart, alone = [], 0, 0
    for r in mc.rows:
        bd, rise = first_ns(r, "bd"), first_ns(r, "hd")
        if bd is None or rise is None or rise <= bd + STAMP_TOL_NS:
            continue                                            # no new rise: mc_counts gives it no delay either
        ref = first.get(point(r))
        if ref is None:
            alone += 1
        elif abs(rise - ref) <= SAME_RISE_NS + SAME_NS:
            same.append(rise - ref)
        else:
            apart += 1
    return same, apart, alone


def rise_attribution(mc, intact) -> str:
    """What the rupture-to-rise interval of this record measures, given the intact cell's own turn-on."""
    same, apart, alone = rises_beside_intact(mc, intact)
    total = len(same) + apart + alone
    if not total:
        return ""
    if not intact:
        return (" **The rupture-to-rise interval is not attributed to the rupture**: this record has no intact control, "
                "and the intact cell's own turn-on can raise the output at the same instant.")
    text = (f" **{len(same)} of the {total} rises come at the intact cell's own first high** at the same point, within "
            f"{SAME_RISE_NS:g} ns" + (f" (largest difference {max(map(abs, same)):.2g} ns)" if same else "") + ".")
    if same:
        text += (" There the output rises when it would have risen with no rupture: the interval is the intact turn-on less "
                 "the instant of the rupture, its spread within a point is the spread of the rupture, and it is not a "
                 "response time.")
    if len(same) == total:
        return text + (" **This run measures no rise delay caused by a breakdown.** Only the level at the pulse's end, "
                       "beside a low intact control, separates the filament from the turn-on transient.")
    return text + (f" {apart} rise apart from it and {alone} at a point whose intact cell is never high.")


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
        latest = max(bad, key=lambda r: first_ns(r, "in_hi"))
        last = max(bad, key=lambda r: last_ns(r, "in_hi"))
        held = sum(high_at_end(r, "in") for r in bad)
        bound = "at least " if held else ""         # an output high at the pulse's end has no last high
        where = ("every PVT point and pad voltage" if len(bad) == n
                 else "the points marked 1 of 1 in the table below")
        out = [f"- **False detect on the intact cell: {len(bad)} of {n} units** assert (target 0), at {where}. "
               f"Earliest first high: {at(first, first_ns(first, 'in_hi'))}. Latest first high: "
               f"{at(latest, first_ns(latest, 'in_hi'))}. Latest last high: "
               f"{bound}{at(last, last_ns(last, 'in_hi'))}. {held} of them are still high at the end of the "
               f"{M.FI_PULSE_NS:g} ns pulse."]
        late = [r for r in bad if late_false_detect(r)]
        if late:
            short = min(late, key=lambda r: last_ns(r, "in_hi"))
            out.append(f"- **Blind interval over target: {len(late)} of {n} units** read high later than "
                       f"{M.BLIND_TARGET_NS:g} ns after `PROG_EN` (target at most {M.BLIND_TARGET_NS:g} ns). "
                       f"Among them the last high is shortest, {at(short, last_ns(short, 'in_hi'))} "
                       f"({cycles(last_ns(short, 'in_hi'))} `clk` at 20 MHz), and longest, "
                       f"{bound}{at(last, last_ns(last, 'in_hi'))} ({cycles(last_ns(last, 'in_hi'))} `clk`). "
                       "The table below gives every point.")
        out.append("- While the intact cell reads high, a high output does not separate a cell that has broken down "
                   "from one that has not. "
                   + (f"At {held} of {n} points the intact cell is still high at the end of its {M.FI_PULSE_NS:g} ns "
                      "pulse, the length of the `fe_mc` pulse: its last high there is a lower bound, and a high "
                      "output of that deck at its pulse's end does not show a breakdown at those points."
                      if held else
                      f"At every point the intact cell stops reading high before the end of its {M.FI_PULSE_NS:g} ns pulse, "
                      f"its last high at most {last_ns(last, 'in_hi'):.4g} ns after `PROG_EN` "
                      f"({cycles(last_ns(last, 'in_hi'))} `clk`)."))
    low = sum(state == "low" for state in controls(intact).values())
    out.append(f"- **Control for `fe_mc`**: the intact cell is a measured low, at most {M.BD_LOW_V:g} V through the last "
               f"50 ns of the pulse, at {low} of {n} points. At the other {n - low} a high output of `fe_mc` at its "
               "pulse's end is ambiguous.")
    paths = []
    for tag, ohms in M.FAULTS[1:]:
        asserted = sum(first_ns(r, f"{tag}_hi") is not None for r in intact.rows)
        high = sum(high_through_end(r, tag) for r in intact.rows)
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


def mc_findings(mc, intact=None) -> list[str]:
    """The breakdown deck against the efficiency and the timing targets, and what the sample can show.

    ``intact`` is the complete `fe_intact` result of the same record, or None.
    """
    groups = {k: mc_counts(v) for k, v in by_point(mc).items()}
    counts = list(groups.values())
    draws = len(mc.rows)

    def total(key: str) -> int:
        return sum(len(c[key]) for c in counts)

    events, held, trips, crossed = (total(k) for k in ("events", "held", "trips", "crossed"))
    points = len(counts)
    out = [f"- **`BD_DET` at the pulse's end**: {held} of {events} rupture events ({draws} draws at {points} points) "
           f"hold it high through the end of the {M.FM_PULSE_NS:g} ns pulse; {events - held} do not. "
           f"{total('after')} of the {events} are high at some instant at or after the rupture, and {total('early')} "
           "are high before it."]
    if total("at_end"):
        out.append(f"- **{total('at_end')} more draws reach the broken-down state only at the pulse's end**, inside the last "
                   "time step: the rupture has no stamp and no output after it was seen. They are in no other count here.")
    control = controls(intact)
    at_end = {s: sum(len(c["held"]) for k, c in groups.items() if control.get(k) == s)
              for s in ("low", "high", "unsettled")}
    if not control:
        out.append("- **No intact control in this record**: it holds no complete `fe_intact`, and none of the "
                   f"{held} high levels is attributed to the filament.")
    else:
        out.append(f"- **Attribution, by point**: {at_end['low']} of the {held} high levels are at points whose intact "
                   f"cell (`fe_intact`) is a measured low (at most {M.BD_LOW_V:g} V) through the last 50 ns of the same "
                   f"pulse, and are the filament's. {at_end['high']} are at points whose intact cell is still high at the "
                   f"end and {at_end['unsettled']} at points where it is neither: ambiguous, not detections.")
    never = [(k, r) for k, c in groups.items() for r in c["events"] if first_ns(r, "hd") is None]
    near = sum(first_ns(r, "bd") > M.FM_PULSE_NS - M.LATENCY_TARGET_NS for _k, r in never)
    out.append("- **Detection efficiency: no verdict.** Section 6 asks for an output high for at least "
               f"{M.ASSERT_MIN_NS:g} ns (2 `clk` at 20 MHz) from its rise, or until the pulse ends. This deck stamps a first and a last high, not how long a "
               "high lasts, so an output that is low at the pulse's end is not a failure for that alone. Of the "
               f"{events} ruptures, {at_end['low']} are shown detected (high at the end, intact control low); "
               f"{len(never)} are never high at or after the rupture, at {len({k for k, _r in never})} of {points} points, "
               f"and are not detected ({near} of them rupture in the last {M.LATENCY_TARGET_NS:g} ns of the pulse); "
               f"{events - at_end['low'] - len(never)} are undetermined, {held - at_end['low']} high at the end without a "
               f"low control and {events - held - len(never)} high at or after the rupture but not at the end.")
    empty = sum(not c["events"] for c in counts)
    if empty:
        out.append(f"- **{empty} of {points} points have no rupture event** stamped inside the pulse: efficiency "
                   "is unmeasured there.")
    untripped = sum(len(c["trips"]) < len(c["events"]) for c in counts)
    out.append(f"- The ballast drop is at the nominal trip point ({M.MC_TRIP_V:g} V) or above behind the rupture in "
               f"{trips} of {events} events; {events - trips} never reach it"
               + (f", at {untripped} points, marked in the table" if untripped else "") + ". "
               f"In {crossed} the drop is seen to rise through it. In {total('above')} it was already there at the "
               "rupture: no crossing was observed, and they enter no crossing time."
               + (f" In {total('trip_end')} it is there only at the pulse's end, inside the last time step: a crossing "
                  "without an instant, in no crossing time either." if total("trip_end") else ""))
    pending = sum(1 for c in counts for r in c["tripped"] if not high_at_end(r))
    out.append(f"- The comparator is still tripped at the pulse's end in {total('tripped')} "
               f"events; in {pending} of those the output is not high there, a decision still in flight or a "
               "hold that has run out.")
    d_rc, d_dec, delay = ([x for c in counts for x in c[k]] for k in ("d_rc", "d_dec", "delay"))
    kinds = {k: sum(len(c["kinds"][k]) for c in counts) for k in counts[0]["kinds"]}
    out.append(f"- **Timing**: rupture to crossing `d_rc` {span(d_rc)} ns over {len(d_rc)} events; crossing to a new "
               f"rise `d_dec` {span(d_dec)} ns over {len(d_dec)} events; rupture to a new rise {span(delay)} ns over "
               f"{len(delay)} events. Of the {crossed} crossings, {kinds['masked']} find the output already high, "
               f"{kinds['absent']} have no rise before the pulse ends, and {kinds['unresolved']} have a later high the "
               f"stamps cannot time. {events - total('after')} ruptures are never followed by a high output."
               + rise_attribution(mc, intact))
    proxy = {k: sum(len(c["proxy"][k]) for c in counts) for k in counts[0]["proxy"]}
    follow = sum(proxy.values())
    out.append("- **The section 6 latency and rupture-to-rise bounds are not evaluated.** Both are set from the "
               f"detector's own trip and release. This deck stamps the nominal {M.MC_TRIP_V:g} V and no release, and "
               "record `20261227-163351-24e8de3` shows that the actual ones differ by corner (releases from 14.49 to "
               f"34.3 ns). In {crossed - follow} of {crossed} crossings the drop crosses within {M.BLIND_TARGET_NS:g} ns "
               "of `PROG_EN`: the rise can then wait for the release, or follow a decision still in flight at it.")
    if not follow:
        out.append(f"- **Proxy for the latency** (nominal {M.MC_TRIP_V:g} V trip, {M.BLIND_TARGET_NS:g} ns blind "
                   "interval): not exercised, no observed crossing follows the interval.")
        return out
    missed = [k for k, c in groups.items() if c["proxy"]["late"] or c["proxy"]["absent"]]
    late = [(rise_after(r, crossing_ns(r))[1] - crossing_ns(r), r) for c in counts for r in c["proxy"]["late"]]
    slowest = max(late, key=lambda x: x[0], default=None)
    out.append(f"- **Proxy for the latency** (nominal {M.MC_TRIP_V:g} V trip, {M.BLIND_TARGET_NS:g} ns blind interval, "
               f"{M.LATENCY_TARGET_NS:g} ns deadline): {follow} crossings follow the interval. "
               f"**{proxy['late'] + proxy['absent']} miss the deadline, at {len(missed)} of {points} points**: "
               f"{proxy['late']} rise late and {proxy['absent']} never rise; {proxy['met']} meet it. Not evaluated: "
               f"{proxy['masked']} already high at the crossing, {proxy['cut']} whose pulse ends before the deadline, "
               f"{proxy['unresolved']} untimed."
               + (f" The slowest rise takes {at(slowest[1], slowest[0])}." if slowest else "")
               + (" The table below gives each point." if missed else ""))
    return out


def findings(results: dict) -> list[str]:
    out = []
    intact, idle, mc = (usable(results, n) for n in M.CAPTURE_DECKS)
    out += [f"- **No verdict from `{n}`**: it has no complete matrix with every reading."
            for n in M.CAPTURE_DECKS if n in results and not usable(results, n)]
    if intact:
        out += intact_findings(intact)
    if mc:
        out += mc_findings(mc, intact)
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


MC_COLUMNS = 12         # the breakdown columns of the per-point table


def point_table(results: dict) -> list[str]:
    """The record's main table: one line per PVT point and pad voltage."""
    intact, mc = usable(results, "fe_intact"), usable(results, "fe_mc")
    if not intact and not mc:
        return ["Neither deck has a complete matrix.", ""]
    ip = by_point(intact) if intact else {}
    mp = by_point(mc) if mc else {}
    control = controls(intact)
    rows = []
    for key in (ip or mp):
        cells = [point_label(key)]
        if key in ip:
            row = ip[key][0]
            last = last_ns(row, "in_hi")
            if last is None:
                cells += ["0 of 1", "-", "0", "0"]
            else:
                bound = "≥" if high_at_end(row, "in") else ""
                cells += ["1 of 1", f"{first_ns(row, 'in_hi'):.4g}", bound + f"{last:.4g}", bound + cycles(last)]
        else:
            cells += ["not run"] * 4
        if key in mp:
            c = mc_counts(mp[key])
            mark = {"low": "", "high": " (ambiguous: intact high)", "unsettled": " (ambiguous: intact not low)",
                    None: " (no intact control)"}[control.get(key)]
            p = {k: len(v) for k, v in c["proxy"].items()}
            judged, skipped = p["met"] + p["late"] + p["absent"], p["masked"] + p["cut"] + p["unresolved"]
            cells += [f"{len(c['events'])} of {c['n']}" + (f" (+{len(c['at_end'])} at the end only)" if c["at_end"] else ""),
                      f"{len(c['held'])} of {len(c['events'])}{mark}",
                      f"{len(c['after'])}", f"{len(c['early'])}", f"{len(c['trips'])}", f"{len(c['crossed'])}",
                      span(c["bd"]), span(c["d_rc"]), span(c["d_dec"]), span(c["delay"]),
                      f"{p['late'] + p['absent']} of {judged}"
                      + (f" ({p['late']} late, {p['absent']} absent)" if p["late"] + p["absent"] else ""),
                      f"{skipped}"]
        else:
            cells += ["not run"] * MC_COLUMNS
        rows.append(cells)
    return table(["PVT point and pad", "False detect, k of N", "Intact: first high [ns]",
                  "Blind interval: intact last high [ns]", "Blind interval [clk at 20 MHz]",
                  "Ruptures, k of N draws", "High at the pulse's end, k of ruptures", "High at or after the rupture",
                  "High before the rupture", "Trip point reached, k of ruptures", "Crossings observed",
                  "Rupture after PROG_EN [ns]",
                  "Rupture to crossing `d_rc` [ns]", "Crossing to rise `d_dec` [ns]", "Rupture to rise [ns]",
                  "Proxy deadline missed, k of crossings evaluated", "Proxy: crossings not evaluated"],
                 rows) + [""]


def fault_table(results: dict) -> list[str]:
    res = usable(results, "fe_intact")
    if not res:
        return ["`fe_intact` has no complete matrix.", ""]
    rows = []
    for tag, ohms in M.FAULTS:
        n = len(res.rows)
        asserted = sum(first_ns(r, f"{tag}_hi") is not None for r in res.rows)
        high = sum(high_through_end(r, tag) for r in res.rows)
        low = sum(low_through_end(r, tag) for r in res.rows)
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
        lines, units = len(res.rows), sum(r.units for r in res.rows)
        draws = {r.sample for r in res.rows if r.sample is not None}
        count = f"{units}" if units == lines else (
            f"{units} ({lines} lines, {axis(r.units for r in res.rows)} units a point)")
        rows.append([f"`{name}`", ", ".join(dict.fromkeys(r.process for r in res.rows)),
                     axis(r.temp_c for r in res.rows), axis(r.supply["vdd"] for r in res.rows),
                     axis(r.supply["vpp"] for r in res.rows),
                     count + (f" ({len(draws)} draws a point)" if draws else ""),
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
              *(["The intact cell (`fe_intact`) is one deterministic unit per line, so its count is k of 1; "
                 "a line joins the point's four units, run one copy to a unit (the intact cell, and the cell "
                 "beside each shunt). "
                 f"Its pulse is {M.FI_PULSE_NS:g} ns long. **First high** and **last high** are the earliest and "
                 "latest instants after `PROG_EN` at which `BD_DET` is high. The blind "
                 "interval is the last high: the output is not evidence of breakdown before it has fallen. "
                 "A ≥ marks an output still high at the end of the pulse."]
                if "fe_intact" in results else
                ["The false-detect and blind-interval columns read `not run`: `fe_intact` is not part of this "
                 "record, so neither was measured."]), "",
              *([f"The breakdown columns (`fe_mc`) take {M.MC_N} draws per line over a pulse of {M.FM_PULSE_NS:g} ns, "
                 "the length of `fe_intact`'s. A **rupture** is a draw whose model state reaches 0.5 inside the "
                 "pulse. It is **high at the pulse's end** if `BD_DET` is still high there. That level is the "
                 f"filament's only where the intact cell (`fe_intact`) is at most {M.BD_LOW_V:g} V through the last 50 ns "
                 "of the same pulse; a point without that control, or with the intact cell not low, is marked. An output "
                 "not high at the end is not by itself a missed detection. **High at or after the rupture** is "
                 "the looser reading, which the intact cell's turn-on transient also produces; **high before the "
                 "rupture** cannot be caused by it. **Trip point reached** counts the ruptures behind which the "
                 f"ballast drop is at the nominal trip point, {M.MC_TRIP_V:g} V, or above; **crossings observed** are "
                 "those where it was below at the rupture. `d_rc` is rupture to that crossing, `d_dec` the crossing "
                 "to a new rise of the output, and rupture to rise the whole interval; an output already high has no "
                 "new rise. A rise at the intact cell's first high is the turn-on transient's, and its interval is no "
                 "response time (Findings, Timing). "
                 f"The **proxy** takes the crossings later than {M.BLIND_TARGET_NS:g} ns after `PROG_EN` "
                 f"against {M.LATENCY_TARGET_NS:g} ns: late, or absent with the whole deadline inside the pulse. It "
                 "uses the nominal trip and blind interval, not the detector's own, and is not the section 6 verdict. "
                 "Not evaluated are an output already high, a pulse that ends before the deadline and a rise the "
                 "stamps cannot time."]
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
