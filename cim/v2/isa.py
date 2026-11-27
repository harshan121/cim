"""V2 instruction set: minimum programmable primitives for the SRAM CIM macro.

Three layers are kept separate (docs/v2_architecture.md, "Instruction semantics"):

PHYSICAL PRIMITIVES (one array cycle each, implemented by the column circuit)
  READ  a                 RES <- M[a]; M[a] is also returned on the response port
  LOGIC fn, a[, b]        RES <- fn(M[a], M[b])   fn in AND OR NOR NAND XOR XNOR
                          RES <- fn(M[a])          fn in NOT COPY
  ADD_BIT a, b            RES <- M[a] ^ M[b] ^ CAR ; CAR <- maj(M[a], M[b], CAR)
  CARRY_SET imm           CAR <- imm (0 or 1)
  CARRY_GET               RES <- CAR
  TAG_SET src[, fn, a, b] TAG <- 0 | 1 | CAR | fn(M[a][, M[b]])
  WRITE d, data, mask     M[d][c] <- data[c]  where mask selects column c
  WRITEBACK d, mask       M[d][c] <- RES[c]   where mask selects column c
  RESET                   RES, CAR, TAG <- 0   (memory is NOT cleared)
  NOP

  mask: None (all columns) | tuple of bits (command column mask) | "TAG".
  MASK_WRITEBACK d == WRITEBACK d, mask="TAG".

DERIVED INSTRUCTIONS (expanded by the controller into primitive cycles)
  MOVE a, d[, mask]       LOGIC COPY a ; WRITEBACK d, mask        (2 cycles, RES <- M[a])
  BROADCAST d, bit[, mask] WRITE d, (bit,)*cols, mask             (1 cycle, shared data line)

Masking semantics: masks gate MEMORY WRITES ONLY. RES, CAR and TAG are updated in
every column by every instruction that writes them, whatever TAG holds.

How the circuit produces the non-memory operands (no extra datapath):
  * SAE not fired: both sense outputs are 0  -> (s_and, s_nor) = (0, 0)
  * SAE fired with no wordline on precharged bitlines -> (1, 1)
  The column functions of these virtual operands give the constants and carry access:
    (1,1): x = NOR(1,1) = 0, sum = CAR, cout = 1  -> CARRY_GET (clock RES, select SUM)
                                                     CARRY_SET 1 (clock CAR)
                                                     TAG_SET CARRY (clock TAG, select SUM)
    (0,0): AND = 0, OR = 1                        -> TAG_SET 0 / 1, RESET of RES / TAG
  CARRY_SET 0 uses the carry-clear gate (V1 circuit).
"""
from dataclasses import dataclass
from typing import Optional, Tuple, Union

TWO_INPUT_FNS = ("AND", "OR", "NOR", "NAND", "XOR", "XNOR")
ONE_INPUT_FNS = ("NOT", "COPY")
LOGIC_FNS = TWO_INPUT_FNS + ONE_INPUT_FNS
TAG_CONST = ("ZERO", "ONE", "CARRY")

PRIMITIVES = ("NOP", "READ", "WRITE", "LOGIC", "ADD_BIT", "CARRY_SET", "CARRY_GET",
              "TAG_SET", "WRITEBACK", "RESET")
DERIVED = ("MOVE", "BROADCAST")
OPS = PRIMITIVES + DERIVED

# binary encoding shared with the RTL (rtl/cim_pkg.sv)
OPCODE = {op: i for i, op in enumerate(OPS)}
FNCODE = {fn: i for i, fn in enumerate(LOGIC_FNS)}           # 0..7
TAGSRC = {"LOGIC": 0, "ZERO": 1, "ONE": 2, "CARRY": 3}
MASKSRC = {"ALL": 0, "CMD": 1, "TAG": 2}

Mask = Union[None, str, Tuple[int, ...]]


@dataclass(frozen=True)
class Instr:
    op: str
    fn: Optional[str] = None
    a: Optional[int] = None
    b: Optional[int] = None
    d: Optional[int] = None
    data: Optional[Tuple[int, ...]] = None
    mask: Mask = None
    imm: Optional[int] = None
    src: Optional[str] = None           # TAG_SET source

    @property
    def mask_src(self):
        if self.mask is None:
            return "ALL"
        return "TAG" if self.mask == "TAG" else "CMD"

    def text(self):
        parts = [self.op]
        for k in ("src", "fn", "a", "b", "d", "imm"):
            v = getattr(self, k)
            if v is not None:
                parts.append(f"{k}={v}")
        if self.data is not None:
            parts.append("data=" + "".join(map(str, self.data)))
        if self.mask is not None:
            parts.append("mask=" + (self.mask if self.mask == "TAG" else "".join(map(str, self.mask))))
        return " ".join(parts)


def _t(x):
    if x is None or x == "TAG":
        return x
    return tuple(int(b) for b in x)


def NOP():                              return Instr("NOP")
def READ(a):                            return Instr("READ", a=a)
def WRITE(d, data, mask=None):          return Instr("WRITE", d=d, data=_t(data), mask=_t(mask))
def LOGIC(fn, a, b=None):               return Instr("LOGIC", fn=fn, a=a, b=b)
def NOT(a):                             return Instr("LOGIC", fn="NOT", a=a)
def ADD_BIT(a, b):                      return Instr("ADD_BIT", a=a, b=b)
def CARRY_SET(imm):                     return Instr("CARRY_SET", imm=int(imm))
def CARRY_GET():                        return Instr("CARRY_GET")
def WRITEBACK(d, mask=None):            return Instr("WRITEBACK", d=d, mask=_t(mask))
def MASK_WRITEBACK(d):                  return Instr("WRITEBACK", d=d, mask="TAG")
def RESET():                            return Instr("RESET")
def MOVE(a, d, mask=None):              return Instr("MOVE", a=a, d=d, mask=_t(mask))
def BROADCAST(d, bit, mask=None):       return Instr("BROADCAST", d=d, imm=int(bit), mask=_t(mask))


def TAG_SET(src, a=None, b=None, fn=None):
    """TAG_SET("ZERO"|"ONE"|"CARRY") or TAG_SET(fn, a[, b]) with fn a LOGIC function."""
    if src in TAG_CONST:
        return Instr("TAG_SET", src=src)
    if src in LOGIC_FNS:
        return Instr("TAG_SET", src="LOGIC", fn=src, a=a, b=b)
    if src == "LOGIC":
        return Instr("TAG_SET", src="LOGIC", fn=fn, a=a, b=b)
    raise ValueError(f"unknown TAG_SET source {src!r}")


# What each instruction reads and writes (architectural state).
EFFECTS = {
    "READ":       ("M[a]",              "RES, response"),
    "WRITE":      ("data, mask[, TAG]", "M[d] in selected columns"),
    "LOGIC":      ("M[a][, M[b]]",      "RES"),
    "ADD_BIT":    ("M[a], M[b], CAR",   "RES, CAR"),
    "CARRY_SET":  ("imm",               "CAR"),
    "CARRY_GET":  ("CAR",               "RES"),
    "TAG_SET":    ("const | CAR | M[a][, M[b]]", "TAG"),
    "WRITEBACK":  ("RES, mask[, TAG]",  "M[d] in selected columns"),
    "RESET":      ("-",                 "RES, CAR, TAG"),
    "MOVE":       ("M[a], mask[, TAG]", "RES, M[d] in selected columns"),
    "BROADCAST":  ("imm, mask[, TAG]",  "M[d] in selected columns"),
    "NOP":        ("-",                 "-"),
}

# Hardware cycle classes (cost model keys, controller phase sequences).
#   compute2 : precharge, two source wordlines, sense, latch
#   compute1 : precharge, one source wordline, sense, latch
#   sense0   : precharge, sense with no wordline (virtual operands (1,1)), latch
#   latch    : latch clocks only (SA idle -> virtual operands (0,0) or carry clear)
#   write    : precharge, write driver + destination wordline
LAYER = {op: "physical" for op in PRIMITIVES}
LAYER.update({op: "derived" for op in DERIVED})


def cycles(ins):
    """List of hardware cycle classes executed for one instruction."""
    op = ins.op
    if op == "NOP":
        return []
    if op == "READ":
        return ["compute1"]
    if op == "LOGIC":
        return ["compute2" if ins.fn in TWO_INPUT_FNS else "compute1"]
    if op == "ADD_BIT":
        return ["compute2"]
    if op == "CARRY_SET":
        return ["latch" if ins.imm == 0 else "sense0"]
    if op == "CARRY_GET":
        return ["sense0"]
    if op == "TAG_SET":
        if ins.src == "LOGIC":
            return ["compute2" if ins.fn in TWO_INPUT_FNS else "compute1"]
        return ["sense0" if ins.src == "CARRY" else "latch"]
    if op in ("WRITE", "WRITEBACK", "BROADCAST"):
        return ["write"]
    if op == "MOVE":
        return ["compute1", "write"]
    if op == "RESET":
        return ["latch"]
    raise ValueError(op)


def expand(ins, cols):
    """Derived instruction -> list of primitives (identity for primitives)."""
    if ins.op == "MOVE":
        return [LOGIC("COPY", ins.a), WRITEBACK(ins.d, ins.mask)]
    if ins.op == "BROADCAST":
        return [WRITE(ins.d, [ins.imm] * cols, ins.mask)]
    return [ins]
