"""Render the record of one sim/compact-macro-periphery run.

    python3 -I sim/compact-macro-periphery/record.py <run-id>            preview
    python3 -I sim/compact-macro-periphery/record.py <run-id> --publish  write records/<run-id>.md

Reads the run's staged requests and saved klt reports under ``.work/<run-id>/``,
re-derives each deck's screens from the committed generator, counts every planned
corner, and writes one append-only record under ``records/``. The committed
netlists the run staged are compared with the ones in ``design/netlists/`` now:
a record whose netlists have since changed says so and is not written.
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import deck_runner, pdk, report  # noqa: E402
from harness.modload import load_module

bench = load_module(HERE / "run_experiment.py", "compact_periphery")
REPO_ROOT = HERE.parents[1]


def read_json(path: Path):
    if path.suffix == ".gz":
        with gzip.open(path, "rt") as fh:
            return json.load(fh)
    return json.loads(path.read_text())


def load(root: Path):
    prov = read_json(root / "provenance.json")
    decks, rows, warnings = {}, [], []
    for process in prov["processes"]:
        directory = root / f"top-{process}"
        request = read_json(directory / "request.json")
        saved = directory / "report.json.gz"
        if not saved.exists() and (directory / bench.SUBMIT_ERROR).exists():
            warnings.append(f"{process}: not run ({read_json(directory / bench.SUBMIT_ERROR)['diagnostic'][:120]})")
            rows += [{"process": process, "temp": t, "vdd": v, "vpp": a, "status": "missing"}
                     for t in request["corners"]["temperature_c"]
                     for v, a in zip(request["corners"]["supply_v"]["vdd"], request["corners"]["supply_v"]["vpp"])]
            continue
        _, _, limits = bench.deck(process, prov["variant_dir"], "batch", request["corners"]["temperature_c"],
                                  max_workers=bench.BATCH_WORKERS)
        result = read_json(saved)
        decks[process] = result
        rows += bench.decode(request, limits, result, "batch")
    drift = [name for name, digest in prov["netlists"].items()
             if deck_runner.sha256(bench.NETLIST_DIR / name) != digest]
    if drift:
        warnings.append(f"committed netlists changed since the run: {sorted(drift)}")
    return prov, decks, rows, warnings


def corner(r):
    return f"{r['process']} {r['temp']} °C {r['vdd']:g}/{r['vpp']:g} V"


def extrema(rows, name, scale=1.0, fmt="{:.3g}", select=lambda r: True):
    """(least, least corner, greatest, greatest corner) of one reading over the passed rows."""
    vals = [(r["values"][name] * scale, corner(r)) for r in rows if "values" in r and select(r)]
    if not vals:
        return None
    lo, hi = min(vals), max(vals)
    return fmt.format(lo[0]), lo[1], fmt.format(hi[0]), hi[1]


def counts(rows):
    out = {}
    for r in rows:
        out[r["status"]] = out.get(r["status"], 0) + 1
    return out


def render(prov, decks, rows, warnings):
    n = counts(rows)
    passed = [r for r in rows if "values" in r]      # corners with readings, passing or not
    all_limits = {}
    for process in prov["processes"]:
        _, _, limits = bench.deck(process, prov["variant_dir"], "local", [27])
        all_limits.update(limits)
    out = [f"# Compact macro periphery and top: record {prov['run']}", "",
           "[Bench](../README.md) · [Generator](../run_experiment.py) · "
           "[Schematic generator](../../../design/compact_macro/gen_compact_periphery.py) · "
           "[Organization record](../../../spec/compact-macro-decision.md) · "
           "[Bias record](../../../spec/compact-macro-bias-decision.md) · "
           "[Sense record](../../../spec/compact-macro-sense-decision.md)", "",
           f"Run `{prov['run']}` on `{prov['backend']}`, klt `{prov['klt']}`, open_pdks `{prov['revision'][:12]}`, "
           f"driver `{prov['driver'][:12]}`, committed netlists as staged"
           + (" (**changed since**: see the warnings)" if any("changed since" in w for w in warnings) else "")
           + ("; the tree was dirty when it ran" if prov["dirty"] else "") + ".", "",
           "The three decision records are PROPOSED; nothing here ratifies them.", ""]
    if prov.get("supersedes"):
        out += [f"Supersedes {prov['supersedes']}", ""]
    if prov.get("reconstructed"):
        out += ["`provenance.json` was rebuilt on the collecting host: the run was submitted elsewhere and "
                "collected with `klt sim --attach`, which accepts a job only for the request it was submitted with.", ""]
    for w in warnings:
        out += [f"- **Warning.** {w}"]
    out += ["", "## 1. Corners", "",
            "| Status | Corners |", "|---|---:|"]
    for status in ("pass", "fail", "over", "incomplete", "unverified", "missing"):
        if n.get(status):
            out.append(f"| {status} | {n[status]} |")
    out.append(f"| **Planned** | **{len(rows)}** |")
    out += ["", f"{n.get('pass', 0)} of {len(rows)} planned corners pass every check. "
            + ("The claims below are not established." if n.get("pass", 0) != len(rows) else
               "Every planned corner is in the ledger with its readings."), ""]
    bad = [r for r in rows if r["status"] not in ("pass",)]
    if bad:
        out += ["Corners that did not pass:", ""]
        for r in bad:
            extra = "".join(f": {k} {r[k]}" for k in ("over", "failed", "worker_pdk") if r.get(k))
            out.append(f"- {corner(r)}: {r['status']}{extra}")
        out.append("")
    if not passed:
        return "\n".join(out) + "\n"
    out += ["The figures below are the readings of every corner that produced them, passing or not.", ""]

    def line(label, e, against=""):
        if e is None:
            return f"| {label} | — | — | — | — | {against} |"
        return f"| {label} | {e[0]} | {e[1]} | {e[2]} | {e[3]} | {against} |"

    out += ["## 2. Timing against organization record section 4.4", "",
            "Times are in µs except the latch window, in ns. Every figure is the extreme over the "
            "corners with readings with its corner.", "",
            "| Figure | Least | Corner | Greatest | Corner | Provisional |", "|---|---:|---|---:|---|---|"]
    for k, what in enumerate(bench.RD_EDGES, start=1):
        note = "at most 15 µs (target)" + ("; first read from powered idle" if k == 1 else "")
        out.append(line(f"`t_RD` read {k}", extrema(passed, f"trd_{k}", 1e6, "{:.2f}"), note))
    out.append(line("`t_BRY`, RD edge to `BUSY` high", extrema(passed, "tbry_r", 1e9, "{:.1f}"), "at most 1 µs"))
    out.append(line("`t_BRY`, PROG edge to `BUSY` high", extrema(passed, "tbry_p", 1e9, "{:.1f}"), "at most 1 µs"))
    out.append(line("`t_REL`, PROG fall to `BUSY` low", extrema(passed, "trel", 1e6, "{:.2f}"), f"at most {bench.T_REL_LIMIT * 1e6:g} µs"))
    out.append(line("Latch opens after the RD edge", extrema(passed, "lat_open_r", 1e9, "{:.1f}"), "`t_SU`: none beyond the edge"))
    out.append(line("Latch closes after the RD edge", extrema(passed, "lat_close_r", 1e9, "{:.1f}"), "`t_H` ≥ this"))
    out.append(line("Latch closes after the PROG edge", extrema(passed, "lat_close_p", 1e9, "{:.1f}"), "`t_H` ≥ this"))
    out.append(line("Word-select rise, 10 to 90 % of `VDD`", extrema(passed, "sel_rise", 1e9, "{:.0f}"),
                    "not faster than 200 ns (bias record)"))
    out.append(line("Word-select fall, 90 to 10 % of `VDD`", extrema(passed, "sel_fall", 1e9, "{:.0f}"),
                    "not faster than 200 ns (bias record)"))
    out += ["", f"`t_SK` is the latch window: two strobe edges inside it both latch the other strobe high "
            f"and neither is accepted; the deck's simultaneous edges (skew 0) and its 20 ns skew are the two cases. "
            f"The window above is {extrema(passed, 'lat_close_r', 1e9, '{:.1f}')[0]} to "
            f"{extrema(passed, 'lat_close_r', 1e9, '{:.1f}')[2]} ns.", ""]
    out += ["## 3. Protocol", "",
            "| Check | Least | Corner | Greatest | Corner | Limit |", "|---|---:|---|---:|---|---|"]
    for name, label, limit in (("busy_ign1", "`BUSY` while a held PROG sees it fall (ignored)", "< 0.5 V"),
                               ("pl_ign1", "Plate of the addressed word under ignored PROG requests", "< 0.5 V"),
                               ("busy_bvalid", "`BUSY` after PROG with B = 22 and B = 31", "< 0.5 V"),
                               ("pl_bvalid", "Plate after PROG with B = 22 and B = 31", "< 0.5 V"),
                               ("busy_skew0", "`BUSY` after PROG and RD rising together", "< 0.5 V"),
                               ("pl_skew0", "Plate after PROG and RD rising together", "< 0.5 V"),
                               ("busy_skew2", "`BUSY` after PROG 20 ns behind RD (the read accepted)", "> 2 V"),
                               ("rdg_pulse", "`RDG` (read path enable) during the program pulse", "< 0.5 V"),
                               ("xlok1", "`RDG` while the plate is above 1 V", "< 0.5 V"),
                               ("xlok2", "`PREL` while `RDG` is above 1 V", "< 0.5 V"),
                               ("dall_max_1", "`DOUT` before and through the program pulse (all bits)", "< 0.5 V"),
                               ("dout5_3", "`DOUT_5` after reading the programmed word", "> 2 V"),
                               ("doth_max_3", "the other 21 `DOUT` after reading the programmed word", "< 0.5 V"),
                               ("tdout_rise", "`DOUT_5` rising, ahead of `BUSY` falling (s)", "at most 50 ns"),
                               ("tdout_fall", "`DOUT_5` falling, ahead of `BUSY` falling (s)", "at most 50 ns"),
                               ("pl_again", "Plate after a second PROG edge during release", "< 0.5 V"),
                               ("busy_ign0", "`BUSY` after PROG edge as RD falls", "< 0.5 V"),
                               ("dnew_max_4", "`DOUT` after reading an intact word", "< 0.5 V"),
                               ("gsel_min", "Addressed group select through the pulse", "> 2 V"),
                               ("bitsel_min", "Addressed bit select through the pulse", "> 2 V"),
                               ("dout5_5", "`DOUT_5` reading it with `VPP` at 0 V", "> 2 V"),
                               ("doth_max_5", "the other 21 with `VPP` at 0 V", "< 0.5 V"),
                               ("dout5_6", "`DOUT_5` reading the intact word with `VPP` floating", "< 0.5 V"),
                               ("doth_max_6", "its other 21 with `VPP` floating", "< 0.5 V"),
                               ("vpp_float_v", "`VPP` while floating", "reported"),
                               ("pl_pulse", "Plate 1.5 µs into the pulse, before the filament", "≥ `VPP` − 0.7 V"),
                               ("pl_idle", "Plate after release", "< 0.3 V"),
                               ("pl_u_max", "Plate of the unselected word, whole run", "< 0.3 V"),
                               ("sel_before", "Word select before PROG", "< 0.01"),
                               ("sello_min_pulse", "Select-low wired-OR during the pulse", "< 0.5 V")):
        out.append(line(label, extrema(passed, name, 1, "{:.3g}"), limit))
    out += ["", "## 4. Supply current and the CAS capacitors", "",
            "| Figure | Least | Corner | Greatest | Corner | |", "|---|---:|---|---:|---|---|"]
    for name, label in (("ivpp_peak", "`VPP` peak over the run, whole macro (µA)"),
                        ("ivpp_pulse", "`VPP` over the pulse (µA)"), ("ivpp_read", "`VPP` while reading (µA)"),
                        ("ivpp_idle", "`VPP` idle between requests (µA)"), ("ivpp_off", "`VPP` with the pin at 0 V (µA)"),
                        ("ivpp_float", "`VPP` with the pin floating (µA)"),
                        ("castop_v", "`Ccastop` (VPP to CAS) voltage (V)"),
                        ("casbot_v", "`Ccasbot` (CAS to VSS) voltage (V)")):
        out.append(line(label, extrema(passed, name, 1e6 if name.startswith("ivpp") else 1, "{:.3g}"),
                        f"6 V across the MIM (model file)" if "cas" in name else ""))
    out += ["", "## 5. Terminal pairs against bias record section 7", ""]
    worst = {}
    for r in passed:
        for name, value in r["values"].items():
            if name in all_limits and all_limits[name] is not None:
                cls = "nfet_10v0_asym" if any(k in name for k in ("Mshift", "Mclamp", "Mfollow", "cell_")) else \
                    "ppolyf_u_1k_6p0" if re_res(name) else "diode/well" if name.endswith(("_rev", "_fwd")) else \
                    "MIM" if name in ("castop_v", "casbot_v") else "nfet_06v0/pfet_06v0"
                margin = all_limits[name] - value
                if cls not in worst or margin < worst[cls][0]:
                    worst[cls] = (margin, name, value, all_limits[name], corner(r))
    out += ["| Class | Tightest pair | Reading V | Screen V | Margin V | Corner |", "|---|---|---:|---:|---:|---|"]
    for cls, (margin, name, value, screen, c) in sorted(worst.items(), key=lambda kv: kv[1][0]):
        out.append(f"| {cls} | `{name}` | {value:.3g} | {screen:g} | {margin:.3g} | {c} |")
    overs = [(r, name) for r in rows for name in r.get("over", [])]
    out += ["", f"{sum(1 for r in rows if r.get('over'))} corners over a screen; "
            f"{sum(1 for r in rows if r['status'] == 'incomplete')} incomplete." if (overs or n.get("incomplete")) else "",
            ""]
    out += ["## 6. Ledger", "",
            "| Corner | Status | `t_RD` first µs | `t_RD` least µs | `t_REL` µs | Select rise ns | Select fall ns |",
            "|---|---|---:|---:|---:|---:|---:|"]
    for r in sorted(rows, key=lambda r: (r["process"], r["temp"], r["vdd"], r["vpp"])):
        if r["status"] == "pass":
            v = r["values"]
            trds = min(v[f"trd_{k}"] for k in range(1, len(bench.RD_EDGES) + 1))
            out.append(f"| {corner(r)} | pass | {v['trd_1'] * 1e6:.2f} | {trds * 1e6:.2f} | {v['trel'] * 1e6:.2f} | "
                       f"{v['sel_rise'] * 1e9:.0f} | {v['sel_fall'] * 1e9:.0f} |")
        else:
            out.append(f"| {corner(r)} | {r['status']} |" + " — |" * 5)
    out += ["", "## 7. Provenance", "",
            f"- Backend `{prov['backend']}`, klt `{prov['klt']}`.",
            f"- Models: " + ", ".join(f"`{k}` `{v[:12]}`" for k, v in prov["models"].items()) + "."]
    out += [f"- Staged netlists: " + ", ".join(f"`{k}` `{v[:12]}`" for k, v in sorted(prov["netlists"].items())) + "."]
    out += [f"- Supplies (VDD, VPP) zipped: {prov['supplies']}; temperatures {prov['temperatures_c']} °C; "
            f"processes {prov['processes']}.", ""]
    return "\n".join(out) + "\n"


def re_res(name):
    return any(k in name for k in ("Rdiv", "Rlim", "Rfeedr", "Riso", "Rbleed", "Rblup", "Rbldown", "Rrail", "Rd", "Rsello"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_id")
    ap.add_argument("--publish", action="store_true")
    args = ap.parse_args()
    root = HERE / ".work" / args.run_id
    prov, decks, rows, warnings = load(root)
    text = render(prov, decks, rows, warnings)
    drifted = [w for w in warnings if "changed since" in w]
    if args.publish and drifted:                 # before the record ID is consumed
        print(f"not published: {drifted[0]}", file=sys.stderr)
        return 1
    if args.publish:
        path = HERE / "records" / f"{args.run_id}.md"
        report.write_once(path, text)
        print(f"wrote {path.relative_to(REPO_ROOT)}")
    else:
        print(text)
    return 0 if all(r["status"] == "pass" for r in rows) and not warnings else 1


if __name__ == "__main__":
    raise SystemExit(main())
