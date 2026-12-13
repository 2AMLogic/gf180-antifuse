# Decision Record: MDN.10d Exception for the Rotated Region II Access Transistors

**Status**: Ratified. Operator ruling of 2026-12-04, recorded on #754: accept
the MDN.10d markers on the rotated Region II access transistors as an artefact
of the rule deck, record the evidence, and report the deck defect upstream.
**Date**: 2026-12-04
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

## What this record does not establish

- That the foundry characterised this transistor at 90°. The manual is silent
  and the PDK ships no rotated test structure. Device behaviour at 90° is not
  measured here.
- That a shuttle precheck will accept the markers. If the precheck runs this
  deck, the eight markers appear there and need the platform's agreement.
- Anything from the parts of the manual not read: the medium-voltage rules of
  section 7.0 that MDN.16 defers to, the "Rules not coded" appendix, and the
  uncaptioned figures of section 10.12.1.

## Open items

- Reported upstream on 2026-12-04 with a proposed fix:
  `fossi-foundation/globalfoundries-pdk-libs-gf180mcu_fd_pv` issue #58 and
  PR #59. With that fix the array reports no MDN.10d marker in either
  orientation. If it is merged and the pinned PDK moves to include it, this
  exception is no longer needed.
- Confirm how the shuttle precheck treats these markers.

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
