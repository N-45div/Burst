#!/usr/bin/env bash
# Call the Sprites API with the token from .env. The token is never printed.
# Usage: scripts/sp.sh METHOD PATH [JSON_BODY]
# Example: scripts/sp.sh GET /sprites
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
tok="$(grep '^SPRITES_TOKEN=' "$here/.env" | sed 's/^SPRITES_TOKEN=//' | tr -d '\r')"
method="$1"; path="$2"; shift 2
args=(-sS -X "$method" "https://api.sprites.dev/v1$path"
      -H "Authorization: Bearer $tok"
      -H "Sprites-Api-Version: 2026-12-01")
if [ $# -gt 0 ]; then
  args+=(-H "Content-Type: application/json" -d "$1")
fi
curl "${args[@]}"
