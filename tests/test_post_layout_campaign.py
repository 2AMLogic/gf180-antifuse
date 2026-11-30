"""Post-layout probe (issue #447): extraction gate, bound-point check, replay.

No simulator and no fleet; operates on the committed reports and scratch copies.

Issue #625 split ``run_post_layout_campaign.py`` into model.py + render.py
behind a ``__getattr__`` / ``__dir__`` facade (the split the other ``sim/``
runners already have). Every module under ``klt/post-layout/`` is loaded by
path through ``harness.modload`` with only ``sim/`` on ``sys.path`` -- no
``post-layout/`` or ``klt/`` injection -- so the file itself is the proof that
``python3 -I`` needs neither. The FacadeParity, MetricRow and
CommittedRunRegression classes pin the split: every public sibling name
resolves through the facade, the helpers are the shared ones rather than
restated copies, and ``collect`` / ``render_readme`` reproduce the committed
``summary.json`` and ``README.md`` byte-for-byte, offline.

Stdlib unittest (``tests/`` is discovered by ``npm run check:ci``).
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import shutil
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SIM = REPO / "sim"
PL = SIM / "cell-device-characterization" / "klt" / "post-layout"
sys.path.insert(0, str(SIM))
from harness import klt as K  # noqa: E402
from harness import numfmt as NF  # noqa: E402
from harness import report as R  # noqa: E402
from harness.modload import load_module  # noqa: E402

RUN = PL / "runs" / "20261126-073123-ce107ea"
XC = load_module(PL / "extraction_check.py", "extraction_check")
check_extraction, signed_connectivity = XC.check_extraction, XC.signed_connectivity
C = load_module(PL / "run_post_layout_campaign.py", "run_post_layout_campaign")

#: The committed README's "Timestamp" bullet (post-layout/README.md): with it,
#: render_readme is deterministic and the committed README is the golden.
README_TIMESTAMP = "2026-11-26T07:31:29Z"
NO_REPORT = "no report (submit failed; see submit-errors.txt)"


class ExtractionGate(unittest.TestCase):
    def _scratch(self, candidate=1):
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t)
        cell = Path("layout") / f"cell_candidate{candidate}"
        shutil.copytree(REPO / cell, t / cell)
        return t

    def _write_rehashed_extraction(self, pex, text):
        netlist = pex / "extracted.spice"
        netlist.write_text(text)
        report = pex / "pex_report.json"
        data = json.loads(report.read_text())
        data["extraction"]["netlist_sha256"] = hashlib.sha256(netlist.read_bytes()).hexdigest()
        report.write_text(json.dumps(data))

    def test_committed_extractions_usable(self):
        for cell in sorted((REPO / "layout").glob("cell_candidate*")):
            with self.subTest(cell=cell.name):
                self.assertEqual(check_extraction(REPO, cell.name.removeprefix("cell_candidate")), [])

    def test_swapped_capacitor_fails_even_with_new_report_hash(self):
        t = self._scratch()
        d = t / "layout/cell_candidate1/pex"
        netlist = d / "extracted.spice"
        lines = netlist.read_text().splitlines(keepends=True)
        idx = next(i for i, line in enumerate(lines) if line.startswith("X") and " cap_" in line)
        words = lines[idx].split()
        words[1], words[2] = words[2], words[1]
        lines[idx] = " ".join(words) + "\n"
        self._write_rehashed_extraction(d, "".join(lines))
        self.assertIn("capacitor body plate", " ".join(check_extraction(t, 1)))

    def test_shorted_public_ports_fail_even_with_new_report_hash(self):
        for candidate, a, b, finding in (
            (1, "PL", "BL", "capacitor body plate"),
            (2, "PL", "WL", "capacitor body plate"),
            (3, "PL", "VB", "capacitor body plate"),
            ("2_fallback", "BL", "VB", "capacitor body plate"),
            (1, "WL", "VB", "access pin"),
        ):
            with self.subTest(candidate=candidate, ports=(a, b)):
                t = self._scratch(candidate)
                pex = t / "layout" / f"cell_candidate{candidate}" / "pex"
                netlist = (pex / "extracted.spice").read_text()
                start, end = netlist.rsplit(".ENDS", 1)
                self._write_rehashed_extraction(pex, f"{start}Rshort {a} {b} 1m\n.ENDS{end}")
                self.assertIn(finding, " ".join(check_extraction(t, candidate)))

    def test_shorted_private_probe_gates_fail(self):
        d = REPO / "layout/cell_candidate2_fallback"
        result = signed_connectivity((d / "lvs_reference.spice").read_text(),
                                     (d / "pex/extracted.spice").read_text() + "Rshort PL_GMIN PL_G2X 1\n")
        self.assertIn("private gate", " ".join(result))

    def test_stale_gds_and_unbiased_flagged(self):
        t = self._scratch()
        g = t / "layout/cell_candidate1/cell_candidate1.gds"
        g.write_bytes(g.read_bytes() + b"\0")
        rp = t / "layout/cell_candidate1/pex/pex_report.json"
        d = json.loads(rp.read_text())
        d["body_bias"]["status"] = "unbiased"
        rp.write_text(json.dumps(d))
        f = " ".join(check_extraction(t, 1))
        self.assertIn("stale GDS", f)
        self.assertIn("unbiased", f)

    def test_missing_report_flagged(self):
        t = self._scratch()
        (t / "layout/cell_candidate1/pex/pex_report.json").unlink()
        self.assertIn("missing PEX report", check_extraction(t, 1)[0])

    def test_hash_helpers_bare_a_pinned_digest(self):
        digest = hashlib.sha256((PL / "README.md").read_bytes()).hexdigest()
        self.assertEqual(XC.sha256_hex(PL / "README.md"), digest)
        self.assertEqual(XC.bare_sha256("sha256:" + digest), digest)
        self.assertEqual(XC.bare_sha256(digest), digest)
        self.assertEqual(XC.bare_sha256(""), "")
        self.assertIsNone(XC.bare_sha256(None))
        self.assertIs(XC._sha, XC.sha256_hex)
        self.assertIs(XC._bare, XC.bare_sha256)


def _scratch_run(case: unittest.TestCase) -> Path:
    """A disposable copy of the committed run, removed with `case`."""
    t = Path(tempfile.mkdtemp())
    case.addCleanup(shutil.rmtree, t)
    shutil.copytree(RUN, t / "run")
    return t / "run"


class BoundPoints(unittest.TestCase):
    def _run(self):
        return _scratch_run(self)

    def test_missing_worst_point_suppresses_value(self):
        rd = self._run()
        p = rd / "c1_schematic/ioff/report.json"
        d = json.loads(p.read_text())
        d["corners"] = [c for c in d["corners"] if c["supply_v"]["vwl"] != 0.3]
        p.write_text(json.dumps(d))
        v, _, err = C.leg_ioff_worst(rd, 1, "schematic")
        self.assertIsNone(v)
        self.assertIn("bound points mismatch", err)

    def test_wrong_temperature_suppresses_ron(self):
        rd = self._run()
        p = rd / "c1_extracted/ron/report.json"
        d = json.loads(p.read_text())
        d["corners"][0]["temperature_c"] = 25
        p.write_text(json.dumps(d))
        r, _, _, err = C.leg_ron(rd, 1, "extracted")
        self.assertIsNone(r)
        self.assertIn("bound points mismatch", err)

    def test_missing_report_is_the_shared_preflight_for_both_metrics(self):
        rd = self._run()
        for w in ("ioff", "ron"):
            (rd / f"c1_schematic/{w}/report.json").unlink()
        self.assertEqual(C.leg_ioff_worst(rd, 1, "schematic"), (None, None, NO_REPORT))
        self.assertEqual(C.leg_ron(rd, 1, "schematic"), (None, None, None, NO_REPORT))
        s = C.collect(rd)["cells"]["1"]
        self.assertEqual((s["ioff"]["schematic_error"], s["ron"]["schematic_error"]), (NO_REPORT, NO_REPORT))
        self.assertIsNone(s["ioff"]["delta"])
        self.assertIsNone(s["ron"]["delta"])
        self.assertEqual(s["ioff"]["jobs"], ["-", "-"])

    def test_committed_run_complete(self):
        s = C.collect(RUN)
        for c in s["cells"].values():
            self.assertIsNone(c["ioff"]["schematic_error"])
            self.assertIsNone(c["ron"]["extracted_error"])
            self.assertIsNotNone(c["ron"]["delta"])


class DutIdentity(unittest.TestCase):
    def _run(self):
        return _scratch_run(self)

    def test_schematic_report_in_extracted_slot_suppresses_pair(self):
        rd = self._run()
        for w in ("ioff", "ron"):
            shutil.copy(rd / f"c3_schematic/{w}/report.json", rd / f"c3_extracted/{w}/report.json")
        s = C.collect(rd)["cells"]["3"]
        self.assertIsNone(s["ron"]["delta"])
        self.assertIsNone(s["ioff"]["delta"])
        self.assertIn("extracted leg", s["ron"]["extracted_error"])
        self.assertIsNone(s["ron"]["schematic_error"])

    def test_sha_mismatch_flagged_with_leg(self):
        rd = self._run()
        p = rd / "c1_extracted/ron/report.json"
        d = json.loads(p.read_text())
        for e in d["environment"]["netlist_closure"]:
            if e["path"].endswith("extracted.spice"):
                e["sha256"] = "0" * 64
        p.write_text(json.dumps(d))
        _, _, _, err = C.leg_ron(rd, 1, "extracted")
        self.assertIn("extracted leg", err)
        self.assertIn("sha256 mismatch", err)

    def test_missing_sha256_entry_is_a_bare_mismatch_not_a_crash(self):
        rd = self._run()
        p = rd / "c1_extracted/ron/report.json"
        d = json.loads(p.read_text())
        for e in d["environment"]["netlist_closure"]:
            if e["path"].endswith("extracted.spice"):
                e["sha256"] = None
        p.write_text(json.dumps(d))
        _, _, _, err = C.leg_ron(rd, 1, "extracted")
        self.assertIn("extracted leg: DUT layout/cell_candidate1/pex/extracted.spice sha256 mismatch (report , expected ", err)


class SubmitAndResume(unittest.TestCase):
    def _stand_in(self, t: Path, rd_src: Path) -> str:
        """A `klt` that answers with the recorded report for whichever -o dir it is given."""
        f = t / "fakeklt.py"
        f.write_text(textwrap.dedent(f"""
            import sys
            out = sys.argv[sys.argv.index("-o") + 1].rstrip("/").split("/")
            print(open("{rd_src}/" + out[-2] + "/" + out[-1] + "/report.json").read())
        """))
        return f"{sys.executable} {f}"

    def test_fresh_submit_and_one_missing_resume_through_runner(self):
        t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, t)
        rd = t / "run"
        shutil.copytree(RUN, rd)
        victim = rd / "c2_extracted/ron"
        orig = (victim / "report.json").read_text()
        shutil.rmtree(victim)
        env = {"KLT_CMD": self._stand_in(t, RUN), "KLT_SIM_BACKEND": "local"}
        with mock.patch.dict(os.environ, env):
            C.submit_all(rd, 1, only_missing=True)                  # resume: one missing
            self.assertTrue((victim / "report.json").is_file())
            self.assertTrue((victim / "report.json.sha256").is_file())
            self.assertIsNotNone(C.RK.load_report(rd, "c2_extracted", "ron"))
            fresh = t / "fresh"
            C.submit_all(fresh, 2)                                  # fresh submission
        self.assertFalse((rd / "submit-errors.txt").exists())
        self.assertFalse((fresh / "submit-errors.txt").exists())
        for n in (1, 2, 3):
            for leg in ("schematic", "extracted"):
                self.assertTrue((fresh / f"c{n}_{leg}/ron/report.json").is_file())


class Cli(unittest.TestCase):
    """The CLI flags keep their pre-split behaviour (#625): submission and ingest
    are recorded, so nothing reaches the fleet, the run tree or the README."""

    RUN_ID = "20261130-000000-deadbee"

    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.tmp = Path(td.name).resolve()

    def _main(self, argv):
        calls = {}
        sub = lambda rd, parallel, only_missing=False: calls.setdefault("submit_all", (rd, parallel, only_missing))
        with mock.patch.dict(os.environ, {"KLT_SIM_BACKEND": "local"}), \
                mock.patch.object(C, "submit_all", sub), \
                mock.patch.object(C, "ingest", lambda rd: calls.setdefault("ingest", rd)), \
                mock.patch.object(C, "RUNS_DIR", self.tmp), \
                mock.patch.object(R, "allocate_record_id", return_value=self.RUN_ID):
            rc = C.main(argv)
        self.assertEqual(rc, 0)
        return calls

    def test_default_submits_everything_into_a_fresh_run_dir_then_ingests(self):
        rd = self.tmp / self.RUN_ID
        self.assertEqual(self._main([]), {"submit_all": (rd, 2, False), "ingest": rd})
        self.assertTrue(rd.is_dir())

    def test_parallel_reaches_submit_all(self):
        rd = self.tmp / self.RUN_ID
        self.assertEqual(self._main(["--parallel", "3"]), {"submit_all": (rd, 3, False), "ingest": rd})

    def test_ingest_only_submits_nothing(self):
        rd = self.tmp / "existing"
        rd.mkdir()
        self.assertEqual(self._main(["--ingest-only", str(rd)]), {"ingest": rd})

    def test_resume_submits_only_missing_then_ingests(self):
        rd = self.tmp / "existing"
        rd.mkdir()
        self.assertEqual(self._main(["--resume", str(rd)]), {"submit_all": (rd, 2, True), "ingest": rd})

    def test_help_exits_zero(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as cm:
            C.main(["--help"])
        self.assertEqual(cm.exception.code, 0)
        for flag in ("--parallel PARALLEL", "--ingest-only RUNDIR", "--resume RUNDIR"):
            self.assertIn(flag, out.getvalue())


class FacadeParity(unittest.TestCase):
    """run_post_layout_campaign.py is the CLI facade over model.py + render.py (#625):
    ``dir()`` does not consult ``__getattr__``, so every public sibling name must
    be listed by ``__dir__`` and resolve through the facade, as the pre-split
    single file exposed all of them."""

    def test_dir_does_not_raise_and_is_sorted(self):
        d = dir(C)
        self.assertIsInstance(d, list)
        self.assertEqual(d, sorted(d))

    def test_dir_lists_the_pre_split_library_names(self):
        d = dir(C)
        for n in ("PROBE_ORDER", "CANDS", "MODEL_NOTE", "leg_names", "expected_points", "points_error",
                  "dut_error", "leg_ioff_worst", "leg_ron", "job_id", "delta", "collect", "pex_report",
                  "body_bias_status", "check_extraction", "fmt_val", "sci"):
            self.assertIn(n, d, n)

    def test_every_public_sibling_name_is_listed_and_resolves(self):
        d = dir(C)
        for n in dir(C.M) + dir(C.RENDER):
            if n.startswith("_"):
                continue
            self.assertIn(n, d, n)
            self.assertTrue(hasattr(C, n), n)

    def test_own_facade_names_stay_listed(self):
        for n in ("main", "ingest", "submit_one", "submit_all", "render_readme", "write_summary",
                  "REQ_DIR", "RUNS_DIR", "CAPACITY_WAIT_S", "RK", "M", "RENDER", "R", "HERE", "KLT", "EXP", "REPO"):
            self.assertIn(n, dir(C), n)

    def test_library_names_resolve_to_the_owning_sibling(self):
        self.assertIs(C.collect, C.M.collect)
        self.assertIs(C.leg_ioff_worst, C.M.leg_ioff_worst)
        self.assertIs(C.check_extraction, C.M.check_extraction)
        self.assertIs(C.fmt_val, C.RENDER.fmt_val)
        self.assertIs(C.RENDER.M, C.M)
        self.assertIs(C.REQ_DIR, C.M.REQ_DIR)
        self.assertNotIn("_load_verified_leg", dir(C))

    def test_helpers_and_axes_are_the_shared_ones_not_restated(self):
        self.assertIs(C.sci, NF.sci)
        self.assertIs(C.check_extraction, XC.check_extraction)
        self.assertIs(C.M.XC, XC)
        self.assertIs(C.M.M, C.RK.M)                 # the parent model the submission facade loaded
        self.assertEqual(C.PROBE_ORDER, (1, 3, 2))
        self.assertEqual(C.CANDS, C.RK.CANDS)
        self.assertEqual(C.REQ_DIR, PL / "requests")
        self.assertEqual(C.RUNS_DIR, PL / "runs")
        self.assertEqual(C.CAPACITY_WAIT_S, "600")

    def test_request_generator_shares_the_model_probe_order_and_hash_helpers(self):
        mk = load_module(PL / "mk_post_layout_requests.py", "post_layout_mk_requests_test")
        self.assertIs(mk.PROBE_ORDER, C.M.PROBE_ORDER)
        self.assertIs(mk.M, C.M)
        self.assertIs(mk.XC, XC)
        prov = json.loads((PL / "requests" / "c1" / "provenance.json").read_text())
        self.assertEqual(mk.sha256(REPO / prov["gds"]), prov["gds_sha256"])
        self.assertEqual(mk.sha256(REPO / prov["schematic"]["dut"]), prov["schematic"]["dut_sha256"])


class MetricRow(unittest.TestCase):
    """One row helper for both metrics (#625): it reads the difference off the
    summary entry's ``delta`` (None whenever either leg fails) and the errors
    off the entry, so a failed leg is FAILED and its difference MISSING."""

    OK = {"schematic": 1.0, "extracted": 3.5, "delta": 2.5, "schematic_error": None, "extracted_error": None}
    FAILED = {"schematic": None, "extracted": 3.5, "delta": None, "schematic_error": "boom", "extracted_error": None}

    def test_complete_entry(self):
        self.assertEqual(C.RENDER._metric_row("L", "corn", self.OK, "ohm"),
                         "| L | corn | 1.0000e+00 ohm | 3.5000e+00 ohm | 2.5000e+00 ohm |")

    def test_failed_leg(self):
        self.assertEqual(C.RENDER._metric_row("L", "corn", self.FAILED, "A"),
                         "| L | corn | FAILED: boom | 3.5000e+00 A | MISSING |")

    def test_failed_leg_renders_through_the_shared_row(self):
        rd = _scratch_run(self)
        p = rd / "c1_extracted/ron/report.json"
        d = json.loads(p.read_text())
        d["corners"][0]["temperature_c"] = 25
        p.write_text(json.dumps(d))
        s = C.collect(rd)
        c = s["cells"]["1"]
        self.assertIsNone(c["ron"]["delta"])                     # the invariant the row relies on
        self.assertIsNotNone(c["ioff"]["delta"])
        out = C.render_readme(rd, s, timestamp=README_TIMESTAMP)
        rows = [l for l in out.splitlines() if l.startswith("| I_off") or l.startswith("| R_on")]
        ioff, ron = rows[0], rows[1]                             # Candidate 1 is rendered first
        self.assertEqual(ioff, next(l for l in (PL / "README.md").read_text().splitlines()
                                    if l.startswith("| I_off")))
        self.assertTrue(ron.startswith("| R_on (Re(VBL/-I(VBL)) at 10 MHz) | ss / -40 degC / vbl 0.9 V "
                                      f"| {NF.sci(c['ron']['schematic'])} ohm | FAILED: "), ron)
        self.assertIn("| FAILED: bound points mismatch (missing [('ss', -40, 0.9, 3.3)], unexpected [('ss', 25, 0.9, 3.3)]) | MISSING |", ron)


class CommittedRunRegression(unittest.TestCase):
    """``collect`` and ``render_readme`` reproduce the committed run byte-for-byte,
    offline (#625): the README's own timestamp makes the renderer deterministic."""

    @classmethod
    def setUpClass(cls):
        cls.summary = C.collect(RUN)

    def test_collect_reproduces_the_committed_summary(self):
        self.assertEqual(json.dumps(self.summary, indent=2) + "\n", (RUN / "summary.json").read_text())

    def test_render_readme_reproduces_the_committed_readme(self):
        committed = (PL / "README.md").read_text()
        self.assertEqual(C.render_readme(RUN, self.summary, timestamp=README_TIMESTAMP), committed)
        self.assertEqual(C.RENDER.render_readme(RUN, self.summary, timestamp=README_TIMESTAMP), committed)

    def test_without_a_timestamp_the_wall_clock_is_used(self):
        frozen = time.strptime(README_TIMESTAMP, "%Y-%m-%dT%H:%M:%SZ")
        with mock.patch("time.gmtime", return_value=frozen):
            out = C.render_readme(RUN, self.summary)
        self.assertEqual(out, (PL / "README.md").read_text())
        before = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        line = next(l for l in C.render_readme(RUN, self.summary).splitlines()
                    if l.startswith("- **Timestamp**: "))
        after = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.assertIn(line, {f"- **Timestamp**: {before}", f"- **Timestamp**: {after}"})

    def test_without_a_status_fn_the_model_lookup_is_used(self):
        with mock.patch.object(C.M, "body_bias_status", return_value="unbiased") as st:
            out = C.render_readme(RUN, self.summary, timestamp=README_TIMESTAMP)
        self.assertEqual(st.call_args_list, [mock.call(1), mock.call(3), mock.call(2)])
        self.assertIn("`body_bias.status` per cell: C1 `unbiased`, C3 `unbiased`, C2 `unbiased`", out)
        self.assertNotIn("`body_bias.status: \"biased\"` for all three cells", out)

    def test_patched_facade_body_bias_status_reaches_the_renderer(self):
        """The facade's `render_readme` is a thin wrapper that reads `body_bias_status`
        off its own namespace when patched there, as the pre-split single file did;
        undone, the name resolves through model.py again."""
        with mock.patch.object(C, "body_bias_status", return_value="unbiased"):
            out = C.render_readme(RUN, self.summary, timestamp=README_TIMESTAMP)
        self.assertIn("`body_bias.status` per cell: C1 `unbiased`, C3 `unbiased`, C2 `unbiased`", out)
        self.assertNotIn("body_bias_status", vars(C))
        self.assertIs(C.body_bias_status, C.M.body_bias_status)

    def test_wrapper_forwards_the_renderer_parameters(self):
        with mock.patch.object(C.RENDER, "render_readme", return_value="X") as rr:
            self.assertEqual(C.render_readme(RUN, self.summary, timestamp="T"), "X")
        rr.assert_called_once_with(RUN, self.summary, status_fn=C.M.body_bias_status, timestamp="T")

    def test_wrapper_respects_an_explicit_status_fn(self):
        out = C.render_readme(RUN, self.summary, timestamp=README_TIMESTAMP, status_fn=lambda n: "explicit")
        self.assertIn("`body_bias.status` per cell: C1 `explicit`, C3 `explicit`, C2 `explicit`", out)


if __name__ == "__main__":
    unittest.main()
