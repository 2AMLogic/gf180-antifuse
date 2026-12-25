#!/usr/bin/env python3
"""Every-MOS-device rating survey of the extracted `demo_analog` assembly (issue #957).

The #639 hookup benches probe the selected cell and the legs only. This survey
takes their external-supply deck (`benches.build_hookup_deck`), changes only the
program-rail bias and the assumed breakdown threshold, and adds a probe across
all six terminal pairs of every MOS instance in the extraction it simulates.
The antifuse capacitors are exempt (their breakdown is intended).

    rating_survey.py CASE [--corner C]

Runs ONE corner of one case locally with ngspice and prints a JSON summary; it
writes no record. `records/rating-survey.md` quotes its output. A multi-corner
matrix belongs on the batch fleet as a `klt sim` request.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

THIS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(THIS_DIR.parent))
from harness.modload import load_module  # noqa: E402

RUN = load_module(THIS_DIR / "run_experiment.py", "sim_dpi_runner")
M, DECKS = RUN.M, RUN.DECKS

RATINGS = {"nfet_06v0": M.LIMIT_6V, "pfet_06v0": M.LIMIT_6V, "nfet_03v3": M.LIMIT_3V3, "pfet_03v3": M.LIMIT_3V3}
OXIDE_PAIRS = ("gs", "gd", "gb")
MOS_COUNT = 100
VBD_FLOOR = 7.0  # sourced BVox floor, docs/breakdown-vbd-sources.md section 2

# The base deck whose bias is substituted: external VPP, `ride` selector drive.
BASE_BENCH = "ext_vpp9p6_ride_b1m_vbd9"
BASE_VPP = "VVPP_EXT vpp_src 0 DC 9.6000"
BASE_RIDE = "BVDDH vddh 0 V = 'v(vdd) + v(vpp_leg)*v(sh)'"

# name: (external VPP [V], VDDH_I drive, assumed V_bd [V], what it tests)
# VDDH_I drive: "ride" = VDD + VPP*pulse (ideal), "vdd" = VDD, a number = that DC level.
CASES = {
    "ext9p6_ride_vbd9": (9.6, "ride", 9.0, "working-contract VPP, boosted selector drive"),
    "ext7p6_ride_vbd7": (7.6, "ride", VBD_FLOOR, "reduced VPP at the sourced floor threshold, boosted drive"),
    "flat5p9_vbd7": (5.9, 5.9, VBD_FLOOR, "DC VPP and VDDH_I just inside 6 V, sourced floor threshold"),
    "flat5p0_vbd7": (5.0, 5.0, VBD_FLOOR, "DC VPP and VDDH_I backed off for coupling overshoot, sourced floor threshold"),
}


def join_cards(text: str) -> list[list[str]]:
    cards: list[str] = []
    for line in text.splitlines():
        if line.startswith("+") and cards:
            cards[-1] += " " + line[1:]
        else:
            cards.append(line)
    return [c.split() for c in cards if c.strip() and not c.startswith("*")]


def mos_devices(extraction: str) -> list[dict]:
    """Every MOS instance of the deck's extraction, terminals in card order d g s b."""
    out = []
    for w in join_cards(extraction):
        if w[0].startswith("X") and len(w) > 5 and w[5] in RATINGS:
            out.append({"name": w[0], "model": w[5], "pins": dict(zip("dgsb", w[1:5]))})
    return out


def probes(devices: list[dict]) -> tuple[list[str], dict[tuple[str, str], int]]:
    """Deck lines measuring every terminal pair once per distinct node pair."""
    index: dict[tuple[str, str], int] = {}
    lines: list[str] = []
    for dev in devices:
        for pair in M.DL.MOS_PAIRS:
            key = (dev["pins"][pair[0]].lower(), dev["pins"][pair[1]].lower())
            if key in index:
                continue
            i = index[key] = len(index)
            a, b = (f"v(xmda.{n})" if n not in ("0", "vsubs") else "0" for n in key)
            lines += [f"BS{i} ds{i} 0 V = '{a}-{b}'",
                      f".meas tran smx{i} MAX v(ds{i})",
                      f".meas tran smn{i} MIN v(ds{i})"]
    return lines, index


def _swap(deck: str, old: str, new: str) -> str:
    if deck.count(old) != 1:
        raise ValueError(f"Expected exactly one {old!r} in the base deck")
    return deck.replace(old, new)


def build_deck(case: str, corner: str, models_dir: str, extraction: str, nodes: dict,
               inc_dir: Path | None = None) -> str:
    vpp, drive, vbd, _why = CASES[case]
    deck = DECKS.build_deck(BASE_BENCH, corner, models_dir, nodes, inc_dir=inc_dir)
    deck = _swap(deck, BASE_VPP, f"VVPP_EXT vpp_src 0 DC {vpp:.4f}")
    deck = _swap(deck, f".param bd_ebd={M.VBD_TYP / M.C1_TOX:.6e}", f".param bd_ebd={vbd / M.C1_TOX:.6e}")
    if drive == "vdd":
        deck = _swap(deck, BASE_RIDE, "EVDDH vddh 0 vdd 0 1")
    elif drive != "ride":
        deck = _swap(deck, BASE_RIDE, f"VVDDH vddh 0 DC {drive:.4f}")
    lines, _index = probes(mos_devices(extraction))
    return _swap(deck, "\n.end\n", "\n" + "\n".join(lines) + "\n.end\n")


def extraction_and_nodes() -> tuple[str, dict]:
    extraction, nodes = M.DL.extracted_text((1, 1))
    found = len(mos_devices(extraction))
    if found != MOS_COUNT:
        raise ValueError(f"Expected {MOS_COUNT} MOS instances in the extraction, found {found}")
    return extraction, nodes


def device_role(name: str, nodes: dict) -> str:
    """Schematic role where the #634 binding knows it, else the extractor's instance name."""
    for role, cards in nodes["ROLES"].items():
        for card in cards:
            if "X" + card["name"].lstrip("MX") == name:
                return role
    return ""


def summarize(meas: dict[str, float], devices: list[dict]) -> dict:
    """Worst peak of every device and pair; a missing measurement is an error, never zero."""
    _lines, index = probes(devices)
    out = {}
    for dev in devices:
        peaks = {}
        for pair in M.DL.MOS_PAIRS:
            i = index[(dev["pins"][pair[0]].lower(), dev["pins"][pair[1]].lower())]
            peaks[pair] = round(max(abs(meas[f"smx{i}"]), abs(meas[f"smn{i}"])), 4)
        out[dev["name"]] = {"model": dev["model"], "rating_v": RATINGS[dev["model"]], "peaks_v": peaks}
    return out


def over_rating(devices: dict) -> list[tuple[float, str, str, float]]:
    """(excess, device, pair, peak) above the rating, worst first."""
    hits = [(round(v - d["rating_v"], 4), name, pair, v)
            for name, d in devices.items() for pair, v in d["peaks_v"].items() if v > d["rating_v"]]
    return sorted(hits, reverse=True)


def pdk_models() -> tuple:
    pdk = RUN.resolve_pdk()
    if pdk.variant != M.PDK_VARIANT:
        raise ValueError(f"The survey requires {M.PDK_VARIANT}, got {pdk.variant}")
    return pdk, str(pdk.design_ngspice.parent.resolve())


def probe_local(case: str, corner: str) -> dict:
    _pdk, models_dir = pdk_models()
    extraction, nodes = extraction_and_nodes()
    with tempfile.TemporaryDirectory(prefix="survey-probe-") as tmp:
        td = Path(tmp)
        DECKS.stage_inputs(td, extraction)
        cir, log = td / f"{case}.cir", td / f"{case}.log"
        cir.write_text(build_deck(case, corner, models_dir, extraction, nodes, inc_dir=td))
        subprocess.run(["ngspice", "-b", "-o", str(log), str(cir)], check=True, capture_output=True,
                       env=dict(os.environ, OMP_NUM_THREADS="1"))
        meas = M.parse_log(log.read_text())
    devices = summarize(meas, mos_devices(extraction))
    cell = {k: meas[k] for k in ("st_end", "vrdata_read", "vcn_mid", "vpl_mid", "vblg_mid")}
    tiers = {}
    for tier in (M.LIMIT_6V, M.LIMIT_3V3):
        members = {n: d for n, d in devices.items() if d["rating_v"] == tier}
        hits = over_rating(members)
        peak, name, pair = max((v, n, p) for n, d in members.items() for p, v in d["peaks_v"].items())
        tiers[f"{tier:g}"] = {
            "devices": len(members),
            "devices_over": len({h[1] for h in hits}),
            "oxide_pair_devices_over": len({h[1] for h in hits if h[2] in OXIDE_PAIRS}),
            "peak_v": peak, "peak_device": name, "peak_pair": pair, "peak_role": device_role(name, nodes),
        }
    return {"case": case, "corner": corner, "cell": cell, "tiers": tiers}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("case", choices=list(CASES))
    parser.add_argument("--corner", default="nominal", choices=list(M.SENTINELS))
    args = parser.parse_args(argv)
    print(json.dumps(probe_local(args.case, args.corner), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
