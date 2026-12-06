# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Measure projected functional geometry inside the tight active (COMP) box."""

import argparse
import json
from pathlib import Path

import klayout.db as db

# Drawn layers present in the original unfilled array. Includes capacitor
# recognition and pin polygons. Text has zero area and dummy masks are excluded.
DRAWN = {
    (11, 39),
    (12, 0),
    (21, 0),
    (22, 0),
    (30, 0),
    (31, 0),
    (32, 0),
    (33, 0),
    (34, 0),
    (35, 0),
    (36, 0),
    (38, 0),
    (40, 0),
    (41, 0),
    (42, 0),
    (46, 0),
    (55, 0),
    (81, 0),
    (81, 10),
    (166, 5),
    (204, 0),
    (210, 0),
    (226, 0),
}


def areas(layout):
    top = layout.top_cell()
    bounds = top.bbox_per_layer(layout.layer(22, 0))
    if bounds.area() == 0:
        raise ValueError("No device active area on COMP (22/0)")
    masks = db.Region()
    for number, datatype in sorted(DRAWN):
        layer = layout.find_layer(number, datatype)
        if layer is not None:
            masks += db.Region(top.begin_shapes_rec(layer))
    empty = (db.Region(bounds) - masks).area()
    return bounds, empty


def require_compact(layout):
    bounds, empty = areas(layout)
    if 10 * empty >= bounds.area():
        raise ValueError(
            f"Open area is {100 * empty / bounds.area():.4f}%, target is below 10%"
        )


def measure(path):
    layout = db.Layout()
    layout.read(str(path))
    box, empty = areas(layout)
    unit = layout.dbu
    outline = layout.top_cell().bbox()
    return {
        "device_box_um": [
            round(v * unit, 3) for v in (box.left, box.bottom, box.right, box.top)
        ],
        "device_box_area_um2": round(box.area() * unit**2, 8),
        "empty_area_um2": round(empty * unit**2, 8),
        "empty_percent": round(100 * empty / box.area(), 8),
        "full_macro_area_um2": round(outline.area() * unit**2, 8),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "gds",
        type=Path,
        nargs="?",
        default=Path(__file__).resolve().parents[1] / "array_32x32.gds",
    )
    print(json.dumps(measure(parser.parse_args().gds), indent=2))
