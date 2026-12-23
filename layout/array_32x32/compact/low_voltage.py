"""Abut like body contacts along alternating columns of the two conventional arrays."""

import klayout.db as db
from gds_helpers import METALS, VIAS, via, wire, write_gds
from route_matrix import cell_calls, LANDINGS
from regions import LAYOUT
from compact.taps import share


def build(region, dest):
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(region.top)
    cells, calls = {}, cell_calls(region)
    for name, _ in calls.values():
        if name in cells:
            continue
        src = db.Layout()
        src.read(str(LAYOUT / name / (name + ".gds")))
        if abs(src.dbu - layout.dbu) > 1e-12:
            raise ValueError(f"Expected {layout.dbu} um DBU for {name}, got {src.dbu}")
        leaf = layout.create_cell(name)
        leaf.copy_tree(src.top_cell())
        leaf.flatten(-1, True)
        for i in layout.layer_indexes():
            if layout.get_info(i).datatype == 10:
                leaf.shapes(i).clear()
        cells[name] = leaf

    def trace(m, x, y, ex, ey):
        wire(layout, top, m, x, y, ex, ey, 0.5)

    def ladder(x, y, lower, upper):
        for k in range(lower - 1, upper - 1):
            via(layout, top, METALS[k + 1], VIAS[k], x, y, width=0.5)

    def label(n, m, x, y):
        top.shapes(layout.layer(m, 10)).insert(db.DText(n, x, y))

    left_tap = -0.86
    xp, yp = region.pitch
    for row in region.rows:
        y = row * yp
        taps = {"BL": [], "WL": [], "PL": [], "VB": []}
        for col in region.columns:
            name, _ = calls[row, col]
            i = col - region.columns.start
            # The next cell reflects around the shared guard stripe; its
            # access abuts access, or its capacitor abuts capacitor.
            mx = i % 2 == 1
            x = i * xp + (xp + 2 * left_tap if mx else 0.0)
            tr = db.DTrans(2 if mx else 0, mx, x, y)
            top.insert(db.DCellInstArray(cells[name].cell_index(), tr))
            for n, upper in (("BL", 4), ("WL", 3), ("PL", 5), ("VB", 2)):
                p = tr * db.DPoint(*LANDINGS[name][n])
                ladder(p.x, p.y, 1, upper)
                if n == "VB":
                    trace(34, p.x, p.y, p.x, p.y)
                    trace(36, p.x, p.y, p.x, y + region.body_y)
                if n == "WL":
                    trace(42, p.x, p.y, p.x, y + region.word_y)
                taps[n].append(p.x)
        for n, m, dy in (
            ("WL", 42, region.word_y),
            ("PL", 81, 0.36),
            ("VB", 36, region.body_y),
        ):
            xs = taps[n]
            lo = region.spine_x if n == "VB" else min(xs)
            trace(m, lo, y + dy, max(xs), y + dy)
            if n == "VB":
                ladder(lo, y + dy, 2, 4)
            else:
                label(f"{n}_{row}_{region.name}", m, lo, y + dy)
    for col, x in zip(region.columns, taps["BL"]):
        trace(46, x, 0.21, x, region.last_row * yp + 0.42)
        label(f"BL_{col}", 46, x, 0.21)
    trace(
        46,
        region.spine_x,
        region.body_y,
        region.spine_x,
        region.last_row * yp + region.body_y,
    )
    label(region.body, 46, region.spine_x, region.body_y)
    share(layout, top, region.name)
    write_gds(layout, dest / (region.top + ".gds"))
    (dest / "reference.spice").write_bytes(
        (region.directory / "reference.spice").read_bytes()
    )
