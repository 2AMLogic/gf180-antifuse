"""Render HV pad protection corner results as Markdown evidence records."""

from __future__ import annotations

import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR.parent))
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_hv_model") or load_module(THIS_DIR / "model.py", "sim_hv_model")


def sci(x) -> str:
    return "n/a" if x is None else f"{x:.3g}"


def render_bench(a, bench: str, rows: list[dict]) -> None:
    keys = [k for k in ("vpad_max", "vpl_max", "vox_max", "vr_max", "ipad_max", "ifil_max", "ijn_max", "ijn_hold", "idvdd_hold", "idvss_hold",
                        "voxj_max", "ifilj_max") if any(k in r["vals"] for r in rows)]
    a(f"#### `{bench}` ({sum(r['status'] == 'pass' for r in rows)}/{len(rows)} corners converged)")
    a("")
    a("| Level [V] | corners ok | programmed | " + " | ".join(f"max {k}" for k in keys) + " | violations (corners) |")
    a("|---|---|---|" + "---|" * (len(keys) + 1))
    for lv in sorted({r["level"] for r in rows}, key=abs):
        rs = [r for r in rows if r["level"] == lv]
        ok = [r for r in rs if r["status"] == "pass"]
        prog = sum((r["vals"].get("ifil_max") or 0) > M.V.TRIP_I for r in ok)
        cnt: dict[str, int] = {}
        for r in rs:
            for c in r["codes"]:
                cnt[c] = cnt.get(c, 0) + 1
        mx = {k: max((abs(r["vals"][k]) for r in ok if r["vals"].get(k) is not None), default=None) for k in keys}
        a(f"| {lv:+.2f} | {len(ok)}/{len(rs)} | {prog}/{len(ok)} | " + " | ".join(sci(mx[k]) for k in keys)
          + " | " + ("; ".join(f"`{c}` x{n}" for c, n in sorted(cnt.items())) or "none") + " |")
    a("")


def render(rid: str, cand, vbd: float, lvls: list[float], results: dict, dirty: bool,
           git_sha: str | None = None) -> str:
    """Use the SHA in the record ID when rendering saved results without explicit provenance."""
    if git_sha is None:
        git_sha = rid.rsplit("-", 1)[-1]
    out: list[str] = []
    a = out.append
    a(f"# sim/hv-pad-protection record {rid} -- Candidate {cand.n} (Region {cand.region})")
    a("")
    a("- **Issue**: #210 (part of #203). Evidence for `spec/hv-pad-protection-decision.md`.")
    a(f"- **V_bd (ASSUMED, design/breakdown/breakdown_params.spice)**: {vbd:g} V. Pad levels (signed): "
      + ", ".join(f"{x:+g}" for x in lvls) + f" V = {', '.join(f'{f:g}x' for f in M.FRACTIONS)} V_bd and "
      f"{M.V_PAD_MAX:g} V (16 V + 10 % bench overshoot).")
    a(f"- **Grid per bench**: {len(M.PROCS)} process ({', '.join(M.PROCS)} with moscap/res/diode sections) x "
      f"{len(M.TEMPS)} temperatures ({', '.join(map(str, M.TEMPS))} C) x {len(lvls)} levels = "
      f"{len(M.PROCS) * len(M.TEMPS) * len(lvls)} corners, `klt sim` on the batch fleet. Non-converged corners stay in the denominator.")
    a(f"- **Placeholders**: R_src {M.R_SRC:g} ohm, C_cable {M.C_CABLE:g} F, C_pad {M.C_PAD:g} F, "
      f"C_PL {M.C_PL:g} F, R_acc {M.R_ACC:g} ohm, "
      f"R_fil {M.R_FIL:g} ohm, C_couple {M.C_COUPLE:g} F, R_leak(hi-Z) {M.R_LEAK_HIZ:g} ohm, DVDD {M.DVDD_STD} V, "
      "filament = threshold switch (on at V_bd, off below 0.1 V_bd). Not measured values.")
    a(f"- **Git**: `{git_sha}`" + (" (working tree dirty at run time)" if dirty else ""))
    a("- **Pass/fail rules**: `sim/hv-pad-protection/verdicts.py`. `rating:` = a device past its cited limit; "
      "`function:` = the path did not deliver the intended voltage or the expected programmed state.")
    a("")
    for bench, rows in results.items():
        if isinstance(rows, str):
            a(f"#### `{bench}`\n\nNO RESULT: {rows}\n")
        else:
            render_bench(a, bench, rows)
    return "\n".join(out) + "\n"


# --- shared-die program path (#797) ----------------------------------------------

#: tag of a rated device (model.SD_DEVICES) -> what it is on the die
SD_LABEL = {
    "sw": "program leg switch `MMSW`",
    "lsp1": "leg level shifter `MLSP1` (off while the leg drives)",
    "lsp2": "leg level shifter `MLSP2` (on while the leg drives)",
    "lsn1": "leg level shifter `MLSN1` (on while the leg drives)",
    "lsn2": "leg level shifter `MLSN2` (off while the leg drives)",
    "rb": "leg ballast `XRB`",
    "lcs_n1": "column shifter, selected: pull-down `XM3`",
    "lcs_n2": "column shifter, selected: pull-down `XM4`",
    "lcs_p1": "column shifter, selected: pull-up `XM5`",
    "lcs_p2": "column shifter, selected: pull-up `XM6`",
    "lcu_n1": "column shifter, unselected: pull-down `XM3`",
    "lcu_n2": "column shifter, unselected: pull-down `XM4`",
    "lcu_p1": "column shifter, unselected: pull-up `XM5`",
    "lcu_p2": "column shifter, unselected: pull-up `XM6`",
    "pcs": "bit-line pass gate, selected column",
    "pcu": "bit-line pass gate, unselected column",
    "prs": "plate pass gate, selected row",
    "pru": "plate pass gate, unselected row",
    "acc": "selected cell's access device",
    "accn": "same-row neighbour's access device (word line on, bit line floating)",
}


def sd_state(row: dict) -> str:
    """``P`` programmed, ``u`` unprogrammed, ``err`` not converged."""
    if row["status"] != "pass":
        return "err"
    return "P" if (row["vals"].get("ifil_max") or 0.0) > M.V.TRIP_I else "u"


def sd_worst(rows: list[dict], name: str):
    """``(reading, level, corner id)`` of the largest |reading| of one measurement over converged corners."""
    ok = [(abs(r["vals"][name]), r["level"], r["cid"]) for r in rows
          if r["status"] == "pass" and r["vals"].get(name) is not None]
    return max(ok, default=None)


def _at(w) -> str:
    return "n/a" if w is None else f"{sci(w[0])} ({w[1]:+.2f} V, {w[2]})"


def _limit_text(limit, open_rating: bool) -> str:
    if limit is None:
        return "none stated"
    return f"{limit:g} V area designation, rating OPEN" if open_rating else f"{limit:g} V"


def _status_text(x: float, limit, open_rating: bool) -> str:
    if limit is None:
        return "not rated"
    over = x > limit
    if open_rating:
        return "over the designation; rating unknown" if over else "within the designation; rating unknown"
    return "**over**" if over else "within"


def render_sd_bench(a, bench: str, rows: list[dict]) -> None:
    keys = ("vpad_max", "vox_max", "ifil_max", "ipad_max", "ijn_max", "ijn_hold")
    a(f"#### `{bench}` ({sum(r['status'] == 'pass' for r in rows)}/{len(rows)} corners converged)")
    a("")
    a("| Level [V] | corners ok | programmed | max vpad [V] | max vox [V] | max ifil [A] | max ipad [A] | max ijn_max [A] |"
      " ijn_hold [A] | function codes (corners) | rating codes: distinct (corners) |")
    a("|---|---|---|---|---|---|---|---|---|---|---|")
    for lv in sorted({r["level"] for r in rows}, key=abs):
        rs = [r for r in rows if r["level"] == lv]
        ok = [r for r in rs if r["status"] == "pass"]
        cnt: dict[str, int] = {}
        for r in rs:
            for c in r["codes"]:
                cnt[c] = cnt.get(c, 0) + 1
        mx = {k: max((abs(r["vals"][k]) for r in ok if r["vals"].get(k) is not None), default=None) for k in keys}
        rating = sorted(c for c in cnt if c.startswith("rating"))
        a(f"| {lv:+.2f} | {len(ok)}/{len(rs)} | {sum(sd_state(r) == 'P' for r in ok)}/{len(ok)} | "
          + " | ".join(sci(mx[k]) for k in keys) + " | "
          + ("; ".join(f"`{c}` x{n}" for c, n in sorted(cnt.items()) if not c.startswith("rating")) or "none")
          + f" | {len(rating)} ({sum(cnt[c] for c in rating)}) |")
    a("")


def render_sd_states(a, results: dict, lvls: list[float]) -> None:
    """The programmed state of every corner of every transient deck."""
    def cid(p, t, lv) -> str:
        return M.corner_id({"process": p, "temperature_c": float(t), "supply_v": {"vamp": lv}}, "vpp")

    decks = {b: {r["cid"]: r for r in rows} for b, rows in results.items() if not isinstance(rows, str)}
    a("| Corner | Deck | " + " | ".join(f"{lv:+g} V" for lv in lvls) + " |")
    a("|---|---|" + "---|" * len(lvls))
    for p in M.PROCS:
        for t in M.TEMPS:
            for b, by in decks.items():
                cells = [sd_state(by[cid(p, t, lv)]) if cid(p, t, lv) in by else "err" for lv in lvls]
                a(f"| {p} {t:g} C | `{b}` | " + " | ".join(cells) + " |")
    a("")


def render_sd_dc(a, rows, lvls: list[float]) -> None:
    """The DC reverse current of each pad diode alone, per corner, at the read points."""
    points = M.sd_dc_points(lvls)
    for size in ("a1", "a1k"):
        a(f"Reverse current [A] of the `{size}` pad diode alone, `.dc` of the bias source 0 to "
          f"{M.SD_DC_SWEEP[1]:g} V in {M.SD_DC_SWEEP[2]:g} V steps, read at "
          + ", ".join(f"{v:g} V" for v in points) + f" (`bv` = {M.V.DW2PS_BV:g} V):")
        a("")
        a("| Corner | " + " | ".join(f"{v:g} V" for v in points) + " | codes |")
        a("|---|" + "---|" * len(points) + "---|")
        for r in rows:
            a(f"| `{r['cid']}` | " + " | ".join(sci(r["vals"].get(f"i_{size}_{M.V.vtag(v)}")) for v in points)
              + f" | {'; '.join(r['codes']) or 'none'} |")
        a("")


def render_sd_pair(a, base: str, diode: str, results: dict, dc_conducting=None) -> tuple[str, list[str], list[str]]:
    """The paired comparison of one pad diode against the bare circuit -> verdict, reasons, notes."""
    brows, drows = results.get(base, f"not run: {base}"), results.get(diode, f"not run: {diode}")
    if isinstance(brows, str) or isinstance(drows, str):
        missing = diode if isinstance(drows, str) else base
        a(f"#### `{diode}` against `{base}`\n\nNO RESULT for `{missing}`.\n")
        return "incompatible", [f"no result for {missing}"], []
    dio = {r["cid"]: r for r in drows}
    paired = [(b, dio[b["cid"]], M.V.sd_delta(b, dio[b["cid"]])) for b in brows if b["cid"] in dio]
    verdict, reasons, notes = M.V.sd_verdict(paired, dc_conducting)
    a(f"#### `{diode}` against `{base}`")
    a("")
    holds = {n for n, _node in M.SD_HOLDS}
    a("| Level [V] | paired corners | state changed | codes added | late-hold readings: largest relative move |"
      " readings moved > 1 % | largest of them: bare -> with diode | ijn_hold [A] | ijn_max [A] |")
    a("|---|---|---|---|---|---|---|---|---|")
    for lv in sorted({b["level"] for b, _d, _c in paired}, key=abs):
        rs = [x for x in paired if x[0]["level"] == lv]
        moves = [m for _b, d, _c in rs for m in M.V.sd_moves(_b, d)]
        new = sorted({c[len("delta:new:"):] for _b, _d, cs in rs for c in cs if c.startswith("delta:new:")})
        shifts = sorted({name for rel, name, _x, _y in moves if rel > M.V.SD_SHIFT})
        hold_move = max((rel for rel, name, _x, _y in moves if name in holds), default=0.0)
        largest = next(((name, x, y) for rel, name, x, y in moves if rel > M.V.SD_SHIFT), None)
        ijn_hold = max((d["vals"].get("ijn_hold") or 0.0 for _b, d, _c in rs), default=None)
        ijn_max = max((d["vals"].get("ijn_max") or 0.0 for _b, d, _c in rs), default=None)
        a(f"| {lv:+.2f} | {len(rs)} | {sum('delta:program-state' in c for _b, _d, c in rs)} | "
          + ("; ".join(f"`{c}`" for c in new) or "none") + f" | {sci(hold_move)} | "
          + ((", ".join(f"`{s}`" for s in shifts[:6]) + (" ..." if len(shifts) > 6 else "")) if shifts else "none")
          + " | " + (f"`{largest[0]}` {sci(largest[1])} -> {sci(largest[2])}" if largest else "none")
          + f" | {sci(ijn_hold)} | {sci(ijn_max)} |")
    a("")
    a("The late-hold readings are the pad, the switched line, the bit line, the cell node, the word line, "
      "the selector rail and the filament current at `t1 + tr + 0.9 tw`. A reading moved over 1 % is a "
      "maximum over the whole transient, taken on the edge, not the hold.")
    a("")
    for note in notes:
        a(f"- {note}")
    return verdict, reasons, notes


def _stress_spec(cand) -> list[tuple[str, str, dict[str, str], float | None, bool]]:
    """(label, model text, {probe name: pair}, limit, open rating) of every row of the stress table."""
    spec = [(SD_LABEL[tag], f"`{model}`", {f"{tag}_{p}": p for p in M.sd_pairs(tag)}, *M.V.sd_limit(model))
            for tag, (model, _nodes) in M.SD_DEVICES.items()]
    cap = M.V.CAP_RATED_V[cand.n]
    return spec + [("Selected cell capacitor (the intended breakdown)", "`cap_nmos_03v3`", {"vox_max": "oxide"}, None, False),
                   ("Same-row neighbour capacitor (unprogrammed)", "`cap_nmos_03v3`", {"voxn_max": "oxide"}, cap, False),
                   ("Same-column neighbour capacitor (unprogrammed)", "`cap_nmos_03v3`", {"voxc_max": "oxide"}, cap, False)]


def render_sd_stress(a, results: dict, cand, base: str, diodes: list[str]) -> None:
    """The worst terminal pair of every rated device of the bare circuit, the diode decks' reading of the
    same pair, and the cited limit; then the worst pair of each level and the diode itself."""
    rows = results[base]
    spec = _stress_spec(cand)
    label_of = {n: label for label, _m, ns, _lim, _op in spec for n in ns}
    limits = {n: (lim, op) for _l, _m, ns, lim, op in spec for n in ns}
    pairs = {n: p for _l, _m, ns, _lim, _op in spec for n, p in ns.items()}
    a("| Device | Model | Worst pair | Bare circuit: worst [V] (level, corner) | " + " | ".join(f"`{d}`" for d in diodes)
      + " | Cited limit | Status |")
    a("|---|---|---|---|" + "---|" * (len(diodes) + 2))
    for label, model, ns, limit, open_rating in spec:
        x, name = max(((sd_worst(rows, n), n) for n in ns), key=lambda w: (w[0] or (0.0, 0.0, "-"))[0])
        others = ["no result" if isinstance(results[d], str) else _at(sd_worst(results[d], name)) for d in diodes]
        status = "no reading" if x is None else _status_text(x[0], limit, open_rating)
        a(f"| {label} | {model} | `{pairs[name]}` | {_at(x)} | " + " | ".join(others)
          + f" | {_limit_text(limit, open_rating)} | {status} |")
    a("")
    for d in diodes:
        if not isinstance(results[d], str):
            w = sd_worst(results[d], "ddio_max")
            a(f"- Pad diode of `{d}`: worst reverse voltage {_at(w)} against `bv` = {M.V.DW2PS_BV:g} V, a model "
              f"figure with no area scaling and no ESD data behind it: "
              + ("no reading." if w is None else _status_text(w[0], M.V.DW2PS_BV, False) + "."))
    a("")
    a("| Level [V] | Worst rated pair of the level | Worst [V] | Corner | Cited limit | Status |")
    a("|---|---|---|---|---|---|")
    for lv in sorted({r["level"] for r in rows}, key=abs):
        best = None
        for n in limits:
            w = sd_worst([r for r in rows if r["level"] == lv], n)
            if w and (best is None or w[0] > best[0][0]):
                best = (w, n)
        if best is None:
            continue
        (x, _lv, cid), n = best
        lim, op = limits[n]
        a(f"| {lv:+.2f} | `{n}` ({label_of[n]}) | {sci(x)} | {cid} | {_limit_text(lim, op)} | {_status_text(x, lim, op)} |")
    a("")


def render_sd(rid: str, cand, vbd: float, lvls: list[float], results: dict, maps: list[dict], dirty: bool,
              git_sha: str | None = None, sizes: dict | None = None) -> str:
    """The shared-die record: connection map, per-deck results, the diode's DC reverse current, the
    paired verdicts and the stress table."""
    if git_sha is None:
        git_sha = rid.rsplit("-", 1)[-1]
    base, diodes = M.SD_BENCHES[0], list(M.SD_BENCHES[1:])
    dc_rows = results.get(M.SD_DC_BENCH)
    tran = {b: rows for b, rows in results.items() if b != M.SD_DC_BENCH}
    dc_conducting = M.sd_dc_conducting(dc_rows, lvls) if isinstance(dc_rows, list) else None
    out: list[str] = []
    a = out.append
    a(f"# sim/hv-pad-protection record {rid} -- shared-die program path, Candidate {cand.n} (Region {cand.region})")
    a("")
    a("- **Issue**: #797. Does a deep n-well / p-substrate diode (`diode_dw2ps`) on the shared-die `VPP` pad "
      "disturb programming? Evidence for `spec/hv-pad-protection-decision.md`.")
    a(f"- **V_bd (ASSUMED, design/breakdown/breakdown_params.spice)**: {vbd:g} V. Pad levels (signed): "
      + ", ".join(f"{x:+g}" for x in lvls) + f" V = {', '.join(f'{f:g}x' for f in M.FRACTIONS)} V_bd and "
      f"{M.V_PAD_MAX:g} V (16 V + 10 % bench overshoot): the cited study's five.")
    a(f"- **Grid per deck**: {len(M.PROCS)} process ({', '.join(M.PROCS)} with moscap/res/diode sections) x "
      f"{len(M.TEMPS)} temperatures ({', '.join(map(str, M.TEMPS))} C) x {len(lvls)} levels = "
      f"{len(M.PROCS) * len(M.TEMPS) * len(lvls)} corners, `klt sim` on the batch fleet. Non-converged corners stay in the denominator.")
    a("- **Path**: the cited study's bench front end (R_src " + f"{M.R_SRC:g} ohm, C_cable {M.C_CABLE:g} F, off-die R_EXT "
      f"{M.R_EXT:g} ohm, C_pad {M.C_PAD:g} F; placeholders) on the bare `VPP` pad; the pad diode, if any, with its "
      "cathode (deep n-well) on the pad and its anode on the substrate, ahead of the leg; the committed `program_leg` "
      f"(armed, `PROG_EN` = {M.VDD_LOGIC:g} V, before the level arrives); `BLG_I_MON`; the selected column's `pg_n06`; "
      "the bit line; the access device; the capacitor. The plate returns through the selected row's `pg_n06` to "
      f"`PLG_I`, held at 0 V. Selectors under the `ride` drive (`VDDH_I` = `VDD` + pad), `VDD` {M.VDD_LOGIC:g} V.")
    a("- **Stimulus**: the cited study's fast pulse (1 us start, 100 ns C-infinity edge, 2 us hold); the late "
      "hold is read at t1 + tr + 0.9 tw (`ijn_hold`).")
    a("- **Array**: a 2 x 2 of `array_32x32` around the selected site (1,1), each site its committed variant at "
      "the drawn dimensions of the variant's LVS reference; the cited threshold filament (on at V_bd, off below "
      f"0.1 V_bd, {M.R_FIL:g} ohm) across the selected capacitor; the other three cells have no breakdown element.")
    for size, (area, pj, note) in (sizes or {}).items():
        a(f"- **Pad diode `{size}`**: area {area * 1e12:g} um^2, perimeter {pj * 1e6:g} um -- {note}.")
    a(f"- **Git**: `{git_sha}`" + (" (working tree dirty at run time)" if dirty else ""))
    a("- **Pass/fail rules**: `sim/hv-pad-protection/verdicts.py` (`check_sd_corner`, `sd_delta`, `sd_verdict`). "
      "`rating:` = a device past its cited limit; `function:` = the cell did not see the intended voltage or its "
      "programmed state is wrong (programs iff level >= V_bd).")
    a("")
    a("## Connection map (populated variants of #779)")
    a("")
    a("Read at run time from each variant's LVS reference CDL under `layout/run3_standalone/variants/`; pad "
      "slots as in `layout/run3_standalone/README.md`.")
    a("")
    a("| Variant (CDL sha256) | Candidate | Cells | Bit-line bus (array pin) -> top net -> pad | Terminals on the "
      "bit-line bus | Plate bus -> pad | Word-line rail -> pad | Column / plate pass gate, shifter, word line from | "
      "Reaches the `VPP` program leg |")
    a("|---|---|---|---|---|---|---|---|---|")
    for cm in maps:
        for r in cm["regions"]:
            a(f"| `{cm['variant']}` ({cm['sha256'][:12]}) | {r['candidate']} | {r['cells']} | "
              + "; ".join(f"`{b}` -> `{t}` -> pad {p or 'n/a'}" for b, t, p in zip(r["blg"], r["blg_top"], r["blg_pad"]))
              + " | " + "; ".join(f"`{b}`: " + ", ".join(f"`{x}`" for x in r["ties"][b]) for b in r["blg_top"]) + " | "
              + ", ".join(f"`{b}` -> pad {p or 'n/a'}" for b, p in zip(r["plg"], r["plg_pad"])) + " | "
              + ", ".join(f"`{b}` -> pad {p or 'n/a'}" for b, p in zip(r["vddh"], r["vddh_pad"])) + " | "
              + f"`{'/'.join(r['col_gate'])}` / `{'/'.join(r['row_gate'])}`, `{'/'.join(r['shifter'])}`, `{r['wl_pin'][0]}` | "
              + ("**yes**: it is the leg's `BL` output" if r["from_vpp"] else "**no**: a bench-driven pad net") + " |")
    if maps:
        cm0 = maps[0]
        vpp = cm0["vpp"]
        a("")
        a(f"`VPP` is pad {vpp['pad']} (a `{vpp['pad_cell']}` cell in the placed variants; bare in these decks, as the "
          "issue poses it, so what that pad cell does to a program level is the per-plate `astd_f` result, not this "
          "record's) on " + ", ".join(f"`{t}`" for t in vpp["ties"]) + " in every variant. The leg's bit-line output "
          f"`{cm0['leg']['bl']}` is on " + ", ".join(f"`{t}`" for t in cm0["leg"]["ties"]) + ".")
        a("")
    a("A candidate whose bit-line bus is not the leg's output has no connection to the `VPP` program leg: its "
      "program voltage arrives on its own bit-line bus (or its plate bus) from the bench. Both are bench-driven "
      "pad nets, so a diode on `VPP` has no galvanic path to such a candidate: its programming is unaffected by "
      "construction, and only the candidate the leg reaches is simulated.")
    a("")
    for bench in M.SD_BENCHES:
        rows = tran.get(bench, f"not run: {bench}")
        if isinstance(rows, str):
            a(f"#### `{bench}`\n\nNO RESULT: {rows}\n")
        else:
            render_sd_bench(a, bench, rows)
    a("## Programmed state of every corner")
    a("")
    render_sd_states(a, tran, lvls)
    a("## The pad diode's own DC reverse current")
    a("")
    if isinstance(dc_rows, list):
        render_sd_dc(a, dc_rows, lvls)
        a("In the model a reverse-biased `diode_dw2ps` passes `gmin` x V (pA) at every size up to `bv`: its DC "
          "current does not scale with area below the knee. The transient `ijn_hold` of a large diode is therefore "
          "not DC leakage; it is the junction's own charging tail (its capacitance settling through `gmin`, on a "
          "time constant that grows with area) plus whatever the pad still moves. The verdict reads the two "
          "against each other.")
        a("")
    else:
        a(f"NO RESULT for `{M.SD_DC_BENCH}`.")
        a("")
    a("## Paired against the bare circuit")
    a("")
    verdicts = [(d, *render_sd_pair(a, base, d, tran, dc_conducting)) for d in diodes]
    a("## Worst terminal-pair stress of every rated device")
    a("")
    if not isinstance(tran.get(base), str):
        render_sd_stress(a, tran, cand, base, diodes)
    a("## Verdict")
    a("")
    if not isinstance(tran.get(base), str):
        bare = {r["cid"]: r for r in tran[base]}
        levels = sorted({r["level"] for r in tran[base] for r in [r] if any(c.startswith("rating") for c in r["codes"])})
        added = any(c not in bare[r["cid"]]["codes"] and c not in M.V.SD_DIODE_CODES
                    for d in diodes if isinstance(tran.get(d), list) for r in tran[d]
                    if r["cid"] in bare and r["status"] == bare[r["cid"]]["status"] == "pass" for c in r["codes"])
        a("The bare circuit's own rating codes are the baseline: "
          + (f"{len(levels)} of {len(lvls)} levels carry them ({', '.join(f'{lv:+g} V' for lv in levels)}). "
             if levels else "none at any level. ")
          + ("Every rating and function code of a diode deck is in the bare deck's same corner, so none of them is "
             "the diode's doing. " if not added else "The codes the diode decks add are listed above. ")
          + "The stress table reads each device's worst reading, level and corner in all three decks.")
        a("")
    overall = "compatible" if verdicts and all(v == "compatible" for _d, v, _r, _n in verdicts) else "incompatible"
    for d, v, reasons, notes in verdicts:
        a(f"- `{d}` against `{base}`: **{v}**"
          + (f" -- {'; '.join(reasons)}" if reasons
             else " (every paired corner keeps its programmed state and adds no rating or function code)"))
        for note in notes:
            a(f"  - {note}")
    a("")
    a(f"**{overall}**" + ("" if overall == "compatible" else " -- see the reasons above"))
    a("")
    return "\n".join(out) + "\n"
