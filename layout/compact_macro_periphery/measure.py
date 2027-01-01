# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Measure block areas, pin edges and the VPP spacing on the committed periphery stream.

    layout/compact_macro_periphery/measure.py [--check]

Writes ``measurements.json`` beside this file; ``--check`` compares it with a
fresh measurement instead. Everything is read from the delivered stream (the
tracked ``compact_periphery.gds.gz``, or the artifact-store entry selected in
``layout/delivered.json``): a block's area is the bounding box of its cell
times the number of times the stream places it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
import tempfile
from collections import Counter
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import delivery  # noqa: E402

NETLISTS = HERE.parents[1] / "design" / "netlists"
NAME = "layout/compact_macro_periphery/compact_periphery.gds"
ROW_PITCH, WEST_EDGE, EAST_EDGE, BL_Y = 25.3, -11.5, 1198.5, -2.9     # generate.py
ARRAY_BOX = (-8.46, -3.36, 1195.41, 1619.45)
BASELINE = {"width_um": 4670.5, "height_um": 5615.95, "area_um2": 26229294.5}      # PR #997
TOP = "compact_periphery"
# The groups the issue asks for. Level shifter and limiter are both inside compact_word_driver. The
# predecoder and word-driver cells hold devices only: their wiring is in the row slice.
GROUPS = {
    "row and group decoders": ("compact_decode", "compact_predecoder"),
    "word drivers (level shifters and limiters)": ("compact_word_driver",),
    "bit-line drivers (with isolation switches)": ("compact_bl_driver",),
    "control": ("compact_control",),
    "sense path": ("compact_sense",),
    "cascode bias": ("compact_cas",),
}
NETLIST_NAMES = ("compact_periphery", "compact_word_driver", "compact_bl_driver", "compact_predecoder",
                 "compact_decode", "compact_control", "compact_sense", "compact_sense_slice",
                 "compact_sense_reference", "compact_cas", "cm_bit", "cm_dlat", "cm_inv", "cm_nand2",
                 "cm_nand3", "cm_nor2", "cm_nor4", "cm_slew", "cm_tg", "cm_tgw", "cm_winv")


def load(data=None):
    """A layout of the delivered stream, or of the uncompressed ``data``."""
    layout = db.Layout()
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "in.gds"
        raw.write_bytes(delivery.delivered_bytes(NAME) if data is None else data)
        layout.read(str(raw))
    return layout


def placements(layout):
    """How many times each cell is placed under the top cell."""
    count = Counter({layout.cell(TOP).cell_index(): 1})
    for index in layout.each_cell_top_down():
        for inst in layout.cell(index).each_inst():
            count[inst.cell_index] += count[index] * inst.size()
    return {layout.cell(i).name: n for i, n in count.items()}


def size(cell):
    box = cell.dbbox()
    return round(box.width(), 3), round(box.height(), 3)


def pins(layout):
    """{name: (x, y)} of the top cell's labels."""
    out = {}
    for spec in ((36, 10), (42, 10), (46, 10)):
        index = layout.find_layer(*spec)
        if index is None:
            continue
        for shape in layout.cell(TOP).shapes(index).each():
            if shape.is_text():
                text = shape.text
                out[text.string] = (round(text.x * layout.dbu, 3), round(text.y * layout.dbu, 3))
    return out


def edges(found):
    """Which edge each label lies on: three outer edges, or one of the three that face the array."""
    xs, ys = [p[0] for p in found.values()], [p[1] for p in found.values()]
    west, south, north = min(xs), min(ys), max(ys)

    def edge(name, x, y):
        if x == west:
            return "west"
        if y == south:
            return "south"
        if y == north:
            return "north"
        if name.startswith(("WL_", "PL_")):
            return {WEST_EDGE: "array west", EAST_EDGE: "array east"}.get(x, "inside")
        return "array south" if y == BL_Y else "inside"

    return {name: edge(name, x, y) for name, (x, y) in found.items()}


def area(width, height):
    return round(width * height, 1)


def regions(layout, placed):
    """Where the outline goes: the two stacks of row slices, the south block, the array and the rest."""
    width, height = size(layout.cell(TOP))
    slice_w, _ = size(layout.cell("compact_row_slice"))
    south_w, south_h = size(layout.cell("compact_south"))
    # a slice is one row high: its bounding box is counted at the row pitch
    rows = area(slice_w, ROW_PITCH * placed["compact_row_slice"])
    south = area(south_w, south_h)
    array = area(ARRAY_BOX[2] - ARRAY_BOX[0], ARRAY_BOX[3] - ARRAY_BOX[1])
    outline = area(width, height)
    return {"row slices, west and east (routing over the cells included)": rows,
            "south block (routing included)": south,
            "array footprint (not periphery)": array,
            "strips, interface margins, VPP bus, logic stubs and empty corners": round(outline - rows - south - array, 1)}


def measure():
    delivered = delivery.delivered_bytes(NAME)
    layout = load(delivered)
    placed = placements(layout)
    blocks = {}
    for name in (n for group in GROUPS.values() for n in group):
        width, height = size(layout.cell(name))
        blocks[name] = {"width_um": width, "height_um": height, "instances": placed[name],
                        "area_um2": round(width * height, 1), "total_area_um2": round(width * height * placed[name], 1)}
    groups = {g: round(sum(blocks[n]["total_area_um2"] for n in names), 1) for g, names in GROUPS.items()}
    width, height = size(layout.cell(TOP))
    outline = round(width * height, 1)
    parts = regions(layout, placed)
    periphery = round(outline - parts["array footprint (not periphery)"], 1)
    found = pins(layout)
    where = edges(found)
    logic = [n for n in found if n.startswith(("A_", "B_", "DOUT_")) or n in ("PROG", "RD", "BUSY")]
    vx, vy = found["VPP"]

    def nearest(names):
        name = min(names, key=lambda n: math.dist((vx, vy), found[n]))
        return {"pin": name, "distance_um": round(math.dist((vx, vy), found[name]), 3)}

    return {
        "gds_sha256": hashlib.sha256(delivered).hexdigest(),
        "netlists_sha256": {n: hashlib.sha256((NETLISTS / f"{n}.spice").read_bytes()).hexdigest()
                            for n in NETLIST_NAMES},
        "outline": {"width_um": width, "height_um": height, "area_um2": outline,
                    "without_the_array_um2": periphery},
        "baseline_pr_997": {**BASELINE, "outline_ratio": round(outline / BASELINE["area_um2"], 4),
                            "without_the_array_ratio": round(periphery / BASELINE["area_um2"], 4)},
        "regions_um2": parts,
        "blocks": blocks,
        "groups_um2": groups,
        "block_cells_um2": round(sum(groups.values()), 1),
        "pins": {"count": len(found),
                 "logic_edges": dict(Counter(where[n] for n in logic)),
                 "supply_edges": {n: where[n] for n in ("VPP", "VDD", "VSS")},
                 "array_edges": dict(Counter(where[n] for n in found
                                             if n.startswith(("WL_", "PL_", "BL_")) or n == "VB"))},
        "vpp": {"xy_um": [vx, vy], "nearest_logic_pin": nearest(logic),
                "nearest_other_pin": nearest([n for n in found if n != "VPP"])},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    record = json.dumps(measure(), indent=1, sort_keys=True) + "\n"
    path = HERE / "measurements.json"
    if args.check:
        if path.read_text() != record:
            sys.exit("DRIFT: measurements.json differs from a fresh measurement")
        print("OK")
        return 0
    path.write_text(record)
    print(record)
    return 0


if __name__ == "__main__":
    sys.exit(main())
