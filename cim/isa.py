"""Internal instruction format. This is not a processor ISA and has no binary encoding.

An instruction is a small frozen record. Build one with the helper
functions below, e.g. LOGIC("XOR", 0, 1), then pass it to CIMBank.execute.

EFFECTS lists exactly which architectural state each instruction reads and
writes. M[r] = memory row r, RES/CAR/TAG = per-column latches.
"""
from dataclasses import dataclass
from typing import Optional, Tuple

from .column import ONE_INPUT, TWO_INPUT


@dataclass(frozen=True)
class Instr:
    op: str
    fn: Optional[str] = None          # logic function for LOGIC
    a: Optional[int] = None           # source row A
    b: Optional[int] = None           # source row B
    dest: Optional[int] = None        # destination row
    data: Optional[Tuple[int, ...]] = None
    mask: Optional[Tuple[int, ...]] = None


def _t(x):
    return None if x is None else tuple(x)


def READ(row):                       return Instr("READ", a=row)
def WRITE(row, data, mask=None):     return Instr("WRITE", dest=row, data=_t(data), mask=_t(mask))
def COPY(src, dst):                  return Instr("COPY", a=src, dest=dst)
def LOGIC(fn, a, b=None):            return Instr("LOGIC", fn=fn, a=a, b=b)
def NOT(row):                        return Instr("LOGIC", fn="NOT", a=row)
def ADD_BIT(a, b):                   return Instr("ADD_BIT", a=a, b=b)
def CLEAR_CARRY():                   return Instr("CLEAR_CARRY")
def SET_TAG(row):                    return Instr("SET_TAG", a=row)
def CLEAR_TAG():                     return Instr("CLEAR_TAG")
def SET_ALL_TAGS():                  return Instr("SET_ALL_TAGS")
def WRITE_RESULT(dst):               return Instr("WRITE_RESULT", dest=dst)
def MASKED_WRITE_RESULT(dst):        return Instr("MASKED_WRITE_RESULT", dest=dst)
def RESET():                         return Instr("RESET")


LOGIC_FUNCTIONS = tuple(TWO_INPUT) + tuple(ONE_INPUT)

# op -> (reads, writes)
EFFECTS = {
    "READ":                ("M[a]",                 "RES"),
    "WRITE":               ("data, mask",           "M[dest] (only masked-in columns)"),
    "COPY":                ("M[a]",                 "RES, M[dest]   (= READ a; WRITE_RESULT dest)"),
    "LOGIC (2-input)":     ("M[a], M[b]",           "RES"),
    "LOGIC (NOT/PASS)":    ("M[a]",                 "RES"),
    "ADD_BIT":             ("M[a], M[b], CAR",      "RES, CAR"),
    "CLEAR_CARRY":         ("-",                    "CAR"),
    "SET_TAG":             ("M[a]",                 "TAG"),
    "CLEAR_TAG":           ("-",                    "TAG"),
    "SET_ALL_TAGS":        ("-",                    "TAG"),
    "WRITE_RESULT":        ("RES",                  "M[dest]"),
    "MASKED_WRITE_RESULT": ("RES, TAG",             "M[dest] where TAG=1"),
    "RESET":               ("-",                    "all M, RES, CAR, TAG"),
}
