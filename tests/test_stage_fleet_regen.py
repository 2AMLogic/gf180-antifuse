"""scripts/stage_fleet_regen.py builds the source tarball a fleet regeneration
of the digital macro runs from (issue #820): rtl/ at one commit plus a pruned
gf180mcuD deck, since the heavy batch image bakes no PDK. A stand-in for klt
resolves a fake install.
"""

import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/stage_fleet_regen.py"

SC = "libs.ref/gf180mcu_fd_sc_mcu7t5v0"
PDK_FILES = (
    "SOURCES", ".config/x",
    f"{SC}/lef/gf180mcu_fd_sc_mcu7t5v0.lef", f"{SC}/techlef/nom.tlef",
    f"{SC}/gds/gf180mcu_fd_sc_mcu7t5v0.gds", f"{SC}/verilog/primitives.v",
    f"{SC}/cdl/gf180mcu_fd_sc_mcu7t5v0.cdl", f"{SC}/spice/gf180mcu_fd_sc_mcu7t5v0.spice",
    f"{SC}/lib/a__tt_025C_1v80.lib", f"{SC}/lib/b__ss_125C_1v62.lib",
    f"{SC}/mag/cell.mag", f"{SC}/maglef/cell.mag",
    "libs.tech/klayout/tech/gf180mcu.lyt", "libs.tech/klayout/tech/gf180mcu.lyp",
    "libs.tech/klayout/tech/gf180mcu.map", "libs.tech/klayout/tech/macros/x.lym",
    "libs.tech/klayout/tech/scripts/x.py", "libs.tech/klayout/tech/pymacros/x.py",
    "libs.tech/klayout/tech/drc/rule_decks/x.drc", "libs.tech/klayout/tech/lvs/x.lvs",
    "libs.tech/ngspice/x.cir", "libs.tech/xschem/x.sch",
    "libs.ref/gf180mcu_fd_io/x", "libs.ref/gf180mcu_fd_pr/x",
)
KEPT = {f for f in PDK_FILES if not f.startswith((
    "libs.tech/klayout/tech/drc/", "libs.tech/klayout/tech/lvs/", "libs.tech/ngspice",
    "libs.tech/xschem", f"{SC}/mag", "libs.ref/gf180mcu_fd_io", "libs.ref/gf180mcu_fd_pr"))}


class StageFleetRegenTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.pdk = self.tmp / "ciel"
        variant = self.pdk / "gf180mcuD"
        for name in PDK_FILES:
            path = variant / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name + "\n")
        (variant / "SOURCES").write_text("open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7\n")
        self.klt = self.tmp / "klt"
        self.klt.write_text(
            "#!/bin/sh\n"
            'echo \'{"root": "%s", "variant": "gf180mcuD", '
            '"version": "open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7", '
            '"assets": {"libs_ref": "%s/libs.ref", "klayout": "%s/libs.tech/klayout"}}\'\n'
            % (self.pdk, variant, variant))
        self.klt.chmod(0o755)
        self.out = self.tmp / "stage"

    def run_script(self, *args, commit="HEAD"):
        env = dict(os.environ, KLT_CMD=str(self.klt))
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--source-dir", str(ROOT),
             "--commit", commit, "--out", str(self.out), *args],
            cwd=self.tmp, env=env, capture_output=True, text=True)
        return result

    def members(self):
        with tarfile.open(self.out / "source.tar.gz") as tar:
            return {m.name.lstrip("./") for m in tar.getmembers() if m.isfile()}

    def test_tarball_carries_rtl_and_the_pruned_deck(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        names = self.members()
        self.assertIn("rtl/regen_digital.sh", names)
        self.assertIn("rtl/pnr/run_pnr.sh", names)
        self.assertIn("rtl/pnr/n3/antifuse_digital_top.lvs.json", names)
        self.assertNotIn("README.md", names)
        self.assertNotIn("signoff/manifest.json", names)
        self.assertIn("SOURCE_COMMIT", names)
        pdk = {n[len("pdk/gf180mcuD/"):] for n in names if n.startswith("pdk/gf180mcuD/")}
        self.assertEqual(pdk, KEPT | {"PRUNED.json"})
        with tarfile.open(self.out / "source.tar.gz") as tar:
            record = json.load(tar.extractfile("./pdk/gf180mcuD/PRUNED.json"))
            sources = tar.extractfile("./pdk/gf180mcuD/SOURCES").read().decode()
        self.assertEqual(record["open_pdks"], "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7")
        self.assertEqual(record["variant"], "gf180mcuD")
        self.assertIn("libs.tech/klayout/tech/drc", record["excluded"])
        self.assertIn("open_pdks f6eeac7dad", sources)
        self.assertIn("--script rtl/regen_digital.sh --shard=--a2 --shard='--n3 --a2'", result.stdout)
        self.assertIn("--pip uv", result.stdout)
        self.assertIn("--wait-for-capacity 600", result.stdout)
        self.assertIn("--issue 820", result.stdout)
        self.assertIn("--image-profile heavy", result.stdout)

    def test_a_shard_argument_is_passed_through(self):
        result = self.run_script("--shard=--n3 --a2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("--script rtl/regen_digital.sh --shard='--n3 --a2' ", result.stdout)

    def test_the_tarball_is_cut_at_the_named_commit(self):
        # Self-contained: a throwaway two-commit repo, so the case does not
        # depend on the ambient checkout's history depth (CI clones depth 1).
        repo = self.tmp / "fixture-repo"
        (repo / "rtl").mkdir(parents=True)

        def git(*args):
            return subprocess.run(
                ["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                 "-c", "commit.gpgsign=false", *args],
                check=True, capture_output=True, text=True).stdout.strip()

        git("init", "-q")
        (repo / "rtl/marker.txt").write_text("first\n")
        git("add", "-A")
        git("commit", "-q", "-m", "first")
        first = git("rev-parse", "HEAD")
        (repo / "rtl/marker.txt").write_text("second\n")
        git("commit", "-q", "-am", "second")
        self.assertNotEqual(first, git("rev-parse", "HEAD"))

        env = dict(os.environ, KLT_CMD=str(self.klt))
        result = subprocess.run(
            [sys.executable, "-I", str(SCRIPT), "--source-dir", str(repo),
             "--commit", "HEAD~1", "--out", str(self.out)],
            cwd=self.tmp, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        with tarfile.open(self.out / "source.tar.gz") as tar:
            sha = tar.extractfile("./SOURCE_COMMIT").read().decode().strip()
            marker = tar.extractfile("./rtl/marker.txt").read().decode()
        self.assertEqual(sha, first)
        self.assertEqual(marker, "first\n")

    def test_without_a_resolvable_pdk_it_stops_before_touching_aws(self):
        self.klt.write_text("#!/bin/sh\necho '{}' \nexit 1\n")
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertIn("klt pdk find", result.stderr)
        self.assertFalse((self.out / "source.tar.gz").exists())

    def test_a_filled_out_dir_is_refused(self):
        self.out.mkdir()
        (self.out / "precious").write_text("x")
        result = self.run_script()
        self.assertEqual(result.returncode, 1)
        self.assertTrue((self.out / "precious").exists())


if __name__ == "__main__":
    unittest.main()
