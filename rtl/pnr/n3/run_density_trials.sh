#!/usr/bin/env bash
# Denser floorplans of the post-A2 N = 3 digital macro (issue #1019). Four local
# OpenROAD runs, one after another; no grid. Each rtl/pnr/n3/a2_u<pct>/ holds
# the request and report of one utilization target (35 is the committed
# baseline request, re-run on the same OpenROAD build as the trials). The
# densest, a2_u70, also keeps its routed streams, DRC and LVS.
# The baseline under rtl/pnr/n3/a2 is not touched.
# A record of commands run by hand: syntax-checked, not executed end to end.
# Running it overwrites the committed reports and streams. Each report is
# written to a temporary file and replaces the committed one only after its
# checks pass. LVS goes through rtl/pnr/run_lvs.sh, which also requires a
# power-connectivity match before it publishes the report and the GDS pin.
#   rtl/pnr/n3/run_density_trials.sh        from anywhere in the repo
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PDK_ROOT=${PDK_ROOT:-$HOME/.ciel}
# The pins of run_pnr.sh --n3 and run_drc.sh (run_lvs.sh carries its own).
PNR="uvx --from klayout-tools@git+https://github.com/2AMLogic/klayout-tools.git@e2e4ae09267bb916c90ea90efd49b91fcf6fc91f klt"
DRC="uvx --from klayout-tools==0.8.0 klt"
T=antifuse_digital_top
tmp=
trap '[ -z "$tmp" ] || rm -f "$tmp"' EXIT
for u in 35 50 60 70; do
  d=rtl/pnr/n3/a2_u$u
  tmp=$(mktemp "$d/$T.pnr.report.json.XXXXXX")
  $PNR place-and-route "$d/$T.pnr.json" --pdk gf180mcuD --format json > "$tmp"
  jq -e '.status == "ok" and .stage_reached == "route"' "$tmp" >/dev/null
  python3 -I rtl/scrub_report_paths.py "$tmp"
  $PNR env-provenance lint-envelope "$tmp"
  mv "$tmp" "$d/$T.pnr.report.json"
done
d=rtl/pnr/n3/a2_u70
s=$d/.klt/place-and-route
cp "$s/$T.gds" "$d/$T.gds"
cp "$s/$T.def" "$d/$T.def"
cp "$s/$T.v" "$d/${T}_routed.v"
tmp=$(mktemp "$d/$T.drc.json.XXXXXX")
$DRC drc "$d/$T.gds" --deck gf180mcu --top $T --pdk gf180mcuD --format json > "$tmp"
jq -e '.status == "clean"' "$tmp" >/dev/null
mv "$tmp" "$d/$T.drc.json"
rtl/pnr/run_lvs.sh --n3 --a2_u70
