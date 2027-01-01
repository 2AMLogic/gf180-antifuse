#!/usr/bin/env bash
# Verify one variant with its negative controls on the fleet's heavy batch image
# (uv arrives with `--pip uv`), one shard per variant through 2am's
# repo-script-submit.py. Rewrites lvs_evidence/<variant>.json.
#   layout/antifuse_macro/fleet_verify.sh --variant <v>
set -euo pipefail
cd "$(dirname "$0")/../.."
usage() { echo "usage: $0 --variant array_32x32|region_i|demo_top" >&2; exit 2; }
[ "$#" -eq 2 ] && [ "$1" = --variant ] || usage
case "$2" in array_32x32|region_i|demo_top) ;; *) usage ;; esac
# The device generator asks for gf180mcuA; the fleet image ships only gf180mcuD.
# Alias it. The records' GDS and CDL digests, checked by
# tests/test_antifuse_macro.py, show whether the generated views are unchanged.
if [ ! -d "${PDK_ROOT:-}/gf180mcuA" ] && [ -d "${PDK_ROOT:-}/gf180mcuD" ]; then
    alias_root="$(mktemp -d)"
    ln -s "$(readlink -f "$PDK_ROOT/gf180mcuD")" "$alias_root/gf180mcuA"
    ln -s "$(readlink -f "$PDK_ROOT/gf180mcuD")" "$alias_root/gf180mcuD"
    export PDK_ROOT="$alias_root"
fi
# Drop the committed record, so a collected output can only come from this run.
rm -f "layout/antifuse_macro/lvs_evidence/$2.json"
uv run --no-project --script layout/antifuse_macro/verify.py --variant "$2" --controls --record
