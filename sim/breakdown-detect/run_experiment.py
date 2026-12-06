#!/usr/bin/env python3
"""sim/breakdown-detect/run_experiment.py -- the program leg's electrical signature at breakdown (issue #813).

Part 1 of 7 of the breakdown-detect front end (#783). Measures what a
detector on the program leg would see at breakdown, on the committed path,
over the assumed filament distribution and PVT. This part chooses no sensed
quantity and no circuit (parts 2 and 3); it records the intact-cell and the
post-breakdown value of each observable of the leg. The decks, in the order
`plan()` submits them:

  sig_bl     the committed path as wired: the pad (a DC source) -> program
             leg -> the selectors of the 3 x 3 -> site (1,1), `VDDH_I` riding
             on the pad. Eight copies of the path to a unit: the selected
             cell held intact, and forced formed at each filament draw
             z = -3 .. +3 of the assumed log-normal distribution.
  sig_pl     the same with the bench putting the leg's output on `PLG_I` and
             `BLG_I` at 0 V: the PL-driven comparison, labeled apart.

Each copy reads V(RB_TOP), V(BL), the switch drop, the ballast drop and the
leg current in its two branches (the VPP feed, the BL branch) before the
pulse, at 16 instants through the 50 ns after PROG_EN, and over the edge
window (the first 10 ns) and the settled window (40 .. 50 ns). A voltage is
read at the instant; a current is a window mean, never a point reading (the
trapezoidal ring). Every deck is a `klt sim` request submitted to the batch
fleet over 5 MOS sections x 3 temperatures x 3 VDD x 5 pad voltages.

Single-corner local probe (records nothing):

    python3 sim/breakdown-detect/run_experiment.py --probe sig_bl [--corner PROCESS:TEMP] [--point N]

Full record on the batch fleet (never a local grid):

    python3 sim/breakdown-detect/run_experiment.py [--only DECK,...] [--note TEXT]
    python3 sim/breakdown-detect/run_experiment.py --resume RECORD_ID
    python3 sim/breakdown-detect/run_experiment.py --render RECORD_ID   # then --publish RECORD_ID

The library itself lives in the siblings model.py (constants, the settling
and separation rules, saved-report loaders), benches.py (deck and request
builders) and render.py (the record renderer); this file is the CLI driver
and re-exports their surface, so loading run_experiment.py as a library keeps
every attribute unchanged.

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
from harness import numfmt as NF  # noqa: E402
from harness import report as R  # noqa: E402
from harness.modload import facade_hooks, load_module  # noqa: E402

# The library siblings are loaded once each under fixed unique names (never a
# bare `import`, which under python3 -I has no script dir on sys.path and
# would collide in sys.modules with other experiments' sibling modules).
# model first: benches.py and render.py reuse the already-loaded copy from sys.modules.
M = load_module(THIS_DIR / "model.py", "sim_bd_model")
DECKS = load_module(THIS_DIR / "benches.py", "sim_bd_benches")
RENDER = load_module(THIS_DIR / "render.py", "sim_bd_render")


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


def input_hashes() -> dict[str, str]:
    return {p.relative_to(REPO_ROOT).as_posix(): sha256(p) for p in M.INPUTS}


def recorded_decks(prov: dict) -> list[str]:
    names = prov.get("decks")
    if not isinstance(names, list) or not names or any(n not in RENDER.DECKS for n in names) or len(names) != len(set(names)):
        raise ValueError("expected a nonempty list of distinct experiment decks in run-provenance.json")
    return names


def checked_snapshot(prov: dict) -> str:
    """Hash the very bytes used in the snapshot, including when finishing a deferred run."""
    inputs = {p: p.read_bytes() for p in M.INPUTS}
    current = {p.relative_to(REPO_ROOT).as_posix(): hashlib.sha256(data).hexdigest() for p, data in inputs.items()}
    recorded = prov.get("inputs")
    if not isinstance(recorded, dict):
        raise ValueError("missing input hashes in run-provenance.json")
    changed = sorted(k for k in current.keys() | recorded.keys() if k not in current or current[k] != recorded.get(k))
    if changed:
        raise ValueError(f"run-provenance.json input hashes differ for {', '.join(changed)}")
    return DECKS.snapshot(inputs)


def provenance(pdk, params: dict, decks) -> str:
    return json.dumps({
        "git_sha": R.git_short_sha(REPO_ROOT), "dirty": R.git_is_dirty(REPO_ROOT),
        "issue": M.ISSUE, "parent": M.PARENT, "klt_version": klt_version(),
        "pdk": {"variant": pdk.variant, "revision": pdk.revision},
        "inputs": input_hashes(),
        "geometry": {"drawn": M.RPSM.drawn_geometry(), "access_widths": M.RPSM.access_widths()},
        "breakdown_params": params, "filament_ohms": M.formed_ohms(params),
        "pad_v": list(M.PAD_V), "vdd_v": list(M.VDD_V), "z_sigmas": list(M.Z_SIGMAS),
        "samples_ns": list(M.SAMPLES_NS), "settle_fraction": M.SETTLE_FRACTION,
        "decks": [d.name for d in decks],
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
    if M.report_paths(bdir):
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
    if bad:
        print(f"   without a value: {bad[:12]}{' ...' if len(bad) > 12 else ''}")
    v = {m["name"].lower(): m["value"] for m in c["measurements"]}
    show = lambda x: "n/a" if x is None else NF.sci(x)  # noqa: E731
    print("   copy  observable  pre | edge min .. max | 0.5, 1, 2, 5, 10, 20 ns | settled min .. max | 50 ns | settled avg (currents)")
    for tag, _formed, z in M.copies():
        for o in M.OBS:
            g = lambda sfx: v.get(f"{tag}_{o.key}_{sfx}")  # noqa: E731
            print(f"   {tag:4s}  {o.key}  {show(g('pre'))} | {show(g('emn'))} .. {show(g('emx'))} | "
                  + ", ".join(show(g(M.ttag(s))) for s in (0.5, 1.0, 2.0, 5.0, 10.0, 20.0))
                  + f" | {show(g('smn'))} .. {show(g('smx'))} | {show(g(M.DEADLINE_TAG))} | {show(g('sav'))}")
        print(f"        CN {show(v.get(f'{tag}_vcn'))}  driven-side terminal {show(v.get(f'{tag}_vcell'))}")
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
    params = M.RPSM.breakdown_params()
    if args.resume:
        try:
            prov = json.loads((root / "run-provenance.json").read_text())
            checked_snapshot(prov)
            if prov["pdk"] != {"variant": pdk.variant, "revision": pdk.revision}:
                raise ValueError("PDK differs from the recorded PDK")
            names = recorded_decks(prov)
            if only - set(names):
                raise ValueError("requested deck is outside the recorded plan")
            decks = [d for d in decks if d.name in names]
        except (OSError, ValueError, KeyError) as exc:
            print(f"ERROR: cannot resume {rid}: {exc}", file=sys.stderr)
            return 2
    else:
        root.mkdir(parents=True, exist_ok=False)
        R.write_once(root / "run-provenance.json", provenance(pdk, params, decks))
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
    """Read an unpublished run from its directory and a published run from its manifest.

    A published run is fetched back selectively -- its provenance and each
    deck's report, the files a render reads -- because the whole run is
    thousands of objects, one `klt artifact get` each.
    """
    root = THIS_DIR / "corners" / rid
    if not ES.manifest_path(REPO_ROOT, M.EXPERIMENT, rid).is_file():
        return root
    dest = ES.scratch_dir(REPO_ROOT, M.EXPERIMENT, rid) / "fetched"
    ES.fetch_run(M.EXPERIMENT, rid, REPO_ROOT, dest=dest, names={"run-provenance.json"})
    for name in recorded_decks(json.loads((dest / "run-provenance.json").read_text())):
        ES.fetch_run(M.EXPERIMENT, rid, REPO_ROOT, dest=dest, names={f"{name}/report.json"})
    return dest


def render_only(rid: str, note: str | None, complete: bool = True, *, correction: bool = False) -> int:
    """Render the recorded inputs. A correction cites the original manifest and frozen snapshot."""
    record = THIS_DIR / "records" / f"{rid}.md"
    if correction:
        if not record.is_file() or not ES.manifest_path(REPO_ROOT, M.EXPERIMENT, rid).is_file():
            print(f"ERROR: correction requires a published record and manifest for {rid}", file=sys.stderr)
            return 2
    elif record.exists():
        print(f"ERROR: record {rid} already exists", file=sys.stderr)
        return 2
    try:
        root = run_dir_for_rendering(rid)
        prov = json.loads((root / "run-provenance.json").read_text())
        snapshot = checked_snapshot(prov)
        results = {name: M.load_deck(name, root / name) for name in recorded_decks(prov)}
        for res in results.values():
            problem = res.matrix_problem()
            if res.unconverged:
                problem = f"{res.name}: unconverged units {', '.join(res.unconverged)}"
            if problem:
                raise ValueError(problem)
            for row in res.rows:
                if not row.has_readings:
                    missing = sorted(n for n in M.MEASUREMENT_NAMES if row.get(n) is None)
                    raise ValueError(f"{res.name} {M.setting(row)}: {len(missing)} missing measurement(s): "
                                     + ", ".join(missing[:5]))
        snap = THIS_DIR / "netlist-snapshots" / f"{rid}.spice"
        if snap.exists() or correction:
            if snap.read_bytes() != snapshot.encode():
                raise ValueError(f"snapshot for {rid} differs from the verified run inputs")
        output_id = R.allocate_record_id(THIS_DIR, REPO_ROOT) if correction else rid
        content = RENDER.render(output_id, results, prov, note, complete=complete,
                                supersedes=rid if correction else None)
        if not snap.exists():
            R.write_once(snap, snapshot)
        record = THIS_DIR / "records" / f"{output_id}.md"
        record.parent.mkdir(parents=True, exist_ok=True)
        with record.open("x") as output:
            output.write(content)
    except (OSError, ValueError, KeyError, ES.EvidenceStoreError) as exc:
        print(f"ERROR: cannot render {rid}: {exc}", file=sys.stderr)
        return 1
    print(f"rendered {record} from {len(results)} saved deck reports")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdk-root", default=None)
    ap.add_argument("--klt", default="klt", help="klt command (space-separated)")
    ap.add_argument("--check-env", action="store_true", help="verify klt, the PDK and the parameter file, then exit")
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
        print("klt + PDK + parameter file OK.")
        return 0
    if args.probe:
        return probe(pdk, args.probe, args.corner, args.point)
    if args.publish:
        return publish(args.publish)
    return run(pdk, args)


if __name__ == "__main__":
    raise SystemExit(main())
