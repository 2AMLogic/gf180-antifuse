# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.14"]
# ///
"""Sweep the ls_hv10 guard spacing: rebuild, fill and natively check the addressed array at each point.

One record per spacing point, written under the records directory. No aggregate
is produced; the per-point records are the result. Run the points one at a time.
"""

import argparse
import gzip
from hashlib import sha256
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
ARRAY = ROOT / "layout/array_32x32"
SHIFTER = ROOT / "layout/array_addressing"
POINTS = (0.0, 2.5, 5.0, 10.0, 15.0)
TRACKED = ("MDN.5c", "MDP.4b")
SURVIVOR_CELL = "cell_candidate2_A2x_Gmin"
SHIFTER_CELLS = ("ls_hv10", "ldn20", "ldp8", "n33", "p33")
KLT = ["uvx", "--from", "klayout-tools==0.9.2", "klt"]
# Archived native-DRC report and evidence of each sweep anchor: (report, evidence, filled-hash key).
ARCHIVES = {
    0.0: ("layout/array_32x32/density/native-drc.json.gz", "layout/array_32x32/density/evidence.json",
          "delivered_gds_sha256"),
    15.0: ("layout/array_32x32/guard-spacing/native-drc.json.gz", "layout/array_32x32/guard-spacing/evidence.json",
           "filled_sha256"),
}


def digest(path):
    with open(path, "rb") as stream:
        return sha256(stream.read()).hexdigest()


def run(command, **kwargs):
    result = subprocess.run(command, capture_output=True, text=True, **kwargs)
    if result.returncode:
        raise RuntimeError(f"{command[0]} failed ({result.returncode}):\n{result.stderr[-4000:]}")
    return result.stdout


def scrub(value):
    """Drop the host's PDK root from deck paths, as the archived reports do."""
    if isinstance(value, str):
        return re.sub(r"^/.*/(?=gf180mcuD/)", "", value)
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items()}
    return value


def write_report(path, report):
    with gzip.open(path, "wt") as stream:
        json.dump(scrub(report), stream)


def extent(path):
    layout = db.Layout()
    layout.read(str(path))
    box = layout.top_cell().bbox()
    return [round(box.left * layout.dbu, 2), round(box.bottom * layout.dbu, 2),
            round(box.right * layout.dbu, 2), round(box.top * layout.dbu, 2)]


def marker_list(report, rules):
    return [{"rule": v["rule"], "cell": v["cell"], "bbox": v["bbox"]}
            for v in report["violations"] if v["rule"] in rules]


def sweep_point(spacing, work, records, args):
    started = time.time()
    point = work / f"point-{spacing:g}um"
    point.mkdir()
    cells, array, filled = point / "cells", point / "array", point / "filled.gds"
    run(["uv", "run", "--script", str(SHIFTER / "generate.py"), "--spaced-hv10-output", str(cells),
         "--guard-spacing-um", repr(spacing)])
    run(["uv", "run", "--script", str(ARRAY / "generate.py"), "--hv10-directory", str(cells / "ls_hv10"),
         "--output", str(array)])
    if (array / "reference.spice").read_bytes() != (ARRAY / "reference.spice").read_bytes():
        raise RuntimeError(f"{spacing} µm changed the array netlist")
    fill = ["uv", "run", "--script", str(ARRAY / "density/build.py"), "--input", str(array / "array_32x32.gds"),
            "--output", str(filled)]
    if args.fill_script:
        fill += ["--fill-script", args.fill_script]
    run(fill)
    native = [*args.klt, "drc", "--engine", "klayout", "--pdk", "gf180mcuD", "--deck-var", "variant=D",
              "--deck-var", "decks=all", "--deck-var", "threads=1"]
    if args.pdk_root:
        native += ["--pdk-root", args.pdk_root]
    if args.klayout_binary:
        native += ["--klayout-binary", args.klayout_binary]
    categories = point / "categories.txt"
    Path(categories).write_text(run([*native, "--list-rule-categories"]))
    checked = subprocess.run([*native, str(filled), "--top", "array_32x32", "--format", "json",
                               "--expect-rule-categories-file", str(categories)],
                             capture_output=True, text=True)
    if checked.returncode not in (0, 3):
        raise RuntimeError(f"native DRC exited {checked.returncode}:\n{checked.stderr[-4000:]}")
    report = json.loads(checked.stdout)
    binary = args.klayout_binary or shutil.which("klayout")
    binary_version = run([binary, "-v"]).strip() if binary else None
    record = {
        "guard_spacing_um": spacing,
        "shifter_sha256": digest(cells / "ls_hv10/ls_hv10.gds"),
        "unfilled_sha256": digest(array / "array_32x32.gds"),
        "filled_sha256": digest(filled),
        "extent_um": extent(filled),
        "native_drc": {
            "total": report["violation_count"],
            "rule_counts": report["rule_counts"],
            "tracked_counts": {rule: report["rule_counts"].get(rule, 0) for rule in TRACKED},
            "tracked_markers": marker_list(report, TRACKED),
            "shifter_tracked_markers": [m for m in marker_list(report, TRACKED) if m["cell"] in SHIFTER_CELLS],
            "surviving_mdn5c_marker": any(m["cell"] == SURVIVOR_CELL for m in marker_list(report, ("MDN.5c",))),
            "category_count": len(report["coverage_assertion"]["observed_names"]),
            "coverage_satisfied": report["coverage_assertion"]["satisfied"],
            "klt_exit_status": checked.returncode,
        },
        "provenance": report["provenance"],
        "klayout_binary": {"path": binary, "version": binary_version,
                           "note": "klt runs this standalone executable; provenance.klayout_version is the Python wheel"},
        "elapsed_s": round(time.time() - started, 1),
    }
    left, bottom, right, top = record["extent_um"]
    record["extent_size_um"] = [round(right - left, 2), round(top - bottom, 2)]
    destination = records / f"{spacing:g}um"
    destination.mkdir(parents=True, exist_ok=True)
    write_report(destination / "native-drc.json.gz", report)
    record["native_drc"]["report"] = "native-drc.json.gz"
    record["anchor_comparison"] = anchor_comparison(spacing, record["filled_sha256"], report["rule_counts"])
    (destination / "evidence.json").write_text(json.dumps(record, indent=2) + "\n")
    if args.keep_gds:
        shutil.move(str(filled), str(destination / "filled.gds"))
    return record


def anchor_comparison(spacing, filled_sha256, rule_counts):
    """Compare an anchor point with its archived native-DRC run, rule by rule."""
    if spacing not in ARCHIVES:
        return None
    report_path, evidence_path, key = ARCHIVES[spacing]
    with gzip.open(ROOT / report_path, "rt") as stream:
        archived = json.load(stream)
    archive_evidence = json.loads((ROOT / evidence_path).read_text())
    rules = sorted(set(archived["rule_counts"]) | set(rule_counts))
    delta = {rule: rule_counts.get(rule, 0) - archived["rule_counts"].get(rule, 0)
             for rule in rules if rule_counts.get(rule, 0) != archived["rule_counts"].get(rule, 0)}
    return {
        "archive": report_path,
        "archive_layout_sha256": archive_evidence[key],
        "layout_reproduces": archive_evidence[key] == filled_sha256,
        "archive_total": archived["violation_count"],
        "replay_total": sum(rule_counts.values()),
        "rule_delta_replay_minus_archive": delta,
        "unchanged_rules": [rule for rule in rules if rule not in delta],
        "counts_reproduce": not delta,
    }


def annotate(records):
    """Rewrite every record without host paths and refresh its anchor comparison."""
    for spacing in POINTS:
        evidence = records / f"{spacing:g}um/evidence.json"
        if not evidence.exists():
            continue
        record = json.loads(evidence.read_text())
        write_report(evidence.parent / "native-drc.json.gz", load_report(evidence.parent))
        record["anchor_comparison"] = anchor_comparison(spacing, record["filled_sha256"],
                                                        record["native_drc"]["rule_counts"])
        evidence.write_text(json.dumps(scrub(record), indent=2) + "\n")
        comparison = record["anchor_comparison"]
        outcome = ("no anchor" if comparison is None else
                   f"layout reproduces {comparison['layout_reproduces']}, counts reproduce "
                   f"{comparison['counts_reproduce']}, delta {comparison['rule_delta_replay_minus_archive']}")
        print(f"{spacing:g} µm: {outcome}")


def load_report(directory):
    with gzip.open(directory / "native-drc.json.gz", "rt") as stream:
        return json.load(stream)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--spacing", type=float, action="append", metavar="UM",
                        help="Sweep only this spacing (repeatable); default: all five points")
    parser.add_argument("--records", type=Path, default=HERE / "records")
    parser.add_argument("--work", type=Path, help="Scratch directory (default: a temporary directory)")
    parser.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"))
    parser.add_argument("--klt", nargs="+", default=KLT, help="klt launcher")
    parser.add_argument("--klayout-binary", help="Standalone KLayout for --engine klayout (default: PATH)")
    parser.add_argument("--fill-script", type=Path, help="Offline copy of the pinned GF180 fill generator")
    parser.add_argument("--keep-gds", action="store_true", help="Keep each filled GDS beside its record")
    parser.add_argument("--annotate", action="store_true",
                        help="Only rewrite the recorded points without host paths, refreshing the anchor comparison")
    args = parser.parse_args()
    if args.annotate:
        annotate(args.records.resolve())
        return
    if not args.pdk_root:
        parser.error("set PDK_ROOT or pass --pdk-root")
    spacings = args.spacing or list(POINTS)
    for spacing in spacings:
        if spacing not in POINTS:
            parser.error(f"{spacing} µm is not one of {POINTS}")
    args.records = args.records.resolve()
    temporary = None if args.work else tempfile.mkdtemp(prefix="guard-spacing-sweep-")
    work = (args.work or temporary)
    Path(work).mkdir(parents=True, exist_ok=True)
    try:
        for spacing in spacings:
            record = sweep_point(spacing, Path(work), args.records, args)
            summary = {k: record["native_drc"][k] for k in ("total", "tracked_counts", "coverage_satisfied")}
            print(f"{spacing:g} µm: filled {record['filled_sha256'][:12]} extent {record['extent_size_um']} "
                  f"{summary} in {record['elapsed_s']} s", flush=True)
    finally:
        if temporary:
            shutil.rmtree(temporary, ignore_errors=True)


if __name__ == "__main__":
    main()
