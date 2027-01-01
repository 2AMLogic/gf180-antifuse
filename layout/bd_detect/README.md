# bd_detect/ — the breakdown-detect front end

The front end of [`spec/breakdown-detect-decision.md`](../../spec/breakdown-detect-decision.md)
drawn as one block (issue #817, part 5 of #783).
[`generate.py`](generate.py) draws the committed schematic netlist,
[`design/netlists/bd_detect.spice`](../../design/netlists/bd_detect.spice), and
composes nothing else. It is not placed beside the program leg or in any top
level (part 6), and nothing is extracted or simulated from it (part 7).

## Footprint

**201.77 x 73.50 um = 14,830 um²**, the bounding box of the stream (also drawn
as a PR-boundary rectangle on 0/0 in the cell `bd_detect_outline`, from
x = -9.49 um).

| Die (decision record section 8) | Front end | Budget | This block |
|---|---|---|---|
| Compact nine-bit demo | absent | none | not placed; the capture input stays tied low |
| Standalone frame, the three variants of `layout/run3_standalone/` | present | at most 15,000 um² | 14,830 um², 170 um² (1.1 %) under; the `BD_DET` pad is not part of it |
| Shared Run 3 die | decided in its own repository | at most 15,000 um² | the same 14,830 um² |

The record's estimate was about 12,300 um². The margin left is small: routing
added around this block in part 6 does not fit inside the 170 um².

## What is drawn

54 netlist cards: 9 poly resistors, 4 `nfet_10v0_asym`, 2 MIM capacitors, one
`nfet_06v0` and 38 3.3 V transistors. Every value is the committed default.
Bottom to top: the two resistor serpentines with the 10 V devices and the
capacitors beside them, then one row of the other transistors. The router is
[the compact-macro periphery's](../compact_macro_periphery/README.md) (Metal2
risers, one Metal3 track per net and row, Metal4 trunks west of the rows; 0.3 um
wires).

Three things are drawn differently from one card. `reference.spice` states each.
No shape inside a PCell instance is edited: `check.py` compares both PCell cells
of the stream, layer by layer, with a fresh draw of the pinned PDK's PCell.

| Card | As drawn |
|---|---|
| the nine `ppolyf_u_2k_6p0` | 1 um bodies in series segments of equal length: 8 in each of `RTP1`, `RTP2`, `RTN1`, `RTN2`; 6 in `RHL`; 4 in the others. P+ on every head, per the high-sheet poly rules; one substrate tap column per serpentine |
| `XMXSWP`, `XMXSWN` (W = 20 um) | the stock PDK PCell, two 10 um fingers |
| `XMINP`, `XMINN` (W = 4 um) | one finger of the stock PCell at w = 4 um. The PCell always draws two fingers of at least 4 um each, so the other (western) finger is an off dummy: gate to the tap ring (`VSS`), source strapped to the shared drain (`s1`, `s2`). `reference.spice` lists it as `XMINP_dum`, `XMINN_dum` |

### The dummy fingers

Choice (a) of the decision recorded on PR #1004 (auto-selected, not an operator
ruling). Each dummy adds an off drain-extended device's capacitance to `s1` or
`s2`. **Its effect on timing has not been measured.**
[`sim/breakdown-detect/dummy_ab.py`](../../sim/breakdown-detect/dummy_ab.py)
compares the timing deck with and without the dummies at schematic level; no
result of it is recorded yet, so the #815 and #816 records do not cover them.
The western finger is the dummy because KLT 0.9.2 leaves one terminal of an
eastern finger unconnected when its source and drain are one net.

The hand-drawn transistors have one finger, their own body tap and, for a
`pfet`, their own n-well. The `nfet_06v0` has its own Dualgate.

### What the segmentation changes

Each series segment is one more resistor end. From the pinned ngspice model
(tt, 25 C; a hand calculation, not a simulation): about 460 ohm per added
segment, which raises each chain's total by 0.34 to 0.35 %, lowers each tap
fraction by 0.04 to 0.05 %, and moves the ratio of the two fractions, which sets
the trip point, by **-0.009 %** against the 0.3 % mismatch the decision record
allows. Segment capacitance and matching are part 7's to extract.

### A netlist item to change (not changed here)

The netlist names the MIM model `cap_mim_2f0_m2m3_noshield`. GF180MCU-D has its
MIM between Metal4 and Metal5 only, so both capacitors are drawn there, at the
netlist's plate sizes; the model is `cap_mim_2f0_m4m5_noshield`. The same
rename was made for the compact-macro timer capacitor, whose record notes that
the two model cards differ only in name
([sense record](../../spec/compact-macro-sense-decision.md)). Changing the
schematic is outside this issue and is reported on #817.

## DRC

**Neither deck is clean.** No waiver is added or applied. Every geometry marker
lies inside the two unmodified `nfet_10v0_asym` PCell cells; none is on geometry
this repository draws.

| Deck | Rule | Markers | Where |
|---|---|---:|---|
| Curated (`drc_report.json`) | `comp.enclosing.contact.1` | 116 | PCell |
| Curated | `comp.width.mv.1` | 4 | PCell |
| Native variant D, all decks (`drc_native_report.json`) | `CO.4` | 58 | PCell (42 at w = 10 um, 16 at w = 4 um) |
| Native | `DF.6_MV` | 4 | PCell |
| Native | `PL.4_MV` | 4 | PCell |
| Native | `DCF.1b`, `M1.4`, `M2.4`, `M3.4`, `M4.4`, `M5.4`, `MT.3` | 1 each | die-level density; top-level fill answers them |

The same PCell rules are recorded on the other blocks that use this PCell.

## LVS

| Check | Result |
|---|---|
| KLT 0.9.2 LVS (`lvs_report.json`) | `match`, 0 errors: 103/103 devices (series segments, fingers and dummies counted), 78/78 nets, 6/6 pins, each paired with its own name |
| Native GF180D LVS (`native_lvs.py`, `native_results.json`) | strict match: 54 devices after series combination (`nfet_03v3` 19, `pfet_03v3` 19, `nfet_10v0_asym` 6, `nfet_06v0` 1, `ppolyf_u_2k_6p0` 7, `cap_mim_2f0fF` 2), 31 nets, 6 pins |
| Physical probe (`check.py`) | 31 nets with a terminal or pin each on one island, no two shared, 6 pins each on their net |
| 10 V terminals (`check.py`) | 4 placements: MVSD-side drain, outer sources, gates and body ring each on the netlist's net |
| Control: D and S of `XMXSWP` / `XMXSWN` exchanged (scratch stream) | the terminal trace rejects it; KLT LVS still reads `match` |
| Control: the `cmp` riser removed | probe fails on exactly `cmp`; KLT and native LVS reject it |
| Control: the `RB_TOP` and `VSS` pin stubs bridged | probe fails on exactly those two; KLT LVS rejects it |
| Control: `PROG_EN` / `BD_DET` pin texts exchanged, native deck | the circuit still reads `Match` and the same-name pin check rejects it |

Limits of the two comparisons:

- **Neither deck tells the drain of the asymmetric 10 V device from its
  source.** The committed native database marks `MINP` as `Match` with layout
  D/G/S/B `TAIL SDP S1 VSS` against schematic `S1 SDP TAIL VSS`, and `MINN`
  the same way, although in the stream the drains reach `s1` and `s2`. Do not
  take 10 V source/drain order from that database (or an extraction built on
  it); take it from the drawn geometry, where the drain is under the MVSD
  marker (210/0). `check.py` traces that for all four placements, dummy straps
  included.

- KLT's deck does not tell the 10 V device from another `nfet`, and compares no
  resistor length or capacitor value from a `subckt-call` reference. The native
  deck does both.
- The native reference names the capacitors `cap_mim_2f0fF`, the deck's name for
  the Metal4/Metal5 MIM.

## Pins and what part 6 needs to know

The six pins (`outline.json`, `pins`) are Metal2 stubs on 36/10 at the top left:
`PROG_EN`, `RB_TOP`, `BL`, `VDD`, `VSS`, `BD_DET`.

- `VDD` and `VSS` are 0.3 um signal wires, with no IR-drop or electromigration
  sizing.
- No guard ring beyond each device's own tap; latch-up is not checked.
- `RB_TOP` carries the pad voltage (up to 9.85 V) on 0.3 um wires about 0.4 um
  from 3.3 V wires. The PDK's metal rules give no voltage-dependent spacing.

## Files

- `bd_detect.gds` — top cell `bd_detect`, 1 nm grid.
- `reference.spice` — the LVS reference: one flat subcircuit, segments listed.
- `outline.json` — size, pins, a probe point on every net, input digests.
- `lvs_request.json`, `lvs_report.json`, `drc_report.json`,
  `drc_native_report.json`, `native_results.json`, `native/`.

## Reproduction

Set `PDK_ROOT` to the pinned open_pdks
`f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`. Each script's tools come from its
`# /// script` header. KLayout CLI 0.30.12 runs the native decks.
CI runs the first two commands, so a stream that no longer matches its
generator (including the router and the single-finger MOS body imported from
`compact_macro_periphery`) fails.

```sh
uv run --no-project --script layout/bd_detect/generate.py --check
uv run --no-project --script layout/bd_detect/check.py
cd layout/bd_detect
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt lvs lvs_request.json --format json > lvs_report.json
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc bd_detect.gds --deck gf180mcu --top bd_detect --format json > drc_report.json
KLAYOUT_BIN=$(command -v klayout)
uvx --from klayout-tools==0.9.2 --with klayout==0.30.13 klt drc bd_detect.gds --engine klayout --pdk gf180mcuD \
  --top bd_detect --klayout-binary "$KLAYOUT_BIN" --deck-var variant=D --deck-var decks=all --deck-var threads=1 --format json > drc_native_report.json
cd ../.. && for f in lvs_report drc_report drc_native_report; do python3 -I rtl/scrub_report_paths.py layout/bd_detect/$f.json; done
KLAYOUT_BINARY="$KLAYOUT_BIN" uv run --no-project --script layout/bd_detect/native_lvs.py --output "$(mktemp -d)"
```

The `drc` and `lvs` commands exit non-zero when they report markers.
