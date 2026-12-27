#!/usr/bin/env bash
# Copy a local folder into a Sprite.
# Usage: scripts/push.sh SPRITE LOCAL_DIR REMOTE_DIR
set -euo pipefail
here="$(cd "$(dirname "$0")/.." && pwd)"
sprite="$1"; src="$2"; dest="$3"
tok="$(grep '^SPRITES_TOKEN=' "$here/.env" | sed 's/^SPRITES_TOKEN=//' | tr -d '\r')"
tmp="$(mktemp)"
tar -C "$src" --exclude='__pycache__' --exclude='data' -cf "$tmp" .
curl -sS -o /dev/null -w "upload: HTTP %{http_code}\n" -X PUT \
  "https://api.sprites.dev/v1/sprites/$sprite/fs/write?path=/tmp/burst-push.tar" \
  -H "Authorization: Bearer $tok" -H "Sprites-Api-Version: 2026-12-01" \
  -H "Content-Type: application/octet-stream" --data-binary @"$tmp"
rm -f "$tmp"
bash "$here/scripts/ex.sh" "$sprite" "mkdir -p $dest && tar -xf /tmp/burst-push.tar -C $dest --no-same-owner && ls $dest"
