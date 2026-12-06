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
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness import evidence_store as ES  # noqa: E402
from harness import klt as K  # noqa: E402
from harness import report as R  # noqa: E402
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


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------

def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def klt_version() -> str:
    try:
        return subprocess.run([*M.BM.KLT_CMD, "--version"], capture_output=True, text=True,
                              timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def pad_library(pdk) -> Path:
    return pdk.variant_dir / M.PDK_IO_SPICE


def input_hashes(pdk) -> dict[str, str]:
    paths = [*M.INPUTS, pad_library(pdk)]
    return {p.relative_to(REPO_ROOT).as_posix() if p.is_relative_to(REPO_ROOT) else M.PDK_IO_SPICE:
            sha256(p) for p in paths}


def provenance(pdk, decks) -> str:
    M.check_pad_copy(pad_library(pdk).read_text())
    return json.dumps({
        "git_sha": R.git_short_sha(REPO_ROOT), "dirty": R.git_is_dirty(REPO_ROOT),
        "issue": M.ISSUE, "klt_version": klt_version(),
        "pdk": {"variant": pdk.variant, "revision": pdk.revision},
        "inputs": input_hashes(pdk), "decks": [d.name for d in decks],
        "limits": {"switch_limit_v": M.SWITCH_LIMIT_V, "gate_low_v": M.GATE_LOW_V,
                   "held_current_a": M.HELD_CURRENT_A, "resolution_a": M.RESOLUTION_A,
                   "intact_read_a": M.INTACT_READ_A},
    }, indent=2, sort_keys=True) + "\n"


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def persist(bdir: Path, report: dict) -> None:
    """Write ONE parsed klt report write-once in its committed form with its sha256 sidecar."""
    text, full_sha = R.klt_report_payload(report, indent=2)
    R.write_once(bdir / "report.json", text)
    R.write_once(bdir / "report.json.sha256", full_sha + "\n")


def stage(deck, pdk, bdir: Path) -> dict | None:
    """Write the deck's files and request; -> the request, or None.

    A resume never rewrites the inputs of a saved report. When the deck
    already holds one, its files are regenerated and must be byte-identical
    (None if they are not). A deck directory without any report is an
    interrupted attempt and is staged afresh.
    """
    files, meas, supply = DECKS.build(deck, pdk, bdir)
    files["request.json"] = json.dumps(DECKS.request(pdk, deck, meas, supply), indent=2) + "\n"
    if (bdir / "report.json").is_file():
        for name, text in files.items():
            path = bdir / name
            if not path.is_file() or path.read_bytes() != text.encode():
                return None
        return json.loads(files["request.json"])
    if bdir.exists():
        shutil.rmtree(bdir)        # an attempt that never produced a report
    for name, text in files.items():
        R.write_once(bdir / name, text)
    return json.loads(files["request.json"])


def submit(deck, bdir: Path) -> tuple[str, str | None]:
    """One request to the batch fleet (its own capacity wait); -> (status, error)."""
    t0 = time.time()
    report, err = K.run_klt(bdir / "request.json", bdir / ".work" / "klt", None,
                            klt_cmd=M.BM.KLT_CMD, retry=K.BACKOFF)
    status = "submit-error"
    if report is not None:
        status = report.get("status", "error")
        if status not in ("pass", "pass_partial") and report.get("error"):
            err = err or json.dumps(report["error"])[:2000]
        persist(bdir, report)
    remote = ((report or {}).get("environment") or {}).get("remote") or {}
    job = remote.get("job_id") or remote.get("batch_job_id") or ", ".join(
        str(s.get("job_id")) for s in (remote.get("fleet") or []) if isinstance(s, dict))
    print(f"   {deck.name}: {status} ({time.time() - t0:.0f}s, job {job})"
          + (f" ERROR {str(err)[:300]}" if err and status not in ("pass", "pass_partial") else ""),
          flush=True)
    if status not in ("pass", "pass_partial") and not M.report_paths(bdir):
        R.write_once(bdir / "submit-error.txt", str(err) + "\n")
    return status, err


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
    rid = args.resume or R.allocate_record_id(THIS_DIR, REPO_ROOT)
    root = THIS_DIR / "corners" / rid
    record = THIS_DIR / "records" / f"{rid}.md"
    if record.exists():
        print(f"ERROR: record {rid} already exists; start a new record", file=sys.stderr)
        return 2
    only = {x for x in (args.only or "").split(",") if x}
    unknown = only - {d.name for d in M.plan()}
    if unknown:
        print(f"ERROR: unknown deck(s) {sorted(unknown)}", file=sys.stderr)
        return 2
    decks = [d for d in M.plan() if not only or d.name in only]
    os.environ["PDK_ROOT"] = str(pdk.variant_dir.parent)   # stage the exact resolved model tree
    if args.resume:
        if not (root / "run-provenance.json").is_file():
            print(f"ERROR: no run-provenance.json under {rid}; refusing to resume", file=sys.stderr)
            return 2
    else:
        root.mkdir(parents=True, exist_ok=False)
        R.write_once(root / "run-provenance.json", provenance(pdk, decks))
    print(f"== record {rid}: {len(decks)} deck(s)")
    results, todo, rc, failed = {}, [], 0, set()
    for deck in decks:
        bdir = root / deck.name
        req = stage(deck, pdk, bdir)
        if req is None:
            print(f"ERROR: {deck.name} holds a saved report whose deck or request would change; a resume "
                  "never rewrites one -- start a new record", file=sys.stderr)
            return 2
        if M.report_paths(bdir):
            res = M.load_deck(deck.name, bdir)
            if not res.ok:
                print(f"ERROR: {deck.name} holds a report that did not pass ({res.status}); a resume never "
                      "rewrites one -- start a new record", file=sys.stderr)
                return 2
            results[deck.name] = res
            print(f"   {deck.name}: {res.status} (saved report reused)", flush=True)
            continue
        todo.append(deck)
    t_start = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:      # fleet submits, not local simulation
        futures = {ex.submit(submit, deck, root / deck.name): deck for deck in todo}
        for fut in futures:
            status, _err = fut.result()
            if status not in ("pass", "pass_partial"):
                rc = 1
                failed.add(futures[fut].name)
        for deck in todo:      # every report is on disk before it is read
            results[deck.name] = M.load_deck(deck.name, root / deck.name)
            if results[deck.name].unconverged:     # klt passes such a unit; it is still not evidence
                rc = 1
                failed.add(deck.name)
    print(f"== record {rid}: {len(results)} deck result(s) in {time.time() - t_start:.0f}s", flush=True)
    if failed:
        print(f"ERROR: deck(s) without a passing report: {', '.join(sorted(failed))}; the record is NOT "
              "written -- fix the cause, `--resume` this record id, or start a new record", file=sys.stderr)
        return rc
    if args.defer:
        return rc          # the reports stay under corners/<rid>; --render and --publish finish the record
    rc |= finish(rid, args.note, complete=not only)
    return rc


def finish(rid: str, note: str | None, complete: bool = True) -> int:
    """Write the record from the run directory's saved reports, then publish the run."""
    rc = render_only(rid, note, complete=complete)
    if rc:
        return rc
    return ES.publish_for_runner(M.EXPERIMENT, rid, THIS_DIR / "corners" / rid, REPO_ROOT)


def publish(rid: str) -> int:
    """Store a rendered, unpublished run; the record and the snapshot must already exist."""
    if not (THIS_DIR / "records" / f"{rid}.md").is_file():
        print(f"ERROR: records/{rid}.md does not exist; --render first", file=sys.stderr)
        return 2
    return ES.publish_for_runner(M.EXPERIMENT, rid, THIS_DIR / "corners" / rid, REPO_ROOT)


def run_dir_for_rendering(rid: str) -> Path:
    """Where a re-render reads: the run directory while it still holds named files, else the store.

    A published run is fetched back selectively -- its provenance and each
    deck's report, the files a render reads -- because the whole run is
    thousands of objects, one `klt artifact get` each.
    """
    root = THIS_DIR / "corners" / rid
    if not ES.manifest_path(REPO_ROOT, M.EXPERIMENT, rid).is_file():
        return root
    if root.exists() and any(p.is_file() and ES.WORK_DIR_NAME not in p.relative_to(root).parts
                             for p in root.rglob("*")):
        return root
    dest = ES.scratch_dir(REPO_ROOT, M.EXPERIMENT, rid) / "fetched"
    ES.fetch_run(M.EXPERIMENT, rid, REPO_ROOT, dest=dest, names={"run-provenance.json"})
    decks = json.loads((dest / "run-provenance.json").read_text())["decks"]
    ES.fetch_run(M.EXPERIMENT, rid, REPO_ROOT, dest=dest, names={f"{name}/report.json" for name in decks})
    return dest


def render_only(rid: str, note: str | None, complete: bool = True) -> int:
    """Write `records/<rid>.md` from the saved reports; submits nothing."""
    record = THIS_DIR / "records" / f"{rid}.md"
    if record.exists():
        print(f"ERROR: record {rid} already exists", file=sys.stderr)
        return 2
    root = run_dir_for_rendering(rid)
    prov_path = root / "run-provenance.json"
    if not prov_path.is_file():
        print(f"ERROR: no run-provenance.json for {rid}", file=sys.stderr)
        return 2
    prov = json.loads(prov_path.read_text())
    results = {}
    for name in prov["decks"]:
        if (root / name).is_dir():
            results[name] = M.load_deck(name, root / name)
            if results[name].unconverged:
                print(f"ERROR: {name} has {len(results[name].unconverged)} unit(s) that did not converge "
                      f"({', '.join(results[name].unconverged[:3])}...); the record is NOT written", file=sys.stderr)
                return 1
    if not results:
        print(f"ERROR: no deck report for {rid}; nothing written", file=sys.stderr)
        return 2
    snap = THIS_DIR / "netlist-snapshots" / f"{rid}.spice"
    if not snap.exists():
        R.write_once(snap, DECKS.snapshot())
    R.write_once(record, RENDER.render(rid, results, prov, note, complete=complete and len(results) == len(prov["decks"])))
    print(f"re-rendered {record.relative_to(REPO_ROOT)} from {len(results)} deck result(s)")
    return 0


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
        return render_only(args.render, args.note)
    if args.publish:
        return publish(args.publish)
    return run(pdk, args)


if __name__ == "__main__":
    raise SystemExit(main())
