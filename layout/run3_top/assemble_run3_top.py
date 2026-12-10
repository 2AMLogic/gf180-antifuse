#!/usr/bin/env python3
# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.10.0"]
# ///
"""Assemble the run3 test chip layout: run3_top.gds (issue #211, part of #203).

Reads two committed inputs beside this script:

  pad_table.json   the 48 logical pad slots (issue #275 artifact) -- the pad
                   ring is built from it, signal for signal;
  the instance table in generate_run3_top.py (imported) -- one placement per
  instance row; the geometry point awaiting direct-pad integration
  (``cell_candidate2_Amin_G2x``) is reported, not placed, and its five
  instances are excluded from the assembly and from the LVS reference.

Writes two committed artifacts next to this script:

  run3_top.gds               the assembled chip (top cell ``run3_top``):
                             quarter-slot outline, the 48-slot pad ring (plus
                             the template's 8 power pads), the 31 placed cell
                             instances, the HV pad routes (bare Metal5
                             pad-to-plate routes per the #210 record -- no pad
                             cell, no on-die protection structure), the C3
                             substrate tap, the MetalTop landing
                             patches, and the density fill (see the constant
                             blocks in ``floorplan.py`` / ``postprocess.py``
                             and README.md for the measured findings each
                             answers).
  lvs_reference_drawn.spice  the LVS reference for THIS assembly: the #275
                             netlist's per-geometry cell subcircuits for the
                             seven drawn cells and a top ``run3_top`` that
                             instantiates exactly the 31 placed instances over
                             the 40 connected ports. The five excluded
                             instances and their five private-plate ports are
                             named in the header, never silently dropped.

``--check`` byte-compares both against the committed files (sha256), like
``generate_run3_top.py``. Stdlib only; geometry is produced by calling ``klt
draw`` (pad ring + outline) and ``klt gen-compose`` (placement + routing), the
same verbs ``layout/bitcell_gen.py`` drives. Deterministic: two runs are
byte-identical.

Physical floorplan (``floorplan.py`` is the record; see README.md for the
prose): template is the quarter slot ``0p5x0p5_def_all`` read from the shuttle
template page (read 2026-11-18; page stamped "Generated: 24 Oct 2026 01:02
UTC", no revision number -- the date stamp is the revision identifier): die
1936 x 2531 um, core 1052 x 1647 um, 48 signal I/O (38 bidir / 6 input-only /
4 analog) + 8 power pads (4 DVDD + 4 DVSS). Bond pads are drawn bare on Metal5
(81/0) with a 60 um pad opening (37/0) enclosed 10 um (PAD.4 floor is 2 um):
the #210 record's bare-pad choice, at the template's pad footprint. The 36
private-plate (PL) pads carry the program voltage and are routed straight to
their instance's plate on Metal5; shared BL/WL, the C3 n-well tie (VBW_C3) and
the C1/C2 substrate tie (VSS_ANALOG) route on the lower metals so no two nets
share a plane where their paths would cross. Every leg is explicitly
waypointed and checked pairwise for keep-clear before the request is written;
``klt gen-compose`` re-checks spacing and reports per-leg ``routed`` /
``landed_on_block`` state, which this script asserts all-clear before writing
anything.

Usage:  assemble_run3_top.py            write both artifacts
        assemble_run3_top.py --check    byte-compare vs committed, write nothing

Requires ``klt`` on PATH. The committed artifacts are the ``klt 0.10.0`` stream
(compose_report.json ``provenance.klt_version``); ``--check`` stops under any
other release -- a development suffix included -- before composing anything.
Run it from the repository root under the recorded release:

    uvx --from klayout-tools==0.10.0 --with klayout==0.30.13 python -I layout/run3_top/assemble_run3_top.py --check

The PEP-723 header pins that release and KLayout (compose_report.json
``provenance.klt_reinstall_spec`` / ``provenance.klayout_version``), which is
how CI runs the check from the repository root, whatever ``klt`` the host has
on PATH:

    uv run --no-project --script layout/run3_top/assemble_run3_top.py --check

The evidence verbs (``klt drc`` / ``klt lvs`` / ``klt erc``) are run
separately; see README.md.

Module layout: this file is the CLI and compose driver; the geometry lives
in three sibling modules it imports and re-exports, so ``from
assemble_run3_top import PIN_OFFSET_UM`` (layout/array_core/route_matrix.py)
and the offline tests keep their entry point:

    floorplan.py    slot geometry, pad ring, pin/bundle tables, placement
    routing.py      net list and the pairwise keep-clear assertion
    postprocess.py  MetalTop landing patches (MT.1) and the density fill
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import generate_run3_top as gen  # noqa: E402  the shared instance table (#275)
from floorplan import (  # noqa: E402,F401  facade re-exports
    BUNDLE_NETS, BUNDLE_PAD_Y, BUNDLE_WIDTH_UM, BOTTOM_PAD_X,
    C3_TAP_BRANCH_LIFT_UM, COL_X_LEFT, COL_X_RIGHT, DIODE_COMP_UM,
    DIODE_CONTACT_UM, DIODE_ENC_UM, DIODE_M1_UM, DIE_H_UM, DIE_W_UM,
    GROUP_OF_NET, PAD_OPEN_UM, PAD_ROUTE_PORT_WIDTH_UM, PAD_SIDE_UM,
    PADRING_STRIPS, PENDING_ASSEMBLY, PIN_DIRECTION, PIN_LADDER_CLEAR_UM,
    PIN_OFFSET_UM, PL_ROUTE_WIDTH_UM, POWER_PAD_XS, POWER_PAD_Y,
    SIGNAL_PAD_PITCH, SIGNAL_PADS_PER_EDGE, SIGNAL_PAD_X_LEFT,
    SIGNAL_PAD_X_RIGHT, SIGNAL_PAD_Y0, SUBSTRATE_NET, SUBSTRATE_TRUNK_X,
    TAP_RISE_UM, TAP_TRUNK_OFFSET_UM, build_pads, build_placement,
    bundle_pad, c3_tap_branch, cell_block, instance_ports, pad_block,
    pad_centre, pad_port_direction, padring_block, padring_ports)
from postprocess import (  # noqa: E402,F401
    COMP_FILL_GAP_UM, COMP_FILL_SIZE_UM, COMP_FILL_SPACING_UM,
    COMP_FILL_TARGET_UM, FILL_COLUMN_BAND_UM, FILL_PAD_MARGIN_UM,
    FILL_SPACING_UM, METAL_FILL_GAP_UM, METAL_FILL_SIZE_UM,
    MT1_PATCH_HALF_W_UM, MT1_PATCH_OVERSHOOT_UM, NWELL_KEEPOUT_X_UM,
    POLY_GRID_PASS, POLY_GRID_PITCH_UM, POLY_GRID_SQUARE_UM,
    apply_mt1_fixup, fill_density, mt1_fixup_script, run_checked)
from routing import (  # noqa: E402,F401
    NEAR_PIN_FACING, PIN_X_JOIN_OFFSET_UM, build_connectivity,
    check_keep_clear)

PDK = "gf180mcuA"

ARTIFACTS = ("run3_top.gds", "lvs_reference_drawn.spice")


# --- request assembly -------------------------------------------------------
SUBSTRATE_FACING = 90  # the substrate strap descends into them from above


def compose_request(rows: list[dict], pads: list[dict],
                    workdir: Path) -> tuple[dict, Path]:
    blocks = []
    order = []
    origins = {}
    for strip_id, keep in PADRING_STRIPS.items():
        strip_pads = [pad for pad in pads if keep(pad)]
        pads_gds = workdir / f"{strip_id}.gds"
        draw_req = padring_block(strip_pads, strip_id)
        run_checked(["klt", "draw", "--params", json.dumps(draw_req),
                     "--cell-name", strip_id, "-o", str(pads_gds),
                     "--format", "json"], "klt draw")
        ports = padring_ports(strip_pads)
        blocks.append({"id": strip_id,
                       "cell": {"gds_path": str(pads_gds),
                                "cell_name": strip_id,
                                "ports": ports}})
        order.append(strip_id)
        origins[strip_id] = {"x": 0.0, "y": 0.0}
    nets, _, facing = build_connectivity(rows, pads)
    for row in rows:
        if row["placed"] and row["origin"][0] == COL_X_LEFT:
            facing[(row["name"], "VB")] = SUBSTRATE_FACING
    for row in rows:
        if not row["placed"]:
            continue
        blocks.append(cell_block(row, facing))
        order.append(row["name"])
        origins[row["name"]] = {"x": row["origin"][0], "y": row["origin"][1]}

    # The C3 substrate tap (see the constant block), tied to the substrate
    # net by the branch leg added in build_connectivity.
    br = c3_tap_branch(rows)
    tap_gds = workdir / "substrate_tap.gds"
    c, e = DIODE_COMP_UM / 2.0, DIODE_CONTACT_UM / 2.0
    half = DIODE_COMP_UM / 2.0 + DIODE_ENC_UM
    draw_req = {"shapes": [
        {"layer": [22, 0], "rect_um": [0.5 - c, 0.5 - c, 0.5 + c, 0.5 + c]},
        {"layer": [31, 0], "rect_um": [0.5 - half, 0.5 - half, 0.5 + half, 0.5 + half]},
        {"layer": [33, 0], "rect_um": [0.5 - e, 0.5 - e, 0.5 + e, 0.5 + e]},
        {"layer": [34, 0], "rect_um": [0.5 - DIODE_M1_UM / 2.0, 0.5 - DIODE_M1_UM / 2.0,
                                       0.5 + DIODE_M1_UM / 2.0, 0.5 + DIODE_M1_UM / 2.0]},
    ]}
    run_checked(["klt", "draw", "--params", json.dumps(draw_req),
                 "--cell-name", "substrate_tap", "-o", str(tap_gds),
                 "--format", "json"], "klt draw")
    blocks.append({"id": "substrate_tap_c3",
                   "cell": {"gds_path": str(tap_gds),
                            "cell_name": "substrate_tap",
                            "ports": [{"name": "B", "x_um": 0.5, "y_um": 0.5,
                                       "layer": {"layer": 34, "datatype": 0},
                                       "direction_deg": 90, "width_um": 0.42}]}})
    order.append("substrate_tap_c3")
    origins["substrate_tap_c3"] = {"x": round(br["tap_x"] - 0.5, 4),
                                   "y": round(br["tap_y"] - 0.5, 4)}

    out = workdir / "run3_top.gds"
    req = {
        "schema": "klt.gen_compose.request/1",
        "pdk": {"variant": PDK},
        "blocks": blocks,
        "placement": {"strategy": "explicit", "order": order,
                      "origins_um": origins},
        "connectivity": nets,
        "routing": {"layer_role": "top_metal", "width_um": PL_ROUTE_WIDTH_UM},
        "options": {"cell_name": "run3_top", "output": str(out)},
    }
    return req, out


def assert_composed(response_text: str, rows: list[dict],
                    req_json: dict) -> dict:
    """Read the compose response and abort unless every leg routed and landed;
    returns the parsed response (committed as compose_report.json)."""
    resp = json.loads(response_text)
    unrouted = resp.get("unrouted_nets") or []
    if unrouted:
        names = [n if isinstance(n, str) else n.get("net") for n in unrouted]
        detail = [n for n in resp.get("nets") or [] if n.get("net") in names]
        reasons = {}
        for net in detail:
            for leg in net.get("legs") or []:
                if not leg.get("routed"):
                    reasons[net["net"]] = str(leg.get("reason"))[:300]
        here = HERE / "compose_request.failed.json"
        here.write_text(json.dumps(req_json, indent=1))
        sys.exit(f"compose left {len(unrouted)} net(s) unrouted: {names}; "
                 f"request left at {here}; reasons: {reasons}")
    nets = resp.get("nets") or []
    assert len(nets) == 31 + len(BUNDLE_NETS) + 1, [n.get("net") for n in nets]
    for net in nets:
        if not net.get("routed"):
            sys.exit(f"net {net.get('net')} not fully routed: {net.get('status')}")
        if net.get("landed_on_block") is False:
            sys.exit(f"net {net.get('net')} has a leg that landed off-block")
        for leg in net.get("legs") or []:
            if not leg.get("routed"):
                sys.exit(f"leg of {net.get('net')} unrouted: {leg.get('reason')}")
    placed = [r["name"] for r in rows if r["placed"]]
    got = {b.get("placed_cell_name", "").split("__")[0]
           for b in resp.get("blocks") or []}
    missing = [n for n in placed if n not in got]
    assert not missing, f"instances missing from the composed stream: {missing}"
    return resp


# --- derived LVS reference --------------------------------------------------
def emit_lvs_reference(rows: list[dict]) -> str:
    """The reference for THIS assembly: the seven drawn cells' subcircuits
    verbatim from the #275 generator and a top that instantiates exactly the
    31 placed instances over the 40 connected ports. The exclusions are named
    in the header."""
    excluded = [r for r in rows if not r["placed"]]
    all_ports = [p["signal"] for p in gen.build_pads()[:45]]
    excluded_ports = {r["signal"] for r in excluded}
    ports = [p for p in all_ports if p not in excluded_ports]
    assert len(ports) == 40, ports

    # Keep the dated reference byte-for-byte with the retained 31-cell LVS.
    # The newer 32 x 32 matrix now supplies the missing master.
    out = [
        "* LVS reference for layout/run3_top/run3_top.gds -- DERIVED, do not edit.",
        "* Generated by layout/run3_top/assemble_run3_top.py from the #275",
        "* generator's tables (import generate_run3_top), restricted to the",
        "* instances this assembly can place:",
        "*",
        f"*   excluded (no drawn cell, {PENDING_ASSEMBLY}, #296/#299):",
    ]
    for r in excluded:
        out.append(f"*     {r['name']}  pad {r['pad']}  port {r['signal']}")
    out += [
        "*   their five private-plate ports are excluded with them; every",
        "*   other port and instance of run3_top.spice is present. A full",
        "*   36-instance match is blocked until that cell is drawn.",
        "*",
        f"* The substrate net {SUBSTRATE_NET} is the #275 generator's",
        "* placeholder (spec/supply-domains-decision.md rows 2/13/14); here it",
        "* is the on-die strap tying the C1/C2 body taps, left internal.",
        "",
        "* ---- per-geometry cell subcircuits (7 drawn points) ----",
        "",
    ]
    placed = [r for r in rows if r["placed"]]
    placed_cells = sorted({r["cell"] for r in placed})
    for cand, acc, cap in gen._geometry_points():
        name = gen.cell_name(cand, acc, cap)
        if name in placed_cells:
            out.append(gen._cell_subckt(cand, acc, cap))
            out.append("")
    out.append("* ---- top: 31 placed instances, 40 connected ports ----")
    out.append("")
    out.append(".subckt run3_top " + " ".join(ports))
    out.extend(gen.format_instance_lines(placed))
    out.append(".ends")
    out.append("")
    return "\n".join(out)


# --- CLI --------------------------------------------------------------------
def sha(text_or_bytes) -> str:
    data = (text_or_bytes.encode("utf-8") if isinstance(text_or_bytes, str)
            else text_or_bytes)
    return hashlib.sha256(data).hexdigest()


def run_klt_compose(req: dict, workdir: Path) -> str:
    rq = workdir / "compose_request.json"
    rq.write_text(json.dumps(req, indent=1))
    r = subprocess.run(["klt", "gen-compose", str(rq), "--format", "json"],
                       capture_output=True, text=True)
    if r.returncode not in (0, 3):
        rq_failed = HERE / "compose_request.failed.json"
        rq_failed.write_text(json.dumps(req, indent=1))
        sys.exit(f"klt gen-compose failed ({r.returncode}); request left at "
                 f"{rq_failed}:\n{r.stdout}{r.stderr}")
    return r.stdout


PINNED_CHECK_COMMAND = ("uvx --from {klt_reinstall_spec} --with klayout==0.30.13 python -I "
                        "layout/run3_top/assemble_run3_top.py --check")


def recorded_klt_release() -> tuple[str, str]:
    """(klt_version, klt_reinstall_spec) from the committed compose report's
    provenance: the release the committed artifacts are the stream of, and
    the install spec that puts it on PATH."""
    report = HERE / "compose_report.json"
    try:
        provenance = json.loads(report.read_text())["provenance"]
        for field in ("klt_version", "klt_reinstall_spec"):
            value = provenance[field]
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field} must be a nonblank string")
        return provenance["klt_version"], provenance["klt_reinstall_spec"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        sys.exit(f"cannot name the recorded klt release: --check reads it from "
                 f"{report}'s provenance.klt_version and "
                 f"provenance.klt_reinstall_spec ({e!r}); nothing was composed "
                 f"or compared")


def klt_version_on_path() -> str:
    """The full version the ``klt`` on PATH reports for itself: the rest of
    ``klt --version``'s first line after the ``klt`` name, a development
    suffix included. Empty when no version could be read."""
    try:
        r = subprocess.run(["klt", "--version"], capture_output=True, text=True)
    except FileNotFoundError:
        return ""
    if r.returncode != 0:
        return ""
    first = r.stdout.strip().splitlines()[:1]
    return first[0].removeprefix("klt").strip() if first else ""


def check_klt_release() -> None:
    """Require the recorded klt release to reproduce the artifact check under
    the toolchain that generated the committed files (#568). Other builds
    may produce identical or different bytes for the same request."""
    version, spec = recorded_klt_release()
    found = klt_version_on_path()
    if found == version:
        return
    on_path = f"`klt {found}`" if found else "no klt"
    sys.exit(
        f"wrong klt release: {on_path} on PATH, but the committed "
        f"{' and '.join(ARTIFACTS)} were generated with `klt {version}` "
        f"(compose_report.json provenance.klt_version; the full version is "
        f"compared, so a development suffix is a different release). Nothing "
        f"was composed or compared. Rerun the check under the recorded release "
        f"(provenance.klt_reinstall_spec) from the repository root:\n"
        f"  {PINNED_CHECK_COMMAND.format(klt_reinstall_spec=spec)}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true",
                    help="byte-compare against the committed artifacts under "
                         "the recorded klt release, write nothing")
    args = ap.parse_args()

    if args.check:
        check_klt_release()

    pad_table = json.loads((HERE / "pad_table.json").read_text())
    rows = build_placement()
    pads = build_pads(pad_table)

    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        req, out_gds = compose_request(rows, pads, workdir)
        response = run_klt_compose(req, workdir)
        resp = assert_composed(response, rows, req)
        # Record portable names for the compose-stage stream and its inputs.
        resp["gds_path"] = out_gds.name
        for block in resp["blocks"]:
            source = Path(block["source_path"])
            block["source_path"] = (source.name if source.is_relative_to(workdir)
                                    else str(source.relative_to(HERE.parents[1])))
        apply_mt1_fixup(out_gds, rows, pads, workdir)
        filled = fill_density(out_gds, pads, workdir)
        reference = emit_lvs_reference(rows)
        new = {"run3_top.gds": filled.read_bytes(),
               "lvs_reference_drawn.spice": reference}

    if args.check:
        bad = False
        for fname in ARTIFACTS:
            committed = HERE / fname
            if not committed.is_file():
                print(f"missing {committed}")
                bad = True
                continue
            a, b = sha(new[fname]), sha(committed.read_bytes())
            if a != b:
                print(f"DRIFT: {fname}: regenerated sha256 {a} != committed {b}")
                bad = True
            else:
                print(f"OK: {fname} sha256 {b}")
        if bad:
            sys.exit("regeneration drifted; run without --check to rewrite")
        return

    (HERE / "run3_top.gds").write_bytes(new["run3_top.gds"])
    (HERE / "lvs_reference_drawn.spice").write_text(new["lvs_reference_drawn.spice"])
    (HERE / "compose_report.json").write_text(json.dumps(resp, indent=1) + "\n")
    for fname in ARTIFACTS + ("compose_report.json",):
        print(f"wrote {HERE / fname} sha256 {sha((HERE / fname).read_bytes())}")
    excluded = ", ".join(r["name"] for r in rows if not r["placed"])
    print(f"placed 31 instances; awaiting direct-pad integration: {excluded}")


if __name__ == "__main__":
    main()
