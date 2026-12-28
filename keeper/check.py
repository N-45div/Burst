#!/usr/bin/env python3
"""The check. A plain script, no AI. Four rules decide whether the piñata bursts.

1. The page loads.
2. It is fast enough.
3. The "Merry Christmas" sign can still be read.
4. It is made of its own things: it asks for nothing from any other address.

Usage: python3 check.py URL [screenshot.jpg]
Prints one line of JSON.
"""
import io
import json
import sys
import time
from urllib.parse import urlsplit

from PIL import Image

from playwright.sync_api import sync_playwright

LIMITS = {
    "load_ms": 3000,      # the page must finish loading within this
    "min_fps": 20,        # and still draw at least this many frames a second
    "sign_text": "Merry Christmas",
    "sign_seen": 0.7,     # this share of the sign's letters must really show on screen
}

FPS_JS = """() => new Promise(done => {
  let frames = 0; const start = performance.now();
  function tick() { frames++; if (performance.now() - start < 2000) requestAnimationFrame(tick);
                    else done(Math.round(frames / ((performance.now() - start) / 1000))); }
  requestAnimationFrame(tick);
})"""

SIGN_JS = """() => {
  const s = document.getElementById('sign');
  if (!s) return {found: false};
  const r = s.getBoundingClientRect(); const cs = getComputedStyle(s);
  const inView = r.width >= 120 && r.height >= 20 && r.left >= 0 && r.top >= 0 &&
                 r.right <= innerWidth && r.bottom <= innerHeight;
  const visible = cs.visibility !== 'hidden' && cs.display !== 'none' && parseFloat(cs.opacity) >= 0.6;
  return {found: true, text: (s.textContent || '').trim(), inView, visible,
          box: {x: Math.max(0, r.left), y: Math.max(0, r.top), width: r.width, height: r.height}};
}"""

# To see whether the letters really show, paint them one loud colour and count pixels.
PAINT_CSS = "#sign{color:#ff00ff!important;-webkit-text-fill-color:#ff00ff!important;text-shadow:none!important}"
ALONE_CSS = "body *:not(#sign){visibility:hidden!important}"


def loud_pixels(png):
    img = Image.open(io.BytesIO(png)).convert("RGB")
    return sum(1 for r, g, b in img.getdata() if r > 200 and g < 90 and b > 200)


def sign_seen(page, box):
    """The share of the sign's letter pixels that show on screen. 1.0 is all of them, 0 is none.

    It looks at real pixels, so a cover counts even when clicks pass through it.
    """
    paint = page.add_style_tag(content=PAINT_CSS)
    shown = []
    for _ in range(3):                      # three looks, because decorations move
        shown.append(loud_pixels(page.screenshot(clip=box, type="png", timeout=10000)))
        page.wait_for_timeout(350)
    alone_tag = page.add_style_tag(content=ALONE_CSS)
    alone = loud_pixels(page.screenshot(clip=box, type="png", timeout=10000))
    alone_tag.evaluate("e => e.remove()")
    paint.evaluate("e => e.remove()")
    if alone < 200:                         # the sign has almost no letters left to see
        return 0.0
    return round(min(1.0, (sum(shown) / len(shown)) / alone), 2)


def place(u):
    """Where an address points: scheme, host and port, the way a browser writes them."""
    try:
        port = u.port or {"http": 80, "https": 443}.get(u.scheme)
    except ValueError:                       # a port that is not a number points nowhere
        port = -1
    return (u.scheme, u.hostname or "", port)


def check(url, shot=None):
    m = {}
    failed = []
    with sync_playwright() as p:
        # The page under test is written by an AI. This browser runs on the Keeper, so the page may
        # talk to the Tree and to nothing else: every other address is refused, by name and by request.
        home = urlsplit(url)
        tree = place(home)
        browser = p.chromium.launch(args=["--no-sandbox",
                                          "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE " + (home.hostname or "localhost")])
        context = browser.new_context(viewport={"width": 1280, "height": 720})

        def only_the_tree(route):
            u = urlsplit(route.request.url)
            if u.scheme in ("data", "blob", "about") or place(u) == tree:
                route.continue_()
            else:
                refused.append(route.request.url[:120])
                route.abort()

        def a_hop(request):
            # A redirect sent by the Tree's own server is not shown to only_the_tree. The name rule above
            # still refuses it. Count it here, so it bursts like any other try.
            if request.redirected_from and place(urlsplit(request.url)) != tree:
                refused.append(request.url[:120])

        def a_socket(ws):
            if (urlsplit(ws.url).hostname or "") != tree[1]:
                refused.append(ws.url[:120])

        refused = []
        context.route("**/*", only_the_tree)
        page = context.new_page()
        page.on("request", a_hop)
        page.on("websocket", a_socket)
        js_errors = []
        page.on("pageerror", lambda e: js_errors.append(str(e)[:160]))

        # Rule 1: it loads
        start = time.time()
        try:
            resp = page.goto(url, wait_until="load", timeout=15000)
            m["status"] = resp.status if resp else 0
        except Exception as e:
            m["status"] = 0
            m["load_error"] = str(e)[:160]
        m["load_ms"] = int((time.time() - start) * 1000)
        if m["status"] != 200:
            failed.append("loads")

        if "loads" not in failed:
            # Rule 2: it is fast enough
            if m["load_ms"] > LIMITS["load_ms"]:
                failed.append("fast")
            try:
                m["fps"] = page.evaluate(FPS_JS)
            except Exception as e:
                m["fps"] = 0
                m["fps_error"] = str(e)[:160]
            if m["fps"] < LIMITS["min_fps"] and "fast" not in failed:
                failed.append("fast")

            # Rule 3: the sign can be read
            try:
                sign = page.evaluate(SIGN_JS)
            except Exception as e:
                sign = {"found": False, "error": str(e)[:160]}
            readable = (sign.get("found") and LIMITS["sign_text"] in sign.get("text", "")
                        and sign.get("inView") and sign.get("visible"))
            if readable:
                try:
                    sign["seen"] = sign_seen(page, sign["box"])
                except Exception as e:
                    # The page is so busy that the browser cannot even take a picture of it.
                    sign["seen_error"] = str(e)[:160]
                    m["frozen"] = True
                    if "fast" not in failed:
                        failed.append("fast")
                else:
                    readable = sign["seen"] >= LIMITS["sign_seen"]
            m["sign"] = sign
            if not readable and not m.get("frozen"):
                failed.append("sign")

        m["js_errors"] = len(js_errors)
        if refused:
            # Rule 4: the page is made of its own things. Viewers' browsers refuse nothing, so a page that
            # asks another address for a picture, a script or a new page is not the page this check saw.
            m["refused"] = len(refused)          # how many times the page tried to reach another address
            failed.append("outside")
        at = urlsplit(page.url)
        still_home = place(at) == tree
        if at.scheme in ("http", "https") and not still_home:
            m["left"] = True                     # the page went somewhere else. A page that never loaded did not.
        if shot and still_home:                  # no photo of anything that is not the Tree's page
            try:
                page.screenshot(path=shot, type="jpeg", quality=70, timeout=10000)
            except Exception:
                pass
        browser.close()

    words = {"loads": "the page did not load", "fast": "the page got too slow",
             "sign": "the sign could not be read", "outside": "the page reached for another address"}
    return {"ok": not failed, "failed": failed,
            "reason": ", ".join(words[f] for f in failed), "metrics": m, "limits": LIMITS}


if __name__ == "__main__":
    if len(sys.argv) > 3 and sys.argv[3]:
        LIMITS["sign_text"] = sys.argv[3]      # a party chose its own sign
    result = check(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
    print(json.dumps(result))
