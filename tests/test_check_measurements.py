"""Tests for scripts/check_measurements.py (unittest; also runs under pytest)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import check_measurements as cm  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "measurements"


def errs(name):
    return cm.check_text((FIX / name).read_text())


class CheckTests(unittest.TestCase):
    def test_good_record_passes(self):
        self.assertEqual(errs("good_yield.md"), [])

    def test_row_from_other_region_rejected(self):
        e = errs("bad_row_pooled_region.md")
        self.assertTrue(any("pooled across splits" in x for x in e), e)

    def test_pooled_header_value_rejected(self):
        e = errs("bad_header_pooled_geometry.md")
        self.assertTrue(any("pooled" in x for x in e), e)

    def test_region_list_rejected(self):
        e = errs("bad_region_list.md")
        self.assertTrue(any("Region" in x for x in e), e)

    def test_replicate_count_mismatch_rejected(self):
        t = (FIX / "good_yield.md").read_text().replace(
            "Replicate count**: 5", "Replicate count**: 6")
        self.assertTrue(any("Replicate count" in x for x in cm.check_text(t)))

    def test_row_pulse_condition_mismatch_rejected(self):
        t = (FIX / "good_yield.md").read_text().replace(
            "| 0 | 2 | I | 1 | min | min | V1 |", "| 0 | 2 | I | 1 | min | min | V2 |")
        self.assertTrue(any("pulse_condition" in x for x in cm.check_text(t)))

    def test_candidate_must_match_region(self):
        t = (FIX / "good_yield.md").read_text().replace(
            "**Candidate**: 1", "**Candidate**: 2")
        self.assertTrue(any("Candidate" in x for x in cm.check_text(t)))

    def test_template_is_not_a_valid_record(self):
        e = cm.check_text((ROOT / "measurements" / "TEMPLATE.md").read_text())
        self.assertTrue(any("placeholder" in x for x in e), e)

    def test_cli_exit_codes(self):
        script = str(ROOT / "scripts" / "check_measurements.py")
        ok = subprocess.run([sys.executable, "-I", script, str(FIX / "good_yield.md")])
        bad = subprocess.run(
            [sys.executable, "-I", script, str(FIX / "bad_row_pooled_region.md")],
            capture_output=True)
        self.assertEqual(ok.returncode, 0)
        self.assertEqual(bad.returncode, 1)

    def test_append_only(self):
        script = str(ROOT / "scripts" / "check_measurements.py")
        with tempfile.TemporaryDirectory() as d:
            def git(*a):
                subprocess.run(["git", "-C", d, "-c", "user.name=t",
                                "-c", "user.email=t@t", *a],
                               check=True, capture_output=True)
            git("init", "-q")
            rec = Path(d, "records")
            rec.mkdir()
            f = rec / "r1.md"
            f.write_text((FIX / "good_yield.md").read_text())
            git("add", ".")
            git("commit", "-qm", "base")
            (rec / "r2.md").write_text((FIX / "good_yield.md").read_text())
            git("add", ".")
            run = lambda: subprocess.run(
                [sys.executable, "-I", script, "--base", "HEAD", "records"],
                cwd=d, capture_output=True, text=True)
            self.assertEqual(run().returncode, 0, run().stdout)  # added file ok
            f.write_text(f.read_text() + "\n")
            git("add", ".")
            r = run()
            self.assertEqual(r.returncode, 1)
            self.assertIn("append-only", r.stdout)


class BreakdownRecordTests(unittest.TestCase):
    """The PROPOSED time_to_breakdown and tddb formats; fixtures are made up."""

    TTB = (FIX / "made_up_ttb.md").read_text()
    TDDB = (FIX / "made_up_tddb.md").read_text()

    def edit(self, text, old, new, row=None):
        """Replace `old` once; with `row`, edit that table row's column."""
        if row is None:
            self.assertIn(old, text)
            return text.replace(old, new, 1)
        lines = text.splitlines()
        first = next(i for i, x in enumerate(lines) if x.startswith("|---")) + 1
        cells = [c.strip() for c in lines[first + row].strip("|").split("|")]
        cells[cm.TTB_COLS.index(old)] = new
        lines[first + row] = "| " + " | ".join(cells) + " |"
        return "\n".join(lines) + "\n"

    def assertRejected(self, text, needle):
        e = cm.check_text(text)
        self.assertTrue(any(needle in x for x in e), (needle, e))

    def test_made_up_records_pass(self):
        self.assertEqual(cm.check_text(self.TTB), [])
        self.assertEqual(cm.check_text(self.TDDB), [])

    def test_censor_contradicts_ttb_status(self):
        self.assertRejected(self.edit(self.TTB, "ttb_status", "0x02", row=1),
                            "contradicts ttb_status")

    def test_first_cycle_with_unverified_pre_pulse(self):
        self.assertRejected(self.edit(self.TTB, "pre_pulse_det", "unknown", row=2),
                            "first_cycle needs")
        self.assertRejected(
            self.edit(self.TTB, "pre_pulse_evidence", "spi_only", row=2),
            "first_cycle needs")

    def test_wrong_delivered_cycles(self):
        self.assertRejected(self.edit(self.TTB, "delivered_cycles", "40", row=1),
                            "delivered_cycles '40' != 13")

    def test_hold_delivers_full_width(self):
        t = self.edit(self.TTB, "ttb_end_on_detect**: 1", "ttb_end_on_detect**: 0")
        self.assertRejected(t, "!= 40")

    def test_t_bd_with_unqualified_detector(self):
        t = self.edit(self.TTB, "qualified: made-up-qualification", "unqualified")
        self.assertRejected(t, "t_bd must be unavailable")

    def test_two_stress_voltages(self):
        self.assertRejected(self.edit(self.TTB, "vpp", "9.8 V", row=1),
                            "one stress voltage")
        self.assertRejected(
            self.edit(self.TTB, "**VPP**: 9.6 V", "**VPP**: 9.6 V, 9.8 V"),
            "one stress voltage")
        self.assertRejected(
            self.edit(self.TTB, "- **temp**", "- **VPP**: 9.8 V\n- **temp**"),
            "more than once")
        self.assertRejected(
            self.edit(self.TDDB, "| 9.5 |", "| 9.8 |"), "rows pooled")

    def test_missing_required_field(self):
        self.assertRejected(
            self.edit(self.TTB, "- **stress_onset**: made up\n", ""),
            "missing required field 'stress_onset'")
        self.assertRejected(
            self.edit(self.TDDB, "- **N_max**: 1000\n", ""),
            "missing required field 'N_max'")

    def test_unfilled_placeholder(self):
        self.assertRejected(self.edit(self.TTB, "made-up-die", "<die>"),
                            "placeholder")
        for name in ("TEMPLATE-time-to-breakdown.md", "TEMPLATE-tddb.md"):
            self.assertRejected((ROOT / "measurements" / name).read_text(),
                                "placeholder")

    def test_templates_carry_the_checked_columns_and_fields(self):
        for name, cols, fields in (
                ("TEMPLATE-time-to-breakdown.md", cm.TTB_COLS, cm.TTB_FIELDS),
                ("TEMPLATE-tddb.md", cm.TDDB_COLS, cm.TDDB_FIELDS)):
            got, header, _ = cm.parse((ROOT / "measurements" / name).read_text())
            self.assertEqual(header, cols)
            self.assertLessEqual(set(fields), set(got))

    def test_dropped_row_is_an_error(self):
        for text in (self.TTB, self.TDDB):
            # drop the last row (excluded / censored), keep the declared counts
            self.assertRejected(text.rsplit("\n|", 1)[0] + "\n", "Counts")

    def test_row_dropped_from_declared_counts_is_an_error(self):
        self.assertRejected(self.edit(self.TTB, ", no_class=1", ""), "Counts")
        self.assertRejected(self.edit(self.TDDB, "right=1, ", ""), "Counts")
        self.assertRejected(
            self.edit(self.TTB, "from fits**: 3", "from fits**: 2"),
            "Excluded from fits")

    def test_dropped_pulse_is_an_error(self):
        self.assertRejected(self.edit(self.TTB, "pulse", "3", row=1),
                            "every attempted pulse")

    def test_cross_pulse_bound_with_unverified_intact_rows_accepted(self):
        self.assertEqual(self.TTB.count("unverified_intact"), 2)
        self.assertIn("multi_pulse:1-2", self.TTB)
        self.assertEqual(cm.check_text(self.TTB), [])

    def test_single_pulse_t_bd_needs_intact(self):
        t = self.edit(self.TTB, "pre_pulse_intact", "unverified_intact", row=2)
        self.assertRejected(t, "intact-at-launch")

    def test_cross_pulse_bound_needs_both_ends(self):
        t = self.edit(self.TTB, "t_bd_evidence", "intact=unknown; rupture=x", row=1)
        self.assertRejected(t, "cross-pulse bound")

    def test_reads_n_counts_only_reads_made(self):
        self.assertRejected(self.edit(self.TTB, "reads_n", "2", row=0), "reads_n")
        self.assertRejected(self.edit(self.TTB, "rdata_bit", "0", row=0),
                            "unsampled between reads")

    def test_abnormal_pulse_has_no_class(self):
        self.assertRejected(self.edit(self.TTB, "censor", "right", row=4),
                            "no detector class")

    def test_tddb_censor_values_and_pooling(self):
        self.assertRejected(self.edit(self.TDDB, "| exact |", "| first_cycle |"),
                            "censor 'first_cycle'")
        self.assertRejected(self.edit(self.TDDB, "| min | min |", "| 2x | min |"),
                            "rows pooled")

    def test_default_path_reads_new_records(self):
        script = str(ROOT / "scripts" / "check_measurements.py")
        with tempfile.TemporaryDirectory() as d:
            rec = Path(d, "measurements", "records")
            rec.mkdir(parents=True)
            run = lambda: subprocess.run(
                [sys.executable, "-I", script], cwd=d,
                capture_output=True, text=True)
            for name, text in (("a.md", self.TTB), ("b.md", self.TDDB)):
                (rec / name).write_text(text)
                self.assertEqual(run().returncode, 0, run().stdout)
                (rec / name).write_text(text.replace("made-up-die", "<die>"))
                r = run()
                self.assertEqual(r.returncode, 1)
                self.assertIn(name, r.stdout)
                (rec / name).unlink()


if __name__ == "__main__":
    unittest.main()
