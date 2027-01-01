# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Assemble, fill and export the pad-free 512 x 22 compact macro (issue #934).

    layout/compact_macro/generate.py [--output DIR] [--check] [--keep-unfilled GDS]

Inputs are the committed #929 array stream, the delivered #933 periphery
stream (both in array coordinates) and the committed netlists. The periphery
and this macro each have a selected revision in ``layout/delivered.json``: a
tracked file, or an artifact-store entry (layout/DELIVERY.md). The assembly

- places both blocks with no rotation or mirroring,
- draws the 512 WL and 512 PL routes of ``interface.stitch`` (#933),
- draws the metal strap from the VB substrate return to VSS, which neither
  block holds,
- moves the 42 external labels to the top cell and drops every internal label,
- shifts the outline's lower-left corner to (0, 0),
- adds dummy fill as one removable cell (``fill.py``), and checks that
  removing it gives the unfilled assembly back,

and writes ``compact_macro.{gds.gz,lef,v,lib,cdl}`` and ``macro_manifest.json``.
``--check`` regenerates all of them and compares bytes (the GDS uncompressed,
or by SHA-256 against a store entry). Written into its own directory, a GDS
over the limit goes to the store and the tracked stream stays as it was.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PERIPHERY_DIR = HERE.parent / "compact_macro_periphery"
ARRAY_DIR = HERE.parent / "compact_macro_array"
sys.path.insert(0, str(HERE.parent))
import delivery  # noqa: E402
sys.path.insert(0, str(PERIPHERY_DIR))
import interface  # noqa: E402  (the #933 pin reader and the WL/PL routes)
sys.path.insert(0, str(HERE))
import fill  # noqa: E402

TOP = "compact_macro"
NAME = "layout/compact_macro/compact_macro.gds"
BITS_TOTAL = 512 * 22
SCHEMATIC = ROOT / "design" / "netlists" / "compact_macro.spice"
PERIPHERY_CDL = PERIPHERY_DIR / "reference.cdl"
ARRAY_CDL = ARRAY_DIR / "lvs" / "reference.cdl"
TEXT_DATATYPE = 10
VB_STRAP_Y = -9.0        # um, array coordinates: the empty band between the array and the south block
VB_STRAP_WIDTH = 2.0     # um of Metal3
PIN_DEPTH, PIN_HALF = 0.5, 0.15   # um: the access rectangle of a pin, along and across its wire
OBS_CLEARANCE = 0.3      # um about a pin rectangle left out of the LEF obstruction
METAL_LAYERS = {"Metal1": (34, 0), "Metal2": (36, 0), "Metal3": (42, 0), "Metal4": (46, 0), "Metal5": (81, 0)}
LEF_LAYER = {"m1": "Metal1", "m2": "Metal2", "m3": "Metal3"}
BUSES = {"A": 9, "B": 5, "DOUT": 22}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def gds_bytes(layout) -> bytes:
    options = db.SaveLayoutOptions()
    options.format = "GDS2"
    options.gds2_write_timestamps = False
    options.gds2_max_vertex_count = 4000
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "out.gds"
        layout.write(str(path), options)
        return path.read_bytes()


def schematic_ports():
    """The ports of compact_macro in the schematic's order, with their directions."""
    text = SCHEMATIC.read_text().replace("\n+", " ")
    ports, directions = None, {}
    for line in text.splitlines():
        words = line.split()
        if words[:2] == [".subckt", TOP]:
            ports = words[2:]
        elif words and words[0] in ("*.ipin", "*.opin"):
            directions[words[1]] = "input" if words[0] == "*.ipin" else "output"
    if ports is None or set(ports) != set(directions) or len(ports) != 42:
        raise ValueError("compact_macro.spice does not declare 42 ports with directions")
    return [(name, directions[name]) for name in ports]


# --- assembly -------------------------------------------------------------------------------------
def block_pins(delivered=None):
    """Labels of the two blocks in array coordinates. ``delivered`` is the periphery's delivered
    revision where the caller holds it already."""
    periphery = interface.read((delivered or interface.delivered_periphery()).path())
    array = interface.read(interface.ARRAY)
    found = interface.labels(periphery)
    pins = {name: (x, y, layer) for name, x, y, layer in found}
    if len(pins) != len(found):
        raise ValueError("the periphery labels a pin twice")
    facing = {n: p for n, p in pins.items() if interface.ARRAY_PIN.match(n)}
    external = {n: p for n, p in pins.items() if n not in facing}
    labelled = interface.array_pins(interface.labels(array))
    if sorted(facing) != sorted(interface.array_names()) or sorted(labelled) != sorted(facing):
        raise ValueError("array-side pin sets differ")
    if sorted(external) != sorted(name for name, _ in schematic_ports()):
        raise ValueError("the periphery's external pins are not the schematic's 42 ports")
    return periphery, array, facing, external, labelled


def vb_strap(cell, layout, periphery_pins):
    """Metal3 from the VB return stub west to the VSS column of the west strip."""
    def box(layer, x0, y0, x1, y1):
        cell.shapes(layout.layer(*interface.METALS[layer])).insert(db.DBox(x0, y0, x1, y1))

    x_vb, x_vss = periphery_pins["VB"][0], periphery_pins["VSS"][0]
    box("m3", x_vss - 0.21, VB_STRAP_Y - VB_STRAP_WIDTH / 2, x_vb + 0.21, VB_STRAP_Y + VB_STRAP_WIDTH / 2)
    for x in (x_vss, x_vb):
        # one Metal2 pad under all three cuts: separate pads would sit closer than M2.2a
        box("m2", x - 0.21, VB_STRAP_Y - 0.81, x + 0.21, VB_STRAP_Y + 0.81)
        for dy in (-0.6, 0.0, 0.6):
            for layer, half in (("v2", 0.13), ("m3", 0.21)):
                box(layer, x - half, VB_STRAP_Y + dy - half, x + half, VB_STRAP_Y + dy + half)


def strip_texts(layout):
    for index in layout.layer_indices():
        if layout.get_info(index).datatype != TEXT_DATATYPE:
            continue
        for cell in layout.each_cell():
            texts = [shape for shape in cell.shapes(index).each() if shape.is_text()]
            for shape in texts:
                cell.shapes(index).erase(shape)


def assemble(delivered=None):
    """(unfilled layout, offset of the array origin in it, external pins in macro coordinates)."""
    periphery, array, facing, external, labelled = block_pins(delivered)
    layout = db.Layout()
    layout.dbu = 0.001
    top = layout.create_cell(TOP)
    cells = []
    for name, source in (("compact_periphery", periphery), ("compact_array", array)):
        cell = layout.create_cell(name)
        cell.copy_tree(source.top_cell())
        cells.append(cell)
    routes = layout.create_cell("macro_routes")
    first = {name: points[0] for name, points in labelled.items()}
    interface.stitch(routes, layout, facing, first)
    vb_strap(routes, layout, {**facing, **external})
    cells.append(routes)
    strip_texts(layout)
    for cell in cells:
        top.insert(db.CellInstArray(cell.cell_index(), db.Trans()))
    box = top.bbox()
    shift = db.Trans(-box.left, -box.bottom)
    for inst in list(top.each_inst()):
        inst.transform(shift)
    offset = (-box.left * layout.dbu, -box.bottom * layout.dbu)
    pins = {}
    for name, (x, y, layer) in external.items():
        x, y = round(x + offset[0], 3), round(y + offset[1], 3)
        pins[name] = (x, y, layer)
        index = layout.layer(interface.METALS[layer][0], TEXT_DATATYPE)
        top.shapes(index).insert(db.Text(name, db.Trans(round(x * 1000), round(y * 1000))))
    top.shapes(layout.layer(0, 0)).insert(top.bbox())    # PR boundary
    return layout, offset, pins


def read_back(data):
    """A stream written again after one read."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "in.gds"
        path.write_bytes(data)
        layout = db.Layout()
        layout.read(str(path))
        return gds_bytes(layout)


def remove_fill(filled_bytes, unfilled_bytes):
    """Delete the fill cell from the filled stream; return the digest of what is left.

    ``unfilled_bytes`` is the unfilled assembly written after one read of its
    stream (``read_back``), as the stripped layout is here, so the writer's
    record order is the same. Raises unless the two are equal byte for byte."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "filled.gds"
        path.write_bytes(filled_bytes)
        filled = db.Layout()
        filled.read(str(path))
        cell = filled.cell(fill.CELL)
        if cell is None:
            raise ValueError("no fill cell")
        placed = [inst for inst in filled.cell(TOP).each_inst() if inst.cell.name == fill.CELL]
        if len(placed) != 1 or placed[0].is_regular_array() or placed[0].cplx_trans != db.ICplxTrans():
            raise ValueError("expected one untransformed fill placement")
        used = set()
        for index in [cell.cell_index(), *cell.called_cells()]:
            used |= {(filled.get_info(i).layer, filled.get_info(i).datatype)
                     for i in filled.layer_indices() if not filled.cell(index).shapes(i).is_empty()}
        if used != fill.DUMMY_LAYERS:
            raise ValueError(f"fill is not on the dummy layers alone: {sorted(used)}")
        placed[0].delete()
        filled.prune_cell(cell.cell_index(), -1)
        stripped = gds_bytes(filled)
        if stripped != unfilled_bytes:
            raise ValueError("removing the fill does not recover the unfilled assembly")
        return sha256(stripped)


# --- views ----------------------------------------------------------------------------------------
def view_name(name):
    """GDS/CDL name to LEF/Verilog/Liberty name: A_3 -> A[3]."""
    stem, _, index = name.rpartition("_")
    return f"{stem}[{index}]" if stem in BUSES else name


def pin_rect(name, x, y, width, height):
    """(x0, y0, x1, y1) of a pin's access rectangle, and the macro edge it opens to."""
    if name == "VPP":
        return (x, y - PIN_HALF, x + PIN_DEPTH, y + PIN_HALF), "west"
    if name in ("VDD", "VSS"):
        return (x - PIN_HALF, y - PIN_DEPTH, x + PIN_HALF, y), "north"
    return (x - PIN_HALF, y, x + PIN_HALF, y + PIN_DEPTH), "south"


def cutout(rect, edge, width, height):
    """The part of the obstruction left open: the pin rectangle, a clearance, out to its edge."""
    x0, y0, x1, y1 = (rect[0] - OBS_CLEARANCE, rect[1] - OBS_CLEARANCE,
                      rect[2] + OBS_CLEARANCE, rect[3] + OBS_CLEARANCE)
    if edge == "west":
        x0 = 0.0
    elif edge == "north":
        y1 = height
    else:
        y0 = 0.0
    return max(x0, 0.0), max(y0, 0.0), min(x1, width), min(y1, height)


def obstructions(pins, width, height):
    nm = lambda v: round(v * 1000)  # noqa: E731
    out = {}
    for layer in METAL_LAYERS:
        free = db.Region(db.Box(0, 0, nm(width), nm(height)))
        holes = db.Region()
        for name, (x, y, metal) in pins.items():
            if LEF_LAYER[metal] == layer:
                holes.insert(db.Box(*map(nm, cutout(*pin_rect(name, x, y, width, height), width, height))))
        boxes = []
        for polygon in (free - holes).merged().each():
            for piece in polygon.decompose_trapezoids():
                if piece.area() != piece.bbox().area():
                    raise ValueError("an obstruction piece is not a rectangle")
                b = piece.bbox()
                boxes.append(tuple(v / 1000 for v in (b.left, b.bottom, b.right, b.top)))
        out[layer] = sorted(boxes, key=lambda b: (b[1], b[0], b[3], b[2]))
    return out


def render_lef(pins, width, height):
    lines = ["VERSION 5.7 ;", "  NOWIREEXTENSIONATPIN ON ;", '  DIVIDERCHAR "/" ;', '  BUSBITCHARS "[]" ;',
             f"MACRO {TOP}", "  CLASS BLOCK ;", f"  FOREIGN {TOP} 0.000 0.000 ;", "  ORIGIN 0.000 0.000 ;",
             f"  SIZE {width:.3f} BY {height:.3f} ;", "  SYMMETRY X Y ;"]
    for name, direction in schematic_ports():
        x, y, metal = pins[name]
        rect, _ = pin_rect(name, x, y, width, height)
        use = {"VDD": "POWER", "VSS": "GROUND"}.get(name, "SIGNAL")
        pin = view_name(name)
        lines += [f"  PIN {pin}", f"    DIRECTION {direction.upper()} ;", f"    USE {use} ;", "    PORT",
                  f"      LAYER {LEF_LAYER[metal]} ;", "        RECT " + " ".join(f"{v:.3f}" for v in rect) + " ;",
                  "    END", f"  END {pin}"]
    lines.append("  OBS")
    for layer, boxes in obstructions(pins, width, height).items():
        lines.append(f"    LAYER {layer} ;")
        lines += ["      RECT " + " ".join(f"{v:.3f}" for v in box) + " ;" for box in boxes]
    lines += ["  END", f"END {TOP}", "END LIBRARY"]
    return "\n".join(lines) + "\n"


def port_groups():
    """[(view name, width or None, direction)] in schematic order, a bus once."""
    out = []
    for name, direction in schematic_ports():
        stem = name.rpartition("_")[0]
        if stem in BUSES:
            if not any(entry[0] == stem for entry in out):
                out.append((stem, BUSES[stem], direction))
        else:
            out.append((name, None, direction))
    return out


def render_verilog():
    decls, power = [], []
    for name, width, direction in port_groups():
        span = f"[{width - 1}:0] " if width else ""
        line = f"    {direction:<6s} wire {span}{name}"
        (power if name in ("VDD", "VSS") else decls).append(line)
    return "\n".join(["// SPDX-License-Identifier: Apache-2.0",
                      "// Pad-free 512 x 22 compact antifuse macro, blackbox.",
                      "`default_nettype none", "", "(* blackbox *)", f"module {TOP} (",
                      "`ifdef USE_POWER_PINS", *(f"{line}," for line in power), "`endif",
                      ",\n".join(decls), ");", "endmodule", "", "`default_nettype wire"]) + "\n"


def render_liberty(width, height):
    """A blackbox stub: directions and area only. It carries no timing or power figure."""
    lines = [f"library ({TOP}) {{", "  delay_model : table_lookup ;", '  time_unit : "1ns" ;',
             '  voltage_unit : "1V" ;', '  current_unit : "1mA" ;', "  capacitive_load_unit (1, pf) ;",
             "  nom_process : 1.0 ;", "  nom_temperature : 25.0 ;", "  nom_voltage : 3.3 ;",
             "  voltage_map (VDD, 3.3) ;", "  voltage_map (VSS, 0.0) ;"]
    for stem, size in BUSES.items():
        lines += [f"  type (bus_{stem}) {{", "    base_type : array ;", "    data_type : bit ;",
                  f"    bit_width : {size} ;", f"    bit_from : {size - 1} ;", "    bit_to : 0 ;",
                  "    downto : true ;", "  }"]
    lines += ["", f"  cell ({TOP}) {{", f"    area : {width * height:.3f} ;", "    dont_touch : true ;",
              "    dont_use : true ;"]
    for name, size, direction in port_groups():
        if name in ("VDD", "VSS"):
            kind = "primary_power" if name == "VDD" else "primary_ground"
            lines += [f"    pg_pin ({name}) {{", f"      pg_type : {kind} ;", f'      voltage_name : "{name}" ;',
                      "    }"]
        elif size:
            lines += [f"    bus ({name}) {{", f"      bus_type : bus_{name} ;", f"      direction : {direction} ;",
                      "    }"]
        else:
            lines += [f"    pin ({name}) {{", f"      direction : {direction} ;", "    }"]
    return "\n".join(lines + ["  }", "}"]) + "\n"


def top_cdl():
    """The compact_macro subcircuit, translated from the schematic netlist with VB on VSS."""
    text = SCHEMATIC.read_text().replace("\n+", " ")
    cards = []
    for line in text.splitlines():
        words = line.split()
        if words and words[0][0] == "X":
            cards.append(" ".join([words[0], *("VSS" if w == "VB" else w for w in words[1:])]))
    if sorted(card.split()[-1] for card in cards) != ["compact_array", "compact_periphery"]:
        raise ValueError("compact_macro.spice no longer holds exactly the array and the periphery")
    ports = " ".join(name for name, _ in schematic_ports())
    return "\n".join([f".SUBCKT {TOP} {ports}", *cards, f".ENDS {TOP}"]) + "\n"


def render_cdl():
    """Self-contained reference: both blocks' committed native CDL and the top that joins them.

    VB is joined to VSS by naming it VSS in the two instance lines of the top
    (the schematic ties both blocks' VB to VSS)."""
    return (f"* {TOP}: native GF180D CDL reference (issue #934). Generated by layout/compact_macro/generate.py.\n"
            + PERIPHERY_CDL.read_text() + ARRAY_CDL.read_text() + top_cdl())


# --- outputs --------------------------------------------------------------------------------------
def build(keep_unfilled=None):
    """{file name: bytes} of every deliverable (the GDS uncompressed).

    The periphery is selected and read once: the manifest records the revision that was assembled."""
    if keep_unfilled:
        delivery.scratch(keep_unfilled)
    periphery = interface.delivered_periphery()
    layout, offset, pins = assemble(periphery)
    unfilled = read_back(gds_bytes(layout))
    if keep_unfilled:
        delivery.write_scratch(keep_unfilled, unfilled)
    density = fill.add_fill(layout, layout.cell(TOP))
    filled = gds_bytes(layout)
    restored_sha = remove_fill(filled, unfilled)
    box = layout.cell(TOP).bbox()
    if (box.left, box.bottom) != (0, 0):
        raise ValueError("the outline does not start at the origin")
    width, height = box.right / 1000, box.top / 1000
    views = {f"{TOP}.gds": filled, f"{TOP}.lef": render_lef(pins, width, height).encode(),
             f"{TOP}.v": render_verilog().encode(), f"{TOP}.lib": render_liberty(width, height).encode(),
             f"{TOP}.cdl": render_cdl().encode()}
    area = width * height
    manifest = {
        "macro": TOP,
        "inputs_sha256": inputs_sha256(periphery.revision),
        "tools": {"klayout_python": "0.30.13"},
        "array_origin_um": [round(v, 3) for v in offset],
        "outline_um": [width, height],
        "area_um2": round(area, 3), "area_mm2": round(area / 1e6, 6),
        "bits": BITS_TOTAL, "area_um2_per_bit": round(area / BITS_TOTAL, 3),
        "unfilled_gds_sha256": sha256(unfilled),
        "fill_removed_gds_sha256": restored_sha,
        "density": density,
        "pins": [{"schematic": name, "view": view_name(name), "direction": direction, "layer": LEF_LAYER[pins[name][2]],
                  "label_um": list(pins[name][:2]),
                  "rect_um": [round(v, 3) for v in pin_rect(name, *pins[name][:2], width, height)[0]]}
                 for name, direction in schematic_ports()],
        "views_sha256": {(f"{n}.gz" if n.endswith(".gds") else n) + (" (uncompressed)" if n.endswith(".gds") else ""):
                         sha256(data) for n, data in sorted(views.items())},
    }
    views["macro_manifest.json"] = (json.dumps(manifest, indent=1, sort_keys=True) + "\n").encode()
    return views


def inputs_sha256(periphery):
    """Every input by path. ``periphery`` is the revision ``assemble`` read: the tracked gzip by its
    uncompressed SHA-256, or the store entry under its entry name."""
    inputs = [ARRAY_DIR / "compact_array.gds", SCHEMATIC, PERIPHERY_CDL, ARRAY_CDL, PERIPHERY_DIR / "interface.py",
              HERE / "fill.py"]
    return {periphery.stream: periphery.sha256, **{str(p.relative_to(ROOT)): sha256(p.read_bytes()) for p in inputs}}


def drift(name, data):
    """Whether a regenerated view differs from the delivered one."""
    if name.endswith(".gds"):
        return not delivery.is_delivered(NAME, data)
    return (HERE / name).read_bytes() != data


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=HERE)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--keep-unfilled", type=Path)
    args = parser.parse_args(argv)
    try:
        views = build(args.keep_unfilled)
    except delivery.DeliveryError as error:
        sys.exit(f"NOT BUILT: {error}")
    if args.check:
        bad = [name for name, data in views.items() if drift(name, data)]
        if bad:
            sys.exit(f"DRIFT: {bad} differ from a fresh generation")
        print("OK")
        return 0
    args.output.mkdir(parents=True, exist_ok=True)
    # The stream first: a delivery that cannot complete leaves every tracked view as it was.
    try:
        done = delivery.write(NAME, views[f"{TOP}.gds"], args.output / f"{TOP}.gds.gz",
                              command=" ".join(["layout/compact_macro/generate.py", *sys.argv[1:]]),
                              tools={"klayout_python": db.__version__})
    except delivery.DeliveryError as error:
        sys.exit(f"NOT DELIVERED: {error}")
    if done != "scratch":
        print(f"{NAME}: {done}")
    for name, data in views.items():
        if not name.endswith(".gds"):
            delivery.write_scratch(args.output / name, data)
    print(views["macro_manifest.json"].decode()[:3000])
    return 0


if __name__ == "__main__":
    sys.exit(main())
