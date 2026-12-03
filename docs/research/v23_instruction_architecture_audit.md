# V2.3 instruction / architecture audit (brief §3)

Sources read: `cim/v2/isa.py`, `rtl/cim_defs.svh`, `rtl/cim_ctrl.sv` (V2 ISA, synthesizable controller),
`cim/v21/machine.py`, `cim/v21/kernels.py` (V2.1 functional model = the ISA the transistor-level macro executes),
`scripts/v21/macro21.py` (`schedule()`: the per-tick control sequence that drives the SPICE macro),
`spice/v21/column_v21.spice`, `spice/v21/datapath_v21.spice`. Costs: `characterization/v21_primitive_costs_{tt,ss}64.csv`.

## 1. Two ISAs, one datapath

| layer | ISA | where | status |
|---|---|---|---|
| V2 | NOP READ WRITE LOGIC ADD_BIT CARRY_SET CARRY_GET TAG_SET WRITEBACK RESET MOVE BROADCAST; fn AND OR NOR NAND XOR XNOR NOT COPY; TAG src LOGIC/ZERO/ONE/CARRY; mask src ALL/CMD/TAG | `cim/v2/isa.py`, `rtl/cim_ctrl.sv` (RTL + SVA) | RTL simulated / formally asserted against the V2 behavioural macro; **not** the transistor-level column of V2.1/V2.2 |
| V2.1 | WRITE, WB, OP2(a,b,fn,mode), OPR(b,fn,mode), READ, LOCAL(dest,src); fn = 4-bit truth table; mode logic/tag/add/sub/cmp/cmpsub | `cim/v21/machine.py`, `scripts/v21/macro21.py` | executed by the transistor-level 16×64 / 32×64 macros (V2.1/V2.2) |

The V2.1 ISA is the physically verified one; the V2 RTL is the earlier controller whose interface (valid/ready, one
response per command, error codes, mask sources) is reused by the frozen interface (`v23_final_architecture.md`).
Mapping: LOGIC/ADD_BIT/TAG_SET(LOGIC) → OP2 (mode logic/add/tag); READ → READ; WRITEBACK → WB; WRITE/BROADCAST → WRITE;
CARRY_SET(imm=0) → LOCAL CAR 0/1; CARRY_GET → LOCAL RES CAR; TAG_SET(CARRY) → LOCAL TAG CAR; RESET → 3× LOCAL;
**MOVE = sense micro-cycle + write micro-cycle in one command** (RTL `second` flag) — the RTL already contains the
staged sense→write fused command that architecture B (`v23_local_state_optimization.md`) generalizes.
V2.1 additions not in V2: native SUB / CMPSUB (operand-B inversion in carry21 via k2/k3), 16-function LUT, OPR (RES
as operand A).

## 2. Datapath (I+ = `col_i21fb`, per column)

```
            left WL (port A) ──┐     ┌── right WL (port B)          split-WL 6T, 64 rows
                         BL ───┤cell ├─── BLB
                          │                │
                 SA1 (BL vs Vref)   SA2 (BLB vs Vref)     single-ended StrongARM, Vref = 0.70 VDD
                   a = NOT row_a      b = row_b ...       (two single-row reads in one sensing)
                          │                │
          RES ──► amux21 (A = SA1 | RES : selr)            [OPR only]
                          │                │
                       lut4 (t0..t3)  carry21 (k2,k3: B invert)
                          └──── rsel21 (arith: F or sum = P xor CAR; kk) ───► r
                                    │            │               │
                              RES dff (ck_res)  TAG dff (ck_tag) CAR latch (ck_car, cset; cout from carry21)
                                    │            │
                          wpath21: data = RES | ext (wsrc); enable = xm | TAG (mtag); web ──► BL/BLB
```

## 3. Per-instruction audit (V2.1, I+; 50 ps tick)

Sense command phase sequence (`macro21.schedule`): decode 3 → PRE 12 → PREOFF 1 → WL on (t_dev 26) → **WL off and
SAE on in the same tick** (t_sa 28) → CAP (ck_res/ck_tag) 1 → 1 → CAR strobe 1 → 2 → GAP 4 (SAE off) → RESP 1 = 80
ticks = 4.0 ns. Write: decode 3 → PRE 12 → PREOFF 1 → WEN 1 → WWL 20 → WOFF 1 → GAP 4 → RESP 1 = 43 ticks = 2.15 ns.
LOCAL: decode 3 → LSET t_lset → strobe 1 → 1 (= 0.75 ns at t_lset 10 used by the costs; 8 in the k16/8 contract).

| instruction | operands | rows / WL pattern | SA outputs used | function | reads | modifies | write | cond. | latency | senses | writes | evidence |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| OP2 a,b,fn,logic | rows a≠b, fn[3:0] | a: left WL, b: right WL, both on t_dev | SA1 (a), SA2 (b) | any f(a,b) via lut4 | – | RES | – | – | 4.0 ns | 1 | 0 | transistor-level 16/32×64 (all 4 operand combos), MC of the SA |
| OP2 …,tag | same | same | SA1, SA2 | f(a,b) | – | TAG | – | – | 4.0 | 1 | 0 | transistor-level (TAG strobe = RES strobe path) |
| OP2 a,b,add | rows | both WL | SA1, SA2 | sum = a⊕b⊕CAR, cout | CAR | RES, CAR | – | – | 4.0 | 1 | 0 | transistor-level 16/32×64 |
| OP2 …,sub | rows | both WL | SA1, SA2 (B inverted in carry21) | a + ¬b + CAR | CAR | RES, CAR | – | – | 4.0 | 1 | 0 | transistor-level |
| OP2 …,cmpsub / cmp | rows | both WL | SA1, SA2 | carry of a+¬b (+CAR) | CAR | CAR only | – | – | 4.0 | 1 | 0 | transistor-level |
| OPR b,fn,mode | row b | right WL only | SA2 | f(RES,b) (amux21 selr) | RES (+CAR) | RES / TAG (+CAR) | – | – | 4.0 | 1 | 0 | transistor-level (OPR_logic) |
| READ a,COPY/NOT,res/tag | row a | both WL of row a (both = 1) | SA1, SA2 | a or ¬a | – | RES or TAG | – | – | 4.0 | 1 | 0 | transistor-level; external data = RES (one READ + response) |
| WB d,mask | row d, mask ALL/CMD/TAG | write: both WL of d at VDD | – | – | RES, TAG (if mask TAG) | – | RES → d (masked columns untouched) | TAG / xm | 2.15 | 0 | 1 | transistor-level incl. masked (WB_masked) |
| WRITE d,data,mask | row d | both WL | – | – | ext data | – | ext → d | xm | 2.15 | 0 | 1 | transistor-level |
| LOCAL CAR,0/1 | – | none | – | – | – | CAR | – | – | 0.75 | 0 | 0 | transistor-level |
| LOCAL RES,CAR | – | none | – | – | CAR | RES | – | – | 0.75 | 0 | 0 | transistor-level; **the k16/8 timing failure** (RES←CAR setup) — `v23_instruction_timing_contract.md` |
| LOCAL TAG,CAR | – | none | – | – | CAR | TAG | – | – | 0.75 | 0 | 0 | transistor-level |
| B2: LOADA a | row a | one WL | SA (diff) | – | – | OPA | – | – | 2.8 | 1 | 0 | transistor-level |
| B2: OPB b,fn,mode | row b | one WL | SA (diff) | f(OPA,b) | OPA (+CAR) | RES/TAG/CAR | – | – | 3.25 | 1 | 0 | transistor-level |

Conditional behaviour exists in exactly one place: the write enable (`wpath21`: enable = xm when mtag = 0, TAG when
mtag = 1). Masks gate memory writes only; RES/CAR/TAG are always updated in all 64 columns (as in Wang 2020, where the
Tag latch is likewise a write enable). No instruction modifies more than one memory row; no instruction performs a
combinational read-modify-write: every write takes its data from a flip-flop (RES) or from the external bus.

## 4. State / dependency table

| state | width | written by | read by | storage | why that storage |
|---|---|---|---|---|---|
| RES | 1/col | OP2(logic/add/sub), OPR, READ(res), LOCAL RES | WB (data), OPR (operand A), external READ | 18 T TG master-slave dff | must be edge-triggered **only because of OPR**: OPR reads RES (amux21) and writes RES in the same strobe → a transparent latch would race |
| CAR | 1/col | OP2 add/sub/cmp, OPR add, LOCAL CAR | OP2/OPR arithmetic (sum, cout), LOCAL RES/TAG←CAR | 24 T (dff + set NOR + inv) | read and written by the same arithmetic command → edge-triggered is fundamental (bit-serial carry) |
| TAG | 1/col | OP2/READ(tag), LOCAL TAG | WB (mask) | 18 T dff | written only by sense/LOCAL, read only by WB (a later command) → a latch suffices |
| OPA (B2) | 1/col | LOADA | OPB | 18 T dff + inv | written and read in different commands → a latch suffices |

Read-after-write chains used by the kernels: OP2 → WB (RES), OP2 → OP2 (CAR, ripple), OP2/READ(tag) → WB masked (TAG),
OP2 → OPR → … → WB (RES feedback, only the `chain` kernel and expression evaluation), CMPSUB → LOCAL RES←CAR → WB.

## 5. Physically verified vs model-only

| item | evidence |
|---|---|
| OP2 logic / add / sub / cmpsub, OPR logic, READ, WB, WB masked, WRITE, LOCAL × 4 (I+); LOADA, OPB × 4, READ, WB, WRITE, LOCAL (B2) | transistor-level macros 16×64 (cost tables) and 32×64 (V2.2 §13), TT/SS/FF; schematic + estimated parasitics, no layout |
| 64-row column loading | reduced-column / fixture runs (V2.2, V2.3); no 64×64 full array |
| OPR add / sub | not separately measured (priced as OP2 add in the model) — model-only |
| multi-command kernels (add, sub, cmp, mul, select, min/max, accumulate, expressions) | functional model (`cim/v21`, `scripts/v23/arch23.py`) + priced per command; the 32×64 macro runs execute short programs (FA chains, masked WB, LOCAL) |
| V2 RTL controller, MOVE, error codes, valid/ready | RTL simulation + SVA (V2), not connected to the transistor-level macro |
| fused sense→write command (architecture B) | RTL MOVE has the same phase sequence; not simulated at transistor level as one command — see `v23_local_state_optimization.md` §5 |
