"""Tests for scripts/check_signoff_pins.py (unittest; also runs under pytest).

Covers the drift cases `klt signoff --check` and verify.sh cannot see: a
stale manifest pin on a row that already grades check_failed, one part of a
compound citation drifting, and the named input artifact changing bytes
(issue #443); plus the #453 extension -- every `supporting_evidence` entry
pinning its own file's bytes offline, and main() failing closed on an
unreadable/invalid manifest without a traceback.
"""
import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import check_signoff_pins as csp  # noqa: E402

GDS = "layout/cell_candidate1/cell_candidate1.gds"
SIM_REPORT = "sim/probe/report.json"
RTL = "rtl/top.v"
RTL_BYTES = b"module top; endmodule\n"


def sha(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def write(path: Path, doc) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=2) + "\n")


def envelope(input_hash: str, style: str = "file", status: str = "clean") -> dict:
    """A minimal klt envelope naming GDS as its input.

    style: 'file' (DRC/ERC top-level file), 'layout' (LVS top-level layout),
    'provenance' (generic attestation provenance.input.path).
    """
    prov = {"input": {"content_hash": input_hash, "role": "layout"}}
    doc = {"schema_version": 1, "status": status, "provenance": prov}
    if style == "file":
        doc["file"] = {"path": GDS, "scope": "repo"}
    elif style == "layout":
        doc["layout"] = {"path": GDS, "scope": "repo"}
    elif style == "provenance":
        prov["input"]["path"] = {"path": GDS, "scope": "repo"}
    else:
        raise ValueError(style)
    return doc


def build_tree(td, gds_bytes=b"gds-bytes", evidence=None, supporting=None) -> Path:
    root = Path(td)
    (root / GDS).parent.mkdir(parents=True, exist_ok=True)
    (root / GDS).write_bytes(gds_bytes)
    h = sha(gds_bytes)
    write(root / "layout/cell_candidate1/drc_native_report.json",
          envelope(h, "file", status="violations"))
    write(root / "layout/cell_candidate1/lvs_report.json", envelope(h, "layout"))
    write(root / "layout/cell_candidate1/erc_report.json", envelope(h, "file"))
    attestation = envelope(h, "provenance")
    attestation["attestation"] = {"checks": [
        {"check": "present", "role": "source", "path": RTL, "passed": True, "content_hash": sha(RTL_BYTES)},
        {"check": "command", "role": "freshness", "argv": ["true"], "exit_status": 0, "passed": True}]}
    write(root / "signoff/attestations/item-1-digital.json", attestation)
    (root / RTL).parent.mkdir(parents=True, exist_ok=True)
    (root / RTL).write_bytes(RTL_BYTES)
    write(root / SIM_REPORT, {"v": 1})
    if evidence is None:
        evidence = {
            "3.analog": {"file": "layout/cell_candidate1/drc_native_report.json",
                         "content_hash": h},
            "4.analog": {"file": "layout/cell_candidate1/lvs_report.json",
                         "content_hash": h},
            "1.digital": {"file": "signoff/attestations/item-1-digital.json",
                          "content_hash": h},
            "11.analog": [
                {"file": "layout/cell_candidate1/erc_report.json", "content_hash": h},
                {"file": "layout/cell_candidate1/lvs_report.json", "content_hash": h},
            ],
        }
    if supporting is None:
        drc = root / "layout/cell_candidate1/drc_native_report.json"
        supporting = [
            {"file": SIM_REPORT, "kind": "sim",
             "content_hash": sha((root / SIM_REPORT).read_bytes())},
            {"file": "layout/cell_candidate1/drc_native_report.json", "kind": "drc",
             "content_hash": sha(drc.read_bytes())},
        ]
    write(root / "signoff/manifest.json",
          {"block": "gf180-antifuse", "kind": "mixed-signal", "evidence": evidence,
           "supporting_evidence": supporting})
    return root


class FunctionalSourceTests(unittest.TestCase):
    def test_sdf_pin_binds_both_simulator_provenance_and_fresh_timing_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            sdf = Path(directory) / "routed.sdf"
            sdf.write_bytes(b"(DELAYFILE)")
            digest = hashlib.sha256(sdf.read_bytes()).hexdigest()
            pin = {"sdf_sha256": digest}
            report = {"provenance": {"sdf_sha256": digest}}
            csp.verify_routed_sdf(pin, report, sdf)
            report["provenance"]["sdf_sha256"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "reported SDF digest"):
                csp.verify_routed_sdf(pin, report)
            report["provenance"]["sdf_sha256"] = digest
            sdf.write_bytes(b"(changed timing)")
            with self.assertRaisesRegex(ValueError, "normalized SDF"):
                csp.verify_routed_sdf(pin, report, sdf)

    def test_combined_pin_binds_local_source_and_both_external_models(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            netlist = root / "routed.v"
            netlist.write_bytes(b"module routed; endmodule")
            digests = [sha(data)[7:] for data in (b"primitives", b"models", netlist.read_bytes())]
            sources = [{"scope": "external", "path": None, "sha256": h} for h in digests[:2]]
            sources.append({"scope": "repo", "path": netlist.name, "sha256": digests[2]})
            report = {"environment": {"sources": sources}}
            expected = sha((digests[1] + digests[0] + digests[2]).encode("ascii"))
            self.assertEqual(csp._functional_source_hash(root, report, [1, 0, 2]), expected)
            with self.assertRaisesRegex(ValueError, "every source"):
                csp._functional_source_hash(root, report, [1, 0, 0])
            sources[0]["sha256"] = sha(b"different model")[7:]
            self.assertNotEqual(csp._functional_source_hash(root, report, [1, 0, 2]), expected)
            netlist.write_bytes(b"different netlist")
            with self.assertRaisesRegex(ValueError, "routed.v differs"):
                csp._functional_source_hash(root, report, [1, 0, 2])


class LvsGdsPinTests(unittest.TestCase):
    """4.digital must bind the LVS citation to the routed GDS bytes."""

    def tree(self, td, pin_bytes=b"gds-bytes", cite=True):
        h = sha(b"gds-bytes")
        pin = "rtl/pnr/top.gds.lvs.sha256"
        (Path(td) / pin).parent.mkdir(parents=True, exist_ok=True)
        (Path(td) / pin).write_text(f"{sha(pin_bytes)[7:]}  top.gds\n")
        part = {"file": "layout/cell_candidate1/lvs_report.json", "content_hash": h}
        if cite:
            part.update({"gds": GDS, "gds_pin": pin})
        return build_tree(td, evidence={"4.digital": part})

    def test_matching_pin_passes(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertEqual(csp.check_pins(self.tree(td)), [])

    def test_mismatched_pin_fails(self):
        with tempfile.TemporaryDirectory() as td:
            errs = csp.check_pins(self.tree(td, pin_bytes=b"previous-route"))
            self.assertEqual(len(errs), 1)
            self.assertIn("re-run rtl/pnr/run_lvs.sh", errs[0])

    def test_citation_without_gds_pin_fails(self):
        with tempfile.TemporaryDirectory() as td:
            errs = csp.check_pins(self.tree(td, cite=False))
            self.assertEqual(len(errs), 1)
            self.assertIn("gds_pin", errs[0])

    def test_gds_and_sidecar_of_another_route_fail(self):
        """The two agree with each other, and neither is what the report compared."""
        with tempfile.TemporaryDirectory() as td:
            root = self.tree(td)
            other = root / "rtl/pnr/other.gds"
            other.write_bytes(b"other-route")
            (root / "rtl/pnr/other.gds.lvs.sha256").write_text(f"{sha(b'other-route')[7:]}  other.gds\n")
            m = json.loads((root / "signoff/manifest.json").read_text())
            for prefix in ("", "./"):
                with self.subTest(prefix=prefix):
                    m["evidence"]["4.digital"].update(
                        {"gds": f"{prefix}rtl/pnr/other.gds", "gds_pin": f"{prefix}rtl/pnr/other.gds.lvs.sha256"})
                    write(root / "signoff/manifest.json", m)
                    errs = csp.check_pins(root)
                    self.assertEqual(len(errs), 1, errs)
                    self.assertIn("is not the layout layout/cell_candidate1/lvs_report.json compared", errs[0])

    def test_rerouted_gds_with_a_refreshed_sidecar_fails(self):
        """The path is the report's own, the bytes are not the ones it compared."""
        with tempfile.TemporaryDirectory() as td:
            root = self.tree(td, pin_bytes=b"rerouted")
            (root / GDS).write_bytes(b"rerouted")
            citation = json.loads((root / "signoff/manifest.json").read_text())["evidence"]["4.digital"]
            with self.assertRaisesRegex(ValueError, "lvs_report.json compared sha256:"):
                csp.verify_lvs_gds_pin(root, citation)

    def test_committed_citation_rejects_the_pre_a2_layout(self):
        manifest = json.loads((ROOT / "signoff/manifest.json").read_text())
        graded, historical = (manifest[s]["4.digital"] for s in ("evidence", "historical_evidence"))
        csp.verify_lvs_gds_pin(ROOT, graded)
        csp.verify_lvs_gds_pin(ROOT, historical)
        mixed = {**graded, **{key: "./" + historical[key] for key in ("gds", "gds_pin")}}
        with self.assertRaisesRegex(ValueError, "is not the layout rtl/pnr/a2/"):
            csp.verify_lvs_gds_pin(ROOT, mixed)

    def test_paths_resolve_from_the_repository_root(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.tree(Path(td) / "repo")
            outside = Path(td) / "outside.gds"
            outside.write_bytes(b"gds-bytes")
            citation = json.loads((root / "signoff/manifest.json").read_text())["evidence"]["4.digital"]
            csp.verify_lvs_gds_pin(root, {**citation, "gds": f"./rtl/../{GDS}"})
            (root / "link.gds").symlink_to(outside)
            for gds in ("../outside.gds", str(outside), "link.gds"):
                with self.subTest(gds=gds), self.assertRaisesRegex(ValueError, "outside the repository"):
                    csp.verify_lvs_gds_pin(root, {**citation, "gds": gds})


class RecordedFileTests(unittest.TestCase):
    """The graded 1.digital attestation must still describe the files it lists."""

    def test_edited_source_fails_offline(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            (root / RTL).write_bytes(RTL_BYTES.replace(b"top;", b"top; wire inverted;"))
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn(f"evidence['1.digital']: attested file {RTL} now hashes to", errs[0])
            self.assertIn("re-attest", errs[0])
            (root / RTL).unlink()
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn(f"attested file {RTL} unreadable", errs[0])

    def test_attestation_without_file_digests_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            path = root / "signoff/attestations/item-1-digital.json"
            doc = json.loads(path.read_text())
            doc["attestation"]["checks"].pop(0)
            write(path, doc)
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("records no file digest", errs[0])

    def test_historical_attestation_is_not_held_to_the_current_tree(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            m = json.loads((root / "signoff/manifest.json").read_text())
            m["historical_evidence"] = {"1.digital": m["evidence"].pop("1.digital")}
            write(root / "signoff/manifest.json", m)
            (root / RTL).write_bytes(b"module later; endmodule\n")
            self.assertEqual(csp.check_pins(root), [])


class GoodTreeTests(unittest.TestCase):
    def test_all_citation_styles_pass(self):
        """file (DRC/ERC), layout (LVS), provenance.input.path (attestations)
        and a compound citation all resolve and agree."""
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            self.assertEqual(csp.check_pins(root), [])


class PlaceAndRouteInputTests(unittest.TestCase):
    NETLIST = "rtl/synth/top_synth.v"
    PNR_REPORT = "rtl/pnr/top.pnr.report.json"
    GDS_HASH = sha(b"gds-bytes")

    def tree(self, td, netlist_bytes=b"module top; endmodule") -> Path:
        root = build_tree(td)
        path = root / self.NETLIST
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(netlist_bytes)
        write(root / self.PNR_REPORT, {
            "schema_version": 1, "status": "ok",
            "netlist": {"path": self.NETLIST, "scope": "repo"},
            "power": {"pdn": True, "tapcell_master": "filltie"},
            "provenance": {"input": {"content_hash": sha(netlist_bytes),
                                     "role": "netlist"}},
        })
        m = json.loads((root / "signoff/manifest.json").read_text())
        m["evidence"]["11.digital"] = [
            {"file": "layout/cell_candidate1/erc_report.json",
             "content_hash": self.GDS_HASH},
            {"file": self.PNR_REPORT, "content_hash": sha(netlist_bytes)},
            {"file": "layout/cell_candidate1/lvs_report.json",
             "content_hash": self.GDS_HASH},
        ]
        write(root / "signoff/manifest.json", m)
        return root

    def test_pnr_part_resolves_the_netlist_it_placed(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.tree(td)
            self.assertEqual(csp.check_pins(root), [])
            report = json.loads((root / self.PNR_REPORT).read_text())
            self.assertEqual(csp._input_ref(report), self.NETLIST)

    def test_moved_netlist_fails_with_part_index(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.tree(td)
            (root / self.NETLIST).write_bytes(b"module top; wire moved; endmodule")
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("11.digital", errs[0])
            self.assertIn("[1]", errs[0])
            self.assertIn(self.NETLIST, errs[0])

    def test_pnr_part_stale_pin_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.tree(td)
            m = json.loads((root / "signoff/manifest.json").read_text())
            m["evidence"]["11.digital"][1]["content_hash"] = self.GDS_HASH
            write(root / "signoff/manifest.json", m)
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("11.digital", errs[0])
            self.assertIn("re-pin or regenerate", errs[0])

    def test_pnr_part_without_netlist_path_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = self.tree(td)
            p = root / self.PNR_REPORT
            doc = json.loads(p.read_text())
            doc.pop("netlist")
            p.write_text(json.dumps(doc, indent=2) + "\n")
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("no input path", errs[0])


class StalePinTests(unittest.TestCase):
    def test_historical_pin_is_checked_after_credit_is_withdrawn(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            path = root / "signoff/manifest.json"
            manifest = json.loads(path.read_text())
            citation = manifest["evidence"].pop("1.digital")
            manifest["historical_evidence"] = {"1.digital": citation}
            write(path, manifest)
            self.assertEqual(csp.check_pins(root), [])
            citation["content_hash"] = "sha256:" + "0" * 64
            write(path, manifest)
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("historical_evidence['1.digital']", errs[0])

    def test_stale_pin_on_failing_row_is_reported(self):
        """The #443 case: a row whose envelope grades check_failed renders no
        citation in report.json, so the grader's --check misses a stale pin."""
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            m = json.loads((root / "signoff/manifest.json").read_text())
            m["evidence"]["3.analog"]["content_hash"] = "sha256:" + "0" * 64
            write(root / "signoff/manifest.json", m)
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("3.analog", errs[0])
            self.assertIn(GDS, errs[0])

    def test_compound_part_drift_names_part_index(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            m = json.loads((root / "signoff/manifest.json").read_text())
            m["evidence"]["11.analog"][1]["content_hash"] = "sha256:" + "1" * 64
            write(root / "signoff/manifest.json", m)
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("11.analog", errs[0])
            self.assertIn("[1]", errs[0])

    def test_envelope_recorded_hash_drift_is_reported(self):
        """Manifest pin and artifact bytes agree, but the envelope's own
        provenance.input.content_hash records a third value."""
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            p = root / "layout/cell_candidate1/drc_native_report.json"
            doc = json.loads(p.read_text())
            doc["provenance"]["input"]["content_hash"] = "sha256:" + "2" * 64
            p.write_text(json.dumps(doc, indent=2) + "\n")
            # the envelope's own bytes moved; re-pin the supporting entry that
            # cites them so this test isolates the evidence-path drift
            m = json.loads((root / "signoff/manifest.json").read_text())
            m["supporting_evidence"][1]["content_hash"] = sha(p.read_bytes())
            write(root / "signoff/manifest.json", m)
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("3.analog", errs[0])


class ChangedBytesTests(unittest.TestCase):
    def test_moved_gds_fails_even_when_manifest_and_envelope_agree(self):
        """The recurrence guard: geometry moved, pin and envelope still name
        the old hash, so only hashing the bytes catches it."""
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td, gds_bytes=b"old-geometry")
            (root / GDS).write_bytes(b"new-geometry")
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 5, errs)  # every part citing the GDS
            self.assertIn(GDS, errs[0])
            self.assertTrue(all("now sha256:" in e for e in errs), errs)


class MalformedTests(unittest.TestCase):
    def test_missing_envelope_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            (root / "layout/cell_candidate1/lvs_report.json").unlink()
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 2, errs)  # 4.analog and 11.analog[1]

    def test_envelope_without_input_path_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            p = root / "layout/cell_candidate1/lvs_report.json"
            doc = json.loads(p.read_text())
            doc.pop("layout")
            p.write_text(json.dumps(doc, indent=2) + "\n")
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 2, errs)
            self.assertIn("no input path", errs[0])


class SupportingEvidenceTests(unittest.TestCase):
    """The #453 extension: each `supporting_evidence` entry pins its own
    file's bytes -- one sha256 per entry, no klt, no envelope parsing."""

    def test_matching_pins_pass(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            self.assertEqual(csp.check_pins(root), [])

    def test_mutated_byte_fails_with_index_file_and_digest(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            (root / SIM_REPORT).write_bytes(b'{"v": 2}\n')
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("supporting_evidence[0]", errs[0])
            self.assertIn(SIM_REPORT, errs[0])
            self.assertIn(sha(b'{"v": 2}\n'), errs[0])  # the actual digest

    def test_missing_file_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            (root / SIM_REPORT).unlink()
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("supporting_evidence[0]", errs[0])
            self.assertIn(SIM_REPORT, errs[0])

    def test_bad_pin_format_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            m = json.loads((root / "signoff/manifest.json").read_text())
            m["supporting_evidence"][0]["content_hash"] = "md5:abc"
            write(root / "signoff/manifest.json", m)
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("supporting_evidence[0]", errs[0])
            self.assertIn("sha256", errs[0])

    def test_missing_file_key_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            m = json.loads((root / "signoff/manifest.json").read_text())
            m["supporting_evidence"][0].pop("file")
            write(root / "signoff/manifest.json", m)
            errs = csp.check_pins(root)
            self.assertEqual(len(errs), 1, errs)
            self.assertIn("supporting_evidence[0]", errs[0])
            self.assertIn("missing 'file'", errs[0])

    def test_absent_or_empty_list_passes(self):
        for supporting in (None, []):
            with tempfile.TemporaryDirectory() as td:
                root = build_tree(td, supporting=supporting)
                m = json.loads((root / "signoff/manifest.json").read_text())
                if supporting is None:
                    m.pop("supporting_evidence")
                    write(root / "signoff/manifest.json", m)
                self.assertEqual(csp.check_pins(root), [], supporting)


class MainManifestTests(unittest.TestCase):
    """main() loads the manifest once and fails closed on an unreadable or
    invalid-JSON manifest with one clean diagnostic, no traceback (#453)."""

    def run_main(self, root: Path):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = csp.main([str(root / "signoff/manifest.json")])
        return rc, out.getvalue(), err.getvalue()

    def test_invalid_json_manifest_exits_nonzero_without_traceback(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            (root / "signoff/manifest.json").write_text("{not json")
            rc, out, err = self.run_main(root)
            self.assertNotEqual(rc, 0)
            self.assertNotIn("Traceback", out + err)
            self.assertIn("invalid JSON", err)

    def test_unreadable_manifest_exits_nonzero_without_traceback(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            (root / "signoff/manifest.json").unlink()
            rc, out, err = self.run_main(root)
            self.assertNotEqual(rc, 0)
            self.assertNotIn("Traceback", out + err)
            self.assertIn("unreadable", err)

    def test_summary_reports_both_counts(self):
        with tempfile.TemporaryDirectory() as td:
            root = build_tree(td)
            rc, out, _ = self.run_main(root)
            self.assertEqual(rc, 0)
            self.assertIn("5 evidence part(s)", out)
            self.assertIn("2 supporting_evidence part(s)", out)


if __name__ == "__main__":
    unittest.main()
