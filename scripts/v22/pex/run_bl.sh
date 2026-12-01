#!/bin/bash
source /home/harshan/eda/pex_env.sh
cd /home/harshan/eda/pexwork/v22
run() { echo "$(date +%T) start $1 $2" >> run_all.log; kpex extract --pdk ihp-sg13g2 --gds gds/$1.gds --cell $1 $3 --out-dir out_$1_$2 --tool-version-checks warn > out_$1_$2.log 2>&1; echo "$(date +%T) end $? $1 $2" >> run_all.log; }
for s in BLF_16 BLU_16 BLF_32 BLU_32; do
  run $s 25d "--2.5D"
  run $s fc "--fastercap --threads 2"
  if grep -q "GMRES" out_${s}_fc.log; then run $s fcg "--fastercap --galerkin --threads 2"; fi
done
echo DONE >> run_all.log
