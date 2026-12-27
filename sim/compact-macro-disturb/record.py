"""Reduce one #927 campaign into an append-only Markdown record."""

import argparse
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import corners, deck_runner, evidence_store, klt, pdk, report
from harness.modload import load_module

bench = load_module(HERE / "run_experiment.py", "compact_disturb_driver")
bias = bench.bench
#: The driver writes this after a report is completely saved.
REPORT_DIGEST = "report.json.sha256"
#: The issue that asked for the records being reduced.
ISSUE = 984
LN2 = math.log(2)
# Pulses that reach one cell of each class in a bit-by-bit session, and the
# seconds each pulse lasts: the first pulse and the whole retry ladder
# (spec/compact-macro-decision.md, section 2.5; the ladder is 1 + 10 + 100 s).
FIRST_PULSE_S = 1.0
LADDER_S = 111.0
ORG = {
    176: {"name": "64 × 176", "peers": 21, "columns": 176, "words": 512, "cells": 11264},
    128: {"name": "64 × 128", "peers": 127, "columns": 128, "words": 64, "cells": 8192},
}
LABEL = {
    "peer": "Same word (plate line and word line)",
    "col": "Same column (addressed bit line)",
    "other": "Other rows on inhibited columns",
    "far": "Other column groups (all lines low)",
}


def params():
    """``breakdown_params.spice`` as ``{name: (value, provenance)}``."""
    out = {}
    for line in bench.PARAMS.read_text().splitlines():
        m = re.match(r"^\* @param (\w+) unit=\S+ provenance=(\w+) -- (.*)$", line)
        if m:
            out[m[1]] = m[2]
    for line in bench.PARAMS.read_text().splitlines():
        m = re.match(r"^\.param (\w+) = (\S+)$", line)
        if m:
            out[m[1] + "=value"] = float(m[2])
    return out


def p_disturb(damage, beta):
    """Weibull probability that a cell has broken down at accumulated damage.

    An instance with quantile ``tq`` breaks down when the damage reaches
    ``tq``; ``tq`` is Weibull with shape ``beta`` and median 1, so
    ``P = 1 - 2**(-D**beta)``; 0.5 at D = 1 (``design/breakdown``).
    """
    if damage <= 0:
        return 0.0
    return -math.expm1(-LN2 * damage**beta)


def read_provenance(root):
    provenance = json.loads((root / "provenance.json").read_text())
    driver = deck_runner.sha256(Path(bench.__file__))
    if provenance["run"] != root.name or provenance["driver"] != driver:
        raise ValueError("Run ID or driver changed since submission")
    if provenance["params"] != deck_runner.sha256(bench.PARAMS):
        raise ValueError("breakdown_params.spice changed since submission")
    return provenance


def diagnostics(result):
    """``{corner key: [codes]}`` for every corner with an engine warning or error."""
    out = {}
    for c in result["corners"]:
        codes = [
            f"{d.get('code')} ({d.get('severity')})"
            for d in c.get("diagnostics") or []
            if d.get("severity") in ("warning", "error")
        ]
        if c["status"] != "pass" or codes:
            supply = c["supply_v"]
            out[(c["process"], c["temperature_c"], supply["vdd"], supply["vamp"])] = codes or [c["status"]]
    return out


def finalize_stopped(root, provenance, paths):
    """The driver has ended: every deck without a report is staged, if it never was, and marked unsent."""
    for kind in provenance["benches"]:
        for process in corners.MOS_CORNERS:
            d = root / f"{kind}-{process}"
            if (d / REPORT_DIGEST).is_file() or (d / bench.SUBMIT_ERROR).is_file():
                continue
            if not (d / "request.json").is_file():
                body, request = bench.deck(
                    process, kind, provenance["variant_dir"], provenance["backend"],
                    provenance["temperatures_c"], paths,
                )
                report.write_once(d / "body.spice", body)
                report.write_once(d / "request.json", json.dumps(request, indent=2))
            report.write_once(
                d / bench.SUBMIT_ERROR,
                json.dumps({"error": None, "diagnostic": "the driver ended before this request was sent"}, indent=2),
            )


def load(root, paths, stopped=False):
    provenance = read_provenance(root)
    if stopped:
        finalize_stopped(root, provenance, paths)
    results = {kind: [] for kind in provenance["benches"]}
    versions, hashes, warnings, failures = set(), {}, {}, {}
    for kind in provenance["benches"]:
        for process in corners.MOS_CORNERS:
            d = root / f"{kind}-{process}"
            body, request = bench.deck(
                process, kind, provenance["variant_dir"], provenance["backend"],
                provenance["temperatures_c"], paths,
            )
            if not (d / "request.json").is_file():
                raise ValueError(f"no request staged for {d.name}")
            if not (d / "body.spice").is_file():
                raise ValueError(f"no body staged for {d.name}")
            if (d / "body.spice").read_text() != body or json.loads(
                (d / "request.json").read_text()
            ) != request:
                raise ValueError(f"{d.name} deck changed")
            failure = d / bench.SUBMIT_ERROR
            if failure.is_file() and not (d / REPORT_DIGEST).is_file():
                hashes[d.name] = (
                    deck_runner.sha256(d / "body.spice"),
                    f"no report; {failure.name} {deck_runner.sha256(failure)}",
                )
                failures[d.name] = json.loads(failure.read_text())
                results[kind].extend(bench.bench.decode(request, {}, {"corners": []}))
                continue
            result = report.read_report(d / "report.json.gz")
            env = result["environment"]
            if env["backend"]["resolved"] != provenance["backend"] or env.get("netlist_closure_error"):
                raise ValueError(f"{d.name} backend mismatch or unresolved PDK include")
            if env["netlist_sha256"] != deck_runner.sha256(d / "body.spice"):
                raise ValueError(f"{d.name} netlist hash mismatch")
            if env.get("engine_version"):
                versions.add(env["engine_version"])
            hashes[d.name] = (env["netlist_sha256"], deck_runner.sha256(d / "report.json.gz"))
            results[kind].extend(bench.grade(request, result, provenance["backend"]))
            found = diagnostics(result)
            if found:
                warnings[d.name] = found
    return provenance, results, sorted(versions), hashes, warnings, failures


def key(row):
    return row["process"], row["temp"], row["vdd"], row["vpp"]


def corner(row):
    return f"{row['process']} {row['temp']:g} {row['vdd']:g} {row['vpp']:g}"


def rows_by(results, kind):
    return {key(r): r for r in results.get(kind, [])}


def extrema(rows, name, select=lambda r: r["status"] == "pass"):
    """``(min row, max row)`` of ``name`` over the rows ``select`` accepts."""
    vals = [(r["values"][name], r) for r in rows if select(r) and name in r.get("values", {})]
    if not vals:
        return None, None
    return min(vals, key=lambda x: x[0])[1], max(vals, key=lambda x: x[0])[1]


#: Below this, a reading is the solver's noise on a node that is at zero.
NOISE = 1e-9


def fmt(x, digits=4):
    if x is None:
        return "—"
    if abs(x) < NOISE:
        return "0"
    return f"{x:.{digits}g}"


def fmt_time(at):
    if at < 1e-3:
        return f"{at * 1e6:.4g} µs"
    if at < 1:
        return f"{at * 1e3:.4g} ms"
    return f"{at:.4g} s"


def fmt_p(p):
    if p == 0:
        return "0"
    if p >= 1:
        return "1"
    if p >= 0.999999:
        # Closer to 1 than the noise floor, the difference would print as zero.
        return "≈ 1" if 1 - p < NOISE else f"1 − {fmt(1 - p, 3)}"
    return f"{p:.3g}"


def cell(value):
    return "—" if value is None else fmt(value)


def at(row, name):
    """``value (corner)`` of one extreme, or a dash when there is none."""
    if row is None or name not in row["values"]:
        return "—"
    return f"{fmt(row['values'][name])} ({corner(row)})"


def diff(change):
    """``change (corner)`` of one difference from stock, or a dash."""
    if change is None:
        return "—"
    return f"{fmt(change[0])} ({corner(change[1])})"


def crossing(row, cls):
    """When the class's damage crosses 1 within the pulse, by linear interpolation; else None."""
    v = row.get("values") or {}
    points = [(at, v[f"{cls}_dmg_{label}"]) for label, at in bench.TIMES if f"{cls}_dmg_{label}" in v]
    for (t0, d0), (t1, d1) in zip(points, points[1:]):
        if d0 < 1 <= d1:
            return t0 + (1 - d0) / (d1 - d0) * (t1 - t0)
    return None


def rate(ox, P):
    """The E-model rate of ``af_breakdown`` at oxide voltage ``ox`` (median instance)."""
    x = min(P["bd_gam=value"] * (abs(ox) / P["c1_bd_tox=value"] - P["bd_ebd=value"]), P["bd_num_xmax=value"])
    return math.exp(x) / P["bd_tref=value"]


def session_reaches(info, group_cols):
    """Pulses that reach one cell of each class; a class with none is left out."""
    reaches = {
        "peer": info["peers"],
        "col": 64 - 1,
        "other": (64 - 1) * (group_cols - 1),
        "far": info["cells"] - 64 * group_cols,
    }
    return {cls: n for cls, n in reaches.items() if n}


def ledger_table(provenance, results):
    out = [
        "| Bench | Organization | State or change | Measured | Incomplete | Missing | Planned |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for kind in provenance["benches"]:
        spec = bench.SPECS[kind]
        rows = results.get(kind, [])
        n = len(rows)
        if spec["analysis"] == "tran":
            state = {"intact": "bit never forms", "model": "bit forms when its damage reaches 1", "formed": "peers formed, bit forms at 9 µs"}[spec["state"]]
            if spec.get("gmin"):
                state += f", gmin {spec['gmin']:g}"
            org = f"{spec['peers'] + 1} cells on the plate line"
        else:
            org = "parent grid"
            state = "stock"
            if spec.get("gmin"):
                state = f"gmin {spec['gmin']:g}"
            elif spec.get("abstol"):
                state = f"abstol {spec['abstol']:g} A"
            elif spec.get("leak"):
                state = f"junction leakage ×{spec['leak']:g}"
        out.append(
            f"| {kind} | {org} | {state} | {sum(r['status'] == 'pass' for r in rows)} | "
            f"{sum(r['status'] == 'incomplete' for r in rows)} | "
            f"{sum(r['status'] in ('missing', 'unverified') for r in rows)} | {n} |"
        )
    return "\n".join(out)


#: Why a request has no report, in the order the record lists them: the fleet's
#: refusal first, then the driver's own two reasons for not sending a request.
REFUSED = "fleet refusal"
NOT_SENT = (("submit budget spent", "submit budget spent"), ("driver ended", "the driver ended"))


def why_unsent(failure):
    """Why a staged request has no report, from the ``submit-error.json`` the driver left.

    A fleet refusal is recognized by the harness's markers anywhere in the
    failure, since klt reports them on stderr as often as in its error object.
    """
    failure = failure or {}
    if any(m in json.dumps(failure) for m in klt.FLEET_REFUSALS):
        return REFUSED
    diagnostic = str(failure.get("diagnostic"))
    for needle, reason in NOT_SENT:
        if needle in diagnostic:
            return reason
    error = failure.get("error")
    return f"klt error {error.get('code')}" if isinstance(error, dict) and error.get("code") else "submission failed"


def engine_code(row, found):
    """A corner's engine code from its deck's diagnostics, else its status."""
    if row["status"] == "unverified":
        return f"unverified, worker PDK {row.get('worker_pdk')}"
    codes = (found or {}).get(key(row))
    return ", ".join(c.split(" (")[0] for c in codes) if codes else row["status"]


def incomplete_list(results, hashes=None, warnings=None, failures=None):
    """Why each corner is not measured, by bench: the fleet's refusals, the requests
    never sent and the engine's own, each kept apart.

    A deck without a report is named with why its submission failed, once per
    reason and with its corner count; a corner with a report is named with its
    engine code, ``nonconvergence`` among them, or its status when it has none.
    """
    hashes, warnings, failures = hashes or {}, warnings or {}, failures or {}
    parts = []
    for kind, rows in results.items():
        bad = [r for r in rows if r["status"] != "pass"]
        if not bad:
            continue
        groups = {}
        for r in bad:
            deck = f"{kind}-{r['process']}"
            if hashes.get(deck, ("", ""))[1].startswith("no report"):
                groups.setdefault(why_unsent(failures.get(deck)), []).append(deck)
            else:
                groups.setdefault(None, []).append(f"{corner(r)} ({engine_code(r, warnings.get(deck))})")
        text = []
        known = [REFUSED, *(reason for _, reason in NOT_SENT)]
        for reason in [*known, *sorted(k for k in groups if k is not None and k not in known)]:
            if reason not in groups:
                continue
            decks = sorted(set(groups[reason]))
            text.append(f"{reason}: {', '.join(decks)} ({len(groups[reason])} corners)")
        if None in groups:
            text.append("engine: " + ", ".join(groups[None]))
        parts.append(f"**{kind}**: " + "; ".join(text))
    return parts


def time_table(row, kind, P, cls="peer"):
    """Oxide voltage and damage against time at one corner."""
    v = row["values"]
    out = [
        f"Oxide voltage and damage of the observed intact {cls} cell at {corner(row)} ({kind}). "
        "Damage is the median instance's; the last row is 1.5 ms before select falls.",
        "",
        "| Time | Oxide V | Damage | Disturb probability | Plate V | Word line V | Inhibit BL V |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    nodes = {"8u": True, "end": True}
    for label_, at in bench.TIMES:
        d = v.get(f"{cls}_dmg_{label_}")
        pl = cell(v.get(f"pl_{label_}")) if label_ in nodes else ""
        wl = cell(v.get(f"wl_{label_}")) if label_ in nodes else ""
        inh = cell(v.get(f"inh_{label_}")) if label_ in nodes else ""
        out.append(
            f"| {fmt_time(at)} | {cell(v.get(f'{cls}_ox_{label_}'))} | {cell(d)} | "
            f"{fmt_p(p_disturb(d, P['bd_beta=value'])) if d is not None else '—'} | {pl} | {wl} | {inh} |"
        )
    return "\n".join(out), v


def render(provenance, results, versions, hashes, warnings, P, joined=None, failures=None):
    beta = P["bd_beta=value"]
    out = [
        f"# Compact disturb record `{provenance['run']}`",
        "",
        "Oxide voltage against time and accumulated damage of every class of unselected cell "
        "during one 1 s programming pulse, for the [proposed compact bias]"
        "(../../../spec/compact-macro-bias-decision.md) (PROPOSED, not ratified) and the two "
        "organizations of [the organization record](../../../spec/compact-macro-decision.md). "
        "The breakdown constants are assumed; every probability here is arithmetic on them, "
        "not a measured disturb rate.",
        "",
        f"- Run by Loom agents for #{ISSUE}. UTC start and git revision in ID. Dirty tree = {provenance['dirty']}.",
        f"- `{provenance['klt']}`, backend `{provenance['backend']}`, ngspice {', '.join(versions)}.",
        f"- gf180mcuD at open_pdks `{provenance['revision']}`.",
        f"- [Disturb driver](../run_experiment.py) SHA-256 `{provenance['driver']}`; "
        f"[bias driver](../../compact-macro-bias/run_experiment.py) SHA-256 `{provenance['bias_driver']}`; "
        f"`design/breakdown/breakdown_params.spice` SHA-256 `{provenance['params']}`.",
        "- [Method, assumptions and reproduction](../README.md). The circuit is the #925 bench's "
        "reduced array model; its line voltages are that bench's.",
        "",
        "## 1. Grid and ledgers",
        "",
        "Transient benches cross typical, ff, ss, fs, sf at −40, 27, 85 and 125 °C with three zipped "
        "supply pairs, VDD/VPP 3.0/8.75, 3.3/8.5 and 3.6/8.09 V: 60 corners. DC benches cross the "
        "parent's grid, 240 corners. Corners below use process °C VDD VPP.",
        "",
        ledger_table(provenance, results),
        "",
    ]
    bad = incomplete_list(results, hashes, warnings, failures)
    if bad:
        out += [
            "Corners not measured, kept in every denominator: a deck the fleet refused, a request "
            "the driver never sent and a corner the engine did not finish are listed apart.",
            "",
        ] + [f"- {b}" for b in bad] + [""]
    else:
        out += ["Every planned corner is measured.", ""]

    out += [
        "## 2. Inputs",
        "",
        "| Input | Value | Kind |",
        "|---|---:|---|",
        f"| Oxide thickness `c1_bd_tox` | {P['c1_bd_tox=value'] * 1e9:g} nm | {P['c1_bd_tox']} |",
        f"| Median field at `bd_tref`, `bd_ebd` | {P['bd_ebd=value'] / 1e8:g} MV/cm at {P['bd_tref=value'] * 1e6:g} µs | {P['bd_ebd']} |",
        f"| Field acceleration `bd_gam` | {P['bd_gam=value'] * 1e8 / math.log(10):.3f} decades per MV/cm | {P['bd_gam']} |",
        f"| Weibull shape `bd_beta` | {beta:g} | {P['bd_beta']} |",
        f"| Completion time `bd_tcomp` | {P['bd_tcomp=value'] * 1e9:g} ns | {P['bd_tcomp']} |",
        f"| Addressed bit's filament | {bias.RF_LOW / 1e3:.4g} kΩ (−3σ) | {P['bd_rf_med']} |",
        f"| Solver gmin, transient and stock DC | {bench.GMIN:g} S | numerical |",
        f"| Solver abstol, reltol, stock DC | {bench.ABSTOL:g} A, 1e-4 | numerical |",
        "| Access-device leakage | the PDK `nfet_10v0_asym` junction and channel, scaled ×10 and ×100 in the DC benches | PDK model, not measured |",
        "| Oxide capacitor | 1.232 fF, ideal, no oxide leakage | assumed |",
        "",
        "The damage integrator is `af_breakdown`'s E-model rate for the median instance "
        "(`1/t50(E)`) integrated in the deck over the simulated oxide voltage, without the "
        "completion term. Disturb probability is `1 − 2^(−D^β)`: an instance of quantile `tq` "
        "breaks down when the damage reaches `tq`, and `tq` is Weibull with median 1.",
        "",
    ]

    # 3. Same-word class over time, per organization and state, at the worst corner.
    out += ["## 3. Same-word class: oxide voltage and damage against time", ""]
    worst = {}
    for o in (176, 128):
        for state in bench.STATES:
            kind = f"p{o}_{state}"
            rows = results.get(kind, [])
            hi = extrema(rows, "peer_dmg_end")[1]
            lo = extrema(rows, "peer_dmg_end")[0]
            worst[kind] = (lo, hi)
            if hi is None:
                out += [f"### {kind}: no measured corner", ""]
                continue
            out += [f"### {kind} ({ORG[o]['name']}, {state})", ""]
            table = time_table(hi, kind, P)[0]
            out += [table, ""]
            t1 = crossing(hi, "peer")
            out += [
                f"At the corner with the most damage, {corner(hi)}, the median instance's damage "
                + (f"reaches 1 at {fmt_time(t1)} after the start of the run." if t1 else "does not reach 1 within the pulse.")
                + f" The least damage at any corner is {fmt(lo['values']['peer_dmg_end'])} ({corner(lo)}).",
                "",
            ]
            if state != "intact":
                out += [
                    "The plate falls once the addressed bit forms; the damage stops with it. "
                    "The 1 µs sample (8 µs) is the dose of a 1 µs pulse only in `intact`.",
                    "",
                ]

    # 4. Corner ledger for the transient benches.
    out += [
        "## 4. Corner ledger",
        "",
        "Per corner: the observed same-word cell's oxide voltage 1 µs after select (`V ox`) and its "
        "damage at 1 µs and at the end of the pulse, in each state. `t(D=1)` is when the median "
        "instance's damage reaches 1 in `intact`, or `> 1 s`.",
        "",
    ]
    for o in (176, 128):
        intact = rows_by(results, f"p{o}_intact")
        model = rows_by(results, f"p{o}_model")
        formed = rows_by(results, f"p{o}_formed")
        out += [
            f"### {ORG[o]['name']}",
            "",
            "| Corner | intact V ox 1 µs | intact V ox end | intact D 1 µs | intact D end | t(D=1) | model D end | formed V ox 1 µs | formed D end |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
        for k in sorted({*intact, *model, *formed}, key=lambda k: (corners.MOS_CORNERS.index(k[0]), k[1], k[2], k[3])):
            def read(rows, name):
                r = rows.get(k)
                if r is None:
                    return "not run"
                if r["status"] != "pass":
                    return r["status"]
                return cell(r["values"].get(name))

            r = intact.get(k)
            t1 = "—"
            if r and r["status"] == "pass":
                crossed = crossing(r, "peer")
                t1 = fmt_time(crossed) if crossed else "> 1 s"
            out.append(
                f"| {corner(intact.get(k) or model.get(k) or formed.get(k))} | {read(intact, 'peer_ox_8u')} | "
                f"{read(intact, 'peer_ox_end')} | {read(intact, 'peer_dmg_8u')} | {read(intact, 'peer_dmg_end')} | "
                f"{t1} | {read(model, 'peer_dmg_end')} | {read(formed, 'peer_ox_8u')} | {read(formed, 'peer_dmg_end')} |"
            )
        out.append("")

    # 5. The other classes.
    out += [
        "## 5. The other classes",
        "",
        "Each class on its own over the 60 transient corners of `p176_intact` and `p128_intact`, "
        "the pulse that does not take. The same-column cell sits on the sunk bit line with its "
        "plate clamped; the inhibited-column cell has the divider on its bit line with its plate "
        "clamped; the last has every line low.",
        "",
        "| Bench | Class | Oxide V 1 µs, min to max | Oxide V end, min to max | Damage at end, max |",
        "|---|---|---|---|---:|",
    ]
    for kind in ("p176_intact", "p128_intact"):
        rows = results.get(kind, [])
        for cls in ("col", "other", "far"):
            a0, b0 = extrema(rows, f"{cls}_ox_8u")
            a1, b1 = extrema(rows, f"{cls}_ox_end")
            hi = extrema(rows, f"{cls}_dmg_end")[1]
            out.append(
                f"| {kind} | {LABEL[cls]} | {cell(a0 and a0['values'][f'{cls}_ox_8u'])} to {cell(b0 and b0['values'][f'{cls}_ox_8u'])} | "
                f"{cell(a1 and a1['values'][f'{cls}_ox_end'])} to {cell(b1 and b1['values'][f'{cls}_ox_end'])} | "
                f"{cell(hi and hi['values'][f'{cls}_dmg_end'])} |"
            )
    out.append("")

    # 6. Exposure and disturb probability.
    out += [
        "## 6. Exposure over a programming session and disturb probability",
        "",
        "Damage has no decay on any simulated time scale, so a cell's dose over a session is the "
        "sum over the pulses that reach it. A same-word cell is reached by one pulse per other bit "
        "of its word; a cell on an inhibited column by one pulse per bit of every other word of "
        "its column group (the 22 columns of a group share their words). With the ladder every "
        "bit gets 1 s, then 10 s, then 100 s; a longer pulse adds damage only while the plate is "
        "up, at the end-of-pulse rate, so the ladder is `D(1 s) + D(10 s) + D(100 s)` with "
        "`D(T) = D(1 s) + rate(end) × (T − 1 s)`.",
        "",
        "| Organization | State | Class | Pulses reaching a cell | Dose per pulse, min to max (corners) | Dose over the first pulses | Dose with the ladder | P(disturb) per cell, first pulses | P(disturb) per cell, ladder |",
        "|---|---|---|---:|---|---|---|---|---|",
    ]
    for o in (176, 128):
        info = ORG[o]
        group_cols = 22 if o == 176 else 128
        reaches = session_reaches(info, group_cols)
        for state in bench.STATES:
            rows = results.get(f"p{o}_{state}", [])
            for cls, n in reaches.items():
                lo, hi = extrema(rows, f"{cls}_dmg_end")
                if lo is None:
                    continue
                d_lo, d_hi = lo["values"][f"{cls}_dmg_end"], hi["values"][f"{cls}_dmg_end"]
                r_lo = rate(lo["values"][f"{cls}_ox_end"], P)
                r_hi = rate(hi["values"][f"{cls}_ox_end"], P)
                ladder_lo = d_lo + (d_lo + r_lo * 9) + (d_lo + r_lo * 99)
                ladder_hi = d_hi + (d_hi + r_hi * 9) + (d_hi + r_hi * 99)
                if state != "intact":
                    ladder_lo, ladder_hi = 3 * d_lo, 3 * d_hi
                out.append(
                    f"| {info['name']} | {state} | {LABEL[cls]} | {n} | {fmt(d_lo)} ({corner(lo)}) to {fmt(d_hi)} ({corner(hi)}) | "
                    f"{fmt(n * d_lo)} to {fmt(n * d_hi)} | {fmt(n * ladder_lo)} to {fmt(n * ladder_hi)} | "
                    f"{fmt_p(p_disturb(n * d_lo, beta))} to {fmt_p(p_disturb(n * d_hi, beta))} | "
                    f"{fmt_p(p_disturb(n * ladder_lo, beta))} to {fmt_p(p_disturb(n * ladder_hi, beta))} |"
                )
    out += ["", "Worst-exposure projection, not an expectation: every cell is given the full pulse count of the "
            "last intact victim at the worst corner. In a bit-by-bit session a cell programmed earlier has seen "
            "fewer pulses as an intact victim.", "",
            "| Organization | State | Class | Cells | P per cell (worst corner, full exposure) | Cells x P (worst exposure) |",
            "|---|---|---|---:|---|---:|"]
    for o in (176, 128):
        info = ORG[o]
        group_cols = 22 if o == 176 else 128
        reaches = session_reaches(info, group_cols)
        for state in bench.STATES:
            rows = results.get(f"p{o}_{state}", [])
            for cls, n in reaches.items():
                hi = extrema(rows, f"{cls}_dmg_end")[1]
                if hi is None:
                    continue
                d = n * hi["values"][f"{cls}_dmg_end"]
                out.append(
                    f"| {info['name']} | {state} | {LABEL[cls]} | {info['cells']} | {fmt_p(p_disturb(d, beta))} | "
                    f"{fmt(info['cells'] * p_disturb(d, beta))} |"
                )
    out.append("")

    # 7. Sensitivity of the CN leakage path.
    out += [
        "## 7. Sensitivity of the CN leakage path",
        "",
        "The intact cell's CN floats; its voltage is set by charge shared with its lines and then "
        "by whatever current leaks on and off it. The model has the access device's junction and "
        "channel leakage and the solver has gmin and its tolerances. Each DC variant below is the "
        "stock DC bench with one change, compared with it corner by corner over the 240-corner grid; "
        "the transient variants are `p176_intact` with gmin changed, compared over its 60 corners. "
        "The abstol and junction-leakage changes exist only as DC benches, so what they show holds "
        "for the DC operating point alone: the transient's sensitivity to solver tolerance or to "
        "junction leakage is not established here, only its sensitivity to gmin.",
        "",
        "### DC operating point, 240 corners",
        "",
        "| Bench | Peer oxide V, intact peers: min to max | With formed peers: min to max | Largest change from stock, intact peers | Largest change, formed peers | Corners paired with stock |",
        "|---|---|---|---|---|---:|",
    ]
    stock = rows_by(results, "dc")
    for kind in bench.DC_KINDS:
        rows = results.get(kind, [])
        a0, b0 = extrema(rows, "peer_ox_s0")
        a1, b1 = extrema(rows, "peer_ox_s1")
        diffs = []
        diffs1 = []
        for r in rows:
            if r["status"] == "pass" and key(r) in stock and stock[key(r)]["status"] == "pass":
                diffs.append((r["values"]["peer_ox_s0"] - stock[key(r)]["values"]["peer_ox_s0"], r))
                diffs1.append((r["values"]["peer_ox_s1"] - stock[key(r)]["values"]["peer_ox_s1"], r))
        d0 = max(diffs, key=lambda x: abs(x[0])) if diffs else None
        d1 = max(diffs1, key=lambda x: abs(x[0])) if diffs1 else None
        paired = f"{len(diffs)}/{len(rows)}" if rows else "not run"
        out.append(
            f"| {kind} | {at(a0, 'peer_ox_s0')} to {at(b0, 'peer_ox_s0')} | "
            f"{cell(a1 and a1['values']['peer_ox_s1'])} to {cell(b1 and b1['values']['peer_ox_s1'])} | "
            f"{diff(d0)} | {diff(d1)} | {paired} |"
        )
    hi = extrema(results.get("dc", []), "peer_ox_s0")[1]
    lo = extrema(results.get("dc", []), "peer_ox_s0")[0]
    out += [
        "",
        ("The stock DC bench's worst corner for the same-word oxide is " + f"{corner(hi)} at {fmt(hi['values']['peer_ox_s0'])} V "
         f"and its least is {corner(lo)} at {fmt(lo['values']['peer_ox_s0'])} V." if hi else
         "The stock DC bench has no measured corner."),
        "",
        *dc_reading(results),
        "### Transient, 60 corners",
        "",
        "| Bench | Peer oxide V at end: min to max | Damage at end: min to max | Largest oxide change from stock, at end | Damage ratio to stock, min to max | Corners paired with stock |",
        "|---|---|---|---|---|---:|",
    ]
    stock_t = rows_by(results, "p176_intact")
    if not stock_t and joined:
        stock_t = {key(r): r for r in joined[1]}
        out.insert(-2, f"Stock rows are `p176_intact` of run `{joined[0]}` (same driver), joined here.\n")
    for kind in ("p176_intact", *TRAN_GMIN_KINDS):
        rows = results.get(kind, [])
        a, b = extrema(rows, "peer_ox_end")
        c, d = extrema(rows, "peer_dmg_end")
        changes = transient_pairs(results, stock_t, kind)
        ratios = [x for x in (damage_ratio(r, stock_t[key(r)]) for _, r in changes) if x is not None]
        ch = max(changes, key=lambda x: abs(x[0])) if changes else None
        out.append(
            f"| {kind} | {cell(a and a['values']['peer_ox_end'])} to {cell(b and b['values']['peer_ox_end'])} | "
            f"{cell(c and c['values']['peer_dmg_end'])} to {cell(d and d['values']['peer_dmg_end'])} | "
            f"{diff(ch)} | "
            f"{cell(min(ratios) if ratios else None)} to {cell(max(ratios) if ratios else None)} | "
            f"{f'{len(ratios)}/{len(rows)}' if rows else 'not run'} |"
        )
    out += ["", *transient_reading(results, stock_t)]
    out += [
        "### Engine diagnostics",
        "",
        "A corner with an engine warning or error is counted as incomplete in section 1. Corners "
        "with one, per deck, with the codes:",
        "",
    ]
    if warnings:
        out += [
            f"- {name}: {len(found)} corner(s), {', '.join(sorted({code for codes in found.values() for code in codes}))}"
            for name, found in sorted(warnings.items())
        ]
    else:
        out.append("- none")
    out += [""]

    # 8. What the result reopens.
    w176, m176, m128, f176 = (worst.get(k, (None, None))[1] for k in ("p176_intact", "p176_model", "p128_model", "p176_formed"))
    have = [x for x in (w176, m176, m128, f176) if x]
    out += ["## 8. What the result reopens", ""]
    if not have:
        out += ["No transient bench is measured, so this section is not written.", ""]
        return "\n".join(out)
    out += ["Under the assumed breakdown constants the same-word class does not stay clear:", ""]
    if w176:
        t1 = crossing(w176, "peer")
        low = extrema(results.get("p176_intact", []), "peer_dmg_end")[0]
        out += [
            f"- A pulse that does not take puts the whole 1 s on the plate. The intact cell's oxide "
            f"sees {fmt(w176['values']['peer_ox_end'])} V at the end at the worst corner, {corner(w176)}, "
            f"and its damage reaches 1 {'at ' + fmt_time(t1) if t1 else 'beyond 1 s'}. Over the 60 corners "
            f"the damage per pulse is {fmt(low['values']['peer_dmg_end'])} ({corner(low)}) to "
            f"{fmt(w176['values']['peer_dmg_end'])}, a disturb probability of "
            f"{fmt_p(p_disturb(low['values']['peer_dmg_end'], beta))} to 1 per peer per such pulse. The same "
            f"model gives the addressed bit a damage of at least {fmt(extrema(results['p176_intact'], 'bit_dmg_end')[0]['values']['bit_dmg_end'])} "
            f"by the end of the pulse, so a bit that takes the whole pulse is not an instance of this model: that state is the "
            f"protocol's allowance, not a prediction.",
        ]
    if m176:
        low = extrema(results.get("p176_model", []), "peer_dmg_end")[0]
        text = (
            f"- A bit that forms under the same model cuts the pulse short. The peer's damage per pulse "
            f"is {fmt(low['values']['peer_dmg_end'])} ({corner(low)}) to {fmt(m176['values']['peer_dmg_end'])} "
            f"({corner(m176)}) in the 64 × 176 organization; over a word's 21 pulses that is a disturb "
            f"probability of {fmt_p(p_disturb(21 * low['values']['peer_dmg_end'], beta))} to "
            f"{fmt_p(p_disturb(21 * m176['values']['peer_dmg_end'], beta))} per peer"
        )
        if m128:
            low128 = extrema(results.get("p128_model", []), "peer_dmg_end")[0]
            text += (
                f", and {fmt(low128['values']['peer_dmg_end'])} to {fmt(m128['values']['peer_dmg_end'])} "
                f"({corner(m128)}) in the 64 × 128 array, {fmt_p(p_disturb(127 * low128['values']['peer_dmg_end'], beta))} "
                f"to {fmt_p(p_disturb(127 * m128['values']['peer_dmg_end'], beta))} per cell over its 127 pulses"
            )
        out.append(text + " (section 6).")
    if f176:
        low = extrema(results.get("p176_formed", []), "peer_dmg_end")[0]
        out.append(
            f"- With the peers formed and the bit forming at a fixed 9 µs the damage per pulse is up to "
            f"{fmt(f176['values']['peer_dmg_end'])} at {corner(f176)} ({fmt(low['values']['peer_dmg_end'])} at the least corner). "
            f"This scenario differs from `model` in the formation time as well as the neighbour state, so the "
            f"difference between them is not attributed to either."
        )
    out += [
        "",
        "That reopens the inhibition of the proposed bias, which holds the peers' access devices "
        "off and leaves CN floating while the plate is at VPP, and the segmentation of the plate "
        "line, which the scheme cuts per word (21 or 127 cells) rather than per cell. It also "
        "leaves requirement 3 of #922 unmet for this scheme under the assumed constants. Nothing "
        "here changes the bias scheme, the breakdown constants or the ratified spec; the "
        "characterization array's breakdown data and the soak condition proposed in "
        "`spec/tddb-weibull-plan-proposed.md` section 5.1 are what would show whether the constants "
        "are wrong by enough to clear the class.",
        "",
        "What the record does not establish: where a real floating CN settles over a second is "
        "not in the model below the hot corners (section 7), and the transient's sensitivity to "
        "solver tolerance and to junction leakage is unmeasured, since only the DC benches vary "
        "them; the coupled oxide voltage of the first microsecond and the dose of a bit that "
        "forms quickly are the figures least dependent on that path.",
        "",
    ]
    out += [
        "## 9. Fingerprints",
        "",
        "| Model | SHA-256 |",
        "|---|---|",
    ]
    for name, sha in provenance["models"].items():
        out.append(f"| {name} | `{sha}` |")
    out += ["", "The raw run is staged under the ignored `.work/<record-id>/<deck>/`.", "",
            "| Deck | body.spice SHA-256 | report.json.gz SHA-256 |", "|---|---|---|"]
    for name in sorted(hashes):
        out.append(f"| {name} | `{hashes[name][0]}` | `{hashes[name][1]}` |")
    out.append("")
    return "\n".join(out)


#: The DC variants the readings compare with stock, and the transient ones.
DC_VARIANTS = tuple(k for k in bench.DC_KINDS if k != "dc")
TRAN_GMIN_KINDS = ("p176_intact_g12", "p176_intact_g14")
#: Above this change from stock, a variant has moved a corner's oxide.
MOVED_V = 0.01


def moved_temps(found):
    """The temperatures at which a variant moved some corner by more than ``MOVED_V``, and the
    clause that says so."""
    moved = sorted({r["temp"] for change, r in found if abs(change) > MOVED_V})
    return f", and by more than 10 mV only at {', '.join(f'{t:g} °C' for t in moved)}" if moved else ", by less than 10 mV everywhere"


def damage_ratio(row, stock):
    """A variant's end-of-pulse damage over stock's at the same corner; None when stock's is noise."""
    s = stock["values"]["peer_dmg_end"]
    return row["values"]["peer_dmg_end"] / s if abs(s) > NOISE else None


def transient_pairs(results, stock, kind):
    """``(oxide change at the end of the pulse, row)`` of every corner a transient variant shares with stock."""
    out = []
    for r in results.get(kind, []):
        s = stock.get(key(r))
        if r["status"] == "pass" and s and s["status"] == "pass":
            out.append((r["values"]["peer_ox_end"] - s["values"]["peer_ox_end"], r))
    return out


def transient_reading(results, stock):
    """What the transient gmin variants show, from their own paired numbers."""
    parts, missing = [], []
    for kind in TRAN_GMIN_KINDS:
        found = transient_pairs(results, stock, kind)
        if not found:
            missing.append(kind)
            continue
        biggest = max(found, key=lambda x: abs(x[0]))
        ratios = [x for x in (damage_ratio(r, stock[key(r)]) for _, r in found) if x is not None]
        clause = f", and leaves the damage at the end between {fmt(min(ratios))} and {fmt(max(ratios))} times stock" if ratios else ""
        parts.append(
            f"{kind} moves the same-word oxide at the end of the pulse by at most {fmt(abs(biggest[0]))} V "
            f"({corner(biggest[1])})" + moved_temps(found) + clause
        )
    if missing:
        parts.append(
            f"not compared (no corner paired with stock): {', '.join(missing)}, so nothing is concluded about them"
        )
    if parts:
        parts.append("these are gmin only: no transient bench varies abstol or the junction leakage")
    return ["Reading. " + "; ".join(parts) + ".", ""]


def dc_reading(results):
    """What the DC variants show about where the floating CN settles, from their own numbers."""
    stock = rows_by(results, "dc")

    def changes(kind):
        out = []
        for r in results.get(kind, []):
            s = stock.get(key(r))
            if r["status"] == "pass" and s and s["status"] == "pass":
                out.append((r["values"]["peer_ox_s0"] - s["values"]["peer_ox_s0"], r))
        return out

    parts = []
    for kind in DC_VARIANTS:
        found = changes(kind)
        if not found:
            continue
        biggest = max(found, key=lambda x: abs(x[0]))
        parts.append(
            f"{kind} moves the intact-peer oxide by at most {fmt(abs(biggest[0]))} V ({corner(biggest[1])})"
            + moved_temps(found)
        )
    missing = [k for k in DC_VARIANTS if not changes(k)]
    if missing:
        parts.append(
            f"not compared (no corner paired with stock): {', '.join(missing)}, so nothing is concluded about them"
        )
    return ["Reading. " + "; ".join(parts) + ".", ""]


NOT_STORED = (
    "\n**Raw files not stored.** The upload to the artifact store failed, so this record has no "
    "stored-objects manifest; the deck and report hashes above cannot be checked against stored files.\n"
)


def stored_objects(manifest, repo_root, objects):
    return (
        f"\n[Stored objects](../../../{manifest.relative_to(repo_root)})\n\n"
        "| Object | Bytes | SHA-256 |\n|---|---:|---|\n"
        + "".join(f"| {o['name']} | {o['size']} | `{o['sha256']}` |\n" for o in objects)
    )


def publish(content, path, run_id, root, repo_root):
    """Store the raw files and write the record once, stored or not.

    When the store refuses the upload the record is still written, with a footer
    saying so, and the error is raised again. A failure after the manifest
    landed means the files are stored, so it is left to the caller. A reducer
    killed during the upload writes nothing.
    """
    try:
        objects = evidence_store.publish_run(HERE.name, run_id, root, repo_root)
    except evidence_store.EvidenceCleanupError:
        raise
    except evidence_store.EvidenceStoreError:
        report.write_once(path, content + NOT_STORED)
        raise
    manifest = evidence_store.manifest_path(repo_root, HERE.name, run_id)
    report.write_once(path, content + stored_objects(manifest, repo_root, objects))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--publish", action="store_true", help="Store raw files via the configured broker and write the record")
    parser.add_argument(
        "--stock-run",
        help="Run ID whose p176_intact is the stock of this run's transient gmin variants",
    )
    parser.add_argument(
        "--finalize-stopped",
        action="store_true",
        help="The driver has ended: count requests without a report as missing",
    )
    args = parser.parse_args()
    if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]+", args.run_id):
        parser.error("expected a record ID")
    root = HERE / ".work" / args.run_id
    path = HERE / "records" / (args.run_id + ".md")
    repo_root = HERE.parents[1]
    if path.exists():
        parser.error(f"record already exists at {path}")
    paths = pdk.resolve_pdk()
    joined = None
    if args.stock_run:
        other = load(HERE / ".work" / args.stock_run, paths, stopped=args.finalize_stopped)
        joined = (args.stock_run, other[1]["p176_intact"])
    provenance, results, versions, hashes, warnings, failures = load(
        root, paths, stopped=args.finalize_stopped
    )
    if joined:
        # Corner-by-corner comparison needs one PDK, klt and engine.
        differ = [k for k in ("revision", "klt") if other[0][k] != provenance[k]]
        differ += ["engine version"] if other[2] != versions else []
        if differ:
            parser.error(f"--stock-run {args.stock_run} differs in {', '.join(differ)}")
    content = render(
        provenance, results, versions, hashes, warnings, params(), joined=joined, failures=failures
    )
    if args.publish:
        publish(content, path, args.run_id, root, repo_root)
    else:
        sys.stdout.write(content)
        print(f"Preview only; {path.name} is written by --publish", file=sys.stderr)


if __name__ == "__main__":
    main()
