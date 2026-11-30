#!/bin/bash
# Package the V2.1 campaign for another machine: git bundle of the branch + all untracked results
# (evidence incl. waveforms.npz, queue logs) + SHA256SUMS. Usage: export21.sh [outdir]
set -euo pipefail
REPO=$(cd "$(dirname "$0")/../../.." && pwd)
OUT=${1:-$REPO/..}
STAMP=$(date +%Y%m%d_%H%M)
W=$(mktemp -d)
cd "$REPO"
git bundle create "$W/repo.bundle" cim-v2.1-optimization
git rev-parse cim-v2.1-optimization > "$W/HEAD_COMMIT"
tar -cf "$W/results.tar" results/v2.1/evidence results/v2.1/queue
git status --short > "$W/UNCOMMITTED_STATUS.txt"
cp scripts/v21/queue/MIGRATION.md "$W/"
(cd "$W" && sha256sum repo.bundle HEAD_COMMIT results.tar UNCOMMITTED_STATUS.txt MIGRATION.md > SHA256SUMS)
tar -cf "$OUT/v21_campaign_$STAMP.tar" -C "$W" .
rm -rf "$W"
ls -la "$OUT/v21_campaign_$STAMP.tar"
