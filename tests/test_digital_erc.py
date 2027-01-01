"""Supply-island and well-tie ERC of the routed antifuse_digital_top (issue
#820). Each post-A2 route has its own report and fault-control record under
layout/erc/, beside the unchanged pre-A2 report. The committed files are
re-read with no engine: each report is a clean run of the committed GDS and
spec, on the layout its LVS report and the placed macro are pinned to; each
control record describes the same inputs and a fault detected in every well and
substrate region; and the README quotes the recorded values.
layout/erc/run_digital_erc.sh is then driven with stand-ins for klt, which
records its argv, and for the region reader. Stdlib only, plus jq for the
runner. CI replays both routes with the real tools.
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
DECK = {"name": "gf180mcu",
        "content_hash": "sha256:0eb6df1bafc5106ec50bd58479dbd7cda36bb685f1ef18cd3a2244a6e7e48666", "released": True}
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
                self.assertEqual(provenance["deck"], DECK)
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
                # In every region the GDS draws for the tie, not just in one.
                for name, tie in control["missing_ties"].items():
                    self.assertEqual((tie["count"], tie["regions_without_finding"]), (tie["regions"], []), name)
                self.assertGreater(control["missing_ties"]["nwell_vdd"]["regions"], 1)
                self.assertEqual(control["missing_ties"]["psub_vss"]["regions"], 1)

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
                for tie in ("nwell_vdd", "psub_vss"):
                    self.assertEqual(row[f"Missing `{tie}` ties"],
                                     "{count} of {regions}".format(**control["missing_ties"][tie]))
                self.assertEqual(row["Islands (VDD, VSS)"], "1, 1")


def bbox(bottom: int, top: int) -> dict:
    return {"left": 0, "bottom": bottom, "right": 100, "top": top}


# What the region reader reports for every route: two n-wells and the substrate.
WELL_1, WELL_2, SUBSTRATE = bbox(10, 20), bbox(30, 40), bbox(0, 50)
REGIONS = {"nwell_vdd": [WELL_1, WELL_2], "psub_vss": [SUBSTRATE]}

# A stand-in for klt erc. Its reports are the committed post-A2 report with the
# inputs it was given and, as klt does, their digests taken after the run. The
# scratch spec of the control is recognised by the net its n-well tie names.
# KLT_FAULT selects a tool misbehaviour, a layout fault, or a change to an input
# in the checkout while klt runs.
KLT_STUB = r"""#!/bin/sh
echo "$@" >> "$KLT_LOG"
[ "$1" = erc ] || exit 64
if [ "$2" = "--check" ]; then
  [ -f "$3" ] || exit 1
  exit 0
fi
GDS=$2 SPEC=$3
digest() { sha256sum "$1" | cut -d' ' -f1; }
report() {
  jq --arg gds "$GDS" --arg spec "$SPEC" --arg gds_sha "${READ:-$(digest "$GDS")}" --arg spec_sha "$(digest "$SPEC")" \
     --arg status "$1" --argjson findings "$2" "
    .file.path = \$gds | .spec = \$spec | .erc_status = \$status |
    .erc_findings = \$findings | .erc_finding_count = (\$findings | length) |
    .provenance.input.content_hash = \"sha256:\" + \$gds_sha |
    .provenance.spec.content_hash = \"sha256:\" + \$spec_sha |
    .provenance.klt_version = \"stub\" | ${EDIT:-.}" "$TEMPLATE"
}
tie() { echo "{\"rule\": \"erc.missing_tie\", \"layer\": \"$1\", \"net\": \"$2\", \"bbox\": $3}"; }
well_1=$(tie nwell_vdd VSS "$WELL_1"); well_2=$(tie nwell_vdd VSS "$WELL_2"); substrate=$(tie psub_vss VDD "$SUBSTRATE")
if jq -e '.ties[] | select(.name == "nwell_vdd") | .net == "VSS"' "$3" > /dev/null; then
  case "$KLT_FAULT" in
    blind) report clean '[]'; exit 4 ;;
    nwell_only) report violations "[$well_1, $well_2]"; exit 3 ;;
    one_well) report violations "[$well_1, $substrate]"; exit 3 ;;
    same_well_twice) report violations "[$well_1, $well_1, $substrate]"; exit 3 ;;
    stray) report violations "[$well_1, $well_2, $substrate, $(tie nwell_vdd VDD "$WELL_1")]"; exit 3 ;;
    short) EDIT='.nets[0].matched_islands = 2' ;;
    lost_rail) EDIT='.nets |= .[:1]' ;;
    control_no_deck) EDIT='.provenance.deck = null' ;;
    control_other_input) READ=0 ;;
    control_crash) exit 2 ;;
  esac
  report violations "[$well_1, $well_2, $substrate]"; exit 3
fi
case "$KLT_FAULT" in
  findings) report violations "[$(tie nwell_vdd VDD "$WELL_1")]"; exit 3 ;;
  crash) exit 2 ;;
  no_deck) EDIT='.provenance.deck = null' ;;
  other_input) READ=0 ;;
  replace:*) echo replaced > "$CHECKOUT/${KLT_FAULT#replace:}.new"
             mv "$CHECKOUT/${KLT_FAULT#replace:}.new" "$CHECKOUT/${KLT_FAULT#replace:}" ;;
esac
report clean '[]'; exit 4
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
        report = load("layout/erc/digital_erc_report.json")
        report["provenance"]["input"]["content_hash"] = "sha256:" + hashlib.sha256(b"GDS of rtl/pnr").hexdigest()
        self.pre_a2_text = json.dumps(report)
        self.pre_a2.write_text(self.pre_a2_text)
        self.klt = self.tmp / "klt"
        self.klt.write_text(KLT_STUB)
        self.klt.chmod(0o755)
        self.log = self.tmp / "klt.log"
        self.regions = self.tmp / "well_regions"
        self.regions.write_text("#!/bin/sh\necho \"$REGIONS\"\n")
        self.regions.chmod(0o755)

    def run_runner(self, *args, fault="", regions=REGIONS, **extra):
        self.log.write_text("")
        args = [word for arg in args for word in arg.split()]
        env = dict(os.environ, KLT_CMD=str(self.klt), KLT_LOG=str(self.log), KLT_FAULT=fault,
                   CHECKOUT=str(self.root), TEMPLATE=str(ERC / "a2/digital_erc_report.json"),
                   WELL_REGIONS_CMD=str(self.regions), REGIONS=json.dumps(regions), WELL_1=json.dumps(WELL_1),
                   WELL_2=json.dumps(WELL_2), SUBSTRATE=json.dumps(SUBSTRATE), **extra)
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
                                 {"nwell_vdd": {"unreached_net": "VSS", "regions": 2, "count": 2,
                                                "regions_without_finding": []},
                                  "psub_vss": {"unreached_net": "VDD", "regions": 1, "count": 1,
                                               "regions_without_finding": []}})
        # The committed spec is never edited and the pre-A2 report is left alone.
        self.assertEqual((self.root / SPEC).read_bytes(), (ROOT / SPEC).read_bytes())
        self.assertEqual(self.pre_a2.read_text(), self.pre_a2_text)

    def test_pre_a2_routes_are_never_generated(self):
        for selector in ("", "--n3"):
            with self.subTest(selector=selector):
                result, calls = self.run_runner(selector)
                self.assertEqual(result.returncode, 2)
                self.assertIn("pre-A2", result.stderr)
                self.assertEqual(calls, [])
        self.assertEqual(self.pre_a2.read_text(), self.pre_a2_text)
        self.assertFalse((self.root / "layout/erc/n3").exists())

    def test_nothing_is_written_unless_the_run_is_clean_and_the_control_is_detected(self):
        for fault in ("findings", "crash", "no_deck", "other_input", "blind", "nwell_only", "stray", "short",
                      "lost_rail", "control_no_deck", "control_other_input", "control_crash"):
            with self.subTest(fault=fault):
                result, _ = self.run_runner("--a2", fault=fault)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertFalse((self.root / "layout/erc/a2").exists())

    def test_a_region_the_control_does_not_report_is_rejected_and_the_files_are_kept(self):
        # A tap wired to the wrong rail beside a good one leaves the clean run
        # clean; only the missing finding of its own well shows it.
        self.run_runner("--a2")
        committed = [path.read_bytes() for path in self.outputs("layout/erc/a2")]
        undrawn, undetected = "draws no region", "not detected in every well and substrate region"
        for fault, regions, message in (("one_well", REGIONS, undetected), ("same_well_twice", REGIONS, undetected),
                                        ("", dict(REGIONS, nwell_vdd=[]), undrawn)):
            for mode in ("", "--rerun"):
                with self.subTest(fault=fault, mode=mode):
                    result, _ = self.run_runner("--a2", mode, fault=fault, regions=regions)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertIn(message, result.stderr)
                    self.assertEqual([path.read_bytes() for path in self.outputs("layout/erc/a2")], committed)
        # The unreported well is named, even when another is reported twice.
        result, _ = self.run_runner("--a2", fault="same_well_twice")
        for edge, value in WELL_2.items():
            self.assertRegex(result.stderr, rf'(?m)^\+ +"{edge}": {value},?$')

    def test_an_input_replaced_during_the_run_is_rejected_and_the_files_are_kept(self):
        # klt digests its inputs after reading them, so a report alone can carry
        # the digest of a layout that was never checked.
        self.run_runner("--a2")
        committed = [path.read_bytes() for path in self.outputs("layout/erc/a2")]
        for changed in ("rtl/pnr/a2/" + GDS, SPEC):
            with self.subTest(changed=changed):
                original = (self.root / changed).read_bytes()
                result, calls = self.run_runner("--a2", fault=f"replace:{changed}")
                self.assertEqual((self.root / changed).read_text(), "replaced\n")
                self.assertEqual(result.returncode, 1)
                # Both runs still read the original: only the last comparison fails.
                self.assertEqual(len(calls), 2)
                self.assertEqual(result.stderr, f"run_digital_erc.sh: {changed} changed during the run\n")
                self.assertEqual([path.read_bytes() for path in self.outputs("layout/erc/a2")], committed)
                (self.root / changed).write_bytes(original)

    def test_an_incomplete_or_foreign_control_record_is_rejected(self):
        for selector in ROUTES:
            self.run_runner(selector)
        path = self.outputs("layout/erc/a2")[1]
        text = path.read_text()
        edits = {
            "dropped tie": lambda record, control: control["missing_ties"].pop("nwell_vdd"),
            "no ties": lambda record, control: control["missing_ties"].clear(),
            "dropped rail": lambda record, control: control["islands"].pop("VSS"),
            "split rail": lambda record, control: control["islands"].update(VDD=2),
            "own net": lambda record, control: control["missing_ties"]["nwell_vdd"].update(unreached_net="VDD"),
            "unreported region": lambda record, control: control["missing_ties"]["nwell_vdd"].update(count=1),
            "other totals": lambda record, control: control["missing_ties"]["nwell_vdd"].update(regions=3, count=3),
            "other finding": lambda record, control: control.update(other_findings=1),
            "other tool": lambda record, control: record.update(klt_version="0.0.0"),
            "no control": lambda record, control: record["controls"].clear(),
            "other layout": lambda record, control: record["route"].update(sha256="0" * 64),
            "other spec": lambda record, control: record["spec"].update(sha256="0" * 64),
        }
        texts = {"other route": self.outputs("layout/erc/n3/a2")[1].read_text()}
        for name, edit in edits.items():
            record = json.loads(text)
            edit(record, record["controls"]["swapped_tie_nets"])
            texts[name] = json.dumps(record, indent=2) + "\n"
        for name, edited in texts.items():
            path.write_text(edited)
            for mode in ("--check", "--rerun"):
                with self.subTest(edit=name, mode=mode):
                    result, _ = self.run_runner("--a2", mode)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("is not the record of a control detected", result.stderr)
        # The same record against a GDS that draws another well.
        path.write_text(text)
        result, _ = self.run_runner("--a2", "--check", regions=dict(REGIONS, nwell_vdd=[WELL_1, WELL_2, bbox(42, 48)]))
        self.assertEqual(result.returncode, 1)
        path.unlink()
        for mode in ("--check", "--rerun"):
            self.assertEqual(self.run_runner("--a2", mode)[0].returncode, 1)

    def test_a_report_without_the_pinned_deck_or_full_coverage_is_rejected_before_klt_runs(self):
        self.run_runner("--a2")
        edits = {
            "no deck": lambda report: report["provenance"].update(deck=None),
            "other deck": lambda report: report["provenance"]["deck"].update(name="sky130"),
            "other deck content": lambda report: report["provenance"]["deck"].update(content_hash="sha256:" + "0" * 64),
            "undeclared layer": lambda report: report["erc_coverage"].update(
                layers_in_stream_without_declaration=["49/0"]),
            "skipped tie": lambda report: report["erc_coverage"]["checked"].remove('erc.missing_tie:["nwell_vdd"]'),
            "dropped rail": lambda report: report["nets"].pop(),
            "split rail": lambda report: report["nets"][0].update(matched_islands=2),
            "violations": lambda report: report.update(erc_status="violations"),
        }
        for path, selector in ((self.outputs("layout/erc/a2")[0], "--a2"), (self.pre_a2, "")):
            text = path.read_text()
            for name, edit in edits.items():
                report = json.loads(text)
                edit(report)
                path.write_text(json.dumps(report))
                for mode in ("--check", "--rerun"):
                    with self.subTest(selector=selector, edit=name, mode=mode):
                        result, calls = self.run_runner(selector, mode)
                        self.assertEqual(result.returncode, 1)
                        self.assertIn("is not a clean report of", result.stderr)
                        self.assertEqual(calls, [])
            path.write_text(text)

    def test_a_report_of_another_route_or_spec_is_rejected_before_klt_runs(self):
        for selector in ROUTES:
            self.run_runner(selector)
        reports = {selector: self.outputs(out)[0] for selector, (_, out, _) in (*ROUTES.items(), ("", PRE_A2))}
        texts = {selector: path.read_text() for selector, path in reports.items()}
        other_spec = json.dumps(dict(json.loads(texts["--a2"]), spec="layout/erc/supplies.json"))
        swaps = [(selector, text) for selector in reports for other, text in texts.items() if other != selector]
        for selector, text in (*swaps, ("--a2", other_spec)):
            reports[selector].write_text(text)
            for mode in ("--check", "--rerun"):
                with self.subTest(selector=selector, mode=mode, report=text[:80]):
                    result, calls = self.run_runner(selector, mode)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("is not a clean report of", result.stderr)
                    self.assertEqual(calls, [])
            reports[selector].write_text(texts[selector])

    def test_the_selection_comes_only_from_well_formed_arguments(self):
        for selector in ROUTES:
            self.run_runner(selector)
        # SEL in the environment does not change the route.
        for selector, out in (("--a2", "layout/erc/a2"), ("", "layout/erc")):
            result, calls = self.run_runner(selector, "--check", SEL="n3")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(calls, [["erc", "--check", f"{out}/digital_erc_report.json"]])
        for args in ("--rerun --n3 --a2", "--check --a2", "--a2 --n3", "--a2 --check --rerun", "--a2 --force"):
            with self.subTest(args=args):
                result, calls = self.run_runner(args)
                self.assertEqual(result.returncode, 2)
                self.assertIn("usage:", result.stderr)
                self.assertEqual(calls, [])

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

    def test_changed_inputs_make_the_committed_files_stale(self):
        self.run_runner("--a2")
        for stale in ("rtl/pnr/a2/" + GDS, SPEC):
            original = (self.root / stale).read_bytes()
            (self.root / stale).write_bytes(original + b"\n")
            for mode in ("--check", "--rerun"):
                with self.subTest(stale=stale, mode=mode):
                    result, calls = self.run_runner("--a2", mode)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("is not a clean report of", result.stderr)
                    self.assertEqual(calls, [])
            (self.root / stale).write_bytes(original)

    def test_rerun_rejects_a_control_that_no_longer_reproduces(self):
        self.run_runner("--a2")
        for fault in ("blind", "nwell_only", "stray", "short", "lost_rail"):
            with self.subTest(fault=fault):
                result, _ = self.run_runner("--a2", "--rerun", fault=fault)
                self.assertEqual(result.returncode, 1)
                self.assertIn("not detected", result.stderr)


if __name__ == "__main__":
    unittest.main()
