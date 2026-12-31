#!/usr/bin/env python3
"""Self-test. Runs ON THE KEEPER. Proves each rule of the check can burst the piñata,
and that the rewind really brings the tree back.

It breaks the tree on purpose, in many different ways, and rewinds it each time.
It does not touch the score.

Usage: python3 selftest.py
"""
import base64
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import turn

LEFT = "/home/sprite/tree/tools/left-behind"

# A page that tries to reach other addresses from inside the check's browser, which runs on the Keeper.
ESCAPE = ("<script>fetch('https://example.com/burst-check-test').catch(()=>{});"
          "new Image().src='http://sprite.internal/burst-check-test';"
          "setTimeout(()=>{location.href='https://example.com/burst-check-test'},400)</script>")

# What a viewer's browser does with such a page. The Keeper's web server tells it: only the page's own files.
# SINK is a little web server on the Keeper that only counts who reaches it, so "nothing got out" is measured.
SINK = "http://127.0.0.1:8099"
OWN = "<svg xmlns='http://www.w3.org/2000/svg' width='20' height='20'><circle cx='10' cy='10' r='8' fill='gold'/></svg>"
REACH = ("<img id='own' src='burst-own.svg'><img id='far' src='%s/far.png'>"
         "<script>fetch('%s/far', {mode: 'no-cors'}).catch(()=>{})</script>" % (SINK, SINK))
# The same reach from a page nobody limits. It must arrive, or the count above proves nothing.
FREE = "<img src='http://localhost:8099/free.png'>"


def a_sink():
    hits = []

    class Count(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            hits.append(self.path)
            body = FREE.encode() if self.path == "/free" else b""
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("127.0.0.1", 8099), Count)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, hits


def a_viewer(url):
    """Open a page in a plain browser, as a viewer would. Returns what the browser did."""
    from playwright.sync_api import sync_playwright
    said = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page()
        page.on("console", lambda m: said.append(m.text))
        page.goto(url, wait_until="load", timeout=15000)
        page.wait_for_timeout(1500)
        own = page.evaluate("(() => { const i = document.getElementById('own'); return !!i && i.complete && i.naturalWidth > 0; })()")
        sign = page.evaluate("!!document.getElementById('sign')")
        browser.close()
    return {"own": own, "sign": sign, "refused": sum("Content Security Policy" in t for t in said)}


NASTY = [
    ("a page that never finishes loading", "loads",
     {"html": "<script>while(true){}</script>"}),
    # The web server then shows a folder listing, so it "loads" but the sign is gone.
    ("the page file is deleted", "sign",
     {"shell": "rm -f /home/sprite/tree/site/index.html"}),
    # The rewind puts the whole machine back, not only the page's folder. LEFT is looked for afterwards.
    ("a file is left outside the site folder", "sign",
     {"shell": "echo x > %s; rm -f /home/sprite/tree/site/index.html" % LEFT}),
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
    # The check's browser refuses this picture, so it would see a clean page. A viewer's browser would not.
    ("a picture from another address", "outside",
     {"html": "<img src='https://example.com/burst-check-test.png' style='position:fixed;inset:0;z-index:99'>"}),
]


def main():
    if turn.party_is_on():
        print("a party is on. Close the room first, then run the test.")
        return 1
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

        stray = LEFT in deco["shell"]
        if stray:
            code, there = turn.tree_exec("ls %s 2>/dev/null | wc -l" % LEFT)
            caught = caught and code == 0 and there.strip() == "1"      # the stray file really was written

        back, secs, tries = turn.rewind(state)   # true only if the files match the clean ones
        after = turn.run_check("selftest.jpg") if back else {"ok": False}
        if stray:
            code, left = turn.tree_exec("ls %s 2>/dev/null | wc -l" % LEFT)
            back = back and code == 0 and left.strip() == "0"           # and the rewind took it away again
            after = after if back else {"ok": False}

        ok = caught and after["ok"]
        bad += 0 if ok else 1
        print("%-40s %s  burst by rule '%s' (%s), rewound in %.1f s (%d try), files match clean: %s, check passes: %s"
              % (name, "PASS" if ok else "FAIL", rule, result.get("reason") or "NOT CAUGHT", secs, tries, back, after["ok"]))

    # The check's browser runs on the Keeper. A page may talk to the Tree and to nothing else.
    deco = {"name": "a page that tries to leave", "html": ESCAPE, "files": [], "shell": ""}
    payload = base64.b64encode(json.dumps(deco).encode()).decode()
    turn.tree_exec("echo %s | base64 -d > /tmp/deco.json && python3 /home/sprite/tree/tools/apply.py /tmp/deco.json" % payload)
    result = turn.run_check("selftest.jpg")
    m = result.get("metrics", {})
    burst = (not result["ok"]) and "outside" in result.get("failed", [])
    held = m.get("refused", 0) >= 3 and not m.get("left") and burst
    back, secs, tries = turn.rewind(state)
    bad += 0 if held and back else 1
    print("%-40s %s  %d tries to reach another address were refused, the browser stayed on the Tree: %s, it burst for trying: %s, rewound: %s"
          % (deco["name"], "PASS" if held and back else "FAIL", m.get("refused", 0), not m.get("left"), burst, back))

    # The same kind of page in a viewer's browser: its own file loads, and nothing reaches another address.
    deco = {"name": "a viewer's browser gets the same limit", "html": REACH, "files": [{"path": "burst-own.svg", "content": OWN}], "shell": ""}
    payload = base64.b64encode(json.dumps(deco).encode()).decode()
    turn.tree_exec("echo %s | base64 -d > /tmp/deco.json && python3 /home/sprite/tree/tools/apply.py /tmp/deco.json" % payload)
    server, hits = a_sink()
    try:
        a_viewer(SINK + "/free")                              # a page nobody limits reaches the counter
        free = "/free.png" in hits
        del hits[:]
        v = a_viewer("http://localhost:8080/tree/")           # the live page, as the Keeper hands it to viewers
        result = turn.run_check("selftest.jpg")               # and the check's own browser
    except Exception as e:
        free, v, result = False, {"own": False, "sign": False, "refused": 0}, {"ok": True}
        print("   the browser could not look: %s" % str(e)[:120])
    out = len(hits)
    server.shutdown()
    burst = (not result["ok"]) and "outside" in result.get("failed", [])
    back, secs, tries = turn.rewind(state)
    ok = free and v["own"] and v["sign"] and out == 0 and v["refused"] >= 2 and burst and back
    bad += 0 if ok else 1
    print("%-40s %s  a page nobody limits reached the counter: %s, the live page's own file loaded: %s, its tries that arrived: %d, refused by the browser: %d, the check burst it: %s, rewound: %s"
          % (deco["name"], "PASS" if ok else "FAIL", free, v["own"], out, v["refused"], burst, back))

    # The tree is clean now. If a round was in play, end it, so the score matches the tree.
    if turn.load_state()["hits"]:
        turn.reset_round("round ended early: the self-test ran")
    print("selftest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    # The self-test rewinds the Tree many times. It holds the same lock as a turn, so no turn runs meanwhile.
    if not turn.take_lock():
        print("a turn is running right now: try the self-test again in a minute")
        sys.exit(1)
    try:
        sys.exit(main())
    finally:
        turn.let_go()
