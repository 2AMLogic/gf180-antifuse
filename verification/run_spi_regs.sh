#!/usr/bin/env bash
# One-command cold start for the SPI register file bench.
#   verification/run_spi_regs.sh          run the bench for all configurations
#   verification/run_spi_regs.sh --lint   lint the RTL (verilator + iverilog) only
#   verification/run_spi_regs.sh --quick  N=32 configuration only (mutation runs)
# Exit status is nonzero if any check fails, any simulation does not report
# "ALL ... TESTS PASSED", or lint reports anything.
# RTL=<file> overrides the DUT source (used for the mutation demonstration).
set -u
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/.." && pwd)
rtl=${RTL:-$root/rtl/antifuse_spi_regs.v}
tb=$here/tb_antifuse_spi_regs.v

lint() {
    local rc=0
    verilator --lint-only -Wall "$rtl" || rc=1
    iverilog -g2005 -Wall -o /dev/null "$rtl" || rc=1
    return $rc
}

if [ "${1:-}" = "--lint" ]; then
    lint && echo "lint clean" ; exit $?
fi

for t in iverilog vvp; do
    command -v "$t" >/dev/null || { echo "missing tool: $t" >&2; exit 2; }
done

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
status=0

# name  N  READ_SETTLE  ARM_TIMEOUT  PUMP_WAIT_EN  clk half period (ns)
run_cfg() {
    local n=$1 settle=$2 to=$3 pwait=${4:-0} half=${5:-5}
    echo "=== config N=$n READ_SETTLE=$settle ARM_TIMEOUT=$to PUMP_WAIT_EN=$pwait clk_half_ns=$half ==="
    iverilog -g2005 -Wall -o "$work/sim_${n}_${pwait}_${half}.vvp" \
        -Ptb_antifuse_spi_regs.TB_N="$n" \
        -Ptb_antifuse_spi_regs.TB_SETTLE="$settle" \
        -Ptb_antifuse_spi_regs.TB_TIMEOUT="$to" \
        -Ptb_antifuse_spi_regs.TB_PUMP_WAIT="$pwait" \
        -Ptb_antifuse_spi_regs.TB_HALF="$half" \
        "$tb" "$rtl" || { echo "compile failed" >&2; status=1; return; }
    vvp -n "$work/sim_${n}_${pwait}_${half}.vvp" > "$work/out_${n}_${pwait}_${half}.txt" 2>&1
    cat "$work/out_${n}_${pwait}_${half}.txt"
    if ! grep -q '^RESULT: ALL .* PASSED' "$work/out_${n}_${pwait}_${half}.txt" || grep -q 'FAIL' "$work/out_${n}_${pwait}_${half}.txt"; then
        status=1
    fi
}

run_cfg 32 8 4096 0     # ratified 32 x 32 characterization grid, external VPP (no pump wait)
if [ "${1:-}" != "--quick" ]; then
    run_cfg 3 8 4096 1  # nine-bit Run 3 demo with HV pump enable and pump_ready qualification (#639)
    run_cfg 3 8 4096 0  # nine-bit Run 3 demo with external VPP fallback (pump_ready bypassed)
    run_cfg 20 200 2048 0   # second supported N (non power of two, 5-bit address), long settle for BUSY-write tests
    run_cfg 32 8 4096 0 25  # the N = 32 design at the 20 MHz bench clock (50 ns period): time-to-breakdown figures in ns (#780)
fi

if [ $status -eq 0 ]; then echo "ALL CONFIGURATIONS PASSED"; else echo "SUITE FAILED"; fi
exit $status
