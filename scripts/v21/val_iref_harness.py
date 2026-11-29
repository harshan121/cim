import sys, os, json
sys.path.insert(0,'/home/harshan/cim-v0-archi/scripts/v21'); sys.path.insert(0,'/home/harshan/cim-v0-archi/scripts'); sys.path.insert(0,'/home/harshan/cim-v0-archi/scripts/v2')
import macro21 as M, simlib as S, char_v2 as C
cfg=M.Cfg(arch="iref",rows=16,cols=4,virtual_cols=60)
a=[C.COMBOS[c%4][0] for c in range(4)]; b=[C.COMBOS[c%4][1] for c in range(4)]
ic=C.pattern_ic(16,4,"q0",0,15)
prog=[("WRITE",0,tuple(a),None),("WRITE",15,tuple(b),None),("OP2",0,15,"AND","logic"),("READ",0),("READ",15)]
j,info=M.job(cfg,prog,ic,ic_latch={"res":1,"car":1,"tag":1},tag="valiref")
w=S.run(**j); ev=M.evaluate(w,info)
print("mismatches",ev["n_mismatch"], ev["mismatches"][:3])
for m in ev["commands"]: print(m["cmd"][:36], round(m["time_ns"],2), round(m["energy_fJ"]["total"],1), {k:round(v,1) for k,v in m["energy_fJ"].items() if abs(v)>1 and k!='total'})
