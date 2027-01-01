"""``git_is_dirty`` and the run directory a deck experiment asks it to ignore (issue #816).

A record's provenance says whether it came from a clean checkout. A deck
experiment's saved reports live under its own ``corners/`` directory, untracked,
so an earlier run there made every later run in the same checkout read as dirty
although no source had changed. Pinned on a throwaway repository:

- without ``ignore`` any untracked file is dirty, as before;
- with the run directory ignored, its contents do not count;
- a modified tracked file and an untracked file elsewhere still do.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from harness import report as R  # noqa: E402


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   cwd=root, check=True, capture_output=True)


class DirtyCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        git(self.root, "init", "-q")
        (self.root / "sim" / "exp").mkdir(parents=True)
        (self.root / "sim" / "exp" / "model.py").write_text("X = 1\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "init")
        self.runs = self.root / "sim" / "exp" / "corners"

    def test_an_earlier_run_directory_is_not_a_source_change(self):
        self.assertFalse(R.git_is_dirty(self.root))
        (self.runs / "20270101-000000-abcdef0" / "fe").mkdir(parents=True)
        (self.runs / "20270101-000000-abcdef0" / "fe" / "report.json").write_text("{}\n")
        self.assertTrue(R.git_is_dirty(self.root))                        # the default counts every untracked file
        self.assertFalse(R.git_is_dirty(self.root, ignore=(self.runs,)))

    def test_a_source_change_is_still_dirty_with_the_run_directory_ignored(self):
        (self.runs / "r").mkdir(parents=True)
        (self.runs / "r" / "report.json").write_text("{}\n")
        (self.root / "sim" / "exp" / "new.py").write_text("Y = 2\n")
        self.assertTrue(R.git_is_dirty(self.root, ignore=(self.runs,)))
        (self.root / "sim" / "exp" / "new.py").unlink()
        self.assertFalse(R.git_is_dirty(self.root, ignore=(self.runs,)))
        (self.root / "sim" / "exp" / "model.py").write_text("X = 2\n")
        self.assertTrue(R.git_is_dirty(self.root, ignore=(self.runs,)))

    def test_a_directory_outside_the_checkout_excludes_nothing(self):
        with tempfile.TemporaryDirectory() as elsewhere:
            self.assertFalse(R.git_is_dirty(self.root, ignore=(Path(elsewhere) / "corners",)))
            (self.root / "untracked.txt").write_text("x\n")
            self.assertTrue(R.git_is_dirty(self.root, ignore=(Path(elsewhere) / "corners",)))


if __name__ == "__main__":
    unittest.main()
