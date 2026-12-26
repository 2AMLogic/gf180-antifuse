"""Offline unit tests for sim/demo-pump-integration/load_probe.py (#881)."""

import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

lp = load_module(ROOT / "sim/demo-pump-integration/load_probe.py", "sim_dpi_load_probe")

EXTRA_UNIT = "backfeed_en_low__nominal"
BANNER = "******\n** ngspice-47 : Circuit level simulation program\n** Compiled with KLU Direct Linear Solver\n** Creation Date: Fri Nov 13 23:19:32 UTC 2026\n******\n"
STAGED = ("decks/models/SOURCES", "decks/charge_pump_hv.spice", "decks/models/sm141064.ngspice")


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def write_render(td):
    """A stand-in for a fresh render_matrix output: nine decks, the staged inputs and inputs.json."""
    staged = {}
    for name in STAGED:
        path = td / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"* staged {name}\n")
        staged[name] = sha(f"* staged {name}\n")
    decks = {}
    entries = []
    for uid in (*lp.LOAD_PROBE_UNITS, EXTRA_UNIT):
        (td / "decks" / f"{uid}.cir").write_text(f"* deck {uid}\n")
        decks[uid] = {"sha256": sha(f"* deck {uid}\n"),
                      "includes": ["decks/charge_pump_hv.spice", "decks/models/sm141064.ngspice"]}
        entries.append({"id": uid, "deck": f"decks/{uid}.cir", "inputs": ["decks/models/SOURCES"],
                        "outputs": [], "timeout_s": 900})
    (td / "inputs.json").write_text(json.dumps({
        "extracted_analog_sha256": "e" * 64, "pdk_variant": "gf180mcuD", "open_pdks_revision": "f" * 40,
        "staged_input_sha256": staged, "declared_inputs": ["decks/models/SOURCES"], "decks": decks}))
    (td / "request.json").write_text(json.dumps({
        "backend": "batch", "engine": "ngspice", "models": {"pdk": "gf180mcuD"}, "decks": entries,
        "options": {"max_workers": 4, "timeout_s": 900},
        "batch": {"job_timeout_s": 2400, "capacity_wait_s": 600, "max_units_per_job": 4,
                  "max_concurrent_jobs": 10}}))


def shard(job_id, unit_ids):
    return {"job_id": job_id, "unit_ids": list(unit_ids), "state": "done",
            "instance": {"instance_type": "m7i.4xlarge", "lifecycle": "spot"},
            "runner_klt_version": "0.10.0", "image_profile": "simlong",
            "worker_environment": {"capture": "ok", "omp_num_threads": None},
            "worker_pdk": {"variant": "gf180mcuD", "stamp_text": "open_pdks " + "f" * 40},
            "pdk_stamp_comparison": {"status": "match"}}


def write_run(td, render, timeout_s=1800):
    """A stand-in for a collected klt sim run of the probe: two four-unit shards, all passing."""
    provenance = json.loads((render / "inputs.json").read_text())
    staged = provenance["staged_input_sha256"]
    units = []
    for index, uid in enumerate(lp.LOAD_PROBE_UNITS):
        unit_dir = td / uid
        unit_dir.mkdir(parents=True, exist_ok=True)
        (unit_dir / "stdout.bin").write_text(f"vout_pre = 8.3\npgood_min = {index}.5\n")
        (unit_dir / ".spiceinit").write_text("set num_threads=1\n")
        (unit_dir / "unit.json").write_text(json.dumps({"key": {
            "deck_sha256": provenance["decks"][uid]["sha256"],
            "timeout_s": timeout_s,
            "inputs": {"SOURCES": staged["decks/models/SOURCES"]},
            "includes": {name.removeprefix("decks/"): staged[name]
                         for name in provenance["decks"][uid]["includes"]}}}))
        units.append({"id": uid, "status": "pass", "exit_code": 0, "timed_out": False,
                      "duration_s": 100.5 + index, "engine_version": "47", "deck": f"{uid}.cir",
                      "deck_sha256": provenance["decks"][uid]["sha256"],
                      "stdout": f"{uid}/stdout.bin", "host_resolved": []})
    (td / "report.json").write_text(json.dumps({
        "mode": "decks", "backend": "batch", "status": "pass", "engine": "ngspice",
        "provenance": {"klt_version": "0.10.5.dev9"}, "units": units,
        "environment": {"backend": "batch", "engine": "ngspice", "engine_version": "47",
                        "klt_version": "0.10.0", "max_workers": 4,
                        "remote": {"provider": "batch",
                                   "shards": [shard("klt-sim-aaaa1111", lp.LOAD_PROBE_UNITS[:4]),
                                              shard("klt-sim-bbbb2222", lp.LOAD_PROBE_UNITS[4:])]}}}))


def rewrite_json(path, edit):
    data = json.loads(path.read_text())
    edit(data)
    path.write_text(json.dumps(data))


def rewrite_report(run, edit):
    rewrite_json(run / "report.json", edit)


def unit(index=0):
    return lp.LOAD_PROBE_UNITS[index]


class LoadProbeBuildTests(unittest.TestCase):
    def test_probe_units_are_the_eight_load_decks_that_timed_out(self):
        self.assertEqual(len(lp.LOAD_PROBE_UNITS), 8)
        self.assertEqual(lp.LOAD_PROBE_UNITS,
                         ("pump_load_1p8m__release", "pump_load_1p8m__high_cold", "pump_load_1p8m__high_hot",
                          "pump_load_pl113u__nominal", "pump_load_pl113u__low_line", "pump_load_pl113u__release",
                          "pump_load_pl113u__high_cold", "pump_load_pl113u__high_hot"))

    def test_build_runs_the_probe_decks_unchanged_under_the_probe_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            render = Path(tmp) / "render"
            write_render(render)
            before = (render / "request.json").read_bytes()
            request = lp.build_request(render, timeout_s=1800, job_timeout_s=2400)
            self.assertEqual([d["id"] for d in request["decks"]], list(lp.LOAD_PROBE_UNITS))
            by_id = {d["id"]: d for d in json.loads(before)["decks"]}
            for deck in request["decks"]:
                self.assertEqual(deck, {**by_id[deck["id"]], "timeout_s": 1800}, deck["id"])
            self.assertEqual(request["backend"], "batch")
            self.assertEqual(request["engine"], "ngspice")
            self.assertEqual(request["models"], {"pdk": "gf180mcuD"})
            self.assertEqual(request["options"],
                             {"max_workers": 4, "timeout_s": 1800, "ngspice_init": ["set num_threads=1"]})
            self.assertEqual(request["batch"], {"job_timeout_s": 2400, "capacity_wait_s": 600,
                                                "max_units_per_job": 4, "max_concurrent_jobs": 4,
                                                "image_profile": "simlong"})
            self.assertEqual(json.loads((render / "load-probe.request.json").read_text()), request)
            self.assertEqual((render / "request.json").read_bytes(), before, "the render's own request is evidence")

    def test_build_can_scope_a_single_unit_without_the_thread_pin(self):
        with tempfile.TemporaryDirectory() as tmp:
            render = Path(tmp) / "render"
            write_render(render)
            request = lp.build_request(render, timeout_s=900, job_timeout_s=900, backend="local",
                                       thread_pin=None, units=("pump_load_1p8m__high_cold",),
                                       request_name="control.request.json")
            self.assertEqual([d["id"] for d in request["decks"]], ["pump_load_1p8m__high_cold"])
            self.assertEqual(request["backend"], "local")
            self.assertNotIn("ngspice_init", request["options"])
            self.assertTrue((render / "control.request.json").is_file())
            self.assertFalse((render / "load-probe.request.json").exists())

    def test_build_refuses_a_deck_that_changed_after_the_render(self):
        with tempfile.TemporaryDirectory() as tmp:
            render = Path(tmp) / "render"
            write_render(render)
            (render / "decks" / f"{unit(3)}.cir").write_text("* edited after the render\n")
            with self.assertRaisesRegex(ValueError, f"{unit(3)}: rendered deck changed"):
                lp.build_request(render, timeout_s=1800, job_timeout_s=2400)

    def test_build_refuses_a_unit_outside_the_load_decks(self):
        with tempfile.TemporaryDirectory() as tmp:
            render = Path(tmp) / "render"
            write_render(render)
            with self.assertRaisesRegex(ValueError, EXTRA_UNIT):
                lp.build_request(render, timeout_s=1800, job_timeout_s=2400, units=(EXTRA_UNIT,))


class LoadProbeVerifyTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.render = self.root / "render"
        write_render(self.render)
        self.run = self.root / "run"
        write_run(self.run, self.render)
        self.request = lp.build_request(self.render, timeout_s=1800, job_timeout_s=2400, write=False)

    def tearDown(self):
        self._tmp.cleanup()

    def test_verify_matches_every_unit_to_the_render_and_records_the_fleet(self):
        record = lp.verify_run(self.render, self.request, self.run, run_id="20261214-224928-e2b033a4")
        self.assertEqual(record["schema"], lp.RECORD_SCHEMA)
        self.assertEqual((record["run_id"], record["issue"], record["backend"]),
                         ("20261214-224928-e2b033a4", 881, "batch"))
        self.assertEqual(record["extracted_analog_sha256"], "e" * 64)
        self.assertEqual((record["pdk_variant"], record["open_pdks_revision"]), ("gf180mcuD", "f" * 40))
        request = record["request"]
        self.assertEqual((request["timeout_s"], request["job_timeout_s"]), ([1800], 2400))
        self.assertEqual(request["ngspice_init"], ["set num_threads=1"])
        self.assertEqual(request["options"], {"max_workers": 4, "timeout_s": 1800,
                                              "ngspice_init": ["set num_threads=1"]})
        self.assertEqual(request["sha256"], sha(lp.request_text(self.request)))
        execution = record["execution"]
        self.assertEqual((execution["unit_count"], execution["passed_count"]), (8, 8))
        self.assertEqual(execution["max_duration_s"], 107.5)
        self.assertEqual(execution["job_ids"], ["klt-sim-aaaa1111", "klt-sim-bbbb2222"])
        self.assertEqual((execution["client_klt_version"], execution["worker_klt_version"]),
                         ("0.10.5.dev9", "0.10.0"))
        self.assertEqual(execution["max_workers"], 4)
        self.assertEqual([job["unit_ids"] for job in record["jobs"]],
                         [list(lp.LOAD_PROBE_UNITS[:4]), list(lp.LOAD_PROBE_UNITS[4:])])
        self.assertEqual([job["job_id"] for job in record["jobs"]],
                         ["klt-sim-aaaa1111", "klt-sim-bbbb2222"])
        self.assertEqual([job["worker_environment"] for job in record["jobs"]],
                         [{"capture": "ok", "omp_num_threads": None}] * 2)
        row = record["units"][unit(7)]
        self.assertEqual(row["job_id"], "klt-sim-bbbb2222")
        self.assertEqual(row["duration_s"], 107.5)
        self.assertEqual(row["engine_version"], "47")
        self.assertEqual(row["deck_sha256"], sha(f"* deck {unit(7)}\n"))
        self.assertEqual(row["measurements"], {"vout_pre": 8.3, "pgood_min": 7.5})
        self.assertEqual(row["spiceinit"], ["set num_threads=1"])
        self.assertNotIn("reference", record)

    def test_verify_compares_measurements_with_an_archived_record(self):
        reference = {"extracted_analog_sha256": "e" * 64, "execution": {"backend": "local-parallel"},
                     "results": {}}
        for index, uid in enumerate(lp.LOAD_PROBE_UNITS):
            bench, corner = uid.split("__")
            reference["results"].setdefault(bench, {})[corner] = {
                "measurements": {"vout_pre": 8.3, "pgood_min": float(f"{index}.5")}}
        path = self.root / "archive.json"
        path.write_text(json.dumps(reference))
        record = lp.verify_run(self.render, self.request, self.run, reference=path)
        self.assertEqual(record["reference"]["equal_count"], 8)
        self.assertEqual(record["reference"]["extracted_analog_sha256"], "e" * 64)
        self.assertEqual(record["reference"]["execution"], {"backend": "local-parallel"})
        self.assertTrue(all(row["differing"] == [] for row in record["reference"]["units"].values()))
        reference["results"]["pump_load_1p8m"]["high_cold"]["measurements"]["vout_pre"] = 8.4
        del reference["results"]["pump_load_pl113u"]["high_hot"]["measurements"]["pgood_min"]
        path.write_text(json.dumps(reference))
        record = lp.verify_run(self.render, self.request, self.run, reference=path)
        self.assertEqual(record["reference"]["equal_count"], 6)
        self.assertEqual(record["reference"]["units"][unit(1)]["differing"], ["vout_pre"])
        self.assertEqual(record["reference"]["units"][unit(7)]["differing"], ["pgood_min"])

    def test_verify_refuses_drift_between_the_run_and_the_render(self):
        provenance = json.loads((self.render / "inputs.json").read_text())

        def edit_unit_json(uid, edit):
            path = self.run / uid / "unit.json"
            record = json.loads(path.read_text())
            edit(record)
            path.write_text(json.dumps(record))

        cases = {
            "timeout": lambda: rewrite_report(
                self.run, lambda r: r["units"][2].update(status="timeout", exit_code=None, timed_out=True)),
            "executed deck differs": lambda: rewrite_report(
                self.run, lambda r: r["units"][4].update(deck_sha256="0" * 64)),
            "executed inputs differ": lambda: edit_unit_json(
                unit(6), lambda rec: rec["key"]["includes"].update({"charge_pump_hv.spice": "0" * 64})),
            "host models": lambda: rewrite_report(
                self.run, lambda r: r["units"][0].update(host_resolved=["$PDK_ROOT/gf180mcuD/libs.tech/ngspice/x"])),
            "resumed": lambda: rewrite_report(self.run, lambda r: r["units"][5].update(resumed=True)),
            "missing or duplicate fleet job id": lambda: rewrite_report(
                self.run, lambda r: r["environment"]["remote"]["shards"][1].update(job_id=None)),
            "unit ids": lambda: rewrite_report(
                self.run, lambda r: r["units"].pop(3)),
            "report backend": lambda: rewrite_report(
                self.run, lambda r: r.update(backend="local")),
        }
        for message, mutate in cases.items():
            with self.subTest(message=message):
                write_run(self.run, self.render)
                mutate()
                with self.assertRaisesRegex(ValueError, message):
                    lp.verify_run(self.render, self.request, self.run)

    def test_verify_reads_a_single_job_report(self):
        def single(report):
            remote = report["environment"]["remote"]
            remote.pop("shards")
            remote.update(job_id="klt-sim-cccc3333", image_profile="simlong")
            report["units"] = report["units"][:1]
        rewrite_report(self.run, single)
        self.request["decks"] = self.request["decks"][:1]
        record = lp.verify_run(self.render, self.request, self.run)
        self.assertEqual(record["execution"]["job_ids"], ["klt-sim-cccc3333"])
        self.assertEqual(record["jobs"], [{"job_id": "klt-sim-cccc3333", "unit_ids": [unit()],
                                           "image_profile": "simlong", "worker_pdk": None}])
        self.assertEqual({row["job_id"] for row in record["units"].values()}, {"klt-sim-cccc3333"})

    def test_verify_records_a_local_control_without_fleet_jobs(self):
        request = lp.build_request(self.render, timeout_s=1800, job_timeout_s=900, backend="local",
                                   thread_pin=None, units=("pump_load_1p8m__high_cold",), write=False)
        keep = unit(1)
        (self.run / keep / ".spiceinit").unlink()
        rewrite_report(self.run, lambda r: r.update(backend="local"))
        (self.run / "report.json").write_text(json.dumps({
            "mode": "decks", "backend": "local", "status": "pass", "provenance": {"klt_version": "0.10.5.dev9"},
            "units": [u for u in json.loads((self.run / "report.json").read_text())["units"] if u["id"] == keep],
            "environment": {"backend": "local", "engine": "ngspice", "engine_version": "47",
                            "klt_version": "0.10.5.dev9", "max_workers": 1,
                            "engine_build": {"binary_sha256": "b" * 64},
                            "ngspice_init": {"source": "none"}}}))
        record = lp.verify_run(self.render, request, self.run)
        self.assertEqual(list(record["units"]), [keep])
        self.assertEqual((record["jobs"], record["execution"]["job_ids"]), ([], []))
        self.assertIsNone(record["units"][keep]["job_id"])
        self.assertEqual(record["execution"]["engine_build"], {"binary_sha256": "b" * 64})
        self.assertEqual(record["execution"]["ngspice_init"], {"source": "none"})
        self.assertEqual(record["request"]["job_timeout_s"], 900)


def write_shard_map(run, jobs=(("klt-sim-aaaa1111", 0, "2026-12-14T22:57:41.971711+00:00", "2026-12-14T22:58:06.475040+00:00", "2026-12-14T23:01:12.977857+00:00"),
                               ("klt-sim-bbbb2222", 1, "2026-12-14T22:57:41.997469+00:00", "2026-12-14T22:58:06.455127+00:00", "2026-12-14T23:01:12.978831+00:00"))):
    (run / "batch-shards.json").write_text(json.dumps({
        "deck_slices": [list(lp.LOAD_PROBE_UNITS[:4]), list(lp.LOAD_PROBE_UNITS[4:])],
        "shards": [{"index": index, "job_id": job_id, "state": "collected", "submitted_at": submitted,
                    "launched_at": launched, "collected_at": collected}
                   for job_id, index, submitted, launched, collected in jobs]}))


def write_unpinned_control(td, render, job_id="klt-sim-cccc3333"):
    """A single-job deck run of four decks without the thread pin: every unit times out."""
    provenance = json.loads((render / "inputs.json").read_text())
    staged = provenance["staged_input_sha256"]
    units = []
    for index, uid in enumerate(lp.LOAD_PROBE_UNITS[:4]):
        unit_dir = td / uid
        unit_dir.mkdir(parents=True)
        (unit_dir / "stdout.bin").write_text("Using SPARSE 1.3 as Direct Linear Solver\n"
                                             + " Reference value :  1.0e-07" * (2600 + index) + "\n")
        (unit_dir / "unit.json").write_text(json.dumps({"key": {
            "deck_sha256": provenance["decks"][uid]["sha256"], "timeout_s": 300,
            "inputs": {"SOURCES": staged["decks/models/SOURCES"]},
            "includes": {name.removeprefix("decks/"): staged[name]
                         for name in provenance["decks"][uid]["includes"]}}}))
        units.append({"id": uid, "status": "timeout", "exit_code": None, "timed_out": True,
                      "duration_s": 300.0 + index / 1000, "engine_version": None, "deck": f"{uid}.cir",
                      "deck_sha256": provenance["decks"][uid]["sha256"], "host_resolved": [], "diagnostics": []})
    (td / "report.json").write_text(json.dumps({
        "mode": "decks", "backend": "batch", "status": "error", "units": units,
        "environment": {"backend": "batch", "engine": "ngspice", "klt_version": "0.10.0", "max_workers": 4,
                        "ngspice_binary": "/usr/local/bin/ngspice",
                        "remote": {"provider": "aws-batch-fleet", "job_id": job_id, "image_profile": "simlong",
                                   "region": "us-east-1", "instance_type": "m7i.4xlarge", "lifecycle": "spot",
                                   "state": "failed", "elapsed_seconds": 332, "runner_klt_version": "0.10.0",
                                   "client_klt_version": "0.10.5.dev9",
                                   "job_ceiling": {"job_bound_s": 600.0, "max_job_seconds": 7200.0,
                                                   "max_job_seconds_source": "fleet_config"},
                                   "worker_environment": {"capture": "ok",
                                                          "simulator": {"selected_path": "/usr/local/bin/ngspice",
                                                                        "version_banner": BANNER},
                                                          "cpu_model": "Intel(R) Xeon Platinum 8488C",
                                                          "omp_num_threads": None, "image_manifest": None,
                                                          "ngspice_init": None, "threads_per_worker": None}}}}))


def write_canary(td, job_id="klt-sim-ffff6666"):
    """A one-corner batch report: the only report shape that hashes the worker's ngspice."""
    (td / "report.json").write_text(json.dumps({
        "status": "pass", "corners": [{"corner_id": "default/novdd/27C", "status": "pass", "runtime_s": 0.067}],
        "environment": {"engine": "ngspice", "engine_version": "47",
                        "client_engine_build": {"version_banner": BANNER, "binary_sha256": "a" * 64},
                        "remote": {"job_id": job_id, "image_profile": "sim", "instance_type": "m7i.4xlarge",
                                   "lifecycle": "spot", "region": "us-east-1", "state": "done",
                                   "elapsed_seconds": 17, "runner_klt_version": "0.10.0",
                                   "client_klt_version": "0.10.5.dev9",
                                   "job_ceiling": {"job_bound_s": 300.0, "max_job_seconds": 3600.0,
                                                   "max_job_seconds_source": "fleet_config"},
                                   "worker_environment": {
                                       "capture": "ok", "cpu_model": "Intel(R) Xeon Platinum 8488C",
                                       "omp_num_threads": None, "image_manifest": None,
                                       "threads_per_worker": None,
                                       "simulator": {"selected_path": "/usr/local/bin/ngspice",
                                                     "version_banner": BANNER, "binary_sha256": "b" * 64},
                                       "engine_build_comparison": {"status": "match", "digest": "mismatch"}}}}}))


def write_evidence(root):
    """The evidence tree of one probe: a render, two pinned runs, the controls and the job listings."""
    render = root / "render"
    write_render(render)
    plan = {"run_id": "20261214-224928-e2b033a4", "render_commit": "e" * 40, "render": "render",
            "load_default_timeout_s": 900, "qualified": "default_900s",
            "runs": {"pinned_1800s": ["pinned-1800s/load-probe.request.json", "pinned-1800s"],
                     "default_900s": ["pinned-default-900s/load-probe.request.json", "pinned-default-900s"]},
            "unpinned_control": ["control-unpinned/control.request.json", "control-unpinned"],
            "local_control": ["control-local/control.request.json", "control-local"],
            "canary": ["canary/canary.request.json", "canary"],
            "job_status_dir": "job-status"}
    for name, (timeout_s, job_timeout_s) in {"pinned_1800s": (1800, 2400), "default_900s": (900, 6600)}.items():
        base = plan["runs"][name][0].split("/")[0]
        run = root / base
        write_run(run, render, timeout_s=timeout_s)
        write_shard_map(run)
        if name == "default_900s":
            rewrite_json(run / "batch-shards.json",
                         lambda doc: doc["shards"][0].update(launched_at="2026-12-14T22:58:06.482127+00:00"))
        (root / plan["runs"][name][0]).write_text(lp.request_text(
            lp.build_request(render, timeout_s=timeout_s, job_timeout_s=job_timeout_s, write=False)))
    control = root / "control-unpinned"
    write_unpinned_control(control, render)
    (control / "control.request.json").write_text(lp.request_text(lp.build_request(
        render, timeout_s=300, job_timeout_s=600, thread_pin=None, units=lp.LOAD_PROBE_UNITS[:4], write=False)))
    local = root / "control-local"
    local.mkdir()
    write_run(local, render)
    report = json.loads((local / "report.json").read_text())
    report["backend"] = "local"
    report["units"] = [report["units"][1]]
    report["environment"] = {"backend": "local", "engine": "ngspice", "engine_version": "47",
                             "klt_version": "0.10.5.dev9", "max_workers": 1,
                             "ngspice_binary": "/home/someone/.local/bin/ngspice"}
    for row in report["units"]:
        row["duration_s"] += 70.0
        (local / row["id"] / "stdout.bin").write_text(
            (local / row["id"] / "stdout.bin").read_text()
            + "Using SPARSE 1.3 as Direct Linear Solver\nNo. of Data Rows : 221723\n"
              "Total analysis time (seconds) = 176.419\n")
    (local / "report.json").write_text(json.dumps(report))
    (local / "control.request.json").write_text(lp.request_text(lp.build_request(
        render, timeout_s=1800, job_timeout_s=1800, backend="local", units=(unit(1),), write=False)))
    canary = root / "canary"
    canary.mkdir()
    write_canary(canary)
    (canary / "canary.request.json").write_text(lp.request_text({"backend": "batch"}))
    statuses = root / "job-status"
    statuses.mkdir()
    for job_id, elapsed, state in (("aaaa1111", 156, "done"), ("bbbb2222", 157, "done"),
                                   ("cccc3333", 332, "failed"), ("ffff6666", 17, "done")):
        detail = "" if state == "done" else "job command exited 4"
        (statuses / f"klt-sim-{job_id}.txt").write_text(
            f"job: klt-sim-{job_id}  state: {state}\ndetail: {detail}\nelapsed_seconds: {elapsed}\n"
            "updated_at: 2026-12-14T23:00:53Z\ninstance: m7i.4xlarge (spot, us-east-1)\n")
    return plan


def report_shard_elapsed(root, plan, elapsed):
    """Give every pinned run's shard report an ``elapsed_seconds``."""
    for _, run_dir in plan["runs"].values():
        rewrite_report(root / run_dir, lambda doc: [shard.update(elapsed_seconds=elapsed)
                                                     for shard in doc["environment"]["remote"]["shards"]])


class LoadProbeRecordTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.plan = write_evidence(self.root)

    def tearDown(self):
        self._tmp.cleanup()

    def test_job_status_parses_one_listing(self):
        text = (self.root / "job-status" / "klt-sim-cccc3333.txt").read_text()
        self.assertEqual(lp.job_status(text),
                         {"job_id": "klt-sim-cccc3333", "state": "failed", "detail": "job command exited 4",
                          "elapsed_seconds": 332, "updated_at": "2026-12-14T23:00:53Z",
                          "instance_type": "m7i.4xlarge", "lifecycle": "spot", "region": "us-east-1"})
        self.assertIsNone(lp.job_status((self.root / "job-status" / "klt-sim-ffff6666.txt").read_text())["detail"])

    def test_log_progress_reads_how_far_a_deck_got(self):
        complete = (self.root / "pinned-1800s" / unit(1) / "stdout.bin").read_text()
        self.assertEqual(lp.log_progress(complete),
                         {"solver": None, "reference_values": 0, "data_rows": None, "analysis_s": None})
        partial = (self.root / "control-unpinned" / unit(1) / "stdout.bin").read_text()
        self.assertEqual(lp.log_progress(partial),
                         {"solver": "SPARSE 1.3", "reference_values": 2601, "data_rows": None, "analysis_s": None})
        local = (self.root / "control-local" / unit(1) / "stdout.bin").read_text()
        self.assertEqual(lp.log_progress(local),
                         {"solver": "SPARSE 1.3", "reference_values": 0, "data_rows": 221723, "analysis_s": 176.419})

    def test_record_qualifies_the_default_load_timeout_and_names_every_fleet_job(self):
        record = lp.build_record(self.root, self.plan)
        self.assertEqual((record["schema"], record["issue"], record["run_id"]),
                         (lp.RECORD_SCHEMA, 881, "20261214-224928-e2b033a4"))
        self.assertEqual(record["render"]["commit"], "e" * 40)
        self.assertEqual(record["render"]["extracted_analog_sha256"], "e" * 64)
        self.assertEqual(sorted(record["runs"]), ["default_900s", "pinned_1800s"])
        qualified = record["qualified"]
        self.assertEqual(qualified["run"], "default_900s")
        self.assertEqual((qualified["load_timeout_s"], qualified["load_default_timeout_s"],
                          qualified["job_timeout_s"], qualified["load_only_override"]), (900, 900, 6600, None))
        self.assertEqual(qualified["max_duration_s"], 107.5)
        self.assertEqual(qualified["margin"], round(900 / 107.5, 1))
        self.assertEqual((qualified["profile_ceiling_s"], qualified["profile_ceiling_source"]),
                         (7200.0, "fleet_config"))
        self.assertEqual(qualified["profile_ceiling_job_id"], "klt-sim-cccc3333")
        self.assertEqual((record["runs"]["pinned_1800s"]["shard_count"],
                          record["runs"]["pinned_1800s"]["launch_spread_s"]), (2, 0.02))
        self.assertEqual(qualified["runner"], {"ngspice_init": ["set num_threads=1"],
                                               "requested_max_workers": 4, "max_workers": 4,
                                               "max_units_per_job": 4, "max_concurrent_jobs": 4,
                                               "image_profile": "simlong"})
        self.assertEqual([job["job_id"] for job in record["jobs"]],
                         ["klt-sim-aaaa1111", "klt-sim-bbbb2222", "klt-sim-aaaa1111", "klt-sim-bbbb2222",
                          "klt-sim-cccc3333", "klt-sim-ffff6666"])
        first = record["jobs"][0]
        self.assertEqual((first["run"], first["instance_type"], first["state"], first["elapsed_seconds"]),
                         ("pinned_1800s", "m7i.4xlarge", "done", 156))
        self.assertAlmostEqual(first["wall_s"], 211.006)
        self.assertEqual(first["worker_pdk"], "open_pdks " + "f" * 40)
        self.assertEqual(first["pdk_stamp_comparison"], {"status": "match"})
        self.assertEqual(record["jobs"][4]["detail"], "job command exited 4")

    def test_record_keeps_the_reported_shard_elapsed_time_without_job_listings(self):
        report_shard_elapsed(self.root, self.plan, 154)
        del self.plan["job_status_dir"]
        record = lp.build_record(self.root, self.plan)
        pinned = record["jobs"][:4]
        self.assertEqual([job["elapsed_seconds"] for job in pinned], [154] * 4)
        self.assertAlmostEqual(pinned[0]["wall_s"], 211.006)
        self.assertNotIn("updated_at", pinned[0])
        self.assertEqual(lp.render_markdown(record).count("| done | 154 |"), 4)

    def test_record_keeps_a_listing_elapsed_time_over_the_reported_shard_time(self):
        report_shard_elapsed(self.root, self.plan, 154)
        record = lp.build_record(self.root, self.plan)
        self.assertEqual([job["elapsed_seconds"] for job in record["jobs"]], [156, 157, 156, 157, 332, 17])
        self.assertIn("| `klt-sim-aaaa1111` | pinned_1800s | 4 | m7i.4xlarge spot | done | 156 |",
                      lp.render_markdown(record))

    def test_record_compares_the_runner_with_the_workstation_control_and_the_unpinned_run(self):
        record = lp.build_record(self.root, self.plan)
        runner = record["canary_identity"]
        self.assertEqual(runner["ngspice_binary_sha256"], "b" * 64)
        self.assertEqual(runner["ngspice_banner"], ["** ngspice-47 : Circuit level simulation program",
                                                    "** Compiled with KLU Direct Linear Solver",
                                                    "** Creation Date: Fri Nov 13 23:19:32 UTC 2026"])
        self.assertEqual(runner["cpu_model"], "Intel(R) Xeon Platinum 8488C")
        self.assertIsNone(runner["omp_num_threads"])
        self.assertEqual(runner["job_ceiling"], {"job_bound_s": 300.0, "max_job_seconds": 3600.0,
                                                 "max_job_seconds_source": "fleet_config"})
        self.assertEqual(runner["engine_build_comparison"], {"status": "match", "digest": "mismatch"})
        self.assertEqual(runner["client_ngspice_binary_sha256"], "a" * 64)
        self.assertIsNone(runner["ami_id"])
        control = record["workstation_control"]
        self.assertEqual(list(control["units"]), [unit(1)])
        self.assertEqual(control["units"][unit(1)]["duration_s"], 171.5)
        self.assertEqual(control["units"][unit(1)]["log"]["data_rows"], 221723)
        self.assertNotIn("client_ngspice_binary_sha256", control)
        self.assertNotIn("ngspice_binary", control["execution"])
        unpinned = record["unpinned_control"]
        self.assertEqual(unpinned["job_id"], "klt-sim-cccc3333")
        self.assertEqual(unpinned["max_workers"], 4)
        self.assertNotIn("ngspice_init", unpinned["request"]["options"])
        row = unpinned["units"][unit(1)]
        self.assertEqual((row["status"], row["timed_out"], row["spiceinit"]), ("timeout", True, None))
        self.assertEqual(row["log"]["reference_values"], 2601)
        self.assertEqual(unpinned["worker_omp_num_threads"], None)

    def test_record_uses_rendered_defaults_for_the_load_only_override(self):
        self.plan.update(qualified="pinned_1800s", load_default_timeout_s=1800)
        rendered = self.root / "render" / "request.json"
        rewrite_json(rendered, lambda doc: doc["decks"][-1].update(timeout_s=180))
        record = lp.build_record(self.root, self.plan)
        qualified = record["qualified"]
        self.assertEqual(qualified["load_default_timeout_s"], 900)
        self.assertEqual(qualified["load_only_override"], 1800)
        self.assertIn("1800 s (load-only override of the 900 s default).", lp.render_markdown(record))

    def test_record_keeps_the_replay_default_when_the_qualification_runs_under_it(self):
        def redefault(doc):
            doc["options"]["timeout_s"] = 1800
            for deck in doc["decks"]:
                if deck["id"] in lp.LOAD_PROBE_UNITS:
                    deck["timeout_s"] = 1800
        rewrite_json(self.root / "render" / "request.json", redefault)
        record = lp.build_record(self.root, self.plan)
        qualified = record["qualified"]
        self.assertEqual((qualified["run"], qualified["load_timeout_s"], qualified["load_default_timeout_s"],
                          qualified["load_only_override"]), ("default_900s", 900, 1800, None))
        self.assertEqual((qualified["margin"], qualified["max_duration_s"]), (round(900 / 107.5, 1), 107.5))
        text = lp.render_markdown(record)
        self.assertIn("- Per-unit load timeout: 900 s (qualification budget; the request's 1800 s default "
                      "needs no load-only override).", text)
        self.assertNotIn("override of the", text)

    def test_record_rejects_mixed_rendered_load_defaults(self):
        rendered = self.root / "render" / "request.json"
        rewrite_json(rendered, lambda doc: doc["decks"][0].update(timeout_s=1800))
        with self.assertRaisesRegex(ValueError, "rendered load-probe decks must share one default timeout"):
            lp.build_record(self.root, self.plan)

    def test_record_cli_requires_stdout_for_qualification_and_controls(self):
        plan_path = self.root / "plan.json"
        plan_path.write_text(json.dumps(self.plan))
        json_out = self.root / "record.json"
        md_out = self.root / "record.md"
        for run, uid in (("pinned-default-900s", unit()), ("control-unpinned", unit()),
                         ("control-local", unit(1))):
            with self.subTest(run=run):
                log = self.root / run / uid / "stdout.bin"
                original = log.read_bytes()
                log.unlink()
                try:
                    stderr = io.StringIO()
                    with redirect_stderr(stderr), self.assertRaises(SystemExit) as exit_status:
                        lp.main(["record", str(plan_path), "--json-out", str(json_out), "--md-out", str(md_out)])
                    self.assertEqual(exit_status.exception.code, 1)
                    self.assertIn(run, stderr.getvalue())
                    self.assertIn(f"{uid}/stdout.bin", stderr.getvalue())
                    self.assertFalse(json_out.exists())
                    self.assertFalse(md_out.exists())
                finally:
                    log.write_bytes(original)

    def test_record_refuses_a_run_that_did_not_complete(self):
        (self.root / "pinned-1800s" / unit(3) / "unit.json").unlink()
        with self.assertRaises(ValueError):
            lp.build_record(self.root, self.plan)

    def test_record_refuses_a_matching_one_unit_request_and_report(self):
        for request, run in self.plan["runs"].values():
            rewrite_json(self.root / request, lambda doc: doc.update(decks=doc["decks"][:1]))
            rewrite_report(self.root / run, lambda doc: doc.update(units=doc["units"][:1]))
        with self.assertRaisesRegex(ValueError, "all eight load-probe units exactly once"):
            lp.build_record(self.root, self.plan)

    def test_record_rejects_duplicate_and_oversized_shard_membership(self):
        run = self.root / "pinned-default-900s"
        with (run / "report.json").open() as handle:
            original = json.load(handle)
        for duplicate, message in ((True, "memberships"), (False, "shard exceeds")):
            with self.subTest(message=message):
                (run / "report.json").write_text(json.dumps(original))

                def change(report):
                    first, second = report["environment"]["remote"]["shards"]
                    first["unit_ids"].append(second["unit_ids"][0] if duplicate else second["unit_ids"].pop(0))

                rewrite_report(run, change)
                with self.assertRaisesRegex(ValueError, message):
                    lp.build_record(self.root, self.plan)

    def test_record_checks_unit_budget_from_completion_and_elapsed_time(self):
        request_path, run_dir = self.plan["runs"]["default_900s"]
        request = self.root / request_path
        run = self.root / run_dir
        rewrite_json(request, lambda doc: doc["decks"][0].update(timeout_s=1))
        with self.assertRaisesRegex(ValueError, "completion record timeout differs"):
            lp.build_record(self.root, self.plan)
        rewrite_json(run / unit() / "unit.json", lambda doc: doc["key"].update(timeout_s=1))
        with self.assertRaisesRegex(ValueError, "elapsed time 100.5 does not fit the 1 s limit"):
            lp.build_record(self.root, self.plan)

    def test_record_checks_job_budget_and_observed_worker_count(self):
        request_path, run_dir = self.plan["runs"]["default_900s"]
        request = self.root / request_path
        rewrite_json(request, lambda doc: doc["batch"].update(job_timeout_s=2))
        with self.assertRaisesRegex(ValueError, "elapsed time 156 does not fit the 2 s limit"):
            lp.build_record(self.root, self.plan)
        rewrite_json(request, lambda doc: doc["batch"].update(job_timeout_s=6600))
        rewrite_report(self.root / run_dir, lambda report: report["environment"].update(max_workers=5))
        with self.assertRaisesRegex(ValueError, "observed worker count 5"):
            lp.build_record(self.root, self.plan)

    def test_record_checks_the_shard_map_request_digest(self):
        request_path, run_dir = self.plan["runs"]["default_900s"]
        request = self.root / request_path
        shard_map = self.root / run_dir / "batch-shards.json"
        submitted = json.loads(request.read_text())
        submitted["batch"].pop("max_concurrent_jobs")
        submitted["batch"].pop("capacity_wait_s")
        digest = sha(json.dumps(submitted, sort_keys=True, separators=(",", ":")))
        rewrite_json(shard_map, lambda doc: doc.update(request_sha256=digest))
        lp.build_record(self.root, self.plan)
        rewrite_json(request, lambda doc: doc["batch"].update(job_timeout_s=6700))
        with self.assertRaisesRegex(ValueError, "shard map request_sha256 differs"):
            lp.build_record(self.root, self.plan)

    def test_record_checks_each_init_file_and_both_deck_controls(self):
        run = self.root / "pinned-default-900s"
        pin = run / unit(5) / ".spiceinit"
        for contents in (None, "set num_threads=2\n"):
            with self.subTest(contents=contents):
                if contents is None:
                    pin.unlink()
                else:
                    pin.write_text(contents)
                with self.assertRaisesRegex(ValueError, f"{unit(5)}: observed .spiceinit differs"):
                    lp.build_record(self.root, self.plan)
        pin.write_text(lp.THREAD_PIN + "\n")
        for name in ("control-unpinned", "control-local"):
            with self.subTest(control=name):
                report = (self.root / name / "report.json").read_text()
                rewrite_report(self.root / name, lambda doc: doc["units"][0].update(deck_sha256="other"))
                with self.assertRaisesRegex(ValueError, "the executed deck differs"):
                    lp.build_record(self.root, self.plan)
                (self.root / name / "report.json").write_text(report)

    def test_record_keeps_reference_and_timing_with_each_run(self):
        reference = {"execution": {"backend": "local"}, "results": {}}
        for index, uid in enumerate(lp.LOAD_PROBE_UNITS):
            bench, corner = uid.split("__")
            reference["results"].setdefault(bench, {})[corner] = {
                "measurements": {"vout_pre": 8.3, "pgood_min": index + 0.5}}
        archive = self.root / "archive.json"
        archive.write_text(json.dumps(reference))
        first = self.root / "pinned-1800s"
        (first / unit() / "stdout.bin").write_text("vout_pre = 9.1\npgood_min = 0.5\n")
        rewrite_report(first, lambda doc: doc["units"][1].update(duration_s=140))
        record = lp.build_record(self.root, self.plan, reference=archive)
        self.assertEqual(record["runs"]["pinned_1800s"]["reference"]["equal_count"], 7)
        self.assertEqual(record["runs"]["default_900s"]["reference"]["equal_count"], 8)
        self.assertEqual(record["workstation_control"]["reference"]["equal_count"], 1)
        self.assertEqual(record["qualified"]["max_duration_s"], 107.5)
        text = lp.render_markdown(record)
        self.assertIn("`pinned_1800s`: 7 of 8", text)
        self.assertIn("`default_900s`: 8 of 8", text)
        self.assertIn(f"| `{unit(1)}` | 101.5 | 171.5 |", text)

    def test_markdown_carries_the_qualified_request_the_units_and_the_runner(self):
        text = lp.render_markdown(lp.build_record(self.root, self.plan))
        self.assertIn("Per-unit load timeout: 900 s (the request's default; no load-only override).", text)
        self.assertIn("Job bound: 6600 s on the `simlong` profile. Job `klt-sim-cccc3333` "
                      "reports a 7200 s ceiling from `fleet_config`.", text)
        self.assertIn("2 jobs of at most 4 units launched within 0.027 s of each other.", text)
        self.assertIn("`options.ngspice_init = [\"set num_threads=1\"]`", text)
        self.assertIn("| Unit | Deck SHA-256 | `pinned_1800s` job | s | `default_900s` job | s |", text)
        self.assertIn(f"| `{unit(0)}` | `{sha('* deck ' + unit(0) + chr(10))[:12]}` | `klt-sim-aaaa1111` | 100.5 |"
                      " `klt-sim-aaaa1111` | 100.5 |", text)
        self.assertIn("| `klt-sim-cccc3333` | control-unpinned | 4 | m7i.4xlarge spot | failed | 332 |", text)
        self.assertIn("| Collected `.spiceinit` | `[\"set num_threads=1\"]` | `[\"set num_threads=1\"]` |", text)
        self.assertIn("Job `klt-sim-ffff6666` used the `sim` profile.", text)
        self.assertIn(f"| ngspice binary SHA-256 | `{'b' * 64}` | `{'a' * 64}` |", text)
        self.assertIn("| ngspice binary SHA-256 | - | - |", text)
        self.assertIn("no fleet job carries an AMI ID", text)


if __name__ == "__main__":
    unittest.main()
