# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Draw the compact-macro periphery from the committed #932 netlists (issue #933).

    layout/compact_macro_periphery/generate.py --output DIR [--top SUBCKT]
    layout/compact_macro_periphery/generate.py --check

DIR receives ``<SUBCKT>.gds.gz`` (default ``compact_periphery``), ``reference.cdl``
(the LVS reference, translated from the same netlists) and ``blocks.json``
(the size of every block cell). ``--check`` regenerates the whole periphery and
compares it with the committed files.

The layout is placed and routed by rule, so it is regenerated whenever the
netlists change:

- every MOS, resistor and MIM card becomes drawn geometry at its schematic size;
  the diode cards model well junctions and are not drawn (README);
- the netlisted blocks (``BLOCKS``) are cells; the ``cm_*`` gates are flattened
  into them;
- a cell is rows of items with a routing channel above each row. A pin leaves
  its item upward on Metal2 to a Metal3 track; nets that span rows, and ports,
  take a column of their own in a strip west of the rows (Metal4 between
  tracks, Metal2 to the cell edge). Each layer runs in one direction, tracks are
  assigned by the left-edge rule and no two pins share an x, so the router
  cannot short two nets.
"""
from __future__ import annotations

import argparse
import gzip
import json
import math
import re
import sys
import tempfile
from collections import Counter
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NETLISTS = ROOT / "design" / "netlists"
TOP = "compact_periphery"
PCELLS = HERE / "nfet_10v0_asym.gds"      # the stock PCell at w = 4 um and w = 12 um, l = 0.6 um
PCELL_W = {8.0: "nfet_10v0_asym_w4", 24.0: "nfet_10v0_asym_w12"}   # total W (two fingers) -> cell
BLOCKS = ("compact_periphery", "compact_word_driver", "compact_bl_driver", "compact_predecoder",
          "compact_decode", "compact_control", "compact_sense", "compact_sense_slice",
          "compact_sense_reference", "compact_cas")

COMP, DNWELL, NWELL, LVPWELL = (22, 0), (12, 0), (21, 0), (204, 0)
POLY, NPLUS, PPLUS, SAB = (30, 0), (32, 0), (31, 0), (49, 0)
CONTACT, M1, V1, M2, V2, M3, V3, M4, V4, M5 = (
    (33, 0), (34, 0), (35, 0), (36, 0), (38, 0), (42, 0), (40, 0), (46, 0), (41, 0), (81, 0))
DUALGATE, RESISTOR, RES_MK, FUSETOP, CAP_MK, MIM_L_MK = (55, 0), (62, 0), (110, 5), (75, 0), (117, 5), (117, 10)
LDMOS_XTOR = (226, 0)

PITCH = 0.7            # um, Metal3 track and Metal2/Metal4 column pitch
WIRE = 0.3             # um, route width
PAD, CUT = 0.38, 0.26  # um, via pad and cut
PREDECODER_HEIGHT = 90.0   # um, so a row of predecoders costs no more than a row of word drivers
ROW_MARGIN = 1.0       # um between a row and the first track, and the last track and the next row
MAX_STACK = 12         # resistor bars in one stack
NEEDS_LOW_EDGE = re.compile(r"^(WL|PL)_\d+_\d+$|^BL_\d+$|^VB$")   # top-level array-side ports: south edge
VPP_PORT = "VPP"
ANTENNA_RUN = 160.0    # um, the longest unbroken Metal3 track (ANT.16: 400 x a 6 V gate's area)
JUMP = 1.4             # um, one Metal4 bridge
VPP_SPACING = 10.0     # um, the VPP column to the nearest 3.3 V-domain port column (README, OI-1)


# The well-junction exception: the only diode cards that may go undrawn and unreferenced (README,
# "Diode cards"). Cell, instance, nodes, model and parameters must all be exactly these.
WELL_DIODES = {
    ("compact_word_driver", "Dpwell", ("VSS", "VPP"), "diode_nw2ps_06v0",
     ("area='5.57u*13.44u'", "m=1", "pj='2*5.57u+2*13.44u'")),
    ("compact_word_driver", "Dmwell", ("VSS", "MID"), "diode_nw2ps_06v0",
     ("area='4.46u*33.56u'", "m=1", "pj='2*4.46u+2*33.56u'")),
    ("compact_word_driver", "Dwell", ("VSS", "PL"), "diode_dw2ps",
     ("area='5.16u*194.9u'", "m=1", "pj='2*5.16u+2*194.9u'")),
}
# Instance parameters the translation accounts for, by model prefix. The junction area and stress
# terms follow from the drawn size; anything else would be silently lost, so it is refused.
MOS_PARAMS = {"L", "W", "nf", "m", "ad", "as", "pd", "ps", "nrd", "nrs", "sa", "sb", "sd"}
DEVICE_PARAMS = {"nfet_": MOS_PARAMS, "pfet_": MOS_PARAMS,
                 "ppolyf": {"r_width", "r_length", "m"}, "cap_mim": {"c_width", "c_length", "m"}}


# --- netlist ------------------------------------------------------------------------------------
def read_netlists():
    """{name: (ports, cards)} of every subcircuit under design/netlists that the periphery reaches."""
    found = {}

    def load(name):
        if name in found:
            return
        text = (NETLISTS / f"{name}.spice").read_text().replace("\n+", " ")
        cards, ports = [], None
        for line in text.splitlines():
            words = re.sub(r"'[^']*'", lambda quoted: quoted[0].replace(" ", ""), line).split()
            if not words or words[0].startswith("*"):
                continue
            if words[0] == ".subckt":
                if words[1] != name:
                    raise ValueError(f"{name}.spice defines {words[1]}")
                ports = words[2:]
            elif words[0][0] in "XD":
                plain = [w for w in words[1:] if "=" not in w]
                params = dict(w.split("=", 1) for w in words[1:] if "=" in w)
                cards.append((words[0], plain[:-1], plain[-1], params))
            elif words[0] != ".ends":
                raise ValueError(f"{name}: unrecognized card {line[:60]}")
        repeated = [inst for inst, n in Counter(card[0] for card in cards).items() if n > 1]
        if repeated:
            raise ValueError(f"{name}: repeated instance names {repeated[:8]}")
        found[name] = (ports, cards)
        for _, nodes, model, _ in cards:
            if (NETLISTS / f"{model}.spice").is_file():
                if model != name:
                    load(model)

    load(TOP)
    return found


def um(value):
    return float(value.rstrip("u"))


def check_card(netlists, name, inst, nodes, model, params):
    """Refuse a card whose meaning the layout and the reference would not both carry."""
    if inst.startswith("D"):
        card = (name, inst, tuple(nodes), model, tuple(sorted(f"{k}={v}" for k, v in params.items())))
        if card not in WELL_DIODES:
            raise ValueError(f"{name}/{inst}: not a documented well-junction diode card")
        return
    if model in netlists:
        allowed = {"m"}
    else:
        allowed = next((keys for prefix, keys in DEVICE_PARAMS.items() if model.startswith(prefix)), None)
        if allowed is None:
            raise ValueError(f"{name}/{inst}: no layout for {model}")
    unknown = sorted(set(params) - allowed)
    if unknown:
        raise ValueError(f"{name}/{inst}: unsupported parameters {unknown}")
    # one drawn finger for a 6 V MOS, the PCell's two for the 10 V device; no multipliers
    required = {"m": "1", "sa": "0", "sb": "0", "sd": "0", "nf": "2" if model == "nfet_10v0_asym" else "1"}
    for key, value in required.items():
        if params.get(key, value) != value:
            raise ValueError(f"{name}/{inst}: unsupported {key}={params[key]} (only {key}={value})")


def flatten(netlists, name):
    """The cards of a block with every non-block subcircuit expanded: (instance, nets, model, params)."""
    ports, cards = netlists[name]
    out = []
    for inst, nodes, model, params in cards:
        check_card(netlists, name, inst, nodes, model, params)
        if inst.startswith("D"):
            continue
        if model in netlists and model not in BLOCKS:
            sub_ports = netlists[model][0]
            if len(sub_ports) != len(nodes):
                raise ValueError(f"{name}/{inst}: port count of {model}")
            wiring = dict(zip(sub_ports, nodes))
            for child, child_nodes, child_model, child_params in flatten(netlists, model):
                out.append((f"{inst}.{child}", [wiring.get(n, f"{inst}.{n}") for n in child_nodes],
                            child_model, child_params))
        else:
            if model in netlists and len(netlists[model][0]) != len(nodes):
                raise ValueError(f"{name}/{inst}: port count of {model}")
            out.append((inst, nodes, model, params))
    return out


def reference(netlists, top=TOP):
    """The LVS reference: the same hierarchy, gates flattened, in native CDL."""
    order, seen = [], set()

    def visit(name):
        if name in seen:
            return
        seen.add(name)
        for _, _, model, _ in flatten(netlists, name):
            if model in netlists:
                visit(model)
        order.append(name)

    visit(top)
    lines = []
    for name in order:
        lines.append(f".SUBCKT {name} {' '.join(netlists[name][0])}")
        for inst, nodes, model, p in flatten(netlists, name):
            tag, nets = inst.replace(".", "_"), " ".join(nodes)
            if model in netlists:
                lines.append(f"X{tag} {nets} {model}")
            elif model.startswith(("nfet_", "pfet_")):
                lines.append(f"M{tag} {nets} {model} L={um(p['L']):g}u W={um(p['W']):g}u")
            elif model.startswith("ppolyf"):
                w, length = um(p["r_width"]), um(p["r_length"])
                lines.append(f"R{tag} {nets} {model} W={w:g}u L={length:g}u R={1000 * length / w:g} "
                             f"A={w * length:g}p P={2 * (w + length):g}u")
            elif model == "cap_mim_2f0_m4m5_noshield":
                # the native deck's name for the 2 fF/um2 MIM between Metal4 and Metal5 (README)
                lines.append(f"C{tag} {nets} cap_mim_2f0fF w={um(p['c_width']):g}u l={um(p['c_length']):g}u")
            else:
                raise ValueError(f"no reference card for {model}")
        lines.append(".ENDS")
    return "\n".join(lines) + "\n"


# --- drawing --------------------------------------------------------------------------------------
class Draw:
    def __init__(self, layout):
        self.layout = layout
        self.index = {}

    def layer(self, spec):
        if spec not in self.index:
            self.index[spec] = self.layout.layer(*spec)
        return self.index[spec]

    def box(self, cell, spec, x0, y0, x1, y1):
        cell.shapes(self.layer(spec)).insert(
            db.Box(round(x0 * 1000), round(y0 * 1000), round(x1 * 1000), round(y1 * 1000)))

    def square(self, cell, spec, x, y, size):
        self.box(cell, spec, x - size / 2, y - size / 2, x + size / 2, y + size / 2)

    def via(self, cell, lower, cut, upper, x, y, size=PAD):
        self.square(cell, lower, x, y, size)
        self.square(cell, cut, x, y, CUT)
        self.square(cell, upper, x, y, size)

    def label(self, cell, spec, text, x, y):
        cell.shapes(self.layer((spec[0], 10))).insert(db.Text(text, round(x * 1000), round(y * 1000)))


class Item:
    """A placeable cell: its footprint about its own origin and its pins (net, x, y)."""

    def __init__(self, cell, box, pins, gap):
        self.cell, self.box, self.pins, self.gap = cell, box, pins, gap

    def renamed(self, mapping):
        return Item(self.cell, self.box, [(mapping[n], x, y) for n, x, y in self.pins], self.gap)


def rows_of(a, b, step):
    """Contact centres from a to b inclusive."""
    n = int((b - a) / step + 1e-9)
    return [round(a + i * step, 3) for i in range(n + 1)]


def mos(draw, kind, length, width):
    """A single-finger 6 V MOS with its body tap column west of the source. Pins D, G, S, B."""
    cell = draw.layout.create_cell(f"{kind[0]}_{length:g}_{width:g}".replace(".", "p"))
    source = 1.18
    gate0 = source + 0.45
    gate1 = gate0 + length
    drain = gate1 + 0.45
    gate = round((gate0 + gate1) / 2, 3)
    end = drain + 0.22
    height = max(width, 0.6)
    implant, tap_implant = (NPLUS, PPLUS) if kind == "nfet_06v0" else (PPLUS, NPLUS)
    # body tap
    draw.box(cell, COMP, 0.0, 0.0, 0.38, height)
    draw.box(cell, tap_implant, -0.16, -0.16, 0.54, height + 0.16)
    draw.box(cell, M1, 0.0, 0.0, 0.38, height)
    for y in rows_of(0.19, height - 0.19, 0.5):
        draw.square(cell, CONTACT, 0.19, y, 0.22)
    # channel
    draw.box(cell, COMP, source - 0.22, 0.0, end, width)
    draw.box(cell, implant, source - 0.45, -0.23, end + 0.23, width + 0.23)
    for x in (source, drain):
        draw.box(cell, M1, x - 0.19, 0.0, x + 0.19, width)
        for y in rows_of(0.25, width - 0.25, 0.5):
            draw.square(cell, CONTACT, x, y, 0.22)
    pad = max(length, 0.4) / 2
    draw.box(cell, POLY, gate0, -0.35, gate1, width + 0.5)
    draw.box(cell, POLY, gate - pad, width + 0.45, gate + pad, width + 0.85)
    draw.square(cell, CONTACT, gate, width + 0.65, 0.22)
    draw.square(cell, M1, gate, width + 0.65, PAD)
    box = [-0.16, -0.35, end + 0.23, width + 0.85]
    if kind == "pfet_06v0":
        well = (-0.3, -0.7, end + 0.7, max(height, width) + 0.7)
        draw.box(cell, NWELL, *well)
        box = [well[0], well[1], well[2], width + 0.85]
    top = max(width - 0.25, 0.25)
    pins = [("D", drain, top), ("G", gate, width + 0.65), ("S", source, top), ("B", 0.19, max(height - 0.25, 0.25))]
    for _, x, y in pins:
        draw.via(cell, M1, V1, M2, x, y)
    return Item(cell, box, pins, 1.8 if kind == "pfet_06v0" else 1.0)


def mos10(draw, width):
    """The stock nfet_10v0_asym PCell, two fingers, with its terminals brought to Metal2. Pins D, G, S, B."""
    name = PCELL_W[width]
    finger = width / 2
    cell = draw.layout.create_cell(f"n10_{width:g}")
    source = db.Layout()
    source.read(str(PCELLS))
    leaf = draw.layout.cell(name)
    if leaf is None:
        leaf = draw.layout.create_cell(name)
        leaf.copy_tree(source.cell(name))
    cell.insert(db.CellInstArray(leaf.cell_index(), db.Trans()))
    gate_y = finger / 2 + 0.91
    # the two sources share a Metal2 bar low in the device
    low = -finger / 2 + 0.3
    for x in (-1.79, 1.79):
        draw.via(cell, M1, V1, M2, x, low)
    draw.box(cell, M2, -1.79 - WIRE / 2, low - WIRE / 2, 1.79 + WIRE / 2, low + WIRE / 2)
    # the two gate pads share a Metal3 bar
    for x in (-0.94, 0.94):
        draw.via(cell, M1, V1, M2, x, gate_y)
        draw.via(cell, M2, V2, M3, x, gate_y)
    draw.box(cell, M3, -0.94, gate_y - WIRE / 2, 0.94, gate_y + WIRE / 2)
    drain_y = finger / 2 - 0.3
    draw.via(cell, M1, V1, M2, 0.0, drain_y)
    draw.via(cell, M1, V1, M2, 2.55, 0.0)
    pins = [("D", 0.0, drain_y), ("G", 0.94, gate_y), ("S", -1.79, low), ("B", 2.55, 0.0)]
    half = finger / 2 + 1.86
    return Item(cell, [-3.24, -half - 0.5, 3.24, half + 0.5], pins, 4.0)


def resistors(draw, name, bars, high):
    """Stacked 1k 6 V poly resistors sharing one bulk tap: in an n-well (``high``) or on the substrate.

    ``bars`` is [(length, width)]; pins are A<i>, B<i> and the shared C.
    """
    cell = draw.layout.create_cell(name)
    n = len(bars)
    longest = max(length for length, _ in bars)
    step = 2.1
    pins = []
    for i, (length, width) in enumerate(bars):
        if width != 1.0:
            raise ValueError("only 1 um resistor bodies are drawn")
        y = i * step
        draw.box(cell, POLY, -0.9, y, length + 0.9, y + 1.0)
        draw.box(cell, SAB, -0.1, y - 0.3, length + 0.1, y + 1.3)
        draw.box(cell, RES_MK, 0.0, y, length, y + 1.0)
        for head, column, pin in ((-0.6, -2.2 - PITCH * i, f"A{i}"),
                                  (length + 0.6, longest + 2.2 + PITCH * i, f"B{i}")):
            edge = -1.1 if head < 0 else length
            draw.box(cell, PPLUS, edge, y - 0.2, edge + 1.1, y + 1.2)
            for cy in (0.25, 0.75):
                draw.square(cell, CONTACT, head, y + cy, 0.22)
            draw.box(cell, M1, min(head, column) - 0.19, y + 0.31, max(head, column) + 0.19, y + 0.69)
            draw.box(cell, M1, head - 0.19, y + 0.06, head + 0.19, y + 0.94)
            draw.via(cell, M1, V1, M2, column, y + 0.5)
            pins.append((pin, column, y + 0.5))
    top = (n - 1) * step + 1.0
    draw.box(cell, RESISTOR, -1.3, -0.4, longest + 1.3, top + 0.4)
    tap = -2.2 - PITCH * n - 1.0
    draw.box(cell, COMP, tap - 0.19, 0.0, tap + 0.19, top)
    draw.box(cell, NPLUS if high else PPLUS, tap - 0.35, -0.16, tap + 0.35, top + 0.16)
    draw.box(cell, M1, tap - 0.19, 0.0, tap + 0.19, top)
    for y in rows_of(0.19, top - 0.19, 0.5):
        draw.square(cell, CONTACT, tap, y, 0.22)
    draw.via(cell, M1, V1, M2, tap, top - 0.25)
    pins.append(("C", tap, top - 0.25))
    east = longest + 2.2 + PITCH * (n - 1) + 0.19
    box = [tap - 0.35, -0.4, east, top + 0.4]
    if high:
        box = [tap - 0.8, -0.8, max(east, longest + 1.9), top + 0.8]
        draw.box(cell, NWELL, *box)
    return Item(cell, box, pins, 1.8)


def mim(draw, width, length):
    """A MIM capacitor (option B, Metal4 / Metal5), both plates brought down to Metal2. Pins P (top), N."""
    cell = draw.layout.create_cell(f"mim_{width:g}_{length:g}".replace(".", "p"))
    draw.box(cell, FUSETOP, 0.0, 0.0, width, length)
    draw.box(cell, M4, -0.6, -0.6, width + 0.6, length + 0.6)
    draw.box(cell, CAP_MK, -0.6, -0.6, width + 0.6, length + 0.6)
    draw.box(cell, MIM_L_MK, 0.0, 0.0, width, 0.1)
    y = 1.0 if length >= 2.0 else length / 2
    pins = []
    # top plate: Via4 on the FuseTop, Metal5 east, then down outside the bottom plate
    for i in range(3):
        draw.square(cell, V4, width - 0.6 - i * 0.8, y, CUT)
    east = width + 3.2
    draw.box(cell, M5, width - 2.6, y - 0.4, east + 0.4, y + 0.4)
    # bottom plate: no Via3 may touch it, so leave on Metal5 to a separate Metal4 pad
    draw.box(cell, M4, -1.8, y - 0.4, -0.6, y + 0.4)
    west = -3.8
    draw.square(cell, V4, -1.3, y, CUT)
    draw.box(cell, M5, west - 0.4, y - 0.4, -0.9, y + 0.4)
    for x, pin in ((east, "P"), (west, "N")):
        draw.square(cell, V4, x, y, CUT)
        draw.square(cell, M4, x, y, 0.6)
        draw.via(cell, M3, V3, M4, x, y)
        draw.via(cell, M2, V2, M3, x, y)
        pins.append((pin, x, y))
    return Item(cell, [west - 0.4, -0.6, east + 0.4, length + 0.6], pins, 1.8)


# --- place and route ------------------------------------------------------------------------------
def jumpers(x0, x1, pins):
    """Where to break a long Metal3 track with a Metal4 bridge (ANT.16): [xa], each bridge xa..xa+JUMP."""
    cuts, start = [], x0
    while x1 - start > ANTENNA_RUN:
        xa = round(start + ANTENNA_RUN - JUMP, 3)
        while any(xa - 0.6 < px < xa + JUMP + 0.6 for px in pins):
            xa = round(xa - 0.1, 3)
        if xa <= start + 1.0:
            raise ValueError(f"no room for an antenna bridge near x = {start + ANTENNA_RUN}")
        cuts.append(xa)
        start = xa + JUMP
    return cuts


def pack(items, limit):
    """Fill rows of at most ``limit`` um in the given order."""
    rows, used = [[]], 0.0
    for item in items:
        width = item.box[2] - item.box[0]
        gap = max(item.gap, rows[-1][-1].gap) if rows[-1] else 0.0
        if rows[-1] and used + gap + width > limit:
            rows.append([])
            used, gap = 0.0, 0.0
        used += gap + width
        rows[-1].append(item)
    return rows


def assign_tracks(spans):
    """Left-edge: {net: track} for {net: (x0, x1)}, and the number of tracks."""
    ends, out = [], {}
    for net, (x0, x1) in sorted(spans.items(), key=lambda s: (s[1], s[0])):
        for i, end in enumerate(ends):
            if x0 >= end + PITCH:
                ends[i] = x1
                out[net] = i
                break
        else:
            out[net] = len(ends)
            ends.append(x1)
    return out, len(ends)


def cluster(items):
    """Top-level order: each predecoder followed by the word drivers it selects, then the bit-line
    drivers, then the single blocks, so that the many select nets stay inside a row."""
    drivers = [i for i in items if i.cell.name == "compact_word_driver"]
    out, placed = [], set()
    for item in items:
        if item.cell.name != "compact_predecoder":
            continue
        nets = {n for n, _, _ in item.pins if n not in ("VDD", "VSS", "VPP")}
        fed = [d for d in drivers if id(d) not in placed
               and len(nets & {n for n, _, _ in d.pins}) >= 3]
        placed.update(id(d) for d in fed)
        out += [item, *fed]
    rest = [i for i in items if i.cell.name != "compact_predecoder" and id(i) not in placed]
    rest.sort(key=lambda i: (i.cell.name != "compact_bl_driver", -(i.box[3] - i.box[1])))
    return out + rest


def route(draw, name, items, ports, limit, top_level=False):
    """Place ``items`` in rows, route them and return the block as an Item whose pins are its ports."""
    cell = draw.layout.create_cell(name)
    rows = pack(items, limit)
    uses = {}
    for r, row in enumerate(rows):
        for item in row:
            for net, _, _ in item.pins:
                uses.setdefault(net, set()).add(r)
    # A port no device touches (VB, the array's substrate tie, passes through the netlist) is a bare stub.
    missing = [p for p in ports if p not in uses]
    if missing and (not top_level or missing != ["VB"]):
        raise ValueError(f"{name}: ports with no connection {missing[:8]}")
    columns = [n for n in uses if len(uses[n]) > 1 or n in ports]
    # Columns, west of the rows. A port takes a Metal2 column of its own; a net spanning rows takes a
    # Metal4 column. The two layers share x, and Metal4 columns are shared by nets whose rows are
    # disjoint. At the top level the VPP column is westmost, VPP_SPACING clear of the others.
    vpp = top_level and VPP_PORT in columns
    trunks = {n: (min(uses[n]), max(uses[n])) for n in columns if len(uses[n]) > 1 and not (vpp and n == VPP_PORT)}
    slot_of, count = assign_tracks({n: (PITCH * a, PITCH * b) for n, (a, b) in trunks.items()})
    stubs = [n for n in columns if n in ports and not (vpp and n == VPP_PORT)]
    column_x, taken = {}, set()
    for net, slot in slot_of.items():
        column_x[net] = round(-3.0 - PITCH * slot, 3)
        if net in ports:
            while column_x[net] in taken:     # two nets share this trunk column: give this one another
                column_x[net] = round(-3.0 - PITCH * count, 3)
                count += 1
            taken.add(column_x[net])
    slot = 0
    for net in stubs:
        if net in column_x:
            continue
        while round(-3.0 - PITCH * slot, 3) in taken:
            slot += 1
        column_x[net] = round(-3.0 - PITCH * slot, 3)
        taken.add(column_x[net])
    west = min(column_x.values(), default=-3.0) - 0.5
    if vpp:
        column_x[VPP_PORT] = round(west + 0.5 - VPP_SPACING, 3)
        west = column_x[VPP_PORT] - 0.5
    placed = []        # per row: (track spans, pins)
    y = 0.0
    tracks_y = {}      # net -> [track y]
    east = 0.0
    for r, row in enumerate(rows):
        x = 0.0
        bottom = min(i.box[1] for i in row)
        height = max(i.box[3] for i in row) - bottom
        pins = []
        for n, item in enumerate(row):
            if n:
                x += max(item.gap, row[n - 1].gap)
            dx, dy = round(x - item.box[0], 3), round(y - bottom, 3)
            cell.insert(db.CellInstArray(item.cell.cell_index(), db.Trans(round(dx * 1000), round(dy * 1000))))
            pins += [(net, round(px + dx, 3), round(py + dy, 3)) for net, px, py in item.pins]
            x += item.box[2] - item.box[0]
        east = max(east, x)
        spans = {}
        for net, px, _ in pins:
            lo, hi = spans.get(net, (px, px))
            spans[net] = (min(lo, px), max(hi, px))
        for net in list(spans):
            if net in column_x:
                spans[net] = (column_x[net], spans[net][1])
        single = {n for n, (a, b) in spans.items() if n not in column_x and sum(p[0] == n for p in pins) < 2}
        for net in single:      # an unconnected terminal inside one block
            del spans[net]
        track, count = assign_tracks(spans)
        base = y + height + ROW_MARGIN
        ys = {net: round(base + PITCH * t, 3) for net, t in track.items()}
        for net, ty in ys.items():
            x0, x1 = spans[net]
            # bridges stay east of the column strip, whose Metal4 trunks belong to other nets
            cuts = jumpers(max(x0, 0.0), x1, [px for n, px, _ in pins if n == net])
            left = x0 - PAD / 2
            for xa in cuts:
                draw.box(cell, M3, left, ty - WIRE / 2, xa + PAD / 2, ty + WIRE / 2)
                for x in (xa, xa + JUMP):
                    draw.via(cell, M3, V3, M4, x, ty)
                draw.box(cell, M4, xa, ty - WIRE / 2, xa + JUMP, ty + WIRE / 2)
                left = xa + JUMP - PAD / 2
            draw.box(cell, M3, left, ty - WIRE / 2, x1 + PAD / 2, ty + WIRE / 2)
            # two via pads closer than PAD + 0.28 leave a notch under the M3.2a space: fill it
            xs = sorted({px for n, px, _ in pins if n == net} | ({column_x[net]} if net in column_x else set())
                        | {x for xa in cuts for x in (xa, xa + JUMP)})
            for a, b in zip(xs, xs[1:]):
                if b - a < PAD + 0.3:
                    draw.box(cell, M3, a, ty - PAD / 2, b, ty + PAD / 2)
            tracks_y.setdefault(net, []).append(ty)
        for net, px, py in pins:
            if net not in ys:
                continue
            draw.box(cell, M2, px - WIRE / 2, py - WIRE / 2, px + WIRE / 2, ys[net])
            draw.via(cell, M2, V2, M3, px, ys[net])
        y = base + PITCH * count + ROW_MARGIN + 0.7
    height = round(y, 3)
    low = -2.0
    out = []
    for net, cx in column_x.items():
        ys = sorted(tracks_y[net])
        if len(ys) > 1 and not (top_level and net == VPP_PORT and len(uses[net]) == 1):
            draw.box(cell, M4, cx - WIRE / 2, ys[0] - WIRE / 2, cx + WIRE / 2, ys[-1] + WIRE / 2)
            for ty in ys:
                draw.via(cell, M3, V3, M4, cx, ty)
        if net not in ports:
            continue
        if top_level and net == VPP_PORT:     # the pump edge: west, at its south end, on Metal3
            draw.box(cell, M3, west, ys[0] - WIRE / 2, cx, ys[0] + WIRE / 2)
            draw.label(cell, M3, net, west, ys[0])
            out.append((net, cx, ys[0]))
            continue
        down = top_level and NEEDS_LOW_EDGE.match(net)
        ty = ys[0] if down else ys[-1]
        edge = low if down else height
        draw.via(cell, M2, V2, M3, cx, ty)
        draw.box(cell, M2, cx - WIRE / 2, min(ty, edge), cx + WIRE / 2, max(ty, edge))
        if top_level:
            draw.label(cell, M2, net, cx, edge)
        out.append((net, cx, ty))
    if missing:
        cx = round(east + 2.0, 3)
        draw.box(cell, M2, cx - WIRE / 2, low, cx + WIRE / 2, low + 1.0)
        draw.label(cell, M2, missing[0], cx, low)
        east = cx
    box = [west, low if top_level else -1.2, east + 0.5, height]
    return Item(cell, box, out, 1.8)


class Builder:
    def __init__(self, netlists):
        self.netlists = netlists
        self.layout = db.Layout()
        self.layout.dbu = 0.001
        self.draw = Draw(self.layout)
        self.blocks, self.leaves, self.report = {}, {}, {}

    def leaf(self, key, make):
        if key not in self.leaves:
            self.leaves[key] = make()
        return self.leaves[key]

    def slices(self, items, top_ports):
        """Wrap each predecoder and its drivers (as ``cluster`` ordered them) in a routed cell of its
        own, so that the select nets between them take no top-level track."""
        groups, out = [], []
        for item in items:
            if item.cell.name == "compact_predecoder":
                groups.append([item])
            elif groups and item.cell.name == "compact_word_driver":
                groups[-1].append(item)
            else:
                out.append(item)
        total = Counter(n for i in items for n, _, _ in i.pins)
        wrapped = []
        for k, group in enumerate(groups):
            here = Counter(n for i in group for n, _, _ in i.pins)
            ports = [n for n in here if total[n] > here[n] or n in top_ports]
            widest = max(i.box[2] - i.box[0] for i in group)
            best = None
            for limit in (widest, widest + 185.0, widest + 370.0, widest + 740.0):
                trial = route(self.draw, f"slice_{k}", group, ports, limit)
                area = (trial.box[2] - trial.box[0]) * (trial.box[3] - trial.box[1])
                if best is None or area < best[0]:
                    best = (area, limit)
                self.layout.delete_cell(trial.cell.cell_index())
            wrapped.append(route(self.draw, f"slice_{k}", group, ports, best[1]))
        if wrapped:
            w = wrapped[0].box
            self.report["slice (predecoder + 4 word drivers)"] = {
                "width_um": round(w[2] - w[0], 3), "height_um": round(w[3] - w[1], 3),
                "area_um2": round((w[2] - w[0]) * (w[3] - w[1]), 1), "column_strip_um": round(-w[0], 3)}
        return wrapped + out

    def block(self, name, top_level=False):
        if name in self.blocks:
            return self.blocks[name]
        items, bars = [], {False: [], True: []}
        for inst, nodes, model, p in flatten(self.netlists, name):
            if model in self.netlists:
                child = self.block(model)
                items.append(child.renamed(dict(zip(self.netlists[model][0], nodes))))
            elif model.endswith("fet_06v0"):
                length, width = um(p["L"]), um(p["W"])
                if model == "nfet_06v0" and nodes[3] != "VSS":
                    raise ValueError(f"{name}/{inst}: an nfet_06v0 body off VSS needs a well")
                leaf = self.leaf((model, length, width), lambda: mos(self.draw, model, length, width))
                items.append(leaf.renamed(dict(zip("DGSB", nodes))))
            elif model == "nfet_10v0_asym":
                width = um(p["W"])
                if um(p["L"]) != 0.6 or nodes[3] != "VSS":
                    raise ValueError(f"{name}/{inst}: unsupported 10 V device")
                leaf = self.leaf((model, width), lambda: mos10(self.draw, width))
                items.append(leaf.renamed(dict(zip("DGSB", nodes))))
            elif model == "ppolyf_u_1k_6p0":
                if nodes[2] not in ("VDD", "VSS"):
                    raise ValueError(f"{name}/{inst}: resistor bulk {nodes[2]}")
                bars[nodes[2] == "VDD"].append((nodes, (um(p["r_length"]), um(p["r_width"]))))
            elif model == "cap_mim_2f0_m4m5_noshield":
                size = (um(p["c_width"]), um(p["c_length"]))
                leaf = self.leaf(("mim",) + size, lambda: mim(self.draw, *size))
                items.append(leaf.renamed(dict(zip("PN", nodes))))
            else:
                raise ValueError(f"{name}/{inst}: no layout for {model}")
        for high, group in bars.items():
            group.sort(key=lambda g: g[1])
            for k in range(0, len(group), MAX_STACK):
                part = group[k:k + MAX_STACK]
                sizes = tuple(size for _, size in part)
                leaf = self.leaf(("res", high) + sizes, lambda: resistors(
                    self.draw, f"res_{'hi' if high else 'lo'}_{len(self.leaves)}", list(sizes), high))
                mapping = {"C": "VDD" if high else "VSS"}
                for i, (nodes, _) in enumerate(part):
                    mapping[f"A{i}"], mapping[f"B{i}"] = nodes[0], nodes[1]
                items.append(leaf.renamed(mapping))
        # Tall items first, so a row's height is set by items of like height; netlist order within a class.
        if top_level:
            items = self.slices(cluster(items), self.netlists[name][0])
        else:
            items.sort(key=lambda i: -math.ceil((i.box[3] - i.box[1]) / 6.0))
        ports = self.netlists[name][0]
        widest = max(i.box[2] - i.box[0] for i in items)
        area = sum((i.box[2] - i.box[0] + i.gap) * (i.box[3] - i.box[1] + 4.0) for i in items)
        # Row width: the smallest-area one of a fixed ladder of candidates.
        best = None
        for factor in (0.6, 0.8, 1.0, 1.3, 1.7, 2.2, 2.8, 3.5, 4.5):
            limit = max(widest, math.sqrt(area) * factor)
            trial = route(self.draw, name, items, ports, limit, top_level)
            w, h = trial.box[2] - trial.box[0], trial.box[3] - trial.box[1]
            flat = name != "compact_predecoder" or h <= PREDECODER_HEIGHT
            score = (not flat, w * h)
            if best is None or score < best[0]:
                best = (score, limit)
            self.layout.delete_cell(trial.cell.cell_index())
        block = route(self.draw, name, items, ports, best[1], top_level)
        self.blocks[name] = block
        w, h = block.box[2] - block.box[0], block.box[3] - block.box[1]
        strip = -block.box[0]
        self.report[name] = {"width_um": round(w, 3), "height_um": round(h, 3), "area_um2": round(w * h, 1),
                             "column_strip_um": round(strip, 3)}
        return block


def build(top=TOP):
    netlists = read_netlists()
    builder = Builder(netlists)
    block = builder.block(top, top_level=True)
    # One Dualgate over the whole block: every device in it is a 6 V or 10 V device. It keeps
    # DV.2 clear of each 10 V PCell, which brings its own inside LDMOS_XTOR (MDN.7a).
    x0, y0, x1, y1 = block.box
    gate = db.Region(db.Box(*(round(v * 1000) for v in (x0 - 1.0, y0 - 1.0, x1 + 1.0, y1 + 1.0))))
    markers = db.Region(block.cell.begin_shapes_rec(builder.draw.layer(LDMOS_XTOR)))
    gate -= markers.merged().sized(600)
    block.cell.shapes(builder.draw.layer(DUALGATE)).insert(gate)
    return builder, netlists


def write(builder, path):
    """A byte-deterministic GDS, gzipped without name or time."""
    options = db.SaveLayoutOptions()
    options.format = "GDS2"
    options.gds2_write_timestamps = False
    options.gds2_max_vertex_count = 4000     # the Dualgate with its holes would overrun a GDS record
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "out.gds"
        builder.layout.write(str(raw), options)
        path.write_bytes(gzip.compress(raw.read_bytes(), mtime=0))


def emit(output, top=TOP):
    builder, netlists = build(top)
    output.mkdir(parents=True, exist_ok=True)
    write(builder, output / f"{top}.gds.gz")
    (output / "reference.cdl").write_text(reference(netlists, top))
    (output / "blocks.json").write_text(json.dumps(builder.report, indent=1, sort_keys=True) + "\n")
    return builder


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path)
    parser.add_argument("--top", default=TOP)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            emit(Path(tmp))
            for name in (f"{TOP}.gds.gz", "reference.cdl", "blocks.json"):
                new, old = (Path(tmp) / name).read_bytes(), (HERE / name).read_bytes()
                if name.endswith(".gz"):
                    new, old = gzip.decompress(new), gzip.decompress(old)
                if new != old:
                    sys.exit(f"DRIFT: {name} differs from a fresh generation")
        print("OK")
        return 0
    if not args.output:
        parser.error("--output is required (or --check)")
    builder = emit(args.output, args.top)
    for name, size in builder.report.items():
        print(name, size)
    return 0


if __name__ == "__main__":
    sys.exit(main())
