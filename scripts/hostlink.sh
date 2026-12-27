#!/usr/bin/env bash
# Print the host's secret link for the party room. Keep it to yourself: anyone with it can open rooms.
# Usage: scripts/hostlink.sh [PUBLIC_ADDRESS_OF_THE_KEEPER]
here="$(cd "$(dirname "$0")/.." && pwd)"
base="${1:-https://http--burst-keeper--default--n-divij.sprites.app}"
key="$(bash "$here/scripts/ex.sh" burst-keeper "cat /home/sprite/keeper/data/host.key" | sed -n 2p)"
echo "$base/host#$key"
