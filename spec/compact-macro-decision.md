# Decision Record (PROPOSED): Compact Antifuse Macro Organization, Port List and Control Protocol

**Status**: PROPOSED, for operator ratification. Design-stage decision record,
part 1 of #922 (issue #923). It chooses how the 11,264 Candidate 1 cells are
laid out and addressed, and fixes the port list, the control protocol and its
timing, the `VPP` input, and the outline and pin sides the layout should aim
for. Parts 3 and 5 to 9 of #922 (#925, #927 to #931) build against it and
#932 verifies the control against it. Nothing is drawn or simulated here and
no figure below is a result. It relaxes, amends and reinterprets no ratified
line of `spec/cell-candidates.md`, `spec/architecture.md` or any other
record. It chooses no lead candidate and ratifies nothing; #922 puts both out
of scope.
**Date**: 2026-12-24
**Scope**: Array organization, interface and control content only. Not
decided here: the bias scheme, device flavors and limiter (#925), sensing
(#928), the cell pitch (#924: recorded, and it may move), yield (#926), the
disturb result (#927) and layout (#929, #930).

**Basis.** Statements about this tree were read at `ae2fbd3f` on
2026-12-24; re-verify before relying on one. The `VPP` figures are quoted
from #922 and were not re-checked against the pump repository. The outline
and pin sides are quoted from the floorplan note of 2026-12-24 on #922.

**Kinds of figure in this record.** A **quoted** value is #922's. A
**derived** value is arithmetic on quoted values or on counts. A **target**
is a bound a later part is measured against; it is not a result. A
**provisional** target is one #932 replaces with a measured value. The
protocol does not depend on the size of a provisional value.

## 1. Answer

| Item | Decision | Section |
|---|---|---|
| Organization | 64 rows × 176 columns = 11,264 cells: eight words to a row, each word on its own word line and plate line of 22 cells; 176 bit lines of 64 cells; placed as two blocks of 88 columns | 2 |
| Requirement 3's 64 × 128 array | A simulation case only. The macro contains no such block | 2.4 |
| Bit select | `A[8:0]` is the word, `B[4:0]` the bit. `B` = 22 to 31 selects no bit | 2.6, 4.2 |
| Pulse timing | The pulse is the time `PROG` is held high: 1 µs to 100 s, set by the controller. No clock port and no reset port | 3, 4.2 |
| Handshake | `BUSY`, active high. A request is accepted only at the rising edge of its strobe, with `BUSY` low and the other strobe low; every other rising edge is ignored | 4.1 |
| Read timing | 19.5 µs a word: at most 15 µs for the macro's read, 4.5 µs for the controller | 4.3, 4.4 |
| `VPP` off | 0 V and floating both. Reads work, and no read path depends on `VPP`. `VDD` on first, `VPP` off first | 5 |
| `VPP` range | 8.09 to 8.75 V at 250 µA (quoted). The macro's `VPP` current is a reported figure | 3, 5 |
| Outline and pin sides | Within 1042.6 × 1306.4 µm; `VPP` at one end of one edge, the logic pins on another | 6 |

## 2. Organization

### 2.1 Terms

The cell is Candidate 1 (`spec/cell-candidates.md`): `cap_nmos_03v3` in
series with `nfet_06v0`, with the four terminals of `design/README.md` "Cell
interface": `BL` (bit line, the access device's drain), `WL` (word line, the
access device's gate), `PL` (plate line, the capacitor's body plate) and
`VB` (bulk tie). `CN`, the capacitor's gate plate, is internal to the cell.

- **Word.** 22 cells, one per bit, read together.
- **Word line**, **plate line.** The `WL` and the `PL` of one word. Each runs
  over the word's 22 cells and no others. There are 512 of each.
- **Bit line.** The `BL` of one column: 64 cells, one per row. There are 176.
- **Row.** 176 cells: eight words side by side. There are 64.
- **Column group.** The 22 columns of one word.
- **Block.** 88 columns, four column groups: 64 × 88 = 5,632 cells, 256
  words. Two blocks.

`VB` is a tie, not an addressed line. This record counts no disturb through
it; where #925's scheme holds it is that record's decision.

### 2.2 The choice and its arithmetic

- 512 words × 22 bits = **11,264** cells.
- 64 rows × 176 columns = **11,264**.
- 64 rows × 8 column groups × 22 columns = **11,264**.
- 512 word lines × 22 cells = **11,264**.
- 2 blocks × (64 rows × 88 columns) = **11,264**.

A word is read as a whole, so its 22 cells must be selected together: they
lie on one word line and touch 22 bit lines, one per bit position. That
fixes 22 columns to a column group. The rows × columns choice is then how
many words sit side by side: rows = 512 ÷ words to a row.

### 2.3 What the choice was made against

Every organization below holds 11,264 cells with 22 columns to a word, and
every one cuts the word line and the plate line per word.

| Rows × columns | Words to a row | Cells on a bit line | Neighbours on shared lines: bit line + word line | Column selectors | Bit lines a sense path chooses among | Cells' footprint at the #924 pitch |
|---|---:|---:|---:|---:|---:|---|
| 512 × 22 | 1 | 512 | 511 + 21 = 532 | 22 | 1 | 161 × 1,999 µm |
| 256 × 44 | 2 | 256 | 255 + 21 = 276 | 44 | 2 | 322 × 1,000 µm |
| 128 × 88 | 4 | 128 | 127 + 21 = 148 | 88 | 4 | 644 × 500 µm |
| **64 × 176** | 8 | 64 | **63 + 21 = 84** | 176 | 8 | 1,287 × 250 µm |
| 32 × 352 | 16 | 32 | 31 + 21 = 52 | 352 | 16 | 2,575 × 125 µm |

The footprint is columns × 7.315 µm by rows × 3.905 µm, the pitch #924
found for this cell
([`layout/compact_cell_pitch/README.md`](../layout/compact_cell_pitch/README.md)).
It is 0.322 mm² of cells in every row of the table and includes no
periphery. That pitch assumes the 6.0 V access device; the measured pitch
of the cell the macro uses is 6.3 × 25.3 µm (OI-4), so these footprints and
the choice's fourth reason no longer hold as numbers.

**Choice: 64 × 176.** The reasons, in order of weight:

1. **No line is long.** A cell shares its bit line with 63 cells and its
   word line and plate line with 21. Requirement 3 of #922 is about the
   cells that share a line with a programmed cell, so the shared-line count
   is the organization's lever on disturb. Only 32 × 352 has fewer (52), at
   the price of 352 column selectors and a 16-way select on every sense
   path.
2. **The cut per word keeps the word side at 21.** With one word line and
   one plate line to a row of 176, a cell would share them with 175 cells
   and the count would be 63 + 175 = 238. The characterization array already
   builds its row stage per (row, band) segment (`design/gen_array.py`), so
   the cut is this repo's existing practice.
3. **Shorter bit lines for the read.** The leakage and capacitance a sense
   path sees from the array come from 63 cells, not from 127 or 511
   (`spec/architecture.md` §3, item 2).
4. **It fits the reserved outline.** Placed as two 88-column blocks it is
   644 × 500 µm, inside 1042.6 × 1306.4 µm either way up (section 6), at
   the #924 pitch. At the measured pitch of the bias record's cell the
   array is 1203.87 × 1622.81 µm and exceeds it (OI-4); the other four
   reasons do not depend on the pitch.
5. **Small decodes.** 64 rows, 8 column groups and 22 bits to a group. The
   largest one-hot decode is 64 lines, or 176 columns in two stages;
   `rtl/antifuse_decode.v` takes 2 to 256.

The price is 176 column selectors and an 8-way select on each sense path.
How that select is built is #928's: a switch before one sense amplifier per
bit, or a sense amplifier per bit line with the select after them. Either
reads the 22 cells of a word together.

### 2.4 Requirement 3's 64 × 128 array

64 × 128 is 8,192 cells, and 11,264 ÷ 8,192 = 1.375, so no number of
identical 64 × 128 blocks makes the macro. The macro has 176 columns in two
blocks of 88 and contains no 64 × 128 block. **Requirement 3's array is a
simulation case only.** By line length it is at least as severe as the
macro: its bit lines are 64 cells, the length of the macro's longest line,
and its row lines are 128 cells, longer than anything in the macro. #927
runs it as requirement 3 names it, and the macro's own organization
(section 2.5) beside it.

### 2.5 Shared lines and a programming session

| Class of unselected cell | Shares with the selected cell | Operations that reach one cell of the class | Pulsed time on it, 1 s per first pulse | With the whole ladder on every one |
|---|---|---|---:|---:|
| Same word: its word line and plate line | 21 cells | 21; 63 if each is retried twice | 21 s | 2,331 s (about 39 min) |
| Same column: its bit line | 63 cells | 63; 189 if each is retried twice | 63 s | 6,993 s (1.94 h) |
| Neither | no addressed line | 0 | 0 | 0 |

- **Session.** One first pulse for each of the 11,264 bits is 11,264 pulses
  and at most 11,264 s (3.13 h) of pulses. With both retries on every bit
  it is at most 33,792 pulses and 11,264 × 111 s = 1,250,304 s (347.3 h).
- **Exposure of one cell.** A cell is next to a pulse only when a cell that
  shares one of its lines is programmed, so its exposure is its neighbours'
  count times the time per bit. That is what the last two columns give.
- **Which class has `VPP` on it** follows from #925's scheme. A scheme that
  raises the selected word's plate line puts `VPP` on the first class; one
  that raises the selected bit line puts it on the second. #927 reports each
  class on its own and does not average them.
- **The floating plate.** On either line the unselected cell's `CN` floats
  and leakage moves it during the pulse
  (`spec/program-bias-scheme-proposed-decision.md`, "Unselected cells under
  a PL-driven scheme"). That record asks for a plate line that few cells
  share. Cut per word it has 21, the fewest a 22-bit word allows.

### 2.6 Address to cell, and selection

| Signal | Range | Selects |
|---|---|---|
| `A[8:0]` | 0 to 511 | the word: row = `A[8:3]` (0 to 63), column group = `A[2:0]` (0 to 7) |
| `B[4:0]` | 0 to 21 | the bit in the word: column = 22 × `A[2:0]` + `B[4:0]` (0 to 175) |

`B` = 22 to 31 selects no bit (section 4.2). On a read `B` is not used.
Block 0 holds column groups 0 to 3 and block 1 holds groups 4 to 7.

A cell is selected by its word and its column together. A read enables the
word's word line and takes its 22 columns to the sense paths. A program
request enables the word's word line and plate line and the bit's column.
How every other line is biased during a pulse is #925's scheme.

## 3. Port list

| Port | Direction | Width | Domain | Meaning |
|---|---|---|---|---|
| `VDD` | power | 1 | 3.0 to 3.6 V | the one supply: logic, periphery and sense path |
| `VSS` | power | 1 | 0 V | reference |
| `VPP` | power | 1 | section 5 | programming voltage, made elsewhere on the die |
| `A[8:0]` | input | 9 | `VDD` logic | word address |
| `B[4:0]` | input | 5 | `VDD` logic | bit select, for a program request |
| `PROG` | input | 1 | `VDD` logic | program enable: high for the pulse |
| `RD` | input | 1 | `VDD` logic | read strobe |
| `BUSY` | output | 1 | `VDD` logic | high while an operation is in progress |
| `DOUT[21:0]` | output | 22 | `VDD` logic | the last word read; 1 = programmed |

All logic pins are `VDD`-referenced CMOS of the 3.3 V class. There is no
separate I/O supply. The macro has no pad: these are macro pins.

**What differs from the interface #922 proposes, and why:**

- **`B[4:0]` is added.** #922's control list names the address only.
  Programming is bit by bit and reading is by word, so a program request has
  to name one of 22 bits. Five coded pins do that where 22 one-hot pins
  would.
- **"Busy or ready" is `BUSY`, active high.**
- **No clock port and no reset port.** `PROG` is timed from outside and a
  read is self-timed, so nothing needs a clock. With both strobes low,
  `BUSY` is low without a reset, and `DOUT` is undefined only until the
  first read completes.
- **Outline and pin sides are added** (section 6), from the floorplan note
  on #922.

Everything else is as #922 proposes: one 3.0 to 3.6 V supply, a `VPP`
input, pulses set from outside, 22 bits read in parallel, and no `IREF`,
`VCLAMP` or test pin.

**Not carried:** a clock, a reset, `IREF`, `VCLAMP`, any test pin, any
`VPP`-good input or output, and the SPI port and register map of
`spec/architecture.md` §5.

## 4. Control protocol

### 4.1 Requests, acceptance and `BUSY`

- The macro runs **one operation at a time**: one program pulse or one read.
- A **request** is the rising edge of `PROG` (program) or of `RD` (read).
- A request is **accepted** only if, at its rising edge, `BUSY` is low and
  the other strobe is low. Every other rising edge is **ignored**: the
  array does nothing and `DOUT` does not change.
- `BUSY` rises within `t_BRY` of an accepted request. It stays high until
  the macro is idle: at a read, when `DOUT` holds the new word; at a program
  pulse, when `PROG` has fallen and the array lines are back at their idle
  bias.
- While `BUSY` is high every request is ignored. A strobe held high from
  before `BUSY` rose starts nothing when `BUSY` falls: each operation needs
  its own rising edge.
- **Both strobes at once.** If `PROG` and `RD` rise within `t_SK` of each
  other, which is accepted, if either, is not defined, and the controller
  must not do it. What is defined: the array never has a program bias and an
  enabled read path at the same time (section 7).
- **Address.** `A` and `B` are taken at the accepted edge. They must be
  stable from `t_SU` before it until `t_H` after it. After that they may
  change until the next request.
- **Power-up.** The controller holds both strobes low until its own outputs
  are valid. With both low, `BUSY` is low.

### 4.2 Program transaction

1. Wait for `BUSY` low. `PROG` and `RD` low.
2. Drive `A` with the word and `B` with the bit.
3. After `t_SU` raise `PROG`. The request is accepted if `BUSY` is low and
   `RD` is low; `BUSY` rises within `t_BRY`.
4. Hold `PROG` high for the pulse, `T_P`: 1 µs to 100 s. The selected cell
   is biased only while `PROG` is high. The bias starts no earlier than the
   rising edge and is over before `BUSY` falls.
5. Lower `PROG`. `BUSY` falls within `t_REL`.
6. Read the word (4.3) to see whether the bit took. #922's retries: a first
   pulse of at most 1 s, then at most 10 s, then at most 100 s.

Rules:

- **`B` = 22 to 31.** No bit is selected. The request is not accepted:
  `BUSY` stays low and no cell is biased.
- **`PROG` high for under 1 µs.** Not an operating condition. Whether the
  cell is biased is not defined.
- **`PROG` with `VPP` out of range.** Accepted like any other request
  (section 5).
- A program pulse never changes `DOUT`.
- `A` and `B` may change during the pulse: the cell addressed at the edge
  keeps the whole pulse.

### 4.3 Read transaction

1. Wait for `BUSY` low. `PROG` low.
2. Drive `A` with the word. `B` is not used.
3. After `t_SU` raise `RD`. The request is accepted if `BUSY` is low and
   `PROG` is low; `BUSY` rises within `t_BRY`.
4. `BUSY` falls within `t_RD` of the accepted edge. From then `DOUT` holds
   the word until the next read completes. `DOUT` changes to the new word
   just before that falling edge of `BUSY`, at most `t_DO` ahead of it and
   never after it.
5. Lower `RD` before the next request. `DOUT` may be taken any time between
   this falling edge of `BUSY` and `t_DO` before the next read's: the old word
   is not held up to the next falling edge itself.

Rules:

- **Waiting for the end of a read.** `BUSY` may be high for a shorter time
  than a controller can see. After the edge, wait longer than `t_BRY`, then
  wait for `BUSY` to fall. A controller that only waits for `BUSY` to fall
  can mistake a read that has not started for one that is over.
- `DOUT[b]` = 1: bit `b` is programmed. 0: it is not.
- A read changes no cell and needs no refresh. The same word may be read as
  often as wanted. The read voltage's effect on unprogrammed cells over
  time is #928's figure.
- A read works with `VPP` off and with `VPP` in its operating range
  (section 5).
- **All 512 words in 10 ms.** 10 ms ÷ 512 = 19.5 µs a word. This record
  gives the macro a `t_RD` of at most 15 µs and leaves 4.5 µs to the
  controller for `t_SU`, the strobe and taking the data. #928 shows the
  read time.

### 4.4 Timing

| Name | Definition | Value | Kind |
|---|---|---|---|
| `T_P` | `PROG` high time at an accepted program request | 1 µs to 100 s; first pulse at most 1 s, retries at most 10 s and 100 s | quoted, #922 |
| `t_RD` | accepted `RD` edge to `BUSY` falling, read | at most 15 µs at every corner of `sim/harness/corners.py`, with `VDD` at 3.0 to 3.6 V and `VPP` off and on | target |
| `t_SU` | `A`, `B` stable before an accepted edge | at least 100 ns | provisional; #932's periphery samples them 2 to 3 ns after the edge, so the figure stands as the controller's margin |
| `t_H` | `A`, `B` stable after an accepted edge | at least 20 ns | provisional, met: the sampling window closes 5 to 13 ns after the edge over 100 corners (#932) |
| `t_DO` | `DOUT` changing to the new word ahead of the `BUSY` falling edge | 0 to 50 ns | provisional; 2.8 to 5.5 ns at two local single corners (#932), not yet over the grid |
| `t_BRY` | accepted edge to `BUSY` high | at most 1 µs | provisional, met: 3.4 to 9.6 ns over 100 corners (#932) |
| `t_REL` | `PROG` falling edge to `BUSY` low and the array idle | at most 1 µs | provisional; **not met**: 1.6 to 7.9 µs over 100 corners (#932). The clamp waits for the slewed word select to fall, then 2.5 µs of RC for the driver to settle. The value is left provisional until that bench's read checks pass |
| `t_SK` | skew within which two strobes count as rising together | none set | #932: the periphery's sampling window, 5 to 13 ns. Inside it neither strobe is to be accepted; the bench's simultaneous-edge case is still accepted at every corner, an open defect |

A provisional value that the schematic cannot meet changes this table, not
the protocol. #932's figures are the readings of
`sim/compact-macro-periphery/records/20261228-081645-41fd69f.md`, a run
whose read checks fail at every corner (intact bits read as programmed), so
they are timing readings, not a passed record: `t_RD` 1.9 to 7.6 µs at the
first read from powered idle against the 15 µs target, and the word-select
edge 262 to 1107 ns rising and 162 to 726 ns falling, the fast-cold fall
under the bias record's 200 ns.

## 5. `VPP`

- **Operating range (quoted from #922, not re-checked here).** 8.09 to
  8.75 V over nine corners at 250 µA. At 10 µA the only record is 8.49 to
  8.67 V at one corner (3.30 V, 25 °C). Above 250 µA the lowest voltage
  falls: 7.82 V at 0.5 mA. A higher set point is under study in the pump
  repository (gf180-charge-pump#369).
- **Current.** The macro's total `VPP` current, off-state leakage included,
  is a reported figure and is not set here: #925 for the program path and
  its unselected devices, #931 for the extracted macro. The range above is
  what the pump gives at 250 µA.
- **"`VPP` off" means two states**: `VPP` held at 0 V, and `VPP` left
  floating, driven by nothing. **Reads work in both.** They also work with
  `VPP` in its operating range, as the controller has it between pulses.
- **No read path depends on `VPP`.** With `VPP` at 0 V, floating, anywhere
  between 0 V and the top of its range, or in its range: the read gives the
  same word, `t_RD` holds, and every device of the read path and of the
  idle program path is within its rating. `VPP` at 0 V is below `VDD`. The
  characterization program leg cannot be taken over as it stands: it needs
  `VPP` at or above `VDD` while it is off, or its switch's drain-to-well
  junction is forward biased (`spec/leg-design-record.md` §1, constraint 1).
- **Sequencing.** `VDD` on first, `VPP` off first. `VPP` may be applied once
  `VDD` is within 3.0 to 3.6 V, and may be removed at any time. `VDD` must
  not be removed while `VPP` is present. Between those, `VPP` may be
  switched at will, between pulses and during one; the protocol does not
  depend on it. A pump rising from 0 V passes through every intermediate
  voltage, and the macro must take that without damage.
- **The macro does not check `VPP`.** A program request with `VPP` out of
  range is accepted like any other, and whether the cell is biased is not
  defined. The controller brings `VPP` into range before it raises `PROG`.

## 6. Outline and pin sides

Quoted from the floorplan note of 2026-12-24 on #922, which added them
because #922 holds the interface. They are targets for the layout parts
(#933, #934), not results.

- **Outline.** The die reserves 1042.6 × 1306.4 µm (1.362 mm²) for the
  array, and the macro should fit inside it. At the #924 pitch this
  organization's cells take 644 × 500 µm (0.322 mm²) as two 644 × 250 µm
  blocks, stacked, or the same turned by 90°. The drawn array of the bias
  record's cell is 1203.87 × 1622.81 µm (1.954 mm², #929) and exceeds the
  reserve in every placement (OI-4). The periphery has to fit in what
  remains. Scaled from `array_32x32` the macro would be 1.87 mm², outside
  the reserve.
- **Pin sides.** `VPP` on the edge that faces the pump, at one end of it, so
  that the programming voltage exists on one wire between two blocks and
  nowhere else. All logic pins, `A`, `B`, `PROG`, `RD`, `BUSY` and `DOUT`,
  on one other edge. `VDD` and `VSS` are not fixed here.
- **`VPP` to 3.3 V spacing.** The layout needs a spacing it can defend
  between the `VPP` pin and every 3.3 V pin, at the programming voltage. The
  PDK's metal rules do not depend on voltage, and no figure for it is in the
  record (OI-1).

## 7. What this record takes from `spec/architecture.md`

The macro is not the characterization die. Of the ratified architecture this
record takes only the rules that say what must never happen, and they hold
for the macro too:

- At most one of the program and read legs is on at a time, and the read leg
  is enabled only inside a read transaction (§1.2, amendment A3).
- The sense path never sees a program-voltage transient (§1.2).
- Every selector's gate drive is actively driven, on or off; none is left
  floating (§3, item 1).
- The sense margin is shown against the leakage of the other cells on the
  sensed line, 63 here (§3, item 2).

Not taken: §5's register map, SPI port and sequencer, which belong to the
characterization die, and the form of the sense scheme, which is #928's.

## 8. What later parts settle, and open items

| To settle | Part |
|---|---|
| Which line carries `VPP`; device flavors; limiter; the drop before breakdown; every terminal pair against its rating | #925 |
| Yield against pulse width | #926 |
| Disturb for each class of section 2.5, for 64 × 128 and for this organization; the soak condition | #927 |
| Sense scheme and its reference; read time against `t_RD`; read margin; retention | #928 |
| Array schematic and layout in this organization, at the measured pitch | #929 (drawn; the pitch and outline are OI-4's) |
| Decoders, selectors and control; the provisional timing values; top-level simulation | #932 |
| Periphery layout, pin sides, `VPP` spacing | #933 |
| Assembly, fill, area against the outline | #934 (tracked by #930) |
| Post-layout confirmation | #931 |

- **OI-1: `VPP` to 3.3 V pin spacing.** No figure exists. #933 and #934
  state and defend one.
- **OI-2: a higher `VPP` set point** (gf180-charge-pump#369). If one is
  adopted, the quoted range of section 5 changes by revision.
- **OI-3: the provisional timing values** (`t_SU`, `t_H`, `t_BRY`,
  `t_REL`) and `t_SK`. #932 measured them (section 4.4): `t_BRY` and `t_H`
  inside their provisional values; `t_REL` at 1.6 to 7.9 µs against the 1 µs
  provisional, because the release waits for the slew-limited word select and
  for the plate driver's RC settle; `t_SK` is the control's sampling window.
  The readings come from a run whose read checks fail, so the table stays
  provisional; the extremes are in `sim/compact-macro-periphery/records/`.
- **OI-4: the pitch.** #924's 7.315 × 3.905 µm assumes the 6.0 V Minimum
  access device and no longer applies to the macro's array. #925 changed
  the access device to `nfet_10v0_asym` and asked for a per-word deep
  n-well, and #929 measured the resulting cell at **6.3 × 25.3 µm, 173.4 µm²
  per bit, a 1203.87 × 1622.81 µm outline and 1.954 mm²**
  ([`layout/compact_macro_array/README.md`](../layout/compact_macro_array/README.md)).
  The footprint arithmetic of sections 2.3 and 6 changes with it and the
  section 6 outline is exceeded by 15 % in width and 24 % in height in the
  best placement; the organization does not. Whether the outline moves or
  the cell shrinks is for #930.
- **OI-5: row drivers.** Whether the two blocks share one row driver each
  (64 in all) or each has its own (128) is a periphery choice for #925 and
  #932. The line counts of section 2.5 do not depend on it.

## 9. Acceptance criteria of #923

| Criterion | Where |
|---|---|
| Decision record under `spec/`, indexed in `spec/README.md`, with the port list and control timing | sections 3 and 4.4; `spec/README.md` |
| Rows, columns and segmentation add to 11,264; how requirement 3's 64 × 128 array relates to it | sections 2.2 and 2.4 |
| States that reads work with `VPP` off | section 5 |

## Decision

Propose for ratification: the 64 × 176 organization with the word line and
plate line cut per word, placed in two blocks of 88 columns; the port list
of section 3; the protocol and timing of section 4; the `VPP` rules of
section 5; and the outline and pin sides of section 6. Nothing is ratified
here.

## References

- #922 and its floorplan note of 2026-12-24; #923; #924 to #934.
- `spec/cell-candidates.md`; `spec/architecture.md` sections 1.2 and 3;
  `spec/leg-design-record.md` section 1;
  `spec/program-bias-scheme-proposed-decision.md`.
- `design/README.md` "Cell interface"; `design/gen_array.py` (the row stage
  per (row, band) segment).
- `layout/compact_cell_pitch/README.md` (#924).
- `rtl/antifuse_decode.v`; `sim/harness/corners.py`.
- `2AMLogic/gf180-tiny10-mcu` #30, the floorplan the outline and pin sides
  come from (public gf180 canary; layout facts only).
- `2AMLogic/gf180-charge-pump` #369 and #366, the `VPP` source (public gf180
  canary; named as #922 names them).
