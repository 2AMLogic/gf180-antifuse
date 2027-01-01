"""Supply-island and well-tie ERC of the routed antifuse_digital_top (issue
#820). Each post-A2 route has its own report and fault-control record under
layout/erc/, beside the unchanged pre-A2 report. The committed files are
re-read with no engine: each report is a clean run of the committed GDS and
spec, on the layout its LVS report and the placed macro are pinned to; each
control record describes the same inputs and a detected fault; and the README
quotes the recorded values. layout/erc/run_digital_erc.sh is then driven with
a stand-in for klt that records its argv. Stdlib only, plus jq for the runner.
"""

import hashlib
import json
import os
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ERC = ROOT / "layout/erc"
SPEC = "layout/erc/supplies_digital.json"
GDS = "antifuse_digital_top.gds"
# selector -> (place-and-route directory, ERC directory, README route label)
ROUTES = {"--a2": ("rtl/pnr/a2", "layout/erc/a2", "post-A2 N = 32"),
          "--n3 --a2": ("rtl/pnr/n3/a2", "layout/erc/n3/a2", "post-A2 N = 3")}
PRE_A2 = ("rtl/pnr", "layout/erc", "pre-A2 N = 32")
CHECKED = ['erc.floating_gate:[]', 'erc.missing_tie:["nwell_vdd"]', 'erc.missing_tie:["psub_vss"]',
           'erc.net_connectivity:["VDD"]', 'erc.net_connectivity:["VSS"]']
ERC_ARGS = ["--top", "antifuse_digital_top", "--deck", "gf180mcu", "--findings-only", "--compact",
            "--omit-antenna-tables", "--format", "json"]


def sha(path: str) -> str:
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def load(path: str) -> dict:
    return json.loads((ROOT / path).read_text())


def readme_rows(heading: str) -> dict:
    """The table under a README heading, keyed by the route label of its first cell."""
    section = (ERC / "README.md").read_text().split(f"### {heading}\n", 1)[1].split("\n### ", 1)[0]
    rows = [[cell.strip() for cell in line.strip("|").split("|")]
            for line in section.splitlines() if line.startswith("|")]
    return {row[0].split(",")[0]: dict(zip(rows[0], row)) for row in rows[2:]}


class CommittedDigitalErcTests(unittest.TestCase):
    def test_each_report_is_a_clean_run_of_its_committed_route(self):
        for pnr, out, label in (*ROUTES.values(), PRE_A2):
            with self.subTest(route=label):
                report = load(f"{out}/digital_erc_report.json")
                self.assertEqual(report["file"], {"path": f"{pnr}/{GDS}", "scope": "repo"})
                self.assertEqual(report["spec"], SPEC)
                provenance = report["provenance"]
                self.assertEqual(provenance["input"]["content_hash"], "sha256:" + sha(f"{pnr}/{GDS}"))
                self.assertEqual(provenance["spec"]["content_hash"], "sha256:" + sha(SPEC))
                self.assertEqual((provenance["klt_version"], provenance["klayout_version"]),
                                 ("0.8.0", "0.30.14"))
                self.assertEqual((report["erc_status"], report["erc_finding_count"], report["erc_findings"]),
                                 ("clean", 0, []))
                self.assertEqual({net["name"]: (net["matched_islands"], net["expected_islands"])
                                  for net in report["nets"]}, {"VDD": (1, 1), "VSS": (1, 1)})
                coverage = report["erc_coverage"]
                self.assertEqual(coverage["checked"], CHECKED)
                for empty in ("skipped", "inapplicable", "unknown", "layers_in_stream_without_declaration"):
                    self.assertEqual(coverage[empty], [], empty)
                self.assertEqual(coverage["checked_by_well_assertion"], ['erc.missing_tie:["psub_vss"]'])
                # A connectivity result only: the antenna half was not graded.
                self.assertEqual((report["findings_only"], report["status"]), (True, "not_checked"))
                self.assertEqual(report["compact"]["floating_gate_checked"], report["gate_count"])

    def test_post_a2_reports_cover_the_layouts_lvs_and_the_placed_macros_are_pinned_to(self):
        placed = {entry["gds"]: entry["gds_sha256"] for entry in
                  load("layout/antifuse_macro/macro_manifest.json")["variant_digital_macros"].values()}
        for pnr, out, label in ROUTES.values():
            with self.subTest(route=label):
                digest = load(f"{out}/digital_erc_report.json")["provenance"]["input"]["content_hash"]
                pin = (ROOT / pnr / f"{GDS}.lvs.sha256").read_text().split()
                self.assertEqual(digest, "sha256:" + pin[0])
                self.assertEqual(load(f"{pnr}/antifuse_digital_top.lvs.report.json")["status"], "match")
                self.assertEqual(digest, "sha256:" + placed[f"{pnr}/{GDS}"])
        self.assertEqual(set(placed), {f"{pnr}/{GDS}" for pnr, _, _ in ROUTES.values()})

    def test_each_control_record_describes_the_report_inputs_and_a_detected_fault(self):
        for pnr, out, label in ROUTES.values():
            with self.subTest(route=label):
                record = load(f"{out}/digital_erc_controls.json")
                report = load(f"{out}/digital_erc_report.json")
                self.assertEqual(record["route"], {"path": f"{pnr}/{GDS}", "sha256": sha(f"{pnr}/{GDS}")})
                self.assertEqual(record["spec"], {"path": SPEC, "sha256": sha(SPEC)})
                self.assertEqual((record["klt_version"], record["klayout_version"]),
                                 (report["provenance"]["klt_version"], report["provenance"]["klayout_version"]))
                self.assertEqual(list(record["controls"]), ["swapped_tie_nets"])
                control = record["controls"]["swapped_tie_nets"]
                self.assertEqual((control["exit_code"], control["erc_status"], control["other_findings"]),
                                 (3, "violations", 0))
                self.assertEqual(control["islands"], {"VDD": 1, "VSS": 1})
                # Every tie of the spec fails, against the net it was pointed at.
                ties = {tie["name"]: tie["net"] for tie in load(SPEC)["ties"]}
                self.assertEqual({name: tie["unreached_net"] for name, tie in control["missing_ties"].items()},
                                 {name: {"VDD": "VSS", "VSS": "VDD"}[net] for name, net in ties.items()})
                self.assertGreater(control["missing_ties"]["nwell_vdd"]["count"], 1)
                self.assertEqual(control["missing_ties"]["psub_vss"]["count"], 1)

    def test_readme_quotes_the_recorded_routes_and_control_counts(self):
        routes, controls = readme_rows("Routes checked"), readme_rows("Fault control")
        for pnr, out, label in (*ROUTES.values(), PRE_A2):
            with self.subTest(route=label):
                report = load(f"{out}/digital_erc_report.json")
                row = routes[label]
                self.assertIn(f"`{pnr}/{GDS}`", row["Route"])
                self.assertEqual(row["GDS sha256"], f"`{sha(f'{pnr}/{GDS}')}`")
                self.assertIn(f"({Path(out).relative_to('layout/erc') / 'digital_erc_report.json'})", row["Report"])
                placed = load(f"{pnr}/antifuse_digital_top.pnr.report.json")["power"]["placed"]["tapcells"]
                self.assertEqual((row["Placed tapcells"], row["Gates"], row["Findings"]),
                                 (str(placed), str(report["gate_count"]), str(report["erc_finding_count"])))
                self.assertEqual(row["Islands (VDD, VSS)"], "1, 1")
                self.assertEqual(row["Ties checked"], "`nwell_vdd`, `psub_vss`")
        for pnr, out, label in ROUTES.values():
            with self.subTest(control=label):
                control = load(f"{out}/digital_erc_controls.json")["controls"]["swapped_tie_nets"]
                row = controls[label]
                self.assertEqual((row["Missing `nwell_vdd` ties"], row["Missing `psub_vss` ties"]),
                                 tuple(str(control["missing_ties"][tie]["count"]) for tie in ("nwell_vdd", "psub_vss")))
                self.assertEqual(row["Islands (VDD, VSS)"], "1, 1")


# A stand-in for klt erc. The scratch spec of the control is recognised by the
# net its n-well tie names. KLT_FAULT selects a tool misbehaviour to inject.
KLT_STUB = r"""#!/bin/sh
echo "$@" >> "$KLT_LOG"
[ "$1" = erc ] || exit 64
if [ "$2" = "--check" ]; then
  [ -f "$3" ] || exit 1
  exit 0
fi
report() {
  echo "{\"erc_status\": \"$1\", \"erc_finding_count\": $2, \"erc_findings\": $3,
        \"nets\": [{\"name\": \"VDD\", \"matched_islands\": ${ISLANDS:-1}}, {\"name\": \"VSS\", \"matched_islands\": 1}],
        \"provenance\": {\"klt_version\": \"stub\", \"klayout_version\": \"stub\"}}"
}
tie() { echo "{\"rule\": \"erc.missing_tie\", \"layer\": \"$1\", \"net\": \"$2\"}"; }
if jq -e '.ties[] | select(.name == "nwell_vdd") | .net == "VSS"' "$3" > /dev/null; then
  case "$KLT_FAULT" in
    blind) report clean 0 '[]'; exit 4 ;;
    nwell_only) report violations 2 "[$(tie nwell_vdd VSS), $(tie nwell_vdd VSS)]"; exit 3 ;;
    short) ISLANDS=2 ;;
  esac
  report violations 3 "[$(tie nwell_vdd VSS), $(tie nwell_vdd VSS), $(tie psub_vss VDD)]"; exit 3
fi
case "$KLT_FAULT" in
  findings) report violations 1 "[$(tie nwell_vdd VDD)]"; exit 3 ;;
  crash) exit 2 ;;
esac
report clean 0 '[]'; exit 4
"""


@unittest.skipUnless(shutil.which("jq"), "layout/erc/run_digital_erc.sh needs jq")
class DigitalErcRunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = self.tmp / "repo"
        for pnr in ("rtl/pnr", "rtl/pnr/n3", "rtl/pnr/a2", "rtl/pnr/n3/a2"):
            (self.root / pnr).mkdir(parents=True)
            (self.root / pnr / GDS).write_bytes(b"GDS of " + pnr.encode())
        (self.root / "layout/erc").mkdir(parents=True)
        for name in ("run_digital_erc.sh", "supplies_digital.json"):
            shutil.copy2(ERC / name, self.root / "layout/erc" / name)
        self.pre_a2 = self.root / "layout/erc/digital_erc_report.json"
        self.pre_a2.write_text("pre-A2 report\n")
        self.klt = self.tmp / "klt"
        self.klt.write_text(KLT_STUB)
        self.klt.chmod(0o755)
        self.log = self.tmp / "klt.log"

    def run_runner(self, *args, fault=""):
        self.log.write_text("")
        args = [word for arg in args for word in arg.split()]
        env = dict(os.environ, KLT_CMD=str(self.klt), KLT_LOG=str(self.log), KLT_FAULT=fault)
        result = subprocess.run([str(self.root / "layout/erc/run_digital_erc.sh"), *args],
                                cwd=self.tmp, env=env, capture_output=True, text=True)
        return result, [shlex.split(line) for line in self.log.read_text().splitlines()]

    def outputs(self, out):
        return [self.root / out / name for name in ("digital_erc_report.json", "digital_erc_controls.json")]

    def test_generation_runs_the_spec_then_the_control_on_the_selected_route(self):
        for selector, (pnr, out, _) in ROUTES.items():
            with self.subTest(selector=selector):
                result, calls = self.run_runner(selector)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls[0], ["erc", f"{pnr}/{GDS}", SPEC, *ERC_ARGS])
                self.assertEqual([calls[1][:2], calls[1][3:]], [["erc", f"{pnr}/{GDS}"], ERC_ARGS])
                self.assertNotEqual(calls[1][2], SPEC)
                self.assertEqual(len(calls), 2)
                report, record = (json.loads(path.read_text()) for path in self.outputs(out))
                self.assertEqual(report["erc_status"], "clean")
                gds = hashlib.sha256(b"GDS of " + pnr.encode()).hexdigest()
                self.assertEqual(record["route"], {"path": f"{pnr}/{GDS}", "sha256": gds})
                self.assertEqual(record["spec"], {"path": SPEC, "sha256": sha(SPEC)})
                self.assertEqual(record["controls"]["swapped_tie_nets"]["missing_ties"],
                                 {"nwell_vdd": {"unreached_net": "VSS", "count": 2},
                                  "psub_vss": {"unreached_net": "VDD", "count": 1}})
        # The committed spec is never edited and the pre-A2 report is left alone.
        self.assertEqual((self.root / SPEC).read_bytes(), (ROOT / SPEC).read_bytes())
        self.assertEqual(self.pre_a2.read_text(), "pre-A2 report\n")

    def test_pre_a2_routes_are_never_generated(self):
        for selector in ("", "--n3"):
            with self.subTest(selector=selector):
                result, calls = self.run_runner(selector)
                self.assertEqual(result.returncode, 2)
                self.assertIn("pre-A2", result.stderr)
                self.assertEqual(calls, [])
        self.assertEqual(self.pre_a2.read_text(), "pre-A2 report\n")
        self.assertFalse((self.root / "layout/erc/n3").exists())

    def test_nothing_is_written_unless_the_run_is_clean_and_the_control_is_detected(self):
        for fault in ("findings", "crash", "blind", "nwell_only", "short"):
            with self.subTest(fault=fault):
                result, _ = self.run_runner("--a2", fault=fault)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse((self.root / "layout/erc/a2").exists())

    def test_check_and_rerun_follow_the_selector(self):
        for selector, (pnr, out, _) in ROUTES.items():
            self.run_runner(selector)
            report = f"{out}/digital_erc_report.json"
            with self.subTest(selector=selector):
                result, calls = self.run_runner(selector, "--check")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls, [["erc", "--check", report]])
                result, calls = self.run_runner(selector, "--rerun")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(calls[0], ["erc", "--check", report, "--rerun"])
                self.assertEqual([calls[1][:2], len(calls)], [["erc", f"{pnr}/{GDS}"], 2])
        # The pre-A2 report has no control record: only klt's own replay runs.
        for mode in ("--check", "--rerun"):
            with self.subTest(pre_a2=mode):
                result, calls = self.run_runner(mode)
                self.assertEqual(result.returncode, 0, result.stderr)
                expected = ["erc", "--check", "layout/erc/digital_erc_report.json"]
                self.assertEqual(calls, [expected + ([mode] if mode == "--rerun" else [])])
        result, _ = self.run_runner("--n3", "--check")
        self.assertNotEqual(result.returncode, 0)

    def test_check_rejects_a_control_record_of_another_layout_or_spec(self):
        self.run_runner("--a2")
        for stale in ("rtl/pnr/a2/" + GDS, SPEC):
            with self.subTest(stale=stale):
                original = (self.root / stale).read_bytes()
                (self.root / stale).write_bytes(original + b"\n")
                result, _ = self.run_runner("--a2", "--check")
                self.assertEqual(result.returncode, 1)
                self.assertIn("does not describe", result.stderr)
                (self.root / stale).write_bytes(original)
        (self.root / "layout/erc/a2/digital_erc_controls.json").unlink()
        result, _ = self.run_runner("--a2", "--check")
        self.assertEqual(result.returncode, 1)

    def test_rerun_rejects_a_control_that_no_longer_reproduces(self):
        self.run_runner("--a2")
        record = self.root / "layout/erc/a2/digital_erc_controls.json"
        committed = record.read_text()
        result, _ = self.run_runner("--a2", "--rerun", fault="blind")
        self.assertEqual(result.returncode, 1)
        self.assertIn("not detected", result.stderr)
        drifted = json.loads(committed)
        drifted["controls"]["swapped_tie_nets"]["missing_ties"]["nwell_vdd"]["count"] += 1
        record.write_text(json.dumps(drifted, indent=2) + "\n")
        result, _ = self.run_runner("--a2", "--rerun")
        self.assertEqual(result.returncode, 1)
        self.assertIn("differs", result.stderr)


if __name__ == "__main__":
    unittest.main()
