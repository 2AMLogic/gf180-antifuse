#!/usr/bin/env bash
# Replay digital LVS on the routed GDS with the standard-cell LEF from gf180mcuD.
#   rtl/pnr/run_lvs.sh --a2               N = 32 on the post-A2 RTL: regenerate the report and its GDS pin under rtl/pnr/a2/
#   rtl/pnr/run_lvs.sh --n3 --a2          N = 3 on the post-A2 RTL, under rtl/pnr/n3/a2/
#   rtl/pnr/run_lvs.sh --n3 --a2_u70      the 70 % density trial (#1019), under rtl/pnr/n3/a2_u70/
#   rtl/pnr/run_lvs.sh [--n3] [--a2] --check         check pin coverage and input freshness
#   rtl/pnr/run_lvs.sh [--n3] [--a2] --fault-controls  rewire each well tap on a scratch GDS
# Without --a2 the selection is a pre-A2 route. The pre-A2 N = 32 report and
# its GDS pin are historical evidence (signoff/pre-a2-audit.json): --check and
# --fault-controls replay them, and they are never rewritten here.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PDK_ROOT=${PDK_ROOT:-$HOME/.ciel}
# klt v0.10.0 and the KLayout engine this release was tested against.
read -r -a klt <<< "${KLT_CMD:-uvx --with klayout==0.30.13 --from git+https://github.com/2AMLogic/klayout-tools@9152898a2cde84ba0ec2d95b1053ba3274053108 klt}"
case "${1:-}" in --n3) SEL=n3; shift ;; esac
case "${1:-}" in --a2|--a2_u70) SEL=${SEL:+$SEL/}${1#--}; shift ;; esac
D=rtl/pnr${SEL:+/$SEL}
REQ=$D/antifuse_digital_top.lvs.json
REPORT=$D/antifuse_digital_top.lvs.report.json
GDS=$D/antifuse_digital_top.gds
PIN=$GDS.lvs.sha256
gds_sha() { sha256sum "$GDS" | cut -d' ' -f1; }

# klt v0.10.0 echoes the LEF names but does not pin their contents.
lef_sources() {
  python3 - "$REQ" <<'PY'
import hashlib
import json
import os
import sys
from pathlib import Path

request = Path(sys.argv[1])
names = json.loads(request.read_text())["layout"].get("abstract_cell_lef")
if names is None:
    names = []
elif isinstance(names, str):
    names = [names]
elif not isinstance(names, list) or not all(isinstance(name, str) for name in names):
    sys.exit("run_lvs.sh: abstract_cell_lef must contain LEF paths")
sources = []
for name in names:
    # Resolve from the request directory as klt does. Record the portable spelling.
    path = request.parent / os.path.expanduser(os.path.expandvars(name))
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        sys.exit(f"run_lvs.sh: cannot hash LEF {name}: {exc}")
    sources.append({"path": name, "sha256": digest})
print(json.dumps(sources))
PY
}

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
  --fault-controls) exec uv run --script rtl/pnr/lvs_well_controls.py "$REQ" "${klt[@]}" ;;
  --check)
    [[ -f "$GDS" && -f "$PIN" ]] || { echo "run_lvs.sh: missing routed GDS or GDS pin" >&2; exit 4; }
    [ "$(gds_sha)" = "$(cut -d' ' -f1 "$PIN")" ] || {
      echo "run_lvs.sh: routed GDS differs from the LVS pin; re-run" >&2; exit 3; }
    check_power "$REPORT"
    sources=$(lef_sources)
    jq -e --argjson sources "$sources" '.provenance.abstract_cell_lef_sources == $sources' "$REPORT" >/dev/null || {
      echo "run_lvs.sh: abstract-cell LEFs differ from the report or lack digests; re-run" >&2; exit 3; }
    exec "${klt[@]}" lvs --check "$REPORT" ;;
  "") ;;
  *) echo "usage: $0 [--n3] [--a2|--a2_u70] [--check|--fault-controls]" >&2; exit 2 ;;
esac

case "$D" in */a2|*/a2_u70) ;; *)
  echo "run_lvs.sh: $D is pre-A2 evidence and is not regenerated; select a post-A2 route with --a2" >&2
  exit 2 ;;
esac

# Bind the published report to the GDS and LEFs used during extraction.
[ -f "$GDS" ] || { echo "run_lvs.sh: routed GDS $GDS is missing" >&2; exit 4; }
before=$(gds_sha)
sources=$(lef_sources)
tmp=$(mktemp "$REPORT.XXXXXX")
trap 'rm -f "$tmp" "$tmp.pinned"' EXIT
"${klt[@]}" lvs "$REQ" --format json > "$tmp"
check_power "$tmp"
[[ "$(gds_sha)" = "$before" && "$(jq -r '.environment.layout_sha256' "$tmp")" = "$before" ]] || {
  echo "run_lvs.sh: LVS input differs from the routed GDS; re-run" >&2; exit 3; }
after_sources=$(lef_sources)
[[ "$after_sources" = "$sources" ]] || {
  echo "run_lvs.sh: abstract-cell LEFs changed during LVS; re-run" >&2; exit 3; }
jq --argjson sources "$sources" '.provenance.abstract_cell_lef_sources = $sources' "$tmp" > "$tmp.pinned"
mv "$tmp.pinned" "$REPORT"
printf '%s  %s\n' "$before" "$(basename "$GDS")" > "$PIN"
