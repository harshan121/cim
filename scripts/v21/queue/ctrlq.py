#!/usr/bin/env python3
"""Sequential runner for the reduced control-study jobs (one at a time, low priority, memory-aware).
jobs file: one shell command per line (run in the repo); done-marker = line in done.txt.
Before each start: MemAvailable >= 1.5 GB + 3.8 GB if a full-array ngspice (build/scl_*) runs below 4 GB RSS
(its mid-transient memory jump has not happened yet)."""
import os, subprocess, time
Q = os.path.expanduser("~/cim-queue/ctrl")
REPO = "/home/harshan/cim-v0-archi"
def avail():
    return int(next(l for l in open("/proc/meminfo") if l.startswith("MemAvailable")).split()[1]) * 1024
def need():
    # real ngspice processes only (pgrep -f would also match the invoking shell, whose command line holds the pattern)
    rss = []
    for pid in subprocess.run(["pgrep", "-x", "ngspice"], capture_output=True, text=True).stdout.split():
        try:
            if "build/scl_" in open(f"/proc/{pid}/cmdline").read():
                rss.append(int(next(l for l in open(f"/proc/{pid}/status") if l.startswith("VmRSS")).split()[1]) * 1024)
        except (OSError, StopIteration):
            pass
    pending = any(x < 4e9 for x in rss)
    return 1.5e9 + (3.8e9 if pending else 0)
def log(*a):
    open(f"{Q}/ctrlq.log", "a").write(time.strftime("%H:%M:%S ") + " ".join(map(str, a)) + "\n")
while True:
    done = set(open(f"{Q}/done.txt").read().splitlines()) if os.path.exists(f"{Q}/done.txt") else set()
    jobs = [l.strip() for l in open(f"{Q}/jobs.txt") if l.strip() and not l.startswith("#")]
    todo = [j for j in jobs if j not in done]
    if not todo:
        time.sleep(30); continue
    j = todo[0]
    while avail() < need():
        time.sleep(20)
    log("start", j)
    t0 = time.time()
    p = subprocess.run(["systemd-run", "--user", "--quiet", "--wait", "--collect", "-p", "MemoryMax=1500M",
                        "-p", "MemorySwapMax=0", "-p", "Nice=15", f"--working-directory={REPO}", "/bin/bash", "-c",
                        f"{j} >> {Q}/out.log 2>&1"])
    log("end", p.returncode, f"{time.time() - t0:.0f}s", j)
    open(f"{Q}/done.txt", "a").write(j + "\n")
