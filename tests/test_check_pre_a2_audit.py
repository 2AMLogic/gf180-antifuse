"""Tests for scripts/check_pre_a2_audit.py and the retirement it records
(issue #820; unittest, also runs under pytest).

The committed audit passes. On fixture trees the check rejects a changed or
unlisted pre-A2 artifact, an unclassified or stale reader, a graded signoff
row that rests on a pre-A2 artifact and a historical pin on a file the audit
does not freeze. On the repository itself, the timing and gate-level runners
and the layout attestation refuse to regenerate a pre-A2 selection before
they start a tool; the P&R, DRC, LVS and synthesis runners are covered on
fixtures by tests/test_pnr_runner_selectors.py and tests/test_staged_synth.py.
"""
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_pre_a2_audit as audit  # noqa: E402

GDS = "rtl/pnr/antifuse_digital_top.gds"
A2_GDS = "rtl/pnr/a2/antifuse_digital_top.gds"
RUNNER = "rtl/pnr/run_drc.sh"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write(path: Path, content) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, bytes):
        path.write_bytes(content)
    else:
        path.write_text(content if isinstance(content, str) else json.dumps(content, indent=2) + "\n")


def envelope(layout: str, data: bytes) -> dict:
    return {"status": "clean", "file": {"path": layout, "scope": "repo"},
            "provenance": {"input": {"content_hash": "sha256:" + sha(data), "role": "layout"}}}


class FixtureTree(unittest.TestCase):
    """One pre-A2 route and its post-A2 neighbour, a runner, a manifest and the audit."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        write(self.root / GDS, b"pre-A2 route")
        write(self.root / A2_GDS, b"post-A2 route")
        write(self.root / "rtl/pnr/antifuse_digital_top.drc.json", envelope(GDS, b"pre-A2 route"))
        write(self.root / "rtl/pnr/a2/antifuse_digital_top.drc.json", envelope(A2_GDS, b"post-A2 route"))
        write(self.root / RUNNER, "D=rtl/pnr${SEL:+/$SEL}\n")
        self.manifest = {
            "evidence": {"3.digital": {"file": "rtl/pnr/a2/antifuse_digital_top.drc.json",
                                       "content_hash": "sha256:" + sha(b"post-A2 route")}},
            "historical_evidence": {"3.digital": {"file": "rtl/pnr/antifuse_digital_top.drc.json",
                                                  "content_hash": "sha256:" + sha(b"pre-A2 route")}},
        }
        self.audit = {
            "schema": "pre-a2-audit/1",
            "artifact_groups": [{
                "name": "pre-A2 N = 32 route",
                "verify": [{"command": "rtl/pnr/run_drc.sh --check", "result": "exit 0"}],
                "files": {name: sha((self.root / name).read_bytes())
                          for name in (GDS, "rtl/pnr/antifuse_digital_top.drc.json")},
            }],
            "readers": {
                RUNNER: {"role": "replay-only runner", "note": "a plain run without --a2 exits 2"},
                audit.MANIFEST: {"role": "pin", "note": "historical_evidence only"},
                audit.AUDIT: {"role": "audit", "note": "this record"},
            },
        }
        self.save()

    def save(self):
        write(self.root / audit.MANIFEST, self.manifest)
        write(self.root / audit.AUDIT, self.audit)

    def errors(self):
        self.save()
        return audit.check(self.root)

    def assert_one_error(self, text):
        errs = self.errors()
        self.assertEqual(len(errs), 1, errs)
        self.assertIn(text, errs[0])


class AuditCheckTests(FixtureTree):
    def test_fixture_tree_passes(self):
        self.assertEqual(self.errors(), [])

    def test_changed_artifact_is_rejected(self):
        write(self.root / GDS, b"rerouted")
        self.assert_one_error(f"pre-A2 artifact {GDS} changed")

    def test_missing_artifact_is_rejected(self):
        (self.root / GDS).unlink()
        self.assert_one_error(f"pre-A2 artifact {GDS} is unreadable")

    def test_unlisted_file_in_a_pre_a2_directory_is_rejected(self):
        write(self.root / "rtl/pnr/antifuse_digital_top.def", "DESIGN antifuse_digital_top ;\n")
        self.assert_one_error("rtl/pnr/antifuse_digital_top.def is in a pre-A2 build directory")

    def test_files_of_a_post_a2_directory_and_scripts_are_not_artifacts(self):
        write(self.root / "rtl/pnr/a2/antifuse_digital_top.def", "DESIGN antifuse_digital_top ;\n")
        write(self.root / "rtl/pnr/n3/a2_u70/antifuse_digital_top.gds", b"trial")
        write(self.root / "rtl/pnr/notes.md", "prose\n")
        self.assertEqual(self.errors(), [])

    def test_group_without_a_verification_is_rejected(self):
        self.audit["artifact_groups"][0]["verify"] = []
        self.assert_one_error("records no way to verify it")

    def test_unclassified_reader_is_rejected(self):
        for name, text in (
                ("scripts/size.py", f'GDS = "{GDS}"\n'),                       # a literal artifact
                ("rtl/run.sh", "PNR_DIR=rtl/pnr\nNET=$PNR_DIR/top.v\n"),        # a composed path
                ("layout/place.py", 'D = ROOT / "rtl" / "pnr"\n'),              # a path join
                ("rtl/char.py", 'FV = COCOTB / "report_digital_top_sdf.json"\n'),  # a report basename
                ("rtl/n3.sh", "STA_DIR=rtl/sta/n3\n")):
            with self.subTest(name=name):
                write(self.root / name, text)
                self.assert_one_error(f"{name} names a pre-A2 digital artifact or build directory")
                (self.root / name).unlink()

    def test_post_a2_and_script_references_are_not_readers(self):
        write(self.root / "layout/place.py",
              'GDS = "rtl/pnr/a2/antifuse_digital_top.gds"\nN3 = "rtl/pnr/n3/a2/antifuse_digital_top.gds"\n'
              'TRIAL = "rtl/sta/n3/a2_u70/inputs.sha256"\nREPORT = "report_digital_top_sdf_a2.json"\n'
              '# checked by rtl/pnr/run_lvs.sh and rtl/sta/run_sta.sh; see rtl/README.md\n')
        self.assertEqual(self.errors(), [])

    def test_markdown_is_not_a_reader(self):
        write(self.root / "rtl/README.md", f"The pre-A2 route is `{GDS}`.\n")
        self.assertEqual(self.errors(), [])

    def test_stale_reader_entry_is_rejected(self):
        write(self.root / RUNNER, "D=rtl/pnr/a2\n")
        self.assert_one_error(f"reader {RUNNER} no longer names a pre-A2 artifact")

    def test_reader_needs_a_known_role_and_a_note(self):
        for entry in ({"role": "active", "note": "x"}, {"role": "pin", "note": ""}, "pin"):
            with self.subTest(entry=entry):
                self.audit["readers"][RUNNER] = entry
                self.assert_one_error(f"reader {RUNNER} needs a role")

    def test_graded_row_citing_a_pre_a2_artifact_is_rejected(self):
        self.manifest["evidence"]["3.digital"] = self.manifest["historical_evidence"]["3.digital"]
        errs = self.errors()
        self.assertEqual(len(errs), 2, errs)  # the envelope, and the GDS it checked
        self.assertTrue(all("evidence['3.digital'] is a graded row resting on the pre-A2 artifact" in e
                            for e in errs), errs)

    def test_graded_row_whose_envelope_checked_a_pre_a2_input_is_rejected(self):
        # a new envelope, outside the pre-A2 directories, that checked the pre-A2 GDS
        write(self.root / "layout/erc/report.json", envelope(GDS, b"pre-A2 route"))
        self.manifest["evidence"]["11.digital"] = [
            {"file": "layout/erc/report.json", "content_hash": "sha256:" + sha(b"pre-A2 route")}]
        self.audit["readers"]["layout/erc/report.json"] = {"role": "pin", "note": "fixture"}
        self.assert_one_error(f"evidence['11.digital'][0] is a graded row resting on the pre-A2 artifact {GDS}")

    def test_graded_row_bound_to_a_pre_a2_gds_pin_is_rejected(self):
        self.manifest["evidence"]["4.digital"] = {
            "file": "rtl/pnr/a2/antifuse_digital_top.drc.json",
            "content_hash": "sha256:" + sha(b"post-A2 route"), "gds": GDS, "gds_pin": GDS + ".lvs.sha256"}
        self.assert_one_error(f"evidence['4.digital'] is a graded row resting on the pre-A2 artifact {GDS}")

    def test_a_pre_a2_path_is_recognized_however_it_is_spelled(self):
        (self.root / "route").symlink_to(self.root / "rtl/pnr")
        self.audit["readers"]["layout/erc/report.json"] = {"role": "pin", "note": "fixture"}
        for spelling in (f"./{GDS}", f"rtl/pnr/a2/../{Path(GDS).name}", f"rtl//pnr/{Path(GDS).name}",
                         f"route/{Path(GDS).name}", str(self.root / GDS)):
            with self.subTest(spelling=spelling, cited_by="manifest"):
                self.manifest["evidence"] = {"4.digital": {
                    "file": "rtl/pnr/a2/antifuse_digital_top.drc.json", "gds": spelling}}
                write(self.root / "layout/erc/report.json", envelope(GDS, b"pre-A2 route"))
                self.assert_one_error(
                    f"evidence['4.digital'] is a graded row resting on the pre-A2 artifact {GDS}")
            with self.subTest(spelling=spelling, cited_by="envelope"):
                # the coarse reader scan needs the literal name; keep it in the envelope's note
                write(self.root / "layout/erc/report.json", {**envelope(spelling, b"pre-A2 route"), "note": GDS})
                self.manifest["evidence"] = {"11.digital": [{"file": "layout/erc/report.json"}]}
                self.assert_one_error(
                    f"evidence['11.digital'][0] is a graded row resting on the pre-A2 artifact {GDS}")

    def test_a_path_outside_the_repository_is_rejected(self):
        with tempfile.NamedTemporaryFile(suffix=".gds") as outside:
            (self.root / "link.gds").symlink_to(outside.name)
            for section in ("evidence", "historical_evidence"):
                for spelling in (outside.name, "../elsewhere.gds", "link.gds"):
                    with self.subTest(section=section, spelling=spelling):
                        row = self.manifest[section]["3.digital"]
                        row["gds"] = spelling
                        self.assert_one_error(f"{section}['3.digital']: {spelling} is outside the repository")
                        del row["gds"]

    def test_historical_row_bound_to_an_unfrozen_gds_is_rejected(self):
        self.manifest["historical_evidence"]["3.digital"]["gds"] = A2_GDS
        self.assert_one_error(f"historical_evidence['3.digital'] cites {A2_GDS}")

    def test_historical_pin_on_an_unfrozen_file_is_rejected(self):
        # keep the frozen row, and add one whose file the audit does not list
        self.manifest["historical_evidence"]["2.digital"] = {
            "file": "rtl/pnr/a2/antifuse_digital_top.drc.json",
            "content_hash": "sha256:" + sha(b"post-A2 route")}
        self.assert_one_error("historical_evidence['2.digital'] cites rtl/pnr/a2/antifuse_digital_top.drc.json, "
                              "which signoff/pre-a2-audit.json does not freeze")

    def test_unreadable_audit_fails_closed(self):
        (self.root / audit.AUDIT).write_text("{")
        errs = audit.check(self.root)
        self.assertEqual(len(errs), 1, errs)
        self.assertIn("unreadable", errs[0])
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(audit.main([str(self.root)]), 1)
        self.assertIn("FAIL", out.getvalue())


class CommittedAuditTests(unittest.TestCase):
    def test_committed_audit_passes(self):
        self.assertEqual(audit.check(ROOT), [])

    def test_every_pre_a2_row_of_the_manifest_has_a_post_a2_or_no_citation(self):
        manifest = json.loads((ROOT / audit.MANIFEST).read_text())
        historical = set(manifest["historical_evidence"])
        self.assertEqual(historical, {f"{n}.digital" for n in (1, 2, 3, 4, 7, 8, 11)})
        # every historical row but characterization now has post-A2 evidence
        self.assertEqual(historical - set(manifest["evidence"]), {"8.digital"})

    def test_runners_refuse_to_regenerate_a_pre_a2_selection(self):
        """On the repository: exit 2 before any tool starts, and nothing changes."""
        with tempfile.TemporaryDirectory() as tmp:
            called = Path(tmp) / "called"
            stub = Path(tmp) / "klt"
            stub.write_text(f'#!/bin/sh\necho "$@" >> "{called}"\n')
            stub.chmod(0o755)
            env = dict(os.environ, KLT_CMD=str(stub))
            for argv in (["rtl/sta/run_sta.sh"], ["rtl/sta/run_sta.sh", "--n3"],
                         ["rtl/run_gate_sim.sh"], ["rtl/run_gate_sim.sh", "--sdf"],
                         ["rtl/run_gate_sim.sh", "--n3"], ["rtl/run_gate_sim.sh", "--n3", "--sdf"],
                         [sys.executable, "-I", "rtl/pnr/attest.py", "rtl/pnr"]):
                with self.subTest(argv=argv):
                    result = subprocess.run(argv, cwd=ROOT, env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertFalse(called.exists(), "a tool was started")
                    if argv[0] != sys.executable:
                        self.assertIn("pre-A2 evidence and", result.stderr)
                        self.assertIn("--a2", result.stderr)
        self.assertEqual(audit.check(ROOT), [])

    def test_pre_a2_layout_attestation_still_derives_from_its_route(self):
        for build in ("rtl/pnr", "rtl/pnr/a2"):
            with self.subTest(build=build):
                result = subprocess.run([sys.executable, "-I", "rtl/pnr/attest.py", "--check", build],
                                        cwd=ROOT, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
