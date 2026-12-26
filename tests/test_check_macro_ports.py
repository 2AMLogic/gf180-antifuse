"""rtl/pnr/check_macro_ports.py: the CI-checkable half of issue #820's
acceptance. For one routed build it reads the committed LEF, DEF and routed
Verilog and fails unless `bd_detect` is an input at every view, the LEF's pin
geometry agrees with the routed DEF, and the routed netlist connects the port
to the two-flop A2 capture synchronizer.
"""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "rtl/pnr/check_macro_ports.py"

DEF = """VERSION 5.8 ;
UNITS DISTANCE MICRONS 2000 ;
DIEAREA ( 0 0 ) ( 466190 466190 ) ;
PINS 4 ;
    - VDD + NET VDD + SPECIAL + DIRECTION INOUT + USE POWER
      + PORT
        + LAYER Metal5 ( -212800 -4480 ) ( 212800 4480 )
        + FIXED ( 232960 381920 ) N ;
    - clk + NET clk + DIRECTION INPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + PLACED ( 160160 465670 ) N ;
    - bd_detect + NET bd_detect + DIRECTION INPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + PLACED ( 40000 465670 ) N ;
    - busy + NET busy + DIRECTION OUTPUT + USE SIGNAL
      + PORT
        + LAYER Metal2 ( -280 -520 ) ( 280 520 )
        + LAYER Metal2 ( -280 -1520 ) ( 280 -520 )
        + PLACED ( 328160 465670 ) N ;
END PINS
END DESIGN
"""

LEF = """VERSION 5.7 ;
MACRO antifuse_digital_top
  CLASS BLOCK ;
  ORIGIN 0 0 ;
  SIZE 233.0950 BY 233.0950 ;
  PIN VDD
    DIRECTION INOUT ;
    USE POWER ;
    PORT
      LAYER Metal5 ;
        RECT 10.0800 188.7200 222.8800 193.2000 ;
    END
  END VDD
  PIN bd_detect
    DIRECTION INPUT ;
    USE SIGNAL ;
    PORT
      LAYER Metal2 ;
        RECT 19.8600 232.5750 20.1400 233.0950 ;
    END
  END bd_detect
  PIN clk
    DIRECTION INPUT ;
    USE SIGNAL ;
    PORT
      LAYER Metal2 ;
        RECT 79.9400 231.7000 80.2200 232.8350 ;
        RECT 79.9400 232.5750 80.2200 233.0950 ;
    END
  END clk
  PIN busy
    DIRECTION OUTPUT ;
    USE SIGNAL ;
    PORT
      LAYER Metal2 ;
        RECT 163.9400 232.5750 164.2200 233.0950 ;
        RECT 163.9400 232.0750 164.2200 232.5750 ;
    END
  END busy
  OBS
    LAYER Metal1 ;
        RECT 10.0800 11.4600 222.8800 219.8200 ;
  END
END antifuse_digital_top
"""

REPORT = """{"status": "ok", "pins": [
  {"name": "VDD", "edge": "north", "x_um": 116.48, "y_um": 190.96, "layer": "Metal5"},
  {"name": "clk", "edge": "north", "x_um": 80.08, "y_um": 232.835, "layer": "Metal2"},
  {"name": "bd_detect", "edge": "south", "x_um": 19.58, "y_um": 232.835, "layer": "Metal2"},
  {"name": "busy", "edge": "north", "x_um": 163.8, "y_um": 232.835, "layer": "Metal2"}]}
"""

VERILOG = """module antifuse_digital_top (busy, clk, bd_detect);
  input bd_detect;
  input clk;
  output busy;
  wire bd_detect;
  wire clk;
  wire busy;
  wire n1;
  assign busy = n1;
  gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \\u_regs/_10_  (.D(bd_detect),
      .CLK(clk), .Q(n1), .RN(rst_n));
  gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \\u_regs/_11_  (.D(n1),
      .CLK(clk), .Q(n2), .RN(rst_n));
  gf180mcu_fd_sc_mcu7t5v0__inv_1 \\u_regs/_12_  (.A(n2),
      .Z(n3));
endmodule
"""
# The A2 capture: bd_1 <= bd_detect; bd_2 <= bd_1 (antifuse_spi_regs.v).
SYNCED = VERILOG.replace("assign busy = n1;", "assign busy = n3;")


class CheckMacroPortsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.build = self.tmp / "rtl/pnr"
        self.build.mkdir(parents=True)
        self.write("antifuse_digital_top.def", DEF)
        self.write("antifuse_digital_top.lef", LEF)
        self.write("antifuse_digital_top.pnr.report.json", REPORT)
        self.write("antifuse_digital_top_routed.v", SYNCED)

    def write(self, name, text):
        (self.build / name).write_text(text)

    def check(self, *selectors):
        return subprocess.run([sys.executable, "-I", str(SCRIPT), str(self.build), *selectors],
                              cwd=self.tmp, env=dict(os.environ), capture_output=True, text=True)

    def test_a_build_with_the_port_at_every_view_passes(self):
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertIn("bd_detect: input in LEF, DEF and routed netlist", result.stdout)
        self.assertIn("LEF pin geometry agrees with the routed DEF for 4 pins", result.stdout)
        self.assertIn("bd_detect: south edge, Metal2", result.stdout)
        self.assertIn("bd_detect feeds a two-flop synchronizer", result.stdout)

    def test_lef_missing_the_port_fails(self):
        self.write("antifuse_digital_top.lef", LEF.replace(
            LEF[LEF.index("  PIN bd_detect"):LEF.index("  END bd_detect") + len("  END bd_detect\n")], ""))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("LEF declares no PIN bd_detect", result.stdout)

    def test_lef_port_with_the_wrong_direction_fails(self):
        self.write("antifuse_digital_top.lef", LEF.replace(
            "  PIN bd_detect\n    DIRECTION INPUT ;", "  PIN bd_detect\n    DIRECTION OUTPUT ;"))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("LEF PIN bd_detect DIRECTION is OUTPUT, not INPUT", result.stdout)

    def test_def_port_with_the_wrong_direction_fails(self):
        self.write("antifuse_digital_top.def", DEF.replace(
            "- bd_detect + NET bd_detect + DIRECTION INPUT", "- bd_detect + NET bd_detect + DIRECTION OUTPUT"))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("DEF pin bd_detect DIRECTION is OUTPUT, not INPUT", result.stdout)

    def test_lef_geometry_that_drifts_from_the_def_fails(self):
        self.write("antifuse_digital_top.lef", LEF.replace(
            "RECT 19.8600 232.5750 20.1400 233.0950 ;", "RECT 19.8600 231.5750 20.1400 232.0950 ;"))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("LEF PORT for bd_detect lacks the DEF rectangle", result.stdout)
        self.assertIn("Metal2 (19.86, 232.575)-(20.14, 233.095)", result.stdout)

    def test_lef_geometry_on_another_layer_fails(self):
        self.write("antifuse_digital_top.lef", LEF.replace(
            "  PIN bd_detect\n    DIRECTION INPUT ;\n    USE SIGNAL ;\n    PORT\n      LAYER Metal2 ;",
            "  PIN bd_detect\n    DIRECTION INPUT ;\n    USE SIGNAL ;\n    PORT\n      LAYER Metal3 ;"))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("LEF PORT for bd_detect lacks the DEF rectangle", result.stdout)

    def test_every_pin_is_checked_not_only_bd_detect(self):
        self.write("antifuse_digital_top.lef", LEF.replace(
            "        RECT 163.9400 232.0750 164.2200 232.5750 ;\n", ""))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("LEF PORT for busy lacks the DEF rectangle", result.stdout)

    def test_a_port_the_routed_netlist_lacks_fails(self):
        self.write("antifuse_digital_top_routed.v", SYNCED.replace("  input bd_detect;\n", ""))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("routed netlist declares no port bd_detect", result.stdout)

    def test_a_routed_output_bd_detect_fails(self):
        self.write("antifuse_digital_top_routed.v", SYNCED.replace("  input bd_detect;", "  output bd_detect;"))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("routed netlist port bd_detect is output", result.stdout)

    def test_a_floating_bd_detect_fails(self):
        self.write("antifuse_digital_top_routed.v", SYNCED.replace("(.D(bd_detect),", "(.D(n9),"))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("no flip-flop in the routed netlist takes bd_detect at D", result.stdout)

    def test_bd_detect_into_a_combinatorial_cell_fails(self):
        self.write("antifuse_digital_top_routed.v", SYNCED.replace(
            "gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \\u_regs/_10_  (.D(bd_detect),",
            "gf180mcu_fd_sc_mcu7t5v0__buf_1 \\u_regs/_10_  (.A(bd_detect),"))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("no flip-flop", result.stdout)

    def test_a_single_flop_is_not_a_synchronizer(self):
        self.write("antifuse_digital_top_routed.v", SYNCED.replace(
            "gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \\u_regs/_11_  (.D(n1),",
            "gf180mcu_fd_sc_mcu7t5v0__inv_1 \\u_regs/_11_  (.A(n1),"))
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("the flip-flop \\u_regs/_10_ that takes bd_detect feeds no second "
                      "flip-flop at D", result.stdout)

    def test_the_second_flop_may_sit_on_a_cts_leaf_clock(self):
        self.write("antifuse_digital_top_routed.v", SYNCED.replace(
            "gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \\u_regs/_11_  (.D(n1),\n      .CLK(clk),",
            "gf180mcu_fd_sc_mcu7t5v0__dffrnq_1 \\u_regs/_11_  (.D(n1),\n      .CLK(clknet_3_9__leaf_clk),"
            " .RN(\\u_regs/net9 ),"))
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_a_missing_file_is_reported(self):
        (self.build / "antifuse_digital_top.lef").unlink()
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("antifuse_digital_top.lef", result.stdout)

    def test_the_selectors_choose_the_build_directory(self):
        names = ("antifuse_digital_top.def", "antifuse_digital_top.lef",
                 "antifuse_digital_top.pnr.report.json", "antifuse_digital_top_routed.v")
        texts = {name: (self.build / name).read_text() for name in names}
        for name in names:
            (self.build / name).unlink()
        for selectors in (("--a2",), ("--n3", "--a2")):
            with self.subTest(selectors=selectors):
                build = self.build.joinpath(*(s[2:] for s in selectors))
                build.mkdir(parents=True)
                for name, text in texts.items():
                    (build / name).write_text(text)
                result = self.check(*selectors)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("bd_detect: input in LEF, DEF and routed netlist", result.stdout)
        # Neither selected build is the one in rtl/pnr itself.
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing", result.stdout)

    def test_usage(self):
        for args in ([], [str(self.build), "--n9"], [str(self.build), "--a2", "--n3"],
                     [str(self.build), "--n3", "--n3"], [str(self.build), "--a2", "--a2"]):
            with self.subTest(args=args):
                result = subprocess.run([sys.executable, "-I", str(SCRIPT), *args],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 2)
                self.assertIn("usage", result.stderr.lower())


if __name__ == "__main__":
    unittest.main()
