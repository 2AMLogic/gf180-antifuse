#!/usr/bin/env python3
"""sim/breakdown-detect render.py -- the Markdown record renderer.

Writes the append-only summary of one run from the decks' saved reports: the
provenance and the corner matrix; what a detector on the leg could read and
the rules the record applies (section 1); the verdicts, which observables
separate an intact cell from a broken-down one at every corner and quantile,
with one common threshold, and from which instant (section 2); the intact
cell through the edge and its settle time (section 3); one table per
observable for each drive orientation, the intact and the formed ranges per
PVT point and pad voltage (sections 4 and 5); the separation against time
(section 6); and the selected cell's own nodes (section 7). Every number is a
reading of a saved report; a threshold is the midpoint of two readings, taken
here, never simulated. A missing reading is no verdict, never a pass.
Imports one-way from model.py; nothing in model.py imports this module.
"""

from __future__ import annotations

import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_bd_model") or load_module(THIS_DIR / "model.py", "sim_bd_model")

DECKS = ("sig_bl", "sig_pl")
SECTION = {"sig_bl": 4, "sig_pl": 5}
SHORT = {"vrbt": "V(RB_TOP)", "vbl": "V(BL)", "dsw": "switch drop", "dbal": "ballast drop",
         "ivpp": "leg current, VPP feed", "ibl": "leg current, BL branch"}
OBS = {o.key: o for o in M.OBS}
MISSING = "a reading is missing; no verdict"


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------

def table(header: list[str], rows: list[list[str]]) -> str:
    """A GitHub Markdown table; every cell is already text and pipe-free."""
    if any(len(r) != len(header) for r in rows):
        raise ValueError("table shape")
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(out)


def num(o, x: float | None) -> str:
    """One reading in its observable's unit: a node voltage to the mV, a drop to 100 uV, a current in A."""
    if x is None:
        return "n/a"
    if o.unit == "A":
        return f"{x:.1e}"
    return f"{x:.3f}" if o.key in ("vrbt", "vbl") else f"{x:.4f}"


def span(o, lo: float | None, hi: float | None) -> str:
    if lo is None or hi is None:
        return "n/a"
    return f"{num(o, lo)} .. {num(o, hi)}"


def rng(vals) -> tuple[float | None, float | None]:
    vals = list(vals)
    return (min(vals), max(vals)) if vals and None not in vals else (None, None)


def select(rows, **supply) -> list:
    return [r for r in rows if all(r.supply.get(k) == v for k, v in supply.items())]


def supply_text(x: float | None) -> str:
    return "n/a" if x is None else f"{x:g}"


def vtag(v: float) -> str:
    return f"{v:g} V"


def zs(z: float) -> str:
    """A filament draw in signed sigmas: -3 .. -1, 0 at the median, +1 .. +3."""
    return "0" if z == 0 else f"{z:+g}"


def amps(x: float | None) -> str:
    """A current in amperes, or the missing marker."""
    return "n/a" if x is None else f"{x:.1e}"


def ohm(x: float) -> str:
    """A resistance in ohm, never in exponent notation."""
    return f"{x:.0f}" if abs(x) >= 1000 else f"{x:.4g}"


def unit_label(o) -> str:
    return f"{o.name} [{o.unit}]"


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------

def deck_status(name: str, results: dict) -> str:
    res = results.get(name)
    if res is None:
        return f"**{name}**: not run in this record."
    jobs = ", ".join(str(j) for j in M.job_ids(res)) or "no job record"
    versions = ", ".join(M.runner_versions(res)) or "not reported"
    full = sum(r.has_readings for r in res.rows)
    text = f"**{name}**: {res.status}, {len(res.rows)} simulated units, {full} with every reading, "
    if not res.rows:
        text += "no unit saved;"
    elif res.flagged:
        text += (f"**{len(res.flagged)} unit(s) carry an engine diagnostic**: "
                 + "; ".join(f"`{r.corner_id}` ({', '.join(r.flags)})" for r in res.flagged) + ";")
    else:
        text += "none carrying an engine diagnostic;"
    report_flags = sorted({f for j in res.jobs for f in (j.get("diagnostics") or [])})
    if report_flags:
        text += f" report diagnostics: {', '.join(report_flags)};"
    if res.unconverged:
        text += (f" **{len(res.unconverged)} unit(s) did not converge and are not evidence**: "
                 f"{', '.join(res.unconverged[:6])}{' ...' if len(res.unconverged) > 6 else ''}.")
    shards = [s for j in res.jobs for s in (((j.get("remote") or {}).get("fleet") or [j.get("remote")]) if j.get("remote") else [])]
    older = any(isinstance(s, dict) and s.get("runner_compatibility") == "mismatch" for s in shards)
    return (text + f" fleet job `{jobs}`, runner klt `{versions}`"
            + (" (`runner_version_check: warn`, as every committed experiment: the requests use only `.meas` cards, "
               "DC-source supply sweeps and process bundles)." if older else "."))


def units_of(results: dict) -> tuple[int, int]:
    """(simulated units, units carrying an engine diagnostic) over every deck of the record."""
    return sum(len(r.rows) for r in results.values()), sum(len(r.flagged) for r in results.values())


def observables_table() -> str:
    rows = [[o.name, f"[{o.unit}]", o.where, "above" if o.formed_above else "below"] for o in M.OBS]
    return table(["Observable", "Unit", "Where it is read", "Formed side"], rows)


def measured(prov: dict, params: dict) -> list[str]:
    ohms = M.formed_ohms(params)
    ladder = ", ".join(f"{ohms[t] / 1e3:.4g} kohm" for t in M.Z_TAGS)
    return [
        "", "## 1. What is measured", "",
        "**The path.** The pad is a DC source at `VPP` (what a bench holds on it) and `PROG_EN` an ideal "
        f"{M.TRP_PS:g} ps step {M.T0 * 1e9:g} ns into every deck. The committed `program_leg` "
        "(`design/netlists/program_leg.spice`: `VPP` -> `MSW` -> `RB_TOP` -> ballast -> `BL`) drives the "
        "committed `ls_hv06` / `pg_n06` selectors of the 3 x 3 array at the drawn geometry "
        "(`layout/array_3x3/reference.spice`). Site (1,1), a `Gmin` leaf, is selected and carries the "
        "breakdown element (`design/breakdown/cell_candidates_bd.spice`); the other eight cells are the "
        "stock model. `VDDH_I = VDD + VPP`, the `ride` drive that reaches the cell. `READ_EN` stays at "
        f"0 V for the whole run (the section 1.2 interlock). A {M.CP_PAD * 1e15:g} fF place-holder shunt "
        "stands on each copy's switched line. Schematic level: no extracted wiring.",
        "",
        "**The two decks.** `sig_bl` is the path as the committed top wires it: the leg's output on "
        "`BLG_I`, `PLG_I` at 0 V. `sig_pl` is the PL-driven comparison and is labeled apart from it in "
        "every table below: the bench puts the leg's output on `PLG_I` and holds `BLG_I` at 0 V, with the "
        "same `ride` gate drive. It is not the reference record's PL-driven cell bench (a static WL of "
        "3.3 V or 5.0 V and no pass gates): the committed PL pass gate takes its gate from the same WL as "
        "the cell's access device, so a static 3.3 V WL cannot pass the leg's voltage through it. Through "
        "the committed selectors the PL orientation exists only with the `ride` drive, which also fully "
        "enhances the access device at the grounded end of the cell.",
        "",
        "**The copies.** Every simulated unit (one PVT point at one VDD and one pad voltage) holds eight "
        "copies of the whole path: the intact copy, whose selected cell is `" + M.state(False) + "` (the "
        "element enabled and inert), and seven formed copies, `" + M.state(True, 0.0).replace("zrf=0.000000", "zrf=<draw>")
        + "`, forced formed at z = " + ", ".join(zs(z) for z in M.Z_SIGMAS) + " of the assumed "
        f"log-normal filament distribution ({ladder}). No copy integrates damage: this is the signature "
        "of the two states, not of the transition, whose timing is sim/run3-pad-source-cell's.",
        "",
        "**The observables**, as the issue lists them; the current through the leg is read in both of "
        "its branches.", "", observables_table(), "",
        "**The two current branches.** `i(vamm_<copy>)` is the current in the leg's VPP feed: the pad feed "
        "to the whole leg, which is the `MSW` / ballast path plus the level shifter's pull-up, read "
        "positive into the leg. `i(vleg_<copy>)` is the current in the leg's BL branch: a 0 V ammeter "
        "between the leg's BL pin and the switched line, read positive out of the leg into the line. The "
        "two differ by the level shifter's own current, which the intact row makes visible.",
        "",
        "**How each number is read.** A voltage is read at the instant. A current is never a point "
        "reading: ngspice's trapezoidal rule rings a source current at the timestep (alternating sign), so "
        f"every current reading at an instant is the mean over the {M.AVG_NS:g} ns ending there and its "
        "settled reading the mean over the settled window. The windows are the edge window, the first "
        f"{M.T_EDGE * 1e9:g} ns after `PROG_EN`, and the settled window, {M.T_SET * 1e9:g} to "
        f"{M.DEADLINE_NS:g} ns after it. The sample instants are "
        + ", ".join(f"{s:g}" for s in M.SAMPLES_NS) + " ns after `PROG_EN`: the time resolution of every "
        "settle time and of the first sustained separation below. The observation window is one 20 MHz "
        f"clock, {M.DEADLINE_NS:g} ns, the shortest SPI pulse.",
        "",
        f"**Settling.** An intact observable has settled at the earliest sample from which every later "
        f"sample lies within {M.SETTLE_FRACTION:.0%} of the observable's own edge excursion from its "
        "deadline value, where the excursion is the largest distance the edge window reaches from that "
        "value. The settle time is the latest such sample over the units named.",
        "",
        "**Separation.** Each observable has a formed side (the table above). Its separation at a reading "
        "is the distance between the two sides' nearest readings over the units and draws compared: the "
        "formed minimum over the intact maximum for a formed-above observable, the intact minimum over the "
        "formed maximum for a formed-below one. A positive separation means a threshold exists between "
        "the two for every unit and every draw compared; the threshold quoted is the arithmetic midpoint "
        "of the two settled readings that bind. \"Separates at every corner and quantile\" is that statement for "
        "each unit on its own; \"a common threshold\" is it over every unit and every draw at once, so "
        "that one setting serves all of them. The reported onset is the first sampled instant from which "
        "the fixed threshold lies strictly between the intact and formed edges, in the stated polarity, "
        "at every sample through 50 ns. Each pad uses its own settled midpoint in the per-pad table. "
        "Timing between samples is unresolved.",
        "",
    ]


# ---------------------------------------------------------------------------
# Verdicts
# ---------------------------------------------------------------------------

def verdict(res, o) -> dict:
    """One observable's verdicts over a deck's rows; every value is None when a reading it needs is missing."""
    rows = res.rows if res is not None else []

    above = o.formed_above
    timing = M.fixed_timing(rows, o.key)
    sep = timing.settled
    intact = rng(v for r in rows for v in M.settled(r, M.INTACT, o))
    formed = rng(v for r in rows for t in M.Z_TAGS for v in M.settled(r, t, o))
    corners = [M.corner_separates(r, o.key) for r in rows]
    per_pad = {v: M.fixed_timing(select(rows, vpp=v), o.key) for v in M.PAD_V}
    ratio = None
    if o.unit == "A" and above and sep.value is not None and sep.intact.value and sep.intact.value > 0:
        ratio = sep.formed.value / sep.intact.value
    return {"sep": sep, "intact": intact, "formed": formed, "corners": corners, "timing": timing,
            "per_pad": per_pad, "ratio": ratio,
            "overlap": [r for r, c in zip(rows, corners) if c is False]}


def corners_text(corners: list[bool | None]) -> str:
    if not corners or any(c is None for c in corners):
        return MISSING
    ok = sum(1 for c in corners if c)
    return f"yes, {ok} of {len(corners)}" if ok == len(corners) else f"no: {len(corners) - ok} of {len(corners)} overlap"


def threshold_text(timing) -> str:
    if timing.settled.value is None:
        return MISSING
    return "unavailable" if timing.threshold is None else str(timing.threshold)


def first_text(timing) -> str:
    if timing.settled.value is None:
        return MISSING
    if timing.settled.value <= 0:
        return "none (settled ranges overlap)"
    if None in timing.gaps:
        return MISSING
    if timing.first is None:
        return "none (threshold does not classify the deadline sample)"
    return f"{timing.first:g} ns"


def verdict_tables(vs) -> list[str]:
    out, rows, binding, per_pad, first_pad = [], [], [], [], []
    for o in M.OBS:
        v = vs[o.key]
        timing = v["timing"]
        sep = timing.settled
        missing = sep.value is None
        rows.append([
            o.name, "above" if o.formed_above else "below",
            span(o, *v["intact"]) if v["intact"] != (None, None) else MISSING,
            span(o, *v["formed"]) if v["formed"] != (None, None) else MISSING,
            MISSING if missing else num(o, sep.value),
            threshold_text(timing),
            "-" if v["ratio"] is None else f"{v['ratio']:.3g}x",
            corners_text(v["corners"]),
            first_text(timing),
        ])
        binding.append([o.name,
                        "n/a" if sep.intact.value is None else num(o, sep.intact.value), sep.intact.at,
                        "n/a" if sep.formed.value is None else num(o, sep.formed.value), sep.formed.at])
        scopes = [*v["per_pad"].values(), timing]
        per_pad.append([o.name, *(MISSING if t.settled.value is None else num(o, t.settled.value) for t in scopes)])
        first_pad.append([o.name, *(f"{first_text(t)} at {threshold_text(t)}" if t.first is not None
                                    else first_text(t) for t in scopes)])
    out += ["| Observable | Formed side | Intact, settled | Formed, settled, z = -3 .. +3 | Worst-case separation at the deadline "
            "| Fixed threshold (settled midpoint) | Formed / intact | Separates at every corner and quantile | Fixed threshold valid from |",
            "|---|---|---|---|---:|---:|---:|---|---|"]
    out += ["| " + " | ".join(r) + " |" for r in rows]
    out += ["", "The two readings that bind each worst-case separation, and where they were read:", ""]
    out += [table(["Observable", "Intact reading", "Read at", "Formed reading", "Read at"], binding), ""]
    out += ["The separation at the deadline over the 15 PVT points, the three VDD values and the seven "
            "draws, per pad voltage and over the whole ladder (the ladder's column is the table above's):", ""]
    out += [table(["Observable", *(vtag(p) for p in M.PAD_V), "all pad voltages"], per_pad), ""]
    out += ["The earliest sample from which the listed fixed threshold classifies both states through the deadline, per pad voltage "
            "and over the whole ladder:", ""]
    out += [table(["Observable", *(vtag(p) for p in M.PAD_V), "all pad voltages"], first_pad)]
    return out


def verdict_text(res, orient: str) -> list[str]:
    keys = [o.key for o in M.OBS]
    text = [f"### {M.ORIENT_TEXT[orient]} (`sig_{orient}`)", ""]
    if res is None:
        return text + ["Not run in this record.", ""]
    problem = res.matrix_problem()
    if problem:
        return text + [f"Incomplete matrix. {problem}. Full-matrix verdicts are unavailable.", ""]
    vs = {k: verdict(res, OBS[k]) for k in keys}
    text += verdict_tables(vs)
    if any(v["sep"].value is None or any(c is None for c in v["corners"]) for v in vs.values()):
        return text + ["", "At least one reading a verdict needs is missing: no verdict is stated for "
                       "this orientation.", ""]
    every = [k for k in keys if all(c for c in vs[k]["corners"])]
    common = [k for k in keys if vs[k]["sep"].value > 0]
    names = lambda ks: ", ".join(SHORT[k] for k in ks) or "none"  # noqa: E731
    ladder = f"{M.PAD_V[0]:g} .. {M.PAD_V[-1]:g} V"
    reading = (f"**Reading.** {len(every)} of the {len(keys)} observables separate at every corner and quantile "
               f"by the deadline: {names(every)}.")
    rest = [k for k in keys if k not in every]
    if rest:
        overlap = vs[rest[0]]["overlap"]
        reading += (f" {names(rest)} do not: {len(overlap)} unit(s) overlap, the first "
                    f"{'; '.join(M.setting(r) for r in overlap[:3])}.")
    if not every:
        reading += " \"None separates\" is this orientation's result."
    elif len(common) == len(keys):
        reading += f" Each of them admits one common threshold over the whole {ladder} pad ladder."
    else:
        reading += (f" One common threshold over the whole {ladder} pad ladder holds for {len(common)} of "
                    f"them: {names(common)}; it fails for {names([k for k in keys if k not in common])}, whose "
                    "intact and formed ranges overlap across pad voltages or corners even where a single pad "
                    "voltage may separate on its own (the binding readings are in the second table).")
    draws = {vs[k]["sep"].formed.at.rsplit("z = ", 1)[-1] for k in keys if "z = " in vs[k]["sep"].formed.at}
    if draws == {"+3"}:
        reading += (" The formed reading that binds every worst case is the +3-sigma draw, the highest filament "
                    "resistance of the ladder, at the lowest pad voltage or the slowest corner named in the second table.")
    elif draws:
        reading += f" The formed readings that bind are the draws z = {', '.join(sorted(draws))}."
    if any(None in v["timing"].gaps for v in vs.values()):
        return text + ["", reading, "Timing evidence is incomplete. See the per-observable and per-pad entries.", ""]
    times = {k: vs[k]["timing"].first for k in keys if vs[k]["timing"].first is not None}
    if times:
        latest = max(times.values())
        reading += (f" The reported fixed thresholds classify every unit, draw and pad voltage from "
                    f"{min(times.values()):g} ns after `PROG_EN` at the soonest ({names([k for k in times if times[k] == min(times.values())])})"
                    f" and {latest:g} ns at the latest ({names([k for k in times if times[k] == latest])}); "
                    "the resolution is the sample grid of section 1.")
    else:
        reading += " No fixed threshold is valid through the deadline over the whole ladder."
    return text + ["", reading, ""]


def compare(results: dict) -> list[str]:
    """The PL-driven deck against the as-wired one: the same statements side by side."""
    bl, pl = results.get("sig_bl"), results.get("sig_pl")
    if bl is None or pl is None:
        return []
    if any(res.matrix_problem() for res in (bl, pl)):
        return ["### PL-driven against BL-driven", "", "Incomplete matrix. The full-matrix comparison is unavailable.", ""]
    keys = [o.key for o in M.OBS]
    by_deck = {res.name: {o.key: verdict(res, o) for o in M.OBS} for res in (bl, pl)}
    rows, floors, verdicts = [], {}, {}
    for o in M.OBS:
        a, b = by_deck[bl.name][o.key], by_deck[pl.name][o.key]
        rows.append([o.name, num(o, a["sep"].value), num(o, b["sep"].value), first_text(a["timing"]),
                     first_text(b["timing"]), span(o, *a["intact"]), span(o, *b["intact"])])
        if o.unit == "A" and a["intact"][1] is not None and b["intact"][1] is not None:
            floors[o.key] = (a["intact"][1], b["intact"][1])
    text = ["### PL-driven against BL-driven", "",
            "The two orientations side by side: the worst-case settled separation and the fixed-threshold onset"
            " over every unit, draw and pad voltage, and each orientation's intact settled range.", ""]
    text += [table(["Observable", "Separation, BL-driven", "Separation, PL-driven", "Fixed threshold valid from, BL-driven",
                    "Fixed threshold valid from, PL-driven", "Intact, settled, BL-driven", "Intact, settled, PL-driven"], rows), ""]
    for name, res in (("bl", bl), ("pl", pl)):
        vs = by_deck[res.name]
        whole = not any(v["sep"].value is None or any(c is None for c in v["corners"]) for v in vs.values())
        verdicts[name] = ([k for k in keys if all(c for c in vs[k]["corners"])],
                          [k for k in keys if vs[k]["sep"].value > 0]) if whole else None
    names = lambda ks: ", ".join(SHORT[k] for k in ks) or "none"  # noqa: E731
    said = []
    if verdicts["bl"] and verdicts["pl"]:
        if verdicts["bl"] == verdicts["pl"]:
            said.append("Both orientations give the same settled result. The observables that separate at every "
                        f"corner and quantile are {names(verdicts['bl'][0])} and those without one common threshold "
                        f"over the pad ladder are {names([k for k in keys if k not in verdicts['bl'][1]])}.")
        else:
            said.append("The settled results differ. BL-driven separates "
                        f"{names(verdicts['bl'][0])} and PL-driven {names(verdicts['pl'][0])}.")
    if floors:
        each = "; ".join(f"{SHORT[k]} at most {amps(floors[k][1])} against {amps(floors[k][0])} as wired" for k in floors)
        up = [SHORT[k] for k, (x, y) in floors.items() if y > x]
        said.append((f" The intact floor of the {' and '.join(up)} is the higher when the leg drives PL: {each}. "
                     "That floor is the stock cell's own leakage, process- and temperature-dependent (fast and hot "
                     "the highest), under the reversed cell voltage and read through the leg (the intact copy's only "
                     "path through its BL branch is its capacitor); it is not a property of the leg."
                     if up else f" The intact floors of the currents are no higher when the leg drives PL: {each}."))
    return text + ([" ".join(s.strip() for s in said), ""] if said else [])


# ---------------------------------------------------------------------------
# The intact cell through the edge
# ---------------------------------------------------------------------------

def intact_table(res) -> list[str]:
    if res is None:
        return []
    if res.matrix_problem():
        return ["Incomplete matrix. See the measured units in the per-observable tables."]
    rows = []
    for o in M.OBS:
        pre = rng(M.reading(r, M.INTACT, o.key, "pre") for r in res.rows)
        edge = (rng(M.reading(r, M.INTACT, o.key, "emn") for r in res.rows)[0],
                rng(M.reading(r, M.INTACT, o.key, "emx") for r in res.rows)[1])
        settled = rng(v for r in res.rows for v in M.settled(r, M.INTACT, o))
        times = [(M.settle_ns(r, o.key), r) for r in res.rows]
        known = [(t, r) for t, r in times if t is not None]
        latest = max(known, key=lambda tr: tr[0]) if known and len(known) == len(times) else (None, None)
        ring = rng(M.ring(r, M.INTACT, o) for r in res.rows)
        rows.append([o.name, span(o, *pre), span(o, *edge), span(o, *settled), span(o, *ring) if o.unit == "A" else "-",
                     (f"{min(t for t, _ in known):g} .. {max(t for t, _ in known):g}" if latest[0] is not None else MISSING),
                     (f"{latest[0]:g} ns" if latest[0] is not None else "n/a"),
                     (M.setting(latest[1]) if latest[1] is not None else "-")])
    return ["| Observable | Before the pulse | Edge window, 0 .. 10 ns | Settled, 40 .. 50 ns | Ring in the settled window "
            "| Settle time after PROG_EN (ns) | Latest settle | At |",
            "|---|---|---|---|---|---|---|---|"] + ["| " + " | ".join(r) + " |" for r in rows]


# ---------------------------------------------------------------------------
# One table per observable
# ---------------------------------------------------------------------------

def corner_table(res, o) -> list[str]:
    headers = ["VPP (V)", "Process / temperature", "VDD (V)", "Intact, edge window", "Intact, settled",
               *(f"Formed, z = {zs(z)}" for z in M.Z_SIGMAS)]
    rows = []
    for r in sorted(res.rows, key=lambda r: (r.supply.get("vpp", 0), r.process, r.temp_c, r.supply.get("vdd", 0))):
        if r.status != "pass":
            continue
        edge = (M.reading(r, M.INTACT, o.key, "emn"), M.reading(r, M.INTACT, o.key, "emx"))
        rows.append([supply_text(r.supply.get("vpp")), f"{r.process} / {r.temp_c:g} C", supply_text(r.supply.get("vdd")),
                     span(o, *edge), *(span(o, *M.settled(r, tag, o)) for tag in (M.INTACT, *M.Z_TAGS))])
    return [table(headers, rows)]


def by_draw_table(res) -> list[str]:
    rows = []
    for o in M.OBS:
        for tag in M.Z_TAGS:
            cells = []
            for vpp in M.PAD_V:
                units = select(res.rows, vpp=vpp)
                cells.append(span(o, *rng(v for r in units for v in M.settled(r, tag, o))))
            rows.append([unit_label(o), zs(M.Z_SIGMAS[M.Z_TAGS.index(tag)]), *cells])
    return ["| Observable | z | " + " | ".join(vtag(p) for p in M.PAD_V) + " |",
            "|---|---|" + "---:|" * len(M.PAD_V)] + ["| " + " | ".join(r) + " |" for r in rows]


def observable_section(results: dict, orient: str) -> list[str]:
    res = results.get(f"sig_{orient}")
    n = SECTION[f"sig_{orient}"]
    text = [f"## {n}. {M.ORIENT_TEXT[orient]} (`sig_{orient}`): one table per observable", ""]
    if res is None:
        return text + ["Not run in this record.", ""]
    text += ["Each row identifies one measured process, temperature, VDD and pad voltage. The intact "
             "edge column gives the minimum and maximum over 0 to 10 ns. The settled columns give the voltage minimum "
             "and maximum or the current window mean for the intact cell and all seven filament draws.", ""]
    for o in M.OBS:
        text += [f"### {M.ORIENT_TEXT[orient]}: {o.name}", "", "Read at " + o.where + ".", ""]
        text += corner_table(res, o) + [""]
    if res.matrix_problem():
        return text
    text += ["Every draw of the ladder, settled, as the range over the 15 PVT points and the three VDD "
             "values at each pad voltage:", ""]
    text += by_draw_table(res) + [""]
    return text


# ---------------------------------------------------------------------------
# The separation against time
# ---------------------------------------------------------------------------

def time_table(res) -> list[str]:
    if res.matrix_problem():
        return ["Incomplete matrix. The full-matrix pointwise gaps are unavailable."]
    rows = []
    for i, s in enumerate(M.SAMPLES_NS):
        cells = []
        for o in M.OBS:
            value = M.gap(res.rows, o.key, M.SAMPLE_TAGS[i], M.SAMPLE_TAGS[i], o.formed_above).value
            cells.append(MISSING if value is None else num(o, value))
        rows.append([f"{s:g}", *cells])
    return ["| ns after PROG_EN | " + " | ".join(unit_label(o) for o in M.OBS) + " |",
            "|---|" + "---:|" * len(M.OBS)] + ["| " + " | ".join(r) + " |" for r in rows]


def time_section(results: dict) -> list[str]:
    text = ["## 6. The separation against time", "",
            "The signed separation over every unit, draw and pad voltage at each sample instant, from "
            "`PROG_EN` to the deadline. It is negative while the intact edge transient (the line charging) "
            "places the two ranges in overlapping or reversed order. This pointwise gap can be positive "
            "while both ranges lie on the same side of the fixed threshold used in section 2. A current column is in amperes, "
            "its readings the means over the 0.5 ns ending at the instant.", ""]
    for orient in M.ORIENTS:
        res = results.get(f"sig_{orient}")
        text += [f"### {M.ORIENT_TEXT[orient]} (`sig_{orient}`)", ""]
        text += (["Not run in this record.", ""] if res is None else time_table(res) + [""])
    return text


# ---------------------------------------------------------------------------
# The selected cell
# ---------------------------------------------------------------------------

def params_of(prov: dict) -> dict:
    """The breakdown parameters of the run (its provenance), else the committed parameter file's."""
    params = {k: {"value": float(d["value"])} for k, d in (prov.get("breakdown_params") or {}).items()}
    return params or M.RPSM.breakdown_params()


# ---------------------------------------------------------------------------
# The selected cell
# ---------------------------------------------------------------------------

def cell_table(results: dict, ohms: dict) -> list[str]:
    text = ["## 7. The selected cell at the deadline", "",
            "Context for the tables above, not a candidate: the selected site's own nodes 50 ns after "
            "`PROG_EN`, as the range over the 15 PVT points and the three VDD values at each pad voltage. "
            "`CN` is the cell's internal node, between its access device and its capacitor; the driven-side "
            "terminal is `BL_1` when the leg drives BL and `PL_1` when it drives PL.", ""]
    for orient in M.ORIENTS:
        res = results.get(f"sig_{orient}")
        text += [f"### {M.ORIENT_TEXT[orient]} (`sig_{orient}`)", ""]
        if res is None:
            text += ["Not run in this record.", ""]
            continue
        if res.matrix_problem():
            text += ["Incomplete matrix. The full-matrix cell ranges are unavailable.", ""]
            continue
        rows = []
        for vpp in M.PAD_V:
            units = select(res.rows, vpp=vpp)
            for tag, formed, z in M.copies():
                rows.append([f"{vpp:g}", "intact" if not formed else f"formed, z = {zs(z)}",
                             "-" if not formed else ohm(ohms[tag]),
                             span(OBS["vrbt"], *rng(r.get(f"{tag}_vcn") for r in units)),
                             span(OBS["vrbt"], *rng(r.get(f"{tag}_vcell") for r in units))])
        text += [table(["VPP (V)", "Copy", "Filament (ohm)", "V(CN) at the deadline [V]",
                        f"V({'BL_1' if orient == 'bl' else 'PL_1'}) at the deadline [V]"], rows), ""]
    return text


# ---------------------------------------------------------------------------
# The record
# ---------------------------------------------------------------------------

def render(rid: str, results: dict, prov: dict, note: str | None, complete: bool = True,
           supersedes: str | None = None) -> str:
    params = params_of(prov)
    ohms = M.formed_ohms(params)
    dirty = "dirty" if prov.get("dirty") else "clean"
    units, flagged = units_of(results)
    matrix_label = "Corner matrix planned" if any(r.matrix_problem() for r in results.values()) else "Corner matrix run"
    source_id = supersedes or rid
    out = [f"# sim/breakdown-detect record `{rid}`", "",
           "- **Record ID**: `" + rid + "`",
           "- **Claim**: issue #813, part 1 of 7 of the breakdown-detect front end (#783): what a detector "
           "on the program leg would see at breakdown, on the committed path, over the assumed filament "
           "distribution and PVT -- the intact-cell and the post-breakdown value of `V(RB_TOP)`, `V(BL)`, "
           "the switch drop, the ballast drop and the leg current (sections 3 to 5), the separation between "
           "the two states and when it holds (sections 2 and 6). This record chooses no sensed quantity and "
           "no circuit: that is part 2 (#814).",
           "- **Netlist provenance**: schematic (`design/netlists/{leg_interlock,program_leg,ls_hv06,"
           "pg_n06}.spice` around the nine cells of `layout/array_3x3/reference.spice` at the drawn geometry; "
           "site (1,1) wrapped by `design/breakdown/cell_candidates_bd.spice`, which includes "
           "`design/netlists/cell_candidate1.spice`, the element and the parameter file). Working tree "
           f"{dirty} at run time, commit `{prov.get('git_sha', 'nogit')}`.",
           "- **Statistical convention**: no Monte Carlo. The filament is a fixed draw of the assumed "
           "log-normal at z = " + ", ".join(zs(z) for z in M.Z_SIGMAS) + " (rf = bd_rf_med * exp(bd_rf_sig * z): "
           + ", ".join(f"{ohms[t] / 1e3:.4g} kohm" for t in M.Z_TAGS)
           + "). No copy integrates damage, so no count of programmed cells is made here.",
           f"- **{matrix_label}**: " + corner_matrix(prov),
           "- **Result**: section 1 states what is read and the rules; section 2 the verdicts; sections 3 "
           "to 7 the readings. Every number is a reading of a saved report.",
           "- **Links**: decks `sim/breakdown-detect/benches.py` through `run_experiment.py`; frozen DUT "
           f"sources `sim/breakdown-detect/netlist-snapshots/{source_id}.spice`; each unit's rendered deck and "
           "ngspice log, the requests and the reports: "
           f"`manifests/artifacts/breakdown-detect-{source_id}.manifest.json` (evidence store).",
           f"- **Timestamp / author**: {rid[:15]} / {'Doctor' if supersedes else 'Builder'}, issue #813.",
           "- **Supersedes**: " + (f"`{supersedes}` (reanalysis of the original fleet reports)" if supersedes else "(none)")]
    if note:
        out += [f"- **Note**: {note}"]
    out += ["", "> **PROVENANCE BANNER -- READ FIRST.** Every voltage and current below is **conditional on "
            "the ASSUMED breakdown statistics** of `design/breakdown/breakdown_params.spice`: the filament "
            "median and spread, and every kinetics number, are labelled `assumed`; only the oxide "
            "thicknesses are `literature`; nothing is `measured`. The formed copies are forced to a "
            "resistance draw of that distribution; the intact copies hold the element inert. These results "
            "show what the *committed leg, selectors and cell* do under that stated model; they are **not "
            "a prediction of gf180 silicon**.", ""]
    out += ["## Decks", ""]
    out += [deck_status(name, results) for name in prov["decks"]]
    out += ["", f"**{len(results)} deck(s), {units} simulated units, "
             + ("none carrying an engine diagnostic.**" if not flagged else
                f"{flagged} carrying an engine diagnostic, each listed above.**")]
    if not complete or set(results) != set(DECKS) or any(r.matrix_problem() for r in results.values()):
        out += ["", "This record covers the decks named above only; it is not a complete run of `plan()`."]
    out += measured(prov, params)
    out += ["## 2. Verdicts", "", "Per drive orientation: the intact and the formed settled ranges over every "
            "unit, the worst-case separation between them at the deadline, the threshold between the two "
            "readings that bind it, whether the observable separates at every corner and quantile, and "
            "from which instant the separation holds. \"Formed / intact\" is the ratio of the two binding "
            "readings of a current. Every figure is a reading of a saved report.", ""]
    for orient in M.ORIENTS:
        out += verdict_text(results.get(f"sig_{orient}"), orient)
    out += compare(results)
    out += ["## 3. The intact cell through the edge (`in` copies)", "",
            "The intact copy of every unit: before the pulse, through the edge window, settled, and the "
            "settle time of section 1's rule (0.5 ns is the first sample). For a current the ring column is "
            "how far the settled window's extremes reach from its mean: the trapezoidal ring a point "
            "reading would show. A current's settled mean below about 10 pA is the solver's floor (gmin and "
            "the devices' leakage alike) and its sign there is noise.", ""]
    for orient in M.ORIENTS:
        res = results.get(f"sig_{orient}")
        out += [f"### {M.ORIENT_TEXT[orient]} (`sig_{orient}`)", ""]
        out += (["Not run in this record.", ""] if res is None else intact_table(res) + [""])
    for orient in M.ORIENTS:
        out += observable_section(results, orient)
    out += time_section(results)
    out += cell_table(results, ohms)
    out += ["## Assumptions and limits", "",
            "- The breakdown element, its kinetics and the filament distribution are simulation "
            "assumptions (`design/breakdown/breakdown_params.spice`); the filament is treated as ohmic and "
            "its draw does not depend on the programming current.",
            "- The formed copies are forced formed from t = 0 (no damage integral): the record is the "
            "signature of the two states on the committed path, not of the breakdown event, its completion "
            "time or its yield (sim/run3-pad-source-cell, sim/cell-breakdown-model).",
            "- Schematic level: the leg, the selectors and the cells are the committed subcircuits with no "
            "extracted wiring; the switched line's shunt is a place-holder. The sequencer's `PROG_EN` is an "
            f"ideal {M.TRP_PS:g} ps step and stays high through the observation window; the pad is a DC "
            "level. Under `uic` the intact line sits a few volts high before the pulse (leakage leaves it "
            "where it does); the formed copies' lines sit near 0 V through their filament.",
            "- gmin is " + f"{M.GMIN:.0e}" + " S (the reference `pad` decks' value); an intact current at "
            "or below a few pA is at that floor and the devices' own leakage alike.",
            "- A current is a window mean, never a point reading (section 1); a voltage is a point reading. "
            "The sample grid, not the simulator's step, bounds every time quoted.",
            "- The unselected cells carry no breakdown element: same-row neighbour disturb is not measured "
            "here. The unselected rows' and columns' terminals float, as in the reference `pad` decks.",
            "- The PL-driven deck is a bench swap of the leg's output to `PLG_I` under the `ride` drive; it "
            "is not the reference record's static-WL PL cell bench (section 1).",
            "- Process corners only; no Monte Carlo on the stock devices; no temperature or process "
            "dependence of the breakdown statistics in the model.",
            "- The pad ladder is a stimulus range over PR #640's proposed envelope inside the 9.85 V pin "
            "bound (`spec/run3-bench-plan.md` section 12); nothing here selects a pad voltage, a sensed "
            "quantity or a threshold, and nothing relaxes a limit.", ""]
    return "\n".join(out) + "\n"


def corner_matrix(prov: dict) -> str:
    units = {"sig_bl": f"5 MOS sections x 3 temperatures x {len(M.VDD_V)} VDD x {len(M.PAD_V)} pad voltages",
             "sig_pl": f"5 MOS sections x 3 temperatures x {len(M.VDD_V)} VDD x {len(M.PAD_V)} pad voltages"}
    return "; ".join(f"`{d}`: {units[d]}" for d in prov["decks"] if d in units) + f"; temperatures {M.TEMPS[0]:g} / " \
        f"{M.TEMPS[1]:g} / {M.TEMPS[2]:g} C (the full CLAUDE.md matrix)."
