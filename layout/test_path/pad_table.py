#!/usr/bin/env python3
"""The bit-line test path's pad table for the standalone quarter-slot frame (issue #781).

    python3 -I layout/test_path/pad_table.py            write layout/test_path/pad_table.json
    python3 -I layout/test_path/pad_table.py --check    fail if the committed table differs

The standalone frame (56 positions: 48 signal I/O and 8 power) is the host
reference of spec/run3-test-chip-floorplan.md. The nine-bit demo's baseline
takes 18 of them (layout/demo_top/pad_table.json: four dedicated pads and
fourteen host-shared). This table adds the eleven positions the direct
resistance measurement needs, so the die is complete without an on-die
converter: the force, sense and guard pads of the low-leakage pair, the
selectable normally-protected pads, and one static enable per switch. Which
physical position each takes is the assembly's (issue #211); a bare site
carries bond metal and a passivation opening and no pad cell.

stdlib only.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TABLE = HERE / "pad_table.json"

#: (id, signal, direction, slot type, protection, block pin, note). `BGRD`
#: has no block pin: the guard is a bench-driven neighbour, not a connection.
PADS = (
    ("TP01", "BLT", "analog (bench sources and senses)", "bare site", "none: bond metal and passivation opening only",
     "BTF", "Low-leakage force pad. The bench source-meter forces the read or calibration voltage here and reads "
     "the current through the force switch MTSW. Fragile in handling: keep shorted to BGRD when not bonded."),
    ("TP02", "BGRD", "analog (bench drives)", "bare site", "none: bond metal and passivation opening only",
     None, "Guard pad, the neighbour of BLT. The bench drives it to the force potential so surface leakage is "
     "collected before it reaches BLT; it has no on-die connection. BLT's other neighbour is BLP, which the bench "
     "holds at the same potential while BLT is in use."),
    ("TP03", "BLS", "analog (bench senses)", "analog site", "standard: the pad library's analog cell, with its clamps",
     "BTS", "Sense pad. A high-impedance voltmeter reads the bit-line node voltage here through the sense switch "
     "MNSW; the pad cell's own leakage is in the path, so it is used for programmed-cell readings only."),
    ("TP04", "BLP", "analog (bench sources and senses)", "analog site",
     "standard: the pad library's analog cell, with its clamps", "BTP",
     "The normally-protected alternative to BLT on the same force node, behind the protected-pad switch MPSW: "
     "the robust route when a protected pad can be used."),
    ("TP05", "TS_EN", "input (bench drives)", "input-only site", "standard input pad cell", "TS_EN",
     "Force-switch enable, static. On-die it is ANDed with NOT PROG_EN, so a program pulse turns the switch off "
     "whatever the bench holds here."),
    ("TP06", "SN_EN", "input (bench drives)", "input-only site", "standard input pad cell", "SN_EN",
     "Sense-switch enable, static; separately controlled so the sense pad's leakage can be left off an "
     "intact-cell reading."),
    ("TP07", "PT_EN", "input (bench drives)", "input-only site", "standard input pad cell", "PT_EN",
     "Protected-pad switch enable, static: selects BLP instead of the bare force pad."),
    ("TP08", "CS_EN", "input (bench drives)", "input-only site", "standard input pad cell", "CS_EN",
     "Calibration short: the force switch and a second switch in series to VSS, the rung that gives the "
     "switch-and-route term."),
    ("TP09", "C1_EN", "input (bench drives)", "bidirectional site", "standard pad cell, driver disabled", "C1_EN",
     "Calibration rung 1 enable: a 2 x 4 um ppolyf_u_2k_6p0 body, nominal 4 kohm. The frame has six input-only "
     "sites and this is the seventh enable."),
    ("TP10", "C2_EN", "input (bench drives)", "input-only site", "standard input pad cell", "C2_EN",
     "Calibration rung 2 enable: 2 x 10 um, nominal 10 kohm."),
    ("TP11", "C3_EN", "input (bench drives)", "input-only site", "standard input pad cell", "C3_EN",
     "Calibration rung 3 enable: 2 x 100 um, nominal 100 kohm."),
)

FRAME = {"reference": "spec/run3-test-chip-floorplan.md, the standard quarter slot",
         "positions": 56, "signal_sites": 48, "power_sites": 8,
         "site_types": {"bidirectional": 38, "input-only": 6, "analog": 4}}
BASELINE = {"source": "layout/demo_top/pad_table.json, the nine-bit demo's four-pad baseline",
            "dedicated": 4, "host_shared": 14}
ADC_SITE = {"for": "the sibling canary gf180-current-adc, if that block is ready",
            "node": "BTS, the sense node, through a second sense switch or the same one",
            "status": "reserved core site; the die is complete without it"}


def table() -> dict:
    sites: dict[str, int] = {}
    for _pid, _signal, _direction, slot, *_rest in PADS:
        sites[slot] = sites.get(slot, 0) + 1
    used = BASELINE["dedicated"] + BASELINE["host_shared"]
    return {
        "schema": "run3-test-path-pad-table/1",
        "source_record": "spec/run3-test-path-decision.md",
        "frame": FRAME,
        "baseline": BASELINE,
        "pads": [{"pad": pid, "signal": signal, "direction": direction, "slot_type": slot,
                  "protection": protection, "block_pin": pin, "note": note}
                 for pid, signal, direction, slot, protection, pin, note in PADS],
        "totals": {"pads": len(PADS), "by_slot_type": sites, "baseline_positions": used,
                   "positions_used": used + len(PADS), "positions_free": FRAME["positions"] - used - len(PADS),
                   "unprotected_sites": sum(p[3] == "bare site" for p in PADS)},
        "reserved_core_site": ADC_SITE,
    }


def emit() -> str:
    return json.dumps(table(), indent=2) + "\n"


def markdown() -> str:
    out = ["| Pad | Signal | Direction | Site | Protection | Block pin | Note |", "|---|---|---|---|---|---|---|"]
    for pid, signal, direction, slot, protection, pin, note in PADS:
        out.append(f"| {pid} | `{signal}` | {direction} | {slot} | {protection} | "
                   f"{'`' + pin + '`' if pin else 'none'} | {note} |")
    return "\n".join(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="diff against the committed table; write nothing")
    args = ap.parse_args()
    if args.check:
        if not TABLE.is_file() or TABLE.read_text() != emit():
            print(f"DRIFT: {TABLE.relative_to(ROOT)} differs from a fresh generation", file=sys.stderr)
            return 1
        print(f"ok: {TABLE.relative_to(ROOT)} reproduces exactly")
        return 0
    TABLE.write_text(emit())
    print(f"wrote: {TABLE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
