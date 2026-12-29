// SPDX-License-Identifier: Apache-2.0
// Pad-free 512 x 22 compact antifuse macro, blackbox.
`default_nettype none

(* blackbox *)
module compact_macro (
`ifdef USE_POWER_PINS
    input  wire VDD,
    input  wire VSS,
`endif
    input  wire VPP,
    input  wire [8:0] A,
    input  wire [4:0] B,
    input  wire PROG,
    input  wire RD,
    output wire BUSY,
    output wire [21:0] DOUT
);
endmodule

`default_nettype wire
