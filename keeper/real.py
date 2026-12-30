"""Make it real. Runs ON THE KEEPER.

A gift on a screen can become the plan for a real one, from a shop in its owner's own city:

  1. Burst looks at the map (OpenStreetMap) for real shops there: bakeries for a cake or a cookie, toy shops for a pet
     (a soft toy, never a live animal). A small shop comes before a chain.
  2. It picks one, says why, and writes the words the host could send to it.
  3. The host picks a shop and a limit, and says yes. That yes counts for that shop and that limit, once.
  4. A TEST payment is made ready, and the host pays it with their own hands, on Razorpay's test page. With no test key
     in Fly's connector it goes through Burst's own practice till.

It is a rehearsal, and every screen says so: no money moves, no shop hears from Burst, nothing is ordered. The amount is
the host's limit, because the map knows no prices. Burst can never pay: it makes a link, and only a person can use it.

What leaves this Sprite: the map service gets a city's rough spot and a kind of shop. Razorpay gets an amount and a random
word. Neither gets a name, a wish or an address. The key stays with Fly (a "Custom API" connector), never here, and before
its first use this file makes sure that it is a test key: Razorpay turns down one kind of link in test mode only.

A visitor on the public page may do the same for the made-up people. That always ends at the practice till, and nothing
of it is kept.
"""
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

import gifts
import guests
import housekit
import places
import taste
import turn

RUPEES = ("₹", (300, 500, 1000))
EURO = set("Dublin Paris Amsterdam Brussels Berlin Vienna Rome Madrid Lisbon Athens Helsinki Luxembourg Bratislava Ljubljana Zagreb Riga Vilnius Tallinn Malta".split())
AMERICA = set("New_York Detroit Chicago Denver Phoenix Los_Angeles Anchorage Honolulu Boise".split())
SHOWN = 3                       # shops to choose from
FRESH = 30 * 86400              # a city's shops are asked for once a month
NONE_FRESH = 600                 # "no shop there" is only believed for ten minutes
MAPS = ["https://overpass.private.coffee/api/interpreter", "https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"]
GATEWAY_LIST = "http://sprite.internal/v1/gateway/list?provider=custom_api"
LINKS = 20                      # Razorpay allows 30 test links for one business: some are left for a second try
LINK_MINUTES = 30

SHOPS = {"sweet": {"bakery": "a bakery", "pastry": "a cake shop", "confectionery": "a sweet shop"},
         "toy": {"toys": "a toy shop", "gift": "a gift shop"}}
# Words on a taste card that a baker must know about.
FOODS = taste.FOODS

EATEN = "[\U0001F383\U0001F336\U0001F32D-\U0001F330\U0001F33D\U0001F344-\U0001F37F\U0001F950-\U0001F96F\U0001F9C0-\U0001F9CB\U0001FAD0-\U0001FADC]"       # pictures of things to eat and drink

LOCK = threading.RLock()        # one plan at a time: the host's
MAP_LOCK = threading.Lock()     # one question to the map at a time
SHELF_LOCK = threading.Lock()   # the shelf is written by one at a time
wipes = {"n": 0}                # how often the guest book was wiped since the server started
towns = {}                      # typed towns that were found, in memory only: {plain name: spot}
map_rests = {"until": 0.0}
till_state = {"at": 0.0, "base": None, "why": ""}
proven = {}                     # the connector's address -> True once its key was seen to be a test key


class Refused(Exception):
    """This cannot be done now. The message is shown to the person who asked."""


# ---- shops on the map ---------------------------------------------------------

def one_map(url, query, timeout):
    req = urllib.request.Request(url, urllib.parse.urlencode({"data": query}).encode(),
                                 {"User-Agent": "party-gift-finder/1.0", "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(3_000_000))


def ask_map(query):
    """One question to the map. The public map servers are often busy: a few tries, then a minute of rest."""
    end = time.time() + 26
    for url in MAPS:
        if time.time() > end - 3:
            break
        try:
            answer = one_map(url, query, min(8, end - time.time()))
            if "error" in str(answer.get("remark", "")):          # it ran out of time or memory: an empty list says nothing then
                raise ValueError("the map gave up")
            return answer["elements"]
        except Exception as e:
            print("real: the map did not answer (%s)" % (getattr(e, "code", None) or type(e).__name__), flush=True)
            time.sleep(1)
    map_rests["until"] = time.time() + 60
    raise Refused("The map does not answer right now. Try again in a minute.")


def tidy(text):
    return " ".join("".join(c for c in str(text or "") if c.isprintable() and c not in "<>").split())


def rows(elements, group, lat, lon):
    """What the map sent, as short rows. A name that shows up three times is a chain, even if nobody marked it as one."""
    named = [(e, tidy(e["tags"].get("name:en") or e["tags"].get("name"))) for e in elements if isinstance(e.get("tags"), dict)]
    often = Counter(name.lower() for _, name in named)
    out, seen = [], set()
    for e, name in named:
        t, at = e["tags"], e.get("center") or e
        if not 2 <= len(name) <= 48 or name.lower() in seen or t.get("shop") not in SHOPS[group] or e.get("type") not in ("node", "way", "relation"):
            continue
        seen.add(name.lower())
        out.append({"id": "%s/%d" % (e["type"], int(e["id"])), "name": name, "shop": t["shop"], "hours": bool(t.get("opening_hours")),
                    "site": bool(t.get("website") or t.get("contact:website") or t.get("phone") or t.get("contact:phone")),
                    "chain": often[name.lower()] > 2 or any(k.startswith("brand") for k in t),
                    "far": round((at.get("lat", lat) - lat) ** 2 + (at.get("lon", lon) - lon) ** 2, 5)})
    return sorted(out, key=lambda s: (s["chain"], -s["hours"] - s["site"], s["far"], s["name"]))[:40]


def shelf():
    return os.path.join(turn.DATA, "shops.json")


def kept():
    try:
        return json.load(open(shelf(), encoding="utf-8"))
    except Exception:
        return {}


def write(where, data):
    tmp = "%s.%d.%d.tmp" % (where, os.getpid(), threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(tmp, where)


def shops(spot, group):
    """The shops of one kind in one city, from the map or from what the map said this month."""
    key, wipe = "%.1f,%.1f,%s" % (spot["lat"], spot["lon"], group), wipes["n"]
    fresh = lambda x: x and time.time() - x["t"] < (FRESH if x["shops"] else NONE_FRESH)
    old = kept().get(key)
    if fresh(old):
        return old["shops"]
    if time.time() < map_rests["until"] or not MAP_LOCK.acquire(timeout=30):
        if old and old["shops"]:
            return old["shops"]                       # last month's shops are better than none
        raise Refused("The map does not answer right now. Try again in a minute.")
    try:
        again = kept().get(key)                       # somebody else may have asked while this one waited
        if fresh(again):
            return again["shops"]
        if time.time() < map_rests["until"]:          # and the map may have asked for a rest since
            raise Refused("The map does not answer right now. Try again in a minute.")
        found = []
        for metres in (7000, 25000):                  # the middle of the city first, then all around it
            found = rows(ask_map('[out:json][timeout:8];nwr(around:%d,%.1f,%.1f)[shop~"^(%s)$"][name];out tags center 250;' % (
                metres, spot["lat"], spot["lon"], "|".join(SHOPS[group]))), group, spot["lat"], spot["lon"])
            if len(found) >= SHOWN:
                break
        with SHELF_LOCK:
            if wipes["n"] == wipe:                    # the guest book was wiped while the map was thinking: write nothing down
                write(shelf(), dict(kept(), **{key: {"t": time.time(), "shops": found}}))
        return found
    except Refused:
        if old and old["shops"]:
            return old["shops"]
        raise
    finally:
        MAP_LOCK.release()


def ranked(found, gift):
    """The shops for this gift, the best first: right for the thing, small, and easy to reach."""
    word = {"cake": r"cake|patisserie|pastel|pastry", "cookie": r"cookie|biscuit|bak", "pet": r"toy|play|kid"}[gift["kind"]]
    first = {"cake": ("pastry", "bakery"), "cookie": ("bakery", "pastry"), "pet": ("toys",)}[gift["kind"]]
    return sorted(found, key=lambda s: (s["chain"], -(2 * (s["shop"] in first) + bool(re.search(word, s["name"], re.I)) + s["hours"] + s["site"])))


def reason(s, group):
    more = [] if s["chain"] else ["not a chain, as far as the map knows"]
    more += ["its opening hours are on the map"] if s["hours"] else ["the map says how to reach it"] if s["site"] else []
    return SHOPS[group][s["shop"]].capitalize() + "".join(", " + m for m in more)


def warm():
    """The made-up people's shops are looked up before the first visitor asks."""
    def go():
        for g in taste.EXAMPLE.values():
            for group in SHOPS:
                try:
                    shops(places.find(g["city"]), group)
                except Exception as e:
                    print("real: could not look ahead (%s)" % type(e).__name__, flush=True)
    threading.Thread(target=go, daemon=True).start()


def forget():
    """The guest book was wiped. Which cities were looked up says where guests live, so only the made-up people's stay."""
    spots = ["%.1f,%.1f," % (p["lat"], p["lon"]) for p in (places.find(g["city"]) for g in taste.EXAMPLE.values())]
    with SHELF_LOCK:
        wipes["n"] += 1
        towns.clear()
        write(shelf(), {k: v for k, v in kept().items() if any(k.startswith(s) for s in spots)})


def find(city):
    """The spot of a city. A town that is not in the list is asked for once, not at every look."""
    key = places.plain(city)
    if key not in towns:
        spot = places.find(city)
        if not spot or spot["lat"] is None:
            return spot
        while len(towns) > 50:
            towns.pop(next(iter(towns)))
        towns[key] = spot
    return towns[key]


# ---- the till: Razorpay in test mode, through Fly's connector --------------------

def talk(base, method, path, body=None, timeout=20):
    """One call through Fly's gateway. (status, answer). Fly adds the key; this code never sees one."""
    req = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read(200_000) or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read(200_000) or b"{}")
        except Exception:
            return e.code, {}


def is_test_key(base):
    """Razorpay makes no UPI-only link in test mode, and says so. Only that answer lets this file go on. Were the key a real
    one, the link would be made: then it is cancelled at once, and the key is never used again."""
    code, answer = talk(base, "POST", "/payment_links", {"upi_link": True, "amount": 100, "currency": "INR", "description": "A check: is this a test key?"})
    error = answer.get("error") if isinstance(answer, dict) else None
    if code == 400 and isinstance(error, dict) and "test mode" in str(error.get("description")).lower():
        return True
    if re.fullmatch(r"plink_\w{6,30}", str((answer or {}).get("id"))):
        for _ in range(3):
            try:
                if talk(base, "POST", "/payment_links/%s/cancel" % answer["id"], {})[0] == 200:
                    break
            except Exception:
                pass                                  # whatever happens to this link, the key is a real one and is never used
        return False
    raise Refused("Razorpay did not say whether this is a test key (it answered %s)." % code)


def proof(base):
    """(is it a test key right now, why not). Somebody may put another key behind the same connector, so this is asked again before every link."""
    if proven.get(base) is False:
        return False, "The Razorpay key in the connector is not a test key, so I will not use it."
    try:
        proven[base] = is_test_key(base)
    except Exception as e:
        proven.pop(base, None)
        return False, str(e) if isinstance(e, Refused) else "Razorpay did not answer."
    return proven[base], "" if proven[base] else proof(base)[1]


def till():
    """(the connector's address, "") when a Razorpay TEST key is there, or (None, why not). why is "" with no connector."""
    if time.time() - till_state["at"] < 60:
        return till_state["base"], till_state["why"]
    base, why = None, ""
    try:
        with urllib.request.urlopen(GATEWAY_LIST, timeout=5) as r:
            for c in json.load(r).get("connections") or []:
                if c.get("provider") == "custom_api" and c.get("gateway_base_url") and "razorpay" in json.dumps(c).lower():
                    base = c["gateway_base_url"].rstrip("/")
    except Exception as e:
        print("real: could not list the connectors (%s)" % type(e).__name__, flush=True)
    if base and not proven.get(base):
        sure, why = proof(base)
        base = base if sure else None
    till_state.update(at=time.time(), base=base, why=why)
    return base, why


def links_made(add=0):
    where = os.path.join(turn.DATA, "till.json")
    try:
        n = int(json.load(open(where, encoding="utf-8"))["links"])
    except Exception:
        n = 0
    if add:
        write(where, {"links": n + add})
    return n + add


def new_link(base, rupees):
    code, a = talk(base, "POST", "/payment_links", {
        "amount": rupees * 100, "currency": "INR", "accept_partial": False, "description": "TEST from Burst. Nothing is ordered.",
        "reference_id": "test-" + secrets.token_hex(8), "expire_by": int(time.time()) + LINK_MINUTES * 60,
        "notify": {"sms": False, "email": False}, "reminder_enable": False})
    if code != 200 or not re.fullmatch(r"plink_\w{6,30}", str(a.get("id"))) or not re.fullmatch(r"https://rzp\.io/[\w/-]{4,60}", str(a.get("short_url"))) \
            or a.get("amount") != rupees * 100:
        print("real: no test link (%s)" % code, flush=True)
        raise Refused("Razorpay made no test link just now. Try again in a minute.")
    links_made(1)
    return {"id": a["id"], "url": a["short_url"]}


# ---- one plan -----------------------------------------------------------------

def path(gid):
    return gifts.place(gid + ".real")


def load(gid):
    try:
        return json.load(open(path(gid), encoding="utf-8"))
    except Exception:
        return {}


def save(gid, p):
    if gifts.load(gid):                               # a wipe may have come in between
        write(path(gid), p)


def owner(gift, mine):
    """The card of the person this gift is for: from the guest book, or a made-up one."""
    g = taste.find(gift["name"], guests.load() if mine else taste.EXAMPLE)
    return taste.card(g) if g else {"city": "", "avoid": []}


def thing(gift):
    """The gift as a shop could make it: no giant ones, and never a live animal."""
    if gift["kind"] == "pet":
        return "a soft toy " + (gifts.thing(gift["like"])[0] or "animal")
    return gift["what"].replace("giant ", "big ")


def money(tz):
    """The money of that city, and what the host may say yes to in it. A bakery in Leeds is not paid in rupees."""
    town = tz.split("/")[-1]
    return RUPEES if town in ("Kolkata", "Calcutta") else ("£", (10, 20, 30)) if town == "London" else ("€", (10, 20, 30)) if town in EURO \
        else ("$" if town in AMERICA else "US$", (10, 20, 40))


def words(gift, card):
    """(what the host could write to the shop, what was left out of it). {LIMIT} stands for the limit.

    Only foods go to a baker: that a guest is afraid of needles is nobody's business. What this file does not know as a
    food is never dropped in silence: the window shows it to the host. A clown has a picture, so that one is clearly no food."""
    if gift["kind"] == "pet":
        return "Hello! I am looking for %s, for %s. I can pay up to {LIMIT}. Do you have one?" % (thing(gift), gift["name"]), []
    avoid = [a for a in dict.fromkeys(card["avoid"] + gift.get("avoid", []))            # the card, and what the chore itself said ("no nuts please")
             if gifts.thing(a)[0] not in gifts.KINDS and not re.search(r"\b(?:gift|present)s?\b", a, re.I)]
    foods = [a for a in avoid if re.search(FOODS, a, re.I) or re.search(r"\b(?:fish|crab|chicken)\b", a, re.I) or any(re.search(EATEN, x) for x in housekit.read(a)[0])]       # "no chicken" is a food, "no chickens" may be a fear: the host is asked
    return "Hello! I would like %s, for %s. I can pay up to {LIMIT}. %sCan you make it?" % (
        thing(gift), gift["name"], "Please, no %s. " % " and no ".join(foods) if foods else ""), [a for a in avoid if a not in foods and (not housekit.read(a)[0] or re.search(r"\b(?:crab|chicken)s\b", a, re.I))]


def open_gift(gid, mine):
    gift = gifts.load(gid)
    if not gift or (gid[0] == "h") != mine:           # the host's gifts are the host's; the made-up ones are everybody's
        raise Refused("That gift is not here any more.")
    return gift


def choose(gift, mine, city=None):
    """The city, its best shops and the words. status "city" when nobody knows where this person lives."""
    card = owner(gift, mine)
    group, typed = "toy" if gift["kind"] == "pet" else "sweet", bool(mine and city)
    city = str(city)[:60] if typed else card["city"]
    say, unsaid = words(gift, card)
    p = {"status": "city", "city": "", "shops": [], "money": "", "limits": [], "limit": 0, "words": say, "unsaid": unsaid, "odd": [o for o in gift.get("odd", []) if o not in say.lower().split("{limit}")[1]] if gift["kind"] != "pet" else [], "wrote": gift.get("wrote", []) if gift["kind"] != "pet" else [], "why": ""}
    spot = find(city) if city else None
    if not spot or spot["lat"] is None:
        p["why"] = ("I cannot find “%s” on my map. Try the nearest big city." % tidy(city)[:40]) if city else ""
        return p
    best = ranked(shops(spot, group), gift)[:SHOWN]
    sign, limits = money(spot["tz"])
    p.update(status="choose", city=spot["name"], money=sign, limits=limits, limit=limits[1], shops=[{"id": s["id"], "name": s["name"], "why": reason(s, group)} for s in best])
    if not best:
        p.update(status="city", why="The map knows no %s in %s. Try the nearest big city." % ("toy shop" if group == "toy" else "bakery", spot["name"]))
    return p


def look(gid, mine, city=None):
    """The plan for this gift as the screen shows it. A test payment that is open is asked after."""
    gift = open_gift(gid, mine)
    if not mine:
        return show(gid, gift, choose(gift, False), mine)
    with LOCK:
        p = load(gid)
        if p.get("status") == "paying":
            p = after_payment(gid, p)
        if p.get("status") in ("paying", "paid"):
            return show(gid, gift, p, mine)
    fresh = choose(gift, True, city or p.get("city"))
    return show(gid, gift, dict(fresh, why=fresh["why"] or p.get("why", "")), mine)


def yes(gid, mine, shop, limit, city=None):
    """The host says yes to one shop and one limit. A second yes to the same gift changes nothing."""
    gift = open_gift(gid, mine)
    with LOCK if mine else threading.Lock():
        p = load(gid) if mine else {}
        if p.get("status") in ("paying", "paid"):
            return show(gid, gift, p, mine)
        p = choose(gift, mine, city or p.get("city"))
        if p["status"] == "city":
            raise Refused(p["why"] or "Which city is it? Look again, then say yes.")
        if shop not in [s["id"] for s in p["shops"]]:
            raise Refused("The shops on the map changed. Look at them again, then say yes.")
        if type(limit) is not int or limit not in p["limits"]:
            raise Refused("Pick one of the limits on the screen.")
        p.update(picked=shop, limit=limit, at=time.time(), why="")
        base, why = till() if mine and p["money"] == "₹" else (None, "")          # Razorpay's test page takes rupees
        if base and links_made() >= LINKS:
            base, why = None, "The test links are used up, so this went through my own practice till."
        if base:
            sure, why = proof(base)
            if not sure:
                till_state.update(at=time.time(), base=None, why=why)
                base = None
        if base:
            p.update(status="paying", by="razorpay", link=new_link(base, limit))
        else:
            p.update(status="paid", by="practice", why=why)
        if mine:
            save(gid, p)
        return show(gid, gift, p, mine)


def after_payment(gid, p):
    """What Razorpay itself says about the link. The browser is never asked."""
    if time.time() - p.get("asked", 0) < 2.5:
        return p
    p["asked"] = time.time()
    base, _ = till()
    try:
        code, a = talk(base, "GET", "/payment_links/" + p["link"]["id"], timeout=8) if base else (0, {})
    except Exception:
        code, a = 0, {}
    if code == 200 and a.get("status") == "paid" and a.get("amount_paid") == p["limit"] * 100:
        p.update(status="paid", at=time.time())
    elif code == 200 and a.get("status") in ("expired", "cancelled"):
        p.update(status="choose", why="That test link is closed. Say yes again for a new one.")
    save(gid, p)
    return p


def no(gid, mine):
    """The host takes the yes back, or starts again. An open test link is closed."""
    gift = open_gift(gid, mine)
    if mine:
        with LOCK:
            p = load(gid)
            if p.get("status") == "paying":
                base, _ = till()
                try:
                    if base:
                        talk(base, "POST", "/payment_links/%s/cancel" % p["link"]["id"], {}, timeout=8)
                except Exception:
                    pass                              # it closes by itself after half an hour
            if p:
                save(gid, {"city": p.get("city", "")})
    return show(gid, gift, choose(gift, mine, load(gid).get("city") if mine else None), mine)


def show(gid, gift, p, mine):
    picked = next((s for s in p["shops"] if s["id"] == p.get("picked")), None)
    return {"id": gid, "name": gift["name"], "thing": thing(gift), "status": p["status"], "city": p["city"], "why": p["why"], "shops": p["shops"],
            "money": p["money"], "limits": p["limits"], "limit": p["limit"], "words": p["words"], "unsaid": p.get("unsaid", []), "odd": p.get("odd", []), "wrote": p.get("wrote", []), "picked": picked, "by": p.get("by", ""), "at": p.get("at", 0),
            "pay": p["link"]["url"] if p["status"] == "paying" else "", "made_up": not mine}
