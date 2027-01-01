#!/usr/bin/env bash
# The pre-A2 synthesis of antifuse_digital_top at N = 3 (the nine-bit demo): the
# same Yosys flow and library as rtl/synth/antifuse_digital_top.synth.json,
# with N passed as the top parameter. The netlist and report in this directory
# were mapped from the RTL before #639 and A2 and are historical evidence
# (signoff/pre-a2-audit.json): a plain run would map the current RTL over them,
# so it is refused. The post-A2 N = 3 synthesis is rtl/synth/n3/a2/run_synth.sh.
#   rtl/synth/n3/run_synth.sh --check  klt's provenance check of the committed report
#   rtl/synth/n3/run_synth.sh --rerun  full re-run diffed against the committed report
# Both compare against the current RTL, which has moved since (the three
# post-#639/A2 ports), so they report that drift; the pair itself is pinned by
# digest in signoff/pre-a2-audit.json, and the netlist is the input the
# rtl/pnr/n3 P&R report hashes.
set -euo pipefail
cd "$(dirname "$0")/../../.."
KLT=${KLT_CMD:-uvx --from klayout-tools==0.8.0 klt}
# Anything but the three modes gets this launcher's own usage; the modes
# themselves, the klt command of each included, are the shared step's.
case "${*}" in ""|--check|--rerun) ;; *) echo "usage: $0 [--check|--rerun]" >&2; exit 2 ;; esac
# No argument, or one empty argument, is the plain run.
if [ -z "$*" ]; then
  echo "run_synth.sh: rtl/synth/n3 is pre-A2 evidence and is not regenerated; the post-A2 N = 3 synthesis is rtl/synth/n3/a2/run_synth.sh" >&2
  exit 2
fi
KLT_CMD=$KLT exec rtl/synth/staged_synth.sh rtl/synth/n3 "$@" --parameters '{"N": 3}'
