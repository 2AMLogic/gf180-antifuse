"""Reduce one #928 campaign into an append-only Markdown record."""

import argparse
import hashlib
import json
import math
import re
import sys
import zlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import corners, deck_runner, evidence_store, klt, pdk, report
from harness.modload import load_module

bench = load_module(HERE / "run_experiment.py", "compact_read_driver")
#: The driver writes this after a report is completely saved.
REPORT_DIGEST = "report.json.sha256"
#: The saved report. A stop during the save can leave it without its digest, or truncated.
REPORT = "report.json.gz"
#: klt's own copy. A stop between klt exiting and the driver's save leaves only this one.
RAW_REPORT = ".work/report.json"
#: Marks a saved report that could not be read, in the record's hash table.
UNREADABLE = "unreadable"
#: klt's records of the request it submitted: a single job's receipt, and the
#: completion record of a multi-job run.
RECEIPT = ".work/batch-receipt.json"
COMPLETION = ".work/batch-complete.json"
#: Marks, in the hash table, a report that nothing ties to the planned request.
UNBOUND = "request not established"
#: The assumed oxide model (design/breakdown/breakdown_params.spice), read at
#: render time so the record quotes the file, not a copy of it; its sha256 is
#: not in the driver's provenance, so the record names the constants it used.
PARAMS = bench.REPO_ROOT / "design" / "breakdown" / "breakdown_params.spice"
#: Read disturb is stated over ten years of continuous reading at the read
#: voltage, and over the protocol's 10 ms per full array read repeated 1e6 times.
TEN_YEARS_S = 10 * 365.25 * 86400
READS = 1_000_000
ARRAY_READ_S = 10e-3
#: The read-disturb voltage bound: the clamp follower's gate, VCLAMP = VDD / 2,
#: at the highest supply. The sense input, and so the bit line, is its source.
V_READ_BOUND = max(v for v, _ in bench.READ_SUPPLIES) / 2
#: The campaign a run without the formed-peer ``read`` bench supplements.
BASE_RECORD = "20261227-201923-5ab9ce7"


def params():
    """``breakdown_params.spice`` as ``{name: (value, provenance)}``."""
    out = {}
    text = PARAMS.read_text()
    for line in text.splitlines():
        m = re.match(r"^\* @param (\w+) unit=\S+ provenance=(\w+) -- (.*)$", line)
        if m:
            out[m[1]] = [None, m[2]]
    for line in text.splitlines():
        m = re.match(r"^\.param (\w+) = (\S+)$", line)
        if m and m[1] in out:
            out[m[1]][0] = float(m[2])
    return {k: tuple(v) for k, v in out.items()}


def damage_rate(v_ox, p):
    """E-model damage per second at oxide voltage ``v_ox``, the disturb bench's rate."""
    e = v_ox / p["c1_bd_tox"][0]
    return math.exp(min(p["bd_gam"][0] * (e - p["bd_ebd"][0]), p["bd_num_xmax"][0])) / p["bd_tref"][0]


def read_provenance(root):
    provenance = json.loads((root / "provenance.json").read_text())
    if provenance["run"] != root.name or provenance["driver"] != deck_runner.sha256(Path(bench.__file__)):
        raise ValueError("Run ID or driver changed since submission")
    for name, sha in provenance["netlists"].items():
        if deck_runner.sha256(bench.NETLIST_DIR / name) != sha:
            raise ValueError(f"{name} changed since submission")
    return provenance


#: The record grades as the driver does (``run_experiment.decode``).
decode = bench.decode


def diagnostics(result):
    """``{corner key: [codes]}`` for every corner with an engine warning or error."""
    out = {}
    for c in result["corners"]:
        codes = [
            f"{d.get('code')} ({d.get('severity')})" for d in c.get("diagnostics") or []
            if d.get("severity") in ("warning", "error")
        ]
        if c["status"] != "pass" or codes:
            supply = c["supply_v"]
            out[(c["process"], c["temperature_c"], supply["vdd"], supply["vamp"])] = codes or [c["status"]]
    return out


def decks(provenance):
    """``(name, kind, process, point)`` of every deck the run planned."""
    out = [(f"{kind}-{process}", kind, process, None) for kind in provenance["benches"] for process in corners.MOS_CORNERS]
    if provenance.get("mc"):
        out += [(f"dist-{point[0]}-mc{i}", "dist", point[0], point)
                for i, point in enumerate(bench.MC_POINTS)]
    return out


def finalize_stopped(root, provenance, paths):
    """The driver has ended: complete each deck's staging and note why a deck has no report.

    Staged files are kept as they are (``load`` checks them against the deck);
    only the missing ones are written. A saved report is left for ``load`` to
    read, with or without its digest, and so is klt's own copy.
    """
    for name, kind, process, point in decks(provenance):
        d = root / name
        if (d / REPORT).is_file() or (d / bench.SUBMIT_ERROR).is_file():
            continue
        if (d / RAW_REPORT).is_file():
            continue
        staged = (d / "request.json").is_file()
        if not staged:
            body, request, _ = bench.deck(process, kind, provenance["variant_dir"], provenance["backend"],
                                          provenance["temperatures_c"], point, mc=point is not None)
            files = {f"{sub}.spice": (bench.NETLIST_DIR / f"{sub}.spice").read_text() for sub in bench.NETLISTS}
            files.update({"body.spice": body, "request.json": json.dumps(request, indent=2)})
            for filename, text in files.items():
                if not (d / filename).exists():
                    report.write_once(d / filename, text)
        if (d / ".work").exists():
            why = "the driver ended after launching this request; no report was saved (klt output, if any, is kept in .work)"
        elif staged:
            why = "the driver ended with this request staged and no report saved; whether it was sent is not recorded"
        else:
            why = "the driver ended before this request was sent"
        report.write_once(d / bench.SUBMIT_ERROR, json.dumps({"error": None, "diagnostic": why}, indent=2))


def read_deck_report(d, stopped, bound):
    """``(report, path read, status, note)`` of one deck's saved results.

    The driver's compressed copy comes first. A stopped run also reads klt's own
    copy, and takes the first of the two that ``bound`` (``report -> bool``)
    ties to the planned request; the caller holds it to the same identity,
    backend and worker checks. If neither is tied to it, the first readable one
    stands. With no usable report, ``status`` and ``note`` say what the record
    lists instead.
    """
    saved, raw = d / REPORT, d / RAW_REPORT
    if not stopped:   # the driver may still be writing: anything unreadable is an error
        return report.read_report(saved), saved, None, None
    first, unread = None, []
    for path in (saved, raw):
        if not path.is_file():
            continue
        try:
            result = report.read_report(path)
        except (OSError, EOFError, ValueError, zlib.error):
            result = None
        if isinstance(result, dict) and klt.error_of(result):
            note = f"klt reported an error; {path.relative_to(d)} {deck_runner.sha256(path)}"
            first = first or (None, None, "missing", note)
        elif isinstance(result, dict) and "environment" in result and "corners" in result:
            if bound(result):
                return result, path, None, None
            first = first or (result, path, None, None)
        else:
            unread.append(f"{path.relative_to(d)} {deck_runner.sha256(path)}")
    if first:
        return first
    if unread:
        return None, None, "unverified", "; ".join([UNREADABLE, *unread])
    return None, None, "missing", "no report"


def check_netlist_closure(env, expected, name):
    """Raise unless klt's include closure holds the sense netlists this run submitted.

    ``env["netlist_sha256"]`` covers ``body.spice``, which only names the three
    included files; their contents are identified by the closure's digests. klt
    leaves ``path`` null for a file outside the repository, so the digests are
    matched without names: the included files are subcircuit definitions, and
    any set holding all three digests is the same circuit.
    """
    found = {e.get("sha256") for e in env.get("netlist_closure") or []}
    for filename, sha in expected.items():
        if sha not in found:
            raise ValueError(f"{name}: the report's include closure does not show the submitted {filename}")


def canonical_sha256(document):
    text = json.dumps(document, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def submitted_digests(request):
    """``(receipt, completion record)`` digests klt records for ``request``.

    Both mirror klt's own canonical forms (``sim_batch_shards``): the receipt
    drops the ``batch`` fields that only pace a submission, and the completion
    record every field that only says where and for how long a corner runs.
    """
    batch = {k: v for k, v in request.get("batch", {}).items()
             if k not in ("capacity_wait_s", "max_concurrent_jobs")}
    receipt = {k: v for k, v in request.items() if k != "batch"} | ({"batch": batch} if batch else {})
    completion = {k: v for k, v in request.items() if k not in ("backend", "batch", "remote")}
    options = {k: v for k, v in completion.pop("options", {}).items()
               if k not in ("fail_fast_probe", "keep_artifacts", "max_workers", "mem_per_worker_mb",
                            "progress_interval_s", "resume", "timeout_s", "wall_clock_budget_s")}
    if options:
        completion["options"] = options
    return canonical_sha256(receipt), canonical_sha256(completion)


def request_established(d, request, env):
    """Whether klt's own record ties this report to the planned ``request``.

    A report names its netlist and its batch jobs but not the analysis,
    measurements or Monte Carlo settings it ran, and the staged
    ``request.json`` only says what was meant to be sent. klt's receipt (or
    completion record) holds the digest of what it did send, against the job
    ids. Both must match. A local report has no such record.
    """
    jobs = set(klt.remote_job_ids([env.get("remote")]))
    if not jobs:
        return False
    receipt_sha, completion_sha = submitted_digests(request)
    for filename, digest in ((RECEIPT, receipt_sha), (COMPLETION, completion_sha)):
        try:
            record = json.loads((d / filename).read_text())
            recorded = ({record["job_id"]} if filename == RECEIPT
                        else set(klt.remote_job_ids([record["remote"]])))
            if record["request_sha256"] == digest and recorded == jobs:
                return True
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return False


def load(root, paths, stopped=False):
    provenance = read_provenance(root)
    if stopped:
        finalize_stopped(root, provenance, paths)
    results = {kind: [] for kind in provenance["benches"]}
    mc = {}
    versions, hashes, warnings = set(), {}, {}
    for name, kind, process, point in decks(provenance):
        d = root / name
        body, request, limits = bench.deck(process, kind, provenance["variant_dir"], provenance["backend"],
                                           provenance["temperatures_c"], point, mc=point is not None)
        if not (d / "request.json").is_file() or not (d / "body.spice").is_file():
            raise ValueError(f"no deck staged for {name}")
        for sub in bench.NETLISTS:
            if (d / f"{sub}.spice").read_text() != (bench.NETLIST_DIR / f"{sub}.spice").read_text():
                raise ValueError(f"{name}: staged {sub} differs from the committed netlist")
        if (d / "body.spice").read_text() != body or json.loads((d / "request.json").read_text()) != request:
            raise ValueError(f"{name} deck changed")
        failure = d / bench.SUBMIT_ERROR
        marker = f"{failure.name} {deck_runner.sha256(failure)}" if failure.is_file() else None
        # The driver writes its marker when it cannot parse klt's output, which
        # says nothing about klt's on-disk report: a stopped run still reads it.
        if marker and not (d / REPORT).is_file() and not (stopped and (d / RAW_REPORT).is_file()):
            result, source, status, note = None, None, "missing", "no report"
        else:
            result, source, status, note = read_deck_report(
                d, stopped, lambda r: request_established(d, request, r["environment"]))
        if result is None:
            note = f"{note}; {marker}" if marker else note
            hashes[name] = (deck_runner.sha256(d / "body.spice"), note)
            empty = {"corners": []}
            rows = (decode if point is None else bench.mc_rows)(request, limits, empty, provenance["backend"])
            for r in rows:
                r["status"] = status
            if point is None:
                results[kind].extend(rows)
            else:
                mc[name] = rows
            continue
        env = result["environment"]
        sha = deck_runner.sha256(source)
        # Name the copy that was read when it is not the driver's save.
        read = sha if source.name == REPORT else f"{sha} {RAW_REPORT}"
        note = f"{read}; {marker}" if marker else read
        grade = decode if point is None else bench.mc_rows
        fingerprint = deck_runner.sha256(d / "body.spice")
        # Settle whose request a report answers before looking at its circuit or
        # decoding it: another request's report may be of another deck entirely.
        if request_established(d, request, env):
            if env["backend"]["resolved"] != provenance["backend"] or env.get("netlist_closure_error"):
                raise ValueError(f"{name} backend mismatch or unresolved PDK include")
            if env["netlist_sha256"] != fingerprint:
                raise ValueError(f"{name} netlist hash mismatch")
            check_netlist_closure(env, provenance["netlists"], name)
            rows = grade(request, limits, result, provenance["backend"])
            if env.get("engine_version"):
                versions.add(env["engine_version"])
            found = diagnostics(result)
            if found:
                warnings[name] = found
        else:
            # Planned rows stay counted; nothing is read from the report.
            rows = bench.bench.unverified(grade(request, limits, {"corners": []}, provenance["backend"]), UNBOUND)
            note = f"{UNBOUND}; {note}"
        hashes[name] = (fingerprint, note)
        if point is None:
            results[kind].extend(rows)
        else:
            mc[name] = rows
    return provenance, results, mc, sorted(versions), hashes, warnings


def key(row):
    return row["process"], row["temp"], row["vdd"], row["vpp"]


def corner(row):
    return f"{row['process']} {row['temp']:g} °C {row['vdd']:g}/{row['vpp']:g} V"


def graded(rows):
    """Rows with readings: in margin or not, a measured violation is a measurement."""
    return [r for r in rows if r.get("values")]


def extrema(rows, name, select=lambda r: True):
    """``(min row, max row)`` of ``name`` over the rows ``select`` accepts."""
    vals = [(r["values"][name], r) for r in rows if select(r) and name in r.get("values", {})]
    if not vals:
        return None, None
    return min(vals, key=lambda x: x[0])[1], max(vals, key=lambda x: x[0])[1]


def magnitudes(rows, name):
    """``(smallest-|value| row, largest-|value| row)``: a current's sign is the monitor's convention."""
    vals = [(abs(r["values"][name]), r) for r in rows]
    return min(vals, key=lambda x: x[0])[1], max(vals, key=lambda x: x[0])[1]


#: Below this, a reading is the solver's noise on a node that is at zero.
NOISE = 1e-11
#: The same for a current, in amperes: the intact bit leaks a few pA when cold.
CURRENT_NOISE = 1e-13


def fmt(x, digits=4):
    if x is None:
        return "—"
    if abs(x) < NOISE:
        return "0"
    return f"{x:.{digits}g}"


def fmt_a(x):
    if x is None:
        return "—"
    x = abs(x)
    if x < CURRENT_NOISE:
        return "0"
    if x < 1e-9:
        return f"{x * 1e12:.4g} pA"
    if x < 1e-6:
        return f"{x * 1e9:.4g} nA"
    return f"{x * 1e6:.4g} µA"


def fmt_t(x):
    return "—" if x is None else f"{x * 1e6:.4g} µs"


def fmt_d(x):
    """A damage figure: never rounded to zero unless it is zero."""
    return "—" if x is None else ("0" if x == 0 else f"{x:.3g}")


def status_counts(rows):
    out = {}
    for r in rows:
        out[r["status"]] = out.get(r["status"], 0) + 1
    return out


def counts_line(rows):
    c = status_counts(rows)
    parts = [f"{n} {s}" for s, n in sorted(c.items())]
    return f"{len(rows)} planned: " + ", ".join(parts) if rows else "not run"


def sigma_to_r(sigma):
    return bench.RF_MEDIAN * math.exp(bench.LN_SIGMA * sigma)


def phi(x):
    """Standard normal CDF."""
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


#: What a completed analysis establishes, and what it adds to earlier records.
CLAIMS = {
    "dist": "the trip point clears the 3.75σ filament tail and the unprogrammed leakage",
    "mc": "every mismatch sample at the three Monte Carlo points keeps the 3.75σ tail and the leakage clear of the trip",
    "read": "a post-program word with formed peers reads correctly within 15 µs with the reference already conditioned",
    "read-intact": "a word with intact peers reads correctly within 15 µs with the reference already conditioned",
    "read-cold": "the first read from powered idle of an intact word returns it within 15 µs, as does the next",
    "read-cold-tail": "the first read from powered idle of a 3.75σ bit among intact peers returns it within 15 µs, as does the next",
}
ADDS = {
    "dist": "the DC sweep with the current at the trip",
    "mc": "the mismatch Monte Carlo",
    "read": "the formed-peer read sequence",
    "read-intact": "the intact-peer read timing",
    "read-cold": "the first-read timing from powered idle",
    "read-cold-tail": "the first read of a tail bit from powered idle",
}


def ratio_limit(t):
    return f"×{fmt(bench.T_RD_LIMIT / t, 3)}" if t > 0 else "—"


def render(provenance, results, mc, versions, hashes, warnings, p):
    dist = results.get("dist", [])
    reads = {kind: results[kind] for kind in ("read", "read-intact") if results.get(kind)}
    colds = {kind: results[kind] for kind in bench.COLD_KINDS if results.get(kind)}
    read = [r for rows in [*reads.values(), *colds.values()] for r in rows]
    out = [f"# Compact macro read record {provenance['run']}", ""]
    # The plan is the run's own: a temperature subset plans a smaller grid.
    temps = sorted(provenance["temperatures_c"])
    full_grid = set(temps) == set(bench.GRID_TEMPS_C)
    tested = ", ".join(f"{t:g}" for t in temps) + " °C"
    grid = 5 * len(temps) * len(bench.READ_SUPPLIES)
    samples = [x for rows in mc.values() for x in rows]

    def done(rows, planned):
        return len(rows) == planned and all(x["status"] == "pass" for x in rows)

    # The claim and the supersession follow from the analyses this run
    # completed: a bench's whole grid, or every Monte Carlo sample, in margin.
    completed = [kind for kind in provenance["benches"] if done(results.get(kind, []), grid)]
    if provenance.get("mc") and done(samples, len(bench.MC_POINTS) * bench.MC_N):
        completed.append("mc")
    complete = len(completed) == len(provenance["benches"]) + bool(provenance.get("mc"))
    if not complete:
        passed = sum(x["status"] == "pass" for rows in [*(results.get(k, []) for k in provenance["benches"]), samples]
                     for x in rows)
        out += [f"**Verdict: not established.** {passed} planned corners and samples of this run are verified in "
                "margin, which is not everything it planned. Only the analyses the claim below lists completed.", ""]
    claims = [CLAIMS[name] for name in CLAIMS if name in completed and name != "mc"]
    # The Monte Carlo points have their own temperatures, whatever the grid's.
    mc_temps = ", ".join(f"{t:g}" for t in sorted({point[1] for point in bench.MC_POINTS})) + " °C"
    subject = ("the 22-bit sense path of `design/compact_macro/compact_sense*.sch` reading the compact macro's "
               "Candidate 1 cell under the PROPOSED read bias")
    sentences = []
    if claims:
        scope = "Over PVT, on" if full_grid else f"At {tested} only, not the full temperature grid, on"
        sentences.append(f"{scope} {subject}: {'; '.join(claims)}.")
    if "mc" in completed:
        lead = "Separately, at" if claims else f"On {subject}, at"
        sentences.append(f"{lead} the mismatch Monte Carlo's own temperatures ({mc_temps}): {CLAIMS['mc']}.")
    added = [ADDS[name] for name in ADDS if name in completed]
    if complete and full_grid and {"dist", "read", "mc"} <= set(completed):
        supersedes = ("`20261227-144411-b5fac88`, made with the bank's `RDY` port unconnected, two "
                      "slices and the reference wired by the bench, and a −3σ filament formed in the read transient.")
    elif added:
        supersedes = (f"Nothing. This run supplements `{BASE_RECORD}` and the other records of this bench; "
                      f"it adds {'; '.join(added)}.")
    else:
        supersedes = "Nothing: no analysis of this run completed in margin."
    out += [
        "**Claim.** " + (" ".join(sentences) + " (Requirement 5 of #922; issue #928.)" if sentences else
                         "None: no analysis of this run completed in margin (issue #928)."), "",
        "**Netlist provenance.** Schematic: `design/compact_macro/compact_sense_reference.sch`, "
        "`compact_sense_slice.sch` and `compact_sense.sch`, netlisted by `klt netlist` into "
        "`design/netlists/compact_sense*.spice` (sha256 below) and included beside each deck. The array is "
        "the #925 bench's reduced model "
        "([`sim/compact-macro-bias`](../compact-macro-bias/README.md)) with its two 1 V test sources "
        "removed; both records it rests on are PROPOSED. Working tree dirty at submission: "
        f"{'yes' if provenance['dirty'] else 'no'}.", "",
        "**Statistical convention.** The *deterministic* grid is 5 processes × "
        f"{len(temps)} temperature(s) ({tested}) × 3 logic supplies zipped with `VPP` off (0 V) and on "
        f"(8.5 V): {grid} corners per bench. " + ("" if full_grid else
        "This is a subset of the four-temperature grid (−40, 27, 85, 125 °C). ") + (
            "The *mismatch* figures come from `klt sim` `monte_carlo` "
            f"{{n={bench.MC_N}, seed={bench.MC_SEED}, vary=\"mismatch\"}} at three PVT points, "
            "`sw_stat_mismatch = 1` in the deck: the PDK's per-instance MOS mismatch on top of the named "
            "corner. The PDK's resistor mismatch is disabled (`mis_r` = 0, klt `family_mismatch`), so the "
            "reference resistor's mismatch is **not** sampled; its process spread is in the `res_*` corners. "
            if provenance.get("mc") else "No mismatch Monte Carlo was run. ") +
        "The filament is forced: median 10 kΩ, ln σ 0.7 (`design/breakdown/breakdown_params.spice`, "
        "assumed). One cell in 11,264 is the 3.75σ one-sided quantile; the trip point is read as the σ "
        "at which DO falls in a DC sweep of the filament.", "",
        "**Timestamp / author.** Run ID above; issue #928.", "",
        "**Supersedes.** " + supersedes, "",
        "## 1. Corner matrix and counts", "",
        "| Bench | Stimulus | Planned | Pass | Over | Fail | Incomplete | Missing | Unverified |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    stimulus = {
        "dist": "DC sweep of the addressed filament, −1 to 6.5σ in 0.05σ steps; the array held in its read state with 63 formed neighbours",
        "read-intact": "The `read` transient with the word's 20 peers intact",
        "read-cold": "Supplies ramped with `RD` low, first read at 22 µs, next after 4.5 µs; addressed bit and peers intact",
        "read-cold-tail": "As `read-cold`, the addressed bit formed at 3.75σ",
        "read": "Read with `VPP` off, read with it on, a 4 µs program pulse, read through the `VPP` fall and with the pin floating, a read started with the pin floating; 44.5 µs",
    }
    def cells(rows):
        c = status_counts(rows)
        return " | ".join(str(c.get(s, 0)) for s in ("pass", "over", "fail", "incomplete", "missing", "unverified"))

    for kind in provenance["benches"]:
        rows = results.get(kind, [])
        out.append(f"| `{kind}` | {stimulus[kind]} | {len(rows)} | {cells(rows)} |")
    out.append(f"| `dist` MC | the same sweep at three PVT points, mismatch on | {len(samples)} | {cells(samples)} |")
    run_temps = ", ".join(f"{t:g} °C" for t in temps)
    if provenance.get("mc"):
        run_temps = f"deterministic grid {run_temps}; mismatch Monte Carlo {mc_temps}"
    out += ["", f"Temperatures run: {run_temps}.", ""]
    unread = sorted(name for name, (_, note) in hashes.items() if note.startswith(UNREADABLE))
    if unread:
        out += ["Saved reports that could not be read, their planned results counted unverified (the files are "
                "kept as they are): " + ", ".join(unread) + ".", ""]
    unbound = sorted(name for name, (_, note) in hashes.items() if note.startswith(UNBOUND))
    if unbound:
        out += ["Reports that no klt receipt or completion record ties to the planned request (analysis, "
                "measurements, Monte Carlo settings), their planned results counted unverified: "
                + ", ".join(unbound) + ".", ""]
    out += ["### Engine diagnostics", "",
            "A corner with an engine warning or error is counted as incomplete above. Decks with one:", ""]
    if warnings:
        out += [f"- {name}: {len(found)} corner(s), "
                f"{', '.join(sorted({code for codes in found.values() for code in codes}))}"
                for name, found in sorted(warnings.items())]
    else:
        out.append("- none")
    out.append("")

    # 2. Distributions.
    out += ["## 2. Programmed and unprogrammed against the trip point", "",
            "The trip point is the filament resistance at which DO falls, read in σ of the assumed "
            "log-normal (median 10 kΩ, ln σ 0.7). `I_leak` is the intact bit's current with 63 formed "
            "neighbours on its bit line and 21 on its word, the worst data pattern for an unprogrammed "
            "bit; `I_ref` the current of a copy of the reference sink with its drain at `VDD`; `I_trip` the bit "
            "current where DO falls, to which the current margins are taken; `V_BL` the intact bit's bit-line voltage. The 21 formed neighbours "
            "are each at the 10 kΩ median; every trip point and programmed margin below is conditional on that "
            "peer resistance, which this run does not vary.", ""]
    ok = graded(dist)
    if ok:
        lo_s, hi_s = extrema(ok, "strip")
        lo_t, hi_t = magnitudes(ok, "ibit_3.75")
        lo_l, hi_l = magnitudes(ok, "ibit_leak")
        lo_i, hi_i = magnitudes(ok, "iref")
        def least(label, num, den):
            """A ratio's table row; a zero denominator leaves it undefined at that corner."""
            vals = [(abs(r["values"][num]) / abs(r["values"][den]), r) for r in ok if r["values"][den] != 0]
            zero = len(ok) - len(vals)
            note = f" ({zero} corner(s) undefined: `{den}` reads 0)" if zero else ""
            if not vals:
                return f"| {label} | undefined{note} | |"
            v, r = min(vals, key=lambda x: x[0])
            return f"| {label} | ×{fmt(v, 3)} least{note} | {corner(r)} |"

        lo_c, hi_c = magnitudes(ok, "ibit_trip")
        out += [
            "| Figure | Range over the grid | Corner of the worst |",
            "|---|---|---|",
            f"| Trip point σ_trip | {fmt(lo_s['values']['strip'])} to {fmt(hi_s['values']['strip'])} | lowest at {corner(lo_s)} |",
            f"| Trip point as filament resistance | {sigma_to_r(lo_s['values']['strip']) / 1e3:.4g} kΩ to {sigma_to_r(hi_s['values']['strip']) / 1e3:.4g} kΩ | |",
            f"| Current of the 3.75σ filament | {fmt_a(lo_t['values']['ibit_3.75'])} to {fmt_a(hi_t['values']['ibit_3.75'])} | |",
            least("Margin of the 3.75σ filament to the trip, in current", "ibit_3.75", "ibit_trip"),
            f"| Margin of the 3.75σ filament to the trip, in σ | {fmt(lo_s['values']['strip'] - bench.SIGMA_TAIL, 3)} least | {corner(lo_s)} |",
            f"| Margin of the median filament (10 kΩ) to the trip, in σ | {fmt(lo_s['values']['strip'], 3)} | |",
            f"| Unprogrammed leakage `I_leak` | {fmt_a(lo_l['values']['ibit_leak'])} to {fmt_a(hi_l['values']['ibit_leak'])} | largest at {corner(hi_l)} |",
            f"| Reference current `I_ref` | {fmt_a(lo_i['values']['iref'])} to {fmt_a(hi_i['values']['iref'])} | {corner(lo_i)} to {corner(hi_i)} |",
            f"| Input current at the trip `I_trip` | {fmt_a(lo_c['values']['ibit_trip'])} to {fmt_a(hi_c['values']['ibit_trip'])} | |",
            least("Margin of the leakage to the trip, `I_trip / I_leak`", "ibit_trip", "ibit_leak"),
            least("Reference-current ratio `I_3.75 / I_ref` (not the trip margin)", "ibit_3.75", "iref"),
            least("Reference-current ratio `I_ref / I_leak` (not the trip margin)", "iref", "ibit_leak"),
            f"| Intact bit-line voltage `V_BL` | {fmt(extrema(ok, 'bl')[0]['values']['bl'])} to {fmt(extrema(ok, 'bl')[1]['values']['bl'])} V | |",
            "",
            "Under the assumed distribution a programmed cell reads unprogrammed with probability "
            f"Φ(−σ_trip): at the lowest trip point {fmt(phi(-lo_s['values']['strip']), 3)} per cell, "
            f"{fmt(11264 * phi(-lo_s['values']['strip']), 3)} cells of the 11,264 expected per array at that corner. "
            "This is arithmetic on an assumed spread, not a measured yield.", ""]
    else:
        out += ["No `dist` corner completed." if "dist" in provenance["benches"] else "`dist` was not run.", ""]
    out += ["### Mismatch Monte Carlo", "",
            "Per sample: σ_trip, `I_ref` and `I_leak`. Spread is the sample standard deviation.", "",
            "| Point | n read | σ_trip mean ± σ | σ_trip min | σ_trip max | I_ref mean | I_leak max | Not in margin, of planned |",
            "|---|---:|---|---:|---:|---:|---:|---:|"]
    for i, point in enumerate(bench.MC_POINTS):
        rows = mc.get(f"dist-{point[0]}-mc{i}", [])
        vals = [r["values"] for r in graded(rows)]
        if not vals:
            out.append(f"| {point[0]} {point[1]} °C {point[2]:g}/{point[3]:g} V | 0 | not measured | | | | | |")
            continue
        s = [v["strip"] for v in vals]
        mean = sum(s) / len(s)
        sd = math.sqrt(sum((x - mean) ** 2 for x in s) / (len(s) - 1)) if len(s) > 1 else 0.0
        out.append(f"| {point[0]} {point[1]} °C {point[2]:g}/{point[3]:g} V | {len(vals)} | {mean:.4g} ± {sd:.3g} | "
                   f"{min(s):.4g} | {max(s):.4g} | {fmt_a(sum(v['iref'] for v in vals) / len(vals))} | "
                   f"{fmt_a(max(abs(v['ibit_leak']) for v in vals))} | "
                   f"{sum(1 for r in rows if r['status'] != 'pass')} sample(s) |")
    out.append("")

    # 3. Read time.
    out += ["## 3. Read time", "",
            "`t_RD` is the accepted `RD` edge (1.5 V) to the bank's `RDY` port rising (1.5 V), 22 slices "
            "loading it: the sense path's share of the organization record's 15 µs, the DOUT latch and `BUSY` "
            "being #932's. Each read window is 7 µs; DO is read when `RDY` rises and at the window's end, and "
            "must agree. Reads 1 and 2 are of the addressed bit intact, reads 3 and 4 of it formed at the "
            "3.75σ filament. The reference is already conditioned in `read` and `read-intact` (the run "
            "starts with `RD` high); the first read from powered idle is the `read-cold` benches'. `read` has 20 formed peers at 10 kΩ and one intact peer; `read-intact` has all "
            "21 peers intact. Delay depends on word contents; mixtures between these two are not run.", ""]
    rok = graded([r for rows in reads.values() for r in rows])
    if rok:
        out += ["| Bench | `t_RD` least | `t_RD` greatest | Corner of the greatest | Against 15 µs | 512 such words + 4.5 µs each |",
                "|---|---|---|---|---:|---:|"]
        for kind, rows in reads.items():
            tr = [(r["values"][f"trd_{k}"], r, k) for r in graded(rows) for k in bench.READS_PER_RUN]
            if not tr:
                out.append(f"| `{kind}` | not measured | | | | |")
                continue
            order = lambda x: (x[0], key(x[1]), x[2])
            tmin, tmax = min(tr, key=order), max(tr, key=order)
            out.append(f"| `{kind}` | {fmt_t(tmin[0])} | {fmt_t(tmax[0])} | {corner(tmax[1])}, read {tmax[2]} | "
                       f"{ratio_limit(tmax[0])} | {512 * (tmax[0] + 4.5e-6) * 1e3:.4g} ms |")
        on = [r for r in rok if r["vpp"] > 0]
        out += ["",
                f"Over the {len(rok)} read transients: DO of the addressed bit agrees between `VPP` off and on at "
                f"{sum(1 for r in on if abs(r['values']['do0_1'] - r['values']['do0_2']) < 0.5)}/{len(on)} with `VPP` "
                "driven; the formed bit reads programmed through the `VPP` fall at "
                f"{sum(1 for r in on if r['values']['do0_3a'] > 2.0 and r['values']['do0_3'] > 2.0)}/{len(on)}, and in a "
                "read started with the pin floating, when `RDY` rises, at "
                f"{sum(1 for r in on if r['values']['do0_rdy_4'] > 2.0 and r['values']['do2_rdy_4'] < 1.0)}/{len(on)}. "
                f"The pin reads {fmt_d(min(abs(r['values']['rail_float']) for r in rok))} to "
                f"{fmt_d(max(abs(r['values']['rail_float']) for r in rok))} V at {bench.R4_OFF:g} µs, after the "
                "source has driven the rail down to zero and then disconnected.", ""]
    elif any(k in provenance["benches"] for k in ("read", "read-intact")):
        out += ["No conditioned-reference read corner completed.", ""]
    else:
        out += ["The conditioned-reference read benches were not run.", ""]
    if colds:
        out += ["### First read from powered idle", "",
                "`VDD` ramps from 0 in 2 µs and `VPP` after it, with `RD` low; `RD` rises at 22 µs and is held "
                "for the whole 15 µs, falls for 4.5 µs and rises again. Peers intact. The 512-word figure "
                "charges every word the slower of the two reads, so it assumes no conditioning from an "
                "earlier read.", "",
                "| Bench | First `t_RD` greatest | Next `t_RD` greatest | Corner of the greatest | Against 15 µs | "
                "512 words at the greatest + 4.5 µs each |", "|---|---|---|---|---:|---:|"]
        for kind, rows in colds.items():
            vals = graded(rows)
            if not vals:
                out.append(f"| `{kind}` | not measured | | | | |")
                continue
            first = extrema(vals, "trd_1")[1]
            nxt = extrema(vals, "trd_2")[1]
            worst, at = max((first["values"]["trd_1"], first), (nxt["values"]["trd_2"], nxt), key=lambda x: x[0])
            out.append(f"| `{kind}` | {fmt_t(first['values']['trd_1'])} | {fmt_t(nxt['values']['trd_2'])} | {corner(at)} | "
                       f"{ratio_limit(worst)} | {512 * (worst + 4.5e-6) * 1e3:.4g} ms |")
        out.append("")

    # 4. Terminal ratings.
    out += ["## 4. Sense devices within their ratings", "",
            "Every pair of every device of the three slices with distinct stimuli and the reference inside the 22-slice bank, "
            "each sense input also carrying its seven disabled column switches, "
            "as an absolute voltage over each whole transient this run made: in `read` and `read-intact` "
            "the pulse with the word selected and the plate at `VPP`, the release, the `VPP` fall and the pin "
            "floating; in the `read-cold` benches the power-up and the two reads. Every "
            "sense transistor and resistor is a 6 V one and its screen is 6 V; the MIM timer capacitor "
            "has no screen, so its voltage is reported without a margin. The parent's own devices are the "
            "bias record's.", ""]
    screens = {name: bench.SCREENS[model] for _, name, _, model, _ in bench.sense_devices()}
    # Every measured transient, conditioned and cold-start alike.
    pairs = [(v, n, r) for r in graded(read) for n, v in r["values"].items()
             if n.startswith(("Xs0_", "Xs1_", "Xs2_", "Xref_"))]
    if pairs:
        worst = {}
        for v, n, r in pairs:
            dev = n.split("_", 1)[1].rsplit("_", 1)[0]
            if dev not in worst or v > worst[dev][0]:
                worst[dev] = (v, r, n.rsplit("_", 1)[1])
        out += ["| Device | Worst pair | V | Screen V | Margin V | Corner |", "|---|---|---:|---:|---:|---|"]
        for dev, (v, r, pair) in sorted(worst.items(), key=lambda x: -x[1][0]):
            limit = screens[dev]
            graded_cols = "— | —" if limit is None else f"{limit:g} | {limit - v:.4g}"
            out.append(f"| {dev} | {pair} | {v:.4g} | {graded_cols} | {corner(r)} |")
        over = [(n, r) for v, n, r in pairs
                if (limit := screens[n.split("_", 1)[1].rsplit("_", 1)[0]]) is not None and v > limit]
        out += ["", ("Over a screen: " + ", ".join(f"{n} at {corner(r)}" for n, r in over[:10]) if over
                     else "No pair of any screened sense device reaches its screen at any completed corner."), ""]
    else:
        out += ["No completed read transient to grade.", ""]

    # 5. Read disturb and retention.
    tox = p["c1_bd_tox"][0]
    d_cont = damage_rate(V_READ_BOUND, p) * TEN_YEARS_S
    d_reads = damage_rate(V_READ_BOUND, p) * ARRAY_READ_S * READS
    measured = (f" The largest intact bit-line voltage read in this run's `dist` pattern is "
                f"{extrema(ok, 'bl')[1]['values']['bl']:.4g} V ({corner(extrema(ok, 'bl')[1])}); it is one "
                "data pattern and is not used as the bound." if ok else "")
    out += ["## 5. Read disturb and retention", "",
            "**Read disturb, derived on the assumed oxide model.** During a read an intact cell's CN "
            "charges to its bit line's voltage through its access device, and the plate line is clamped "
            "low, so its oxide sees at most the bit-line voltage. That is bounded, by argument and not by "
            f"a sweep of data patterns, by the clamp follower's gate, `VCLAMP = VDD / 2` ≤ {V_READ_BOUND:g} V: "
            "the bit line is fed only from the follower's source. This is a DC argument on the settled divider; "
            "the gate and the oxide voltage during read edges are not bounded by it, and this record does not "
            "sweep them." + measured + f" At {V_READ_BOUND:g} V "
            f"({V_READ_BOUND / tox / 1e8:.3g} MV/cm against the assumed `bd_ebd` of {p['bd_ebd'][0] / 1e8:g} MV/cm, "
            f"`c1_bd_tox` = {tox * 1e9:g} nm), with the E-model of `breakdown_params.spice` "
            f"(γ = {p['bd_gam'][0]:g} m/V, `bd_tref` = {p['bd_tref'][0]:g} s, both assumed), the damage is at most:",
            "",
            f"- {fmt_d(d_cont)} over {TEN_YEARS_S / 86400 / 365.25:.0f} years of continuous read;",
            f"- {fmt_d(d_reads)} over {READS:,} full-array reads at the protocol's 10 ms each.",
            "",
            "Damage of 1 is the median cell's breakdown. Every constant is assumed and none is measured.", "",
            "**Retention, an assumption.** No record models filament retention. The read assumes the "
            "programmed filament keeps a resistance below the trip point for ten years at 85 °C, with no "
            "drift model behind it.", ""]

    # 6. Model limits.
    out += ["## 6. Model limits and what is not established", "",
            "- The filament median, spread and the log-normal shape are assumed "
            "(`breakdown_params.spice`); the bench forces them. The programmed resistance a programming "
            "pulse leaves depends on the compliance: the bias record's limiter is 83 to 144 kΩ in series, "
            "which gives as little as 59.8 µA into a short (ss −40 °C 3.6/8.75 V, word selected, peers "
            "intact), with up to 371 µA reaching the addressed filament "
            "when 21 neighbours are formed and less for the first bit of a word; the distribution is "
            "quoted at that limiter and not at the 10 µA of the earlier warning.",
            "- The unprogrammed leakage is the stock PDK model's single value: junction and subthreshold "
            "current of the 10 V access device. The tail of stressed, unbroken cells is not modelled "
            "and is not in `I_leak`.",
            "- The bit-line capacitance is an assumed 300 fF (#931 extracts it); the reduced array is "
            "the parent's (one representative cell per class, copied by current sources); the MIM "
            "timer capacitor is the stock model's.",
            "- The reference resistor's intra-die mismatch is not sampled (the PDK disables it); its "
            "process spread is the `res_*` sections.",
            "- The 52 cold corners where the parent's stock card stops are not revisited: this bench "
            "runs no formed-bit supply loss.", ""]
    out += ["## 7. Fingerprints", "", "| Model | SHA-256 |", "|---|---|"]
    for name, sha in provenance["models"].items():
        out.append(f"| {name} | `{sha}` |")
    out += ["", "| Netlist | SHA-256 |", "|---|---|"]
    for name, sha in provenance["netlists"].items():
        out.append(f"| {name} | `{sha}` |")
    out += ["", f"klt `{provenance['klt']}`; engine {', '.join(versions) or '—'}; open_pdks `{provenance['revision']}`.", "",
            "| Deck | body.spice SHA-256 | report.json.gz SHA-256 |", "|---|---|---|"]
    for name in sorted(hashes):
        out.append(f"| {name} | `{hashes[name][0]}` | `{hashes[name][1]}` |")
    out.append("")

    # 8. Ledger.
    out += ["## 8. Ledger: every planned corner", ""]
    if dist:
        out += ["### `dist`", "", "| Process | °C | VDD | VPP | V_BL V | I_leak | I_ref | I at 3.75σ | σ_trip | I_trip | DO at 3.75σ | DO intact | Status |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        for r in sorted(dist, key=key):
            v = r.get("values", {})
            if v:
                out.append(f"| {r['process']} | {r['temp']:g} | {r['vdd']:g} | {r['vpp']:g} | {fmt(v.get('bl'))} | "
                           f"{fmt_a(v.get('ibit_leak'))} | {fmt_a(v.get('iref'))} | {fmt_a(v.get('ibit_3.75'))} | "
                           f"{fmt(v.get('strip'))} | {fmt_a(v.get('ibit_trip'))} | {fmt(v.get('do_3.75'))} | {fmt(v.get('do_leak'))} | "
                           f"{r['status']}{(' ' + ', '.join(r.get('failed', []))) if r.get('failed') else ''} |")
            else:
                out.append(f"| {r['process']} | {r['temp']:g} | {r['vdd']:g} | {r['vpp']:g} | | | | | | | | | "
                           f"{r['status']}{(' ' + str(r['worker_pdk'])) if r.get('worker_pdk') else ''} |")
        out.append("")
    for kind, rows in colds.items():
        out += [f"### `{kind}`", "",
                "| Process | °C | VDD | VPP | t_RD first | t_RD next | IREFG before first V | IREFG before next V | DO bit at RDY | DO bit next | Worst sense pair V | Status |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        for r in sorted(rows, key=key):
            v = r.get("values", {})
            head = f"| {r['process']} | {r['temp']:g} | {r['vdd']:g} | {r['vpp']:g} | "
            status = r["status"] + ((" " + ", ".join(r["failed"])) if r.get("failed") else "")
            if v:
                w = max((v[n] for n in v if n.startswith(("Xs0_", "Xs1_", "Xs2_", "Xref_"))), default=None)
                out.append(head + f"{fmt_t(v.get('trd_1'))} | {fmt_t(v.get('trd_2'))} | {fmt(v.get('irefg_1'))} | "
                           f"{fmt(v.get('irefg_2'))} | {fmt(v.get('do0_rdy_1'))} | {fmt(v.get('do0_rdy_2'))} | {fmt(w)} | {status} |")
            else:
                out.append(head + f"| | | | | | | {r['status']}{(' ' + str(r['worker_pdk'])) if r.get('worker_pdk') else ''} |")
        out.append("")
    for kind, read in reads.items():
        out += [f"### `{kind}`", "", "| Process | °C | VDD | VPP | t_RD 1 µs | t_RD 2 µs | t_RD 3 µs | t_RD 4 µs | DO 1 | DO 2 | DO 3 | DO 4 | DO intact 4 | DO peer (worst) | V_BL 1 | Worst sense pair V | Status |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        names = [n for n in (graded(read)[0]["values"] if graded(read) else {}) if n.startswith(("Xs0_", "Xs1_", "Xs2_", "Xref_"))]
        for r in sorted(read, key=key):
            v = r.get("values", {})
            if v:
                w = max((v[n], n) for n in names) if names else (None, "")
                out.append(f"| {r['process']} | {r['temp']:g} | {r['vdd']:g} | {r['vpp']:g} | {fmt_t(v.get('trd_1'))} | "
                           f"{fmt_t(v.get('trd_2'))} | {fmt_t(v.get('trd_3'))} | {fmt_t(v.get('trd_4'))} | {fmt(v.get('do0_1'))} | {fmt(v.get('do0_2'))} | "
                           f"{fmt(v.get('do0_3'))} | {fmt(v.get('do0_4'))} | {fmt(v.get('do2_rdy_4'))} | {fmt((max if kind == 'read-intact' else min)(v.get(f'do1_{k}', 0) for k in bench.READS_PER_RUN))} | {fmt(v.get('bl_1'))} | "
                           f"{fmt(w[0])} | {r['status']}{(' ' + ', '.join(r.get('failed', []))) if r.get('failed') else ''} |")
            else:
                out.append(f"| {r['process']} | {r['temp']:g} | {r['vdd']:g} | {r['vpp']:g} | | | | | | | | | | | | | "
                           f"{r['status']}{(' ' + str(r['worker_pdk'])) if r.get('worker_pdk') else ''} |")
        out.append("")
    return "\n".join(out)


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


def stored_files(run_dir):
    """The run's files to store: everything except the staged netlist copies.

    Each deck carries a copy of the committed ``design/netlists/*.spice`` for
    klt's include closure. Those bytes are committed, hashed in the record and
    in every deck's ``body.spice`` hash, and ``scripts/check_artifact_manifests.py``
    refuses a stored object that is also committed, so they are not stored.
    """
    staged = {f"{sub}.spice" for sub in bench.NETLISTS}
    return {name: path for name, path in evidence_store.collect_run_files(run_dir).items()
            if Path(name).name not in staged}


def publish(content, path, run_id, root, repo_root):
    """Store the raw files and write the record once, stored or not (the disturb bench's rule)."""
    try:
        objects = evidence_store.store_run(HERE.name, run_id, stored_files(root), repo_root)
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
    parser.add_argument("--finalize-stopped", action="store_true",
                        help="The driver has ended: count requests without a report as missing")
    args = parser.parse_args()
    if not re.fullmatch(r"\d{8}-\d{6}-[0-9a-f]+", args.run_id):
        parser.error("expected a record ID")
    root = HERE / ".work" / args.run_id
    path = HERE / "records" / (args.run_id + ".md")
    repo_root = HERE.parents[1]
    if path.exists():
        parser.error(f"record already exists at {path}")
    paths = pdk.resolve_pdk()
    provenance, results, mc, versions, hashes, warnings = load(root, paths, stopped=args.finalize_stopped)
    content = render(provenance, results, mc, versions, hashes, warnings, params())
    if not args.publish:
        print(content)
        return
    (HERE / "records").mkdir(exist_ok=True)
    publish(content, path, args.run_id, root, repo_root)
    print(path)


if __name__ == "__main__":
    main()
