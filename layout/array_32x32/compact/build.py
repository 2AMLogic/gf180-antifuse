"""Place and route the 32-by-32 addressed array over its device footprint."""

from collections import defaultdict
from dataclasses import replace
from pathlib import Path
import sys

import klayout.db as db

HERE = Path(__file__).resolve().parent
ARRAY = HERE.parent
sys.path[:0] = [str(ARRAY), str(ARRAY.parent / "array_core")]
from generate import (
    CONTROLS,
    SOURCE,
    TOP,
    add_capacitor_wells,
    import_master,
    master_path,
    selectors,
    spice_interface,
)
from regions import I, II, III
from compact.channels import route_channels
from compact.high_voltage import build as draw_high_voltage
from compact.compact_selectors import draw as draw_selector, folded_pass_gate
from compact.low_voltage import build as draw_matrix
from gds_helpers import wire, write_gds

REGIONS = (
    replace(I, pitch=(7.62, 5.7), body_y=4.55),
    replace(II, pitch=(0, 6.35)),
    replace(III, pitch=(9.38, 5.7), body_y=4.55),
)


def generate_masters(work):
    """Build the seven source masters for assembly and independent terminal probes."""
    dirs = {}
    for name in CONTROLS:
        dirs[name] = work / name
        (folded_pass_gate if name == "pg_n06" else draw_selector)(
            name, master_path(name), dirs[name]
        )
    for region in REGIONS:
        folder = work / region.top
        folder.mkdir(exist_ok=True)
        (draw_high_voltage if region.name == "II" else draw_matrix)(region, folder)
        dirs[region.top] = folder
    return dirs


def build(out, work):
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(TOP)
    source = SOURCE.read_text()
    public = set(spice_interface(source, TOP))
    calls = selectors(source)
    dirs = generate_masters(work)
    masters, pins, interfaces = {}, {}, {}
    for name, directory in dirs.items():
        masters[name], pins[name] = import_master(layout, name, directory)
        interfaces[name] = spice_interface(
            (directory / "reference.spice").read_text(), name
        )

    names = [region.top for region in REGIONS] + list(CONTROLS)
    reference = [(dirs[name] / "reference.spice").read_text().strip() for name in names]
    reference.append(".subckt " + TOP + " " + " ".join(spice_interface(source, TOP)))
    for region in REGIONS:
        reference.append(
            " ".join(["Xregion_" + region.name, *interfaces[region.top], region.top])
        )
    reference.extend(" ".join([ident, *nets, name]) for ident, name, nets in calls)
    reference.append(".ends")
    (out / "reference.spice").write_text("\n".join(reference) + "\n")

    def place(name, ident, x, y, rotated=False):
        trans = db.DTrans(2 if rotated else 0, False, x, y)
        inst = top.insert(db.DCellInstArray(masters[name].cell_index(), trans))
        inst.set_property(1, ident)
        return trans

    def trace(layer, x, y, ex, ey, width=0.5):
        wire(layout, top, layer, x, y, ex, ey, width)

    def contact(layer, x, y):
        trace({42: 40, 81: 41}[layer], x, y, x, y, 0.26)
        trace(46, x, y, x, y)

    # Each vertical M4 trunk has one or more actual device terminals.
    # Sharing a track between terminals of one net saves a pair of escapes.
    endpoints = defaultdict(lambda: defaultdict(list))
    banks = []
    # Leave space for the five western selector columns. The three memory
    # matrices keep the same logical row and column order as the source.
    pairs = list(zip(calls[::2], calls[1::2]))
    low_w, high_w = 26.4, 56.8
    shelves = []
    left = 3 * low_w + 2 * high_w
    for region in REGIONS:
        name, band = region.top, region.name
        origin, bottom = left - masters[name].dbbox().left + 0.45, 3.5
        if band in ("I", "III"):
            shelves.extend((origin + k * low_w, 187.0) for k in range(3))
        place(name, "Xregion_" + band, origin, bottom)
        if band in ("I", "II"):
            add_capacitor_wells(
                layout,
                top,
                masters[name],
                origin,
                bottom,
                len(region.rows) * len(region.columns),
            )
        obstacles = [
            p.bbox().to_dtype(layout.dbu)
            for p in db.Region(masters[name].begin_shapes_rec(layout.layer(46, 0)))
            .merged()
            .each()
        ]
        lane = 0
        for pin in interfaces[name]:
            metal, px, py = pins[name][pin]
            x, y = origin + px, bottom + py
            if metal != 46:
                for obstacle in sorted(obstacles, key=lambda b: b.left):
                    if obstacle.left - 0.535 < lane < obstacle.right + 0.535:
                        lane = round(obstacle.right + 0.535, 3)
                trace(metal, x, y, origin + lane, y)
                x = origin + lane
                contact(metal, x, y)
                lane += 0.80
            endpoints[pin][x].append(y)
        left = (
            origin
            + max(masters[name].dbbox().right, lane)
            + (2.1 if region.name == "III" else 0.8)
        )

    # Group selectors by voltage domain before packing the four 10 V columns.
    def order(pair):
        ident = pair[0][0].split("_")
        return (pair[0][2][-1], int(ident[1]), ident[0])

    low = sorted((p for p in pairs if p[0][1] == "ls_hv06"), key=order)
    high = sorted((p for p in pairs if p[0][1] == "ls_hv10"), key=order)
    # Put three pairs above each short conventional matrix. That makes room
    # for six full 13-pair columns alongside the high-voltage banks.
    shelf_pairs = [
        p for p in low if p[0][0].startswith(("XLR_29_", "XLR_30_", "XLR_31_"))
    ]
    low = [p for p in low if p not in shelf_pairs]
    columns = [low[j : j + 13] for j in range(0, 78, 13)]
    columns += [high[j : j + 11] for j in range(0, 33, 11)] + [high[33:] + low[78:]]
    right = left
    left = 0
    placements = []
    for idx in (0, 1, 2, 6, 7, 8, 9, 3, 4, 5):
        if idx == 8:
            left = right
        column = columns[idx]
        width = high_w if column[0][0][1] == "ls_hv10" else low_w
        placements.append((left, 1.0, width, column))
        left += width
    for (left, bottom), pair in zip(shelves, shelf_pairs, strict=True):
        placements.append((left, bottom, low_w, [pair]))
    for left, base, width, column in placements:
        stops = defaultdict(list)
        for row, (shifter, switch) in enumerate(column):
            hv = shifter[1] == "ls_hv10"
            for slot, (ident, cname, args) in enumerate((shifter, switch)):
                if slot and hv:
                    tr = place(cname, ident, left + 54.6, base + 17.5, True)
                elif slot:
                    tr = place(cname, ident, left + 20.65, base)
                else:
                    tr = place(cname, ident, left + 0.45, base)
                for formal, net in zip(interfaces[cname], args, strict=True):
                    metal, px, py = pins[cname][formal]
                    site = tr * db.DPoint(px, py)
                    stops[net].append((site.x, round(site.y, 3)))
            base += 17.85 if hv else 15.4
            if hv and row + 1 < len(column) and column[row + 1][0][1] != shifter[1]:
                base += 0.65
        banks.append((left, width, stops))

    route_channels(layout, top, public, endpoints, banks, shelves, trace, contact)
    write_gds(layout, out / (TOP + ".gds"))
    return layout
