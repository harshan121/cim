// Shared encodings for the V2 CIM controller and macro model, included inside each
// module body (`include "cim_defs.svh"`). Must match cim/v2/isa.py (OPCODE, FNCODE,
// TAGSRC, MASKSRC); checked by verif/test_rtl.py. A plain include (rather than a
// package) keeps the RTL readable by Verilator, Icarus Verilog and Yosys alike.
  // command opcodes
  localparam logic [3:0] OP_NOP = 4'd0, OP_READ = 4'd1, OP_WRITE = 4'd2, OP_LOGIC = 4'd3,
                         OP_ADD_BIT = 4'd4, OP_CARRY_SET = 4'd5, OP_CARRY_GET = 4'd6,
                         OP_TAG_SET = 4'd7, OP_WRITEBACK = 4'd8, OP_RESET = 4'd9,
                         OP_MOVE = 4'd10, OP_BROADCAST = 4'd11;
  // LOGIC functions
  localparam logic [2:0] FN_AND = 3'd0, FN_OR = 3'd1, FN_NOR = 3'd2, FN_NAND = 3'd3,
                         FN_XOR = 3'd4, FN_XNOR = 3'd5, FN_NOT = 3'd6, FN_COPY = 3'd7;
  // TAG_SET sources
  localparam logic [1:0] TS_LOGIC = 2'd0, TS_ZERO = 2'd1, TS_ONE = 2'd2, TS_CARRY = 2'd3;
  // write mask sources
  localparam logic [1:0] MS_ALL = 2'd0, MS_CMD = 2'd1, MS_TAG = 2'd2;
  // column function-select codes (physical one-hot select lines of spice funcsel)
  localparam logic [2:0] FS_AND = 3'd0, FS_NOR = 3'd1, FS_OR = 3'd2, FS_NAND = 3'd3,
                         FS_XOR = 3'd4, FS_XNOR = 3'd5, FS_SUM = 3'd6;
  // response error codes
  localparam logic [2:0] ERR_NONE = 3'd0, ERR_OPCODE = 3'd1, ERR_ADDR = 3'd2,
                         ERR_SAME_ROW = 3'd3, ERR_MASKSRC = 3'd4;

  // (assignment-style functions: accepted by Verilator, Icarus and Yosys)
  function automatic logic two_input(input logic [2:0] fn);
    two_input = (fn <= FN_XNOR);
  endfunction

  function automatic logic [2:0] fn_to_fsel(input logic [2:0] fn);
    case (fn)
      FN_AND, FN_COPY: fn_to_fsel = FS_AND;
      FN_NOR, FN_NOT:  fn_to_fsel = FS_NOR;
      FN_OR:           fn_to_fsel = FS_OR;
      FN_NAND:         fn_to_fsel = FS_NAND;
      FN_XOR:          fn_to_fsel = FS_XOR;
      default:         fn_to_fsel = FS_XNOR;
    endcase
  endfunction
