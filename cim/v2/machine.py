"""V2 functional (bit-accurate, cycle-counted) model of the SRAM CIM macro.

A Machine has one or more banks (subarrays). Each bank is rows x cols of 6T
storage with one column unit (RES, CAR, TAG) per column. Rows are stored as
Python ints used as bit vectors (bit c = column c), so the column logic of all
columns is evaluated by the same gate equations as cim.column (V0), built only
from the two sensed signals s_and and s_nor.

Instructions go to one bank, or to all banks in lockstep (wider SIMD). Banks
never exchange data: cross-bank or cross-column movement goes through the
READ / WRITE port and is counted as data transfer.

This module is the golden reference for the RTL macro model (rtl/) and the
transistor-level column (spice/, scripts/v2/). It contains no circuit timing;
cycles are counted per hardware cycle class (cim.v2.isa.cycles).
"""
import json

from . import isa
from .isa import Instr, LOGIC_FNS, TWO_INPUT_FNS

STAT_KEYS = (
    "instructions", "cycles", "cycles_compute2", "cycles_compute1", "cycles_sense0",
    "cycles_latch", "cycles_write", "precharges", "source_row_activations",
    "write_row_activations", "sense_events", "boolean_ops", "full_adder_ops",
    "carry_updates", "tag_updates", "writebacks", "masked_writebacks", "external_writes",
    "lane_writes", "modified_bits", "data_in_bits", "data_out_bits", "reads",
    "reduction_ops", "lane_moves", "masked_write_cycles",
)


class Bank:
    def __init__(self, rows, cols, max_sources=2):
        for name, v in (("rows", rows), ("cols", cols)):
            if not isinstance(v, int) or v < 1:
                raise ValueError(f"{name} must be a positive int, got {v!r}")
        self.rows, self.cols, self.max_sources = rows, cols, max_sources
        self.full = (1 << cols) - 1
        self.mem = [0] * rows          # power-up content is undefined; model uses 0
        self.res = self.car = self.tag = 0

    # ---- host / debug access (not architectural, not counted) ---------------
    def peek_row(self, r):
        return [(self.mem[r] >> c) & 1 for c in range(self.cols)]

    def poke_row(self, r, bits):
        self.mem[r] = to_int(bits)

    def state(self):
        return {"mem": list(self.mem), "res": self.res, "car": self.car, "tag": self.tag}


def to_int(bits):
    v = 0
    for c, b in enumerate(bits):
        if b not in (0, 1):
            raise ValueError(f"non-binary value {b!r}")
        v |= b << c
    return v


def to_bits(v, n):
    return [(v >> c) & 1 for c in range(n)]


# ---- column logic on bit vectors (identical gate equations to cim.column) ----------
def _fn(fn, s_and, s_nor, full):
    n = lambda x: ~x & full          # noqa: E731
    if fn in ("AND", "COPY"):
        return s_and
    if fn in ("NOR", "NOT"):
        return s_nor
    if fn == "OR":
        return n(s_nor)
    if fn == "NAND":
        return n(s_and)
    if fn == "XOR":
        return n(s_and) & n(s_nor)            # NOR(s_and, s_nor)
    if fn == "XNOR":
        return s_and | s_nor
    raise ValueError(f"unknown logic function {fn!r}")


def _full_add(s_and, s_nor, cin, full):
    x = ~(s_and | s_nor) & full               # A xor B
    s = (x & ~cin | ~x & cin) & full          # x xor cin
    cout = s_and | (x & cin)
    return s, cout


class Machine:
    def __init__(self, rows=64, cols=64, banks=1, max_sources=2, trace=False):
        self.banks = [Bank(rows, cols, max_sources) for _ in range(banks)]
        self.rows, self.cols = rows, cols
        self.stats = {k: 0 for k in STAT_KEYS}
        self.tracing = trace
        self.trace = []
        self.program = []            # executed instructions (bank, Instr) for export

    # ---- validation -----------------------------------------------------------
    def _row(self, r, what):
        if not isinstance(r, int) or isinstance(r, bool) or not 0 <= r < self.rows:
            raise ValueError(f"{what}: row {r!r} out of range 0..{self.rows - 1}")

    def _none(self, ins, *fields):
        for f in fields:
            if getattr(ins, f) is not None:
                raise ValueError(f"{ins.op} takes no '{f}' argument")

    def _mask_bits(self, ins):
        if ins.mask is None or ins.mask == "TAG":
            return
        if len(ins.mask) != self.cols or any(b not in (0, 1) for b in ins.mask):
            raise ValueError(f"mask must be {self.cols} bits")

    def validate(self, ins):
        if not isinstance(ins, Instr):
            raise TypeError("execute() expects a cim.v2.isa.Instr")
        op = ins.op
        if op not in isa.OPS:
            raise ValueError(f"unknown instruction {op!r}")
        if op in ("NOP", "RESET", "CARRY_GET"):
            self._none(ins, "fn", "a", "b", "d", "data", "mask", "imm", "src")
        elif op == "READ":
            self._row(ins.a, op)
            self._none(ins, "fn", "b", "d", "data", "mask", "imm", "src")
        elif op in ("LOGIC",) or (op == "TAG_SET" and ins.src == "LOGIC"):
            if ins.fn not in LOGIC_FNS:
                raise ValueError(f"unknown logic function {ins.fn!r}")
            self._row(ins.a, op)
            if ins.fn in TWO_INPUT_FNS:
                self._row(ins.b, op)
                if ins.a == ins.b:
                    raise ValueError(f"{op}: source rows must be distinct")
            elif ins.b is not None:
                raise ValueError(f"{op} {ins.fn} takes one source row")
            self._none(ins, "d", "data", "mask", "imm")
        elif op == "TAG_SET":
            if ins.src not in isa.TAG_CONST:
                raise ValueError(f"unknown TAG_SET source {ins.src!r}")
            self._none(ins, "fn", "a", "b", "d", "data", "mask", "imm")
        elif op == "ADD_BIT":
            self._row(ins.a, op)
            self._row(ins.b, op)
            if ins.a == ins.b:
                raise ValueError("ADD_BIT: source rows must be distinct")
            self._none(ins, "fn", "d", "data", "mask", "imm", "src")
        elif op == "CARRY_SET":
            if ins.imm not in (0, 1):
                raise ValueError("CARRY_SET takes imm 0 or 1")
            self._none(ins, "fn", "a", "b", "d", "data", "mask", "src")
        elif op == "WRITE":
            self._row(ins.d, op)
            if ins.data is None or len(ins.data) != self.cols or any(b not in (0, 1) for b in ins.data):
                raise ValueError(f"WRITE needs {self.cols} data bits")
            self._mask_bits(ins)
            self._none(ins, "fn", "a", "b", "imm", "src")
        elif op == "WRITEBACK":
            self._row(ins.d, op)
            self._mask_bits(ins)
            self._none(ins, "fn", "a", "b", "data", "imm", "src")
        elif op == "MOVE":
            self._row(ins.a, op)
            self._row(ins.d, op)
            self._mask_bits(ins)
            self._none(ins, "fn", "b", "data", "imm", "src")
        elif op == "BROADCAST":
            self._row(ins.d, op)
            if ins.imm not in (0, 1):
                raise ValueError("BROADCAST takes imm 0 or 1")
            self._mask_bits(ins)
            self._none(ins, "fn", "a", "b", "data", "src")

    # ---- execution ------------------------------------------------------------
    def execute(self, ins, bank=None):
        """Execute on one bank (index) or all banks (None). Returns READ data per bank."""
        self.validate(ins)
        targets = range(len(self.banks)) if bank is None else [bank]
        st = self.stats
        st["instructions"] += 1
        for cy in isa.cycles(ins):
            st["cycles"] += 1
            st["cycles_" + cy] += 1
            if cy in ("compute2", "compute1", "sense0", "write"):
                st["precharges"] += 1
            if cy == "write" and ins.mask is not None:
                st["masked_write_cycles"] += 1
        out = []
        for b in targets:
            bk = self.banks[b]
            before = list(bk.mem)
            resp = None
            for prim in isa.expand(ins, self.cols):
                r = self._prim(bk, prim)
                resp = r if r is not None else resp
            out.append(resp)
            if self.tracing:
                self._record(b, ins, bk, before, resp)
        self.program.append((bank, ins))
        return out[0] if bank is not None else out

    def run(self, program, bank=None):
        return [self.execute(i, bank) for i in program]

    def _sense(self, bk, rows):
        self.stats["source_row_activations"] += len(rows)
        self.stats["sense_events"] += bk.cols
        s_and, s_or = bk.full, 0
        for r in rows:
            s_and &= bk.mem[r]
            s_or |= bk.mem[r]
        return s_and, ~s_or & bk.full

    def _write(self, bk, d, data, mask):
        st = self.stats
        en = bk.full if mask is None else (bk.tag if mask == "TAG" else to_int(mask))
        new = (bk.mem[d] & ~en) | (data & en)
        st["write_row_activations"] += 1
        st["lane_writes"] += bin(en).count("1")
        st["modified_bits"] += bin(new ^ bk.mem[d]).count("1")
        bk.mem[d] = new

    def _prim(self, bk, i):
        st, full, op = self.stats, bk.full, i.op
        if op == "NOP":
            return None
        if op == "READ":
            s_and, _ = self._sense(bk, [i.a])
            bk.res = s_and
            st["reads"] += 1
            st["data_out_bits"] += bk.cols
            return to_bits(s_and, bk.cols)
        if op == "LOGIC":
            rows = [i.a] if i.b is None else [i.a, i.b]
            s_and, s_nor = self._sense(bk, rows)
            bk.res = _fn(i.fn, s_and, s_nor, full)
            st["boolean_ops"] += bk.cols
            return None
        if op == "ADD_BIT":
            s_and, s_nor = self._sense(bk, [i.a, i.b])
            bk.res, bk.car = _full_add(s_and, s_nor, bk.car, full)
            st["full_adder_ops"] += bk.cols
            st["carry_updates"] += bk.cols
            return None
        if op == "CARRY_SET":
            if i.imm:          # sense with no wordline: (1,1) -> cout = 1
                self._sense(bk, [])
            bk.car = full if i.imm else 0
            st["carry_updates"] += bk.cols
            return None
        if op == "CARRY_GET":  # (1,1): sum = CAR
            self._sense(bk, [])
            bk.res = bk.car
            return None
        if op == "TAG_SET":
            if i.src == "LOGIC":
                rows = [i.a] if i.b is None else [i.a, i.b]
                s_and, s_nor = self._sense(bk, rows)
                bk.tag = _fn(i.fn, s_and, s_nor, full)
                st["boolean_ops"] += bk.cols
            elif i.src == "CARRY":
                self._sense(bk, [])
                bk.tag = bk.car
            else:
                bk.tag = full if i.src == "ONE" else 0
            st["tag_updates"] += bk.cols
            return None
        if op == "WRITE":
            st["external_writes"] += 1
            st["data_in_bits"] += bk.cols
            if i.mask not in (None, "TAG"):
                st["data_in_bits"] += bk.cols
            self._write(bk, i.d, to_int(i.data), i.mask)
            return None
        if op == "WRITEBACK":
            st["masked_writebacks" if i.mask is not None else "writebacks"] += 1
            self._write(bk, i.d, bk.res, i.mask)
            return None
        if op == "RESET":
            bk.res = bk.car = bk.tag = 0
            return None
        raise ValueError(op)

    # ---- host access (not counted) -------------------------------------------------
    def load(self, row, bits, bank=0):
        self.banks[bank].poke_row(row, bits)

    def peek(self, row, bank=0):
        return self.banks[bank].peek_row(row)

    def latches(self, bank=0):
        bk = self.banks[bank]
        return {k: to_bits(getattr(bk, k), self.cols) for k in ("res", "car", "tag")}

    def reset_stats(self):
        self.stats = {k: 0 for k in STAT_KEYS}

    # ---- trace ---------------------------------------------------------------------
    def _record(self, b, ins, bk, before, resp):
        ch = [[r, c, (before[r] >> c) & 1, (bk.mem[r] >> c) & 1]
              for r in range(bk.rows) if before[r] != bk.mem[r]
              for c in range(bk.cols) if ((before[r] ^ bk.mem[r]) >> c) & 1]
        self.trace.append({"n": len(self.trace), "bank": b, "instr": ins.text(),
                           "res": to_bits(bk.res, bk.cols), "car": to_bits(bk.car, bk.cols),
                           "tag": to_bits(bk.tag, bk.cols), "changes": ch,
                           "response": resp})

    def trace_json(self, indent=None):
        return json.dumps({"rows": self.rows, "cols": self.cols, "banks": len(self.banks),
                           "trace": self.trace}, indent=indent)
