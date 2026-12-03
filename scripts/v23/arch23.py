"""V2.3 functional / architectural benchmark of the computational-column organizations (no SPICE).

Organizations (all with the split-WL 6T cell and two independent single-ended SAs, 64 lanes = 64 columns):
  A   as built (I+, i21fb): RES / CAR / TAG, RES feedback as operand A (OPR, amux21), separate WB commands,
      16-function LUT, native subtract / compare.                                                  219 T / column
  B   CRAM-style reduced state (Wang JSSC 2020; FlexSpIM): NO RES feedback. Every result write is FUSED into the
      producing command (sense -> logic -> RES (write-data register) -> write phase in one command); RES is no
      longer an operand: amux21 removed. RES / CAR / TAG stay edge-triggered dffs (a transparent latch would still be
      open when CAR updates in the same command / when the SA resets: 0.5 ns strobes).                197 T / column
  C   B with a fixed symmetric function set instead of the LUT (CRAM / CASH-style AND, OR, XOR, NAND, NOR, XNOR,
      ADD / SUB): the fixed gates + carry of col_i21d (46 T, netlist) replace lut4 + carry21 (54 T), plus an
      estimated 8 T operand-B polarity select for native subtract (col_i21d has none).              197 T / column
  B2  conventional single-port column (conv21) as built: LOADA + OPB per two-operand step.          224 T / column

Command streams: the V2.1 kernels (cim/v21/kernels.py) executed on the V2.1 functional model (Machine21), checked
against Python arithmetic. For B / C the stream of the corresponding no-feedback capability set is post-processed:
every RES-producing command immediately followed by WB is fused; any RES value that is NOT written back by the
immediately following command is a violation (B / C have no readable RES) and raises.
Pricing [A from M]: measured per-command time / energy of the 16 x 64 arrays (characterization/
v21_primitive_costs_{tt64,ss64}.csv). Fused command time = t(producer) + t(WB) - 0.40 ns (the second command's
decode 3 ticks + the first command's GAP 4 + RESP 1 ticks are not repeated); fused energy = E(producer) + E(WB)
(no saving claimed; the removed amux21 energy is reported separately as the bound "E_B_lo").
  python3 scripts/v23/arch23.py  -> results/v2.3/arch23.json, arch23.csv
"""
import csv
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [REPO]
from cim.v21 import kernels as K                  # noqa: E402
from cim.v21 import machine as MM                 # noqa: E402
from cim.v21.machine import Machine21, FN         # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")
COLS = 64
ROWS = 256                                        # functional capacity for the benchmark (no physical claim)
FUSE_SAVE_NS = 0.40
HW = {"A": 219, "Af": 219, "B": 197, "C": 197, "D": 197, "B2": 224}
HW_NOTE = {
    "A": "as built (results/v2.3/audit_devices.json)",
    "Af": "A + the fused sense->write command where a WB directly follows (RES feedback kept): reference only",
    "B": "A - amux21 (22)",
    "D": "reference only: B with the asymmetric AND/NOR pair (01 = 10 merged): symmetric functions + ADD in one access; asymmetric functions and SUB / CMP via a temporary row (sec. 10)",
    "C": "B - lut4 (32) - carry21 (22) + col_i21d logic+carry (46) + B-polarity mux (8, estimate)",
    "B2": "as built",
}
MM.ARCH["B"] = MM.Caps("B", True, True, False, True, True)
MM.ARCH["C"] = MM.Caps("C", False, True, False, True, True)
MM.ARCH["D"] = MM.Caps("D", False, False, False, True, True)
MODEL = {"A": "i21fb", "Af": "i21fb", "B": "B", "C": "C", "D": "D", "B2": "conv21"}
TABLE = {"A": "i21fb", "Af": "i21fb", "B": "i21fb", "C": "i21fb", "D": "i21fb", "B2": "conv21"}


def load_costs(path):
    T = {}
    for r in csv.DictReader(open(path)):
        T.setdefault(r["arch"], {})[r["command"]] = (float(r["energy_total_fJ"]), float(r["time_ns"]),
                                                     float(r["amux_fJ"] or 0))
    return T


def kind(p, b2):
    op = p[0]
    if op == "OP2":
        m = {"add": "add", "sub": "sub", "cmpsub": "cmpsub", "cmp": "cmpsub", "tag": "logic"}.get(p[4], "logic")
        return ["LOADA", f"OPB_{m}"] if b2 else [f"OP2_{m}"]
    if op == "OPR":
        return [f"OPR_{'add' if p[3] == 'add' else 'logic'}"]
    if op == "READ":
        return ["READ"]
    if op == "WB":
        return ["WB_masked" if p[2] is not None else "WB"]
    if op == "WRITE":
        return ["WRITE"]
    if op == "LOCAL":
        return [f"LOCAL_{p[1]}_{p[2]}"]
    return [op]


def writes_res(p):
    op = p[0]
    if op == "OP2":
        return p[4] in ("logic", "add", "sub")
    if op == "OPR":
        return p[3] in ("logic", "add", "sub")
    if op == "READ":
        return not (len(p) > 3 and p[3] == "tag")
    if op == "LOCAL":
        return p[1] == "RES"
    return False


def fuse(cmds, strict=True):
    """B / C: pair every RES producer with the immediately following WB; any other RES use is illegal.
    strict=False (Af): opportunistic fusion, RES feedback kept."""
    out, i, live = [], 0, False
    while i < len(cmds):
        p = cmds[i]
        if not strict:
            if writes_res(p) and i + 1 < len(cmds) and cmds[i + 1][0] == "WB":
                out.append((p, cmds[i + 1]))
                i += 2
            else:
                out.append((p,))
                i += 1
            continue
        if p[0] == "WB":
            raise ValueError(f"WB without an immediately preceding producer at {i}: {p}")
        if writes_res(p):
            if i + 1 < len(cmds) and cmds[i + 1][0] == "WB":
                out.append((p, cmds[i + 1]))
                i += 2
                continue
            # a RES value that is never written back is dead in B / C (no readable RES): drop-check
            j = i + 1
            while j < len(cmds) and not writes_res(cmds[j]) and cmds[j][0] != "WB" and cmds[j][0] != "OPR":
                j += 1
            if j < len(cmds) and cmds[j][0] in ("WB", "OPR"):
                raise ValueError(f"RES reused later (not fusable) at {i}: {p} -> {cmds[j]}")
        out.append((p,))
        i += 1
    return out


def price(stream, table, b2, fused):
    E = T = Eamux = 0.0
    miss = set()
    for item in stream:
        for p in item:
            for k in kind(p, b2):
                if k not in table:
                    miss.add(k)
                    continue
                e, t, am = table[k]
                E += e
                T += t
                Eamux += am
        if fused and len(item) == 2:
            T -= FUSE_SAVE_NS
    return E, T, Eamux, sorted(miss)


# ------------------------------------------------------------------------------- workloads
def sx(v, w):
    return v - (1 << w) if v >> (w - 1) else v


def wl_defs(rng):
    W = {}

    def mk(name, w, body):
        W[name] = (w, body)

    def vals(w):
        return [rng.randrange(1 << w) for _ in range(COLS)]

    for w in (8, 16):
        for fn in ("AND", "XOR", "ANDN"):
            def f(m, L, w=w, fn=fn):
                a, b, d = L.alloc(w), L.alloc(w), L.alloc(w)
                va, vb = vals(w), vals(w)
                m.load(a, va)
                m.load(b, vb)
                n0 = len(m.log)
                if m.caps.lut16 or fn != "ANDN":
                    K.logic(m, fn, a, b, d)
                else:                       # C: A & ~B = (A XOR B) AND A ... two fused steps via a temporary row
                    t = L.alloc(1)[0]
                    for k in range(w):
                        m.execute(("OP2", a[k], b[k], "XOR", "logic"))
                        m.execute(("WB", t, None))
                        m.execute(("OP2", a[k], t, "AND", "logic"))
                        m.execute(("WB", d[k], None))
                T = FN[fn]
                ref = [sum(((T >> (2 * ((x >> k) & 1) + ((y >> k) & 1))) & 1) << k for k in range(w))
                       for x, y in zip(va, vb)]
                return n0, m.peek(d) == ref
            mk(f"{fn.lower()}{w}", w, f)
    for w in (8, 16):
        def fadd(m, L, w=w):
            a, b, d = L.alloc(w), L.alloc(w), L.alloc(w)
            va, vb = vals(w), vals(w)
            m.load(a, va)
            m.load(b, vb)
            n0 = len(m.log)
            K.add(m, L, a, b, d)
            return n0, m.peek(d) == [(x + y) % (1 << w) for x, y in zip(va, vb)]
        mk(f"add{w}", w, fadd)

        def fadds(m, L, w=w):              # signed: (w/2)-bit signed a, sign-extended, + w-bit signed b
            h = w // 2
            a, b, d = L.alloc(h), L.alloc(w), L.alloc(w)
            va, vb = [rng.randrange(1 << h) for _ in range(COLS)], vals(w)
            m.load(a, va)
            m.load(b, vb)
            n0 = len(m.log)
            K.add(m, L, a, b, d, signed=True)
            return n0, m.peek(d, signed=True) == [sx((sx(x, h) + sx(y, w)) % (1 << w), w) for x, y in zip(va, vb)]
        mk(f"adds{w}", w, fadds)

        def fsub(m, L, w=w):
            a, b, d, t = L.alloc(w), L.alloc(w), L.alloc(w), L.alloc(1)[0]
            va, vb = vals(w), vals(w)
            m.load(a, va)
            m.load(b, vb)
            n0 = len(m.log)
            K.sub(m, L, a, b, d, tmp=t)
            return n0, m.peek(d) == [(x - y) % (1 << w) for x, y in zip(va, vb)]
        mk(f"sub{w}", w, fsub)

        def fcmp(m, L, w=w, signed=False):
            a, b, t = L.alloc(w), L.alloc(w), L.alloc(1)[0]
            va, vb = vals(w), vals(w)
            m.load(a, va)
            m.load(b, vb)
            n0 = len(m.log)
            K.compare_ge(m, L, a, b, tmp=t, signed=signed)
            f = (lambda v: sx(v, w)) if signed else (lambda v: v)
            return n0, m.car == [int(f(x) >= f(y)) for x, y in zip(va, vb)]
        mk(f"cmpu{w}", w, fcmp)
        mk(f"cmps{w}", w, lambda m, L, w=w: fcmp(m, L, w, True))

        def fsel(m, L, w=w):               # d = c ? a : b   (TAG predication, two masked moves)
            a, b, d, c = L.alloc(w), L.alloc(w), L.alloc(w), L.alloc(1)[0]
            va, vb = vals(w), vals(w)
            cond = [rng.randint(0, 1) for _ in range(COLS)]
            m.load(a, va)
            m.load(b, vb)
            m.execute(("WRITE", c, tuple(cond), None))
            n0 = len(m.log)
            m.execute(("READ", c, "COPY", "tag"))
            for k in range(w):
                m.execute(("READ", a[k], "COPY", "res"))
                m.execute(("WB", d[k], "TAG"))
            m.execute(("READ", c, "NOT", "tag"))
            for k in range(w):
                m.execute(("READ", b[k], "COPY", "res"))
                m.execute(("WB", d[k], "TAG"))
            return n0, m.peek(d) == [x if q else y for x, y, q in zip(va, vb, cond)]
        mk(f"select{w}", w, fsel)

        def fminmax(m, L, w=w, kind_="max"):
            a, b, d, t = L.alloc(w), L.alloc(w), L.alloc(w), L.alloc(1)[0]
            va, vb = vals(w), vals(w)
            m.load(a, va)
            m.load(b, vb)
            n0 = len(m.log)
            K.compare_ge(m, L, a, b, tmp=t)                  # CAR = a >= b
            m.execute(("LOCAL", "TAG", "CAR"))
            first, second = (a, b) if kind_ == "max" else (b, a)
            for k in range(w):                               # where a >= b take `first`
                m.execute(("READ", first[k], "COPY", "res"))
                m.execute(("WB", d[k], "TAG"))
            m.execute(("READ", t, "COPY", "tag")) if False else None
            # complement the mask: TAG <- NOT CAR (CAR still holds a >= b)
            m.execute(("LOCAL", "RES", "CAR"))
            m.execute(("WB", t, None))
            m.execute(("READ", t, "NOT", "tag"))
            for k in range(w):
                m.execute(("READ", second[k], "COPY", "res"))
                m.execute(("WB", d[k], "TAG"))
            ref = [max(x, y) if kind_ == "max" else min(x, y) for x, y in zip(va, vb)]
            return n0, m.peek(d) == ref
        mk(f"max{w}", w, fminmax)
        mk(f"min{w}", w, lambda m, L, w=w: fminmax(m, L, w, "min"))

        def facc(m, L, w=w):
            a, d = L.alloc(w), L.alloc(w)
            va = vals(w)
            m.load(a, va)
            m.load(d, [0] * COLS)
            n0 = len(m.log)
            K.accumulate(m, L, d, a, 8)
            return n0, m.peek(d) == [(8 * x) % (1 << w) for x in va]
        mk(f"acc8x{w}", w, facc)

        def fmadd(m, L, w=w):
            a, d, c = L.alloc(w), L.alloc(w), L.alloc(1)[0]
            va = vals(w)
            cond = [rng.randint(0, 1) for _ in range(COLS)]
            m.load(a, va)
            m.execute(("WRITE", c, tuple(cond), None))
            m.load(d, [0] * COLS)
            n0 = len(m.log)
            K.masked_add(m, L, d, a, c)
            return n0, m.peek(d) == [x if q else 0 for x, q in zip(va, cond)]
        mk(f"maskadd{w}", w, fmadd)

        def fexpr(m, L, w=w):
            """e = (a + b) XOR c  -- multi-operation expression, intermediate not kept."""
            a, b, c, e = L.alloc(w), L.alloc(w), L.alloc(w), L.alloc(w)
            va, vb, vc = vals(w), vals(w), vals(w)
            for r, v in ((a, va), (b, vb), (c, vc)):
                m.load(r, v)
            n0 = len(m.log)
            m.execute(("LOCAL", "CAR", 0))
            for k in range(w):
                m.execute(("OP2", a[k], b[k], None, "add"))
                if m.caps.feedback:
                    m.execute(("OPR", c[k], "XOR", "logic"))
                    m.execute(("WB", e[k], None))
                else:
                    m.execute(("WB", e[k], None))
                    m.execute(("OP2", e[k], c[k], "XOR", "logic"))
                    m.execute(("WB", e[k], None))
            return n0, m.peek(e) == [((x + y) % (1 << w)) ^ z for x, y, z in zip(va, vb, vc)]
        mk(f"expr{w}", w, fexpr)

        def freuse(m, L, w=w):
            """s = a + b; e1 = s XOR c; e2 = s AND c  -- intermediate s reused (kept in memory)."""
            a, b, c, s, e1, e2 = (L.alloc(w) for _ in range(6))
            va, vb, vc = vals(w), vals(w), vals(w)
            for r, v in ((a, va), (b, vb), (c, vc)):
                m.load(r, v)
            n0 = len(m.log)
            m.execute(("LOCAL", "CAR", 0))
            for k in range(w):
                m.execute(("OP2", a[k], b[k], None, "add"))
                m.execute(("WB", s[k], None))
                if m.caps.feedback:
                    m.execute(("OPR", c[k], "XOR", "logic"))
                    m.execute(("WB", e1[k], None))
                else:
                    m.execute(("OP2", s[k], c[k], "XOR", "logic"))
                    m.execute(("WB", e1[k], None))
                m.execute(("OP2", s[k], c[k], "AND", "logic"))
                m.execute(("WB", e2[k], None))
            sv = [(x + y) % (1 << w) for x, y in zip(va, vb)]
            return n0, m.peek(e1) == [x ^ z for x, z in zip(sv, vc)] and m.peek(e2) == [x & z for x, z in zip(sv, vc)]
        mk(f"reuse{w}", w, freuse)
    for w in (4, 8):
        def fmul(m, L, w=w):
            a, b, p = L.alloc(w), L.alloc(w), L.alloc(2 * w)
            va, vb = vals(w), vals(w)
            m.load(a, va)
            m.load(b, vb)
            n0 = len(m.log)
            K.multiply(m, L, a, b, p)
            return n0, m.peek(p) == [x * y for x, y in zip(va, vb)]
        mk(f"mul{w}", w, fmul)
    return W


def run_one(org, body, seed):
    random.seed(seed)
    m = Machine21(ROWS, COLS, MODEL[org])
    L = K.Layout21(ROWS)
    L.init(m)
    n0, ok = body(m, L)
    cmds = m.log[n0:]
    rows_used = L.next + 3
    return cmds, ok, rows_used


def main():
    costs = {c: load_costs(os.path.join(REPO, "characterization", f"v21_primitive_costs_{c}64.csv"))
             for c in ("tt", "ss")}
    rows = []
    for name, (w, body) in wl_defs(random.Random(1)).items():
        for org in ("A", "Af", "B", "C", "D", "B2"):
            rng_state = random.Random(7)
            try:
                W2 = wl_defs(rng_state)[name][1]
                cmds, ok, used = run_one(org, W2, 7)
                fused = org in ("B", "C", "D", "Af")
                stream = fuse(cmds, org != "Af") if fused else [(p,) for p in cmds]
            except (ValueError, MemoryError) as e:
                rows.append({"workload": name, "org": org, "supported": False, "note": str(e)[:200]})
                continue
            nk = {}
            for p in cmds:
                nk[p[0]] = nk.get(p[0], 0) + 1
            sense = sum(1 for p in cmds if p[0] in ("OP2", "OPR", "READ")) + \
                (sum(1 for p in cmds if p[0] == "OP2") if org == "B2" else 0)
            writes = sum(1 for p in cmds if p[0] in ("WB", "WRITE"))
            rec = {"workload": name, "bits": w, "org": org, "supported": True, "correct": ok,
                   "commands": len(stream), "array_cycles": sum(len(kind(p, org == "B2")) for p in cmds),
                   "sensing_ops": sense, "array_writes": writes, "local_ops": nk.get("LOCAL", 0),
                   "feedback_ops": nk.get("OPR", 0), "fused_cmds": sum(1 for x in stream if len(x) == 2),
                   "rows_used": used, "lanes": COLS, "column_T": HW[org]}
            for c in ("tt", "ss"):
                E, T, Eam, miss = price(stream, costs[c][TABLE[org]], org == "B2", org in ("B", "C", "D", "Af"))
                rec[f"latency_ns_{c}"] = round(T, 2)
                rec[f"energy_pJ_{c}"] = round(E / 1e3, 2)
                if org in ("B", "C", "D"):
                    rec[f"energy_pJ_lo_{c}"] = round((E - Eam) / 1e3, 2)
                rec[f"missing_{c}"] = ";".join(miss)
            rows.append(rec)
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(os.path.join(OUT, "arch23.csv"), "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=keys)
        wr.writeheader()
        wr.writerows(rows)
    json.dump({"doc": __doc__, "hw_T_per_column": HW, "hw_note": HW_NOTE, "rows": rows},
              open(os.path.join(OUT, "arch23.json"), "w"), indent=1)
    bad = [r for r in rows if r.get("supported") and not r.get("correct")]
    print("rows", len(rows), "incorrect", len(bad), [(r["workload"], r["org"]) for r in bad])
    print(f"{'workload':12s} " + " | ".join(f"{o:>28s}" for o in ("A", "Af", "B", "C", "B2")))
    names = []
    for r in rows:
        if r["workload"] not in names:
            names.append(r["workload"])
    for n in names:
        cells = []
        for o in ("A", "Af", "B", "C", "B2"):
            r = next(x for x in rows if x["workload"] == n and x["org"] == o)
            if not r.get("supported"):
                cells.append(f"{'unsupported':>28s}")
            else:
                cells.append(f"c{r['commands']:4d} w{r['array_writes']:3d} {r['latency_ns_tt']:7.1f}ns {r['energy_pJ_tt']:7.1f}pJ")
        print(f"{n:12s} " + " | ".join(cells))


if __name__ == "__main__":
    main()
