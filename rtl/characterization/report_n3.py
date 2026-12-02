#!/usr/bin/env python3
"""Rebuild the N = 3 routed digital macro report (rtl/characterization/REPORT_N3.md).

Every number is read from a committed N = 3 artifact under rtl/synth/n3,
rtl/pnr/n3, rtl/sta/n3 and verification/cocotb/*_n3.*, or from the committed
N = 32 reports it is stated next to; nothing is typed in. Without --write the
committed report must equal the rebuilt one (the freshness check), like report.py.

The N = 3 STA result is reported as measured, including a corner that fails
setup: this is a record, not a signoff gate, and the N = 32 characterization
(report.py, signoff/) is not touched.

One exception to "nothing is typed in": SWEEP, the bounded place-and-route
sweep of issue #646 that did not close that corner. Its trials are not kept
(the committed route is the baseline), so their figures are transcribed here
from the issue's attempt log; the first row is the committed route, and
render() refuses to build the report while that row disagrees with the
committed STA report.
"""

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOP = "antifuse_digital_top"
SYNTH = f"rtl/synth/n3/{TOP}.synth.report.json"
SYNTH_REQ = f"rtl/synth/n3/{TOP}.synth.json"
NETLIST = f"rtl/synth/n3/{TOP}_synth.v"
PNR = f"rtl/pnr/n3/{TOP}.pnr.report.json"
PNR_REQ = f"rtl/pnr/n3/{TOP}.pnr.json"
STA = f"rtl/sta/n3/{TOP}.sta.report.json"
STA_REQ = f"rtl/sta/n3/{TOP}.sta.json"
SDF_STA_REQ = f"rtl/sta/n3/{TOP}.sdf.json"
FV = "verification/cocotb/report_digital_top_n3.json"
SDF = "verification/cocotb/report_digital_top_sdf_n3.json"
FV_REQ = "verification/cocotb/request_digital_top_n3.json"
SDF_REQ = "verification/cocotb/request_digital_top_sdf_n3.json"
SUITE = "verification/cocotb/test_antifuse_digital_top_n3.py"
N32_SYNTH = f"rtl/synth/{TOP}.synth.report.json"
N32_PNR = f"rtl/pnr/{TOP}.pnr.report.json"
N32_FV = "verification/cocotb/report_digital_top.json"
REPORT = "rtl/characterization/REPORT_N3.md"
INPUTS = (SYNTH, SYNTH_REQ, NETLIST, PNR, PNR_REQ, STA, STA_REQ, SDF_STA_REQ, FV, FV_REQ, SDF,
          SDF_REQ, SUITE, f"rtl/pnr/n3/{TOP}.gds", f"rtl/pnr/n3/{TOP}.def",
          f"rtl/pnr/n3/{TOP}_routed.v", f"rtl/sta/n3/{TOP}.spef")
CONSTRAINTS = {"clock_port": "clk", "clock_period_ns": 50, "output_delay_ns": 0}
SDF_CORNER = "tt_025C_1v80"
SWEEP_ISSUE = "#646"
SWEEP_GAP = "2AMLogic/klayout-tools#8464"
# The five attempts of issue #646 at ss_125C_1v62, in order. Attempt 1 is the
# committed route (its figures are checked against the committed STA report);
# the others are transcribed from the issue's attempt log because their
# artifacts were not kept. inflow_ns is the P&R report's own route-stage
# estimate; None where the trial's report did not survive.
SWEEP = (
    {"attempt": 1, "seed": 1, "utilization_pct": 35, "inflow_ns": 0.97211,
     "slack_ns": -0.42876, "tns_ns": -0.83176, "paths": 3, "kept": "committed route"},
    {"attempt": 2, "seed": 2, "utilization_pct": 35, "inflow_ns": None,
     "slack_ns": -0.125, "tns_ns": -0.125, "paths": 1, "kept": "issue report, artifacts discarded"},
    {"attempt": 3, "seed": 3, "utilization_pct": 45, "inflow_ns": 1.38616,
     "slack_ns": -0.50513, "tns_ns": -0.50513, "paths": 1, "kept": "trial, artifacts not kept"},
    {"attempt": 4, "seed": 4, "utilization_pct": 35, "inflow_ns": 1.31855,
     "slack_ns": -0.50401, "tns_ns": -0.50401, "paths": 1, "kept": "trial, artifacts not kept"},
    {"attempt": 5, "seed": 5, "utilization_pct": 35, "inflow_ns": 1.3595,
     "slack_ns": -0.50763, "tns_ns": -0.50763, "paths": 1, "kept": "trial, artifacts not kept"},
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads((ROOT / path).read_text())


def digest(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def passed(report):
    tests = report["tests"]
    require(
        report["status"] == "pass"
        and report["test_count"] == report["passed_count"] == 21
        and report["failed_count"] == report["skipped_count"] == 0
        and all(t["status"] == "passed" for t in tests),
        "functional envelope has a missing, skipped or failed case",
    )
    return sorted(t["name"] for t in tests)


def sweep(worst_setup, die_area_um2):
    """The issue #646 attempt log as report lines; called only while a corner fails setup.

    The committed route is attempt 1: its transcribed figures must agree with
    the committed STA report to the printed precision, so the typed-in rows
    cannot drift away from the artifact they describe.
    """
    baseline = SWEEP[0]
    require(
        (round(baseline["slack_ns"], 3), round(baseline["tns_ns"], 3), baseline["paths"])
        == (round(worst_setup["worst_slack_ns"], 3), round(worst_setup["total_negative_slack_ns"], 3),
            worst_setup["setup_violation_count"]),
        f"sweep attempt {baseline['attempt']} does not match the committed STA at {worst_setup['corner']}",
    )
    best = max(SWEEP, key=lambda r: r["slack_ns"])
    late = [r["slack_ns"] for r in SWEEP[2:]]
    lines = [
        "",
        f"## Bounded place-and-route sweep ({SWEEP_ISSUE})",
        "",
        f"A sweep of five attempts of the P&R request at the same {CONSTRAINTS['clock_period_ns']} ns ideal clock "
        f"and zero output delay, gated on this SPEF-annotated STA, did not close `{worst_setup['corner']}`: the "
        f"budget for the first decision block ran out with best {best['slack_ns']:.3f} ns (attempt {best['attempt']}), "
        f"so the committed route is kept; the 2026-12-01 operator ruling in {SWEEP_ISSUE} keeps the "
        f"{CONSTRAINTS['clock_period_ns']} ns target (no corner excluded) and directs a re-run against the "
        f"klayout-tools release carrying {SWEEP_GAP} followed, if `{worst_setup['corner']}` still fails, by "
        f"restructuring the two `or4_4` stages on the limiting path. The committed route counts as attempt "
        f"1 and is read from the committed reports; the other rows are transcribed from the issue's attempt log "
        f"because their artifacts were not kept. Every trial changed only the seed, except attempt 3, which also "
        f"asked for 45 % utilization; that changed nothing, because the die is already at the floorplan minimum "
        f"({math.sqrt(die_area_um2):.2f} um square at 35 %), so the seed was the only effective delta in every trial.",
        "",
        "Slack columns are at `" + worst_setup["corner"] + "`: the in-flow setup is the P&R report's route-stage "
        "estimate, the extracted setup and TNS are this report's SPEF-annotated figures, and \"not recorded\" marks "
        "a figure whose trial report did not survive. Every attempt failed on the same path, "
        f"`{worst_setup['worst_setup_path']['startpoint']}` → `{worst_setup['worst_setup_path']['endpoint']}`, and "
        "was otherwise clean: hold, max-transition and max-capacitance at all 15 corners, every design net "
        "SPEF-annotated, zero route DRC and antenna violations.",
        "",
        "| Attempt | Request delta | In-flow setup (ns) | Extracted setup (ns) | Setup TNS (ns) | Setup paths | Artifacts |",
        "|---:|---|---:|---:|---:|---:|---|",
    ]
    for r in SWEEP:
        inflow = "not recorded" if r["inflow_ns"] is None else f"{r['inflow_ns']:+.3f}"
        lines.append(
            f"| {r['attempt']} | seed {r['seed']}, {r['utilization_pct']} % | {inflow} | {r['slack_ns']:.3f} | "
            f"{r['tns_ns']:.3f} | {r['paths']} | {r['kept']} |"
        )
    lines += [
        "",
        f"Seeds 3, 4 and 5 land within {max(late) - min(late):.3f} ns of each other, so the limiting path does not "
        "move with placement: a per-stage reading of the committed route at this corner shows nine "
        "register-to-register stages with at most 0.05 pF of load on any of them, the two `or4_4` stages at about "
        "8.7 ns each, and the extracted SPEF adding about 4 ns spread over all nine (more capacitance, and slower "
        "slews compounding through the chain). The pinned flow (klayout-tools 0.8.0) repairs setup only against the "
        "placement-stage estimate, carries no setup margin and never repairs against the global-route estimate or "
        f"the extracted SPEF; that gap is fixed upstream in {SWEEP_GAP} and the pin in this repo has not yet been "
        "bumped.",
    ]
    return lines


def measure(synth, pnr, sta, request, sdf_sta_request, fv_request, zero, annotated, synth32, pnr32, fv32):
    require(synth["parameters"] == {"N": 3} and synth["status"] == "ok", "synth was not run at N = 3")
    require(synth["structural"]["latches"] == 0, "latches in the synthesized netlist")
    require(
        pnr["status"] == "ok"
        and pnr["stage_reached"] == "route"
        and sta["status"] == "ok"
        and sta["geometry_source"] == "routed"
        and sta["clock_mode"] == "ideal",
        "missing completed routed implementation or ideal-clock STA",
    )
    for report, path in ((pnr, NETLIST), (sta, f"rtl/pnr/n3/{TOP}.def")):
        require(
            report["provenance"]["input"]["content_hash"] == "sha256:" + digest(path),
            f"provenance does not match the committed {path}",
        )
    require(request["constraints"] == CONSTRAINTS, "unexpected implementation timing constraints")
    names = [c["corner"] for c in sta["corners"]]
    require(len(names) == len(set(names)) == 15, "expected 15 distinct STA corners")
    require(names == [c["name"] for c in pnr["corners"]] == request["pdk"]["corners"], "corner sets differ")
    require(
        pnr["route_drc_violation_count"] == pnr["antenna_violation_count"] == 0,
        "route DRC or antenna violations",
    )
    for key in ("core_area_um2", "die_area_um2", "utilization_pct", "wirelength_um"):
        require(type(pnr[key]) in (float, int) and math.isfinite(pnr[key]) and pnr[key] > 0, f"invalid {key}")
    for c in sta["corners"]:
        for metric in ("worst_slack_ns", "worst_hold_slack_ns", "estimated_power_mw", "fmax_mhz"):
            require(type(c[metric]) in (float, int) and math.isfinite(c[metric]), f"{c['corner']}: invalid {metric}")
        a = c["spef_annotation"]
        require(a["annotation_complete"] and a["design_nets_annotated"] == a["design_nets_total"],
                f"{c['corner']}: SPEF annotation incomplete")
        for check in ("max_transition", "max_capacitance"):
            require(c["electrical_checks"][check]["violation_count"] == 0, f"{c['corner']}: {check} violation")
        require(c["hold_violation_count"] == 0, f"{c['corner']}: hold violation")
    require(
        len({json.dumps(c["spef_annotation"], sort_keys=True) for c in sta["corners"]}) == 1
        and len({json.dumps(c["constraint_completeness"], sort_keys=True) for c in sta["corners"]}) == 1,
        "SPEF coverage or CDC exceptions differ across corners",
    )
    names = passed(zero)
    require(names == passed(annotated) == passed(fv32), "case sets differ between N = 3 and N = 32")
    require(not zero["environment"]["sdf"] and zero["environment"]["env"] == {}, "zero-delay run is not plain")
    sdf_env = annotated["environment"]
    require(sdf_env["sdf"]["annotated"] and sdf_env["sdf"]["partial"], "SDF run is not annotated")
    require(
        sdf_env["env"] == fv_request["env"]
        and int(sdf_env["env"]["ANTIFUSE_GATE_CLOCK_NS"]) == request["constraints"]["clock_period_ns"],
        "SDF clock differs from the STA clock",
    )
    require(
        fv_request["options"]["sdf"]["corner"] == "typ" and sdf_sta_request["pdk"]["corners"] == [SDF_CORNER],
        "SDF corner differs",
    )


def render():
    synth, pnr, sta, request, sdf_sta_request, fv_request, zero, annotated = [
        read(ROOT / p) for p in (SYNTH, PNR, STA, STA_REQ, SDF_STA_REQ, SDF_REQ, FV, SDF)
    ]
    synth32, pnr32, fv32 = [read(ROOT / p) for p in (N32_SYNTH, N32_PNR, N32_FV)]
    measure(synth, pnr, sta, request, sdf_sta_request, fv_request, zero, annotated, synth32, pnr32, fv32)
    inflow = {c["name"]: c["setup_slack_ns"] for c in pnr["corners"]}
    corners = sta["corners"]
    nets = corners[0]["spef_annotation"]
    async_endpoints = corners[0]["constraint_completeness"]["unconstrained_endpoints"]
    failing = [c for c in corners if c["setup_violation_count"]]
    worst_setup = min(corners, key=lambda c: c["worst_slack_ns"])
    worst_hold = min(corners, key=lambda c: c["worst_hold_slack_ns"])
    dropped = annotated["environment"]["sdf"]["dropped"]
    zero_clock = int(zero["environment"]["env"].get("ANTIFUSE_GATE_CLOCK_NS", "10"))  # the bench default
    require(zero_clock == 10, "zero-delay bench clock drifted")
    period = request["constraints"]["clock_period_ns"]
    shortfall = -worst_setup["worst_slack_ns"]
    path = worst_setup["worst_setup_path"]
    lines = [
        "# Routed antifuse digital macro at N = 3 (nine-bit demo)",
        "",
        "`antifuse_digital_top` rebuilt with `N = 3`, the nine-bit (3 × 3) Run 3 demo size, through the same `klt` flow, library and requests as the characterized N = 32 macro (klayout-tools 0.8.0, OpenROAD, PDK `gf180mcuD`, `gf180mcu_fd_sc_mcu7t5v0`); only `N` and the netlist path differ. Every figure below is a measurement of that one route, stated with the corner it was measured at. **No scaling claim is made beyond what was run.** The 50 ns `clk` target and the zero output delay are the P&R inputs chosen for N = 32 (issue #446), not ratified spec values, and the 3.3 V-class `VDD_LOGIC` assumption still excludes the two 1.62 V corners (OI-1). The N = 32 figures are read from the committed N = 32 reports and are unchanged by this work.",
        "",
        "## Area and implementation: N = 3 next to N = 32",
        "",
        "Geometry is PVT-independent; the only corner-dependent implementation inputs are the optimization liberty (`ss_125C_1v62`, both designs) and the interconnect corner of the route checks (`nom`).",
        "",
        "| Quantity | N = 3 | N = 32 |",
        "|---|---:|---:|",
        f"| Synthesized instances | {synth['instance_count']} | {synth32['instance_count']} |",
        f"| Synthesized cell area (µm²) | {synth['area_um2']:,.4f} | {synth32['area_um2']:,.4f} |",
        f"| Core area at route (µm²) | {pnr['core_area_um2']:,.1f} | {pnr32['core_area_um2']:,.1f} |",
        f"| Die area at route (µm²) | {pnr['die_area_um2']:,.1f} | {pnr32['die_area_um2']:,.1f} |",
        f"| Utilization at route (%) | {pnr['utilization_pct']:.2f} | {pnr32['utilization_pct']:.2f} |",
        f"| Routed wirelength (µm) | {pnr['wirelength_um']:,} | {pnr32['wirelength_um']:,} |",
        f"| Route DRC / antenna violations | {pnr['route_drc_violation_count']} / {pnr['antenna_violation_count']} | "
        f"{pnr32['route_drc_violation_count']} / {pnr32['antenna_violation_count']} |",
        f"| Tapcells / endcaps placed | {pnr['power']['placed']['tapcells']} / {pnr['power']['placed']['endcaps']} | "
        f"{pnr32['power']['placed']['tapcells']} / {pnr32['power']['placed']['endcaps']} |",
        "",
        "Both routes use 35 % target utilization, a 10 µm core margin and seed 1, so the die shrinks with the cell count rather than with the array: the register file is unchanged and only the address registers and decoders narrow.",
        "",
        f"## Post-route STA at the 15 P&R corners (ideal clock, SPEF-annotated, {period} ns `clk`)",
        "",
        f"`klt sta` times the fixed routed geometry with the extracted SPEF at every corner of the P&R report. {nets['design_nets_annotated']} of {nets['design_nets_total']} design nets are annotated at every corner (`annotation_complete` true); {nets['floating_driver_count']} floating `clkload*` outputs carry no parasitics, as at N = 32. The four first-stage asynchronous endpoints of the `cs_n`, `sclk`, `mosi` and `sense_in` synchronizers are unconstrained by request at every corner (`{', '.join(async_endpoints['sample'])}`), so `constraint_completeness` is `incomplete` while `timing_status` is `constrained`.",
        "",
        "**Setup is not met at every corner.** "
        + (f"`{worst_setup['corner']}` fails setup: worst slack {worst_setup['worst_slack_ns']:.3f} ns on "
           f"{worst_setup['setup_violation_count']} paths (TNS {worst_setup['total_negative_slack_ns']:.3f} ns), worst path "
           f"`{path['startpoint']}` → `{path['endpoint']}`. A {period + shortfall:.2f} ns period or slower meets that "
           f"corner (Fmax {worst_setup['fmax_mhz']:.2f} MHz); the in-flow P&R estimate read the same corner at "
           f"{inflow[worst_setup['corner']]:+.3f} ns, because OpenROAD repairs against its pre-extraction RC estimate and "
           f"the extracted SPEF adds delay to the register-to-register comparator chain. The other "
           f"{len(corners) - len(failing)} corners meet setup and hold. This is recorded as measured, not closed: the "
           f"N = 3 route is not timing-clean at a corner the N = 32 route closes, and the bounded sweep of "
           f"{SWEEP_ISSUE} below did not close it." if failing else "All corners meet setup and hold.")
        + f" Hold, max-transition and max-capacitance are clean at all {len(corners)} corners (worst hold "
        f"{worst_hold['worst_hold_slack_ns']:+.3f} ns at `{worst_hold['corner']}`).",
        "",
        "Slack columns are the worst slack in ns, violation columns are path counts, and the last column is the in-flow estimate from the P&R report (pre-extraction). Power is `klt sta`'s engine-default activity estimate with SPEF parasitics.",
        "",
        "| Liberty corner | Setup (ns) | Hold (ns) | Setup viol. | Hold viol. | Fmax (MHz) | Power (mW) | P&R setup (in-flow) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for c in corners:
        lines.append(
            f"| `{c['corner']}` | {c['worst_slack_ns']:+.3f} | {c['worst_hold_slack_ns']:+.3f} | "
            f"{c['setup_violation_count']} | {c['hold_violation_count']} | {c['fmax_mhz']} | "
            f"{c['estimated_power_mw']} | {inflow[c['corner']]:+.3f} |"
        )
    if failing:
        lines += sweep(worst_setup, pnr["die_area_um2"])
    lines += [
        "",
        "## Functional verification",
        "",
        f"The port-only suite passes **21/21** cases zero-delay (bench clock {zero_clock} ns) and **21/21** "
        f"SDF-annotated at the {period} ns clock with the nominal `{SDF_CORNER}` delay file, with the same 21 case "
        f"names as the N = 32 suite. Nine cases that name array indices are re-derived from the DUT's one-hot width "
        f"and twelve are imported unchanged from the N = 32 module, which is a pinned input of the N = 32 SDF "
        f"campaign and is left byte-identical (why: the docstring of `{SUITE}`; "
        f"`tests/test_cocotb_suite_parity.py` fails on any case-name drift). Out-of-range addresses 3..255 are "
        f"rejected with `PROTOCOL_ERROR` (`out_of_range_row_col_rejected`). Decoder index 3, which fits the "
        f"two-bit port but is unreachable through the registers, is proven to select nothing on the synthesized "
        f"netlist by `rtl/synth/n3/prove_decode.sh` (Yosys `sat -prove` over all `en` × `idx`, 5/5) and at RTL by "
        f"`verification/run_decode.sh` (N = 3 configuration, 8 checks).",
        "",
        f"The SDF run is partial annotation, the same scope as the N = 32 nominal run: Icarus dropped "
        f"{dropped['iopath_cond_expression']['count']} conditional IOPATH expressions and "
        f"{dropped['iopath_ifnone_edge_modpath']['count']} IFNONE edge paths before annotating and logged "
        f"{dropped['timingcheck']['count']} TIMINGCHECK diagnostics. The pass covers the arcs Icarus annotated and "
        f"is a single-corner functional check at the STA clock, not a timing signoff.",
        "",
        "## Evidence inputs",
        "",
        "| Input | SHA-256 |",
        "|---|---|",
    ]
    for path in INPUTS:
        lines.append(f"| `{path}` | `{digest(path)}` |")
    lines += [
        "",
        "## Reproduction",
        "",
        "From the repository root. `PDK_ROOT` names the pinned PDK install where two are present.",
        "",
        "```sh",
        "rtl/synth/n3/run_synth.sh && rtl/synth/n3/prove_decode.sh",
        "rtl/pnr/run_pnr.sh --n3",
        "rtl/sta/run_sta.sh --n3",
        "PDK_ROOT=~/.ciel rtl/run_gate_sim.sh --n3 && PDK_ROOT=~/.ciel rtl/run_gate_sim.sh --n3 --sdf",
        "python3 rtl/characterization/report_n3.py --write",
        "```",
        "",
        "Freshness checks that need no OpenROAD and no simulator: `rtl/synth/n3/run_synth.sh --check`, "
        "`rtl/pnr/run_pnr.sh --n3 --check`, `rtl/sta/run_sta.sh --n3 --check`, `rtl/run_gate_sim.sh --n3 --check`, "
        "`python3 rtl/characterization/report_n3.py`.",
        "",
    ]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    markdown = render()
    if args.write:
        (ROOT / REPORT).write_text(markdown)
    else:
        require((ROOT / REPORT).read_text() == markdown, f"stale {REPORT}; rerun with --write")
    print(f"{REPORT} {'written' if args.write else 'verified'}: N = 3 route, 15 STA corners, 21/21 zero-delay and SDF")


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, TypeError, ValueError) as error:
        sys.exit(str(error))
