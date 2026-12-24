# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13"]
# ///
"""Sweep the pitch of one tiled Candidate 1 cell on the stock native deck.

Issue #924 (part 2 of the compact antifuse macro, #922): the smallest pitch
at which the drawn Candidate 1 cell tiles clean. ``tile.py`` draws each
candidate as a 6 x 6 test array in both x and y, with the mirroring of
Region I of the compact array; this script runs the ``open_pdks`` GF180MCU
DRC deck on each, the way ``layout/array_32x32/compact/repeat.py`` runs it on
the compact array (standalone KLayout, variant D, ``decks=all``, one thread),
and keeps the record.

A candidate is **clean** when every marker is a die-level coverage rule
(``DIE_LEVEL_RULES``, the density checks the deck computes over the whole
layout). Any other marker is on geometry this repository draws. Candidate 1
instantiates no PDK PCell, so markers are also counted per cell: a marker
whose cell is not one of this repository's would be PCell-class and is
listed apart (``spec/pdk-pcell-drc-exception-decision.md``). Nothing is
waived and no rule is switched off.

Usage (repository root; the pinned ``open_pdks`` install and a standalone
``klayout`` are needed):

    PDK_ROOT=~/.ciel/ciel/gf180mcu/versions/<open_pdks commit> \\
        uv run --no-project --script layout/compact_cell_pitch/sweep.py \\
        --output <scratch dir> [--resume] [--klayout-binary /usr/bin/klayout]

The output directory receives ``tiles/<name>.gds``, ``drc/<name>.lyrdb.gz``
and ``drc/<name>.log.gz`` for every candidate and ``pitch-sweep.json``. The
committed record is the same three under this script's directory.

    uv run --no-project --script layout/compact_cell_pitch/sweep.py --check

regenerates every tile of the committed record and compares it byte for byte
with the committed GDS (exit 1 on drift).
"""
from __future__ import annotations

import argparse
from collections import Counter
import gzip
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
sys.path.insert(0, str(LAYOUT))
from native_deck import digest, open_pdks_pin  # noqa: E402
sys.path.insert(0, str(LAYOUT / "array_32x32" / "compact"))
from repeat import DECK, host, read, rule_counts  # noqa: E402  the compact array's native-DRC replay

_spec = importlib.util.spec_from_file_location("c1_pitch_tile", HERE / "tile.py")
tile = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tile)

RECORD = "pitch-sweep.json"
COLUMNS = ROWS = 6
DECK_VARS = {"variant": "D", "decks": "all", "threads": "1"}
TIMEOUT_S = 1800
# The deck's density rules (rule_decks/density.rb), each computed over the whole layout.
DIE_LEVEL_RULES = ("DCF.1b", "DCF.1d", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4",
                   "MT30.7", "MT.3")
REPO_CELLS = (tile.TOP, tile.CELL)
M = 0.29   # um, access-seam interlock at the combined minimum: its one clean split

# name, wiring, pitch x (um), pitch y (um), access-seam interlock (um), body track y (um), series
CANDIDATES = (
    ("control-none", "none", 7.62, 5.70, 0.0, tile.BODY_Y, "control"),
    ("control-region-i", "region_i", 7.62, 5.70, 0.0, tile.REGION_I_BODY_Y, "control"),
    ("control-wired", "region_i", 7.62, 5.70, 0.0, tile.BODY_Y, "control"),
    ("x-acc-none-7.48", "none", 7.48, 5.70, 0.28, tile.BODY_Y, "x-acc"),
    ("x-acc-none-7.46", "none", 7.46, 5.70, 0.32, tile.BODY_Y, "x-acc"),
    ("x-acc-wired-7.48", "region_i", 7.48, 5.70, 0.28, tile.BODY_Y, "x-acc"),
    ("x-acc-wired-7.46", "region_i", 7.46, 5.70, 0.32, tile.BODY_Y, "x-acc"),
    ("x-cap-none-7.46", "none", 7.46, 5.70, 0.0, tile.BODY_Y, "x-cap"),
    ("x-cap-none-7.44", "none", 7.44, 5.70, 0.0, tile.BODY_Y, "x-cap"),
    ("x-cap-wired-7.46", "region_i", 7.46, 5.70, 0.0, tile.BODY_Y, "x-cap"),
    ("x-cap-wired-7.44", "region_i", 7.44, 5.70, 0.0, tile.BODY_Y, "x-cap"),
    ("x-split-none-7.315-a0.285", "none", 7.315, 5.70, 0.285, tile.BODY_Y, "x-split"),
    ("x-split-none-7.315-a0.290", "none", 7.315, 5.70, 0.290, tile.BODY_Y, "x-split"),
    ("x-split-none-7.315-a0.295", "none", 7.315, 5.70, 0.295, tile.BODY_Y, "x-split"),
    ("x-split-none-7.31-a0.290", "none", 7.31, 5.70, 0.290, tile.BODY_Y, "x-split"),
    ("x-split-none-7.31-a0.300", "none", 7.31, 5.70, 0.300, tile.BODY_Y, "x-split"),
    ("x-split-none-7.32-a0.285", "none", 7.32, 5.70, 0.285, tile.BODY_Y, "x-split"),
    ("x-split-wired-7.315-a0.285", "region_i", 7.315, 5.70, 0.285, tile.BODY_Y, "x-split"),
    ("x-split-wired-7.315-a0.290", "region_i", 7.315, 5.70, 0.290, tile.BODY_Y, "x-split"),
    ("x-split-wired-7.315-a0.295", "region_i", 7.315, 5.70, 0.295, tile.BODY_Y, "x-split"),
    ("x-split-wired-7.31-a0.290", "region_i", 7.31, 5.70, 0.290, tile.BODY_Y, "x-split"),
    ("x-split-wired-7.31-a0.300", "region_i", 7.31, 5.70, 0.300, tile.BODY_Y, "x-split"),
    ("x-split-wired-7.32-a0.285", "region_i", 7.32, 5.70, 0.285, tile.BODY_Y, "x-split"),
    ("y-none-3.905", "none", 7.62, 3.905, 0.0, tile.BODY_Y, "y"),
    ("y-none-3.90", "none", 7.62, 3.90, 0.0, tile.BODY_Y, "y"),
    ("y-none-4.90", "none", 7.62, 4.90, 0.0, tile.BODY_Y, "y"),
    ("y-wired-3.905", "region_i", 7.62, 3.905, 0.0, tile.BODY_Y, "y"),
    ("y-wired-3.90", "region_i", 7.62, 3.90, 0.0, tile.BODY_Y, "y"),
    ("y-wired-4.70", "region_i", 7.62, 4.70, 0.0, tile.BODY_Y, "y"),
    ("y-wired-4.80", "region_i", 7.62, 4.80, 0.0, tile.BODY_Y, "y"),
    ("y-wired-4.90", "region_i", 7.62, 4.90, 0.0, tile.BODY_Y, "y"),
    ("y-wired-5.00", "region_i", 7.62, 5.00, 0.0, tile.BODY_Y, "y"),
    ("body-wired-5.20", "region_i", 7.62, 5.20, 0.0, tile.REGION_I_BODY_Y, "body"),
    ("body-wired-5.10", "region_i", 7.62, 5.10, 0.0, tile.REGION_I_BODY_Y, "body"),
    ("min-none-7.315-3.905", "none", 7.315, 3.905, M, tile.BODY_Y, "min"),
    ("min-none-7.31-3.905", "none", 7.31, 3.905, 0.290, tile.BODY_Y, "min"),
    ("min-none-7.315-3.90", "none", 7.315, 3.90, M, tile.BODY_Y, "min"),
    ("min-wired-7.315-3.905", "region_i", 7.315, 3.905, M, tile.BODY_Y, "min"),
    ("min-wired-7.31-3.905", "region_i", 7.31, 3.905, 0.290, tile.BODY_Y, "min"),
    ("min-wired-7.315-3.90", "region_i", 7.315, 3.90, M, tile.BODY_Y, "min"),
)


def candidate(name):
    """The CANDIDATES row named ``name``."""
    return next(row for row in CANDIDATES if row[0] == name)


def build(name, path):
    """Draw candidate ``name`` to ``path``; return its parameters."""
    _, wiring, pitch_x, pitch_y, lock, body_y, series = candidate(name)
    layout = tile.build(pitch_x, pitch_y, interlock_acc=lock, wiring=wiring,
                        body_y=body_y, columns=COLUMNS, rows=ROWS)
    tile.write(layout, path)
    return {"name": name, "series": series, "wiring": wiring, "body_y_um": body_y,
            "pitch_x_um": pitch_x, "pitch_y_um": pitch_y,
            "interlock_acc_um": lock, "interlock_cap_um": tile.interlock_cap(pitch_x, lock),
            "columns": COLUMNS, "rows": ROWS, "gds": f"tiles/{name}.gds"}


def classify(markers):
    """Split a marker count by class: die-level coverage, repo-drawn, PCell-class.

    The class of a non-die-level marker is decided by its cell, the
    operational test of spec/pdk-pcell-drc-exception-decision.md: a cell this
    repository draws is its own finding, any other cell is a PDK PCell's.
    """
    die, drawn, pcell = Counter(), Counter(), Counter()
    for (rule, cell, _), count in markers.items():
        if rule in DIE_LEVEL_RULES:
            die[rule] += count
        elif cell.split(":")[0] in REPO_CELLS:
            drawn[f"{rule} {cell}"] += count
        else:
            pcell[f"{rule} {cell}"] += count
    return tuple(dict(sorted(counts.items())) for counts in (die, drawn, pcell))


def run_deck(binary, deck_file, gds, work):
    """Run the native deck once on ``gds`` inside ``work``; return (exit status, seconds)."""
    switches = [item for key, value in DECK_VARS.items() for item in ("-rd", f"{key}={value}")]
    shutil.copy(gds, work / gds.name)
    started = time.time()
    with (work / "native.log").open("wb") as log:
        deck = subprocess.run([str(binary), "-b", "-r", str(deck_file), "-rd", f"input={gds.name}",
                               "-rd", "report=native.lyrdb", *switches],
                              cwd=work, stdout=log, stderr=subprocess.STDOUT, timeout=TIMEOUT_S)
    return deck.returncode, round(time.time() - started, 1)


def deck_generator(text):
    """The report's generator line without the host's deck root, as the archived records keep it."""
    return re.sub(r"script='[^']*/(?=gf180mcuD/)", "script='", text)


def keep(out, name, work):
    """Gzip the raw report and log into the output directory; return their digests."""
    kept = {}
    (out / "drc").mkdir(parents=True, exist_ok=True)
    for source in ("native.lyrdb", "native.log"):
        target = f"drc/{name}.{source.split('.')[1]}.gz"
        (out / target).write_bytes(gzip.compress((work / source).read_bytes(), mtime=0))
        kept[source] = {"file": target, "sha256": digest(out / target)}
    return kept


def measure(name, out, binary, deck_file, work_root):
    """Draw, run and record one candidate under ``out``."""
    params = build(name, work_root / f"{name}.gds")
    (out / "tiles").mkdir(parents=True, exist_ok=True)
    gds = out / params["gds"]
    shutil.copy(work_root / f"{name}.gds", gds)
    work = work_root / name
    work.mkdir()
    status, elapsed = run_deck(binary, deck_file, gds, work)
    if status:
        raise SystemExit(f"{name}: the deck exited {status}; see {work / 'native.log'}")
    report = read(work / "native.lyrdb")
    die, drawn, pcell = classify(report["markers"])
    ruby = re.search(r"Ruby Version for klayout: (\S+)", (work / "native.log").read_text())
    kept = keep(out, name, work)
    return {
        **params,
        "gds_sha256": digest(gds),
        "cell_area_um2": round(params["pitch_x_um"] * params["pitch_y_um"], 6),
        "native_drc": {
            "exit_status": status,
            "elapsed_deck_s": elapsed,
            "ruby_version": ruby.group(1) if ruby else None,
            "generator": deck_generator(report["generator"]),
            "declared_categories": len(report["categories"]),
            "total_markers": sum(report["markers"].values()),
            "rule_counts": rule_counts(report["markers"]),
            "die_level_rule_counts": die,
            "drawn_rule_counts": drawn,
            "drawn_markers": sum(drawn.values()),
            "pcell_class_rule_counts": pcell,
            "pcell_class_markers": sum(pcell.values()),
            "report": kept["native.lyrdb"],
            "log": kept["native.log"],
        },
        "clean": not drawn and not pcell,
    }


def environment(binary, deck_file):
    binary = Path(binary).resolve()
    return {
        # The SOURCES reader takes the LVS directory of the same variant.
        "open_pdks": open_pdks_pin(deck_file.parents[1] / "lvs"),
        "variant": DECK_VARS["variant"],
        "deck": str(DECK),
        "deck_sha256": digest(deck_file),
        "deck_vars": {key: value for key, value in DECK_VARS.items() if key != "variant"},
        "klayout_cli": subprocess.run([str(binary), "-v"], capture_output=True, text=True)
        .stdout.strip().split()[-1],
        "klayout_binary_sha256": digest(binary),
        "generator_klayout": "0.30.13",
        "tile": str((HERE / "tile.py").relative_to(LAYOUT.parent)),
        "cell_gds": str(tile.CELL_GDS.relative_to(LAYOUT.parent)),
        "cell_gds_sha256": digest(tile.CELL_GDS),
        "die_level_rules": list(DIE_LEVEL_RULES),
        "host": host(),
    }


def summary(record):
    """Per series, the candidates that came out clean and those that failed."""
    out = {}
    for series in dict.fromkeys(row[6] for row in CANDIDATES):
        rows = [record["tiles"][row[0]] for row in CANDIDATES if row[6] == series]
        out[series] = {"clean": [row["name"] for row in rows if row["clean"]],
                       "failed": [row["name"] for row in rows if not row["clean"]]}
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, help="directory that receives the record")
    parser.add_argument("--resume", action="store_true",
                        help="keep the candidates already recorded under --output")
    parser.add_argument("--check", action="store_true",
                        help="regenerate the committed tiles and byte-compare their GDS")
    parser.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"),
                        help="open_pdks install root holding gf180mcuD (default: $PDK_ROOT)")
    parser.add_argument("--klayout-binary", default=shutil.which("klayout"),
                        help="standalone KLayout that runs the deck (default: PATH)")
    args = parser.parse_args(argv)
    if args.check:
        record = json.loads((HERE / RECORD).read_text())
        drifted = []
        with tempfile.TemporaryDirectory(prefix="c1-pitch-check-") as tmp:
            for name, row in record["tiles"].items():
                build(name, Path(tmp) / "new.gds")
                if digest(Path(tmp) / "new.gds") != row["gds_sha256"] or \
                        digest(HERE / row["gds"]) != row["gds_sha256"]:
                    drifted.append(name)
                else:
                    print(f"OK: {row['gds']} sha256 {row['gds_sha256']}")
        if drifted:
            sys.exit(f"DRIFT: {', '.join(drifted)}")
        return 0
    if not args.output or not args.pdk_root or not args.klayout_binary:
        parser.error("--output is required, with PDK_ROOT or --pdk-root and a klayout binary")
    deck_file = Path(args.pdk_root).resolve() / DECK
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    record_path = out / RECORD
    record = {"schema": "gf180-antifuse.c1-pitch-sweep/1",
              "environment": environment(args.klayout_binary, deck_file), "tiles": {}}
    if args.resume and record_path.is_file():
        previous = json.loads(record_path.read_text())
        if previous["environment"]["deck_sha256"] != record["environment"]["deck_sha256"]:
            sys.exit("the installed deck is not the one the record was made with")
        record["tiles"] = previous["tiles"]
    with tempfile.TemporaryDirectory(prefix="c1-pitch-sweep-") as tmp:
        for row in CANDIDATES:
            if row[0] in record["tiles"]:
                continue
            record["tiles"][row[0]] = measure(row[0], out, args.klayout_binary, deck_file,
                                              Path(tmp))
            done = record["tiles"][row[0]]
            print(f"{row[0]}: {'clean' if done['clean'] else 'FAIL ' + str(done['native_drc']['drawn_rule_counts'])}",
                  flush=True)
    record["series"] = summary(record)
    record_path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
