// Assertions for the V2 controller / macro interface (simulation only).
// Instantiate next to cim_ctrl (see rtl/tb/tb_cim.sv). Each failure increments
// `fails` so a testbench can report and fail on it.
module cim_ctrl_sva #(
  parameter int ROWS = 16,
  parameter int COLS = 8,
  parameter int RW   = (ROWS > 1) ? $clog2(ROWS) : 1
) (
  input logic            clk, rst,
  input logic            cmd_valid, cmd_ready,
  input logic [3:0]      cmd_op,
  input logic [2:0]      cmd_fn,
  input logic [1:0]      cmd_tsrc, cmd_msrc,
  input logic            cmd_imm,
  input logic [RW-1:0]   cmd_a, cmd_b, cmd_d,
  input logic [COLS-1:0] cmd_data, cmd_mask,
  input logic            rsp_valid, rsp_ready,
  input logic [COLS-1:0] rsp_data,
  input logic [2:0]      rsp_err,
  input logic            pre_en, wl_a_en, wl_b_en, wl_wmode, sae, we,
  input logic [RW-1:0]   wl_a_addr, wl_b_addr,
  input logic            ck_res, ck_car, ck_tag,
  output int             fails
);
  int nfail = 0;
  assign fails = nfail;
  wire wl_any = wl_a_en | wl_b_en;
  wire [RW+RW+COLS+COLS+12:0] cmd_bus = {cmd_op, cmd_fn, cmd_tsrc, cmd_msrc, cmd_imm,
                                         cmd_a, cmd_b, cmd_d, cmd_data, cmd_mask};
  // history (the $past values of the properties)
  logic [3:1] wl_h = '0;
  logic we_q = 1'b0, stall_rsp = 1'b0, stall_cmd = 1'b0;
  logic [COLS-1:0] rsp_data_q;
  logic [2:0] rsp_err_q;
  logic [RW+RW+COLS+COLS+12:0] cmd_bus_q;

  task automatic fail(input string msg);
    nfail++;
    $display("%t ASSERTION FAILED: %s", $time, msg);
  endtask

  always @(posedge clk) begin
    if (!rst) begin
      // conflicting controls
      a_pre_excl: assert (!(pre_en && (wl_any || sae || we))) else fail("precharge overlaps wordline/SAE/write");
      a_we_sae:   assert (!(we && sae))                        else fail("SAE during write");
      a_we_one:   assert (!(we && wl_b_en))                    else fail("two wordlines during write");
      a_sae_wl:   assert (!(sae && wl_any))                    else fail("wordline on while SAE active");
      a_wmode:    assert (!wl_a_en || (wl_wmode == we))        else fail("wordline level does not match operation");
      a_strobe:   assert (!((ck_res || ck_car || ck_tag) && (pre_en || we))) else fail("latch strobe during precharge/write");
      // illegal addresses never reach the array
      a_addr_a:   assert (!wl_a_en || 32'(wl_a_addr) < ROWS)  else fail("wordline A address out of range");
      a_addr_b:   assert (!wl_b_en || 32'(wl_b_addr) < ROWS)  else fail("wordline B address out of range");
      a_distinct: assert (!(wl_a_en && wl_b_en && wl_a_addr == wl_b_addr)) else fail("both wordlines on one row");
      // separation: a wordline rises only after >= 2 further idle cycles; the write enable
      // rises only after >= 3 cycles without any wordline (no source/destination overlap)
      a_wl_gap:   assert (!(wl_any && !wl_h[1]) || (!wl_h[2] && !wl_h[3])) else fail("unsafe wordline separation");
      a_src_dst:  assert (!(we && !we_q) || (wl_h == '0))     else fail("write enable too close to a wordline");
      // response stable while stalled
      a_rsp:      assert (!stall_rsp || (rsp_valid && rsp_data == rsp_data_q && rsp_err == rsp_err_q))
                    else fail("response changed while stalled");
      // environment rule (checks the testbench): command stable while not accepted
      a_cmd:      assert (!stall_cmd || (cmd_valid && cmd_bus == cmd_bus_q))
                    else fail("command changed while stalled");
    end
    wl_h      <= {wl_h[2:1], wl_any};
    we_q      <= we;
    stall_rsp <= !rst && rsp_valid && !rsp_ready;
    stall_cmd <= !rst && cmd_valid && !cmd_ready;
    rsp_data_q <= rsp_data; rsp_err_q <= rsp_err; cmd_bus_q <= cmd_bus;
  end
endmodule
