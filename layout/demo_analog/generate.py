# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Route the Run 3 demo's program and read legs to the 3 x 3 array (issue #634).

Composes the two committed blocks -- layout/demo_legs/demo_legs.gds and
layout/array_3x3/array_3x3.gds -- into one analog assembly, `demo_analog`,
and connects them on Metal5 following the array's public pin map
(layout/array_3x3/README.md):

  * the legs' shared bit-line pin `BLG_I` rises from the legs' pin to the
    array's `BLG_I` channel and joins its west end;
  * the legs' `VSS` pin rises to the array's `VSS` channel and joins its
    west end, the body spine;
  * the array's `PLG_I` channel, the selected row's plate return, is tied to
    the `VSS` channel by one riser at its east end, clear of every other
    channel -- the plate return reaches VSS through `PLG_I`.

The legs sit west of the array with their top flush with the array's device
top, below the array's routing channels. The two runs and the seven leg pins
that stay local rise on Metal5 only; each leg pin's own Metal4 pad is
extended by RISE so its Via4 does not stack on the pin's Via3. The
interlocks, the single `VPP` input and `RDATA` are the legs' own and are not
redrawn. `BLG_I` stays a pin of the assembly so the shared line can be
observed and held. Nothing inside either block changes.

Writes demo_analog.gds, reference.spice and outline.json beside this script.
`--check` regenerates into a scratch directory and byte-compares.
"""
import argparse
import hashlib
import json
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
TOP = "demo_analog"
LEGS, ARRAY = "demo_legs", "array_3x3"
BLOCKS = {LEGS: LAYOUT / LEGS / f"{LEGS}.gds", ARRAY: LAYOUT / ARRAY / f"{ARRAY}.gds"}
REFERENCES = {LEGS: LAYOUT / LEGS / "reference.spice", ARRAY: LAYOUT / ARRAY / "reference.spice"}
PIN_LAYER = {LEGS: 42, ARRAY: 81}          # the layer each block's pin text sits on
# The assembly's interface: the legs' own pins, the array's public selects and
# supplies, and the shared bit line, which both blocks drive.
INTERFACE = ("PROG_EN", "READ_EN", "RSEL_0", "RSEL_1", "RSEL_2", "CSEL_0", "CSEL_1", "CSEL_2",
             "BLG_I", "VDD", "VPP", "VCLAMP", "IREF", "RDATA", "VDDH_I", "VDDL", "VSS")
LEG_INTERFACE = ("PROG_EN", "READ_EN", "VDD", "VSS", "BLG_I", "VPP", "VCLAMP", "IREF", "RDATA")
ARRAY_INTERFACE = ("RSEL_0", "RSEL_1", "RSEL_2", "CSEL_0", "CSEL_1", "CSEL_2", "BLG_I", "PLG_I",
                   "VDDH_I", "VDDL", "VSS")
GAP = 10.0        # um, between the legs' east edge and the array's west edge
RISE = 1.0        # um of Metal4 above a leg pin before its Via4
STUB = 2.5        # um of Metal5 above the legs' top for the pins that stay local
WIDTH, PAD, CUT = 0.5, 0.5, 0.26     # um: Metal5 run, Metal5 pad over a Via4, Via4
M5, VIA4, M4 = 81, 41, 46
FILES = (f"{TOP}.gds", "reference.spice", "outline.json")


def wire(layout, cell, layer, x, y, end_x, end_y, width=WIDTH):
    if x != end_x and y != end_y:
        raise ValueError("Routes must be orthogonal")
    half = width / 2
    cell.shapes(layout.layer(layer, 0)).insert(db.DBox(
        min(x, end_x) - half, min(y, end_y) - half, max(x, end_x) + half, max(y, end_y) + half))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def import_block(layout, name):
    """Copy a block's hierarchy in its own record order; return its cell and pins.

    The block's top-level pin texts are read and then left out: the assembly
    re-creates every public pin on its own top. A sub-cell's pin texts stay.
    """
    source = db.Layout()
    source.read(str(BLOCKS[name]))
    if source.dbu != layout.dbu:
        raise ValueError(f"{name} is not on the assembly's grid")
    top = source.top_cell()
    if top.name != name:
        raise ValueError(f"{BLOCKS[name]} does not hold {name} at the top")
    pin_layer = source.layer(PIN_LAYER[name], 10)
    pins = {}
    for text in db.Texts(top.shapes(pin_layer)).each():
        if text.string in pins:
            raise ValueError(f"Duplicate {name} pin {text.string}")
        pins[text.string] = (text.x * source.dbu, text.y * source.dbu)
    expected = LEG_INTERFACE if name == LEGS else ARRAY_INTERFACE
    if set(pins) != set(expected):
        raise ValueError(f"{name} pins {sorted(pins)} differ from {sorted(expected)}")
    # The Metal5 channel under each array pin: its ends are where a run joins.
    channels = {}
    if name == ARRAY:
        metal = db.Region(top.begin_shapes_rec(source.layer(M5, 0))).merged()
        for pin, (x, y) in pins.items():
            under = metal.interacting(db.Region(db.DBox(x - 0.01, y - 0.01, x + 0.01, y + 0.01).to_itype(source.dbu)))
            box = under.bbox()
            if under.count() != 1 or abs(box.bottom * source.dbu - (y - WIDTH / 2)) > 1e-6:
                raise ValueError(f"{pin} does not sit on one Metal5 channel's centre line")
            channels[pin] = (box.left * source.dbu + WIDTH / 2, box.right * source.dbu - WIDTH / 2)

    cloned = {}

    def clone(cell, is_top):
        if cell.name in cloned:
            return cloned[cell.name]
        if layout.cell(cell.name) is not None:
            raise ValueError(f"Both blocks carry a master named {cell.name}")
        target = layout.create_cell(cell.name)
        cloned[cell.name] = target
        for index in source.layer_indices():
            info = source.get_info(index)
            if is_top and info.datatype == 10:
                continue
            target.shapes(layout.layer(info.layer, info.datatype)).insert(cell.shapes(index))
        for inst in cell.each_inst():
            child = clone(inst.cell, False)
            array = inst.cell_inst
            array.cell_index = child.cell_index()
            target.insert(array, inst.prop_id)
        return target

    return clone(top, True), pins, channels


def channel_text(text, name):
    """A block's reference, kept verbatim; the assembly adds its own subcircuit.
    demo_legs' is hierarchical (it instantiates program_leg and read_leg), the
    array's is flat; the LVS deck flattens both."""
    lines = [line for line in text.splitlines() if line.strip()]
    if not any(line.startswith(f".subckt {name} ") for line in lines):
        raise ValueError(f"{REFERENCES[name]} does not define {name}")
    if lines[-1] != ".ends":
        raise ValueError(f"{REFERENCES[name]} does not end its last subcircuit")
    return lines


def draw(destination):
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(TOP)
    masters, pins, channels = {}, {}, {}
    for name in (LEGS, ARRAY):
        masters[name], pins[name], channels[name] = import_block(layout, name)
    legs_box, array_box = masters[LEGS].dbbox(), masters[ARRAY].dbbox()
    # The legs' west edge at x = 0, their top flush with the array's device top
    # (the top of the array's Metal2, below its routing channels); the array's
    # south edge at y = 0, GAP east of the legs.
    array_y = -array_box.bottom
    device_top = db.Region(masters[ARRAY].begin_shapes_rec(layout.layer(36, 0))).bbox().top * layout.dbu + array_y
    legs_x = -legs_box.left
    legs_y = device_top - legs_box.height()
    array_x = legs_box.right + legs_x + GAP - array_box.left
    placed = {LEGS: (legs_x, legs_y), ARRAY: (array_x, array_y)}
    top.insert(db.DCellInstArray(masters[LEGS].cell_index(), db.DTrans(db.DVector(legs_x, legs_y)))).set_property(1, "XLEGS")
    top.insert(db.DCellInstArray(masters[ARRAY].cell_index(), db.DTrans(db.DVector(array_x, array_y)))).set_property(1, "XARRAY")

    routes, out_pins = [], {}

    def at(name, pin):
        x, y = pins[name][pin]
        dx, dy = placed[name]
        return x + dx, y + dy

    def leg_rise(pin):
        """Extend a leg pin's Metal4 pad, drop its Via4 and return the Metal5 start."""
        x, y = at(LEGS, pin)
        wire(layout, top, M4, x, y, x, y + RISE, 0.42)
        wire(layout, top, VIA4, x, y + RISE, x, y + RISE, CUT)
        wire(layout, top, M5, x, y + RISE, x, y + RISE, PAD)
        return x, y + RISE

    stub_top = legs_y + legs_box.top + STUB
    for pin in LEG_INTERFACE:
        if pin in ("BLG_I", "VSS"):
            continue
        start = leg_rise(pin)
        wire(layout, top, M5, *start, start[0], stub_top)
        routes.append({"net": pin, "segments_um": [[start[0], start[1], start[0], stub_top]]})
        out_pins[pin] = (start[0], stub_top)
    # BLG_I and VSS: rise to the array's channel of the same name and join its west end.
    for pin in ("BLG_I", "VSS"):
        start = leg_rise(pin)
        end_y = at(ARRAY, pin)[1]
        join = channels[ARRAY][pin][0] + array_x
        wire(layout, top, M5, start[0], start[1], start[0], end_y)
        wire(layout, top, M5, start[0], end_y, join, end_y)
        routes.append({"net": pin, "segments_um": [[start[0], start[1], start[0], end_y], [start[0], end_y, join, end_y]]})
    # PLG_I -> VSS: one riser at the PLG_I channel's east end, which the VSS
    # channel (spanning to x = 257.13 in the array) already reaches.
    plg_west, plg_east = channels[ARRAY]["PLG_I"]
    plg_y, vss_y = pins[ARRAY]["PLG_I"][1], pins[ARRAY]["VSS"][1]
    vss_east = channels[ARRAY]["VSS"][1]
    if not plg_east + array_x < vss_east + array_x:
        raise ValueError("The PLG_I riser would not land on the VSS channel")
    riser_x = plg_east + array_x
    wire(layout, top, M5, riser_x, plg_y + array_y, riser_x, vss_y + array_y)
    routes.append({"net": "PLG_I", "segments_um": [[riser_x, plg_y + array_y, riser_x, vss_y + array_y]],
                   "note": "the selected row's plate return, tied to VSS"})
    # Public pins: the array's own keeps their coordinates relative to it.
    for pin in ARRAY_INTERFACE:
        if pin == "PLG_I":
            continue
        out_pins.setdefault(pin, at(ARRAY, pin))
    if set(out_pins) != set(INTERFACE):
        raise ValueError(f"Assembly pins {sorted(out_pins)} differ from {sorted(INTERFACE)}")
    for pin, (x, y) in sorted(out_pins.items()):
        top.shapes(layout.layer(M5, 10)).insert(db.DText(pin, x, y))

    reference = [".subckt " + TOP + " " + " ".join(INTERFACE),
                 " ".join(["XLEGS", *LEG_INTERFACE, LEGS]),
                 # The array's PLG_I port lands on VSS: the plate return to VSS.
                 " ".join(["XARRAY", "RSEL_0", "RSEL_1", "RSEL_2", "CSEL_0", "CSEL_1", "CSEL_2", "BLG_I",
                           "VSS", "VDDH_I", "VDDL", "VSS", ARRAY]),
                 ".ends"]
    for name in (LEGS, ARRAY):
        reference += channel_text(REFERENCES[name].read_text(), name)
    (destination / "reference.spice").write_text("\n".join(reference) + "\n")
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(destination / f"{TOP}.gds"), options)

    box = top.dbbox()
    width, height = round(box.width(), 3), round(box.height(), 3)
    inputs = {name: {"gds": BLOCKS[name].relative_to(LAYOUT.parent).as_posix(), "sha256": sha256(BLOCKS[name]),
                     "reference": REFERENCES[name].relative_to(LAYOUT.parent).as_posix(),
                     "reference_sha256": sha256(REFERENCES[name])} for name in BLOCKS}
    outline = {
        "cell": TOP,
        "bbox_um": [round(box.left, 3), round(box.bottom, 3), round(box.right, 3), round(box.top, 3)],
        "width_um": width, "height_um": height, "area_um2": round(width * height, 3),
        "blocks": {name: {"cell": name, "offset_um": [round(v, 3) for v in placed[name]],
                          "bbox_um": [round(b.left, 3), round(b.bottom, 3), round(b.right, 3), round(b.top, 3)],
                          "width_um": round(b.width(), 3), "height_um": round(b.height(), 3),
                          "area_um2": round(b.width() * b.height(), 3)}
                   for name, b in ((LEGS, db.DBox(legs_box.left + legs_x, legs_box.bottom + legs_y,
                                                 legs_box.right + legs_x, legs_box.top + legs_y)),
                                   (ARRAY, db.DBox(array_box.left + array_x, array_box.bottom + array_y,
                                                   array_box.right + array_x, array_box.top + array_y)))},
        "gap_um": GAP,
        "routes": routes,
        "routing_metal": "Metal5 (81/0), 0.5 um wide; one Via4 (41/0, 0.26 um) per leg pin on a 0.5 um Metal5 pad",
        "pins": {pin: [round(x, 3), round(y, 3)] for pin, (x, y) in sorted(out_pins.items())},
        "pin_layer": "81/10",
        "inputs": inputs,
    }
    outline["connection_space_um2"] = round(outline["area_um2"] - sum(b["area_um2"] for b in outline["blocks"].values()), 3)
    for route in outline["routes"]:
        route["segments_um"] = [[round(v, 3) for v in seg] for seg in route["segments_um"]]
    (destination / "outline.json").write_text(json.dumps(outline, indent=2) + "\n")
    return outline


def check_stream(expected, generated):
    if expected.read_bytes() == generated.read_bytes():
        return
    first, second = db.Layout(), db.Layout()
    first.read(str(expected))
    second.read(str(generated))
    if first.dbu == second.dbu and db.LayoutDiff().compare(first, second, db.LayoutDiff.WithMetaInfo, 0):
        print(f"{expected.name}: identical hierarchy, masks and pin text in different record order")
        return
    raise ValueError(f"{expected.name}: hierarchy, shape properties or text differs")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--output", type=Path, help="Write the three files under DIR")
    args = parser.parse_args()
    destination = HERE if not args.check and args.output is None else args.output
    if args.check:
        with tempfile.TemporaryDirectory() as temp:
            destination = Path(temp)
            draw(destination)
            for name in FILES:
                path = HERE / name
                if name.endswith(".gds"):
                    check_stream(path, destination / name)
                elif path.read_bytes() != (destination / name).read_bytes():
                    raise SystemExit(f"Regeneration differs for {name}")
    else:
        destination.mkdir(parents=True, exist_ok=True)
        outline = draw(destination)
        print(f"{TOP}: {outline['width_um']} x {outline['height_um']} um, {outline['area_um2']} um^2")


if __name__ == "__main__":
    main()
