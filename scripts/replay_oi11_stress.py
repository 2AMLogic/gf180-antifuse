#!/usr/bin/env python3
"""Compare the pinned 9.60 V leg-voltage replay with the archived OI-11 runs."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module
from harness.pdk import resolve_pdk


CASES = {
    "ride": "ext_vpp9p6_ride_b1m_vbd9",
    "vdd": "ext_vpp9p6_vdd_b1m_vbd9",
}
LEG_EXTREMA = ("leg_mx_", "leg_mn_")


def main():
    driver = load_module(
        ROOT / "sim/demo-pump-integration/run_experiment.py", "oi11_replay_driver"
    )
    archive = json.loads(driver.RECORD_JSON.read_text())
    pdk = resolve_pdk()
    if pdk.variant != driver.PDK_VARIANT:
        raise SystemExit(f"expected {driver.PDK_VARIANT}, found {pdk.variant}")
    version = subprocess.check_output(["ngspice", "--version"], text=True)
    if not re.search(r"\bngspice-47\b", version):
        raise SystemExit("expected ngspice 47")

    extracted, nodes = driver.M.DL.extracted_text((1, 1))
    analog_sha = driver.sha256_file(driver.M.DL.EXTRACTED)
    if analog_sha != archive["extracted_analog_sha256"]:
        raise SystemExit("extracted analog netlist differs from the archived input")

    print("# OI-11 pinned 9.60 V leg-stress replay\n")
    print("Run `python3 scripts/replay_oi11_stress.py` from the repository root")
    print("with ngspice 47 and the pinned PDK installed. The script uses the")
    print("existing extracted benches, disables ngspice startup files and runs")
    print("one simulation at a time.\n")
    print(f"- PDK `{pdk.variant}`, open_pdks `{pdk.revision}` verified from `SOURCES`")
    print(f"- Extracted analog SHA-256 `{analog_sha}`")
    print("- Archived [batch record](../sim/demo-pump-integration/records/pump-integration.json)")
    print(f"  SHA-256 `{driver.sha256_file(driver.RECORD_JSON)}`\n")
    for case, bench in CASES.items():
        print(f"- `{case}` replays `{bench}`.")
    print()
    print("Each row compares all signed leg terminal minima and maxima at")
    print("ngspice's recorded precision. Values are in volts.\n")
    print("| Case | Sentinel | Extrema compared | Different | Largest difference (V) |")
    print("|---|---|---:|---:|---:|")

    extrema = {}
    with TemporaryDirectory(prefix="oi11-replay-") as tmp:
        scratch = Path(tmp)
        driver.DECKS.stage_inputs(scratch, extracted)
        models_dir = str(pdk.design_ngspice.parent.resolve())
        for case, bench in CASES.items():
            for corner in driver.SENTINELS:
                deck = scratch / f"{case}-{corner}.cir"
                log = deck.with_suffix(".log")
                deck.write_text(
                    driver.DECKS.build_deck(bench, corner, models_dir, nodes, inc_dir=scratch)
                )
                subprocess.run(
                    ["ngspice", "-n", "-b", "-o", str(log), str(deck)],
                    cwd=scratch, env=dict(os.environ, OMP_NUM_THREADS="1"),
                    stdout=subprocess.DEVNULL, check=True, timeout=120,
                )
                measured = driver.parse_log(log.read_text())
                recorded = archive["results"][bench][corner]["measurements"]
                keys = {key for key in recorded if key.startswith(LEG_EXTREMA)}
                if not keys or keys != {key for key in measured if key.startswith(LEG_EXTREMA)}:
                    raise SystemExit(f"{case}/{corner}: replay and archive measure different extrema")
                differences = [abs(measured[key] - recorded[key]) for key in keys]
                extrema[case, corner] = {key: (recorded[key], measured[key]) for key in keys}
                print(f"| {case} | {corner} | {len(keys)} | "
                      f"{sum(delta != 0 for delta in differences)} | {max(differences):.6g} |")

    print("\nPer-device peaks in OI-11, selected by magnitude across both cases")
    print("and all fingers. The forward drain-junction rows use the positive")
    print("maximum. Each replay value uses the same case, corner and measurement")
    print("as its archived counterpart.\n")
    print("| Device | Terminal pair | Archive (V) | Replay (V) | Case / sentinel |")
    print("|---|---|---:|---:|---|")
    pairs = {
        "lsp1": ("gd", "db", "ds", "db forward"),
        "lsp2": ("gd", "db", "ds", "db forward"),
        "rsw": ("gs", "gb", "sb", "ds"),
        "cl": ("db", "ds"),
    }
    for role, (device, _) in driver.ROLE_LIMITS.items():
        for pair in pairs.get(role, ("gd", "db", "ds")):
            terminal, _, direction = pair.partition(" ")
            prefixes = tuple(f"{prefix}{role}_{terminal}_f" for prefix in LEG_EXTREMA)
            peak = max(
                (recorded if direction else abs(recorded), case, corner, key, recorded, replayed)
                for (case, corner), readings in extrema.items()
                for key, (recorded, replayed) in readings.items()
                if key.startswith(prefixes)
            )
            _, case, corner, _, recorded, replayed = peak
            print(f"| {device} | {pair} | {recorded:.6g} | {replayed:.6g} | {case}/{corner} |")


if __name__ == "__main__":
    main()
