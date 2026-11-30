"""Port-only cocotb suite for antifuse_digital_top routed at N = 3 (nine-bit demo).

The N = 3 counterpart of test_antifuse_digital_top.py: the same bench, the
same port-only discipline and the same 21 cases, run on
rtl/pnr/n3/antifuse_digital_top_routed.v (N = 3, ARM_TIMEOUT = 4096 and
READ_SETTLE = 8 baked into the cells) through `klt functional-verification`
(request_digital_top_n3.json, request_digital_top_sdf_n3.json).

Why a second module rather than a parameter: the N = 32 suite is a pinned
input of the committed N = 32 SDF campaign (rtl/characterization/sdf-campaign.json
records its sha256 and report.py verifies it against the file on disk), so it
stays byte-identical and is reused instead of edited. Everything in it that
holds no N = 32 array index -- the bench, the helpers and twelve cases -- is
imported here unchanged, so that part cannot drift. The nine cases that name
array indices are re-derived below from the DUT's one-hot port width, which is
3 for every build this module targets. tests/test_cocotb_suite_parity.py fails
when the two modules expose different test names.

The suite drives and observes only the top-level ports, so it also runs
against rtl/antifuse_digital_top.v at N = 3 unchanged. Decoder index 3 (clog2(3)
= 2 bits, so it fits the port but selects nothing) is unreachable through the
ports, because antifuse_spi_regs rejects every address >= N; it is proven on
the gate netlist by rtl/synth/n3/prove_decode.sh and at RTL by
verification/run_decode.sh (N = 3 configuration).
"""
import cocotb
from cocotb.triggers import RisingEdge

from test_antifuse_digital_top import (  # noqa: F401  imported cases are discovered
    A_COL, A_CTRL, A_FIRE, A_PW, A_RD, A_ROW, A_ST, ARM_TIMEOUT, READ_SETTLE, SH,
    ST_BUSY, ST_DONE, ST_PERR, ST_VALID, Bench, arm_and_fire,
    arm_timeout_boundary, arm_timeout_expires, ctrl_arm_disarm_and_reserved,
    fire_unarmed_rejected, fire_with_other_command_bytes_never_pulses,
    miso_enable_follows_cs, overlong_fire_frame_never_pulses,
    pulse_width_cycle_counts, read_only_and_unknown_addresses,
    read_settle_cycle_count_and_data, read_while_armed_rejected,
    reset_values_and_idle_outputs,
)


def n_of(dut):
    """Grid size of the DUT, read from its one-hot port width."""
    return len(dut.row_onehot)


@cocotb.test()
async def row_col_pw_read_write(dut):
    n = n_of(dut)
    async with Bench(dut) as b:
        for v in dict.fromkeys((0, 1, n - 1)):
            await b.wr(A_ROW, v)
            assert await b.rd(A_ROW) == v and int(dut.row_sel.value) == v
            await b.wr(A_COL, v)
            assert await b.rd(A_COL) == v and int(dut.col_sel.value) == v
        for v in (1, 2, 16, 255):
            await b.wr(A_PW, v)
            assert await b.rd(A_PW) == v
        assert await b.status() == 0  # no rejected frame so far


@cocotb.test()
async def onehot_idle_while_sel_changes(dut):
    """Decoder enable: no one-hot line while registers change but no pulse."""
    n = n_of(dut)
    async with Bench(dut) as b:
        for v in (0, n - 2, n - 1, 1):
            await b.wr(A_ROW, v)
            await b.wr(A_COL, n - 1 - v)
            await b.idle(3)
            assert int(dut.row_onehot.value) == 0
            assert int(dut.col_onehot.value) == 0


@cocotb.test()
async def out_of_range_row_col_rejected(dut):
    n = n_of(dut)
    async with Bench(dut) as b:
        await b.wr(A_ROW, n - 1)
        await b.wr(A_COL, n - 2)
        for a in (A_ROW, A_COL):
            for bad in (n, n + 1, 255):
                await b.wr(a, bad)
                assert await b.status() & ST_PERR, (a, bad)
        assert await b.rd(A_ROW) == n - 1 and await b.rd(A_COL) == n - 2
        assert int(dut.row_sel.value) == n - 1 and int(dut.col_sel.value) == n - 2
        await b.wr(A_PW, 0)  # zero pulse width is invalid
        assert await b.status() & ST_PERR
        assert await b.rd(A_PW) == 1


@cocotb.test()
async def status_read_clears_protocol_error(dut):
    async with Bench(dut) as b:
        await b.wr(A_ROW, n_of(dut))
        assert await b.status() & ST_PERR
        assert await b.status() == 0


@cocotb.test()
async def program_full_sequence(dut):
    n = n_of(dut)
    row, col = n - 1, n // 2
    async with Bench(dut) as b:
        await b.wr(A_ROW, row)
        await b.wr(A_COL, col)
        await b.wr(A_PW, 5)
        await b.wr(A_CTRL, 1)
        roh, coh = await b.onehot_during_pulse()
        assert roh == (1 << row) and coh == (1 << col), (roh, coh)
        await b.wait_idle()
        assert b.prog_pulses == [5], b.prog_pulses
        assert int(dut.row_sel.value) == row and int(dut.col_sel.value) == col
        st = await b.status()
        assert st & ST_DONE and not st & (ST_BUSY | ST_PERR), st
        assert await b.rd(A_CTRL) == 0  # arm drops after the pulse
        assert int(dut.row_onehot.value) == 0 and int(dut.col_onehot.value) == 0


@cocotb.test()
async def decoder_onehot_all_indices(dut):
    """Every row index and every column index selects exactly its own line."""
    n = n_of(dut)
    async with Bench(dut) as b:
        await b.wr(A_PW, 2)
        for i in range(n):
            await b.wr(A_ROW, i)
            await b.wr(A_COL, 0)
            await b.wr(A_CTRL, 1)
            roh, coh = await b.onehot_during_pulse()
            assert roh == (1 << i) and coh == 1, (i, roh, coh)
            await b.wait_idle()
        for j in range(n):
            await b.wr(A_ROW, 0)
            await b.wr(A_COL, j)
            await b.wr(A_CTRL, 1)
            roh, coh = await b.onehot_during_pulse()
            assert roh == 1 and coh == (1 << j), (j, roh, coh)
            await b.wait_idle()
        assert len(b.prog_pulses) == 2 * n, b.prog_pulses


@cocotb.test()
async def fire_while_busy_rejected(dut):
    async with Bench(dut) as b:
        await b.wr(A_PW, 255)
        await b.wr(A_CTRL, 1)
        await b.xfer(0x80 | A_FIRE, 0)
        assert int(dut.busy.value) == 1
        await b.xfer(0x80 | A_FIRE, 0, sh=4, tail=2)  # re-FIRE inside the pulse
        await b.wait_idle()
        assert b.prog_pulses == [255], b.prog_pulses
        assert await b.status() & ST_PERR
        # writes are rejected while busy too: an in-range address, so only the
        # BUSY interlock (not the range check) can be what rejects it
        await b.wr(A_CTRL, 1)
        await b.xfer(0x80 | A_FIRE, 0)
        await b.wr(A_ROW, n_of(dut) - 1, sh=4, tail=2)
        await b.wait_idle()
        assert await b.rd(A_ROW) == 0


@cocotb.test()
async def bad_frame_length_sets_protocol_error(dut):
    async with Bench(dut) as b:
        await b.wr(A_ROW, n_of(dut) - 1)
        for nbits in (1, 7, 8, 12, 15, 17, 18, 24):
            await b.frame(nbits, (0x80 | A_ROW) << (nbits - 8) if nbits >= 8 else 1)
            assert await b.status() & ST_PERR, nbits
        # a frame with no SCLK edges at all is not an error and changes nothing
        await b.frame(0, 0)
        assert await b.status() == 0
        assert await b.rd(A_ROW) == n_of(dut) - 1


@cocotb.test()
async def truncated_and_overlong_writes_do_not_commit(dut):
    """A bad-length frame is rejected on its length alone, before any range check."""
    async with Bench(dut) as b:
        held = n_of(dut) - 1
        await b.wr(A_ROW, held)
        await b.frame(15, ((0x80 | A_ROW) << 7) | 0x09)
        await b.status()
        await b.frame(17, ((0x80 | A_ROW) << 9) | (0x09 << 1))
        await b.status()
        assert await b.rd(A_ROW) == held and int(dut.row_sel.value) == held
