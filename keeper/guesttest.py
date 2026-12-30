#!/usr/bin/env python3
"""Guest book test. Runs ON THE KEEPER. No AI turn, so it is quick and free.

A guest comes to one party, brings something, and comes back to a second party.
The big screen must know them the second time. The host can ask the book a question
and can wipe it. A stranger can do neither.

Usage: python3 guesttest.py
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

import guests
import memory
import proc
import room

BASE = "http://localhost:8080"
bad = 0


def call(path, body=None, token="", host=""):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "X-Burst-Token": token, "X-Burst-Host": host,
                                          "X-Burst-Test": str(os.getpid())})   # this test has the book set aside
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-64s %s %s" % (what, "PASS" if ok else "FAIL", detail))


def wait_for(ok, secs=90):
    """Ask again every 3 seconds, for up to secs. Pinecone needs a moment after a write or a wipe."""
    end = time.time() + secs
    while True:
        if ok():
            return True
        if time.time() > end:
            return False
        time.sleep(3)


def book_picture(key):
    """The host asks the guest book on the real screen: a picture for the public page (web.PICTURES).
    Taken only when BURST_PICTURES=1."""
    if os.environ.get("BURST_PICTURES") != "1":
        return          # the public page's pictures were checked by eye: only a run that asks for new ones replaces them
    try:
        from playwright.sync_api import sync_playwright
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "pics")
        os.makedirs(folder, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(args=["--no-sandbox"])
            page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
            page.goto(BASE + "/host#" + key)
            page.wait_for_selector("#bookBox:not([hidden])", timeout=15000)
            page.fill("#q", "who brought the snowman?")
            page.click("#askBook")
            page.wait_for_function("document.getElementById('answers').textContent.includes('meaning (Pinecone)')", timeout=30000)
            page.locator("#bookBox").screenshot(path=os.path.join(folder, "book-meaning.tmp.jpg"), type="jpeg", quality=82)
            os.replace(os.path.join(folder, "book-meaning.tmp.jpg"), os.path.join(folder, "book-meaning.jpg"))
            browser.close()
    except Exception as e:
        print("   (no picture of the guest book: %s)" % repr(e)[:100])


def main():
    key = room.host_key()
    room.close_room()
    time.sleep(1)
    if memory.base():
        # Pinecone empties a shelf in the background, and lately it takes more than 6 minutes. So the last run's
        # wipe is checked here, at the start of this one, long after it was asked for.
        # Only this test's own guests count: the test that ran just before (the room test, say) has its own test
        # guests on the same shelf, and their wipe was asked for only a moment ago.
        ours = lambda: [m for m in memory.moments("snowman sunglasses toy train football", 10, memory.TEST_PEOPLE)
                        if m.get("who") in ("Maya", "Tom")]
        left = ours()
        check("the last run's wipe has emptied Pinecone's copy of the test guests", not left, "%d moments left" % len(left))
    guests.forget_all()

    # The first party.
    code = call("/api/host/open", {"sign": "", "picture": "tree"}, host=key)[1]["code"]
    st, maya = call("/api/join", {"code": code, "name": "Maya", "city": "Pune", "who": "<b>granddaughter</b> of Rose & more words here"})
    v = call("/api/host/room", host=key)[1]
    w = v.get("welcome") or {}
    me = next((p for p in v["players"] if p["name"] == "Maya"), {})
    check("a new guest gets a first-time welcome on the big screen", st == 200 and w.get("name") == "Maya" and w.get("back") is False, json.dumps(w)[:90])
    check("what she says she is is kept short and has no code in it", "<" not in me.get("who", "<") and len(me.get("who", "")) <= guests.WHO_CHARS, repr(me.get("who")))
    check("a phone never sees another guest's welcome card", "welcome" not in call("/api/room", token=maya["token"])[1])
    guests.brought("Maya", me.get("who", ""), "Pune", "Merry Christmas", "a snowman wearing sunglasses", "Cool Snowman in Shades", True)
    guests.brought("Maya", me.get("who", ""), "Pune", "Merry Christmas", "a toy train going round the tree", "Little Red Train", False)
    call("/api/join", {"code": code, "name": "Tom", "who": "neighbour's boy"})
    guests.brought("Tom", "neighbour's boy", "", "Merry Christmas", "a football that bounces", "Bouncing Football", True)
    call("/api/host/close", {}, host=key)

    # A second party, on a later day: pretend the first one was a week ago.
    book = guests.load()
    for g in book.values():
        for row in g["visits"] + g["brought"]:
            row["day"] = "2026-12-20"
    guests.save(book)
    code = call("/api/host/open", {"sign": "", "picture": "tree"}, host=key)[1]["code"]
    call("/api/join", {"code": code, "name": "maya"})                 # no city, no "who", and a small letter
    v = call("/api/host/room", host=key)[1]
    w = v.get("welcome") or {}
    me = next((p for p in v["players"] if p["name"].lower() == "maya"), {})
    check("the second time, the screen says she is back", w.get("back") is True and w.get("last_day") == "20 Dec 2026", json.dumps(w)[:140])
    check("and what she brought last time", "train" in (w.get("last_wish") or ""), w.get("last_wish", ""))
    check("the book fills in who she is and her city without being told", me.get("who", "").startswith("b") or "granddaughter" in me.get("who", ""), "%s / %s" % (me.get("who"), me.get("city")))
    check("her city is on the map again", me.get("city") == "Pune")

    if memory.base():
        # Pinecone takes up to a minute before new moments can be found.
        on_shelf = lambda: {m["who"] for m in memory.moments("snowman sunglasses toy train football", 10, memory.TEST_PEOPLE)}
        check("Pinecone has the test guests, on the test shelf", wait_for(lambda: on_shelf() >= {"Maya", "Tom"}), sorted(on_shelf()))
        # Only the test's own exact moments are looked for on the real shelf, so a real guest who is also
        # called Maya is no false alarm, and no real guest's name is ever printed here.
        ours = {("Maya", "a snowman wearing sunglasses", "Cool Snowman in Shades"),
                ("Maya", "a toy train going round the tree", "Little Red Train"),
                ("Tom", "a football that bounces", "Bouncing Football")}
        real = {m["who"] for m in memory.search("snowman sunglasses toy train football", memory.PEOPLE, memory.MOMENT_FIELDS, "who", 10)
                if (m.get("who"), m.get("wish"), m.get("built")) in ours}
        check("and not on the real guests' shelf", not real, sorted(real))
    # Tried with a pretend Pinecone, so nothing is sent anywhere and a broken rule cannot pass by luck.
    sent, was = [], (memory.base, memory.call)
    memory.base, memory.call = (lambda: "http://pretend"), (lambda *a, **k: sent.append(a) or (200, {}))
    try:
        guest_turn = {"kind": "hit", "name": "Cool Snowman", "player": "Maya", "wish": "a snowman", "round": 1, "hit": 1,
                      "t": "2026-12-29T00:00:00Z", "ok": True}
        lone_turn = dict(guest_turn, player="", name="Lone Star")
        none_sent = memory.remember([guest_turn]) == 0 and not sent
        lone_sent = memory.remember([lone_turn]) == 1 and len(sent) == 1
    finally:
        memory.base, memory.call = was
    check("a party guest's turn never goes on the shared decorations shelf", none_sent and lone_sent, "%d sent" % len(sent))

    # Asking the book.
    st, a = call("/api/host/ask", {"q": "who brought the snowman?"}, host=key)
    check("the host can ask who brought the snowman", st == 200 and a["answers"] and a["answers"][0]["who"] == "Maya", "%s, found by %s" % (a["answers"][0]["who"] if a.get("answers") else None, a.get("by")))
    if memory.base():
        check("with Pinecone, that answer comes by meaning (it is still in the book)", a.get("by") == "meaning", a.get("by"))
        book_picture(key)
    st, a = call("/api/host/ask", {"q": "what did Tom bring"}, host=key)
    check("and what Tom brought", st == 200 and a["answers"] and "football" in a["answers"][0]["wish"], a["answers"][0]["wish"] if a.get("answers") else "")
    st, a = call("/api/host/ask", {"q": "zebra spaceship"}, host=key)
    check("a question about nothing gets no made-up answer", st == 200 and a["answers"] == [] or a.get("by") == "meaning")
    check("a stranger cannot ask the book", call("/api/host/ask", {"q": "who is Maya"})[0] == 403)
    check("a stranger cannot wipe the book", call("/api/host/forget", {})[0] == 403 and len(guests.load()) == 2)
    print("    Pinecone is %s: questions are answered by %s." % (("connected", "meaning") if memory.base() else ("not connected", "matching words")))

    # Wiping it. While the room is open, the guests are in the middle of their turns: the party ends first.
    st, out = call("/api/host/forget", {}, host=key)
    check("while a room is open, the wipe waits for the party to end", st == 409 and len(guests.load()) == 2, out.get("error", ""))
    call("/api/host/close", {}, host=key)
    st, out = call("/api/host/forget", {}, host=key)
    check("the host can wipe the whole book", st == 200 and out.get("forgotten") == 2 and guests.load() == {})
    st, a = call("/api/host/ask", {"q": "who brought the snowman?"}, host=key)
    check("at once, before Pinecone has finished its wipe, nobody is an answer", st == 200 and a["answers"] == [], json.dumps(a)[:120])
    if memory.base():
        # Pinecone wipes in the background: once it took more than a minute, on Tue 29 Dec 181 s, and on Wed 30 Dec
        # just over 6 minutes, three runs in a row. The answers above were already empty at once, because only
        # moments still in the book count. Pinecone must take the wipe now; that its copy is empty is checked at
        # the start of the next run.
        check("Pinecone takes the wipe of its copy", out.get("memory") == "wiped", out.get("memory"))
        began = time.time()
        if wait_for(lambda: not memory.moments("snowman sunglasses toy train football", 10, memory.TEST_PEOPLE), 90):
            print("    Pinecone's copy was empty after %d s." % (time.time() - began))
        else:
            print("    Pinecone is still emptying its copy after %d s: the next run checks it." % (time.time() - began))
        st, a = call("/api/host/ask", {"q": "who brought the snowman?"}, host=key)
        check("after the wipe, nobody is an answer", st == 200 and a["answers"] == [], json.dumps(a)[:120])
    r = room.load() or {}
    check("the closed room forgets its players too", not r.get("players") and not r.get("welcome") and not r.get("last"))
    wipe_the_hit_list()
    ask_by_words()
    wipe_while_saving()
    a_killed_test()
    print("guesttest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


def wipe_while_saving():
    """The host wipes while a guest's moment is still on its way to Pinecone. Tried with a pretend Pinecone."""
    was = memory.remember_moment, memory.wipe
    owed = []
    memory.wipe = lambda space, timeout=30: owed.append(space) or True
    try:
        for wiped_meanwhile in (True, False):
            guests.save({"ada": {"name": "Ada", "who": "", "city": "", "visits": [], "brought": []}})
            memory.remember_moment = lambda m, space: (guests.forget_all() if wiped_meanwhile else 0, 1)[1]
            guests.brought("Ada", "", "", "Merry Christmas", "a star on top", "Top Star", True)
    finally:
        memory.remember_moment, memory.wipe = was
        guests.forget_all()
    check("a moment that lands just after the host's wipe is wiped again (and only then)", owed == [guests.shelf()], owed)
    check("and in a test that is the test shelf, never the real one", memory.PEOPLE not in owed)


def ask_by_words():
    """The plain word search, on a book written here. (The real book is set aside while this test runs.)"""
    def book(rows):
        b = {}
        for name, who, party, day, wish in rows:
            g = b.setdefault(name.lower(), {"name": name, "who": who, "city": "", "visits": [], "brought": []})
            if {"day": day, "party": party} not in g["visits"]:
                g["visits"].append({"day": day, "party": party})
            if wish:
                g["brought"].append({"day": day, "party": party, "wish": wish, "built": "", "held": True})
        guests.save(b)

    def who(q):
        return [r["who"] for r in guests.by_words(q)]

    book([("Rose", "aunt", "Merry Christmas", "2026-12-25", "a football"), ("Dev", "", "Merry Christmas", "2026-12-25", "a red rose"),
          ("Tom", "", "Merry Christmas", "2026-12-25", "a christmas pudding"), ("Maya", "", "Merry Christmas", "2026-12-25", "")])
    check("a word that is a guest and also a gift finds both", set(who("who brought a rose?")) == {"Rose", "Dev"}, who("who brought a rose?"))
    check("'who came at Christmas?' names everyone who was there", set(who("who came at Christmas?")) == {"Rose", "Dev", "Tom", "Maya"})
    check("a question about Tom is still only about Tom", who("what did Tom bring?") == ["Tom"])
    book([("Maya", "", "Happy Birthday Maya", "2026-12-28", "a kite"), ("Tom", "", "Happy Birthday Maya", "2026-12-28", "a drum"),
          ("Rose", "", "Happy Birthday Maya", "2026-12-28", "a birthday cake"), ("Dev", "", "Happy Birthday Maya", "2026-12-28", "")])
    check("'who came to Maya's birthday?' names all four", set(who("who came to Maya's birthday?")) == {"Maya", "Tom", "Rose", "Dev"})
    check("'what did Maya bring?' is about Maya, also at her own party", who("what did Maya bring?") == ["Maya"], who("what did Maya bring?"))
    guests.forget_all()


def a_killed_test():
    """A test that was killed leaves the real book set aside. Tried in a folder of its own."""
    real = (guests.FILE, guests.SPARE, guests.OWNER)
    one = lambda name: json.dumps({"guests": {name.lower(): {"name": name, "who": "", "city": "", "visits": [], "brought": []}}})
    with tempfile.TemporaryDirectory() as d:
        guests.FILE = d + "/guests.json"
        guests.SPARE, guests.OWNER = guests.FILE + ".real", guests.FILE + ".real.pid"
        try:
            alive = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
            time.sleep(0.2)
            open(guests.OWNER, "w").write("%d %s" % (alive.pid, proc.started(alive.pid)))
            open(guests.SPARE, "w").write(one("Grandma"))          # the real book, set aside
            open(guests.FILE, "w").write(one("Testguest"))         # the test's own copy
            old = time.time() - 7200
            os.utime(guests.SPARE, (old, old))                     # a test paused for two hours
            guests.heal()
            check("while a test runs (even paused for hours), nobody takes the real book back",
                  guests.testing() and list(guests.load()) == ["testguest"])
            # A real guest's gift on its way to Pinecone when a test set the real book aside: it is looked
            # for in the real book, never in the test's copy, so a test's own wipe never wipes the real shelf.
            gift = {"day": "2026-12-24", "party": "Merry Christmas", "wish": "a red scarf"}
            book = json.loads(one("Grandma"))
            book["guests"]["grandma"]["brought"].append(dict(gift, built="Red Scarf", held=True))
            open(guests.SPARE, "w").write(json.dumps(book))
            os.utime(guests.SPARE, (old, old))
            check("a real gift is looked for in the real book while a test runs",
                  guests.still_in_book("Grandma", gift, memory.PEOPLE) and not guests.still_in_book("Grandma", gift, memory.TEST_PEOPLE))
            open(guests.OWNER, "w").write("%d 1" % alive.pid)
            check("the same number with another start time is another program: that test is dead", not guests.testing())
            open(guests.OWNER, "w").write("%d %s" % (alive.pid, proc.started(alive.pid)))
            alive.kill()
            alive.wait()
            check("a killed test is seen as dead", not guests.testing())
            count = guests.forget_all()
            check("the wipe after a killed test wipes the real book, not the test's copy",
                  count == 1 and guests.load() == {} and not os.path.exists(guests.SPARE), "forgot %d" % count)
        finally:
            guests.FILE, guests.SPARE, guests.OWNER = real


def wipe_the_hit_list():
    """The wipe also takes the guests out of the public hit list. Tried on a copy, so the real list is untouched."""
    import tempfile
    import turn
    real = (turn.DATA, turn.STATE, turn.SHOTS, turn.KEEPS)
    with tempfile.TemporaryDirectory() as d:
        turn.DATA, turn.STATE, turn.SHOTS, turn.KEEPS = d, d + "/state.json", d + "/shots", d + "/keeps"
        try:
            os.makedirs(turn.SHOTS)
            os.makedirs(turn.KEEPS)
            for f in ("shots/r007-h002.jpg", "shots/r008-h001.jpg", "keeps/r007.html", "keeps/r008.html"):
                open(os.path.join(d, f), "w").write("x")
            plain = {"reason": "", "metrics": {}}
            turn.save_state({"round": 9, "hits": 0, "record": 2, "bursts": 2, "total_hits": 3, "events": [
                dict(plain, t="t1", round=7, hit=1, name="Cool Snowman", by="glm", ok=True, shot="r007-h001.jpg", player="Maya",
                     wish="a snowman", city="Pune"),
                dict(plain, t="t2", round=7, hit=2, name="Red Train", by="glm", ok=False, shot="r007-h002.jpg", player="Maya",
                     wish="a toy train", city="Pune", keep="r007"),
                dict(plain, t="t3", round=8, hit=1, name="fireworks, popping", by="the house", ok=False, shot="r008-h001.jpg",
                     player="A visitor", wish="fireworks", keep="r008")]})
            turn.forget_people()
            s = turn.load_state()
            text = json.dumps(s)
            check("the wipe takes names, wishes and cities out of the hit list",
                  not any(w in text for w in ("Maya", "snowman", "Snowman", "toy train", "Red Train", "Pune")), text[:0])
            check("the wipe deletes a party's photo and its kept page",
                  not os.path.exists(d + "/shots/r007-h002.jpg") and not os.path.exists(d + "/keeps/r007.html") and "keep" not in s["events"][1])
            check("a visitor's burst keeps its photo and its page",
                  os.path.exists(d + "/shots/r008-h001.jpg") and os.path.exists(d + "/keeps/r008.html") and s["events"][2].get("keep") == "r008")
            check("the score is not touched by the wipe", (s["round"], s["bursts"], s["record"], len(s["events"])) == (9, 2, 2, 3))

            # A plain party ended in the middle of a round, and a visitor hit the same page afterwards.
            rewinds = []
            turn.rewind = lambda state: rewinds.append(1) or (True, 0.1, 1)
            turn.party_is_on = lambda: False
            for f in ("shots/r012-h001.jpg", "shots/r012-h002.jpg", "shots/dress.jpg", "shots/r003-h001.jpg", "keeps/r003.html"):
                open(os.path.join(d, f), "w").write("x")
            turn.save_state({"round": 12, "hits": 2, "record": 2, "bursts": 2, "total_hits": 5, "base_checkpoint": "base-1", "events": [
                dict(plain, t="t1", round=12, hit=1, name="Cool Snowman", by="glm", ok=True, shot="r012-h001.jpg", player="Maya", wish="a snowman"),
                dict(plain, t="t2", round=12, hit=2, name="fireworks, popping", by="the house", ok=True, shot="r012-h002.jpg",
                     player="A visitor", wish="fireworks")]})
            turn.forget_people()
            s = turn.load_state()
            check("a later hit on a party's page loses its photo too",
                  not os.path.exists(d + "/shots/r012-h002.jpg") and s["events"][1]["shot"] == "" and s["events"][1].get("wiped") is True)
            check("the photo of a party's own sign and files nobody can place go too",
                  not any(os.path.exists(d + f) for f in ("/shots/dress.jpg", "/shots/r003-h001.jpg", "/keeps/r003.html")))
            check("a party's page still on the Tree is taken down, and not kept",
                  rewinds == [1] and (s["round"], s["hits"]) == (13, 0) and not os.path.exists(d + "/keeps/r012.html"), "round %s" % s["round"])

            # The wipe is pressed while the party is still on: the page stays for the party, but is never kept.
            turn.party_is_on = lambda: True
            turn.save_state({"round": 20, "hits": 1, "record": 2, "bursts": 2, "total_hits": 6, "base_checkpoint": "base-1", "events": [
                dict(plain, t="t1", round=20, hit=1, name="Cool Snowman", by="glm", ok=True, shot="", player="Maya", wish="a snowman")]})
            turn.forget_people()
            s = turn.load_state()
            check("a wipe in the middle of a party leaves the party its page", rewinds == [1] and (s["round"], s["hits"]) == (20, 1))
            check("but that round's page is never kept", turn.keep_page(s, "<html>the party's page</html>") == "" and not os.path.exists(d + "/keeps/r020.html"))
            open(d + "/shots/r020-h002.jpg", "w").write("x")
            s["events"].append(dict(plain, t="t2", round=20, hit=2, name="stars", by="the house", ok=True, shot="r020-h002.jpg",
                                    player="A visitor", wish="stars everywhere"))
            s["hits"] = 2
            turn.save_state(s)
            turn.party_is_on = lambda: False
            turn.forget_people()
            s = turn.load_state()
            check("a second wipe still knows the round was a party's",
                  not os.path.exists(d + "/shots/r020-h002.jpg") and rewinds == [1, 1] and s["round"] == 21)
        finally:
            turn.DATA, turn.STATE, turn.SHOTS, turn.KEEPS = real


if __name__ == "__main__":
    sys.exit(guests.kept(main))      # test guests never stay in the real guest book
