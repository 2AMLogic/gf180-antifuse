"""Port-only cocotb suite for the post-A2 routed antifuse_digital_top, N = 32.

Gate-level suite of rtl/pnr/a2/antifuse_digital_top_routed.v (amendment A2,
spec/time-to-breakdown-decision.md section 7), run through
rtl/run_gate_sim.sh --a2 both at zero delay and with nominal SDF.

The pre-A2 suite (test_antifuse_digital_top.py) is a pinned input of committed
historical evidence, so it is imported rather than edited. Its cases run here
unchanged except read_only_and_unknown_addresses, redefined because A2 assigns
addresses 0x06, 0x07, 0x09, 0x0A and 0x0B. The ttb_* cases drive `bd_detect`
at the top-level pin and read TTB_STATUS and both TTB_TIME bytes over SPI.

`bd_detect` is driven on the falling clk edge, mid-cycle, so the capture cycle
it belongs to does not depend on clock-tree or input-path delay: the n-th
falling edge after prog_en rises lies in prog_en cycle n, which must read back
as TTB_TIME = n - 1.
"""
import cocotb
from cocotb.triggers import FallingEdge, RisingEdge

from test_antifuse_digital_top import (  # noqa: F401  imported cases are discovered
    A_COL, A_CTRL, A_FIRE, A_PW, A_RD, A_ROW, A_ST, ST_DONE, ST_PERR, Bench,
    arm_timeout_boundary, arm_timeout_expires, bad_frame_length_sets_protocol_error,
    ctrl_arm_disarm_and_reserved, decoder_onehot_all_indices, fire_unarmed_rejected,
    fire_while_busy_rejected, fire_with_other_command_bytes_never_pulses,
    miso_enable_follows_cs, onehot_idle_while_sel_changes,
    out_of_range_row_col_rejected, overlong_fire_frame_never_pulses,
    program_full_sequence, pulse_width_cycle_counts, read_settle_cycle_count_and_data,
    read_while_armed_rejected, reset_values_and_idle_outputs, row_col_pw_read_write,
    status_read_clears_protocol_error, truncated_and_overlong_writes_do_not_commit,
)

A_TTB_CTRL, A_TTB_ST, A_TTB_L, A_TTB_H, A_PW_H = 0x06, 0x07, 0x09, 0x0A, 0x0B
TTB_EN, TTB_END = 1, 2
TTB_DET, TTB_CENS = 1, 2

_pre_a2_reset = Bench.reset


async def _reset_with_a2_inputs_low(self):
    """Every case, imported ones included, starts with the A2-era inputs driven."""
    self.dut.bd_detect.value = 0
    self.dut.pump_ready.value = 0
    await _pre_a2_reset(self)


Bench.reset = _reset_with_a2_inputs_low


async def capture(b, ctrl, width, detect_cycle=None):
    """ARM and FIRE one pulse; optionally raise bd_detect in prog_en cycle n.

    Returns (delivered prog_en cycles, TTB_STATUS, TTB_TIME_L, TTB_TIME_H).
    """
    dut = b.dut

    async def inject():
        await RisingEdge(dut.prog_en)
        for _ in range(detect_cycle):
            await FallingEdge(dut.clk)
        assert int(dut.prog_en.value) == 1, "detect cycle lies outside the pulse"
        dut.bd_detect.value = 1

    await b.wr(A_TTB_CTRL, ctrl)
    await b.wr(A_PW_H, 0)  # low byte is nonzero from reset on, so this is legal
    await b.wr(A_PW, width & 0xFF)
    await b.wr(A_PW_H, width >> 8)
    await b.wr(A_CTRL, 1)
    task = None if detect_cycle is None else cocotb.start_soon(inject())
    before = len(b.prog_pulses)
    await b.xfer(0x80 | A_FIRE, 0)
    await b.wait_idle()
    assert task is None or task.done(), "bd_detect was never driven"
    dut.bd_detect.value = 0
    assert len(b.prog_pulses) == before + 1, b.prog_pulses
    st = await b.status()
    assert st & ST_DONE and not st & ST_PERR, st
    result = [await b.rd(a) for a in (A_TTB_ST, A_TTB_L, A_TTB_H)]
    return (b.prog_pulses[-1], *result)


@cocotb.test()
async def read_only_and_unknown_addresses(dut):
    async with Bench(dut) as b:
        for a in (A_ST, A_RD, A_TTB_ST, A_TTB_L, A_TTB_H, 0x08, 0x0C, 0x7F):
            await b.wr(a, 0xFF)
            assert await b.status() & ST_PERR, a
        assert await b.status() == 0
        for a in (0x08, 0x0C, 0x40, A_FIRE):  # unknown-address read, FIRE is not readable
            assert await b.rd(a) == 0
            assert await b.status() & ST_PERR, a
        assert b.prog_cycles == 0


@cocotb.test()
async def ttb_registers_reset_and_access(dut):
    async with Bench(dut) as b:
        for a in (A_TTB_CTRL, A_TTB_ST, A_TTB_L, A_TTB_H, A_PW_H):
            assert await b.rd(a) == 0, a
        for v in (TTB_EN, TTB_EN | TTB_END, 0):
            await b.wr(A_TTB_CTRL, v)
            assert await b.rd(A_TTB_CTRL) == v
        assert await b.status() == 0
        await b.wr(A_TTB_CTRL, 0x04)  # reserved bit: rejected whole
        assert await b.status() & ST_PERR
        assert await b.rd(A_TTB_CTRL) == 0
        await b.wr(A_PW_H, 0xA5)
        assert await b.rd(A_PW_H) == 0xA5 and await b.rd(A_PW) == 1
        assert await b.status() == 0


@cocotb.test()
async def ttb_hold_detect_keeps_full_width(dut):
    async with Bench(dut) as b:
        assert await capture(b, TTB_EN, 40, 13) == (40, TTB_DET, 12, 0)
        # both TTB_TIME bytes nonzero: bin 270 = 0x010E of a 300-cycle pulse
        assert await capture(b, TTB_EN, 300, 271) == (300, TTB_DET, 0x0E, 0x01)


@cocotb.test()
async def ttb_end_on_detect_shortens_pulse(dut):
    """A hit in bin C delivers min(W, C + 3) cycles (section 7.5)."""
    async with Bench(dut) as b:
        assert await capture(b, TTB_EN | TTB_END, 40, 13) == (15, TTB_DET, 12, 0)
        assert await capture(b, TTB_EN | TTB_END, 600, 271) == (273, TTB_DET, 0x0E, 0x01)


@cocotb.test()
async def ttb_no_detect_is_censored_at_programmed_width(dut):
    async with Bench(dut) as b:
        for ctrl in (TTB_EN, TTB_EN | TTB_END):
            assert await capture(b, ctrl, 40) == (40, TTB_CENS, 40, 0)
            assert await capture(b, ctrl, 300) == (300, TTB_CENS, 0x2C, 0x01)


@cocotb.test()
async def ttb_result_cleared_by_next_arm(dut):
    async with Bench(dut) as b:
        assert await capture(b, TTB_EN, 300, 271) == (300, TTB_DET, 0x0E, 0x01)
        await b.wr(A_CTRL, 1)
        for a in (A_TTB_ST, A_TTB_L, A_TTB_H):
            assert await b.rd(a) == 0, a


@cocotb.test()
async def ttb_disabled_capture_ignores_detect(dut):
    async with Bench(dut) as b:
        assert await capture(b, TTB_END, 40, 13) == (40, 0, 0, 0)
