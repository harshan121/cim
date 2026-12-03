#!/usr/bin/env bash
# Run queue for the 64 x 64 full-array regression on the MacBook. Keeps the machine awake (caffeinate), runs
# PAR jobs at a time, skips runs whose summary JSON already exists (safe to restart), logs to results/v2.4/logs.
#   PAR=1 bash scripts/v24/run_full64.sh          # default order: SS first (worst timing), then FF, TT
#   PAR=2 bash scripts/v24/run_full64.sh v23:ss v23:ff
# Memory: plan for ~12-16 GB per running job (32 x 64 peaked at 7.1-7.3 GB); PAR=1 below 32 GB RAM.
set -o pipefail      # macOS /bin/bash is 3.2: no 'wait -n', no set -u with empty arrays
cd "$(dirname "$0")/../.."
PAR=${PAR:-1}
if [ $# -gt 0 ]; then JOBS=("$@"); else JOBS=(v23:ss v23:ff v23:tt v23x:ss v23x:ff v23x:tt); fi
mkdir -p results/v2.4/logs
PY=${PYTHON:-python3}

one() {
  local prog=${1%%:*} corner=${1##*:}
  local out=results/v2.4/full64_${prog}_${corner}.json log=results/v2.4/logs/full64_${prog}_${corner}.log
  if [ -f "$out" ]; then echo "skip $1 (done)"; return; fi
  echo "$(date '+%F %T') start $1" | tee -a results/v2.4/logs/queue.log
  caffeinate -i -s $PY scripts/v24/full64.py run "$prog" "$corner" >"$log" 2>&1
  local rc=$?
  echo "$(date '+%F %T') end   $1 rc=$rc : $(tail -1 "$log")" | tee -a results/v2.4/logs/queue.log
}

# PAR lanes, jobs dealt round-robin; each lane runs its jobs one after the other
lane=0
while [ "$lane" -lt "$PAR" ]; do
  ( i=0; for j in "${JOBS[@]}"; do [ $((i % PAR)) -eq "$lane" ] && one "$j"; i=$((i + 1)); done ) &
  lane=$((lane + 1))
done
wait
echo "queue finished"; grep -h "PASS\|FAIL" results/v2.4/logs/full64_*.log
