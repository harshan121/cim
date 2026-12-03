"""V2.3 Phase B / C: isolated sense-amplifier characterization (S0 balanced StrongARM, S1 asymmetric, S2 R-SA,
S3 output-equalized). One simulation = one staircase of decisions on CAPACITIVE input lines:

  per decision (period P = 1.0 ns):  0 .. 0.30 ns  lines connected (ideal switches) to CM +/- D/2
                                     0.30 ns       switches open: lines float on C_line (as precharged bitlines)
                                     0.35 ns       clk rises (20 ps edge), evaluation 0.45 ns
                                     0.80 ns       clk falls, reset 0.2 ns
  D sweeps ascending then descending (hysteresis); every decision records outcome, resolution delay (clk 50 % ->
  winning output 50 %), the kickback on each line (largest deviation during evaluation) and the supply energy.
  The effective DYNAMIC threshold T (kickback onto the floating lines included) is the D of the 0 -> 1 transition.
  Each simulation ends with 2 ns of reset (clk = 0, inputs at VDD) for the standby leakage.

Monte Carlo (mode mc): the same staircase (ascending only) with the PDK mismatch models (mos_<corner>_mismatch,
mmg = 1) and a per-sample seed; the sample threshold T_i gives offset = T_i - T_nominal.

  python3 scripts/v23/sa23.py screen      -> results/v2.3/sa23.jsonl (cache), sa23_screen.json
  python3 scripts/v23/sa23.py mc [n]      -> sa23_mc.json
  python3 scripts/v23/sa23.py status
"""
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path[:0] = [os.path.join(REPO, "scripts")]
import simlib as S            # noqa: E402

OUT = os.path.join(REPO, "results", "v2.3")
CACHE = os.path.join(OUT, f"sa23{os.environ.get('CIM_CACHE_TAG', '')}.jsonl")
LIBS = ["compute/boolean_logic.spice", "periphery/sense_amp.spice", "v23/sense_amp_v23.spice"]
CORNERS = {"ss": (1.08, -40), "tt": (1.2, 27), "ff": (1.32, 125)}
P, T_SW, T_CK, T_EV = 1.0e-9, 0.30e-9, 0.35e-9, 0.45e-9
C_OUT = 3e-15                 # output load: LUT / operand-mux gate inputs (about 3 fF per rail)
WORKERS = int(os.environ.get("CIM_WORKERS", "16"))
_LOCK = threading.Lock()

# variant -> (subckt, params, pins after the inputs)
def variants():
    v = {"S0": ("sense_amp", {}, "clk")}
    for lin in (0.13, 0.26):
        rs = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0) if lin == 0.13 else (1.0, 1.5, 2.0, 3.0, 4.0)
        for r in rs:
            v[f"S1 ww1.0 l{lin} r{r}"] = ("sa_asym", {"ww": "1.0u", "r": r, "lin": f"{lin}u"}, "clk")
    for r in (1.5, 2.0, 3.0):
        v[f"S1 ww2.0 l0.26 r{r}"] = ("sa_asym", {"ww": "2.0u", "r": r, "lin": "0.26u"}, "clk")
    for wx in (0.5, 1.0, 2.0):
        for mode in (0, 1):
            v[f"S2 wx{wx} {'compute' if mode else 'read'}"] = ("sa_rsa", {"ww": "1.0u", "wx": f"{wx}u"}, f"clk m{mode}")
    v["S3 ww1.0 l0.13 r2.0"] = ("sa_asym_eq", {"ww": "1.0u", "r": 2.0, "lin": "0.13u"}, "clk")
    return v


VAR = variants()


def staircase(lo, hi, step, both=True):
    up = list(np.round(np.arange(lo, hi + 1e-9, step), 4))
    return up + (up[::-1] if both else [])


def job(var, corner, cm_frac, c_line=30e-15, mc_seed=None, d_lo=-0.06, d_hi=0.26, step=0.005, both=True, t_ev=T_EV):
    # t_ev: evaluation (clk high) time; the period grows with it. Default 0.45 ns (screen); 1.0 ns = SS re-screen
    P = max(1.0e-9, T_CK + t_ev + 0.20e-9)
    sub, prm, pins = VAR[var]
    vdd, temp = CORNERS[corner]
    cm = round(cm_frac * vdd, 4)
    ds = staircase(d_lo, d_hi, step, both)
    n = len(ds)
    e = 20e-12
    pp, pn, sw, ck = [(0.0, cm + ds[0] / 2)], [(0.0, cm - ds[0] / 2)], [(0.0, vdd)], [(0.0, 0.0)]
    for k, d in enumerate(ds):
        t0 = k * P
        pp += [(t0 + 1e-12, pp[-1][1]), (t0 + e, cm + d / 2)]
        pn += [(t0 + 1e-12, pn[-1][1]), (t0 + e, cm - d / 2)]
        sw += [(t0 + T_SW - e, vdd), (t0 + T_SW, 0.0), (t0 + P - 2 * e, 0.0), (t0 + P - e, vdd)]
        ck += [(t0 + T_CK, 0.0), (t0 + T_CK + e, vdd), (t0 + T_CK + t_ev, vdd), (t0 + T_CK + t_ev + e, 0.0)]
    t_end = n * P + 2e-9
    pp += [(n * P + e, vdd), (t_end, vdd)]
    pn += [(n * P + e, vdd), (t_end, vdd)]
    sw += [(n * P, vdd), (t_end, vdd)]
    pins_ = pins.replace("m0", "0").replace("m1", "vdds")
    par = " ".join(f"{k}={v}" for k, v in prm.items())
    body = [f"Vdds vdds 0 {vdd}", f"Vclk clk 0 {S.pwl(ck)}", f"Vsp sp 0 {S.pwl(pp)}", f"Vsn sn 0 {S.pwl(pn)}",
            f"Vsw swc 0 {S.pwl(sw)}", ".model swm sw vt={:.3f} vh=0.05 ron=50 roff=1e13".format(vdd / 2),
            "S1 sp inp swc 0 swm", "S2 sn inn swc 0 swm",
            f"Cp inp 0 {c_line}", f"Cn inn 0 {c_line}",
            f"XSA inp inn {pins_} outp outn vdds 0 {sub} {par}",
            f"Clp outp 0 {C_OUT}", f"Cln outn 0 {C_OUT}"]
    j = dict(body="\n".join(body), analysis=f"tran 5p {t_end}",
             vectors=["v(outp)", "v(outn)", "v(inp)", "v(inn)", "v(clk)", "i(Vdds)"], tag="sa23", corner=corner,
             temp=temp, libs=LIBS, save_only=True, mismatch=mc_seed is not None,
             seed=mc_seed)
    return j, {"var": var, "corner": corner, "cm_frac": cm_frac, "cm_V": cm, "vdd": vdd, "c_line_fF": c_line * 1e15,
               "ds": ds, "both": both, "seed": mc_seed, "t_ev": t_ev, "P": P}


def reduce(w, info):
    t, vdd, ds = w["time"], info["vdd"], info["ds"]
    P, T_EV = info.get("P", 1.0e-9), info.get("t_ev", 0.45e-9)
    n = len(ds)
    dec, unres, delay, kick_p, kick_n, energy = [], [], [], [], [], []
    for k in range(n):
        t0 = k * P
        tc = t0 + T_CK + 10e-12
        ts = t0 + T_CK + T_EV - 20e-12
        vp, vn = S.at(t, w["v(outp)"], ts), S.at(t, w["v(outn)"], ts)
        ok = (vp > 0.8 * vdd and vn < 0.2 * vdd) or (vn > 0.8 * vdd and vp < 0.2 * vdd)
        d = int(vp > vn)
        dec.append(d)
        unres.append(not ok)
        node = "v(outp)" if d else "v(outn)"
        tr = S.cross(t, w[node], vdd / 2, True, after=tc - 10e-12)
        delay.append(None if (tr is None or tr > ts) else (tr - tc) * 1e12)
        m = (t >= t0 + T_CK) & (t <= ts)
        p0, n0 = S.at(t, w["v(inp)"], t0 + T_CK - 5e-12), S.at(t, w["v(inn)"], t0 + T_CK - 5e-12)
        kp, kn = w["v(inp)"][m] - p0, w["v(inn)"][m] - n0
        kick_p.append(float(kp[np.argmax(np.abs(kp))]) * 1e3)
        kick_n.append(float(kn[np.argmax(np.abs(kn))]) * 1e3)
        energy.append(S.energy(t, w["i(Vdds)"], vdd, t0, t0 + P) * 1e15)
    out = dict(info)
    out.pop("ds")
    nup = n // 2 if info["both"] else n

    def thr(seq, dd):
        # transition 0 -> 1 in increasing D; non-monotonic sequences reported with their first / last flip
        z = [i for i, x in enumerate(seq) if x == 0]
        o = [i for i, x in enumerate(seq) if x == 1]
        if not z or not o:
            return None, None, False
        mono = max(z) < min(o)
        return (dd[max(z)] + dd[min(o)]) / 2 * 1e3 if mono else None, \
            [dd[min(o)] * 1e3, dd[max(z)] * 1e3], mono

    up_d, up_s = ds[:nup], dec[:nup]
    t_up, span_up, mono_up = thr(up_s, up_d)
    out.update({"T_up_mV": t_up, "flip_span_up_mV": span_up, "mono_up": mono_up})
    if info["both"]:
        dn_d, dn_s = ds[nup:][::-1], dec[nup:][::-1]
        t_dn, span_dn, mono_dn = thr(dn_s, dn_d)
        out.update({"T_dn_mV": t_dn, "flip_span_dn_mV": span_dn, "mono_dn": mono_dn,
                    "hyst_mV": (t_dn - t_up) if (t_up is not None and t_dn is not None) else None})
    tT = t_up
    out["unresolved"] = int(sum(unres))
    if tT is not None:
        def pick(off):
            i = int(np.argmin([abs(x * 1e3 - (tT + off)) for x in up_d]))
            return {"D_mV": up_d[i] * 1e3, "delay_ps": delay[i], "kick_inp_mV": kick_p[i], "kick_inn_mV": kick_n[i],
                    "energy_fJ": energy[i]}
        out["at"] = {f"{o:+d}": pick(o) for o in (-100, -50, -25, 25, 50, 100, 200) if
                     min(up_d) * 1e3 <= tT + o <= max(up_d) * 1e3}
    out["energy_mean_fJ"] = float(np.mean(energy))
    out["kick_abs_max_mV"] = float(max(max(abs(x) for x in kick_p), max(abs(x) for x in kick_n)))
    m = t >= t[-1] - 1.0e-9
    out["leak_nA"] = float(-np.mean(w["i(Vdds)"][m])) * 1e9
    out["leak_nW"] = out["leak_nA"] * vdd
    return out


def key(info):
    return json.dumps([info["var"], info["corner"], info["cm_frac"], info["c_line_fF"], info["seed"], info["both"],
                       round(info["ds"][0], 4), round(info["ds"][1] - info["ds"][0], 4), len(info["ds"])]
                      + ([round(info["t_ev"] * 1e12)] if abs(info.get("t_ev", T_EV) - T_EV) > 1e-13 else []))


def cache():
    d = {}
    for f in sorted(os.listdir(OUT)):
        if f.startswith("sa23") and f.endswith(".jsonl"):
            for line in open(os.path.join(OUT, f)):
                e = json.loads(line)
                d[e["key"]] = e["res"]
    return d


def run(jobs, label):
    c = cache()
    todo = [(j, i) for j, i in jobs if key(i) not in c]
    print(f"[{label}] {len(jobs)} cases, {len(jobs) - len(todo)} cached, {len(todo)} to simulate", flush=True)
    done = [0]

    def one(ji):
        j, i = ji
        try:
            r = reduce(S.run(**j), i)
        except Exception as ex:          # keep failures (with cause) instead of losing them
            r = dict({k: v for k, v in i.items() if k != "ds"}, error=str(ex)[:300])
        with _LOCK:
            with open(CACHE, "a") as f:
                f.write(json.dumps({"key": key(i), "res": r}) + "\n")
            done[0] += 1
            if done[0] % 20 == 0 or done[0] == len(todo):
                print(f"[{label}] {done[0]}/{len(todo)}", flush=True)
        return r
    with ThreadPoolExecutor(WORKERS) as ex:
        list(ex.map(one, todo))
    c = cache()
    return [c[key(i)] for _, i in jobs]


CMF = (0.30, 0.40, 0.50, 0.60, 0.70, 0.80, 0.90, 1.00)


def screen():
    jobs = [job(v, k, f) for v in VAR for k in CORNERS for f in CMF]
    res = run(jobs, "screen")
    json.dump(res, open(os.path.join(OUT, "sa23_screen.json"), "w"), indent=0)
    return res


def screen_ss(t_ev=1.0e-9):
    """SS re-screen with a 1.0 ns evaluation: at SS -40 C the 0.45 ns screen leaves decisions within ~50 mV of the
    threshold unresolved (also for the existing S0), which hides the real common-mode floor."""
    jobs = [job(v, "ss", f, t_ev=t_ev) for v in VAR for f in CMF]
    res = run(jobs, "screen_ss")
    json.dump(res, open(os.path.join(OUT, "sa23_screen_ss1n.json"), "w"), indent=0)
    return res


MC_SET = [("S1 ww1.0 l0.13 r2.0", "ss", 0.9), ("S1 ww1.0 l0.13 r2.0", "tt", 0.9), ("S1 ww1.0 l0.13 r2.0", "ff", 0.9),
          ("S1 ww1.0 l0.13 r1.5", "ss", 0.9), ("S1 ww1.0 l0.13 r1.5", "tt", 0.9),
          ("S1 ww1.0 l0.26 r2.0", "ss", 0.9), ("S1 ww1.0 l0.26 r2.0", "tt", 0.9),
          ("S1 ww2.0 l0.26 r2.0", "ss", 0.9), ("S1 ww2.0 l0.26 r2.0", "tt", 0.9),
          ("S1 ww1.0 l0.13 r2.0", "ss", 0.7), ("S1 ww1.0 l0.13 r2.0", "tt", 0.6),
          ("S0", "ss", 0.9), ("S0", "tt", 0.9), ("S0", "ff", 0.9)]
T_EV_MC = {"ss": 1.0e-9}      # SS: 1.0 ns evaluation (see screen_ss); TT / FF: the 0.45 ns default


def mc(n=100, sets=None):
    nom = {(r["var"], r["corner"], r["cm_frac"], round(r.get("t_ev", T_EV) * 1e12)): r for r in cache().values()
           if r.get("seed") is None and r.get("both") and r.get("c_line_fF") == 30.0}
    jobs = []
    for var, corner, f in (sets or MC_SET):
        tev = T_EV_MC.get(corner, T_EV)
        t0 = (nom.get((var, corner, f, round(tev * 1e12))) or {}).get("T_up_mV") or 0.0
        lo, hi = (t0 - 150) / 1e3, (t0 + 150) / 1e3
        for s in range(1, n + 1):
            jobs.append(job(var, corner, f, mc_seed=s, d_lo=lo, d_hi=hi, step=0.004, both=False, t_ev=tev))
    res = run(jobs, "mc")
    out = {}
    for (j, i), r in zip(jobs, res):
        k = f"{i['var']}|{i['corner']}|{i['cm_frac']}"
        out.setdefault(k, []).append(r)
    summ = {}
    for k, rs in out.items():
        T = [r["T_up_mV"] for r in rs if r.get("T_up_mV") is not None]
        summ[k] = {"n": len(rs), "resolved": len(T), "mean_T_mV": float(np.mean(T)) if T else None,
                   "errors": sum(1 for r in rs if "error" in r),
                   "sigma_mV": float(np.std(T, ddof=1)) if len(T) > 2 else None,
                   "min_T_mV": min(T) if T else None, "max_T_mV": max(T) if T else None, "T_mV": T}
    json.dump(summ, open(os.path.join(OUT, "sa23_mc.json"), "w"), indent=0)
    for k, s in summ.items():
        print(k, {a: (round(b, 1) if isinstance(b, float) else b) for a, b in s.items() if a != "T_mV"})
    return summ


def status():
    c = cache()
    print(len(c), "cached results;", sum(1 for r in c.values() if "error" in r), "errors")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "status"
    if cmd == "screen":
        screen()
    elif cmd == "screen_ss":
        screen_ss()
    elif cmd == "mc":
        mc(int(sys.argv[2]) if len(sys.argv) > 2 else 100)
    elif cmd == "one":
        j, i = job(sys.argv[2], sys.argv[3], float(sys.argv[4]))
        print(json.dumps(reduce(S.run(**j), i), indent=1))
    else:
        status()
