#!/usr/bin/env bash
# Shared Icarus setup, compilation and verdict for the Verilog benches. Sourced
# by run_decode.sh and run_spi_regs.sh; not an entry point.
#   sim_setup
# Checks that iverilog and vvp are on PATH, then creates the scratch directory
# $work with an EXIT trap that removes it. Exits the caller with status 2
# before anything is compiled when a tool is missing or the directory cannot
# be created (#846).
#   sim_run <name> <iverilog arguments...>
# Compiles one configuration with `iverilog -g2005 -Wall` into
# $work/sim_<name>.vvp and returns the sim_verdict of that image, with its
# transcript captured in $work/out_<name>.txt. A failed compile prints
# "compile failed" to stderr and returns 1 without starting the simulator.
#   sim_verdict <vvp image> <transcript file>
# Runs `vvp -n` on the image with stdout and stderr captured to the transcript
# file, prints the transcript, and returns 0 only when vvp itself exited 0 and
# the transcript reports "RESULT: ALL ... PASSED" with no FAIL. The simulator's
# exit status is part of the verdict: a passing transcript printed by a vvp
# that exited nonzero is a failure, and its transcript is still shown (#833).
sim_setup() {
    local t
    for t in iverilog vvp; do
        command -v "$t" >/dev/null || { echo "missing tool: $t" >&2; exit 2; }
    done
    work=$(mktemp -d) || { echo "mktemp -d failed" >&2; exit 2; }
    trap 'rm -rf "$work"' EXIT
}

sim_run() {
    local name=$1
    shift
    iverilog -g2005 -Wall -o "$work/sim_$name.vvp" "$@" \
        || { echo "compile failed" >&2; return 1; }
    sim_verdict "$work/sim_$name.vvp" "$work/out_$name.txt"
}

sim_verdict() {
    local image=$1 out=$2 rc=0
    vvp -n "$image" >"$out" 2>&1 || rc=$?
    cat "$out"
    if [ "$rc" -ne 0 ]; then
        echo "vvp exited $rc" >&2
        return 1
    fi
    grep -q '^RESULT: ALL .* PASSED' "$out" && ! grep -q 'FAIL' "$out"
}
