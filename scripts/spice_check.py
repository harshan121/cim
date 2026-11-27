"""make spice-check: verify ngspice + SG13G2 PSP models with an inverter (DC + transient).

All subcircuit libraries are included so that a parse error in any of them fails here.
"""
import sys

import simlib as S


def main():
    S.check_env()
    body = """
Vdd vdd 0 1.2
Vin in 0 0
XI in out vdd 0 inv
"""
    dc = S.run(body, "dc Vin 0 1.2 0.005", ["v(out)"], tag="chk_dc")
    vin, vout = dc["v-sweep"], dc["v(out)"]
    vm = S.cross(vin, vout - vin, 0.0, rising=False)
    body_t = """
Vdd vdd 0 1.2
Vin in 0 PULSE(0 1.2 0.2n 20p 20p 1n 2n)
XI1 in n1 vdd 0 inv
XI2 n1 n2 vdd 0 inv
XI3 n2 out vdd 0 inv
Cl out 0 5f
"""
    tr = S.run(body_t, "tran 1p 2.4n", ["v(in)", "v(out)", "i(Vdd)"], tag="chk_tr")
    t = tr["time"]
    tin = S.cross(t, tr["v(in)"], 0.6, True)
    tout = S.cross(t, tr["v(out)"], 0.6, False, after=tin)
    res = {
        "tools": S.tool_versions(),
        "inverter_dc": {"vout_at_vin0": float(vout[0]), "vout_at_vin1p2": float(vout[-1]),
                        "switching_threshold_V": vm},
        "inverter_chain_3stage_delay_ps": (tout - tin) * 1e12,
    }
    ok = vout[0] > 1.19 and vout[-1] < 0.01 and 0.4 < vm < 0.8 and tout is not None
    res["pass"] = bool(ok)
    print(S.save_json("spice_check.json", res))
    print(res)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
