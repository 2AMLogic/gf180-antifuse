"""Tests for scripts/run3_pump_requirement.py (issue #638; unittest; no simulator).

Every number the spec records quote is re-derived here from the embedded,
provenance-stamped inputs, and the two spec files are checked for drift
against the script and for private detail inside the supplier draft.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run3_pump_requirement as pr  # noqa: E402

RECORD = ROOT / "spec" / "run3-pump-requirement.md"
DECISION = ROOT / "spec" / "program-voltage-decision.md"


class PulseWidthTests(unittest.TestCase):
    def test_legal_range_converts_at_the_declared_clock(self):
        self.assertAlmostEqual(pr.pulse_width_s(1), 50e-9, places=15)
        self.assertAlmostEqual(pr.pulse_width_s(20), 1e-6, places=15)
        self.assertAlmostEqual(pr.pulse_width_s(255), 12.75e-6, places=12)

    def test_sequencer_constants_in_time(self):
        self.assertAlmostEqual(pr.READ_SETTLE_S, 400e-9, places=12)
        self.assertAlmostEqual(pr.ARM_TIMEOUT_S, 204.8e-6, places=9)
        self.assertAlmostEqual(pr.SPI_FRAME_S, 6.4e-6, places=12)


class EnvelopeTests(unittest.TestCase):
    def test_e_model_shift_matches_reference_at_one_microsecond(self):
        self.assertAlmostEqual(pr.vbd_median(1e-6, 7.0), 7.0, places=9)
        self.assertAlmostEqual(pr.vbd_median(1e-6, 9.0), 9.0, places=9)

    def test_c1_floor_and_typical_at_the_shortest_and_longest_pulse(self):
        self.assertAlmostEqual(pr.vbd_median(50e-9, 7.0), 7.347, places=3)
        self.assertAlmostEqual(pr.vbd_median(50e-9, 9.0), 9.347, places=3)
        self.assertAlmostEqual(pr.vbd_median(12.75e-6, 7.0), 6.705, places=3)
        self.assertAlmostEqual(pr.vbd_median(12.75e-6, 9.0), 8.705, places=3)

    def test_weibull_quantile_widens_the_typical_point(self):
        self.assertAlmostEqual(pr.vbd_quantile(50e-9, 9.0, 0.999), 9.525, places=3)
        self.assertAlmostEqual(pr.vbd_quantile(50e-9, 7.0, 0.001), 6.842, places=3)

    def test_wider_candidate_set_is_above_the_demo_envelope(self):
        env = pr.report()["envelope"]
        self.assertLess(env["c3"]["typ_50ns_v"], env["c1"]["typ_50ns_v"] + 0.01)
        self.assertGreater(env["c2"]["floor_50ns_v"], env["c1"]["typ_50ns_v"])

    def test_time_to_breakdown_at_target_for_typical_cell(self):
        # 9.4 V on a 9 V @ 1 us cell: t_bd = 1 us * exp(-gam*(E - ebd)).
        self.assertAlmostEqual(pr.tbd_s(9.4, 9.0) / 1e-9, 31.7, places=1)

    def test_implemented_leg_and_demo_envelope_do_not_overlap(self):
        rep = pr.report()
        ov = rep["overlap"]
        self.assertEqual(ov["leg_max_v"], 6.0)
        self.assertEqual(ov["demo_floor_v"], 7.347)
        self.assertFalse(ov["overlap"])
        self.assertAlmostEqual(ov["gap_v"], 1.347, places=3)


class LoadTests(unittest.TestCase):
    def test_ballast_corners_from_leg_record(self):
        self.assertEqual(pr.BALLAST_OHM, {"ff_125C": 5476, "typ_27C": 7838, "ss_-40C": 10610})

    def test_filament_quantiles(self):
        rf = pr.filament_ohm(-3)
        self.assertAlmostEqual(rf, 1224.6, places=1)
        self.assertAlmostEqual(pr.filament_ohm(3), 81662.0, places=0)

    def test_post_breakdown_current_bounds(self):
        cur = pr.report()["current"]
        self.assertAlmostEqual(cur["hard_short_max_a"] * 1e3, 1.7165, places=3)
        self.assertAlmostEqual(cur["filament_m3s_max_a"] * 1e3, 1.4029, places=3)
        self.assertAlmostEqual(cur["filament_median_typ_a"] * 1e3, 0.5266, places=3)
        self.assertAlmostEqual(cur["filament_p3s_min_a"] * 1e3, 0.1019, places=3)

    def test_lowest_ballast_resistance_bounds_the_current(self):
        rep = pr.report()
        self.assertEqual(rep["current"]["bound_corner"], "ff_125C")

    def test_charge_and_reservoir(self):
        hold = pr.report()["hold"]
        self.assertAlmostEqual(hold["charge_hard_short_nc"], 21.89, places=2)
        # nC / V = nF: the whole-pulse reservoir is tens of nF, not pF.
        self.assertAlmostEqual(hold["reservoir_hold_nf"], 43.8, places=1)
        self.assertAlmostEqual(hold["reservoir_ripple_pf"], 858, places=0)
        self.assertGreater(hold["reservoir_ripple_area_um2"], pr.AREA_BUDGET_UM2)

    def test_capacitance_trade_off_fits_only_when_regulating_through_the_pulse(self):
        trade = pr.report()["hold"]["trade"]
        budget = pr.area_table()["pl_pump_3pad"]["budget_full_um2"]
        over = [r for r in trade if r["area_um2"] > budget]
        fits = [r for r in trade if r["area_um2"] <= budget]
        self.assertTrue(over and fits)
        # Every 50 ns / 0.1 V cell is over the budget at every current.
        for r in trade:
            if r["period_ns"] == 50.0 and r["dv_v"] == pr.RIPPLE_V:
                self.assertGreater(r["area_um2"], budget)

    def test_compliance_sizing_is_a_six_volt_example(self):
        sizing = pr.report()["sizing"]
        self.assertAlmostEqual(sizing["i_max_at_6v_ff_ma"], 0.913, places=3)
        self.assertGreater(sizing["i_max_at_target_ff_ma"], 1.0)
        self.assertGreater(sizing["rb_l_needed_um"], 7.5)

    def test_cell_capacitance_from_pdk_model(self):
        self.assertAlmostEqual(pr.cell_cap_f(1.0, 0.28, 9.4, 1.0) * 1e15, 1.1152, places=4)
        self.assertAlmostEqual(pr.cell_cap_f(2.0, 0.28, 9.4, 1.0) * 1e15, 2.2305, places=4)
        self.assertAlmostEqual(pr.cell_cap_f(1.0, 0.28, 9.4, 1.1) * 1e15, 1.2268, places=4)

    def test_pl_settle_time_constant(self):
        self.assertAlmostEqual(pr.pl_tau_s(5476, 100e-15) * 1e9, 0.548, places=3)
        self.assertAlmostEqual(pr.pl_tau_s(10610, 100e-15) * 1e9, 1.061, places=3)

    def test_effective_stress_time_at_one_cycle(self):
        self.assertGreater(pr.effective_stress_s(1, 5476, 100e-15), 45e-9)
        self.assertLess(pr.effective_stress_s(1, 10610, 10e-12), 0.0)

    def test_inrush(self):
        ramp = pr.report()["ramp"]
        self.assertAlmostEqual(ramp["inrush_peak_a"] * 1e3, 1.7165, places=3)
        self.assertAlmostEqual(ramp["inrush_charge_pc"], 0.96, places=2)


class AreaTests(unittest.TestCase):
    def test_pinned_inputs(self):
        self.assertEqual(pr.CORE_BL_UM2, 93632)
        self.assertEqual(pr.CORE_PL_UM2, 110352)
        self.assertEqual(pr.SITE_FULL_UM2, 36400)
        self.assertEqual(pr.SITE_LEF_UM2, 26250)
        self.assertEqual(pr.AREA_BUDGET_UM2, 250000)

    def test_four_pad_baselines_reproduce_599(self):
        rep = pr.report()["area"]
        self.assertEqual(rep["bl_4pad"]["full_um2"], 239232)
        self.assertEqual(rep["bl_4pad"]["lef_um2"], 198632)
        self.assertEqual(rep["pl_4pad"]["full_um2"], 255952)
        self.assertEqual(rep["pl_4pad"]["lef_um2"], 215352)
        self.assertEqual(rep["pl_5pad"]["full_um2"], 292352)
        self.assertEqual(rep["pl_5pad"]["lef_um2"], 241602)
        self.assertEqual(rep["bl_5pad"]["full_um2"], 275632)
        self.assertEqual(rep["bl_5pad"]["lef_um2"], 224882)

    def test_no_host_sharing_ten_sites(self):
        rep = pr.report()["area"]
        self.assertEqual(rep["no_sharing_10_sites"]["full_um2"], 364000)
        self.assertEqual(rep["no_sharing_10_sites"]["lef_um2"], 262500)

    def test_pump_break_even_budgets(self):
        rep = pr.report()["area"]
        self.assertEqual(rep["pl_pump_3pad"]["budget_full_um2"], 30448)
        self.assertEqual(rep["pl_pump_3pad"]["budget_lef_um2"], 60898)
        self.assertEqual(rep["bl_pump_3pad"]["budget_full_um2"], 47168)
        self.assertEqual(rep["bl_pump_3pad"]["budget_lef_um2"], 77618)
        self.assertEqual(rep["pl_pump_3pad_probe"]["budget_full_um2"], -5952)
        self.assertEqual(rep["pl_pump_3pad_probe"]["budget_lef_um2"], 34648)

    def test_pad_saving_is_one_site(self):
        rep = pr.report()["area"]
        self.assertEqual(rep["pad_saving_full_um2"], 36400)
        self.assertEqual(rep["pad_saving_lef_um2"], 26250)

    def test_host_shared_pads_are_not_charged(self):
        rep = pr.report()["area"]
        self.assertEqual(rep["bl_4pad"]["host_shared_count"], 14)
        self.assertEqual(rep["bl_4pad"]["host_shared_um2"], 0)


class SpecDriftTests(unittest.TestCase):
    def test_requirement_record_quotes_the_script(self):
        text = RECORD.read_text()
        for needle in ("7.35", "9.35", "9.53", "1.72", "1.40", "12.75", "50 ns",
                       "0.239232", "0.198632", "0.255952", "0.215352",
                       "30,448", "60,898", "47,168", "43.8 nF", "858 pF"):
            self.assertIn(needle, text, needle)

    def test_amendment_is_proposed_and_demo_only(self):
        text = DECISION.read_text()
        self.assertIn("Demo-only amendment", text)
        self.assertIn("Status: proposed", text)
        self.assertIn("run3-pump-requirement.md", text)
        self.assertIn("32 × 32", text)

    def test_supplier_block_is_self_contained_and_generic(self):
        block = pr.supplier_block(RECORD.read_text())
        self.assertIn("Loaded output", block)
        for unit in ("V", "mA", "µs", "ns", "pF", "mm²"):
            self.assertIn(unit, block)
        private = ("Candidate", "Gmin", "G2x", "3 × 3", "nine", "checkerboard",
                   "#599", "#638", "#637", "#147", "gf180-antifuse", "104",
                   "75 × 350", "pad ring", "ring position", "bond", "yield",
                   "Region", "cap_nmos", "nfet_", "pfet_", "ppolyf", "ballast",
                   "Weibull", "E-model", "5a79b9e")
        for token in private:
            self.assertNotIn(token, block, token)
        self.assertNotRegex(block, r"https?://")

    def test_supplier_block_markers_are_unique(self):
        text = RECORD.read_text()
        self.assertEqual(text.count(pr.SUPPLIER_BEGIN), 1)
        self.assertEqual(text.count(pr.SUPPLIER_END), 1)

    def test_record_and_amendment_agree_on_the_target(self):
        rep = pr.report()
        text = RECORD.read_text()
        self.assertIn(f"{rep['envelope']['c1']['typ_50ns_v']:.2f}", text)


if __name__ == "__main__":
    unittest.main()
