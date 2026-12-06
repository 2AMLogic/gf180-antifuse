#!/usr/bin/env python3
"""sim/hv-pad-protection -- program-voltage (PL) pad and protection paths at
PVT corners (issue #210, part of #203), and the shared-die VPP program path
(issue #797).

One bench = one `klt sim` request = 3 process x 3 temperature x 5 pad levels =
45 corners, submitted to the batch fleet (KLT_SIM_BACKEND=batch); never run as a
local grid. Benches, per candidate (levels are signed: Candidate 3 is driven
negative, as in sim/cell-breakdown-model):

  astd_f   standard analog pad cell gf180mcu_fd_io__asig_5p0 (its ESD diodes to
           DVDD / DVSS) wired to the plate.                       [rejected]
  c0_f     bare pad wired straight to the plate.                  [rejected]
  c1_f/s   bare pad + series ppolyf_u_2k_6p0 ballast; fast / slow ramp. [chosen]
  jn_<m>_f c1_f plus a PDK junction diode `m` on the plate node (the plate's
           diffusion type is a layout question; one bench per possibility).
  nbh_f/s  c1 on the selected cell AND a second, unprogrammed cell on the same
           BL/WL whose own PL pad is left high-impedance (policy a).
  nbd_f    the same, neighbour PL pad driven to 0 V (policy b).

The shared-die decks (#797; `--shared-die`, Candidate 1, the candidate the VPP
program leg reaches) differ only in the pad diode:

  sd_base        the bare VPP pad feeding the committed program leg and, through
                 it, the selected Region I cell.
  sd_dw2ps_a1    plus one diode_dw2ps on the pad, the archived jn_dw2ps_f size.
  sd_dw2ps_a1k   the same at 1024x that area.
  sd_dw2ps_dc    the two pad diodes alone, reverse-biased and swept past `bv`: what
                 their DC reverse current is, to read `ijn_hold` against.

Stimulus, source impedance, cable and coupling capacitances, filament and
access resistances are PLACEHOLDERS (see README); the V_bd are the ASSUMED
values of design/breakdown/breakdown_params.spice. The filament is a threshold
switch, not the stochastic model: this is a pad-path rating bench, not a yield
claim (that is sim/programming-yield).

    python3 sim/hv-pad-protection/run_experiment.py --candidates 1,2,3   # fleet
    python3 sim/hv-pad-protection/run_experiment.py --shared-die         # fleet, #797 decks
    python3 sim/hv-pad-protection/run_experiment.py --smoke 2:c1_f       # ONE local corner
    python3 sim/hv-pad-protection/run_experiment.py --check RECORD_ID    # re-apply the rules

Bench staging, submission and report persistence (stage_and_run_bench,
persist_report) and the one-corner local probe (run_local_smoke, here with a
single submission) are sim/cell-breakdown-model's; this file keeps its own
rule that only a report carrying a `corners` key is persisted.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent

sys.path.insert(0, str(SIM_DIR))
from harness import evidence_store as ES  # noqa: E402
from harness import report as R  # noqa: E402
from harness.modload import facade_hooks, load_module  # noqa: E402

M = load_module(THIS_DIR / "model.py", "sim_hv_model")
RENDER = load_module(THIS_DIR / "render.py", "sim_hv_render")


# Library surface of model.py/render.py, read through live (see modload.facade_hooks).
__getattr__, __dir__ = facade_hooks(globals(), M, RENDER)


def smoke(spec: str) -> int:
    n, bench = spec.split(":")[:2]
    cand, pdk, defaults, vbd = M.setup(int(n))
    M.CB.fleet_lib_root(pdk)
    shared = bench in M.SD_ALL
    defs = M.sd_bench_defs() if shared else M.bench_defs(cand.n)
    lv = M.levels(cand, vbd)
    work = REPO_ROOT / "sim" / ".artifact-scratch" / "hv-pad-smoke"
    work.mkdir(parents=True, exist_ok=True)
    if shared:
        text, meas, req = sd_build(bench, defs[bench], cand, pdk, defaults, vbd, lv)
    else:
        text, meas = M.body(bench, defs[bench], cand, pdk, defaults, vbd)
        req = M.make_request(defs[bench], pdk, meas, lv)
    cr = req["corners"]
    cr["process"], cr["temperature_c"] = cr["process"][:1], [27.0]
    if "supply_v" in cr:
        cr["supply_v"] = {"vamp": [lv[3]]}
    req["backend"] = "local"
    req.pop("batch", None)
    report, err = M.CB.run_local_smoke(work, text, req, retry=M.CB.K.NO_RETRY, outdir="out")
    if report is None or not report.get("corners"):
        print("smoke FAILED:", err or report)
        return 1
    c = report["corners"][0]
    print(c["status"], {m["name"]: m["value"] for m in c["measurements"]}, c.get("diagnostics"))
    return 0 if c["status"] == "pass" else 1


def run_bench(bdir: Path, bench: str, text: str, req: dict, grade):
    """Stage, submit and persist ONE bench (write-once) and grade its report.

    -> (graded rows, False), or (the failure text, True) after writing
    ``submit-error.txt``: only a report carrying a ``corners`` key is persisted.
    """
    t0 = time.time()
    report, err = M.CB.stage_and_run_bench(bdir, text, req)
    if report is None or "corners" not in report:
        msg = err if report is None else json.dumps(report.get("error"))
        R.write_once(bdir / "submit-error.txt", str(msg) + "\n")
        print(f"   {bench}: SUBMIT ERROR {str(msg)[:200]}", flush=True)
        return f"submit failed: {str(msg)[:300]}", True
    M.CB.persist_report(bdir, report)
    env = report.get("environment", {})
    print(f"   {bench}: {report.get('status')} ({len(report['corners'])} corners, {time.time() - t0:.0f}s, "
          f"job {(env.get('remote') or {}).get('job_id')})", flush=True)
    return grade(report), False


def sd_sizes(defaults: dict) -> dict:
    return {size: M.pad_diode(defaults, size) for size in ("a1", "a1k")}


def sd_build(bench: str, bd: dict, cand, pdk, defaults: dict, vbd: float, lv: list[float]):
    """(deck text, measurements, request) of one shared-die deck."""
    if bd["kind"] == "sd_dc":
        text, meas = M.sd_dc_body(pdk, defaults, lv)
        return text, meas, M.sd_dc_request(pdk, meas)
    text, meas = M.sd_body(bench, bd, cand, pdk, defaults, vbd)
    return text, meas, M.sd_request(pdk, meas, lv)


def sd_grade(bd: dict, cand, vbd: float, lv: list[float]):
    """The collector of one shared-die deck's report."""
    if bd["kind"] == "sd_dc":
        return lambda rep: M.sd_dc_collect(rep, lv)
    return lambda rep: M.sd_collect(rep, bd, cand, vbd)


def sd_maps() -> list[dict]:
    return [M.connection_map(variant) for variant, _role in M.SD_VARIANTS]


def run_shared_die(benches: list[str]) -> int:
    pdk = M.P.resolve_pdk()
    M.CB.fleet_lib_root(pdk)
    cand, pdk, defaults, vbd = M.setup(M.SD_CAND, pdk)
    defs = M.sd_bench_defs()
    lv = M.levels(cand, vbd)
    dirty = R.git_is_dirty(REPO_ROOT)
    bad_benches = sorted(set(benches) - set(M.SD_ALL))
    if bad_benches:
        print(f"unknown shared-die deck(s): {', '.join(bad_benches)}; choose from {', '.join(M.SD_ALL)}")
        return 2
    rid = R.allocate_record_id(THIS_DIR, REPO_ROOT)
    git_sha = rid.rsplit("-", 1)[-1]  # allocate_record_id already captured HEAD
    base = THIS_DIR / "corners" / rid
    print(f"== Shared-die program path, Candidate {cand.n} (Region {cand.region}) record {rid}")
    R.write_once(base / "run-provenance.json", json.dumps({"git_sha": git_sha, "dirty": dirty}) + "\n")
    results: dict = {}
    rc = 0
    for bench in benches:
        bdir = base / f"c{cand.n}" / bench
        bdir.mkdir(parents=True, exist_ok=False)
        text, meas, req = sd_build(bench, defs[bench], cand, pdk, defaults, vbd, lv)
        results[bench], failed = run_bench(bdir, bench, text, req, sd_grade(defs[bench], cand, vbd, lv))
        rc |= failed
    results = {bench: results[bench] for bench in M.SD_ALL if bench in results}
    R.write_once(THIS_DIR / "records" / f"{rid}.md",
                 RENDER.render_sd(rid, cand, vbd, lv, results, sd_maps(), dirty, git_sha=git_sha, sizes=sd_sizes(defaults)))
    print(f"   record: records/{rid}.md")
    rc |= ES.publish_for_runner("hv-pad-protection", rid, base, REPO_ROOT)
    return rc


def check(rid: str, cand_ns: list[int]) -> int:
    """Re-apply verdicts.py to a record's saved reports and print what its decks say.

    A shared-die record (its ``sd_base`` report is present) is re-graded and
    re-rendered whole; a per-plate record bench by bench.
    """
    base = ES.run_dir_for_reading("hv-pad-protection", rid, REPO_ROOT, THIS_DIR / "corners" / rid)
    cand, _, _, vbd = M.setup(M.SD_CAND)
    defs = M.sd_bench_defs()
    if (base / f"c{cand.n}" / M.SD_BENCHES[0] / "report.json").is_file():
        results, bad = {}, 0
        lv = M.levels(cand, vbd)
        for bench in M.SD_ALL:
            rp = base / f"c{cand.n}" / bench / "report.json"
            if rp.is_file():
                results[bench] = sd_grade(defs[bench], cand, vbd, lv)(json.loads(rp.read_text()))
                bad += any(c.startswith("error") or c == "no-measurement" for r in results[bench] for c in r["codes"])
            else:
                results[bench] = f"no report for {bench}"
        print(RENDER.render_sd(rid, cand, vbd, lv, results, sd_maps(), False,
                               sizes=sd_sizes(M.setup(M.SD_CAND)[2])), end="")
        return 1 if bad else 0
    bad = 0
    for n in cand_ns:
        cand, _, _, vbd = M.setup(n)
        for bench, bd in M.bench_defs(n).items():
            rp = base / f"c{n}" / bench / "report.json"
            if not rp.is_file():
                continue
            rows = M.collect(json.loads(rp.read_text()), bd, cand, vbd)
            codes = {c for r in rows for c in r["codes"]}
            print(f"C{n} {bench}: {len(rows)} corners, violations: {sorted(codes) or 'none'}")
            bad += any(c.startswith("error") or c == "no-measurement" for c in codes)
    return 1 if bad else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--candidates", default="1,2,3")
    ap.add_argument("--benches", default=None, help="comma list; default all")
    ap.add_argument("--smoke", metavar="N:BENCH", help="ONE local corner, debug only, records nothing")
    ap.add_argument("--check", metavar="RECORD_ID",
                    help="re-apply verdicts.py to a record's saved reports (committed bytes where they "
                         "exist, else fetched from the artifact store)")
    ap.add_argument("--shared-die", action="store_true",
                    help="run the #797 shared-die decks (default: sd_base, sd_dw2ps_a1, sd_dw2ps_a1k)")
    args = ap.parse_args(argv)
    wanted = [int(x) for x in args.candidates.split(",")]
    if args.smoke:
        return smoke(args.smoke)
    if args.check:
        return check(args.check, wanted)
    if args.shared_die:
        return run_shared_die(args.benches.split(",") if args.benches else list(M.SD_ALL))
    pdk = M.P.resolve_pdk()
    M.CB.fleet_lib_root(pdk)
    dirty = R.git_is_dirty(REPO_ROOT)
    rc = 0
    for n in wanted:
        cand, pdk, defaults, vbd = M.setup(n, pdk)
        defs = M.bench_defs(n)
        names = args.benches.split(",") if args.benches else list(defs)
        lv = M.levels(cand, vbd)
        rid = R.allocate_record_id(THIS_DIR, REPO_ROOT)
        git_sha = rid.rsplit("-", 1)[-1]  # allocate_record_id already captured HEAD
        base = THIS_DIR / "corners" / rid
        print(f"== Candidate {n} (Region {cand.region}) record {rid}")
        R.write_once(base / "run-provenance.json", json.dumps({"git_sha": git_sha, "dirty": dirty}) + "\n")
        results: dict = {}
        for bench in names:
            bdir = base / f"c{n}" / bench
            bdir.mkdir(parents=True, exist_ok=False)
            text, meas = M.body(bench, defs[bench], cand, pdk, defaults, vbd)
            req = M.make_request(defs[bench], pdk, meas, lv)
            results[bench], failed = run_bench(bdir, bench, text, req,
                                               lambda rep, bd=defs[bench]: M.collect(rep, bd, cand, vbd))
            rc |= failed
        R.write_once(THIS_DIR / "records" / f"{rid}.md", RENDER.render(rid, cand, vbd, lv, results, dirty, git_sha=git_sha))
        print(f"   record: records/{rid}.md")
        rc |= ES.publish_for_runner("hv-pad-protection", rid, base, REPO_ROOT)
        time.sleep(1.1)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
