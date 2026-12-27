"""Compact macro disturb. Generate, measure and grade the #927 grid.

The #925 bench ([proposed](../../spec/compact-macro-bias-decision.md), not
ratified) holds one programming pulse on the selected word. This bench holds
it for 1 s and records, for every class of unselected cell, the oxide voltage
against time and the damage the assumed oxide model accumulates in that time.
It forces the filament states like its parent and establishes no disturb
probability of its own: every probability is arithmetic on the assumed
constants of ``design/breakdown/breakdown_params.spice``.
"""

import argparse
import itertools
import json
import math
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from harness import corners, deck_runner, klt, pdk, report
from harness.modload import load_module

bench = load_module(HERE.parent / "compact-macro-bias" / "run_experiment.py", "compact_bias_driver")
REPO_ROOT = HERE.parents[1]
PARAMS = REPO_ROOT / "design" / "breakdown" / "breakdown_params.spice"

# Cells on one plate line. The macro's word has 22 (21 peers beside the
# addressed bit); requirement 3's 64 x 128 array shares its row lines among 128.
PEERS = {176: 21, 128: 127}
# ``intact``: the pulse that does not take, the addressed bit never forms and
# the plate stays up: the whole pulse is exposure. ``model``: the bit forms
# when its own damage under the same assumed model reaches 1 (its median
# instance), then the plate collapses as it does in the parent. ``formed``:
# the peers are formed and one intact cell is observed beside them; the bit
# forms over 10 ns at 9 us as in the parent's pulse bench, because the
# operating-point fallback the model-timed bit needs does not finish there.
STATES = ("intact", "model", "formed")
# The transient grid zips each logic supply with the pump setting that stresses
# the unselected oxide most at that supply: the top of the VPP range at the
# lowest VDD (the lowest word line), the nominal point, and the lowest VPP at
# the highest VDD (the highest word line). The DC benches keep the parent's 240.
TRAN_SUPPLIES = ((3.0, 8.75), (3.3, 8.5), (3.6, 8.09))
# One pulse. Select rises 7.0 to 7.2 us as in the parent and falls 1 s later.
PULSE_S = 1.0
SELECT_OFF_NS = 7_000 + round(PULSE_S * 1e9)
STOP_NS = SELECT_OFF_NS + 3_000
# The last sample is 1.5 ms before select falls: a `FIND` interpolates between
# solver points, and the plate drops within the 200 ns edge.
END_SAMPLE_S = SELECT_OFF_NS * 1e-9 - 1.5e-3
# The pulse the protocol also allows: the sample 0.8 us after select is fully on.
SHORT_PULSE = "8u"
# Oxide voltage and damage are read at these times after the start of the run.
TIMES = (
    ("7u2", 7.2e-6), ("7u3", 7.3e-6), ("7u4", 7.4e-6), ("7u5", 7.5e-6), ("7u6", 7.6e-6),
    ("7u8", 7.8e-6), ("8u", 8e-6), ("9u", 9e-6), ("10u", 1e-5), ("15u", 1.5e-5),
    ("20u", 2e-5), ("30u", 3e-5), ("50u", 5e-5), ("70u", 7e-5), ("100u", 1e-4),
    ("200u", 2e-4), ("500u", 5e-4), ("1m", 1e-3), ("2m", 2e-3), ("5m", 5e-3),
    ("10m", 1e-2), ("20m", 2e-2), ("50m", 5e-2), ("100m", 1e-1), ("200m", 2e-1),
    ("500m", 5e-1), ("end", END_SAMPLE_S),
)
# Observed intact cells: the observed node and its plate. Each is a witness that
# sees its class's WL, BL and PL voltages through unity-gain copies, so it adds no
# load to the parent's lines (``witness``). ``far`` has every line at ground.
CLASSES = {
    "peer": ("cpi", "pl"),
    "col": ("colci", "upl"),
    "other": ("otherci", "otherpl"),
    "far": ("farci", "0"),
}
# Each observed cell's instance name, node and the parent's WL, BL and PL nodes.
OBSERVED = {
    "peer": ("peeri", "cpi", "pwl", "inh", "pl"),
    "col": ("coli", "colci", "uwl", "colbl", "upl"),
    "other": ("otheri", "otherci", "otherwl", "otherbl", "otherpl"),
    "far": ("fari", "farci", "0", "0", "0"),
}


def witness(name, model, loaded=False):
    """Deck lines of one observed cell.

    A ``loaded`` witness sits on the lines themselves and is then one of the
    word's peers; its gate is upstream of the word line's current sensor, so the
    parent's multiplied copy does not count it again.
    """
    inst, cn, wl, bl, pl = OBSERVED[name]
    lines = []
    if loaded:
        wl = "wl"
    else:
        copies = []
        for tag, node in (("w", wl), ("b", bl), ("p", pl)):
            if node != "0":
                lines.append(f"E{tag}{inst} {tag}{inst} 0 {node} 0 1")
                node = f"{tag}{inst}"
            copies.append(node)
        wl, bl, pl = copies
    return lines + [f"X{inst} {cn} {wl} {bl} 0 {model} w=8u nf=2 l=0.6u", f"C{inst} {cn} {pl} 1.232f"]


def integrator(name, rate):
    """Damage on 1 F at node ``name``; ``run`` holds it at zero in the operating point.

    The 1e15 Ohm path (the parent's ``bd_num_rdleak``) makes the node solvable
    and decays nothing on any simulated time scale. Without the gate the
    operating point would start the node at rate times 1e15.
    """
    return [f"B{name} 0 {name} I='v(run)*({rate})'", f"C{name} {name} 0 1", f"R{name} {name} 0 1e15"]


# Zero at the operating point, one from 2 ns on.
RUN = "Vrun run 0 PWL(0 0 1n 0 2n 1)"

# Parent instances whose access device takes the scaled-leakage card: the
# peers, which the DC bench reads intact at state 0, and the other classes.
SCALED = ("Xpeer ", "Xcol ", "Xother ", "Xfar ")  # observed cells take it in ``witness``
# Junction leakage parameters of the 10 V access device's core (A/m^2 and A/m).
LEAK_PARAMS = ("jsd", "jss", "jswd", "jswgd", "jswgs", "jsws")
# The parent's default gmin and the DC absolute current tolerance.
GMIN, ABSTOL = 1e-13, 1e-13

SPECS = {
    **{f"p{o}_{s}": {"analysis": "tran", "peers": n, "state": s} for o, n in PEERS.items() for s in STATES},
    "p176_intact_g12": {"analysis": "tran", "peers": 21, "state": "intact", "gmin": 1e-12},
    "p176_intact_g14": {"analysis": "tran", "peers": 21, "state": "intact", "gmin": 1e-14},
    "dc": {"analysis": "dc"},
    "dc_g12": {"analysis": "dc", "gmin": 1e-12},
    "dc_g14": {"analysis": "dc", "gmin": 1e-14},
    "dc_a14": {"analysis": "dc", "abstol": 1e-14},
    "dc_l10": {"analysis": "dc", "leak": 10},
    "dc_l100": {"analysis": "dc", "leak": 100},
}
KINDS = tuple(SPECS)
TRAN_KINDS = tuple(k for k, s in SPECS.items() if s["analysis"] == "tran")
DC_KINDS = tuple(k for k, s in SPECS.items() if s["analysis"] == "dc")
# The fleet admits a few launches at a time (the parent's finding).
IN_FLIGHT = 4
SUBMIT_BUDGET_S = 5400
TRAN_TIMEOUT_S = 600


def check_kinds(kinds):
    kinds = list(kinds)
    if not kinds or len(set(kinds)) != len(kinds) or set(kinds) - set(KINDS):
        raise ValueError(f"benches must be distinct names from {KINDS}: {kinds}")
    return kinds


def breakdown_params():
    """``breakdown_params.spice``'s .param lines, inlined, and the file's sha256.

    Copied at run time out of the one labelled source, never hand-typed: the
    batch worker cannot reach this checkout, so the deck carries the values.
    """
    text = PARAMS.read_text()
    lines = [ln for ln in text.splitlines() if ln.startswith(".param ")]
    if not lines:
        raise ValueError(f"no .param lines in {PARAMS}")
    return lines, deck_runner.sha256(PARAMS)


def leak_card(pdk, factor):
    """The 10 V access device's subcircuit again, with its junction leakage scaled.

    The subcircuit and its core model are copied out of the pinned PDK file at
    run time under new names; only ``LEAK_PARAMS`` of the core change, each
    multiplied by ``factor``. Everything else, the temperature laws included,
    is the PDK's.
    """
    text = (pdk.variant_dir / "libs.tech" / "ngspice" / "smbb000149.spice").read_text()
    match = re.search(
        r"^\.subckt nfet_10v0_asym d g s b .*?^\.ends nfet_10v0_asym\s*$", text, re.M | re.S
    )
    if not match:
        raise ValueError("nfet_10v0_asym subcircuit not found in the pinned PDK")
    block = match.group(0)
    model = re.search(r"^\.model nfet_10v0_asym_core\.\d+ nmos\s*$", block, re.M)
    if not model:
        raise ValueError("nfet_10v0_asym core model not found")
    card = block[model.start():]
    body = block[: model.start()]
    changed = 0
    out = []
    for line in card.splitlines():
        found = re.match(r"^\+ (jsd|jss|jswd|jswgd|jswgs|jsws)=(\S+)\s*$", line)
        if found:
            changed += 1
            line = f"+ {found[1]}={float(found[2]) * factor:.6g}"
        out.append(line)
    if changed != len(LEAK_PARAMS):
        raise ValueError(f"expected {len(LEAK_PARAMS)} leakage parameters, found {changed}")
    suffix = f"_l{factor:g}"
    card = "\n".join(out).replace("nfet_10v0_asym_core.", f"nfet_10v0_asym_core{suffix}.", 1)
    card = card.replace(".ends nfet_10v0_asym", f".ends nfet_10v0_asym{suffix}", 1)
    body = body.replace(".subckt nfet_10v0_asym ", f".subckt nfet_10v0_asym{suffix} ", 1)
    body = body.replace(" nfet_10v0_asym_core ", f" nfet_10v0_asym_core{suffix} ", 1)
    return f"* nfet_10v0_asym with junction leakage x{factor:g}\n{body}{card}\n", f"nfet_10v0_asym{suffix}"


def stimulus(spec):
    """The parent's transient logic with the pulse stretched to ``PULSE_S``.

    VPP rises as in the parent and stays up; the pin is not dropped afterwards,
    so the formed-bit fall the parent grades is not repeated here.
    """
    end = SELECT_OFF_NS
    lines = [
        "Evdd vdd 0 pin 0 1",
        "Vramp ramp 0 PWL(0 0 500n 0 6.5u 1)",
        "Bdrive drive 0 V='v(amp)*v(ramp)'",
        "Vconnect connected 0 PWL(0 1 100n 1 110n 0 400n 0 410n 1)",
        ".model connect sw(ron=0.01 roff=1e18 vt=0.5 vh=0.1)",
        "Srail drive rail connected 0 connect",
        "Fbank rail 0 Vufeed 510",
        f"Vsel sel 0 PWL(0 0 7u 0 {bench.SELECT_ON_NS}n 1 {end}n 1 {end + 200}n 0)",
        "Ben en 0 V='v(vdd)*v(sel)'",
        f"Vr r 0 PWL(0 1 6.75u 1 6.77u 0 {end + 700}n 0 {end + 720}n 1)",
        "Brd rd 0 V='v(vdd)*v(r)'",
        f"Vrst rst 0 PWL(0 1 6.9u 1 6.92u 0 {end + 280}n 0 {end + 300}n 1)",
        "Breset reset 0 V='v(vdd)*v(rst)'",
        "Bground gndbl 0 V='v(reset)*(1-v(r))'",
        f"Vearly early 0 PWL(0 1 6.90u 1 6.92u 0 {end + 205}n 0 {end + 225}n 1)",
        "Bclear clear 0 V='v(vdd)*v(early)*(1-v(r))'",
        f"Vused used 0 {1 if spec['state'] == 'formed' else 0}",
    ]
    # The parent's filament source carries nothing in ``intact``, forms the bit
    # over 10 ns at 9 us in ``formed``, and is driven by the bit's own damage
    # through a second source in ``model`` (``deck``).
    lines.append(
        f"Vgfil gfil 0 PWL(0 0 9u 0 9.01u {1 / bench.RF_LOW})"
        if spec["state"] == "formed"
        else "Vgfil gfil 0 0"
    )
    return lines


def replace_once(lines, old, new):
    """Replace the one line equal to ``old``; refuse if there is not exactly one."""
    hits = [i for i, line in enumerate(lines) if line == old]
    if len(hits) != 1:
        raise ValueError(f"expected exactly one line {old!r}, found {len(hits)}")
    lines[hits[0]] = new


def replace_block(lines, old, new):
    """Replace the one run of lines equal to ``old``; refuse if there is not exactly one.

    The parent's stimulus is swapped in the finished deck, never by patching the
    parent module: ``deck`` is called from several threads at once.
    """
    hits = [i for i in range(len(lines) - len(old) + 1) if lines[i : i + len(old)] == old]
    if len(hits) != 1:
        raise ValueError(f"expected exactly one block starting {old[0]!r}, found {len(hits)}")
    lines[hits[0] : hits[0] + len(old)] = new


def options(spec, analysis):
    gmin = spec.get("gmin", GMIN)
    abstol = spec.get("abstol", ABSTOL)
    if analysis == "dc":
        return f".options gmin={gmin:g} itl1=300 itl2=300 abstol={abstol:g} reltol=1e-4 bypass=0"
    return f".options gmin={gmin:g} method=gear itl4=100"


def deck(process, kind, variant_dir, backend="batch", temperatures=None, pdk=None):
    """``(body, request)`` of one deck: the parent's circuit with this bench's stimulus."""
    if kind not in SPECS:
        raise ValueError(kind)
    spec = SPECS[kind]
    analysis = spec["analysis"]
    temperatures = bench.check_temperatures(temperatures)
    supplies = TRAN_SUPPLIES if analysis == "tran" else bench.SUPPLIES
    body, request, _ = bench.deck(
        process, "tran" if analysis == "tran" else "dc", variant_dir, backend, temperatures
    )
    lines = body.splitlines()
    if analysis == "tran":
        replace_block(lines, bench.stimulus("tran"), stimulus(spec))
    option_lines = [i for i, line in enumerate(lines) if line.startswith(".options ")]
    if len(option_lines) != 1:
        raise ValueError("expected one .options line")
    lines[option_lines[0]] = options(spec, analysis)
    peers = spec.get("peers")
    if peers:
        # The parent's peer cell plus ``copies``. In ``formed`` the intact
        # witness is itself one of the word's peers, so one fewer is formed.
        copies = peers - (2 if spec["state"] == "formed" else 1)
        replace_once(lines, "Fpeer pl 0 Vpeerpl 20", f"Fpeer pl 0 Vpeerpl {copies}")
        replace_once(lines, "Fpeerwl wl 0 Vpeerwl 20", f"Fpeerwl wl 0 Vpeerwl {copies}")
        # Each plate line's own capacitance, 100 fF for the 22-cell word, is
        # assumed to follow the cell count.
        femtof = 100 * (peers + 1) / 22
        for line_name, node in (("Cline", "pl"), ("Culine", "upl")):
            replace_once(lines, f"{line_name} {node} 0 100f", f"{line_name} {node} 0 {femtof:g}f")
    params, params_sha = breakdown_params()
    leak_model = "nfet_10v0_asym"
    card = ""
    if spec.get("leak"):
        card, leak_model = leak_card(pdk, spec["leak"])
        for i, line in enumerate(lines):
            if line.startswith(SCALED):
                head, _, tail = line.partition(" nfet_10v0_asym ")
                lines[i] = f"{head} {leak_model} {tail}"
    extra = [
        f"* --- inlined from design/breakdown/breakdown_params.spice (sha256 {params_sha}) ---",
        *params,
        "* --- end inline ---",
    ]
    if card:
        extra.append(card)
    for name in OBSERVED:
        extra.extend(witness(name, leak_model, loaded=name == "peer" and spec.get("state") == "formed"))
    # The rate probes and damage integrators are transient-only: a behavioural
    # source equal to the exponential of a floating node's voltage makes the DC
    # operating point fall back to the solver's transient operating point, and a
    # damage integral has no DC meaning. The DC benches read the oxide and CN
    # voltages and the record forms the rate from them.
    for name, (cn, plate) in CLASSES.items():
        extra.append(f"Box{name} ox{name} 0 V='abs(v({plate})-v({cn}))'")
    if analysis == "tran":
        for name in CLASSES:
            extra.append(
                f"Brate{name} rate{name} 0 V='exp(min(bd_gam*(v(ox{name})/c1_bd_tox - bd_ebd), bd_num_xmax))/bd_tref'"
            )
        extra.append(RUN)
        for name in CLASSES:
            extra.extend(integrator(f"dmg{name}", f"v(rate{name})"))
        extra.append(
            "Bratebit ratebit 0 V='exp(min(bd_gam*(v(ox)/c1_bd_tox - bd_ebd), bd_num_xmax))/bd_tref'"
        )
    if analysis == "tran" and spec["state"] == "model":
        # The addressed bit forms when its own damage reaches 1, as af_breakdown
        # completes an event: the completion term runs the integral away once
        # the state rises. The state ramps over one unit of damage, about
        # 1.5 bd_tcomp, rather than the element's bd_num_dw, so the event is no
        # stiffer than the parent's 10 ns ramp. The filament is the parent's
        # -3sigma one. ``run`` keeps the completion term out of the operating
        # point, so the DC path on the node cannot jump to the formed solution.
        ramp = "min(max(v(dmgbit)-1,0),1)"
        state = f"(pow({ramp},2)*(3-2*{ramp}))"
        extra.extend(integrator("dmgbit", f"v(ratebit) + {state}/bd_tcomp"))
        extra.append(f"Bfmodel plate cn I='{state}*{1 / bench.RF_LOW:.10g}*(v(plate)-v(cn))'")
    elif analysis == "tran":
        extra.extend(integrator("dmgbit", "v(ratebit)"))
    lines += extra

    measurements = []

    def measure(name, expr, unit="V"):
        measurements.append({"name": name, "spice": f".meas {analysis} {name} {expr}", "unit": unit})

    nodes = ("pl", "wl", "inh", "bl", "rail", "cp", "cpi", "colcn", "colci", "othercn", "otherci", "farci", "ox")
    if analysis == "tran":
        for label, at in TIMES:
            for name in CLASSES:
                measure(f"{name}_ox_{label}", f"FIND v(ox{name}) AT={at:g}")
                measure(f"{name}_dmg_{label}", f"FIND v(dmg{name}) AT={at:g}")
            measure(f"bit_ox_{label}", f"FIND v(ox) AT={at:g}")
            measure(f"bit_dmg_{label}", f"FIND v(dmgbit) AT={at:g}")
            if label in (SHORT_PULSE, "end"):
                for node in nodes:
                    measure(f"{node}_{label}", f"FIND v({node}) AT={at:g}")
    else:
        # State 0 has intact peers and state 1 formed peers, the addressed bit intact in both.
        for state in (0, 1):
            for name in CLASSES:
                measure(f"{name}_ox_s{state}", f"FIND v(ox{name}) AT={state}")
                measure(f"{name}_cn_s{state}", f"FIND v({CLASSES[name][0]}) AT={state}")
            for node in nodes:
                measure(f"{node}_s{state}", f"FIND v({node}) AT={state}")
    request["measurements"] = measurements
    request["analysis"] = {
        "kind": analysis,
        "args": f"1u {STOP_NS * 1e-9:g} 0 1m" if analysis == "tran" else "vstate 0 1 1",
    }
    if analysis == "tran":
        request["options"]["timeout_s"] = TRAN_TIMEOUT_S
    request["corners"]["supply_v"] = {"vdd": [x for x, _ in supplies], "vamp": [y for _, y in supplies]}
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
