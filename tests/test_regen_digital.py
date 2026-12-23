"""rtl/regen_digital.sh chains the digital flow for one build (issue #820):
synthesize, run_pnr.sh, run_drc.sh, run_lvs.sh and check_macro_ports.py, each
the repo's own runner, with stand-ins recording the order and the selector.
The N = 32 synthesis goes through the real rtl/synth/staged_synth.sh, so a
rejected run keeps the previous report and netlist and stops before place and
route (issue #913).
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "rtl/regen_digital.sh"

STEP = r"""#!/usr/bin/env bash
echo "$(basename "$0") ${*:+$* }PDK_ROOT=${PDK_ROOT-unset}" >> "$LOG"
[ ! -f "$FAIL_STEP" ] || [ "$(cat "$FAIL_STEP")" != "$(basename "$0")" ] || exit 3
"""
KLT_STUB = r"""#!/bin/sh
echo "klt $*" >> "$LOG"
case "$1" in
  synthesize)
    mkdir -p rtl/synth/.klt/run
    echo "module antifuse_digital_top(); endmodule" > rtl/synth/.klt/run/out.v
    echo "{\"netlist_path\": {\"path\": \"${STUB_NETLIST_PATH:-rtl/synth/.klt/run/out.v}\"}}"
    ;;
  env-provenance) exit "${STUB_LINT_RC:-0}" ;;
esac
"""
OLD_REPORT = b'{"previous": "report"}\n'
OLD_NETLIST = b"// previous netlist\n"


class RegenDigitalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repo"
        for d in ("rtl/pnr/n3", "rtl/synth/n3", "bin"):
            (self.root / d).mkdir(parents=True)
        shutil.copy2(SCRIPT, self.root / "rtl/regen_digital.sh")
        shutil.copy2(ROOT / "rtl/synth/staged_synth.sh", self.root / "rtl/synth/staged_synth.sh")
        for step in ("pnr/run_pnr.sh", "pnr/run_drc.sh", "pnr/run_lvs.sh",
                     "synth/n3/run_synth.sh"):
            path = self.root / "rtl" / step
            path.write_text(STEP)
            path.chmod(0o755)
        self.checker = self.root / "rtl/pnr/check_macro_ports.py"
        self.checker.write_text(
            "import os, sys\n"
            "open(os.environ['LOG'], 'a').write('check_macro_ports.py %s PDK_ROOT=%s\\n' "
            "  % (' '.join(sys.argv[1:]), os.environ.get('PDK_ROOT', 'unset')))\n"
            "sys.exit(3 if open(os.environ['FAIL_STEP']).read() == 'check_macro_ports.py' else 0)\n")
        (self.root / "rtl/synth/antifuse_digital_top.synth.json").write_text("{}")
        self.report = self.root / "rtl/synth/antifuse_digital_top.synth.report.json"
        self.netlist = self.root / "rtl/synth/antifuse_digital_top_synth.v"
        self.report.write_bytes(OLD_REPORT)
        self.netlist.write_bytes(OLD_NETLIST)
        klt = self.root / "bin/klt"
        klt.write_text(KLT_STUB)
        klt.chmod(0o755)
        self.log = self.tmp / "log"
        self.fail_step = self.tmp / "fail_step"
        self.fail_step.write_text("")

    def run_script(self, *args, **extra):
        self.log.write_text("")
        base = {k: v for k, v in os.environ.items() if k != "PDK_ROOT"}
        env = dict(base, KLT_CMD=str(self.root / "bin/klt"), LOG=str(self.log),
                   FAIL_STEP=str(self.fail_step), **extra)
        result = subprocess.run(["bash", str(self.root / "rtl/regen_digital.sh"), *args],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        return result, [line.strip() for line in self.log.read_text().splitlines()]

    def test_n32_chain_in_order_with_the_n32_synth_request(self):
        result, calls = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        # The lint reads the staged report, before it replaces the previous one.
        self.assertRegex(calls.pop(1), r"^klt env-provenance lint-envelope rtl/synth/"
                                       r"\.stage\.\w+/antifuse_digital_top\.synth\.report\.json$")
        self.assertEqual(calls, [
            "klt synthesize rtl/synth/antifuse_digital_top.synth.json --pdk gf180mcuD --format json",
            "run_pnr.sh PDK_ROOT=unset", "run_drc.sh PDK_ROOT=unset", "run_lvs.sh PDK_ROOT=unset",
            "check_macro_ports.py rtl/pnr PDK_ROOT=unset",
        ])
        self.assertEqual(self.netlist.read_text(), "module antifuse_digital_top(); endmodule\n")
        self.assertEqual(json.loads(self.report.read_text()),
                         {"netlist_path": {"path": "rtl/synth/.klt/run/out.v"}})
        self.assert_no_scratch_left()

    def assert_no_scratch_left(self):
        self.assertEqual(sorted(p.name for p in (self.root / "rtl/synth").iterdir()),
                         ["antifuse_digital_top.synth.json", "antifuse_digital_top.synth.report.json",
                          "antifuse_digital_top_synth.v", "n3", "staged_synth.sh"])

    def test_n32_synthesis_naming_a_missing_netlist_keeps_the_previous_pair(self):
        result, calls = self.run_script(STUB_NETLIST_PATH="rtl/synth/.klt/run/absent.v")
        self.assertEqual(result.returncode, 1)
        self.assertEqual(calls, [
            "klt synthesize rtl/synth/antifuse_digital_top.synth.json --pdk gf180mcuD --format json"])
        self.assertEqual((self.report.read_bytes(), self.netlist.read_bytes()),
                         (OLD_REPORT, OLD_NETLIST))
        self.assert_no_scratch_left()

    def test_n32_rejecting_envelope_lint_keeps_the_previous_pair(self):
        result, calls = self.run_script(STUB_LINT_RC="3")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertEqual([c.split()[1] for c in calls], ["synthesize", "env-provenance"])
        self.assertEqual((self.report.read_bytes(), self.netlist.read_bytes()),
                         (OLD_REPORT, OLD_NETLIST))
        self.assert_no_scratch_left()

    def test_n3_chain_uses_the_n3_synth_wrapper_and_selector(self):
        result, calls = self.run_script("--n3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [
            "run_synth.sh PDK_ROOT=unset", "run_pnr.sh --n3 PDK_ROOT=unset",
            "run_drc.sh --n3 PDK_ROOT=unset", "run_lvs.sh --n3 PDK_ROOT=unset",
            "check_macro_ports.py rtl/pnr --n3 PDK_ROOT=unset",
        ])

    def test_a_deck_beside_rtl_is_the_pdk_root_of_every_step(self):
        (self.root / "pdk/gf180mcuD").mkdir(parents=True)
        result, calls = self.run_script("--n3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([c.split()[-1] for c in calls], [f"PDK_ROOT={self.root}/pdk"] * 5)

    def test_a_host_run_keeps_its_own_pdk_root(self):
        env_pdk = self.tmp / "host-pdk"
        env_pdk.mkdir()
        self.log.write_text("")
        base = {k: v for k, v in os.environ.items() if k != "PDK_ROOT"}
        env = dict(base, KLT_CMD=str(self.root / "bin/klt"), LOG=str(self.log),
                   FAIL_STEP=str(self.fail_step), PDK_ROOT=str(env_pdk))
        result = subprocess.run(["bash", str(self.root / "rtl/regen_digital.sh"), "--n3"],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log.read_text().count(f"PDK_ROOT={env_pdk}"), 5)

    def test_a_failing_step_stops_the_chain_with_its_exit_status(self):
        chain = ["run_pnr.sh", "run_drc.sh", "run_lvs.sh", "check_macro_ports.py"]
        for i, step in enumerate(chain):
            with self.subTest(step=step):
                self.fail_step.write_text(step)
                result, calls = self.run_script()
                self.assertEqual(result.returncode, 3, result.stderr)
                ran = [c.split()[0] for c in calls]
                self.assertEqual(ran[-1], step)
                for later in chain[i + 1:]:
                    self.assertNotIn(later, ran)
                self.fail_step.write_text("")

    def test_the_scratch_is_removed_after_a_failure(self):
        self.fail_step.write_text("run_pnr.sh")
        result, _ = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / "rtl/synth/.klt").exists())

    def test_usage(self):
        result, calls = self.run_script("--n9")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
