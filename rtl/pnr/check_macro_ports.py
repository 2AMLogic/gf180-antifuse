#!/usr/bin/env python3
"""Check one routed antifuse_digital_top build for the A2 breakdown-detect port.

The CI-checkable half of issue #820's acceptance, over the committed macro LEF,
routed DEF, place-and-route report and routed Verilog:

  * `bd_detect` is an input in the LEF, the DEF and the routed netlist;
  * every DEF pin rectangle appears in that pin's LEF PORT on the same layer
    (the LEF may carry more drawn metal than the DEF's access rectangle);
  * the routed netlist connects `bd_detect` to the two-flop capture
    synchronizer of antifuse_spi_regs.v (`bd_1 <= bd_detect; bd_2 <= bd_1`):
    a flip-flop takes the port at D and a second flip-flop takes the first
    one's Q at D. Clock and reset nets are not compared: CTS and buffering
    give the two flops different leaf-clock and reset net names.

Usage, from the repo root, with the leading selectors run_pnr.sh takes:

    python3 -I rtl/pnr/check_macro_ports.py rtl/pnr [--n3] [--a2]

so `rtl/pnr` is the pre-A2 N = 32 route, `--a2` the post-A2 one under
`rtl/pnr/a2` and `--n3 --a2` the post-A2 N = 3 build under `rtl/pnr/n3/a2`.

Exit 0 when every check holds, 1 with one line per finding.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

TOP = "antifuse_digital_top"
PORT = "bd_detect"
LIB = "gf180mcu_fd_sc_mcu7t5v0__"
# One DEF database unit at 2000 units/um, with room for the LEF's fourth decimal.
TOL_UM = 0.0005 + 1e-6

Rect = tuple[float, float, float, float]


def parse_lef(text: str) -> dict[str, dict]:
    pins = {}
    for m in re.finditer(r"^\s*PIN\s+(\S+)\n(.*?)^\s*END\s+\1\s*$", text, re.M | re.S):
        body = m[2]
        rects: list[tuple[str, Rect]] = []
        for layer in re.finditer(r"LAYER\s+(\w+)\s*;((?:(?!\bLAYER\b|\bEND\b|\bPORT\b).)*)", body, re.S):
            for r in re.finditer(r"RECT\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s+(-?[\d.]+)\s*;", layer[2]):
                rects.append((layer[1], tuple(float(v) for v in r.groups())))
        pins[m[1]] = {
            "direction": (re.search(r"DIRECTION\s+(\w+)\s*;", body) or [None, None])[1],
            "rects": rects,
        }
    return pins


def parse_def(text: str) -> tuple[dict[str, dict], int]:
    units = int(re.search(r"^UNITS DISTANCE MICRONS (\d+)\s*;", text, re.M)[1])
    section = re.search(r"^PINS \d+ ;(.*?)^END PINS", text, re.M | re.S)
    pins: dict[str, dict] = {}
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
        pins[m[1]] = {
            "direction": (re.search(r"DIRECTION\s+(\w+)", body) or [None, None])[1],
            "rects": rects,
        }
    return pins, units


def parse_verilog(text: str) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    ports: dict[str, str] = {}
    for kind, hi, lo, name in (m.groups() for m in re.finditer(
            r"^\s*(input|output)\s+(?:wire\s+|reg\s+)?(?:\[(\d+):(\d+)\]\s+)?(\w+)\s*;", text, re.M)):
        bits = [name] if hi is None else [f"{name}[{b}]" for b in range(int(lo), int(hi) + 1)]
        for bit in bits:
            ports[bit] = kind.upper()
    cells: dict[str, dict[str, str]] = {}
    for cell, instance, conns in (m.groups() for m in re.finditer(
            r"(gf180mcu_fd_sc_mcu7t5v0__\w+)\s+(\\[^\s()]+|[^\s\\()]+)\s*\((.*?)\)\s*;", text, re.S)):
        cells[instance] = {pin: net.strip() for pin, net in re.findall(r"\.(\w+)\(([^()]*)\)", conns)}
        cells[instance]["_cell"] = cell
    return ports, cells


def same_rect(a: Rect, b: Rect) -> bool:
    return all(abs(x - y) <= TOL_UM for x, y in zip(a, b))


def check(build: Path) -> list[str]:
    findings: list[str] = []
    texts: dict[str, str] = {}
    for suffix in (".lef", ".def", "_routed.v", ".pnr.report.json"):
        path = build / f"{TOP}{suffix}"
        if not path.is_file():
            findings.append(f"missing {path}")
        else:
            texts[suffix] = path.read_text()
    if findings:
        return findings

    lef = parse_lef(texts[".lef"])
    def_pins, _ = parse_def(texts[".def"])
    ports, cells = parse_verilog(texts["_routed.v"])
    report = json.loads(texts[".pnr.report.json"])
    print(f"{build}: checking {PORT} over {len(lef)} LEF pins, {len(def_pins)} DEF pins")

    directions = {
        "LEF": lef.get(PORT, {}).get("direction"),
        "DEF": def_pins.get(PORT, {}).get("direction"),
        "routed netlist": ports.get(PORT),
    }
    for view, d in directions.items():
        if d is None:
            findings.append(f"{view} declares no port {PORT}" if view == "routed netlist"
                            else f"{view} declares no PIN {PORT}")
        elif d != "INPUT":
            findings.append(f"routed netlist port {PORT} is {d.lower()}" if view == "routed netlist"
                            else f"{view} {'PIN' if view == 'LEF' else 'pin'} {PORT} DIRECTION is {d}, not INPUT")
    if not findings:
        print(f"{PORT}: input in LEF, DEF and routed netlist")

    mismatched = [name for name, pin in def_pins.items()
                  if not lef.get(name) or not all(
                      any(layer == ll and same_rect(rect, lr) for ll, lr in lef[name]["rects"])
                      for layer, rect in pin["rects"])]
    for name in mismatched:
        missing = [f"{layer} ({rect[0]:g}, {rect[1]:g})-({rect[2]:g}, {rect[3]:g})"
                   for layer, rect in def_pins[name]["rects"]
                   if not any(layer == ll and same_rect(rect, lr) for ll, lr in lef.get(name, {}).get("rects", []))]
        findings.append(f"LEF PORT for {name} lacks the DEF rectangle {'; '.join(missing)}")
    if not mismatched:
        print(f"LEF pin geometry agrees with the routed DEF for {len(def_pins)} pins")
    elif PORT not in mismatched:
        print(f"LEF pin geometry for {PORT} agrees with the routed DEF")

    edge = next((p for p in report.get("pins", []) if p.get("name") == PORT), None)
    if edge:
        print(f"{PORT}: {edge.get('edge')} edge, {edge.get('layer')}")

    flops = {i: c for i, c in cells.items() if c["_cell"].startswith(LIB + "dff")}
    first = [i for i, c in flops.items() if c.get("D") == PORT]
    if not first:
        findings.append(f"no flip-flop in the routed netlist takes {PORT} at D")
    chains = []
    for i in first:
        second = [j for j, c in flops.items() if c.get("D") == flops[i].get("Q")]
        if second:
            chains.append((i, second[0]))
        else:
            findings.append(f"the flip-flop {i} that takes {PORT} feeds no second flip-flop at D")
    if chains:
        print(f"{PORT} feeds a two-flop synchronizer: " + ", ".join(f"{a} -> {b}" for a, b in chains))
    return findings


def main(argv: list[str]) -> int:
    if not argv or argv[1:] not in ([], ["--n3"], ["--a2"], ["--n3", "--a2"]):
        print("usage: check_macro_ports.py rtl/pnr [--n3] [--a2]", file=sys.stderr)
        return 2
    build = Path(argv[0]).joinpath(*(selector[2:] for selector in argv[1:]))
    findings = check(build)
    for f in findings:
        print(f"FAIL: {f}")
    print("OK" if not findings else f"{len(findings)} finding(s)")
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
