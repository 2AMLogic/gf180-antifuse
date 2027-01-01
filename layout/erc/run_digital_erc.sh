#!/usr/bin/env bash
# Supply-island and well-tie ERC of the routed antifuse_digital_top against
# layout/erc/supplies_digital.json, with a fault control. The build selectors
# are those of rtl/pnr/run_drc.sh, in that order. Each klt erc run is one local
# unit of a few seconds; no grid.
#   layout/erc/run_digital_erc.sh --a2            N = 32 post-A2 route, files under layout/erc/a2/
#   layout/erc/run_digital_erc.sh --n3 --a2       N = 3 post-A2 route, files under layout/erc/n3/a2/
#   layout/erc/run_digital_erc.sh [--n3] [--a2] --check   compare the committed files with their inputs, no ERC
#   layout/erc/run_digital_erc.sh [--n3] [--a2] --rerun   the same, and replay both runs
# Without --a2 the selection is a pre-A2 route. layout/erc/digital_erc_report.json
# (pre-A2 N = 32) is historical evidence with no control record: --check and
# --rerun replay it, and it is never rewritten here.
set -euo pipefail
cd "$(dirname "$0")/../.."
ROOT=$PWD
read -r -a klt <<< "${KLT_CMD:-uvx --with klayout==0.30.14 --from klayout-tools==0.8.0 klt}"
well_regions=(uv run --no-project --script "$ROOT/layout/erc/well_regions.py")
[ -z "${WELL_REGIONS_CMD:-}" ] || read -r -a well_regions <<< "$WELL_REGIONS_CMD"
# The gf180mcu deck of klayout-tools 0.8.0.
DECK_HASH=sha256:0eb6df1bafc5106ec50bd58479dbd7cda36bb685f1ef18cd3a2244a6e7e48666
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
if [[ -z $MODE && $SEL != *a2 ]]; then
  echo "run_digital_erc.sh: $REPORT is pre-A2 evidence and is not regenerated; select a post-A2 route with --a2" >&2
  exit 2
fi
fail() { echo "run_digital_erc.sh: $1" >&2; exit 1; }
sha() { sha256sum "$1" | cut -d' ' -f1; }
# same EXPECTED ACTUAL MESSAGE: fail with the differences unless the files are equal.
same() { diff -u --label expected --label found "$1" "$2" >&2 || fail "$3"; }

# Everything below reads a private copy of the inputs, laid out as in the
# repository, so that both runs, the region reader and the digests see the same
# bytes. klt reports paths relative to the directory that holds .git.
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
INPUTS=("$GDS" "$SPEC")
[ -z "$MODE" ] || INPUTS+=("$REPORT")
[[ -z $MODE || $SEL != *a2 ]] || INPUTS+=("$CONTROLS")
mkdir -p "$TMP/repo/.git" "$TMP/repo/$OUT" "$TMP/repo/$(dirname "$GDS")"
for input in "${INPUTS[@]}"; do cp "$input" "$TMP/repo/$input"; done
cd "$TMP/repo"
GDS_SHA=$(sha "$GDS")
SPEC_SHA=$(sha "$SPEC")

if [ -z "$MODE" ]; then
  # klt erc exits 4 when connectivity is clean and the antenna half was not
  # graded (--findings-only), and 3 on findings.
  rc=0
  "${klt[@]}" erc "$GDS" "$SPEC" "${ARGS[@]}" > "$REPORT" || rc=$?
  if [ "$rc" -ne 4 ]; then
    jq '.erc_findings' "$REPORT" >&2 || true
    fail "klt erc on $GDS is not clean (exit $rc)"
  fi
fi

# The report must be a clean run of the selected GDS and this spec with the
# pinned deck, and must have checked every net and tie of the spec. klt replays
# whatever inputs and deck a report names, so this comes before its own check.
jq -n -S --arg gds "$GDS" --arg gds_sha "$GDS_SHA" --arg spec "$SPEC" --arg spec_sha "$SPEC_SHA" \
   --arg deck_hash "$DECK_HASH" --slurpfile declared "$SPEC" '
  $declared[0] as $declared |
  {file: {path: $gds, scope: "repo"}, spec: $spec, pdk: null,
   findings_only: true, antenna_tables_omitted: true,
   erc_status: "clean", erc_finding_count: 0, erc_findings: [],
   nets: ($declared.nets | map({name, matched_islands: .islands, expected_islands: .islands})),
   checked: (["erc.floating_gate:[]"]
     + ($declared.nets | map("erc.net_connectivity:" + ([.name] | tojson)))
     + ($declared.ties | map("erc.missing_tie:" + ([.name] | tojson))) | sort),
   gaps: {skipped: [], inapplicable: [], unknown: [], layers_in_stream_without_declaration: []},
   input_hash: "sha256:\($gds_sha)", spec_hash: "sha256:\($spec_sha)",
   deck: {name: "gf180mcu", content_hash: $deck_hash}}' > "$TMP/expected_report.json"
jq -S '
  {file, spec, pdk, findings_only, antenna_tables_omitted, erc_status, erc_finding_count, erc_findings,
   nets: [.nets[]? | {name, matched_islands, expected_islands}],
   checked: ([.erc_coverage.checked[]?] | sort),
   gaps: (.erc_coverage | {skipped, inapplicable, unknown, layers_in_stream_without_declaration}),
   input_hash: .provenance.input.content_hash, spec_hash: .provenance.spec.content_hash,
   deck: {name: .provenance.deck.name, content_hash: .provenance.deck.content_hash}}' \
  "$REPORT" > "$TMP/found_report.json"
same "$TMP/expected_report.json" "$TMP/found_report.json" \
  "$REPORT is not a clean report of $GDS against $SPEC with the pinned deck"
case "$MODE" in
  --check) "${klt[@]}" erc --check "$REPORT" ;;
  --rerun) "${klt[@]}" erc --check "$REPORT" --rerun ;;
esac

# The fault control: exchange the net each tie must reach (VDD <-> VSS) in a
# scratch copy of the spec and run it on the unchanged GDS. It is detected only
# if every tie is reported missing in every region well_regions.py reads from
# the GDS, matched by bounding box, with no other finding, while each rail stays
# one island. One unreported region is a tap that reaches the wrong rail beside
# a good one, which the clean run cannot see. That fixes the whole record, so it
# is derived first and both the committed and the measured record must equal it.
if [[ $SEL == *a2 ]]; then
  jq '(.ties[] | .net) |= (if . == "VDD" then "VSS" else "VDD" end)' "$SPEC" > "$TMP/swapped.json"
  "${well_regions[@]}" "$GDS" "$SPEC" antifuse_digital_top > "$TMP/regions.json"
  jq -n --arg gds "$GDS" --arg gds_sha "$GDS_SHA" --arg spec "$SPEC" --arg spec_sha "$SPEC_SHA" \
     --slurpfile swapped "$TMP/swapped.json" --slurpfile regions "$TMP/regions.json" --slurpfile report "$REPORT" '
    {schema: "digital-erc-controls/1",
     route: {path: $gds, sha256: $gds_sha},
     spec: {path: $spec, sha256: $spec_sha},
     klt_version: $report[0].provenance.klt_version,
     klayout_version: $report[0].provenance.klayout_version,
     controls: {swapped_tie_nets: {
       fault: "each tie net exchanged (VDD <-> VSS) in a scratch copy of the spec; GDS unchanged",
       exit_code: 3,
       erc_status: "violations",
       islands: ($swapped[0].nets | map({(.name): .islands}) | add),
       missing_ties: ($swapped[0].ties | map(($regions[0][.name] | length) as $drawn |
         if $drawn == 0 then error("the GDS draws no region for tie \(.name)") else
         {(.name): {unreached_net: .net, regions: $drawn, count: $drawn, regions_without_finding: []}} end) | add),
       other_findings: 0}}}' > "$TMP/expected_controls.json" \
    || fail "no control can be derived for $GDS"
  if [ -n "$MODE" ]; then
    same "$TMP/expected_controls.json" "$CONTROLS" \
      "$CONTROLS is not the record of a control detected in every well and substrate region of $GDS"
  fi
  if [ "$MODE" != --check ]; then
    rc=0
    "${klt[@]}" erc "$GDS" "$TMP/swapped.json" "${ARGS[@]}" > "$TMP/control.json" || rc=$?
    jq --argjson rc "$rc" --arg swapped_hash "sha256:$(sha "$TMP/swapped.json")" --arg deck_hash "$DECK_HASH" \
       --slurpfile expected "$TMP/expected_controls.json" \
       --slurpfile swapped "$TMP/swapped.json" --slurpfile regions "$TMP/regions.json" '
      if [.provenance.spec.content_hash, .provenance.deck.content_hash] != [$swapped_hash, $deck_hash]
      then error("the control did not read the exchanged spec with the pinned deck") else . end |
      .erc_findings as $findings |
      ($swapped[0].ties | map(. as $tie | $regions[0][$tie.name] as $drawn |
        ($findings | map(select(.rule == "erc.missing_tie" and .layer == $tie.name and .net == $tie.net) | .bbox)) as $missing |
        {($tie.name): {
          unreached_net: $tie.net,
          regions: ($drawn | length),
          count: ($missing | length),
          regions_without_finding: ($drawn - $missing)}}) | add) as $ties |
      {route: {path: .file.path, sha256: (.provenance.input.content_hash | ltrimstr("sha256:"))},
       klt_version: .provenance.klt_version,
       klayout_version: .provenance.klayout_version} as $run |
      {exit_code: $rc,
       erc_status: .erc_status,
       islands: (.nets | map({(.name): .matched_islands}) | add),
       missing_ties: $ties,
       other_findings: (($findings | length) - ([$ties[].count] | add))} as $control |
      $expected[0] + $run | .controls.swapped_tie_nets += $control
      ' "$TMP/control.json" > "$TMP/measured_controls.json" \
      || fail "the control run on $GDS gave no usable report (exit $rc)"
    same "$TMP/expected_controls.json" "$TMP/measured_controls.json" \
      "the swapped-tie control was not detected in every well and substrate region of $GDS"
  fi
fi

for input in "${INPUTS[@]}"; do
  cmp -s "$input" "$ROOT/$input" || fail "$input changed during the run"
done
[ -z "$MODE" ] || exit 0
mkdir -p "$ROOT/$OUT"
mv "$REPORT" "$ROOT/$REPORT"
mv "$TMP/measured_controls.json" "$ROOT/$CONTROLS"
echo "run_digital_erc.sh: wrote $REPORT and $CONTROLS"
