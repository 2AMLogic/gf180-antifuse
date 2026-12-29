"""The assembled compact macro of issue #934: its committed records, and the stream itself.

The record tests need only the standard library. The stream tests need klayout and skip without it.
"""
import gzip
import hashlib
import importlib
import json
import re
import sys
import unittest
from pathlib import Path

try:
    import klayout.db as db
except ImportError:
    db = None

BLOCK = Path(__file__).resolve().parents[1] / "layout" / "compact_macro"
GDS = BLOCK / "compact_macro.gds.gz"


def load(name):
    return json.loads((BLOCK / name).read_text())


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Records(unittest.TestCase):
    def setUp(self):
        self.stream = gzip.decompress(GDS.read_bytes())

    def test_every_record_is_of_the_delivered_stream(self):
        compressed = sha(GDS.read_bytes())
        self.assertEqual(load("connectivity.json")["gds_sha256"], sha(self.stream))
        self.assertEqual(load("views.json")["gds_sha256"], sha(self.stream))
        self.assertEqual(load("drc/drc.json")["input_sha256"], compressed)

    def test_manifest_digests(self):
        for name, digest in load("macro_manifest.json")["views_sha256"].items():
            data = self.stream if name.startswith("compact_macro.gds.gz") else (BLOCK / name).read_bytes()
            self.assertEqual(sha(data), digest, name)

    def test_drc_leaves_only_pcell_markers(self):
        record = load("drc/drc.json")
        self.assertEqual(record["drawn_rule_counts"], {})
        self.assertEqual(record["die_level_rule_counts"], {})
        # Not clean: these are inside the PDK PCell, and nothing is waived.
        self.assertEqual(record["total_markers"], sum(record["pcell_rule_counts"].values()))
        self.assertEqual(record["total_markers"], 36)

    def test_connectivity(self):
        record = load("connectivity.json")
        self.assertEqual(record["connections"], {"WL": 512, "PL": 512, "BL": 176, "VB_rings_to_VSS": 512})
        self.assertEqual(sorted(record["controls_refused"]), ["no-vb-strap", "open", "short"])


@unittest.skipIf(db is None, "klayout is not installed")
class Stream(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Other blocks have modules of the same names, and another test in this process may have
        # loaded one: set those aside while this block's are imported, then put them back.
        names = ("generate", "connectivity", "check", "fill", "interface")
        aside = {name: sys.modules.pop(name) for name in names if name in sys.modules}
        path = list(sys.path)
        sys.path.insert(0, str(BLOCK))
        try:
            cls.generate, cls.connectivity, cls.check = map(importlib.import_module, names[:3])
        finally:
            sys.path[:] = path
            for name in names:
                sys.modules.pop(name, None)
            sys.modules.update(aside)

    def test_regeneration_is_byte_identical(self):
        for name, data in self.generate.build().items():
            committed = (gzip.decompress((BLOCK / f"{name}.gz").read_bytes()) if name.endswith(".gds")
                         else (BLOCK / name).read_bytes())
            self.assertEqual(data, committed, name)

    def test_delivered_stream_is_connected(self):
        record = load("connectivity.json")
        del record["controls_refused"]
        self.assertEqual(self.connectivity.measure(GDS), record)

    def test_lef_edits_that_open_routing_are_refused(self):
        lef = (BLOCK / "compact_macro.lef").read_text()
        manifest = load("macro_manifest.json")
        layout = self.connectivity.read(GDS)

        def pin_rect_line(name):
            body = lef.split(f"  PIN {name}\n", 1)[1].split(f"  END {name}\n", 1)[0]
            return next(line for line in body.splitlines(True) if line.lstrip().startswith("RECT "))

        first, second = pin_rect_line("A[0]"), pin_rect_line("A[1]")
        head, obstruction = lef.split("\n  OBS\n", 1)
        start = obstruction.index("    LAYER Metal1 ;")
        end = obstruction.index("    LAYER Metal2 ;")
        edits = {
            "A[0]: the LEF pin is not one port": lef.replace(first, first + second, 1),
            "does not cover all routing layers": f"{head}\n  OBS\n{obstruction[:start]}{obstruction[end:]}",
        }
        for message, edited in edits.items():
            self.assertNotEqual(edited, lef)
            with self.assertRaisesRegex(ValueError, re.escape(message)):
                self.check.check_stream(layout.dup(), edited, manifest)

    def test_views(self):
        self.assertEqual(self.check.measure(), load("views.json"))

    def test_damaged_streams_are_refused(self):
        origin = self.connectivity.manifest_origin()
        for control, message in load("connectivity.json")["controls_refused"].items():
            layout = self.connectivity.read(GDS)
            self.connectivity.damage(layout, control, origin)
            with self.assertRaises(ValueError, msg=control) as caught:
                self.connectivity.check(layout, origin, self.connectivity.external_pins(layout))
            self.assertEqual(str(caught.exception), message)


if __name__ == "__main__":
    unittest.main()
