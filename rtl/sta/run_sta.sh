#!/usr/bin/env bash
# Post-route, SPEF-annotated, multi-corner STA of the routed antifuse_digital_top.
# Two local steps, no grid: `klt extract --parasitics` writes the SPEF from the
# routed GDS, then one `klt sta` request per `antifuse_digital_top.sta.json`
# and `antifuse_digital_top.sta.<N>ns.json` in the directory times that fixed
# geometry at every corner listed in the P&R report. The plain name is the
# 50 ns clock; an `<N>ns` request times the same geometry at an N ns clock
# (rtl/sta/a2 carries one, issue #857).
#   rtl/sta/run_sta.sh --a2         N = 32 on the post-A2 RTL: run both steps, refresh the report + inputs.sha256 under rtl/sta/a2
#   rtl/sta/run_sta.sh --n3 --a2    N = 3 on the post-A2 RTL: same, under rtl/sta/n3/a2
#   rtl/sta/run_sta.sh --n3 --a2_u70  the 70 % density trial (#1019): same, under rtl/sta/n3/a2_u70
#   rtl/sta/run_sta.sh [--n3] [--a2|--a2_u70] --check  verify input hashes and report shape; no OpenROAD
# Without --a2 the selection is pre-A2 timing (rtl/sta at N = 32, rtl/sta/n3 at
# N = 3, from the rtl/pnr and rtl/pnr/n3 routes). Those are historical evidence
# (signoff/pre-a2-audit.json): --check verifies them, and they are never
# rewritten here.
set -euo pipefail
cd "$(dirname "$0")/../.."
# N = 32 stays on klayout-tools 0.8.0. The N = 3 route is produced under the
# commit pin that carries constraints.setup_margin_ns (see rtl/pnr/run_pnr.sh),
# and its timing is read under the same build. KLT_CMD overrides both.
KLT=${KLT_CMD:-uvx --from klayout-tools==0.8.0 klt}
KLT_N3=${KLT_CMD:-uvx --from klayout-tools@git+https://github.com/2AMLogic/klayout-tools.git@e2e4ae09267bb916c90ea90efd49b91fcf6fc91f klt}
D=rtl/sta
P=rtl/pnr
if [ "${1:-}" = --n3 ]; then D=rtl/sta/n3; P=rtl/pnr/n3; KLT=$KLT_N3; shift; fi
if [ "${1:-}" = --a2 ]; then D=$D/a2; P=$P/a2; shift; fi
if [ "${1:-}" = --a2_u70 ]; then D=$D/a2_u70; P=$P/a2_u70; shift; fi
EXTRACT_REQ=$D/antifuse_digital_top.extract.json
SPEF=$D/antifuse_digital_top.spef
SUMS=$D/inputs.sha256
shopt -s nullglob
STA_REQS=("$D"/antifuse_digital_top.sta.json "$D"/antifuse_digital_top.sta.*ns.json)
shopt -u nullglob
INPUTS=($P/antifuse_digital_top.gds $P/antifuse_digital_top.def
        $P/antifuse_digital_top_routed.v $SPEF $EXTRACT_REQ "${STA_REQS[@]}")

check_report() {
    python3 -I - "$P/antifuse_digital_top.pnr.report.json" "$SPEF" "${STA_REQS[@]}" <<'PY'
import json, os, re, sys
pnr = json.load(open(sys.argv[1]))
spef = sys.argv[2]
want = [c["name"] for c in pnr["corners"]]
periods = []
slacks = {}
for req_path in sys.argv[3:]:
    stem = os.path.basename(req_path[:-len(".json")])
    rep = json.load(open(req_path[:-len(".json")] + ".report.json"))
    req = json.load(open(req_path))
    m = re.fullmatch(r"antifuse_digital_top\.sta(?:\.(\d+)ns)?", stem)
    assert m, f"unexpected STA request name {stem}"
    period = int(m.group(1)) if m.group(1) else 50
    periods.append(period)
    got = [c["corner"] for c in rep["corners"]]
    assert got == want, f"{stem}: corner list drifted: {got} != {want}"
    assert req["pdk"]["corners"] == want, f"{stem}: sta request does not name every P&R corner"
    assert req["constraints"] == {"clock_port": "clk", "clock_period_ns": period,
                                  "output_delay_ns": 0}, stem
    assert rep["geometry_source"] == "routed" and rep["status"] == "ok", stem
    assert rep["spef_path"]["path"] == spef, rep["spef_path"]
    for c in rep["corners"]:
        a = c["spef_annotation"]
        assert a["annotation_complete"] and a["design_nets_annotated"] == a["design_nets_total"], (stem, c["corner"])
    slacks[period] = {c["corner"]: c["worst_slack_ns"] for c in rep["corners"]}
    print(f"report ok: {stem}: {len(got)} corners, all SPEF-annotated")
assert 50 in periods, "no 50 ns STA request"
# The report does not record the analysed period, so bind it through the
# netlist/SPEF-invariant relation: with the same routed inputs, worst setup
# slack moves one-for-one with the clock period at every corner. A report
# copied from another period's run breaks the delta and fails here.
# This relies on worst_slack_ns being setup slack for these
# reports, whose hold slack is reported separately as worst_hold_slack_ns.
base = min(periods)
for period in periods:
    for corner, slack in slacks[period].items():
        delta = slack - slacks[base][corner]
        assert abs(delta - (period - base)) < 1e-3, (
            f"{period} ns report does not match its request: worst setup slack at "
            f"{corner} moved {delta:+.5f} ns vs the {base} ns report, expected {period - base:+d} ns")
PY
}

case "${1:-}" in
  --check)
    sha256sum --check --strict "$SUMS"
    check_report
    exit 0 ;;
  "") ;;
  *) echo "usage: $0 [--n3] [--a2|--a2_u70] [--check]" >&2; exit 2 ;;
esac
case "$D" in */a2|*/a2_u70) ;; *)
  echo "run_sta.sh: $D is pre-A2 evidence and is not regenerated; select a post-A2 route with --a2" >&2
  exit 2 ;;
esac

$KLT extract "$EXTRACT_REQ" --format json > /dev/null
for STA_REQ in "${STA_REQS[@]}"; do
    REPORT=${STA_REQ%.json}.report.json
    $KLT sta "$STA_REQ" --pdk gf180mcuD --format json > "$REPORT.tmp"
    python3 -I rtl/scrub_report_paths.py "$REPORT.tmp" "$REPORT"
    # PRESERVE_RAW=<path> copies the pre-scrub report aside before the rm, for
    # an evidence run that must show what klt actually emitted before
    # scrubbing. A request other than the plain-named one writes <path>'s stem
    # plus the request's own name.
    if [ -n "${PRESERVE_RAW:-}" ]; then
        if [ "$STA_REQ" = "$D/antifuse_digital_top.sta.json" ]; then
            cp "$REPORT.tmp" "$PRESERVE_RAW"
        else
            cp "$REPORT.tmp" "${PRESERVE_RAW%.json}_$(basename "${STA_REQ%.json}").json"
        fi
    fi
    # Anything the scrubber could not collapse is an absolute host path; the
    # lint stops the run here instead of letting it into the append-only
    # committed report (issue #316). Exit 3 on findings, 0 clean. On a failure
    # the .tmp survives the rm below for forensics.
    $KLT env-provenance lint-envelope "$REPORT"
    rm -f "$REPORT.tmp"
done
sha256sum "${INPUTS[@]}" > "$SUMS"
check_report
