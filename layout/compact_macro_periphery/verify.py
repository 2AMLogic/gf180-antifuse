# /// script
# requires-python = ">=3.10"
# dependencies = ["klayout==0.30.13", "docopt==0.6.2"]
# ///
"""Run the stock `open_pdks` GF180MCU DRC and LVS decks on a periphery stream and record the results.

    layout/compact_macro_periphery/verify.py drc --output DIR [--gds GDS.gz]
    layout/compact_macro_periphery/verify.py lvs --output DIR [--gds GDS.gz] [--cdl CDL] [--top CELL]

``drc`` runs the whole deck (variant D, ``decks=all``) and writes ``drc.json``
with every marker counted by rule, split into the deck's die-level density
rules, markers inside the PDK PCell and markers on geometry this repository
draws. Nothing is waived and no rule is switched off. ``lvs`` runs the native
deck flat against ``reference.cdl``, writes ``result.json`` and exits 1 unless the
match is strict. Both need
``PDK_ROOT`` (or ``--pdk-root``) and a ``klayout`` executable.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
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
from native_deck import cli_version, digest, open_pdks_pin, read_xref  # noqa: E402
sys.path.insert(0, str(LAYOUT / "array_32x32" / "compact"))
from repeat import DECK, DECK_VARS, read, rule_counts  # noqa: E402

TOP = "compact_periphery"
DIE_LEVEL_RULES = ("DCF.1b", "DCF.1d", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT30.7", "MT.3")
PCELL_PREFIX = "nfet_10v0_asym"


def keep(source, target):
    """Gzip a deck output without the host's PDK root and scratch directory (the repository is public)."""
    data = re.sub(rb"(?:/[\w.+-]+)*/(?=gf180mcuD/)", b"", source.read_bytes())
    data = re.sub(rb"/tmp/periphery-(drc|lvs)-[\w]+", rb"<\1-work>", data)
    target.write_bytes(gzip.compress(data, mtime=0))


def capture(source, target):
    """Read an input once, give the deck those bytes (gunzipped) and return the digest of what was read."""
    data = source.read_bytes()
    target.write_bytes(gzip.decompress(data) if source.suffix == ".gz" else data)
    return hashlib.sha256(data).hexdigest()


def drc(gds, top, out, pdk_root, klayout):
    deck = pdk_root / DECK
    with tempfile.TemporaryDirectory(prefix="periphery-drc-") as tmp:
        work = Path(tmp)
        input_sha256 = capture(gds, work / f"{top}.gds")
        switches = [item for key, value in DECK_VARS.items() for item in ("-rd", f"{key}={value}")]
        started = time.time()
        with (work / "native.log").open("wb") as log:
            done = subprocess.run([klayout, "-b", "-r", str(deck), "-rd", f"input={top}.gds",
                                   "-rd", "report=native.lyrdb", *switches],
                                  cwd=work, stdout=log, stderr=subprocess.STDOUT)
        if done.returncode:
            raise SystemExit((work / "native.log").read_text()[-4000:])
        report = read(work / "native.lyrdb")
        for name in ("native.lyrdb", "native.log"):
            keep(work / name, out / f"{name}.gz")
    split = {"die_level": Counter(), "pcell": Counter(), "drawn": Counter()}
    for (rule, cell, _), count in report["markers"].items():
        if rule in DIE_LEVEL_RULES:
            split["die_level"][rule] += count
        elif cell.startswith(PCELL_PREFIX):
            split["pcell"][f"{rule} {cell}"] += count
        else:
            split["drawn"][f"{rule} {cell}"] += count
    record = {"deck": str(DECK), "deck_sha256": digest(deck), "deck_vars": DECK_VARS,
              "open_pdks": open_pdks_pin(deck.parents[1] / "lvs"), "klayout_cli": cli_version(klayout),
              "input_sha256": input_sha256, "elapsed_deck_s": round(time.time() - started),
              "declared_categories": len(report["categories"]), "total_markers": sum(report["markers"].values()),
              "rule_counts": rule_counts(report["markers"]),
              **{f"{key}_rule_counts": dict(sorted(value.items())) for key, value in split.items()}}
    (out / "drc.json").write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    print(json.dumps({k: record[k] for k in ("total_markers", "drawn_rule_counts", "pcell_rule_counts",
                                             "die_level_rule_counts", "elapsed_deck_s")}, indent=1))


def lvs(gds, cdl, top, out, pdk_root):
    native = pdk_root / "gf180mcuD/libs.tech/klayout/tech/lvs"
    with tempfile.TemporaryDirectory(prefix="periphery-lvs-") as tmp:
        work = Path(tmp)
        layout = work / f"{top}.gds"
        layout_sha256 = capture(gds, layout)
        reference = work / "reference.cdl"
        reference_sha256 = capture(cdl, reference)
        # The reference carries 1 kohm/sq ppolyf_u resistors, so the deck's poly_res is 1k.
        argv = [sys.executable, str(native / "run_lvs.py"), f"--layout={layout}", f"--netlist={reference}",
                "--variant=D", f"--topcell={top}", f"--run_dir={work}", "--run_mode=flat", "--top_lvl_pins",
                "--combine", "--purge", "--purge_nets"]
        started = time.time()
        with (work / "run.log").open("w") as log:
            subprocess.run(argv, cwd=work, stdout=log, stderr=subprocess.STDOUT, check=True)
        database = work / f"{top}.lvsdb"
        if not database.is_file():
            raise SystemExit((work / "run.log").read_text()[-4000:])
        record = read_xref(database)
        record.update({"open_pdks": open_pdks_pin(native), "deck_sha256": digest(native / "gf180mcu.lvs"),
                       "switches": "variant=D, run_mode=flat, top_lvl_pins, combine, purge, purge_nets",
                       "layout_sha256": layout_sha256, "reference_cdl_sha256": reference_sha256,
                       "elapsed_s": round(time.time() - started)})
        keep(work / "run.log", out / "run.log.gz")
        keep(database, out / f"{top}.lvsdb.gz")
    record["pin_name_differences"] = record["pin_name_differences"][:50]
    (out / "result.json").write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    print(json.dumps(record, indent=1)[:3000])
    return record["strict_match"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("deck", choices=("drc", "lvs"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--top", default=TOP)
    parser.add_argument("--gds", type=Path)
    parser.add_argument("--cdl", type=Path)
    parser.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"))
    args = parser.parse_args(argv)
    klayout = shutil.which("klayout")
    if not args.pdk_root or not klayout:
        parser.error("set PDK_ROOT or pass --pdk-root, and have klayout on PATH")
    gds = (args.gds or HERE / f"{args.top}.gds.gz").resolve()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    pdk_root = Path(args.pdk_root).resolve()
    if args.deck == "drc":
        drc(gds, args.top, out, pdk_root, klayout)
        return 0
    return 0 if lvs(gds, (args.cdl or HERE / "reference.cdl").resolve(), args.top, out, pdk_root) else 1


if __name__ == "__main__":
    sys.exit(main())
