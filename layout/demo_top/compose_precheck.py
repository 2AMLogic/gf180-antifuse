# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Place demo_top in the S18 quarter-slot frame; omit the template example core."""

import argparse
import hashlib
from pathlib import Path

from klayout import db

FRAME_SHA = "02e8be71bef73b4cd4beb5eeccb375a32bda9332e04c23e1f8fd0fb66c218c4a"
DEMO_SHA = "d4be5f8bf9b4a6408213c052956e27d336c09befb71913d51c9e16c25f99efbe"


def read_pinned(path, digest):
    if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError(f"Unexpected layout revision: {path}")
    layout = db.Layout()
    layout.read(str(path))
    return layout


def compose(frame_path, output, frame_only):
    template = read_pinned(frame_path, FRAME_SHA)
    chip = template.top_cell()
    # The released example has flattened counter/SRAM routes in chip_top.
    # Take its actual frame instances at their original transforms and die outline.
    frame_insts = [
        i.cell_inst
        for i in chip.each_inst()
        if i.cell.name.startswith(("gf180mcu_fd_io__", "gf180mcu_ws_ip__"))
        or i.cell.name == "sealring"
    ]
    chip.clear_insts()
    for inst in frame_insts:
        chip.insert(inst)
    for layer in template.layer_indexes():
        if template.get_info(layer) != db.LayerInfo(0, 0):
            chip.shapes(layer).clear()

    layout = db.Layout()
    layout.dbu = template.dbu
    top = layout.create_cell("demo_quarter")
    top.copy_tree(chip)
    if not frame_only:
        demo = read_pinned(Path(__file__).with_name("demo_top.gds"), DEMO_SHA)
        block = layout.create_cell("demo_top")
        block.copy_tree(demo.top_cell())
        top.insert(db.DCellInstArray(block.cell_index(), db.DTrans(756.0, 1185.0)))
    if top.dbbox() != db.DBox(0, 0, 1936, 2531):
        raise ValueError(f"Unexpected die extent: {top.dbbox()}")
    if output.suffix != ".oas":
        raise ValueError("Use an OASIS output (.oas)")
    layout.write(str(output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("template", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--frame-only", action="store_true", help="omit the demo for attribution"
    )
    args = parser.parse_args()
    compose(args.template, args.output, args.frame_only)
