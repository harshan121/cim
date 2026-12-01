#!/bin/bash
# Clean extraction pass with KLayout 0.30.14. FasterCap: default (GMRES), then Galerkin if GMRES does not converge.
source /home/harshan/eda/pex_env.sh
cd /home/harshan/eda/pexwork
run() { echo "$(date +%T) start $1 $2" >> run_all.log; kpex extract --pdk ihp-sg13g2 --gds gds/$1.gds --cell $1 $3 --out-dir out_$1_$2 --tool-version-checks warn > out_$1_$2.log 2>&1; echo "$(date +%T) end $? $1 $2" >> run_all.log; }
for s in S1_iso S2_plane S3_dense S4_trunk S5_column S3_dense_L2; do
  run $s 25d "--2.5D"
  run $s magic "--magic --magic-mode CC"
  run $s fc "--fastercap --threads 2"
  if grep -q "GMRES" out_${s}_fc.log; then run $s fcg "--fastercap --galerkin --threads 2"; fi
done
run S3_dense fc_tol01 "--fastercap --tolerance 0.01 --threads 2"
