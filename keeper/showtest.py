#!/usr/bin/env python3
"""Show page test. Runs ON THE KEEPER. A stranger with no room code and no secret hits the piñata
from the public page, alone, until it really bursts. A visitor picks one of the house's ideas.
The AI may write that hit when it can be reached; else the house builds it.

Usage: python3 showtest.py
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

from playwright.sync_api import sync_playwright

import decorators
import housekit
import room
import turn
import visitors
import web

BASE = "http://localhost:8080"
OUT = "/tmp/phonetest"
bad = 0


def call(path, body=None, host=""):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "X-Burst-Host": host})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-62s %s %s" % (what, "PASS" if ok else "FAIL", detail))


def picture(page, name, part=None):
    """A real screen for the public page's "What a party looks like" (web.PICTURES), with made-up guests.
    Taken only when BURST_PICTURES=1."""
    if os.environ.get("BURST_PICTURES") != "1":
        return          # the public page's pictures were checked by eye: only a run that asks for new ones replaces them
    try:
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "pics")
        os.makedirs(folder, exist_ok=True)
        (page.locator(part) if part else page).screenshot(path=os.path.join(folder, name + ".tmp.jpg"), type="jpeg", quality=82)
        os.replace(os.path.join(folder, name + ".tmp.jpg"), os.path.join(folder, name))
    except Exception as e:
        print("   (no picture %s: %s)" % (name, repr(e)[:80]))


def asked_at():
    """When the AI was last asked and said no. If this does not move, the AI was not asked."""
    return os.path.getmtime(decorators.REST) if os.path.exists(decorators.REST) else 0


def main():
    if turn.party_is_on():
        print("a party is on. Close the room first, then run the test.")
        return 1
    os.makedirs(OUT, exist_ok=True)
    key = room.host_key()
    room.close_room()
    for _ in range(60):                       # let a party page that was just closed be put away first
        if not turn.locked() and not turn.load_state().get("party"):
            break
        time.sleep(2)
    # The rewind panel's facts, on made-up events: shown while the Tree goes back (never past 90 s), then for a
    # short while after (the next hits do not hide it), with the fingerprint; nothing long after.
    now = time.time()
    burst = lambda **k: dict({"ok": False, "round": 1, "hit": 3, "checkpoint": "v7"}, **k)
    going = room.rewind_of([burst(rewinding=True, rewind_from=now - 5)])
    stale = room.rewind_of([burst(rewinding=True, rewind_from=now - room.REWIND_LONGEST - 5)])
    done = room.rewind_of([burst(rewind_from=now - 8, restore_s=3.1, restored=True, fingerprint="02d78df0abcdef12", undid=40)])
    old = room.rewind_of([burst(rewind_from=now - 8 - room.REWIND_SHOWN - 5, restore_s=3.1, restored=True)])
    after = room.rewind_of([burst(rewind_from=now - 8, restore_s=3.1, restored=True), {"ok": True, "round": 2, "hit": 1}])
    plain = room.rewind_of([burst()])                  # a burst from before the panel was built: nothing to show
    check("the rewind panel's facts come only from the score, and only for a while",
          going and going["rewinding"] and 4 <= going["since"] <= 6 and going["checkpoint"] == "v7" and stale is None
          and done and not done["rewinding"] and done["fingerprint"].startswith("02d78df0") and done["undid"] == 40
          and old is None and after and after["restored"] and plain is None,
          json.dumps([going, stale, done, old, plain])[:160])
    events = call("/state.json")[1].get("events", [])
    check("the public score never has a party sign's own words", events and not any(
        "text" in ((e.get("metrics") or {}).get("sign") or {}) for e in events), "%d turns" % len(events))

    real_run, ran = room.run_turn, []
    room.run_turn = lambda *a: ran.append(a)
    try:
        visitors.play("fireworks")
        visitors.play("fireworks", True)
    finally:
        room.run_turn = real_run
    guest = {"t": "2027-01-02T10:00:00Z", "player": "Ann", "wish": "a kite", "guest": True}
    line = lambda *events: "No real party" in web.who_played(list(events))
    check("the page says that no real party was played, until a real guest plays",
          line(dict(guest, test=True)) and line(dict(guest, test=True), {"t": guest["t"], "kind": "note", "guest": True}) and not line(dict(guest, test=True), guest))
    check("a real visitor's hit is not called a test, and ours is", ran == [("--visitor", "fireworks"), ("--visitor", "fireworks", "--test")], str(ran))

    before = asked_at()
    check("a made-up idea is refused", call("/api/hit", {"idea": "<script>alert(1)</script>"})[0] == 409)
    check("typed words are refused: only the house's own ideas", call("/api/hit", {"idea": "a snowman wearing sunglasses"})[0] == 409)

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)[:120]))
        page.goto(BASE + "/")
        page.wait_for_selector("#vIdeas button", timeout=10000)
        check("the show page offers a stranger six ideas", page.locator("#vIdeas button").count() == 6)
        page.wait_for_function("[...document.querySelectorAll('#vIdeas button')].some(b => !b.disabled)", timeout=30000)
        page.wait_for_function("seenOnce", timeout=15000)
        v = call("/api/show")[1]
        # The page shows the last real burst first, unless a visitor played in the last 2 minutes: then that result.
        if v.get("burst") and not (v.get("last") and time.time() - v["last"]["t"] < 120):
            first = page.inner_text("#vLast")
            check("before any hit, the corner shows the last real burst", "the last real burst" in first.lower(), first[:70].replace("\n", " "))

        started = time.time()
        seen = page.evaluate("lastT")
        ai_ready = bool(decorators.visitor_ready())
        page.wait_for_function("!document.getElementById('go').disabled", timeout=30000)
        page.click("#go")                         # the first one with the big button at the top, the rest by hand
        page.wait_for_function("document.getElementById('vStatus').textContent.includes('building') || lastT !== %r" % seen, timeout=15000)
        st, r = call("/api/hit", {"idea": housekit.IDEAS[0]})
        check("a second hit right away is refused", st == 409, r.get("error", ""))
        page.wait_for_function("lastT !== %r" % seen, timeout=120000)
        text = page.inner_text("#vLast")
        check("the stranger gets a result", "held" in text or "BURST" in text, "%s (%.0f s)" % (text[:70].replace("\n", " "), time.time() - started))
        line = page.inner_text("#goSay")
        check("the big button at the top does it, and the line beside it says how it went", "Not broken yet." in line or "BURST!" in line, line)
        mine = [e for e in turn.load_state()["events"] if e.get("player") == "A visitor"]
        shown = [e for e in call("/state.json")[1]["events"] if e.get("wish")]
        check("this test's own hit is marked as a test, in the score and on the public page", bool(mine) and mine[-1].get("test") is True
              and shown[-1].get("player") == "a test visitor" and "A test visitor asked" in urllib.request.urlopen(BASE + "/", timeout=30).read().decode())
        last = mine[-1] if mine else {}
        if ai_ready:
            check("a stranger's hit asked the AI, or the house said why it could not",
                  bool(last.get("ai")) or bool(last.get("fallback")), last.get("by") or last.get("fallback") or "")
            check("the result names who built it", "built" in text.lower(), text[:70].replace("\n", " "))
        else:
            check("with the AI away, the house built it and the AI was not asked",
                  bool(last.get("fallback")) and "ai" not in last and asked_at() == before, last.get("fallback", ""))

        hits, burst = 1, "BURST" in text
        while not burst and hits < 18:
            page.wait_for_function("[...document.querySelectorAll('#vIdeas button')].some(b => !b.disabled)", timeout=40000)
            seen = page.evaluate("lastT")
            page.click("#vIdeas button:not([disabled]) >> nth=0")
            page.wait_for_function("lastT !== %r" % seen, timeout=120000)
            text = page.inner_text("#vLast")
            burst = "BURST" in text
            hits += 1
            if not burst:                         # the first screen, with the fullest page that held
                page.evaluate("scrollTo(0, 0)")
                page.wait_for_timeout(1500)
                page.screenshot(path=OUT + "/show.jpg", type="jpeg", quality=75)
        took = time.time() - started
        check("a stranger alone plays to a real burst", burst, "%d hits in %.0f s" % (hits, took))
        if burst:
            check("the burst card shows the photo, the rewind, and the Sprite proof",
                  "went back in time" in text and "they match" in text and "no keys" in text.lower()
                  and page.locator("#vLast img").count() == 1,
                  text[:80].replace("\n", " "))
            shown = page.locator(".stage .rewind").count() and page.locator(".stage .rewind").is_visible()
            panel = page.inner_text(".stage .rewind") if shown else ""
            log = page.evaluate("rwLog")
            check("while the Tree went back, the page said so, with a running clock", "going" in log, log)
            proof = (turn.load_state().get("base_hash") or "?")[:8]
            check("then the rewind panel says how it went, with this rewind's fingerprint", "back" in log and "Back in" in panel
                  and "fingerprint %s matches" % proof in " ".join(panel.split()), "%s / %s" % (log, panel[:90].replace("\n", " ")))
            if "Back in" in panel:
                picture(page, "rewind.jpg", ".playrow .stage")
            page.wait_for_function("document.querySelector('.stage .rewind').hidden", timeout=12000)
            line = page.inner_text("#goSay")
            check("the line at the top says it burst, and that the computer went back", "BURST!" in line and "went back in time" in line, line)
            s = turn.load_state()
            check("the tree is proven clean again", turn.tree_hash() == s["base_hash"] and s["hits"] == 0, "rewound in %s s" % s.get("last_restore_s"))
            last = [e for e in s["events"] if e.get("player") == "A visitor" and not e["ok"]][-1]
            left = turn.attic_count()
            check("the hits left files in the attic, outside the page, and the rewind took them away too",
                  last.get("undid", 0) >= turn.SCRAPS and left == 0, "%s files before, %s after" % (last.get("undid"), left))
            keep = last.get("keep", "")
            if last.get("survived"):
                try:
                    with urllib.request.urlopen(BASE + "/keep/" + keep, timeout=20) as r:
                        kept, boxed = r.read().decode("utf-8", "replace"), r.headers.get("Content-Security-Policy", "")
                except Exception as e:
                    kept, boxed = "", repr(e)[:80]
                check("the last page that survived is kept, and shown in a sandbox",
                      bool(keep) and boxed.startswith("sandbox") and 'id="sign"' in kept and kept.count('<div id="hk') == last["survived"],
                      "%s: %d decorations, %d hits survived" % (keep, kept.count('<div id="hk'), last["survived"]))
                check("the burst card links to the kept page", page.locator('#vLast a[href="/keep/%s"]' % keep).count() == 1)
            else:
                print("   (the round burst on its first hit, so there was no page to keep)")
            check("a made-up page name is refused", call("/keep/r999999")[0] == 404 and call("/keep/..%2Fhost.key")[0] == 404)
            page.wait_for_function("document.getElementById('sHits').textContent === '0'", timeout=8000)
            check("the score on the page moved by itself", page.inner_text("#sBursts") == str(s["bursts"]), page.inner_text("#sBursts"))
            page.wait_for_timeout(1500)
        check("the page is not wider than the screen", page.evaluate("document.documentElement.scrollWidth") <= 1280)
        if not ai_ready:
            check("the AI was never asked in the whole round", asked_at() == before)
        else:
            check("a stranger's round stayed inside the visitor share",
                  decorators.spent().get("visitor_calls", 0) <= decorators.VISITOR_DAY,
                  str(decorators.spent().get("visitor_calls", 0)))

        phone = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2).new_page()
        phone.on("pageerror", lambda e: errors.append("phone: " + str(e)[:120]))
        phone.goto(BASE + "/")
        phone.wait_for_selector("#vIdeas button", timeout=10000)
        phone.wait_for_timeout(2500)
        check("on a phone the page is not wider than the screen", phone.evaluate("document.documentElement.scrollWidth") <= 390)
        low = phone.evaluate("document.getElementById('go').getBoundingClientRect().bottom")
        check("on a phone the big button is on the first screen", low <= 844, "%d of 844" % low)
        phone.screenshot(path=OUT + "/show-phone.jpg", type="jpeg", quality=75)

        st, v = call("/api/host/open", {}, host=key)
        st2, r2 = call("/api/hit", {"idea": housekit.IDEAS[1]})
        check("while a party is on, visitors wait", st == 200 and st2 == 409 and "party" in r2.get("error", "").lower(), r2.get("error", ""))
        page.wait_for_function("document.getElementById('vStatus').textContent.includes('party')", timeout=8000)
        check("the page says so, and its buttons are off", page.locator("#vIdeas button:not([disabled]), #go:not([disabled])").count() == 0, page.inner_text("#vStatus"))
        call("/api/host/close", {}, host=key)
        check("no page had a script error", not errors, "; ".join(errors[:3]))
        browser.close()
    print("showtest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
