"""Compact macro programming yield. Generate, measure and grade the #926 grid.

The #925 bench ([proposed](../../spec/compact-macro-bias-decision.md), not
ratified) holds one programming pulse on the selected word and forces the
filament states. This bench holds that pulse for the protocol's first-pulse
maximum, 1 s, and records the addressed cell's oxide voltage and the damage
the assumed oxide model accumulates, at logarithmic times from the accepted
edge. One transient per corner gives the whole yield-against-width curve of
that corner, because the damage only grows: a cell of quantile ``tq``
initiates when the damage reaches ``tq``. It establishes no yield of its own:
every probability is arithmetic on the assumed constants of
``design/breakdown/breakdown_params.spice``.
"""

import argparse
import itertools
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import corners, deck_runner, klt, pdk, report
from harness.modload import load_module

# The #925 circuit through the disturb bench, which already holds its pulse
# for 1 s and carries the damage integrator this bench reads.
disturb = load_module(HERE.parent / "compact-macro-disturb" / "run_experiment.py", "compact_disturb_driver")
bench = disturb.bench
REPO_ROOT = HERE.parents[1]
PARAMS = disturb.PARAMS

# The accepted PROG edge is the start of the select edge, 7 us into the run.
EDGE_S = 7e-6
# The pulse: the first pulse's maximum in the protocol, 1 s of PROG high.
PULSE_S = 1.0
SELECT_OFF_NS = disturb.SELECT_OFF_NS
STOP_NS = SELECT_OFF_NS + 3_000
# Command widths at which oxide voltage and damage are read, from the edge.
# Decades with 1, 2 and 5, the settling resolved to 0.1 us, and 1 ms short of
# the end: a `FIND` interpolates between solver points and the plate drops
# within the 200 ns edge. 1 us to 100 s is the protocol's range; beyond 1 s
# the record extends the integral analytically from the settled reading.
WIDTHS_S = (
    1e-7, 2e-7, 3e-7, 5e-7, 7e-7,
    1e-6, 1.5e-6, 2e-6, 3e-6, 5e-6, 7e-6,
    1e-5, 2e-5, 5e-5, 1e-4, 2e-4, 5e-4,
    1e-3, 2e-3, 5e-3, 1e-2, 2e-2, 5e-2, 1e-1, 2e-1, 5e-1,
    PULSE_S - 1e-3,
)
# The protocol's pulse widths, the points the record's curves are read at.
PROTOCOL_WIDTHS_S = (1e-6, 1e-5, 1e-4, 1e-3, 1e-2, 1e-1, 1.0, 10.0, 100.0)


def label(width_s):
    """A sample's suffix from its command width: ``0p1u``, ``1u``, ``100u``, ``1m``, ``999m``."""
    if width_s < 1e-3:
        return f"{width_s * 1e6:g}u".replace(".", "p")
    return f"{width_s * 1e3:g}m".replace(".", "p")


# The last sample sits 1 ms before select falls; it stands for the 1 s width.
LAST_LABEL = label(WIDTHS_S[-1])

# States of the word beside the addressed cell, and of the cell itself.
# ``intact``: peers intact, the cell never forms: the first pulse on a word.
# ``peers``: the 21 peers formed, the cell never forms: a later pulse on a word
# whose other bits have taken. ``model``: peers intact, the cell forms when its
# own damage under the committed constants reaches 1 (its median instance), so
# the plate collapses as it does after an event.
STATES = ("intact", "peers", "model")
# The long benches hold the whole pulse with a 1 ms solver step. The ``_fine``
# benches stop 210 us after the edge at a 10 ns step: once the circuit has
# settled the long benches' integral grows at the settled rate, but their
# settling is step-limited, so the record takes each curve to 200 us from the
# fine bench and the rest from the long one. The two side by side over those
# 200 us are the time-resolution check. 10 ns is within 0.3 % of the parent's
# 5 ns at 1 us (ss, -40 C, 3.0/8.75 V, intact).
SPECS = {
    **{s: {"analysis": "tran", "state": s, "stop_ns": STOP_NS, "tmax": "1m"} for s in STATES},
    "intact_fine": {"analysis": "tran", "state": "intact", "stop_ns": 7_000 + 210_000, "tmax": "10n"},
    "peers_fine": {"analysis": "tran", "state": "peers", "stop_ns": 7_000 + 210_000, "tmax": "10n"},
}
# Sent in this order: the fine benches are the slow ones, so they go first.
KINDS = ("intact_fine", "peers_fine", "intact", "peers", "model")
FINE_S = 200e-6
# The #925 grid at the three requested pin voltages: 3 VDD x 3 VPP, zipped by
# klt into nine pairs.
SUPPLIES = tuple(itertools.product((3.0, 3.3, 3.6), (8.09, 8.49, 8.75)))
# The fleet admits a few launches at a time (the parent's finding).
IN_FLIGHT = 4
SUBMIT_BUDGET_S = 5400
# Per corner. A long corner takes seconds; a fine one about a minute here.
TIMEOUT_S = {"1m": 300, "10n": 480}


def check_kinds(kinds):
    kinds = list(kinds)
    if not kinds or len(set(kinds)) != len(kinds) or set(kinds) - set(KINDS):
        raise ValueError(f"benches must be distinct names from {KINDS}: {kinds}")
    return kinds


def stimulus(spec):
    """The disturb bench's 1 s pulse. In ``peers`` the 21 peers are formed."""
    lines = disturb.stimulus({"state": spec["state"]})
    if spec["state"] == "peers":
        disturb.replace_once(lines, "Vused used 0 0", "Vused used 0 1")
    return lines


def deck(process, kind, variant_dir, backend="batch", temperatures=None, pdk=None):
    """``(body, request)`` of one deck: the #925 circuit held for the pulse."""
    if kind not in SPECS:
        raise ValueError(kind)
    spec = SPECS[kind]
    temperatures = bench.check_temperatures(temperatures)
    body, request, _ = bench.deck(process, "tran", variant_dir, backend, temperatures)
    lines = body.splitlines()
    disturb.replace_block(lines, bench.stimulus("tran"), stimulus(spec))
    option_lines = [i for i, line in enumerate(lines) if line.startswith(".options ")]
    if len(option_lines) != 1:
        raise ValueError("expected one .options line")
    lines[option_lines[0]] = disturb.options({}, "tran")
    params, params_sha = disturb.breakdown_params()
    extra = [
        f"* --- inlined from design/breakdown/breakdown_params.spice (sha256 {params_sha}) ---",
        *params,
        "* --- end inline ---",
    ]
    # The addressed cell's oxide voltage is the parent's own probe ``ox``;
    # the E-model rate of its median instance is integrated on 1 F from 2 ns
    # on (the disturb bench's integrator, gated out of the operating point).
    extra.append("Bratebit ratebit 0 V='exp(min(bd_gam*(v(ox)/c1_bd_tox - bd_ebd), bd_num_xmax))/bd_tref'")
    extra.append(disturb.RUN)
    if spec["state"] == "model":
        # The cell forms when its damage reaches 1, as af_breakdown completes an
        # event: the completion term runs the integral away once the state
        # rises, over one unit of damage rather than the element's bd_num_dw,
        # so the event is no stiffer than the parent's 10 ns ramp. The filament
        # is the parent's -3sigma one.
        ramp = "min(max(v(dmgbit)-1,0),1)"
        state = f"(pow({ramp},2)*(3-2*{ramp}))"
        extra.extend(disturb.integrator("dmgbit", f"v(ratebit) + {state}/bd_tcomp"))
        extra.append(f"Bfmodel plate cn I='{state}*{1 / bench.RF_LOW:.10g}*(v(plate)-v(cn))'")
    else:
        extra.extend(disturb.integrator("dmgbit", "v(ratebit)"))
    lines += extra

    measurements = []

    def measure(name, expr, unit="V"):
        measurements.append({"name": name, "spice": f".meas tran {name} {expr}", "unit": unit})

    for width in WIDTHS_S:
        if EDGE_S + width > spec["stop_ns"] * 1e-9:
            break
        at = EDGE_S + width
        tag = label(width)
        measure(f"ox_{tag}", f"FIND v(ox) AT={at:g}")
        measure(f"dmg_{tag}", f"FIND v(dmgbit) AT={at:g}")
    # The lines and currents at the protocol's widths this transient reaches:
    # the whole macro's VPP current (the parent's probe), the selected driver's
    # pin current, the ballast current, one formed peer's plate current and the
    # addressed cell's plate current, which is its filament current once formed.
    nodes = ("pl", "cn", "wl", "bl", "inh", "rail", "top")
    currents = (("ivpp", "v(total)"), ("ipin", "i(vfeed)"), ("iball", "i(vball)"),
                ("ipeer", "i(vpeerpl)"), ("ibit", "i(vbitpl)"))
    for width in PROTOCOL_WIDTHS_S:
        if EDGE_S + width > spec["stop_ns"] * 1e-9:
            break
        at = EDGE_S + width
        tag = label(width)
        for node in nodes:
            measure(f"{node}_{tag}", f"FIND v({node}) AT={at:g}")
        for name, expr in currents:
            measure(f"{name}_{tag}", f"FIND {expr} AT={at:g}", "A")
    request["measurements"] = measurements
    request["analysis"] = {"kind": "tran", "args": f"1u {spec['stop_ns'] * 1e-9:g} 0 {spec['tmax']}"}
    request["options"]["timeout_s"] = TIMEOUT_S[spec["tmax"]]
    request["corners"]["supply_v"] = {"vdd": [x for x, _ in SUPPLIES], "vamp": [y for _, y in SUPPLIES]}
    return "\n".join(lines) + "\n", request


def grade(request, result, backend):
    """Corner rows as both the driver and the record count them. No screen is graded."""
    return bench.grade(request, {}, result, backend)


#: Written instead of a report when a submission returns none.
SUBMIT_ERROR = "submit-error.json"


def run(kinds=KINDS, submit_budget_s=SUBMIT_BUDGET_S, temperatures=None):
    kinds = check_kinds(kinds)
    temperatures = bench.check_temperatures(temperatures)
    backend = "batch"  # a shared worker never runs the grid
    paths = pdk.resolve_pdk()
    if paths.variant != "gf180mcuD":
        raise ValueError("The compact deck requires gf180mcuD")
    env = bench.sim_env(paths)
    rid = report.allocate_record_id(HERE, HERE)
    root = HERE / ".work" / rid
    provenance = {
        "run": rid,
        "backend": backend,
        "benches": kinds,
        "temperatures_c": temperatures,
        "revision": paths.revision,
        "variant_dir": str(paths.variant_dir),
        "models": {
            f.name: deck_runner.sha256(f)
            for f in (paths.design_ngspice, paths.sm141064, paths.smbb000149)
        },
        "params": deck_runner.sha256(PARAMS),
        "dirty": report.git_is_dirty(HERE),
        "driver": deck_runner.sha256(Path(__file__)),
        "disturb_driver": deck_runner.sha256(Path(disturb.__file__)),
        "bias_driver": deck_runner.sha256(Path(bench.__file__)),
        "klt": subprocess.check_output(["klt", "--version"], text=True).strip(),
    }
    print(f"Run {rid}", flush=True)
    report.write_once(root / "provenance.json", json.dumps(provenance, indent=2))
    deadline = time.monotonic() + submit_budget_s

    def campaign(job):
        kind, process = job
        body, request = deck(process, kind, paths.variant_dir, backend, temperatures, paths)
        directory = root / f"{kind}-{process}"
        report.write_once(directory / "body.spice", body)
        path = directory / "request.json"
        report.write_once(path, json.dumps(request, indent=2))
        if time.monotonic() > deadline:
            failure = {"error": None, "diagnostic": "submit budget spent before this request was sent"}
            report.write_once(directory / SUBMIT_ERROR, json.dumps(failure, indent=2))
            print(f"{directory.name} not sent: submit budget spent", flush=True)
            return True
        result, diagnostic = klt.run_klt(
            path,
            directory / ".work",
            backend,
            env=env,
            capacity_wait_s=600,
            retry=klt.RetryPolicy(
                max_submits=10_000,
                base_s=60,
                max_s=600,
                budget_s=max(0.0, deadline - time.monotonic()),
                backoff=True,
            ),
        )
        if result is None or klt.error_of(result):
            failure = {"error": klt.error_of(result or {}), "diagnostic": diagnostic}
            report.write_once(directory / SUBMIT_ERROR, json.dumps(failure, indent=2))
            print(f"{directory.name} submission failed:\n{diagnostic}", flush=True)
            if result is not None:
                print(json.dumps(failure["error"], indent=2), flush=True)
            return True
        deck_runner.persist(directory, "", result, gz=True)
        rows = grade(request, result, backend)
        passed = sum(r["status"] == "pass" for r in rows)
        print(f"{directory.name} {passed}/{len(rows)} measured", flush=True)
        return passed != len(rows) or result["status"] != "pass"

    jobs = list(itertools.product(kinds, corners.MOS_CORNERS))
    # A few fleet requests wait at a time; the rest take a slot as one frees.
    with ThreadPoolExecutor(min(len(jobs), IN_FLIGHT)) as pool:
        failed = any(list(pool.map(campaign, jobs)))
    return int(failed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--benches",
        nargs="+",
        choices=KINDS,
        default=KINDS,
        help="Benches to run; default all. The record lists what a run contains.",
    )
    parser.add_argument(
        "--temperatures",
        nargs="+",
        type=int,
        choices=bench.GRID_TEMPS_C,
        help="Temperatures in °C to run; default the whole grid. The record keeps the selection.",
    )
    parser.add_argument(
        "--submit-budget",
        type=float,
        default=SUBMIT_BUDGET_S,
        help=f"Seconds after the run begins until requests stop being sent; default {SUBMIT_BUDGET_S}",
    )
    args = parser.parse_args()
    try:
        check_kinds(args.benches)
        bench.check_temperatures(args.temperatures)
    except ValueError as exc:
        parser.error(str(exc))
    sys.exit(run(args.benches, args.submit_budget, args.temperatures))
