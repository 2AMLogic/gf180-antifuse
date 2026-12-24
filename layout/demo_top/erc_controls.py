# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Negative controls for the demo_top supply and well-tie ERC (issue #778).

Each control copies the committed ``demo_top.gds`` and ``supplies.json`` to a
scratch directory, applies one fault to the stream, and replays the committed
``klt erc`` command (``--top demo_top --pdk gf180mcu --deck gf180mcu``) on
the faulted stream with the klt release pinned in this header. A control
passes when the report gains exactly the expected ``erc.missing_tie``
findings and nothing else: every declared supply keeps one island and no
tie is skipped.

``cut_guard_strap``
    Removes the guard ring's via stack at (105, 88.5) um and its Metal5
    stub, the one join between the ring's Metal1 and the analog return. The
    four asserted ring edges must each lose their ``VSS_ANALOG`` tie.
``open_vpp_taps``
    Opens every N+ body contact of the three ``legs_nwell_vpp`` wells.
``open_vdd_row_taps``
    Opens every N+ body contact of the topmost digital N-well row.

The summary is ``erc_controls.json``: per control the fault, the scratch
stream's SHA-256, the exit code, the island counts, the findings and the
findings the fault was built to produce. ``--check`` replays the controls and
compares them with the committed summary. Use ``--check --only NAME`` to
replay one control.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
GDS = HERE / "demo_top.gds"
SPEC = HERE / "supplies.json"
OUTPUT = HERE / "erc_controls.json"
KLT = Path(sys.executable).with_name("klt")
ERC = ["erc", "demo_top.gds", "supplies.json", "--top", "demo_top",
       "--pdk", "gf180mcu", "--deck", "gf180mcu", "--format", "json"]
NWELL, DNWELL, DUALGATE, COMP, NPLUS, CONTACT = (21, 0), (12, 0), (55, 0), (22, 0), (32, 0), (33, 0)
GUARD_TIE, VPP_TIE, VDD_TIE = "psub_guard_ring_vss_analog", "legs_nwell_vpp", "digital_nwell_vdd"
PAD_TABLE = HERE / "pad_table.json"
STRAP_LAYERS = ((35, 0), (36, 0), (38, 0), (40, 0), (41, 0), (42, 0), (46, 0), (81, 0))
STRAP_SHAPES = 9
VPP_WELLS, DIGITAL_ROWS = 3, 32
FINDING_KEYS = ("rule", "net", "layer", "bbox", "description")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def merged(layout, top, layer) -> object:
    from klayout import db

    return db.Region(top.begin_shapes_rec(layout.layer(*layer))).merged()


def um_box(layout, um: list[float]) -> object:
    from klayout import db

    return db.Box(*[round(v / layout.dbu) for v in um])


def missing_tie(net: str, tie: str, box) -> dict:
    return {"rule": "erc.missing_tie", "net": net, "layer": tie,
            "bbox": {key: getattr(box, key) for key in ("left", "bottom", "right", "top")}}


def declared_tie(spec: dict, name: str) -> dict:
    return next(tie for tie in spec["ties"] if tie["name"] == name)


def legs_box(spec: dict) -> list:
    """The legs' asserted footprint: the first region the spec ties to the analog return."""
    return declared_tie(spec, "psub_analog_blocks_vss_analog")["well_boxes"][0]


def strap_cut(spec: dict) -> list:
    """A box around the strap column: from inside the analog return's Metal5 run (the pad
    table's ``digital_isolation.strap_um``) up through the ring's south edge, the first
    asserted stripe."""
    strap_x, return_y = json.loads(PAD_TABLE.read_text())["digital_isolation"]["strap_um"]
    _, _, _, y1 = declared_tie(spec, GUARD_TIE)["well_boxes"][0]
    return [strap_x - 0.5, return_y - 0.25, strap_x + 0.5, y1 + 0.2]


def nwell_classes(layout, top, legs_box_um: list) -> tuple[list, list]:
    """The digital N-well rows (Nwell shapes touching DNWELL) and the spec's VPP class (Nwell
    shapes inside the legs footprint, outside DNWELL, touching Dualgate), as merged polygons."""
    from klayout import db

    dnwell, dualgate = merged(layout, top, DNWELL), merged(layout, top, DUALGATE)
    legs = db.Region(um_box(layout, legs_box_um))
    vpp, digital = [], []
    for polygon in merged(layout, top, NWELL).each():
        shape = db.Region(polygon)
        if not shape.interacting(dnwell).is_empty():
            digital.append(polygon)
        elif not shape.interacting(legs).is_empty() and not shape.interacting(dualgate).is_empty():
            vpp.append(polygon)
    if len(vpp) != VPP_WELLS or len(digital) != DIGITAL_ROWS:
        raise SystemExit(f"expected {VPP_WELLS} VPP wells and {DIGITAL_ROWS} digital N-well rows, "
                         f"found {len(vpp)} and {len(digital)}")
    return vpp, digital


def cut_guard_strap(layout, spec) -> tuple[str, list[dict]]:
    from klayout import db

    tie = declared_tie(spec, GUARD_TIE)
    expected = [missing_tie(tie["net"], tie["name"], um_box(layout, box)) for box in tie["well_boxes"]]
    strap_cut_um = strap_cut(spec)
    cut = db.Region(um_box(layout, strap_cut_um))
    top = layout.top_cell()
    removed = 0
    for layer in STRAP_LAYERS:
        shapes = top.shapes(layout.layer(*layer))
        doomed = [shape for shape in shapes.each() if not db.Region(shape.bbox()).inside(cut).is_empty()]
        removed += len(doomed)
        for shape in doomed:
            shape.delete()
    if removed != STRAP_SHAPES:
        raise SystemExit(f"strap cut removed {removed} shapes, expected the {STRAP_SHAPES} of the via stack and stub")
    layers = ", ".join(f"{layer}/{purpose}" for layer, purpose in STRAP_LAYERS)
    return f"top-cell shapes on {layers} inside {strap_cut_um} um", expected


def open_taps(layout, spec, tie_name: str, wells: list, what: str) -> tuple[str, list[dict]]:
    """Erase every contact cut inside the N+ diffusion of ``wells``; the surviving cuts move to the top cell."""
    from klayout import db

    top = layout.top_cell()
    tie = declared_tie(spec, tie_name)
    nplus = merged(layout, top, COMP) & merged(layout, top, NPLUS)
    contacts = merged(layout, top, CONTACT)
    opens = db.Region()
    for polygon in wells:
        opens += contacts.inside(nplus & db.Region(polygon))
    if opens.is_empty():
        raise SystemExit(f"no body contact found to open in {what}")
    for cell in layout.each_cell():
        cell.shapes(layout.layer(*CONTACT)).clear()
    top.shapes(layout.layer(*CONTACT)).insert(contacts - opens)
    fault = f"{opens.count()} Contact 33/0 cuts opened inside {what}; the surviving cuts moved to the top cell"
    return fault, [missing_tie(tie["net"], tie["name"], polygon.bbox()) for polygon in wells]


def open_vpp_taps(layout, spec) -> tuple[str, list[dict]]:
    vpp, _ = nwell_classes(layout, layout.top_cell(), legs_box(spec))
    return open_taps(layout, spec, VPP_TIE, vpp, "the three legs_nwell_vpp wells")


def open_vdd_row_taps(layout, spec) -> tuple[str, list[dict]]:
    _, digital = nwell_classes(layout, layout.top_cell(), legs_box(spec))
    row = max(digital, key=lambda polygon: polygon.bbox().top)
    return open_taps(layout, spec, VDD_TIE, [row], "the topmost digital N-well row")


CONTROLS = {"cut_guard_strap": cut_guard_strap, "open_vpp_taps": open_vpp_taps,
            "open_vdd_row_taps": open_vdd_row_taps}


def run(klt: list[str], controls: list[str], work: Path) -> dict:
    from klayout import db

    save_opts = db.SaveLayoutOptions()
    save_opts.gds2_write_timestamps = False
    spec = json.loads(SPEC.read_text())
    summary = {
        "schema": "demo-top-erc-controls/1",
        "source_gds_sha256": sha256(GDS),
        "spec_sha256": sha256(SPEC),
        "command": ERC,
        "controls": {},
    }
    for name in controls:
        control_dir = work / name
        control_dir.mkdir()
        scratch = control_dir / "demo_top.gds"
        shutil.copy(GDS, scratch)
        shutil.copy(SPEC, control_dir / "supplies.json")
        layout = db.Layout()
        layout.read(str(scratch))
        fault, expected = CONTROLS[name](layout, spec)
        layout.write(str(scratch), save_opts)
        proc = subprocess.run(klt + ERC, cwd=control_dir, check=False, capture_output=True, text=True)
        if proc.returncode not in (3, 4):
            raise SystemExit(f"{name}: klt erc exited {proc.returncode}:\n{proc.stdout[-2000:]}{proc.stderr[-2000:]}")
        report = json.loads(proc.stdout)
        summary["controls"][name] = {
            "fault": fault,
            "scratch_gds_sha256": sha256(scratch),
            "exit_code": proc.returncode,
            "erc_status": report["erc_status"],
            "nets": {net["name"]: net["matched_islands"] for net in report["nets"]},
            "skipped": report["erc_coverage"]["skipped"],
            "findings": [{key: finding.get(key) for key in FINDING_KEYS} for finding in report["erc_findings"]],
            "expected": expected,
        }
    return summary


def undetected(control: dict) -> str | None:
    """Why ``control`` did not gain exactly the findings its fault was built to produce, else ``None``."""
    if (control["exit_code"], control["erc_status"]) != (3, "violations"):
        return f"expected exit 3 with erc_status 'violations', got exit {control['exit_code']} and {control['erc_status']!r}"
    found = [{key: finding[key] for key in ("rule", "net", "layer", "bbox")} for finding in control["findings"]]
    if sorted(map(json.dumps, found)) != sorted(map(json.dumps, control["expected"])):
        return f"expected the findings {control['expected']}, found {found}"
    if control["skipped"] or len(control["nets"]) != len(declared_supplies()) or set(control["nets"].values()) != {1}:
        return f"a declared supply is not one labelled island or a tie was skipped: {control['nets']} {control['skipped']}"
    return None


def declared_supplies() -> list[str]:
    return [net["name"] for net in json.loads(SPEC.read_text())["nets"]]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="replay and compare with erc_controls.json")
    parser.add_argument("--only", choices=sorted(CONTROLS), help="check one control (requires --check)")
    args = parser.parse_args(argv)
    if args.only and not args.check:
        parser.error("--only requires --check; regeneration writes the complete set of controls")
    controls = [args.only] if args.only else list(CONTROLS)
    with tempfile.TemporaryDirectory() as tmp:
        summary = run([str(KLT)], controls, Path(tmp))
    for name in controls:
        problem = undetected(summary["controls"][name])
        if problem:
            print(f"demo_top: {name}: {problem}", file=sys.stderr)
            return 1
    if args.check:
        committed = json.loads(OUTPUT.read_text())
        top_fields = ("source_gds_sha256", "spec_sha256", "command")
        if {field: committed[field] for field in top_fields} != {field: summary[field] for field in top_fields}:
            print("demo_top: control input hashes or command differ from erc_controls.json", file=sys.stderr)
            return 1
        for name in controls:
            if committed["controls"][name] != summary["controls"][name]:
                print(f"demo_top: control {name} differs from the committed summary", file=sys.stderr)
                return 1
        print(f"demo_top: {', '.join(controls)} control(s) reproduce erc_controls.json")
        return 0
    OUTPUT.write_text(json.dumps(summary, indent=2) + "\n")
    print(f"demo_top: wrote erc_controls.json ({', '.join(controls)})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
