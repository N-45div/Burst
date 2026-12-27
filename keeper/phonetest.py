#!/usr/bin/env python3
"""Phone test. Runs ON THE KEEPER. Two pretend phones and a host screen use the real pages.

It opens a room from the host screen, joins on both phones by typing, plays one real
turn by tapping, and saves a picture of each screen in /tmp/phonetest/.

Usage: python3 phonetest.py        (one AI turn)
"""
import os
import sys

from playwright.sync_api import sync_playwright

import room

BASE = "http://localhost:8080"
OUT = "/tmp/phonetest"
bad = 0


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-56s %s %s" % (what, "PASS" if ok else "FAIL", detail))


def main():
    os.makedirs(OUT, exist_ok=True)
    room.close_room()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        phone = dict(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True, device_scale_factor=2)
        host = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
        ada = browser.new_context(**phone).new_page()
        ben = browser.new_context(**phone).new_page()

        host.goto(BASE + "/host#wrong-key")
        host.wait_for_selector("#denied:not([hidden])", timeout=8000)
        check("the host screen refuses a wrong secret link", True)

        host.goto(BASE + "/host#" + room.host_key())
        host.reload()
        host.fill("#sign", "Happy Birthday Maya")
        host.click('#pictures button[data-k="cake"]')
        host.click("#open")
        host.wait_for_selector("#opened:not([hidden])", timeout=90000)
        code = host.inner_text("#code").strip()
        check("the host opens a birthday room from the host screen", len(code) == 4 and "Happy Birthday Maya" in host.inner_text("#sub"), code)

        for page, name, city in ((ada, "Ada", "pune"), (ben, "Ben", "Thrissur")):
            page.goto(BASE + "/play")
            page.fill("#code", code)
            page.fill("#name", name)
            page.fill("#city", city)
            page.click("#join")
            page.wait_for_selector("#game:not([hidden])", timeout=8000)
        ada.wait_for_selector("#wishBox:not([hidden])", timeout=8000)
        check("Ada's phone says it is her turn", "Your turn" in ada.inner_text("#status"), ada.inner_text("#status"))
        check("the phone shows what the party celebrates", "Happy Birthday Maya" in ada.inner_text("#sub"), ada.inner_text("#sub"))
        ben.wait_for_function("document.getElementById('status').textContent.includes('Ada')", timeout=8000)
        check("Ben's phone says Ada is choosing, with no wish box", ben.is_hidden("#wishBox"), ben.inner_text("#status"))
        host.wait_for_function("document.getElementById('players').textContent.includes('Ben')", timeout=8000)
        check("the host screen lists both players", "Ada" in host.inner_text("#players"))
        host.wait_for_function("document.querySelectorAll('#map .light').length === 2", timeout=45000)
        check("the host map has a light for each player's city", "Pune" in host.inner_text("#players"), host.inner_text("#players").replace("\n", " "))

        ada.fill("#wish", "a snowman wearing sunglasses")
        ada.click("#hit")
        ben.wait_for_function("document.getElementById('status').textContent.includes('building')", timeout=10000)
        check("Ben's phone shows the AI building Ada's wish", "snowman" in ben.inner_text("#status"), ben.inner_text("#status"))
        ben.screenshot(path=OUT + "/ben-building.jpg", type="jpeg", quality=70)

        ben.wait_for_selector("#lastBox:not([hidden])", timeout=300000)
        result = ben.inner_text("#lastBox")
        check("both phones get the result of the turn", "snowman" in result, result[:90].replace("\n", " "))
        if "BURST" not in result:
            ben.wait_for_selector("#wishBox:not([hidden])", timeout=10000)
            check("the turn passes to Ben", "Your turn" in ben.inner_text("#status"))
        ben.click("#peek")
        ben.wait_for_selector("#peekBox iframe", timeout=5000)
        ben.wait_for_timeout(2500)
        host.wait_for_timeout(2500)
        ada.screenshot(path=OUT + "/ada.jpg", type="jpeg", quality=70)
        ben.screenshot(path=OUT + "/ben.jpg", type="jpeg", quality=70, full_page=True)
        host.screenshot(path=OUT + "/host.jpg", type="jpeg", quality=70)
        browser.close()
    # Close through the web server, so the server puts the Christmas tree back.
    import urllib.request
    urllib.request.urlopen(urllib.request.Request(BASE + "/api/host/close", data=b"{}", headers={"X-Burst-Host": room.host_key()}), timeout=30)
    print("phonetest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
