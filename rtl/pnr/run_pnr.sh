#!/usr/bin/env bash
# Re-run place-and-route for antifuse_digital_top and refresh the committed
# artifacts. One local OpenROAD run; no grid.
#   rtl/pnr/run_pnr.sh --a2            N = 32 on the post-A2 RTL, outputs under rtl/pnr/a2/
#   rtl/pnr/run_pnr.sh --n3 --a2       N = 3 on the post-A2 RTL, outputs under rtl/pnr/n3/a2/
#   rtl/pnr/run_pnr.sh [--n3] [--a2] --check  cheap provenance check of the committed report
#   rtl/pnr/run_pnr.sh [--n3] [--a2] --rerun  full re-run diffed against the committed report
# Without --a2 the selection is a pre-A2 route (rtl/pnr at N = 32, rtl/pnr/n3
# at N = 3). Those are historical evidence (signoff/pre-a2-audit.json): --check
# and --rerun replay them, and they are never rewritten here.
set -euo pipefail
# Run from the repo root: the dockerized openroad wrapper mounts only $PWD, and
# the netlist (rtl/synth) is outside rtl/pnr.
cd "$(dirname "$0")/../.."
# N = 32 stays on klayout-tools 0.8.0. The N = 3 request carries
# constraints.setup_margin_ns, which 0.8.0 silently ignores: it runs such a
# request without error, emits no timing_repair block and routes without the
# margin (back to the failing baseline). The field landed in klayout-tools
# PR #8476 (closing #8464) and no tagged release carries it as of 2026-12-02
# (latest v0.9.2), so --n3 pins that merge commit, as rtl/run_gate_sim.sh does
# for its own unreleased rev. KLT_CMD overrides both.
KLT=${KLT_CMD:-uvx --from klayout-tools==0.8.0 klt}
KLT_N3=${KLT_CMD:-uvx --from klayout-tools@git+https://github.com/2AMLogic/klayout-tools.git@e2e4ae09267bb916c90ea90efd49b91fcf6fc91f klt}
# --a2 routes the post-A2 netlist beside the pre-A2 route of the same N:
# rtl/synth/a2 at N = 32 under rtl/pnr/a2 (issue #857), rtl/synth/n3/a2 at
# N = 3 under rtl/pnr/n3/a2 (issue #820). The pre-A2 routes stay untouched:
# the placed macros under layout/ embed their GDS, and signoff/manifest.json,
# rtl/sta and the gate-level and characterization reports pin them.
case "${1:-}" in --n3) SEL=n3; KLT=$KLT_N3; shift ;; esac
case "${1:-}" in --a2) SEL=${SEL:+$SEL/}a2; shift ;; esac
D=rtl/pnr${SEL:+/$SEL}
REQ=$D/antifuse_digital_top.pnr.json
REPORT=$D/antifuse_digital_top.pnr.report.json
PDK_ARGS=(--pdk gf180mcuD)
case "${1:-}" in
  --check) exec $KLT place-and-route "$REQ" "${PDK_ARGS[@]}" --check "$REPORT" ;;
  --rerun) exec $KLT place-and-route "$REQ" "${PDK_ARGS[@]}" --check "$REPORT" --rerun ;;
  "") ;;
  *) echo "usage: $0 [--n3] [--a2] [--check|--rerun]" >&2; exit 2 ;;
esac
case "$D" in */a2) ;; *)
  echo "run_pnr.sh: $D is pre-A2 evidence and is not regenerated; select a post-A2 route with --a2" >&2
  exit 2 ;;
esac
$KLT place-and-route "$REQ" "${PDK_ARGS[@]}" --format json > "$REPORT.tmp"
mv "$REPORT.tmp" "$REPORT"
python3 -I - "$REPORT" "$D" <<'PY'
import json, shutil, sys
r = json.load(open(sys.argv[1]))
for key, dst in (("gds_path", "antifuse_digital_top.gds"),
                  ("def_path", "antifuse_digital_top.def"),
                  ("verilog_path", "antifuse_digital_top_routed.v")):
    shutil.copyfile(r[key], f"{sys.argv[2]}/{dst}")
PY
# PRESERVE_RAW=<path> copies the pre-scrub report aside first, for an evidence
# run that must show what klt actually emitted before scrubbing (issue #316).
[ -z "${PRESERVE_RAW:-}" ] || cp "$REPORT" "$PRESERVE_RAW"
python3 -I rtl/scrub_report_paths.py "$REPORT"
# Anything the scrubber could not collapse is an absolute host path; the lint
# stops the run here instead of letting it into the append-only committed
# report (issue #316). Exit 3 on findings, 0 clean.
$KLT env-provenance lint-envelope "$REPORT"
# The macro's LEF abstract (issue #820): pins from the report's `pins` block,
# PORT geometry from the routed GDS. Committed beside the GDS, DEF and Verilog.
# Its own klt pin (>= 0.9.0, for lef-abstract --obs-mode), not the P&R one.
python3 -I rtl/pnr/macro_lef.py "$D"
# The T1 item 2 attestation binds the post-A2 N = 32 route
# (signoff/manifest.json); the N = 3 route is not attested.
[ "$D" != rtl/pnr/a2 ] || python3 -I rtl/pnr/attest.py
