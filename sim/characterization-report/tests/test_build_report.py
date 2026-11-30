"""Targeted tests for build_report.py. Stdlib unittest; builds a tiny synthetic
evidence tree in a temp dir (no ngspice, no PDK). Run:

    python3 -m unittest discover -s sim/characterization-report/tests
"""

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import build_report as B  # noqa: E402

REPO = HERE.parent.parent.parent
PDK = "f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
EXP = "sim/cell-device-characterization"
CORNER = "typical_27c_bl1p00v"
SNAP = ("*snap\n.subckt cell_candidateN BL WL PL VB  wcap=1e-6 lcap=1e-6 "
        "wacc=0.30u lacc=0.55u\n.ends\n")


def write(p: Path, text: str):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def access_log(ioff, ron):
    return "".join(f"{k} = {v:.6e}\n" for k, v in
                   (("ioff_lo", ioff), ("ioff_mid", ioff * 2), ("ioff_hi", ioff * 3), ("ron", ron)))


def cap_log(c):
    return "".join(f"ilk_{i} = 0.000000e+00\ncval_{i} = {c:.6e}\n" for i in range(1, 6))


def record_text(rid, region, cand, ioff_hi, ron, supersedes="(none)", pdk=PDK):
    return (f"# Record {rid}\n\n- **Record ID**: {rid}\n"
            f"- **Claim**: x. Region {region} / Candidate {cand} (y)\n"
            f"- **Netlist provenance**: schematic (design/netlists/c{cand}.spice, clean tree at run time)\n"
            f"  - worst-case I_off = {ioff_hi:.4e} A -> z\n  - R_on = {ron:.4e} ohm (worst)\n"
            f"  - PDK: `gf180mcuD`, open_pdks `{pdk}` (see)\n"
            f"- **Timestamp / author**: t, a\n- **Supersedes**: {supersedes}\n")


class Fixture:
    """Two regions with deliberately different values."""

    def __init__(self, tmp: Path):
        self.root = tmp
        self.rids = {"I": "20260101-000001-aaaaaaa", "II": "20260101-000002-aaaaaaa"}
        self.vals = {"I": (1e-13, 1e4, 2e-17), "II": (5e-10, 60.0, 9e-15)}
        recs = []
        for n, (reg, rid) in enumerate(self.rids.items(), 1):
            ioff, ron, cap = self.vals[reg]
            write(tmp / f"design/netlists/cell_candidate{n}.spice", SNAP)
            write(tmp / f"{EXP}/netlist-snapshots/{rid}.spice", SNAP)
            for geom, mult in (("min", 1), ("2x", 2)):
                d = f"{EXP}/corners/{rid}/access-min_cap-{geom}"
                write(tmp / d / f"{CORNER}.log", access_log(ioff * mult, ron * mult))
                write(tmp / d / "moscap_typical_27c_nosupply.log", cap_log(cap * mult))
            write(tmp / f"{EXP}/records/{rid}.md",
                  record_text(rid, reg, n, ioff * 3 * 2, ron * 2))
            recs.append({"record_id": rid, "region": reg, "candidate": n,
                         "design_netlist": f"design/netlists/cell_candidate{n}.spice"})
        stim = {"off_gate_bias_v": [-0.3, 0.0, 0.3], "on_gate_bias_v": 3.3,
                "cv_bias_v": [-3.3, -1.65, 0.0, 1.65, 3.3]}
        self.manifest = {
            "generator_version": B.GENERATOR_VERSION, "experiment_dir": EXP, "pdk_revision": PDK,
            "required_regions": ["I", "II"],
            "grid": {"access_process": ["typical"], "moscap_process": ["moscap_typical"],
                     "temps_c": [27], "access_supply": ["bl1p00v"], "sizing_levels": ["min"],
                     "geometry_levels": ["min", "2x"], "fast_hot_corner": CORNER,
                     "slow_cold_corner": CORNER},
            "stimulus": {"1": stim, "2": stim}, "measurement_notes": ["n"], "records": recs,
        }
        self.pin()

    def pin(self):
        for sel in self.manifest["records"]:
            sel.update(B.record_pins(self.root, EXP, sel))
        self.path = self.root / "sim/characterization-report/inputs.json"
        write(self.path, json.dumps(self.manifest, indent=2) + "\n")

    def build(self):
        rep, md, _ = B.build(self.root, self.path)
        return rep, md

    def region(self, rep, reg):
        return next(r for r in rep["regions"] if r["region"] == reg)


class SyntheticTests(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.fx = Fixture(Path(self._t.name))

    def kinds(self, rep):
        return {d["kind"] for d in rep["disclosures"]}

    def test_split_populations_never_pooled(self):
        rep, md = self.fx.build()
        r1, r2 = self.fx.region(rep, "I"), self.fx.region(rep, "II")
        for reg, r in (("I", r1), ("II", r2)):
            ioff, ron, cap = self.fx.vals[reg]
            for geom, mult in (("min", 1), ("2x", 2)):
                e = r["sub_configs"][f"access-min_cap-{geom}"]["access_corners"][CORNER]
                self.assertAlmostEqual(e["ron_ohm"]["value"], ron * mult, places=6)
                self.assertAlmostEqual(e["ioff_a"]["+0.3V"]["value"], ioff * mult * 3, delta=1e-22)
                c = r["sub_configs"][f"access-min_cap-{geom}"]["cap_corners"]["moscap_typical_27c_nosupply"]
                self.assertAlmostEqual(c["capacitance_f"]["+0V"]["value"], cap * mult, delta=1e-22)
        # different geometry sub-configs of one region stay separate and differ
        self.assertNotEqual(
            r1["sub_configs"]["access-min_cap-min"]["worst_case"],
            r1["sub_configs"]["access-min_cap-2x"]["worst_case"])
        # no pooled/aggregate keys anywhere at the report top level
        self.assertFalse({"mean", "average", "pooled", "overall"} & set(rep))

    def test_every_value_has_locator_into_its_own_log(self):
        rep, _ = self.fx.build()
        for r in rep["regions"]:
            for sub in r["sub_configs"].values():
                for cid, e in sub["access_corners"].items():
                    for v in list(e["ioff_a"].values()) + [e["ron_ohm"]]:
                        path, key = v["source"].split("#")
                        self.assertIn(r["record_id"], path)
                        self.assertTrue(path.endswith(f"{cid}.log"))
                        self.assertTrue((self.fx.root / path).is_file())
                        self.assertEqual(B.parse_scalar((self.fx.root / path).read_text(), key), v["value"])

    def test_unmeasured_and_scope_always_disclosed(self):
        rep, md = self.fx.build()
        self.assertEqual({u["quantity"] for u in rep["unmeasured"]},
                         {"programming_yield", "full_sense_margin", "retention"})
        self.assertTrue(all(u["status"] == "unmeasured" for u in rep["unmeasured"]))
        self.assertEqual(rep["status"], "incomplete")
        self.assertFalse(rep["item_8_contract"]["met"])
        self.assertIn("not cover the whole block", rep["scope"])
        self.assertIn("NOT met", md)

    def test_deterministic(self):
        a = B.canonical(self.fx.build()[0])
        b = B.canonical(self.fx.build()[0])
        self.assertEqual(a, b)

    def test_headline_cross_check_consistent(self):
        rep, _ = self.fx.build()
        self.assertEqual(set(self.fx.region(rep, "I")["record_headline_cross_check"]["result"].values()),
                         {"consistent"})

    def test_missing_input_log(self):
        rid = self.fx.rids["II"]
        p = self.fx.root / f"{EXP}/corners/{rid}/access-min_cap-2x/{CORNER}.log"
        p.unlink()
        self.fx.pin()  # re-pin so the hole is a missing corner, not a hash mismatch
        rep, md = self.fx.build()
        self.assertIn("missing_corner", self.kinds(rep))
        self.assertEqual(rep["status"], "incomplete")
        e = self.fx.region(rep, "II")["sub_configs"]["access-min_cap-2x"]["access_corners"][CORNER]
        self.assertEqual(e["status"], "missing")
        self.assertNotIn("ron_ohm", e)
        self.assertIn("MISSING/FAILED", md)
        # region I is unaffected
        self.assertEqual(self.fx.region(rep, "I")["record_status"], "ok")

    def test_missing_record_file(self):
        (self.fx.root / f"{EXP}/records/{self.fx.rids['I']}.md").unlink()
        rep, _ = self.fx.build()
        r = self.fx.region(rep, "I")
        self.assertEqual(r["record_status"], "missing")
        self.assertEqual(r["sub_configs"], {})
        self.assertEqual(rep["status"], "incomplete")

    def test_missing_region_selection(self):
        self.fx.manifest["records"].pop()
        self.fx.pin()
        rep, _ = self.fx.build()
        self.assertIn("missing_region", self.kinds(rep))

    def test_failed_corner(self):
        rid = self.fx.rids["I"]
        write(self.fx.root / f"{EXP}/corners/{rid}/access-min_cap-min/{CORNER}.log",
              "ioff_lo = 1e-13\nError: no convergence\n")
        self.fx.pin()
        rep, _ = self.fx.build()
        self.assertIn("failed_corner", self.kinds(rep))
        self.assertEqual(self.fx.region(rep, "I")["record_status"], "failed")

    def test_hash_mismatch_excludes_values(self):
        rid = self.fx.rids["I"]
        p = self.fx.root / f"{EXP}/corners/{rid}/access-min_cap-min/{CORNER}.log"
        p.write_text(p.read_text() + "\n")  # evidence moved after pinning
        rep, _ = self.fx.build()
        r = self.fx.region(rep, "I")
        self.assertEqual(r["record_status"], "hash_mismatch")
        self.assertEqual(r["sub_configs"], {})

    def test_superseded_record_is_stale(self):
        newer = "20260102-000000-bbbbbbb"
        write(self.fx.root / f"{EXP}/records/{newer}.md",
              record_text(newer, "I", 1, 1.0, 1.0, supersedes=self.fx.rids["I"]))
        rep, _ = self.fx.build()
        r = self.fx.region(rep, "I")
        self.assertEqual(r["record_status"], "superseded")
        self.assertEqual(r["sub_configs"], {})
        self.assertIn(newer, [d["detail"] for d in rep["disclosures"] if d["kind"] == "superseded"][0])
        self.assertEqual(self.fx.region(rep, "II")["record_status"], "ok")

    def test_design_netlist_drift_is_stale(self):
        write(self.fx.root / "design/netlists/cell_candidate2.spice", SNAP + "* edited\n")
        rep, _ = self.fx.build()
        self.assertEqual(self.fx.region(rep, "II")["record_status"], "stale")
        self.assertEqual(rep["status"], "incomplete")

    def test_incompatible_pdk_revision(self):
        rid = self.fx.rids["II"]
        write(self.fx.root / f"{EXP}/records/{rid}.md",
              record_text(rid, "II", 2, 1.0, 1.0, pdk="0" * 40))
        self.fx.pin()
        rep, _ = self.fx.build()
        self.assertEqual(self.fx.region(rep, "II")["record_status"], "incompatible")

    def test_incompatible_region_claim(self):
        self.fx.manifest["records"][0]["region"] = "II"
        self.fx.pin()
        rep, _ = self.fx.build()
        self.assertEqual(self.fx.region(rep, "II")["record_status"] in ("incompatible", "ok"), True)
        self.assertIn("incompatible", self.kinds(rep))

    def test_inconsistent_headline_disclosed(self):
        rid = self.fx.rids["I"]
        write(self.fx.root / f"{EXP}/records/{rid}.md", record_text(rid, "I", 1, 9.9e-3, 2e4))
        self.fx.pin()
        rep, _ = self.fx.build()
        self.assertIn("inconsistent_record_headline", self.kinds(rep))

    def test_envelope_refused_unless_complete(self):
        rep, _ = self.fx.build()
        with self.assertRaises(SystemExit):
            B.envelope_for(rep)

    def test_bundle_is_append_only(self):
        out = self.fx.root / "sim/characterization-report"
        self.assertEqual(B.main(["--root", str(self.fx.root)]), 0)
        self.assertEqual(B.main(["--root", str(self.fx.root), "--check"]), 0)
        bundle = next((out / "bundles").iterdir())
        (bundle / "report.md").write_text("tampered")
        self.assertEqual(B.main(["--root", str(self.fx.root)]), 2)
        self.assertEqual(B.main(["--root", str(self.fx.root), "--check"]), 1)


# ---------------------------------------------------------------------------
# klt_run_report inputs (#603)
# ---------------------------------------------------------------------------

CV_BIASES = [-3.3, -1.65, 0.0, 1.65, 3.3]
CAPS = [2.3e-17, 1.0e-16, 5.0e-16, 2.0e-15, 3.983e-15]
CV_RUN = "20261129-000003-ccccccc"
CV_AC_W = 2 * 3.141592653589793 * 1e3


def klt_report(corners, design, design_sha, job, *, pdk=PDK, errored=False):
    """The parts of a committed klt run report the generator reads."""
    return {
        "corner_count": len(corners), "passed": sum(c["status"] == "pass" for c in corners),
        "errored": errored, "corners": corners,
        "environment": {
            "engine_version": "47",
            "backend": {"resolved": "batch", "source": "flag", "requested": "batch"},
            "netlist_closure": [{"path": design, "scope": "repo", "sha256": design_sha}],
            "remote": {"provider": "aws-batch-fleet", "job_id": job, "state": "done",
                       "runner_klt_version": "0.9.0", "client_klt_version": "0.9.3",
                       "runner_compatibility": "match",
                       "worker_environment": {"pdk": {"stamp_text": f"open_pdks {pdk}"}}},
        },
        "provenance": {"pdk": {"name": "gf180mcuD", "version": f"open_pdks {pdk}"}},
    }


def access_corners(proc, temp, vread, ioff, ron, on, biases):
    ioff_c = [{"corner_id": f"{proc}/vbl={vread:.3f}_vwl={b:.3f}V/{temp}C", "process": proc,
               "temperature_c": temp, "supply_v": {"vbl": vread, "vwl": b}, "status": "pass",
               "measurements": [{"name": "ibl", "value": -ioff * (i + 1)}]} for i, b in enumerate(biases)]
    ron_c = [{"corner_id": f"{proc}/vbl={vread:.3f}_vwl={on:.3f}V/{temp}C", "process": proc,
              "temperature_c": temp, "supply_v": {"vbl": vread, "vwl": on}, "status": "pass",
              "measurements": [{"name": "ire", "value": -vread / ron}, {"name": "iim", "value": 0.0},
                               {"name": "vre", "value": vread}, {"name": "vim", "value": 0.0}]}]
    return ioff_c, ron_c


def cv_corners(proc, temp, caps, leak_s):
    """caps: C at each of CV_BIASES; V(PL) = -bias, |I(vpl)| = leak_s * |V(PL)| in dc."""
    ilk, cval = [], []
    for b, c in zip(CV_BIASES, caps):
        vpl = -b
        cid = f"{proc}/{vpl:.3f}V/{temp}C"
        ilk.append({"corner_id": cid, "process": proc, "temperature_c": temp, "supply_v": {"vpl": vpl},
                    "status": "pass", "measurements": [{"name": "ipl", "value": -leak_s * vpl}]})
        cval.append({"corner_id": cid, "process": proc, "temperature_c": temp, "supply_v": {"vpl": vpl},
                     "status": "pass", "measurements": [{"name": "ire", "value": 0.0},
                                                         {"name": "iim", "value": -CV_AC_W * c}]})
    return ilk, cval


def klt_record_text(rid, region, cand, subs, pdk=PDK, supersedes="(none)", cv=False):
    L = [f"# Record {rid}", "",
         f"- **Record ID**: {rid}",
         f"- **Claim**: `spec/architecture.md#3-x`. Region {region} / Candidate {cand} (`spec/split-axis-plan.md`).",
         f"- **PDK revision**: open_pdks `{pdk}` (verified from `gf180mcuD/SOURCES`; pin `{pdk}`); fleet runner",
         f"- **Netlist provenance**: schematic (`design/netlists/cell_candidate{cand}.spice`, included unchanged)"]
    if not cv:
        L.append("- **Result** (one block per sub-configuration; nothing is averaged across sub-configurations):")
        for s, (i, r) in subs.items():
            L += [f"  - **{s}**",
                  f"    - klt corners: ioff 3 (pass 3), ron 1 (pass 1); unresolved: 0; batch jobs `klt-sim-aa` / `klt-sim-bb`",
                  f"    - fast/hot/high-read corner `{CORNER}`: worst |I_off| over OFF-gate biases = {i:.4e} A -> 31 x = {31 * i:.4e} A",
                  f"    - slow/cold/low-read corner `{CORNER}`: R_on = {r:.4e} ohm"]
    L += ["- **Links**: x", "- **Timestamp / author**: t, agent-builder", f"- **Supersedes**: {supersedes}", ""]
    return "\n".join(L)


class KltFixture:
    """Two regions whose access and capacitor evidence are klt run reports."""

    def __init__(self, tmp: Path):
        self.root = tmp
        self.runs = {"I": "20261106-000001-aaaaaaa", "II": "20261106-000002-aaaaaaa"}
        self.vals = {"I": (1e-13, 1e4, 1.0), "II": (5e-10, 60.0, 4.5)}   # ioff, ron, cap scale
        recs = []
        for n, (reg, run) in enumerate(self.runs.items(), 1):
            ioff, ron, cscale = self.vals[reg]
            design = f"design/netlists/cell_candidate{n}.spice"
            write(tmp / design, SNAP)
            dsha = B.sha256_file(tmp / design)
            subs = {}
            for geom, mult in (("min", 1), ("2x", 2)):
                sub = f"access-min_cap-{geom}"
                subs[sub] = (ioff * 3 * mult, ron * mult)
                ic, rc = access_corners("typical", 27, 1.0, ioff * mult, ron * mult, 3.3, (-0.3, 0.0, 0.3))
                lc, cc = cv_corners("moscap_typical", 27, [c * cscale * mult for c in CAPS], 1e-15)
                runsub = f"{EXP}/klt/runs/{run}/c{n}_{sub}"
                for w, corners, job in (("ioff", ic, "klt-sim-aa"), ("ron", rc, "klt-sim-bb")):
                    write(tmp / runsub / w / "report.json", json.dumps(klt_report(corners, design, dsha, job)))
                cvsub = f"{EXP}/klt/runs/{CV_RUN}/c{n}_{sub}"
                for w, corners, job in (("ilk", lc, "klt-sim-cc"), ("cval", cc, "klt-sim-dd")):
                    write(tmp / cvsub / w / "report.json", json.dumps(klt_report(corners, design, dsha, job)))
            write(tmp / f"{EXP}/records/{run}-c{n}.md", klt_record_text(f"{run}-c{n}", reg, n, subs))
            write(tmp / f"{EXP}/records/{CV_RUN}-c{n}-cv.md",
                  klt_record_text(f"{CV_RUN}-c{n}-cv", reg, n, {}, cv=True))
            recs.append({
                "input_type": "klt_run_report", "record_id": f"{run}-c{n}", "region": reg, "candidate": n,
                "design_netlist": design,
                "access": {"record_id": f"{run}-c{n}", "run_dir": f"{EXP}/klt/runs/{run}",
                           "reports": {s: {w: "" for w in ("ioff", "ron")} for s in subs}},
                "capacitor": {"record_id": f"{CV_RUN}-c{n}-cv", "run_dir": f"{EXP}/klt/runs/{CV_RUN}",
                              "reports": {s: {w: "" for w in ("ilk", "cval")} for s in subs}},
            })
        stim = {"off_gate_bias_v": [-0.3, 0.0, 0.3], "on_gate_bias_v": 3.3, "cv_bias_v": list(CV_BIASES)}
        self.manifest = {
            "generator_version": B.GENERATOR_VERSION, "experiment_dir": EXP, "pdk_revision": PDK,
            "required_regions": ["I", "II"],
            "grid": {"access_process": ["typical"], "moscap_process": ["moscap_typical"],
                     "temps_c": [27], "access_supply": ["bl1p00v"], "sizing_levels": ["min"],
                     "geometry_levels": ["min", "2x"], "fast_hot_corner": CORNER,
                     "slow_cold_corner": CORNER},
            "stimulus": {"1": stim, "2": stim}, "measurement_notes": ["n"], "records": recs,
        }
        self.pin()

    def pin(self):
        for sel in self.manifest["records"]:
            for bench, pins in B.record_pins(self.root, EXP, sel).items():
                sel[bench].update(pins)
        self.path = self.root / "sim/characterization-report/inputs.json"
        write(self.path, json.dumps(self.manifest, indent=2) + "\n")

    def build(self):
        rep, md, _ = B.build(self.root, self.path)
        return rep, md

    @staticmethod
    def region(rep, reg):
        return next(r for r in rep["regions"] if r["region"] == reg)

    def report_path(self, reg, sub, req):
        sel = next(s for s in self.manifest["records"] if s["region"] == reg)
        bench = "access" if req in ("ioff", "ron") else "capacitor"
        return B.klt_report_path(sel[bench]["run_dir"], sel["candidate"], sub, req)

    def rewrite_report(self, reg, sub, req, mutate):
        """mutate(report dict) -> applied in place; the file is rewritten but NOT re-pinned."""
        p = self.root / self.report_path(reg, sub, req)
        rep = json.loads(p.read_text())
        mutate(rep)
        p.write_text(json.dumps(rep))


class KltInputTests(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory()
        self.addCleanup(self._t.cleanup)
        self.fx = KltFixture(Path(self._t.name))

    def kinds(self, rep):
        return {d["kind"] for d in rep["disclosures"]}

    def test_known_values_are_keyed_per_sub_configuration_and_corner(self):
        rep, _ = self.fx.build()
        for reg in ("I", "II"):
            r = self.fx.region(rep, reg)
            ioff, ron, cscale = self.fx.vals[reg]
            self.assertEqual(r["record_status"], "ok")
            self.assertEqual(r["input_type"], "klt_run_report")
            for geom, mult in (("min", 1), ("2x", 2)):
                sub = r["sub_configs"][f"access-min_cap-{geom}"]
                e = sub["access_corners"][CORNER]
                self.assertEqual(e["status"], "ok")
                self.assertEqual(e["klt_status"], {"ioff": "pass", "ron": "pass"})
                self.assertAlmostEqual(e["ioff_a"]["+0.3V"]["value"], ioff * mult * 3, delta=1e-22)
                self.assertAlmostEqual(e["ioff_a"]["-0.3V"]["value"], ioff * mult, delta=1e-22)
                self.assertAlmostEqual(e["ron_ohm"]["value"], ron * mult, places=6)
                self.assertEqual(e["ron_ohm"]["on_gate_bias_v"], 3.3)
                c = sub["cap_corners"]["moscap_typical_27c_nosupply"]
                self.assertEqual(c["status"], "ok")
                self.assertEqual(list(c["capacitance_f"]), ["-3.3V", "-1.65V", "+0V", "+1.65V", "+3.3V"])
                for b, base in zip(CV_BIASES, CAPS):
                    self.assertAlmostEqual(c["capacitance_f"][f"{b:+g}V"]["value"], base * cscale * mult, delta=1e-26)
                    # V(PL) = -bias and |I(vpl)| = g * |V(PL)|: the bench's sign convention
                    self.assertEqual(c["capacitance_f"][f"{b:+g}V"]["vpl_v"], -b)
                    self.assertAlmostEqual(c["leakage_a"][f"{b:+g}V"]["value"], 1e-15 * abs(b), delta=1e-30)
            # the two geometry sub-configurations of one region stay separate
            self.assertNotEqual(sub["worst_case"], r["sub_configs"]["access-min_cap-min"]["worst_case"])
        self.assertEqual(rep["status"], "incomplete")
        self.assertEqual(self.kinds(rep), set())

    def test_every_value_has_a_locator_into_its_pinned_report(self):
        rep, _ = self.fx.build()
        for r in rep["regions"]:
            for sub_id, sub in r["sub_configs"].items():
                for cid, e in sub["access_corners"].items():
                    for v in list(e["ioff_a"].values()) + [e["ron_ohm"]]:
                        path, key = v["source"].split("#")
                        self.assertTrue((self.fx.root / path).is_file(), path)
                        self.assertIn(sub_id, path)
                        self.assertEqual(B.sha256_file(self.fx.root / path),
                                         r["provenance"]["pins"]["reports"]["access"][sub_id][path.split("/")[-2]])
                        rep_ = json.loads((self.fx.root / path).read_text())
                        corner_id, meas = re.fullmatch(r"corners\[([^\]]+)\]\.(.+)", key).groups()
                        corner = next(c for c in rep_["corners"] if c["corner_id"] == corner_id)
                        self.assertEqual((corner["process"], corner["temperature_c"]),
                                         (e["process"], e["temp_c"]))
                        vals = {m["name"]: m["value"] for m in corner["measurements"]}
                        if meas == "ibl":
                            self.assertEqual(abs(vals["ibl"]), v["value"])
                        else:
                            self.assertEqual(meas, "ire,iim,vre,vim")
                            z = complex(vals["vre"], vals["vim"]) / -complex(vals["ire"], vals["iim"])
                            self.assertAlmostEqual(z.real, v["value"], places=6)
                for cid, c in sub["cap_corners"].items():
                    for bias, v in c["capacitance_f"].items():
                        path, key = v["source"].split("#")
                        corner_id, meas = re.fullmatch(r"corners\[([^\]]+)\]\.(.+)", key).groups()
                        self.assertEqual(meas, "ire,iim")
                        corner = next(x for x in json.loads((self.fx.root / path).read_text())["corners"]
                                      if x["corner_id"] == corner_id)
                        vals = {m["name"]: m["value"] for m in corner["measurements"]}
                        self.assertAlmostEqual(((vals["ire"] ** 2 + vals["iim"] ** 2) ** 0.5) / CV_AC_W, v["value"], delta=1e-28)
                        l = c["leakage_a"][bias]
                        self.assertIn("].ipl", l["source"])
                        self.assertTrue((self.fx.root / l["source"].split("#")[0]).is_file())

    def test_batch_job_ids_and_versions_are_carried(self):
        rep, _ = self.fx.build()
        r = self.fx.region(rep, "I")
        run = r["provenance"]["run_reports"]
        self.assertEqual(run["access"]["access-min_cap-min"]["ioff"]["job_id"], "klt-sim-aa")
        self.assertEqual(run["capacitor"]["access-min_cap-min"]["cval"]["job_id"], "klt-sim-dd")
        self.assertEqual(run["access"]["access-min_cap-min"]["ioff"]["backend"], "batch")
        self.assertEqual(run["access"]["access-min_cap-min"]["ioff"]["runner_klt_version"], "0.9.0")
        self.assertEqual(run["access"]["access-min_cap-min"]["ioff"]["engine_version"], "47")
        self.assertEqual(r["provenance"]["pdk_revision"], PDK)

    def test_headline_cross_check_consistent(self):
        rep, _ = self.fx.build()
        for r in rep["regions"]:
            for res in r["record_headline_cross_check"]["result"].values():
                self.assertEqual(set(res.values()), {"consistent"})

    def test_inconsistent_record_line_is_disclosed(self):
        rid = self.fx.runs["I"] + "-c1"
        p = self.fx.root / f"{EXP}/records/{rid}.md"
        p.write_text(p.read_text().replace("R_on = 1.0000e+04 ohm", "R_on = 9.0000e+04 ohm"))
        self.fx.pin()
        rep, _ = self.fx.build()
        self.assertIn("inconsistent_record_headline", self.kinds(rep))
        self.assertEqual(self.fx.region(rep, "I")["record_headline_cross_check"]["result"]["access-min_cap-min"]["slow_cold_worst_ron_ohm"],
                         "inconsistent")

    def test_failed_corner_keeps_the_klt_status_and_excludes_the_values(self):
        self.fx.rewrite_report("II", "access-min_cap-2x", "ioff",
                               lambda d: d["corners"][1].update(status="error"))
        self.fx.pin()
        rep, md = self.fx.build()
        self.assertIn("failed_corner", self.kinds(rep))
        self.assertEqual(rep["status"], "incomplete")
        r = self.fx.region(rep, "II")
        self.assertEqual(r["record_status"], "failed")
        e = r["sub_configs"]["access-min_cap-2x"]["access_corners"][CORNER]
        self.assertEqual(e["status"], "failed")
        self.assertEqual(e["klt_status"], {"ioff": ["error", "pass"], "ron": "pass"})
        self.assertNotIn("ioff_a", e)
        self.assertNotIn("ron_ohm", e)
        self.assertIn("klt status error", e["detail"])
        self.assertIn("MISSING/FAILED", md)
        # the other sub-configuration and the other region are unaffected
        self.assertEqual(r["sub_configs"]["access-min_cap-min"]["access_corners"][CORNER]["status"], "ok")
        self.assertEqual(self.fx.region(rep, "I")["record_status"], "ok")

    def test_missing_corner(self):
        for req in ("ioff", "ron"):
            self.fx.rewrite_report("I", "access-min_cap-2x", req,
                                   lambda d: d["corners"].clear())
        self.fx.rewrite_report("II", "access-min_cap-min", "cval",
                               lambda d: d["corners"].pop(2))
        self.fx.pin()
        rep, _ = self.fx.build()
        self.assertIn("missing_corner", self.kinds(rep))
        e = self.fx.region(rep, "I")["sub_configs"]["access-min_cap-2x"]["access_corners"][CORNER]
        self.assertEqual(e["status"], "missing")
        self.assertNotIn("ron_ohm", e)
        # one absent bias point makes the capacitor corner failed, not silently thinner
        c = self.fx.region(rep, "II")["sub_configs"]["access-min_cap-min"]["cap_corners"]["moscap_typical_27c_nosupply"]
        self.assertEqual(c["status"], "failed")
        self.assertIn("capacitance at bias +0 V absent", c["detail"])
        self.assertNotIn("capacitance_f", c)

    def test_changed_report_hash_excludes_the_values(self):
        p = self.fx.root / self.fx.report_path("II", "access-min_cap-min", "cval")
        p.write_text(p.read_text() + "\n")  # evidence moved after pinning
        rep, _ = self.fx.build()
        r = self.fx.region(rep, "II")
        self.assertEqual(r["record_status"], "hash_mismatch")
        self.assertEqual(r["sub_configs"], {})
        self.assertEqual(self.fx.region(rep, "I")["record_status"], "ok")

    def test_changed_record_hash_excludes_the_values(self):
        p = self.fx.root / f"{EXP}/records/{CV_RUN}-c2-cv.md"
        p.write_text(p.read_text().replace("t, agent-builder", "t2, agent-builder"))
        rep, _ = self.fx.build()
        self.assertEqual(self.fx.region(rep, "II")["record_status"], "hash_mismatch")

    def test_superseded_record_is_stale(self):
        run = self.fx.runs["I"]
        newer = "20261201-000000-ddddddd-c1"
        write(self.fx.root / f"{EXP}/records/{newer}.md",
              klt_record_text(newer, "I", 1, {}, supersedes=f"`{run}-c1` (re-run)"))
        rep, _ = self.fx.build()
        r = self.fx.region(rep, "I")
        self.assertEqual(r["record_status"], "superseded")
        self.assertEqual(r["sub_configs"], {})
        # a capacitor record supersedes only capacitor records
        newer_cv = "20261201-000000-ddddddd-c2-cv"
        write(self.fx.root / f"{EXP}/records/{newer_cv}.md",
              klt_record_text(newer_cv, "II", 2, {}, supersedes=f"`{CV_RUN}-c2-cv`", cv=True))
        rep, _ = self.fx.build()
        self.assertEqual(self.fx.region(rep, "II")["record_status"], "superseded")

    def test_executed_pdk_stamp_off_the_pin_is_incompatible(self):
        def restamp(d):
            d["environment"]["remote"]["worker_environment"]["pdk"]["stamp_text"] = "open_pdks " + "0" * 40
        self.fx.rewrite_report("II", "access-min_cap-min", "ron", restamp)
        self.fx.pin()
        rep, _ = self.fx.build()
        r = self.fx.region(rep, "II")
        self.assertEqual(r["record_status"], "incompatible")
        self.assertIn("executed worker PDK stamp", rep["disclosures"][0]["detail"])

    def test_record_pdk_revision_off_the_pin_is_incompatible(self):
        rid = self.fx.runs["II"] + "-c2"
        p = self.fx.root / f"{EXP}/records/{rid}.md"
        p.write_text(p.read_text().replace(PDK, "0" * 40))
        self.fx.pin()
        rep, _ = self.fx.build()
        self.assertEqual(self.fx.region(rep, "II")["record_status"], "incompatible")

    def test_design_netlist_drift_is_stale(self):
        write(self.fx.root / "design/netlists/cell_candidate2.spice", SNAP + "* edited\n")
        rep, _ = self.fx.build()
        self.assertEqual(self.fx.region(rep, "II")["record_status"], "stale")
        self.assertEqual(rep["status"], "incomplete")
        self.assertEqual(self.fx.region(rep, "I")["record_status"], "ok")

    def test_selection_without_a_design_netlist_has_no_netlist_defaults(self):
        sel = self.fx.manifest["records"][0]
        del sel["design_netlist"]
        region, _ = B.load_klt_record(self.fx.root, self.fx.manifest, sel, {})
        self.assertEqual(region["record_status"], "ok")
        self.assertIsNone(region["netlist_defaults"])
        self.assertIsNone(region["provenance"]["design_netlist"])

    def test_errored_report_rejects_the_record(self):
        self.fx.rewrite_report("I", "access-min_cap-min", "ioff", lambda d: d.update(errored=True))
        self.fx.pin()
        rep, _ = self.fx.build()
        self.assertEqual(self.fx.region(rep, "I")["record_status"], "failed")
        self.assertEqual(self.fx.region(rep, "I")["sub_configs"], {})

    def test_missing_report_file(self):
        (self.fx.root / self.fx.report_path("I", "access-min_cap-min", "ilk")).unlink()
        rep, _ = self.fx.build()
        self.assertEqual(self.fx.region(rep, "I")["record_status"], "missing")

    def test_print_pins_round_trips_the_manifest(self):
        import contextlib
        import io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self.assertEqual(B.main(["--root", str(self.fx.root), "--print-pins"]), 0)
        text, printed = buf.getvalue(), []
        while text.strip():
            obj, end = json.JSONDecoder().raw_decode(text.lstrip())
            printed.append(obj)
            text = text.lstrip()[end:]
        self.assertEqual(len(printed), 2)
        for obj, sel in zip(printed, self.fx.manifest["records"]):
            self.assertEqual(obj["input_type"], "klt_run_report")
            self.assertEqual(obj["access"], sel["access"])
            self.assertEqual(obj["capacitor"], sel["capacitor"])

    def test_bundle_is_append_only_and_deterministic(self):
        out = self.fx.root / "sim/characterization-report"
        self.assertEqual(B.main(["--root", str(self.fx.root)]), 0)
        self.assertEqual(B.main(["--root", str(self.fx.root), "--check"]), 0)
        (next((out / "bundles").iterdir()) / "report.json").write_text("{}")
        self.assertEqual(B.main(["--root", str(self.fx.root), "--check"]), 1)


class KltCvRequestTests(unittest.TestCase):
    """The checked-in capacitor C-V request set follows tb_moscap_cv.spice."""

    @classmethod
    def setUpClass(cls):
        from harness.modload import load_module
        cls.MK = load_module(REPO / EXP / "klt" / "mk_klt_requests.py", "test_mk_klt_requests")

    def test_every_sub_configuration_has_the_ilk_cval_pair_on_the_cv_body(self):
        n = 0
        for cand in self.MK.RE.CANDIDATES:
            biases = self.MK.RE.cv_bias_points(cand)
            for sizing in self.MK.RE.SIZING_LEVELS:
                for geometry in self.MK.RE.GEOM_LEVELS:
                    d = REPO / EXP / "klt" / "requests" / self.MK.sub_dir_name(cand, sizing, geometry)
                    body = (d / "body_cv.spice").read_text()
                    f = self.MK.NF.fmt
                    self.assertIn(f"VBL BL 0 DC 0\n", body)
                    self.assertIn(f"VWL WL 0 DC {f(cand.moscap_wl_on)}\n", body)
                    self.assertIn("VPL PL 0 DC 0 AC 1\n", body)
                    self.assertNotIn("VBL BL 0 DC 0 AC", body)
                    for w in ("ilk", "cval"):
                        req = json.loads((d / f"{w}.json").read_text())
                        self.assertEqual(req["netlist"], "body_cv.spice")
                        self.assertEqual([p["name"] for p in req["corners"]["process"]], list(self.MK.C.MOSCAP_CORNERS))
                        self.assertEqual(req["corners"]["temperature_c"], list(self.MK.C.TEMPS_C))
                        # V(PL) = -bias: the bench's sign convention, no negative zero
                        self.assertEqual(req["corners"]["supply_v"], {"vpl": [0.0 if b == 0 else -b for b in biases]})
                        n += 1
                    ilk = json.loads((d / "ilk.json").read_text())
                    cval = json.loads((d / "cval.json").read_text())
                    self.assertEqual(ilk["analysis"], {"kind": "dc", "args": "vbl 0 0 1"})
                    self.assertEqual([m["name"] for m in ilk["measurements"]], ["ipl"])
                    self.assertEqual(cval["analysis"], {"kind": "ac", "args": "lin 1 1e3 1e3"})
                    self.assertEqual([m["name"] for m in cval["measurements"]], ["ire", "iim"])
        self.assertEqual(n, 24)

    def test_checked_in_cv_requests_are_what_the_generator_emits(self):
        for cand in self.MK.RE.CANDIDATES:
            d = REPO / EXP / "klt" / "requests" / self.MK.sub_dir_name(cand, "min", "min")
            self.assertEqual(json.loads((d / "ilk.json").read_text()), self.MK.cv_leak_request(cand))
            self.assertEqual(json.loads((d / "cval.json").read_text()), self.MK.cv_ac_request(cand))

    def test_access_requests_are_bundled_with_moscap_typical_cv_with_typical_access(self):
        d = REPO / EXP / "klt" / "requests" / "c2_access-min_cap-min"
        access = json.loads((d / "ioff.json").read_text())["corners"]["process"]
        cv = json.loads((d / "ilk.json").read_text())["corners"]["process"]
        self.assertEqual([p["name"] for p in access], ["typical", "ff", "ss", "fs", "sf"])
        self.assertTrue(all(p["sections"][-1] == "moscap_typical" for p in access))
        self.assertEqual([p["name"] for p in cv], ["moscap_typical", "moscap_ff", "moscap_ss"])
        self.assertTrue(all(p["sections"][0] == "typical" for p in cv))
        self.assertTrue(all(s["section"] == "typical" for p in cv for s in p["sections"] if isinstance(s, dict)))


class CommittedBundleTests(unittest.TestCase):
    #: The klt runs the committed inputs.json selects: the re-qualified access-device
    #: bench (PDK f6eeac7d) and the first `klt sim` capacitor C-V campaign (#603).
    CV_RUN = "20261129-205033-429d0c3"
    ACCESS_RUNS = {"I": "20261106-041630-f3fc70a", "II": "20261106-042521-f3fc70a", "III": "20261106-042145-f3fc70a"}

    def test_committed_bundle_reproduces_byte_for_byte(self):
        self.assertEqual(B.main(["--root", str(REPO), "--check"]), 0)

    def test_stale_bundle_is_left_in_place_as_evidence(self):
        stale = REPO / "sim/characterization-report/bundles/b96b46d29e4f"
        self.assertTrue((stale / "report.json").is_file())
        self.assertTrue((stale / "report.md").is_file())
        old = json.loads((stale / "report.json").read_text())
        self.assertEqual([r["record_id"][:8] for r in old["regions"]], ["20260909"] * 3)
        current = B.sha256_file(REPO / "sim/characterization-report/inputs.json")[:12]
        self.assertNotEqual(old["bundle_id"], current)
        self.assertTrue((REPO / f"sim/characterization-report/bundles/{current}/report.json").is_file())

    def test_committed_report_states_unmeasured_and_scope(self):
        inputs = REPO / "sim/characterization-report/inputs.json"
        rep, _, bid = B.build(REPO, inputs)
        self.assertEqual(rep["status"], "incomplete")
        self.assertEqual(rep["status_reason"], "unmeasured quantities remain")
        self.assertEqual(rep["disclosures"], [])
        self.assertEqual([r["region"] for r in rep["regions"]], ["I", "II", "III"])
        self.assertTrue(all(r["record_status"] == "ok" for r in rep["regions"]))
        self.assertTrue(all(r["input_type"] == "klt_run_report" for r in rep["regions"]))
        self.assertEqual(rep["inputs_manifest"]["sha256"][:12], bid)
        # three distinct populations: values differ between regions
        worst = {r["region"]: r["sub_configs"]["access-min_cap-min"]["worst_case"]["max_ron_ohm_any_corner"]["value"]
                 for r in rep["regions"]}
        self.assertEqual(len(set(worst.values())), 3)
        caps = {r["region"]: r["sub_configs"]["access-min_cap-min"]["cap_corners"]["moscap_ss_125c_nosupply"]
                ["capacitance_f"]["+3.3V" if r["candidate"] != 2 else "+3V"]["value"] for r in rep["regions"]}
        self.assertEqual(len(set(caps.values())), 3)

    def test_committed_report_carries_the_full_pvt_grid_with_klt_status_and_job_ids(self):
        inputs = REPO / "sim/characterization-report/inputs.json"
        rep, _, _ = B.build(REPO, inputs)
        grid = rep["grid"]
        n_acc = len(grid["access_process"]) * len(grid["temps_c"]) * len(grid["access_supply"])
        n_cap = len(grid["moscap_process"]) * len(grid["temps_c"])
        for r in rep["regions"]:
            reg, n = r["region"], r["candidate"]
            run = r["provenance"]["run_reports"]
            self.assertEqual(r["provenance"]["pdk_revision"], PDK)
            for sid, sub in r["sub_configs"].items():
                self.assertEqual(len(sub["access_corners"]), n_acc)
                self.assertEqual(len(sub["cap_corners"]), n_cap)
                self.assertTrue(all(e["status"] == "ok" and e["klt_status"] == {"ioff": "pass", "ron": "pass"}
                                    for e in sub["access_corners"].values()), (reg, sid))
                self.assertTrue(all(e["status"] == "ok" and e["klt_status"] == {"ilk": "pass", "cval": "pass"}
                                    for e in sub["cap_corners"].values()), (reg, sid))
                for e in sub["cap_corners"].values():
                    self.assertEqual(len(e["capacitance_f"]), 5)
                    self.assertEqual(len(e["leakage_a"]), 5)
                for bench, reqs, run_id in (("access", ("ioff", "ron"), self.ACCESS_RUNS[reg]),
                                            ("capacitor", ("ilk", "cval"), self.CV_RUN)):
                    for req in reqs:
                        rp = run[bench][sid][req]
                        self.assertEqual(rp["backend"], "batch")
                        self.assertTrue(rp["job_id"].startswith("klt-sim-"), rp)
                        self.assertIn(f"/runs/{run_id}/", rp["path"])
                        self.assertEqual(B.sha256_file(REPO / rp["path"]), r["provenance"]["pins"]["reports"][bench][sid][req])
                        # the batch job id is the one in the committed klt report itself
                        klt = json.loads((REPO / rp["path"]).read_text())
                        self.assertEqual(klt["environment"]["remote"]["job_id"], rp["job_id"])
            self.assertEqual({v for res in r["record_headline_cross_check"]["result"].values()
                              for v in res.values()}, {"consistent"})


# ---------------------------------------------------------------------------
# Facade introspection (#622): build_report.py is the CLI over model.py + loaders.py + render.py
# ---------------------------------------------------------------------------

SOURCES = (B.M, B.LOADERS, B.RENDER)


class DirParity(unittest.TestCase):
    """The facade re-exports the three siblings' surface through a module ``__getattr__``
    (plus a subset eagerly at import). ``dir()`` does not consult ``__getattr__``, so the
    facade also defines ``__dir__``: these tests pin that parity -- every public name of the
    three library modules is visible to ``dir()`` and resolves by ``getattr`` through the
    facade, and the facade's own names stay listed."""

    def test_dir_does_not_raise_and_is_sorted(self):
        d = dir(B)
        self.assertIsInstance(d, list)
        self.assertEqual(d, sorted(d))

    def test_dir_lists_reexported_library_names(self):
        d = dir(B)
        for n in ("record_pins", "superseders", "klt_superseders", "GENERATOR_VERSION",   # model.py
                  "KLT_REQS", "load_klt_record", "load_record", "assemble_report",         # loaders.py
                  "render_md", "envelope_for"):                                           # render.py
            self.assertIn(n, d, n)

    def test_every_public_sibling_name_is_listed_and_resolves(self):
        d = dir(B)
        for src in SOURCES:
            for n in dir(src):
                if n.startswith("_"):
                    continue
                self.assertIn(n, d, n)
                self.assertTrue(hasattr(B, n), n)

    def test_every_sibling_name_resolves_to_the_first_sibling_defining_it(self):
        """Public and private alike (the loaders' ``_parse_access`` and model.py's
        ``_populate_sub_configs`` stay reachable as ``B.<name>``): the facade forwards a
        name to the first sibling defining it; its own names win."""
        own = set(vars(B))
        for n in {n for src in SOURCES for n in vars(src) if not n.startswith("__")} - own:
            first = next(src for src in SOURCES if n in vars(src))
            self.assertIs(getattr(B, n), vars(first)[n], n)

    def test_own_facade_names_stay_listed_and_local(self):
        for n in ("build", "main", "HERE", "DEFAULT_ROOT", "M", "LOADERS", "RENDER"):
            self.assertIn(n, dir(B), n)
            self.assertIn(n, vars(B), n)

    def test_siblings_share_one_model_and_model_imports_no_sibling(self):
        """The import graph is {loaders.py, render.py} -> model.py: both siblings reuse the
        facade's already-loaded model, and model.py defines nothing from theirs."""
        self.assertIs(B.LOADERS.M, B.M)
        self.assertIs(B.RENDER.M, B.M)
        self.assertIs(sys.modules["sim_cr_model"], B.M)
        for n in ("load_record", "load_klt_record", "assemble_report", "render_md", "envelope_for", "KLT"):
            self.assertFalse(hasattr(B.M, n), n)


if __name__ == "__main__":
    unittest.main()
