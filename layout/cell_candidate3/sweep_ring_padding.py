# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.10.0"]
# ///
"""Sweep the Candidate 3 access-ring padding (``RING_PAD_ACC``) on the pinned klt release.

Operator ruling on issue #448 (option B) and
``spec/klt-0.10.0-mv-marker-decision.md``: the 1.29 um access-ring padding was
bisected on the 0.9.2 generator to step around the native deck's ``DF.4d_MV`` /
``DV.6`` rules, which 2AMLogic/klayout-tools#6503 (released in 0.10.0) now
clears in the generator itself. The padding is therefore re-derived on 0.10.0
by measurement, never by interpolation: the runset's response is quantized and
was non-monotonic on 0.9.2 (``layout/candidate3_points.py``).

For every split point of ``candidate3_points.POINTS`` and every padding on a
fixed grid (0.00 .. 1.40 um in 0.01 um steps by default) this script draws the
composed cell the way its own ``generate.py`` does -- same ``bitcell_gen``
flow, same straps, ``DPAD`` / ``DX`` tracking the padding exactly as the
committed constants derive them -- and runs, on each stream, the pinned
native-deck DRC recipe of ``layout/README.md`` (``--engine klayout``,
gf180mcuA, ``decks=all,-mslot``) and the cell's own committed LVS request. It
records the full native rule counts, the four rules the ruling names
(``DF.4d_MV``, ``DV.3``, ``DV.6``, ``DV.7``) and the LVS verdict per padding,
and reports the smallest tested padding per point that qualifies
(``qualifying``). The committed record of the 2026-12-07 sweep is
``ring-padding-sweep-klt-0.10.0.json`` beside this script (the script's
``summary.json``); ``layout/README.md`` records its result and the state of
its adoption. Nothing in the repository is written: every stream is drawn
under ``--output``.

The native deck runs on the standalone KLayout application named by
``--klayout-binary`` (default ``$KLT_KLAYOUT_BINARY``, else ``klayout`` on
PATH); the pip ``klayout`` wheel pins only the stream reader. Pass
``--expect-klayout`` to refuse another engine.

Usage (from the repository root):

    KLT_KLAYOUT_BINARY=/path/to/klayout-0.30.13 \\
        uv run --no-project --script layout/cell_candidate3/sweep_ring_padding.py \\
        --output <scratch dir> [--resume]

``--resume`` keeps the per-padding measurements already under ``--output`` and
runs only the missing ones. Exit 1 when a point's sweep found no qualifying
padding at or below the 1.29 um it replaces (then 1.29 um is the ruling's
fallback), else 0.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
sys.path.insert(0, str(LAYOUT))
import candidate3_points as pts  # noqa: E402  the point table and strap derivation

PRE_SWEEP_PAD_UM = 1.29  # um, the 0.9.2 bisect's value this sweep re-derives
RULES = ("DF.4d_MV", "DV.3", "DV.6", "DV.7")
DIE_LEVEL_RULES = ("DCF.1b", "M1.4", "M2.4", "M3.4", "MT30.7", "PL.8")
DECK_VAR = "decks=all,-mslot"


def cell_level_rules(rule_counts: dict) -> list[str]:
    """Native rules found that are not the die-level density class.

    The density rules fire on any standalone cell and are settled by the
    die assembly; any other rule is a finding of this cell's own geometry,
    so a padding that adds one is not clean whatever the ruling's four
    rules say.
    """
    return sorted(set(rule_counts) - set(DIE_LEVEL_RULES))


def klt_launcher() -> str:
    """The klt beside this interpreter (a PEP 723 run), else the one on PATH."""
    beside = Path(sys.executable).with_name("klt")
    return str(beside) if beside.is_file() else shutil.which("klt") or "klt"


def run(argv: list[str], *, ok: tuple[int, ...]) -> tuple[int, str, str]:
    proc = subprocess.run(argv, capture_output=True, text=True)
    if proc.returncode not in ok:
        raise SystemExit(f"{' '.join(argv[:3])} failed ({proc.returncode}):\n"
                         f"{proc.stdout[-2000:]}\n{proc.stderr[-2000:]}")
    return proc.returncode, proc.stdout, proc.stderr


def build(point: str, pad_um: float, work: Path) -> str:
    """Draw one point at ``pad_um`` into ``work``; return the composed GDS path.

    ``candidate3_points`` derives ``DPAD`` and ``DX`` from ``RING_PAD_ACC`` at
    import time and ``straps`` reads all three at call time, so the three are
    patched together, exactly as the committed constants define them.
    """
    cell = pts.POINTS[point][0]
    saved_argv, sys.argv = sys.argv, [sys.argv[0]]
    saved = pts.RING_PAD_ACC, pts.DPAD, pts.DX
    try:
        pts.RING_PAD_ACC = pad_um
        pts.DPAD = pad_um - 0.5
        pts.DX = 4.8 + (pad_um - 0.5)
        pts.main(str(work), point)
    finally:
        sys.argv = saved_argv
        pts.RING_PAD_ACC, pts.DPAD, pts.DX = saved
    return str(work / f"{cell}.gds")


def native_drc(klt: str, gds: str, cell: str, klayout: str | None) -> dict:
    argv = [klt, "drc", gds, "--engine", "klayout", "--top", cell,
            "--pdk", "gf180mcuA", "--deck-var", DECK_VAR, "--format", "json"]
    if klayout:
        argv += ["--klayout-binary", klayout]
    _, out, _ = run(argv, ok=(0, 3))
    report = json.loads(out)
    provenance = report.get("provenance") or {}
    environment = report.get("environment") or {}
    return {
        "status": report.get("status"),
        "violation_count": report.get("violation_count"),
        "rule_counts": report.get("rule_counts") or {},
        "dbu_um": report.get("dbu_um"),
        "klt_version": provenance.get("klt_version"),
        "klt_git_commit": provenance.get("klt_git_commit"),
        "klayout_version": provenance.get("klayout_version"),
        "deck_content_hash": (provenance.get("deck") or {}).get("content_hash"),
        "deck_options": (provenance.get("deck") or {}).get("options"),
        "klayout_binary": environment.get("klayout_binary"),
        "klayout_binary_sha256": environment.get("klayout_binary_sha256"),
        "input_content_hash": (provenance.get("input") or {}).get("content_hash"),
    }


def lvs(klt: str, cell: str, gds: str, work: Path) -> dict:
    request = json.loads((LAYOUT / cell / "lvs_request.json").read_text())
    request["layout"]["file"] = gds
    request["reference"]["netlist"] = str(LAYOUT / cell / "lvs_reference.spice")
    path = work / "lvs_request.json"
    path.write_text(json.dumps(request))
    _, out, _ = run([klt, "lvs", str(path), "--format", "json"], ok=(0, 3))
    report = json.loads(out)
    committed = json.loads((LAYOUT / cell / "lvs_report.json").read_text())
    return {
        "status": report.get("status"),
        "mismatch_count": report.get("mismatch_count"),
        "error_count": report.get("error_count"),
        "category_counts": report.get("category_counts") or {},
        "committed_category_counts": committed.get("category_counts") or {},
        "layout_sha256": (report.get("environment") or {}).get("layout_sha256"),
    }


def generator_message(text: str) -> str:
    """The generator's own ``message`` field, without the command line's temp paths."""
    found = re.search(r'"message":\s*"([^"]*)"', text)
    return found.group(1) if found else text[-300:]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sweep_point(point: str, pads_nm: range, out: Path, klt: str, klayout: str | None,
                resume: bool) -> list[dict]:
    cell = pts.POINTS[point][0]
    rows = []
    for pad_nm in pads_nm:
        pad_um = pad_nm / 1000.0
        work = out / cell / f"pad_{pad_nm:04d}nm"
        record = work / "result.json"
        if resume and record.is_file():
            row = json.loads(record.read_text())
            if not row.get("generation_error"):
                row["cell_level_rules"] = cell_level_rules(row["native_rule_counts"])
                row["qualifies"] = qualifying(row)
                record.write_text(json.dumps(row, indent=1, sort_keys=True) + "\n")
            rows.append(row)
            continue
        work.mkdir(parents=True, exist_ok=True)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                gds = build(point, pad_um, Path(tmp))
                drc = native_drc(klt, gds, cell, klayout)
                verdict = lvs(klt, cell, gds, Path(tmp))
                gds_sha = sha256(Path(gds))
        except SystemExit as exc:
            # The generator refuses a padding whose ring opening would not fit
            # (or draws nothing for another reason): a tested value that cannot
            # qualify, recorded like any other.
            row = {"point": point, "cell": cell, "ring_padding_acc_um": pad_um,
                   "generation_error": generator_message(str(exc)), "native_rule_counts": {},
                   "ruling_rules": {rule: None for rule in RULES},
                   "clean_on_ruling_rules": False, "cell_level_rules": [],
                   "lvs_status": None,
                   "lvs_mismatch_count": None, "lvs_error_count": None,
                   "lvs_category_counts": {}, "lvs_like_committed": False,
                   "qualifies": False}
            record.write_text(json.dumps(row, indent=1, sort_keys=True) + "\n")
            rows.append(row)
            continue
        counts = drc["rule_counts"]
        row = {
            "point": point,
            "cell": cell,
            "ring_padding_acc_um": pad_um,
            "gds_sha256": gds_sha,
            "native_status": drc["status"],
            "native_rule_counts": counts,
            "ruling_rules": {rule: counts.get(rule, 0) for rule in RULES},
            "clean_on_ruling_rules": all(not counts.get(rule, 0) for rule in RULES),
            "cell_level_rules": cell_level_rules(counts),
            "lvs_status": verdict["status"],
            "lvs_mismatch_count": verdict["mismatch_count"],
            "lvs_error_count": verdict["error_count"],
            "lvs_category_counts": verdict["category_counts"],
            "lvs_like_committed": verdict["category_counts"] == verdict["committed_category_counts"],
            "dbu_um": drc["dbu_um"],
            "klt_version": drc["klt_version"],
            "klt_git_commit": drc.get("klt_git_commit"),
            "klayout_version": drc["klayout_version"],
            "klayout_binary_sha256": drc["klayout_binary_sha256"],
            "deck_content_hash": drc["deck_content_hash"],
            "deck_options": drc["deck_options"],
        }
        row["qualifies"] = qualifying(row)
        record.write_text(json.dumps(row, indent=1, sort_keys=True) + "\n")
        rows.append(row)
    return rows


def qualifying(row: dict) -> bool:
    """A padding the ruling's criterion admits.

    Clean on the ruling's four native rules, no other cell-level native
    finding (only the die-level density class may remain), and an LVS match
    like the committed cell's: ``error_count`` 0 over soft categories only
    (``device.geometry_not_compared``, ``device.placeholder_value``,
    ``topology``). A padding that matches over a different category set is
    not the same match.
    """
    return (bool(row["clean_on_ruling_rules"]) and not row["cell_level_rules"]
            and row["lvs_status"] == "match"
            and row["lvs_error_count"] == 0 and row["lvs_like_committed"])


def summary_row(row: dict) -> dict:
    """One per-padding entry of the sweep record (``summary.json``)."""
    if row.get("generation_error"):
        return {"ring_padding_acc_um": row["ring_padding_acc_um"],
                "refused_by_generator": True}
    return {k: row.get(k) for k in ("ring_padding_acc_um", "gds_sha256", "native_rule_counts",
                                    "ruling_rules", "cell_level_rules", "lvs_status",
                                    "lvs_mismatch_count", "lvs_error_count",
                                    "lvs_category_counts", "lvs_like_committed",
                                    "qualifies")}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--output", required=True, type=Path,
                    help="directory for the per-padding records and the summary")
    ap.add_argument("--points", default=",".join(pts.POINTS),
                    help="comma-separated candidate3_points.POINTS keys (default: all)")
    ap.add_argument("--min-um", type=float, default=0.0)
    ap.add_argument("--max-um", type=float, default=1.40)
    ap.add_argument("--step-um", type=float, default=0.01)
    ap.add_argument("--klayout-binary", default=os.environ.get("KLT_KLAYOUT_BINARY"),
                    help="standalone KLayout for the native deck (default: $KLT_KLAYOUT_BINARY)")
    ap.add_argument("--expect-klayout", default=None,
                    help="refuse to run on another standalone KLayout version")
    ap.add_argument("--resume", action="store_true",
                    help="keep existing per-padding records and run only the missing ones")
    args = ap.parse_args(argv)

    klt = klt_launcher()
    binary = args.klayout_binary or shutil.which("klayout") or "klayout"
    binary_version = (subprocess.run([binary, "-v"], capture_output=True, text=True)
                      .stdout.strip().split()[-1])
    if args.expect_klayout and binary_version != args.expect_klayout:
        raise SystemExit(f"standalone KLayout is {binary_version}, expected {args.expect_klayout}")

    def nm(value: float) -> int:
        scaled = round(value * 1000)
        if abs(value * 1000 - scaled) > 1e-6:
            raise SystemExit(f"{value} um is not a whole nanometre")
        return scaled

    pads = range(nm(args.min_um), nm(args.max_um) + 1, nm(args.step_um))
    out = args.output
    out.mkdir(parents=True, exist_ok=True)

    summary = {"schema": "gf180-antifuse.c3-ring-padding-sweep/1", "points": {}, "environment": {}}
    missing = []
    for point in args.points.split(","):
        rows = sweep_point(point, pads, out, klt, args.klayout_binary, args.resume)
        generated = [r for r in rows if not r.get("generation_error")]
        clean = [r for r in rows if r["qualifies"]]
        summary["points"][point] = {
            "cell": pts.POINTS[point][0],
            "w_cap_um": pts.POINTS[point][1],
            "w_acc_um": pts.POINTS[point][2],
            "tested": len(rows),
            "generated": len(generated),
            "refused_by_generator_um": [r["ring_padding_acc_um"] for r in rows
                                        if r.get("generation_error")],
            "refusal_reason": next((r["generation_error"] for r in rows
                                    if r.get("generation_error")), None),
            "smallest_clean_um": min((r["ring_padding_acc_um"] for r in clean), default=None),
            "clean_um": [r["ring_padding_acc_um"] for r in clean],
            "records": [summary_row(r) for r in rows],
        }
        for key in ("klt_version", "klt_git_commit", "klayout_version",
                    "klayout_binary_sha256", "deck_content_hash", "deck_options", "dbu_um"):
            seen = {json.dumps(r.get(key), sort_keys=True) for r in generated}
            if len(seen) != 1:
                raise SystemExit(f"{key} is not identical across the {point} sweep: {seen}")
            summary["environment"][key] = generated[0].get(key)
        summary["environment"].update({
            "deck_var": DECK_VAR,
            "pdk": "gf180mcuA",
            "klayout_binary_version": binary_version,
            "generator_default_ring_pad_um": pts.bg.build.__kwdefaults__["ring_padding_acc_um"],
            "replaced_ring_pad_acc_um": PRE_SWEEP_PAD_UM,
            "ruling_rules": list(RULES),
            "die_level_rules": list(DIE_LEVEL_RULES),
            "grid": {"min_um": pads[0] / 1000.0, "max_um": pads[-1] / 1000.0,
                     "step_um": nm(args.step_um) / 1000.0},
        })
        smallest = summary["points"][point]["smallest_clean_um"]
        print(f"{point} ({summary['points'][point]['cell']}): tested {len(rows)} paddings "
              f"({len(generated)} drawn, {len(rows) - len(generated)} refused by the generator), "
              f"smallest qualifying (clean on {'/'.join(RULES)}, no cell-level finding, "
              f"LVS match): {smallest} um")
        if smallest is None:
            missing.append(point)
    (out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    if missing:
        print(f"no clean padding at or below {PRE_SWEEP_PAD_UM} um for: {', '.join(missing)} "
              f"-- {PRE_SWEEP_PAD_UM} um is the ruling's fallback", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
