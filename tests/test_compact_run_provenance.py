"""The run header the five compact macro drivers share (``deck_runner.write_run_provenance``)."""

import contextlib
import hashlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness import deck_runner  # noqa: E402


class RunProvenance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        for name in ("design.ngspice", "sm141064.ngspice", "smbb000149.ngspice", "driver.py", "parent.py"):
            (self.tmp / name).write_text(name)
        self.paths = SimpleNamespace(
            variant_dir=Path("/pdk/gf180mcuD"), revision="rev",
            design_ngspice=self.tmp / "design.ngspice", sm141064=self.tmp / "sm141064.ngspice",
            smbb000149=self.tmp / "smbb000149.ngspice")
        self.root = self.tmp / ".work" / "run-id"

    def write(self, version, **kwargs):
        output = io.StringIO()
        with mock.patch.object(deck_runner.subprocess, "check_output", **version), \
                mock.patch.object(deck_runner.R, "git_is_dirty", return_value=False) as dirty, \
                contextlib.redirect_stdout(output):
            deck_runner.write_run_provenance(
                self.root, self.tmp, self.tmp / "driver.py", self.paths,
                {"benches": ["b"], "temperatures_c": [27]}, **kwargs)
        dirty.assert_called_once_with(self.tmp)
        return output.getvalue()

    def test_the_file_is_byte_for_byte_the_recorded_layout(self):
        out = self.write({"return_value": "klt 1.0\n"},
                         input_hashes={"params": "p"},
                         parent_drivers={"parent_driver": self.tmp / "parent.py"})
        self.assertEqual(out, "Run run-id\n")
        digest = {p.name: hashlib.sha256(p.name.encode()).hexdigest() for p in self.tmp.glob("*.*")}
        expected = f"""{{
  "run": "run-id",
  "backend": "batch",
  "benches": [
    "b"
  ],
  "temperatures_c": [
    27
  ],
  "revision": "rev",
  "variant_dir": "/pdk/gf180mcuD",
  "models": {{
    "design.ngspice": "{digest['design.ngspice']}",
    "sm141064.ngspice": "{digest['sm141064.ngspice']}",
    "smbb000149.ngspice": "{digest['smbb000149.ngspice']}"
  }},
  "params": "p",
  "dirty": false,
  "driver": "{digest['driver.py']}",
  "parent_driver": "{digest['parent.py']}",
  "klt": "klt 1.0"
}}"""
        self.assertEqual((self.root / "provenance.json").read_bytes(), expected.encode())

    def test_a_missing_or_failing_klt_writes_nothing(self):
        for error in (FileNotFoundError("klt"), subprocess.CalledProcessError(1, "klt")):
            with self.subTest(error=error), self.assertRaises(type(error)):
                self.write({"side_effect": error})
            self.assertFalse(self.root.exists())

    def test_an_existing_header_is_never_replaced(self):
        self.root.mkdir(parents=True)
        (self.root / "provenance.json").write_text("first")
        with self.assertRaises(FileExistsError):
            self.write({"return_value": "klt"})
        self.assertEqual((self.root / "provenance.json").read_text(), "first")


if __name__ == "__main__":
    unittest.main()
