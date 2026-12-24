"""rtl/regen_digital.sh completes or builds one post-A2 build of the digital
flow (issue #820) beside the pre-A2 evidence, never over it: at N = 3 the
synthesis wrapper, run_pnr.sh, run_drc.sh, run_lvs.sh and check_macro_ports.py,
each the repo's own runner, with stand-ins recording the order and the
selectors; at N = 32 only the LEF writer and the same three checks, because
rtl/pnr/a2 is the route rtl/sta/a2 times (issue #857).
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "rtl/regen_digital.sh"

STEP = r"""#!/usr/bin/env bash
name=$(basename "$0")
echo "$name ${*:+$* }PDK_ROOT=${PDK_ROOT-unset}" >> "$LOG"
[ -z "${STUB_SCRATCH:-}" ] || mkdir -p "$STUB_SCRATCH"
[ ! -f "$FAIL_STEP" ] || [ "$(cat "$FAIL_STEP")" != "$name" ] || exit 3
"""
LEF_STUB = r'''import os, sys
name = "macro_lef.py"
open(os.environ["LOG"], "a").write("%s %s PDK_ROOT=%s\n" % (name, " ".join(sys.argv[1:]), os.environ.get("PDK_ROOT", "unset")))
sys.exit(3 if open(os.environ["FAIL_STEP"]).read() == name else 0)
'''
CHECK_STUB = r'''import os, sys
name = "check_macro_ports.py"
open(os.environ["LOG"], "a").write("%s %s PDK_ROOT=%s\n" % (name, " ".join(sys.argv[1:]), os.environ.get("PDK_ROOT", "unset")))
sys.exit(3 if open(os.environ["FAIL_STEP"]).read() == name else 0)
'''
# The hash-bound pre-A2 sets: replacing any of these is what the script must never do.
PRE_A2_DIRS = ("rtl/synth", "rtl/pnr", "rtl/synth/n3", "rtl/pnr/n3")
PRE_A2 = ("rtl/synth/antifuse_digital_top_synth.v", "rtl/synth/n3/antifuse_digital_top_synth.v",
          "rtl/pnr/antifuse_digital_top.gds", "rtl/pnr/antifuse_digital_top.attest.json",
          "rtl/pnr/n3/antifuse_digital_top.gds")
PDK = "PDK_ROOT={pdk}"
N32 = ["macro_lef.py rtl/pnr/a2 " + PDK, "run_drc.sh --a2 " + PDK, "run_lvs.sh --a2 " + PDK,
       "check_macro_ports.py rtl/pnr --a2 " + PDK]
N3 = ["run_synth.sh " + PDK, "run_pnr.sh --n3 --a2 " + PDK, "run_drc.sh --n3 --a2 " + PDK,
      "run_lvs.sh --n3 --a2 " + PDK, "check_macro_ports.py rtl/pnr --n3 --a2 " + PDK]
CHAINS = {"--a2": N32, "--n3 --a2": N3}
ARGS = {"--a2": ("--a2",), "--n3 --a2": ("--n3", "--a2")}


class RegenDigitalTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repo"
        for d in ("rtl/pnr/a2", "rtl/pnr/n3", "rtl/pnr/n3/a2", "rtl/synth/n3",
                  "rtl/synth/n3/a2", "bin"):
            (self.root / d).mkdir(parents=True)
        shutil.copy2(SCRIPT, self.root / "rtl/regen_digital.sh")
        for step, text in (("pnr/run_pnr.sh", STEP), ("pnr/run_drc.sh", STEP),
                           ("pnr/run_lvs.sh", STEP), ("synth/n3/a2/run_synth.sh", STEP)):
            path = self.root / "rtl" / step
            path.write_text(text)
            path.chmod(0o755)
        (self.root / "rtl/pnr/macro_lef.py").write_text(LEF_STUB)
        (self.root / "rtl/pnr/check_macro_ports.py").write_text(CHECK_STUB)
        for name in PRE_A2:
            (self.root / name).write_bytes(b"pre-A2 " + name.encode() + b"\n")
        self.log = self.tmp / "log"
        self.fail_step = self.tmp / "fail_step"
        self.fail_step.write_text("")

    def run_script(self, *args, **extra):
        self.log.write_text("")
        base = {k: v for k, v in os.environ.items() if k != "PDK_ROOT"}
        env = dict(base, LOG=str(self.log), FAIL_STEP=str(self.fail_step), **extra)
        result = subprocess.run(["bash", str(self.root / "rtl/regen_digital.sh"), *args],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        return result, [line.strip() for line in self.log.read_text().splitlines()]

    def pre_a2_state(self):
        return {str(path.relative_to(self.root)): path.read_bytes()
                for d in PRE_A2_DIRS for path in (self.root / d).iterdir() if path.is_file()}

    def chain(self, key, pdk="unset"):
        return [line.format(pdk=pdk) for line in CHAINS[key]]

    def test_n32_completes_the_a2_route_without_routing_it_again(self):
        result, calls = self.run_script("--a2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, self.chain("--a2"))
        self.assertNotIn("run_pnr.sh", " ".join(calls))
        self.assertNotIn("run_synth.sh", " ".join(calls))

    def test_n3_chain_in_order_with_both_selectors(self):
        result, calls = self.run_script("--n3", "--a2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(calls, self.chain("--n3 --a2"))

    def test_the_pre_a2_evidence_is_left_byte_for_byte(self):
        before = self.pre_a2_state()
        self.assertEqual(set(before), set(PRE_A2) | {
            f"rtl/pnr/{name}" for name in ("run_pnr.sh", "run_drc.sh", "run_lvs.sh",
                                           "macro_lef.py", "check_macro_ports.py")})
        for args in ARGS.values():
            with self.subTest(args=args):
                result, _ = self.run_script(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.pre_a2_state(), before)

    def test_a_deck_beside_rtl_is_the_pdk_root_of_every_step(self):
        (self.root / "pdk/gf180mcuD").mkdir(parents=True)
        for key, args in ARGS.items():
            with self.subTest(args=args):
                result, calls = self.run_script(*args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, self.chain(key, f"{self.root}/pdk"))

    def test_a_host_run_keeps_its_own_pdk_root(self):
        env_pdk = self.tmp / "host-pdk"
        env_pdk.mkdir()
        self.log.write_text("")
        base = {k: v for k, v in os.environ.items() if k != "PDK_ROOT"}
        env = dict(base, LOG=str(self.log), FAIL_STEP=str(self.fail_step),
                   PDK_ROOT=str(env_pdk))
        result = subprocess.run(["bash", str(self.root / "rtl/regen_digital.sh"), "--n3", "--a2"],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log.read_text().count(f"PDK_ROOT={env_pdk}"), len(N3))

    def test_a_failing_step_stops_the_chain_with_its_exit_status(self):
        for key, args in ARGS.items():
            chain = self.chain(key)
            names = [line.split()[0] for line in chain]
            for i, step in enumerate(names):
                with self.subTest(args=args, step=step):
                    self.fail_step.write_text(step)
                    result, calls = self.run_script(*args)
                    self.assertEqual(result.returncode, 3, result.stderr)
                    self.assertEqual([c.split()[0] for c in calls], names[:i + 1])
                    self.fail_step.write_text("")

    def test_the_scratch_is_removed_after_a_run_and_after_a_failure(self):
        scratch = self.root / "rtl/pnr/n3/a2/.klt/run"
        for failing in ("", "run_drc.sh"):
            with self.subTest(failing=failing):
                self.fail_step.write_text(failing)
                result, _ = self.run_script("--n3", "--a2", STUB_SCRATCH=str(scratch))
                self.assertEqual(result.returncode, 3 if failing else 0, result.stderr)
                self.assertFalse(scratch.exists())

    def test_usage(self):
        for args in ((), ("--n3",), ("--n9",), ("--a2", "--n3"), ("--a2", "--a2"), ("--n3", "--a2", "--a2")):
            with self.subTest(args=args):
                result, calls = self.run_script(*args)
                self.assertEqual(result.returncode, 2)
                self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()
