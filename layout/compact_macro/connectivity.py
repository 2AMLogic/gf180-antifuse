# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Check the array interface and the VB return on the delivered filled stream (issue #934).

    layout/compact_macro/connectivity.py [--check | --gds STREAM.gds.gz]
    layout/compact_macro/connectivity.py --control open|short|no-vb-strap --output STREAM.gds.gz

The stream is the selected revision of ``layout/delivered.json`` (a tracked
file, or an artifact-store entry fetched with ``klt artifact get``), read as
shipped: nothing is added to it. ``--check`` refuses the three controls and
compares the record. ``--gds`` reads a scratch stream instead, to measure it
without the controls or the record (so ``--check`` does not take it) or to make
a control from it. Its report says so, and it does not take a place where a
layout is delivered: the file there may be older than the selected one. Metal1 to Metal5 are
extracted through their vias, **dummy fill included**, so a fill square that
bridged two nets would show. Probe points come from the labels of the two
committed block streams (shifted by the manifest's array origin), because the
macro carries the 42 external labels only:

- 512 WL and 512 PL by row and group, and 176 BL by column: the periphery's
  pin, a point inside the periphery and the array's own conductor are one net,
  and no two of the 1,200 share a net;
- VB: the periphery stub, all 512 array rings and the VSS pin are one net;
- the other external pins are each on a net of their own.

``--control`` writes a damaged copy: ``open`` removes the Metal4 route of
WL_0_1, ``short`` draws a Metal4 bar from the route of WL_5_2 to that of
PL_5_2, across the routes that lie between them, ``no-vb-strap`` removes the
strap from VB to VSS. The check must refuse each of them.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import generate  # noqa: E402
from generate import TOP, interface  # noqa: E402

CONTROLS = ("open", "short", "no-vb-strap")
INSPECTED = "the delivered stream's own Metal1-Metal5 and vias, dummy fill included; nothing added"
INSPECTED_SCRATCH = ("a scratch stream given by --gds, not the delivered revision: its own Metal1-Metal5 and vias, "
                     "dummy fill included; nothing added")


def delivered():
    """The delivered stream as a file, re-hashed against the selection. A failure stops here."""
    return generate.delivery.delivered_path(generate.NAME)


def read(path):
    return interface.read(path)


def shifted(pin, origin):
    x, y, layer = pin
    return round(x + origin[0], 3), round(y + origin[1], 3), layer


def block_labels():
    """(periphery array pins, array labels) of the selected periphery, read anew on each call. An
    operation calls this once and hands the result on, so that it holds the stream and its three
    controls against one revision, and a later one cannot pass on labels it could not read itself."""
    _, _, facing, _, labelled = generate.block_pins()
    return facing, labelled


def references(origin, labels):
    """(periphery array pins, array labels, inside-block points) in macro coordinates."""
    facing, labelled = labels
    pins = {n: shifted(p, origin) for n, p in facing.items()}
    inside = {n: shifted(interface.inside_periphery(n, p), origin) for n, p in facing.items()}
    array = {n: [shifted(p, origin) for p in interface.inside_array(n, points)] for n, points in labelled.items()}
    return pins, inside, array


def extract(layout):
    """Flat connectivity of the stream with each metal's dummy shapes merged into it."""
    layout.flatten(layout.top_cell().cell_index(), -1, True)
    top = layout.top_cell()
    for name, (layer, datatype) in interface.METALS.items():
        if not name.startswith("m"):
            continue
        dummy = layout.find_layer(layer, 4)
        if dummy is not None:
            top.shapes(layout.layer(layer, datatype)).insert(db.Region(top.shapes(dummy)))
    return interface.extract(layout)


def check(layout, origin, external, labels):
    """The record, or ValueError on the first missing, swapped or shorted connection. ``labels`` are
    the operation's ``block_labels``."""
    pins, inside, array = references(origin, labels)
    l2n, regions = extract(layout)

    def net(name, point):
        x, y, layer = point
        found = l2n.probe_net(regions[layer], db.DPoint(x, y))
        interface.require(found is not None, f"{name}: no {layer} at ({x}, {y})")
        return found.cluster_id

    owner = {}
    for name in sorted(external):
        key = net(name, external[name])
        interface.require(key not in owner, f"{name} is shorted to {owner.get(key)}")
        owner[key] = name
    vss = net("VSS", external["VSS"])
    interface.require(net("VB", pins["VB"]) == vss, "VB does not reach VSS on metal")
    counts = {"WL": 0, "PL": 0, "BL": 0}
    rings = 0
    for name in interface.array_names():
        key = net(name, pins[name])
        if name != "VB":
            interface.require(key not in owner, f"{name} is shorted to {owner.get(key)}")
            owner[key] = name
            counts[name.split("_")[0]] += 1
        interface.require(net(name, inside[name]) == key, f"periphery {name} is open between its pin and the block")
        for point in array[name]:
            reached = net(name, point)
            interface.require(reached == key, f"array {name} at {point[:2]} reaches "
                                              f"{owner.get(reached, 'no pin')}, not periphery {name}")
        if name == "VB":
            rings = len({p[:2] for p in array[name]})
    interface.require(counts == {"WL": 512, "PL": 512, "BL": 176} and rings == 512,
                      f"unexpected counts {counts}, {rings} rings")
    return {"connections": {**counts, "VB_rings_to_VSS": rings},
            "external_pins_on_their_own_net": len(external),
            "missing": 0, "swapped": 0, "shorted": 0}


def external_pins(layout):
    found = interface.labels(layout)
    pins = {name: (x, y, layer) for name, x, y, layer in found}
    interface.require(len(found) == len(pins) == 42
                      and sorted(pins) == sorted(n for n, _ in generate.schematic_ports()),
                      "the stream's labels are not exactly the 42 external pins")
    return pins


def manifest_origin():
    return json.loads((HERE / "macro_manifest.json").read_text())["array_origin_um"]


def measure(path=None, labels=None, inspected=INSPECTED):
    """The record of the delivered stream: read here, or at ``path`` where the caller holds it already.
    For another stream the caller says so in ``inspected``."""
    path, labels = path or delivered(), labels or block_labels()
    layout = read(path)
    record = check(layout, manifest_origin(), external_pins(layout), labels)
    data = path.read_bytes()
    record["gds_sha256"] = hashlib.sha256(gzip.decompress(data) if path.suffix == ".gz" else data).hexdigest()
    record["inspected"] = inspected
    return record


# --- controls -------------------------------------------------------------------------------------
def damage(layout, kind, origin, labels):
    """Damage the macro_routes cell of a control copy."""
    interface.require(kind in CONTROLS, f"unknown control {kind}")
    facing, _ = labels
    routes = layout.cell("macro_routes")
    instance = next(i for i in layout.cell(TOP).each_inst() if i.cell.name == "macro_routes")
    interface.require(instance.trans.disp == db.Vector(round(origin[0] * 1000), round(origin[1] * 1000)),
                      "the routes are not where the manifest puts the array")

    def erase(layer, box):
        shapes = routes.shapes(layout.layer(*interface.METALS[layer]))
        found = [s for s in shapes.each() if box.contains(s.dbbox().center())]
        for shape in found:
            shapes.erase(shape)
        interface.require(bool(found), f"nothing to erase on {layer}")

    if kind == "open":
        x, y, _ = facing["WL_0_1"]
        erase("m4", db.DBox(x, y - 0.01, interface.WORD_PITCH + interface.WL_DROP_X, y + 0.01))
    elif kind == "short":
        _, wl, _ = facing["WL_5_2"]
        _, pl, _ = facing["PL_5_2"]
        x = 2 * interface.WORD_PITCH + 1.0
        routes.shapes(layout.layer(*interface.METALS["m4"])).insert(
            db.DBox(x - 0.15, min(wl, pl), x + 0.15, max(wl, pl)))
    else:
        erase("m3", db.DBox(-2000.0, generate.VB_STRAP_Y - 1.0, -7.0, generate.VB_STRAP_Y + 1.0))


def write_control(kind, output, source=None):
    generate.delivery.scratch(output)
    layout = read(source or delivered())
    damage(layout, kind, manifest_origin(), block_labels())
    generate.delivery.write_scratch(output, gzip.compress(generate.gds_bytes(layout), mtime=0))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--gds", type=Path, help="read this scratch stream instead of the delivered one")
    parser.add_argument("--control", choices=CONTROLS)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.check and (args.gds or args.control):
        parser.error("--check is of the delivered stream and its record: it takes neither --gds nor --control")
    if args.gds:
        try:
            generate.delivery.other_stream(args.gds)
        except generate.delivery.DeliveryError as error:
            parser.error(f"--gds {error}")
    if args.control:
        if not args.output:
            parser.error("--control needs --output")
        write_control(args.control, args.output, args.gds)
        return 0
    if args.gds:
        print(json.dumps(measure(args.gds, inspected=INSPECTED_SCRATCH), indent=1, sort_keys=True))
        return 0
    source, labels = delivered(), block_labels()
    record = measure(source, labels)
    path = HERE / "connectivity.json"
    # The controls are refused by the same check.
    refused = {}
    for kind in CONTROLS:
        layout = read(source)
        damage(layout, kind, manifest_origin(), labels)
        try:
            check(layout, manifest_origin(), external_pins(layout), labels)
        except ValueError as error:
            refused[kind] = str(error)
        else:
            sys.exit(f"the {kind} control was not refused")
    record["controls_refused"] = refused
    text = json.dumps(record, indent=1, sort_keys=True) + "\n"
    if args.check:
        if path.read_text() != text:
            sys.exit("DRIFT: connectivity.json differs from a fresh check")
        print("OK")
        return 0
    path.write_text(text)
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
