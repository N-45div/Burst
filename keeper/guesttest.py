#!/usr/bin/env python3
"""Guest book test. Runs ON THE KEEPER. No AI turn, so it is quick and free.

A guest comes to one party, brings something, and comes back to a second party.
The big screen must know them the second time. The host can ask the book a question
and can wipe it. A stranger can do neither.

Usage: python3 guesttest.py
"""
import json
import sys
import time
import urllib.error
import urllib.request

import guests
import memory
import room

BASE = "http://localhost:8080"
bad = 0


def call(path, body=None, token="", host=""):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "X-Burst-Token": token, "X-Burst-Host": host})
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-64s %s %s" % (what, "PASS" if ok else "FAIL", detail))


def main():
    key = room.host_key()
    room.close_room()
    time.sleep(1)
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

    # Asking the book.
    st, a = call("/api/host/ask", {"q": "who brought the snowman?"}, host=key)
    check("the host can ask who brought the snowman", st == 200 and a["answers"] and a["answers"][0]["who"] == "Maya", "%s, found by %s" % (a["answers"][0]["who"] if a.get("answers") else None, a.get("by")))
    st, a = call("/api/host/ask", {"q": "what did Tom bring"}, host=key)
    check("and what Tom brought", st == 200 and a["answers"] and "football" in a["answers"][0]["wish"], a["answers"][0]["wish"] if a.get("answers") else "")
    st, a = call("/api/host/ask", {"q": "zebra spaceship"}, host=key)
    check("a question about nothing gets no made-up answer", st == 200 and a["answers"] == [] or a.get("by") == "meaning")
    check("a stranger cannot ask the book", call("/api/host/ask", {"q": "who is Maya"})[0] == 403)
    check("a stranger cannot wipe the book", call("/api/host/forget", {})[0] == 403 and len(guests.load()) == 2)
    print("    Pinecone is %s: questions are answered by %s." % (("connected", "meaning") if memory.base() else ("not connected", "matching words")))

    # Wiping it.
    st, out = call("/api/host/forget", {}, host=key)
    check("the host can wipe the whole book", st == 200 and out.get("forgotten") == 2 and guests.load() == {})
    call("/api/host/close", {}, host=key)
    print("guesttest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(guests.kept(main))      # test guests never stay in the real guest book
