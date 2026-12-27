"""Reduce one #928 campaign into an append-only Markdown record."""

import argparse
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import corners, deck_runner, evidence_store, pdk, report
from harness.modload import load_module

bench = load_module(HERE / "run_experiment.py", "compact_read_driver")
#: The driver writes this after a report is completely saved.
REPORT_DIGEST = "report.json.sha256"
#: The assumed oxide model (design/breakdown/breakdown_params.spice), read at
#: render time so the record quotes the file, not a copy of it; its sha256 is
#: not in the driver's provenance, so the record names the constants it used.
PARAMS = bench.REPO_ROOT / "design" / "breakdown" / "breakdown_params.spice"
#: Read disturb is stated over ten years of continuous reading at the read
#: voltage, and over the protocol's 10 ms per full array read repeated 1e6 times.
TEN_YEARS_S = 10 * 365.25 * 86400
READS = 1_000_000
ARRAY_READ_S = 10e-3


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
    """The driver has ended: every deck without a report is staged, if it never was, and marked unsent."""
    for name, kind, process, point in decks(provenance):
        d = root / name
        if (d / REPORT_DIGEST).is_file() or (d / bench.SUBMIT_ERROR).is_file():
            continue
        if not (d / "request.json").is_file():
            body, request, _ = bench.deck(process, kind, provenance["variant_dir"], provenance["backend"],
                                          provenance["temperatures_c"], point, mc=point is not None)
            bench.stage(d, body)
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
        if failure.is_file() and not (d / REPORT_DIGEST).is_file():
            hashes[name] = (deck_runner.sha256(d / "body.spice"),
                            f"no report; {failure.name} {deck_runner.sha256(failure)}")
            if point is None:
                results[kind].extend(decode(request, limits, {"corners": []}, provenance["backend"]))
            else:
                mc[name] = bench.mc_rows(request, limits, {"corners": []}, provenance["backend"])
            continue
        result = report.read_report(d / "report.json.gz")
        env = result["environment"]
        if env["backend"]["resolved"] != provenance["backend"] or env.get("netlist_closure_error"):
            raise ValueError(f"{name} backend mismatch or unresolved PDK include")
        if env["netlist_sha256"] != deck_runner.sha256(d / "body.spice"):
            raise ValueError(f"{name} netlist hash mismatch")
        if env.get("engine_version"):
            versions.add(env["engine_version"])
        hashes[name] = (env["netlist_sha256"], deck_runner.sha256(d / "report.json.gz"))
        if point is None:
            results[kind].extend(decode(request, limits, result, provenance["backend"]))
        else:
            mc[name] = bench.mc_rows(request, limits, result, provenance["backend"])
        found = diagnostics(result)
        if found:
            warnings[name] = found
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


def render(provenance, results, mc, versions, hashes, warnings, p):
    dist, read = results.get("dist", []), results.get("read", [])
    out = [f"# Compact macro read record {provenance['run']}", ""]
    planned_rows = [rows for kind in bench.KINDS for rows in [results.get(kind, [])]]
    samples = [x for rows in mc.values() for x in rows]
    # The claim and the supersession follow from what this run verified: the
    # whole grid and every planned sample, each in margin.
    complete = (all(planned_rows) and sum(map(len, planned_rows)) == 2 * 5 * len(bench.GRID_TEMPS_C) * len(bench.READ_SUPPLIES)
                and len(samples) == len(bench.MC_POINTS) * bench.MC_N
                and all(x["status"] == "pass" for rows in [*planned_rows, samples] for x in rows))
    if not complete:
        passed = sum(x["status"] == "pass" for rows in [*planned_rows, samples] for x in rows)
        out += [f"**Verdict: not established.** {passed} planned corners and samples of this run are verified in "
                "margin, which is not the whole grid and Monte Carlo. The claim below is what the bench asks; "
                "this record does not show that it holds over PVT.", ""]
    out += [
        "**Claim.** The 22-bit sense path of `design/compact_macro/compact_sense*.sch` reads the compact "
        "macro's Candidate 1 cell under the PROPOSED read bias with a reference and clamp bias made from "
        "`VDD` and `VSS` alone, and its trip point clears the filament tail and the unprogrammed leakage "
        "over PVT; its self-timed read stays within the 15 µs `t_RD` of the organization record "
        "(requirement 5 of #922; issue #928).", "",
        "**Netlist provenance.** Schematic: `design/compact_macro/compact_sense_reference.sch`, "
        "`compact_sense_slice.sch` and `compact_sense.sch`, netlisted by `klt netlist` into "
        "`design/netlists/compact_sense*.spice` (sha256 below) and included beside each deck. The array is "
        "the #925 bench's reduced model "
        "([`sim/compact-macro-bias`](../compact-macro-bias/README.md)) with its two 1 V test sources "
        "removed; both records it rests on are PROPOSED. Working tree dirty at submission: "
        f"{'yes' if provenance['dirty'] else 'no'}.", "",
        "**Statistical convention.** Two kinds of figure. The *deterministic* grid is 5 processes × "
        "4 temperatures (−40, 27, 85, 125 °C) × 3 logic supplies zipped with `VPP` off (0 V) and on "
        "(8.5 V): 120 corners per bench. The *mismatch* figures come from `klt sim` `monte_carlo` "
        f"{{n={bench.MC_N}, seed={bench.MC_SEED}, vary=\"mismatch\"}} at three PVT points, "
        "`sw_stat_mismatch = 1` in the deck: the PDK's per-instance MOS mismatch on top of the named "
        "corner. The PDK's resistor mismatch is disabled (`mis_r` = 0, klt `family_mismatch`), so the "
        "reference resistor's mismatch is **not** sampled; its process spread is in the `res_*` corners. "
        "The filament is forced: median 10 kΩ, ln σ 0.7 (`design/breakdown/breakdown_params.spice`, "
        "assumed). One cell in 11,264 is the 3.75σ one-sided quantile; the trip point is read as the σ "
        "at which DO falls in a DC sweep of the filament.", "",
        "**Timestamp / author.** Run ID above; issue #928.", "",
        ("**Supersedes.** `20261227-144411-b5fac88`, made with the bank's `RDY` port unconnected, two "
         "slices and the reference wired by the bench, and a −3σ filament formed in the read transient."
         if complete else "**Supersedes.** Nothing: this run is incomplete or out of margin."), "",
        "## 1. Corner matrix and counts", "",
        "| Bench | Stimulus | Planned | Pass | Over | Fail | Incomplete | Missing | Unverified |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    stimulus = {
        "dist": "DC sweep of the addressed filament, −1 to 6.5σ in 0.05σ steps; the array held in its read state with 63 formed neighbours",
        "read": "Read with `VPP` off, read with it on, a 4 µs program pulse, read through the `VPP` fall and with the pin floating, a read started with the pin floating; 44.5 µs",
    }
    def cells(rows):
        c = status_counts(rows)
        return " | ".join(str(c.get(s, 0)) for s in ("pass", "over", "fail", "incomplete", "missing", "unverified"))

    for kind in provenance["benches"]:
        rows = results.get(kind, [])
        out.append(f"| `{kind}` | {stimulus[kind]} | {len(rows)} | {cells(rows)} |")
    out.append(f"| `dist` MC | the same sweep at three PVT points, mismatch on | {len(samples)} | {cells(samples)} |")
    out += ["", "Temperatures run: " + ", ".join(f"{t:g} °C" for t in sorted(provenance["temperatures_c"])) + ".", ""]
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
            "bit; `I_ref` the reference current; `V_BL` the intact bit's bit-line voltage. The 21 formed neighbours "
            "are each at the 10 kΩ median; every trip point and programmed margin below is conditional on that "
            "peer resistance, which this run does not vary.", ""]
    ok = graded(dist)
    if ok:
        lo_s, hi_s = extrema(ok, "strip")
        lo_t, hi_t = magnitudes(ok, "ibit_3.75")
        lo_l, hi_l = magnitudes(ok, "ibit_leak")
        lo_i, hi_i = magnitudes(ok, "iref")
        ratio = max(((abs(r["values"]["ibit_leak"]) / r["values"]["iref"], r) for r in ok), key=lambda x: x[0])
        marg = min(((abs(r["values"]["ibit_3.75"]) / r["values"]["iref"], r) for r in ok), key=lambda x: x[0])
        out += [
            "| Figure | Range over the grid | Corner of the worst |",
            "|---|---|---|",
            f"| Trip point σ_trip | {fmt(lo_s['values']['strip'])} to {fmt(hi_s['values']['strip'])} | lowest at {corner(lo_s)} |",
            f"| Trip point as filament resistance | {sigma_to_r(lo_s['values']['strip']) / 1e3:.4g} kΩ to {sigma_to_r(hi_s['values']['strip']) / 1e3:.4g} kΩ | |",
            f"| Current of the 3.75σ filament | {fmt_a(lo_t['values']['ibit_3.75'])} to {fmt_a(hi_t['values']['ibit_3.75'])} | |",
            f"| Margin of the 3.75σ filament to the trip, in current | ×{fmt(marg[0], 3)} least | {corner(marg[1])} |",
            f"| Margin of the 3.75σ filament to the trip, in σ | {fmt(lo_s['values']['strip'] - bench.SIGMA_TAIL, 3)} least | {corner(lo_s)} |",
            f"| Margin of the median filament (10 kΩ) to the trip, in σ | {fmt(lo_s['values']['strip'], 3)} | |",
            f"| Unprogrammed leakage `I_leak` | {fmt_a(lo_l['values']['ibit_leak'])} to {fmt_a(hi_l['values']['ibit_leak'])} | largest at {corner(hi_l)} |",
            f"| Reference current `I_ref` | {fmt_a(lo_i['values']['iref'])} to {fmt_a(hi_i['values']['iref'])} | {corner(lo_i)} to {corner(hi_i)} |",
            f"| Margin of the leakage to the trip, `I_ref / I_leak` | ×{fmt(1 / ratio[0], 3)} least | {corner(ratio[1])} |",
            f"| Intact bit-line voltage `V_BL` | {fmt(extrema(ok, 'bl')[0]['values']['bl'])} to {fmt(extrema(ok, 'bl')[1]['values']['bl'])} V | |",
            "",
            "Under the assumed distribution a programmed cell reads unprogrammed with probability "
            f"Φ(−σ_trip): at the lowest trip point {fmt(phi(-lo_s['values']['strip']), 3)} per cell, "
            f"{fmt(11264 * phi(-lo_s['values']['strip']), 3)} cells of the 11,264 expected per array at that corner. "
            "This is arithmetic on an assumed spread, not a measured yield.", ""]
    else:
        out += ["No `dist` corner completed.", ""]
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
            "loading it, the formed bit at the 3.75σ filament: the sense path's share of "
            "the organization record's 15 µs, the DOUT latch and `BUSY` being #932's. Each read window "
            "is 7 µs; DO is read when `RDY` rises and at the window's end, and must agree. The word has one "
            "pattern, 20 formed peers at 10 kΩ and one intact peer. Delay depends on word contents and no "
            "intact-peer word is timed over PVT, so the figures below bound this pattern only, not the array.", ""]
    rok = graded(read)
    if rok:
        on = [r for r in rok if r["vpp"] > 0]
        tr = [(r["values"][f"trd_{k}"], r, k) for r in rok for k in bench.READS_PER_RUN]
        order = lambda x: (x[0], key(x[1]), x[2])
        tmin, tmax = min(tr, key=order), max(tr, key=order)
        worst = max(rok, key=lambda r: max(r["values"][f"trd_{k}"] for k in bench.READS_PER_RUN))
        t_w = max(worst["values"][f"trd_{k}"] for k in bench.READS_PER_RUN)
        out += [
            "| Figure | Value | Corner |",
            "|---|---|---|",
            f"| `t_RD`, least over the four reads and the grid | {fmt_t(tmin[0])} | {corner(tmin[1])}, read {tmin[2]} |",
            f"| `t_RD`, greatest over the four reads and the grid | {fmt_t(tmax[0])} | {corner(tmax[1])}, read {tmax[2]} |",
            f"| Against 15 µs | ×{fmt(bench.T_RD_LIMIT / tmax[0], 3)} margin | |",
            f"| 512 words, each as the bench's pattern, at the slowest corner, `t_RD` + the controller's 4.5 µs | {512 * (t_w + 4.5e-6) * 1e3:.4g} ms | {corner(worst)} |",
            f"| Against 10 ms, for that pattern | {'within' if 512 * (t_w + 4.5e-6) <= 10e-3 else 'OVER'} | |",
            "",
            "The same word with `VPP` off (read 1) and on (read 2): DO agrees at "
            f"{sum(1 for r in on if abs(r['values']['do0_1'] - r['values']['do0_2']) < 0.5)}/{len(on)} corners "
            "with `VPP` driven (the others hold it at 0 V throughout). "
            "Through the `VPP` fall and with the pin floating (read 3, before and after): the formed bit "
            f"reads programmed at {sum(1 for r in on if r['values']['do0_3a'] > 2.0 and r['values']['do0_3'] > 2.0)}/{len(on)}. "
            "A read started after the session with the pin floating (read 4): the formed bit reads programmed and "
            "the intact bit of the same word unprogrammed when `RDY` rises at "
            f"{sum(1 for r in on if r['values']['do0_rdy_4'] > 2.0 and r['values']['do2_rdy_4'] < 1.0)}/{len(on)}. "
            "The pin rests at "
            f"{fmt_d(min(abs(r['values']['rail_float']) for r in rok))} to {fmt_d(max(abs(r['values']['rail_float']) for r in rok))} V "
            "when left floating.", ""]
    else:
        out += ["No `read` corner completed.", ""]

    # 4. Terminal ratings.
    out += ["## 4. Sense devices within their ratings", "",
            "Every pair of every device of the three slices with distinct stimuli and the reference inside the 22-slice bank, "
            "each sense input also carrying its seven disabled column switches, "
            "as an absolute voltage over the whole `read` transient: the read, the pulse with the word "
            "selected and the plate at `VPP`, the release, the `VPP` fall and the pin floating. Every "
            "sense device is a 6 V one; the screen is 6 V. The parent's own devices are the bias "
            "record's.", ""]
    limit_names = [n for n in (rok[0]["values"] if rok else {}) if n.startswith(("Xs0_", "Xs1_", "Xs2_", "Xref_"))]
    if limit_names and rok:
        worst = {}
        for n in limit_names:
            dev = n.split("_", 1)[1].rsplit("_", 1)[0]
            v, r = max(((r["values"][n], r) for r in rok), key=lambda x: x[0])
            if dev not in worst or v > worst[dev][0]:
                worst[dev] = (v, r, n.rsplit("_", 1)[1])
        out += ["| Device | Worst pair | V | Screen V | Margin V | Corner |", "|---|---|---:|---:|---:|---|"]
        for dev, (v, r, pair) in sorted(worst.items(), key=lambda x: -x[1][0]):
            out.append(f"| {dev} | {pair} | {v:.4g} | 6 | {6 - v:.4g} | {corner(r)} |")
        over = [(n, r) for r in rok for n in limit_names if r["values"][n] > 6.0]
        out += ["", ("Over a screen: " + ", ".join(f"{n} at {corner(r)}" for n, r in over[:10]) if over
                     else "No pair of any sense device reaches its screen at any completed corner."), ""]
    else:
        out += ["No completed `read` corner to grade.", ""]

    # 5. Read disturb and retention.
    tox = p["c1_bd_tox"][0]
    vbl_max = extrema(ok, "bl")[1]["values"]["bl"] if ok else None
    if vbl_max is not None:
        d_cont = damage_rate(vbl_max, p) * TEN_YEARS_S
        d_reads = damage_rate(vbl_max, p) * ARRAY_READ_S * READS
        out += ["## 5. Read disturb and retention", "",
                "**Read disturb, derived on the assumed oxide model.** During a read an intact cell's CN "
                "charges to its bit line's voltage through its access device, and the plate line is "
                "clamped low, so its oxide sees `V_BL`: at most "
                f"{vbl_max:.4g} V over the grid ({corner(extrema(ok, 'bl')[1])}), "
                f"{vbl_max / tox / 1e8:.4g} MV/cm against the assumed `bd_ebd` of {p['bd_ebd'][0] / 1e8:g} MV/cm "
                f"(`c1_bd_tox` = {tox * 1e9:g} nm). With the E-model of `breakdown_params.spice` "
                f"(γ = {p['bd_gam'][0]:g} m/V, `bd_tref` = {p['bd_tref'][0]:g} s, both assumed) the damage is:",
                "",
                f"- {fmt_d(d_cont)} over {TEN_YEARS_S / 86400 / 365.25:.0f} years of continuous read at that voltage;",
                f"- {fmt_d(d_reads)} over {READS:,} full-array reads at the protocol's 10 ms each, "
                f"the {ARRAY_READ_S * READS / 86400 / 365.25:.3g} years of duty so implied.",
                "",
                "Damage of 1 is the median cell's breakdown. The model's rate is the disturb bench's "
                "(`sim/compact-macro-disturb`); every constant is assumed and none is measured.", "",
                "**Retention, an assumption.** No record models filament retention. The read assumes the "
                "programmed filament keeps a resistance below the trip point (section 2) for the stated "
                "duration, ten years at 85 °C, with no drift model behind it; the trip point's margin to "
                "the 3.75σ quantile is the only allowance the design makes for growth. Read disturb is "
                "separate and is the figure above.", ""]

    # 6. Model limits.
    out += ["## 6. Model limits and what is not established", "",
            "- The filament median, spread and the log-normal shape are assumed "
            "(`breakdown_params.spice`); the bench forces them. The programmed resistance a programming "
            "pulse leaves depends on the compliance: the bias record's limiter gives at least 105 µA "
            "into a short and 83 to 144 kΩ in series, with up to 371 µA reaching the addressed filament "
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
        out += ["### `dist`", "", "| Process | °C | VDD | VPP | V_BL V | I_leak | I_ref | I at 3.75σ | σ_trip | DO at 3.75σ | DO intact | Status |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        for r in sorted(dist, key=key):
            v = r.get("values", {})
            if v:
                out.append(f"| {r['process']} | {r['temp']:g} | {r['vdd']:g} | {r['vpp']:g} | {fmt(v.get('bl'))} | "
                           f"{fmt_a(v.get('ibit_leak'))} | {fmt_a(v.get('iref'))} | {fmt_a(v.get('ibit_3.75'))} | "
                           f"{fmt(v.get('strip'))} | {fmt(v.get('do_3.75'))} | {fmt(v.get('do_leak'))} | "
                           f"{r['status']}{(' ' + ', '.join(r.get('failed', []))) if r.get('failed') else ''} |")
            else:
                out.append(f"| {r['process']} | {r['temp']:g} | {r['vdd']:g} | {r['vpp']:g} | | | | | | | | "
                           f"{r['status']}{(' ' + str(r['worker_pdk'])) if r.get('worker_pdk') else ''} |")
        out.append("")
    if read:
        out += ["### `read`", "", "| Process | °C | VDD | VPP | t_RD 1 µs | t_RD 2 µs | t_RD 3 µs | t_RD 4 µs | DO 1 | DO 2 | DO 3 | DO 4 | DO intact 4 | DO peer | V_BL 1 | Worst sense pair V | Status |",
                "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
        names = [n for n in (graded(read)[0]["values"] if graded(read) else {}) if n.startswith(("Xs0_", "Xs1_", "Xs2_", "Xref_"))]
        for r in sorted(read, key=key):
            v = r.get("values", {})
            if v:
                w = max((v[n], n) for n in names) if names else (None, "")
                out.append(f"| {r['process']} | {r['temp']:g} | {r['vdd']:g} | {r['vpp']:g} | {fmt_t(v.get('trd_1'))} | "
                           f"{fmt_t(v.get('trd_2'))} | {fmt_t(v.get('trd_3'))} | {fmt_t(v.get('trd_4'))} | {fmt(v.get('do0_1'))} | {fmt(v.get('do0_2'))} | "
                           f"{fmt(v.get('do0_3'))} | {fmt(v.get('do0_4'))} | {fmt(v.get('do2_rdy_4'))} | {fmt(min(v.get(f'do1_{k}', 0) for k in bench.READS_PER_RUN))} | {fmt(v.get('bl_1'))} | "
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
