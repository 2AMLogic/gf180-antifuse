#!/usr/bin/env python3
"""Compare a pinned 9.60 V replay with the archived OI-11 runs."""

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


# The OI-11 limits cite this batch and the extraction committed with it.
ARCHIVE = ROOT / "sim/demo-pump-integration/records/pre-1nm-91e923af.json"
ARCHIVE_COMMIT = "d1ed1105a2837b90ccb2e48c238b02ca787f4c94"

CASES = {
    "ride": "ext_vpp9p6_ride_b1m_vbd9",
    "vdd": "ext_vpp9p6_vdd_b1m_vbd9",
}
LEG_EXTREMA = ("leg_mx_", "leg_mn_")
ACCESS_KEYS = {
    "sel_mx_gb": "WL-to-bulk",
    "sel_mx_wb": "WL-to-BL",
    "sel_mx_wc": "WL-to-CN",
}
ACCESS_RUN = ("ride", "high_cold")
PFET_ROLES = {"sw", "lsp1", "lsp2"}


def replay(driver, pdk, extracted, nodes, scratch):
    driver.DECKS.stage_inputs(scratch, extracted)
    models_dir = pdk.design_ngspice.parent.resolve()
    decks = []
    for case, bench in CASES.items():
        for corner in driver.SENTINELS:
            unit_id = f"{case}-{corner}"
            deck = scratch / f"{unit_id}.cir"
            deck.write_text(driver.DECKS.build_deck(bench, corner, str(models_dir), nodes))
            decks.append({"id": unit_id, "deck": deck.name})

    request = scratch / "request.json"
    request.write_text(json.dumps({
        "engine": "ngspice",
        "models": {"pdk": pdk.variant, "pdk_root": str(pdk.variant_dir.resolve())},
        "decks": decks,
        "options": {"timeout_s": 120},
    }, indent=2) + "\n")
    outdir = scratch / "run"
    result = subprocess.run(
        ["klt", "sim", str(request), "--backend", "local", "--outdir", str(outdir),
         "--format", "json"],
        env=dict(os.environ, OMP_NUM_THREADS="1"), stdout=subprocess.PIPE, text=True,
    )
    try:
        report = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise SystemExit(f"klt sim produced no valid JSON report (exit {result.returncode})") from error
    if result.returncode or report["status"] != "pass":
        failures = {unit["id"]: unit["diagnostics"] for unit in report["units"]
                    if unit["status"] != "pass"}
        raise SystemExit(f"klt sim failed (exit {result.returncode}): {failures}")
    measured = {
        unit["id"]: driver.parse_log((outdir / unit["stdout"]).read_text())
        for unit in report["units"]
    }
    return report["environment"]["klt_version"], measured


def main():
    driver = load_module(
        ROOT / "sim/demo-pump-integration/run_experiment.py", "oi11_replay_driver"
    )
    archive = json.loads(ARCHIVE.read_text())
    pdk = resolve_pdk()
    if pdk.variant != driver.PDK_VARIANT:
        raise SystemExit(f"expected {driver.PDK_VARIANT}, found {pdk.variant}")
    version = subprocess.check_output(["ngspice", "--version"], text=True)
    if not re.search(r"\bngspice-47\b", version):
        raise SystemExit("expected ngspice 47")

    with TemporaryDirectory(prefix="oi11-replay-") as tmp:
        scratch = Path(tmp)
        source = scratch / "archived-analog.spice"
        netlist = driver.DL.EXTRACTED.relative_to(ROOT)
        source.write_bytes(subprocess.check_output(
            ["git", "show", f"{ARCHIVE_COMMIT}:{netlist}"], cwd=ROOT,
        ))
        analog_sha = driver.sha256_file(source)
        if analog_sha != archive["extracted_analog_sha256"]:
            raise SystemExit("extracted analog netlist differs from the archived input")
        extracted, nodes = driver.DL.extracted_text((1, 1), source=source)
        klt_version, measurements = replay(driver, pdk, extracted, nodes, scratch)

    print("# OI-11 pinned 9.60 V stress replay\n")
    print("Run `python3 scripts/replay_oi11_stress.py` from the repository root")
    print("with klayout-tools, ngspice 47 and the pinned PDK installed. One")
    print("`klt sim --backend local` deck-list request runs ten units serially,")
    print("with one OpenMP thread and a 120 s timeout per unit. The local backend")
    print("uses the model files from the PDK installation verified by the script.\n")
    print(f"- klayout-tools `{klt_version}`, ngspice 47")
    print(f"- PDK `{pdk.variant}`, open_pdks `{pdk.revision}` verified from `SOURCES`")
    print(f"- Extracted analog SHA-256 `{analog_sha}` from commit `{ARCHIVE_COMMIT}`")
    print(f"- Archived [batch record](../{ARCHIVE.relative_to(ROOT)})")
    print(f"  SHA-256 `{driver.sha256_file(ARCHIVE)}`\n")
    for case, bench in CASES.items():
        print(f"- `{case}` replays `{bench}`.")
    print()
    print("Each row compares all signed leg terminal minima and maxima at")
    print("ngspice's recorded precision. Values are in volts.\n")
    print("| Case | Sentinel | Extrema compared | Different | Largest difference (V) |")
    print("|---|---|---:|---:|---:|")

    extrema = {}
    mismatch_count = 0
    for case, bench in CASES.items():
        for corner in driver.SENTINELS:
            measured = measurements[f"{case}-{corner}"]
            recorded = archive["results"][bench][corner]["measurements"]
            keys = {key for key in recorded if key.startswith(LEG_EXTREMA)}
            if not keys or keys != {key for key in measured if key.startswith(LEG_EXTREMA)}:
                raise SystemExit(f"{case}/{corner}: replay and archive measure different leg extrema")
            differences = [abs(measured[key] - recorded[key]) for key in keys]
            different = sum(delta != 0 for delta in differences)
            mismatch_count += different
            extrema[case, corner] = {key: (recorded[key], measured[key]) for key in keys}
            print(f"| {case} | {corner} | {len(keys)} | {different} | {max(differences):.6g} |")

    print("\nPer-device peaks in OI-11, selected by magnitude across both cases")
    print("and all fingers. Each replay value uses the same case, corner and")
    print("measurement as its archived counterpart.\n")
    print("| Device | Terminal pair | Archive (V) | Replay (V) | Case / sentinel |")
    print("|---|---|---:|---:|---|")
    pairs = {
        "rsw": ("gs", "gb", "sb", "ds"),
        "cl": ("db", "ds"),
    }
    for role, (device, _) in driver.ROLE_LIMITS.items():
        for pair in pairs.get(role, ("gd", "db", "ds")):
            case, corner, recorded, replayed = peak(extrema, role, pair, abs)
            print(f"| {device} | {pair} | {recorded:.6g} | {replayed:.6g} | {case}/{corner} |")

    print("\nPeak forward junction biases. The forward polarity is positive")
    print("terminal-to-bulk voltage for PFETs and negative for NFETs.\n")
    print("| Device | Terminal pair | Archive (V) | Replay (V) | Case / sentinel |")
    print("|---|---|---:|---:|---|")
    for role, (device, _) in driver.ROLE_LIMITS.items():
        polarity = 1 if role in PFET_ROLES else -1
        for pair in ("db", "sb"):
            case, corner, recorded, replayed = peak(extrema, role, pair, lambda v: polarity * v)
            if polarity * recorded > 0:
                print(f"| {device} | {pair} | {recorded:+.6g} | {replayed:+.6g} | {case}/{corner} |")

    case, corner = ACCESS_RUN
    recorded = archive["results"][CASES[case]][corner]["measurements"]
    measured = measurements[f"{case}-{corner}"]
    print(f"\nSelected access-device maxima at `{case}/{corner}` at the recorded precision.\n")
    print("| Measurement | Terminal pair | Archive (V) | Replay (V) |")
    print("|---|---|---:|---:|")
    for key, pair in ACCESS_KEYS.items():
        if key not in recorded or key not in measured:
            raise SystemExit(f"{case}/{corner}: missing access-device measurement {key}")
        mismatch_count += measured[key] != recorded[key]
        print(f"| `{key}` | {pair} | {recorded[key]:.6g} | {measured[key]:.6g} |")
    if mismatch_count:
        raise SystemExit(f"{mismatch_count} OI-11 replay extrema differ from the archive")


def peak(extrema, role, pair, rank):
    prefixes = tuple(f"{prefix}{role}_{pair}_f" for prefix in LEG_EXTREMA)
    _, case, corner, _, recorded, replayed = max(
        (rank(recorded), case, corner, key, recorded, replayed)
        for (case, corner), readings in extrema.items()
        for key, (recorded, replayed) in readings.items()
        if key.startswith(prefixes)
    )
    return case, corner, recorded, replayed


if __name__ == "__main__":
    main()
