# /// script
# dependencies = ["klayout==0.30.14"]
# ///
"""Per-layer/datatype recursive XOR of committed GF180 streams against regenerated ones.

Reads each stream from two roots (the committed tree and a regeneration tree),
scales both to their exact common grid (the greatest common divisor of the two
database units, expressed in whole picometres; a unit that is not a whole
number of picometres is rejected rather than rounded), flattens the top cell recursively per layer/datatype and reports
the XOR area in um^2 per layer, plus the one-sided areas (only-in-original /
only-in-new) so a purely additive or purely subtractive change is visible at a
glance. Whether a layer differs is decided by region emptiness of the XOR, never
by its rounded area, so a single database-unit sliver counts. Exit 1 when any
stream differs on any layer, 0 when all are identical.

`Region(RecursiveShapeIterator)` is lazy in KLayout: the source `Layout` must
stay alive until every region is consumed, so each loader returns its layout
and the caller holds the reference for the whole comparison.

Usage (from the repository root, after regenerating into OTHER_LAYOUT_ROOT
under the pinned release -- e.g. `uvx --from klayout-tools==0.10.0 python3
layout/<cell>/generate.py` run from a copy of the tree at OTHER_LAYOUT_ROOT):

    uv run --no-project --script scripts/xor_layout_streams.py \\
        --new-root OTHER_LAYOUT_ROOT \\
        cell_candidate1/cell_candidate1.gds ... run3_top/run3_top.gds

`--orig-root` defaults to this repository's `layout/`. Output is a JSON array
on stdout, one record per stream. See spec/klt-0.10.0-mv-marker-decision.md.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ORIG_ROOT = ROOT / "layout"


def load_flat(path: Path) -> tuple[db.Layout, dict[tuple[int, int], db.Region]]:
    ly = db.Layout()
    ly.read(str(path))
    top = ly.top_cell()
    regions: dict[tuple[int, int], db.Region] = {}
    for index in ly.layer_indexes():
        info = ly.get_info(index)
        region = db.Region()
        region.insert(top.begin_shapes_rec(index))
        regions[(info.layer, info.datatype)] = region.merged()
    return ly, regions


def scaled(region: db.Region, factor: int) -> db.Region:
    if factor == 1:
        return region
    return region.transformed(db.ICplxTrans(float(factor)))


PM_PER_UM = 1_000_000


def dbu_pm(dbu: float) -> int:
    """A database unit in whole picometres, or an error if it is not one."""
    pm = dbu * PM_PER_UM
    if pm < 1 or abs(pm - round(pm)) > 1e-6:
        raise SystemExit(f"unsupported database unit {dbu} um: not a whole number of picometres")
    return round(pm)


def common_grid(orig_dbu: float, new_dbu: float) -> tuple[float, int, int]:
    """(grid um, orig scale, new scale): the exact common grid of two dbus."""
    a, b = dbu_pm(orig_dbu), dbu_pm(new_dbu)
    g = math.gcd(a, b)
    return g / PM_PER_UM, a // g, b // g


def bbox_um(box: db.Box, unit: float) -> list[float] | None:
    if box.empty():
        return None
    return [round(v * unit, 4) for v in (box.left, box.bottom, box.right, box.top)]


def xor_stream(rel: str, orig_root: Path, new_root: Path) -> dict:
    orig_layout, orig = load_flat(orig_root / rel)
    new_layout, new = load_flat(new_root / rel)
    orig_dbu, new_dbu = orig_layout.dbu, new_layout.dbu
    unit, orig_scale, new_scale = common_grid(orig_dbu, new_dbu)
    square = unit * unit

    rows = []
    for key in sorted(set(orig) | set(new)):
        a = scaled(orig[key], orig_scale) if key in orig else db.Region()
        b = scaled(new[key], new_scale) if key in new else db.Region()
        diff = a ^ b
        rows.append({
            "layer": key[0], "datatype": key[1],
            "differs": not diff.is_empty(),
            "orig_um2": round(a.area() * square, 12),
            "new_um2": round(b.area() * square, 12),
            "xor_um2": round(diff.area() * square, 12),
            "xor_area_grid_units2": diff.area(),
            "xor_polys": diff.count(),
            "xor_bbox_um": bbox_um(diff.bbox(), unit),
            "only_in_orig_um2": round((a - b).area() * square, 12),
            "only_in_new_um2": round((b - a).area() * square, 12),
        })

    record = {
        "stream": rel,
        "orig_sha256": _sha(orig_root / rel),
        "new_sha256": _sha(new_root / rel),
        "orig_dbu": orig_dbu, "new_dbu": new_dbu,
        "grid_um": unit,
        "total_xor_um2": round(sum(r["xor_um2"] for r in rows), 12),
        "differing_layers": [r for r in rows if r["differs"]],
        "all_layers": rows,
    }
    del orig_layout, new_layout
    return record


def _sha(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--orig-root", default=str(DEFAULT_ORIG_ROOT),
                    help="root holding the committed streams (default: <repo>/layout)")
    ap.add_argument("--new-root", required=True,
                    help="root holding the regenerated streams")
    ap.add_argument("streams", nargs="+",
                    help="stream paths relative to both roots, e.g. cell_candidate1/cell_candidate1.gds")
    args = ap.parse_args(argv)

    orig_root, new_root = Path(args.orig_root), Path(args.new_root)
    records = [xor_stream(rel, orig_root, new_root) for rel in args.streams]
    json.dump(records, sys.stdout, indent=1)
    print()
    differing = [r for r in records if r["differing_layers"]]
    for r in differing:
        layers = ", ".join(f"{d['layer']}/{d['datatype']} +{d['only_in_new_um2']:.6g}"
                           f"/-{d['only_in_orig_um2']:.6g} um2" for d in r["differing_layers"])
        print(f"DIFF {r['stream']}: {layers}", file=sys.stderr)
    if not differing:
        print(f"OK: {len(records)} stream(s) identical on every layer", file=sys.stderr)
    return 1 if differing else 0


if __name__ == "__main__":
    sys.exit(main())
