#!/usr/bin/env python3
"""sim/run3-test-path/run_experiment.py -- the Run 3 demo's bit-line test path (issue #781).

Answers the three "needs findings first" questions of the direct-resistance
measurement path and measures the committed path itself, each deck a `klt sim`
request submitted to the batch fleet. The decks, in the order `plan()` submits
them:

  pad_leak   the pad library's analog cell (gf180mcu_fd_io__asig_5p0): the
             pad node's leakage over pad bias, DVDD, three diode process
             sections and -40 / 27 / 125 C, attributed to its two clamps.
  sw_off     the committed pad -> program leg -> selectors -> drawn-cell path
             through one program pulse, the test path on the bit line with
             every enable low: what each of its seven switches sees, beside the
             bit line's own read-leg switch and selected column pass gate, at
             6.0 V and over PR #640's proposed 9.50 .. 10.0 V envelope.
  sw_held    the same pulse with every enable held high: the on-die gate
             (EN & ~PROG_EN) must keep every switch off.
  path_sch   the test path at schematic level: each switch's and each
             calibration rung's series resistance, and its own floor.
  path_pex   the same readings on the routed extraction (layout/test_path/pex).

Single-corner local probe (records nothing):

    python3 sim/run3-test-path/run_experiment.py --probe DECK [--corner PROCESS:TEMP] [--point N]

Full record on the batch fleet (never a local grid):

    python3 sim/run3-test-path/run_experiment.py [--only DECK,...] [--note TEXT]
    python3 sim/run3-test-path/run_experiment.py --resume RECORD_ID
    python3 sim/run3-test-path/run_experiment.py --render RECORD_ID   # then --publish RECORD_ID

The library itself lives in the siblings model.py (constants, limits,
statistics, saved-report loaders), benches.py (deck and request builders) and
render.py (the record renderer); this file is the CLI driver and re-exports
their surface, so loading run_experiment.py as a library keeps every attribute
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
M = load_module(THIS_DIR / "model.py", "sim_rtp_model")
DECKS = load_module(THIS_DIR / "benches.py", "sim_rtp_benches")
RENDER = load_module(THIS_DIR / "render.py", "sim_rtp_render")


# Library surface of model.py/benches.py/render.py, read through live (see modload.facade_hooks).
__getattr__, __dir__ = facade_hooks(globals(), M, DECKS, RENDER)

# This module is the deck-runner's view of the experiment: sim/harness/deck_runner.py
# reads M, DECKS, RENDER, THIS_DIR and REPO_ROOT through it and calls the hooks below.
RUNNER = sys.modules[__name__]


# ---------------------------------------------------------------------------
# What a record is hashed and checked on
# ---------------------------------------------------------------------------

def pad_library(pdk) -> Path:
    return pdk.variant_dir / M.PDK_IO_SPICE


def inputs(pdk=None) -> dict[str, Path]:
    """The committed inputs and, under its PDK-relative key, the pad library the copy is checked against."""
    if pdk is None:
        raise ValueError("the pad library is read from the resolved PDK, which was not given")
    return {**{p.relative_to(REPO_ROOT).as_posix(): p for p in M.INPUTS}, M.PDK_IO_SPICE: pad_library(pdk)}


def input_hashes(pdk=None) -> dict[str, str]:
    return DR.input_hashes(RUNNER, pdk)


def provenance_extras(pdk) -> dict:
    """What this experiment records beyond the deck-runner's common provenance."""
    M.check_pad_copy(pad_library(pdk).read_text())
    return {"limits": {"switch_limit_v": M.SWITCH_LIMIT_V, "gate_low_v": M.GATE_LOW_V,
                       "held_current_a": M.HELD_CURRENT_A, "resolution_a": M.RESOLUTION_A,
                       "intact_read_a": M.INTACT_READ_A}}


def provenance(pdk, decks) -> str:
    """The run's `run-provenance.json`."""
    return DR.provenance(RUNNER, pdk, decks=decks)


def evidence_problem(res) -> str | None:
    """A unit ngspice did not converge on is not evidence: klt passes it with a diagnostic."""
    if res.unconverged:
        return f"{res.name}: unconverged units {', '.join(res.unconverged)}"
    return None


def request_units(deck, pdk, bdir: Path) -> tuple[dict[str, str], dict[str, dict]]:
    """The deck's staged files and its request units: one circuit body, one request."""
    files, meas, supply = DECKS.build(deck, pdk, bdir)
    return files, {"": DECKS.request(pdk, deck, meas, supply)}


def saved_results(root: Path, names) -> dict:
    """The recorded decks that were staged; a deck never staged reads "not run" in the record."""
    return {name: M.load_deck(name, root / name) for name in names if (root / name).is_dir()}


# ---------------------------------------------------------------------------
# Execution: the deck-runner lifecycle (sim/harness/deck_runner.py)
# ---------------------------------------------------------------------------

def stage(deck, pdk, bdir: Path) -> dict[str, dict] | None:
    """Stage the deck's request under the empty suffix, or return None if saved inputs would change."""
    return DR.stage(RUNNER, deck, pdk, bdir=bdir)


def submit(deck, bdir: Path, suffix: str = "") -> tuple[str, str | None]:
    """One request to the batch fleet (its own capacity wait); -> (status, error)."""
    return DR.submit(RUNNER, deck, bdir, suffix)


def probe(pdk, name: str, pick: str | None, point: int = 0) -> int:
    """ONE corner of ONE deck, locally -- a debug probe, not evidence.

    ``point`` selects the supply setting (0 = the first, -1 = the last).
    """
    deck = next((d for d in M.plan() if d.name == name), None)
    if deck is None:
        print(f"ERROR: unknown deck {name!r}; choose from {', '.join(d.name for d in M.plan())}",
              file=sys.stderr)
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
    for m in c["measurements"]:
        print(f"   {m['name']} = {m['value']}")
    for d in c.get("diagnostics") or []:
        print("   DIAG", json.dumps(d)[:400])
    return 0 if c["status"] == "pass" else 1


def run(pdk, args) -> int:
    """Stage, submit and read back the plan's decks; write and publish the record unless deferred."""
    return DR.run(RUNNER, pdk, args)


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
    ap.add_argument("--check-env", action="store_true", help="verify klt, the PDK and the pad copy, then exit")
    ap.add_argument("--probe", metavar="DECK", help="one corner of one deck locally (debug probe; records nothing)")
    ap.add_argument("--corner", default=None, metavar="PROCESS:TEMP", help="--probe corner (default: first process, 27 C)")
    ap.add_argument("--point", type=int, default=0, metavar="N", help="--probe supply setting (0 first, -1 last)")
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
        M.check_pad_copy(pad_library(pdk).read_text())
        print("klt + PDK + pad copy OK.")
        return 0
    if args.probe:
        return probe(pdk, args.probe, args.corner, args.point)
    if args.render:
        return render_only(args.render, args.note, pdk=pdk)
    if args.publish:
        return publish(args.publish)
    return run(pdk, args)


if __name__ == "__main__":
    raise SystemExit(main())
