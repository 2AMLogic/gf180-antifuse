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
import getpass
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
NETLISTS = ROOT / "design/netlists"
KLT = Path(sys.executable).with_name("klt")
LEGS = ("program_leg", "read_leg")
TOP = "demo_legs"
# Interface of the composed block in schematic order; BLG_I is the Region I
# global bit/plate bus name the legs connect to.
INTERFACE = ("PROG_EN", "READ_EN", "VDD", "VSS", "BLG_I", "VPP", "VCLAMP", "IREF", "RDATA")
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
DUALGATE = 55
DUALGATE_ENCLOSURE = 0.4


def tag(value):
    text = f"{value:g}"
    return text.replace(".", "p") if value >= 1 else "0" + text[2:].replace(".", "")


def leaf_name(model, length, width):
    family = "ppolyf_u_2k_6p0" if model.startswith("ppolyf") else model
    return f"{family}_w{tag(width)}_l{tag(length)}"


def leaf_of(model, length, width):
    """The drawn MOS leaf for a schematic size and its finger count."""
    for name, (known, draw_length, draw_width, fingers) in MOS.items():
        if (known, draw_length, draw_width) == (model, length, width):
            return name, fingers
    raise ValueError(f"No {model} W={width:g} L={length:g} leaf")


def generate_devices(work):
    # The PDK reads USER while registering its external KLayout PCell library.
    env = dict(os.environ)
    env.setdefault("USER", getpass.getuser())
    for name, (model, length, width, fingers) in MOS.items():
        flavor = model.split("_")[0]
        params = dict(w_um=width / fingers, l_um=length, fingers=fingers, rows=1, cols=1, dummy=0,
                      flavor=flavor, gate_contact=True, add_guard_ring=True,
                      ring_gap_side="E", ring_gap_um=1.0, ring_gap_offset_um=-0.7)
        if model.endswith("_06v0"):
            params["voltage_flavor"] = "medium_voltage"
            if flavor == "pfet":
                params["ring_padding_um"] = 1.29
        run_seed(work, env, "mos_array", params, name)
    for name, (model, length, width) in RES.items():
        params = dict(length_um=length, width_um=width, spacing_um=0.5, num=1,
                      dummy=0, rows=1, series=False, flavor="2k", snap=True)
        run_seed(work, env, "res_array", params, name)


def run_seed(work, env, generator, params, name):
    args = [generator, "--pdk", "gf180mcuA", "--params", json.dumps(params), "--cell-name", name,
            "-o", str(work / (name + ".gds")), "--format", "json"]
    result = subprocess.run([KLT, "gen", *args], capture_output=True, text=True, env=env)
    if result.returncode:
        raise RuntimeError(f"Could not generate {name}: {result.stderr}")
    (work / (name + ".json")).write_text(result.stdout)


def add_leaf(layout, path):
    """Copy masks without the seed's internal pin texts."""
    source = db.Layout()
    source.read(str(path))
    source.top_cell().flatten(-1, True)
    for index in source.layer_indices():
        if source.get_info(index).datatype == 10:
            source.top_cell().shapes(index).clear()
    leaf = layout.create_cell(path.stem)
    # The primitive-only PDK can emit 1 nm units while an installation with
    # technology LEF emits 0.5 nm. Copy the physical tree across these grids.
    leaf.copy_tree(source.top_cell())
    if path.stem in RES:
        # The LVS deck derives the _6p0 resistor as poly2 & res_mk & resistor
        # & dualgate; DV.8 wants the dualgate to enclose every poly2 by 0.4 um.
        poly = db.Region(leaf.begin_shapes_rec(layout.layer(30, 0))).bbox()
        enclosure = round(DUALGATE_ENCLOSURE / layout.dbu)
        leaf.shapes(layout.layer(DUALGATE, 0)).insert(poly.enlarged(enclosure, enclosure))
    return leaf


def wire(layout, cell, metal, x, y, end_x, end_y, width=0.42):
    if x != end_x and y != end_y:
        raise ValueError("Routes must be orthogonal")
    half = width / 2
    bounds = db.DBox(min(x, end_x) - half, min(y, end_y) - half,
                     max(x, end_x) + half, max(y, end_y) + half)
    cell.shapes(layout.layer(metal, 0)).insert(bounds)


def subckt(name):
    lines = [line.split() for line in (NETLISTS / (name + ".spice")).read_text().splitlines()]
    head = next(words for words in lines if words[:2] == [".subckt", name])
    ports = [token for token in head[2:] if "=" not in token]
    defaults = {key: float(value.rstrip("u")) for key, value in
                (token.split("=") for token in head[2:] if "=" in token)}
    calls = [words for words in lines if words and words[0].startswith("X")]
    return ports, defaults, calls


def sizes(fields, defaults):
    # Quoted area expressions carry spaces; only the key=value tokens matter.
    out = {}
    for key, value in (field.split("=", 1) for field in fields if "=" in field):
        if key in ("L", "W", "r_length", "r_width"):
            out[key] = defaults[value.rstrip("u")] if value.rstrip("u") in defaults else float(value.rstrip("u"))
    return out


def model_of(call):
    """The called primitive and its node list, whatever the terminal count."""
    for index, token in enumerate(call[1:], start=1):
        if token.startswith(("nfet_", "pfet_", "ppolyf_")) or token == "leg_interlock":
            return call[index], call[1:index], call[index + 1:]
    raise ValueError(f"No primitive in {call[0]}")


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


def reference_line(instance, nets, model, length, width, fingers=1):
    if model.startswith("ppolyf"):
        return f"X{instance} {' '.join(nets)} {model} r_width={width:g}u r_length={length:g}u m=1"
    return f"X{instance} {' '.join(nets)} {model} L={length:g}u W={width:g}u nf={fingers} m=1"


def device_terminals(kind, work, nets):
    """Metal1 contacts and the Metal2 escape x for each real terminal."""
    if kind in RES:
        (a, b), ports = nets[:2], {p["name"]: p for p in json.loads((work / (kind + ".json")).read_text())["ports"]}
        terminals = []
        for pin, net, dx in (("R0_A", a, -0.30), ("R0_B", b, 0.32)):
            x, y = ports[pin]["x_um"], ports[pin]["y_um"]
            terminals.append((net, x, y, x + dx))
        return terminals
    drain, gate, source, body = nets
    ports = {p["name"]: p for p in json.loads((work / (kind + ".json")).read_text())["ports"]}
    terminals = []
    for pin, net, dx in (("U0_S", source, -0.30), ("U0_D", drain, 0.32),
                         ("U0_G", gate, 0), ("TAP_W", body, -0.55)):
        x, y = ports[pin]["x_um"], ports[pin]["y_um"]
        terminals.append((net, x, y, x + dx))
    return terminals


def draw_leg(leg, work, destination):
    ports, _, _ = subckt(leg)
    rows = devices(leg)
    layout = db.Layout()
    layout.dbu = 0.0005
    top = layout.create_cell(leg)
    reference = [".subckt " + leg + " " + " ".join(ports)]
    right = 0.
    first_x = None
    endpoints = []
    nets = list(ports)
    pin_of = {"BL": "BLG_I"}

    def via(upper, cut, x, y):
        wire(layout, top, cut, x, y, x, y, 0.26)
        wire(layout, top, upper, x, y, x, y)

    for instance, nets_of_device, model, length, width in rows:
        if model.startswith("ppolyf"):
            kind, fingers = next(n for n, v in RES.items() if v == (model, length, width)), 1
        else:
            kind, fingers = leaf_of(model, length, width)
        cell = layout.cell(kind) or add_leaf(layout, work / (kind + ".gds"))
        bounds = cell.dbbox()
        x, y = right - bounds.left + 1.2, 1.0 - bounds.bottom
        first_x = first_x if first_x is not None else x
        right = x + bounds.right + 1.2
        placement = top.insert(db.DCellInstArray(cell.cell_index(), db.DTrans(db.DVector(x, y))))
        placement.set_property(1, instance)
        for net, px, py, lane in device_terminals(kind, work, nets_of_device):
            via(36, 35, px + x, py + y)
            wire(layout, top, 36, px + x, py + y, lane + x, py + y)
            endpoints.append((net, lane + x, py + y))
            if net not in nets:
                nets.append(net)
        reference.append(reference_line(instance, nets_of_device, model, length, width, fingers))
    buses = {net: round(top.dbbox().top + 2 + 1.25 * i, 3) for i, net in enumerate(nets)}
    pins = {}
    for net, x, y in endpoints:
        wire(layout, top, 36, x, y, x, buses[net])
        via(42, 38, x, buses[net])
    for net, y in buses.items():
        # Interface channels span the whole row so the pin lanes line up.
        public = net in ports and pin_of.get(net, net) in INTERFACE
        left = 1.0 if public else min(x for n, x, _ in endpoints if n == net)
        wire(layout, top, 42, left, y, right + 1, y)
        if net in ports:
            x = first_x + PIN_PITCH * (1 + INTERFACE.index(pin_of.get(net, net))) if public else right + 1
            pins[net] = (x, y)
            top.shapes(layout.layer(42, 10)).insert(db.DText(net, x, y))
    reference.append(".ends")
    dest = destination / leg
    dest.mkdir(exist_ok=True)
    (dest / "reference.spice").write_text("\n".join(reference) + "\n")
    options = db.SaveLayoutOptions()
    options.dbu = 0.001
    options.gds2_write_timestamps = False
    layout.write(str(dest / (leg + ".gds")), options)
    return pins, reference


def import_master(layout, name, directory):
    original = db.Layout()
    original.read(str(directory / name / (name + ".gds")))
    src = original.top_cell()
    if original.dbu != layout.dbu or src.name != name:
        raise ValueError(f"Different grid or master name in {name}")
    pins = {}
    for metal in (34, 36, 42, 46, 81):
        index = original.layer(metal, 10)
        for text in db.Texts(src.shapes(index)).each():
            if text.string in pins:
                raise ValueError(f"Duplicate {name} port {text.string}")
            pins[text.string] = (metal, text.x * original.dbu, text.y * original.dbu)
        # Replace only the top-level terminals. Internal conductor masks remain.
        src.shapes(index).clear()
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
    # copy_tree traverses KLayout's spatial index in platform-dependent
    # order. Restore the generator's placement order before the GDS writer.
    instances = sorted(((i.cell_inst, i.prop_id) for i in dest.each_inst()),
                       key=lambda row: (row[0].trans.disp.y, row[0].trans.disp.x))
    dest.clear_insts()
    for placement, properties in instances:
        dest.insert(placement, properties)
    return dest, pins


def compose(destination):
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(TOP)
    masters, terminals, references = {}, {}, []
    for leg in LEGS:
        masters[leg], terminals[leg] = import_master(layout, leg, destination)
        references.append((destination / leg / "reference.spice").read_text().strip())
    interfaces = {leg: subckt(leg)[0] for leg in LEGS}
    renamed = {"BL": "BLG_I"}
    for leg in LEGS:
        if set(interfaces[leg]) != set(terminals[leg]):
            raise ValueError(f"{leg} terminals differ from its SPICE interface")
    references.append(".subckt " + TOP + " " + " ".join(INTERFACE))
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
            if name in INTERFACE:
                lanes.setdefault(name, []).append((leg, x, y + placed[leg]))
    for name in INTERFACE:
        sites = lanes[name]
        xs = {round(x, 3) for _, x, _ in sites}
        if len(xs) != 1:
            raise ValueError(f"{name} pin lanes differ between the legs: {sorted(xs)}")
        x = xs.pop()
        for _, _, y in sites:
            wire(layout, top, 40, x, y, x, y, 0.26)
            wire(layout, top, 46, x, y, x, y)
        if len(sites) == 2:
            ys = sorted(y for _, _, y in sites)
            wire(layout, top, 46, x, ys[0], x, ys[1])
        top.shapes(layout.layer(42, 10)).insert(db.DText(name, x, max(y for _, _, y in sites)))
    references.append(".ends")
    (destination / "reference.spice").write_text("\n".join(references) + "\n")
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(destination / (TOP + ".gds")), options)
    return references


# The unrouted allowance PR #599 reserves for both legs, the interlock and the
# local interface (scripts/size_demo_variant.py LEG_WIDTH, LEG_HEIGHT).
ALLOWANCE = {"width_um": 200, "height_um": 50, "source": "scripts/size_demo_variant.py on PR #599 at 5a79b9e7"}


def footprint(destination):
    """Measured size and revision of the routed block beside the allowance."""
    def measure(name, path):
        layout = db.Layout()
        layout.read(str(path))
        box = layout.top_cell().dbbox()
        width, height = round(box.width(), 3), round(box.height(), 3)
        return {"gds": path.relative_to(destination).as_posix(),
                "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "width_um": width, "height_um": height, "area_um2": round(width * height, 3)}

    block = measure(TOP, destination / (TOP + ".gds"))
    legs = {leg: measure(leg, destination / leg / (leg + ".gds")) for leg in LEGS}
    area = ALLOWANCE["width_um"] * ALLOWANCE["height_um"]
    record = {"block": block, "legs": legs, "allowance": {**ALLOWANCE, "area_um2": area},
              "delta": {key + "_um": round(block[key + "_um"] - ALLOWANCE[key + "_um"], 3)
                        for key in ("width", "height")}}
    record["delta"]["area_um2"] = round(block["area_um2"] - area, 3)
    (destination / "footprint.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def check_stream(expected, generated):
    if expected.read_bytes() == generated.read_bytes():
        return
    first, second = db.Layout(), db.Layout()
    first.read(str(expected))
    second.read(str(generated))
    differ = db.LayoutDiff()
    if first.dbu == second.dbu and differ.compare(first, second, db.LayoutDiff.WithMetaInfo, 0):
        print(f"{expected.name}: identical hierarchy, masks and pin text in different record order")
        return
    raise ValueError(f"{expected.name}: hierarchy, shape properties or text differs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path, help="Write the streams under DIR")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        generate_devices(work)
        destination = work / "out" if args.check else (args.output or HERE)
        destination.mkdir(parents=True, exist_ok=True)
        for leg in LEGS:
            draw_leg(leg, work, destination)
        compose(destination)
        footprint(destination)
        if args.check:
            for item in [*(f"{leg}/{leg}.gds" for leg in LEGS), *(f"{leg}/reference.spice" for leg in LEGS),
                         f"{TOP}.gds", "reference.spice", "footprint.json"]:
                path = HERE / item
                if path.suffix == ".gds":
                    check_stream(path, destination / item)
                elif path.read_bytes() != (destination / item).read_bytes():
                    raise SystemExit(f"Regeneration differs for {item}")


if __name__ == "__main__":
    main()
