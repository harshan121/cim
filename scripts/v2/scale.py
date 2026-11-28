"""Early scalability screen (pre-Monte-Carlo; no mismatch).

Row (bitline-length) screen: one column with N = 16 ... 512 explicitly instantiated 6T
cells on distributed RC bitlines (parasitics.json per-row R/C; junction capacitance and
leakage come from the real access devices of every cell), the full V2 column unit as
load (precharge, both sense amplifiers with SAE low, write driver, latches). Two source
rows are driven by the V2 dual-level wordline driver through a wordline loaded with
`wl_cols` columns (distributed: the probed cell sits at the far end). Unselected rows hold
worst-case data for the expected-high line of the combination. Control lines are ideal
sources (screening testbench). Passive: the sense amplifiers never fire.

Wordline (row-width) screen: one dual-level wordline driver driving C = 4 ... 256 explicit
cells on a distributed RC wordline; near / far waveforms, delay, rise time, peak current.

  python3 scale.py rows    -> results/v2/premc/scale_rows.json
  python3 scale.py wl      -> results/v2/premc/scale_wl.json
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, RESULTS, run_eval           # noqa: E402
import arraygen as G                               # noqa: E402

SEG = G.SEG
OUT = os.path.join(RESULTS, "premc")
LIBS = G.V2_LIBS
T_PRE, T_EN, T_WL = 0.6e-9, 0.7e-9, 2.5e-9
T_REC = T_EN + T_WL + 0.3e-9          # second precharge (bitline restore energy)


def pwl_pulse(v, t0, t1, e=20e-12):
    return S.pwl([(0, 0), (t0, 0), (t0 + e, v), (t1, v), (t1 + e, 0)])


def column_job(n, combo, ra, rb, o, wl_cols=64, tag="scol"):
    vdd = o.vdd
    L = [f"Vdd vdd 0 {vdd}", f"Vwl vwl 0 {o.vwl}", f"Vddwl vddwl 0 {vdd}", f"Vdds vdds 0 {vdd}",
         f"Vddp vddp 0 {vdd}", f"Vddw vddw 0 {vdd}", f"Vref vref 0 {o.vref}",
         f"Vpchb pchb 0 PWL(0 0 {T_PRE} 0 {T_PRE + 20e-12} {vdd} {T_REC} {vdd} {T_REC + 20e-12} 0)",
         "Vsae sae 0 0", "Vz z 0 0",
         f"Vone one 0 {vdd}"]
    for r in (ra, rb):
        L.append(f"Vin{r} in{r} 0 {pwl_pulse(vdd, T_EN, T_EN + T_WL)}")
        L.append(f"XWL{r} in{r} z wld{r} vddwl vwl 0 wldrv_dual wp={o.wl_wp}u wn={o.wl_wn}u")
        # distributed wordline: (wl_cols - 1) other columns before the probed (far-end) cell, 8 sections
        nv = wl_cols - 1
        prev = f"wld{r}"
        for k in range(8):
            a = nv / 8
            L += [f"RWS{r}_{k} {prev} wls{r}_{k} {SEG['wl_r_ohm_per_col'] * a}",
                  f"CWS{r}_{k} wls{r}_{k} 0 {a * (SEG['wl_c_fF_per_col'] + SEG['wl_gate_c_fF_per_col']) * 1e-15}"]
            prev = f"wls{r}_{k}"
        L.append(f"RWL{r} {prev} wl{r} {SEG['wl_r_ohm_per_col']}")
        L.append(f"CWL{r} wl{r} 0 {SEG['wl_c_fF_per_col'] * 1e-15}")
    va, vb = combo
    exp_hi = {(1, 1): "bl", (0, 0): "blb"}.get(combo)
    ic = []
    for line in ("bl", "blb"):
        prev = line
        for r in range(n):
            L.append(f"R{line}{r} {prev} {line}_{r} {SEG['bl_r_ohm_per_row']}")
            L.append(f"C{line}{r} {line}_{r} 0 {SEG['bl_c_fF_per_row'] * 1e-15}")
            prev = f"{line}_{r}"
    cell = f"wpd={o.wpd} wpu={o.wpu} wax={o.wax} l={o.l}"
    for r in range(n):
        wl = f"wl{r}" if r in (ra, rb) else "0"
        kind = "sram6t_obs" if r in (ra, rb) else "sram6t"
        L.append(f"XC{r} bl_{r} blb_{r} {wl} q{r} qb{r} vdd 0 {kind} {cell}")
        if r == ra:
            b = va
        elif r == rb:
            b = vb
        elif exp_hi == "bl":
            b = 0                       # q = 0 leaks BL
        elif exp_hi == "blb":
            b = 1                       # qb = 0 leaks BLB
        else:
            b = r % 2
        ic += [f"v(q{r})={vdd * b}", f"v(qb{r})={vdd * (1 - b)}"]
    sel = " ".join(["z"] * 7)
    L.append(f"XU bl blb pchb sae vref {sel} z z one z z z z z z s_and s_nor f res car tag wen "
             f"vdd vdds vddp vddw 0 column_unit_v2 {' '.join(f'{k}={v}u' for k, v in o.sa.items())}")
    ic += [f"v(bl)={vdd}", f"v(blb)={vdd}", f"v(res)={vdd}", f"v(car)={vdd}", f"v(tag)={vdd}"]
    L.append(".ic " + " ".join(ic))
    L.append(".options interp")
    vec = ["v(bl)", "v(blb)", f"v(bl_{n - 1})", f"v(blb_{n - 1})", f"v(wl{ra})", f"v(wld{ra})", f"v(wl{rb})",
           "i(Vdd)", "i(Vwl)", "i(Vddwl)"]
    for r in (ra, rb):
        vec += [f"v(q{r})", f"v(qb{r})", f"i(v.xc{r}.vax1)", f"i(v.xc{r}.vax2)"]
    t_end = T_REC + 0.8e-9
    return dict(body="\n".join(L), analysis=f"tran 5p {t_end}", vectors=vec, tag=tag, corner=o.corner,
                temp=o.temp, libs=LIBS), {"n": n, "combo": combo, "ra": ra, "rb": rb, "o": o, "wl_cols": wl_cols}


def reduce_column(w, info):
    o, ra, rb, combo = info["o"], info["ra"], info["rb"], info["combo"]
    t = w["time"]
    grid = np.arange(T_EN, T_EN + T_WL, 10e-12)
    g = lambda k: np.interp(grid, t, w[k])
    on = grid >= (S.cross(t, w[f"v(wl{ra})"], o.vwl / 2, True, after=T_EN) or T_EN)
    dist = np.zeros_like(grid)
    cells = {}
    for r, val in ((ra, combo[0]), (rb, combo[1])):
        q, qb = g(f"v(q{r})"), g(f"v(qb{r})")
        low, high = (q, qb) if val == 0 else (qb, q)
        d = np.maximum(np.where(on, low, 0), np.where(on, o.vdd - high, 0))
        dist = np.maximum(dist, np.maximum.accumulate(d))
        cells[r] = int((S.at(t, w[f"v(q{r})"], t[-1]) > o.vdd / 2) != bool(val))
    t_wl_far = S.cross(t, w[f"v(wl{ra})"], o.vwl / 2, True, after=T_EN)
    t_wl_drv = S.cross(t, w[f"v(wld{ra})"], o.vwl / 2, True, after=T_EN)
    i_peak = float(max(abs(w[f"i(v.xc{ra}.vax1)"]).max(), abs(w[f"i(v.xc{ra}.vax2)"]).max(),
                       abs(w[f"i(v.xc{rb}.vax1)"]).max(), abs(w[f"i(v.xc{rb}.vax2)"]).max()))
    return {"n": info["n"], "combo": f"{combo[0]}{combo[1]}", "ra": ra, "rb": rb, "wl_cols": info["wl_cols"],
            "corner": o.corner, "vdd": o.vdd, "temp": o.temp, "vwl": o.vwl,
            "t_ns": ((grid - T_EN) * 1e9).round(3).tolist(),
            "bl": g("v(bl)").round(5).tolist(), "blb": g("v(blb)").round(5).tolist(),
            "bl_far": g(f"v(bl_{info['n'] - 1})").round(5).tolist(), "blb_far": g(f"v(blb_{info['n'] - 1})").round(5).tolist(),
            "disturb": dist.round(5).tolist(), "upsets": sum(cells.values()),
            "t_wl_far_ns": None if t_wl_far is None else (t_wl_far - T_EN) * 1e9,
            "t_wl_drv_ns": None if t_wl_drv is None else (t_wl_drv - T_EN) * 1e9,
            "wl_far_peak_V": float(w[f"v(wl{ra})"].max()), "access_peak_uA": i_peak * 1e6,
            "restore_energy_fJ": S.energy(t, w["i(Vdd)"], o.vdd, T_REC, t[-1]) * 1e15,
            "wl_energy_fJ": (S.energy(t, w["i(Vwl)"], o.vwl, 0, T_REC) + S.energy(t, w["i(Vddwl)"], o.vdd, 0, T_REC)) * 1e15}


def rows_screen():
    pvt = [("tt", 1.2, 27), ("ss", 1.08, -40), ("ff", 1.32, 125)]
    ratio = float(os.environ.get("SCALE_RATIO", "0.85"))
    pts = []
    for n in (16, 32, 64, 128, 256, 512):
        for c, v, t in pvt:
            o = G.Opts(corner=c, vdd=v, temp=t, vwl=round(ratio * v, 4))
            for ra, rb in ((0, 1), (n - 2, n - 1), (0, n - 1)):
                for combo in ((0, 0), (0, 1), (1, 0), (1, 1)):
                    pts.append(column_job(n, combo, ra, rb, o))
    pts.sort(key=lambda p: -p[1]["n"])                   # longest first (load balance)
    os.makedirs(OUT, exist_ok=True)
    res = run_eval([j for j, _ in pts], lambda i, w: reduce_column(w, pts[i][1]), chunk=16,
                   partial=os.path.join(OUT, f"partial_scale_rows_r{ratio:.2f}.json"))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"scale_rows_r{ratio:.2f}.json"), "w") as f:
        json.dump(res, f)
    print(len(res))


def wl_job(cols, o, tag="swl"):
    vdd = o.vdd
    L = [f"Vdd vdd 0 {vdd}", f"Vwl vwl 0 {o.vwl}", f"Vddwl vddwl 0 {vdd}",
         f"Vin in 0 {pwl_pulse(vdd, 0.2e-9, 1.7e-9)}", "Vz z 0 0",
         f"XWL in z wl vddwl vwl 0 wldrv_dual wp={o.wl_wp}u wn={o.wl_wn}u", f"Vbl bl 0 {vdd}"]
    prev = "wl"
    cell = f"wpd={o.wpd} wpu={o.wpu} wax={o.wax} l={o.l}"
    ic = []
    for c in range(cols):
        L += [f"RW{c} {prev} wl_{c} {SEG['wl_r_ohm_per_col']}", f"CW{c} wl_{c} 0 {SEG['wl_c_fF_per_col'] * 1e-15}",
              f"XC{c} bl bl wl_{c} q{c} qb{c} vdd 0 sram6t {cell}"]
        ic += [f"v(q{c})={vdd * (c % 2)}", f"v(qb{c})={vdd * (1 - c % 2)}"]
        prev = f"wl_{c}"
    L.append(".ic " + " ".join(ic))
    vec = ["v(wl)", f"v(wl_{cols - 1})", "i(Vwl)", "i(Vddwl)", "i(Vbl)"]
    return dict(body="\n".join(L), analysis="tran 2p 2.2n", vectors=vec, tag=tag, corner=o.corner, temp=o.temp,
                libs=LIBS), {"cols": cols, "o": o}


def reduce_wl(w, info):
    o, cols = info["o"], info["cols"]
    t = w["time"]
    far, near = w[f"v(wl_{cols - 1})"], w["v(wl)"]
    vf = float(far[(t > 1.4e-9) & (t < 1.7e-9)].mean())
    t50n = S.cross(t, near, o.vwl / 2, True, after=0.2e-9)
    t50f = S.cross(t, far, o.vwl / 2, True, after=0.2e-9)
    t10 = S.cross(t, far, 0.1 * vf, True, after=0.2e-9)
    t90 = S.cross(t, far, 0.9 * vf, True, after=0.2e-9)
    tf = S.cross(t, far, o.vwl / 2, False, after=1.7e-9)
    e = (S.energy(t, w["i(Vwl)"], o.vwl, 0, t[-1]) + S.energy(t, w["i(Vddwl)"], o.vdd, 0, t[-1])) * 1e15
    return {"cols": cols, "corner": o.corner, "vdd": o.vdd, "temp": o.temp, "vwl": o.vwl,
            "near_settled_V": float(near[(t > 1.4e-9) & (t < 1.7e-9)].mean()), "far_settled_V": vf,
            "t50_near_ps": (t50n - 0.2e-9) * 1e12 if t50n else None, "t50_far_ps": (t50f - 0.2e-9) * 1e12 if t50f else None,
            "rise_10_90_far_ps": (t90 - t10) * 1e12 if (t10 and t90) else None,
            "fall_t50_far_ps": (tf - 1.7e-9) * 1e12 if tf else None,
            "peak_driver_current_mA": float(max(abs(w["i(Vwl)"]).max(), abs(w["i(Vddwl)"]).max()) * 1e3),
            "peak_bitline_current_mA": float(abs(w["i(Vbl)"]).max() * 1e3), "energy_fJ": e}


def wl_screen():
    pvt = [("tt", 1.2, 27), ("ss", 1.08, -40), ("ss", 1.08, 125), ("ff", 1.32, 125)]
    ratio = float(os.environ.get("SCALE_RATIO", "0.85"))
    pts = [wl_job(c, G.Opts(corner=k, vdd=v, temp=t, vwl=round(ratio * v, 4)))
           for c in (4, 16, 32, 64, 128, 256) for k, v, t in pvt]
    res = run_eval([j for j, _ in pts], lambda i, w: reduce_wl(w, pts[i][1]), chunk=16)
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"scale_wl_r{ratio:.2f}.json"), "w") as f:
        json.dump(res, f, indent=1)
    for r in res:
        print(r)


def leak_screen():
    """Worst-case bitline leakage of one unselected cell (access off, q = 0, BL at VDD) vs the
    on-current of one selected cell (access gate at the compute WL level, q = 0), DC."""
    pvt = [(c, v, t) for c in ("tt", "ss", "ff", "fs", "sf") for v in (1.08, 1.2, 1.32) for t in (-40, 27, 125)]
    ratio = float(os.environ.get("SCALE_RATIO", "0.75"))
    jobs = []
    for c, v, t in pvt:
        o = G.Opts(corner=c, vdd=v, temp=t)
        for name, wl in (("off", 0.0), ("on", round(ratio * v, 4))):
            body = "\n".join([f"Vdd vdd 0 {v}", f"Vbl bl 0 {v}", f"Vblb blb 0 {v}", f"Vwl wl 0 {wl}",
                              f"XC bl blb wl q qb vdd 0 sram6t wpd={o.wpd} wpu={o.wpu} wax={o.wax} l={o.l}",
                              f".nodeset v(q)=0 v(qb)={v}"])
            jobs.append((dict(body=body, analysis="op", vectors=["i(Vbl)", "v(q)"], tag="lk", corner=c, temp=t,
                              libs=LIBS), (c, v, t, name)))
    vals = run_eval([j for j, _ in jobs], lambda i, w: float(abs(w["i(Vbl)"][0])), chunk=64)
    out = {}
    for (_, (c, v, t, name)), x in zip(jobs, vals):
        out.setdefault(f"{c} {v} {t}", {})[name + "_A"] = x
    for k, d in out.items():
        d["cells_for_leak_equal_on"] = d["on_A"] / d["off_A"]
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"scale_leak_r{ratio:.2f}.json"), "w") as f:
        json.dump(out, f, indent=1)
    for k, d in sorted(out.items(), key=lambda kv: kv[1]["cells_for_leak_equal_on"])[:8]:
        print(k, f"off {d['off_A']:.3g} A  on {d['on_A']:.3g} A  ratio {d['cells_for_leak_equal_on']:.0f}")


if __name__ == "__main__":
    {"rows": rows_screen, "wl": wl_screen, "leak": leak_screen}[sys.argv[1]]()
