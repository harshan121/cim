"""make spice-sense: StrongARM sense amplifier characterisation (single-ended use with Vref).

a. resolve delay and energy vs input differential (inp - vref)
b. kickback onto a floating, precharged bitline capacitance
c. input-referred offset, Monte Carlo with SG13G2 mismatch models
The offset sets the minimum guard band between Vref and the bitline levels used
as the robust pass criterion in make spice-sweep.
"""
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt   # noqa: E402
import numpy as np                # noqa: E402

import simlib as S                # noqa: E402

VDD, VREF = 1.2, 1.05
PERIOD, TEVAL = 1.0e-9, 0.5e-9
PLOTS = os.path.join(S.RESULTS, "plots")
N_MC = int(os.environ.get("CIM_MC_SA", 100))


def clk(n):
    return f"PULSE(0 {VDD} {PERIOD/2} 30p 30p {TEVAL} {PERIOD})", n * PERIOD + PERIOD / 2


def delay_energy():
    out = []
    for dv in (-0.4, -0.1, -0.05, -0.02, -0.01, -0.005, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2):
        c, tstop = clk(2)
        body = f"""
Vdds vdds 0 {VDD}
Vclk clk 0 {c}
Vinp inp 0 {VREF + dv}
Vinn inn 0 {VREF}
XSA inp inn clk outp outn vdds 0 sense_amp
Clp outp 0 3f
Cln outn 0 3f
"""
        w = S.run(body, f"tran 2p {tstop}", ["v(clk)", "v(outp)", "v(outn)", "i(Vdds)"], tag="sa_d")
        t = w["time"]
        t_ck = S.cross(t, w["v(clk)"], VDD / 2, True, after=PERIOD)
        node = "v(outp)" if dv > 0 else "v(outn)"
        t_o = S.cross(t, w[node], VDD / 2, True, after=t_ck)
        e = S.energy(t, w["i(Vdds)"], VDD, PERIOD, 2 * PERIOD)
        correct = (S.at(t, w["v(outp)"], t_ck + 0.4e-9) > VDD / 2) == (dv > 0)
        out.append({"dv_V": dv, "delay_ps": None if t_o is None else (t_o - t_ck) * 1e12,
                    "energy_fJ": e * 1e15, "correct": bool(correct),
                    "out_high_V": float(max(w["v(outp)"].max(), w["v(outn)"].max())),
                    "out_low_V": float(min(S.at(t, w["v(outp)"], t_ck + 0.4e-9),
                                           S.at(t, w["v(outn)"], t_ck + 0.4e-9)))})
    return out


def kickback(c_bl=20e-15):
    c, tstop = clk(2)
    body = f"""
Vdds vdds 0 {VDD}
Vclk clk 0 {c}
Vinn inn 0 {VREF}
* floating bitline: precharged to VDD through a switch that opens before the SA fires
Vpre pre 0 PWL(0 0 {PERIOD*1.2} 0 {PERIOD*1.2+30e-12} {VDD})
XPS bl pre vdds vdds sg13_lv_pmos w=0.6u l=0.13u mm_ok=0
Cbl bl 0 {c_bl}
XSA bl inn clk outp outn vdds 0 sense_amp
"""
    w = S.run(body, f"tran 2p {tstop}", ["v(bl)", "v(clk)"], tag="sa_kb")
    t = w["time"]
    t_ck = S.cross(t, w["v(clk)"], VDD / 2, True, after=1.3 * PERIOD)
    before = S.at(t, w["v(bl)"], t_ck - 20e-12)
    seg = S.window(t, w["v(bl)"], t_ck, t_ck + TEVAL)
    return {"c_bl_fF": c_bl * 1e15, "bl_before_V": before,
            "kickback_max_dev_mV": float(np.max(np.abs(seg - before)) * 1e3),
            "bl_after_eval_V": S.at(t, w["v(bl)"], t_ck + TEVAL - 20e-12)}


def offset_job(seed, steps=np.arange(-0.090, 0.0905, 0.003)):
    n = len(steps)
    c, tstop = clk(n + 1)
    # inp steps once per clock period, changes while clk is low (reset)
    pts = [(0.0, VREF + steps[0])]
    for k, dv in enumerate(steps):
        tk = PERIOD * (k + 0.1)
        pts += [(tk, pts[-1][1]), (tk + 20e-12, VREF + dv)]
    body = f"""
Vdds vdds 0 {VDD}
Vclk clk 0 {c}
Vinp inp 0 {S.pwl(pts)}
Vinn inn 0 {VREF}
XSA inp inn clk outp outn vdds 0 sense_amp
Clp outp 0 3f
Cln outn 0 3f
"""
    return dict(body=body, analysis=f"tran 5p {tstop}", vectors=["v(outp)"], tag="sa_mc",
                mismatch=True, seed=seed), steps


def offsets(n):
    jobs, steps = zip(*[offset_job(s) for s in range(1, n + 1)])
    res = S.run_many(list(jobs))
    offs = []
    for w, st in zip(res, steps):
        t = w["time"]
        dec = [S.at(t, w["v(outp)"], PERIOD * (k + 0.5) + TEVAL - 0.05e-9) > VDD / 2
               for k in range(len(st))]
        # offset = midpoint between the last 0 and first 1 decision
        k1 = next((k for k, d in enumerate(dec) if d), None)
        if k1 is None or k1 == 0 or not all(dec[k1:]):
            offs.append(None)
        else:
            offs.append(float((st[k1 - 1] + st[k1]) / 2))
    return offs


def main():
    os.makedirs(PLOTS, exist_ok=True)
    de = delay_energy()
    kb = kickback()
    offs = offsets(N_MC)
    good = [o for o in offs if o is not None]
    sigma = float(np.std(good)) if good else None
    res = {
        "vdd": VDD, "vref": VREF, "delay_energy": de, "kickback": kb,
        "offset_mc": {"samples": N_MC, "resolved": len(good), "unresolved": N_MC - len(good),
                      "mean_mV": float(np.mean(good) * 1e3), "sigma_mV": sigma * 1e3,
                      "max_abs_mV": float(np.max(np.abs(good)) * 1e3), "step_mV": 3.0,
                      "note": "unresolved = offset outside +/-90 mV or non-monotonic decisions"},
        "guard_band_3sigma_mV": 3 * sigma * 1e3,
    }
    res["pass"] = all(d["correct"] for d in de) and res["offset_mc"]["unresolved"] == 0
    print(S.save_json("sense_amp.json", res))
    fig, ax = plt.subplots(1, 2, figsize=(10, 4))
    dv = [d["dv_V"] * 1e3 for d in de]
    ax[0].semilogx([abs(x) for x in dv if x > 0], [d["delay_ps"] for d in de if d["dv_V"] > 0], "o-", label="inp > vref")
    ax[0].semilogx([abs(x) for x in dv if x < 0], [d["delay_ps"] for d in de if d["dv_V"] < 0], "s--", label="inp < vref")
    ax[0].set_xlabel("|inp - vref| (mV)"); ax[0].set_ylabel("SAE -> output delay (ps)"); ax[0].legend(); ax[0].grid(alpha=.3)
    ax[1].hist(np.array(good) * 1e3, bins=15)
    ax[1].set_xlabel("input-referred offset (mV)"); ax[1].set_title(f"MC n={N_MC}, sigma={sigma*1e3:.1f} mV")
    fig.tight_layout(); fig.savefig(os.path.join(PLOTS, "sense_amp.png"), dpi=120)
    print({k: v for k, v in res.items() if k != "delay_energy"})
    for d in de:
        print(d)
    return 0 if res["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
