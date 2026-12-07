// Self-checking bench for rtl/antifuse_spi_regs.v.
// Run via verification/run_spi_regs.sh (see verification/README.md).
// Parameters TB_N / TB_SETTLE / TB_TIMEOUT / TB_PUMP_WAIT select the DUT
// configuration; TB_HALF is the clk half period in ns (25 = the 20 MHz clock).
`timescale 1ns/1ps

module tb_antifuse_spi_regs;
    parameter TB_N         = 32;
    parameter TB_SETTLE    = 8;
    parameter TB_TIMEOUT   = 4096;
    parameter TB_PUMP_WAIT = 0;
    parameter TB_HALF      = 5;

    localparam AW = (TB_N <= 2) ? 1 : (TB_N <= 4) ? 2 : (TB_N <= 8) ? 3 :
                    (TB_N <= 16) ? 4 : (TB_N <= 32) ? 5 : (TB_N <= 64) ? 6 :
                    (TB_N <= 128) ? 7 : 8;

    reg clk = 1'b0;
    reg rst_n = 1'b0;
    reg sclk = 1'b0, mosi = 1'b0, cs_n = 1'b1;
    reg sense_in = 1'b0;
    reg pump_ready = 1'b1;
    reg bd_detect = 1'b0;
    wire miso, miso_oe, prog_en, read_en, busy, pump_en;
    wire [AW-1:0] row_sel, col_sel;

    antifuse_spi_regs #(
        .N(TB_N), .ARM_TIMEOUT(TB_TIMEOUT), .READ_SETTLE(TB_SETTLE),
        .PUMP_WAIT_EN(TB_PUMP_WAIT)
    ) dut (
        .clk(clk), .rst_n(rst_n), .sclk(sclk), .mosi(mosi), .cs_n(cs_n),
        .miso(miso), .miso_oe(miso_oe), .row_sel(row_sel), .col_sel(col_sel),
        .prog_en(prog_en), .read_en(read_en), .sense_in(sense_in), .bd_detect(bd_detect),
        .busy(busy), .pump_en(pump_en), .pump_ready(pump_ready));

    always #(TB_HALF) clk = ~clk;

    // ------------------------------------------------------------------
    // Monitors (always on)
    // ------------------------------------------------------------------
    integer cyc = 0;
    integer prog_cycles = 0, pulse_cnt = 0, cur_len = 0, last_len = 0;
    integer read_cnt = 0, rcur_len = 0, rlast_len = 0;
    integer excl_viol = 0, stab_viol = 0, miso_viol = 0;
    integer arm_first_cyc = -1, commit_cyc = -1;
    integer arm_run = 0, arm_last_len = 0;
    integer pe_c0 = -1, bd1_cyc = -1;       // clk cycle of the prog_en rise; edge that first captured bd_detect
    reg pe_q = 0, re_q = 0, arm_q = 0, bd1_q = 0;
    reg [AW-1:0] pulse_row, pulse_col;

    always @(posedge clk) begin
        cyc <= cyc + 1;
        pe_q <= prog_en; re_q <= read_en; arm_q <= dut.arm; bd1_q <= dut.bd_1;
        if (prog_en) begin prog_cycles <= prog_cycles + 1; cur_len <= cur_len + 1; end
        else if (pe_q) begin last_len <= cur_len; cur_len <= 0; end
        if (prog_en && !pe_q) begin pulse_cnt <= pulse_cnt + 1; pulse_row <= row_sel; pulse_col <= col_sel; pe_c0 <= cyc; end
        if (prog_en && pe_q && (row_sel !== pulse_row || col_sel !== pulse_col)) stab_viol <= stab_viol + 1;
        if (dut.bd_1 && !bd1_q) bd1_cyc <= cyc;
        if (read_en) rcur_len <= rcur_len + 1;
        else if (re_q) begin rlast_len <= rcur_len; rcur_len <= 0; read_cnt <= read_cnt + 1; end
        if ((prog_en && read_en) || (read_en && dut.arm) || (read_en && pump_en) || (prog_en && !pump_en))
            excl_viol <= excl_viol + 1;
        if (dut.arm && !arm_q) arm_first_cyc <= cyc;
        if (dut.arm) arm_run <= arm_run + 1;
        else if (arm_q) begin arm_last_len <= arm_run; arm_run <= 0; end
        if (dut.commit_ev) commit_cyc <= cyc;
    end
    // MISO may only change while SCLK is low (launch on falling edge)
    always @(miso) if (!cs_n && sclk) miso_viol = miso_viol + 1;

    // ------------------------------------------------------------------
    // Test infrastructure
    // ------------------------------------------------------------------
    integer errs = 0, tests = 0, test_errs = 0, sh = 8;
    reg [8*48-1:0] tname;
    reg [15:0] rxsr;
    reg [7:0] rd;
    reg skipped = 1'b0;

    task check;
        input c;
        input [8*56-1:0] msg;
        begin
            if (c !== 1'b1) begin
                errs = errs + 1; test_errs = test_errs + 1;
                $display("    FAIL: %0s (t=%0t)", msg, $time);
            end
        end
    endtask

    task begin_test;
        input [8*48-1:0] n;
        begin tname = n; test_errs = 0; tests = tests + 1; end
    endtask

    task end_test;
        begin
            if (skipped) begin $display("[SKIP] %0s", tname); skipped = 1'b0; end
            else if (test_errs == 0) $display("[PASS] %0s", tname);
            else $display("[FAIL] %0s (%0d checks failed)", tname, test_errs);
        end
    endtask

    task tick; input integer n; begin repeat (n) @(posedge clk); #1; end endtask

    task hard_reset;
        begin
            #1 rst_n = 1'b0; sclk = 0; mosi = 0; cs_n = 1; sense_in = 0; pump_ready = 1'b1; bd_detect = 0; sh = 8;
            tick(4); rst_n = 1'b1; tick(8);
        end
    endtask

    task send_bit;
        input b;
        begin
            mosi = b; tick(sh);
            rxsr = {rxsr[14:0], miso};
            sclk = 1'b1; tick(sh); sclk = 1'b0;
        end
    endtask

    // clock nb bits of v (MSB first) without touching CS_N
    task send_bits;
        input integer nb;
        input [31:0] v;
        integer i;
        begin for (i = nb - 1; i >= 0; i = i - 1) send_bit(v[i]); end
    endtask

    task cs_low;  begin rxsr = 0; cs_n = 1'b0; tick(4); end endtask
    task cs_high; begin tick(4); cs_n = 1'b1; tick(8); end endtask

    // complete 16-bit frame
    task xfer; input [7:0] c; input [7:0] d;
        begin cs_low; send_bits(8, {24'b0, c}); send_bits(8, {24'b0, d}); cs_high; rd = rxsr[7:0]; end
    endtask
    task xw; input [6:0] a; input [7:0] d; begin xfer({1'b1, a}, d); end endtask
    task xr; input [6:0] a;
        begin
            xfer({1'b0, a}, 8'h00);
            check(rxsr[15:8] == 8'h00, "MISO low during command byte");
        end
    endtask

    // register addresses / helpers
    localparam A_ROW = 7'h00, A_COL = 7'h01, A_CTRL = 7'h02, A_PW = 7'h03, A_ST = 7'h04, A_RD = 7'h05;
    localparam A_FIRE = 7'h78;      // FIRE command (spec/architecture.md section 5, amendment A1)
    localparam S_BUSY = 0, S_DONE = 1, S_VALID = 2, S_PERR = 3;
    // amendment A2 (spec/architecture.md section 5): time-to-breakdown capture
    localparam A_TTB = 7'h06, A_TTB_ST = 7'h07, A_TTL = 7'h09, A_TTH = 7'h0A, A_PWH = 7'h0B;
    localparam A_NONE = 7'h08;      // no register: a write frame to 0x08 is 3 bits from FIRE
    localparam TS_DET = 8'h01, TS_CENS = 8'h02, TS_FIRST = 8'h04, TS_DET_FIRST = 8'h05;   // TTB_STATUS values

    task wait_idle; begin while (busy) @(posedge clk); tick(6); end endtask
    // the pulse that `fire` launched when the pump is ready: CS_N rises 3 clk
    // before BUSY does, so plain wait_idle would return before the pulse starts
    task wait_pulse; begin while (!prog_en) @(posedge clk); wait_idle; end endtask
    task st; begin xr(A_ST); end endtask
    task clear_perr; begin st; end endtask      // STATUS read clears PROTOCOL_ERROR

    task prog_seq; input [7:0] r; input [7:0] c; input [7:0] w;
        begin
            xw(A_ROW, r); xw(A_COL, c); xw(A_PW, w);
            xw(A_CTRL, 8'h01); xw(A_FIRE, 8'h00);
            wait_idle;
        end
    endtask

    integer p0, c0, r0, i, k, n, eod, trial, fired_n;
    reg [7:0] v;
    reg [7:0] vh;                   // high byte of a 16-bit pulse width
    reg [7:0] tl, th;               // TTB_TIME_H, TTB_TIME_L read back by ttb_time_rd

    // A2 helpers. fire returns at the CS_N rise; with pump_ready high the
    // sequencer launches the pulse on the 3rd clk edge after it, so bd_in_cycle(n)
    // raises bd_detect during cycle n of the pulse (n = 1 is the first prog_en cycle).
    task fire;
        begin cs_low; send_bits(8, 32'hF8); send_bits(8, 32'h00); tick(4); cs_n = 1'b1; end
    endtask
    task bd_in_cycle; input integer n; begin tick(2 + n); bd_detect = 1'b1; end endtask
    // the same for a pulse launched at an edge the bench does not time (n >= 2)
    task bd_in_running_cycle;
        input integer n;
        begin
            while (!prog_en) begin @(posedge clk); #1; end
            tick(1);                                    // the monitor records pe_c0 one edge later
            while (cyc < pe_c0 + n - 1) begin @(posedge clk); #1; end
            bd_detect = 1'b1;
        end
    endtask
    // program setup without the FIRE: target, 16-bit width, TTB_CTRL, then ARM
    task ttb_setup; input [7:0] r; input [7:0] c; input [7:0] wl; input [7:0] wh; input [7:0] tc;
        begin
            xw(A_ROW, r); xw(A_COL, c); xw(A_PW, wl); xw(A_PWH, wh); xw(A_TTB, tc); xw(A_CTRL, 8'h01);
        end
    endtask
    task ttb_time_rd; begin xr(A_TTL); tl = rd; xr(A_TTH); th = rd; end endtask   // TTB_TIME = {th, tl}

    function integer popcnt; input [7:0] x; integer b;
        begin popcnt = 0; for (b = 0; b < 8; b = b + 1) popcnt = popcnt + x[b]; end
    endfunction

    // ------------------------------------------------------------------
    // Tests
    // ------------------------------------------------------------------
    task t_reset_values;
        begin
            begin_test("reset_values_and_idle_outputs");
            hard_reset;
            check(!prog_en && !read_en && !busy, "outputs idle after reset");
            check(row_sel == 0 && col_sel == 0, "row/col reset to 0");
            check(miso_oe == 0 && miso == 0, "MISO released while CS_N high");
            xr(A_ROW); check(rd == 8'h00, "ADDR_ROW reset 0x00");
            xr(A_COL); check(rd == 8'h00, "ADDR_COL reset 0x00");
            xr(A_CTRL); check(rd == 8'h00, "CTRL reset 0x00");
            xr(A_PW); check(rd == 8'h01, "PULSE_WIDTH reset 0x01");
            xr(A_ST); check(rd == 8'h00, "STATUS reset 0x00");
            xr(A_RD); check(rd == 8'h00, "RDATA reset 0x00");
            xr(A_TTB);    check(rd == 8'h00, "TTB_CTRL reset 0x00");
            xr(A_TTB_ST); check(rd == 8'h00, "TTB_STATUS reset 0x00");
            xr(A_TTL);    check(rd == 8'h00, "TTB_TIME_L reset 0x00");
            xr(A_TTH);    check(rd == 8'h00, "TTB_TIME_H reset 0x00");
            xr(A_PWH);    check(rd == 8'h00, "PULSE_WIDTH_H reset 0x00");
            end_test;
        end
    endtask

    task t_rw_all_registers;
        begin
            begin_test("read_write_every_register");
            hard_reset;
            xw(A_ROW, TB_N - 1); xr(A_ROW); check(rd == TB_N - 1, "ROW max readback");
            check(row_sel == TB_N - 1, "row_sel follows ADDR_ROW");
            xw(A_ROW, 8'h00);    xr(A_ROW); check(rd == 8'h00, "ROW 0 readback");
            xw(A_COL, TB_N - 1); xr(A_COL); check(rd == TB_N - 1, "COL max readback");
            check(col_sel == TB_N - 1, "col_sel follows ADDR_COL");
            xw(A_COL, 8'h01);    xr(A_COL); check(rd == 8'h01, "COL 1 readback");
            xw(A_PW, 8'hA5);     xr(A_PW); check(rd == 8'hA5, "PW readback 0xA5");
            xw(A_PW, 8'hFF);     xr(A_PW); check(rd == 8'hFF, "PW readback 0xFF");
            xw(A_CTRL, 8'h01);   xr(A_CTRL); check(rd == 8'h01, "CTRL reads PROG_ARM");
            xw(A_CTRL, 8'h00);   xr(A_CTRL); check(rd == 8'h00, "CTRL disarm reads 0");
            xw(A_TTB, 8'h02);    xr(A_TTB); check(rd == 8'h02, "TTB_CTRL readback 0x02");
            xw(A_TTB, 8'h00);
            xw(A_PWH, 8'h5A);    xr(A_PWH); check(rd == 8'h5A, "PULSE_WIDTH_H readback 0x5A");
            xw(A_PWH, 8'h00);
            st; check(rd[S_PERR] == 0, "no PROTOCOL_ERROR on legal accesses");
            end_test;
        end
    endtask

    task t_reserved_bits;
        begin
            begin_test("reserved_bits_read_zero");
            hard_reset;
            xw(A_ROW, TB_N - 1); xr(A_ROW);
            check((rd >> AW) == 0, "ADDR_ROW bits above address width read 0");
            xw(A_COL, TB_N - 1); xr(A_COL);
            check((rd >> AW) == 0, "ADDR_COL bits above address width read 0");
            xw(A_CTRL, 8'h01); xr(A_CTRL); check(rd[7:3] == 0 && rd[2:1] == 0, "CTRL reserved bits read 0");
            xw(A_CTRL, 8'h00);
            st; check(rd[7:4] == 0, "STATUS[7:4] read 0");
            xr(A_RD); check(rd[7:1] == 0, "RDATA[7:1] read 0");
            sense_in = 1; xw(A_CTRL, 8'h04); wait_idle; xr(A_RD);
            check(rd == 8'h01, "RDATA reads 0x01 for sense=1 (reserved bits 0)");
            end_test;
        end
    endtask

    task t_ctrl_reserved_write;
        begin
            begin_test("ctrl_reserved_bits_rejected");
            hard_reset; p0 = prog_cycles;
            xw(A_CTRL, 8'h08); st; check(rd[S_PERR], "CTRL bit3 write -> PROTOCOL_ERROR");
            xw(A_CTRL, 8'h81); st; check(rd[S_PERR], "CTRL 0x81 write -> PROTOCOL_ERROR");
            xr(A_CTRL); check(rd == 8'h00, "rejected CTRL write did not arm");
            check(prog_cycles == p0, "no pulse");
            end_test;
        end
    endtask

    task t_unknown_and_ro;
        reg [7:0] rval;
        begin
            begin_test("unknown_address_and_read_only_writes");
            hard_reset;
            rval = (TB_N > 3) ? 8'h03 : (TB_N - 1);
            xw(A_ROW, rval);
            xr(A_NONE); check(rd == 8'h00, "unknown address reads 0");
            st; check(rd[S_PERR], "unknown read sets PROTOCOL_ERROR");
            xr(7'h7F); check(rd == 8'h00, "addr 0x7F reads 0");
            xw(A_NONE, 8'hFF); xw(7'h7F, 8'h55);
            xr(A_ROW); check(rd == rval, "unknown-address write changed nothing");
            st; check(rd[S_PERR], "unknown write sets PROTOCOL_ERROR");
            st; check(!rd[S_PERR], "STATUS read cleared PROTOCOL_ERROR");
            xw(A_ST, 8'hFF); xr(A_ST); check(rd[S_PERR], "STATUS write -> PROTOCOL_ERROR (flag set)");
            xr(A_ST);
            xw(A_RD, 8'hFF); xr(A_RD); check(rd == 8'h00, "RDATA write ignored");
            st; check(rd[S_PERR], "RDATA write -> PROTOCOL_ERROR");
            end_test;
        end
    endtask

    task t_program_full_sequence;
        reg [7:0] rval, cval;
        begin
            begin_test("program_full_sequence");
            hard_reset; p0 = prog_cycles; c0 = pulse_cnt;
            rval = 8'h05 % TB_N; cval = 8'h02 % TB_N;
            xw(A_ROW, rval); xw(A_COL, cval); xw(A_PW, 8'd20);
            st; check(!rd[S_BUSY] && !rd[S_DONE], "idle before arm");
            xw(A_CTRL, 8'h01);
            check(!prog_en, "arm alone emits no pulse");
            check(pump_en, "accepted ARM starts pump_en");
            xr(A_CTRL); check(rd == 8'h01, "armed");
            tick(30); check(pulse_cnt == c0, "still no pulse before strobe");
            xw(A_FIRE, 8'h00);
            wait_idle;
            check(pulse_cnt == c0 + 1, "exactly one pulse");
            check(last_len == 20, "pulse length == PULSE_WIDTH cycles");
            check(pulse_row == rval[AW-1:0] && pulse_col == cval[AW-1:0], "pulse addressed target row and col");
            st; check(rd[S_DONE] && !rd[S_BUSY] && !rd[S_PERR], "PROG_DONE set, BUSY clear, no error");
            xr(A_CTRL); check(rd == 8'h00, "PROG_ARM and PROG_STROBE self-cleared");
            check(!pump_en, "pump_en cleared after pulse completes");
            xw(A_CTRL, 8'h01); st; check(!rd[S_DONE], "new arm clears PROG_DONE");
            end_test;
        end
    endtask

    task t_pulse_widths;
        begin
            begin_test("pulse_width_min_default_mid_max");
            hard_reset;
            // default (reset) code, SCLK idle during the pulse
            c0 = pulse_cnt;
            xw(A_CTRL, 8'h01); xw(A_FIRE, 8'h00); wait_idle;
            check(pulse_cnt == c0 + 1 && last_len == 1, "default code 0x01 -> 1 cycle");
            prog_seq(1, 1, 8'd1);   check(last_len == 1, "min code 1 -> 1 cycle");
            prog_seq(1, 1, 8'd16);  check(last_len == 16, "code 16 -> 16 cycles");
            prog_seq(1, 1, 8'd255); check(last_len == 255, "max code 255 -> 255 cycles");
            prog_seq(1, 1, 8'd2);   check(last_len == 2, "code 2 -> 2 cycles");
            end_test;
        end
    endtask

    task t_zero_code;
        begin
            begin_test("pulse_width_zero_code_rejected");
            hard_reset; xw(A_PW, 8'd7); p0 = prog_cycles;
            xw(A_PW, 8'h00);
            st; check(rd[S_PERR], "zero code -> PROTOCOL_ERROR");
            xr(A_PW); check(rd == 8'd7, "PULSE_WIDTH unchanged by zero write");
            prog_seq(0, 0, 8'd7); check(last_len == 7, "programming still uses prior code");
            // zero code written from the reset default
            hard_reset; xw(A_PW, 8'h00); xr(A_PW); check(rd == 8'h01, "reset default survives zero write");
            end_test;
        end
    endtask

    // ---- interlock negative cases -------------------------------------
    task t_neg_strobe_without_arm;
        begin
            begin_test("neg_strobe_without_arm");
            hard_reset; p0 = prog_cycles; c0 = pulse_cnt;
            xw(A_CTRL, 8'h02); tick(20);
            st; check(rd[S_PERR] && !rd[S_BUSY], "CTRL strobe-only -> PROTOCOL_ERROR, not BUSY");
            xw(A_FIRE, 8'h00);   // arm+strobe via CTRL: PROG_STROBE is not writable
            tick(20);
            st; check(rd[S_PERR] && !rd[S_BUSY], "CTRL 0x03 -> PROTOCOL_ERROR, not BUSY");
            xw(A_FIRE, 8'h00);   // FIRE needs a prior arm
            tick(20);
            st; check(rd[S_PERR] && !rd[S_BUSY], "FIRE while unarmed -> PROTOCOL_ERROR, not BUSY");
            check(prog_cycles == p0 && pulse_cnt == c0, "no program pulse");
            check(!prog_en, "prog_en low");
            end_test;
        end
    endtask

    task t_neg_arm_and_strobe_one_txn;
        begin
            begin_test("neg_arm_and_strobe_in_one_transaction");
            hard_reset; p0 = prog_cycles; c0 = pulse_cnt;
            xw(A_FIRE, 8'h00); tick(40);
            check(pulse_cnt == c0 && prog_cycles == p0, "no pulse from combined write");
            xr(A_CTRL); check(rd == 8'h00, "combined write did not arm");
            xw(A_CTRL, 8'h02); tick(40);
            check(pulse_cnt == c0 && prog_cycles == p0, "no pulse from following strobe");
            xw(A_FIRE, 8'h00); tick(40);
            check(pulse_cnt == c0 && prog_cycles == p0, "no pulse from following FIRE");
            st; check(rd[S_PERR], "PROTOCOL_ERROR flagged");
            end_test;
        end
    endtask

    task t_neg_strobe_after_timeout;
        begin
            begin_test("neg_strobe_after_arm_timeout");
            hard_reset; p0 = prog_cycles; c0 = pulse_cnt;
            xw(A_CTRL, 8'h01);
            tick(TB_TIMEOUT + 50);
            xr(A_CTRL); check(rd == 8'h00, "PROG_ARM auto-cleared after timeout");
            st; check(!rd[S_PERR], "timeout itself is not a protocol error");
            xw(A_FIRE, 8'h00); tick(40);
            check(pulse_cnt == c0 && prog_cycles == p0, "no pulse after timeout");
            st; check(rd[S_PERR], "late strobe -> PROTOCOL_ERROR");
            end_test;
        end
    endtask

    task t_neg_stuck_high_strobe;
        begin
            begin_test("neg_stuck_high_strobe");
            hard_reset; p0 = prog_cycles; c0 = pulse_cnt;
            for (i = 0; i < 4; i = i + 1) begin xw(A_CTRL, 8'h02); xw(A_FIRE, 8'h00); end
            tick(40);
            check(pulse_cnt == c0 && prog_cycles == p0, "repeated strobe writes emit no pulse");
            // MOSI stuck high through one long frame: a single overlong frame
            sh = 4; cs_low; mosi = 1; for (i = 0; i < 40; i = i + 1) begin tick(sh); sclk = 1; tick(sh); sclk = 0; end
            cs_high; sh = 8; tick(20);
            check(pulse_cnt == c0 && prog_cycles == p0, "stuck-high MOSI emits no pulse");
            xr(A_CTRL); check(rd == 8'h00, "stuck-high MOSI did not arm");
            end_test;
        end
    endtask

    task t_neg_repeat_strobe_after_completion;
        begin
            begin_test("neg_repeated_strobe_after_completion");
            hard_reset; prog_seq(2 % TB_N, 3 % TB_N, 8'd5);
            c0 = pulse_cnt; p0 = prog_cycles;
            xw(A_FIRE, 8'h00); xw(A_CTRL, 8'h02); tick(40);
            check(pulse_cnt == c0 && prog_cycles == p0, "no second pulse without re-arm");
            xr(A_CTRL); check(rd == 8'h00, "arm stayed cleared");
            end_test;
        end
    endtask

    task t_neg_write_while_armed;
        integer which;
        begin
            begin_test("neg_target_or_width_write_while_armed");
            for (which = 0; which < 6; which = which + 1) begin
                hard_reset; xw(A_ROW, 1); xw(A_COL, 1);
                p0 = prog_cycles; c0 = pulse_cnt;
                xw(A_CTRL, 8'h01);
                case (which)
                    0: xw(A_ROW, 2);
                    1: xw(A_COL, 2);
                    2: xw(A_PW, 8'd9);
                    3: xw(A_ROW, TB_N);          // out-of-range write while armed
                    4: xw(A_TTB, 8'h01);         // A2: capture option is pulse shape too
                    5: xw(A_PWH, 8'h01);
                endcase
                xr(A_CTRL); check(rd == 8'h00, "write while armed cleared PROG_ARM");
                st; check(rd[S_PERR], "write while armed set PROTOCOL_ERROR");
                if (which == 4) begin xr(A_TTB); check(rd == 8'h01, "TTB_CTRL write while armed took effect"); end
                if (which == 5) begin xr(A_PWH); check(rd == 8'h01, "PULSE_WIDTH_H write while armed took effect"); end
                xw(A_FIRE, 8'h00); tick(40);
                check(pulse_cnt == c0 && prog_cycles == p0, "following strobe emits no pulse");
            end
            end_test;
        end
    endtask

    task t_neg_arm_timeout_boundary;
        integer off;
        begin
            begin_test("neg_arm_timeout_boundary");
            fired_n = 0;
            for (trial = 0; trial < 9; trial = trial + 1) begin
                hard_reset; xw(A_PW, 8'd1);
                c0 = pulse_cnt;
                xw(A_CTRL, 8'h01);
                // strobe frame: clock all 16 bits, then hold CS_N low until the target cycle
                cs_low; send_bits(8, 32'hF8); send_bits(8, 32'h00);
                while (cyc < arm_first_cyc + TB_TIMEOUT - 6 + trial) @(posedge clk);
                #1 cs_n = 1'b1;
                tick(TB_TIMEOUT / 8 + 40);
                off = commit_cyc - arm_first_cyc;
                if (off < TB_TIMEOUT) begin
                    check(pulse_cnt == c0 + 1, "commit inside armed window fires");
                end else begin
                    check(pulse_cnt == c0, "commit outside armed window does not fire");
                end
                if (off == TB_TIMEOUT - 1) begin check(pulse_cnt == c0 + 1, "last armed cycle fires"); fired_n = fired_n + 1000; end
                if (off == TB_TIMEOUT)     begin check(pulse_cnt == c0,     "first expired cycle does not fire"); fired_n = fired_n + 1; end
                tick(10);
            end
            check(fired_n == 1001, "trials covered both boundary cycles");
            end_test;
        end
    endtask

    task t_arm_flag_duration;
        begin
            begin_test("arm_flag_high_exactly_ARM_TIMEOUT_cycles");
            hard_reset;
            xw(A_CTRL, 8'h01);
            tick(TB_TIMEOUT + 20);
            check(arm_last_len == TB_TIMEOUT, "armed for exactly ARM_TIMEOUT cycles");
            end_test;
        end
    endtask

    // ---- fault model and single-bit-fault coverage ----------------------------
    // Fault model (spec/spi-register-implementation-decision.md, "Fault model"):
    //   FM1  one MOSI bit of one 16-bit frame is inverted (any of 16 positions,
    //        command or data byte);
    //   FM2  at most one such fault per host sequence between resets, so every
    //        other frame of the sequence is as the host intended;
    //   FM3  one transaction-boundary fault: a missing or extra SCLK edge, a
    //        spurious CS_N rise inside a frame, or a missed CS_N rise between
    //        two frames.
    // Claim: a program pulse needs a committed FIRE frame (command byte 0xF8)
    // while armed, and no defined-register frame (command bytes 0x00..0x07,
    // 0x09..0x0B and their 0x80|addr write forms after A2, any data) is within
    // Hamming distance 3 of 0xF8 -- so no fault in FM1..FM3 turns a host
    // sequence that contains no FIRE into a pulse.

    // Program-capable commands: every 8-bit command byte, three data bytes, armed
    // and unarmed. Exactly the FIRE command with the arm in place may pulse.
    task t_fire_only_via_fire_cmd;
        integer cb, di, ar;
        reg [7:0] cmdb, datb;
        integer expect_n;
        begin
            begin_test("fire_only_via_fire_command_all_cmd_bytes");
            sh = 4; expect_n = 0;
            for (ar = 0; ar < 2; ar = ar + 1)
                for (cb = 0; cb < 256; cb = cb + 1)
                    for (di = 0; di < 3; di = di + 1) begin
                        cmdb = cb;
                        datb = (di == 0) ? 8'h00 : (di == 1) ? 8'h03 : 8'hFF;
                        hard_reset; sh = 4; xw(A_PW, 8'd1);
                        if (ar) xw(A_CTRL, 8'h01);
                        c0 = pulse_cnt;
                        xfer(cmdb, datb); tick(8);
                        wait_idle;
                        if (ar && cmdb == 8'hF8) begin
                            expect_n = expect_n + 1;
                            check(pulse_cnt == c0 + 1, "armed FIRE command pulses once");
                        end else
                            check(pulse_cnt == c0, "no pulse from any other command byte or state");
                    end
            check(expect_n == 3, "FIRE command was exercised");
            sh = 8;
            end_test;
        end
    endtask

    // CTRL carries no strobe: every CTRL data value, written while armed, leaves
    // the pulse count unchanged (the pre-amendment fire code 0x03 included).
    task t_ctrl_cannot_fire;
        integer vv;
        begin
            begin_test("ctrl_write_cannot_fire_any_value");
            sh = 4;
            for (vv = 0; vv < 256; vv = vv + 1) begin
                hard_reset; sh = 4; xw(A_CTRL, 8'h01); c0 = pulse_cnt;
                xw(A_CTRL, vv); wait_idle;
                check(pulse_cnt == c0, "no CTRL data value fires");
            end
            sh = 8;
            end_test;
        end
    endtask

    // FM1: every defined-register frame the host can legitimately issue (all 22
    // command bytes after A2, a spread of data bytes), each of its 16 bits
    // flipped, in the armed and the unarmed state. None of the 2 x 22 x 6 x 16
    // faulted frames may produce a pulse.
    task t_single_bit_flip_never_fires;
        integer ar, ci, di, bit;
        reg [7:0] cmdb, datb, ad;
        reg [15:0] fr;
        begin
            begin_test("single_bit_flip_of_any_register_frame_never_fires");
            sh = 4;
            for (ar = 0; ar < 2; ar = ar + 1)
                for (ci = 0; ci < 22; ci = ci + 1)
                    for (di = 0; di < 6; di = di + 1) begin
                        // register addresses 0x00..0x07 and 0x09..0x0B, reads then writes
                        ad = (ci < 11) ? ci : ci - 11;
                        if (ad > 7'h07) ad = ad + 8'd1;
                        cmdb = (ci < 11) ? ad : (8'h80 | ad);
                        datb = (di == 0) ? 8'h00 : (di == 1) ? 8'h01 : (di == 2) ? 8'h03 :
                               (di == 3) ? 8'h04 : (di == 4) ? 8'h07 : 8'hFF;
                        for (bit = 0; bit < 16; bit = bit + 1) begin
                            fr = {cmdb, datb} ^ (16'h0001 << bit);
                            hard_reset; sh = 4; xw(A_PW, 8'd1);
                            if (ar) xw(A_CTRL, 8'h01);
                            c0 = pulse_cnt;
                            xfer(fr[15:8], fr[7:0]); wait_idle;
                            check(pulse_cnt == c0, "single-bit-flipped register frame must not program");
                        end
                    end
            sh = 8;
            end_test;
        end
    endtask

    // FM1 on the legitimate sequence: arm, then a flip anywhere in the FIRE
    // frame. A data-byte flip is still the host's FIRE (one pulse, as intended);
    // a command-byte flip is no longer a FIRE: no pulse, PROTOCOL_ERROR, arm dropped.
    task t_fire_frame_single_bit_flip;
        integer bit;
        reg [15:0] fr;
        begin
            begin_test("fire_frame_single_bit_flip_fail_safe");
            sh = 4;
            for (bit = 0; bit < 16; bit = bit + 1) begin
                fr = 16'hF800 ^ (16'h0001 << bit);
                hard_reset; sh = 4; xw(A_PW, 8'd1); xw(A_CTRL, 8'h01); c0 = pulse_cnt;
                xfer(fr[15:8], fr[7:0]); wait_idle;
                if (bit < 8) check(pulse_cnt == c0 + 1, "data-bit flip of FIRE is still the intended FIRE");
                else begin
                    check(pulse_cnt == c0, "command-bit flip of FIRE does not program");
                    st; check(rd[S_PERR], "command-bit flip of FIRE -> PROTOCOL_ERROR");
                    xr(A_CTRL); check(rd == 8'h00, "command-bit flip of FIRE dropped the arm");
                end
            end
            sh = 8;
            end_test;
        end
    endtask

    // FM3: transaction-boundary faults around the FIRE frame and its neighbours.
    task t_boundary_faults_never_fire;
        integer k, which;
        reg [15:0] fr;
        begin
            begin_test("transaction_boundary_faults_never_fire");
            sh = 4;
            // (a) spurious CS_N rise inside a frame at every bit position: the
            //     frame is split into two, neither of which is 16 bits.
            for (which = 0; which < 2; which = which + 1) begin
                fr = which ? 16'hF800 : 16'h8200;        // FIRE frame / DISARM frame
                for (k = 1; k < 16; k = k + 1) begin
                    hard_reset; sh = 4; xw(A_PW, 8'd1); xw(A_CTRL, 8'h01); c0 = pulse_cnt;
                    cs_low; send_bits(k, fr >> (16 - k)); cs_high;
                    cs_low; send_bits(16 - k, fr); cs_high; wait_idle;
                    check(pulse_cnt == c0, "CS_N glitch inside a frame never programs");
                    xr(A_CTRL); check(rd == 8'h00, "CS_N glitch dropped the arm");
                end
            end
            // (b) missed CS_N rise between two frames (32 edges in one frame)
            for (which = 0; which < 3; which = which + 1) begin
                hard_reset; sh = 4; xw(A_PW, 8'd1); xw(A_CTRL, 8'h01); c0 = pulse_cnt;
                cs_low;
                case (which)
                    0: begin send_bits(16, 32'h8200); send_bits(16, 32'hF800); end   // DISARM,FIRE
                    1: begin send_bits(16, 32'h0400); send_bits(16, 32'hF800); end   // STATUS read,FIRE
                    default: begin send_bits(16, 32'h8201); send_bits(16, 32'hF800); end // ARM,FIRE
                endcase
                cs_high; wait_idle;
                check(pulse_cnt == c0, "merged frames (missed CS_N rise) never program");
            end
            // (c) one SCLK edge missing / extra inside a FIRE frame: not a 16-edge frame
            for (which = 0; which < 2; which = which + 1) begin
                for (k = 0; k < 16; k = k + 1) begin
                    hard_reset; sh = 4; xw(A_PW, 8'd1); xw(A_CTRL, 8'h01); c0 = pulse_cnt;
                    cs_low;
                    if (which == 0) begin   // drop bit k from the stream
                        if (k > 0) send_bits(k, 32'hF800 >> (16 - k));
                        if (k < 15) send_bits(15 - k, 32'hF800);
                    end else begin          // repeat bit k
                        send_bits(k + 1, 32'hF800 >> (15 - k));
                        send_bits(16 - k, 32'hF800 >> 0);
                    end
                    cs_high; wait_idle;
                    check(pulse_cnt == c0, "missing/extra SCLK edge never programs");
                end
            end
            sh = 8;
            end_test;
        end
    endtask

    task t_disarm_and_rearm;
        begin
            begin_test("disarm_write_and_rearm");
            hard_reset; c0 = pulse_cnt;
            xw(A_CTRL, 8'h01); xw(A_CTRL, 8'h00);
            xr(A_CTRL); check(rd == 8'h00, "CTRL=0 disarms");
            st; check(!rd[S_PERR], "disarm is not an error");
            xw(A_FIRE, 8'h00); tick(40);
            check(pulse_cnt == c0, "strobe after disarm emits no pulse");
            prog_seq(0, 0, 8'd3); check(pulse_cnt == c0 + 1, "re-arm then strobe works");
            end_test;
        end
    endtask

    // One rejected transaction per pulse: a 16-bit frame at the fastest
    // supported SCLK (8 clk period) takes ~140 clk; the pulse here is 255.
    task t_neg_busy_writes_program;
        integer which;
        begin
            begin_test("busy_writes_rejected_during_program_pulse");
            for (which = 0; which < 9; which = which + 1) begin
                hard_reset; sh = 4;
                xw(A_ROW, 4 % TB_N); xw(A_COL, 6 % TB_N); xw(A_PW, 8'd255);
                xw(A_CTRL, 8'h01); c0 = pulse_cnt; r0 = read_cnt;
                xw(A_FIRE, 8'h00);                         // pulse now running
                check(busy, "BUSY during pulse");
                case (which)
                    0: xw(A_ROW, 8'h09 % TB_N);
                    1: xw(A_COL, 8'h09 % TB_N);
                    2: xw(A_PW, 8'd3);
                    3: xw(A_CTRL, 8'h01);
                    4: xw(A_CTRL, 8'h04);
                    5: xw(A_FIRE, 8'h00);                    // second FIRE while the pulse runs
                    6: xw(A_TTB, 8'h03);                     // A2 registers are frozen during the pulse too
                    7: xw(A_PWH, 8'h01);
                    default: st;
                endcase
                if (which == 8) check(rd[S_BUSY], "STATUS read during pulse shows BUSY");
                check(prog_en, "pulse still running after the transaction");
                wait_idle;
                check(pulse_cnt == c0 + 1 && last_len == 255, "single full-length pulse");
                check(pulse_row == (4 % TB_N) && pulse_col == (6 % TB_N) && stab_viol == 0, "target frozen during pulse");
                check(read_cnt == r0, "no read started during/after pulse");
                xr(A_PW); check(rd == 8'd255, "PULSE_WIDTH unchanged");
                xr(A_PWH); check(rd == 8'h00, "PULSE_WIDTH_H unchanged");
                xr(A_TTB); check(rd == 8'h00, "TTB_CTRL unchanged");
                xr(A_CTRL); check(rd == 8'h00, "CTRL clear after pulse");
                st;
                if (which == 8) check(!rd[S_PERR], "legal STATUS read during pulse is not an error");
                else check(rd[S_PERR], "BUSY write -> PROTOCOL_ERROR");
                sh = 8;
            end
            end_test;
        end
    endtask

    task t_neg_busy_writes_read;
        integer which;
        begin
            begin_test("busy_writes_rejected_during_read_settle");
            if (TB_SETTLE < 160) begin
                skipped = 1'b1;
            end else begin
                for (which = 0; which < 3; which = which + 1) begin
                    hard_reset; sh = 4; sense_in = 1; c0 = read_cnt;
                    xw(A_ROW, 2);
                    xw(A_CTRL, 8'h04); check(busy && read_en, "BUSY with READ_EN");
                    case (which)
                        0: xw(A_ROW, 8'h07);
                        1: xw(A_CTRL, 8'h01);
                        default: xw(A_CTRL, 8'h04);
                    endcase
                    check(read_en, "read still settling after the transaction");
                    wait_idle;
                    check(read_cnt == c0 + 1 && rlast_len == TB_SETTLE, "exactly one full-length read");
                    xr(A_ROW); check(rd == 8'h02, "ROW unchanged by write during read");
                    xr(A_CTRL); check(rd == 8'h00, "CTRL clear: arm during read rejected");
                    st; check(rd[S_PERR] && rd[S_VALID], "PROTOCOL_ERROR set, read completed");
                    sh = 8;
                end
            end
            end_test;
        end
    endtask

    task t_reset_while_armed_or_active;
        begin
            begin_test("reset_while_armed_and_while_active");
            hard_reset; xw(A_ROW, (TB_N > 3) ? 8'd3 : 8'd2); xw(A_PW, 8'd200); xw(A_CTRL, 8'h01);
            #1 rst_n = 0; tick(4); rst_n = 1; tick(8);
            xr(A_CTRL); check(rd == 8'h00, "reset cleared PROG_ARM");
            xr(A_ROW); check(rd == 8'h00, "reset cleared ADDR_ROW");
            xr(A_PW); check(rd == 8'h01, "reset restored PULSE_WIDTH");
            c0 = pulse_cnt; xw(A_FIRE, 8'h00); tick(40);
            check(pulse_cnt == c0, "strobe after reset emits no pulse");
            // reset in the middle of a pulse
            hard_reset; sh = 4; xw(A_PW, 8'd200); xw(A_CTRL, 8'h01); c0 = pulse_cnt; xw(A_FIRE, 8'h00);
            tick(20); check(prog_en, "pulse running");
            #1 rst_n = 0; #1 check(!prog_en && !busy, "prog_en drops immediately on reset");
            tick(4); rst_n = 1; tick(8);
            check(pulse_cnt == c0 + 1 && last_len < 200, "pulse truncated, not restarted");
            tick(300); check(pulse_cnt == c0 + 1, "no pulse after release");
            st; check(rd == 8'h00, "STATUS clean after reset");
            sh = 8;
            end_test;
        end
    endtask

    // ---- read path -----------------------------------------------------
    task t_read_sequence;
        begin
            begin_test("read_strobe_rdata_and_settle");
            hard_reset; sense_in = 0; c0 = read_cnt;
            check(!read_en, "READ_EN stays low when idle and disarmed");
            xw(A_ROW, 1); xw(A_COL, 1); xw(A_CTRL, 8'h04);
            tick(TB_SETTLE + 10);
            check(read_cnt == c0 + 1 && rlast_len == TB_SETTLE, "READ_EN high exactly READ_SETTLE cycles");
            st; check(rd[S_VALID] && !rd[S_BUSY], "READ_VALID set, BUSY clear");
            xr(A_RD); check(rd == 8'h00, "RDATA = 0 for sense 0");
            xr(A_CTRL); check(rd == 8'h00, "READ_STROBE self-cleared");
            sense_in = 1; xw(A_CTRL, 8'h04);
            tick(TB_SETTLE + 10);
            st; check(rd[S_VALID], "READ_VALID set again");
            xr(A_RD); check(rd == 8'h01, "RDATA = 1 for sense 1");
            check(!prog_en, "prog_en never asserted by a read");
            // READ_VALID clears when the next read starts
            sense_in = 0; xw(A_CTRL, 8'h04);
            check(dut.read_valid == 0 && busy, "READ_VALID cleared at read start");
            wait_idle;
            xr(A_RD); check(rd == 8'h00, "RDATA follows sense_in again");
            check(excl_viol == 0, "READ_EN never overlapped arm/pulse");
            end_test;
        end
    endtask

    task t_neg_read_while_armed;
        begin
            begin_test("neg_read_strobe_while_armed");
            hard_reset; c0 = read_cnt; p0 = prog_cycles;
            xw(A_CTRL, 8'h01); xw(A_CTRL, 8'h04); tick(TB_SETTLE + 10);
            check(read_cnt == c0, "READ_EN stays disabled while armed");
            st; check(rd[S_PERR], "PROTOCOL_ERROR");
            xr(A_CTRL); check(rd == 8'h00, "error dropped the arm");
            // combined read bits rejected
            for (i = 5; i < 8; i = i + 1) begin xw(A_CTRL, i); tick(TB_SETTLE + 10); end
            check(read_cnt == c0 && prog_cycles == p0, "CTRL 0x05/0x06/0x07 start nothing");
            end_test;
        end
    endtask

    task t_read_output_interlock;
        begin
            begin_test("read_output_inhibited_while_armed_or_programming");
            hard_reset; sh = 4; pump_ready = 1'b0;
            xw(A_PW, 8'd200);
            xw(A_CTRL, 8'h01);
            check(dut.arm && !prog_en, "armed before FIRE");
            @(negedge clk);
            dut.rd_busy = 1'b1;
            #1 check(!read_en, "ARM inhibits READ_EN with rd_busy high");
            dut.rd_busy = 1'b0;

            xw(A_FIRE, 8'h00);
            if (TB_PUMP_WAIT != 0) begin
                check(dut.fire_wait && pump_en && !prog_en, "FIRE waits for pump_ready");
                @(negedge clk);
                dut.rd_busy = 1'b1;
                #1 check(!read_en, "pump wait inhibits READ_EN with rd_busy high");
                dut.rd_busy = 1'b0;
            end
            pump_ready = 1'b1;
            tick(4);
            check(prog_en && dut.arm, "program pulse active");
            @(negedge clk);
            dut.rd_busy = 1'b1;
            #1 check(!read_en, "active pulse inhibits READ_EN with rd_busy high");
            // Exercise the strobe inhibit independently between clock edges.
            dut.arm = 1'b0;
            #1 check(prog_en && !read_en, "PROG_EN alone inhibits READ_EN");
            dut.arm = 1'b1;
            dut.rd_busy = 1'b0;
            wait_idle;
            sh = 8;
            end_test;
        end
    endtask

    // ---- addressing -----------------------------------------------------
    task t_addr_boundaries;
        reg [8:0] bad;
        begin
            begin_test("address_range_boundaries_no_aliasing");
            hard_reset; c0 = pulse_cnt;
            xw(A_ROW, TB_N - 1); xr(A_ROW); check(rd == TB_N - 1, "N-1 accepted");
            xw(A_COL, TB_N - 1); xr(A_COL); check(rd == TB_N - 1, "N-1 accepted (col)");
            st; check(!rd[S_PERR], "boundary-valid writes raise no error");
            xw(A_ROW, 8'd1); xw(A_COL, 8'd1);
            // candidate invalid values: N, 2^AW-1 (if >= N), N+1, 2^AW | 5, 0x80|5, 0xFF, 0xFE
            for (k = 0; k < 7; k = k + 1) begin
                case (k)
                    0: v = TB_N;
                    1: v = (1 << AW) - 1;
                    2: v = TB_N + 1;
                    3: v = ((1 << AW) | 8'd5);
                    4: v = 8'h80 | 8'd5;
                    5: v = 8'hFF;
                    default: v = 8'hFE;
                endcase
                if (v >= TB_N) begin
                    xw(A_ROW, v); xr(A_ROW); check(rd == 8'd1, "invalid ROW write ignored");
                    check(row_sel == 1, "row_sel did not alias");
                    st; check(rd[S_PERR], "invalid ROW write -> PROTOCOL_ERROR");
                    xw(A_COL, v); xr(A_COL); check(rd == 8'd1, "invalid COL write ignored");
                    check(col_sel == 1, "col_sel did not alias");
                    st; check(rd[S_PERR], "invalid COL write -> PROTOCOL_ERROR");
                end
            end
            // an invalid write must not retarget a following pulse to the aliased cell
            xw(A_ROW, 8'h80 | 8'd5); xw(A_COL, (1 << AW) | 8'd5);
            xw(A_CTRL, 8'h01); xw(A_FIRE, 8'h00); wait_idle;
            check(pulse_cnt == c0 + 1 && pulse_row == 1 && pulse_col == 1, "pulse lands on last valid cell, not alias");
            end_test;
        end
    endtask

    // ---- SPI framing ------------------------------------------------------
    task t_framing;
        begin
            begin_test("spi_truncated_and_overlong_frames");
            hard_reset; p0 = prog_cycles; c0 = pulse_cnt;
            // CS_N toggled with no clocks: not an error
            cs_low; cs_high; st; check(!rd[S_PERR], "empty frame is not an error");
            // truncated arm frames: 7, 8, 15 bits
            for (k = 0; k < 3; k = k + 1) begin
                cs_low;
                case (k)
                    0: send_bits(7, 32'h41);
                    1: send_bits(8, 32'h82);
                    default: send_bits(15, 32'h4101);
                endcase
                cs_high;
                st; check(rd[S_PERR], "truncated frame -> PROTOCOL_ERROR");
                xr(A_CTRL); check(rd == 8'h00, "truncated arm frame did not arm");
            end
            // overlong arm frames: 17 and 24 bits
            for (k = 0; k < 2; k = k + 1) begin
                cs_low; send_bits(16, 32'h8201);
                if (k == 0) send_bits(1, 1); else send_bits(8, 8'hFF);
                cs_high;
                st; check(rd[S_PERR], "overlong frame -> PROTOCOL_ERROR");
                xr(A_CTRL); check(rd == 8'h00, "overlong arm frame did not arm");
            end
            // truncated / overlong strobe after a legitimate arm: no pulse, arm dropped
            xw(A_CTRL, 8'h01);
            cs_low; send_bits(15, 32'h4101); cs_high;
            xr(A_CTRL); check(rd == 8'h00, "malformed frame while armed drops the arm");
            xw(A_CTRL, 8'h01);
            cs_low; send_bits(16, 32'hF800); send_bits(1, 0); cs_high;
            tick(40);
            check(pulse_cnt == c0 && prog_cycles == p0, "no pulse from malformed strobe frames");
            // truncated write must not change a register
            v = (TB_N > 9) ? 8'd9 : (TB_N - 1);
            xw(A_ROW, v);
            cs_low; send_bits(15, 32'h4005 >> 0); cs_high;   // 0x80 0x05 minus last bit
            xr(A_ROW); check(rd == v, "truncated write left ADDR_ROW unchanged");
            // a good frame after errors still works
            v = (TB_N > 4) ? 8'd4 : 8'd1;
            xw(A_ROW, v); xr(A_ROW); check(rd == v, "bus recovers after malformed frames");
            end_test;
        end
    endtask

    task t_cs_isolation_and_miso;
        begin
            begin_test("spi_cs_isolation_and_miso_timing");
            hard_reset; p0 = prog_cycles; c0 = pulse_cnt;
            xw(A_ROW, 8'h15 % TB_N);
            // SCLK activity while CS_N high: nothing happens
            mosi = 1;
            for (i = 0; i < 40; i = i + 1) begin tick(sh); sclk = 1; tick(sh); sclk = 0; end
            mosi = 0; tick(10);
            check(miso_oe == 0 && miso == 0, "MISO released while CS_N high");
            st; check(!rd[S_PERR], "no error from clocking with CS_N high");
            xr(A_CTRL); check(rd == 8'h00, "nothing armed");
            // arm command clocked in, CS_N never asserted
            send_bits(16, 32'h8201); tick(10);
            xr(A_CTRL); check(rd == 8'h00, "frame without CS_N is ignored");
            // abort a frame mid-way, then a fresh frame is clean
            cs_low; send_bits(8, 32'h82); cs_high;
            st; check(rd[S_PERR], "aborted frame flagged");
            xw(A_ROW, 8'h07 % TB_N); xr(A_ROW); check(rd == 8'h07 % TB_N, "next frame unaffected by aborted frame");
            // MISO output enable follows CS_N, data MSB first
            cs_n = 0; tick(6); check(miso_oe == 1, "MISO enabled with CS_N low"); cs_n = 1; tick(8);
            xw(A_ROW, 8'hA5 % TB_N); xr(A_ROW); check(rd == (8'hA5 % TB_N), "MSB-first MISO data");
            check(miso_viol == 0, "MISO changed only while SCLK low");
            check(prog_cycles == p0 && pulse_cnt == c0, "no pulse");
            end_test;
        end
    endtask

    // fast SCLK (4 clk per half period) still works
    task t_fast_sclk;
        begin
            begin_test("spi_minimum_sclk_period_8_clk");
            hard_reset; sh = 4;
            xw(A_ROW, 8'd6 % TB_N); xr(A_ROW); check(rd == 8'd6 % TB_N, "readback at clk/8");
            xw(A_PW, 8'h5A); xr(A_PW); check(rd == 8'h5A, "PW readback at clk/8");
            check(miso_viol == 0, "MISO stable at sample edge");
            sh = 8;
            end_test;
        end
    endtask

    // ---- HV pump enable and ready-qualification tests (#639) -------------
    // Exercises ARM->pump_en startup, FIRE qualification against pump_ready
    // for 1 and 255 cycles (both settled inside the 6.4 us ARM-to-FIRE interval
    // and settling after FIRE inside the 4096-cycle ARM_TIMEOUT window),
    // unarmed FIRE, reset during startup, undervoltage timeout, and the first
    // subsequent read.
    task t_pump_enable_and_ready_pulses;
        integer wi;
        reg [7:0] pw_val;
        begin
            begin_test("pump_enable_and_ready_qualified_pulses");
            hard_reset;
            check(!pump_en && !prog_en && !read_en && !busy, "pump_en idle after reset");
            // Unarmed FIRE must never assert pump_en or prog_en
            c0 = pulse_cnt; p0 = prog_cycles;
            pump_ready = 1'b0;
            xw(A_FIRE, 8'h00);
            tick(20);
            check(!pump_en && !prog_en && pulse_cnt == c0 && prog_cycles == p0, "unarmed FIRE keeps pump_en and prog_en low");
            st; check(rd[S_PERR] && !rd[S_DONE], "unarmed FIRE sets PROTOCOL_ERROR only");

            // Case A: pump settles inside the shortest ARM-to-FIRE interval (1 frame = 128 clk = 6.4 us at 20 MHz)
            sh = 4;
            for (wi = 0; wi < 2; wi = wi + 1) begin
                pw_val = (wi == 0) ? 8'd1 : 8'd255;
                hard_reset; sh = 4; pump_ready = 1'b0;
                xw(A_ROW, 8'd1 % TB_N); xw(A_COL, 8'd2 % TB_N); xw(A_PW, pw_val);
                c0 = pulse_cnt; r0 = read_cnt;
                xw(A_CTRL, 8'h01);
                check(pump_en && !prog_en && !busy, "accepted ARM starts pump_en without prog_en");
                // Pump settles after 20 clk (1.0 us at 20 MHz, inside 6.4 us ARM-to-FIRE frame)
                tick(20); pump_ready = 1'b1;
                xw(A_FIRE, 8'h00);
                wait_idle;
                check(pulse_cnt == c0 + 1 && last_len == pw_val, "settled pump delivers exact 1 or 255 cycles");
                check(!pump_en && !prog_en && !busy, "pump_en drops after pulse completes");
                st; check(rd[S_DONE] && !rd[S_BUSY] && !rd[S_PERR], "PROG_DONE set cleanly");
                // First subsequent read after programming
                sense_in = 1'b1;
                xw(A_CTRL, 8'h04); wait_idle;
                check(read_cnt == r0 + 1 && rlast_len == TB_SETTLE, "first subsequent read runs READ_SETTLE cycles");
                xr(A_RD); check(rd == 8'h01, "first subsequent read captures sense_in=1");
            end

            // Case B (PUMP_WAIT_EN=1): FIRE arrives before pump_ready; sequencer holds prog_en
            // off while busy=1 and pump_en=1, then delivers exact 1 and 255 cycles once pump_ready rises.
            if (TB_PUMP_WAIT != 0) begin
                for (wi = 0; wi < 2; wi = wi + 1) begin
                    pw_val = (wi == 0) ? 8'd1 : 8'd255;
                    hard_reset; sh = 4; pump_ready = 1'b0;
                    xw(A_ROW, 8'd2 % TB_N); xw(A_COL, 8'd1 % TB_N); xw(A_PW, pw_val);
                    c0 = pulse_cnt; r0 = read_cnt;
                    xw(A_CTRL, 8'h01);
                    check(pump_en && !prog_en, "ARM asserts pump_en");
                    xw(A_FIRE, 8'h00);
                    // Wait 120 cycles with pump_ready low: must hold prog_en low, busy high, pump_en high
                    tick(120);
                    check(pump_en && busy && !prog_en && !read_en, "FIRE held off while pump_ready low");
                    check(pulse_cnt == c0, "no prog_en pulse before pump_ready");
                    st; check(rd[S_BUSY] && !rd[S_DONE] && !rd[S_PERR], "STATUS shows BUSY during startup wait");
                    // An accepted FIRE freezes the target and width during pump wait.
                    if (wi == 0)
                        xw(A_ROW, 8'd0);
                    else
                        xw(A_PW, 8'd7);
                    st; check(rd[S_BUSY] && rd[S_PERR], "pump wait rejects the write and remains busy");
                    pump_ready = 1'b1;
                    wait_idle;
                    check(pulse_cnt == c0 + 1 && last_len == pw_val, "delayed pump_ready delivers exact 1 or 255 cycles");
                    check(pulse_row == (8'd2 % TB_N) && pulse_col == (8'd1 % TB_N), "target preserved across startup wait");
                    check(!pump_en && !prog_en && !busy, "pump_en cleared on pulse completion");
                    st; check(rd[S_DONE] && !rd[S_BUSY] && !rd[S_PERR], "PROG_DONE set after qualified pulse");
                    // First subsequent read after qualified pulse
                    sense_in = 1'b1;
                    xw(A_CTRL, 8'h04); wait_idle;
                    check(read_cnt == r0 + 1 && rlast_len == TB_SETTLE, "subsequent read after startup-wait pulse");
                    xr(A_RD); check(rd == 8'h01, "subsequent read returns sense_in=1");
                end
            end
            sh = 8;
            end_test;
        end
    endtask

    task t_pump_undervoltage_timeout_and_read;
        integer wi;
        reg [7:0] pw_val;
        begin
            begin_test("pump_undervoltage_timeout_and_subsequent_read");
            if (TB_PUMP_WAIT == 0) begin
                skipped = 1'b1;
            end else begin
                sh = 4;
                for (wi = 0; wi < 2; wi = wi + 1) begin
                    pw_val = (wi == 0) ? 8'd1 : 8'd255;
                    hard_reset; sh = 4; pump_ready = 1'b0;
                    xw(A_ROW, 8'd1 % TB_N); xw(A_COL, 8'd1 % TB_N); xw(A_PW, pw_val);
                    c0 = pulse_cnt; p0 = prog_cycles; r0 = read_cnt;
                    xw(A_CTRL, 8'h01);
                    xw(A_FIRE, 8'h00);
                    check(pump_en && busy && !prog_en, "undervoltage pump enters busy wait with prog_en=0");
                    // Rejected write during startup wait must not drop wait or launch pulse
                    xw(A_CTRL, 8'h04);
                    check(pump_en && busy && !prog_en && !read_en, "read rejected during pump startup wait");
                    xw(A_PW, 8'd7);
                    // A width write cannot restart the original ARM deadline.
                    tick(TB_TIMEOUT + 40);
                    check(arm_last_len == TB_TIMEOUT, "wait strictly bounded by ARM_TIMEOUT cycles");
                    check(pulse_cnt == c0 && prog_cycles == p0, "undervoltage pump produces zero prog_en cycles");
                    check(!pump_en && !prog_en && !busy, "timeout clears pump_en and busy");
                    xr(A_CTRL); check(rd == 8'h00, "CTRL cleared after startup timeout");
                    st; check(!rd[S_BUSY] && !rd[S_DONE] && rd[S_PERR], "timeout leaves PROG_DONE=0 and PROTOCOL_ERROR=1");
                    // First subsequent read after undervoltage timeout must succeed cleanly
                    sense_in = 1'b0;
                    xw(A_CTRL, 8'h04); wait_idle;
                    check(read_cnt == r0 + 1 && rlast_len == TB_SETTLE, "first subsequent read succeeds after pump timeout");
                    st; check(rd[S_VALID] && !rd[S_BUSY] && !rd[S_PERR], "READ_VALID set, no error on subsequent read");
                    xr(A_RD); check(rd == 8'h00, "subsequent read returns intact cell (0)");
                end
                sh = 8;
            end
            end_test;
        end
    endtask

    task t_pump_reset_during_startup;
        begin
            begin_test("pump_reset_during_startup");
            // 1. Reset while armed (pump starting, before FIRE)
            hard_reset; sh = 4; pump_ready = 1'b0;
            c0 = pulse_cnt; p0 = prog_cycles; r0 = read_cnt;
            xw(A_ROW, 8'd1 % TB_N); xw(A_PW, 8'd255); xw(A_CTRL, 8'h01);
            check(pump_en && !prog_en, "pump_en high during ARM startup");
            #1 rst_n = 1'b0; #1;
            check(!pump_en && !prog_en && !busy, "reset during ARM startup drops pump_en immediately");
            tick(4); rst_n = 1'b1; tick(8);
            pump_ready = 1'b1; tick(20);
            check(pulse_cnt == c0 && prog_cycles == p0, "no pulse after reset during ARM startup");

            // 2. Reset while waiting for pump_ready after FIRE (fire_wait active)
            if (TB_PUMP_WAIT != 0) begin
                hard_reset; sh = 4; pump_ready = 1'b0;
                c0 = pulse_cnt; p0 = prog_cycles; r0 = read_cnt;
                xw(A_ROW, 8'd2 % TB_N); xw(A_PW, 8'd255);
                xw(A_CTRL, 8'h01); xw(A_FIRE, 8'h00);
                tick(30);
                check(pump_en && busy && !prog_en, "in fire_wait before reset");
                #1 rst_n = 1'b0; #1;
                check(!pump_en && !prog_en && !busy, "reset during fire_wait drops pump_en and busy immediately");
                tick(4); rst_n = 1'b1; tick(8);
                pump_ready = 1'b1; tick(40);
                check(pulse_cnt == c0 && prog_cycles == p0, "late pump_ready after reset never triggers pulse");
                st; check(rd == 8'h00, "STATUS clean after reset during startup");
                // Subsequent read works cleanly
                sense_in = 1'b1;
                xw(A_CTRL, 8'h04); wait_idle;
                check(read_cnt == r0 + 1 && rlast_len == TB_SETTLE, "read works cleanly after startup reset");
                xr(A_RD); check(rd == 8'h01, "RDATA valid after startup reset");
            end
            sh = 8;
            end_test;
        end
    endtask

    task t_pump_timeout_boundary_wait;
        begin
            begin_test("pump_timeout_boundary_wait");
            if (TB_PUMP_WAIT == 0) begin
                skipped = 1'b1;
            end else begin
                // FIRE commits on the exact last cycle of ARM_TIMEOUT while pump_ready=0:
                // must immediately expire with PROTOCOL_ERROR=1, zero pulses, and no stuck busy.
                hard_reset; sh = 4; pump_ready = 1'b0;
                xw(A_PW, 8'd1); c0 = pulse_cnt;
                xw(A_CTRL, 8'h01);
                cs_low; send_bits(8, 32'hF8); send_bits(8, 32'h00);
                while (cyc < arm_first_cyc + TB_TIMEOUT - 3) @(posedge clk);
                #1 cs_n = 1'b1;
                tick(20);
                check(pulse_cnt == c0, "boundary FIRE with pump_ready=0 emits no pulse");
                check(!pump_en && !busy && !prog_en, "boundary FIRE with pump_ready=0 leaves sequencer idle");
                st; check(rd[S_PERR] && !rd[S_DONE] && !rd[S_BUSY], "boundary FIRE with pump_ready=0 sets PROTOCOL_ERROR");
                sh = 8;
            end
            end_test;
        end
    endtask

    // ---- time-to-breakdown capture (amendment A2, #780) ----------------------
    // bd_detect is driven relative to the pulse; cycle 1 is the first prog_en
    // cycle. Every case checks its own stimulus through the monitor: bd1_cyc -
    // pe_c0 is the cycle in which the DUT's first synchronizer stage captured
    // bd_detect. TTB_TIME counts complete clk cycles from the prog_en rise to
    // the start of that cycle, so a capture in cycle n reads back as n - 1.
    task t_ttb_registers;
        reg [6:0] result_addr;
        begin
            begin_test("ttb_registers_reset_and_decode");
            hard_reset;
            xr(A_TTB);    check(rd == 8'h00, "TTB_CTRL reset 0x00");
            xr(A_TTB_ST); check(rd == 8'h00, "TTB_STATUS reset 0x00");
            ttb_time_rd;  check({th, tl} == 16'h0000, "TTB_TIME reset 0x0000");
            xr(A_PWH);    check(rd == 8'h00, "PULSE_WIDTH_H reset 0x00");
            for (n = 0; n < 4; n = n + 1) begin
                xw(A_TTB, n); xr(A_TTB); check(rd == n, "TTB_CTRL readback");
            end
            xw(A_TTB, 8'h00);
            for (n = 0; n < 5; n = n + 1) begin
                case (n)
                    0: v = 8'h00; 1: v = 8'h01; 2: v = 8'h7F; 3: v = 8'h80;
                    default: v = 8'hFF;
                endcase
                xw(A_PWH, v); xr(A_PWH); check(rd == v, "PULSE_WIDTH_H readback");
            end
            xw(A_PWH, 8'h00);
            st; check(!rd[S_PERR], "legal TTB_CTRL and PULSE_WIDTH_H writes raise no error");
            // TTB_CTRL bits [7:2] are reserved: the write is rejected whole
            xw(A_TTB, 8'h01);
            for (n = 2; n < 8; n = n + 1) begin
                xw(A_TTB, 8'h01 | (8'h01 << n)); xr(A_TTB);
                check(rd == 8'h01, "TTB_CTRL reserved-bit write left the register");
                st; check(rd[S_PERR], "TTB_CTRL reserved-bit write -> PROTOCOL_ERROR");
            end
            // A write to each result byte rejects the write and drops an idle arm.
            for (n = 0; n < 3; n = n + 1) begin
                case (n)
                    0: result_addr = A_TTB_ST;
                    1: result_addr = A_TTL;
                    2: result_addr = A_TTH;
                endcase
                c0 = pulse_cnt;
                xw(A_CTRL, 8'h01);
                check(pump_en && !busy, "idle arm established before read-only write");
                xw(result_addr, 8'hFF);
                check(!pump_en, "read-only write dropped the idle arm");
                xr(result_addr); check(rd == 8'h00, "read-only result byte preserved");
                st; check(rd[S_PERR], "read-only write set PROTOCOL_ERROR");
                xw(A_FIRE, 8'h00);
                st; check(rd[S_PERR], "FIRE after read-only write was rejected");
                check(pulse_cnt == c0, "FIRE after read-only write emitted no pulse");
            end
            // 0x08 is no register: its write frame is 3 bits from FIRE (A1 rule)
            xr(A_NONE); check(rd == 8'h00, "address 0x08 reads 0");
            st; check(rd[S_PERR], "address 0x08 read -> PROTOCOL_ERROR");
            xw(A_NONE, 8'hFF); st; check(rd[S_PERR], "address 0x08 write -> PROTOCOL_ERROR");
            xr(A_PWH); check(rd == 8'h00, "address 0x08 write changed nothing");
            end_test;
        end
    endtask

    // A1 claim C1 after A2: no defined-register frame is within 3 bits of FIRE.
    task t_a2_distance;
        integer a, dmin, ndef;
        reg [7:0] cb;
        begin
            begin_test("a2_defined_frames_keep_distance_from_fire");
            dmin = 8; ndef = 0;
            for (a = 0; a <= 8'h0B; a = a + 1) begin
                if (a != 8'h08) begin
                    for (k = 0; k < 2; k = k + 1) begin
                        cb = (k == 0) ? a : (a | 8'h80);
                        if (popcnt(cb ^ 8'hF8) < dmin) dmin = popcnt(cb ^ 8'hF8);
                        ndef = ndef + 1;
                    end
                end
            end
            check(ndef == 22, "eleven defined registers, read and write frames");
            check(dmin >= 4, "every defined-register command byte is at least 4 bits from FIRE (0xF8)");
            cb = 8'h88;
            check(popcnt(cb ^ 8'hF8) < 4, "a write frame to 0x08 would be 3 bits from FIRE");
            $display("[MEAS] a2: minimum Hamming distance of the %0d defined-register command bytes from FIRE = %0d",
                     ndef, dmin);
            end_test;
        end
    endtask

    // With TTB_CTRL at its reset value the pulse is the pre-A2 fixed-width
    // pulse and bd_detect changes nothing.
    task t_ttb_default_unchanged;
        begin
            begin_test("ttb_default_pulse_unchanged_when_disabled");
            for (n = 0; n < 5; n = n + 1) begin
                hard_reset; sh = 4; c0 = pulse_cnt;
                case (n)
                    0: begin v = 8'd1;   k = 0;   vh = 8'h00; end   // width low byte, bd cycle (0 = none)
                    1: begin v = 8'd2;   k = 1;   vh = 8'h00; end
                    2: begin v = 8'd16;  k = 5;   vh = 8'h00; end
                    3: begin v = 8'd255; k = 100; vh = 8'h00; end
                    default: begin v = 8'd255; k = 200; vh = 8'h01; end
                endcase
                xw(A_ROW, 8'd1); xw(A_COL, 8'd1); xw(A_PW, v); xw(A_PWH, vh); xw(A_CTRL, 8'h01);
                fire; if (k) bd_in_cycle(k);
                wait_pulse; tick(10);
                check(pulse_cnt == c0 + 1 && last_len == v + 256 * vh, "pulse length is the pre-A2 fixed width");
                if (k) check(bd1_cyc - pe_c0 == k, "stimulus: bd_detect captured in cycle k");
                xr(A_TTB_ST); check(rd == 8'h00, "TTB_STATUS stays 0 with capture disabled");
                ttb_time_rd;  check({th, tl} == 16'h0000, "TTB_TIME stays 0 with capture disabled");
                st; check(rd[S_DONE] && !rd[S_PERR], "PROG_DONE set, no error");
            end
            // bd_detect high before and through a pulse, capture disabled
            hard_reset; sh = 4; bd_detect = 1'b1; c0 = pulse_cnt;
            xw(A_PW, 8'd9); xw(A_CTRL, 8'h01); fire; wait_pulse; tick(10);
            check(pulse_cnt == c0 + 1 && last_len == 9, "pulse unchanged with bd_detect high and capture disabled");
            xr(A_TTB_ST); check(rd == 8'h00, "no capture with TTB_CTRL = 0");
            sh = 8;
            end_test;
        end
    endtask

    // PULSE_WIDTH_H widens the pulse to 16 bits without a prescaler.
    task t_ttb_pulse_width_16;
        begin
            begin_test("pulse_width_16bit_range");
            // {PULSE_WIDTH_H, PULSE_WIDTH} = 256, 511, 32768, 65280 and 65535 clk cycles.
            // The high byte goes first: a low byte of 0 is accepted only under a nonzero high byte.
            for (n = 0; n < 5; n = n + 1) begin
                hard_reset; sh = 4; c0 = pulse_cnt;
                case (n)
                    0: begin v = 8'h00; vh = 8'h01; end
                    1: begin v = 8'hFF; vh = 8'h01; end
                    2: begin v = 8'h00; vh = 8'h80; end
                    3: begin v = 8'h00; vh = 8'hFF; end
                    default: begin v = 8'hFF; vh = 8'hFF; end
                endcase
                xw(A_PWH, vh); xw(A_PW, v); xw(A_CTRL, 8'h01); fire; wait_pulse; tick(10);
                check(pulse_cnt == c0 + 1 && last_len == v + 256 * vh, "pulse is {PULSE_WIDTH_H, PULSE_WIDTH} cycles");
                xr(A_PWH); check(rd == vh, "PULSE_WIDTH_H readback");
                st; check(rd[S_DONE] && !rd[S_BUSY] && !rd[S_PERR], "PROG_DONE after the wide pulse");
            end
            // a byte may be 0 only while the other byte is nonzero: the width is never 0
            hard_reset; sh = 4;
            xw(A_PWH, 8'h01); xw(A_PW, 8'h00); xr(A_PW);
            check(rd == 8'h00, "low byte 0 accepted under a nonzero PULSE_WIDTH_H");
            st; check(!rd[S_PERR], "no error for a low byte of 0 with PULSE_WIDTH_H = 1");
            xw(A_PWH, 8'h00); xr(A_PWH);
            check(rd == 8'h01, "PULSE_WIDTH_H = 0 rejected while the low byte is 0");
            st; check(rd[S_PERR], "PULSE_WIDTH_H = 0 with a zero low byte -> PROTOCOL_ERROR");
            xw(A_PW, 8'd9); xw(A_PWH, 8'h00); xr(A_PWH);
            check(rd == 8'h00, "PULSE_WIDTH_H = 0 accepted once the low byte is nonzero");
            st; check(!rd[S_PERR], "no error for PULSE_WIDTH_H = 0 with a nonzero low byte");
            xw(A_PWH, 8'h01); xw(A_PW, 8'h00); c0 = pulse_cnt; xw(A_CTRL, 8'h01); fire; wait_pulse; tick(10);
            check(pulse_cnt == c0 + 1 && last_len == 256, "width 0x0100 pulses 256 cycles");
            sh = 8;
            end_test;
        end
    endtask

    // TTB_END_ON_DETECT = 0: the count is latched, the pulse runs all PULSE_WIDTH cycles.
    task t_ttb_detect_hold;
        begin
            begin_test("ttb_detect_mid_pulse_holds_full_pulse");
            for (n = 0; n < 4; n = n + 1) begin
                hard_reset; sh = 4; c0 = pulse_cnt;
                case (n) 0: k = 20; 1: k = 2; 2: k = 39; default: k = 40; endcase
                ttb_setup(8'd1, 8'd2, 8'd40, 8'h00, 8'h01);
                fire; bd_in_cycle(k); wait_idle; tick(4);
                check(bd1_cyc - pe_c0 == k, "stimulus: bd_detect captured in cycle k");
                check(pulse_cnt == c0 + 1 && last_len == 40, "hold: pulse runs the full PULSE_WIDTH");
                xr(A_TTB_ST); check(rd == TS_DET, "TTB_STATUS = detected only");
                ttb_time_rd;  check({th, tl} == k - 1, "TTB_TIME = complete cycles before the capture cycle");
                st; check(rd[S_DONE] && !rd[S_BUSY] && !rd[S_PERR], "PROG_DONE set, no error");
            end
            sh = 8;
            end_test;
        end
    endtask

    // No bd_detect through the pulse: the sample is right-censored at the pulse length.
    task t_ttb_no_detect;
        begin
            begin_test("ttb_no_detect_is_right_censored");
            for (n = 0; n < 4; n = n + 1) begin
                hard_reset; sh = 4; c0 = pulse_cnt;
                case (n)
                    0: begin eod = 0; v = 8'd1;  end
                    1: begin eod = 0; v = 8'd40; end
                    2: begin eod = 1; v = 8'd1;  end
                    default: begin eod = 1; v = 8'd40; end
                endcase
                ttb_setup(8'd1, 8'd2, v, 8'h00, 8'h01 | (eod << 1));
                fire; wait_pulse; tick(4);
                check(pulse_cnt == c0 + 1 && last_len == v, "no detect: pulse runs the full PULSE_WIDTH");
                xr(A_TTB_ST); check(rd == TS_CENS, "TTB_STATUS = right-censored only");
                ttb_time_rd;  check({th, tl} == v, "TTB_TIME = the pulse length");
                st; check(rd[S_DONE] && !rd[S_PERR], "PROG_DONE set, no error");
            end
            // a bd_detect that rises after prog_en fell is not a detection of this pulse
            hard_reset; sh = 4; c0 = pulse_cnt;
            ttb_setup(8'd1, 8'd2, 8'd40, 8'h00, 8'h01);
            fire; bd_in_running_cycle(41); wait_idle; tick(4);
            check(pulse_cnt == c0 + 1 && last_len == 40, "pulse ran to its full length");
            xr(A_TTB_ST); check(rd == TS_CENS, "a detect after the pulse leaves the sample right-censored");
            sh = 8;
            end_test;
        end
    endtask

    // Top of the 16-bit range: the capture counter runs past the pulse length (drain cycles),
    // so a detect in the last cycle of a 65535-cycle pulse must not wrap to a first-cycle stamp.
    task t_ttb_max_width;
        begin
            begin_test("ttb_max_pulse_width_no_wrap");
            for (n = 0; n < 3; n = n + 1) begin
                bd_detect = 1'b0; hard_reset; sh = 4; c0 = pulse_cnt; eod = (n == 1);
                ttb_setup(8'd1, 8'd2, 8'hFF, 8'hFF, 8'h01 | (eod << 1));
                fire;
                if (n < 2) begin bd_in_running_cycle(65535); wait_idle; end   // detect in the final pulse cycle
                else wait_pulse;
                tick(4);
                check(pulse_cnt == c0 + 1, "one pulse");
                if (n < 2) begin
                    check(last_len == 65535, "pulse ran its full 65535 cycles");
                    xr(A_TTB_ST); check(rd == TS_DET, "last-cycle detect: detected, not first-cycle");
                    ttb_time_rd;  check({th, tl} == 16'd65534, "last-cycle detect: TTB_TIME = 65534");
                end else begin
                    xr(A_TTB_ST); check(rd == TS_CENS, "no detect at 0xFFFF: right-censored only");
                    ttb_time_rd;  check({th, tl} == 16'd65535, "no detect at 0xFFFF: TTB_TIME = 65535");
                end
            end
            sh = 8;
            end_test;
        end
    endtask

    // A detect in the first prog_en cycle, and one already high at the pulse start.
    task t_ttb_first_cycle;
        begin
            begin_test("ttb_detect_in_first_cycle");
            for (n = 0; n < 2; n = n + 1) begin
                hard_reset; sh = 4; eod = n; c0 = pulse_cnt;
                ttb_setup(8'd1, 8'd2, 8'd40, 8'h00, 8'h01 | (eod << 1));
                fire; bd_in_cycle(1); wait_idle; tick(4);
                check(bd1_cyc - pe_c0 == 1, "stimulus: bd_detect captured in cycle 1");
                xr(A_TTB_ST); check(rd == TS_DET_FIRST, "TTB_STATUS = detected in the first cycle");
                ttb_time_rd;  check({th, tl} == 16'h0000, "TTB_TIME = 0");
                if (eod) check(pulse_cnt == c0 + 1 && last_len == 3, "end on detect: pulse is 3 cycles");
                else      check(pulse_cnt == c0 + 1 && last_len == 40, "hold: pulse runs 40 cycles");
            end
            for (n = 0; n < 2; n = n + 1) begin
                hard_reset; sh = 4; eod = n; bd_detect = 1'b1; c0 = pulse_cnt;
                ttb_setup(8'd1, 8'd2, 8'd40, 8'h00, 8'h01 | (eod << 1));
                fire; wait_pulse; tick(4);
                xr(A_TTB_ST); check(rd == TS_DET_FIRST, "bd_detect high before the pulse reads as first cycle");
                ttb_time_rd;  check({th, tl} == 16'h0000, "TTB_TIME = 0");
                if (eod) check(pulse_cnt == c0 + 1 && last_len == 3, "end on detect: first in-pulse sample ends at cycle 3");
                else      check(pulse_cnt == c0 + 1 && last_len == 40, "hold: pulse runs 40 cycles");
            end
            sh = 8;
            end_test;
        end
    endtask

    // One TTB_CTRL write applies to every subsequent ARM/FIRE pair.
    task t_ttb_end_on_detect;
        begin
            begin_test("ttb_end_on_detect_truncates_pulse");
            hard_reset; sh = 4;
            ttb_setup(8'd1, 8'd2, 8'd40, 8'h00, 8'h03);
            for (n = 0; n < 6; n = n + 1) begin
                if (n != 0) xw(A_CTRL, 8'h01);
                c0 = pulse_cnt;
                case (n) 0: k = 1; 1: k = 2; 2: k = 10; 3: k = 20; 4: k = 39; default: k = 40; endcase
                fire; bd_in_cycle(k); wait_idle; tick(4);
                check(bd1_cyc - pe_c0 == k, "stimulus: bd_detect captured in cycle k");
                if (k <= 38)
                    check(pulse_cnt == c0 + 1 && last_len == k + 2, "pulse ends 2 cycles after the capture edge");
                else
                    check(pulse_cnt == c0 + 1 && last_len == 40, "a detect in the last two cycles finds the pulse over");
                xr(A_TTB_ST); check(rd == ((k == 1) ? (TS_DET_FIRST) : (TS_DET)), "TTB_STATUS = detected");
                ttb_time_rd;  check({th, tl} == k - 1, "TTB_TIME = complete cycles before the capture cycle");
                st; check(rd[S_DONE] && !rd[S_BUSY] && !rd[S_PERR], "PROG_DONE set, BUSY clear, no error");
                check(!pump_en && !prog_en, "pump_en and prog_en low after the truncated pulse");
                bd_detect = 1'b0;
                xr(A_TTB); check(rd == 8'h03, "TTB_CTRL retains both bits after FIRE");
                xr(A_CTRL); check(rd == 8'h00, "PROG_ARM cleared by the truncation");
            end
            sh = 8;
            end_test;
        end
    endtask

    // Resolution and latency, measured: a bd_detect rise in every cycle of a
    // 24-cycle pulse. This is the evidence for the figures in
    // spec/time-to-breakdown-decision.md; run at TB_HALF = 25 for the 20 MHz ns.
    task t_ttb_latency_sweep;
        begin
            begin_test("ttb_latency_sweep_every_cycle");
            for (eod = 0; eod <= 1; eod = eod + 1) begin
                for (n = 1; n <= 24; n = n + 1) begin
                    hard_reset; sh = 4; c0 = pulse_cnt;
                    ttb_setup(8'd1, 8'd2, 8'd24, 8'h00, 8'h01 | (eod << 1));
                    fire; bd_in_cycle(n);
                    tick(1);
                    check(dut.bd_1 && !dut.ttb_det, "first flop sampled high, result pending");
                    tick(1);
                    check(!dut.ttb_det, "result pending one clock after sample");
                    tick(1);
                    check(dut.ttb_det && dut.ttb_time == n - 1, "correct result valid two clocks after sample");
                    wait_idle; tick(4);
                    check(bd1_cyc - pe_c0 == n, "stimulus: bd_detect captured in cycle n");
                    check(pulse_cnt == c0 + 1 && last_len == ((eod && n + 2 < 24) ? n + 2 : 24),
                          "delivered width respects programmed end");
                    ttb_time_rd; check({th, tl} == n - 1, "TTB_TIME = n - 1");
                    xr(A_TTB_ST); check(rd == ((n == 1) ? TS_DET_FIRST : TS_DET), "TTB_STATUS");
                end
            end
            $display("[MEAS] ttb: clk period %0d ns. TTB_TIME = n - 1 for a bd_detect rise in every cycle n = 1..24: resolution 1 clk = %0d ns",
                     2 * TB_HALF, 2 * TB_HALF);
            $display("[MEAS] ttb: residual synchronizer offset in TTB_TIME = 0 clk. TTB_DET and TTB_TIME valid 2 clk (%0d ns) after first-flop sample",
                     4 * TB_HALF);
            $display("[MEAS] ttb: end-on-detect delivers min(programmed width, n + 2) clk, ending 0..2 clk after the sample");
            sh = 8;
            end_test;
        end
    endtask

    // Reset truncates a captured pulse and clears the capture; a detect still
    // inside the synchronizer records nothing.
    task t_ttb_reset_during_pulse;
        begin
            begin_test("ttb_reset_during_captured_pulse");
            // 1. reset while the detect is inside the synchronizer (bd_1 high, not yet latched)
            for (n = 0; n < 2; n = n + 1) begin
                hard_reset; sh = 4; eod = n; c0 = pulse_cnt;
                ttb_setup(8'd1, 8'd2, 8'd200, 8'h00, 8'h01 | (eod << 1));
                fire; bd_in_cycle(5); tick(1);
                check(prog_en && dut.bd_1 && !dut.bd_2, "detect inside the synchronizer, pulse running");
                #1 rst_n = 1'b0; #1;
                check(!prog_en && !busy && !pump_en, "prog_en, BUSY and pump_en drop immediately on reset");
                tick(4); rst_n = 1'b1; tick(8);          // bd_detect stays high across the reset
                tick(20);
                check(pulse_cnt == c0 + 1, "the truncated pulse is the only one");
                xr(A_TTB);    check(rd == 8'h00, "reset restored TTB_CTRL");
                xr(A_TTB_ST); check(rd == 8'h00, "reset cleared TTB_STATUS");
                ttb_time_rd;  check({th, tl} == 16'h0000, "reset cleared TTB_TIME");
                xr(A_PWH);    check(rd == 8'h00, "reset restored PULSE_WIDTH_H");
                xr(A_PW);     check(rd == 8'h01, "reset restored PULSE_WIDTH");
                st; check(rd == 8'h00, "STATUS clean after reset");
            end
            // 2. reset after the latch, while the pulse still runs (hold option)
            hard_reset; sh = 4; c0 = pulse_cnt;
            ttb_setup(8'd1, 8'd2, 8'hE8, 8'h03, 8'h01);       // 1000 cycles
            fire; bd_in_cycle(5); tick(6);
            ttb_time_rd;
            check({th, tl} == 16'd4 && prog_en, "count latched while the pulse runs on");
            #1 rst_n = 1'b0; #1;
            check(!prog_en && !busy, "prog_en drops immediately on reset");
            tick(4); rst_n = 1'b1; tick(8); tick(20);
            check(pulse_cnt == c0 + 1, "no pulse after release");
            xr(A_TTB_ST); check(rd == 8'h00, "reset cleared the latched result");
            ttb_time_rd;  check({th, tl} == 16'h0000, "reset cleared the latched count");
            // 3. bd_detect high while idle records nothing; the next captured pulse is clean
            bd_detect = 1'b1; tick(30);
            xr(A_TTB_ST); check(rd == 8'h00, "bd_detect while idle records nothing");
            bd_detect = 1'b0; tick(4);
            xw(A_TTB, 8'h01); xw(A_PW, 8'd40); xw(A_CTRL, 8'h01); c0 = pulse_cnt;
            fire; bd_in_cycle(7); wait_idle; tick(4);
            check(bd1_cyc - pe_c0 == 7, "stimulus: bd_detect captured in cycle 7");
            check(pulse_cnt == c0 + 1 && last_len == 40, "capture runs again after the reset");
            xr(A_TTB_ST); check(rd == TS_DET, "TTB_STATUS = detected");
            ttb_time_rd;  check({th, tl} == 16'd6, "TTB_TIME = 6");
            sh = 8;
            end_test;
        end
    endtask

    // The result holds until the next accepted arm clears it, as PROG_DONE is cleared.
    task t_ttb_result_lifetime;
        begin
            begin_test("ttb_result_cleared_by_next_arm");
            hard_reset; sh = 4;
            ttb_setup(8'd1, 8'd2, 8'd20, 8'h00, 8'h01);
            fire; bd_in_cycle(5); wait_idle; tick(4);
            xr(A_TTB_ST); check(rd == TS_DET, "result present after the pulse");
            xw(A_CTRL, 8'h04); wait_idle;                   // a read strobe between the pulses
            xr(A_TTB_ST); check(rd == TS_DET, "a read strobe leaves the result");
            ttb_time_rd;  check({th, tl} == 16'd4, "TTB_TIME readback");
            xw(A_TTB, 8'h00);
            xr(A_TTB); check(rd == 8'h00, "capture disabled");
            xr(A_TTB_ST); check(rd == TS_DET, "disabling capture preserves the hit");
            ttb_time_rd;  check({th, tl} == 16'd4, "disabling capture preserves both time bytes");
            xw(A_CTRL, 8'h01);
            xr(A_TTB_ST); check(rd == 8'h00, "the next accepted arm clears TTB_STATUS");
            ttb_time_rd;  check({th, tl} == 16'h0000, "the next accepted arm clears TTB_TIME");
            st; check(!rd[S_DONE], "the same arm clears PROG_DONE");
            tick(TB_TIMEOUT + 20);
            xr(A_TTB_ST); check(rd == 8'h00, "an arm that times out leaves no result");
            // the next pulse, capture switched off, leaves zeros as well
            xw(A_PW, 8'd40); xw(A_CTRL, 8'h01); c0 = pulse_cnt;
            fire; bd_in_cycle(6); wait_idle; tick(4);
            check(pulse_cnt == c0 + 1 && last_len == 40, "pulse with capture off");
            xr(A_TTB_ST); check(rd == 8'h00, "no result with capture off");
            ttb_time_rd;  check({th, tl} == 16'h0000, "TTB_TIME stays 0 with capture off");
            sh = 8;
            end_test;
        end
    endtask

    // A pulse launched from fire_wait (PUMP_WAIT_EN = 1) is captured from its own prog_en rise.
    task t_ttb_after_pump_wait;
        begin
            begin_test("ttb_capture_after_pump_ready_wait");
            if (TB_PUMP_WAIT == 0) begin
                skipped = 1'b1;
            end else begin
                hard_reset; sh = 4; pump_ready = 1'b0; c0 = pulse_cnt;
                ttb_setup(8'd1, 8'd2, 8'd40, 8'h00, 8'h01);
                fire; tick(120);
                check(busy && !prog_en, "held in fire_wait while pump_ready is low");
                pump_ready = 1'b1;
                bd_in_running_cycle(10); wait_idle; tick(4);
                check(bd1_cyc - pe_c0 == 10, "stimulus: bd_detect captured in cycle 10 of the delayed pulse");
                check(pulse_cnt == c0 + 1 && last_len == 40, "full pulse after the wait");
                xr(A_TTB_ST); check(rd == TS_DET, "TTB_STATUS = detected");
                ttb_time_rd;  check({th, tl} == 16'd9, "TTB_TIME counts from the delayed prog_en rise");
                st; check(rd[S_DONE] && !rd[S_PERR], "PROG_DONE set, no error");
            end
            sh = 8;
            end_test;
        end
    endtask

    // A stale synchronized high from fire_wait must not shorten the program pulse.
    task t_ttb_ignore_pump_wait_detect;
        begin
            begin_test("ttb_ignores_detect_that_ended_in_pump_wait");
            if (TB_PUMP_WAIT == 0) begin
                skipped = 1'b1;
            end else for (n = 0; n < 2; n = n + 1) begin
                hard_reset; sh = 4; pump_ready = 1'b0; c0 = pulse_cnt;
                ttb_setup(8'd1, 8'd2, 8'd40, 8'h00, 8'h03);
                fire; tick(4);
                check(busy && !prog_en, "FIRE accepted with pump not ready");
                bd_detect = 1'b1; tick(3);
                pump_ready = 1'b1; tick(2);
                check(!prog_en && dut.bd_2, "detector high before delayed pulse");
                // Drop before launch, or just after launch but before the first
                // eligible sample. Neither synchronizer stage may create a hit.
                if (n == 0) bd_detect = 1'b0;
                tick(1);
                check(prog_en && dut.bd_2, "stale high in synchronizer at pulse start");
                bd_detect = 1'b0;
                wait_idle;
                check(pulse_cnt == c0 + 1 && last_len == 40, "pump-wait detect leaves full pulse");
                xr(A_TTB_ST); check(rd == TS_CENS, "no detect sampled during the pulse");
                ttb_time_rd;  check({th, tl} == 16'd40, "censored count is the programmed width");
            end
            sh = 8;
            end_test;
        end
    endtask

    initial begin : main
        #1;
        $display("antifuse_spi_regs bench: N=%0d AW=%0d READ_SETTLE=%0d ARM_TIMEOUT=%0d PUMP_WAIT_EN=%0d clk_period_ns=%0d",
                 TB_N, AW, TB_SETTLE, TB_TIMEOUT, TB_PUMP_WAIT, 2 * TB_HALF);
        hard_reset;
        t_reset_values;
        t_rw_all_registers;
        t_reserved_bits;
        t_ctrl_reserved_write;
        t_unknown_and_ro;
        t_program_full_sequence;
        t_pulse_widths;
        t_zero_code;
        t_neg_strobe_without_arm;
        t_neg_arm_and_strobe_one_txn;
        t_neg_strobe_after_timeout;
        t_neg_stuck_high_strobe;
        t_neg_repeat_strobe_after_completion;
        t_neg_write_while_armed;
        t_arm_flag_duration;
        t_neg_arm_timeout_boundary;
        t_fire_only_via_fire_cmd;
        t_ctrl_cannot_fire;
        t_single_bit_flip_never_fires;
        t_fire_frame_single_bit_flip;
        t_boundary_faults_never_fire;
        t_disarm_and_rearm;
        t_neg_busy_writes_program;
        t_neg_busy_writes_read;
        t_reset_while_armed_or_active;
        t_read_sequence;
        t_neg_read_while_armed;
        t_read_output_interlock;
        t_addr_boundaries;
        t_framing;
        t_cs_isolation_and_miso;
        t_fast_sclk;
        t_pump_enable_and_ready_pulses;
        t_pump_undervoltage_timeout_and_read;
        t_pump_reset_during_startup;
        t_pump_timeout_boundary_wait;
        t_ttb_registers;
        t_a2_distance;
        t_ttb_default_unchanged;
        t_ttb_pulse_width_16;
        t_ttb_max_width;
        t_ttb_detect_hold;
        t_ttb_no_detect;
        t_ttb_first_cycle;
        t_ttb_end_on_detect;
        t_ttb_latency_sweep;
        t_ttb_reset_during_pulse;
        t_ttb_result_lifetime;
        t_ttb_after_pump_wait;
        t_ttb_ignore_pump_wait_detect;
        begin_test("global_monitors");
        check(excl_viol == 0, "prog_en/read_en/arm/pump_en exclusion held for the whole run");
        check(stab_viol == 0, "row/col stable during every pulse");
        check(miso_viol == 0, "no MISO change while SCLK high");
        end_test;
        if (errs == 0) $display("RESULT: ALL %0d TESTS PASSED (N=%0d)", tests, TB_N);
        else $display("RESULT: FAIL %0d checks failed (N=%0d)", errs, TB_N);
        $finish;
    end

    // 20 million clk cycles, whatever TB_HALF is
    initial begin
        #(TB_HALF * 40_000_000);
        $display("RESULT: FAIL watchdog timeout");
        $finish;
    end
endmodule
