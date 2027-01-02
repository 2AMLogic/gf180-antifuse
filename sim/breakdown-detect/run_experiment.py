#!/usr/bin/env python3
"""sim/breakdown-detect/run_experiment.py -- the program leg's electrical signature at breakdown (issue #813).

Part 1 of 7 of the breakdown-detect front end (#783). Measures what a
detector on the program leg would see at breakdown, on the committed path,
over the assumed filament distribution and PVT. This part chooses no sensed
quantity and no circuit (parts 2 and 3); it records the intact-cell and the
post-breakdown value of each observable of the leg. The signature decks are submitted first:

  sig_bl     the committed path as wired: the pad (a DC source) -> program
             leg -> the selectors of the 3 x 3 -> site (1,1), `VDDH_I` riding
             on the pad. Eight copies of the path to a unit: the selected
             cell held intact, and forced formed at each filament draw
             z = -3 .. +3 of the assumed log-normal distribution.
  sig_pl     the same with the bench putting the leg's output on `PLG_I` and
             `BLG_I` at 0 V: the PL-driven comparison, labeled apart.

Part 3 (#815) adds fe_det (detector attached to each path), fe_lat (ideal
post-blank stimuli: the drop ramp to 0.65 V at 0.2 mV/ns, seven steps, the hold)
and fe_stress (intact path at first enable and re-enable). Run just these three
with --only fe_det,fe_lat,fe_stress, or the timing deck alone with --only fe_lat.

Each copy reads V(RB_TOP), V(BL), the switch drop, the ballast drop and the
leg current in its two branches (the VPP feed, the BL branch) before the
pulse, at 16 instants through the 50 ns after PROG_EN, and over the edge
window (the first 10 ns) and the settled window (40 .. 50 ns). A voltage is
read at the instant; a current is a window mean, never a point reading (the
trapezoidal ring). Each signature deck is a `klt sim` request submitted to the batch
fleet over 5 MOS sections x 3 temperatures x 3 VDD x 5 pad voltages.

Single-corner local probe (records nothing):

    python3 sim/breakdown-detect/run_experiment.py --probe sig_bl [--corner PROCESS:TEMP] [--point N]

Full record on the batch fleet (never a local grid):

    python3 sim/breakdown-detect/run_experiment.py [--only DECK,...] [--note TEXT]
    python3 sim/breakdown-detect/run_experiment.py --resume RECORD_ID
    python3 sim/breakdown-detect/run_experiment.py --render RECORD_ID   # then --publish RECORD_ID

The library itself lives in the siblings model.py (constants, the settling
and separation rules, saved-report loaders), benches.py (deck and request
builders) and render.py (the record renderer); this file is the CLI driver.

stdlib only; needs `klt` on PATH and a gf180mcuD install the PDK resolver
finds (sim/harness/pdk.py).
"""


from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness import deck_runner as DR  # noqa: E402
from harness import klt as K  # noqa: E402
from harness import numfmt as NF  # noqa: E402
from harness.modload import load_module  # noqa: E402

# The library siblings are loaded once each under fixed unique names (never a
# bare `import`, which under python3 -I has no script dir on sys.path and
# would collide in sys.modules with other experiments' sibling modules).
# model first: benches.py and render.py reuse the already-loaded copy from sys.modules.
M = load_module(THIS_DIR / "model.py", "sim_bd_model")
DECKS = load_module(THIS_DIR / "benches.py", "sim_bd_benches")
RENDER = load_module(THIS_DIR / "render.py", "sim_bd_render")


# This module is the deck-runner's view of the experiment: sim/harness/deck_runner.py
# reads M, DECKS, RENDER, THIS_DIR and REPO_ROOT through it and calls the hooks below.
RUNNER = sys.modules[__name__]


# ---------------------------------------------------------------------------
# What a record is hashed and checked on
# ---------------------------------------------------------------------------

def inputs(pdk=None) -> dict[str, Path]:
    """The files a record's evidence is hashed on, by the key they are recorded under."""
    return {p.relative_to(REPO_ROOT).as_posix(): p for p in M.INPUTS}


def inputs_for_decks(pdk, deck_names) -> dict[str, Path]:
    sources = inputs(pdk)
    if set(deck_names).intersection(M.FE_DECKS):
        sources[M.FE_NETLIST.relative_to(REPO_ROOT).as_posix()] = M.FE_NETLIST
    return sources


def input_hashes(pdk=None) -> dict[str, str]:
    return DR.input_hashes(RUNNER, pdk)


def provenance_extras(pdk, params: dict) -> dict:
    """What this experiment records beyond the deck-runner's common provenance."""
    return {"parent": M.PARENT,
            "geometry": {"drawn": M.RPSM.drawn_geometry(), "access_widths": M.RPSM.access_widths()},
            "breakdown_params": params, "filament_ohms": M.formed_ohms(params),
            "pad_v": list(M.PAD_V), "vdd_v": list(M.VDD_V), "z_sigmas": list(M.Z_SIGMAS),
            "samples_ns": list(M.SAMPLES_NS), "settle_fraction": M.SETTLE_FRACTION}


def provenance(pdk, params: dict, decks) -> str:
    """The run's `run-provenance.json`."""
    issue = 815 if all(d.kind == "fe" for d in decks) else M.ISSUE
    if all(d.name in M.CAPTURE_DECKS for d in decks):
        issue = M.CAPTURE_ISSUE
    return DR.provenance(RUNNER, pdk, params, decks=decks, issue=issue)


def evidence_problem(res) -> str | None:
    """Why a deck's saved reports are not evidence; None when every expected unit passed with every reading."""
    problem = res.matrix_problem()
    if res.unconverged:
        problem = f"{res.name}: unconverged units {', '.join(res.unconverged)}"
    if problem:
        return problem
    for row in res.rows:
        if not row.has_readings:
            missing = sorted(n for n in row.required_names if row.get(n) is None)
            return f"{res.name} {M.setting(row)}: {len(missing)} missing measurement(s): " + ", ".join(missing[:5])
        if res.name == "fe_lat":
            for node, axis in (("r_vdd", "vdd"), ("r_vpp", "vpp"), ("r_bl", "vpp")):
                if abs(row.get(node) - row.supply[axis]) > 1e-5:
                    return f"{res.name} {M.setting(row)}: measured {node} differs from requested {axis}"
    return None


def saved_results(root: Path, names) -> dict:
    """Every recorded deck's saved reports: one that was never staged has no unit and fails the matrix check."""
    results = {name: M.load_deck(name, root / name) for name in names}
    for name, result in results.items():
        if name not in M.FE_DECKS:
            continue
        body = (root / name / "body.spice").read_bytes()
        digest = hashlib.sha256(body).hexdigest()
        if any(job.get("netlist_sha256") not in (None, digest) for job in result.jobs):
            raise ValueError(f"{name}: saved body.spice differs from the simulated netlist")
        lines = body.decode().splitlines()
        if name == "fe_lat" and any(line.startswith("BRB_R ") and line.endswith(", 0.52)'") for line in lines):
            for row in result.rows:
                row.ramp_samples_ns = M.FE_RAMP_052_NS
        options = [option for line in lines if line.lower().startswith(".options ")
                   for option in line.split()[1:]]
        if not any(option.lower().startswith("gmin=") for option in options):
            raise ValueError(f"{name}: missing gmin in saved body.spice")
        result.solver_options = " ".join(options)
    return results


def request_units(deck, pdk, _params: dict, bdir: Path) -> tuple[dict[str, str], dict[str, dict]]:
    """Build one circuit body and request; the parsed parameters are used by provenance."""
    files, meas, supply = DECKS.build(deck, pdk, bdir)
    return files, {sfx: DECKS.request(pdk, deck, meas, supply, proc=sfx.lstrip("_") or None)
                   for sfx in deck.request_suffixes}


# ---------------------------------------------------------------------------
# Execution: the deck-runner lifecycle (sim/harness/deck_runner.py)
# ---------------------------------------------------------------------------

def stage(deck, pdk, params: dict, bdir: Path) -> dict[str, dict] | None:
    """Stage the deck's request under the empty suffix, or return None if saved inputs would change."""
    return DR.stage(RUNNER, deck, pdk, params, bdir=bdir)


def submit(deck, bdir: Path, suffix: str = "") -> tuple[str, str | None]:
    """One request to the batch fleet (its own capacity wait); -> (status, error)."""
    return DR.submit(RUNNER, deck, bdir, suffix)


def probe(pdk, name: str, pick: str | None, point: int = 0) -> int:
    """ONE corner of ONE deck, locally -- a debug probe, not evidence.

    ``point`` selects the supply setting (0 = the first, -1 = the last).
    """
    try:
        deck = M.fe_deck(name)
    except KeyError as e:
        print(f"ERROR: {e.args[0]}", file=sys.stderr)
        return 2
    work = THIS_DIR / ".work" / f"probe-{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    work.mkdir(parents=True)
    os.environ["PDK_ROOT"] = str(pdk.variant_dir.parent)
    files, meas, supply = DECKS.build(deck, pdk, work)
    for fname, text in files.items():
        (work / fname).write_text(text)
    n = len(next(iter(supply.values())))
    req = DECKS.request(pdk, deck, meas, {k: v[point % n:point % n + 1] for k, v in supply.items()})
    proc, temp = (pick.split(":") + [None, None])[:2] if pick else (None, None)
    req["corners"]["process"] = [p for p in req["corners"]["process"] if proc is None or p["name"] == proc][:1]
    req["corners"]["temperature_c"] = [float(temp) if temp else 27.0]
    req["backend"] = "local"
    (work / "request.json").write_text(json.dumps(req, indent=2))
    report, err = K.run_klt(work / "request.json", work / "klt", "local", klt_cmd=M.BM.KLT_CMD)
    if report is None or "corners" not in report:
        print(f"probe {name}: klt failed: {err or report}")
        return 1
    c = report["corners"][0]
    bad = [m["name"] for m in c["measurements"] if m["value"] is None]
    print(f"probe {name}: {c['corner_id']} status={c['status']} "
          f"{len(c['measurements']) - len(bad)}/{len(c['measurements'])} measurements; work dir {work}")
    if bad:
        print(f"   without a value: {bad[:12]}{' ...' if len(bad) > 12 else ''}")
    v = {m["name"].lower(): m["value"] for m in c["measurements"]}
    show = lambda x: "n/a" if x is None else NF.sci(x)  # noqa: E731
    for diag in c.get("diagnostics") or []:
        print("   DIAG", json.dumps(diag)[:400])
    if deck.kind == "fe":
        for key in ("r_vdd", "r_vpp", "r_bl", "in_bd_mx100", "vdd_mx", "iq_vpp", "ion_vdd"):
            if key in v:
                print(f"   {key}: {show(v[key])}")
        res = M.DeckResult(name, c["status"], rows=M.rows_of(name, report))
        return 0 if res.ok and not bad else 1
    print("   copy  observable  pre | edge min .. max | 0.5, 1, 2, 5, 10, 20 ns | settled min .. max | 50 ns | settled avg (currents)")
    for tag, _formed, z in M.copies():
        for o in M.OBS:
            g = lambda sfx: v.get(f"{tag}_{o.key}_{sfx}")  # noqa: E731
            print(f"   {tag:4s}  {o.key}  {show(g('pre'))} | {show(g('emn'))} .. {show(g('emx'))} | "
                  + ", ".join(show(g(M.ttag(s))) for s in (0.5, 1.0, 2.0, 5.0, 10.0, 20.0))
                  + f" | {show(g('smn'))} .. {show(g('smx'))} | {show(g(M.DEADLINE_TAG))} | {show(g('sav'))}")
        print(f"        CN {show(v.get(f'{tag}_vcn'))}  driven-side terminal {show(v.get(f'{tag}_vcell'))}")
    return 0 if c["status"] == "pass" else 1


def capture_client_ok() -> bool:
    """Whether the klt client on the command line acts on the capture decks' batch settings; says why not."""
    problem = M.capture_client_problem(DR.klt_version(RUNNER))
    if problem:
        print(f"ERROR: {problem} (see \"Running the capture decks\" in sim/breakdown-detect/README.md)",
              file=sys.stderr)
    return problem is None


def submitted_decks(args) -> set[str]:
    """The decks a run may submit: the named ones, else a resumed run's recorded ones, else the whole plan."""
    if args.only:
        return set(args.only.split(","))
    if args.resume:
        try:
            return set(json.loads((THIS_DIR / "corners" / args.resume / "run-provenance.json").read_text())["decks"])
        except (OSError, ValueError, KeyError):
            return set()                 # DR.run refuses the unreadable run and says why
    return {d.name for d in M.plan()}


def run(pdk, args) -> int:
    """Stage, submit and read back the plan's decks; write and publish the record unless deferred."""
    if submitted_decks(args).intersection(M.CAPTURE_DECKS) and not capture_client_ok():
        return 3
    params = M.RPSM.breakdown_params()
    return DR.run(RUNNER, pdk, args, params)


def finish(rid: str, note: str | None, complete: bool = True, *, pdk=None) -> int:
    """Write the record from the run directory's saved reports, then publish the run."""
    return DR.finish(RUNNER, rid, note, complete, pdk=pdk)


def publish(rid: str) -> int:
    """Store a rendered, unpublished run; the record and the snapshot must already exist."""
    return DR.publish(RUNNER, rid)


def run_dir_for_rendering(rid: str, *, store_dest: Path | None = None) -> Path:
    """Read an unpublished run from its directory and a published run from its manifest."""
    return DR.run_dir_for_rendering(RUNNER, rid, store_dest=store_dest,
                                    extra_names={f"{name}/body.spice" for name in M.FE_DECKS})


def render_only(rid: str, note: str | None, complete: bool = True, *, correction: bool = False,
                pdk=None) -> int:
    """Render the recorded inputs. A correction cites the original manifest and frozen snapshot."""
    return DR.render_only(RUNNER, rid, note, complete, correction=correction, pdk=pdk)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdk-root", default=None)
    ap.add_argument("--klt", default="klt", help="klt command (space-separated)")
    ap.add_argument("--check-env", action="store_true", help="verify klt, the PDK and the parameter file, then exit")
    ap.add_argument("--probe", metavar="DECK", help="one corner of one deck locally (debug probe; records nothing)")
    ap.add_argument("--corner", default=None, metavar="PROCESS:TEMP", help="--probe corner (default: first process, 27 C)")
    ap.add_argument("--point", type=int, default=0, metavar="N", help="--probe supply setting (0 first, -1 last)")
    ap.add_argument("--only", default=None, metavar="DECK,...", help="submit only these decks")
    ap.add_argument("--workers", type=int, default=1,
                    help="concurrent deck submits to the fleet (never local simulation)")
    ap.add_argument("--note", default=None, help="free-text run note carried into the record")
    ap.add_argument("--resume", default=None, metavar="RECORD_ID")
    ap.add_argument("--defer", action="store_true",
                    help="submit and collect only; finish the record later with --render and --publish")
    ap.add_argument("--publish", default=None, metavar="RECORD_ID",
                    help="store a rendered, unpublished run in the evidence store")
    render_modes = ap.add_mutually_exclusive_group()
    render_modes.add_argument("--correct", metavar="RECORD_ID", help="append a corrected record using the published run")
    render_modes.add_argument("--render", default=None, metavar="RECORD_ID",
                    help="(re)write records/RECORD_ID.md from the saved reports; runs no simulation")
    args = ap.parse_args(argv)
    if args.render or args.correct:
        return render_only(args.render or args.correct, args.note, correction=bool(args.correct))
    pdk, _base, rc = M.BM.check_environment(args.klt, args.pdk_root)
    if rc:
        return rc
    print(f"PDK: {pdk.variant} at {pdk.variant_dir} (open_pdks {pdk.revision})")
    if args.check_env:
        M.RPSM.breakdown_params()        # refuses a parameter file that fails its provenance checks
        if not capture_client_ok():
            return 3
        print("klt + PDK + parameter file OK.")
        return 0
    if args.probe:
        return probe(pdk, args.probe, args.corner, args.point)
    if args.publish:
        return publish(args.publish)
    return run(pdk, args)


if __name__ == "__main__":
    raise SystemExit(main())
