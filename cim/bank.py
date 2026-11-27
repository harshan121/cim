"""One abstract CIM bank: memory array + bitline sensing + per-column units.

CIMBank.execute(instr) is the only way architectural state changes. It
updates the counters and can also record an execution trace.
"""
import json

from . import bitline
from .array import MemoryArray, check_bits
from .column import ColumnUnits, ONE_INPUT, TWO_INPUT
from .isa import Instr, WRITE

# name -> (level, meaning). "array" = counted once per array-wide operation;
# "column" = summed over columns (one per column per event).
COUNTER_DEFS = {
    "instructions":            ("array",  "Instructions issued (COPY counts as 1)."),
    "single_row_reads":        ("array",  "One-wordline senses latched unchanged: READ, COPY read phase, SET_TAG."),
    "single_row_evaluations":  ("array",  "One-wordline senses followed by column logic: LOGIC NOT/PASS."),
    "two_row_evaluations":     ("array",  "Two-wordline senses: 2-input LOGIC, ADD_BIT. One eval = 2 source activations."),
    "source_wordline_activations": ("array", "Wordlines asserted for sensing (1 per single-row op, 2 per two-row op)."),
    "write_row_activations":   ("array",  "Destination wordlines asserted for writing (masked or not; RESET excluded)."),
    "write_operations":        ("array",  "Unmasked row writes: WRITE without mask, WRITE_RESULT, COPY write phase."),
    "masked_write_operations": ("array",  "Masked row writes: WRITE with mask, MASKED_WRITE_RESULT."),
    "resets":                  ("array",  "RESET instructions (global clear; physical cost depends on the implementation)."),
    "boolean_evaluations":     ("column", "Per-column Boolean function evaluations by LOGIC (cols per instruction)."),
    "full_adder_evaluations":  ("column", "Per-column full-adder evaluations by ADD_BIT (cols per instruction)."),
    "processed_bits":          ("column", "Stored operand bits fed into column logic (LOGIC/ADD_BIT: sources x cols)."),
    "modified_bits":           ("column", "Memory cells whose stored value actually changed."),
    "carry_updates":           ("column", "Carry-latch writes (ADD_BIT, CLEAR_CARRY: cols each)."),
    "tag_updates":             ("column", "Tag-latch writes (SET_TAG, CLEAR_TAG, SET_ALL_TAGS: cols each)."),
}


class CIMBank:
    def __init__(self, rows=8, cols=8, max_sources=2, trace=False):
        self.mem = MemoryArray(rows, cols, max_sources)
        self.units = ColumnUnits(cols)
        self.counters = {k: 0 for k in COUNTER_DEFS}
        self.tracing = trace
        self.trace = []

    @property
    def rows(self): return self.mem.rows

    @property
    def cols(self): return self.mem.cols

    # ---- helpers ---------------------------------------------------------
    def _count(self, **kw):
        for k, v in kw.items():
            self.counters[k] += v

    def _sense(self, rows):
        s_and, s_nor = bitline.sense(self.mem, rows)
        self._count(source_wordline_activations=len(rows))
        return s_and, s_nor

    def _write(self, dst, data, mask=None):
        changes = self.mem.write_row(dst, list(data), None if mask is None else list(mask))
        if mask is None:
            self._count(write_operations=1)
        else:
            self._count(masked_write_operations=1)
        self._count(write_row_activations=1, modified_bits=len(changes))
        return changes

    def _require_rows(self, instr, *fields):
        for f in fields:
            self.mem.check_row(getattr(instr, f))

    def _require_none(self, instr, *fields):
        for f in fields:
            if getattr(instr, f) is not None:
                raise ValueError(f"{instr.op} takes no '{f}' argument")

    # ---- execution -------------------------------------------------------
    def execute(self, instr):
        if not isinstance(instr, Instr):
            raise TypeError("execute() expects an Instr")
        handler = getattr(self, "_op_" + instr.op, None)
        if handler is None:
            raise ValueError(f"unknown instruction {instr.op!r}")
        changes = handler(instr) or []
        self.counters["instructions"] += 1
        if self.tracing:
            self._record(instr, changes)
        return changes

    def run(self, program):
        for instr in program:
            self.execute(instr)

    def _op_READ(self, i):
        self._require_rows(i, "a")
        self._require_none(i, "b", "dest", "data", "mask", "fn")
        s_and, _ = self._sense([i.a])
        self.units.latch_result(s_and)
        self._count(single_row_reads=1)

    def _op_WRITE(self, i):
        self._require_rows(i, "dest")
        self._require_none(i, "a", "b", "fn")
        if i.data is None:
            raise ValueError("WRITE needs data")
        check_bits(list(i.data), self.cols)
        return self._write(i.dest, i.data, i.mask)

    def _op_COPY(self, i):
        self._require_rows(i, "a", "dest")
        self._require_none(i, "b", "data", "mask", "fn")
        s_and, _ = self._sense([i.a])          # read phase
        self.units.latch_result(s_and)
        self._count(single_row_reads=1)
        return self._write(i.dest, self.units.result)   # write phase

    def _op_LOGIC(self, i):
        self._require_none(i, "dest", "data", "mask")
        self._require_rows(i, "a")
        if i.fn in TWO_INPUT:
            self._require_rows(i, "b")
            s_and, s_nor = self._sense([i.a, i.b])
            self._count(two_row_evaluations=1, processed_bits=2 * self.cols)
        elif i.fn in ONE_INPUT:
            self._require_none(i, "b")
            s_and, s_nor = self._sense([i.a])
            self._count(single_row_evaluations=1, processed_bits=self.cols)
        else:
            raise ValueError(f"unknown logic function {i.fn!r}")
        self.units.logic(i.fn, s_and, s_nor)
        self._count(boolean_evaluations=self.cols)

    def _op_ADD_BIT(self, i):
        self._require_rows(i, "a", "b")
        self._require_none(i, "dest", "data", "mask", "fn")
        s_and, s_nor = self._sense([i.a, i.b])
        self.units.add(s_and, s_nor)
        self._count(two_row_evaluations=1, processed_bits=2 * self.cols,
                    full_adder_evaluations=self.cols, carry_updates=self.cols)

    def _op_CLEAR_CARRY(self, i):
        self._require_none(i, "a", "b", "dest", "data", "mask", "fn")
        self.units.carry = [0] * self.cols
        self._count(carry_updates=self.cols)

    def _op_SET_TAG(self, i):
        self._require_rows(i, "a")
        self._require_none(i, "b", "dest", "data", "mask", "fn")
        s_and, _ = self._sense([i.a])
        self.units.set_tag(s_and)
        self._count(single_row_reads=1, tag_updates=self.cols)

    def _op_CLEAR_TAG(self, i):
        self._require_none(i, "a", "b", "dest", "data", "mask", "fn")
        self.units.set_tag([0] * self.cols)
        self._count(tag_updates=self.cols)

    def _op_SET_ALL_TAGS(self, i):
        self._require_none(i, "a", "b", "dest", "data", "mask", "fn")
        self.units.set_tag([1] * self.cols)
        self._count(tag_updates=self.cols)

    def _op_WRITE_RESULT(self, i):
        self._require_rows(i, "dest")
        self._require_none(i, "a", "b", "data", "mask", "fn")
        return self._write(i.dest, self.units.result)

    def _op_MASKED_WRITE_RESULT(self, i):
        self._require_rows(i, "dest")
        self._require_none(i, "a", "b", "data", "mask", "fn")
        return self._write(i.dest, self.units.result, self.units.tag)

    def _op_RESET(self, i):
        self._require_none(i, "a", "b", "dest", "data", "mask", "fn")
        changes = self.mem.reset()
        self.units.reset()
        self._count(resets=1, modified_bits=len(changes))
        return changes

    # ---- convenience (issues counted WRITE instructions) -----------------
    def load_planes(self, base, planes):
        for k, p in enumerate(planes):
            self.execute(WRITE(base + k, p))

    # ---- trace -------------------------------------------------------------
    def _record(self, i, changes):
        sources = [r for r in (i.a, i.b) if r is not None]
        self.trace.append({
            "n": len(self.trace),
            "op": i.op if i.fn is None else f"{i.op}.{i.fn}",
            "sources": sources,
            "dest": i.dest,
            "result": list(self.units.result),
            "carry": list(self.units.carry),
            "tag": list(self.units.tag),
            "changes": [list(c) for c in changes],   # [row, col, old, new]
        })

    def trace_json(self, indent=None):
        return json.dumps({"rows": self.rows, "cols": self.cols, "trace": self.trace},
                          indent=indent)

    def reset_counters(self):
        self.counters = {k: 0 for k in COUNTER_DEFS}
