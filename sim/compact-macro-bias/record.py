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
        return [k for k in bench.KINDS if k != "lossbc"]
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
        body, request, _ = bench.deck(
            process, kind, provenance["variant_dir"], provenance["backend"]
        )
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
        body, request, limits = bench.deck(
            process, kind, provenance["variant_dir"], provenance["backend"]
        )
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
FORMED_BIT = ("lossb", "lossbs", "lossbc")
#: Probes read in amperes; the others compared between the cards are volts.
CURRENT_PROBES = ("peak", "program", "read_current", "idle")
WELL_CARD = {"lossb": "stock", "lossbs": "fcs", "lossbc": "cjsw"}
COLUMN_LABEL = {
    "dc": "DC", "tran": "Pulse", "loss": "Loss", "lossf": "lossf",
    "lossb": "lossb", "lossbs": "lossbs", "lossbc": "lossbc",
}


def peak_columns(results):
    """The peak columns a record shows: ``(label, benches, prefix)``."""
    columns = [
        ("DC pre", ("dc",), "pre_"),
        ("DC post", ("dc",), "post_"),
        ("Pulse", ("tran",), ""),
        ("Supply loss", bench.STOCK_LOSS_KINDS, ""),
        ("lossbs sensitivity", ("lossbs",), ""),
        ("lossbc sensitivity", ("lossbc",), ""),
    ]
    return [c for c in columns if any(k in results for k in c[1])]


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
            "- Each bench crosses typical, ff, ss, fs, sf with −40, 27, 85, 125 °C, "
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
            "their own columns. The last two columns give the largest reading of the formed-bit "
            "benches and that corner. It does not stand for the stock card where that card stops. "
            "A dash means no complete measurement."
        ),
        "",
    ]
    columns = peak_columns(results)
    stock = [c for c in columns if c[0] not in ("lossbs sensitivity", "lossbc sensitivity")]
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
    lines = [
        "",
        "## Formed-bit fall: stock card and sensitivity cards",
        "",
        (
            "`lossb` uses the stock `diode_nw2ps_06v0` card for the selected driver's MID well. "
            "At −40 °C it can stop with a timestep error once that well's forward voltage "
            "reaches the sidewall capacitance's linearization point. `lossbs` keeps the "
            "stock current and raises `fcs`; `lossbc` keeps the stock current and removes "
            "the sidewall depletion capacitance. Both are sensitivity measurements. Neither "
            "bounds the stock card: the ordering of the cards' differential capacitances does "
            "not order their charge or the voltages in the coupled circuit. Where the stock "
            "card stops, its stress is unresolved."
        ),
        "",
        (
            "Selected MID well forward voltage, the largest over the twelve supply pairs "
            "with the pair it occurred at. The last column counts the stock card's "
            "complete corners among the twelve."
        ),
        "",
        "| Process °C | Stock card V | fcs sensitivity V | cjsw sensitivity V | Stock card complete |",
        "|---|---:|---:|---:|---:|",
    ]
    for process in corners.MOS_CORNERS:
        for temp in (*corners.TEMPS_C[:1], 27, 85, 125):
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
    lines = [
        "",
        "## Corner ledger",
        "",
        (
            f"Status in {' / '.join(kinds)} order. "
            + (
                "Loss test peak is the highest of the stock-diode sequences with complete "
                "measurements; the lossbs sensitivity peak, the lossbc sensitivity peak and the "
                "selected MID well's forward voltage in each formed-bit bench have their own columns. "
                "DC losses are VPP − PL + CN with 0 and 21 formed peers. DC currents are the "
                "highest pre and post values across patterns. Pulse V is oxide voltage 1 µs after "
                "select begins. Peaks are macro VPP currents over the entire transient."
                if "lossb" in results
                else "DC losses are VPP − PL + CN with 0 and 21 formed peers. DC currents are the "
                "highest pre and post values across patterns. Pulse V is oxide voltage 1 µs after "
                "select begins. Peaks are macro VPP currents over the entire transient."
            )
        ),
        "",
    ]
    header = ["Process °C VDD VPP", "Status"]
    if "dc" in results:
        header += ["Loss 0 µV", "Loss 21 µV", "DC pre µA", "DC post µA"]
    if "tran" in results:
        header += ["Pulse V", "Pulse peak µA"]
    if any(k in results for k in bench.STOCK_LOSS_KINDS):
        header += ["Loss test peak µA"]
    for k in ("lossbs", "lossbc"):
        if k in results:
            header += [f"{k} peak µA"]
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
        for k in ("lossbs", "lossbc"):
            if k in results:
                data.append(values[k]["peak"] * 1e6 if values.get(k) else None)
        for k in FORMED_BIT:
            if k in results:
                data.append(values[k]["mwellfwd"] if values.get(k) else None)
        fields += ["—" if x is None else f"{x:.6g}" for x in data]
        lines.append("| " + " | ".join(fields) + " |")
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
    args = parser.parse_args()
    if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]+", args.run_id):
        parser.error("expected a record ID")
    root = HERE / ".work" / args.run_id
    path = HERE / "records" / (args.run_id + ".md")
    repo_root = HERE.parents[1]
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


def recover(run_id, repo_root):
    """The record of an already stored run, from its manifest and stored inputs.

    ``klt artifact get`` verifies each object's SHA-256. Nothing is uploaded
    or submitted.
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
        content = render(*load(root))
    objects = json.loads(manifest.read_text())["entries"]
    return content + stored_objects(manifest, repo_root, objects)


if __name__ == "__main__":
    main()
