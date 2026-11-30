#!/usr/bin/env python3
"""Deterministic per-split characterization report (T1 item 8 groundwork).

Pure post-processing: reads the committed, append-only evidence named in
``inputs.json``, verifies it against the hashes pinned there, and emits a
content-addressed bundle (``bundles/<bundle-id>/report.json`` + ``report.md``).
No simulation is run.

Two input types, selected per record by ``input_type``:

* ``legacy_log`` -- the retired local-ngspice harness's record, netlist
  snapshot and raw ``corners/<rid>/*.log`` files (#97).
* ``klt_run_report`` (#603) -- the ``klt sim`` campaign's per-region records
  and the ``klt/runs/<run-id>/<sub-config>/<request>/report.json`` files they
  summarise: the access-device ``ioff`` / ``ron`` pair and the capacitor C-V
  ``ilk`` / ``cval`` pair. Per-corner decoding is the campaign's own
  (``klt/model.py``: ``ioff_points``, ``ron_points``, ``cv_leak_points``,
  ``cv_cap_points``), every corner keeps its klt status, and every value's
  locator names the report and the ``corner_id`` it came from. The design
  netlist is checked against the sha256 each report's ``netlist_closure``
  recorded for it, and the PDK against the worker's executed stamp.

Rules this generator enforces (see README.md in this directory):

* Input selection is explicit: only records listed in ``inputs.json`` are
  read, and each is pinned by sha256 (legacy: record file, netlist snapshot,
  and a digest over every raw log it covers; klt: record file and every
  run report it selects).
* Split populations are never pooled: every value is keyed by region
  (candidate), access-sizing x capacitor-geometry sub-configuration and corner,
  and carries a source locator (file path + measurement name).
* Missing, hash-mismatched, superseded, incompatible and failed inputs are
  disclosed, and any disclosure forces ``status`` != ``complete``.
* Programming yield, full sense margin and retention are always emitted as
  ``unmeasured`` until a supported input type exists.
* The item-8 generic envelope is only emitted for a ``complete`` report.

The library itself lives in the sibling model.py (schema, policies, the shared
record checks and grid reduction), loaders.py (the two evidence loaders and
report assembly) and render.py (Markdown, item-8 envelope); this file is the
CLI driver and re-exports their surface, so loading build_report.py as a
library (as the tests do) keeps every attribute unchanged.

Stdlib only. Usage::

    python3 sim/characterization-report/build_report.py            # write bundle
    python3 sim/characterization-report/build_report.py --check    # verify committed bundle
    python3 sim/characterization-report/build_report.py --print-pins  # hashes for inputs.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))
from harness.modload import facade_hooks, load_module  # noqa: E402

# The library siblings are loaded once each under fixed unique names (never a bare
# `import`, which under python3 -I has no script dir on sys.path and would collide in
# sys.modules with other experiments' sibling modules).
# model first: loaders.py and render.py reuse the already-loaded copy from sys.modules.
M = load_module(HERE / "model.py", "sim_cr_model")
LOADERS = load_module(HERE / "loaders.py", "sim_cr_loaders")
RENDER = load_module(HERE / "render.py", "sim_cr_render")


# Library surface of model.py/loaders.py/render.py, read through live (see modload.facade_hooks).
__getattr__, __dir__ = facade_hooks(globals(), M, LOADERS, RENDER)


def build(root: Path, manifest_path: Path) -> tuple[dict, str, str]:
    report, bundle_id = LOADERS.assemble_report(root, manifest_path)
    return report, RENDER.render_md(report), bundle_id


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT, help="repository root")
    ap.add_argument("--inputs", type=Path, default=None, help="inputs manifest (default: <this dir>/inputs.json)")
    ap.add_argument("--check", action="store_true", help="verify the committed bundle reproduces byte-for-byte")
    ap.add_argument("--print-pins", action="store_true", help="print current hashes for each selected record")
    ap.add_argument("--emit-envelope", action="store_true", help="print the generic item-8 envelope (refused unless complete)")
    args = ap.parse_args(argv)
    root = args.root.resolve()
    inputs = (args.inputs or (root / "sim/characterization-report/inputs.json")).resolve()

    if args.print_pins:
        manifest = json.loads(inputs.read_text())
        for sel in manifest["records"]:
            is_klt = sel.get("input_type", M.LEGACY_INPUT) == M.KLT_INPUT
            out = {"record_id": sel["record_id"], "input_type": M.KLT_INPUT if is_klt else M.LEGACY_INPUT}
            out.update(M.record_pins(root, manifest["experiment_dir"], sel))
            print(json.dumps(out, indent=2))
        return 0

    report, md, bundle_id = build(root, inputs)
    rj = M.canonical(report)
    out = inputs.parent / "bundles" / bundle_id
    if args.emit_envelope:
        print(M.canonical(RENDER.envelope_for(report)), end="")
        return 0
    if args.check:
        for name, want in (("report.json", rj), ("report.md", md)):
            f = out / name
            if not f.is_file():
                print(f"check: {f} missing", file=sys.stderr)
                return 1
            if f.read_text() != want:
                print(f"check: {f} differs from regenerated output", file=sys.stderr)
                return 1
        print(f"check: bundle {bundle_id} reproduces byte-for-byte (status {report['status']})")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    for name, want in (("report.json", rj), ("report.md", md)):
        f = out / name
        if f.exists() and f.read_text() != want:
            print(f"refusing to overwrite {f}: bundles are append-only; change inputs.json "
                  "(new bundle id) to mint a new bundle", file=sys.stderr)
            return 2
        f.write_text(want)
    print(f"bundle {bundle_id}: status {report['status']} -> {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
