#!/usr/bin/env bash
# Gate-level functional verification of the routed antifuse_digital_top.
#   rtl/run_gate_sim.sh [--n3] --a2            the post-A2 route (rtl/pnr/a2 at N = 32, rtl/pnr/n3/a2
#                                              at N = 3): refresh the zero-delay *_a2 report
#   rtl/run_gate_sim.sh [--n3] --a2 --sdf      regenerate the post-route SDF and its annotated report
#   rtl/run_gate_sim.sh [--n3] --a2 --replay   regenerate the SDF, rerun the annotated suite and
#                                              compare both with the committed SDF report without writing it
#   rtl/run_gate_sim.sh [--n3] [--a2] --check  verify both committed reports locally, no simulator needed
# The post-A2 reports are checked by rtl/check_gate_report_a2.py; the N = 32
# SDF report and its normalized SDF are the 7.digital pins of signoff/manifest.json.
# Without --a2 the selection is a pre-A2 route (rtl/pnr at N = 32, rtl/pnr/n3 at
# N = 3, the 21-case suites). Those reports are historical evidence
# (signoff/pre-a2-audit.json): --check verifies them, against the historical
# 7.digital pin at N = 32, and they are never rewritten here.
# The N = 3 suite is verification/cocotb/test_antifuse_digital_top_n3.py (see
# its docstring for why the N = 32 suite is imported rather than edited).
# Pinned to klayout-tools git rev 6bd18bbc8637 (unreleased; the `pdk` request
# block it carries is what keeps host PDK paths out of the committed request --
# klayout-tools#6977 -- and its report envelope emits checkout-free artifact
# paths). KLT_CMD overrides the klt invocation (e.g. the host dev install of
# the same rev, which already has cocotb).
set -euo pipefail
cd "$(dirname "$0")/.."
KLT=${KLT_CMD:-uvx --python 3.12 --from "klayout-tools[functional-verification]@git+https://github.com/2AMLogic/klayout-tools.git@6bd18bbc8637f6d767b3c24e77bd5db7a39e4bbe" klt}
PIN=6bd18bbc8637f6d767b3c24e77bd5db7a39e4bbe
D=verification/cocotb
PNR_DIR=rtl/pnr
STA_DIR=rtl/sta
SUF=
N3=
SUITE=$D/test_antifuse_digital_top.py
SUITE_INPUTS=("$SUITE")
SDF_OUT=$D/.klt/sdf
NN=32
A2=
case "${1:-}" in
  --n3) PNR_DIR=rtl/pnr/n3; STA_DIR=rtl/sta/n3; SUF=_n3; N3=1
        SUITE=$D/test_antifuse_digital_top_n3.py
        SUITE_INPUTS=("$SUITE" "$D/test_antifuse_digital_top.py")
        SDF_OUT=$D/.klt/n3-sdf
        NN=3
        shift ;;
esac
if [ "${1:-}" = --a2 ]; then
  A2=1
  PNR_DIR=$PNR_DIR/a2
  STA_DIR=$STA_DIR/a2
  SUF=${SUF}_a2
  SDF_OUT=$SDF_OUT-a2
  SUITE=$D/test_antifuse_digital_top_a2${N3:+_n3}.py
  shift
fi
NET=$PNR_DIR/antifuse_digital_top_routed.v
REQ=$D/request_digital_top$SUF.json
REPORT=$D/report_digital_top$SUF.json
SUMS=$D/inputs_digital_top$SUF.sha256
SDF_STA_REQ=$STA_DIR/antifuse_digital_top.sdf.json
SDF_REQ=$D/request_digital_top_sdf$SUF.json
SDF_REPORT=$D/report_digital_top_sdf$SUF.json
SDF=$STA_DIR/.klt/sta/antifuse_digital_top.tt_025C_1v80.sdf
INPUTS=("$NET" "${SUITE_INPUTS[@]}" "$REQ")
SDF_SUMS=$D/inputs_digital_top_sdf$SUF.sha256
FV_ARGS=(--format json)
if [[ -n "${PDK_ROOT:-}" ]]; then FV_ARGS+=(--pdk-root "$PDK_ROOT"); fi

check_report() {
python3 -I - "$1" "$2" "$3" "$NET" "$SUITE" "$PIN" "$SDF_STA_REQ" "$SDF" "${4:-}" "$N3" <<'PY'
import hashlib, json, re, sys
from pathlib import Path
rep, request, mode, net, suite, pin, sta_request, sdf_path, live_sdf, n3 = sys.argv[1:]
r = json.load(open(rep))
assert r["schema_version"] == 2, r["schema_version"]
assert r["engine"] == "icarus" and r["hdl_toplevel"] == "antifuse_digital_top"
assert r["testbench"] == Path(suite).stem
assert r["status"] == "pass", r["status"]
assert r["failed_count"] == 0 and r["skipped_count"] == 0 and r["passed_count"] == r["test_count"] > 0
e = r["environment"]
assert e["engine_version"] == "13.0", "iverilog drift"  # -ginterconnect floor
assert e["cocotb_version"] and e["random_seed"] == 1
req = json.loads(Path(request).read_text())
canonical = json.dumps(req, sort_keys=True, separators=(",", ":")).encode()
assert hashlib.sha256(canonical).hexdigest() == r["provenance"]["request_sha256"]
assert e["env"] == req.get("env", {})
if mode == "sdf":
    period = json.loads(Path(sta_request).read_text())["constraints"]["clock_period_ns"]
    assert int(e["env"]["ANTIFUSE_GATE_CLOCK_NS"]) == period
    assert e["sdf"]["annotated"] is True and e["sdf"]["corner"] == "typ"
    assert e["sdf"]["partial"] is True and e["sdf"]["file"] == sdf_path
    if n3:  # no signoff pin for N = 3
        if live_sdf:  # a live replay: the normalized SDF on disk is what the report hashed
            digest = hashlib.sha256(Path(live_sdf).read_bytes()).hexdigest()
            assert r["provenance"]["sdf_sha256"] == digest, \
                f"normalized SDF drifted from the report: {r['provenance']['sdf_sha256']} != {digest}"
    else:
        sys.path.insert(0, str(Path("scripts").resolve()))
        from check_signoff_pins import verify_routed_sdf
        # This route is pre-A2: its SDF pin is the historical 7.digital citation.
        # evidence["7.digital"] pins the post-A2 report (rtl/check_gate_report_a2.py).
        manifest = json.loads(Path("signoff/manifest.json").read_text())
        citation = manifest["historical_evidence"]["7.digital"]
        verify_routed_sdf(citation, r, Path(live_sdf) if live_sdf else None)
else:
    assert e["sdf"] is None
assert e["initial_state"] is None
assert r["provenance"]["klt_git_commit"] == pin, r["provenance"]["klt_git_commit"]
srcs = e["sources"]
assert any(s["path"] == net and s["scope"] == "repo" and
           s["sha256"] == hashlib.sha256(Path(net).read_bytes()).hexdigest()
           for s in srcs), srcs
ext = [s for s in srcs if s["scope"] == "external"]
assert len(ext) == 2 and all(s["path"] is None and s["sha256"] for s in ext), \
    "PDK cell models (primitives + library) must be the two external sources"
if n3:  # same 21 cases as the N = 32 suite, by name
    n32 = json.loads(Path("verification/cocotb/report_digital_top.json").read_text())
    assert sorted(t["name"] for t in r["tests"]) == sorted(t["name"] for t in n32["tests"])
    assert r["test_count"] == 21
else:
    names = {t["name"] for t in r["tests"]}
    for want in ("reset_values_and_idle_outputs", "program_full_sequence",
                 "decoder_onehot_all_indices", "read_settle_cycle_count_and_data",
                 "arm_timeout_expires", "arm_timeout_boundary"):
        assert want in names, want
# port-only discipline: no hierarchical reference into the netlist beyond
# <dut>.<port>.value / <dut>._log, whichever way the suite spells the receiver
# (dut, self.dut, b.dut or any attribute chain ending in dut, or the d = self.dut
# alias); matches are a failure
hier_re = re.compile(
    r"(?<![A-Za-z_0-9.])(?:(?:[A-Za-z_0-9]+\.)*dut|d)\.(?!_log\b)[A-Za-z_0-9]+\.(?!value\b)")
with open(suite) as fh:
    hier = [f"{n}:{line.rstrip()}" for n, line in enumerate(fh, 1) if hier_re.search(line)]
assert not hier, "hierarchical reference(s) in the suite:\n" + "\n".join(hier)
print(f"report ok: {r['passed_count']}/{r['test_count']} tests, "
      f"{mode} gate-level, {len(srcs)} sources incl. PDK models")
PY
}

live_sdf=
replay=
if [ -z "$A2" ]; then
  case "${1:-}" in ""|--sdf)
    echo "run_gate_sim.sh: $REPORT and $SDF_REPORT are pre-A2 evidence and are not regenerated; select a post-A2 route with --a2" >&2
    exit 2 ;;
  esac
fi
case "${1:-}" in
  --check)
    if [ -n "$A2" ]; then
      python3 -I rtl/check_gate_report_a2.py check "$NN" zero-delay
      python3 -I rtl/check_gate_report_a2.py check "$NN" sdf
      exit 0
    fi
    sha256sum --check --strict "$SUMS" "$SDF_SUMS"
    check_report "$REPORT" "$REQ" zero-delay
    check_report "$SDF_REPORT" "$SDF_REQ" sdf
    exit 0 ;;
  "") mode=zero-delay ;;
  --sdf|--replay)
    if [ "$1" = --replay ]; then
      [ -n "$A2" ] || { echo "$0: --replay needs --a2" >&2; exit 2; }
      replay=1
      python3 -I rtl/check_gate_report_a2.py check "$NN" sdf
    fi
    mode=sdf
    live_sdf=$SDF
    REPORT=$SDF_REPORT
    REQ=$SDF_REQ
    FV_ARGS+=(-o "$SDF_OUT")
    SUMS=$SDF_SUMS
    INPUTS=("$NET" "${SUITE_INPUTS[@]}" "$REQ" "$SDF_STA_REQ"
            "$PNR_DIR/antifuse_digital_top.def" "$STA_DIR/antifuse_digital_top.spef")
    $KLT sta "$SDF_STA_REQ" --pdk gf180mcuD --format json > /dev/null
    # OpenSTA writes a wall-clock DATE into every generated SDF. This optional
    # header has no timing content. Omit it for a stable provenance digest.
    sed '/^ (DATE "/d' "$SDF" > "$SDF.tmp"
    mv "$SDF.tmp" "$SDF"
    ;;
  *) echo "usage: $0 [--n3] [--a2] [--check|--sdf|--replay]" >&2; exit 2 ;;
esac

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
$KLT functional-verification "$REQ" "${FV_ARGS[@]}" > "$tmp/raw.json"
python3 -I rtl/scrub_report_paths.py "$tmp/raw.json" "$tmp/report.json"
$KLT env-provenance lint-envelope "$tmp/report.json"
if [ -n "$A2" ]; then
  python3 -I rtl/check_gate_report_a2.py fresh "$NN" "$mode" "$tmp/report.json" ${live_sdf:+"$live_sdf"}
  if [ -n "$replay" ]; then
    # the committed report must name the SDF just regenerated
    python3 -I rtl/check_gate_report_a2.py fresh "$NN" sdf "$REPORT" "$live_sdf"
    exit 0
  fi
  mv "$tmp/report.json" "$REPORT"
  python3 -I rtl/check_gate_report_a2.py write-sums "$NN" "$mode"
  exit 0
fi
check_report "$tmp/report.json" "$REQ" "$mode" "$live_sdf"
mv "$tmp/report.json" "$REPORT"
sha256sum "${INPUTS[@]}" > "$SUMS"
