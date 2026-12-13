# /// script
# dependencies = ["klayout==0.30.13"]
# requires-python = ">=3.10"
# ///
"""Repeat the MDN.10d orientation controls on this host and compare them with the macOS runs.

The deck runs three times, each standalone through one explicit executable: on the isolated access transistor at 0 and 90 degrees under all decks, then on the committed array as drawn and turned by 90 degrees under the LDNMOS deck alone. ``orientation_control.py`` builds the two control streams, and the run refuses any input whose digest is not the one the macOS record names. The record under the output directory keeps each raw database and log beside its comparison with the macOS database: every marker's rule, cell and shape, the declared categories and the database text, then the MDN.10d counts by cell and orientation against the limits of the exception record. An existing record is never overwritten.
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
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
from native_deck import digest, run  # noqa: E402
from repeat import compare, host, read, summary  # noqa: E402

RULE = "MDN.10d"
DECK = Path("gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc")
DECK_RULE = Path("gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/ldnmos.rb")
PRODUCTION_DATABASE = "native-linux.lyrdb.gz"
MACOS_RUN = "macos_arm64"
PRODUCTION_RUN = "ubuntu_x86_64"
EXCEPTION_RECORD = "spec/mdn-10d-orientation-exception-decision.md"
EXCEPTED = ("cell_candidate2_acc", "cell_candidate2_A2x_G2x_acc",
            "cell_candidate2_A2x_Gmin_acc", "cell_candidate2_Amin_G2x_acc")
TIMEOUT_S = "3600"
CONTROLS = (
    {"key": "isolated", "stream": "orientation_control.gds", "decks": "all",
     "stem": "orientation-control"},
    {"key": "as_committed", "stream": "array_32x32.gds", "decks": "ldnmos",
     "stem": "rotation-control-r0"},
    {"key": "rotated_90", "stream": "array_32x32_r90.gds", "decks": "ldnmos",
     "stem": "rotation-control-r90"},
)


def rotations(database):
    """Rotations the deck lists for each reported cell, keyed as its items name it."""
    placed = {}
    for cell in ET.fromstring(database).find("cells").findall("cell"):
        variant = cell.findtext("variant")
        turns = {re.match(r"[a-z]+\d*", ref.findtext("trans")).group()
                 for ref in cell.find("references").findall("ref")}
        placed[cell.findtext("name") + (f":{variant}" if variant else "")] = sorted(turns)
    return placed


def placement(cell, placed):
    """A reported cell's name and its rotation: its variant, else what the deck lists for it."""
    name, _, variant = cell.partition(":")
    return name, variant or "/".join(placed.get(cell, [])) or "unlisted"


def by_orientation(markers, placed):
    """Count the markers of one rule per cell and the rotation that cell is placed at."""
    counts = {}
    for (rule, cell, _), number in markers.items():
        if rule == RULE:
            name, turn = placement(cell, placed)
            counts.setdefault(name, {}).setdefault(turn, 0)
            counts[name][turn] += number
    for cell in placed:
        name, turn = placement(cell, placed)
        if name in counts:
            counts[name].setdefault(turn, 0)
    return {name: dict(sorted(turns.items())) for name, turns in sorted(counts.items())}


def mdn10d(report):
    """The markers of the rule the controls exist for."""
    return Counter({key: number for key, number in report["markers"].items() if key[0] == RULE})


def mdn10d_summary(report):
    """The rule's markers of one database by cell, and by cell and rotation."""
    found = mdn10d(report)
    by_cell = dict(sorted(Counter(cell for (_, cell, _) in found.elements()).items()))
    return {"by_cell": by_cell,
            "by_orientation": by_orientation(report["markers"], rotations(report["text"])),
            "total": sum(found.values())}


def rules_of(difference):
    """Per rule, how many markers a difference between two databases holds."""
    return dict(sorted(Counter(rule for rule, _, _ in difference.elements()).items()))


def exception_limits(as_committed, rotated_90):
    """Sort the MDN.10d markers per cell of both array controls by the limits of the exception record."""
    def split(counts):
        return ({cell: number for cell, number in counts.items() if cell in EXCEPTED},
                {cell: number for cell, number in counts.items() if cell not in EXCEPTED})

    on_masters, outside = split(as_committed)
    stayed, moved_to = split(rotated_90)
    return {
        "record": EXCEPTION_RECORD,
        "excepted_masters": list(EXCEPTED),
        "as_committed": {"on_excepted_masters": on_masters, "outside_the_exception": outside},
        "rotated_90": {"on_excepted_masters": stayed, "on_other_cells": moved_to},
        "rotation_control_holds": not stayed,
    }


def build_streams(work):
    """Write the two control streams with orientation_control.py; only here is Python KLayout needed."""
    from orientation_control import build, build_rotated_array

    control, rotated = work / "orientation_control.gds", work / "array_32x32_r90.gds"
    build(control)
    build_rotated_array(rotated)
    return control, rotated


def run_deck(binary, deck_file, work, control, stream):
    """Run the deck once on one stream, in a directory of its own; return the run and its database."""
    key, name, stem = control["key"], control["stream"], control["stem"]
    directory = work / key
    directory.mkdir()
    shutil.copy(stream, directory / name)
    switches = [item for setting in (("variant", "D"), ("decks", control["decks"]), ("threads", "1"))
                for item in ("-rd", "=".join(setting))]
    started = time.time()
    with open(directory / f"{stem}.log", "wb") as log:
        deck = subprocess.run([str(binary), "-b", "-r", str(deck_file), "-rd", f"input={name}",
                               "-rd", f"report={stem}.lyrdb", *switches],
                              cwd=directory, stdout=log, stderr=subprocess.STDOUT, timeout=int(TIMEOUT_S))
    elapsed = round(time.time() - started, 1)
    if deck.returncode:
        raise RuntimeError(f"the {key} deck exited {deck.returncode}; see {directory / f'{stem}.log'}")
    log_text = (directory / f"{stem}.log").read_text()
    ruby = re.search(r"Ruby Version for klayout: (\S+)", log_text)
    return {**control, "directory": directory, "deck_exit_status": deck.returncode,
            "elapsed_deck_s": elapsed, "ruby_version": ruby.group(1) if ruby else None,
            "report": read(directory / f"{stem}.lyrdb")}


def described(report, **named):
    """One database's counts beside the facts that say where it came from."""
    return {**named, **summary(report)}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    host_name = f"{platform.system().lower()}-{platform.machine()}"
    parser.add_argument("--output", type=Path, default=HERE / "orientation-repeats" / host_name,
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
    pdk_root = Path(args.pdk_root).resolve()
    deck_file, rule_file = pdk_root / DECK, pdk_root / DECK_RULE
    ldnmos_rule_sha256 = native_drc["orientation_control"]["deck_rule"]["sha256"]
    if digest(deck_file) != native_drc["deck_sha256"]:
        raise RuntimeError("the installed deck is not the one the macOS controls used")
    if digest(rule_file) != ldnmos_rule_sha256:
        raise RuntimeError("the installed LDNMOS deck is not the one the macOS controls used")
    binary = Path(args.klayout_binary).resolve()
    binary_sha256 = digest(binary)
    temporary = None if args.work else tempfile.mkdtemp(prefix="array-orientation-repeat-")
    work = Path(args.work or temporary)
    work.mkdir(parents=True, exist_ok=True)
    try:
        control_gds, rotated_gds = build_streams(work)
        streams = {
            "isolated": (control_gds, {"built_by": "orientation_control.py --output"}),
            "as_committed": (HERE.parent / "array_32x32.gds", {"source": "array_32x32.gds"}),
            "rotated_90": (rotated_gds, {"built_by": "orientation_control.py --rotated-array"}),
        }
        recorded = {
            "isolated": native_drc["orientation_control"]["gds_sha256"],
            "as_committed": native_drc["gds_sha256"],
            "rotated_90": native_drc["array_rotation_control"]["rotated_gds_sha256"],
        }
        for key, (stream, _) in streams.items():
            if digest(stream) != recorded[key]:
                raise RuntimeError(f"{stream.name} is not the stream the macOS control checked")
        runs = {control["key"]: run_deck(binary, deck_file, work, control, streams[control["key"]][0])
                for control in CONTROLS}
        version = run([str(binary), "-v"]).strip()
        out.mkdir(parents=True)
        record = {
            "target": "mdn10d_orientation_controls",
            "macos_record": os.path.relpath(HERE / "evidence.json", out),
            "inputs": {key: {**named, "gds_sha256": recorded[key]}
                       for key, (_, named) in streams.items()},
            "ldnmos_rule_sha256": ldnmos_rule_sha256,
            "controls": {},
            "klayout_binary": {
                "path": str(binary),
                "version": version,
                "sha256": binary_sha256,
                "same_as_ubuntu_production_run":
                    binary_sha256 == native_drc[PRODUCTION_RUN]["klayout_binary_sha256"],
            },
            "host": host(),
        }
        for made in runs.values():
            key, stem, again = made["key"], made["stem"], made["report"]
            for name in (f"{stem}.lyrdb", f"{stem}.log"):
                raw = (made["directory"] / name).read_bytes()
                (out / f"{name}.gz").write_bytes(gzip.compress(raw, mtime=0))
            rerun_desc = described(
                again, date=time.strftime("%Y-%m-%d", time.gmtime()),
                raw_report=f"{stem}.lyrdb.gz", log=f"{stem}.log.gz",
                raw_report_sha256=digest(out / f"{stem}.lyrdb.gz"),
                log_sha256=digest(out / f"{stem}.log.gz"),
                klayout_cli=version.removeprefix("KLayout "),
                klayout_binary_sha256=binary_sha256, deck_exit_status=made["deck_exit_status"],
                elapsed_deck_s=made["elapsed_deck_s"], ruby_version=made["ruby_version"],
                generator=again["generator"], input_sha256=recorded[key],
                deck_sha256=native_drc["deck_sha256"],
                deck={"variant": "D", "decks": made["decks"], "threads": "1"})
            macos_pending = native_drc.get(MACOS_RUN, {}).get("status") == "pending_macos_arm64_recapture"
            if macos_pending:
                record["controls"][key] = {
                    "macos_arm64": {"status": "pending_macos_arm64_recapture"},
                    "rerun": rerun_desc,
                    "MDN.10d": {
                        "macos_arm64": None,
                        "rerun": mdn10d_summary(again),
                    },
                }
            else:
                macos_file = HERE / f"{stem}.lyrdb.gz"
                macos = read(macos_file)
                record["controls"][key] = {
                    "macos_arm64": described(
                        macos, database=os.path.relpath(macos_file, out), database_sha256=digest(macos_file),
                        klayout_cli=native_drc[MACOS_RUN]["klayout_cli"],
                        klayout_binary_sha256=native_drc[MACOS_RUN]["klayout_binary_sha256"],
                        generator=macos["generator"]),
                    "rerun": rerun_desc,
                    "comparison": compare(macos, again),
                    "rules_only_in_macos": rules_of(macos["markers"] - again["markers"]),
                    "rules_only_on_this_host": rules_of(again["markers"] - macos["markers"]),
                    "MDN.10d": {
                        "macos_arm64": mdn10d_summary(macos),
                        "rerun": mdn10d_summary(again),
                        "markers_identical": mdn10d(macos) == mdn10d(again),
                        "counts_identical": mdn10d_summary(macos) == mdn10d_summary(again),
                    },
                }
        per_cell = {key: {cell: sum(turns.values())
                         for cell, turns in control["MDN.10d"]["rerun"]["by_orientation"].items()}
                    for key, control in record["controls"].items()}
        record["exception_limits"] = exception_limits(per_cell["as_committed"], per_cell["rotated_90"])
        production = read(HERE / PRODUCTION_DATABASE)["markers"]
        record["as_committed_markers_all_in_ubuntu_production_run"] = not (
            runs["as_committed"]["report"]["markers"] - production)
        (out / "evidence.json").write_text(json.dumps(record, indent=2) + "\n")
    finally:
        if temporary:
            shutil.rmtree(temporary, ignore_errors=True)
    for key, control in record["controls"].items():
        rule = control["MDN.10d"]
        if control["macos_arm64"].get("status") == "pending_macos_arm64_recapture":
            print(f"{key}: macOS pending recapture, "
                  f"this host {control['rerun']['total']} markers; MDN.10d {rule['rerun']['total']} "
                  f"({control['rerun']['elapsed_deck_s']} s deck)")
        else:
            print(f"{key}: macOS {control['macos_arm64']['total']} markers, "
                  f"this host {control['rerun']['total']}; MDN.10d {rule['macos_arm64']['total']} and "
                  f"{rule['rerun']['total']}, identical {rule['markers_identical']}; only in macOS "
                  f"{control['rules_only_in_macos']}, only here {control['rules_only_on_this_host']} "
                  f"({control['rerun']['elapsed_deck_s']} s deck)")
    print(f"rotation control holds: {record['exception_limits']['rotation_control_holds']}")


if __name__ == "__main__":
    main()
