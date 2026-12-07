#!/usr/bin/env bash
# Shared simulator invocation and verdict for the Verilog benches. Sourced by
# run_decode.sh and run_spi_regs.sh; not an entry point.
#   sim_verdict <vvp image> <transcript file>
# Runs `vvp -n` on the image with stdout and stderr captured to the transcript
# file, prints the transcript, and returns 0 only when vvp itself exited 0 and
# the transcript reports "RESULT: ALL ... PASSED" with no FAIL. The simulator's
# exit status is part of the verdict: a passing transcript printed by a vvp
# that exited nonzero is a failure, and its transcript is still shown (#833).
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
