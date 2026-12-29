# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Run the pinned GF180D native deck on the breakdown-detect front end and read the cross-reference database.

The strict native comparison layout/test_path/native_lvs.py gives the test
path, for layout/bd_detect: the block intact (strict match), one `cmp` riser
removed (check.py's `riser_cut` control), and the PROG_EN / BD_DET pin texts
exchanged. The deck, its switches and the summary record are native_deck.py's.

The deck does not tell the 10 V device's drain from its source: the database
lists XMINP and XMINN reversed and still marks them Match. Terminal order is
checked from the stream by check.py, not here.

    KLAYOUT_BINARY=klayout uv run --no-project --script layout/bd_detect/native_lvs.py --output DIR
"""
import argparse
import json
import os
import sys
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from check import TOP, fault_copy  # noqa: E402
from gds_helpers import swap_texts, write_gds  # noqa: E402
from native_deck import (cdl_line, deck_dir, digest, read_xref,  # noqa: E402
                         run_native_lvs, write_summary)

CASES = (TOP, "riser_cut", "pin_swap")
SWAPPED = ("PROG_EN", "BD_DET")


def native_card(line):
    """One reference line as native CDL; the deck calls the Metal4/Metal5 MIM cap_mim_2f0fF."""
    fields = line.split()
    if fields and "cap_mim_2f0_m2m3_noshield" in fields:
        size = dict(field.split("=") for field in fields if "=" in field)
        return f"C{fields[0][1:]} {fields[1]} {fields[2]} cap_mim_2f0fF w={size['c_width']} l={size['c_length']}"
    return cdl_line(line)


def native_reference():
    """The block's reference as native CDL."""
    return "\n".join(native_card(line) for line in (HERE / "reference.spice").read_text().splitlines()) + "\n"


def pin_swap(dest):
    """Exchange the two pin texts of SWAPPED on the block's pin layer."""
    layout = db.Layout()
    layout.read(str(HERE / f"{TOP}.gds"))
    swap_texts(layout.cell(TOP), layout.layer(36, 10), *SWAPPED, reinsert=True)
    write_gds(layout, dest)


def run(case, out, native, klayout):
    work = out / case
    work.mkdir(exist_ok=True, parents=True)
    layout = HERE / f"{TOP}.gds"
    if case == "riser_cut":
        layout = work / "fault.gds"
        fault_copy("riser_cut", layout)
    elif case == "pin_swap":
        layout = work / "fault.gds"
        pin_swap(layout)
    cdl = work / "reference.cdl"
    cdl.write_text(native_reference())
    run_native_lvs(klayout, native, work, TOP, layout, cdl)
    result = read_xref(work / f"{TOP}.lvsdb")
    expected = case == TOP
    if result["strict_match"] != expected:
        raise ValueError(f"{case} expected strict match {expected}, found {result}")
    result.update(source_gds_sha256=digest(HERE / f"{TOP}.gds"), tested_gds_sha256=digest(layout),
                  source_reference_sha256=digest(HERE / "reference.spice"), tested_cdl_sha256=digest(cdl),
                  deck_sha256=digest(native / "gf180mcu.lvs"), poly_res="2k")
    (work / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(case, json.dumps(result), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--case", choices=CASES, action="append")
    parser.add_argument("--summary", type=Path, default=HERE / "native_results.json",
                        help="Write every case's result under one record")
    args = parser.parse_args()
    native = deck_dir(os.environ["PDK_ROOT"])
    klayout = os.environ.get("KLAYOUT_BINARY") or "klayout"
    results = {}
    for case in args.case or CASES:
        results[case] = run(case, args.output.resolve(), native, klayout)
    write_summary(args.summary, results, native, klayout, db.__version__)


if __name__ == "__main__":
    main()
