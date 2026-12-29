# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Generate the Run 3 demo's program and read legs from the committed leg schematics.

Each leg is one row of real PDK devices in netlist order: the shared
leg_interlock instantiated flat, then the leg's own transistors and ballast.
Metal1 reaches the contacted terminals, Metal2 escapes each terminal to a
vertical lane, and Metal3 carries one horizontal channel per net. Every
interface net has its pin on a fixed x lane shared by both legs, so demo_legs
stacks the legs and joins them with straight Metal4 runs.
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
KLT = Path(sys.executable).with_name("klt")
sys.path.insert(0, str(HERE.parent))
from gds_helpers import (add_leaf, check_stream, read_top_pins, sort_instances_yx, via, wire,
                         write_gds)
from native_deck import (device_terminals, digest, generate_devices, leaf_of, model_of,
                         reference_line, sizes, subckt)

LEGS = ("program_leg", "read_leg")
TOP = "demo_legs"
# Interface of the composed block in schematic order; BLG_I is the Region I
# global bit/plate bus name the legs connect to.
INTERFACE = ("PROG_EN", "READ_EN", "VDD", "VSS", "BLG_I", "VPP", "VCLAMP", "IREF", "RDATA", "RB_TOP")
PIN_PITCH = 3.0
LEG_GAP = 6.0
# Leaf name -> (model, drawn L, drawn W, fingers). Every size is a committed
# default; the wide switches are folded so one finger stays near 4 um.
MOS = {
    "nfet_03v3_w1_l028": ("nfet_03v3", 0.28, 1.0, 1),
    "nfet_03v3_w2_l1": ("nfet_03v3", 1.0, 2.0, 1),
    "nfet_03v3_w4_l028": ("nfet_03v3", 0.28, 4.0, 1),
    "pfet_03v3_w2_l028": ("pfet_03v3", 0.28, 2.0, 1),
    "pfet_03v3_w4_l1": ("pfet_03v3", 1.0, 4.0, 1),
    "nfet_06v0_w2_l07": ("nfet_06v0", 0.7, 2.0, 1),
    "nfet_06v0_w10_l07": ("nfet_06v0", 0.7, 10.0, 5),
    "pfet_06v0_w05_l07": ("pfet_06v0", 0.7, 0.5, 1),
    "pfet_06v0_w20_l07": ("pfet_06v0", 0.7, 20.0, 5),
}
# The 6.0 V-area poly resistor: a ppolyf_u_2k body inside the dualgate region.
RES = {"ppolyf_u_2k_6p0_w2_l7p5": ("ppolyf_u_2k_6p0", 7.5, 2.0)}


def devices(leg):
    """The leg's flat device list: (instance, terminals, model, length, width)."""
    _, defaults, calls = subckt(leg)
    il_ports, il_defaults, il_calls = subckt("leg_interlock")
    out = []
    for call in calls:
        model, nodes, fields = model_of(call)
        if model == "leg_interlock":
            # The interlock's own parameters are bound to the leg's by name.
            bound = {key: defaults[value.rstrip("u")] for key, value in
                     (field.split("=") for field in fields if field != "m=1")}
            actual = dict(zip(il_ports, nodes, strict=True))
            for inner in il_calls:
                inner_model, inner_nodes, inner_fields = model_of(inner)
                size = sizes(inner_fields, {**il_defaults, **bound})
                nets = [actual.get(net, "IL_" + net.upper()) for net in inner_nodes]
                out.append(("IL_" + inner[0][1:], nets, inner_model, size["L"], size["W"]))
        else:
            size = sizes(fields, defaults)
            out.append((call[0][1:], nodes, model, size["r_length"] if model.startswith("ppolyf") else size["L"],
                        size["r_width"] if model.startswith("ppolyf") else size["W"]))
    return out


def draw_leg(leg, work, destination, *, resistors=RES, rows=None, ports=None, interface=INTERFACE):
    if ports is None:
        ports = subckt(leg)[0]
    rows = devices(leg) if rows is None else rows
    layout = db.Layout()
    layout.dbu = 0.0005
    top = layout.create_cell(leg)
    reference = [".subckt " + leg + " " + " ".join(ports)]
    right = 0.
    first_x = None
    endpoints = []
    nets = list(ports)
    pin_of = {"BL": "BLG_I"}

    for instance, nets_of_device, model, length, width in rows:
        if model.startswith("ppolyf"):
            kind, fingers = next(n for n, v in resistors.items() if v == (model, length, width)), 1
        else:
            kind, fingers = leaf_of(model, length, width, MOS)
        cell = layout.cell(kind) or add_leaf(layout, work / (kind + ".gds"), resistors=resistors)
        bounds = cell.dbbox()
        x, y = right - bounds.left + 1.2, 1.0 - bounds.bottom
        first_x = first_x if first_x is not None else x
        right = x + bounds.right + 1.2
        placement = top.insert(db.DCellInstArray(cell.cell_index(), db.DTrans(db.DVector(x, y))))
        placement.set_property(1, instance)
        for net, px, py, lane in device_terminals(kind, work, nets_of_device, resistors):
            via(layout, top, 36, 35, px + x, py + y)
            wire(layout, top, 36, px + x, py + y, lane + x, py + y)
            endpoints.append((net, lane + x, py + y))
            if net not in nets:
                nets.append(net)
        reference.append(reference_line(instance, nets_of_device, model, length, width, fingers))
    buses = {net: round(top.dbbox().top + 2 + 1.25 * i, 3) for i, net in enumerate(nets)}
    pins = {}
    for net, x, y in endpoints:
        wire(layout, top, 36, x, y, x, buses[net])
        via(layout, top, 42, 38, x, buses[net])
    for net, y in buses.items():
        # Interface channels span the whole row so the pin lanes line up.
        public = net in ports and pin_of.get(net, net) in interface
        left = 1.0 if public else min(x for n, x, _ in endpoints if n == net)
        wire(layout, top, 42, left, y, right + 1, y)
        if net in ports:
            x = first_x + PIN_PITCH * (1 + interface.index(pin_of.get(net, net))) if public else right + 1
            pins[net] = (x, y)
            top.shapes(layout.layer(42, 10)).insert(db.DText(net, x, y))
    reference.append(".ends")
    dest = destination / leg
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "reference.spice").write_text("\n".join(reference) + "\n")
    write_gds(layout, dest / (leg + ".gds"), dbu=0.001)
    return pins, reference


def import_master(layout, name, directory):
    original, src, pins = read_top_pins(directory / name / (name + ".gds"), name, layout.dbu)

    def place(cell, inst):
        array = inst.cell_inst
        array.cell_index = layout.cell(inst.cell.name).cell_index()
        placed = cell.insert(array)
        if inst.property(1) is not None:
            placed.set_property(1, inst.property(1))

    # Both legs use the same device leaves; share one copy of each master.
    def copy_cell(source_cell):
        shared = layout.cell(source_cell.name)
        if shared is not None:
            return shared
        target = layout.create_cell(source_cell.name)
        for index in original.layer_indices():
            target.shapes(layout.layer(original.get_info(index))).insert(source_cell.shapes(index))
        for inst in source_cell.each_inst():
            place(target, inst)
        return target
    for inst in src.each_inst():
        copy_cell(inst.cell)
    dest = layout.create_cell(name)
    for index in original.layer_indices():
        if original.get_info(index).datatype != 10:
            dest.shapes(layout.layer(original.get_info(index))).insert(src.shapes(index))
    for inst in src.each_inst():
        place(dest, inst)
    sort_instances_yx(dest)
    return dest, pins


def compose(destination, *, interface=INTERFACE):
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(TOP)
    masters, terminals, references = {}, {}, []
    interfaces = {}
    for leg in LEGS:
        masters[leg], terminals[leg] = import_master(layout, leg, destination)
        reference = (destination / leg / "reference.spice").read_text().strip()
        references.append(reference)
        interfaces[leg] = reference.splitlines()[0].split()[2:]
    renamed = {"BL": "BLG_I"}
    for leg in LEGS:
        if set(interfaces[leg]) != set(terminals[leg]):
            raise ValueError(f"{leg} terminals differ from its SPICE interface")
    references.append(".subckt " + TOP + " " + " ".join(interface))
    order = {leg: "PG" if leg == "program_leg" else "RD" for leg in LEGS}
    placed = {}
    bottom = 0.
    for leg in LEGS:
        box = masters[leg].dbbox()
        y = bottom - box.bottom
        top.insert(db.DCellInstArray(masters[leg].cell_index(), db.DTrans(db.DVector(0, y)))).set_property(1, "X" + order[leg])
        placed[leg] = y
        bottom = y + box.top + LEG_GAP
        references.append(" ".join(["X" + order[leg], *(renamed.get(p, p) for p in interfaces[leg]), leg]))
    lanes = {}
    for leg in LEGS:
        for pin, (metal, x, y) in terminals[leg].items():
            name = renamed.get(pin, pin)
            if name in interface:
                lanes.setdefault(name, []).append((leg, x, y + placed[leg]))
    for name in interface:
        sites = lanes[name]
        xs = {round(x, 3) for _, x, _ in sites}
        if len(xs) != 1:
            raise ValueError(f"{name} pin lanes differ between the legs: {sorted(xs)}")
        x = xs.pop()
        for _, _, y in sites:
            via(layout, top, 46, 40, x, y)
        if len(sites) == 2:
            ys = sorted(y for _, _, y in sites)
            wire(layout, top, 46, x, ys[0], x, ys[1])
        top.shapes(layout.layer(42, 10)).insert(db.DText(name, x, max(y for _, _, y in sites)))
    references.append(".ends")
    (destination / "reference.spice").write_text("\n".join(references) + "\n")
    write_gds(layout, destination / (TOP + ".gds"))
    return references


# The unrouted allowance PR #599 reserves for both legs, the interlock and the
# local interface (scripts/size_demo_variant.py LEG_WIDTH, LEG_HEIGHT).
ALLOWANCE = {"width_um": 200, "height_um": 50, "source": "scripts/size_demo_variant.py on PR #599 at 5a79b9e7"}


def footprint(destination):
    """Measured size and revision of the routed block beside the allowance."""
    def measure(path):
        layout = db.Layout()
        layout.read(str(path))
        box = layout.top_cell().dbbox()
        width, height = round(box.width(), 3), round(box.height(), 3)
        return {"gds": path.relative_to(destination).as_posix(),
                "sha256": digest(path),
                "width_um": width, "height_um": height, "area_um2": round(width * height, 3)}

    block = measure(destination / (TOP + ".gds"))
    legs = {leg: measure(destination / leg / (leg + ".gds")) for leg in LEGS}
    area = ALLOWANCE["width_um"] * ALLOWANCE["height_um"]
    record = {"block": block, "legs": legs, "allowance": {**ALLOWANCE, "area_um2": area},
              "delta": {key + "_um": round(block[key + "_um"] - ALLOWANCE[key + "_um"], 3)
                        for key in ("width", "height")}}
    record["delta"]["area_um2"] = round(block["area_um2"] - area, 3)
    (destination / "footprint.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def nine_port(destination, work):
    """The nine-port revision the Run 3 assemblies place: the same legs without ``RB_TOP``.

    Its port lists are those of the committed nine_port/reference.spice.
    """
    ports = {line.split()[1]: line.split()[2:]
             for line in (HERE / "nine_port/reference.spice").read_text().splitlines()
             if line.startswith(".subckt ")}
    with tempfile.TemporaryDirectory() as temp:
        legs = Path(temp)
        for leg in LEGS:
            draw_leg(leg, work, legs, ports=ports[leg], interface=ports[TOP])
        compose(legs, interface=ports[TOP])
        record = footprint(legs)
        destination.mkdir(parents=True, exist_ok=True)
        for name in (TOP + ".gds", "reference.spice"):
            (destination / name).write_bytes((legs / name).read_bytes())
    (destination / "footprint.json").write_text(json.dumps({"block": record["block"]}, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path, help="Write the streams under DIR")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        generate_devices(KLT, work, MOS, RES)
        destination = work / "out" if args.check else (args.output or HERE)
        destination.mkdir(parents=True, exist_ok=True)
        for leg in LEGS:
            draw_leg(leg, work, destination)
        compose(destination)
        footprint(destination)
        nine_port(destination / "nine_port", work)
        if args.check:
            for item in [*(f"{leg}/{leg}.gds" for leg in LEGS), *(f"{leg}/reference.spice" for leg in LEGS),
                         f"{TOP}.gds", "reference.spice", "footprint.json",
                         *(f"nine_port/{name}" for name in (f"{TOP}.gds", "reference.spice", "footprint.json"))]:
                path = HERE / item
                if path.suffix == ".gds":
                    check_stream(path, destination / item)
                elif path.read_bytes() != (destination / item).read_bytes():
                    raise SystemExit(f"Regeneration differs for {item}")


if __name__ == "__main__":
    main()
