#!/usr/bin/env bash
# Synthesize antifuse_digital_top at N = 3 (the nine-bit demo): the same Yosys
# flow and library as rtl/synth/antifuse_digital_top.synth.json, with N passed
# as the top parameter. The N = 3 netlist and report stay in this directory,
# apart from the hash-bound N = 32 pair in rtl/synth/.
#   rtl/synth/n3/run_synth.sh          run; refresh the report and the netlist copy
#   rtl/synth/n3/run_synth.sh --check  cheap provenance check of the committed report
#   rtl/synth/n3/run_synth.sh --rerun  full re-run diffed against the committed report
set -euo pipefail
cd "$(dirname "$0")/../../.."
KLT=${KLT_CMD:-uvx --from klayout-tools==0.8.0 klt}
D=rtl/synth/n3
REQ=$D/antifuse_digital_top.synth.json
REPORT=$D/antifuse_digital_top.synth.report.json
PDK_ARGS=(--pdk gf180mcuD)
case "${1:-}" in
  --check) exec $KLT synthesize "$REQ" "${PDK_ARGS[@]}" --check "$REPORT" ;;
  --rerun) exec $KLT synthesize "$REQ" "${PDK_ARGS[@]}" --check "$REPORT" --rerun ;;
  "") ;;
  *) echo "usage: $0 [--check|--rerun]" >&2; exit 2 ;;
esac
# The new report must be at N = 3 and pass the envelope lint before it and the
# netlist copy replace the committed pair; a rejected run changes neither.
KLT_CMD=$KLT exec rtl/synth/staged_synth.sh "$D" --parameters '{"N": 3}'
