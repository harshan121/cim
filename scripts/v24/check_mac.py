"""Toolchain equivalence check: compare a smoke run on this machine with the reference smoke run made on the
Linux machine that produced every V2.x result (results/v2.4/reference/full64_smoke_tt_linux.json).

Different ngspice builds / OSDI compilations may differ in the last digits; the check requires identical
functional outcome (PASS, 0 strict / mismatch / contract failures) and analogue metrics within tolerance.

  python3 scripts/v24/full64.py smoke tt && python3 scripts/v24/check_mac.py [corner]
"""
import json
import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
OUT = os.path.join(REPO, "results", "v2.4")
TOL = {"sense_margin_min_mV": 2.0, "car_add_setup_min_ps": 10.0, "res_setup_slack_min_ps": 10.0,
       "res_hold_slack_min_ps": 10.0, "energy_total_fJ": 0.01}            # energy: relative


def metrics(d):
    h = d["harness_evaluate"]
    return {"PASS": d["PASS"], "n_strict_fail": d["strict"]["n_strict_fail"], "n_mismatch": h["n_mismatch"],
            "n_contract_fail": len(d["contract"].get("contract_failures") or []),
            "sense_margin_min_mV": d["sense_margin_min_mV"], "car_add_setup_min_ps": d["car_add_setup_min_ps"],
            "res_setup_slack_min_ps": h["res_setup_slack_min_ps"], "res_hold_slack_min_ps": h["res_hold_slack_min_ps"],
            "energy_total_fJ": h["energy_total_fJ"]}


def main():
    corner = sys.argv[1] if len(sys.argv) > 1 else "tt"
    ref = metrics(json.load(open(os.path.join(OUT, "reference", f"full64_smoke_{corner}_linux.json"))))
    new_d = json.load(open(os.path.join(OUT, f"full64_smoke_{corner}.json")))
    new = metrics(new_d)
    ok = True
    print(f"{'metric':26s}{'linux ref':>14s}{'this machine':>14s}  verdict")
    for k, r in ref.items():
        n = new[k]
        if k in TOL:
            lim = TOL[k] * abs(r) if k == "energy_total_fJ" else TOL[k]
            good = r is not None and n is not None and abs(n - r) <= lim
        else:
            good = n == r
        ok &= good
        print(f"{k:26s}{str(round(r, 2) if isinstance(r, float) else r):>14s}"
              f"{str(round(n, 2) if isinstance(n, float) else n):>14s}  {'ok' if good else 'DIFFERS'}")
    print("platform:", new_d["run"].get("platform"), "|", new_d["run"].get("ngspice"))
    print("EQUIVALENT" if ok else "NOT EQUIVALENT: do not start the 64 x 64 runs; compare tool versions first")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
