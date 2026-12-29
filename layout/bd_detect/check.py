# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Verify the routed breakdown-detect front end: a physical probe and LVS fault controls.

The physical probe (KLayout LayoutToNetlist over the Metal1-Metal5 stack)
follows the metal of outline.json: every net's probe points sit on one metal
island, no two nets share one, and each of the six pin texts sits on its own
net's island. A Via4 on a MIM top plate (FuseTop) stops at the plate.

LVS against the block's reference is run intact and on two faults made by
editing top-level Metal2: one `cmp` riser removed, and two neighbouring pin
stubs bridged. Either must fail both oracles.

The stock PCell cells of the stream are also compared, layer by layer, with a
fresh draw of the pinned PDK's PCell: no shape inside one may be added, removed
or moved (spec/pdk-pcell-drc-exception-decision.md).

The 10 V device is asymmetric and neither LVS deck tells its drain from its
source, so each placement's terminals are traced from the stream: the drain is
the diffusion under the MVSD marker, the sources the ones outside it. The
control is a scratch stream with the two 20 um switches reversed; it matches
KLT LVS and the trace has to reject it.

    uv run --no-project --script layout/bd_detect/check.py      # PDK_ROOT set
"""
import json
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
KLT = Path(sys.executable).with_name("klt")
TOP = "bd_detect"
M2, TEXT, VIA4, FUSETOP = 36, 10, 41, 75
# Populations of the block's reference: nets, devices (series segments counted) and pins.
NETS, DEVICES, PINS = 78, 103, 6
CUT_NET = "cmp"
# The 10 V device's layers: COMP, poly, contact, Metal1 and the drain-side MVSD marker.
COMP, POLY, CONTACT, M1, MVSD = 22, 30, 33, 34, 210
SWITCHES = ("MXSWP", "MXSWN")
sys.path.insert(0, str(LAYOUT))
from gds_helpers import metal_stack_graph, write_gds  # noqa: E402
from native_deck import run_klt_lvs  # noqa: E402


def outline():
    return json.loads((HERE / "outline.json").read_text())


def bridged_pins():
    """The two pins whose stubs stand closest in x."""
    order = sorted(outline()["pins"].items(), key=lambda p: p[1][0])
    a, b = min(zip(order, order[1:]), key=lambda pair: pair[1][1][0] - pair[0][1][0])
    return sorted((a[0], b[0]))


def probe(layout):
    """(island, texts) over the committed or a faulted stream; the layout is flattened here."""
    top = layout.cell(TOP)
    top.flatten(-1, True)
    plates = db.Region(top.begin_shapes_rec(layout.layer(FUSETOP, 0)))
    vias = db.Region(top.begin_shapes_rec(layout.layer(VIA4, 0))).outside(plates)
    top.shapes(layout.layer(VIA4, 0)).clear()
    top.shapes(layout.layer(VIA4, 0)).insert(vias)
    _, _, island = metal_stack_graph(layout, top)
    texts = {t.string: t for t in db.Texts(top.shapes(layout.layer(M2, TEXT))).each()}
    return island, texts


def expect_probe(layout, fault=None):
    """The connectivity rules; `fault` names the control that must break one of them."""
    island, texts = probe(layout)
    o = outline()

    def cluster(x, y):
        return island(M2, db.Point(round(x / layout.dbu), round(y / layout.dbu)))

    net_islands = {net: {cluster(x, y) for x, y in points} for net, points in o["probes"].items()}
    split = sorted(net for net, found in net_islands.items() if len(found) != 1)
    owners = {}
    for net, found in net_islands.items():
        for one in found:
            owners.setdefault(one, []).append(net)
    shorts = sorted({net for nets in owners.values() if len(nets) > 1 for net in nets})
    failed = []
    if split:
        failed.append(f"nets on more than one island: {split}")
    if shorts:
        failed.append(f"nets shorted: {shorts}")
    if sorted(texts) != sorted(o["pins"]) or any(
            island(M2, db.Point(texts[n].x, texts[n].y)) != cluster(*o["pins"][n]) for n in texts):
        failed.append("a pin text is missing or off its net")
    if fault is None:
        if failed:
            raise ValueError("Physical probe failed: " + "; ".join(failed))
        return f"{len(net_islands)} nets each on one island, {len(texts)} pins each on their net"
    if fault == "riser_cut":
        if split != [CUT_NET] or len(failed) != 1:
            raise ValueError(f"The riser cut did not split exactly {CUT_NET}: {failed}")
        return f"fails as it must: {CUT_NET} on two islands"
    if fault == "pin_bridge":
        a, b = bridged_pins()
        if shorts != [a, b] or len(failed) != 1:
            raise ValueError(f"The pin bridge did not short exactly {a} and {b}: {failed}")
        return f"fails as it must: {a} and {b} on one island"


def pcell_placements(layout, cell, trans=None):
    """(PCell cell, its transform into the block) for every 10 V device in the stream."""
    for inst in cell.each_inst():
        child = layout.cell(inst.cell_index)
        placed = inst.trans if trans is None else trans * inst.trans
        if child.name.startswith("nfet_10v0_asym_"):
            yield child, placed
        else:
            yield from pcell_placements(layout, child, placed)


def pcell_contacts(layout, leaf):
    """{(terminal, finger side): contact centres} of one PCell cell, in its own coordinates.

    Sides are -1 (west) and 1 (east); the shared drain and the body ring are side 0.
    """
    def region(number):
        return db.Region(leaf.begin_shapes_rec(layout.layer(number, 0))).merged()

    comp, poly, contacts, mvsd = (region(n) for n in (COMP, POLY, CONTACT, MVSD))
    channel = comp.interacting(mvsd)
    groups = {
        "D": contacts.interacting(channel & mvsd),
        "S": contacts.interacting(channel).not_interacting(mvsd),
        "G": contacts.interacting(poly),
        "B": contacts.interacting(comp.not_interacting(mvsd)),
    }
    found = {}
    for terminal, group in groups.items():
        for one in group.each():
            at = one.bbox().center()
            side = 0 if terminal in "DB" else (1 if at.x > 0 else -1)
            found.setdefault((terminal, side), []).append(at)
    if sum(map(len, found.values())) != contacts.count():
        raise ValueError(f"{leaf.name}: a contact is on no terminal or on two")
    return found


def expected_terminals():
    """(drain, the two fingers' (gate, source), body) of each 10 V device, from the netlist."""
    import generate

    out = []
    for _, (drain, gate, source, body), model, sizes in (c for c in generate.cards() if c[2] == "nfet_10v0_asym"):
        other = (body, drain) if sizes["W"] in generate.DUMMIED else (gate, source)    # the tied-off finger
        out.append((drain, tuple(sorted([(gate, source), other])), body))
    return sorted(out)


def expect_terminals(layout, probes, fault=False):
    """Each 10 V placement's drain and outer source contacts reach the netlist's nets."""
    top = layout.cell(TOP)
    devices = [{key: [trans.trans(at) for at in points] for key, points in pcell_contacts(layout, leaf).items()}
               for leaf, trans in pcell_placements(layout, top)]
    island, _ = probe(layout)      # flattens, so the placements are collected first
    names = {island(M2, db.Point(round(x / layout.dbu), round(y / layout.dbu))): net
             for net, points in probes.items() for x, y in points}

    def net_of(points):
        found = {island(M1, at) for at in points}
        return names.get(found.pop(), "?") if len(found) == 1 else "split"

    traced = []
    for device in devices:
        nets = {key: net_of(points) for key, points in device.items()}
        fingers = tuple(sorted((nets[("G", side)], nets[("S", side)]) for side in (-1, 1)))
        traced.append((nets[("D", 0)], fingers, nets[("B", 0)]))
    traced.sort()
    want = expected_terminals()
    if not fault:
        if traced != want:
            raise ValueError(f"10 V terminals are not the netlist's: {traced} against {want}")
        return f"{len(traced)} devices, each drain, source, gate and body on the netlist's net"
    # reversed switches: exactly the two switches differ, drain and sources exchanged
    reversed_ones = [(s, ((g, d), (g, d)), b) for d, ((g, s), other), b in want if (g, s) == other]
    kept = [device for device in want if device[1][0] != device[1][1]]
    if len(reversed_ones) != len(SWITCHES) or traced != sorted(kept + reversed_ones):
        raise ValueError(f"The reversed switches were not traced as such: {traced}")
    return f"fails as it must: {', '.join(sorted(r[0] for r in reversed_ones))} on the switch drains"


def reversed_switches(work):
    """A scratch stream with D and S of the two switches exchanged: (stream, its probe points)."""
    import generate

    cards = generate.cards

    def swapped():
        return [(inst, [nodes[2], nodes[1], nodes[0], nodes[3]] if inst in SWITCHES else nodes, model, sizes)
                for inst, nodes, model, sizes in cards()]

    generate.seeds(work)
    generate.cards = swapped
    try:
        record = generate.build(work, work)
    finally:
        generate.cards = cards
    return work / f"{TOP}.gds", record["probes"]


def fault_copy(kind, out):
    """The committed stream with one top-level Metal2 edit."""
    layout = db.Layout()
    layout.read(str(HERE / f"{TOP}.gds"))
    top = layout.cell(TOP)
    metal = layout.layer(M2, 0)
    o = outline()

    def point(x, y):
        return db.Point(round(x / layout.dbu), round(y / layout.dbu))

    if kind == "riser_cut":
        at = point(*o["probes"][CUT_NET][0])
        victims = [s for s in top.shapes(metal).each() if s.bbox().contains(at)]
        if not victims:
            raise ValueError(f"No top-level Metal2 at {at}")
        for shape in victims:
            top.shapes(metal).erase(shape)
    elif kind == "pin_bridge":
        a, b = bridged_pins()
        (x0, y0), (x1, _) = o["pins"][a], o["pins"][b]
        top.shapes(metal).insert(db.Box(point(min(x0, x1), y0 - 0.15), point(max(x0, x1), y0 + 0.15)))
    else:
        raise ValueError(kind)
    write_gds(layout, out)


def expect_lvs(report, fault):
    counts = report["counts"]
    paired = {(p["layout"], p["reference"]) for p in report["net_correspondence"] if p["pin"]}
    if fault is None:
        ports = (HERE / "reference.spice").read_text().splitlines()[0].split()[2:]
        if (report["status"] != "match" or report["error_count"]
                or any(set(counts[k].values()) != {n} for k, n in (("nets", NETS), ("devices", DEVICES), ("pins", PINS)))
                or paired != {(n, n) for n in ports}):
            raise ValueError(f"Incomplete comparison: {counts} {sorted(paired)}")
        return f"match, {NETS}/{NETS} nets, {DEVICES}/{DEVICES} devices, {PINS}/{PINS} same-named pins"
    if report["status"] != "mismatch" or not report["error_count"]:
        raise ValueError(f"The {fault} was not rejected: {report['status']} {counts}")
    expected = NETS + 1 if fault == "riser_cut" else NETS - 1
    if counts["nets"]["layout"] != expected:
        raise ValueError(f"The {fault} did not change the net count by one: {counts}")
    return f"mismatch rejected ({counts['nets']['layout']} layout nets against {counts['nets']['reference']})"


def lvs(gds, work):
    return run_klt_lvs(KLT, HERE / "lvs_request.json", gds, HERE / "reference.spice", work,
                       expected_exit=(0, 3))


def read(path):
    layout = db.Layout()
    layout.read(str(path))
    return layout


def stock_pcells(layout, work):
    """Each PCell cell of the stream is the pinned PDK's own draw, shape for shape."""
    import generate

    generate.seeds(work)
    checked = []
    for finger in generate.PCELL_FINGER.values():
        name = f"nfet_10v0_asym_w{finger:g}".replace(".", "p")
        fresh = read(work / f"{name}.gds")
        fresh.top_cell().flatten(-1, True)
        drawn = layout.cell(f"{name}_2f")
        specs = {(i.layer, i.datatype) for one in (fresh, layout) for i in one.layer_infos()}
        differing = []
        for spec in sorted(specs):
            a = db.Region(fresh.top_cell().begin_shapes_rec(fresh.layer(*spec)))
            b = db.Region(drawn.begin_shapes_rec(layout.layer(*spec)))
            b.transform(db.ICplxTrans(layout.dbu / fresh.dbu))     # the PCell draws on a finer grid
            if not (a ^ b).is_empty():
                differing.append(spec)
        if differing or drawn.child_instances():
            raise ValueError(f"{name}: the drawn cell differs from the stock PCell on {differing}")
        checked.append(drawn.name)
    return f"{', '.join(checked)} identical to the PDK draw"


def main():
    gds = HERE / f"{TOP}.gds"
    print(f"Intact physical probe: {expect_probe(read(gds))}")
    print(f"Stock PCells: {stock_pcells(read(gds), Path(tempfile.mkdtemp()))}")
    print(f"Intact LVS: {expect_lvs(lvs(gds, Path(tempfile.mkdtemp())), None)}")
    committed = json.loads((HERE / "lvs_report.json").read_text())
    if committed["status"] != "match" or committed["error_count"]:
        raise ValueError("The committed LVS report is not a match")
    print(f"Intact 10 V terminals: {expect_terminals(read(gds), outline()['probes'])}")
    work = Path(tempfile.mkdtemp())
    swapped, probes = reversed_switches(work)
    print(f"reversed_switch: terminals {expect_terminals(read(swapped), probes, fault=True)}; "
          f"KLT LVS cannot tell ({expect_lvs(lvs(swapped, work), None)})")
    for kind in ("riser_cut", "pin_bridge"):
        work = Path(tempfile.mkdtemp())
        fault = work / f"{kind}.gds"
        fault_copy(kind, fault)
        print(f"{kind}: probe {expect_probe(read(fault), kind)}; LVS {expect_lvs(lvs(fault, work), kind)}")


if __name__ == "__main__":
    main()
