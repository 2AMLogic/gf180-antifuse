#!/usr/bin/env bash
# Synthesize the post-A2 antifuse_digital_top at N = 3 (the nine-bit demo):
# the request of rtl/synth/n3/, N passed as the top parameter, run against the
# current RTL. The netlist and report stay in this directory, apart from the
# pre-A2 pair in rtl/synth/n3/ that the placed demo macro embeds (issues
# #857, #820).
#   rtl/synth/n3/a2/run_synth.sh          run; refresh the report and the netlist copy
#   rtl/synth/n3/a2/run_synth.sh --check  cheap provenance check of the committed report
#   rtl/synth/n3/a2/run_synth.sh --rerun  full re-run diffed against the committed report
set -euo pipefail
cd "$(dirname "$0")/../../../.."
KLT=${KLT_CMD:-uvx --from klayout-tools==0.8.0 klt}
D=rtl/synth/n3/a2
REQ=$D/antifuse_digital_top.synth.json
REPORT=$D/antifuse_digital_top.synth.report.json
PDK_ARGS=(--pdk gf180mcuD)
case "${1:-}" in
  --check) exec $KLT synthesize "$REQ" "${PDK_ARGS[@]}" --check "$REPORT" ;;
  --rerun) exec $KLT synthesize "$REQ" "${PDK_ARGS[@]}" --check "$REPORT" --rerun ;;
  "") ;;
  *) echo "usage: $0 [--check|--rerun]" >&2; exit 2 ;;
esac
# The new report must be at N = 3, pass the envelope lint, and its mapped top
# must carry the post-#639 / post-A2 interface, before the report and the
# netlist copy replace the committed pair; a rejected run changes neither.
KLT_CMD=$KLT exec rtl/synth/staged_synth.sh "$D" --parameters '{"N": 3}' \
  --port bd_detect --port pump_en --port pump_ready
