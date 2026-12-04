#!/usr/bin/env bash
# Replay digital LVS on the routed GDS with the standard-cell LEF from gf180mcuD.
#   rtl/pnr/run_lvs.sh                 regenerate the report and its GDS pin
#   rtl/pnr/run_lvs.sh --check         check pin coverage and input freshness
#   rtl/pnr/run_lvs.sh --fault-controls  rewire each well tap on a scratch GDS
set -euo pipefail
cd "$(dirname "$0")/../.."
export PDK_ROOT=${PDK_ROOT:-$HOME/.ciel}
# klt v0.10.0 and the KLayout engine this release was tested against.
read -r -a klt <<< "${KLT_CMD:-uvx --with klayout==0.30.13 --from git+https://github.com/2AMLogic/klayout-tools@9152898a2cde84ba0ec2d95b1053ba3274053108 klt}"
D=rtl/pnr
REQ=$D/antifuse_digital_top.lvs.json
REPORT=$D/antifuse_digital_top.lvs.report.json
GDS=$D/antifuse_digital_top.gds
PIN=$GDS.lvs.sha256
gds_sha() { sha256sum "$GDS" | cut -d' ' -f1; }

# klt's exit status covers signal LVS. Power can mismatch, or match with
# unchecked pins, independently of that exit status.
check_power() {
  jq -e --slurpfile req "$REQ" '
    .status == "match" and (.power_connectivity |
      .status == "match" and .unchecked_expected_pins == [] and
      .expected_nets == $req[0].options.power_connectivity.expected_nets)
  ' "$1" >/dev/null || { echo "run_lvs.sh: incomplete or mismatched digital LVS" >&2; return 3; }
}

case "${1:-}" in
  --fault-controls) exec uv run --script "$D/lvs_well_controls.py" "$REQ" "${klt[@]}" ;;
  --check)
    [[ -f "$GDS" && -f "$PIN" ]] || { echo "run_lvs.sh: missing routed GDS or GDS pin" >&2; exit 4; }
    [ "$(gds_sha)" = "$(cut -d' ' -f1 "$PIN")" ] || {
      echo "run_lvs.sh: routed GDS differs from the LVS pin; re-run" >&2; exit 3; }
    check_power "$REPORT"
    exec "${klt[@]}" lvs --check "$REPORT" ;;
  "") ;;
  *) echo "usage: $0 [--check|--fault-controls]" >&2; exit 2 ;;
esac

# Bind the published report and sidecar to the same GDS throughout extraction.
[ -f "$GDS" ] || { echo "run_lvs.sh: routed GDS $GDS is missing" >&2; exit 4; }
before=$(gds_sha)
tmp=$(mktemp "$REPORT.XXXXXX")
trap 'rm -f "$tmp"' EXIT
"${klt[@]}" lvs "$REQ" --format json > "$tmp"
check_power "$tmp"
[[ "$(gds_sha)" = "$before" && "$(jq -r '.environment.layout_sha256' "$tmp")" = "$before" ]] || {
  echo "run_lvs.sh: LVS input differs from the routed GDS; re-run" >&2; exit 3; }
mv "$tmp" "$REPORT"
printf '%s  %s\n' "$before" "$(basename "$GDS")" > "$PIN"
