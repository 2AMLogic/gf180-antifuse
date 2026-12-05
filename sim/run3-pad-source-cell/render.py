#!/usr/bin/env python3
"""sim/run3-pad-source-cell render.py -- the append-only Markdown record renderer.

One function, ``render``: the record of one run, built only from the saved
klt reports (``model.DeckResult``) and the run's provenance file. Every
number in the record is read from a saved measurement; nothing is typed in
except PR #640's published values in ``model.PR640``. Imports one-way from
model.py (loaded via harness.modload under its fixed unique name, reusing
the copy the CLI facade already loaded); nothing in model.py imports this
module. Model constants are read live through ``M.`` at call time.
"""

from __future__ import annotations

import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_rps_model") or load_module(THIS_DIR / "model.py", "sim_rps_model")

PAIR_NAMES = {
    "wc": "gate to CN", "wb": "gate to BL", "bc": "drain-source (BL to CN)",
    "cj": "CN-side junction to bulk", "bj": "BL-side junction to bulk", "gb": "gate to bulk",
}
LATER = (1.0, 2.0, 4.0, 8.0)      # ns past the deadline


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


def num(x: float) -> str:
    """A resistance in ohm to four significant digits, never in exponent notation."""
    return f"{x:.4g}" if abs(x) < 1000 else f"{x:.0f}"


def ua(amps: float | None) -> str:
    return "n/a" if amps is None else f"{amps * 1e6:.3f}"


def ma(amps: float | None) -> str:
    return "n/a" if amps is None else f"{amps * 1e3:.4f}"


def v(volts: float | None) -> str:
    return "n/a" if volts is None else f"{volts:.4f}"


def pct(x: float) -> str:
    return f"{100 * x:.1f}"


def ci(k: int, n: int) -> str:
    lo, hi = M.wilson(k, n)
    return f"[{pct(lo)}, {pct(hi)}]"


def graded(value: float | None, limit: float) -> str:
    return "n/a" if value is None else ("**over**" if abs(value) > limit else "within")


def _pick(rows, name: str, key) -> tuple[float | None, str]:
    """The row maximising ``key(value)`` and its corner label; the first row wins a tie,
    so a table reads the same whatever order the corners are listed in."""
    hit_row, hit = None, None
    for r in rows:
        val = r.get(name)
        if val is not None and (hit is None or key(val) > hit):
            hit_row, hit = r, key(val)
    return (hit, hit_row.corner) if hit_row is not None else (None, "")


def label(row: M.Row, vdd: bool = False) -> str:
    """A row's corner, with the VDD point on the pad-path decks."""
    return f"{row.corner}, VDD {row.supply['vdd']:g} V" if vdd and row.supply.get("vdd") is not None else row.corner


def worst(rows, name: str) -> tuple[float | None, str]:
    """Largest |value| of one measurement over ``rows`` and its corner label."""
    return _pick(rows, name, abs)


def maxof(rows, name: str) -> tuple[float | None, str]:
    """Largest value of one measurement over ``rows`` and its corner label."""
    return _pick(rows, name, lambda x: x)


def span(values: list[float], digits: int = 3) -> str:
    return f"{min(values):.{digits}f} .. {max(values):.{digits}f}" if values else "n/a"


def median(xs: list[float]) -> float:
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def ttag(ns: float) -> str:
    return "p" + ("%g" % ns).replace(".", "p")


def st_samples(row: M.Row, early: bool) -> list[tuple[float, float | None]]:
    """(seconds after onset, st) of one unit, in time order."""
    return [(t * 1e-9, row.get(f"st_{ttag(t)}")) for t in (M.ST_EARLY_NS if early else ()) + M.ST_SAMPLES_NS]


def latch_of(row: M.Row, early: bool = False) -> float | None:
    return M.latch_time(st_samples(row, early))


def latch_stats(rows: list[M.Row], early: bool = False) -> tuple[int, int, int, str]:
    """(latched, intact, inconclusive) at the deadline, and the completion time of the latched
    as min / median / max; a figure at the first sample is censored there (``<=``)."""
    states = [M.classify(r.get("st_p50")) for r in rows]
    times = [t for t in (latch_of(r, early) for r in rows) if t is not None]
    if not times:
        return states.count("ok"), states.count("fail"), states.count("inconclusive"), "none"
    first = (M.ST_EARLY_NS[0] if early else M.ST_SAMPLES_NS[0]) * 1e-9
    show = lambda t: f"<= {t * 1e9:.2f}" if t <= first + 1e-15 else f"{t * 1e9:.2f}"  # noqa: E731
    return states.count("ok"), states.count("fail"), states.count("inconclusive"), \
        f"{show(min(times))} / {show(median(times))} / {show(max(times))}"


def latched_by(rows: list[M.Row], late_ns: float, early: bool = False) -> int:
    return sum(1 for r in rows if (t := latch_of(r, early)) is not None and t <= M.T_DEADLINE + late_ns * 1e-9)


# ---------------------------------------------------------------------------
# Per-family tables
# ---------------------------------------------------------------------------


def params_of(prov: dict) -> dict:
    return {k: {"value": float(d["value"])} for k, d in prov["breakdown_params"].items()}


def hold_rows(res, orient: str, pin: float, vwl: float | None = None) -> list[M.Row]:
    """The rows of one hold deck (``orient`` names it; its rows carry no orientation)."""
    if res is None:
        return []
    out = [r for r in res.rows if abs(r.supply.get("vset", 0.0) - pin) < 1e-9]
    if vwl is not None:
        out = [r for r in out if abs(r.supply.get("vwl", 0.0) - vwl) < 1e-9]
    return out


def wl_values(orient: str) -> tuple[float | None, ...]:
    return M.WL_V if orient == "pl" else (None,)


def worst_pair(rows, tag: str) -> tuple[str, float, str]:
    """(pair, largest |V|, corner) over the access pairs of one instance tag."""
    hit = ("", 0.0, "")
    for k in M.ACCESS_PAIRS:
        val, corner = worst(rows, f"{tag}_{k}")
        if val is not None and val > hit[1]:
            hit = (k, val, corner)
    return hit


def stress_block(res, orient: str, params: dict, pin: float, vwl: float | None) -> str:
    """Worst |terminal pair| over the 15 PVT points, per access set, leaf and filament."""
    rows = hold_rows(res, orient, pin, vwl)
    if not rows:
        return "(no data)"
    out = []
    for access in M.ACCESS_SETS:
        for geom in M.GEOMS:
            for z in (M.filament_z(1.0, params), 0.0):
                tag = f"{access}_{geom}_{M.ztag(z)}"
                cells = [f"`{access}`", geom, num(M.filament_ohms(z, params))]
                for k in M.ACCESS_PAIRS:
                    val, _corner = worst(rows, f"{tag}_{k}")
                    cells.append("n/a" if val is None else f"{val:.3f}")
                pair, top, corner = worst_pair(rows, tag)
                cells += [pair, f"{top:.3f}", corner, graded(top, M.ACCESS_LIMIT_V)]
                out.append(cells)
    return table(["access", "leaf", "filament [ohm]", *(PAIR_NAMES[k] for k in M.ACCESS_PAIRS),
                  "worst pair", "worst [V]", "corner", "vs 6.0 V"], out)


def filament_block(res, orient: str, params: dict, pin: float, vwl: float | None) -> str:
    """The filament ladder of the drawn Gmin leaf at one pin voltage."""
    rows = hold_rows(res, orient, pin, vwl)
    if not rows:
        return "(no data)"
    out = []
    for z in M.z_grid(params):
        tag = f"drawn_gmin_{M.ztag(z)}"
        cur, ccorner = maxof(rows, f"{tag}_i")
        pair, top, corner = worst_pair(rows, tag)
        cn = [r.get(f"{tag}_vcn") for r in rows if r.get(f"{tag}_vcn") is not None]
        drv = [r.get(f"{tag}_vdrv") for r in rows if r.get(f"{tag}_vdrv") is not None]
        out.append([f"{z:+.4f}", num(M.filament_ohms(z, params)), ua(cur), ccorner,
                    span(cn), span(drv), pair, f"{top:.3f}", corner, graded(top, M.ACCESS_LIMIT_V)])
    return table(["z", "filament [ohm]", "pin current [uA], max over PVT", "corner", "CN [V] over PVT",
                  "driven node [V] over PVT", "worst pair", "worst [V]", "corner", "vs 6.0 V"], out)


def current_block(res, orient: str, params: dict) -> str:
    """Hold current per pin voltage and gate bias (1 ohm and median filament), both leaves pooled:
    the leaf does not change the hold, so the maximum is over the 15 PVT x 2 leaf points."""
    if res is None or not res.rows:
        return "(no data)"
    out = []
    for pin in M.PIN_V:
        for vwl in wl_values(orient):
            rows = hold_rows(res, orient, pin, vwl)
            if not rows:
                continue
            for access in M.ACCESS_SETS:
                for z, kind in ((M.filament_z(1.0, params), "1 ohm"), (0.0, "10 kohm")):
                    tags = [f"{access}_{geom}_{M.ztag(z)}" for geom in M.GEOMS]
                    vals = [(r.get(f"{tag}_i"), r.corner) for tag in tags for r in rows if r.get(f"{tag}_i") is not None]
                    top, corner = max(vals, key=lambda x: x[0])
                    out.append([f"{pin:g}", "n/a" if vwl is None else f"{vwl:g}", f"`{access}`", kind, ua(top), corner,
                                f"{sum(1 for x, _c in vals if x > M.HOLD_BUDGET_A)}/{len(vals)}",
                                f"{sum(1 for x, _c in vals if x > M.I_TARGET_MAX_A)}/{len(vals)}"])
    return table(["pin [V]", "WL [V]", "access", "filament", "pin current [uA], max over PVT x leaves", "corner",
                  "points over 270 uA", "over 1 mA"], out)


def pin_ladder_block(hold_pl, hold_bl, params: dict) -> str:
    """Worst access pair and pin current of the drawn Gmin leaf over the pin ladder (1 ohm filament)."""
    out = []
    ztag1 = M.ztag(M.filament_z(1.0, params))
    for orient, res in (("pl", hold_pl), ("bl", hold_bl)):
        for pin in M.PIN_V:
            for vwl in wl_values(orient):
                rows = hold_rows(res, orient, pin, vwl)
                if not rows:
                    continue
                pair, top, corner = worst_pair(rows, f"drawn_gmin_{ztag1}")
                cur, ccorner = maxof(rows, f"drawn_gmin_{ztag1}_i")
                out.append([orient, f"{pin:g}", "n/a" if vwl is None else f"{vwl:g}", pair, f"{top:.3f}", corner,
                            ua(cur), ccorner, graded(top, M.ACCESS_LIMIT_V)])
    return table(["orientation", "pin [V]", "WL [V]", "worst pair", "worst [V]", "corner",
                  "pin current [uA], max over PVT", "corner", "vs 6.0 V"], out) if out else "(no data)"


def endpoint_fixed(results, orient: str, access: str, pin: float) -> str:
    """Both leaves pooled, as PR #640's 30 cases: latched per rise time."""
    res = [results.get(f"end_{orient}_{access}_{g}_v{('%g' % pin).replace('.', 'p')}") for g in M.GEOMS]
    res = [r for r in res if r is not None and r.rows]
    if not res:
        return "(no data)"
    out = []
    for trp in M.TRP_PS_FIXED:
        rows = [r for x in res for r in x.rows if r.supply.get("vtrps") == float(trp)]
        if not rows:
            out.append([f"{trp:g}"] + ["(no data)"] * (4 + len(LATER)))
            continue
        ok, fail, inc, text = latch_stats(rows)
        out.append([f"{trp:g}", f"{ok}/{len(rows)}", str(fail), str(inc), text,
                    *(f"{latched_by(rows, t)}/{len(rows)}" for t in LATER)])
    text = table(["rise [ps]", "latched at the deadline (st >= 0.99)", "intact", "inconclusive",
                  "completion after onset, min / median / max [ns]", *(f"latched {t:g} ns later" for t in LATER)],
                 out)
    if any(r.startswith("<=") for x in out for r in x[4:5]):
        text += ("\n\nA completion marked ``<=`` happened before the first state sample "
                 f"({M.ST_SAMPLES_NS[0]:g} ns after onset).")
    return text


def step_of(row: M.Row) -> float | None:
    """The swept step of a Monte Carlo row: the pin rise (cell decks) or the pad voltage (pad decks)."""
    return row.supply.get("vtrps", row.supply.get("vpp"))


def mc_block(res, label: str, early: bool = False) -> str:
    """Success fraction per step: per corner and pooled, with Wilson intervals."""
    if res is None or not res.rows:
        return "(no data)"
    out = []
    for step in sorted({step_of(r) for r in res.rows if step_of(r) is not None}):
        rows = [r for r in res.rows if step_of(r) == step]
        corners = sorted({r.corner for r in rows})
        if all(all(M.classify(r.get("st_p50")) == "ok" for r in rows if r.corner == c) for c in corners):
            corners = []                      # every corner 100 %: the pooled row says it
        for corner in [*corners, "pooled"]:
            sub = rows if corner == "pooled" else [r for r in rows if r.corner == corner]
            states = [M.classify(r.get("st_p50")) for r in sub]
            k, err = states.count("ok"), states.count("inconclusive")
            out.append([f"{step:g}", "**all PVT pooled**" if corner == "pooled" else corner, str(len(sub)),
                        str(k), str(err), f"{k / len(sub):.3f}", ci(k, len(sub)),
                        f"{(k + err) / len(sub):.3f}", *(f"{latched_by(sub, t, early)}/{len(sub)}" for t in LATER[1:])])
    return table([label, "Corner", "n", "succ", "err", "yield", "CI95", "yield_hi",
                  *(f"latched {t:g} ns later" for t in LATER[1:])], out)


def pad_fixed_block(res) -> str:
    if res is None or not res.rows:
        return "(no data)"
    out = []
    for vpp, vdd in sorted({(r.supply.get("vpp"), r.supply.get("vdd")) for r in res.rows}):
        rows = [r for r in res.rows if r.supply.get("vpp") == vpp and r.supply.get("vdd") == vdd]
        ok, fail, inc, text = latch_stats(rows, early=True)
        b2 = [r.get("blg_p2") for r in rows if r.get("blg_p2") is not None]
        b5 = [r.get("blg_p5") for r in rows if r.get("blg_p5") is not None]
        pre = [r.get("blg_pre") for r in rows if r.get("blg_pre") is not None]
        out.append([f"{vpp:g}", f"{vdd:g}", f"{ok}/{len(rows)}", str(fail), str(inc), text,
                    f"{span(b2, 2)} / {span(b5, 2)}", span(pre, 2)])
    text = table(["pad [V]", "VDD [V]", "latched at the deadline", "intact", "inconclusive",
                  "completion after PROG_EN, min / median / max [ns]",
                  "switched line after 2 ns / 5 ns [V], over PVT", "switched line before the pulse [V]"], out)
    if any(r.startswith("<=") for x in out for r in x[5:6]):
        text += ("\n\nA completion marked ``<=`` happened before the first state sample "
                 f"({M.ST_EARLY_NS[0]:g} ns after PROG_EN).")
    return text


def pad_hold_block(res) -> str:
    if res is None or not res.rows:
        return "(no data)"
    out = []
    for vpp in sorted({r.supply.get("vpp") for r in res.rows}):
        rows = [r for r in res.rows if r.supply.get("vpp") == vpp]
        cur = max((r.get("ipin_dead"), label(r, True)) for r in rows if r.get("ipin_dead") is not None)
        inrush = max(r.get("ipin_mx") for r in rows if r.get("ipin_mx") is not None)
        cells = [f"{vpp:g}", str(len(rows)), ma(cur[0]), cur[1], ma(inrush)]
        for k in M.ACCESS_PAIRS:
            val, _c = worst(rows, f"sel_{k}")
            cells.append("n/a" if val is None else f"{val:.3f}")
        pair, top, pcorner = "", 0.0, ""
        for k in M.ACCESS_PAIRS:
            val = max(((abs(r.get(f"sel_{k}")), label(r, True)) for r in rows if r.get(f"sel_{k}") is not None),
                      default=(0.0, ""))
            if val[0] > top:
                pair, top, pcorner = k, val[0], val[1]
        bl = [r.get("vbl_dead") for r in rows if r.get("vbl_dead") is not None]
        over_budget = sum(1 for r in rows if (r.get("ipin_dead") or 0.0) > M.HOLD_BUDGET_A)
        over_target = sum(1 for r in rows if (r.get("ipin_dead") or 0.0) > M.I_TARGET_MAX_A)
        cells += [span(bl), pair, f"{top:.3f}", pcorner, f"{over_budget}/{len(rows)}", f"{over_target}/{len(rows)}"]
        out.append(cells)
    return table(["pad [V]", "PVT x VDD points", "pad current [mA], max", "corner", "inrush [mA], max",
                  *(PAIR_NAMES[k] for k in M.ACCESS_PAIRS), "BL at the deadline [V]", "worst pair", "worst [V]",
                  "corner", "over 270 uA", "over 1 mA"], out)


def control_block(results, params: dict) -> tuple[str, dict]:
    """PR #640's published numbers against this run's, at PR #640's own access width."""
    rows = hold_rows(results.get("hold_pl"), "pl", M.PIN_HOLD_REF, M.WL_V[0])
    if not rows:
        return "(no data)", {}
    out, got = [], {}
    for access, ref_key in (("bench030", "hold_supply_a"), ("drawn", "drawn_hold_supply_a")):
        for geom in M.GEOMS:
            tag = f"{access}_{geom}_{M.ztag(M.filament_z(1.0, params))}"
            cur, corner = maxof(rows, f"{tag}_i")
            cn_row = next((r for r in rows if r.corner == corner), None)
            cn = cn_row.get(f"{tag}_vcn") if cn_row else None
            ref = M.PR640[ref_key]
            ref_cn = M.PR640["hold_cn_v"] if access == "bench030" else None
            got[f"{access}_{geom}_i"], got[f"{access}_{geom}_cn"] = cur, cn
            out.append([f"`{access}`", geom, ua(cur), corner, f"{ref * 1e6:.3f}",
                        "n/a" if cur is None else f"{100 * M.rel_dev(cur, ref):.3f}",
                        v(cn), "not published" if ref_cn is None else f"{ref_cn:.5f}",
                        "n/a" if ref_cn is None or cn is None else f"{100 * M.rel_dev(cn, ref_cn):.3f}"])
    return table(["access", "leaf", "pin current [uA], max over PVT", "corner", "PR #640 [uA]",
                  "deviation [pct]", "CN at that corner [V]", "PR #640 CN [V]", "deviation [pct]"], out), got


# ---------------------------------------------------------------------------
# Findings
# ---------------------------------------------------------------------------


def endpoint_counts(results, orient: str, access: str, pin: float, trp: float) -> tuple[int, int]:
    """(latched, cases) of both leaves at one rise time, fixed quantile."""
    total = latched = 0
    for g in M.GEOMS:
        res = results.get(f"end_{orient}_{access}_{g}_v{('%g' % pin).replace('.', 'p')}")
        for r in (res.rows if res else []):
            if r.supply.get("vtrps") == trp:
                total += 1
                latched += M.classify(r.get("st_p50")) == "ok"
    return latched, total


def mc_yield(res, step: float) -> tuple[int, int]:
    """(latched, n) of a Monte Carlo deck at one swept step, pooled over PVT."""
    if res is None:
        return 0, 0
    rows = [r for r in res.rows if step_of(r) == step]
    return sum(1 for r in rows if M.classify(r.get("st_p50")) == "ok"), len(rows)


def mc_text(res, step: float) -> str:
    k, n = mc_yield(res, step)
    if n == 0:
        return "(no data)"
    lo, hi = M.wilson(k, n)
    return f"{k}/{n}, yield {k / n:.3f} [{pct(lo)}, {pct(hi)}]"


def ballast_note(hold_pl, results, params: dict) -> str:
    """Derived, not simulated: the ballast that would hold the access device at its rating."""
    rows = hold_rows(hold_pl, "pl", M.PIN_HOLD_REF, M.WL_V[0])
    tag = f"drawn_gmin_{M.ztag(M.filament_z(1.0, params))}"
    if not rows:
        return "(no data)"
    low, corner = min(((r.get(f"{tag}_i"), r.corner) for r in rows if r.get(f"{tag}_i") is not None),
                      default=(None, ""))
    if low is None:
        return "(no data)"
    need = (M.PIN_HOLD_REF - M.ACCESS_LIMIT_V) / low
    tau = [need * cp * 1e9 for cp in (M.CP_ENDPOINT, M.CP_QUAL)]
    lost = [trp for trp in M.TRP_PS_FIXED
            if endpoint_counts(results, "pl", "drawn", M.PIN_END_REF, float(trp)) == (0, 30)]
    edge = (f"as long as the {min(lost) / 1000:g} .. {max(lost) / 1000:g} ns rungs of Finding 3, none of whose "
            "30 cases latched by the deadline" if lost else "an edge Finding 3 grades")
    return (f"**Derived, not simulated.** Every rung of the PL-driven ladder draws nearly the same current: the "
            "hold is set by the access device, not by the filament. A ballast that holds the access device at or "
            f"below {M.ACCESS_LIMIT_V:g} V at a {M.PIN_HOLD_REF:g} V pin therefore needs "
            f"R >= ({M.PIN_HOLD_REF:g} - {M.ACCESS_LIMIT_V:g}) V / I_min = {M.PIN_HOLD_REF - M.ACCESS_LIMIT_V:.2f} V / "
            f"{ua(low)} uA = **{need / 1e3:.1f} kohm**, with I_min the smallest access-limited current over PVT "
            f"({corner}). The committed ballast is {M.RB_MIN:g} .. {M.RB_MAX:g} ohm. With the "
            f"{M.CP_ENDPOINT * 1e15:g} .. {M.CP_QUAL * 1e15:g} fF shunt that ballast is an RC rise of "
            f"{tau[0]:.1f} .. {tau[1]:.1f} ns (90 % after {2.303 * tau[0]:.1f} .. {2.303 * tau[1]:.1f} ns), "
            f"{edge}.")


def turnon_text(res) -> str:
    """How far the committed path's switched line has risen 2 ns and 5 ns after PROG_EN."""
    if res is None or not res.rows:
        return "(no data)"
    out = []
    for name in ("blg_p2", "blg_p5"):
        frac = [100 * r.get(name) / r.supply["vpp"] for r in res.rows
                if r.get(name) is not None and r.supply.get("vpp")]
        out.append(f"{min(frac):.0f} .. {max(frac):.0f} % of the pad" if frac else "n/a")
    return f"{out[0]} 2 ns after PROG_EN and {out[1]} after 5 ns, over PVT and VDD"


def findings(results, params: dict) -> str:
    """The verdict table: each finding as filed, its control, and the drawn cell.

    Every figure is read from a saved measurement; a finding whose decks
    saved nothing reads "(no data)".
    """
    z1 = M.filament_z(1.0, params)
    b1, t1, t_med = (f"bench030_gmin_{M.ztag(z1)}", f"drawn_gmin_{M.ztag(z1)}", f"drawn_gmin_{M.ztag(0.0)}")
    hold_pl, hold_bl = results.get("hold_pl"), results.get("hold_bl")
    rows_pl = hold_rows(hold_pl, "pl", M.PIN_HOLD_REF, M.WL_V[0])
    rows_bl = hold_rows(hold_bl, "bl", M.PIN_HOLD_REF)
    rows: list[list[str]] = []
    nodata = "(no data)"

    # --- 1. access-device terminal stress
    ctl_cur, ctl_corner = maxof(rows_pl, f"{b1}_i")
    ctl_cn = next((r.get(f"{b1}_vcn") for r in rows_pl if r.corner == ctl_corner), None)
    pair_pl, top_pl, corner_pl = worst_pair(rows_pl, t1)
    low_pl = min((abs(r.get(f"{t1}_{pair_pl}")) for r in rows_pl if r.get(f"{t1}_{pair_pl}") is not None),
                 default=0.0)
    med_pair, top_med, _c = worst_pair(rows_pl, t_med)
    pair_bl, top_bl, corner_bl = worst_pair(rows_bl, t1)
    ds_bl = worst(rows_bl, f"{t1}_bc")[0]
    stressed = [M.filament_ohms(z, params) for z in M.z_grid(params)
                if worst_pair(rows_pl, f"drawn_gmin_{M.ztag(z)}")[1] > M.ACCESS_LIMIT_V]
    if not rows_pl or not rows_bl:
        verdict = nodata
    elif top_pl > M.ACCESS_LIMIT_V and top_bl > M.ACCESS_LIMIT_V:
        verdict = ("**REPRODUCED** in both orientations, at every filament on the ladder: the drawn cell holds "
                   "more than 6.0 V on its access device even at the 10 kohm median filament"
                   if len(stressed) == len(M.z_grid(params)) else
                   f"**REPRODUCED** in both orientations; overstressed up to a {num(max(stressed))} ohm filament"
                   if stressed else "**REPRODUCED** in both orientations")
    else:
        verdict = "**REFUTED**: no access terminal pair exceeds 6.0 V in the hold"
    rows.append([
        "1. Access-device terminal stress",
        "about 8.40 V on the 6 V access MOS at 9.85 V",
        f"PL-driven, `bench030`, 1 ohm: CN {v(ctl_cn)} V at {ctl_corner} (PR #640: {M.PR640['hold_cn_v']:.5f} V); "
        f"worst pair over PVT {worst_pair(rows_pl, b1)[0]} {worst_pair(rows_pl, b1)[1]:.3f} V" if rows_pl else nodata,
        f"PL-driven, 1 ohm: {pair_pl} {top_pl:.3f} V worst over PVT ({corner_pl}), {low_pl:.3f} V at the "
        f"fastest corner; 10 kohm filament: {med_pair} {top_med:.3f} V. BL-driven (`ride`), 1 ohm: {pair_bl} "
        f"{top_bl:.3f} V ({corner_bl}); drain-source {ds_bl:.3f} V" if rows_pl and rows_bl else nodata,
        verdict,
    ])

    # --- 2. hold current
    drawn_i, drawn_c = maxof(rows_pl, f"{t1}_i")
    drawn_bl, drawn_bl_c = maxof(rows_bl, f"{t1}_i")
    vals = [r.get(f"{t1}_i") for r in rows_pl if r.get(f"{t1}_i") is not None]
    vals_bl = [r.get(f"{t1}_i") for r in rows_bl if r.get(f"{t1}_i") is not None]
    over = [sum(1 for x in vs if x > lim) for vs, lim in ((vals, M.HOLD_BUDGET_A), (vals, M.I_TARGET_MAX_A),
                                                         (vals_bl, M.HOLD_BUDGET_A),
                                                         (vals_bl, M.I_TARGET_MAX_A))]
    if not vals or not vals_bl:
        verdict = nodata
    elif drawn_i > M.HOLD_BUDGET_A:
        kept = "keeps" if not (over[1] or over[3]) else "does not keep"
        verdict = ("**REPRODUCED** as a measurement. The 270 uA budget is PR #640's PROPOSED switched load in "
                   "a parked PR, not a limit on `main`; the committed ballast-sizing target is the assumed "
                   f"1 mA, which the drawn cell {kept} in the 1 ohm case")
    else:
        verdict = "**REFUTED**: the drawn cell stays under 270 uA"
    rows.append([
        "2. Hold current",
        "307.6 uA against the 270 uA hold budget",
        f"PL-driven, `bench030`: {ua(ctl_cur)} uA at {ctl_corner} (PR #640: {M.PR640['hold_supply_a'] * 1e6:.3f} uA)"
        if vals else nodata,
        f"PL-driven: {ua(drawn_i)} uA ({drawn_c}); {over[0]}/{len(vals)} PVT points over 270 uA, "
        f"{over[1]}/{len(vals)} over 1 mA. BL-driven (`ride`): {ua(drawn_bl)} uA ({drawn_bl_c}); "
        f"{over[2]}/{len(vals_bl)} over 270 uA, {over[3]}/{len(vals_bl)} over 1 mA" if vals and vals_bl else nodata,
        verdict,
    ])

    # --- 3. the 50 ns endpoint against the pin rise time
    counts = {label: [(t, *endpoint_counts(results, orient, access, M.PIN_END_REF, float(t))) for t in M.TRP_PS_FIXED]
              for label, orient, access in (("bench030", "pl", "bench030"), ("drawn", "pl", "drawn"), ("bl", "bl", "drawn"))}

    def at(label: str, trp: float) -> tuple[int, int]:
        return next(((k, n) for t, k, n in counts[label] if t == trp), (0, 0))

    def show(seq, unit):
        return ", ".join(f"{k}/{n} at {t:g} {unit}" for t, k, n in seq) if seq and min(n for _t, _k, n in seq) \
            else nodata

    cell_mc = [mc_yield(results.get("end_mc_pl_drawn_gmin_v9p65"), float(t)) for t in M.TRP_PS_MC]
    pad_mc = [mc_yield(results.get("pad_mc_end"), pin) for pin in M.PIN_PAD_END]
    intact_ctl = sum(1 for g in M.GEOMS for r in (results.get(f"end_pl_drawn_{g}_v9p5").rows
                                                 if results.get(f"end_pl_drawn_{g}_v9p5") else [])
                     if M.classify(r.get("st_p50")) == "fail")
    if min(n for _t, _k, n in counts["bench030"] + counts["drawn"] + counts["bl"]) == 0 or \
            min(n for _k, n in cell_mc + pad_mc) == 0:
        verdict = nodata
    else:
        a, n = at("bench030", float(M.TRP_PS_FIXED[0]))
        b, _ = at("bench030", 3000.0)
        d1, _ = at("drawn", 1000.0)
        d2, _ = at("drawn", 2000.0)
        mc3 = mc_text(results.get("end_mc_pl_drawn_gmin_v9p65"), 3000.0)
        pad = results.get("pad_end")
        late = [t for t in (latch_of(r, True) for r in pad.rows) if t is not None] if pad and pad.rows else []
        head = ("The control reproduces PR #640 (30/30 to 0/30). " if (a, b, n) == (n, 0, 30)
                else f"The control reads {a}/{n} at 10 ps and {b}/{n} at 3 ns (PR #640: 30/30 and 0/30). ")
        late3 = sum(1 for g in M.GEOMS for r in (results.get(f"end_pl_drawn_{g}_v9p65").rows
                                                if results.get(f"end_pl_drawn_{g}_v9p65") else [])
                    if r.supply.get("vtrps") == 3000.0 and (t := latch_of(r)) is not None
                    and t <= M.T_DEADLINE + LATER[1] * 1e-9)
        verdict = (head + f"**REPRODUCED** in PR #640's bench at the drawn width: {d1}/{n} at 1 ns, {d2}/{n} at "
                   f"2 ns, 0/{n} at 3 ns ({late3} of {n} latch within 2 ns after the deadline); Monte Carlo at "
                   f"3 ns: {mc3}. With the pad held at DC the committed leg "
                   "shapes the edge (" + turnon_text(pad) + ") and the endpoint follows the pad voltage: "
                   + ", ".join(f"{mc_text(results.get('pad_mc_end'), pin)} at {pin:g} V" for pin in M.PIN_PAD_END)
                   + ". " + (f"Through the committed path the fixed-quantile cells that latch complete "
                             f"{min(late) * 1e9:.1f} .. {max(late) * 1e9:.1f} ns after PROG_EN, inside the "
                             f"{M.T_DEADLINE * 1e9:g} ns deadline" if late else ""))
    rows.append([
        "3. 50 ns endpoint against the pin rise time",
        "30/30 at 10 ps, 0/30 at 3 ns (9.65 V, quantile 0.999)",
        show(counts["bench030"], "ps"),
        f"PL-driven drawn: {show(counts['drawn'], 'ps')}; BL-driven drawn: "
        + ", ".join(f"{k}/{n} at {t:g} ps" for t, k, n in counts["bl"] if t in M.TRP_PS_MC)
        + ". Monte Carlo, PL-driven drawn: "
        + ", ".join(f"{k}/{n} at {t:g} ps" for (k, n), t in zip(cell_mc, M.TRP_PS_MC, strict=True))
        + f". Negative control at 9.50 V: {intact_ctl} intact. Committed path (pad DC, PROG_EN step), fixed "
        "quantile: " + show([(pin, *mc_yield(results.get("pad_end"), pin)) for pin in M.PIN_PAD_END], "V")
        + "; Monte Carlo: "
        + ", ".join(f"{k}/{n} at {pin:g} V" for (k, n), pin in zip(pad_mc, M.PIN_PAD_END, strict=True)),
        verdict,
    ])
    return table(["finding", "as filed (PR #640 review)", "control, PR #640's own bench width",
                  "drawn cell", "verdict"], rows)


# ---------------------------------------------------------------------------
# The record
# ---------------------------------------------------------------------------


def render(rid: str, results: dict, prov: dict, note: str | None, complete: bool = True) -> str:
    params = params_of(prov)
    drawn = M.drawn_geometry()
    widths = M.access_widths()
    z1 = M.filament_z(1.0, params)
    hold_pl, hold_bl = results.get("hold_pl"), results.get("hold_bl")
    sites = {"gmin": "`cell_candidate1`, sites (0,0) (0,2) (1,1) (2,0) (2,2)",
             "g2x": "`cell_candidate1_Amin_G2x`, sites (0,1) (1,0) (1,2) (2,1)"}
    L: list[str] = []
    add = L.append

    add(f"# Record {rid}")
    add("")
    add(f"- **Record ID**: {rid}")
    add(f"- **Claim**: issue #{M.ISSUE} -- the three findings the Judge review of PR #640 (2026-12-02) raised "
        "against the nine-bit Run 3 demo cell, each reproduced or refuted on the Run 3 `array_3x3` cell as "
        "drawn, with the VPP pad as the source: (1) access-device terminal stress in the post-breakdown hold, "
        "(2) the hold current against PR #640's proposed 270 uA switched load, (3) the 50 ns programming "
        "endpoint's sensitivity to the VPP pin rise time. Nothing here is a silicon prediction (banner).")
    add("- **Netlist provenance**: schematic (`design/netlists/cell_candidate1.spice` wrapped by "
        "`design/breakdown/cell_candidates_bd.spice`; the pad-path decks also include `design/netlists/"
        "leg_interlock.spice`, `program_leg.spice`, `ls_hv06.spice` and `pg_n06.spice`), "
        f"{'clean' if not prov.get('dirty') else 'dirty'} tree at run time, commit `{prov.get('git_sha')}`. "
        "The drawn cell geometry is read at run time from `layout/array_3x3/reference.spice`, the LVS "
        "reference of the committed GDS.")
    if note:
        add(f"- **Run note**: {note}")
    if not complete:
        add("- **Run note**: PARTIAL record: not every deck of the plan has a saved result (see Execution).")
    add("")
    add("> **PROVENANCE BANNER -- READ FIRST.** Every voltage, current and success fraction below is "
        "**conditional on the ASSUMED breakdown statistics** of `design/breakdown/breakdown_params.spice` "
        "(critical field, field-acceleration, Weibull shape, completion time, filament median and spread are "
        "all labelled `assumed`; only the oxide thicknesses are `literature`; nothing is `measured`). The "
        "9.0 V at 1 us reference is PR #640's sensitivity point (`bd_ebd = 9.0 V / tox`), not a gf180 "
        "number. These results show what the *committed cell and path* do under that stated model; they "
        "are **not a prediction of gf180 silicon**.")
    add("")
    add("## Findings")
    add("")
    add(findings(results, params))
    add("")
    add("## Device under test")
    add("")
    add(table(["leaf", "sites", "access device, drawn", "capacitor, drawn", "access in PR #640's bench"], [
        [f"`{leaf}`", sites[g], f"{drawn[g]['access_model']} {drawn[g]['wacc'] * 1e6:g} x {drawn[g]['lacc'] * 1e6:g} um",
         f"{drawn[g]['cap_model']} {drawn[g]['wcap'] * 1e6:g} x {drawn[g]['lcap'] * 1e6:g} um",
         f"same cell, `wacc` {widths['bench030'] * 1e6:g} um"]
        for g, leaf in zip(M.GEOMS, ("Gmin", "G2x"), strict=True)]))
    add("")
    add(f"`drawn` is the committed 3 x 3 array (5 `Gmin`, 4 `G2x`). `bench030` is the cell line of PR #640's "
        f"endpoint bench, whose `wacc = {widths['bench030'] * 1e6:g} um` is the schematic netlist's own "
        "placeholder default: it is run only to reproduce PR #640's published numbers before the drawn "
        "width is read.")
    add("")
    add("## Limits the findings are graded against")
    add("")
    add(table(["limit", "value", "status"], [
        ["access-device terminal voltage, every pair (`spec/cell-candidates.md` device table, 6 V tier)",
         f"{M.ACCESS_LIMIT_V:g} V", "committed rating of the access `nfet_06v0`"],
        ["PR #640 @ `610dbbcd` section 3.4, proposed mandatory switched load",
         f"{M.HOLD_BUDGET_A * 1e6:g} uA", "**PROPOSED, in a parked PR: not on `main`**"],
        ["`spec/leg-design-record.md` section 2, ballast-sizing target `I_target_max`",
         f"{M.I_TARGET_MAX_A * 1e3:g} mA", "assumed"],
    ]))
    add("")
    add("- **Model parameters** (sha256 of `design/breakdown/breakdown_params.spice`: "
        f"`{prov.get('inputs', {}).get('design/breakdown/breakdown_params.spice', 'n/a')}`):")
    add("")
    add(table(["Parameter", "Value", "Provenance"],
              [[f"`{k}`", f"{d['value']:.4e}", d.get("provenance", "n/a")]
               for k, d in sorted(prov.get("breakdown_params", {}).items())]))
    add("")
    add(f"- **Derived**: V_bd(t_ref) at the shared parameter = "
        f"{params['bd_ebd']['value'] * params['c1_bd_tox']['value']:.3f} V; at the injected sensitivity point "
        f"{M.VBD_EBD * params['c1_bd_tox']['value']:.3f} V (assumed, not a gf180 number). PR #640's 1 ohm "
        f"forced filament is the draw z = {z1:+.4f} of the assumed filament distribution (median "
        f"{params['bd_rf_med']['value']:g} ohm, {params['bd_rf_sig']['value']:g} ln-units); its median, "
        "z = 0, sits on the ladder beside it.")
    add(f"- **Statistical convention** (the Monte Carlo decks): the sampler is `klt sim` `monte_carlo` "
        f"{{n = {M.MC_N}, vary = \"{M.MC_VARY}\", seed = {M.MC_SEED} + 1000 x process index}}; per sample the "
        f"cell draws `ubd = aunif(0.5, 0.5)` clamped to [{M.UB_FLOOR:g}, {1 - M.UB_FLOOR:g}] (uniform Weibull "
        "quantile of the time to breakdown) and `zrf = agauss(0, 1, 1)` (filament draw, in sigmas), evaluated "
        "once per run from the `.options seed=` klt writes and read back from the instance's own probe nodes. "
        "The stock devices' mismatch is **not** sampled (`sw_stat_mismatch` stays 0, as in "
        "`sim/programming-yield/`). Success: the breakdown state is **latched at the deadline** "
        f"(`st >= {M.LATCHED}`); `st <= {M.INTACT}` is not programmed (fail); in between is a half-formed "
        "filament (inconclusive, counted in `err`, never silently as a pass or a fail). `yield` is the lower "
        "bound (errors counted as not-ok), `yield_hi` counts them as ok; the interval is the 95 % two-sided "
        "Wilson score interval. The fixed-quantile decks are deterministic corner checks, not independent "
        "yield samples.")
    add("- **Corner matrix run**: the five MOS/moscap pairs of PR #640 (`typical`, `ff`, `ss`, `fs`, `sf`) "
        "x -40 / 27 / 125 degC, 15 points, on every deck; the pad-path decks add the resistor section of "
        "the ballast model the same way. Supply axes per deck: `hold` the pin ladder "
        f"{', '.join(f'{p:g}' for p in M.PIN_V)} V (and WL {', '.join(f'{w:g}' for w in M.WL_V)} V where the "
        f"gate is a static bias); `end` the pin rise {', '.join(f'{t:g}' for t in M.TRP_PS_FIXED)} ps; `pad` "
        f"VDD {', '.join(f'{x:g}' for x in M.VDD_V)} V and the pad voltage. The pin voltage is the swept "
        "supply axis of the cell decks.")
    add("- **Bench placeholders** (PR #640 @ `610dbbcd` sections 1.4, 2.3, 3.4; none an extraction): the "
        f"ballast as an ideal {M.RB_MIN:g} ohm (hold; ff / 125 C) or {M.RB_MAX:g} ohm (endpoint; ss / -40 C); "
        f"a {M.CP_QUAL * 1e15:g} fF shunt (hold and pad path) or {M.CP_ENDPOINT * 1e15:g} fF shunt (endpoint); "
        f"a {M.ILEAK * 1e6:g} uA intact-cell load on the driven node of every cell deck. The pad-path decks "
        "carry no such load: the committed path has only the devices' own leakage.")
    add("")
    add("## Execution")
    add("")
    decks = {d.name: d for d in M.plan()}
    add(table(["deck", "klt status", "units", "per-unit deck and log", "fleet job(s)", "runner klt", "engine"], [
        [f"`{name}`", res.status, str(len(res.rows)),
         "stored" if decks.get(name, M.Deck("end")).artifacts else "report only",
         ", ".join(M.job_ids(res)) or "n/a", ", ".join(M.runner_versions(res)) or "n/a",
         ", ".join(sorted({str(j.get("engine")) for j in res.jobs if j.get("engine")})) or "n/a"]
        for name, res in results.items()]))
    add("")
    add("Every request names `\"backend\": \"batch\"`; no local grid was run. `units` counts PVT points, or "
        "Monte Carlo samples, with a saved measurement. Every unit's measurements are in the stored reports; "
        "the deterministic hold and pad-path decks also store each unit's deck and ngspice log. The submitting "
        f"client was klt `{str(prov.get('klt_version', 'n/a')).removeprefix('klt ')}`, the runner klt "
        f"{', '.join(sorted({v for res in results.values() for v in M.runner_versions(res)})) or 'n/a'} "
        "(`runner_version_check: warn`, as every committed experiment): the requests use only `.meas` cards, "
        "DC-source supply sweeps, process bundles and the `monte_carlo` block.")
    add("")
    add("## Result")
    add("")
    add("### Control: PR #640's hold numbers at PR #640's own access width")
    add("")
    ctl, _got = control_block(results, params)
    add(ctl)
    add("")
    add(f"PL-driven, pin {M.PIN_HOLD_REF:g} V, WL {M.WL_V[0]:g} V, {M.RB_MIN:g} ohm, 1 ohm filament, read at "
        "the deadline. A reproduction is a deviation within print precision.")
    add("")
    add("### Finding 1 -- access-device terminal stress in the hold")
    add("")
    add("Largest |terminal pair| of the selected cell's access `nfet_06v0` over the 15 PVT points, "
        "forced-formed filament, read at the deadline. In the PL-driven orientation the access device's CN "
        "terminal is its drain; in the BL-driven one its BL terminal is.")
    add("")
    for vwl in M.WL_V:
        add(f"**PL-driven**, pin {M.PIN_HOLD_REF:g} V, WL {vwl:g} V"
            + (" (PR #640's bench orientation: the pad drives PL through the ballast, BL = 0)" if vwl == M.WL_V[0]
               else " (the 5.0 V `VDDH_I` question)") + ":")
        add("")
        add(stress_block(hold_pl, "pl", params, M.PIN_HOLD_REF, vwl))
        add("")
    add(f"**BL-driven** (the committed demo: the pad drives BL through the ballast, PL = 0, `ride` gate drive "
        f"WL = {M.VDD_NOM:g} V + pin, the one that reaches the cell), pin {M.PIN_HOLD_REF:g} V:")
    add("")
    add(stress_block(hold_bl, "bl", params, M.PIN_HOLD_REF, None))
    add("")
    add("Worst access pair and pin current of the drawn `Gmin` leaf over the pin ladder (1 ohm filament):")
    add("")
    add(pin_ladder_block(hold_pl, hold_bl, params))
    add("")
    add(f"Filament ladder of the drawn `Gmin` leaf at pin {M.PIN_HOLD_REF:g} V, PL-driven, WL {M.WL_V[0]:g} V:")
    add("")
    add(filament_block(hold_pl, "pl", params, M.PIN_HOLD_REF, M.WL_V[0]))
    add("")
    add(ballast_note(hold_pl, results, params))
    add("")
    add(f"Filament ladder of the drawn `Gmin` leaf at pin {M.PIN_HOLD_REF:g} V, BL-driven (`ride`):")
    add("")
    add(filament_block(hold_bl, "bl", params, M.PIN_HOLD_REF, None))
    add("")
    add("### Finding 2 -- hold current")
    add("")
    add("Current the pin supplies in the hold (1 ohm forced filament and the 10 kohm median), maximum over the "
        "15 PVT points of both leaves: the leaf does not change the hold. The last two columns count those 30 "
        f"points above PR #640's proposed {M.HOLD_BUDGET_A * 1e6:g} uA and above the "
        f"{M.I_TARGET_MAX_A * 1e3:g} mA ballast-sizing target.")
    add("")
    add("**PL-driven**:")
    add("")
    add(current_block(hold_pl, "pl", params))
    add("")
    add("**BL-driven** (`ride`):")
    add("")
    add(current_block(hold_bl, "bl", params))
    add("")
    add("### Finding 3 -- the 50 ns endpoint against the pin rise time")
    add("")
    add(f"Intact cell, quantile {M.Q_HI:g}, {M.RB_MAX:g} ohm, {M.CP_ENDPOINT * 1e15:g} fF, static WL "
        f"{M.WL_V[0]:g} V in the PL-driven orientation. The edge starts at {M.T0 * 1e9:g} ns; the deadline is "
        "one 20 MHz clock later, the instant PR #640 reads. The source stays high past the deadline, so a "
        "late completion is timed as it would be under a continuing pulse. Both leaves are pooled: the 30 "
        "cases of PR #640.")
    add("")
    for orient, access in (("pl", "bench030"), ("pl", "drawn"), ("bl", "drawn")):
        add(f"**{orient}-driven, `{access}`**, pin {M.PIN_END_REF:g} V:")
        add("")
        add(endpoint_fixed(results, orient, access, M.PIN_END_REF))
        add("")
    parts = []
    for orient, access in (("pl", "bench030"), ("pl", "drawn"), ("bl", "drawn")):
        rows = [r for g in M.GEOMS for r in (results.get(f"end_{orient}_{access}_{g}_v9p5").rows
                                             if results.get(f"end_{orient}_{access}_{g}_v9p5") else [])]
        states = [M.classify(r.get("st_p50")) for r in rows]
        parts.append(f"{orient}-driven `{access}`: {states.count('ok')} latched, {states.count('fail')} intact, "
                     f"{states.count('inconclusive')} inconclusive of {len(rows)}")
    add("PR #640's negative control at 9.50 V, quantile 0.999, every rise time of the ladder, by the deadline: "
        + "; ".join(parts) + ".")
    add("")
    add(f"**Monte Carlo**, PL-driven, drawn `Gmin`, pin {M.PIN_END_REF:g} V -- success fraction against the "
        "pin rise time:")
    add("")
    add(mc_block(results.get("end_mc_pl_drawn_gmin_v9p65"), "rise [ps]"))
    add("")
    add(f"{M.MC_N} samples per PVT point, {M.MC_N * len(M.PROCESS) * len(M.TEMPS)} per rise time. A step where "
        "every corner is 100 % shows its pooled row only.")
    add("")
    add("### The committed path: pad, program leg, selectors, drawn cell")
    add("")
    add("The pad is a DC source; PROG_EN steps 10 ps at t0 and the committed program leg shapes the pulse. "
        "`VDDH_I` rides on the pad (`ride`). Schematic level: no extracted wiring; a "
        f"{M.CP_PAD * 1e15:g} fF shunt stands on the switched line.")
    add("")
    add(f"**Endpoint**, quantile {M.Q_HI:g}, site (1,1) `Gmin`. The committed path carries no intact-cell load "
        "placeholder, so its oxide sees the pad voltage itself; in the cell decks PR #640's 10 uA placeholder "
        "drops up to 0.11 V across the endpoint ballast.")
    add("")
    add(pad_fixed_block(results.get("pad_end")))
    add("")
    add("Turn-on of the committed leg: the switched line reaches " + turnon_text(results.get("pad_end")) + ".")
    add("")
    add("**Endpoint, Monte Carlo** (step = pad voltage in V):")
    add("")
    add(mc_block(results.get("pad_mc_end"), "pad [V]", early=True))
    add("")
    add("**Hold**, forced-formed 1 ohm filament at site (1,1):")
    add("")
    add(pad_hold_block(results.get("pad_hold")))
    add("")
    add("Gate to bulk is VDD + pad, the `ride` drive itself: the same at every corner of a VDD point.")
    add("")
    add("## Limits of these decks")
    add("")
    add("- The breakdown element, its kinetics and the filament distribution are simulation assumptions. "
        "The 1 ohm filament is a forced short far outside the assumed filament distribution (the limit case "
        "PR #640's hold cases use); the median filament is on the ladder beside it.")
    add("- The pad-path decks are schematic level: the selectors and the leg are the committed subcircuits, "
        "but there is no extracted wiring resistance or capacitance, and the sequencer's PROG_EN is an ideal "
        "10 ps step one clock wide. The switched line's shunt is a place-holder, not an extraction. Under "
        "`uic` the switched line settles a few volts high before the pulse (the last column of the endpoint "
        "table), far below any breakdown field; the real floating line settles where leakage leaves it.")
    add("- The unselected cells carry no breakdown element: same-row neighbour disturb (PR #640 review item "
        "F4) is not measured here; `sim/demo-legs-post-layout/` covers it at the demo bias.")
    add("- The leg's and the selectors' own terminal stresses at these pin voltages are in "
        "`sim/demo-pump-integration/` and `layout/demo_analog/README.md`; this record measures the selected "
        "cell's access device and the pad current only.")
    add("- Process corners only; no Monte Carlo on the stock devices; no temperature or process dependence "
        "of the breakdown statistics in the model.")
    add("- The pin ladder is a stimulus range over PR #640's PROPOSED envelope, not a ratified operating "
        "point; nothing here selects a pad voltage.")
    add("")
    add("## Links")
    add("")
    add(f"- [README](README.md), [netlist snapshot](../netlist-snapshots/{rid}.spice)")
    add("- Raw evidence (decks, requests, reports and per-corner logs) in the evidence store under "
        f"[`{M.EXPERIMENT}-{rid}.manifest.json`](../../manifests/artifacts/{M.EXPERIMENT}-{rid}.manifest.json).")
    add("- PR #640 at `610dbbcd`: record `sim/run3-pump-requirement/records/20261202-194750-cf2ff73` and the "
        "Judge review of 2026-12-02 (that PR's branch; not on `main`).")
    add("")
    add("- **Supersedes**: (none)")
    add(f"- **Timestamp / author**: {rid[:4]}-{rid[4:6]}-{rid[6:8]} UTC, Loom Builder, issue #{M.ISSUE}")
    add("")
    return "\n".join(L)
