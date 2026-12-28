#!/usr/bin/env python3
"""Map test. Runs ON THE KEEPER. Four players from four parts of the world join; the host screen is photographed.

No AI turn is played. One city (Thrissur) is not in the built-in list, so the AI is asked once where it is.
Usage: python3 maptest.py
"""
import json
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

import room

BASE = "http://localhost:8080"
PEOPLE = [("Ada", "Pune"), ("Ben", "Thrissur"), ("Chloe", "toronto"), ("Dev", "Sydney"), ("Eve", "not a real place zz")]


def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=20))


def main():
    room.close_room()
    bad = 0
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        host = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
        host.goto(BASE + "/host#" + room.host_key())
        host.click("#open")
        host.wait_for_selector("#opened:not([hidden])", timeout=90000)
        code = host.inner_text("#code").strip()
        for name, city in PEOPLE:
            post("/api/join", {"code": code, "name": name, "city": city})
        # Three cities are in the built-in list. Thrissur needs the AI. With the AI resting it keeps its name but gets no light.
        lights = 0
        for _ in range(60):
            lights = host.locator("#map .light").count()
            if lights == 4 or (lights == 3 and room.ai_resting()):
                break
            time.sleep(1)
        time.sleep(3)
        shown = host.inner_text("#players").replace("\n", " ")
        wide = host.evaluate("document.documentElement.scrollWidth")
        lights = host.locator("#map .light").count()
        resting = room.ai_resting()
        for what, ok in (("the AI is resting: the three listed cities have a light" if resting else "four real cities have a light, the made-up one has none",
                          lights == 3 and "Thrissur" in shown if resting else lights == 4 and "zz" not in shown.lower()),
                         ("city names are tidied (toronto -> Toronto)", "Toronto" in shown),
                         ("the page is not wider than the screen", wide <= 1280)):
            bad += 0 if ok else 1
            print("%-58s %s" % (what, "PASS" if ok else "FAIL"), shown if not ok else "")
        host.screenshot(path="/tmp/phonetest/host-map.jpg", type="jpeg", quality=75)
        browser.close()
    room.close_room()
    print("maptest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    import guests
    sys.exit(guests.kept(main))      # test guests never stay in the real guest book
