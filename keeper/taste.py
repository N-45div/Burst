"""Taste cards. Runs ON THE KEEPER.

Burst keeps one small card for each person: what they like, what to keep away from them, and how they play.
A chore for Maya uses Maya's card. A chore for everyone puts up something for each of them, on one page.

Nothing here is guessed. A card is filled from two places only:
  - what the person really brought to a party, and whether it broke the page (the guest book);
  - what the host said: "She loves tigers", "Ben hates clowns".
The cards are part of the guest book, so "Forget everyone" wipes them too, and they are the host's alone.
A visitor on the public page meets three made-up people instead.
"""
import re
import time

import guests
import housekit

LIKES = 4            # things shown on one card
TOLD = 12            # things kept that the host said about one person
THING_CHARS = 40

FAMILY = set("""mum mom mama mummy mommy dad daddy papa grandma grandpa granny grandad granddad nana nani nanu dadi dada
amma appa ammamma thatha auntie aunty aunt uncle sister brother son daughter mother father""".split())
# What a guest may say they are, and be found by. "Friend" is not here: "my friend Maya" is Maya, not every friend in the book.
RELATIONS = FAMILY | set("granddaughter grandson cousin niece nephew wife husband grandmother grandfather".split())
NOT_NAMES = set("""get make give put set the a an my our your his her their its new year years eve happy merry please can could would
welcome thank party page sign ready for and with she he they we i you it on in at to of from this that tomorrow today tonight
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october
november december thanksgiving halloween easter hanukkah pongal onam lohri ramadan valentine valentines christmas xmas diwali deepavali eid holi birthday baby home house best add bring let who what here there
navratri dussehra janmashtami raksha rakhi ganesh chaturthi ugadi baisakhi independence republic back law nobody someone somebody anyone people
everyone everybody friend friends kid kids child children guest guests family neighbour neighbours neighbor neighbors both all
avoid skip nothing decorate invite celebrate surprise also but no not only just some""".split())
# Names that are everyday words too. Will and Hope are guests; "it will be fun, I hope" is not about them.
EVERYDAY = set("will may hope joy grace faith mark art bill june summer dawn star bear sky pat rob".split())
LIKE, HATE = r"loved?s?|liked?s?|adores?d?|enjoy(?:s|ed)?", r"hate[sd]?|dislike[sd]?|scared of|afraid of|allergic to"
AWAY = r"avoid|skip|no more|leave out"
ASK = r"wants?|needs?|add|include|put(?: up)?|use|have|full of|with|lots of|bring"
VERB = "%s|%s|%s|%s" % (LIKE, HATE, AWAY, ASK)
# A new clause starts after a stop, after "but", and after a comma or "and" when somebody new follows ("..., and Ben
# hates clowns"; ", Rose is coming") or something else to do (", make it big"). "A cake with candles" stays one thing.
STEP = r"(?:(?!and\b)[\w’'-]+\s+)"
CLAUSE = re.compile(r"[.!?;\n]|,?\s+but\s+|(?:,|,?\s+(?:and|while)\b)\s*(?=%s{0,4}(?:%s|%s|wants?|needs?)\b|%s{0,2}(?:is|are|will)\s"
                    r"|(?:add|put|bring|make|keep|let|get|use|avoid|skip|no|without)\b)" % (STEP, LIKE, HATE, STEP), re.I)
TURNS = r"n['’]t$|^(?:not|never|nothing|nobody|no-one|cannot)$"          # these words turn the meaning round
EVERYONE = re.compile(r"\b(?:everyone|everybody|each of (?:us|them)|all of (?:us|them)|(?:whole|the|my|our) family|(?:my|our|the) (?:friends|guests|kids|gang))\b", re.I)

# Three made-up people, for a visitor's chore. The same shape as the real book, read by the same code.
EXAMPLE = {
    "maya": {"name": "Maya", "who": "granddaughter", "city": "Pune", "visits": [{"day": "2026-12-25", "party": "Merry Christmas"}],
             "told": [{"what": "tigers", "day": "2026-12-20"}, {"what": "clowns", "day": "2026-12-20", "no": True}],
             "brought": [{"day": "2026-12-25", "party": "Merry Christmas", "wish": "balloons", "held": True}]},
    "ben": {"name": "Ben", "who": "neighbour", "city": "Leeds", "visits": [{"day": "2026-12-25", "party": "Merry Christmas"}],
            "brought": [{"day": "2026-12-25", "party": "Merry Christmas", "wish": "a giant disco ball", "held": False},
                        {"day": "2026-12-25", "party": "Merry Christmas", "wish": "a snowman wearing sunglasses", "held": False}]},
    "rose": {"name": "Rose", "who": "grandma", "city": "Lisbon", "visits": [{"day": "2026-12-24", "party": "Merry Christmas"}],
             "told": [{"what": "roses", "day": "2026-12-20"}],
             "brought": [{"day": "2026-12-24", "party": "Merry Christmas", "wish": "a cup of tea", "held": True},
                         {"day": "2026-12-24", "party": "Merry Christmas", "wish": "candles", "held": True}]},
}


# ---- reading the host's words --------------------------------------------

def is_name(word):
    return word.lower() in FAMILY or (word[:1].isupper() and word.isalpha() and word.lower() not in NOT_NAMES)


def proper(word):
    return word[:1].upper() + word[1:]


def name_in(text):
    """Who a chore is about: "Maya's birthday", "for Maya", "Welcome Grandma home", "Mum and Dad's anniversary"."""
    for m in re.finditer(r"\b([\w-]+)\s+(?:and|&)\s+([\w-]+)['’]s\b", text):
        if is_name(m.group(1)) and is_name(m.group(2)):
            return "%s and %s" % (proper(m.group(1)), proper(m.group(2)))
    skip = r"(?!\s+(?:%s|day|puja|bandhan)\b)" % "|".join(sorted(RELATIONS))           # "Ben's mum" is not Ben, nor the host's own mum
    for m in re.finditer(r"([\w-]+)['’]s\s+(?:\d+\w*\s+)?(?:birthday|b-?day|party|wedding|page|graduation|anniversary|baby|new|big)\b", text, re.I):
        if m.group(1).isalpha() and m.group(1).lower() not in NOT_NAMES:        # "maya's birthday", typed in a hurry, is still Maya's
            return proper(m.group(1))
    for pattern in (r"([\w-]+)['’]s\b" + skip,
                    r"\b(?:for|welcome|thank|surprise)\s+(?:back\s+)?(?:(?:my|our)\s+)?(?:%s\s+(?=(?-i:[A-Z])))?([\w-]+)\b(?!['’]s)" % "(?:friend|cousin|sister|brother|uncle|aunt|auntie|aunty|niece|nephew)" + skip):
        for m in re.finditer(pattern, text, re.I):
            if is_name(m.group(1)):
                return proper(m.group(1))
    m = re.search(r"\b[Mm]y\s+(?:friend|%s)\s+([A-Z][\w-]+)" % "|".join(sorted(RELATIONS)), text)         # "My cousin Arjun passed his exam!"
    return m.group(1) if m and is_name(m.group(1)) else ""


def tidy_thing(words):
    while words and words[0].lower().strip(",") in ("to", "have", "see", "some", "the", "of", "lots", "many", "be", "it", "up", "really",
                                                    "also", "her", "his", "their", "my", "any", "anything", "all", "kinds"):
        words = words[1:]
    thing = " ".join("".join(c for c in " ".join(words) if c.isprintable() and c not in "<>").split())
    thing = re.sub(r"^for (?:example|instance)\b,?\s*|\s+for\s.*$", "", thing, flags=re.I)          # "candles for Maya's birthday" are candles
    if re.match(r"(?:something|anything|everything|nothing)\b", thing, re.I):
        return ""
    return thing[:THING_CHARS + 10].strip(" ,:\"'“”")


def said(text):
    """Everything the words say about taste, in order: {what, who, no, like}.

    who: whose taste it is, or "" when nobody is named ("we want fireworks").
    no: something to keep away. asked: it was really asked for, so the report says when it could not be made. like: it is somebody's taste (kept on their card), not only a wish for this page.
    """
    out, hero, last = [], name_in(text), ""
    about = hero                                                         # who "she", "he" or "they" is
    with_them = ""                                                       # "Ben" in "Ben and Rose love tea"

    def note(what, who, no, like, short, asked):
        who = who if like else ""
        if re.search(r"[^\W\d_]{2}", what) and (who, what.lower()) not in [(o["who"], o["what"].lower()) for o in out]:
            out.append({"what": what, "who": who, "no": no, "like": like, "short": short, "asked": asked})

    text = re.sub(r"[\"“][^\"“”]*[\"”]|\bplease\b", " ", text, flags=re.I)        # words in quotes are for the sign
    for clause in CLAUSE.split(text):
        if hero and re.search(r"\b%s\b" % re.escape(hero), clause, re.I):
            about = hero
        if is_name(clause.strip()):
            with_them = proper(clause.strip())
            continue
        too, with_them = with_them, ""
        m = re.search(r"\b(%s)\b(.*)" % VERB, clause, re.I | re.S)
        come = re.match(r"\s*(?:my\s+|our\s+)?([\w-]+)\s+(?:is|will|comes|has|turns)\b", clause)        # "Ben is coming too. He hates cats."
        if come and is_name(come.group(1)):
            about = proper(come.group(1))
        bare = re.search(r"\b(?:no|without)\s+(.*)", clause, re.I | re.S)
        if bare and (not m or bare.start() < m.start()) and not re.match("no more", bare.group(0), re.I):     # "No balloons please." "a party for Ben, no balloons"
            for part in re.split(r",|&|\band\b|\bor\b", bare.group(1), flags=re.I):
                away = not re.match(r"\s*(?:just|only)\b", part, re.I)
                words = [w for w in part.split() if w.lower() not in ("no", "just", "only")]
                thing = " ".join(tidy_thing(words).split()[:3])
                if housekit.read(thing)[0]:
                    note(thing, "", away, False, True, True)
            last = ""
            continue
        if not m:
            last = ""
            continue
        verb, before = m.group(1).lower(), re.findall(r"[\w’'-]+", clause[:m.start()])
        no = bool(re.fullmatch("%s|%s" % (HATE, AWAY), verb))
        while before and (before[-1].lower() in ("really", "also", "just", "still", "both", "is", "are", "was", "so", "does", "do", "did", "always",
                                                 "absolutely") or re.search(TURNS, before[-1].lower())):
            if re.search(TURNS, before[-1].lower()):
                no = not no
            before = before[:-1]
        subject = before[-1] if before else ""
        low = subject.lower()
        who = proper(subject) if is_name(subject) else about if low in ("she", "he", "they", "who") else last if not subject else ""
        last = who
        like = bool(re.fullmatch("%s|%s" % (LIKE, HATE), verb))
        if like and who:
            about = who
        for part in re.split(r",|&|\band\b|\bor\b|\bplus\b|\bwith\b", m.group(2), flags=re.I):
            words = part.split()
            away = no
            if words and words[0].lower() in ("no", "not", "without"):
                away, words = True, words[1:]
            thing = tidy_thing(words)
            if re.search(r"\b(?:is|are|will|%s|%s)\b" % (LIKE, HATE), thing, re.I):
                continue                                   # still a whole sentence: nobody likes "Ben is coming"
            for w in ([too] if too and is_name(subject) else []) + (who.split(" and ") if who else [""]):
                note(thing, w, away, like, len(words) <= 3, like or bool(re.fullmatch("wants?|needs?|add|bring|include|%s" % AWAY, verb)))
    return out


# ---- the cards -------------------------------------------------------------

def learn(text):
    """What the host just said about somebody goes on that person's card. Returns what was written, in plain words."""
    new = [s for s in said(text) if s["like"] and s["who"] and s["short"]]
    if not new:
        return ""
    today, wrote = time.strftime("%Y-%m-%d", time.gmtime()), {}
    with guests.book_lock():             # the chore writes from a process of its own
        book = guests.load()
        for s in new:
            g = find(s["who"], book)
            if not g:
                g = book[guests.key(s["who"])] = {"name": s["who"][:16], "who": "", "city": "", "visits": [], "brought": []}
            told = [t for t in g.get("told", []) if t["what"].lower() != s["what"].lower()]      # the newest word on it counts
            g["told"] = (told + [dict({"what": s["what"][:THING_CHARS], "day": today}, **({"no": True} if s["no"] else {}))])[-TOLD:]
            wrote.setdefault(g["name"], []).append(("no " if s["no"] else "") + s["what"][:THING_CHARS])
        guests.save(book)
    return "; ".join("%s: %s" % (n, ", ".join(w)) for n, w in wrote.items())


def unlearn(name, what):
    """The host takes something they said off a card again."""
    with guests.book_lock():
        book = guests.load()
        g = book.get(guests.key(name))
        if not g:
            return False
        left = [t for t in g.get("told", []) if t["what"] != what]
        gone = len(left) != len(g.get("told", []))
        g["told"] = left
        if not left and not g["visits"] and not g["brought"]:
            del book[guests.key(name)]             # a card with nothing on it is no card
        guests.save(book)
        return gone


def find(name, book):
    """The person with this first name, or the one who said that is what they are ("grandma")."""
    k = guests.key(name)
    return book.get(k) or next((g for g in book.values() if g["who"].lower() == k), None)


def same(a, b):
    """Two wordings of one thing: "tigers" and "a giant tiger" have the same picture."""
    pa, pb = housekit.read(a)[0], housekit.read(b)[0]
    return a.lower() == b.lower() or bool(pa and pb and pa[0] == pb[0])


def card(g):
    """One person's card. Plain counting: the host's word first, then what they brought most, then the newest."""
    likes, avoid = [], [t["what"] for t in g.get("told", []) if t.get("no")]
    for t in sorted(g.get("told", []), key=lambda t: t["day"], reverse=True):      # the newest day first, in the order it was said
        if not t.get("no"):
            likes.append({"what": t["what"], "told": True, "n": 1, "how": "you told me"})
    gifts = []
    for b in reversed(g["brought"]):
        one = next((x for x in gifts if same(x["what"], b["wish"])), None)
        if one:
            one["n"] += 1
        else:
            gifts.append({"what": b["wish"][:80], "told": False, "n": 1, "how": "brought it on " + guests.nice_day(b["day"])})
    for x in sorted(gifts, key=lambda x: -x["n"]):
        if x["n"] > 1:
            x["how"] = "brought it %d times" % x["n"]
        if not any(same(x["what"], y["what"]) for y in likes) and not any(same(x["what"], a) for a in avoid):
            likes.append(x)
    played, broke = len(g["brought"]), sum(1 for b in g["brought"] if not b.get("held", True))
    style = "" if played < 2 else "big" if broke * 2 >= played else "gentle"
    return {"name": g["name"], "who": g["who"], "city": g["city"], "likes": likes[:LIKES], "avoid": avoid, "style": style,
            "plays": {"": "", "big": "goes big: broke the page %d of %d times" % (broke, played),
                      "gentle": "plays gently: broke the page %d of %d times" % (broke, played)}[style],
            "last": g["visits"][-1]["day"] if g["visits"] else ""}


def cards(book=None):
    """Every card with something on it, the people who came last first."""
    every = [card(g) for g in (guests.load() if book is None else book).values()]
    return sorted((c for c in every if c["likes"] or c["avoid"]), key=lambda c: c["last"], reverse=True)


def people(text, book=None):
    """Whose cards a chore should look at: the ones it names, in its own order, then all of them if it is for everyone."""
    every, named, heroes = cards(book), [], name_in(text).lower().split(" and ")
    for c in every:
        at = []
        word = c["name"].lower()
        for m in re.finditer(r"\b%s\b" % re.escape(c["name"]), text, re.I):
            # Rose is a guest and a rose is a flower: a name that is also a thing, or an everyday word, counts only with its capital letter.
            if m.group(0)[:1].isupper() or not (word in EVERYDAY or housekit.read(word)[0]):
                if not (word in EVERYDAY and (re.match(r"\s+(?:you|we|i|it|be|the|this|\d)\b", text[m.end():], re.I)
                                              or re.search(r"\b(?:in|on|this|next|of|\d+)\s+$", text[:m.start()], re.I))):       # "in May", "Will you ..."
                    at.append(m.start())
        if c["who"].lower() in RELATIONS:
            m = re.search(r"\b(?i:%s)s?\b(?!\s+[A-Z])" % re.escape(c["who"]), text)           # "my sister Maya" is Maya
            if m:
                at.append(m.start())
        if at:
            named.append((not (word in heroes or c["who"].lower() in heroes), min(at), c))             # the one it is all about comes first
    first = [c for _, _, c in sorted(named, key=lambda n: n[:2])]
    return first + [c for c in every if c not in first] if EVERYONE.search(text) else first


def in_words(c):
    """One card in one plain sentence, for the to-do list."""
    likes = [x["what"] for x in c["likes"][:2]]
    say = "%s likes %s" % (c["name"], " and ".join(likes)) if likes else c["name"]
    if c["avoid"]:
        say += (", but" if likes else " wants") + " no " + c["avoid"][0]
    return say + (", and goes big" if c["style"] == "big" else "") + "."
