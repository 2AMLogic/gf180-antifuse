"""Targeted tests for the saved-report readers in sim/harness/report.py
(issue #849).

``read_report`` and ``report_paths`` were four byte-identical copies in the
experiment ``model.py`` files; they now live here once and every experiment
binds the shared functions under the same names. Pinned:

- ``read_report`` parses the plain and the gzipped form of a report to the
  same document, and reads a committed ``report.json.gz`` as stored;
- ``report_paths`` lists exactly a deck's ``report*.json`` / ``report*.json.gz``
  files, sorted -- never a sha256 sidecar, the request, the deck's SPICE body
  or a submit error -- and is ``[]`` for a deck directory that does not exist;
- every experiment that reads saved reports binds these functions rather than
  a private copy, so the storage form is changed in one place.  Run:

    python3 -m unittest discover -s sim/harness/tests
"""

import gzip
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent.parent
sys.path.insert(0, str(HERE.parent.parent))
from harness import report as R  # noqa: E402
from harness.modload import load_module  # noqa: E402

MODELS = (
    ("sim/breakdown-detect/model.py", "sim_bd_model", True),
    ("sim/programming-yield/model.py", "sim_py_model", False),
    ("sim/run3-pad-source-cell/model.py", "sim_rps_model", True),
    ("sim/run3-test-path/model.py", "sim_rtp_model", True),
)
COMMITTED_GZ = (REPO / "sim" / "programming-yield" / "corners" / "20261013-200244-7932822"
                / "readtab" / "report.json.gz")


class ReadReport(unittest.TestCase):
    def test_plain_and_gzipped_forms_parse_to_the_same_document(self):
        doc = {"status": "pass", "corners": [{"corner_id": "c1", "status": "pass",
                                              "measurements": [{"name": "V_OUT", "value": 1.5}]}]}
        with tempfile.TemporaryDirectory() as tmp:
            plain, zipped = Path(tmp) / "report.json", Path(tmp) / "report.json.gz"
            plain.write_text(json.dumps(doc, indent=2) + "\n")
            zipped.write_bytes(gzip.compress(plain.read_bytes()))
            self.assertEqual(R.read_report(plain), doc)
            self.assertEqual(R.read_report(zipped), doc)

    def test_reads_a_committed_gzipped_report_as_stored(self):
        report = R.read_report(COMMITTED_GZ)
        self.assertEqual(report, json.loads(gzip.decompress(COMMITTED_GZ.read_bytes())))
        self.assertEqual(report["status"], "pass")
        self.assertEqual(len(report["corners"]), 3)


class ReportPaths(unittest.TestCase):
    def test_lists_a_decks_reports_sorted_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as tmp:
            deck = Path(tmp) / "sig_bl"
            deck.mkdir()
            for name in ("report.json", "report.json.sha256", "request.json", "submit-error.txt", "body.spice",
                         "report-mc.json.gz", "report-mc.json.gz.sha256"):
                (deck / name).write_text("{}")
            self.assertEqual([p.name for p in R.report_paths(deck)], ["report-mc.json.gz", "report.json"])

    def test_a_committed_read_table_directory_yields_its_report_alone(self):
        self.assertEqual(R.report_paths(COMMITTED_GZ.parent), [COMMITTED_GZ])

    def test_a_missing_deck_directory_lists_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(R.report_paths(Path(tmp) / "never-staged"), [])


class BoundByTheExperiments(unittest.TestCase):
    def test_every_experiment_binds_the_harness_readers(self):
        for rel, name, lists_decks in MODELS:
            with self.subTest(model=rel), mock.patch.dict(sys.modules):
                M = load_module(REPO / rel, name)
                self.assertIs(M.read_report, R.read_report)
                if lists_decks:
                    self.assertIs(M.report_paths, R.report_paths)


if __name__ == "__main__":
    unittest.main()
