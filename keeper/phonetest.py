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
        broken = []
        for who, page in (("host", host), ("ada", ada), ("ben", ben)):
            page.on("pageerror", lambda e, who=who: broken.append("%s: %s" % (who, str(e)[:120])))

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

        link = host.get_attribute("#qr", "data-link")
        check("the host screen shows a QR code for the invite link", link == BASE + "/play#" + code and host.locator("#qr svg path").count() == 1, link)
        host.screenshot(path=OUT + "/host-qr.png")

        for page, name, city in ((ada, "Ada", "pune"), (ben, "Ben", "Thrissur")):
            if page is ben:      # Ben scans the code: the link fills in the room code for him
                page.goto(link)
                check("the invite link fills in the room code", page.input_value("#code") == code, page.input_value("#code"))
            else:                # Ada types the code
                page.goto(BASE + "/play")
                page.fill("#code", code)
            page.fill("#name", name)
            page.fill("#who", "granddaughter" if name == "Ada" else "")
            page.fill("#city", city)
            page.click("#join")
            page.wait_for_selector("#game:not([hidden])", timeout=8000)
        ada.wait_for_selector("#wishBox:not([hidden])", timeout=8000)
        check("Ada's phone says it is her turn", "Your turn" in ada.inner_text("#status"), ada.inner_text("#status"))
        check("the phone shows what the party celebrates", "Happy Birthday Maya" in ada.inner_text("#sub"), ada.inner_text("#sub"))
        ben.wait_for_function("document.getElementById('status').textContent.includes('Ada')", timeout=8000)
        check("Ben's phone says Ada is choosing, with no wish box", ben.is_hidden("#wishBox"), ben.inner_text("#status"))
        host.wait_for_function("document.getElementById('players').textContent.includes('Ben')", timeout=8000)
        check("the host screen lists both players, and who Ada is", "Ada" in host.inner_text("#players") and "granddaughter" in host.inner_text("#players").lower())
        check("the big screen greets the guest who just came in", host.is_visible("#hello") and "Ben" in host.inner_text("#hello"), host.inner_text("#hello")[:60])
        # Pune is in the built-in list. Thrissur is not: the AI is asked where it is, if the AI can be asked.
        lights = 0
        for _ in range(45):
            lights = host.locator("#map .light").count()
            if lights == 2 or (lights == 1 and room.ai_resting()):
                break
            host.wait_for_timeout(1000)
        shown = host.inner_text("#players").replace("\n", " ")
        if lights == 2:
            check("the host map has a light for each player's city", "Pune" in shown, shown)
        else:
            check("the AI is resting: Pune has its light, Thrissur keeps its name", lights == 1 and "Pune" in shown and "Thrissur" in shown, shown)

        ada.fill("#wish", "a snowman wearing sunglasses")
        ada.click("#hit")
        ben.wait_for_function("document.getElementById('status').textContent.includes('building')", timeout=10000)
        check("Ben's phone shows Ada's wish being built", "snowman" in ben.inner_text("#status"), ben.inner_text("#status"))
        ben.screenshot(path=OUT + "/ben-building.jpg", type="jpeg", quality=70)

        ben.wait_for_selector("#lastBox:not([hidden])", timeout=300000)
        result = ben.inner_text("#lastBox")
        check("both phones get the result of the turn", "snowman" in result, result[:90].replace("\n", " "))
        if room.ai_resting():
            check("the phone says the house built it, because the AI is resting", "The house built" in result and "AI is resting" in result)
        if "BURST" not in result:
            ben.wait_for_selector("#wishBox:not([hidden])", timeout=10000)
            check("the turn passes to Ben", "Your turn" in ben.inner_text("#status"))
        kind = "burst" if "BURST" in result else "hit"
        for page in (host, ada, ben):      # each screen asks the server every 2 s, so give each one its moment
            try:
                page.wait_for_function("soundLog.includes('%s')" % kind, timeout=8000)    # the host may already hold a greeting knock
            except Exception:
                pass
        heard = {"host": host.evaluate("soundLog"), "ada": ada.evaluate("soundLog"), "ben": ben.evaluate("soundLog")}
        check("each screen asks for the right sound when the result comes", all(kind in v for v in heard.values()), str(heard))
        if kind == "hit":
            check("Ben's phone knocks when it is his turn, Ada's does not", "turn" in heard["ben"] and "turn" not in heard["ada"])
        check("the phones can make sound after one tap", ben.evaluate("audio && audio.state") == "running", str(ben.evaluate("audio && audio.state")))
        import guests
        gifts = [b["wish"] for b in guests.load().get("ada", {}).get("brought", [])]
        check("the guest book wrote down what Ada brought", any("snowman" in g for g in gifts), str(gifts))
        host.fill("#q", "who brought the snowman?")
        host.click("#askBook")
        host.wait_for_function("/found by|no words matched/i.test(document.getElementById('answers').textContent)", timeout=15000)
        check("the host asks the guest book and gets Ada", "Ada" in host.inner_text("#answers"), host.inner_text("#answers")[:80].replace("\n", " "))
        ben.wait_for_selector("#peekBox iframe", timeout=8000)       # the live page is open from the start
        check("the live page is on the phone without a tap", ben.locator("#peekBox iframe").count() == 1)
        ben.locator("#peekBox").scroll_into_view_if_needed()      # a browser does not draw a frame nobody has scrolled to
        ben.wait_for_timeout(2500)
        host.wait_for_timeout(2500)
        ada.screenshot(path=OUT + "/ada.jpg", type="jpeg", quality=70)
        ben.screenshot(path=OUT + "/ben.jpg", type="jpeg", quality=70, full_page=True)
        host.screenshot(path=OUT + "/host.jpg", type="jpeg", quality=70)
        check("no page had a script error", not broken, "; ".join(broken))
        browser.close()
    # Close through the web server, so the server puts the Christmas tree back.
    import urllib.request
    urllib.request.urlopen(urllib.request.Request(BASE + "/api/host/close", data=b"{}", headers={"X-Burst-Host": room.host_key(), "Content-Type": "application/json"}), timeout=30)
    print("phonetest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    import guests
    sys.exit(guests.kept(main))      # test guests never stay in the real guest book
