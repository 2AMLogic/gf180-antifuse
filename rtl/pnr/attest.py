#!/usr/bin/env python3
"""Write or check the T1 item 2 (digital) attestation for a routed GDS.

An artifact-anchored `generic` envelope (`klt signoff` "t1_item": 2) derived
from the committed `klt place-and-route` report. `status` is "pass" only when
that report shows a completed route with a built PDN and placed tapcells;
anything else writes "fail" so a degraded re-run cannot be cited as passing.

The graded route is the post-A2 N = 32 one, rtl/pnr/a2 (issue #820). The
pre-A2 attestation, rtl/pnr/antifuse_digital_top.attest.json, is historical
evidence: it is checked here and never rewritten.

Usage (from the repo root; run_pnr.sh --a2 writes):
    rtl/pnr/attest.py                   write rtl/pnr/a2/antifuse_digital_top.attest.json
    rtl/pnr/attest.py --check [DIR]     the committed attestation of DIR (default rtl/pnr/a2;
                                        rtl/pnr for the pre-A2 route) equals a fresh derivation
"""
import hashlib
import json
import sys
from pathlib import Path

TOP = "antifuse_digital_top"
GRADED = "rtl/pnr/a2"
# build directory -> how the summary names the route
ROUTES = {GRADED: "post-A2 routed GDS (N=32)", "rtl/pnr": "routed GDS (N=32)"}


def derive(root: Path, build: str) -> dict:
    """The envelope the committed P&R report and routed GDS of `build` support."""
    report = json.loads((root / build / f"{TOP}.pnr.report.json").read_text())
    gds = f"{build}/{TOP}.gds"
    digest = "sha256:" + hashlib.sha256((root / gds).read_bytes()).hexdigest()
    power = report["power"]
    placed = power.get("placed") or {}
    ok = (
        report["status"] == "ok"
        and report["stage_reached"] == "route"
        and power["pdn"] is True
        and power.get("tapcell_master")
        and placed.get("status") == "complete"
        and placed.get("tapcells", 0) > 0
    )
    return {
        "schema_version": 1,
        "kind": "generic",
        "t1_item": 2,
        "status": "pass" if ok else "fail",
        "source": f"{build}/{TOP}.pnr.report.json",
        "summary": (
            f"{TOP} {ROUTES[build]} from klt place-and-route: "
            f"stage_reached={report['stage_reached']}, power.pdn={power['pdn']}, "
            f"tapcell_master={power.get('tapcell_master')}, "
            f"tapcells={placed.get('tapcells')}, "
            f"route_drc_violation_count={report['route_drc_violation_count']}. "
            "Evidence of reproducible P&R only; not DRC, LVS or timing sign-off."
        ),
        "provenance": {
            "klt_version": report["provenance"]["klt_version"],
            "input": {
                "path": {"path": gds, "scope": "repo"},
                "content_hash": digest,
                "role": "layout",
            },
        },
    }


def main(argv: list[str], root: Path = Path(".")) -> int:
    check = argv[:1] == ["--check"]
    rest = argv[1:] if check else argv
    build = rest[0].rstrip("/") if check and rest else GRADED
    if len(rest) > (1 if check else 0) or build not in ROUTES:
        print(f"usage: {sys.argv[0]} [--check [{'|'.join(ROUTES)}]]", file=sys.stderr)
        return 2
    path = root / build / f"{TOP}.attest.json"
    text = json.dumps(derive(root, build), indent=2) + "\n"
    if not check:
        path.write_text(text)
        return 0
    if path.read_text() != text:
        print(f"attest.py: {path} differs from the attestation its P&R report "
              "and routed GDS derive", file=sys.stderr)
        return 1
    print(f"attest.py: {path} ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
