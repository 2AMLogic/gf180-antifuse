"""Reduce one complete #925 campaign into an append-only Markdown record."""

import argparse
import itertools
import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import corners, deck_runner, evidence_store, report
from harness.modload import load_module

bench = load_module(HERE / "run_experiment.py", "compact_bias_driver")
#: The driver writes this after a report is completely saved.
REPORT_DIGEST = "report.json.sha256"


def decks():
    """Every deck the driver can produce, for fetching a stored run's inputs."""
    return itertools.product(bench.KINDS, corners.MOS_CORNERS)


def benches_of(provenance):
    """The benches a run contains. A run without the key predates ``lossbc``."""
    if "benches" not in provenance:
        return [k for k in bench.KINDS if k not in ("lossbc", bench.HELD_KIND)]
    benches = list(provenance["benches"])
    if not benches or len(set(benches)) != len(benches) or set(benches) - set(bench.KINDS):
        # A repeated bench would count its corners twice in the denominator.
        raise ValueError(f"Invalid bench selection in provenance: {benches}")
    return benches


def run_decks(provenance):
    return itertools.product(benches_of(provenance), corners.MOS_CORNERS)


def read_provenance(root):
    provenance = json.loads((root / "provenance.json").read_text())
    if provenance["run"] != root.name or provenance["driver"] != deck_runner.sha256(
        Path(bench.__file__)
    ):
        raise ValueError("Run ID or driver changed since submission")
    return provenance


def staged_deck(process, kind, provenance):
    """The deck a run submitted, at the temperatures its provenance selects."""
    return bench.deck(
        process,
        kind,
        provenance["variant_dir"],
        provenance["backend"],
        provenance.get("temperatures_c"),
    )


def outstanding(d):
    """No complete report and no recorded submission failure."""
    return not ((d / REPORT_DIGEST).is_file() or (d / bench.SUBMIT_ERROR).is_file())


def finalize_stopped(root):
    """Give up on the requests a stopped driver never got a report for.

    Each gets a ``submit-error.json``, so its corners count as missing, along
    with any input the driver had not yet staged. Reports that did land are
    left alone. Only for a run whose driver process has ended.
    """
    provenance = read_provenance(root)
    for kind, process in run_decks(provenance):
        d = root / f"{kind}-{process}"
        if not outstanding(d):
            continue
        body, request, _ = staged_deck(process, kind, provenance)
        inputs = (
            ("body.spice", body),
            ("request.json", json.dumps(request, indent=2)),
        )
        for name, text in inputs:
            if not (d / name).exists():
                report.write_once(d / name, text)
        failure = {"error": None, "diagnostic": "collection stopped before a report"}
        report.write_once(d / bench.SUBMIT_ERROR, json.dumps(failure, indent=2))


def key(row):
    return row["process"], row["temp"], row["vdd"], row["vpp"]


def diagnostics(result):
    """Why each corner of a report is not a complete measurement.

    ``{corner key: text}`` for every corner the driver counts as incomplete,
    naming its first engine diagnostic. The measurements that produced no
    value because the engine stopped are left out: they are consequences.
    """
    out = {}
    for c in result["corners"]:
        errors = [
            d
            for d in c.get("diagnostics") or []
            if d.get("code") == "nonconvergence" or d.get("severity") == "error"
        ]
        errors = [d for d in errors if d.get("code") != "measurement"]
        if c["status"] == "pass" and not errors:
            continue
        d = errors[0] if errors else {}
        text = d.get("code") or c["status"]
        if d.get("time_s") is not None:
            text += f" at {d['time_s'] * 1e6:g} µs"
        supply = c["supply_v"]
        out[(c["process"], c["temperature_c"], supply["vdd"], supply["vamp"])] = text
    return out


def load(root):
    provenance = read_provenance(root)
    waiting = [f"{k}-{p}" for k, p in run_decks(provenance) if outstanding(root / f"{k}-{p}")]
    if waiting:
        raise ValueError(
            f"no report yet for {', '.join(waiting)}. If the driver process has "
            "ended, rerun with --finalize-stopped to count them as missing."
        )
    results = {kind: [] for kind in benches_of(provenance)}
    versions, hashes, failures = set(), {}, {}
    for kind, process in run_decks(provenance):
        d = root / f"{kind}-{process}"
        body, request, limits = staged_deck(process, kind, provenance)
        if (d / "body.spice").read_text() != body or json.loads(
            (d / "request.json").read_text()
        ) != request:
            raise ValueError(f"{d.name} deck changed")
        failure = d / bench.SUBMIT_ERROR
        if failure.is_file() and not (d / REPORT_DIGEST).is_file():
            # No report: every planned corner stays in the ledger as missing.
            hashes[d.name] = (
                deck_runner.sha256(d / "body.spice"),
                f"no report; {failure.name} {deck_runner.sha256(failure)}",
            )
            results[kind].extend(bench.decode(request, limits, {"corners": []}))
            continue
        result = report.read_report(d / "report.json.gz")
        env = result["environment"]
        if env["backend"]["resolved"] != provenance["backend"] or env.get(
            "netlist_closure_error"
        ):
            raise ValueError(f"{d.name} backend mismatch or unresolved PDK include")
        if env["netlist_sha256"] != deck_runner.sha256(d / "body.spice"):
            raise ValueError(f"{d.name} netlist hash mismatch")
        # A failed or unlaunched job reports no engine; its corners are not counted.
        if env.get("engine_version"):
            versions.add(env["engine_version"])
        hashes[d.name] = (
            env["netlist_sha256"],
            deck_runner.sha256(d / "report.json.gz"),
        )
        rows = bench.grade(request, limits, result, provenance["backend"])
        results[kind].extend(rows)
        if found := diagnostics(result):
            failures[d.name] = found
    return provenance, results, limits, sorted(versions), hashes, failures


def corner(row):
    return f"{row['process']} {row['temp']:g} {row['vdd']:g} {row['vpp']:g}"


def dc_total(values, index):
    prefix = f"s{index}_"
    return (
        values[prefix + "feed"]
        + 511 * values[prefix + "ufeed"]
        + values[prefix + "bleeder"]
    )


def current_table(rows):
    lines = [
        "",
        "## Steady loads",
        "",
        "Separate maxima in µA. Only the supply column includes the replica drivers and rail bleeder.",
        "The filament can draw additional current through inhibited neighbours from VDD.",
        "",
        "| State | Formed peers | VPP | Corner at VPP maximum | Ballast | Selected filament |",
        "|---|---:|---:|---|---:|---:|",
    ]
    for i in range(8):
        if not rows:
            break
        state = ("open", "+3σ", "median", "−3σ")[i % 4]
        peak, where = max((dc_total(r["values"], i), corner(r)) for r in rows)
        ballast = max(r["values"][f"s{i}_ball"] for r in rows)
        filament = max(r["values"][f"s{i}_bitpl"] for r in rows)
        lines.append(
            f"| {state} | {21 if i >= 4 else 0} | {peak * 1e6:.6g} | {where} | "
            f"{ballast * 1e6:.6g} | {filament * 1e6:.6g} |"
        )
    return lines


def operating_points(rows):
    lines = [
        "",
        "## DC operating points",
        "",
        "Extremes and corners. The selected cell is intact except in the last row.",
        "Negative peer current flows from the inhibited BL to PL.",
        "",
        "| Quantity | Formed peers | Minimum | Maximum |",
        "|---|---:|---|---|",
    ]
    if not rows:
        return lines
    for label, peers, sample in (
        ("WL V", 0, lambda v: v["s0_wl"]),
        ("Inhibit BL V", 0, lambda v: v["s0_inh"]),
        ("Peer CN V", 0, lambda v: v["s0_cp"]),
        ("Peer oxide V", 0, lambda v: v["s0_pl"] - v["s0_cp"]),
        (
            "Ballast kΩ",
            0,
            lambda v: v["s0_rloss"] / v["s0_ball"] / 1000 if v["s0_ball"] else None,
        ),
        ("Peer CN V", 21, lambda v: v["s4_cp"]),
        ("Selected driver µA", 21, lambda v: v["s4_feed"] * 1e6),
        ("PG divider µA", 21, lambda v: v["s4_bias"] * 1e6),
        ("One idle driver nA", 21, lambda v: v["s4_ufeed"] * 1e9),
        ("Rail bleed µA", 21, lambda v: v["s4_bleeder"] * 1e6),
        ("One peer µA at −3σ", 21, lambda v: v["s7_peerpl"] * 1e6),
    ):
        data = [(x, corner(r)) for r in rows if (x := sample(r["values"])) is not None]
        cells = ["{:.6g} ({})".format(*f(data)) if data else "—" for f in (min, max)]
        lines.append(f"| {label} | {peers} | " + " | ".join(cells) + " |")
    return lines


#: The formed-bit fall benches and what the selected MID well diode is in each.
FORMED_BIT = ("lossb", *bench.TOLERANCE_KINDS, *bench.SENSITIVITY_KINDS, bench.HELD_KIND)
#: Probes read in amperes; the others compared between the cards are volts.
CURRENT_PROBES = ("peak", "program", "read_current", "idle")
WELL_CARD = {
    "lossb": "stock",
    **{k: f"stock {bench.STEP_TOLERANCE[k]}" for k in bench.TOLERANCE_KINDS},
    "lossbs": "fcs",
    "lossbc": "cjsw",
    bench.HELD_KIND: "held",
}
#: Heading of each formed-bit bench's well forward voltage column, in FORMED_BIT order.
FORMED_HEADING = {
    "lossb": "Stock card",
    **{k: f"{k} stock tolerance" for k in bench.TOLERANCE_KINDS},
    "lossbs": "fcs sensitivity",
    "lossbc": "cjsw sensitivity",
    bench.HELD_KIND: "held",
}


def peak_columns(results):
    """The peak columns a record shows: ``(label, benches, prefix)``."""
    columns = [
        ("DC pre", ("dc",), "pre_"),
        ("DC post", ("dc",), "post_"),
        ("Pulse", ("tran",), ""),
        ("Supply loss", bench.STOCK_LOSS_KINDS, ""),
        *[(f"{k} stock tolerance", (k,), "") for k in bench.TOLERANCE_KINDS],
        ("lossbs sensitivity", ("lossbs",), ""),
        ("lossbc sensitivity", ("lossbc",), ""),
        (f"{bench.HELD_KIND} held", (bench.HELD_KIND,), ""),
    ]
    return [c for c in columns if any(k in results for k in c[1])]


def temperature_list(temperatures):
    return ", ".join(f"{t:g}" for t in temperatures)


def render(prov, results, limits, versions, hashes, failures=None):
    kinds = list(results)
    failures = failures or {}
    lines = [
        f"# Compact bias record `{prov['run']}`",
        "",
        (
            "Schematic voltage screens and supply current for the [proposed compact bias]"
            "(../../../spec/compact-macro-bias-decision.md) and "
            "[VPP requirements](../../../spec/compact-macro-decision.md#5-vpp). "
            "Capacitance and filament parameters are assumed. No yield or silicon rating claim."
        ),
        "",
        f"- Run by Loom agents for #925. UTC start and git revision in ID. Dirty tree = {prov['dirty']}.",
        f"- `{prov['klt']}`, backend `{prov['backend']}`, ngspice {', '.join(versions) or 'not reported'}.",
        f"- gf180mcuD at open_pdks `{prov['revision']}`.",
        f"- [Generated bench](../run_experiment.py) SHA-256 `{prov['driver']}`.",
        (
            "- [Method, assumptions and reproduction](../README.md). Supersedes "
            "[20261226-053139-e7c79a2](20261226-053139-e7c79a2.md), "
            "which modeled 2 kΩ/sq resistors and a 10 V PMOS pass device."
        ),
        (
            f"- Each bench crosses typical, ff, ss, fs, sf with "
            f"{temperature_list(prov.get('temperatures_c', bench.GRID_TEMPS_C))} °C, "
            "VDD 3, 3.3, 3.6 V and VPP 8.09, 8.49, 8.5, 8.75 V. Corners below use that order."
        ),
    ]
    if "benches" in prov:
        others = [k for k in bench.KINDS if k not in results]
        lines.append(
            f"- This run contains {', '.join(kinds)}. "
            + (
                "The other benches, " + ", ".join(others) + ", are in an earlier record."
                if others
                else ""
            )
        )
    if bench.HELD_KIND in results:
        lines.append(
            f"- `{bench.HELD_KIND}` is reduced again by `record.py {prov['run']} --reconcile` into "
            "`records/" + prov["run"] + "-reconciled.md`, which lists the stock card's direct and "
            "unresolved corners beside this run and the landed stock and fcs reports."
        )
    lines += [
        "",
        "| Bench | In screen | Over | Missing or incomplete | Planned |",
        "|---|---:|---:|---:|---:|",
    ]
    for name, rows in results.items():
        ok = sum(r["status"] == "pass" for r in rows)
        over = sum(r["status"] == "over" for r in rows)
        lines.append(
            f"| {name} | {ok} | {over} | {len(rows) - ok - over} | {len(rows)} |"
        )
    jobs = sorted(
        {
            f"{kind}-{r['process']} ({r['worker_pdk']})"
            for kind, rows in results.items()
            for r in rows
            if "worker_pdk" in r
        }
    )
    if jobs:
        lines += [
            "",
            "Not counted, because the worker's PDK was not shown to match the revision above: "
            + ", ".join(jobs)
            + ".",
        ]
    refused = [deck for deck, (_, b) in hashes.items() if b.startswith("no report")]
    if refused:
        lines += [
            "",
            "Submission returned no report, so these corners are missing: "
            + ", ".join(refused)
            + ".",
        ]
    valid = {kind: [r for r in rows if "values" in r] for kind, rows in results.items()}
    lines += [
        "",
        "## Terminal peaks",
        "",
        (
            "Maximum absolute V per pair. DC includes both neighbour patterns before formation and all "
            "three filament resistances afterwards. Transient columns include read, idle and the edges. "
            "Supply loss takes the stock-diode benches only; lossbs and lossbc, each with one "
            "parameter of the selected MID well diode changed, are sensitivity measurements in "
            "their own columns, and lossbp is the stock card with that well held short of the "
            "card's charge step. The stock-tolerance columns are the stock card unchanged, with "
            "only the solver's convergence tolerances relaxed so the transient crosses that step; "
            "they are the stock card where it completes at the default tolerance to within the "
            "tolerance, and provisional elsewhere. The last two columns give the largest reading of "
            "the formed-bit benches and that corner. It does not stand for the stock card where "
            "that card stops and no tolerance bench completes. "
            "A dash means no complete measurement."
        ),
        "",
    ]
    columns = peak_columns(results)
    stock = [
        c for c in columns
        if c[0] not in ("lossbs sensitivity", "lossbc sensitivity", f"{bench.HELD_KIND} held")
        and not c[0].endswith(" stock tolerance")
    ]
    lines.append(
        "| Device and pair | Screen V | "
        + " | ".join(c[0] for c in columns)
        + " | Peak corner | Formed-bit worst | Corner |"
    )
    lines.append("|---" * (len(columns) + 5) + "|")

    def worst(benches, prefix, name):
        return max(
            (
                (r["values"][prefix + name], corner(r))
                for kind in kinds
                if kind in benches
                for r in valid[kind]
            ),
            default=(-1, "—"),
        )

    for name, limit in limits.items():
        peaks = [worst(b, pre, name) for _, b, pre in columns]
        cells = " | ".join(f"{v:.6g}" if v >= 0 else "—" for v, _ in peaks)
        stock_peak = max(peaks[: len(stock)]) if stock else (-1, "—")
        # First-wins on a tie, so a tie reads as the stock bench.
        formed = max(
            (
                (v, f"{c} ({k})")
                for k in FORMED_BIT
                if k in kinds
                for v, c in [worst((k,), "", name)]
            ),
            key=lambda x: x[0],
            default=(-1, "—"),
        )
        lines.append(
            f"| {name} | {limit} | {cells} | {stock_peak[1]} | "
            + (f"{formed[0]:.6g}" if formed[0] >= 0 else "—")
            + f" | {formed[1] if formed[0] >= 0 else '—'} |"
        )
    lines += [
        "",
        "## Direction and supply transitions",
        "",
        (
            "Greatest reverse DS (rev) and DG (gdrev) on asymmetric devices (4 V screen), "
            "forward junction voltage per MOS "
            "(larger of DB and SB, no qualified limit), pin load and read probes. Each column gives "
            "the peak followed by its corner. See the method for timing."
        ),
        "",
        (
            "Loss is with intact cells, lossf with 21 formed peers and lossb with "
            "the addressed bit formed too. lossbs repeats lossb with fcs added to the "
            "selected MID well diode and lossbc without its sidewall depletion capacitance; "
            "lossbp keeps the stock card and holds that well short of the card's charge step; "
            "incomplete lossb corners stay in the ledger."
        ),
        "",
        "| Metric | " + " | ".join(kinds) + " |",
        "|---" * (len(kinds) + 1) + "|",
    ]
    probes = {
        k
        for rows in valid.values()
        for r in rows
        for k in r["values"]
        if k.endswith(("rev", "fwd"))
    }
    for name in [
        *sorted(probes),
        "peak",
        "program",
        "read_current",
        "idle",
        "float",
        "pl_float",
        "pl_off",
        "wl_off",
        "blmax",
        "inhmax",
        "blsensemax",
        "inhsensemax",
    ]:
        scale, unit = (
            (1e6, "µA")
            if name in ("peak", "program", "read_current", "idle")
            else (1, "V")
        )
        cells = []
        for kind in kinds:
            data = [
                (r["values"][name] * scale, corner(r))
                for r in valid[kind]
                if name in r["values"]
            ]
            cells.append("{:.6g} ({})".format(*max(data)) if data else "—")
        lines.append(f"| {name} {unit} | " + " | ".join(cells) + " |")
    if "dc" in valid:
        lines += current_table(valid["dc"])
        lines += operating_points(valid["dc"])
        lines += breakdown_table(valid["dc"])
    lines += diagnostics_table(failures)
    if any(k in results for k in FORMED_BIT):
        lines += formed_bit_tables(results)
    lines += ledger(results)
    lines += [
        "",
        "## Input and report fingerprints",
        "",
        "Submitting host files in gf180mcuD/libs.tech/ngspice. The runner treats PDK paths as environment references.",
        "",
        "| Model | SHA-256 |",
        "|---|---|",
        *[f"| {name} | `{sha}` |" for name, sha in prov["models"].items()],
        "",
        (
            "The raw run is staged under the ignored `.work/<record-id>/<deck>/`. "
            "Hashes cover the generated body and the compressed harness report."
        ),
        "",
        "| Deck | body.spice SHA-256 | report.json.gz SHA-256 |",
        "|---|---|---|",
    ]
    lines += [f"| {deck} | `{a}` | `{b}` |" for deck, (a, b) in hashes.items()]
    return "\n".join(lines) + "\n"


def breakdown_table(rows):
    lines = [
        "",
        "## Before breakdown at 8.5 V, 85 °C",
        "",
        (
            "Cell loss includes CN above ground. Peer current is per cell, multiplied by 21 in the balance. "
            "Clamp is the residual after subtracting the well, selected and peer currents from the ballast current. "
            "Resistance is the operating-point drop divided by ballast current."
        ),
        "",
        (
            "| Process | VDD | Formed peers | Selected pA | Peer pA | Well pA | Clamp pA | Ballast pA | "
            "Switch kΩ | Limiter kΩ | Cell loss µV |"
        ),
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        if (r["vpp"], r["temp"]) != (8.5, 85):
            continue
        for index, count in ((0, 0), (4, 21)):
            prefix = f"s{index}_"
            m = {
                k[len(prefix) :]: v
                for k, v in r["values"].items()
                if k.startswith(prefix)
            }
            current = m["ball"]
            residual = current - m["well"] - m["bitpl"] - 21 * m["peerpl"]
            fields = [
                1e12 * x
                for x in (m["bitpl"], m["peerpl"], m["well"], residual, current)
            ]
            fields.extend(
                [
                    m[k] / current / 1000 if current else None
                    for k in ("seloss", "rloss")
                ]
            )
            fields.append((m["drop"] + m["cn"]) * 1e6)
            lines.append(
                f"| {r['process']} | {r['vdd']} | {count} | "
                + " | ".join("—" if x is None else f"{x:.6g}" for x in fields)
                + " |"
            )
    return lines


def diagnostics_table(failures):
    """Every incomplete corner of a landed report, with the engine's reason."""
    if not failures:
        return []
    lines = [
        "",
        "## Incomplete corners of landed reports",
        "",
        (
            "Each corner's first engine diagnostic, and the VDD/VPP supplies it "
            "stopped at, by temperature. The ledger keeps these corners as incomplete."
        ),
        "",
        "| Deck | Temperature °C | Diagnostic | VDD/VPP |",
        "|---|---:|---|---|",
    ]
    for deck, found in failures.items():
        groups = {}
        for (process, temp, vdd, vpp), text in found.items():
            groups.setdefault((temp, text), []).append(f"{vdd:g}/{vpp:g}")
        for (temp, text), supplies in sorted(groups.items()):
            lines.append(f"| {deck} | {temp} | {text} | {', '.join(supplies)} |")
    return lines


def formed_bit_tables(results):
    """The stock card, the sensitivity card and the bound on the formed-bit fall."""
    valid = {
        k: {key(r): r["values"] for r in results.get(k, []) if "values" in r}
        for k in FORMED_BIT
        if k in results
    }
    stock = valid.get("lossb", {})
    headings = [f"{FORMED_HEADING[k]} V" for k in FORMED_BIT]
    lines = [
        "",
        "## Formed-bit fall: stock card and sensitivity cards",
        "",
        (
            "`lossb` uses the stock `diode_nw2ps_06v0` card for the selected driver's MID well. "
            "At −40 °C it stops with a timestep error once that well's forward voltage "
            "reaches the sidewall capacitance's linearization point, where the card's charge "
            "steps. `lossbs` keeps the stock current and raises `fcs`; `lossbc` keeps the "
            "stock current and removes the sidewall depletion capacitance. Both are sensitivity "
            "measurements: the ordering of the cards' differential capacitances does not order "
            "their charge or the voltages in the coupled circuit. `lossbp` keeps the stock card "
            "and holds that well 2 mV short of the step, so it is a different circuit once the "
            "clamp acts. It is a sensitivity measurement too. `lossbt` and `lossbx` keep the "
            "stock card and the circuit and relax only the solver's convergence tolerances, so "
            "the transient crosses the step; where the stock card completes at the default "
            "tolerance they repeat it to within the tolerance, and elsewhere they are provisional."
        ),
        "",
        (
            "Selected MID well forward voltage, the largest over the twelve supply pairs "
            "with the pair it occurred at. The last column counts the stock card's "
            "complete corners among the twelve."
        ),
        "",
        "| Process °C | " + " | ".join(headings) + " | Stock card complete |",
        "|---" + "|---:" * len(headings) + "|---|",
    ]
    for process in corners.MOS_CORNERS:
        for temp in bench.GRID_TEMPS_C:
            if not any(r[1] == temp for rows in valid.values() for r in rows):
                continue
            cells = []
            for k in FORMED_BIT:
                if k not in valid:
                    cells.append("—")
                    continue
                data = max(
                    ((v["mwellfwd"], r) for r, v in valid[k].items() if r[:2] == (process, temp)),
                    key=lambda x: x[0],
                    default=None,
                )
                cells.append("—" if data is None else f"{data[0]:.6g} ({data[1][2]:g}/{data[1][3]:g})")
            complete = sum(r[:2] == (process, temp) for r in stock)
            cells.append(f"{complete} of 12" if "lossb" in valid else "not in this run")
            lines.append(f"| {process} {temp} | " + " | ".join(cells) + " |")
    if "lossb" not in valid:
        return lines
    lines += [
        "",
        (
            "Differences from the stock card over the corners where the stock card "
            "and the variant both complete. A difference is the variant less the stock "
            "card. Below, above and equal count the well's forward voltage, with the largest "
            "difference in each strict direction and its corner. The relative difference "
            "is taken over probes whose stock reading is at least 1 mV, or 1 µA for current probes."
        ),
        "",
        (
            "| Variant | Corners compared | Well forward below stock, all | Well forward above stock, all | "
            "Equal, all | Below stock, −40 °C | Above stock, −40 °C | Equal, −40 °C | "
            "Largest difference, any probe | Largest relative difference |"
        ),
        "|---|---:|---|---|---:|---|---|---:|---|---|",
    ]

    def span(group):
        """How many, and the largest amount with its corner."""
        if not group:
            return "0"
        worst = max(group, key=lambda d: abs(d[0]))
        return f"{len(group)}, up to {abs(worst[0]) * 1e3:.4g} mV ({corner_key(worst[2])})"

    def directions(group):
        return (
            span([d for d in group if d[0] < 0]),
            span([d for d in group if d[0] > 0]),
            str(sum(d[0] == 0 for d in group)),
        )

    for variant in FORMED_BIT[1:]:
        if variant not in valid:
            continue
        common = sorted(stock.keys() & valid[variant].keys())
        found = list(differences(stock, valid[variant], common))
        wells = [d for d in found if d[1] == "mwellfwd"]
        cold = [d for d in wells if d[2][1] == corners.TEMPS_C[0]]
        any_ = max(found, key=lambda d: abs(d[0]), default=None)
        relative = max(
            (d for d in found if abs(d[3]) >= (1e-6 if d[1] in CURRENT_PROBES else 1e-3)),
            key=lambda d: abs(d[0]) / abs(d[3]),
            default=None,
        )
        cells = [
            f"{len(common)}, {len(cold)} of them at {corners.TEMPS_C[0]:g} °C",
            *directions(wells),
            *directions(cold),
            "—" if any_ is None else f"{any_[0]:.4g} ({any_[1]}, {corner_key(any_[2])})",
            "—" if relative is None else f"{relative[0] / relative[3]:.4g} ({relative[1]}, {corner_key(relative[2])})",
        ]
        lines.append(f"| {variant} | " + " | ".join(cells) + " |")
    lines += [
        "",
        "The probes that differ most from the stock card, absolute difference first.",
        "",
        "| Variant | Probe | Corner | Stock card | Variant | Difference |",
        "|---|---|---|---:|---:|---:|",
    ]
    for variant in FORMED_BIT[1:]:
        if variant not in valid:
            continue
        common = sorted(stock.keys() & valid[variant].keys())
        top = sorted(
            (d for d in differences(stock, valid[variant], common) if d[0]),
            key=lambda d: -abs(d[0]),
        )[:8]
        for d in top:
            lines.append(
                f"| {variant} | {d[1]} | {corner_key(d[2])} | {d[3]:.6g} | {d[4]:.6g} | {d[0]:.4g} |"
            )
    return lines


def corner_key(r):
    return f"{r[0]} {r[1]:g} {r[2]:g} {r[3]:g}"


def differences(stock, variant, common):
    """``(variant − stock, probe, corner, stock, variant)`` where both have a reading."""
    return [
        (v[probe] - stock[r][probe], probe, r, stock[r][probe], v[probe])
        for r in common
        for v in (variant[r],)
        for probe in stock[r].keys() & v.keys()
    ]


def ledger(results):
    kinds = list(results)
    valid = {k: [r for r in rows if "values" in r] for k, rows in results.items()}
    if "lossb" in results:
        description = (
            "Loss test peak is the highest of the stock-diode sequences with complete "
            "measurements; the lossbs and lossbc sensitivity peaks, the lossbp peak and clamp "
            "current, and the selected MID well's forward voltage in each formed-bit bench have "
            "their own columns. DC losses are VPP − PL + CN with 0 and 21 formed peers. DC "
            "currents are the highest pre and post values across patterns. Pulse V is oxide "
            "voltage 1 µs after select begins. Peaks are macro VPP currents over the entire "
            "transient."
        )
    else:
        description = (
            ("DC losses are VPP − PL + CN with 0 and 21 formed peers. DC currents are the "
             "highest pre and post values across patterns. ") * ("dc" in results)
            + ("Pulse V is oxide voltage 1 µs after select begins. ") * ("tran" in results)
            + "Peaks are macro VPP currents over the entire transient."
            + (" The held bench's clamp current is the peak current through its clamp."
               * (bench.HELD_KIND in results))
        )
    lines = [
        "",
        "## Corner ledger",
        "",
        f"Status in {' / '.join(kinds)} order. " + description,
        "",
    ]
    header = ["Process °C VDD VPP", "Status"]
    if "dc" in results:
        header += ["Loss 0 µV", "Loss 21 µV", "DC pre µA", "DC post µA"]
    if "tran" in results:
        header += ["Pulse V", "Pulse peak µA"]
    if any(k in results for k in bench.STOCK_LOSS_KINDS):
        header += ["Loss test peak µA"]
    for k in (*bench.TOLERANCE_KINDS, *bench.SENSITIVITY_KINDS, bench.HELD_KIND):
        if k in results:
            header += [f"{k} peak µA"]
    if bench.HELD_KIND in results:
        header += ["mwhold µA"]
    for k in FORMED_BIT:
        if k in results:
            header += [f"mwellfwd {WELL_CARD[k]} V"]
    lines += ["| " + " | ".join(header) + " |", "|---" * len(header) + "|"]
    for group in zip(*(results[k] for k in kinds), strict=True):
        values = {k: r.get("values") for k, r in zip(kinds, group, strict=True)}
        loss = [
            values[k]["peak"]
            for k in bench.STOCK_LOSS_KINDS
            if values.get(k)
        ]
        fields = [corner(group[0]), " / ".join(r["status"] for r in group)]
        data = []
        if "dc" in results:
            dc = values["dc"]
            if dc:
                data += [(dc[f"s{i}_drop"] + dc[f"s{i}_cn"]) * 1e6 for i in (0, 4)]
                data += [
                    max(dc_total(dc, i) for i in indices) * 1e6
                    for indices in ((0, 4), (1, 2, 3, 5, 6, 7))
                ]
            else:
                data += [None] * 4
        if "tran" in results:
            pulse = values["tran"]
            data += [
                pulse["pulse"] if pulse else None,
                pulse["peak"] * 1e6 if pulse else None,
            ]
        if any(k in results for k in bench.STOCK_LOSS_KINDS):
            data.append(max(loss) * 1e6 if loss else None)
        for k in (*bench.TOLERANCE_KINDS, *bench.SENSITIVITY_KINDS, bench.HELD_KIND):
            if k in results:
                data.append(values[k]["peak"] * 1e6 if values.get(k) else None)
        if bench.HELD_KIND in results:
            data.append(values[bench.HELD_KIND]["mwhold"] * 1e6 if values.get(bench.HELD_KIND) else None)
        for k in FORMED_BIT:
            if k in results:
                data.append(values[k]["mwellfwd"] if values.get(k) else None)
        fields += ["—" if x is None else f"{x:.6g}" for x in data]
        lines.append("| " + " | ".join(fields) + " |")
    return lines


#: Published runs read beside this run: the stock card's complete corners and
#: the fcs card's grid. Each is re-graded as its own record graded it.
LANDED = {
    "lossb": "20261226-181922-78dff8a",
    "lossbs": "20261226-193113-0ec9916",
    "lossbc": "20261226-185040-1a6d61e",
}
HELD, FCS, CJSW, STOCK = bench.HELD_KIND, "lossbs", "lossbc", "lossb"
#: Direct evidence, the stock card under the relaxed tolerance, or neither.
DIRECT, TOLERANCE, UNRESOLVED = "direct", "tolerance", "unresolved"


def grid_corners():
    """Every planned corner of a bench, in ledger order."""
    return [
        (process, temp, vdd, vpp)
        for process in corners.MOS_CORNERS
        for temp in bench.GRID_TEMPS_C
        for vdd, vpp in bench.SUPPLIES
    ]


def screens(values, limits):
    """The screens of a reading dict: pairs against ``limits``, reverse pairs against 4 V."""
    found = {k: limit for k, limit in limits.items() if k in values}
    found |= {k: 4 for k in values if k.endswith(("rev", "gdrev"))}
    return found


def reconcile(stock, limits, tolerance=None):
    """The stock card's formed-bit fall over the grid, one row per planned corner.

    ``stock`` maps a corner to its readings at the default tolerance and
    ``tolerance`` maps a step-tolerance bench to ``{corner: readings}``. A
    corner is ``direct`` where the stock card completes at the default
    tolerance, ``tolerance`` where a stock-tolerance bench completes it, and
    ``unresolved`` where neither does: a modified card or a clamped well is
    not a reading of the stock card. A tolerance row carries the readings of
    the first tolerance bench that completes it, the benches that did and the
    largest difference between two of them over the probes they share.
    """
    tolerance = tolerance or {}
    rows = []
    for k in grid_corners():
        values = stock.get(k)
        if values is not None:
            over = [p for p, limit in screens(values, limits).items() if values[p] > limit]
            rows.append({"corner": k, "evidence": DIRECT, "values": values, "over": over})
            continue
        found = [(kind, readings[k]) for kind, readings in tolerance.items() if k in readings]
        if not found:
            rows.append({"corner": k, "evidence": UNRESOLVED})
            continue
        values = found[0][1]
        over = [p for p, limit in screens(values, limits).items() if values[p] > limit]
        rows.append({
            "corner": k,
            "evidence": TOLERANCE,
            "values": values,
            "over": over,
            "kinds": [kind for kind, _ in found],
            "agree": max(
                (
                    abs(a[p] - b[p])
                    for (_, a), (_, b) in itertools.combinations(found, 2)
                    for p in a.keys() & b.keys()
                ),
                default=0.0,
            ),
        })
    return rows


def readings(rows):
    """``{corner: readings}`` of the complete corners among ``rows``."""
    return {key(r): r["values"] for r in rows if "values" in r}


def landed_rows(repo_root):
    """``{kind: rows}`` of the landed reports in ``LANDED``, fetched from the store.

    Each report is graded as its own record graded it. ``klt artifact get``
    verifies every object. Nothing is uploaded or submitted.
    """
    out = {}
    for kind, run_id in LANDED.items():
        names = {"provenance.json"} | {
            f"{kind}-{p}/{n}"
            for p in corners.MOS_CORNERS
            for n in ("request.json", "report.json.gz")
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = evidence_store.fetch_run(
                HERE.name, run_id, repo_root, dest=Path(tmp) / run_id, names=names
            )
            provenance = json.loads((root / "provenance.json").read_text())
            rows = []
            for process in corners.MOS_CORNERS:
                d = root / f"{kind}-{process}"
                request = json.loads((d / "request.json").read_text())
                limits = staged_deck(process, kind, provenance)[2]
                result = report.read_report(d / "report.json.gz")
                rows += bench.grade(request, limits, result, provenance["backend"])
        out[kind] = rows
    return out


def limiting_pair(values, limits):
    """``(name, margin)`` of the screened pair with the least margin."""
    return min(
        ((p, limit - values[p]) for p, limit in screens(values, limits).items()),
        key=lambda x: x[1],
    )


def reconciled_render(prov, versions, limits, fcs, held, stock_rows, rows, tolerance=None, cjsw=None):
    """The record of the stock card's formed-bit fall: direct, tolerance or unresolved.

    ``rows`` comes from :func:`reconcile`. ``tolerance`` maps each tolerance
    bench to ``{corner: readings}``, read beside the fcs and cjsw cards.
    """
    tolerance = tolerance or {}
    cjsw_rows = readings(cjsw or [])
    direct = [r for r in rows if r["evidence"] == DIRECT]
    stepped = [r for r in rows if r["evidence"] == TOLERANCE]
    unresolved = [r for r in rows if r["evidence"] == UNRESOLVED]
    fcs_rows = readings(fcs)
    held_rows = readings(held)
    over = sum(bool(r["over"]) for r in direct)
    stepped_over = sum(bool(r["over"]) for r in stepped)
    kinds = [k for k in bench.TOLERANCE_KINDS if k in tolerance]
    relaxed = (
        " (" + "; ".join(f"`{k}` {bench.STEP_TOLERANCE[k]}" for k in kinds) + ")"
        if kinds else ", none of which this run contains"
    )
    lines = [
        f"# Formed-bit fall: stock card over the grid, with `{prov['run']}`",
        "",
        (
            "The stock `diode_nw2ps_06v0` card of the selected MID well stops with a timestep "
            "error at some cold corners in ngspice 47, at the sidewall capacitance's "
            "linearization point, where the card's charge steps. This record lists every corner "
            "of the 240-point grid as direct, where the stock card completes at the default "
            "tolerance; as step tolerance, where the same card and circuit complete with only "
            "the solver's convergence tolerances relaxed"
            + relaxed
            + "; or as unresolved. The fcs and cjsw cards and the held bench are shown beside "
            "each step-tolerance corner as sensitivity readings. Schematic voltage screens only; "
            "no yield or silicon rating claim."
        ),
        "",
        f"- Run by Loom agents for #925. The {'step-tolerance benches are' if kinds else 'held bench is'} run `{prov['run']}`, "
        f"dirty tree = {prov['dirty']}, ngspice {', '.join(versions) or 'not reported'}.",
        f"- Landed reports, re-graded: stock card `{STOCK}` in `{LANDED[STOCK]}`; "
        f"fcs card `{FCS}` in `{LANDED[FCS]}`; cjsw card `{CJSW}` in `{LANDED[CJSW]}`.",
        f"- gf180mcuD at open_pdks `{prov['revision']}`; `{prov['klt']}`, backend `{prov['backend']}`.",
        f"- [Generated bench](../run_experiment.py) SHA-256 `{prov['driver']}`. "
        "[Method](../README.md#the-formed-bit-supply-loss-at-40-c).",
        "",
        "## Coverage",
        "",
        "| Evidence | Corners | In screen | Over |",
        "|---|---:|---:|---:|",
        f"| Direct stock card | {len(direct)} | {len(direct) - over} | {over} |",
        f"| Stock card, step tolerance | {len(stepped)} | {len(stepped) - stepped_over} | {stepped_over} |",
        f"| Unresolved | {len(unresolved)} | — | — |",
        f"| **All planned** | {len(rows)} | "
        f"{len(direct) - over + len(stepped) - stepped_over} | {over + stepped_over} |",
        "",
        (
            f"Of {len(rows)} planned corners, {len(direct)} are direct, {len(stepped)} are "
            f"step tolerance and {len(unresolved)} are unresolved. The step-tolerance margins "
            "are provisional: they are the stock card's, read under a relaxed convergence "
            "tolerance whose effect on a completed corner the checks below measure."
        ),
        "",
        "## Terminal pairs over the stock card's corners",
        "",
        (
            "Every screened pair, the largest direct stock-card reading over the direct corners "
            "and the largest step-tolerance reading over the step-tolerance corners, each with "
            "the corner it occurred at. Margin is the screen less the larger of the two over "
            "the corners each kind of evidence covers; a pair without step-tolerance corners "
            "has no such reading. The unresolved corners, if any, are not covered."
        ),
        "",
        "| Pair | Screen V | Direct V | Corner | Step tolerance V | Corner | Margin V | Evidence |",
        "|---|---:|---:|---|---:|---|---:|---|",
    ]

    def worst(group, name):
        return max(
            ((r["values"][name], r["corner"]) for r in group if name in r.get("values", {})),
            key=lambda x: x[0],
            default=None,
        )

    for name, limit in limits.items():
        a, b = worst(direct, name), worst(stepped, name)
        found = [x for x in (a, b) if x]
        top = max(found, key=lambda x: x[0]) if found else None
        cells = [
            f"{limit:g}",
            f"{a[0]:.6g}" if a else "—",
            corner_key(a[1]) if a else "—",
            f"{b[0]:.6g}" if b else "—",
            corner_key(b[1]) if b else "—",
            f"{limit - top[0]:.4g}" if top else "—",
            (DIRECT if top is a else TOLERANCE) if top else "—",
        ]
        lines.append("| " + name + " | " + " | ".join(cells) + " |")
    lines += [
        "",
        "## Direction and junctions over the stock card's corners",
        "",
        (
            "Greatest reverse drain-to-source (`rev`) and gate-to-drain (`gdrev`) voltage on the "
            "drain-extended devices, the largest forward junction voltage per MOS and well "
            "(`fwd`, no qualified limit), and the pin-current and supply probes, each over the "
            "direct and the step-tolerance corners. Currents are in µA. "
            "Step-tolerance current readings are not resolved below the relaxed `abstol`."
        ),
        "",
        "| Probe | Direct | Corner | Step tolerance | Corner |",
        "|---|---:|---|---:|---|",
    ]
    probes = sorted({p for r in rows for p in r.get("values", {}) if p.endswith(("rev", "fwd"))})
    for name in [*probes, "peak", "float", "pl_float", "pl_off", "wl_off", "blmax", "inhmax"]:
        a, b = worst(direct, name), worst(stepped, name)
        scale = 1e6 if name in CURRENT_PROBES else 1
        lines.append(
            f"| {name} | " + " | ".join(
                [f"{a[0] * scale:.6g}" if a else "—", corner_key(a[1]) if a else "—",
                 f"{b[0] * scale:.6g}" if b else "—", corner_key(b[1]) if b else "—"]
            ) + " |"
        )
    wells = [
        ("Stock card", stock_rows),
        *((k, tolerance[k]) for k in kinds),
        ("fcs card", fcs_rows),
        ("cjsw card", cjsw_rows),
        ("Held", held_rows),
    ]
    heading = ["Process °C", *(f"{label} V" for label, _ in wells), "Clamp µA", "Stock unresolved"]
    lines += [
        "",
        "## The selected MID well's forward voltage",
        "",
        (
            "Reported apart from the screened pairs; it has no qualified limit. The largest over "
            "the twelve supply pairs with the pair it occurred at, on the corners each bench "
            "completes, and the held bench's peak clamp current."
        ),
        "",
        "| " + " | ".join(heading) + " |",
        "|---" + "|---:" * (len(heading) - 1) + "|",
    ]
    for process in corners.MOS_CORNERS:
        for temp in sorted(bench.GRID_TEMPS_C):
            cells = []
            for _, source in wells:
                data = max(
                    ((v["mwellfwd"], k) for k, v in source.items() if k[:2] == (process, temp)),
                    key=lambda x: x[0],
                    default=None,
                )
                cells.append("—" if data is None else f"{data[0]:.6g} ({data[1][2]:g}/{data[1][3]:g})")
            clamp = max(
                (v["mwhold"] * 1e6 for k, v in held_rows.items() if k[:2] == (process, temp)),
                default=None,
            )
            cells.append("—" if clamp is None else f"{clamp:.6g}")
            cells.append(str(sum(r["corner"][:2] == (process, temp) for r in unresolved)))
            lines.append(f"| {process} {temp:g} | " + " | ".join(cells) + " |")
    lines += tolerance_checks(limits, stock_rows, tolerance, fcs_rows, cjsw_rows, rows, stepped)
    if unresolved:
        lines += [
            "",
            "## Unresolved corners",
            "",
            (
                "Every corner without a completed stock-card transient at either tolerance. Each "
                "column pair is that bench's screened pair with the least margin and its reading. "
                "These are not stock-card results."
            ),
            "",
            "| Process °C VDD VPP | fcs limiting pair | fcs V | Held limiting pair | Held V | Clamp µA |",
            "|---|---|---:|---|---:|---:|",
        ]
        for r in unresolved:
            k = r["corner"]
            cells = [corner_key(k)]
            for source in (fcs_rows, held_rows):
                if k in source:
                    name = limiting_pair(source[k], limits)[0]
                    cells += [name, f"{source[k][name]:.6g}"]
                else:
                    cells += ["—", "—"]
            cells.append(f"{held_rows[k]['mwhold'] * 1e6:.6g}" if k in held_rows else "—")
            lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def voltages(a, b):
    """The voltage probes two readings share, in the first one's order."""
    return [p for p in a if p in b and p not in CURRENT_PROBES]


def tolerance_checks(limits, stock_rows, tolerance, fcs_rows, cjsw_rows, rows, stepped):
    """What the relaxed tolerance does, and where the stock card's step-tolerance reading sits."""
    kinds = [k for k in bench.TOLERANCE_KINDS if k in tolerance]
    lines = ["", "## Checks", "", "| Check | Corners | Result |", "|---|---:|---|"]
    pairs = list(itertools.combinations(kinds, 2))
    for a, b in pairs:
        common = sorted(tolerance[a].keys() & tolerance[b].keys())
        found = max(
            ((abs(tolerance[a][k][p] - tolerance[b][k][p]), p, k) for k in common for p in voltages(tolerance[a][k], tolerance[b][k])),
            key=lambda x: x[0],
            default=None,
        )
        lines.append(
            f"| Two tolerance pairs, `{a}` against `{b}` | {len(common)} | "
            + (
                "identical on every probe" if found and found[0] == 0
                else f"largest difference {found[0]:.6g} V, {found[1]} at {corner_key(found[2])}"
                if found else "—"
            )
            + " |"
        )
    # The tolerance's effect where the default-tolerance stock card completes.
    for k in kinds:
        common = sorted(stock_rows.keys() & tolerance[k].keys())
        found = max(
            ((abs(tolerance[k][c][p] - stock_rows[c][p]), p, c) for c in common for p in voltages(tolerance[k][c], stock_rows[c])),
            key=lambda x: x[0],
            default=None,
        )
        lines.append(
            f"| `{k}` against the direct stock card | {len(common)} | "
            + (
                f"largest difference {found[0]:.6g} V, {found[1]} at {corner_key(found[2])}"
                if found else "—"
            )
            + " |"
        )
    # Where the stock card stops: between the two sensitivity cards on the well?
    # Each corner's reading is that of the first bench that completed it.
    read = {r["corner"]: r["values"] for r in stepped}
    for name, source in (("fcs", fcs_rows), ("cjsw", cjsw_rows)):
        common = [k for k in read if k in source]
        below = sum(read[k]["mwellfwd"] < source[k]["mwellfwd"] for k in common)
        found = max(
            (
                (abs(read[k][p] - source[k][p]), p, k)
                for k in common
                for p in voltages(read[k], source[k])
            ),
            key=lambda x: x[0],
            default=None,
        )
        gap, at = max(
            ((source[k]["mwellfwd"] - read[k]["mwellfwd"], k) for k in common),
            key=lambda x: x[0],
            default=(None, None),
        )
        lines.append(
            f"| Step-tolerance well forward voltage below the {name} card | {len(common)} | "
            + f"{below}; "
            + (f"by at most {gap * 1e3:.4g} mV, at {corner_key(at)}; " if below else "")
            + (
                f"largest difference on any voltage probe {found[0]:.6g} V, {found[1]} at {corner_key(found[2])}"
                if found else "—"
            )
            + " |"
        )
    if stepped:
        heading = [
            "Process °C VDD VPP", "Limiting pair", "V", "Margin V",
            *(f"mwellfwd {k} V" for k in kinds),
            "mwellfwd fcs V", "mwellfwd cjsw V", "Tolerance pairs differ by",
        ]
        lines += [
            "",
            "## Step-tolerance corners",
            "",
            (
                "Every corner the stock card completes only under the relaxed tolerance. Each "
                "row gives that bench's screened pair with the least margin and its reading, its "
                "margin, the selected MID well's forward voltage under each tolerance pair and "
                "under the two sensitivity cards, and the largest difference between the "
                "tolerance pairs. These margins are provisional."
            ),
            "",
            "| " + " | ".join(heading) + " |",
            "|---|---|" + "---:|" * (len(heading) - 2),
        ]
        for r in stepped:
            k = r["corner"]
            name, margin = limiting_pair(r["values"], limits)
            cells = [
                corner_key(k), name, f"{r['values'][name]:.6g}", f"{margin:.4g}",
                *[
                    f"{tolerance[kind][k]['mwellfwd']:.6g}" if k in tolerance[kind] else "—"
                    for kind in kinds
                ],
                f"{fcs_rows[k]['mwellfwd']:.6g}" if k in fcs_rows else "—",
                f"{cjsw_rows[k]['mwellfwd']:.6g}" if k in cjsw_rows else "—",
                f"{r['agree']:.3g}" if len(r["kinds"]) > 1 else "—",
            ]
            lines.append("| " + " | ".join(cells) + " |")
    return lines


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Store raw files via the configured broker and write the record",
    )
    parser.add_argument(
        "--finalize-stopped",
        action="store_true",
        help="The driver has ended: count requests without a report as missing",
    )
    parser.add_argument(
        "--correction",
        action="store_true",
        help="Reduce a stored run again into records/<id>-corrected.md; the record stays",
    )
    parser.add_argument(
        "--reconcile",
        action="store_true",
        help=(
            "Reconcile this run's held bench with the landed stock and fcs reports into "
            "records/<id>-reconciled.md; the record stays"
        ),
    )
    args = parser.parse_args()
    if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]+", args.run_id):
        parser.error("expected a record ID")
    root = HERE / ".work" / args.run_id
    path = HERE / "records" / (args.run_id + ".md")
    repo_root = HERE.parents[1]
    if args.reconcile:
        if args.correction or args.finalize_stopped:
            parser.error("--reconcile takes no other reduction flag")
        if not path.is_file():
            parser.error(f"publish {path.name} before reconciling it")
        loaded = load(root) if (root / "provenance.json").is_file() else stored_run(args.run_id, repo_root)[0]
        prov, results, limits, versions, _, _ = loaded
        tolerance = {k: readings(results[k]) for k in bench.TOLERANCE_KINDS if k in results}
        if HELD not in results and not tolerance:
            parser.error(f"run {args.run_id} contains neither {HELD} nor a tolerance bench")
        landed = landed_rows(repo_root)
        stock = readings(landed[STOCK])
        content = reconciled_render(
            prov, versions, limits, landed[FCS], results.get(HELD, []), stock,
            reconcile(stock, limits, tolerance), tolerance=tolerance, cjsw=landed.get(CJSW),
        )
        output = path.with_name(f"{path.stem}-reconciled.md")
        if not args.publish:
            sys.stdout.write(content)
            print(f"Preview only; {output.name} is written by --publish", file=sys.stderr)
            return
        report.write_once(output, content)
        return
    if args.correction:
        note = (
            f"Corrected reduction of the stored data of [{args.run_id}]({path.name}), "
            "which is kept unchanged. No simulation was run.\n\n"
        )
        title, body = recover(args.run_id, repo_root).split("\n\n", 1)
        report.write_once(
            path.with_name(f"{args.run_id}-corrected.md"), f"{title}\n\n{note}{body}"
        )
        return
    if path.exists():
        parser.error(f"record already exists at {path}")
    manifest = evidence_store.manifest_path(repo_root, HERE.name, args.run_id)
    if manifest.is_file():
        # An earlier publication stored the run but did not finish the record.
        content = recover(args.run_id, repo_root)
    else:
        if args.finalize_stopped:
            finalize_stopped(root)
        content = render(*load(root))
        if args.publish:
            objects = evidence_store.publish_run(
                HERE.name, root.name, root, repo_root
            )
            content += stored_objects(manifest, repo_root, objects)
    if not args.publish:
        # Only --publish installs the append-only record.
        sys.stdout.write(content)
        print(f"Preview only; {path.name} is written by --publish", file=sys.stderr)
        return
    report.write_once(path, content)


def stored_objects(manifest, repo_root, objects):
    return (
        f"\n[Stored objects](../../../{manifest.relative_to(repo_root)})\n\n"
        "| Object | Bytes | SHA-256 |\n|---|---:|---|\n"
        + "".join(f"| {o['name']} | {o['size']} | `{o['sha256']}` |\n" for o in objects)
    )


def stored_run(run_id, repo_root):
    """A stored run's reduction and manifest entries, fetched by ``klt artifact get``.

    Each object's SHA-256 is verified. Nothing is uploaded or submitted.
    """
    manifest = evidence_store.manifest_path(repo_root, HERE.name, run_id)
    files = (
        "body.spice",
        "request.json",
        "report.json.gz",
        REPORT_DIGEST,
        bench.SUBMIT_ERROR,
    )
    names = {"provenance.json"} | {
        f"{kind}-{process}/{name}" for kind, process in decks() for name in files
    }
    with tempfile.TemporaryDirectory() as tmp:
        root = evidence_store.fetch_run(
            HERE.name, run_id, repo_root, dest=Path(tmp) / run_id, names=names
        )
        loaded = load(root)
    return loaded, json.loads(manifest.read_text())["entries"]


def recover(run_id, repo_root):
    """The record of an already stored run, from its manifest and stored inputs."""
    loaded, objects = stored_run(run_id, repo_root)
    content = render(*loaded)
    content += stored_objects(
        evidence_store.manifest_path(repo_root, HERE.name, run_id), repo_root, objects
    )
    return content


if __name__ == "__main__":
    main()
