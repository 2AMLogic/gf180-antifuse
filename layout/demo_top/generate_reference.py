"""Generate the intended demo netlist from routed Verilog, DEF and the block schematics.

Writes ``demo_top`` (the complete intended circuit) and the two mixed-level tops
the intended-top LVS pair compares (``domain_tops``).
"""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from demo_floorplan import BOUNDARY, PLACED_GDS, TOP  # noqa: E402

N3 = HERE.parents[1] / "rtl/pnr/n3"
LIB = "gf180mcu_fd_sc_mcu7t5v0"
DIGITAL = "antifuse_digital_top"


def digital_reference():
    """Elaborate the routed gates and bind each pin in the foundry SPICE order."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [
                "yosys",
                "-Q",
                "-q",
                "-p",
                f'read_verilog "{N3}/{DIGITAL}_routed.v"; write_json gates.json',
            ],
            cwd=tmp,
            check=True,
        )
        module = json.loads((Path(tmp) / "gates.json").read_text())["modules"][DIGITAL]

    # DEF wildcard pin bindings also tie body terminals inside each library cell.
    def_text = (N3 / f"{DIGITAL}.def").read_text()
    section = re.search(
        r"^SPECIALNETS \d+ ;(.*?)^END SPECIALNETS", def_text, re.MULTILINE | re.DOTALL
    )
    if not section:
        raise ValueError("N=3 DEF has no SPECIALNETS section")
    rails = {}
    for rail in ("VDD", "VSS"):
        match = re.search(
            rf"- {rail} \( PIN {rail} \) ((?:\( \* \w+ \) )+)\+ USE", section[1]
        )
        if not match:
            raise ValueError(f"No wildcard pin binding for {rail} in the N=3 DEF")
        for pin in re.findall(r"\( \* (\w+) \)", match[1]):
            rails[pin] = rail
    if rails != {"VDD": "VDD", "VNW": "VDD", "VSS": "VSS", "VPW": "VSS"}:
        raise ValueError(f"Unexpected N=3 pin bindings: {rails}")

    pdk = Path(os.environ["PDK_ROOT"]) / "gf180mcuD/libs.ref" / LIB / "spice"
    library = (pdk / f"{LIB}.spice").read_text()
    cells = {
        m[1]: m[0]
        for m in re.finditer(
            r"^\.SUBCKT (\S+) [^\n]+\n[\s\S]*?^\.ENDS\b[^\n]*", library, re.MULTILINE
        )
    }
    # Preserve the library copyright and license with the definitions used.
    lines = [library[: library.index(".SUBCKT")].rstrip()]
    used = sorted({inst["type"] for inst in module["cells"].values()})
    lines.extend(cells[master] for master in used)

    port_bits = {}
    for name, port in module["ports"].items():
        for i, bit in enumerate(port["bits"]):
            port_bits[bit] = name if len(port["bits"]) == 1 else f"{name}[{i}]"
    pins = [*port_bits.values(), "VDD", "VSS"]
    lines.append(" ".join([".subckt", DIGITAL, *pins]))
    for idx, (name, inst) in enumerate(module["cells"].items()):
        signals = {}
        for pin, (bit,) in inst["connections"].items():
            signals[pin] = port_bits.get(bit, f"net_{bit}")
        master = inst["type"]
        order = cells[master].splitlines()[0].split()[2:]
        if signals.keys() - set(order):
            raise ValueError(
                f"Unknown {master} pins on {name}: {signals.keys() - set(order)}"
            )
        # The routed clock-load cells have deliberately unconnected outputs.
        missing = set(order) - rails.keys() - signals.keys()
        if missing and not (name.startswith("clkload") and missing == {"ZN"}):
            raise ValueError(f"Missing {name} connections: {missing}")
        connections = [
            rails.get(pin) or signals.get(pin) or f"nc_{idx}_{pin}" for pin in order
        ]
        lines.append(" ".join([f"X{name}", *connections, master]))
    lines.append(".ends")
    return lines, pins


def generate():
    lines, pins = digital_reference()
    blocks = {}
    for block, subckt in (("legs", "demo_legs"), ("array_3x3", "array_3x3")):
        text = (HERE.parent / subckt / "reference.spice").read_text().rstrip()
        blocks[block] = re.search(rf"^\.subckt {subckt} (.+)$", text, re.MULTILINE)[1]
        lines.append(text)

    # Separate host-facing pins keep the undetermined analog supply bindings visible.
    names = [name for name, _, _ in BOUNDARY]
    instances = (
        ("digital_n3", " ".join(["XDIGITAL", *pins]) + " ", DIGITAL),
        ("legs", "XLEGS prog_en read_en LEG_VDD VSS_ANALOG BLG_I VPP VCLAMP IREF sense_in ", "demo_legs"),
        ("array_3x3", "XARRAY row_onehot[0] row_onehot[1] row_onehot[2] col_onehot[0] col_onehot[1] "
                      "col_onehot[2] BLG_I VSS_ANALOG VDDH_I VDDL VSS_ANALOG ", "array_3x3"),
    )
    lines.extend(
        [
            "* Intended demo boundary. The host connects its pad drivers and supplies here.",
            " ".join([".subckt", TOP, *names]),
            *(connections + callee for _, connections, callee in instances),
            ".ends",
        ]
    )
    lines.extend(domain_tops(names, pins, blocks, instances))
    return "\n".join(lines) + "\n"


def domain_tops(names, pins, blocks, instances):
    """The two mixed-level tops the intended-top LVS compares (issue #723).

    The deck's p-substrate is one global node: every substrate tie in the
    stream lands on it, so a flat extraction joins the digital ``VSS`` to the
    analog return through the common substrate and no flat compare can keep
    the sixteen-pin boundary. Each top therefore compares one domain at
    transistor level with the other domain's blocks as pin-only boxes, named
    as ``generate_demo_top.py`` instantiates them (``klt lvs`` pairs a box
    with its same-named reference circuit), so the substrate resolves within
    one domain as the separate returns intend. The digital supply boundary
    belongs to ``demo_top_digital``: in ``demo_top_analog`` the macro is a box
    with no devices on ``VDD``/``VSS``, and the legs' own ``VDD`` pin text
    would otherwise collide with ``declared_pins`` under ``rename_declared_pins``
    (2AMLogic/klayout-tools#8807).
    """
    boxes = {block: f"{block}__{Path(rel).stem}" for block, rel in PLACED_GDS.items()}
    box_pins = {**blocks, "digital_n3": " ".join(pins)}
    out = [
        "* Mixed-level tops for the intended-top LVS pair (issue #723): one substrate domain",
        "* at transistor level, the other domain's blocks as pin-only boxes named as",
        "* generate_demo_top.py instantiates them.",
    ]
    for block, box in boxes.items():
        out.extend([f".subckt {box} {box_pins[block]}", ".ends"])
    for top, boxed in ((f"{TOP}_digital", ("legs", "array_3x3")), (f"{TOP}_analog", ("digital_n3",))):
        declared = [n for n in names if not (top.endswith("_analog") and n in ("VDD", "VSS"))]
        out.append(" ".join([".subckt", top, *declared]))
        out.extend(connections + (boxes[block] if block in boxed else callee)
                   for block, connections, callee in instances)
        out.append(".ends")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = HERE / "reference.spice"
    data = generate().encode()
    if args.check:
        if data != output.read_bytes():
            raise SystemExit("reference.spice differs")
        print("reference.spice matches")
    else:
        output.write_bytes(data)
