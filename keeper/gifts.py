"""Gifts. Runs ON THE KEEPER.

The right cake, cookie or pet, for the right person. Burst reads each person's taste card and wraps one gift:
  a birthday gets a cake, somebody who loves an animal gets it as a pet, and everyone else gets a cookie of the
  thing they love. Somebody who goes big gets a giant one.

They are gifts on a screen: nothing is bought and nothing is sent to a house. Each gift has a page of its own
with a name nobody can guess. The host sends each person their link; at a party the gift is on their phone when
they join. You tap the box and it bursts open. The host sees who has opened theirs.

The host's AI may choose which gift fits, but only from what is really on the card, and every gift is checked
against its owner's card by code before it is wrapped.
"""
import json
import os
import re
import secrets
import time

import housekit
import turn

KINDS = ("cake", "cookie", "pet")
MOST = 8             # gifts in one chore: as many as a party has players
ID = r"[vh]-[A-Za-z0-9_-]{14,24}"
ANIMALS = set("""cat kitten dog puppy unicorn horse pony cow pig sheep goat chicken hen rooster duck penguin bird owl eagle parrot
flamingo peacock fish shark whale dolphin octopus crab turtle frog snake dragon dinosaur dino monkey gorilla elephant lion tiger
bear panda koala rabbit bunny mouse fox wolf deer reindeer camel giraffe zebra bee butterfly ladybug snail bat llama hedgehog kangaroo""".split())


# Words with a picture that make no gift for anybody: "a baby cookie", "a cool cake".
NOT_GIFTS = set("baby cool hot shades hug kiss laugh smile gift present party world earth".split())


def place(name=""):
    return os.path.join(turn.DATA, "gifts", name)          # found when it is used: the tests point turn.DATA elsewhere


def thing(wish):
    """What these words are about, if the house has a picture for it: ("snowman", its picture). Or ("", "").

    The last picture word before "with", "in", "wearing" ... is the thing itself: baby elephants are elephants,
    a snowman wearing sunglasses is a snowman."""
    words, found, skip = housekit.plain(wish), ("", ""), False
    for i, w in enumerate(words):
        if skip:
            skip = False
            continue
        if found[0] and (w in ("with", "in", "on", "and", "or", "for", "that", "who", "from", "of") or w.endswith("ing")):
            break
        pair = next((w + " " + s for s in housekit.stems(words[i + 1]) if w + " " + s in housekit.PAIRS), "") if i + 1 < len(words) else ""
        one = next((s for s in housekit.stems(w) if s in housekit.PICTURES), "")
        if pair:
            found, skip = (pair, housekit.PAIRS[pair]), True
        elif one and one not in NOT_GIFTS:
            found = one, housekit.PICTURES[one]
    return found


def is_pet(wish):
    """Is this an animal, and not a chicken biryani or a cat video?"""
    noun, last = thing(wish)[0], (housekit.plain(wish.split(",")[0]) or [""])[-1]
    return noun in ANIMALS and noun in housekit.stems(last)


def hates(kind, card):
    return any(kind in housekit.stems(w) for a in card["avoid"] for w in housekit.plain(a))


def fits(like, card):
    """Is this thing really on the card, with a picture, and not something to keep away from its owner?"""
    noun = thing(like["what"])[0]
    return bool(noun) and like in card["likes"] and noun not in [thing(a)[0] for a in card["avoid"]]


def pick(card, birthday=False, choice=None):
    """One gift for one person, or None when they want neither cake nor cookies. `choice` is the AI's own pick, (kind, one of the likes): used only when it fits."""
    like = next((x for x in card["likes"] if fits(x, card)), None)
    kind = "cake" if birthday else "pet" if like and is_pet(like["what"]) else "cookie"
    if choice and choice[0] in KINDS:
        wanted = next((x for x in card["likes"] if x["what"].lower() == str(choice[1]).lower() and fits(x, card)), None)
        if wanted and (choice[0] != "pet" or is_pet(wanted["what"])) and not hates(choice[0], card):       # a pet is an animal, never a cup of tea
            kind, like = choice[0], wanted
    noun, picture = thing(like["what"]) if like else ("", "")
    if noun.split()[-1:] in (["cake"], ["cookie"]):         # somebody who loves cake gets a cake, never "a cake cookie"
        kind = noun.split()[-1]
    if hates(kind, card):                                   # and nobody gets a cake who does not like cake
        kind = next((k for k in ("cookie", "cake") if not hates(k, card)), "")
        if not kind:
            return None
    big = card["style"] == "big"
    size = "giant " if big else ""
    if kind == "pet":
        what = (size or "little ") + noun
    elif noun.endswith("s"):                                # fries, sunglasses, fairy lights
        what = "%s%s with %s on it" % (size, kind, noun)
    else:
        what = size + (noun if noun.split()[-1:] == [kind] else (noun + " " + kind).strip())
    if not like:
        why = "I do not know what you like yet. Come and play, and I will remember."
    elif like["told"]:
        why = "Your host told me that you like %s." % like["what"]
    else:
        why = "You wished for “%s” last time, and I remembered." % like["what"]
    return {"name": card["name"], "kind": kind, "what": ("an " if what[0] in "aeiou" and not what.startswith(("uni", "ufo")) else "a ") + what, "like": like["what"] if like else "",
            "picture": picture, "big": big, "why": why + (" You always go big, so this one is giant." if big else "")}


def right_owner(gift, card):
    """The check before wrapping: this gift is for this person, and it is made of something on their own card."""
    noun = thing(gift["like"])[0]
    return (gift["name"] == card["name"] and gift["kind"] in KINDS and not hates(gift["kind"], card) and gift["picture"] == thing(gift["like"])[1]
            and (not gift["like"] or any(x["what"] == gift["like"] for x in card["likes"]))
            and noun not in [thing(a)[0] for a in card["avoid"] if noun])


def wrap(gift, slot, chore):
    """The gift gets its own page, under a name nobody can guess."""
    gift = dict(gift, id=("h-" if slot == "host" else "v-") + secrets.token_urlsafe(12), chore=chore)
    os.makedirs(place(), exist_ok=True)
    tmp = place(gift["id"] + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(gift, f)
    os.replace(tmp, place(gift["id"] + ".json"))
    return gift


def load(gid):
    if not re.fullmatch(ID, gid or ""):
        return None
    try:
        return json.load(open(place(gid + ".json"), encoding="utf-8"))
    except Exception:
        return None


def open_it(gid):
    """Its owner tapped the box. The host sees that it was opened, and when."""
    if not load(gid):
        return False
    try:
        with open(place(gid + ".open"), "x") as f:
            f.write(str(time.time()))
    except FileExistsError:
        pass                          # opened before: the first time counts
    return True


def opened(gid):
    return os.path.exists(place(gid + ".open"))


def forget(keep=lambda gift: False):
    """The host's gifts name people: a wipe of the guest book takes them all. `keep` says which ones may stay."""
    for f in os.listdir(place()) if os.path.isdir(place()) else []:
        gift = load(f[:-5]) if f.endswith(".json") else None
        if f.endswith(".json") and not (gift and keep(gift)):
            for end in (".json", ".open", ".real"):
                try:
                    os.remove(place(f[:-5] + end))
                except OSError:
                    pass


def boxes(gifts):
    """The wrapped boxes, along the bottom of the live page. No names on them: the page is public."""
    row = "".join('<span style="display:inline-block;margin:0 12px;animation:giftHop 1.%ds ease-in-out %.1fs infinite alternate">\U0001F381</span>'
                  % (2 + i % 5, -i * .3) for i, _ in enumerate(gifts))
    return ('<div id="gifts" style="position:fixed;left:0;right:0;bottom:6px;text-align:center;font-size:58px;line-height:1.1;pointer-events:none">%s</div>'
            '<style>@keyframes giftHop{from{transform:none}to{transform:translateY(-12px) rotate(4deg)}}</style>' % row)
