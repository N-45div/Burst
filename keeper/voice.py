"""Burst's voice. Runs ON THE KEEPER, inside the web server.

Deepgram is reached through the Sprites connector, so no key is on this Sprite. Two things only,
both for the people at a party who find a screen hard to use:

- speak(text): the big screen says a line out loud (Flux TTS, POST /v2/speak, one whole MP3 back).
- listen(audio, kind): a guest says their wish into the phone and gets it back as words
  (Nova-3, POST /v1/listen). The guest checks the words before sending them.

Nothing here keeps a recording. A spoken line is kept in memory for the party, so the same line
is paid for once. That store is emptied when the party ends (however it ends, even from another
process) and when the guest book is wiped.

A budget for each day (UTC) caps what Deepgram can cost, whatever else goes wrong. When Deepgram
says no (no credit, a bad key, too many calls), the voice rests for a while. With no connector, or
while it rests, everything here quietly does nothing and the party goes on with text.
"""
import collections
import json
import os
import threading
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
SPEND = os.path.join(DATA, "voice-spend.json")       # what today has used: characters spoken, voices heard
GATEWAY_LIST = "http://sprite.internal/v1/gateway/list?provider=deepgram"
VOICE = "flux-sienna-en"         # one of Deepgram's featured Flux voices. Indian English: flux-priya-en
EAR = "nova-3"
DAY_CHARS = 25000                # characters the screens may speak in one day
DAY_LISTENS = 200                # recordings guests may send in one day
DAY_SECONDS = 1200.0             # seconds of guests' voices heard in one day
LINE_CHARS = 700                 # the longest line said at once (the party recap)
AUDIO_MAX = 160 * 1024           # the biggest recording taken (the phone stops at 8 seconds)
SLOWEST = 750                    # bytes a second of the thinnest voice recording (6 kbps): the longest it can be
PHONE = (8 * 32000 // 8 + 2048) / SLOWEST   # what a phone's recording (8 s at 32 kbps) is counted at before it is sent
TOO_LONG = 30.0                  # seconds no phone recording comes near (they stop at 8): one that long closes the day
LISTEN_WAIT = 30                 # seconds to wait for Deepgram's words
KINDS = {"audio/webm", "audio/ogg", "audio/mp4", "audio/mpeg", "audio/aac", "audio/wav", "audio/x-m4a"}
KEEP_LINES = 40                  # spoken lines kept for the party
KEEP_BYTES = 6 * 1024 * 1024
REST_SECS = 900                  # after Deepgram says no to the account, the voice rests this long

LOCK = threading.Lock()          # the store, the rest and the day's spend
SPEAKING = threading.Lock()      # one line made at a time, so the same line is never paid for twice
kept = collections.OrderedDict()  # text -> MP3 bytes, for one party
party_now = [None]               # which party the kept lines belong to
era = [0]                        # goes up each time the store is emptied: a line made across it is not kept
resting = {"until": 0.0, "why": ""}
_base = []
_looking = threading.Lock()


class Quiet(Exception):
    """The voice cannot do this now. The message is shown to the person who asked."""


def _look():
    found = None
    try:
        with urllib.request.urlopen(GATEWAY_LIST, timeout=6) as r:
            for c in json.load(r).get("connections") or []:
                if c.get("provider") == "deepgram" and c.get("gateway_base_url"):
                    found = c["gateway_base_url"].rstrip("/")
    except Exception:
        pass
    _base[:] = [found, time.time()]


def _look_later():
    if _looking.acquire(blocking=False):
        def run():
            try:
                _look()
            finally:
                _looking.release()
        threading.Thread(target=run, daemon=True).start()


def base(wait=True):
    """The connector's address, or None when Deepgram is not connected. A "no" is asked again after a minute.
    With wait=False it never waits on the network: the room asks this while it holds its lock."""
    stale = not _base or (not _base[0] and time.time() - _base[1] > 60)
    if stale:
        if not wait:
            _look_later()
            return _base[0] if _base else None
        with _looking:
            if not _base or (not _base[0] and time.time() - _base[1] > 60):
                _look()
    return _base[0]


def today():
    return time.strftime("%Y-%m-%d", time.gmtime())


def spent():
    """What today has used. A file from another day counts as nothing used yet. A file that cannot be
    read counts as a full day, but only on the day it was last written: the voice never spends without
    knowing what it has spent, and the next day starts from nothing (its first count writes a good file)."""
    try:
        s = json.load(open(SPEND, encoding="utf-8"))
        if not isinstance(s, dict):
            raise ValueError("not a dict")
    except FileNotFoundError:
        s = {}
    except Exception:
        try:
            written = time.strftime("%Y-%m-%d", time.gmtime(os.path.getmtime(SPEND)))
        except OSError:
            written = today()
        if written != today():
            return {"day": today(), "chars": 0, "listens": 0, "seconds": 0.0}
        return {"day": today(), "chars": DAY_CHARS, "listens": DAY_LISTENS, "seconds": DAY_SECONDS}
    if s.get("day") != today():
        return {"day": today(), "chars": 0, "listens": 0, "seconds": 0.0}
    return {"day": today(), "chars": int(s.get("chars") or 0), "listens": int(s.get("listens") or 0),
            "seconds": float(s.get("seconds") or 0)}


def spend(**more):
    """Add to today's spend. Called with LOCK held. Nothing goes below zero."""
    s = spent()
    for k, v in more.items():
        s[k] = max(0, s[k] + v)
    os.makedirs(DATA, exist_ok=True)
    tmp = SPEND + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f)
    os.replace(tmp, SPEND)


def longest(audio):
    """The longest a recording of this size could be, counted before it is sent (a phone's is about 8 seconds)."""
    return max(8.0, len(audio) / SLOWEST)


def why_not(ear=False, wait=True, need=8.0):
    """Why the voice cannot be used right now, or "" when it can. need: seconds a recording may take."""
    with LOCK:
        if time.time() < resting["until"]:
            return "The voice is resting for a while (%s)." % resting["why"]
        s = spent()
        if ear and (s["listens"] >= DAY_LISTENS or s["seconds"] + need > DAY_SECONDS):
            return "Burst has listened to enough voices for today. Type your wish instead."
        if not ear and s["chars"] >= DAY_CHARS:
            return "The voice has said enough for today."
    if not base(wait):
        return "The voice is not connected."
    return ""


def ready():
    """True when the screens may speak. Never waits on the network."""
    return not why_not(wait=False)


def can_listen():
    """True when a phone's recording would still fit in today's listening. Never waits on the network."""
    return not why_not(ear=True, wait=False, need=PHONE)


def close_ears(day, why):
    """No more listening today. A recording made by hand, not by a phone, can only cost this once a day."""
    with LOCK:
        if spent()["day"] == day:
            spend(seconds=DAY_SECONDS)
    print("voice: no more listening today (%s)" % why, flush=True)


def rest(why):
    with LOCK:
        resting["until"], resting["why"] = time.time() + REST_SECS, why
    print("voice: resting for %d min (%s)" % (REST_SECS // 60, why), flush=True)


def post(path, data, kind, timeout):
    """One call to Deepgram through the gateway. Returns the body, or raises Quiet with a short reason."""
    req = urllib.request.Request(base() + path, data=data, method="POST", headers={"Content-Type": kind})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read(8 * 1024 * 1024)
    except urllib.error.HTTPError as e:
        # Only the code goes in the log: Deepgram's answer could repeat what was said or heard.
        print("voice: Deepgram said %d" % e.code, flush=True)
        if e.code in (401, 402, 403, 429):
            rest({401: "the key was refused", 402: "no credit left", 403: "not allowed",
                  429: "too many calls"}[e.code])
        raise Quiet("The voice did not work this time.")
    except Exception as e:
        print("voice: could not reach Deepgram (%s)" % type(e).__name__, flush=True)
        q = Quiet("The voice did not work this time.")
        # Too slow: Deepgram may have heard it all and charged for it, so the caller counts the worst.
        q.slow = isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError)
        raise q


def plain(text):
    """A line as it may be said: printable, one space between words, no angle brackets, not too long
    (a long line is cut at a word)."""
    text = " ".join("".join(c for c in (text or "") if c.isprintable() and c not in "<>").split())
    if len(text) > LINE_CHARS:
        text = text[:LINE_CHARS - 3].rsplit(" ", 1)[0].rstrip(",;:") + "..."
    return text


def party(key):
    """The party now on (None when none is). Lines kept for another party are forgotten. The room calls this
    each time it looks at itself, so a party closed by another process is forgotten here too."""
    with LOCK:
        if key != party_now[0]:
            party_now[0] = key
            kept.clear()
            era[0] += 1


def speak(text, charge=None, still=None):
    """The MP3 of one line. Raises Quiet when the voice cannot say it now.
    charge(n), when given, is asked before Deepgram is paid for n characters, and may raise Quiet (web.py's
    asks still() again there, in the same hold of the room's lock as the count, so a wipe cannot come between).
    still(), when given, says whether the line is still true now: it is asked again once this request's turn
    to speak has come, so a line made from before a wipe or a close is never paid for, said or kept."""
    text = plain(text)
    if not text:
        raise Quiet("There is nothing to say.")
    with LOCK:
        if text in kept:
            kept.move_to_end(text)
            return kept[text]
    with SPEAKING:
        with LOCK:
            if text in kept:                  # another request made it while this one waited
                return kept[text]
            began = era[0]                    # before still(): a wipe or close from here on is always noticed
        if still and not still():
            raise Quiet("That moment has passed.")
        why = why_not()
        if why:
            raise Quiet(why)
        with LOCK:
            if spent()["chars"] + len(text) > DAY_CHARS:     # this line too must fit in today's share
                raise Quiet("The voice has said enough for today.")
        if charge:
            charge(len(text))
        with LOCK:
            spend(chars=len(text))            # written down before asking: a crash never spends unseen
        mp3 = post("/v2/speak?model=%s&encoding=mp3" % VOICE, json.dumps({"text": text}).encode(),
                   "application/json", timeout=30)
        if not mp3:
            raise Quiet("The voice did not work this time.")
        with LOCK:
            if era[0] == began:               # the party did not end, nor the book get wiped, meanwhile
                kept[text] = mp3
                while len(kept) > KEEP_LINES or sum(len(v) for v in kept.values()) > KEEP_BYTES:
                    kept.popitem(last=False)
        return mp3


def usable(audio, kind):
    """Raises Quiet unless this recording can be sent to Deepgram now. Returns the plain kind of audio."""
    kind = (kind if isinstance(kind, str) else "").split(";")[0].strip().lower()
    if kind not in KINDS:
        raise Quiet("This phone records in a way Burst cannot read. Type your wish instead.")
    if not audio:
        raise Quiet("Nothing was recorded. Try again.")
    if len(audio) > AUDIO_MAX:
        raise Quiet("That was too long. Say your wish in a few words.")
    why = why_not(ear=True, need=longest(audio))
    if why:
        raise Quiet(why)
    return kind


def listen(audio, kind):
    """The words in one short recording. Raises Quiet when they cannot be heard now.

    Before asking, the longest this recording could be is counted against the day (by its size, at the
    thinnest bitrate), so recordings sent at once cannot pass the budget together. After the answer, the
    count is put right with the length Deepgram heard. A call that fails keeps its count."""
    kind = usable(audio, kind)
    most = longest(audio)
    with LOCK:
        s = spent()                           # asked again under the lock: two at once cannot both pass
        if s["listens"] >= DAY_LISTENS or s["seconds"] + most > DAY_SECONDS:
            raise Quiet("Burst has listened to enough voices for today. Type your wish instead.")
        spend(listens=1, seconds=most)
        day = s["day"]
    try:
        raw = post("/v1/listen?model=%s&smart_format=true&language=en" % EAR, audio, kind, timeout=LISTEN_WAIT)
    except Quiet as q:
        if getattr(q, "slow", False):         # a phone's 8 seconds come back in about half a second
            close_ears(day, "Deepgram took too long to listen")
        raise
    try:
        d = json.loads(raw)
        words = d["results"]["channels"][0]["alternatives"][0]["transcript"]
        seconds = float((d.get("metadata") or {}).get("duration") or 0)
    except Exception:
        raise Quiet("The voice did not work this time.")
    with LOCK:
        if spent()["day"] == day:             # past midnight, the new day owes nothing for the old one
            spend(seconds=max(0.0, seconds) - most)
    if seconds > TOO_LONG:
        close_ears(day, "a recording of %d seconds" % seconds)
        raise Quiet("That was too long. Say your wish in a few words.")
    words = plain(words)
    if not words:
        raise Quiet("Burst could not hear any words. Try again, a little closer to the phone.")
    return words


def forget():
    """The guest book was wiped, or the party is over: no spoken line with a guest's name is kept."""
    with LOCK:
        kept.clear()
        era[0] += 1
