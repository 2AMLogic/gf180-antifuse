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
joined, and every via cut, Via1 included, is one resistor. Current leaves the
rail below its Via1 cuts and enters at its labelled pin. Adjacent Via1 cuts on
one Metal1 and Metal2 landing are one device terminal, in parallel. A MIM
capacitor's top plate is a terminal too, fed by the Via4 cuts onto its FuseTop;
the plate is one node, draws no sustained current, and on VPP draws its charging
current on the ramp. The static
current of each sense column is drawn at the source terminals that carry it;
the rest of a block's current is spread evenly over its own terminals. One
device's peak current is drawn again at the block's worst cut (the narrow necks:
a single via stack and 0.3 um wire). A selected row slice and a selected
bit-line driver are small enough that their whole current is drawn at their
worst cut. The worst cut is the one with the highest voltage once that current
is drawn there: the other loads' drop at it plus the current times its own
resistance to the pin. All loads of a mode are drawn at once. On VSS the
selected word's cell current returns through that word's plate clamp, and every
word is solved in turn: drops are the worst word's, and each element's current
is its largest over the words. A rail whose pin net does not hold the expected
number of device terminals is refused. The record also
gives each block's greatest resistance from the pin to a cut.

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
FUSETOP, CAP_MK = (75, 0), (117, 5)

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
DRIVERS_AT_ONCE = 7         # the five control broadcasts and two GSEL (one per strip)
DEVICE_MA = 1.5             # the peak of one device behind a single via stack
# static, per column of the selected word while reading: at most 100 uA of cell current (1 V across a
# 10 kohm filament) and the same again in the mirror; the reference's VCLAMP divider and mirrors
SENSE_LEG_MA = 0.1
SENSE_COLUMN_MA, SENSE_REFERENCE_MA = 2 * SENSE_LEG_MA, 0.03
# The sources that carry a column's legs, per rail: (device cell of the slice, um of its source's Via1
# (generate.py ``mos``), terminals, mA at each): XMPI and XMPO on VDD; XMNO on VSS, drawn as two halves
# (XMCL's source is the column itself, not a rail). The cell current returns to VSS outside the slice
# (``CELL_RETURN_MA``).
SENSE_SOURCES = {"VDD": ("p_4_20", (1.18, 19.75), 2 * BITS, SENSE_LEG_MA),
                 "VSS": ("n_4_10", (1.18, 9.75), 2 * BITS, SENSE_LEG_MA / 2)}
LANDING_UM = 1.0                 # cuts of one M1/M2 overlap this close are one terminal
# In a read the cell legs leave the sense slices, cross the array and return to VSS together through the
# selected word driver's plate clamp: XMclamp, an ``n10_24`` whose two sources are drawn at these points
# (um; generate.py ``mos10``).
CELL_RETURN_MA = BITS * SENSE_LEG_MA
CLAMP_DEVICE, CLAMP_SOURCES, WORDS = "n10_24", ((-1.79, -5.7), (1.79, -5.7)), 512
C_MIM_FF_UM2 = 2.0           # cap_mim_2f0
# The Via1 and MIM top plate terminals of each rail on the drawn periphery. A branch lost in metal (or in its extraction)
# is not on the pin's net, so it cannot show up as a floating tap: the count is what catches it. A change
# to the devices or their terminals must update these; a change to the distribution alone must not.
TERMINALS = {"VDD": 22650, "VSS": 24243, "VPP": 2051}     # VPP: 2049 Via1 and compact_cas's two plates
# The MIM plates on each rail: compact_cas's two tops on VPP; on VSS the bottoms of the 512 slew
# capacitors and of 11 others.
ELECTRODES = {"VDD": {"top": 0, "bottom": 0}, "VSS": {"top": 0, "bottom": 523}, "VPP": {"top": 2, "bottom": 0}}
# an inhibited bit line's divider, 16 and 64 kohm between VDD and VSS; its peak is the 16 kohm alone
BL_STATIC_MA, BL_PEAK_MA = VDD_MAX / 80.0, VDD_MAX / 16.0
# the broadcast nets, by the block that holds their drivers
DRIVEN_BY = {"control": ("PSEL", "PREL", "RDG", "RPOR", "PINH"),
             "decode": tuple(f"GSEL_{g}" for g in range(8))}
BROADCAST = DRIVEN_BY["control"] + DRIVEN_BY["decode"]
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
    wire_each = 2 * height_um + width_um
    charges, by_driver = {}, {}
    for block, names in DRIVEN_BY.items():
        area = gate_area(TOP, ports, set(names), [0.0, 0.0])
        require(area > 0, f"no gate found on the {block} block's broadcast nets")
        charges[block] = (area * C_GATE_FF_UM2 + len(names) * wire_each * C_WIRE_FF_UM) * 1e-15 * VDD_MAX
    at_once = {"control": len(DRIVEN_BY["control"]), "decode": DRIVERS_AT_ONCE - len(DRIVEN_BY["control"])}
    for block, charge in charges.items():
        by_driver[block] = {"peak": at_once[block] * BUS_DRIVER_MA,
                            "sustained": round(charge / OPERATION_S * 1e3, 4)}
    ramp = total[0] * C_GATE_FF_UM2 * CAP_FACTOR * 1e-15 * VDD_MAX / RAMP_S
    return {"broadcast_gate_area_um2": round(on_broadcast, 1), "all_gate_area_um2": round(total[0], 1),
            "broadcast_wire_um": round(len(BROADCAST) * wire_each, 1),
            "broadcast_charge_pc": round(sum(charges.values()) * 1e12, 1),
            "broadcast_by_driver_ma": by_driver,
            "vdd_ramp_ma": round(ramp * 1e3, 4)}


def plate_ramp_ma():
    """mA into each MIM top plate on VPP as VPP ramps, with the other plate held still: an upper bound."""
    out = []
    for words in netlist_cards("compact_cas")[1]:
        if any(w.startswith("cap_mim") for w in words) and words[1] == "VPP":
            params = dict(w.split("=", 1) for w in words if "=" in w)
            area = float(params["c_width"].rstrip("u")) * float(params["c_length"].rstrip("u"))
            out += [area * C_MIM_FF_UM2 * 1e-15 * VPP_MAX / VPP_RAMP_S * 1e3] * int(params.get("m", 1))
    require(out and len(set(out)) == 1, f"the VPP capacitors of compact_cas are not alike: {out}")
    return out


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

    broadcast = omitted["broadcast_by_driver_ma"]
    static = BITS * SENSE_COLUMN_MA + SENSE_REFERENCE_MA
    driver = block_switching("compact_word_driver")
    predecoder = block_switching("compact_predecoder")
    vdd = {
        # each block also charges the broadcast nets it drives
        "control": add(block_switching("compact_control"), broadcast["control"]),
        "decode": add(block_switching("compact_decode"), broadcast["decode"]),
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
    # the cell legs' current does not return in the sense block: it is the selected word's (``analyse``)
    vss["sense"] = {f: v - CELL_RETURN_MA for f, v in vss["sense"].items()}
    vss["cell"] = fixed(CELL_RETURN_MA, CELL_RETURN_MA)
    vss["rest"] = dict(vpp["rest"])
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


def sense_sources(layout):
    """{rail: [(x, y) um]}: where the source of each device of ``SENSE_SOURCES`` sits in the sense slices."""
    out = {rail: [] for rail in SENSE_SOURCES}

    def walk(cell, trans, in_slice):
        for inst in cell.each_inst():
            child = layout.cell(inst.cell_index)
            name = child.name.split("$")[0]
            require(not inst.is_regular_array(), f"an array of {name}: the sense slice search does not expand it")
            here = trans * inst.dcplx_trans
            for rail, (device, at, _, _) in SENSE_SOURCES.items():
                if in_slice and name == device:
                    point = here * db.DPoint(*at)
                    out[rail].append((point.x, point.y))
            walk(child, here, in_slice or name == "compact_sense_slice")

    walk(layout.cell(TOP), db.DCplxTrans(), False)
    return out


def clamp_sources(layout):
    """[[(x, y) um, (x, y) um]]: the plate clamp's two sources in every word driver."""
    out = []

    def walk(cell, trans, in_driver):
        for inst in cell.each_inst():
            child = layout.cell(inst.cell_index)
            name = child.name.split("$")[0]
            require(not inst.is_regular_array(), f"an array of {name}: the word driver search does not expand it")
            here = trans * inst.dcplx_trans
            if in_driver and name == CLAMP_DEVICE:
                points = [here * db.DPoint(*at) for at in CLAMP_SOURCES]
                out.append([(p.x, p.y) for p in points])
            walk(child, here, in_driver or name == "compact_word_driver")

    walk(layout.cell(TOP), db.DCplxTrans(), False)
    require(len(out) == WORDS, f"{len(out)} word clamps, expected {WORDS}")
    return out


def cell_returns(network, words):
    """[{node: mA}]: the read's cell return on VSS, one entry per selectable word, shared by its sources."""
    return [static_at_sources(network, points, len(points), CELL_RETURN_MA / len(points)) for points in words]


def bottom_plate_ramp_ma(area_um2):
    """A bottom plate's return, mA: its whole marked area swinging VPP_MAX over the VPP ramp.

    An upper bound: the marked area includes the plate's margin round the FuseTop, and the swing is over
    that of any node of the macro's capacitors.
    """
    return C_MIM_FF_UM2 * area_um2 * VPP_MAX / VPP_RAMP_S * 1e-12


def require_terminals(rail, network):
    for side, found in (("top", network.plates), ("bottom", network.bottom_plates)):
        expected = ELECTRODES[rail][side]
        require(len(found) == expected,
                f"{rail}: {len(found)} capacitor {side} plates on the pin's net, expected {expected}")
    require(len(network.taps) == TERMINALS[rail],
            f"{rail}: {len(network.taps)} device terminals on the pin's net, expected {TERMINALS[rail]}")


def static_at_sources(network, points, count, each):
    """{node: mA}: ``each`` mA at each terminal of the rail found at ``points``."""
    at = {(round(x * 1000), round(y * 1000)): n for n, x, y in network.taps}
    nodes = [at[key] for key in ((round(x * 1000), round(y * 1000)) for x, y in points) if key in at]
    require(len(set(nodes)) == len(nodes) == count, f"{len(nodes)} source terminals, expected {count}")
    return {n: each for n in nodes}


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
    marker = db.Region(top.begin_shapes_rec(layout.layer(*CAP_MK)))
    fusetops = db.Region(top.begin_shapes_rec(layout.layer(*FUSETOP)))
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
        # the MIM top plates on the rail, and the Via4 cuts that are their only connection
        out[rail]["fusetop"] = l2n.shapes_of_net(net, plate, True).merged()
        # the MIM bottom plates on the rail: its Metal4 under the capacitor marker that carries a FuseTop
        out[rail]["bottom_plate"] = (out[rail]["m4"] & marker).merged().interacting(fusetops)
        out[rail]["plate_v4"] = l2n.shapes_of_net(net, on_plate, True).merged()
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


def landings(overlap, cuts):
    """The Via1 cuts (dbu centres) grouped by terminal: chains of near cuts in one M1-and-M2 polygon."""
    shapes = list(overlap.merged().each())
    near = Buckets([(b.left, b.bottom, b.right, b.top) for b in (p.bbox() for p in shapes)])
    mine, out = defaultdict(list), []
    for x, y in sorted(cuts):
        found = [i for i in near.at(x, y) if shapes[i].inside(db.Point(x, y))]
        if found:
            mine[found[0]].append((x, y))
        else:
            out.append([(x, y)])
    for members in mine.values():
        groups = []
        for x, y in members:
            joined = [g for g in groups
                      if any(math.hypot(x - a, y - b) <= LANDING_UM * 1000 for a, b in g)]
            groups = [g for g in groups if g not in joined]
            groups.append([c for g in joined for c in g] + [(x, y)])
        out += groups
    return out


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
        for group in landings(regions["m1"] & regions["m2"], cuts("v1")):
            x, y = group[0]
            i = widest("m2", x, y)
            require(i is not None, f"a v1 cut at ({x}, {y}) has no Metal2")
            # every Via1 cut is a resistor, from the Metal2 above it to its landing's one device terminal
            above, terminal = node("m2", i, x, y), new()
            where.append((x / 1000, y / 1000))
            vias += [(above, terminal, "v1")] * len(group)
            taps.append((terminal, x / 1000, y / 1000))
        plates = []
        if "plate_v4" in regions:
            # one electrode per FuseTop polygon, however far apart its cuts are
            electrodes = defaultdict(list)
            shapes = list(regions["fusetop"].each())
            for x, y in sorted(cuts("plate_v4")):
                found = [k for k, p in enumerate(shapes) if p.inside(db.Point(x, y))]
                require(len(found) == 1, f"a plate cut at ({x}, {y}) is on {len(found)} plates")
                electrodes[found[0]].append((x, y))
            for group in electrodes.values():
                x, y = group[0]
                i = widest("m5", x, y)
                require(i is not None, f"a plate cut at ({x}, {y}) has no Metal5")
                above, terminal = node("m5", i, x, y), new()
                where.append((x / 1000, y / 1000))
                vias += [(above, terminal, "v4")] * len(group)
                taps.append((terminal, x / 1000, y / 1000))
                plates.append(terminal)
        # A bottom plate is one node of its own Metal4: its feed (pad, Via4, Metal5) is wires and vias
        # already, and it is no Via1 terminal, so no block's current is spread onto it.
        bottoms = []
        for shape in regions["bottom_plate"].each() if "bottom_plate" in regions else ():
            box = shape.bbox()
            x, y = box.center().x, box.center().y
            i = widest("m4", x, y)
            require(i is not None, f"a capacitor bottom plate at ({x}, {y}) has no Metal4")
            bottoms.append((node("m4", i, x, y), x / 1000, y / 1000, box.width() * box.height() / 1e6))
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
        # symmetric ordering and no row pivoting, so the factors are L D L' (selected inversion needs that)
        self.solver = splu(matrix[self.live][:, self.live].tocsc(), permc_spec="MMD_AT_PLUS_A",
                           diag_pivot_thresh=0.0, options={"SymmetricMode": True})
        reached = component == component[self.source]
        self.taps = [(of[n], x, y) for n, x, y in taps]
        self.plates = [of[n] for n in plates]
        self.bottom_plates = [(of[n], x, y, area) for n, x, y, area in bottoms]
        floating = [(x, y) for n, x, y, *_ in self.taps + self.bottom_plates if not reached[n]]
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

    def resistance(self, nodes):
        """{node: ohm from the pin, with that node alone drawing current}."""
        diagonal = np.zeros(self.size)                # the pin itself has none
        diagonal[self.live] = inverse_diagonal(self.solver)
        return {n: float(diagonal[n]) for n in nodes}


def inverse_diagonal(factor):
    """The diagonal of the inverse of a symmetrically factored sparse matrix (Takahashi's recurrence).

    One solve per node would do the same, too slowly for tens of thousands of device taps. Only the
    entries of the inverse on the factor's own pattern are formed, from the last column back.
    """
    require(np.array_equal(factor.perm_r, factor.perm_c), "the factorization pivoted off the diagonal")
    lower, pivot = factor.L.tocsc(), factor.U.diagonal()
    size = len(pivot)
    start, rows, values = lower.indptr.tolist(), lower.indices.tolist(), lower.data.tolist()
    inverse = [None] * size                           # column -> {row >= column: entry}
    for i in range(size - 1, -1, -1):
        below = [(rows[p], values[p]) for p in range(start[i], start[i + 1]) if rows[p] > i]
        column = {}
        for j, _ in below:
            column[j] = -sum(v * (inverse[j][k] if k >= j else inverse[k][j]) for k, v in below)
        column[i] = 1.0 / pivot[i] - sum(v * column[k] for k, v in below)
        inverse[i] = column
    out = np.array([inverse[i][i] for i in range(size)])
    return out[factor.perm_c]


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


def worst_tap(nodes, resistance, current, volts=None):
    """The node of ``nodes`` that is highest once ``current`` mA is drawn there.

    ``volts`` are the node voltages (mV) of the loads already drawn. In a resistive network this is also
    the highest voltage any placement of that current among ``nodes`` can put on one of them.
    """
    return max(nodes, key=lambda n: (0.0 if volts is None else volts[n]) + current * resistance[n])


def margin(limit, value):
    """limit / value, rounded down: below 1 exactly when the unrounded value is over the limit."""
    return math.floor(limit / max(value, 1e-9) * 100) / 100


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


def spread_load(drawn, nodes, current, pinned):
    """Add a block's ``current`` to ``drawn``: ``pinned`` {node: mA} where it is, the rest evenly."""
    rest = current - sum(pinned.values())
    require(rest >= -1e-9, "the pinned loads exceed the block's current")
    for n in nodes:
        drawn[n] += rest / len(nodes)
    for n, value in pinned.items():
        drawn[n] += value


def envelope(network, volts, words):
    """(drop mV, element currents mA, word) of one mode over every selectable word.

    ``volts`` are the node voltages of the loads that do not depend on the word, and ``words`` the
    per-word loads ({node: mA}) added one at a time. The currents are each element's largest over the
    words; the drop and ``word`` (its index) are those of the worst one.
    """
    taps = np.array([n for n, _, _ in network.taps])
    drop, current, worst = -math.inf, 0.0, None
    for index, word in enumerate(words):
        total = volts + network.solve(word) if word else volts
        here = float(total[taps].max())
        if here > drop:
            drop, worst = here, index
        current = np.maximum(current, np.abs(total[network.a] - total[network.b]) * network.g)
    return drop, current, worst


def analyse(network, loads, ramp_ma, budget_mv, south, south_top, static, returns=()):
    """The worst drop, current density and via current of a rail over its modes.

    ``returns`` are the VSS cell returns, one per selectable word, drawn with every read-case mode.
    """
    found = group_taps(network, south, south_top)
    vpp = "control" not in loads
    require(set(static) <= set(found.get(("sense", 0), ())), "a sense source is outside the sense block")
    pinned = {("sense", 0): static}
    require(("cell" in loads) == bool(returns), "the cell return needs its word clamps, and only VSS has one")
    for kind in set(loads) - {"rest", "cell"}:
        require(any(k[0] == kind for k in found), f"no {kind} load reaches the rail")
    resistance = network.resistance([n for nodes in found.values() for n in nodes])
    far = {key: max(nodes, key=resistance.get) for key, nodes in found.items()}
    slices = [n for k in found if k[0] == "slice" for n in found[k]]
    drivers = sorted((k for k in found if k[0] == "bl"), key=lambda k: south["bl"][k[1]].left)
    south_keys = {k: [(k, 0)] for k in ("control", "decode", "sense", "cas") if (k, 0) in found}

    # where each element of the network is: the block at its midpoint
    blocks = [block_at(*(np.add(network.where[a], network.where[b]) / 2), south, south_top)
              for a, b in zip(network.a, network.b)]
    out = {"effective_resistance_ohm": {
        "worst_row_slice": round(max(resistance[n] for n in slices), 2),
        "worst_bl_driver": round(max((resistance[far[k]] for k in drivers), default=0.0), 2),
        **{k: round(resistance[far[k, 0]], 2) for k in south_keys}}}
    for figure in ("peak", "sustained"):
        modes = {}
        def spread(drawn, key, current):
            spread_load(drawn, found[key], current, pinned.get(key, {}))

        if vpp:     # VPP: the peak at one sink at a time, the sustained currents together
            if figure == "peak":
                bias = worst_tap(found["cas", 0], resistance, loads["cas"]["peak"])
                modes["the whole peak at the cascode bias"] = {bias: loads["cas"]["peak"]}
                word = worst_tap(slices, resistance, loads["slice"]["peak"])
                modes["one word driver"] = {word: loads["slice"]["peak"]}
            else:
                drawn = defaultdict(float)
                # no sustained current goes into a capacitor
                spread_load(drawn, [n for n in found["cas", 0] if n not in network.plates],
                            loads["cas"][figure], {})
                for n in slices:
                    drawn[n] += loads["rest"][figure] / len(slices)
                word = worst_tap(slices, resistance, loads["slice"][figure], network.solve(drawn))
                drawn[word] += loads["slice"][figure]
                modes["a program pulse"] = drawn
        # one block's single device at a time, on top of every block's spread current
        for local in [k for k in south_keys if k in loads and not vpp]:
            drawn = defaultdict(float)
            for kind, keys in south_keys.items():
                if kind in loads:
                    spread(drawn, keys[0], loads[kind][figure])
            # VSS also returns what the unselected word drivers draw from VPP
            for n in slices:
                drawn[n] += loads.get("rest", {}).get(figure, 0.0) / len(slices)
            volts = network.solve(drawn)
            drawn[worst_tap(slices, resistance, loads["slice"][figure], volts)] += loads["slice"][figure]
            if "bl" in loads:     # the selected word: the column group whose 22 drivers are worst
                current = loads["bl"][figure]
                taps = [worst_tap(found[k], resistance, current, volts) for k in drivers]
                for n in sorted(taps, key=lambda n: volts[n] + current * resistance[n])[-BITS:]:
                    drawn[n] += current
            if figure == "peak":
                tap = worst_tap(found[south_keys[local][0]], resistance, DEVICE_MA, network.solve(drawn))
                drawn[tap] += DEVICE_MA
            modes[f"every block at once, a device at the far end of {local}"] = drawn
        if figure == "peak" and vpp:
            ramps = plate_ramp_ma()
            require(len(network.plates) == len(ramps),
                    f"{len(network.plates)} capacitor plates on VPP, expected {len(ramps)}")
            modes["the cascode capacitors charging"] = dict(zip(network.plates, ramps))
        if figure == "peak" and network.bottom_plates:
            drawn = defaultdict(float)
            for n, _, _, area in network.bottom_plates:
                drawn[n] += bottom_plate_ramp_ma(area)
            modes["every capacitor bottom plate returning"] = drawn
        if figure == "peak":     # the supply transition: every device of the macro charges at once
            drawn = defaultdict(float)
            for n, _, _ in network.taps:
                drawn[n] += ramp_ma / len(network.taps)
            modes["supply ramp"] = drawn
        result = {"budget_mv": None, "drop_mv": 0.0, "wires": {}, "vias": {}}
        sizes, peaks, worst_drop = {}, {}, 0.0
        for mode, drawn in modes.items():
            words = returns if returns and mode != "supply ramp" else [{}]
            drop, current, word = envelope(network, network.solve(drawn), words)      # mV, mA
            if drop >= worst_drop:
                worst_drop = drop
                total = sum(drawn.values()) + sum(words[word].values())
                result.update(drop_mv=round(drop, 2), mode=mode, total_ma=round(float(total), 3))
            if figure == "sustained":
                require_sizes(network, current, blocks, sizes)
            for value, (layer, width) in zip(current, network.kinds):
                table = result["vias" if width is None else "wires"]
                density = float(value if width is None else value / width)
                if density > peaks.get(layer, -1.0):
                    peaks[layer] = density      # unrounded, for the margin
                    table[layer] = {"value": round(density, 4), "current_ma": round(float(value), 4),
                                    **({} if width is None else {"width_um": width})}
        # The current limits are average-current limits: the sustained figures are held to the DC ones.
        # A transient peak is set against the AC figure for information only: "enforced" is false.
        enforced = figure == "sustained"
        for layer, entry in result["wires"].items():
            limit = (J_DC if figure == "sustained" else J_AC)[layer] * EM_DERATE
            entry.update(limit_ma_um=round(limit, 3), margin=margin(limit, peaks[layer]),
                         enforced=enforced)
        for layer, entry in result["vias"].items():
            limit = (I_VIA_DC if figure == "sustained" else I_VIA_AC) * EM_DERATE
            entry.update(limit_ma=round(limit, 5), margin=margin(limit, peaks[layer]),
                         enforced=enforced)
        result["budget_mv"] = budget_mv[figure]
        result["margin"] = margin(budget_mv[figure], worst_drop)
        if enforced:
            result["required"] = required_sizes(sizes)
        out[figure] = result
    return out


def measure():
    layout = read_layout()
    south, south_top = placements(layout)
    size = layout.cell(TOP).dbbox()
    sources = sense_sources(layout)      # before extract_nets flattens the hierarchy
    clamps = clamp_sources(layout)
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
        require_terminals(rail, network)
        returns = cell_returns(network, clamps) if rail == "VSS" else ()
        static = static_at_sources(network, sources[rail], *SENSE_SOURCES[rail][2:]) if rail in sources else {}
        result = analyse(network, loads[rail], ramp[rail], BUDGET_MV[rail], south, south_top, static, returns)
        result.update(network={"wire_segments": network.segments, "via_cuts": network.cuts,
                               "device_taps": len(network.taps),
                               "capacitor_top_plates": len(network.plates),
                               "capacitor_bottom_plates": len(network.bottom_plates)})
        for figure in ("peak", "sustained"):
            entry = result[figure]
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
                        "cell_return_ma": CELL_RETURN_MA,
                        "bl_static_peak_ma": [BL_STATIC_MA, BL_PEAK_MA], "edge_s": EDGE_S,
                        "operation_s": OPERATION_S, "vdd_ramp_s": RAMP_S, "vpp_ramp_s": VPP_RAMP_S,
                        "c_m4_m5_af_um2_fringe_af_um": [C_M45_AF_UM2, C_M45_FRINGE_AF_UM],
                        "c_mim_ff_um2": C_MIM_FF_UM2, "vpp_plate_ramp_ma": [round(v, 4) for v in plate_ramp_ma()]},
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
