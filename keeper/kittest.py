#!/usr/bin/env python3
"""House kit test. No AI and no Sprite needed for the first part: python3 kittest.py

Part 1 (anywhere): the words pick the right pictures and moves, a wish is never run as code,
the same wish always gives the same decoration, and each hit is bolder than the last.
Part 2 (where a browser is installed, such as the Keeper): every move really draws
something in a real Chromium, with no script error.
"""
import re
import sys

import housekit

bad = 0


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-64s %s %s" % (what, "PASS" if ok else "FAIL", detail))


def main():
    pics, move, extra = housekit.read("a snowman wearing sunglasses")
    check("a snowman wearing sunglasses: both pictures, one big thing", pics == ["\u26C4", "\U0001F60E"] and move == "giant", "%s %s" % (pics, move))
    for wish, want in (("falling snow", "fall"), ("balloons floating up", "rise"), ("a marching band", "parade"),
                       ("a dancing cat", "pile"), ("a disco ball", "spin"), ("twinkling fairy lights", "twinkle"),
                       ("fireworks", "pop"), ("a huge cake", "giant")):
        got = housekit.read(wish)
        check("%r moves as %r, with a picture" % (wish, want), got[1] == want and len(got[0]) >= 1, str(got))
    check("plural and -ing words are understood", housekit.read("puppies running")[0] == ["\U0001F436"] and housekit.read("puppies running")[1] == "parade")
    check("'everywhere' and 'giant' make it bolder, 'tiny' less", housekit.read("giant stars everywhere")[2] == 4 and housekit.read("a tiny star")[2] == -1)

    odd = housekit.wish_decoration("grandpa's old radio", {"hits": 0, "round": 1}, "Ada")
    check("a wish with no known word is still built", "<script>" in odd["html"] and "grandpa" in odd["name"] and odd["kit"]["pictures"] == 0)

    say = {w: housekit.wish_decoration(w, {"hits": 0, "round": 1})["name"] for w in housekit.IDEAS + ["grandpa's old radio"]}
    check("a name never says the same thing twice, and says how it moves when the wish does not",
          all(say[w] == w for w in ("a giant snowman", "a huge cake", "falling snow", "balloons floating up", "fireworks")) and say["a rainbow of hearts"] == "a rainbow of hearts, on parade"
          and say["grandpa's old radio"].startswith("grandpa's old radio, "), str(sorted(say.values()))[:300])

    nasty = "</div><script>alert(1)</script> '+alert(2)+' \"><img src=x onerror=alert(3)>"
    made = housekit.wish_decoration(nasty, {"hits": 2, "round": 7}, "<b>Eve</b>")
    body = made["html"]
    check("a wish is only ever shown as text, never run", body.count("<script>") == 1 and "alert" not in re.sub(r"(?s)<div style=.*", "", body)
          and "<img" not in body and "<b>" not in body and "&lt;script&gt;" in body)

    again = housekit.wish_decoration(nasty, {"hits": 2, "round": 7}, "<b>Eve</b>")
    check("the same wish in the same turn gives the same decoration", again["html"] == body)

    bolds = [housekit.wish_decoration("falling snow", {"hits": h, "round": 1})["kit"]["bold"] for h in range(8)]
    check("every hit is bolder than the one before", bolds == sorted(set(bolds)) and bolds[0] == 1, str(bolds))
    early = housekit.wish_decoration("falling snow", {"hits": 1, "round": 1})["html"]
    late = housekit.wish_decoration("falling snow", {"hits": 2, "round": 1})["html"]
    check("from the third hit on it is in front of everything", "z-index:5" not in early and "z-index:5" in late)

    longest = max(len(housekit.wish_decoration("x" * 200 + " " + idea, {"hits": 11, "round": 1}, "A" * 16)["html"]) for idea in housekit.IDEAS)
    check("a decoration is small enough to send to the Tree", longest < 6000, "%d characters" % longest)
    seen = {housekit.lone_decoration({"hits": 0, "round": 1, "events": []})["name"] for _ in range(60)}
    check("alone, the house has many ideas", len(seen) >= 12, "%d different" % len(seen))

    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        print("no browser here: the drawing part was skipped")
        return 1 if bad else 0
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)[:120]))
        for move, wish in (("fall", "falling snow"), ("rise", "balloons floating up"), ("parade", "a marching band"),
                           ("pile", "a dancing cat"), ("spin", "a disco ball"), ("twinkle", "twinkling stars"),
                           ("pop", "fireworks"), ("giant", "a snowman wearing sunglasses")):
            for hit in (1, 6, 12):
                made = housekit.wish_decoration(wish, {"hits": hit - 1, "round": 1}, "Ada")
                page.set_content("<body style='margin:0;background:#241B5C'><h1 id='sign'>Merry Christmas</h1>" + made["html"] + "</body>")
                page.wait_for_timeout(150)
                drawn = page.evaluate("document.querySelectorAll('[id^=hk] span').length")
                moving = page.evaluate("[...document.querySelectorAll('[id^=hk] span')].filter(e => getComputedStyle(e).animationName !== 'none').length")
                check("%-8s at hit %2d draws and moves" % (move, hit), made["kit"]["move"] == move and drawn > 0 and moving == drawn,
                      "%d pictures" % drawn)
        check("no decoration had a script error", not errors, "; ".join(errors[:3]))
        # Which pictures can this machine's own browser draw? (Phones use their own pictures; this is for the album photos.)
        missing = page.evaluate("""pics => { const c = document.createElement('canvas').getContext('2d'); c.font = '40px sans-serif';
            const blank = c.measureText('\\u{10FFFE}').width;
            return pics.filter(p => { const w = c.measureText(p).width; return w === blank || w === 0; }); }""",
                                sorted(set(list(housekit.PICTURES.values()) + list(housekit.PAIRS.values()))))
        print("pictures this browser cannot draw: %d %s" % (len(missing), " ".join(missing)))
        browser.close()
    print("kittest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
