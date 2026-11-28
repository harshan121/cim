// BEHAVIORAL model of the V2 CIM macro. NOT SYNTHESIZABLE, NOT AN SRAM CIRCUIT.
//
// It has the same control pins as the physical macro (spice/macro, docs/v2_architecture.md
// "Macro interface") and reproduces the column circuit's logic at clock-cycle
// granularity. The physical macro (6T array, precharge, wordline drivers, sense
// amplifiers, column logic, latches, write drivers) replaces this module one-for-one;
// the controller does not change.
//
// Electrical contract checked here (violations set proto_err and corrupt state with X):
//   * sensing needs a precharge of >= MIN_PRE cycles after the last bitline use, and
//     >= MIN_DEV cycles of wordline development before SAE (when rows are selected)
//   * no wordline, SAE or write enable while precharging
//   * no SAE during a write; at most one wordline during a write
//   * a write needs >= MIN_WR cycles of wordline with the write driver enabled
//   * two compute wordlines must address different rows
// Column semantics (identical to cim/v2/machine.py and the SPICE column):
//   SAE off            -> (s_and, s_nor) = (0, 0)
//   SAE, no wordline   -> (1, 1)   (precharged bitlines)
//   SAE, rows R        -> s_and = AND_r M[r],  s_nor = NOR_r M[r]
//   f   = funcsel(fsel, s_and, s_nor, CAR);  x = NOR(s_and, s_nor); sum = x ^ CAR
//   RES <= f on ck_res;  TAG <= f on ck_tag;  CAR <= car_clr ? 0 : cout on ck_car
//   cout = s_and | (x & CAR)
//   write: M[addr][c] <= (wsrc ? wdata[c] : RES[c]) where en[c],
//          en = msrc ALL: 1 | CMD: wmask[c] | TAG: TAG[c]
module cim_macro_beh #(
  parameter int ROWS = 16,
  parameter int COLS = 8,
  parameter int RW   = (ROWS > 1) ? $clog2(ROWS) : 1,
  parameter int MIN_PRE = 1,
  parameter int MIN_DEV = 1,
  parameter int MIN_WR  = 1
) (
  input  logic            clk,
  input  logic            pre_en,
  input  logic            wl_a_en,
  input  logic [RW-1:0]   wl_a_addr,
  input  logic            wl_b_en,
  input  logic [RW-1:0]   wl_b_addr,
  input  logic            wl_wmode,
  input  logic            sae,
  input  logic [2:0]      fsel,
  input  logic            ck_res,
  input  logic            ck_car,
  input  logic            car_clr,
  input  logic            ck_tag,
  input  logic            we,
  input  logic            wsrc,
  input  logic [1:0]      msrc,
  input  logic [COLS-1:0] wdata,
  input  logic [COLS-1:0] wmask,
  output logic [COLS-1:0] res_q,
  output logic [COLS-1:0] car_q,
  output logic [COLS-1:0] tag_q,
  output logic            proto_err
);
  `include "cim_defs.svh"
  logic [COLS-1:0] mem [ROWS];         // power-up content undefined (X)
  logic [COLS-1:0] res, car, tag;
  initial begin
    for (int r = 0; r < ROWS; r++) mem[r] = 'x;
    res = 'x; car = 'x; tag = 'x;
    proto_err = 1'b0;
  end

  // ---- bitline state -----------------------------------------------------------------------
  int  pre_cnt, dev_cnt, wr_cnt;
  logic bl_fresh;                      // precharged and not used since
  logic [ROWS-1:0] dev_rows;           // rows that discharged the bitlines since precharge
  logic sae_q;
  logic [COLS-1:0] s_and, s_nor, sens_and, sens_nor;
  logic sense_bad;

  task automatic flag(input string msg);
    proto_err = 1'b1;
    $display("%t cim_macro_beh: protocol violation: %s", $time, msg);
  endtask

  always @(posedge clk) begin
    if (pre_en) begin
      pre_cnt <= pre_cnt + 1;
      if (wl_a_en || wl_b_en || sae || we) flag("wordline/SAE/write during precharge");
    end else if (pre_cnt != 0) begin
      bl_fresh <= (pre_cnt >= MIN_PRE);
      if (pre_cnt < MIN_PRE) flag("precharge too short");
      pre_cnt <= 0;
      dev_rows <= '0;
      dev_cnt <= 0;
    end
    if (!pre_en && !we && (wl_a_en || wl_b_en)) begin
      dev_cnt <= dev_cnt + 1;
      if (wl_a_en) dev_rows[wl_a_addr] <= 1'b1;
      if (wl_b_en) dev_rows[wl_b_addr] <= 1'b1;
      if (wl_a_en && wl_b_en && wl_a_addr == wl_b_addr) flag("both wordlines on one row");
      if (wl_wmode) flag("compute wordline at write level");
    end
    if (sae && we) flag("SAE during write");
    if (sae && !sae_q) begin           // SA fires: bitlines are used from here on
      if (!bl_fresh) flag("sensing without precharge");
      if (dev_rows != '0 && dev_cnt < MIN_DEV) flag("bitline development too short");
      if (wl_a_en || wl_b_en) flag("wordline still on when SAE fires");
      bl_fresh <= 1'b0;
    end
    if (we) begin
      bl_fresh <= 1'b0;
      if (wl_b_en) flag("second wordline during write");
      if (wl_a_en && !wl_wmode) flag("write wordline at compute level");
    end
    sae_q <= sae;
  end
  initial begin pre_cnt = 0; dev_cnt = 0; wr_cnt = 0; bl_fresh = 1'b0; dev_rows = '0; sae_q = 1'b0; end

  // sensed values, frozen at the SAE rising edge (the SA latches)
  always @(posedge clk) begin
    if (sae && !sae_q) begin
      logic [COLS-1:0] a, o;
      a = '1; o = '0;
      for (int r = 0; r < ROWS; r++)
        if (dev_rows[r]) begin a &= mem[r]; o |= mem[r]; end
      sense_bad = !bl_fresh || (dev_rows != '0 && dev_cnt < MIN_DEV);
      sens_and <= sense_bad ? 'x : a;
      sens_nor <= sense_bad ? 'x : ~o;
    end
  end
  // SA outputs: reset (0,0) while SAE is low; available from the cycle after SAE rises
  assign s_and = (sae && sae_q) ? sens_and : '0;
  assign s_nor = (sae && sae_q) ? sens_nor : '0;

  // ---- column logic ---------------------------------------------------------------------------
  logic [COLS-1:0] x, sum, cout, f;
  assign x    = ~(s_and | s_nor);
  assign sum  = x ^ car;
  assign cout = s_and | (x & car);
  always_comb begin
    case (fsel)
      FS_AND:  f = s_and;
      FS_NOR:  f = s_nor;
      FS_OR:   f = ~s_nor;
      FS_NAND: f = ~s_and;
      FS_XOR:  f = x;
      FS_XNOR: f = ~x;
      FS_SUM:  f = sum;
      default: f = 'x;
    endcase
  end

  always @(posedge clk) begin
    if (ck_res) res <= f;
    if (ck_tag) tag <= f;
    if (ck_car) car <= car_clr ? '0 : cout;
  end

  // ---- write path -------------------------------------------------------------------------------
  logic [COLS-1:0] wen, wd;
  assign wd  = wsrc ? wdata : res;
  assign wen = (msrc == MS_ALL) ? '1 : (msrc == MS_CMD) ? wmask : (msrc == MS_TAG) ? tag : 'x;
  always @(posedge clk) begin
    if (we && wl_a_en) begin
      wr_cnt <= wr_cnt + 1;
      if (wr_cnt + 1 == MIN_WR)
        for (int c = 0; c < COLS; c++)
          if (wen[c]) mem[wl_a_addr][c] <= wd[c];
    end else begin
      if (wr_cnt != 0 && wr_cnt < MIN_WR) flag("write pulse too short");
      wr_cnt <= 0;
    end
  end

  assign res_q = res;
  assign car_q = car;
  assign tag_q = tag;
endmodule
