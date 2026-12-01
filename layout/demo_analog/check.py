# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Verify the routed demo analog assembly: a physical probe and LVS fault controls.

Two oracles, because either alone leaves a gap.

The physical probe (KLayout LayoutToNetlist over the Metal1-Metal5 stack of
the flattened top) follows the metal: the legs' BLG_I pad must sit on the
array's BLG_I channel, the legs' VSS pad on the array's VSS channel, the
array's PLG_I channel on that same VSS, every leg pin on its stub-top pin
text, and the seventeen public pins must be seventeen distinct clusters.

LVS against the assembly's reference (legs' BLG_I on the array's, the
array's PLG_I on VSS) is run intact and on faults made by removing or adding
one top-level Metal5 shape: the legs' BLG_I riser cut, the plate-return
riser cut, the BLG_I riser bridged to the adjacent VSS riser, and the
PROG_EN / READ_EN pin texts exchanged (the circuit still matches -- the
interlock is symmetric -- and the same-name pin pairing rejects it).

A cut on the VSS run is NOT an LVS fault in this deck and the record says so:
the deck ties every NMOS body and substrate tie to one `connect_global`
substrate node, so the p-substrate joins the two blocks' VSS whatever the
metal does. The physical probe is what verifies that run, and a VSS cut is
one of its controls.

    uv run --no-project --script layout/demo_analog/check.py      # PDK_ROOT set
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
KLT = Path(sys.executable).with_name("klt")
TOP = "demo_analog"
# Flattened populations of the assembly's reference: seventeen public pins,
# the two blocks' internal nets, and the legs' fifty and the array's sixty cards.
NETS, DEVICES, PINS = 70, 110, 17
METAL, VIA = (34, 36, 42, 46, 81), (35, 38, 40, 41)
M5, M4 = 81, 46
WIDTH = 0.5
BLOCKS = {"demo_legs": (42, 46), "array_3x3": (81, 81)}     # pin text layer, conductor to probe


def outline():
    return json.loads((HERE / "outline.json").read_text())


def routes():
    return {r["net"]: r["segments_um"] for r in outline()["routes"]}


def block_pins():
    """{block: {pin: (metal, top-level point)}} from each block's own pin texts and its placement."""
    o = outline()
    out = {}
    for block, (text_layer, metal) in BLOCKS.items():
        layout = db.Layout()
        layout.read(str(LAYOUT / block / f"{block}.gds"))
        dx, dy = o["blocks"][block]["offset_um"]
        out[block] = {t.string: (metal, db.Point(round((t.x * layout.dbu + dx) / 0.001), round((t.y * layout.dbu + dy) / 0.001)))
                      for t in db.Texts(layout.top_cell().shapes(layout.layer(text_layer, 10))).each()}
    return out


def probe(gds):
    """`island(metal, point)` -> cluster id, over the flattened metal stack."""
    layout = db.Layout()
    layout.read(str(gds))
    if layout.dbu != 0.001:
        raise ValueError(f"{gds} is not on the 1 nm grid")
    top = layout.cell(TOP)
    graph = db.LayoutToNetlist(top.name, layout.dbu)
    conductors = {}
    for number in METAL:
        layer = db.Region(top.begin_shapes_rec(layout.layer(number, 0))).merged()
        graph.register(layer, f"metal_{number}")
        graph.connect(layer)
        conductors[number] = layer
    for i, number in enumerate(VIA):
        layer = db.Region(top.begin_shapes_rec(layout.layer(number, 0))).merged()
        graph.register(layer, f"via_{number}")
        graph.connect(layer)
        graph.connect(conductors[METAL[i]], layer)
        graph.connect(layer, conductors[METAL[i + 1]])
    graph.extract_netlist()
    texts = db.Texts(top.shapes(layout.layer(81, 10)))

    def island(metal, point):
        net = graph.probe_net(conductors[metal], point)
        if net is None:
            raise ValueError(f"No {metal}/0 conductor at {point} in {Path(gds).name}")
        return net.cluster_id

    def pin(name):
        hits = [t for t in texts.each() if t.string == name]
        if len(hits) != 1:
            raise ValueError(f"Pin {name} has {len(hits)} texts")
        return island(M5, db.Point(hits[0].x, hits[0].y))

    return island, pin, texts


def expect_probe(gds, cut=None, swap=False):
    """The three connections, the stub tops and the pin map; `cut` names a route whose
    first segment is gone, `swap` the exchanged PROG_EN / READ_EN pin texts."""
    island, pin, texts = probe(gds)
    blocks = block_pins()
    legs, array = blocks["demo_legs"], blocks["array_3x3"]
    checks = [("legs' BLG_I pad on the array's BLG_I channel", island(*legs["BLG_I"]) == island(*array["BLG_I"])),
              ("legs' VSS pad on the array's VSS channel", island(*legs["VSS"]) == island(*array["VSS"])),
              ("array's PLG_I channel on VSS", island(*array["PLG_I"]) == island(*array["VSS"]))]
    checks += [(f"legs' {n} pad on its pin text", island(*legs[n]) == pin(n)) for n in legs]
    names = sorted({t.string for t in texts.each()})
    clusters = {n: pin(n) for n in names}
    shorts = [(a, b) for i, a in enumerate(names) for b in names[i + 1:] if clusters[a] == clusters[b]]
    checks.append(("seventeen public pins on seventeen distinct nets", len(names) == PINS and not shorts))
    connections = checks[:3]
    failed = [label for label, ok in checks if not ok]
    if swap:
        expected = {f"legs' {n} pad on its pin text" for n in ("PROG_EN", "READ_EN")}
        if set(failed) != expected:
            raise ValueError(f"The pin swap did not fail exactly the two enable pads' pin texts: {failed}")
        return "fails as it must on the PROG_EN and READ_EN pin texts, 11 pass"
    if cut is None and failed:
        raise ValueError("Physical probe failed: " + "; ".join(failed) + (f"; shorted pins {shorts}" if shorts else ""))
    if cut is not None:
        expected = {"BLG_I": connections[0][0], "VSS": connections[1][0], "PLG_I": connections[2][0],
                    "short": "seventeen public pins on seventeen distinct nets"}[cut]
        # the named connection (or the pin map) fails and the other two connections hold
        if expected not in failed or any(label in failed for label, _ in connections if label != expected):
            raise ValueError(f"The {cut} control did not fail exactly `{expected}`: {failed}")
    return f"{len(checks)} checks pass" if not failed else f"fails as it must on `{expected}`, {len(checks) - len(failed)} pass"


def box(segment):
    x0, y0, x1, y1 = segment
    h = WIDTH / 2
    return db.DBox(min(x0, x1) - h, min(y0, y1) - h, max(x0, x1) + h, max(y0, y1) + h)


def fault_copy(kind, out):
    """The committed stream with one top-level Metal5 edit: `kind` names the net
    whose riser is cut (BLG_I, PLG_I or VSS), or `short` for the BLG_I-to-VSS bridge."""
    layout = db.Layout()
    layout.read(str(HERE / f"{TOP}.gds"))
    top = layout.cell(TOP)
    metal = layout.layer(M5, 0)
    victim = box(routes()[kind if kind != "short" else "BLG_I"][0]).to_itype(layout.dbu)
    shape = next(s for s in top.shapes(metal).each() if s.box == victim)
    if kind == "short":
        # widen the BLG_I riser west until it touches the VSS riser 3 um away
        grown = db.Box(victim.left - round(3.0 / layout.dbu), victim.bottom, victim.right, victim.top)
        top.shapes(metal).replace(shape, grown)
    else:
        top.shapes(metal).erase(shape)
    layout.write(str(out))


def pin_swap(out):
    layout = db.Layout()
    layout.read(str(HERE / f"{TOP}.gds"))
    top = layout.cell(TOP)
    texts = layout.layer(81, 10)
    shapes = {s.text.string: s for s in top.shapes(texts).each()}
    a, b = shapes["PROG_EN"], shapes["READ_EN"]
    ax, ay, bx, by = a.text.x, a.text.y, b.text.x, b.text.y
    top.shapes(texts).erase(a)
    top.shapes(texts).erase(b)
    top.shapes(texts).insert(db.Text("PROG_EN", bx, by))
    top.shapes(texts).insert(db.Text("READ_EN", ax, ay))
    layout.write(str(out))


def lvs(gds, work):
    request = json.loads((HERE / "lvs_request.json").read_text())
    request["layout"]["file"] = str(gds)
    request["reference"]["netlist"] = str(HERE / "reference.spice")
    path = work / "check.json"
    path.write_text(json.dumps(request))
    run = subprocess.run([KLT, "lvs", path, "--format", "json"], capture_output=True, text=True)
    if run.returncode not in (0, 3):
        raise ValueError(f"LVS exit {run.returncode}: {run.stdout[:380]} {run.stderr}")
    return json.loads(run.stdout)


def expect_lvs(report, fault):
    counts = report["counts"]
    pins = {(p["layout"], p["reference"]) for p in report["net_correspondence"] if p["pin"]}
    if fault is None:
        ports = (HERE / "reference.spice").read_text().splitlines()[0].split()[2:]
        if (report["status"] != "match" or report["error_count"]
                or any(set(counts[k].values()) != {n} for k, n in (("nets", NETS), ("devices", DEVICES), ("pins", PINS)))
                or pins != {(n, n) for n in ports}):
            raise ValueError(f"Incomplete comparison: {counts} {sorted(pins)}")
        return f"match, {NETS}/{NETS} nets, {DEVICES}/{DEVICES} devices, {PINS}/{PINS} same-named pins"
    if fault == "pin_swap":
        swapped = {("PROG_EN", "READ_EN"), ("READ_EN", "PROG_EN")}
        if report["status"] != "match" or pins & swapped != swapped:
            raise ValueError(f"The enable pin swap was not exposed by the same-name pairing: {report['status']} {sorted(pins)}")
        return "circuit matches; the same-name pin pairing rejects it (PROG_EN <-> READ_EN)"
    if report["status"] != "mismatch" or not report["error_count"]:
        raise ValueError(f"The {fault} was not rejected: {report['status']} {counts}")
    if fault != "short" and counts["nets"]["layout"] != NETS + 1:
        raise ValueError(f"The {fault} did not isolate exactly one net: {counts}")
    return f"mismatch rejected ({counts['nets']['layout']} layout nets against {counts['nets']['reference']})"


def main():
    gds = HERE / f"{TOP}.gds"
    print(f"Intact physical probe: {expect_probe(gds)}")
    print(f"Intact LVS: {expect_lvs(lvs(gds, Path(tempfile.mkdtemp())), None)}")
    committed = json.loads((HERE / "lvs_report.json").read_text())
    if committed["status"] != "match" or committed["error_count"]:
        raise ValueError("The committed LVS report is not a match")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for kind in ("BLG_I", "PLG_I", "VSS", "short"):
            fault = work / f"{kind}.gds"
            fault_copy(kind, fault)
            print(f"{kind} {'bridge to VSS' if kind == 'short' else 'riser cut'}: probe {expect_probe(fault, cut=kind)}")
            if kind == "VSS":
                # the deck's substrate global joins the blocks' VSS regardless of the metal
                counts = lvs(fault, work)["counts"]
                print(f"VSS riser cut: LVS still reads {counts['nets']['layout']} nets -- the p-substrate is one "
                      f"connect_global node in this deck; the probe above is the oracle for this run")
            else:
                print(f"{kind}: LVS {expect_lvs(lvs(fault, work), 'short' if kind == 'short' else 'open')}")
        swap = work / "pin_swap.gds"
        pin_swap(swap)
        print(f"pin swap: probe {expect_probe(swap, swap=True)}, LVS {expect_lvs(lvs(swap, work), 'pin_swap')}")


if __name__ == "__main__":
    main()
