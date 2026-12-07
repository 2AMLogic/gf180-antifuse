"""Tests for the shared simulator verdict in verification/sim_verdict.sh
(unittest; also runs under pytest).

The Verilog bench runners (run_decode.sh, run_spi_regs.sh) give every
configuration its verdict through ``sim_verdict``, and the simulator's own exit
status is part of that verdict: a passing transcript printed by a ``vvp`` that
exited nonzero is a failure whose transcript is still shown (issue #833), so
the digital cold start cannot pass on a crashed simulator. These tests run
offline -- fake ``iverilog`` / ``vvp`` executables stand in for the tools, so
no simulator is needed.
"""
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

VERIFICATION = Path(__file__).resolve().parent.parent / "verification"
LIBRARY = VERIFICATION / "sim_verdict.sh"
SOURCE_LINE = '. "$here/sim_verdict.sh"'
# A command line that starts the simulator: what each runner used to do inline.
OWN_SIMULATOR_CALL = re.compile(r"(?m)^\s*vvp\s")

# (runner, arguments, configurations it simulates)
RUNNERS = (
    ("run_decode.sh", (), 5),
    ("run_spi_regs.sh", (), 4),
    ("run_spi_regs.sh", ("--quick",), 1),
)

PASSING = "[PASS] injected_named_test\nRESULT: ALL 3 TESTS PASSED\n"
FAILING = "[FAIL] injected_named_test\nRESULT: ALL 3 TESTS FAILED\n"

FAKE_IVERILOG = """\
#!/bin/sh
while [ $# -gt 0 ]; do
    if [ "$1" = -o ]; then shift; : > "$1"; fi
    shift
done
"""
FAKE_VVP = """\
#!/bin/sh
cat "$FAKE_TRANSCRIPT"
exit "$FAKE_VVP_RC"
"""


def write_fake(path: Path, body: str) -> None:
    path.write_text(body)
    path.chmod(0o755)


class SimVerdictFunctionTests(unittest.TestCase):
    """``sim_verdict`` on its own: the return code follows the simulator exit
    status and the transcript, and the transcript is printed either way."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)
        self.transcripts = {}
        for name, body in (("passing", PASSING), ("failing", FAILING), ("empty", "")):
            path = self.tmp / f"{name}.txt"
            path.write_text(body)
            self.transcripts[name] = path

    def verdict(self, transcript, vvp_status):
        """Runs ``sim_verdict`` against a stub simulator. Returns
        (return code, what the function printed, transcript file, stderr)."""
        transcript = shlex.quote(str(self.transcripts[transcript]))
        simulator = f"cat {transcript}; return {vvp_status}"
        script = "\n".join([
            f"vvp() {{ {simulator}; }}",
            f". {shlex.quote(str(LIBRARY))}",
            "sim_verdict image.vvp transcript.txt",
            'printf "rc=%s\\nVERDICT-END\\n" "$?"',
            "cat transcript.txt",
        ])
        r = subprocess.run(["bash", "-c", script], capture_output=True, text=True,
                           cwd=self.tmp, timeout=60)
        printed, _, transcript_file = r.stdout.partition("VERDICT-END\n")
        return printed.rstrip("\n").splitlines()[-1], printed, transcript_file, r.stderr

    def test_zero_exit_with_passing_transcript_passes(self):
        rc, printed, _, stderr = self.verdict("passing", 0)
        self.assertEqual(rc, "rc=0", stderr)
        self.assertIn("RESULT: ALL 3 TESTS PASSED", printed)
        self.assertEqual(stderr, "")

    def test_nonzero_exit_fails_even_with_a_passing_transcript(self):
        for status in (1, 73, 127, 139):
            with self.subTest(vvp_status=status):
                rc, printed, _, stderr = self.verdict("passing", status)
                self.assertEqual(rc, "rc=1")
                self.assertIn("RESULT: ALL 3 TESTS PASSED", printed,
                              "the transcript of a failed simulator was hidden")
                self.assertIn(f"vvp exited {status}", stderr)

    def test_zero_exit_with_failing_transcript_fails(self):
        rc, _, _, stderr = self.verdict("failing", 0)
        self.assertEqual(rc, "rc=1")
        self.assertNotIn("vvp exited", stderr)

    def test_zero_exit_without_result_line_fails(self):
        rc, _, _, stderr = self.verdict("empty", 0)
        self.assertEqual(rc, "rc=1")
        self.assertNotIn("vvp exited", stderr)

    def test_transcript_file_holds_the_simulator_output(self):
        _, _, transcript_file, _ = self.verdict("passing", 0)
        self.assertEqual(transcript_file, PASSING)


class RunnerVerdictTests(unittest.TestCase):
    """The real runners with fake tools on PATH: both launchers give the same
    verdict from the same simulator outcome."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)
        # Only expose the executables the runners and the fakes need, so a
        # host iverilog / vvp can never be picked up by mistake.
        self.commands = self.tmp / "commands"
        self.commands.mkdir()
        for name in ("bash", "cat", "dirname", "env", "grep", "mktemp", "rm"):
            executable = shutil.which(name)
            if executable is None:
                self.skipTest(f"{name} is not on PATH")
            (self.commands / name).symlink_to(executable)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        write_fake(self.bin / "iverilog", FAKE_IVERILOG)
        write_fake(self.bin / "vvp", FAKE_VVP)
        self.transcript = self.tmp / "transcript.txt"

    def run_runner(self, runner, args, vvp_status):
        env = {"PATH": f"{self.bin}:{self.commands}",
               "FAKE_TRANSCRIPT": str(self.transcript),
               "FAKE_VVP_RC": str(vvp_status)}
        return subprocess.run([str(VERIFICATION / runner), *args], capture_output=True,
                              text=True, env=env, timeout=120)

    def test_clean_simulator_passes_every_configuration(self):
        self.transcript.write_text(PASSING)
        for runner, args, configs in RUNNERS:
            with self.subTest(runner=runner, args=args):
                r = self.run_runner(runner, args, 0)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertTrue(r.stdout.rstrip().endswith("ALL CONFIGURATIONS PASSED"),
                                r.stdout)
                self.assertEqual(r.stdout.count("RESULT: ALL 3 TESTS PASSED"), configs)
                self.assertNotIn("vvp exited", r.stderr)

    def test_passing_transcript_from_a_failed_simulator_is_rejected(self):
        self.transcript.write_text(PASSING)
        for runner, args, configs in RUNNERS:
            with self.subTest(runner=runner, args=args):
                r = self.run_runner(runner, args, 73)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertTrue(r.stdout.rstrip().endswith("SUITE FAILED"), r.stdout)
                self.assertEqual(r.stdout.count("RESULT: ALL 3 TESTS PASSED"), configs,
                                 "the transcript of a failed simulator was hidden")
                self.assertEqual(r.stderr.count("vvp exited 73"), configs)

    def test_failing_transcript_is_still_rejected(self):
        self.transcript.write_text(FAILING)
        for runner, args, _ in RUNNERS:
            with self.subTest(runner=runner, args=args):
                r = self.run_runner(runner, args, 0)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertTrue(r.stdout.rstrip().endswith("SUITE FAILED"), r.stdout)
                self.assertNotIn("vvp exited", r.stderr)

    def test_missing_result_line_is_still_rejected(self):
        self.transcript.write_text("")
        for runner, args, _ in RUNNERS:
            with self.subTest(runner=runner, args=args):
                r = self.run_runner(runner, args, 0)
                self.assertEqual(r.returncode, 1, r.stdout)
                self.assertTrue(r.stdout.rstrip().endswith("SUITE FAILED"), r.stdout)

    def test_both_runners_give_the_verdict_through_the_shared_function(self):
        for runner, _, _ in RUNNERS:
            with self.subTest(runner=runner):
                text = (VERIFICATION / runner).read_text()
                self.assertIn(SOURCE_LINE, text)
                self.assertIsNone(OWN_SIMULATOR_CALL.search(text),
                                  f"{runner} invokes vvp itself instead of sim_verdict")


if __name__ == "__main__":
    unittest.main()
