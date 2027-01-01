#!/usr/bin/env python3
# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Census of high-sheet poly resistor bodies and their HRES selector coverage (issue #1000).

The native GF180D deck (``rule_decks/hres.rb``) checks a body only when its
Poly2 interacts with P+, SAB, RES_MK and RESISTOR. A high-sheet resistor drawn
without P+ heads is dropped from that selector, so a DRC report with no
``HRES.*`` marker says nothing about it.

For every tracked GDS/OASIS stream this counts, over each top cell:

  bodies    Poly2 polygons interacting SAB, RES_MK and RESISTOR
  selected  the bodies that also interact P+ (the deck's ``hres_poly``)
  bare      contacts on those bodies that are not wholly under P+

and writes the table. ``--check`` compares it with scripts/hres_coverage.json
and fails on any unselected body or bare contact outside ``HISTORICAL``.

A layout whose selected revision is held in the artifact store
(layout/delivered.json) has no bytes in the checkout. ``--delivered`` fetches
each with ``klt artifact get`` and counts it, on a broker-connected runner.
Without it the recorded row stands only for the SHA-256 it was counted on.

    uv run --no-project --script scripts/check_hres_coverage.py [--check] [--delivered]
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import klayout.db as db

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "layout"))
import delivery  # noqa: E402

RECORD = ROOT / "scripts/hres_coverage.json"
# Hash-pinned precheck input, drawn before the fix and kept as evidence: its
# one ballast has no P+ head. It is recorded, never regenerated.
HISTORICAL = {
    "layout/demo_top/precheck/demo_quarter.oas":
        "6c1ceea53f538fed395a8d4a9930226b37b70778834ab38369d68b29d1903118",
}
POLY2, PPLUS, CONTACT, SAB, RESISTOR, RES_MK = (30, 0), (31, 0), (33, 0), (49, 0), (62, 0), (110, 5)


def census(path: Path) -> dict:
    """Body, selected-body and bare-contact counts of one stream, summed over its top cells."""
    with tempfile.TemporaryDirectory() as temp:
        if path.suffix == ".gz":
            plain = Path(temp) / path.stem
            plain.write_bytes(gzip.decompress(path.read_bytes()))
            path = plain
        layout = db.Layout()
        layout.read(str(path))
    total = {"bodies": 0, "selected": 0, "bare": 0}
    for top in layout.top_cells():
        def region(layer):
            index = layout.find_layer(*layer)
            return db.Region() if index is None else db.Region(top.begin_shapes_rec(index)).merged()

        resistor = region(RESISTOR)
        if resistor.is_empty():
            continue
        pplus = region(PPLUS)
        bodies = region(POLY2).interacting(region(SAB)).interacting(region(RES_MK)).interacting(resistor)
        total["bodies"] += bodies.count()
        total["selected"] += bodies.interacting(pplus).count()
        total["bare"] += (region(CONTACT) & bodies).not_inside(pplus).count()
    return total


def tracked() -> list[str]:
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True,
                           text=True).stdout.split("\0")
    return sorted(n for n in names if n.endswith((".gds", ".gds.gz", ".oas", ".oas.gz")))


def held_in_store(recorded: dict, fetch: bool, count=census) -> tuple[dict, list[str]]:
    """Rows, by entry name, of the layouts whose selected revision is an artifact-store entry.

    ``fetch`` counts the delivered bytes, and raises if they cannot be fetched and re-hashed. Otherwise
    a recorded row is kept only if it was counted on the selected SHA-256: a row of an older revision,
    tracked or stored, is a failure and never stands in."""
    rows, failures = {}, []
    for name in delivery.names():
        revision = delivery.selected(name)
        if not revision.stored:
            continue
        if fetch:
            rows[name] = {"sha256": revision.sha256, **count(delivery.delivered_path(revision))}
        elif recorded.get(name, {}).get("sha256") == revision.sha256:
            rows[name] = recorded[name]
        else:
            failures.append(f"{name}: no census of the selected revision {revision.sha256}; "
                            "run with --delivered on a broker-connected runner")
    return rows, failures


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--delivered", action="store_true",
                        help="fetch store-held layouts with klt artifact get and count them")
    args = parser.parse_args()
    streams = {name: census(ROOT / name) for name in tracked()}
    record = {"streams_read": len(streams),
              "with_high_sheet_bodies": {n: c for n, c in streams.items() if c["bodies"]},
              "historical": HISTORICAL}
    held, failures = held_in_store(json.loads(RECORD.read_text()).get("held_in_store", {}), args.delivered)
    if held:
        record["held_in_store"] = held
    failures += [f"{n}: {c}" for n, c in [*record["with_high_sheet_bodies"].items(), *held.items()]
                 if n not in HISTORICAL and (c["selected"] != c["bodies"] or c["bare"])]
    failures += [f"{n}: hash differs from the historical record" for n, digest in HISTORICAL.items()
                 if hashlib.sha256((ROOT / n).read_bytes()).hexdigest() != digest]
    text = json.dumps(record, indent=2, sort_keys=True) + "\n"
    if not args.check:
        RECORD.write_text(text)
    elif RECORD.read_text() != text:
        failures.append(f"{RECORD.name} is stale; rerun without --check")
    for line in failures:
        print(line, file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
