# /// script
# requires-python = ">=3.10"
# ///
"""Replay the addressed array's archived native DRC on this host and keep the raw evidence.

One record per target under the output directory: the unfilled array, the
density-filled anchor and the guard-spaced anchor. Each record pairs an
archived klt report with a fresh capture of the same input stream. The deck
runs twice through one explicit executable: standalone, keeping its raw
database and log, then through klt for its JSON and category assertion.
"""

import argparse
from collections import Counter
from hashlib import sha256
import gzip
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOP = "array_32x32"
GDS = TOP + ".gds"
DECK = Path("gf180mcuD/libs.tech/klayout/tech/drc")
DISPUTED = ("MDN.10c", "MDN.5c", "MDP.4b")
NAMED_DECKS = ("ldnmos.rb", "ldpmos.rb")
DECK_VARS = {"variant": "D", "decks": "all", "threads": "1"}
KLT = ["uvx", "--from", "klayout-tools==0.9.2", "klt"]
TIMEOUT_S = "3600"
COORD = re.compile(r"(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
ARCHIVES = {"unfilled": "drc_native_report.json.gz",
            "density": "density/native-drc.json.gz",
            "guard-spacing": "guard-spacing/native-drc.json.gz"}


def digest(path):
    with open(path, "rb") as stream:
        return sha256(stream.read()).hexdigest()


def load(path):
    with gzip.open(path, "rt") as stream:
        return json.load(stream)


def scrub(value):
    """Drop the host's PDK root from deck paths, as the archived reports do."""
    if isinstance(value, str):
        return re.sub(r"^/.*/(?=gf180mcuD/)", "", value)
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items()}
    return value


def run(command, **kwargs):
    result = subprocess.run(command, capture_output=True, text=True, **kwargs)
    if result.returncode:
        raise RuntimeError(f"{command[0]} failed ({result.returncode}):\n{result.stderr[-4000:]}")
    return result.stdout


def markers(report, rules=None):
    return Counter((v["rule"], v["cell"], v["bbox"]["left"], v["bbox"]["bottom"], v["bbox"]["right"],
                    v["bbox"]["top"]) for v in report["violations"]
                   if rules is None or v["rule"] in rules)


def by_cell(report):
    return {rule: dict(sorted(Counter(v["cell"] for v in report["violations"] if v["rule"] == rule).items()))
            for rule in DISPUTED}


def summary(report):
    assertion = report["coverage_assertion"]
    return {
        "input_sha256": report["provenance"]["input"]["content_hash"].removeprefix("sha256:"),
        "total": report["violation_count"],
        "rule_counts": report["rule_counts"],
        "disputed_by_cell": by_cell(report),
        "category_count": len(assertion["observed_names"]),
        "coverage_satisfied": assertion["satisfied"],
    }


def rdb_markers(path, dbu):
    """Every item of a raw report database in the klt JSON's marker form."""
    root = ET.parse(path).getroot()
    found = Counter()
    for item in root.find("items").findall("item"):
        points = [(float(x), float(y)) for value in item.findall("values/value")
                  for x, y in COORD.findall(value.text or "")]
        xs, ys = [round(x / dbu) for x, _ in points], [round(y / dbu) for _, y in points]
        rule = item.findtext("category").strip("'")
        found[(rule, item.findtext("cell"), min(xs), min(ys), max(xs), max(ys))] += 1
    declared = sorted({category.findtext("name").strip("'")
                       for category in root.find("categories").findall("category")} | {m[0] for m in found})
    return found, declared


def unfilled(work, args):
    shutil.copy(HERE / GDS, work / GDS)


def density(work, args):
    with gzip.open(HERE / "density" / (GDS + ".gz"), "rb") as source, open(work / GDS, "wb") as target:
        shutil.copyfileobj(source, target)


def guard(work, args):
    cells, array, env = work / "cells", work / "array", dict(os.environ, PDK_ROOT=args.pdk_root)
    run(["uv", "run", "--script", str(ROOT / "layout/array_addressing/generate.py"),
         "--spaced-hv10-output", str(cells)], env=env)
    run(["uv", "run", "--script", str(HERE / "generate.py"), "--hv10-directory", str(cells / "ls_hv10"),
         "--output", str(array)], env=env)
    if (array / "reference.spice").read_bytes() != (HERE / "reference.spice").read_bytes():
        raise RuntimeError("the spaced shifter changed the array netlist")
    fill = ["uv", "run", "--script", str(HERE / "density/build.py"), "--input", str(array / GDS),
            "--output", str(work / GDS)]
    if args.fill_script:
        fill += ["--fill-script", str(args.fill_script)]
    run(fill, env=env)


BUILDERS = {"unfilled": unfilled, "density": density, "guard-spacing": guard}


def deck_arguments(args, binary):
    return [*args.klt, "drc", "--engine", "klayout", "--pdk", "gf180mcuD",
            "--pdk-root", args.pdk_root, "--klayout-binary", str(binary),
            *[item for key, value in DECK_VARS.items() for item in ("--deck-var", f"{key}={value}")],
            "--timeout-s", TIMEOUT_S]


def list_categories(args, binary):
    return run([*deck_arguments(args, binary), "--list-rule-categories"]).split()


def capture(name, gds, scratch, destination, args, binary, archive, categories):
    """Run the deck on one input and write its record under destination."""
    scratch.mkdir()
    shutil.copy(gds, scratch / GDS)
    expected = archive["provenance"]["input"]["content_hash"].removeprefix("sha256:")
    actual = digest(scratch / GDS)
    if actual != expected:
        raise RuntimeError(f"{name}: rebuilt layout is {actual}, the archive ran {expected}")
    deck_file = Path(args.pdk_root).resolve() / DECK / "gf180mcu.drc"
    switches = [item for key, value in DECK_VARS.items() for item in ("-rd", f"{key}={value}")]
    started = time.time()
    with open(scratch / "native.log", "wb") as log:
        deck = subprocess.run([str(binary), "-b", "-r", str(deck_file), "-rd", f"input={GDS}",
                               "-rd", "report=native.lyrdb", *switches],
                              cwd=scratch, stdout=log, stderr=subprocess.STDOUT, timeout=int(TIMEOUT_S))
    deck_seconds = time.time() - started
    if deck.returncode:
        raise RuntimeError(f"{name}: the deck exited {deck.returncode}; see native.log")
    ruby = re.search(r"Ruby Version for klayout: (\S+)", (scratch / "native.log").read_text())
    if set(categories) != set(archive["coverage_assertion"]["expected_names"]):
        raise RuntimeError(f"{name}: the deck declares a different category set than the archive")
    (scratch / "categories.txt").write_text("\n".join(categories) + "\n")
    started = time.time()
    klt = subprocess.run([*deck_arguments(args, binary), GDS, "--top", TOP, "--format", "json",
                          "--expect-rule-categories-file", "categories.txt"],
                         cwd=scratch, capture_output=True, text=True)
    klt_seconds = time.time() - started
    if klt.returncode not in (0, 3):
        raise RuntimeError(f"{name}: klt exited {klt.returncode}:\n{klt.stderr[-4000:]}")
    report = json.loads(klt.stdout)
    raw, declared = rdb_markers(scratch / "native.lyrdb", report["dbu_um"])
    matches = (raw == markers(report) and declared == report["coverage_assertion"]["observed_names"])
    destination.mkdir()
    kept = {}
    for source in ("native.lyrdb", "native.log"):
        target = source + ".gz"
        (destination / target).write_bytes(gzip.compress((scratch / source).read_bytes(), mtime=0))
        kept[target] = digest(destination / target)
    text = json.dumps(scrub(report), indent=1) + "\n"
    (destination / "klt.json.gz").write_bytes(gzip.compress(text.encode(), mtime=0))
    kept["klt.json.gz"] = digest(destination / "klt.json.gz")
    shutil.rmtree(scratch)
    record = {
        "target": name,
        "archive": {
            "report": ARCHIVES[name],
            "commit": run(["git", "-C", str(ROOT), "log", "-1", "--format=%H", "--",
                           str((HERE / ARCHIVES[name]).relative_to(ROOT))]).strip(),
            **summary(archive),
            "wheel_klayout_version": archive["provenance"]["klayout_version"],
            "deck_content_hash": archive["provenance"]["deck"]["content_hash"],
            "deck_tree_hash": archive["provenance"]["deck"]["tree"]["content_hash"],
        },
        "replay": {
            "report": "klt.json.gz",
            "raw_report": "native.lyrdb.gz",
            "log": "native.log.gz",
            "report_sha256": kept["klt.json.gz"],
            "raw_report_sha256": kept["native.lyrdb.gz"],
            "log_sha256": kept["native.log.gz"],
            "klt_exit_status": klt.returncode,
            "deck_exit_status": deck.returncode,
            "raw_report_matches_json": matches,
            "elapsed_deck_s": round(deck_seconds, 1),
            "elapsed_klt_s": round(klt_seconds, 1),
            "ruby_version": ruby.group(1) if ruby else None,
            **summary(report),
        },
        "comparison": compare(archive, report),
        "klayout_binary": {
            "path": str(binary),
            "version": args.binary_version,
            "sha256": args.binary_sha256,
            "passed_to_klt": True,
            "wheel_version": report["provenance"]["klayout_version"],
            "note": "both deck runs used this standalone executable; provenance.klayout_version is the Python wheel",
        },
        "rule_decks": args.rule_decks,
        "provenance": scrub(report["provenance"]),
        "package": "../package.txt",
    }
    (destination / "evidence.json").write_text(json.dumps(record, indent=2) + "\n")
    return record


def compare(archive, report):
    """Compare a replay with its archived run, rule by rule and marker by marker."""
    archived, replayed = archive["rule_counts"], report["rule_counts"]
    rules = sorted(set(archived) | set(replayed))
    delta = {rule: replayed.get(rule, 0) - archived.get(rule, 0)
             for rule in rules if replayed.get(rule, 0) != archived.get(rule, 0)}
    common = [rule for rule in rules if rule not in delta]
    archived_disputed, replayed_disputed = markers(archive, DISPUTED), markers(report, DISPUTED)
    return {
        "layout_reproduces": archive["provenance"]["input"] == report["provenance"]["input"],
        "rule_delta_replay_minus_archive": delta,
        "unchanged_rules": common,
        "common_markers": sum(replayed.get(rule, 0) for rule in common),
        "common_markers_identical": markers(archive, common) == markers(report, common),
        "disputed_markers_reproduce": not archived_disputed - replayed_disputed,
        "counts_reproduce": not delta,
        "deck_entry_identical": archive["provenance"]["deck"]["content_hash"]
        == report["provenance"]["deck"]["content_hash"],
        "deck_tree_identical": ({k: archive["provenance"]["deck"]["tree"][k] for k in ("file_count", "content_hash")}
                                == {k: report["provenance"]["deck"]["tree"][k] for k in ("file_count", "content_hash")}),
    }


def fingerprint(out, args, binary, wheel, ruby, inputs):
    """Write the host, executable, PDK and input identities beside the records."""
    deck_dir = Path(args.pdk_root).resolve() / DECK
    lines = []
    os_release = Path("/etc/os-release")
    if os_release.exists():
        lines += [line for line in os_release.read_text().splitlines() if line.startswith("PRETTY_NAME=")]
    lines.append(platform.machine())
    package = subprocess.run(["dpkg-query", "-W", "-f=${Package} ${Version} ${Architecture}", "klayout"],
                             capture_output=True, text=True)
    lines.append(package.stdout.strip() if package.returncode == 0 else "Package: unknown (no dpkg record)")
    lines += [args.binary_version, f"{args.binary_sha256}  {binary}"]
    sources = Path(args.pdk_root).resolve() / "gf180mcuD" / "SOURCES"
    lines.append(sources.read_text().splitlines()[0] if sources.exists() else "open_pdks unknown (no SOURCES)")
    lines.append("klt " + run([*args.klt, "--version"]).strip().removeprefix("klt "))
    lines.append(f"Python KLayout {wheel}")
    lines.append(f"Ruby {ruby} (deck log)")
    lines.append(f"{digest(deck_dir / 'gf180mcu.drc')}  {DECK / 'gf180mcu.drc'}")
    for path in sorted((deck_dir / "rule_decks").glob("*.rb")):
        lines.append(f"{digest(path)}  {DECK / 'rule_decks' / path.name}")
    for name, path in inputs:
        lines.append(f"{digest(path)}  {name}/{GDS}")
    (out / "package.txt").write_text("\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    parser.add_argument("--target", action="append", choices=list(ARCHIVES), metavar="NAME",
                        help="Capture only this target (repeatable); default: all three")
    parser.add_argument("--output", type=Path, default=HERE / "replays" / platform.system().lower(),
                        help="Directory that receives the records")
    parser.add_argument("--work", type=Path, help="Scratch directory (default: a temporary directory)")
    parser.add_argument("--pdk-root", default=os.environ.get("PDK_ROOT"))
    parser.add_argument("--klt", nargs="+", default=KLT, help="klt launcher")
    parser.add_argument("--klayout-binary", default=shutil.which("klayout"),
                        help="Standalone KLayout for both deck runs (default: PATH)")
    parser.add_argument("--fill-script", type=Path, help="Offline copy of the pinned GF180 fill generator")
    args = parser.parse_args()
    if not args.pdk_root:
        parser.error("set PDK_ROOT or pass --pdk-root")
    if not args.klayout_binary:
        parser.error("no standalone klayout on PATH; pass --klayout-binary")
    binary = Path(args.klayout_binary).resolve()
    args.binary_version = run([str(binary), "-v"]).strip()
    args.binary_sha256 = digest(binary)
    deck_dir = Path(args.pdk_root).resolve() / DECK
    decks = sorted((deck_dir / "rule_decks").glob("*.rb"))
    tree = sha256()
    for path in decks:
        tree.update(f"{path.name}\0{digest(path)}\n".encode())
    args.rule_decks = {"files": {name: digest(deck_dir / "rule_decks" / name) for name in NAMED_DECKS},
                       "file_count": len(decks), "content_hash": "sha256:" + tree.hexdigest()}
    targets = args.target or list(ARCHIVES)
    out = args.output.resolve()
    for name in targets:
        if (out / name).exists():
            parser.error(f"{out / name} already holds a record; replays are append-only")
    out.mkdir(parents=True, exist_ok=True)
    temporary = None if args.work else tempfile.mkdtemp(prefix="array-native-replay-")
    work = Path(args.work or temporary)
    work.mkdir(parents=True, exist_ok=True)
    try:
        listed = list_categories(args, binary)
        categories = {"unfilled": (HERE / "native_drc_categories.txt").read_text().split(),
                      "density": listed, "guard-spacing": listed}
        inputs = []
        for name in targets:
            build = work / name
            build.mkdir()
            BUILDERS[name](build, args)
            archive = load(HERE / ARCHIVES[name])
            record = capture(name, build / GDS, build / "run", out / name, args, binary, archive,
                             categories[name])
            inputs.append((name, build / GDS))
            replay, comparison = record["replay"], record["comparison"]
            print(f"{name}: archived {record['archive']['total']}, replayed {replay['total']}, "
                  f"delta {comparison['rule_delta_replay_minus_archive']}, "
                  f"common markers identical {comparison['common_markers_identical']} "
                  f"({replay['elapsed_deck_s']} s deck, {replay['elapsed_klt_s']} s klt)", flush=True)
        fingerprint(out, args, binary, record["klayout_binary"]["wheel_version"],
                    record["replay"]["ruby_version"], inputs)
    finally:
        if temporary:
            shutil.rmtree(temporary, ignore_errors=True)


if __name__ == "__main__":
    main()
