"""Check the committed guard-spacing sweep, mechanism and parasitic records.

Every native-DRC record must carry the coverage assertion, the content hash of
its own filled GDS and the anchor comparison; the mechanism and extraction
records must agree with the shifter hash of their spacing point.
"""

import argparse
import csv
import gzip
from hashlib import sha256
import importlib.util
import json
import re
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
RECORDS = HERE / "records"
MECHANISM = HERE / "mechanism"
PEX = ROOT / "measurements/guard-spacing-sweep/pex"
POINTS = {"0um": 0.0, "2.5um": 2.5, "5um": 5.0, "10um": 10.0, "15um": 15.0}
TRACKED = ("MDN.5c", "MDP.4b")
EXTENT_UM = [8.75, 13.64, 2777.91, 1866.63]
DECK_HASH = "sha256:e7c7d2597890cfcb4cf0e5312f5652051a119fb3e1cc1772a6e5c04594bc65d8"
ARCHIVED_TOTALS = {"0um": 258, "15um": 251}
ARCHIVED_RULES = {
    "0um": "layout/array_32x32/density/native-drc.json.gz",
    "15um": "layout/array_32x32/guard-spacing/native-drc.json.gz",
}


def _load_mechanism():
    spec = importlib.util.spec_from_file_location("guard_spacing_mechanism", HERE / "mechanism.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_json(path):
    return json.loads(path.read_text())


def load_gzip_json(path):
    with gzip.open(path, "rt") as stream:
        return json.load(stream)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_record(name, spacing, archived_rules, problems, root=RECORDS):
    directory = root / name
    evidence = load_json(directory / "evidence.json")
    report = load_gzip_json(directory / evidence["native_drc"]["report"])
    native = evidence["native_drc"]
    if evidence["guard_spacing_um"] != spacing:
        problems.append(f"{name}: record spacing {evidence['guard_spacing_um']}")
    if not report["coverage_assertion"]["satisfied"] or not native["coverage_satisfied"]:
        problems.append(f"{name}: coverage assertion not satisfied")
    if len(report["coverage_assertion"]["observed_names"]) != native["category_count"]:
        problems.append(f"{name}: category count differs from the report")
    if report["provenance"]["input"]["content_hash"] != "sha256:" + evidence["filled_sha256"]:
        problems.append(f"{name}: report content hash differs from the recorded filled GDS hash")
    if report["provenance"]["deck"]["content_hash"] != DECK_HASH or report["provenance"]["klt_version"] != "0.9.2":
        problems.append(f"{name}: unexpected deck or klt provenance")
    if not evidence["klayout_binary"]["version"] or not evidence["klayout_binary"]["path"]:
        problems.append(f"{name}: standalone KLayout not recorded")
    if report["rule_counts"] != native["rule_counts"] or report["violation_count"] != native["total"]:
        problems.append(f"{name}: rule counts differ from the report")
    if sum(native["rule_counts"].values()) != native["total"]:
        problems.append(f"{name}: rule counts do not sum to the total")
    if native["tracked_counts"] != {rule: native["rule_counts"].get(rule, 0) for rule in TRACKED}:
        problems.append(f"{name}: tracked counts differ from the rule table")
    archived = [v for v in report["violations"] if v["rule"] in TRACKED]
    expected = [{"rule": v["rule"], "cell": v["cell"], "bbox": v["bbox"]} for v in archived]
    if native["tracked_markers"] != expected:
        problems.append(f"{name}: tracked markers differ from the report")
    if len(native["tracked_markers"]) != sum(native["tracked_counts"].values()):
        problems.append(f"{name}: tracked marker count differs from the tracked rule counts")
    survivor = [v for v in report["violations"] if v["rule"] == "MDN.5c" and v["cell"] == "cell_candidate2_A2x_Gmin"]
    if native["surviving_mdn5c_marker"] != bool(survivor):
        problems.append(f"{name}: surviving-marker flag differs from the report")
    if evidence["extent_um"] != EXTENT_UM or evidence["extent_size_um"] != [2769.16, 1852.99]:
        problems.append(f"{name}: array extent changed to {evidence['extent_um']}")
    if name in ARCHIVED_TOTALS:
        comparison = evidence.get("anchor_comparison")
        if not comparison:
            problems.append(f"{name}: anchor comparison missing")
        else:
            if not comparison["layout_reproduces"]:
                problems.append(f"{name}: filled GDS does not reproduce the archived anchor")
            if comparison["archive_total"] != ARCHIVED_TOTALS[name]:
                problems.append(f"{name}: archive total changed")
            if comparison["replay_total"] != native["total"]:
                problems.append(f"{name}: anchor replay total differs from the record")
            unchanged = set(comparison["unchanged_rules"])
            delta = comparison["rule_delta_replay_minus_archive"]
            if set(unchanged) | set(delta) != set(native["rule_counts"]) | set(archived_rules[name]):
                problems.append(f"{name}: anchor comparison does not cover every rule")
            for rule in unchanged:
                if native["rule_counts"].get(rule, 0) != archived_rules[name].get(rule, 0):
                    problems.append(f"{name}: rule {rule} claimed unchanged but differs")
            for rule, diff in delta.items():
                if native["rule_counts"].get(rule, 0) - archived_rules[name].get(rule, 0) != diff:
                    problems.append(f"{name}: rule {rule} delta misreported")
            if comparison["counts_reproduce"] != (not delta):
                problems.append(f"{name}: counts_reproduce flag inconsistent")
    return evidence


def check_consistency(records, problems):
    others = ("CO.4", "DF.13_MV", "DF.6_MV", "MDN.10c", "MDN.17", "PL.4_MV")
    reference = records["0um"]["native_drc"]["rule_counts"]
    for name, evidence in records.items():
        counts = evidence["native_drc"]["rule_counts"]
        if any(counts.get(rule, 0) != reference.get(rule, 0) for rule in others):
            problems.append(f"{name}: untracked rule counts differ from the 0 µm point")
    if records["0um"]["filled_sha256"] == records["15um"]["filled_sha256"]:
        problems.append("0 µm and 15 µm produced the same filled layout")
    if records["0um"]["shifter_sha256"] != digest(ROOT / "layout/array_addressing/ls_hv10/ls_hv10.gds"):
        problems.append("0 µm shifter is not the committed ls_hv10")
    if records["15um"]["shifter_sha256"] != load_json(HERE.parent / "evidence.json")["spaced_shifter_sha256"]:
        problems.append("15 µm shifter is not the #583 candidate")


def check_mechanism(name, spacing, records, problems, root=MECHANISM):
    """Recompute each summary from its raw outputs; keep null distances and cell findings as data."""
    directory = root / name
    summary = load_json(directory / "summary.json")
    flat = load_gzip_json(directory / summary["instrument"]["flat"])
    deep = load_gzip_json(directory / summary["instrument"]["deep"])
    cell = load_gzip_json(directory / summary["cell_native_drc"]["report"])
    if summary["guard_spacing_um"] != spacing:
        problems.append(f"mechanism {name}: spacing")
    if flat["input"] != "ls_hv10.gds" or deep["run_mode"] != "deep" or flat["run_mode"] != "flat":
        problems.append(f"mechanism {name}: instrument inputs")
    expected = _load_mechanism().summarize(flat, deep, cell, spacing)
    for section in sorted(set(expected) | set(summary)):
        if summary.get(section) != expected.get(section):
            problems.append(f"mechanism {name}: summary section {section} differs from its raw output")
    if summary["cell_native_drc"]["klt_version"] != "0.9.2":
        problems.append(f"mechanism {name}: unexpected klt version")


def check_pex(name, spacing, records, problems, root=PEX):
    directory = root / name
    evidence = load_json(directory / "evidence.json")
    report = load_gzip_json(directory / evidence["report"])
    if evidence["guard_spacing_um"] != f"{spacing:g}":
        problems.append(f"pex {name}: spacing")
    if evidence["layout_sha256"] != records[name]["shifter_sha256"]:
        problems.append(f"pex {name}: extracted a different shifter than the sweep point")
    if report["provenance"]["input"]["content_hash"] != "sha256:" + evidence["layout_sha256"]:
        problems.append(f"pex {name}: report content hash differs from the layout hash")
    if report["extraction"]["netlist_sha256"] != evidence["netlist_sha256"]:
        problems.append(f"pex {name}: report netlist hash differs from the evidence")
    if digest(directory / evidence["netlist"]) != evidence["netlist_sha256"]:
        problems.append(f"pex {name}: extracted netlist hash differs")
    if evidence["device_count"] != 10 or evidence["parasitic_integrity"]["nets_with_findings"]:
        problems.append(f"pex {name}: unexpected device count or parasitic findings")
    nets = sorted(row["net"] for row in evidence["rows"])
    if len(nets) != 7 or len(evidence["rows"]) != 7 or evidence["net_count"] != 9:
        problems.append(f"pex {name}: expected seven wired nets with parasitics on nine extracted nets")
    return evidence


def check_pex_table(rows, pex_records, problems):
    expected = [{key: str(value) for key, value in row.items()}
                for evidence in pex_records.values() for row in evidence["rows"]]
    if [dict(row) for row in rows] != expected:
        problems.append("rc.csv differs from the per-point extraction records")


def anonymous_nets_normalized(nets):
    """Anonymous extractor net numbers (``\\$<digits>``) are not stable between runs."""
    return sorted(re.sub(r"\$\d+", "$#", net) for net in nets)


def check_host_paths(problems, roots):
    for root in roots:
        for path in sorted(root.rglob("*.gz")) + sorted(root.rglob("*.json")) + sorted(root.rglob("*.spice")):
            data = path.read_bytes()
            if path.suffix == ".gz":
                data = gzip.decompress(data)
            if "/home/" in data.decode("utf-8", "replace") or "/Users/" in data.decode("utf-8", "replace"):
                problems.append(f"{path.relative_to(ROOT)}: host path")


def problems_found(records_dir=RECORDS, mechanism_dir=MECHANISM, pex_dir=PEX):
    problems = []
    archived_rules = {name: load_gzip_json(ROOT / path)["rule_counts"] for name, path in ARCHIVED_RULES.items()}
    check_host_paths(problems, (records_dir, mechanism_dir, pex_dir))
    if sorted(p.name for p in records_dir.iterdir() if p.is_dir()) != sorted(POINTS):
        problems.append(f"records: expected exactly {sorted(POINTS)}")
        return problems
    records = {name: check_record(name, spacing, archived_rules, problems, records_dir)
               for name, spacing in POINTS.items()}
    check_consistency(records, problems)
    pex_records = {}
    for name, spacing in POINTS.items():
        if not (mechanism_dir / name).is_dir() or not (pex_dir / name).is_dir():
            problems.append(f"{name}: mechanism or extraction record missing")
            continue
        check_mechanism(name, spacing, records, problems, mechanism_dir)
        pex_records[name] = check_pex(name, spacing, records, problems, pex_dir)
    if len(pex_records) == len(POINTS):
        nets = {name: anonymous_nets_normalized(row["net"] for row in evidence["rows"])
                for name, evidence in pex_records.items()}
        if any(group != nets["0um"] for group in nets.values()):
            problems.append("pex: the net set differs between spacing points")
        with open(pex_dir / "rc.csv", newline="") as stream:
            check_pex_table(list(csv.DictReader(stream)), pex_records, problems)
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, default=RECORDS, help="sweep.py --records directory")
    parser.add_argument("--mechanism", type=Path, default=MECHANISM, help="mechanism.py --output directory")
    parser.add_argument("--pex", type=Path, default=PEX, help="pex.py --output directory")
    args = parser.parse_args()
    problems = problems_found(args.records.resolve(), args.mechanism.resolve(), args.pex.resolve())
    for problem in problems:
        print("FAIL:", problem)
    print(f"guard-spacing sweep records: {'OK' if not problems else f'{len(problems)} problem(s)'}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
