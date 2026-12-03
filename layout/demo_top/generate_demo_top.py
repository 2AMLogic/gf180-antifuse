#!/usr/bin/env python3
# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Generate the nine-bit Run 3 demo top: demo_top.gds and its pad table (issue #635).

One core, top cell ``demo_top``, holding what the 3 x 3 SPI demo needs between
its pads:

  * the digital macro ``antifuse_digital_top`` routed at N = 3
    (rtl/pnr/n3/antifuse_digital_top.gds), top left;
  * the program and read legs, ``demo_legs`` (layout/demo_legs, issue #634),
    below the macro, placed as drawn: 143.92 x 68.80 um, the measured block in
    place of the 200 x 50 um allowance PR #599 reserved. The legs reach the
    array's selectors in layout/demo_analog; the chip-level routes between
    this block and the array are not drawn here;
  * the 3 x 3 array with its selectors, ``array_3x3`` (layout/array_3x3, issue
    #633), placed as drawn, on the right.

Below the core, four bare pad sites at the full ring pitch, one per dedicated
pad, drawn at the template's pad footprint like layout/run3_top (Metal5 pad,
pad opening, label) and left unconnected: they are the host's ring positions.
The 14 host-shared pads (six signals, eight power) are the host's own frame
pads and are not drawn.

Writes two committed artifacts beside this script:

  demo_top.gds     the composed top (klt draw + klt gen-compose, placement only)
  pad_table.json   machine-readable pad table, placement, per-site split
                   axes and area under both pad-charging conventions

``--check`` regenerates both into a scratch directory and byte-compares them
against the committed copies; like layout/run3_top/assemble_run3_top.py it
stops under any klt release other than the recorded one before composing.
The PEP-723 header pins that release (``KLT_RELEASE``), so

    uv run --no-project --script layout/demo_top/generate_demo_top.py --check

runs under it whatever ``klt`` the host has on PATH -- the form CI runs; the
read-back check below still needs the ``klayout`` binary.

Where the numbers come from. Pad counts and the two charging conventions follow
PR #599 (``feature/issue-595`` at the commit recorded in ``PR599``), which was
open under a ratification hold and not on ``main`` when this was written: its
figures are cited from that branch, not restated as ratified, and this file
depends on nothing from it. PR #599's placement model assumed the six selector
pairs pack into a 54 um column; ``array_3x3`` as drawn is 190.63 x 510.36 um,
so this top places the real macro and the pad table states both cores. The
macro footprints are measured from the committed GDS with ``klt cells``. Area
is geometry; the only PVT-dependent input is the digital route's optimization
corner, and ``corner_basis`` in the pad table says so per number.

Module layout: this file is the compose driver (``klt draw`` + ``klt
gen-compose``), the ``klayout -b`` read-back check and the CLI; the model the
pad table is built from lives in two sibling modules it imports and
re-exports, so ``import generate_demo_top as demo`` (tests/test_demo_top.py)
keeps every model name:

    demo_floorplan.py  floorplan, placement, pad sites and area model
    demo_supply.py     external-vs-pump supply comparison and #636 handoff
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
KLT_RELEASE = "0.9.2"  # the stream the committed GDS was composed with
sys.path.insert(0, str(HERE))

from demo_floorplan import (  # noqa: E402,F401  facade re-exports
    ARRAY, BUDGET_UM2, CELLS, CHANNEL, CORNER_BASIS, DEDICATED, GAP,
    HOST_POWER_PADS, HOST_SIGNALS, LEGS, MATRIX_PITCH, MODEL_GDS, N,
    ON_DIE_PROGRAM_SUPPLY, PAD_CHANNEL, PAD_CONVENTIONS, PAD_DEPTH, PAD_OPEN_UM,
    PAD_SIDE_UM, PAD_WIDTH, PLACED_GDS, PLACED_TARGETS, PR599, PR599_LEG_HEIGHT,
    PR599_LEG_WIDTH, RING_PITCH, ROOT, SITE_RULE, TOP, area, cell_box, emit,
    pad_sites, placement, pr599_model, site_assignment, top_bbox_um)
from demo_supply import (  # noqa: E402,F401  facade re-exports
    SUPPLIER_CANDIDATE_173, WORKING_CONTRACT_640, supply_integration)


def run_checked(cmd: list[str], what: str) -> str:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        sys.exit(f"{what} failed ({r.returncode}):\n{r.stdout}{r.stderr}")
    return r.stdout


def klt_version(klt: list[str]) -> str:
    return run_checked(klt + ["--version"], "klt --version").strip().split()[-1]


def measure(klt: list[str], rel: str) -> dict:
    """A cell's drawn bounding box, in um, straight from the stream."""
    cells = json.loads(run_checked(klt + ["cells", rel, "--top", "--format", "json"], f"klt cells {rel}"))
    top = cells["cells"][0]
    return {"cell_name": top["name"], "bbox_um": top["bbox_um"]}


def wh(box: dict) -> list[float]:
    """Whole dbu of the box's width and height; the subtraction leaves float noise."""
    return [round(box["bbox_um"]["right"] - box["bbox_um"]["left"], 3),
            round(box["bbox_um"]["top"] - box["bbox_um"]["bottom"], 3)]


def build_pad_table(masters: dict, klt_ver: str) -> dict:
    assignment = site_assignment()
    pl = placement(masters)
    dedicated = pad_sites()
    shared = len(HOST_SIGNALS) + HOST_POWER_PADS
    return {
        "schema": "demo-top-pad-table/1",
        "top_cell": TOP,
        "digital_macro": {"n": N, "path": PLACED_GDS["digital_n3"], "bbox_wh_um": masters["digital_n3"]},
        "array_macro": {**ARRAY, "bbox_wh_um": masters["array_3x3"],
                        "note": "placed as drawn, selectors in six 80 um strips; its README's outline "
                                "is what this top must place"},
        "source": PR599,
        "measured_gds_bbox_wh_um": masters,
        "matrix_pitch_um": list(MATRIX_PITCH),
        "legs": {**LEGS, "bbox_wh_um": masters["legs"],
                 "rect_um": [*pl["legs_bbox_target_um"], round(pl["legs_bbox_target_um"][0] + masters["legs"][0], 3),
                             round(pl["legs_bbox_target_um"][1] + masters["legs"][1], 3)],
                 "status": "placed as drawn; routed to the array's selectors in layout/demo_analog (#634); "
                           "the chip-level routes between this block and array_3x3 are not drawn here (#636)"},
        "core": {k: pl[k] for k in ("core_outline_um", "core_area_um2", "left_column_height_um",
                                    "right_column_height_um")},
        "placement": pl,
        "site_assignment": assignment,
        "demo_pads": {
            "dedicated": dedicated,
            "host_signals": [{"pad": p, "direction": d, "host_must_provide": w} for p, d, w in HOST_SIGNALS],
            "host_power_pads": HOST_POWER_PADS,
            "host_power": ["DVDD x4", "DVSS x4"],
            "dedicated_count": len(dedicated),
            "shared_count": shared,
            "used_physical_pads": len(dedicated) + shared,
            "counts_match_pr599": {"dedicated": 4, "shared": 14, "match": len(dedicated) == 4 and shared == 14},
            "charge_basis": "one full CoB ring pitch per dedicated site, at LEF cell depth",
            "charged_site_um": [RING_PITCH, PAD_DEPTH],
            "lef_cell_um": [PAD_WIDTH, PAD_DEPTH],
            "charged_pad_area_um2": len(dedicated) * RING_PITCH * PAD_DEPTH,
            "lef_pad_area_um2": len(dedicated) * PAD_WIDTH * PAD_DEPTH,
            "on_die_program_supply": {
                **ON_DIE_PROGRAM_SUPPLY,
                "statement": "If the on-die program supply (issue #637, gf180-charge-pump) lands, the "
                             "dedicated VPP pad is removed and the dedicated count drops to 3; the 14 "
                             "host-shared pads are unchanged.",
                "dedicated_count_after": len(dedicated) - 1,
            },
        },
        "area": area(pl, pr599_model(masters), len(dedicated)),
        "supply_integration": supply_integration(pl, masters, len(dedicated), shared),
        "corner_basis": CORNER_BASIS,
        "not_claimed": [
            "No routing: the pads, the digital macro and the array are placed, not connected.",
            "No routing between the legs and the array at this level: the legs are placed as drawn; "
            "their routed assembly with the array is layout/demo_analog.",
            "No pad cell, clamp or ESD structure: the dedicated sites are bare pads at the template footprint.",
            "No chip-level DRC or LVS of this top (follow-up issue).",
            "Programming yield, read margin and the electrical behavior of anything placed here.",
            "PR #599's figures are a citation from its branch, not a ratified sizing.",
        ],
        "provenance": {
            "klt_version": klt_ver,
            "input_hashes": {label: "sha256:" + hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
                             for label, rel in {**PLACED_GDS, **MODEL_GDS}.items()},
            "geometry_basis": "capacitor W/L: spec/capacitor-geometry-decision.md; access W/L: the drawn "
                              "XM1 literals of layout/cell_*/lvs_reference.spice (layout/run3_top/generate_run3_top.py)",
        },
    }


# --- GDS composition -----------------------------------------------------------
def draw_block(klt: list[str], work: Path, block_id: str, shapes: list, labels: list) -> tuple[dict, tuple]:
    gds = work / f"{block_id}.gds"
    req = {"shapes": shapes, "labels": labels}
    resp = json.loads(run_checked(klt + ["draw", "--params", json.dumps(req), "--cell-name", block_id,
                                         "-o", str(gds), "--format", "json"], "klt draw"))
    # a drawn block's own bbox corner: anchoring there is the identity translation
    anchor = (resp["bbox_um"]["x0"], resp["bbox_um"]["y0"])
    return {"id": block_id, "cell": {"gds_path": str(gds), "cell_name": block_id, "ports": []}}, anchor


def compose_request(klt: list[str], table: dict, boxes: dict, work: Path) -> dict:
    pl = table["placement"]
    w, h = pl["core_outline_um"]
    sites = table["demo_pads"]["dedicated"]
    outline_shapes = [
        {"layer": [0, 0], "name": "CORE", "rect_um": [0, 0, w, h]},
    ] + [{"layer": [0, 0], "name": f"SITE_{s['pad']}", "rect_um": s["site_rect_um"]} for s in sites]
    pad_shapes, pad_labels = [], []
    half, open_half = PAD_SIDE_UM / 2, PAD_OPEN_UM / 2
    for s in sites:
        cx, cy = s["pad_centre_um"]
        pad_shapes += [
            {"layer": [81, 0], "name": "Metal5", "rect_um": [cx - half, cy - half, cx + half, cy + half]},
            {"layer": [37, 0], "name": "Pad", "rect_um": [cx - open_half, cy - open_half, cx + open_half, cy + open_half]},
        ]
        pad_labels.append({"layer": [81, 10], "text": s["pad"], "at_um": [cx, cy]})
    blocks, order, targets = [], [], {}

    def add(block_id, block, target):
        blocks.append({"id": block_id, **block})
        order.append(block_id)
        targets[block_id] = {"x": float(target[0]), "y": float(target[1])}

    for block_id, shapes, labels in (("reservations", outline_shapes, []), ("pads", pad_shapes, pad_labels)):
        block, anchor = draw_block(klt, work, block_id, shapes, labels)
        add(block_id, block, anchor)
    for block_id, target_key in PLACED_TARGETS:
        add(block_id, {"cell": {"gds_path": str(ROOT / PLACED_GDS[block_id]),
                                "cell_name": boxes[block_id]["cell_name"], "ports": []}},
            pl[target_key])
    x0, y0, x1, y1 = top_bbox_um(pl["core_outline_um"], sites)
    return {
        "schema": "klt.gen_compose.request/1",
        "pdk": {"variant": "gf180mcuD"},
        "blocks": blocks,
        "placement": {"strategy": "explicit", "order": order, "target_bbox_um": targets},
        "connectivity": [],
        "options": {"cell_name": TOP, "output": str(work / "demo_top.gds"),
                    "boundary": {"bbox_um": {"x0": x0, "y0": y0, "x1": x1, "y1": y1}}},
    }


# Independent of gen-compose: read the written stream back with KLayout and
# check the floorplan the pad table claims (the repo has no klayout Python
# module, so this runs `klayout -b`, as scripts/check_layout_geometry_claims.py does).
VERIFY_SCRIPT = """
import json
import pya
ly = pya.Layout()
ly.read(GDS_PATH)
req = REQUEST
dbu = ly.dbu
top = ly.top_cell()
assert top.name == req["top_cell"], top.name
core = pya.Box(0, 0, round(req["core"][0] / dbu), round(req["core"][1] / dbu))
boxes, names = [], []
for inst in top.each_inst():
    name = inst.cell.name
    if "__" in name and name.split("__")[1] in ("reservations", "pads"):
        continue
    b = inst.bbox()
    assert b.inside(core), ("outside the core", name, str(b))
    for other, ob in zip(names, boxes):
        assert not b.overlaps(ob), ("overlap", name, other)
    boxes.append(b)
    names.append(name)
assert sorted(names) == sorted(req["expected"]), sorted(names)
def um(b):
    return [round(b.left * dbu, 3), round(b.bottom * dbu, 3), round(b.right * dbu, 3), round(b.top * dbu, 3)]
for name, expected in zip(names, boxes):
    assert um(expected) == req["bbox"][name.split("__")[0]], (name, um(expected))
tb = top.dbbox()
assert [tb.left, tb.bottom, tb.right, tb.top] == req["top_bbox"], [tb.left, tb.bottom, tb.right, tb.top]
print(json.dumps({"instances": len(names), "top_bbox_um": req["top_bbox"]}))
"""


def verify_composed(gds: Path, table: dict, boxes: dict) -> dict:
    pl = table["placement"]
    masters = table["measured_gds_bbox_wh_um"]
    w, h = pl["core_outline_um"]
    expected, bboxes = [], {}
    for block_id, target_key in PLACED_TARGETS:
        x, y = pl[target_key]
        expected.append(f"{block_id}__{boxes[block_id]['cell_name']}")  # gen-compose names a block <id>__<cell>
        bboxes[block_id] = [x, y, round(x + masters[block_id][0], 3), round(y + masters[block_id][1], 3)]
    req = {
        "top_cell": TOP, "core": [w, h], "expected": expected, "bbox": bboxes,
        "top_bbox": top_bbox_um(pl["core_outline_um"], table["demo_pads"]["dedicated"]),
    }
    # klayout -b takes no script arguments: the paths ride inside the script
    script = gds.parent / "verify.py"
    script.write_text(f"GDS_PATH = {str(gds)!r}\nREQUEST = {json.dumps(req)}\n" + VERIFY_SCRIPT)
    return json.loads(run_checked(["klayout", "-b", "-r", str(script)], "klayout -b verify"))


def generate(klt: list[str], work: Path) -> tuple[Path, str]:
    boxes = {label: measure(klt, rel) for label, rel in {**PLACED_GDS, **MODEL_GDS}.items()}
    masters = {label: wh(box) for label, box in boxes.items()}
    table = build_pad_table(masters, klt_version(klt))
    req = compose_request(klt, table, boxes, work)
    req_path = work / "compose_request.json"
    req_path.write_text(json.dumps(req, indent=2) + "\n")
    resp = run_checked(klt + ["gen-compose", str(req_path), "--format", "json"], "klt gen-compose")
    parsed = json.loads(resp)
    if parsed.get("unrouted_nets") or parsed.get("status") not in (None, "ok", "unrouted"):
        sys.exit(f"unexpected compose status: {resp[:400]}")
    gds = Path(parsed["gds_path"])
    table["verification"] = verify_composed(gds, table, boxes)
    return gds, emit(table)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="byte-compare against the committed files; write nothing")
    parser.add_argument("--klt", default="klt", help="klt launcher (default: klt on PATH)")
    args = parser.parse_args(argv)
    klt = args.klt.split()
    version = klt_version(klt)
    if version != KLT_RELEASE:
        sys.exit(f"recorded stream is klt {KLT_RELEASE}; PATH reports {version}. "
                 "Run under: uv run --no-project --script layout/demo_top/generate_demo_top.py --check")
    with tempfile.TemporaryDirectory() as tmp:
        gds, table = generate(klt, Path(tmp))
        fresh = {"demo_top.gds": gds.read_bytes(), "pad_table.json": table.encode()}
    if args.check:
        for name, content in fresh.items():
            if (HERE / name).read_bytes() != content:
                print(f"demo_top: {name} differs from the committed copy", file=sys.stderr)
                return 1
        print(f"demo_top: demo_top.gds and pad_table.json match (klt {version})")
        return 0
    (HERE / "demo_top.gds").write_bytes(fresh["demo_top.gds"])
    (HERE / "pad_table.json").write_bytes(fresh["pad_table.json"])
    print(f"demo_top: wrote demo_top.gds and pad_table.json (klt {version})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
