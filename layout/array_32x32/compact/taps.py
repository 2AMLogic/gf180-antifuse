"""Merge abutting same-body contacts in conventional MOS arrays."""

from collections import defaultdict
import klayout.db as db


def close_spacing(region, dbu, spacing):
    distance = round(spacing / (2 * dbu))
    return (
        region.sized(distance, 0, 2)
        .sized(-distance, 0, 2)
        .sized(0, distance, 2)
        .sized(0, -distance, 2)
    )


def share(layout, top, band):
    u = layout.dbu
    implant = 31 if band == "I" else 32
    # Collect only the body-tap shapes. The active islands and gate contacts
    # of the transistors and capacitors retain their original masks.
    guard = {}
    for inst in top.each_inst():
        leaf = inst.cell
        if leaf.cell_index() in guard:
            continue

        def raw(n):
            return db.Region(leaf.shapes(layout.layer(n, 0))).merged()

        active = raw(22)
        rings = active.interacting(raw(implant))
        cuts = raw(33).interacting(rings)
        m1 = raw(34).interacting(cuts)
        parts = {22: rings, 33: cuts, 34: m1, implant: raw(implant), 55: raw(55)}
        if band == "III":
            parts[21] = raw(21)
        guard[leaf.cell_index()] = parts
        for n, part in parts.items():
            remaining = raw(n) - part
            shapes = leaf.shapes(layout.layer(n, 0))
            shapes.clear()
            shapes.insert(remaining)
    allparts = defaultdict(db.Region)
    wells = defaultdict(db.Region)
    for inst in top.each_inst():
        for n, part in guard[inst.cell_index].items():
            group = part.transformed(inst.trans)
            allparts[n] += group
            if n == 21:
                for polygon in group.each():
                    box = polygon.bbox()
                    wells[box.left, box.right].insert(box)
    # Straight-sided well stripes serve the PMOS access gates and capacitor
    # bodies in their respective columns. The two oxide flavors stay separate.
    if wells:
        well_layer = top.shapes(layout.layer(21, 0))
        for group in wells.values():
            well_layer.insert(group.bbox())
    for n, spacing in ((22, 0.365), (34, 0.235), (implant, 0.405), (55, 0.445)):
        closed = (
            allparts[n].sized(round(spacing / u / 2)).sized(-round(spacing / u / 2))
        )
        for polygon in closed.each():
            for piece in polygon.break_(1800, 0):
                top.shapes(layout.layer(n, 0)).insert(piece)
    # Abutting cells can put two slightly offset cuts on the same contacted
    # rail. Keep one grid-aligned cut per legal site, preserving isolated taps.
    index = defaultdict(list)
    cuts = sorted(
        {
            (p.bbox().left, p.bbox().bottom, p.bbox().right, p.bbox().top)
            for p in allparts[33].each()
        }
    )
    step = round(0.47 / u)
    for x, y, r, t in cuts:
        col, row = x // step, y // step
        if any(
            abs(x - i) < step and abs(y - j) < step
            for a in range(col - 1, col + 2)
            for b in range(row - 1, row + 2)
            for i, j in index.get((a, b), ())
        ):
            continue
        index[col, row].append((x, y))
        top.shapes(layout.layer(33, 0)).insert(db.Box(x, y, r, t))
