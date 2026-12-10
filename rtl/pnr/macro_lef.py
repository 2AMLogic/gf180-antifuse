#!/usr/bin/env python3
"""Write the hard-macro LEF of a routed antifuse_digital_top build (issue #820).

The P&R flow emits no abstract of the routed block. This writes the
`klt socket/1` descriptor the routed DEF's PINS describe -- one entry per pin
rectangle, so a supply pin spread over several stripes gets a PORT on each;
direction from the routed Verilog's ports, use from the name -- and runs
`klt lef-abstract` on the routed GDS, so each PORT carries drawn metal and the
OBS is one shape per routing layer around them. A pin rectangle where the tool
found no metal to draw (synthesized geometry) fails the run.

Usage, from the repo root (rtl/pnr/run_pnr.sh does this after a route):

    KLT_CMD="<klt launcher>" python3 -I rtl/pnr/macro_lef.py <build dir>

Writes <build dir>/antifuse_digital_top.lef.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

TOP = "antifuse_digital_top"
# gf180mcuD libs.tech/klayout/tech/gf180mcu.map: each Metal's PIN label datatype
# is 10 over its conductor (datatype 0).
METAL = {"Metal1": 34, "Metal2": 36, "Metal3": 42, "Metal4": 46, "Metal5": 81}
POWER_USE = {"VDD": "POWER", "VSS": "GROUND"}
# lef-abstract gained --obs-mode (klayout-tools #4283) after 0.8.0 and merged
# same-name pins[] entries into one PIN with a PORT each only in 0.10.0 (0.9.2
# wrote a second PIN VDD and failed its own self-check); 0.10.0 is the release
# run_lvs.sh pins, under CI's KLayout wheel.
KLT = os.environ.get("KLT_CMD", "uvx --with klayout==0.30.13 --from klayout-tools==0.10.0 klt")


def parse_def(text: str) -> tuple[dict[str, list[tuple[str, tuple[float, ...]]]], dict[str, float]]:
    """Pin name -> [(layer, absolute rectangle in um)], and the DIEAREA in um."""
    units = re.search(r"^UNITS DISTANCE MICRONS (\d+)\s*;", text, re.M)
    die = re.search(r"^DIEAREA\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*;",
                    text, re.M)
    if not units or not die:
        sys.exit("macro_lef.py: the routed DEF has no UNITS or DIEAREA statement")
    units = int(units[1])
    outline = {k: int(v) / units for k, v in zip(("x0", "y0", "x1", "y1"), die.groups())}
    section = re.search(r"^PINS \d+ ;(.*?)^END PINS", text, re.M | re.S)
    pins: dict[str, list[tuple[str, tuple[float, ...]]]] = {}
    for m in re.finditer(r"^\s*-\s+(\S+)\s+\+\s+NET\s+(.*?;)[ \t]*$", section[1] if section else "",
                         re.M | re.S):
        body = m[2]
        placed = re.search(r"\+\s+(?:PLACED|FIXED)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)", body)
        px, py = (int(placed[1]), int(placed[2])) if placed else (0, 0)
        rects = []
        for layer in re.finditer(r"LAYER\s+(\w+)\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)", body):
            x1, y1, x2, y2 = (int(v) for v in layer.groups()[1:])
            rects.append((layer[1], ((x1 + px) / units, (y1 + py) / units,
                                     (x2 + px) / units, (y2 + py) / units)))
        pins.setdefault(m[1], []).extend(rects)
    return pins, outline


def port_directions(verilog_text: str) -> dict[str, str]:
    """Bit name -> INPUT/OUTPUT for every port of the routed Verilog module."""
    directions: dict[str, str] = {}
    for kind, hi, lo, name in (m.groups() for m in re.finditer(
            r"^\s*(input|output)\s+(?:wire\s+|reg\s+)?(?:\[(\d+):(\d+)\]\s+)?(\w+)\s*;",
            verilog_text, re.M)):
        bits = [name] if hi is None else [f"{name}[{b}]" for b in range(int(lo), int(hi) + 1)]
        directions.update({bit: kind.upper() for bit in bits})
    return directions


def socket_descriptor(report: dict, def_text: str, verilog_text: str) -> dict:
    if report.get("status") != "ok":
        sys.exit(f"macro_lef.py: the place-and-route report status is {report.get('status')!r}")
    rects, outline = parse_def(def_text)
    ports = port_directions(verilog_text)
    pins = []
    for name, shapes in rects.items():
        if name in POWER_USE:
            direction, use = "INOUT", POWER_USE[name]
        elif name in ports:
            direction, use = ports[name], "SIGNAL"
        else:
            sys.exit(f"macro_lef.py: DEF pin {name} is neither a port of the routed "
                     "Verilog nor a supply net")
        for layer, (x1, y1, x2, y2) in shapes:
            if layer not in METAL:
                sys.exit(f"macro_lef.py: pin {name} is on {layer}, not a gf180mcu metal")
            number = METAL[layer]
            pins.append({"name": name, "layer": [number, 10], "metal_layer": [number, 0],
                         "x": round((x1 + x2) / 2, 4), "y": round((y1 + y2) / 2, 4),
                         "direction": direction, "use": use})
    if not pins:
        sys.exit("macro_lef.py: the routed DEF declares no pins")
    return {"schema": "klt.socket/1", "name": TOP, "outline": outline, "pins": pins}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: macro_lef.py <build dir>   (KLT_CMD overrides the klt launcher)",
              file=sys.stderr)
        return 2
    build = Path(argv[0])
    report = json.loads((build / f"{TOP}.pnr.report.json").read_text())
    socket = socket_descriptor(report,
                               (build / f"{TOP}.def").read_text(),
                               (build / f"{TOP}_routed.v").read_text())
    lef = build / f"{TOP}.lef"
    klt = shlex.split(KLT)
    with tempfile.TemporaryDirectory() as tmp:
        descriptor = Path(tmp) / f"{TOP}.socket.json"
        descriptor.write_text(json.dumps(socket, indent=2) + "\n")
        run = subprocess.run(
            [*klt, "lef-abstract", str(build / f"{TOP}.gds"), "--socket", str(descriptor),
             "--macro-name", TOP, "--cell-library", "gf180mcu_fd_sc_mcu7t5v0",
             "--pdk", "gf180mcuD", "--obs-mode", "coarse", "--require-power-pins",
             "-o", str(lef), "--format", "json"],
            capture_output=True, text=True)
    if run.returncode != 0:
        lef.unlink(missing_ok=True)
        sys.stderr.write(run.stderr)
        return run.returncode or 1
    synthesized = [p["name"] for p in json.loads(run.stdout)["pins"]
                   if p.get("geometry_source") != "drawn"]
    if synthesized:
        lef.unlink(missing_ok=True)
        sys.exit("macro_lef.py: no drawn metal at the declared position of "
                 + ", ".join(synthesized) + " (synthesized geometry)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
