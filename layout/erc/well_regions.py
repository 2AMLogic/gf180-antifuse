# /// script
# dependencies = ["klayout==0.30.14"]
# ///
"""Print the merged regions each tie of a klt erc spec has to be checked in.

usage: well_regions.py GDS SPEC TOP

Reads the drawn geometry only, not a klt report. A tie with a well_layer has
one region per merged polygon of that layer; a tie with well_complement_of has
one per merged polygon of the top-cell bounds minus those layers. The output is
{tie name: [bounding box in database units, ...]}, in the form of the bbox of a
klt erc finding.
"""
import json
import sys

import klayout.db as db


def main(gds, spec_path, top_name):
    layout = db.Layout()
    layout.read(gds)
    top = layout.cell(top_name)

    def drawn(name):
        layer, datatype = map(int, name.split("/"))
        return db.Region(top.begin_shapes_rec(layout.layer(layer, datatype)))

    regions = {}
    with open(spec_path) as spec:
        ties = json.load(spec)["ties"]
    for tie in ties:
        if tie["well_layer"]:
            region = drawn(tie["well_layer"])
        else:
            region = db.Region(top.bbox())
            for name in tie["well_complement_of"]:
                region -= drawn(name)
        boxes = [polygon.bbox() for polygon in region.merged().each()]
        regions[tie["name"]] = [{"left": box.left, "bottom": box.bottom, "right": box.right, "top": box.top}
                                for box in boxes]
    json.dump(regions, sys.stdout)


if __name__ == "__main__":
    main(*sys.argv[1:])
