# /// script
# requires-python = ">=3.10"
# ///
"""Run the released KLT LVS deck on the compact array and keep each report.

Five compares of the committed stream against the committed reference:

``combined``
    the request in this directory, parallel fingers combined;
``separate``
    the same request with parallel fingers kept separate, as in the recorded
    run in ``evidence.json``;
``two_finger_control``
    fingers separate against a reference whose 6 V pass gate is drawn as two
    fingers, the way the compact selectors draw it;
``fix_commit``
    the combined request on a build of klayout-tools at the commit that
    connects a deep-N-well PMOS body through its native tap
    (klayout-tools#8896), which no release carried when this was written;
``release_0_10_0``
    the combined request on the released 0.10.0, whose combining step can fail
    on this stream (see ``run_lvs``).

Each case writes a gzip-compressed report under the output directory. The
mismatch exit status of ``klt lvs`` is expected and is not an error here. A
run whose device combining fails inside KLayout is reported as an error and
keeps no report. Nothing is asserted; ``evidence.json`` records the counts.
"""

import argparse
import gzip
import json
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ARRAY = HERE.parent
FIX_COMMIT = "08a0865f98bee61a4f7b6f7d022f07c8ddbc8e71"
KLT = ["uvx", "--from", "klayout-tools==0.9.2", "klt"]
KLT_FIX = [
    "uvx",
    "--from",
    f"klayout-tools @ git+https://github.com/2AMLogic/klayout-tools@{FIX_COMMIT}",
    "klt",
]
KLT_RELEASE = ["uvx", "--from", "klayout-tools==0.10.0", "klt"]
ACCEPTED_EXIT = (0, 3, 4)
REPORTS = {
    "combined": "curated-lvs.json.gz",
    "separate": "curated-lvs-separate.json.gz",
    "two_finger_control": "curated-lvs-two-finger-control.json.gz",
    "fix_commit": f"curated-lvs-fix-{FIX_COMMIT[:8]}.json.gz",
    "release_0_10_0": "curated-lvs-0.10.0.json.gz",
}
BUILDS = {"fix_commit": KLT_FIX, "release_0_10_0": KLT_RELEASE}

ONE_FINGER = (
    ".subckt pg_n06 A G B VB\nXM1 A G B VB nfet_06v0 L=0.7u W=20u nf=1 m=1\n.ends\n"
)
TWO_FINGER = (
    ".subckt pg_n06 A G B VB\n"
    "XM1 A G B VB nfet_06v0 L=0.7u W=10u nf=1 m=1\n"
    "XM2 A G B VB nfet_06v0 L=0.7u W=10u nf=1 m=1\n"
    ".ends\n"
)


def two_finger_reference(source):
    """The committed reference with each 6 V pass gate drawn as two 10 µm fingers."""
    if source.count(ONE_FINGER) != 1:
        raise ValueError("the single-device pg_n06 subcircuit is not in the reference")
    return source.replace(ONE_FINGER, TWO_FINGER)


def run_lvs(request, output, klt=KLT):
    """Run ``klt lvs`` on one request and return the report it wrote.

    ``klt`` runs in ``HERE``, so both paths are made absolute against the
    caller's working directory first.
    """
    request = Path(request).resolve()
    output = Path(output).resolve()
    completed = subprocess.run(
        [
            *klt,
            "lvs",
            str(request),
            "--format",
            "json",
            "--no-progress",
            "-o",
            str(output),
        ],
        cwd=HERE,
        capture_output=True,
        text=True,
    )
    if completed.returncode not in ACCEPTED_EXIT:
        raise SystemExit(f"klt lvs exited {completed.returncode}:\n{completed.stderr}")
    with gzip.open(output, "rt") as stream:
        report = json.load(stream)
    if report["category_counts"].get("device.combine_incomplete"):
        output.unlink()
        raise SystemExit(
            "KLayout's device combining failed in this process (device.combine_incomplete, "
            "klayout-tools#1185) and no report was kept; run the case again"
        )
    return report


def request_for(case, work):
    """Write the request of one case that does not use the committed request."""
    request = json.loads((HERE / "lvs_request.json").read_text())
    request["layout"]["file"] = str(ARRAY / "array_32x32.gds")
    request["reference"]["netlist"] = str(ARRAY / "reference.spice")
    request["options"]["combine_devices"] = False
    if case == "two_finger_control":
        reference = Path(work) / "reference.spice"
        reference.write_text(
            two_finger_reference((ARRAY / "reference.spice").read_text())
        )
        request["reference"]["netlist"] = str(reference)
    path = Path(work) / f"{case}.json"
    path.write_text(json.dumps(request))
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--case", action="append", choices=sorted(REPORTS), required=True
    )
    parser.add_argument("--output", type=Path, default=HERE)
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as work:
        for case in args.case:
            if case in BUILDS or case == "combined":
                request = HERE / "lvs_request.json"
            else:
                request = request_for(case, work)
            output = args.output / REPORTS[case]
            report = run_lvs(request, output, BUILDS.get(case, KLT))
            counts = report["counts"]
            print(
                f"{case}: {report['status']}; devices "
                f"{counts['devices']['layout']}/{counts['devices']['reference']}/"
                f"{counts['devices']['matched']}, nets {counts['nets']['layout']}/"
                f"{counts['nets']['reference']}/{counts['nets']['matched']}; "
                f"{args.output / REPORTS[case]}"
            )


if __name__ == "__main__":
    main()
