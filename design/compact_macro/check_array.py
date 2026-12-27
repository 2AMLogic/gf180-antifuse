#!/usr/bin/env python3
"""Check the committed compact-macro array netlists against the two records they rest on.

    design/compact_macro/check_array.py

Re-reads design/netlists/{compact_cell,compact_word,compact_array}.spice (the
committed `klt netlist` export of design/compact_macro/, issue #929),
elaborates the hierarchy flat and fails on any drift from:

  - the organization record, spec/compact-macro-decision.md section 2: 64 rows
    x 176 columns = 11,264 cells, 22 cells to a word, 512 word lines and 512
    plate lines cut per word, 176 bit lines of 64 cells, two blocks of 88
    columns (block 0 = column groups 0-3), word (row, group) on columns
    22 x group .. 22 x group + 21;
  - the bias record, spec/compact-macro-bias-decision.md section 2: the cell is
    `cap_nmos_03v3` W/L = 1/0.28 um with its gate on CN, in series with
    `nfet_10v0_asym` 8/0.6 um in two 4 um fingers, gate WL, sources BL, bulk
    VB, drain at CN.

The counts 64 / 176 / 22 and the device sizes are read back from the spec
text, not copied from the generator, so an edit to either record that the
netlists do not follow fails here. Structure only: nothing is simulated and
nothing here is a device result.

Exit 0 when every check holds; 1 with one line per failure otherwise.
"""

from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
NETLISTS = REPO_ROOT / "design" / "netlists"
SPEC = REPO_ROOT / "spec"
CELL, WORD, ARRAY = "compact_cell", "compact_word", "compact_array"

failures: list[str] = []


def fail(msg: str) -> None:
    failures.append(msg)


def read(name: str) -> str:
    return (NETLISTS / f"{name}.spice").read_text()


def subckt(text: str, name: str):
    """(ports, cards) of the one `.subckt name ... .ends` a netlist file holds. Comment lines are
    dropped and `+` continuations joined; anything else outside that block, a second block or an
    unterminated one is a failure, so no card of the file goes unread."""
    cards = []
    for ln in text.splitlines():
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
    if len(heads) != 1 or len(ends) != 1 or words[heads[0]][1:2] != [name]:
        fail(f"{name}.spice: expected exactly one .subckt {name} ... .ends")
        return [], []
    head, end = heads[0], ends[0]
    stray = cards[:head] + cards[end + 1:]
    if stray:
        fail(f"{name}.spice: cards outside .subckt {name}: {[c[:80] for c in stray[:3]]}")
    return cards[head].split()[2:], cards[head + 1:end]


def fields(line: str) -> list[str]:
    """Split a SPICE card on whitespace outside quotes (the area expressions carry spaces)."""
    return re.findall(r"\S*?'[^']*'|\S+", line)


def spec_numbers():
    """Rows, columns, bits per word and words per row, read from the organization record."""
    org = (SPEC / "compact-macro-decision.md").read_text()
    got = {}
    # Section 2.1's own statements of the four counts.
    for key, pattern in (
        ("rows", r"\*\*Row\.\*\* 176 cells: eight words side by side\. There are (\d+)\."),
        ("columns", r"\*\*Bit line\.\*\* The `BL` of one column: 64 cells, one per row\. There are (\d+)\."),
        ("bits", r"\*\*Word\.\*\* (\d+) cells, one per bit, read together\."),
        ("words", r"over the word's 22 cells and no others\. There are (\d+) of each\."),
    ):
        m = re.search(pattern, org)
        if not m:
            fail(f"spec/compact-macro-decision.md: could not read {key} (pattern {pattern})")
            return None
        got[key] = int(m.group(1))
    return got


def spec_sizes():
    """The cell's two sizes as the bias record states them, read from the record text."""
    bias = (SPEC / "compact-macro-bias-decision.md").read_text()
    cap = re.search(r"`cap_nmos_03v3` W/L = (\d+)/(\d+(?:\.\d+)?) µm", bias)
    acc = re.search(r"is (\d+)/(\d+(?:\.\d+)?) µm total, two (\d+) µm fingers", bias)
    if not cap or not acc:
        fail("spec/compact-macro-bias-decision.md: could not read the cell's sizes (section 2)")
        return None
    width, fingers = int(acc.group(1)), int(acc.group(3))
    if width != 2 * fingers:
        fail(f"bias record: {width} µm total is not two {fingers} µm fingers")
    return {"cap": {"c_width": f"{cap.group(1)}.0u", "c_length": f"{float(cap.group(2)):.2f}u"},
            "acc": {"L": f"{float(acc.group(2)):.2f}u", "W": f"{width}u", "nf": "2"}}


def devices(body):
    """Every card of a subcircuit body: each `X` card (either case) classified by the model or
    subcircuit it names, and every other card kept as "other", which each level rejects."""
    found = defaultdict(list)
    for ln in body:
        f = fields(ln)
        if not f[0].lower().startswith("x"):
            found["other"].append(ln)
        else:
            model = next((t for t in f[1:] if t.lower().startswith(("nfet_", "pfet_", "cap_"))), None)
            if model is None:
                model = [t for t in f[1:] if "=" not in t][-1:]
                model = model[0] if model else f[0]
            found[model.lower()].append(f)
    return found


def check_cell(sizes):
    ports, body = subckt(read(CELL), CELL)
    if ports != ["BL", "WL", "PL", "VB"]:
        fail(f"{CELL}: ports {ports} != ['BL', 'WL', 'PL', 'VB']")
    found = devices(body)
    if found["other"]:
        fail(f"{CELL}: cards that are neither devices nor calls: {found['other'][:2]}")
    unexpected = sorted(k for k in found if k not in ("nfet_10v0_asym", "cap_nmos_03v3", "other"))
    if unexpected:
        fail(f"{CELL}: device cards on models the bias record does not name: {unexpected}")
    mos, caps = found["nfet_10v0_asym"], found["cap_nmos_03v3"]
    if len(mos) != 1 or len(caps) != 1:
        fail(f"{CELL}: expected one access device and one capacitor, found {len(mos)} and {len(caps)}")
        return
    m, c = mos[0], caps[0]
    # XM1 CN WL BL VB nfet_10v0_asym L=... W=... nf=... ... m=1
    if m[:6] != ["XM1", "CN", "WL", "BL", "VB", "nfet_10v0_asym"]:
        fail(f"{CELL}: access card {m[:6]} != drain CN, gate WL, sources BL, bulk VB on nfet_10v0_asym")
    kv = dict(f.split("=", 1) for f in m[6:] if "=" in f)
    expected = dict(sizes["acc"], m="1")
    if {k: kv.get(k) for k in expected} != expected:
        fail(f"{CELL}: access size {kv} != {expected} (the bias record's 8/0.6 um in two fingers)")
    if c[:4] != ["XC1", "CN", "PL", "cap_nmos_03v3"]:
        fail(f"{CELL}: capacitor card {c[:4]} != gate CN, plate PL on cap_nmos_03v3")
    kv = dict(f.split("=", 1) for f in c[4:] if "=" in f)
    expected = dict(sizes["cap"], m="1")
    if {k: kv.get(k) for k in expected} != expected:
        fail(f"{CELL}: capacitor size {kv} != {expected} (the bias record's 1/0.28 um)")
    return m, c


def check_word(bits: int):
    ports, body = subckt(read(WORD), WORD)
    expected_ports = [f"B{b}" for b in range(bits)] + ["WL", "PL", "VB"]
    if ports != expected_ports:
        fail(f"{WORD}: ports {ports} != {expected_ports}")
    found = devices(body)
    calls = found.get(CELL, [])
    others = {k: len(v) for k, v in found.items() if k != CELL}
    if len(calls) != bits or others:
        fail(f"{WORD}: expected {bits} {CELL} instances and nothing else, found {len(calls)} and {others}")
        return
    for bit, c in enumerate(calls):
        if c[:5] != [f"Xc_{bit}", f"B{bit}", "WL", "PL", "VB"] or c[5:] != [CELL]:
            fail(f"{WORD}: instance {bit} is {c}, expected B{bit} WL PL VB {CELL}")


def elaborate(rows: int, columns: int, bits: int):
    """Flatten the array: one (cell, row, col) per word instance, each with its four nets."""
    groups = columns // bits
    ports, body = subckt(read(ARRAY), ARRAY)
    wl_ports = [f"WL_{r}_{g}" for r in range(rows) for g in range(groups)]
    pl_ports = [f"PL_{r}_{g}" for r in range(rows) for g in range(groups)]
    bl_ports = [f"BL_{c}" for c in range(columns)]
    if ports != [p for pair in zip(wl_ports, pl_ports) for p in pair] + bl_ports + ["VB"]:
        fail(f"{ARRAY}: ports are not the {len(wl_ports)} WL, {len(pl_ports)} PL, {len(bl_ports)} BL and VB "
             f"in record order (found {len(ports)} ports)")
    found = devices(body)
    others = [f[:80] if isinstance(f, str) else " ".join(f)[:80]
              for kind, cards in found.items() if kind != WORD for f in cards]
    if others:
        fail(f"{ARRAY}: cards that are not {WORD} instances: {others[:3]}")
    calls = {}
    for c in found.get(WORD, []):
        if c[0].lower() in {n.lower() for n in calls}:
            fail(f"{ARRAY}: instance name {c[0]} is used twice")
        calls[c[0]] = c[1:]
    sites = []
    seen_words = set()
    for r in range(rows):
        for g in range(groups):
            name = f"Xw_{r}_{g}"
            if name not in calls:
                fail(f"{ARRAY}: no instance {name}")
                continue
            c = calls[name]
            want = [f"BL_{bits * g + b}" for b in range(bits)] + [f"WL_{r}_{g}", f"PL_{r}_{g}", "VB"]
            if c != want + [WORD]:
                fail(f"{ARRAY}: {name} is {c}, expected {want + [WORD]}")
                continue
            seen_words.add(name)
            for b in range(bits):
                sites.append((r, bits * g + b, f"WL_{r}_{g}", f"PL_{r}_{g}", f"BL_{bits * g + b}"))
    for name in calls:
        if name not in seen_words:
            fail(f"{ARRAY}: instance {name} is not a word of the organization")
    return sites


def main() -> int:
    numbers = spec_numbers()
    if numbers is None:
        return report()
    rows, columns, bits, words = numbers["rows"], numbers["columns"], numbers["bits"], numbers["words"]
    if rows * columns != words * bits:
        fail(f"organization record: {rows} x {columns} != {words} x {bits}")
    if columns % bits or columns // bits != 8:
        fail(f"organization record: {columns} columns are not eight words of {bits}")
    sizes = spec_sizes()
    if sizes is None:
        return report()
    check_cell(sizes)
    check_word(bits)
    sites = elaborate(rows, columns, bits)

    cells = len(sites)
    if cells != rows * columns:
        fail(f"{ARRAY}: {cells} cells, expected {rows * columns}")
    wl = defaultdict(set)
    pl = defaultdict(set)
    bl = defaultdict(set)
    for r, c, w, p, b in sites:
        wl[w].add((r, c))
        pl[p].add((r, c))
        bl[b].add((r, c))
    if len(wl) != words or len(pl) != words:
        fail(f"{ARRAY}: {len(wl)} WL and {len(pl)} PL nets, expected {words} each")
    if len(bl) != columns:
        fail(f"{ARRAY}: {len(bl)} BL nets, expected {columns}")
    for name, nets, size in (("WL", wl, bits), ("PL", pl, bits), ("BL", bl, rows)):
        bad = {k: len(v) for k, v in nets.items() if len(v) != size}
        if bad:
            fail(f"{ARRAY}: {name} nets not carrying {size} cells: {dict(list(bad.items())[:5])}")
    for r in range(rows):
        for g in range(columns // bits):
            w, p = f"WL_{r}_{g}", f"PL_{r}_{g}"
            if wl.get(w) != pl.get(p):
                fail(f"{ARRAY}: word ({r}, {g}): cells on {w} and on {p} differ")
            if wl.get(w) and {c for _, c in wl[w]} != set(range(bits * g, bits * g + bits)):
                fail(f"{ARRAY}: word ({r}, {g}) is not on columns {bits * g}..{bits * g + bits - 1}")
    if not failures:
        acc, cap = sizes["acc"], sizes["cap"]
        um = lambda tok: tok.rstrip("u").rstrip("0").rstrip(".") if "." in tok else tok.rstrip("u")
        print(f"ok: {ARRAY}: {cells} capacitors and {cells} nfet_10v0_asym access devices "
              f"({um(acc['W'])}/{um(acc['L'])} um, {acc['nf']} fingers, drain at CN, gate WL, sources BL, bulk VB) "
              f"on {words} WL, {words} PL and {columns} BL nets; {bits} cells per word, {rows} per bit line; "
              f"capacitor cap_nmos_03v3 {um(cap['c_width'])}/{um(cap['c_length'])} um, gate at CN")
    return report()


def report() -> int:
    if failures:
        for f in failures:
            print(f"FAIL: {f}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
