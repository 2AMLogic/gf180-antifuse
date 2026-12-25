"""Offline unit tests for sim/demo-pump-integration/supplier_netlist.py (#958)."""

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

sn = load_module(ROOT / "sim/demo-pump-integration/supplier_netlist.py", "sim_dpi_supplier")
RECORD = sn.THIS_DIR / "records" / f"{sn.RECORD_STEM}.json"


class SupplierNetlistTests(unittest.TestCase):
    def test_vendored_netlist_matches_recorded_sha256(self):
        digest = hashlib.sha256(sn.NETLIST.read_bytes()).hexdigest()
        self.assertEqual(digest, sn.NETLIST_PROVENANCE["sha256"])

    def test_band_result_judges_both_limits(self):
        self.assertEqual(sn.band_result({"vpp_pre": 9.6, "vpp_peak": 10.0}),
                         {"band_miss_v": 0.0, "peak_excess_v": 0.0})
        self.assertEqual(sn.band_result({"vpp_pre": 8.5, "vpp_peak": 10.25}),
                         {"band_miss_v": -1.0, "peak_excess_v": 0.25})
        self.assertEqual(sn.band_result({"vpp_pre": 9.8, "vpp_peak": 9.9})["band_miss_v"], 0.1)

    def test_committed_record_agrees_with_its_log_and_markdown(self):
        record = json.loads(RECORD.read_text())
        parsed = sn.M.parse_log(RECORD.with_suffix(".log").read_text())
        for name, value in record["measurements"].items():
            self.assertEqual(value, parsed[name], name)
        for name, value in sn.band_result(parsed).items():
            self.assertEqual(record[name], value)
        self.assertEqual(RECORD.with_suffix(".md").read_text(), sn.render_markdown(record))


if __name__ == "__main__":
    unittest.main()
