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
import gzip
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
from harness import pdk as P  # noqa: E402
from harness import report as R  # noqa: E402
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


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------


def sha256(path: Path) -> str:
    import hashlib
    return hashlib.sha256(path.read_bytes()).hexdigest()


def klt_version() -> str:
    try:
        return subprocess.run([*M.BM.KLT_CMD, "--version"], capture_output=True, text=True,
                              timeout=30).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def input_hashes() -> dict[str, str]:
    paths = [M.SCHEMATIC_CELL, M.BM.M.WRAPPERS, M.BM.BD_DIR / "af_breakdown.spice",
             M.BM.BD_DIR / "breakdown_params.spice", M.LAYOUT_REFERENCE,
             *(REPO_ROOT / "design" / "netlists" / f"{name}.spice" for name in M.PAD_NETLISTS)]
    return {p.relative_to(REPO_ROOT).as_posix(): sha256(p) for p in paths}


def provenance(pdk, params: dict, decks) -> str:
    geometry = {"drawn": M.drawn_geometry(), "access_widths": M.access_widths()}
    return json.dumps({
        "git_sha": R.git_short_sha(REPO_ROOT), "dirty": R.git_is_dirty(REPO_ROOT),
        "issue": M.ISSUE, "klt_version": klt_version(),
        "pdk": {"variant": pdk.variant, "revision": pdk.revision},
        "inputs": input_hashes(), "geometry": geometry,
        "breakdown_params": params, "decks": [d.name for d in decks],
    }, indent=2, sort_keys=True) + "\n"


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def persist(bdir: Path, suffix: str, report: dict, *, gz: bool) -> None:
    """Write ONE parsed klt report write-once in its committed form with its sha256 sidecar."""
    text, full_sha = R.klt_report_payload(report, indent=2)
    if gz:
        path = bdir / f"report{suffix}.json.gz"
        if path.exists():
            raise FileExistsError(f"refusing to overwrite existing evidence file: {path}")
        with gzip.GzipFile(path, "wb", mtime=0) as fh:
            fh.write(text.encode())
    else:
        R.write_once(bdir / f"report{suffix}.json", text)
    R.write_once(bdir / f"report{suffix}.json.sha256", full_sha + "\n")


def has_report(bdir: Path, suffix: str, mc: bool) -> bool:
    return (bdir / f"report{suffix}.json{'.gz' if mc else ''}").is_file()


def stage(deck, pdk, params: dict, bdir: Path) -> dict[str, dict] | None:
    """Write the deck's body and request(s); -> {suffix: request}, or None.

    A resume never rewrites the inputs of a saved report. When the deck
    already holds one, its body and requests are regenerated and must be
    byte-identical (None if they are not), and only a missing request is
    added. A deck directory without any report is an interrupted attempt and
    is staged afresh.
    """
    body, meas, supply = DECKS.build(deck, pdk, bdir, params)
    reqs = DECKS.requests(deck, pdk, meas, supply, deck.t0)
    files = {"body.spice": body,
             **{f"request{sfx}.json": json.dumps(req, indent=2) + "\n" for sfx, req in reqs.items()}}
    saved = [name for name in files if name != "body.spice" and has_report(bdir, name[len("request"):-len(".json")], deck.mc)]
    if saved:
        for name, text in files.items():
            path = bdir / name
            if path.exists() and path.read_text() != text:
                return None
        for name, text in files.items():
            if not (bdir / name).exists():
                R.write_once(bdir / name, text)
        return reqs
    if bdir.exists():
        shutil.rmtree(bdir)        # an attempt that never produced a report
    for name, text in files.items():
        R.write_once(bdir / name, text)
    return reqs


def submit(deck, bdir: Path, suffix: str) -> tuple[str, str | None]:
    """One request to the batch fleet with the standing capacity wait; -> (status, error)."""
    t0 = time.time()
    report, err = K.run_klt(bdir / f"request{suffix}.json", bdir / ".work" / f"klt{suffix}", None,
                            klt_cmd=M.BM.KLT_CMD, retry=K.BACKOFF)
    status = "submit-error"
    if report is not None:
        status = report.get("status", "error")
        if status not in ("pass", "pass_partial") and report.get("error"):
            err = err or json.dumps(report["error"])[:2000]
        persist(bdir, suffix, report, gz=deck.mc)
    remote = ((report or {}).get("environment") or {}).get("remote") or {}
    job = remote.get("job_id") or remote.get("batch_job_id") or ", ".join(
        str(s.get("job_id")) for s in (remote.get("fleet") or []) if isinstance(s, dict))
    print(f"   {deck.name}{suffix}: {status} ({time.time() - t0:.0f}s, job {job})"
          + (f" ERROR {str(err)[:300]}" if err and status not in ("pass", "pass_partial") else ""),
          flush=True)
    if status not in ("pass", "pass_partial") and not M.report_paths(bdir):
        R.write_once(bdir / f"submit-error{suffix}.txt", str(err) + "\n")
    return status, err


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
        R.write_once(root / "run-provenance.json", provenance(pdk, params, decks))
    print(f"== record {rid}: {len(decks)} deck(s)")
    results, todo, rc, failed = {}, [], 0, set()
    for deck in decks:
        bdir = root / deck.name
        reqs = stage(deck, pdk, params, bdir)
        if reqs is None:
            print(f"ERROR: {deck.name} holds a saved report whose deck or request would change; a resume "
                  "never rewrites one -- start a new record", file=sys.stderr)
            return 2
        if M.report_paths(bdir):
            res = M.load_deck(deck.name, bdir)
            if not res.ok:
                print(f"ERROR: {deck.name} holds a report that did not pass ({res.status}); a resume never "
                      "rewrites one -- start a new record", file=sys.stderr)
                return 2
            missing = {sfx: req for sfx, req in reqs.items() if not has_report(bdir, sfx, deck.mc)}
            if not missing:
                results[deck.name] = res
                print(f"   {deck.name}: {res.status} (saved report reused)", flush=True)
                continue
            todo.append((deck, bdir, missing))
            continue
        todo.append((deck, bdir, reqs))
    t_start = time.time()
    with ThreadPoolExecutor(max_workers=args.workers) as ex:      # fleet submits, not local simulation
        futures = {ex.submit(submit, deck, bdir, suffix): (deck, bdir)
                   for deck, bdir, reqs in todo for suffix in reqs}
        for fut in futures:
            deck, _bdir = futures[fut]
            status, _err = fut.result()
            if status not in ("pass", "pass_partial"):
                rc = 1
                failed.add(deck.name)
        for deck, bdir, _reqs in todo:      # every report of a deck is on disk before it is read
            results[deck.name] = M.load_deck(deck.name, bdir)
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


def render_only(rid: str, note: str | None, complete: bool = True) -> int:
    """Write `records/<rid>.md` from the saved reports; submits nothing."""
    record = THIS_DIR / "records" / f"{rid}.md"
    if record.exists():
        print(f"ERROR: record {rid} already exists", file=sys.stderr)
        return 2
    root = ES.run_dir_for_reading(M.EXPERIMENT, rid, REPO_ROOT, THIS_DIR / "corners" / rid)
    prov_path = root / "run-provenance.json"
    if not prov_path.is_file():
        print(f"ERROR: no run-provenance.json for {rid}", file=sys.stderr)
        return 2
    prov = json.loads(prov_path.read_text())
    results = {}
    for name in prov["decks"]:
        if (root / name).is_dir():
            results[name] = M.load_deck(name, root / name)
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
