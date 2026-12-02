# Decision Record: The WORK_PLAN Plan-Body Gate Accepts Generator-Emitted Hold Suffixes

**Status**: Ratified. Operator ruling of 2026-12-01 (@rjwalters, attended
`/fleet:decide` round `20261201-r23`, question `r23-af677`, recorded on
#677): option (a) — "Amend the plan-body gate to allow the hold suffixes
the installed Guide generator emits." This record **supersedes** the
blanket ban on `*(held)*` inside the `guide:plan-body` markers that #420
ruled and #430 pinned in `tests/test_work_plan_block.py`. What #420
protected stays protected: the plan body must be reproducible from the
installed Guide generator, with no hand edits. A hand-added hold
annotation is still a failure; only the generator's own shapes are
admitted. The installed Guide role is neither patched nor suppressed
locally, and its output is not rewritten.
**Date**: 2026-12-02 (ruling dated 2026-12-01)
**Scope**: `tests/test_work_plan_block.py` and the region of `WORK_PLAN.md`
between `<!-- guide:plan-body:start -->` and `<!-- guide:plan-body:end -->`.
It changes no circuit, layout, simulation, measurement, or
Loom-provisioned file, and it does not edit `WORK_PLAN.md`.
**Evidence**: the generator contract measured in the installed
`.loom/roles/guide.md` at `83a433cc` (2026-12-02; the curation measured the
same lines at `5d7c8ec0`, 2026-12-02): `open_pr_annotation()` lines
2770–2777, `approved_hold_suffix()` lines 2793–2815, `render_plan_body()`
lines 2820–3098 (`$held_sfx` line 2862, the `Approved (Awaiting Merge)`
blurb line 3074), `verify_plan_provenance()` lines 3308–3386. Gate
behaviour measured on `origin/main:WORK_PLAN.md` (0 hold suffixes) and on
PR #676 head `e8a61a46` (7 bare `*(held)*`, 8 `*(held: champion
ratification hold)*`, one `` `*(held …)*` `` blurb): the pre-#677 gate
reported exactly the 7 bare rows (CI run 46703338719); the amended gate
reports 0 on both files.

## Problem

The #420 / #430 gate banned the literal `*(held)*` anywhere inside the
markers, on the premise — stated in its own docstring — that the
generator "emits only `*(curated)*` / `*(architect)*` / `*(hermit)*`
annotations — never `*(held)*`". The installed generator since learned to
emit hold suffixes itself: its comments attribute `$held_sfx` to Loom
#13908 and `approved_hold_suffix()` to #15325. Against that generator the
premise is false and the gate contradicts the generator. A faithful Guide
render (PR #676, machine-rendered receipt in its body) failed CI on 7
rows, and hand-stripping the suffixes would only be undone by the next
Guide run — the drift loop #420 exists to prevent, arriving from the
opposite direction. This was the third recurrence after #420 and #430.
The operator chose direction (a), accept the generator's output, over
direction (b), constrain the generator, which would diverge from the
installed role and re-diverge on every resync.

## Decision

The gate is amended from a substring ban to a section-aware structural
check of the generator's contract. Inside the markers:

1. Bullet rows (`- **#N**: …`) may carry a hold suffix only as the
   generator emits it:

   | Section (`## …`) | Trailing hold suffix | Emitted by |
   |---|---|---|
   | `Operator Attention: Merge-Risk-Hold Pileup` | ` *(held)*` or ` *(held: <reason>)*` | `approved_hold_suffix()` |
   | `Approved (Awaiting Merge)` | ` *(held)*` or ` *(held: <reason>)*`, after the optional ` — closes #A, #B` | `approved_hold_suffix()` |
   | `Very Important`, `Important`, `PRs Awaiting Review`, `Epics` | bare ` *(held)*` | `$held_sfx` |
   | `Proposed` | bare ` *(held)*`, immediately after ` *(curated)*` | `$held_sfx` |
   | `Proposed (Architect / Hermit)` | bare ` *(held)*`, immediately after ` *(architect)*` or ` *(hermit)*` | `$held_sfx` |
   | `Ready`, `Issues with Open PRs (Not Dispatchable)`, `In Progress`, `Backlog Balance`, any unrecognised heading | none | — |

2. `<reason>` follows `approved_hold_suffix()`: non-empty, single line,
   trimmed, at most 160 code points (the generator truncates to
   `.[0:159] + "…"`), and free of the characters its `clean` filter strips
   or replaces — `*`, `<`, `>`, `[`, `]`, backslash, backtick and `|`.
   `_` is allowed: `clean` replaces it in free-text reasons, but
   `blocked by <owner>/<repo>#N` keeps it from `blocker_repo`.
3. Non-bullet lines may carry `*(held…)*` only as the `Approved (Awaiting
   Merge)` blurb's `` `*(held …)*` `` code span. The `Issues with Open PRs
   (Not Dispatchable)` stage annotations are plain parentheses
   (`#662 (held)`), not hold suffixes.
4. A literal `*(held)*` **mid-title** is not a suffix and is not flagged
   (#677's own title carries one). Text outside the markers is out of
   scope.
5. Everything else is rejected with a line-numbered error: a hold suffix
   in a section that emits none; the reasoned form in a section that emits
   bare only; a malformed reason (empty, over 160, untrimmed, forbidden
   character); a duplicated hold suffix; an out-of-order one
   (`*(held)* *(curated)*`); a hold suffix not immediately preceded by its
   section tag in `Proposed` or `Proposed (Architect / Hermit)`; a
   hold-shaped fragment left at the end of a row once its well-formed
   tokens are stripped; and `*(held…)*` on any non-bullet line outside the
   blurb's code span.

## Division of responsibility

| Check | Where | When | What it can see |
|---|---|---|---|
| `verify_plan_provenance()` | installed Guide role | generation time, with `gh` | live titles, labels, park records and closing refs: that each row's suffix is the one the forge justifies |
| `check_work_plan()` | `tests/test_work_plan_block.py` | CI, offline | the committed text: that every hold suffix has a shape and a section the generator produces |

Neither replaces the other. The offline gate cannot tell a suffix the
forge no longer justifies from a fresh one — it never reads labels, and
must not: CI has no `gh` auth, and a live check would fail the moment
labels move after commit. The Guide-side check cannot protect a commit
made without it. Together they keep #420's invariant: the committed region
is reproducible from the generator.

## Known limits

- **A title that itself ends with `*(held)*` is indistinguishable from a
  suffix.** In a section that emits no hold suffix it is rejected; ahead
  of a real suffix it reads as a duplicate. The pre-#677 gate rejected
  such a title anywhere in the row, so the amended gate is strictly
  narrower.
- **The gate pins the contract as measured above.** If a Loom resync
  changes which sections or shapes the generator emits, the next faithful
  Guide render turns this test red. That is the signal to re-measure
  `render_plan_body()` and amend this record — never to hand-strip
  suffixes or patch the installed role.

## When the gate fails

Regenerate the region with the installed Guide (`update_work_plan()`),
never by hand. A row the generator did not write is the failure #420
described, whatever the suffix says.

## Verification

```bash
python3 -I -m unittest discover -s tests -p 'test_work_plan_block.py' -v
python3 scripts/check_markdown_tables.py
```

`tests/test_work_plan_block.py` carries a verbatim excerpt of PR #676's
rendered region (`e8a61a46`) as its positive fixture; `check_work_plan()`
returns `[]` on that full file as well as on `origin/main:WORK_PLAN.md`.

## Superseded

- **#420** — "WORK_PLAN.md `*(held)*` annotation is hand-applied
  post-generation and drifts between Guide runs": its hand-edit ban
  stands; its blanket ban on the suffix is superseded by this record.
- **#430** — "Guide plan-body block carries hand-applied annotations the
  generator never emits": same disposition.
