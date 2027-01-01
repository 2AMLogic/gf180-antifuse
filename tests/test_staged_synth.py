"""rtl/synth/n3/run_synth.sh, rtl/synth/a2/run_synth.sh and
rtl/synth/n3/a2/run_synth.sh replace a build's synthesis report and mapped
netlist as a pair, through rtl/synth/staged_synth.sh (issue #913). When the
parameter check, the port check or the envelope lint rejects a run, both
previous files stay byte for byte; an accepted run installs both new ones in
that build's directory. The wrappers' --check and --rerun are the same step's
(issue #972): klt's verification of the committed report alone, on klt's exit
status, before anything is staged. rtl/synth and rtl/synth/n3 hold the pre-A2
pairs, historical evidence (signoff/pre-a2-audit.json): the shared step
verifies them and refuses the run that would map the current RTL over them,
called through the wrapper or directly, however the directory is spelled. A
stand-in for klt emits the report and the netlist each case asks for.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SYNTH = Path(__file__).resolve().parents[1] / "rtl/synth"
TOP = "antifuse_digital_top"
BUILDS = ("n3", "a2", "n3/a2")
# The pre-A2 builds, under rtl/synth: N = 32 (which has no wrapper) and N = 3.
FROZEN = (".", "n3")
A2_PORTS = "clk, bd_detect, pump_en, pump_ready"
# The builds a plain run may write: the post-A2 ones.
REQUESTED = {"a2": ("{}", A2_PORTS), "n3/a2": ('{"N": 3}', A2_PORTS)}
OLD_REPORT = b'{"previous": "report"}\n'
OLD_NETLIST = b"// previous netlist\n"

# One call per log line. A `synthesize` carrying `--check` is a verification:
# it exits $STUB_CHECK_RC and writes nothing. Any other `synthesize` writes a
# mapped netlist declaring $STUB_PORTS into the request directory's scratch and
# prints a report carrying $STUB_PARAMETERS; $STUB_NETLIST_PATH overrides the
# netlist path the report names. `lint-envelope` keeps a copy of the file it
# was given and exits $STUB_LINT_RC. (STUB_ names: the step's own shell
# variables stay out of it.)
KLT_STUB = r"""#!/bin/sh
echo "$*" >> "$KLT_LOG"
case "$1" in
  synthesize)
    case " $* " in *" --check "*) exit "${STUB_CHECK_RC:-0}" ;; esac
    scratch=$(dirname "$2")/.klt/synthesize/run-new
    mkdir -p "$scratch"
    echo "module antifuse_digital_top($STUB_PORTS); endmodule" > "$scratch/out.v"
    echo "{\"parameters\": $STUB_PARAMETERS, \"netlist_path\": {\"path\": \"${STUB_NETLIST_PATH:-$scratch/out.v}\"}}"
    ;;
  env-provenance)
    cp "$3" "$LINTED"
    exit "${STUB_LINT_RC:-0}"
    ;;
esac
"""


class StagedSynthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repo"
        (self.root / "rtl/synth").mkdir(parents=True)
        shutil.copy2(SYNTH / "staged_synth.sh", self.root / "rtl/synth/staged_synth.sh")
        for build in BUILDS:
            d = self.root / "rtl/synth" / build
            d.mkdir(parents=True)
            shutil.copy2(SYNTH / build / "run_synth.sh", d / "run_synth.sh")
            (d / f"{TOP}.synth.json").write_text("{}")
            (d / f"{TOP}.synth.report.json").write_bytes(OLD_REPORT)
            (d / f"{TOP}_synth.v").write_bytes(OLD_NETLIST)
        for name, data in ((f"{TOP}.synth.json", b"{}"), (f"{TOP}.synth.report.json", OLD_REPORT),
                           (f"{TOP}_synth.v", OLD_NETLIST)):
            (self.root / "rtl/synth" / name).write_bytes(data)
        self.klt = self.tmp / "klt"
        self.klt.write_text(KLT_STUB)
        self.klt.chmod(0o755)
        self.log = self.tmp / "klt.log"
        self.linted = self.tmp / "linted.json"

    def run_synth(self, build, *args, parameters, ports="clk", **extra):
        self.log.write_text("")
        self.linted.unlink(missing_ok=True)
        env = dict(os.environ, KLT_CMD=str(self.klt), KLT_LOG=str(self.log),
                   LINTED=str(self.linted), STUB_PARAMETERS=parameters, STUB_PORTS=ports,
                   **extra)
        result = subprocess.run([str(self.root / "rtl/synth" / build / "run_synth.sh"), *args],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        return result, self.log.read_text().splitlines()

    def run_step(self, *args, **extra):
        """The shared step called directly, with a stub that would complete a run."""
        self.log.write_text("")
        env = dict(os.environ, KLT_CMD=str(self.klt), KLT_LOG=str(self.log), LINTED=str(self.linted),
                   STUB_PARAMETERS="{}", STUB_PORTS=A2_PORTS, **extra)
        result = subprocess.run([str(self.root / "rtl/synth/staged_synth.sh"), *args],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        return result, self.log.read_text().splitlines()

    def pair(self, build):
        d = self.root / "rtl/synth" / build
        return ((d / f"{TOP}.synth.report.json").read_bytes(),
                (d / f"{TOP}_synth.v").read_bytes())

    def assert_previous_pair_kept(self, build):
        self.assertEqual(self.pair(build), (OLD_REPORT, OLD_NETLIST))
        self.assert_no_stage_left(build)

    def assert_no_stage_left(self, build):
        d = self.root / "rtl/synth" / build
        self.assertEqual(sorted(p.name for p in d.iterdir()),
                         sorted([".klt", f"{TOP}.synth.json", f"{TOP}.synth.report.json",
                                 f"{TOP}_synth.v", "run_synth.sh"]
                                + (["a2"] if build == "n3" else [])))

    def assert_nothing_staged(self, build):
        self.assertFalse(list((self.root / "rtl/synth" / build).glob(".stage.*")))

    def assert_new_pair_installed(self, build, parameters, ports):
        report, netlist = self.pair(build)
        scratch = f"rtl/synth/{build}/.klt/synthesize/run-new/out.v"
        self.assertEqual(json.loads(report),
                         {"parameters": parameters, "netlist_path": {"path": scratch}})
        self.assertEqual(netlist, f"module {TOP}({ports}); endmodule\n".encode())
        # The lint saw the report that was installed, not the one it replaced.
        self.assertEqual(self.linted.read_bytes(), report)
        self.assert_no_stage_left(build)

    def test_a_plain_run_on_the_pre_a2_pair_is_refused(self):
        for args in ((), ("",)):  # no argument, and the one empty argument that means the same
            with self.subTest(args=args):
                result, calls = self.run_synth("n3", *args, parameters='{"N": 3}')
                self.assertEqual(result.returncode, 2)
                self.assertIn("rtl/synth/n3 is pre-A2 evidence and is not regenerated", result.stderr)
                self.assertIn("rtl/synth/n3/a2/run_synth.sh", result.stderr)
                self.assertEqual(calls, [])
                self.assertEqual(self.pair("n3"), (OLD_REPORT, OLD_NETLIST))
                self.assert_nothing_staged("n3")

    def test_the_shared_step_refuses_a_run_on_either_pre_a2_build(self):
        link = self.root / "alias"
        link.symlink_to(self.root / "rtl/synth")
        for build, spellings in {
            ".": ("rtl/synth", "rtl/synth/", "./rtl/synth", "rtl/synth/a2/..", "rtl//synth", "alias",
                  str(self.root / "rtl/synth")),
            "n3": ("rtl/synth/n3", "./rtl/synth/n3/", "rtl/synth/n3/a2/..", "alias/n3",
                   str(self.root / "rtl/synth/n3")),
        }.items():
            for directory in spellings:
                for checks in ((), ("--parameters", "{}", "--port", "bd_detect")):
                    with self.subTest(directory=directory, checks=checks):
                        result, calls = self.run_step(directory, *checks)
                        self.assertEqual(result.returncode, 2, result.stderr)
                        frozen = "rtl/synth" if build == "." else "rtl/synth/n3"
                        self.assertIn(f"{frozen} is pre-A2 evidence and is not regenerated", result.stderr)
                        self.assertIn(f"{frozen}/a2/run_synth.sh", result.stderr)
                        self.assertEqual(calls, [])
                        self.assertEqual(self.pair(build), (OLD_REPORT, OLD_NETLIST))
                        self.assert_nothing_staged(build)

    def test_the_shared_step_still_verifies_either_pre_a2_build(self):
        for build, directory in zip(FROZEN, ("rtl/synth", "rtl/synth/n3")):
            for mode, tail in (("--check", ""), ("--rerun", " --rerun")):
                with self.subTest(directory=directory, mode=mode):
                    result, calls = self.run_step(directory, mode, STUB_CHECK_RC="3")
                    self.assertEqual(result.returncode, 3, result.stderr)
                    self.assertEqual(calls, [
                        f"synthesize {directory}/{TOP}.synth.json --pdk gf180mcuD "
                        f"--check {directory}/{TOP}.synth.report.json{tail}"])
                    self.assertEqual(self.pair(build), (OLD_REPORT, OLD_NETLIST))

    def test_the_shared_step_still_runs_a_post_a2_build(self):
        result, calls = self.run_step("rtl/synth/a2", "--parameters", "{}")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(calls), 2, calls)
        self.assert_new_pair_installed("a2", {}, A2_PORTS)
        for build in FROZEN:
            self.assertEqual(self.pair(build), (OLD_REPORT, OLD_NETLIST))

    def test_n3_rejects_a_report_at_another_n(self):
        parameters, ports = REQUESTED["n3/a2"]
        result, _ = self.run_synth("n3/a2", parameters='{"N": 17}', ports=ports)
        self.assertEqual(result.returncode, 1)
        self.assertIn("{'N': 17}", result.stderr)
        self.assert_previous_pair_kept("n3/a2")

    def test_a2_rejects_a_mapped_top_without_the_post_a2_ports(self):
        for build in ("a2", "n3/a2"):
            with self.subTest(build=build):
                result, _ = self.run_synth(build, parameters=REQUESTED[build][0], ports="clk")
                self.assertEqual(result.returncode, 1)
                self.assertIn("['bd_detect', 'pump_en', 'pump_ready']", result.stderr)
                self.assert_previous_pair_kept(build)

    def test_a2_rejects_a_report_at_non_default_parameters(self):
        result, _ = self.run_synth("a2", parameters='{"N": 3}', ports=REQUESTED["a2"][1])
        self.assertEqual(result.returncode, 1)
        self.assertIn("{'N': 3}", result.stderr)
        self.assert_previous_pair_kept("a2")

    def test_a_rejecting_envelope_lint_keeps_the_previous_pair(self):
        for build, (parameters, ports) in REQUESTED.items():
            with self.subTest(build=build):
                result, calls = self.run_synth(build, parameters=parameters, ports=ports,
                                               STUB_LINT_RC="3")
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertTrue(calls[-1].startswith("env-provenance lint-envelope "), calls)
                self.assert_previous_pair_kept(build)

    def test_a_report_naming_a_missing_netlist_keeps_the_previous_pair(self):
        for build, (parameters, ports) in REQUESTED.items():
            with self.subTest(build=build):
                result, calls = self.run_synth(build, parameters=parameters, ports=ports,
                                               STUB_NETLIST_PATH="rtl/synth/.klt/absent.v")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(len(calls), 1, calls)  # rejected before the lint
                self.assert_previous_pair_kept(build)

    def test_a_failing_synthesis_keeps_the_previous_pair(self):
        self.klt.write_text('#!/bin/sh\necho "$*" >> "$KLT_LOG"\necho partial\nexit 4\n')
        result, calls = self.run_synth("n3/a2", parameters='{"N": 3}')
        self.assertEqual(result.returncode, 4)
        self.assertEqual(len(calls), 1, calls)
        self.assertEqual(self.pair("n3/a2"), (OLD_REPORT, OLD_NETLIST))
        self.assertEqual(sorted(p.name for p in (self.root / "rtl/synth/n3/a2").iterdir()),
                         [f"{TOP}.synth.json", f"{TOP}.synth.report.json", f"{TOP}_synth.v",
                          "run_synth.sh"])

    def test_an_accepted_run_installs_both_files_in_its_own_directory(self):
        for build, (parameters_text, ports) in REQUESTED.items():
            with self.subTest(build=build):
                parameters = json.loads(parameters_text)
                for other in BUILDS:
                    d = self.root / "rtl/synth" / other
                    (d / f"{TOP}.synth.report.json").write_bytes(OLD_REPORT)
                    (d / f"{TOP}_synth.v").write_bytes(OLD_NETLIST)
                result, calls = self.run_synth(build, parameters=parameters_text, ports=ports)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls[0], f"synthesize rtl/synth/{build}/{TOP}.synth.json "
                                            "--pdk gf180mcuD --format json")
                self.assertRegex(calls[1], rf"^env-provenance lint-envelope rtl/synth/{build}/"
                                            rf"\.stage\.\w+/{TOP}\.synth\.report\.json$")
                self.assertEqual(len(calls), 2, calls)
                self.assert_new_pair_installed(build, parameters, ports)
                for other in BUILDS:
                    if other != build:
                        self.assertEqual(self.pair(other), (OLD_REPORT, OLD_NETLIST), other)

    def test_one_empty_argument_is_the_plain_run(self):
        # `run_synth.sh "$mode"` with mode unset to '' builds, as with no argument.
        for build, (parameters_text, ports) in REQUESTED.items():
            with self.subTest(build=build):
                result, calls = self.run_synth(build, "", parameters=parameters_text, ports=ports)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(len(calls), 2, calls)
                self.assert_new_pair_installed(build, json.loads(parameters_text), ports)

    def test_check_and_rerun_only_verify_the_committed_report(self):
        for build in BUILDS:
            for mode, tail in (("--check", ""), ("--rerun", " --rerun")):
                with self.subTest(build=build, mode=mode):
                    result, calls = self.run_synth(build, mode, parameters="{}")
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(calls, [
                        f"synthesize rtl/synth/{build}/{TOP}.synth.json --pdk gf180mcuD "
                        f"--check rtl/synth/{build}/{TOP}.synth.report.json{tail}"])
                    self.assertEqual(self.pair(build), (OLD_REPORT, OLD_NETLIST))
                    self.assert_nothing_staged(build)

    def test_check_and_rerun_exit_with_klts_status(self):
        for build in BUILDS:
            for mode in ("--check", "--rerun"):
                with self.subTest(build=build, mode=mode):
                    result, calls = self.run_synth(build, mode, parameters="{}", STUB_CHECK_RC="7")
                    self.assertEqual(result.returncode, 7, result.stderr)
                    self.assertEqual(len(calls), 1, calls)
                    self.assertEqual(self.pair(build), (OLD_REPORT, OLD_NETLIST))
                    self.assert_nothing_staged(build)

    def test_usage(self):
        for build in BUILDS:
            # A second mode after the first is not one of the three either.
            for args in (("--n9",), ("--check", "--rerun"), ("", ""), ("", "--check"),
                         ("--check", "")):
                with self.subTest(build=build, args=args):
                    result, calls = self.run_synth(build, *args, parameters="{}")
                    self.assertEqual(result.returncode, 2)
                    # The diagnostic names the launcher that was invoked.
                    self.assertIn(f"usage: {self.root}/rtl/synth/{build}/run_synth.sh "
                                  "[--check|--rerun]", result.stderr)
                    self.assertEqual(calls, [])
                    self.assertEqual(self.pair(build), (OLD_REPORT, OLD_NETLIST))

    def test_the_shared_step_refuses_arguments_it_does_not_know_before_synthesizing(self):
        self.log.write_text("")
        env = dict(os.environ, KLT_CMD=str(self.klt), KLT_LOG=str(self.log))
        # An empty or blank value would drop the check its option asks for, so it is
        # refused too (issue #916), as is a second mode after the first. The stub
        # completes a run here, so one that got past the refusal would replace the pair.
        env.update(LINTED=str(self.linted), STUB_PARAMETERS='{"N": 17}', STUB_PORTS="clk")
        for args in (["rtl/synth/n3", "--ports", "clk"], ["rtl/synth/n3", "--parameters"], [],
                     ["rtl/synth/n3", "--parameters", ""], ["rtl/synth/n3", "--port", ""],
                     ["rtl/synth/n3", "--port", " "], ["rtl/synth/n3", "--check", "--rerun"]):
            with self.subTest(args=args):
                result = subprocess.run([str(self.root / "rtl/synth/staged_synth.sh"), *args],
                                        cwd=self.tmp, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("usage:", result.stderr)
        self.assertEqual(self.log.read_text(), "")
        self.assertEqual(self.pair("n3"), (OLD_REPORT, OLD_NETLIST))

    def test_the_shared_step_verifies_the_committed_report_on_its_own(self):
        # Called the way a launcher calls it: the mode, then the build's checks,
        # which a verification accepts and does not run.
        for mode, tail in (("--check", ""), ("--rerun", " --rerun")):
            with self.subTest(mode=mode):
                self.log.write_text("")
                env = dict(os.environ, KLT_CMD=str(self.klt), KLT_LOG=str(self.log))
                result = subprocess.run(
                    [str(self.root / "rtl/synth/staged_synth.sh"), "rtl/synth/n3/a2", mode,
                     "--parameters", '{"N": 3}', "--port", "bd_detect"],
                    cwd=self.tmp, env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(self.log.read_text().splitlines(), [
                    f"synthesize rtl/synth/n3/a2/{TOP}.synth.json --pdk gf180mcuD "
                    f"--check rtl/synth/n3/a2/{TOP}.synth.report.json{tail}"])
                self.assertEqual(self.pair("n3/a2"), (OLD_REPORT, OLD_NETLIST))
                self.assert_nothing_staged("n3/a2")

    def test_the_shared_step_needs_the_callers_klt_command(self):
        env = {k: v for k, v in os.environ.items() if k != "KLT_CMD"}
        result = subprocess.run([str(self.root / "rtl/synth/staged_synth.sh"), "rtl/synth/n3"],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertIn("KLT_CMD", result.stderr)
        self.assertEqual(self.pair("n3"), (OLD_REPORT, OLD_NETLIST))
        self.assertFalse(list((self.root / "rtl/synth/n3").glob(".stage.*")))


if __name__ == "__main__":
    unittest.main()
