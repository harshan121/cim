#!/usr/bin/env python3
"""V2.1 campaign scheduler (memory-aware, priority-ordered).

Every job runs as its own transient unit in v21.slice (MemoryMax 9G, no swap), so an OOM kills one
job, not the campaign. A job starts only if

  sum over running jobs of max(estimate, measured memory) + external usage + estimate <= BUDGET

and the system keeps >= 1.5 GB available. Jobs start in priority order. A small job (est <= 0.6 GB,
minutes long) may backfill past a blocked higher-priority job only if that job is blocked by large
jobs anyway, or if both still fit. Large jobs never overtake each other. A job killed by OOM is
re-queued once as "solo" (it then starts only when nothing else runs).
"""
import os
import subprocess
import time

REPO = "/home/harshan/cim-v0-archi"
Q = "/home/harshan/cim-queue/v21"
CG = "/sys/fs/cgroup/user.slice/user-1000.slice/user@1000.service"
BUDGET = 8.0e9
SMALL = 0.6e9
MAXJOBS = 6
LOG = open(f"{Q}/sched.log", "a", buffering=1)
I = "28 26 10 1 0"     # I+   t_sa t_dev t_lset read_single t_sa_load
B = "25 14 10 0 16"    # B2
G = 1e9


def log(*a):
    LOG.write(time.strftime("%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")


def scale(n, arch, r, c, pvt, t, est):
    return dict(name=n, est=est, cmd=f"python3 scripts/v21/scale21.py {arch} {r} {c} {pvt} {t}", log=f"{Q}/sq_{n}.log")


JOBS = [
    # priority 2: matched slow-corner 16 x 64
    scale("fb16x64ss", "i21fb", 16, 64, "ss 1.08 -40", I, 2.3 * G),
    scale("cv16x64ss", "conv21", 16, 64, "ss 1.08 -40", B, 2.3 * G),
    # priority 4: scaling ladder / 64 x 64 feasibility (64 x 64 estimate deliberately conservative)
    scale("fb32x64tt", "i21fb", 32, 64, "tt 1.2 27", I, 3.2 * G),
    scale("fb64x64tt", "i21fb", 64, 64, "tt 1.2 27", I, 6.0 * G),
    scale("cv64x64tt", "conv21", 64, 64, "tt 1.2 27", B, 6.0 * G),
]
# priority 5: deterministic 45-PVT matrix (both tuned designs) and perturbations
for corner in ("ss", "ff", "sf", "fs", "tt"):
    for vdd in ("1.08", "1.2", "1.32"):
        for temp in ("-40", "27", "125"):
            for arch, args in (("i21fb", "28 26 pvt 10 0 1"), ("conv21", "25 14 pvt 10 16 0")):
                n = f"pvt_{arch}_{corner}_{vdd}_{temp}"
                JOBS.append(dict(name=n, est=0.5 * G, log=f"{Q}/{n}.log",
                                 cmd=f"python3 scripts/v21/screen21.py {arch} {corner} {vdd} {temp} {args}"))
for pvt in ("ss 1.08 -40", "tt 1.2 27"):
    for tag, args in (("pert_vrefp50", "28 26 pert_vrefp50 10 0 1 50"), ("pert_vrefm50", "28 26 pert_vrefm50 10 0 1 -50"),
                      ("pert_tdev22", "28 22 pert_tdev22 10 0 1"), ("pert_tsa27", "27 26 pert_tsa27 10 0 1")):
        n = f"{tag}_i21fb_{pvt.split()[0]}"
        JOBS.append(dict(name=n, est=0.5 * G, log=f"{Q}/{n}.log",
                         cmd=f"python3 scripts/v21/screen21.py i21fb {pvt} {args}"))
for tag, args in (("pert_tdev12", "25 12 pert_tdev12 10 16 0"), ("pert_tsa24", "24 14 pert_tsa24 10 16 0")):
    n = f"{tag}_conv21_ss"
    JOBS.append(dict(name=n, est=0.5 * G, log=f"{Q}/{n}.log",
                     cmd=f"python3 scripts/v21/screen21.py conv21 ss 1.08 -40 {args}"))


def mem(path):
    try:
        return int(open(f"{CG}/{path}/memory.current").read())
    except OSError:
        return 0


def avail():
    for l in open("/proc/meminfo"):
        if l.startswith("MemAvailable"):
            return int(l.split()[1]) * 1024
    return 0


def done(j):
    return os.path.exists(j["log"]) and "mismatches" in open(j["log"]).read()


def unit(j):
    return "v21j-" + j["name"].replace(".", "p")


def result(j):
    return subprocess.run(["systemctl", "--user", "show", "-p", "Result", "--value", unit(j)],
                          capture_output=True, text=True).stdout.strip()


def main():
    log("scheduler start;", len(JOBS), "jobs")
    waiting = [j for j in JOBS if not done(j)]
    running = {}
    while waiting or running:
        # external: the paused stage-1 queue (v21-scale2). Stop it once both 16 x 64 TT runs are done.
        ext = mem("app.slice/v21-scale2.service")
        alive = subprocess.run(["pgrep", "-f", "scale21.py .* 16 64 tt"], capture_output=True).returncode == 0
        if ext and not alive and all(done(dict(log=f"{Q}/sq_{n}.log")) for n in ("fb16x64tt", "cv16x64tt")):
            subprocess.run(["systemctl", "--user", "stop", "v21-scale2"])
            log("stage-1 TT runs complete; stopped v21-scale2")
            ext = 0
        for n, (j, p, t0) in list(running.items()):
            if p.poll() is not None:
                r = result(j)
                subprocess.run(["systemctl", "--user", "reset-failed", unit(j)], capture_output=True)
                del running[n]
                ok = done(j)
                log("finish", n, "ok" if ok else f"FAILED ({r})", f"{(time.time() - t0) / 60:.1f} min")
                if not ok and "oom" in r and not j.get("solo"):
                    j["solo"] = True
                    waiting.insert(0, j)
                    log("requeue solo", n)
        use = ext + sum(max(j["est"], mem(f"v21.slice/{unit(j)}.service")) for j, _, _ in running.values())
        use_big = ext + sum(max(j["est"], mem(f"v21.slice/{unit(j)}.service"))
                            for j, _, _ in running.values() if j["est"] > SMALL)
        head = None
        for j in list(waiting):
            if len(running) >= MAXJOBS:
                break
            fits = use + j["est"] <= BUDGET and avail() - j["est"] >= 1.5 * G
            if j.get("solo"):
                fits = fits and not running
            if head is not None:
                if j["est"] > SMALL:
                    continue
                if not (use_big + head["est"] > BUDGET or use + j["est"] + head["est"] <= BUDGET):
                    continue
            if not fits:
                if head is None:
                    head = j
                    if j.get("solo"):
                        break
                continue
            cap = "8.5G" if j["est"] > SMALL else "2G"
            p = subprocess.Popen(["systemd-run", "--user", "--quiet", "--wait", "--collect", f"--unit={unit(j)}",
                                  "--slice=v21.slice", "-p", f"MemoryMax={cap}", "-p", "MemorySwapMax=0",
                                  f"--working-directory={REPO}", "/bin/bash", "-c", f"{j['cmd']} > {j['log']} 2>&1"])
            running[j["name"]] = (j, p, time.time())
            waiting.remove(j)
            use += j["est"]
            if j["est"] > SMALL:
                use_big += j["est"]
            log("start", j["name"], f"est {j['est'] / G:.1f} GB; in use {use / G:.1f} GB; running {len(running)}")
            time.sleep(5)
        time.sleep(30)
    open(f"{Q}/SCHEDDONE", "w").write(time.ctime() + "\n")
    log("all done")


if __name__ == "__main__":
    main()
