#!/usr/bin/env python3
"""Front-end timing with and without the layout's two dummy input fingers (issue #817).

layout/bd_detect draws each 4 um input device (XMINP, XMINN) as one finger of
the stock two-finger PCell; the other finger is off, gate on VSS, source on its
drain (s1, s2). This runs the committed `fe_lat` timing deck twice on the batch
fleet, once as committed (`base`) and once with those two off devices added to
the front-end netlist (`dummy`), over every process, temperature and VDD point
at the lowest and highest pad voltage, and compares the record's timing rows.
The dummies take their own full AD/AS/PD/PS, so the shared drain diffusion is
counted twice: the added capacitance is an overestimate. This is a schematic
comparison, not an extraction (part 7 of #783).

    python3 sim/breakdown-detect/dummy_ab.py OUTDIR
"""
from __future__ import annotations

import gzip
import hashlib
import json
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR.parent))
from harness import klt as K  # noqa: E402
from harness.modload import load_module  # noqa: E402
from harness.pdk import resolve_pdk  # noqa: E402

M = load_module(THIS_DIR / "model.py", "sim_bd_model")
DECKS = load_module(THIS_DIR / "benches.py", "sim_bd_benches")
RENDER = load_module(THIS_DIR / "render.py", "sim_bd_render")


def dummy_netlist() -> str:
    """The committed front-end netlist with one off finger after each input device."""
    lines, added = [], 0
    for line in M.FE_NETLIST.read_text().splitlines():
        lines.append(line)
        words = line.split()
        if words and words[0] in ("XMINP", "XMINN"):
            drain, body = words[1], words[4]
            lines.append(" ".join([f"{words[0]}_DUM", drain, body, drain, *words[4:]]))
            added += 1
    if added != 2:
        raise ValueError("Did not find XMINP and XMINN")
    return "\n".join(lines) + "\n"


PADS = (min(M.PAD_V), max(M.PAD_V))


def expected_units() -> frozenset:
    """The (process, temperature, VDD, VPP) points each variant has to report."""
    return frozenset(key for key in M.unit_keys("fe_lat") if key[3] in PADS)


def problems(report: dict | None) -> list[str]:
    """Why one variant's report cannot be compared; empty for a complete one.

    Every expected point needs exactly one row that passed, converged and
    carries every reading of the deck.
    """
    if report is None:
        return ["no report"]
    rows = M.rows_of("fe_lat", report)
    want = expected_units()
    counts = Counter(row.unit_key for row in rows)
    found = {
        "missing": len(want - counts.keys()),
        "unexpected": len(counts.keys() - want),
        "repeated": sum(n - 1 for n in counts.values()),
        "non-passing": sum(row.status != "pass" for row in rows),
        "non-converged": sum(any(f.endswith(":nonconvergence") for f in row.flags) for row in rows),
        "without every reading": sum(not row.has_readings for row in rows),
    }
    out = [f"{n} {what}" for what, n in found.items() if n]
    if report.get("status") not in ("pass", "pass_partial"):
        out.append(f"report status {report.get('status')}")
    return out


def stage(variant: str, pdk, bdir: Path) -> Path:
    deck = M.fe_deck("fe_lat")
    bdir.mkdir(parents=True)
    files, meas, supply = DECKS.build(deck, pdk, bdir)
    body = files["body.spice"]
    if variant == "dummy":
        (bdir / "bd_detect_dummy.spice").write_text(dummy_netlist())
        lines = body.splitlines()
        hits = [i for i, s in enumerate(lines) if s.startswith(".include") and s.endswith("/bd_detect.spice")]
        if len(hits) != 1:
            raise ValueError("The deck does not include the front end exactly once")
        lines[hits[0]] = ".include bd_detect_dummy.spice"
        body = "\n".join(lines) + "\n"
    (bdir / "body.spice").write_text(body)
    keep = [i for i, v in enumerate(supply["vpp"]) if v in PADS]
    request = DECKS.request(pdk, deck, meas, {k: [v[i] for i in keep] for k, v in supply.items()})
    (bdir / "request.json").write_text(json.dumps(request, indent=2))
    return bdir / "request.json"


def main() -> int:
    out = Path(sys.argv[1]).resolve()
    pdk = resolve_pdk()
    requests = {v: stage(v, pdk, out / v) for v in ("base", "dummy")}

    def submit(variant):
        return K.run_klt(requests[variant], out / variant / "klt", None, klt_cmd=M.BM.KLT_CMD,
                         retry=K.BACKOFF, capacity_wait_s=600)

    with ThreadPoolExecutor(2) as pool:
        done = dict(zip(requests, pool.map(submit, requests)))
    tables, record = {}, {"netlist_sha256": hashlib.sha256(M.FE_NETLIST.read_bytes()).hexdigest()}
    incomplete = False
    for variant, (report, diag) in done.items():
        found = problems(report)
        if found:
            incomplete = True
            print(f"{variant}: incomplete, not compared: {', '.join(found)} "
                  f"(of {len(expected_units())} points) {K.error_of(report or {})} {diag[-2000:]}")
        if report is None:
            continue
        with gzip.open(out / variant / "report.json.gz", "wt") as stream:
            json.dump(report, stream)
        if found:
            continue
        rows = M.rows_of("fe_lat", report)
        tables[variant] = {M.setting(r): RENDER.timing_rows(r) for r in rows}
        remote = (report.get("environment") or {}).get("remote")
        record[variant] = {"status": report.get("status"), "units": len(rows),
                           "jobs": K.remote_job_ids([remote]),
                           "body_sha256": hashlib.sha256((out / variant / "body.spice").read_bytes()).hexdigest(),
                           "rows": tables[variant]}
    if incomplete:
        return 1
    (out / "summary.json").write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")
    print(json.dumps({v: {k: record[v][k] for k in ("status", "units", "jobs")} for v in done}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
