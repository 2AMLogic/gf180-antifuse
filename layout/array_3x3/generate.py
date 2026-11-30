# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Generate the 3 x 3 Region I demo array with its row and column selectors.

The same two generators as the 32 x 32 addressed array draw it: route_matrix
routes the nine Candidate 1 cells as a Region I window of array_3x3.spice, and
the addressed-array composer adds the three row and three column selection
pairs around that master. Nothing here is drawn only for the 3 x 3.
"""
import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
sys.path.insert(0, str(LAYOUT / "array_core"))
from regions import I3  # noqa: E402
import route_matrix  # noqa: E402

_spec = importlib.util.spec_from_file_location("addressed_array", LAYOUT / "array_32x32" / "generate.py")
addressed = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(addressed)

TOP = "array_3x3"
# The core PR #599 sizes the nine-bit demo into; the README compares the
# measured outline against it (issue #633 acceptance).
SIZING_CORE_UM = (308, 304)
FILES = (TOP + ".gds", "reference.spice", "outline.json")


def draw(destination):
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        region_directory = Path(tmp)
        route_matrix.draw(I3, region_directory)
        assembly = addressed.Assembly(source=I3.source, top=TOP, bands=("I",),
                                      regions={"I": (I3.top, region_directory)})
        layout = addressed.draw(destination, assembly=assembly)
    box = layout.cell(TOP).dbbox()
    outline = {
        "cell": TOP,
        "left_um": round(box.left, 3),
        "bottom_um": round(box.bottom, 3),
        "right_um": round(box.right, 3),
        "top_um": round(box.top, 3),
        "width_um": round(box.width(), 3),
        "height_um": round(box.height(), 3),
        "cells": len(route_matrix.cell_calls(I3)),
        "selection_pairs": len(addressed.selectors(I3.source.read_text())) // 2,
        "sizing_core_um": list(SIZING_CORE_UM),
    }
    (destination / "outline.json").write_text(json.dumps(outline, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) if args.check else HERE
        draw(dest)
        for name in FILES:
            if args.check and (dest / name).read_bytes() != (HERE / name).read_bytes():
                raise SystemExit(f"Stale generated file: {name}")


if __name__ == "__main__":
    main()
