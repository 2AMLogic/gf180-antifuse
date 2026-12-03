# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Report physical pin islands at the drawn labels, including the return metal."""

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from klayout import db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from gds_helpers import METALS, metal_stack_graph


def probe(path):
    layout = db.Layout()
    layout.read(str(path))
    top = layout.cell("demo_top")
    _, _, island = metal_stack_graph(layout, top)
    endpoints = {}
    for inst in top.each_inst():
        owner, _, _ = inst.cell.name.partition("__")
        for number in METALS:
            for text in db.Texts(inst.cell.shapes(layout.layer(number, 10))).each():
                point = inst.trans * db.Point(text.x, text.y)
                pin = f"{owner}.{text.string}"
                if pin in endpoints:
                    raise ValueError(f"Duplicate pin {pin}")
                endpoints[pin] = {
                    "layer": f"{number}/0",
                    "xy_um": [round(v * layout.dbu, 4) for v in (point.x, point.y)],
                    "island": island(number, point),
                }
    digital = next(
        i for i in top.each_inst() if i.cell.name == "digital_n3__antifuse_digital_top"
    )
    rail_islands = {"VDD": Counter(), "VSS": Counter()}
    library = "gf180mcu_fd_sc_mcu7t5v0__"
    stdcells = [i for i in digital.cell.each_inst() if i.cell.name.startswith(library)]
    for inst in stdcells:
        transform = digital.trans * inst.trans
        for label in db.Texts(inst.cell.shapes(layout.layer(34, 10))).each():
            if label.string in rail_islands:
                point = transform * db.Point(label.x, label.y)
                rail_islands[label.string][island(34, point)] += 1
    return {
        "substrate_guard_metal1_island": island(34, db.Point(round(105 / layout.dbu), round(88.5 / layout.dbu))),
        "digital_library_instances": len(stdcells),
        "digital_library_rail_islands": rail_islands,
        "top": top.name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "dbu_um": layout.dbu,
        "pins": dict(sorted(endpoints.items())),
    }


if __name__ == "__main__":
    print(json.dumps(probe(HERE / "demo_top.gds"), indent=2))
