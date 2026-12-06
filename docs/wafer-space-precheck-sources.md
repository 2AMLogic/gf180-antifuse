# wafer.space Run 3 precheck: what the public sources establish

Issue #338 tracks the wafer.space precheck evidence and the operator's
conversation with wafer.space and the PDK maintainers. This note records
the public tool and local measurements for step 1. The operator owns step 2,
including slot availability. The internal exception is recorded under #299.

**Verdict (AC6).** The public Run 3 KLayout DRC stage would reject
Candidate 2 as drawn. On the deck selected by the published precheck, the
unmodified `nfet_10v0_asym` produces all 20 previously tracked findings
plus one `MDN.10c`. The stage counts each finding as an error (S5/S6).
The bare-capacitor fallback removes those 21 device findings. Both cell
streams still fail the separate database-unit rule. See the replay below
for cell and deck identities. December 16 is the Run 3 deadline if space
is obtained (#203).

The verdict above is Candidate 2's result. The 2026-11-29 re-aimed question
— what the precheck enforces against the nine-bit Candidate 1 demo — is
answered in "Re-aimed reading" below, with its own verdict.

## Sources

The original source review was **2026-11-16**. The deck pins and KLayout
DRC settings in S2/S4/S9 were rechecked **2026-11-25**. Each entry pins the revision read; the
precheck and its inputs are updated between runs (the repository's own
history shows PDK/LibreLane bumps, S4/S3), so **every answer here is
revision-bound and must be re-read against the then-current precheck before
the 2026-12-16 GDS date (#203)**.

**S1.** `wafer-space/gf180mcu-precheck` README, at commit
`9b4e7dab6af073d02b81ecc368069540d2f67db9` (2026-10-20, "chore: update pdk
and librelane (#50)"; repo pushed 2026-10-20, Apache-2.0).
<https://github.com/wafer-space/gf180mcu-precheck>. Documents the stages:
single top cell matching `--top`; origin/dbu/max-metal (Metal5)/slot-size
checks; CoB id-marker and pad-opening checks; density; zero-area polygons;
KLayout antenna; **magic DRC**; **KLayout DRC**. Run instructions:
`PDK_ROOT=gf180mcu`, `PDK=gf180mcuD`, `python3 precheck.py --input
chip_top.gds`. The README names **no runset, deck file or version**, and
says **nothing** about PCell-internal findings, waivers or exceptions.

**S2.** Same repository, `precheck.py` at the same commit (695 lines, read in
full). Facts used below:

- PDK is hard-pinned: the script exits unless `PDK == "gf180mcuD"`.
- The flow (`PrecheckFlow`) is: ReadLayout, CheckTopLevel, CheckSize,
  GenerateID, KLayout.Render, KLayout.Density + checker, zero-area polygons +
  checker, KLayout.Antenna + checker, **Magic.DRC +
  `Checker.MagicDRC`**, **KLayout.DRC + `Checker.KLayoutDRC`**, WriteLayout.
- `"ERROR_ON_MAGIC_DRC": False` — commented in the source as "Do not error
  on magic DRC violations". No `ERROR_ON_KLAYOUT_DRC` override is set.
- `MAGIC_GDS_FLATGLOB` lists glob patterns for foundry-provided IO, SRAM and
  fill cells, commented "Prevent false positive DRC errors in I/O cells".
  `nfet_10v0_asym` does **not** appear in the list.
- `"KLAYOUT_DRC_OPTIONS": {"decks": "all,-antenna,-density,-cup", "variant":
  PDK, "workers": ...}` — the `cup` deck is disabled "for now"; the KLayout
  DRC otherwise runs **all** decks of the PDK's runset.

**S3.** Same repository, `flake.lock` at the same commit: the LibreLane
dependency is `github:librelane/librelane` branch `dev`, locked at
`99148a9c1e648cdfdb9d7b772481af32e0dfbe8b`; ciel is pinned at `3.1.0`.

**S4.** Same repository, `Makefile` at the same commit: the PDK is installed
with `ciel enable 792ef67037d74c8c51811eab3ce23cf793491296 --pdk-root
$(PDK_ROOT) --pdk-family $(PDK)` — an open-pdks build commit pin. The
DRC deck files themselves are not tracked in open-pdks; the build fetches
them from the gf180mcu process-verification sources (S8/S9). The Makefile
also clones `wafer-space/gf180mcu-example-layouts` (S12).

**S5.** LibreLane at the locked revision `99148a9`:
`librelane/steps/klayout.py`. For `gf180mcuA..D`, `KLayout.DRC` runs
`klayout -b -zz -r <KLAYOUT_DRC_RUNSET> -rd input=... -rd topcell=... -rd
report=...` plus one `-rd k=v` per `KLAYOUT_DRC_DEFINES` entry; it then
converts the XML report to the metric `klayout__drc_error__count`. The
converter counts **every** category in the report — no filtering by rule or
region. The precheck's `KLAYOUT_DRC_OPTIONS` dict reaches the runset as
`KLAYOUT_DRC_DEFINES` through the variable's own deprecation mapping in this
file.

**S6.** LibreLane at the same revision, `librelane/steps/checker.py`:
`Checker.KLayoutDRC` is a `MetricChecker` whose threshold is `Decimal(0)`,
and `MetricChecker.run` raises a deferred error when the metric exceeds it
(`metric_value > threshold`), unless `ERROR_ON_KLAYOUT_DRC` is set false;
**the default is true** (`default=True` on the variable). So any KLayout
DRC violation fails the precheck flow, which exits non-zero (S2's
`main()`). `Checker.MagicDRC` behaves the same on `magic__drc_error__count`
with default true — overridden to false by the precheck (S2), so magic
findings are counted and reported but **cannot fail the flow**.
`librelane/steps/magic.py` (same revision) shows magic's findings are parsed
from magic's own report into a generic count; the step's `MAGIC_GDS_FLATGLOB`
variable is documented as "Flatten cells by name pattern on input. May be
used to avoid false positive DRC errors."

**S7.** LibreLane at the same revision, `librelane/config/config.py`: PDK
variables (`KLAYOUT_DRC_RUNSET`, `KLAYOUT_DRC_DEFINES`) are loaded from
`$PDK_ROOT/$PDK/libs.tech/librelane/config.tcl` (fallback
`libs.tech/openlane/config.tcl`), i.e. from the installed PDK, not from
LibreLane itself.

**S8.** open-pdks at the precheck's pinned build commit `792ef67`
(`fossi-foundation/open-pdks`): `gf180mcu/librelane/config.tcl` stages the
PDK config that S7 loads. Verified identical (lines 159-162) in the local
ciel installs of `gf180mcuA` and `gf180mcuD` (this repo's pinned build;
repo-internal read 2026-11-16):

```
KLAYOUT_DRC_RUNSET = $PDK_ROOT/$PDK/libs.tech/klayout/tech/drc/gf180mcu.drc
KLAYOUT_DRC_OPTIONS = {variant: $PDK, decks: "all,-antenna,-density"}
```

The precheck runs the PDK's native KLayout runset, with the deck selection
in S2 overriding the default. S9 identifies the source revision of that
runset.

**S9.** The precheck's open-pdks build `792ef670` selects process-verification
(PV) commit `a561909c667ce1e8485313f5d280a7014f524e49` for
`gf180mcu_fd_pv`. Its Makefile reads the concrete commit from the manifest,
fetches the repository at that revision, and copies `klayout/drc/*` into
the installed PDK. [PDK manifest](https://github.com/fossi-foundation/open-pdks/blob/792ef67037d74c8c51811eab3ce23cf793491296/gf180mcu/gf180mcu.json#L105)
· [Fetch and install recipe](https://github.com/fossi-foundation/open-pdks/blob/792ef67037d74c8c51811eab3ce23cf793491296/gf180mcu/Makefile.in)

At this PV revision, `klayout/drc/options.rb` selects decks by tag.
`contact.rb`, `comp.rb` and `poly2.rb` register `CO.4`, `DF.6_MV` and
`PL.4_MV` respectively in the front-end decks. The newer upstream fix at
`6290c6342fdbf2849179bda6d345c72ed15b285b` changes which edges are
included for the latter two rules. Their thresholds stay the same, but their
findings on this PCell change. [Public shuttle PV deck](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/tree/a561909c667ce1e8485313f5d280a7014f524e49/klayout/drc)
· [Upstream change](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/42)

**S10.** wafer.space public site, read 2026-11-16: homepage states the Run 3
submission deadline **16 December 2026 AoE**; the technology page's flow is
"Design ... Sign-off: Complete DRC/LVS/ERC checks and follow our design
guidelines ... Submit"; the design-help page lists unaffiliated paid
services only. **No waiver, exception or PCell-tolerance policy is stated
anywhere on the pages read.**

**S11.** Run 1 guidance (wafer.space's Crowd Supply updates), as verified by
the #338 curation on 2026-11-16: participants were told to run the precheck
locally before submitting, described as the same check the submission
platform runs. The platform's own deployment revision is **not publicly
pinned** — treated in Caveats as unsourceable, not as a verified fact of my
own read.

**S12.** `wafer-space/gf180mcu-example-layouts` (pushed 2026-06-16): ten
files — eight `chip_top.oas` example layouts, a LICENSE and a README. No run
logs, no DRC results, no claims about passing or PCell findings. It contains
P&R/template-style chip tops; nothing in it documents an analog-PCell
precedent either way.

## Cell replay on the public shuttle deck (2026-11-25)

KLayout 0.30.12 ran the precheck's native DRC stage selection against the
individual cell layouts in design commit `55d8a6ce`. Each table row counts
items in the XML report by rule and owning cell.

| Cell | PV revision | Findings inside `nfet_10v0_asym` | Cell-top findings |
|---|---|---|---|
| Candidate 2 | public pin `a561909c` | CO.4 ×16, DF.6_MV ×2, PL.4_MV ×2, MDN.10c ×1 | DBU ×1 |
| Candidate 2, same GDS | upstream fix `6290c634` | CO.4 ×16, MDN.10c ×1 | DBU ×1 |
| Bare-capacitor fallback | public pin `a561909c` | 0 (access device omitted) | DBU ×1 |

`MDN.10c` checks POLY2 extension beyond COMP in the field. The report
locates its edge at (0.27, −1.813) to (0.27, 1.813) µm in
`nfet_10v0_asym`. The fallback still hits the database-unit rule tracked
in #448. These cell results cover one stage. Chip routing, density,
antenna, and the hosted submission service require separate evidence.

To reproduce, use a checkout of the PV revision in the table as `$pv` and
run from this design repository. Set `top` to `cell_candidate2` or
`cell_candidate2_fallback`, and `out` to an existing scratch directory.

```sh
git show "55d8a6ce:layout/$top/$top.gds" > "$out/$top.gds"
klayout -b -r "$pv/klayout/drc/gf180mcu.drc" \
  -rd input="$out/$top.gds" -rd topcell="$top" -rd report="$out/$top.lyrdb" \
  -rd variant=gf180mcuD -rd decks=all,-antenna,-density,-cup -rd workers=1
```

The Candidate 2 GDS SHA-256 is
`5cb4a64fa103f2b698aeaffedddfc28405931e6afbfec8f21cf8b90678462e7a`.
The fallback GDS SHA-256 is
`92b431518b22a3c8067b31442b2c91792df72b9358bb5362b111121a994f7a16`.

## Answers

### Does the precheck enforce CO.4, DF.6_MV, PL.4_MV? (AC2, per rule)

**Yes for all three**, by the same mechanism. The gating stage is KLayout DRC
(S2), which runs the PDK's native runset at `gf180mcuD` (S8/S7) with decks
`all,-antenna,-density,-cup` (S2/S5). `all` selects every registered deck;
all three rules are registered under decks tagged `all` and `feol` (S9:
`CO.4` in `contact`, `DF.6_MV` in `comp`, `PL.4_MV` in `poly2`), and
`antenna`/`density`/`cup` are none of these. Each rule therefore **runs and
reports**, its count lands unfiltered in `klayout__drc_error__count` (S5),
and any non-zero count fails the flow (S6). The cell replay above reproduces all 20 of the findings originally
measured at `gf180mcuA` (#338) and identifies the additional LDNMOS rule.

For magic DRC: the stage runs, but it **cannot reject** — the precheck sets
`ERROR_ON_MAGIC_DRC: False` (S2/S6). What magic's own gf180mcu rule set
would say about these three geometry conditions is **not answered by the
public material read**: magic's findings are a generic count of magic's own
rule strings (S6), and no public document read maps them to
`CO.4`/`DF.6_MV`/`PL.4_MV`. Marked unsourced; moot for the verdict, since
the stage cannot fail the submission.

### The two discrepancies (AC3)

- **PDK variant.** The precheck requires `gf180mcuD` (S2). The design's
  earlier diagnostic used `gf180mcuA`. The public-deck replay uses D and
  reports all three rules on this PCell. The comparison in #523 uses A and
  independently confirms that the upstream fix clears DF.6_MV and PL.4_MV.

- **DRC engine (magic):** magic DRC is a second engine this block has never
  run (verified 2026-11-16 by the curation: no magic DRC anywhere in the
  repo). It runs in the precheck but is non-gating (S2/S6), so its behavior
  cannot change the reject/not-reject outcome. Whether magic's deck reports
  these conditions at all remains unmeasured and is out of scope here
  (#338 Out of Scope); it is a step-2 question if the operator wants it
  answered.

### Does the precheck accept violations inside unmodified PDK PCells? (AC4)

**Not documented, and no exclusion mechanism found** in: the precheck code
(S2 — no waiver, allowlist, filter or PCell-aware logic anywhere in the
flow), the LibreLane KLayout DRC step and checker it calls (S5/S6 — count
everything, fail on anything), or the PDK config (S8 — deck selection is the
only knob, and the precheck's selection still includes these decks). The
only tolerance mechanism in the chain is `MAGIC_GDS_FLATGLOB` (S2/S6), which
is magic-only, flattens *specific foundry IO/SRAM/fill cells* to avoid false
positives, does not remove any geometry violation, and does not include
`nfet_10v0_asym`. No stated policy on the site pages read (S10); no
precedent in the example layouts (S12 — no results there at all).

### Facts surfaced by the other stages (recorded neutrally; owners exist)

- The density stage runs the PDK density deck and gates on it (S2/S6,
  `Checker.KLayoutDensity` default-on): the die-level density findings
  (`M1.4`/`M2.4`/`M3.4`/`MT30.7`) would likewise be fatal. Owner: #211.
- The zero-area-polygon check is fatal by default (S2): relevant to the DBU
  writer default question, owner `2AMLogic/klayout-tools#5721` — one line,
  no action here.
- The precheck enforces max metal layer Metal5 and slot dimensions (S1);
  no bearing on the three PCell rules; no action here.

## Re-aimed reading: the nine-bit Candidate 1 demo (2026-11-29)

Operator ruling of 2026-11-29 on #338: step 2, the conversation with
wafer.space and the PDK maintainers, is deferred past Run 3, because the
Run 3 placement target is now the minimum demo, nine Candidate 1 cells in a
three by three array, and it carries no Candidate 2 cell. Step 1 is re-aimed
at what the precheck enforces against that demo's content: the Candidate 1
cells, the digital block, the analog legs and the pads. The demo's sizing
record is PR #599, unmerged at this date; this section takes the demo's
content from it and from the committed streams it names, and changes none
of it. Step 2 remains the operator's; nothing here reads as though it
happened.

The public precheck moved twice after the revision pinned in S1 to S4, so
every pin was re-read today before anything was measured. S1 to S12 stand at
their own revisions. New sources:

**S13.** `wafer-space/gf180mcu-precheck` at
`493be696a6573dc3ff0431f2c5eca061cdbe3733` ("Update LibreLane and PDK
(#52)", 2026-11-26), the head when read **2026-11-29**: two commits after
S1's `9b4e7dab`. `precheck.py` and the README are unchanged, so S1 and S2
hold at this revision. What moved: the `Makefile`'s `PDK_COMMIT` is now
`2fdf40d5736413bb321c31418462aefc17b919b8` (S4 had `792ef670`); `flake.lock`
locks LibreLane at `525d3b4ae4c61a4eda5da53f46055296c446418d` (S3 to S7 had
`99148a9`); `scripts/klayout/check_size.py` gained two forbidden layers and
now reports every error before exiting (S15). The repository's CI ran
`make precheck` on its example layouts for all four slots at both 3v3 and
5v on this commit, and all eight jobs succeeded (check runs completed
2026-11-26, read 2026-11-29): the flow runs end to end at this revision.

**S14.** `precheck.py` and `scripts/klayout/` at `493be696`, read
2026-11-29 (same content as S2, recorded stage by stage). The flow, in
order: `KLayout.ReadLayout`, `KLayout.CheckTopLevel`, `KLayout.CheckSize`,
`KLayout.GenerateID`, `KLayout.Render`, `KLayout.Density` with
`Checker.KLayoutDensity`, `KLayout.ZeroAreaPolygons` with its checker,
`KLayout.Antenna` with `Checker.KLayoutAntenna`, `Magic.DRC` with
`Checker.MagicDRC`, `KLayout.DRC` with `Checker.KLayoutDRC`,
`KLayout.WriteLayout`. There is no LVS step. `--cob` appends
`KLayout.CheckPadMask` after `CheckSize` (LibreLane appends for a `+` id),
so both run. Defaults: `--slot 1x1` (a quarter-slot submission passes
`--slot 0p5x0p5`), `--id FFFFFFFF`, `--workers 1`. `ReadLayout` first maps
the dummy layers 30/4, 34/4, 36/4, 42/4, 46/4 and 81/4 onto 30/0, 34/0,
36/0, 42/0, 46/0 and 81/0, so dummy Poly2 and Metal1 to Metal5 are checked
as drawn layers (dummy COMP 22/4 is not mapped). `zero_area.drc` runs flat
over every layer and reports polygons of area 0.0; its checker's
`ERROR_ON_KLAYOUT_ZERO_AREA_POLYGONS` defaults true and is not deferred.
`check_mask.drc` exclusive-ORs layer 37/0 against the slot's golden mask
and accepts additional openings in the input; `mask_0p5x0p5.gds` carries 56
openings of 60 × 60 µm at 104 µm pitch along the horizontal edges and
102 µm along the vertical ones. `generate_id.py`, with `--cob`, requires
`gf180mcu_ws_ip__qrcode_id`, `gf180mcu_ws_ip__shuttle_id`,
`gf180mcu_ws_ip__project_id` and `gf180mcu_ws_ip__marker`, each instantiated
exactly once at fixed coordinates, and replaces their contents with ID
graphics on Metal1 to Metal5; `--id` must be 8 characters.

**Re-read 2026-12-06 (#781).** `git ls-remote` on the same repository and a
shallow clone put its head at `2b68a0be44a27d319cd87eb17259a815968503af`
(2026-12-04, "chore: update librelane and pdk (#53)"), one commit after S13.
That commit changes two files: the Makefile's `PDK_COMMIT` (open-pdks
`2fdf40d5` in S16 becomes `90e033ba`) and `flake.lock`. `precheck.py` and
everything under `scripts/klayout/` are byte-identical to `493be696`, so S2
and S14 stand at the head, including the stage order, the four forbidden
layers of S15 and `check_mask.drc`'s acceptance of additional pad openings.
What the new PDK pin changes in the decks of S16 was not re-read.

**S15.** `scripts/klayout/check_size.py` at `493be696`: the top cell must
start at (0, 0); its dbu must be exactly 0.001 µm; these layers must be
empty: Via5 82/0, MetalTop 53/0, ESD 24/0 and FuseWindow_D/POLYFUSE 96/0
("not part of the wafers.space process stack"; the last two added by
`a0cdaf46`); GUARD_RING_MK 167/5 must carry at least one shape
("wafers.space requires a seal ring (guard ring) around the die"); and width
and height must equal the slot size, for `0p5x0p5` (3880 + 52 − 60)/2 ×
(5070 + 52 − 60)/2 = 1936 × 2531 µm.

**S16.** open-pdks at the precheck's current pin `2fdf40d5`, read
2026-11-29: `gf180mcu/gf180mcu.json` names PV commit
`0df548b2ba5a255b6a914b107d89bd7ed1063a39` for `gf180mcu_fd_pv` (S9's
`a561909c` at the old pin), and `gf180mcu/Makefile.in` fetches the PV
repository at that value and copies `klayout/drc/*` into the installed PDK.
`gf180mcu/librelane/config.tcl` at the same pin still points
`KLAYOUT_DRC_RUNSET`, `KLAYOUT_DENSITY_RUNSET` and `KLAYOUT_ANTENNA_RUNSET`
at the installed `gf180mcu.drc`. PV `0df548b2` (merged 2026-11-17) contains
the LDNMOS change S9 names (`6290c634`); against `a561909c` it also changes
`antenna.rb` (a ratio equal to its maximum now passes), `comp.rb`,
`poly2.rb` and `via.rb`. Its `options.rb` takes the same `-rd` names as
before. Its `rule_decks/density.rb` computes every ratio over the top
cell's extent: DCF.1a (COMP gaps of 20 µm or more must carry dummy COMP),
DCF.1b and DCF.1d (COMP plus dummy COMP between 25 % and 70 %), PL.8 (Poly2
at least 14 %), M1.4 to M5.4 (each metal at least 30 %) and MT.3/MT30.7
(top metal at least 30 %).

**S17.** LibreLane at `525d3b4a`, read 2026-11-29: in
`librelane/steps/klayout.py` the gf180mcu `KLayout.DRC` still passes one
`-rd k=v` per `KLAYOUT_DRC_DEFINES` entry, `KLAYOUT_DRC_OPTIONS` remains a
deprecated name migrated onto it, and `xml_drc_report_to_json.py` sums every
category of the report; in `librelane/steps/checker.py`,
`Checker.KLayoutDRC`, `Checker.KLayoutDensity` and `Checker.KLayoutAntenna`
keep threshold 0 and `ERROR_ON_*` default true. S5 and S6 stand at this
revision.

**S18.** `wafer-space/gf180mcu-project-template` at
`01a69b1d2581e11bb1fa3cdd433ccd70d85929be` (2026-11-26, Apache-2.0), read
2026-11-29: its Makefile pins the same PDK commit `2fdf40d5`;
`librelane/slots/slot_0p5x0p5.yaml` sets `DIE_AREA [0, 0, 1936, 2531]`,
`CORE_AREA [442, 442, 1494, 2089]` and the frame's pad instances on the four
edges; `librelane/config.yaml` runs the Chip flow with a seal-ring step
inserted, `ERROR_ON_MAGIC_DRC: False` ("Passing magic DRC is not required
for the submission") and `KLAYOUT_DRC_OPTIONS` decks
`all,-antenna,-density,-cup`, and notes "Dummy metal is moved to active
metal during the precheck"; `src/chip_top.sv` instantiates `chip_core` and
the four ID cells. The seal-ring script that step runs draws GUARD_RING_MK
167/5 (this repo's pinned PDK copy,
`libs.tech/klayout/tech/pymacros/sealring_cells/draw_sealring.py`;
repo-internal read).

**S19.** wafer.space homepage, read 2026-11-29 (S10 was read 2026-11-16):
"GF180MCU Run 3" lists three countdowns, each with an "ended" message that
the page keeps hidden until its countdown reaches zero: Early Bird, 30
September 2026 (ended); **Purchase Deadline, "Final deadline to purchase a
slot", 9 December 2026 @ 11:59 PM AoE**; and Submission Deadline, "Final
deadline to submit a clean GDS", 16 December 2026 @ 11:59 PM AoE. The
technology page still reads "Sign-off: Complete DRC/LVS/ERC checks and
follow our design guidelines". Neither page states a waiver, exception or
PCell-tolerance policy.

### What the demo contains, as streams

The demo has no assembled layout. Its committed streams, measured with
KLayout 0.30.12 at design commit `1f184030` (2026-11-29):

| Stream | Role in the demo | dbu (µm) | Size (µm) | Highest layer drawn | Forbidden (S15) | Dummy (xx/4) |
|---|---|---|---|---|---|---|
| `layout/cell_candidate1/cell_candidate1.gds` | Candidate 1, `Amin`/`Gmin` | 0.0005 | 8.360 × 4.880 | Metal2 | none | none |
| `layout/cell_candidate1_Amin_G2x/cell_candidate1_Amin_G2x.gds` | Candidate 1, `Amin`/`G2x` | 0.0005 | 8.360 × 5.880 | Metal2 | none | none |
| `layout/array_addressing/ls_hv06/ls_hv06.gds` | Region I level shifter | 0.001 | 41.780 × 23.590 | Metal3 | none | none |
| `layout/array_addressing/pg_n06/pg_n06.gds` | Region I pass gate | 0.001 | 6.960 × 29.840 | Metal3 | none | none |
| `rtl/pnr/antifuse_digital_top.gds` | SPI and decoder block, N = 32 | 0.0005 | 233.095 × 233.095 | Metal5 | none | none |

The two analog legs, the program switch with its ballast and the
interlocked read leg, have no layout. The pads are the host frame's: PR
#599 proposes 18 of the frame's 56 sites, one of them a bare VPP bond site.

### Per stage: does it gate, and what would it evaluate

| Stage | Gates? | What it checks | On the demo's content |
|---|---|---|---|
| ReadLayout | no | merges the dummy Poly2 and Metal1 to Metal5 layers into the drawn layers (S14) | nothing to merge in the five streams; a demo fill drawn on 30/4 to 81/4 would be checked as drawn poly or metal |
| CheckTopLevel | yes | one top cell, named by `--top` (S1, S14) | the assembled chip top; no demo content bears on it |
| CheckSize | yes | origin, dbu 0.001, four forbidden layers, GUARD_RING_MK, exact slot size (S15) | no forbidden layer in any stream; three streams are written at 0.0005 µm, so the assembled GDS must be written at 0.001 µm; the seal ring and the outline belong to the host frame, which the public template's flow draws (S18) |
| CheckPadMask (CoB only) | yes | 37/0 openings against the slot's golden mask; extra openings accepted (S14) | the demo's pads are frame openings; the proposed bare VPP site would be an extra opening, which the script accepts |
| GenerateID | yes | with CoB, the four ID cells present once each at fixed coordinates, then replaced (S14) | host frame content; nothing of the demo |
| Density | yes | die-wide ratios and DCF.1a on the assembled top cell (S14, S16, S17) | the digital block alone reports 8 findings (COMP 11.0 %, Poly2 11.1 %, Metal1 21.4 %, Metal2 8.0 %, Metal3 5.7 %, Metal4 17.4 %, Metal5 7.1 %) because it carries no metal fill; on the die the ratio is set by the host frame, and **the public material does not say** what fill a host carries |
| Zero-area polygons | yes, immediately | every layer, area 0.0 (S14) | 0 on all five streams |
| Antenna | yes | the deck's antenna rules, net by net (S14, S17) | 0 on all five streams; **unmeasured** for the row and column lines and the supply routing of the assembled core. The hand-routed word-line trunks of the direct-pad assembly report 29 `ANT.16_ii_ANT.4` on this repo's pinned, older copy of the deck (`layout/run3_top/README.md`) |
| Magic DRC | no | counts magic's own findings; `ERROR_ON_MAGIC_DRC` false (S2, S6) | never run in this repo; cannot reject |
| KLayout DRC | yes | `all,-antenna,-density,-cup` at `gf180mcuD`, PV `0df548b2` (S14, S16, S17) | only `DBU` on the three 0.0005-µm streams; no geometry finding on any stream; **unmeasured** for the legs (no layout) and for placement, routing, fill and pad connections (no assembly) |
| LVS | not a stage | none | the precheck runs no LVS (S14); the site lists LVS sign-off as guidance (S19); **the public material does not say** that any LVS is enforced |

### Component replay on the public shuttle deck (2026-11-29)

KLayout 0.30.12 on Linux ran the precheck's stage selections against each
stream at design commit `1f184030`, from a `git archive` of PV `0df548b2`
(tree `cbd13ff7c71a0ea680354ae24dbf8689b7a9a18d`). The PDK this repo pins
(`f6eeac7d`, PV `e766ad19`) is older: its deck differs from the public one
in eight rule decks (`antenna`, `comp`, `contact`, `density`, `dummy_comp`,
`geom`, `poly2`, `via`), so the committed native reports are not this deck.
The zero-area column is the precheck's own `zero_area.drc`.

| Stream | DRC stage (`all,-antenna,-density,-cup`) | Antenna stage | Zero-area | Density stage |
|---|---|---|---|---|
| `cell_candidate1` | DBU ×1 | 0 | 0 | not run (die-wide ratio) |
| `cell_candidate1_Amin_G2x` | DBU ×1 | 0 | 0 | not run |
| `ls_hv06` | 0 | 0 | 0 | not run |
| `pg_n06` | 0 | 0 | 0 | not run |
| `antifuse_digital_top` | DBU ×1 | 0 | 0 | 8: DCF.1b, PL.8, M1.4, M2.4, M3.4, M4.4, M5.4, MT.3 |

On the digital block the DRC stage logged 732 rule executions and the
antenna stage 23. `DBU` is the deck's database-unit rule (0.0005 against its
0.001), the writer default tracked in `2AMLogic/klayout-tools#5721`; the
two streams written at 0.001 µm report none.

To reproduce, with `$pv` a checkout of PV `0df548b2` and `$out` an existing
scratch directory:

```sh
klayout -b -r "$pv/klayout/drc/gf180mcu.drc" \
  -rd input=<stream>.gds -rd topcell=<top> -rd report="$out/<name>.lyrdb" \
  -rd variant=gf180mcuD -rd decks=all,-antenna,-density,-cup -rd workers=1
```

`decks=antenna` and `decks=density` give the other two columns. Input
SHA-256: `cell_candidate1`
`fa008179952e206211354a27a73dde172686dda6dba7c055cbefc1b82ec16de4`;
`cell_candidate1_Amin_G2x`
`c291881ec1a5908a1f290a28c914d191f9230b12eb9dfdb1937e1f2cf3736dc3`;
`ls_hv06`
`ac5d09941fdfe9a94c0690ce4b66ea88c01f333b641546abacbf5add5dfd4928`;
`pg_n06`
`e9ed59604e3311cc35faa205dd93fbb483ce4c4d48d9280386c18f3844b589a4`;
`antifuse_digital_top`
`dae02f43855fda9b7c8f880fa62be529f3479af070dc34a82cbab4b140373bf5`.

### Side result: Candidate 2

Unchanged and not re-derived: Candidate 2 as drawn **would reject**
(verdict at the top of this note). Only the pin moved: S16's deck already
contains the upstream fix the #523 comparison measured, under which `CO.4`
×16 remains. The demo carries no Candidate 2 cell, so the result does not
apply to it.

### Facts surfaced while reading (recorded neutrally; owners exist)

- **Slot purchase date.** The purchase deadline for a Run 3 slot is 9
  December 2026 AoE, ahead of the GDS date (S19), and the operator's
  2026-11-17 correction on #338 records that no space is secured. Slot
  availability is the operator's (#203). Nothing was sent to anyone.
- **Writer default.** `layout/run3_top/run3_top.gds`, the retained direct-pad
  assembly, is also written at 0.0005 µm and draws no seal-ring marker; as
  committed it would fail CheckSize on both counts. It is the historical
  comparison, not the demo; owner of that layout: #211.

### Verdict for the nine-bit demo

**Inconclusive from public sources.** The public tooling at S13's revision
fixes every gating stage (table above), and each committed stream passes
the DRC, antenna and zero-area decks except for the `DBU` writer default,
which the assembled GDS clears by being written at 0.001 µm, a condition
CheckSize enforces on its own. What the sources cannot settle is the part of
the demo that is not drawn: the two legs, the core's placement and routing
(including the antenna ratio of its hand-routed gate lines), its density
fill, and the host frame's seal ring, pads and outline. The verdict can move
to "would not reject" only when an assembled demo measures clean on the
then-current precheck revision; re-read S13 before relying on any of this,
since the tool is updated between runs (L4). Per the re-scope this routes to
the operator. 2026-12-16 remains the earliest possible GDS date, not a
commitment (#203).

## Caveats

What the sources do **not** say:

- **The platform's actual deployment.** S11's "the platform runs the same
  check" is the submission platform's own Run 1 description, curated-read
  2026-11-16; the deployed precheck revision is not publicly pinned. This
  note's verdict is about the public tool; only step 2 can confirm what the
  platform will enforce in December 2026.
- **Future revisions.** The public sources identify the current deck (S4/S9).
  Recheck those pins and the S2 settings if the precheck changes before
  submission. The local cell measurements apply to the revisions above.

- **Magic's gf180mcu rule set.** Whether magic would report these three
  conditions, in its own naming, is not established by any source read
  (S6/S9 are KLayout-side). Unsourced.
- **Any acceptance path.** No public source documents a waiver, per-design
  exception, or foundry tolerance for PCell-internal findings (S1, S2, S10,
  S12). If one exists, it is not public — that is step 2's question, and
  this note must not be read as an answer to it.

For the nine-bit reading (S13 to S19), the same platform caveat stands:
the verdict is about the public tool at `493be696` on the committed streams
only. It does not cover the legs, the assembly or the frame, none of which
exists. What a shared slot's host supplies — seal ring, pads, fill and
outline — is read from the public template (S18), not from any host, and
**the public material does not say** what an actual host will provide. The
density and antenna verdicts in particular depend on that undrawn geometry.
S19's dates were read from the page source; the purchase deadline fell ten
days after the read date, and whether space remains is step 2's question,
deferred, not answered.
