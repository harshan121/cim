#!/usr/bin/env python3
"""V2.1 portable, resumable campaign queue (memory-aware, priority-ordered).

  python3 scripts/v21/queue/sched21.py [--groups 16x64,pvt,pert,large] [--budget-gb N] [--maxjobs N] [--dry-run]

Resumable: a job is complete when its log in results/v2.1/queue/logs/<name>.log contains a result line
("mismatches ..."). Completed jobs are skipped, so the queue can be stopped and restarted (or moved
to another machine together with the repository) at any time. A job interrupted mid-run restarts
from the beginning (ngspice transients cannot be resumed).

Safety: every job is a transient systemd user unit in v21.slice. The slice is capped at
--slice-gb (default: budget + 0.5 GB), no swap, so an OOM can only kill one job. A job starts only if
the sum over running jobs of max(estimate, measured cgroup memory) plus its own estimate is within
--budget-gb, and MemAvailable stays >= 1.5 GB. Jobs start in priority order; small jobs
(<= 0.6 GB) may backfill past a blocked large job only while the latter is blocked by other large
jobs. A job killed by OOM is re-queued once as solo (runs only when nothing else runs).

Measured memory (this campaign): 16x64 instantiated array 1.7 GB, with a single jump to 5.3-5.5 GB
part-way through the transient; 16 x 4 screening runs <= 0.25 GB. 32x64 / 64x64: unknown, estimates
are deliberately conservative (group "large", intended for the 32 GB machine).

Requirements: Linux with a systemd user session (systemd-run --user), cgroup v2, ngspice-47 with
the IHP PSP103 OSDI models (CIM_NGSPICE / PDK_ROOT, see scripts/simlib.py), Python 3 + numpy.
"""
import argparse
import os
import subprocess
import sys
import time

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", ".."))
QDIR = os.path.join(REPO, "results", "v2.1", "queue")
LOGS = os.path.join(QDIR, "logs")
CG = f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service"
G = 1e9
SMALL = 0.6 * G
I = "28 26 10 1 0"     # I+   t_sa t_dev t_lset read_single t_sa_load (tuned)
B = "25 14 10 0 16"    # B2   (tuned)


def scale(n, arch, r, c, pvt, t, est, group):
    return dict(name=n, est=est, group=group, cmd=f"python3 scripts/v21/scale21.py {arch} {r} {c} {pvt} {t}")


def jobs():
    J = [
        # 16 x 64 instantiated arrays (matched I+ / B2): TT first (64-column cost table), then slow corner
        scale("fb16x64tt", "i21fb", 16, 64, "tt 1.2 27", I, 6.0 * G, "16x64"),
        scale("cv16x64tt", "conv21", 16, 64, "tt 1.2 27", B, 6.0 * G, "16x64"),
        scale("fb16x64ss", "i21fb", 16, 64, "ss 1.08 -40", I, 6.0 * G, "16x64"),
        scale("cv16x64ss", "conv21", 16, 64, "ss 1.08 -40", B, 6.0 * G, "16x64"),
    ]
    # deterministic 45-PVT matrix, both tuned designs (16 x 4 macro, 64-column wordline)
    for corner in ("ss", "ff", "sf", "fs", "tt"):
        for vdd in ("1.08", "1.2", "1.32"):
            for temp in ("-40", "27", "125"):
                for arch, args in (("i21fb", "28 26 pvt 10 0 1"), ("conv21", "25 14 pvt 10 16 0")):
                    J.append(dict(name=f"pvt_{arch}_{corner}_{vdd}_{temp}", est=0.5 * G, group="pvt",
                                  cmd=f"python3 scripts/v21/screen21.py {arch} {corner} {vdd} {temp} {args}"))
    # targeted perturbations (tuned designs): Vref +-50 mV, t_dev -4 / t_sa -1 (I+), t_dev -2 / t_sa -1 (B2)
    for pvt in ("ss 1.08 -40", "tt 1.2 27"):
        for tag, args in (("pert_vrefp50", "28 26 pert_vrefp50 10 0 1 50"),
                          ("pert_vrefm50", "28 26 pert_vrefm50 10 0 1 -50"),
                          ("pert_tdev22", "28 22 pert_tdev22 10 0 1"), ("pert_tsa27", "27 26 pert_tsa27 10 0 1")):
            J.append(dict(name=f"{tag}_i21fb_{pvt.split()[0]}", est=0.5 * G, group="pert",
                          cmd=f"python3 scripts/v21/screen21.py i21fb {pvt} {args}"))
    for tag, args in (("pert_tdev12", "25 12 pert_tdev12 10 16 0"), ("pert_tsa24", "24 14 pert_tsa24 10 16 0")):
        J.append(dict(name=f"{tag}_conv21_ss", est=0.5 * G, group="pert",
                      cmd=f"python3 scripts/v21/screen21.py conv21 ss 1.08 -40 {args}"))
    # large instantiated arrays: reserved for the 32 GB machine (memory unknown; run one at a time)
    J += [scale("fb32x64tt", "i21fb", 32, 64, "tt 1.2 27", I, 12.0 * G, "large"),
          scale("fb64x64tt", "i21fb", 64, 64, "tt 1.2 27", I, 16.0 * G, "large"),
          scale("cv64x64tt", "conv21", 64, 64, "tt 1.2 27", B, 16.0 * G, "large")]
    for j in J:
        j["log"] = os.path.join(LOGS, j["name"] + ".log")
    return J


LOGF = None


def log(*a):
    line = time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a)
    print(line, flush=True)
    if LOGF:
        LOGF.write(line + "\n")
        LOGF.flush()


def done(j):
    return os.path.exists(j["log"]) and "mismatches" in open(j["log"]).read()


def unit(j):
    return "v21j-" + j["name"].replace(".", "p")


def mem(j):
    try:
        return int(open(f"{CG}/v21.slice/{unit(j)}.service/memory.current").read())
    except OSError:
        return 0


def avail():
    for l in open("/proc/meminfo"):
        if l.startswith("MemAvailable"):
            return int(l.split()[1]) * 1024
    return 0


def state(j):
    out = subprocess.run(["systemctl", "--user", "show", "-p", "ActiveState", "-p", "Result", unit(j)],
                         capture_output=True, text=True).stdout
    d = dict(l.split("=", 1) for l in out.split() if "=" in l)
    return d.get("ActiveState", "inactive"), d.get("Result", "")


def main():
    global LOGF
    ap = argparse.ArgumentParser()
    ap.add_argument("--groups", default="16x64,pvt,pert")
    ap.add_argument("--budget-gb", type=float, default=8.0)
    ap.add_argument("--slice-gb", type=float, default=None)
    ap.add_argument("--maxjobs", type=int, default=6)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    budget = a.budget_gb * G
    groups = set(a.groups.split(","))
    os.makedirs(LOGS, exist_ok=True)
    J = [j for j in jobs() if j["group"] in groups]
    too_big = [j["name"] for j in J if j["est"] > budget]
    if too_big:
        sys.exit(f"budget {a.budget_gb} GB below the estimate of: {', '.join(too_big)}")
    waiting = [j for j in J if not done(j)]
    print(f"{len(J)} jobs in groups {sorted(groups)}; {len(J) - len(waiting)} complete; {len(waiting)} to run")
    if a.dry_run:
        for j in waiting:
            print(f"  {j['name']:28s} {j['group']:6s} est {j['est'] / G:4.1f} GB  {j['cmd']}")
        return
    subprocess.run(["systemctl", "--user", "set-property", "--runtime", "v21.slice",
                    f"MemoryMax={int((a.slice_gb or a.budget_gb + 0.5) * 1024)}M", "MemorySwapMax=0"],
                   capture_output=True)
    LOGF = open(os.path.join(QDIR, "sched.log"), "a")
    log("scheduler start;", len(waiting), "jobs to run; budget", a.budget_gb, "GB")
    running = {}
    for j in list(waiting):
        if state(j)[0] in ("active", "activating"):
            running[j["name"]] = [j, time.time(), 0]
            waiting.remove(j)
            log("adopt", j["name"])
    while waiting or running:
        for n, rj in list(running.items()):
            j, t0, _ = rj
            rj[2] = max(rj[2], mem(j))
            st, r = state(j)
            if st in ("active", "activating", "deactivating"):
                continue
            subprocess.run(["systemctl", "--user", "reset-failed", unit(j)], capture_output=True)
            del running[n]
            ok = done(j)
            log("finish", n, "ok" if ok else f"FAILED ({st}/{r})", f"{(time.time() - t0) / 60:.1f} min",
                f"peak(sampled) {rj[2] / G:.2f} GB")
            if not ok and "oom" in r and not j.get("solo"):
                j["solo"] = True
                waiting.insert(0, j)
                log("requeue solo", n)
        cur = lambda j: max(j["est"], mem(j))
        use = sum(cur(j) for j, _, _ in running.values())
        use_big = sum(cur(j) for j, _, _ in running.values() if j["est"] > SMALL)
        head = None
        for j in list(waiting):
            if len(running) >= a.maxjobs:
                break
            fits = use + j["est"] <= budget and avail() - j["est"] >= 1.5 * G
            if j.get("solo"):
                fits = fits and not running
            if head is not None:
                if j["est"] > SMALL:
                    continue
                if not (use_big + head["est"] > budget or use + j["est"] + head["est"] <= budget):
                    continue
            if not fits:
                if head is None:
                    head = j
                    if j.get("solo"):
                        break
                continue
            cap = f"{int((a.slice_gb or a.budget_gb + 0.5) * 1024)}M" if j["est"] > SMALL else "2G"
            subprocess.run(["systemd-run", "--user", "--quiet", f"--unit={unit(j)}", "--slice=v21.slice",
                            "-p", f"MemoryMax={cap}", "-p", "MemorySwapMax=0", f"--working-directory={REPO}",
                            "/bin/bash", "-c", f"{j['cmd']} > {j['log']} 2>&1"])
            running[j["name"]] = [j, time.time(), 0]
            waiting.remove(j)
            use += j["est"]
            if j["est"] > SMALL:
                use_big += j["est"]
            log("start", j["name"], f"est {j['est'] / G:.1f} GB; in use {use / G:.1f} GB; running {len(running)}")
            time.sleep(5)
        time.sleep(30)
    log("all done")


if __name__ == "__main__":
    main()
