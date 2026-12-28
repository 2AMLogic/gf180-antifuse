#!/usr/bin/env python3
"""Check the committed compact-macro periphery and top netlists against the records they rest on.

    design/compact_macro/check_periphery.py

Re-reads design/netlists/{compact_macro,compact_periphery,compact_control,
compact_decode,compact_cas,compact_predecoder,compact_word_driver,
compact_bl_driver,cm_*}.spice (the committed `klt netlist` export of
design/compact_macro/, issue #932), elaborate the hierarchy and fail on any
drift from:

  - the organization record, spec/compact-macro-decision.md: section 3's port
    list and nothing else on compact_macro (no clock, reset, IREF, VCLAMP, test
    pin or pad); section 2's 64 x 176 organization with 512 words, each word on
    its own word line and plate line (no two words share a plate) and its 22
    columns; section 2.6's address map, row = A[8:3], column group = A[2:0],
    column = 22 x group + bit, B = 22 to 31 selecting no bit, checked by
    evaluating the committed decode for every address;
  - the bias record, spec/compact-macro-bias-decision.md section 2: the final
    driver's circuit, every device, size and section length as the record
    states them (read from the record's text); the bit line driver's return,
    inhibit network and switch; the rail bleeder and CAS divider; the
    word-select node behind the slew-limited stage; 64 row pre-drivers per
    block and four final drivers per row per block (OI-5 as settled here);
  - the sense record, spec/compact-macro-sense-decision.md section 2: the
    committed compact_sense bank instantiated once, its SIN_<b> on the bit
    position's column switches and its RD on the control's RDG.

Structure only: nothing is simulated and nothing here is a device result. The
protocol and the timing are sim/compact-macro-periphery/. Needs no ngspice, PDK
or klt. Exit 0 when every check holds; 1 with one line per failure otherwise.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
NETLISTS = REPO_ROOT / "design" / "netlists"
SPEC = REPO_ROOT / "spec"

TOP, PER, CTL, DEC, CAS, PD, WD, BL, SENSE, ARRAY = (
    "compact_macro", "compact_periphery", "compact_control", "compact_decode", "compact_cas",
    "compact_predecoder", "compact_word_driver", "compact_bl_driver", "compact_sense", "compact_array")
CELLS = ("cm_inv", "cm_nand2", "cm_nand3", "cm_nor2", "cm_nor4", "cm_tg", "cm_tgw", "cm_dlat", "cm_bit",
         "cm_winv", "cm_slew")
ROWS, COLS, WORD, BITS = 64, 176, 22, 22
GROUPS = COLS // WORD
BLOCKS = 2
TOP_PORTS = (["VDD", "VSS", "VPP"] + [f"A_{i}" for i in range(9)] + [f"B_{i}" for i in range(5)] +
             ["PROG", "RD", "BUSY"] + [f"DOUT_{i}" for i in range(BITS)])
BANNED = ("IREF", "VCLAMP", "CLK", "CLOCK", "RST", "RESET", "TEST", "PAD")

failures: list[str] = []
cache: dict[str, tuple[list[str], list[str]]] = {}


def fail(msg: str) -> None:
    failures.append(msg)


def read(name: str) -> str:
    return (NETLISTS / f"{name}.spice").read_text()


def subckt(name: str):
    """(ports, cards) of the one `.subckt name ... .ends` a netlist file holds.

    Comment lines are dropped and `+` continuations joined; anything else outside that
    block, a second block or an unterminated one is a failure."""
    if name in cache:
        return cache[name]
    cards = []
    for ln in read(name).splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("*"):
            continue
        if ln.startswith("+") and cards:
            cards[-1] += " " + ln[1:]
        else:
            cards.append(ln)
    words = [c.lower().split() for c in cards]
    heads = [i for i, w in enumerate(words) if w[0] == ".subckt"]
    ends = [i for i, w in enumerate(words) if w[0] == ".ends"]
    if len(heads) != 1 or len(ends) != 1 or words[heads[0]][1:2] != [name.lower()]:
        fail(f"{name}.spice: expected exactly one .subckt {name} ... .ends")
        return [], []
    head, end = heads[0], ends[0]
    stray = cards[:head] + cards[end + 1:]
    if stray:
        fail(f"{name}.spice: cards outside .subckt {name}: {[c[:80] for c in stray[:3]]}")
    cache[name] = (cards[head].split()[2:], cards[head + 1:end])
    return cache[name]


def fields(line: str) -> list[str]:
    """Split a SPICE card on whitespace outside quotes."""
    return re.findall(r"\S*?'[^']*'|\S+", line)


def calls(name: str, model: str | None = None) -> list[list[str]]:
    """Every `X` card of a block as its fields; `model` keeps one subcircuit's callers."""
    _, body = subckt(name)
    out = [fields(ln) for ln in body if ln.lower().startswith("x")]
    return [c for c in out if model is None or c[-1].lower() == model] if model else out


def by_name(name: str) -> dict[str, list[str]]:
    """Every `X` card of a block by its lowercased name."""
    return {c[0].lower(): c for c in calls(name)}


def device_map(name: str) -> dict[str, list[str]]:
    """Every `X` and `D` card of a block by its lowercased name without the type letter."""
    return {c[0].lower()[1:]: c for c in (fields(ln) for ln in subckt(name)[1]) if c and c[0][0] in "XD"}


def num(value: str | None) -> float | None:
    """`0.60u` -> 0.6; None stays None."""
    return None if value is None else float(value.lower().rstrip("u"))


def kv(card: list[str]) -> dict[str, str]:
    return {f.split("=", 1)[0]: f.split("=", 1)[1] for f in card if "=" in f}


def spec_numbers():
    """Section lengths and device sizes read from the bias record's own text."""
    bias = (SPEC / "compact-macro-bias-decision.md").read_text()
    pats = {
        "div": r"Three equal (\d+) sections from `VPP` to the extended drain of `shift`",
        "lim": r"Three (\d+) sections from TOP to PL",
        "feed": r"`VPP` through three (\d+) sections to the drain of `follow`",
        "bleed_iso": r"The source has a (\d+) section to VSS and an (\d+) section to WL",
        "hv": r"All 10 V devices use two fingers at L = (\d+(?:\.\d+)?) µm and W = (\d+) µm total except `clamp` at (\d+) µm",
        "lv": r"The 6 V devices use L = (\d+(?:\.\d+)?) µm N or (\d+(?:\.\d+)?) µm P, W = (\d+) µm unless stated",
        "pcasc": r"Two series 6 V P, W = (\d+) µm each",
        "clear": r"`clear` \((\d+) µm 6 V N\)",
        "bllow": r"`bllow` or `inhlow` \((\d+) µm 6 V N\)",
        "inh": r"a (\d+) µm 6 V P above a (\d+) section and a (\d+) µm 6 V N below a (\d+) section",
        "rail": r"One global string of four (\d+) sections",
        "cas": r"(\d+) pF from `VPP` to CAS and (\d+) pF from CAS to VSS",
        "edge": r"Not faster than (\d+) ns from 0 to `VDD`",
    }
    got = {}
    for key, pat in pats.items():
        m = re.search(pat.replace(" ", r"\s+"), bias)      # the record wraps its lines
        if not m:
            fail(f"spec/compact-macro-bias-decision.md: could not read {key}")
            return None
        got[key] = m.groups()
    return got


# The logic cells' functions, for evaluating the decode. Inputs by pin name.
GATES = {
    "cm_inv": (("A",), lambda a: 1 - a),
    "cm_nand2": (("A", "B"), lambda a, b: 1 - (a & b)),
    "cm_nand3": (("A", "B", "C"), lambda a, b, c: 1 - (a & b & c)),
    "cm_nor2": (("A", "B"), lambda a, b: 1 - (a | b)),
    "cm_nor4": (("A", "B", "C", "D"), lambda a, b, c, d: 1 - (a | b | c | d)),
}


def evaluate(block: str, inputs: dict[str, int]) -> dict[str, int]:
    """Every net of a feedforward block of cm_* cells, from `inputs`."""
    ports, _ = subckt(block)
    nets = dict(inputs)
    for _ in range(50):
        changed = False
        for c in calls(block):
            cell = c[-1].lower()
            if cell not in GATES:
                continue
            pins, fn = GATES[cell]
            args = c[3:3 + len(pins)]
            if not all(n in nets for n in args):
                continue
            z = fn(*(nets[n] for n in args))
            if nets.get(c[3 + len(pins)]) != z:
                nets[c[3 + len(pins)]] = z
                changed = True
        if not changed:
            return nets
    fail(f"{block}: its logic did not settle")
    return nets


def ports_of(block: str, card: list[str], name: str) -> dict[str, str]:
    ports, _ = subckt(block)
    if len(card) != len(ports) + 2:
        fail(f"{name}: {len(card) - 2} nodes for {len(ports)} ports of {block}")
        return {}
    return dict(zip(ports, card[1:-1]))


def check_top():
    ports, body = subckt(TOP)
    if ports != TOP_PORTS:
        fail(f"{TOP}: ports {ports} != the organization record section 3's {TOP_PORTS}")
    for banned in BANNED:
        if any(banned.lower() in p.lower() for p in ports):
            fail(f"{TOP}: port list carries {banned}")
    x = by_name(TOP)
    if sorted(c[-1].lower() for c in x.values()) != [ARRAY, PER]:
        fail(f"{TOP}: expected one {PER} and one {ARRAY} instance, found {[c[-1] for c in x.values()]}")
        return
    per_card = next(c for c in x.values() if c[-1].lower() == PER)
    arr_card = next(c for c in x.values() if c[-1].lower() == ARRAY)
    per = ports_of(PER, per_card, f"{TOP}.{per_card[0]}")
    arr = ports_of(ARRAY, arr_card, f"{TOP}.{arr_card[0]}")
    if not per or not arr:
        return
    for p in TOP_PORTS:
        if per.get(p) != p:
            fail(f"{TOP}: the macro's pin {p} is not on the periphery's pin {p} (wired to {per.get(p)})")
    arr_ports, _ = subckt(ARRAY)
    for p in arr_ports:
        if p == "VB":
            continue
        if arr.get(p) != p or per.get(p) != p:
            fail(f"{TOP}: array port {p} is not wired to the periphery's port {p}")
    if arr.get("VB") != "VSS" or per.get("VB") != "VSS":
        fail(f"{TOP}: the array bulk VB is not tied to VSS (array {arr.get('VB')}, periphery {per.get('VB')})")


def check_periphery():
    ports, _ = subckt(PER)
    expected = TOP_PORTS + [f"WL_{r}_{g}" for r in range(ROWS) for g in range(GROUPS)] + \
        [f"PL_{r}_{g}" for r in range(ROWS) for g in range(GROUPS)] + [f"BL_{c}" for c in range(COLS)] + ["VB"]
    if ports != expected:
        fail(f"{PER}: ports differ from the macro pins plus the array's lines (got {len(ports)}, expected {len(expected)})")
    x = by_name(PER)
    counts = defaultdict(int)
    for c in x.values():
        counts[c[-1].lower()] += 1
    want = {CTL: 1, DEC: 1, CAS: 1, SENSE: 1, PD: ROWS * BLOCKS, WD: ROWS * GROUPS, BL: COLS}
    if dict(counts) != want:
        fail(f"{PER}: block counts {dict(counts)} != {want}")
        return
    for name, card in x.items():
        block = card[-1].lower()
        nets = ports_of(block, card, f"{PER}.{name}")
        if not nets:
            return
        if name.lower().startswith("xpd_"):
            check_predecoder_wiring(name, nets)
        elif name.lower().startswith("xwd_"):
            check_word_driver_wiring(name, nets)
        elif name.lower().startswith("xbl_"):
            check_bl_driver_wiring(name, nets)
        elif block == SENSE:
            for b in range(BITS):
                if nets.get(f"SIN_{b}") != f"SIN_{b}":
                    fail(f"{PER}.{name}: SIN_{b} is not on the bit position's column switches")
            if nets.get("RD") != "RDG":
                fail(f"{PER}.{name}: the sense bank's RD is not the control's RDG")
            if any(nets.get(f"DO_{k}") != f"DO_{k}" or nets.get(f"DOUT_{k}") is not None for k in range(BITS)):
                fail(f"{PER}.{name}: the sense bank's DO pins are not the control's DO nets")
    pl_nets = [ports_of(WD, c, "")["PL"] for c in x.values() if c[-1].lower() == WD]
    if len(set(pl_nets)) != ROWS * GROUPS:
        fail(f"{PER}: {len(set(pl_nets))} distinct plate lines over {ROWS * GROUPS} word drivers: two words share a plate")
    expected_pl = {f"PL_{r}_{g}" for r in range(ROWS) for g in range(GROUPS)}
    if set(pl_nets) != expected_pl:
        fail(f"{PER}: the drivers' plate lines are not the 512 PL_<row>_<group>")
    # Every array-side port reaches an instance.
    used = {n for c in x.values() for n in c[1:-1]}
    if set(ports) - used - {"VB"}:
        fail(f"{PER}: ports that reach no instance: {sorted(set(ports) - used)}")


def check_predecoder_wiring(name: str, nets: dict[str, str]):
    m = re.fullmatch(r"xpd_(\d+)_(\d+)", name.lower())
    if not m or not (0 <= int(m.group(1)) < ROWS and 0 <= int(m.group(2)) < BLOCKS):
        fail(f"{PER}.{name}: a pre-driver is named Xpd_<row>_<block>")
        return
    r, b = int(m.group(1)), int(m.group(2))
    want = {"VDD": "VDD", "VSS": "VSS", "ROWSEL": f"ROWSEL_{r}", "PSEL": "PSEL", "PREL": "PREL", "RACT": "RDG",
            "RPOR": "RPOR", "SELLO_N": "SELLO_N"}
    for i in range(GROUPS // BLOCKS):
        want[f"GSEL_{i}"] = f"GSEL_{GROUPS // BLOCKS * b + i}"
        for sig in ("SEL", "RSELB", "CLAMP", "CLEAR"):
            want[f"{sig}_{i}"] = f"{sig}_{r}_{b}_{i}"
    for k, v in want.items():
        if nets.get(k) != v:
            fail(f"{PER}.{name}: pin {k} is on {nets.get(k)}, expected {v}")


def check_word_driver_wiring(name: str, nets: dict[str, str]):
    m = re.fullmatch(r"xwd_(\d+)_(\d+)", name.lower())
    if not m or not (0 <= int(m.group(1)) < ROWS and 0 <= int(m.group(2)) < GROUPS):
        fail(f"{PER}.{name}: a word driver is named Xwd_<row>_<group>")
        return
    r, g = int(m.group(1)), int(m.group(2))
    b, i = g // (GROUPS // BLOCKS), g % (GROUPS // BLOCKS)
    want = {"VDD": "VDD", "VSS": "VSS", "VPP": "VPP", "CAS": "CAS", "SEL": f"SEL_{r}_{b}_{i}",
            "RSELB": f"RSELB_{r}_{b}_{i}", "CLAMP": f"CLAMP_{r}_{b}_{i}", "CLEAR": f"CLEAR_{r}_{b}_{i}",
            "WL": f"WL_{r}_{g}", "PL": f"PL_{r}_{g}"}
    for k, v in want.items():
        if nets.get(k) != v:
            fail(f"{PER}.{name}: pin {k} is on {nets.get(k)}, expected {v}")


def check_bl_driver_wiring(name: str, nets: dict[str, str]):
    m = re.fullmatch(r"xbl_(\d+)", name.lower())
    if not m or not (0 <= int(m.group(1)) < COLS):
        fail(f"{PER}.{name}: a bit line driver is named Xbl_<column>")
        return
    c = int(m.group(1))
    want = {"VDD": "VDD", "VSS": "VSS", "GSEL": f"GSEL_{c // WORD}", "BITSEL": f"BITSEL_{c % WORD}",
            "RDG": "RDG", "PINH": "PINH", "BL": f"BL_{c}", "SIN": f"SIN_{c % WORD}"}
    for k, v in want.items():
        if nets.get(k) != v:
            fail(f"{PER}.{name}: pin {k} is on {nets.get(k)}, expected {v}")


def check_decode():
    ports, _ = subckt(DEC)
    expected = ["VDD", "VSS"] + [f"LA_{i}" for i in range(9)] + [f"LB_{i}" for i in range(5)] + \
        [f"ROWSEL_{r}" for r in range(ROWS)] + [f"GSEL_{g}" for g in range(GROUPS)] + \
        [f"BITSEL_{b}" for b in range(BITS)] + ["BVALID"]
    if ports != expected:
        fail(f"{DEC}: ports differ from the latched address, the one-hots and BVALID")
        return
    for a in range(ROWS * GROUPS):
        nets = evaluate(DEC, {**{f"LA_{i}": (a >> i) & 1 for i in range(9)}, **{f"LB_{i}": 0 for i in range(5)}})
        rows = [r for r in range(ROWS) if nets.get(f"ROWSEL_{r}")]
        groups = [g for g in range(GROUPS) if nets.get(f"GSEL_{g}")]
        if rows != [a >> 3] or groups != [a & 7]:
            fail(f"{DEC}: A = {a} decodes to rows {rows} and groups {groups}, expected row {a >> 3} group {a & 7}")
            return
    for b in range(32):
        nets = evaluate(DEC, {**{f"LA_{i}": 0 for i in range(9)}, **{f"LB_{i}": (b >> i) & 1 for i in range(5)}})
        bits = [k for k in range(BITS) if nets.get(f"BITSEL_{k}")]
        if (b < BITS and bits != [b]) or (b >= BITS and bits):
            fail(f"{DEC}: B = {b} selects bits {bits}, expected {[b] if b < BITS else []}")
            return
        if nets.get("BVALID") != (1 if b < BITS else 0):
            fail(f"{DEC}: B = {b} gives BVALID {nets.get('BVALID')}, expected {1 if b < BITS else 0}")
            return
    # The periphery hands the decode the control's latched address and nothing else.
    x = by_name(PER)
    dec = ports_of(DEC, next(c for c in x.values() if c[-1].lower() == DEC), f"{PER}.Xdec")
    ctl = ports_of(CTL, next(c for c in x.values() if c[-1].lower() == CTL), f"{PER}.Xctl")
    # ... and each one-hot output drives the net of its own name, which the drivers are checked on.
    for pin in [p for p in ports if p.startswith(("ROWSEL_", "GSEL_", "BITSEL_"))]:
        if dec.get(pin) != pin:
            fail(f"{PER}: the decode's {pin} drives {dec.get(pin)}")
    # ... and every address and data pin of the control is on the net of its own name.
    for pin in ([f"A_{i}" for i in range(9)] + [f"B_{i}" for i in range(5)] + [f"LA_{i}" for i in range(9)] +
                [f"LB_{i}" for i in range(5)] + [f"DOUT_{i}" for i in range(BITS)] +
                [f"DO_{i}" for i in range(BITS)]):
        if ctl.get(pin) != pin:
            fail(f"{PER}: the control's {pin} is on {ctl.get(pin)}")
    for i in range(9):
        if dec.get(f"LA_{i}") != ctl.get(f"LA_{i}") or dec.get(f"LA_{i}") is None:
            fail(f"{PER}: LA_{i} is not from the control's latches")
    for i in range(5):
        if dec.get(f"LB_{i}") != ctl.get(f"LB_{i}"):
            fail(f"{PER}: LB_{i} is not from the control's latches")
    if dec.get("BVALID") != ctl.get("BVALID"):
        fail(f"{PER}: BVALID does not go from the decode to the control")
    # The bench wires its own control instance, so the committed one's whole pin map is held here.
    for p in subckt(CTL)[0]:
        if ctl.get(p) != p:
            fail(f"{PER}: the control's {p} is on {ctl.get(p)}")


def check_word_driver(spec):
    ports, body = subckt(WD)
    if ports != ["VDD", "VSS", "VPP", "CAS", "SEL", "RSELB", "CLAMP", "CLEAR", "WL", "PL"]:
        fail(f"{WD}: ports {ports}")
    dev = device_map(WD)
    hv_l, hv_w, clamp_w = (float(x) for x in spec["hv"])
    ln_, lp_, lw_ = (float(x) for x in spec["lv"])
    expected = {
        "Mshift": ("nfet_10v0_asym", ["SINK", "VDD", "FOOT", "VSS"], {"L": hv_l, "W": hv_w, "nf": 2}),
        "Mswitch": ("nfet_06v0", ["FOOT", "SEL", "VSS", "VSS"], {"L": ln_, "W": lw_}),
        "Mpass": ("pfet_06v0", ["MID", "PG", "VPP", "VPP"], {"L": lp_, "W": float(spec['pcasc'][0])}),
        "Mcasc": ("pfet_06v0", ["TOP", "CAS", "MID", "MID"], {"L": lp_, "W": float(spec['pcasc'][0])}),
        "Mhold": ("pfet_06v0", ["CAS", "MID", "MID", "MID"], {"L": lp_, "W": lw_}),
        "Mclamp": ("nfet_10v0_asym", ["PL", "CLAMP", "VSS", "VSS"], {"L": hv_l, "W": clamp_w, "nf": 2}),
        "Mfollow": ("nfet_10v0_asym", ["F3", "SEL", "FS", "VSS"], {"L": hv_l, "W": hv_w, "nf": 2}),
        "Mread": ("pfet_06v0", ["WL", "RSELB", "VDD", "VDD"], {"L": lp_, "W": lw_}),
        "Mclear": ("nfet_06v0", ["WL", "CLEAR", "VSS", "VSS"], {"L": ln_, "W": float(spec['clear'][0])}),
    }
    for name, (model, nodes, size) in expected.items():
        c = dev.get(name.lower())
        if c is None or c[1:1 + len(nodes)] != nodes or c[1 + len(nodes)].lower() != model:
            fail(f"{WD}: {name} is {c[:7] if c else None}, expected {nodes} {model}")
            continue
        got = kv(c[2 + len(nodes):])
        if {k: num(got.get(k)) for k in size} != size:
            fail(f"{WD}: {name} size {got} != {size} (the bias record's)")
    div, lim, feed, (bleed, iso) = spec["div"][0], spec["lim"][0], spec["feed"][0], spec["bleed_iso"]
    strings = {
        "Rdiv": ([["PG", "VPP"], ["TAP", "PG"], ["SINK", "TAP"]], div, "VDD"),
        "Rlim": ([["L1", "TOP"], ["L2", "L1"], ["PL", "L2"]], lim, "VDD"),
        "Rfeedr": ([["F1", "VPP"], ["F2", "F1"], ["F3", "F2"]], feed, "VDD"),
    }
    for prefix, (nodes, length, bulk) in strings.items():
        for i, (m, p) in enumerate(nodes):
            c = dev.get(f"{prefix}{i}".lower())
            if c is None or sorted(c[1:3]) != sorted([m, p]) or c[3] != bulk or c[4].lower() != "ppolyf_u_1k_6p0":
                fail(f"{WD}: {prefix}{i} is {c[:5] if c else None}, expected {m} {p} {bulk} ppolyf_u_1k_6p0")
                continue
            got = kv(c[5:])
            if num(got.get("r_length")) != float(length) or num(got.get("r_width")) != 1:
                fail(f"{WD}: {prefix}{i} is {got}, expected 1u wide and {length}u long (the bias record's)")
    for name, nodes, length in (("Riso0", ["WL", "FS", "VDD"], iso), ("Rbleed0", ["VSS", "FS", "VSS"], bleed)):
        c = dev.get(name.lower())
        got = kv(c[4:]) if c else {}
        if c is None or sorted(c[1:3]) != sorted(nodes[:2]) or c[3] != nodes[2] or \
                c[4].lower() != "ppolyf_u_1k_6p0" or num(got.get("r_length")) != float(length):
            fail(f"{WD}: {name} is {c[:5] if c else None}, expected {nodes} on ppolyf_u_1k_6p0, {length}u")
    for name, model, nodes in (("pwell", "diode_nw2ps_06v0", ["VSS", "VPP"]),
                               ("mwell", "diode_nw2ps_06v0", ["VSS", "MID"]),
                               ("well", "diode_dw2ps", ["VSS", "PL"])):
        c = dev.get(name)
        if c is None or not c[0].lower().startswith("d") or c[1:3] != nodes or c[3].lower() != model:
            fail(f"{WD}: D{name} is {c[:4] if c else None}, expected {nodes} on {model}")
    others = sorted(set(dev) - {k.lower() for k in expected} - {"rdiv0", "rdiv1", "rdiv2", "rlim0", "rlim1", "rlim2",
                                                                   "rfeedr0", "rfeedr1", "rfeedr2", "riso0",
                                                                   "rbleed0", "pwell", "mwell", "well"})
    if others:
        fail(f"{WD}: devices the bias record does not name: {others}")


def check_bl_driver(spec):
    ports, body = subckt(BL)
    if ports != ["VDD", "VSS", "GSEL", "BITSEL", "RDG", "PINH", "BL", "SIN"]:
        fail(f"{BL}: ports {ports}")
    x = {c[0].lower(): c for c in calls(BL)}
    gates = {"xn_pg": ("cm_nand2", ["PINH", "GSEL", "PGB"]), "xn_inh": ("cm_nor2", ["PGB", "BITSEL", "INH"]),
             "xi_inh": ("cm_inv", ["INH", "INHB"]), "xn_sw": ("cm_nand2", ["RDG", "GSEL", "SWB"]),
             "xi_sw": ("cm_inv", ["SWB", "SWEN"]), "xn_ret": ("cm_nor2", ["RDG", "INH", "RET"])}
    for name, (cell, nodes) in gates.items():
        c = x.get(name)
        if c is None or c[-1].lower() != cell or c[3:-1] != nodes:
            fail(f"{BL}: {name} is {c if c else None}, expected {nodes} {cell}")
    dev = device_map(BL)
    ln_, lp_, _ = (float(x) for x in spec["lv"])
    low_w, up_l, sink_w, down_l = spec["inh"]
    expected = {
        "Mbllow": ("nfet_06v0", ["BL", "RET", "VSS", "VSS"], {"L": ln_, "W": float(spec['bllow'][0])}),
        "Mblsense": ("nfet_06v0", ["BL", "SWEN", "SIN", "VSS"], {"L": ln_}),
        "Mblhigh": ("pfet_06v0", ["HI", "INHB", "VDD", "VDD"], {"L": lp_, "W": float(low_w)}),
        "Mblsink": ("nfet_06v0", ["LO", "INH", "VSS", "VSS"], {"L": ln_, "W": float(sink_w)}),
    }
    for name, (model, nodes, size) in expected.items():
        c = dev.get(name.lower())
        if c is None or c[1:5] != nodes or c[5].lower() != model:
            fail(f"{BL}: {name} is {c[:6] if c else None}, expected {nodes} {model}")
            continue
        got = kv(c[6:])
        if {k: num(got.get(k)) for k in size} != size:
            fail(f"{BL}: {name} size {got} != {size} (the bias record's)")
    for name, nodes, length in (("Rblup0", ["BL", "HI", "VSS"], up_l), ("Rbldown0", ["LO", "BL", "VSS"], down_l)):
        c = dev.get(name.lower())
        got = kv(c[4:]) if c else {}
        if c is None or sorted(c[1:3]) != sorted(nodes[:2]) or c[3] != "VSS" or \
                c[4].lower() != "ppolyf_u_1k_6p0" or num(got.get("r_length")) != float(length):
            fail(f"{BL}: {name} is {c[:5] if c else None}, expected {nodes} {length}u")


def check_cas(spec):
    ports, body = subckt(CAS)
    if ports != ["VDD", "VSS", "VPP", "CAS"]:
        fail(f"{CAS}: ports {ports}")
    x = device_map(CAS)
    rail = spec["rail"][0]
    chain = [["R1", "VPP"], ["CAS", "R1"], ["R3", "CAS"], ["VSS", "R3"]]
    for i, (m, p) in enumerate(chain):
        c = x.get(f"rrail{i}")
        got = kv(c[5:]) if c else {}
        if c is None or sorted(c[1:3]) != sorted([m, p]) or c[3] != "VDD" or c[4].lower() != "ppolyf_u_1k_6p0" \
                or num(got.get("r_length")) != float(rail):
            fail(f"{CAS}: Rrail{i} is {c[:5] if c else None}, expected {m} {p} VDD {rail}u")
    top, bot = spec["cas"]
    for name, nodes, pf in (("Ccastop0", ["VPP", "CAS"], int(top) / 2), ("Ccastop1", ["VPP", "CAS"], int(top) / 2), ("Ccasbot", ["CAS", "VSS"], int(bot))):
        c = x.get(name.lower())
        got = kv(c[4:]) if c else {}
        area = float(got.get("c_width", "0u")[:-1]) * float(got.get("c_length", "0u")[:-1])
        if c is None or c[1:3] != nodes or c[3].lower() != "cap_mim_2f0_m4m5_noshield" or abs(area * 2e-15 - pf * 1e-12) > 0.05 * pf * 1e-12:
            fail(f"{CAS}: {name} is {c[:4] if c else None} {got}, expected {nodes} on the 2 fF/um^2 MIM at {pf} pF")


def check_mim_areas():
    """Every MIM device is drawable: 25 to 10,000 um^2 (rules MIMTM.8a and 8b)."""
    for name in ("cm_bit", "cm_slew", "compact_cas", "compact_control"):
        for card in (fields(ln) for ln in subckt(name)[1]):
            if card and "cap_mim_2f0_m4m5_noshield" in card:
                got = kv(card)
                area = num(got.get("c_width")) * num(got.get("c_length"))
                if not 25 <= area <= 10000:
                    fail(f"{name}: {card[0]} is {area:g} um^2, outside the MIM rule's 25 to 10,000")


def check_predecoder(spec):
    ports, body = subckt(PD)
    expected = (["VDD", "VSS", "ROWSEL"] + [f"GSEL_{i}" for i in range(4)] + ["PSEL", "PREL", "RACT", "RPOR"] +
                [f"SEL_{i}" for i in range(4)] + [f"RSELB_{i}" for i in range(4)] + [f"CLAMP_{i}" for i in range(4)] +
                [f"CLEAR_{i}" for i in range(4)] + ["SELLO_N"])
    if ports != expected:
        fail(f"{PD}: ports differ from the four words' controls")
        return
    x = by_name(PD)
    for g in range(4):
        want = {f"xn_sel{g}": ("cm_nand3", ["ROWSEL", f"GSEL_{g}", "PSEL", f"SELB_{g}"]),
                f"xslew{g}": ("cm_slew", [f"SELB_{g}", f"SEL_{g}"]),
                f"xn_rsel{g}": ("cm_nand3", ["ROWSEL", f"GSEL_{g}", "RACT", f"RSELB_{g}"]),
                f"xn_clear{g}": ("cm_nand3", ["ROWSEL", f"GSEL_{g}", "RPOR", f"CLEAR_{g}"]),
                f"xn_clamp{g}": ("cm_nand3", ["ROWSEL", f"GSEL_{g}", "PREL", f"CLAMP_{g}"])}
        for name, (cell, nodes) in want.items():
            c = x.get(name)
            if c is None or c[-1].lower() != cell or c[3:-1] != nodes:
                fail(f"{PD}: {name} is {c if c else None}, expected {nodes} {cell}")
    for name, (cell, nodes) in {"xn_lo": ("cm_nor4", ["SEL_0", "SEL_1", "SEL_2", "SEL_3", "SELLO"]),
                                "xi_any": ("cm_inv", ["SELLO", "SELANY"])}.items():
        c = x.get(name)
        if c is None or c[-1].lower() != cell or c[3:-1] != nodes:
            fail(f"{PD}: {name} is {c if c else None}, expected {nodes} {cell}")
    m = [c for c in (fields(ln) for ln in body) if c and c[0].lower() == "xmord"]
    if len(m) != 1 or m[0][1:5] != ["SELLO_N", "SELANY", "VSS", "VSS"]:
        fail(f"{PD}: the select-low open-drain NMOS is {m}")
    # The word select is the slew-limited stage's output and nothing else drives it.
    drivers = [c[0] for c in calls(PD) if c[-2] == "SEL_0" and c[-1].lower() != "cm_slew"]
    if drivers:
        fail(f"{PD}: SEL_0 is driven by {drivers} and not only cm_slew")
    slew = calls("cm_slew")
    if not any(c[1:3] == ["Z", "VSS"] and c[3].lower() == "cap_mim_2f0_m4m5_noshield" for c in slew):
        fail("cm_slew: no MIM capacitor on the word-select node")


def check_control():
    ports, _ = subckt(CTL)
    expected = (["VDD", "VSS", "PROG", "RD"] + [f"A_{i}" for i in range(9)] + [f"B_{i}" for i in range(5)] +
                ["RDY", "BVALID"] + [f"DO_{i}" for i in range(BITS)] + ["SELLO_N"] +
                [f"LA_{i}" for i in range(9)] + [f"LB_{i}" for i in range(5)] + ["PSEL", "PREL", "RDG", "RPOR", "PINH", "BUSY"] +
                [f"DOUT_{i}" for i in range(BITS)])
    if ports != expected:
        fail(f"{CTL}: ports differ from the macro pins, the sense bank's RDY and DO, and the phases")
        return
    latches = [c for c in calls(CTL, "cm_dlat")]
    dlat = {c[3]: c[6] for c in latches}                     # D -> Q
    for i in range(9):
        if dlat.get(f"A_{i}") != f"LA_{i}":
            fail(f"{CTL}: A_{i} is not latched onto LA_{i}")
    for i in range(5):
        if dlat.get(f"B_{i}") != f"LB_{i}":
            fail(f"{CTL}: B_{i} is not latched onto LB_{i}")
    for i in range(BITS):
        if dlat.get(f"DO_{i}") != f"DHOLD_{i}" or dlat.get(f"DHOLD_{i}") != f"DOUT_{i}":
            fail(f"{CTL}: DO_{i} is not held onto DOUT_{i} through its capture and output latches")
    for c in latches:
        data, got = c[3], (c[4], c[5])
        want_en = ("DEN", "DENB") if data.startswith("DO_") else \
            ("BUSY_B", "BUSY_I") if data.startswith("DHOLD_") else \
            ("ENL", "ENLB") if data.startswith("IGN_") else \
            ("ENLB", "ENL") if data == "BUSY" else ("AEN", "AENB")
        if got != want_en:
            fail(f"{CTL}: latch {c[0]} holds {data} but takes {got[0]}/{got[1]}, expected {want_en[0]}/{want_en[1]}")
    # Eligibility is BUSY at the request edge, not as it is when the window closes.
    if dlat.get("BUSY") != "LBUSY":
        fail(f"{CTL}: BUSY is not captured at the request edge onto LBUSY")
    for x, other in (("p", "SEEN_R"), ("r", "SEEN_P")):
        flag = by_name(CTL).get(f"xn_ign{x}")
        if flag is None or flag[3:5] != ["LBUSY", other]:
            fail(f"{CTL}: ignore flag {flag} does not take the captured BUSY and {other}")
    gate = by_name(CTL).get("xn_aen")
    if gate is None or gate[-1].lower() != "cm_nor2" or gate[3:6] != ["ENLB", "BUSY_I", "AEN"]:
        fail(f"{CTL}: the address latch enable is {gate}, not the request window while BUSY is low")
    for x in ("p", "r"):
        accept = by_name(CTL).get(f"xn_gate{x}")
        want_in = [f"ACC_{x.upper()}B", "ENL", f"ACC_{x.upper()}"]
        if accept is None or accept[-1].lower() != "cm_nor2" or accept[3:6] != want_in:
            fail(f"{CTL}: acceptance {accept} does not wait for the latch window to close")
    bits = {k: c for k, c in by_name(CTL).items() if c[-1].lower() == "cm_bit"}
    want = {"xbit_pendp": ("EDGE_P", "PEND_P_D", "PEND_P"), "xbit_pendr": ("EDGE_R", "PEND_R_D", "PEND_R"),
            "xbit_pact": ("ACC_P", "REL3", "PACT"), "xbit_ract": ("ACC_R", "RDY_D", "RACT"),
            "xbit_rel1": ("REL1_S", "PACTB", "REL1"), "xbit_end": ("END_S", "PACTB", "ENDED")}
    for name, (s, r, q) in want.items():
        c = bits.get(name)
        if c is None or c[3:6] != [s, r, q]:
            fail(f"{CTL}: {name} is {c if c else None}, expected SET {s} RST {r} Q {q}")
    if len(bits) != len(want):
        fail(f"{CTL}: {len(bits)} state bits, expected {len(want)}")
    # The phases are combinational functions of the state bits and the strobes: with every
    # gate of the block a known function, the outputs are re-derived from the state bits.
    nets = {"BUSY": 0, "SELLO_N": 1}
    gates = {c[0].lower(): c for c in calls(CTL) if c[-1].lower() in GATES}
    # PREL = PACT and not RACT and not REL1; PSEL = PROG and PREL_D and not ENDED.
    def expect(label, net, value):
        if nets.get(net) != value:
            fail(f"{CTL}: {label}: {net} = {nets.get(net)}, expected {value}")
    for pact, ract, rel1, prog, prel_d, ended in ((0, 0, 0, 0, 0, 0), (1, 0, 0, 0, 0, 0), (1, 0, 0, 1, 1, 0), (1, 0, 1, 0, 1, 1),
                                           (1, 1, 0, 1, 1, 0), (0, 1, 0, 1, 0, 0), (1, 0, 0, 1, 1, 1)):
        nets.update({"PACT": pact, "RACT": ract, "REL1": rel1, "PROG": prog, "PREL_D": prel_d, "ENDED": ended})
        for _ in range(120):
            changed = False
            for name, c in gates.items():
                p, fn = GATES[c[-1].lower()]
                args = c[3:3 + len(p)]
                if all(n in nets for n in args):
                    z = fn(*(nets[n] for n in args))
                    if nets.get(c[3 + len(p)]) != z:
                        nets[c[3 + len(p)]] = z
                        changed = True
            if not changed:
                break
        expect(f"PACT {pact} RACT {ract} REL1 {rel1} PROG {prog}", "PREL", pact and not ract and not rel1)
        expect(f"PACT {pact} RACT {ract} REL1 {rel1} PROG {prog} PREL_D {prel_d} ENDED {ended}", "PSEL",
               prog and prel_d and not ended)
        expect(f"PACT {pact} RACT {ract}", "BUSY", pact or ract)
        expect(f"PACT {pact} RACT {ract} PROG {prog} PREL_D {prel_d} ENDED {ended}", "RPOR",
               ract or (prog and prel_d and not ended))
    # The wired-OR pull-up and the edge delay lines.
    res = [c for c in (fields(ln) for ln in subckt(CTL)[1]) if c and c[0].lower().startswith("xr")]
    if not any(sorted(c[1:4]) == sorted(["VDD", "SELLO_N", "VSS"]) for c in res):
        fail(f"{CTL}: no pull-up on SELLO_N")
    invs = calls(CTL, "cm_inv")
    for tag in ("pdp", "pdr", "pendp", "pendr"):
        chain = sorted(c for c in invs if re.fullmatch(rf"xi_{tag}\d+", c[0].lower()))
        if len(chain) < 10:
            fail(f"{CTL}: the {tag} delay line has {len(chain)} inverters")


def check_cells():
    """Every logic device is a 6 V one at the bias record's least length, on VDD and VSS."""
    for cell in CELLS:
        ports, body = subckt(cell)
        if ports[:2] != ["VDD", "VSS"]:
            fail(f"{cell}: VDD and VSS are not its first two ports")
        for ln in body:
            c = fields(ln)
            if c[0][0] in "XM" and c[0][1].lower() == "m":
                model, got = c[5].lower(), kv(c[6:])
                lmin = {"nfet_06v0": 0.70, "pfet_06v0": 0.55}.get(model)
                if lmin is None:
                    fail(f"{cell}: {c[0]} is on {model}, not a 6 V device")
                elif num(got.get("L")) is None or num(got["L"]) < lmin - 1e-9:
                    fail(f"{cell}: {c[0]} L = {got['L']} is under the bias record's least length for {model}")
                bulk = c[4].lower()
                if (model == "nfet_06v0" and bulk != "vss") or (model == "pfet_06v0" and bulk != "vdd"):
                    fail(f"{cell}: {c[0]} bulk is not its supply")
    for block in (CTL, DEC, PD, BL, WD, CAS, PER):
        for c in calls(block):
            if c[-1].lower() in CELLS:
                if c[1].lower() != "vdd" or c[2].lower() != "vss":
                    fail(f"{block}: {c[0]} is a logic cell not on VDD and VSS")


def check_organization_text():
    org = (SPEC / "compact-macro-decision.md").read_text()
    for pat in (r"row = `A\[8:3\]` \(0 to 63\), column group = `A\[2:0\]` \(0 to 7\)",
                r"column = 22 × `A\[2:0\]` \+ `B\[4:0\]` \(0 to 175\)", r"`B` = 22 to 31 selects no bit",
                r"64 rows × 176 columns = 11,264 cells"):
        if not re.search(pat, org):
            fail(f"spec/compact-macro-decision.md: could not read {pat}")


def main() -> int:
    spec = spec_numbers()
    check_organization_text()
    check_cells()
    check_top()
    check_periphery()
    check_decode()
    check_predecoder(spec)
    check_word_driver(spec)
    check_bl_driver(spec)
    check_cas(spec)
    check_mim_areas()
    check_control()
    for msg in failures:
        print("FAIL:", msg)
    if not failures:
        n_dev = sum(len(subckt(n)[1]) for n in (WD, BL, PD))
        print(f"ok: compact_macro: {ROWS * GROUPS} words x {BITS} bits on 512 drivers and 176 bit line drivers, "
              f"{ROWS * BLOCKS} row pre-drivers, one decode, one control, one CAS divider, one sense bank; "
              f"decode evaluated at every address; top-level ports exactly VDD VSS VPP A[8:0] B[4:0] PROG RD "
              f"BUSY DOUT[21:0]")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
