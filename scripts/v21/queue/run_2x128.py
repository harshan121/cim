"""Run the prepared 2 x 128 I+ contract simulation (32 GB machine only; see prep_2x128.py and run_2x128.sh).

  python3 scripts/v21/queue/run_2x128.py <k_local> <k_sense> <t_carq> [--eval]
      -> results/v2.1/evidence/contract_i21fb_16x256_c2x128_<pvt>_l<k>_s<k>_cq<k>/, results/v2.1/ctrl/contract21_2x128_*.json
Same checks as contract21 (M.evaluate + checker21 on RES / CAR / TAG of all 256 columns at their group clocks).
"""
import json
import os
import sys
import traceback

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import prep_2x128 as P       # noqa: E402  (sets the import paths)
import macro21 as M          # noqa: E402
import evidence as EV        # noqa: E402
import contract21 as K       # noqa: E402


def main():
    kl, ks, cq = (int(x) for x in sys.argv[1:4])
    cfg, j, info, probe = P.build_job(kl, ks, cq)
    name = f"contract_i21fb_16x256_c2x128_{cfg.corner}_{cfg.vdd}_{cfg.temp}_l{kl}_s{ks}_cq{cq}"
    out = os.path.join(P.REPO, "results", "v2.1", "ctrl", f"contract21_2x128_{cfg.corner}_l{kl}_s{ks}_cq{cq}.json")

    def reduce(i, w):
        ev = M.evaluate(w, info, partial=True)
        try:
            ev["contract"] = K.check(cfg, info, K.Wv(w))
        except Exception:
            ev["contract_error"] = traceback.format_exc()
        return ev
    if "--eval" in sys.argv:
        z = np.load(os.path.join(P.REPO, "results", "v2.1", "evidence", name, "waveforms.npz"))
        res = {"contract": K.check(cfg, info, K.Wv(z))}
    else:
        res = EV.run_keep([j], [name], reduce=reduce, workers=1, signals=None,
                          metas=[{"cfg": {k: (list(v) if isinstance(v, tuple) else v) for k, v in cfg.__dict__.items()},
                                  "program": [str(x) for x in K.PROG]}])[0]
    json.dump(res, open(out, "w"), indent=1, default=lambda o: float(o) if np.isscalar(o) else str(o))
    print(name, "mismatches", res.get("n_mismatch"), "contract failures", res.get("contract", {}).get("contract_failures"))


if __name__ == "__main__":
    main()
