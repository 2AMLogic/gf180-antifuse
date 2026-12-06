# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Probe the addressed array using only physical metal, vias and original pin sites."""
import argparse
from collections import defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path
import sys
import tempfile

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
SOURCE = LAYOUT.parent / "design/netlists/array_32x32.spice"
sys.path.insert(0, str(LAYOUT))
from gds_helpers import METALS, metal_stack_graph, write_gds


def committed_region(band):
    return LAYOUT / ("array_region_" + band.lower())


@dataclass(frozen=True)
class Target:
    """One addressed-array stream: its netlist, expected populations, the
    directory holding each band's master GDS, and the nets the open and
    short controls cut and bridge. The defaults are the 32 x 32 array.
    """
    source: Path = SOURCE
    top: str = "array_32x32"
    selector_calls: int = 256
    public_pins: int = 75
    cells_per_band: dict = field(default_factory=lambda: {"I": 352, "II": 352, "III": 320})
    region_cells: dict = field(default_factory=lambda: {"I": "array_region_i", "II": "array_region_ii",
                                                        "III": "array_region_iii"})
    region_directory: object = committed_region
    open_net: str = "CSEL_7"
    short_nets: tuple = ("RSEL_0", "RSEL_1")


TARGET = Target()
COMPACT_SHORT = ("RSEL_1", "RSEL_2")


def source_wiring(target):
    calls = {}
    for line in target.source.read_text().splitlines():
        words = line.split()
        if words[:2] == [".subckt", target.top]:
            public = set(words[2:])
        if words and words[0].startswith(("XLC_", "XPC_", "XLR_", "XPR_")):
            fields = [v for v in words if "=" not in v]
            calls[fields[0]] = (fields[-1], fields[1:-1])
    if len(calls) != target.selector_calls or len(public) != target.public_pins:
        raise ValueError("Incomplete addressing schematic")
    return calls, public


def original_pins(layout, cell, master, pins):
    source = db.Layout()
    source.read(str(master / (cell.name + ".gds")))
    if source.dbu != layout.dbu:
        raise ValueError(f"Different database unit for {master.name}")
    original = source.top_cell()
    infos = {source.get_info(n).to_s() for n in source.layer_indices()}
    infos.update(layout.get_info(n).to_s() for n in layout.layer_indices())
    for key in infos:
        info = db.LayerInfo.from_string(key)
        if info.datatype == 10:
            continue
        left = db.Region(original.begin_shapes_rec(source.layer(info)))
        right = db.Region(cell.begin_shapes_rec(layout.layer(info)))
        if not (left ^ right).is_empty():
            raise ValueError(f"Imported masks differ on {cell.name} {info}")
    sites = {}
    for number in METALS:
        for text in db.Texts(original.shapes(source.layer(number, 10))).each():
            if text.string in sites:
                raise ValueError(f"Duplicate source terminal on {cell.name}: {text.string}")
            sites[text.string] = (number, db.Point(text.x, text.y))
    if sites.keys() != pins:
        raise ValueError(f"Source terminal set differs for {cell.name}")
    return sites


def probe(path, fault=None, hv10_directory=None, target=TARGET, masters_directory=None):
    layout = db.Layout()
    layout.read(str(path))
    top = layout.top_cell()
    if layout.cell("pg60_folded") is not None:
        if masters_directory is None:
            from compact.build import generate_masters
            with tempfile.TemporaryDirectory() as temp:
                generate_masters(Path(temp))
                return probe(path, fault, hv10_directory, target, Path(temp))
        target = replace(target, short_nets=COMPACT_SHORT)
    for inst in top.each_inst():
        # Preserve the mask dimensions and the GF180 Manhattan manufacturing grid.
        # Orthogonal rotations and reflections preserve both. Scaled geometry does not.
        if inst.cplx_trans.is_complex():
            raise ValueError(f"Non-unit or non-orthogonal transform on {inst.property(1)}")
        placements = inst.cell_inst.size()
        if placements != 1:
            raise ValueError(f"Expected one physical placement for {inst.property(1)}, found {placements}")
    _, _, island = metal_stack_graph(layout, top)

    selectors, public = source_wiring(target)
    connections = defaultdict(set)
    public_sites = {}
    for text in db.Texts(top.shapes(layout.layer(81, 10))).each():
        if text.string in public_sites:
            raise ValueError("Duplicate top-level terminal")
        point = db.Point(text.x, text.y)
        public_sites[text.string] = point
        connections[text.string].add(island(81, point))
    if public_sites.keys() != public:
        raise ValueError(f"Public {target.public_pins}-port array interface differs from the schematic")
    sites = {}
    seen = set()
    expected_instances = set(selectors) | {f"Xregion_{band}" for band in target.cells_per_band}
    for inst in top.each_inst():
        ident = inst.property(1)
        if ident not in expected_instances or ident in seen:
            raise ValueError(f"Unknown or duplicate address instance {ident}")
        seen.add(ident)
        cell = inst.cell
        name = cell.name
        if ident.startswith("Xregion_"):
            band = ident.removeprefix("Xregion_")
            kind = target.region_cells[band]
            master = masters_directory / kind if masters_directory else target.region_directory(band)
            leaf_calls = [line.split() for line in target.source.read_text().splitlines()
                          if line.startswith("Xc_") and line.split()[2].endswith("_" + band)]
            if len(leaf_calls) != target.cells_per_band[band]:
                raise ValueError(f"Unexpected cell population in Region {band}")
            formal = sorted({net for fields in leaf_calls for net in fields[1:5]})
            nets = formal
        else:
            kind, nets = selectors[ident]
            master = (hv10_directory if kind == "ls_hv10" and hv10_directory
                      else LAYOUT / "array_addressing" / kind)
            if masters_directory is not None:
                master = masters_directory / kind
            lines = (SOURCE.parent / (kind + ".spice")).read_text().splitlines()
            words = next(line for line in lines if line.startswith(".subckt ")).split()
            formal = [word for word in words[2:] if "=" not in word]
        if name != kind:
            raise ValueError(f"Wrong master on {ident}: {name}")
        if name not in sites:
            sites[name] = original_pins(layout, cell, master, set(formal))
        for pin, net_name in zip(formal, nets, strict=True):
            number, local = sites[name][pin]
            connections[net_name].add(island(number, inst.cplx_trans * local))
    if seen != expected_instances:
        raise ValueError("Incomplete set of selector and array instances")
    opens = {net for net, values in connections.items() if len(values) != 1}
    if opens != ({target.open_net} if fault in ("open", "bridge-open") else set()):
        raise ValueError(f"Unexpected disconnected address/supply nets: {sorted(opens)}")
    by_island = defaultdict(set)
    for name, islands in connections.items():
        for i in islands:
            by_island[i].add(name)
    shorts = {tuple(sorted(nets)) for nets in by_island.values() if len(nets) > 1}
    if shorts != ({target.short_nets} if fault == "short" else set()):
        raise ValueError(f"Unexpected aliases: {sorted(shorts)}")
    return public_sites, len(connections)


def compact_fault(layout, top, kind, sites, target):
    if kind == "open":
        # Cut the one via between the named M5 port and its M4 trunk.
        at = sites[target.open_net]
        shapes = top.shapes(layout.layer(41, 0))
        cut, = (s for s in shapes.each() if s.bbox().contains(at))
        cut.delete()
        return
    graph, conductors, _ = metal_stack_graph(layout, top)
    def conductor(net, layer):
        island = graph.probe_net(conductors[81], sites[net])
        return graph.shapes_of_net(island, conductors[layer], True)
    if kind == "bridge-open":
        # Disconnect the shifter input at the other end of the CSEL trunk.
        stem = conductor(target.open_net, 46)
        shapes = top.shapes(layout.layer(40, 0))
        cut, = (s for s in shapes.each() if not (db.Region(s.bbox()) & stem).is_empty())
        cut.delete()
        return
    # A via at a real M4/M5 crossover shorts exactly these adjacent row selects.
    a, b = COMPACT_SHORT
    crossings = ((conductor(a, 46) & conductor(b, 81)) +
                 (conductor(b, 46) & conductor(a, 81)))
    at = min((p.bbox().center() for p in crossings.each()), key=lambda p: (p.x, p.y))
    half = round(0.13 / layout.dbu)
    top.shapes(layout.layer(41, 0)).insert(db.Box(at.x-half, at.y-half, at.x+half, at.y+half))


def fault_copy(source, kind, sites, dest, target=TARGET):
    layout = db.Layout()
    layout.read(str(source))
    top = layout.top_cell()
    if layout.cell("pg60_folded") is not None and kind in ("open", "bridge-open", "short"):
        compact_fault(layout, top, kind, sites, target)
    elif kind == "open":
        port = sites[target.open_net]
        x, y = port.x, port.y - round(2 / layout.dbu)
        shapes = top.shapes(layout.layer(46, 0))
        original = db.Region(shapes)
        cut = db.Box(x - 400, y - 400, x + 400, y + 400)
        shapes.clear()
        shapes.insert(original - db.Region(cut))
    elif kind == "bridge-open":
        # Cut the near-source M5 jumper on the column-select input.
        port = sites[target.open_net]
        shapes = top.shapes(layout.layer(81, 0))
        jumps = [shape.bbox() for shape in shapes.each()
                 if shape.bbox().center().x == port.x and shape.bbox().height() == 2500
                 and shape.bbox().width() == 500 and shape.bbox().top < port.y]
        jumper, = jumps
        middle = jumper.center().y
        cut = db.Box(jumper.left, middle - 100, jumper.right, middle + 100)
        original = db.Region(shapes)
        shapes.clear()
        shapes.insert(original - db.Region(cut))
    elif kind in ("XPC_11", "Xregion_III"):
        inst, = [entry for entry in top.each_inst() if entry.property(1) == kind]
        offset = db.Vector(0, round(3000 / layout.dbu))
        inst.cell_inst = db.CellInstArray(inst.cell_index, inst.trans, offset, db.Vector(), 2, 1)
    elif kind in ("scaled-selector", "rotated-region"):
        ident = "XLR_0_I" if kind == "scaled-selector" else "Xregion_III"
        inst, = [entry for entry in top.each_inst() if entry.property(1) == ident]
        transform = inst.cplx_trans
        if kind == "scaled-selector":
            transform.mag = 0.5
        else:
            transform.angle = 45.0
        inst.cplx_trans = transform
    elif kind == "short":
        a, b = (sites[net] for net in target.short_nets)
        # Join the two M5 landing pads along their adjacent channel rows.
        shapes = top.shapes(layout.layer(81, 0))
        shapes.insert(db.Box(min(a.x, b.x)-250, a.y-250, max(a.x, b.x)+250, a.y+250))
        shapes.insert(db.Box(b.x-250, min(a.y,b.y)-250, b.x+250, max(a.y,b.y)+250))
    else:
        raise ValueError(f"Unknown physical control {kind}")
    write_gds(layout, dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--array-layout", type=Path, default=HERE / "array_32x32.gds")
    parser.add_argument("--hv10-directory", type=Path, help="Compare ls_hv10 masks and pins to this master")
    args = parser.parse_args()
    source = args.array_layout.resolve()
    with tempfile.TemporaryDirectory() as tmp:
        layout = db.Layout()
        layout.read(str(source))
        masters = None
        if layout.cell("pg60_folded") is not None:
            from compact.build import generate_masters
            from compact.area import require_compact
            require_compact(layout)
            masters = Path(tmp)
            generate_masters(masters)
        sites, count = probe(source, hv10_directory=args.hv10_directory, masters_directory=masters)
        print(f"75 pins, 256 selector macros, three complete memory regions, {count} distinct interface nets")
        for kind in ("open", "bridge-open", "short"):
            fault = Path(tmp) / (kind + ".gds")
            fault_copy(source, kind, sites, fault)
            probe(fault, kind, args.hv10_directory, masters_directory=masters)
            print(f"Physical {kind} control detected")
        rejected = {
            "XPC_11": "Expected one physical placement for XPC_11, found 2",
            "Xregion_III": "Expected one physical placement for Xregion_III, found 2",
            "scaled-selector": "Non-unit or non-orthogonal transform on XLR_0_I",
            "rotated-region": "Non-unit or non-orthogonal transform on Xregion_III",
        }
        for ident, reason in rejected.items():
            duplicate = Path(tmp) / (ident + ".gds")
            fault_copy(source, ident, sites, duplicate)
            try:
                probe(duplicate, hv10_directory=args.hv10_directory, masters_directory=masters)
            except ValueError as exc:
                if str(exc) != reason:
                    raise
            else:
                raise AssertionError(f"Invalid GDS placement escaped the probe: {ident}")
            print(f"Rejected {ident}: {reason}")


if __name__ == "__main__":
    main()
