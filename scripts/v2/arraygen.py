"""Parameterised transistor-level netlist generator for the V2 CIM macro.

build(rows, cols, opts, stim, ic_mem) returns an ngspice netlist body containing:
  * rows x cols physically instantiated 6T cells (spice/cells/sram_6t.spice)
  * distributed RC bitlines (one segment per row) and wordlines (one segment per
    column), with optional "virtual" rows/columns that add the load (and, for rows,
    the worst-case leakage) of cells that are not instantiated
  * static CMOS row selection (2-bit predecoders, dual-port A/B row gates) and one
    dual-level wordline driver per row (spice/periphery/row_select, wordline_driver)
  * buffered control lines (spice/periphery/ctrl_buffer)
  * one V2 column unit per column (spice/column/column_unit_v2)
  * Vref routed from an external pin through per-column taps with MOS decap
External (ideal) sources are limited to supplies, the Vref pin, the controller's
digital outputs and per-column I/O data (ext, xm). Parasitic values come from
characterization/parasitics.json and are ESTIMATES, not extraction.
"""
import json
import os
from dataclasses import dataclass, field

from common import CHAR

with open(os.path.join(CHAR, "parasitics.json")) as _f:
    PAR = json.load(_f)
SEG = PAR["per_segment"]
VREFD = PAR["vref_distribution"]

SELECTS = ["sel_and", "sel_nor", "sel_or", "sel_nand", "sel_xor", "sel_xnor", "sel_sum"]
BUFFERED = ["sae", "ck_res", "ck_car", "clr", "ck_tag", "we", "wsrc", "mtag", "wmode"] + SELECTS
# Rails (energy is measured per rail):
#   Vdd   array cells + bitline precharge          Vdds  sense amplifiers
#   Vddp  column logic, latches, write control     Vddw  write drivers
#   Vwl   underdriven wordline level (external)    Vddwl wordline drivers (full level)
#   Vddc  shared control: control-line buffers, predecoders, row gates
#   Vref  external reference pin
RAILS = ["Vdd", "Vwl", "Vddwl", "Vdds", "Vddp", "Vddw", "Vddc", "Vref"]
PER_COLUMN_RAILS = ["Vdd", "Vdds", "Vddp", "Vddw"]
SHARED_RAILS = ["Vwl", "Vddwl", "Vddc", "Vref"]

V2_LIBS = [
    "cells/sram_6t.spice",
    "cells/sram_6t_obs.spice",
    "periphery/precharge.spice",
    "periphery/wordline_driver.spice",
    "periphery/write_driver.spice",
    "periphery/sense_amp.spice",
    "periphery/row_select.spice",
    "periphery/ctrl_buffer.spice",
    "periphery/vref_dist.spice",
    "compute/boolean_logic.spice",
    "compute/full_adder.spice",
    "compute/column_latches.spice",
    "column/column_unit_v2.spice",
    "column/column_unit_v2s.spice",
    "column/column_unit_v2d.spice",
    "column/column_unit_v2r.spice",
    "column/column_unit_v2e.spice",
    "column/funcsel_b.spice",
    "column/column_unit_v2g.spice",
    "column/column_unit_v2h.spice",
]


@dataclass
class Opts:
    vdd: float = 1.2
    vwl: float = 1.1
    vref: float = None                 # default vdd - dvref
    dvref: float = 0.15
    wpd: float = 0.30e-6
    wpu: float = 0.15e-6
    wax: float = 0.15e-6
    l: float = 0.13e-6
    sa: dict = field(default_factory=lambda: dict(sawin=1.0, salin=0.13, sawl=0.5, sallat=0.13, sawr=0.3))
    rc: bool = True                    # distributed bitline / wordline RC
    c_bl_extra: float = 0.0            # explicit lumped bitline load at the periphery (F)
    virtual_rows: int = 0              # bitline load + worst-case leakage of non-instantiated rows
    virtual_cols: int = 60             # wordline load of non-instantiated columns (64-column row)
    wl_wp: float = 3.0                 # wordline driver final PMOS / NMOS width (um)
    wl_wn: float = 1.5
    vref_dist: bool = True
    corner: str = "tt"
    temp: float = 27
    mismatch: bool = False
    seed: int = None
    # controller timing (ticks) and tick length
    tick: float = 50e-12
    t_pre: int = 12
    t_dev: int = 14                    # enable -> SAE; ~450 ps from actual WL rise (decoder ~310 ps)
    t_sa: int = 26                     # SAE -> RES strobe: SA + FA + function select at SS/1.08 V (>=150 ps slack)
    t_wr: int = 20
    t_gap: int = 4
    edge: float = 20e-12
    split_wl: bool = False             # architecture I: separate left / right wordlines per row
    col_variant: str = "s"             # split-WL column unit: s (v2s), d (direct x), r (resized), e (d + resized), g (r + funcsel_b), h (e + funcsel_b)
    obs_rows: tuple = ()               # rows built from the instrumented cell (device currents)
    vwl_pwl: str = None                # optional PWL for the Vwl rail (per-operation levels)
    vref_pwl: str = None               # optional PWL for the Vref pin
    strobe_w: float = 0.5e-9           # timing adapter: latch-clock pulse width (DFF min pulse at SS)

    def __post_init__(self):
        if self.vref is None:
            self.vref = self.vdd - self.dvref

    @property
    def timing(self):
        return (self.t_pre, self.t_dev, self.t_sa, self.t_wr, self.t_gap)


def groups(nbits):
    g, k = [], 0
    while k < nbits:
        g.append(list(range(k, min(k + 2, nbits))))
        k += 2
    return g


def addr_bits(rows):
    return max(1, (rows - 1).bit_length())


def build(rows, cols, o, stim, ic_mem=None, ic_latch=None):
    L = []
    a = L.append
    vdd = o.vdd
    for name, v in (("Vdd vdd", vdd), ("Vwl vwl", o.vwl_pwl or o.vwl), ("Vddwl vddwl", vdd), ("Vdds vdds", vdd),
                    ("Vddp vddp", vdd), ("Vddw vddw", vdd), ("Vddc vddc", vdd), ("Vref vrefpin", o.vref_pwl or o.vref)):
        a(f"{name} 0 {v}")
    for sig, pw in stim.items():
        a(f"Vin_{sig} in_{sig} 0 {pw}")
    # control buffers
    a("XB_pchb in_pre pchb vddc 0 cbufi")
    for s in BUFFERED:
        a(f"XB_{s} in_{s} {s} vddc 0 cbuf")
    # row selection: static address predecode, enables applied at the row gate
    nb = addr_bits(rows)
    gs = groups(nb)
    a("XB_aen in_aen aen vddc 0 cbuf wn=1.2u wp=2.4u")
    a("XB_ben in_ben ben vddc 0 cbuf wn=1.2u wp=2.4u")
    if o.split_wl:
        # pair: two-operand access (column operand conversion); both: single-row access drives
        # the right wordline from port A as well (reads / writes need both access devices)
        a("XB_pair in_pair pair vddc 0 cbuf")
        a("XB_both in_both both vddc 0 cbuf")
        a("XAB1 aen both aenbn vddc 0 nand2")
        a("XAB2 aenbn aenb vddc 0 inv wn=1.2u wp=2.4u")
    for port in ("a", "b"):
        for gi, g in enumerate(gs):
            outs = " ".join(f"y{port}{gi}_{i}" for i in range(1 << len(g)))
            ins = " ".join(f"in_{port}{k}" for k in g)
            a(f"XPD{port}{gi} {ins} vddc {outs} vddc 0 {'pdec2' if len(g) == 2 else 'pdec1'}")
    for r in range(rows):
        la = [f"ya{gi}_{(r >> g[0]) & ((1 << len(g)) - 1)}" for gi, g in enumerate(gs)]
        lb = [f"yb{gi}_{(r >> g[0]) & ((1 << len(g)) - 1)}" for gi, g in enumerate(gs)]
        rw, cw = (SEG["wl_r_ohm_per_col"], SEG["wl_c_fF_per_col"] * 1e-15) if o.rc else (1e-3, 0)
        if o.split_wl:
            a(f"XRS{r} {' '.join(la)} aen {' '.join(lb)} 0 rs{r} vddc 0 rowsel{len(gs)}e")
            a(f"XRR{r} {' '.join(la)} aenb {' '.join(lb)} ben rsr{r} vddc 0 rowsel{len(gs)}e")
            a(f"XWL{r} rs{r} wmode wl{r} vddwl vwl 0 wldrv_dual wp={o.wl_wp}u wn={o.wl_wn}u")
            a(f"XWR{r} rsr{r} wmode wlr{r} vddwl vwl 0 wldrv_dual wp={o.wl_wp}u wn={o.wl_wn}u")
            lines, gate = (f"wl{r}", f"wlr{r}"), SEG["wl_gate_c_fF_per_col"] / 2
        else:
            a(f"XRS{r} {' '.join(la)} aen {' '.join(lb)} ben rs{r} vddc 0 rowsel{len(gs)}e")
            a(f"XWL{r} rs{r} wmode wl{r} vddwl vwl 0 wldrv_dual wp={o.wl_wp}u wn={o.wl_wn}u")
            lines, gate = (f"wl{r}",), SEG["wl_gate_c_fF_per_col"]
        # distributed wordline(s)
        for wn_ in lines:
            prev = wn_
            for c in range(cols):
                a(f"RW{wn_}_{c} {prev} {wn_}_{c} {rw}")
                if cw:
                    a(f"CW{wn_}_{c} {wn_}_{c} 0 {cw}")
                prev = f"{wn_}_{c}"
            if o.virtual_cols:
                nv = o.virtual_cols
                a(f"RWV{wn_} {prev} {wn_}_v {rw * nv}")
                a(f"CWV{wn_} {wn_}_v 0 {nv * (gate + (SEG['wl_c_fF_per_col'] if o.rc else 0)) * 1e-15}")
    # cells + distributed bitlines
    cell = f"wpd={o.wpd} wpu={o.wpu} wax={o.wax} l={o.l}"
    rb, cb = (SEG["bl_r_ohm_per_row"], SEG["bl_c_fF_per_row"] * 1e-15) if o.rc else (1e-3, 0)
    vref_prev = "vref_r"
    a(f"Rvpin vrefpin vref_r {VREFD['r_pin_ohm'] if o.vref_dist else 1e-3}")
    for c in range(cols):
        for line in ("bl", "blb"):
            prev = f"{line}{c}"
            for r in range(rows):
                a(f"R{line}{c}_{r} {prev} {line}{c}_{r} {rb}")
                if cb:
                    a(f"C{line}{c}_{r} {line}{c}_{r} 0 {cb}")
                prev = f"{line}{c}_{r}"
            if o.virtual_rows:
                nv = o.virtual_rows
                # worst case: every virtual cell holds 0 on this side (leaks the line low)
                a(f"XV{line}{c} {prev} 0 0 0 sg13_lv_nmos w={nv * o.wax} l={o.l} mm_ok=0")
                if cb:
                    a(f"CV{line}{c} {prev} 0 {nv * cb}")
            if o.c_bl_extra:
                a(f"CX{line}{c} {line}{c} 0 {o.c_bl_extra}")
        for r in range(rows):
            if o.split_wl:
                a(f"XC{r}_{c} bl{c}_{r} blb{c}_{r} wl{r}_{c} wlr{r}_{c} q{r}_{c} qb{r}_{c} vdd 0 sram6t_split {cell}")
            else:
                kind = "sram6t_obs" if r in o.obs_rows else "sram6t"
                a(f"XC{r}_{c} bl{c}_{r} blb{c}_{r} wl{r}_{c} q{r}_{c} qb{r}_{c} vdd 0 {kind} {cell}")
        if o.vref_dist:
            a(f"XVT{c} {vref_prev} vref{c} 0 vref_tap rseg={VREFD['r_per_column_ohm']} "
              f"wd={VREFD['decap_nmos_w_um']}u ld={VREFD['decap_nmos_l_um']}u")
        else:
            a(f"RVT{c} {vref_prev} vref{c} 1e-3")
        vref_prev = f"vref{c}"
        sa = " ".join(f"{k}={v}u" for k, v in o.sa.items())
        cu, pp = (f"column_unit_v2{o.col_variant}", " pair") if o.split_wl else ("column_unit_v2", "")
        a(f"XU{c} bl{c} blb{c} pchb sae vref{c}{pp} " + " ".join(SELECTS) +
          f" ck_res ck_car clr ck_tag we wsrc mtag in_ext{c} in_xm{c}"
          f" s_and{c} s_nor{c} f{c} res{c} car{c} tag{c} wen{c} vdd vdds vddp vddw 0 {cu} {sa}")
    ics = []
    for (r, c), b in (ic_mem or {}).items():
        ics += [f"v(q{r}_{c})={vdd * b}", f"v(qb{r}_{c})={vdd * (1 - b)}"]
    for name, b in (ic_latch or {"res": 1, "car": 1, "tag": 1}).items():
        ics += [f"v({name}{c})={vdd * b}" for c in range(cols)]
    for c in range(cols):
        ics += [f"v(bl{c})={vdd}", f"v(blb{c})={vdd}"]
    a(".ic " + " ".join(ics))
    return "\n".join(L)


def transistor_count(rows, cols, virtual=False):
    """Transistors in the generated macro (instantiated devices only)."""
    inv, nand2, nand3, nor2, tg = 2, 4, 6, 4, 2
    aoi21 = 6
    xor2 = nor2 + aoi21
    mux2 = inv + 2 * tg + 2 * inv
    dff = inv + tg + inv + inv + tg + tg + inv + inv + tg
    sa = 11 + 2 * inv
    fa = nor2 + xor2 + aoi21 + inv
    funcsel = 3 * inv + 7 * inv + 7 * tg + 2 * inv
    tinv = inv + 4
    wd = inv + 2 * tinv
    wdm = 2 * mux2 + nand2 + inv + wd
    col = 3 + 2 * sa + fa + funcsel + 3 * dff + (inv + nor2) + wdm
    cell = 6
    nb = addr_bits(rows)
    gs = groups(nb)
    pdec = sum((2 * inv + 4 * nand3 + 4 * inv) if len(g) == 2 else (inv + 2 * nand2 + 2 * inv) for g in gs)
    rowgate = 2 * 2 * (len(gs) + 1) + nand2          # two (k+1)-input NANDs + NAND2
    wldrv = inv + 2 * nand2 + inv + 3
    cbuf = 2 * inv
    ctrl = (3 * inv) + (len(BUFFERED) + 2) * cbuf
    vtap = 1
    return {
        "cell": cell, "array": rows * cols * cell,
        "column_unit": col, "columns": cols * col,
        "row_periphery_per_row": rowgate + wldrv, "rows": rows * (rowgate + wldrv),
        "predecoders": 2 * pdec, "control_buffers": ctrl, "vref_decaps": cols * vtap,
        "total": rows * cols * cell + cols * col + rows * (rowgate + wldrv) + 2 * pdec + ctrl + cols * vtap,
        "breakdown_column_unit": {"precharge": 3, "sense_amps": 2 * sa, "full_adder": fa,
                                  "function_select": funcsel, "latches": 3 * dff + inv + nor2,
                                  "masked_write_driver": wdm},
    }
