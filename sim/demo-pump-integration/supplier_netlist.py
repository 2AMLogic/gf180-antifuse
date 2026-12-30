#!/usr/bin/env python3
"""Supply delivery of the supplier's later pump netlist on `demo_analog.VPP` (#958).

Reuses the pump-driven hookup decks of ``run_experiment.py`` with the pump
netlist swapped, and writes new records beside the committed ones. The
committed `pump-integration` record and its `dfb683c7` netlist are untouched.

``render`` writes the 15-unit matrix (three pump benches, five sentinels) and
its `klt sim` request. ``record`` turns the log of the ONE nominal-corner probe
into the committed record; it runs nothing.

    python3 supplier_netlist.py render /tmp/supplier
    cd /tmp/supplier/decks && echo "set num_threads=1" > .spiceinit
    OMP_NUM_THREADS=1 ngspice -b -o probe.log pump_ride_b1m_vbd9__nominal.cir
    python3 supplier_netlist.py record /tmp/supplier   # from the repo directory
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR.parent))
from harness.modload import load_module  # noqa: E402

R = sys.modules.get("sim_dpi_runner") or load_module(THIS_DIR / "run_experiment.py", "sim_dpi_runner")
M, DECKS = R.M, R.DECKS

NETLIST = THIS_DIR / "vendor" / "charge_pump_hv_9673ae94.spice"
NETLIST_PROVENANCE = {
    "repo": "2AMLogic/gf180-charge-pump",
    "commit": "fdcd1ce64c617288bee5c49820726963c8f7e9a8",
    "path": "design/charge_pump_hv.spice",
    "sha256": "9673ae94b829d55f087b28a5150f007d75ec7d468575f89c08f1e19685d77c36",
}
PUMP_BENCHES = tuple(b for b in M.HOOKUP_BENCHES if b.startswith("pump_"))
PROBE_BENCH, PROBE_CORNER = "pump_ride_b1m_vbd9", "nominal"
EXTRA_MEAS = [f".meas tran vpp_at_1p0 FIND v(vpp_leg) AT={M.T_PRE_MEAS - 0.2e-6:.6e}"]
RECORD_STEM = "supplier-9673ae94-nominal-probe"


def render(dest: Path) -> dict:
    if M.sha256_file(NETLIST) != NETLIST_PROVENANCE["sha256"]:
        raise ValueError("Vendored supplier netlist differs from its recorded sha256")
    saved = M.PUMP_NETLIST, M.BENCHES
    M.PUMP_NETLIST, M.BENCHES = NETLIST, PUMP_BENCHES
    try:
        request = DECKS.render_matrix(dest)
    finally:
        M.PUMP_NETLIST, M.BENCHES = saved
    provenance = json.loads((dest / "inputs.json").read_text())
    for uid, deck in provenance["decks"].items():
        path = dest / "decks" / f"{uid}.cir"
        lines = path.read_text().splitlines()
        if lines[-1] != ".end":
            raise ValueError(f"{uid}: unexpected deck shape")
        path.write_text("\n".join(lines[:-1] + EXTRA_MEAS + [".end"]) + "\n")
        deck["sha256"] = M.sha256_file(path)
    (dest / "inputs.json").write_text(json.dumps(provenance, indent=2, sort_keys=True) + "\n")
    return request


def band_result(meas: dict[str, float]) -> dict:
    """Both supply limits, judged on one run. ``band_miss_v`` is signed."""
    contract = M.WORKING_CONTRACT
    pre, peak = meas["vpp_pre"], meas["vpp_peak"]
    low, high = contract["vpp_light_load_min_v"], contract["vpp_light_load_max_v"]
    miss = pre - low if pre < low else max(pre - high, 0.0)
    return {
        "band_miss_v": round(miss, 4),
        "peak_excess_v": round(max(peak - contract["vpp_clamp_max_v"], 0.0), 4),
    }


def render_markdown(record: dict) -> str:
    m = record["measurements"]
    low = record["working_contract"]["vpp_light_load_min_v"]
    old = record["pinned_netlist_comparison"]
    return "\n".join([
        "# Record: supplier pump netlist `9673ae94`, one nominal-corner probe (#958)",
        "",
        "**Evidence class:** pre-silicon SPICE, **one corner** (`nominal`: typical, 25 °C, 3.30 V), local",
        "ngspice, no Monte Carlo. Supply delivery at `demo_analog.VPP` only; no claim that program or read",
        "devices are within rating. The pump is the supplier's schematic netlist (not extracted); the analog",
        "assembly is extracted. Nothing is claimed for the other four sentinel corners.",
        "",
        "## Result: no passing configuration is available",
        "",
        "A passing configuration needs `vpp_pre` in 9.50–9.70 V and `vpp_peak` ≤ 10.0 V at all five sentinels,",
        "with a transistor-level pump as the source. The band is provisional (PR #640).",
        "",
        "| Netlist (commit, sha256) | Simulated here | `vpp_pre` | Band miss | Highest `vpp_peak` | Over 10 V |",
        "|---|---|---:|---:|---:|---:|",
        f"| pinned `{old['commit'][:8]}`, `{old['sha256'][:8]}…` | five corners, committed record | "
        f"{old['vpp_pre_min']:.3f}–{old['vpp_pre_max']:.3f} V | {old['vpp_pre_max'] - low:+.3f} to "
        f"{old['vpp_pre_min'] - low:+.3f} V | {old['vpp_peak_max']:.4f} V | {old['vpp_peak_max'] - 10.0:.4f} V |",
        f"| supplier `{record['netlist']['commit'][:8]}`, `{record['netlist']['sha256'][:8]}…` | `nominal` only | "
        f"{m['vpp_pre']:.3f} V | {record['band_miss_v']:+.3f} V | {m['vpp_peak']:.4f} V | "
        f"{record['peak_excess_v']:.4f} V |",
        "",
        "One corner outside the band is enough to reject the supplier netlist at this sample time. It is not",
        "enough to say how it behaves elsewhere.",
        "",
        "## What the supplier netlist did at `nominal`",
        "",
        "| Quantity | Value |",
        "|---|---:|",
        f"| `vpp` at 1.0 µs | {m['vpp_at_1p0']:.3f} V |",
        f"| `vpp_pre` (1.2 µs) | {m['vpp_pre']:.3f} V |",
        f"| `PGOOD` at 1.2 µs | {m['pgood_pre']:.3f} V |",
        f"| `vpp` at 9.4 µs (`vpp_rec_6p4`) | {m['vpp_rec_6p4']:.3f} V |",
        f"| `vpp_peak` (0–10.1 µs) | {m['vpp_peak']:.4f} V |",
        "",
        "The output had not started up at the sample time. `PROG_EN` is forced at 1.3 µs whatever `PGOOD`",
        "reads, so this run says nothing about programming.",
        "",
        "## Configurations considered",
        "",
        "- Pinned netlist: `VDDH_I = VDD` and ride drive, `V_bd` 9.0 V and 8.0 V, five corners each",
        "  ([`pump-integration.md`](pump-integration.md)).",
        "- Supplier netlist: ride drive, `V_bd` 9.0 V, `nominal`. The other two pump benches build the same",
        "  circuit and stimulus up to `PROG_EN` at 1.3 µs, so their `vpp_pre` is expected to match; they were",
        "  not run.",
        "- External 9.60 V source: excluded, since an ideal source sets both measures.",
        "",
        "## What would have to change",
        "",
        f"- **Level.** At 9.4 µs the supplier netlist reads {low - m['vpp_rec_6p4']:.3f} V under the band floor.",
        "  Its commit states an 8.7 V nominal clamp target, so the target itself would have to move into the band.",
        f"- **Start-up.** At 1.2 µs it reads {low - m['vpp_pre']:.3f} V under the floor. It would have to start far",
        "  sooner, or the sample and program timing would have to wait for it. The cause was not isolated.",
        f"- **Corner spread (pinned netlist).** Its `vpp_pre` spans {old['vpp_pre_max'] - old['vpp_pre_min']:.3f} V,",
        "  wider than the 0.20 V band. Raising the clamp level alone is therefore not expected to fit all five",
        "  corners (an inference; no rescaled netlist was simulated).",
        "- **Peak (pinned netlist).** Three cases exceed 10.0 V at `high_cold`.",
        "",
        "Changes to the pump belong to its supplier. Changes to the band or the timing are spec decisions.",
        "",
        "## Provenance",
        "",
        f"- Netlist `{record['netlist']['repo']}` `{record['netlist']['commit']}`, sha256",
        f"  `{record['netlist']['sha256']}`.",
        f"- Assembly extraction sha256 `{record['extracted_analog_sha256']}`.",
        f"- open_pdks `{record['open_pdks_revision']}`; `{record['engine']}`.",
        f"- Deck sha256 `{record['deck_sha256']}`; log: [`{RECORD_STEM}.log`]({RECORD_STEM}.log).",
        "- A Spot fleet run was submitted twice on 2026-12-25 and no unit executed. The first was refused for",
        "  capacity (shared instance cap or vCPU budget). The second was stopped after about 100 minutes of",
        "  capacity waits.",
        "",
    ])


def pinned_comparison(record_json: Path) -> dict:
    committed = json.loads(record_json.read_text())
    cases = [committed["results"][b][c]["measurements"] for b in PUMP_BENCHES for c in M.SENTINELS]
    return {
        "commit": committed["pump_candidate"]["commit"],
        "sha256": committed["pump_candidate"]["sha256"],
        "vpp_pre_min": min(m["vpp_pre"] for m in cases),
        "vpp_pre_max": max(m["vpp_pre"] for m in cases),
        "vpp_peak_max": max(m["vpp_peak"] for m in cases),
    }


def write_record(work: Path, records_dir: Path) -> dict:
    uid = f"{PROBE_BENCH}__{PROBE_CORNER}"
    provenance = json.loads((work / "inputs.json").read_text())
    deck = work / "decks" / f"{uid}.cir"
    if M.sha256_file(deck) != provenance["decks"][uid]["sha256"]:
        raise ValueError(f"{uid}: deck differs from the render")
    log = work / "decks" / "probe.log"
    text = log.read_text()
    if f"pump_ride_b1m_vbd9 [{PROBE_CORNER}]" not in text:
        raise ValueError("Log is not from the probe deck")
    meas = M.parse_log(text)
    kept = {k: v for k, v in meas.items() if k.startswith(("vpp_", "pgood", "st_end"))}
    version = re.search(r"ngspice-\d+", (work / "ngspice-version.txt").read_text()).group(0)
    record = {
        "schema": "demo-pump-supplier-probe/1",
        "issue": 958,
        "netlist": NETLIST_PROVENANCE,
        "working_contract": M.WORKING_CONTRACT,
        "bench": PROBE_BENCH,
        "corner": PROBE_CORNER,
        "engine": version,
        "deck_sha256": provenance["decks"][uid]["sha256"],
        "extracted_analog_sha256": provenance["extracted_analog_sha256"],
        "open_pdks_revision": provenance["open_pdks_revision"],
        "staged_input_sha256": provenance["staged_input_sha256"],
        "pinned_netlist_comparison": pinned_comparison(M.RECORD_JSON),
        "measurements": kept,
        **band_result(kept),
    }
    outputs = [records_dir / f"{RECORD_STEM}{ext}" for ext in (".json", ".md", ".log")]
    if any(p.exists() for p in outputs):
        raise ValueError(f"Records are append-only; {RECORD_STEM} already exists")
    markdown = render_markdown(record)
    outputs[0].write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    outputs[1].write_text(markdown)
    shutil.copyfile(log, outputs[2])
    return record


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("cmd", choices=("render", "record"))
    parser.add_argument("work", type=Path)
    args = parser.parse_args(argv)
    if args.cmd == "render":
        print(f"rendered {len(render(args.work)['decks'])} decks to {args.work}")
    else:
        write_record(args.work, THIS_DIR / "records")
        print(f"wrote records/{RECORD_STEM}.{{json,md,log}}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
