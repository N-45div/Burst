"""A chore. The host gives Burst one job in plain words, and Burst finishes it alone. Runs ON THE KEEPER.

  "Get the page ready for Maya's birthday. She loves tigers. Ben and Rose are coming too."

  1. It looks at the taste cards of the people the chore is about, and writes down what it just learned (taste.py).
  2. It writes its own to-do list, with something for each of them (the AI does, or the house when the AI cannot be reached).
  3. It does the list on the Tree: the sign first, then one decoration at a time.
  4. It wraps a gift for each person: the right cake, cookie or pet (gifts.py).
  5. After every step a real browser looks at the page. Only that check can tick a decoration, never the AI's word.
  6. When a decoration breaks the page, the whole Tree goes back in time, the parts that passed go on again,
     and it tries that one again, smaller. After three tries it leaves it out, and says so.
  7. It keeps the finished page, and puts the Tree back as it was.

Everything a chore needs to go on is in one file on the Keeper, and nothing of it is only on the Tree. So a
chore that is cut off (a restart, a party that comes first, a Sprite that fell asleep) goes on from its last
ticked step. The web server starts it; the quarter-hour turn picks up any chore that was left, or is due.

A visitor on the public page may give one of three ready-made chores, about made-up people with made-up cards.
Those are always done by the house: they ask no AI and never open the guest book, so a stranger can spend
nothing and learn nothing.
"""
import base64
import json
import os
import re
import secrets
import subprocess
import threading
import time

import decorators
import gifts
import guests
import housekit
import real
import room
import taste
import turn

HOST, VISITOR = "host", "visitor"
LIVE = ("waiting", "working")
TEXT_CHARS = 300
TRIES = 3                # how often one decoration may break the page before it is left out
MOST = 4                 # decorations in one chore: the page must stay easy to read
LONGEST = 150            # seconds after which one run starts no new step or try (the quarter-hour turn is stopped at 300)
SETBACKS = 6             # times a chore may be held up (the Tree does not answer, ...) before it gives up
KEEP = {HOST: 40, VISITOR: 12}   # finished chores kept, with their page and photo
MORNING = 7              # "tomorrow morning" starts at this hour, on the host's clock
GAP = 10                 # seconds between two visitors' chores
DAILY = 120              # visitors' chores in one day (UTC)
EACH = 12                # of them for one caller, so nobody can use up everybody's
ID = r"[vh]-[A-Za-z0-9_-]{10,20}"

# What a visitor may ask for, about the made-up people in taste.EXAMPLE. The house reads these words like any other chore.
SAMPLES = ["Get the page ready for Maya's birthday. Ben and Rose are coming too.",
           "Get ready for New Year's Eve. Something for everyone, please.",
           "Welcome Grandma home. She likes tea."]

LOCK = threading.RLock()
running = set()          # the slots this web server is working on
visits = {"day": "", "n": 0, "ready_at": 0.0, "by": {}}


class Refused(Exception):
    """This chore cannot be taken now. The message is shown to the person who asked."""


class Cannot(Exception):
    """This chore cannot be done at all. The message is shown on it."""


class HeldUp(Exception):
    """Something is in the way right now. The chore is tried again later, from its last ticked step."""


class Stopped(Exception):
    """The host stopped it."""


class Later(Exception):
    """This run has had its time. The next one goes on from here."""


class PartyFirst(Exception):
    """A party is on, or about to start."""


# ---- the files ----------------------------------------------------------
# Paths are found when they are used: the tests point turn.DATA elsewhere.

def path(slot):
    return os.path.join(turn.DATA, "chore-%s.json" % slot)


def shelf(name=""):
    return os.path.join(turn.DATA, "chores", name)


def load(slot):
    try:
        return json.load(open(path(slot), encoding="utf-8"))
    except Exception:
        return None


def write(where, data):
    os.makedirs(os.path.dirname(where), exist_ok=True)
    tmp = "%s.%d.tmp" % (where, os.getpid())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, where)


def save(c):
    write(path(c["slot"]), c)


def record(cid):
    """A finished chore, by its name: its words, its list and its decorations."""
    if not re.fullmatch(ID, cid or ""):
        return None
    try:
        return json.load(open(shelf(cid + ".json"), encoding="utf-8"))
    except Exception:
        return None


def stop_flag(slot):
    return os.path.join(turn.DATA, "chore-%s.stop" % slot)


def pause_flag():
    return os.path.join(turn.DATA, "chore.pause")


def touch(where, text=""):
    os.makedirs(os.path.dirname(where), exist_ok=True)
    with open(where, "w", encoding="utf-8") as f:
        f.write(text)


def gone(where):
    try:
        os.remove(where)
    except OSError:
        pass


def pause():
    """A party is about to start: a chore on the Tree lets go of it after the step it is on."""
    touch(pause_flag())


def unpause():
    gone(pause_flag())


def party_first():
    try:
        waiting = time.time() - os.path.getmtime(pause_flag()) < 300     # an old note is nobody's
    except OSError:
        waiting = False
    return waiting or turn.party_is_on()


def told_to_stop(c):
    try:
        return open(stop_flag(c["slot"]), encoding="utf-8").read().strip() == c["id"]
    except OSError:
        return False


# ---- giving a chore (the web server) ------------------------------------

def live(slot):
    c = load(slot)
    return c if c and c.get("status") in LIVE else None


def busy():
    """True while a chore is on the Tree, or is about to be. A chore for tomorrow is in nobody's way."""
    return any(c and c["due"] <= time.time() for c in (live(HOST), live(VISITOR)))


def new(slot, text, due=0.0):
    return {"id": ("h-" if slot == HOST else "v-") + secrets.token_urlsafe(9), "slot": slot, "text": text,
            "asked": time.time(), "due": due, "status": "waiting", "why": "", "setbacks": 0, "secs": 0.0,
            "steps": [{"k": "cards", "what": "Look at the taste cards", "state": "todo", "note": ""},
                      {"k": "plan", "what": "Write the to-do list", "state": "todo", "note": ""}],
            "sign": "", "picture": "tree", "people": [], "decos": [], "gifts": [], "rewinds": []}


def ask(text, when="now", tz=0):
    """The host gives a chore. It starts at once, or tomorrow morning."""
    text = " ".join("".join(c for c in str(text or "") if c.isprintable() or c.isspace()).split())[:TEXT_CHARS]
    if len(text) < 4:
        raise Refused("Say what needs doing first.")
    with LOCK:
        if live(HOST):
            raise Refused("One chore at a time. Stop the one I have first.")
        gone(stop_flag(HOST))
        c = new(HOST, text, morning(tz) if when == "morning" else 0.0)
        save(c)
    start(HOST)
    return c


def morning(tz):
    """The next seven o'clock on the host's clock. tz: minutes from UTC, the way a browser says it."""
    try:
        off = max(-840, min(840, int(tz))) * 60
    except (TypeError, ValueError):
        off = 0
    local = time.time() - off
    at = local // 86400 * 86400 + MORNING * 3600
    return (at if at > local else at + 86400) + off


def ask_sample(n, caller=""):
    """A visitor picks one of the ready-made chores. caller: who is asking, "" when nobody can tell."""
    if type(n) is not int or not 0 <= n < len(SAMPLES):
        raise Refused("Pick one of the chores on the page.")
    if room.current():
        raise Refused("A party is on right now. The page belongs to the party.")
    with LOCK:
        mine = live(HOST)
        if mine and mine["due"] <= time.time():
            raise Refused("Burst is doing a chore for its host right now. Try again in a minute.")
        if live(VISITOR):
            raise Refused("One chore at a time. Watch this one first.")
        now = time.time()
        if now < visits["ready_at"]:
            raise Refused("Wait a few seconds, then give it another one.")
        day = time.strftime("%Y-%m-%d", time.gmtime(now))
        if day != visits["day"]:
            visits["day"], visits["n"], visits["by"] = day, 0, {}
        if visits["n"] >= DAILY:
            raise Refused("That is all the visitors' chores for today. They start again at midnight UTC.")
        if caller and visits["by"].get(caller, 0) >= EACH:
            raise Refused("You gave me %d chores today, thank you! Now try to burst the page." % EACH)
        visits["n"] += 1
        if caller:
            visits["by"][caller] = visits["by"].get(caller, 0) + 1
        gone(stop_flag(VISITOR))
        save(new(VISITOR, SAMPLES[n]))
    start(VISITOR)


def stop():
    """The host stops the chore. One that is being done lets go after the step it is on."""
    with LOCK:
        c = live(HOST)
        if not c:
            raise Refused("There is no chore to stop.")
        touch(stop_flag(HOST), c["id"])
        if c["status"] == "waiting" and HOST not in running:
            c.update(status="stopped", why="You stopped it.", finished=time.time())
            save(c)
        elif HOST not in running:           # the quarter-hour turn left it for later: a run of its own meets the note and stops it
            start(HOST)


def start(slot):
    threading.Thread(target=run, args=(slot,), daemon=True).start()


def run(slot):
    """Works on a chore until it is finished, in the web server's own thread. Each run is a turn of its own
    (turn.py --chore), so it holds the turn's lock and nothing else touches the Tree meanwhile."""
    with LOCK:
        if slot in running:
            return
        running.add(slot)
    try:
        for _ in range(12):
            c = load(slot)
            if not c or c["status"] not in LIVE or c["due"] > time.time():
                return
            if slot == HOST and room.current():
                return                              # the quarter-hour turn goes on with it after the party
            try:
                room.run_turn("--chore", slot)
            except subprocess.TimeoutExpired:
                print("chore: one run took too long", flush=True)       # the next run goes on from the last ticked step
            except Exception as e:
                print("chore: a run failed (%s)" % type(e).__name__, flush=True)
            c = load(slot)
            if c and c["status"] in LIVE:
                time.sleep(8 if c["status"] == "waiting" else 1)
    finally:
        with LOCK:
            running.discard(slot)
            c = load(VISITOR) if slot == VISITOR else None
            if c and c["status"] in LIVE:           # nobody comes back for a visitor's chore
                c.update(status="failed", why=c.get("why") or "Something was in the way. Try it again.", finished=time.time())
                save(c)
            if slot == VISITOR:
                visits["ready_at"] = time.time() + GAP


def recover():
    """The web server starts: a chore that was being done when it stopped goes on."""
    for slot in (HOST, VISITOR):
        if live(slot):
            start(slot)


def forget():
    """The host wiped the guest book. A chore may name people, so every chore of the host's goes too."""
    with LOCK:
        gone(path(HOST))
        gone(stop_flag(HOST))
        for f in os.listdir(shelf()) if os.path.isdir(shelf()) else []:
            if f.startswith("h-"):
                gone(shelf(f))
        gifts.forget(keep=lambda g: g["id"].startswith("v-"))
        real.forget()


# ---- reading a chore with no AI ------------------------------------------

# (what the chore says, the sign, the picture, what the house adds when the chore names too little)
BIRTHDAY = r"birthday|b-?day|birth anniversary|turning \d+|turns \d+|(?<!\bit )\bis \d{1,3} (?:today|tomorrow)\b"
# A page to remember somebody is quiet: no confetti, no gifts, and nobody else's giant disco ball. It is only quiet when
# the page is for the one who died: "Maya's birthday, her hamster died last week" is still Maya's birthday.
# "Grandma passed on her recipes", "passed on the love of cricket to us": she gave them something. "Passed on his way home" is a death.
HANDED = r" (?:his|her|their|the|a|an|some|all|many|so|this|these|those) (?:(?:(?!(?:way|next|close|due|and|was|it|same|first|last|day|night|morning|evening|afternoon|week|month|year|trip|train|road|flight)\b)[\w’'-]+ ){1,5}to (?:me|(?:all of )?us|everyone|the next|(?:my|our) (?:kids|children|son|daughter|brother|sister|family))\b" \
         r"|(?:(?!way\b)[\w’'-]+ ){0,2}(?:recipes?|business(?! (?:trip|tour|visit))|skills?|wisdom|knowledge|traditions?|secrets?|values|passion|talent|torch|baton|jewell?ery|sar(?:is?|ees?))\b)"
GONE = r"\b(?:passed away|passed (?=(?:on(?!%s)|last|this|yesterday|peacefully|recently|suddenly|(?:a (?:few|couple of) |\w+ )(?:day|week|month|year)s? (?:ago|back)|when (?:i|we) (?:was|were)|in (?:his|her|their) sleep|in (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|\d{4})\w*)\b)|left (?:us(?= (?:on|last|this|yesterday|forever|too soon|in (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|\d{4})\w*)\b|[.,;])|for (?:(?:his|her|the) heavenly|heaven\b))|would have (?:been|turned) (?=\d+(?: (?:today|tomorrow|now|this|on|next|in|and|years)\b|[.,;!]|$))|would (?:be|turn) (?=\d+(?: years old)? (?:today|now)\b)|(?:was|were) (?:still )?alive\b|died\b(?! laughing)|expired\b" \
       r"|(?:is|are) dead\b(?=\s*(?:$|[.,;!?\n]|(?:now|and|since|so|but)\b))|(?:was|were) killed\b(?! it)|killed in (?:the war|action|an? (?:\w+ )?accident)\b|breathed (?:his|her|their) last\b|went to heaven\b(?! when\b)|crossed (?:over )?the rainbow bridge|lost (?:his|her|their) li(?:fe|ves)\b" \
       r"|lost (?:his|her|their|the) (?:[\w-]+ ){0,2}(?:battle|fight) (?:with|against|to) (?:[\w-]+ ){0,3}?(?:cancer|covid|corona|leuk|dementia|alzheimer|parkinson|pneumonia|illness|disease|depression|addiction|tumou?r|it\b)" \
       r"|['’]s (?:(?:sad|sudden|untimely) )?(?:death|demise)\b(?! (?:anniversary|star|metal|by|scene|note|eaters?|valley)\b)|(?:is|are) no more\b(?! (?:an?(?! (?:day|week|month|year)\b)|the|scared|afraid|shy|single|sick|ill|unwell|little|small|sad|angry|working|studying|in (?:the )?(?:hospital|school|college))\b)|(?:is|are) (?:no longer with us|not with us any ?more)|(?:is|are) (?:now )?in heaven\b(?! (?:when|with)\b))" % HANDED
FOUND = r"[^.!?;\n]*\b(?:but|and) (?:(?:we|i|then|have|just|now|finally|later) )*(?:found (?:him|her|them)\b(?! (?:dead|gone))|(?:he|she)(?:['’]s| is| came) back\b)"             # "We lost our dog Bruno but found him today!"
FOR_THEM = r"\b(?:in (?:loving |fond )?(?:memory|remembrance) of|to remember|remembering|(?:we|i)(?:['’]ve| have)? lost(?! to\b)(?!%s)|celebration of life (?:for|of)|the life of|" \
           r"would have been(?=[\w’' ]{2,40}(?:birthday|anniversary)\b(?! (?:party|dinner|lunch|trip)))|funeral (?:page )?(?:for|of)|memorial (?:page )?for|rest in peace,?|r\.?i\.?p\.?,?|(?-i:[Dd]emise|(?<!loves )(?<!loves the )death) of|(?:my|our|the) late|(?<!\bam )(?<!\bis )(?<!\bwas )late(?=\s+(?:shri|sri|smt|mr|mrs|dr|prof)\b))\s+" % FOUND
QUIET = r"\bin (?:loving |fond )?(?:memory|memoriam|remembrance)\b|\bmemorial\b(?! (?:hall|park|school|club|ground|hospital|stadium|library|day|building|church|auditorium)\b)" \
        r"|\bfuneral\b|\bcondolences?\b|\bprayer meet(?:ing)?\b|\brest in peace\b|\bcelebration of (?:his |her |their )?life\b|\bdeath anniversary\b|\b(?:barsi|punya ?tithi|shraddh?|tehravin|besna|uthamna|shraddhanjali)\b" \
        r"|\bsympathy\b|\bsorry for (?:your|her|his|their) loss\b|\blost (?:his|her|their) (?:%s|dog|cat|pet|baby)\b(?!%s)(?!['’]s| (?:tooth|teeth|weight|fat|shoes?|toys?)\b)" % ("|".join(taste.FAMILY), FOUND)
# "We miss you Dad" is quiet too. "We will miss you" is for somebody who moves away.
MISS = r"(?<!ll )(?<!t )(?<!not )\bmiss(?:ing)? (?:you|him|them|her(?=\s*(?:$|[.,!?;\n]|(?:so|very|a lot|and|this|every)\b)))\b"
# Somebody living who passed an exam or left for a new job, and what else is lost: "We lost Priya to Google", "Maya's toy", "our Goa trip".
# When it is not clear, the page is quiet: a party for somebody who died is the worse mistake.
EXAM = r"\bexams?\b|\btests?\b|\bboards\b|driving|licen[cs]e|interview|congrat|well done|distinction|\bmarks\b|\battempt|party for|\d ?%|\b(?:we|i)(?:['’]re| are| am|['’]m) (?:\w+ )?proud of"
MOVED = r"\bnew (?:job|school|college|city|company|team|role)\b|\bjoin(?:ed|ing)\b(?! (?:the|her|his|god|jesus)\b)|\bmoved\b|\bresigned\b|\bto (?:study|work|live)\b|\bfor (?:college|university|school|work)\b"
LEAVES = r"\bretir(?:es|ing|ement)\b|\b(?:has|have|just|is) retired\b|\bretired (?:today|yesterday|last|this)\b|\bfarewell\b|\b(?:is|are) leaving\b|\blast (?:working )?day at (?:work|school|the office)\b"            # "Dad has retired. A page to remember his 35 years at the bank"
EVENT = r"(?:birthday|b-?day|party|wedding|graduation|trip|holidays?|vacation|reunion|concert|match|game)\b"
ILL = r"(?i:covid|corona|cancer|alzheimer|parkinson|dengue|malaria|typhoid|tubercul|tb\b|hiv\b|aids\b|als\b|leuk|lymph|dementia|diabet|pneumonia|sepsis|swine|h1n1|ebola)"
NOT_LOST = r"[A-Z][\w-]*(?:['’]s\s+(?!(?:%s)\b)|\s+(?:to (?:(?!%s)[A-Z]|a (?:new|better)\b)|vs?\b|against\b))" % ("|".join(taste.RELATIONS), ILL)
NOT_MISSED = r"[A-Z][\w-]*(?:['’]s\s+(?:[\w’'-]+ ){0,3}|\s+)" + EVENT
# What the one who died was, had and loved asks for no party: "He loved Christmas", "She was married for 60 years".
ONCE = r"\b(?:he|she|they|his|her|their)\b(?: [\w’'-]+){0,3}? (?:was|were|had|won|loved|liked|enjoyed|adored|used|taught)\b[^.!?;\n]*|[^.!?;\n]*\bwas (?:his|her|their|a|an)\b[^.!?;\n]*"
KIN = [set(k.split()) for k in ("nana nanu dada grandpa grandad granddad grandfather thatha", "nana nani dadi grandma granny grandmother ammamma",
                                "dad daddy papa father appa", "mum mom mama mummy mommy mother amma", "aunt aunty auntie")]
OWN = set("nana nani nanu dada dadi thatha ammamma granny".split())       # "Nani's birthday. Nana died last year": two people
LOUD = r"confetti|disco|firework|popper|party|cannon|explo|burst|crackers"
BABY = r"(?:my|our)\s+(?:(?:little|new[ -]?born|unborn)\s+)*(?:baby|child|son|daughter|twins)(?=\s*(?:$|[.,;!?\n]|(?:girl|boy|son|daughter|in|on|at|to|last|this|yesterday|today|when|two|three|a|before|after|and|during|so|just|we|he|she|who|the)\b))"          # "We lost our baby"
FEASTS = r"\b(navratri|dussehra|janmashtami|pongal|onam|lohri|ugadi|baisakhi|raksha bandhan|ganesh chaturthi|easter|halloween|thanksgiving|hanukkah|" \
         r"valentine['’]?s day|(?:mother|father|women|children|teacher)['’]?s['’]? day|independence day|republic day)\b"
# "Riya's exams start tomorrow" is before the exam, "Riya did well in her exams. Dinner tomorrow" is after it.
EXAM_AHEAD = r"^(?!.*(?:\b(?:passed|cleared|cracked|aced|topped|scored|(?<!['’]s )got|over|finish\w*|done|fail\w*|results?|party|no (?:more )?(?:exams?|tests?|boards)|end(?:s|ed)?|after|(?:well|great|good) in|congrat\w*|graduat\w*|celebrat\w*)\b|\d ?%))" \
             r".*(?:\b(?:exams?|tests?(?! (?:page|run|chore|match|drive)\b)|boards)\b[^.!?;,\n]*\b(?:tomorrow|starts?|begins?|(?:is|are) today|next (?:week|month)|on (?:mon|tues|wednes|thurs|fri|satur|sun)day)\b|\btomorrow\b[^.!?;,\n]*\b(?:exams?|tests?|boards)\b)"
OCCASIONS = [
    ("(?!)", "In Loving Memory", "heart", ["flowers falling", "glowing candles"]),        # chosen by remembered(), below
    (BIRTHDAY, "Happy Birthday", "cake", ["balloons floating up", "a confetti cannon", "twinkling stars"]),
    (r"new year", "Happy New Year", "fireworks", ["fireworks", "twinkling stars", "falling confetti"]),
    (r"anniversary", "Happy Anniversary", "rings", ["hearts floating up", "falling roses", "twinkling stars"]),
    (r"wedding|married|engage[dm]", "Congratulations", "rings", ["hearts floating up", "falling roses", "a confetti cannon"]),
    (r"(?<!no more a )(?<!no longer a )(?<!not a )bab(?:y|ies)\b(?! (?:tooth|teeth))|^(?!.*(?:thank(?!sgiving)|get well)).*\bnew[ -]?born\b", "Welcome Baby", "baby", ["twinkling stars", "butterflies flying", "balloons floating up"]),
    (r"^(?!.*\b(?:passed|cleared|topped)\b).*(?:good luck|all the best|best of luck|best wishes)\b.*\b(?:exams?|tests?|boards?|interview|finals?)\b", "Good Luck", "cap", ["twinkling stars", "balloons floating up", "hearts floating up"]),
    (r"farewell|good-?bye|bon voyage", "Farewell", "heart", ["flowers falling", "twinkling stars", "balloons floating up"]),
    (EXAM_AHEAD, "Good Luck", "cap", ["twinkling stars", "balloons floating up", "hearts floating up"]),
    (r"^(?!.*(?<!never )\bfailed\b(?!.*\b(?:passed|cleared|graduat))).*(?:graduat|\bexams?\b|\bdegree\b|\bboards\b|\bpassed (?:\w+ ){0,3}(?:tests?|class|interview|finals?)\b)", "Congratulations", "cap", ["a confetti cannon", "twinkling stars", "balloons floating up"]),
    (r"new (?:home|house|flat|place)|house[ -]?warming", "Happy New Home", "house", ["flowers falling", "twinkling fairy lights", "balloons floating up"]),
    (r"welcome|com(?:es|ing) home|com(?:es|ing) back", "Welcome Home", "house", ["balloons floating up", "flowers falling", "twinkling stars"]),
    (r"thank(?!sgiving)", "Thank You", "heart", ["hearts floating up", "flowers falling", "twinkling stars"]),
    (r"\bwon\b(?!['’]t)|winner|champion|trophy", "Well Done", "trophy", ["a confetti cannon", "twinkling stars", "balloons floating up"]),
    (r"diwali|deepavali", "Happy Diwali", "party", ["lanterns rising", "twinkling fairy lights", "fireworks"]),
    (r"\beid\b", "Eid Mubarak", "party", ["twinkling stars", "lanterns rising", "a small moon"]),
    (r"\bholi\b", "Happy Holi", "party", ["a confetti cannon", "flowers falling", "balloons floating up"]),
    (r"christmas|xmas", "Merry Christmas", "tree", ["falling snow", "twinkling fairy lights", "a small snowman"]),
    (r"get well|feel better|speedy recovery", "Get Well Soon", "heart", ["flowers falling", "hearts floating up", "twinkling stars"]),
    (r"good luck|all the best|best of luck|\bfirst day (?:of|at) (?:\w+ )?(?:school|college|university|work)\b", "Good Luck", "cap", ["twinkling stars", "balloons floating up", "hearts floating up"]),
    (r"congrat|promot(?:ed|ion)\b|\bnew job\b", "Congratulations", "party", ["a confetti cannon", "twinkling stars", "balloons floating up"]),
    (r"\bcheer(?:ing)? (?:\w+ ){1,3}up\b|\bcheer up\b|(?<!never )\bfailed (?:in )?(?:[\w’']+ ){0,3}(?:exams?|tests?|class|interview|boards)\b", "Cheer Up", "heart", ["balloons floating up", "hearts floating up", "twinkling stars"]),
    (r"party|celebrat|page|sign|decorat|reunion|picnic", "Let’s Celebrate", "party", ["balloons floating up", "a confetti cannon", "twinkling stars"]),
]
# The same thing in other words: "Dad's no longer with us", "since Mum passed".
SAID_DIED = [(r"(?<!\bthere)(?<!\bit)(?<!\bthat)(?<!\bwhat)['’]s\s+(?=(?:no longer|not) with us\b|no more\s*(?:[.,;!?]|$)|(?:now )?in heaven\b)", " is "),
             (r"\b(?:(?:is|are)n['’]?t|(?:is|are) not) (?:here )?with us any ?more\b|\b(?:is|are) no longer here with us\b", "is no longer with us"),
             (r"\banniversary of (the|his|her|their) (?=death|demise|passing)", r"death anniversary of \1 "),
             (r"\b(%s)['’]s (?:first|1st) birth anniversary\b" % "|".join(sorted(w for k in KIN for w in k)), r"\1's birth anniversary")]
PASSED = r"\b(since (?:(?:my|our) )?[\w’'-]+|(?:%s|uncle|husband|wife)(?: who)?(?: has| have)?) passed(?=\s*(?:[.,;]|$))" % "|".join(sorted(w for k in KIN for w in k))          # "since Mum passed." is no exam
# "Happy heavenly birthday Dad" and "Dada's birth anniversary" are for somebody who died, but not "My son's first birth anniversary. He loves cars".
ABOVE = r"(?<!\ba )\bheavenly (?=(?:birthday|anniversary)\b(?! (?:cake|party)))|(?:%s) in heaven\b(?! (?:when|with)\b)|(?<!\bfirst )(?<!\b1st )\bbirth (?=anniversary\b)" \
        % "|".join(r"(?<=\b%s)" % w for w in ["birthday", "anniversary", "day", "my angel", "our angel"] + sorted(taste.RELATIONS))
PET = r"\b(?:dog|cat|puppy|kitten|parrot|rabbit|hamster|horse|pet|friend|teacher|neighbou?r|colleague|classmate)"                          # "Our cat is dead", but "my phone is dead"
LIVES = r"\b(?:he|she|they) (?:loves?|likes?|adores?|enjoys?|hates?|wants?|turns?)\b"
OWN_DAY = r"(?:['’]s)?(?:\s+(?:\d+\w*|first|heavenly|birthday|anniversary|(?:mother|father)['’]?s['’]?|day))*\s*$"
NEXT = r"[^.!?;\n]*[.!]\s*(?:he|she|they)(?:['’](?:s|ve)| has| have)? (?:just |now |recently )?(?:moved to|joined|got a (?:new )?job)\b(?! (?:the|her|his|god|jesus)\b)(?![^.!?;\n]*\bin \d{4}\b)"        # "Priya isn't with us anymore. She joined Google."


def is_above(text):
    """Who the words "heavenly birthday", "in heaven" or "birth anniversary" are said of, as in who_died()."""
    out = []
    for m in re.finditer(ABOVE, text, re.I):
        near = taste.ending(re.sub(OWN_DAY, "", text[:m.start()], flags=re.I))
        part = re.sub(ABOVE, "", re.split(r"[.!?;\n]", text[:m.start()])[-1] + re.split(r"[.!?;\n]", text[m.start():])[0], flags=re.I)
        other = re.search(r"\b(?:his|her|their|[\w-]+['’]s)\s+(?:\w+\s+)?(?:%s|dog|cat|friend)\b" % "|".join(sorted(taste.RELATIONS)), part, re.I)         # "Maya's birthday. Her grandma in heaven is proud"
        out += near or ([None] if other else taste.called(part) or taste.called(text) or ([] if m.group(0).lower() == "birth " else [None]))
    return out


def who_died(text, at):
    """Who the word "died" at this place is said of: [(called, on a sign)], two for "Mum and Dad died", or [None] for somebody who is not named here, or for a pet."""
    before, full = text[:at], dict(taste.called(text))
    while True:
        m = re.search(r"([\w’'-]+)[\s,]*$", before)
        word = m.group(1).lower() if m else ""
        if word not in ("has", "have", "had", "just", "recently", "sadly", "also", "suddenly", "now", "since", "both"):
            break
        before = before[:m.start()]
    if word not in ("he", "she", "they", "who"):
        return taste.ending(before.rstrip(" ,")) or [None]
    two = taste.ending(before[:m.start()].rstrip(" ,")) if word == "who" else taste.called(text) if word == "they" else []
    if len(two) == 2 and (word == "they" or len({t[0].lower() in taste.FAMILY for t in two}) == 1):
        return two
    seen = taste.mentions(before[:m.start()])
    could = [n for n, g in seen if word in ("who", "they") or g in ("", word)]
    could = could[-1:] if word == "who" else list(dict.fromkeys(could))
    if len(could) == 1 and could[0]:
        return [(could[0], full.get(could[0], could[0]))]
    return [None] if seen else (taste.called(text) or [None])[:1]


def remembered(text):
    """Is this a quiet page? None when it is not, or {signs: what its sign may say, the fullest first; who: the one who died, or ""}.

    "In Memory of Grandpa" needs words that say Grandpa died. A page for somebody who lost a person or a pet says
    "Thinking of Meera". A birthday stays a birthday when the death is somebody else's."""
    for pattern, better in SAID_DIED:
        text = re.sub(pattern, better, text, flags=re.I)
    if not re.search(EXAM, text, re.I):
        text = re.sub(PASSED, r"\1 passed recently", text, flags=re.I)
    if re.search(LIVES, text, re.I):
        text = re.sub(r"\bbirth anniversary\b", "birthday", text, flags=re.I)
    above = is_above(text)
    text = re.sub(ABOVE, "", text, flags=re.I)
    mine, low = [n.lower() for n in heroes(text)], text.lower().replace("death anniversary", "")
    # "Grandpa passed away on Diwali" does not ask for a Diwali page, "in memory of our baby" does not welcome one.
    cut = re.split(r"(?:%s|%s|%s)[^.!?;\n]*" % (FOR_THEM, GONE, QUIET), low)
    late, feasts = re.sub(ONCE, " ", " ".join(cut)), ("Happy Birthday", "Happy New Year", "Happy Diwali", "Eid Mubarak", "Happy Holi", "Merry Christmas")
    asked = re.search(QUIET + r"|\bto remember\b|\bremembering\b|\br\.?i\.?p\b", low)                # it is a page to remember them, and not only said that they died
    only = {} if mine else {"Welcome Baby": r"new ?born|new bab|baby shower|had a bab", "Thank You": r"thank[ -]?(?:you|s) (?:page|card|sign|note|party)", "Good Luck": "(?!)", "Farewell": "(?!)"}
    happy = re.search(FEASTS, late) or any(re.search(only.get(o[1], o[0]), late if mine or o[1] in feasts or not asked else cut[0]) for o in OCCASIONS[1:-1])
    dead = list(above)
    for m in re.finditer(FOR_THEM, text, re.I):
        after = re.sub(r"^(?:my|our)\s+(?:(?:dear|beloved|old|pet|best)\s+)*(?:dog|cat|puppy|kitten|parrot|rabbit|hamster|teacher|principal|coach|boss|colleague|neighbou?r|classmate|roommate)\s+(?=[A-Z])", "", text[m.end():])       # "our dog Bruno" is Bruno
        thing = re.sub(r"^(?:my|our|the)\s+", "", after)
        kin = any(re.split(r"[^\w]", thing.lower())[0] in k for k in KIN)
        if re.search("lost", m.group(0), re.I) and re.match(NOT_LOST, thing) and not (kin and " to " in thing[:20]) or re.search("remember", m.group(0), re.I) and not kin and (re.match(NOT_MISSED, thing) or re.match(r"(?:his|her|their) (?:[\w-]+ ){0,2}(?:years?|time|work|career|service)\b", thing) and re.search(LEAVES, text, re.I)):
            continue
        if re.match(r"(?:him|her|them)\b(?!\s+(?!(?:in|on|to|last|this|two|three|a|some|and|so|yesterday|suddenly|recently)\b)[a-z])", after, re.I):
            dead.append(next(((n, n) for n, _ in reversed(taste.mentions(text[:m.start()])) if n), (taste.called(text) or [None])[0]))
        else:
            dead += taste.starting(after) or ([None] if re.match(r"(?:her|his|their|[\w-]+['’]s)\s", after, re.I) or re.match("(?:we|i)|in |rest|.*(?:late|death|demise)", m.group(0), re.I) and re.match(BABY, after, re.I) else [])
    for m in re.finditer(GONE, text, re.I):
        said_of, phrase, rest = who_died(text, m.start()), m.group(0).lower(), re.split(r"[.!?;\n]", text[m.start():])[0]
        if not (said_of[0] and any(said_of[0][0].lower() in k for k in KIN)) and not re.search(QUIET + r"|\bremember", text, re.I):
            if phrase == "passed " and (re.match(r"[^.!?;,\n]*!", text[m.start():]) or re.search(EXAM, text, re.I)) or re.match("left us|(?:is|are) no", phrase) and (re.search(MOVED, rest, re.I) or re.match(NEXT, text[m.start():], re.I)):
                continue                                   # "Riya passed last week!", "Priya is no longer with us, she joined Google"
        exam = re.search(r"\b(?:exams?|tests?|try|interview|class|boards)\b", rest, re.I)
        if phrase.startswith(("would be", "would turn")) and re.search(LIVES, text, re.I):
            continue
        if not exam and (said_of[0] or re.search(PET + r"\s+$", text[:m.start()], re.I) or not re.match(r"expired|(?:is|are) (?:no more|dead)|would (?:be|turn)|.*alive$|left us|.*heaven$", phrase)):       # a passport may expire too, and guests go home
            dead += said_of

    def is_hero(name):
        return name.lower() in mine or any({name.lower(), h} <= k and not (happy and {name.lower(), h} & OWN) for k in KIN for h in mine)

    named = [d for d in dead if d]
    theirs = re.search(r"\b(?:his|her|their) (?:\w+ )?(?:birthday|b-?day|anniversary)\b", low)                    # "Remember Grandpa on his birthday. He died in 2019"
    ours = [d for d in named if is_hero(d[0])] or (named if not mine and (theirs or above or not happy) else [])
    if ours:
        two = [d for i, d in enumerate(ours) if not any(d[0] == e[0] or any(d[0].lower() in k and e[0].lower() in k for k in KIN) for e in ours[:i])][:2]
        names = [j.join(d[i] for d in two) for i in (1, 0) for j in (" and ", " & ")]                    # only who died, never the one who is left
        return {"signs": ["In Memory of " + n for n in names] + ["In Loving Memory"], "who": ours[0][0], "all": [d[0] for d in two]}
    miss = re.search(MISS, low) and not re.search(r"party|celebrat|will miss", low)
    if happy and (mine or not above) or not (dead or miss or re.search(QUIET, text, re.I)):
        return None
    if miss and not dead or mine and (dead or re.search(r"\bcondolence|\bsympathy\b|\bsorry for\b|\blost (?:his|her|their)\b", low)):
        return {"signs": ["Thinking of " + n for n in taste.on_a_sign(text)] + ["Thinking of You"], "who": ""}
    return {"signs": ["In Memory of " + n for n in taste.on_a_sign(text)] + ["In Loving Memory"], "who": heroes(text)[0] if mine else ""}


def for_page(text, people):
    """(what remembered() says, whose taste counts on this page). A quiet page is only about one person."""
    quiet = remembered(text)
    if not quiet:
        return None, list(people)
    return quiet, [dict(p, style="") for p in people if p["name"] in heroes(text) + quiet.get("all", [quiet["who"]])]


RETIRES = r"(?:\b(?:is|are)|['’]s) retiring\b|(?<!since )(?<!after )(?<!since his )(?<!since her )(?<!after his )(?<!after her )\bretirement\b(?! (?:home|village|community|plan|fund|age|house|money)\b)|\bretiring\b|\bretires\b|\b(?:has |have |just )+retired\b"
IS, STOPS = r"(?:(?<!party )(?<!page )\b(?:is|are|has been|have been)|['’]s) (?:still |now |very |really |so |quite )*", r"(?=\s*(?:$|[.,;!?\n]|(?:and|so|but|with|since|today|again|at home|in bed|right now|now|from|for|this)\b))"
UNWELL = IS + r"(?:admitted )?(?:in|to) (?:the )?hospital" + STOPS + "|" + IS + "(?:sick(?! and tired)|ill|unwell)" + STOPS + \
         r"|\bhas (?:got )?(?:the |an? )?(?:bad |high |viral )?(?:flu|fever|cold|chicken ?pox|covid|dengue(?: fever)?|malaria|typhoid|pneumonia|measles)" + STOPS + \
         r"|\bbroke (?:his|her) (?:\w+ )?(?:leg|arm|hand|foot|ankle|wrist|finger|toe|nose|hip|knee|elbow|shoulder|collarbone)\b"


def says(text, pattern, unsure=False):
    """Do the words say this of the one the page is for? "Page for Leo. His sister is sick" is no get-well page for Leo."""
    m, mine = re.search(pattern, text, re.I), heroes(text)
    who = [d[0] if d else "" for d in who_died(text, m.start())] if m and mine else []
    return bool(m) and (not mine or any(w in mine or not w and unsure for w in who))


def house_plan(text, people=()):
    """A to-do list made with plain rules: what the chore asks for, then something for each person, then what suits
    the day. Raises Cannot when the words have nothing to do with a page."""
    said = taste.said(text)
    hit = next((o for o in OCCASIONS if re.search(o[0], text.lower())), None)
    feast = re.search(FEASTS, text, re.I)
    if feast and (not hit or hit in OCCASIONS[-5:]):
        hit = ("", "Happy " + " ".join(w[:1].upper() + w[1:] for w in feast.group(1).split()), "party", OCCASIONS[-1][3])
    if not hit or hit is OCCASIONS[-1]:
        if says(text, RETIRES, True):
            hit = ("", "Happy Retirement", "party", OCCASIONS[-1][3])
        elif says(text, UNWELL) and not re.search(r"party|celebrat", text, re.I):
            hit = next(o for o in OCCASIONS if o[1] == "Get Well Soon")
    quiet, people = for_page(text, people)
    if quiet:
        hit = OCCASIONS[0]
    wants = [s for s in said if not s["no"] and housekit.read(s["what"])[0]]
    if not hit and not wants:
        raise Cannot("I cannot do that one. I can get a page ready: tell me who or what it is for, and what they love.")
    _, sign, picture, fill = hit or OCCASIONS[-1]
    quoted = re.search(r"[\"“]([^\"“”<>]{2,%d})[\"”]" % room.SIGN_CHARS, text)
    names = taste.on_a_sign(text) if sign != "Welcome Baby" or re.search(r"(?i:\bbaby)\s+(?:(?i:girl|boy)\s+)?[A-Z]", text) else []       # "Priya's baby shower": the baby is not Priya
    if quoted:
        sign = quoted.group(1).strip()                     # words in quotes are the sign, as the host wrote them
    elif quiet:
        sign = next(s for s in quiet["signs"] if len(s) <= room.SIGN_CHARS)
    elif names and not feast and sign not in ("Merry Christmas", "Let’s Celebrate"):
        sign = next((s for s in [sign + " " + n for n in names] + [n for n in names if " & " in n] if len(s) <= room.SIGN_CHARS), sign)
    avoid = [s["what"] for s in said if s["no"]] + [a for p in people for a in p["avoid"]]
    ideas = []

    def add(what, why, who="", bold=0):
        if len(ideas) < MOST and not (quiet and re.search(LOUD, what, re.I)) and not any(taste.same(what, x) for x in avoid + [i["idea"] for i in ideas]):
            ideas.append({"idea": what[:80], "why": why, "for": who, "bold": bold})
            return True
        return False

    def owner(s):
        return next((p["name"] for p in people if s["who"] and s["who"].lower() in (p["name"].lower(), p["who"].lower())), "")

    others = [p for p in people if p["likes"] and not p.get("near") and p["name"] not in [owner(s) for s in wants]]
    for s in wants[:MOST - min(2, len(others))]:           # there is always room for the other people's taste
        add(s["what"], "you told me %s likes it" % s["who"] if s["who"] else "you asked for it", owner(s))

    def from_card(p):
        big = p["style"] == "big"
        for x in p["likes"]:
            why = "you told me %s likes it" % p["name"] if x["told"] else "%s %s" % (p["name"], x["how"])
            if housekit.read(x["what"])[0] and add(x["what"], why + (", and goes big" if big else ""), p["name"], 2 if big else 0):
                return

    for p in people:                                       # one thing for each person
        if p["name"] not in [i["for"] for i in ideas] and not (p.get("near") and len(ideas) >= 3):
            from_card(p)
    for p in people:                                       # still room? A second thing somebody likes, before anything plain
        if len(ideas) < 3:
            from_card(p)
    for f in fill:
        if len(ideas) < 3:
            add(f, "it is quiet and kind" if quiet else "it suits the day")
    unknown = list(dict.fromkeys(s["what"] for s in said if s["asked"] and not s["no"] and not housekit.read(s["what"])[0]))
    return {"sign": sign, "picture": picture, "ideas": ideas, "words": "", "unknown": unknown[:3], "choices": {}, "by": "the house"}


# ---- reading a chore with the AI ------------------------------------------

PLANNER = """You are Burst, a personal party agent who knows everyone's taste. Your host gives you one chore. The only thing you
can make is a festive web page: a big sign with a picture under it, a few decorations around it, and one small gift on a
screen for each person. Turn the chore into a short plan.

Reply with one JSON object and nothing else:
{"sign": "the words on the sign, at most 28 characters",
 "picture": "one of: %s",
 "decorations": [{"what": "one decoration in a short plain phrase, at most 10 words", "person": the number of the person it is for, or 0}],
 "gifts": [{"person": 1, "kind": "cake, cookie or pet", "like": "one of that person's likes, copied word for word"}],
 "words": "one or two friendly sentences the host can send with the page, at most 200 characters"}

- 3 or 4 decorations. Put in something for as many of the people as you can, from what they like.
- A gift must fit its owner. A cake is for a birthday. A pet must be an animal that person likes.
- Never use anything a person wants kept away.
- In "words", never invent a date, a time, a place or a link.
- A page in memory of somebody who died is quiet and kind: no confetti, no jokes.
- If the chore has nothing to do with such a page, reply {"cannot": "one short sentence that says why"}."""

BUILDER = """You decorate one festive web page for your host. The page has a big sign near the middle and a picture under it.
Add ONE decoration. The page must stay calm enough to read: the sign must never be covered, not even for a moment, so keep
to the edges and the background, and stay light on the browser.

Reply in exactly this shape and nothing else:

NAME: a short plain name for the decoration, at most 8 words
```html
(the HTML, CSS and JavaScript for this one decoration; it is inserted just before </body>)
```

Rules for the code:
- Self-contained. No external files, images, fonts or network requests. Use emoji, CSS, canvas or SVG.
- Do not edit or delete anything that is already on the page.
- At most 60 lines."""


def ask_ai(system, words, timeout):
    base, why = decorators.available()
    if not base:
        raise decorators.Unreachable(why)
    reply = decorators.chat(base, {"model": decorators.MODEL, "stream": False, "think": False,
                                   "options": {"num_predict": decorators.MAX_TOKENS},
                                   "messages": [{"role": "system", "content": system}, {"role": "user", "content": words}]}, timeout)
    return (reply.get("message") or {}).get("content") or ""


def tidy(text, most):
    return " ".join("".join(c for c in str(text or "") if c.isprintable() and c not in "<>").split())[:most].strip()


def read_plan(answer, people=(), text=""):
    """The AI's plan, checked by code: every part must be what was asked for, or the house plans instead."""
    m = re.search(r"\{.*\}", answer, re.S)
    p = json.loads(m.group(0)) if m else None
    if not isinstance(p, dict):
        raise ValueError("no plan in the answer")
    if p.get("cannot"):
        raise Cannot("I cannot do that one: " + tidy(p["cannot"], 160))

    def person(x):
        n = x.get("person")
        return people[n - 1] if type(n) is int and 0 < n <= len(people) else None

    sign, listed = tidy(p.get("sign"), 200), p.get("decorations")
    if not 2 <= len(sign) <= room.SIGN_CHARS or not isinstance(listed, list):
        raise ValueError("the plan has no usable sign or list")
    away = {pic for a in [a for q in people for a in q["avoid"]] + [s["what"] for s in taste.said(text) if s["no"]] for pic in housekit.read(a)[0]}
    ideas, quiet = [], bool(remembered(text))
    for d in listed:
        d = d if isinstance(d, dict) else {"what": d}
        what, who = tidy(d["what"], 80) if isinstance(d.get("what"), str) else "", person(d)
        if quiet and re.search(LOUD, what, re.I):
            continue                                       # a page to remember somebody has no confetti, whatever the AI says
        if len(what) > 2 and not away & set(housekit.read(what)[0]):
            ideas.append({"idea": what, "why": "", "for": who["name"] if who else "", "bold": 2 if who and who["style"] == "big" and not quiet else 0})
    if not ideas:
        raise ValueError("the plan has no decorations")
    chosen = [g for g in p.get("gifts") or [] if isinstance(g, dict) and person(g)] if isinstance(p.get("gifts"), list) else []
    picture = p.get("picture") if p.get("picture") in list(room.PICTURES) else "party"
    return {"sign": sign, "picture": "heart" if quiet and picture in ("party", "fireworks", "trophy") else picture,
            "ideas": ideas[:MOST], "words": tidy(p.get("words"), 220), "unknown": [],
            "choices": {person(g)["name"]: [str(g.get("kind")), str(g.get("like"))] for g in chosen},
            "by": "the AI (%s)" % decorators.MODEL}


def ai_plan(text, people):
    """The chore's own words go to the AI, and what the people in it like. The AI is not told whose taste it is unless
    the host typed that name in the chore: anybody else on the list is "another guest". A wish goes as it was typed."""
    words, people = "The chore, between the marks:\n<<<%s>>>\n" % text, for_page(text, people)[1]
    for n, p in enumerate(people, 1):
        typed = re.search(r"\b%s\b" % re.escape(p["name"]), text, re.I)
        words += "Person %d (%s) likes: %s.%s%s\n" % (
            n, p["name"] if typed else "another guest", "; ".join(x["what"] for x in p["likes"]) or "not known yet",
            " Keep away: %s." % "; ".join(p["avoid"]) if p["avoid"] else "", " Always goes big." if p["style"] == "big" else "")
    return read_plan(ask_ai(PLANNER % ", ".join(room.PICTURES), words, 60), people, text)


def ai_decoration(c, idea, wrong, big=False):
    words = "The sign says: <<<%s>>>. Already on the page: %s.\nThe decoration to add, in the host's words: <<<%s>>>\n" % (
        c["sign"], "; ".join(d["idea"] for d in c["decos"]) or "nothing yet", idea)
    if big and not wrong:
        words += "The person it is for always goes big.\n"
    if wrong:
        words += ("Your last try broke the page: %s. The page was put back. Make it smaller, lighter and further from "
                  "the sign this time.\n" % wrong)
    deco = decorators.parse_reply(ask_ai(BUILDER, words, 75))
    if not deco:
        raise ValueError("no decoration in the answer")
    return {"html": deco["html"], "by": "the AI (%s)" % decorators.MODEL}


# ---- the steps ------------------------------------------------------------

def heroes(text):
    """The people the day is about: nobody, one, or two ("Mum and Dad's anniversary")."""
    return [n for n in taste.name_in(text).split(" and ") if n]


def look_at_cards(c, s, bench):
    """Whose taste matters here? The people the chore names, or everyone it is for."""
    book, wrote, quiet = None, "", remembered(c["text"])
    c["quiet"] = bool(quiet)
    if c["slot"] == VISITOR:
        book = taste.EXAMPLE
    elif quiet and quiet["who"]:                           # what they loved is for this page. No card is written for somebody who died
        taste.at_rest(quiet.get("all", [quiet["who"]]))
    else:
        wrote = taste.learn(c["text"])                     # "She loves tigers" goes on her card first
    c["people"] = taste.people(c["text"], book)
    for hero in reversed(heroes(c["text"])):
        if not any(hero.lower() in (p["name"].lower(), p["who"].lower()) for p in c["people"]):
            c["people"].insert(0, {"name": hero[:16], "who": "", "likes": [], "avoid": [], "style": "", "plays": ""})    # nothing known yet
    c["people"], c["missed"] = c["people"][:gifts.MOST], [p["name"] for p in c["people"][gifts.MOST:]]
    note = " ".join(taste.in_words(p) for p in c["people"] if p["likes"] or p["avoid"])
    if c["slot"] == VISITOR:
        note += " (Made-up people: the host’s own cards are closed to visitors.)"
    elif not c["people"]:
        # Nobody is named: the closest thing in the guest book, by meaning with Pinecone, gives one idea.
        answer = guests.ask(c["text"])
        near = next((r for r in answer["answers"] if r["wish"] and housekit.read(r["wish"])[0]), None)
        if near:
            c["people"] = [{"name": near["who"], "who": near["relation"], "avoid": [], "style": "", "plays": "", "near": True,
                            "likes": [{"what": near["wish"], "told": False, "n": 1, "how": "brought it on " + guests.nice_day(near["day"])}]}]
            note = "Nobody is named. The closest thing I remember is “%s”, from %s%s." % (
                room.bare(near["wish"], 60), near["who"], " (found by meaning, with Pinecone)" if answer["by"] == "meaning" else "")
    if wrote:
        note = "I learned something new. %s. %s" % (wrote, note)
    odd, warn = taste.half_heard(c["text"])
    if odd and warn and not c["quiet"]:
        note += " You wrote about %s, and I am not sure what to do with it. Tell me like this: “%s is allergic to nuts”." % (room.joined(odd), (heroes(c["text"]) or ["Maya"])[0])
    unsure = [s["what"] for s in taste.said(c["text"]) if s["unsure"]]
    if unsure and not c["quiet"]:
        note += " I was not sure whose taste %s is, so it is for this page, and on no card." % room.joined(["“%s”" % u for u in unsure[:3]])
    if c["missed"]:
        note += " I can look after %d people in one chore, so %s must wait for the next one." % (gifts.MOST, room.joined(c["missed"]))
    s["note"] = note.strip() or "No card fits this chore yet. Tell me what people like, and I remember it."
    return "done"


def make_list(c, s, bench):
    p, why = None, ""
    if c["slot"] == HOST:
        try:
            p = ai_plan(c["text"], c["people"])
        except (decorators.Unreachable, ValueError) as e:
            why = str(e) if isinstance(e, decorators.Unreachable) else "the AI sent no usable plan"
    if not p:
        p = house_plan(c["text"], c["people"])
    c.update(sign=p["sign"], picture=p["picture"], words=p["words"], unknown=p["unknown"], choices=p["choices"], planner=p["by"])
    c["steps"] += [{"k": "sign", "what": "Put up the sign “%s”" % p["sign"], "state": "todo", "note": ""}]
    c["steps"] += [{"k": "deco", "what": "Add %s%s" % (i["idea"], ", for " + i["for"] if i["for"] else ""), "idea": i["idea"], "why": i["why"], "bold": i["bold"], "state": "todo", "note": "", "tries": 0}
                   for i in p["ideas"]]
    none = c.get("quiet") or any(s["no"] and re.search(r"\b(?:gift|present)s?\b", s["what"], re.I) for s in taste.said(c["text"]))
    owners = [] if none else [p["name"] for p in c["people"] if not p.get("near")]
    if owners:
        c["steps"] += [{"k": "gifts", "what": "Wrap a gift for " + room.joined(owners), "state": "todo", "note": ""}]
    c["steps"] += [{"k": "look", "what": "Look at the whole page once more", "state": "todo", "note": ""},
                   {"k": "pack", "what": "Keep the page, and put the Tree back", "state": "todo", "note": ""}]
    s["note"] = "%d things to do, planned by %s.%s" % (len(c["steps"]) - 2, p["by"], " (The AI could not: %s.)" % why if why else "")
    if p["unknown"]:
        s["note"] += " The house has no picture for %s, so that has to wait for the AI." % room.joined(["“%s”" % u for u in p["unknown"]])
    return "done"


def put_on(html):
    """One decoration goes on the Tree's page."""
    payload = base64.b64encode(json.dumps({"html": html, "files": [], "shell": ""}).encode()).decode()
    code, out = turn.tree_exec("echo %s | base64 -d > /tmp/deco.json && python3 /home/sprite/tree/tools/apply.py /tmp/deco.json" % payload)
    if code != 0 or "inserted" not in out:
        raise HeldUp("a decoration could not be put on the page")


def set_up(c, bench):
    """The Tree has the sign and every part that passed so far. After a rewind, or in a new run, they go on again."""
    if bench["ready"]:
        return
    if bench["dirty"]:
        take_back(c, bench)
    bench["dirty"] = True
    if not turn.write_sign(c["sign"], room.PICTURES[c["picture"]]):
        raise HeldUp("the sign could not be put up")
    for d in c["decos"]:
        put_on(d["html"])
    bench["ready"] = True


def take_back(c, bench, reason=""):
    """The whole Tree goes back in time. With a reason, it is a step's own mistake, and the screens show it."""
    state = bench["state"]
    note = {"id": round(time.time(), 1), "rewinding": True, "checkpoint": state["base_checkpoint"], "reason": reason}
    if reason:
        c["rewinds"].append(note)
        save(c)
    back, secs, tries = turn.rewind(state)
    bench["ready"] = False
    bench["dirty"] = not back
    if back:
        turn.settled(state, secs)
        state["chore"] = c["id"]                       # the chore goes on
        state["last_restore_s"] = secs
    note.update(rewinding=False, restored=back, restore_s=secs, tries=tries, fingerprint=state["base_hash"] if back else "")
    if reason:
        save(c)
    if not back:
        raise HeldUp("the Tree could not be put back yet")


def look(c):
    """The real check, in a real browser. A page that could not be looked at says nothing, so it is not judged."""
    os.makedirs(shelf(), exist_ok=True)
    for again in (False, True):
        if not turn.wake_tree():
            raise HeldUp("the Tree does not answer")
        seen = turn.run_check(shelf(c["id"] + ".jpg"), c["sign"])       # a full path: chore photos are never in /shots/
        if not turn.undecided(seen):
            return seen
    if seen.get("reason") == "the check could not run" or (seen.get("metrics") or {}).get("status") in (None, 0, 502, 503, 504) \
            and seen.get("reason") != "the page froze":
        raise HeldUp("the page could not be checked")
    return seen


def passed(seen):
    m = seen.get("metrics") or {}
    letters = (m.get("sign") or {}).get("seen")
    return "Checked: %s%s." % ("%d%% of the sign shows" % round(letters * 100) if letters is not None else "the page is fine",
                               ", %d frames a second" % m["fps"] if m.get("fps") else "")


def put_up_sign(c, s, bench):
    set_up(c, bench)
    seen = look(c)
    if not seen["ok"]:
        take_back(c, bench, seen["reason"])
        raise Cannot("The sign “%s” does not fit on the page (%s). Give me the chore again with shorter words." % (c["sign"], seen["reason"]))
    s["note"] = passed(seen)
    return "done"


def decorate(c, s, bench):
    wrong = s.get("wrong", "")
    while s["tries"] < TRIES:
        made, by = None, "the house"
        if c["slot"] == HOST:
            try:
                made = ai_decoration(c, s["idea"], wrong, s["bold"] > 0)
                by = made["by"]
            except (decorators.Unreachable, ValueError):
                pass
        if not made:       # the house builds it: as big as the words ask, then smaller after every mistake
            made = housekit.wish_decoration(s["idea"], {"hits": 1, "round": 0}, bolder=s["bold"] - 2 * s["tries"], label=False,
                                           beside=[d.get("move") for d in c["decos"]])
        set_up(c, bench)
        put_on(made["html"])
        seen = look(c)
        if seen["ok"]:
            c["decos"].append({"idea": s["idea"], "html": made["html"], "by": by, "move": (made.get("kit") or {}).get("move", "")})
            s["by"] = by
            s["note"] = ("%s, built by %s" % (s["why"][:1].upper() + s["why"][1:], by) if s["why"] else "Built by %s" % by) + ". " + passed(seen)
            if s["tries"]:
                s["note"] += " It took %d tries: before that, %s." % (s["tries"] + 1, wrong)
            return "done"
        wrong = s["wrong"] = seen["reason"]
        s["tries"] += 1
        s["note"] = "Try %d broke the page: %s. Going back in time." % (s["tries"], wrong)
        take_back(c, bench, wrong)
        told(c)
        if s["tries"] < TRIES and time.time() - bench["began"] > LONGEST:
            raise Later()                  # the tries so far are written down: three slow ones never outlast the turn
    s["note"] = "Left out: it broke the page %d times (%s)." % (TRIES, wrong)
    return "left"


def wrap_gifts(c, s, bench):
    """One gift for each person, from their own card. Then the boxes go on the page, and the page is checked like after
    any other step. The gifts stay wrapped even if the page has no room for the boxes."""
    if not c["gifts"]:
        none, away = [], [s for s in taste.said(c["text"]) if s["no"]]
        stars, birthday = [n.lower() for n in heroes(c["text"])], bool(re.search(BIRTHDAY, c["text"].lower()))
        for p in [p for p in c["people"] if not p.get("near")]:
            # "No balloons please" is true for the gifts too, not only for the page.
            p = dict(p, avoid=p["avoid"] + [s["what"] for s in away if s["who"] in ("", p["name"]) and s["what"] not in p["avoid"]])
            cake = birthday and (p["name"].lower() in stars or p["who"].lower() in stars)
            for g in (gifts.pick(p, cake, c["choices"].get(p["name"])), gifts.pick(p, cake), gifts.pick(dict(p, likes=[]))):
                if g and gifts.right_owner(g, p):          # a gift that does not fit is never wrapped: the next one is tried
                    c["gifts"].append(gifts.wrap(dict(g, avoid=p["avoid"], odd=taste.half_heard(c["text"])[0], wrote=taste.warnings(c["text"])), c["slot"], c["id"]))
                    break
            else:
                none.append(p["name"])
        c["without"] = none
    if not c["gifts"]:
        s["note"] = "%s: no cake and no cookies, so I wrapped nothing." % room.joined(c["without"])
        return "done"
    set_up(c, bench)
    boxes = gifts.boxes(c["gifts"])
    put_on(boxes)
    seen = look(c)
    s["note"] = " ".join("%s gets %s." % (g["name"], g["what"]) for g in c["gifts"]) + " Each one was checked against its owner’s card."
    if c.get("without"):
        s["note"] += " Nothing for %s: no cake and no cookies there." % room.joined(c["without"])
    if seen["ok"]:
        c["decos"].append({"idea": "the gift boxes", "html": boxes, "by": "the house", "boxes": True})
    else:
        take_back(c, bench, seen["reason"])
        s["note"] += " The boxes did not fit on the page, so only the links have them."
    return "done"


def look_again(c, s, bench):
    while True:
        set_up(c, bench)
        seen = look(c)
        if seen["ok"]:
            s["note"] = passed(seen) + " Photo taken."
            return "done"
        if not c["decos"]:
            raise HeldUp("the page did not pass its last look")
        last = c["decos"].pop()                       # together they are too much: the last one comes off again
        for d in c["steps"]:
            if last.get("boxes") and d["k"] == "gifts":
                d["note"] += " The boxes came off the page again: with everything on, %s." % seen["reason"]
            if d.get("idea") == last["idea"]:
                d["state"], d["note"] = "left", "Taken off again: with everything on, %s." % seen["reason"]
        take_back(c, bench, seen["reason"])


def pack(c, s, bench):
    set_up(c, bench)
    code, page = turn.tree_exec("cat " + turn.SITE + "/index.html")
    if code != 0 or 'id="sign"' not in page or len(page) > 600000:
        raise HeldUp("the finished page could not be read")
    with open(shelf(c["id"] + ".html"), "w", encoding="utf-8") as f:
        f.write(page)
    take_back(c, bench)
    s["note"] = "Its files match the clean copy again: fingerprint %s." % str(bench["state"]["base_hash"])[:8]
    return "done"


STEPS = {"cards": look_at_cards, "plan": make_list, "sign": put_up_sign, "deco": decorate, "gifts": wrap_gifts, "look": look_again, "pack": pack}


# ---- one run of the worker (turn.py --chore, or the quarter-hour turn) ----

def told(c):
    """Between two steps: may the chore go on?"""
    if told_to_stop(c):
        raise Stopped()
    if party_first():
        raise PartyFirst()


def due():
    """True when the host has a chore that should be worked on now. The quarter-hour turn asks this."""
    c = live(HOST)
    return bool(c) and c["due"] <= time.time()


def private():
    """The host's chore whose work is on the Tree right now, or "". Its page is the host's until it is finished:
    the web server shows the live page only to somebody who knows this name."""
    cid = str(turn.load_state().get("chore") or "")
    return cid if cid.startswith("h-") else ""


def clean_tree():
    """A chore starts from the clean Tree. A round that is on the page ends, with no winner, and its page is kept."""
    state = turn.load_state()
    if state.get("party"):
        turn.undress(state)
    else:
        turn.reset_round("round ended early: a chore to do")
    state = turn.load_state()
    if not state.get("base_checkpoint") and not turn.make_base(state):
        raise HeldUp("the Tree has no clean copy yet")
    if state.get("stuck"):
        raise HeldUp("the Tree could not be put back yet")
    return state


def work(slot):
    """Does as much of the chore as one run may, and writes every step down. Holds the turn's lock throughout."""
    c = load(slot)
    if not c or c["status"] not in LIVE or c["due"] > time.time():
        print("no chore to do")
        return 0
    began, state, bench = time.time(), None, None
    try:
        told(c)
        c.update(status="working", why="")
        c.setdefault("started", began)
        save(c)
        state = clean_tree()
        state["chore"] = c["id"]          # if this run is cut off, the next turn knows the Tree is not clean
        turn.save_state(state)
        bench = {"state": state, "ready": False, "dirty": False, "began": began}
        while True:
            s = next((s for s in c["steps"] if s["state"] in ("todo", "doing")), None)
            if not s:
                c["status"] = "done"
                break
            told(c)
            if time.time() - began > LONGEST:
                break                     # enough for one run: the next one goes on from here
            s["state"], t = "doing", time.time()
            save(c)
            s["state"] = STEPS[s["k"]](c, s, bench)
            s["secs"] = round(time.time() - t, 1)
            save(c)
    except Later:
        pass
    except Stopped:
        c.update(status="stopped", why="You stopped it.")
    except PartyFirst:
        c.update(status="waiting" if slot == HOST else "stopped", why="A party comes first.")
    except Cannot as no:
        c.update(status="failed", why=str(no))
    except HeldUp as held:
        c["setbacks"] += 1
        c.update(status="waiting" if c["setbacks"] < SETBACKS else "failed", why="Held up: %s." % held)
    except Exception as e:
        print("chore: %s" % type(e).__name__)        # the message may hold the chore's own words: only its kind is logged
        c["setbacks"] += 1
        c.update(status="waiting" if c["setbacks"] < SETBACKS else "failed", why="Held up: something went wrong on the Keeper.")
    if state:
        if bench and bench["dirty"]:
            back = turn.rewind(state)[0]
            state["stuck"] = not back
        if not state.get("stuck"):
            state.pop("chore", None)          # until the Tree is clean, the public page does not show it (private)
    c["secs"] = round(c["secs"] + time.time() - began, 1)
    if c["status"] not in LIVE:
        c["finished"] = time.time()
        for s in c["steps"]:
            if s["state"] == "doing":
                s["state"] = "todo"
        if c["status"] == "done":
            c["report"] = report(c)
            write(shelf(c["id"] + ".json"), c)
            clear_out(slot)
            if state:
                # The public hit list says that a chore was done, never what it was about.
                state["events"].append({"t": turn.now(), "kind": "note", "round": state["round"], "hit": state["hits"],
                                        "name": "%s: done, with %d decorations, %d gifts and %d rewinds" % (
                                            "a chore for the host" if slot == HOST else "a visitor's chore", len(put_up(c)), len(c["gifts"]), len(c["rewinds"])),
                                        "by": "the keeper", "ok": True, "reason": "", "metrics": {}, "shot": ""})
        else:
            for end in (".jpg", ".html"):
                gone(shelf(c["id"] + end))
            gifts.forget(keep=lambda g: g["chore"] != c["id"])
            c["gifts"] = []
    if state:
        turn.save_state(state)
    save(c)
    print("CHORE %s: %d of %d steps, %d rewinds, %.0f s" % (
        c["status"], sum(1 for s in c["steps"] if s["state"] not in ("todo", "doing")), len(c["steps"]), len(c["rewinds"]), c["secs"]))
    return 0


def clear_out(slot):
    """Only the newest finished chores are kept. A visitor's chores never push out one of the host's."""
    mine = sorted((f for f in os.listdir(shelf()) if f.startswith("h-" if slot == HOST else "v-") and f.endswith(".json")),
                  key=lambda f: os.path.getmtime(shelf(f)))
    for old in mine[:-KEEP[slot]]:
        for end in (".json", ".jpg", ".html"):
            gone(shelf(old[:-5] + end))
    gifts.forget(keep=lambda g: g["id"][0] != ("h" if slot == HOST else "v") or record(g["chore"]))


# ---- what the screens say ---------------------------------------------------

def spell(secs):
    secs = max(1, round(secs))
    return "%d s" % secs if secs < 60 else "%d min %d s" % divmod(secs, 60)


def put_up(c):
    """The decorations that are on the finished page, without the gift boxes."""
    return [d for d in c["decos"] if not d.get("boxes")]


def report(c):
    """What was done, in plain words. Made by code from the ticked steps, never by the AI."""
    n = len(put_up(c))
    say = ["Done in %s." % spell(c["secs"]),
           "“%s” is ready%s, and a real browser checked the page." % (c["sign"], " with %d %s" % (n, "decoration" if n == 1 else "decorations") if n else "")]
    if c["gifts"]:
        say.append("I wrapped a gift for %s%s." % (room.joined([g["name"] for g in c["gifts"]]), ": send each person their own link" if c["slot"] == HOST else ""))
        if c.get("without"):
            say.append("There is nothing for %s: no cake and no cookies there." % room.joined(c["without"]))
    for s in c["steps"]:
        if s.get("tries") and s["state"] == "done":
            say.append("“%s” broke the page %s (%s), so I took the whole computer back in time and made it smaller."
                       % (s["idea"], "once" if s["tries"] == 1 else "twice", s["wrong"]))
        elif s["state"] == "left":
            say.append("I left out “%s”: it kept breaking the page." % s["idea"])
    if c.get("missed"):
        say.append("There were too many people for one chore: nothing yet for %s." % room.joined(c["missed"]))
    if c.get("unknown"):
        say.append("I could not make %s without the AI." % room.joined(["“%s”" % u for u in c["unknown"]]))
    say.append("The page is kept below. The live page is clean again.")
    return " ".join(say)


def view(slot):
    """The chore as its own screen shows it: the host's only to the host, a visitor's to anyone."""
    c = load(slot)
    if not c:
        return None
    rewind = None
    if c["rewinds"]:
        r = c["rewinds"][-1]
        since = time.time() - r["id"]
        if (r["rewinding"] and since < room.REWIND_LONGEST and c["status"] == "working") or \
                (not r["rewinding"] and since - (r.get("restore_s") or 0) < room.REWIND_SHOWN):
            rewind = dict(r, since=round(max(0, since), 1), undid=0, shot="", chore=True)
    done = c["status"] == "done" and os.path.isfile(shelf(c["id"] + ".html"))
    return {"id": c["id"], "text": c["text"], "status": c["status"], "why": c["why"], "due": c["due"], "sign": c["sign"],
            "steps": [{"what": s["what"], "state": s["state"], "note": s["note"]} for s in c["steps"]],
            "report": c.get("report", ""), "words": c.get("words") or (("%s. A quiet page, made with love." if c.get("quiet") else "%s! Here is a page made for you.") % c["sign"].rstrip("!") if c["sign"] else ""),
            "gifts": [{"name": g["name"], "what": g["what"], "url": "/gift/" + g["id"], "opened": gifts.opened(g["id"])} for g in c["gifts"]] if done else [],
            "page": "/chore/" + c["id"] if done else "", "rewind": rewind, "rewinds": len(c["rewinds"]),
            "finished": c.get("finished", 0), "stopping": c["status"] in LIVE and told_to_stop(c)}


def finished_page(cid):
    """The finished page itself, as it was on the Tree. It is only ever shown in the sandbox."""
    if re.fullmatch(ID, cid or "") and os.path.isfile(shelf(cid + ".html")) and record(cid):
        return open(shelf(cid + ".html"), "rb").read()
    return None
