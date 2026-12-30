# /// script
# dependencies = ["klayout==0.30.13", "docopt==0.6.2"]
# ///
"""Compare the compact-macro array with the committed schematic netlists on the native GF180D LVS deck.

    layout/compact_macro_array/native_lvs.py --output DIR [--run-mode hierarchical|flat] [--layout GDS]

The reference is the committed `klt netlist` export of design/compact_macro/
(design/netlists/compact_{cell,word,array}.spice), translated card by card to
the native CDL the way layout/array_32x32/native_lvs.py translates its own:
the PDK's subcircuit-form MOS cards become flat `M` cards (the native deck
combines the PCell's two physical fingers into one 8 um device, so `nf` and
`m` are dropped and the total drawn width is what is compared) and the
MOS-capacitor cards become `C` cards with `w`/`l`. Subcircuit calls pass
through unchanged, so the hierarchy compared is the schematic's own.

The deck is the installed `open_pdks` `gf180mcu.lvs`, with top-level pin
names checked (`--top_lvl_pins`), devices combined and unconnected nets
purged, as array_32x32 runs it. `--run-mode` is the deck's own: `deep`
(default) keeps the hierarchy, so each circuit pair is read on its own;
`flat` flattens both sides first. DIR receives the CDL, the
cross-reference database, the run log and `result.json`: the verdict of every
circuit pair, the device classes the layout extracted, the pin pairs whose
names differ, and the digests of the deck, the layout and the reference.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
NETLISTS = REPO_ROOT / "design" / "netlists"
TOP = "compact_array"
NETLIST_FILES = ("compact_cell", "compact_word", "compact_array")


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def cdl(text: str) -> str:
    """Translate the committed subcircuit-form netlist to native CDL."""
    out = []
    for line in text.splitlines():
        f = line.split()
        if f and f[0].startswith("XM") and f[-1] == "m=1":
            keep = [t for t in f[1:-1] if t.startswith(("L=", "W="))]
            out.append("M" + f[0][2:] + " " + " ".join(f[1:6] + keep))
        elif f and f[0].startswith("XC") and "cap_" in line:
            body = line[len(f[0]):].replace("c_width=", "w=").replace("c_length=", "l=")
            out.append("C" + f[0][2:] + body)
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def netlist_sources() -> dict:
    """The bytes of each committed netlist, read once."""
    return {name: (NETLISTS / f"{name}.spice").read_bytes() for name in NETLIST_FILES}


def reference(sources=None) -> str:
    sources = sources or netlist_sources()
    return "".join(cdl(sources[name].decode()) for name in NETLIST_FILES)


def read_xref(path):
    """The verdict of every flattened-or-hierarchical circuit pair in a cross-reference database."""
    import klayout.db as db

    def circuit_name(circuit):
        """A circuit pair's side names its circuit; some KLayout builds return the name, others the Circuit."""
        circuit = circuit() if callable(circuit) else circuit
        name = circuit if isinstance(circuit, str) else getattr(circuit, "name", None)
        return name() if callable(name) else name

    database = db.LayoutVsSchematic()
    database.read(str(path))
    xref = database.xref()
    circuits = []
    for circuit in xref.each_circuit_pair():
        counts, devices = {}, Counter()
        for category in ("device", "net", "pin"):
            statuses = Counter()
            for pair in getattr(xref, "each_" + category + "_pair")(circuit):
                statuses[str(pair.status())] += 1
                if category == "device" and pair.first():
                    devices[pair.first().device_class().name] += 1
            counts[category] = dict(sorted(statuses.items()))
        pins = [[pair.first().name() if pair.first() else None, pair.second().name() if pair.second() else None]
                for pair in xref.each_pin_pair(circuit)]
        circuits.append({"layout": circuit_name(circuit.first()), "schematic": circuit_name(circuit.second()),
                         "status": str(circuit.status()), "pairs": counts,
                         "pin_name_differences": [p for p in pins if p[0] != p[1]],
                         "layout_devices": dict(sorted(devices.items()))})
    return circuits


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--layout", type=Path, default=HERE / f"{TOP}.gds")
    parser.add_argument("--run-mode", choices=("deep", "flat"), default="deep",
                        help="the deck's own run modes; deep keeps the hierarchy (default)")
    parser.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"))
    args = parser.parse_args(argv)
    if not args.pdk_root:
        parser.error("set PDK_ROOT or pass --pdk-root")
    native = Path(args.pdk_root).resolve() / "gf180mcuD/libs.tech/klayout/tech/lvs"
    work = args.output.resolve()
    if work.exists() and any(work.iterdir()):
        # A database or log left by an earlier or interrupted run must never be read as this one's.
        parser.error(f"{work} is not empty; each run needs a fresh directory and records are append-only")
    work.mkdir(parents=True, exist_ok=True)
    # Two callers can both find the directory empty; exclusive creation lets only one of them
    # write to it. The claim stays, so the directory is never reused.
    try:
        (work / ".claim").open("x").close()
    except FileExistsError:
        parser.error(f"{work} is claimed by another run; each run needs its own directory")
    # Everything recorded about an input comes from the bytes captured here, which are the
    # bytes the deck reads: either source may be regenerated while the deck runs.
    sources = netlist_sources()
    cdl_bytes = reference(sources).encode()
    cdl_path = work / "reference.cdl"
    cdl_path.write_bytes(cdl_bytes)
    with tempfile.TemporaryDirectory(prefix="compact-array-lvs-") as tmp:
        layout = Path(tmp) / args.layout.name   # the deck names its outputs after this file
        layout.write_bytes(args.layout.read_bytes())
        layout_sha256 = digest(layout)
        argv = [sys.executable, str(native / "run_lvs.py"), "--layout=" + str(layout),
                "--netlist=" + str(cdl_path), "--variant=D", "--topcell=" + TOP,
                "--run_dir=" + str(work), f"--run_mode={args.run_mode}", "--top_lvl_pins",
                "--combine", "--purge", "--purge_nets"]
        with (work / "run.log").open("w") as log:
            subprocess.run(argv, cwd=work, stdout=log, stderr=subprocess.STDOUT, check=True)
    # The deck names its database after the input file, up to the first dot (run_lvs.py).
    db_path = work / f"{layout.name.split('.')[0]}.lvsdb"
    if not db_path.is_file():
        raise SystemExit(f"the deck wrote no {db_path.name}; see {work / 'run.log'}")
    circuits = read_xref(db_path)
    top = [c for c in circuits if c["layout"] in (TOP, TOP + " ($top)") or c["schematic"] == TOP]
    matched = all(c["status"] == "Match" and not c["pin_name_differences"] for c in circuits)
    result = {
        "open_pdks": next(line.split()[1] for line in (native.parents[3] / "SOURCES").read_text().splitlines()
                          if line.startswith("open_pdks")),
        "deck": "gf180mcuD/libs.tech/klayout/tech/lvs/gf180mcu.lvs",
        "deck_sha256": digest(native / "gf180mcu.lvs"),
        "run_mode": args.run_mode,
        "switches": "variant=D, top_lvl_pins, combine, purge, purge_nets",
        "layout_sha256": layout_sha256, "reference_cdl_sha256": hashlib.sha256(cdl_bytes).hexdigest(),
        "netlists": {name: hashlib.sha256(data).hexdigest() for name, data in sources.items()},
        "klayout_cli": subprocess.run(["klayout", "-v"], capture_output=True, text=True).stdout.strip().split()[-1],
        "circuit_pairs": circuits,
        "match": bool(circuits) and matched and len(top) == 1,
    }
    (work / "result.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    for c in circuits:
        print(f"{c['layout']} vs {c['schematic']}: {c['status']} {c['pairs']} {c['layout_devices']}")
    print("MATCH" if result["match"] else "MISMATCH")
    return 0 if result["match"] else 1


if __name__ == "__main__":
    sys.exit(main())
