#!/usr/bin/env python3
"""Report header/delimiter width mismatches in tracked Markdown files."""

import os
import re
import subprocess
from pathlib import Path

FENCE = re.compile(r"`{3,}|~{3,}")
DELIMITER_CELL = re.compile(r":?-+:?")


def cells(row):
    # Mask each backslash escape before looking for optional outer pipes or
    # splitting cells. A pair of backslashes leaves the following pipe visible.
    masked = re.sub(r"\\.", "x", row)
    return masked.removeprefix("|").removesuffix("|").split("|")


def mismatches(text):
    fence = ""
    header = ""
    for lineno, line in enumerate(text.splitlines(), 1):
        if line.expandtabs(4).startswith("    "):
            header = ""
            continue

        row = line.strip()
        if fence:
            if row.startswith(fence) and not row.strip(fence[0]):
                fence = ""
            continue

        marker = FENCE.match(row)
        if marker and (row[0] == "~" or "`" not in row[marker.end() :]):
            fence = marker[0]
            header = ""
            continue

        # A bare line of dashes can underline a heading.
        if header and "|" in row and "-" in row:
            delimiter = cells(row)
            valid = [bool(DELIMITER_CELL.fullmatch(c.strip())) for c in delimiter]
            width = len(cells(header))
            if all(valid):
                if width != len(delimiter):
                    yield lineno - 1, width, len(delimiter)
            elif any(valid) and all(
                ok or not cell.strip() for ok, cell in zip(valid, delimiter)
            ):
                # An empty cell, as from a doubled outer pipe: not a table at all.
                yield lineno - 1, width, len(delimiter)
        header = row


def main():
    top = subprocess.check_output(["git", "rev-parse", "--show-toplevel"])
    root = Path(os.fsdecode(top).removesuffix("\n"))
    tracked = subprocess.check_output(["git", "ls-files", "-z", "--", "*.md"], cwd=root)
    failed = False
    for name in tracked.split(b"\0")[:-1]:
        path = Path(os.fsdecode(name))
        for lineno, header, delim in mismatches(
            (root / path).read_text(encoding="utf-8")
        ):
            print(f"{path}:{lineno} header={header} delim={delim}")
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
