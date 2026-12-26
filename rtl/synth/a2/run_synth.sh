#!/usr/bin/env bash
# Synthesize the post-A2 antifuse_digital_top at the default N = 32: the same
# Yosys flow, library and (empty) parameter set as
# rtl/synth/antifuse_digital_top.synth.json, run against the current RTL. The
# netlist and report stay in this directory, apart from the hash-bound pre-A2
# pair in rtl/synth/ that the placed macro embeds (issue #857).
#   rtl/synth/a2/run_synth.sh          run; refresh the report and the netlist copy
#   rtl/synth/a2/run_synth.sh --check  cheap provenance check of the committed report
#   rtl/synth/a2/run_synth.sh --rerun  full re-run diffed against the committed report
set -euo pipefail
cd "$(dirname "$0")/../../.."
KLT=${KLT_CMD:-uvx --from klayout-tools==0.8.0 klt}
D=rtl/synth/a2
REQ=$D/antifuse_digital_top.synth.json
REPORT=$D/antifuse_digital_top.synth.report.json
PDK_ARGS=(--pdk gf180mcuD)
case "${1:-}" in
  --check) exec $KLT synthesize "$REQ" "${PDK_ARGS[@]}" --check "$REPORT" ;;
  --rerun) exec $KLT synthesize "$REQ" "${PDK_ARGS[@]}" --check "$REPORT" --rerun ;;
  "") ;;
  *) echo "usage: $0 [--check|--rerun]" >&2; exit 2 ;;
esac
# The new report must be at the default parameters and pass the envelope lint,
# and the mapped top must carry the post-#639 / post-A2 interface (the pre-A2
# netlist in rtl/synth/ has none of these three ports), before the report and
# the netlist copy replace the committed pair; a rejected run changes neither.
KLT_CMD=$KLT exec rtl/synth/staged_synth.sh "$D" --parameters '{}' \
  --port bd_detect --port pump_en --port pump_ready
