#!/usr/bin/env python3
"""Take pictures of the screens nobody is playing on, to look at them. Runs ON THE KEEPER.

Usage: python3 looktest.py   (pictures go to /tmp/phonetest)
"""
import os

from playwright.sync_api import sync_playwright

BASE = "http://localhost:8080"
OUT = "/tmp/phonetest"


def main():
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, path, size in (("join", "/play#ABCD", (390, 844)), ("show", "/", (1280, 800)), ("host-closed", "/host", (1280, 800))):
            page = browser.new_page(viewport={"width": size[0], "height": size[1]})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(BASE + path)
            page.wait_for_timeout(2500)
            page.screenshot(path="%s/%s.jpg" % (OUT, name), quality=80)
            wide = page.evaluate("document.documentElement.scrollWidth")
            print("%-12s %s  script errors: %d  wider than the screen: %s" % (name, "ok" if not errors and wide <= size[0] else "LOOK", len(errors), wide > size[0]))
            page.close()
        browser.close()


if __name__ == "__main__":
    main()
