"""Exercise the Markdown table check against a temporary Git index."""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CHECKER = Path(__file__).resolve().parents[1] / "scripts/check_markdown_tables.py"


class MarkdownTableTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)

    def track(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        subprocess.run(["git", "add", "--", name], cwd=self.repo, check=True)

    def check_tables(self):
        return subprocess.run(
            [sys.executable, str(CHECKER)],
            cwd=self.repo,
            check=False,
            text=True,
            capture_output=True,
        )

    def test_reports_every_mismatch_at_its_header(self):
        self.track(
            "docs/gain data.md",
            "# Gain\n\n| input | max |gain| (V) |\n| :--- | ---: |\n",
        )
        self.track("pads.md", "Pad | Name | Domain\n--- | ---\n\nCode\n| --- | --- |\n")
        result = self.check_tables()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(
            (result.stdout + result.stderr).splitlines(),
            [
                "docs/gain data.md:3 header=4 delim=2",
                "pads.md:1 header=3 delim=2",
                "pads.md:4 header=1 delim=2",
            ],
        )

    def test_reports_a_delimiter_row_with_an_empty_cell(self):
        self.track("a.md", "| A | B |\n|---|---:||\n\n| A | B |\n|---||\n")
        result = self.check_tables()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(
            (result.stdout + result.stderr).splitlines(),
            ["a.md:1 header=2 delim=3", "a.md:4 header=2 delim=2"],
        )

    def test_matching_tables_and_tracked_markdown_only(self):
        self.track(
            "valid.md",
            r"| input | \|gain\| |"
            "\n| :--- | ---: |\n\n"
            r"path\\| title ending in \|"
            "\n:--: | -\n\n"
            "Setext heading\n---\n",
        )
        broken = "| A | B |\n| --- |\n"
        self.track("example.txt", broken)
        (self.repo / "untracked.md").write_text(broken, encoding="utf-8")
        result = self.check_tables()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout + result.stderr, "")

    def test_skips_code_and_resumes_after_matching_closing_fence(self):
        broken = "| A | B |\n| --- |\n"
        for fence in ("```", "~~~"):
            with self.subTest(fence=fence):
                self.track(
                    "example.md",
                    f"  {fence * 2}markdown\n{fence}\n{broken} {fence * 2}\n"
                    "    | A | B |\n| --- |\n"
                    "| A | B |\n    | --- |\n" + broken,
                )
                result = self.check_tables()
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertEqual(
                    (result.stdout + result.stderr).splitlines(),
                    ["example.md:10 header=2 delim=1"],
                )


if __name__ == "__main__":
    unittest.main()
