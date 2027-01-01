# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Check the exported views of the compact macro against its filled stream and schematic (issue #934).

    layout/compact_macro/check.py [--check]

Reads the committed views and the delivered stream and writes ``views.json``:

- the 42 pins of the schematic appear in LEF, Verilog, Liberty, CDL and the
  manifest, with the schematic's directions and the stated bus names, and the
  stream holds those 42 labels and no other text in any cell;
- every LEF pin rectangle is drawn metal of its own pin's net and holds its
  label; the opening left in the obstruction about it holds no other net's
  metal, dummy fill included; the obstruction covers everything else;
- the LEF size is the stream's bounding box, and no shape is on Pad (37/0);
- removing the fill gives the unfilled assembly, rebuilt here, exactly;
- the outline and area, against the #933 outline, the scaled reference and the
  die's reserve.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import connectivity  # noqa: E402
import generate  # noqa: E402
from generate import TOP, interface  # noqa: E402

PERIPHERY_OUTLINE_MM2 = 12.605           # #933, layout/compact_macro_periphery/README.md
SCALED_REFERENCE_MM2 = 11 * 0.170215     # layout/array_32x32/README.md, scaled by 11
RESERVE_MM2 = 1.362                      # spec/compact-macro-decision.md, section 6


def require(condition, message):
    if not condition:
        raise ValueError(message)


# --- the text views (pure) ------------------------------------------------------------------------
def expand(name, msb=None):
    return [name] if msb is None else [f"{name}[{i}]" for i in range(int(msb) + 1)]


# The only pin body the generator writes: one port, one layer, one rectangle.
LEF_PIN_BODY = re.compile(r"    DIRECTION (\w+) ;\n    USE \w+ ;\n    PORT\n      LAYER (\w+) ;\n"
                          r"        RECT ([^;\n]+) ;\n    END\n")


def lef_pins(text):
    """{pin: (direction, layer, rect)} and {layer: obstruction rects}.

    A pin of any other form is refused: a shape this did not read would go unchecked."""
    pins = {}
    for name, body in re.findall(r"^  PIN (\S+)\n(.*?)^  END \1$", text, re.M | re.S):
        require(name not in pins, f"LEF declares {name} twice")
        found = LEF_PIN_BODY.fullmatch(body)
        require(found is not None, f"{name}: the LEF pin is not one port of one rectangle")
        pins[name] = (found[1].lower(), found[2], tuple(float(v) for v in found[3].split()))
    obstruction, layer = {}, None
    for line in text.split("\n  OBS\n", 1)[1].split("\n  END\n", 1)[0].splitlines():
        words = line.split()
        if words[0] == "LAYER":
            layer = words[1]
        else:
            require(words[0] == "RECT", f"{layer}: an obstruction shape that is not a rectangle")
            obstruction.setdefault(layer, []).append(tuple(float(v) for v in words[1:5]))
    return pins, obstruction


def verilog_pins(text):
    out = {}
    for direction, msb, name in re.findall(r"^\s*(input|output|inout)\s+wire\s+(?:\[(\d+):0\]\s+)?(\w+)", text, re.M):
        for pin in expand(name, msb or None):
            require(pin not in out, f"Verilog declares {pin} twice")
            out[pin] = direction
    return out


def liberty_pins(text):
    widths = {name: int(width) - 1 for name, width in
              re.findall(r"type \((\w+)\) \{.*?bit_width : (\d+) ;", text, re.S)}
    out = {name: "input" for name in re.findall(r"pg_pin \((\w+)\)", text)}
    for kind, name, body in re.findall(r"^    (pin|bus) \((\w+)\) \{\n(.*?)^    \}", text, re.M | re.S):
        direction = re.search(r"direction : (\w+)", body)[1]
        msb = widths[re.search(r"bus_type : (\w+)", body)[1]] if kind == "bus" else None
        for pin in expand(name, msb):
            out[pin] = direction
    return out


def check_text_views(lef, verilog, liberty, cdl, manifest):
    schematic = generate.schematic_ports()
    want = {generate.view_name(name): direction for name, direction in schematic}
    pins, _ = lef_pins(lef)
    require({n: p[0] for n, p in pins.items()} == want, "LEF pins differ from the schematic")
    require(verilog_pins(verilog) == want, "Verilog ports differ from the schematic")
    require(liberty_pins(liberty) == want, "Liberty pins differ from the schematic")
    head = re.search(rf"^\.SUBCKT {TOP} (.*)$", cdl, re.M)[1].split()
    require(head == [name for name, _ in schematic], "CDL ports differ from the schematic")
    listed = [(p["schematic"], p["view"], p["direction"]) for p in manifest["pins"]]
    require(listed == [(n, generate.view_name(n), d) for n, d in schematic], "the manifest's pins differ")
    return {"pins": len(schematic), "inputs": sum(d == "input" for _, d in schematic),
            "outputs": sum(d == "output" for _, d in schematic),
            "bus_names_gds_cdl_to_lef_verilog_liberty":
                {stem: f"{stem}_<i> = {stem}[<i>], i = 0..{n - 1}" for stem, n in generate.BUSES.items()}}


# --- the stream -----------------------------------------------------------------------------------
def nm(value):
    return round(value * 1000)


def box(rect):
    return db.Box(*map(nm, rect))


def check_stream(layout, lef, manifest):
    """The LEF against the delivered stream."""
    pins, obstruction = lef_pins(lef)
    require(set(obstruction) == set(generate.METAL_LAYERS), "the obstruction does not cover all routing layers")
    top = layout.top_cell()
    require(top.name == TOP and len(layout.top_cells()) == 1, "unexpected top cell")
    texts = [(cell.name, shape.text.string) for index in layout.layer_indices() for cell in layout.each_cell()
             for shape in cell.shapes(index).each() if shape.is_text()]
    require(sorted(t for _, t in texts) == sorted(n for n, _ in generate.schematic_ports())
            and {c for c, _ in texts} == {TOP}, "the stream holds text other than the 42 pins: a port is exposed")
    pad = layout.find_layer(37, 0)
    pad_shapes = 0 if pad is None else db.Region(top.begin_shapes_rec(pad)).size()
    require(pad_shapes == 0, "shapes on 37/0")
    size = re.search(r"SIZE (\S+) BY (\S+) ;", lef)
    bbox = top.bbox()
    require((bbox.left, bbox.bottom, bbox.right, bbox.top) == (0, 0, nm(float(size[1])), nm(float(size[2]))),
            "the LEF size is not the stream's bounding box")
    external = connectivity.external_pins(layout)
    l2n, regions = connectivity.extract(layout)
    metal = {name: short for short, name in generate.LEF_LAYER.items()}
    nets = {}
    for name, (x, y, layer) in external.items():
        direction, lef_layer, rect = pins[generate.view_name(name)]
        require(metal[lef_layer] == layer, f"{name}: LEF layer differs from the label's")
        require(box(rect).contains(db.Point(nm(x), nm(y))), f"{name}: the label is outside the LEF rectangle")
        nets[name] = l2n.probe_net(regions[layer], db.DPoint(x, y))
        require(nets[name] is not None, f"{name}: no metal at the label")
        own = l2n.shapes_of_net(nets[name], regions[layer], True)
        require((db.Region(box(rect)) - own).is_empty(), f"{name}: the LEF rectangle is not the pin's own metal")
    width, height = bbox.right / 1000, bbox.top / 1000
    openings = {name: db.Region() for name in obstruction}
    own = {name: db.Region() for name in obstruction}
    for name, (x, y, layer) in external.items():
        _, lef_layer, rect = pins[generate.view_name(name)]
        _, edge = generate.pin_rect(name, x, y, width, height)
        opening = db.Region(box(generate.cutout(rect, edge, width, height)))
        openings[lef_layer] += opening
        own[lef_layer] += l2n.shapes_of_net(nets[name], regions[layer], True) & opening
    for lef_layer, rects in obstruction.items():
        left_open = db.Region(db.Box(0, 0, bbox.right, bbox.top))
        for rect in rects:
            left_open -= db.Region(box(rect))
        require((left_open ^ openings[lef_layer].merged()).is_empty(),
                f"{lef_layer}: the obstruction does not leave exactly the pin openings")
        if lef_layer in metal:
            require(((regions[metal[lef_layer]] & left_open) - own[lef_layer]).is_empty(),
                    f"{lef_layer}: another net's metal is open to routing")
    for lef_layer in ("Metal4", "Metal5"):
        require(obstruction[lef_layer] == [(0.0, 0.0, bbox.right / 1000, bbox.top / 1000)],
                f"{lef_layer} is not fully obstructed")
    require([float(size[1]), float(size[2])] == manifest["outline_um"], "the manifest's outline differs")
    return {"pin_rectangles_on_own_metal": len(external), "other_metal_in_pin_openings": 0,
            "texts": len(texts), "pad_37_0_shapes": pad_shapes, "outline_um": manifest["outline_um"]}


def area_record(outline_um):
    width, height = outline_um
    area = width * height / 1e6
    return {"width_um": width, "height_um": height, "area_mm2": round(area, 6),
            "area_um2_per_bit": round(width * height / generate.BITS_TOTAL, 3), "bits": generate.BITS_TOTAL,
            "periphery_933_outline_mm2": PERIPHERY_OUTLINE_MM2,
            "growth_over_933_mm2": round(area - PERIPHERY_OUTLINE_MM2, 3),
            "scaled_array_32x32_reference_mm2": round(SCALED_REFERENCE_MM2, 6),
            "times_scaled_reference": round(area / SCALED_REFERENCE_MM2, 3),
            "die_reserve_mm2": RESERVE_MM2, "times_die_reserve": round(area / RESERVE_MM2, 3),
            "fits_die_reserve": area <= RESERVE_MM2}


def measure():
    manifest = json.loads((HERE / "macro_manifest.json").read_text())
    # The selected revision, re-hashed: the tracked gzip, or the store entry fetched with klt artifact get.
    delivered = generate.delivery.delivered_path(generate.NAME)
    filled = generate.delivery.unwrapped(delivered.read_bytes())
    views = {suffix: (HERE / f"{TOP}.{suffix}").read_text() for suffix in ("lef", "v", "lib", "cdl")}
    for suffix, text in views.items():
        require(hashlib.sha256(text.encode()).hexdigest() == manifest["views_sha256"][f"{TOP}.{suffix}"],
                f"{suffix} differs from the manifest")
    record = {"gds_sha256": hashlib.sha256(filled).hexdigest(),
              "text_views": check_text_views(views["lef"], views["v"], views["lib"], views["cdl"], manifest)}
    unfilled = generate.read_back(generate.gds_bytes(generate.assemble()[0]))
    restored = generate.remove_fill(filled, unfilled)
    require(hashlib.sha256(unfilled).hexdigest() == manifest["unfilled_gds_sha256"], "unfilled assembly differs")
    record["fill_removal"] = {"unfilled_gds_sha256": manifest["unfilled_gds_sha256"],
                              "filled_minus_fill_gds_sha256": restored, "byte_identical": True}
    record["stream"] = check_stream(interface.read(delivered), views["lef"], manifest)
    require(all(row["pass"] for row in manifest["density"].values()), "a density bound is not met")
    record["area"] = area_record(manifest["outline_um"])
    return record


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    text = json.dumps(measure(), indent=1, sort_keys=True) + "\n"
    path = HERE / "views.json"
    if args.check:
        if path.read_text() != text:
            sys.exit("DRIFT: views.json differs from a fresh check")
        print("OK")
        return 0
    path.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
