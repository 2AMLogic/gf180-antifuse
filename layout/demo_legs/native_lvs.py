# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Run the pinned GF180D native deck on the demo legs and read the cross-reference database."""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import klayout.db as db

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate import INTERFACE  # noqa: E402

HERE = Path(__file__).resolve().parent
TOP = "demo_legs"
LEGS = ("program_leg", "read_leg")
CASES = (TOP, *LEGS, "ballast_open", "enable_swap")
# run_lvs.py pins poly_res to 1k for every variant; the ballast is the 2k
# body in the 6.0 V area, so the deck is invoked with its own switches.
VARIANT_D = dict(metal_top="11K", mim_option="B", metal_level="5LM", mim_cap="2")
SWITCHES = dict(thr="2", run_mode="flat", lvs_sub="gf180mcu_gnd", verbose="false",
                spice_net_names="true", spice_comments="false", scale="false",
                schematic_simplify="false", net_only="false", top_lvl_pins="true",
                combine="true", purge="true", purge_nets="true")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source(base, name):
    return base / name / (name + ".gds") if name in LEGS else base / (name + ".gds")


def reference(base, name):
    return base / name / "reference.spice" if name in LEGS else base / "reference.spice"


RES_SHEET_OHM_PER_SQUARE = 2000.0   # ppolyf_u_2k body in the 6.0 V area


def cdl_line(line):
    """Translate one repository GF180 subcircuit primitive to native CDL."""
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
    options = db.SaveLayoutOptions()
    options.gds2_write_timestamps = False
    layout.write(str(dest), options)


def read_xref(path):
    database = db.LayoutVsSchematic()
    database.read(str(path))
    xref = database.xref()
    pairs = list(xref.each_circuit_pair())
    if len(pairs) != 1:
        raise ValueError("Expected exactly one flattened circuit pair")
    circuit = pairs[0]
    counts = {}
    devices = Counter()
    for category in ("device", "net", "pin"):
        statuses = Counter()
        for pair in getattr(xref, "each_" + category + "_pair")(circuit):
            statuses[str(pair.status())] += 1
            if category == "device" and pair.first():
                devices[pair.first().device_class().name] += 1
        counts[category] = dict(sorted(statuses.items()))
    missing = []
    for pair in xref.each_pin_pair(circuit):
        left = pair.first().name() if pair.first() else None
        right = pair.second().name() if pair.second() else None
        if left != right:
            missing.append([left, right])
    return {"circuit": str(circuit.status()), "pin_name_differences": missing,
            "strict_match": str(circuit.status()) == "Match" and not missing, "pairs": counts,
            "layout_devices": dict(sorted(devices.items()))}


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
    switches = dict(SWITCHES, **VARIANT_D, poly_res="2k", topcell=top,
                    input=str(layout), schematic=str(cdl),
                    report=str(work / (top + ".lvsdb")), target_netlist=str(work / (top + ".cir")))
    argv = [klayout, "-b", "-r", str(native / "gf180mcu.lvs")]
    for key, value in switches.items():
        argv += ["-rd", f"{key}={value}"]
    with (work / "run.log").open("w") as log:
        subprocess.run(argv, cwd=work, stdout=log, stderr=subprocess.STDOUT, check=True)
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
    native = Path(os.environ["PDK_ROOT"]).resolve() / "gf180mcuD/libs.tech/klayout/tech/lvs"
    klayout = os.environ.get("KLAYOUT_BINARY") or "klayout"
    results = {}
    for case in args.case or CASES:
        results[case] = run(case, args.output.resolve(), native, klayout, args.directory.resolve())
    pin = next(line.split()[1] for line in (native.parents[3] / "SOURCES").read_text().splitlines()
               if line.startswith("open_pdks"))
    version = subprocess.run([klayout, "-v"], capture_output=True, text=True).stdout.strip()
    args.summary.write_text(json.dumps({"open_pdks": pin, "klayout_cli": version.split()[-1],
                                        "klayout_python": db.__version__, "variant": "D", "poly_res": "2k",
                                        "cases": results}, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
