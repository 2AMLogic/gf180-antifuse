"""Join LibreLane marker databases by stage, rule, cell and reported geometry."""

import argparse
import csv
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

# The public zero-area step also calls its output "density.klayout.lyrdb".
REPORTS = {
    "density": "07-klayout-density/reports/density.klayout.lyrdb",
    "zero_area": "09-klayout-zeroareapolygons/reports/density.klayout.lyrdb",
    "antenna": "11-klayout-antenna/reports/antenna.klayout.lyrdb",
    "magic_drc": "13-magic-drc/reports/drc.magic.lyrdb",
    "klayout_drc": "15-klayout-drc/reports/drc.klayout.lyrdb",
}


def read_markers(path):
    items = ET.parse(path).findall("items/item")
    return Counter(
        (
            item.findtext("category").strip("'"),
            item.findtext("cell"),
            tuple(value.text for value in item.findall("values/value")),
        )
        for item in items
    )


def compare(demo_run, frame_run):
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(["stage", "rule", "cell", "with_demo", "frame_only", "values_um"])
    for stage, report in REPORTS.items():
        demo = read_markers(demo_run / report)
        frame = read_markers(frame_run / report)
        for rule, cell, values in sorted(demo.keys() | frame.keys()):
            key = (rule, cell, values)
            writer.writerow(
                [stage, rule, cell, demo[key], frame[key], json.dumps(values)]
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("demo_run", type=Path)
    parser.add_argument("frame_run", type=Path)
    args = parser.parse_args()
    compare(args.demo_run, args.frame_run)
