"""Add the isolated 5 V digital well and connect its outer substrate guard.

Run by generate_demo_top.py under KLayout's embedded Python on the temporary
composed stream. All coordinates are in micrometres in the routed demo.
"""

import pya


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


def isolate(layout):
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

    # LPW.3 requires 2.5 µm DNWELL enclosure. The macro's existing N-well
    # contacts bias this single deep well from digital VDD (DEF * VNW).
    nwell, pwell = placed(21), placed(204)
    deep_well = pya.DBox(11.5, 92, 209.5, 287.5)
    enclosure = (nwell + pwell).bbox().enlarged(round(2.5 / layout.dbu))
    if not enclosure.inside(deep_well.to_itype(layout.dbu)):
        raise ValueError("Digital wells escaped their DNWELL enclosure")
    top.shapes(layout.layer(12, 0)).insert(deep_well)
    top.shapes(layout.layer(55, 0)).insert(deep_well.enlarged(0.6))  # DV.1
    # Five row notches need extra LVPWELL enclosure of NCOMP inside
    # DNWELL (DF.8_MV). Stop at the foundry cells' drawn N-well edges.
    ncomp = placed(22) & placed(32) & pwell
    extra = ncomp.sized(round(0.6 / layout.dbu)) - (pwell + nwell)
    top.shapes(layout.layer(204, 0)).insert(extra)

    # DN.3, DF.18. The outer P+ guard contacts the surrounding substrate.
    # Keep all four sides continuous on COMP, Pplus and Metal1.
    left, bottom, right, upper = 8, 88.5, 213, 291
    for layer, width in ((22, 0.6), (31, 1.0), (34, 0.6)):
        h = width / 2
        for x in (left, right):
            box(layer, x - h, bottom - h, x + h, upper + h)
        for y in (bottom, upper):
            box(layer, left - h, y - h, right + h, y + h)
    for x in range(left, right + 1):
        for y in (bottom, upper):
            box(33, x - 0.11, y - 0.11, x + 0.11, y + 0.11)
    for y in range(90, upper):
        for x in (left, right):
            box(33, x - 0.11, y - 0.11, x + 0.11, y + 0.11)

    # Metal1 through Metal5 to the analog return routed at (105, 82).
    for layer, half in (
        (35, 0.13),
        (36, 0.25),
        (38, 0.13),
        (42, 0.25),
        (40, 0.13),
        (46, 0.25),
        (41, 0.13),
        (81, 0.25),
    ):
        box(layer, 105 - half, bottom - half, 105 + half, bottom + half)
    box(81, 104.75, 81.75, 105.25, bottom + 0.25)


if __name__ == "__main__":
    layout = pya.Layout()
    layout.read(gds_path)  # noqa: F821 - supplied with klayout -rd
    isolate(layout)
    options = pya.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(gds_path, options)  # noqa: F821
