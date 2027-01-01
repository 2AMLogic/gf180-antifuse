#!/usr/bin/env bash
# Supply-island and well-tie ERC of the routed antifuse_digital_top against
# layout/erc/supplies_digital.json, with a fault control. The build selectors
# are those of rtl/pnr/run_drc.sh, in that order. Each klt erc run is one local
# unit of a few seconds; no grid.
#   layout/erc/run_digital_erc.sh --a2            N = 32 post-A2 route, files under layout/erc/a2/
#   layout/erc/run_digital_erc.sh --n3 --a2       N = 3 post-A2 route, files under layout/erc/n3/a2/
#   layout/erc/run_digital_erc.sh [--n3] [--a2] --check   re-hash the committed files' inputs
#   layout/erc/run_digital_erc.sh [--n3] [--a2] --rerun   replay and compare with the committed files
# Without --a2 the selection is a pre-A2 route. layout/erc/digital_erc_report.json
# (pre-A2 N = 32) is historical evidence with no control record: --check and
# --rerun replay it, and it is never rewritten here.
set -euo pipefail
cd "$(dirname "$0")/../.."
read -r -a klt <<< "${KLT_CMD:-uvx --with klayout==0.30.14 --from klayout-tools==0.8.0 klt}"
read -r -a well_regions <<< "${WELL_REGIONS_CMD:-uv run --no-project --script layout/erc/well_regions.py}"
SEL=
case "${1:-}" in --n3) SEL=n3; shift ;; esac
case "${1:-}" in --a2) SEL=${SEL:+$SEL/}a2; shift ;; esac
case "$#:${1:-}" in
  0: | 1:--check | 1:--rerun) MODE=${1:-} ;;
  *) echo "usage: $0 [--n3] [--a2] [--check|--rerun]" >&2; exit 2 ;;
esac
GDS=rtl/pnr${SEL:+/$SEL}/antifuse_digital_top.gds
SPEC=layout/erc/supplies_digital.json
OUT=layout/erc${SEL:+/$SEL}
REPORT=$OUT/digital_erc_report.json
CONTROLS=$OUT/digital_erc_controls.json
ARGS=(--top antifuse_digital_top --deck gf180mcu --findings-only --compact --omit-antenna-tables --format json)
sha() { sha256sum "$1" | cut -d' ' -f1; }

# A control record counts as a detected fault only if every tie of the spec is
# reported missing in every region the GDS draws for it, with no other finding,
# while each rail stays one island. One unreported region is a tap that reaches
# the wrong rail beside a good one, which the clean run cannot see.
detected() {
  jq -e '.controls.swapped_tie_nets |
    .exit_code == 3 and .erc_status == "violations" and .other_findings == 0 and
    (.islands | length > 0 and all(.[]; . == 1)) and
    (.missing_ties | length > 0 and
      all(.[]; .regions > 0 and .count == .regions and .regions_without_finding == []))' "$1" > /dev/null
}

# The fault control: exchange the net each tie must reach (VDD <-> VSS) in a
# scratch copy of the spec and run it on the unchanged GDS. Findings are matched
# by bounding box to the regions well_regions.py reads from the GDS. The summary
# is written to $TMP/controls.json; a control that is not detected fails.
control() {
  local rc=0
  "${well_regions[@]}" "$GDS" "$SPEC" antifuse_digital_top > "$TMP/regions.json"
  jq '(.ties[] | .net) |= (if . == "VDD" then "VSS" else "VDD" end)' "$SPEC" > "$TMP/swapped.json"
  "${klt[@]}" erc "$GDS" "$TMP/swapped.json" "${ARGS[@]}" > "$TMP/control.json" || rc=$?
  jq --arg gds "$GDS" --arg gds_sha "$(sha "$GDS")" --arg spec "$SPEC" --arg spec_sha "$(sha "$SPEC")" \
     --argjson rc "$rc" --slurpfile swapped "$TMP/swapped.json" --slurpfile regions "$TMP/regions.json" '
    .erc_findings as $findings |
    {schema: "digital-erc-controls/1",
     route: {path: $gds, sha256: $gds_sha},
     spec: {path: $spec, sha256: $spec_sha},
     klt_version: .provenance.klt_version,
     klayout_version: .provenance.klayout_version,
     controls: {swapped_tie_nets: {
       fault: "each tie net exchanged (VDD <-> VSS) in a scratch copy of the spec; GDS unchanged",
       exit_code: $rc,
       erc_status: .erc_status,
       islands: (.nets | map({(.name): .matched_islands}) | add),
       missing_ties: ($swapped[0].ties | map(. as $tie | $regions[0][$tie.name] as $drawn |
         ($findings | map(select(.rule == "erc.missing_tie" and .layer == $tie.name and .net == $tie.net) | .bbox)) as $missing |
         {($tie.name): {
           unreached_net: $tie.net,
           regions: ($drawn | length),
           count: ($missing | length),
           regions_without_finding: ($drawn - $missing)}}) | add),
       other_findings: ($findings | map(select(.rule != "erc.missing_tie")) | length)}}}
    ' "$TMP/control.json" > "$TMP/controls.json"
  detected "$TMP/controls.json" \
    || { echo "run_digital_erc.sh: the swapped-tie control was not detected in every well and substrate region of $GDS" >&2; cat "$TMP/controls.json" >&2; return 1; }
}

# klt replays the GDS and spec a report names, so the report must name those of
# the selected route.
selected_report() {
  jq -e --arg gds "$GDS" --arg spec "$SPEC" \
    '.file == {path: $gds, scope: "repo"} and .spec == $spec' "$REPORT" > /dev/null \
    || { echo "run_digital_erc.sh: $REPORT is not a report of $GDS against $SPEC" >&2; exit 1; }
}

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
case "$MODE" in
  --check)
    selected_report
    "${klt[@]}" erc --check "$REPORT"
    if [[ $SEL == *a2 ]]; then
      jq -e --arg gds "$GDS" --arg gds_sha "$(sha "$GDS")" --arg spec "$SPEC" --arg spec_sha "$(sha "$SPEC")" \
        '.route == {path: $gds, sha256: $gds_sha} and .spec == {path: $spec, sha256: $spec_sha}' "$CONTROLS" > /dev/null \
        || { echo "run_digital_erc.sh: $CONTROLS does not describe the committed $GDS and $SPEC" >&2; exit 1; }
      detected "$CONTROLS" \
        || { echo "run_digital_erc.sh: $CONTROLS does not record a detected control" >&2; exit 1; }
    fi
    exit 0 ;;
  --rerun)
    selected_report
    "${klt[@]}" erc --check "$REPORT" --rerun
    [[ $SEL == *a2 ]] || exit 0
    control
    diff -u "$CONTROLS" "$TMP/controls.json" \
      || { echo "run_digital_erc.sh: the control replay differs from $CONTROLS" >&2; exit 1; }
    exit 0 ;;
esac
[[ $SEL == *a2 ]] || { echo "run_digital_erc.sh: $REPORT is pre-A2 evidence and is not regenerated; select a post-A2 route with --a2" >&2; exit 2; }
# klt erc exits 4 when connectivity is clean and the antenna half was not graded
# (--findings-only), and 3 on findings. Only a clean run is written.
rc=0
"${klt[@]}" erc "$GDS" "$SPEC" "${ARGS[@]}" > "$TMP/report.json" || rc=$?
if [ "$rc" -ne 4 ] || ! jq -e '.erc_status == "clean" and .erc_finding_count == 0' "$TMP/report.json" > /dev/null; then
  echo "run_digital_erc.sh: klt erc on $GDS is not clean (exit $rc)" >&2
  jq '.erc_findings' "$TMP/report.json" >&2 || true
  exit 1
fi
control
mkdir -p "$OUT"
mv "$TMP/report.json" "$REPORT"
mv "$TMP/controls.json" "$CONTROLS"
echo "run_digital_erc.sh: wrote $REPORT and $CONTROLS"
