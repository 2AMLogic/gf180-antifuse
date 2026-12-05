# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Run the pinned GF180D native deck on the bit-line test path and read the cross-reference database.

The strict native comparison layout/demo_legs/native_lvs.py gives the legs,
for layout/test_path: the block intact (strict match), the force switch's gate
lane cut (check.py's `lane_cut` control), and the TS_EN / SN_EN pin texts
exchanged. The deck is invoked with its own switches because the PDK's
run_lvs.py pins poly_res to 1k for every variant and the calibration rungs
are the 2k body in the 6.0 V area.

    KLAYOUT_BINARY=klayout uv run --no-project --script layout/test_path/native_lvs.py --output DIR
"""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import klayout.db as db

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
from check import TOP, fault_copy  # noqa: E402
from gds_helpers import write_gds  # noqa: E402
from native_deck import digest, read_xref  # noqa: E402

CASES = (TOP, "lane_cut", "pin_swap")
VARIANT_D = dict(metal_top="11K", mim_option="B", metal_level="5LM", mim_cap="2")
SWITCHES = dict(thr="2", run_mode="flat", lvs_sub="gf180mcu_gnd", verbose="false",
                spice_net_names="true", spice_comments="false", scale="false",
                schematic_simplify="false", net_only="false", top_lvl_pins="true",
                combine="true", purge="true", purge_nets="true")
RES_SHEET_OHM_PER_SQUARE = 2000.0   # ppolyf_u_2k body in the 6.0 V area
SWAPPED = ("TS_EN", "SN_EN")


def cdl_line(line):
    """Translate one repository GF180 subcircuit primitive to native CDL (the legs' translation)."""
    fields = line.split()
    if not fields or not fields[0].startswith("X"):
        return line
    name, body = fields[0][1:], " ".join(fields[1:])
    if " ppolyf_u" in line:
        size = {key: float(value.rstrip("u")) for key, value in
                (field.split("=") for field in fields if field.startswith(("r_width=", "r_length=")))}
        # The deck computes the layout resistance from its sheet rho; the
        # schematic card carries no value, so state the same law explicitly.
        ohms = RES_SHEET_OHM_PER_SQUARE * size["r_length"] / size["r_width"]
        area = size["r_length"] * size["r_width"]
        edge = 2 * (size["r_length"] + size["r_width"])
        body = (body.replace("r_width=", "W=").replace("r_length=", "L=")
                .replace(" m=1", f" R={ohms:g} A={area:g} P={edge:g}"))
        return "R" + name + " " + body
    # The native deck combines physical fingers; W is the total drawn width.
    if fields[-1] != "m=1" or not fields[-2].startswith("nf="):
        raise ValueError(f"Unrecognized transistor multiplicity: {line}")
    return "M" + name + " " + " ".join(fields[1:-2])


def native_reference():
    """The block's reference as native CDL."""
    return "\n".join(cdl_line(line) for line in (HERE / "reference.spice").read_text().splitlines()) + "\n"


def pin_swap(dest):
    """Exchange the two pin texts of SWAPPED on the block's pin layer."""
    layout = db.Layout()
    layout.read(str(HERE / f"{TOP}.gds"))
    top = layout.cell(TOP)
    layer = layout.layer(46, 10)
    shapes = {s.text.string: s for s in top.shapes(layer).each()}
    (ax, ay), (bx, by) = [(shapes[n].text.x, shapes[n].text.y) for n in SWAPPED]
    for name in SWAPPED:
        top.shapes(layer).erase(shapes[name])
    top.shapes(layer).insert(db.Text(SWAPPED[0], bx, by))
    top.shapes(layer).insert(db.Text(SWAPPED[1], ax, ay))
    write_gds(layout, dest)


def run(case, out, native, klayout):
    work = out / case
    work.mkdir(exist_ok=True, parents=True)
    layout = HERE / f"{TOP}.gds"
    if case == "lane_cut":
        layout = work / "fault.gds"
        fault_copy("lane_cut", layout)
    elif case == "pin_swap":
        layout = work / "fault.gds"
        pin_swap(layout)
    cdl = work / "reference.cdl"
    cdl.write_text(native_reference())
    switches = dict(SWITCHES, **VARIANT_D, poly_res="2k", topcell=TOP,
                    input=str(layout), schematic=str(cdl),
                    report=str(work / f"{TOP}.lvsdb"), target_netlist=str(work / f"{TOP}.cir"))
    argv = [klayout, "-b", "-r", str(native / "gf180mcu.lvs")]
    for key, value in switches.items():
        argv += ["-rd", f"{key}={value}"]
    with (work / "run.log").open("w") as log:
        subprocess.run(argv, cwd=work, stdout=log, stderr=subprocess.STDOUT, check=True)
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
    native = Path(os.environ["PDK_ROOT"]).resolve() / "gf180mcuD/libs.tech/klayout/tech/lvs"
    klayout = os.environ.get("KLAYOUT_BINARY") or "klayout"
    results = {}
    for case in args.case or CASES:
        results[case] = run(case, args.output.resolve(), native, klayout)
    pin = next(line.split()[1] for line in (native.parents[3] / "SOURCES").read_text().splitlines()
               if line.startswith("open_pdks"))
    version = subprocess.run([klayout, "-v"], capture_output=True, text=True).stdout.strip()
    args.summary.write_text(json.dumps({"open_pdks": pin, "klayout_cli": version.split()[-1],
                                        "klayout_python": db.__version__, "variant": "D", "poly_res": "2k",
                                        "cases": results}, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
