"""Offline checks of sim/demo-pump-integration/rating_survey.py (#957)."""
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "sim"))
from harness.modload import load_module  # noqa: E402

S = load_module(REPO / "sim/demo-pump-integration/rating_survey.py", "sim_dpi_survey")


@pytest.fixture(scope="module")
def extracted():
    return S.extraction_and_nodes()


def test_every_mos_instance_of_the_extraction_is_probed(extracted):
    extraction, _nodes = extracted
    devices = S.mos_devices(extraction)
    raw = (REPO / "layout/demo_analog/pex/extracted.spice").read_text()
    assert len(devices) == len(re.findall(r" [np]fet_0[36]v[03] ", raw.replace("\n+", " "))) == S.MOS_COUNT
    lines, index = S.probes(devices)
    for dev in devices:
        for pair in S.M.DL.MOS_PAIRS:
            assert (dev["pins"][pair[0]].lower(), dev["pins"][pair[1]].lower()) in index
    assert sum(line.startswith(".meas") for line in lines) == 2 * len(index)


@pytest.mark.parametrize("case", list(S.CASES))
def test_deck_applies_only_the_case_bias(extracted, case):
    extraction, nodes = extracted
    vpp, drive, vbd, _why = S.CASES[case]
    deck = S.build_deck(case, "nominal", "models", extraction, nodes)
    assert f"VVPP_EXT vpp_src 0 DC {vpp:.4f}" in deck
    assert f".param bd_ebd={vbd / S.M.C1_TOX:.6e}" in deck
    expected = {"ride": "BVDDH vddh", "vdd": "EVDDH vddh"}.get(drive, "VVDDH vddh 0 DC")
    assert [line for line in deck.splitlines() if " vddh 0 " in line][0].startswith(expected)
    assert "charge_pump_hv" not in deck


def test_a_missing_measurement_is_an_error(extracted):
    devices = S.mos_devices(extracted[0])
    with pytest.raises(KeyError):
        S.summarize({}, devices)


def test_over_rating_grades_each_device_against_its_own_class():
    devices = {"a": {"rating_v": 6.0, "peaks_v": {"ds": 6.5}}, "b": {"rating_v": 3.3, "peaks_v": {"gs": 3.2}}}
    assert S.over_rating(devices) == [(0.5, "a", "ds", 6.5)]
