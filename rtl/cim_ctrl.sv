// V2 CIM controller (synthesizable).
//
// Accepts one command at a time on a valid/ready interface, checks it, expands
// it into array micro-cycles and drives the macro control pins through the
// phases below. Every command returns exactly one response (READ data, or a
// completion / error code). A new command is accepted only after the previous
// response has been taken, so commands never overlap in the array.
//
//   sense micro-cycle  PRE(t_pre) PREOFF WL(t_dev) SAE(t_sa) CAP REL(t_gap) GAP(t_gap)
//                      (SAE stays high through REL: hold time for the latch inputs;
//                       RES/TAG strobe at CAP, CAR strobe in mid-REL, after RES/TAG)
//   write micro-cycle  PRE(t_pre) PREOFF WEN WWL(t_wr) WOFF GAP(t_gap)
//   latch micro-cycle  LSET(t_sa) LATCH    (LSET: select / clear inputs settle before the strobe)
//
// Phase numbering of the V2 specification: 1 accept (IDLE), 2 decode (DEC),
// 3 precharge (PRE), 4 precharge disable (PREOFF), 5 source wordline on (WL),
// 6 bitline development (WL, t_dev), 7 sense-amp enable (SAE; the source
// wordline is switched off in the same cycle, the V1-characterised timing),
// 8 result capture (CAP), 9 source wordline off (completed by SAE/CAP),
// 10 optional destination writeback (write micro-cycle), 11 completion (RESP).
//
// Timing parameters are counts of controller clock cycles, sampled when a
// command is accepted (zero is treated as one). Sub-nanosecond analog timing
// needs either a fast phase clock or the timing adapter described in
// docs/v2_architecture.md ("Controller timing"); ordinary RTL delays are not
// used for timing anywhere.
//
// Safety: source and destination wordlines are separated by REL + GAP
// (>= 2 cycles); precharge, wordlines, SAE and the write enable are never
// active together in a conflicting way (checked by rtl/cim_ctrl_sva.sv).
// All macro control outputs are registered (glitch-free); wdata / wmask are driven
// directly from the command registers.
module cim_ctrl #(
  parameter int ROWS = 16,
  parameter int COLS = 8,
  parameter int RW   = (ROWS > 1) ? $clog2(ROWS) : 1,
  parameter int TW   = 8
) (
  input  logic            clk,
  input  logic            rst,          // synchronous, active high
  // timing configuration (controller cycles)
  input  logic [TW-1:0]   cfg_t_pre,
  input  logic [TW-1:0]   cfg_t_dev,
  input  logic [TW-1:0]   cfg_t_sa,
  input  logic [TW-1:0]   cfg_t_wr,
  input  logic [TW-1:0]   cfg_t_gap,
  // command
  input  logic            cmd_valid,
  output logic            cmd_ready,
  input  logic [3:0]      cmd_op,
  input  logic [2:0]      cmd_fn,
  input  logic [1:0]      cmd_tsrc,
  input  logic [1:0]      cmd_msrc,
  input  logic            cmd_imm,
  input  logic [RW-1:0]   cmd_a,
  input  logic [RW-1:0]   cmd_b,
  input  logic [RW-1:0]   cmd_d,
  input  logic [COLS-1:0] cmd_data,
  input  logic [COLS-1:0] cmd_mask,
  // response
  output logic            rsp_valid,
  input  logic            rsp_ready,
  output logic [COLS-1:0] rsp_data,
  output logic [2:0]      rsp_err,
  output logic            busy,
  output logic            error,        // sticky: set by any error response, cleared by rst
  // macro control
  output logic            pre_en,
  output logic            wl_a_en,
  output logic [RW-1:0]   wl_a_addr,
  output logic            wl_b_en,
  output logic [RW-1:0]   wl_b_addr,
  output logic            wl_wmode,     // 1: write wordline level (VDD), 0: compute level (VWL)
  output logic            sae,
  output logic [2:0]      fsel,
  output logic            ck_res,
  output logic            ck_car,
  output logic            car_clr,
  output logic            ck_tag,
  output logic            we,
  output logic            wsrc,         // 0: RES, 1: external data
  output logic [1:0]      msrc,
  output logic [COLS-1:0] wdata,
  output logic [COLS-1:0] wmask,
  input  logic [COLS-1:0] res_q         // RES latches (read data path)
);
  `include "cim_defs.svh"
  typedef enum logic [3:0] {
    S_INIT, S_IDLE, S_DEC, S_PRE, S_PREOFF, S_WL, S_SAE, S_CAP, S_REL,
    S_WEN, S_WWL, S_WOFF, S_GAP, S_LSET, S_LATCH, S_RESP
  } state_t;
  typedef enum logic [1:0] {U_SENSE, U_WRITE, U_LATCH, U_NONE} uop_t;

  state_t state, state_n;
  logic [TW-1:0] cnt, cnt_n;

  // accepted command and timing
  logic [3:0]      op;
  logic [2:0]      fn;
  logic [1:0]      tsrc, ms;
  logic            imm;
  logic [RW-1:0]   ra, rb, rd;
  logic [COLS-1:0] data, mask;
  logic [TW-1:0]   t_pre, t_dev, t_sa, t_wr, t_gap;
  logic            second;              // MOVE: second (write) micro-cycle
  logic            init;                // reset sequence in progress (no response)
  logic [2:0]      err;

  function automatic logic [TW-1:0] at_least_one(input logic [TW-1:0] v);
    at_least_one = (v == '0) ? TW'(1) : v;
  endfunction

  function automatic logic row_ok(input logic [RW-1:0] r);
    row_ok = (32'(r) < ROWS);
  endfunction

  // ---- decode (combinational, from the accepted command) ---------------------------
  uop_t       uop;            // current micro-cycle type
  logic [1:0] nrows;          // source wordlines of a sense micro-cycle (0, 1, 2)
  logic [2:0] dec_fsel;
  logic       dec_res, dec_car, dec_clr, dec_tag;
  logic       dec_wsrc;
  logic [2:0] chk;

  always_comb begin
    uop = U_NONE; nrows = 2'd0; dec_fsel = FS_AND;
    dec_res = 1'b0; dec_car = 1'b0; dec_clr = 1'b0; dec_tag = 1'b0; dec_wsrc = 1'b0;
    unique case (op)
      OP_READ:      begin uop = U_SENSE; nrows = 2'd1; dec_res = 1'b1; end
      OP_LOGIC:     begin uop = U_SENSE; nrows = two_input(fn) ? 2'd2 : 2'd1;
                          dec_fsel = fn_to_fsel(fn); dec_res = 1'b1; end
      OP_ADD_BIT:   begin uop = U_SENSE; nrows = 2'd2; dec_fsel = FS_SUM;
                          dec_res = 1'b1; dec_car = 1'b1; end
      OP_CARRY_SET: begin if (imm) uop = U_SENSE; else uop = U_LATCH; dec_car = 1'b1; dec_clr = ~imm; end
      OP_CARRY_GET: begin uop = U_SENSE; dec_fsel = FS_SUM; dec_res = 1'b1; end
      OP_TAG_SET:   begin
                      dec_tag = 1'b1;
                      unique case (tsrc)
                        TS_LOGIC: begin uop = U_SENSE; nrows = two_input(fn) ? 2'd2 : 2'd1;
                                        dec_fsel = fn_to_fsel(fn); end
                        TS_ZERO:  begin uop = U_LATCH; dec_fsel = FS_AND; end
                        TS_ONE:   begin uop = U_LATCH; dec_fsel = FS_OR; end
                        default:  begin uop = U_SENSE; dec_fsel = FS_SUM; end   // TS_CARRY
                      endcase
                    end
      OP_WRITE, OP_BROADCAST: begin uop = U_WRITE; dec_wsrc = 1'b1; end
      OP_WRITEBACK: begin uop = U_WRITE; end
      OP_RESET:     begin uop = U_LATCH; dec_res = 1'b1; dec_tag = 1'b1; dec_car = 1'b1;
                          dec_clr = 1'b1; end
      OP_MOVE:      begin
                      if (!second) begin uop = U_SENSE; nrows = 2'd1; dec_res = 1'b1; end
                      else         begin uop = U_WRITE; end
                    end
      default:      begin uop = U_NONE; end
    endcase
  end

  // legality of an incoming command (checked before any array activity)
  logic two;
  always_comb begin
    two = 1'b0;
    chk = ERR_NONE;
    case (cmd_op)
      OP_NOP, OP_RESET, OP_CARRY_GET, OP_CARRY_SET: ;
      OP_READ:      if (!row_ok(cmd_a)) chk = ERR_ADDR;
      OP_LOGIC, OP_ADD_BIT, OP_TAG_SET: begin
                      two = (cmd_op == OP_ADD_BIT) || two_input(cmd_fn);
                      if (cmd_op == OP_TAG_SET && cmd_tsrc != TS_LOGIC) ;
                      else if (!row_ok(cmd_a) || (two && !row_ok(cmd_b))) chk = ERR_ADDR;
                      else if (two && cmd_a == cmd_b) chk = ERR_SAME_ROW;
                    end
      OP_WRITE, OP_WRITEBACK, OP_BROADCAST:
                    if (!row_ok(cmd_d)) chk = ERR_ADDR;
                    else if (cmd_msrc == 2'd3) chk = ERR_MASKSRC;
      OP_MOVE:      if (!row_ok(cmd_a) || !row_ok(cmd_d)) chk = ERR_ADDR;
                    else if (cmd_msrc == 2'd3) chk = ERR_MASKSRC;
      default:      chk = ERR_OPCODE;
    endcase
  end

  // ---- next state ------------------------------------------------------------------
  wire done = (cnt == '0);
  wire more = (op == OP_MOVE) && !second;       // another micro-cycle follows

  always_comb begin
    state_n = state;
    cnt_n   = (cnt == '0) ? '0 : cnt - 1'b1;
    unique case (state)
      S_INIT:   begin state_n = S_LSET; cnt_n = t_sa - 1'b1; end
      S_IDLE:   if (cmd_valid) state_n = S_DEC;
      S_DEC:    begin
                  if (err != ERR_NONE || uop == U_NONE) state_n = S_RESP;
                  else if (uop == U_LATCH)              begin state_n = S_LSET; cnt_n = t_sa - 1'b1; end
                  else begin state_n = S_PRE; cnt_n = t_pre - 1'b1; end
                end
      S_PRE:    if (done) state_n = S_PREOFF;
      S_PREOFF: begin
                  if (uop == U_WRITE) state_n = S_WEN;
                  else begin state_n = S_WL; cnt_n = t_dev - 1'b1; end
                end
      S_WL:     if (done) begin state_n = S_SAE; cnt_n = t_sa - 1'b1; end
      S_SAE:    if (done) state_n = S_CAP;
      S_CAP:    begin state_n = S_REL; cnt_n = t_gap - 1'b1; end
      S_REL:    if (done) begin state_n = S_GAP; cnt_n = t_gap - 1'b1; end
      S_WEN:    begin state_n = S_WWL; cnt_n = t_wr - 1'b1; end
      S_WWL:    if (done) state_n = S_WOFF;
      S_WOFF:   begin state_n = S_GAP; cnt_n = t_gap - 1'b1; end
      S_GAP:    if (done) begin if (more) state_n = S_PRE; else state_n = S_RESP; end
      S_LSET:   if (done) state_n = S_LATCH;
      S_LATCH:  if (init) state_n = S_IDLE; else state_n = S_RESP;
      S_RESP:   if (rsp_ready) state_n = S_IDLE;
      default:  state_n = S_IDLE;
    endcase
    if (state == S_GAP && done && more) cnt_n = t_pre - 1'b1;
  end

  // ---- sequential --------------------------------------------------------------------
  always_ff @(posedge clk) begin
    if (rst) begin
      state <= S_INIT; cnt <= '0; second <= 1'b0; init <= 1'b1; err <= ERR_NONE; error <= 1'b0;
      op <= OP_RESET; fn <= '0; tsrc <= '0; ms <= '0; imm <= 1'b0;
      ra <= '0; rb <= '0; rd <= '0; data <= '0; mask <= '0;
      t_pre <= 1; t_dev <= 1; t_sa <= 1; t_wr <= 1; t_gap <= 1;
      rsp_data <= '0; rsp_err <= ERR_NONE;
    end else begin
      state <= state_n;
      cnt   <= cnt_n;
      if (state == S_LATCH && init) init <= 1'b0;   // init = internal RESET (clears RES/CAR/TAG)
      if (state == S_IDLE && cmd_valid) begin
        op <= cmd_op; fn <= cmd_fn; tsrc <= cmd_tsrc; ms <= cmd_msrc; imm <= cmd_imm;
        ra <= cmd_a; rb <= cmd_b; rd <= cmd_d; data <= cmd_data; mask <= cmd_mask;
        t_pre <= at_least_one(cfg_t_pre); t_dev <= at_least_one(cfg_t_dev);
        t_sa  <= at_least_one(cfg_t_sa);  t_wr  <= at_least_one(cfg_t_wr);
        t_gap <= at_least_one(cfg_t_gap);
        err <= chk; second <= 1'b0;
      end
      if (state == S_GAP && done && more) second <= 1'b1;
      if (state_n == S_RESP && state != S_RESP) begin
        rsp_data <= (op == OP_READ && err == ERR_NONE) ? res_q : '0;
        rsp_err  <= err;
        if (err != ERR_NONE) error <= 1'b1;
      end
    end
  end

  // ---- registered macro control outputs (Moore on the next state) ---------------------
  wire in_sense = (uop == U_SENSE);
  always_ff @(posedge clk) begin
    if (rst) begin
      pre_en <= 1'b0; wl_a_en <= 1'b0; wl_b_en <= 1'b0; wl_a_addr <= '0; wl_b_addr <= '0;
      wl_wmode <= 1'b0; sae <= 1'b0; fsel <= FS_AND; ck_res <= 1'b0; ck_car <= 1'b0;
      car_clr <= 1'b1; ck_tag <= 1'b0; we <= 1'b0; wsrc <= 1'b0; msrc <= MS_ALL;
    end else begin
      pre_en   <= (state_n == S_PRE);
      wl_a_en  <= (state_n == S_WL && in_sense && nrows != 2'd0) || (state_n == S_WWL);
      wl_b_en  <= (state_n == S_WL && in_sense && nrows == 2'd2);
      wl_a_addr <= (uop == U_WRITE) ? rd : ra;
      wl_b_addr <= rb;
      wl_wmode <= (state_n == S_WEN) || (state_n == S_WWL) || (state_n == S_WOFF);
      sae      <= in_sense && (state_n == S_SAE || state_n == S_CAP || state_n == S_REL);
      fsel     <= dec_fsel;
      ck_res   <= (state_n == S_CAP || state_n == S_LATCH) && dec_res;
      // CAR is captured in the middle of REL (SAE still high, cout stable), not with RES/TAG:
      // RES/TAG <- sum depends on CAR, and a same-edge capture is a hold race (V2 16x4 SPICE)
      ck_car   <= ((state_n == S_REL && cnt_n == (t_gap >> 1)) || state_n == S_LATCH) && dec_car;
      car_clr  <= dec_clr;                       // level, set up before the ck_car edge
      ck_tag   <= (state_n == S_CAP || state_n == S_LATCH) && dec_tag;
      we       <= (state_n == S_WEN) || (state_n == S_WWL) || (state_n == S_WOFF);
      wsrc     <= dec_wsrc;
      msrc     <= ms;
    end
  end

  // write data / mask come straight from the command registers (flops, stable for the whole
  // command, so glitch-free at the macro pins); no second COLS-wide register is needed
  assign wdata     = (op == OP_BROADCAST) ? {COLS{imm}} : data;
  assign wmask     = mask;
  assign cmd_ready = (state == S_IDLE);
  assign rsp_valid = (state == S_RESP);
  assign busy      = (state != S_IDLE);
endmodule
