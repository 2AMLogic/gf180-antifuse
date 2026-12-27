"""Reduce one #926 campaign into an append-only Markdown record.

Reads the run's saved reports back, stitches each corner's fine and long
transients into one damage curve, converts the curves into per-cell
probabilities under the E0 variants and the ``beta`` and ``gamma``
sensitivities, checks the Monte Carlo against the model where the Monte Carlo
can resolve, and writes the record once. The arithmetic is ``model.py``.
"""

import argparse
import bisect
import csv
import json
import math
import re
import statistics
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import corners, deck_runner, evidence_store, pdk, report
from harness.modload import load_module

bench = load_module(HERE / "run_experiment.py", "compact_yield_driver")
M = load_module(HERE / "model.py", "compact_yield_model")
disturb = bench.disturb
#: The driver writes this after a report is completely saved.
REPORT_DIGEST = "report.json.sha256"
#: The recorded states and the long bench each reads.
#: Samples a tail crossing is bracketed between: one, two and five in each
#: decade, up to the pulse's last sample. Beyond it the crossing is solved on
#: the settled-rate extension, to the longest protocol width.
CROSS_WIDTHS = (1e-6, 2e-6, 5e-6, 1e-5, 2e-5, 5e-5, 1e-4, 2e-4, 5e-4, 1e-3, 2e-3, 5e-3,
                1e-2, 2e-2, 5e-2, 1e-1, 2e-1, 5e-1, bench.WIDTHS_S[-1])
#: Widths the curves are tabulated at: the protocol's, with 1 s read 1 ms
#: short of the end and the two longer ones extended from the settled rate.
WIDTHS = (*M.PROTOCOL_WIDTHS_S[:6], bench.WIDTHS_S[-1], 10.0, 100.0)
WIDTH_LABELS = ("1 µs", "10 µs", "100 µs", "1 ms", "10 ms", "100 ms", "1 s", "10 s", "100 s")
VPP_PIN = (8.09, 8.49, 8.75)


def params():
    """``breakdown_params.spice`` as ``{name: (value, provenance)}``."""
    out = {}
    text = bench.PARAMS.read_text()
    for line in text.splitlines():
        m = re.match(r"^\* @param (\w+) unit=\S+ provenance=(\w+) -- (.*)$", line)
        if m:
            out[m[1]] = m[2]
    for line in text.splitlines():
        m = re.match(r"^\.param (\w+) = (\S+)$", line)
        if m:
            out[m[1] + "=value"] = float(m[2])
    return out


def read_provenance(root):
    provenance = json.loads((root / "provenance.json").read_text())
    driver = deck_runner.sha256(Path(bench.__file__))
    if provenance["run"] != root.name or provenance["driver"] != driver:
        raise ValueError("Run ID or driver changed since submission")
    if provenance["disturb_driver"] != deck_runner.sha256(Path(disturb.__file__)):
        raise ValueError("disturb driver changed since submission")
    if provenance["bias_driver"] != deck_runner.sha256(Path(bench.bench.__file__)):
        raise ValueError("bias driver changed since submission")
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
    """Every bench's corner rows, with the decks regenerated and the reports' hashes checked."""
    provenance = read_provenance(root)
    if stopped:
        finalize_stopped(root, provenance, paths)
    results = {kind: [] for kind in bench.KINDS}
    versions, hashes, warnings = set(), {}, {}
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
    return provenance, results, sorted(versions), hashes, warnings


def key(row):
    return row["process"], row["temp"], row["vdd"], row["vpp"]


def corner(row):
    return f"{row['process']} {row['temp']:g} °C {row['vdd']:g}/{row['vpp']:g} V"


def rows_by(results, kind):
    return {key(r): r for r in results.get(kind, [])}


def planned_per_bench(provenance):
    """Corners one bench plans: its temperatures, the nine supply pairs and five processes."""
    return len(provenance["temperatures_c"]) * len(bench.SUPPLIES) * len(corners.MOS_CORNERS)


def ledger(results, kinds, planned):
    """``{kind: (measured, incomplete or unverified, missing, planned)}`` over every planned corner."""
    counts = {}
    for kind in kinds:
        rows = results.get(kind, [])
        gone = sum(r["status"] == "missing" for r in rows) + planned - len(rows)
        counts[kind] = (
            sum(r["status"] == "pass" for r in rows),
            sum(r["status"] in ("incomplete", "unverified", "over") for r in rows),
            gone,
            planned,
        )
    return counts


def missing_list(results, kinds, planned):
    """``{kind: [what is not measured]}``, naming each deck without a report."""
    out = {}
    per_process = planned // len(corners.MOS_CORNERS)
    for kind in kinds:
        rows = results.get(kind, [])
        if not rows:
            out[kind] = [f"no request was sent ({planned} corners)"]
            continue
        absent = [p for p in corners.MOS_CORNERS if not any(r["process"] == p for r in rows)]
        parts = [f"no report for {kind}-{p} ({per_process} corners)" for p in absent]
        bad = [corner(r) for r in rows if r["status"] in ("incomplete", "unverified")]
        if bad:
            parts.append("incomplete or unverified: " + ", ".join(bad))
        if parts:
            out[kind] = parts
    return out


class Curve:
    """One corner's stitched oxide voltage and damage against command width."""

    def __init__(self, corner_key, fine, long, widths):
        self.key = corner_key
        c = M.Corner(*corner_key)
        self.corner = c
        self.status = "missing"
        self.source = "none"
        self.ox, self.dmg = {}, {}
        self.resolution = None
        self.resolution_1u = None
        self.v_ss = None
        self.model_rows = {}
        for w in widths:
            self.ox[w], self.dmg[w] = None, None
        fine_ok = fine is not None and fine["status"] == "pass"
        long_ok = long is not None and long["status"] == "pass"
        if fine_ok:
            for w in widths:
                if w <= bench.FINE_S:
                    self.ox[w] = fine["values"][f"ox_{bench.label(w)}"]
                    self.dmg[w] = fine["values"][f"dmg_{bench.label(w)}"]
        if long_ok:
            for w in widths:
                if w > bench.FINE_S:
                    self.ox[w] = long["values"][f"ox_{bench.label(w)}"]
                    self.dmg[w] = long["values"][f"dmg_{bench.label(w)}"]
            self.v_ss = long["values"][f"ox_{bench.LAST_LABEL}"]
            if fine_ok:
                shift = self.dmg[bench.FINE_S] - long["values"][f"dmg_{bench.label(bench.FINE_S)}"]
                for w in widths:
                    if w > bench.FINE_S:
                        self.dmg[w] += shift
                # Where the damage is already material (above 0.01, the 50 % point
                # being 1): below that the long step misses the edge itself.
                shared = [w for w in widths if w <= bench.FINE_S]
                ratios = [
                    (w, long["values"][f"dmg_{bench.label(w)}"] / fine["values"][f"dmg_{bench.label(w)}"])
                    for w in shared
                    if fine["values"][f"dmg_{bench.label(w)}"] > 0.01
                ]
                self.resolution = (max((abs(r - 1), w) for w, r in ratios) if ratios else None)
                self.resolution_1u = (
                    abs(long["values"]["dmg_1u"] / fine["values"]["dmg_1u"] - 1) if fine["values"]["dmg_1u"] > 0.01 else None
                )
                self.source = "fine to 200 µs, long beyond"
            else:
                self.source = "long only, step-limited settling"
        elif fine_ok:
            self.source = "fine only, to 200 µs"
        if fine_ok or long_ok:
            self.status = "pass" if (fine_ok and long_ok) else "partial"

    def damage(self, width):
        return self.dmg.get(width)


def curves(results, state, temps=None):
    """``{corner key: Curve}`` over every requested corner, fine and long stitched."""
    fine, long = rows_by(results, f"{state}_fine"), rows_by(results, state)
    out = {}
    for t in bench.bench.GRID_TEMPS_C if temps is None else temps:
        for v, a in bench.SUPPLIES:
            for p in corners.MOS_CORNERS:
                k = (p, t, v, a)
                out[k] = Curve(k, fine.get(k), long.get(k), bench.WIDTHS_S)
    return out


def damage_at(curve, width, e0_case, beta, gamma_dec):
    """A corner's damage under one model at one protocol width, or ``None``.

    Under the committed gamma the deck's integral is scaled to the E0 case; under
    another gamma the integral is rebuilt from the oxide voltage samples by
    log-linear interpolation, then scaled. Beyond the pulse the settled rate
    carries the integral on.
    """
    nominal = M.model("nominal", beta)
    m = M.model(e0_case, beta, gamma_dec)
    if curve.status == "missing":
        return None
    if width <= bench.WIDTHS_S[-1]:
        if gamma_dec is None:
            d = curve.damage(width)
            return None if d is None else M.scale_e0(d, nominal, m)
        times = [bench.EDGE_S + w for w in bench.WIDTHS_S if w <= width]
        volts = [curve.ox[w] for w in bench.WIDTHS_S if w <= width]
        if any(v is None for v in volts):
            return None
        recon = M.reconstruct(times, volts, M.model("nominal", beta, gamma_dec))
        return M.scale_e0(recon[-1], M.model("nominal", beta, gamma_dec), m)
    last = bench.WIDTHS_S[-1]
    base = damage_at(curve, last, e0_case, beta, gamma_dec)
    if base is None or curve.v_ss is None:
        return None
    return base + (width - last) * M.rate(curve.v_ss, m)


def fmt_p_mantissa(p):
    """A probability as a number of per cent, at every magnitude; the unit is the caller's."""
    if p is None:
        return "—"
    if p >= 0.9999995:
        return "> 99.9999"
    if p >= 0.9999:
        return f"{p * 100:.4f}"
    if p >= 0.99:
        return f"{p * 100:.3f}"
    if p >= 0.1:
        return f"{p * 100:.2f}"
    if p >= 1e-4:
        return f"{p * 100:.4g}"
    return f"{p * 100:.2g}"


def fmt_p(p):
    """A probability in per cent, with the sign."""
    return "—" if p is None else f"{fmt_p_mantissa(p)} %"


def fmt(x, digits=4):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return "—"
    if x == 0:
        return "0"
    return f"{x:.{digits}g}"


def fmt_time(t):
    if t is None:
        return "—"
    if t < 1e-3:
        return f"{t * 1e6:.3g} µs"
    if t < 1:
        return f"{t * 1e3:.3g} ms"
    if t < 120:
        return f"{t:.3g} s"
    if t < 7200:
        return f"{t / 60:.3g} min"
    return f"{t / 3600:.3g} h"


def reconstruction_error(curve_map):
    """``((max ratio at or beyond 1 µs, at, compared), (max ratio below 1 µs, at, compared))`` of the
    rebuilt committed-gamma integral against the deck's, over the fine samples."""
    m = M.model("nominal", 1.5)
    worst, where, early, early_at = 0.0, None, 0.0, None
    late_n = early_n = 0
    for c in curve_map.values():
        times, volts, deck, widths = [], [], [], []
        for w in bench.WIDTHS_S:
            if w > bench.FINE_S or c.ox.get(w) is None or c.damage(w) is None:
                continue
            times.append(bench.EDGE_S + w)
            volts.append(c.ox[w])
            deck.append(c.damage(w))
            widths.append(w)
        if len(times) < 3:
            continue
        recon = M.reconstruct(times, volts, m)
        for w, r, d in zip(widths, recon, deck):
            if d <= 1e-9:
                continue
            late_n, early_n = late_n + (w >= 1e-6), early_n + (w < 1e-6)
            if w >= 1e-6 and abs(r / d - 1) > worst:
                worst, where = abs(r / d - 1), (c, w)
            if w < 1e-6 and abs(r / d - 1) > early:
                early, early_at = abs(r / d - 1), (c, w)
    return (worst, where, late_n), (early, early_at, early_n)


def steady_state_check(curve_map):
    """``(max relative error, at, compared)`` of the long benches' last two decades against the settled rate."""
    worst, where, compared = 0.0, None, 0
    m = M.model("nominal", 1.5)
    for c in curve_map.values():
        a, b = c.damage(0.1), c.damage(0.5)
        if a is None or b is None or c.v_ss is None:
            continue
        slope = (b - a) / 0.4
        expect = M.rate(c.v_ss, m)
        if expect <= 0:
            continue
        compared += 1
        if where is None or abs(slope / expect - 1) > worst:
            worst, where = abs(slope / expect - 1), c
    return worst, where, compared


def constant_field_check(curve_map):
    """``(min, max, compared)`` of D(1 s) / (t50(v_ss)^-1 x 1 s): the constant-field limit with the settling
    added."""
    ratios = []
    m = M.model("nominal", 1.5)
    for c in curve_map.values():
        d = c.damage(1.0) if 1.0 in c.dmg else c.damage(bench.WIDTHS_S[-1])
        if d is None or c.v_ss is None:
            continue
        ratios.append(d / (M.rate(c.v_ss, m) * bench.WIDTHS_S[-1]))
    return (min(ratios), max(ratios), len(ratios)) if ratios else (None, None, 0)


def model_bench(results):
    """The ``model`` bench 100 ms after the edge, with the pulse still up: the plate, the filament current
    and the whole macro's VPP current after the event, and the first sample at or past D = 1. The 1 s sample
    sits on the falling edge and is not used."""
    rows = [r for r in results.get("model", []) if r["status"] == "pass"]
    out = []
    for r in rows:
        v = r["values"]
        out.append({
            "corner": r,
            "t_init": next((w for w in bench.WIDTHS_S if v[f"dmg_{bench.label(w)}"] >= 1), None),
            "pl_after": v["pl_100m"], "cn_after": v["cn_100m"], "ibit": v["ibit_100m"],
            "ivpp": v["ivpp_100m"], "iball": v["iball_100m"],
        })
    return out


def extrema(pairs, select=lambda r: True, value=lambda r: r):
    """``(min row, max row)`` by ``value`` over the selected rows, or ``(None, None)``."""
    vals = [(value(r), r) for r in pairs if select(r) and value(r) is not None]
    if not vals:
        return (None, None)
    return (min(vals, key=lambda x: x[0])[1], max(vals, key=lambda x: x[0])[1])


def stored_objects(manifest, repo_root, objects):
    return (
        f"\n[Stored objects](../../../{manifest.relative_to(repo_root)})\n\n"
        "| Object | Bytes | SHA-256 |\n|---|---:|---|\n"
        + "".join(f"| {o['name']} | {o['size']} | `{o['sha256']}` |\n" for o in objects)
    )


def record_body(text):
    """A committed record without the raw-files footer that publication appended."""
    return text.split("\n[Stored objects](")[0]


def publish(content, path, run_id, root, repo_root):
    """Store the raw files, then write the record once.

    A failed upload writes nothing, so the same run ID can be published again.
    """
    objects = evidence_store.publish_run(HERE.name, run_id, root, repo_root)
    manifest = evidence_store.manifest_path(repo_root, HERE.name, run_id)
    report.write_once(path, content + stored_objects(manifest, repo_root, objects))


def recover(run_id, repo_root, paths):
    """The record of an already stored run, from its manifest and stored inputs.

    Finishes a publication that stored the run and stopped before the record
    was written. Nothing is uploaded or submitted.
    """
    manifest = evidence_store.manifest_path(repo_root, HERE.name, run_id)
    with tempfile.TemporaryDirectory() as tmp:
        root = evidence_store.fetch_run(HERE.name, run_id, repo_root, dest=Path(tmp) / run_id)
        content = render(*load(root, paths), params())
    return content + stored_objects(manifest, repo_root, json.loads(manifest.read_text())["entries"])


CORNER_COLUMNS = (
    "state", "e0_case", "beta", "gamma_dec_per_mvcm", "process", "temp_c", "vdd_v", "vpp_v", "width_s",
    "damage", "p_initiate", "mc_successes", "mc_trials",
)


def corner_rows(results, temps):
    """Every corner, state, model and tabulated width: damage, probability and Monte Carlo count.

    Probabilities are fractions here, not per cent. A corner without a reading
    keeps its row, with empty damage and probability and no trials.
    """
    for state in ("intact", "peers"):
        for c in curves(results, state, temps).values():
            tqs = {beta: sorted(M.draws(c.corner, beta)) for beta in M.BETAS}
            for e0_case in M.E0_CASES:
                for beta in M.BETAS:
                    for g in (None, *M.GAMMA_DEC[1:]):
                        for width in WIDTHS:
                            d = damage_at(c, width, e0_case, beta, g)
                            yield (
                                state, e0_case, beta, M.committed_decades() if g is None else g, *c.key, width,
                                "" if d is None else d,
                                "" if d is None else M.initiate(d, beta),
                                0 if d is None else bisect.bisect_right(tqs[beta], d),
                                0 if d is None else len(tqs[beta]),
                            )


def yield_rows(curve_map, e0_case, beta, gamma_dec):
    """Per pin voltage and width: worst and mean model yield, pooled Monte Carlo, corners without a reading."""
    rows = []
    for vpp in VPP_PIN:
        subset = [c for c in curve_map.values() if c.key[3] == vpp]
        cells = []
        for width in WIDTHS:
            damages = [(c, damage_at(c, width, e0_case, beta, gamma_dec)) for c in subset]
            have = [(c, d) for c, d in damages if d is not None]
            if not have:
                cells.append({"width": width, "worst": None, "mean": None, "k": 0, "n": 0,
                              "no_reading": len(subset), "corners": len(subset)})
                continue
            yields = [M.initiate(d, beta) for _, d in have]
            k = n = 0
            for c, d in have:
                a, b = M.mc_frequency(c.tqs[beta], d)
                k, n = k + a, n + b
            cells.append({
                "width": width, "worst": min(yields), "mean": statistics.fmean(yields),
                "k": k, "n": n, "no_reading": len(subset) - len(have), "corners": len(subset),
            })
        rows.append((vpp, cells))
    return rows


def covered(cell):
    """The mark on a worst-corner figure that is a minimum over only part of the requested corners."""
    if cell["worst"] is None or not cell["no_reading"]:
        return ""
    return f" ({cell['corners'] - cell['no_reading']}/{cell['corners']} corners)"


def yield_table(curve_map, e0_case, beta, gamma_dec, title):
    out = [f"**{title}** Per cent.", "", "| Pin V | " + " | ".join(WIDTH_LABELS) + " |",
           "|---|" + "---|" * len(WIDTHS)]
    for vpp, cells in yield_rows(curve_map, e0_case, beta, gamma_dec):
        out.append(f"| {vpp:g} V | " + " | ".join(fmt_p_mantissa(c["worst"]) + covered(c) for c in cells) + " |")
    out.append("")
    return out


def mc_table(curve_map, e0_case, beta, gamma_dec, title):
    out = [f"**{title}** Worst-corner model yield against the pooled Monte Carlo frequency with its 95 % Wilson "
           "interval; corners without a reading are inconclusive and counted.", "",
           "| Pin V | Width | Model, worst corner | Model, mean | MC successes | Failures | Trials | Inconclusive | MC frequency [95 % Wilson] |",
           "|---|---|---:|---:|---:|---:|---:|---:|---|"]
    for vpp, cells in yield_rows(curve_map, e0_case, beta, gamma_dec):
        for c in cells:
            label_ = WIDTH_LABELS[WIDTHS.index(c["width"])]
            if c["worst"] is None:
                out.append(f"| {vpp:g} V | {label_} | — | — | 0 | 0 | 0 | {c['no_reading']} | — |")
                continue
            lo, hi = M.wilson(c["k"], c["n"])
            out.append(
                f"| {vpp:g} V | {label_} | {fmt_p(c['worst'])}{covered(c)} | {fmt_p(c['mean'])} | "
                f"{c['k']} | {c['n'] - c['k']} | {c['n']} | {c['no_reading']} | {fmt_p(c['k'] / c['n'])} [{fmt_p(lo)}, {fmt_p(hi)}] |"
            )
    out.append("")
    return out


def corner_table(curve_maps, title):
    """Damage at 1 us and 10 us of every corner, both states: where the corners differ."""
    out = [f"**{title}** The median instance's damage under the committed constants at the widths "
           "where the settling separates corners; at longer widths every corner of a pin is at the pin.", ""]
    for vpp in VPP_PIN:
        out += [f"{vpp:g} V pin", "", "| Process | °C | VDD | Intact peers, 1 µs | Intact peers, 10 µs | Formed peers, 1 µs | Formed peers, 10 µs |",
                "|---|---:|---:|---:|---:|---:|---:|"]
        for c in curve_maps[0].values():
            if c.key[3] != vpp:
                continue
            cells = []
            for curve_map in curve_maps:
                cur = curve_map[c.key]
                for w in (1e-6, 1e-5):
                    d = cur.damage(w)
                    cells.append("—" if d is None else fmt(d, 3))
            out.append(f"| {c.key[0]} | {c.key[1]:g} | {c.key[2]:g} | " + " | ".join(cells) + " |")
        out.append("")
    return out


def mc_agreement(*curve_maps):
    """``(compared, max |MC - model|)`` over resolvable cells of every E0 case and shape, in each state given."""
    compared, worst = 0, 0.0
    for curve_map in curve_maps:
        for e0_case in M.E0_CASES:
            for beta in M.BETAS:
                for _, cells in yield_rows(curve_map, e0_case, beta, None):
                    for c in cells:
                        if c["n"] and M.RESOLVABLE[0] <= c["mean"] <= M.RESOLVABLE[1]:
                            compared += 1
                            worst = max(worst, abs(c["k"] / c["n"] - c["mean"]))
    return compared, worst


def summary_rows(curve_map, state_label):
    """Width for the worst corner to reach 99.99 %, 99 % and 50 %, per model and pin."""
    out = ["| E0 case | β | γ dec/(MV/cm) | State | Pin V | 99.99 % reached | 99 % reached | 50 % reached |",
           "|---|---:|---:|---|---:|---|---|---|"]
    for e0_case in M.E0_CASES:
        for beta in M.BETAS:
            for g in (None, *M.GAMMA_DEC[1:]):
                for vpp in VPP_PIN:
                    subset = [c for c in curve_map.values() if c.key[3] == vpp]
                    cells = " | ".join(crossing(subset, e0_case, beta, g, t) for t in (0.9999, 0.99, 0.5))
                    out.append(f"| {e0_case} | {beta:g} | {fmt(M.committed_decades() if g is None else g, 4)} | {state_label} | {vpp:g} V | {cells} |")
    return out


def extended_crossing(curve, e0_case, beta, gamma_dec, target):
    """The width past the pulse's last sample at which a corner reaches ``target``, on the settled rate."""
    last = bench.WIDTHS_S[-1]
    base = damage_at(curve, last, e0_case, beta, gamma_dec)
    if base is None or curve.v_ss is None:
        return None
    rate = M.rate(curve.v_ss, M.model(e0_case, beta, gamma_dec))
    return last + max(0.0, M.tq(target, beta) - base) / rate


def crossing(subset, e0_case, beta, gamma_dec, target):
    """Where the worst of the requested corners reaches ``target``.

    Up to the last sample of the pulse: the bracket between two samples, or an
    upper bound if the first sample is already there. Beyond it: solved on the
    settled-rate extension. A figure is for the full grid only when every
    requested corner has the readings; otherwise it is labelled as the measured
    subset's.
    """
    previous, known = None, []
    for width in CROSS_WIDTHS:
        damages = [(c, damage_at(c, width, e0_case, beta, gamma_dec)) for c in subset]
        have = [(c, d) for c, d in damages if d is not None]
        if not have:
            continue
        known.append((width, have))
        if min(M.initiate(d, beta) for _, d in have) >= target:
            text = f"≤ {fmt_time(width)}" if previous is None else f"{fmt_time(previous)} to {fmt_time(width)}"
            return partial(text, len(have), len(subset))
        previous = width
    if not known:
        return "—"
    have = [c for c, _ in known[-1][1]]
    times = [extended_crossing(c, e0_case, beta, gamma_dec, target) for c in have]
    times = [(t, c) for t, c in zip(times, have) if t is not None]
    if not times:
        return partial(f"not by {fmt_time(known[-1][0])}", len(have), len(subset))
    worst = max(t for t, _ in times)
    longest = M.PROTOCOL_WIDTHS_S[-1]
    if worst <= longest:
        return partial(fmt_time(worst), len(times), len(subset))
    at_longest = min(M.initiate(damage_at(c, longest, e0_case, beta, gamma_dec), beta) for _, c in times)
    return partial(
        f"{fmt_time(worst)} (beyond the {longest:g} s interface; {fmt_p(at_longest)} at {longest:g} s)",
        len(times), len(subset),
    )


def partial(text, have, requested):
    """``text`` as it stands for the full grid, or marked as the measured subset's."""
    if have == requested:
        return text
    return f"incomplete grid; {have}/{requested} corners measured: {text}"


def oxide_table(curve_map, title):
    """Pin against cell voltage: the settled oxide and the oxide at 1 µs, extremes over each pin's corners."""
    out = [f"**{title}**", "", "| Pin V | Settled oxide V, min … max | Pin less settled oxide V, max | Oxide at 1 µs V, min | Corner at 1 µs | Oxide at 10 µs V, min | Corner at 10 µs |",
           "|---|---|---:|---:|---|---:|---|"]
    for vpp in VPP_PIN:
        subset = [c for c in curve_map.values() if c.key[3] == vpp and c.status != "missing"]
        settled = [c.v_ss for c in subset if c.v_ss is not None]
        one = [(c.ox[1e-6], c) for c in subset if c.ox.get(1e-6) is not None]
        ten = [(c.ox[1e-5], c) for c in subset if c.ox.get(1e-5) is not None]
        if not settled or not one:
            out.append(f"| {vpp:g} V | — | — | — | — | — | — |")
            continue
        o = min(one, key=lambda x: x[0])
        t = min(ten, key=lambda x: x[0]) if ten else (None, None)
        out.append(
            f"| {vpp:g} V | {fmt(min(settled))} … {fmt(max(settled))} | {fmt(vpp - min(settled))} | {fmt(o[0])} | {corner_of(o[1])} | "
            f"{fmt(t[0])} | {corner_of(t[1]) if t[1] else '—'} |"
        )
    out.append("")
    return out


def corner_of(c):
    return f"{c.key[0]} {c.key[1]:g} °C {c.key[2]:g}/{c.key[3]:g} V"


def resolution_table(curve_map, title):
    """Fine against long damage over the shared 200 µs where the damage is material."""
    both = [c for c in curve_map.values() if c.source == "fine to 200 µs, long beyond"]
    if not both:
        return [f"**{title}** Unavailable: no corner has both benches.", ""]
    pairs = [(c, c.resolution) for c in both if c.resolution is not None]
    at_1u = [c.resolution_1u for c in both if c.resolution_1u is not None]
    if at_1u:
        first = (f"at 1 µs the long bench's 1 ms step over-reads the fine bench's damage by at most "
                 f"{fmt(100 * max(at_1u), 3)} % ({len(at_1u)} corners with a damage above 0.01 there)")
    else:
        first = "the check at 1 µs is unavailable (no corner has a damage above 0.01 there)"
    if pairs:
        worst = max(pairs, key=lambda x: x[1][0])
        rest = (f"at any shared sample of the first 200 µs with a damage above 0.01 the two differ by at most "
                f"{fmt(100 * worst[1][0], 3)} % ({len(pairs)} corners; {fmt_time(worst[1][1])}, {corner_of(worst[0])})")
    else:
        rest = "the check over the first 200 µs is unavailable (no shared sample has a damage above 0.01)"
    return [
        f"**{title}** Over the {len(both)} corners with both benches, {first}; {rest}. The long bench's step "
        "misses part of the edge, where the rate turns over decades in 100 ns. The curves above take those "
        "samples from the fine bench and the long bench's growth beyond 200 µs.",
        "",
    ]


def render(provenance, results, versions, hashes, warnings, P):
    temps = provenance["temperatures_c"]
    intact, peers = curves(results, "intact", temps), curves(results, "peers", temps)
    for curve_map in (intact, peers):
        for c in curve_map.values():
            c.tqs = {beta: M.draws(c.corner, beta) for beta in M.BETAS}
    g = M.committed_decades()
    planned = planned_per_bench(provenance)
    per_pin = planned // len(VPP_PIN)
    temp_list = ", ".join(f"{t:g}".replace("-", "−") for t in sorted(temps))
    counts = ledger(results, bench.KINDS, planned)
    missing = missing_list(results, bench.KINDS, planned)
    out = [
        f"# Compact macro programming-yield record `{provenance['run']}`",
        "",
        "Per-cell probability that the addressed cell's oxide initiates breakdown against the command "
        "width, for the [proposed compact bias](../../../spec/compact-macro-bias-decision.md) "
        "(PROPOSED, not ratified) at `VPP` 8.09, 8.49 and 8.75 V. The breakdown constants are assumed; "
        "every probability here is arithmetic on them, not a measured yield.",
        "",
        "- Run by Loom agents for #926. UTC start and git revision in ID. "
        f"Dirty tree = {provenance['dirty']}.",
        f"- `klt {provenance['klt']}`, backend `{provenance['backend']}`, ngspice {', '.join(versions) or '?'}.",
        f"- gf180mcuD at open_pdks `{provenance['revision']}`.",
        f"- [Yield driver](../run_experiment.py) SHA-256 `{provenance['driver']}`; "
        f"[disturb driver](../../compact-macro-disturb/run_experiment.py) `{provenance['disturb_driver']}`; "
        f"[bias driver](../../compact-macro-bias/run_experiment.py) `{provenance['bias_driver']}`; "
        f"`design/breakdown/breakdown_params.spice` `{provenance['params']}`.",
        "- [Method, assumptions and reproduction](../README.md). The circuit is the #925 bench's reduced array model.",
        "",
        "## 1. Grid and ledgers",
        "",
        f"Each bench crosses typical, ff, ss, fs and sf at {temp_list} °C with the nine zipped VDD/VPP "
        f"pairs 3.0, 3.3 and 3.6 V against 8.09, 8.49 and 8.75 V: {planned} corners. The pulse is 1 s of `PROG` high, "
        "the protocol's first-pulse maximum; 10 s and 100 s are extended from the settled rate.",
        "",
        "| Bench | State or change | Measured | Incomplete or unverified | Missing | Planned |",
        "|---|---|---:|---:|---:|---:|",
    ]
    what = {
        "intact": "peers intact, cell never forms, 1 s", "peers": "21 peers formed, cell never forms, 1 s",
        "intact_fine": "as `intact`, to 210 µs at a 10 ns step", "peers_fine": "as `peers`, to 210 µs at a 10 ns step",
        "model": "peers intact, cell forms at D = 1, 1 s",
    }
    for kind in bench.KINDS:
        if kind not in counts:
            out.append(f"| {kind} | {what[kind]} | 0 | 0 | {planned} | {planned} |")
            continue
        p, i, m, n = counts[kind]
        out.append(f"| {kind} | {what[kind]} | {p} | {i} | {m} | {n} |")
    out += ["", f"Stitched curves, intact peers: {sum(c.status == 'pass' for c in intact.values())} complete, "
           f"{sum(c.status == 'partial' for c in intact.values())} partial, "
           f"{sum(c.status == 'missing' for c in intact.values())} none. Formed peers: "
           f"{sum(c.status == 'pass' for c in peers.values())} complete, "
           f"{sum(c.status == 'partial' for c in peers.values())} partial, "
           f"{sum(c.status == 'missing' for c in peers.values())} none.", ""]
    absent = {k: v for k, v in missing.items() if v}
    if absent:
        out.append("Corners not measured, kept in every denominator:")
        out.append("")
        for kind, parts in absent.items():
            for part in parts:
                out.append(f"- **{kind}**: {part}")
        out.append("")
    if warnings:
        out.append("Engine warnings on corners that completed: " + "; ".join(
            f"{name}: {len(found)} corner(s)" for name, found in sorted(warnings.items())) + ".")
        out.append("")
    out += [
        "## 2. Inputs",
        "",
        "| Input | Value | Kind |",
        "|---|---:|---|",
        f"| Oxide thickness `c1_bd_tox` | {P['c1_bd_tox=value'] * 1e9:g} nm | {P['c1_bd_tox']} |",
        f"| Median field at `bd_tref`, `bd_ebd` | {P['bd_ebd=value'] / 1e8:g} MV/cm at {P['bd_tref=value'] * 1e6:g} µs | {P['bd_ebd']} |",
        f"| Field acceleration `bd_gam` | {g:.4f} decades per MV/cm (`{P['bd_gam=value']:g}` m/V) | {P['bd_gam']} |",
        f"| Weibull shape `bd_beta` | {P['bd_beta=value']:g} | {P['bd_beta']} |",
        f"| Completion time `bd_tcomp` | {P['bd_tcomp=value'] * 1e9:g} ns | {P['bd_tcomp']} |",
        "| Intrinsic shape β = 3.2 | compared, not committed | assumed (#922) |",
        "| γ = 3.27 and 4 decades per MV/cm | compared, not committed | assumed (#922) |",
        "| E0 + 2 MV/cm, variant B | per-run assumptions, `breakdown_params.spice` unchanged | assumed |",
        "| Variant B's anchor | model median at a 1 V/s ramp equals S1 typ (9.0 V) | assumed |",
        "| Model area | 1 µm² (`A0`), the committed cell capacitor default | assumed |",
        "| Oxide capacitor | 1.232 fF, ideal, no oxide leakage | assumed |",
        "| Word-select edge | 200 ns, the parent's fastest assumed | assumed |",
        f"| Monte Carlo | {M.MC_N} draws per corner and shape, seeded from {M.MC_SEED} and the corner's process, temperature, VDD and VPP | numerical |",
        "",
        "The damage is `af_breakdown`'s E-model rate for the median instance, `exp(min(γ(E − E_bd), x_max))/t_ref` "
        "with `E = V_ox/t_ox`, integrated in the deck over the simulated oxide voltage `PL − CN`, without the "
        "completion term. A cell of quantile `tq` initiates when the damage reaches `tq`; `tq` is Weibull with "
        "shape `bd_beta` and median 1, so the per-cell probability at damage `D` is `1 − 2^(−D^β)`.",
        "",
        "## 3. Pin against cell voltage",
        "",
    ]
    out += oxide_table(intact, "Intact peers (`intact`).")
    out += oxide_table(peers, "21 formed peers (`peers`).")
    loss_i = max((c.key[3] - c.v_ss for c in intact.values() if c.v_ss is not None), default=None)
    loss_p = max((c.key[3] - c.v_ss for c in peers.values() if c.v_ss is not None), default=None)
    one_p = [(c.key[3] - c.ox[1e-6], c) for c in peers.values() if c.ox.get(1e-6) is not None]
    one_i = [c.key[3] - c.ox[1e-6] for c in intact.values() if c.ox.get(1e-6) is not None]
    ten_p = [c.key[3] - c.ox[1e-5] for c in peers.values() if c.ox.get(1e-5) is not None]
    if one_p and one_i and ten_p and loss_i is not None and loss_p is not None:
        w = max(one_p, key=lambda x: x[0])
        out += [
            "Reading. At DC the oxide sits at the pin to within "
            f"{fmt(loss_i * 1e6, 3)} µV with intact peers and {fmt(loss_p * 1e6, 3)} µV with 21 formed peers, "
            "the parent's leakage-times-resistance loss through the selector and the limiter: it does not move "
            "a yield curve. What moves it is the first microsecond. With intact peers the floating `CN` has "
            f"settled by 1 µs at every corner (at most {fmt(max(one_i), 3)} V below the pin). With "
            f"21 formed peers on the plate the slow corners are still {fmt(w[0], 3)} V below the pin at 1 µs "
            f"({corner_of(w[1])}) and at the pin by 10 µs (at most {fmt(max(ten_p), 3)} V below). That settling, "
            "not the ballast, is the limiter of the 1 µs pulse: the oxide voltage, and so the rate, is below "
            "the pin for part of it. In E-model terms each 0.1 V of it costs a factor of "
            f"{fmt(10 ** (g * 0.1 / (M.OX.CANDS[1]['tox'] * 1e8)), 3)} in time at the committed γ.",
            "",
        ]
    out += [
        "## 4. Yield against width: committed E0, β = 1.5, committed γ",
        "",
        f"Worst corner over each pin's {per_pin} requested corners (five processes, {temp_list} °C, three VDD). "
        "A dash is no "
        "reading. Each figure is a model probability per cell. A figure followed by a corner count is the "
        "minimum over the measured corners only. The damage, probability and Monte Carlo count of each "
        "single corner at every width, E0 case, β and γ are exported from the stored inputs by the reducer's "
        "`--corners` mode (see the [method](../README.md)).",
        "",
    ]
    out += yield_table(intact, "nominal", 1.5, None, "Intact peers (`intact`).")
    out += yield_table(peers, "nominal", 1.5, None, "21 formed peers (`peers`).")
    out += mc_table(intact, "nominal", 1.5, None, "Monte Carlo check, intact peers.")
    out += mc_table(peers, "nominal", 1.5, None, "Monte Carlo check, 21 formed peers.")
    out += corner_table((intact, peers), "Corner-specific damage, committed E0.")
    out += [
        "## 5. E0 variants at β = 1.5 and the committed γ",
        "",
    ]
    for e0_case in ("E0+2", "variant B"):
        out += yield_table(intact, e0_case, 1.5, None, f"{e0_case}, intact peers.")
        out += yield_table(peers, e0_case, 1.5, None, f"{e0_case}, 21 formed peers.")
    out += mc_table(intact, "E0+2", 1.5, None, "Monte Carlo check, E0 + 2 MV/cm, intact peers.")
    out += mc_table(intact, "variant B", 1.5, None, "Monte Carlo check, variant B, intact peers.")
    out += mc_table(peers, "E0+2", 1.5, None, "Monte Carlo check, E0 + 2 MV/cm, 21 formed peers.")
    out += mc_table(peers, "variant B", 1.5, None, "Monte Carlo check, variant B, 21 formed peers.")
    out += [
        "## 6. Where each curve reaches its tail",
        "",
        "The width at which the worst corner reaches 99.99 %, 99 % and 50 % of cells initiated. Up to the last "
        f"sample of the pulse ({fmt_time(bench.WIDTHS_S[-1])}) it is given as the bracket between two samples "
        "(1, 2 and 5 in each decade), or as an upper bound where the first sample is already there. Beyond that "
        "it is solved on the settled-rate extension, so it is not a simulated pulse. A time beyond 100 s is "
        "outside the pulse interface; it is given with the yield at 100 s. A tail is stated for the full grid only when "
        "every requested corner has the readings.",
        "",
    ]
    out += summary_rows(intact, "intact")
    out += ["", *summary_rows(peers, "21 formed"), ""]
    out += [
        "### The β = 3.2 and γ comparisons at the three tails",
        "",
        "Worst corner per pin, committed E0, intact peers: the width for 99.99 %.",
        "",
        "| β | γ dec/(MV/cm) | 8.09 V | 8.49 V | 8.75 V |",
        "|---:|---:|---|---|---|",
    ]
    for beta in M.BETAS:
        for g_ in (None, *M.GAMMA_DEC[1:]):
            cells = []
            for vpp in VPP_PIN:
                subset = [c for c in intact.values() if c.key[3] == vpp]
                cells.append(crossing(subset, "nominal", beta, g_, 0.9999))
            out.append(f"| {beta:g} | {fmt(g if g_ is None else g_, 4)} | " + " | ".join(cells) + " |")
    out += [
        "",
        "## 7. Constant-field reference quantiles",
        "",
        f"Seconds of 8.09 V across a 1 µm² oxide after which {M.Q_TAIL * 100:g} % of cells have initiated, "
        "by `Model.lifetime` with `V_off` = 0 and the committed `bd_gam`: the issue's table reproduced or "
        "corrected, then the same at the recorded settled cell voltage of each pin.",
        "",
        "| E0 case | γ dec/(MV/cm) | β = 1.5 | β = 3.2 |",
        "|---|---:|---:|---:|",
    ]
    for e0_case in M.E0_CASES:
        for g_ in (None, *M.GAMMA_DEC[1:]):
            cells = [fmt_time(M.tail_time(8.09, M.model(e0_case, beta, g_))) for beta in M.BETAS]
            out.append(f"| {e0_case} | {fmt(g if g_ is None else g_, 4)} | " + " | ".join(cells) + " |")
    out += [
        "",
        "The issue's table (1.032 µs / 2.579 µs, 1.032 s / 2.579 s, 681.6 s / 1703.7 s) was computed at "
        f"γ of about 3 decades per MV/cm, not the committed `bd_gam` its caption names. At exactly 3 this "
        "reduction gives "
        + ", ".join(
            f"{e0_case} {fmt_time(M.tail_time(8.09, M.model(e0_case, 1.5, 3.0)))} / {fmt_time(M.tail_time(8.09, M.model(e0_case, 3.2, 3.0)))}"
            for e0_case in M.E0_CASES
        ) + " (β = 1.5 / 3.2); the table above, at the committed γ, is the correction and matches the "
        "champion's recomputation on #926. Variant B's E0 follows its anchor, the model median at "
        f"{M.OX.RAMP_S1:g} V/s equal to S1 typ: a slower assumed ramp raises E0 and lengthens every figure, "
        "and each γ re-anchors it, which is why the variant B row moves with γ while `E0` + 2 does not.",
        "",
        "| Pin V | Settled oxide V, worst corner | E0 + 2, β 1.5 | Variant B, β 1.5 |",
        "|---|---:|---:|---:|",
    ]
    for vpp in VPP_PIN:
        subset = [c for c in intact.values() if c.key[3] == vpp and c.v_ss is not None]
        if not subset:
            out.append(f"| {vpp:g} V | — | — | — |")
            continue
        w = min(subset, key=lambda c: c.v_ss)
        out.append(
            f"| {vpp:g} V | {fmt(w.v_ss)} ({corner_of(w)}) | {fmt_time(M.tail_time(w.v_ss, M.model('E0+2', 1.5)))} | "
            f"{fmt_time(M.tail_time(w.v_ss, M.model('variant B', 1.5)))} |"
        )
    out += [
        "",
        "## 8. Checks",
        "",
    ]
    states = (("intact peers", intact), ("formed peers", peers))
    recon_text, early_text, settled_text = [], [], []
    for label_, curve_map in states:
        (err, at, n), (early, _, early_n) = reconstruction_error(curve_map)
        recon_text.append(
            f"{label_}: {fmt(100 * err, 3)} % at worst over {n} samples"
            + (f" ({corner_of(at[0])}, {fmt_time(at[1])})" if at else "")
            if n else f"{label_}: unavailable (no eligible sample)"
        )
        early_text.append(
            f"{label_}: {fmt(100 * early, 3)} % over {early_n} samples" if early_n
            else f"{label_}: unavailable (no eligible sample)"
        )
        s_err, s_at, s_n = steady_state_check(curve_map)
        settled_text.append(
            f"{label_}: within {fmt(100 * s_err, 3)} % at worst over {s_n} corners ({corner_of(s_at)})" if s_n
            else f"{label_}: unavailable (no eligible corner)"
        )
    cf_lo, cf_hi, cf_n = constant_field_check(intact)
    compared, mc_dev = mc_agreement(intact, peers)
    out += resolution_table(intact, "Time resolution, intact peers.")
    out += resolution_table(peers, "Time resolution, formed peers.")
    out += [
        "**Stress-integral reconstruction.** The committed-γ integral rebuilt from the oxide voltage samples "
        "by log-linear interpolation of the rate, against the deck's integrator, from 1 µs on: "
        + "; ".join(recon_text)
        + ". Below 1 µs, inside the 200 ns edge: "
        + "; ".join(early_text)
        + ". The γ = 3.27 and 4 curves are built this way, and these figures check the method at the committed "
        "γ only. They do not bound its error at another γ, where the rate is steeper in voltage and the sparse "
        "samples weigh more: treat the γ = 3.27 and 4 figures that depend on the first few microseconds as "
        "indicative (see the [method](../README.md)). For the committed E0 the committed-γ curve is the deck's "
        "own integral and needs no reconstruction.",
        "",
        "**Settled rate.** Over the long benches' last two decades (100 ms to 500 ms) the damage grows at "
        "the rate of the settled oxide, which is what carries 10 s and 100 s. " + "; ".join(settled_text) + ".",
        "",
        (f"**Constant-field limit.** With the oxide held at its settled value from the edge, 1 s of damage "
         f"would be `t50⁻¹` of that value; over {cf_n} intact-peer corners the recorded 1 s damage is "
         f"{fmt(cf_lo, 6)} to {fmt(cf_hi, 6)} of it, below 1 by the first microseconds spent below the pin. "
         "The constant-field quantiles of section 7 are this limit.") if cf_n else
        "**Constant-field limit.** Unavailable: no intact-peer corner has a 1 s damage and a settled voltage.",
        "",
        ((f"**Monte Carlo against the model.** Over {compared} cells (both peer states, every E0 case and β, "
          "committed γ) with a mean probability between "
          f"{M.RESOLVABLE[0]:g} and {M.RESOLVABLE[1]:g}, the pooled Monte Carlo frequency differs from the mean "
          f"model probability by at most {fmt(mc_dev, 3)}.") if compared else
         "**Monte Carlo against the model.** Unavailable: no cell has a mean probability between "
         f"{M.RESOLVABLE[0]:g} and {M.RESOLVABLE[1]:g}.")
        + f" Beyond that band the Monte Carlo cannot resolve the tail: with {M.MC_N} draws per corner a cell "
        f"with no failure bounds its lower 95 % Wilson limit at {fmt_p(M.wilson(M.MC_N, M.MC_N)[0])}, and "
        f"#922's 99.99 % needs about {fmt(M.zero_failure_n(M.Q_TAIL), 4)} zero-failure trials. The tail figures "
        "are the model's, not frequencies.",
        "",
        "## 9. Initiation against completion (`model` bench)",
        "",
    ]
    events = model_bench(results)
    if not events:
        out += ["Not measured in this run. Completion is the disturb record's `p176_model` "
                "(60 of 60 corners at the three zipped pairs) and the parent's post-breakdown DC states.", ""]
    else:
        init = sorted(e["t_init"] for e in events if e["t_init"] is not None)
        ib = extrema(events, value=lambda e: e["ibit"])
        pl = extrema(events, value=lambda e: e["pl_after"])
        iv = extrema(events, value=lambda e: e["ivpp"])
        cn = extrema(events, value=lambda e: e["cn_after"])
        intact_iv = extrema(
            (r for r in results.get("intact", []) if r["status"] == "pass"), value=lambda r: r["values"]["ivpp_100m"]
        )

        out += [
            f"{len(events)} of {planned} corners measured, read 100 ms after the edge with the pulse "
            "still up. The median instance initiates when its damage reaches 1, "
            + (f"at the first sample at or past it between {fmt_time(init[0])} and {fmt_time(init[-1])} after the "
               f"edge ({len(init)} corners; long-bench samples, 0.2 µs apart there)" if init
               else "which no measured corner reaches at a recorded sample")
            + ". The state then ramps with the damage over one further unit and the filament "
            "conducts: the plate collapses and the ballast sets the current.",
            "",
            "| Reading, 100 ms | Min | Max |",
            "|---|---:|---:|",
            f"| Filament current through the bit, µA | {fmt(1e6 * ib[0]['ibit'])} ({corner(ib[0]['corner'])}) | {fmt(1e6 * ib[1]['ibit'])} ({corner(ib[1]['corner'])}) |",
            f"| Plate after the event, V | {fmt(pl[0]['pl_after'])} ({corner(pl[0]['corner'])}) | {fmt(pl[1]['pl_after'])} ({corner(pl[1]['corner'])}) |",
            f"| Bit `CN` after the event, V | {fmt(cn[0]['cn_after'])} | {fmt(cn[1]['cn_after'])} |",
            f"| Whole-macro `VPP` current, µA | {fmt(1e6 * iv[0]['ivpp'])} | {fmt(1e6 * iv[1]['ivpp'])} |",
            f"| Same, before any event (`intact`), µA | {fmt(1e6 * intact_iv[0]['values']['ivpp_100m']) if intact_iv[0] else '—'} | {fmt(1e6 * intact_iv[1]['values']['ivpp_100m']) if intact_iv[1] else '—'} |",
            "",
            "Reading. Initiation by the command deadline (D ≥ 1) is what the yield tables count. Completion "
            "is shown here for the committed E0 only. The plate does not fall to a fixed level: the ballast "
            "drops `VPP` less the filament's share, so the plate lands lower where the ballast resistance is "
            "lower and the current higher, and the filament current is set by the ballast, not by a "
            "compliance limit, of which none is modelled. With 21 formed peers the inhibited columns feed a "
            "formed bit from `VDD` as well; the parent's DC bench records up to 371 µA at −3σ there, against "
            "94 µA through the ballast alone, and the stored plate charge flows into the filament during the "
            "collapse, which this 1 ms step does not resolve. No sense margin follows: #928 owns macro read "
            "margin.",
            "",
        ]
    out += [
        "## 10. Model limits",
        "",
        "- The breakdown constants are assumed, shared by all cells, without temperature or process "
        "dependence. Process, temperature and VDD enter only through the circuit: the settling and the "
        "settled oxide voltage.",
        "- Device mismatch of the stock models is not sampled. The Monte Carlo draws the per-cell breakdown "
        "quantile only, which is the stochastic breakdown itself.",
        "- The oxide capacitor is ideal: no oxide leakage, no defect population, no area. The model area is "
        "the 1 µm² default, not a drawn value.",
        "- The reduced array model, the ideal CAS capacitors, the plate shunt and the well areas are the "
        "parent's assumptions. The driver's delay from the accepted `PROG` edge to select is not modelled; "
        "the width is counted from the start of the select edge.",
        "- The γ = 3.27 and 4 curves are reconstructions from samples, validated at the committed γ only. "
        "The 10 s and 100 s points are extensions at the settled rate, not simulated pulses.",
        "- These are conditional per-cell model probabilities. They do not establish the measured yield of "
        "11,264 cells, and nothing here relaxes the bias record or the spec.",
        "",
    ]
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    parser.add_argument("--publish", action="store_true", help="Store raw files via the configured broker and write the record")
    parser.add_argument(
        "--replay",
        action="store_true",
        help="Read only: restore the stored raw files if absent, re-render, and compare with the committed record",
    )
    parser.add_argument(
        "--corners",
        action="store_true",
        help="Read only: restore the stored raw files if absent and print the per-corner curves as CSV",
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
    read_only = args.replay or args.corners
    if read_only and (args.publish or args.finalize_stopped):
        parser.error("--replay and --corners are read only")
    if args.replay and args.corners:
        parser.error("choose one of --replay and --corners")
    if args.publish and path.exists():
        parser.error(f"record already exists at {path}")
    stored = evidence_store.manifest_path(repo_root, HERE.name, args.run_id).is_file()
    if args.publish and stored:
        # An earlier publication stored the run but did not finish the record.
        report.write_once(path, recover(args.run_id, repo_root, pdk.resolve_pdk()))
        return
    if stored and not (root / "provenance.json").is_file():
        evidence_store.fetch_run(HERE.name, args.run_id, repo_root, dest=root)
    paths = pdk.resolve_pdk()
    loaded = load(root, paths, stopped=args.finalize_stopped)
    if args.corners:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(CORNER_COLUMNS)
        writer.writerows(corner_rows(loaded[1], loaded[0]["temperatures_c"]))
        return
    content = render(*loaded, params())
    if args.publish:
        publish(content, path, args.run_id, root, repo_root)
    elif args.replay:
        sys.stdout.write(content)
        same = path.is_file() and record_body(path.read_text()) == content
        print(f"Replay {'matches' if same else 'DIFFERS from'} the body of {path.name}", file=sys.stderr)
        sys.exit(0 if same else 1)
    else:
        sys.stdout.write(content)
        print(f"Preview only; {path.name} is written by --publish", file=sys.stderr)


if __name__ == "__main__":
    main()
