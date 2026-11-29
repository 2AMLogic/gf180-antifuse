# /// script
# requires-python = ">=3.10"
# ///
"""Instrument the native MDN.5c / MDP.4b statements on ls_hv10 at each swept spacing.

For every spacing this regenerates the shifter, runs ``instrument.drc`` (the
deck's own layer derivations and rule statements with every intermediate region
dumped) in flat and deep mode, runs the deck's LDNMOS/LDPMOS rule decks on the
standalone cell through klt, and writes a per-edge table of the distance from
each NCOMP-cluster and DNWELL edge to the nearest P+ tap.
"""

import argparse
import gzip
import json
import re
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SHIFTER = ROOT / "layout/array_addressing"
POINTS = (0.0, 2.5, 5.0, 10.0, 15.0)
TRACKED = ("MDN.5c", "MDP.4b")
KLT = ["uvx", "--from", "klayout-tools==0.9.2", "klt"]
LIMIT_UM = 15.0


def run(command, allowed=(0,), env=None):
    result = subprocess.run(command, capture_output=True, text=True, env=env)
    if result.returncode not in allowed:
        raise RuntimeError(f"{' '.join(map(str, command[:3]))} exited {result.returncode}:\n{result.stderr[-3000:]}")
    return result.stdout


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(path, "wt") as stream:
        json.dump(data, stream)


def scrub(value):
    """Drop the host's PDK root from deck paths, as the archived reports do."""
    if isinstance(value, str):
        return re.sub(r"^/.*/(?=gf180mcuD/)", "", value)
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items()}
    return value


def collinear(edge, segment):
    """True when the center segment lies on the pair's extents-box edge."""
    ex1, ey1, ex2, ey2 = edge
    sx1, sy1, sx2, sy2 = segment
    if ex1 == ex2 and sx1 == sx2 == ex1:
        return min(ey1, ey2) <= min(sy1, sy2) and max(sy1, sy2) <= max(ey1, ey2)
    if ey1 == ey2 and sy1 == sy2 == ey1:
        return min(ex1, ex2) <= min(sx1, sx2) and max(sx1, sx2) <= max(ex1, ex2)
    return False


def edge_table(pairs, centers):
    """Nearest P+ edge distance per 99 % center segment of the rule's extents box."""
    table = []
    for center in centers:
        facing = sorted((p for p in pairs if collinear(p["first"], center)), key=lambda p: p["dist"])
        nearest = facing[0] if facing else None
        table.append({"edge": center, "nearest_pplus_edge": nearest["second"] if nearest else None,
                      "distance_um": round(nearest["dist"], 3) if nearest else None,
                      "within_limit": bool(nearest) and nearest["dist"] <= LIMIT_UM})
    return table


def summarize(instrument_flat, instrument_deep, cell_report, spacing):
    flat = {rule: instrument_flat["rules"][rule] for rule in TRACKED}
    deep = {rule: instrument_deep["rules"][rule] for rule in TRACKED}
    return {
        "guard_spacing_um": spacing,
        "mdn5c": {
            "ncomp_clusters": [p["bbox"] for p in flat["MDN.5c"]["ncompsd_extents"]],
            "edge_table": edge_table(flat["MDN.5c"]["separation_pairs_ncompsd_pcomp"], flat["MDN.5c"]["centers"]),
            "edges_without_tap_within_limit": [row["edge"] for row in
                                               edge_table(flat["MDN.5c"]["separation_pairs_ncompsd_pcomp"],
                                                          flat["MDN.5c"]["centers"]) if not row["within_limit"]],
            "error_edges_flat": flat["MDN.5c"]["final"],
            "error_edges_deep": deep["MDN.5c"]["final"],
        },
        "mdp4b": {
            "edge_table": edge_table(flat["MDP.4b"]["separation_pairs_dnwell_pcomp"], flat["MDP.4b"]["centers"]),
            "error_edges_flat": flat["MDP.4b"]["final"],
            "error_edges_deep": deep["MDP.4b"]["final"],
        },
        "cell_native_drc": {
            "report": "cell-native-drc.json.gz",
            "status": cell_report["status"],
            "violation_count": cell_report["violation_count"],
            "rule_counts": cell_report["rule_counts"],
            "tracked_counts": {rule: cell_report["rule_counts"].get(rule, 0) for rule in TRACKED},
            "klt_version": cell_report["provenance"]["klt_version"],
        },
        "instrument": {"flat": "instrument-flat.json.gz", "deep": "instrument-deep.json.gz",
                       "klayout_version": instrument_flat["klayout_version"]},
    }


def progress_line(summary):
    """One-line report for a spacing; edges with no facing P+ edge keep a null distance."""
    mdn = summary["mdn5c"]
    distances = [row["distance_um"] for row in mdn["edge_table"] if row["distance_um"] is not None]
    unmatched = len(mdn["edge_table"]) - len(distances)
    nearest = f"{min(distances)} µm" if distances else "none"
    return (f"{summary['guard_spacing_um']:g} µm: NCOMP edges {len(mdn['edge_table'])}, without tap within "
            f"{LIMIT_UM:g} µm: {len(mdn['edges_without_tap_within_limit'])}, edges with no distance "
            f"(null): {unmatched}, nearest tap {nearest}; MDN.5c/MDP.4b cell-native "
            f"{summary['cell_native_drc']['tracked_counts']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--spacing", type=float, action="append", metavar="UM",
                        help="Instrument only this spacing (repeatable); default: all five points")
    parser.add_argument("--output", type=Path, default=HERE / "mechanism")
    parser.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"))
    parser.add_argument("--klayout", default=shutil.which("klayout"), help="Standalone KLayout executable")
    parser.add_argument("--klt", nargs="+", default=KLT, help="klt launcher")
    args = parser.parse_args()
    if not args.pdk_root:
        parser.error("set PDK_ROOT or pass --pdk-root")
    if not args.klayout:
        parser.error("klayout is not on PATH; pass --klayout")
    deck_dir = Path(args.pdk_root) / "gf180mcuD/libs.tech/klayout/tech/drc"
    spacings = args.spacing or list(POINTS)
    for spacing in spacings:
        if spacing not in POINTS:
            parser.error(f"{spacing} µm is not one of {POINTS}")
    args.output = args.output.resolve()
    with tempfile.TemporaryDirectory(prefix="guard-spacing-mechanism-") as temp:
        work = Path(temp)
        for spacing in spacings:
            cells = work / f"cells-{spacing:g}"
            run(["uv", "run", "--script", str(SHIFTER / "generate.py"), "--spaced-hv10-output", str(cells),
                 "--guard-spacing-um", repr(spacing)])
            gds = cells / "ls_hv10/ls_hv10.gds"
            destination = args.output / f"{spacing:g}um"
            outputs = {}
            for mode in ("flat", "deep"):
                target = work / f"instrument-{mode}.json"
                run([args.klayout, "-b", "-r", str(HERE / "instrument.drc"), "-rd", f"input={gds}",
                     "-rd", "topcell=ls_hv10", "-rd", f"deck_dir={deck_dir}", "-rd", f"json={target}",
                     "-rd", f"run_mode={mode}"])
                outputs[mode] = json.loads(target.read_text())
                write_json(destination / f"instrument-{mode}.json.gz", outputs[mode])
            native = [*args.klt, "drc", str(gds), "--top", "ls_hv10", "--engine", "klayout",
                      "--klayout-binary", args.klayout, "--pdk", "gf180mcuD", "--pdk-root", args.pdk_root,
                      "--deck-var", "variant=D", "--deck-var", "decks=ldnmos,ldpmos", "--deck-var", "threads=1"]
            checked = subprocess.run([*native, "--format", "json"], capture_output=True, text=True)
            if checked.returncode not in (0, 3):
                raise RuntimeError(f"cell native DRC exited {checked.returncode}:\n{checked.stderr[-3000:]}")
            cell_report = json.loads(checked.stdout)
            write_json(destination / "cell-native-drc.json.gz", scrub(cell_report))
            summary = summarize(outputs["flat"], outputs["deep"], cell_report, spacing)
            (destination / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
            print(progress_line(summary), flush=True)


if __name__ == "__main__":
    main()
