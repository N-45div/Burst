#!/usr/bin/env python3
"""The guest book. Runs ON THE KEEPER.

It remembers who came to the parties and what each one brought, so the big screen can say
"Maya is back. Last time she brought a snowman with sunglasses."

It is made for a person who does not always remember who came last time: a grandparent,
and the grandchildren and neighbours' children who visit. The screen does the remembering,
out loud and kindly, so nobody has to be asked "do you know who I am?".

What it keeps: a first name, what the guest says they are ("granddaughter", "neighbour"),
a city, and what they asked for. Nothing else. No family names, no addresses, no photos,
and nothing about anyone's health. The host can wipe all of it with one button.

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


def came(name, who, city, party):
    """A guest walks in. Write it down, and say what the book already knew about them.

    Returns what the big screen needs for its welcome card.
    """
    today = time.strftime("%Y-%m-%d", time.gmtime())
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
        card["last_day"] = nice_day(earlier[-1]["day"])
        card["last_party"] = earlier[-1]["party"]
    if gifts:
        card["last_wish"] = gifts[-1]["wish"]
    return card


def brought(name, who, city, party, wish, built, held):
    """A guest's wish was built. Write it down here, and in Pinecone when it is connected."""
    today = time.strftime("%Y-%m-%d", time.gmtime())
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
    return sorted(out, key=lambda r: r["day"], reverse=True)


def by_words(question, top=5):
    """The plain search: moments that share words with the question."""
    words = [w for w in re.findall(r"[\w'-]+", (question or "").lower()) if w not in SMALL_WORDS and len(w) > 1]
    scored = []
    for r in rows():
        hay = " ".join(str(r[k]) for k in ("who", "relation", "city", "party", "wish", "built")).lower()
        score = sum(3 if w == r["who"].lower() else 1 for w in words if w in hay)
        if score:
            scored.append((score, r))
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
    """The host's wipe button. The Pinecone copy cannot be wiped from here yet: see the README."""
    with LOCK:
        count = len(load())
        save({})
    return count


def kept(test):
    """Run a test and then put the real guest book back, so test guests never stay in it."""
    before = open(FILE, "rb").read() if os.path.exists(FILE) else None
    try:
        return test()
    finally:
        if before is None:
            if os.path.exists(FILE):
                os.remove(FILE)
        else:
            open(FILE, "wb").write(before)
