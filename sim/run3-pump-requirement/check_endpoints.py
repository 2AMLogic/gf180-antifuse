"""Reproduce the C1 pump endpoint record. CSV on stdout; requires ngspice."""
import csv
import itertools
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
from harness.pdk import resolve_pdk

SNAPSHOT = HERE / "netlist-snapshots" / "20261202-194750-cf2ff73.spice"
CELL = ROOT / "design" / "breakdown" / "cell_candidates_bd.spice"

# Endpoint cases use maximum ballast. Hold cases force a 1 ohm filament
# and minimum ballast, retaining the access MOS and 10 uA leakage allowance.
CASES = (
    ("median", 9.50, 0.5, 3.3, 10610, 75, 0),
    ("upper", 9.65, 0.999, 3.3, 10610, 75, 0),
    ("upper_100ff", 9.65, 0.999, 3.3, 10610, 100, 0),
    ("control", 9.50, 0.999, 3.3, 10610, 75, 0),
    ("hold", 9.85, 0.5, 3.3, 5476, 100, 1),
    ("higher_wl", 9.85, 0.5, 5.0, 5476, 100, 1),
)


def main():
    pdk = resolve_pdk()
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("mos", "moscap", "temp_c", "wcap_um", "case", "state", "supply_a"))
    corners = (("typical", "typical"), ("ff", "ff"), ("ss", "ss"), ("fs", "ff"), ("sf", "ss"))
    with tempfile.TemporaryDirectory() as scratch:
        deck = Path(scratch) / "corner.spice"
        for (mos, cap), temp, width, case in itertools.product(corners, (-40, 27, 125), (1, 2), CASES):
            name, pin, quant, wl, rb, cap_ff, formed = case
            deck.write_text(f"""C1 selected-cell endpoint
.include "{pdk.design_ngspice}"
.lib "{pdk.sm141064}" {mos}
.lib "{pdk.sm141064}" moscap_{cap}
.include "{CELL}"
.temp {temp}
.param wc={width}u vpin={pin} quant={quant} vwl={wl} rb={rb} cp={cap_ff}f ileak=10u formed={formed}
.param bd_rf_med={1 if formed else 10000}
.include "{SNAPSHOT}"
.end
""")
            result = subprocess.run(["ngspice", "-b", str(deck)], capture_output=True,
                                    text=True, timeout=30)
            values = dict(re.findall(r"^(state|supply_a)\s+=\s+(\S+)", result.stdout, re.M))
            if result.returncode or set(values) != {"state", "supply_a"}:
                raise RuntimeError(f"{mos}/{cap}/{temp}/{width}/{name}: {result.stderr[-800:]}")
            writer.writerow((mos, cap, temp, width, name, values["state"], values["supply_a"]))


if __name__ == "__main__":
    main()
