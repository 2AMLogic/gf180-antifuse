# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Verify the routed bit-line test path: a physical probe and LVS fault controls.

Two oracles, because either alone leaves a gap.

The physical probe (KLayout LayoutToNetlist over the Metal1-Metal5 stack)
follows the metal of outline.json: every net's probe points sit on one metal
island, the thirty-eight nets are thirty-eight distinct islands, and each of
the fourteen pin texts sits on its own net's island.

LVS against the block's reference is run intact and on two faults made by
editing one top-level Metal4 shape: the force switch's gate lane cut between
its two channels, and the BTF and BLG_I pin pads bridged. Either must fail
both oracles.

    uv run --no-project --script layout/test_path/check.py      # PDK_ROOT set
"""
import json
import sys
import tempfile
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
KLT = Path(sys.executable).with_name("klt")
TOP = "test_path"
M4, TEXT = 46, 10
# Populations of the block's reference: fourteen public pins, the control
# gates' internal nodes, and the forty-five cards (seventy-six fingers).
NETS, DEVICES, PINS = 38, 76, 14
sys.path.insert(0, str(LAYOUT))
from gds_helpers import metal_stack_graph, write_gds  # noqa: E402
from native_deck import run_klt_lvs  # noqa: E402


def outline():
    return json.loads((HERE / "outline.json").read_text())


def probe(layout):
    """(island, pin_island) over the committed or a faulted stream."""
    top = layout.cell(TOP)
    _, _, island = metal_stack_graph(layout, top)
    texts = {t.string: t for t in db.Texts(top.shapes(layout.layer(M4, TEXT))).each()}
    return island, texts


def expect_probe(layout, fault=None):
    """The two connectivity rules; `fault` names the control that must break one of them."""
    island, texts = probe(layout)
    o = outline()

    def cluster(metal, x, y):
        return island(metal, db.Point(round(x / layout.dbu), round(y / layout.dbu)))

    # a lane net is probed on its Metal4 lane where it meets a channel; a net of
    # one row, on its Metal3 channel above each of its terminals
    net_islands = {net: {cluster(M4 if net in o["lanes"] else 42, x, y) for x, y in points}
                   for net, points in o["probes"].items()}
    split = sorted(net for net, found in net_islands.items() if len(found) != 1)
    pins = {net: cluster(M4, x, y) for net, (x, y) in o["pins"].items()}
    names = sorted(texts)
    clusters = {net: island(M4, db.Point(texts[net].x, texts[net].y)) for net in names}
    pairs = [(a, b) for i, a in enumerate(names) for b in names[i + 1:] if clusters[a] == clusters[b]]
    shorts = sorted({net for pair in pairs for net in pair})
    failed = []
    if split:
        failed.append(f"nets on more than one island: {split}")
    if shorts:
        failed.append(f"pins shorted: {shorts}")
    if names != sorted(o["pins"]) or any(clusters[net] != pins[net] for net in names):
        failed.append("a pin text is missing or off its net")
    if fault is None:
        if failed:
            raise ValueError("Physical probe failed: " + "; ".join(failed))
        return f"{len(net_islands)} nets each on one island, {PINS} pins each on their net"
    if fault == "lane_cut":
        if split != ["G_T"] or len(failed) != 1:
            raise ValueError(f"The lane cut did not split exactly G_T: {failed}")
        return "fails as it must: G_T on two islands"
    if fault == "pin_bridge":
        if shorts != ["BLG_I", "BTF"] or len(failed) != 1:
            raise ValueError(f"The pin bridge did not short exactly BTF and BLG_I: {failed}")
        return "fails as it must: BTF and BLG_I on one island"


def fault_copy(kind, out):
    """The committed stream with one top-level Metal4 edit."""
    layout = db.Layout()
    layout.read(str(HERE / f"{TOP}.gds"))
    top = layout.cell(TOP)
    metal = layout.layer(M4, 0)
    if kind == "lane_cut":
        # G_T's lane between its switch-row and gate-row channels: the one Metal4
        # shape under the midpoint of its two channel crossings
        o = outline()
        crossings = sorted(by for _lx, by in o["probes"]["G_T"])
        mid = db.Point(round(o["lanes"]["G_T"] / layout.dbu), round((crossings[0] + crossings[-1]) / 2 / layout.dbu))
        victims = [s for s in top.shapes(metal).each() if s.bbox().contains(mid)]
        if len(victims) != 1:
            raise ValueError(f"Expected the G_T lane alone under {mid}, found {len(victims)} shapes")
        top.shapes(metal).erase(victims[0])
    elif kind == "pin_bridge":
        o = outline()
        (x0, y0), (x1, _y1) = o["pins"]["BTF"], o["pins"]["BLG_I"]
        top.shapes(metal).insert(db.Box(round(min(x0, x1) / layout.dbu), round((y0 - 0.2) / layout.dbu),
                                        round(max(x0, x1) / layout.dbu), round((y0 + 0.2) / layout.dbu)))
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
    if fault == "lane_cut" and counts["nets"]["layout"] != NETS + 1:
        raise ValueError(f"The lane cut did not isolate exactly one net: {counts}")
    if fault == "pin_bridge" and counts["nets"]["layout"] != NETS - 1:
        raise ValueError(f"The pin bridge did not merge exactly two nets: {counts}")
    return f"mismatch rejected ({counts['nets']['layout']} layout nets against {counts['nets']['reference']})"


def lvs(gds, work):
    return run_klt_lvs(KLT, HERE / "lvs_request.json", gds, HERE / "reference.spice", work,
                       expected_exit=(0, 3))


def main():
    gds = HERE / f"{TOP}.gds"
    layout = db.Layout()
    layout.read(str(gds))
    if layout.dbu != 0.001:
        raise ValueError(f"{gds} is not on the 1 nm grid")
    print(f"Intact physical probe: {expect_probe(layout)}")
    print(f"Intact LVS: {expect_lvs(lvs(gds, Path(tempfile.mkdtemp())), None)}")
    committed = json.loads((HERE / "lvs_report.json").read_text())
    if committed["status"] != "match" or committed["error_count"]:
        raise ValueError("The committed LVS report is not a match")
    for kind in ("lane_cut", "pin_bridge"):
        work = Path(tempfile.mkdtemp())
        fault = work / f"{kind}.gds"
        fault_copy(kind, fault)
        faulty = db.Layout()
        faulty.read(str(fault))
        print(f"{kind}: probe {expect_probe(faulty, kind)}; LVS {expect_lvs(lvs(fault, work), kind)}")


if __name__ == "__main__":
    main()
