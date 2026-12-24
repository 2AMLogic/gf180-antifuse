"""Add the isolated 5 V digital well and connect its outer substrate guard.

Run by generate_demo_top.py under KLayout's embedded Python on the temporary
composed stream. The deep well and the guard ring are derived from the placed
digital macro's own wells, so a re-placed or re-routed macro moves them with
it. ``strap_x`` and ``return_y`` arrive with ``klayout -rd`` from the pad table
(``digital_isolation.strap_um``): the column of the ring's Metal1-Metal5 stack
and the lower edge of the analog return's Metal5 run it lands on.
"""

import math

import pya

DWELL_MARGIN = 3.0  # LPW.3 needs 2.5 um of DNWELL around the wells; drawn on the 0.5 um grid
RING_OFFSET = 3.5  # the guard ring's centerline outside the deep well (DN.3, DF.18)
RING_METAL1_HALF = 0.3
GRID = 0.5
STRAP_LAYERS = ((35, 0.13), (36, 0.25), (38, 0.13), (42, 0.25), (40, 0.13), (46, 0.25), (41, 0.13), (81, 0.25))


def adapt_tap(layout, master):
    """Make a local physical-only tap variant with 0.16 µm implant margins."""
    cell = layout.cell("gf180mcu_fd_sc_mcu7t5v0__" + master)
    cell.name += "_demo_iso"

    def region(layer):
        return pya.Region(cell.shapes(layout.layer(layer, 0)))

    comp = region(22)
    tap = comp & region(31) & region(204)  # P+ tap inside the digital LVPWELL
    if tap.count() != 1 or not (comp & region(30)).is_empty():
        raise ValueError(f"Unexpected active geometry in physical-only cell {master}")
    smaller = tap.sized(-round(0.08 / layout.dbu))
    # Move the southern of the two contacts 0.03 µm into the resized tap.
    # CO.4 overlap is then >= 0.07 µm and CO.2a spacing is 0.255 µm.
    contacts = [
        s
        for s in cell.shapes(layout.layer(33, 0)).each()
        if tap.bbox().contains(s.bbox().center())
    ]
    if len(contacts) != 2:
        raise ValueError(f"Expected two p-well tap contacts in {master}")
    min(contacts, key=lambda s: s.bbox().bottom).transform(
        pya.Trans(0, round(0.03 / layout.dbu))
    )
    shapes = cell.shapes(layout.layer(22, 0))
    shapes.clear()
    shapes.insert((comp - tap) + smaller)


def deep_well(wells_um):
    """The wells' extent grown by DWELL_MARGIN, snapped outward to the 0.5 µm grid."""
    x0, y0, x1, y1 = wells_um
    return [
        math.floor((x0 - DWELL_MARGIN) / GRID + 1e-6) * GRID,
        math.floor((y0 - DWELL_MARGIN) / GRID + 1e-6) * GRID,
        math.ceil((x1 + DWELL_MARGIN) / GRID - 1e-6) * GRID,
        math.ceil((y1 + DWELL_MARGIN) / GRID - 1e-6) * GRID,
    ]


def guard_ring(deep_well_um):
    """The ring's centerline box, RING_OFFSET outside the deep well on every side."""
    x0, y0, x1, y1 = deep_well_um
    return [x0 - RING_OFFSET, y0 - RING_OFFSET, x1 + RING_OFFSET, y1 + RING_OFFSET]


def isolate(layout, strap_x, return_y):
    top = layout.cell("demo_top")
    digital = next(
        i for i in top.each_inst() if i.cell.name == "digital_n3__antifuse_digital_top"
    )
    for master in ("endcap", "filltie"):
        adapt_tap(layout, master)

    def placed(layer):
        region = pya.Region(digital.cell.begin_shapes_rec(layout.layer(layer, 0)))
        return region.transformed(digital.trans).merged()

    def box(layer, x0, y0, x1, y1):
        top.shapes(layout.layer(layer, 0)).insert(pya.DBox(x0, y0, x1, y1))

    def um(region_box):
        return [v * layout.dbu for v in (region_box.left, region_box.bottom, region_box.right, region_box.top)]

    # LPW.3 requires 2.5 µm DNWELL enclosure. The macro's existing N-well
    # contacts bias this single deep well from digital VDD (DEF * VNW).
    nwell, pwell = placed(21), placed(204)
    well = deep_well(um((nwell + pwell).bbox()))
    deep_well_box = pya.DBox(*well)
    enclosure = (nwell + pwell).bbox().enlarged(round(2.5 / layout.dbu))
    if not enclosure.inside(deep_well_box.to_itype(layout.dbu)):
        raise ValueError("Digital wells escaped their DNWELL enclosure")
    top.shapes(layout.layer(12, 0)).insert(deep_well_box)
    top.shapes(layout.layer(55, 0)).insert(deep_well_box.enlarged(0.6))  # DV.1
    # Five row notches need extra LVPWELL enclosure of NCOMP inside
    # DNWELL (DF.8_MV). Stop at the foundry cells' drawn N-well edges.
    ncomp = placed(22) & placed(32) & pwell
    extra = ncomp.sized(round(0.6 / layout.dbu)) - (pwell + nwell)
    top.shapes(layout.layer(204, 0)).insert(extra)

    # DN.3, DF.18. The outer P+ guard contacts the surrounding substrate.
    # Keep all four sides continuous on COMP, Pplus and Metal1.
    left, bottom, right, upper = guard_ring(well)
    ring_box = pya.DBox(left - RING_METAL1_HALF, bottom - RING_METAL1_HALF,
                        right + RING_METAL1_HALF, upper + RING_METAL1_HALF)
    if not ring_box.to_itype(layout.dbu).inside(digital.bbox()):
        raise ValueError("The guard ring does not fit inside the digital macro's extent")
    if not left + 1.0 < strap_x < right - 1.0 or not return_y < bottom - 0.5:
        raise ValueError(f"Guard strap ({strap_x}, {return_y}) is not inside the ring's south edge")
    for layer, width in ((22, 0.6), (31, 1.0), (34, 0.6)):
        h = width / 2
        for x in (left, right):
            box(layer, x - h, bottom - h, x + h, upper + h)
        for y in (bottom, upper):
            box(layer, left - h, y - h, right + h, y + h)
    for x in range(math.ceil(left), math.floor(right) + 1):
        for y in (bottom, upper):
            box(33, x - 0.11, y - 0.11, x + 0.11, y + 0.11)
    for y in range(math.ceil(bottom + 1.0), math.floor(upper)):
        for x in (left, right):
            box(33, x - 0.11, y - 0.11, x + 0.11, y + 0.11)

    # Metal1 through Metal5 to the analog return routed below the ring: a via
    # stack in one column and, on Metal5, the stub down to the return's run
    # (return_y is that run's lower edge). The stack must not touch the
    # macro's own metal on any layer it draws.
    for layer, half in STRAP_LAYERS:
        strap = pya.Region(pya.DBox(strap_x - half, bottom - half, strap_x + half, bottom + half).to_itype(layout.dbu))
        if layer == 81:
            strap += pya.Region(pya.DBox(strap_x - half, return_y, strap_x + half, bottom + half).to_itype(layout.dbu))
        if not placed(layer).interacting(strap).is_empty():
            raise ValueError(f"The guard strap touches digital metal on layer {layer}")
        box(layer, strap_x - half, bottom - half, strap_x + half, bottom + half)
        if layer == 81:
            box(layer, strap_x - half, return_y, strap_x + half, bottom + half)


if __name__ == "__main__":
    layout = pya.Layout()
    layout.read(gds_path)  # noqa: F821 - supplied with klayout -rd
    # klayout -rd passes every variable as a string
    isolate(layout, float(strap_x), float(return_y))  # noqa: F821
    options = pya.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(gds_path, options)  # noqa: F821
