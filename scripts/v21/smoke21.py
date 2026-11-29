"""Quick functional / electrical smoke test of a V2.1 column candidate on a 16 x 4 macro (TT)."""
import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import macro21 as M, simlib as S
arch = sys.argv[1] if len(sys.argv) > 1 else "i21"
corner = sys.argv[2] if len(sys.argv) > 2 else "tt"
vdd = float(sys.argv[3]) if len(sys.argv) > 3 else 1.2
temp = float(sys.argv[4]) if len(sys.argv) > 4 else 27
cfg = M.Cfg(arch=arch, rows=16, cols=4, corner=corner, vdd=vdd, temp=int(temp))
prog = [("WRITE", 0, (0, 0, 1, 1), None), ("WRITE", 15, (0, 1, 0, 1), None),
        ("OP2", 0, 15, "AND", "logic"), ("OP2", 0, 15, "XOR", "logic"), ("OP2", 0, 15, "NOR", "tag"),
        ("LOCAL", "CAR", 0), ("OP2", 0, 15, None, "add"), ("WB", 3, None),
        ("LOCAL", "RES", "CAR"), ("READ", 0), ("LOCAL", "CAR", 1), ("OP2", 0, 15, None, "sub"),
        ("WB", 4, "TAG"), ("READ", 4)]
if arch in ("i21fb", "conv21"):
    prog += [("OPR", 15, "XOR", "logic"), ("OPR", 3, "OR", "logic"), ("WB", 5, None)]
mem = M.random_mem(16, 4)
j, info = M.job(cfg, prog, mem, tag="smk21")
w = S.run(**j)
ev = M.evaluate(w, info)
print(arch, corner, vdd, temp, "mismatches", ev["n_mismatch"])
for m in ev["mismatches"][:10]:
    print("  ", m)
for m in ev["commands"]:
    su = m.get("res_setup_slack_ps")
    print(f"  {m['cmd'][:44]:44s} {m['time_ns']:5.2f} ns {m['energy_fJ']['total']:7.1f} fJ  setup {min([x for x in su if x is not None], default=None) if su else None}  margin {m.get('sense_margin_min_mV')}")
print({k: ev[k] for k in ("res_setup_slack_min_ps", "res_hold_slack_min_ps", "sense_margin_min_mV", "disturb_max_V", "energy_total_fJ")})
