"""Offline unit tests for sim/demo-pump-integration/rail_idle.py (#959)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
from harness.modload import load_module  # noqa: E402

ri = load_module(ROOT / "sim/demo-pump-integration/rail_idle.py", "sim_dpi_rail_idle")


def deck():
    _text, nodes = ri.extraction_for_deck(ri.M.DL.EXTRACTED)
    return ri.build_deck("nominal", "models", nodes, inc_extracted="extracted.spice",
                         inc_pump="charge_pump_hv.spice")


class RailIdleDeck(unittest.TestCase):
    def test_pump_assembly_and_source_share_the_rail(self):
        text = deck()
        body = text[text.index(".subckt shared_rail"):text.index(".ends shared_rail")]
        self.assertIn("XPUMP vdd 0 en pout pgood charge_pump_hv", body)
        self.assertIn("VPUMP_EN en 0 DC 0", body)
        self.assertIn("demo_analog", body)
        self.assertIn("VAM_SRC ext rail_d DC 0", text)

    def test_undriven_copy_has_no_source(self):
        top = deck().split(".ends shared_rail")[1]
        # An E source loads only its two output nodes (fields 1 and 2); the difference monitors merely sense
        # rail_u. Any other element naming rail_u, or an E source driving it, is a connection.
        users = []
        for line in top.splitlines():
            f = line.split()
            if not f or f[0].startswith("."):
                continue
            nodes = f[1:3] if f[0][0].upper() == "E" else f[1:]
            if "rail_u" in nodes:
                users.append(line)
        self.assertEqual(users, ["XU rail_u vdd_u shared_rail"])


class RailIdleJudge(unittest.TestCase):
    def meas(self, isrc, delta):
        lines, _ = ri.monitors()
        vals = {f"{line.split()[0][1:].lower()}_{end}": 0.0 for line in lines for end in ("mx", "mn")}
        return {**vals, "d_isrc": isrc, "u_delta": delta}

    def test_verdicts_apply_the_limits_as_written(self):
        ok = ri.judge(self.meas(50e-6, 0.0))
        self.assertEqual((ok["source_verdict"], ok["idle_verdict"]), ("PASS", "PASS"))
        bad = ri.judge(self.meas(50.1e-6, -1e-6))
        self.assertEqual((bad["source_verdict"], bad["idle_verdict"]), ("FAIL", "FAIL"))


class RailIdleRatingText(unittest.TestCase):
    def results(self, drain, gate):
        def row(name):
            pairs = {p: 0.0 for p in ri.MOS_PAIRS}
            if name == "xkp":
                pairs.update(ds=drain, gs=gate)
            return {"pairs_v": pairs}
        devices = {name: row(name) for name, *_ in ri.MOSFETS}
        return {"nominal": {"devices": devices, "measurements": {"u_vdd": 3.3}}}

    def test_gate_and_drain_statements_follow_the_measured_peaks(self):
        drain, gate = ri.rating_statements(self.results(10.0, 5.398))
        self.assertIn("is **at** the 10 V drain-side rating", drain)
        self.assertIn("5.398 V (`xkp` `gs`, corner `nominal`, where `VDD` is 3.300 V)", gate)
        self.assertIn("**exceeds**", ri.rating_statements(self.results(10.1, 3.0))[0])
        self.assertIn("is below", ri.rating_statements(self.results(9.0, 3.0))[0])


if __name__ == "__main__":
    unittest.main()
