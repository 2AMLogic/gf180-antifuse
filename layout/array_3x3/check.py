# /// script
# dependencies = ["klayout==0.30.13", "klayout-tools==0.9.2"]
# ///
"""Verify the 3 x 3 demo array: physical connectivity and the LVS fault controls."""
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
LAYOUT = HERE.parent
sys.path.insert(0, str(LAYOUT / "array_core"))
from regions import I3  # noqa: E402
import check_matrix  # noqa: E402
import route_matrix  # noqa: E402

KLT = Path(sys.executable).with_name("klt")
TOP = "array_3x3"
REPORTS = ("lvs_report.json", "drc_report.json", "drc_native_report.json")
# Flattened populations of design/netlists/array_3x3.spice: eleven public
# nets, eighteen selector and line nets and fifteen leaf-internal nodes.
NETS, DEVICES, PINS, SELECTOR_CALLS = 44, 60, 11, 12
OPEN_NET = "CSEL_2"
SHORT_NETS = ("RSEL_0", "RSEL_1")


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


addressed = load("addressed_check", LAYOUT / "array_32x32" / "check.py")


def target(directory):
    """The 3 x 3 as the shared probe sees it: the Region I master is the
    generator's own output, and the controls cut CSEL_2 and bridge RSEL_0/1."""
    return addressed.Target(source=I3.source, top=TOP, selector_calls=SELECTOR_CALLS, public_pins=PINS,
                            cells_per_band={"I": 9}, region_cells={"I": I3.top},
                            region_directory=lambda band: directory,
                            open_net=OPEN_NET, short_nets=SHORT_NETS)


def lvs(gds, work, intact, fault=None):
    request = json.loads((HERE / "lvs_request.json").read_text())
    request["layout"]["file"] = str(gds)
    request["reference"]["netlist"] = str(HERE / "reference.spice")
    path = work / "check.json"
    path.write_text(json.dumps(request))
    run = subprocess.run([KLT, "lvs", path, "--format", "json"], capture_output=True, text=True)
    # An isolated pin leaves KLT's summary verdict at "match" (the 32 x 32
    # README records the same for the native deck); only the net count and
    # the pin pairing expose it.
    verdict = 3 if fault == "short" else 0
    if run.returncode != verdict:
        raise ValueError(f"LVS exit {run.returncode}: {run.stdout[:380]} {run.stderr}")
    report = json.loads(run.stdout)
    counts = report["counts"]
    pins = {(p["layout"], p["reference"]) for p in report["net_correspondence"] if p["pin"]}
    if intact:
        if report["status"] != "match" or report["error_count"] or any(
                set(counts[k].values()) != {n} for k, n in (("nets", NETS), ("devices", DEVICES), ("pins", PINS))):
            raise ValueError(f"Incomplete comparison: {counts}")
        ports = next(line.split()[2:] for line in I3.source.read_text().splitlines()
                     if line.startswith(".subckt " + TOP + " "))
        if pins != {(n, n) for n in ports}:
            raise ValueError("Public port name correspondence differs from the schematic")
    elif fault == "open":
        if (counts["nets"]["layout"] != NETS + 1 or counts["nets"]["reference"] != NETS
                or len(pins) != PINS or (OPEN_NET, None) not in pins):
            raise ValueError(f"LVS lost the isolated {OPEN_NET} pin: {counts} {sorted(pins)}")
    elif (report["status"] != "mismatch" or not report["error_count"]
          or counts["nets"]["layout"] != NETS - 1 or counts["nets"]["reference"] != NETS):
        raise ValueError(f"LVS failed to identify the physical short: {counts}")
    return counts


def region(work, masters):
    """Per-terminal matrix check and bit-line controls on the Region I master."""
    (masters / "lvs_request.json").write_text(json.dumps({
        "layout": {"file": I3.top + ".gds", "deck": "gf180mcu", "top": I3.top},
        "reference": {"netlist": "reference.spice", "top": I3.top, "form": "subckt-call", "deck": "gf180mcu"},
        "options": {"flatten_layout": True, "flatten_reference": True, "combine_devices": False}}))
    gds = masters / (I3.top + ".gds")
    work = work / "region"
    work.mkdir()
    print(f"Region I split populations: {dict(check_matrix.probe(I3, gds))}")
    print("Region I LVS:", check_matrix.lvs(I3, gds, work, True, masters))
    for kind in ("open", "short"):
        fault = work / f"{kind}.gds"
        check_matrix.fault_layout(I3, gds, kind, fault)
        check_matrix.probe(I3, fault, kind)
        print(f"Region I {kind} terminals verified. LVS:", check_matrix.lvs(I3, fault, work, False, masters))


def main():
    gds = HERE / (TOP + ".gds")
    digest = "sha256:" + hashlib.sha256(gds.read_bytes()).hexdigest()
    for name in REPORTS:
        if json.loads((HERE / name).read_text())["provenance"]["input"]["content_hash"] != digest:
            raise ValueError(f"{name} was produced from a different GDS")
    committed = json.loads((HERE / "lvs_report.json").read_text())
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        masters = work / "masters"
        masters.mkdir()
        route_matrix.draw(I3, masters)
        probe = target(masters)
        sites, count = addressed.probe(gds, target=probe)
        print(f"{PINS} pins, {SELECTOR_CALLS} selector macros, one 3 x 3 Region I, {count} distinct interface nets")
        counts = lvs(gds, work, True)
        if committed["status"] != "match" or committed["error_count"] or counts != committed["counts"]:
            raise ValueError("Committed LVS differs from the fresh comparison")
        print("Intact LVS:", counts)
        for kind in ("open", "short"):
            fault = work / f"{kind}.gds"
            addressed.fault_copy(gds, kind, sites, fault, probe)
            addressed.probe(fault, kind, target=probe)
            print(f"Physical {kind} control detected. LVS:", lvs(fault, work, False, kind))
        region(work, masters)


if __name__ == "__main__":
    main()
