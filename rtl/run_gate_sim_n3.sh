#!/usr/bin/env bash
# Gate-level functional verification of antifuse_digital_top routed at N = 3
# (rtl/pnr/n3). Same toolchain pin and request shape as rtl/run_gate_sim.sh,
# whose N = 32 reports and signoff pin it leaves alone; the suite is
# verification/cocotb/test_antifuse_digital_top_n3.py (see its docstring for why
# the N = 32 suite is imported rather than edited).
# No arguments refresh the zero-delay evidence. --sdf regenerates the
# post-route SDF from rtl/sta/n3 and its annotated report at the 50 ns clock of
# the STA request. --check verifies both locally, no simulator needed.
set -euo pipefail
cd "$(dirname "$0")/.."
KLT=${KLT_CMD:-uvx --python 3.12 --from "klayout-tools[functional-verification]@git+https://github.com/2AMLogic/klayout-tools.git@6bd18bbc8637f6d767b3c24e77bd5db7a39e4bbe" klt}
PIN=6bd18bbc8637f6d767b3c24e77bd5db7a39e4bbe
D=verification/cocotb
NET=rtl/pnr/n3/antifuse_digital_top_routed.v
SUITE=$D/test_antifuse_digital_top_n3.py
REQ=$D/request_digital_top_n3.json
REPORT=$D/report_digital_top_n3.json
SUMS=$D/inputs_digital_top_n3.sha256
SDF_STA_REQ=rtl/sta/n3/antifuse_digital_top.sdf.json
SDF_REQ=$D/request_digital_top_sdf_n3.json
SDF_REPORT=$D/report_digital_top_sdf_n3.json
SDF=rtl/sta/n3/.klt/sta/antifuse_digital_top.tt_025C_1v80.sdf
INPUTS=("$NET" "$SUITE" "$D/test_antifuse_digital_top.py" "$REQ")
SDF_SUMS=$D/inputs_digital_top_sdf_n3.sha256
FV_ARGS=(--format json)
if [[ -n "${PDK_ROOT:-}" ]]; then FV_ARGS+=(--pdk-root "$PDK_ROOT"); fi

check_report() {
    python3 -I - "$1" "$2" "$3" "$NET" "$SUITE" "$PIN" "$SDF_STA_REQ" "$SDF" "${4:-}" <<'PY'
import hashlib, json, re, sys
from pathlib import Path
rep, request, mode, net, suite, pin, sta_request, sdf_path, live_sdf = sys.argv[1:]
r = json.load(open(rep))
assert r["schema_version"] == 2, r["schema_version"]
assert r["engine"] == "icarus" and r["hdl_toplevel"] == "antifuse_digital_top"
assert r["testbench"] == "test_antifuse_digital_top_n3"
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
    if live_sdf:  # a live replay: the normalized SDF on disk is what the report hashed
        digest = hashlib.sha256(Path(live_sdf).read_bytes()).hexdigest()
        assert r["provenance"]["sdf_sha256"] == digest, \
            f"normalized SDF drifted from the report: {r['provenance']['sdf_sha256']} != {digest}"
else:
    assert e["sdf"] is None
assert e["initial_state"] is None
assert r["provenance"]["klt_git_commit"] == pin, r["provenance"]["klt_git_commit"]
srcs = e["sources"]
netrel = "rtl/pnr/n3/antifuse_digital_top_routed.v"
assert any(s["path"] == netrel and s["scope"] == "repo" and
           s["sha256"] == hashlib.sha256(Path(net).read_bytes()).hexdigest()
           for s in srcs), srcs
ext = [s for s in srcs if s["scope"] == "external"]
assert len(ext) == 2 and all(s["path"] is None and s["sha256"] for s in ext), \
    "PDK cell models (primitives + library) must be the two external sources"
# same 21 cases as the N = 32 suite, by name
n32 = json.loads(Path("verification/cocotb/report_digital_top.json").read_text())
assert sorted(t["name"] for t in r["tests"]) == sorted(t["name"] for t in n32["tests"])
assert r["test_count"] == 21
# port-only discipline: no hierarchical reference into the netlist beyond
# <dut>.<port>.value / <dut>._log (the run_gate_sim.sh rule)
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
case "${1:-}" in
  --check)
    sha256sum --check --strict "$SUMS" "$SDF_SUMS"
    check_report "$REPORT" "$REQ" zero-delay
    check_report "$SDF_REPORT" "$SDF_REQ" sdf
    exit 0 ;;
  "") mode=zero-delay ;;
  --sdf)
    mode=sdf
    live_sdf=$SDF
    REPORT=$SDF_REPORT
    REQ=$SDF_REQ
    FV_ARGS+=(-o "$D/.klt/n3-sdf")
    SUMS=$SDF_SUMS
    INPUTS=("$NET" "$SUITE" "$D/test_antifuse_digital_top.py" "$REQ" "$SDF_STA_REQ"
            rtl/pnr/n3/antifuse_digital_top.def rtl/sta/n3/antifuse_digital_top.spef)
    $KLT sta "$SDF_STA_REQ" --pdk gf180mcuD --format json > /dev/null
    # OpenSTA writes a wall-clock DATE into every generated SDF. This optional
    # header has no timing content. Omit it for a stable provenance digest.
    sed '/^ (DATE "/d' "$SDF" > "$SDF.tmp"
    mv "$SDF.tmp" "$SDF"
    ;;
  *) echo "usage: $0 [--check|--sdf]" >&2; exit 2 ;;
esac

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
$KLT functional-verification "$REQ" "${FV_ARGS[@]}" > "$tmp/raw.json"
python3 -I rtl/scrub_report_paths.py "$tmp/raw.json" "$tmp/report.json"
$KLT env-provenance lint-envelope "$tmp/report.json"
check_report "$tmp/report.json" "$REQ" "$mode" "$live_sdf"
mv "$tmp/report.json" "$REPORT"
sha256sum "${INPUTS[@]}" > "$SUMS"
