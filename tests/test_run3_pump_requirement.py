"""Tests for scripts/run3_pump_requirement.py (issue #638; unittest; no simulator).

Every number the spec records quote is re-derived here from the embedded,
provenance-stamped inputs, and the two spec files are checked for drift
against the script and for private detail inside the supplier draft.
"""
import csv
import itertools
import re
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
        self.assertEqual(ov["loaded_min_v"], 9.5)
        self.assertFalse(ov["overlap"])
        self.assertAlmostEqual(ov["gap_v"], 3.5, places=3)

    def test_prior_nominal_missed_the_typical_cell(self):
        # 9.4 - 0.1 V band - 10 uA * 10610 ohm = 9.1939 V at the cell: 187.8 ns > 50 ns.
        self.assertAlmostEqual(pr.tbd_s(9.1939, 9.0) * 1e9, 187.8, places=1)
        c1 = pr.report()["envelope"]["c1"]
        self.assertAlmostEqual(c1["tbd_typ_at_prior_nominal_ns"], 187.8, places=1)
        self.assertGreater(c1["tbd_typ_at_prior_nominal_ns"], 50.0)


class LoadedEnvelopeTests(unittest.TestCase):
    def test_derivation_matches_the_review_arithmetic(self):
        lo = pr.loaded_envelope()
        self.assertAlmostEqual(lo["leak_drop_v"], 0.1061, places=4)
        # 9.347 V at 50 ns, no edge loss, plus drop and band = the review's 9.553 V.
        self.assertAlmostEqual(pr.vbd_median(50e-9, 9.0) + lo["leak_drop_v"] + pr.RIPPLE_V, 9.553, places=3)
        # With the 90 % PL settle charged the exact need is slightly higher.
        self.assertGreater(lo["pin_min_exact_typ_v"], 9.553)
        self.assertAlmostEqual(lo["pin_min_exact_typ_v"], 9.559, places=3)
        self.assertAlmostEqual(lo["pin_min_exact_high_v"], 9.737, places=3)

    def test_set_points_and_ranges(self):
        lo = pr.loaded_envelope()
        self.assertEqual((lo["v_nom_v"], lo["v_pin_lo_v"], lo["v_pin_hi_v"]), (9.6, 9.5, 9.7))
        self.assertEqual((lo["v_nom_high_v"], lo["v_pin_lo_high_v"], lo["v_pin_max_ss_v"]), (9.75, 9.65, 9.85))
        self.assertAlmostEqual(lo["overshoot_margin_v"], 0.15, places=6)

    def test_set_point_is_the_smallest_step_that_covers_the_cell(self):
        lo = pr.loaded_envelope()
        self.assertGreaterEqual(lo["v_nom_v"], lo["pin_min_exact_typ_v"])
        self.assertLess(lo["v_nom_v"] - pr.SETPOINT_STEP_V, lo["pin_min_exact_typ_v"])
        self.assertGreaterEqual(lo["v_nom_high_v"], lo["pin_min_exact_high_v"])
        self.assertLess(lo["v_nom_high_v"] - pr.SETPOINT_STEP_V, lo["pin_min_exact_high_v"])

    def test_lowest_guaranteed_cell_voltage_breaks_down_inside_the_effective_pulse(self):
        lo = pr.loaded_envelope()
        t_eff = lo["t_eff_ns"] * 1e-9
        self.assertLess(pr.tbd_s(lo["cell_min_typ_v"], 9.0), t_eff)
        self.assertLess(pr.tbd_s(lo["cell_min_high_v"], 9.0, 0.999), t_eff)

    def test_range_stays_under_the_clamp(self):
        lo = pr.loaded_envelope()
        self.assertLess(lo["v_pin_max_ss_v"], pr.V_CLAMP_V)


class LoadTests(unittest.TestCase):
    def test_ballast_corners_from_leg_record(self):
        self.assertEqual(pr.BALLAST_OHM, {"ff_125C": 5476, "typ_27C": 7838, "ss_-40C": 10610})

    def test_filament_quantiles(self):
        rf = pr.filament_ohm(-3)
        self.assertAlmostEqual(rf, 1224.6, places=1)
        self.assertAlmostEqual(pr.filament_ohm(3), 81662.0, places=0)

    def test_post_breakdown_current_bounds(self):
        cur = pr.report()["current"]
        self.assertEqual(cur["v_bound_v"], 9.85)
        self.assertAlmostEqual(cur["hard_short_max_a"] * 1e3, 1.7988, places=3)
        self.assertAlmostEqual(cur["filament_m3s_max_a"] * 1e3, 1.4700, places=3)
        self.assertAlmostEqual(cur["filament_median_typ_a"] * 1e3, 0.5522, places=3)
        self.assertAlmostEqual(cur["filament_p3s_min_a"] * 1e3, 0.1067, places=3)
        self.assertLessEqual(cur["hard_short_max_a"], 1.8e-3)

    def test_lowest_ballast_resistance_bounds_the_bypassed_limiter_fault(self):
        rep = pr.report()
        self.assertEqual(rep["current"]["bound_corner"], "ff_125C")

    def test_latched_pl_peaks_and_access_limited_demo_current(self):
        cur = pr.report()["current"]
        peaks = cur["pl_sweep_peaks_a"]
        self.assertEqual([round(peaks[r] * 1e6, 3) for r in pr.PL_RECORDS],
                         [105.950, 112.920, 105.777])
        self.assertAlmostEqual(cur["demo_peaks_a"]["hold"] * 1e6, 263.897, places=3)
        self.assertAlmostEqual(cur["demo_peaks_a"]["higher_wl"] * 1e6, 340.009, places=3)
        self.assertAlmostEqual(cur["hold_a"] * 1e6, 270)
        self.assertLess(cur["hold_a"], cur["demo_peaks_a"]["higher_wl"])
        self.assertLess(cur["hold_a"], cur["hard_short_max_a"])

    def test_charge_and_reservoir(self):
        hold = pr.report()["hold"]
        self.assertAlmostEqual(hold["charge_nc"], 3.4425)
        self.assertAlmostEqual(hold["reservoir_hold_nf"], 6.885)
        self.assertAlmostEqual(hold["reservoir_ripple_pf"], 135)

    def test_capacitor_area_at_both_switched_load_regulation_bands(self):
        rep = pr.report()
        tight = rep["mim"]["50ns_0.1v"]
        loose = rep["mim"]["50ns_1v"]
        budget = rep["area"]["pl_pump_3pad"]["budget_full_um2"]
        self.assertEqual(tight["area_1f0_um2"], 135000)
        self.assertGreater(tight["area_1f0_um2"], budget)
        self.assertAlmostEqual(budget - loose["area_1f0_um2"], 16948)
        self.assertAlmostEqual(budget - loose["area_2f0_stack_um2"], 3448)

    def test_compliance_sizing_is_a_six_volt_example(self):
        sizing = pr.report()["sizing"]
        self.assertAlmostEqual(sizing["i_max_at_6v_ff_ma"], 0.913, places=3)
        self.assertGreater(sizing["i_max_at_target_ff_ma"], 1.0)
        self.assertGreater(sizing["rb_l_needed_um"], 7.5)

    def test_cell_capacitance_from_pdk_model(self):
        # PL-driven: CN = 0 V, PL = +9.4 V, XC1 CN PL -> v(1,2) = -9.4 V (depletion).
        self.assertAlmostEqual(pr.cell_cap_f(1.0, 0.28, -9.4, 1.0) * 1e15, 0.00644, places=5)
        self.assertAlmostEqual(pr.cell_cap_f(2.0, 0.28, -9.4, 1.0) * 1e15, 0.01288, places=5)
        # PDK corners: ff 0.9, ss 1.1.
        self.assertEqual(pr.CAP_CORNER, {"ff": 0.9, "typ": 1.0, "ss": 1.1})
        self.assertAlmostEqual(pr.cell_cap_f(1.0, 0.28, -9.4, pr.CAP_CORNER["ff"]) * 1e15, 0.005796, places=6)
        self.assertAlmostEqual(pr.cell_cap_f(1.0, 0.28, -9.4, pr.CAP_CORNER["ss"]) * 1e15, 0.007084, places=6)
        # The opposite (accumulation) polarity is the old ~1 fF figure, an upper bound only.
        self.assertAlmostEqual(pr.cell_cap_f(1.0, 0.28, 9.4, 1.0) * 1e15, 1.1152, places=4)
        self.assertGreater(pr.cell_cap_f(1.0, 0.28, 9.4) / pr.cell_cap_f(1.0, 0.28, -9.4), 100)

    def test_ramp_rows_use_the_pl_driven_capacitance(self):
        ramp = pr.report()["ramp"]
        self.assertAlmostEqual(ramp["c_cell_f"]["Gmin"] * 1e15, 0.00644, places=5)
        self.assertAlmostEqual(ramp["c_cell_ss_f"]["G2x"] * 1e15, 0.014168, places=6)
        self.assertAlmostEqual(ramp["c_pl_f"] * 1e15, 100.01417, places=4)
        self.assertAlmostEqual(ramp["c_cell_accum_f"]["Gmin"] * 1e15, 1.1152, places=4)
        self.assertAlmostEqual(ramp["startup_i_1us_a"] * 1e6, 0.96, places=2)

    def test_discharge_is_bounded_from_the_highest_plate_voltage(self):
        dis = pr.report()["discharge"]
        self.assertAlmostEqual(dis["100 fF"]["r_max_at_clamp_ohm"] / 1e3, 868.6, places=1)
        self.assertAlmostEqual(dis["1 pF"]["r_max_at_clamp_ohm"] / 1e3, 86.86, places=2)
        self.assertAlmostEqual(dis["10 pF"]["r_max_at_clamp_ohm"] / 1e3, 8.686, places=3)
        for label in ("100 fF", "1 pF", "10 pF"):
            d = dis[label]
            self.assertLess(d["r_max_at_clamp_ohm"], d["r_max_at_bound_ohm"])
            self.assertLess(d["r_max_at_bound_ohm"], d["r_max_at_nominal_ohm"])
        # The superseded 1 Mohm at 100 fF leaves 0.183 V from the clamp: above the 0.1 V target.
        self.assertGreater(dis["residual_1mohm_100ff_at_clamp_v"], pr.V_READ_RESIDUAL_V)
        self.assertAlmostEqual(9.4 * 2.718281828459045 ** -4, 0.172, places=3)
        self.assertGreater(1e6, dis["100 fF"]["r_max_at_clamp_ohm"])

    def test_repetition_follows_legal_traffic_not_a_fixed_duty(self):
        rp = pr.report()["repetition"]
        self.assertAlmostEqual(rp["min_off_us"], 6.4, places=6)
        self.assertLess(rp["min_off_us"] * 1e3, rp["bench_off_ns"])
        self.assertAlmostEqual(rp["max_duty"], 0.666, places=3)
        self.assertGreater(rp["max_duty"], 0.5)

    def test_pl_settle_time_constant(self):
        self.assertAlmostEqual(pr.pl_tau_s(5476, 100e-15) * 1e9, 0.548, places=3)
        self.assertAlmostEqual(pr.pl_tau_s(10610, 100e-15) * 1e9, 1.061, places=3)

    def test_effective_stress_time_at_one_cycle(self):
        self.assertGreater(pr.effective_stress_s(1, 5476, 100e-15), 45e-9)
        self.assertLess(pr.effective_stress_s(1, 10610, 10e-12), 0.0)

    def test_inrush(self):
        ramp = pr.report()["ramp"]
        self.assertAlmostEqual(ramp["inrush_peak_a"] * 1e3, 1.7988, places=3)
        self.assertAlmostEqual(ramp["inrush_charge_pc"], 0.985, places=3)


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

    def test_capacitor_options_are_conditional_and_the_stack_is_a_quarter_density(self):
        self.assertEqual(pr.MIM_6V_STACK_FF_PER_UM2, pr.MIM_6V_FF_PER_UM2 / 4)
        mim = pr.report()["mim"]
        for key in ("5ns_1v", "50ns_1v"):
            self.assertAlmostEqual(mim[key]["area_2f0_stack_um2"], 2 * mim[key]["area_1f0_um2"], places=6)
        budget = pr.area_table()["pl_pump_3pad"]["budget_full_um2"]
        kept = pr.area_table()["pl_pump_3pad_probe"]["budget_full_um2"]
        self.assertLess(mim["5ns_1v"]["area_2f0_stack_um2"], budget)
        self.assertLess(kept, 0)   # the kept-pad fallback is over budget before the pump
        self.assertEqual(kept, -5952)

    def test_host_shared_pads_are_not_charged(self):
        rep = pr.report()["area"]
        self.assertEqual(rep["bl_4pad"]["host_shared_count"], 14)
        self.assertEqual(rep["bl_4pad"]["host_shared_um2"], 0)


def one(text, pattern, what):
    """The groups of the single match of pattern in text; fail if absent or repeated."""
    found = re.findall(pattern, text)
    assert len(found) == 1, f"{what}: expected exactly one match of {pattern!r}, got {len(found)}"
    return tuple(float(g) for g in (found[0] if isinstance(found[0], tuple) else (found[0],)))


def table_row(text, label):
    rows = [line for line in text.splitlines() if line.startswith(f"| {label}")]
    assert len(rows) == 1, f"{label}: {len(rows)} rows"
    return rows[0]


class SpecDriftTests(unittest.TestCase):
    """The supplier rows and the amendment are compared with the calculation field by field.

    Each requirement is read from its own row or sentence, so changing any one
    value in either document (or in the script) fails exactly one assertion.
    """

    def setUp(self):
        self.rep = pr.report()
        self.req = self.rep["requirement"]
        self.record = RECORD.read_text()
        self.block = pr.supplier_block(self.record)
        self.amend = " ".join(DECISION.read_text().split("## Demo-only amendment", 1)[1].split())

    # -- supplier rows ------------------------------------------------------
    def test_supplier_loaded_output_row(self):
        row = table_row(self.block, "**Loaded output**")
        q = self.req
        self.assertEqual(one(row, r"Nominal \*\*([\d.]+) V\*\*", "nominal"), (q["v_nom_v"],))
        self.assertEqual(one(row, r"loaded output \*\*([\d.]+) V to ([\d.]+) V\*\*", "range"),
                         (q["v_pin_lo_v"], q["v_pin_hi_v"]))
        self.assertEqual(one(row, r"nominal \*\*([\d.]+) V\*\* \(\*\*([\d.]+) V to ([\d.]+) V\*\*\)", "high"),
                         (q["v_nom_high_v"], q["v_pin_lo_high_v"], q["v_pin_max_ss_v"]))
        self.assertEqual(one(row, r"Clamp \*\*≤ ([\d.]+) V\*\*", "clamp"), (q["v_clamp_v"],))

    def test_supplier_load_rows(self):
        q, ramp = self.req, self.rep["ramp"]
        row = table_row(self.block, "Regulation, switched load")
        self.assertEqual(one(row, r"0 to ([\d.]+) mA", "step current"), (q["i_hold_ma"],))
        self.assertEqual(one(row, r"within \*\*([\d.]+) µs\*\* of load release", "recovery"),
                         (round(q["recovery_us"], 1),))
        load = table_row(self.block, "Load by phase")
        self.assertEqual(one(load, r"0 → ([\d.]+) mA", "hold current"), (q["i_hold_ma"],))
        self.assertEqual(one(load, r"charge ≤ ([\d.]+) nC", "charge"), (float(q["q_hold_nc"]),))
        self.assertGreaterEqual(q["q_hold_nc"], self.rep["hold"]["charge_nc"])
        self.assertGreaterEqual(q["i_hold_ma"], self.rep["current"]["hold_a"] * 1e3)
        self.assertEqual(one(load, r"([\d.]+) µA over a 1 µs rise", "startup"),
                         (round(ramp["startup_i_1us_a"] * 1e6, 2),))
        self.assertEqual(one(load, r"([\d.]+) pC", "inrush charge"), (round(ramp["inrush_charge_pc"] + 1e-9, 2),))
        self.assertEqual(one(load, r"inrush: ≤ ([\d.]+) mA", "inrush"), (round(ramp["inrush_peak_a"] * 1e3, 1),))

    def test_supplier_repetition_footprint_and_enable_rows(self):
        q, rp = self.req, self.rep["repetition"]
        rep_row = table_row(self.block, "Repetition")
        self.assertEqual(one(rep_row, r"up to (\d+) % duty", "duty"), (round(rp["max_duty"] * 100),))
        self.assertEqual(one(rep_row, r"([\d.]+) µs off", "off"), (round(rp["min_off_us"], 1),))
        self.assertEqual(one(table_row(self.block, "Footprint"), r"≤ ([\d.]+) mm²", "footprint"),
                         (q["footprint_mm2"],))
        enable = table_row(self.block, "Enable to settled")
        self.assertEqual(one(enable, r"≤ \*\*([\d.]+) µs\*\* from EN high", "settle"),
                         (round(self.rep["timing"]["spi_frame_us"], 1),))
        self.assertEqual(one(enable, r"≤ \*\*([\d.]+) µs\*\* if a settled flag", "flag"),
                         (round(self.rep["timing"]["arm_timeout_us"], 1),))

    def test_footprint_target_matches_the_pad_dropped_budget(self):
        budget_mm2 = self.rep["area"]["pl_pump_3pad"]["budget_full_um2"] / 1e6
        self.assertLessEqual(self.req["footprint_mm2"], budget_mm2 + 1e-9)
        self.assertAlmostEqual(self.req["footprint_mm2"], 0.030, places=3)

    # -- amendment ----------------------------------------------------------
    def test_amendment_quotes_the_same_requirement(self):
        q, a = self.req, self.amend
        self.assertEqual(one(a, r"loaded `VPP` of \*\*([\d.]+) V to ([\d.]+) V", "range"),
                         (q["v_pin_lo_v"], q["v_pin_hi_v"]))
        self.assertEqual(one(a, r"\(nominal ([\d.]+) V; ([\d.]+) V to ([\d.]+) V, nominal ([\d.]+) V,", "set points"),
                         (q["v_nom_v"], q["v_pin_lo_high_v"], q["v_pin_max_ss_v"], q["v_nom_high_v"]))
        self.assertEqual(one(a, r"clamp ≤ ([\d.]+) V,", "clamp"), (q["v_clamp_v"],))
        self.assertEqual(one(a, r"([\d.]+) mA for 12\.75 µs", "current"), (q["i_hold_ma"],))
        self.assertEqual(one(a, r"within ([\d.]+) µs of load release", "recovery"), (round(q["recovery_us"], 1),))
        self.assertEqual(one(a, r"footprint ≤ ([\d.]+) mm²", "footprint"), (q["footprint_mm2"],))
        self.assertEqual(one(a, r"\(gap ([\d.]+) V\)", "gap"), (self.rep["overlap"]["gap_v"],))

    def test_amendment_carries_the_pad_condition(self):
        kept = self.rep["area"]["pl_pump_3pad_probe"]
        self.assertEqual(kept["budget_full_um2"], -5952)
        self.assertIn(f"{-kept['budget_full_um2']:,} µm² over budget at full pitch", self.amend)
        self.assertIn(f"{kept['budget_lef_um2']:,} µm² of room under the LEF", self.amend)
        self.assertIn("only with the pad dropped", self.amend)

    # -- record structure ---------------------------------------------------
    def test_record_quotes_the_script_tables(self):
        text, q = self.record, self.req
        for needle in (f"{q['v_nom_v']:.2f} V", f"{q['v_pin_lo_v']:.2f} V to {q['v_pin_hi_v']:.2f} V",
                       f"{q['v_pin_lo_high_v']:.2f} V to {q['v_pin_max_ss_v']:.2f} V",
                       "9.353 V", "9.559 V", "9.737 V", "47.56 ns", "187.8 ns",
                       "0.239232", "0.198632", "0.255952", "0.215352",
                       "30,448", "60,898", "47,168", "6.885 nF", "135 pF",
                       "868.6 kΩ", "86.9 kΩ", "8.7 kΩ", "0.0064 fF", "6.4 µs"):
            self.assertIn(needle, text, needle)

    def test_endpoint_matrix_preserves_successes_and_negative_controls(self):
        path = pr.SIM / "run3-pump-requirement" / "corners" / pr.ENDPOINT_RECORD / "endpoints.csv"
        with path.open() as stream:
            rows = list(csv.DictReader(stream))
        scenarios = {"median", "upper", "control", "upper_100ff", "hold", "higher_wl"}
        corners = {("typical", "typical"), ("ff", "ff"), ("ss", "ss"), ("fs", "ff"), ("sf", "ss")}
        grid = set(itertools.product(corners, (-40, 27, 125), (1, 2), scenarios))
        observed = {((r["mos"], r["moscap"]), int(r["temp_c"]), int(r["wcap_um"]), r["case"])
                    for r in rows}
        self.assertEqual(observed, grid)
        self.assertEqual(len(rows), len(grid))
        for width in ("1", "2"):
            for case, expected in (("median", 15), ("upper", 15), ("upper_100ff", 5)):
                states = [float(r["state"]) for r in rows if (r["wcap_um"], r["case"]) == (width, case)]
                self.assertEqual(sum(s >= 0.99 for s in states), expected)
        self.assertTrue(all(float(r["state"]) <= 0.01 for r in rows if r["case"] == "control"))

    def test_mc_counts_and_intervals_match_the_committed_region_i_run(self):
        campaign = (pr.SIM / "programming-yield/records/20261013-200244-7932822.md").read_text()
        minimum = campaign.split("### Candidate 1 / Region I, access sizing `min`")[1].split("###")[0]
        pooled = [line.split("|") for line in minimum.splitlines() if "**all PVT pooled**" in line]
        self.assertEqual(len(pooled), 5)
        for row in pooled:
            pin, width = float(row[2]), float(row[3])
            total, success = int(row[5]), int(row[6])
            fraction = row[8].strip().strip("*")
            interval = row[9].strip()
            self.assertIn(f"| {pin:.2f} V | {width:g} µs | {success}/{total} | {fraction} {interval} |",
                          self.record)

    def test_record_prints_the_corrected_e_model_sign(self):
        self.assertIn("V_bd(t) = V_bd(1 µs) − (tox / γ) · ln(t / 1 µs)", self.record)
        self.assertNotIn("V_bd(t) = V_bd(1 µs) + (tox / γ)", self.record)

    def test_amendment_is_proposed_and_demo_only(self):
        text = DECISION.read_text()
        self.assertIn("Demo-only amendment", text)
        self.assertIn("Status: proposed", text)
        self.assertIn("run3-pump-requirement.md", text)
        self.assertIn("32 × 32", text)

    def test_supplier_block_is_self_contained_and_generic(self):
        block = self.block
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
        self.assertEqual(self.record.count(pr.SUPPLIER_BEGIN), 1)
        self.assertEqual(self.record.count(pr.SUPPLIER_END), 1)


if __name__ == "__main__":
    unittest.main()
