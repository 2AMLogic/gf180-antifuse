#!/usr/bin/env bash
# Denser floorplans of the post-A2 N = 3 digital macro (issue #1019). Four local
# OpenROAD runs, one after another; no grid. Each rtl/pnr/n3/a2_u<pct>/ holds
# the request and report of one utilization target (35 is the committed
# baseline request, re-run on the same OpenROAD build as the trials). The
# densest, a2_u70, also keeps its routed streams, DRC and LVS.
# The baseline under rtl/pnr/n3/a2 is not touched.
# A record of commands run by hand: syntax-checked, not executed end to end.
# Running it overwrites the committed reports and streams.
#   rtl/pnr/n3/run_density_trials.sh        from anywhere in the repo
set -euo pipefail
cd "$(dirname "$0")/../../.."
export PDK_ROOT=${PDK_ROOT:-$HOME/.ciel}
# The pins of run_pnr.sh --n3, run_drc.sh and run_lvs.sh.
PNR="uvx --from klayout-tools@git+https://github.com/2AMLogic/klayout-tools.git@e2e4ae09267bb916c90ea90efd49b91fcf6fc91f klt"
DRC="uvx --from klayout-tools==0.8.0 klt"
LVS="uvx --with klayout==0.30.13 --from git+https://github.com/2AMLogic/klayout-tools@9152898a2cde84ba0ec2d95b1053ba3274053108 klt"
T=antifuse_digital_top
for u in 35 50 60 70; do
  d=rtl/pnr/n3/a2_u$u
  $PNR place-and-route "$d/$T.pnr.json" --pdk gf180mcuD --format json > "$d/$T.pnr.report.json"
  python3 -I rtl/scrub_report_paths.py "$d/$T.pnr.report.json"
  $PNR env-provenance lint-envelope "$d/$T.pnr.report.json"
done
d=rtl/pnr/n3/a2_u70
s=$d/.klt/place-and-route
cp "$s/$T.gds" "$d/$T.gds"
cp "$s/$T.def" "$d/$T.def"
cp "$s/$T.v" "$d/${T}_routed.v"
$DRC drc "$d/$T.gds" --deck gf180mcu --top $T --pdk gf180mcuD --format json > "$d/$T.drc.json"
$LVS lvs "$d/$T.lvs.json" --format json > "$d/$T.lvs.report.json"
(cd "$d" && sha256sum $T.gds > $T.gds.lvs.sha256)
