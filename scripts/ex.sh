#!/usr/bin/env bash
# Run a shell command inside a Sprite and print its exit code and output.
# Usage: scripts/ex.sh SPRITE "command" [timeout_ms]
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
sprite="$1"; cmd="$2"; timeout="${3:-60000}"
body="$(python -I -c "import json,sys; print(json.dumps({'command':sys.argv[1],'timeout_ms':int(sys.argv[2])}))" "$cmd" "$timeout")"
bash "$here/sp.sh" POST "/sprites/$sprite/exec" "$body" | python -I -c "
import sys, json
for line in sys.stdin:
    line = line.strip()
    if not line:
        continue
    try:
        d = json.loads(line)
    except Exception:
        print(line[:400]); continue
    if d.get('type') == 'exec':
        print('exit', d.get('exit_status'))
        out = d.get('stdout', ''); err = d.get('stderr', '')
        if out: print(out[-3000:].rstrip())
        if err: print('stderr:', err[-1000:].rstrip())
    elif d.get('type') == 'error':
        print('ERROR', json.dumps(d.get('error')))
"
