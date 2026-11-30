"""V2.1 benchmarks: matched workloads on every architecture, executed (and checked) on the V2.1
functional model, priced with a MEASURED cost table.

  python3 bench21.py <cost_table.csv> <corner> <cols> <out.csv>

Cost table: characterization/v21_primitive_costs.csv rows (arch, corner, cols, command, energy_total_fJ,
time_ns) from anal21.py over instantiated-array runs. A command kind missing from the table is
reported in the 'missing' column (never filled with an estimate).

Architectures: iref, i21, i21fb (I+), i21fb_rs (I+ with single-operand READ), conv21 (B2).
Analytical, partly measured conventional references (labelled):
  B1  word-oriented SRAM + shared bit-parallel ALU: per W-bit element 2 row reads + 1 row write of
      the B2 array (measured, per 64-bit row) shared by 64 / W elements, + the measured registered
      ALU (results/v2/audit/conv_energy.json), one ALU op per cycle at 3.6 ns
  B3  banked conventional (two B2 banks): both operands in one access time (2 x measured B2 READ
      energy, 4.0 ns), otherwise B2 commands
Data layout: 'resident' (bit-plane already) and 'word' (W row writes per input field + W row
reads per output field for transposition; the transpose buffer itself is not modelled).
"""
import csv
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, REPO)
from cim.v21 import kernels as K                  # noqa: E402
from cim.v21 import graph as GR                   # noqa: E402
from cim.v21.machine import Machine21, FN         # noqa: E402

COLS_MODEL = 16


def load_table(path, corner, cols):
    T = {}
    for r in csv.DictReader(open(path)):
        if r["corner"] != corner or int(r["cols"]) != cols:
            continue
        arch = r["arch"] + ("_rs" if r.get("read_single") in ("True", "1") else "")
        T.setdefault(arch, {})[r["command"]] = (float(r["energy_total_fJ"]), float(r["time_ns"]))
    return T


def kinds(p, arch):
    op = p[0]
    a = arch.replace("_rs", "")
    if op == "OP2":
        mode = p[4]
        m = {"add": "add", "sub": "sub", "cmpsub": "cmpsub", "tag": "tag"}.get(mode, "logic")
        if a == "conv21":
            return ["LOADA", f"OPB_{m}"]
        return [f"OP2_{m}"]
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


def price(cmds, table, arch):
    E = T = 0.0
    miss = set()
    for p in cmds:
        for k in kinds(p, arch):
            kk = k
            if kk not in table:                         # fall back only between equivalent kinds
                kk = {"OP2_logic": "OP2_logic", "OPB_logic": "OPB_logic", "WB_masked": "WB"}.get(k, k)
            if kk not in table:
                miss.add(k)
                continue
            e, t = table[kk]
            E += e
            T += t
    return E, T, sorted(miss)


def fresh(arch, rows=256):
    m = Machine21(rows, COLS_MODEL, arch.replace("_rs", ""))
    L = K.Layout21(rows)
    L.init(m)
    return m, L


def vals(w, rng):
    return [rng.randrange(1 << w) for _ in range(COLS_MODEL)]


def workloads(rng):
    """name -> function(arch) -> (commands, check_ok, info)."""
    W = {}

    def arith(kind, w):
        def f(arch):
            m, L = fresh(arch)
            a, b, d, t = L.alloc(w), L.alloc(w), L.alloc(2 * w if kind == "mul" else w), L.alloc(1)[0]
            va, vb = vals(w, rng), vals(w, rng)
            m.load(a, va)
            m.load(b, vb)
            n0 = len(m.log)
            if kind == "add":
                K.add(m, L, a, b, d)
                ok = m.peek(d) == [(x + y) % (1 << w) for x, y in zip(va, vb)]
            elif kind == "sub":
                K.sub(m, L, a, b, d, tmp=t)
                ok = m.peek(d) == [(x - y) % (1 << w) for x, y in zip(va, vb)]
            elif kind == "cmpu":
                K.compare_ge(m, L, a, b, tmp=t)
                ok = m.car == [int(x >= y) for x, y in zip(va, vb)]
            elif kind == "cmps":
                K.compare_ge(m, L, a, b, tmp=t, signed=True)
                sx = lambda v: v - (1 << w) if v >> (w - 1) else v
                ok = m.car == [int(sx(x) >= sx(y)) for x, y in zip(va, vb)]
            elif kind == "mul":
                K.multiply(m, L, a, b, d)
                ok = m.peek(d) == [x * y for x, y in zip(va, vb)]
            elif kind == "acc8":
                m.load(d, [0] * COLS_MODEL)
                n0 = len(m.log)
                K.accumulate(m, L, d, a, 8)
                ok = m.peek(d) == [(8 * x) % (1 << w) for x in va]
            elif kind == "madd":
                c = L.alloc(1)[0]
                cond = [rng.randint(0, 1) for _ in range(COLS_MODEL)]
                m.execute(("WRITE", c, tuple(cond), None))
                m.load(d, [0] * COLS_MODEL)
                n0 = len(m.log)
                K.masked_add(m, L, d, a, c)
                ok = m.peek(d) == [x if k else 0 for x, k in zip(va, cond)]
            return m.log[n0:], ok, {"bits": w, "in_fields": 2, "out_fields": 1}
        return f
    for w in (1, 4, 8, 16, 32):
        for kind in ("add", "sub", "cmpu", "cmps", "acc8", "madd"):
            W[f"{kind}{w}"] = arith(kind, w)
        if w <= 16:
            W[f"mul{w}"] = arith("mul", w)

    def boolg(name, g, outs, n_in):
        def f(arch):
            m, L = fresh(arch)
            inputs = {r: [rng.randint(0, 1) for _ in range(COLS_MODEL)] for r in range(n_in)}
            for r, b in inputs.items():
                m.execute(("WRITE", r, tuple(b), None))
            n0 = len(m.log)
            cmds = GR.schedule(g, outs, arch.replace("_rs", ""), list(range(100, 140)))
            m.run(cmds)
            ref = GR.evaluate(g, inputs)
            ok = all(m.mem[d] == ref[k] for k, d in outs.items())
            return m.log[n0:], ok, {"bits": 1, "in_fields": n_in, "out_fields": len(outs)}
        W[name] = f
    X, A, O = FN["XOR"], FN["AND"], FN["OR"]

    def chain(n, fns):
        g = [("in", r) for r in range(n)]
        prev = 0
        for k in range(1, n):
            g.append(("op", fns[k % len(fns)], prev, k))
            prev = len(g) - 1
        return g, {len(g) - 1: 200}, n
    boolg("chain_short", *chain(4, [X, A, O]))
    boolg("chain_long", *chain(12, [X, A, O, X]))
    boolg("parity16", *chain(16, [X]))
    boolg("bitmap_filter8", *chain(8, [A]))

    def gf2_dot(k):                                  # XOR_i (a_i AND b_i)
        g = [("in", r) for r in range(2 * k)]
        terms = []
        for i in range(k):
            g.append(("op", A, i, k + i))
            terms.append(len(g) - 1)
        acc = terms[0]
        for t in terms[1:]:
            g.append(("op", X, acc, t))
            acc = len(g) - 1
        return g, {acc: 200}, 2 * k
    boolg("gf2_dot8", *gf2_dot(8))

    def maj(n):                                      # majority of 3 as MIG / AIG: ab + c(a + b)
        g = [("in", 0), ("in", 1), ("in", 2)]
        g += [("op", A, 0, 1), ("op", O, 0, 1), ("op", A, 2, 4), ("op", O, 3, 5)]
        return g, {6: 200}, 3
    boolg("majority3", *maj(3))

    def rand_aig(seed, n_in, n_op, xag=False):
        r = random.Random(seed)
        g = [("in", i) for i in range(n_in)]
        for _ in range(n_op):
            x, y = r.randrange(len(g)), r.randrange(len(g))
            T = r.choice([A, X] if xag else [A, FN["ANDN"], FN["NOR"]])
            g.append(("op", T, x, y))
        return g, {len(g) - 1: 200, len(g) - 2: 201}, n_in
    boolg("aig_rand24", *rand_aig(1, 8, 24))
    boolg("xag_rand24", *rand_aig(2, 8, 24, xag=True))
    return W


def b1_word(kind, w, tableB2, alu, C):
    """B1: word-oriented conventional SRAM + shared bit-parallel ALU (analytical from measured parts)."""
    if kind not in ("add", "sub", "cmpu", "cmps", "madd", "acc8", "mul"):
        return None
    rd, td = tableB2.get("READ", (None, None))
    wr, tw = tableB2.get("WRITE", (None, None))
    if rd is None or wr is None:
        return None
    lanes_per_row = max(1, C // w)
    rows = C / lanes_per_row                     # row accesses per C elements per operand
    nops = {"acc8": 8, "mul": w}.get(kind, 1)
    reads = 2 * rows * (1 if kind != "acc8" else 1 + 1 / 8)
    writes = rows * (2 if kind == "mul" else (0 if kind.startswith("cmp") else 1))
    e_alu = alu(w) * nops * C
    E = reads * rd + writes * wr + e_alu
    T = (reads + writes) * max(td, 3.6) + 0
    return E, T


def main():
    path, corner, C, out = sys.argv[1], sys.argv[2], int(sys.argv[3]), sys.argv[4]
    tables = load_table(path, corner, C)
    ce = {(r["module"], r["W"], r["op"]): r["energy_fJ_per_cycle_mean"]
          for r in json.load(open(os.path.join(REPO, "results", "v2", "audit", "conv_energy.json")))}
    alu = lambda w: (ce[("conv_alu", 8, "ADD")] * w / 8 if w <= 8 else
                     ce[("conv_alu", 8, "ADD")] + (ce[("conv_alu", 32, "ADD")] - ce[("conv_alu", 8, "ADD")]) * (w - 8) / 24)
    rng = random.Random(1)
    W = workloads(rng)
    rows = []
    for name, f in W.items():
        for arch in sorted(tables):
            try:
                cmds, ok, info = f(arch)
            except ValueError as e:
                rows.append({"workload": name, "arch": arch, "supported": False, "note": str(e)})
                continue
            E, T, miss = price(cmds, tables[arch], arch)
            word_cost = info["bits"] * (info["in_fields"] * tables[arch].get("WRITE", (0, 0))[0] +
                                        info["out_fields"] * tables[arch].get("READ", (0, 0))[0])
            word_time = info["bits"] * (info["in_fields"] * tables[arch].get("WRITE", (0, 0))[1] +
                                        info["out_fields"] * tables[arch].get("READ", (0, 0))[1])
            nk = {}
            for p in cmds:
                nk[p[0]] = nk.get(p[0], 0) + 1
            rows.append({"workload": name, "arch": arch, "supported": True, "correct": ok, "commands": len(cmds),
                         "op2": nk.get("OP2", 0), "opr": nk.get("OPR", 0), "reads": nk.get("READ", 0),
                         "writebacks": nk.get("WB", 0), "locals": nk.get("LOCAL", 0), "writes": nk.get("WRITE", 0),
                         "energy_pJ_per_vector": round(E / 1e3, 3), "energy_fJ_per_lane": round(E / C, 1),
                         "latency_ns": round(T, 2), "lanes": C, "throughput_lanes_per_ns": round(C / T, 3) if T else None,
                         "word_layout_extra_pJ": round(word_cost / 1e3, 3), "word_layout_extra_ns": round(word_time, 2),
                         "missing_costs": ";".join(miss), "evidence": "measured per-command costs x model command stream"})
        if name.rstrip("0123456789") in ("add", "sub", "cmpu", "cmps", "madd", "acc", "mul") and "conv21" in tables:
            w = int("".join(ch for ch in name if ch.isdigit()) or 1)
            kind = name.rstrip("0123456789")
            r = b1_word(kind if kind != "acc" else "acc8", w, tables["conv21"], alu, C)
            if r:
                rows.append({"workload": name, "arch": "B1_word_alu", "supported": True, "correct": None,
                             "energy_pJ_per_vector": round(r[0] / 1e3, 3), "energy_fJ_per_lane": round(r[0] / C, 1),
                             "latency_ns": round(r[1], 2), "lanes": C, "throughput_lanes_per_ns": round(C / r[1], 3),
                             "evidence": "ANALYTICAL: measured B2 row read / write + measured synthesized ALU"})
    keys = []
    for r in rows:
        keys += [k for k in r if k not in keys]
    with open(out, "w", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=keys)
        wr.writeheader()
        wr.writerows(rows)
    bad = [r for r in rows if r.get("supported") and r.get("correct") is False]
    print("rows", len(rows), "incorrect", len(bad))
    for r in rows:
        if r["workload"] in ("add8", "sub8", "cmpu8", "mul8", "chain_long", "gf2_dot8", "parity16", "aig_rand24"):
            print(f"{r['workload']:12s} {r['arch']:12s} cmds {r.get('commands', '-')!s:5s} E {r.get('energy_pJ_per_vector')} pJ "
                  f"T {r.get('latency_ns')} ns miss {r.get('missing_costs', '')}")


if __name__ == "__main__":
    main()
