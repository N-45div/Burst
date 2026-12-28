#!/usr/bin/env python3
"""Sign test. Runs ON THE KEEPER. A birthday room, from opening to closing.

It checks that the party's own words are on the page, that those words are what must stay
readable, that a burst goes back to the birthday page (not the Christmas one), and that
the Christmas tree is back, proven clean, after the party.

Usage: python3 signtest.py        (one AI turn)
"""
import json
import sys
import time
import urllib.error
import urllib.request

import room
import turn

BASE = "http://localhost:8080"
SIGN = "Happy Birthday Maya & Jo's 30th"[:28]
bad = 0


def call(path, body=None, token="", host=""):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "X-Burst-Token": token, "X-Burst-Host": host})
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-62s %s %s" % (what, "PASS" if ok else "FAIL", detail))


def page():
    return turn.tree_exec("cat %s/index.html" % turn.SITE)[1]


def main():
    key = room.host_key()
    room.close_room()
    for _ in range(60):                       # let a party page that was just closed be put away first
        time.sleep(1)
        if not turn.load_state().get("party") and not turn.locked():
            break
    home = turn.load_state()
    home_base, home_hash = home["base_checkpoint"], home["base_hash"]
    check("before the party the tree is the Christmas one", not home.get("party") and "Merry Christmas" in page())

    started = time.time()
    st, v = call("/api/host/open", {"sign": SIGN + "<script>", "picture": "cake"}, host=key)
    s = turn.load_state()
    html = page()
    check("the host opens a birthday room", st == 200 and v.get("sign") == SIGN, "%r in %.0f s" % (v.get("sign"), time.time() - started))
    check("the page shows the party's words and picture", "Happy Birthday Maya &amp; Jo" in html and "\U0001F382" in html and "Merry Christmas" not in html)
    check("the page has no code from the sign box", "<script>" not in html)
    check("the party page is the new clean start, proven by a rewind", s.get("sign") == SIGN and s["base_checkpoint"] != home_base and turn.tree_hash() == s["base_hash"])
    r = turn.run_check("signtest.jpg", SIGN)
    check("the clean birthday page passes the check", r["ok"], r.get("reason", ""))
    r = turn.run_check("signtest.jpg", "Merry Christmas")
    check("the old words would fail: the check really reads the sign", not r["ok"] and "sign" in r.get("failed", []))

    ada = call("/api/join", {"code": v["code"], "name": "Ada", "city": "Pune"})[1]
    call("/api/wish", {"wish": "three small balloons in the corner"}, token=ada["token"])
    last = {}
    for _ in range(90):
        time.sleep(2)
        view = call("/api/room", token=ada["token"])[1]
        if view.get("status") == "idle" and view.get("last"):
            last = view["last"]
            break
    check("a wish is built on the birthday page", last.get("kind") in ("hit", "burst"), "%s: %s" % (last.get("kind"), last.get("name")))

    # Now break it on purpose: cover the sign. This must burst, and the rewind must bring back the BIRTHDAY page.
    turn.tree_exec("""python3 - <<'EOF'
p='%s/index.html'
s=open(p).read()
open(p,'w').write(s.replace('</body>', "<div style='position:fixed;inset:0;z-index:5;background:#0b3d2e'></div></body>"))
EOF""" % turn.SITE)
    r = turn.run_check("signtest.jpg", SIGN)
    check("covering the birthday sign bursts it", not r["ok"] and "sign" in r.get("failed", []), r.get("reason", ""))
    s = turn.load_state()
    back, secs, tries = turn.rewind(s)
    s["hits"] = 0
    turn.save_state(s)
    html = page()
    check("the rewind brings back the birthday page, not the Christmas one", back and "Happy Birthday Maya" in html and "balloon" not in html.lower(), "%.1f s" % secs)

    call("/api/host/close", {}, host=key)
    done = False
    for _ in range(60):
        time.sleep(2)
        s = turn.load_state()
        if not s.get("party") and not turn.locked():
            done = True
            break
    check("after the party the Christmas tree is back, proven clean",
          done and s["base_checkpoint"] == home_base and turn.tree_hash() == home_hash and "Merry Christmas" in page())
    r = turn.run_check("signtest.jpg")
    check("and it passes the normal check again", r["ok"], r.get("reason", ""))
    print("signtest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    import guests
    sys.exit(guests.kept(main))      # test guests never stay in the real guest book
