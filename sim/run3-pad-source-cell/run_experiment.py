#!/usr/bin/env python3
"""sim/run3-pad-source-cell/run_experiment.py -- Run 3 demo cell with the VPP pad as source (issue #770).

Re-measures, on the Run 3 `array_3x3` cell as drawn, the three findings the
Judge review of PR #640 (2026-12-02) raised against the nine-bit demo cell:

  1. access-device terminal stress in the post-breakdown hold,
  2. the hold current against PR #640's proposed 270 uA switched load,
  3. the 50 ns programming endpoint's sensitivity to the VPP pin rise time.

Every deck drives the cell from an ideal source at the ballast input (what a
bench holds on the VPP pad; no on-die pump) and is a `klt sim` request
submitted to the batch fleet. The decks, in the order `plan()` submits them:

  hold_pl, hold_bl       forced-formed filament ladder, both access widths and
                         both leaves, pin 9.50 .. 10.0 V; PL-driven (PR #640's
                         bench orientation, WL 3.3 / 5.0 V) and BL-driven (the
                         committed demo under its `ride` gate drive).
  end_<o>_<a>_<g>_v<V>   the 50 ns endpoint at the fixed 0.999 quantile: 9.65 V
                         (PR #640's upper target) and the 9.50 V control, pin
                         rise 10 ps .. 5 ns.
  end_mc_<o>_drawn_<g>_v9p65   the same endpoint as a Monte Carlo over the
                         breakdown quantile and filament draw, rise 10 ps /
                         1 ns / 3 ns, one request per process corner.
  pad_end, pad_hold      the committed path at schematic level: the pad as a DC
                         source, the sequencer's PROG_EN step, `program_leg`,
                         the `ls_hv06` / `pg_n06` selectors, the nine drawn
                         cells; VDD 2.97 / 3.30 / 3.63 V.

Single-corner local probe (records nothing):

    python3 sim/run3-pad-source-cell/run_experiment.py --probe DECK [--corner PROCESS:TEMP]

Full record on the batch fleet (never a local grid):

    python3 sim/run3-pad-source-cell/run_experiment.py [--only DECK,...] [--note TEXT]
    python3 sim/run3-pad-source-cell/run_experiment.py --resume RECORD_ID
    python3 sim/run3-pad-source-cell/run_experiment.py --render RECORD_ID   # then --publish RECORD_ID

The library itself lives in the siblings model.py (constants, statistics,
saved-report loaders), benches.py (deck and request builders) and render.py
(the record renderer); this file is the CLI driver and re-exports their
surface, so loading run_experiment.py as a library keeps every attribute
unchanged.

stdlib only; needs `klt` on PATH and a gf180mcuD install the PDK resolver
finds (sim/harness/pdk.py).
"""


from __future__ import annotations

import argparse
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
from harness.modload import facade_hooks, load_module  # noqa: E402

# The library siblings are loaded once each under fixed unique names (never a
# bare `import`, which under python3 -I has no script dir on sys.path and
# would collide in sys.modules with other experiments' sibling modules).
# model first: benches.py and render.py reuse the already-loaded copy from sys.modules.
M = load_module(THIS_DIR / "model.py", "sim_rps_model")
DECKS = load_module(THIS_DIR / "benches.py", "sim_rps_benches")
RENDER = load_module(THIS_DIR / "render.py", "sim_rps_render")


# Library surface of model.py/benches.py/render.py, read through live (see modload.facade_hooks).
__getattr__, __dir__ = facade_hooks(globals(), M, DECKS, RENDER)

# This module is the deck-runner's view of the experiment: sim/harness/deck_runner.py
# reads M, DECKS, RENDER, THIS_DIR and REPO_ROOT through it and calls the hooks below.
RUNNER = sys.modules[__name__]


# ---------------------------------------------------------------------------
# What a record is hashed and checked on
# ---------------------------------------------------------------------------

def inputs(pdk=None) -> dict[str, Path]:
    """The files a record's evidence is hashed on, by the key they are recorded under."""
    return {p.relative_to(REPO_ROOT).as_posix(): p for p in M.INPUTS}


def input_hashes(pdk=None) -> dict[str, str]:
    return DR.input_hashes(RUNNER, pdk)


def provenance_extras(pdk, params: dict) -> dict:
    """What this experiment records beyond the deck-runner's common provenance."""
    return {"geometry": {"drawn": M.drawn_geometry(), "access_widths": M.access_widths()},
            "breakdown_params": params}


def provenance(pdk, params: dict, decks) -> str:
    """The run's `run-provenance.json`."""
    return DR.provenance(RUNNER, pdk, params, decks=decks)


def evidence_problem(res) -> str | None:
    """None: this experiment's rows carry no engine diagnostic flags, so a saved report is read as it is."""
    return None


def request_units(deck, pdk, params: dict, bdir: Path) -> tuple[dict[str, str], dict[str, dict]]:
    """The deck's staged body and its request units: one per process corner for a Monte Carlo deck."""
    body, meas, supply = DECKS.build(deck, pdk, bdir, params)
    return {"body.spice": body}, DECKS.requests(deck, pdk, meas, supply, deck.t0)


def saved_results(root: Path, names) -> dict:
    """The recorded decks that were staged; a deck never staged reads "not run" in the record."""
    return {name: M.load_deck(name, root / name) for name in names if (root / name).is_dir()}


# ---------------------------------------------------------------------------
# Execution: the deck-runner lifecycle (sim/harness/deck_runner.py)
# ---------------------------------------------------------------------------

def has_report(bdir: Path, suffix: str, mc: bool) -> bool:
    """Whether one request unit of a deck holds its saved report (gzipped for a Monte Carlo deck)."""
    return DR.has_report(bdir, suffix, mc)


def stage(deck, pdk, params: dict, bdir: Path) -> dict[str, dict] | None:
    """{suffix: request} once the deck's files are staged write-once; None under a saved report they would change.

    Only a missing request is added under a saved report, so a partly collected
    Monte Carlo deck resumes where it stopped.
    """
    return DR.stage(RUNNER, deck, pdk, params, bdir=bdir, fill_saved=True)


def submit(deck, bdir: Path, suffix: str) -> tuple[str, str | None]:
    """One request to the batch fleet with the standing capacity wait; -> (status, error)."""
    return DR.submit(RUNNER, deck, bdir, suffix)


def probe(pdk, params: dict, name: str, pick: str | None) -> int:
    """ONE corner of ONE deck, locally -- a debug probe, not evidence."""
    deck = next((d for d in M.plan() if d.name == name), None)
    if deck is None:
        print(f"ERROR: unknown deck {name!r}; choose from {', '.join(d.name for d in M.plan())}",
              file=sys.stderr)
        return 2
    work = THIS_DIR / ".work" / f"probe-{time.strftime('%Y%m%d-%H%M%S')}-{name}"
    work.mkdir(parents=True)
    os.environ["PDK_ROOT"] = str(pdk.variant_dir.parent)
    body, meas, supply = DECKS.build(deck, pdk, work, params)
    (work / "body.spice").write_text(body)
    req = DECKS.request(pdk, meas, {k: v[:1] for k, v in supply.items()}, deck.t0)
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
    print(f"probe {name}: {c['corner_id']} status={c['status']}; work dir {work}")
    for m in c["measurements"]:
        print(f"   {m['name']} = {m['value']}")
    for d in c.get("diagnostics") or []:
        print("   DIAG", json.dumps(d)[:400])
    return 0 if c["status"] == "pass" else 1


def run(pdk, params: dict, args) -> int:
    """Stage, submit and read back the plan's decks; write and publish the record unless deferred."""
    return DR.run(RUNNER, pdk, args, params)


def finish(rid: str, note: str | None, complete: bool = True, *, pdk=None) -> int:
    """Write the record from the run directory's saved reports, then publish the run."""
    return DR.finish(RUNNER, rid, note, complete, pdk=pdk)


def publish(rid: str) -> int:
    """Store a rendered, unpublished run; the record and the snapshot must already exist."""
    return DR.publish(RUNNER, rid)


def run_dir_for_rendering(rid: str, *, store_dest: Path | None = None) -> Path:
    """Read an unpublished run from its directory and a published run from its manifest."""
    return DR.run_dir_for_rendering(RUNNER, rid, store_dest=store_dest)


def render_only(rid: str, note: str | None, complete: bool = True, *, pdk=None) -> int:
    """Write `records/<rid>.md` from the saved reports and the verified inputs; submits nothing."""
    return DR.render_only(RUNNER, rid, note, complete, pdk=pdk)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdk-root", default=None)
    ap.add_argument("--klt", default="klt", help="klt command (space-separated)")
    ap.add_argument("--check-env", action="store_true", help="verify klt, the PDK and the parameter file, then exit")
    ap.add_argument("--probe", metavar="DECK", help="one corner of one deck locally (debug probe; records nothing)")
    ap.add_argument("--corner", default=None, metavar="PROCESS:TEMP", help="--probe corner (default: first process, 27 C)")
    ap.add_argument("--only", default=None, metavar="DECK,...", help="submit only these decks")
    ap.add_argument("--workers", type=int, default=4, help="concurrent fleet submits (never local simulation)")
    ap.add_argument("--note", default=None, help="free-text run note carried into the record")
    ap.add_argument("--resume", default=None, metavar="RECORD_ID")
    ap.add_argument("--defer", action="store_true",
                    help="submit and collect only; finish the record later with --render and --publish")
    ap.add_argument("--publish", default=None, metavar="RECORD_ID",
                    help="store a rendered, unpublished run in the evidence store")
    ap.add_argument("--render", default=None, metavar="RECORD_ID",
                    help="(re)write records/RECORD_ID.md from the saved reports; runs no simulation")
    args = ap.parse_args(argv)
    pdk, _base, rc = M.BM.check_environment(args.klt, args.pdk_root)
    if rc:
        return rc
    print(f"PDK: {pdk.variant} at {pdk.variant_dir} (open_pdks {pdk.revision})")
    if args.check_env:
        print("klt + PDK + parameter file OK.")
        return 0
    params = M.breakdown_params()
    if args.probe:
        return probe(pdk, params, args.probe, args.corner)
    if args.render:
        return render_only(args.render, args.note)
    if args.publish:
        return publish(args.publish)
    return run(pdk, params, args)


if __name__ == "__main__":
    raise SystemExit(main())
