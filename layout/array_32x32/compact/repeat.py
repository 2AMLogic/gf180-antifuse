# /// script
# requires-python = ">=3.10"
# ///
"""Repeat the compact array's native DRC on this host and compare it marker by marker with the first Ubuntu run.

The deck runs once, standalone, through one explicit executable, on the committed compact stream. The record under the output directory keeps the raw database and the log beside their comparison with ``native-linux.lyrdb.gz``: every marker's rule, cell and shape, the declared categories and the database text. An existing record is never overwritten.
"""

import argparse
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from native_deck import digest, run  # noqa: E402

TOP = "array_32x32"
GDS = TOP + ".gds"
FIRST = "native-linux.lyrdb.gz"
FIRST_RUN = "ubuntu_x86_64"
DECK = Path("gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc")
DECK_VARS = {"variant": "D", "decks": "all", "threads": "1"}
TIMEOUT_S = "3600"


def read(path):
    """One raw report database, gzipped or not: its markers, declared categories and text."""
    data = Path(path).read_bytes()
    if str(path).endswith(".gz"):
        data = gzip.decompress(data)
    root = ET.fromstring(data)
    found = Counter()
    for item in root.find("items").findall("item"):
        found[(item.findtext("category").strip("'"), item.findtext("cell"),
               tuple(value.text for value in item.findall("values/value")))] += 1
    declared = [category.findtext("name").strip("'")
                for category in root.find("categories").findall("category")]
    return {"markers": found, "categories": declared, "text": data.decode(),
            "generator": root.findtext("generator")}


def rule_counts(found):
    return dict(sorted(Counter(rule for rule, _, _ in found).items()))


def summary(report):
    return {"total": sum(report["markers"].values()), "rule_counts": rule_counts(report["markers"]),
            "category_count": len(report["categories"])}


def body(text):
    """Database text without the generator line, which records the host's deck path."""
    return [line for line in text.splitlines() if not line.lstrip().startswith("<generator>")]


def compare(first, rerun):
    """Compare two runs marker by marker, by declared category and by database text."""
    found, again = first["markers"], rerun["markers"]
    before, after = rule_counts(found), rule_counts(again)
    delta = {rule: after.get(rule, 0) - before.get(rule, 0) for rule in sorted(set(before) | set(after))
             if after.get(rule, 0) != before.get(rule, 0)}
    return {
        "markers_identical": found == again,
        "only_in_first": sum((found - again).values()),
        "only_in_rerun": sum((again - found).values()),
        "rule_delta_rerun_minus_first": delta,
        "declared_categories_identical": first["categories"] == rerun["categories"],
        "database_identical_except_generator": body(first["text"]) == body(rerun["text"]),
    }


def host():
    """Name the host the deck ran on."""
    name = {"system": platform.system(), "release": platform.release(), "machine": platform.machine(),
            "os": None, "package": None}
    release = Path("/etc/os-release")
    if release.exists():
        name["os"] = next((line.removeprefix("PRETTY_NAME=").strip('"')
                           for line in release.read_text().splitlines()
                           if line.startswith("PRETTY_NAME=")), None)
    package = subprocess.run(["dpkg-query", "-W", "-f=${Package} ${Version} ${Architecture}", "klayout"],
                             capture_output=True, text=True)
    if package.returncode == 0:
        name["package"] = package.stdout.strip()
    return name


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--output", type=Path,
                        default=HERE / "repeats" / f"{platform.system().lower()}-{platform.machine()}",
                        help="Directory that receives the record")
    parser.add_argument("--work", type=Path, help="Scratch directory (default: a temporary directory)")
    parser.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"))
    parser.add_argument("--klayout-binary", default=shutil.which("klayout"),
                        help="Standalone KLayout that runs the deck (default: PATH)")
    args = parser.parse_args()
    if not args.pdk_root:
        parser.error("set PDK_ROOT or pass --pdk-root")
    if not args.klayout_binary:
        parser.error("no standalone klayout on PATH; pass --klayout-binary")
    out = args.output.resolve()
    if out.exists():
        parser.error(f"{out} already holds a record; records are append-only")
    native_drc = json.loads((HERE / "evidence.json").read_text())["native_drc"]
    deck_file = Path(args.pdk_root).resolve() / DECK
    if digest(deck_file) != native_drc["deck_sha256"]:
        raise RuntimeError("the installed deck is not the one the first run used")
    binary = Path(args.klayout_binary).resolve()
    temporary = None if args.work else tempfile.mkdtemp(prefix="array-native-repeat-")
    work = Path(args.work or temporary)
    work.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy(HERE.parent / GDS, work / GDS)
        if digest(work / GDS) != native_drc["gds_sha256"]:
            raise RuntimeError(f"{GDS} is not the stream the first run checked")
        switches = [item for key, value in DECK_VARS.items() for item in ("-rd", f"{key}={value}")]
        started = time.time()
        with open(work / "native.log", "wb") as log:
            deck = subprocess.run([str(binary), "-b", "-r", str(deck_file), "-rd", f"input={GDS}",
                                   "-rd", "report=native.lyrdb", *switches],
                                  cwd=work, stdout=log, stderr=subprocess.STDOUT, timeout=int(TIMEOUT_S))
        elapsed = round(time.time() - started, 1)
        if deck.returncode:
            raise RuntimeError(f"the deck exited {deck.returncode}; see {work / 'native.log'}")
        rerun = read(work / "native.lyrdb")
        ruby = re.search(r"Ruby Version for klayout: (\S+)", (work / "native.log").read_text())
        out.mkdir(parents=True)
        kept = {}
        for source in ("native.lyrdb", "native.log"):
            target = source + ".gz"
            (out / target).write_bytes(gzip.compress((work / source).read_bytes(), mtime=0))
            kept[target] = digest(out / target)
        first = read(HERE / FIRST)
        binary_sha256 = digest(binary)
        record = {
            "target": "compact",
            "first_run": {
                "database": os.path.relpath(HERE / FIRST, out),
                "database_sha256": digest(HERE / FIRST),
                "klayout_cli": native_drc[FIRST_RUN]["klayout_cli"],
                "klayout_binary_sha256": native_drc[FIRST_RUN]["klayout_binary_sha256"],
                "generator": first["generator"],
                **summary(first),
            },
            "rerun": {
                "date": time.strftime("%Y-%m-%d", time.gmtime()),
                "raw_report": "native.lyrdb.gz",
                "log": "native.log.gz",
                "raw_report_sha256": kept["native.lyrdb.gz"],
                "log_sha256": kept["native.log.gz"],
                "deck_exit_status": deck.returncode,
                "elapsed_deck_s": elapsed,
                "ruby_version": ruby.group(1) if ruby else None,
                "generator": rerun["generator"],
                "input_sha256": native_drc["gds_sha256"],
                "deck_sha256": native_drc["deck_sha256"],
                "deck": DECK_VARS,
                **summary(rerun),
            },
            "comparison": compare(first, rerun),
            "klayout_binary": {
                "path": str(binary),
                "version": run([str(binary), "-v"]).strip(),
                "sha256": binary_sha256,
                "same_as_first_run": binary_sha256 == native_drc[FIRST_RUN]["klayout_binary_sha256"],
            },
            "host": host(),
        }
        (out / "evidence.json").write_text(json.dumps(record, indent=2) + "\n")
    finally:
        if temporary:
            shutil.rmtree(temporary, ignore_errors=True)
    comparison = record["comparison"]
    print(f"{TOP}: first run {record['first_run']['total']} markers, this run {record['rerun']['total']}; "
          f"markers identical {comparison['markers_identical']}, "
          f"rule delta {comparison['rule_delta_rerun_minus_first']} "
          f"({record['rerun']['elapsed_deck_s']} s deck)")


if __name__ == "__main__":
    main()
