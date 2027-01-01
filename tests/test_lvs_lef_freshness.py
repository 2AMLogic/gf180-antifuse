"""Exercise the digital LVS wrapper with two LEFs and a stand-in for klt, on the
post-A2 N = 32 build (a plain run on a pre-A2 build is refused)."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

PNR = Path(__file__).resolve().parents[1] / "rtl/pnr/a2"


class LvsLefFreshnessTests(unittest.TestCase):
    def test_check_rejects_drift_in_each_declared_lef(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pnr = root / "rtl/pnr/a2"
            pnr.mkdir(parents=True)
            runner = root / "rtl/pnr/run_lvs.sh"
            shutil.copy2(PNR.parent / runner.name, runner)
            gds = pnr / "antifuse_digital_top.gds"
            gds.symlink_to(PNR / gds.name)

            request = json.loads((PNR / "antifuse_digital_top.lvs.json").read_text())
            request["layout"]["abstract_cell_lef"] = [
                "$PDK_ROOT/well.lef",
                "local pins.lef",
            ]
            (pnr / "antifuse_digital_top.lvs.json").write_text(json.dumps(request))
            lefs = [root / "well.lef", pnr / "local pins.lef"]
            for lef in lefs:
                lef.write_text(lef.name)

            report = pnr / "antifuse_digital_top.lvs.report.json"
            raw = json.loads((PNR / report.name).read_text())
            raw["provenance"].pop("abstract_cell_lef_sources", None)
            raw["abstract_cell_lef"] = request["layout"]["abstract_cell_lef"]
            (root / "raw.json").write_text(json.dumps(raw))
            klt = root / "klt"
            klt.write_text(
                '#!/bin/sh\nif [ "$2" != "--check" ]; then cat raw.json; fi\n'
            )
            klt.chmod(0o755)
            env = dict(os.environ, KLT_CMD=str(klt), PDK_ROOT=str(root))
            subprocess.run([runner, "--a2"], env=env, check=True)
            subprocess.run([runner, "--a2", "--check"], env=env, check=True)

            for lef in lefs:
                with self.subTest(lef=lef.name):
                    lef.write_text("changed")
                    check = subprocess.run(
                        [runner, "--a2", "--check"], env=env, capture_output=True, check=False
                    )
                    self.assertEqual(check.returncode, 3, check.stderr)
                lef.write_text(lef.name)
