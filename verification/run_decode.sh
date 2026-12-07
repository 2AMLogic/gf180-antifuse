#!/usr/bin/env bash
# One-command cold start for the one-hot decoder bench.
#   verification/run_decode.sh          run the bench for all configurations
#   verification/run_decode.sh --lint   lint the RTL (verilator + iverilog) only
# Exit status is 2 when Icarus is missing or no scratch directory can be
# created; otherwise nonzero if any check fails, any simulation does not report
# "ALL ... TESTS PASSED", vvp exits nonzero, or lint reports anything.
# RTL=<file> overrides the decoder source (used for the mutation demonstration).
set -u
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
rtl=${RTL:-$root/rtl/antifuse_decode.v}
tb=$here/tb_antifuse_decode.v
. "$here/sim_verdict.sh"

lint() {
    local rc=0 top=$root/rtl/antifuse_digital_top.v regs=$root/rtl/antifuse_spi_regs.v
    verilator --lint-only -Wall "$rtl" || rc=1
    iverilog -g2005 -Wall -o /dev/null "$rtl" || rc=1
    verilator --lint-only -Wall --top-module antifuse_digital_top "$top" "$regs" "$rtl" || rc=1
    iverilog -g2005 -Wall -s antifuse_digital_top -o /dev/null "$top" "$regs" "$rtl" || rc=1
    return $rc
}

if [ "${1:-}" = "--lint" ]; then
    lint && echo "lint clean" ; exit $?
fi

sim_setup
status=0

run_cfg() {
    local n=$1
    echo "=== config N=$n ==="
    sim_run "$n" -Ptb_antifuse_decode.TB_N="$n" "$tb" "$rtl" || status=1
}

run_cfg 32    # ratified grid size
run_cfg 3     # nine-bit demo: not a power of two, index 3 fits clog2(3) = 2 bits but selects nothing
run_cfg 20    # not a power of two: indices 20..31 fit in 5 bits but select nothing
run_cfg 2     # smallest supported N
run_cfg 256   # largest supported N

if [ $status -eq 0 ]; then echo "ALL CONFIGURATIONS PASSED"; else echo "SUITE FAILED"; fi
exit $status
