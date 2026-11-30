#!/bin/bash
# 2 x 128 I+ contract run, for the 32 GB machine ONLY. Do not launch before the review (config.json 'status').
# Reproducibility gate (run first, on the target machine):
#   1) python3 scripts/v21/queue/check_env21.py                 (tool / model versions)
#   2) python3 scripts/v21/queue/prep_2x128.py 18 11 2   and compare netlist.sha256 with 18dd8671ee71456f...
#   3) rerun scale_i21fb_16x8_tt_1.2_27_rs into a scratch name and compare with the stored summary (MIGRATION.md)
#   4) rerun scal21 ctrgle_g16 ss 1.08 -40 1 1 ss_1.08_-40 and compare with the stored JSON (tree, 256 columns)
set -e
cd /home/harshan/cim-v0-archi
systemd-run --user --unit=v21j-2x128 -p MemoryMax=28G -p MemorySwapMax=0 -p Nice=10 --working-directory=/home/harshan/cim-v0-archi \
  /bin/bash -c "python3 scripts/v21/queue/run_2x128.py 18 11 2 > results/v2.1/queue/prep_2x128/run.log 2>&1"
