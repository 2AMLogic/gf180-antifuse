# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Draw one Candidate 1 cell as a tiled test array at a candidate pitch.

Issue #924 (part 2 of the compact antifuse macro, #922) asks for the smallest
pitch at which one drawn Candidate 1 cell tiles clean on the stock native
deck. This module draws the test array for one candidate; ``sweep.py`` runs
the deck on each and keeps the record.

The cell is the committed ``cell_candidate1`` (grid point ``C1_Amin_Gmin``,
the Minimum point: thin-oxide NMOS capacitor W = 1.0 um, L = 0.28 um, in
series with ``nfet_06v0`` W = 0.42 um, L = 0.70 um), read from its GDS
unchanged. The assumption on the access device is that it stays this 6.0 V
Minimum device; the program bias scheme (#925) may replace it.

Placement follows Region I of the compact 32 x 32 array
(``layout/array_32x32/compact/low_voltage.py``), where the same cell tiles
clean today at 7.62 x 5.7 um:

- alternate columns are mirrored, so an access ring arm is shared between a
  column pair and a capacitor ring arm between two pairs;
- the same body-tap rings of abutting cells are merged by ``compact.taps.share``,
  the Region I routine, and LVPWELL is added on each capacitor island as the
  array assembly does;
- rows are not mirrored (the cell's north and south edges are the same
  distance apart either way).

Three knobs move the array off the Region I arrangement. ``pitch_y`` is the
row pitch. ``pitch_x`` is the column pitch: a cell is 8.44 um wide and each
of its two vertical seams already shares a 0.42 um ring arm, so a smaller
``pitch_x`` interlocks the rings further. ``interlock_acc`` says how much of
that goes into the access-access seam; the rest goes into the
capacitor-capacitor seam. Both are zero at the Region I pitch.

``wiring`` selects what is routed through the tile:

- ``none``: devices and rings only. This is a device-only pitch and is
  reported as such.
- ``region_i``: the Region I wiring, track for track. Each cell lands its
  four nets through a via ladder: BL on Metal4, WL on Metal3, PL on
  MetalTop (Metal5) and VB on Metal2. BL then runs down its column on
  Metal4, WL, PL and VB along their row on Metal3, MetalTop and Metal2, and
  a Metal4 body bus west of the array collects the VB row tracks. The three
  row tracks run over the cells. ``body_y`` places the VB row track above the
  cell origin: 3.05 um by default, inside the row, clear of the cell's CN
  strap (top at 2.21 um) and its other Metal2 landings; Region I itself puts
  it at 4.55 um, in the next row's ring band, which needs a row pitch of
  about 4.74 um or more.

Usage (repository root, needs the ``klayout`` wheel):

    uv run --no-project --script layout/compact_cell_pitch/tile.py \\
        --pitch 7.62 5.7 --wiring region_i --output /tmp/tile.gds

``--output`` is required; nothing in the repository is written.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import sys
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
sys.path[:0] = [str(LAYOUT), str(LAYOUT / "array_32x32")]
from compact.taps import share  # noqa: E402  the Region I merge of abutting same-body contacts
from gds_helpers import METALS, VIAS, snap_grid, via, wire, write_gds  # noqa: E402

CELL = "cell_candidate1"
CELL_GDS = LAYOUT / CELL / (CELL + ".gds")
TOP = "c1_pitch_tile"
LVPWELL = (204, 0)
COMP, POLY, MOS_CAP_MK = (22, 0), (30, 0), (166, 5)

BASE_PITCH = (7.62, 5.7)  # um, the Region I pitch of this cell (compact/build.py REGIONS)
PAIR_DX = 13.52           # um, x displacement of a pair's mirrored cell at BASE_PITCH
REGION_I_BODY_Y = 4.55   # um, Region I's own VB row track above the cell origin
BODY_Y = 3.05             # um, default VB row track (Metal2), inside the row
LANDINGS = {"BL": (5.69, 0.21), "WL": (5.05, 1.38), "PL": (0.21, 0.36), "VB": (1.99, 3.385)}
END_METAL = {"BL": 4, "WL": 3, "PL": 5, "VB": 2}  # Metal1..5 index each net leaves its cell on
TRACE = 0.5               # um, route width and landing pad, as Region I draws them
WORD_Y = 1.8              # um, word-line row track (Metal3) above the cell origin
PL_Y = 0.36               # um, plate row track (MetalTop) above the cell origin
SPINE_X = -3.0            # um, body bus (Metal4) west of the array
WIRINGS = ("none", "region_i")


def interlock_cap(pitch_x, interlock_acc):
    """How far the capacitor-capacitor seam interlocks at ``pitch_x`` (um).

    A pair spans two cells sharing one 0.42 um access arm; shrinking the
    pitch below the Region I value by d tightens each seam by 2d in total.
    """
    return snap_grid(2 * (BASE_PITCH[0] - pitch_x) - interlock_acc)


def import_leaf(layout):
    """Copy the committed cell into ``layout`` as one flattened leaf without pin texts."""
    source = db.Layout()
    source.read(str(CELL_GDS))
    if abs(source.dbu - layout.dbu) > 1e-12:
        raise ValueError(f"Expected {layout.dbu} um DBU for {CELL}, got {source.dbu}")
    leaf = layout.create_cell(CELL)
    leaf.copy_tree(source.top_cell())
    leaf.flatten(-1, True)
    for index in layout.layer_indexes():
        if layout.get_info(index).datatype == 10:
            leaf.shapes(index).clear()
    return leaf


def capacitor_island(layout, leaf):
    """The capacitor's COMP island: active under the marked thin-oxide gate."""
    def region(layer):
        return db.Region(leaf.begin_shapes_rec(layout.layer(*layer))).merged()

    gate = region(COMP) & region(POLY) & region(MOS_CAP_MK)
    island = region(COMP).interacting(gate)
    if island.count() != 1:
        raise ValueError(f"Expected one capacitor island in {CELL}, found {island.count()}")
    return island


def placements(columns, rows, pitch_x, pitch_y, interlock_acc):
    """(row, col, database-unit transform, micrometre transform, mirrored) per cell.

    The database-unit transform places the instance and its well; the
    micrometre one locates the wiring landings."""
    sites = []
    for row in range(rows):
        for col in range(columns):
            mirrored = col % 2 == 1
            dx = (col - 1) * pitch_x + PAIR_DX - interlock_acc if mirrored else col * pitch_x
            code, dy = (2 if mirrored else 0), row * pitch_y
            unit = db.Trans(code, mirrored, round(dx * 1000), round(dy * 1000))
            sites.append((row, col, unit, db.DTrans(code, mirrored, dx, dy), mirrored))
    return sites


def draw_wiring(layout, top, sites, pitch_y, body_y):
    """Route BL, WL, PL and VB through the tile as Region I does."""
    if body_y + TRACE / 2 > pitch_y + LANDINGS["BL"][1] - TRACE / 2:
        raise ValueError(f"a VB row track at {body_y} um overlaps the next row's BL landing "
                         f"at a row pitch of {pitch_y} um")

    def ladder(x, y, lower, upper):
        for k in range(lower - 1, upper - 1):
            via(layout, top, METALS[k + 1], VIAS[k], x, y, width=TRACE)

    taps = defaultdict(lambda: defaultdict(list))
    for row, _, _, trans, _ in sites:
        base = row * pitch_y
        for pin, upper in END_METAL.items():
            point = trans * db.DPoint(*LANDINGS[pin])
            x, y = snap_grid(point.x), snap_grid(point.y)
            ladder(x, y, 1, upper)
            if pin == "VB":
                wire(layout, top, 34, x, y, x, y, TRACE)
                wire(layout, top, 36, x, y, x, base + body_y, TRACE)
            if pin == "WL":
                wire(layout, top, 42, x, y, x, base + WORD_Y, TRACE)
            taps[row][pin].append(x)
    for row, pins in taps.items():
        base = row * pitch_y
        wire(layout, top, 42, min(pins["WL"]), base + WORD_Y, max(pins["WL"]), base + WORD_Y, TRACE)
        wire(layout, top, 81, min(pins["PL"]), base + PL_Y, max(pins["PL"]), base + PL_Y, TRACE)
        wire(layout, top, 36, SPINE_X, base + body_y, max(pins["VB"]), base + body_y, TRACE)
        ladder(SPINE_X, base + body_y, 2, 4)
    rows = max(row for row, _, _, _, _ in sites) + 1
    for col in sorted({col for _, col, _, _, _ in sites}):
        x = next(snap_grid((trans * db.DPoint(*LANDINGS["BL"])).x)
                 for _, c, _, trans, _ in sites if c == col)
        wire(layout, top, 46, x, LANDINGS["BL"][1], x, (rows - 1) * pitch_y + 0.42, TRACE)
    wire(layout, top, 46, SPINE_X, body_y, SPINE_X, (rows - 1) * pitch_y + body_y, TRACE)


def build(pitch_x, pitch_y, *, interlock_acc=0.0, wiring="region_i", body_y=BODY_Y,
          columns=6, rows=6):
    """Return the layout of the tiled test array."""
    if wiring not in WIRINGS:
        raise ValueError(f"unknown wiring {wiring!r}, expected one of {WIRINGS}")
    if columns < 2 or columns % 2 or rows < 2:
        raise ValueError("the tile needs an even column count of at least 2 and at least 2 rows")
    px, py, lock = (snap_grid(v) for v in (pitch_x, pitch_y, interlock_acc))
    if min(px, py) <= 0 or lock < 0 or interlock_cap(px, lock) < 0:
        raise ValueError(f"pitch {pitch_x} x {pitch_y} with access interlock {interlock_acc} "
                         "is not a positive pitch with non-negative seams")
    layout = db.Layout()
    layout.dbu = 0.001
    leaf = import_leaf(layout)
    island = capacitor_island(layout, leaf)
    well = layout.layer(*LVPWELL)
    top = layout.create_cell(TOP)
    sites = placements(columns, rows, px, py, lock)
    for _, _, unit, _, _ in sites:
        top.insert(db.CellInstArray(leaf.cell_index(), unit))
        top.shapes(well).insert(island.transformed(unit))
    if wiring == "region_i":
        draw_wiring(layout, top, sites, py, snap_grid(body_y))
    share(layout, top, "I")
    return layout


def write(layout, path):
    write_gds(layout, path, dbu=0.001)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pitch", nargs=2, type=float, metavar=("X", "Y"), required=True)
    parser.add_argument("--interlock-acc", type=float, default=0.0)
    parser.add_argument("--wiring", choices=WIRINGS, default="region_i")
    parser.add_argument("--body-y", type=float, default=BODY_Y)
    parser.add_argument("--columns", type=int, default=6)
    parser.add_argument("--rows", type=int, default=6)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    layout = build(*args.pitch, interlock_acc=args.interlock_acc, wiring=args.wiring,
                   body_y=args.body_y, columns=args.columns, rows=args.rows)
    write(layout, args.output)
    return 0


if __name__ == "__main__":
    sys.exit(main())
