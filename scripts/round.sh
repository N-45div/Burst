#!/usr/bin/env bash
# Play one whole round on the live tree with one model, until it bursts.
# Usage: scripts/round.sh MODEL [MAX_TURNS]
set -uo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
model="$1"; max="${2:-10}"; start=$(date +%s)
for i in $(seq 1 "$max"); do
  out="$(bash "$here/scripts/ex.sh" burst-keeper "cd /home/sprite/keeper && BURST_MODEL='$model' BURST_LONE=always python3 turn.py 2>&1 | tail -1" 300000 | tail -1)"
  echo "[$(( $(date +%s) - start )) s] $out"
  case "$out" in BURST*) exit 0;; esac
  if [ $(( $(date +%s) - start )) -gt 500 ]; then echo "stopped: out of time"; break; fi
done
echo "no burst after $i turns: rewinding the tree and starting a new round"
bash "$here/scripts/ex.sh" burst-keeper "cd /home/sprite/keeper && python3 turn.py --reset 'round stopped by hand, no burst'" 120000 | tail -1
