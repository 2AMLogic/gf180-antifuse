#!/usr/bin/env python3
"""Format check for measurements/ records (spec/measurement-matrix.md).

Fails on any record that pools replicates across candidate regions or split
axes, and on malformed / inconsistent records. Stdlib only.

Two further quantities follow PROPOSED sections and have one row per pulse or
per instance instead of a success fraction: `time_to_breakdown`
(spec/run3-bench-plan.md section 14) and `tddb`
(spec/tddb-weibull-plan-proposed.md section 2). The two sections define
different `censor` values; each quantity is checked against its own section.
Checking a proposed format ratifies nothing.

Usage:
    scripts/check_measurements.py [--base REF] [PATH ...]

PATH may be record files or directories (default: measurements/records).
--base REF additionally enforces the append-only rule: any file under the
checked directories that exists at REF must be unchanged (not modified,
renamed or deleted) in the working tree / HEAD.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

N = 32  # spec/split-axis-plan.md (ratified working target)
REGIONS = {"I": "1", "II": "2", "III": "3"}  # region -> candidate
GEOMETRY = {"min", "2x"}
SIZING = {"min", "2x"}
EXPECTED = {"programmed", "unprogrammed"}
POOL_WORDS = {"all", "any", "pooled", "pool", "aggregate", "aggregated",
              "mixed", "avg", "average", "mean", "total", "both", "n/a", "na",
              "none", "*", ""}
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
PLACEHOLDER_RE = re.compile(r"<[^<>\n]*>")

# quantity -> (tag fields: header name -> table column, outcomes,
#              success outcome(s) counted in k, excluded outcomes)
COMMON_TAGS = {
    "Region": "region",
    "Candidate": "candidate",
    "Capacitor geometry": "geometry",
    "Access sizing": "sizing",
    "Pulse condition": "pulse_condition",
}
QUANTITIES = {
    "yield": {
        "tags": dict(COMMON_TAGS),
        "success": {"programmed"},
        "fail": {"not_programmed"},
        "excluded": {"excluded_preread_high", "excluded_protocol_error"},
    },
    "read_margin": {
        "tags": {**COMMON_TAGS, "Read condition": "read_condition",
                 "Expected state": "expected"},
        "success": {"read_agree"},
        "fail": {"read_flip"},
        "excluded": {"excluded_protocol_error"},
    },
    "retention": {
        "tags": {**COMMON_TAGS, "Stress point": "stress_point",
                 "Expected state": "expected"},
        "success": {"retained"},
        "fail": {"lost"},
        "excluded": {"excluded_protocol_error",
                     "excluded_pre_stress_mismatch"},
    },
}
REQUIRED_COMMON = ["Record ID", "Quantity", "Claim", "Die", "Temperature",
                   "VPP", "PULSE_WIDTH code", "Replicate count",
                   "CI method", "Counts", "Fraction", "CI",
                   "Supersedes", "Timestamp / author"]

FIELD_RE = re.compile(r"^- \*\*(?P<k>[^*]+)\*\*:\s*(?P<v>.*?)\s*$")


def parse(text: str):
    fields: dict[str, str] = {}
    rows: list[list[str]] = []
    header: list[str] | None = None
    in_table = False
    for line in text.splitlines():
        m = FIELD_RE.match(line)
        if m and not in_table:
            fields[m["k"].strip()] = m["v"].strip().strip("`").strip()
            continue
        if line.startswith(("## Per-cell outcomes", "## Per-pulse rows")):
            in_table = True
            continue
        if in_table and line.startswith("|"):
            cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-{3,}:?", c) for c in cells):
                continue
            if header is None:
                header = [c.lower() for c in cells]
            else:
                rows.append(cells)
    return fields, header, rows


# --- breakdown records (PROPOSED formats) ---------------------------------

TDDB_CENSOR = {"exact", "right", "left_at_first_pulse", "settling"}
TDDB_FIELDS = ["Record ID", "Quantity", "Claim", "Region", "Candidate",
               "Capacitor geometry", "Access sizing", "Die", "stress_V",
               "temp", "Read threshold", "N_max", "Replicate count", "Counts",
               "Supersedes", "Timestamp / author"]
TDDB_TAG_COLS = {"region": "Region", "candidate": "Candidate",
                 "geometry": "Capacitor geometry", "sizing": "Access sizing"}
TDDB_COLS = ["row", "col", *TDDB_TAG_COLS, "stress_v", "width_code",
             "read_every_k", "pulses_to_bd", "censor", "reads_n", "temp",
             "compliance", "r_post"]

DEMO_N = 3  # nine-bit demo (spec/run3-demo-variant.md)
TTB_CELLS = {"Gmin", "G2x"}
# `no_class`: a reset, incomplete capture or detector fault (section 14).
TTB_CENSOR = {"exact", "first_cycle", "ambiguous_first", "right", "no_class"}
TTB_FIELDS = ["Record ID", "Quantity", "Claim", "Die", "Measurement cell",
              "VPP", "VPP source settings", "temp", "f_clk",
              "ttb_end_on_detect", "width_code", "detect_source",
              "Detector qualification", "Sampling qualification",
              "stress_onset", "Pulse count", "Instance count", "Counts",
              "Excluded from fits", "Supersedes", "Timestamp / author"]
TTB_COLS = ["row", "col", "pulse", "cell", "vpp", "width_code",
            "pulse_status", "capture_status", "spi_raw", "ttb_status",
            "ttb_time", "pre_pulse_det", "pre_pulse_intact",
            "pre_pulse_evidence", "censor", "detector_bin", "t_bd",
            "t_bd_basis", "t_bd_evidence", "exclusion_reason",
            "delivered_cycles", "delivered_source", "read_every_k",
            "rdata_bit", "other_reads", "reads_n", "r_post",
            "row_bias_history", "column_bias_history"]
# Values that cite nothing.
NO_EVIDENCE = {"", "none", "n/a", "na", "unknown", "spi", "spi_only",
               "unverified", "unverified_intact"}

NUM = r"\d+(?:\.\d+)?"
VOLT_RE = re.compile(rf"({NUM})\s*V")
TEMP_RE = re.compile(rf"-?{NUM}\s*(?:C|degC|°C|K)")
FCLK_RE = re.compile(rf"{NUM}\s*(?:Hz|kHz|MHz)")
QUALIFIED_RE = re.compile(r"unqualified|qualified:\s*\S.*")
T_UNIT = r"(?:ns|us|µs|ms|s)"
INTERVAL_RE = re.compile(rf"\[\s*({NUM})\s*,\s*({NUM})\s*\]\s*{T_UNIT}")
LOWER_RE = re.compile(rf">=\s*{NUM}\s*{T_UNIT}")
SPAN_RE = re.compile(r"multi_pulse:(\d+)-(\d+)")
ENDS_RE = re.compile(r"intact=([^;]*);\s*rupture=(.*)")


def _int(v: str, lo: int = 0, hi: int | None = None) -> int | None:
    if not re.fullmatch(r"[0-9]+", v):
        return None
    n = int(v)
    return n if n >= lo and (hi is None or n <= hi) else None


def _parse_counts(v: str) -> dict[str, int] | None:
    out: dict[str, int] = {}
    for part in v.split(","):
        m = re.fullmatch(r"\s*([a-z_]+)\s*=\s*(\d+)\s*", part)
        if not m or m[1] in out:
            return None
        out[m[1]] = int(m[2])
    return out


def _check_counts(fields: dict[str, str], rows: list[dict[str, str]],
                  allowed: set[str]) -> list[str]:
    declared = _parse_counts(fields["Counts"])
    if declared is None:
        return [f"Counts must look like 'censor=int, ...', got '{fields['Counts']}'"]
    actual = {c: sum(r["censor"] == c for r in rows) for c in allowed}
    actual = {c: n for c, n in actual.items() if n}
    if {c: n for c, n in declared.items() if n} != actual:
        return [f"declared Counts {declared} != recomputed {actual}"]
    return []


def _required(text: str, fields: dict[str, str], names: list[str]) -> list[str]:
    errs = [f"missing required field '{k}'" for k in names if not fields.get(k)]
    head = re.split(r"(?m)^## Per-", text)[0]
    keys = [m["k"].strip() for m in map(FIELD_RE.match, head.splitlines()) if m]
    errs += [f"field '{k}' given more than once; a record holds one value"
             for k in sorted(set(keys)) if keys.count(k) > 1]
    return errs


def _rows(header: list[str] | None, rows: list[list[str]], cols: list[str],
          size: int) -> tuple[list[tuple[str, dict[str, str]]], list[str]]:
    """Table rows as (label, column dict), with shape and site checked."""
    if header != cols:
        return [], [f"table columns must be exactly {cols}, got {header}"]
    if not rows:
        return [], ["table has no rows"]
    out, errs = [], []
    for i, r in enumerate(rows, 1):
        if len(r) != len(cols) or not all(r):
            errs.append(f"table row {i}: expected {len(cols)} non-empty cells")
            continue
        d = dict(zip(cols, r))
        if _int(d["row"], 0, size - 1) is None or _int(d["col"], 0, size - 1) is None:
            errs.append(f"table row {i}: row/col must be integers in 0..{size - 1}")
        out.append((f"table row {i}", d))
    return out, errs


def check_tddb(text, fields, header, rows) -> list[str]:
    errs = _required(text, fields, TDDB_FIELDS)
    if errs:
        return errs
    region = fields["Region"]
    if region not in REGIONS:
        return [f"Region must be exactly one of {sorted(REGIONS)}, got '{region}'"]
    if fields["Candidate"] != REGIONS[region]:
        errs.append(f"Candidate {fields['Candidate']} does not match Region {region}")
    if fields["Capacitor geometry"] not in GEOMETRY:
        errs.append(f"Capacitor geometry must be one of {sorted(GEOMETRY)}")
    if fields["Access sizing"] not in SIZING:
        errs.append(f"Access sizing must be one of {sorted(SIZING)}")
    if not re.fullmatch(NUM, fields["stress_V"]):
        errs.append("stress_V must be one number (volts); one stress voltage per record")
    if not TEMP_RE.fullmatch(fields["temp"]):
        errs.append("temp must be one temperature with unit")
    n_max = _int(fields["N_max"], 1)
    if n_max is None:
        errs.append("N_max must be a positive integer")
    table, row_errs = _rows(header, rows, TDDB_COLS, N)
    errs += row_errs
    if errs:
        return errs

    seen: set[tuple[int, int]] = set()
    for at, d in table:
        site = (int(d["row"]), int(d["col"]))
        if site in seen:
            errs.append(f"{at}: duplicate cell {site}")
        seen.add(site)
        for col, k in [*TDDB_TAG_COLS.items(), ("stress_v", "stress_V"),
                       ("temp", "temp")]:
            if d[col] != fields[k]:
                errs.append(f"{at}: {col}='{d[col]}' differs from record "
                            f"{k}='{fields[k]}' -- rows pooled")
        for col, lo in (("width_code", 1), ("read_every_k", 1), ("reads_n", 0)):
            if _int(d[col], lo) is None:
                errs.append(f"{at}: {col} must be an integer >= {lo}")
        censor = d["censor"]
        if censor not in TDDB_CENSOR:
            errs.append(f"{at}: censor '{censor}' not in {sorted(TDDB_CENSOR)}")
        lo = 0 if censor == "settling" else 1
        pulses = _int(d["pulses_to_bd"], lo, n_max)
        if pulses is None:
            errs.append(f"{at}: pulses_to_bd must be an integer in {lo}..N_max")
        elif censor == "right" and pulses != n_max:
            errs.append(f"{at}: a right-censored row carries N_max={n_max}")
        if d["r_post"] != "n/a_onebit":
            errs.append(f"{at}: r_post must be n/a_onebit for the array")
    if errs:
        return errs

    if _int(fields["Replicate count"], 1) != len(table):
        errs.append(f"Replicate count {fields['Replicate count']} != {len(table)} rows")
    return errs + _check_counts(fields, [d for _, d in table], TDDB_CENSOR)


def _ttb_class(at, d, width: int) -> list[str]:
    """censor against ttb_status, ttb_time and the pre-pulse observation."""
    censor = d["censor"]
    if censor not in TTB_CENSOR:
        return [f"{at}: censor '{censor}' not in {sorted(TTB_CENSOR)}"]
    normal = d["pulse_status"] == "completed" and d["capture_status"] == "ok"
    raw = d["ttb_status"]
    if not re.fullmatch(r"0x0[0-7]|n/a", raw):
        return [f"{at}: ttb_status must be the byte as read (0x00..0x07) or n/a"]
    t = _int(d["ttb_time"], 0, 65535)
    if t is None and d["ttb_time"] != "n/a":
        return [f"{at}: ttb_time must be a 16-bit count or n/a"]
    if not normal:
        if censor != "no_class":
            return [f"{at}: a reset, incomplete capture or detector fault "
                    "carries no detector class (censor no_class)"]
        return []
    if raw == "n/a" or t is None:
        return [f"{at}: a completed capture needs ttb_status and ttb_time"]
    det, cens, first = (bool(int(raw, 16) & bit) for bit in (1, 2, 4))
    if det == cens or (first and not det):
        return [f"{at}: ttb_status {raw} is not a result (one of DET or CENS; "
                "FIRST only with DET)"]
    expect = ({"right"} if cens else
              {"first_cycle", "ambiguous_first"} if first else {"exact"})
    errs = []
    if censor not in expect:
        errs.append(f"{at}: censor '{censor}' contradicts ttb_status {raw} "
                    f"(expects {' or '.join(sorted(expect))})")
    if det and first != (t == 0):
        errs.append(f"{at}: FIRST is set exactly when ttb_time = 0")
    if det and t >= width:
        errs.append(f"{at}: DET ttb_time {t} must be below width_code {width}")
    if cens and t != width:
        errs.append(f"{at}: CENS ttb_time {t} must equal width_code {width}")
    low = d["pre_pulse_det"] == "settled_low"
    if censor == "first_cycle" and not (
            low and d["pre_pulse_evidence"].lower() not in NO_EVIDENCE):
        errs.append(f"{at}: first_cycle needs a qualified settled-low pre-pulse "
                    "detector observation; otherwise it is ambiguous_first")
    if censor == "ambiguous_first" and low:
        errs.append(f"{at}: ambiguous_first contradicts pre_pulse_det settled_low")
    return errs


def _ttb_delivered(at, d, width: int, end_on_detect: bool) -> list[str]:
    value, source = d["delivered_cycles"], d["delivered_source"]
    if source not in {"derived", "prog_en_trace", "none"}:
        return [f"{at}: delivered_source must be derived, prog_en_trace or none"]
    if d["pulse_status"] != "completed":
        expect = None
    elif not end_on_detect or d["censor"] == "right":
        expect = width
    elif d["censor"] != "no_class":
        expect = min(width, int(d["ttb_time"]) + 3)
    elif source == "prog_en_trace" and _int(value, 1, width) is not None:
        return []  # end-on-detect with no class: only a trace can say
    else:
        expect = None
    want = "indeterminate" if expect is None else str(expect)
    if value != want:
        return [f"{at}: delivered_cycles '{value}' != {want}"]
    if (source == "none") != (expect is None):
        return [f"{at}: delivered_source '{source}' does not identify the "
                f"source of delivered_cycles '{value}'"]
    return []


def _ttb_t_bd(at, d, qualified: bool) -> list[str]:
    value, basis, reason = d["t_bd"], d["t_bd_basis"], d["exclusion_reason"]
    if value == "unavailable":
        errs = []
        if basis != "none":
            errs.append(f"{at}: t_bd_basis must be none when t_bd is unavailable")
        if reason.lower() in {"none", "n/a", "na"}:
            errs.append(f"{at}: an unavailable t_bd needs an exclusion_reason")
        return errs
    errs = []
    if not qualified:
        errs.append(f"{at}: t_bd must be unavailable while the detector or "
                    "sampling is unqualified")
    if reason != "none":
        errs.append(f"{at}: exclusion_reason must be none when t_bd is reported")
    interval = INTERVAL_RE.fullmatch(value)
    if interval and float(interval[1]) > float(interval[2]):
        errs.append(f"{at}: t_bd interval is reversed")
    if not interval and not LOWER_RE.fullmatch(value):
        errs.append(f"{at}: t_bd must be unavailable, '[lo, hi] unit' or '>= x unit'")
    span = SPAN_RE.fullmatch(basis)
    if span:
        a, b = int(span[1]), int(span[2])
        if not (1 <= a < b == int(d["pulse"])):
            errs.append(f"{at}: {basis} must span several pulses ending at this row")
        ends = ENDS_RE.fullmatch(d["t_bd_evidence"])
        if not ends or any(e.strip().lower() in NO_EVIDENCE for e in ends.groups()):
            errs.append(f"{at}: a cross-pulse bound needs t_bd_evidence "
                        "'intact=<citation>; rupture=<citation>'")
    elif basis == "single_pulse":
        if d["pre_pulse_intact"] != "intact":
            errs.append(f"{at}: single-pulse t_bd needs a qualified intact-at-launch "
                        "state; t_bd is unavailable")
        if d["censor"] in {"ambiguous_first", "no_class"}:
            errs.append(f"{at}: {d['censor']} gives no single-pulse t_bd")
        elif d["censor"] == "right" and interval:
            errs.append(f"{at}: a right-censored pulse gives only a lower bound")
        elif d["censor"] in {"exact", "first_cycle"} and not interval:
            errs.append(f"{at}: a detected pulse gives an interval")
        if d["t_bd_evidence"].lower() in NO_EVIDENCE:
            errs.append(f"{at}: t_bd needs its origin and basis in t_bd_evidence")
    else:
        errs.append(f"{at}: t_bd_basis must be single_pulse or multi_pulse:a-b")
    return errs


def check_ttb(text, fields, header, rows) -> list[str]:
    errs = _required(text, fields, TTB_FIELDS)
    if errs:
        return errs
    cell = fields["Measurement cell"]
    if cell not in TTB_CELLS:
        errs.append(f"Measurement cell must be exactly one of {sorted(TTB_CELLS)}")
    vpp = VOLT_RE.fullmatch(fields["VPP"])
    if not vpp:
        errs.append("VPP must be one voltage in V; one stress voltage per record")
    if not TEMP_RE.fullmatch(fields["temp"]):
        errs.append("temp must be one temperature with unit")
    if not FCLK_RE.fullmatch(fields["f_clk"]):
        errs.append("f_clk must be one frequency with unit")
    if fields["ttb_end_on_detect"] not in {"0", "1"}:
        errs.append("ttb_end_on_detect must be 0 or 1")
    width = _int(fields["width_code"], 1, 65535)
    if width is None:
        errs.append("width_code must be one integer in 1..65535")
    for k in ("Detector qualification", "Sampling qualification"):
        if not QUALIFIED_RE.fullmatch(fields[k]):
            errs.append(f"{k} must be 'unqualified' or 'qualified: <citation>'")
    table, row_errs = _rows(header, rows, TTB_COLS, DEMO_N)
    errs += row_errs
    if errs:
        return errs

    qualified = all(fields[k] != "unqualified" for k in
                    ("Detector qualification", "Sampling qualification"))
    enums = {"pulse_status": {"completed", "reset", "abort"},
             "capture_status": {"ok", "incomplete", "detector_fault"},
             "pre_pulse_det": {"settled_low", "high", "unknown"},
             "pre_pulse_intact": {"intact", "unverified_intact"},
             "rdata_bit": {"0", "1", "unsampled"}}
    # site -> (last pulse, cumulative reads, read_every_k)
    seen: dict[tuple[int, int], tuple[int, int, int]] = {}
    for at, d in table:
        bad = [f"{at}: {col} '{d[col]}' not in {sorted(ok)}"
               for col, ok in enums.items() if d[col] not in ok]
        pulse, k = _int(d["pulse"], 1), _int(d["read_every_k"], 1)
        other, reads = _int(d["other_reads"]), _int(d["reads_n"])
        if None in (pulse, k, other, reads):
            bad.append(f"{at}: pulse and read_every_k must be integers >= 1, "
                       "other_reads and reads_n integers >= 0")
        if bad:
            errs += bad
            continue
        if d["cell"] != cell:
            errs.append(f"{at}: cell='{d['cell']}' differs from record "
                        f"Measurement cell='{cell}' -- rows pooled")
        v = VOLT_RE.fullmatch(d["vpp"])
        if not v or float(v[1]) != float(vpp[1]):
            errs.append(f"{at}: vpp='{d['vpp']}' differs from record VPP="
                        f"'{fields['VPP']}' -- one stress voltage per record")
        if _int(d["width_code"]) != width:
            errs.append(f"{at}: width_code differs from the record's {width}")

        site = (int(d["row"]), int(d["col"]))
        last, total, k0 = seen.get(site, (0, 0, k))
        if pulse != last + 1:
            errs.append(f"{at}: site {site} pulse {pulse} follows {last}; every "
                        "attempted pulse is listed, in order from 1")
        if k != k0:
            errs.append(f"{at}: read_every_k changed within site {site}")
        sampled = d["rdata_bit"] != "unsampled"
        if sampled and pulse % k:
            errs.append(f"{at}: rdata_bit must be unsampled between reads (k={k})")
        total += other + sampled
        if reads != total:
            errs.append(f"{at}: reads_n {reads} != {total} reads made")
        seen[site] = (pulse, total, k0)

        class_errs = _ttb_class(at, d, width)
        errs += class_errs
        if not class_errs:
            errs += _ttb_delivered(at, d, width, fields["ttb_end_on_detect"] == "1")
        errs += _ttb_t_bd(at, d, qualified)
    if errs:
        return errs

    dicts = [d for _, d in table]
    for k, n in (("Pulse count", len(dicts)), ("Instance count", len(seen)),
                 ("Excluded from fits",
                  sum(d["t_bd"] == "unavailable" for d in dicts))):
        if _int(fields[k]) != n:
            errs.append(f"{k} {fields[k]} != {n} recomputed from the rows")
    return errs + _check_counts(fields, dicts, TTB_CENSOR)


BREAKDOWN = {"time_to_breakdown": check_ttb, "tddb": check_tddb}


def check_text(text: str) -> list[str]:
    errs: list[str] = []
    fields, header, rows = parse(text)

    for k, v in fields.items():
        if PLACEHOLDER_RE.search(v):
            errs.append(f"unfilled placeholder in '{k}': {v}")
    for r in rows:
        if any(PLACEHOLDER_RE.search(c) for c in r):
            errs.append(f"unfilled placeholder in table row: {r}")
    if errs:
        return errs

    q = fields.get("Quantity", "")
    if q in BREAKDOWN:
        return BREAKDOWN[q](text, fields, header, rows)
    if q not in QUANTITIES:
        return [f"Quantity must be one of {sorted([*QUANTITIES, *BREAKDOWN])}, "
                f"got '{q}'"]
    spec = QUANTITIES[q]
    tags: dict[str, str] = spec["tags"]

    for k in REQUIRED_COMMON + list(tags):
        if not fields.get(k):
            errs.append(f"missing required field '{k}'")
    if errs:
        return errs

    # --- header tags: single value each, never a pooled/aggregated value ---
    for k in tags:
        v = fields[k]
        if v.lower() in POOL_WORDS or not ID_RE.match(v):
            errs.append(f"'{k}' = '{v}' looks pooled / multi-valued; a record "
                        "covers exactly one value per split axis")
    region = fields["Region"]
    if region not in REGIONS:
        errs.append(f"Region must be exactly one of {sorted(REGIONS)}, got '{region}'")
    elif fields["Candidate"] != REGIONS[region]:
        errs.append(f"Candidate {fields['Candidate']} does not match Region "
                    f"{region} (expects {REGIONS[region]})")
    if fields["Capacitor geometry"] not in GEOMETRY:
        errs.append(f"Capacitor geometry must be one of {sorted(GEOMETRY)}")
    if fields["Access sizing"] not in SIZING:
        errs.append(f"Access sizing must be one of {sorted(SIZING)}")
    if "Expected state" in tags and fields["Expected state"] not in EXPECTED:
        errs.append(f"Expected state must be one of {sorted(EXPECTED)}")
    if errs:
        return errs

    # --- table ---
    need_cols = ["row", "col", *tags.values(), "outcome"]
    if header is None:
        return ["missing '## Per-cell outcomes' table"]
    if header != need_cols:
        return [f"table columns must be exactly {need_cols}, got {header}"]
    allowed = spec["success"] | spec["fail"] | spec["excluded"]
    seen: set[tuple[int, int]] = set()
    counts = {o: 0 for o in allowed}
    for i, r in enumerate(rows, 1):
        if len(r) != len(header):
            errs.append(f"table row {i}: expected {len(header)} cells, got {len(r)}")
            continue
        d = dict(zip(header, r))
        try:
            rc = (int(d["row"]), int(d["col"]))
        except ValueError:
            errs.append(f"table row {i}: row/col must be integers")
            continue
        if not (0 <= rc[0] < N and 0 <= rc[1] < N):
            errs.append(f"table row {i}: row/col {rc} outside 0..{N - 1}")
        if rc in seen:
            errs.append(f"table row {i}: duplicate cell {rc}")
        seen.add(rc)
        for k, col in tags.items():
            if d[col] != fields[k]:
                errs.append(f"table row {i} (cell {rc}): {col}='{d[col]}' differs "
                            f"from record {k}='{fields[k]}' -- rows pooled "
                            "across splits")
        if d["outcome"] not in allowed:
            errs.append(f"table row {i}: outcome '{d['outcome']}' not in {sorted(allowed)}")
        else:
            counts[d["outcome"]] += 1
    if errs:
        return errs

    # --- replicate count and declared counts ---
    try:
        n = int(fields["Replicate count"])
    except ValueError:
        return ["Replicate count must be an integer"]
    if n != len(rows):
        errs.append(f"Replicate count {n} != {len(rows)} per-cell rows")
    if n < 1:
        errs.append("Replicate count must be >= 1")
    declared = _parse_counts(fields["Counts"])
    if declared is None:
        return errs + [f"Counts must look like 'outcome=int, ...', got '{fields['Counts']}'"]
    actual = {o: c for o, c in counts.items() if c}
    if {o: c for o, c in declared.items() if c} != actual:
        errs.append(f"declared Counts {declared} != recomputed {actual}")

    k = sum(counts[o] for o in spec["success"])
    n_eff = k + sum(counts[o] for o in spec["fail"])
    m = re.fullmatch(r"(\d+)\s*/\s*(\d+)", fields["Fraction"])
    if not m:
        errs.append("Fraction must be 'k/n_eff'")
    elif (int(m[1]), int(m[2])) != (k, n_eff):
        errs.append(f"Fraction {fields['Fraction']} != recomputed {k}/{n_eff}")
    m = re.fullmatch(r"\[\s*([0-9.]+)\s*,\s*([0-9.]+)\s*\]", fields["CI"])
    if n_eff == 0:
        if fields["CI"].lower() != "undefined":
            errs.append("CI must be 'undefined' when n_eff = 0")
    elif not m:
        errs.append("CI must be '[lo, hi]'")
    else:
        lo, hi = float(m[1]), float(m[2])
        if not (0 <= lo <= k / n_eff <= hi <= 1):
            errs.append(f"CI [{lo}, {hi}] must satisfy 0 <= lo <= {k}/{n_eff} <= hi <= 1")
    return errs


def collect(paths: list[Path]) -> list[Path]:
    out: list[Path] = []
    for p in paths:
        out += sorted(p.glob("*.md")) if p.is_dir() else [p]
    return [f for f in out if f.name.upper() != "README.MD"]


def check_append_only(base: str, paths: list[Path]) -> list[str]:
    errs: list[str] = []
    dirs = [str(p) for p in paths]
    res = subprocess.run(
        ["git", "diff", "--name-status", "-M", base, "--", *dirs],
        capture_output=True, text=True)
    if res.returncode != 0:
        return [f"git diff against {base} failed: {res.stderr.strip()}"]
    for line in res.stdout.splitlines():
        status, *names = line.split("\t")
        if status[0] != "A":
            errs.append(f"append-only violation ({status}): {' -> '.join(names)}")
    return errs


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("paths", nargs="*", type=Path,
                    default=[Path("measurements/records")])
    ap.add_argument("--base", help="git ref for the append-only check")
    a = ap.parse_args(argv)
    bad = 0
    for f in collect([p for p in a.paths if p.exists()]):
        for e in check_text(f.read_text()):
            print(f"{f}: {e}")
            bad += 1
    if a.base:
        for e in check_append_only(a.base, [p for p in a.paths if p.is_dir()] or a.paths):
            print(e)
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
