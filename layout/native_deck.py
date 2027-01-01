"""Shared helpers for the scripts that run the GF180 native decks and keep their evidence.

layout/array_32x32/replay.py, both native_lvs.py runners and the guard-spacing
sweep (sweep.py, mechanism.py, check.py) each carried a private copy of these
until issue #663: ``read_xref`` decides ``strict_match`` for both native-LVS
control sets, ``scrub`` keeps the host's PDK root out of the committed records,
and ``digest``, ``run`` and the gzip-JSON pair serve the records themselves.
Issue #788: the demo_legs and test_path runners each carried a private copy of
``cdl_line``, which translates the repository's subcircuit primitives to the
native CDL a layout is compared against; ``RES_SHEET_OHM_PER_SQUARE`` is the
sheet rho its poly-resistor card states. Issue #800: the Run 3 standalone
generator (layout/run3_standalone/reference_cdl.py) repeated both for its
full-die references; it now routes the resistor and transistor cards it
recognizes through ``cdl_line`` and keeps its own capacitor and
hierarchical-instance handling. Issue #831: the same two runners also carried
a private copy of the deck plumbing around ``read_xref`` - the ``-rd`` switch
list, the ``klayout -b -r gf180mcu.lvs`` invocation, the deck directory under
``PDK_ROOT`` and the ``native_results.json`` summary; ``strict_match`` is the
deck's answer to those switches, so they live here once, beside ``run_klt_lvs``.
Issue #839: the demo_legs and test_path
generators each carried a copy of the MOS leaf lookup, the seed loop, the
resistor terminal escapes and the SPICE subcircuit parser with its
reference-line formatter, and test_path loaded the legs generator by file
path to reach them; ``leaf_of``, ``generate_devices``, ``res_terminals``,
``device_terminals``, ``subckt``, ``sizes``, ``model_of`` and
``reference_line`` are those; the leaf, seed and terminal helpers take the
block's own device tables as an argument. The Dualgate enclosure of the 6.0 V
resistor leaf needs KLayout, so it moved to the seed copier,
``gds_helpers.add_leaf``.
Issue #1018: the compact-macro array runner
(layout/compact_macro_array/native_lvs.py) read every circuit pair of a
hierarchical run with a second copy of ``read_xref``'s counting loop, and
carried its own digest, deck-directory, ``open_pdks`` and KLayout-version
lookups; ``read_circuit_pairs`` is the one reader now, and ``read_xref`` is its
verdict on the single pair of a flat run.
Issue #1025: the bd_detect, test_path and demo_legs runners each repeated what
surrounds the deck run for one case - the ``reference.cdl`` it compares
against, the check of ``strict_match`` against the verdict the case expects,
the five digests and ``poly_res`` of its record, the per-case ``result.json``
and the printed line; ``run_native_case`` is the one copy. Each runner keeps
its cases, its reference translation and its fault streams, and names the
committed stream and the tested one separately.
Issue #1026: the demo_top SPICE generator and the Run 3 standalone CDL
generator each parsed the routed DEF's SPECIALNETS wildcard bindings and
enforced the same four-pin rail map before wiring the standard cells;
``def_rail_bindings`` is that check once, taking the DEF path so a failure
names the file.
One implementation means the next change - a KLayout bump that reshapes the
cross-reference pairs, a deck path the scrub rule misses - lands once, the
same ruling rtl/scrub_report_paths.py (#285) and layout/bitcell_gen.py (#280)
established for their subtrees.

Only ``read_circuit_pairs`` needs KLayout, ``read_xref`` through it, and it
imports ``klayout.db`` itself: the scripts with no KLayout dependency import
the rest as they are. Import this module by putting ``layout/`` on
``sys.path`` from the script that uses it.
"""
from collections import Counter
import getpass
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess


def digest(path):
    """sha256 hex digest of a file given as a path or a string."""
    with open(path, "rb") as stream:
        return sha256(stream.read()).hexdigest()


def load_gzip_json(path):
    with gzip.open(path, "rt") as stream:
        return json.load(stream)


def write_gzip_json(path, data):
    with gzip.open(path, "wt") as stream:
        json.dump(data, stream)


# The stock DRC deck's density rules (rule_decks/density.rb), each computed over the whole layout.
DIE_LEVEL_RULES = ("DCF.1b", "DCF.1d", "PL.8", "M1.4", "M2.4", "M3.4", "M4.4", "M5.4", "MT30.7", "MT.3")


def split_markers(markers, is_pcell):
    """Split ``{(rule, cell, ...): count}`` DRC markers into (die-level, repo-drawn, PCell-class).

    A density rule is die-level whatever cell it lands in. Any other marker is
    PCell-class if ``is_pcell(cell)``, which each caller defines for itself,
    else repo-drawn. Die-level counts are keyed by rule, the other two by
    ``"rule cell"``; all three are sorted.
    """
    die, drawn, pcell = Counter(), Counter(), Counter()
    for (rule, cell, *_), count in markers.items():
        if rule in DIE_LEVEL_RULES:
            die[rule] += count
        else:
            (pcell if is_pcell(cell) else drawn)[f"{rule} {cell}"] += count
    return tuple(dict(sorted(counts.items())) for counts in (die, drawn, pcell))


def scrub(value):
    """Drop the host's PDK root from deck paths, as the archived reports do."""
    if isinstance(value, str):
        return re.sub(r"^/.*/(?=gf180mcuD/)", "", value)
    if isinstance(value, list):
        return [scrub(item) for item in value]
    if isinstance(value, dict):
        return {key: scrub(item) for key, item in value.items()}
    return value


def run(command, **kwargs):
    """Run command and return its stdout; a non-zero exit raises with the tail of stderr."""
    result = subprocess.run(command, capture_output=True, text=True, **kwargs)
    if result.returncode:
        raise RuntimeError(f"{command[0]} failed ({result.returncode}):\n{result.stderr[-4000:]}")
    return result.stdout


def run_klt_lvs(klt, request_path, gds, reference, work, *, expected_exit):
    """Run a copy of the LVS request with the caller's inputs and expected exit codes."""
    request = json.loads(request_path.read_text())
    request["layout"]["file"] = str(gds)
    request["reference"]["netlist"] = str(reference)
    path = work / "check.json"
    path.write_text(json.dumps(request))
    result = subprocess.run([klt, "lvs", path, "--format", "json"], check=False, capture_output=True, text=True)
    if result.returncode not in expected_exit:
        raise ValueError(f"LVS exit {result.returncode}: {result.stdout[:380]} {result.stderr[-4000:]}")
    return json.loads(result.stdout)


# run_lvs.py pins poly_res to 1k for every variant; these blocks draw the 2k
# body in the 6.0 V area, so the deck is invoked with its own switches.
VARIANT_D = dict(metal_top="11K", mim_option="B", metal_level="5LM", mim_cap="2")
SWITCHES = dict(thr="2", run_mode="flat", lvs_sub="gf180mcu_gnd", verbose="false",
                spice_net_names="true", spice_comments="false", scale="false",
                schematic_simplify="false", net_only="false", top_lvl_pins="true",
                combine="true", purge="true", purge_nets="true")


def deck_dir(pdk_root):
    """The directory holding gf180mcu.lvs under a PDK_ROOT."""
    return Path(pdk_root).resolve() / "gf180mcuD/libs.tech/klayout/tech/lvs"


def run_native_lvs(klayout, native, work, top, layout, cdl):
    """Run the deck flat on one top cell against a native CDL, logging to work/run.log."""
    switches = dict(SWITCHES, **VARIANT_D, poly_res="2k", topcell=top,
                    input=str(layout), schematic=str(cdl),
                    report=str(work / (top + ".lvsdb")), target_netlist=str(work / (top + ".cir")))
    argv = [klayout, "-b", "-r", str(native / "gf180mcu.lvs")]
    for key, value in switches.items():
        argv += ["-rd", f"{key}={value}"]
    with (work / "run.log").open("w") as log:
        subprocess.run(argv, cwd=work, stdout=log, stderr=subprocess.STDOUT, check=True)


def run_native_case(klayout, native, work, case, top, *, source_gds, tested_gds, source_reference, cdl, expected):
    """Run the deck on one intact or faulted block and record its verdict in work/result.json.

    ``cdl`` is the native text ``source_reference`` translates to. ``source_gds``
    is the committed stream and ``tested_gds`` the one the deck reads: the same
    file for an intact block, its fault copy for a control, so a control's
    record fingerprints both. A ``strict_match`` other than ``expected`` raises
    before the result is written or printed.
    """
    tested_cdl = work / "reference.cdl"
    tested_cdl.write_text(cdl)
    run_native_lvs(klayout, native, work, top, tested_gds, tested_cdl)
    result = read_xref(work / (top + ".lvsdb"))
    if result["strict_match"] != expected:
        raise ValueError(f"{case} expected strict match {expected}, found {result}")
    result.update(source_gds_sha256=digest(source_gds), tested_gds_sha256=digest(tested_gds),
                  source_reference_sha256=digest(source_reference), tested_cdl_sha256=digest(tested_cdl),
                  deck_sha256=digest(native / "gf180mcu.lvs"), poly_res="2k")
    (work / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(case, json.dumps(result), flush=True)
    return result


def open_pdks_pin(native):
    """The open_pdks commit the PDK root names in its SOURCES file."""
    return next(line.split()[1] for line in (native.parents[3] / "SOURCES").read_text().splitlines()
                if line.startswith("open_pdks"))


def cli_version(klayout):
    """The KLayout CLI's version: the last token of `klayout -v`."""
    return subprocess.run([klayout, "-v"], capture_output=True, text=True).stdout.strip().split()[-1]


def write_summary(path, results, native, klayout, klayout_python):
    """Write native_results.json: the toolchain's identity and every case's verdict."""
    record = {"open_pdks": open_pdks_pin(native), "klayout_cli": cli_version(klayout),
              "klayout_python": klayout_python, "variant": "D", "poly_res": "2k", "cases": results}
    path.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n")


def mos_seed_params(model, length, width, *, fingers=None):
    """Build the mos_array seed parameters from the drawn length and total width."""
    flavor = model.split("_")[0]
    params = {"w_um": width, "l_um": length, "rows": 1, "cols": 1, "dummy": 0, "flavor": flavor,
              "gate_contact": True, "add_guard_ring": True,
              "ring_gap_side": "E", "ring_gap_um": 1.0, "ring_gap_offset_um": -0.7}
    if fingers is not None:
        params.update(fingers=fingers, w_um=width / fingers)
    if model.endswith("_06v0"):
        params["voltage_flavor"] = "medium_voltage"
        if flavor == "pfet":
            params["ring_padding_um"] = 1.29
    return params


# The resistor seed alone comes from a later release than the blocks' MOS seeds:
# res_array gives the high-sheet poly resistor its P+ heads from 0.10.14
# (klayout-tools#10259). Without them the native deck's HRES selector drops the
# body (issue #1000). The same release redraws every mos_array seed, so the
# blocks' own pin stays where it is.
RES_KLT_RELEASE = "0.10.14"
RES_KLT = ("uvx", "--from", f"klayout-tools=={RES_KLT_RELEASE}", "--with", "klayout==0.30.13", "klt")


def run_klt_seed(klt, work, generator_args, params, name, *, pdk="gf180mcuA"):
    """Generate a seed GDS and save KLT's port report alongside it.

    ``klt`` is the executable, or the argv prefix that launches one.
    """
    # The PDK reads USER while registering its external KLayout PCell library.
    env = os.environ.copy()
    if "USER" not in env:
        env["USER"] = getpass.getuser()
    command = list(klt) if isinstance(klt, (list, tuple)) else [klt]
    report = run([*command, "gen", *generator_args, "--pdk", pdk, "--params", json.dumps(params),
                  "--cell-name", name, "-o", str(work / (name + ".gds")), "--format", "json"], env=env)
    (work / (name + ".json")).write_text(report)


def mos_terminals(work, kind, nets):
    """Metal1 contacts and Metal2 escape x coordinates of a mos_array seed."""
    drain, gate, source, body = nets
    ports = {p["name"]: p for p in json.loads((work / (kind + ".json")).read_text())["ports"]}
    terminals = []
    for pin, net, dx in (("U0_S", source, -0.30), ("U0_D", drain, 0.32),
                         ("U0_G", gate, 0), ("TAP_W", body, -0.55)):
        x, y = ports[pin]["x_um"], ports[pin]["y_um"]
        terminals.append((net, x, y, x + dx))
    return terminals


def res_terminals(work, kind, nets):
    """Metal1 contacts and the Metal2 escape x coordinates of a res_array seed's two terminals."""
    (a, b), ports = nets[:2], {p["name"]: p for p in json.loads((work / (kind + ".json")).read_text())["ports"]}
    terminals = []
    for pin, net, dx in (("R0_A", a, -0.30), ("R0_B", b, 0.32)):
        x, y = ports[pin]["x_um"], ports[pin]["y_um"]
        terminals.append((net, x, y, x + dx))
    return terminals


def device_terminals(kind, work, nets, res):
    """Metal1 contacts and the Metal2 escape x for each real terminal of a leaf.

    A leaf named in ``res`` is one of the block's poly resistors and gets its
    two terminals; any other leaf is a mos_array seed.
    """
    if kind in res:
        return res_terminals(work, kind, nets)
    return mos_terminals(work, kind, nets)


def leaf_of(model, length, width, mos):
    """The drawn MOS leaf for a schematic size and its finger count, from a block's ``mos`` table."""
    for name, (known, draw_length, draw_width, fingers) in mos.items():
        if (known, draw_length, draw_width) == (model, length, width):
            return name, fingers
    raise ValueError(f"No {model} W={width:g} L={length:g} leaf")


def generate_devices(klt, work, mos, res):
    """Seed a block's leaves into work, each as one GDS and its port report: the MOS, then the resistors.

    ``mos`` maps a leaf name to (model, drawn L, drawn W, fingers) and ``res``
    to (model, L, W): the 6.0 V-area poly resistors, seeded as one snapped body.
    The MOS come from ``klt``; the resistors from ``RES_KLT``.
    """
    for name, (model, length, width, fingers) in mos.items():
        run_klt_seed(klt, work, ["mos_array"], mos_seed_params(model, length, width, fingers=fingers), name)
    for name, (model, length, width) in res.items():
        params = dict(length_um=length, width_um=width, spacing_um=0.5, num=1,
                      dummy=0, rows=1, series=False, flavor="2k", snap=True)
        run_klt_seed(RES_KLT, work, ["res_array"], params, name)


NETLISTS = Path(__file__).resolve().parents[1] / "design/netlists"


def subckt(name):
    """A committed schematic subcircuit: its ports, its parameter defaults and its instance calls."""
    lines = [line.split() for line in (NETLISTS / (name + ".spice")).read_text().splitlines()]
    head = next(words for words in lines if words[:2] == [".subckt", name])
    ports = [token for token in head[2:] if "=" not in token]
    defaults = {key: float(value.rstrip("u")) for key, value in
                (token.split("=") for token in head[2:] if "=" in token)}
    calls = [words for words in lines if words and words[0].startswith("X")]
    return ports, defaults, calls


def sizes(fields, defaults):
    """The L, W, r_length and r_width of an instance card, a parameter name bound to the subcircuit default."""
    # Quoted area expressions carry spaces; only the key=value tokens matter.
    out = {}
    for key, value in (field.split("=", 1) for field in fields if "=" in field):
        if key in ("L", "W", "r_length", "r_width"):
            out[key] = defaults[value.rstrip("u")] if value.rstrip("u") in defaults else float(value.rstrip("u"))
    return out


def model_of(call):
    """The called primitive and its node list, whatever the terminal count."""
    for index, token in enumerate(call[1:], start=1):
        if token.startswith(("nfet_", "pfet_", "ppolyf_")) or token == "leg_interlock":
            return call[index], call[1:index], call[index + 1:]
    raise ValueError(f"No primitive in {call[0]}")


def reference_line(instance, nets, model, length, width, fingers=1):
    """The LVS reference card of one drawn device at its schematic size and drawn finger count."""
    if model.startswith("ppolyf"):
        return f"X{instance} {' '.join(nets)} {model} r_width={width:g}u r_length={length:g}u m=1"
    return f"X{instance} {' '.join(nets)} {model} L={length:g}u W={width:g}u nf={fingers} m=1"


RES_SHEET_OHM_PER_SQUARE = 2000.0   # ppolyf_u_2k body in the 6.0 V area


def cdl_line(line, sheet=None):
    """Translate one repository GF180 subcircuit primitive to native CDL."""
    fields = line.split()
    if not fields or not fields[0].startswith("X"):
        return line
    name, body = fields[0][1:], " ".join(fields[1:])
    if " ppolyf_u" in line:
        size = {key: float(value.rstrip("u")) for key, value in
                (field.split("=") for field in fields if field.startswith(("r_width=", "r_length=")))}
        # The deck computes the layout resistance from its sheet rho; the
        # schematic card carries no value, so state the same law explicitly.
        rho = (1000.0 if " ppolyf_u_1k" in line else RES_SHEET_OHM_PER_SQUARE) if sheet is None else float(sheet)
        ohms = rho * size["r_length"] / size["r_width"]
        area = size["r_length"] * size["r_width"]
        edge = 2 * (size["r_length"] + size["r_width"])
        body = (body.replace("r_width=", "W=").replace("r_length=", "L=")
                .replace(" m=1", f" R={ohms:g} A={area:g} P={edge:g}"))
        return "R" + name + " " + body
    # The native deck combines physical fingers; W is the total drawn width.
    if fields[-1] != "m=1" or not fields[-2].startswith("nf="):
        raise ValueError(f"Unrecognized transistor multiplicity: {line}")
    return "M" + name + " " + " ".join(fields[1:-2])


def read_circuit_pairs(path, *, single=False):
    """Every circuit pair in a KLayout cross-reference database, in KLayout's order.

    A row names the pair's layout and schematic circuits and gives its status,
    its device, net and pin pairs counted by status, the pin pairs whose names
    differ, in order, and the layout's devices by class. ``single`` is the flat
    runners' requirement: a database holding any number of pairs but one is
    rejected before a pair is read.
    """
    import klayout.db as db

    def circuit_name(circuit):
        """A circuit pair's side names its circuit; some KLayout builds return the name, others the Circuit."""
        circuit = circuit() if callable(circuit) else circuit
        name = circuit if isinstance(circuit, str) else getattr(circuit, "name", None)
        return name() if callable(name) else name

    database = db.LayoutVsSchematic()
    database.read(str(path))
    xref = database.xref()
    circuits = list(xref.each_circuit_pair())
    if single and len(circuits) != 1:
        raise ValueError("Expected exactly one flattened circuit pair")
    rows = []
    for circuit in circuits:
        counts, devices = {}, Counter()
        for category in ("device", "net", "pin"):
            statuses = Counter()
            for pair in getattr(xref, "each_" + category + "_pair")(circuit):
                statuses[str(pair.status())] += 1
                if category == "device" and pair.first():
                    devices[pair.first().device_class().name] += 1
            counts[category] = dict(sorted(statuses.items()))
        pins = [[pair.first().name() if pair.first() else None, pair.second().name() if pair.second() else None]
                for pair in xref.each_pin_pair(circuit)]
        rows.append({"layout": circuit_name(circuit.first()), "schematic": circuit_name(circuit.second()),
                     "status": str(circuit.status()), "pairs": counts,
                     "pin_name_differences": [p for p in pins if p[0] != p[1]],
                     "layout_devices": dict(sorted(devices.items()))})
    return rows


def read_xref(path):
    """The verdict of the one flattened circuit pair in a KLayout cross-reference database."""
    (row,) = read_circuit_pairs(path, single=True)
    return {"circuit": row["status"], "pin_name_differences": row["pin_name_differences"],
            "strict_match": row["status"] == "Match" and not row["pin_name_differences"], "pairs": row["pairs"],
            "layout_devices": row["layout_devices"]}


# The rail every standard-cell pin the DEF wildcards name binds to: each supply
# pin and the well pin that follows it.
RAIL_BINDINGS = {"VDD": "VDD", "VNW": "VDD", "VSS": "VSS", "VPW": "VSS"}


def def_rail_bindings(def_path):
    """The pin -> rail map the SPECIALNETS wildcard bindings of a routed DEF tie.

    Each pin a ``VDD`` or ``VSS`` wildcard names binds to that rail, so the
    cells' well pins follow their supply: VDD and VNW to VDD, VSS and VPW to
    VSS. A DEF that ties anything else is not a route a reference can bind.
    """
    def_path = Path(def_path)
    section = re.search(r"^SPECIALNETS \d+ ;(.*?)^END SPECIALNETS", def_path.read_text(),
                         re.MULTILINE | re.DOTALL)
    if not section:
        raise ValueError(f"{def_path} has no SPECIALNETS section")
    rails = {}
    for rail in ("VDD", "VSS"):
        match = re.search(rf"- {rail} \( PIN {rail} \) ((?:\( \* \w+ \) )+)\+ USE", section[1])
        if not match:
            raise ValueError(f"No wildcard pin binding for {rail} in {def_path}")
        for pin in re.findall(r"\( \* (\w+) \)", match[1]):
            rails[pin] = rail
    if rails != RAIL_BINDINGS:
        raise ValueError(f"Unexpected pin bindings in {def_path}: {rails}")
    return rails
