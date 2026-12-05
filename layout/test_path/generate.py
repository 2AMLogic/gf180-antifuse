# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Generate the Run 3 demo's bit-line test path from the committed schematic netlist.

layout/test_path/test_path.gds is design/netlists/test_path.spice as drawn
(issue #781): real PDK devices in four rows -- the three calibration
resistors, the seven nfet_06v0 switches, and the control gates in two rows.
Each row is routed the way layout/demo_legs routes a leg (Metal1 to the
contacted terminal, a Metal2 escape per terminal, one Metal3 channel per net
above the row). A net that crosses rows or leaves the block continues on its
own Metal4 lane in the right margin and, for a port, ends in the block's pin.

    uv run --no-project --script layout/test_path/generate.py            write the stream and records
    uv run --no-project --script layout/test_path/generate.py --check    regenerate to a scratch
                                                                          directory and compare;
                                                                          write nothing

Every drawn size equals the committed schematic default. The wide switches are
folded into five 2 um fingers as layout/demo_legs folds the read leg's, so the
row stays short; the native deck combines the fingers back to W = 10 um.
"""
import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from gds_helpers import add_leaf as seed_leaf  # noqa: E402
from gds_helpers import check_stream, via, wire, write_gds  # noqa: E402
from native_deck import digest, mos_seed_params, mos_terminals  # noqa: E402

TOP = "test_path"
# The netlist-side helpers of the legs generator (subckt, sizes, model_of,
# reference_line, run_klt_seed) and its seed copier: one parser for both blocks.
_spec = importlib.util.spec_from_file_location("demo_legs_generate", HERE.parent / "demo_legs" / "generate.py")
LEGS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LEGS)
KLT = LEGS.KLT

# Interface of the block in schematic order (design/cells/test_path.sym).
INTERFACE = ("PROG_EN", "TS_EN", "SN_EN", "PT_EN", "CS_EN", "C1_EN", "C2_EN", "C3_EN", "VDD", "VSS",
             "BLG_I", "BTF", "BTP", "BTS")
# Leaf name -> (model, drawn L, drawn W, fingers). Every size is a committed
# default; the wide switches are folded so one finger stays at 2 um.
MOS = {
    "nfet_03v3_w1_l028": ("nfet_03v3", 0.28, 1.0, 1),
    "pfet_03v3_w2_l028": ("pfet_03v3", 0.28, 2.0, 1),
    "nfet_06v0_w2_l07": ("nfet_06v0", 0.7, 2.0, 1),
    "nfet_06v0_w10_l07": ("nfet_06v0", 0.7, 10.0, 5),
}
# The 6.0 V-area poly resistor, the committed ballast body: the calibration rungs.
RES = {
    "ppolyf_u_2k_6p0_w2_l4": ("ppolyf_u_2k_6p0", 4.0, 2.0),
    "ppolyf_u_2k_6p0_w2_l10": ("ppolyf_u_2k_6p0", 10.0, 2.0),
    "ppolyf_u_2k_6p0_w2_l100": ("ppolyf_u_2k_6p0", 100.0, 2.0),
}

# Rows bottom to top. The control gates of the force, sense, protected-pad and
# short switches share a row; the three resistor rungs' gates share the other.
ROWS = (
    ("resistor", lambda instance, model: model.startswith("ppolyf")),
    ("switch", lambda instance, model: model == "nfet_06v0"),
    ("logic_b", lambda instance, model: instance[2] in "ABC"),
    ("logic_a", lambda instance, model: instance[2] in "TNPS"),
)
GATE_NETS = ("G_T", "G_N", "G_P", "G_S", "G_A", "G_B", "G_C")
CAL_NETS = ("CAL1", "CAL2", "CAL3")
# Nets joined on a right-margin lane, in lane order: every port, then the gate
# nets (gate row to switch row) and the resistor nodes (switch row to resistor row).
LANE_NETS = (*INTERFACE, *GATE_NETS, *CAL_NETS)
LANE_PITCH = 2.0        # Metal4 lane pitch in the right margin
MARGIN = 3.0            # widest row to the first lane
TRACK_PITCH = 1.25      # Metal3 channel pitch above a row
TRACK_WIDTH = 0.42
ROW_GAP = 3.0           # last channel of a row to the next row's devices
PIN_GAP = 4.0           # last channel of the top row to the pin strip
PIN_PAD = 0.9           # Metal4 pad under the pin text (room for a Via4)
DEVICE_SPACE = 1.2      # leaf edge to the block edge or the next leaf (as demo_legs)
DUALGATE, DUALGATE_ENCLOSURE = LEGS.DUALGATE, LEGS.DUALGATE_ENCLOSURE


def add_leaf(layout, path):
    """Copy masks without the seed's internal pin texts; the resistor gains its dualgate.

    The LVS deck derives the _6p0 resistor as poly2 & res_mk & resistor &
    dualgate; DV.8 wants the dualgate to enclose every poly2 by 0.4 um
    (layout/demo_legs/generate.py does the same for the ballast).
    """
    leaf = seed_leaf(layout, path)
    if path.stem in RES:
        poly = db.Region(leaf.begin_shapes_rec(layout.layer(30, 0))).bbox()
        enclosure = round(DUALGATE_ENCLOSURE / layout.dbu)
        leaf.shapes(layout.layer(DUALGATE, 0)).insert(poly.enlarged(enclosure, enclosure))
    return leaf


def r3(value: float) -> float:
    """A coordinate on the stream's 1 nm write grid."""
    return round(value, 3)


def generate_devices(work):
    for name, (model, length, width, fingers) in MOS.items():
        LEGS.run_klt_seed(KLT, work, ["mos_array"], mos_seed_params(model, length, width, fingers=fingers), name)
    for name, (model, length, width) in RES.items():
        params = dict(length_um=length, width_um=width, spacing_um=0.5, num=1,
                      dummy=0, rows=1, series=False, flavor="2k", snap=True)
        LEGS.run_klt_seed(KLT, work, ["res_array"], params, name)


def leaf_of(model, length, width):
    """The drawn MOS leaf for a schematic size and its finger count."""
    for name, (known, draw_length, draw_width, fingers) in MOS.items():
        if (known, draw_length, draw_width) == (model, length, width):
            return name, fingers
    raise ValueError(f"No {model} W={width:g} L={length:g} leaf")


def kind_of(model, length, width):
    if model.startswith("ppolyf"):
        return next(n for n, v in RES.items() if v == (model, length, width))
    return leaf_of(model, length, width)[0]


def terminals(kind, work, nets):
    """Metal1 contacts and the Metal2 escape x for each real terminal."""
    if kind in RES:
        (a, b), ports = nets[:2], {p["name"]: p for p in json.loads((work / (kind + ".json")).read_text())["ports"]}
        out = []
        for pin, net, dx in (("R0_A", a, -0.30), ("R0_B", b, 0.32)):
            x, y = ports[pin]["x_um"], ports[pin]["y_um"]
            out.append((net, x, y, x + dx))
        return out
    return mos_terminals(work, kind, nets)


def devices():
    """The block's flat device list grouped by row.

    ``{row: [(instance, terminals, model, length, width, fingers)]}``, every
    row in netlist order, so the drawn rows read like the schematic.
    """
    _, defaults, calls = LEGS.subckt(TOP)
    groups = {name: [] for name, _ in ROWS}
    for call in calls:
        model, nodes, fields = LEGS.model_of(call)
        instance, size = call[0][1:], LEGS.sizes(fields, defaults)
        length = size["r_length"] if model.startswith("ppolyf") else size["L"]
        width = size["r_width"] if model.startswith("ppolyf") else size["W"]
        row = next(name for name, holds in ROWS if holds(instance, model))
        fingers = 1 if model.startswith("ppolyf") else leaf_of(model, length, width)[1]
        groups[row].append((instance, nodes, model, length, width, fingers))
    return groups


def reference(groups):
    """The LVS reference: one flat subcircuit, its devices in schematic order."""
    flat = {row[0]: row for rows in groups.values() for row in rows}
    _, _, calls = LEGS.subckt(TOP)
    lines = [".subckt " + TOP + " " + " ".join(INTERFACE)]
    for call in calls:
        instance, nodes, model, length, width, fingers = flat[call[0][1:]]
        lines.append(LEGS.reference_line(instance, nodes, model, length, width, fingers))
    lines.append(".ends")
    return "\n".join(lines) + "\n"


def plan(groups, work):
    """Where every leaf, channel and lane goes, before anything is drawn."""
    rows, y = [], 1.0
    for name, _holds in ROWS:
        right, leaves, endpoints, row_nets, top = 0.0, [], [], [], y
        for instance, nodes, model, length, width, _fingers in groups[name]:
            kind = kind_of(model, length, width)
            bounds = seed_box(work, kind)
            x = right - bounds.left + DEVICE_SPACE
            right = x + bounds.right + DEVICE_SPACE
            y0 = y - bounds.bottom
            top = max(top, y0 + bounds.top)
            leaves.append((instance, kind, x, y0))
            for net, px, py, lane in terminals(kind, work, nodes):
                # (net, contacted Metal1 pin, Metal2 escape lane) in block coordinates
                endpoints.append((net, r3(px + x), r3(py + y0), r3(lane + x)))
                if net not in row_nets:
                    row_nets.append(net)
        order = [net for net in LANE_NETS if net in row_nets] + [net for net in row_nets if net not in LANE_NETS]
        band = {net: r3(top + 2.0 + TRACK_PITCH * i) for i, net in enumerate(order)}
        rows.append({"name": name, "leaves": leaves, "endpoints": endpoints, "band": band, "right": r3(right + 1.0)})
        y = max(band.values()) + ROW_GAP
    margin = max(row["right"] for row in rows) + MARGIN
    lane_x = {net: r3(margin + LANE_PITCH * i) for i, net in enumerate(LANE_NETS)}
    return rows, lane_x, r3(max(row["band"][net] for row in rows for net in row["band"]) + PIN_GAP)


def seed_box(work, kind):
    """Bounding box of a seed leaf as the block sees it (um, seed frame)."""
    layout = db.Layout()
    layout.read(str(work / (kind + ".gds")))
    return layout.top_cell().dbbox()


def draw(layout, work, groups):
    """Place and route the block; -> (rows, lane_x, pin_y)."""
    top = layout.create_cell(TOP)
    rows, lane_x, pin_y = plan(groups, work)
    tracks = {net: [] for net in LANE_NETS}
    for row in rows:
        band = row["band"]
        for instance, kind, x, y0 in row["leaves"]:
            cell = layout.cell(kind) or add_leaf(layout, work / (kind + ".gds"))
            top.insert(db.DCellInstArray(cell.cell_index(), db.DTrans(db.DVector(x, y0)))).set_property(1, instance)
        for net, px, py, lane in row["endpoints"]:
            via(layout, top, 36, 35, px, py)
            wire(layout, top, 36, px, py, lane, py)
            wire(layout, top, 36, lane, py, lane, band[net])
            via(layout, top, 42, 38, lane, band[net])
        for net, by in band.items():
            left = 1.0 if net in lane_x else min(lane for n, _px, _py, lane in row["endpoints"] if n == net)
            end = (lane_x[net] if net in lane_x
                   else max(lane for n, _px, _py, lane in row["endpoints"] if n == net) + 1.0)
            wire(layout, top, 42, left, by, end, by)
            if net in lane_x:
                tracks[net].append(by)
    for net, lane in lane_x.items():
        end = pin_y if net in INTERFACE else max(tracks[net])
        wire(layout, top, 46, lane, min(tracks[net]), lane, end)
        for by in tracks[net]:
            via(layout, top, 46, 40, lane, by)
        if net in INTERFACE:
            wire(layout, top, 46, lane, end, lane, end, PIN_PAD)
            top.shapes(layout.layer(46, 10)).insert(db.DText(net, lane, end))
    return rows, lane_x, pin_y


def outline(destination, rows, lane_x, pin_y):
    """The block's geometry record: size and revision, rows, lanes, pins and a
    probe point on every net (check.py reads these against the committed GDS)."""
    path = destination / f"{TOP}.gds"
    layout = db.Layout()
    layout.read(str(path))
    box = layout.top_cell().dbbox()
    width, height = round(box.width(), 3), round(box.height(), 3)
    probes = {net: [] for net in LANE_NETS}
    for row in rows:
        for net, by in row["band"].items():
            # a lane net is probed where its lane meets the channel; a net of
            # one row, on its channel above each of its terminals
            points = [(lane_x[net], by)] if net in lane_x else \
                [(lane, by) for n, _px, _py, lane in row["endpoints"] if n == net]
            probes.setdefault(net, []).extend([list(point) for point in points])
    for net in INTERFACE:
        probes[net].append([lane_x[net], pin_y])
    record = {
        "cell": TOP,
        "bbox_um": [0.0, 0.0, width, height],
        "width_um": width, "height_um": height, "area_um2": round(width * height, 3),
        "gds_sha256": digest(path),
        "rows": [{"name": row["name"], "devices": len(row["leaves"]), "right_um": row["right"],
                  "channels": len(row["band"]),
                  "leaves": [leaf for leaf, _kind, _x, _y in row["leaves"]]} for row in rows],
        "lanes": lane_x,
        "pins": {net: [lane_x[net], pin_y] for net in INTERFACE},
        "pin_layer": "46/10",
        "probes": probes,
        "inputs": {name: digest(ROOT / name) for name in (
            "design/cells/test_path.sch", "design/netlists/test_path.spice")},
    }
    (destination / "outline.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    return record


def build(destination, work):
    layout = db.Layout()
    layout.dbu = 0.0005
    groups = devices()
    rows, lane_x, pin_y = draw(layout, work, groups)
    write_gds(layout, destination / f"{TOP}.gds", dbu=0.001)
    (destination / "reference.spice").write_text(reference(groups))
    return outline(destination, rows, lane_x, pin_y)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path, help="Write the stream and records under DIR")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        generate_devices(work)
        destination = work / "out" if args.check else (args.output or HERE)
        destination.mkdir(parents=True, exist_ok=True)
        build(destination, work)
        if args.check:
            for item in (f"{TOP}.gds", "reference.spice", "outline.json"):
                path = HERE / item
                if path.suffix == ".gds":
                    check_stream(path, destination / item)
                elif path.read_bytes() != (destination / item).read_bytes():
                    raise SystemExit(f"Regeneration differs for {item}")
            print(f"ok: {TOP} regenerates byte for byte")


if __name__ == "__main__":
    main()
