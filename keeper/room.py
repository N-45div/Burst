"""The party room. Runs inside the Keeper's web server.

One room at a time. No accounts: a 4-letter code lets friends in, and the host
has one secret link. Friends take turns typing a wish. The AI builds it into
the live page. Whoever makes the page burst wins the round.

Only people in the room can make the AI work. The public show page cannot.
"""
import hmac
import json
import os
import secrets
import subprocess
import sys
import threading
import time

import decorators
import guests
import memory
import places
import taste
import turn
import voice

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
ROOM = os.path.join(DATA, "room.json")
HOST_KEY = os.path.join(DATA, "host.key")
STATE = os.path.join(DATA, "state.json")
SHOTS = os.path.join(DATA, "shots")

LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ"   # no I, L or O: they look like 1 and 0
ROOM_HOURS = 2
MAX_PLAYERS = 8
SIGN_CHARS = 28          # the sign must fit on one line of the page
PICTURES = {"tree": "\U0001F384", "cake": "\U0001F382", "party": "\U0001F389", "fireworks": "\U0001F386",
            "heart": "\U0001F496", "baby": "\U0001F37C", "house": "\U0001F3E1", "cap": "\U0001F393",
            "rings": "\U0001F48D", "trophy": "\U0001F3C6"}
MAX_HINTS = 240          # questions one party may ask the memory (3 per wish)
MAX_WISHES = 80          # a cap on what one party can spend on the AI
WISH_CHARS = 200
AWAY_AFTER = 45          # seconds without a sign of life before a player is skipped (the host can skip sooner)
MAX_LISTENS = 80         # wishes one party may say out loud instead of typing (Deepgram costs money)
MAX_LISTENS_EACH = 12    # the same for one guest (counted by name, so joining again does not start over)
LISTEN_GAP = 2           # seconds between two recordings from one guest
MAX_SPOKEN = 12000       # characters the big screen may have Deepgram say in one party (a line said again is free)
RECAP_WISH = 60          # how much of a wish the spoken recap repeats

LOCK = threading.RLock()
bad_joins = {}           # who sent wrong codes, and when
undressing = None        # the thread that puts the Christmas tree back after a party


class Refused(Exception):
    """Something a player asked for is not allowed. The message is shown to them."""


def host_key():
    """The host's secret. Made once, kept on the Keeper only."""
    os.makedirs(DATA, exist_ok=True)
    if not os.path.exists(HOST_KEY):
        with open(HOST_KEY, "w") as f:
            f.write(secrets.token_urlsafe(18))
        os.chmod(HOST_KEY, 0o600)
    return open(HOST_KEY).read().strip()


def is_host(key):
    return bool(key) and hmac.compare_digest(key, host_key())


def load():
    try:
        return json.load(open(ROOM, encoding="utf-8"))
    except Exception:
        return None


def save(room):
    tmp = ROOM + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(room, f, indent=1)
    os.replace(tmp, ROOM)


def is_open(room):
    return bool(room) and room.get("open") and time.time() < room["closes"]


HELLO_SHOWN = 20          # seconds the welcome banner covers the bottom of the live page (the voice may say it later)
REWIND_SHOWN = 20         # seconds a finished rewind stays in the score, so every screen sees how it ended
REWIND_LONGEST = 90       # a rewind still "running" after this was cut off: the next turn tries again


def rewind_of(events):
    """The newest burst's rewind, for the screens: while the Tree goes back, and for a short while after.
    Only what is in the score: which checkpoint, since when, how long it took and the files' fingerprint."""
    for e in reversed(events[-8:]):
        if e.get("ok") or e.get("kind") == "note" or not e.get("rewind_from"):
            continue
        since = time.time() - e["rewind_from"]
        going = bool(e.get("rewinding"))
        if (going and since > REWIND_LONGEST) or (not going and since - (e.get("restore_s") or 0) > REWIND_SHOWN):
            return None
        return {"id": e["rewind_from"], "rewinding": going, "since": round(max(0, since), 1),
                "checkpoint": e.get("checkpoint") or "", "restored": e.get("restored"),
                "restore_s": e.get("restore_s"), "fingerprint": e.get("fingerprint") or "", "tries": e.get("restore_tries"),
                "undid": e.get("undid") or 0, "shot": shot_of(e), "reason": e.get("reason") or ""}
    return None


def shot_of(e):
    """The photo of a burst, when it is still kept (a wipe takes a party's photos away)."""
    name = os.path.basename(e.get("shot") or "")
    return name if name and os.path.isfile(os.path.join(SHOTS, name)) else ""


def last_burst(events):
    """The newest real burst, with its photo, for a visitor who has seen none yet. Only what the score says."""
    for e in reversed(events):
        if e.get("ok") or e.get("kind") == "note" or e.get("rewinding"):
            continue
        return {"t": e.get("rewind_from") or 0, "when": e.get("t", ""), "name": e.get("name", ""),
                "reason": e.get("reason", ""), "shot": shot_of(e), "survived": e.get("survived"),
                "restored": e.get("restored"), "restore_s": e.get("restore_s"),
                "fingerprint": e.get("fingerprint") or "", "undid": e.get("undid") or 0}
    return None


def game():
    """The score the Keeper keeps for every round, party or not."""
    try:
        s = json.load(open(STATE, encoding="utf-8"))
        bursts = {}
        for e in s["events"]:
            if e.get("city") and not e["ok"]:
                bursts[e["city"]] = bursts.get(e["city"], 0) + 1
        top = sorted(bursts.items(), key=lambda kv: -kv[1])[:5]
        # "stuck" is true while the Tree is being rewound, and after a rewind that did not work.
        return {"round": s["round"], "hits": s["hits"], "record": s["record"], "stuck": bool(s.get("stuck")),
                "cities": [{"city": c, "bursts": n} for c, n in top], "rewind": rewind_of(s["events"])}
    except Exception:
        return {"round": 1, "hits": 0, "record": 0, "stuck": False, "rewind": None}


def run_turn(*args):
    r = subprocess.run([sys.executable, os.path.join(HERE, "turn.py"), *args],
                       capture_output=True, text=True, timeout=420)
    with open(os.path.join(DATA, "turn.log"), "a", encoding="utf-8") as log:   # same log as the AI's own turns
        log.write(r.stdout + r.stderr)
    return r


def current():
    """The room, if a party is on. A party that ran out of time is closed here like any other,
    so the room keeps nothing about its guests and the party's page comes off the Tree."""
    with LOCK:
        room = load()
        if room and room.get("open") and time.time() >= room["closes"]:
            close_room()
            room = load()
        room = room if is_open(room) else None
        voice.party(room["opened"] if room else None)     # a party closed anywhere is forgotten by the voice too
        return room


def recover():
    """The web server starts. A wish that was being built when it stopped still gets its ending."""
    current()
    with LOCK:
        room = load()
        if not room or room.get("status") == "idle":
            return
        b = room.get("building") or {}
        if not is_open(room) or not b:
            room["status"], room["building"] = "idle", None
            save(room)
            return
    threading.Thread(target=pick_up, args=(room["opened"], b), daemon=True).start()


def pick_up(opened, b):
    """After a restart. The turn may have outlived the server: wait for it, then read what it wrote down."""
    waited = 0
    while turn.locked() and waited < 420:
        time.sleep(2)
        waited += 2
    name, text, last = b.get("player", ""), b.get("wish", ""), None
    try:
        last = result_of(name, text, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(b.get("t", 0))))
    except Exception as e:
        print("after the restart: could not read the score (%s)" % repr(e)[:200], flush=True)
    write_down(opened, name, last or {"kind": "miss", "player": name, "wish": text, "t": time.time(),
                                      "why": "The Keeper was restarted. Try again."})


def forget(hit_list=True):
    """The host wiped the guest book. The room and the hit list forget the guests too."""
    with LOCK:
        current()                  # a party that ran out is closed first
        room = load()
        if room:
            room.pop("welcome", None)
            room.pop("ears", None)     # the names the voice counted recordings by
            if not is_open(room):
                room.pop("sign", None)         # a chore puts a guest's name on it
                room["players"], room["last"], room["building"] = [], None, None
            save(room)
        voice.forget()             # and no spoken line with a guest's name is kept, nor one made from before now
    if hit_list:
        turn.owe_forget()          # if this is cut off, the next lone turn or the next start of the server does it
        threading.Thread(target=run_turn, args=("--forget",), daemon=True).start()


def forget_again():
    """The web server starts: a wipe of the hit list that was cut off is done now."""
    if turn.forget_owed() and not current():          # never in the middle of a party: the next lone turn does it then
        threading.Thread(target=run_turn, args=("--forget",), daemon=True).start()


# ---- the host -----------------------------------------------------------

def open_room(sign=None, picture=None, tz=None, done=None):
    """Start a party. The piñata is rewound first, so the party gets a fresh one.
    `done` is the name of a finished chore: then the party starts on the page that chore got ready.

    The host may say what the party celebrates. Those words go on the sign, and they are what must stay readable.
    """
    import chore                       # chore.py uses this file, so it is read only when it is needed
    ready = chore.record(done) if done else None
    if ready:
        sign, picture = ready["sign"], ready["picture"]
    chore.pause()                      # a chore that is on the Tree lets go of it: a party always comes first
    try:
        return start_party(sign, picture, tz, done if ready else None)
    finally:
        chore.unpause()


def start_party(sign, picture, tz, done):
    with LOCK:
        room = load()
        if is_open(room):
            return room
        if room and room.get("open"):
            close_room()               # the last party ran out without Close: it is closed like any other
        if undressing is not None:
            undressing.join()          # the last party's page comes off before this one goes on
        sign = " ".join("".join(c for c in (sign or "") if c.isprintable() and c not in "<>").split())[:SIGN_CHARS]
        picture = picture if picture in PICTURES else "tree"
        try:
            off = max(-840, min(840, int(tz)))     # the host's clock, in minutes from UTC
        except (TypeError, ValueError):
            off = 0
        run_turn("--undress")          # a party that ran out without Close may still be on the Tree
        run_turn("--reset", "round ended early: a party started")
        if sign and (done or (sign, picture) != ("Merry Christmas", "tree")):
            if run_turn("--dress", sign, "--emoji", PICTURES[picture], *(["--with-chore", done] if done else [])).returncode != 0:
                sign = ""                      # the tree could not be dressed: the party plays on the Christmas page
        else:
            sign = ""
        room = {"open": True, "code": "".join(secrets.choice(LETTERS) for _ in range(4)),
                "sign": sign or "Merry Christmas", "picture": PICTURES[picture if sign else "tree"], "dressed": bool(sign),
                "opened": time.time(), "closes": time.time() + ROOM_HOURS * 3600,
                "day": time.strftime("%Y-%m-%d", time.gmtime(time.time() - off * 60)),   # one party, one day: the host's
                "players": [], "turn": 0, "status": "idle", "building": None,
                "last": None, "wishes_used": 0}
        if done:                       # each person the chore wrapped a gift for gets it when they join
            import chore
            room["gifts"] = {guests.key(g["name"]): g["id"] for g in chore.record(done)["gifts"]}
        save(room)
        return room


def close_room():
    global undressing
    with LOCK:
        room = load()
        if room:
            was_open, was_dressed = room.get("open"), room.get("dressed")
            room["open"] = False
            # A closed room keeps nothing about its guests. The guest book is the only memory.
            room["players"], room["last"], room["building"], room["status"] = [], None, None, "idle"
            room.pop("welcome", None)
            room.pop("ears", None)
            room.pop("gifts", None)
            save(room)
            voice.forget()             # nor any line the big screen said about them
            if was_open:
                # The party's page comes off the Tree, without making the host wait. A dressed party gets the
                # Christmas tree back. A plain one ends its round: nobody else adds to a party's page.
                undressing = threading.Thread(target=run_turn, daemon=True,
                                              args=("--undress",) if was_dressed else ("--reset", "the party is over"))
                undressing.start()


def skip():
    """The host passes over the player whose turn it is. For someone who wandered off."""
    with LOCK:
        room = load()
        if not is_open(room):
            raise Refused("The room is closed.")
        if room["status"] != "idle":
            raise Refused("Wait: the AI is still building.")
        current = whose_turn(room)
        if current:
            room["turn"] = (room["players"].index(current) + 1) % len(room["players"])
            save(room)


# ---- the players --------------------------------------------------------

def locate(player_id, city):
    """Find the player's city on the map. Runs beside the join, so joining never waits for it."""
    place = places.find(city)
    with LOCK:
        room = load()
        me = next((p for p in (room or {}).get("players", []) if p["id"] == player_id), None)
        if me:
            if place and place["lat"] is not None:
                me["city"], me["place"] = place["name"], {k: place[k] for k in ("lat", "lon", "tz")}
            elif place:
                me["city"] = place["name"]      # the town could not be looked up right now: its name stays, with no light
            else:
                me["city"] = ""      # not a place we could find: no light on the map
            hello = room.get("welcome")
            if hello and hello.get("name") == me["name"]:
                hello["city"] = me["city"]      # the big screen's greeting shows the same
            save(room)
            if place and place["lat"] is not None and me.get("book", me["name"]):
                guests.set_city(me.get("book", me["name"]), place["name"])     # the book keeps a town it found, never raw typing


def join(code, name, city=None, who=None, caller=""):
    with LOCK:
        now = time.time()
        # Wrong codes are counted for each caller, so one stranger cannot lock the friends out.
        for k in list(bad_joins):
            bad_joins[k] = [t for t in bad_joins[k] if now - t < 60]
            if not bad_joins[k]:
                del bad_joins[k]
        if (caller and len(bad_joins.get(caller, [])) >= 10) or sum(len(v) for v in bad_joins.values()) >= 60:
            raise Refused("Too many wrong codes. Wait a minute.")
        room = load()
        if not is_open(room) or (code or "").strip().upper() != room["code"]:
            bad_joins.setdefault(caller, []).append(now)
            raise Refused("That code does not open a room.")
        # A first name only: the first word of what was typed.
        parts = "".join(c for c in (name or "") if c.isprintable() and c not in "<>").split()
        name = parts[0][:16] if parts else ""
        if not name:
            raise Refused("Type a name first.")
        if len(room["players"]) >= MAX_PLAYERS:
            # A seat taken by a join that never came back to look at the room is given away.
            current = whose_turn(room)
            room["players"] = [p for p in room["players"] if p.get("polled") or now - p["seen"] < 30]
            room["turn"] = room["players"].index(current) if current in room["players"] else 0
        if len(room["players"]) >= MAX_PLAYERS:
            raise Refused("The room is full.")
        # The guest book knows returning guests: who they are and where they live need not be typed again.
        # What was typed in the city box goes in the book only after it was found to be a place (see locate).
        who, typed = guests.clean_who(who), places.clean(city)
        # A name already in the room gets a number: "Maya 2" is someone else. The book is not asked about her,
        # so she is never greeted with the first Maya's visits, and nothing of hers is written under that name.
        taken = {p["name"].lower() for p in room["players"]}
        base, n = name, 2
        while name.lower() in taken:
            name = "%s %d" % (base[:13], n)
            n += 1
        if name == base:
            card = guests.came(name, who, "", room.get("sign", "Merry Christmas"), room.get("day"))
        else:
            card = {"name": name, "who": who, "city": "", "back": False, "visits": 0}
        who, city = card["who"], typed or places.clean(card["city"])
        player = {"id": secrets.token_urlsafe(12), "name": name, "seen": now, "wins": 0,
                  "book": base if name == base else "", "named": base}
        if who:
            player["who"] = who
        if city:
            player["city"] = city
        gift = (room.get("gifts") or {}).get(guests.key(base)) if name == base else None
        if gift:
            player["gift"], card["gift"] = gift, True
        room["welcome"] = dict(card, name=name, t=now, city=city or "")        # the big screen greets them
        room["players"].append(player)
        save(room)
    if city:
        threading.Thread(target=locate, args=(player["id"], city), daemon=True).start()
    return {"token": player["id"], "name": name}


def ai_resting():
    """True while the house builds the wishes because the AI cannot be asked. The screens say so."""
    return os.environ.get("BURST_DECORATOR") == "house" or bool(decorators.resting() or decorators.allowance_out())


def here(player):
    return time.time() - player["seen"] < AWAY_AFTER


def whose_turn(room):
    """The next player in line who is still here. Players who left are skipped."""
    players = room["players"]
    for step in range(len(players)):
        p = players[(room["turn"] + step) % len(players)]
        if here(p):
            return p
    return None


def describe(room, me=None):
    """What a phone or the host screen needs to draw the room."""
    current = whose_turn(room) if room["status"] == "idle" else None
    out = {"open": True, "status": room["status"], "building": room["building"], "last": room["last"],
           "turn_name": current["name"] if current else None,
           "your_turn": bool(me and current and current["id"] == me["id"]),
           "you": me["name"] if me else None,
           "players": [{"name": p["name"], "wins": p["wins"], "here": here(p), "city": p.get("city", ""),
                        "who": p.get("who", ""),
                        "place": p.get("place"),
                        "turn": bool(current and current["id"] == p["id"])} for p in room["players"]],
           "memory": bool(memory.base()), "sign": room.get("sign", "Merry Christmas"), "picture": room.get("picture", ""),
           "wishes_left": MAX_WISHES - room["wishes_used"], "ai_resting": ai_resting(),
           "minutes_left": max(0, int((room["closes"] - time.time()) / 60)),
           "voice": voice.ready()}
    if me:
        out["gift"] = "/gift/" + me["gift"] if me.get("gift") else ""
        # This guest may say a wish out loud instead of typing it
        out["ear"] = (voice.can_listen() and ears(room, me).get("n", 0) < MAX_LISTENS_EACH
                      and room.get("listens", 0) < MAX_LISTENS)
    out.update(game())
    return out


def view(token):
    """A player's phone asks what is going on. This also counts as a sign of life."""
    with LOCK:
        room = current()
        if not room:
            return None
        me = next((p for p in room["players"] if p["id"] == token), None)
        if not me:
            return None
        me["seen"], me["polled"] = time.time(), True
        save(room)
        return describe(room, me)


def away():
    """What Burst did by itself in the last day, for its host. Counted from the score, by plain code."""
    try:
        events = json.load(open(STATE, encoding="utf-8"))["events"]
    except Exception:
        return ""
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 86400))
    alone = [e for e in events if e.get("kind") != "note" and not turn.guest_turn(e) and not e.get("player") and e.get("t", "") >= since]
    burst = [e for e in alone if not e.get("ok")]
    say = []
    if alone:
        many = "at least " if len(events) >= 400 and events[0].get("t", "") >= since else ""      # the score keeps the newest 400
        say.append("In the last day I decorated the page %s%d times by myself." % (many, len(alone)))
        if burst:
            back = sum(1 for e in burst if e.get("restored"))
            say.append("%d broke it, and I put the whole computer back %s." % (
                len(burst), "every time" if back == len(burst) else "%d times" % back) if len(burst) > 1 else
                "One broke it, and %s." % ("I put the whole computer back" if back else "the rewind did not work"))
    out = decorators.allowance_out()
    if out:
        say.append("My AI allowance ran out on %s. Only you can top it up. Until then I work from the house’s own party box." % guests.nice_day(out))
    return " ".join(say)


def host_view():
    with LOCK:
        room = current()
        if not room:
            return {"open": False, "ai_resting": ai_resting(), "away": away(), "tastes": taste.cards()[:60]}
        out = describe(room)
        out["code"] = room["code"]
        if room.get("welcome") and time.time() - room["welcome"]["t"] < HELLO_SHOWN:
            out["welcome"] = room["welcome"]
        return out


def wish(token, text):
    """A player's turn: they say what to add, and the AI starts building it."""
    with LOCK:
        room = load()
        if not is_open(room):
            raise Refused("The room is closed.")
        me = next((p for p in room["players"] if p["id"] == token), None)
        if not me:
            raise Refused("You are not in this room.")
        me["seen"] = time.time()
        if room["status"] != "idle":
            raise Refused("Wait: the AI is still building.")
        current = whose_turn(room)
        if not current or current["id"] != me["id"]:
            raise Refused("It is not your turn.")
        text = " ".join("".join(c for c in (text or "") if c.isprintable()).split())[:WISH_CHARS]
        if not text:
            raise Refused("Say what to add first.")
        if room["wishes_used"] >= MAX_WISHES:
            raise Refused("This party has used all its wishes.")
        room["wishes_used"] += 1
        room["status"] = "working"
        room["building"] = {"player": me["name"], "wish": text, "t": time.time()}
        save(room)
    # Only a town that was found on the map goes on with the wish, never raw typing.
    city = me.get("city", "") if me.get("place") else ""
    threading.Thread(target=play, args=(me["id"], me["name"], text, city, room["opened"]), daemon=True).start()


def hint(token, text):
    """Before hitting, the player whose turn it is may ask the piñata's memory about a wish."""
    with LOCK:
        room = load()
        if not is_open(room):
            raise Refused("The room is closed.")
        me = next((p for p in room["players"] if p["id"] == token), None)
        if not me:
            raise Refused("You are not in this room.")
        current = whose_turn(room) if room["status"] == "idle" else None
        if not current or current["id"] != me["id"]:
            raise Refused("It is not your turn.")
        text = " ".join("".join(c for c in (text or "") if c.isprintable()).split())[:WISH_CHARS]
        if not text:
            raise Refused("Say what to add first.")
        now = time.time()
        if room.get("hints_used", 0) >= MAX_HINTS or now - me.get("asked", 0) < 2:
            raise Refused("The memory needs a rest. Just hit it!")
        me["asked"] = me["seen"] = now
        room["hints_used"] = room.get("hints_used", 0) + 1
        save(room)
    return memory.odds(text) or {"seen": 0, "burst": 0, "like": []}


def result_of(name, text, started):
    """What the Keeper wrote down for this wish since `started`: a hit, a burst, or nothing (None)."""
    events = json.load(open(STATE, encoding="utf-8"))["events"]
    mine = [e for e in events if e.get("player") == name and e.get("wish") == text and e["t"] >= started]
    if not mine:
        return None
    e = mine[-1]
    return {"kind": "hit" if e["ok"] else "burst", "player": name, "wish": text, "t": time.time(),
            "name": e["name"], "hit": e["hit"], "round": e["round"], "reason": e.get("reason", ""),
            "shot": e.get("shot", ""), "restore_s": e.get("restore_s"), "restored": e.get("restored"),
            "survived": e.get("survived"), "memory": e.get("memory"), "city": e.get("city", ""),
            "house": bool(e.get("fallback")), "keep": e.get("keep", ""), "undid": e.get("undid") or 0}


def write_down(opened, name, last, player_id=None):
    """The end of a wish: the guest book, the win, whose turn is next, and what the screens say."""
    send = None
    with LOCK:
        room = load()
        if not room or not room.get("open") or room.get("opened") != opened:
            return          # that party is over: nothing of it is written into a room that opened after it
        players = room["players"]
        index = next((i for i, p in enumerate(players)
                      if (p["id"] == player_id if player_id else p["name"] == name)), None)
        if index is not None and last["kind"] != "miss" and players[index].get("book", name):
            try:
                me = players[index]
                # Only a town that was found on the map goes on with the gift, never raw typing.
                send = guests.brought(me.get("book", name), me.get("who", ""), me.get("city", "") if me.get("place") else "",
                                      room.get("sign", "Merry Christmas"), last["wish"], last.get("name", ""),
                                      last["kind"] == "hit", room.get("day"), later=True)
            except Exception as e:
                print("guest book: could not write (%s)" % repr(e)[:200], flush=True)
        if index is not None:
            if last["kind"] == "burst":
                players[index]["wins"] += 1     # the one who breaks it wins
            if last["kind"] != "miss":
                room["turn"] = (index + 1) % len(players)   # a miss means the same player goes again
        room["status"] = "idle"
        room["building"] = None
        if last["kind"] != "miss":
            up = whose_turn(room)
            last["next"] = up["name"] if up else ""
        room["last"] = last
        save(room)
    if send:                                  # the Pinecone copy, after the room's lock: it can be slow
        try:
            send()
        except Exception as e:
            print("guest book: could not send to the memory (%s)" % repr(e)[:200], flush=True)


def play(player_id, name, text, city="", opened=None):
    """Runs one real turn for a wish, then writes down what happened."""
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    last = {"kind": "miss", "player": name, "wish": text, "t": time.time(),
            "why": "The AI could not build that. Try again."}
    try:
        said = ""
        try:
            said = run_turn("--wish", text, "--player", name, *(["--city", city] if city else [])).stdout
        except subprocess.TimeoutExpired:
            print("party turn ran out of time", flush=True)     # its burst may still be written down: look
        if "STUCK" in said:
            last["why"] = "The page is still being put back. Try again in a minute."
        elif "NO CONTEST" in said:
            last["why"] = ("The page could not be checked, so the Tree went back to the start of the round. "
                           "Nobody won. Send your wish again.")
        elif "WAKING" in said:
            last["why"] = "The page could not be checked just then (the Tree may have been waking up), so that one did not count. Send it again."
        last = result_of(name, text, started) or last
    except Exception as e:
        last["why"] = "Something went wrong on the Keeper. Try again."
        print("party turn failed:", repr(e)[:200], flush=True)
    write_down(opened, name, last, player_id)


# ---- the voice ----------------------------------------------------------
# The big screen says what happens, for the guests who cannot read the screen well, and a guest may say a
# wish instead of typing it. Every line is made here from what the room knows: no screen and no guest can
# make the voice say words of their own choosing, except the wish they typed or said, which is on the screen anyway.

def found_city(room, name):
    """The town of the player with this name, only if it was found on the map (never raw typing)."""
    p = next((p for p in room.get("players", []) if p["name"] == name), None)
    return p.get("city", "") if p and p.get("place") else ""


def bare(text, most=WISH_CHARS):
    """A wish as it is said aloud: no full stop at the end, not too long, cut at a word."""
    text = " ".join((text or "").split()).rstrip(".!?;:, ")
    if len(text) > most:
        text = text[:most].rsplit(" ", 1)[0] + "..."
    return text


# What a guest says they are to the host. These are said as "the granddaughter"; anything else is said as typed.
KIN = set("""granddaughter grandson grandchild grandkid daughter son child kid sister brother sibling cousin niece nephew
aunt aunty auntie uncle mother mum mom mummy mommy father dad daddy papa parent wife husband partner spouse fiance
fiancee girlfriend boyfriend friend neighbour neighbor colleague coworker classmate schoolmate roommate flatmate
teacher student boss godchild goddaughter godson godmother godfather stepdaughter stepson stepmother stepfather
grandmother grandfather grandma grandpa granny grandad granddad carer caregiver nurse helper""".split()) | {
    "best friend", "old friend", "family friend", "school friend", "work friend", "next door neighbour",
    "great granddaughter", "great grandson", "great-granddaughter", "great-grandson", "son-in-law",
    "daughter-in-law", "mother-in-law", "father-in-law", "sister-in-law", "brother-in-law"}
NOT_KIN = {"me", "i", "myself", "nobody", "no one", "none", "no", "nothing", "guest", "unknown", "idk", "na", "n/a",
           "-", "?", "x", "yes", "ok", "test"}


OWNERS = ("my", "your", "the", "a", "an", "his", "her", "their", "our")
JOINS = ("from", "of", "to", "and", "or", "with", "at", "in", "for", "&")


def relation(who):
    """What a guest is to the host, as it is said aloud, so the line never sounds odd:
    "Granddaughter", "her daughter"         -> "the granddaughter", "the daughter"
    "a friend from work", "the host"         -> "the friend from work", "the host"
    "granddaughter of Rose", "Maya’s cousin" -> said as typed
    "Maya" (a name alone), "me", "from work" -> nothing: only the name and the town are said."""
    words = bare(who, 24).split()
    owned = False
    while words and words[0].lower() in OWNERS:
        words, owned = words[1:], True
    while words and words[-1].lower() in OWNERS + JOINS:        # an answer cut short ends on a whole thought
        words = words[:-1]
    said = " ".join(words)
    if not said or said.lower() in NOT_KIN or words[0].lower() in JOINS:
        return ""
    if said.lower() in KIN:
        return "the " + said.lower()
    if owned:
        first = words[0]
        if first.lower() in KIN or first.lower() in ("best", "old", "school", "work", "family", "next", "great"):
            said = first.lower() + said[len(first):]
        return "the " + said
    if len(words) == 1 and said[:1].isupper():
        return ""                                               # a name on its own says nothing about who they are
    return said


def about_guest(who, city):
    """ "the granddaughter from Pune", "granddaughter of Rose, from Pune", "the neighbour", "from Pune" or nothing."""
    rel = relation(who)
    if rel and city:
        plain = rel.startswith("the ") and " from " not in rel             # "the friend from work, from Pune"
        return "%s%s from %s" % (rel, "" if plain else ",", city)
    return rel or ("from " + city if city else "")


def spoken_day(day, this_year=""):
    """ "28 Dec 2026" as it is said: "28 December", with the year only when it is not this year's."""
    try:
        t = time.strptime(day, "%d %b %Y")
        return time.strftime("%d %B", t).lstrip("0") + ("" if str(t.tm_year) == this_year[:4] else " %d" % t.tm_year)
    except (TypeError, ValueError):
        return day or "an earlier day"


def same_moment(a, b):
    try:
        return abs(float(a) - float(b)) < 0.001
    except (TypeError, ValueError):
        return False


def line(about, t):
    """What the big screen says about one moment of the party: a guest walking in ("welcome"), a wish being
    built ("building"), or how it ended ("last"). `t` names the moment, so an old one is never said again
    once it has passed. Raises Refused when there is nothing to say about it."""
    with LOCK:
        room = current()
        if not room:
            raise Refused("No party is on.")
        if about == "welcome":
            w = room.get("welcome")
            if not w or time.time() - w["t"] >= 45 or not same_moment(w["t"], t):
                raise Refused("Nothing to say.")
            gift = " There is a gift for you, on your phone." if w.get("gift") else ""
            who = about_guest(w.get("who", ""), found_city(room, w["name"]))
            town_only = who.startswith("from ")
            who = (" " if town_only else ", ") + who if who else ""      # "Ada from Pune", "Ada, the aunt from Pune"
            if w.get("back"):
                then = (" brought %s." % bare(w["last_wish"])) if w.get("last_wish") else (" came to %s." % bare(w.get("last_party")))
                # "Ada from Pune is back!", never "Ada is back from Pune!" (she did not just come back from there).
                hello = "%s%s is back!" % (w["name"], who) if town_only else "%s is back%s!" % (w["name"], who)
                return "%s Last time, on %s, %s%s%s" % (hello, spoken_day(w.get("last_day"), room.get("day") or ""), w["name"], then, gift)
            return "Say hello to %s%s!%s" % (w["name"], who, gift)
        if about == "building":
            b = room.get("building")
            if room["status"] != "working" or not b or not same_moment(b["t"], t):
                raise Refused("Nothing to say.")
            city = found_city(room, b["player"])
            return "%s%s wishes for %s!" % (b["player"], " from " + city if city else "", bare(b["wish"]))
        if about == "last":
            last = room.get("last")
            if not last or last.get("kind") not in ("hit", "burst") or not same_moment(last["t"], t):
                raise Refused("Nothing to say.")
            up = (" %s, your turn!" % last["next"]) if last.get("next") else ""     # for a guest who cannot read the screen
            if last["kind"] == "hit":
                return "It held! That was hit number %s.%s" % (last.get("hit", ""), up)
            back = ("The rewind did not work this time." if last.get("restored") is False else
                    "The whole computer went back in time in %d seconds." % max(1, round(last["restore_s"]))
                    if last.get("restore_s") else "The whole computer went back in time.")
            return "Boom! %s's wish burst the page. %s wins the round! %s%s" % (last["player"], last["player"], back, up)
    raise Refused("Nothing to say.")


def joined(words):
    words = [w for w in words if w]
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1] if words else ""


def recap():
    """The party so far, as the big screen says it: who came and from where, the wishes, the bursts, and
    the rewinds of the Tree's Sprite. Made from the Keeper's own score, with no AI."""
    with LOCK:
        room = current()
        if not room:
            raise Refused("No party is on.")
        players = [dict(p) for p in room["players"]]
        sign, opened = room.get("sign", "Merry Christmas"), room["opened"]
        cities = []
        for p in players:
            c = found_city(room, p["name"])
            if c and c not in cities:
                cities.append(c)
    since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(opened))
    try:
        events = json.load(open(STATE, encoding="utf-8"))["events"]
    except Exception:
        events = []
    # This party's turns only: by its guests, since it opened. A turn whose player left is still counted, and
    # so is one whose name the host's wipe took off (it has no name or wish to say any more).
    mine = [e for e in events if turn.guest_turn(e) and e.get("kind") != "note" and e.get("t", "") >= since]
    held = [e for e in mine if e.get("ok")]
    bursts = [e for e in mine if not e.get("ok")]
    say = ["What a party! %s!" % bare(sign)]
    if not players:
        say.append("Nobody has joined yet. Scan the code to come in!")
    else:
        say.append("%d %s came%s." % (len(players), "friend" if len(players) == 1 else "friends",
                                      ", from " + joined(cities[:5]) if cities else ""))
    if not mine:
        say.append("Nobody has made a wish yet. Who goes first?")
    else:
        say.append("You made %d %s. The page held %d of them%s." % (
            len(mine), "wish" if len(mine) == 1 else "wishes", len(held),
            ", and never burst" if not bursts else " and burst %s" % ("once" if len(bursts) == 1 else "twice" if len(bursts) == 2 else "%d times" % len(bursts))))
        who = [e for e in bursts if e.get("player") and e.get("wish")][:3]
        whom = ["%s burst it, asking for %s." % (e["player"], bare(e["wish"], RECAP_WISH)) for e in who]
        say.extend(whom)
        secs = [float(e["restore_s"]) for e in bursts if e.get("restore_s") and e.get("restored") is not False]
        if secs:
            say.append("%s, the whole computer went back in time, in about %d seconds." % (
                "Each time" if len(secs) > 1 else "Then", max(1, round(sum(secs) / len(secs)))))
        failed = len([e for e in bursts if e.get("restored") is False and not e.get("rewinding")])
        if failed:
            say.append("Once, the rewind did not work." if failed == 1 else "%d rewinds did not work." % failed)
    if players:
        say.append("Thank you for coming, %s!" % joined([p["name"] for p in players][:8]))
    # One line at most: who burst it goes first, from the last, when the party was long.
    while len(" ".join(say)) > voice.LINE_CHARS and whom:
        say.remove(whom.pop())
    return " ".join(say)


def ears(room, me):
    """How often this guest has said a wish at this party. Kept by name, so joining again starts nothing over."""
    return room.get("ears", {}).get(ear_key(me), {})


def ear_key(me):
    """Recordings are counted by the name typed, so joining again (as "Maya 2") starts nothing over."""
    return (me.get("named") or me.get("book") or me["name"]).lower()


def ear_check(room, token):
    """The guest with this token, if they may send a recording now. Raises Refused with the reason."""
    if not is_open(room):
        raise Refused("The room is closed.")
    me = next((p for p in room["players"] if p["id"] == token), None)
    if not me:
        raise Refused("You are not in this room.")
    current = whose_turn(room) if room["status"] == "idle" else None
    if not current or current["id"] != me["id"]:
        raise Refused("It is not your turn.")
    mine = ears(room, me)
    if mine.get("n", 0) >= MAX_LISTENS_EACH or room.get("listens", 0) >= MAX_LISTENS:
        raise Refused("That is enough talking for this party. Type your wish instead.")
    if time.time() - mine.get("t", 0) < LISTEN_GAP:
        raise Refused("One moment, then try again.")
    return me


def may_listen(token):
    """Asked before a recording is even read, so a stranger cannot make the Keeper take in big uploads."""
    with LOCK:
        ear_check(load(), token)


def spoke(n):
    """The big screen is about to have Deepgram say n new characters: one party may only say so much."""
    with LOCK:
        room = load()
        if not is_open(room):
            raise voice.Quiet("No party is on.")
        if room.get("spoken", 0) + n > MAX_SPOKEN:
            raise voice.Quiet("The voice has said enough for this party.")
        room["spoken"] = room.get("spoken", 0) + n
        save(room)


def listen(token, audio, kind):
    """The player whose turn it is says their wish. The words come back to their phone to check, never
    straight onto the page. Each party and each guest may do this only so often: Deepgram costs money."""
    try:
        voice.usable(audio, kind)              # a recording Burst cannot use is refused before anything is counted
    except voice.Quiet as q:
        raise Refused(str(q))
    with LOCK:
        room = load()
        me = ear_check(room, token)
        now = time.time()
        mine = room.setdefault("ears", {}).setdefault(ear_key(me), {})
        mine["n"], mine["t"] = mine.get("n", 0) + 1, now
        room["listens"] = room.get("listens", 0) + 1
        me["seen"] = now
        save(room)
    try:
        return voice.listen(audio, kind)[:WISH_CHARS]
    except voice.Quiet as q:
        raise Refused(str(q))
