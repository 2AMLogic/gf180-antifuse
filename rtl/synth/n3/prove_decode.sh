#!/usr/bin/env bash
# Prove the synthesized N = 3 decoder on every (en, idx) input, including the
# out-of-range index 3 (N = 3 is not a power of two: clog2(3) = 2, so idx = 3
# fits the port but must select nothing). The port-level cocotb suite cannot
# reach idx = 3 -- antifuse_spi_regs rejects every address >= N -- so the gate
# netlist's own decoder module is proven here with Yosys `sat -prove`, the
# standard cells given their logic from the library's liberty `function`
# attributes. Run from anywhere; needs yosys and the pinned PDK install.
#   rtl/synth/n3/prove_decode.sh   exit 0 = all five proofs hold
set -euo pipefail
root="$(cd "$(dirname "$0")/../../.." && pwd)"
cd "$root"
NETLIST=rtl/synth/n3/antifuse_digital_top_synth.v
LIBDIR=gf180mcuD/libs.ref/gf180mcu_fd_sc_mcu7t5v0/lib
LIBNAME=gf180mcu_fd_sc_mcu7t5v0__tt_025C_1v80.lib
# shellcheck disable=SC1091
source design/lib-pdk-root.sh
PDK_ROOT="$(resolve_pdk_root "$LIBDIR" "gf180mcu_fd_sc_mcu7t5v0 liberty directory")"
LIB=$PDK_ROOT/$LIBDIR/$LIBNAME
[ -r "$LIB" ] || { echo "missing liberty: $LIB" >&2; exit 1; }
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
python3 -I - "$NETLIST" "$work/wrap.v" <<'PY'
import re, sys
src = open(sys.argv[1]).read()
# the synthesized decoder keeps its own module, named by Yosys for N = 3
name = re.search(r"^module (\S+) \(idx, en, sel\);", src, re.M).group(1)
assert "N=s32'00000000000000000000000000000011" in name, name  # 32-bit binary 3
open(sys.argv[2], "w").write(
    "module dec_wrap(input [1:0] idx, input en, output [2:0] sel);\n"
    f"  {name} u (.idx(idx), .en(en), .sel(sel));\n"
    "endmodule\n")
PY
cat > "$work/prove.ys" <<EOF
read_verilog $work/wrap.v
read_verilog $NETLIST
read_liberty -ignore_miss_func -ignore_miss_dir $LIB
hierarchy -check -top dec_wrap
proc
flatten
opt_clean
sat -prove sel 3'b000 -set idx 2'b11 -set en 1
sat -prove sel 3'b100 -set idx 2'b10 -set en 1
sat -prove sel 3'b010 -set idx 2'b01 -set en 1
sat -prove sel 3'b001 -set idx 2'b00 -set en 1
sat -prove sel 3'b000 -set idx 2'b11 -set en 0
EOF
yosys -q -l "$work/log.txt" "$work/prove.ys"
passed=$(grep -c 'proof finished - no model found: SUCCESS' "$work/log.txt" || true)
failed=$(grep -c -E 'proof failed|FAIL' "$work/log.txt" || true)
grep -E 'Solving problem|proof finished|proof failed' "$work/log.txt"
echo "decoder N=3: idx=3 -> 000, idx=2/1/0 -> one-hot, en=0 -> 000 ($passed/5 proven)"
[ "$passed" = 5 ] && [ "$failed" = 0 ]
