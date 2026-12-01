#!/usr/bin/env python3
"""sim/demo-legs-post-layout/run_experiment.py -- post-layout record of the routed demo analog assembly.

The decks drive the extracted `demo_analog` assembly (layout/demo_analog/pex,
klt extract of the routed legs + 3 x 3 array + selectors on
layout/demo_analog/demo_analog.gds: 110 devices, lumped series R per net
terminal, net-to-substrate and overlap coupling C, every body biased) at the
demo bias PR #599 sizes: a checkerboard 3 x 3 Region I matrix of Candidate 1
cells, one pg_n06 pass gate per column (BLG_I to BL_c) and per row (PLG_I
return, tied to VSS by the assembly's routing), the six ls_hv06 level
shifters, and the legs' shared bit line. Every device in the deck comes from
the extraction; the deck copy only

  * renames the anonymous nets ($ does not survive klt's print block),
  * binds the ballast to its 6.0 V-area model (klt names the base class),
  * re-binds the nine extracted linear capacitor cards to the PDK
    `cap_nmos_03v3` model at the drawn geometry, the committed cell model,
  * carries the observed internal nets under schematic names, and
  * splits the selected cell's bit-line star resistor around a 0 V source:
    the series ammeter in the selected cell's bit line, in every variant.

Ideal or modelled elements, stated in every record: the selects come from
ideal logic-level sources (the digital macro is not extracted), the
supplies are bench rails, the breakdown element and the programmed-state
filaments are the assumed models every sim/ record uses.

prog_a11 / prog_a10  one VPP pulse at the demo bias, selected site (1,1)
                      [Gmin] then (1,0) [G2x], stock and breakdown-element
                      selected cell, with the two unselected same-row
                      neighbours observed on both.
read                 the extracted sense path on an intact and two assumed-
                      filament programmed selected sites.
excl                 both enables in every state with the bit line held at 0 V
                      and at VPP; the current each leg puts on the line.

stdlib only; the harness (sim/harness) and sim/cell-breakdown-model are used
as libraries.

The library itself lives in the siblings model.py (constants, extraction
resolution, analysis), benches.py (deck/request builders) and render.py
(record renderers); this file is the CLI driver and re-exports their surface,
so loading run_experiment.py as a library (as downstream drivers and tests
do) keeps every attribute unchanged.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
SIM_DIR = THIS_DIR.parent
REPO_ROOT = SIM_DIR.parent
sys.path.insert(0, str(SIM_DIR))
from harness import evidence_store as ES  # noqa: E402
from harness import pdk as P  # noqa: E402
from harness import report as R  # noqa: E402
from harness.modload import facade_hooks, load_module  # noqa: E402

# The library siblings are loaded once each under fixed unique names (never a
# bare `import`, which under python3 -I has no script dir on sys.path and
# would collide in sys.modules with other experiments' sibling modules).
# model first: benches.py and render.py reuse the already-loaded copy from sys.modules.
M = load_module(THIS_DIR / "model.py", "sim_dl_model")
DECKS = load_module(THIS_DIR / "benches.py", "sim_dl_benches")
RENDER = load_module(THIS_DIR / "render.py", "sim_dl_render")


# Library surface of model.py/benches.py/render.py, read through live (see modload.facade_hooks).
__getattr__, __dir__ = facade_hooks(globals(), M, DECKS, RENDER)


# ---------------------------------------------------------------------------
# Driver
# ---------------------------------------------------------------------------


def probe(bench, variant, pdk):
    """ONE typical corner of ONE bench, locally -- a debug aid, not evidence."""
    work = THIS_DIR / ".work" / f"probe-{time.strftime('%Y%m%d-%H%M%S')}-{bench}-{variant}"
    work.mkdir(parents=True)
    os.environ["PDK_ROOT"] = str(pdk.variant_dir.parent)
    body, ms = DECKS.build(bench, variant, pdk, work, str(pdk.variant_dir))
    (work / "body.spice").write_text(body)
    req = DECKS.make_request(bench, ms, 45)
    req["backend"] = "local"
    req["corners"]["process"] = req["corners"]["process"][:1]
    req["corners"]["temperature_c"] = [27.0]
    req["corners"]["supply_v"] = {k: [v[1]] for k, v in req["corners"]["supply_v"].items()}
    (work / "request.json").write_text(json.dumps(req, indent=2))
    report, err = M.CB.run_klt(work / "request.json", work / "klt", "local")
    if report is None or "corners" not in report:
        print(f"probe {bench}/{variant}: klt failed: {err or report}")
        return 1
    c = report["corners"][0]
    print(f"probe {bench}/{variant}: {c['corner_id']} status={c['status']}; work dir {work}")
    for m in c["measurements"]:
        print(f"   {m['name']} = {m['value']}")
    for d in c.get("diagnostics") or []:
        print("   DIAG", json.dumps(d)[:400])
    return 0 if c["status"] == "pass" else 1


def deck_plan(pdk, rid):
    root = THIS_DIR / "corners" / rid
    decks = {}
    for name in M.expected_decks():
        bench, _, variant = name.partition(".")
        decks[name] = DECKS.deck_files(bench, variant, pdk, root / name)
    return decks


def spice_hashes(root, paths):
    """Hash each file reached by the model library / wrapper include graph once."""
    hashes = {}
    pending = list(paths)
    while pending:
        path = pending.pop()
        key = path.relative_to(root).as_posix()
        if key in hashes:
            continue
        hashes[key] = M.CB.sha256(path)
        for line in path.read_text().splitlines():
            fields = line.split()
            if len(fields) < 2:
                continue
            op = fields[0].lower()
            if op in (".include", ".inc") or (op == ".lib" and len(fields) >= 3
                                              and not fields[2].startswith(("$", ";", "*"))):
                target = fields[1].strip("\"'")
                pending.append(Path(os.path.normpath(path.parent / target)))
    return hashes


def digest(content):
    return hashlib.sha256(content.encode()).hexdigest()


def input_fingerprint(pdk, decks):
    libraries = {pdk.variant_dir / json.loads(files["request.json"])["models"]["lib"] for files in decks.values()}
    return {
        "assembly_gds": M.CB.sha256(M.GDS), "extracted_spice": M.CB.sha256(M.EXTRACTED),
        "pex_report": M.CB.sha256(M.ANALOG / "pex/pex_report.json"),
        "wrapper_inputs": spice_hashes(REPO_ROOT, [M.CB.WRAPPERS]),
        "pdk": {"variant": pdk.variant, "revision": pdk.revision,
                "files": spice_hashes(pdk.variant_dir, [pdk.design_ngspice, *libraries])},
        "decks": {name: {filename: digest(content) for filename, content in files.items()}
                  for name, files in decks.items()},
    }


def check_inputs(root, fingerprint):
    """Check all saved inputs and report receipts before reusing any result."""
    path = root / "inputs.json"
    if not path.is_file():
        return f"no inputs.json under {root.name}"
    if json.loads(path.read_text()) != fingerprint:
        return "the generated decks, requests or model inputs differ from inputs.json"
    for name, files in fingerprint["decks"].items():
        directory = root / name
        report = directory / "report.json"
        if not report.exists():
            continue
        for filename, expected in files.items():
            saved = directory / filename
            if not saved.is_file() or M.CB.sha256(saved) != expected:
                return f"{name}/{filename} differs from the submitted inputs"
        receipt = directory / "report-inputs.json"
        if not receipt.is_file() or json.loads(receipt.read_text()) != report_receipt(fingerprint, name, report):
            return f"{name}/report.json does not match its submission receipt"
    return None


def report_receipt(fingerprint, name, report):
    inputs = json.dumps(fingerprint, sort_keys=True)
    return {"deck": name, "inputs_sha256": digest(inputs), "report_sha256": M.CB.sha256(report)}


def tracked(path):
    """Whether git tracks the path (committed evidence is never rewritten)."""
    return subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "--error-unmatch", str(path)],
                          capture_output=True).returncode == 0


def run(pdk, note, resume, benches):
    rid = resume or R.allocate_record_id(THIS_DIR, REPO_ROOT)
    root = THIS_DIR / "corners" / rid
    record = THIS_DIR / "records" / f"{rid}.md"
    if resume and (tracked(record.relative_to(REPO_ROOT)) or tracked(root.relative_to(REPO_ROOT))
                   or ES.manifest_path(REPO_ROOT, "demo-legs-post-layout", rid).exists()):
        print(f"ERROR: {rid} already has committed or published evidence; start a new record", file=sys.stderr)
        return 2
    if resume and not (root / "inputs.json").is_file():
        print(f"ERROR: no inputs.json under {rid}; refusing to resume", file=sys.stderr)
        return 2
    os.environ["PDK_ROOT"] = str(pdk.variant_dir.parent)  # stage the exact resolved model tree
    decks = deck_plan(pdk, rid)
    fingerprint = input_fingerprint(pdk, decks)
    results, rc = {}, 0
    if resume:
        problem = check_inputs(root, fingerprint)
        if problem:
            print(f"ERROR: refusing to resume {rid}: {problem}", file=sys.stderr)
            return 2
        # A resumed summary includes previously submitted benches too.
        benches = [b for b in M.BENCHES if b in benches or any(
            (root / name / "report.json").exists() for name in M.expected_decks([b]))]
    else:
        root.mkdir(parents=True, exist_ok=False)
        R.write_once(root / "inputs.json", json.dumps(fingerprint, indent=2) + "\n")
    for name in M.expected_decks(benches):
        bdir = root / name
        report_path = bdir / "report.json"
        report, err = None, None
        if bdir.exists() and resume and report_path.is_file() and status_of(report_path) in ("pass", "pass_partial"):
            report = json.loads(report_path.read_text())
        else:
            if bdir.exists():
                if report_path.is_file() or tracked(bdir.relative_to(REPO_ROOT)):
                    print(f"ERROR: {bdir.relative_to(REPO_ROOT)} holds a report that did not pass; a resume never rewrites "
                          "one -- start a new record", file=sys.stderr)
                    return 2
                shutil.rmtree(bdir)   # an interrupted attempt that never produced a report
            bdir.mkdir(parents=True)
            for filename, content in decks[name].items():
                R.write_once(bdir / filename, content)
            t0 = time.time()
            report, err = M.CB.run_klt(bdir / "request.json", bdir / ".work" / "klt", None)
            if report is not None:
                text, full_sha = R.klt_report_payload(report, indent=2)
                R.write_once(bdir / "report.json", text)
                R.write_once(bdir / "report.json.sha256", full_sha + "\n")
                receipt = report_receipt(fingerprint, name, report_path)
                R.write_once(bdir / "report-inputs.json", json.dumps(receipt, indent=2) + "\n")
            env = (report or {}).get("environment", {})
            status = (report or {}).get("status", "submit-error")
            print(f"   {name}: {status} ({time.time()-t0:.0f}s, job {env.get('remote')})"
                  + (f" ERROR {str(err)[:300]}" if err else ""), flush=True)
            if status not in ("pass", "pass_partial"):
                rc = 1
                if (report or {}).get("error"):
                    err = str(report["error"])
                R.write_once(bdir / "submit-error.txt", str(err) + "\n")
        env = (report or {}).get("environment", {})
        results[name] = {"status": (report or {}).get("status", "submit-error"), "remote": env.get("remote"), "error": err,
                         "coverage": M.coverage(report) if report and "corner_count" in report else None, "report": report}
    summary = RENDER.render(rid, results, note, expected=M.expected_decks())
    if resume and record.exists():
        # Complete the new file before atomically replacing an uncommitted summary.
        with tempfile.TemporaryDirectory(dir=record.parent) as temp:
            staged = Path(temp) / record.name
            staged.write_text(summary)
            staged.replace(record)
    else:
        R.write_once(record, summary)
    rc |= ES.publish_for_runner("demo-legs-post-layout", rid, THIS_DIR / "corners" / rid, REPO_ROOT)
    return rc


def status_of(path):
    try:
        return json.loads(path.read_text()).get("status")
    except (OSError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--pdk-root", default=None)
    ap.add_argument("--probe", metavar="BENCH[/VARIANT]", help="one typical corner locally, records nothing")
    ap.add_argument("--note", default=None)
    ap.add_argument("--resume", default=None, metavar="RECORD_ID")
    ap.add_argument("--render-only", default=None, metavar="RECORD_ID",
                    help="re-render an existing record from its decks' saved reports; submits nothing")
    ap.add_argument("--benches", default=",".join(M.BENCHES))
    args = ap.parse_args()
    try:
        pdk = P.resolve_pdk(args.pdk_root)
    except P.PDKNotFoundError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.probe:
        bench, _, variant = args.probe.partition("/")
        return probe(bench, variant or M.VARIANTS[bench][0] or "st", pdk)
    if args.render_only:
        return render_only(pdk, args.render_only, args.note)
    benches = [b for b in args.benches.split(",") if b]
    unknown = [b for b in benches if b not in M.BENCHES]
    if unknown:
        ap.error(f"unknown benches {unknown}")
    return run(pdk, args.note, args.resume, benches)


def render_only(pdk, rid, note):
    """Re-render `records/<rid>.md` from every deck's saved report.

    After a run publishes, the evidence store moves the decks' files from
    corners/<rid>/ to its scratch directory (ES.scratch_dir); both are read."""
    record = THIS_DIR / "records" / f"{rid}.md"
    if record.exists() or tracked(record.relative_to(REPO_ROOT)):
        print(f"ERROR: record {rid} already exists; start a new record", file=sys.stderr)
        return 2
    roots = [THIS_DIR / "corners" / rid, ES.scratch_dir(REPO_ROOT, "demo-legs-post-layout", rid)]
    root = next((r for r in roots if (r / "inputs.json").is_file()), None)
    if root is None:
        print(f"ERROR: no inputs.json for {rid}; refusing to re-render", file=sys.stderr)
        return 2
    problem = check_inputs(root, input_fingerprint(pdk, deck_plan(pdk, rid)))
    if problem:
        print(f"ERROR: refusing to re-render: {problem}", file=sys.stderr)
        return 2
    results = {}
    for name in M.expected_decks():
        path = root / name / "report.json"
        if not path.is_file():
            continue
        report = json.loads(path.read_text())
        env = report.get("environment", {})
        results[name] = {"status": report.get("status", "submit-error"), "remote": env.get("remote"), "error": None,
                         "coverage": M.coverage(report), "report": report}
    if not results:
        print(f"ERROR: no deck report for {rid} under either root; nothing written", file=sys.stderr)
        return 2
    R.write_once(record, RENDER.render(rid, results, note, expected=M.expected_decks()))
    print(f"re-rendered {record.relative_to(REPO_ROOT)} from {len(results)} deck report(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
