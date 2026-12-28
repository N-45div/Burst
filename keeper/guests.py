#!/usr/bin/env python3
"""The guest book. Runs ON THE KEEPER.

It remembers who came to the parties and what each one brought, so the big screen can say
"Maya is back. Last time she brought a snowman with sunglasses."

It is made for a person who does not always remember who came last time: a grandparent,
and the grandchildren and neighbours' children who visit. The screen does the remembering,
out loud and kindly, so nobody has to be asked "do you know who I am?".

What it asks for: a first name, what the guest says they are ("granddaughter", "neighbour"),
a city, and what they asked for. Nothing else. It never asks for a family name, an address, a photo
or anything about anyone's health. It keeps the first word of the name and a town it could find,
but it cannot check everything people type. The host can wipe all of it with one button.

Exact facts (who came, when) come from this file. Questions by meaning ("who brought
something cold?") go to Pinecone when it is connected; without it, the search is by words.
"""
import json
import os
import re
import threading
import time

import memory

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "data", "guests.json")
SPARE = FILE + ".real"        # where the real book waits while a test runs
MAX_GUESTS = 300
MAX_VISITS = 30
MAX_BROUGHT = 20
WHO_CHARS = 24
LOCK = threading.RLock()
SMALL_WORDS = set("a an the who what when where did do does is was were it he she they them her his their "
                  "brought bring sent send made make came come to of for from in on at with and or last time us me".split())


def load():
    try:
        return json.load(open(FILE, encoding="utf-8"))["guests"]
    except Exception:
        return {}


def save(book):
    if len(book) > MAX_GUESTS:       # keep the ones who came most recently
        keep = sorted(book, key=lambda k: book[k]["visits"][-1]["day"] if book[k]["visits"] else "")[-MAX_GUESTS:]
        book = {k: book[k] for k in keep}
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"guests": book}, f, indent=1)
    os.replace(tmp, FILE)


def key(name):
    return " ".join((name or "").lower().split())


def clean_who(who):
    """What a guest says they are. Short, plain, and never code."""
    who = " ".join("".join(c for c in (who or "") if c.isprintable() and c not in "<>&\"'`").split())
    return who[:WHO_CHARS]


def nice_day(day):
    """2026-12-28 -> 28 Dec 2026"""
    try:
        return time.strftime("%d %b %Y", time.strptime(day, "%Y-%m-%d")).lstrip("0")
    except Exception:
        return day


def came(name, who, city, party, day=None):
    """A guest walks in. Write it down, and say what the book already knew about them.

    `day` is the party's own day (the host's date when the room opened), so one party is one day.
    Returns what the big screen needs for its welcome card.
    """
    today = day or time.strftime("%Y-%m-%d", time.gmtime())
    if city and city.islower():
        city = city.title()
    with LOCK:
        book = load()
        g = book.get(key(name)) or {"name": name, "who": "", "city": "", "visits": [], "brought": []}
        earlier = [v for v in g["visits"] if (v["day"], v["party"]) != (today, party)]
        gifts = [b for b in g["brought"] if (b["day"], b["party"]) != (today, party)]
        if who:
            g["who"] = who
        if city:
            g["city"] = city
        if len(earlier) == len(g["visits"]):                  # not already written down for this party
            g["visits"] = (g["visits"] + [{"day": today, "party": party}])[-MAX_VISITS:]
        book[key(name)] = g
        save(book)
    card = {"name": name, "who": g["who"], "city": g["city"], "back": bool(earlier), "visits": len(earlier)}
    if earlier:
        last = earlier[-1]
        card["last_day"] = nice_day(last["day"])
        card["last_party"] = last["party"]
        # Only a gift from that same visit: the card never joins one day to another day's gift.
        same = [b for b in gifts if (b["day"], b["party"]) == (last["day"], last["party"])]
        if same:
            card["last_wish"] = same[-1]["wish"]
    return card


def set_city(name, city):
    """The town a guest comes from, written only after it was found to be a real place."""
    with LOCK:
        book = load()
        g = book.get(key(name))
        if g and city:
            g["city"] = city
            save(book)


def brought(name, who, city, party, wish, built, held, day=None):
    """A guest's wish was built. Write it down here, and in Pinecone when it is connected."""
    today = day or time.strftime("%Y-%m-%d", time.gmtime())
    with LOCK:
        book = load()
        g = book.get(key(name))
        if not g:
            return
        g["brought"] = (g["brought"] + [{"day": today, "party": party, "wish": wish[:200], "built": (built or "")[:120],
                                         "held": bool(held)}])[-MAX_BROUGHT:]
        save(book)
    memory.remember_moment({"who": g["name"], "relation": g["who"] or who, "city": g["city"] or city, "party": party,
                            "day": today, "wish": wish, "built": built or "", "held": bool(held)})


def rows():
    """Every remembered moment, newest first, as flat rows."""
    out = []
    for g in load().values():
        for b in g["brought"]:
            out.append({"who": g["name"], "relation": g["who"], "city": g["city"], "party": b["party"],
                        "day": b["day"], "wish": b["wish"], "built": b.get("built", ""), "held": b.get("held", True)})
        for v in g["visits"]:          # a guest who came and brought nothing is remembered too
            if not any((b["day"], b["party"]) == (v["day"], v["party"]) for b in g["brought"]):
                out.append({"who": g["name"], "relation": g["who"], "city": g["city"], "party": v["party"],
                            "day": v["day"], "wish": "", "built": "", "held": True})
    return sorted(out, key=lambda r: r["day"], reverse=True)


def by_words(question, top=5):
    """The plain search: moments that share words with the question."""
    words = [w[:-2] if w.endswith("'s") else w for w in re.findall(r"[\w'-]+", (question or "").lower())]
    words = [w for w in words if w not in SMALL_WORDS and len(w) > 1]
    if not words:                      # "who came last time?" has no other words: the newest moments answer it
        return rows()[:top]
    names = {key(g["name"]) for g in load().values()}
    asked = [w for w in words if w in names]
    scored, at_party = [], []
    for r in rows():
        if asked and r["who"].lower() not in asked:
            continue                   # a question about Tom is never answered with somebody else's gift
        # Whole words only. The guest, what they are, the city and the gift come first.
        hay = set(re.findall(r"[\w-]+", " ".join(str(r[k]) for k in ("who", "relation", "city", "wish", "built")).lower()))
        score = sum(3 if w == r["who"].lower() else 1 for w in words if w in hay)
        if score:
            scored.append((score, r))
        elif any(w in set(re.findall(r"[\w-]+", r["party"].lower())) for w in words):
            at_party.append((1, r))    # only the party's name matched: "who came at Christmas?"
    scored = scored or at_party        # a party's name never drags other people's gifts into an answer
    scored.sort(key=lambda s: s[0], reverse=True)
    return [r for _, r in scored[:top]]


def ask(question):
    """Answer a question about past parties. By meaning with Pinecone, by words without it."""
    question = " ".join((question or "").split())[:200]
    if not question:
        return {"by": "words", "answers": []}
    found = memory.moments(question)
    if found:
        return {"by": "meaning", "answers": found}
    return {"by": "words", "answers": by_words(question)}


def forget_all():
    """The host's wipe button. The web server also takes the guests out of the room and the hit list.
    The Pinecone copy cannot be wiped from here yet (Pinecone is not connected): see PLAN.md."""
    with LOCK:
        count = len(load())
        save({})
    return count


def kept(test):
    """Run a test and then put the real guest book back, so test guests never stay in it.

    The real book waits in a file beside it. If a test is killed, the next start puts it back.
    """
    heal()
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    before = open(FILE, "rb").read() if os.path.exists(FILE) else b'{"guests": {}}'
    with open(SPARE, "wb") as f:
        f.write(before)
    try:
        return test()
    finally:
        os.replace(SPARE, FILE)


def heal():
    """A test that was killed left the real guest book in the spare file. Put it back."""
    with LOCK:
        if os.path.exists(SPARE):
            os.replace(SPARE, FILE)
