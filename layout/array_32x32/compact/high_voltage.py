"""Route the Region II checkerboard in rows of horizontal LDMOS devices."""

import klayout.db as db
from gds_helpers import METALS, VIAS, via, wire, write_gds
from route_matrix import cell_calls
from regions import LAYOUT
from compact.taps import close_spacing


def build(region, dest):
    calls = cell_calls(region)
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(region.top)
    cells = {}
    for name, _ in calls.values():
        if name in cells:
            continue
        source = db.Layout()
        source.read(str(LAYOUT / name / (name + ".gds")))
        if abs(source.dbu - layout.dbu) > 1e-12:
            raise ValueError(f"Expected {layout.dbu} um DBU for {name}, got {source.dbu}")
        inst = {i.cell.name: i.cell for i in source.top_cell().each_inst()}
        parts = []
        for part in ("acc", "cap"):
            leaf = layout.create_cell(name + "_" + part)
            leaf.copy_tree(inst[part + "__" + part])
            leaf.flatten(-1, True)
            parts.append(leaf)
        cells[name] = parts

    def trace(layer, x, y, ex, ey, width=0.5):
        wire(layout, top, layer, x, y, ex, ey, width)

    def ladder(x, y, lower, upper):
        for k in range(lower - 1, upper - 1):
            via(layout, top, METALS[k + 1], VIAS[k], x, y, width=0.5)

    def label(net, layer, x, y):
        top.shapes(layout.layer(layer, 10)).insert(db.DText(net, x, y))

    pitch = region.pitch[1]
    bl = {col: [] for col in region.columns}

    def row_center(row):
        # The access widths repeat in pairs of rows. Give the boundary where
        # widths change an extra 0.27 µm for the neighboring 6 V cap oxide.
        return row * pitch - (0.27 if row % 2 else 0)

    for row in region.rows:
        y = row_center(row)
        first = 0.0
        for col in region.columns:
            name, _ = calls[row, col]
            access, cap = cells[name]
            ax = round(first + access.dbbox().height() / 2, 3)
            cx = round(first + access.dbbox().height() + 2.22, 3)
            cy = y - 1.71
            top.insert(
                db.DCellInstArray(access.cell_index(), db.DTrans(1, False, ax, y))
            )
            top.insert(db.DCellInstArray(cap.cell_index(), db.DTrans(cx, cy)))
            cap_gate = db.Region(cap.shapes(layout.layer(22, 0))) & db.Region(
                cap.shapes(layout.layer(30, 0))
            )
            cap_width = round(cap_gate.bbox().height() * layout.dbu, 2)
            top.shapes(layout.layer(166, 5)).insert(
                db.DBox(cx - 0.1, cy - 0.1, cx + 1.66, cy + cap_width + 0.1)
            )
            # Connect both access source fingers to the private capacitor gate.
            # Use the two M1 gate pads for the word line through their common bridge.
            gx = ax - (access.dbbox().height() / 2 - 1.45)
            trace(34, gx, y - 0.87, gx, y + 0.87, 0.38)
            ladder(gx, y + 0.87, 1, 3)
            trace(36, ax - 1, y - 1.72, ax - 1, y + 1.72)
            for dy in (-1.72, 1.72):
                ladder(ax - 1, y + dy, 1, 2)
            gxcap, gycap = cx + 0.85, cy + cap_width + 0.96
            ladder(gxcap, gycap, 1, 2)
            trace(36, ax - 1, y + 1.72, gxcap, y + 1.72)
            trace(36, gxcap, y + 1.72, gxcap, gycap)

            trace(34, cx + 0.21, cy + 0.21, cx + 1.49, cy + 0.21, 0.28)
            ladder(cx + 0.21, cy + 0.21, 1, 5)
            ladder(ax, y, 1, 3)
            bl[col].append((ax, y))
            # Both fully contacted substrate rings reach a common M2 row return.
            for bx, by in ((ax, y - 2.48), (cx + 0.21, cy - 0.86)):
                ladder(bx, by, 1, 2)
                trace(36, bx, by, bx, y - 2.65)
            if col == region.columns.start:
                left_gate, left_plate = gx, cx + 0.21
            first = round(cx + cap.dbbox().right + 0.99, 3)
        trace(42, left_gate, y + 0.87, gx, y + 0.87)
        label(f"WL_{row}_II", 42, left_gate, y + 0.87)
        trace(81, left_plate, cy + 0.21, cx + 0.21, cy + 0.21)
        label(f"PL_{row}_II", 81, left_plate, cy + 0.21)
        trace(36, -0.85, y - 2.65, cx + 0.21, y - 2.65)
        ladder(-0.85, y - 2.65, 2, 4)
    for col, sites in bl.items():
        x = round((max(p[0] for p in sites) + min(p[0] for p in sites)) / 2, 3)
        for ax, y in sites:
            trace(42, ax, y, x, y)
            ladder(x, y, 3, 4)
        trace(46, x, sites[0][1], x, sites[-1][1])
        label(f"BL_{col}", 46, x, sites[0][1])
    trace(46, -0.85, -2.65, -0.85, row_center(region.last_row) - 2.65)
    label("VSS", 46, -0.85, -2.65)
    # Join overlapping substrate-tap implants where facing rings come
    # within the foundry's 0.4 µm PPLUS spacing.
    layer = layout.layer(31, 0)
    implants = db.Region(top.begin_shapes_rec(layer)).merged()
    top.shapes(layer).insert(close_spacing(implants, layout.dbu, 0.405) - implants)
    # Preserve the full guard enclosure on every LDMOS. Where like 10 V
    # guard fields face across a row boundary, join both coincident masks.
    region10 = db.Region(top.begin_shapes_rec(layout.layer(226, 0))).merged()
    cap_field = db.Region(top.begin_shapes_rec(layout.layer(55, 0))) - region10
    top.shapes(layout.layer(55, 0)).insert(
        close_spacing(cap_field, layout.dbu, 0.445) - cap_field
    )
    joined = close_spacing(region10, layout.dbu, 0.445)
    for number in (55, 226):
        top.shapes(layout.layer(number, 0)).insert(joined - region10)
    write_gds(layout, dest / (region.top + ".gds"))
    (dest / "reference.spice").write_bytes(
        (region.directory / "reference.spice").read_bytes()
    )
