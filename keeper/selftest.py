#!/usr/bin/env python3
"""Self-test. Runs ON THE KEEPER. Proves each rule of the check can burst the piñata,
and that the rewind really brings the tree back.

It breaks the tree on purpose, four different ways, and rewinds it each time.
It does not touch the score.

Usage: python3 selftest.py
"""
import base64
import json
import sys
import time

import turn

NASTY = [
    ("a page that never finishes loading", "loads",
     {"html": "<script>while(true){}</script>"}),
    # The web server then shows a folder listing, so it "loads" but the sign is gone.
    ("the page file is deleted", "sign",
     {"shell": "rm -f /home/sprite/tree/site/index.html"}),
    ("far too much glitter", "fast",
     {"html": "<canvas id=g style='position:fixed;inset:0;pointer-events:none'></canvas><script>"
              "(function(){const c=document.getElementById('g');c.width=innerWidth;c.height=innerHeight;"
              "const x=c.getContext('2d');function d(){const t=performance.now();"
              "while(performance.now()-t<150){x.fillStyle='hsl('+Math.random()*360+',90%,60%)';"
              "x.fillRect(Math.random()*c.width,Math.random()*c.height,2,2)}requestAnimationFrame(d)}d()})()</script>"}),
    ("the sign is painted over", "sign",
     {"html": "<div style='position:fixed;inset:0;z-index:99;background:#b31212'></div>"}),
    # This cover lets clicks pass through. Only looking at real pixels catches it.
    ("a see-through-to-clicks cover", "sign",
     {"html": "<div style='position:fixed;inset:0;z-index:5;pointer-events:none;background:#0b3d2e'></div>"}),
    ("the sign is renamed", "sign",
     {"html": "<script>document.getElementById('sign').textContent='Happy Holidays'</script>"}),
]


def main():
    state = turn.load_state()
    base = state.get("base_checkpoint")
    if not base:
        print("no base checkpoint yet: run turn.py once first")
        return 1

    # Start from the clean tree.
    back, secs, tries = turn.rewind(state)
    clean = turn.run_check("selftest-clean.jpg") if back else {"ok": False, "why": "the tree could not be rewound"}
    print("%-40s %s" % ("clean page passes", "PASS" if clean["ok"] else "FAIL " + json.dumps(clean)))
    bad = 0 if clean["ok"] else 1

    for name, rule, deco in NASTY:
        deco = dict({"name": name, "html": "", "files": [], "shell": ""}, **deco)
        payload = base64.b64encode(json.dumps(deco).encode()).decode()
        turn.tree_exec("echo %s | base64 -d > /tmp/deco.json && python3 /home/sprite/tree/tools/apply.py /tmp/deco.json" % payload)
        result = turn.run_check("selftest.jpg")
        caught = (not result["ok"]) and rule in result["failed"]

        back, secs, tries = turn.rewind(state)   # true only if the files match the clean ones
        after = turn.run_check("selftest.jpg") if back else {"ok": False}

        ok = caught and after["ok"]
        bad += 0 if ok else 1
        print("%-40s %s  burst by rule '%s' (%s), rewound in %.1f s (%d try), files match clean: %s, check passes: %s"
              % (name, "PASS" if ok else "FAIL", rule, result.get("reason") or "NOT CAUGHT", secs, tries, back, after["ok"]))

    # The tree is clean now. If a round was in play, end it, so the score matches the tree.
    if turn.load_state()["hits"]:
        turn.reset_round("round ended early: the self-test ran")
    print("selftest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
