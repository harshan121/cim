"""B4: back-to-back dependency verification and timing sweeps on the reduced 64-column I+ circuit.

  python3 scripts/v21/ctrl/dep21.py <corner> <vdd> <temp> [t_lset] [t_lpost] [strobe_w_ps] [tag] [t_spost] [t_carq]
      -> results/v2.1/ctrl/dep21_<pvt>_<tag>.json

Program (latches start at 0; operands from the 16 x 64 random memory, seed 7, delivered as ideal SA outputs):
  consecutive arithmetic with carry dependence, carry -> result immediately after a carry update, result
  consumed by feedback (OPR), tag update, masked writeback of RES, repeated RES captures with alternating data
  (RES <- CAR / 1 / 0), result -> carry feedback (OPR add), carry -> result -> add chain.
For every command that updates RES / CAR / TAG:
  * latest receiver-valid time (10 / 90 % VDD) of all 64 columns, relative to the command window end;
  * SETTLED correctness: register value just before its next update (or at the end) vs the golden model;
  * hold slack: first change of the register's D input after the clock reaches the column, minus t_hold;
  * setup slack: clock arrival minus the last D change before it, minus t_su.
Masked writeback: the written polarity on bl / blb during WWL vs the golden written row.
An ARCHITECTURAL failure = any settled mismatch, wrong writeback polarity, or negative setup / hold slack.
A COMPLETION-CHECK violation = valid time later than the harness check (window end + 10 ticks).
"""
import json
import os
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, ".."))
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import macro21 as M          # noqa: E402
import simlib as S           # noqa: E402
import reduced21 as R        # noqa: E402
from phaseA_extract import stats   # noqa: E402
import checker21 as K          # noqa: E402
from checker21 import xings, first_after   # noqa: E402

REPO = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
OUT = os.path.join(REPO, "results", "v2.1", "ctrl")
# ideal SA output delay after the SAE source edge, chosen so that f changes as in the arrays (median after the
# SAE source: SS 16x64 1152 ps, TT 16x32 646 ps). SS: a first run with 1000 ps gave f at 1495 ps (reduced
# SA-output -> f path 495 ps), hence 657 ps. TT: path scaled by the FO4 ratio (79/127) -> 340 ps.
# FF: not measured in an array; TT scaled by FO4 (FF ~ 0.75 x TT) -> 255 ps. The achieved f timing is reported.
SA_DELAY = {"ss": (657e-12, 400e-12), "tt": (340e-12, 250e-12), "ff": (255e-12, 200e-12)}
F_TARGET_PS = {"ss": 1152.0, "tt": 646.0}
DEST = {"res": "ck_res", "car": "ck_car", "tag": "ck_tag"}
# characterized minimum clock-high width at the dff pin with array-like slow edges (regpw21: SS 290 ps, TT 190 ps;
# FF not characterized -> TT value)
W_MIN = {"ss": 290e-12, "tt": 190e-12, "ff": 190e-12}
DNODE = {"res": "r{c}", "tag": "r{c}", "car": "xu{c}.xcl.d"}

PROG = [("LOCAL", "CAR", 1), ("OP2", 0, 15, None, "add"), ("OP2", 1, 14, None, "add"),
        ("LOCAL", "RES", "CAR"), ("OPR", 2, "XOR", "logic"), ("LOCAL", "TAG", "CAR"), ("WB", 9, "TAG"),
        ("LOCAL", "RES", "CAR"), ("LOCAL", "RES", 1), ("LOCAL", "RES", 0), ("LOCAL", "RES", "CAR"),
        ("LOCAL", "RES", 1), ("LOCAL", "CAR", 0),
        # worst-case hazards: TAG 1 -> 0 in every column immediately before a TAG-masked writeback (nothing may
        # be written); RES 1 -> 0 in every column immediately before an unmasked writeback (all must write 0)
        ("LOCAL", "TAG", 1), ("LOCAL", "TAG", "CAR"), ("WB", 10, "TAG"), ("LOCAL", "RES", 0), ("WB", 11, None),
        ("OPR", 3, None, "add"), ("LOCAL", "RES", "CAR"), ("OPR", 4, None, "add")]


# tightest producer -> consumer pairs among local transfers (CAR produced by a local transfer and consumed by the
# immediately following one), all 64 columns switching together, both polarities; plus RES -> OPR feedback
PROG_TIGHT = [("LOCAL", "CAR", 1), ("LOCAL", "RES", "CAR"), ("LOCAL", "CAR", 0), ("LOCAL", "RES", "CAR"),
              ("LOCAL", "CAR", 1), ("LOCAL", "TAG", "CAR"), ("LOCAL", "CAR", 0), ("LOCAL", "TAG", "CAR"),
              ("OP2", 0, 15, None, "add"), ("LOCAL", "RES", "CAR"), ("LOCAL", "CAR", 1), ("OPR", 3, None, "add"),
              ("LOCAL", "RES", "CAR"), ("WB", 9, None)]


def updates(xp):
    """which registers each command strobes."""
    u = []
    for p in xp:
        op = p[0]
        if op == "LOCAL":
            u.append({p[1].lower()})
        elif op in ("OP2", "OPR"):
            mode = p[4] if op == "OP2" else p[3]
            u.append({"res", "car"} if mode in ("add", "sub") else {"car"} if mode.startswith("cmp")
                     else {"tag"} if mode == "tag" else {"res"})
        else:
            u.append(set())
    return u


def main():
    corner, vdd, temp = sys.argv[1], float(sys.argv[2]), int(float(sys.argv[3]))
    t_lset = int([a for a in sys.argv if a != "--eval"][4]) if len([a for a in sys.argv if a != "--eval"]) > 4 else 10
    argv = [a for a in sys.argv if a != "--eval"]
    t_lpost = int(argv[5]) if len(argv) > 5 else 0
    sw = float(argv[6]) * 1e-12 if len(argv) > 6 else 0.5e-9
    tag = argv[7] if len(argv) > 7 else f"l{t_lset}_p{t_lpost}_w{int(sw * 1e12)}"
    t_spost = int(argv[8]) if len(argv) > 8 else 0
    t_carq = int(argv[9]) if len(argv) > 9 else 0
    cfg = M.Cfg(arch="i21fb", rows=16, cols=64, corner=corner, vdd=vdd, temp=temp, t_sa=28, t_dev=26,
                t_lset=t_lset, t_lpost=t_lpost, t_spost=t_spost, t_carq=t_carq, strobe_w=sw, wl_driver="inv2", group=16, gbuf_wn=2.4, lbuf_wn=2.4,
                read_single=True)
    C, tk = cfg.cols, cfg.tick
    global PROG
    if tag.startswith("tight"):
        PROG = PROG_TIGHT
    mem = M.random_mem(16, C, seed=7)
    ticks, wins, xp = M.schedule(cfg, PROG)
    gold = M.golden(cfg, xp, mem, None)
    row = lambda r: [mem[(r, c)] for c in range(C)]
    sa_bits = []
    for p in xp:
        if p[0] == "OP2":
            sa_bits.append((row(p[1]), row(p[2])))
        elif p[0] == "OPR":
            sa_bits.append(([0] * C, row(p[1])))
        else:
            sa_bits.append(None)
    sd, sr = SA_DELAY[corner]
    init = {"res": [0] * C, "car": [0] * C, "tag": [0] * C}
    vec = (["v(in_ck_res)", "v(in_ck_car)", "v(in_ck_tag)", "v(in_sae1)", "v(in_sae2)", "v(in_aen)"]
           + [f"v({n}_g{g})" for n in ("ck_res", "ck_car", "ck_tag") for g in range(4)]
           + [f"v({x.format(c=c)})" for c in range(C) for x in ("r{c}", "res{c}", "car{c}", "tag{c}", "f{c}",
                                                                 "xu{c}.xcl.d", "bl{c}", "blb{c}", "wen{c}")])
    job, info = R.reduced_job(cfg, PROG, init, sa_bits=sa_bits, sa_delay=sd, sa_reset_delay=sr, vectors=vec,
                              tag="dep")
    # the reduced circuit has no aen / sae nets of its own: add zero-load probes of the ideal sources
    extra = []
    for n in ("sae1", "sae2", "aen"):
        extra.append(f"Vin_{n} in_{n} 0 {M.stimulus(cfg, ticks)[n]}")
    job["body"] = "\n".join(extra) + "\n" + job["body"]
    raw = os.path.join(OUT, "raw", f"dep21_{corner}_{vdd}_{temp}_{tag}.npz")
    t0 = time.time()
    if "--eval" in sys.argv and os.path.exists(raw):
        z = np.load(raw)
        w = {k: z[k] for k in z.keys()}
    else:
        w = S.run(**job)
        os.makedirs(os.path.dirname(raw), exist_ok=True)
        np.savez_compressed(raw, **w)
    rt = time.time() - t0
    t = w["time"]
    t_su, t_h = M.latch_req(cfg)
    upd = updates(xp)
    # capture events: one per strobe LAUNCH (from the schedule), associated with the launching command
    lau = {}
    for k_, net in DEST.items():
        lst = []
        for k in range(1, len(ticks)):
            if ticks[k][net] and not ticks[k - 1][net]:
                i = next(i for i, (s0, s1) in enumerate(wins) if s0 <= k <= s1)
                lst.append((i, max(k * tk, 2 * cfg.edge) + cfg.edge / 2))
        lau[k_] = lst
    cmds, arch_fail = [], []
    results = {}                          # (i, reg) -> per-column check results
    for reg, lst in lau.items():
        for n, (i, tl) in enumerate(lst):
            nxt = lst[n + 1][1] if n + 1 < len(lst) else None
            prev = gold[i - 1][reg] if i else init[reg]
            new = gold[i][reg]
            rows = []
            for c in range(C):
                ck = w[f"v({DEST[reg]}_g{c // 16})"]
                d = w[f"v({DNODE[reg].format(c=c)})"]
                rows.append(K.check_capture(t, ck, d, w[f"v({reg}{c})"], tl, (wins[i][1] + 1) * tk, prev[c], new[c],
                                            t_su, t_h, vdd, next_launch=nxt, w_min=W_MIN.get(corner)))
            results[(i, reg)] = rows
    # producer -> consumer: RES / TAG captures consume CAR (LOCAL x <- CAR) or RES (OPR feedback); CAR captures in
    # OPR add consume RES and CAR. Producer = the latest earlier capture of that register.
    def latest(reg, i):
        ks = [j for (j, r) in results if r == reg and j < i]
        return results[(max(ks), reg)] if ks else None
    for (i, reg), rows in sorted(results.items()):
        p = xp[i]
        srcs = []
        if p[0] == "LOCAL" and p[2] == "CAR":
            srcs = ["car"]
        elif p[0] == "OPR":
            srcs = ["res", "car"] if (len(p) > 3 and p[3] in ("add", "sub")) else ["res"]
        cats = {}
        for c, r in enumerate(rows):
            prods = [latest(s_, i)[c] for s_ in srcs if latest(s_, i)]
            cat = K.check_dependency(r, prods, t_su) + ("+glitch" if r.get("glitch") else "")
            cats[cat] = cats.get(cat, 0) + 1
        swr = [r for r in rows if r["prev"] != r["new"] and r.get("settle")]
        we = (wins[i][1] + 1) * tk
        m = {"i": i, "cmd": str(p), "reg": reg, "categories": cats,
             "latest_settle_after_window_ps": (max(r["settle"] for r in swr) - we) * 1e12 if swr else None,
             "setup_slack_min_ps": min(r.get("setup_slack", np.inf) for r in rows) * 1e12,
             "hold_slack_min_ps": min(r.get("hold_slack", np.inf) for r in rows) * 1e12,
             "harness_check_violation": bool(swr and max(r["settle"] for r in swr) > we + 10 * tk)}
        bad = {k: v for k, v in cats.items() if not k.startswith("correct")}
        if bad:
            arch_fail.append((i, reg, bad))
        cmds.append(m)
    # writebacks: polarity at the end of WWL, and RES stability while the write is enabled
    for i, p in enumerate(xp):
        if p[0] != "WB":
            continue
        aen = xings(t, w["v(in_aen)"], vdd / 2, True)
        ta = first_after(aen, wins[i][0] * tk)
        tb = first_after(xings(t, w["v(in_aen)"], vdd / 2, False), ta)
        cats = {}
        for c in range(C):
            if p[2] == "TAG":
                exp = gold[i]["res"][c] if gold[i]["tag"][c] else None
            else:
                exp = gold[i]["res"][c]
            r = K.check_writeback(t, w[f"v(bl{c})"], w[f"v(blb{c})"], w[f"v(res{c})"], ta, tb + 0.3e-9, exp, vdd,
                                  wen=w.get(f"v(wen{c})"))
            cats[r["category"]] = cats.get(r["category"], 0) + 1
        cmds.append({"i": i, "cmd": str(p), "reg": "wb", "categories": cats})
        if any(k != "writeback_ok" for k in cats):
            arch_fail.append((i, "wb", cats))
    # calibration of the ideal SA outputs: f change after the SAE source in OP2 commands
    sae = xings(t, w["v(in_sae1)"], vdd / 2, True)
    fd = []
    for i, p in enumerate(xp):
        if p[0] != "OP2":
            continue
        ts = first_after(sae, wins[i][0] * tk)
        for c in range(C):
            x = [y for y in xings(t, w[f"v(f{c})"], vdd / 2, True) + xings(t, w[f"v(f{c})"], vdd / 2, False)
                 if ts < y < ts + 2e-9]
            if x:
                fd.append((min(x) - ts) * 1e12)
    res = {"pvt": [corner, vdd, temp], "t_lset": t_lset, "t_lpost": t_lpost, "t_spost": t_spost, "t_carq": t_carq, "strobe_w_ps": sw * 1e12,
           "local_transfer_ticks": 3 + t_lset + 2 + t_lpost, "sa_delay_ps": sd * 1e12,
           "f_after_sae_src_ps": stats(fd), "f_target_from_array_ps": F_TARGET_PS.get(corner), "runtime_s": rt, "t_su_ps": t_su * 1e12, "t_h_ps": t_h * 1e12,
           "architectural_failures": arch_fail, "commands": cmds,
           "netlist_sha256": __import__("hashlib").sha256(job["body"].encode()).hexdigest()}
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, f"dep21_{corner}_{vdd}_{temp}_{tag}.json"), "w"), indent=1, default=float)
    print(f"{corner} {vdd} {temp} {tag}: runtime {rt:.0f} s; f after SAE src {res['f_after_sae_src_ps']}")
    print("architectural failures:", arch_fail or "none")
    for m in cmds:
        extra = "" if m["reg"] == "wb" else (f"  settle-after-end {m['latest_settle_after_window_ps']!s:.6}  setup {m['setup_slack_min_ps']:.0f}"
                                             f"  hold {m['hold_slack_min_ps']:.0f}" + ("  HARNESS-CHECK" if m["harness_check_violation"] else ""))
        print(f"  {m['i']:2d} {m['cmd']:34s} {m['reg']}: {m['categories']}{extra}")

if __name__ == "__main__":
    main()
