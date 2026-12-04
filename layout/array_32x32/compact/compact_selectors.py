"""Pack the original selector transistors; route two horizontal pin rows over them."""

from collections import defaultdict
from pathlib import Path

import klayout.db as db

from gds_helpers import wire, write_gds


def transistor_contacts(source, top):
    """Read each contacted M1 pin, M2 escape and named M3 bus from the routed master."""

    def shapes(layer):
        return top.shapes(source.layer(layer, 0))

    pins = {
        label.text.y: label.text.string
        for label in top.shapes(source.layer(42, 10)).each()
    }
    tracks = list(db.Region(shapes(36)).merged().each())
    exits = [s.bbox().center() for s in shapes(38).each()]
    result = {}
    for s in shapes(35).each():
        pt = s.bbox().center()
        (track,) = (p for p in tracks if p.inside(pt))
        (landing,) = (e for e in exits if track.inside(e))
        result[pt.to_s()] = pt, landing.x, pins.get(landing.y, "INB")
    return result


def folded_pass_gate(name, source_dir, directory):
    """Fold the 20 µm switch into two parallel 10 µm fingers with shared diffusion."""
    from native_deck import mos_seed_params, mos_terminals, run_klt_seed
    from gds_helpers import add_leaf
    import sys

    directory.mkdir(exist_ok=True)
    seed = "pg60_folded"
    params = mos_seed_params("nfet_06v0", 0.70, 20.0, fingers=2)
    run_klt_seed(
        Path(sys.executable).with_name("klt"), directory, ["mos_array"], params, seed
    )
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(name)
    leaf = add_leaf(layout, directory / (seed + ".gds"))
    dx, dy = -leaf.dbbox().left, -leaf.dbbox().bottom
    top.insert(db.DCellInstArray(leaf.cell_index(), db.DTrans(dx, dy)))
    tracks = {"A": 5.7, "B": 6.55, "G": 12.85, "VB": 13.75}
    for net, px, py, _ in mos_terminals(directory, seed, ("A", "G", "B", "VB")):
        x, y = px + dx, py + dy

        def line(layer, x1, y1, x2, y2, width=0.42):
            wire(layout, top, layer, x1, y1, x2, y2, width)

        line(35, x, y, x, y, 0.26)
        line(36, x, y, x, tracks[net])
        line(38, x, tracks[net], x, tracks[net], 0.26)
        line(42, x, tracks[net], x, tracks[net])
        top.shapes(layout.layer(42, 10)).insert(db.DText(net, x, tracks[net]))
    write_gds(layout, directory / (name + ".gds"))
    (directory / "reference.spice").write_bytes(
        (source_dir / "reference.spice").read_bytes()
    )


def draw(name, source_dir, directory):
    source = db.Layout()
    source.read(str(source_dir / (name + ".gds")))
    original = source.top_cell()
    contacts = transistor_contacts(source, original)
    layout = db.Layout()
    layout.dbu = source.dbu
    top = layout.create_cell(name)
    devices = sorted(original.each_inst(), key=lambda inst: inst.trans.disp.x)
    # Each column is bottom-up. Stack the two low-voltage input devices and
    # the two short conventional pull-ups beside the tall pull-down devices.
    if name == "ls_hv06":
        columns = ((0, 1), (2,), (3,), (4, 5))
    elif name == "ls_hv10":
        columns = ((0, 1), (2,), (3,), (4,), (5,))
    else:
        columns = ((0,),)
    x = 0.0
    tiers = [[], []]
    leaves = {}
    for column in columns:
        y = 0.0
        width = 0.0
        for tier, index in enumerate(column):
            old = devices[index]
            kind = old.cell.name
            if kind not in leaves:
                leaves[kind] = layout.create_cell(kind)
                leaves[kind].copy_tree(old.cell)
            device = leaves[kind]
            box = device.dbbox()
            dx, dy = round(x - box.left, 3), round(y - box.bottom, 3)
            top.insert(db.DCellInstArray(device.cell_index(), db.DTrans(dx, dy)))
            offset = old.dtrans.disp
            for pt, lift, net in contacts.values():
                if old.bbox().contains(pt):
                    px = round(dx + source.dbu * pt.x - offset.x, 3)
                    py = round(dy + source.dbu * pt.y - offset.y, 3)
                    lane = round(dx + source.dbu * lift - offset.x, 3)
                    tiers[tier].append((px, py, lane, net))
            width = max(width, box.width())
            y += box.height() + 0.65
        x += width + (2.05 if name == "ls_hv10" and column == (0, 1) else 0.65)

    def line(layer, x1, y1, x2, y2, width=0.42):
        wire(layout, top, layer, x1, y1, x2, y2, width)

    def lift(x, y):
        line(38, x, y, x, y, 0.26)
        line(42, x, y, x, y)
        line(36, x, y, x, y)

    xend = round(x - 0.9, 3)
    bounds = top.dbbox()
    buses = defaultdict(list)
    # A gate escape may not run between two contacted diffusion pads.
    # Pack M3 buses over the devices, assigning a second bus to a net when
    # its upper and lower terminals have mutually obstructed M2 escapes.
    terms = [term for tier in tiers for term in tier]
    slots = [
        0.65,
        1.45,
        2.25,
        3.05,
        3.85,
        4.65,
        7.55,
        8.35,
        9.15,
        9.95,
        10.75,
        11.55,
        14.55,
    ]
    if name == "pg_n10":
        slots = [0.65, 1.48, 2.31, 3.14]

    def rect(x, y, ex, ey):
        return db.DBox(
            min(x, ex) - 0.21, min(y, ey) - 0.21, max(x, ex) + 0.21, max(y, ey) + 0.21
        )

    nubs = [(net, rect(px, py, lane, py)) for px, py, lane, net in terms]
    choices = []
    for px, py, lane, net in terms:
        options = []
        for y in slots:
            box = rect(lane, py, lane, y).enlarged(0.2799)
            if not any(other != net and box.overlaps(nub) for other, nub in nubs):
                options.append(y)
        choices.append(options)
    order = sorted(range(len(terms)), key=lambda i: len(choices[i]))
    assigned = {}
    columns = []
    slots_used = {}

    def assign(k):
        if k == len(order):
            return True
        i = order[k]
        px, py, lane, net = terms[i]
        allowed = [y for y in choices[i] if slots_used.get(y, net) == net]
        for y in sorted(allowed, key=lambda y: (y not in slots_used, abs(y - py))):
            box = rect(lane, py, lane, y)
            expanded = box.enlarged(0.2799)
            if any(other != net and expanded.overlaps(b) for other, b in columns):
                continue
            used = y in slots_used
            slots_used[y] = net
            columns.append((net, box))
            assigned[i] = y
            if assign(k + 1):
                return True
            if not used:
                del slots_used[y]
            columns.pop()
        return False

    if not assign(0):
        raise ValueError(f"Cannot escape {name} onto M3: {choices}")
    for i, (px, py, lane, net) in enumerate(terms):
        y = assigned[i]
        line(35, px, py, px, py, 0.26)
        line(36, px, py, lane, py)
        line(36, lane, py, lane, y)
        lift(lane, y)
        line(42, lane, y, xend, y)
    for y, net in slots_used.items():
        buses[net].append(y)
    # Stitch nets served by both rows vertically on M2. Select only corridors
    # clear of the terminal escapes already drawn on that layer.
    metal = db.Region(top.shapes(layout.layer(36, 0))).merged()
    for net, ys in buses.items():
        ys.sort()
        if len(ys) > 1:
            for k in range(round((bounds.width() + 8) / 0.05)):
                sx = round(0.35 + k * 0.05, 3)
                envelope = db.DBox(sx - 0.50, ys[0] - 0.50, sx + 0.50, ys[-1] + 0.50)
                if metal.interacting(
                    db.Region(envelope.to_itype(layout.dbu))
                ).is_empty():
                    break
            else:
                raise ValueError(f"No M2 stitch for {name}.{net}")
            for y in ys:
                lift(sx, y)
                line(42, sx, y, xend, y)
            line(36, sx, ys[0], sx, ys[-1])
            metal += db.Region(
                db.DBox(sx - 0.21, ys[0] - 0.21, sx + 0.21, ys[-1] + 0.21).to_itype(
                    layout.dbu
                )
            )
        if net != "INB":
            top.shapes(layout.layer(42, 10)).insert(db.DText(net, xend, ys[0]))
    directory.mkdir(exist_ok=True)
    write_gds(layout, directory / (name + ".gds"))
    (directory / "reference.spice").write_bytes(
        (source_dir / "reference.spice").read_bytes()
    )
