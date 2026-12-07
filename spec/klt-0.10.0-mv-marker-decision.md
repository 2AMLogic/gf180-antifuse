# Decision Record (PROPOSED): Accepting the klayout-tools 0.10.0 `mos_array` Dualgate / N-well Marker Growth on the dbu 0.001 Regeneration

**Status**: PROPOSED for operator ratification (issue #448). Relaxes and amends
nothing in `spec/capacitor-geometry-decision.md`, `spec/cell-candidates.md`,
`spec/split-axis-plan.md`, `spec/pdk-pcell-drc-exception-decision.md` or any
other ratified record: no device width, length, flavor or spacing level moves,
and no DRC finding is waived. It records one fact and asks one question: the
streams #448 regenerates at dbu 0.001 also carry a larger `Dualgate` marker
(and, on Candidate 3, a ring N-well 0.01 um larger per side) that the pinned
release's generator draws by design, and no generator argument restores the
committed marker. May that marker geometry be committed?
**Date**: 2026-12-07
**Scope**: Issue #448 ("regenerate the generated GDS at dbu 0.001 and re-run
the native DRC reports"), the 13 `layout/cell_candidate*/` streams and
`layout/run3_top/run3_top.gds`. Downstream: #725 waits on #448. Not in scope:
the die-level density findings (#211), the PCell-internal
`CO.4` / `DF.6_MV` / `PL.4_MV` / `MDN.10c` class (#338), any submission
decision (#203), and any re-derivation of the Candidate 3 access-ring padding
(noted below as a follow-up, not decided here).

## Question

#448's Curator criterion (2026-12-07) is that every regenerated stream's
per-layer XOR against the committed stream is either **eliminated** (a
generator argument that restores the old output) or **explained with its
cause**, and that a mask change which cannot be eliminated is not committed by
the issue but routed here. Measured on the released `klayout-tools==0.10.0`
(2026-12-07, PDK open_pdks `f6eeac7d`, KLayout Python 0.30.14): the dbu fix
works (`DBU` is gone from every native envelope), but the regeneration is
**not** a stream-only upgrade. Every one of the 14 streams differs from its
committed counterpart on `Dualgate` (55/0); the four Candidate 3 streams and
the top also differ on `Nwell` (21/0). The cause is a deliberate upstream
generator fix, and it cannot be eliminated.

## Answer (proposed)

**Accept the `Dualgate` / `Nwell` marker geometry that `klt gen mos_array`
draws in 0.10.0, and let #448 commit the regenerated streams as the new
baseline.** The evidence below shows the change is confined to one marker
layer everywhere plus 0.01 um per side of one ring N-well on Candidate 3, is
purely additive, leaves `COMP` (31/0) and every other layer byte-identical in
micrometres, introduces no native DRC finding, leaves LVS matching, and is
what the pinned generator now draws to meet the deck's own
`DF.4d_MV` / `DV.6` / `DV.3` / `DV.7` rules.

## What changed, and why

`klt gen mos_array`'s auto tap ring was changed by 2AMLogic/klayout-tools#6503
(released in 0.10.0; release note "`klt gen mos_array`'s auto tap ring now
meets gf180mcu's native medium-voltage well/Dualgate rules", 2026-11-18) so
that a `medium_voltage` array's ring well is grown from the ring's final
grid-snapped edge by a 0.16 um margin (was 0.15 um, "10nm short of the
`gf180mcu.drc` runset's `DF.4d_MV`") and the `Dualgate` marker "grows to
enclose that same edge by `DV.6`'s 0.24um". The note states the scope exactly
as measured here: non-medium-voltage arrays are unchanged, "An nfet MV ring
gets the marker growth too, and still draws no Nwell."

On this repo's streams that is:

| Block | Device | Committed (0.9.2) | Regenerated (0.10.0) |
|---|---|---|---|
| Candidate 1 and 2 access blocks, Candidate 2 capacitor, `cell_candidate2_fallback` capacitors | `nfet`/`nfet_10v0_asym` + `medium_voltage` (no N-well drawn) | `Dualgate` = ring-Nwell bounding box inset 0.03 um | `Dualgate` = the same box outset 0.08 um (+0.11 um per side) |
| Candidate 3 access block | `pfet` + `medium_voltage` | `Dualgate` anchored on the core: `(-1.20, -1.20; 2.75, 3.04)` um, 16.748 um² | `Dualgate` anchored on the ring's outer edge: `(-2.10, -2.10; 3.65, 3.94)` um, 34.73 um²; ring `Nwell` `(-2.01, -2.01; 3.56, 3.85)` to `(-2.02, -2.02; 3.57, 3.86)` um |

Every Candidate 1 / 2 capacitor block (thin oxide, no `voltage_flavor`) and
every thin-oxide or 3.3 V-only block is unchanged, as the release note
promises. `COMP` (31/0) is identical on every block.

**Why it cannot be eliminated.** `klt gen mos_array --list` at 0.10.0 exposes
no parameter for the marker's or the ring well's size: `voltage_flavor`
only selects the marker, `flavor` only `nfet`/`pfet`. The only "argument"
that restores the committed marker is the 0.9.2 release itself, which writes
dbu 0.0005 and is the `DBU` finding #448 exists to remove. Hand-editing the
marker back into the regenerated streams would defeat every generator's
`--check` byte-compare and re-draw a marker the pinned generator regards as
its own `DV.6` failure mode.

## Evidence (2026-12-07, `origin/main` @ `d65515c6`)

Toolchain: `uvx --from klayout-tools==0.10.0` (`klt 0.10.0`, KLayout Python
0.30.14), host KLayout application 0.30.12, PDK `~/.ciel/gf180mcuA` / `D`,
open_pdks `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7` (the committed envelopes'
PDK). Regeneration: each `layout/cell_candidate*/generate.py`, then
`layout/run3_top/assemble_run3_top.py`, run from a copy of the tree; every
run wrote dbu 0.001. Nothing in the repository was replaced by these runs;
the regenerated streams are not committed by the PR that carries this record.

### Per-layer XOR, every regenerated stream

Recursive, per layer/datatype, both streams scaled to the finer dbu (0.0005)
so every coordinate is exactly representable, then XOR'd
(`scripts/xor_layout_streams.py`; raw record with per-layer areas in
[`klt-0.10.0-mv-marker-xor.json`](klt-0.10.0-mv-marker-xor.json)). "Layers"
counts every layer/datatype present in either stream; only the listed ones
differ. `only-in-orig` is 0.0000 on every row: the change is purely additive.

| Stream | dbu | Layers | XOR total (um²) | Differing layer(s), um² added |
|---|---|---|---|---|
| `cell_candidate1` | 0.0005 to 0.001 | 11 | 1.8832 | `Dualgate` 55/0 +1.8832 |
| `cell_candidate1_A2x_G2x` | 0.0005 to 0.001 | 11 | 1.9756 | `Dualgate` 55/0 +1.9756 |
| `cell_candidate1_A2x_Gmin` | 0.0005 to 0.001 | 11 | 1.9756 | `Dualgate` 55/0 +1.9756 |
| `cell_candidate1_Amin_G2x` | 0.0005 to 0.001 | 11 | 1.8832 | `Dualgate` 55/0 +1.8832 |
| `cell_candidate2` | 0.0005 to 0.001 | 13 | 2.0108 | `Dualgate` 55/0 +2.0108 |
| `cell_candidate2_A2x_G2x` | 0.0005 to 0.001 | 13 | 2.2308 | `Dualgate` 55/0 +2.2308 |
| `cell_candidate2_A2x_Gmin` | 0.0005 to 0.001 | 13 | 2.0108 | `Dualgate` 55/0 +2.0108 |
| `cell_candidate2_Amin_G2x` | 0.0005 to 0.001 | 13 | 2.2308 | `Dualgate` 55/0 +2.2308 |
| `cell_candidate2_fallback` | 0.0005 to 0.001 | 9 | 4.2416 | `Dualgate` 55/0 +4.2416 (2 polygons) |
| `cell_candidate3` | 0.0005 to 0.001 | 12 | 18.2110 | `Nwell` 21/0 +0.2290; `Dualgate` 55/0 +17.9820 |
| `cell_candidate3_A2x_G2x` | 0.0005 to 0.001 | 12 | 18.9754 | `Nwell` 21/0 +0.2374; `Dualgate` 55/0 +18.7380 |
| `cell_candidate3_A2x_Gmin` | 0.0005 to 0.001 | 12 | 18.9754 | `Nwell` 21/0 +0.2374; `Dualgate` 55/0 +18.7380 |
| `cell_candidate3_Amin_G2x` | 0.0005 to 0.001 | 12 | 18.2110 | `Nwell` 21/0 +0.2290; `Dualgate` 55/0 +17.9820 |
| `run3_top` (31 placed instances) | 0.0005 to 0.001 | 32 | 223.0344 | `Nwell` 21/0 +2.2900 (10 polygons); `Dualgate` 55/0 +220.7444 (31 polygons) |

The top's figures are the sum of its instances' cell-level growth (31
`Dualgate` polygons, one per placed instance; 10 `Nwell` polygons, the
Candidate 3 instances), which confirms the assembly introduces no change of
its own: the pad ring, routes, fill and outline are identical. The owner's
2026-11-26 pre-release measurement (`0.10.0.dev1`) reported the same top
figures (220.7444 and 2.29 um²), so #6503's behaviour is the same in the
release as in the pre-release build.

Subcell names also change (`mos_array` to `cap__core`, `mos_array$1` to
`acc__core`); this is a naming change in the composed stream, not geometry,
and is handled under "Geometry claims" below.

### Native DRC: the like-for-like delta is exactly `DBU` removed

Pinned recipes (`--engine klayout`, `--pdk gf180mcuA --deck-var
decks=all,-mslot` per cell; the top's gating stage `--pdk gf180mcuD --deck-var
decks=all,-antenna,-density,-cup`). Deck content hash
`sha256:e7c7d2597890cfcb...` on every run, committed and regenerated alike.
Because the host KLayout application is 0.30.12 and the committed envelopes
were produced with 0.30.13, the **committed** streams were re-run on this
host as a control, so each row below isolates the geometry effect from the
binary effect.

| Stream (recipe) | Committed stream, this host | Regenerated stream, this host | Delta |
|---|---|---|---|
| `cell_candidate1` (native, A) | 5: `DBU`, `M2.4`, `M3.4`, `MT30.7`, `PL.8` | 4: `M2.4`, `M3.4`, `MT30.7`, `PL.8` | `DBU` removed |
| `cell_candidate2` (native, A) | 25: `CO.4` x16, `DBU`, `DF.6_MV` x2, `PL.4_MV` x2, `M1.4`, `M2.4`, `M3.4`, `MT30.7` | 24: the same without `DBU` | `DBU` removed |
| `run3_top` (gating stage, D) | 101: `CO.4` x80, `DBU`, `DF.6_MV` x10, `PL.4_MV` x10 | 100: `CO.4` x80, `DF.6_MV` x10, `PL.4_MV` x10 | `DBU` removed |

All 13 regenerated cells, dbu 0.001, `DBU` absent, by remaining finding:

| Cells | Findings on the regenerated stream |
|---|---|
| the four Candidate 1 cells, `cell_candidate2_fallback`, the three suffixed Candidate 3 cells | 4: `M2.4`, `M3.4`, `MT30.7`, `PL.8` (die-level density) |
| `cell_candidate3` | 5: `M1.4`, `M2.4`, `M3.4`, `MT30.7`, `PL.8` (die-level density) |
| `cell_candidate2`, `cell_candidate2_Amin_G2x` | 24 / 25: `CO.4` x16, `DF.6_MV` x2, `PL.4_MV` x2, `M1.4`, `M2.4`, `M3.4`, `MT30.7` (+ `PL.8` on `Amin_G2x`) |
| `cell_candidate2_A2x_G2x`, `cell_candidate2_A2x_Gmin` | 42: `CO.4` x34, `DF.6_MV` x2, `PL.4_MV` x2, `M1.4`, `M2.4`, `M3.4`, `MT30.7` |

No `DV.*` (Dualgate) rule fires on any regenerated stream, so the larger
marker introduces no finding; the remaining findings are the same two
out-of-scope classes as on `main` (density, #211; PCell-internal, #338). The
`MDN.10c` x5 the committed top report carries does not appear in **either**
the committed or the regenerated stream on this host's 0.30.12 binary, so it
is a 0.30.13-versus-0.30.12 binary effect, not a geometry one; the committed
envelopes after ratification must still be produced on 0.30.13 as before.

### LVS and geometry claims

- `klt lvs layout/cell_candidate1/lvs_request.json` on the regenerated
  `cell_candidate1` (the `4.analog` cited cell): `status: match`, input
  `sha256:a706d8278b69c690ac9df4bbde2ceab3227fc3f83b994e330bf4d5d915497eeb`.
- `scripts/check_layout_geometry_claims.py --root <regenerated tree>`: 9
  checked, 3 failed, each with "subcell 'mos_array' not found"
  (`cand1-amin-g2x-cap-gate-pad`, `cand1-a2x-g2x-cap-gate-pad`,
  `cand3-amin-g2x-cap-gate-pad`). With only those three claims' `subcell`
  changed to `cap__core` (no `bbox_um`, no `readme_quote`): 9 checked, 0
  failed. This is the identification change #448's criterion permits.

## Options (ranked, best first)

1. **Accept the 0.10.0 marker geometry** (recommended). The regeneration
   proceeds as #448 specifies: the 14 streams at dbu 0.001 with the #6503
   marker, the three gate-pad claims re-identified on `cap__core`, every
   report re-run and re-pinned on 0.30.13, `DBU` gone from every envelope.
   Wins: `3.analog` reflects only the two out-of-scope classes, and #725's
   dependency is met. Gives up: the committed `Dualgate` feature on every
   MV block is 0.11 um larger per side, and on Candidate 3 covers the whole
   access ring instead of its core.
2. **Accept, and re-derive the Candidate 3 access-ring padding first.** The
   1.29 um `ring_padding_acc_um` was bisected on the 0.9.2 generator to clear
   `DF.4d_MV` / `DV.6` (`layout/README.md`); #6503 clears those at every
   padding from 0.5 to 2.0 um, so the padding may now be reducible and the
   Candidate 3 cell smaller. Wins: a possibly smaller Candidate 3 access
   block. Gives up versus option 1: it is a new geometry decision (every
   Candidate 3 layer would move, not two markers), it re-opens a measured
   padding, and it keeps `DBU` in every envelope until that work is done.
3. **Hand-restore the committed marker in the regenerated streams.** Wins:
   the `Dualgate` / `Nwell` polygons stay exactly as committed. Worst: it
   breaks every generator's `--check` byte-compare (the committed GDS would
   no longer be what the pinned generator emits), it re-draws a marker the
   pinned generator treats as its `DV.6` failure mode, and it is a hand edit
   of generated output shaped like a waiver.

## What ratification does not change

- `3.analog` stays `unmet` / `check_failed`: its cited envelope,
  `layout/cell_candidate1/drc_native_report.json`, still reads
  `status: violations` (the four die-level density rules), so per #448's
  fourth criterion the README lists exactly what remains rather than
  grading it `met`.
- `4.analog` and `11.analog` stay `met` (LVS `match` above).
- No waiver, no change of cited deck selection, no PCell-exception scope
  change (`spec/pdk-pcell-drc-exception-decision.md` is untouched).

## Reproduction

From a copy of `layout/` at `<REGEN>` (nothing is written into the
repository):

```sh
for c in cell_candidate*/; do uvx --from klayout-tools==0.10.0 python3 "$c/generate.py"; done
uvx --from klayout-tools==0.10.0 python -I run3_top/assemble_run3_top.py
# from the repository root:
uv run --no-project --script scripts/xor_layout_streams.py --new-root <REGEN> \
  cell_candidate1/cell_candidate1.gds ... run3_top/run3_top.gds
```

The XOR tool exits 1 while any stream differs (the expected state before
ratification) and 0 when the committed streams are the regenerated ones.
