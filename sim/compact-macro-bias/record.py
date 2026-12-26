"""Reduce one complete #925 campaign into an append-only Markdown record."""

import argparse
import itertools
import json
import os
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
    return itertools.product(bench.KINDS, corners.MOS_CORNERS)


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
    for kind, process in decks():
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


def load(root):
    provenance = read_provenance(root)
    waiting = [f"{k}-{p}" for k, p in decks() if outstanding(root / f"{k}-{p}")]
    if waiting:
        raise ValueError(
            f"no report yet for {', '.join(waiting)}. If the driver process has "
            "ended, rerun with --finalize-stopped to count them as missing."
        )
    results = {kind: [] for kind in bench.KINDS}
    versions, hashes = set(), {}
    for kind, process in decks():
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
    return provenance, results, limits, sorted(versions), hashes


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


def render(prov, results, limits, versions, hashes):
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
            "Supply loss takes the stock-diode benches only; lossbs, with one diode parameter changed, "
            "is a sensitivity measurement in its own column. The last column locates the largest "
            "stock-diode peak. A dash means no complete measurement."
        ),
        "",
        "| Device and pair | Screen V | DC pre | DC post | Pulse | Supply loss | lossbs sensitivity | Peak corner |",
        "|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for name, limit in limits.items():
        peaks = []
        for kinds, prefix in (
            (("dc",), "pre_"),
            (("dc",), "post_"),
            (("tran",), ""),
            (bench.STOCK_LOSS_KINDS, ""),
            (("lossbs",), ""),
        ):
            peaks.append(
                max(
                    (
                        (r["values"][prefix + name], corner(r))
                        for kind in kinds
                        for r in valid[kind]
                    ),
                    default=(-1, "—"),
                )
            )
        cells = " | ".join(f"{v:.6g}" if v >= 0 else "—" for v, _ in peaks)
        lines.append(f"| {name} | {limit} | {cells} | {max(peaks[:4])[1]} |")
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
            "selected MID well diode; incomplete lossb corners stay in the ledger."
        ),
        "",
        "| Metric | " + " | ".join(bench.KINDS) + " |",
        "|---" * (len(bench.KINDS) + 1) + "|",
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
        for kind in bench.KINDS:
            data = [
                (r["values"][name] * scale, corner(r))
                for r in valid[kind]
                if name in r["values"]
            ]
            cells.append("{:.6g} ({})".format(*max(data)) if data else "—")
        lines.append(f"| {name} {unit} | " + " | ".join(cells) + " |")
    lines += current_table(valid["dc"])
    lines += operating_points(valid["dc"])
    lines += [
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
    for r in valid["dc"]:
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
    lines += [
        "",
        "## Corner ledger",
        "",
        (
            "Status in DC / pulse / loss / lossf / lossb / lossbs order. Loss test peak is the highest "
            "of the stock-diode sequences (loss, lossf, lossb) with complete measurements; "
            "the lossbs sensitivity peak has its own column. DC losses are VPP − PL + CN with 0 and 21 formed peers. "
            "DC currents are the highest pre and post values across patterns. Pulse V is oxide voltage "
            "1 µs after select begins. Peaks are macro VPP currents over the entire transient."
        ),
        "",
        (
            "| Process °C VDD VPP | Status | Loss 0 µV | Loss 21 µV | DC pre µA | DC post µA | "
            "Pulse V | Pulse peak µA | Loss test peak µA | lossbs sensitivity µA |"
        ),
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for group in zip(*(results[k] for k in bench.KINDS), strict=True):
        values = {k: r.get("values") for k, r in zip(bench.KINDS, group, strict=True)}
        dc, pulse, sensitivity = (values[k] for k in ("dc", "tran", "lossbs"))
        loss = [values[k]["peak"] for k in bench.STOCK_LOSS_KINDS if values[k]]
        fields = [corner(group[0]), " / ".join(r["status"] for r in group)]
        data = []
        if dc:
            data += [(dc[f"s{i}_drop"] + dc[f"s{i}_cn"]) * 1e6 for i in (0, 4)]
            data += [
                max(dc_total(dc, i) for i in indices) * 1e6
                for indices in ((0, 4), (1, 2, 3, 5, 6, 7))
            ]
        else:
            data += [None] * 4
        data += [
            pulse["pulse"] if pulse else None,
            pulse["peak"] * 1e6 if pulse else None,
            max(loss) * 1e6 if loss else None,
            sensitivity["peak"] * 1e6 if sensitivity else None,
        ]
        fields += ["—" if x is None else f"{x:.6g}" for x in data]
        lines.append("| " + " | ".join(fields) + " |")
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
    args = parser.parse_args()
    if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]+", args.run_id):
        parser.error("expected a record ID")
    root = HERE / ".work" / args.run_id
    path = HERE / "records" / (args.run_id + ".md")
    if path.exists():
        parser.error(f"record already exists at {path}")
    repo_root = HERE.parents[1]
    manifest = evidence_store.manifest_path(repo_root, HERE.name, args.run_id)
    if manifest.is_file():
        # An earlier publication stored the run but did not finish the record.
        content = recover(args.run_id, repo_root)
    else:
        if args.finalize_stopped:
            finalize_stopped(root)
        content = render(*load(root))
        if not args.publish:
            # A record names archived evidence, so a preview installs nothing.
            sys.stdout.write(content)
            print(f"Preview only; {path.name} is written by --publish", file=sys.stderr)
            return
        objects = evidence_store.publish_run(HERE.name, root.name, root, repo_root)
        content += stored_objects(manifest, repo_root, objects)
    write_record(path, content)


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


def write_record(path, content):
    """Install the whole record or none of it, never over an existing one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        draft = Path(tmp) / path.name
        draft.write_text(content)
        os.link(draft, path)


if __name__ == "__main__":
    main()
