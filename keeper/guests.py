#!/usr/bin/env python3
"""The guest book. Runs ON THE KEEPER.

It remembers who came to the parties and what each one brought, so the big screen can say
"Maya is back. Last time she brought a snowman with sunglasses."

It is made for a person who does not always remember who came last time: a grandparent,
and the grandchildren and neighbours' children who visit. The screen does the remembering,
out loud and kindly, so nobody has to be asked "do you know who I am?".

What it asks for: a first name, what the guest says they are ("granddaughter", "neighbour"),
a city, and what they asked for. It also keeps what the host says a person likes or does not like: the taste
cards (taste.py) are made from this book. It never asks for a family name, an address or a photo,
and it never asks a guest about health. It keeps the first word of the name and a town it could find,
but it cannot check everything people type. The host can wipe all of it with one button.

Exact facts (who came, when) come from this file. Questions by meaning ("who brought
something cold?") go to Pinecone when it is connected; without it, the search is by words.
"""
import json
import contextlib
import os
import re
import threading
import time

import memory
import proc

try:
    import fcntl
except ImportError:                   # not on the Keeper: one process is enough there
    fcntl = None

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "data", "guests.json")
SPARE = FILE + ".real"        # where the real book waits while a test runs
OWNER = SPARE + ".pid"        # which test set it aside
MAX_GUESTS = 300
MAX_VISITS = 30
MAX_BROUGHT = 20
WHO_CHARS = 24
LOCK = threading.RLock()
SMALL_WORDS = set("a an the who what when where did do does is was were it he she they them her his their "
                  "brought bring sent send made make came come to of for from in on at with and or last time us me party".split())


def load(heal_first=True):
    if heal_first:
        heal()                # a killed test's copy is never read or written as if it were the real book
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
    who = re.sub(r"<[^<>]*>", " ", who or "").replace("'", "\u2019")   # a whole tag goes; "Maya's" keeps its apostrophe
    who = " ".join("".join(c for c in who if c.isprintable() and c not in "<>&\"'`").split())
    if len(who) > WHO_CHARS:                                    # cut at a word, never in the middle of one
        who = who[:WHO_CHARS + 1].rsplit(" ", 1)[0] if " " in who[:WHO_CHARS + 1] else who[:WHO_CHARS]
    return who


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
        g.pop("rest", None)                                   # somebody who comes to a party was never a memory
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
    """The town a guest comes from. The room calls this only for a place it really found on the map."""
    with LOCK:
        book = load()
        g = book.get(key(name))
        if g and city:
            g["city"] = city
            save(book)


def brought(name, who, city, party, wish, built, held, day=None, later=False):
    """A guest's wish was built. Write it down here, and in Pinecone when it is connected.

    later=True writes the book now and returns the Pinecone part to be run afterwards: the room calls it
    after letting go of its own lock, so a slow Pinecone never holds up the phones and the big screen.
    """
    today = day or time.strftime("%Y-%m-%d", time.gmtime())
    with LOCK:
        book = load()
        g = book.get(key(name))
        if not g:
            return None
        g["brought"] = (g["brought"] + [{"day": today, "party": party, "wish": wish[:200], "built": (built or "")[:120],
                                         "held": bool(held)}])[-MAX_BROUGHT:]
        save(book)
        space = shelf()
    gift = {"day": today, "party": party, "wish": wish[:200]}
    moment = {"who": g["name"], "relation": g["who"] or who, "city": g["city"] or city,
              "party": party, "day": today, "wish": wish, "built": built or "", "held": bool(held)}

    def send():
        memory.remember_moment(moment, space)
        # The host may have wiped the book while that moment was on its way to Pinecone, or before an
        # answer that never came back. It may have landed after the wipe: the shelf is wiped again now
        # (and stays owed if that fails, even if the host's own wipe finishes after this).
        if not still_in_book(name, gift, space):
            memory.wipe(space, timeout=10)

    if later:
        return send
    send()
    return None


def still_in_book(name, gift, space):
    """Is this gift still in the book it was written to? A test may have set the real book aside since:
    then the real book is the spare file, and the test's copy says nothing about it."""
    with book_lock():                     # a test cannot set the book aside or put it back mid-read
        heal()
        real_aside = testing()
        if space == memory.TEST_PEOPLE and not real_aside:
            return True                   # the test is over: its shelf is wiped at every test's start
        path = SPARE if space == memory.PEOPLE and real_aside else FILE
        try:
            book = json.load(open(path, encoding="utf-8"))["guests"]
        except FileNotFoundError:
            book = load(heal_first=False) if path == SPARE else {}
        except Exception:
            return False                  # a book that cannot be read keeps nothing: wipe to be safe
        g = book.get(key(name))
        return bool(g) and any((b["day"], b["party"], b["wish"]) == (gift["day"], gift["party"], gift["wish"])
                               for b in g["brought"])


def shelf():
    """Where this book's moments live in Pinecone. While a test has the real book set aside, test guests
    go on a test shelf, so they never answer a real question."""
    return memory.TEST_PEOPLE if testing() else memory.PEOPLE


def rows():
    """Every remembered moment, newest first, as flat rows."""
    out = []
    for g in load().values():
        for b in reversed(g["brought"]):    # newest first, also within one day (the sort below keeps this order)
            out.append({"who": g["name"], "relation": g["who"], "city": g["city"], "party": b["party"],
                        "day": b["day"], "wish": b["wish"], "built": b.get("built", ""), "held": b.get("held", True)})
        for v in g["visits"]:          # a guest who came and brought nothing is remembered too
            if not any((b["day"], b["party"]) == (v["day"], v["party"]) for b in g["brought"]):
                out.append({"who": g["name"], "relation": g["who"], "city": g["city"], "party": v["party"],
                            "day": v["day"], "wish": "", "built": "", "held": True})
    return sorted(out, key=lambda r: r["day"], reverse=True)


def words_of(text):
    return set(re.findall(r"[\w-]+", str(text or "").lower()))


def by_words(question, top=5):
    """The plain search: moments that share words with the question."""
    said = [w[:-2] if w.endswith("'s") else w for w in re.findall(r"[\w'-]+", (question or "").lower())]
    words = [w for w in said if w not in SMALL_WORDS and len(w) > 1]
    every = rows()
    if not words:                      # "who came last time?" has no other words: the newest moments answer it
        return every[:top]
    names = {r["who"].lower() for r in every}
    party_words = set().union(*[words_of(r["party"]) for r in every]) if every else set()

    def also_a_thing(w):               # Rose is a guest, and a rose is a gift; Maya is a guest, and a party's name
        return w in party_words or any(w in words_of(r["wish"] + " " + r["built"]) for r in every if r["who"].lower() != w)

    # A question about Tom is never answered with somebody else's gift. But only when "tom" can mean nothing else.
    asked = [w for w in words if w in names and not also_a_thing(w)]
    scored, at_party = [], []
    for r in every:
        if asked and r["who"].lower() not in asked:
            continue
        # Whole words only. The guest, what they are, the city and the gift come first.
        hay = words_of(" ".join(str(r[k]) for k in ("who", "relation", "city", "wish", "built")))
        score = sum(3 if w == r["who"].lower() else 1 for w in words if w in hay)
        if score:
            scored.append((score, r))
        elif any(w in words_of(r["party"]) for w in words):
            at_party.append((0, r))    # only the party's name matched: "who came at Christmas?"
    scored.sort(key=lambda s: s[0], reverse=True)
    # "Who came at Christmas?" names only a party: everyone who was there answers it, gifts with the word first.
    # With any other word in the question ("the christmas star"), a party's name drags nobody else in.
    # "What did Maya bring?" at "Happy Birthday Maya" is about Maya, not about her party.
    about_a_party = any(w in ("came", "come", "there", "visit", "visited") for w in said) or any(w not in names for w in words)
    if not scored or (all(w in party_words for w in words) and about_a_party):
        scored += at_party
    return [r for _, r in scored[:top]]


def ask(question):
    """Answer a question about past parties. By meaning with Pinecone, by words without it."""
    question = " ".join((question or "").split())[:200]
    if not question:
        return {"by": "words", "answers": []}
    # Pinecone finishes a wipe in the background, so for a little while it can still find wiped guests.
    # Only a moment that is still in the guest book is an answer, and the answer is the book's own row:
    # the book is the truth. It is read after Pinecone answers, so a wipe during the search counts too.
    status = {}
    found = memory.moments(question, space=shelf(), status=status)
    here = {}
    for r in rows():                       # newest first
        here.setdefault(moment_key(r), []).append(r)
    answers = []
    for m in found:                        # each match takes the next row of its kind: two gifts stay two answers
        left = here.get(moment_key(m))
        if left:
            answers.append(left.pop(0))
    if answers:
        return {"by": "meaning", "answers": answers}
    # memory_down: Pinecone was asked and did not answer in time, so the screen can say why this is by words.
    return {"by": "words", "answers": by_words(question), "memory_down": bool(status.get("down"))}


def moment_key(m):
    """The same moment in the book and in Pinecone: who, at which party, asked for what. Pinecone keeps
    longer text, so both are cut alike. The day is left out: a guest still in the book with that very
    wish at that party is enough, the wipe empties the whole book, and the answer is the book's row."""
    return (key(m.get("who") or "")[:40], (m.get("party") or "")[:60], (m.get("wish") or "")[:200])


def forget_all(heal_first=True):
    """The host's wipe button. The web server also wipes the Pinecone copy (forget_memory) and takes
    the guests out of the room and the hit list.

    heal_first=False: the web server has already decided which book this is (the real one, or a running
    test's copy). Then the book is not swapped halfway: if that test died meanwhile, only its copy is
    emptied, and the next read puts the real book back untouched."""
    with LOCK:
        count = len(load(heal_first))
        save({})
    return count


def forget_memory(space=None):
    """The Pinecone copy of the book goes too. Says what happened, for the host's screen.

    When Pinecone cannot do it right now, the wipe is owed: the copy is never read or added to
    until a later try works (see memory.wipe). Pass the shelf decided with the book's own wipe, so
    the file and the shelf are always the same book.
    """
    done = memory.wipe(space or shelf())
    return {True: "wiped", None: "not connected", False: "owed"}[done]


_held = threading.local()


@contextlib.contextmanager
def book_lock():
    """The guest book, locked against other threads and other processes (a test sets the real book aside
    from its own process). Only for short steps: never hold it across a call to Pinecone."""
    with LOCK:
        if getattr(_held, "depth", 0):                     # already held by this thread: a second flock would wait forever
            _held.depth += 1
            try:
                yield
            finally:
                _held.depth -= 1
            return
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        with open(FILE + ".lock", "a") as lock:
            if fcntl:
                fcntl.flock(lock, fcntl.LOCK_EX)          # let go when the file closes
            _held.depth = 1
            try:
                yield
            finally:
                _held.depth = 0


def test_owner():
    """The process id of the test that has the real book set aside, as text. Empty when none."""
    try:
        return (open(OWNER).read().split() or [""])[0] if testing() else ""
    except OSError:
        return ""


def kept(test):
    """Run a test and then put the real guest book back, so test guests never stay in it.

    The real book waits in a file beside it, with a note of which test set it aside. If that test is
    killed, the book is put back before anything reads or writes it again.
    """
    import turn                           # only now: turn.py uses this file
    if turn.party_is_on():
        print("a party is on. Close the room first, then run the test.")
        return 1
    with book_lock():                     # the host's wipe waits, so it never lands halfway through this
        if testing():
            print("another test has the guest book right now. Run the tests one at a time.")
            return 1
        heal()
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        before = open(FILE, "rb").read() if os.path.exists(FILE) else b'{"guests": {}}'
        with open(OWNER, "w") as f:       # first say who sets the book aside (and when it started), then set it aside
            f.write("%d %s" % (os.getpid(), proc.started(os.getpid())))
        with open(SPARE, "wb") as f:
            f.write(before)
    try:
        memory.wipe(memory.TEST_PEOPLE)   # a killed test may have left test guests on the test shelf
        return test()
    finally:
        with book_lock():
            try:
                os.replace(SPARE, FILE)
            except FileNotFoundError:
                print("the real guest book was put back in the middle of this test: look for test guests in it")
            try:
                os.remove(OWNER)
            except OSError:
                pass
        if memory.wipe(memory.TEST_PEOPLE) is False:
            print("the test guests could not be wiped from Pinecone's test shelf yet: it is tried again later")


def testing():
    """True while the test that set the real guest book aside is still running."""
    try:
        os.path.getmtime(SPARE)
        bits = open(OWNER).read().split()
        pid, start = int(bits[0]), (bits[1] if len(bits) > 1 else "")
    except (OSError, ValueError, IndexError):
        return False                      # no spare, or nobody owns it
    if os.name != "posix":
        return pid > 0                    # only on a test machine: no way to ask
    # The number and the start time: after a restart the same number may be another program's.
    # A test that is only paused still counts, however long, so its copy is never swapped under it.
    return proc.running(pid, start)


def heal():
    """A test that was killed left the real guest book in the spare file. Put it back.

    This is looked at before every read of the book, so a wipe or a new guest never lands in a dead test's copy.
    """
    with LOCK:
        if os.path.exists(SPARE) and not testing():
            os.replace(SPARE, FILE)
            try:
                os.remove(OWNER)
            except OSError:
                pass
