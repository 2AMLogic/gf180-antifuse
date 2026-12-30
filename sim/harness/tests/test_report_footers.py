"""The stored-object footer and corner warning summary the compact macro
recorders share (issue #1005).

Uses only committed files: each published footer is re-rendered from its
committed manifest entries. No solver or artifact retrieval. Run:

    python3 -m unittest discover -s sim/harness/tests
"""

import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent
sys.path.insert(0, str(HERE.parent.parent))
from harness import report as R  # noqa: E402

FOOTER = "\n[Stored objects](../../../"


class StoredObjects(unittest.TestCase):
    def test_published_footers_rerender_byte_identical(self):
        seen = {}
        for bench in ("bias", "disturb", "read", "yield"):
            for record in sorted((REPO / "sim" / f"compact-macro-{bench}" / "records").glob("*.md")):
                text = record.read_bytes().decode()
                if FOOTER not in text:
                    continue
                published = text[text.index(FOOTER):]
                manifest = REPO / re.match(re.escape(FOOTER) + r"([^)]+)\)", published)[1]
                entries = json.loads(manifest.read_text())["entries"]
                with self.subTest(record=record.name):
                    self.assertEqual(R.stored_objects(manifest, REPO, entries), published)
                seen[bench] = seen.get(bench, 0) + 1
        # Records are append-only, so these counts can only grow.
        for bench, least in {"bias": 7, "disturb": 5, "read": 4, "yield": 1}.items():
            self.assertGreaterEqual(seen.get(bench, 0), least, bench)


def corner(process, status="pass", diagnostics=None):
    row = {"process": process, "temperature_c": 25, "supply_v": {"vdd": 3.3, "vamp": 8.5}, "status": status}
    if diagnostics is not None:
        row["diagnostics"] = diagnostics
    return row


def summary(*rows):
    return R.corner_diagnostics({"corners": list(rows)})


class CornerDiagnostics(unittest.TestCase):
    KEY = ("tt", 25, 3.3, 8.5)

    def test_passed_corner_with_a_warning(self):
        found = summary(corner("tt", diagnostics=[{"code": "gmin", "severity": "warning"}]))
        self.assertEqual(found, {self.KEY: ["gmin (warning)"]})

    def test_failed_corner_without_diagnostics_reports_its_status(self):
        for status in ("fail", "pass_partial", "error"):
            for diagnostics in (None, []):
                with self.subTest(status=status, diagnostics=diagnostics):
                    self.assertEqual(summary(corner("tt", status, diagnostics)), {self.KEY: [status]})

    def test_informational_only(self):
        info = [{"code": "note", "severity": "info"}]
        self.assertEqual(summary(corner("tt", diagnostics=info)), {})
        self.assertEqual(summary(corner("tt", "fail", info)), {self.KEY: ["fail"]})

    def test_mixed_severities_keep_order_and_drop_the_rest(self):
        found = summary(corner("tt", "fail", [{"code": "b", "severity": "error"},
                                              {"code": "note", "severity": "info"},
                                              {"code": "a", "severity": "warning"}]))
        self.assertEqual(found, {self.KEY: ["b (error)", "a (warning)"]})

    def test_missing_code(self):
        found = summary(corner("tt", diagnostics=[{"severity": "error"}]))
        self.assertEqual(found, {self.KEY: ["None (error)"]})


if __name__ == "__main__":
    unittest.main()
