# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Generate the breakdown-detect front end from the committed schematic netlist.

layout/bd_detect/bd_detect.gds is design/netlists/bd_detect.spice as drawn
(issue #817): real PDK devices, placed in rows and routed by the channel router
of layout/compact_macro_periphery (Metal2 risers, one Metal3 track per net and
row, Metal4 trunks west of the rows).

    uv run --no-project --script layout/bd_detect/generate.py            write the stream and records
    uv run --no-project --script layout/bd_detect/generate.py --check    regenerate to a scratch
                                                                         directory and compare;
                                                                         write nothing

Every drawn size equals the committed schematic default. Three things are drawn
differently from one card, and reference.spice states each:

- a long poly resistor is a serpentine of equal straight segments in series;
- the 20 um 10 V switches are the stock PCell's two 10 um fingers;
- the 4 um 10 V input devices are one finger of the stock PCell at w = 4 um.
  The PCell always draws two fingers of at least 4 um each, so the other finger
  is an off dummy: gate to VSS, source strapped to the shared drain.

No shape inside a PCell instance is edited; the straps and vias are drawn over
it (spec/pdk-pcell-drc-exception-decision.md).

The MIM capacitors are between Metal4 and Metal5, the only MIM of the GF180MCU-D
stack, although the netlist names the Metal2/Metal3 model (README).
"""
import argparse
import importlib.util
import json
import math
import re
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
KLT = Path(sys.executable).with_name("klt")
sys.path.insert(0, str(HERE.parent))
from gds_helpers import check_stream, write_gds  # noqa: E402
from native_deck import digest, run_klt_seed  # noqa: E402

# The router, the MOS and MIM cells and the via helpers are the periphery generator's.
_spec = importlib.util.spec_from_file_location(
    "periphery_generate", HERE.parent / "compact_macro_periphery" / "generate.py")
router = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(router)

TOP = "bd_detect"
NETLIST = ROOT / "design" / "netlists" / "bd_detect.spice"
INTERFACE = ("PROG_EN", "RB_TOP", "BL", "VDD", "VSS", "BD_DET")

# Series segments per resistor: even counts, so both ends of each are on the left.
SEGMENTS = {"RTP1": 8, "RTP2": 8, "RBP": 4, "RTN1": 8, "RTN2": 8, "RBN": 4,
            "RBL": 4, "RHL": 6, "RBIAS": 4}
# The two serpentine stacks, bottom to top: (instance, node entered, node left).
STACKS = {
    "res_p": (("RTP1", "RB_TOP", "mp"), ("RTP2", "mp", "sdp"), ("RBP", "sdp", "swp"),
              ("RBIAS", "vb", "vbias"), ("RBL", "blkc", "PROG_EN")),
    "res_n": (("RTN1", "BL", "mn"), ("RTN2", "mn", "sdn"), ("RBN", "sdn", "swn"),
              ("RHL", "VSS", "hld")),
}
PIN_PITCH = 0.66       # um, the closest two pins of a row stand in x
SEGMENT_PITCH = 1.45    # um, segment to segment (poly space 0.45 um)
ROW_LIMIT = 205.0       # um, the widest device row
ANALOG_HEIGHT = 42.0    # um, a column of the block beside the serpentine stacks
LOGIC_HEIGHT = 10.0     # um, a column of the other MOS
PCELL = "gf180mcu_klayoutapi/nfet_10v0_asym"
PCELL_FINGER = {20.0: 10.0, 4.0: 4.0}    # netlist W -> finger width of the two-finger PCell
DUMMIED = {4.0}    # netlist W drawn as one finger of the PCell, the other tied off


def round_up(value):
    """``value`` rounded up to the 5 nm grid."""
    return round(math.ceil(value / 0.005 - 1e-6) * 0.005, 3)


def cards():
    """[(instance, nodes, model, {parameter: value in um})] of the subcircuit, in netlist order."""
    text = NETLIST.read_text().replace("\n+", " ")
    lines = [re.sub(r"'[^']*'", lambda q: q[0].replace(" ", ""), line).split() for line in text.splitlines()]
    head = next(words for words in lines if words[:2] == [".subckt", TOP])
    if tuple(t for t in head[2:] if "=" not in t) != INTERFACE:
        raise ValueError("The netlist's port list differs from the block's")
    defaults = dict(t.split("=") for t in head[2:] if "=" in t)
    out = []
    for words in lines:
        if not words or not words[0].startswith("X"):
            continue
        plain = [w for w in words[1:] if "=" not in w]
        sizes = {}
        for key, value in (w.split("=", 1) for w in words[1:] if "=" in w):
            if key in ("L", "W", "nf", "m", "r_length", "r_width", "c_length", "c_width"):
                value = defaults.get(value, value)
                sizes[key] = float(value.rstrip("u"))
        if sizes.get("m", 1) != 1 or sizes.get("nf", 1) != 1:
            raise ValueError(f"{words[0]}: only nf=1 m=1 cards are drawn")
        out.append((words[0][1:], plain[:-1], plain[-1], sizes))
    return out


def split_length(length, count):
    """``count`` segment lengths on the 5 nm grid that sum to ``length``."""
    units = round(length / 0.005)
    if abs(units * 0.005 - length) > 1e-9:
        raise ValueError(f"{length} is off the 5 nm grid")
    base, extra = divmod(units, count)
    return [round((base + (i < extra)) * 0.005, 3) for i in range(count)]


def segments(inst, start, end, length):
    """[(card name, node a, node b, length)] of one resistor's serpentine."""
    parts = split_length(length, SEGMENTS[inst])
    nodes = [start] + [f"{inst}_{i}" for i in range(1, len(parts))] + [end]
    return [(f"{inst}_{i}", nodes[i], nodes[i + 1], part) for i, part in enumerate(parts)]


def resistor_stack(draw, name, chain, lengths, outside):
    """A serpentine stack of 2k 6 V poly segments, P+ heads, with one substrate tap column.

    ``outside`` is the set of nodes that need a pin. Terminals leave westward, the
    highest one nearest the heads, so no Metal2 riser meets another's stub.
    """
    cell = draw.layout.create_cell(name)
    parts = []
    for inst, start, end in chain:
        parts += segments(inst, start, end, lengths[inst])
    longest = max(p[3] for p in parts)
    heads = []              # (net, x of the contact, y)
    for i, (_, a, b, length) in enumerate(parts):
        y = i * SEGMENT_PITCH
        left, right = (a, b) if i % 2 == 0 else (b, a)
        draw.box(cell, router.POLY, -0.64, y, length + 0.64, y + 1.0)
        draw.box(cell, router.RES_MK, 0.0, y, length, y + 1.0)
        for x, edge, far in ((-0.46, -0.63, -0.29), (length + 0.46, length + 0.29, length + 0.63)):
            for cy in (0.25, 0.75):
                draw.square(cell, router.CONTACT, x, y + cy, 0.22)
            draw.box(cell, router.M1, edge, y, far, y + 1.0)
        for net, x in ((left, -0.46), (right, length + 0.46)):
            heads.append((net, x, round(y + 0.5, 3)))
    top = (len(parts) - 1) * SEGMENT_PITCH + 1.0
    # series straps: segment i to i + 1, on the east for even i, on the west for odd i
    for i in range(len(parts) - 1):
        if parts[i][2] != parts[i + 1][1]:
            continue
        xs = [length + 0.46 if i % 2 == 0 else -0.46 for length in (parts[i][3], parts[i + 1][3])]
        draw.box(cell, router.M1, min(xs) - 0.17, i * SEGMENT_PITCH + 0.5,
                 max(xs) + 0.17, (i + 1) * SEGMENT_PITCH + 0.5)
    # Salicide block and head implants follow each segment's own length. The western heads share
    # one implant column. An eastern implant stays 0.33 um off the next segment's poly (SB.15b) and
    # is bridged to its neighbour's, past both ends of the salicide block, where lengths agree.
    draw.box(cell, router.PPLUS, -0.82, -0.12, 0.0, top + 0.12)
    for i, (_, _, _, length) in enumerate(parts):
        y = i * SEGMENT_PITCH
        draw.box(cell, router.SAB, -0.1, y - 0.28, length + 0.1, y + 1.28)
        draw.box(cell, router.PPLUS, length, y - 0.12, length + 0.82, y + 1.12)
        if i + 1 < len(parts) and abs(parts[i + 1][3] - length) <= 0.1:
            draw.box(cell, router.PPLUS, max(length, parts[i + 1][3]), y + 1.12,
                     min(length, parts[i + 1][3]) + 0.82, y + SEGMENT_PITCH - 0.12)
    marker = (-1.04, -0.4, longest + 1.04, top + 0.4)
    draw.box(cell, router.RESISTOR, *marker)
    draw.box(cell, router.DUALGATE, marker[0] - 0.4, marker[1] - 0.4, marker[2] + 0.4, marker[3] + 0.4)
    # terminals: the west head of each outside node, one per head row
    west = {}
    for net, x, y in heads:
        if x < 0 and net in outside:
            strapped = west.get(net)
            if strapped is None or y - strapped[-1] > SEGMENT_PITCH + 0.01:
                west.setdefault(net, []).append(y)
    terminals = sorted(((y, net) for net, ys in west.items() for y in ys), reverse=True)
    found = {net for _, net in terminals}
    wanted = {node for _, a, b in chain for node in (a, b) if node in outside}
    if found != wanted:
        raise ValueError(f"{name}: terminals {sorted(wanted - found)} are not on the west side")
    pins = []
    for k, (y, net) in enumerate(terminals):
        lane = round(-2.2 - router.PITCH * k, 3)
        draw.via(cell, router.M1, router.V1, router.M2, -0.46, y)
        draw.box(cell, router.M2, lane, y - router.WIRE / 2, -0.46, y + router.WIRE / 2)
        draw.square(cell, router.M2, lane, y, router.PAD)
        pins.append((net, lane, y))
    # substrate tap column, outside the resistor marker and the Dualgate
    tap = round(-2.2 - router.PITCH * len(terminals) - 0.6, 3)
    draw.box(cell, router.COMP, tap - 0.19, 0.0, tap + 0.19, top)
    draw.box(cell, router.PPLUS, tap - 0.35, -0.16, tap + 0.35, top + 0.16)
    draw.box(cell, router.M1, tap - 0.19, 0.0, tap + 0.19, top)
    for y in router.rows_of(0.19, top - 0.19, 0.5):
        draw.square(cell, router.CONTACT, tap, y, 0.22)
    draw.via(cell, router.M1, router.V1, router.M2, tap, round(top - 0.25, 3))
    pins.append(("VSS", tap, round(top - 0.25, 3)))
    box = [tap - 0.35, -0.8, longest + 1.44, top + 0.8]
    return router.Item(cell, box, pins, 1.2)


def mos(draw, model, length, width):
    """A single-finger MOS, body tap column west of the source. Pins D, G, S, B.

    The periphery's cell with the contacts set back far enough from a short gate
    that the source, gate and drain risers keep the Metal2 space. A 6 V device
    gets its own Dualgate; a 3.3 V device none.
    """
    flavor, oxide = model.split("_")
    if flavor not in ("nfet", "pfet") or oxide not in ("03v3", "06v0"):
        raise ValueError(f"No layout for {model}")
    cell = draw.layout.create_cell(f"{model}_l{length:g}_w{width:g}".replace(".", "p"))
    setback = max(0.45, round_up(PIN_PITCH - length / 2))
    source = 1.18
    gate0 = source + setback
    gate1 = gate0 + length
    drain = round(gate1 + setback, 3)
    gate = round((gate0 + gate1) / 2, 3)
    end = drain + 0.22
    height = max(width, 0.6)
    implant, tap_implant = (router.NPLUS, router.PPLUS) if flavor == "nfet" else (router.PPLUS, router.NPLUS)
    draw.box(cell, router.COMP, 0.0, 0.0, 0.38, height)
    draw.box(cell, tap_implant, -0.16, -0.16, 0.54, height + 0.16)
    draw.box(cell, router.M1, 0.0, 0.0, 0.38, height)
    for y in router.rows_of(0.19, height - 0.19, 0.5):
        draw.square(cell, router.CONTACT, 0.19, y, 0.22)
    draw.box(cell, router.COMP, source - 0.22, 0.0, end, width)
    draw.box(cell, implant, source - 0.45, -0.23, end + 0.23, width + 0.23)
    for x in (source, drain):
        draw.box(cell, router.M1, x - 0.19, 0.0, x + 0.19, width)
        for y in router.rows_of(0.25, width - 0.25, 0.5):
            draw.square(cell, router.CONTACT, x, y, 0.22)
    pad = max(length, 0.4) / 2
    draw.box(cell, router.POLY, gate0, -0.35, gate1, width + 0.5)
    draw.box(cell, router.POLY, gate - pad, width + 0.45, gate + pad, width + 0.85)
    draw.square(cell, router.CONTACT, gate, width + 0.65, 0.22)
    draw.square(cell, router.M1, gate, width + 0.65, router.PAD)
    box = [-0.16, -0.35, round(end + 0.23, 3), width + 0.85]
    if flavor == "pfet":
        well = (-0.45, -0.7, round(end + 0.7, 3), max(height, width) + 0.7)
        draw.box(cell, router.NWELL, *well)
        box = [well[0], well[1], well[2], width + 0.85]
    top = max(width - 0.25, 0.25)
    pins = [("D", drain, top), ("G", gate, width + 0.65), ("S", source, top), ("B", 0.19, max(height - 0.25, 0.25))]
    for _, x, y in pins:
        draw.via(cell, router.M1, router.V1, router.M2, x, y)
    gap = 1.8 if flavor == "pfet" else 1.0
    if oxide == "06v0":
        box = [box[0] - 0.5, box[1] - 0.5, box[2] + 0.5, box[3] + 0.5]
        draw.box(cell, router.DUALGATE, *box)
        gap = 1.0
    return router.Item(cell, [round(v, 3) for v in box], pins, gap)


def ldmos(draw, work, width):
    """The stock nfet_10v0_asym PCell, unmodified, terminals on Metal2. Pins D, G, S, B.

    Two fingers of ``finger`` um about a shared drain. They are in parallel,
    except for a width in DUMMIED: there the eastern finger is the device and
    the western one is off, its gate on the tap ring (VSS) and its source on
    the drain, both strapped in Metal3. (KLT 0.9.2 leaves a terminal of an
    eastern finger unconnected when its source and drain are one net, so the
    western finger is the one tied off.)
    """
    finger = PCELL_FINGER[width]
    name = f"nfet_10v0_asym_w{finger:g}".replace(".", "p")
    source = db.Layout()
    source.read(str(work / f"{name}.gds"))
    source.top_cell().flatten(-1, True)
    leaf = draw.layout.create_cell(f"{name}_2f")
    leaf.copy_tree(source.top_cell())
    gate_y = finger / 2 + 0.91
    cell = draw.layout.create_cell(f"n10_{width:g}")
    cell.insert(db.CellInstArray(leaf.cell_index(), db.Trans()))
    low = -finger / 2 + 0.3
    drain_y = finger / 2 - 0.3
    sources, gates = (-1.79, 1.79), (-0.94, 0.94)
    for x in sources:
        draw.via(cell, router.M1, router.V1, router.M2, x, low)
    for x in gates:
        draw.via(cell, router.M1, router.V1, router.M2, x, gate_y)
    draw.via(cell, router.M1, router.V1, router.M2, 0.0, drain_y)
    draw.via(cell, router.M1, router.V1, router.M2, 2.55, 0.0)

    def bar(x0, x1, y):
        for x in (x0, x1):
            draw.via(cell, router.M2, router.V2, router.M3, x, y)
        draw.box(cell, router.M3, x0, y - router.WIRE / 2, x1, y + router.WIRE / 2)

    if width in DUMMIED:
        draw.via(cell, router.M1, router.V1, router.M2, 0.0, low)
        draw.via(cell, router.M1, router.V1, router.M2, -2.55, gate_y)
        bar(sources[0], 0.0, low)          # dummy source to the drain
        bar(-2.55, gates[0], gate_y)       # dummy gate to the tap ring
        source_x, gate, taken = sources[1], gates[1], (gates[0], sources[0])
    else:      # the two sources and the two gate pads each share a Metal3 bar
        bar(*sources, low)
        bar(*gates, gate_y)
        source_x, gate, taken = sources[0], gates[1], (gates[0], sources[1])
    pins = [("D", 0.0, drain_y), ("G", gate, gate_y), ("S", source_x, low), ("B", 2.55, 0.0)]
    half = finger / 2 + 1.86
    item = router.Item(cell, [-3.24, -half - 0.5, 3.24, half + 0.5], pins, 1.0)
    item.taken = taken
    return item


def items_of(draw, work, netlist):
    """The placeable items in placement order: the serpentine stacks, the 10 V devices, the rest."""
    by_name = {card[0]: card for card in netlist}
    lengths = {inst: by_name[inst][3]["r_length"] for inst in SEGMENTS}
    for chain in STACKS.values():
        for inst, start, end in chain:
            _, nodes, model, sizes = by_name[inst]
            if model != "ppolyf_u_2k_6p0" or set(nodes[:2]) != {start, end} or nodes[2] != "VSS" \
                    or sizes["r_width"] != 1.0:
                raise ValueError(f"{inst}: the stack table disagrees with the netlist")
    if {c[0] for c in netlist if c[2].startswith("ppolyf")} != set(SEGMENTS):
        raise ValueError("A resistor is missing from the stack table")
    outside = set(INTERFACE) | {n for _, nodes, model, _ in netlist if not model.startswith("ppolyf")
                                for n in nodes}
    outside |= {node for chain in STACKS.values() for i, (_, a, b) in enumerate(chain)
                for node in (a, b) if (i == 0 and node == a) or (i == len(chain) - 1 and node == b)}
    stacks = [resistor_stack(draw, name, chain, lengths, outside) for name, chain in STACKS.items()]
    ld, caps, logic = [], [], []
    leaves = {}
    for inst, nodes, model, sizes in netlist:
        if model.startswith("ppolyf"):
            continue
        if model == "nfet_10v0_asym":
            if sizes["L"] != 0.6 or nodes[3] != "VSS":
                raise ValueError(f"{inst}: unsupported 10 V device")
            key = ("ld", sizes["W"])
            if key not in leaves:
                leaves[key] = ldmos(draw, work, sizes["W"])
            ld.append(leaves[key].renamed(dict(zip("DGSB", nodes))))
        elif model.startswith("cap_mim_2f0"):
            key = ("mim", sizes["c_width"], sizes["c_length"])
            if key not in leaves:
                leaves[key] = router.mim(draw, *key[1:])
                leaves[key].high = False      # no MIM lift here: it may share a column
            caps.append(leaves[key].renamed(dict(zip("PN", nodes))))
        else:
            key = (model, sizes["L"], sizes["W"])
            if key not in leaves:
                leaves[key] = mos(draw, *key)
            logic.append(leaves[key].renamed(dict(zip("DGSB", nodes))))
    # Beside the stacks, a block of the 10 V devices and capacitors; above, the MOS in short columns.
    return stacks + [column_block(draw, "analog", ld + caps, ANALOG_HEIGHT),
                     column_block(draw, "logic", logic, LOGIC_HEIGHT)]


def column_block(draw, name, items, limit):
    """``items`` stacked in columns at most ``limit`` um high, no two pins at one x, as one item."""
    cell = draw.layout.create_cell(name)
    placed, _ = router.stack(items, limit)
    pins, taken, corners = [], [], []
    for item, dx, dy in placed:
        cell.insert(db.CellInstArray(item.cell.cell_index(), db.Trans(round(dx * 1000), round(dy * 1000))))
        pins += [(net, round(px + dx, 3), round(py + dy, 3)) for net, px, py in item.pins]
        taken += [round(x + dx, 3) for x in item.taken]
        corners.append((item.box[0] + dx, item.box[1] + dy, item.box[2] + dx, item.box[3] + dy))
    box = [min(c[0] for c in corners), min(c[1] for c in corners),
           max(c[2] for c in corners), max(c[3] for c in corners)]
    block = router.Item(cell, [round(v, 3) for v in box], pins, 1.8)
    block.taken = tuple(taken)
    return block


def reference(netlist):
    """The LVS reference: one flat subcircuit, the netlist's cards as drawn."""
    stack_of = {inst: (start, end) for chain in STACKS.values() for inst, start, end in chain}
    lines = [f".subckt {TOP} " + " ".join(INTERFACE)]
    for inst, nodes, model, p in netlist:
        if model.startswith("ppolyf"):
            for name, a, b, length in segments(inst, *stack_of[inst], p["r_length"]):
                lines.append(f"X{name} {a} {b} {nodes[2]} {model} r_width={p['r_width']:g}u "
                             f"r_length={length:g}u m=1")
        elif model.startswith("cap_mim"):
            lines.append(f"X{inst} {' '.join(nodes)} {model} c_width={p['c_width']:g}u "
                         f"c_length={p['c_length']:g}u m=1")
        else:
            fingers = 2 if model == "nfet_10v0_asym" and p["W"] not in DUMMIED else 1
            lines.append(f"X{inst} {' '.join(nodes)} {model} L={p['L']:g}u W={p['W']:g}u nf={fingers} m=1")
            if model == "nfet_10v0_asym" and p["W"] in DUMMIED:    # the tied-off finger
                drain, _, _, body = nodes
                lines.append(f"X{inst}_dum {drain} {body} {drain} {body} {model} "
                             f"L={p['L']:g}u W={p['W']:g}u nf=1 m=1")
    lines.append(".ends")
    return "\n".join(lines) + "\n"


def build(destination, work):
    netlist = cards()
    layout = db.Layout()
    layout.dbu = 0.001
    draw = router.Draw(layout)
    items = items_of(draw, work, netlist)
    block = router.route(draw, TOP, items, list(INTERFACE), ROW_LIMIT)
    top = block.cell
    height = block.box[3]
    pins = {}
    for net, x, _ in block.pins:
        pins[net] = [x, round(height - 0.2, 3)]
        draw.label(top, router.M2, net, *pins[net])

    # Probe points: every leaf terminal at its place in the block, and every pin.
    probes = {}
    placed = [(inst.cell.cell_index(), inst.dtrans.disp) for inst in top.each_inst()]
    by_cell = {}
    for item in items:
        by_cell.setdefault(item.cell.cell_index(), []).append(item)
    for index, disp in placed:
        item = by_cell[index].pop(0)     # route() places a shared cell in item order
        for net, x, y in item.pins:
            probes.setdefault(net, []).append([round(x + disp.x, 3), round(y + disp.y, 3)])
    for net, point in pins.items():
        probes[net].append(point)

    # The drawn footprint as one shape (PR boundary) in its own cell: layout/geometry-claims.json
    # looks shapes up in placed cells only.
    outline = layout.create_cell(f"{TOP}_outline")
    outline.shapes(layout.layer(0, 0)).insert(top.bbox())
    top.insert(db.CellInstArray(outline.cell_index(), db.Trans()))

    orphans = [c.name for c in layout.top_cells() if c.name != TOP]
    if orphans:
        raise ValueError(f"Unplaced cells: {orphans}")
    path = destination / f"{TOP}.gds"
    write_gds(layout, path, dbu=0.001)
    (destination / "reference.spice").write_text(reference(netlist))

    stream = db.Layout()
    stream.read(str(path))
    box = stream.top_cell().dbbox()
    record = {
        "cell": TOP,
        "bbox_um": [round(v, 3) for v in (box.left, box.bottom, box.right, box.top)],
        "width_um": round(box.width(), 3), "height_um": round(box.height(), 3),
        "area_um2": round(box.width() * box.height(), 3),
        "gds_sha256": digest(path),
        "segments": SEGMENTS,
        "pins": pins,
        "pin_layer": "36/10",
        "probes": probes,
        "inputs": {name: digest(ROOT / name) for name in (
            "design/cells/bd_detect.sch", "design/netlists/bd_detect.spice")},
    }
    (destination / "outline.json").write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return record


def seeds(work):
    for finger in PCELL_FINGER.values():
        name = f"nfet_10v0_asym_w{finger:g}".replace(".", "p")
        run_klt_seed(KLT, work, ["--pdk-pcell", PCELL], {"w": finger, "l": 0.6}, name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path, help="Write the stream and records under DIR")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        seeds(work)
        destination = work / "out" if args.check else (args.output or HERE)
        destination.mkdir(parents=True, exist_ok=True)
        record = build(destination, work)
        if args.check:
            for item in (f"{TOP}.gds", "reference.spice", "outline.json"):
                path = HERE / item
                if path.suffix == ".gds":
                    check_stream(path, destination / item)
                elif path.read_bytes() != (destination / item).read_bytes():
                    raise SystemExit(f"Regeneration differs for {item}")
            print(f"ok: {TOP} regenerates byte for byte")
        else:
            print(f"{record['width_um']} x {record['height_um']} um = {record['area_um2']} um2")


if __name__ == "__main__":
    main()
