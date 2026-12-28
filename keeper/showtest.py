#!/usr/bin/env python3
"""Show page test. Runs ON THE KEEPER. A stranger with no room code and no secret hits the piñata
from the public page, alone, until it really bursts. No AI is asked at any point.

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


def asked_at():
    """When the AI was last asked and said no. If this does not move, the AI was not asked."""
    return os.path.getmtime(decorators.REST) if os.path.exists(decorators.REST) else 0


def main():
    os.makedirs(OUT, exist_ok=True)
    key = room.host_key()
    room.close_room()
    for _ in range(60):                       # let a party page that was just closed be put away first
        if not turn.locked() and not turn.load_state().get("party"):
            break
        time.sleep(2)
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

        started = time.time()
        page.click("#vIdeas button:not([disabled]) >> nth=0")
        page.wait_for_function("document.getElementById('vStatus').textContent.includes('building') || document.getElementById('vLast').textContent.length > 0", timeout=15000)
        st, r = call("/api/hit", {"idea": housekit.IDEAS[0]})
        check("a second hit right away is refused", st == 409, r.get("error", ""))
        page.wait_for_function("document.getElementById('vLast').textContent.length > 0", timeout=120000)
        text = page.inner_text("#vLast")
        check("the stranger gets a result", "held" in text or "BURST" in text, "%s (%.0f s)" % (text[:70].replace("\n", " "), time.time() - started))
        mine = [e for e in turn.load_state()["events"] if e.get("player") == "A visitor"]
        check("the house built it, and the AI was not asked", bool(mine) and bool(mine[-1].get("fallback")) and "ai" not in mine[-1] and asked_at() == before)

        hits, burst = 1, "BURST" in text
        while not burst and hits < 18:
            page.wait_for_function("[...document.querySelectorAll('#vIdeas button')].some(b => !b.disabled)", timeout=40000)
            seen = page.evaluate("lastT")
            page.click("#vIdeas button:not([disabled]) >> nth=0")
            page.wait_for_function("lastT !== %r" % seen, timeout=120000)
            text = page.inner_text("#vLast")
            burst = "BURST" in text
            hits += 1
        took = time.time() - started
        check("a stranger alone plays to a real burst", burst, "%d hits in %.0f s" % (hits, took))
        if burst:
            check("the burst card shows the photo and the rewind", "went back in time" in text and "they match" in text and page.locator("#vLast img").count() == 1,
                  text[:60].replace("\n", " "))
            s = turn.load_state()
            check("the tree is proven clean again", turn.tree_hash() == s["base_hash"] and s["hits"] == 0, "rewound in %s s" % s.get("last_restore_s"))
            last = [e for e in s["events"] if e.get("player") == "A visitor" and not e["ok"]][-1]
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
        page.screenshot(path=OUT + "/show.jpg", type="jpeg", quality=75)
        check("the page is not wider than the screen", page.evaluate("document.documentElement.scrollWidth") <= 1280)
        check("the AI was never asked in the whole round", asked_at() == before)

        phone = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2).new_page()
        phone.on("pageerror", lambda e: errors.append("phone: " + str(e)[:120]))
        phone.goto(BASE + "/")
        phone.wait_for_selector("#vIdeas button", timeout=10000)
        phone.wait_for_timeout(2500)
        check("on a phone the page is not wider than the screen", phone.evaluate("document.documentElement.scrollWidth") <= 390)
        phone.screenshot(path=OUT + "/show-phone.jpg", type="jpeg", quality=75)

        st, v = call("/api/host/open", {}, host=key)
        st2, r2 = call("/api/hit", {"idea": housekit.IDEAS[1]})
        check("while a party is on, visitors wait", st == 200 and st2 == 409 and "party" in r2.get("error", "").lower(), r2.get("error", ""))
        page.wait_for_function("document.getElementById('vStatus').textContent.includes('party')", timeout=8000)
        check("the page says so, and its buttons are off", page.locator("#vIdeas button:not([disabled])").count() == 0, page.inner_text("#vStatus"))
        call("/api/host/close", {}, host=key)
        check("no page had a script error", not errors, "; ".join(errors[:3]))
        browser.close()
    print("showtest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
