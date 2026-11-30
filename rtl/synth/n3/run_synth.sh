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
$KLT synthesize "$REQ" "${PDK_ARGS[@]}" --format json > "$REPORT.tmp"
mv "$REPORT.tmp" "$REPORT"
python3 -I - "$REPORT" <<'PY'
import json, shutil, sys
r = json.load(open(sys.argv[1]))
assert r["parameters"] == {"N": 3}, r["parameters"]
shutil.copyfile(r["netlist_path"]["path"], "rtl/synth/n3/antifuse_digital_top_synth.v")
PY
$KLT env-provenance lint-envelope "$REPORT"
