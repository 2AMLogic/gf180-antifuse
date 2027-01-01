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
netlists change. It is drawn about the #929 array, in the array's coordinates:

- every MOS, resistor and MIM card becomes drawn geometry at its schematic size
  (a 6 V nfet wider than FOLD_WIDTH as two halves; the 10 V PCell as generated,
  not turned); the diode cards model well junctions and are not drawn (README);
- west and east of the array, one row slice per array row and side: that row's
  predecoder and its four word drivers, at the array's 25.3 um row pitch. One
  slice cell is placed 128 times, mirrored on the east. Its devices stack in
  columns with no two pins at one x, and every net takes one horizontal track
  (Metal3 in the upper part of the row, Metal4 below it) reached by Metal2
  risers. WL and PL jog to their pins on the edge facing the array;
- between the slices and their edge of the outline, a strip of Metal2 columns;
- south of the array, every other block in rows with a routing channel above
  each, as before; a net with a prescribed x (the bit lines, at the array's
  columns, and the strip nets) rises to the block's north edge on a Metal4
  column there. Other ports leave south;
- the netlisted blocks (``BLOCKS``) are cells; the ``cm_*`` gates are flattened
  into them.

Supplies (issue #996) are not signal wires: ``VDD`` and ``VSS`` run on Metal5
straps over each row slice and each south-block channel, tapped into the thin
tracks that reach the pins, with wide Metal4 columns between a block's straps
and wide Metal2 columns in the strips; the cascode bias gets ``VPP`` the same
way, and the ``VPP`` bus is widened.

``interface.py`` checks the result against the array, ``supply.py`` the supply
networks against their loads.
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
CUT_PITCH = 0.62       # um, cuts in an array (0.36 apart, the deck's array spacing)
# --- supply distribution (issue #996; sized and checked by supply.py) ---
# VDD and VSS (and VPP where it feeds the cascode bias) run on Metal5 straps over the thin tracks
# that reach the pins, tapped to them, with Metal4 columns between a block's straps.
STRAP_WIDTH = {"VDD": 6.0, "VSS": 6.0, "VPP": 2.0}     # um, a channel strap
RISER_WIDTH = {"VDD": 4.0, "VSS": 4.0, "VPP": 2.0}     # um, a block's Metal4 supply column
STRIP_WIDTH = {"VDD": 8.0, "VSS": 8.0, "VPP": 2.0}     # um, a strip column beside the slices
VPP_BUS_WIDTH = 4.0                                    # um
STRAPPED = {"compact_control": ("VSS", "VDD"), "compact_decode": ("VSS", "VDD"),
            "compact_sense": ("VSS", "VDD"), "compact_cas": ("VSS", "VDD", "VPP"),
            "compact_south": ("VSS", "VDD", "VPP")}
STRAP_TRACK, STRAP_STEP = 5, 12     # channel track of the first strap, and tracks between straps
TAP_PITCH = 10.0                    # um between a strap's taps into its thin track
RISER_PITCH = 6.3                   # um between a block's supply columns: both clear the bit lines
SLICE_TRACK_WIDTH = 0.46            # um, a slice's VDD, VSS and VPP tracks
# A slice's supply tracks (Metal4) and the Metal5 straps over them, below its MIM capacitors.
SLICE_TRACK_Y = {"VSS": 7.45, "VDD": 8.85}
SLICE_STRAP = {"VSS": (1.9, 7.9), "VDD": (8.45, 11.45)}
# The array of #929 (layout/compact_macro_array/generate.py), which the periphery is drawn about.
# All in the array's own coordinates, um.
ROWS, GROUPS, BITS = 64, 8, 22
ROW_PITCH, COLUMN_PITCH, WORD_PITCH = 25.3, 6.3, 150.4
BL_X0, BL_Y = -1.73, -2.9        # BL_0's Metal2 column, and the y of the array's BL labels
VB_X = -8.0                      # the array's Metal2 substrate return
WL_Y, PL_Y = 19.71, 1.15         # a row's Metal3 word line and the middle of its plate strap, above the row origin
ARRAY_BOX = (-8.46, -3.36, 1195.41, 1619.45)
# --- the periphery about it ---
IFACE_STEP = 0.7                 # um between the interface pins of a row's four groups, in y
WEST_EDGE = -11.5                # the west interface: WL/PL pins of groups 0-3
EAST_EDGE = 1198.5               # the east interface: WL/PL pins of groups 4-7
SOUTH_TOP = -15.0                # the south block's top edge; only its BL and VB stubs reach the array
SLICE_HEIGHT_MAX = 23.6          # um of devices in a row slice
BL_DRIVER_DECKS = 20.0    # um, the bit-line driver's device height
BLOCK_HEIGHT_MAX = 180.0  # um, preferred height of a south-block cell
# A block that shares the south block's tallest row may be taller: that height is spent already.
BLOCK_HEIGHT = {"compact_decode": 260.0, "compact_sense": 260.0, "compact_control": 260.0}
NETLIST_ORDER = ("compact_control",)   # placed in netlist order: connected gates stay neighbours
VPP_STRIP_GAP = 3.0       # um from the strip's VPP column to its 3.3 V columns
STRIP_PD_PORTS = ("GSEL_0", "GSEL_1", "GSEL_2", "GSEL_3", "PSEL", "PREL", "RACT", "RPOR", "SELLO_N")
MIM_LOW = 12.2             # um, a MIM plate's bottom edge in a row, above the Metal4 tracks
COLUMN_LOW = 0.6                 # um, the lowest device above the row origin
M4_LOW, M3_BASE = 0.45, 11.45    # um, a slice's Metal4 tracks run from M4_LOW to below M3_BASE, Metal3 above
FOLD_WIDTH = 16.0                # um, a wider 6 V nfet is drawn as two halves (the deck combines them)
MARGIN_TRUNKS = 70.0             # um reserved west of the south block's cells for its own trunk columns
ROW_MARGIN = 1.0       # um between a row and the first track, and the last track and the next row
MAX_STACK = 6          # resistor bars in one stack
ANTENNA_RUN = 160.0    # um, the longest unbroken Metal3 track (ANT.16: 400 x a 6 V gate's area)
JUMP = 1.4             # um, one Metal4 bridge
VPP_SPACING = 10.0     # um, VPP metal to the logic pins' access areas (README, OI-1)
PIN_ACCESS = 0.5       # um of a pin's metal about its label that #934 may connect to (interface.py)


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

    def array(self, cell, lower, cut, upper, x, y, width=PAD, height=PAD):
        """A via array filling a ``width`` x ``height`` overlap of two metals about (x, y)."""
        self.box(cell, lower, x - width / 2, y - height / 2, x + width / 2, y + height / 2)
        self.box(cell, upper, x - width / 2, y - height / 2, x + width / 2, y + height / 2)
        nx, ny = (int((size - PAD) / CUT_PITCH + 1e-9) + 1 for size in (width, height))
        for i in range(nx):
            for j in range(ny):
                self.square(cell, cut, x + (i - (nx - 1) / 2) * CUT_PITCH, y + (j - (ny - 1) / 2) * CUT_PITCH, CUT)

    def label(self, cell, spec, text, x, y):
        cell.shapes(self.layer((spec[0], 10))).insert(db.Text(text, round(x * 1000), round(y * 1000)))


class Item:
    """A placeable cell: its footprint about its own origin and its pins (net, x, y)."""

    def __init__(self, cell, box, pins, gap):
        self.cell, self.box, self.pins, self.gap = cell, box, pins, gap
        self.low = False      # must sit on the floor of its column
        self.high = False     # must sit above the slice's Metal4 tracks
        self.taken = ()       # x of Metal2 pads that are no pin
        self.wide = {}        # {pin x: width} of the pins that are Metal4 supply columns

    def renamed(self, mapping):
        item = Item(self.cell, self.box, [(mapping[n], x, y) for n, x, y in self.pins], self.gap)
        item.low, item.high, item.taken, item.wide = self.low, self.high, self.taken, self.wide
        return item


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
    # The PCell stays as generated: the deck sizes MDN.10d in x only, so it cannot be turned.
    # The two sources share a Metal3 bar low in the device, so a Metal2 riser may pass under it.
    low = -finger / 2 + 0.3
    for x in (-1.79, 1.79):
        draw.via(cell, M1, V1, M2, x, low)
        draw.via(cell, M2, V2, M3, x, low)
    draw.box(cell, M3, -1.79, low - WIRE / 2, 1.79, low + WIRE / 2)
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
    item = Item(cell, [-3.24, -half - 0.5, 3.24, half + 0.5], pins, 4.0)
    item.low = True
    item.taken = (-0.94, 1.79)     # Metal2 pads that are not pins: no other item's riser may cross them
    return item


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
    item = Item(cell, [west - 0.4, -0.6, east + 0.4, length + 0.6], pins, 1.8)
    item.high = True
    return item


# --- place and route ------------------------------------------------------------------------------
def jumpers(x0, x1, pins):
    """Where to break a long Metal3 track with a Metal4 bridge (ANT.16): [xa], each bridge xa..xa+JUMP."""
    cuts, start = [], x0
    while x1 - start > ANTENNA_RUN:
        xa = round(start + ANTENNA_RUN - JUMP, 3)
        while any(xa - 0.7 < px < xa + JUMP + 0.7 for px in pins):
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


def columns_of(items, limit, by_width):
    """Group items into columns no higher than ``limit``.

    In the given order, each item goes on the column in hand if it fits (netlist neighbours stay
    neighbours). With ``by_width`` the floor-bound items start a column each and the others, widest
    first, go on the first column they fit, so a long resistor bar shares its width.
    """
    def height_of(item):
        return item.box[3] - item.box[1]

    columns = []      # [items, top, gap of the top item]
    if by_width:
        # wide items (resistor stacks) first, then the floor-bound ones, then what fills the gaps
        def phase(item):
            return 1 if item.low else 0 if item.box[2] - item.box[0] > 20.0 else 2

        items = sorted(items, key=lambda i: (phase(i), i.box[0] - i.box[2], -height_of(i)))
    for item in items:
        found = None
        for column in (columns if by_width else columns[-1:]):
            if not item.low and not item.high and not column[0][0].high \
                    and column[1] + max(item.gap, column[2]) + height_of(item) <= limit:
                found = column
                break
        if found is None:
            columns.append([[item], COLUMN_LOW + height_of(item), item.gap])
        else:
            found[1] += max(item.gap, found[2]) + height_of(item)
            found[2] = item.gap
            found[0].append(item)
    return [column[0] for column in columns]


def stack(items, limit, by_width=False, lift_high=False, min_gap=0.66):
    """Place items in columns at most ``limit`` um high.

    Returns ([(item, dx, dy)], width). A column is widened until no two pins share an x to within
    ``min_gap``, so any pin can be taken up or down to any track by a straight Metal2 riser.
    """
    placed, used = [], []          # used: x of every pin and other Metal2 pad placed
    edge, side_gap = 0.0, 0.0
    for column in columns_of(items, limit, by_width):
        x0 = edge + max([side_gap] + [i.gap for i in column]) if placed else 0.0
        y = MIM_LOW if column[0].high and lift_high else COLUMN_LOW
        previous = 0.0
        for item in column:
            bx0, by0, bx1, by1 = item.box
            y += max(item.gap, previous) if previous else 0.0
            dy = round(y - by0, 3)
            for step in range(2000):
                dx = round(x0 - bx0 + step * 0.1, 3)
                xs = sorted(px + dx for _, px, _ in item.pins)
                extra = [x + dx for x in item.taken]
                if all(abs(a - b) >= min_gap - 1e-9 for a in xs + extra for b in used) and \
                        all(b - a >= min_gap - 1e-9 for a, b in zip(xs, xs[1:])):
                    break
            else:
                raise ValueError(f"no free x for the pins of {item.cell.name}")
            placed.append((item, dx, dy))
            used += xs + extra
            edge = max(edge, bx1 + dx)
            y += by1 - by0
            previous = item.gap
        side_gap = max(i.gap for i in column)
    return placed, edge


def place(draw, name, items, limit, by_width=False, lift_high=False):
    """A block cell of devices only (no wiring), and its pins in the cell's coordinates."""
    cell = draw.layout.create_cell(name)
    placed, width = stack(items, limit, by_width, lift_high)
    pins = []
    for item, dx, dy in placed:
        cell.insert(db.CellInstArray(item.cell.cell_index(), db.Trans(round(dx * 1000), round(dy * 1000))))
        pins += [(net, round(px + dx, 3), round(py + dy, 3)) for net, px, py in item.pins]
    top = max(dy + item.box[3] for item, _, dy in placed)
    return cell, pins, width, top


def wire_tracks(draw, cell, nets, m4_only, obstacles, prefer=None, widths=None):
    """Route a slice: every net gets one horizontal track, Metal3 above M3_BASE or Metal4 below it.

    ``nets`` {net: (pins [(x, y)], drops [x], (x0, x1))}: a pin reaches the track by a Metal2 riser,
    a drop by a via down to a Metal2 column that the caller draws. ``obstacles`` {layer: [(x0, y0, x1,
    y1)]} is the devices' own Metal3 and Metal4. ``prefer`` {net: y} takes that Metal4 track first;
    ``widths`` {net: um} widens a net's track. Returns {net: (layer, y)}.
    """
    tracks = {M4: [round(M4_LOW + PITCH * t, 3) for t in range(int((M3_BASE - 0.7 - M4_LOW) / PITCH) + 1)],
              M3: [round(M3_BASE + PITCH * t, 3) for t in range(int((ROW_PITCH - 0.55 - M3_BASE) / PITCH) + 1)]}
    taken = {layer: [[] for _ in ys] for layer, ys in tracks.items()}
    out = {}
    clear = {M3: 0.45, M4: 1.1}          # track centre to an obstacle: wiring space, MIM plate space

    def hits(layer, ty, x0, x1):
        return any(a - clear[layer] < x1 and x0 < c + clear[layer] and b - clear[layer] < ty < d + clear[layer]
                   for a, b, c, d in obstacles[layer])

    def blocked(layer, ty, x0, x1, xs):
        """The track on ``layer``, or (on Metal4) a Metal3 pad under one of its via stacks."""
        return hits(layer, ty, x0, x1) or (layer == M4 and any(hits(M3, ty, x, x) for x in xs))

    prefer, widths = prefer or {}, widths or {}
    for net, y in prefer.items():
        i = tracks[M4].index(round(y, 3))
        pins, drops, (x0, x1) = nets[net]
        if blocked(M4, y, x0, x1, [p[0] for p in pins] + drops):
            raise ValueError(f"{cell.name}: the preferred track of {net} is blocked")
        taken[M4][i].append((x0, x1))
        out[net] = (M4, tracks[M4][i])
    # the nets that must be on Metal4 first, then left to right
    for net, (pins, drops, (x0, x1)) in sorted(nets.items(), key=lambda n: (n[0] not in m4_only, n[1][2], n[0])):
        if net in prefer:
            continue
        order = (M4,) if net in m4_only else (M4, M3) if x1 - x0 > ANTENNA_RUN else (M3, M4)
        for layer in order:
            free = next((i for i, spans in enumerate(taken[layer])
                         if all(x0 >= b + PITCH or x1 + PITCH <= a for a, b in spans)
                         and not blocked(layer, tracks[layer][i], x0, x1, [p[0] for p in pins] + drops)), None)
            if free is not None:
                taken[layer][free].append((x0, x1))
                out[net] = (layer, tracks[layer][free])
                break
        else:
            raise ValueError(f"{cell.name}: no track left for {net}")
    for net, (layer, ty) in out.items():
        pins, drops, (x0, x1) = nets[net]
        xs = [px for px, _ in pins] + drops
        # no bridge under a MIM plate (no Via3 may touch it) or onto a device's Metal3
        keep_out = [x0 + 0.5 * i for a, _, c, _ in obstacles[M3] + obstacles[M4]
                    for x0, width in [(a - 0.6, c - a + 1.2)] for i in range(int(width / 0.5) + 2)]
        cuts = jumpers(max(x0, 0.0), x1, xs + keep_out) if layer == M3 else []
        wire = widths.get(net, WIRE)
        left = x0 - PAD / 2
        for xa in cuts:
            draw.box(cell, M3, left, ty - WIRE / 2, xa + PAD / 2, ty + WIRE / 2)
            for x in (xa, xa + JUMP):
                draw.via(cell, M3, V3, M4, x, ty)
            draw.box(cell, M4, xa, ty - WIRE / 2, xa + JUMP, ty + WIRE / 2)
            left = xa + JUMP - PAD / 2
        draw.box(cell, layer, left, ty - wire / 2, x1 + PAD / 2, ty + wire / 2)
        stops = sorted(set(xs) | {x for xa in cuts for x in (xa, xa + JUMP)})
        for a, b in zip(stops, stops[1:]):
            if b - a < PAD + 0.3:
                draw.box(cell, layer, a, ty - PAD / 2, b, ty + PAD / 2)
        for px, py in pins:
            draw.box(cell, M2, px - WIRE / 2, min(py, ty) - WIRE / 2, px + WIRE / 2, max(py, ty) + WIRE / 2)
            if abs(py - ty) < PAD + 0.3:    # two via pads this close leave a notch under the M2 space
                draw.box(cell, M2, px - PAD / 2, min(py, ty), px + PAD / 2, max(py, ty))
        for x in xs:
            draw.via(cell, M2, V2, M3, x, ty)
            if layer == M4:
                draw.via(cell, M3, V3, M4, x, ty)
    return out


def supply_column(draw, cell, net, cx, y0, y1, crossings, strap_y):
    """A Metal4 supply column from y0 to y1, stitched to each strap and thin track it crosses."""
    width = RISER_WIDTH[net]
    draw.box(cell, M4, cx - width / 2, y0, cx + width / 2, y1)
    for ty in crossings:
        draw.array(cell, M3, V3, M4, cx, ty, width)
    for ty in strap_y:
        draw.array(cell, M4, V4, M5, cx, ty, width, STRAP_WIDTH[net])


def route(draw, name, items, ports, limit, fixed=None, south=False):
    """Place ``items`` in rows, route them and return the block as an Item whose pins are its ports.

    ``fixed`` {net: [x]} gives nets columns at prescribed x, on Metal4 from the net's tracks to a
    Metal2 stub at the block's top edge. With ``south`` the other ports leave downward. A block in
    ``STRAPPED`` distributes its supplies on Metal5 straps, one set per channel.
    """
    fixed = fixed or {}
    cell = draw.layout.create_cell(name)
    rows = pack(items, limit)
    uses = {}
    for r, row in enumerate(rows):
        for item in row:
            for net, _, _ in item.pins:
                uses.setdefault(net, set()).add(r)
    # A port no device touches (VB, the array's substrate tie, passes through the netlist) is a bare stub.
    missing = [p for p in ports if p not in uses] + [n for n in fixed if n not in uses]
    if missing:
        raise ValueError(f"{name}: ports with no connection {missing[:8]}")
    strapped = [n for n in STRAPPED.get(name, ()) if n in uses]
    columns = [n for n in uses if n not in fixed and n not in strapped and (len(uses[n]) > 1 or n in ports)]
    # Columns, west of the rows. A port takes a Metal2 column of its own; a net spanning rows takes a
    # Metal4 column. The two layers share x, and Metal4 columns are shared by nets whose rows are
    # disjoint.
    trunks = {n: (min(uses[n]), max(uses[n])) for n in columns if len(uses[n]) > 1}
    slot_of, count = assign_tracks({n: (PITCH * a, PITCH * b) for n, (a, b) in trunks.items()})
    stubs = [n for n in columns if n in ports]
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
    own_west = min(column_x.values(), default=-3.0) - 0.5
    risers = {}        # the block's own supply columns, west of every other column
    for net in (n for n in strapped if n not in fixed):
        risers[net] = round(own_west - 1.0 - max(RISER_WIDTH.values()) / 2 - RISER_PITCH * len(risers), 3)
    own_west = min([own_west] + [x - RISER_WIDTH[n] / 2 - 0.5 for n, x in risers.items()])
    west = own_west
    avoid = [x for xs in fixed.values() for x in xs]
    west = min([west] + [x - max(STRIP_WIDTH.get(n, 0.0) / 2, 0.0) - 0.5 for n, xs in fixed.items() for x in xs])
    placed = []        # per row: (track spans, pins)
    y = 0.0
    tracks_y = {}      # net -> [track y]
    east = 0.0
    channels = []      # per row: {net: (strap y, x0, x1)}
    wide_pins = []     # (net, x, pin y, row, width) of the children's supply columns
    pads = []          # per row: {strapped net: [x of its pins]}
    for r, row in enumerate(rows):
        x = 0.0
        bottom = min(i.box[1] for i in row)
        height = max(i.box[3] for i in row) - bottom
        pins = []
        for n, item in enumerate(row):
            if n:
                x += max(item.gap, row[n - 1].gap)
            # a child's supply column passes this channel's bit-line columns: keep it between them
            for _ in range(200):
                if not any(abs(px + x - item.box[0] - fx) < width / 2 + WIRE / 2 + 0.3
                           for px, width in item.wide.items() for fx in avoid):
                    break
                x = round(x + 0.1, 3)
            else:
                raise ValueError(f"{name}: no room for the supply columns of {item.cell.name}")
            dx, dy = round(x - item.box[0], 3), round(y - bottom, 3)
            cell.insert(db.CellInstArray(item.cell.cell_index(), db.Trans(round(dx * 1000), round(dy * 1000))))
            pins += [(net, round(px + dx, 3), round(py + dy, 3)) for net, px, py in item.pins]
            wide_pins += [(net, round(px + dx, 3), round(py + dy, 3), r, item.wide[px])
                          for net, px, py in item.pins if px in item.wide]
            x += item.box[2] - item.box[0]
        east = max(east, x)
        spans = {}
        for net, px, _ in pins:
            lo, hi = spans.get(net, (px, px))
            spans[net] = (min(lo, px), max(hi, px))
        for net in list(spans):
            if net in column_x:
                spans[net] = (column_x[net], spans[net][1])
            if net in fixed:
                spans[net] = (min(spans[net][0], *fixed[net]), max(spans[net][1], *fixed[net]))
        for net in strapped:      # a strap and its thin track cross the whole row
            xs = list(spans.get(net, ())) + list(fixed.get(net, ())) + ([risers[net]] if net in risers else [])
            spans[net] = (min(xs + [0.0]), max(xs + [x]))
        single = {n for n, (a, b) in spans.items()
                  if n not in column_x and n not in fixed and n not in strapped
                  and sum(p[0] == n for p in pins) < 2}
        for net in single:      # an unconnected terminal inside one block
            del spans[net]
        track, count = assign_tracks({n: v for n, v in spans.items() if n not in strapped})
        if strapped:
            reserved = [STRAP_TRACK + STRAP_STEP * i for i in range(len(strapped))]
            free = [t for t in range(count + len(reserved)) if t not in reserved]
            track = {n: free[t] for n, t in track.items()}
            track.update(zip(strapped, reserved))
            count = max([count + len(reserved), reserved[-1] + 6] + [t + 1 for t in track.values()])
        base = y + height + ROW_MARGIN
        ys = {net: round(base + PITCH * t, 3) for net, t in track.items()}
        # no Metal4 bridge may meet a wide Metal4 supply column: a child's, or a strip net's
        wide_here = [(px, width) for _, px, _, row_of, width in wide_pins if row_of == r]
        wide_here += [(fx, STRIP_WIDTH[n]) for n in strapped for fx in fixed.get(n, ())]
        under = [px - width / 2 + 0.5 * i for px, width in wide_here for i in range(int(width / 0.5) + 1)]
        for net, ty in ys.items():
            x0, x1 = spans[net]
            # bridges stay east of the column strip, whose Metal4 trunks belong to other nets
            cuts = [] if net in strapped else \
                jumpers(max(x0, 0.0), x1, [px for n, px, _ in pins if n == net] + avoid + under)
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
                        | set(fixed.get(net, ()))
                        | {x for xa in cuts for x in (xa, xa + JUMP)})
            for a, b in zip(xs, xs[1:]):
                if b - a < PAD + 0.3:
                    draw.box(cell, M3, a, ty - PAD / 2, b, ty + PAD / 2)
            tracks_y.setdefault(net, []).append(ty)
        channels.append({n: (ys[n], spans[n][0], spans[n][1]) for n in strapped})
        pads.append({n: [px for m, px, _ in pins if m == n] for n in strapped})
        wide = {px for _, px, _, row_of, _ in wide_pins if row_of == r}
        for net, px, py in pins:
            if net not in ys or px in wide:
                continue
            draw.box(cell, M2, px - WIRE / 2, py - WIRE / 2, px + WIRE / 2, ys[net])
            draw.via(cell, M2, V2, M3, px, ys[net])
        y = base + PITCH * count + ROW_MARGIN + 0.7
    height = round(y, 3)
    low = -2.0
    out = []
    for net, cx in column_x.items():
        ys = sorted(tracks_y[net])
        if len(ys) > 1:
            draw.box(cell, M4, cx - WIRE / 2, ys[0] - WIRE / 2, cx + WIRE / 2, ys[-1] + WIRE / 2)
            for ty in ys:
                draw.via(cell, M3, V3, M4, cx, ty)
        if net not in ports:
            continue
        ty = ys[0] if south else ys[-1]
        edge = low if south else height
        draw.via(cell, M2, V2, M3, cx, ty)
        draw.box(cell, M2, cx - WIRE / 2, min(ty, edge), cx + WIRE / 2, max(ty, edge))
        out.append((net, cx, ty))
    # children's supply columns: on up to this block's strap and thin track
    for net, px, py, r, width in wide_pins:
        ty = channels[r][net][0]
        draw.box(cell, M4, px - width / 2, py - PAD / 2, px + width / 2, ty + STRAP_WIDTH[net] / 2)
        draw.array(cell, M3, V3, M4, px, ty, width)
        draw.array(cell, M4, V4, M5, px, ty, width, STRAP_WIDTH[net])
    # this block's own supply columns, and their ports
    for net, cx in risers.items():
        ys = sorted(tracks_y[net])
        edge = None if net not in ports else low if south else height
        ends = [ys[0] - STRAP_WIDTH[net] / 2, ys[-1] + STRAP_WIDTH[net] / 2] + ([] if edge is None else [edge])
        supply_column(draw, cell, net, cx, min(ends), max(ends), ys, ys)
        if edge is not None:
            out.append((net, cx, ys[0] if south else ys[-1]))
    for net, xs in fixed.items():
        ys = sorted(tracks_y[net])
        for cx in xs:
            if net in strapped:       # wide: Metal4 to the top edge, then up to a Metal2 strip column
                width = STRIP_WIDTH[net]
                draw.box(cell, M4, cx - width / 2, ys[0] - STRAP_WIDTH[net] / 2, cx + width / 2, height)
                for ty in ys:
                    draw.array(cell, M3, V3, M4, cx, ty, width)
                    draw.array(cell, M4, V4, M5, cx, ty, width, STRAP_WIDTH[net])
                for lower, cut, upper in ((M3, V3, M4), (M2, V2, M3)):
                    draw.array(cell, lower, cut, upper, cx, height - 1.0, width, 2.0)
                draw.box(cell, M2, cx - width / 2, height - 2.0, cx + width / 2, height)
                out.append((net, cx, ys[0]))
                continue
            # Metal4 from the lowest track to just under the top edge, then Metal2 out of the block
            top = height - 0.3
            draw.box(cell, M4, cx - WIRE / 2, ys[0] - WIRE / 2, cx + WIRE / 2, top)
            for ty in ys:
                draw.via(cell, M3, V3, M4, cx, ty)
            for lower, cut, upper in ((M3, V3, M4), (M2, V2, M3)):
                draw.via(cell, lower, cut, upper, cx, top)
            draw.box(cell, M2, cx - WIRE / 2, top, cx + WIRE / 2, height)
            out.append((net, cx, ys[0]))
    # the straps, and their taps into the thin tracks (clear of every Metal4 column of another net)
    columns_m4 = [(n, x, WIRE) for n, x in column_x.items()] + [(n, x, RISER_WIDTH[n]) for n, x in risers.items()]
    columns_m4 += [(n, x, STRIP_WIDTH[n] if n in strapped else WIRE) for n, xs in fixed.items() for x in xs]
    for r, channel in enumerate(channels):
        for net, (ty, x0, x1) in channel.items():
            columns_here = columns_m4 + [(n, x, width) for n, x, _, row_of, width in wide_pins if row_of == r]
            x0 = min([x0] + [x - width / 2 for n, x, width in columns_here if n == net and x <= x0 + 0.001])
            x1 = max([x1] + [x + width / 2 for n, x, width in columns_here if n == net and x >= x1 - 0.001])
            half = STRAP_WIDTH[net] / 2
            draw.box(cell, M5, x0 - PAD / 2, ty - half, x1 + PAD / 2, ty + half)
            # a pin's via pad closer to a column's array than the wiring space leaves a notch: fill it
            for _, x, width in (c for c in columns_here if c[0] == net and c[2] > WIRE):
                for px in pads[r].get(net, ()):
                    if width / 2 - PAD / 2 < abs(px - x) < width / 2 + PAD / 2 + 0.3:
                        draw.box(cell, M3, min(px, x), ty - PAD / 2, max(px, x), ty + PAD / 2)
            tap = x0 + 0.5
            while tap < x1 - 0.5:
                if all(abs(tap - x) >= width / 2 + 0.7 for _, x, width in columns_here) \
                        and all(abs(tap - px) >= PAD + 0.3 for px in pads[r].get(net, ())):
                    draw.via(cell, M3, V3, M4, tap, ty)
                    draw.via(cell, M4, V4, M5, tap, ty)
                    tap += TAP_PITCH
                else:
                    tap += 0.5
    box = [west, low if south else -1.2, max([east] + [x + STRIP_WIDTH.get(n, 0.0) / 2
                                                       for n, xs in fixed.items() for x in xs]) + 0.5, height]
    item = Item(cell, box, out, 1.8)
    item.local_west = own_west
    item.wide = {x: RISER_WIDTH[n] for n, x in risers.items() if n in ports}
    return item


def bl_order(column):
    """Sort key of a bit-line driver: its bit within the word, then its group."""
    group, bit = divmod(column, BITS)
    return bit, group


def slice_plan(wiring):
    """(node of each local name, the nets on strip columns, the row select) for the one slice cell.

    ``wiring`` is {(row, side): {local name: netlist net}}. One cell serves every (row, side), so it
    refuses a netlist the cell cannot carry: ports tied in one slice and not in another, a strip
    column whose net changes from row to row (the column takes row 0's), or a slice-internal net
    that another slice also uses.
    """
    # Ports that carry one net are one node of the slice; every slice must agree on which do.
    groups = {}
    for port, net in wiring[0, 0].items():
        groups.setdefault(net, []).append(port)
    node = {port: ports[0] for ports in groups.values() for port in ports}
    for key, nets in wiring.items():
        if len(set(nets.values())) != len(groups) or \
                any(nets[p] != nets[first] for p, first in node.items()):
            raise ValueError(f"slice {key} is not wired like slice (0, 0)")
    common = sorted({node[f"pd.{p}"] for p in STRIP_PD_PORTS}
                    | {node[f"wd0.{p}"] for p in ("VDD", "VSS", "VPP", "CAS")})
    for (row, side), nets in wiring.items():
        for port in common:
            if nets[port] != wiring[0, side][port]:
                raise ValueError(f"slice {(row, side)}: strip column {port} is {nets[port]}, "
                                 f"not {wiring[0, side][port]} as in row 0")
    rowsel = node["pd.ROWSEL"]
    leaves = set(common) | {rowsel} | {node.get(f"wd{k}.{p}", f"wd{k}.{p}")
                                       for k in range(4) for p in ("WL", "PL")}
    users = Counter(net for nets in wiring.values() for net in set(nets.values()))
    for key, nets in wiring.items():
        for port, net in nets.items():
            if node[port] not in leaves and users[net] > 1:
                raise ValueError(f"slice {key}: {port} stays inside the slice, but other slices use {net}")
    return node, common, rowsel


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

    def devices(self, name):
        """The drawn items of one block, each wired with the nets of its card."""
        items, bars = [], {False: [], True: []}
        for inst, nodes, model, p in flatten(self.netlists, name):
            if model in self.netlists:
                child = self.block(model)
                items.append(child.renamed(dict(zip(self.netlists[model][0], nodes))))
            elif model.endswith("fet_06v0"):
                length, width = um(p["L"]), um(p["W"])
                if model == "nfet_06v0" and nodes[3] != "VSS":
                    raise ValueError(f"{name}/{inst}: an nfet_06v0 body off VSS needs a well")
                halves = 2 if model == "nfet_06v0" and width > FOLD_WIDTH else 1
                leaf = self.leaf((model, length, width / halves),
                                 lambda: mos(self.draw, model, length, width / halves))
                items += [leaf.renamed(dict(zip("DGSB", nodes))) for _ in range(halves)]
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
            group.sort(key=lambda g: (-g[1][0], g[1][1]))
            # long and short bars stack apart, so a short bar does not take a long one's width
            stacks = [[g for g in group if g[1][0] >= 64.0], [g for g in group if g[1][0] < 64.0]]
            for part in (run[k:k + MAX_STACK] for run in stacks for k in range(0, len(run), MAX_STACK)):
                sizes = tuple(size for _, size in part)
                leaf = self.leaf(("res", high) + sizes, lambda: resistors(
                    self.draw, f"res_{'hi' if high else 'lo'}_{len(self.leaves)}", list(sizes), high))
                mapping = {"C": "VDD" if high else "VSS"}
                for i, (nodes, _) in enumerate(part):
                    mapping[f"A{i}"], mapping[f"B{i}"] = nodes[0], nodes[1]
                items.append(leaf.renamed(mapping))
        return items

    def note(self, name, width, height):
        self.report[name] = {"width_um": round(width, 3), "height_um": round(height, 3),
                             "area_um2": round(width * height, 1)}

    def block(self, name):
        """A routed block cell: the smallest of a ladder of row widths that keeps the height limit."""
        if name in self.blocks:
            return self.blocks[name]
        items = self.devices(name)
        if name not in NETLIST_ORDER:
            items.sort(key=lambda i: -math.ceil((i.box[3] - i.box[1]) / 6.0))
        ports = self.netlists[name][0]
        widest = max(i.box[2] - i.box[0] for i in items)
        area = sum((i.box[2] - i.box[0] + i.gap) * (i.box[3] - i.box[1] + 4.0) for i in items)
        if name == "compact_bl_driver":
            # Devices stacked into one narrow item under one channel: no Metal4 trunk and no track long
            # enough for a bridge, so the array's bit-line columns can pass over it.
            cell, pins, width, height = place(self.draw, f"{name}_devices", items, BL_DRIVER_DECKS, by_width=True)
            items = [Item(cell, [0.0, 0.0, width, height + 0.5], pins, 1.8)]
            limits, widest = [width], width
        else:
            limits = [max(widest, math.sqrt(area) * f) for f in (0.8, 1.3, 1.7, 2.2, 2.8, 3.5, 4.5, 6.0, 8.0)]
        best = None
        for limit in limits:
            trial = route(self.draw, name, items, ports, limit)
            w, h = trial.box[2] - trial.box[0], trial.box[3] - trial.box[1]
            score = (h > BLOCK_HEIGHT.get(name, BLOCK_HEIGHT_MAX), w * h)
            if best is None or score < best[0]:
                best = (score, limit)
            self.layout.delete_cell(trial.cell.cell_index())
        block = route(self.draw, name, items, ports, best[1])
        if name == "compact_bl_driver" and not db.Region(block.cell.begin_shapes_rec(self.draw.layer(M4))).is_empty():
            raise ValueError("compact_bl_driver uses Metal4, which the bit-line columns cross")
        self.blocks[name] = block
        self.note(name, block.box[2] - block.box[0], block.box[3] - block.box[1])
        return block

    # --- the row slices ---------------------------------------------------------------------------
    def slice_nets(self, row, side, cards):
        """{local name: netlist net} of the predecoder and the four drivers of one row and side."""
        nets = {}
        parts = [("pd", "compact_predecoder", f"Xpd_{row}_{side}")]
        parts += [(f"wd{k}", "compact_word_driver", f"Xwd_{row}_{4 * side + k}") for k in range(4)]
        for tag, model, inst in parts:
            nodes, found = cards.pop(inst)
            if found != model:
                raise ValueError(f"{inst}: expected {model}, found {found}")
            nets.update({f"{tag}.{port}": net for port, net in zip(self.netlists[model][0], nodes)})
        return nets

    def row_slice(self, cards):
        """The one slice cell and, per (row, side), the netlist net of each of its external nets.

        West to east: the predecoder, the drivers of the side's four groups, and the jogs that
        bring WL and PL to their interface pins. The east side places the same cell mirrored.
        """
        wiring = {(r, side): self.slice_nets(r, side, cards) for r in range(ROWS) for side in (0, 1)}
        node, common, rowsel = slice_plan(wiring)

        def inside(tag, net):
            return node.get(f"{tag}.{net}", f"{tag}.{net}")

        pd_items = self.devices("compact_predecoder")
        wd_items = self.devices("compact_word_driver")
        parts = {}
        for name, items, limit, by_width in (("compact_predecoder", pd_items, SLICE_HEIGHT_MAX, False),
                                             ("compact_word_driver", wd_items, SLICE_HEIGHT_MAX, True)):
            cell, pins, width, top = place(self.draw, name, items, limit, by_width, lift_high=True)
            if top > SLICE_HEIGHT_MAX:
                raise ValueError(f"{name}: {top} um of devices in a {ROW_PITCH} um row")
            parts[name] = (cell, pins, width)
            self.note(name, width, top - COLUMN_LOW)
        slice_cell = self.layout.create_cell("compact_row_slice")
        nets, x = {}, 0.0
        for tag, name in [("pd", "compact_predecoder")] + [(f"wd{k}", "compact_word_driver") for k in range(4)]:
            cell, pins, width = parts[name]
            slice_cell.insert(db.CellInstArray(cell.cell_index(), db.Trans(round(x * 1000), 0)))
            for net, px, py in pins:
                nets.setdefault(inside(tag, net), []).append((round(px + x, 3), py))
            x = round(x + width + 4.0, 3)
        jogs = []           # (net, x, pin y)
        for k in range(4):
            for n, (port, pin_y) in enumerate((("WL", round(WL_Y - IFACE_STEP * k, 3)),
                                               ("PL", round(PL_Y + IFACE_STEP * k, 3)))):
                net, jx = inside(f"wd{k}", port), round(x + PITCH * (2 * k + n), 3)
                nets[net].append((jx, pin_y))
                jogs.append((net, jx, pin_y, port, k))
        edge = round(x + PITCH * 7 + 1.0, 3)
        # Common nets leave west to the strip's Metal2 columns; ROWSEL's column differs per row.
        rail = {n: wiring[0, 0][n] for n in common if wiring[0, 0][n] in ("VDD", "VSS", "VPP")}
        columns = [n for n in common if n not in rail]
        first = -1.5 - PITCH * ROWS
        column_x = {n: round(first - PITCH * i, 3) for i, n in enumerate(columns)}
        west = min(column_x.values())
        for net, gap in (("VSS", 1.0), ("VDD", 1.0), ("VPP", VPP_STRIP_GAP)):
            local = next(n for n, found in rail.items() if found == net)
            column_x[local] = round(west - gap - STRIP_WIDTH[net] / 2, 3)
            west = column_x[local] - STRIP_WIDTH[net] / 2
        spec = {}
        for net, pins in nets.items():
            drops = [column_x[net]] if net in column_x else []
            xs = [px for px, _ in pins] + drops + ([round(-1.5 - PITCH * (ROWS - 1), 3)] if net == rowsel else [])
            if len(pins) < 2 and not drops and net != rowsel:
                continue
            spec[net] = (pins, drops, (min(xs), max(xs)))
        obstacles = {}
        for layer in (M3, M4):
            found = db.Region(slice_cell.begin_shapes_rec(self.draw.layer(layer))).merged()
            obstacles[layer] = [(b.left / 1000, b.bottom / 1000, b.right / 1000, b.top / 1000)
                                for b in (polygon.bbox() for polygon in found.each())]
        local = {found: n for n, found in rail.items()}
        track = wire_tracks(self.draw, slice_cell, spec, {net for net, *_ in jogs}, obstacles,
                            prefer={local[n]: y for n, y in SLICE_TRACK_Y.items()},
                            widths={n: SLICE_TRACK_WIDTH for n in rail})
        # wider than one cut: the drop from each rail's strip column onto its track
        for net, found in rail.items():
            layer, ty = track[net]
            x, width = column_x[net], STRIP_WIDTH[found]
            self.draw.array(slice_cell, M2, V2, M3, x, ty, width)
            if layer == M4:
                self.draw.array(slice_cell, M3, V3, M4, x, ty, width)
        # Metal5 straps over the supply tracks, to the strip columns
        for found, (y0, y1) in SLICE_STRAP.items():
            net = local[found]
            x, width, ty = column_x[net], STRIP_WIDTH[found], track[net][1]
            end = max(px for px, _ in nets[net])
            self.draw.box(slice_cell, M5, x - width / 2, y0, end + PAD / 2, y1)
            self.draw.array(slice_cell, M4, V4, M5, x, ty, width)
            tap = x + width / 2 + 0.5
            while tap < end - 0.5:
                if all(abs(tap - px) >= 0.7 for px, _ in nets[net]):
                    self.draw.via(slice_cell, M4, V4, M5, tap, ty)
                    tap += TAP_PITCH
                else:
                    tap += 0.5
        for net, jx, pin_y, _, _ in jogs:
            self.draw.via(slice_cell, M2, V2, M3, jx, pin_y)
            self.draw.box(slice_cell, M3, jx - PAD / 2, pin_y - WIRE / 2, edge, pin_y + WIRE / 2)
        self.note("compact_row_slice", edge, ROW_PITCH)
        return {"cell": slice_cell, "edge": edge, "column_x": column_x, "rowsel": rowsel, "track": track,
                "wiring": wiring, "jogs": jogs, "rail": rail}

    # --- the whole periphery ----------------------------------------------------------------------
    def periphery(self):
        ports = self.netlists[TOP][0]
        cards = {inst: (nodes, model) for inst, nodes, model, _ in flatten(self.netlists, TOP)}
        sl = self.row_slice(cards)
        draw, top = self.draw, self.layout.create_cell(TOP)
        edge = sl["edge"]
        west_x = round(WEST_EDGE - edge, 3)      # the slice origin, west side
        east_x = round(EAST_EDGE + edge, 3)      # and east side, where it is mirrored
        place_x = {0: lambda x: round(west_x + x, 3), 1: lambda x: round(east_x - x, 3)}

        # the south block: everything that is not in a row
        rest = []
        for inst, (nodes, model) in cards.items():
            if model not in self.netlists:
                raise ValueError(f"{inst}: a device at the top level has no place")
            child = self.block(model)
            rest.append((inst, child.renamed(dict(zip(self.netlists[model][0], nodes)))))
        # Bit-line drivers go by bit, then by group: a row then holds few bits, so it carries few
        # BITSEL and SIN nets and its channel needs fewer tracks.
        rest.sort(key=lambda i: (i[0].startswith("Xbl_"), bl_order(int(i[0][4:])) if i[0].startswith("Xbl_") else 0))
        rest.sort(key=lambda i: cards[i[0]][1] != "compact_cas")    # beside the VPP column that feeds it
        items = [item for _, item in rest]

        bl_x = {f"BL_{g * BITS + b}": round(BL_X0 + g * WORD_PITCH + b * COLUMN_PITCH, 3)
                for g in range(GROUPS) for b in range(BITS)}
        strip = {}                               # net -> [absolute x of its strip columns]
        for side in (0, 1):
            for local, x in sl["column_x"].items():
                strip.setdefault(sl["wiring"][0, side][local], []).append(place_x[side](x))
        vpp_x = strip.pop("VPP")
        rowsel_x = {}
        for (r, side), wiring in sl["wiring"].items():
            x = place_x[side](round(-1.5 - PITCH * r, 3))
            rowsel_x.setdefault(wiring[sl["rowsel"]], []).append((r, side, x))
        x_off = round(west_x + 1.0 + MARGIN_TRUNKS, 3)
        fixed = {net: [x] for net, x in bl_x.items()}
        fixed.update(strip)
        fixed["VPP"] = vpp_x[:1]        # the cascode bias taps VPP: up to the west strip's column
        fixed.update({net: [x for _, _, x in found] for net, found in rowsel_x.items()})
        fixed = {net: [round(x - x_off, 3) for x in xs] for net, xs in fixed.items()}
        south_ports = [p for p in ports if not (p.startswith(("WL_", "PL_", "BL_")) or p in ("VB", "VPP")
                                                or p in fixed)]
        south = route(draw, "compact_south", items, south_ports, round(east_x - x_off - 5.0, 3),
                      fixed=fixed, south=True)
        # its own trunk columns must stay clear of the west strip's columns
        if x_off + south.local_west < west_x:
            raise ValueError(f"the south block's trunk columns need {-south.local_west} um")
        height = south.box[3]
        y_off = round(SOUTH_TOP - height, 3)
        top.insert(db.CellInstArray(south.cell.cell_index(), db.Trans(round(x_off * 1000), round(y_off * 1000))))
        self.note("compact_south", south.box[2] - south.box[0], south.box[3] - south.box[1])

        bus_y = round(y_off + south.box[1] - 4.0 - VPP_BUS_WIDTH / 2, 3)   # the VPP bus, under the south block
        # the logic pins' edge: the access area above it still clears the bus by VPP_SPACING
        bottom = round(bus_y - VPP_BUS_WIDTH / 2 - VPP_SPACING - PIN_ACCESS - 0.5, 3)
        rows_top = round(ROWS * ROW_PITCH, 3)

        def column(x, y0, y1, width=WIRE):
            draw.box(top, M2, x - width / 2, y0 - WIRE / 2, x + width / 2, y1 + WIRE / 2)

        # row slices, their interface pins and the strips
        for (r, side), wiring in sl["wiring"].items():
            y = round(r * ROW_PITCH, 3)
            trans = db.DTrans(db.DTrans.R0, west_x, y) if side == 0 else db.DTrans(db.DTrans.M90, east_x, y)
            top.insert(db.DCellInstArray(sl["cell"].cell_index(), trans))
            for net, _, pin_y, port, k in sl["jogs"]:
                name = wiring[net]
                if name != f"{port}_{r}_{4 * side + k}":
                    raise ValueError(f"row {r} side {side}: {port} of driver {k} is {name}")
                draw.label(top, M3, name, place_x[side](edge), round(y + pin_y, 3))
        for net, found in rowsel_x.items():
            for r, side, x in found:
                layer, ty = sl["track"][sl["rowsel"]]
                ty = round(r * ROW_PITCH + ty, 3)
                draw.via(top, M2, V2, M3, x, ty)
                if layer == M4:
                    draw.via(top, M3, V3, M4, x, ty)
                column(x, SOUTH_TOP, ty)
        low_track = {net: sl["track"][local][1] for side in (0, 1)
                     for local, net in sl["wiring"][0, side].items() if local in sl["track"]}
        for net, xs in strip.items():
            reach = round((ROWS - 1) * ROW_PITCH + low_track[net], 3)
            for x in xs:
                column(x, SOUTH_TOP, rows_top if net in ("VDD", "VSS") else reach, STRIP_WIDTH.get(net, WIRE))
        for net in ("VDD", "VSS"):
            draw.label(top, M2, net, min(strip[net]), rows_top)
        # VPP: a column in each strip, joined by a Metal3 bus, and its pin on the west edge
        vpp_reach = round((ROWS - 1) * ROW_PITCH + low_track["VPP"], 3)
        for x in vpp_x:
            column(x, bus_y, vpp_reach, STRIP_WIDTH["VPP"])
            draw.array(top, M2, V2, M3, x, bus_y, STRIP_WIDTH["VPP"], VPP_BUS_WIDTH)
        west_edge = round(min(vpp_x) - STRIP_WIDTH["VPP"] / 2 - 1.0, 3)
        draw.box(top, M3, west_edge, bus_y - VPP_BUS_WIDTH / 2, max(vpp_x) + STRIP_WIDTH["VPP"] / 2,
                 bus_y + VPP_BUS_WIDTH / 2)
        draw.label(top, M3, "VPP", west_edge, bus_y)
        # logic pins: straight down past the bus to the south edge
        for net, cx, _ in south.pins:
            if net not in fixed:
                x = round(x_off + cx, 3)
                column(x, bottom + WIRE / 2, y_off + south.box[1])
                draw.label(top, M2, net, x, bottom)
        # the array's south edge: bit lines and the substrate return, by abutment
        for net, x in list(bl_x.items()) + [("VB", VB_X)]:
            draw.box(top, M2, x - WIRE / 2, SOUTH_TOP - 0.3, x + WIRE / 2, BL_Y + 0.2)
            draw.label(top, M2, net, x, BL_Y)

        # Dualgate over each region of devices; the array between them is not covered.
        boxes = [(west_x - 1.0, -1.6, WEST_EDGE - 1.0, rows_top + 1.6),
                 (EAST_EDGE + 1.0, -1.6, east_x + 1.0, rows_top + 1.6),
                 (x_off - 1.0, y_off + south.box[1] - 1.0, x_off + south.box[2] + 1.0, SOUTH_TOP + 1.0)]
        gate = db.Region()
        for b in boxes:
            gate.insert(db.Box(*(round(v * 1000) for v in b)))
        markers = db.Region(top.begin_shapes_rec(draw.layer(LDMOS_XTOR)))
        gate = gate.merged() - markers.merged().sized(600)
        top.shapes(draw.layer(DUALGATE)).insert(gate)
        self.note(TOP, top.dbbox().width(), top.dbbox().height())
        return top


def build(top=TOP):
    netlists = read_netlists()
    builder = Builder(netlists)
    if top == TOP:
        builder.periphery()
        return builder, netlists
    block = builder.block(top)
    for net, x, y in block.pins:
        builder.draw.label(block.cell, M2, net, x, y)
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
