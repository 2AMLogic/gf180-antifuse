"""Guard on the generated plan-body block in WORK_PLAN.md (#677).

The Guide's plan-body generator (`render_plan_body` in the installed Guide
role) appends `*(held)*` / `*(held: <reason>)*` hold suffixes to its bullet
rows in exactly the sections and shapes pinned in
`spec/work-plan-gate-decision.md` (operator ruling 2026-12-01,
`20261201-r23` / `r23-af677`, superseding the #420 / #430 blanket ban).
A hold suffix outside that contract — wrong section, wrong order, wrong
reason shape, or on a non-bullet line — is not reproducible from the
generator and fails the way #420 made a hand-applied `*(held)*` fail.
Whether a given row *should* carry the suffix is live-label provenance,
enforced by Guide's `verify_plan_provenance()` at generation time; this
test is the offline structural half that CI runs without `gh`.

Read-only: this test never modifies WORK_PLAN.md or any Guide-owned file.
(unittest; also runs under pytest.)
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

START = "<!-- guide:plan-body:start -->"
END = "<!-- guide:plan-body:end -->"
HELD_PREFIX = "*(held"

# `approved_hold_suffix()` rows: ` *(held)*` or ` *(held: <reason>)*`.
REASON_HOLD_SECTIONS = frozenset(
    {"Operator Attention: Merge-Risk-Hold Pileup", "Approved (Awaiting Merge)"}
)
# `$held_sfx` rows: bare ` *(held)*` only.
BARE_HOLD_SECTIONS = frozenset(
    {
        "Very Important",
        "Important",
        "PRs Awaiting Review",
        "Proposed",
        "Proposed (Architect / Hermit)",
        "Epics",
    }
)
# Known sections that never carry one (any unrecognised heading is the same).
NO_HOLD_SECTIONS = frozenset(
    {
        "Ready",
        "Issues with Open PRs (Not Dispatchable)",
        "In Progress",
        "Backlog Balance",
    }
)
# Sections whose generator always writes a section tag immediately before
# the hold suffix.
HOLD_PREDECESSOR_TAGS = {
    "Proposed": ("curated",),
    "Proposed (Architect / Hermit)": ("architect", "hermit"),
}
APPROVED_SECTION = "Approved (Awaiting Merge)"
APPROVED_BLURB_SPAN = "`*(held …)*`"
REASON_MAX_LEN = 160
REASON_FORBIDDEN = "*<>[]\\`|"

BULLET_RE = re.compile(r"^- \*\*#\d+\*\*: (?P<rest>.*)$")
# A trailing ` *(tag)*` token. The `held` alternative is deliberately loose
# so a malformed hold suffix is judged, not left inside the title.
TRAILING_TAG_RE = re.compile(
    r" \*\((?P<tag>curated|architect|hermit|held[^*]*)\)\*$"
)
# What a row must not end with once its well-formed tokens are stripped: an
# unclosed ` *(held…` fragment, or a reason carrying a `*` (the generator
# strips `*`, so a well-formed token never contains one).
STRAY_HOLD_RE = re.compile(r" \*\(held(?:: .*\)\*|[^*]*)$")
REASON_RE = re.compile(r"^held: (?P<reason>.+)$")

MALFORMED = (
    "malformed hold suffix: the reason must be non-empty, at most 160"
    " characters, trimmed, and free of * < > [ ] \\ ` |"
)
NO_HOLD_HERE = (
    "hold suffix rejected: the plan-body generator emits none in this section"
)
DUPLICATED = "duplicated hold suffix"
OUT_OF_ORDER = (
    "out-of-order hold suffix: the generator emits it after the section tag"
)
REASON_NOT_HERE = (
    "reasoned hold suffix rejected: this section emits bare *(held)* only"
)
NON_BULLET = (
    "*(held…) on a non-bullet line: only the Approved (Awaiting Merge) blurb"
    " carries it, as the `*(held …)*` code span"
)


def extract_plan_body(text):
    """Return the generated region between the markers (markers excluded).

    Raises ValueError with a clear message when either marker is missing, so
    a malformed file fails loudly instead of passing vacuously.
    """
    head, sep, rest = text.partition(START)
    if not sep:
        raise ValueError(f"no {START} marker found in WORK_PLAN.md")
    body, sep, _tail = rest.partition(END)
    if not sep:
        raise ValueError(f"no {END} marker found in WORK_PLAN.md")
    return body


def _trailing_tags(rest):
    """Split a bullet's text into (head, tags): the ` *(tag)*` tokens
    stripped off its end, left to right, and what precedes them."""
    tags = []
    while True:
        match = TRAILING_TAG_RE.search(rest)
        if match is None:
            break
        tags.append(match.group("tag"))
        rest = rest[: match.start()]
    return rest, tags[::-1]


def _hold_tag(tag):
    """Return (has_reason, error) for one `held…` token."""
    if tag == "held":
        return False, None
    match = REASON_RE.match(tag)
    if match is not None:
        reason = match.group("reason")
        if (
            reason
            and reason == reason.strip()
            and len(reason) <= REASON_MAX_LEN
            and not any(ch in REASON_FORBIDDEN for ch in reason)
        ):
            return True, None
    return False, MALFORMED


def _bullet_error(section, rest):
    """Return the verdict for a bullet row's hold suffixes, or None."""
    head, tags = _trailing_tags(rest)
    stray = STRAY_HOLD_RE.search(head)
    holds = [tag for tag in tags if tag.startswith("held")]
    if not holds and stray is None:
        return None
    if section not in REASON_HOLD_SECTIONS and section not in BARE_HOLD_SECTIONS:
        return NO_HOLD_HERE
    if stray is not None:
        return "malformed hold suffix %r" % stray.group(0).strip()
    has_reason, error = _hold_tag(holds[0])
    if error is not None:
        return error
    if len(holds) > 1:
        return DUPLICATED
    if tags[-1] != holds[0]:
        return OUT_OF_ORDER
    predecessors = HOLD_PREDECESSOR_TAGS.get(section)
    if predecessors is not None and (len(tags) < 2 or tags[-2] not in predecessors):
        return (
            "hold suffix rejected: the generator writes %s immediately before it here"
            % " / ".join("*(%s)*" % tag for tag in predecessors)
        )
    if has_reason and section not in REASON_HOLD_SECTIONS:
        return REASON_NOT_HERE
    return None


def check_work_plan(text):
    """Return a list of error strings for hold suffixes the plan-body
    generator cannot have emitted (contract: spec/work-plan-gate-decision.md).
    """
    try:
        body = extract_plan_body(text)
    except ValueError as exc:
        return [str(exc)]
    # The body's first line is the remainder of the start-marker's own line.
    first_body_line = text[: text.index(START)].count("\n") + 1
    errors = []
    section = None
    for offset, line in enumerate(body.splitlines()):
        lineno = first_body_line + offset
        if line.startswith("## "):
            section = line[3:]
            continue
        bullet = BULLET_RE.match(line)
        if bullet is not None:
            verdict = _bullet_error(section, bullet.group("rest"))
        else:
            prose = line
            if section == APPROVED_SECTION:
                prose = prose.replace(APPROVED_BLURB_SPAN, "")
            verdict = NON_BULLET if HELD_PREFIX in prose else None
        if verdict is not None:
            errors.append(
                "plan-body block, line %d (section %r): %r — %s"
                " (#677, spec/work-plan-gate-decision.md)"
                % (lineno, section, line.strip(), verdict)
            )
    return errors


def errs(text):
    return check_work_plan(text)


def work_plan_errors():
    return errs((ROOT / "WORK_PLAN.md").read_text())


def plan(*lines):
    """A WORK_PLAN.md whose plan-body region is exactly `lines`."""
    return "# Work Plan\n\n" + "\n".join((START, *lines, END)) + "\n"


def lineno(text, row):
    """File line number of `row` inside `plan()` output."""
    return text[: text.index(row)].count("\n") + 1


def in_section(heading, *rows):
    return plan("## " + heading, "", *rows)


HOLD_FIXTURE = """\
# Work Plan

<!-- guide:plan-body:start -->
## Ready

- **#12**: fix the thing
- **#99**: other thing *(held)*
<!-- guide:plan-body:end -->
"""

CLEAN_FIXTURE = """\
# Work Plan

Hand notes with *(held)* outside the markers are fine.

<!-- guide:plan-body:start -->
## Ready

- **#12**: fix the thing
<!-- guide:plan-body:end -->

Trailing *(held)* prose is outside the block too.
"""

# Verbatim excerpt of the region PR #676 (head e8a61a46) rendered: every
# generator-emitted hold shape at its measured position.
PR676_FIXTURE = """\
# Work Plan

<!-- guide:plan-body:start -->
_Generated: 2026-12-01T17:26:31Z (snapshot; compare against live labels)_
## Operator Attention: Merge-Risk-Hold Pileup

Judge-approved PRs under a hold (`loom:blocked` or `loom:operator`) — a human merge decision, or the prerequisite shown, is missing.

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan *(held: champion ratification hold)*
- **#599**: feat: size the nine-bit (3 × 3) SPI demo for a shared Run 3 slot *(held: champion ratification hold)*

## Very Important

`loom:very-important` (one counts per workspace); every stage takes these first.

_None._

## Important

`loom:important`; taken before unlabelled work.

- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip
- **#636**: Run 3 demo: DRC, LVS and wafer.space precheck on the assembled demo top *(held)*
- **#637**: Run 3 demo: generate the program voltage on-die with the gf180-charge-pump and drop the VPP pad *(held)*

## Ready

Human-approved issues (`loom:issue`) ready for implementation — excluding held (`loom:blocked`/`loom:operator`/`loom:frozen`), `loom:building`, and issues with an open linked PR (native admission `OPEN_PR`; listed under Issues with Open PRs).

_None._

## Issues with Open PRs (Not Dispatchable)

`loom:issue` issues an open linked PR already holds — native admission would refuse them (`OPEN_PR`); listed with the PR and its stage, not counted above.

_None._

## In Progress

Issues currently being built (`loom:building`).

- **#176**: T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity

## PRs Awaiting Review

PRs waiting on Judge (`loom:review-requested`).

- **#662**: feat: route the demo legs to the 3 x 3 array and record the 45-corner post-layout run on the assembly

## Approved (Awaiting Merge)

PRs that passed review (`loom:pr`); unmarked PRs are queued for Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides).

- **#256**: docs(spec): propose constant-voltage TDDB and sub-programming soak plan — closes #255 *(held: champion ratification hold)*
- **#599**: feat: size the nine-bit (3 × 3) SPI demo for a shared Run 3 slot — closes #595 *(held: champion ratification hold)*

## Proposed

Issues carrying `loom:curated`.

- **#12**: Champion: Merge-Risk Hold Digest *(curated)* *(held)*
- **#176**: T1 item 4 (LVS clean, digital partition): klt lvs against the gate-level netlist with power_connectivity *(curated)*

## Proposed (Architect / Hermit)

- **#560**: Draw each Run 3 top-edge power pad in a single strip *(hermit)* *(held)*

## Epics

- **#10**: Track the gap to T1 sim-validated / bronze (klayout-tools design-evidence tiers) *(held)*
- **#203**: wafer.space Run 3 quarter slot (space not yet secured; GDS 2026-12-16 only if obtained): cut-down antifuse breakdown test chip

## Backlog Balance

| Bucket | Count |
|------|-------|
| Operator merge-risk holds | 4 |
| Held, no other bucket | 7 |
| Active epics | 2 |
<!-- guide:plan-body:end -->
"""

MID_TITLE_ROW = (
    "- **#677**: WORK_PLAN plan-body gate and the installed Guide generator"
    " disagree on *(held)* annotations (third recurrence after #420/#430)"
)
APPROVED_BLURB = (
    "PRs that passed review (`loom:pr`); unmarked PRs are queued for"
    " Champion auto-merge, PRs marked `*(held …)*` are not (the hold decides)."
)


class CommittedWorkPlanTests(unittest.TestCase):
    def test_committed_work_plan_matches_generator_hold_contract(self):
        self.assertEqual(work_plan_errors(), [])


class ExtractPlanBodyTests(unittest.TestCase):
    def test_extracts_region_between_markers(self):
        body = extract_plan_body(HOLD_FIXTURE)
        self.assertIn("**#99**", body)
        self.assertNotIn("guide:plan-body", body)

    def test_missing_start_marker_fails_clearly(self):
        with self.assertRaises(ValueError) as ctx:
            extract_plan_body("# Work Plan\n\nno markers here\n")
        self.assertIn("plan-body:start", str(ctx.exception))

    def test_unclosed_start_marker_fails_clearly(self):
        with self.assertRaises(ValueError) as ctx:
            extract_plan_body(START + "\nbody without end\n")
        self.assertIn("plan-body:end", str(ctx.exception))


class CheckWorkPlanTests(unittest.TestCase):
    def test_held_suffix_in_no_hold_section_fails(self):
        errors = errs(HOLD_FIXTURE)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("*(held)*", errors[0])
        self.assertIn("line 7", errors[0])

    def test_held_outside_markers_not_flagged(self):
        self.assertEqual(errs(CLEAN_FIXTURE), [])

    def test_missing_markers_reported_not_vacuous(self):
        errors = errs("# Work Plan\n\nno markers\n")
        self.assertEqual(len(errors), 1)
        self.assertIn("plan-body:start", errors[0])


class GeneratedHoldSuffixTests(unittest.TestCase):
    def test_pr676_shaped_block_passes(self):
        self.assertEqual(errs(PR676_FIXTURE), [])

    def test_bare_hold_suffix_allowed_in_every_hold_section(self):
        for section in sorted(REASON_HOLD_SECTIONS | BARE_HOLD_SECTIONS):
            with self.subTest(section=section):
                tags = HOLD_PREDECESSOR_TAGS.get(section, ())
                row = "- **#1**: title" + "".join(
                    " *(%s)*" % tag for tag in tags
                ) + " *(held)*"
                self.assertEqual(errs(in_section(section, row)), [])

    def test_unheld_rows_pass_without_a_suffix(self):
        for section in sorted(REASON_HOLD_SECTIONS | BARE_HOLD_SECTIONS):
            with self.subTest(section=section):
                tags = HOLD_PREDECESSOR_TAGS.get(section, ())
                row = "- **#1**: title" + "".join(
                    " *(%s)*" % tag for tag in tags
                )
                self.assertEqual(errs(in_section(section, row)), [])

    def test_reasoned_hold_suffix_allowed_in_approved_sections(self):
        for section in sorted(REASON_HOLD_SECTIONS):
            with self.subTest(section=section):
                errors = errs(
                    in_section(section, "- **#1**: title *(held: awaiting operator)*")
                )
                self.assertEqual(errors, [])
        self.assertEqual(
            errs(
                in_section(
                    APPROVED_SECTION,
                    "- **#1**: title — closes #7, #9 *(held: awaiting operator)*",
                )
            ),
            [],
        )

    def test_blocker_reason_keeps_underscore(self):
        self.assertEqual(
            errs(
                in_section(
                    "Operator Attention: Merge-Risk-Hold Pileup",
                    "- **#1**: title *(held: blocked by owner/repo_name#12)*",
                )
            ),
            [],
        )

    def test_reason_at_max_length_allowed(self):
        row = "- **#1**: title *(held: %s)*" % ("x" * REASON_MAX_LEN)
        self.assertEqual(
            errs(in_section("Operator Attention: Merge-Risk-Hold Pileup", row)), []
        )

    def test_mid_title_hold_not_flagged(self):
        for section in ("Ready", "Important", "Epics"):
            with self.subTest(section=section):
                self.assertEqual(errs(in_section(section, MID_TITLE_ROW)), [])
        self.assertEqual(
            errs(in_section("Proposed", MID_TITLE_ROW + " *(curated)*")), []
        )

    def test_approved_blurb_code_span_allowed(self):
        text = plan(
            "## " + APPROVED_SECTION,
            "",
            APPROVED_BLURB,
            "",
            "- **#1**: title",
        )
        self.assertEqual(errs(text), [])

    def test_plain_paren_stage_not_flagged(self):
        self.assertEqual(
            errs(
                in_section(
                    "Issues with Open PRs (Not Dispatchable)",
                    "- **#634**: title — open PR #662 (held), #665 (approved)",
                )
            ),
            [],
        )


class ForeignHoldSuffixTests(unittest.TestCase):
    def assert_one_error(self, text, row, *fragments):
        errors = errs(text)
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("line %d" % lineno(text, row), errors[0])
        for fragment in fragments:
            self.assertIn(fragment, errors[0])
        return errors[0]

    def test_bare_hold_rejected_in_no_hold_sections(self):
        row = "- **#1**: title *(held)*"
        for section in sorted(NO_HOLD_SECTIONS | {"Something Else"}):
            with self.subTest(section=section):
                text = in_section(section, row)
                self.assert_one_error(text, row, "*(held)*", "emits none")

    def test_reasoned_hold_rejected_in_bare_only_sections(self):
        for section in sorted(BARE_HOLD_SECTIONS):
            with self.subTest(section=section):
                tags = HOLD_PREDECESSOR_TAGS.get(section, ())
                row = "- **#1**: title" + "".join(
                    " *(%s)*" % tag for tag in tags
                ) + " *(held: awaiting operator)*"
                text = in_section(section, row)
                self.assert_one_error(text, row, "bare *(held)* only")

    def test_empty_reason_rejected(self):
        section = "Operator Attention: Merge-Risk-Hold Pileup"
        for row in ("- **#1**: title *(held: )*", "- **#1**: title *(held:)*"):
            with self.subTest(row=row):
                text = in_section(section, row)
                self.assert_one_error(text, row, "malformed")

    def test_duplicated_hold_rejected(self):
        for section in ("Important", "Operator Attention: Merge-Risk-Hold Pileup"):
            with self.subTest(section=section):
                row = "- **#1**: title *(held)* *(held)*"
                text = in_section(section, row)
                self.assert_one_error(text, row, "duplicated")

    def test_out_of_order_hold_rejected(self):
        cases = {
            "Proposed": "- **#1**: title *(held)* *(curated)*",
            "Proposed (Architect / Hermit)": "- **#1**: title *(held)* *(hermit)*",
            "Approved (Awaiting Merge)": (
                "- **#1**: title — closes #7 *(held)* *(curated)*"
            ),
        }
        for section, row in cases.items():
            with self.subTest(section=section):
                text = in_section(section, row)
                self.assert_one_error(text, row, "out-of-order")

    def test_hold_without_its_section_tag_rejected(self):
        cases = {
            "Proposed": "- **#1**: title *(held)*",
            "Proposed (Architect / Hermit)": (
                "- **#1**: title *(curated)* *(held)*"
            ),
        }
        for section, row in cases.items():
            with self.subTest(section=section):
                text = in_section(section, row)
                self.assert_one_error(text, row, "immediately before")

    def test_reason_too_long_rejected(self):
        row = "- **#1**: title *(held: %s)*" % ("x" * (REASON_MAX_LEN + 1))
        text = in_section("Operator Attention: Merge-Risk-Hold Pileup", row)
        self.assert_one_error(text, row, "malformed")

    def test_reason_metacharacters_rejected(self):
        for ch in REASON_FORBIDDEN:
            with self.subTest(ch=ch):
                row = "- **#1**: title *(held: before %s after)*" % ch
                text = in_section("Approved (Awaiting Merge)", row)
                self.assert_one_error(text, row, "malformed")

    def test_untrimmed_reason_rejected(self):
        for reason in (" leading", "trailing "):
            with self.subTest(reason=reason):
                row = "- **#1**: title *(held: %s)*" % reason
                text = in_section("Approved (Awaiting Merge)", row)
                self.assert_one_error(text, row, "malformed")

    def test_malformed_hold_shapes_rejected(self):
        shapes = ("*(held…)*", "*(held : reason)*", "*(held:reason)*", "*(held")
        for shape in shapes:
            with self.subTest(shape=shape):
                row = "- **#1**: title " + shape
                text = in_section("Operator Attention: Merge-Risk-Hold Pileup", row)
                self.assert_one_error(text, row, "malformed")

    def test_hold_on_non_bullet_line_rejected(self):
        approved = "## " + APPROVED_SECTION
        cases = [
            (["## Important", "", "This one is *(held)* for now."]),
            ([approved, "", "Hand note: *(held: awaiting operator)*"]),
            ([approved, "", APPROVED_BLURB + " And *(held)* in prose."]),
            (["## Epics", "", "- loose bullet *(held)*"]),
        ]
        for lines in cases:
            with self.subTest(lines=lines):
                text = plan(*lines)
                self.assert_one_error(text, lines[-1], "non-bullet")

    def test_blurb_code_span_rejected_outside_approved(self):
        text = plan("## Important", "", APPROVED_BLURB, "", "- **#1**: title")
        self.assert_one_error(text, APPROVED_BLURB, "non-bullet")


if __name__ == "__main__":
    unittest.main()
