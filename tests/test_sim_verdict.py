"""Tests for the shared Icarus setup, compilation and verdict in
verification/sim_verdict.sh (unittest; also runs under pytest).

The Verilog bench runners (run_decode.sh, run_spi_regs.sh) give every
configuration its verdict through ``sim_verdict``, and the simulator's own exit
status is part of that verdict: a passing transcript printed by a ``vvp`` that
exited nonzero is a failure whose transcript is still shown (issue #833), so
the digital cold start cannot pass on a crashed simulator. The tool check, the
scratch directory and the compilation come from the same file (issue #846): a
runner that cannot create its scratch directory stops before it compiles
anything, instead of compiling into root-relative paths. These tests run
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
# A command line that compiles a configuration into the scratch directory: the
# bench compile each runner used to own before it moved into sim_verdict.sh.
OWN_BENCH_COMPILE = re.compile(r"(?m)^\s*iverilog\s.*\$work")
# The setup and compile error handling each runner used to do inline before
# they moved into sim_verdict.sh (issue #846).
OWN_SETUP = ("missing tool", "mktemp", "compile failed")

# (runner, arguments, configurations it simulates)
RUNNERS = (
    ("run_decode.sh", (), 5),
    ("run_spi_regs.sh", (), 5),
    ("run_spi_regs.sh", ("--quick",), 1),
)

PASSING = "[PASS] injected_named_test\nRESULT: ALL 3 TESTS PASSED\n"
FAILING = "[FAIL] injected_named_test\nRESULT: ALL 3 TESTS FAILED\n"

# Both fakes append every invocation to $FAKE_LOG, one ``<tool> <arguments>``
# line per call, so a test can see what a runner invoked and when.
FAKE_IVERILOG = """\
#!/bin/sh
echo "iverilog $*" >> "$FAKE_LOG"
while [ $# -gt 0 ]; do
    if [ "$1" = -o ]; then shift; : > "$1"; fi
    shift
done
exit "${FAKE_IVERILOG_RC:-0}"
"""
FAKE_VVP = """\
#!/bin/sh
echo "vvp $*" >> "$FAKE_LOG"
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


class _RunnerWithFakeTools(unittest.TestCase):
    """The real runners with fake tools on PATH, and nothing else: only the
    executables the runners and the fakes need are exposed, so a host
    iverilog / vvp can never be picked up by mistake."""

    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.addCleanup(self._td.cleanup)
        self.tmp = Path(self._td.name)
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
        self.log = self.tmp / "invocations.log"

    def run_runner(self, runner, args, vvp_status, extra_env=None):
        # A fresh log per run, so invocations() describes this run alone.
        self.log.unlink(missing_ok=True)
        env = {"PATH": f"{self.bin}:{self.commands}",
               "FAKE_TRANSCRIPT": str(self.transcript),
               "FAKE_VVP_RC": str(vvp_status),
               "FAKE_LOG": str(self.log)}
        env.update(extra_env or {})
        return subprocess.run([str(VERIFICATION / runner), *args], capture_output=True,
                              text=True, env=env, timeout=120)

    def invocations(self):
        """Every invocation the fakes logged, in order: one ``<tool>
        <arguments>`` line per call."""
        return self.log.read_text().splitlines() if self.log.exists() else []


class RunnerVerdictTests(_RunnerWithFakeTools):
    """Both launchers give the same verdict from the same simulator outcome."""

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


class RunnerSetupTests(_RunnerWithFakeTools):
    """Both launchers take the tool check, the scratch directory and the
    compilation from sim_verdict.sh, and stop before the first compile when
    the scratch directory cannot be created (issue #846)."""

    def test_failed_scratch_directory_stops_the_runner_before_any_compile(self):
        # A TMPDIR that does not exist makes `mktemp -d` fail. Before the setup
        # moved into sim_verdict.sh, each runner went on to compile every
        # configuration into root-relative paths such as /sim_32.vvp.
        for runner, args, _ in RUNNERS:
            with self.subTest(runner=runner, args=args):
                r = self.run_runner(runner, args, 0,
                                    {"TMPDIR": str(self.tmp / "no-such-dir")})
                self.assertEqual(r.returncode, 2, r.stderr)
                self.assertEqual(self.invocations(), [],
                                 f"{runner} invoked a tool without a scratch directory")
                self.assertIn("mktemp", r.stderr)
                self.assertNotIn("compile failed", r.stderr)
                self.assertEqual(r.stdout, "")

    def test_compile_failure_is_reported_and_the_suite_continues(self):
        for runner, args, configs in RUNNERS:
            with self.subTest(runner=runner, args=args):
                r = self.run_runner(runner, args, 0, {"FAKE_IVERILOG_RC": "1"})
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertEqual(
                    r.stderr.count("compile failed"), configs,
                    "each configuration must report its own compile failure")
                self.assertEqual(r.stdout.count("=== config"), configs,
                                 "the suite stopped at the first compile failure")
                self.assertTrue(r.stdout.rstrip().endswith("SUITE FAILED"), r.stdout)
                calls = self.invocations()
                self.assertEqual(len(calls), configs)
                self.assertTrue(all(c.startswith("iverilog ") for c in calls),
                                "a failed compile still started the simulator")

    def test_both_runners_set_up_and_compile_through_the_shared_library(self):
        for runner, _, _ in RUNNERS:
            with self.subTest(runner=runner):
                text = (VERIFICATION / runner).read_text()
                self.assertIn(SOURCE_LINE, text)
                for fragment in OWN_SETUP:
                    self.assertNotIn(
                        fragment, text,
                        f"{runner} still owns {fragment!r} instead of sim_verdict.sh")
                self.assertIsNone(
                    OWN_BENCH_COMPILE.search(text),
                    f"{runner} compiles the bench itself, not sim_verdict.sh")


if __name__ == "__main__":
    unittest.main()
