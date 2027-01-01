#!/usr/bin/env bash
# One klt synthesize run of antifuse_digital_top whose report and mapped
# netlist replace a build's committed pair together or not at all (issue #913).
# The step every build shares: rtl/synth/n3/run_synth.sh,
# rtl/synth/a2/run_synth.sh and rtl/synth/n3/a2/run_synth.sh, each of which
# passes its build directory, its checks and its selected mode (issue #972).
#   KLT_CMD=<klt command> rtl/synth/staged_synth.sh <dir> [--check|--rerun]
#       [--parameters <json>] [--port <name>]...
# <dir> (from the repo root) holds antifuse_digital_top.synth.json and the
# pair. The new report and a copy of the netlist it names are staged in a
# scratch directory inside <dir> and checked there:
#   --parameters <json>  the report's `parameters` equal this object
#   --port <name>        the mapped top module declares this port (repeatable)
#   always               klt env-provenance lint-envelope passes on the report
# Only then are both moved over the previous pair. A run that any check
# rejects, or whose synthesis fails, exits non-zero with that step's status and
# leaves both previous files byte for byte, so the place-and-route request
# that reads the netlist by path never meets half of a rejected run.
#   --check              klt's cheap provenance check of the committed report
#   --rerun              a full re-run klt diffs against the committed report
# A verification is klt's alone, on the committed pair, and exits with klt's
# status before anything is staged.
# A run on a pre-A2 build, rtl/synth or rtl/synth/n3, exits 2 before klt starts:
# those pairs are historical evidence (issue #820, signoff/pre-a2-audit.json)
# and a run would map the current RTL over them. They can still be verified.
# The caller passes its own klt pin in KLT_CMD; this step carries none.
set -euo pipefail
cd "$(dirname "$0")/../.."
usage() {
  echo "usage: KLT_CMD=<klt command> $0 <dir> [--check|--rerun]" \
       "[--parameters <json>] [--port <name>]..." >&2
  exit 2
}
[ -n "${KLT_CMD:-}" ] || { echo "$0: KLT_CMD is not set" >&2; usage; }
KLT=$KLT_CMD
[ $# -ge 1 ] || usage
D=$1; shift
MODE=
case "${1:-}" in --check|--rerun) MODE=$1; shift ;; esac
PARAMETERS=
PORTS=
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || usage
  # An empty or blank value would drop the check its option asks for (issue #916).
  case "$2" in *[![:space:]]*) ;; *) usage ;; esac
  case "$1" in
    --parameters) PARAMETERS=$2 ;;
    --port) PORTS="$PORTS $2" ;;
    *) usage ;;
  esac
  shift 2
done
TOP=antifuse_digital_top
REQ=$D/$TOP.synth.json
COMMITTED=$D/$TOP.synth.report.json
case "$MODE" in
  --check) exec $KLT synthesize "$REQ" --pdk gf180mcuD --check "$COMMITTED" ;;
  --rerun) exec $KLT synthesize "$REQ" --pdk gf180mcuD --check "$COMMITTED" --rerun ;;
esac
# -ef compares the directories themselves, so no spelling of <dir> and no
# symlink to a frozen build gets past this.
for FROZEN in rtl/synth rtl/synth/n3; do
  if [ "$D" -ef "$FROZEN" ]; then
    echo "$0: $FROZEN is pre-A2 evidence and is not regenerated (signoff/pre-a2-audit.json); the post-A2 synthesis is $FROZEN/a2/run_synth.sh" >&2
    exit 2
  fi
done
STAGE=$(mktemp -d "$D/.stage.XXXXXX")
trap 'rm -rf "$STAGE"' EXIT
REPORT=$STAGE/$TOP.synth.report.json
NETLIST=$STAGE/${TOP}_synth.v
$KLT synthesize "$REQ" --pdk gf180mcuD --format json > "$REPORT"
# shellcheck disable=SC2086  # one argument per required port
python3 -I - "$REPORT" "$NETLIST" "$PARAMETERS" $PORTS <<'PY'
import json, re, shutil, sys
report, netlist, parameters, required = sys.argv[1], sys.argv[2], sys.argv[3], set(sys.argv[4:])
r = json.load(open(report))
if parameters:
    assert r["parameters"] == json.loads(parameters), r["parameters"]
shutil.copyfile(r["netlist_path"]["path"], netlist)
if required:
    top = re.search(r"^module antifuse_digital_top\s*\(([^)]*)\)", open(netlist).read(), re.M)
    assert top, "top module declaration not found in the mapped netlist"
    ports = {p.strip() for p in top.group(1).split(",")}
    missing = required - ports
    assert not missing, f"mapped netlist lacks ports {sorted(missing)}"
PY
$KLT env-provenance lint-envelope "$REPORT"
mv "$NETLIST" "$D/${TOP}_synth.v"
mv "$REPORT" "$D/$TOP.synth.report.json"
