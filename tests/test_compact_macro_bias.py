"""Offline checks for the compact macro rating and drop experiment."""

import contextlib
import io
import json
import math
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "sim"))
from harness import corners, deck_runner, klt, pdk
from harness.modload import load_module

bias = load_module(ROOT / "sim/compact-macro-bias/run_experiment.py", "compact_bias")
record = load_module(ROOT / "sim/compact-macro-bias/record.py", "compact_bias_record")
table_mismatches = load_module(ROOT / "scripts/check_markdown_tables.py", "markdown_tables").mismatches
VARIANT = "/models/gf180mcuD"
DECKS = len(bias.KINDS) * len(corners.MOS_CORNERS)
PROV = {
    "run": "test",
    "dirty": True,
    "klt": "test",
    "backend": "local",
    "revision": "x",
    "driver": "x",
    "models": {},
}


class CompactBias(unittest.TestCase):
    def test_supply_includes_every_idle_driver_and_one_bleeder(self):
        values = {"s4_feed": 5, "s4_ufeed": 2, "s4_bleeder": 3}
        self.assertEqual(record.dc_total(values, 4), 5 + 511 * 2 + 3)

    def test_ledger_preserves_failed_and_missing_results(self):
        results = {}
        for kind in bias.KINDS:
            _, request, limits = bias.deck("ss", kind, VARIANT)
            results[kind] = bias.decode(request, limits, {"corners": []})
        results["dc"][0]["status"] = "incomplete"
        text = record.render(PROV, results, limits, [], {})
        self.assertIn("| dc | 0 | 0 | 48 | 48 |", text)
        self.assertEqual(text.count(" / ".join(["missing"] * len(bias.KINDS))), 47)
        self.assertIn(
            "incomplete / " + " / ".join(["missing"] * (len(bias.KINDS) - 1))
            + " | " + " | ".join(["—"] * 14)
            + " |",
            text,
        )
        self.assertIn("| bit_db | 10 | " + " | ".join(["—"] * 10) + " |", text)

    def test_unverified_worker_pdk_is_not_counted(self):
        def env(*states):
            fleet = [
                {"worker_environment": {"pdk_stamp_comparison": {"status": x}}}
                for x in states
            ]
            return {"remote": {"fleet": fleet}}

        self.assertEqual(bias.worker_pdk(env("match", "match")), "match")
        self.assertEqual(bias.worker_pdk(env("match", "mismatch")), "mismatch")
        self.assertEqual(bias.worker_pdk(env("not_comparable")), "not_comparable")
        self.assertEqual(bias.worker_pdk({"remote": {"fleet": [None]}}), "missing")
        for absent in ({}, {"remote": {}}, {"remote": {"worker_environment": {}}}):
            self.assertEqual(bias.worker_pdk(absent), "missing")

        results = {}
        for kind in bias.KINDS:
            _, request, limits = bias.deck("ss", kind, VARIANT)
            self.assertIs(request["options"]["require_pdk_match"], True)
            local = bias.deck("ss", kind, VARIANT, "local")[1]
            self.assertNotIn("require_pdk_match", local["options"])
            results[kind] = bias.decode(request, limits, {"corners": []})
        row = results["lossb"][0]
        row.update(status="pass", values={}, over=[])
        results["lossb"] = bias.unverified(results["lossb"], "mismatch")
        text = record.render(PROV, results, limits, [], {})
        self.assertIn("| lossb | 0 | 0 | 48 | 48 |", text)
        self.assertIn("lossb-ss (mismatch)", text)

    def test_drop_counts_all_peers_and_access_voltage(self):
        results = {}
        for kind in bias.KINDS:
            _, request, limits = bias.deck("ss", kind, VARIANT)
            rows = bias.decode(request, limits, {"corners": []})
            row = next(
                r for r in rows if (r["vdd"], r["vpp"], r["temp"]) == (3, 8.5, 85)
            )
            results[kind] = [row]
            if kind == "dc":
                values = dict.fromkeys((m["name"] for m in request["measurements"]), 0)
                values.update(
                    s4_well=3e-12,
                    s4_peerpl=2e-12,
                    s4_ball=50e-12,
                    s4_seloss=1e-6,
                    s4_rloss=5e-6,
                    s4_drop=6e-6,
                    s4_cn=2e-6,
                )
                row.update(values=values, status="pass")
        text = record.render(PROV, results, limits, [], {})
        # 50 - 3 - 21 × 2 = 5 pA at the clamp, and 6 + 2 = 8 µV lost at the oxide.
        self.assertIn("| ss | 3.0 | 21 | 0 | 2 | 3 | 5 | 50 | 20 | 100 | 8 |", text)

    def test_sensitivity_peak_stays_out_of_the_stock_supply_loss_peak(self):
        results = {}
        for kind in bias.KINDS:
            _, request, limits = bias.deck("ss", kind, VARIANT)
            results[kind] = bias.decode(request, limits, {"corners": []})
        names = [m["name"] for m in request["measurements"]]
        values = dict.fromkeys(names, 0) | {"peak": 2.25e-3}
        results["lossbs"][0].update(status="pass", values=values, over=[])
        dashes = " | ".join(["—"] * 9)
        text = record.render(PROV, results, limits, [], {})
        self.assertIn(f"| {dashes} | 2250 | — | — | — | — | — | — | 0 | — | — |", text)
        results["lossb"][0].update(
            status="pass", values=values | {"peak": 1e-3}, over=[]
        )
        results["lossbc"][0].update(
            status="pass", values=values | {"peak": 1.5e-3}, over=[]
        )
        text = record.render(PROV, results, limits, [], {})
        self.assertIn(
            "| — | — | — | — | — | — | 1000 | — | — | 2250 | 1500 | — | — | 0 | — | — | 0 | 0 | — |",
            text,
        )

    def test_read_and_idle_current_are_sampled_in_their_intervals(self):
        body, request, _ = bias.deck("ss", "tran", VARIANT)
        cards = {m["name"]: m["spice"] for m in request["measurements"]}
        self.assertIn("Vr r 0 PWL(0 1 6.75u 1 6.77u 0 ", body)
        self.assertIn("Vearly early 0 PWL(0 1 6.90u 1 ", body)
        self.assertTrue(cards["read_current"].endswith("AT=6.7u"))
        self.assertTrue(cards["idle"].endswith("AT=6.87u"))
        for kind in bias.LOSS_KINDS:
            names = {
                m["name"] for m in bias.deck("ss", kind, VARIANT)[1]["measurements"]
            }
            self.assertFalse(names & {"read_current", "idle"})

    def test_paired_libraries_and_cartesian_supplies(self):
        for process in ("typical", "ss", "ff", "sf", "fs"):
            body, request, _ = bias.deck(process, "dc", VARIANT)
            self.assertIn(f'.lib "{VARIANT}/libs.tech/ngspice/', body)
            self.assertNotIn("$PDK_ROOT", body)
            self.assertIn(f'smbb000149.ngspice" {process}', body)
            corners = request["corners"]
            self.assertEqual(corners["process"][0]["sections"][0], process)
            self.assertEqual(set(corners["temperature_c"]), {-40, 27, 85, 125})
            supply = corners["supply_v"]
            self.assertCountEqual(
                zip(supply["vdd"], supply["vamp"]),
                [(v, p) for v in (3, 3.3, 3.6) for p in (8.09, 8.49, 8.5, 8.75)],
            )

    def test_loss_sequences_cover_each_formation_state(self):
        for kind, used, formed in (
            ("loss", 0, False),
            ("lossf", 1, False),
            ("lossb", 1, True),
            ("lossbs", 1, True),
            (bias.HELD_KIND, 1, True),
        ):
            body, _, _ = bias.deck("ss", kind, VARIANT)
            self.assertIn(f"Vused used 0 {used}\n", body)
            conductance = 1 / bias.RF_LOW if formed else 0
            self.assertIn(f"Vgfil gfil 0 {conductance}\n", body)
            self.assertIn("Vramp ramp 0 PWL(0 0 7.25u", body)

    def test_follower_is_isolated_from_the_word_line(self):
        body, _, limits = bias.deck("ss", "lossf", VARIANT)
        for p in ("", "u"):
            self.assertIn(f"X{p}follow {p}f3 ", body)
            self.assertIn(f" {p}fs 0 nfet_10v0_asym", body)
            self.assertIn(f"X{p}iso0 {p}fs {p}wl vdd ppolyf_u_1k_6p0", body)
            self.assertIn(f"X{p}bleed0 {p}fs 0 0 ppolyf_u_1k_6p0", body)
            self.assertEqual(limits[f"{p}follow_gs"], 4)

    def test_extended_drain_and_six_pairs(self):
        body, _, limits = bias.deck("ss", "tran", VARIANT)
        self.assertIn("Xbit cn wl bl 0 nfet_10v0_asym", body)
        for pair in ("ds", "dg", "db", "gs", "gb", "sb"):
            self.assertIn("bit_" + pair, limits)
        self.assertLess(limits["bit_gs"], limits["bit_ds"])
        self.assertLess(limits["bit_gb"], limits["bit_db"])
        self.assertIn("diode_dw2ps", body)
        self.assertIn("Xbit cn wl bl 0 nfet_10v0_asym w=8u nf=2 l=0.6u", body)
        self.assertIn("Fpeer pl 0 Vpeerpl 20", body)
        self.assertIn("Fcolbl bl 0 Vcolbl 62", body)
        self.assertIn(
            "Xinhup0 inhhi inh 0 ppolyf_u_1k_6p0 r_width=1u r_length=16u", body
        )
        self.assertIn(
            "Xinhdown0 inh inhlo 0 ppolyf_u_1k_6p0 r_width=1u r_length=64u", body
        )
        self.assertIn("511*i(vufeed)+i(vbleeder)", body)
        for line in body.splitlines():
            if not line.startswith("X"):
                continue
            name = line.split()[0][1:]
            pairs = (
                ("ab", "ac", "bc")
                if "ppolyf" in line
                else ("ds", "dg", "db", "gs", "gb", "sb")
            )
            for pair in pairs:
                self.assertIn(name + "_" + pair, limits)

    def test_resistors_match_stock_wafer_option(self):
        body, _, _ = bias.deck("ff", "tran", VARIANT)
        self.assertNotIn("ppolyf_u_2k", body)
        sections = [x for x in body.splitlines() if x.startswith(("Xlim", "Xulim"))]
        self.assertEqual(len(sections), 6)
        for line in sections:
            self.assertIn("ppolyf_u_1k_6p0 r_width=1u r_length=36u", line)

    def test_high_side_is_a_six_volt_cascode(self):
        body, _, limits = bias.deck("ss", "tran", VARIANT)
        # The stock shuttle DRC deck cannot pass a 10 V PMOS.
        self.assertNotIn("pfet_10v0", body)
        self.assertIn("Xpass mid pg hv hv pfet_06v0", body)
        self.assertIn("Xcasc top casg mid mid pfet_06v0", body)
        # Every driver's cascode gate loads the shared bleeder tap.
        self.assertIn("Fcas cas 0 Vucasg 510", body)
        for name in ("pass", "casc", "upass", "ucasc"):
            for pair in ("ds", "dg", "db", "gs", "gb", "sb"):
                self.assertEqual(limits[f"{name}_{pair}"], 6)

    def test_cascode_wells_are_loaded_and_mid_is_held(self):
        for kind in bias.KINDS:
            body, _, limits = bias.deck("ss", kind, VARIANT)
            for p in ("", "u"):
                self.assertIn(
                    f"D{p}pwell 0 {p}hv diode_nw2ps_06v0 {bias.PASS_WELL}", body
                )
                model = (
                    bias.MID_WELL_MODELS.get(kind, ("diode_nw2ps_06v0",))[0]
                    if not p
                    else "diode_nw2ps_06v0"
                )
                self.assertIn(f"D{p}mwell 0 {p}mid {model} {bias.MID_WELL}", body)
                # Same node as the cascode gate, so Fcas replicates its current.
                self.assertIn(f"X{p}hold {p}casg {p}mid {p}mid {p}mid pfet_06v0", body)
                self.assertEqual(limits[f"{p}hold_ds"], 6)

    def test_converged_bench_differs_from_the_reference_by_one_model(self):
        reference, _, _ = bias.deck("ss", "lossb", VARIANT)
        swapped, _, _ = bias.deck("ss", "lossbs", VARIANT)
        expected = reference.replace(
            "Dmwell 0 mid diode_nw2ps_06v0", f"Dmwell 0 mid {bias.FCS_MODEL}"
        ).splitlines()[1:]
        got = [x for x in swapped.splitlines()[1:] if x != bias.FCS_CARD]
        self.assertEqual(got, expected)
        self.assertIn(bias.FCS_CARD, swapped.splitlines())

    def test_bound_benches_differ_from_the_reference_by_one_model(self):
        reference, _, _ = bias.deck("ss", "lossb", VARIANT)
        for kind, model in (("lossbs", bias.FCS_MODEL), ("lossbc", bias.NOSW_MODEL)):
            bound, _, _ = bias.deck("ss", kind, VARIANT)
            expected = reference.replace(
                "Dmwell 0 mid diode_nw2ps_06v0", f"Dmwell 0 mid {model}"
            ).splitlines()[1:]
            card = bias.MID_WELL_MODELS[kind][1]
            got = [x for x in bound.splitlines()[1:] if x != card]
            self.assertEqual(got, expected)
            self.assertEqual(bound.splitlines().count(card), 1)

    def test_the_held_bench_is_the_stock_card_plus_a_clamp_short_of_the_step(self):
        reference, request, limits = bias.deck("ss", "lossb", VARIANT)
        held, held_request, held_limits = bias.deck("ss", bias.HELD_KIND, VARIANT)
        clamp = [
            "Vmwhold mwhold mid 0",
            f"Bmwhold 0 mwhold I='{bias.WELL_HOLD_S}*max(0,-v(mid)-{bias.WELL_HOLD_V})'",
        ]
        self.assertEqual(
            [x for x in held.splitlines() if x not in clamp][1:], reference.splitlines()[1:]
        )
        self.assertIn("Dmwell 0 mid diode_nw2ps_06v0", held)
        self.assertEqual(held_limits, limits)
        self.assertEqual(
            [m for m in held_request["measurements"] if m not in request["measurements"]],
            [{"name": "mwhold", "spice": ".meas tran mwhold MAX i(vmwhold)", "unit": "A"}],
        )
        for kind in ("dc", "tran", "loss", "lossf", "lossb", "lossbs", "lossbc"):
            self.assertNotIn("mwhold", bias.deck("ss", kind, VARIANT)[0], kind)
        # Short of the 0.2868 V step, and above the 15.43 mV the step spans on the diode.
        self.assertTrue(0.2868 - 0.005 <= bias.WELL_HOLD_V < 0.2868, bias.WELL_HOLD_V)

    def test_tolerance_benches_are_the_stock_bench_under_a_relaxed_tolerance(self):
        reference, request, limits = bias.deck("ss", "lossb", VARIANT)
        options = ".options gmin=1e-13 method=gear itl4=100"
        self.assertEqual(set(bias.TOLERANCE_KINDS), set(bias.STEP_TOLERANCE))
        for kind in bias.TOLERANCE_KINDS:
            body, got, got_limits = bias.deck("ss", kind, VARIANT)
            expected = reference.replace(
                "* Compact macro bias, ss lossb", f"* Compact macro bias, ss {kind}"
            ).replace(options, f"{options} {bias.STEP_TOLERANCE[kind]}").replace(
                "Vsense ref 0 1", "Vsense ref 0 1\n.nodeset v(othercn)=0 v(colcn)=0"
            )
            self.assertEqual(body, expected)
            self.assertEqual(got["measurements"], request["measurements"])
            self.assertEqual(got["analysis"], request["analysis"])
            self.assertEqual(got_limits, limits)
            self.assertIn("vntol=1e-2", bias.STEP_TOLERANCE[kind])
        self.assertNotIn(".nodeset", reference)
        for kind in ("lossbs", "lossbc", bias.HELD_KIND):
            self.assertNotIn(".nodeset", bias.deck("ss", kind, VARIANT)[0])
        # The formed bit is formed, and the stock card is the selected well's.
        self.assertTrue(all(k.startswith("lossb") for k in bias.TOLERANCE_KINDS))
        self.assertNotIn(bias.TOLERANCE_KINDS[0], bias.STOCK_LOSS_KINDS)

    def test_temperatures_select_a_subset_of_the_grid_in_its_order(self):
        self.assertEqual(bias.check_temperatures(None), list(bias.GRID_TEMPS_C))
        self.assertEqual(bias.check_temperatures([85, -40]), [-40, 85])
        request = bias.deck("ss", "lossb", VARIANT, temperatures=[85, -40])[1]
        self.assertEqual(request["corners"]["temperature_c"], [-40, 85])
        for chosen in ([], [20]):
            with self.subTest(chosen), self.assertRaises(ValueError):
                bias.check_temperatures(chosen)

    def test_a_run_lists_only_the_benches_it_contains(self):
        results = {}
        for kind in ("lossb", "lossbs", "lossbc"):
            _, request, limits = bias.deck("ss", kind, VARIANT)
            results[kind] = bias.decode(request, limits, {"corners": []})
        prov = PROV | {"benches": list(results)}
        text = record.render(prov, results, limits, ["47"], {})
        self.assertEqual(record.benches_of(prov), list(results))
        self.assertIn(
            "This run contains lossb, lossbs, lossbc. The other benches, dc, tran, loss, lossf, "
            "lossbt, lossbx, lossbp, are in an earlier record.",
            text,
        )
        self.assertIn(
            "| Device and pair | Screen V | Supply loss | lossbs sensitivity | lossbc sensitivity"
            " | Peak corner | Formed-bit worst | Corner |",
            text,
        )
        self.assertIn(
            "| Process °C VDD VPP | Status | Loss test peak µA | lossbs peak µA | lossbc peak µA"
            " | mwellfwd stock V | mwellfwd fcs V | mwellfwd cjsw V |",
            text,
        )
        for absent in ("## DC operating points", "## Before breakdown", "## Incomplete corners"):
            self.assertNotIn(absent, text)
        # A run without the key predates the bound bench.
        self.assertNotIn("lossbc", record.benches_of(PROV))
        self.assertIn("lossbc", record.benches_of(PROV | {"benches": ["lossbc"]}))

    def test_cascode_tap_is_compensated_and_wells_are_graded(self):
        body, request, limits = bias.deck("ss", "tran", VARIANT)
        self.assertIn(f"Ccastop bleeder cas {bias.C_CAS_TOP_PF}p", body)
        self.assertIn(f"Ccasbot cas 0 {bias.C_CAS_BOTTOM_PF}p", body)
        names = {m["name"] for m in request["measurements"]}
        for name in ("castop", "casbot"):
            self.assertEqual(limits[name], 6)
        # Every explicit well junction has a graded reverse and a forward probe.
        for line in body.splitlines():
            if line.startswith("D") and "nw2ps" in line:
                well = line.split()[0][1:]
                self.assertEqual(limits[well], 10)
                self.assertLessEqual({well, well + "fwd"}, names)

    def test_missing_failed_and_nonfinite_corners_stay_in_denominator(self):
        _, request, limits = bias.deck("typical", "dc", VARIANT)
        row = {
            "process": "typical",
            "status": "pass",
            "temperature_c": -40,
            "supply_v": {"vamp": 8.09, "vdd": 3},
            "measurements": [
                {"name": m["name"], "value": 0, "status": "pass"}
                for m in request["measurements"]
            ],
        }

        def counts(rows):
            return [
                r["status"] for r in bias.decode(request, limits, {"corners": rows})
            ]

        self.assertEqual(len(counts([])), 48)
        self.assertEqual(counts([row]).count("pass"), 1)
        self.assertEqual(counts([dict(row, status="error")]).count("pass"), 0)
        warning = {"severity": "warning", "code": "nonconvergence"}
        self.assertEqual(counts([dict(row, diagnostics=[warning])]).count("pass"), 0)
        by_name = {m["name"]: m for m in row["measurements"]}
        for metric, limit in (
            ("pre_peer_db", 10),
            ("post_bit_gs", 4),
            ("post_lim0_ac", 6),
            ("post_casc_ds", 6),
            ("bitrev", 4),
            ("shiftgdrev", 4),
        ):
            by_name[metric]["value"] = limit
            self.assertEqual(counts([row]).count("pass"), 1)
            by_name[metric]["value"] += 0.001
            self.assertEqual(counts([row]).count("over"), 1)
            by_name[metric]["value"] = 0
        row["measurements"][0]["value"] = math.nan
        self.assertEqual(counts([row]).count("pass"), 0)
        row["measurements"].pop(0)
        self.assertEqual(counts([row]).count("pass"), 0)

    def test_reject_overvoltage_and_duplicate_corner(self):
        _, request, limits = bias.deck("ff", "tran", VARIANT)
        row = {
            "process": "ff",
            "status": "pass",
            "temperature_c": 85,
            "supply_v": {"vamp": 8.75, "vdd": 3.6},
            "measurements": [
                {"name": m["name"], "value": 11, "status": "pass"}
                for m in request["measurements"]
            ],
        }
        self.assertIn(
            "over",
            [r["status"] for r in bias.decode(request, limits, {"corners": [row]})],
        )
        with self.assertRaises(ValueError):
            bias.decode(request, limits, {"corners": [row, row]})


def formed_rows(kinds, readings):
    """One complete corner per entry of ``readings`` in each bench."""
    results = {}
    for i, kind in enumerate(kinds):
        _, request, limits = bias.deck("ss", kind, VARIANT)
        results[kind] = bias.decode(request, limits, {"corners": []})
        names = [m["name"] for m in request["measurements"]]
        for row, reading in zip(results[kind], readings):
            values = dict.fromkeys(names, 0) | reading[i]
            row.update(status="pass", values=values, over=[])
    return results, limits


def table_cells(text, first_cell):
    """``(heading, delimiter, rows)`` as cells of the first table whose heading starts with ``first_cell``."""
    lines = text.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"| {first_cell} |"))
    block = []
    for line in lines[start:]:
        if not line.startswith("|"):
            break
        block.append([c.strip() for c in line.strip("|").split("|")])
    return block[0], block[1], block[2:]


class Reduction(unittest.TestCase):
    def test_each_direction_reports_its_largest_difference_and_ties(self):
        # Stock and variant well voltages: two below, two above, one equal.
        pairs = ((0.3, 0.299), (0.3, 0.275), (0.3, 0.302), (0.3, 0.31), (0.3, 0.3))
        results, limits = formed_rows(
            ("lossb", "lossbs"),
            [({"mwellfwd": a}, {"mwellfwd": b}) for a, b in pairs],
        )
        text = "\n".join(record.formed_bit_tables(results))
        row = next(x for x in text.splitlines() if x.startswith("| lossbs | 5"))
        cells = [c.strip() for c in row.strip("|").split("|")]
        self.assertTrue(cells[2].startswith("2, up to 25 mV ("), cells[2])
        self.assertTrue(cells[3].startswith("2, up to 10 mV ("), cells[3])
        self.assertEqual(cells[4], "1")

    def test_current_probes_use_a_microampere_cutoff(self):
        results, _ = formed_rows(
            ("lossb", "lossbs"),
            [({"peak": 2e-4, "read_current": 5e-7}, {"peak": 3e-4, "read_current": 5e-6})],
        )
        text = "\n".join(record.formed_bit_tables(results))
        self.assertIn("0.5 (peak, ", text)

    def test_well_headings_name_the_bench_read_beneath_them(self):
        voltage = dict(zip(record.FORMED_BIT, (0.31, 0.32, 0.33, 0.34, 0.35, 0.36)))
        for kinds in (
            ("lossbp",), ("lossbt",), ("lossb", "lossbx"), ("lossb", "lossbt", "lossbx"),
            ("lossb", "lossbs", "lossbc"), record.FORMED_BIT,
        ):
            with self.subTest(kinds=kinds):
                results, _ = formed_rows(
                    kinds, [tuple({"mwellfwd": voltage[k]} for k in kinds)]
                )
                text = "\n".join(record.formed_bit_tables(results))
                head, delimiter, rows = table_cells(text, "Process °C")
                self.assertEqual(
                    head,
                    ["Process °C", "Stock card V", "lossbt stock tolerance V", "lossbx stock tolerance V",
                     "fcs sensitivity V", "cjsw sensitivity V", "held V", "Stock card complete"],
                )
                self.assertEqual({len(head), len(delimiter), *(len(r) for r in rows)}, {8})
                self.assertEqual(delimiter, ["---", *(["---:"] * 6), "---"])
                column = {h: i for i, h in enumerate(head)}
                row = next(r for r in rows if r[0] == "ss -40")
                for k, heading in record.FORMED_HEADING.items():
                    expected = f"{voltage[k]:.6g} (3/8.09)" if k in kinds else "—"
                    self.assertEqual(row[column[f"{heading} V"]], expected, heading)
                self.assertEqual(row[-1], "1 of 12" if "lossb" in kinds else "not in this run")
                self.assertEqual(list(table_mismatches(text)), [])

    def test_a_repeated_bench_is_rejected_before_launch_and_reduction(self):
        with mock.patch.object(klt, "run_klt") as launch:
            with self.assertRaisesRegex(ValueError, "distinct"):
                bias.run(["lossbc", "lossbc"])
        launch.assert_not_called()
        for benches in (["lossbc", "lossbc"], ["nope"], []):
            with self.assertRaisesRegex(ValueError, "Invalid bench selection"):
                record.benches_of({"benches": benches})

    def test_diagnostic_supplies_are_read_by_name(self):
        corner = {
            "process": "ss",
            "temperature_c": -40,
            "supply_v": {"vamp": 8.75, "vdd": 3.6},
            "status": "error",
        }
        self.assertEqual(
            list(record.diagnostics({"corners": [corner]})), [("ss", -40, 3.6, 8.75)]
        )


def fleet_report(path, status="match", failed=False):
    """A synthetic batch report for one staged request, every value zero."""
    request = json.loads(path.read_text())
    grid = request["corners"]
    measurements = [
        {
            "name": m["name"],
            "value": None if failed else 0,
            "status": "error" if failed else "pass",
        }
        for m in request["measurements"]
    ]
    rows = [
        {
            "process": grid["process"][0]["name"],
            "temperature_c": temp,
            "supply_v": {"vdd": vdd, "vamp": vpp},
            "status": "error" if failed else "pass",
            "measurements": measurements,
        }
        for temp in grid["temperature_c"]
        for vdd, vpp in zip(grid["supply_v"]["vdd"], grid["supply_v"]["vamp"])
    ]
    worker = {"worker_environment": {"pdk_stamp_comparison": {"status": status}}}
    return {
        "status": "error" if failed else "pass",
        "environment": {
            "backend": {"resolved": "batch"},
            "netlist_sha256": deck_runner.sha256(path.parent / "body.spice"),
            "engine_version": None if failed else "47",
            "remote": {"fleet": [None if failed else worker]},
        },
        "corners": rows,
    }


class StockReconciliation(unittest.TestCase):
    def readings(self, **overrides):
        _, request, _ = bias.deck("ss", bias.HELD_KIND, VARIANT)
        names = (m["name"] for m in request["measurements"])
        return dict.fromkeys(names, 0.5) | overrides

    def test_only_a_completed_stock_corner_is_resolved(self):
        _, _, limits = bias.deck("ss", bias.HELD_KIND, VARIANT)
        inside, outside = record.grid_corners()[:2]
        rows = record.reconcile(
            {inside: self.readings(), outside: self.readings(shift_gs=4.01)}, limits
        )
        self.assertEqual(len(rows), 240)
        self.assertEqual([r["evidence"] for r in rows[:3]], ["direct", "direct", "unresolved"])
        self.assertEqual((rows[0]["over"], rows[1]["over"]), ([], ["shift_gs"]))
        self.assertNotIn("values", rows[2])
        self.assertNotIn("over", rows[2])

    def test_every_unresolved_corner_is_listed_even_without_a_held_reading(self):
        _, _, limits = bias.deck("ss", bias.HELD_KIND, VARIANT)
        direct, both, fcs_only, neither = record.grid_corners()[:4]

        def landed(found):
            return [
                {
                    "process": k[0], "temp": k[1], "vdd": k[2], "vpp": k[3],
                    "status": "pass", "values": v,
                }
                for k, v in found.items()
            ]

        stock = {direct: self.readings(mwellfwd=0.0)}
        fcs = {both: self.readings(pass_ds=2.0), fcs_only: self.readings()}
        held = {both: self.readings(mwhold=0.5e-6), direct: self.readings(mwhold=0.0)}
        text = record.reconciled_render(
            PROV, ["47"], limits, landed(fcs), landed(held), stock, record.reconcile(stock, limits)
        )
        self.assertIn("| Direct stock card | 1 | 1 | 0 |", text)
        self.assertIn("| Unresolved | 239 | — | — |", text)
        self.assertIn("1 are direct, 0 are step tolerance and 239 are unresolved", text)
        ledger = text.split("## Unresolved corners")[1]
        for k in record.grid_corners()[1:]:
            self.assertIn(f"| {record.corner_key(k)} |", ledger)
        self.assertNotIn(f"| {record.corner_key(direct)} |", ledger)
        for k, held_cells in ((fcs_only, "| — | — | — |"), (neither, "| — | — | — | — | — |")):
            line = next(x for x in ledger.splitlines() if x.startswith(f"| {record.corner_key(k)} |"))
            self.assertTrue(line.endswith(held_cells), line)


    def test_a_corner_the_stock_card_completes_under_the_relaxed_tolerance_is_provisional(self):
        _, _, limits = bias.deck("ss", bias.HELD_KIND, VARIANT)
        direct, stepped, both, neither = record.grid_corners()[:4]
        stock = {direct: self.readings(), both: self.readings()}
        first = {stepped: self.readings(mwellfwd=0.4), both: self.readings(mwellfwd=0.45), direct: self.readings()}
        second = {stepped: self.readings(mwellfwd=0.401), both: self.readings(mwellfwd=0.45)}
        rows = record.reconcile(stock, limits, {"lossbt": first, "lossbx": second})
        found = {r["corner"]: r for r in rows}
        self.assertEqual(found[direct]["evidence"], record.DIRECT)
        self.assertEqual(found[both]["evidence"], record.DIRECT)
        self.assertEqual(found[stepped]["evidence"], record.TOLERANCE)
        self.assertEqual(found[stepped]["kinds"], ["lossbt", "lossbx"])
        self.assertAlmostEqual(found[stepped]["agree"], 0.001)
        self.assertEqual(found[stepped]["values"]["mwellfwd"], 0.4)
        self.assertNotIn("values", found[neither])
        over = record.reconcile({}, limits, {"lossbx": {direct: self.readings(shift_gs=4.5)}})
        self.assertEqual(over[0]["evidence"], record.TOLERANCE)
        self.assertEqual(over[0]["kinds"], ["lossbx"])
        self.assertEqual(over[0]["over"], ["shift_gs"])
        self.assertEqual(over[0]["agree"], 0)

        def landed(found):
            return [
                {"process": k[0], "temp": k[1], "vdd": k[2], "vpp": k[3], "status": "pass", "values": v}
                for k, v in found.items()
            ]

        text = record.reconciled_render(
            PROV, ["47"], limits, landed({stepped: self.readings(mwellfwd=0.41)}),
            landed({stepped: self.readings(mwhold=0.5e-6)}), stock, rows,
            tolerance={"lossbt": first, "lossbx": second},
            cjsw=landed({stepped: self.readings(mwellfwd=0.43)}),
        )
        self.assertIn("| Direct stock card | 2 | 2 | 0 |", text)
        self.assertIn("| Stock card, step tolerance | 1 | 1 | 0 |", text)
        self.assertIn("| Unresolved | 237 | — | — |", text)
        self.assertIn("| **All planned** | 240 | 3 | 0 |", text)
        self.assertIn("2 are direct, 1 are step tolerance and 237 are unresolved", text)
        line = next(x for x in text.splitlines() if x.startswith("| shift_gs |"))
        self.assertTrue(line.endswith(f"| 0.5 | {record.corner_key(direct)} | 0.5 | {record.corner_key(stepped)} | 3.5 | direct |"), line)
        self.assertIn("largest difference 0.001 V, mwellfwd", text)
        head, delimiter = text.split("## Step-tolerance corners")[1].strip().split("\n\n")[1].split("\n")[:2]
        self.assertEqual(delimiter.count("|"), head.count("|"))
        self.assertEqual(
            record.voltages({"peak": 1, "shift_gs": 2, "only": 3}, {"peak": 4, "shift_gs": 5}),
            ["shift_gs"],
        )
        self.assertIn("| Step-tolerance well forward voltage below the fcs card | 1 | 1; by at most 10 mV, at ", text)
        self.assertIn("| Step-tolerance well forward voltage below the cjsw card | 1 | 1; by at most 30 mV, at ", text)
        head, delimiter, rows = table_cells(text, "Process °C")
        self.assertEqual(
            head,
            ["Process °C", "Stock card V", "lossbt V", "lossbx V", "fcs card V", "cjsw card V",
             "Held V", "Clamp µA", "Stock unresolved"],
        )
        self.assertEqual({len(head), len(delimiter), *(len(r) for r in rows)}, {9})
        self.assertEqual(delimiter, ["---", *(["---:"] * 8)])
        row = next(r for r in rows if r[0] == f"{direct[0]} {direct[1]:g}")
        self.assertEqual(
            row[1:-2],
            [f"{v:.6g} ({at[2]:g}/{at[3]:g})" for v, at in (
                (0.5, direct), (0.5, direct), (0.45, both), (0.41, stepped), (0.43, stepped), (0.5, stepped)
            )],
        )
        self.assertEqual(row[-2:], ["0.5", "9"])
        ledger = text.split("## Step-tolerance corners")[1]
        self.assertIn(f"| {record.corner_key(stepped)} | shift_gs | 0.5 | 3.5 | 0.4 | 0.401 | 0.41 | 0.43 | 0.001 |", ledger)

    def test_tolerance_pairs_may_complete_different_corners(self):
        _, _, limits = bias.deck("ss", bias.HELD_KIND, VARIANT)
        only_bx, only_bt = record.grid_corners()[:2]
        tolerance = {
            "lossbt": {only_bt: self.readings(mwellfwd=0.4)},
            "lossbx": {only_bx: self.readings(mwellfwd=0.3)},
        }
        card = [
            {"process": k[0], "temp": k[1], "vdd": k[2], "vpp": k[3], "status": "pass",
             "values": self.readings(mwellfwd=0.41)}
            for k in (only_bx, only_bt)
        ]
        rows = record.reconcile({}, limits, tolerance)
        text = record.reconciled_render(
            PROV, ["47"], limits, card, [], {}, rows, tolerance=tolerance, cjsw=card
        )
        self.assertIn("| Step-tolerance well forward voltage below the fcs card | 2 | 2; by at most 110 mV", text)
        ledger = text.split("## Step-tolerance corners")[1]
        for k, cells in ((only_bx, "| — | 0.3 | 0.41 | 0.41 | — |"), (only_bt, "| 0.4 | — | 0.41 | 0.41 | — |")):
            line = next(x for x in ledger.splitlines() if x.startswith(f"| {record.corner_key(k)} |"))
            self.assertTrue(line.endswith(cells), line)
        self.assertEqual(list(table_mismatches(text)), [])

    def test_a_reconciliation_without_a_tolerance_bench_has_well_formed_tables(self):
        _, _, limits = bias.deck("ss", bias.HELD_KIND, VARIANT)
        corner = record.grid_corners()[0]
        held = [{
            "process": corner[0], "temp": corner[1], "vdd": corner[2], "vpp": corner[3],
            "status": "pass", "values": self.readings(mwhold=0.5e-6),
        }]
        text = record.reconciled_render(
            PROV, ["47"], limits, [], held, {}, record.reconcile({}, limits)
        )
        self.assertIn("| Process °C | Stock card V | fcs card V |", text)
        self.assertNotIn("()", text)
        head, delimiter, rows = table_cells(text, "Process °C")
        self.assertEqual(
            head,
            ["Process °C", "Stock card V", "fcs card V", "cjsw card V", "Held V", "Clamp µA", "Stock unresolved"],
        )
        self.assertEqual({len(head), len(delimiter), *(len(r) for r in rows)}, {7})
        self.assertEqual(delimiter, ["---", *(["---:"] * 6)])
        self.assertEqual(len(rows), 20)
        row = next(r for r in rows if r[0] == f"{corner[0]} {corner[1]:g}")
        self.assertEqual(row, [row[0], "—", "—", "—", f"0.5 ({corner[2]:g}/{corner[3]:g})", "0.5", "12"])
        self.assertEqual(list(table_mismatches(text)), [])

    def test_well_columns_are_named_after_the_card_read_beneath_them(self):
        _, _, limits = bias.deck("ss", bias.HELD_KIND, VARIANT)
        direct, stepped, neither = record.grid_corners()[:3]

        def landed(found):
            return [
                {"process": k[0], "temp": k[1], "vdd": k[2], "vpp": k[3], "status": "pass", "values": v}
                for k, v in found.items()
            ]

        stock = {direct: self.readings(mwellfwd=0.1)}
        cards = {
            "lossbt": {direct: self.readings(mwellfwd=0.2), stepped: self.readings(mwellfwd=0.21)},
            "lossbx": {stepped: self.readings(mwellfwd=0.31)},
        }
        shown = {
            "Stock card V": (0.1, direct), "lossbt V": (0.21, stepped), "lossbx V": (0.31, stepped),
            "fcs card V": (0.41, stepped), "cjsw card V": (0.5, stepped), "Held V": (0.6, stepped),
        }
        for kinds in ((), ("lossbt",), ("lossbt", "lossbx")):
            with self.subTest(kinds=kinds):
                tolerance = {k: cards[k] for k in kinds}
                text = record.reconciled_render(
                    PROV, ["47"], limits,
                    landed({direct: self.readings(mwellfwd=0.4), stepped: self.readings(mwellfwd=0.41)}),
                    landed({stepped: self.readings(mwellfwd=0.6, mwhold=0.5e-6)}),
                    stock, record.reconcile(stock, limits, tolerance),
                    tolerance=tolerance, cjsw=landed({stepped: self.readings(mwellfwd=0.5)}),
                )
                head, delimiter, rows = table_cells(text, "Process °C")
                self.assertEqual(
                    head,
                    ["Process °C", "Stock card V", *(f"{k} V" for k in kinds), "fcs card V",
                     "cjsw card V", "Held V", "Clamp µA", "Stock unresolved"],
                )
                self.assertEqual({len(head), len(delimiter), *(len(r) for r in rows)}, {7 + len(kinds)})
                self.assertEqual(delimiter, ["---", *(["---:"] * (6 + len(kinds)))])
                column = {h: i for i, h in enumerate(head)}
                row = next(r for r in rows if r[0] == f"{direct[0]} {direct[1]:g}")
                for heading in head[1:-2]:
                    v, at = shown[heading]
                    self.assertEqual(row[column[heading]], f"{v:.6g} ({at[2]:g}/{at[3]:g})", heading)
                self.assertEqual(row[-2:], ["0.5", str(11 - bool(kinds))])
                self.assertEqual(list(table_mismatches(text)), [])
                if not kinds:
                    self.assertNotIn("## Step-tolerance corners", text)
                    continue
                head, delimiter, rows = table_cells(
                    text.split("## Step-tolerance corners")[1], "Process °C VDD VPP"
                )
                self.assertEqual(
                    head,
                    ["Process °C VDD VPP", "Limiting pair", "V", "Margin V", *(f"mwellfwd {k} V" for k in kinds),
                     "mwellfwd fcs V", "mwellfwd cjsw V", "Tolerance pairs differ by"],
                )
                self.assertEqual({len(head), len(delimiter), *(len(r) for r in rows)}, {7 + len(kinds)})
                self.assertEqual(delimiter, ["---", "---", *(["---:"] * (5 + len(kinds)))])
                self.assertEqual([r[0] for r in rows], [record.corner_key(stepped)])
                column = {h: i for i, h in enumerate(head)}
                for heading, v in (
                    [(f"mwellfwd {k} V", cards[k][stepped]["mwellfwd"]) for k in kinds]
                    + [("mwellfwd fcs V", 0.41), ("mwellfwd cjsw V", 0.5)]
                ):
                    self.assertEqual(rows[0][column[heading]], f"{v:.6g}", heading)
                self.assertEqual(rows[0][-1], "0.1" if len(kinds) == 2 else "—")


class FleetCampaign(unittest.TestCase):
    """The driver with a stubbed fleet, then the reducer on what it staged."""

    def campaign(self, tmp, respond, budget=bias.SUBMIT_BUDGET_S, benches=bias.KINDS, temperatures=None):
        model = Path(tmp) / "model"
        model.write_text("model")
        paths = SimpleNamespace(
            variant="gf180mcuD",
            variant_dir=Path(VARIANT),
            revision="x",
            design_ngspice=model,
            sm141064=model,
            smbb000149=model,
        )
        output = io.StringIO()
        self.submitted = []
        with (
            mock.patch.object(bias, "HERE", Path(tmp)),
            mock.patch.object(bias.pdk, "resolve_pdk", return_value=paths),
            mock.patch.object(deck_runner.subprocess, "check_output", return_value="klt"),
            mock.patch.object(
                klt,
                "run_klt",
                lambda path, *a, **k: (
                    self.submitted.append((path.parent.name, k)) or respond(path),
                    "diag",
                ),
            ),
            contextlib.redirect_stdout(output),
        ):
            code = bias.run(benches, budget, temperatures)
        (root,) = (Path(tmp) / ".work").iterdir()
        return code, output.getvalue(), root

    def test_a_failed_job_does_not_block_the_ledger(self):
        def respond(path):
            return fleet_report(path, failed=path.parent.name == "lossb-ss")

        with tempfile.TemporaryDirectory() as tmp:
            code, _, root = self.campaign(tmp, respond)
            loaded = record.load(root)
        self.assertEqual(code, 1)
        self.assertEqual(loaded[3], ["47"])
        text = record.render(*loaded)
        self.assertIn("| lossb | 192 | 0 | 48 | 240 |", text)
        self.assertIn("lossb-ss (missing)", text)

    def test_a_refused_submission_leaves_the_other_reports_usable(self):
        refusal = {"error": {"code": "batch_no_capacity"}}
        for reply in (refusal, None):

            def respond(path, reply=reply):
                if path.parent.name == "lossb-ss":
                    return reply
                return fleet_report(path)

            with tempfile.TemporaryDirectory() as tmp:
                code, _, root = self.campaign(tmp, respond)
                self.assertFalse((root / "lossb-ss" / "report.json.gz").exists())
                text = record.render(*record.load(root))
            self.assertEqual(code, 1)
            self.assertIn("| lossb | 192 | 0 | 48 | 240 |", text)
            self.assertIn("these corners are missing: lossb-ss.", text)

    def test_few_requests_wait_at_a_time_within_one_budget(self):
        """Thirty at once were refused for the vCPU their own waits held."""
        real = bias.ThreadPoolExecutor
        with (
            tempfile.TemporaryDirectory() as tmp,
            mock.patch.object(bias, "ThreadPoolExecutor", wraps=real) as pool,
        ):
            code, _, _ = self.campaign(tmp, fleet_report)
        self.assertEqual(code, 0)
        self.assertEqual(pool.call_args.args, (bias.IN_FLIGHT,))
        self.assertEqual(len(self.submitted), DECKS)
        budgets = []
        for _, options in self.submitted:
            self.assertEqual(options["capacity_wait_s"], 600)
            retry = options["retry"]
            self.assertTrue(retry.backoff)
            budgets.append(retry.budget_s)
        self.assertEqual(budgets, sorted(budgets, reverse=True))
        self.assertGreater(budgets[0], 0)
        self.assertLessEqual(budgets[-1], bias.SUBMIT_BUDGET_S)

    def test_a_request_whose_turn_comes_after_the_budget_is_not_sent(self):
        """The run ends within one capacity wait of its budget, not ten."""
        with tempfile.TemporaryDirectory() as tmp:
            code, output, root = self.campaign(tmp, fleet_report, budget=-1)
            self.assertEqual(len(list(root.glob("*/submit-error.json"))), DECKS)
            self.assertEqual(len(list(root.glob("*/report.json.gz"))), 0)
        self.assertEqual(code, 1)
        self.assertEqual(self.submitted, [])
        self.assertEqual(output.count("not sent: submit budget spent"), DECKS)

    @contextlib.contextmanager
    def record_cli(self, tmp, staged):
        """``record.py`` on a staged run, with a stubbed artifact store."""
        repo = Path(tmp)
        here = repo / "sim" / "compact-macro-bias"
        # A temporary directory has no git hash, so give the run a record ID.
        root = here / ".work" / "20261226-000000-abc1234"
        root.parent.mkdir(parents=True)
        staged.rename(root)
        provenance = json.loads((root / "provenance.json").read_text())
        provenance["run"] = root.name
        (root / "provenance.json").write_text(json.dumps(provenance))
        stored = repo / "stored"

        def klt_artifact(cmd, **_):
            """Stands in for ``klt artifact`` and the broker behind it."""
            if cmd[2] == "put" and "--help" not in cmd:
                manifest = Path(cmd[cmd.index("--manifest") + 1])
                name, source = cmd[cmd.index("--name") + 1], Path(cmd[-1])
                (stored / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, stored / name)
                data = json.loads(manifest.read_text()) if manifest.exists() else {}
                entry = {"name": name, "size": source.stat().st_size}
                entry["sha256"] = deck_runner.sha256(source)
                data.setdefault("entries", []).append(entry)
                manifest.write_text(json.dumps(data))
            elif cmd[2] == "get":
                out = Path(cmd[cmd.index("-o") + 1])
                shutil.copyfile(stored / cmd[-1].split("#", 1)[1], out)
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        def run(*flags):
            argv = ["record.py", root.name, *flags]
            output = io.StringIO()
            with (
                mock.patch("sys.argv", argv),
                contextlib.redirect_stdout(output),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                record.main()
            return output.getvalue()

        store = record.evidence_store
        with (
            mock.patch.object(record, "HERE", here),
            mock.patch.object(store.subprocess, "run", klt_artifact),
            mock.patch.dict(os.environ, {store.BROKER_ENV: "stub"}),
        ):
            yield root, here / "records" / f"{root.name}.md", run

    def test_a_retry_finishes_a_record_interrupted_after_the_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, staged = self.campaign(tmp, fleet_report)
            with self.record_cli(tmp, staged) as (root, path, run):
                with (
                    mock.patch.object(record.report.os, "link", side_effect=OSError),
                    self.assertRaises(OSError),
                ):
                    run("--publish")
                self.assertFalse(path.exists())
                self.assertFalse((root / "provenance.json").exists())
                with mock.patch.object(record.evidence_store, "publish_run") as upload:
                    preview = run()
                    self.assertFalse(path.exists())
                    run("--publish")
                upload.assert_not_called()
                text = path.read_text()
        self.assertEqual(text, preview)
        self.assertIn("| lossb | 240 | 0 | 0 | 240 |", text)
        self.assertIn("| provenance.json |", text)

    def test_a_stopped_run_previews_and_publishes_under_its_id(self):
        others = threading.Semaphore(0)

        def respond(path):
            if path.parent.name != "lossb-ss":
                others.release()
                return fleet_report(path)
            for _ in range(DECKS - 1):
                others.acquire()
            raise KeyboardInterrupt

        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(KeyboardInterrupt):
                self.campaign(tmp, respond)
            (staged,) = (Path(tmp) / ".work").iterdir()
            # A kill during the save leaves a partial report and no checksum.
            (staged / "lossb-ss" / "report.json.gz").write_bytes(b"\x1f\x8b")
            with self.record_cli(tmp, staged) as (root, path, run):
                with self.assertRaisesRegex(ValueError, "lossb-ss.*--finalize-stopped"):
                    run("--publish")
                preview = run("--finalize-stopped")
                self.assertFalse(path.exists())
                self.assertTrue((root / "provenance.json").exists())
                run("--publish")
                text = path.read_text()
        self.assertIn("| lossb | 192 | 0 | 48 | 240 |", preview)
        self.assertTrue(text.startswith(preview))
        self.assertIn("these corners are missing: lossb-ss.", text)
        self.assertIn("| lossb-ss/submit-error.json |", text)

    def test_a_run_stopped_while_staging_an_input_can_still_be_published(self):
        for torn in ("body.spice", "request.json"):
            with self.subTest(torn), tempfile.TemporaryDirectory() as tmp:
                self.publish_after_torn_input(tmp, torn)

    def publish_after_torn_input(self, tmp, torn):
        others = threading.Semaphore(0)
        write_text = Path.write_text

        def stop_partway(path, text, *args, **kwargs):
            if path.name != torn or "lossb-ss" not in path.parts:
                return write_text(path, text, *args, **kwargs)
            for _ in range(DECKS - 1):
                others.acquire()
            write_text(path, text[:100])
            raise KeyboardInterrupt

        def respond(path):
            others.release()
            return fleet_report(path)

        with (
            mock.patch.object(Path, "write_text", stop_partway),
            self.assertRaises(KeyboardInterrupt),
        ):
            self.campaign(tmp, respond)
        (staged,) = (Path(tmp) / ".work").iterdir()
        with self.record_cli(tmp, staged) as (_, path, run):
            run("--finalize-stopped", "--publish")
            text = path.read_text()
        self.assertIn("| lossb | 192 | 0 | 48 | 240 |", text)
        self.assertIn("these corners are missing: lossb-ss.", text)

    def test_a_formed_bit_only_run_records_only_its_benches(self):
        """The second campaign: the three formed-bit benches, nothing else."""
        formed = ("lossb", "lossbs", "lossbc")
        with tempfile.TemporaryDirectory() as tmp:
            code, _, root = self.campaign(tmp, fleet_report, benches=formed)
            loaded = record.load(root)
            text = record.render(*loaded)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.submitted), len(formed) * len(corners.MOS_CORNERS))
        self.assertEqual(loaded[0]["benches"], list(formed))
        self.assertEqual(
            re.findall(r"^\| (\w+) \| 240 \| 0 \| 0 \| 240 \|", text, re.M),
            list(formed),
        )
        self.assertIn(
            "This run contains lossb, lossbs, lossbc. The other benches, dc, tran, loss, lossf, "
            "lossbt, lossbx, lossbp, are in an earlier record.",
            text,
        )
        self.assertNotIn("| dc |", text)
        self.assertIn("## Formed-bit fall: stock card and sensitivity cards", text)

    def test_incomplete_corners_name_the_engine_diagnostic(self):
        _, request, limits = bias.deck("ss", "lossb", VARIANT)
        row = {
            "process": "ss",
            "status": "error",
            "temperature_c": -40,
            "supply_v": {"vdd": 3.0, "vamp": 8.09},
            "measurements": [],
            "diagnostics": [
                {"severity": "error", "code": "timestep_too_small", "time_s": 1.0785e-05},
                {"severity": "error", "code": "measurement"},
            ],
        }
        (decoded,) = [r for r in bias.decode(request, limits, {"corners": [row]}) if r["status"] != "missing"]
        self.assertEqual(decoded["status"], "incomplete")
        found = record.diagnostics({"corners": [row]})
        self.assertEqual(found, {("ss", -40, 3, 8.09): "timestep_too_small at 10.785 µs"})
        results = {k: bias.decode(request, limits, {"corners": []}) for k in ("lossb", "lossbs", "lossbc")}
        results["lossb"][0].update(status="incomplete")
        text = record.render(PROV | {"benches": list(results)}, results, limits, [], {}, {"lossb-ss": found})
        self.assertIn("| lossb-ss | -40 | timestep_too_small at 10.785 µs | 3/8.09 |", text)

    def test_the_record_compares_the_stock_well_voltage_with_each_card(self):
        results = {}
        for kind in record.FORMED_BIT:
            _, request, limits = bias.deck("ss", kind, VARIANT)
            rows = bias.decode(request, limits, {"corners": []})
            results[kind] = rows
            values = dict.fromkeys((m["name"] for m in request["measurements"]), 0.0)
            values["mwellfwd"] = {
                "lossb": 0.34, "lossbt": 0.339, "lossbx": 0.339, "lossbs": 0.33,
                "lossbc": 0.35, "lossbp": 0.28,
            }[kind]
            rows[0].update(status="pass", values=values, over=[])
        text = record.render(PROV | {"benches": list(results)}, results, limits, [], {})
        self.assertIn(
            "| ss -40 | 0.34 (3/8.09) | 0.339 (3/8.09) | 0.339 (3/8.09) | 0.33 (3/8.09) | "
            "0.35 (3/8.09) | 0.28 (3/8.09) | 1 of 12 |",
            text,
        )
        head, delimiter, rows = table_cells(text, "Process °C")
        self.assertEqual(
            head,
            ["Process °C", "Stock card V", "lossbt stock tolerance V", "lossbx stock tolerance V",
             "fcs sensitivity V", "cjsw sensitivity V", "held V", "Stock card complete"],
        )
        self.assertEqual(delimiter, ["---", *(["---:"] * 6), "---"])
        self.assertEqual({len(head), len(delimiter), *(len(r) for r in rows)}, {8})
        self.assertEqual(list(table_mismatches(text)), [])
        # A temperature no bench has a reading at is not listed.
        self.assertNotIn("| ss 27 | — | — | — | — | 0 of 12 |", text)
        self.assertIn(
            "| lossbp | 1, 1 of them at -40 °C | 1, up to 60 mV (ss -40 3 8.09) | 0 | 0"
            " | 1, up to 60 mV (ss -40 3 8.09) | 0 | 0 | -0.06 (mwellfwd, ss -40 3 8.09) |",
            text,
        )
        self.assertIn(
            "| lossbs | 1, 1 of them at -40 °C | 1, up to 10 mV (ss -40 3 8.09) | 0 | 0"
            " | 1, up to 10 mV (ss -40 3 8.09) | 0 | 0 | -0.01 (mwellfwd, ss -40 3 8.09) |",
            text,
        )
        self.assertIn(
            "| lossbc | 1, 1 of them at -40 °C | 0 | 1, up to 10 mV (ss -40 3 8.09) | 0"
            " | 0 | 1, up to 10 mV (ss -40 3 8.09) | 0 | 0.01 (mwellfwd, ss -40 3 8.09) |",
            text,
        )
        # A pair is read in all three benches; its stock corner locates the peak.
        line = next(x for x in text.splitlines() if x.startswith("| mwell |"))
        self.assertEqual(
            line,
            "| mwell | 10 | 0 | 0 | 0 | 0 | 0 | 0 | ss -40 3 8.09 | 0 | ss -40 3 8.09 (lossb) |",
        )
        line = next(x for x in text.splitlines() if x.startswith("| pass_ds |"))
        self.assertTrue(line.endswith("| 0 | ss -40 3 8.09 (lossb) |"), line)
        row = next(x for x in text.splitlines() if x.startswith("| ss -40 3 8.09 |"))
        self.assertIn("| 0.34 | 0.339 | 0.339 | 0.33 | 0.35 | 0.28 |", row)

    def test_driver_rejects_the_pdk_evidence_the_record_rejects(self):
        for status, passed, expected in (("match", 48, 0), ("mismatch", 0, 1)):
            with tempfile.TemporaryDirectory() as tmp:
                code, output, root = self.campaign(
                    tmp, lambda path, status=status: fleet_report(path, status)
                )
                _, results, *_ = record.load(root)
            self.assertEqual(code, expected, status)
            self.assertEqual(output.count(f" {passed}/48 within screens"), DECKS, status)
            counted = sum(r["status"] == "pass" for v in results.values() for r in v)
            self.assertEqual(counted, passed * DECKS, status)


    def test_a_cold_only_run_keeps_its_temperatures(self):
        """The held bench is needed at -40 C only, where the stock card stops."""
        with tempfile.TemporaryDirectory() as tmp:
            code, _, root = self.campaign(
                tmp, fleet_report, benches=(bias.HELD_KIND,), temperatures=[-40]
            )
            provenance, results, *_ = loaded = record.load(root)
            text = record.render(*loaded)
        self.assertEqual(code, 0)
        self.assertEqual(provenance["temperatures_c"], [-40])
        self.assertEqual(len(results[bias.HELD_KIND]), 12 * len(corners.MOS_CORNERS))
        self.assertIn("| lossbp | 60 | 0 | 0 | 60 |", text)
        self.assertIn("with -40 °C, VDD 3, 3.3, 3.6 V", text)
        self.assertIn("| ss -40 |", text)
        self.assertNotIn("| ss 27 |", text)
        self.assertIn(f"`record.py {provenance['run']} --reconcile`", text)
        self.assertIn("mwellfwd held V", text)

    def test_the_reconciliation_is_written_beside_a_published_record(self):
        def landed(kind):
            _, request, limits = bias.deck("ss", kind, VARIANT)
            rows = bias.decode(request, limits, {"corners": []})
            names = [m["name"] for m in request["measurements"]]
            rows[0].update(status="pass", values=dict.fromkeys(names, 0.0), over=[])
            return rows

        with tempfile.TemporaryDirectory() as tmp:
            _, _, staged = self.campaign(
                tmp, fleet_report, benches=(bias.HELD_KIND,), temperatures=[-40]
            )
            with self.record_cli(tmp, staged) as (root, path, run):
                with self.assertRaises(SystemExit):
                    run("--reconcile")
                run("--publish")
                report = {k: landed(k) for k in record.LANDED}
                bound = path.with_name(f"{path.stem}-reconciled.md")
                with mock.patch.object(record, "landed_rows", return_value=report):
                    preview = run("--reconcile")
                    self.assertFalse(bound.exists())
                    run("--reconcile", "--publish")
                    text = bound.read_text()
                    self.assertEqual(text, preview)
                    # Like the record, the reconciliation is never written over.
                    with self.assertRaises(FileExistsError):
                        run("--reconcile", "--publish")
                self.assertEqual(bound.read_text(), text)
        self.assertIn("| Direct stock card | 1 | 1 | 0 |", text)
        self.assertIn("| Unresolved | 239 | — | — |", text)
        self.assertIn(f"with `{root.name}`", text)

    def test_the_reconciliation_refuses_a_run_without_the_held_bench(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, _, staged = self.campaign(tmp, fleet_report, benches=("lossb",), temperatures=[-40])
            with self.record_cli(tmp, staged) as (root, path, run):
                run("--publish")
                with self.assertRaises(SystemExit), mock.patch.object(record, "landed_rows") as fetch:
                    run("--reconcile", "--publish")
                fetch.assert_not_called()
                self.assertFalse(path.with_name(f"{path.stem}-reconciled.md").exists())


def installed_pdk():
    try:
        paths = pdk.resolve_pdk()
    except pdk.PDKNotFoundError:
        return None
    tools = shutil.which("klt") and shutil.which("ngspice")
    return paths if tools and paths.variant == "gf180mcuD" else None


class SelectEdge(unittest.TestCase):
    """Deck text only, so it runs without the simulator."""

    def test_every_transient_bench_drives_the_fastest_allowed_edge(self):
        self.assertGreaterEqual(bias.SELECT_EDGE_NS, 200)
        for kind in ("tran", *bias.LOSS_KINDS):
            body, _, _ = bias.deck("ss", kind, Path("/pdk"))
            self.assertIn("PWL(0 0 7u 0 7200n 1 11u 1 11200n 0)", body, kind)


@unittest.skipUnless(installed_pdk(), "needs klt, ngspice and gf180mcuD")
class PreSelectEdge(unittest.TestCase):
    """One simulated corner. The rail ramps to 8.75 V while select is low."""

    def test_six_volt_pairs_hold_through_both_rail_sequences(self):
        """``tran`` here is also the worst corner for the word-select edge."""
        for kind in ("tran", "loss"):
            self.assert_within_screens(kind, 3.0)

    def test_follower_holds_when_vpp_falls_with_formed_peers(self):
        self.assert_within_screens("lossf", 3.6)

    def test_formed_bit_supply_loss_runs_to_the_end_and_holds(self):
        """``lossb`` aborts at this corner with a timestep error (#965 review)."""
        for kind in ("lossbs", "lossbc"):
            with self.subTest(kind):
                row = self.simulated(kind, 3.6)
                self.assertEqual((row["status"], row.get("over")), ("pass", []))

    def test_stock_card_aborts_where_the_well_goes_far_enough_forward(self):
        """Why ``lossbs`` and ``lossbc`` exist, and which side of stock each sits on."""
        stock = self.simulated("lossb", 3.6)
        self.assertEqual(stock["status"], "incomplete")
        for kind, lean in (("lossbs", "low"), ("lossbc", "high")):
            with self.subTest(kind):
                self.assertEqual(self.simulated(kind, 3.6)["status"], "pass")
                # At 27 C all three finish, and the variant sits on its side.
                warm = self.simulated(kind, 3.3, temp=27, vpp=8.5)
                reference = self.simulated("lossb", 3.3, temp=27, vpp=8.5)
                self.assertEqual((warm["status"], reference["status"]), ("pass", "pass"))
                below = warm["values"]["mwellfwd"] < reference["values"]["mwellfwd"]
                self.assertEqual(below, lean == "low")

    def test_bound_cards_match_the_installed_pdk_card(self):
        stock = self.installed_card()
        for card, changed, value in (
            (bias.FCS_CARD, "fcs", bias.FCS),
            (bias.NOSW_CARD, "cjsw", 0),
        ):
            got = {
                k: v.strip("'")
                for k, v in (x.split("=", 1) for x in card.split()[3:])
            }
            self.assertEqual(float(got.pop(changed)), value)
            self.assertEqual(got, {k: v for k, v in stock.items() if k != changed})

    def installed_card(self):
        text = installed_pdk().sm141064.read_text()
        block = text.split(".model diode_nw2ps_06v0 d\n", 1)[1]
        stock = {}
        for line in block.splitlines():
            if not line.startswith("+"):
                break
            key, value = line[1:].strip().split("=", 1)
            stock[key] = value.strip("'")
        return stock

    def simulated(self, kind, vdd, temp=-40, vpp=8.75):
        """One local corner of ``kind`` at SS, as the driver's decoder reads it."""
        paths = installed_pdk()
        body, request, limits = bias.deck("ss", kind, paths.variant_dir, "local")
        request["backend"] = "local"
        request["corners"]["temperature_c"] = [temp]
        request["corners"]["supply_v"] = {"vdd": [vdd], "vamp": [vpp]}
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "body.spice").write_text(body)
            (directory / "request.json").write_text(json.dumps(request))
            result = klt.run_klt_or_exit(
                directory / "request.json",
                directory / ".work",
                "local",
                env=bias.sim_env(paths),
            )
        (row,) = [r for r in bias.decode(request, limits, result) if r["status"] != "missing"]
        return row

    def assert_within_screens(self, kind, vdd):
        row = self.simulated(kind, vdd)
        self.assertEqual((row["status"], row.get("over")), ("pass", []), kind)

    def test_the_held_bench_runs_to_the_end_and_holds(self):
        """The stock card aborts at this corner; the clamp is the stock card until then."""
        row = self.simulated(bias.HELD_KIND, 3.6)
        self.assertEqual((row["status"], row.get("over")), ("pass", []))
        self.assertGreater(row["values"]["mwhold"], 0)
        self.assertTrue(
            bias.WELL_HOLD_V <= row["values"]["mwellfwd"] <= bias.WELL_HOLD_V + 1e-4,
            row["values"]["mwellfwd"],
        )
        # Where the stock card completes cold the clamp never acts: same card, same readings.
        held, stock = (self.simulated(kind, 3.0, vpp=8.09) for kind in (bias.HELD_KIND, "lossb"))
        self.assertEqual((held["status"], stock["status"]), ("pass", "pass"))
        self.assertEqual(held["values"]["mwhold"], 0)
        for probe, value in stock["values"].items():
            self.assertAlmostEqual(held["values"][probe], value, places=9, msg=probe)

    def test_the_stock_card_crosses_its_step_under_the_relaxed_tolerance(self):
        """``lossb`` stops at this corner; the same card finishes with ``lossbt`` and ``lossbx``."""
        stock = self.simulated("lossb", 3.6)
        self.assertEqual(stock["status"], "incomplete")
        readings = {}
        for kind in bias.TOLERANCE_KINDS:
            row = self.simulated(kind, 3.6)
            self.assertEqual((row["status"], row.get("over")), ("pass", []), kind)
            readings[kind] = row["values"]
        low, high = (self.simulated(kind, 3.6)["values"]["mwellfwd"] for kind in ("lossbs", "lossbc"))
        for kind, values in readings.items():
            self.assertTrue(low - 1e-3 <= values["mwellfwd"] <= high, (kind, values["mwellfwd"]))
        for probe, value in readings["lossbt"].items():
            self.assertAlmostEqual(readings["lossbx"][probe], value, delta=1e-3, msg=probe)
        # Where the stock card completes at the default tolerance, the relaxed one repeats it.
        completed = self.simulated("lossb", 3.0, vpp=8.09)
        self.assertEqual(completed["status"], "pass")
        for kind in bias.TOLERANCE_KINDS:
            row = self.simulated(kind, 3.0, vpp=8.09)
            self.assertEqual((row["status"], row.get("over")), ("pass", []), kind)
            self.assertEqual(row["values"]["mwellfwd"], completed["values"]["mwellfwd"])
            self.assertLess(
                max(abs(row["values"][p] - completed["values"][p]) for p in completed["values"]),
                0.2,
            )

    def test_the_stock_card_charge_step_changes_sign_with_temperature(self):
        """Up 1.2 fC at 0.28685 V and -40 C, down 1.0 fC at 0.245 V and 27 C."""
        paths = installed_pdk()
        body = "\n".join(
            [
                f'.include "{paths.variant_dir}/libs.tech/ngspice/design.ngspice"',
                f'.lib "{paths.variant_dir}/libs.tech/ngspice/sm141064.ngspice" diode_ss',
                "V1 k 0 0",
                f"D1 k 0 diode_nw2ps_06v0 {bias.MID_WELL}",
                ".save @d1[charge]",
            ]
        )
        request = {
            "netlist": "body.spice",
            "engine": "ngspice",
            "backend": "local",
            "models": {"pdk": "gf180mcuD", "lib": "libs.tech/ngspice/sm141064.ngspice"},
            "corners": {
                "process": [{"name": "ss", "sections": ["ss", "diode_ss"]}],
                "temperature_c": [-40, 27],
                "supply_v": {},
            },
            "measurements": [
                {"name": f"{n}", "spice": f".meas dc {n} FIND @d1[charge] AT={v}", "unit": "C"}
                for n, v in (("cold0", 0.2868), ("cold1", 0.28685), ("warm0", 0.24495), ("warm1", 0.245))
            ],
            "options": {"timeout_s": 60, "keep_artifacts": False, "max_workers": 1},
            "analysis": {"kind": "dc", "args": "V1 0.12 0.36 0.00005"},
        }
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "body.spice").write_text(body)
            (directory / "request.json").write_text(json.dumps(request))
            result = klt.run_klt_or_exit(
                directory / "request.json", directory / ".work", "local", env=bias.sim_env(paths)
            )
        found = {
            c["temperature_c"]: {x["name"]: x["value"] for x in c["measurements"]}
            for c in result["corners"]
        }
        cold = (found[-40]["cold1"] - found[-40]["cold0"]) * 1e15
        warm = (found[27]["warm1"] - found[27]["warm0"]) * 1e15
        self.assertTrue(1.1 < cold < 1.3, cold)
        self.assertTrue(-1.1 < warm < -0.9, warm)
