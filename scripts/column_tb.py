"""Transistor-level column-array testbench driven by V0 instructions.

build(program, ...) turns a list of cim.isa instructions into an ngspice netlist
for an n_rows x n_cols array of sram6t cells with one column_unit per column, and
a cycle-by-cycle control schedule. simulate() runs it and decodes, at the end of
every cycle, the stored bits and the RES/CAR/TAG latches. compare_v0() checks
them against the V0 functional model executing the same program.

Supply rails (measured separately):
  Vdd   array rail: cells + bitline precharge
  Vwl   final wordline-driver stage (allows wordline underdrive)
  Vdds  sense amplifiers
  Vddp  logic (full adder, function select), latches, write control, WL pre-driver
  Vddw  write drivers
"""
import os
import sys
from dataclasses import dataclass, field

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import simlib as S                                    # noqa: E402
from cim import CIMBank                               # noqa: E402
from cim.isa import COPY, READ, WRITE_RESULT          # noqa: E402

SELECTS = ["sel_and", "sel_nor", "sel_or", "sel_nand", "sel_xor", "sel_xnor", "sel_sum"]
FN_SEL = {"AND": "sel_and", "NOR": "sel_nor", "OR": "sel_or", "NAND": "sel_nand",
          "XOR": "sel_xor", "XNOR": "sel_xnor", "PASS": "sel_and", "NOT": "sel_nor"}
RAILS = ["Vdd", "Vdds", "Vddp", "Vddw", "Vwl"]
CONTROLS = ["pchb", "sae", "ck_res", "ck_car", "clr", "ck_tag", "trow", "tone",
            "we", "msk", "sel_ext"] + SELECTS


@dataclass
class Params:
    vdd: float = 1.2
    vwl: float = 1.2          # wordline high level (underdrive if < vdd)
    vref: float = None        # sense-amp reference; default vdd - 0.15
    c_bl: float = 20e-15      # explicit lumped capacitance per bitline (wire + unselected cells)
    wpd: float = 0.30e-6
    wpu: float = 0.15e-6
    wax: float = 0.15e-6
    l: float = 0.13e-6
    t_pre: float = 0.6e-9     # precharge duration
    t_wl: float = 0.6e-9      # wordline pulse width (compute / read)
    t_sense: float = None     # SAE delay after wordline rise (default = t_wl)
    t_skew: float = 0.0       # second wordline delayed by this much (two-row ops)
    t_wr: float = 1.0e-9      # wordline pulse width for writes
    t_sa: float = 0.7e-9      # SAE -> latch clock (SA resolve + function mux)
    t_cycle: float = 3.0e-9
    t_edge: float = 30e-12
    corner: str = "tt"
    temp: float = 27
    mismatch: bool = False
    seed: int = None

    def __post_init__(self):
        if self.vref is None:
            self.vref = self.vdd - 0.15
        if self.t_sense is None:
            self.t_sense = self.t_wl
        # stretch the cycle so long pulses / late sensing still fit before the next precharge
        need = self.t_pre + 0.05e-9 + max(self.t_wl + self.t_skew, self.t_sense) + self.t_sa + 0.7e-9
        self.t_cycle = max(self.t_cycle, need)


@dataclass
class Cycle:
    op: str
    t0: float
    t1: float
    instr_index: int       # index into the V0 program
    last: bool             # last cycle of that instruction
    kind: str              # "compute" or "write" or "latch"
    rows: list = field(default_factory=list)
    t_eval0: float = 0.0   # wordline rise (compute)
    t_sae: float = 0.0


class Schedule:
    def __init__(self, p, n_rows, n_cols):
        self.p, self.n_rows, self.n_cols = p, n_rows, n_cols
        self.ev = {s: [] for s in CONTROLS}
        self.ev.update({f"rs{r}": [] for r in range(n_rows)})
        self.ev.update({f"ext{c}": [] for c in range(n_cols)})
        self.cycles = []
        self.t = 0.0

    def hi(self, sig, t0, t1):
        self.ev[sig].append((t0, t1))

    def _compute(self, i, last, op, rows, sel=None, ck=(), tag_mode=None):
        p, t = self.p, self.t
        t_wl0 = t + p.t_pre + 0.05e-9
        for k, r in enumerate(rows):
            sk = p.t_skew if k == 1 else 0.0
            self.hi(f"rs{r}", t_wl0 + sk, t_wl0 + sk + p.t_wl)
        t_sae = t_wl0 + p.t_sense
        t_end = t + p.t_cycle
        self.hi("sae", t_sae, t_end - 0.1e-9)
        if sel:
            self.hi(sel, t, t_end)
        t_ck = t_sae + p.t_sa
        for c in ck:
            self.hi(c, t_ck, t_ck + 0.4e-9)
        if tag_mode == "row":
            self.hi("trow", t, t_end)
        self.cycles.append(Cycle(op, t, t_end, i, last, "compute", list(rows), t_wl0, t_sae))
        self.t = t_end

    def _latch_only(self, i, op, ck, extra=()):
        t = self.t
        for s in extra:
            self.hi(s, t, t + self.p.t_cycle)
        self.hi(ck, t + 1.0e-9, t + 1.4e-9)
        self.cycles.append(Cycle(op, t, t + self.p.t_cycle, i, True, "latch"))
        self.t += self.p.t_cycle

    def _write(self, i, last, op, row, masked=False, ext=None):
        p, t = self.p, self.t
        t_we = t + p.t_pre + 0.05e-9
        t_wl = t_we + 0.1e-9
        self.hi("we", t_we, t_wl + p.t_wr + 0.1e-9)
        self.hi(f"rs{row}", t_wl, t_wl + p.t_wr)
        if masked:
            self.hi("msk", t, t + p.t_cycle)
        if ext is not None:
            self.hi("sel_ext", t, t + p.t_cycle)
            for c, b in enumerate(ext):
                if b:
                    self.hi(f"ext{c}", t, t + p.t_cycle)
        self.cycles.append(Cycle(op, t, t + p.t_cycle, i, last, "write", [row], t_wl, 0.0))
        self.t += p.t_cycle

    def add(self, i, ins):
        op = ins.op
        if op == "READ":
            self._compute(i, True, op, [ins.a], "sel_and", ["ck_res"])
        elif op == "LOGIC":
            rows = [ins.a] if ins.b is None else [ins.a, ins.b]
            self._compute(i, True, f"LOGIC.{ins.fn}", rows, FN_SEL[ins.fn], ["ck_res"])
        elif op == "ADD_BIT":
            self._compute(i, True, op, [ins.a, ins.b], "sel_sum", ["ck_res", "ck_car"])
        elif op == "SET_TAG":
            self._compute(i, True, op, [ins.a], None, ["ck_tag"], tag_mode="row")
        elif op == "CLEAR_CARRY":
            self._latch_only(i, op, "ck_car", ["clr"])
        elif op == "CLEAR_TAG":
            self._latch_only(i, op, "ck_tag")
        elif op == "SET_ALL_TAGS":
            self._latch_only(i, op, "ck_tag", ["tone"])
        elif op == "WRITE_RESULT":
            self._write(i, True, op, ins.dest)
        elif op == "MASKED_WRITE_RESULT":
            self._write(i, True, op, ins.dest, masked=True)
        elif op == "WRITE":
            if ins.mask is not None:
                raise NotImplementedError("data-masked WRITE is not wired in the V1 column")
            self._write(i, True, op, ins.dest, ext=ins.data)
        elif op == "COPY":
            self.add_parts(i, [READ(ins.a), WRITE_RESULT(ins.dest)])
        else:
            raise NotImplementedError(f"{op} has no circuit implementation in V1")

    def add_parts(self, i, parts):
        for k, ins in enumerate(parts):
            n0 = len(self.cycles)
            self.add(i, ins)
            for c in self.cycles[n0:]:
                c.last = (k == len(parts) - 1)

    def pwl(self, sig, active_low=False):
        p = self.p
        lo, hi = (p.vdd, 0.0) if active_low else (0.0, p.vdd)
        merged = []
        for t0, t1 in sorted(self.ev[sig]):           # merge touching / overlapping pulses
            if merged and t0 <= merged[-1][1] + 2 * p.t_edge:
                merged[-1][1] = max(merged[-1][1], t1)
            else:
                merged.append([t0, t1])
        pts = [(0.0, lo)]
        for t0, t1 in merged:
            t0 = max(t0, 1e-12)
            pts += [(t0, lo), (t0 + p.t_edge, hi), (t1, hi), (t1 + p.t_edge, lo)]
        return S.pwl(pts)


def _precharge_events(sch):
    """pchb is active low: precharge during the first t_pre of every cycle."""
    for c in sch.cycles:
        sch.ev["pchb"].append((c.t0, c.t0 + sch.p.t_pre))


def build(program, n_rows, n_cols, p=None, ic_mem=None, ic_latch=None, lite=False):
    """Return (netlist_body, schedule).

    lite=True replaces the column unit by precharge + the two sense amplifiers +
    a permanently disabled write driver (same bitline loading as the full column;
    no logic or latches). Used for fast bitline/sensing sweeps; only
    compute and READ instructions are meaningful, latches are not modelled.
    """
    p = p or Params()
    sch = Schedule(p, n_rows, n_cols)
    # leading idle precharge cycle so every operation starts from a defined state
    sch.t = p.t_cycle
    for i, ins in enumerate(program):
        sch.add(i, ins)
    _precharge_events(sch)
    sch.ev["pchb"].append((sch.t, sch.t + p.t_pre))     # trailing precharge
    sch.t += p.t_cycle
    sch.ev["pchb"].insert(0, (0.0, p.t_pre))
    lines = [f"Vdd vdd 0 {p.vdd}", f"Vdds vdds 0 {p.vdd}", f"Vddp vddp 0 {p.vdd}",
             f"Vddw vddw 0 {p.vdd}", f"Vwl vwl 0 {p.vwl}",
             f"Vref vref 0 {p.vref}"]
    for s in CONTROLS:
        lines.append(f"V{s} {s} 0 {sch.pwl(s, active_low=(s == 'pchb'))}")
    for r in range(n_rows):
        lines.append(f"Vrs{r} rs{r} 0 {sch.pwl(f'rs{r}')}")
        lines.append(f"XWL{r} rs{r} wl{r} vddp vwl 0 wldrv")
    cell = f"wpd={p.wpd} wpu={p.wpu} wax={p.wax} l={p.l}"
    for c in range(n_cols):
        lines.append(f"Vext{c} ext{c} 0 {sch.pwl(f'ext{c}')}")
        for r in range(n_rows):
            lines.append(f"XC{r}_{c} bl{c} blb{c} wl{r} q{r}_{c} qb{r}_{c} vdd 0 sram6t {cell}")
        lines.append(f"Cbl{c} bl{c} 0 {p.c_bl}")
        lines.append(f"Cblb{c} blb{c} 0 {p.c_bl}")
        if lite:
            lines += [f"XP{c} bl{c} blb{c} pchb vdd precharge",
                      f"XSA{c}a bl{c} vref sae s_and{c} na{c} vdds 0 sense_amp",
                      f"XSA{c}b blb{c} vref sae s_nor{c} nb{c} vdds 0 sense_amp",
                      # disabled write driver: same bitline loading as the full column
                      f"XWD{c} 0 0 bl{c} blb{c} vddw 0 write_driver"]
            continue
        lines.append(
            f"XU{c} bl{c} blb{c} pchb sae vref " + " ".join(SELECTS) +
            f" ck_res ck_car clr ck_tag trow tone we msk sel_ext ext{c}"
            f" s_and{c} s_nor{c} x{c} sum{c} cout{c} f{c} res{c} car{c} tag{c} wen{c}"
            " vdd vdds vddp vddw 0 column_unit")
    ics = []
    for (r, c), b in (ic_mem or {}).items():
        ics += [f"v(q{r}_{c})={p.vdd * b}", f"v(qb{r}_{c})={p.vdd * (1 - b)}"]
    for name, bits in ({} if lite else (ic_latch or {"res": 0, "car": 0, "tag": 0})).items():
        for c in range(n_cols):
            b = bits[c] if isinstance(bits, (list, tuple)) else bits
            ics.append(f"v({name}{c})={p.vdd * b}")
    for c in range(n_cols):
        ics += [f"v(bl{c})={p.vdd}", f"v(blb{c})={p.vdd}"]
    lines.append(".ic " + " ".join(ics))
    return "\n".join(lines), sch


def vectors(n_rows, n_cols, extra=(), lite=False):
    v = ["v(pchb)", "v(sae)"] + [f"i({r})" for r in RAILS]
    v += [f"v(wl{r})" for r in range(n_rows)]
    for c in range(n_cols):
        v += [f"v(bl{c})", f"v(blb{c})", f"v(s_and{c})", f"v(s_nor{c})"]
        if not lite:
            v += [f"v(res{c})", f"v(car{c})", f"v(tag{c})"]
        v += [f"v(q{r}_{c})" for r in range(n_rows)]
        v += [f"v(qb{r}_{c})" for r in range(n_rows)]
    return v + list(extra)


def simulate(program, n_rows, n_cols, p=None, ic_mem=None, ic_latch=None, tag="col",
             tstep=5e-12, extra=(), lite=False):
    p = p or Params()
    body, sch = build(program, n_rows, n_cols, p, ic_mem, ic_latch, lite)
    tstop = sch.t + 0.2e-9
    w = S.run(body, f"tran {tstep} {tstop}", vectors(n_rows, n_cols, extra, lite), tag=tag,
              corner=p.corner, temp=p.temp, mismatch=p.mismatch, seed=p.seed)
    return w, sch


def bit(v, vdd):
    return int(v > vdd / 2)


def decode(w, sch, n_rows, n_cols):
    """State after each V0 instruction: list of dicts (mem, res, car, tag)."""
    p, t = sch.p, w["time"]
    states = []
    for cy in sch.cycles:
        if not cy.last:
            continue
        te = cy.t1 - 0.15e-9
        st = {"op": cy.op, "i": cy.instr_index,
              "mem": [[bit(S.at(t, w[f"v(q{r}_{c})"], te), p.vdd) for c in range(n_cols)]
                      for r in range(n_rows)]}
        for name in ("res", "car", "tag"):
            if f"v({name}0)" in w:
                st[name] = [bit(S.at(t, w[f"v({name}{c})"], te), p.vdd) for c in range(n_cols)]
        if cy.kind == "compute":     # raw sense-amp outputs of this cycle
            ts = cy.t_sae + p.t_sa - 0.05e-9
            st["sa_and"] = [bit(S.at(t, w[f"v(s_and{c})"], ts), p.vdd) for c in range(n_cols)]
            st["sa_nor"] = [bit(S.at(t, w[f"v(s_nor{c})"], ts), p.vdd) for c in range(n_cols)]
        states.append(st)
    return states


def golden(program, n_rows, n_cols, ic_mem=None):
    bank = CIMBank(rows=n_rows, cols=n_cols, trace=True)
    for (r, c), b in (ic_mem or {}).items():
        if b:
            row = bank.mem.read_row(r)
            row[c] = 1
            bank.mem.write_row(r, row)        # host preload, uncounted
    out = []
    for ins in program:
        bank.execute(ins)
        out.append({"mem": bank.mem.snapshot(), "res": list(bank.units.result),
                    "car": list(bank.units.carry), "tag": list(bank.units.tag)})
    return out, bank


def compare_v0(states, program, n_rows, n_cols, ic_mem=None, check=("mem", "res", "car", "tag")):
    gold, _ = golden(program, n_rows, n_cols, ic_mem)
    mism = []
    for st, g in zip(states, gold):
        for k in check:
            if st[k] != g[k]:
                mism.append({"i": st["i"], "op": st["op"], "field": k, "spice": st[k], "v0": g[k]})
    return mism


def program_text(program):
    out = []
    for ins in program:
        args = [str(x) for x in (ins.fn, ins.a, ins.b, ins.dest) if x is not None]
        if ins.data is not None:
            args.append("".join(map(str, ins.data)))
        out.append(f"{ins.op} " + ", ".join(args))
    return out


# ---- measurements ---------------------------------------------------------------------
def cycle_energy(w, sch, cy, n_cols):
    """Energy per rail for one cycle, per column (J).

    Window = [cycle start + t_pre, next cycle start + t_pre]: it starts after this
    cycle's precharge (which restores the previous operation) and includes the next
    precharge, which restores the bitline swing caused by this operation.
    """
    p, t = sch.p, w["time"]
    t0, t1 = cy.t0 + p.t_pre, cy.t1 + p.t_pre
    vs = {"Vdd": p.vdd, "Vdds": p.vdd, "Vddp": p.vdd, "Vddw": p.vdd, "Vwl": p.vwl}
    e = {r: S.energy(t, w[f"i({r})"], vs[r], t0, t1) / n_cols for r in RAILS}
    e["total"] = sum(e.values())
    pk = {r: float(np.max(np.abs(S.window(t, w[f"i({r})"], t0, t1)))) for r in RAILS}
    return e, pk


def compute_metrics(w, sch, cy, stored, n_cols):
    """Metrics of one two-row (or one-row) compute cycle.

    stored[c] = tuple of stored bits of the activated rows in column c.
    """
    p, t = sch.p, w["time"]
    rows = cy.rows
    t_s = cy.t_sae
    exp_and = [int(all(s)) for s in stored]
    exp_nor = [int(not any(s)) for s in stored]
    vbl = [S.at(t, w[f"v(bl{c})"], t_s) for c in range(n_cols)]
    vblb = [S.at(t, w[f"v(blb{c})"], t_s) for c in range(n_cols)]

    def sep(v, e):
        hi = [x for x, k in zip(v, e) if k]
        lo = [x for x, k in zip(v, e) if not k]
        if not hi or not lo:
            return None, None, None
        return min(hi) - max(lo), min(hi) - p.vref, p.vref - max(lo)

    m_and, g_and_hi, g_and_lo = sep(vbl, exp_and)
    m_nor, g_nor_hi, g_nor_lo = sep(vblb, exp_nor)
    t_samp = t_s + p.t_sa - 0.05e-9
    s_and = [bit(S.at(t, w[f"v(s_and{c})"], t_samp), p.vdd) for c in range(n_cols)]
    s_nor = [bit(S.at(t, w[f"v(s_nor{c})"], t_samp), p.vdd) for c in range(n_cols)]
    # storage-node disturbance during evaluation
    tw1 = cy.t_eval0 + p.t_wl + p.t_skew + 0.3e-9
    dist = []
    for c in range(n_cols):
        d = 0.0
        for r, b in zip(rows, stored[c]):
            q = S.window(t, w[f"v(q{r}_{c})"], cy.t_eval0, tw1)
            qb = S.window(t, w[f"v(qb{r}_{c})"], cy.t_eval0, tw1)
            lo_node, hi_node = (q, qb) if b == 0 else (qb, q)
            d = max(d, float(lo_node.max()), p.vdd - float(hi_node.min()))
        dist.append(d)
    # sense-amp delay: SAE 50% -> rising output 50% (outputs reset low)
    t_sae50 = S.cross(t, w["v(sae)"], p.vdd / 2, True, after=t_s - 0.1e-9)
    dl = []
    for c in range(n_cols):
        for name in ("s_and", "s_nor"):
            tc = S.cross(t, w[f"v({name}{c})"], p.vdd / 2, True, after=t_sae50)
            if tc is not None and tc < cy.t1:
                dl.append(tc - t_sae50)
    t_wl50 = S.cross(t, w[f"v(wl{rows[0]})"], p.vwl / 2, True, after=cy.t0)
    sa_delay = max(dl) if dl else None
    e, pk = cycle_energy(w, sch, cy, n_cols)
    return {
        "v_bl": vbl, "v_blb": vblb,
        "margin_and": m_and, "margin_nor": m_nor,
        "guard_and": None if m_and is None else min(g_and_hi, g_and_lo),
        "guard_nor": None if m_nor is None else min(g_nor_hi, g_nor_lo),
        "sa_and": s_and, "sa_nor": s_nor, "exp_and": exp_and, "exp_nor": exp_nor,
        "sense_correct": s_and == exp_and and s_nor == exp_nor,
        "disturb_max": max(dist), "disturb": dist,
        "t_wl_to_sae": None if t_wl50 is None else t_sae50 - t_wl50,
        "sa_delay": sa_delay,
        "latency": None if (t_wl50 is None or sa_delay is None) else t_sae50 - t_wl50 + sa_delay,
        "energy": e, "peak_current": pk,
    }
