# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Run the stock `open_pdks` GF180MCU DRC deck on a stream and count its markers by rule and class.

    layout/compact_macro_array/drc.py --gds <stream>.gds --output DIR [--pdk-root DIR] [--klayout-binary BIN]

The deck runs once, standalone, through one explicit executable, the way
`layout/array_32x32/compact/repeat.py` runs it (variant D, `decks=all`, one
thread). DIR receives the raw database and log, gzipped, and `drc.json`: the
deck's identity, the declared categories, and the markers by rule, split into
the deck's die-level density rules (settled by the die assembly, not by the
array), markers on geometry this repository draws, and markers inside a PDK
PCell (the `nfet_10v0_asym` access device). Nothing is waived and no rule is
switched off.

The standalone executable runs the deck and the report is read as XML; the
KLayout wheel only counts the access devices the stream places, which is
what a per-master marker count is expanded by.
"""
from __future__ import annotations

import argparse
import gzip
import json
import klayout.db as db
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
sys.path.insert(0, str(LAYOUT))
from native_deck import digest, open_pdks_pin  # noqa: E402
sys.path.insert(0, str(LAYOUT / "array_32x32" / "compact"))
from repeat import DECK, DECK_VARS, TIMEOUT_S, host, read, rule_counts  # noqa: E402


def deck_generator(text):
    """The report's generator line without the host's deck root, as the archived records keep it."""
    return re.sub(r"script='[^']*/(?=gf180mcuD/)", "script='", text)

# The deck's density rules (rule_decks/density.rb), each computed over the whole layout.
DIE_LEVEL_RULES = ("DCF.1b", "DCF.1d", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT30.7", "MT.3")
# The access device: a PDK PCell, so a marker inside it is not this repository's geometry.
PCELL_CELLS = ("nfet_10v0_asym",)
GENERATOR_KLAYOUT = "0.30.13"


def classify(markers):
    """Split a marker count by class: die-level density, repo-drawn, PCell-class."""
    die, drawn, pcell = Counter(), Counter(), Counter()
    for (rule, cell, _), count in markers.items():
        if rule in DIE_LEVEL_RULES:
            die[rule] += count
        elif cell.split(":")[0] in PCELL_CELLS:
            pcell[f"{rule} {cell}"] += count
        else:
            drawn[f"{rule} {cell}"] += count
    return {"die_level_rule_counts": dict(sorted(die.items())),
            "drawn_rule_counts": dict(sorted(drawn.items())),
            "pcell_class_rule_counts": dict(sorted(pcell.items()))}


def run_deck(binary, deck_file, gds, work):
    shutil.copy(gds, work / gds.name)
    switches = [item for key, value in DECK_VARS.items() for item in ("-rd", f"{key}={value}")]
    started = time.time()
    with (work / "native.log").open("wb") as log:
        deck = subprocess.run([str(binary), "-b", "-r", str(deck_file), "-rd", f"input={gds.name}",
                               "-rd", "report=native.lyrdb", *switches],
                              cwd=work, stdout=log, stderr=subprocess.STDOUT, timeout=int(TIMEOUT_S))
    return deck.returncode, round(time.time() - started, 1)


def placements(gds, name):
    """How many times the stream places the cell ``name``, counted through its hierarchy."""
    layout = db.Layout()
    layout.read(str(gds))

    def count(cell, multiplicity):
        total = 0
        for inst in cell.each_inst():
            n = multiplicity * inst.size()   # 1 for a plain reference, rows x columns for an array one
            total += n if inst.cell.name == name else count(inst.cell, n)
        return total

    return count(layout.top_cell(), 1)


def measure(gds, binary, deck_file, work):
    """Run the deck on ``gds`` and return the record; the raw report and log are gzipped into ``work``."""
    status, elapsed = run_deck(binary, deck_file, gds, work)
    if status:
        raise SystemExit(f"the deck exited {status}; see {work / 'native.log'}")
    # The private copy the deck read: the source path may have been regenerated since.
    checked = work / gds.name
    report = read(work / "native.lyrdb")
    ruby = re.search(r"Ruby Version for klayout: (\S+)", (work / "native.log").read_text())
    kept = {}
    for source in ("native.lyrdb", "native.log"):
        data = gzip.compress((work / source).read_bytes(), mtime=0)
        target = f"{source}.gz"
        (work / target).write_bytes(data)
        kept[target] = digest(work / target)
    binary = Path(binary).resolve()
    placed = placements(checked, PCELL_CELLS[0])
    return {
        "input_sha256": digest(checked),
        "access_device_placements": placed,
        "deck_sha256": digest(deck_file),
        "open_pdks": open_pdks_pin(deck_file.parents[1] / "lvs"),
        "deck": str(DECK),
        "deck_vars": dict(DECK_VARS),
        "deck_exit_status": status,
        "elapsed_deck_s": elapsed,
        "ruby_version": ruby.group(1) if ruby else None,
        "generator": deck_generator(report["generator"]),
        "declared_categories": len(report["categories"]),
        "total_markers": sum(report["markers"].values()),
        "rule_counts": rule_counts(report["markers"]),
        **classify(report["markers"]),
        "die_level_markers": sum(v for k, v in report["markers"].items() if k[0] in DIE_LEVEL_RULES),
        "drawn_markers": sum(v for k, v in report["markers"].items()
                             if k[0] not in DIE_LEVEL_RULES and k[1].split(":")[0] not in PCELL_CELLS),
        "pcell_class_markers": sum(v for k, v in report["markers"].items()
                                   if k[0] not in DIE_LEVEL_RULES and k[1].split(":")[0] in PCELL_CELLS),
        # The hierarchical deck reports a PCell's own markers once per cell master; this is
        # what they stand for over the stream's own placements.
        "pcell_class_markers_per_placement": placed * sum(
            v for k, v in report["markers"].items()
            if k[0] not in DIE_LEVEL_RULES and k[1].split(":")[0] in PCELL_CELLS),
        "report": kept["native.lyrdb.gz"],
        "log": kept["native.log.gz"],
        "klayout_cli": subprocess.run([str(binary), "-v"], capture_output=True, text=True).stdout.strip().split()[-1],
        "klayout_binary_sha256": digest(binary),
        "generator_klayout": GENERATOR_KLAYOUT,
        "host": host(),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gds", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="directory that receives drc.json and the raw report")
    parser.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"))
    parser.add_argument("--klayout-binary", default=shutil.which("klayout"))
    args = parser.parse_args(argv)
    if not args.pdk_root or not args.klayout_binary:
        parser.error("set PDK_ROOT or pass --pdk-root, and have klayout on PATH or pass --klayout-binary")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    record_path = out / "drc.json"
    claim = out / ".claim"
    # The claim is taken before the existence check and held until the record is published,
    # so two runs aimed at one directory cannot overwrite each other.
    try:
        claim.open("x").close()
    except FileExistsError:
        parser.error(f"{claim} exists: another run owns this directory (remove it only if that run is dead)")
    try:
        if record_path.exists():
            parser.error(f"{record_path} exists; records are append-only")
        with tempfile.TemporaryDirectory(prefix="compact-array-drc-") as tmp:
            record = measure(args.gds.resolve(), args.klayout_binary,
                             Path(args.pdk_root).resolve() / DECK, Path(tmp))
            for name in ("native.lyrdb.gz", "native.log.gz"):
                shutil.copy(Path(tmp) / name, out / name)
        record_path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    finally:
        claim.unlink()
    print(f"{args.gds.name}: {record['total_markers']} markers in {record['elapsed_deck_s']} s: "
          f"drawn {record['drawn_rule_counts']}, PCell-class {record['pcell_class_rule_counts']}, "
          f"die-level {record['die_level_rule_counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
