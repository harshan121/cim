"""V2.1 macro harness: netlist generator + micro-sequencer + golden model + measurements for the
V2.1 candidates (I_lut, I+, I_direct, conventional B2) on physically instantiated arrays.

Generator (build):
  * R x C explicit cells: sram6t_split (I candidates) or sram6t (conventional B2)
  * per-row RC bitlines, per-column RC wordlines (+ optional virtual columns, screening only)
  * row selection: existing 2-bit predecoders; dual-port row gates (I: XRS / XRR as in the
    validated macro) or single-port row gates (B2)
  * wordline driver: wldrv_dual (as validated) or wldrv2 (4 T full-VDD driver)
  * control distribution: flat (one cbuf per net, as validated) or hierarchical (global driver ->
    distributed RC trunk -> one local buffer per group of `group` columns -> local net)
  * per-block supplies (cells, precharge, SA, logic, carry, result select, operand mux, latches,
    write control, write drivers, wordline drivers, row gates, predecoders, global / local buffers,
    Vref)
Sequencer: per-tick control states with the measured controller phase structure (3 ticks
accept/decode, PRE t_pre, PREOFF 1, WL t_dev, SAE t_sa, CAP 1, REL t_gap, GAP t_gap, RESP 1;
writes: PRE, PREOFF, WEN 1, WWL t_wr, WOFF 1, GAP, RESP; local: t_lset + LATCH 1 + RESP 1).
The control stimulus is ideal (PWL, 20 ps edges, 0.5 ns strobes) at the input of the first
buffer stage: the controller and timing generator are NOT simulated; their energy is excluded.

Commands (tuples):
  ("WRITE", d, bits, mask)          mask None | tuple | "TAG"
  ("WB", d, mask)                   write RES back
  ("OP2", a, b, fn, mode)           I: one access (row a on BL, row b on BLB); B2: LOADA a + OP b
  ("OPR", b, fn, mode)              operand A = RES (feedback), B = row b (I+, B2)
  ("READ", a)                       RES <- M[a]
  ("LOCAL", dest, src)              dest RES | TAG | CAR ; src CAR | 0 | 1 (CAR: 0 / 1 only)
  fn: AND OR XOR XNOR NAND NOR ANDN (A.~B) ... or 4-bit truth table int T (F = T[2A+B])
  mode: logic (RES <- F) | tag (TAG <- F) | add | sub (RES <- SUM, CAR <- COUT) | cmp / cmpsub
        (CAR only, no RES strobe)
"""
import json
import os
import sys
from dataclasses import dataclass, field, asdict

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(REPO, "scripts"))
sys.path.insert(0, os.path.join(REPO, "scripts", "v2"))
import simlib as S                                  # noqa: E402

PAR = json.load(open(os.path.join(REPO, "characterization", "parasitics.json")))
SEG = PAR["per_segment"]
VREFD = PAR["vref_distribution"]
LIBS = ["cells/sram_6t.spice", "periphery/precharge.spice", "periphery/wordline_driver.spice",
        "periphery/write_driver.spice", "periphery/sense_amp.spice", "periphery/row_select.spice",
        "periphery/ctrl_buffer.spice", "periphery/vref_dist.spice", "compute/boolean_logic.spice",
        "compute/full_adder.spice", "compute/column_latches.spice", "v21/datapath_v21.spice",
        "v21/column_v21.spice", "v21/rows_v21.spice", "column/column_unit_v2r.spice", "audit/column_unit_audit.spice"]
IREF_SEL = ["sel_and", "sel_nor", "sel_or", "sel_nand", "sel_xor", "sel_xnor", "sel_sum"]
FN = {"AND": 0b1000, "ANDN": 0b0100, "NANDN": 0b1011, "XOR": 0b0110, "XNOR": 0b1001, "OR": 0b1110,
      "NOR": 0b0001, "NAND": 0b0111, "A": 0b1100, "NOTA": 0b0011, "B": 0b1010, "NOTB": 0b0101,
      "ZERO": 0, "ONE": 0b1111}
WIRE_R_PER_UM = 0.088 / 0.2          # Metal2-5 88 mOhm/sq, 0.2 um wide (parasitics.json sources)
WIRE_C_PER_UM = 0.15e-15
COL_PITCH_UM = 2.4
RAILS = ["Vcell", "Vpre", "Vsa", "Vlog", "Vcar", "Vrsel", "Vamux", "Vlat", "Vwc", "Vddw", "Vwldrv",
         "Vrow", "Vdec", "Vcbg", "Vcbl", "Vref"]


@dataclass
class Cfg:
    arch: str = "i21"                 # iref | i21 | i21fb | i21d | conv21
    rows: int = 16
    cols: int = 4
    corner: str = "tt"
    vdd: float = 1.2
    temp: float = 27
    vref_ratio: float = 0.70
    t_pre: int = 12
    t_dev: int = 26
    t_sa: int = 28
    t_wr: int = 20
    t_gap: int = 4
    t_lset: int = 8
    t_lpost: int = 0                  # V2.1 control study: extra ticks after a local-transfer strobe (default 0 = unchanged)
    gchain: tuple = ()                # V2.2 prep: global driver as an inverter chain (NMOS um, PMOS 2x), e.g. G1 (1.2, 6.432);
                                      # () = the validated cbuf (default). pchb (inverting) gets one extra leading stage.
    feed: str = "end"                 # V2.2 prep: "end" (validated) | "centre" (root between groups ng/2-1 and ng/2)
    wl_w1n: float = 0.0               # V2.2 prep: wldrv2 first-stage widths (0 = subcircuit default, as validated)
    wl_w1p: float = 0.0
    t_carq: int = 0                   # V2.1 study: extra ticks before the CAR strobe of arithmetic sense commands (default 0)
    t_spost: int = 0                  # V2.1 study: extra ticks at the end of a sense command (default 0 = unchanged)
    t_wpre: int = -1                  # V2.1 study: precharge ticks before WRITE / WB (-1 = t_pre, i.e. unchanged)
    t_sa_load: int = 0                # B2 LOADA capture window (0: = t_sa)
    tick: float = 50e-12
    edge: float = 20e-12
    strobe_w: float = 0.5e-9
    wl_driver: str = "dual"           # dual | inv2
    wl_wp: float = 3.0
    wl_wn: float = 1.5
    group: int = 0                    # 0: flat control buffers (validated style); else columns per local buffer
    gbuf_wn: float = 0.6              # global (or flat) control buffer final NMOS width (um); P = 2x
    lbuf_wn: float = 0.6              # local buffer final NMOS width (um)
    virtual_cols: int = 0             # extra lumped wordline load (screening only)
    read_single: bool = False         # i21fb: READ as single-operand access (right WL + SA2 only, T = B)
    # ---- V2.3 options (defaults keep every V2.1 / V2.2 netlist and schedule byte-identical)
    rowctl: str = "W0"                # W0 as built | W5: static predecoded row select + 16-row group-gated enable at
                                      # the WL driver (spice/v23/rowctl_v23.spice wldrv_g), resized global enable
                                      # buffers, aen / ben trunk RC; single-row access drives both ports' addresses
    t_wo: int = 0                     # sense: ticks between the WL-enable fall and SAE (V2.3: WL off before SAE)
    t_gw: int = -1                    # write: GAP ticks after WOFF (-1 = t_gap); V2.3: WL far end off before next PRE
    fuse: bool = False                # V2.3 architecture B: a sense command producing RES followed by WB executes as
                                      # one staged command (no SAE-off gap / RESP / WB decode between them)
    t_wsu: int = 0                    # V2.3: extra ticks between a LOCAL RES strobe and a fused write's precharge
    wpd: float = 0.30e-6
    wpu: float = 0.15e-6
    wax: float = 0.15e-6

    @property
    def split(self):
        return self.arch != "conv21"


def ctrl_nets(cfg):
    if cfg.arch == "iref":
        return ["pchb", "sae", "pair", "ck_res", "ck_car", "clr", "ck_tag", "we", "wsrc", "mtag"] + IREF_SEL
    common = ["pchb", "arith", "arithb", "kk", "ck_res", "ck_car", "cset", "ck_tag", "wsrc", "wsrcb",
              "mtag", "mtagb", "web"]
    if cfg.arch == "i21d":
        return common + ["sae1", "sae2", "sg", "sp", "so"]
    t = ["t0", "t1", "t2", "t3", "k2", "k3"]
    if cfg.arch == "i21":
        return common + ["sae1", "sae2"] + t
    if cfg.arch == "i21fb":
        return common + ["sae1", "sae2", "selr", "selrb"] + t
    return common + ["sae", "selr", "selrb", "ck_opa"] + t


def groups(nbits):
    g, k = [], 0
    while k < nbits:
        g.append(list(range(k, min(k + 2, nbits))))
        k += 2
    return g


def addr_bits(rows):
    return max(1, (rows - 1).bit_length())


# ------------------------------------------------------------------------------------ build
def control_tree(cfg, a, nets=None):
    """Control distribution (flat or hierarchical), exactly as used by build(). Returns
    colnet: (net, col) -> node name seen by the column. Shared with the reduced circuits
    (scripts/v21/ctrl)."""
    C = cfg.cols
    nets = ctrl_nets(cfg) if nets is None else nets
    gw, lw = cfg.gbuf_wn, cfg.lbuf_wn
    colnet = {}                                  # (net, col) -> node name seen by the column
    for n in nets:
        drv = "cbufi" if n == "pchb" else "cbuf"
        src = f"in_{n}"
        if not cfg.group:
            a(f"XG_{n} {src} {n} vcbg 0 {drv} wn={gw}u wp={2 * gw}u")
            for c in range(C):
                colnet[(n, c)] = n
            continue
        ng = (C + cfg.group - 1) // cfg.group
        if not cfg.gchain:
            a(f"XG_{n} {src} {n}_t0 vcbg 0 cbuf wn={gw}u wp={2 * gw}u")
        else:                                    # G1: inverter chain (scal21 'gle'); pchb keeps its inversion
            st = ((cfg.gchain[0] / 2,) if n == "pchb" else ()) + tuple(cfg.gchain)
            prv = src
            for k, wn in enumerate(st):
                nxt = f"{n}_t0" if k == len(st) - 1 else f"{n}_gm{k}"
                a(f"XG_{n}_{k} {prv} {nxt} vcbg 0 inv wn={wn:.3f}u wp={2 * wn:.3f}u")
                prv = nxt
        seg_um = cfg.group * COL_PITCH_UM
        prev = f"{n}_t0"
        h = ng // 2
        for g in range(ng):
            if cfg.feed == "centre" and ng > 1:  # scal21 'ctr': half segment from the root to groups h-1 and h
                tap = f"{n}_c{g}"
                if g in (h, h - 1):
                    nb, r_, c_ = f"{n}_t0", WIRE_R_PER_UM * seg_um / 2, WIRE_C_PER_UM * seg_um / 2
                else:
                    nb = f"{n}_c{g + 1}" if g < h else f"{n}_c{g - 1}"
                    r_, c_ = WIRE_R_PER_UM * seg_um, WIRE_C_PER_UM * seg_um
                a(f"RT_{n}_{g} {nb} {tap} {r_:.3f}")
                a(f"CT_{n}_{g} {tap} 0 {c_:.4e}")
            else:
                tap = f"{n}_t{g}"
                if g:
                    a(f"RT_{n}_{g} {prev} {tap} {WIRE_R_PER_UM * seg_um:.3f}")
                    a(f"CT_{n}_{g} {tap} 0 {WIRE_C_PER_UM * seg_um:.4e}")
                prev = tap
            ln = f"{n}_g{g}"
            ldrv = "cbufi" if n == "pchb" else "cbuf"
            a(f"XL_{n}_{g} {tap} {ln}_d vcbl 0 {ldrv} wn={lw}u wp={2 * lw}u")
            # local net: half the group wire as a series R, the wire C at the far end
            a(f"RL_{n}_{g} {ln}_d {ln} {WIRE_R_PER_UM * seg_um / 2:.3f}")
            a(f"CL_{n}_{g} {ln} 0 {WIRE_C_PER_UM * seg_um:.4e}")
            for c in range(g * cfg.group, min(C, (g + 1) * cfg.group)):
                colnet[(n, c)] = ln
    # flat: lumped wire of the whole row width on every net
    if not cfg.group:
        for n in nets:
            a(f"CW_{n} {n} 0 {WIRE_C_PER_UM * C * COL_PITCH_UM:.4e}")
    return colnet


def build(cfg, stim, ic_mem, ic_latch=None):
    L = []
    a = L.append
    vdd = cfg.vdd
    for r in RAILS:
        v = round(cfg.vref_ratio * vdd, 4) if r == "Vref" else vdd
        a(f"{r} {r.lower()} 0 {v}")
    for sig, pw in stim.items():
        a(f"Vin_{sig} in_{sig} 0 {pw}")
    C, R = cfg.cols, cfg.rows
    # ---- control distribution
    colnet = control_tree(cfg, a)
    # ---- row selection
    nb = addr_bits(R)
    gs = groups(nb)
    assert len(gs) <= 3, "row gates exist for <= 3 predecode groups (<= 64 rows)"
    w5 = cfg.rowctl == "W5"
    ports = ("a", "b") if cfg.split else ("a",)
    if w5:
        for en in (("aen", "ben") if cfg.split else ("aen",)):
            a(f"XB_{en} in_{en} {en} vcbg 0 cbuf wn=4.8u wp=9.6u")
    else:
        a("XB_aen in_aen aen vcbg 0 cbuf wn=1.2u wp=2.4u")
    if cfg.split and not w5:
        a("XB_ben in_ben ben vcbg 0 cbuf wn=1.2u wp=2.4u")
        a("XB_both in_both both vcbg 0 cbuf")
        a("XAB1 aen both aenbn vrow 0 nand2")
        a("XAB2 aenbn aenb vrow 0 inv wn=1.2u wp=2.4u")
    for port in ports:
        for gi, g in enumerate(gs):
            outs = " ".join(f"y{port}{gi}_{i}" for i in range(1 << len(g)))
            ins = " ".join(f"in_{port}{k}" for k in g)
            a(f"XPD{port}{gi} {ins} vdec {outs} vdec 0 {'pdec2' if len(g) == 2 else 'pdec1'}")
    rw, cw = SEG["wl_r_ohm_per_col"], SEG["wl_c_fF_per_col"] * 1e-15
    gate = SEG["wl_gate_c_fF_per_col"] / (2 if cfg.split else 1)
    if w5:
        # enable trunks along the rows (rowctl23 wire model) and one gated local enable per group of rows that share
        # the top predecoder output: eg = INV(NAND2(group select, enable)), inverter scaled with the group size
        top, gt = len(gs) - 1, gs[-1]
        gsz = 1 << gt[0]
        eg = {}
        for port in ports:
            en = "aen" if port == "a" else "ben"
            prev = en
            for r in range(R):
                a(f"R{en}t{r} {prev} {en}t{r} {1.2 * 0.44}")
                a(f"C{en}t{r} {en}t{r} 0 {1.2 * 0.15e-15}")
                prev = f"{en}t{r}"
            for g0 in range(0, R, gsz):
                k = (g0 >> gt[0]) & ((1 << len(gt)) - 1)
                lw = 1.2 * gsz / 8
                tap = f"{en}t{min(R - 1, g0 + gsz // 2 - 1)}"
                a(f"XLG{port}{g0} y{port}{top}_{k} {tap} {en}gn{g0} vrow 0 nand2w wn=1.2u wp=1.2u")
                a(f"XLB{port}{g0} {en}gn{g0} {en}g{g0} vrow 0 inv wn={lw:.1f}u wp={2 * lw:.1f}u")
                for r in range(g0, min(R, g0 + gsz)):
                    eg[(port, r)] = f"{en}g{g0}"
    for r in range(R):
        la = [f"ya{gi}_{(r >> g[0]) & ((1 << len(g)) - 1)}" for gi, g in enumerate(gs)]
        lb = [f"yb{gi}_{(r >> g[0]) & ((1 << len(g)) - 1)}" for gi, g in enumerate(gs)]
        if w5:
            a(f"XSA{r} {' '.join(la)} one sa{r} vrow 0 rowsp{len(gs)}")
            lines = [(f"sa{r}", eg[("a", r)], f"wl{r}")]
            if cfg.split:
                a(f"XSB{r} {' '.join(lb)} one sb{r} vrow 0 rowsp{len(gs)}")
                lines.append((f"sb{r}", eg[("b", r)], f"wlr{r}"))
            for sel, egn, wln in lines:
                a(f"XWD_{wln} {sel} {egn} {wln} vwldrv 0 wldrv_g wp={cfg.wl_wp}u wn={cfg.wl_wn}u")
                prev = wln
                for c in range(C):
                    a(f"RW{wln}_{c} {prev} {wln}_{c} {rw}")
                    a(f"CW{wln}_{c} {wln}_{c} 0 {cw}")
                    prev = f"{wln}_{c}"
                if cfg.virtual_cols:
                    nv = cfg.virtual_cols
                    a(f"RWV{wln} {prev} {wln}_v {rw * nv}")
                    a(f"CWV{wln} {wln}_v 0 {nv * (gate + SEG['wl_c_fF_per_col']) * 1e-15}")
            continue
        if cfg.split:
            a(f"XRS{r} {' '.join(la)} aen {' '.join(lb)} 0 rs{r} vrow 0 rowsel{len(gs)}e")
            a(f"XRR{r} {' '.join(la)} aenb {' '.join(lb)} ben rsr{r} vrow 0 rowsel{len(gs)}e")
            lines = ((f"rs{r}", f"wl{r}"), (f"rsr{r}", f"wlr{r}"))
        else:
            a(f"XRS{r} {' '.join(la)} aen rs{r} vrow 0 rowsp{len(gs)}")
            lines = ((f"rs{r}", f"wl{r}"),)
        for rsn, wln in lines:
            if cfg.wl_driver == "dual":
                a(f"XWD_{wln} {rsn} one {wln} vwldrv vwldrv 0 wldrv_dual wp={cfg.wl_wp}u wn={cfg.wl_wn}u")
            else:
                w1 = f" w1n={cfg.wl_w1n}u w1p={cfg.wl_w1p}u" if cfg.wl_w1n else ""
                a(f"XWD_{wln} {rsn} {wln} vwldrv 0 wldrv2 wp={cfg.wl_wp}u wn={cfg.wl_wn}u{w1}")
            prev = wln
            for c in range(C):
                a(f"RW{wln}_{c} {prev} {wln}_{c} {rw}")
                a(f"CW{wln}_{c} {wln}_{c} 0 {cw}")
                prev = f"{wln}_{c}"
            if cfg.virtual_cols:
                nv = cfg.virtual_cols
                a(f"RWV{wln} {prev} {wln}_v {rw * nv}")
                a(f"CWV{wln} {wln}_v 0 {nv * (gate + SEG['wl_c_fF_per_col']) * 1e-15}")
    a(f"Vone one 0 {vdd}")                       # wmode = 1 of wldrv_dual: full-VDD level
    # ---- array, bitlines, Vref, columns
    cell = f"wpd={cfg.wpd} wpu={cfg.wpu} wax={cfg.wax} l=0.13e-6"
    rb, cb = SEG["bl_r_ohm_per_row"], SEG["bl_c_fF_per_row"] * 1e-15
    if cfg.split:
        a(f"Rvpin vref vref_r {VREFD['r_pin_ohm']}")
    vprev = "vref_r"
    for c in range(C):
        for line in ("bl", "blb"):
            prev = f"{line}{c}"
            for r in range(R):
                a(f"R{line}{c}_{r} {prev} {line}{c}_{r} {rb}")
                a(f"C{line}{c}_{r} {line}{c}_{r} 0 {cb}")
                prev = f"{line}{c}_{r}"
        for r in range(R):
            if cfg.split:
                a(f"XC{r}_{c} bl{c}_{r} blb{c}_{r} wl{r}_{c} wlr{r}_{c} q{r}_{c} qb{r}_{c} vcell 0 sram6t_split {cell}")
            else:
                a(f"XC{r}_{c} bl{c}_{r} blb{c}_{r} wl{r}_{c} q{r}_{c} qb{r}_{c} vcell 0 sram6t {cell}")
        cn = lambda n: colnet[(n, c)]
        tail = (f" ck_res ck_car cset ck_tag in_ext{c} in_xm{c} wsrc wsrcb mtag mtagb web f{c} r{c} res{c} car{c}"
                f" tag{c} wen{c}")
        tail = " ".join(cn(t) if (t, c) in colnet else t for t in tail.split())
        if cfg.split:
            a(f"XVT{c} {vprev} vref{c} 0 vref_tap rseg={VREFD['r_per_column_ohm']} "
              f"wd={VREFD['decap_nmos_w_um']}u ld={VREFD['decap_nmos_l_um']}u")
            vprev = f"vref{c}"
        if cfg.arch == "iref":
            # validated column_unit_v2r (audit copy: identical devices, split supply pins)
            sel = " ".join(cn(x) for x in IREF_SEL)
            a(f"XU{c} bl{c} blb{c} {cn('pchb')} {cn('sae')} vref{c} {cn('pair')} {sel} {cn('ck_res')} {cn('ck_car')} "
              f"{cn('clr')} {cn('ck_tag')} {cn('we')} {cn('wsrc')} {cn('mtag')} in_ext{c} in_xm{c} s_and{c} s_nor{c} "
              f"r{c} res{c} car{c} tag{c} wen{c} vpre vsa vlog vddw 0 vpre vamux vcar vlog vlat vwc column_unit_v2r_audit")
        elif cfg.arch == "i21":
            a(f"XU{c} bl{c} blb{c} {cn('pchb')} {cn('sae1')} {cn('sae2')} vref{c} {cn('t0')} {cn('t1')} {cn('t2')} "
              f"{cn('t3')} {cn('k2')} {cn('k3')} {cn('arith')} {cn('arithb')} {cn('kk')} {tail} "
              f"vpre vsa vlog vcar vrsel vlat vwc vddw 0 col_i21")
        elif cfg.arch == "i21fb":
            a(f"XU{c} bl{c} blb{c} {cn('pchb')} {cn('sae1')} {cn('sae2')} vref{c} {cn('t0')} {cn('t1')} {cn('t2')} "
              f"{cn('t3')} {cn('k2')} {cn('k3')} {cn('arith')} {cn('arithb')} {cn('kk')} {cn('selr')} {cn('selrb')} "
              f"{tail} vpre vsa vlog vcar vrsel vamux vlat vwc vddw 0 col_i21fb")
        elif cfg.arch == "i21d":
            a(f"XU{c} bl{c} blb{c} {cn('pchb')} {cn('sae1')} {cn('sae2')} vref{c} {cn('sg')} {cn('sp')} {cn('so')} "
              f"{cn('arith')} {cn('arithb')} {cn('kk')} {tail} vpre vsa vlog vcar vrsel vlat vwc vddw 0 col_i21d")
        else:
            a(f"XU{c} bl{c} blb{c} {cn('pchb')} {cn('sae')} {cn('t0')} {cn('t1')} {cn('t2')} {cn('t3')} {cn('k2')} "
              f"{cn('k3')} {cn('arith')} {cn('arithb')} {cn('kk')} {cn('selr')} {cn('selrb')} {cn('ck_opa')} {tail} "
              f"vpre vsa vlog vcar vrsel vamux vlat vwc vddw 0 col_conv21")
    ics = []
    for (r, c), b in ic_mem.items():
        ics += [f"v(q{r}_{c})={vdd * b}", f"v(qb{r}_{c})={vdd * (1 - b)}"]
    for c in range(C):
        ics += [f"v(bl{c})={vdd}", f"v(blb{c})={vdd}"]
        for n, b in (ic_latch or {"res": 0, "car": 0, "tag": 0}).items():
            ics.append(f"v({n}{c})={vdd * b}")
    a(".ic " + " ".join(ics))
    return "\n".join(L)


# ------------------------------------------------------------------------------------ sequencer
def truth(fn):
    return fn if isinstance(fn, int) else FN[fn or "ZERO"]


def expand(cfg, prog):
    """Conventional B2 executes a two-memory-operand OP2 as LOADA a + OP(b) with A = OPA."""
    out = []
    for p in prog:
        if p[0] == "OP2" and cfg.arch == "conv21":
            out += [("LOADA", p[1]), ("OPB", p[2], p[3], p[4])]
        else:
            out.append(p)
    return out


def schedule(cfg, prog):
    """-> list of per-tick states, list of (start, end) tick windows, expanded program."""
    nb = addr_bits(cfg.rows)
    nets = ctrl_nets(cfg)
    base = {n: 0 for n in nets}
    # "pchb" in the per-tick states is the precharge ENABLE (active high): it drives the inverting
    # buffer (cbufi) whose output is the active-low pchb of the columns, as in the validated macro.
    base.update({"pchb": 0, "arithb": 1, "selrb": 1, "wsrcb": 1, "mtagb": 1, "web": 1, "aen": 0, "ben": 0, "both": 1})
    base.update({f"a{b}": 0 for b in range(nb)})
    base.update({f"b{b}": 0 for b in range(nb)})
    base.update({f"ext{c}": 0 for c in range(cfg.cols)})
    base.update({f"xm{c}": 1 for c in range(cfg.cols)})
    ticks, wins = [], []
    xp = expand(cfg, prog)
    cur = dict(base)

    def emit(n, **chg):
        cur.update(chg)
        for _ in range(n):
            ticks.append(dict(cur))

    def addr(port, r):
        return {f"{port}{b}": (r >> b) & 1 for b in range(nb)}

    def fnset(fn, mode):
        T = truth(fn)
        if mode in ("add", "cmp"):
            T, k = FN["XOR"], (0, 1)
        elif mode in ("sub", "cmpsub"):
            T, k = FN["XNOR"], (1, 0)
        else:
            k = (0, 0)
        d = {}
        if cfg.arch == "i21d":
            add = mode in ("add", "cmp")
            d.update({"sg": int(fn in ("AND", "NAND", "A", "NOTA") and not add),
                      "sp": int(fn in ("XOR", "XNOR") or add),
                      "so": int(fn in ("OR", "NOR") and not add),
                      "kk": int(fn in ("NAND", "NOR", "XNOR", "NOTA") and not add)})
        else:
            d.update({f"t{i}": (T >> i) & 1 for i in range(4)})
            d.update({"k2": k[0], "k3": k[1], "kk": 0})
        ar = int(mode in ("add", "sub"))
        d.update({"arith": ar, "arithb": 1 - ar})
        return d

    w5 = cfg.rowctl == "W5" and cfg.split

    def makes_res(q):
        if q[0] == "OP2":
            return q[4] in ("logic", "add", "sub")
        if q[0] == "OPR":
            return q[3] in ("logic", "add", "sub")
        if q[0] == "READ":
            return not (len(q) > 3 and q[3] == "tag")
        return q[0] == "LOCAL" and q[1] == "RES"
    fused = {i for i in range(1, len(xp)) if cfg.fuse and xp[i][0] == "WB" and makes_res(xp[i - 1])}
    for i_, p in enumerate(xp):
        start = len(ticks)
        op = p[0]
        fuse_next = (i_ + 1) in fused
        if op == "READ" and cfg.arch == "i21fb" and cfg.read_single:
            # same architectural READ, executed as A = RES, B = row (one wordline, SA2), F = B / NOT B
            un = p[2] if len(p) > 2 else "COPY"
            dest = "tag" if len(p) > 3 and p[3] == "tag" else "logic"
            p = ("OPR", p[1], "B" if un == "COPY" else "NOTB", dest)
            op = "OPR"
        if cfg.arch == "iref":
            _iref(cfg, p, emit, addr)
            wins.append((start, len(ticks) - 1))
            continue
        if op in ("WRITE", "WB"):
            d = p[1]
            mask = p[3] if op == "WRITE" else p[2]
            cols = range(cfg.cols)
            ext = {f"ext{c}": (p[2][c] if op == "WRITE" else 0) for c in cols}
            if mask == "TAG":
                xm, mt = {f"xm{c}": 1 for c in cols}, 1
            else:
                xm, mt = {f"xm{c}": (1 if mask is None else mask[c]) for c in cols}, 0
            w = {"wsrc": int(op == "WRITE"), "wsrcb": int(op != "WRITE"), "mtag": mt, "mtagb": 1 - mt, "both": 1}
            if w5:
                w.update(addr("b", d))
            wpre = cfg.t_pre if cfg.t_wpre < 0 else cfg.t_wpre
            if i_ in fused:              # staged write part of a fused command: controls set at the precharge start
                off = {k: 0 for k in ("sae1", "sae2", "sae") if k in base}
                emit(max(1, wpre), pchb=1, **off, **ext, **xm, **w, **addr("a", d))
            else:
                emit(3, **ext, **xm, **w, **addr("a", d))
                if wpre:
                    emit(wpre, pchb=1)
            emit(1, pchb=0)
            emit(1, web=0)
            emit(cfg.t_wr, aen=1, **({"ben": 1} if w5 else {}))
            emit(1, aen=0, **({"ben": 0} if w5 else {}))
            emit(cfg.t_gap if cfg.t_gw < 0 else cfg.t_gw, web=1)
            emit(1)
        elif op == "LOCAL":
            dest, src = p[1], p[2]
            d = {"arith": int(src == "CAR"), "arithb": int(src != "CAR"), "kk": int(src == 1)}
            if cfg.arch != "i21d":
                d.update({"t0": 0, "t1": 0, "t2": 0, "t3": 0, "k2": 0, "k3": 0})
            else:
                d.update({"sg": 0, "sp": 0, "so": 0})
            if dest == "CAR":
                d.update({"cset": int(src == 1)})
            emit(3, **d)
            emit(cfg.t_lset)
            strobe = {"RES": "ck_res", "TAG": "ck_tag", "CAR": "ck_car"}[dest]
            emit(1, **{strobe: 1})
            emit(1, **{strobe: 0, "cset": 0})
            if fuse_next:
                if cfg.t_wsu:
                    emit(cfg.t_wsu)
            elif cfg.t_lpost:
                emit(cfg.t_lpost)
        else:
            # sense commands: OP2 (I), OPR, READ, LOADA (B2), OPB (B2)
            if op == "READ":               # ("READ", a[, "COPY"|"NOT"[, "res"|"tag"]])
                un = p[2] if len(p) > 2 else "COPY"
                fn = ("A" if un == "COPY" else "NOTA") if cfg.split else ("B" if un == "COPY" else "NOTB")
                mode = "tag" if len(p) > 3 and p[3] == "tag" else "logic"
            elif op == "LOADA":
                fn, mode = "ZERO", "load"
            elif op in ("OP2",):
                fn, mode = p[3], p[4]
            else:                      # OPR (A = RES), OPB (A = OPA)
                fn, mode = p[2], p[3]
            d = fnset(fn, mode) if mode != "load" else {}
            selr = int(op == "OPR")
            if "selr" in base:
                d.update({"selr": selr, "selrb": 1 - selr})
            rows = {}
            if op == "OP2":
                rows = dict(aen=1, ben=1, both=0, **addr("a", p[1]), **addr("b", p[2]))
                sae = {"sae1": 1, "sae2": 1}
            elif op == "READ":
                rows = dict(aen=1, both=1, **addr("a", p[1]))
                if w5:                     # single-row access: the controller drives the same row on both ports
                    rows.update(ben=1, **addr("b", p[1]))
                sae = {"sae1": 1, "sae2": 1} if cfg.split else {"sae": 1}
            elif op == "LOADA":
                rows = dict(aen=1, **addr("a", p[1]))
                sae = {"sae": 1}
            elif op == "OPB":
                rows = dict(aen=1, **addr("a", p[1]))
                sae = {"sae": 1}
            else:                      # OPR: I -> port B (right wordline only), SA2 only ; B2 -> one read
                b = p[1]
                rows = dict(ben=1, both=0, **addr("b", b)) if cfg.split else dict(aen=1, **addr("a", b))
                sae = {"sae2": 1} if cfg.split else {"sae": 1}
            wl_on = {k: v for k, v in rows.items() if k in ("aen", "ben")}
            pre = {k: v for k, v in rows.items() if k not in ("aen", "ben")}
            emit(3, **d, **pre)
            emit(cfg.t_pre, pchb=1)
            emit(1, pchb=0)
            emit(cfg.t_dev, **wl_on)
            if cfg.t_wo:                   # V2.3: WL enable off, wait for the far-end WL to fall before SAE
                emit(cfg.t_wo, aen=0, ben=0)
            emit((cfg.t_sa_load or cfg.t_sa) if mode == "load" else cfg.t_sa, aen=0, ben=0, **sae)
            if mode == "load":
                st = {"ck_opa": 1}
            elif mode == "tag":
                st = {"ck_tag": 1}
            elif mode in ("cmp", "cmpsub"):
                st = {}
            else:
                st = {"ck_res": 1}
            emit(1, **st)
            emit(1, **{k: 0 for k in st})
            car = mode in ("add", "sub", "cmp", "cmpsub")
            if car and cfg.t_carq:          # V2.1 study: extra ticks before the CAR strobe (setup of the carry path)
                emit(cfg.t_carq)
            emit(1, **({"ck_car": 1} if car else {}))
            emit(cfg.t_gap - 2, ck_car=0)
            if not fuse_next:              # fused: SAE is released by the write part's first precharge tick
                emit(cfg.t_gap, **{k: 0 for k in sae})
                emit(1)
                if cfg.t_spost:
                    emit(cfg.t_spost)
        wins.append((start, len(ticks) - 1))
    return ticks, wins, xp


def _iref(cfg, p, emit, addr):
    """Validated column_unit_v2r with the validated controller's micro-cycles (rtl/cim_ctrl.sv):
    sense (pair / both, one-hot select), latch (LSET t_sa + LATCH), sense0 (virtual operands (1,1))."""
    op = p[0]
    zero_sel = {x: 0 for x in IREF_SEL}

    def sense(d, rows, wl, strobes, car):
        emit(3, **d, **rows)
        emit(cfg.t_pre, pchb=1)
        emit(1, pchb=0)
        emit(cfg.t_dev, **wl)
        emit(cfg.t_sa, aen=0, ben=0, sae=1)
        emit(1, **strobes)
        emit(1, **{k: 0 for k in strobes})
        emit(1, **({"ck_car": 1} if car else {}))
        emit(cfg.t_gap - 2, ck_car=0)
        emit(cfg.t_gap, sae=0)
        emit(1)

    def latch(d, strobes):
        emit(3, **d)
        emit(cfg.t_sa)
        emit(1, **strobes)
        emit(1, **{k: 0 for k in strobes}, clr=0)

    if op in ("WRITE", "WB"):
        mask = p[3] if op == "WRITE" else p[2]
        cols = range(cfg.cols)
        ext = {f"ext{c}": (p[2][c] if op == "WRITE" else 0) for c in cols}
        if mask == "TAG":
            xm, mt = {f"xm{c}": 1 for c in cols}, 1
        else:
            xm, mt = {f"xm{c}": (1 if mask is None else mask[c]) for c in cols}, 0
        emit(3, **ext, **xm, wsrc=int(op == "WRITE"), mtag=mt, both=1, pair=0, **addr("a", p[1]))
        emit(cfg.t_pre, pchb=1)
        emit(1, pchb=0)
        emit(1, we=1)
        emit(cfg.t_wr, aen=1)
        emit(1, aen=0)
        emit(cfg.t_gap, we=0)
        emit(1)
    elif op == "OP2":
        fn, mode = p[3], p[4]
        if mode not in ("logic", "tag", "add"):
            raise ValueError(f"iref has no native {mode}")
        sel = "sel_sum" if mode == "add" else "sel_" + fn.lower()
        st = {"ck_tag": 1} if mode == "tag" else {"ck_res": 1}
        sense({**zero_sel, sel: 1, "pair": 1, "both": 0}, dict(**addr("a", p[1]), **addr("b", p[2])),
              {"aen": 1, "ben": 1}, st, mode == "add")
    elif op == "READ":
        un = p[2] if len(p) > 2 else "COPY"
        st = {"ck_tag": 1} if len(p) > 3 and p[3] == "tag" else {"ck_res": 1}
        sense({**zero_sel, ("sel_and" if un == "COPY" else "sel_nor"): 1, "pair": 0, "both": 1}, addr("a", p[1]),
              {"aen": 1}, st, False)
    elif op == "LOCAL":
        dest, src = p[1], p[2]
        if dest == "CAR" and src == 0:
            latch({**zero_sel, "clr": 1}, {"ck_car": 1})
        elif dest == "CAR" and src == 1:
            sense({**zero_sel, "sel_sum": 1, "pair": 0, "both": 1}, {}, {}, {}, True)       # virtual (1,1): cout = 1
        elif src == "CAR":
            sense({**zero_sel, "sel_sum": 1, "pair": 0, "both": 1}, {}, {},
                  {"ck_res": 1} if dest == "RES" else {"ck_tag": 1}, False)                # sum = CAR
        else:
            sel = "sel_or" if src == 1 else "sel_and"                                      # SA idle (0,0): OR = 1, AND = 0
            latch({**zero_sel, sel: 1}, {"ck_res": 1} if dest == "RES" else {"ck_tag": 1})
    else:
        raise ValueError(f"iref does not support {op}")


PULSED = ("ck_res", "ck_car", "ck_tag", "ck_opa")


def stimulus(cfg, ticks):
    out = {}
    e, vdd = cfg.edge, cfg.vdd
    for sig in ticks[0]:
        if sig in PULSED:
            p = [(0.0, 0.0)]
            prev = 0
            for k, st in enumerate(ticks):
                if st[sig] and not prev:
                    t = max(k * cfg.tick, 2 * e)
                    p += [(t, 0.0), (t + e, vdd), (t + e + cfg.strobe_w, vdd), (t + 2 * e + cfg.strobe_w, 0.0)]
                prev = st[sig]
            out[sig] = S.pwl(p)
            continue
        p = [(0.0, vdd * ticks[0][sig])]
        last = ticks[0][sig]
        for k, st in enumerate(ticks):
            if st[sig] != last:
                t = k * cfg.tick
                p += [(t, vdd * last), (t + e, vdd * st[sig])]
                last = st[sig]
        out[sig] = S.pwl(p)
    return out


# ------------------------------------------------------------------------------------ golden
def golden(cfg, xp, ic_mem, ic_latch=None):
    C = cfg.cols
    mem = {k: v for k, v in ic_mem.items()}
    lat = ic_latch or {"res": 0, "car": 0, "tag": 0}
    res, car, tag = [lat["res"]] * C, [lat["car"]] * C, [lat["tag"]] * C
    opa = [0] * C
    states = []
    for p in xp:
        op = p[0]
        for c in range(C):
            if op in ("WRITE", "WB"):
                d = p[1]
                mask = p[3] if op == "WRITE" else p[2]
                en = tag[c] if mask == "TAG" else (1 if mask is None else mask[c])
                if en:
                    mem[(d, c)] = p[2][c] if op == "WRITE" else res[c]
            elif op == "LOCAL":
                dest, src = p[1], p[2]
                v = car[c] if src == "CAR" else src
                if dest == "RES":
                    res[c] = v
                elif dest == "TAG":
                    tag[c] = v
                else:
                    car[c] = v
            elif op == "LOADA":
                opa[c] = mem[(p[1], c)]
            else:
                if op == "READ":
                    A = B = mem[(p[1], c)]
                    un = p[2] if len(p) > 2 else "COPY"
                    fn = ("A" if un == "COPY" else "NOTA") if cfg.split else ("B" if un == "COPY" else "NOTB")
                    mode = "tag" if len(p) > 3 and p[3] == "tag" else "logic"
                elif op == "OP2":
                    A, B, fn, mode = mem[(p[1], c)], mem[(p[2], c)], p[3], p[4]
                elif op == "OPR":
                    A, B, fn, mode = res[c], mem[(p[1], c)], p[2], p[3]
                else:                                  # OPB
                    A, B, fn, mode = opa[c], mem[(p[1], c)], p[2], p[3]
                if mode in ("add", "cmp", "sub", "cmpsub"):
                    Bp = 1 - B if mode in ("sub", "cmpsub") else B
                    s = A ^ Bp ^ car[c]
                    cy = int(A + Bp + car[c] >= 2)
                    if mode in ("add", "sub"):
                        res[c] = s
                    car[c] = cy
                else:
                    F = (truth(fn) >> (2 * A + B)) & 1
                    if mode == "tag":
                        tag[c] = F
                    else:
                        res[c] = F
        states.append({"mem": dict(mem), "res": list(res), "car": list(car), "tag": list(tag)})
    return states


# ------------------------------------------------------------------------------------ job / evaluation
def probe_cells(cfg, prog):
    """Cells whose q / qb are saved and checked: all of them up to 512 cells, else every column of
    the rows the program touches plus the first and last row (unaccessed-row retention)."""
    if cfg.rows * cfg.cols <= 512:
        return [(r, c) for r in range(cfg.rows) for c in range(cfg.cols)]
    rows = {0, cfg.rows - 1}
    for p in prog:
        for x in p[1:3]:
            if isinstance(x, int) and 0 <= x < cfg.rows and p[0] not in ("LOCAL",):
                rows.add(x)
    return [(r, c) for r in sorted(rows) for c in range(cfg.cols)]


def vectors(cfg, probe):
    sae_names = ("sae",) if cfg.arch in ("iref", "conv21") else ("sae1", "sae2")
    v = ["v(in_ck_res)", f"v(in_{sae_names[0]})"] + [f"i({r})" for r in RAILS]
    first = lambda n: n if not cfg.group else f"{n}_g0"
    last = lambda n: n if not cfg.group else f"{n}_g{(cfg.cols - 1) // cfg.group}"
    for n in ("ck_res", "ck_car", "pchb") + sae_names + (("ck_opa",) if cfg.arch == "conv21" else ()):
        v += [f"v({first(n)})", f"v({last(n)})"]
    if cfg.group:   # evaluate() times every column against its own group's ck_res / ck_opa
        for g in range(1, (cfg.cols - 1) // cfg.group):
            v += [f"v(ck_res_g{g})"] + ([f"v(ck_opa_g{g})"] if cfg.arch == "conv21" else [])
    v += [f"v(wl{r})" for r in range(cfg.rows)]
    if cfg.split:
        v += [f"v(wlr{r})" for r in range(cfg.rows)]
    for c in range(cfg.cols):
        v += [f"v(bl{c})", f"v(blb{c})", f"v(r{c})", f"v(res{c})", f"v(car{c})", f"v(tag{c})", f"v(xu{c}.cout)"]
        if cfg.arch != "iref":
            v += [f"v(f{c})"]
        if cfg.arch == "conv21":
            v += [f"v(xu{c}.do)", f"v(xu{c}.dn)"]
        if cfg.split:
            v += [f"v(vref{c})"]
    v += [f"v(q{r}_{c})" for r, c in probe] + [f"v(qb{r}_{c})" for r, c in probe]
    return v


def job(cfg, prog, ic_mem, ic_latch=None, tag="m21", tstep=10e-12):
    ticks, wins, xp = schedule(cfg, prog)
    stim = stimulus(cfg, ticks)
    body = build(cfg, stim, ic_mem, ic_latch) + "\n.options interp"
    t_end = (len(ticks) + 12) * cfg.tick
    probe = probe_cells(cfg, xp)
    libs = LIBS + (["v23/rowctl_v23.spice"] if cfg.rowctl == "W5" else [])
    return (dict(body=body, analysis=f"tran {tstep} {t_end}", vectors=vectors(cfg, probe), tag=tag, corner=cfg.corner,
                 temp=cfg.temp, libs=libs, save_only=True),
            {"cfg": cfg, "ticks": ticks, "wins": wins, "xp": xp, "prog": prog, "ic_mem": ic_mem, "ic_latch": ic_latch,
             "probe": probe})


LATCH = None


def latch_req(cfg):
    """Worst setup / hold of the dff at this PVT point (45-PVT table, results/v2/premc/latch_timing.json)."""
    global LATCH
    if LATCH is None:
        LATCH = json.load(open(os.path.join(REPO, "results", "v2", "premc", "latch_timing.json")))["summary"]
    for s in LATCH:
        if s["corner"] == cfg.corner and abs(s["vdd"] - cfg.vdd) < 1e-6 and s["temp"] == cfg.temp:
            return s["t_setup_ps"] * 1e-12, s["t_hold_ps"] * 1e-12
    return max(s["t_setup_ps"] for s in LATCH) * 1e-12, max(s["t_hold_ps"] for s in LATCH) * 1e-12


def evaluate(w, info, partial=False):
    # partial=True (V2.1, recovery of a run whose output lacks some group clocks): columns whose
    # group clock was not saved get no slack value and are listed in "slack_columns_missing".
    cfg = info["cfg"]
    missing = set()
    t = w["time"]
    vdd = cfg.vdd
    gold = golden(cfg, info["xp"], info["ic_mem"], info["ic_latch"])
    t_su, t_h = latch_req(cfg)
    mism, cmds = [], []
    bit = lambda x: int(x > vdd / 2)
    for i, ((s0, s1), p) in enumerate(zip(info["wins"], info["xp"])):
        ts = (s1 + 10) * cfg.tick
        g = gold[i]
        st = {"res": [bit(S.at(t, w[f"v(res{c})"], ts)) for c in range(cfg.cols)],
              "car": [bit(S.at(t, w[f"v(car{c})"], ts)) for c in range(cfg.cols)],
              "tag": [bit(S.at(t, w[f"v(tag{c})"], ts)) for c in range(cfg.cols)]}
        for k in ("res", "car", "tag"):
            if st[k] != g[k]:
                mism.append({"i": i, "cmd": str(p), "field": k, "spice": st[k], "gold": g[k]})
        for (r, c) in info["probe"]:
            b = g["mem"][(r, c)]
            if bit(S.at(t, w[f"v(q{r}_{c})"], ts)) != b:
                mism.append({"i": i, "cmd": str(p), "field": "mem", "row": r, "col": c, "gold": b})
        t0, t1 = s0 * cfg.tick, (s1 + 1) * cfg.tick
        e = {r: S.energy(t, w[f"i({r})"], round(cfg.vref_ratio * vdd, 4) if r == "Vref" else vdd, t0, t1) * 1e15
             for r in RAILS}
        e["total"] = sum(e.values())
        m = {"i": i, "cmd": str(p), "op": p[0], "time_ns": (t1 - t0) * 1e9, "energy_fJ": e}
        # RES capture slack at the latch pin (latest r crossing before the strobe vs dff setup)
        ckn = "ck_res" if not cfg.group else f"ck_res_g{(cfg.cols - 1) // cfg.group}"
        tck = S.cross(t, w[f"v({ckn})"], vdd / 2, True, after=t0)
        if tck is not None and tck < t1 + 0.6e-9:
            su, ho = [], []
            for c in range(cfg.cols):
                ckc = "ck_res" if not cfg.group else f"ck_res_g{c // cfg.group}"
                if partial and f"v({ckc})" not in w:
                    missing.add(c)
                    su.append(None)
                    ho.append(None)
                    continue
                tc = S.cross(t, w[f"v({ckc})"], vdd / 2, True, after=t0) or tck
                x = w[f"v(r{c})"] - vdd / 2
                m_ = (t > t0) & (t < tc + 0.6e-9)
                idx = np.nonzero(np.diff(np.sign(x[m_])) != 0)[0]
                tt = t[m_]
                cr = [tt[j] for j in idx]
                before = [x_ for x_ in cr if x_ <= tc + 0.05e-9]
                after = [x_ for x_ in cr if x_ > tc + 0.05e-9]
                su.append(((tc - before[-1]) - t_su) * 1e12 if before else None)
                ho.append(((after[0] - tc) - t_h) * 1e12 if after else None)
            m["res_setup_slack_ps"] = su
            m["res_hold_slack_ps"] = ho
        # B2 operand register: OPA <- do at ck_opa (LOADA)
        if cfg.arch == "conv21" and p[0] == "LOADA":
            su = []
            for c in range(cfg.cols):
                ckc = "ck_opa" if not cfg.group else f"ck_opa_g{c // cfg.group}"
                if partial and f"v({ckc})" not in w:
                    missing.add(c)
                    su.append(None)
                    continue
                tc = S.cross(t, w[f"v({ckc})"], vdd / 2, True, after=t0)
                x = w[f"v(xu{c}.do)"] - w[f"v(xu{c}.dn)"]
                m_ = (t > t0) & (t < (tc or t1))
                tt = t[m_]
                idx = np.nonzero(np.diff(np.sign(np.abs(x[m_]) - 0.5 * vdd)) > 0)[0]   # SA output resolved
                su.append(((tc - tt[idx[-1]]) - t_su) * 1e12 if (tc and len(idx)) else None)
            m["opa_setup_slack_ps"] = su
        # sense inputs at SAE (I: line - local Vref ; B2: BL - BLB)
        sn = "sae" if cfg.arch in ("iref", "conv21") else "sae1"
        sae_n = sn if not cfg.group else f"{sn}_g0"
        sae2_n = sae_n.replace("sae1", "sae2")
        ts1 = S.cross(t, w[f"v({sae_n})"], vdd / 2, True, after=t0)
        if cfg.split and (ts1 is None or ts1 > t1):
            ts1 = S.cross(t, w[f"v({sae2_n})"], vdd / 2, True, after=t0)
        if ts1 is not None and ts1 < t1:
            diffs = []
            for c in range(cfg.cols):
                bl, blb = S.at(t, w[f"v(bl{c})"], ts1), S.at(t, w[f"v(blb{c})"], ts1)
                if cfg.split:
                    vr = S.at(t, w[f"v(vref{c})"], ts1)
                    diffs.append(min(abs(bl - vr), abs(blb - vr)) * 1e3)
                else:
                    diffs.append(abs(bl - blb) * 1e3)
            m["sense_margin_min_mV"] = min(diffs)
            m["t_sae_ns"] = ts1 * 1e9
        cmds.append(m)
    # storage disturbance per command window: low-node rise / high-node droop of every probed cell,
    # excluding the cells that the command intentionally writes (enabled columns of the target row)
    dist = 0.0
    gold_prev = [{"mem": dict(info["ic_mem"]), "tag": [(info["ic_latch"] or {}).get("tag", 0)] * cfg.cols}] + gold
    for i, ((s0, s1), p) in enumerate(zip(info["wins"], info["xp"])):
        m_ = (t >= s0 * cfg.tick) & (t <= (s1 + 1) * cfg.tick)
        written = set()
        if p[0] in ("WRITE", "WB"):
            mask = p[3] if p[0] == "WRITE" else p[2]
            for c in range(cfg.cols):
                en = gold_prev[i]["tag"][c] if mask == "TAG" else (1 if mask is None else mask[c])
                if en:
                    written.add((p[1], c))
        dmax = 0.0
        for (r, c) in info["probe"]:
            if (r, c) in written:
                continue
            q, qb = w[f"v(q{r}_{c})"][m_], w[f"v(qb{r}_{c})"][m_]
            dmax = max(dmax, float(np.max(np.minimum(q, qb))), float(np.max(vdd - np.maximum(q, qb))))
        cmds[i]["disturb_V"] = dmax
        dist = max(dist, dmax)
    sus = [x for m in cmds for x in (m.get("res_setup_slack_ps") or []) if x is not None]
    opas = [x for m in cmds for x in (m.get("opa_setup_slack_ps") or []) if x is not None]
    hos = [x for m in cmds for x in (m.get("res_hold_slack_ps") or []) if x is not None]
    mg = [m["sense_margin_min_mV"] for m in cmds if "sense_margin_min_mV" in m]
    return {"mismatches": mism, "n_mismatch": len(mism), "commands": cmds,
            "res_setup_slack_min_ps": min(sus) if sus else None, "res_hold_slack_min_ps": min(hos) if hos else None,
            "opa_setup_slack_min_ps": min(opas) if opas else None,
            "sense_margin_min_mV": min(mg) if mg else None, "disturb_max_V": dist,
            "energy_total_fJ": sum(m["energy_fJ"]["total"] for m in cmds),
            **({"slack_columns_missing": sorted(missing)} if partial else {})}


def random_mem(rows, cols, seed=5):
    rnd = np.random.default_rng(seed)
    return {(r, c): int(rnd.integers(0, 2)) for r in range(rows) for c in range(cols)}
