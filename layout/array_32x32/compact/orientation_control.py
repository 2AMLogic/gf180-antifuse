# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Build the MDN.10d orientation control and count its native DRC markers.

The control places the unmodified Region II access transistor master twice:
once at 0 degrees and once at 90 degrees, 30 um apart. Any MDN.10d marker that
appears only under the rotated placement is caused by orientation alone.

A second control turns the whole committed array by 90 degrees. Markers that
move to other transistors follow absolute direction, not the device.
"""

import argparse
import gzip
import json
import re
from collections import Counter
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "array_core/pinned_cells/cell_candidate2.gds"
DEVICE = "acc__acc"
TOP = "orientation_control"
OFFSET_UM = 30.0
RULE = "MDN.10d"
ARRAY = HERE.parent / "array_32x32.gds"
ROTATED_TOP = "array_32x32_r90"


def build(destination):
    layout = db.Layout()
    layout.read(str(SOURCE))
    device = layout.cell(DEVICE)
    if device is None:
        raise ValueError(f"{SOURCE} has no cell {DEVICE}")
    top = layout.create_cell(TOP)
    top.insert(db.CellInstArray(device.cell_index(), db.Trans(0, False, 0, 0)))
    top.insert(
        db.CellInstArray(
            device.cell_index(),
            db.Trans(1, False, round(OFFSET_UM / layout.dbu), 0),
        )
    )
    options = db.SaveLayoutOptions()
    options.add_cell(top.cell_index())
    options.write_context_info = False
    options.gds2_write_timestamps = False
    layout.write(str(destination), options)


def build_rotated_array(destination):
    """Write the committed array instanced once at 90 degrees under a new top cell."""
    layout = db.Layout()
    layout.read(str(ARRAY))
    array = layout.top_cell()
    top = layout.create_cell(ROTATED_TOP)
    top.insert(db.CellInstArray(array.cell_index(), db.Trans(1, False, 0, 0)))
    options = db.SaveLayoutOptions()
    options.write_context_info = False
    options.gds2_write_timestamps = False
    layout.write(str(destination), options)


def markers(report):
    """Count RULE markers by the cell instance path the deck reports."""
    path = Path(report)
    text = (gzip.open(path, "rt") if path.suffix == ".gz" else path.open()).read()
    counts = Counter()
    for item in re.findall(r"<item>(.*?)</item>", text, re.S):
        rule = re.search(r"<category>(.*?)</category>", item, re.S).group(1).strip("'")
        if rule == RULE:
            counts[re.search(r"<cell>(.*?)</cell>", item).group(1)] += 1
    return dict(sorted(counts.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write the control GDS here")
    parser.add_argument("--rotated-array", type=Path, help="Write the whole array rotated 90 degrees here")
    parser.add_argument("--report", type=Path, help="Count MDN.10d markers in this native DRC report")
    args = parser.parse_args()
    if args.output:
        build(args.output)
    if args.rotated_array:
        build_rotated_array(args.rotated_array)
    if args.report:
        print(json.dumps(markers(args.report)))


if __name__ == "__main__":
    main()
