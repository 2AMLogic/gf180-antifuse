#!/usr/bin/env python3
"""Submit the checked-in `klt sim` request set and ingest the reports.

    python3 sim/cell-device-characterization/klt/run_klt_campaign.py            # submit + ingest
    python3 sim/cell-device-characterization/klt/run_klt_campaign.py --resume klt/runs/<run-id>   # re-submit only requests with no usable report
    python3 sim/cell-device-characterization/klt/run_klt_campaign.py --ingest-only klt/runs/<run-id>

Submission: one `klt sim -o <rundir>/<sub>/<ioff|ron> <request> --format json`
per request, through the shared `sim/harness/klt.py` wrapper: a fleet refusal
(concurrency cap / no capacity) is retried as the SAME request, bounded by
`K.BACKOFF`, and a failed submit is never replayed locally. The backend is
whatever the environment selects (`KLT_SIM_BACKEND`; on the dispatch workers
that is `batch`, i.e. the Spot fleet) unless `--backend` says otherwise, and
`--wait-for-capacity` (default 600 s, the fleet's standing rule) is passed to
`klt sim` whenever that backend is batch. `KLT_CMD` overrides the klt launcher,
e.g. `KLT_CMD='uvx --from klayout-tools==0.7.0 klt'` to match the fleet
runner's klt version (the runner refuses a newer client). A request whose
submit still fails keeps its evidence in the per-request `report.json` (the
parsed klt error object, or the harness diagnostic when no JSON was produced)
and is named with its failure details in `<rundir>/submit-errors.txt`; its
sub-configuration is left out of the record (the record then says so).

Ingest: builds one append-only per-region (= per-candidate) Markdown record
`records/<run-id>-c<N>.md`. Per-region, per-sub-configuration results are
listed separately -- nothing is averaged across sub-configurations or
regions. A reproduction check compares every klt corner value against the
legacy harness's committed raw logs and the legacy record's headline numbers.

`--bench cv` (issue #603) runs the capacitor C-V bench instead: the same
sub-configuration directories' `ilk.json` / `cval.json` pair (operating-point
leakage at PL and 1 kHz small-signal capacitance; see mk_klt_requests.py),
ingested as `records/<run-id>-c<N>-cv.md` with its own reproduction check
against the legacy C-V logs. Both benches share the submit / resume /
ingest-only paths.

The library itself lives in the sibling model.py (report decoding, grid
reduction, the legacy reproduction check and `compute_summary`) and render.py
(the per-region Markdown record); this file is the submission/CLI driver and
re-exports their surface, so loading run_klt_campaign.py as a library (as
klt/post-layout/run_post_layout_campaign.py and the tests do) keeps every
attribute unchanged.

stdlib only. The run directory is new and timestamped; existing sim/
evidence is read, never written.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
REPO = EXP.parent.parent
sys.path.insert(0, str(EXP.parent))

from harness import klt as K  # noqa: E402
from harness import report as R  # noqa: E402
from harness.modload import load_module  # noqa: E402

M = load_module(HERE / "model.py", "sim_cdc_klt_model")
RENDER = load_module(HERE / "render.py", "sim_cdc_klt_render")


def __getattr__(name: str):
    for module in (M, RENDER):
        try:
            return getattr(module, name)
        except AttributeError:
            continue
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | {n for n in dir(M) + dir(RENDER) if not n.startswith("_")})


REQ_DIR = HERE / "requests"
RUNS_DIR = HERE / "runs"


def submit_request(req: Path, out: Path, *, backend: str | None = None,
                   capacity_wait_s: int | str | None = None) -> tuple[bool, str]:
    """Submit one request through the shared harness; persist its evidence.

    `sim/harness/klt.py` owns the launcher policy (absolute `-o`, fleet-refusal
    retry as the SAME request under `K.BACKOFF`, never replayed locally). A
    parsed corners report commits exactly as the direct-submission writer did:
    the coverage-elided text and its `.sha256` sidecar come from the shared
    serializer applied to the parsed report, so the bytes are unchanged.
    Anything else is a failure: a parsed klt error object is saved as JSON
    even when stderr is empty, and a `None` report (no JSON produced -- budget
    exhausted, timeout, crashed launcher) saves the harness diagnostic, which
    carries formatted output tails rather than the old raw stdout. Failures
    produce no sidecar; the returned detail feeds `submit-errors.txt`.

    `backend` and `capacity_wait_s` forward the matching `klt sim` CLI flags:
    `--backend` is passed explicitly when the caller must not rely on the
    env surviving the launcher, `--wait-for-capacity` only when given.
    """
    out.mkdir(parents=True, exist_ok=True)
    report, diag = K.run_klt(
        req, out, backend,
        klt_cmd=shlex.split(os.environ.get("KLT_CMD", "klt")),
        retry=K.BACKOFF,
        capacity_wait_s=capacity_wait_s,
    )
    if report is not None:
        if diag.strip():
            (out / "stderr.txt").write_text(diag)
        if "corners" in report and not K.error_of(report):
            text, full_sha = R.klt_report_payload(report, indent=2)
            (out / "report.json").write_text(text)
            (out / "report.json.sha256").write_text(full_sha + "\n")
            return True, ""
        detail = json.dumps(report, indent=2) + "\n"
    else:
        detail = diag
    (out / "report.json").write_text(detail)
    return False, detail


def submit_one(rundir: Path, sub: str, which: str, *, backend: str | None = None,
               capacity_wait_s: int | str | None = None) -> tuple[str, str, bool, str]:
    """Submit one of this campaign's requests; persistence per `submit_request`."""
    ok, detail = submit_request(REQ_DIR / sub / f"{which}.json", rundir / sub / which,
                                backend=backend, capacity_wait_s=capacity_wait_s)
    return sub, which, ok, detail


def submit_jobs(rundir: Path, jobs: list[tuple[str, str]], parallel: int, submit_fn, only_missing: bool = False) -> None:
    """Run `(sub, which)` jobs through `submit_fn(rundir, sub, which) -> (sub, which, ok, detail)`.

    `parallel` submits run at once; each result is printed as it lands, in job
    order. A failed submit is named with its `detail` in
    `<rundir>/submit-errors.txt` (appended -- the file is evidence too).
    """
    if only_missing:
        # Re-submit (to the batch backend again -- never locally) only requests
        # that produced no usable report: a fleet capacity refusal that
        # outlived the harness retry budget, or an interrupted run.
        jobs = [(s, w) for s, w in jobs if M.load_report(rundir, s, w) is None]
    errs = []
    with ThreadPoolExecutor(max_workers=parallel) as pool:
        for sub, w, ok, detail in pool.map(lambda j: submit_fn(rundir, *j), jobs):
            print(f"{sub}/{w}: klt sim {'ok' if ok else 'FAILED'}", flush=True)
            if not ok:
                errs.append(f"== {sub}/{w}: klt sim failed\n{detail}\n")
    if errs:
        with open(rundir / "submit-errors.txt", "a") as fh:
            fh.write("".join(errs))


def submit_all(rundir: Path, cands: list[int], parallel: int, only_missing: bool = False, *,
               bench: str = "access", backend: str | None = None,
               capacity_wait_s: int | str | None = None) -> None:
    jobs = [(sub, w) for n in cands for sub in M.sub_names(n) for w in M.BENCH_REQS[bench]]
    submit_jobs(rundir, jobs, parallel,
                partial(submit_one, backend=backend, capacity_wait_s=capacity_wait_s), only_missing)


def ingest(rundir: Path, cands: list[int]) -> None:
    run_id = rundir.name
    summary = M.compute_summary(rundir, cands)
    R.write_once(rundir / "summary.json", json.dumps(summary, indent=2) + "\n")
    for n in cands:
        R.write_once(EXP / "records" / f"{run_id}-c{n}.md", RENDER.render_record(rundir, run_id, n, summary))
        print(f"record: records/{run_id}-c{n}.md  headline_ok={summary['regions'][str(n)]['headline_ok']} "
              f"grid_ok={summary['regions'][str(n)]['grid_ok']}")


def ingest_cv(rundir: Path, cands: list[int]) -> None:
    """The capacitor C-V bench's ingest: `summary.json` + `records/<run-id>-c<N>-cv.md`."""
    run_id = rundir.name
    summary = M.compute_cv_summary(rundir, cands)
    R.write_once(rundir / "summary.json", json.dumps(summary, indent=2) + "\n")
    for n in cands:
        R.write_once(EXP / "records" / f"{run_id}-c{n}-cv.md", RENDER.render_cv_record(rundir, run_id, n, summary))
        print(f"record: records/{run_id}-c{n}-cv.md  grid_ok={summary['regions'][str(n)]['grid_ok']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--candidates", default="1,2,3")
    ap.add_argument("--bench", choices=tuple(M.BENCH_REQS), default="access",
                    help="access: the ioff/ron pair (default); cv: the capacitor C-V ilk/cval pair (issue #603)")
    ap.add_argument("--parallel", type=int, default=2, help="concurrent klt submits (each is a fleet job, not local ngspice)")
    ap.add_argument("--backend", default=None,
                    help="passed to klt sim as --backend (default: whatever KLT_SIM_BACKEND selects)")
    ap.add_argument("--wait-for-capacity", type=int, default=600, metavar="SECONDS",
                    help="passed to klt sim as --wait-for-capacity when the backend is batch (an explicit "
                         "--backend batch, else KLT_SIM_BACKEND=batch) -- the fleet's standing rule for batch "
                         "submits; never passed to a non-batch backend, which klt refuses (default 600; 0 = one attempt)")
    ap.add_argument("--ingest-only", metavar="RUNDIR", help="skip submission; ingest an existing run directory")
    ap.add_argument("--resume", metavar="RUNDIR", help="re-submit only requests with no report in RUNDIR, then ingest")
    args = ap.parse_args(argv)
    cands = [int(x) for x in args.candidates.split(",") if x.strip()]
    # `--wait-for-capacity` is a batch-only klt flag (klt refuses it by name on
    # any other backend): pass it only when the backend resolves to batch.
    backend = args.backend or os.environ.get("KLT_SIM_BACKEND")
    wait = args.wait_for_capacity if backend == "batch" else None
    if args.ingest_only:
        rundir = Path(args.ingest_only).resolve()
    elif args.resume:
        rundir = Path(args.resume).resolve()
        submit_all(rundir, cands, args.parallel, only_missing=True, bench=args.bench,
                   backend=args.backend, capacity_wait_s=wait)
    else:
        run_id = R.allocate_record_id(EXP, REPO)
        rundir = RUNS_DIR / run_id
        rundir.mkdir(parents=True)
        submit_all(rundir, cands, args.parallel, bench=args.bench,
                   backend=args.backend, capacity_wait_s=wait)
    if args.bench == "cv":
        ingest_cv(rundir, cands)
    else:
        ingest(rundir, cands)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
