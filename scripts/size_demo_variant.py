"""Print or check the Run 3 shared-placement area budget (µm and µm²) as JSON."""

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "layout/array_core"))
sys.path.insert(0, str(ROOT / "sim/harness"))
import pdk as pdk_pin
from regions import I

# Issue #595's shared-host comparison figure. Host terms remain open in #203.
BUDGET = 250_000
TARGET_N = 3
VARIANT_DIR_RE = re.compile(r"gf180mcu[A-Z]")
HOST_SIGNALS = ["SCLK", "CS_N", "MOSI", "MISO", "clk", "rst_n"]
DEDICATED = ["VPP", "VDDH_I", "VCLAMP", "IREF"]
POWER_PADS = 4 + 4  # DVDD + DVSS in the standard quarter-slot template
RING_PITCH = 104  # larger of the quarter-slot CoB mask's two edge pitches (µm)
PAD_WIDTH, PAD_DEPTH = 75, 350  # asig_5p0 5LM LEF cell dimensions (µm)
# Reserve one full ring position per dedicated pad in the host allocation.
PAD_AREA = len(DEDICATED) * RING_PITCH * PAD_DEPTH
GAP, CHANNEL = 5, 10  # estimated spacing within/between macro groups
FD_IO_LEF_COMMIT = "40cdef6d74ec5c9b7d596c147df94c98366afc5b"
PRECHECK_COMMIT = "493be696a6573dc3ff0431f2c5eca061cdbe3733"

GDS_MASTERS = {
    "Gmin": "layout/cell_candidate1/cell_candidate1.gds",
    "G2x": "layout/cell_candidate1_Amin_G2x/cell_candidate1_Amin_G2x.gds",
    "A2x_Gmin": "layout/cell_candidate1_A2x_Gmin/cell_candidate1_A2x_Gmin.gds",
    "A2x_G2x": "layout/cell_candidate1_A2x_G2x/cell_candidate1_A2x_G2x.gds",
    "level_shifter": "layout/array_addressing/ls_hv06/ls_hv06.gds",
    "pass_gate": "layout/array_addressing/pg_n06/pg_n06.gds",
    "digital": "rtl/pnr/a2/antifuse_digital_top.gds",
    "digital_n3": "rtl/pnr/n3/a2/antifuse_digital_top.gds",
    "digital_n3_dense": "rtl/pnr/n3/a2_u70/antifuse_digital_top.gds",
    "demo_legs": "layout/demo_legs/nine_port/demo_legs.gds",
    "pl_driver": "layout/array_addressing/ls_hv10/ls_hv10.gds",
    "column_inhibit": "layout/array_addressing/pg_n10/pg_n10.gds",
}
AUX_INPUTS = {
    "pnr_report": "rtl/pnr/a2/antifuse_digital_top.pnr.report.json",
    "dense_pnr_report": "rtl/pnr/n3/a2_u70/antifuse_digital_top.pnr.report.json",
    "economy_report": "layout/run3_top/economy_report.json",
    "pad_table": "layout/run3_top/pad_table.json",
    "placed_pad_table": "layout/demo_top/pad_table.json",
    "regions": "layout/array_core/regions.py",
}
ENV_STAMP_KEYS = ("host_id", "os", "python_version", "klt_version", "klayout_version")
COMMITTED_REPORT = ROOT / "spec/run3-demo-sizing.json"


def read_json(path):
    return json.loads((ROOT / path).read_text())


def bbox(path):
    stats = json.loads(
        subprocess.check_output(["klt", "stats", "--format", "json", path], cwd=ROOT)
    )
    # The committed streams use a 1 nm grid. Drop floating-point subtraction noise.
    return [round(stats["bbox_um"][axis], 3) for axis in ("width", "height")]


def site_assignment(n):
    """Checkerboard Gmin/G2x across the n x n matrix, keeping >=1 intact control each."""
    grid = [
        ["Gmin" if (row + col) % 2 == 0 else "G2x" for col in range(n)]
        for row in range(n)
    ]
    flat = [cell for row in grid for cell in row]
    gmin_sites = flat.count("Gmin")
    g2x_sites = flat.count("G2x")
    return {
        "rule": (
            "checkerboard: (row + col) % 2 == 0 -> Gmin, odd -> G2x; "
            "access width held at Amin"
        ),
        "grid_row_col": grid,
        "counts": {
            "Gmin": {
                "total": gmin_sites,
                "intact_controls_min": 1,
                "programmable_max": gmin_sites - 1,
            },
            "G2x": {
                "total": g2x_sites,
                "intact_controls_min": 1,
                "programmable_max": g2x_sites - 1,
            },
        },
    }


def left_column(digital, legs):
    digital_w, digital_h = map(math.ceil, digital)
    leg_w, leg_h = map(math.ceil, legs)
    return max(digital_w, leg_w), digital_h + CHANNEL + leg_h


def placement(n, masters):
    """Digital and legs on the left, selector pairs and matrix on the right."""
    left_w, left_h = left_column(masters["digital"], masters["demo_legs"])
    ls_w, ls_h = map(math.ceil, masters["level_shifter"])
    pg_w, pg_h = map(math.ceil, masters["pass_gate"])
    # Each matrix site covers its largest retained leaf and the Region I pitch.
    cells = [masters["Gmin"], masters["G2x"]]
    site_w, site_h = [
        max(pitch, *(math.ceil(cell[axis]) for cell in cells))
        for axis, pitch in enumerate(I.pitch)
    ]
    # Extra strip for the matrix edge bus. One shifter + gate per row/column.
    right_w = max(ls_w + GAP + pg_w, n * site_w + GAP)
    right_h = 2 * n * (max(ls_h, pg_h) + GAP) + n * site_h + GAP
    width = 2 * GAP + left_w + CHANNEL + right_w
    height = 2 * GAP + max(left_h, right_h)
    return {
        "n": n,
        "bits": n * n,
        "core_outline_um": [width, height],
        "core_area_um2": width * height,
        "charged_area_um2": width * height + PAD_AREA,
        "left_column_height_um": left_h,
        "right_column_height_um": right_h,
        "right_column_height_fill": round(right_h / left_h, 6),
    }


def pl_driven_10v_placement(n, masters, digital_master):
    """Estimate the 10 V PL driver and column inhibit footprints at assumed V_bd = 8 V.

    Each row gains one active PL driver of the ls_hv10 footprint beside its
    ls_hv06 selector, and each column gains one pg_n10-sized inhibit switch.
    The shared high-side switch and shifter redesign are still uncosted.
    """
    ls_w, ls_h = map(math.ceil, masters["level_shifter"])
    pg_w, pg_h = map(math.ceil, masters["pass_gate"])
    drv_w, drv_h = map(math.ceil, masters["pl_driver"])
    inh_w, inh_h = map(math.ceil, masters["column_inhibit"])
    left_w, left_h = left_column(masters[digital_master], masters["demo_legs"])
    site_w, site_h = (
        max(pitch, *(math.ceil(masters[c][a]) for c in ("Gmin", "G2x")))
        for a, pitch in enumerate(I.pitch)
    )
    right_w = max(
        ls_w + GAP + drv_w,
        ls_w + GAP + pg_w + GAP + inh_w,
        n * site_w + GAP,
    )
    right_h = (
        n * (max(ls_h, drv_h) + GAP)
        + n * (max(ls_h, pg_h, inh_h) + GAP)
        + n * site_h
        + GAP
    )
    width = 2 * GAP + left_w + CHANNEL + right_w
    height = 2 * GAP + max(left_h, right_h)
    core_area = width * height

    def pad_totals(count):
        full_pitch = core_area + count * RING_PITCH * PAD_DEPTH
        lef_cell = core_area + count * PAD_WIDTH * PAD_DEPTH
        return {
            "full_pitch_total_um2": full_pitch,
            "full_pitch_margin_um2": BUDGET - full_pitch,
            "lef_cell_total_um2": lef_cell,
            "lef_cell_margin_um2": BUDGET - lef_cell,
        }

    return {
        "digital_gds": GDS_MASTERS[digital_master],
        "core_outline_um": [width, height],
        "core_area_um2": core_area,
        "four_pads": pad_totals(len(DEDICATED)),
        "five_pads": pad_totals(len(DEDICATED) + 1),
    }


def provenance_block():
    """Record input hashes, project pins and any PDK the host resolver found."""
    all_inputs = {**GDS_MASTERS, **AUX_INPUTS}
    cmd = ["klt", "env-provenance", "emit", "--format", "json"]
    for label, rel in all_inputs.items():
        cmd.extend(["--path", f"{label}={rel}"])
    env_prov = json.loads(subprocess.check_output(cmd, cwd=ROOT))
    try:
        resolved = pdk_pin.resolve_pdk()
    except pdk_pin.PDKRevisionMismatchError:
        raise
    except pdk_pin.PDKNotFoundError:
        env_prov["local_pdk"] = None
    else:
        # The resolver's `variant` comes from the PDK setting, not from the
        # directory it read; report the directory's own name instead.
        observed = resolved.variant_dir.resolve().name
        env_prov["local_pdk"] = {
            "variant": observed if VARIANT_DIR_RE.fullmatch(observed) else None,
            "open_pdks": resolved.revision,
        }
    env_prov["pdk"] = {
        "variant": "gf180mcuD",
        "open_pdks": pdk_pin.PINNED_OPEN_PDKS,
        "fd_io_lef_commit": FD_IO_LEF_COMMIT,
        "precheck_commit": PRECHECK_COMMIT,
    }
    env_prov["input_hashes"] = {
        label: "sha256:" + hashlib.sha256((ROOT / rel).read_bytes()).hexdigest()
        for label, rel in all_inputs.items()
    }
    return env_prov


def strip_env_stamp(doc):
    """Copy a report without host-specific runtime stamp keys inside provenance."""
    out = dict(doc)
    prov = dict(out["provenance"])
    for key in ENV_STAMP_KEYS:
        if key not in prov:
            raise ValueError(f"missing provenance.{key}")
        prov.pop(key)
    local_pdk = prov.pop("local_pdk")
    declared = {key: prov["pdk"][key] for key in ("variant", "open_pdks")}
    if local_pdk is not None:
        # A null variant means the directory name did not identify the variant.
        compared = {k: v for k, v in local_pdk.items() if v is not None}
        if compared != {k: declared[k] for k in compared}:
            raise ValueError(
                f"local PDK {local_pdk} differs from the declared pin {declared}"
            )
    out["provenance"] = prov
    return out


def report():
    masters = {label: bbox(rel) for label, rel in GDS_MASTERS.items()}
    pnr = read_json(AUX_INPUTS["pnr_report"])
    frame = read_json(AUX_INPUTS["economy_report"])
    pad_table = read_json(AUX_INPUTS["pad_table"])["pads"]
    die = [frame["bbox_um"][axis] for axis in ("width", "height")]
    # CheckSize divides each full-die dimension after deducting one saw street.
    seal, street = 26, 60
    smallest_slot = [(side + 2 * seal - street) / 2 for side in (3880, 5070)]
    if die != smallest_slot:
        raise ValueError(
            f"reference outline {die} differs from CheckSize {smallest_slot}"
        )
    if not math.isclose(
        math.prod(masters["digital"]), pnr["die_area_um2"], abs_tol=0.05
    ):
        raise ValueError("digital GDS differs from the routed die area")

    dense = read_json(AUX_INPUTS["dense_pnr_report"])
    if not math.isclose(
        math.prod(masters["digital_n3_dense"]), dense["die_area_um2"], abs_tol=0.5
    ):
        raise ValueError("dense trial GDS differs from its routed die area")

    # 2 is the RTL minimum. Evaluate up to the size of the characterized macro.
    candidates = [placement(n, masters) for n in range(2, 33)]
    compact_target = next(p for p in candidates if p["n"] == TARGET_N)
    placed_table = read_json(AUX_INPUTS["placed_pad_table"])
    placed = placed_table["area"]["measured_with_array_3x3"]
    fitting = [p for p in candidates if p["charged_area_um2"] <= BUDGET]
    slot_core = [1052, 1647]  # standard quarter-slot template
    standalone = [
        p["bits"]
        for p in candidates
        if math.prod(die) <= BUDGET
        and all(size <= limit for size, limit in zip(p["core_outline_um"], slot_core))
    ]
    provenance = provenance_block()
    return {
        "budget_um2": BUDGET,
        "budget_basis": "Shared-host comparison from #595. Host allocation and pad charging remain open under #203.",
        "standard_quarter_slot": {
            "outline_um": die,
            "die_area_um2": math.prod(die),
            "core_outline_um": slot_core,
            "seal_per_edge_um": seal,
            "physical_pads": len(pad_table) + POWER_PADS,
        },
        "demo_pads": {
            "dedicated": DEDICATED,
            "host_signals": HOST_SIGNALS,
            "host_power_pads": POWER_PADS,
            "used_physical_pads": len(DEDICATED) + len(HOST_SIGNALS) + POWER_PADS,
            "charge_basis": "one full CoB ring pitch per dedicated site, at LEF cell depth",
            "charged_site_um": [RING_PITCH, PAD_DEPTH],
            "lef_cell_um": [PAD_WIDTH, PAD_DEPTH],
            "charged_pad_area_um2": PAD_AREA,
        },
        "measured_gds_bbox_wh_um": masters,
        "matrix_pitch_um": list(I.pitch),
        "digital_die_area_um2": pnr["die_area_um2"],
        "legs_block": {
            "gds": GDS_MASTERS["demo_legs"],
            "gds_sha256": provenance["input_hashes"]["demo_legs"].removeprefix(
                "sha256:"
            ),
            "measured_bbox_wh_um": masters["demo_legs"],
            "placed_wh_um": list(map(math.ceil, masters["demo_legs"])),
        },
        "target": {
            "basis": "Placed BL-driven baseline with four dedicated pads",
            "source": AUX_INPUTS["placed_pad_table"],
            "n": placed_table["digital_macro"]["n"],
            "bits": len(placed_table["site_assignment"]["sites"]),
            "core_outline_um": placed["core_outline_um"],
            "core_area_um2": placed["core_area_um2"],
            "charged_area_um2": placed["full_ring_pitch"]["total_um2"],
            "lef_cell_charged_area_um2": placed["lef_cell_footprint"]["total_um2"],
        },
        "target_site_assignment": site_assignment(TARGET_N),
        "program_read_path": {
            "committed_area_um2": None,
            "status": "Deferred until a programming-capable path is verified and costed. The extracted BL baseline did not program. At site (1,1) the DC read returned 0 for intact and 1 for both prescribed filaments (10 and 100 kΩ) in all 45 corners. Settling before synchronizer capture remains unverified.",
        },
        "compact_repacking_estimate": {
            "assumptions": "Unplaced selector stack. The BL-driven capacity sweep uses the N=32 digital footprint, four full-pitch pads and the comparison budget.",
            "target": compact_target,
            "largest_in_budget": fitting[-1] if fitting else None,
            "first_over_budget": next(
                (p for p in candidates if p["charged_area_um2"] > BUDGET), None
            ),
            "candidates": candidates,
            "pl_driven_8v_estimates": {
                "by_digital_macro": {
                    label: pl_driven_10v_placement(TARGET_N, masters, master)
                    for label, master in (
                        ("N=32", "digital"),
                        ("N=3", "digital_n3"),
                        ("N=3 dense trial", "digital_n3_dense"),
                    )
                },
                "omitted": "Shared high-side switch and shifter redesign, ballast changes, independent bias circuitry and detailed routing",
            },
        },
        "standalone_bits_in_budget": max(standalone, default=0),
        "provenance": provenance,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="verify committed spec/run3-demo-sizing.json ignoring host stamp drift",
    )
    args = parser.parse_args()
    fresh = report()
    if args.check:
        committed = json.loads(COMMITTED_REPORT.read_text())
        if strip_env_stamp(committed) != strip_env_stamp(fresh):
            raise SystemExit(
                "spec/run3-demo-sizing.json differs from regenerated sizing or input pins"
            )
        prov = fresh["provenance"]
        pin = prov["pdk"]
        local = prov["local_pdk"]
        if local is None:
            status = "unverified (models unavailable)"
        elif local["variant"] is None:
            status = "revision verified; variant unverified (directory name is not a variant)"
        else:
            status = "verified"
        print(
            f"Sizing matches. Declared {pin['variant']} open_pdks {pin['open_pdks']}. Local PDK {status}."
        )
        return
    print(json.dumps(fresh, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, pdk_pin.PDKRevisionMismatchError) as exc:
        sys.exit(str(exc))
