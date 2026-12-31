# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Negative controls for the intended-top LVS and its domain diagnostics (issue #723).

Each control copies the committed ``demo_top.gds`` to a scratch directory,
applies one fault, and replays the complete and both mixed-level requests
with the same reference and options. A control passes when all three requests
return ``mismatch`` with at least one error.

``open_route``
    Cuts the Metal4 run of the ``row_onehot[0]`` route north of the digital
    macro, the route issue #722 verified (``RSEL_0``).
``short_returns``
    Bridges the digital ``VSS`` strap to the analog return on Metal5, the one
    metal join the separate analog return forbids.

The summary is ``lvs_controls.json``: per control the disconnected or merged
endpoint groups from ``probe_endpoints.py`` alongside, per request, the status,
error count, error categories and the error mismatches naming the faulted nets
first.
``--check`` replays both controls and compares the verdicts with the
committed summary. Use ``--check --only NAME`` to replay one control.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
GDS = HERE / "demo_top.gds"
REQUESTS = {"full": "lvs_request.json", "digital": "lvs_digital_request.json", "analog": "lvs_analog_request.json"}
M4, M5 = (46, 0), (81, 0)
ROUTES_CELL = "routes__routes"
# The row_onehot[0] route rises on Metal4 at x = 139.96 from y = 361 to the
# array's RSEL_0 channel at y = 505.19, through the empty corridor above the
# digital macro; the cut removes a 1 um slice of it, narrow enough to leave
# the col_onehot[1] route 1.12 um west untouched.
ROUTE_CUT_UM = [139.42, 432.5, 140.5, 433.5]
# The analog return's Metal5 run lies at y 82.0 +- 0.25 for x 83.64..291.5.
# The mirrored macro stacks five Metal5 straps (VSS, VDD, VSS, VDD, VSS from
# south to north) across x 15.08..268.76, so the bridge to the digital VSS
# strap (y 299.48..303.96) goes around them: north at x = 273, east of every
# strap, then west into the strap's east end.
RETURN_BRIDGE_UM = [[272.75, 81.75, 273.25, 301.97], [262.0, 301.47, 273.25, 301.97]]
NAMED_NETS = {"open_route": ("ROW_ONEHOT[0]", "RSEL_0"), "short_returns": ("VSS", "VSS_ANALOG")}
KLT = ["uvx", "--from",
       "git+https://github.com/2AMLogic/klayout-tools.git@52ae123a1674887e854358d8125cb000828705b4", "--with", "klayout==0.30.13", "klt"]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def open_route(layout) -> str:
    from klayout import db

    routes = layout.cell(ROUTES_CELL)
    layer = layout.layer(*M4)
    before = db.Region(routes.shapes(layer)).merged()
    cut = db.Region(db.Box(*[round(v / layout.dbu) for v in ROUTE_CUT_UM]))
    after = before - cut
    if after.count() != before.count() + 1 or (before - after).area() != (before & cut).area():
        raise SystemExit(f"route cut did not split one Metal4 run: {ROUTE_CUT_UM}")
    routes.shapes(layer).clear()
    routes.shapes(layer).insert(after)
    return f"Metal4 {M4[0]}/{M4[1]} of the routes cell {ROUTES_CELL} minus {ROUTE_CUT_UM} um"


def short_returns(layout) -> str:
    from klayout import db

    for box in RETURN_BRIDGE_UM:
        layout.top_cell().shapes(layout.layer(*M5)).insert(
            db.Box(*[round(v / layout.dbu) for v in box]))
    return f"Metal5 {M5[0]}/{M5[1]} bridge {RETURN_BRIDGE_UM} um in the top cell"


CONTROLS = {"open_route": open_route, "short_returns": short_returns}


def run_request(klt: list[str], request: Path, gds: Path, work: Path) -> dict:
    """Replay a request with the committed reference and options on the faulted stream."""
    spec = json.loads(request.read_text())
    spec["layout"]["file"] = str(gds)
    spec["reference"]["netlist"] = str(HERE / "reference.spice")
    scratch_request = work / request.name
    scratch_request.write_text(json.dumps(spec))
    proc = subprocess.run(klt + ["lvs", str(scratch_request), "--format", "json"],
                          check=False, capture_output=True, text=True)
    if proc.returncode not in (0, 3):
        raise SystemExit(f"{request.name} exited {proc.returncode}:\n{proc.stdout[-2000:]}{proc.stderr[-2000:]}")
    return json.loads(proc.stdout)


def findings(mismatches: list[dict], nets: tuple[str, ...], limit: int = 8) -> list[dict]:
    """Every error-severity mismatch up to ``limit``, the ones naming ``nets`` first."""
    def names(m):
        return any(net in json.dumps([m.get("net"), m.get("device"), m.get("details")]).upper() for net in nets)
    errors = [m for m in mismatches if m["severity"] == "error"]
    ordered = [m for m in errors if names(m)] + [m for m in errors if not names(m)]
    return [{**{k: m[k] for k in ("category", "severity", "side", "net")}, "description": m["description"][:240]}
            for m in ordered[:limit]]


def partition_pins(pins: dict) -> set[tuple[str, ...]]:
    by_island: dict[int, list[str]] = defaultdict(list)
    for pin, entry in pins.items():
        by_island[entry["island"]].append(pin)
    return {tuple(sorted(members)) for members in by_island.values()}


def endpoint_changes(base_groups: set[tuple[str, ...]], scratch_pins: dict) -> dict[str, list[list[str]]]:
    scratch_groups = partition_pins(scratch_pins)
    return {
        "removed_groups": [list(g) for g in sorted(base_groups - scratch_groups)],
        "added_groups": [list(g) for g in sorted(scratch_groups - base_groups)],
    }


def run(klt: list[str], controls: list[str], work: Path) -> dict:
    from klayout import db
    from probe_endpoints import probe

    save_opts = db.SaveLayoutOptions()
    save_opts.gds2_write_timestamps = False
    base_groups = partition_pins(probe(GDS)["pins"])
    summary = {
        "schema": "demo-top-lvs-controls/1",
        "source_gds_sha256": sha256(GDS),
        "reference_sha256": sha256(HERE / "reference.spice"),
        "requests": REQUESTS,
        "controls": {},
    }
    for name in controls:
        control_dir = work / name
        control_dir.mkdir()
        scratch = control_dir / "demo_top.gds"
        shutil.copy(GDS, scratch)
        layout = db.Layout()
        layout.read(str(scratch))
        fault = CONTROLS[name](layout)
        layout.write(str(scratch), save_opts)
        summary["controls"][name] = {
            "fault": fault,
            "scratch_gds_sha256": sha256(scratch),
            "endpoint_changes": endpoint_changes(base_groups, probe(scratch)["pins"]),
            "requests": {},
        }
        for key, request in REQUESTS.items():
            report = run_request(klt, HERE / request, scratch, control_dir)
            summary["controls"][name]["requests"][key] = {
                "request": request,
                "status": report["status"],
                "error_count": report["error_count"],
                "category_error_counts": report["category_error_counts"],
                "counts": report["counts"],
                "layout_sha256": report["environment"]["layout_sha256"],
                "reference_sha256": report["environment"]["reference_sha256"],
                "findings": findings(report["mismatches"], NAMED_NETS[name]),
            }
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="replay and compare the verdicts with lvs_controls.json")
    parser.add_argument("--only", choices=sorted(CONTROLS), help="check one control (requires --check)")
    args = parser.parse_args(argv)
    if args.only and not args.check:
        parser.error("--only requires --check; regeneration writes the complete set of controls")
    controls = [args.only] if args.only else list(CONTROLS)
    output = HERE / "lvs_controls.json"
    with tempfile.TemporaryDirectory() as tmp:
        summary = run(KLT, controls, Path(tmp))
    for name in controls:
        for key in REQUESTS:
            verdict = summary["controls"][name]["requests"][key]
            if verdict["status"] != "mismatch" or verdict["error_count"] <= 0:
                print(f"demo_top: {name} / {key} expected a mismatch with errors, "
                      f"got {verdict['status']} with {verdict['error_count']} errors", file=sys.stderr)
                return 1
    if args.check:
        committed = json.loads(output.read_text())
        top_fields = ("source_gds_sha256", "reference_sha256", "requests")
        if {f: committed[f] for f in top_fields} != {f: summary[f] for f in top_fields}:
            print("demo_top: control input hashes or request map differ from lvs_controls.json", file=sys.stderr)
            return 1
        control_fields = ("fault", "scratch_gds_sha256", "endpoint_changes")
        request_fields = ("status", "error_count", "category_error_counts", "counts", "layout_sha256", "reference_sha256")
        for name in controls:
            was_ctrl = committed["controls"][name]
            now_ctrl = summary["controls"][name]
            if {f: was_ctrl[f] for f in control_fields} != {f: now_ctrl[f] for f in control_fields}:
                print(f"demo_top: control {name} scratch geometry or endpoints differ from lvs_controls.json", file=sys.stderr)
                return 1
            for key in REQUESTS:
                was = was_ctrl["requests"][key]
                now = now_ctrl["requests"][key]
                if {f: was[f] for f in request_fields} != {f: now[f] for f in request_fields}:
                    print(f"demo_top: control {name} / {key} differs from the committed summary", file=sys.stderr)
                    return 1
        print(f"demo_top: {', '.join(controls)} control(s) reproduce lvs_controls.json")
        return 0
    output.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"demo_top: wrote lvs_controls.json ({', '.join(controls)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
