"""Switching threshold (VM) of candidate-G readout inverters vs PVT (DC, nominal devices).

  python3 invvm.py -> results/v2/premc/inv_vm.json
"""
import json, os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import S, RESULTS, run_eval      # noqa: E402
import premc as P                             # noqa: E402

SIZES = {"inv wn.3 wp.6": (0.3, 0.6), "inv wn.3 wp1.2 (high VM)": (0.3, 1.2), "inv wn.6 wp.3 (low VM)": (0.6, 0.3)}


def job(wn, wp, c, v, t):
    body = "\n".join([f"Vdd vdd 0 {v}", "Vin in 0 0", f"XI in out vdd 0 inv wn={wn}u wp={wp}u"])
    return dict(body=body, analysis=f"dc Vin 0 {v} {v / 600}", vectors=["v(out)"], tag="vm",
                corner=c, temp=t, libs=["compute/boolean_logic.spice"])


def main():
    jobs, meta = [], []
    for name, (wn, wp) in SIZES.items():
        for c, v, t in P.FULL:
            jobs.append(job(wn, wp, c, v, t))
            meta.append((name, c, v, t))

    def red(i, w):
        x, y = w[list(w)[0]], w["v(out)"]
        k = int(np.argmin(abs(x - y)))
        g = np.gradient(y, x)
        return {"vm_V": float(x[k]), "vm_over_vdd": float(x[k] / meta[i][2]), "gain_max": float(-g.min())}
    res = run_eval(jobs, red, chunk=64)
    out = [{"inverter": m[0], "corner": m[1], "vdd": m[2], "temp": m[3], **r} for m, r in zip(meta, res)]
    with open(os.path.join(RESULTS, "premc", "inv_vm.json"), "w") as f:
        json.dump(out, f, indent=1)
    for name in SIZES:
        r = [x["vm_over_vdd"] for x in out if x["inverter"] == name]
        a = [x["vm_V"] for x in out if x["inverter"] == name]
        print(name, "VM/VDD", round(min(r), 3), "-", round(max(r), 3), "VM", round(min(a), 3), "-", round(max(a), 3))


if __name__ == "__main__":
    main()
