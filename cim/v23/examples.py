"""V2.3 frozen ISA: executable examples = the initial regression suite for the V3 RTL (Track B).

Each example is a list of commands for cim/v23/model.py plus the expected result, built from fixed seeds so that the
exported vectors (cim/v23/regression.json, `python3 -m cim.v23.examples`) are reproducible. Row map per example is
local (rows 0..63 of one 64 x 64 bank); lanes = 64 columns, LSB-first bit-serial operands (bit k of lane c in
row base + k, column c).
"""
import json
import os
import random

from cim.v23 import model as MD
from cim.v23.model import Cmd

COLS, ROWS = 64, 64


def _bits_writes(rows, values):
    """WRITE commands that place the integers `values` (one per lane) LSB-first into `rows`."""
    return [Cmd("WRITE", d=r, data=tuple((v >> k) & 1 for v in values)) for k, r in enumerate(rows)]


def _sx(v, w):
    return v - (1 << w) if v >> (w - 1) else v


def examples(seed=2023):
    rnd = random.Random(seed)
    vals = lambda w: [rnd.randrange(1 << w) for _ in range(COLS)]
    E = []

    def ex(name, setup, body, result_rows=None, signed=False, expect=None, expect_car=None):
        E.append({"name": name, "setup": setup, "body": body, "result_rows": result_rows, "signed": signed,
                  "expect": expect, "expect_car": expect_car})

    # 8-bit add  D = A + B (mod 256)
    A, B, D = list(range(0, 8)), list(range(8, 16)), list(range(16, 24))
    a, b = vals(8), vals(8)
    body = [Cmd("LOCAL", dest="CAR", src=0)] + [Cmd("OP", a=A[k], b=B[k], mode="add", dest=D[k]) for k in range(8)]
    ex("add8", _bits_writes(A, a) + _bits_writes(B, b), body, D, expect=[(x + y) % 256 for x, y in zip(a, b)])
    # 16-bit add
    A, B, D = list(range(0, 16)), list(range(16, 32)), list(range(32, 48))
    a, b = vals(16), vals(16)
    body = [Cmd("LOCAL", dest="CAR", src=0)] + [Cmd("OP", a=A[k], b=B[k], mode="add", dest=D[k]) for k in range(16)]
    ex("add16", _bits_writes(A, a) + _bits_writes(B, b), body, D, expect=[(x + y) % 65536 for x, y in zip(a, b)])
    # 8-bit subtract  D = A - B  (native: A + ~B + 1)
    A, B, D = list(range(0, 8)), list(range(8, 16)), list(range(16, 24))
    a, b = vals(8), vals(8)
    body = [Cmd("LOCAL", dest="CAR", src=1)] + [Cmd("OP", a=A[k], b=B[k], mode="sub", dest=D[k]) for k in range(8)]
    ex("sub8", _bits_writes(A, a) + _bits_writes(B, b), body, D, expect=[(x - y) % 256 for x, y in zip(a, b)])
    # unsigned and signed compare  CAR = (A >= B)
    for signed in (False, True):
        A, B = list(range(0, 8)), list(range(8, 16))
        a, b = vals(8), vals(8)
        body = [Cmd("LOCAL", dest="CAR", src=1)]
        for k in range(8):
            x, y = (B[k], A[k]) if (signed and k == 7) else (A[k], B[k])
            body.append(Cmd("OP", a=x, b=y, mode="cmp"))
        f = (lambda v: _sx(v, 8)) if signed else (lambda v: v)
        ex("cmps8" if signed else "cmpu8", _bits_writes(A, a) + _bits_writes(B, b), body,
           expect_car=[int(f(x) >= f(y)) for x, y in zip(a, b)])
    # conditional update  D = cond ? D + A : D   (TAG-predicated add; CAR runs in every lane, writes are gated)
    A, D, C = list(range(0, 8)), list(range(8, 16)), 20
    a, d = vals(8), vals(8)
    cond = [rnd.randint(0, 1) for _ in range(COLS)]
    body = [Cmd("READ", a=C, target="tag"), Cmd("LOCAL", dest="CAR", src=0)]
    body += [Cmd("OP", a=D[k], b=A[k], mode="add", dest=D[k], mask="TAG") for k in range(8)]
    ex("cond_add8", _bits_writes(A, a) + _bits_writes(D, d) + [Cmd("WRITE", d=C, data=tuple(cond))], body, D,
       expect=[(y + x) % 256 if q else y for x, y, q in zip(a, d, cond)])
    # select  D = cond ? A : B  (two TAG-masked moves)
    A, B, D, C = list(range(0, 8)), list(range(8, 16)), list(range(16, 24)), 30
    a, b = vals(8), vals(8)
    cond = [rnd.randint(0, 1) for _ in range(COLS)]
    m = MD.Macro(ROWS, COLS)
    MD.select(m, C, A, B, D)
    ex("select8", _bits_writes(A, a) + _bits_writes(B, b) + [Cmd("WRITE", d=C, data=tuple(cond))],
       [x for x, _ in m.log], D, expect=[x if q else y for x, y, q in zip(a, b, cond)])
    # 8 x 8 multiply  P = A * B (16 bit)
    A, B, Pp = list(range(0, 8)), list(range(8, 16)), list(range(16, 32))
    a, b = vals(8), vals(8)
    m = MD.Macro(ROWS, COLS)
    MD.multiply(m, A, B, Pp)
    ex("mul8", _bits_writes(A, a) + _bits_writes(B, b), [x for x, _ in m.log], Pp,
       expect=[x * y for x, y in zip(a, b)])
    # repeated accumulation  D += A, 8 times, in place (destination = source row)
    A, D = list(range(0, 8)), list(range(8, 24))
    a = vals(8)
    body = []
    for _ in range(8):
        body.append(Cmd("LOCAL", dest="CAR", src=0))
        body += [Cmd("OP", a=D[k], b=A[k], mode="add", dest=D[k]) for k in range(8)]
        body += [Cmd("OP", a=D[k], b=59, mode="add", dest=D[k]) for k in range(8, 16)]   # row 59 = zero row: carry ripple
    ex("acc8x16", _bits_writes(A, a) + _bits_writes(D, [0] * COLS) + [Cmd("WRITE", d=59, data=(0,) * COLS)], body,
       D, expect=[(8 * x) % 65536 for x in a])
    return E


def run(e, spec=None):
    m = MD.Macro(ROWS, COLS)
    for c in e["setup"]:
        assert m.execute(c).status == MD.OK
    m.log.clear()
    st = [m.execute(c).status for c in e["body"]]
    got = m.peek(e["result_rows"], e["signed"]) if e["result_rows"] else None
    ok = all(s == MD.OK for s in st) and (e["expect"] is None or got == e["expect"]) and \
        (e["expect_car"] is None or m.car == e["expect_car"])
    return ok, m.cost(spec)


def export(path=os.path.join(os.path.dirname(__file__), "regression.json")):
    spec = MD.load_spec()
    out = []
    for e in examples():
        ok, cost = run(e, spec)
        enc = lambda cs: [{k: v for k, v in vars(c).items()
                           if v is not None and not (k in ("inv", "op_id") and v == 0)
                           and not (k == "target" and c.op != "READ")} for c in cs]
        out.append({"name": e["name"], "pass": ok, "setup": enc(e["setup"]), "body": enc(e["body"]),
                    "result_rows": e["result_rows"], "expect": e["expect"], "expect_car": e["expect_car"],
                    "body_commands": len(e["body"]), "body_ticks": cost["ticks"],
                    "body_energy_pJ": round(cost["energy_pJ"], 2)})
    json.dump({"doc": __doc__, "tick_ps": spec["tick_ps"], "examples": out}, open(path, "w"), indent=1)
    return out


if __name__ == "__main__":
    for r in export():
        print(f"{r['name']:10s} {'PASS' if r['pass'] else 'FAIL'} cmds {r['body_commands']:4d} ticks {r['body_ticks']:6d}"
              f" energy {r['body_energy_pJ']:8.1f} pJ")
