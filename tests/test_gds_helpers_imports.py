"""Import-smoke tests for every gds_helpers consumer (issues #683, #839).

tests/test_demo_legs.py and tests/test_demo_analog.py load two of the
generators in-process with klayout.db stubbed, but the first script loaded
puts layout/ on sys.path and caches gds_helpers in sys.modules for the rest,
so a script whose own path setup broke would still import there; the others
are loaded by nothing else. Each is loaded here in a fresh interpreter with
klayout.db stubbed, as tests/test_native_deck_imports.py does for native_deck,
and every name it is meant to draw from the shared module is checked to be
that module's object. A subprocess per script is what keeps the check honest:
in the test process the first script loaded would do the same for the rest.
The stub and the sibling modules the runners import by bare name (check,
generate, regions) never reach the test process either. No klayout wheel and
no PDK are needed: the scripts do their work under `if __name__ == "__main__"`.
Issue #839: both Run 3 generators (demo_legs, test_path) bind the seed
copier ``add_leaf`` itself, the one that draws the resistor's Dualgate
enclosure, where demo_legs used to keep a wrapper of the same name.
Issue #844: both native_lvs.py fault writers and demo_analog's check.py bind
``swap_texts``, the one exchange of two pin labels behind their LVS controls.
Issue #894: both composed-top generators (antifuse_macro, run3_standalone) bind
the cell-tree importer ``import_cell`` and the bounding-box-origin placement
``place_bbox_origin``, where each kept a private copy.
Issue #897: both routers behind them (macro_routing, standalone_routing) bind
the placed-pin lookup ``read_subcell_pins`` and the 5 nm snap ``snap_grid``,
which each kept a private copy of, the snap under its own ``_r``.
Issue #944: the same two routers bind the orthogonal geometry emitter
(macro_routing as its ``MacroRouter``, standalone_routing as the base of its
``Router``, which adds the pad halo's Metal2 step-ups), the array-pin escape
``escape_array_pins`` and the stack numbers, widths and via dimensions they
name, which each kept a private copy of.
Issue #967: the same two routers bind the select-channel router
``route_select_channels`` and the array-pin-to-trunk hookup
``connect_arr_to_m5_trunk`` (as its ``m5_trunk_hookup``, behind a local
wrapper of the helper's name that closes over the router's cursors), which
each kept a private copy of.
Issue #968: both physical verifiers (antifuse_macro, run3_standalone) bind
the stack registration ``metal_stack_graph``, the placed-pin lookup
``placed_pins`` and the open/short grouping ``opens_and_shorts``, which each
kept a private copy of; the standalone verifier reads klayout.rdb too, so
the stub covers that module as well.
Issue #976: the routers no longer bind the via dimensions (``VIA_CUT``,
``VIA_PAD``), nor Via2 in the macro router; none of the three was read
there. Each is asserted absent instead ("!helper"), so a router that binds
one again, as a dead import or a private copy, still fails.
Issue #1016: the compact-macro periphery and assembly generators bind the
in-memory stream writer ``gds_bytes``, which each kept a private copy of;
the assembly's view checker and connectivity probe reach it as
``generate.gds_bytes``.
Stdlib unittest; also runs under pytest.
"""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
LAYOUT = ROOT / "layout"
ARRAY = LAYOUT / "array_32x32"
CORE = LAYOUT / "array_core"
HELPERS = LAYOUT / "gds_helpers.py"

# The stack numbers and widths the shared emitter and escape name; the standalone
# router alone still names Via2, for the via arrays of its pad halo.
ROUTER_STACK = ("M2", "M3", "VIA3", "VIA4", "M4", "M5",
                "M4_W", "M5_W", "SUPPLY_W")

# (script, the directory a launcher puts on sys.path before the script runs, the
# shared names the script binds; "helper as alias" where a script keeps its own
# wrapper of the same name, "helper as Class.attr" where the name is reached
# through the script's own class, "!helper" for a shared name the script must
# not bind at all)
SCRIPTS = (
    (LAYOUT / "array_addressing/generate.py", None, ("add_leaf", "check_stream", "via", "wire", "write_gds")),
    (LAYOUT / "demo_legs/generate.py", None, ("add_leaf", "check_stream", "read_top_pins",
                                              "sort_instances_yx", "via", "wire", "write_gds")),
    (LAYOUT / "demo_analog/generate.py", None, ("check_stream", "wire", "write_gds")),
    (LAYOUT / "demo_analog/check.py", None, ("metal_stack_graph", "swap_texts")),
    (LAYOUT / "test_path/check.py", None, ("metal_stack_graph", "write_gds")),
    (LAYOUT / "test_path/generate.py", None, ("add_leaf", "check_stream", "via", "wire", "write_gds")),
    (LAYOUT / "bd_detect/generate.py", None, ("check_stream", "write_gds")),
    (LAYOUT / "bd_detect/check.py", None, ("metal_stack_graph", "write_gds")),
    (LAYOUT / "bd_detect/native_lvs.py", None, ("swap_texts", "write_gds")),
    (LAYOUT / "demo_legs/native_lvs.py", None, ("swap_texts", "write_gds")),
    (LAYOUT / "test_path/native_lvs.py", None, ("swap_texts", "write_gds")),
    (LAYOUT / "antifuse_macro/generate.py", None, ("check_stream", "import_cell", "place_bbox_origin", "write_gds")),
    (LAYOUT / "run3_standalone/generate.py", None, ("import_cell", "place_bbox_origin")),
    (LAYOUT / "antifuse_macro/macro_routing.py", LAYOUT / "antifuse_macro",
     (*ROUTER_STACK, "!VIA2", "!VIA_CUT", "!VIA_PAD",
      "OrthogonalEmitter as MacroRouter", "connect_arr_to_m5_trunk as m5_trunk_hookup",
      "escape_array_pins", "read_subcell_pins", "route_select_channels", "snap_grid as _r")),
    (LAYOUT / "run3_standalone/standalone_routing.py", LAYOUT / "run3_standalone",
     (*ROUTER_STACK, "VIA2", "!VIA_CUT", "!VIA_PAD",
      "OrthogonalEmitter as Router.__base__", "connect_arr_to_m5_trunk as m5_trunk_hookup",
      "escape_array_pins", "read_subcell_pins", "route_select_channels", "snap_grid as _r")),
    (LAYOUT / "antifuse_macro/verify.py", None, ("metal_stack_graph", "opens_and_shorts", "placed_pins")),
    (LAYOUT / "run3_standalone/verify.py", None,
     ("metal_stack_graph", "net_leaves_cell", "opens_and_shorts", "placed_pins")),
    (ARRAY / "generate.py", None, ("read_top_pins", "sort_instances_yx", "wire as box_wire", "write_gds")),
    (ARRAY / "density/build.py", None, ("write_gds",)),
    (ARRAY / "check.py", None, ("METALS", "metal_stack_graph", "write_gds")),
    (ARRAY / "native_lvs.py", ARRAY, ("write_gds",)),
    (CORE / "route_matrix.py", CORE, ("METALS", "VIAS", "via", "wire as box_wire", "write_gds")),
    (CORE / "check_matrix.py", CORE, ("METALS", "metal_stack_graph")),
    (LAYOUT / "compact_macro_periphery/generate.py", None, ("gds_bytes",)),
    (LAYOUT / "compact_macro/generate.py", None, ("gds_bytes",)),
    (LAYOUT / "compact_macro/check.py", None, ("gds_bytes as generate.gds_bytes",)),
    (LAYOUT / "compact_macro/connectivity.py", None, ("gds_bytes as generate.gds_bytes",)),
)

PROBE = """\
import sys
import types
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from harness.modload import load_module
for name in ("klayout", "klayout.db", "klayout.rdb"):
    sys.modules.setdefault(name, types.ModuleType(name))
if sys.argv[3]:
    sys.path.insert(0, sys.argv[3])
script = load_module(sys.argv[2], "gds_helpers_import_smoke")
helpers = sys.modules["gds_helpers"]
assert Path(helpers.__file__).resolve() == Path(sys.argv[4]), helpers.__file__
for name in sys.argv[5:]:
    if name.startswith("!"):
        assert not hasattr(script, name[1:]), f"{name[1:]} is bound"
        continue
    helper, _, alias = name.partition(" as ")
    bound = script
    for part in (alias or helper).split("."):
        bound = getattr(bound, part)
    assert bound is getattr(helpers, helper), name
"""


class GdsHelpersImports(unittest.TestCase):
    def test_each_script_binds_its_shared_names_to_the_shared_module(self):
        """The second column is the directory a script needs on sys.path before it
        loads: both array_core scripts and array_32x32/native_lvs.py import a
        sibling (regions, check) by bare name before they touch sys.path
        themselves, both routers their config module (macro_config, pad_config),
        and their launchers put that directory there."""
        for script, sibling_dir, names in SCRIPTS:
            with self.subTest(script=script.relative_to(ROOT).as_posix()):
                result = subprocess.run(
                    [sys.executable, "-I", "-B", "-c", PROBE, str(ROOT / "sim"), str(script),
                     str(sibling_dir or ""), str(HELPERS), *names],
                    capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
