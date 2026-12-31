#!/usr/bin/env bash
# Full-die native LVS and DRC of one variant on the fleet's heavy batch image
# (gf180mcuD and KLayout are baked there; uv arrives with `--pip uv`), one shard
# per variant through 2am's repo-script-submit.py (--needs pdk:gf180mcuD).
# Writes variants/<v>/verification.json and drc_geometry.lyrdb.gz.
#   layout/run3_standalone/fleet_verify.sh --variant <v>
set -euo pipefail
cd "$(dirname "$0")/../.."
[ "$#" -eq 2 ] && [ "$1" = --variant ] || { echo "usage: $0 --variant <v>" >&2; exit 2; }
# Drop the committed record, so a collected output can only come from this run.
rm -f "layout/run3_standalone/variants/$2/verification.json" \
      "layout/run3_standalone/variants/$2/drc_geometry.lyrdb.gz"
klayout -v
uv run --no-project --script layout/run3_standalone/verify.py --variant "$2" --workers 8
