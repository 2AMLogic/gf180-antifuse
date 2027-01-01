#!/usr/bin/env python3
"""Check the post-A2 routed gate-level reports (issue #820). Stdlib only.

rtl/run_gate_sim.sh [--n3] --a2 calls this; no simulator is needed.

  check_gate_report_a2.py check N MODE                committed report and its input pins
  check_gate_report_a2.py fresh N MODE REPORT [SDF]   a report that is not committed yet
  check_gate_report_a2.py write-sums N MODE           pin the inputs and the committed report

N is 32 or 3; MODE is zero-delay or sdf. SDF is the normalized SDF a live run
read: the report must record its digest. The N = 32 sdf report is the
7.digital citation of signoff/manifest.json, which must name it and pin that
digest.
"""
import ast
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COCOTB = "verification/cocotb"
MANIFEST = "signoff/manifest.json"
PIN = "6bd18bbc8637f6d767b3c24e77bd5db7a39e4bbe"
MODES = ("zero-delay", "sdf")
CORNER = "tt_025C_1v80"
# build -> (route directory, STA directory, file suffix, suite modules; the first is the testbench)
BUILDS = {
    32: ("rtl/pnr/a2", "rtl/sta/a2", "_a2",
         ("test_antifuse_digital_top_a2", "test_antifuse_digital_top")),
    3: ("rtl/pnr/n3/a2", "rtl/sta/n3/a2", "_n3_a2",
        ("test_antifuse_digital_top_a2_n3", "test_antifuse_digital_top_a2",
         "test_antifuse_digital_top_n3", "test_antifuse_digital_top")),
}
# port-only discipline: nothing beyond <dut>.<port>.value / <dut>._log
HIERARCHY = re.compile(
    r"(?<![A-Za-z_0-9.])(?:(?:[A-Za-z_0-9]+\.)*dut|d)\.(?!_log\b)[A-Za-z_0-9]+\.(?!value\b)")


class CheckError(Exception):
    pass


def need(ok, message):
    if not ok:
        raise CheckError(message)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def paths(n, mode):
    pnr, sta, suf, suites = BUILDS[n]
    leg = "_sdf" if mode == "sdf" else ""
    p = {
        "netlist": f"{pnr}/antifuse_digital_top_routed.v",
        "def": f"{pnr}/antifuse_digital_top.def",
        "spef": f"{sta}/antifuse_digital_top.spef",
        "sta_request": f"{sta}/antifuse_digital_top.sdf.json",
        "sta_pins": f"{sta}/inputs.sha256",
        "sdf": f"{sta}/.klt/sta/antifuse_digital_top.{CORNER}.sdf",
        "request": f"{COCOTB}/request_digital_top{leg}{suf}.json",
        "report": f"{COCOTB}/report_digital_top{leg}{suf}.json",
        "sums": f"{COCOTB}/inputs_digital_top{leg}{suf}.sha256",
    }
    p["suites"] = [f"{COCOTB}/{m}.py" for m in suites]
    return p


def pinned_files(n, mode):
    """Every file the committed sums of one leg must name, no more and no less."""
    p = paths(n, mode)
    files = [p["netlist"], *p["suites"], p["request"], p["report"]]
    if mode == "sdf":
        files += [p["sta_request"], p["def"], p["spef"]]
    return files


def expected_tests(root):
    """The historical 21 case names plus the ttb_* cases of the A2 suite."""
    names = set()
    for module in ("test_antifuse_digital_top", "test_antifuse_digital_top_a2"):
        tree = ast.parse((root / COCOTB / f"{module}.py").read_text())
        names |= {f.name for f in tree.body if isinstance(f, ast.AsyncFunctionDef)
                  and any("cocotb.test" in ast.unparse(d) for d in f.decorator_list)}
    return names


def check_report(root, n, mode, report, live_sdf=None):
    need(mode in MODES, f"unknown mode {mode}")
    p = paths(n, mode)
    r = json.loads(Path(report).read_text())
    req = json.loads((root / p["request"]).read_text())
    module = BUILDS[n][3][0]

    # the request names this build's route and suite, and the report ran that request
    base = root / COCOTB
    need([(base / s).resolve() for s in req["sources"]] == [(root / p["netlist"]).resolve()],
         f"{p['request']}: sources are not {p['netlist']}")
    need(req["testbench"] == {"module": module}, f"{p['request']}: testbench is not {module}")
    canonical = json.dumps(req, sort_keys=True, separators=(",", ":")).encode()
    need(r["provenance"]["request_sha256"] == hashlib.sha256(canonical).hexdigest(),
         "report was not produced from the committed request")

    need(r["schema_version"] == 2 and r["engine"] == "icarus"
         and r["hdl_toplevel"] == "antifuse_digital_top" and r["testbench"] == module,
         "report schema, engine, top level or testbench")
    need(r["status"] == "pass" and r["failed_count"] == 0 and r["skipped_count"] == 0,
         f"report status {r['status']}: {r['failed_count']} failed, {r['skipped_count']} skipped")
    want = expected_tests(root)
    got = [t["name"] for t in r["tests"]]
    need(sorted(got) == sorted(want) and r["passed_count"] == r["test_count"] == len(want),
         f"case set differs: missing {sorted(want - set(got))}, extra {sorted(set(got) - want)}")

    e = r["environment"]
    need(e["engine_version"] == "13.0" and e["cocotb_version"] and e["random_seed"] == 1,
         "simulator provenance")
    need(e["env"] == req.get("env", {}) and e["initial_state"] is None, "run environment")
    need(r["provenance"]["klt_git_commit"] == PIN, "klayout-tools commit differs from the pin")
    repo = [(s["path"], s["sha256"]) for s in e["sources"] if s["scope"] == "repo"]
    need(repo == [(p["netlist"], sha256(root / p["netlist"]))],
         f"report is not bound to the route {p['netlist']}: {repo}")
    external = [s for s in e["sources"] if s["scope"] == "external"]
    need(len(external) == 2 and all(s["path"] is None and s["sha256"] for s in external),
         "PDK cell models (primitives and library) must be the two external sources")

    # the netlist, and for timing the DEF and SPEF, are the ones the A2 STA timed
    words = (root / p["sta_pins"]).read_text().split()
    sta_pins = dict(zip(words[1::2], words[::2]))
    for key in ("netlist", "def", "spef"):
        need(sta_pins.get(p[key]) == sha256(root / p[key]),
             f"{p[key]} differs from {p['sta_pins']}")

    if mode == "sdf":
        sta = json.loads((root / p["sta_request"]).read_text())
        sta_dir = (root / p["sta_request"]).parent
        need((sta_dir / sta["def"]).resolve() == (root / p["def"]).resolve()
             and (sta_dir / sta["spef"]).resolve() == (root / p["spef"]).resolve(),
             f"{p['sta_request']} does not time {p['def']} with {p['spef']}")
        need(sta["sdf"] is True and sta["pdk"]["corners"] == [CORNER], "STA request corner")
        period = sta["constraints"]["clock_period_ns"]
        need(e["env"].get("ANTIFUSE_GATE_CLOCK_NS") == str(period),
             "testbench clock differs from the STA request")
        a = e["sdf"]
        need(bool(a) and a["annotated"] is True, "annotated run is missing SDF annotation")
        need(a["corner"] == "typ" and a["partial"] is True and a["file"] == p["sdf"],
             f"SDF annotation record: {a}")
        digest = r["provenance"].get("sdf_sha256")
        need(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest),
             "no normalized SDF digest")
        if live_sdf:
            need(digest == sha256(live_sdf), f"regenerated SDF differs from the report's {digest}")
        if n == 32:  # the graded route
            cited = json.loads((root / MANIFEST).read_text())["evidence"].get("7.digital") or {}
            need(cited.get("file") == p["report"] and cited.get("sdf_sha256") == digest,
                 f"{MANIFEST} 7.digital does not cite {p['report']} with its SDF digest {digest}")
    else:
        need(e["sdf"] is None, "zero-delay report carries SDF annotation")

    for suite in p["suites"]:
        hits = [f"{suite}:{i}" for i, line in enumerate((root / suite).read_text().splitlines(), 1)
                if HIERARCHY.search(line)]
        need(not hits, f"hierarchical reference(s): {hits}")
    return r


def check(root, n, mode):
    """The committed leg: exact input pins, then the report against them."""
    p = paths(n, mode)
    words = (root / p["sums"]).read_text().split()
    pins = dict(zip(words[1::2], words[::2]))
    need(sorted(words[1::2]) == sorted(pinned_files(n, mode)),
         f"{p['sums']} does not name exactly the inputs of this leg")
    for path, digest in pins.items():
        need(sha256(root / path) == digest, f"input digest mismatch: {path}")
    return check_report(root, n, mode, root / p["report"])


def main(argv):
    command, n, mode, *rest = argv
    n = int(n)
    try:
        if command == "write-sums":
            (ROOT / paths(n, mode)["sums"]).write_text(
                "".join(f"{sha256(ROOT / f)}  {f}\n" for f in pinned_files(n, mode)))
            r = check(ROOT, n, mode)
        elif command == "check":
            r = check(ROOT, n, mode)
        elif command == "fresh":
            r = check_report(ROOT, n, mode, rest[0], rest[1] if len(rest) > 1 else None)
        else:
            raise CheckError(f"unknown command {command}")
    except CheckError as exc:
        print(f"gate report N={n} {mode}: {exc}", file=sys.stderr)
        return 1
    print(f"report ok: N={n}, {r['passed_count']}/{r['test_count']} tests, {mode} gate-level")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
