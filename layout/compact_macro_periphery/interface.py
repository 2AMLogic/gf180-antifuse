# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Check the periphery's array interface against the committed #929 array (issue #933).

    layout/compact_macro_periphery/interface.py [--check] [--composite OUT.gds]

Reads both delivered streams in the array's coordinates (the periphery's selected revision is a
tracked file or an artifact-store entry, layout/DELIVERY.md) and writes
``interface.json`` (``--check`` compares instead):

- every ``WL``, ``PL``, ``BL`` and ``VB`` pin of the periphery is paired by name
  with the array's label, and the pin order, pitch and offsets are measured;
- the interface routes that #934 still has to draw are drawn into a scratch
  composite (never into either committed stream), its metal connectivity is
  extracted, and each periphery pin must reach its own array conductor and no
  other pin's: nothing missing, duplicated or crossed. Both blocks are probed at
  their labels and again inside themselves, away from the abutment and the
  added routes, so that the other block's metal cannot stand in for a break;
- the plan-view clearance from all ``VPP`` metal to each pin's access area (its
  metal within ``PIN_ACCESS`` of the label) is measured, and must be at least
  ``VPP_SPACING`` for the logic pins.

``--composite`` also writes that composite, for a DRC run over both blocks.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import importlib.util
import json
import math
import re
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import delivery  # noqa: E402

PERIPHERY_NAME = "layout/compact_macro_periphery/compact_periphery.gds"
ARRAY = HERE.parent / "compact_macro_array" / "compact_array.gds"
ROWS, GROUPS, BITS = 64, 8, 22
ROW_PITCH, COLUMN_PITCH, WORD_PITCH = 25.3, 6.3, 150.4
WL_TRACK_Y = 19.71                  # um, a word's Metal3 WL track above its row origin
PL_DROP_X, WL_DROP_X = 3.15, 9.45   # um from a word's origin: where the proposed routes come down
PL_STRAP_Y = 1.15                   # um, a word's Metal1 plate strap above its row origin
# Where each block is probed inside itself, away from the abutment and the added routes.
PERIPHERY_BL_Y = -15.0              # um, the south block's top edge, below the whole array
PERIPHERY_INSET = 1.0               # um west (east) of a west (east) WL/PL pin, into the slice
ARRAY_BL_Y = 1612.0                 # um, the far end of a bit line
ARRAY_FAR_X = 130.0                 # um from a word's origin, the far end of its WL track and PL strap
PIN_ACCESS = 0.5                    # um: a pin may be connected to this far from its label
VPP_SPACING = 10.0                  # um, the stated VPP to logic pin clearance (README, OI-1)
METALS = {"m1": (34, 0), "v1": (35, 0), "m2": (36, 0), "v2": (38, 0), "m3": (42, 0), "v3": (40, 0), "m4": (46, 0),
          "v4": (41, 0), "m5": (81, 0)}
FUSETOP = (75, 0)                   # the MIM top plate: a Via4 on it does not reach Metal4
LABELLED = ("m1", "m2", "m3")
ARRAY_PIN = re.compile(r"^(WL|PL)_(\d+)_(\d+)$|^BL_(\d+)$|^VB$")
LOGIC_PIN = re.compile(r"^([AB]_\d+|DOUT_\d+|PROG|RD|BUSY)$")


def array_names():
    words = [f"{net}_{r}_{g}" for net in ("WL", "PL") for r in range(ROWS) for g in range(GROUPS)]
    return words + [f"BL_{c}" for c in range(GROUPS * BITS)] + ["VB"]


# --- the pin comparison (pure, so it can be tested without klayout) -------------------------------
def require(condition, message):
    if not condition:
        raise ValueError(message)


def compare(periphery, array):
    """Pitch, order and offsets of the facing pins. {name: (x, y, layer)} for each side."""
    wanted = set(array_names())
    for side, pins in (("periphery", periphery), ("array", array)):
        missing = sorted(wanted - set(pins))
        require(not missing, f"{side}: {len(missing)} array-side pins missing, e.g. {missing[:4]}")

    def near(a, b):
        return abs(a - b) < 0.0005

    out = {}
    # bit lines: the array's columns, one for one
    offsets = {(round(periphery[n][0] - array[n][0], 3), round(periphery[n][1] - array[n][1], 3))
               for n in (f"BL_{c}" for c in range(GROUPS * BITS))}
    require(offsets == {(0.0, 0.0)}, f"BL pins are not on the array's columns: offsets {sorted(offsets)[:4]}")
    for c in range(1, GROUPS * BITS):
        step = periphery[f"BL_{c}"][0] - periphery[f"BL_{c - 1}"][0]
        want = COLUMN_PITCH if c % BITS else WORD_PITCH - (BITS - 1) * COLUMN_PITCH
        require(near(step, want), f"BL_{c - 1} to BL_{c} is {step:.3f} um, not {want:.3f}")
    for g in range(1, GROUPS):
        step = periphery[f"BL_{g * BITS}"][0] - periphery[f"BL_{(g - 1) * BITS}"][0]
        require(near(step, WORD_PITCH), f"word {g - 1} to {g} is {step:.3f} um on BL")
    out["BL"] = {"pins": GROUPS * BITS, "layer": periphery["BL_0"][2], "offset_from_array_um": [0.0, 0.0],
                 "column_pitch_um": COLUMN_PITCH, "word_pitch_um": WORD_PITCH}
    # word and plate lines: the array's rows, the groups of a side in the array's order
    for net in ("WL", "PL"):
        sides = {}
        for side, groups in (("west", range(GROUPS // 2)), ("east", range(GROUPS // 2, GROUPS))):
            xs, ys = set(), {}
            for g in groups:
                for r in range(ROWS):
                    x, y, layer = periphery[f"{net}_{r}_{g}"]
                    xs.add((x, layer))
                    ys[r, g] = round(y - array[f"{net}_{r}_{g}"][1], 3)
                for r in range(1, ROWS):
                    step = periphery[f"{net}_{r}_{g}"][1] - periphery[f"{net}_{r - 1}_{g}"][1]
                    require(near(step, ROW_PITCH), f"{net} row {r - 1} to {r}, group {g}: {step:.3f} um")
            require(len(xs) == 1, f"{net} {side} pins are not on one edge: {sorted(xs)[:4]}")
            offsets = []
            for g in groups:
                found = {ys[r, g] for r in range(ROWS)}
                require(len(found) == 1, f"{net} group {g}: the offset to the array changes with the row")
                offsets.append(found.pop())
            heights = [periphery[f"{net}_0_{g}"][1] for g in groups]
            order = sorted(heights, reverse=net == "WL")
            require(heights == order and len(set(heights)) == len(heights),
                    f"{net} {side}: groups are out of order or coincide")
            x, layer = xs.pop()
            sides[side] = {"groups": list(groups), "x_um": x, "layer": layer,
                           "y_minus_array_label_um": offsets}
        out[net] = {"pins": ROWS * GROUPS, "row_pitch_um": ROW_PITCH, "sides": sides}
    return out


# --- geometry -------------------------------------------------------------------------------------
def rebuilt():
    """The periphery regenerated by ``generate.py`` beside this file."""
    spec = importlib.util.spec_from_file_location("compact_periphery_generate", HERE / "generate.py")
    generator = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(generator)
    return generator.rebuild()


def delivered_periphery():
    """The delivered periphery: its selection and the bytes verified against it. A failure stops here.

    It is the tracked gzip, or the store entry fetched with ``klt artifact get``. A run with no
    broker cannot fetch: there a store-held periphery is regenerated, and accepted only if it is
    the selected revision by SHA-256 and size."""
    return delivery.delivered(PERIPHERY_NAME, rebuild=rebuilt)


def periphery_stream():
    """The delivered periphery as a file."""
    return delivered_periphery().path()


def read(path):
    layout = db.Layout()
    with tempfile.TemporaryDirectory() as tmp:
        if path.suffix == ".gz":
            raw = Path(tmp) / "in.gds"
            raw.write_bytes(gzip.decompress(path.read_bytes()))
            path = raw
        layout.read(str(path))
    return layout


def labels(layout):
    """[(name, x, y, layer)] of the top cell's own labels."""
    out = []
    for layer in LABELLED:
        index = layout.find_layer(METALS[layer][0], 10)
        if index is None:
            continue
        for shape in layout.top_cell().shapes(index).each():
            if shape.is_text():
                text = shape.text
                out.append((text.string, round(text.x * layout.dbu, 3), round(text.y * layout.dbu, 3), layer))
    return out


def stitch(cell, layout, periphery, array):
    """The routes #934 has to draw: Metal4 from each WL/PL pin over the array to its word."""
    def box(layer, x0, y0, x1, y1):
        cell.shapes(layout.layer(*METALS[layer])).insert(db.DBox(x0, y0, x1, y1))

    def via(x, y, stack):
        for layer in stack:
            half = 0.13 if layer.startswith("v") else 0.21
            box(layer, x - half, y - half, x + half, y + half)

    for g in range(GROUPS):
        for r in range(ROWS):
            row = r * ROW_PITCH
            for net, drop in (("WL", WL_DROP_X), ("PL", PL_DROP_X)):
                x, y, _ = periphery[f"{net}_{r}_{g}"]
                xd = g * WORD_PITCH + drop
                via(x, y, ("m3", "v3", "m4"))
                box("m4", min(x, xd), y - 0.15, max(x, xd), y + 0.15)
                if net == "WL":      # down onto the word's Metal3 track
                    via(xd, y, ("m3", "v3", "m4"))
                    box("m3", xd - 0.21, y - 0.21, xd + 0.21, row + WL_TRACK_Y)
                else:                # down onto the word's Metal1 plate strap
                    via(xd, y, ("m1", "v1", "m2", "v2", "m3", "v3", "m4"))


def composite(periphery_layout, array_layout, periphery, array):
    """One layout with both blocks and the proposed routes, in the array's coordinates."""
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell("compact_interface")
    for name, source in (("compact_periphery", periphery_layout), ("compact_array", array_layout)):
        cell = layout.create_cell(name)
        cell.copy_tree(source.top_cell())
        top.insert(db.CellInstArray(cell.cell_index(), db.Trans()))
    routes = layout.create_cell("interface_routes")
    stitch(routes, layout, periphery, array)
    top.insert(db.CellInstArray(routes.cell_index(), db.Trans()))
    return layout


def extract(layout):
    """Flat metal-and-via connectivity of a layout (no devices: poly resistors stay open)."""
    layout.flatten(layout.top_cell().cell_index(), -1, True)
    l2n = db.LayoutToNetlist(db.RecursiveShapeIterator(layout, layout.top_cell(), []))
    regions = {name: l2n.make_polygon_layer(layout.layer(*spec), name) for name, spec in METALS.items()}
    top_plate = l2n.make_polygon_layer(layout.layer(*FUSETOP), "fusetop")
    on_plate = regions["v4"] & top_plate
    regions["v4"] = regions["v4"] - top_plate
    l2n.register(regions["v4"], "v4_to_m4")
    l2n.register(on_plate, "v4_to_fusetop")
    for region in list(regions.values()) + [top_plate, on_plate]:
        l2n.connect(region)
    order = list(METALS)
    for lower, upper in zip(order, order[1:]):
        l2n.connect(regions[lower], regions[upper])
    l2n.connect(top_plate, on_plate)
    l2n.connect(on_plate, regions["m5"])
    l2n.extract_netlist()
    regions["fusetop"], regions["v4_to_fusetop"] = top_plate, on_plate
    return l2n, regions


def probe(l2n, regions, x, y, layer):
    net = l2n.probe_net(regions[layer], db.DPoint(x, y))
    require(net is not None, f"no {layer} at ({x}, {y})")
    return net


def inside_periphery(name, pin):
    """A point on the periphery's own conductor of an array pin, clear of the array and its routes."""
    x, y, layer = pin
    if name == "VB" or name.startswith("BL_"):
        return x, PERIPHERY_BL_Y, layer
    return x + (-PERIPHERY_INSET if x < 0 else PERIPHERY_INSET), y, layer


def inside_array(name, labelled):
    """Points on the array's own conductor: every label, and the far end of a WL, PL or BL."""
    match = ARRAY_PIN.match(name)
    if match.group(1):
        net, row, group = match.group(1), int(match.group(2)), int(match.group(3))
        above, layer = (WL_TRACK_Y, "m3") if net == "WL" else (PL_STRAP_Y, "m1")
        return labelled + [(group * WORD_PITCH + ARRAY_FAR_X, row * ROW_PITCH + above, layer)]
    if name == "VB":
        return labelled              # one label on each word's ring
    return labelled + [(labelled[0][0], ARRAY_BL_Y, labelled[0][2])]


def connectivity(layout, periphery, others, array):
    """Each periphery array pin meets its own array conductor, and no two pins share a net.

    ``array`` is {name: [(x, y, layer), ...]}, every label of that name.
    """
    l2n, regions = extract(layout)
    owner, found = {}, {}
    for name, (x, y, layer) in list(periphery.items()) + list(others.items()):
        net = probe(l2n, regions, x, y, layer)
        key = net.cluster_id
        require(key not in owner, f"{name} is shorted to {owner.get(key)}")
        owner[key] = name
        found[name] = net
    for name in array_names():
        key = found[name].cluster_id
        inner = probe(l2n, regions, *inside_periphery(name, periphery[name])).cluster_id
        require(inner == key, f"periphery {name} is open between its pin and the block")
        for x, y, layer in inside_array(name, array[name]):
            reached = probe(l2n, regions, x, y, layer).cluster_id
            require(reached == key, f"array {name} at ({x}, {y}) reaches "
                                    f"{owner.get(reached, 'no periphery pin')}, not periphery {name}")
    return l2n, regions, found


def array_pins(found):
    """{name: [(x, y, layer), ...]} of the array's labels: VB once per word, every other name once."""
    out = {}
    for name, x, y, layer in found:
        out.setdefault(name, []).append((x, y, layer))
    counts = collections.Counter({name: len(points) for name, points in out.items()})
    wrong = sorted(n for n, c in counts.items() if c != (ROWS * GROUPS if n == "VB" else 1))
    require(not wrong, f"the array labels {wrong[:4]} {[counts[n] for n in wrong[:4]]} times")
    return out


def polygon_distance(a, b):
    """Plan-view edge-to-edge distance between two polygons; 0 where they overlap or touch."""
    if not db.Region(a).interacting(db.Region(b)).is_empty():
        return 0.0

    def to_segment(p, edge):
        dx, dy = edge.p2.x - edge.p1.x, edge.p2.y - edge.p1.y
        t = ((p.x - edge.p1.x) * dx + (p.y - edge.p1.y) * dy) / float(dx * dx + dy * dy or 1)
        t = max(0.0, min(1.0, t))
        return math.hypot(p.x - edge.p1.x - t * dx, p.y - edge.p1.y - t * dy)

    return min(to_segment(p, edge) for one, other in ((a, b), (b, a))
               for corner in one.each_edge() for p in (corner.p1,) for edge in other.each_edge())


def vpp_clearance(l2n, regions, found, pins):
    """Edge-to-edge plan-view distance from all VPP metal, on any layer, to each pin's access area."""
    shapes = db.Region()
    for region in regions.values():
        shapes += l2n.shapes_of_net(found["VPP"], region, True)
    shapes.merge()
    half = round(PIN_ACCESS * 1000)

    def distance(name):
        x, y, layer = pins[name]
        px, py = round(x * 1000), round(y * 1000)
        window = db.Region(db.Box(px - half, py - half, px + half, py + half))
        access = (l2n.shapes_of_net(found[name], regions[layer], True) & window).merged()
        require(not access.is_empty(), f"{name} has no metal at its label")
        reach = 1000
        while reach < 10_000_000:
            near = shapes & db.Region(access.bbox().enlarged(reach, reach))
            if not near.is_empty():
                best = min(polygon_distance(a, b) for a in access.each() for b in near.merged().each())
                if best <= reach:
                    return round(best / 1000, 3)
            reach *= 2
        raise ValueError(f"no VPP metal found near {name}")

    def nearest(names):
        value, name = min((distance(n), n) for n in names)
        return {"pin": name, "clearance_um": value}

    logic = nearest([n for n in pins if LOGIC_PIN.match(n)])
    require(logic["clearance_um"] >= VPP_SPACING,
            f"VPP is {logic['clearance_um']} um from {logic['pin']}, under {VPP_SPACING} um")
    return {"pin_access_um": PIN_ACCESS, "logic_pins": logic, "VDD_pin": nearest(["VDD"]),
            "array_side_pins": nearest([n for n in pins if ARRAY_PIN.match(n)])}


def measure(composite_out=None, periphery_layout=None, array_layout=None):
    """The record. The layouts default to the committed streams (a test passes damaged ones)."""
    if composite_out:
        delivery.scratch(composite_out)
    delivered = delivered_periphery()
    periphery_layout = periphery_layout or read(delivered.path())
    array_layout = array_layout or read(ARRAY)
    found = labels(periphery_layout)
    names = [n for n, *_ in found]
    require(len(names) == len(set(names)), "the periphery labels a pin twice")
    pins = {n: (x, y, layer) for n, x, y, layer in found}
    periphery = {n: p for n, p in pins.items() if ARRAY_PIN.match(n)}
    others = {n: p for n, p in pins.items() if not ARRAY_PIN.match(n)}
    array = array_pins(labels(array_layout))
    require(sorted(periphery) == sorted(array_names()) == sorted(array), "array-side pin sets differ")
    first = {name: points[0] for name, points in array.items()}
    comparison = compare(periphery, first)
    layout = composite(periphery_layout, array_layout, periphery, first)
    if composite_out:
        options = db.SaveLayoutOptions()
        options.format = "GDS2"
        options.gds2_write_timestamps = False
        with tempfile.TemporaryDirectory() as tmp:
            staged = Path(tmp) / composite_out.name     # the name says whether klayout compresses it
            layout.write(str(staged), options)
            delivery.write_scratch(composite_out, staged.read_bytes())
    l2n, regions, nets = connectivity(layout, periphery, others, array)
    vb = {"periphery_pin_um": list(periphery["VB"][:2]), "layer": periphery["VB"][2],
          "joins": "the array's Metal2 return, by abutment", "periphery_devices": 0}
    record = {
        "periphery_gds_sha256": delivered.revision.sha256,
        "array_gds_sha256": hashlib.sha256(ARRAY.read_bytes()).hexdigest(),
        "frame": "array coordinates, no rotation or mirroring of either stream",
        "comparison": comparison, "VB": vb,
        "connectivity": {"array_pins_matched": len(periphery), "other_pins_isolated": len(others),
                         "shorts": 0, "opens": 0},
        "routes_left_to_934": {
            "BL_and_VB": "none: the periphery's Metal2 stubs overlap the array's metal",
            "WL": "512 Metal4 routes from the pin to the word, Via3 onto a Metal3 stub up to the WL track",
            "PL": "512 Metal4 routes from the pin to the word, a via stack onto the Metal1 plate strap"},
        "vpp_clearance": vpp_clearance(l2n, regions, nets, pins),
    }
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--composite", type=Path)
    args = parser.parse_args(argv)
    record = json.dumps(measure(args.composite), indent=1, sort_keys=True) + "\n"
    path = HERE / "interface.json"
    if args.check:
        if path.read_text() != record:
            sys.exit("DRIFT: interface.json differs from a fresh check")
        print("OK")
        return 0
    path.write_text(record)
    print(record)
    return 0


if __name__ == "__main__":
    sys.exit(main())
