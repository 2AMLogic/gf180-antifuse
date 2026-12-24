#!/usr/bin/env bash
# Complete or build one post-A2 antifuse_digital_top and check its A2 port
# (issue #820): DRC, LVS and check_macro_ports.py through the runners of
# rtl/pnr, over the macro LEF and, at N = 3, a synthesis and a route that
# run first. Meant for the fleet's heavy batch image, through
# scripts/stage_fleet_regen.py and 2am's repo-script-submit.py: there
# openroad, yosys and klayout are baked, uv arrives with `--pip uv`, and the
# gf180mcuD deck travels in the job tarball under PDK_ROOT. It runs the same
# way on a host that has those tools and the PDK.
#   rtl/regen_digital.sh --a2         N = 32: LEF, DRC, LVS and the port check on the committed rtl/pnr/a2 route
#   rtl/regen_digital.sh --n3 --a2    N = 3: synthesize, route, LEF, DRC, LVS and the port check, under rtl/synth/n3/a2 and rtl/pnr/n3/a2
# The post-A2 builds are written beside the pre-A2 ones, never over them:
# rtl/synth, rtl/pnr, rtl/synth/n3 and rtl/pnr/n3 are hash-bound evidence
# (signoff/manifest.json, rtl/sta, the gate-level and characterization
# reports, layout/), so replacing their GDS, DEF and netlists turns every
# one of those consumers stale in the same commit. N = 32 is not routed
# here: its post-A2 route is rtl/pnr/a2 (rtl/pnr/run_pnr.sh --a2, issue
# #857), the geometry rtl/sta/a2 times, so this script adds the physical
# checks to that committed route.
# Exit 0 only when every step passed and the port check is clean; the flow
# scratch (.klt) is removed at the end so the collected output is the
# reports and artifacts.
set -euo pipefail
cd "$(dirname "$0")/.."
# The fleet job carries the deck beside rtl/ (scripts/stage_fleet_regen.py); a
# host run without it keeps its own PDK_ROOT.
[ ! -d pdk/gf180mcuD ] || export PDK_ROOT=$PWD/pdk
SCRATCH=(rtl/pnr/a2/.klt rtl/synth/n3/a2/.klt rtl/pnr/n3/a2/.klt)
trap 'rm -rf "${SCRATCH[@]}"' EXIT

if [ "$#" -eq 1 ] && [ "$1" = --a2 ]; then
  SELV=(--a2)
elif [ "$#" -eq 2 ] && [ "$1" = --n3 ] && [ "$2" = --a2 ]; then
  SELV=(--n3 --a2)
else
  echo "usage: $0 --a2 | --n3 --a2" >&2; exit 2
fi

if [ "${#SELV[@]}" -eq 1 ]; then
  # N = 32: the route stays as committed; only its abstract is written.
  python3 -I rtl/pnr/macro_lef.py rtl/pnr/a2
else
  rtl/synth/n3/a2/run_synth.sh
  rtl/pnr/run_pnr.sh "${SELV[@]}"
fi
rtl/pnr/run_drc.sh "${SELV[@]}"
rtl/pnr/run_lvs.sh "${SELV[@]}"
python3 -I rtl/pnr/check_macro_ports.py rtl/pnr "${SELV[@]}"
