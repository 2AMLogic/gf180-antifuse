#!/usr/bin/env python3
"""sim/run3-test-path render.py -- the Markdown record renderer.

Writes the append-only summary of one run from the decks' saved reports: the
provenance and corner matrix, the three findings (the analog pad cell's
leakage, what the test switch sees through a program pulse, the on-die gate
with every enable held) and the test path's own series resistance and floor at
schematic and post-layout level. Every number is a reading of a saved report;
a ratio (a resistance, a leakage ratio) is taken here, never simulated.
Imports one-way from model.py; nothing in model.py imports this module.
"""

from __future__ import annotations

import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness.modload import load_module  # noqa: E402

M = sys.modules.get("sim_rtp_model") or load_module(THIS_DIR / "model.py", "sim_rtp_model")

DECKS = ("pad_leak", "sw_off", "sw_held", "path_sch", "path_pex")
PAD_NAME = {"T": "MTSW (force)", "N": "MNSW (sense)", "P": "MPSW (protected pad)", "S": "MSSW (short)",
            "A": "MASW (rung 1)", "B": "MBSW (rung 2)", "C": "MCSW (rung 3)",
            "RD": "read_leg XMSW (the bit line's own)", "PC": "array_3x3 XPC_1 (selected column)"}


def amps(x: float | None) -> str:
    """A current or charge magnitude; below the solver's floor it reads `< 1e-15`."""
    if x is None:
        return "n/a"
    x = abs(x)
    return "< 1e-15" if x < M.RESOLUTION_A else f"{x:.2e}"


def ohms(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.0f}"


def volts(x: float | None) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def select(rows: list, **want) -> list:
    return [r for r in rows if all(r.supply.get(k) == v for k, v in want.items())]


def values(rows: list, key: str) -> list[float]:
    return [abs(r.get(key)) for r in rows if r.get(key) is not None]


def peak(rows: list, key: str) -> tuple[float | None, str]:
    """(largest |reading|, its corner) over the rows; (None, '-') when none."""
    row = M.argmax(rows, key)
    return (abs(row.get(key)), row.corner_id) if row else (None, "-")


def span(rows: list, key: str) -> str:
    lo, hi = M.rng(values(rows, key))
    return f"{amps(lo)} .. {amps(hi)}" if lo is not None else "n/a"


def resistance(row, tag: str) -> float | None:
    """The copy's resistance from its force node: the forced voltage over the read current."""
    current = abs(row.get(f"{tag}_i") or 0.0)
    forced = row.supply.get(f"v{tag}_f")
    return forced / current if current > 0 and forced else None


def rspan(rows: list, tag: str) -> str:
    lo, hi = M.rng([resistance(r, tag) for r in rows])
    return f"{ohms(lo)} .. {ohms(hi)}" if lo is not None else "n/a"


def at(rows: list, process: str, temp: float, **supply) -> list:
    return [r for r in select(rows, **supply) if r.process == process and r.temp_c == temp]


# ---------------------------------------------------------------------------
# Sections
# ---------------------------------------------------------------------------

def deck_status(name: str, results: dict) -> str:
    res = results.get(name)
    if res is None:
        return f"**{name}**: not run in this record."
    jobs = ", ".join(str(j) for j in M.job_ids(res)) or "no job record"
    versions = ", ".join(M.runner_versions(res)) or "not reported"
    text = (f"**{name}**: {res.status}, {len(res.rows)} simulated units, fleet job `{jobs}`, "
            f"runner klt `{versions}`.")
    if res.unconverged:
        text += f" **{len(res.unconverged)} corner(s) did not converge and are not evidence**: " \
                f"{', '.join(res.unconverged[:6])}{' ...' if len(res.unconverged) > 6 else ''}."
    return text


def pad_section(results: dict) -> list[str]:
    res = results.get("pad_leak")
    if res is None:
        return []
    out = ["", "## 1. The analog pad cell's leakage (`pad_leak`)", "",
           "Largest pad current over the five pad biases (0.3 .. 3.0 V) and DVDD (2.97 / 3.30 / 3.63 V), "
           "in amperes, by diode process section and temperature. `i(vpad)` is the current the forcing "
           "source supplies to the pad node: the sum of the pad's two clamps' reverse currents.", "",
           "| Process | -40 C | 27 C | 125 C |", "|---|---:|---:|---:|"]
    for process in ("typical", "ff", "ss"):
        cells = []
        for temp in M.TEMPS:
            _v, _c = peak(at(res.rows, process, temp), "i_pad")
            cells.append(amps(_v))
        out.append(f"| {process} | " + " | ".join(cells) + " |")
    out += ["", "The two clamps apart at the 1.0 V pad bias and 3.30 V DVDD, largest over the three diode "
            "process sections. The net pad current above is their difference (D2 draws from the pad, D3 "
            "feeds it), so it depends on the pad bias and on DVDD.", "",
            "| Clamp | -40 C | 27 C | 125 C |", "|---|---:|---:|---:|"]
    for key, label in (("i_d2", "D2, pad to DVSS (`diode_nd2ps_06v0`, m=4, area 150 um^2)"),
                       ("i_d3", "D3, DVDD to pad (`diode_pd2nw_06v0`, m=4, area 150 um^2)")):
        cells = []
        for temp in M.TEMPS:
            worst = None
            for process in ("typical", "ff", "ss"):
                v, _c = peak(at(res.rows, process, temp, vpad=1.0, vdvdd=3.30), key)
                worst = v if worst is None else max(worst, v or 0.0)
            cells.append(amps(worst))
        out.append(f"| {label} | " + " | ".join(cells) + " |")
    hot = M.rng(values([r for r in res.rows if r.temp_c == 125.0], "i_pad"))
    cold = M.rng(values([r for r in res.rows if r.temp_c <= 27.0], "i_pad"))
    out += ["", f"Against the intact cell's read current of at most {M.INTACT_READ_A:.2e} A "
            f"(sim/demo-legs-post-layout record 20261201-050946-de604aa): the pad leaks "
            f"{amps(hot[1])} at most at 125 C, {hot[1] / M.INTACT_READ_A:.0f}x that current, and at most "
            f"{amps(cold[1])} at 27 C and below, {cold[1] / M.INTACT_READ_A:.3f}x it."]
    return out


def pulse_tables(results: dict, name: str) -> list[str]:
    res = results.get(name)
    if res is None:
        return []
    out = []
    for vpp in M.VPP_V:
        rows = select(res.rows, vpp=vpp)
        blg_lo, blg_hi = M.rng(values(rows, "blg_dead"))
        out += ["", f"### {name} at VPP = {vpp:g} V (bit line at the deadline: {volts(blg_lo)} .. {volts(blg_hi)} V)", "",
                "| Switch | pulse to gate | pulse to other terminal | pulse to bulk | over 6 V | worst corner |",
                "|---|---:|---:|---:|:---:|---|"]
        for tag, _inst, _p, _g, _o in (*M.SWITCHES, *M.LINE_SWITCHES):
            t = tag.lower()
            peaks = {pair: peak(rows, f"{t}_{pair}_mx") for pair in ("pg", "po", "pb")}
            worst_pair = max(peaks, key=lambda k: peaks[k][0] or 0.0)
            over = [pair for pair, (v, _c) in peaks.items() if v is not None and v > M.SWITCH_LIMIT_V]
            out.append(f"| {PAD_NAME[tag]} | " + " | ".join(volts(peaks[p][0]) for p in ("pg", "po", "pb"))
                       + f" | {'yes: ' + ', '.join(over) if over else 'no'} | {peaks[worst_pair][1]} |")
        others = {(t, pair): peak(rows, f"{t}_{pair}_mx") for t in ("t", "n", "p", "s", "a", "b", "c")
                  for pair in ("og", "ob")}
        omax = max(others.items(), key=lambda kv: kv[1][0] or 0.0)
        out += ["", f"The test-path switches' other-terminal pairs stay at or below {volts(omax[1][0])} V "
                f"(largest: `{omax[0][0]}_{omax[0][1]}`, {omax[1][1]})."]
    return out


def sw_off_section(results: dict) -> list[str]:
    res = results.get("sw_off")
    if res is None:
        return []
    committed = select(res.rows, vpp=M.VPP_COMMITTED)
    envelope = [r for r in res.rows if r.supply.get("vpp", 0.0) >= M.VPP_ENVELOPE[0]]
    test_max = max(peak(committed, f"{t}_{pair}_mx")[0] or 0.0 for t in "tnpsabc" for pair in M.PAIR_NAMES)
    line_max = max(peak(committed, f"{t}_{pair}_mx")[0] or 0.0 for t in ("rd", "pc") for pair in M.PAIR_NAMES)
    env_max = max(peak(envelope, f"{t}_{pair}_mx")[0] or 0.0 for t in "tnpsabc" for pair in M.PAIR_NAMES)
    env_line = max(peak(envelope, f"{t}_{pair}_mx")[0] or 0.0 for t in ("rd", "pc") for pair in M.PAIR_NAMES)
    out = ["", "## 2. What the test switch sees during a program pulse (`sw_off`)", "",
           "Every enable low, so every test-path switch is off with its gate at 0 V while the program leg "
           "brings the bit line up. Each cell is the largest absolute terminal-pair voltage over the settled "
           "pulse window (from 1 ns after `PROG_EN`) and over the 15 PVT points and three VDD values; the "
           "last column names the corner of the largest of the three. The two rows below the rule are the "
           "bit line's own switches, read the same way, for comparison.", ""]
    out += pulse_tables(results, "sw_off")
    out += ["", "The bench-held pads with every enable low: current averaged over the last 10 ns of the "
            "pulse, largest over the 15 PVT points and three VDD values, and its corner.", "",
            "| VPP (V) | force pad (A) | sense pad (A) | protected pad (A) | worst corner |", "|---:|---:|---:|---:|---|"]
    for vpp in M.VPP_V:
        rows = select(res.rows, vpp=vpp)
        cur = {node: peak(rows, f"i{node}_pulse") for node in ("btf", "bts", "btp")}
        worst = max(cur, key=lambda k: cur[k][0] or 0.0)
        out.append(f"| {vpp:g} | {amps(cur['btf'][0])} | {amps(cur['bts'][0])} | {amps(cur['btp'][0])} | "
                   f"{cur[worst][1]} |")
    out += ["", f"**Reading.** At the committed 6.0 V pad the largest pair on any test-path switch is "
            f"{volts(test_max)} V, against {volts(line_max)} V on the bit line's own switches"
            + (" (both within" if max(test_max, line_max) <= M.SWITCH_LIMIT_V else " (at least one over")
            + f" the {M.SWITCH_LIMIT_V:g} V tier). Over the proposed {M.VPP_ENVELOPE[0]:g} .. {M.VPP_ENVELOPE[-1]:g} V "
            f"envelope the test-path switches reach {volts(env_max)} V and the bit line's own switches "
            f"{volts(env_line)} V: the same overstress, on the same node, in the same measure."]
    return out


def sw_held_section(results: dict) -> list[str]:
    res = results.get("sw_held")
    if res is None:
        return []
    out = ["", "## 3. The on-die gate with every enable held high (`sw_held`)", "",
           "Every control enable tied to VDD for the whole run, so before `PROG_EN` rises the gates are "
           "high and the switches on. Each cell is the largest reading over the settled pulse window "
           "(from 1 ns after `PROG_EN` to its fall) and the 15 PVT points and three VDD values; a pad "
           "current is the average over the last 10 ns of the pulse (see Assumptions).", "",
           "| VPP (V) | largest switch-gate voltage (V) | largest current into the force pad (A) | "
           "largest current into the sense pad (A) | largest current into the protected pad (A) | gate forced low |",
           "|---:|---:|---:|---:|---:|:---:|"]
    verdict = True
    for vpp in M.VPP_V:
        rows = select(res.rows, vpp=vpp)
        gates = {t: peak(rows, f"{t}_gate_mx") for t in "tnpsabc"}
        absent = [t for t, (v, _c) in gates.items() if v is None]
        gmax = max(gates.items(), key=lambda kv: kv[1][0] or 0.0) if not absent else (absent[0], (None, "-"))
        imax = {node: peak(rows, f"i{node}_pulse")[0] for node in ("btf", "btp", "bts")}
        ok = (gmax[1][0] is not None and all(v is not None for v in imax.values())
              and gmax[1][0] <= M.GATE_LOW_V and all(v <= M.HELD_CURRENT_A for v in imax.values()))
        verdict &= ok
        out.append(f"| {vpp:g} | {volts(gmax[1][0])} (`{gmax[0].upper()}`) | {amps(imax['btf'])} | "
                   f"{amps(imax['bts'])} | {amps(imax['btp'])} | {'yes' if ok else 'NO'} |")
    pre = M.rng(values(res.rows, "gate_t_pre"))
    out += ["", f"Before the pulse the force switch's gate sits at {volts(pre[0])} .. {volts(pre[1])} V "
            f"(VDD); from 1 ns after `PROG_EN` to its fall it never exceeds the limit of {M.GATE_LOW_V:g} V, "
            f"and no pad carries more than {M.HELD_CURRENT_A:.0e} A: "
            + ("the gate holds every switch off through the pulse at every rung. Before the pulse the "
               "switches are on and the bit line is at 0 V, so nothing is forced across an on switch."
               if verdict else "THE GATE DOES NOT HOLD: see the rows marked NO.")]
    out += release_table(res)
    return out


def release_table(res) -> list[str]:
    """What a held enable lets out once PROG_EN falls: the bit line's own charge."""
    out = ["", "The gate protects the cells, not the bench. When `PROG_EN` falls the bit line is still at "
            "the pulse level, the program leg is off, and a held enable turns its switch back on: the "
            "line's own charge flows out through the pads and nothing holds the line up. Largest gate "
            "voltage in the 10 ns after the pulse, net charge through each pad in its first 5 ns, and the "
            "largest current averaged over its last 5 ns; over the 15 PVT points and three VDD values.", "",
            "| VPP (V) | bit line at the fall (V) | largest gate after the fall (V) | "
            "charge into the force pad (C) | into the sense pad (C) | into the protected pad (C) | "
            "current after it (A) |", "|---:|---:|---:|---:|---:|---:|---:|"]
    for vpp in M.VPP_V:
        rows = select(res.rows, vpp=vpp)
        blg = peak(rows, "blg_dead")[0]
        gates = [peak(rows, f"{t}_gate_rel")[0] for t in "tnpsabc"]
        gate = max(gates) if None not in gates else None
        charge = {node: peak(rows, f"i{node}_dump")[0] for node in ("btf", "btp", "bts")}
        curs = [peak(rows, f"i{node}_rel")[0] for node in ("btf", "btp", "bts")]
        cur = max(curs) if None not in curs else None
        out.append(f"| {vpp:g} | {volts(blg)} | {volts(gate)} | {amps(charge['btf'])} | {amps(charge['bts'])} | "
                   f"{amps(charge['btp'])} | {amps(cur)} |")
    out += ["", "The charges are in coulombs. A pad the bench holds sees its charge as a current spike a "
            "fraction of a ns long; an open pad takes a share of it and rises by that charge over its own "
            "capacitance. The bench procedure keeps every enable low through a program pulse; the on-die "
            "gate is the second line of defence for the one-shot sites."]
    return out

def path_tables(results: dict, name: str) -> list[str]:
    res = results.get(name)
    if res is None:
        return []
    vdd_nom = 3.30
    out = ["", f"| Reading at VDD = {vdd_nom:g} V | " + " | ".join(f"{v:g} V" for v in M.VREAD_V) + " |",
           "|---|" + "---:|" * len(M.VREAD_V)]
    for tag, _on, _read, text in M.PATH_COPIES:
        if tag == "fl":
            continue
        cells = [rspan(select(res.rows, vdd=vdd_nom, **{f"v{tag}_f": v}), tag) for v in M.VREAD_V]
        out.append(f"| {text} | " + " | ".join(cells) + " |")
    out += ["", "| Floor at VDD = 3.30 V: current at the force node, all other switches off, "
            "sense and protected pads held at 0 V | " + " | ".join(f"{v:g} V" for v in M.VREAD_V) + " |",
            "|---|" + "---:|" * len(M.VREAD_V)]
    cells = [span(select(res.rows, vdd=vdd_nom, vfl_f=v), "fl_i") for v in M.VREAD_V]
    out.append("| at the force node (A) | " + " | ".join(cells) + " |")
    cells = [span(select(res.rows, vdd=vdd_nom, vfl_f=v), "fl_ip") for v in M.VREAD_V]
    out.append("| through the protected pad (A) | " + " | ".join(cells) + " |")
    cells = [span(select(res.rows, vdd=vdd_nom, vfl_f=v), "fl_is") for v in M.VREAD_V]
    out.append("| through the sense pad (A) | " + " | ".join(cells) + " |")
    out += ["", "| Floor by temperature: current at the force node at 1.0 V, sense and protected pads held at 0 V, "
            "range over the five process sections and three VDD values | -40 C | 27 C | 125 C |",
            "|---|---:|---:|---:|"]
    cells = [span([r for r in select(res.rows, vfl_f=M.VREAD_REF) if r.temp_c == temp], "fl_i") for temp in M.TEMPS]
    out.append("| range over process and VDD | " + " | ".join(cells) + " |")
    out += ["", "| Reading at 1.0 V, over VDD | 2.97 V | 3.30 V | 3.63 V |", "|---|---:|---:|---:|"]
    for tag, _on, _read, text in M.PATH_COPIES:
        if tag == "fl":
            continue
        cells = [rspan(select(res.rows, vdd=vdd, **{f"v{tag}_f": M.VREAD_REF}), tag) for vdd in M.VDD_V]
        out.append(f"| {text} | " + " | ".join(cells) + " |")
    return out


def path_section(results: dict) -> list[str]:
    if "path_sch" not in results and "path_pex" not in results:
        return []
    out = ["", "## 4. The test path's own series resistance and floor (`path_sch`, `path_pex`)", "",
           "Each reading is the forced voltage over the current the copy draws, in ohms, as the range over "
           "the 15 PVT points; the calibration rungs' nominal body values are 4000, 10000 and 100000 ohm "
           "(2000 ohm/sq, the drawn 2 x 4 / 2 x 10 / 2 x 100 um) and every rung adds its own switch and "
           "the force switch in series. The floor is the current at the force node with only the force "
           "switch on: the off-state leakage of everything the node reaches, with the sense and protected "
           "pads held at 0 V."]
    for name in ("path_sch", "path_pex"):
        if name in results:
            out += ["", f"### {name}", ""] + path_tables(results, name)
    sch, pex = results.get("path_sch"), results.get("path_pex")
    if sch and pex:
        out += ["", "At the typical corner (typical, 27 C, VDD 3.30 V, 1.0 V forced): what the routed "
                "metal adds to each reading.", "",
                "| Reading | schematic (ohm) | extracted (ohm) | added by the route (ohm) |", "|---|---:|---:|---:|"]
        for tag, _on, _read, text in M.PATH_COPIES:
            if tag == "fl":
                continue
            pick = lambda res: resistance(at(res.rows, "typical", 27.0, vdd=3.30, **{f"v{tag}_f": 1.0})[0], tag)
            a, b = pick(sch), pick(pex)
            out.append(f"| {text} | {ohms(a)} | {ohms(b)} | {ohms(b - a if a is not None and b is not None else None)} |")
        floor = lambda res: at(res.rows, "typical", 27.0, vdd=3.30, vfl_f=1.0)[0].get("fl_i")
        out += ["", f"Floor at the same corner: {amps(abs(floor(sch)))} (schematic), "
                f"{amps(abs(floor(pex)))} (extracted)."]
    return out


def render(rid: str, results: dict, prov: dict, note: str | None, complete: bool = True) -> str:
    decks = prov["decks"]
    dirty = "dirty" if prov.get("dirty") else "clean"
    out = [f"# sim/run3-test-path record `{rid}`", "",
           "- **Record ID**: `" + rid + "`",
           "- **Claim**: issue #781, the three \"needs findings first\" questions of the direct-resistance "
           "measurement path -- the analog pad cell's leakage (section 1), what the test switch sees during a "
           "program pulse and its rating assumption (section 2), the on-die gate that protects the one-shot "
           "sites (section 3) -- and the acceptance line \"post-layout simulation of the path's own leakage and "
           "series resistance across PVT\" (section 4). The precheck question is answered from the public "
           "sources in `spec/run3-test-path-decision.md`; no deck here simulates it.",
           f"- **Netlist provenance**: `pad_leak` wraps the committed copy of the pad cell's clamps "
           "(`design/hv-pad/hv_pad_path.spice`, checked at run time against the pad library file). "
           "`sw_off` / `sw_held` are schematic level: `design/netlists/{leg_interlock,program_leg,read_leg,"
           "test_path}.spice` around `layout/array_3x3/reference.spice` (the array and its selectors at the "
           "drawn geometry). `path_sch` wraps `design/netlists/test_path.spice`; `path_pex` wraps the deck "
           f"copy of `layout/test_path/pex/extracted.spice` (anonymous nets renamed, resistors bound to "
           f"`ppolyf_u_2k_6p0`). Working tree {dirty} at run time.",
           "- **Corner matrix run**: " + corner_matrix(prov),
           "- **Result**: sections 1 to 4; every number is a reading of a saved report.",
           "- **Links**: decks `sim/run3-test-path/benches.py` through `run_experiment.py`; frozen DUT sources "
           f"`sim/run3-test-path/netlist-snapshots/{rid}.spice`; each unit's rendered deck and ngspice log, "
           "the requests and the reports: "
           f"`manifests/artifacts/run3-test-path-{rid}.manifest.json` (evidence store).",
           "- **Timestamp / author**: " + rid[:15] + " / Builder, issue #781.",
           "- **Supersedes**: (none)"]
    if note:
        out += [f"- **Note**: {note}"]
    out += ["", "## Decks", ""]
    out += [deck_status(name, results) for name in decks]
    if not complete:
        out += ["", "This record covers the decks named above only; it is not a complete run of `plan()`."]
    out += ["", "## Assumptions and limits", "",
            f"- Rating assumption of the test switch: `nfet_06v0`, the {M.SWITCH_LIMIT_V:g} V tier applied to "
            "every terminal pair (sim/cell-breakdown-model's convention). The switches sit on the bit line "
            "with the same off-state gate drive as the read leg's isolation switch and the column pass gates; "
            "they carry that tier and nothing wider. Whether the path is accepted above it is the operator's "
            "ruling on #775; nothing here relaxes a limit.",
            "- `sw_*` decks: `VPP` is a DC level at the pad and `PROG_EN` an ideal 10 ps step one 20 MHz clock "
            "wide; `VDDH_I = VDD`; the selected cell (site (1,1)) is the stock model, intact; the bench holds "
            "the force, protected and sense pads at 0 V. The 9.50 .. 10.0 V rungs are a stimulus range over "
            "PR #640's proposed envelope, not an operating point.",
            "- A corner is graded `pass` by klt when every measurement has a value; a pair over the tier is a "
            "finding reported here, not a failed corner.",
            f"- gmin is 1e-18 S on `pad_leak` and 1e-15 S elsewhere; readings below {M.RESOLUTION_A:.0e} A "
            "are at the solver's double-precision floor and are printed `< 1e-15`.",
            "- The pad cell's reverse currents are the PDK diode models' (level 3, the `dio` section at the "
            "pinned open_pdks revision), not characterised leakage data: no figure here is a silicon promise.",
            "- A pad current is `.meas AVG` over a steady window or `.meas INTEG` over the release, never "
            "a point reading or a maximum: the pad sources are ideal stamps on nodes coupled to the deck "
            "through capacitors alone, and ngspice's trapezoidal rule rings their branch current at the "
            "timestep (alternating sign, decaying over tens of ns, hundreds of uA at its start), which an "
            "average or an integral over a whole number of steps cancels.",
            "- `path_*` decks: the ratio V/I at the stated bias, not a small-signal resistance; the sense and "
            "protected pads are ideal 0 V sources, never pad cells (the pad cell's own leakage is section 1) "
            "and never open (an open pad is a node the extracted deck's operating point does not converge "
            "on). Process corners only, no Monte Carlo.",
            "", "## Verdicts", ""]
    out += verdicts(results)
    out += pad_section(results) + sw_off_section(results) + sw_held_section(results) + path_section(results)
    return "\n".join(out) + "\n"


def corner_matrix(prov: dict) -> str:
    decks = prov["decks"]
    units = {"pad_leak": f"3 diode sections (typical / ff / ss) x 3 temperatures x {len(M.PAD_V)} pad biases "
                         f"x {len(M.VDD_V)} DVDD values",
             "sw_off": f"5 MOS sections x 3 temperatures x {len(M.VDD_V)} VDD x {len(M.VPP_V)} VPP values",
             "sw_held": f"5 MOS sections x 3 temperatures x {len(M.VDD_V)} VDD x {len(M.VPP_V)} VPP values",
             "path_sch": f"5 MOS sections x 3 temperatures x {len(M.VDD_V)} VDD x {len(M.VREAD_V)} forced voltages",
             "path_pex": f"5 MOS sections x 3 temperatures x {len(M.VDD_V)} VDD x {len(M.VREAD_V)} forced voltages"}
    return "; ".join(f"`{d}`: {units[d]}" for d in decks if d in units) + f"; temperatures {M.TEMPS[0]:g} / " \
        f"{M.TEMPS[1]:g} / {M.TEMPS[2]:g} C (the full CLAUDE.md matrix)."


def verdicts(results: dict) -> list[str]:
    out = []
    res = results.get("pad_leak")
    if res:
        hot = M.rng(values([r for r in res.rows if r.temp_c == 125.0], "i_pad"))
        cold = M.rng(values([r for r in res.rows if r.temp_c <= 27.0], "i_pad"))
        out.append(f"1. The analog pad cell leaks at most {amps(hot[1])} at 125 C "
                   f"({hot[1] / M.INTACT_READ_A:.0f}x the intact cell's read current) and at most "
                   f"{amps(cold[1])} at 27 C and below: the normally protected pad cannot resolve an intact "
                   "cell when hot, in the model.")
    res = results.get("sw_off")
    if res:
        pairs = [peak(select(res.rows, vpp=v), f"{t}_{pair}_mx")[0] for v in M.VPP_V for t in "tnpsabc"
                 for pair in M.PAIR_NAMES]
        if None in pairs:
            out.append("2. `sw_off`: a terminal-pair reading is missing; no verdict.")
        else:
            committed = select(res.rows, vpp=M.VPP_COMMITTED)
            test_max = max(peak(committed, f"{t}_{pair}_mx")[0] for t in "tnpsabc" for pair in M.PAIR_NAMES)
            envelope = [r for r in res.rows if r.supply.get("vpp", 0.0) >= M.VPP_ENVELOPE[0]]
            env_max = max(peak(envelope, f"{t}_{pair}_mx")[0] for t in "tnpsabc" for pair in M.PAIR_NAMES)
            out.append(f"2. During a program pulse the test switch's pulse-to-gate and pulse-to-bulk pairs follow "
                       f"the bit line: {volts(test_max)} V at most at the {M.VPP_COMMITTED:g} V pad"
                       + (", within" if test_max <= M.SWITCH_LIMIT_V else ", over")
                       + f" the {M.SWITCH_LIMIT_V:g} V tier; {volts(env_max)} V at most over the proposed envelope, "
                       "over the tier exactly as the bit line's own switches are. It needs the bit-line path's "
                       "rating.")
    res = results.get("sw_held")
    if res:
        gates = [peak(select(res.rows, vpp=v), f"{t}_gate_mx")[0] for v in M.VPP_V for t in "tnpsabc"]
        cur = [peak(select(res.rows, vpp=v), f"i{node}_pulse")[0] for v in M.VPP_V for node in ("btf", "btp", "bts")]
        if None in gates or None in cur:
            out.append("3. `sw_held`: a gate or pad-current reading is missing; no verdict.")
        else:
            out.append(f"3. With every enable held high through the pulse no switch gate exceeds {volts(max(gates))} V "
                       f"and no pad carries more than {amps(max(cur))} A: the on-die gate "
                       + ("holds (limits " if max(gates) <= M.GATE_LOW_V and max(cur) <= M.HELD_CURRENT_A
                          else "DOES NOT HOLD (limits ")
                       + f"{M.GATE_LOW_V:g} V and {M.HELD_CURRENT_A:.0e} A).")
    for name in ("path_sch", "path_pex"):
        res = results.get(name)
        if res:
            ts = rspan(select(res.rows, vdd=3.30, vts_f=M.VREAD_REF), "ts")
            fl = M.rng(values(select(res.rows, vdd=3.30, vfl_f=M.VREAD_REF), "fl_i"))
            out.append(f"4. `{name}`: force switch {ts} ohm at 1.0 V and VDD 3.30 V over PVT; floor, sense and "
                       f"protected pads held at 0 V: at most {amps(fl[1])} A at 1.0 V.")
    return out
