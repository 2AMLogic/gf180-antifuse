#!/usr/bin/env python3
"""sim/program-read-legs -- program-leg / read-leg benches and margin tables.

Run directly:

    python3 sim/program-read-legs/run_experiment.py [--benches ...] [--probe]

Every grid in this experiment is expressed as a ``klt sim`` request (corners
axes), so a multi-corner sweep goes to whichever backend ``KLT_SIM_BACKEND`` /
``--backend`` selects -- export ``KLT_SIM_BACKEND=batch`` for the Spot batch
fleet (the dispatch-host default); when unset, ``klt`` defaults to ``local``.
This script never loops over ngspice itself. ``--probe`` runs ONE typical
corner on the ``local`` backend, as a debug aid only; its output is not
evidence and is not recorded.

Benches (see README.md):
    exclusion        PROG_EN/READ_EN states x VPP x bit-line level, both legs
                     on one bit line
    ballast          program leg alone, BL held at an assumed compliance voltage
    margin1/2/3      read decision per candidate/region, unprogrammed and
                     programmed sides, access sizing min/2x

Stdlib only (klt is the only external tool; set KLT to override its path).

The library itself lives in the siblings model.py (constants, request/bench
builders, analysis and statistics) and render.py (the record renderers);
this file is the CLI driver and re-exports their surface, so loading
run_experiment.py as a library (as the tests do)
keeps every attribute unchanged.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR))

from harness import evidence_store as ES  # noqa: E402
from harness import klt as K  # noqa: E402
from harness.modload import facade_hooks, load_module  # noqa: E402
from harness import pdk as P  # noqa: E402
from harness import report as R  # noqa: E402

# The library siblings are loaded once each under fixed unique names (never a
# bare `import`, which under python3 -I has no script dir on sys.path and
# would collide in sys.modules with other experiments' sibling modules).
# model first: render.py reuses the already-loaded copy from sys.modules.
M = load_module(THIS_DIR / "model.py", "sim_prl_model")
RENDER = load_module(THIS_DIR / "render.py", "sim_prl_render")

WORK = THIS_DIR / ".work"          # git-ignored scratch (host-specific paths)


# Library surface of model.py/render.py, read through live (see modload.facade_hooks).
__getattr__, __dir__ = facade_hooks(globals(), M, RENDER)


# ---------------------------------------------------------------------------
# klt invocation
# ---------------------------------------------------------------------------

def run_klt(request_path: Path, outdir: Path, backend: str | None) -> tuple[dict | None, str]:
    env = dict(os.environ)
    env.setdefault("PDK_ROOT", str(Path.home() / ".ciel"))
    return K.run_klt(request_path, outdir, backend, klt_cmd=[os.environ.get("KLT", "klt")],
                     timeout_s=M.KLT_TIMEOUT_S, env=env, retry=K.BACKOFF)


# ---------------------------------------------------------------------------
# Orchestration shared by the corner path (main) and the Monte Carlo path (run_mc)
# ---------------------------------------------------------------------------

def _select_benches(args, defs: dict, kind: str) -> list[str] | None:
    """The requested bench names, or None (reported) when any is unknown."""
    wanted = [b.strip() for b in args.benches.split(",") if b.strip()]
    unknown = [b for b in wanted if b not in defs]
    if unknown:
        print(f"ERROR: unknown {kind} {unknown}; known: {sorted(defs)}", file=sys.stderr)
    return None if unknown else wanted


def _stage_netlist(name: str, text: str) -> None:
    """Write the bench body to .work/<name>.sp without the PDK design include (klt stages it)."""
    (WORK / f"{name}.sp").write_text(text.replace(f".include {M.B.PDK_DESIGN}\n", ""))


def remote_values(remote: dict | None, key: str) -> list[str]:
    """Distinct, sorted ``key`` values across a report's job records (both klt shapes)."""
    return sorted({v for j in K.remote_jobs(remote) if (v := j.get(key)) is not None})


def remote_ids(remote: dict | None) -> str | None:
    """A report's job ids joined with ``,`` (the MC ``remotes`` map); ``None``
    when the report carries no job record."""
    return ",".join(remote_values(remote, "job_id")) or None


def remote_diag(remote: dict | None) -> str:
    """The job identity for a failure message, over EVERY job record so a
    mixed-version fleet stays visible: ``job=`` / ``runner_compat=`` /
    ``runner_klt=`` / ``client_klt=`` as distinct sorted values, ``None`` only
    when the report carries no job record."""
    def show(key: str) -> str:
        return ",".join(remote_values(remote, key)) or "None"
    return (f"job={show('job_id')} runner_compat={show('runner_compatibility')} "
            f"runner_klt={show('runner_klt_version')} client_klt={show('client_klt_version')}")


def _classify_response(resp: dict | None, err: str, unit: str) -> tuple[str | None, bool]:
    """(why a klt response is not evidence -- None when it is; whether a report came back).

    No report, or a report in which no ``unit`` ("corner" / "sample") resolved,
    is a failed submit to report, never evidence to commit."""
    if resp is None or "corners" not in resp:
        return (err or "no response").strip()[-1500:], False
    if not resp.get("passed"):
        return (f"no {unit} resolved; diagnostics={resp.get('diagnostic_counts', {}).get('by_code', {})}; "
                f"{remote_diag(resp.get('environment', {}).get('remote'))}"), True
    return None, True


def _normalised_request(req_path: Path) -> str:
    """The staged request as its snapshot commits it: the host preamble.lib path made repo-relative."""
    req_norm = json.loads(req_path.read_text())
    for b in req_norm["corners"]["process"]:
        for sec in b["sections"]:
            if isinstance(sec, dict) and sec["lib"].endswith("preamble.lib"):
                sec["lib"] = "sim/program-read-legs/models/preamble.lib"   # README, "Harness notes"
    return json.dumps(req_norm, indent=1) + "\n"


def _persist(record_id: str, name: str, stem: str, req_path: Path, resp: dict, out: Path,
             scratch: tuple[str, ...]) -> None:
    """Commit one resolved run's evidence, append-only, then drop its per-unit ``scratch``.

    netlist-snapshots/<record_id>/ gets the bench netlist (once per bench) and the
    normalised request under its staged name; corners/<record_id>/ gets the
    coverage-elided report as <stem>.report.json plus the full report's sha256."""
    snap_dir = THIS_DIR / "netlist-snapshots" / record_id
    corner_dir = THIS_DIR / "corners" / record_id
    snap_dir.mkdir(parents=True, exist_ok=True)
    if not (snap_dir / f"{name}.sp").exists():
        R.write_once(snap_dir / f"{name}.sp", (WORK / f"{name}.sp").read_text())
    R.write_once(snap_dir / req_path.name, _normalised_request(req_path))
    text, full_sha = R.klt_report_payload(resp, indent=1)
    R.write_once(corner_dir / f"{stem}.report.json", text)
    R.write_once(corner_dir / f"{stem}.report.json.sha256", full_sha + "\n")
    for pattern in scratch:
        for stale in out.rglob(pattern):
            stale.unlink()


def _nothing_resolved(corner_dir: Path, failures: dict, what: str) -> int:
    """Nothing resolved: drop the run directory, report why, exit 1 (no record)."""
    shutil.rmtree(corner_dir, ignore_errors=True)
    print(f"ERROR: {what}; no record written. Failures:\n  "
          + "\n  ".join(f"{k}: {v}" for k, v in failures.items()), file=sys.stderr)
    return 1


def _publish_record(record_id: str, rec: str, failures: dict, unevidenced: list) -> int:
    """Write the record (append-only), publish the run directory; exit 1 on anything unevidenced."""
    R.write_once(THIS_DIR / "records" / f"{record_id}.md", rec)
    print(f"record: sim/program-read-legs/records/{record_id}.md")
    rc = 1 if (failures or unevidenced) else 0
    rc |= ES.publish_for_runner("program-read-legs", record_id, THIS_DIR / "corners" / record_id, REPO_ROOT)
    return rc


def run_mc(args, pdk, preamble: Path) -> int:
    from concurrent.futures import ThreadPoolExecutor
    defs = M.mc_bench_defs()
    wanted = _select_benches(args, defs, "MC benches")
    if wanted is None:
        return 2
    backend = "local" if args.probe else args.backend
    n_samples = 1 if args.probe else args.mc_n
    points = M.MC_POINTS[:1] if args.probe else M.MC_POINTS
    dirty = R.git_is_dirty(REPO_ROOT)
    record_id = R.allocate_record_id(THIS_DIR, REPO_ROOT)
    corner_dir = THIS_DIR / "corners" / record_id

    jobs = []
    for name in wanted:
        text, meas, smbb, _cand = defs[name]
        _stage_netlist(name, text)
        for pt in points:
            req = M.make_mc_request(f"{name}.sp", meas, smbb, str(preamble), pt, n=n_samples)
            req_path = WORK / f"{name}.{pt[0]}.mc.request.json"
            req_path.write_text(json.dumps(req, indent=1))
            out = (WORK / "probe" / f"mc_{name}_{pt[0]}") if args.probe else (corner_dir / f"{name}.{pt[0]}")
            out.mkdir(parents=True, exist_ok=True)
            jobs.append((name, pt, req_path, out))

    def submit(job):
        name, pt, req_path, out = job
        t0 = time.time()
        # Fleet-refusal retry is the harness's (K.BACKOFF, passed by run_klt above);
        # nothing else is retried, and a batch submit is never replayed locally.
        resp, err = run_klt(req_path, out, backend)
        print(f"== {name}/{pt[0]}: {time.time() - t0:.0f}s status="
              f"{(resp or {}).get('status')} units={(resp or {}).get('corner_count')} "
              f"pass={(resp or {}).get('passed')} err={(resp or {}).get('errored')}", flush=True)
        return job, resp, err

    # Submissions only go through klt (batch fleet via KLT_SIM_BACKEND); the thread pool just
    # overlaps the waits. No local ngspice grid is ever started here (--probe is one unit).
    with ThreadPoolExecutor(max_workers=1 if args.probe else 4) as ex:
        results = list(ex.map(submit, jobs))

    responses: dict[tuple, dict] = {}
    failures: dict[tuple, str] = {}
    for (name, pt, req_path, out), resp, err in results:
        msg, _ = _classify_response(resp, err, "sample")
        if msg is None:
            responses[(name, pt[0])] = resp
        else:
            failures[(name, pt[0])] = msg
    for key, msg in failures.items():
        print(f"   FAILED {key}: {msg[:300]}", file=sys.stderr)
    if args.probe:
        for key, resp in responses.items():
            print(key, json.dumps(list(M.mc_table(resp).items())[:1])[:800])
        return 1 if failures else 0
    if not responses:
        return _nothing_resolved(corner_dir, failures, "no MC request resolved")

    for (name, pt, req_path, out) in jobs:
        key = (name, pt[0])
        if key in responses:
            # per-sample decks/logs are dropped: the report keeps values, seeds and diagnostics
            _persist(record_id, name, f"{name}.{pt[0]}", req_path, responses[key], out,
                     ("corner.cir", "ngspice.log"))

    sections, unevidenced, remotes = [], [], {}
    for name in wanted:
        per_point = {}
        for pt in points:
            key = (name, pt[0])
            label = f"{pt[0]} ({pt[1]}, {pt[2]} C, VDD {pt[3]:.2f} V)"
            resp = responses.get(key)
            if resp is None:
                per_point[label] = None
                unevidenced.append(f"{name}/{pt[0]}: klt sim did not return a report ({failures.get(key, 'not run')[:200]})")
                continue
            remotes[f"{name}/{pt[0]}"] = remote_ids(resp.get("environment", {}).get("remote"))
            tab = M.mc_table(resp)
            short = [lab for lab, v in tab.items() if any(x is None for x in v.values())]
            if short or len(tab) != args.mc_n:
                unevidenced.append(f"{name}/{pt[0]}: {len(tab)} of {args.mc_n} samples returned, "
                                   f"{len(short)} with a missing measurement")
            tab = {k: v for k, v in tab.items() if k not in short}
            if name == "offset":
                per_point[label] = M.analyze_mc_offset(tab) if tab else None
            else:
                per_point[label] = M.analyze_mc_margin(tab, M.bench_iref(name)) if tab else None
        if name == "offset":
            sections.append(("Sense-mirror current offset vs I_ref", RENDER.render_mc_offset(per_point)))
        else:
            k = defs[name][3]
            c = M.B.CANDIDATES[k]
            sections.append((f"Read decision under mismatch, Candidate {k} (Region {c['region']}), "
                             f"I_ref = {M.bench_iref(name):.0e} A", RENDER.render_mc_margin(per_point)))
    rec = RENDER.render_mc_record(record_id, pdk, dirty, args.mc_n, sections, unevidenced, failures, remotes)
    return _publish_record(record_id, rec, failures, unevidenced)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--benches", default="exclusion,ballast,margin1,margin2,margin3,margin3_lowiref")
    ap.add_argument("--backend", default=None, help="klt sim backend (default: $KLT_SIM_BACKEND, then request/local)")
    ap.add_argument("--pdk-root", default=None)
    ap.add_argument("--probe", action="store_true",
                    help="ONE typical corner on the local backend; debug only, nothing recorded")
    ap.add_argument("--check-env", action="store_true")
    ap.add_argument("--mc", action="store_true",
                    help="mismatch Monte Carlo variant (klt `monte_carlo`, vary=mismatch) of the margin "
                         "benches + the mirror-offset bench; default benches then become "
                         "offset,margin1,margin2,margin3,margin3_lowiref")
    ap.add_argument("--mc-n", type=int, default=M.MC_N, help="samples per corner point (default %(default)s)")
    args = ap.parse_args(argv)
    if args.mc and args.benches == ap.get_default("benches"):
        args.benches = "offset,margin1,margin2,margin3,margin3_lowiref"

    try:
        pdk = P.resolve_pdk(args.pdk_root)
    except P.PDKNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 3
    if shutil.which(os.environ.get("KLT", "klt")) is None:
        print("ERROR: klt not found on PATH (set KLT to override).", file=sys.stderr)
        return 3
    print(f"PDK: {pdk.variant} at {pdk.variant_dir} (open_pdks {pdk.revision})")
    if args.check_env:
        print("klt + PDK OK.")
        return 0

    WORK.mkdir(exist_ok=True)
    # Host-specific preamble: design.ngspice include with the resolved absolute path.
    preamble = WORK / "preamble.lib"
    preamble.write_text(
        (THIS_DIR / "models" / "preamble.lib").read_text().replace(
            "$PDK_ROOT/gf180mcuD", str(pdk.variant_dir)))

    if args.mc:
        return run_mc(args, pdk, preamble)

    defs = M.bench_defs()
    wanted = _select_benches(args, defs, "benches")
    if wanted is None:
        return 2

    backend = "local" if args.probe else args.backend
    dirty = R.git_is_dirty(REPO_ROOT)
    record_id = R.allocate_record_id(THIS_DIR, REPO_ROOT)
    responses: dict[str, dict] = {}
    failures: dict[str, str] = {}
    corner_dir = THIS_DIR / "corners" / record_id

    for name in wanted:
        text, meas, smbb, _cand = defs[name]
        _stage_netlist(name, text)
        if args.probe:
            req = M.make_request(f"{name}.sp", meas, smbb, str(preamble), temps=(27,),
                                 processes=("typical",), vdd_points=(M.B.VDD_NOM,))
        else:
            req = M.make_request(f"{name}.sp", meas, smbb, str(preamble))
        req_path = WORK / f"{name}.request.json"
        req_path.write_text(json.dumps(req, indent=1))
        out = (WORK / "probe" / name) if args.probe else (corner_dir / name)
        out.mkdir(parents=True, exist_ok=True)
        t0 = time.time()
        print(f"== {name}: klt sim ({len(req['corners']['process']) * len(req['corners']['temperature_c']) * len(req['corners']['supply_v']['VDD'])} corners, backend={backend or 'env/default'}) ==", flush=True)
        resp, err = run_klt(req_path, out, backend)
        print(f"   {time.time() - t0:.0f}s", flush=True)
        msg, reported = _classify_response(resp, err, "corner")
        if reported:
            print(f"   status={resp.get('status')} corners={resp.get('corner_count')} "
                  f"pass={resp.get('passed')} err={resp.get('errored')}")
        if msg is not None:
            failures[name] = msg
            print(f"   FAILED: {msg[:300]}", file=sys.stderr)
            if reported:
                # Nothing resolved (e.g. the batch submit was rejected): that is a
                # failed submit to report, not evidence to commit. Do NOT fall back
                # to a local grid (host rule): fix the backend and re-run.
                shutil.rmtree(out, ignore_errors=True)
            continue
        responses[name] = resp
        if args.probe:
            tab = M.meas_table(resp)
            for lab, v in tab.items():
                print(lab, json.dumps(v, indent=0)[:1500])
            continue
        # Evidence: frozen netlist + normalised request + full klt response; drop
        # the generated per-corner decks (host paths).
        _persist(record_id, name, name, req_path, resp, out, ("corner.cir",))

    if args.probe:
        return 1 if failures else 0

    if not responses:
        return _nothing_resolved(corner_dir, failures, "no bench produced a resolved report")

    # --- tables -----------------------------------------------------------
    sections = []
    unevidenced = []
    for name in wanted:
        if name not in responses:
            unevidenced.append(f"{name}: klt sim did not return a report ({failures.get(name, 'not run')[:200]})")
            continue
        resp = responses[name]
        tab = M.meas_table(resp)
        unresolved = [lab for lab, v in tab.items() if any(x is None for x in v.values())]
        note = (f"corners requested {resp.get('corner_count')}, passed {resp.get('passed')}, "
                f"errored {resp.get('errored')}, unresolved (some measurement missing): {len(unresolved)}; "
                f"{RENDER.env_summary(resp)}")
        if name == "exclusion":
            sections.append(("Mutual exclusion", note, RENDER.render_exclusion(M.analyze_exclusion(tab))))
        elif name == "ballast":
            sections.append(("Program leg ballast / compliance", note, RENDER.render_ballast(M.analyze_ballast(tab))))
        else:
            k = defs[name][3]
            c = M.B.CANDIDATES[k]
            ir = M.bench_iref(name)
            sections.append((f"Read margin, Candidate {k} (Region {c['region']}), I_ref = {ir:.0e} A", note,
                             RENDER.render_margin(k, M.analyze_margin(tab, ir))))
        if unresolved:
            unevidenced.append(f"{name}: {len(unresolved)} corner(s) with unresolved measurements: "
                               + ", ".join(unresolved[:6]))
    rec = RENDER.render_record(record_id, pdk, dirty, sections, unevidenced, failures)
    return _publish_record(record_id, rec, failures, unevidenced)


if __name__ == "__main__":
    raise SystemExit(main())
