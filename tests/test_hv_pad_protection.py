"""Offline checks for the HV pad protection model, grading rules and record renderer."""

from __future__ import annotations

import contextlib
import inspect
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SIM = Path(__file__).resolve().parent.parent / "sim"
sys.path.insert(0, str(SIM))

from harness import corners as C  # noqa: E402
from harness import numfmt  # noqa: E402
from harness.modload import load_module  # noqa: E402

PAD = SIM / "hv-pad-protection"
RUN = load_module(PAD / "run_experiment.py", "hv_pad_run")
V = RUN.V

GOOD = {"vox_max": 15.1, "ifil_max": 1.2e-3}


class RuleTests(unittest.TestCase):
    def test_programs_at_105_percent_and_passes(self):
        self.assertEqual(V.check_corner("cx", 15.96, 15.2, 2, GOOD), [])

    def test_below_vbd_must_not_program(self):
        codes = V.check_corner("cx", 14.44, 15.2, 2, {"vox_max": 14.4, "ifil_max": 1.4e-8})
        self.assertEqual(codes, [])
        self.assertIn("function:program-state", V.check_corner("cx", 14.44, 15.2, 2, GOOD))

    def test_clamped_plate_is_a_function_failure(self):
        codes = V.check_corner("jn", 15.96, 15.2, 2, {"vox_max": 12.0, "ifil_max": 1e-8, "ijn_max": 5e-4, "ijn_hold": 4e-4})
        self.assertIn("function:cell-voltage-short", codes)
        self.assertIn("function:program-state", codes)
        self.assertIn("rating:junction-conducts", codes)

    def test_standard_pad_rail_injection_and_pad_rating(self):
        vals = {"vox_max": 6.5, "ifil_max": 6e-9, "vpad_max": 6.5, "idvdd_hold": 0.1}
        codes = V.check_corner("astd", 15.96, 15.2, 2, vals)
        self.assertLessEqual({"rating:pad-over-5.5V", "rating:rail-injection", "function:cell-voltage-short"}, set(codes))

    def test_standard_pad_negative_drive_injects_into_dvss(self):
        vals = {"vox_max": 1.0, "ifil_max": 1e-9, "vpad_max": 1.0, "idvdd_hold": 0.0, "idvss_hold": 4e-3}
        self.assertIn("rating:rail-injection", V.check_corner("astd", -8.69, 7.9, 3, vals))

    def test_standard_pad_start_up_charging_is_not_injection(self):
        vals = {"vox_max": 4.0, "ifil_max": 4e-9, "vpad_max": 4.0, "idvdd_hold": 0.0, "idvss_hold": 0.0, "idvdd_max": 1.4e-3}
        self.assertEqual(V.check_corner("astd", 4.0, 8.0, 1, vals), [])

    def test_ballast_area_flag_only_with_ballast(self):
        vals = {**GOOD, "vr_max": 6.9}
        self.assertIn("rating:ballast-over-6V-area(open)", V.check_corner("c1", 16.72, 15.2, 2, vals))
        self.assertIn("rating:ballast-over-6V-area(open)", V.check_corner("nb", 16.72, 15.2, 2, vals, ballast=True))
        self.assertEqual(V.check_corner("cx", 16.72, 15.2, 2, vals), [])

    def test_neighbour_limit_is_the_candidate_cap_rating(self):
        for cand, limit in [(1, 3.3), (2, 6.0), (3, 3.3)]:
            with self.subTest(cand=cand, limit=limit):
                ok = {**GOOD, "voxj_max": limit - 0.1, "ifilj_max": 1e-9}
                bad = {**GOOD, "voxj_max": limit + 0.1, "ifilj_max": 1e-9}
                lv = 16.72 if cand == 2 else 8.8
                vbd = 15.2 if cand == 2 else (8.0 if cand == 1 else 7.9)
                self.assertEqual(V.check_corner("nb", lv, vbd, cand, ok), [])
                self.assertIn("rating:neighbour-over-cap-rating", V.check_corner("nb", lv, vbd, cand, bad))

    def test_negative_level_uses_magnitude(self):
        self.assertEqual(V.check_corner("cx", -8.69, 7.9, 3, {"vox_max": 8.6, "ifil_max": 5e-4}), [])

    def test_junction_edge_current_is_not_conduction(self):
        vals = {**GOOD, "ijn_max": 1.7e-6, "ijn_hold": 2e-11}
        self.assertEqual(V.check_corner("jn", 15.96, 15.2, 2, vals), [])

    def test_missing_measurement_is_never_a_pass(self):
        self.assertEqual(V.check_corner("cx", 8.4, 8.0, 1, {"vox_max": None, "ifil_max": 1e-3}), ["no-measurement"])


class RunnerTests(unittest.TestCase):
    r = RUN

    def test_levels_and_vbd_follow_the_assumed_params(self):
        r = self.r
        p = r.read_params()
        self.assertAlmostEqual(r.vbd_of(1, p), 8.0)
        self.assertAlmostEqual(r.vbd_of(2, p), 15.2)
        self.assertAlmostEqual(r.vbd_of(3, p), 7.9)
        cands = {c.n: c for c in r.CHAR.CANDIDATES}
        lv3 = r.levels(cands[3], 7.9)
        self.assertTrue(all(x < 0 for x in lv3))
        self.assertEqual(lv3[-1], -r.V_PAD_MAX)
        self.assertEqual(r.levels(cands[2], 15.2)[-1], r.V_PAD_MAX)

    def test_every_bench_deck_builds_and_names_each_measured_node(self):
        pdk = self.r.P.resolve_pdk()
        for n in (1, 2, 3):
            cand, pdk, defaults, vbd = self.r.setup(n, pdk)
            for name, bd in self.r.bench_defs(n).items():
                text, meas = self.r.body(name, bd, cand, pdk, defaults, vbd)
                with self.subTest(cand=n, bench=name):
                    self.assertIn("VAMP AMP 0 DC 0", text)
                    for m in meas:
                        node = m["spice"].split("v(")[1].split(")")[0]
                        with self.subTest(cand=n, bench=name, node=node):
                            cards = [ln.strip() for ln in text.upper().splitlines()
                                     if ln.strip().startswith("B") and f" {node.upper()} 0 V" in ln]
                            self.assertEqual(len(cards), 1, (n, name, node))
                    self.assertEqual(("XPD PAD PL 0 hv_pad_ballast" in text), (bd["path"] == "ballast"))
        self.assertIsNotNone(pdk)

    def test_setup_reuses_a_resolved_pdk_instead_of_resolving_again(self):
        with mock.patch.object(self.r.P, "resolve_pdk") as rp:
            for n in (1, 2, 3):
                with self.subTest(cand=n):
                    cand, pdk, defaults, vbd = self.r.setup(n, "pre-resolved")
                    self.assertEqual(cand.n, n)
                    self.assertIs(pdk, "pre-resolved")
                    self.assertGreater(defaults["wcap"], 0)
                    self.assertAlmostEqual(vbd, self.r.vbd_of(n, self.r.read_params()))
        rp.assert_not_called()

    def test_smoke_propagates_corner_status_and_prints_diagnostics(self):
        # #717: the probe stages and runs through cell-breakdown-model's run_local_smoke with
        # this runner's own policy -- ONE submission (K.NO_RETRY), into `out`, `batch` removed
        # from the request -- and prints the first corner's status, measurements and
        # diagnostics from the (report, diagnostic) pair it is handed.
        cases = [
            ("pass", {"corners": [{"status": "pass", "measurements": [{"name": "vox_max", "value": 1.02}]}]},
             0, ("pass", "{'vox_max': 1.02}")),
            ("error", {"corners": [{"status": "error", "measurements": [],
                                    "diagnostics": [{"code": "engine_aborted"}]}]},
             1, ("error", "{}", "engine_aborted")),
            ("timeout", {"corners": [{"status": "timeout", "measurements": [{"name": "vox_max", "value": None}],
                                      "diagnostics": [{"code": "wall_timeout"}]}]},
             1, ("timeout", "{'vox_max': None}", "wall_timeout")),
            ("empty", {"corners": []}, 1, ("smoke FAILED:",)),
        ]
        cand, _pdk, _, vbd = self.r.setup(3)
        for label, report, expected_rc, fragments in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as td:
                out = io.StringIO()
                run_klt = mock.Mock(return_value=(report, ""))
                with mock.patch.dict(os.environ, {}, clear=False), \
                        mock.patch.object(self.r, "REPO_ROOT", Path(td)), \
                        mock.patch.object(self.r.CB.K, "run_klt", run_klt), \
                        contextlib.redirect_stdout(out):
                    rc = self.r.main(["--smoke", "3:astd_f"])
                self.assertEqual(rc, expected_rc)
                work = Path(td) / "sim" / ".artifact-scratch" / "hv-pad-smoke"
                run_klt.assert_called_once_with(work / "request.json", work / "out", "local",
                                                klt_cmd=self.r.CB.KLT_CMD, retry=self.r.CB.K.NO_RETRY)
                self.assertEqual(self.r.CB.K.NO_RETRY.max_submits, 1)
                staged = {p.name: p.read_text() for p in work.iterdir()}
                self.assertEqual(sorted(staged), ["body.spice", "request.json"])
                self.assertIn("bench astd_f (tran, #210)", staged["body.spice"])
                req = json.loads(staged["request.json"])
                self.assertEqual((req["netlist"], req["backend"]), ("body.spice", "local"))
                self.assertNotIn("batch", req)                  # the fleet block has no place locally
                corners = req["corners"]
                self.assertEqual((len(corners["process"]), corners["temperature_c"], corners["supply_v"]),
                                 (1, [27.0], {"vamp": [self.r.levels(cand, vbd)[3]]}))
                printed = out.getvalue()
                for fragment in fragments:
                    self.assertIn(fragment, printed)


class FleetSubmissionTests(unittest.TestCase):
    """#717: the fleet loop stages and submits each bench through cell-breakdown-model's
    stage_and_run_bench and persists through its persist_report, keeping this runner's own
    rule that only a report carrying a `corners` key (a present empty list included) is
    written. KLT is mocked at K.run_klt, publishing is stubbed and everything lands in a
    temporary experiment dir."""

    PASS = {"status": "pass", "environment": {"remote": {"job_id": "j1"}},
            "corners": [{"process": "typical", "temperature_c": 27.0, "supply_v": {"vamp": 8.0},
                         "status": "pass", "measurements": [{"name": "vox_max", "value": 1.0}],
                         "diagnostics": [], "artifacts": {}}]}

    def _fleet(self, klt_side_effect, benches="astd_f"):
        """main(['--candidates', '1', '--benches', benches]) against a temporary experiment dir
        -> (rc, stdout, {relative path: text} of every file written, the K.run_klt calls,
        the publish call, the experiment dir)."""
        with tempfile.TemporaryDirectory() as td:
            old, RUN.THIS_DIR = RUN.THIS_DIR, Path(td)
            out = io.StringIO()
            try:
                with mock.patch.object(RUN.CB.K, "run_klt", side_effect=klt_side_effect) as klt, \
                     mock.patch.object(RUN.ES, "publish_for_runner", return_value=0) as publish, \
                     mock.patch("time.sleep"), contextlib.redirect_stdout(out):
                    rc = RUN.main(["--candidates", "1", "--benches", benches])
            finally:
                RUN.THIS_DIR = old
            files = {p.relative_to(Path(td)).as_posix(): p.read_text()
                     for p in Path(td).rglob("*") if p.is_file()}
            return rc, out.getvalue(), files, klt.call_args_list, publish.call_args, Path(td)

    @staticmethod
    def _bench_files(files, bench):
        return {Path(f).name: t for f, t in files.items() if f"/c1/{bench}/" in f}

    def _assert_bench_submitted_once(self, call, files, bench, td):
        """The bench was staged (deck + request) and submitted exactly once on the request's
        own backend through the shared BACKOFF runner; -> the bench's staged and written files."""
        bdir = td / Path(next(f for f in files if f"/c1/{bench}/" in f)).parent
        self.assertEqual(call.args, (bdir / "request.json", bdir / ".work" / "klt", None))
        self.assertIs(call.kwargs["klt_cmd"], RUN.CB.KLT_CMD)
        self.assertIs(call.kwargs["retry"], RUN.CB.K.BACKOFF)
        staged = self._bench_files(files, bench)
        self.assertIn("* gf180-antifuse sim/hv-pad-protection", staged["body.spice"])
        req = json.loads(staged["request.json"])
        self.assertEqual(req["netlist"], "body.spice")
        self.assertIn("batch", req)                       # the fleet block stays on a fleet submit
        return staged

    def test_passing_report_is_persisted_with_its_sidecar(self):
        rc, printed, files, calls, publish, td = self._fleet([(self.PASS, "")])
        self.assertEqual(rc, 0)
        call, = calls
        staged = self._assert_bench_submitted_once(call, files, "astd_f", td)
        text, full_sha = RUN.R.klt_report_payload(self.PASS, indent=2)
        self.assertEqual(staged, {"body.spice": staged["body.spice"], "request.json": staged["request.json"],
                                  "report.json": text, "report.json.sha256": full_sha + "\n"})
        record, = [f for f in files if f.startswith("records/")]
        self.assertIn("   astd_f: pass (1 corners, 0s, job j1)\n", printed)
        rid = Path(record).stem
        self.assertEqual(publish.args, ("hv-pad-protection", rid, td / "corners" / rid, RUN.REPO_ROOT))
        self.assertEqual(sorted(f for f in files if not f.startswith("records/")),
                         [f"corners/{rid}/c1/astd_f/body.spice", f"corners/{rid}/c1/astd_f/report.json",
                          f"corners/{rid}/c1/astd_f/report.json.sha256", f"corners/{rid}/c1/astd_f/request.json",
                          f"corners/{rid}/run-provenance.json"])

    def test_missing_report_leaves_only_the_error_file_and_fails_the_run(self):
        rc, printed, files, calls, publish, td = self._fleet([(None, "boom")])
        self.assertEqual(rc, 1)
        call, = calls
        staged = self._assert_bench_submitted_once(call, files, "astd_f", td)
        self.assertEqual(staged, {"body.spice": staged["body.spice"], "request.json": staged["request.json"],
                                  "submit-error.txt": "boom\n"})
        self.assertIn("   astd_f: SUBMIT ERROR boom\n", printed)
        record, = [t for f, t in files.items() if f.startswith("records/")]
        self.assertIn("submit failed: boom", record)
        publish.assert_called_once()

    def test_structured_error_without_corners_leaves_only_the_error_file(self):
        # hv-pad checks for the `corners` key BEFORE persisting, unlike submit_bench, which
        # writes every parsed report and so lands this one beside its error file
        rc, printed, files, calls, _publish, td = self._fleet([({"error": "failed"}, "")])
        self.assertEqual(rc, 1)
        call, = calls
        staged = self._assert_bench_submitted_once(call, files, "astd_f", td)
        self.assertEqual(staged, {"body.spice": staged["body.spice"], "request.json": staged["request.json"],
                                  "submit-error.txt": '"failed"\n'})
        self.assertIn('   astd_f: SUBMIT ERROR "failed"\n', printed)

    def test_present_empty_corners_list_is_persisted_like_any_report(self):
        report = {"status": "pass", "corners": []}
        rc, _printed, files, calls, _publish, td = self._fleet([(report, "")])
        self.assertEqual(rc, 0)
        call, = calls
        staged = self._assert_bench_submitted_once(call, files, "astd_f", td)
        text, full_sha = RUN.R.klt_report_payload(report, indent=2)
        self.assertEqual((staged["report.json"], staged["report.json.sha256"]), (text, full_sha + "\n"))
        self.assertNotIn("submit-error.txt", staged)

    def test_failed_bench_is_recorded_and_the_loop_continues(self):
        rc, printed, files, calls, publish, td = self._fleet([(None, "boom"), (self.PASS, "")],
                                                               benches="astd_f,c0_f")
        self.assertEqual(rc, 1)
        self.assertEqual(len(calls), 2)
        failed, passed = self._bench_files(files, "astd_f"), self._bench_files(files, "c0_f")
        self.assertEqual((failed["submit-error.txt"], "report.json" in failed), ("boom\n", False))
        self.assertEqual((passed["report.json.sha256"], "submit-error.txt" in passed),
                         (RUN.R.klt_report_payload(self.PASS, indent=2)[1] + "\n", False))
        record, = [t for f, t in files.items() if f.startswith("records/")]
        self.assertIn("submit failed: boom", record)
        self.assertEqual(printed.count("== Candidate 1"), 1)
        self.assertIn("   astd_f: SUBMIT ERROR boom\n   c0_f: pass (1 corners, 0s, job j1)\n", printed)
        publish.assert_called_once()

class FacadeTests(unittest.TestCase):
    def test_library_names_resolve_to_the_owning_sibling(self):
        self.assertIs(RUN.RENDER.M, RUN.M)
        self.assertIs(RUN.corner_id, RUN.M.corner_id)
        self.assertIs(RUN.render_bench, RUN.RENDER.render_bench)
        with self.assertRaises(AttributeError):
            getattr(RUN, "missing_pad_helper")

    def test_retired_plumbing_and_shared_deck_formatter(self):
        self.assertFalse(hasattr(RUN, "shutil"))
        self.assertFalse(hasattr(V, "JUNCTION_BV"))
        self.assertNotIn("defs", inspect.signature(RUN.render).parameters)
        self.assertEqual(list(inspect.signature(RUN.render_bench).parameters), ["a", "bench", "rows"])
        self.assertIs(RUN.fnum, numfmt.fmt)


class RecordTests(unittest.TestCase):
    cand = next(c for c in RUN.CHAR.CANDIDATES if c.n == 3)
    rid = "20261117-053800-d84a86d"

    def test_collect_preserves_failed_corners_and_normalizes_measurements(self):
        c = {"process": "ss", "temperature_c": -39.99, "supply_v": {"vamp": -8.69}}
        vals = {"vox_max": 8.0, "ifil_max": 1e-3}
        report = {"corners": [
            {**c, "status": "pass", "measurements": [{"name": k.upper(), "value": v} for k, v in vals.items()]},
            {**c, "process": "typical", "status": "pass", "measurements": [
                {"name": "vox_max", "value": 5.0}, {"name": "ifil_max", "value": 0.0}]},
            {**c, "process": "ff", "status": "timeout", "measurements": [{"name": "vox_max", "value": 20.0}]},
        ]}
        self.assertEqual(RUN.corner_id(c), "ss_-40c_pl-8p69v")
        rows = RUN.collect(report, RUN.bench_defs(3)["cx_f"], self.cand, 7.9)
        self.assertEqual(rows, [
            {"cid": "ss_-40c_pl-8p69v", "level": -8.69, "status": "pass", "vals": vals, "codes": []},
            {"cid": "typical_-40c_pl-8p69v", "level": -8.69, "status": "pass",
             "vals": {"vox_max": 5.0, "ifil_max": 0.0}, "codes": ["function:cell-voltage-short", "function:program-state"]},
            {"cid": "ff_-40c_pl-8p69v", "level": -8.69, "status": "timeout", "vals": {"vox_max": 20.0},
             "codes": ["error:timeout"]},
        ])
        lines = []
        RUN.render_bench(lines.append, "cx_f", rows)
        self.assertIn("| -8.69 | 2/3 | 1/2 | 8 | 0.001 | `error:timeout` x1; "
                      "`function:cell-voltage-short` x1; `function:program-state` x1 |", lines)

    def test_render_matches_committed_astd_record(self):
        # Offline table fixture: repeat the published maxima for the nine corners at each level.
        maxima = [
            (0.983, 0.00374, 9.83e-10, 4.83e-11, 0.0321),
            (1.01,  0.00439, 1.01e-9,  6.77e-11, 0.0673),
            (1.02,  0.00449, 1.02e-9,  5.02e-11, 0.0751),
            (1.02,  0.00452, 1.02e-9,  5.31e-11, 0.079),
            (1.07,  0.00503, 1.07e-9,  2.64e-11, 0.168),
        ]
        levels = RUN.levels(self.cand, 7.9)
        rows = []
        for level, (voltage, ipad, ifil, idvdd, idvss) in zip(levels, maxima):
            vals = dict(vpad_max=voltage, vpl_max=voltage, vox_max=voltage, ipad_max=ipad,
                        ifil_max=ifil, idvdd_hold=idvdd, idvss_hold=idvss)
            codes = V.check_corner("astd", level, 7.9, 3, vals)
            rows.extend([dict(level=level, status="pass", vals=vals, codes=codes)] * 9)
        record = RUN.render(self.rid, self.cand, 7.9, levels, {"astd_f": rows}, False)
        self.assertEqual(record.encode(), (PAD / "records" / f"{self.rid}.md").read_bytes())

    def test_explicit_provenance_and_failed_submission(self):
        record = RUN.render(self.rid, self.cand, 7.9, RUN.levels(self.cand, 7.9),
                            {"cx_f": "submit failed: offline"}, True, git_sha="abc1234")
        self.assertIn("- **Git**: `abc1234` (working tree dirty at run time)\n", record)
        self.assertTrue(record.endswith("#### `cx_f`\n\nNO RESULT: submit failed: offline\n\n"))


# --- shared-die program path (#797) -----------------------------------------------


def sd_rows(bd: dict, tripped_at=8.0):
    """Synthetic passing rows of one shared-die deck on the Candidate 1 grid: the cell programs from
    ``tripped_at`` and every rated pair reads under its limit."""
    cand, _pdk, _defaults, vbd = RUN.setup(1, RUN.P.resolve_pdk())
    rows = []
    for proc in RUN.PROCS:
        for temp in RUN.TEMPS:
            for lv in RUN.levels(cand, vbd):
                vals = {"vox_max": min(lv, vbd), "ifil_max": 4.8e-4 if lv >= tripped_at else 1e-9, "vpad_hold": 6.35,
                        "vpad_max": 8.02, "ifil_hold": 2.4e-4, "ipad_max": 0.017}
                if bd["diode"]:
                    vals.update(ijn_max=3.3e-5, ijn_hold=2e-8, ddio_max=8.02)
                c = {"process": proc, "temperature_c": float(temp), "supply_v": {"vamp": lv}}
                rows.append({"cid": RUN.corner_id(c, "vpp"), "level": lv, "status": "pass", "vals": vals,
                             "codes": V.check_sd_corner(bd, lv, vbd, 1, vals, RUN.SD_DEVICES)})
    return rows


def sd_dc_rows():
    return [{"cid": C.corner_id(p, int(t), "nosupply"), "level": None, "status": "pass",
             "vals": {f"i_{size}_{V.vtag(v)}": 1e-12 * v for size in ("a1", "a1k") for v in RUN.sd_dc_points((4.0, 7.6, 8.4, 8.8, 17.6))},
             "codes": []}
            for p in RUN.PROCS for t in RUN.TEMPS]


class SharedDieConnectionTests(unittest.TestCase):
    """Who the VPP program leg reaches in each populated variant of #779, read from its LVS reference."""

    def test_region_i_is_the_legs_load_and_regions_ii_iii_are_not(self):
        for variant, _role in RUN.SD_VARIANTS:
            with self.subTest(variant=variant):
                cm = RUN.connection_map(variant)
                self.assertEqual(cm["vpp"], {"pad": "N0", "pad_cell": "asig_5p0",
                                             "ties": ["XLEGS.VPP", "X_pad_N0_vpp.ASIG5V"]})
                self.assertEqual(cm["leg"], {"bl": "BLG_I_MON", "bl_pad": "E16",
                                             "ties": ["XARRAY.BLG_I", "XLEGS.BLG_I", "X_pad_E16_blg_i_mon.ASIG5V"]})
                c1 = cm["regions"][0]
                self.assertEqual((c1["candidate"], c1["blg"], c1["blg_top"], c1["from_vpp"]), (1, ["BLG_I"], ["BLG_I_MON"], True))
                self.assertEqual((c1["plg"], c1["plg_pad"], c1["vddh"], c1["vddh_pad"]), (["PLG_I"], ["E11"], ["VDDH_I"], ["N8"]))
                self.assertEqual((c1["col_gate"], c1["row_gate"], c1["shifter"], c1["wl_pin"]),
                                 (["pg_n06"], ["pg_n06"], ["ls_hv06"], ["OUT"]))
                self.assertEqual(cm["sha256"], RUN.CB.sha256(RUN.VARIANT_DIR / variant / "reference.cdl"))
        primary = RUN.connection_map("array_32x32")
        self.assertEqual([r["candidate"] for r in primary["regions"]], [1, 2, 3])
        self.assertEqual([r["cells"] for r in primary["regions"]], [352, 352, 320])
        c2, c3 = primary["regions"][1:]
        self.assertEqual((c2["blg"], c2["blg_top"], c2["blg_pad"], c2["from_vpp"]), (["BLG_II"], ["BLG_II"], ["E15"], False))
        self.assertEqual(c2["ties"], {"BLG_II": ["XARRAY.BLG_II", "X_pad_E15_blg_ii.ASIG5V"]})
        self.assertEqual((c2["col_gate"], c2["row_gate"], c2["shifter"], c2["plg_pad"], c2["vddh_pad"]),
                         (["pg_n10"], ["pg_n10"], ["ls_hv10"], ["E14"], ["N9"]))
        self.assertEqual((c3["blg_top"], c3["blg_pad"], c3["from_vpp"], c3["wl_pin"]), (["BLG_III"], ["E13"], False, ["OUTB"]))
        self.assertEqual((c3["plg_pad"], c3["vddh_pad"]), (["E12"], ["N10"]))
        for variant in ("region_i", "demo_top"):
            self.assertEqual([r["candidate"] for r in RUN.connection_map(variant)["regions"]], [1])

    def test_sites_carry_their_committed_variant_at_the_drawn_dimensions(self):
        cand, _pdk, defaults, _vbd = RUN.setup(1, RUN.P.resolve_pdk())
        sites = RUN.site_leaves(RUN.PRIMARY_CDL, defaults)
        self.assertEqual([sites[(r, c)][0] for r in (0, 1) for c in (0, 1)],
                         ["cell_candidate1", "cell_candidate1_Amin_G2x", "cell_candidate1_Amin_G2x", "cell_candidate1"])
        self.assertEqual(sites[(1, 1)][1], (4.2e-07, 7e-07, 1e-06, 2.8e-07))
        self.assertEqual(sites[(1, 0)][1], (4.2e-07, 7e-07, 2e-06, 2.8e-07))

    def test_pad_diode_sizes(self):
        defaults = {"wcap": 1e-6, "lcap": 1e-6}
        self.assertEqual(RUN.pad_diode(defaults, "a1")[:2], (1e-12, 4e-6))
        self.assertEqual(RUN.pad_diode(defaults, "a1k")[:2], (1.024e-9, 1.28e-4))
        with self.assertRaises(ValueError):
            RUN.pad_diode(defaults, "a2")


class SharedDieDeckTests(unittest.TestCase):
    def test_every_transient_deck_builds_and_names_each_measured_node(self):
        cand, pdk, defaults, vbd = RUN.setup(1, RUN.P.resolve_pdk())
        defs = RUN.sd_bench_defs()
        for bench in RUN.SD_BENCHES:
            text, meas = RUN.sd_body(bench, defs[bench], cand, pdk, defaults, vbd)
            with self.subTest(bench=bench):
                self.assertIn(f"bench {bench} (tran, #797)", text)
                for m in meas:
                    node = m["spice"].split("v(")[1].split(")")[0]
                    cards = [ln.strip() for ln in text.upper().splitlines()
                             if ln.strip().startswith("B") and f" {node.upper()} 0 V" in ln]
                    self.assertEqual(len(cards), 1, (bench, node))
                self.assertEqual([ln for ln in text.splitlines() if ln.startswith("DJN ")], [] if bench == "sd_base" else ["DJN VSSJ PAD diode_dw2ps area=1.000000e-12 pj=4.000000e-06"] * (bench == "sd_dw2ps_a1") + ["DJN VSSJ PAD diode_dw2ps area=1.024000e-09 pj=1.280000e-04"] * (bench == "sd_dw2ps_a1k"))
                for name in RUN.SD_NETLISTS:
                    self.assertIn(f"* --- inlined from design/netlists/{name}.spice (sha256 ", text)
                self.assertIn("XLEGS prog_en read_en vdd 0 blg pad rbt program_leg", text)
                self.assertIn("SSEL pl_1 NFSEL xsel.cn pl_1 SBD", text)
        self.assertEqual([m["name"] for m in RUN.sd_body("sd_base", defs["sd_base"], cand, pdk, defaults, vbd)[1]][:7],
                         ["vpad_hold", "vblg_hold", "vbl_hold", "vcn_hold", "vwl_hold", "vddh_hold", "ifil_hold"])
        self.assertEqual([m["name"] for m in RUN.sd_body("sd_dw2ps_a1", defs["sd_dw2ps_a1"], cand, pdk, defaults, vbd)[1]][-1], "ijn_hold")
        self.assertEqual((RUN.sd_pairs("sw"), RUN.sd_pairs("rb"), len(RUN.sd_pairs("pcs"))), (["ds", "gs", "gd"], ["ds"], 6))

    def test_dc_deck_sweeps_both_pad_diodes_alone(self):
        cand, pdk, defaults, vbd = RUN.setup(1, RUN.P.resolve_pdk())
        lv = RUN.levels(cand, vbd)
        text, meas = RUN.sd_dc_body(pdk, defaults, lv)
        self.assertEqual([ln.split()[0] for ln in text.splitlines() if ln.startswith("D")], ["DJA", "DJB"])
        self.assertIn("DJA ja dpos diode_dw2ps area=1.000000e-12 pj=4.000000e-06", text)
        self.assertIn("DJB jb dk diode_dw2ps area=1.024000e-09 pj=1.280000e-04", text)
        self.assertEqual(RUN.sd_dc_points(lv), (4.0, 7.6, 8.4, 8.8, 17.6, 30.4, 31.6))
        self.assertEqual(len(meas), 14)
        self.assertTrue(all(m["spice"].startswith(".meas dc i_") for m in meas))
        req = RUN.sd_dc_request(pdk, meas)
        self.assertEqual(req["analysis"], {"kind": "dc", "args": f"VDIOS {numfmt.fmt(0.0)} {numfmt.fmt(32.0)} {numfmt.fmt(0.4)}"})
        self.assertNotIn("supply_v", req["corners"])
        corner = {"process": "ss", "temperature_c": 125.0, "status": "pass",
                  "measurements": [{"name": m["name"].upper(), "value": 1e-12} for m in meas]}
        rows = RUN.sd_dc_collect({"corners": [corner]}, lv)
        self.assertEqual(rows, [{"cid": "ss_125c_nosupply", "status": "pass",
                                 "vals": {m["name"]: 1e-12 for m in meas}, "codes": []}])
        self.assertEqual(RUN.sd_dc_conducting(rows, lv), {})
        rows[0]["vals"]["i_a1k_8p4"] = 2e-6
        self.assertEqual(RUN.sd_dc_conducting(rows, lv), {"a1k": {8.4}})


class SharedDieRuleTests(unittest.TestCase):
    GOOD = {"vox_max": 8.0, "ifil_max": 4.8e-4, "ifil_hold": 2.4e-4}
    BASE, A1 = RUN.sd_bench_defs()["sd_base"], RUN.sd_bench_defs()["sd_dw2ps_a1"]

    def test_programs_iff_the_level_reaches_vbd_through_the_leg(self):
        for bd in (self.BASE, self.A1):
            self.assertEqual(V.check_sd_corner(bd, 8.4, 8.0, 1, self.GOOD, RUN.SD_DEVICES), [])
            self.assertEqual(V.check_sd_corner(bd, 7.6, 8.0, 1, self.GOOD, RUN.SD_DEVICES), ["function:program-state"])
            self.assertEqual(V.check_sd_corner(bd, 8.4, 8.0, 1, {**self.GOOD, "vox_max": 7.0}, RUN.SD_DEVICES),
                             ["function:cell-voltage-short"])

    def test_every_rated_pair_is_flagged_past_its_cited_limit(self):
        over = {**self.GOOD, "lsp2_gs": 8.02, "acc_gb": 11.3, "lcs_p1_gs": 11.3, "rb_ds": 2.3}
        self.assertEqual(V.check_sd_corner(self.BASE, 8.8, 8.0, 1, over, RUN.SD_DEVICES),
                         ["rating:lsp2_gs-over-6V", "rating:lcs_p1_gs-over-6V", "rating:acc_gb-over-6V"])
        self.assertEqual(V.check_sd_corner(self.BASE, 8.8, 8.0, 1, {**self.GOOD, "rb_ds": 6.5}, RUN.SD_DEVICES),
                         ["rating:ballast-over-6V-area(open)"])
        self.assertEqual(V.check_sd_corner(self.BASE, 8.8, 8.0, 1, {**self.GOOD, "voxn_max": 3.5}, RUN.SD_DEVICES),
                         ["rating:voxn-over-cap-rating"])
        self.assertEqual(V.check_sd_corner(self.BASE, 7.6, 8.0, 1, {"vox_max": None, "ifil_max": 1e-9}, RUN.SD_DEVICES),
                         ["no-measurement"])

    def test_the_diode_is_judged_on_its_late_hold_current_and_reverse_voltage(self):
        self.assertEqual(V.check_sd_corner(self.A1, 8.8, 8.0, 1, {**self.GOOD, "ijn_hold": 2e-6}, RUN.SD_DEVICES),
                         ["rating:junction-conducts"])
        self.assertEqual(V.check_sd_corner(self.A1, 8.8, 8.0, 1, {**self.GOOD, "ijn_hold": 2e-8, "ijn_max": 3.3e-5},
                                           RUN.SD_DEVICES), [])
        self.assertEqual(V.check_sd_corner(self.BASE, 8.8, 8.0, 1, {**self.GOOD, "ijn_hold": 2e-6}, RUN.SD_DEVICES), [])
        self.assertEqual(V.check_sd_corner(self.A1, 17.6, 8.0, 1, {**self.GOOD, "ddio_max": 31.0}, RUN.SD_DEVICES),
                         ["rating:pad-diode-over-bv"])

    def test_dc_codes_grade_the_pad_levels_only(self):
        lv = (4.0, 7.6, 8.4, 8.8, 17.6)
        pa = {f"i_{size}_{V.vtag(v)}": 1e-12 * v for size in ("a1", "a1k") for v in lv}
        self.assertEqual(V.check_sd_dc({**pa, "i_a1k_31p6": 1.29, "i_a1_31p6": 1.3e-3}, lv), [])
        self.assertEqual(V.check_sd_dc({**pa, "i_a1_8p4": 2e-6}, lv), ["rating:pad-diode-conducts-dc"])

    @staticmethod
    def row(cid="typical_27c_vpp8p80v", level=8.8, **vals):
        return {"cid": cid, "level": level, "status": "pass", "vals": {"ifil_max": 4.8e-4, "vpad_hold": 6.35, **vals}, "codes": []}

    def test_delta_names_what_the_diode_changed_in_a_corner(self):
        b = self.row()
        self.assertEqual(V.sd_delta(b, self.row()), [])
        self.assertEqual(V.sd_delta(b, self.row(ifil_max=1e-9)), ["delta:program-state"])
        d = self.row(ijn_hold=2e-6, vpad_hold=6.5)                  # a 2 % move of a shared reading
        self.assertEqual(V.sd_delta(b, {**d, "codes": ["rating:junction-conducts", "rating:lsp2_gs-over-6V"]}),
                         ["delta:new:rating:lsp2_gs-over-6V", "delta:shift:vpad_hold"])
        self.assertEqual(V.sd_delta(b, self.row(ifil_max=5e-3, ipad_max=9e-3)), [])
        tiny = self.row(voxc_max=1e-13)                      # below the absolute floor: solver noise, not a shift
        self.assertEqual(V.sd_delta(tiny, self.row(voxc_max=9e-13)), [])
        self.assertEqual(V.sd_delta(b, {**d, "status": "timeout"}), [])

    def test_verdict_follows_the_paired_corners(self):
        ok = [(self.row("c"), self.row("c"), [])]
        self.assertEqual(V.sd_verdict(ok), ("compatible", [], []))
        lost = [(self.row("c", 8.4), self.row("c", 8.4, ifil_max=1e-9), ["delta:program-state"])]
        verdict, reasons, notes = V.sd_verdict(lost)
        self.assertEqual((verdict, notes), ("incompatible", []))
        self.assertIn("programmed state differs from the bare circuit in 1 corner(s): c", reasons)
        holds = [(self.row("c", 8.8), {**self.row("c", 8.8), "codes": ["rating:junction-conducts"]}, [])]
        self.assertEqual(V.sd_verdict(holds)[0], "incompatible")
        verdict, reasons, notes = V.sd_verdict(holds, {"a1k": set()})
        self.assertEqual((verdict, reasons), ("compatible", []))
        self.assertTrue(notes[0].startswith("1 corner(s) read a late-hold diode current"))
        self.assertEqual(V.sd_verdict(holds, {"a1k": {8.8}})[0], "incompatible")
        self.assertEqual(V.sd_verdict([]), ("incompatible", ["no converged corner pairs the two circuits"], []))


class SharedDieRenderTests(unittest.TestCase):
    def _record(self, mutate=None):
        defs = RUN.sd_bench_defs()
        results = {b: sd_rows(defs[b]) for b in RUN.SD_BENCHES}
        results[RUN.SD_DC_BENCH] = sd_dc_rows()
        if mutate:
            mutate(results)
        cand, _pdk, defaults, vbd = RUN.setup(1, RUN.P.resolve_pdk())
        return cand, vbd, RUN.render_sd("20261206-000000-abcdef0", cand, vbd, RUN.levels(cand, vbd), results,
                                        [RUN.connection_map(v) for v, _ in RUN.SD_VARIANTS], False, git_sha="abcdef0",
                                        sizes={s: RUN.pad_diode(defaults, s) for s in ("a1", "a1k")})

    def test_record_carries_the_map_the_states_the_pairs_and_the_verdict(self):
        cand, vbd, text = self._record()
        self.assertTrue(text.startswith("# sim/hv-pad-protection record 20261206-000000-abcdef0 -- shared-die program path, "
                                        "Candidate 1 (Region I)\n"))
        self.assertIn("- **Git**: `abcdef0`\n", text)
        self.assertIn("- **Pad diode `a1`**: area 1 um^2, perimeter 4 um", text)
        self.assertIn("- **Pad diode `a1k`**: area 1024 um^2, perimeter 128 um", text)
        rows = [ln for ln in text.splitlines() if ln.startswith("| `array_32x32`")]
        self.assertEqual(len(rows), 3)
        self.assertIn("**yes**: it is the leg's `BL` output |", rows[0])
        self.assertIn("`BLG_II` -> `BLG_II` -> pad E15 | `BLG_II`: `XARRAY.BLG_II`, `X_pad_E15_blg_ii.ASIG5V` |", rows[1])
        self.assertIn("**no**: a bench-driven pad net |", rows[1])
        self.assertIn("`ls_hv06`, `OUTB` |", rows[2])
        self.assertEqual(sum("a bench-driven pad net" in ln for ln in text.splitlines()), 2)
        self.assertIn("| +8.40 | 9/9 | 9/9 | 8.02 | 8 | 0.00048 | 0.017 | n/a | n/a | none | 0 (0) |", text)
        self.assertIn("| +8.40 | 9/9 | 9/9 | 8.02 | 8 | 0.00048 | 0.017 | 3.3e-05 | 2e-08 | none | 0 (0) |", text)
        self.assertEqual(text.count("| typical 27 C | `sd_"), 3)
        self.assertIn("| typical 27 C | `sd_base` | u | u | P | P | P |", text)
        self.assertIn("| typical 27 C | `sd_dw2ps_a1k` | u | u | P | P | P |", text)
        self.assertIn("| +17.60 | 9/9 | 9/9 | 8.02 | 8 | 0.00048 |", text)
        self.assertIn("| `typical_27c_nosupply` | 4e-12 | 7.6e-12 | 8.4e-12 | 8.8e-12 | 1.76e-11 | 3.04e-11 | 3.16e-11 | none |", text)
        self.assertEqual(text.count("| +8.40 | 9 | 0 | none | 0 | none | none | 2e-08 | 3.3e-05 |"), 2)
        self.assertEqual(text.count("| +4.00 | 9 | 0 | none | 0 | none | none | 2e-08 | 3.3e-05 |"), 2)
        self.assertIn("The bare circuit's own rating codes are the baseline: none at any level. Every rating and "
                      "function code of a diode deck is in the bare deck's same corner, so none of them is the "
                      "diode's doing. The stress table reads each device's worst reading, level and corner in all "
                      "three decks.", text)
        self.assertIn("## Worst terminal-pair stress of every rated device", text)
        self.assertIn("| program leg switch `MMSW` | `pfet_06v0` | `ds` | n/a | n/a | n/a | 6 V | no reading |", text)
        self.assertIn("|---|---|---|---|" + "---|" * 4 + "\n| program leg switch", text)   # 8 columns, as the header
        self.assertIn("| leg ballast `XRB` | `ppolyf_u_2k_6p0` | `ds` | n/a | n/a | n/a | 6 V area designation, "
                      "rating OPEN | no reading |", text)
        self.assertIn("| Selected cell capacitor (the intended breakdown) | `cap_nmos_03v3` | `oxide` | 8 (+17.60 V, "
                      "typical_27c_vpp17p60v) | 8 (+17.60 V, typical_27c_vpp17p60v) | 8 (+17.60 V, typical_27c_vpp17p60v) "
                      "| none stated | not rated |", text)
        self.assertIn("| column shifter, selected: pull-down `XM4` | `nfet_06v0` | `ds` | n/a |", text)
        self.assertIn("| +17.60 | `vox_max` (Selected cell capacitor (the intended breakdown)) | 8 | typical_27c_vpp17p60v | none stated | not rated |", text)
        self.assertTrue(text.endswith("- `sd_dw2ps_a1k` against `sd_base`: **compatible** (every paired corner keeps its "
                                      "programmed state and adds no rating or function code)\n\n**compatible**\n\n"))

    def test_a_move_is_reported_with_its_size_and_the_hold_agreement(self):
        def mutate(results):
            big = results["sd_dw2ps_a1k"]
            for bench in RUN.SD_BENCHES:
                for r in results[bench]:
                    r["vals"]["lsp1_gs"] = 0.45
                    r["vals"]["acc_ds"] = 1.5
                    if r["level"] == 8.4:
                        r["codes"].append("rating:lsp2_gs-over-6V")
            for r in big:
                r["vals"]["lsp1_gs"] = 0.4735                      # every corner of the level moves alike
            by = {(r["level"], r["cid"]): r for r in big}
            by[(8.4, "typical_27c_vpp8p40v")]["vals"]["vpad_hold"] *= 1 + 5e-6   # a late-hold reading moves
            by[(8.8, "ss_125c_vpp8p80v")]["vals"]["acc_ds"] = 3.0                # the largest move of its level,
            by[(8.8, "typical_27c_vpp8p80v")]["vals"]["lsp1_gs"] = 0.4           # in a later corner than another

        _cand, _vbd, text = self._record(mutate)
        self.assertIn("| +8.40 | 9 | 0 | none | 5e-06 | `lsp1_gs` | `lsp1_gs` 0.45 -> 0.473 | 2e-08 | 3.3e-05 |", text)
        self.assertIn("| +8.80 | 9 | 0 | none | 0 | `acc_ds`, `lsp1_gs` | `acc_ds` 1.5 -> 3 | 2e-08 | 3.3e-05 |", text)
        self.assertIn("| +4.00 | 9 | 0 | none | 0 | none | none | 2e-08 | 3.3e-05 |", text)   # the a1 deck did not move
        self.assertIn("1 of 5 levels carry them (+8.4 V). Every rating and function code of a diode deck is in the "
                      "bare deck's same corner, so none of them is the diode's doing. The stress table reads each "
                      "device's worst reading, level and corner in all three decks.", text)
        self.assertTrue(text.endswith("**compatible**\n\n"))

    def test_a_failed_deck_and_an_empty_pairing_are_rendered_as_them(self):
        cand, _pdk, _defaults, vbd = RUN.setup(1, RUN.P.resolve_pdk())
        lv = RUN.levels(cand, vbd)
        results = {"sd_base": "submit failed: fleet", "sd_dw2ps_a1": sd_rows(RUN.sd_bench_defs()["sd_dw2ps_a1"])}
        text = RUN.render_sd("20261206-000000-abcdef0", cand, vbd, lv, results, [], True)
        self.assertIn("#### `sd_base`\n\nNO RESULT: submit failed: fleet\n", text)
        self.assertIn("#### `sd_dw2ps_a1` against `sd_base`\n\nNO RESULT for `sd_base`.\n", text)
        self.assertIn("NO RESULT for `sd_dw2ps_dc`.", text)
        self.assertIn("#### `sd_dw2ps_a1k` against `sd_base`\n\nNO RESULT for `sd_dw2ps_a1k`.\n", text)
        self.assertIn("- **Git**: `abcdef0` (working tree dirty at run time)", text)
        self.assertTrue(text.endswith("**incompatible** -- see the reasons above\n\n"))


class SharedDieRunnerTests(unittest.TestCase):
    """The #797 fleet loop: every shared-die deck staged, submitted once and persisted; one record."""

    def _with_dir(self, argvs):
        """Run each argv of ``argvs`` (a list, or a callable ``printed so far -> argv | None``) in one
        temporary experiment dir with klt mocked -> (rcs, stdout, {relative path: text}, K.run_klt calls)."""
        with tempfile.TemporaryDirectory() as td:
            old, RUN.THIS_DIR = RUN.THIS_DIR, Path(td)
            out, rcs = io.StringIO(), []
            try:
                with mock.patch.object(RUN.CB.K, "run_klt", side_effect=self._report) as klt, \
                     mock.patch.object(RUN.ES, "publish_for_runner", return_value=0), \
                     mock.patch.object(RUN.R, "git_is_dirty", return_value=False), contextlib.redirect_stdout(out):
                    queue = list(argvs) if isinstance(argvs, list) else None
                    while True:
                        if queue is not None:
                            if not queue:
                                break
                            argv = queue.pop(0)
                        else:
                            argv = argvs(out.getvalue())
                            if argv is None:
                                break
                        rcs.append(RUN.main(argv))
            finally:
                RUN.THIS_DIR = old
            files = {p.relative_to(Path(td)).as_posix(): p.read_text() for p in Path(td).rglob("*") if p.is_file()}
            return rcs, out.getvalue(), files, klt.call_args_list

    @staticmethod
    def _report(req_path, outdir, backend, **_kw):
        """A passing report for a staged request: every corner, every measurement at a nominal reading."""
        req = json.loads(Path(req_path).read_text())
        corners = []
        for proc in req["corners"]["process"]:
            for temp in req["corners"]["temperature_c"]:
                for lv in req["corners"].get("supply_v", {"vamp": [None]})["vamp"]:
                    def value(m):
                        name = m["name"]
                        if name == "ifil_max":
                            return 4.8e-4 if (lv or 0) >= 8.0 else 1e-9
                        if name == "vox_max":
                            return min(lv, 8.0)
                        if name.startswith("i"):
                            return 1e-8
                        return 0.5 if name.startswith(("voxn", "voxc")) else 1.0
                    corners.append({"process": proc["name"], "temperature_c": temp, "status": "pass",
                                    "measurements": [{"name": m["name"], "value": value(m)} for m in req["measurements"]],
                                    "diagnostics": [], "artifacts": {}, **({"supply_v": {"vamp": lv}} if lv is not None else {})})
        return {"status": "pass", "environment": {"remote": {"job_id": "j1"}}, "corners": corners}, ""

    def test_shared_die_submits_each_deck_once_and_writes_one_record(self):
        (rc,), printed, files, calls = self._with_dir([["--shared-die"]])
        self.assertEqual(rc, 0)
        self.assertEqual([c.args[0].parent.name for c in calls], list(RUN.SD_ALL))
        record, = [f for f in files if f.startswith("records/")]
        rid = Path(record).stem
        text = files[record]
        self.assertIn("## Connection map (populated variants of #779)", text)
        self.assertEqual(text.count(": **compatible** (every paired corner"), 2)
        self.assertIn("| typical 27 C | `sd_dw2ps_a1` | u | u | P | P | P |", text)
        for bench in RUN.SD_ALL:
            staged = {Path(f).name: t for f, t in files.items() if f"/c1/{bench}/" in f}
            self.assertEqual(sorted(staged), ["body.spice", "report.json", "report.json.sha256", "request.json"], bench)
            req = json.loads(staged["request.json"])
            self.assertEqual((req["netlist"], "backend" in req and req["backend"]), ("body.spice", "batch"))
            self.assertIn("batch", req)
        self.assertIn("   sd_base: pass (45 corners, 0s, job j1)\n", printed)
        self.assertIn("   sd_dw2ps_dc: pass (9 corners, 0s, job j1)\n", printed)
        self.assertEqual(sorted(f for f in files if not f.startswith("records/"))[:1],
                         [f"corners/{rid}/c1/sd_base/body.spice"])

    def test_check_re_applies_the_rules_and_re_renders_the_record(self):
        def argvs(printed):
            if "record " not in printed:
                return ["--shared-die"]
            if "# sim/hv-pad-protection record" in printed:      # the check has printed its re-render
                return None
            return ["--check", re.search(r"record (\S+)", printed).group(1)]
        (rc, rc_check), printed, files, calls = self._with_dir(argvs)
        self.assertEqual((rc, rc_check), (0, 0))
        self.assertEqual(len(calls), len(RUN.SD_ALL))          # the check re-grades saved reports: nothing is re-run
        record, = [f for f in files if f.startswith("records/")]
        self.assertEqual(printed[printed.index("# sim/hv-pad-protection record"):], files[record])

    def test_an_unknown_deck_is_refused_before_anything_is_written(self):
        (rc,), printed, files, calls = self._with_dir([["--shared-die", "--benches", "sd_nope"]])
        self.assertEqual((rc, files, calls), (2, {}, []))
        self.assertIn("unknown shared-die deck(s): sd_nope", printed)

    def test_smoke_runs_one_local_corner_of_a_shared_die_deck(self):
        with tempfile.TemporaryDirectory() as td:
            out = io.StringIO()
            with mock.patch.object(RUN, "REPO_ROOT", Path(td)), \
                 mock.patch.object(RUN.CB.K, "run_klt", return_value=({"corners": []}, "")) as klt, \
                 contextlib.redirect_stdout(out):
                self.assertEqual(RUN.main(["--smoke", "1:sd_dw2ps_a1"]), 1)
                self.assertEqual(RUN.main(["--smoke", "1:sd_dw2ps_dc"]), 1)
            work = Path(td) / "sim" / ".artifact-scratch" / "hv-pad-smoke"
            self.assertEqual(klt.call_count, 2)
            self.assertIs(klt.call_args.kwargs["retry"], RUN.CB.K.NO_RETRY)
            req = json.loads((work / "request.json").read_text())
            self.assertEqual((req["netlist"], req["backend"]), ("body.spice", "local"))
            self.assertNotIn("batch", req)
            self.assertNotIn("supply_v", req["corners"])
            self.assertIn("DC reverse characteristic, pad sizes a1 and a1k (dc, #797)", (work / "body.spice").read_text())


if __name__ == "__main__":
    unittest.main()
