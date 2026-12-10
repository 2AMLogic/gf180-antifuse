"""rtl/pnr/macro_lef.py writes a routed build's hard-macro LEF from the
place-and-route report, the routed DEF and the routed Verilog (issue #820),
through `klt lef-abstract` with a stand-in for klt.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "rtl/pnr/macro_lef.py"

DEF = """VERSION 5.8 ;
UNITS DISTANCE MICRONS 2000 ;
DIEAREA ( 0 0 ) ( 466190 466190 ) ;
PINS 7 ;
    - VDD + NET VDD + SPECIAL + DIRECTION INOUT + USE POWER
      + PORT
        + LAYER Metal5 ( -212800 -4480 ) ( 212800 4480 )
        + LAYER Metal5 ( -212800 -183680 ) ( 212800 -174720 )
        + FIXED ( 232960 381920 ) N ;
    - VSS + NET VSS + SPECIAL + DIRECTION INOUT + USE GROUND
      + PORT
        + LAYER Metal5 ( -212800 -4480 ) ( 212800 4480 )
        + FIXED ( 232960 292320 ) N ;
    - clk + NET clk + DIRECTION INPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + PLACED ( 160160 465670 ) N ;
    - busy + NET busy + DIRECTION OUTPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + PLACED ( 328160 465670 ) N ;
    - bd_detect + NET bd_detect + DIRECTION INPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + PLACED ( 40000 465670 ) N ;
    - col_onehot[0] + NET col_onehot[0] + DIRECTION OUTPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + PLACED ( 236320 465670 ) N ;
    - col_onehot[1] + NET col_onehot[1] + DIRECTION OUTPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + PLACED ( 244480 465670 ) N ;
END PINS
END DESIGN
"""
VERILOG = """module antifuse_digital_top (busy, clk, col_onehot, bd_detect);
  input bd_detect;
  input clk;
  output busy;
  output [1:0] col_onehot;
  wire bd_detect;
endmodule
"""

KLT_STUB = r"""#!/bin/sh
out=""
socket=""
prev=""
for a in "$@"; do
  [ "$prev" = "-o" ] && out="$a"
  [ "$prev" = "--socket" ] && socket="$a"
  prev="$a"
done
echo "$@" > "$KLT_LOG"
cp "$socket" "$KLT_SOCKET"
if [ -f "$KLT_FAIL" ]; then echo "klt: boom" >&2; exit 1; fi
printf 'VERSION 5.7 ;\nMACRO antifuse_digital_top\n' > "$out"
cat "$KLT_SUMMARY"
"""


def signal(name, x, direction):
    return {"name": name, "layer": [36, 10], "metal_layer": [36, 0],
            "x": x, "y": 232.835, "direction": direction, "use": "SIGNAL"}


class MacroLefTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.build = self.tmp / "rtl/pnr/n3"
        self.build.mkdir(parents=True)
        (self.build / "antifuse_digital_top.pnr.report.json").write_text('{"status": "ok"}')
        (self.build / "antifuse_digital_top.def").write_text(DEF)
        (self.build / "antifuse_digital_top_routed.v").write_text(VERILOG)
        (self.build / "antifuse_digital_top.gds").write_bytes(b"GDS")
        self.klt = self.tmp / "klt"
        self.klt.write_text(KLT_STUB)
        self.klt.chmod(0o755)
        self.log = self.tmp / "klt.log"
        self.socket = self.tmp / "socket.json"
        self.summary = self.tmp / "summary.json"
        self.fail_flag = self.tmp / "fail"
        self.set_summary([{"name": n, "geometry_source": "drawn"}
                          for n in ("VDD", "VSS", "clk", "busy", "bd_detect",
                                    "col_onehot[0]", "col_onehot[1]")])

    def set_summary(self, pins):
        self.summary.write_text(json.dumps({"pins": pins}))

    def run_script(self, *args):
        env = dict(os.environ, KLT_CMD=str(self.klt), KLT_LOG=str(self.log),
                   KLT_SOCKET=str(self.socket),
                   KLT_SUMMARY=str(self.summary), KLT_FAIL=str(self.fail_flag))
        return subprocess.run([sys.executable, "-I", str(SCRIPT), *args],
                              cwd=self.tmp, env=env, capture_output=True, text=True)

    def test_lef_is_written_from_the_def_pins_and_routed_ports(self):
        result = self.run_script(str(self.build))
        self.assertEqual(result.returncode, 0, result.stderr)
        lef = self.build / "antifuse_digital_top.lef"
        self.assertEqual(lef.read_text(), "VERSION 5.7 ;\nMACRO antifuse_digital_top\n")
        args = self.log.read_text().split()
        self.assertEqual(args[:2], ["lef-abstract", str(self.build / "antifuse_digital_top.gds")])
        for flag, value in (("--macro-name", "antifuse_digital_top"),
                            ("--cell-library", "gf180mcu_fd_sc_mcu7t5v0"),
                            ("--pdk", "gf180mcuD"), ("--obs-mode", "coarse"),
                            ("-o", str(lef))):
            self.assertEqual(args[args.index(flag) + 1], value)
        self.assertIn("--require-power-pins", args)
        self.assertEqual(args[-2:], ["--format", "json"])
        socket = json.loads(self.socket.read_text())
        self.assertEqual(socket["schema"], "klt.socket/1")
        self.assertEqual(socket["name"], "antifuse_digital_top")
        self.assertEqual(socket["outline"], {"x0": 0.0, "y0": 0.0, "x1": 233.095, "y1": 233.095})
        self.assertEqual(socket["pins"], [
            {"name": "VDD", "layer": [81, 10], "metal_layer": [81, 0],
             "x": 116.48, "y": 190.96, "direction": "INOUT", "use": "POWER"},
            {"name": "VDD", "layer": [81, 10], "metal_layer": [81, 0],
             "x": 116.48, "y": 101.36, "direction": "INOUT", "use": "POWER"},
            {"name": "VSS", "layer": [81, 10], "metal_layer": [81, 0],
             "x": 116.48, "y": 146.16, "direction": "INOUT", "use": "GROUND"},
            signal("clk", 80.08, "INPUT"),
            signal("busy", 164.08, "OUTPUT"),
            signal("bd_detect", 20.0, "INPUT"),
            signal("col_onehot[0]", 118.16, "OUTPUT"),
            signal("col_onehot[1]", 122.24, "OUTPUT"),
        ])

    def test_a_pin_klt_had_to_synthesize_fails_the_run(self):
        self.set_summary([{"name": "busy", "geometry_source": "synthesized"}])
        result = self.run_script(str(self.build))
        self.assertEqual(result.returncode, 1)
        self.assertIn("busy", result.stderr)
        self.assertIn("synthesized", result.stderr)
        self.assertFalse((self.build / "antifuse_digital_top.lef").exists())

    def test_a_klt_failure_leaves_no_lef(self):
        self.fail_flag.write_text("yes")
        result = self.run_script(str(self.build))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("klt: boom", result.stderr)
        self.assertFalse((self.build / "antifuse_digital_top.lef").exists())

    def test_a_def_pin_without_a_routed_port_is_refused(self):
        ghost = ("    - ghost + NET ghost + DIRECTION INPUT + USE SIGNAL\n"
                 "      + PORT\n        + LAYER Metal2 ( -280 -520 ) ( 280 520 )\n"
                 "        + PLACED ( 40000 0 ) N ;\n")
        (self.build / "antifuse_digital_top.def").write_text(
            DEF.replace("END PINS", ghost + "END PINS"))
        result = self.run_script(str(self.build))
        self.assertEqual(result.returncode, 1)
        self.assertIn("ghost", result.stderr)
        self.assertFalse(self.log.exists())

    def test_an_unrouted_report_is_refused(self):
        (self.build / "antifuse_digital_top.pnr.report.json").write_text('{"status": "error"}')
        result = self.run_script(str(self.build))
        self.assertEqual(result.returncode, 1)
        self.assertIn("status", result.stderr)

    def test_an_unknown_pin_layer_is_refused(self):
        (self.build / "antifuse_digital_top.def").write_text(
            DEF.replace("- bd_detect + NET bd_detect + DIRECTION INPUT + USE SIGNAL\n"
                        "      + PORT\n        + LAYER Metal2",
                        "- bd_detect + NET bd_detect + DIRECTION INPUT + USE SIGNAL\n"
                        "      + PORT\n        + LAYER Metal6"))
        result = self.run_script(str(self.build))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Metal6", result.stderr)

    def test_a_def_without_a_diearea_is_refused(self):
        (self.build / "antifuse_digital_top.def").write_text("VERSION 5.8 ;\n")
        result = self.run_script(str(self.build))
        self.assertEqual(result.returncode, 1)
        self.assertIn("DIEAREA", result.stderr)

    def test_usage(self):
        result = self.run_script()
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage", result.stderr.lower())


if __name__ == "__main__":
    unittest.main()
