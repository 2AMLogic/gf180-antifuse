#!/usr/bin/env bash
# Re-run the digital gate-level LVS (abstract-cell extraction, then klt lvs
# against the routed gate-level Verilog with power_connectivity). Single local
# units; no grid. Needs a klt with the upstream abstract-cell fixes: pass
# KLT_CMD="uvx --from git+https://github.com/2AMLogic/klayout-tools@<sha> klt".
#   rtl/pnr/run_lvs.sh          extract + compare, rewrite the committed report
#   rtl/pnr/run_lvs.sh --check  cheap freshness check of the committed report
#                               and of the routed GDS it was extracted from
#
# The report pins the extracted SPICE and the routed Verilog by hash, not the
# GDS (the layout input is a pre-extracted netlist). The GDS pin is therefore
# recorded here, in $GDS.lvs.sha256 beside the GDS: the digest of the GDS as it
# was before extraction, written only if it is unchanged at publish time, and
# checked by --check (and by signoff/verify.sh and scripts/check_signoff_pins.py): a missing, unreadable or re-routed GDS fails the check.
set -euo pipefail
cd "$(dirname "$0")/../.."
KLT=${KLT_CMD:?set KLT_CMD to the klt launcher (see header)}
D=rtl/pnr
REQ=$D/antifuse_digital_top.lvs.json
REPORT=$D/antifuse_digital_top.lvs.report.json
GDS=$D/antifuse_digital_top.gds
PIN=$GDS.lvs.sha256
if [ "${1:-}" = --check ]; then
  [ -f "$GDS" ] || { echo "run_lvs.sh: routed GDS $GDS is missing; LVS evidence cannot be shown fresh" >&2; exit 4; }
  [ -f "$PIN" ] || { echo "run_lvs.sh: $PIN is missing; re-run rtl/pnr/run_lvs.sh" >&2; exit 4; }
  [ "$(sha256sum "$GDS" | cut -d' ' -f1)" = "$(cut -d' ' -f1 "$PIN")" ] || {
    echo "run_lvs.sh: $GDS no longer matches the GDS the LVS report was extracted from (drifted); re-run rtl/pnr/run_lvs.sh" >&2; exit 3; }
  exec $KLT lvs --check "$REPORT"
fi
# Pin the GDS this run extracts from: hash it before extraction, and refuse to
# publish if its bytes changed by the time the result is ready. The pin records
# this input digest, never a re-hash of whatever is on disk afterwards.
gds_sha() { sha256sum "$GDS" | cut -d' ' -f1; }
[ -f "$GDS" ] || { echo "run_lvs.sh: routed GDS $GDS is missing" >&2; exit 4; }
H0=$(gds_sha)
$KLT extract $GDS --deck gf180mcu --pdk gf180mcuD \
  --abstract-cells 'gf180mcu_fd_sc_mcu7t5v0__*' --def-net-names \
  --top antifuse_digital_top -o $D/antifuse_digital_top.gate.spice --format json >/dev/null
$KLT lvs "$REQ" --format json > "$REPORT.tmp"
[ "$(gds_sha)" = "$H0" ] || {
  rm -f "$REPORT.tmp"
  echo "run_lvs.sh: $GDS changed while LVS was running; nothing published, re-run" >&2; exit 3; }
mv "$REPORT.tmp" "$REPORT"
printf '%s  %s\n' "$H0" "$(basename "$GDS")" > "$PIN"
