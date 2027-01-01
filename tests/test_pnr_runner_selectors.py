"""The digital P&R, DRC and LVS runners select a build directory with the
leading selectors of rtl/pnr/run_pnr.sh (issues #820, #857): every build of
antifuse_digital_top shares one implementation of each check. `--n3` selects
the N = 3 build, `--a2` the post-A2 one beside it, in that order. A selection
without `--a2` is a pre-A2 build, which is historical evidence
(signoff/pre-a2-audit.json): its checks and replays run on the unchanged
paths, and a plain run, which would regenerate it, is refused. Stand-ins for
klt and uv record their argv.
"""

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PNR = Path(__file__).resolve().parents[1] / "rtl/pnr"
BUILDS = {"": "rtl/pnr", "--n3": "rtl/pnr/n3", "--a2": "rtl/pnr/a2", "--n3 --a2": "rtl/pnr/n3/a2"}

# What run_lvs.sh's check_power and GDS pin read from a report. One call per
# log line, args space-separated; the tests shlex-split them.
KLT_STUB = r"""#!/bin/sh
echo "$@" >> "$KLT_LOG"
case "$1" in
  drc) echo '{}' ;;
  lvs)
    if [ "$2" = "--check" ]; then exit 0; fi
    sha=$(sha256sum "$LAYOUT" | cut -d' ' -f1)
    echo "{\"status\": \"match\", \"power_connectivity\": {\"status\": \"match\",
          \"unchecked_expected_pins\": [], \"expected_nets\": {\"VDD\": \"VDD\", \"VSS\": \"VSS\", \"VNW\": \"VDD\", \"VPW\": \"VSS\"}},
          \"environment\": {\"layout_sha256\": \"$sha\"}}"
    ;;
esac
"""
UV_STUB = '#!/bin/sh\necho "$@" >> "$UV_LOG"\n'


class RunnerSelectorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repo"
        self.pdk = self.tmp / "pdk"
        for build in BUILDS.values():
            (self.root / build).mkdir(parents=True)
            (self.root / build / "antifuse_digital_top.gds").write_bytes(
                b"GDS of " + build.encode())
        for name in ("run_pnr.sh", "run_drc.sh", "run_lvs.sh", "lvs_well_controls.py"):
            shutil.copy2(PNR / name, self.root / "rtl/pnr" / name)
        request = json.loads((PNR / "antifuse_digital_top.lvs.json").read_text())
        request["layout"]["abstract_cell_lef"] = ["$PDK_ROOT/cells.lef"]
        for build in BUILDS.values():
            (self.root / build / "antifuse_digital_top.lvs.json").write_text(
                json.dumps(request))
        lef = self.pdk / "cells.lef"
        lef.parent.mkdir(parents=True)
        lef.write_text("MACRO cells\nEND cells\n")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name, text in (("klt", KLT_STUB), ("uv", UV_STUB)):
            (self.bin / name).write_text(text)
            (self.bin / name).chmod(0o755)
        self.klt_log = self.tmp / "klt.log"
        self.uv_log = self.tmp / "uv.log"

    def run_runner(self, runner, *args, build=""):
        self.klt_log.write_text("")
        self.uv_log.write_text("")
        args = tuple(word for a in args for word in a.split())
        env = dict(os.environ, KLT_CMD=str(self.bin / "klt"), PDK_ROOT=str(self.pdk),
                   KLT_LOG=str(self.klt_log), UV_LOG=str(self.uv_log),
                   LAYOUT=str(self.root / BUILDS[build] / "antifuse_digital_top.gds"))
        env["PATH"] = f"{self.bin}:{env['PATH']}"
        result = subprocess.run([str(self.root / "rtl/pnr" / runner), *args],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        return result, [shlex.split(line) for line in self.klt_log.read_text().splitlines()]

    def test_pnr_check_follows_the_build_selectors(self):
        for selector, build in BUILDS.items():
            with self.subTest(selector=selector):
                result, calls = self.run_runner("run_pnr.sh", selector, "--check", build=selector)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, [["place-and-route", f"{build}/antifuse_digital_top.pnr.json",
                                          "--pdk", "gf180mcuD", "--check",
                                          f"{build}/antifuse_digital_top.pnr.report.json"]])

    def build_files(self):
        """Every file under the four build directories, with its bytes."""
        return {str(p.relative_to(self.root)): p.read_bytes()
                for build in BUILDS.values() for p in (self.root / build).glob("*") if p.is_file()}

    def seed_pre_a2_lvs(self, selector):
        """Give a pre-A2 build the report and GDS pin a plain run once wrote: the
        report of the post-A2 build of the same N, pinned to the pre-A2 GDS."""
        a2 = f"{selector} --a2".strip()
        self.run_runner("run_lvs.sh", a2, build=a2)
        build = self.root / BUILDS[selector]
        shutil.copy2(self.root / BUILDS[a2] / "antifuse_digital_top.lvs.report.json",
                     build / "antifuse_digital_top.lvs.report.json")
        digest = hashlib.sha256((build / "antifuse_digital_top.gds").read_bytes()).hexdigest()
        (build / "antifuse_digital_top.gds.lvs.sha256").write_text(
            f"{digest}  antifuse_digital_top.gds\n")

    def test_a_plain_run_on_a_pre_a2_build_is_refused(self):
        for runner in ("run_pnr.sh", "run_drc.sh", "run_lvs.sh"):
            for selector in ("", "--n3"):
                with self.subTest(runner=runner, selector=selector):
                    before = self.build_files()
                    result, calls = self.run_runner(runner, selector, build=selector)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(f"{BUILDS[selector]} is pre-A2 evidence and is not regenerated",
                                  result.stderr)
                    self.assertIn("--a2", result.stderr)
                    self.assertEqual(calls, [])
                    self.assertEqual(self.uv_log.read_text(), "")
                    self.assertEqual(self.build_files(), before)

    def test_drc_n3_a2_reads_and_writes_under_n3_a2(self):
        result, calls = self.run_runner("run_drc.sh", "--n3 --a2", build="--n3 --a2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][:2], ["drc", "rtl/pnr/n3/a2/antifuse_digital_top.gds"])
        self.assertTrue((self.root / "rtl/pnr/n3/a2/antifuse_digital_top.drc.json").is_file())
        for other in ("rtl/pnr", "rtl/pnr/n3", "rtl/pnr/a2"):
            self.assertFalse((self.root / other / "antifuse_digital_top.drc.json").exists(), other)

    def test_drc_a2_keeps_the_n32_paths(self):
        result, calls = self.run_runner("run_drc.sh", "--a2", build="--a2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[0][:2], ["drc", "rtl/pnr/a2/antifuse_digital_top.gds"])
        self.assertTrue((self.root / "rtl/pnr/a2/antifuse_digital_top.drc.json").is_file())
        for other in ("rtl/pnr", "rtl/pnr/n3", "rtl/pnr/n3/a2"):
            self.assertFalse((self.root / other / "antifuse_digital_top.drc.json").exists(), other)

    def test_drc_check_and_rerun_follow_the_selector(self):
        for mode in ("--check", "--rerun"):
            with self.subTest(mode=mode):
                for selector, build in BUILDS.items():
                    result, calls = self.run_runner("run_drc.sh", selector, mode, build=selector)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    expected = ["drc", f"{build}/antifuse_digital_top.gds", "--deck", "gf180mcu",
                                "--top", "antifuse_digital_top", "--pdk", "gf180mcuD", "--check",
                                f"{build}/antifuse_digital_top.drc.json"]
                    self.assertEqual(calls, [expected + ([mode] if mode == "--rerun" else [])])

    def test_lvs_n3_a2_reads_and_writes_under_n3_a2(self):
        result, calls = self.run_runner("run_lvs.sh", "--n3 --a2", build="--n3 --a2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [["lvs", "rtl/pnr/n3/a2/antifuse_digital_top.lvs.json",
                                  "--format", "json"]])
        n3 = self.root / "rtl/pnr/n3/a2"
        self.assertTrue((n3 / "antifuse_digital_top.lvs.report.json").is_file())
        pin = (n3 / "antifuse_digital_top.gds.lvs.sha256").read_text().split()
        self.assertEqual(pin, [hashlib.sha256(b"GDS of rtl/pnr/n3/a2").hexdigest(),
                               "antifuse_digital_top.gds"])
        for other in ("rtl/pnr", "rtl/pnr/n3", "rtl/pnr/a2"):
            for stale in ("antifuse_digital_top.lvs.report.json",
                          "antifuse_digital_top.gds.lvs.sha256"):
                self.assertFalse((self.root / other / stale).exists(), f"{other}/{stale}")

    def test_lvs_a2_keeps_the_n32_paths(self):
        result, calls = self.run_runner("run_lvs.sh", "--a2", build="--a2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls[0][:2], ["lvs", "rtl/pnr/a2/antifuse_digital_top.lvs.json"])
        self.assertTrue((self.root / "rtl/pnr/a2/antifuse_digital_top.gds.lvs.sha256").is_file())
        for other in ("rtl/pnr", "rtl/pnr/n3", "rtl/pnr/n3/a2"):
            self.assertFalse((self.root / other / "antifuse_digital_top.gds.lvs.sha256").exists(),
                             other)

    def test_lvs_check_follows_the_selector(self):
        for selector, build in BUILDS.items():
            with self.subTest(selector=selector):
                if "--a2" in selector:
                    self.run_runner("run_lvs.sh", selector, build=selector)
                else:
                    self.seed_pre_a2_lvs(selector)
                result, calls = self.run_runner("run_lvs.sh", selector, "--check", build=selector)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, [["lvs", "--check",
                                          f"{build}/antifuse_digital_top.lvs.report.json"]])

    def test_lvs_check_rejects_a_stale_pin(self):
        for selector in ("--n3 --a2", ""):  # a post-A2 build and a replayed pre-A2 one
            with self.subTest(selector=selector):
                if "--a2" in selector:
                    self.run_runner("run_lvs.sh", selector, build=selector)
                else:
                    self.seed_pre_a2_lvs(selector)
                (self.root / BUILDS[selector] / "antifuse_digital_top.gds").write_bytes(b"rerouted")
                result, _ = self.run_runner("run_lvs.sh", selector, "--check", build=selector)
                self.assertEqual(result.returncode, 3)

    def test_lvs_n3_check_rejects_drift_in_a_declared_lef(self):
        self.run_runner("run_lvs.sh", "--n3 --a2", build="--n3 --a2")
        (self.pdk / "cells.lef").write_text("changed")
        result, _ = self.run_runner("run_lvs.sh", "--n3 --a2", "--check", build="--n3 --a2")
        self.assertEqual(result.returncode, 3)

    def test_fault_controls_takes_the_selected_request(self):
        for selector, build in BUILDS.items():
            with self.subTest(selector=selector):
                result, _ = self.run_runner("run_lvs.sh", selector, "--fault-controls", build=selector)
                self.assertEqual(result.returncode, 0, result.stderr)
                uv = self.uv_log.read_text().split()
                self.assertEqual(uv[:5], ["run", "--script", "rtl/pnr/lvs_well_controls.py",
                                          f"{build}/antifuse_digital_top.lvs.json", str(self.bin / "klt")])

    def test_drc_and_lvs_take_the_post_a2_builds(self):
        for selector in ("--a2", "--n3 --a2"):
            build = BUILDS[selector]
            with self.subTest(selector=selector):
                self.run_runner("run_lvs.sh", selector, build=selector)
                for runner, report in (("run_drc.sh", "antifuse_digital_top.drc.json"),
                                       ("run_lvs.sh", "antifuse_digital_top.lvs.report.json")):
                    result, calls = self.run_runner(runner, selector, "--check", build=selector)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(calls[0][-1], f"{build}/{report}")

    def test_unknown_option_is_a_usage_error(self):
        for runner in ("run_pnr.sh", "run_drc.sh", "run_lvs.sh"):
            for args in (("--n9",), ("--n3", "--n3"), ("--n3", "--bogus"), ("--a2", "--a2"),
                         ("--a2", "--n3"), ("--n3", "--a2", "--a2")):
                with self.subTest(runner=runner, args=args):
                    result, calls = self.run_runner(runner, *args)
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("usage:", result.stderr)
                    self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
