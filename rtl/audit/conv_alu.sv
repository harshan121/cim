// AUDIT BASELINE ONLY (docs/v2_conventional_comparison.md): a conventional, bit-parallel
// W-bit ALU lane with operand and result registers, for synthesis with the SG13G2 standard
// cells and transistor-level energy measurement. Not part of the CIM design.
//
//   op 0 AND, 1 OR, 2 XOR, 3 ADD, 4 SUB, 5 GE (unsigned a >= b -> bit 0), 6 SELECT (m ? a : b)
// Operands a, b (and mask m) are loaded into registers; the result register is updated every
// cycle (one operation per cycle). Synthesis maps + / - with the default Yosys $alu
// lowering (ripple / lookahead as chosen by abc for the liberty).
module conv_alu #(parameter int W = 8) (
  input  logic         clk,
  input  logic [2:0]   op,
  input  logic [W-1:0] a_in, b_in,
  input  logic [W-1:0] m_in,
  output logic [W-1:0] y
);
  logic [W-1:0] a, b, m;
  logic [2:0]   opr;
  logic [W-1:0] r;
  logic [W:0]   s;
  always_comb begin
    s = {1'b0, a} - {1'b0, b};
    case (opr)
      3'd0: r = a & b;
      3'd1: r = a | b;
      3'd2: r = a ^ b;
      3'd3: r = a + b;
      3'd4: r = s[W-1:0];
      3'd5: r = {{(W-1){1'b0}}, ~s[W]};
      default: r = (a & m) | (b & ~m);
    endcase
  end
  always_ff @(posedge clk) begin
    a <= a_in; b <= b_in; m <= m_in; opr <= op;
    y <= r;
  end
endmodule

// Separate single-function W-bit datapaths (no op mux), registered in and out: the most
// favourable conventional cost for one operation type.
module conv_add #(parameter int W = 8) (input logic clk, input logic [W-1:0] a_in, b_in, output logic [W-1:0] y);
  logic [W-1:0] a, b;
  always_ff @(posedge clk) begin a <= a_in; b <= b_in; y <= a + b; end
endmodule

module conv_xor #(parameter int W = 8) (input logic clk, input logic [W-1:0] a_in, b_in, output logic [W-1:0] y);
  logic [W-1:0] a, b;
  always_ff @(posedge clk) begin a <= a_in; b <= b_in; y <= a ^ b; end
endmodule

// Bit-serial lane (baseline B4): one full adder + carry flip-flop per lane, operands shifted in.
module conv_bitserial (input logic clk, input logic clr, input logic op_add,
                       input logic a_in, b_in, output logic y);
  logic a, b, c;
  always_ff @(posedge clk) begin
    a <= a_in; b <= b_in;
    y <= op_add ? (a ^ b ^ c) : (a ^ b);
    c <= clr ? 1'b0 : ((a & b) | (c & (a ^ b)));
  end
endmodule
