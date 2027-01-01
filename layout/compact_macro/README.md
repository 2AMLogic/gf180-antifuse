# Compact macro, pad-free assembly (issue #934, part 8c of #922)

The [#929 array](../compact_macro_array/README.md) and the
[#933 periphery](../compact_macro_periphery/README.md), assembled into one
pad-free 512 × 22 macro, filled, run through the stock decks and exported:

- **4494.53 × 2804.55 µm, 12.605 mm², 1119 µm² per bit.** It does **not** fit
  the die's 1.362 mm² reserve: it is 9.3 times that. #930 owns the outline
  decision.
- **Native GF180D LVS was not obtained.** No run finished: there is no match
  and no mismatch to report, and no LVS control. See [LVS](#lvs).
- **The stock DRC deck is not clean: 36 markers**, all inside the PDK
  `nfet_10v0_asym` PCell. None on geometry this repository draws, none of the
  die-level density rules. No waiver is taken.
- All 512 `WL`, 512 `PL` and 176 `BL` connections and the `VB` return to `VSS`
  from all 512 rings are on the delivered filled stream.

[GDS (gzipped)](compact_macro.gds.gz) · [LEF](compact_macro.lef) ·
[Verilog](compact_macro.v) · [Liberty](compact_macro.lib) ·
[CDL](compact_macro.cdl) · [Manifest](macro_manifest.json) ·
[DRC](drc/drc.json) ·
[Connectivity](connectivity.json) · [Views check](views.json)

The delivered stream is the revision selected in [`layout/delivered.json`](../delivered.json), today the tracked file linked above. A later revision over 5 MB as produced is held in the artifact store and published as a release asset ([delivery rules](../DELIVERY.md)).
The periphery input is read through the same selection.

## What the assembly adds

[`generate.py`](generate.py) places both committed streams at one origin with no
rotation or mirroring, then shifts the outline's lower-left corner to (0, 0)
(the array's origin is at `array_origin_um` in the manifest). It draws:

| Added | As drawn |
| --- | --- |
| 512 `WL`, 512 `PL` routes | `stitch()` of the periphery's `interface.py`, unchanged: Metal4 over the array, a via stack down at each word |
| **`VB` to `VSS`** | A 2 µm Metal3 strap in the empty band between array and south block, from the `VB` stub west to the `VSS` column of the west strip, three Via2 at each end |
| Labels | The 42 external pins on the top cell. Every internal label is removed, so no internal net is a port |
| Boundary | `0/0`, the outline |
| Fill | One cell, `density_fill` ([`fill.py`](fill.py)) |

**The `VB` strap is new metal, and neither block had it.** The schematic ties
both blocks' `VB` to `VSS`, but the periphery's `VB` stub only abutted the
array's return: on metal, the array's substrate return reached `VSS` through the
substrate alone. LVS cannot see this (the deck's substrate is one global net),
so the connectivity check does, and refuses a copy with the strap removed.

## Connectivity on the delivered stream

[`connectivity.py`](connectivity.py) reads the filled stream and adds nothing.
It extracts Metal1 to Metal5 through their vias, **dummy fill merged into each
metal**, and probes at the label positions of the two committed block streams:

| Check | Result |
| --- | --- |
| `WL` by row and group, `PL` by row and group, `BL` by column: periphery pin, periphery interior and array conductor are one net | 512 + 512 + 176 |
| `VB` stub, every array ring and the `VSS` pin are one net | 512 rings |
| Missing, swapped or shorted | 0 |
| Other external pins | 42, each on its own net |

It refuses three damaged copies: the `WL_0_1` route removed, a Metal4 bar from
`WL_5_2` to `PL_5_2`, and the `VB` strap removed.

## Fill

The keep-outs are those of the PDK's fill scripts. Three differences are stated
in `fill.py`: metal dummies 1.0 µm apart (the deck asks 0.98; the stock
Metal5 spacing cannot reach 30 %), a second smaller pass on COMP and on each
metal, and no FEOL dummy inside a deep n-well.

| Mask | Drawn | Drawn + dummy | Rule, minimum |
| --- | ---: | ---: | --- |
| COMP | 5.7 % | 25.2 % | `DCF.1b` 25 % |
| Poly2 | 5.7 % | 21.0 % | `PL.8` 14 % |
| Metal1 | 4.8 % | 45.1 % | `M1.4` 30 % |
| Metal2 | 5.2 % | 40.4 % | `M2.4` 30 % |
| Metal3 | 10.5 % | 37.5 % | `M3.4` 30 % |
| Metal4 | 8.2 % | 45.4 % | `M4.4` 30 % |
| Metal5 | 0.0 % | 67.6 % | `M5.4`, `MT.3` 30 % |

**COMP passes with little margin** (0.2 points). A change to either block can
drop it under 25 %; `views.json` and the DRC run would show it.

Deleting `density_fill` gives the unfilled assembly back **byte for byte**
(both written after one read of their stream; digest in `views.json`).

## Signoff

| Item | Value |
| --- | --- |
| Stream | `compact_macro.gds.gz`, SHA-256 `9800a9aa…` uncompressed; the digest of the file as committed is in both records |
| Decks | `open_pdks` `f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7`, `gf180mcuD` `drc/gf180mcu.drc` (`e7c7d259…`) and `lvs/gf180mcu.lvs` (`09a4f1f1…`) |
| KLayout | 0.30.12, `/usr/bin/klayout`, binary SHA-256 `1e67b171…`; generator: Python wheel 0.30.13, 1 nm grid |
| Platform | Ubuntu 24.04.5 LTS, x86-64 |
| DRC switches | `variant=D`, `decks=all`, `threads=1` |
| LVS switches (attempted) | `variant=D` (5LM, 11K top metal, MIM B, 1 kΩ/sq `ppolyf_u`), `run_mode=flat`, `top_lvl_pins`, `combine`, `purge`, `purge_nets` |
| DRC reports | [`drc/drc.json`](drc/drc.json), [database](drc/native.lyrdb.gz), [log](drc/native.log.gz) |

One platform only: the macOS-only MDN and MDP rules seen on `array_32x32` were
not observed here either way.

### Residual DRC markers

36, all of PDK device class. The deck counts a marker once per cell master; the
last column is what that stands for over the stream's placements.

| Rule | Cell | Markers | Over placements |
| --- | --- | ---: | ---: |
| `CO.4` | `nfet_10v0_asym` (array, 11,264 placements) | 16 | 180,224 |
| `DF.6_MV`, `PL.4_MV` | `nfet_10v0_asym` (array) | 2 + 2 | 45,056 |
| `DF.6_MV`, `PL.4_MV` | `nfet_10v0_asym_w4` (periphery, 1,024; reported `r0` and `m90`) | 4 + 4 | 4,096 |
| `DF.6_MV`, `PL.4_MV` | `nfet_10v0_asym_w12` (periphery, 512; reported `r0` and `m90`) | 4 + 4 | 2,048 |
| Drawn geometry | — | 0 | 0 |
| Die-level density | — | 0 | — |

Against the scratch composite's 44: the same 36 PCell markers (16 periphery,
20 array), and the eight density markers are gone with the fill. The routes add
none. `spec/pdk-pcell-drc-exception-decision.md` is not extended here: **the
zero-marker target is not met.**

### LVS

The reference is [`compact_macro.cdl`](compact_macro.cdl), self-contained:

- the periphery's committed [`reference.cdl`](../compact_macro_periphery/reference.cdl)
  (`cm_*` gates flattened into their blocks, the MIM class named
  `cap_mim_2f0fF`, the well-junction diode cards dropped; see that README);
- the array's committed [`lvs/reference.cdl`](../compact_macro_array/lvs/reference.cdl)
  (subcircuit-form MOS cards as `M` cards, MOS capacitors as `C` cards);
- the `compact_macro` top from the #932 netlist, with both `VB` nets named
  `VSS`.

**No verdict.** On a sandbox limited to 2 CPUs, shared between the runs, every
attempt went silent after the deck logged `Starting EFUSE EXTRACTION` (the last
extraction step before substrate connections and the comparison) and none
reached the comparison:

| Stream | Mode | Watched for | CPU time | Outcome |
| --- | --- | ---: | ---: | --- |
| Delivered, filled | flat | over 100 min | over 65 min | stopped, no verdict |
| Fill removed (byte-identical to the unfilled assembly) | flat | over 50 min | over 40 min | stopped, no verdict |
| Delivered, filled | deep | 23 min | 18 min | stopped, no verdict |

Earlier filled streams and damaged copies were stopped the same way. The unfilled
run stalls too, so the fill is not the whole cause; the cause is not
established. For scale, the periphery alone finishes in about 10 minutes and
the array alone in about 2.

So the issue's LVS conditions are **all unmet**: no strict match, no
named-pin comparison and no control that fails. The connectivity check above is
not a substitute: it covers the array interface, `VB` and pin isolation, not
devices or the rest of the nets. The reference and the commands are ready to run
on a host with more time.

## Views

| View | Notes |
| --- | --- |
| GDS | 42 labels, no other text; no shape on `37/0` |
| LEF | `SIZE 4494.530 BY 2804.550`; Metal4 and Metal5 fully obstructed; Metal1 to Metal3 obstructed but for one opening per pin |
| Verilog | blackbox; `VDD`, `VSS` under `USE_POWER_PINS` |
| Liberty | directions and area only, **no timing, capacitance or power** (#931); `VPP` is an input pin, not a `pg_pin` |
| CDL | the LVS reference above |

19 inputs (`VDD`, `VSS`, `VPP`, `A`, `B`, `PROG`, `RD`) and 23 outputs
(`BUSY`, `DOUT`), directions as the schematic declares them, `VDD` and `VSS`
included. Bus names correspond one for one: GDS and CDL `A_<i>`, `B_<i>`,
`DOUT_<i>` are LEF, Verilog and Liberty `A[<i>]`, `B[<i>]`, `DOUT[<i>]`.

| Pins | Edge | Layer | Access rectangle |
| --- | --- | --- | --- |
| 39 logic pins | south | Metal2 | 0.3 × 0.5 µm at the edge; connect from the south only (`VPP` spacing, periphery README) |
| `VPP` | west, y = 11.0 | Metal3 | 0.5 × 0.3 µm at the edge |
| `VDD`, `VSS` | top of the west strip, 1.6 µm inside the north edge | Metal2 | 0.3 × 0.5 µm, opening to the north |

These are signal-width pins: the supplies are 0.3 µm wires with no
electromigration or IR-drop sizing (#996). LEF carries no antenna areas.

## Area

| Outline | mm² | Holds |
| --- | ---: | --- |
| **This macro** | **12.605** (4494.53 × 2804.55 µm) | array, periphery, routes, fill |
| #933 periphery outline | 12.605 | the periphery around the array's footprint (1.954 mm², left empty there) |
| `array_32x32` scaled by 11 | 1.872 | 11 × 0.170215 mm²: cells, selectors and three regions of the 32 × 32 array only; no sense path, control, program-voltage drivers or bit-line drivers, and a different cell |
| Die reserve | 1.362 | — |

Assembly adds nothing to the #933 outline: the routes run over the array and
the strap and fill are inside it. **Area per bit is 1119.1 µm²** over 11,264
bits. The macro is 6.7 times the scaled reference, a comparison and not a
limit, and 9.3 times the reserve.

## Not covered here

- Post-layout simulation, ratings and margin (#931). The `WL` and `PL` routes
  add up to 0.6 mm of Metal4 to a word, and dummy fill couples to everything
  near it; neither is extracted.
- #996 (periphery follow-up) may change the periphery stream. The manifest has
  the input digests; rerun everything below after such a change.

## Reproduce

From the repository root, with the pinned `open_pdks` under `PDK_ROOT` and a
`klayout` executable:

```sh
d=layout/compact_macro
v=layout/compact_macro_periphery/verify.py
uv run --no-project --script $d/generate.py --check       # about 1 minute
uv run --no-project --script $d/connectivity.py --check   # about 3 minutes
uv run --no-project --script $d/check.py --check          # about 1 minute
uv run --no-project --script $v drc --top compact_macro --output $d/drc   # about 12 minutes on 2 cores
uv run --no-project --script $v lvs --top compact_macro --output $d/lvs   # never yet run to the end
for k in open short; do
  uv run --no-project --script $d/connectivity.py --control $k --output /tmp/$k.gds.gz
  uv run --no-project --script $v lvs --gds /tmp/$k.gds.gz --cdl $d/compact_macro.cdl --top compact_macro --output /tmp/lvs-$k
done                                                      # each should exit 1; never yet run to the end
uv run --no-project --with klayout==0.30.13 python -m unittest tests/test_compact_macro_assembly.py
```

Without `--gds`, `verify.py` gives the decks the revision selected in
[`layout/delivered.json`](../delivered.json) and the macro's own CDL. It stops
before a deck starts if those bytes cannot be read and verified.

Without klayout, `python3 -I -m unittest discover -s tests -p test_compact_macro_assembly.py`
checks that the committed records are all of the committed stream. CI's KLayout
step runs the whole file, stream tests included (about 2 minutes).
