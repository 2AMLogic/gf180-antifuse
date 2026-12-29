# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13", "numpy==2.3.5", "scipy==1.16.3"]
# ///
"""Verify the periphery's VDD, VSS and VPP distribution on the emitted stream (issue #996).

    layout/compact_macro_periphery/supply.py [--check]

Writes ``supply.json`` beside this file; ``--check`` compares instead. The exit
status is 1 if any rail is over a budget or a current limit.

Each rail's Metal2 to Metal5 shapes are read from ``compact_periphery.gds.gz``
and turned into a resistor network: every drawn box is a wire along its longer
side (sheet resistance x length / width), boxes of one layer that overlap are
joined, and every via cut is one resistor. Current leaves the rail at its Via1
cuts, which are the device terminals, and enters at its labelled pin. A block's
current is spread evenly over its own cuts, and one device's peak current is
drawn again at the block's worst cut (the narrow necks: a single via stack and
0.3 um wire). A selected row slice and a selected bit-line driver are small
enough that their whole current is drawn at their worst cut. All loads of a
mode are drawn at once. The record also gives each block's resistance from the
pin to its worst cut.

Not in the network: Metal1 and contacts inside a device (below the Via1 cut),
the resistance of the pin's external connection, and the substrate, which is a
further VSS path that is not relied on.

No record holds a VDD or VSS current, so those loads are a bound computed here
from the committed netlists, not a simulation: every gate of a block charges
once per operation, the fast gates (L <= 1 um) within one 5 ns edge, plus the
resistor-limited static paths of the sense bank and the inhibited bit-line
drivers. VPP uses the whole-macro figures of record
20261228-125128-7697d83 section 4. The assumptions are in ``supply.json``.
"""
from __future__ import annotations

import argparse
import functools
import gzip
import hashlib
import json
import math
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

import klayout.db as db
import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.sparse.linalg import splu

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GDS = HERE / "compact_periphery.gds.gz"
NETLISTS = ROOT / "design" / "netlists"
TOP = "compact_periphery"
ROWS, BITS, ROW_PITCH = 64, 22, 25.3
METALS = {"m1": (34, 0), "v1": (35, 0), "m2": (36, 0), "v2": (38, 0), "m3": (42, 0), "v3": (40, 0),
          "m4": (46, 0), "v4": (41, 0), "m5": (81, 0)}
WIRES = ("m2", "m3", "m4", "m5")
VIAS = {"v2": ("m2", "m3"), "v3": ("m3", "m4"), "v4": ("m4", "m5")}
FUSETOP = (75, 0)

# --- process figures: open_pdks gf180mcuD technology LEF (libs.ref/gf180mcu_fd_sc_mcu7t5v0/techlef) ---
# Sheet and via resistance are the __max corner's; the LEF gives no temperature, so they are taken as
# 25 C values and metal is raised to 125 C with an assumed aluminium coefficient of 0.0035 /K.
T_FACTOR = 1 + 0.0035 * 100
R_SHEET = {"m2": 0.104 * T_FACTOR, "m3": 0.104 * T_FACTOR, "m4": 0.104 * T_FACTOR, "m5": 0.070 * T_FACTOR}
R_VIA = 15.0                                  # ohm per cut
# Current limits. The LEF states no rating temperature. An assumed 0.6 derating to 125 C (Black's law,
# Ea = 0.8 eV, n = 2, from a 110 C rating) is applied to every one.
EM_DERATE = 0.6
J_DC = {"m2": 0.67, "m3": 0.67, "m4": 0.67, "m5": 1.5}      # mA/um of width, sustained
J_AC = {"m2": 1.0, "m3": 1.0, "m4": 1.0, "m5": 2.2}         # mA/um of width, held against the peak
# A cut's figure (DC 0.18, AC 0.28) is read as mA per cut, which agrees with the wire it lands on
# (0.67 mA/um x 0.26 um = 0.17 mA). LEF's own unit for a cut layer is per um2, 15 times lower; under that
# reading the single via under any 1 mA device would fail, so it is not used. #931 should confirm.
I_VIA_DC, I_VIA_AC = 0.18, 0.28                              # mA per cut
# Metal4 to Metal5 capacitance: gf180mcuD.tech (magic), the largest of its three corners: plate, and the
# fringe from a Metal4 edge up to Metal5.
C_M45_AF_UM2, C_M45_FRINGE_AF_UM = 46.417, 38.202
VPP_RAMP_S = 2.5e-6                          # the bench's VPP ramp, 0 to VPP_MAX
# --- budgets -----------------------------------------------------------------------------------------
# VDD: the proposed range is 3.0 to 3.6 V (organization record). VDD drop plus VSS rise at the envelope
# peak stays under 150 mV, 5 % of the minimum, and 30 mV sustained each. VPP: the bench requires the
# plate within 0.7 V of VPP; the wiring takes at most 100 mV of that.
BUDGET_MV = {"VDD": {"peak": 75.0, "sustained": 30.0}, "VSS": {"peak": 75.0, "sustained": 30.0},
             "VPP": {"peak": 100.0, "sustained": 50.0}}

# --- loads -------------------------------------------------------------------------------------------
MARGIN = 1.25               # on the record's VPP figures: five ss 85 C corners are incomplete
# VPP, uA, record 20261228-125128-7697d83 section 4 (whole macro, the 509 unselected drivers copied).
VPP_PEAK_UA, VPP_PULSE_UA, VPP_IDLE_UA = 472.0, 120.0, 9.9
VPP_MAX, R_CAS_DIVIDER = 8.75, 1.2e6          # V; compact_cas: four 300 um bars
# one word driver takes at most what its resistors pass: VPP over 240 kohm and over 120 kohm
DRIVER_MA = {"peak": 0.15, "sustained": 0.11}
# --- the VDD bound -----------------------------------------------------------------------------------
C_GATE_FF_UM2 = 2.6         # 6 V oxide, fF/um2 with overlap (tox 15.2 nm nominal)
CAP_FACTOR = 2.0            # wire and junction capacitance, taken as much again as the gates
C_WIRE_FF_UM = 0.25         # fF/um of broadcast wire
VDD_MAX, OPERATION_S, EDGE_S = 3.6, 1.9e-6, 5e-9   # 1.9 us: the fastest read of the record
FAST_L_UM = 1.0             # longer devices (slew stages, mirrors) move over microseconds
BUS_DRIVER_MA = 1.5         # a broadcast net's driver (cm_inv) in saturation
DRIVERS_AT_ONCE = 7         # PSEL, PREL, RPOR, PINH, RDG and one GSEL per block
DEVICE_MA = 1.5             # the peak of one device behind a single via stack
# static, per column of the selected word while reading: at most 100 uA of cell current (1 V across a
# 10 kohm filament) and the same again in the mirror; the reference's VCLAMP divider and mirrors
SENSE_COLUMN_MA, SENSE_REFERENCE_MA = 0.2, 0.03
# an inhibited bit line's divider, 16 and 64 kohm between VDD and VSS; its peak is the 16 kohm alone
BL_STATIC_MA, BL_PEAK_MA = VDD_MAX / 80.0, VDD_MAX / 16.0
BROADCAST = ("PSEL", "PREL", "RDG", "RPOR", "PINH") + tuple(f"GSEL_{g}" for g in range(8))
RAMP_S = 2e-6               # the bench's VDD ramp


PLATE_MIN, PLATE_MAX = 1500, 10000     # dbu: a box this wide and no longer than this is one node


def require(condition, message):
    if not condition:
        raise ValueError(message)


# --- loads -------------------------------------------------------------------------------------------
@functools.lru_cache(maxsize=None)
def netlist_cards(name):
    text = (NETLISTS / f"{name}.spice").read_text().replace("\n+", " ")
    ports, cards = [], []
    for line in text.splitlines():
        words = line.split()
        if not words or words[0].startswith("*"):
            continue
        if words[0] == ".subckt":
            ports = words[2:]
        elif words[0].startswith("X"):
            cards.append(words)
    return ports, cards


@functools.lru_cache(maxsize=None)
def is_subcircuit(word):
    return (NETLISTS / f"{word}.spice").is_file()


def gate_area(name, nets, wanted, total, path=""):
    """Gate area in um2 on the ``wanted`` nets; ``total`` gets [all, fast] under this instance.

    ``nets`` names the subcircuit's ports as the caller knows them. A net internal to a subcircuit at
    ``path`` is ``path`` plus its name, so the top cell's internal nets keep their own names all the way down.
    """
    ports, cards = netlist_cards(name)
    wiring = dict(zip(ports, nets))
    found = 0.0
    for words in cards:
        model_at = next((i for i, w in enumerate(words) if is_subcircuit(w)), None)
        if model_at is not None:
            child = [wiring.get(n, path + n) for n in words[1:model_at]]
            found += gate_area(words[model_at], child, wanted, total, f"{path}{words[0]}.")
            continue
        if not any("fet_" in w for w in words):
            continue
        params = dict(w.split("=", 1) for w in words if "=" in w and not w.startswith("'"))
        width, length = float(params["W"].rstrip("u")), float(params["L"].rstrip("u"))
        total[0] += width * length
        total[1] += width * length if length <= FAST_L_UM else 0.0
        if wiring.get(words[2], path + words[2]) in wanted:
            found += width * length
    return found


def block_switching(name):
    """(peak, sustained) mA of one block's own gates."""
    total = [0.0, 0.0]
    gate_area(name, netlist_cards(name)[0], set(), total)
    charge = [a * C_GATE_FF_UM2 * CAP_FACTOR * 1e-15 * VDD_MAX for a in total]
    return {"peak": charge[1] / EDGE_S * 1e3, "sustained": charge[0] / OPERATION_S * 1e3}


def omitted_switching(width_um, height_um):
    """Peak and mean current in mA of the broadcast nets, and of a whole-macro VDD ramp."""
    ports, _ = netlist_cards(TOP)
    total = [0.0, 0.0]
    on_broadcast = gate_area(TOP, ports, set(BROADCAST), total)
    # a net-name search that finds nothing is a bug in the search, never a finding
    require(on_broadcast > 0, "no gate found on any broadcast net")
    # each broadcast net runs up both strips and across the south block
    wire = len(BROADCAST) * (2 * height_um + width_um)
    charge = (on_broadcast * C_GATE_FF_UM2 + wire * C_WIRE_FF_UM) * 1e-15 * VDD_MAX
    ramp = total[0] * C_GATE_FF_UM2 * CAP_FACTOR * 1e-15 * VDD_MAX / RAMP_S
    return {"broadcast_gate_area_um2": round(on_broadcast, 1), "all_gate_area_um2": round(total[0], 1),
            "broadcast_wire_um": round(wire, 1), "broadcast_charge_pc": round(charge * 1e12, 1),
            "broadcast_peak_ma": DRIVERS_AT_ONCE * BUS_DRIVER_MA,
            "broadcast_sustained_ma": round(charge / OPERATION_S * 1e3, 4),
            "vdd_ramp_ma": round(ramp * 1e3, 4)}


def strap_overlap(nets):
    """The plate capacitance the VSS straps add to VPP (Metal5 over Metal4), and its ramp current."""
    overlap = (nets["VPP"]["m4"] & nets["VSS"]["m5"]).merged()
    area, edge = overlap.area() / 1e6, sum(p.perimeter() for p in overlap.each()) / 1e3
    require(area > 0, "no VSS Metal5 over VPP Metal4: the overlap search is broken or the straps moved")
    # every edge of the overlap is charged a fringe: an upper bound
    farad = (area * C_M45_AF_UM2 + edge * C_M45_FRINGE_AF_UM) * 1e-18
    return {"area_um2": round(area, 1), "perimeter_um": round(edge, 1), "capacitance_pf": round(farad * 1e12, 2),
            "ramp_ma": round(farad * VPP_MAX / VPP_RAMP_S * 1e3, 4)}


def load_groups(omitted):
    """{rail: {kind: {"peak": mA, "sustained": mA}}}: the current of one load group of each kind."""
    def add(*parts):
        return {k: sum(p[k] for p in parts) for k in ("peak", "sustained")}

    def fixed(peak, sustained):
        return {"peak": peak, "sustained": sustained}

    broadcast = fixed(omitted["broadcast_peak_ma"], omitted["broadcast_sustained_ma"])
    static = BITS * SENSE_COLUMN_MA + SENSE_REFERENCE_MA
    driver = block_switching("compact_word_driver")
    predecoder = block_switching("compact_predecoder")
    vdd = {
        "control": add(block_switching("compact_control"), broadcast),   # control drives the broadcast nets
        "decode": block_switching("compact_decode"),
        "sense": add(block_switching("compact_sense"), fixed(static, static)),
        # one selected row: its predecoder on each side and one word driver
        "slice": add(predecoder, predecoder, driver),
        "bl": add(block_switching("compact_bl_driver"), fixed(BL_PEAK_MA, BL_STATIC_MA)),   # each of 22
    }
    cas = VPP_MAX / R_CAS_DIVIDER * 1e3
    peak = VPP_PEAK_UA * 1e-3 * MARGIN
    vpp = {"cas": fixed(peak, cas), "slice": dict(DRIVER_MA),
           # what the pulse draws beyond the two: the unselected drivers, spread over every slice
           "rest": fixed(0.0, max(VPP_PULSE_UA * 1e-3 * MARGIN - cas - DRIVER_MA["sustained"], 0.0))}
    # VSS returns what VDD and VPP deliver.
    vss = {k: dict(v) for k, v in vdd.items()}
    vss["cas"] = fixed(peak, cas)
    vss["slice"] = add(vdd["slice"], DRIVER_MA)
    return {"VDD": vdd, "VSS": vss, "VPP": vpp}


# --- geometry ----------------------------------------------------------------------------------------
def read_layout():
    layout = db.Layout()
    with tempfile.TemporaryDirectory() as tmp:
        raw = Path(tmp) / "in.gds"
        raw.write_bytes(gzip.decompress(GDS.read_bytes()))
        layout.read(str(raw))
    return layout


def placements(layout):
    """{kind: [boxes]} of the south block's cells, in top coordinates."""
    top = layout.cell(TOP)
    south = next(i for i in top.each_inst() if layout.cell(i.cell_index).name.startswith("compact_south"))
    kinds = {"compact_control": "control", "compact_decode": "decode", "compact_sense": "sense",
             "compact_cas": "cas", "compact_bl_driver": "bl"}
    out = defaultdict(list)
    for inst in layout.cell(south.cell_index).each_inst():
        cell = layout.cell(inst.cell_index)
        out[kinds[cell.name.split("$")[0]]].append(south.dtrans * inst.dbbox())
    return out, south.dbbox().top


def extract_nets(layout):
    """{rail: {layer: Region}} of the metal net under each supply label."""
    layout.flatten(layout.top_cell().cell_index(), -1, True)
    top = layout.top_cell()
    l2n = db.LayoutToNetlist(db.RecursiveShapeIterator(layout, top, []))
    regions = {name: l2n.make_polygon_layer(layout.layer(*spec), name) for name, spec in METALS.items()}
    plate = l2n.make_polygon_layer(layout.layer(*FUSETOP), "fusetop")
    on_plate = regions["v4"] & plate
    regions["v4"] = regions["v4"] - plate
    l2n.register(regions["v4"], "v4_to_m4")
    l2n.register(on_plate, "v4_to_fusetop")
    for region in list(regions.values()) + [plate, on_plate]:
        l2n.connect(region)
    order = list(METALS)
    for lower, upper in zip(order, order[1:]):
        l2n.connect(regions[lower], regions[upper])
    l2n.connect(plate, on_plate)
    l2n.connect(on_plate, regions["m5"])
    l2n.extract_netlist()
    pins = {}
    for name in ("m2", "m3"):
        for shape in top.shapes(layout.layer(METALS[name][0], 10)).each():
            if shape.is_text() and shape.text.string in ("VDD", "VSS", "VPP"):
                pins[shape.text.string] = (name, shape.text.x, shape.text.y)
    require(sorted(pins) == ["VDD", "VPP", "VSS"], f"supply pins {sorted(pins)}")
    out = {}
    for rail, (name, x, y) in pins.items():
        net = l2n.probe_net(regions[name], db.Point(x, y))
        require(net is not None, f"no metal at the {rail} pin")
        out[rail] = {layer: l2n.shapes_of_net(net, regions[layer], True).merged() for layer in METALS}
    rails = {l2n.probe_net(regions[name], db.Point(x, y)).cluster_id: rail for rail, (name, x, y) in pins.items()}
    require(len(rails) == 3, "two supply rails are one net")
    for name in ("m1", "m2", "m3"):
        for shape in top.shapes(layout.layer(METALS[name][0], 10)).each():
            if shape.is_text() and shape.text.string not in pins:
                net = l2n.probe_net(regions[name], db.Point(shape.text.x, shape.text.y))
                require(net is None or net.cluster_id not in rails,
                        f"{shape.text.string} is shorted to {rails.get(net.cluster_id) if net else None}")
    return out, pins


def drawn_boxes(layout, spec):
    """Every drawn box of a layer of the flattened top cell, as (x0, y0, x1, y1) in dbu."""
    out = []
    for shape in layout.top_cell().shapes(layout.layer(*spec)).each():
        if shape.is_box() or shape.is_polygon() or shape.is_path():
            box = shape.bbox()
            out.append((box.left, box.bottom, box.right, box.top))
    return out


class Buckets:
    """Boxes by the grid squares they cover, for point and overlap queries."""

    def __init__(self, boxes, step=20000):
        self.boxes, self.step = boxes, step
        self.grid = defaultdict(list)
        for i, (x0, y0, x1, y1) in enumerate(boxes):
            for gx in range(x0 // step, x1 // step + 1):
                for gy in range(y0 // step, y1 // step + 1):
                    self.grid[gx, gy].append(i)

    def at(self, x, y):
        return [i for i in self.grid.get((x // self.step, y // self.step), ())
                if self.boxes[i][0] <= x <= self.boxes[i][2] and self.boxes[i][1] <= y <= self.boxes[i][3]]

    def overlaps(self):
        seen = set()
        for members in self.grid.values():
            for n, i in enumerate(members):
                a = self.boxes[i]
                for j in members[n + 1:]:
                    b = self.boxes[j]
                    if (i, j) not in seen and a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]:
                        seen.add((i, j))
                        yield i, j


class Network:
    """The resistor network of one rail."""

    def __init__(self, boxes, regions, pin):
        """``boxes`` {layer: drawn boxes of the whole stream}; ``regions`` the rail's own metal."""
        parent = []

        def new():
            parent.append(len(parent))
            return len(parent) - 1

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        wires, marks = {}, {}
        for layer in WIRES:
            mine = db.Region()
            mine += regions[layer]
            inside = Buckets([(b.left, b.bottom, b.right, b.top)
                              for b in (p.bbox() for p in mine.decompose_trapezoids_to_region().each())])
            keep = [b for b in boxes[layer] if inside.at((b[0] + b[2]) // 2, (b[1] + b[3]) // 2)]
            wires[layer] = Buckets(keep)
            marks[layer] = [dict() for _ in keep]        # {position along the wire: node}

        where = []               # the position of every node, um

        def node(layer, i, x, y):
            x0, y0, x1, y1 = wires[layer].boxes[i]
            position = x if x1 - x0 >= y1 - y0 else y
            # a via-array landing (both sides wide, short) is a plate, not a wire: one node
            if min(x1 - x0, y1 - y0) >= PLATE_MIN and max(x1 - x0, y1 - y0) <= PLATE_MAX:
                position = 0
            if position not in marks[layer][i]:
                marks[layer][i][position] = new()
                where.append((x / 1000, y / 1000))
            return marks[layer][i][position]

        for layer in WIRES:
            for i, j in wires[layer].overlaps():
                a, b = wires[layer].boxes[i], wires[layer].boxes[j]
                x = (max(a[0], b[0]) + min(a[2], b[2])) // 2
                y = (max(a[1], b[1]) + min(a[3], b[3])) // 2
                parent[find(node(layer, i, x, y))] = find(node(layer, j, x, y))

        def widest(layer, x, y):
            found = wires[layer].at(x, y)
            if not found:
                return None
            return max(found, key=lambda i: min(wires[layer].boxes[i][2] - wires[layer].boxes[i][0],
                                                wires[layer].boxes[i][3] - wires[layer].boxes[i][1]))

        def cuts(layer):
            return {((b.left + b.right) // 2, (b.bottom + b.top) // 2)
                    for b in (p.bbox() for p in regions[layer].each())}

        edges, kinds, vias = [], [], []
        for cut, (lower, upper) in VIAS.items():
            for x, y in cuts(cut):
                i, j = widest(lower, x, y), widest(upper, x, y)
                require(i is not None and j is not None, f"a {cut} cut at ({x}, {y}) has no wire")
                vias.append((node(lower, i, x, y), node(upper, j, x, y), cut))
        taps = []
        for x, y in cuts("v1"):
            i = widest("m2", x, y)
            require(i is not None, f"a v1 cut at ({x}, {y}) has no Metal2")
            taps.append((node("m2", i, x, y), x / 1000, y / 1000))
        name, px, py = pin
        source = node(name, widest(name, px, py), px, py)
        for layer in WIRES:
            for i, found in enumerate(marks[layer]):
                x0, y0, x1, y1 = wires[layer].boxes[i]
                width = min(x1 - x0, y1 - y0)
                ordered = sorted(found)
                for a, b in zip(ordered, ordered[1:]):
                    edges.append((found[a], found[b], R_SHEET[layer] * (b - a) / width))
                    kinds.append((layer, width / 1000))
        for a, b, cut in vias:
            edges.append((a, b, R_VIA))
            kinds.append((cut, None))
        roots = sorted({find(i) for i in range(len(parent))})
        index = {r: n for n, r in enumerate(roots)}
        of = [index[find(i)] for i in range(len(parent))]
        a = np.array([of[e[0]] for e in edges])
        b = np.array([of[e[1]] for e in edges])
        g = 1.0 / np.maximum(np.array([e[2] for e in edges]), 1e-6)
        self.size = len(roots)
        self.where = [where[r] for r in roots]
        matrix = coo_matrix((np.concatenate([g, g, -g, -g]),
                             (np.concatenate([a, b, a, b]), np.concatenate([a, b, b, a]))),
                            shape=(self.size, self.size)).tocsr()
        _, component = connected_components(matrix, directed=False)
        self.source = of[source]
        self.live = np.flatnonzero((component == component[self.source]) & (np.arange(self.size) != self.source))
        self.solver = splu(matrix[self.live][:, self.live].tocsc())
        reached = component == component[self.source]
        self.taps = [(of[n], x, y) for n, x, y in taps]
        floating = [(x, y) for n, x, y in self.taps if not reached[n]]
        require(not floating, f"{len(floating)} device taps are not joined to the pin in metal, e.g. {floating[:3]}")
        self.a, self.b, self.g, self.kinds = a, b, g, kinds
        self.segments = sum(k[1] is not None for k in kinds)
        self.cuts = len(vias)

    def solve(self, injection):
        """Node voltages (mV) for currents (mA) drawn at {node: mA}."""
        drawn = np.zeros(self.size)
        for n, value in injection.items():
            drawn[n] += value
        volts = np.zeros(self.size)
        volts[self.live] = self.solver.solve(drawn[self.live])
        return volts


def group_taps(network, south, south_top):
    """{(kind, index): [nodes]} of the rail's device taps."""
    found = defaultdict(list)
    boxes = Buckets([tuple(round(v * 1000) for v in (b.left, b.bottom, b.right, b.top))
                     for kind in south for b in south[kind]], 100000)
    names = [(kind, i) for kind in south for i in range(len(south[kind]))]
    for n, x, y in network.taps:
        if y > south_top:
            found["slice", (int(y // ROW_PITCH), int(x > 0))].append(n)
            continue
        inside = boxes.at(round(x * 1000), round(y * 1000))
        require(inside, f"a supply tap at ({x}, {y}) is in no block")
        found[names[inside[0]]].append(n)
    return found


def worst_tap(network, nodes):
    spread = defaultdict(float)
    for n in nodes:
        spread[n] += 1.0 / len(nodes)
    volts = network.solve(spread)
    return max(nodes, key=lambda n: volts[n])


def block_at(x, y, south, south_top):
    """The block a point (um) is in; "distribution" is the metal outside every block."""
    if y > south_top:
        return "slice"
    return next((kind for kind, boxes in south.items()
                 for b in boxes if b.left <= x <= b.right and b.bottom <= y <= b.top), "distribution")


def require_sizes(network, current, blocks, found):
    """Fold one mode's element currents (mA) into ``found`` {(block, layer, width): [mA, elements]}.

    Only elements over their DC limit are kept: the largest current and the most elements of any mode.
    """
    over = defaultdict(list)
    for n, (value, (layer, width)) in enumerate(zip(current, network.kinds)):
        limit = (I_VIA_DC if width is None else J_DC[layer] * width) * EM_DERATE
        if value > limit:
            over[blocks[n], layer, width].append(float(value))
    for key, values in over.items():
        entry = found.setdefault(key, [0.0, 0])
        entry[0], entry[1] = max(entry[0], max(values)), max(entry[1], len(values))


def required_sizes(found):
    """The width or the parallel cut count that would bring each element of ``found`` within its DC limit."""
    out = []
    for (block, layer, width), (value, elements) in sorted(found.items(), key=lambda i: (i[0][0], i[0][1], i[0][2] or 0)):
        entry = {"block": block, "layer": layer, "current_ma": round(value, 4), "elements_over": elements}
        if width is None:
            entry["required_cuts"] = math.ceil(value / (I_VIA_DC * EM_DERATE))
        else:
            entry.update(width_um=width, required_width_um=math.ceil(value / (J_DC[layer] * EM_DERATE) * 100) / 100)
        out.append(entry)
    return out


def analyse(network, loads, ramp_ma, south, south_top):
    """The worst drop, current density and via current of a rail over its modes."""
    found = group_taps(network, south, south_top)
    worst = {key: worst_tap(network, nodes) for key, nodes in found.items()}
    for kind in set(loads) - {"rest"}:
        require(any(k[0] == kind for k in found), f"no {kind} load reaches the rail")
    # the selected row: the one whose worst tap has the greatest resistance to the pin
    resistance = {key: network.solve({n: 1.0})[n] for key, n in worst.items() if key[0] == "slice"}
    row_key = max(resistance, key=resistance.get)
    # the selected word: the column group whose 22 drivers are furthest
    drivers = sorted((k for k in found if k[0] == "bl"), key=lambda k: south["bl"][k[1]].left)
    bl_resistance = {key: network.solve({worst[key]: 1.0})[worst[key]] for key in drivers}
    selected_bl = sorted(bl_resistance, key=bl_resistance.get)[-BITS:]
    south_keys = {k: [(k, 0)] for k in ("control", "decode", "sense", "cas") if (k, 0) in found}

    # where each element of the network is: the block at its midpoint
    blocks = [block_at(*(np.add(network.where[a], network.where[b]) / 2), south, south_top)
              for a, b in zip(network.a, network.b)]
    out = {"effective_resistance_ohm": {"worst_row_slice": round(float(resistance[row_key]), 2),
                                        "worst_bl_driver": round(float(max(bl_resistance.values(), default=0)), 2),
                                        **{k: round(float(network.solve({worst[k, 0]: 1.0})[worst[k, 0]]), 2)
                                           for k in south_keys}}}
    for figure in ("peak", "sustained"):
        modes = {}
        def spread(drawn, key, current):
            for n in found[key]:
                drawn[n] += current / len(found[key])

        if "rest" in loads:     # VPP: the peak at one sink at a time, the sustained currents together
            far = worst[max(resistance, key=resistance.get)]
            if figure == "peak":
                modes["the whole peak at the cascode bias"] = {worst["cas", 0]: loads["cas"]["peak"]}
                modes["one word driver"] = {far: loads["slice"]["peak"]}
            else:
                drawn = defaultdict(float)
                spread(drawn, ("cas", 0), loads["cas"][figure])
                drawn[far] += loads["slice"][figure]
                slices = [n for k in found if k[0] == "slice" for n in found[k]]
                for n in slices:
                    drawn[n] += loads["rest"][figure] / len(slices)
                modes["a program pulse"] = drawn
        # one block's single device at a time, on top of every block's spread current
        for local in [k for k in south_keys if k in loads and "rest" not in loads]:
            drawn = defaultdict(float)
            for kind, keys in south_keys.items():
                if kind in loads:
                    spread(drawn, keys[0], loads[kind][figure])
            drawn[worst[row_key]] += loads["slice"][figure]
            if "bl" in loads:
                for key in selected_bl:
                    drawn[worst[key]] += loads["bl"][figure]
            if figure == "peak":
                drawn[worst[south_keys[local][0]]] += DEVICE_MA
            modes[f"every block at once, a device at the far end of {local}"] = drawn
        if figure == "peak":     # the supply transition: every device of the macro charges at once
            drawn = defaultdict(float)
            for n, _, _ in network.taps:
                drawn[n] += ramp_ma / len(network.taps)
            modes["supply ramp"] = drawn
        result = {"budget_mv": None, "drop_mv": 0.0, "wires": {}, "vias": {}}
        sizes = {}
        for mode, drawn in modes.items():
            volts = network.solve(drawn)
            drop = float(max(volts[n] for n, _, _ in network.taps))
            if drop >= result["drop_mv"]:
                result.update(drop_mv=round(drop, 2), mode=mode, total_ma=round(float(sum(drawn.values())), 3))
            current = np.abs(volts[network.a] - volts[network.b]) * network.g        # mA
            if figure == "sustained":
                require_sizes(network, current, blocks, sizes)
            for value, (layer, width) in zip(current, network.kinds):
                table = result["vias" if width is None else "wires"]
                density = float(value if width is None else value / width)
                if density > table.get(layer, {}).get("value", -1.0):
                    table[layer] = {"value": round(density, 4), "current_ma": round(float(value), 4),
                                    **({} if width is None else {"width_um": width})}
        # The current limits are average-current limits: the sustained figures are held to the DC ones.
        # A transient peak is set against the AC figure for information only: "enforced" is false.
        enforced = figure == "sustained"
        for layer, entry in result["wires"].items():
            limit = (J_DC if figure == "sustained" else J_AC)[layer] * EM_DERATE
            entry.update(limit_ma_um=round(limit, 3), margin=round(limit / max(entry["value"], 1e-9), 2),
                         enforced=enforced)
        for entry in result["vias"].values():
            limit = (I_VIA_DC if figure == "sustained" else I_VIA_AC) * EM_DERATE
            entry.update(limit_ma=round(limit, 5), margin=round(limit / max(entry["value"], 1e-9), 2),
                         enforced=enforced)
        if enforced:
            result["required"] = required_sizes(sizes)
        out[figure] = result
    return out


def measure():
    layout = read_layout()
    south, south_top = placements(layout)
    size = layout.cell(TOP).dbbox()
    omitted = omitted_switching(size.width(), size.height())
    loads = load_groups(omitted)
    nets, pins = extract_nets(layout)
    overlap = strap_overlap(nets)
    # the record's VPP peak has no layout wiring in it, so the strap overlap is added to it
    ramp = {"VDD": omitted["vdd_ramp_ma"], "VPP": VPP_PEAK_UA * 1e-3 * MARGIN + overlap["ramp_ma"]}
    ramp["VSS"] = ramp["VDD"] + ramp["VPP"]
    boxes = {layer: drawn_boxes(layout, METALS[layer]) for layer in WIRES}
    rails, failed = {}, []
    for rail in ("VDD", "VSS", "VPP"):
        network = Network(boxes, nets[rail], pins[rail])
        result = analyse(network, loads[rail], ramp[rail], south, south_top)
        result.update(network={"wire_segments": network.segments, "via_cuts": network.cuts,
                               "device_taps": len(network.taps)})
        for figure in ("peak", "sustained"):
            entry = result[figure]
            entry["budget_mv"] = BUDGET_MV[rail][figure]
            entry["margin"] = round(entry["budget_mv"] / max(entry["drop_mv"], 1e-9), 2)
            if entry["margin"] < 1:
                failed.append(f"{rail} {figure} drop {entry['drop_mv']} mV over {entry['budget_mv']} mV")
            failed += [f"{rail} {figure} {layer} current, margin {e['margin']}"
                       for table in ("wires", "vias") for layer, e in entry[table].items()
                       if e["enforced"] and e["margin"] < 1]
        result["loads_ma"] = {k: {f: round(v, 4) for f, v in part.items()} for k, part in loads[rail].items()}
        rails[rail] = result
    return {
        "gds_sha256": hashlib.sha256(gzip.decompress(GDS.read_bytes())).hexdigest(),
        "netlists_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in sorted(NETLISTS.glob("c*.spice"))},
        "omitted_switching_bound": omitted,
        "ramp_current_ma": {k: round(v, 4) for k, v in ramp.items()},
        "vpp_strap_overlap": overlap,
        "assumptions": {"load_margin": MARGIN, "r_sheet_ohm_sq_125c": {k: round(v, 4) for k, v in R_SHEET.items()},
                        "r_via_ohm": R_VIA, "em_derate_to_125c": EM_DERATE, "j_dc_ma_um": J_DC, "j_ac_ma_um": J_AC,
                        "via_dc_ac_ma_per_cut": [round(I_VIA_DC, 5), round(I_VIA_AC, 5)],
                        "vpp_ua_peak_pulse_idle": [VPP_PEAK_UA, VPP_PULSE_UA, VPP_IDLE_UA],
                        "gate_cap_ff_um2": C_GATE_FF_UM2, "wire_cap_ff_um": C_WIRE_FF_UM,
                        "word_driver_vpp_ma": DRIVER_MA, "bus_driver_ma": BUS_DRIVER_MA,
                        "drivers_at_once": DRIVERS_AT_ONCE, "device_ma": DEVICE_MA, "cap_factor": CAP_FACTOR,
                        "sense_column_ma": SENSE_COLUMN_MA, "sense_reference_ma": SENSE_REFERENCE_MA,
                        "bl_static_peak_ma": [BL_STATIC_MA, BL_PEAK_MA], "edge_s": EDGE_S,
                        "operation_s": OPERATION_S, "vdd_ramp_s": RAMP_S, "vpp_ramp_s": VPP_RAMP_S,
                        "c_m4_m5_af_um2_fringe_af_um": [C_M45_AF_UM2, C_M45_FRINGE_AF_UM]},
        "rails": rails,
        "over_limit": failed,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    found = measure()
    record = json.dumps(found, indent=1, sort_keys=True) + "\n"
    path = HERE / "supply.json"
    if args.check:
        if path.read_text() != record:
            sys.exit("DRIFT: supply.json differs from a fresh analysis")
        print("OK")
    else:
        path.write_text(record)
        print(record)
    for line in found["over_limit"]:
        print("OVER:", line)
    return 1 if found["over_limit"] else 0


if __name__ == "__main__":
    sys.exit(main())
