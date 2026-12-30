"""Density fill for the compact macro, as one removable cell (issue #934).

The keep-outs are those of the PDK's own fill scripts
(``libs.tech/klayout/tech/scripts/fill_{comp,poly2,metal}.rb`` at the pinned
``open_pdks``), with three deliberate differences:

- metal dummies stand 1.0 um apart, not 1.2 or 2.0 um: the deck's DM.n.2b
  asks 0.98 um, and the stock 2 um Metal5 space gives 25 % at most, under the
  30 % of M5.4;
- metal and COMP each take a pass of large squares and then one of small
  squares in what is left, because one pass of the stock sizes leaves this
  outline under DCF.1b and M2.4;
- COMP keeps DCF.4 from the drawn diffusion itself, without the stock script's
  merging of diffusions closer than 20 um;
- no FEOL dummy enters a deep n-well (the array's plate wells);
- the edge band is FRAME_MARGIN, not the 26 um scribe-line band of a die.

The dummies are placed by KLayout's ``fill_region`` as arrays of leaf cells
under ``density_fill``, so deleting that one cell removes all of them.
"""
from __future__ import annotations

import klayout.db as db

CELL = "density_fill"
COMP, POLY2 = (22, 0), (30, 0)
METALS = {"Metal1": (34, 0), "Metal2": (36, 0), "Metal3": (42, 0), "Metal4": (46, 0), "Metal5": (81, 0)}
NWELL, DNWELL, LVPWELL, DUALGATE, RES_MK, NDMY, FUSETOP = (
    (21, 0), (12, 0), (204, 0), (55, 0), (110, 5), (111, 5), (75, 0))
DUMMY_LAYERS = {(layer, 4) for layer, _ in (COMP, POLY2, *METALS.values())}
FRAME_MARGIN = 2.0   # um of the outline's edge left without fill
COMP_SIZE, POLY2_SIZE, FEOL_PITCH, FEOL_SKEW = 5.0, 5.6, 7.0, 0.5
COMP_PASSES = ((5.0, 7.0), (3.0, 5.0), (2.0, 4.0))   # (square, pitch) um; the gap meets DCF.2b's 1.9
METAL_PASSES = ((5.0, 6.0), (2.0, 3.0))    # (square, pitch) um; the gap meets DM.n.2b
SKEW = 0.5                                 # um of stagger between columns (DM.10)
COMP_GAP, METAL_GAP = 2.0, 1.0             # um between a pass and the next
METAL_SPACE, FUSE_SPACE = 2.0, 6.0      # um to drawn metal of the layer (DM.3), to FuseTop (DM.8)
DENSITY = {"COMP": ("DCF.1b", 25), "Poly2": ("PL.8", 14), **{f"Metal{n}": (f"M{n}.4", 30) for n in range(1, 6)}}


def nm(um):
    return round(um * 1000)


def region(layout, cell, spec):
    index = layout.find_layer(*spec)
    out = db.Region() if index is None else db.Region(cell.begin_shapes_rec(index))
    out.merge()
    return out


def grown(shapes, um):
    return shapes.sized(nm(um))


def ring(shapes, um):
    return shapes.sized(nm(um)) - shapes.sized(-nm(um))


def leaf(layout, name, squares):
    cell = layout.create_cell(name)
    for spec, size in squares:
        half = nm(size) // 2
        cell.shapes(layout.layer(*spec)).insert(db.Box(-half, -half, half, half))
    return cell


def place(target, free, cell, size, pitch, skew):
    """Fill ``free`` from one lattice anchored at the origin, so that no two squares of a pass crowd.

    Only the columns are staggered: staggering rows as well would bring diagonal
    neighbours closer than the deck's dummy spacing."""
    half = nm(size) // 2
    target.fill_region(free, cell.cell_index(), db.Box(-half, -half, half, half),
                       db.Vector(nm(pitch), nm(skew)), db.Vector(0, nm(pitch)), db.Point(0, 0))


def add_fill(layout, top):
    """Add the fill under ``top`` and return the density of every filled mask over the outline."""
    outline = db.Region(top.bbox())
    inside = outline.sized(-nm(FRAME_MARGIN))
    drawn = {name: region(layout, top, spec) for name, spec in (("COMP", COMP), ("Poly2", POLY2), *METALS.items())}
    wells = {spec: region(layout, top, spec) for spec in (NWELL, DNWELL, LVPWELL, DUALGATE)}
    fuse = grown(region(layout, top, FUSETOP), FUSE_SPACE)
    res, ndmy = region(layout, top, RES_MK), region(layout, top, NDMY)
    target = layout.create_cell(CELL)

    comp_free = (inside - grown(drawn["COMP"], 3.5) - grown(drawn["Poly2"], 1.5) - ring(wells[NWELL], 1.3)
                 - grown(wells[DNWELL], 4.0) - ring(wells[LVPWELL], 1.3) - ring(wells[DUALGATE], 1.3)
                 - grown(res, 3.5) - grown(ndmy, 3.5) - fuse)
    poly_free = (inside - grown(drawn["COMP"], 3.2) - grown(drawn["Poly2"], 5.0) - ring(wells[NWELL], 1.0)
                 - grown(wells[DNWELL], 2.0) - ring(wells[LVPWELL], 1.0) - ring(wells[DUALGATE], 1.0)
                 - grown(res, 19.7) - grown(drawn["Metal1"], 2.0) - grown(drawn["Metal2"], 2.0)
                 - grown(ndmy, 29.7) - fuse)
    # A poly2 dummy strictly covers its COMP dummy (DPF.1).
    both = leaf(layout, "fill_feol", [((22, 4), COMP_SIZE), ((30, 4), POLY2_SIZE)])
    place(target, comp_free & poly_free, both, POLY2_SIZE, FEOL_PITCH, FEOL_SKEW)
    for number, (size, pitch) in enumerate(COMP_PASSES):
        taken = region(layout, target, (22, 4))
        cell = leaf(layout, f"fill_comp_{number}", [((22, 4), size)])
        place(target, comp_free - grown(taken, COMP_GAP), cell, size, pitch, SKEW)

    for name, spec in METALS.items():
        free = inside - grown(drawn[name], METAL_SPACE) - fuse
        for number, (size, pitch) in enumerate(METAL_PASSES):
            taken = region(layout, target, (spec[0], 4))
            cell = leaf(layout, f"fill_{name.lower()}_{number}", [((spec[0], 4), size)])
            place(target, free - grown(taken, METAL_GAP), cell, size, pitch, SKEW)

    top.insert(db.CellInstArray(target.cell_index(), db.Trans()))
    area = outline.area()
    report = {}
    for name, spec in (("COMP", COMP), ("Poly2", POLY2), *METALS.items()):
        dummy = region(layout, target, (spec[0], 4))
        total = 100 * (drawn[name] + dummy).merged().area() / area
        rule, bound = DENSITY[name]
        report[name] = {"drawn_pct": round(100 * drawn[name].area() / area, 3), "total_pct": round(total, 3),
                        "rule": rule, "bound_pct": bound, "pass": total >= bound}
    return report
