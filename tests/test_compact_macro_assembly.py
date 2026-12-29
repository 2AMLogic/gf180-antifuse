"""The assembled compact macro of issue #934: its committed records, and the stream itself.

The record tests need only the standard library. The stream tests need klayout and skip without it.
"""
import gzip
import hashlib
import importlib.util
import json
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
        sys.path.insert(0, str(BLOCK))
        modules = {}
        for name in ("generate", "connectivity", "check"):
            spec = importlib.util.spec_from_file_location(name, BLOCK / f"{name}.py")
            modules[name] = sys.modules.get(name)
            if modules[name] is None:
                modules[name] = importlib.util.module_from_spec(spec)
                sys.modules[name] = modules[name]
                spec.loader.exec_module(modules[name])
        cls.generate, cls.connectivity, cls.check = modules.values()

    def test_regeneration_is_byte_identical(self):
        for name, data in self.generate.build().items():
            committed = (gzip.decompress((BLOCK / f"{name}.gz").read_bytes()) if name.endswith(".gds")
                         else (BLOCK / name).read_bytes())
            self.assertEqual(data, committed, name)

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
