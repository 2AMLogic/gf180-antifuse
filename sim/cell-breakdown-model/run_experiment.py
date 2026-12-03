#!/usr/bin/env python3
"""sim/cell-breakdown-model -- single-cell bench for the behavioral
breakdown-augmented cell model (issue #62).

For each ratified cell candidate (spec/cell-candidates.md) this runs, as
`klt sim` corner requests (one request per bench -- see README for why):

  access_op   operating point, 5 MOS x 3 T x 3 read-rail corners (45):
              - regression: access-device OFF current through the stock cell,
                the wrapper with the element disabled (bden=0), and the
                wrapper enabled but unprogrammed (bden=1) -- same stimulus as
                sim/cell-device-characterization's tb_access_device.spice
              - programmed-cell read current at the median and worst-case
                filament resistance -> I_prog_min
  access_ac   AC at 10 MHz, same 45 corners: R_on regression (3 variants)
  cap_op      operating point, 3 moscap x 3 T (9): capacitor leakage regression
  cap_ac      AC at 1 kHz, same 9 corners: C-V regression
  trigger     .tran, 3 moscap x 3 T x 10 stress points (90): the breakdown
              trigger + latch check, one stressed instance per corner

and writes one append-only record per candidate under records/. Requests
use only features the fleet runner's klt has (README "Fleet klt version").

Issue #74 adds the transient-convergence campaign (`--campaign conv74`):
the trigger bench above re-run unchanged as a control, plus ONE-cell-per-deck
benches, each 3 moscap x 3 T x 5 levels (45):

  trig1_<v>   the trigger stimulus (PL driven, BL = 0)
  prog_<v>    a BL-driven program leg: VPP pulse -> ballast -> BL, PL = 0

with <v> = st (stock cell), b0 (element disabled), b1m / b1l (element
enabled, median / low Weibull quantile) -- decks identical but for the cell
line, so a non-converged corner can be attributed (README "Transient
convergence (#74)").

    python3 sim/cell-breakdown-model/run_experiment.py
    python3 sim/cell-breakdown-model/run_experiment.py --candidates 1
    python3 sim/cell-breakdown-model/run_experiment.py --campaign conv74 --candidates 1

The corner grids go to whatever backend the requests name -- `batch` (the
Spot fleet) by default. They are never run as a local ngspice grid. A
one-corner local pre-flight of a single bench is available for debugging:

    python3 sim/cell-breakdown-model/run_experiment.py --smoke 1:access_op

stdlib only; needs `klt` on PATH and a gf180mcuD install the PDK resolver
finds (sim/harness/pdk.py).

The library itself lives in the siblings model.py (constants, collection and
analysis), read_bias.py (Candidate 3 read-bias study), benches.py (deck/request
builders) and render.py (record renderers). This CLI re-exports their surface, so loading
run_experiment.py as a library (as downstream drivers and tests do) keeps
every attribute unchanged. The CLI plumbing those drivers share lives here too:
the environment preflight (check_environment), the per-bench stage / submit /
persist / collect step (submit_bench, built on stage_and_run_bench and
persist_report) and the one-corner local probe runner (run_local_smoke).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent
BD_DIR = REPO_ROOT / "design" / "breakdown"

sys.path.insert(0, str(SIM_DIR))
from harness import evidence_store as ES  # noqa: E402
from harness import klt as K  # noqa: E402
from harness.modload import facade_hooks, load_module  # noqa: E402
from harness import pdk as P  # noqa: E402
from harness import report as R  # noqa: E402

# The library siblings are loaded once each under fixed unique names (never a
# bare `import`, which under python3 -I has no script dir on sys.path and
# would collide in sys.modules with other experiments' sibling modules).
# Load the model and read-bias study first so the decks and renderers share this runner's copies.
M = load_module(THIS_DIR / "model.py", "sim_cb_model")
BIAS = load_module(THIS_DIR / "read_bias.py", "sim_cb_read_bias")
DECKS = load_module(THIS_DIR / "benches.py", "sim_cb_benches")
RENDER = load_module(THIS_DIR / "render.py", "sim_cb_render")


__getattr__, __dir__ = facade_hooks(globals(), M, BIAS, DECKS, RENDER)


# ---------------------------------------------------------------------------
# klt invocation
# ---------------------------------------------------------------------------


KLT_CMD = ["klt"]


def run_klt(req_path: Path, outdir: Path, backend: str | None) -> tuple[dict | None, str]:
    return K.run_klt(req_path, outdir, backend, klt_cmd=KLT_CMD, retry=K.BACKOFF)


def persist_report(bdir: Path, report: dict) -> None:
    """Write ONE parsed klt report write-once in its committed form (coverage elided) with its
    sha256 sidecar. Whether a parsed report is persisted at all is the caller's rule, and the
    two fleet callers differ: submit_bench writes every report before collecting it,
    sim/hv-pad-protection only one that carries a `corners` key."""
    text, full_sha = R.klt_report_payload(report, indent=2)
    R.write_once(bdir / "report.json", text)
    R.write_once(bdir / "report.json.sha256", full_sha + "\n")


def stage_and_run_bench(bdir: Path, body: str, req: dict) -> tuple[dict | None, str]:
    """Stage ONE bench write-once (body.spice + request.json) and submit it on the request's
    own backend. -> (report, diagnostic), the run_klt pair untouched. Persisting, collecting
    and logging stay with the caller (submit_bench here, sim/hv-pad-protection's fleet loop),
    which disagree on when a parsed report is written."""
    R.write_once(bdir / "body.spice", body)
    R.write_once(bdir / "request.json", json.dumps(req, indent=2) + "\n")
    return run_klt(bdir / "request.json", bdir / ".work" / "klt", None)


def submit_bench(bench: str, bdir: Path, body: str, req: dict) -> M.BenchResult:
    """Stage ONE bench, submit it to klt, persist every parsed report with its sha256 sidecar,
    and collect the result (writing submit-error.txt when the collection carries an error).
    The per-bench layout every driver of this library stores under corners/<rid>/<bench>/, so
    the downstream CLIs (sim/program-bias-scheme) stage and submit through here too."""
    t0 = time.time()
    report, err = stage_and_run_bench(bdir, body, req)
    if report is not None:
        persist_report(bdir, report)
    res = M.collect(bench, report, err, bdir)
    if res.error:
        R.write_once(bdir / "submit-error.txt", res.error + "\n")
    job = (res.remote or {}).get("job_id") if res.remote else None
    print(f"   {bench}: {res.status} ({len(res.corner_status)} corners, {time.time()-t0:.0f}s, job {job})"
          + (f" ERROR {res.error[:300]}" if res.error else ""), flush=True)
    return res


def run_local_smoke(work: Path, body: str, req: dict, *, retry: K.RetryPolicy = K.BACKOFF,
                    outdir: str = "klt") -> tuple[dict | None, str]:
    """Stage ONE local corner of a smoke probe (body.spice + request.json; the caller has
    selected the corner and set the backend to `local`) and run it locally with the active
    KLT_CMD. -> (report, diagnostic), the K.run_klt pair untouched, so each CLI prints its own
    first-corner details and picks its exit code. `retry` / `outdir` are the caller's policy:
    the fleet-refusal backoff into `klt` that this runner's smoke CLIs share, or
    sim/hv-pad-protection's single submission into `out`. A debug probe, not evidence."""
    (work / "body.spice").write_text(body)
    (work / "request.json").write_text(json.dumps(req, indent=2))
    return K.run_klt(work / "request.json", work / outdir, "local", klt_cmd=KLT_CMD, retry=retry)


def smoke(pdk, cand, bench: str, params: dict, pick: list[str] | None = None) -> int:
    """ONE corner of ONE bench, locally -- a debug probe, not evidence.
    `pick` = [process, temperature, supply-index] selects the corner
    (default: the first process, 27 degC, a bench-specific level)."""
    defaults = M.CHAR.parse_defaults(REPO_ROOT / "design" / "netlists" / cand.netlist)
    work = THIS_DIR / ".work" / f"smoke-{time.strftime('%Y%m%d-%H%M%S')}-c{cand.n}-{bench}"
    work.mkdir(parents=True)
    body, ms = DECKS.build_body(bench, pdk, cand, defaults, work, str(pdk.variant_dir), params)
    req = DECKS.make_request(bench, cand, pdk, ms, params)
    corners = req["corners"]
    proc = [p for p in corners["process"] if pick and p["name"] == pick[0]]
    corners["process"] = proc or corners["process"][:1]
    corners["temperature_c"] = [float(pick[1]) if pick else 27.0]
    if "supply_v" in corners:
        k = len(next(iter(corners["supply_v"].values())))
        idx = k - 2 if bench == "trigger" else k // 2   # trigger: inst b at 1.0 x V_bd; else nominal
        if pick:
            idx = int(pick[2])
        corners["supply_v"] = {key: [vals[idx]] for key, vals in corners["supply_v"].items()}
    req["backend"] = "local"
    report, err = run_local_smoke(work, body, req)
    if report is None or "corners" not in report:
        print(f"smoke {bench}: klt failed: {err or report}")
        return 1
    c = report["corners"][0]
    bad = [m for m in c["measurements"] if m["value"] is None]
    print(f"smoke c{cand.n} {bench}: {c['corner_id']} status={c['status']} "
          f"{len(c['measurements']) - len(bad)}/{len(c['measurements'])} measurements; work dir {work}")
    derived = M.derive(bench, {m["name"].lower(): m["value"] for m in c["measurements"]})
    for k in list(derived)[:40]:
        print(f"   {k} = {derived[k]}")
    for d in c["diagnostics"][:3]:
        print(f"   diag: {d}")
    return 0 if c["status"] == "pass" else 1


def set_supersedes(text: str, prior: str | None) -> str:
    """Replace the record's `- **Supersedes**` line when --supersedes names the earlier-PDK record it re-qualifies."""
    if not prior:
        return text
    new = (f"- **Supersedes**: `{prior}` (PDK re-pin, open_pdks `c6d73a3...` -> `{P.PINNED_OPEN_PDKS[:8]}...`; "
           "that record is unchanged and stays as evidence)")
    return "\n".join(new if ln.startswith("- **Supersedes**") else ln for ln in text.split("\n"))


def parse_supersedes(spec: str | None) -> dict[int, str]:
    """`1=RID,2=RID,3=RID` -> {1: RID, ...}."""
    out: dict[int, str] = {}
    for part in (spec or "").split(","):
        if part.strip():
            n, rid = part.split("=")
            out[int(n)] = rid.strip()
    return out


def render_only(pdk, cand, rid: str, params: dict, note: str | None = None, vbd_case: str | None = None,
                prior: str | None = None) -> int:
    base = ES.run_dir_for_reading("cell-breakdown-model", rid, REPO_ROOT, THIS_DIR / "corners" / rid)
    results = M.results_from_reports(rid, base_dir=base)
    if not results:
        print(f"ERROR: no saved reports for {rid} (disk or artifact store)", file=sys.stderr)
        return 2
    prov_file = base / "run-provenance.json"
    dirty = json.loads(prov_file.read_text())["dirty"] if prov_file.is_file() else None
    R.write_once(THIS_DIR / "records" / f"{rid}.md",
                 M.tag_record(set_supersedes(RENDER.render_any(pdk, cand, rid, results, params, dirty, note), prior),
                              M.sensitivity_block(vbd_case, cand.n, params)))
    print(f"record: records/{rid}.md (rendered from saved reports)")
    return 0


def check_environment(klt_cmd: str, pdk_root: str | None) -> tuple[P.PDKPaths | None, dict, int]:
    """The CLI preflight this runner and every downstream driver of it (sim/program-bias-scheme)
    run before any work: the klt command (recorded in KLT_CMD for run_klt), a gf180mcuD install
    the PDK resolver finds, and a breakdown_params.spice that passes its provenance checks.
    Returns (pdk, parsed params, exit code); a non-zero code has its reason printed already."""
    KLT_CMD[:] = klt_cmd.split()
    try:
        pdk = P.resolve_pdk(pdk_root)
    except P.PDKNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return None, {}, 3
    if not shutil.which(KLT_CMD[0]):
        print(f"ERROR: {KLT_CMD[0]} not on PATH", file=sys.stderr)
        return None, {}, 3
    base_params, perr = M.CHECK.parse_params((BD_DIR / "breakdown_params.spice").read_text())
    if perr:
        print("ERROR: breakdown_params.spice fails provenance checks; run design/breakdown/check_params.py",
              file=sys.stderr)
        return None, {}, 3
    return pdk, base_params, 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdk-root", default=None)
    ap.add_argument("--candidates", default="1,2,3")
    ap.add_argument("--benches", default=",".join(M.BENCHES),
                    help=f"comma-separated; #62 benches {', '.join(M.BENCHES)} (default); #74 benches "
                         f"{', '.join(M.CONV_BENCHES)}; `{M.BIAS_BENCH}` (Candidate 3 only, issue #75) must be run "
                         "on its own and writes its own record")
    ap.add_argument("--campaign", choices=tuple(M.CAMPAIGNS), default=None,
                    help="conv74: the #62 trigger bench (control) + the single-instance trig1/prog benches "
                         "(raised-cosine edges); conv74c: the trigc/progc benches (C-infinity edges). "
                         "Overrides --benches")
    ap.add_argument("--smoke", default=None, metavar="N:BENCH[:PROCESS:TEMP:LEVEL_INDEX]",
                    help="run ONE corner of ONE bench locally (debug probe; writes no record)")
    ap.add_argument("--check-env", action="store_true")
    ap.add_argument("--note", default=None, help="free-text run note carried into the record(s)")
    ap.add_argument("--vbd-case", choices=tuple(M.SOURCED_VBD), default=None,
                    help="V_bd sensitivity point (#130): per-candidate override of bd_ebd to the sourced BVox "
                         "typ/floor value; the shared parameter file is not changed")
    ap.add_argument("--render", default=None, metavar="RECORD_ID",
                    help="(re)write records/RECORD_ID.md from the saved reports of ONE candidate "
                         "(--candidates N; committed bytes where they exist, else fetched from the "
                         "artifact store); runs no simulation. Refuses to overwrite.")
    ap.add_argument("--supersedes", default=None, metavar="N=RID[,N=RID...]",
                    help="per candidate, the earlier-PDK record this run re-qualifies; written into the new "
                         "record's Supersedes field (the old record is not touched)")
    ap.add_argument("--klt", default="klt",
                    help="klt command (space-separated), e.g. a version-pinned `uvx --from ... klt` to "
                         "pre-flight a request against the fleet runner's klt with --smoke")
    args = ap.parse_args(argv)
    pdk, base_params, rc = check_environment(args.klt, args.pdk_root)
    if rc:
        return rc
    print(f"PDK: {pdk.variant} at {pdk.variant_dir} (open_pdks {pdk.revision})")
    if args.check_env:
        print("klt + PDK + parameter file OK.")
        return 0

    by_n = {c.n: c for c in M.CHAR.CANDIDATES}
    if args.render:
        n = int(args.candidates)
        return render_only(pdk, by_n[n], args.render, M.apply_vbd_case(base_params, args.vbd_case, n), args.note,
                           args.vbd_case, parse_supersedes(args.supersedes).get(n))
    if args.smoke:
        n, bench, *pick = args.smoke.split(":")
        return smoke(pdk, by_n[int(n)], bench, M.apply_vbd_case(base_params, args.vbd_case, int(n)), pick or None)

    wanted = [int(x) for x in args.candidates.split(",") if x.strip()]
    supersedes = parse_supersedes(args.supersedes)
    benches = [b for b in args.benches.split(",") if b.strip()]
    if args.campaign:
        benches = list(M.CAMPAIGNS[args.campaign])
    unknown = [b for b in benches if b not in M.ALL_BENCHES]
    if unknown:
        print(f"ERROR: unknown bench(es) {unknown}", file=sys.stderr)
        return 2
    dirty = R.git_is_dirty(REPO_ROOT)
    rc = 0
    for n in wanted:
        cand = by_n[n]
        params = M.apply_vbd_case(base_params, args.vbd_case, n)
        if M.BIAS_BENCH in benches and (benches != [M.BIAS_BENCH] or n != 3):
            print(f"ERROR: {M.BIAS_BENCH} runs alone and for Candidate 3 only (--candidates 3 --benches {M.BIAS_BENCH})",
                  file=sys.stderr)
            return 3
        defaults = M.CHAR.parse_defaults(REPO_ROOT / "design" / "netlists" / cand.netlist)
        rid = R.allocate_record_id(THIS_DIR, REPO_ROOT)
        print(f"== Candidate {n} (Region {cand.region}) record {rid}")
        R.write_once(THIS_DIR / "corners" / rid / "run-provenance.json",
                     json.dumps({"git_sha": R.git_short_sha(REPO_ROOT), "dirty": dirty}) + "\n")
        results: dict[str, M.BenchResult] = {}
        for bench in benches:
            bdir = THIS_DIR / "corners" / rid / bench
            bdir.mkdir(parents=True, exist_ok=False)  # corners/<rid>/ itself exists (run-provenance.json)
            body, ms = DECKS.build_body(bench, pdk, cand, defaults, bdir, M.fleet_lib_root(pdk), params)
            res = submit_bench(bench, bdir, body, DECKS.make_request(bench, cand, pdk, ms, params))
            results[bench] = res
            if res.status not in ("pass", "pass_partial"):
                rc = 1
        R.write_once(THIS_DIR / "netlist-snapshots" / f"{rid}.spice", DECKS.snapshot(cand))
        R.write_once(THIS_DIR / "records" / f"{rid}.md",
                     M.tag_record(set_supersedes(RENDER.render_any(pdk, cand, rid, results, params, dirty, args.note),
                                                 supersedes.get(n)),
                                  M.sensitivity_block(args.vbd_case, n, params)))
        print(f"   record: records/{rid}.md")
        rc |= ES.publish_for_runner("cell-breakdown-model", rid, THIS_DIR / "corners" / rid, REPO_ROOT)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
