// File-driven testbench: controller + behavioral macro + assertions.
// +cmds=<file>  one command per line: op fn tsrc msrc imm a b d data(hex) mask(hex)
// +out=<file>   one line per response: idx err data res car tag activity (hex), then MEM lines
// +seed=<n> +bp=<0..100> (% of cycles with rsp_ready low and random idle before commands)
// +tpre= +tdev= +tsa= +twr= +tgap=   timing configuration (controller cycles)
`timescale 1ns/1ps
module tb_cim;
  import cim_pkg::*;
  parameter int ROWS = 16;
  parameter int COLS = 8;
  localparam int RW = (ROWS > 1) ? $clog2(ROWS) : 1;
  parameter int MIN_PRE = 1, MIN_DEV = 1, MIN_WR = 1;

  logic clk = 0, rst = 1;
  always #1 clk = ~clk;

  logic [7:0] t_pre = 2, t_dev = 2, t_sa = 1, t_wr = 2, t_gap = 1;
  logic cmd_valid = 0, cmd_ready, rsp_valid, rsp_ready = 0, busy, error;
  logic [3:0] cmd_op = 0; logic [2:0] cmd_fn = 0; logic [1:0] cmd_tsrc = 0, cmd_msrc = 0;
  logic cmd_imm = 0; logic [RW-1:0] cmd_a = 0, cmd_b = 0, cmd_d = 0;
  logic [COLS-1:0] cmd_data = 0, cmd_mask = 0, rsp_data; logic [2:0] rsp_err;
  logic pre_en, wl_a_en, wl_b_en, wl_wmode, sae, ck_res, ck_car, car_clr, ck_tag, we, wsrc;
  logic [RW-1:0] wl_a_addr, wl_b_addr; logic [2:0] fsel; logic [1:0] msrc;
  logic [COLS-1:0] wdata, wmask, res_q, car_q, tag_q; logic proto_err;
  int fails;

  cim_ctrl #(.ROWS(ROWS), .COLS(COLS)) u_ctrl (
    .clk, .rst, .cfg_t_pre(t_pre), .cfg_t_dev(t_dev), .cfg_t_sa(t_sa), .cfg_t_wr(t_wr),
    .cfg_t_gap(t_gap), .cmd_valid, .cmd_ready, .cmd_op, .cmd_fn, .cmd_tsrc, .cmd_msrc,
    .cmd_imm, .cmd_a, .cmd_b, .cmd_d, .cmd_data, .cmd_mask, .rsp_valid, .rsp_ready,
    .rsp_data, .rsp_err, .busy, .error, .pre_en, .wl_a_en, .wl_a_addr, .wl_b_en,
    .wl_b_addr, .wl_wmode, .sae, .fsel, .ck_res, .ck_car, .car_clr, .ck_tag, .we, .wsrc,
    .msrc, .wdata, .wmask, .res_q);
  cim_macro_beh #(.ROWS(ROWS), .COLS(COLS), .MIN_PRE(MIN_PRE), .MIN_DEV(MIN_DEV), .MIN_WR(MIN_WR)) u_macro (
    .clk, .pre_en, .wl_a_en, .wl_a_addr, .wl_b_en, .wl_b_addr, .wl_wmode, .sae, .fsel,
    .ck_res, .ck_car, .car_clr, .ck_tag, .we, .wsrc, .msrc, .wdata, .wmask, .res_q,
    .car_q, .tag_q, .proto_err);
`ifndef NO_SVA
  cim_ctrl_sva #(.ROWS(ROWS), .COLS(COLS)) u_sva (
    .clk, .rst, .cmd_valid, .cmd_ready, .cmd_op, .cmd_fn, .cmd_tsrc, .cmd_msrc, .cmd_imm,
    .cmd_a, .cmd_b, .cmd_d, .cmd_data, .cmd_mask, .rsp_valid, .rsp_ready, .rsp_data,
    .rsp_err, .pre_en, .wl_a_en, .wl_b_en, .wl_wmode, .sae, .we, .wl_a_addr, .wl_b_addr,
    .ck_res, .ck_car, .ck_tag, .fails);
`else
  assign fails = 0;
`endif

  // array activity between command acceptance and its response
  int activity = 0, cycles = 0;
  always @(posedge clk) begin
    cycles <= cycles + 1;
    if (cmd_valid && cmd_ready) activity <= 0;
    else if (pre_en || wl_a_en || wl_b_en || sae || we || ck_res || ck_car || ck_tag)
      activity <= activity + 1;
  end

  int bp = 0, seed = 1, fin, fout, n, idx = 0, nrsp = 0, gap, busy_cycles = 0;
  string cmds, out;
  int op, fn, tsrc, msrc_i, imm, a, b, d;
  logic [COLS-1:0] data, mask;

  initial begin int lim; lim = 2000000; void'($value$plusargs("maxcyc=%d", lim));
    #(2 * lim); $display("WATCHDOG: cycle limit reached"); $fdisplay(fout, "S WATCHDOG"); $fclose(fout); $finish; end

  always @(posedge clk) begin
    if (!rst) rsp_ready <= ($urandom_range(0, 99) >= bp);
    if (busy) busy_cycles <= busy_cycles + 1;
  end

  int naccept = 0;
  always @(posedge clk) if (cmd_valid && cmd_ready) naccept <= naccept + 1;

  // optional control-pin trace for the transistor-level macro (scripts/v2/macro_tb.py):
  // one line per tick in which a control output changed, values stable from that tick on
  int fctl = 0, tick = 0;
  string ctl;
  logic [1023:0] last = '1, now;
  always @(negedge clk) if (fctl != 0) begin
    now = {pre_en, wl_a_en, 8'(wl_a_addr), wl_b_en, 8'(wl_b_addr), wl_wmode, sae, fsel, ck_res,
           ck_car, car_clr, ck_tag, we, wsrc, msrc, 256'(wdata), 256'(wmask)};
    if (now != last)
      $fdisplay(fctl, "T %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %0d %h %h", tick,
                pre_en, wl_a_en, wl_a_addr, wl_b_en, wl_b_addr, wl_wmode, sae, fsel, ck_res,
                ck_car, car_clr, ck_tag, we, wsrc, msrc, wdata, wmask);
    last = now;
  end
  always @(posedge clk) begin
    tick <= tick + 1;
    if (fctl != 0 && rsp_valid && rsp_ready) $fdisplay(fctl, "C %0d %0d", tick, nrsp);
  end

  always @(posedge clk) if (rsp_valid && rsp_ready) begin
    $fdisplay(fout, "R %0d %0d %h %h %h %h %0d", nrsp, rsp_err, rsp_data, res_q, car_q, tag_q, activity);
    nrsp <= nrsp + 1;
  end

  initial begin
    if (!$value$plusargs("cmds=%s", cmds)) $fatal(1, "need +cmds=");
    if (!$value$plusargs("out=%s", out)) $fatal(1, "need +out=");
    void'($value$plusargs("bp=%d", bp));
    void'($value$plusargs("seed=%d", seed));
    void'($value$plusargs("tpre=%d", t_pre)); void'($value$plusargs("tdev=%d", t_dev));
    void'($value$plusargs("tsa=%d", t_sa));   void'($value$plusargs("twr=%d", t_wr));
    void'($value$plusargs("tgap=%d", t_gap));
    void'($urandom(seed));
    if ($value$plusargs("ctl=%s", ctl)) fctl = $fopen(ctl, "w");
    fin = $fopen(cmds, "r"); fout = $fopen(out, "w");
    repeat (3) @(posedge clk);
    rst <= 0;
    while (!$feof(fin)) begin
      n = $fscanf(fin, "%d %d %d %d %d %d %d %d %h %h\n", op, fn, tsrc, msrc_i, imm, a, b, d, data, mask);
      if (n == 10) begin
      gap = (bp > 0) ? $urandom_range(0, 3) : 0;
      repeat (gap) @(negedge clk);
      @(negedge clk);
      cmd_valid <= 1; cmd_op <= op[3:0]; cmd_fn <= fn[2:0]; cmd_tsrc <= tsrc[1:0];
      cmd_msrc <= msrc_i[1:0]; cmd_imm <= imm[0]; cmd_a <= a[RW-1:0]; cmd_b <= b[RW-1:0];
      cmd_d <= d[RW-1:0]; cmd_data <= data; cmd_mask <= mask;
      idx++;
      @(negedge clk);
      while (naccept < idx) @(negedge clk);  // handshake counted at the rising edge
      cmd_valid <= 0;
      while (nrsp < idx) @(negedge clk);     // wait for this command's response
      end
    end
    repeat (4) @(posedge clk);
    for (int r = 0; r < ROWS; r++) $fdisplay(fout, "M %0d %h", r, u_macro.mem[r]);
    $fdisplay(fout, "S commands=%0d responses=%0d proto_err=%0d sva_fails=%0d error=%0d cycles=%0d busy_cycles=%0d",
              idx, nrsp, proto_err, fails, error, cycles, busy_cycles);
    $fclose(fout);
    if (fctl != 0) $fclose(fctl);
    $finish;
  end
endmodule
