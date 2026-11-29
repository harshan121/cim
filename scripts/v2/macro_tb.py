"""Three-level testbench: Python program -> RTL controller -> transistor-level macro.

1. The V2 program (cim.v2.isa) is encoded and executed by the synthesizable
   controller + behavioral macro in Verilator (rtl/tb/tb_cim.sv), which also
   dumps the controller's macro-control pins at every tick where they change.
2. That trace becomes the SPICE stimulus (tick = Opts.tick). Timing adapter rules
   (docs/v2_architecture.md): each latch-clock strobe edge launches a fixed
   strobe_w pulse; fsel and msrc are decoded to one-hot select lines; msrc ALL sets
   every column-enable bit. Nothing else is changed.
3. The generated SG13G2 macro (scripts/v2/arraygen.py) is simulated; at each
   command's completion tick every cell and the RES/CAR/TAG latches are decoded and
   compared with the Python golden model, which starts from the same power-up
   memory content. RTL responses are compared with Python as well.
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, REPO                      # noqa: E402
import arraygen as G                            # noqa: E402

sys.path.insert(0, os.path.join(REPO, "verif"))
import rtl_harness as H                         # noqa: E402
from cim.v2 import isa as I                     # noqa: E402
from cim.v2.machine import Machine, to_bits     # noqa: E402

FSEL = {0: "sel_and", 1: "sel_nor", 2: "sel_or", 3: "sel_nand", 4: "sel_xor", 5: "sel_xnor", 6: "sel_sum"}


def rtl_trace(program, rows, cols, o, tag="mt"):
    fields = [H.encode(p, cols) for p in program]
    r = H.run_rtl(fields, rows, cols, "verilator", bp=0, timing=o.timing, tag=tag, ctl=True)
    exp, _, _ = H.expected(program, rows, cols)
    bad = [i for i, (g, e) in enumerate(zip(r["responses"], exp))
           if g["err"] != e["err"] or g["data"].lower() != e["data"].lower()]
    if bad or len(r["responses"]) != len(program) or r["summary"].get("sva_fails") != "0" \
            or r["summary"].get("proto_err") != "0":
        raise RuntimeError(f"RTL run inconsistent with Python: {bad[:5]} {r['summary']}")
    return r


def stimulus(ev, rows, cols, o, done=None):
    """Controller events [(tick, pins)] -> {signal: PWL string}."""
    lv = {}

    def put(sig, t, v):
        lv.setdefault(sig, []).append((t, v))

    nb = G.addr_bits(rows)
    prev = {}
    for k, d in ev:
        t = k * o.tick
        vals = {"pre": d["pre_en"], "sae": d["sae"], "clr": d["car_clr"], "we": d["we"],
                "wsrc": d["wsrc"], "mtag": int(d["msrc"] == 2), "wmode": d["wl_wmode"],
                "aen": d["wl_a_en"], "ben": d["wl_b_en"]}
        for i, s in FSEL.items():
            vals[s] = int(d["fsel"] == i)
        for b in range(nb):
            vals[f"a{b}"] = (d["wl_a_addr"] >> b) & 1
            vals[f"b{b}"] = (d["wl_b_addr"] >> b) & 1
        for c in range(cols):
            vals[f"ext{c}"] = (d["wdata"] >> c) & 1
            vals[f"xm{c}"] = 1 if d["msrc"] == 0 else (d["wmask"] >> c) & 1
        for s in ("ck_res", "ck_car", "ck_tag"):
            if d[s] and not prev.get(s, 0):
                put("pulse_" + s, t, 1)
        for s, v in vals.items():
            if prev.get(s) != v:
                put(s, t, v)
        prev.update(vals)
        prev.update({s: d[s] for s in ("ck_res", "ck_car", "ck_tag")})
    if getattr(o, "split_wl", False) and done:
        # adapter decode for the split-wordline array: pair = the command activates two rows
        # (row a on the left / BL side, row b on the right / BLB side); both = single-row access
        # also drives the right wordline. Levels change at command boundaries only (stable
        # >= t_pre ticks before any wordline or SAE edge).
        lv["pair"], lv["both"] = [(0, 0)], [(0, 1)]
        start = 0
        for tick, _ in done:
            seg = [d for k, d in ev if start <= k <= tick]
            pr = int(any(d["wl_a_en"] and d["wl_b_en"] for d in seg))
            lv["pair"].append((start * o.tick, pr))
            lv["both"].append((start * o.tick, 1 - pr))
            start = tick + 1
    out = {}
    e = o.edge
    for sig, pts in lv.items():
        if sig.startswith("pulse_"):
            p = [(0.0, 0.0)]
            for t, _ in pts:
                t = max(t, 2 * e)
                p += [(t, 0.0), (t + e, o.vdd), (t + e + o.strobe_w, o.vdd), (t + 2 * e + o.strobe_w, 0.0)]
            out[sig[6:]] = S.pwl(p)
            continue
        p = [(0.0, o.vdd * pts[0][1])]
        last = pts[0][1]
        for t, v in pts[1:]:
            if v != last:
                p += [(t, o.vdd * last), (t + e, o.vdd * v)]
                last = v
        out[sig] = S.pwl(p)
    for s in ("ck_res", "ck_car", "ck_tag"):
        out.setdefault(s, "0")
    return out


def vectors(rows, cols, detail=True, split=False):
    v = ["v(sae)", "v(pchb)", "v(ck_res)", "v(ck_car)", "v(ck_tag)", "v(we)"] + [f"i({r})" for r in G.RAILS]
    v += [f"v(wl{r})" for r in range(rows)]
    if split:
        v += [f"v(wlr{r})" for r in range(rows)]
    for c in range(cols):
        v += [f"v(bl{c})", f"v(blb{c})", f"v(s_and{c})", f"v(s_nor{c})", f"v(f{c})", f"v(res{c})", f"v(car{c})",
              f"v(tag{c})", f"v(vref{c})", f"v(wen{c})"]
        v += [f"v(q{r}_{c})" for r in range(rows)] + [f"v(qb{r}_{c})" for r in range(rows)]
        v += [f"v(xu{c}.sa1n)", f"v(xu{c}.sa2n)"]          # complementary SA outputs
        v += [f"v(xu{c}.xcl.d)"]                             # carry flip-flop D input (cout and not clr)
        if split:
            v += [f"v(xu{c}.sa1o)", f"v(xu{c}.sa2o)"]       # raw SA outputs before operand conversion
            v += [f"v(xu{c}.x)", f"v(xu{c}.sum)", f"v(xu{c}.cout)"]   # propagate, sum, carry-out (path timing)
    return v


def powerup(rows, cols, seed=5):
    rnd = np.random.default_rng(seed)
    return {(r, c): int(rnd.integers(0, 2)) for r in range(rows) for c in range(cols)}


def job(program, rows, cols, o, ic_mem=None, tag="macro", tstep=10e-12):
    tr = rtl_trace(program, rows, cols, o, tag=tag)
    stim = stimulus(tr["ctl"], rows, cols, o, tr["done"])
    ic_mem = powerup(rows, cols) if ic_mem is None else ic_mem
    body = G.build(rows, cols, o, stim, ic_mem) + "\n.options interp"
    t_end = (tr["done"][-1][0] + 10) * o.tick
    hdr = dict(corner=o.corner, temp=o.temp, mismatch=o.mismatch, seed=o.seed, libs=G.V2_LIBS)
    return dict(body=body, analysis=f"tran {tstep} {t_end}", vectors=vectors(rows, cols, split=o.split_wl), tag=tag,
                **hdr), {"trace": tr, "ic_mem": ic_mem, "program": program, "rows": rows,
                         "cols": cols, "o": o}


def bit(v, vdd):
    return int(v > vdd / 2)


def decode(w, info):
    o, rows, cols = info["o"], info["rows"], info["cols"]
    t = w["time"]
    states = []
    for tick, idx in info["trace"]["done"]:
        # 10 ticks (500 ps) after completion: the latch outputs have settled (strobe buffer +
        # clock-to-Q, up to ~450 ps at SS / 1.08 V) and the next command can at most be
        # precharging or settling LSET inputs, which changes no cell or latch (its first strobe
        # or write is >= 3 + min(t_pre, t_sa) ticks after completion)
        ts = (tick + 10) * o.tick
        st = {"mem": [[bit(S.at(t, w[f"v(q{r}_{c})"], ts), o.vdd) for c in range(cols)] for r in range(rows)]}
        for n in ("res", "car", "tag"):
            st[n] = [bit(S.at(t, w[f"v({n}{c})"], ts), o.vdd) for c in range(cols)]
        # weakest stored level (how far from a clean 0 / VDD any cell is at completion)
        lv = [abs(S.at(t, w[f"v(q{r}_{c})"], ts) - S.at(t, w[f"v(qb{r}_{c})"], ts))
              for r in range(rows) for c in range(cols)]
        st["min_cell_split_V"] = float(min(lv))
        states.append(st)
    return states


def golden(info):
    rows, cols = info["rows"], info["cols"]
    m = Machine(rows=rows, cols=cols)
    for (r, c), b in info["ic_mem"].items():
        m.banks[0].mem[r] |= b << c
    out = []
    for ins in info["program"]:
        m.execute(ins, 0)
        lt = m.latches()
        out.append({"mem": [m.peek(r) for r in range(rows)], **lt})
    return out


def compare(states, info):
    gold = golden(info)
    mism = []
    for i, (s, g) in enumerate(zip(states, gold)):
        for k in ("mem", "res", "car", "tag"):
            if s[k] != g[k]:
                mism.append({"i": i, "instr": info["program"][i].text(), "field": k,
                             "spice": s[k], "python": g[k]})
    if len(states) != len(gold):
        mism.append({"field": "count", "spice": len(states), "python": len(gold)})
    return mism


WRITE_OPS = ("WRITE", "WRITEBACK", "BROADCAST", "MOVE")


def causal(states, info, mt=None):
    """First-causal versus propagated mismatches.

    For each command i the golden model is restarted from the SPICE state after command i-1
    (memory and RES / CAR / TAG as decoded) and executes only command i; bits where SPICE then
    differs are causal errors of command i. Mismatches against the from-power-up golden run that
    are not causal are propagated (a wrong value carried forward, including a wrong result that
    a later WRITEBACK / MOVE correctly writes as commanded - not a cell upset).
    Causal bit classes:
      sensing            SA decision at the capture strobe differs from the stored operands
      capture_timing     SA correct, destination flip-flop setup or hold slack < 0
      arithmetic         SA correct, capture timing met, latched value still wrong
      latch              latch-only command (CARRY_SET / TAG_SET without sensing / RESET) wrong
      writeback          destination row of a write-type command holds the wrong value
      storage_retention  a row the command must not write changed (physical disturbance / upset)
    """
    rows, cols, prog = info["rows"], info["cols"], info["program"]
    cls = {k: 0 for k in ("sensing", "capture_timing", "arithmetic", "latch", "writeback", "storage_retention")}
    events = []
    gold = golden(info)
    m = Machine(rows=rows, cols=cols)
    for (r, c), b in info["ic_mem"].items():
        m.banks[0].mem[r] |= b << c
    for i, ins in enumerate(prog):
        if i:
            bk, st = m.banks[0], states[i - 1]
            bk.mem = [sum(b << c for c, b in enumerate(st["mem"][r])) for r in range(rows)]
            for n in ("res", "car", "tag"):
                setattr(bk, n, sum(b << c for c, b in enumerate(st[n])))
        m.execute(ins, 0)
        exp = {"mem": [m.peek(r) for r in range(rows)], **m.latches()}
        st = states[i]
        mi = (mt or [{}] * len(prog))[i]
        for f in ("mem", "res", "car", "tag"):
            if st[f] == exp[f]:
                continue
            if f == "mem":
                for r in range(rows):
                    for c in range(cols):
                        if st["mem"][r][c] != exp["mem"][r][c]:
                            k = "writeback" if ins.op in WRITE_OPS and r == ins.d else "storage_retention"
                            cls[k] += 1
                            events.append({"i": i, "instr": ins.text(), "field": "mem", "row": r, "col": c, "class": k})
                continue
            for c in range(cols):
                if st[f][c] == exp[f][c]:
                    continue
                sl = [x[c] for x in (mi.get(f"{f}_setup_slack_ps"), mi.get(f"{f}_hold_slack_ps")) if x and x[c] is not None]
                late = bool(sl) and min(sl) < 0
                if "sa_wrong_cols" not in mi:
                    k = "capture_timing" if late else "latch"
                elif c in mi["sa_wrong_cols"]:
                    k = "sensing"
                else:
                    k = "capture_timing" if late else "arithmetic"
                cls[k] += 1
                ev = {"i": i, "instr": ins.text(), "field": f, "col": c, "class": k}
                for q in ("setup", "hold"):
                    x = mi.get(f"{f}_{q}_slack_ps")
                    if x and x[c] is not None:
                        ev[f"{q}_slack_ps"] = round(x[c], 1)
                events.append(ev)
    full = compare(states, info)
    causal_cmds = {e["i"] for e in events}
    return {"causal_bits": cls, "first_causal": events[0] if events else None, "causal_events": events[:40],
            "causal_commands": sorted(causal_cmds),
            "propagated_mismatch_commands": sorted({x["i"] for x in full if "i" in x} - causal_cmds)}


def command_windows(info):
    """Per command: tick ranges and event ticks from the controller trace."""
    ev, done = info["trace"]["ctl"], info["trace"]["done"]
    out, start = [], 0
    for tick, idx in done:
        seg = [(k, d) for k, d in ev if start <= k <= tick]
        sae = [k for k, d in seg if d["sae"]]
        wl = [k for k, d in seg if (d["wl_a_en"] or d["wl_b_en"]) and not d["we"]]
        ww = [k for k, d in seg if d["we"] and d["wl_a_en"]]
        we = [k for k, d in seg if d["we"]]
        pre = [k for k, d in seg if d["pre_en"]]
        out.append({"start": start, "end": tick, "sae_on": sae[0] if sae else None,
                    "wl_on": wl[0] if wl else None, "wwl_on": ww[0] if ww else None,
                    "we_on": we[0] if we else None, "pre_on": pre[0] if pre else None,
                    "rows": sorted({d["wl_a_addr"] for k, d in seg if d["wl_a_en"] and not d["we"]} |
                                   {d["wl_b_addr"] for k, d in seg if d["wl_b_en"]})})
        start = tick + 1
    return out


_LT = None
LATE_WIN = 0.15e-9           # s; see capture_slack


def latch_requirements(o):
    """Setup / hold requirement of the column flip-flop at this PVT point, per captured value,
    from results/v2/premc/latch_timing.json (scripts/v2/latch_timing.py). None if absent."""
    global _LT
    if _LT is None:
        path = os.path.join(REPO, "results", "v2", "premc", "latch_timing.json")
        _LT = {}
        if os.path.exists(path):
            import json
            with open(path) as f:
                for p in json.load(f)["points"]:
                    _LT[(p["corner"], round(p["vdd"], 3), p["temp"], p["kind"], p["v"])] = p["required_ps"]
    k = (o.corner, round(o.vdd, 3), o.temp)
    su = {v: _LT.get(k + ("setup", v)) for v in (0, 1)}
    ho = {v: _LT.get(k + ("hold", v)) for v in (0, 1)}
    return (su, ho) if all(x is not None for x in list(su.values()) + list(ho.values())) else (None, None)


def crossings(t, d, ta, tb):
    """Interpolated zero crossings of d within [ta, tb] (a crossing between two samples that
    straddle a boundary is included)."""
    i0 = max(int(np.searchsorted(t, ta)) - 1, 0)
    i1 = min(int(np.searchsorted(t, tb)) + 1, len(t) - 1)
    tt, dd = t[i0:i1 + 1], d[i0:i1 + 1]
    ix = np.nonzero(np.sign(dd[1:]) != np.sign(dd[:-1]))[0]
    out = [float(tt[i] + (tt[i + 1] - tt[i]) * (-dd[i]) / (dd[i + 1] - dd[i])) if dd[i + 1] != dd[i] else float(tt[i])
           for i in ix]
    return [x for x in out if ta <= x <= tb]


def capture_slack(w, info, t0, t1):
    """Setup and hold slack at the destination flip-flops of every strobe edge in [t0, t1].
    Data pins: RES and TAG <- f{c}; CAR <- xu{c}.xcl.d. Times at 50 % crossings at the pins.
      setup slack = t_ck - t_last_data_edge_before_ck - t_su(captured value)
      hold slack  = t_first_data_edge_after_ck - t_ck - t_hold(captured value)
    Without a latch_timing table only the arrival margin (t_ck - t_last_edge) is reported."""
    o, cols = info["o"], info["cols"]
    t = w["time"]
    su, ho = latch_requirements(o)
    out = {}
    for name, ck, dn in (("res", "v(ck_res)", "v(f{c})"), ("car", "v(ck_car)", "v(xu{c}.xcl.d)"),
                         ("tag", "v(ck_tag)", "v(f{c})")):
        if ck not in w:
            continue
        # every rising strobe edge of this command: a latch micro-cycle launches its strobe on the
        # command's last tick, so its buffered edge can fall up to ~0.3 ns after the done tick
        ckw = w[ck] - o.vdd / 2
        seg = (t >= t0) & (t <= t1 + 0.3e-9)
        tt, cc = t[seg], ckw[seg]
        ix = np.nonzero((cc[:-1] < 0) & (cc[1:] >= 0))[0]
        edges = [float(tt[i] + (tt[i + 1] - tt[i]) * (-cc[i]) / (cc[i + 1] - cc[i])) for i in ix]
        # an edge already attributed to the previous command (it started before t0) is skipped
        edges = [e for e in edges if e >= t0 + 0.05e-9]
        if not edges:
            continue
        setup, hold, arr = [9e9] * cols, [9e9] * cols, [9e9] * cols
        any_hold = False
        for tck in edges:
            for c in range(cols):
                y = w[dn.format(c=c)]
                xc = crossings(t, y - o.vdd / 2, tck - 5e-9, tck + 2e-9)
                # setup: last data edge up to LATE_WIN after the strobe (an edge just after the
                # strobe is data still settling); none within 5 ns before: stable
                pre = [x for x in xc if x <= tck + LATE_WIN]
                tl = pre[-1] if pre else tck - 5e-9
                v = int(S.at(t, y, max(tl, tck) + 1e-12) > o.vdd / 2)
                arr[c] = min(arr[c], (tck - tl) * 1e12)
                if su is not None:
                    setup[c] = min(setup[c], (tck - tl) * 1e12 - su[v])
                # hold: first later edge (a post-capture change) relative to the strobe
                post = [x for x in xc if x > tck + LATE_WIN]
                if post and ho is not None:
                    hold[c] = min(hold[c], (post[0] - tck) * 1e12 - ho[v])
                    any_hold = True
        out[f"{name}_arrival_margin_ps"] = arr
        out[f"{name}_strobe_edges"] = len(edges)
        if su is not None:
            out[f"{name}_setup_slack_ps"] = setup
        if any_hold:
            out[f"{name}_hold_slack_ps"] = [h if h < 9e9 else None for h in hold]
    return out


def metrics(w, info, gold_before=None):
    """Electrical metrics per command (compute: bitline levels and margins at SAE, disturbance;
    write: flip time and half-select disturbance in masked-off columns)."""
    o, rows, cols = info["o"], info["rows"], info["cols"]
    t = w["time"]
    prog = info["program"]
    gold = golden(info)
    before = [[[(info["ic_mem"][(r, c)]) for c in range(cols)] for r in range(rows)]] + [g["mem"] for g in gold]
    res = []
    for i, cw in enumerate(command_windows(info)):
        ins = prog[i]
        mem0 = before[i]
        m = {"i": i, "instr": ins.text(), "cycles": I.cycles(ins)}
        t0, t1 = cw["start"] * o.tick, (cw["end"] + 1) * o.tick
        rail = {r: S.energy(t, w[f"i({r})"], {"Vwl": o.vwl, "Vref": o.vref}.get(r, o.vdd), t0, t1)
                for r in G.RAILS}
        m["energy_fJ"] = {k: v * 1e15 for k, v in rail.items()}
        m["energy_fJ"]["total"] = sum(rail.values()) * 1e15
        m["time_ns"] = (t1 - t0) * 1e9
        if cw["sae_on"] is not None:
            tsae = S.cross(t, w["v(sae)"], o.vdd / 2, True, after=cw["sae_on"] * o.tick - 0.1e-9)
            rows_on = cw["rows"]
            vb = [S.at(t, w[f"v(bl{c})"], tsae) for c in range(cols)]
            vbb = [S.at(t, w[f"v(blb{c})"], tsae) for c in range(cols)]
            vr = [S.at(t, w[f"v(vref{c})"], tsae) for c in range(cols)]
            stored = [[mem0[r][c] for r in rows_on] for c in range(cols)]
            exp_and = [int(all(s)) for s in stored]            # no rows: (1,1)
            exp_nor = [int(not any(s)) for s in stored]
            if o.split_wl and len(rows_on) == 2:
                # split-WL two-operand access: BL follows a, BLB follows not b
                exp_and = [mem0[ins.a][c] for c in range(cols)]
                exp_nor = [1 - mem0[ins.b][c] for c in range(cols)]
            g_hi = [vb[c] - vr[c] for c in range(cols) if exp_and[c]] + \
                   [vbb[c] - vr[c] for c in range(cols) if exp_nor[c]]
            g_lo = [vr[c] - vb[c] for c in range(cols) if not exp_and[c]] + \
                   [vr[c] - vbb[c] for c in range(cols) if not exp_nor[c]]
            # kickback: lowest high-side bitline relative to its local Vref during SA evaluation
            kick = []
            for c in range(cols):
                for line, e in (("bl", exp_and[c]), ("blb", exp_nor[c])):
                    if e:
                        d = S.window(t, w[f"v({line}{c})"] - w[f"v(vref{c})"], tsae, tsae + 0.3e-9)
                        kick.append(float(d.min()))
            dist = 0.0
            if rows_on:
                twl = S.cross(t, w[f"v(wl{rows_on[0]})"], o.vwl / 2, True, after=t0)
                if o.split_wl:
                    # split WL: row a uses its left, row b its right wordline (a > b possible), so take
                    # the earliest onset of any wordline of the accessed rows before SAE
                    cand = [x for x in (S.cross(t, w[f"v({p}{r})"], o.vwl / 2, True, after=t0)
                                        for r in rows_on for p in ("wl", "wlr")) if x is not None and x < tsae]
                    twl = min(cand) if cand else twl
                tw1 = tsae + 0.4e-9
                for c in range(cols):
                    for r in rows_on:
                        q = S.window(t, w[f"v(q{r}_{c})"], twl, tw1)
                        qb = S.window(t, w[f"v(qb{r}_{c})"], twl, tw1)
                        lo, hi = (q, qb) if mem0[r][c] == 0 else (qb, q)
                        dist = max(dist, float(lo.max()), o.vdd - float(hi.min()))
                m["t_wl_to_sae_ps"] = (tsae - twl) * 1e12
            sa_t = []
            for c in range(cols):
                for n in ("s_and", "s_nor"):
                    tc = S.cross(t, w[f"v({n}{c})"], o.vdd / 2, True, after=tsae)
                    if tc is not None and tc < tsae + 1e-9:
                        sa_t.append(tc - tsae)
            # resolution at the capture strobe: complementary SA outputs must differ
            tcap = (cw["sae_on"] + o.t_sa) * o.tick
            unres = 0
            for c in range(cols):
                for n, nb_ in (("s_and", "sa1n"), ("s_nor", "sa2n")):
                    pnode = (f"v(xu{c}.sa1o)" if n == "s_and" else f"v(xu{c}.sa2o)") if o.split_wl else f"v({n}{c})"
                    vp, vn = S.at(t, w[pnode], tcap), S.at(t, w[f"v(xu{c}.{nb_})"], tcap)
                    unres += not ((vp > 0.8 * o.vdd and vn < 0.2 * o.vdd) or (vn > 0.8 * o.vdd and vp < 0.2 * o.vdd))
            m["sa_unresolved"] = unres
            # per-column SA decision at the capture strobe versus the stored operands
            wrong = []
            for c in range(cols):
                for n, e in (("s_and", exp_and[c]), ("s_nor", exp_nor[c])):
                    pnode = (f"v(xu{c}.sa1o)" if n == "s_and" else f"v(xu{c}.sa2o)") if o.split_wl else f"v({n}{c})"
                    if (S.at(t, w[pnode], tcap) > o.vdd / 2) != bool(e):
                        wrong.append(c)
            m["sa_wrong_cols"] = sorted(set(wrong))
            # path timing: last 50 % edge of each node after SAE, up to the RES strobe (ps after SAE)
            tck = S.cross(t, w["v(ck_res)"], o.vdd / 2, True, after=tsae)
            if o.split_wl and tck is not None and tck < t1:
                def last_edge(node):
                    seg = (t >= tsae) & (t <= tck)
                    tt, dd = t[seg], w[node][seg] - o.vdd / 2
                    xs = np.nonzero(np.sign(dd[1:]) != np.sign(dd[:-1]))[0]
                    return round((tt[xs[-1] + 1] - tsae) * 1e12, 1) if len(xs) else None
                path = []
                for c in range(cols):
                    sa = [last_edge(f"v(xu{c}.{n})") for n in ("sa1o", "sa1n", "sa2o", "sa2n")]
                    sa = [x for x in sa if x is not None]
                    path.append({"sa": max(sa) if sa else None, "s_and": last_edge(f"v(s_and{c})"),
                                 "s_nor": last_edge(f"v(s_nor{c})"), "x": last_edge(f"v(xu{c}.x)"),
                                 "sum": last_edge(f"v(xu{c}.sum)"), "cout": last_edge(f"v(xu{c}.cout)"),
                                 "f": last_edge(f"v(f{c})"), "f_final": int(S.at(t, w[f"v(f{c})"], tck) > o.vdd / 2),
                                 "ck_res": round((tck - tsae) * 1e12, 1)})
                m["path_ps"] = path
            # latch setup slack: last settling of f (function-select output) before the buffered
            # RES strobe edge; negative = f still moving at/after the edge (setup violation)
            tck = S.cross(t, w["v(ck_res)"], o.vdd / 2, True, after=tsae)
            if tck is not None and tck < t1:
                sl = []
                for c in range(cols):
                    seg = (t >= tsae) & (t <= tck + 0.05e-9)
                    tt, ff = t[seg], w[f"v(f{c})"][seg] - o.vdd / 2
                    xs = np.nonzero(np.sign(ff[1:]) != np.sign(ff[:-1]))[0]
                    sl.append((tck - tt[xs[-1] + 1]) if len(xs) else (tck - tsae))
                m["latch_setup_slack_ps"] = min(sl) * 1e12
            m.update({"v_bl": vb, "v_blb": vbb, "v_ref_local": vr,
                      "guard_high_mV": min(g_hi) * 1e3 if g_hi else None,
                      "guard_low_mV": min(g_lo) * 1e3 if g_lo else None,
                      "guard_high_min_during_eval_mV": min(kick) * 1e3 if kick else None,
                      "disturb_max_V": dist, "sa_delay_max_ps": max(sa_t) * 1e12 if sa_t else None,
                      "rows": rows_on})
        m.update(capture_slack(w, info, t0, t1))
        if cw["wwl_on"] is not None:
            twl = S.cross(t, w[f"v(wl{ins.d})"], o.vdd / 2, True, after=t0)
            t_off = t1
            half, flips = 0.0, []
            r = ins.d
            for c in range(cols):
                en = S.at(t, w[f"v(wen{c})"], twl + 0.2e-9) > o.vdd / 2
                q = S.window(t, w[f"v(q{r}_{c})"], twl, t_off)
                qb = S.window(t, w[f"v(qb{r}_{c})"], twl, t_off)
                if not en:              # half-selected: must keep its value
                    lo, hi = (q, qb) if mem0[r][c] == 0 else (qb, q)
                    half = max(half, float(lo.max()), o.vdd - float(hi.min()))
                elif gold[i]["mem"][r][c] != mem0[r][c]:
                    node = f"v(q{r}_{c})" if gold[i]["mem"][r][c] else f"v(qb{r}_{c})"
                    tf = S.cross(t, w[node], o.vdd / 2, True, after=twl - 0.05e-9)
                    if tf is not None:
                        flips.append((tf - twl) * 1e12)
            m.update({"half_select_disturb_V": half, "write_flip_ps_max": max(flips) if flips else None,
                      "masked_off_columns": [c for c in range(cols)
                                             if S.at(t, w[f"v(wen{c})"], twl + 0.2e-9) <= o.vdd / 2]})
        res.append(m)
    return res


def run_program(program, rows, cols, o, ic_mem=None, tag="macro", tstep=10e-12, with_metrics=True):
    j, info = job(program, rows, cols, o, ic_mem, tag, tstep)
    w = S.run(**j)
    return evaluate(w, info, with_metrics)


def evaluate(w, info, with_metrics=True):
    st = decode(w, info)
    out = {"mismatches": compare(st, info), "states": st,
           "min_cell_split_V": min(s["min_cell_split_V"] for s in st)}
    if with_metrics:
        out["metrics"] = metrics(w, info)
    out["causal"] = causal(st, info, out.get("metrics"))
    return out
