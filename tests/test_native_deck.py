"""Tests for layout/native_deck.py, the shared helpers behind the scripts that
run the GF180 native decks and keep their evidence (issue #663).

layout/array_32x32/replay.py, both native_lvs.py runners and the guard-spacing
sweep scripts each carried a private copy of read_xref, scrub, digest, run and
the gzip-JSON pair until this module; the two native-LVS control sets judge
"match" through read_xref, and neither copy had a test. The verdict tests need
the real klayout.db wheel and skip without it, so `python3 -I -m unittest
discover -s tests` stays green on a host with only the standalone binary; the
empty stub tests/test_demo_legs.py leaves in sys.modules on such a host does
not count as the wheel. Stdlib unittest; also runs under pytest.
"""
from hashlib import sha256
import gzip
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LAYOUT = ROOT / "layout"
ARRAY = LAYOUT / "array_32x32"
LEGS = LAYOUT / "demo_legs"
sys.path.insert(0, str(LAYOUT))
import native_deck  # noqa: E402

try:
    import klayout.db as db
except ImportError:
    db = None
KLAYOUT = getattr(db, "LayoutVsSchematic", None)
VERDICT = ("circuit", "pin_name_differences", "strict_match", "pairs", "layout_devices")


def committed_verdict(archive):
    """read_xref on a committed cross-reference database, decompressed as the runners leave it."""
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / archive.name.removesuffix(".gz")
        path.write_bytes(gzip.decompress(archive.read_bytes()))
        return native_deck.read_xref(path)


class Imports(unittest.TestCase):
    def test_module_imports_without_klayout(self):
        """replay.py, mechanism.py and sweep/check.py declare no KLayout dependency: only read_xref may import it."""
        code = ("import sys; sys.modules['klayout'] = sys.modules['klayout.db'] = None; "
                f"sys.path.insert(0, {str(LAYOUT)!r}); import native_deck")
        result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


class KltHelpers(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)

    def test_lvs_rewrites_only_inputs_and_checks_the_callers_exit_policy(self):
        request = self.work / "template.json"
        template = {"layout": {"file": "old.gds", "top": "array"},
                    "reference": {"netlist": "old.spice"}, "options": {"flatten_layout": True}}
        request.write_text(json.dumps(template))
        gds, reference = self.work / "fault.gds", self.work / "ref.spice"
        command = ["klt", "lvs", self.work / "check.json", "--format", "json"]
        for expected in ((0,), (3,), (0, 3)):
            for code in (0, 3, 2):
                proc = subprocess.CompletedProcess(command, code, '{"status":"mismatch"}', "diagnostic")
                with self.subTest(expected=expected, code=code), mock.patch(
                        "native_deck.subprocess.run", return_value=proc) as invoke:
                    args = ("klt", request, gds, reference, self.work)
                    if code in expected:
                        self.assertEqual(native_deck.run_klt_lvs(*args, expected_exit=expected), {"status": "mismatch"})
                    else:
                        with self.assertRaisesRegex(ValueError, f"LVS exit {code}.*diagnostic"):
                            native_deck.run_klt_lvs(*args, expected_exit=expected)
                    invoke.assert_called_once_with(command, check=False, capture_output=True, text=True)
        self.assertEqual(json.loads(request.read_text()), template)
        self.assertEqual(json.loads((self.work / "check.json").read_text()), {
            **template, "layout": {"file": str(gds), "top": "array"}, "reference": {"netlist": str(reference)}})

    def test_mos_seed_params_preserve_finger_width_and_voltage_options(self):
        common = {"l_um": 0.7, "rows": 1, "cols": 1, "dummy": 0, "gate_contact": True, "add_guard_ring": True,
                  "ring_gap_side": "E", "ring_gap_um": 1.0, "ring_gap_offset_um": -0.7}
        self.assertEqual(native_deck.mos_seed_params("pfet_03v3", 0.7, 10),
                         dict(common, flavor="pfet", w_um=10))
        self.assertEqual(native_deck.mos_seed_params("nfet_06v0", 0.7, 10, fingers=5),
                         dict(common, flavor="nfet", w_um=2, fingers=5, voltage_flavor="medium_voltage"))
        self.assertEqual(native_deck.mos_seed_params("pfet_06v0", 0.7, 10, fingers=1),
                         dict(common, flavor="pfet", w_um=10, fingers=1, voltage_flavor="medium_voltage",
                              ring_padding_um=1.29))

    def test_seed_cli_defaults_user_and_writes_the_port_report(self):
        params = {"w": 2.5}
        report = '{"ports": []}'
        for env, user, options in (({}, "fallback", {}), ({"USER": "operator"}, "operator", {"pdk": "gf180mcuD"})):
            with (self.subTest(env=env), mock.patch.dict(os.environ, env, clear=True),
                  mock.patch("getpass.getuser", return_value="fallback"),
                  mock.patch("native_deck.subprocess.run",
                             return_value=subprocess.CompletedProcess([], 0, report, "")) as invoke):
                native_deck.run_klt_seed("klt", self.work, ["--pdk-pcell", "external"], params, "seed", **options)
                self.assertEqual(invoke.call_args.args[0],
                                 ["klt", "gen", "--pdk-pcell", "external", "--pdk", options.get("pdk", "gf180mcuA"),
                                  "--params", json.dumps(params), "--cell-name", "seed",
                                  "-o", str(self.work / "seed.gds"), "--format", "json"])
                self.assertEqual(invoke.call_args.kwargs["env"]["USER"], user)
                self.assertEqual((self.work / "seed.json").read_text(), report)

    def test_failed_seed_does_not_publish_a_port_report(self):
        proc = subprocess.CompletedProcess([], 1, "", "bad seed")
        with mock.patch("native_deck.subprocess.run", return_value=proc), self.assertRaisesRegex(RuntimeError, "bad seed"):
            native_deck.run_klt_seed("klt", self.work, ["mos_array"], {}, "failed")
        self.assertFalse((self.work / "failed.json").exists())

    def test_mos_terminals_match_port_names_and_apply_escape_offsets(self):
        ports = [{"name": name, "x_um": x, "y_um": 2 * x}
                 for x, name in enumerate(("U0_D", "TAP_W", "U0_G", "U0_S"))]
        (self.work / "fet.json").write_text(json.dumps({"ports": ports}))
        self.assertEqual(native_deck.mos_terminals(self.work, "fet", ["D", "G", "S", "B"]),
                         [("S", 3, 6, 2.7), ("D", 0, 0, 0.32), ("G", 2, 4, 2), ("B", 1, 2, 1 - 0.55)])


class Scrub(unittest.TestCase):
    def test_drops_the_host_pdk_root_from_deck_paths(self):
        for host in ("/home/someone/.ciel", "/opt/pdk", "/Users/someone/.volare"):
            with self.subTest(host=host):
                self.assertEqual(native_deck.scrub(f"{host}/gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc"),
                                 "gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc")

    def test_leaves_strings_without_a_pdk_component_alone(self):
        for value in ("/usr/bin/klayout", "layout/array_32x32/array_32x32.gds", "gf180mcuD/libs.tech/x.rb",
                      "/opt/gf180mcuD-scratch/cache", "/opt/pdk/gf180mcuD_backup/libs.tech/x.rb"):
            with self.subTest(value=value):
                self.assertEqual(native_deck.scrub(value), value)

    def test_walks_nested_lists_and_dicts_and_passes_other_values_through(self):
        scrubbed = {
            "provenance": {"deck": {"path": "gf180mcuD/libs.tech/klayout/tech/drc/gf180mcu.drc",
                                    "tree": {"files": ["gf180mcuD/libs.tech/klayout/tech/drc/rule_decks/a.rb"]}},
                           "klt_version": "0.9.2"},
            "environment": {"klayout_binary": "/usr/bin/klayout"},
            "untouched": [7, None, True, 2.5],
        }
        report = json.loads(json.dumps(scrubbed).replace("gf180mcuD/", "/home/someone/.ciel/gf180mcuD/"))
        self.assertEqual(native_deck.scrub(report), scrubbed)
        self.assertIn("/home/someone", report["provenance"]["deck"]["path"])


class Records(unittest.TestCase):
    def test_digest_hashes_the_bytes_of_a_path_or_a_string(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "array.gds"
            path.write_bytes(b"native deck\n")
            self.assertEqual(native_deck.digest(path), sha256(b"native deck\n").hexdigest())
            self.assertEqual(native_deck.digest(str(path)), native_deck.digest(path))

    def test_gzip_json_pair_round_trips_a_record(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "native-drc.json.gz"
            native_deck.write_gzip_json(path, {"violations": [], "count": 0})
            self.assertEqual(gzip.decompress(path.read_bytes()), b'{"violations": [], "count": 0}')
            self.assertEqual(native_deck.load_gzip_json(path), {"violations": [], "count": 0})

    def test_run_returns_stdout_and_passes_kwargs_to_subprocess(self):
        self.assertEqual(native_deck.run([sys.executable, "-c", "print('out')"]), "out\n")
        env = dict(os.environ, NATIVE_DECK_PROBE="passed")
        self.assertEqual(native_deck.run([sys.executable, "-c", "import os; print(os.environ['NATIVE_DECK_PROBE'])"],
                                         env=env), "passed\n")

    def test_run_raises_with_the_tail_of_stderr_on_a_failed_exit(self):
        with self.assertRaises(RuntimeError) as caught:
            native_deck.run([sys.executable, "-c",
                             "import sys; sys.stderr.write('e' * 5000 + 'boom'); sys.exit(3)"])
        head, tail = str(caught.exception).split("\n", 1)
        self.assertEqual(head, f"{sys.executable} failed (3):")
        self.assertEqual(tail, "e" * 3996 + "boom")


@unittest.skipIf(KLAYOUT is None, "the klayout.db wheel is not installed")
class ReadXref(unittest.TestCase):
    def test_addressed_array_archive_strictly_matches_its_committed_verdict(self):
        result = committed_verdict(ARRAY / "density/native.lvsdb.gz")
        self.assertTrue(result["strict_match"])
        self.assertEqual(result["pairs"], {"device": {"Match": 2944}, "net": {"Match": 1611}, "pin": {"Match": 75}})
        evidence = json.loads((ARRAY / "density/evidence.json").read_text())["native_lvs"]
        self.assertEqual(result, {key: evidence[key] for key in VERDICT})

    def test_demo_legs_archives_reproduce_their_committed_verdicts(self):
        """A device mismatch and a pin-name swap each reject their control on a different branch of strict_match."""
        cases = json.loads((LEGS / "native_results.json").read_text())["cases"]
        for case, circuit, strict in (("demo_legs", "Match", True), ("ballast_open", "NoMatch", False),
                                      ("enable_swap", "Match", False)):
            with self.subTest(case=case):
                result = committed_verdict(LEGS / "native" / case / "demo_legs.lvsdb.gz")
                self.assertEqual(result["circuit"], circuit)
                self.assertEqual(result["strict_match"], strict)
                self.assertEqual(result, {key: cases[case][key] for key in VERDICT})


if __name__ == "__main__":
    unittest.main()
