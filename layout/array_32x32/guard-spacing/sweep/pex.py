# /// script
# requires-python = ">=3.10"
# ///
"""Extract the routed ls_hv10 parasitics at each swept guard spacing.

One ``klt pex --extract-only`` record per spacing, written under the output
directory, plus ``rc.csv`` with one row per spacing and net. The deck's
parasitic law is geometric and has no PVT variant: the same R and C apply at
every corner.
"""

import argparse
from collections import defaultdict
import csv
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SHIFTER = ROOT / "layout/array_addressing"
POINTS = (0.0, 2.5, 5.0, 10.0, 15.0)
KLT = ["uvx", "--from", "klayout-tools==0.9.2", "klt"]
LEG = re.compile(r"^R(\S+)_t\d+ (\S+) (\S+) ([0-9.eE+-]+)$")
GROUND = re.compile(r"^C(\S+) (\S+) vsubs ([0-9.eE+-]+)$")
COUPLING = re.compile(r"^Ccc_(\S+) (\S+) (\S+) ([0-9.eE+-]+)$")


def parasitics(path):
    legs, ground, coupling = defaultdict(list), {}, defaultdict(float)
    for line in path.read_text().splitlines():
        line = line.strip()
        if match := LEG.match(line):
            legs[match.group(3)].append(float(match.group(4)))
        elif match := GROUND.match(line):
            ground[match.group(2)] = float(match.group(3))
        elif match := COUPLING.match(line):
            coupling[match.group(2)] += float(match.group(4))
            coupling[match.group(3)] += float(match.group(4))
    return legs, ground, coupling


def extract(spacing, work, output, args):
    cells = work / f"cells-{spacing:g}um"
    subprocess.run(["uv", "run", "--script", str(SHIFTER / "generate.py"), "--spaced-hv10-output", str(cells),
                    "--guard-spacing-um", repr(spacing)], check=True, capture_output=True, text=True)
    gds = cells / "ls_hv10/ls_hv10.gds"
    reference = cells / "ls_hv10/reference.spice"
    destination = output / f"{spacing:g}um"
    destination.mkdir(parents=True, exist_ok=True)
    netlist = destination / "extracted.spice"
    command = [*args.klt, "pex", str(gds), "--top", "ls_hv10", "--deck", "gf180mcu", "--pdk", "gf180mcuD",
               "--pdk-root", args.pdk_root, "--extract-only", "--reference-netlist", str(reference),
               "-o", str(netlist), "--outdir", str(work / f"klt-{spacing:g}um"), "--format", "json"]
    checked = subprocess.run(command, capture_output=True, text=True)
    if checked.returncode != 4:
        raise RuntimeError(f"klt pex exited {checked.returncode} at {spacing} µm:\n{checked.stderr[-3000:]}")
    report = json.loads(checked.stdout)
    with gzip.open(destination / "pex_report.json.gz", "wt") as stream:
        json.dump(report, stream)
    legs, ground, coupling = parasitics(netlist)
    rows = []
    for net in sorted(legs):
        rows.append({"spacing_um": f"{spacing:g}", "net": net, "legs": len(legs[net]),
                     "sum_r_ohm": f"{sum(legs[net]):.3f}", "max_leg_r_ohm": f"{max(legs[net]):.3f}",
                     "min_leg_r_ohm": f"{min(legs[net]):.3f}", "c_ground_ff": f"{ground.get(net, 0) * 1e15:.4f}",
                     "c_coupling_ff": f"{coupling.get(net, 0) * 1e15:.4f}"})
    record = {
        "guard_spacing_um": f"{spacing:g}",
        "layout_sha256": sha256(gds.read_bytes()).hexdigest(),
        "reference_sha256": sha256(reference.read_bytes()).hexdigest(),
        "netlist_sha256": sha256(netlist.read_bytes()).hexdigest(),
        "report": "pex_report.json.gz",
        "netlist": "extracted.spice",
        "extractor": {"klt_version": report["provenance"]["klt_version"], "deck": report["provenance"]["deck"],
                      "pdk": report["provenance"]["pdk"], "klayout_wheel_version": report["provenance"]["klayout_version"]},
        "status": report["status"],
        "device_count": report["extraction"]["device_count"],
        "net_count": report["extraction"]["net_count"],
        "parasitic_integrity": {key: report["extraction"]["parasitic_integrity"][key]
                                for key in ("nets_checked", "nets_with_findings", "open_nets", "orphan_nodes")},
        "body_bias": report["body_bias"],
        "model_mismatch_kind": report["model_mismatch"]["kind"],
        "rows": rows,
    }
    (destination / "evidence.json").write_text(json.dumps(record, indent=2) + "\n")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--spacing", type=float, action="append", metavar="UM",
                        help="Extract only this spacing (repeatable); default: all five points")
    parser.add_argument("--output", type=Path, default=ROOT / "measurements/guard-spacing-sweep/pex")
    parser.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"))
    parser.add_argument("--klt", nargs="+", default=KLT, help="klt launcher")
    args = parser.parse_args()
    if not args.pdk_root:
        parser.error("set PDK_ROOT or pass --pdk-root")
    spacings = args.spacing or list(POINTS)
    for spacing in spacings:
        if spacing not in POINTS:
            parser.error(f"{spacing} µm is not one of {POINTS}")
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    rows = []
    with tempfile.TemporaryDirectory(prefix="guard-spacing-pex-") as temp:
        work = Path(temp)
        for spacing in spacings:
            rows += extract(spacing, work, args.output, args)
            print(f"{spacing:g} µm: extracted", flush=True)
    with open(args.output / "rc.csv", "w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
