#!/usr/bin/env bash
# Post-route, SPEF-annotated, multi-corner STA of the routed antifuse_digital_top.
# Two local steps, no grid: `klt extract --parasitics` writes the SPEF from the
# routed GDS, then ONE `klt sta` request times that fixed geometry at every
# corner listed in the P&R report.
#   rtl/sta/run_sta.sh              N = 32: run both steps, refresh the report + inputs.sha256
#   rtl/sta/run_sta.sh --n3         N = 3:  same, under rtl/sta/n3 from the rtl/pnr/n3 route
#   rtl/sta/run_sta.sh [--n3] --check  verify input hashes and report shape; no OpenROAD
set -euo pipefail
cd "$(dirname "$0")/../.."
# N = 32 stays on klayout-tools 0.8.0. The N = 3 route is produced under the
# commit pin that carries constraints.setup_margin_ns (see rtl/pnr/run_pnr.sh),
# and its timing is read under the same build. KLT_CMD overrides both.
KLT=${KLT_CMD:-uvx --from klayout-tools==0.8.0 klt}
KLT_N3=${KLT_CMD:-uvx --from klayout-tools@git+https://github.com/2AMLogic/klayout-tools.git@e2e4ae09267bb916c90ea90efd49b91fcf6fc91f klt}
D=rtl/sta
P=rtl/pnr
case "${1:-}" in
  --n3) D=rtl/sta/n3; P=rtl/pnr/n3; KLT=$KLT_N3; shift ;;
esac
EXTRACT_REQ=$D/antifuse_digital_top.extract.json
STA_REQ=$D/antifuse_digital_top.sta.json
REPORT=$D/antifuse_digital_top.sta.report.json
SPEF=$D/antifuse_digital_top.spef
SUMS=$D/inputs.sha256
INPUTS=($P/antifuse_digital_top.gds $P/antifuse_digital_top.def
        $P/antifuse_digital_top_routed.v $SPEF $EXTRACT_REQ $STA_REQ)

check_report() {
    python3 -I - "$P/antifuse_digital_top.pnr.report.json" "$REPORT" "$STA_REQ" "$SPEF" <<'PY'
import json, sys
pnr = json.load(open(sys.argv[1]))
rep = json.load(open(sys.argv[2]))
req = json.load(open(sys.argv[3]))
spef = sys.argv[4]
want = [c["name"] for c in pnr["corners"]]
got = [c["corner"] for c in rep["corners"]]
assert got == want, f"corner list drifted: {got} != {want}"
assert req["pdk"]["corners"] == want, "sta request does not name every P&R corner"
assert req["constraints"] == {"clock_port": "clk", "clock_period_ns": 50, "output_delay_ns": 0}
assert rep["geometry_source"] == "routed" and rep["status"] == "ok"
assert rep["spef_path"]["path"] == spef, rep["spef_path"]
for c in rep["corners"]:
    a = c["spef_annotation"]
    assert a["annotation_complete"] and a["design_nets_annotated"] == a["design_nets_total"], c["corner"]
print(f"report ok: {len(got)} corners, all SPEF-annotated")
PY
}

case "${1:-}" in
  --check)
    sha256sum --check --strict "$SUMS"
    check_report
    exit 0 ;;
  "") ;;
  *) echo "usage: $0 [--n3] [--check]" >&2; exit 2 ;;
esac

$KLT extract "$EXTRACT_REQ" --format json > /dev/null
$KLT sta "$STA_REQ" --pdk gf180mcuD --format json > "$REPORT.tmp"
python3 -I rtl/scrub_report_paths.py "$REPORT.tmp" "$REPORT"
# PRESERVE_RAW=<path> copies the pre-scrub report aside before the rm, for an
# evidence run that must show what klt actually emitted before scrubbing.
[ -z "${PRESERVE_RAW:-}" ] || cp "$REPORT.tmp" "$PRESERVE_RAW"
# Anything the scrubber could not collapse is an absolute host path; the lint
# stops the run here instead of letting it into the append-only committed
# report (issue #316). Exit 3 on findings, 0 clean. On a failure the .tmp
# survives the rm below for forensics.
$KLT env-provenance lint-envelope "$REPORT"
rm -f "$REPORT.tmp"
sha256sum "${INPUTS[@]}" > "$SUMS"
check_report
