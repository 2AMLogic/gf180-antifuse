# /// script
# dependencies = ["klayout==0.30.13"]
# ///
"""Run the two physical well-tap faults for rtl/pnr/run_lvs.sh --fault-controls."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from klayout import db


def rewire_taps(layout, pin):
    """Move one tap finger onto the other rail in every filltie and endcap."""

    def box(x1, y1, x2, y2):
        return db.Region(db.DBox(x1, y1, x2, y2).to_itype(layout.dbu))

    # Metal1 dimensions in microns, in the tap master's local coordinates.
    # Cut the finger between its outermost contact and its own rail. Join
    # the two fingers below the n-well contacts and above the substrate taps.
    low, high = (3.50, 3.60) if pin == "VNW" else (0.31, 0.39)
    cut = box(0, low, 1.12, high)
    bridge = box(0.50, 1.00, 0.60, 2.00)
    for name in ("filltie", "endcap"):
        cell = layout.cell("gf180mcu_fd_sc_mcu7t5v0__" + name)
        metal = cell.shapes(layout.layer(34, 0))
        rewired = (db.Region(metal) - cut) + bridge
        metal.clear()
        metal.insert(rewired.merged())


def check_fault(request_path, launcher, directory, pin, expected, wrong):
    request = json.loads(request_path.read_text())
    layout = db.Layout()
    layout.read(str(request_path.parent / request["layout"]["file"]))
    rewire_taps(layout, pin)
    fault = directory / f"{pin}.gds"
    layout.write(str(fault))
    request["layout"]["file"] = str(fault)
    request["reference"]["netlist"] = str(
        request_path.parent / request["reference"]["netlist"]
    )
    replay = directory / f"{pin}.json"
    replay.write_text(json.dumps(request))
    result = subprocess.run(
        [*launcher, "lvs", str(replay), "--format", "json"],
        check=True,
        stdout=subprocess.PIPE,
    )
    report = json.loads(result.stdout)
    power = report["power_connectivity"]
    findings = [
        (f["pin"], f["expected_net"], [g["net"] for g in f["nets"]])
        for f in power["findings"]
    ]
    if (
        report["status"] != "match"
        or power["status"] != "mismatch"
        or power["unchecked_expected_pins"] != []
        or findings != [(pin, expected, [wrong])]
    ):
        raise SystemExit(
            f"{pin} control failed: signal={report['status']}, power={power}"
        )
    print(f"{pin}: power mismatch, expected {expected}, found {wrong}")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as scratch:
        for control in [("VNW", "VDD", "VSS"), ("VPW", "VSS", "VDD")]:
            check_fault(
                Path(sys.argv[1]).resolve(), sys.argv[2:], Path(scratch), *control
            )
