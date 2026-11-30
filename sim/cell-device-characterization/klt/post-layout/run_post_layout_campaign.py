#!/usr/bin/env python3
"""Submit the paired post-layout request set and ingest the reports (issue #447).

    python3 sim/cell-device-characterization/klt/post-layout/run_post_layout_campaign.py
    python3 sim/cell-device-characterization/klt/post-layout/run_post_layout_campaign.py --ingest-only <rundir>
    python3 sim/cell-device-characterization/klt/post-layout/run_post_layout_campaign.py --resume <rundir>

Submission: one `klt sim` per request (12 requests: 3 cells x 2 legs x 2
metrics) through the parent campaign's shared submission helpers
(`run_klt_campaign.submit_request` -> `sim/harness/klt.py`, batched by
`run_klt_campaign.submit_jobs`): a fleet refusal
(concurrency cap / no capacity) is retried as the SAME request, bounded by
`K.BACKOFF`, and a failed submit is never replayed locally.  The backend is
whatever the environment selects (`KLT_SIM_BACKEND`; on the dispatch workers
that is `batch`, the Spot fleet), passed as an explicit `--backend` because
an inline env prefix does not reliably survive the uvx launcher; batch
submits carry `--wait-for-capacity 600` (the host's standing rule for batch
submits).  `KLT_CMD` overrides the klt launcher.  A request whose submit
fails keeps its evidence in the per-request `report.json` (the parsed klt
error object, or the harness diagnostic when no JSON was produced) and is
named with its failure details in `<rundir>/submit-errors.txt`; there is no
local fallback.

Ingest: nothing is averaged -- one row per cell, per metric, per leg, at the
single bound corner.  Writes `<rundir>/summary.json` and renders the results
table into `post-layout/README.md` (rewritten by the latest ingest; the run
directories under `runs/` are the append-only evidence).

The library itself lives in the sibling model.py (report validation, metric
decoding and `collect`) and render.py (the results README); this file is the
submission/CLI driver and re-exports their surface, so loading
run_post_layout_campaign.py as a library (as the tests do) keeps every
attribute unchanged.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # .../klt/post-layout
KLT = HERE.parent
EXP = KLT.parent
REPO = EXP.parent.parent
sys.path.insert(0, str(REPO / "sim"))

from harness import report as R  # noqa: E402
from harness import numfmt as NF  # noqa: E402
from harness.modload import facade_hooks, load_module  # noqa: E402

RK = load_module(KLT / "run_klt_campaign.py", "run_klt_campaign")
M = load_module(HERE / "model.py", "sim_cdc_klt_postlayout_model")
RENDER = load_module(HERE / "render.py", "sim_cdc_klt_postlayout_render")


# Library surface of model.py/render.py, read through live (see modload.facade_hooks).
__getattr__, __dir__ = facade_hooks(globals(), M, RENDER)


REQ_DIR = M.REQ_DIR
RUNS_DIR = HERE / "runs"
CAPACITY_WAIT_S = "600"


def submit_one(rundir: Path, sub: str, which: str) -> tuple[str, str, bool, str]:
    # KLT_SIM_BACKEND selects the backend (default batch on the dispatch
    # workers); --backend is passed explicitly because an inline env prefix
    # does not reliably survive the uvx launcher.  Persistence, absolute -o,
    # and K.BACKOFF fleet-refusal retry live in the shared helper.
    backend = os.environ.get("KLT_SIM_BACKEND", "batch")
    ok, detail = RK.submit_request(
        REQ_DIR / sub / f"{which}.json", rundir / sub / which,
        backend=backend,
        capacity_wait_s=CAPACITY_WAIT_S if backend == "batch" else None,
    )
    return sub, which, ok, detail


def submit_all(rundir: Path, parallel: int, only_missing: bool = False) -> None:
    jobs = [(sub, w) for n in M.PROBE_ORDER for sub in M.leg_names(n) for w in ("ioff", "ron")]
    blocked = {n: f for n in M.PROBE_ORDER if (f := M.check_extraction(REPO, n))}
    if blocked:
        rundir.mkdir(parents=True, exist_ok=True)
        with open(rundir / "submit-errors.txt", "a") as fh:
            for n, f in blocked.items():
                fh.write(f"== c{n}: NOT SUBMITTED, extraction unusable: {'; '.join(f)}\n")
        jobs = [(s_, w) for s_, w in jobs if int(s_[1]) not in blocked]
    RK.submit_jobs(rundir, jobs, parallel, submit_one, only_missing=only_missing)


def render_readme(rundir: Path, summary: dict, *, timestamp: str | None = None,
                  status_fn=None) -> str:
    """render.py's renderer, with `body_bias_status` read off this facade's
    namespace when it has been patched there (as before the split); an explicit
    `status_fn` wins."""
    if status_fn is None:
        status_fn = globals().get("body_bias_status", M.body_bias_status)
    return RENDER.render_readme(rundir, summary, timestamp=timestamp, status_fn=status_fn)


def write_summary(rundir: Path, summary: dict) -> Path:
    """Write the summary without ever overwriting evidence.

    An identical replay reuses the existing file; a differing result (e.g. a
    resume that recovered missing reports) goes to the next free
    `summary.rev<k>.json`, an identical earlier revision being reused, so the
    original `summary.json` is preserved."""
    text = json.dumps(summary, indent=2) + "\n"
    k = 0
    while True:
        path = rundir / ("summary.json" if k == 0 else f"summary.rev{k}.json")
        if not path.exists():
            R.write_once(path, text)
            return path
        if path.read_text() == text:
            return path
        k += 1


def ingest(rundir: Path) -> None:
    summary = M.collect(rundir)
    write_summary(rundir, summary)
    (HERE / "README.md").write_text(render_readme(rundir, summary))
    for n in M.PROBE_ORDER:
        c = summary["cells"][str(n)]
        print(f"c{n}: ioff {NF.sci(c['ioff']['schematic'])} -> {NF.sci(c['ioff']['extracted'])} A; "
              f"ron {NF.sci(c['ron']['schematic'])} -> {NF.sci(c['ron']['extracted'])} ohm")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--parallel", type=int, default=2, help="concurrent klt submits (each is a fleet job, not local ngspice)")
    ap.add_argument("--ingest-only", metavar="RUNDIR")
    ap.add_argument("--resume", metavar="RUNDIR", help="re-submit only requests with no report, then ingest")
    args = ap.parse_args(argv)
    if args.ingest_only:
        rundir = Path(args.ingest_only).resolve()
    elif args.resume:
        rundir = Path(args.resume).resolve()
        submit_all(rundir, args.parallel, only_missing=True)
    else:
        run_id = R.allocate_record_id(EXP, REPO)
        rundir = RUNS_DIR / run_id
        rundir.mkdir(parents=True)
        submit_all(rundir, args.parallel)
    ingest(rundir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
