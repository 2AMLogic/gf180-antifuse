#!/usr/bin/env bash
# Regenerate one build of antifuse_digital_top end to end and check its A2
# port: synthesize, place and route (LEF included), DRC, LVS, then
# check_macro_ports.py (issue #820). Meant for the fleet's heavy batch image,
# through scripts/stage_fleet_regen.py and 2am's repo-script-submit.py: there
# openroad, yosys and klayout are baked, uv arrives with `--pip uv`, and the
# gf180mcuD deck travels in the job tarball under PDK_ROOT. It runs the same
# way on a host that has those tools and the PDK.
#   rtl/regen_digital.sh          N = 32, under rtl/synth and rtl/pnr
#   rtl/regen_digital.sh --n3     N = 3, under rtl/synth/n3 and rtl/pnr/n3
# Exit 0 only when every step passed and the port check is clean; the flow
# scratch (.klt) is removed at the end so the collected output is the
# reports and artifacts.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  "") N3= ;;
  --n3) N3=--n3 ;;
  *) echo "usage: $0 [--n3]" >&2; exit 2 ;;
esac
# The fleet job carries the deck beside rtl/ (scripts/stage_fleet_regen.py); a
# host run without it keeps its own PDK_ROOT.
[ ! -d pdk/gf180mcuD ] || export PDK_ROOT=$PWD/pdk
KLT_SYNTH=${KLT_CMD:-uvx --from klayout-tools==0.8.0 klt}
SCRATCH=(rtl/synth/.klt rtl/pnr/.klt rtl/synth/n3/.klt rtl/pnr/n3/.klt)
trap 'rm -rf "${SCRATCH[@]}"' EXIT

if [ -z "$N3" ]; then
  # N = 32: the synthesize request rtl/README.md documents, through the step
  # rtl/synth/n3/run_synth.sh uses for N = 3. The report is linted before it
  # and the netlist copy replace the previous pair, so a rejected run stops
  # here with the netlist run_pnr.sh reads unchanged.
  KLT_CMD=$KLT_SYNTH rtl/synth/staged_synth.sh rtl/synth
else
  rtl/synth/n3/run_synth.sh
fi
rtl/pnr/run_pnr.sh $N3
rtl/pnr/run_drc.sh $N3
rtl/pnr/run_lvs.sh $N3
python3 -I rtl/pnr/check_macro_ports.py rtl/pnr $N3
