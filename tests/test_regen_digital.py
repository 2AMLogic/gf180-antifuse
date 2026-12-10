"""rtl/regen_digital.sh chains the digital flow for one build (issue #820):
synthesize, run_pnr.sh, run_drc.sh, run_lvs.sh and check_macro_ports.py, each
the repo's own runner, with stand-ins recording the order and the selector.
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
    echo '{"netlist_path": {"path": "rtl/synth/.klt/run/out.v"}}'
    ;;
esac
"""


class RegenDigitalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repo"
        for d in ("rtl/pnr/n3", "rtl/synth/n3", "bin"):
            (self.root / d).mkdir(parents=True)
        shutil.copy2(SCRIPT, self.root / "rtl/regen_digital.sh")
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
        klt = self.root / "bin/klt"
        klt.write_text(KLT_STUB)
        klt.chmod(0o755)
        self.log = self.tmp / "log"
        self.fail_step = self.tmp / "fail_step"
        self.fail_step.write_text("")

    def run_script(self, *args):
        self.log.write_text("")
        base = {k: v for k, v in os.environ.items() if k != "PDK_ROOT"}
        env = dict(base, KLT_CMD=str(self.root / "bin/klt"), LOG=str(self.log),
                   FAIL_STEP=str(self.fail_step))
        result = subprocess.run(["bash", str(self.root / "rtl/regen_digital.sh"), *args],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        return result, [line.strip() for line in self.log.read_text().splitlines()]

    def test_n32_chain_in_order_with_the_n32_synth_request(self):
        result, calls = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, [
            "klt synthesize rtl/synth/antifuse_digital_top.synth.json --pdk gf180mcuD --format json",
            "klt env-provenance lint-envelope rtl/synth/antifuse_digital_top.synth.report.json",
            "run_pnr.sh PDK_ROOT=unset", "run_drc.sh PDK_ROOT=unset", "run_lvs.sh PDK_ROOT=unset",
            "check_macro_ports.py rtl/pnr PDK_ROOT=unset",
        ])
        synth = self.root / "rtl/synth"
        self.assertEqual((synth / "antifuse_digital_top_synth.v").read_text(),
                         "module antifuse_digital_top(); endmodule\n")
        self.assertEqual(json.loads((synth / "antifuse_digital_top.synth.report.json").read_text()),
                         {"netlist_path": {"path": "rtl/synth/.klt/run/out.v"}})
        self.assertFalse((synth / ".klt").exists())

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
