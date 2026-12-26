# Decision Record: MDN.10d Exception for the Rotated Region II Access Transistors

**Status**: Ratified. Operator ruling of 2026-12-04, recorded on #754: accept
the MDN.10d markers on the rotated Region II access transistors as an artefact
of the rule deck, record the evidence, and report the deck defect upstream.
**Date**: 2026-12-04
**Updated**: 2026-12-15, with the shared-die precheck of 2026-12-09 and the
upstream outcome (#754). The ruling, the decision and its limits are
unchanged.
**Scope**: The eight native-deck MDN.10d markers on the four Region II
access-cell masters of `layout/array_32x32/array_32x32.gds`. It changes how
those markers are dispositioned. It changes no geometry, no generator, no
committed report and no rule deck, and it switches no rule off.

## Problem

The compact floorplan places the PDK's 10 V drain-extended transistor
(`nfet_10v0_asym`) at 90° in Region II. The pinned native deck then reports
MDN.10d on each of the four access-cell masters, two markers per master. Each
master is placed 88 times, so all 352 Region II access transistors carry the
finding. The archived floorplan places the same transistor at 0° and reports
none.

The [PDK PCell exception](pdk-pcell-drc-exception-decision.md) does not cover
this. The transistor geometry is the PDK's, but the rotation is this repo's
placement.

## Evidence

1. **Design rule manual.** Section 10.12.1 of the public GF180MCU manual
   states the rule relative to the device: MDN.10d, "Min/Max POLY2 on field
   space to LDNMOS drain COMP", 0.16. The neighbouring MDN.10c reads "towards
   LDNMOS drain COMP Direction". The section has no statement on absolute
   orientation, rotation or 90° placement. Section 10.12.2 (LDPMOS) has none
   either. The one orientation rule found, MP.7, applies to matched pairs.
   Read 2026-12-04 at
   <https://gf180mcu-pdk.readthedocs.io/en/latest/physical_verification/design_manual/drm_10_12_1.html>.
2. **Deck implementation.** `rule_decks/ldnmos.rb` line 240 of the pinned
   deck builds the region the check measures from with
   `ncomp.and(poly2_drawn).sized(1.um, 0).and(poly2_drawn)`. The sizing is
   along x only. `ldpmos.rb` has no equivalent x-only step, and the decks hold
   no orientation rule for this device.
3. **Isolated control.** The unmodified transistor placed at 0° and at 90°
   reports two MDN.10d markers on the rotated copy and none on the other
   (`native_drc.orientation_control` in
   `layout/array_32x32/compact/evidence.json`). A review of PR #755 swapped
   the sizing axis in a scratch copy of the deck and the markers moved to the
   0° copy.
4. **Whole-array rotation.** The committed array, instanced at 90° under a
   new top cell and run through the LDNMOS deck, reports four MDN.10d markers
   instead of eight. None is on a Region II access-cell master. All four are
   on `ldn20` and `ldn25`, two 10 V transistors that pass as committed.
   MDN.10c, MDN.17 and MDN.5c counts are unchanged
   (`native_drc.array_rotation_control`).
5. **PDK test coverage.** The deck's own `testing/unit/ldnmos.gds` contains
   no rotated device: a geometric classification put 259 of 263 gates with
   the drain along x, none along y, and left four unclassified.
6. **Ubuntu re-evaluation on the 1 nm array (2026-12-13).** Both controls
   re-ran on Ubuntu x86-64 against the regenerated 1 nm cell streams and
   compact array (`c6e832b3…`) with the reference executable (SHA-256
   `1e67b171…`) and the same deck. The isolated 1 nm transistor clears the
   prior `DBU` finding (50 markers across 771 categories vs 51/772 on the
   0.0005 µm stream) and keeps 0 MDN.10d markers at 0° and 2 at 90°. The
   array as committed keeps 2 on each of the four Region II masters and none
   on any other cell. Turned by 90°, it has none on those masters and 2 each
   on `ldn20` and `ldn25`. MDN.17 stays 3 in both orientations; Ubuntu
   reports none of the macOS-only MDN.10c and MDN.5c markers. macOS arm64
   re-capture on `c6e832b3…` is pending under #858 (the pre-migration macOS
   comparison on `9be00727…` matched every MDN.10d marker in cell and shape).
   Record: `layout/array_32x32/compact/orientation-repeats/linux-x86_64/evidence.json`.

## Decision

The eight MDN.10d markers on `cell_candidate2_acc`,
`cell_candidate2_A2x_G2x_acc`, `cell_candidate2_A2x_Gmin_acc` and
`cell_candidate2_Amin_G2x_acc` are dispositioned as a deck artefact. They stay
in every committed report and every count. Reports and READMEs name them as
excepted under this record, not as cleared.

## Limits

- Only MDN.10d, and only on those four masters at 90°.
- Only while the whole-array rotation control holds: turning the layout must
  move every MDN.10d marker off those masters. A marker that stays is a
  violation to fix.
- An MDN.10d marker on any other cell, or on these masters at 0°, is not
  covered.
- No other rule is covered. MDN.10c, MDN.5c, MDN.17 and MDP.4b keep their
  existing status.
- A change of pinned PDK revision or deck requires the controls to be re-run
  before this record is relied on.

## Shared-die precheck (2026-12-09)

A dated record of the shuttle outcome, not a change to the ruling or to the
decision and limits above.

**What ran.** wafer.space's precheck on the Run 3 Slot A Release A.4 die
(`a4-r6c-signoff`, top `chip_top`). The shared-die host at revision
`75081fb2d65b61660cf7a80f8a3ec212d41e3b16` carries the `array_32x32` macro
this repo exported in PR #866. Its
[macro provenance record](https://github.com/2AMLogic/gf180-ws-run3/blob/75081fb2d65b61660cf7a80f8a3ec212d41e3b16/ip/antifuse_macro/provenance.json)
names the export commit, `834144289910e4c15a025be5702a7879d2e37ae3`, and
gives `48d30424e1ac…` for this repo's
`layout/antifuse_macro/antifuse_macro.gds`, which matches the file at that
commit.

**The precheck input is the host build's output.** The [host build
record](https://github.com/2AMLogic/gf180-ws-run3/blob/c0bba987deebc170b634a51930f03a93d72af67b/layout/build/records/20261209-060743-75081fb-a4-r6c-signoff/build.json)
gives `chip_top.gds` as 176,755,904 bytes with SHA-256
`1561ab983c514b9caa65d13031cb937a4540d6fc0da2222d516bc80f53fc0451`. The
[precheck record](https://github.com/2AMLogic/gf180-ws-run3/blob/c0bba987deebc170b634a51930f03a93d72af67b/layout/precheck/records/20261209-060940-75081fb-a4-r6c-signoff/precheck.json)
gives its input, `a4-r6c-signoff.gds`, the same byte count and the same
SHA-256.

**Result.** Pass, exit code 0. KLayout DRC errors: 0. Magic DRC errors: 0.
The KLayout antenna, density and zero-area-polygon counts are 0 too, and the
pad-mask check passed. Pins: precheck commit
`2b68a0be44a27d319cd87eb17259a815968503af` (`wafer-space/gf180mcu-precheck`)
and `open_pdks 90e033ba34bd5ee3091c8ea0d61c04c5f038fd74`, PDK `gf180mcuD`,
with KLayout 0.30.13 and Magic 8.3.706.

KLayout ran MDN.10d and reported zero findings on this pinned host build
with its Region II access devices at 0°.
[KLayout rule log](https://github.com/2AMLogic/gf180-ws-run3/blob/c0bba987deebc170b634a51930f03a93d72af67b/layout/precheck/records/20261209-060940-75081fb-a4-r6c-signoff/flow/15-klayout-drc/klayout-drc.log#L816) ·
[KLayout per-rule report](https://github.com/2AMLogic/gf180-ws-run3/blob/c0bba987deebc170b634a51930f03a93d72af67b/layout/precheck/records/20261209-060940-75081fb-a4-r6c-signoff/flow/15-klayout-drc/reports/drc.klayout.json#L424)

**Reading.** The pass supports the 32×32 choice for this pinned host build.
It is not a disposition of the eight markers, because the submitted
geometry does not carry them. The host macro is not the compact stream named
in the Scope line. `layout/antifuse_macro/array_32x32_macro.py` builds its
Region II with every access device at 0° (`build_region_ii_r0`, at the
export commit) and documents that as taking MDN.10d from 8 to 0. A count
over the exported macro GDS with KLayout 0.30.12 agrees. The four
`cell_candidate2*` leaf cells appear 88 times each, all at 0°, with no
rotated placement and no `_acc` master. 0° is the orientation at which the
pinned deck reports no MDN.10d on the unmodified transistor (Evidence 3).
The precheck used the host's deck pin, `90e033ba…`. The compact-stream
controls used `f6eeac7…`.

**What follows.** The eight markers and the limits above still apply to
this record's own stream and deck: the compact array with its Region II
access devices at 90°, on the pinned deck. That stream has not been
prechecked. A submission that keeps those devices at 90° needs a precheck
run of its own or a written disposition from the shuttle platform covering
the eight markers; the whole-die pass is neither. The result holds for the
host revision, the GDS SHA-256, the precheck commit and the `open_pdks`
revision named here. A change to any of them needs a new run before it is
relied on.

## What this record does not establish

- That the foundry characterised this transistor at 90°. The manual is silent
  and the PDK ships no rotated test structure. Device behaviour at 90° is not
  measured here.
- That the shuttle platform accepts the markers. The 2026-12-09 precheck
  passed on a die whose Region II access devices are at 0°, so it did not
  test them, and no written disposition from the platform covers them (see
  "Shared-die precheck").
- Anything from the parts of the manual not read: the medium-voltage rules of
  section 7.0 that MDN.16 defers to, the "Rules not coded" appendix, and the
  uncaptioned figures of section 10.12.1.

## Open items

- Upstream fix. Reported on 2026-12-04 with a proposed fix:
  `fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv`
  [issue #58](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/issues/58)
  and [PR #59](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/59).
  As of 2026-12-15 the issue is closed and PR #59 was closed in favour of
  [PR #65](https://github.com/fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv/pull/65)
  (both as recorded on #754 that day). PR #65 is merged as
  `f36c7890d9f3b512a6743ed4740edcd5e533196f`, the tip of the upstream `main`
  read on 2026-12-15. The merged change replaces the x-only sizing of
  Evidence 2 with `ncomp.sized(1.um).sized(-1.um).and(poly2_drawn)`. The
  pinned PDK here does not include that change, so the exception is still
  needed. When the pin moves to a revision that does, re-run the controls
  before this record is relied on. With the proposed fix the array reported
  no MDN.10d marker in either orientation; the controls have not been run on
  the merged change.
- Shuttle precheck. Settled for the pinned host build by the 2026-12-09
  pass, whose Region II access devices are at 0° ("Shared-die precheck").
  Still open for any submission that keeps them at 90°: no precheck has run
  on such a layout, and no written platform disposition covers the eight
  markers.

## Provenance

PDK `open_pdks f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, variant D, KLayout
0.30.12. Array stream SHA-256
`c6e832b3ca0b3476dcd2c379971d7e07624cc9fcbbc8be4b8ff75f07c4f14c67` (superseding
the pre-migration frozen stream
`9be0072772b335099a2d601b5a0990b54b1d55433445fb36e58b3afc2cb66236`). Control
script: `layout/array_32x32/compact/orientation_control.py`. Active Ubuntu
x86-64 marker databases (`orientation-control.lyrdb.gz`,
`rotation-control-r0.lyrdb.gz` and `rotation-control-r90.lyrdb.gz`), run by
`orientation_repeat.py`, live under
`layout/array_32x32/compact/orientation-repeats/linux-x86_64/`. Archived
pre-migration macOS arm64 databases remain in `layout/array_32x32/compact/`
pending macOS arm64 re-capture on `c6e832b3…` (#858).

Shared-die precheck: the host build and precheck records linked under
"Shared-die precheck", read 2026-12-15, and this repo's macro GDS at
`834144289910…` (SHA-256 `48d30424e1ac…`), counted with KLayout 0.30.12.
The upstream merge commit and its change to `ldnmos.rb` were read from the
upstream repository's `main` on 2026-12-15; the closed states of the
upstream issue and PR are as recorded on #754.
