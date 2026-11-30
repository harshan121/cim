# Moving the V2.1 simulation campaign to another machine

This guide moves the remaining V2.1 runs to a Linux machine with more memory (target: an Ubuntu VM with about 32 GB). The queue can be resumed: finished jobs are recognised from their logs and skipped.

## 1. Reference environment (the results so far were produced with these)

| Item | Version |
|---|---|
| ngspice | ngspice-47 (`CIM_NGSPICE`, default `~/eda/ngspice/bin/ngspice`) |
| PDK | IHP-Open-PDK commit `e73adb4` (`PDK_ROOT`, default `~/eda/IHP-Open-PDK`), with the compiled PSP103 OSDI files `psp103.osdi` and `psp103_nqs.osdi` |
| Python | 3.14.4, numpy 2.3.5 (any Python ≥ 3.10 and numpy ≥ 1.26 should work; reproduce the reference before trusting new results) |
| OS facilities | systemd user session (`systemd-run --user`), cgroup v2 |

Do not modify the PDK or the transistor models. Use the same PDK commit and OSDI build.

## 2. Transfer

On the source machine, `scripts/v21/queue/export21.sh` writes one archive (`v21_campaign_<date>.tar`) containing:
- a git bundle of branch `cim-v2.1-optimization` (all commits);
- the untracked results: every `results/v2.1/evidence/**` file, including `waveforms.npz`, and `results/v2.1/queue/`;
- `SHA256SUMS` for every file in the archive.

On the target machine:
```
mkdir v21 && tar -xf v21_campaign_<date>.tar -C v21 && cd v21 && sha256sum -c SHA256SUMS
git clone -b cim-v2.1-optimization repo.bundle cim-v0-archi
tar -xf results.tar -C cim-v0-archi          # evidence + queue logs, same relative paths
```

## 3. Validate the new environment before running the queue (mandatory)

```
cd cim-v0-archi
make test                                     # 89 Python tests
python3 scripts/v21/ref_repro.py              # Phase 0: must match the validated records exactly
```
In addition, rerun one finished instantiated-array case into a scratch name and compare it with the stored summary. For example, `scale_i21fb_16x8_tt_1.2_27_rs` is about 5 min and 0.4 GB:

```
python3 scripts/v21/queue/check_env21.py
```

It must report identical mismatches, setup / hold slack, sense margin, disturbance and energy. Small differences in the last digits indicate a different ngspice or OSDI build. Record any difference in the run manifest; **do not mix results from two environments without saying so.**

## 4. Run

```
python3 scripts/v21/queue/sched21.py --dry-run                                  # what is left
systemd-run --user --unit=v21-sched -p MemoryMax=300M \
    python3 scripts/v21/queue/sched21.py --groups 16x64,pvt,pert --budget-gb 22
systemd-run --user --unit=v21-sched-large -p MemoryMax=300M \
    python3 scripts/v21/queue/sched21.py --groups large --budget-gb 22      # after the above, or alone
```
- Choose `--budget-gb` as the memory assigned to the VM minus about 4 GB (OS, page cache, the scheduler).
- With 22 GB, three 16 × 64 runs (peak about 5.5 GB each) can run in parallel.
- The 32 × 64 and 64 × 64 estimates (12 / 16 GB) are deliberately conservative guesses. Their peak memory is logged (`peak(sampled)` in `results/v2.1/queue/sched.log`). If one is killed at the cap, it is retried once alone. A second failure is a measured feasibility result ("does not fit in N GB") and is reported as such, not extrapolated.
- Logs go to `results/v2.1/queue/logs/<job>.log` and evidence to `results/v2.1/evidence/<run>/`.
- Stopping the scheduler (`systemctl --user kill -s SIGKILL v21-sched`) does not stop running jobs; a restarted scheduler adopts them. Stopping a job unit (`systemctl --user stop v21j-<job>`) loses only that run.

## 5. Bring results back

Commit the new evidence (without `waveforms.npz`, which is gitignored) on the target machine, then:
```
git bundle create back.bundle <last-common-commit>..cim-v2.1-optimization
tar -cf evidence_back.tar results/v2.1/evidence results/v2.1/queue
```
Alternatively, push the branch if the remote is available there.

## 6. Notes on runtime and memory (measured on the source machine, 14 GB RAM)

| Job | Wall time | Peak memory |
|---|---|---|
| 16 × 4 screening / PVT / perturbation | 1.5–11 min (median 5.7) | ≤ 0.25 GB |
| 16 × 8 instantiated | 4.6 min | 0.34 GB |
| 16 × 16 / 16 × 32 instantiated | 23 / about 50 min | – |
| 16 × 64 instantiated | > 2 h (SS) | 1.7 GB, one jump to 5.3–5.5 GB part-way through the transient |

The ngspice memory jump (16 × 64) is not caused by the stored waveforms: those are interpolated to 10 ps and the vectors are restricted with `save`, so the stored data are well under 100 MB. Its cause is not identified. The scheduler handles it through the per-job estimates.
