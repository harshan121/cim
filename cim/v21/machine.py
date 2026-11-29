"""V2.1 functional model (Python golden model of the V2.1 candidate ISA).

Per lane (column) state: memory bits, RES, CAR, TAG (and OPA for the conventional baseline).

Commands (tuples, the same encoding as the transistor-level harness scripts/v21/macro21.py):
  ("WRITE", d, bits, mask)        mask None | tuple | "TAG"
  ("WB", d, mask)                 M[d] <- RES
  ("OP2", a, b, fn, mode)         two memory operands A = M[a], B = M[b]
  ("OPR", b, fn, mode)            A = RES (local feedback), B = M[b]
  ("READ", a[, un[, dest]])       RES (or TAG) <- M[a] (un = COPY) or NOT M[a] (un = NOT)
  ("LOCAL", dest, src)            RES / TAG <- CAR | 0 | 1 ; CAR <- 0 | 1
  fn: name or 4-bit truth table T, F(A, B) = T[2A + B]
  mode: logic (RES <- F) | tag (TAG <- F) | add (RES <- A^B^CAR, CAR <- maj) |
        sub (B inverted) | cmp / cmpsub (carry only)

Architecture capabilities (Caps) decide which commands exist; the kernels choose sequences
accordingly, so command counts are architecture-specific and explicit.
"""
from dataclasses import dataclass

FN = {"AND": 0b1000, "ANDN": 0b0100, "NANDN": 0b1011, "XOR": 0b0110, "XNOR": 0b1001, "OR": 0b1110,
      "NOR": 0b0001, "NAND": 0b0111, "A": 0b1100, "NOTA": 0b0011, "B": 0b1010, "NOTB": 0b0101,
      "ZERO": 0, "ONE": 0b1111, "NANDB": 0b1101, "ORN": 0b1101, "NORN": 0b0010}
V2_FUNCS = {"AND", "OR", "XOR", "XNOR", "NAND", "NOR"}


@dataclass(frozen=True)
class Caps:
    name: str
    lut16: bool            # any of the 16 two-input functions
    native_sub: bool       # A + ~B + CAR in one command, carry-only execution
    feedback: bool         # RES as operand A (OPR)
    local_direct: bool     # local transfers without precharge / sensing
    two_operand_access: bool  # both operands in one array access (split WL)


ARCH = {
    "iref":   Caps("iref", False, False, False, False, True),
    "i21d":   Caps("i21d", False, False, False, True, True),
    "i21":    Caps("i21", True, True, False, True, True),
    "i21fb":  Caps("i21fb", True, True, True, True, True),
    "conv21": Caps("conv21", True, True, True, True, False),
}


def truth(fn):
    return fn if isinstance(fn, int) else FN[fn or "ZERO"]


class Machine21:
    def __init__(self, rows, cols, arch="i21fb"):
        self.rows, self.cols = rows, cols
        self.caps = ARCH[arch]
        self.arch = arch
        self.mem = [[0] * cols for _ in range(rows)]
        self.res = [0] * cols
        self.car = [0] * cols
        self.tag = [0] * cols
        self.log = []                      # executed commands (architecture-level)

    # ---- validation of architecture capabilities
    def check(self, p):
        c, op = self.caps, p[0]
        if op == "OPR" and not c.feedback:
            raise ValueError(f"{self.arch}: no RES feedback")
        if op in ("OP2", "OPR"):
            fn, mode = p[-2], p[-1]
            if mode in ("sub", "cmp", "cmpsub") and not c.native_sub:
                raise ValueError(f"{self.arch}: no native {mode}")
            if mode in ("logic", "tag") and not c.lut16 and truth(fn) not in {FN[f] for f in V2_FUNCS}:
                raise ValueError(f"{self.arch}: function {fn} not available")
        if op == "OP2" and p[1] == p[2]:
            raise ValueError("OP2: source rows must be distinct (ISA restriction kept in V2.1)")
        for r in self._rows(p):
            if not 0 <= r < self.rows:
                raise ValueError(f"row {r} out of range")

    def _rows(self, p):
        op = p[0]
        if op in ("WRITE", "WB", "READ", "OPR"):
            return [p[1]]
        if op == "OP2":
            return [p[1], p[2]]
        return []

    def execute(self, p):
        self.check(p)
        self.log.append(p)
        op = p[0]
        C = self.cols
        if op in ("WRITE", "WB"):
            d = p[1]
            mask = p[3] if op == "WRITE" else p[2]
            for c in range(C):
                en = self.tag[c] if mask == "TAG" else (1 if mask is None else mask[c])
                if en:
                    self.mem[d][c] = p[2][c] if op == "WRITE" else self.res[c]
            return
        if op == "LOCAL":
            dest, src = p[1], p[2]
            for c in range(C):
                v = self.car[c] if src == "CAR" else src
                if dest == "RES":
                    self.res[c] = v
                elif dest == "TAG":
                    self.tag[c] = v
                else:
                    if src == "CAR":
                        raise ValueError("CAR <- CAR")
                    self.car[c] = v
            return
        for c in range(C):
            if op == "READ":                   # ("READ", a[, "COPY"|"NOT"[, "res"|"tag"]])
                A = B = self.mem[p[1]][c]
                un = p[2] if len(p) > 2 else "COPY"
                fn, mode = ("A" if un == "COPY" else "NOTA"), ("tag" if len(p) > 3 and p[3] == "tag" else "logic")
            elif op == "OP2":
                A, B, fn, mode = self.mem[p[1]][c], self.mem[p[2]][c], p[3], p[4]
            else:
                A, B, fn, mode = self.res[c], self.mem[p[1]][c], p[2], p[3]
            if mode in ("add", "sub", "cmp", "cmpsub"):
                Bp = 1 - B if mode in ("sub", "cmpsub") else B
                s, cy = A ^ Bp ^ self.car[c], int(A + Bp + self.car[c] >= 2)
                if mode in ("add", "sub"):
                    self.res[c] = s
                self.car[c] = cy
            else:
                F = (truth(fn) >> (2 * A + B)) & 1
                if mode == "tag":
                    self.tag[c] = F
                else:
                    self.res[c] = F

    def run(self, prog):
        for p in prog:
            self.execute(p)

    # ---- host-side helpers (not array commands)
    def load(self, rows, values):
        for k, r in enumerate(rows):
            self.execute(("WRITE", r, tuple((v >> k) & 1 for v in values), None))

    def peek(self, rows, signed=False):
        out = []
        w = len(rows)
        for c in range(self.cols):
            u = sum(self.mem[r][c] << k for k, r in enumerate(rows))
            out.append(u - (1 << w) if signed and u >> (w - 1) else u)
        return out
