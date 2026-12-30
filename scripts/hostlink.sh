#!/usr/bin/env bash
# Print the host's secret link for the party room. Keep it to yourself: anyone with it can open rooms.
# Usage: scripts/hostlink.sh PUBLIC_ADDRESS_OF_YOUR_KEEPER   (for example https://your-keeper.sprites.app)
here="$(cd "$(dirname "$0")/.." && pwd)"
base="${1:?give the public address of your Keeper, for example: scripts/hostlink.sh https://your-keeper.sprites.app}"
key="$(bash "$here/scripts/ex.sh" burst-keeper "cat /home/sprite/keeper/data/host.key" | sed -n 2p)"
echo "$base/host#$key"
