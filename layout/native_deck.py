"""Shared helpers for the scripts that run the GF180 native decks and keep their evidence.

layout/array_32x32/replay.py, both native_lvs.py runners and the guard-spacing
sweep (sweep.py, mechanism.py, check.py) each carried a private copy of these
until issue #663: ``read_xref`` decides ``strict_match`` for both native-LVS
control sets, ``scrub`` keeps the host's PDK root out of the committed records,
and ``digest``, ``run`` and the gzip-JSON pair serve the records themselves.
One implementation means the next change - a KLayout bump that reshapes the
cross-reference pairs, a deck path the scrub rule misses - lands once, the
same ruling rtl/scrub_report_paths.py (#285) and layout/bitcell_gen.py (#280)
established for their subtrees.

Only ``read_xref`` needs KLayout, and it imports ``klayout.db`` itself: the
scripts with no KLayout dependency import the rest as they are. Import this
module by putting ``layout/`` on ``sys.path`` from the script that uses it.
"""
from collections import Counter
import gzip
from hashlib import sha256
import json
import re
import subprocess


def digest(path):
    """sha256 hex digest of a file given as a path or a string."""
    with open(path, "rb") as stream:
        return sha256(stream.read()).hexdigest()


def load_gzip_json(path):
    with gzip.open(path, "rt") as stream:
        return json.load(stream)


def write_gzip_json(path, data):
    with gzip.open(path, "wt") as stream:
        json.dump(data, stream)


def scrub(value):
    """Drop the host's PDK root from deck paths, as the archived reports do."""
    if isinstance(value, str):
        return re.sub(r"^/.*/(?=gf180mcuD/)", "", value)
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items()}
    return value


def run(command, **kwargs):
    """Run command and return its stdout; a non-zero exit raises with the tail of stderr."""
    result = subprocess.run(command, capture_output=True, text=True, **kwargs)
    if result.returncode:
        raise RuntimeError(f"{command[0]} failed ({result.returncode}):\n{result.stderr[-4000:]}")
    return result.stdout


def read_xref(path):
    """The verdict of the one flattened circuit pair in a KLayout cross-reference database."""
    import klayout.db as db

    database = db.LayoutVsSchematic()
    database.read(str(path))
    xref = database.xref()
    pairs = list(xref.each_circuit_pair())
    if len(pairs) != 1:
        raise ValueError("Expected exactly one flattened circuit pair")
    circuit = pairs[0]
    counts = {}
    devices = Counter()
    for category in ("device", "net", "pin"):
        statuses = Counter()
        for pair in getattr(xref, "each_" + category + "_pair")(circuit):
            status = str(pair.status())
            statuses[status] += 1
            if category == "device" and pair.first():
                devices[pair.first().device_class().name] += 1
        counts[category] = dict(sorted(statuses.items()))
    missing = []
    for pair in xref.each_pin_pair(circuit):
        left = pair.first().name() if pair.first() else None
        right = pair.second().name() if pair.second() else None
        if left != right:
            missing.append([left, right])
    return {"circuit": str(circuit.status()), "pin_name_differences": missing,
            "strict_match": str(circuit.status()) == "Match" and not missing, "pairs": counts,
            "layout_devices": dict(sorted(devices.items()))}
