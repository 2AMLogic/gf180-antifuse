#!/usr/bin/env bash
# Re-run klt drc on the routed GDS and refresh the committed report. One local
# klt drc run (a single unit); no grid.
#   rtl/pnr/run_drc.sh --a2            N = 32 on the post-A2 RTL, report under rtl/pnr/a2/
#   rtl/pnr/run_drc.sh --n3 --a2       N = 3 on the post-A2 RTL, report under rtl/pnr/n3/a2/
#   rtl/pnr/run_drc.sh [--n3] [--a2] --check  cheap freshness check of the committed report
#   rtl/pnr/run_drc.sh [--n3] [--a2] --rerun  full re-run diffed against the committed report
# Without --a2 the selection is a pre-A2 route. rtl/pnr/antifuse_digital_top.drc.json
# (pre-A2 N = 32) is historical evidence (signoff/pre-a2-audit.json): --check
# and --rerun replay it, and it is never rewritten here.
set -euo pipefail
cd "$(dirname "$0")/../.."
KLT=${KLT_CMD:-uvx --from klayout-tools==0.8.0 klt}
case "${1:-}" in --n3) SEL=n3; shift ;; esac
case "${1:-}" in --a2) SEL=${SEL:+$SEL/}a2; shift ;; esac
D=rtl/pnr${SEL:+/$SEL}
GDS=$D/antifuse_digital_top.gds
REPORT=$D/antifuse_digital_top.drc.json
ARGS=(--deck gf180mcu --top antifuse_digital_top --pdk gf180mcuD)
case "${1:-}" in
  --check) exec $KLT drc "$GDS" "${ARGS[@]}" --check "$REPORT" ;;
  --rerun) exec $KLT drc "$GDS" "${ARGS[@]}" --check "$REPORT" --rerun ;;
  "") ;;
  *) echo "usage: $0 [--n3] [--a2] [--check|--rerun]" >&2; exit 2 ;;
esac
case "$D" in */a2) ;; *)
  echo "run_drc.sh: $D is pre-A2 evidence and is not regenerated; select a post-A2 route with --a2" >&2
  exit 2 ;;
esac
# Exit 3 = violations found; the report is still written so it can be read.
rc=0
$KLT drc "$GDS" "${ARGS[@]}" --format json > "$REPORT.tmp" || rc=$?
[ "$rc" -le 3 ] || { rm -f "$REPORT.tmp"; exit "$rc"; }
mv "$REPORT.tmp" "$REPORT"
exit "$rc"
