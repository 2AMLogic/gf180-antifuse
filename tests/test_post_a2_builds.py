"""The two post-A2 builds of antifuse_digital_top are committed as physically
verified evidence: rtl/pnr/a2 at N = 32 (the route of issue #857) and
rtl/pnr/n3/a2 at N = 3, both checked on the Spot batch fleet by
rtl/regen_digital.sh (issue #820). This re-reads the committed files the way
that script's steps accepted them, with no engine: check_macro_ports.py over
the LEF, DEF and routed netlist; a clean DRC report run on the committed GDS;
an LVS report that matches, with its power nets checked, no error-severity
mismatch and a GDS pin equal to the committed GDS; and a synthesis report
whose parameters, netlist digest and ports are the build's own, which the
place-and-route report names as its input. Stdlib only.
"""

import contextlib
import hashlib
import io
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "rtl" / "pnr"))
import check_macro_ports  # noqa: E402

TOP = "antifuse_digital_top"
POST_A2_PORTS = {"bd_detect", "pump_en", "pump_ready"}
POWER_NETS = {"VDD": "VDD", "VSS": "VSS", "VNW": "VDD", "VPW": "VSS"}
# build -> (place-and-route directory, synthesis directory, synthesis parameters)
BUILDS = {"N = 32": ("rtl/pnr/a2", "rtl/synth/a2", {}),
          "N = 3": ("rtl/pnr/n3/a2", "rtl/synth/n3/a2", {"N": 3})}
DENSE_TRIAL = "rtl/pnr/n3/a2_u70"
# Every build whose LVS report and GDS pin are committed.
LVS_BUILDS = {**{build: pnr for build, (pnr, _, _) in BUILDS.items()}, "N = 3, 70 %": DENSE_TRIAL}


def digest(path: str) -> str:
    return "sha256:" + hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def load(path: str) -> dict:
    return json.loads((ROOT / path).read_text())


class PostA2BuildsTests(unittest.TestCase):
    def test_n3_sta_is_cut_from_the_committed_route_and_meets_50_ns(self):
        sums = (ROOT / "rtl/sta/n3/a2/inputs.sha256").read_text().split()
        for digest, path in zip(sums[::2], sums[1::2]):
            self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), digest, path)
        self.assertIn("rtl/pnr/n3/a2/antifuse_digital_top.gds", sums)
        report = json.loads((ROOT / "rtl/sta/n3/a2/antifuse_digital_top.sta.report.json").read_text())
        self.assertEqual(len(report["corners"]), 15)
        for c in report["corners"]:
            self.assertEqual((c["setup_violation_count"], c["hold_violation_count"]), (0, 0), c["corner"])

    def test_dense_trial_sta_is_cut_from_its_route_and_meets_50_ns(self):
        sums = (ROOT / "rtl/sta/n3/a2_u70/inputs.sha256").read_text().split()
        for expected, path in zip(sums[::2], sums[1::2]):
            self.assertEqual(hashlib.sha256((ROOT / path).read_bytes()).hexdigest(), expected, path)
        self.assertIn("rtl/pnr/n3/a2_u70/antifuse_digital_top.gds", sums)
        report = load(f"rtl/sta/n3/a2_u70/{TOP}.sta.report.json")
        self.assertEqual(len(report["corners"]), 15)
        for c in report["corners"]:
            self.assertEqual((c["setup_violation_count"], c["hold_violation_count"]), (0, 0), c["corner"])
        # spec/run3-demo-variant.md quotes the binding corner.
        worst = min(report["corners"], key=lambda c: c["worst_slack_ns"])
        self.assertEqual((worst["corner"], round(worst["worst_slack_ns"], 3)), ("ss_125C_1v62", 1.264))
        self.assertIn("+1.264 ns at `ss_125C_1v62`", (ROOT / "spec/run3-demo-variant.md").read_text())

    def test_bd_detect_reaches_the_capture_synchronizer(self):
        for build, (pnr, _, _) in BUILDS.items():
            with self.subTest(build=build), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(check_macro_ports.check(ROOT / pnr), [])

    def test_drc_is_clean_on_the_committed_gds(self):
        for build, (pnr, _, _) in BUILDS.items():
            with self.subTest(build=build):
                report = load(f"{pnr}/{TOP}.drc.json")
                self.assertEqual((report["status"], report["violation_count"]), ("clean", 0))
                self.assertEqual(report["file"]["path"], f"{pnr}/{TOP}.gds")
                self.assertEqual(report["provenance"]["input"]["content_hash"], digest(f"{pnr}/{TOP}.gds"))

    def test_lvs_matches_and_is_pinned_to_the_committed_gds(self):
        for build, pnr in LVS_BUILDS.items():
            with self.subTest(build=build):
                report = load(f"{pnr}/{TOP}.lvs.report.json")
                self.assertEqual((report["status"], report["error_count"]), ("match", 0))
                self.assertTrue(all(m["severity"] == "warning" for m in report["mismatches"]))
                power = report["power_connectivity"]
                self.assertEqual((power["status"], power["unchecked_expected_pins"]), ("match", []))
                self.assertEqual(power["expected_nets"], POWER_NETS)
                gds = digest(f"{pnr}/{TOP}.gds")
                self.assertEqual(report["environment"]["layout_sha256"], gds[len("sha256:"):])
                self.assertEqual(report["layout"]["path"], f"{pnr}/{TOP}.gds")
                self.assertEqual(report["reference"]["path"], f"{pnr}/{TOP}_routed.v")
                pin = (ROOT / pnr / f"{TOP}.gds.lvs.sha256").read_text().split()
                self.assertEqual(pin, [gds[len("sha256:"):], f"{TOP}.gds"])
                lefs = report["provenance"]["abstract_cell_lef_sources"]
                request = load(f"{pnr}/{TOP}.lvs.json")
                self.assertEqual([s["path"] for s in lefs], request["layout"]["abstract_cell_lef"])
                for source in lefs:
                    self.assertRegex(source["sha256"], r"^[0-9a-f]{64}$")

    def test_dense_trial_publishes_lvs_through_the_checked_runner(self):
        script = (ROOT / "rtl/pnr/n3/run_density_trials.sh").read_text()
        self.assertIn("rtl/pnr/run_lvs.sh --n3 --a2_u70\n", script)
        self.assertNotIn(" lvs ", script)
        # No report is truncated before its replacement exists and is checked.
        self.assertNotRegex(script, r'> "\$d/')

    def test_the_route_is_cut_from_the_committed_synthesis_pair(self):
        for build, (pnr, synth, parameters) in BUILDS.items():
            with self.subTest(build=build):
                netlist = f"{synth}/{TOP}_synth.v"
                synthesis = load(f"{synth}/{TOP}.synth.report.json")
                self.assertEqual((synthesis["status"], synthesis["parameters"]), ("ok", parameters))
                self.assertEqual(synthesis["netlist_sha256"], digest(netlist)[len("sha256:"):])
                declared = re.search(r"^module antifuse_digital_top\s*\(([^)]*)\)",
                                     (ROOT / netlist).read_text(), re.M)[1]
                self.assertTrue(POST_A2_PORTS <= {port.strip() for port in declared.split(",")})
                route = load(f"{pnr}/{TOP}.pnr.report.json")
                self.assertEqual((route["status"], route["stage_reached"]), ("ok", "route"))
                self.assertEqual((route["route_drc_violation_count"], route["antenna_violation_count"]),
                                 (0, 0))
                self.assertEqual(route["netlist"]["path"], netlist)
                self.assertEqual(route["provenance"]["input"]["content_hash"], digest(netlist))

    def test_the_lef_is_the_abstract_of_the_committed_route(self):
        for build, (pnr, _, _) in BUILDS.items():
            with self.subTest(build=build):
                lef = (ROOT / pnr / f"{TOP}.lef").read_text()
                self.assertEqual(re.search(r"^MACRO\s+(\S+)", lef, re.M)[1], TOP)
                def_text = (ROOT / pnr / f"{TOP}.def").read_text()
                def_pins, units = check_macro_ports.parse_def(def_text)
                self.assertEqual(set(check_macro_ports.parse_lef(lef)), set(def_pins))
                die = re.search(r"^DIEAREA\s+\(\s*(-?\d+)\s+(-?\d+)\s*\)\s*\(\s*(-?\d+)\s+(-?\d+)\s*\)",
                                def_text, re.M)
                size = re.search(r"^\s*SIZE\s+([\d.]+)\s+BY\s+([\d.]+)\s*;", lef, re.M)
                self.assertAlmostEqual(float(size[1]), int(die[3]) / units, places=4)
                self.assertAlmostEqual(float(size[2]), int(die[4]) / units, places=4)


if __name__ == "__main__":
    unittest.main()
