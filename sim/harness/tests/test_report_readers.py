"""Targeted tests for the saved-report readers in sim/harness/report.py
(issues #849 and #964).

``read_report`` and ``report_paths`` were four byte-identical copies in the
experiment ``model.py`` files; they now live here once and every experiment
binds the shared functions under the same names. Pinned:

- ``read_report`` parses the plain and the gzipped form of a report to the
  same document, and reads a committed ``report.json.gz`` as stored;
- ``report_paths`` lists exactly a deck's ``report*.json`` / ``report*.json.gz``
  files, sorted -- never a sha256 sidecar, the request, the deck's SPICE body
  or a submit error -- and is ``[]`` for a deck directory that does not exist;
- every experiment that reads saved reports binds these functions rather than
  a private copy, so the storage form is changed in one place.

``load_deck_reports`` is likewise the one body behind the three deck
experiments' ``load_deck`` (sim/run3-test-path, sim/run3-pad-source-cell and
sim/breakdown-detect kept a copy each). Pinned on a stand-in result and row:

- which files are read (a deck's request suffixes only, plain over gzip, a
  backup ignored) and in what order; the job and rows each report yields;
- the deck status reduced over the reports, an unreadable report carried as an
  ``error`` job, and a saved submit error only when no report was found;
- the experiment's ``job_metadata`` hook sees each parsed report, and ``None``
  for a submit error;

and on the real models: each ``load_deck`` fills its own ``DeckResult``
through the shared body, the detector's extra job fields, and a Monte Carlo
deck's reports in suffix order.  Run:

    python3 -m unittest discover -s sim/harness/tests
"""

import gzip
import json
import sys
import tempfile
import unittest
from contextlib import contextmanager
from dataclasses import dataclass, field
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
#: The deck experiments behind sim/harness/deck_runner.py: (model, a deck of its plan, whether it
#: records more per job than the common fields).
DECK_MODELS = (
    ("sim/run3-test-path/model.py", "sim_rtp_model", "pad_leak", False),
    ("sim/run3-pad-source-cell/model.py", "sim_rps_model", "pad_end", False),
    ("sim/run3-pad-source-cell/model.py", "sim_rps_model", "pad_mc_end", False),
    ("sim/breakdown-detect/model.py", "sim_bd_model", "sig_bl", True),
)
COMMITTED_GZ = (REPO / "sim" / "programming-yield" / "corners" / "20261013-200244-7932822"
                / "readtab" / "report.json.gz")


@dataclass
class Unit:
    """A stand-in row: the corner id of one unit of a report."""
    corner_id: str


@dataclass
class Reading:
    """A stand-in deck result: the four fields ``load_deck_reports`` fills."""
    name: str
    status: str = "missing"
    jobs: list = field(default_factory=list)
    rows: list = field(default_factory=list)


def units_of(deck, report):
    """The stand-in decoder: one row per corner, in report order."""
    return [Unit(c["corner_id"]) for c in report["corners"]]


def fleet_report(status="pass", corner="typical/27C"):
    return {"status": status, "corners": [{"corner_id": corner, "status": "pass"}],
            "environment": {"remote": {"job_id": "job-1"}, "engine_version": "ngspice-44"}}


def gzipped(doc):
    return gzip.compress(json.dumps(doc).encode(), mtime=0)


@contextmanager
def staged(files):
    """A deck directory holding ``{name: text or bytes}``; none at all for ``None``."""
    with tempfile.TemporaryDirectory() as tmp:
        bdir = Path(tmp) / "probe"
        if files is not None:
            bdir.mkdir()
            for name, content in files.items():
                bdir.joinpath(name).write_bytes(content.encode() if isinstance(content, str) else content)
        yield bdir


PASS, PARTIAL = fleet_report(), fleet_report("pass_partial")
#: The job and the row a read of ``PASS`` yields, under the report's own file name.
JOB = {"status": "pass", "remote": {"job_id": "job-1"}, "error": None, "engine": "ngspice-44"}
UNIT = Unit("typical/27C")
ANY_ERROR = mock.ANY        # an unreadable job carries the reader's own exception text

#: (case, files under the deck directory, deck status, jobs, rows) of a single-request deck.
CASES = (
    ("no deck directory", None, "missing", [], []),
    ("staged without a report", {}, "missing", [], []),
    ("a submit error alone", {"submit-error.txt": "exit 1\n"}, "submit-error",
     [{"status": "submit-error", "remote": None, "error": "exit 1\n", "file": "submit-error.txt"}], []),
    ("a plain report", {"report.json": json.dumps(PASS)}, "pass", [{**JOB, "file": "report.json"}], [UNIT]),
    ("a gzipped report", {"report.json.gz": gzipped(PASS)}, "pass", [{**JOB, "file": "report.json.gz"}], [UNIT]),
    ("plain over gzip", {"report.json": json.dumps(PASS), "report.json.gz": b"garbage"}, "pass",
     [{**JOB, "file": "report.json"}], [UNIT]),
    ("an unreadable plain report", {"report.json": "{not json"}, "error",
     [{"status": "unreadable", "remote": None, "error": ANY_ERROR, "file": "report.json"}], []),
    ("an unreadable gzipped report", {"report.json.gz": b"not gzip"}, "error",
     [{"status": "unreadable", "remote": None, "error": ANY_ERROR, "file": "report.json.gz"}], []),
    ("an ignored backup beside the gzip", {"report_backup.json": "{not json", "report.json.gz": gzipped(PASS)},
     "pass", [{**JOB, "file": "report.json.gz"}], [UNIT]),
    ("a report beside a submit error", {"report.json": json.dumps(PASS), "submit-error.txt": "exit 1\n"}, "pass",
     [{**JOB, "file": "report.json"}], [UNIT]),
    ("a partial report", {"report.json": json.dumps(PARTIAL)}, "pass_partial",
     [{**JOB, "status": "pass_partial", "file": "report.json"}], [UNIT]),
    ("a failed report", {"report.json": json.dumps({**PASS, "status": "failed"})}, "failed",
     [{**JOB, "status": "failed", "file": "report.json"}], [UNIT]),
    ("a report without a status", {"report.json": json.dumps({"corners": PASS["corners"]})}, "error",
     [{"status": "?", "remote": None, "error": None, "file": "report.json", "engine": None}], [UNIT]),
    ("a report without an environment", {"report.json": json.dumps({"status": "pass", "corners": PASS["corners"]})},
     "pass", [{"status": "pass", "remote": None, "error": None, "file": "report.json", "engine": None}], [UNIT]),
)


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


class LoadDeckReports(unittest.TestCase):
    def load(self, files, res=None, **options):
        with staged(files) as bdir:
            return R.load_deck_reports(res or Reading("probe"), bdir, units_of, **options)

    def test_each_saved_state_of_a_deck(self):
        for case, files, status, jobs, rows in CASES:
            with self.subTest(case=case):
                res = self.load(files)
                self.assertEqual((res.status, res.jobs, res.rows), (status, jobs, rows))

    def test_an_unreadable_job_carries_the_reader_s_own_error_text(self):
        for files, name, text in (({"report.json": "not json"}, "report.json", "Expecting value"),
                                  ({"report.json.gz": b"not gzip"}, "report.json.gz", "Not a gzipped")):
            with self.subTest(files=list(files)):
                job, = self.load(files).jobs
                self.assertEqual((job["status"], job["remote"], job["file"]), ("unreadable", None, name))
                self.assertIn(text, job["error"])

    def test_fills_and_returns_the_result_it_was_given(self):
        res = Reading("probe")
        self.assertIs(self.load({"report.json": json.dumps(PASS)}, res=res), res)
        self.assertEqual((res.status, len(res.jobs), len(res.rows)), ("pass", 1, 1))

    def test_the_job_metadata_hook_sees_each_parsed_report_and_none_for_a_submit_error(self):
        doc = {**PASS, "diagnostics": [{"severity": "warning", "code": "nonconvergence"}]}
        seen = []

        def job_metadata(report):
            seen.append(report)
            return {"diagnostics": [] if report is None else [d["code"] for d in report["diagnostics"]],
                    "hash": (report or {}).get("hash")}

        res = self.load({"report.json": json.dumps(doc)}, job_metadata=job_metadata)
        self.assertEqual(res.jobs, [{**JOB, "file": "report.json", "diagnostics": ["nonconvergence"], "hash": None}])
        self.assertEqual(seen, [doc])
        seen.clear()
        res = self.load({"submit-error.txt": "exit 1\n"}, job_metadata=job_metadata)
        self.assertEqual(res.jobs, [{"status": "submit-error", "remote": None, "error": "exit 1\n",
                                    "file": "submit-error.txt", "diagnostics": [], "hash": None}])
        self.assertEqual(seen, [None])

    def test_a_split_deck_reads_one_report_per_suffix_in_name_order(self):
        files = {"report_typical.json": json.dumps(fleet_report(corner="typical/27C")),
                 "report_ff.json.gz": gzipped(fleet_report(corner="ff/27C")), "report_ss.json": "{not json",
                 "report_old.json": json.dumps(fleet_report(corner="old/27C")), "report.json": json.dumps(PASS)}
        res = self.load(files, suffixes=("_typical", "_ff", "_ss"))
        self.assertEqual([job["file"] for job in res.jobs], ["report_ff.json.gz", "report_ss.json", "report_typical.json"])
        self.assertEqual(res.rows, [Unit("ff/27C"), Unit("typical/27C")])
        self.assertEqual(res.status, "error")

    def test_the_deck_status_is_reduced_over_the_reports_in_order(self):
        for statuses, expected in ((("pass", "failed"), "failed"), (("failed", "pass"), "failed"),
                                   (("pass_partial", "pass"), "pass_partial"), (("pass", "pass_partial"), "pass"),
                                   (("error", "failed"), "failed"), (("pass", "pass"), "pass")):
            with self.subTest(statuses=statuses):
                files = {f"report{s}.json": json.dumps(fleet_report(status=st)) for s, st in zip(("_a", "_b"), statuses)}
                self.assertEqual(self.load(files, suffixes=("_a", "_b")).status, expected)


SUPPLY, VALUES = {"vdd": 3.3, "vpp": 9.5}, {"v_out": 1.5, "i_in": None}
FLAGS = ("warning:nonconvergence",)
#: The job a read of ``klt_report()`` yields under ``report.json``, without the detector's extra fields.
READ_JOB = {"status": "pass", "remote": {"job_id": "job-1"}, "error": None, "file": "report.json", "engine": "ngspice-44"}


def klt_report(corner="typical/27C"):
    """A klt report as the deck experiments' ``rows_of`` decode one: a unit with a diagnostic and two readings."""
    process, temp = corner.split("/")[0], 27
    unit = {"corner_id": corner, "process": process, "temperature_c": temp, "supply_v": SUPPLY, "status": "pass",
            "measurements": [{"name": "V_OUT", "value": 1.5}, {"name": "I_IN", "value": None}],
            "diagnostics": [{"severity": "warning", "code": "nonconvergence"}]}
    return {"status": "pass", "corners": [unit], "diagnostics": [{"severity": "info", "code": "decks_split"}],
            "environment": {"remote": {"job_id": "job-1"}, "engine_version": "ngspice-44", "netlist_sha256": "abc"}}


class DeckModelsLoadThroughTheSharedBody(unittest.TestCase):
    """Each real ``load_deck`` fills its own ``DeckResult`` through the shared body, with its own ``Row``."""

    def test_each_deck_experiment_loads_its_own_result(self):
        cases = (
            ("sim/run3-test-path/model.py", "sim_rtp_model", "pad_leak", {"report.json": json.dumps(klt_report())},
             [READ_JOB], lambda M: [M.Row("pad_leak", "typical/27C", "typical", 27.0, SUPPLY, "pass", VALUES, FLAGS)]),
            ("sim/run3-pad-source-cell/model.py", "sim_rps_model", "pad_end", {"report.json": json.dumps(klt_report())},
             [READ_JOB], lambda M: [M.Row("pad_end", "typical/27C", "typical", 27.0, SUPPLY, "pass", VALUES)]),
            ("sim/run3-pad-source-cell/model.py", "sim_rps_model", "pad_mc_end",
             {"report_ff.json.gz": gzipped(klt_report(corner="ff/27C/mc3")),
              "report_typical.json": json.dumps(klt_report(corner="typical/27C/mc0")),
              "report_old.json": json.dumps(klt_report(corner="old/27C"))},
             [{**READ_JOB, "file": "report_ff.json.gz"}, {**READ_JOB, "file": "report_typical.json"}],
             lambda M: [M.Row("pad_mc_end", "ff/27C/mc3", "ff", 27.0, SUPPLY, "pass", VALUES, 3),
                        M.Row("pad_mc_end", "typical/27C/mc0", "typical", 27.0, SUPPLY, "pass", VALUES, 0)]),
            ("sim/breakdown-detect/model.py", "sim_bd_model", "sig_bl", {"report.json": json.dumps(klt_report())},
             [{**READ_JOB, "netlist_sha256": "abc", "diagnostics": ["info:decks_split"]}],
             lambda M: [M.Row("sig_bl", "typical/27C", "typical", 27.0, SUPPLY, "pass", VALUES, FLAGS)]),
        )
        for rel, name, deck, files, jobs, rows in cases:
            with self.subTest(deck=deck), mock.patch.dict(sys.modules), staged(files) as bdir:
                M = load_module(REPO / rel, name)
                res = M.load_deck(deck, bdir)
                self.assertIs(type(res), M.DeckResult)
                self.assertEqual((res.name, res.status, res.jobs, res.rows), (deck, "pass", jobs, rows(M)))
                self.assertEqual(M.job_ids(res), ["job-1"])     # the distinct ids, in read order
                self.assertEqual(getattr(res, "unconverged", None), None if name == "sim_rps_model" else ["typical/27C"])

    def test_the_detector_jobs_carry_their_extra_fields_when_no_report_was_read(self):
        with mock.patch.dict(sys.modules):
            M = load_module(REPO / "sim/breakdown-detect/model.py", "sim_bd_model")
            with staged({"submit-error.txt": "exit 1\n"}) as bdir:
                res = M.load_deck("sig_bl", bdir)
                self.assertEqual((res.status, res.rows), ("submit-error", []))
                self.assertEqual(res.jobs, [{"status": "submit-error", "remote": None, "error": "exit 1\n",
                                            "file": "submit-error.txt", "engine": None, "diagnostics": []}])
            with staged({"report.json": "{not json"}) as bdir:
                res = M.load_deck("sig_bl", bdir)
                self.assertEqual((res.status, res.rows), ("error", []))
                self.assertEqual(res.jobs, [{"status": "unreadable", "remote": None, "error": ANY_ERROR,
                                            "file": "report.json"}])


class BoundByTheExperiments(unittest.TestCase):
    def test_every_experiment_binds_the_harness_readers(self):
        for rel, name, lists_decks in MODELS:
            with self.subTest(model=rel), mock.patch.dict(sys.modules):
                M = load_module(REPO / rel, name)
                self.assertIs(M.read_report, R.read_report)
                if lists_decks:
                    self.assertIs(M.report_paths, R.report_paths)

    def test_every_deck_experiment_builds_its_load_deck_on_the_shared_body(self):
        for rel, name, deck, metadata in DECK_MODELS:
            with self.subTest(model=rel, deck=deck), mock.patch.dict(sys.modules):
                M = load_module(REPO / rel, name)
                suffixes = next((getattr(d, "request_suffixes", ("",)) for d in M.plan() if d.name == deck), ("",))
                with mock.patch.object(R, "load_deck_reports", return_value="filled") as shared:
                    self.assertEqual(M.load_deck(deck, Path("nowhere")), "filled")
                res, bdir, rows_of = shared.call_args.args
                self.assertIs(type(res), M.DeckResult)
                self.assertEqual((res.name, res.status, res.jobs, res.rows), (deck, "missing", [], []))
                self.assertEqual(bdir, Path("nowhere"))
                self.assertIs(rows_of, M.rows_of)
                expected = {"job_metadata": M.job_metadata} if metadata else {}
                if any(hasattr(d, "request_suffixes") for d in M.plan()):
                    expected["suffixes"] = suffixes
                self.assertEqual(shared.call_args.kwargs, expected)


if __name__ == "__main__":
    unittest.main()
