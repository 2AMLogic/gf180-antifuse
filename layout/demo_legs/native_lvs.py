# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Run the pinned GF180D native deck on the demo legs and read the cross-reference database."""
import argparse
import json
import os
from pathlib import Path
import sys

import klayout.db as db

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate import INTERFACE  # noqa: E402

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from native_deck import (RES_SHEET_OHM_PER_SQUARE, cdl_line, deck_dir, digest, read_xref,  # noqa: E402
                         run_native_lvs, write_summary)
from gds_helpers import write_gds  # noqa: E402

TOP = "demo_legs"
LEGS = ("program_leg", "read_leg")
CASES = (TOP, *LEGS, "ballast_open", "enable_swap")


def source(base, name):
    return base / name / (name + ".gds") if name in LEGS else base / (name + ".gds")


def reference(base, name):
    return base / name / "reference.spice" if name in LEGS else base / "reference.spice"


def native_reference(base, top):
    """The leg's own reference, or both legs flattened under the demo interface."""
    if top in LEGS:
        return "\n".join(cdl_line(line) for line in reference(base, top).read_text().splitlines()) + "\n"
    lines = [".subckt " + TOP + " " + " ".join(INTERFACE)]
    renamed = {"BL": "BLG_I"}
    for leg, tag in zip(LEGS, ("PG_", "RD_"), strict=True):
        # Only the interface nets are shared between the legs; every other
        # net of a leg stays local to it, whatever its name in the other leg.
        for line in reference(base, leg).read_text().splitlines()[1:-1]:
            fields = cdl_line(line).split()
            fields[0] += "_" + tag.rstrip("_")
            nodes = 4 if fields[0].startswith("R") else 5
            fields[1:nodes] = [renamed.get(net, net) if net in renamed or net in INTERFACE else tag + net
                               for net in fields[1:nodes]]
            lines.append(" ".join(fields))
    return "\n".join(lines + [".ends"]) + "\n"


def physical_fault(base, kind, dest):
    layout = db.Layout()
    layout.read(str(source(base, TOP)))
    top = layout.top_cell()
    if kind == "ballast_open":
        # Physically remove every contact under the west ballast end pad.
        leaf = next(c for c in layout.each_cell() if c.name.startswith("ppolyf_u_2k_6p0"))
        pads = db.Region(leaf.begin_shapes_rec(layout.layer(34, 0)))
        end = sorted(pads.each(), key=lambda p: p.bbox().left)[0].bbox()
        cuts = db.Region(leaf.begin_shapes_rec(layout.layer(33, 0)))
        broken = cuts.inside(db.Region(end))
        if broken.is_empty():
            raise ValueError("No contacts under the ballast end pad")
        leaf.shapes(layout.layer(33, 0)).clear()
        leaf.shapes(layout.layer(33, 0)).insert(cuts - broken)
    elif kind == "enable_swap":
        texts = top.shapes(layout.layer(42, 10))
        swapped = 0
        for shape in texts.each():
            name = shape.text.string
            if name in ("PROG_EN", "READ_EN"):
                text = shape.text
                text.string = "READ_EN" if name == "PROG_EN" else "PROG_EN"
                shape.text = text
                swapped += 1
        if swapped != 2:
            raise ValueError(f"Expected to swap two enable labels, swapped {swapped}")
    else:
        raise ValueError(f"Unrecognized physical control {kind}")
    write_gds(layout, dest)


def run(case, out, native, klayout, base):
    top = TOP if case in (TOP, "ballast_open", "enable_swap") else case
    work = out / case
    work.mkdir(exist_ok=True, parents=True)
    layout = source(base, top)
    if case in ("ballast_open", "enable_swap"):
        layout = work / "fault.gds"
        physical_fault(base, case, layout)
    cdl = work / "reference.cdl"
    cdl.write_text(native_reference(base, top))
    run_native_lvs(klayout, native, work, top, layout, cdl)
    result = read_xref(work / (top + ".lvsdb"))
    expected = case in (TOP, *LEGS)
    if result["strict_match"] != expected:
        raise ValueError(f"{case} expected strict match {expected}, found {result}")
    result.update(source_gds_sha256=digest(source(base, top)), tested_gds_sha256=digest(layout),
                  source_reference_sha256=digest(reference(base, top)), tested_cdl_sha256=digest(cdl),
                  deck_sha256=digest(native / "gf180mcu.lvs"), poly_res="2k")
    (work / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(case, json.dumps(result), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--directory", type=Path, default=HERE, help="Directory holding the generated streams")
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--summary", type=Path, default=HERE / "native_results.json",
                        help="Write every case's result under one record")
    args = parser.parse_args()
    native = deck_dir(os.environ["PDK_ROOT"])
    klayout = os.environ.get("KLAYOUT_BINARY") or "klayout"
    results = {}
    for case in args.case or CASES:
        results[case] = run(case, args.output.resolve(), native, klayout, args.directory.resolve())
    write_summary(args.summary, results, native, klayout, db.__version__)


if __name__ == "__main__":
    main()
