#!/usr/bin/env python3
"""Voice test. Runs ON THE KEEPER. No real Deepgram call, no AI turn, no real guest.

A stand-in Deepgram runs inside this test, and so does a second copy of the web server, on its own port,
with its own room file and its own score file. The live server, the real room and the real guest book are
never touched. It checks what the big screen says and when, the recap, a guest's recording, who may make
Deepgram work at all, the caps and the day's budget, the rest after Deepgram says no, that spoken lines
are forgotten with the party, and then the real pages in a browser: the host screen speaks with captions
and the recap, and a phone with a pretend microphone gets its spoken wish back as words.

Usage: python3 voicetest.py
"""
import base64
import http.client
import io
import json
import math
import os
import shutil
import socket
import struct
import sys
import tempfile
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import guests
import room
import turn
import voice
import web

STAND_IN = 8096
WEB = 8097
BASE = "http://127.0.0.1:%d" % WEB
ADA, BEN = "ada-test-token-1", "ben-test-token-2"
bad = 0
calls = []                    # (path, content type, body) for every call the stand-in Deepgram got
deepgram = {"speak": 200, "listen": 200, "words": "A disco ball, please.", "wait": 0, "sound": None, "duration": 2.5}


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-66s %s %s" % (what, "PASS" if ok else "FAIL", str(detail)[:120]))


def tone(frames=16000):
    """A real sound (WAV, 2 seconds unless told), so a browser can play what the stand-in says."""
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(b"".join(struct.pack("<h", int(6000 * math.sin(i * 2 * math.pi * 440 / 8000))) for i in range(frames)))
    return out.getvalue()


TONE = tone()
LONG = tone(48000)            # 6 seconds: long enough to press mute in the middle


class Deepgram(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        calls.append((self.path, self.headers.get("Content-Type"), body))
        time.sleep(deepgram["wait"])
        if self.path.startswith("/v2/speak"):
            if deepgram["speak"] != 200:
                return self.answer(deepgram["speak"], b'{"err_msg":"no"}', "application/json")
            return self.answer(200, deepgram["sound"] or TONE, "audio/mpeg")
        if self.path.startswith("/v1/listen"):
            if deepgram["listen"] != 200:
                return self.answer(deepgram["listen"], b'{"err_msg":"no"}', "application/json")
            out = {"metadata": {"duration": deepgram["duration"]},
                   "results": {"channels": [{"alternatives": [{"transcript": deepgram["words"]}]}]}}
            return self.answer(200, json.dumps(out).encode(), "application/json")
        self.answer(404, b"{}", "application/json")

    def answer(self, code, body, kind):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def ask(path, body=None, token="", host=False, kind="application/json", raw=None):
    c = http.client.HTTPConnection("127.0.0.1", WEB, timeout=30)
    heads = {"Content-Type": kind}
    if token:
        heads["X-Burst-Token"] = token
    if host:
        heads["X-Burst-Host"] = room.host_key()
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    try:
        c.request("POST" if data is not None else "GET", path, body=data, headers=heads)
        r = c.getresponse()
        out = r.read()
    except (BrokenPipeError, ConnectionResetError):
        return 0, {}          # the server answered and hung up before taking it all: it was refused
    finally:
        c.close()
    try:
        return r.status, json.loads(out or b"{}")
    except ValueError:
        return r.status, {}


def real_party():
    """A real party is on the Tree. Its page shows in the live frame, so no picture is taken: the pictures stay public,
    and a party's page must go when the host wipes the book."""
    return turn.party_is_on() or bool(turn.load_state().get("party"))


PUBLIC = "burst-keeper-bizim.sprites.app"      # where the real host screen lives


def picture(page, name, part=None):
    """A real screen for the public page's "What a party looks like" (web.PICTURES), with made-up guests.
    Taken only when BURST_PICTURES=1."""
    if os.environ.get("BURST_PICTURES") != "1":
        return          # the public page's pictures were checked by eye: only a run that asks for new ones replaces them
    if real_party():
        print("   (no picture %s: a real party is on the Tree)" % name)
        return
    try:
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "pics")
        os.makedirs(folder, exist_ok=True)
        page.wait_for_timeout(900)                                  # let the cards finish coming in
        if "/host" in page.url:
            # This test's server runs on 127.0.0.1. The real host screen shows the Keeper's own address, and its
            # code leads there: the picture shows that. (The screen's next look writes into a hidden copy.)
            page.evaluate("""p => { const w = document.getElementById('where'), ghost = w.cloneNode();
                ghost.hidden = true; w.id = 'whereShown'; w.textContent = p + '/play'; w.after(ghost);
                document.getElementById('qr').innerHTML = qrSvg('https://' + p + '/play#' + document.getElementById('code').textContent); }""", PUBLIC)
        (page.locator(part) if part else page).screenshot(path=os.path.join(folder, name + ".tmp.jpg"), type="jpeg", quality=82)
        os.replace(os.path.join(folder, name + ".tmp.jpg"), os.path.join(folder, name))
    except Exception as e:
        print("   (no picture %s: %s)" % (name, repr(e)[:80]))


def party(**change):
    """Write the test's room: Ada from Pune (found on the map) and Ben (his town was never found)."""
    now = time.time()
    # The Tree is not dressed for this room, so its sign is the Tree's own: "Merry Christmas", under a tree.
    r = {"open": True, "code": "XMAS", "sign": "Merry Christmas", "picture": "\U0001F384", "dressed": False,
         "opened": now - 600, "closes": now + 900, "day": "2026-12-29", "turn": 0, "status": "idle",
         "building": None, "last": None, "wishes_used": 0,
         "players": [{"id": ADA, "name": "Ada", "seen": now, "wins": 0, "book": "Ada", "polled": True, "city": "Pune",
                      "place": {"lat": 18.5, "lon": 73.9, "tz": "Asia/Kolkata"}},
                     {"id": BEN, "name": "Ben", "seen": now, "wins": 0, "book": "Ben", "polled": True, "city": "Thrissur"}]}
    r.update(change)
    with room.LOCK:
        room.save(r)
    return r


def ungap():
    """The 2 seconds between two recordings have passed."""
    with room.LOCK:
        r = room.load()
        for e in r.get("ears", {}).values():
            e["t"] = 0
        room.save(r)


def raw(token, length, first=b"{"):
    """A recording request sent by hand: the headers and only the first bytes of its body."""
    s = socket.create_connection(("127.0.0.1", WEB), timeout=10)
    s.sendall(("POST /api/listen HTTP/1.1\r\nHost: test\r\nContent-Type: application/json\r\nX-Burst-Token: %s\r\n"
               "Content-Length: %d\r\n\r\n" % (token, length)).encode() + first)
    return s


def ears(name="ada"):
    return room.load().get("ears", {}).get(name, {})


def said(about, t, **more):
    return ask("/api/host/say", dict({"about": about, "t": t}, **more), host=True)


def recording():
    return base64.b64encode(b"\x1aE\xdf\xa3" + os.urandom(3000)).decode()     # webm starts like this


def main():
    tmp = tempfile.mkdtemp(prefix="voicetest-")
    # The test's own room, score and spend files: the live server keeps its own.
    room.ROOM, room.STATE = os.path.join(tmp, "room.json"), os.path.join(tmp, "state.json")
    voice.SPEND = os.path.join(tmp, "voice-spend.json")
    turns = []
    room.run_turn = lambda *a: turns.append(a)            # closing a test room never touches the Tree
    voice._base[:] = ["http://127.0.0.1:%d" % STAND_IN, time.time()]
    voice.forget()
    servers = [ThreadingHTTPServer(("127.0.0.1", STAND_IN), Deepgram), ThreadingHTTPServer(("127.0.0.1", WEB), web.Handler)]
    for s in servers:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        server_checks()
        browser_checks()
    finally:
        for s in servers:
            s.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    print("\nvoice test: %s" % ("ALL PASS" if not bad else "%d FAILED" % bad))
    sys.exit(1 if bad else 0)


def server_checks():
    now = time.time()
    json.dump({"round": 7, "hits": 2, "record": 9, "events": [
        {"t": "2020-01-01T00:00:00Z", "round": 1, "hit": 1, "ok": False, "player": "Ada", "wish": "an old party", "name": "x"},
        {"t": "2099-01-01T00:00:00Z", "round": 7, "hit": 1, "ok": True, "player": "Ada", "wish": "falling snow", "name": "Snow"},
        {"t": "2099-01-01T00:00:01Z", "round": 7, "hit": 2, "ok": False, "player": "Ada", "wish": "a dancing cat.", "name": "Cat",
         "restore_s": 3.2},
        {"t": "2099-01-01T00:00:02Z", "round": 8, "hit": 1, "ok": True, "player": "Ben", "wish": "balloons", "name": "Balloons"},
        {"t": "2099-01-01T00:00:03Z", "round": 8, "hit": 2, "ok": True, "player": "A visitor", "wish": "x", "name": "y"},
        {"t": "2099-01-01T00:00:04Z", "kind": "note", "round": 8, "hit": 2, "ok": True, "name": "kept"},
        {"t": "2099-01-01T00:00:05Z", "round": 9, "hit": 1, "ok": False, "guest": True, "name": "a guest's wish",
         "restore_s": 95.0, "restored": False},
        {"t": "2099-01-01T00:00:06Z", "round": 10, "hit": 1, "ok": False, "player": "Ben", "wish": "a rocket.", "name": "Rocket",
         "restored": False, "rewinding": True}]},
        open(room.STATE, "w"))

    # Who may make Deepgram work
    party(welcome={"name": "Ada", "who": "granddaughter", "city": "Pune", "back": False, "t": now})
    code, v = ask("/api/host/room", host=True)
    check("the host screen is told the voice is ready", code == 200 and v.get("voice") is True, v.get("voice"))
    code, out = ask("/api/host/say", {"about": "welcome", "t": now})
    check("a stranger cannot make the big screen speak", code == 403 and not calls, code)
    code, out = ask("/api/host/say", {"about": "recap"}, kind="text/plain")
    check("a page in the sandbox cannot either (not JSON)", code == 415 and not calls, code)

    # What the big screen says
    code, out = said("welcome", now)
    text = out.get("text", "")
    check("a new guest is greeted by name, who they are and found town", text == "Say hello to Ada, the granddaughter from Pune!", text)
    check("the line comes back as sound", out.get("audio") and base64.b64decode(out["audio"]) == TONE)
    sent = calls[-1] if calls else ("", "", b"{}")
    check("Deepgram is asked with the Flux voice, as MP3", sent[0] == "/v2/speak?model=flux-sienna-en&encoding=mp3"
          and sent[1] == "application/json" and json.loads(sent[2]) == {"text": text}, sent[0])
    before = len(calls)
    code, again = said("welcome", now)
    check("the same line again is not paid for twice", code == 200 and again.get("audio") == out.get("audio") and len(calls) == before)
    code, out = said("welcome", now - 50)
    check("a moment that is not on screen is never said", code == 409 and len(calls) == before, code)
    code, out = said("weather", now)
    check("only the room's own moments can be said", code == 409 and len(calls) == before, code)

    party(welcome={"name": "Ben", "who": "My Neighbour", "city": "Thrissur", "back": True, "last_day": "28 Dec 2026",
                   "last_wish": "a snowman.", "last_party": "Merry Christmas", "t": now + 1})
    code, out = said("welcome", now + 1)
    check("a guest who is back hears who they are and what they brought last time",
          out.get("text") == "Ben is back, the neighbour! Last time, on 28 December, Ben brought a snowman.", out.get("text"))
    party(welcome={"name": "Ben", "who": "", "city": "Thrissur", "back": True, "last_day": "30 Dec 2025",
                   "last_wish": "", "last_party": "Merry Christmas", "t": now + 1.2})
    code, out = said("welcome", now + 1.2)
    check("a day from another year is said with its year",
          out.get("text") == "Ben is back! Last time, on 30 December 2025, Ben came to Merry Christmas.", out.get("text"))
    party(welcome={"name": "Ben", "who": "", "city": "Thrissur", "back": False, "t": now + 1.5})
    code, out = said("welcome", now + 1.5)
    check("a town that was never found on the map is not said", out.get("text") == "Say hello to Ben!", out.get("text"))
    party(welcome={"name": "Ada", "who": "", "city": "Pune", "back": False, "t": now + 1.7})
    code, out = said("welcome", now + 1.7)
    check("with only a town, no comma: Ada from Pune", out.get("text") == "Say hello to Ada from Pune!", out.get("text"))
    party(welcome={"name": "Ada", "who": "", "city": "Pune", "back": True, "last_day": "28 Dec 2026",
                   "last_wish": "a snowman", "last_party": "Merry Christmas", "t": now + 1.8})
    code, out = said("welcome", now + 1.8)
    check("back, with only a town: Ada from Pune is back (not 'back from Pune')",
          out.get("text") == "Ada from Pune is back! Last time, on 28 December, Ada brought a snowman.", out.get("text"))
    # What guests really type in "Who are you to the host?", as the big screen says it.
    asked = {"Her daughter": "the daughter from Pune", "his sister": "the sister from Pune", "Best Friend": "the best friend from Pune",
             "<b>granddaughter</b> of Rose & more": "granddaughter of Rose, from Pune", "Uncle Tom": "Uncle Tom, from Pune",
             "Rose\u2019s cousin": "Rose\u2019s cousin, from Pune", "me": "from Pune", "from work": "from Pune", "nobody": "from Pune",
             "Maya's best friend from ": "Maya\u2019s best friend, from Pune", "a friend from work": "the friend from work, from Pune",
             "the host": "the host from Pune", "Maya": "from Pune", "my best friend": "the best friend from Pune"}
    wrong = {typed: room.about_guest(guests.clean_who(typed), "Pune") for typed in asked}
    wrong = {typed: got for typed, got in wrong.items() if got != asked[typed]}
    check("what a guest typed is said kindly: no 'the her daughter', no 'the me'", not wrong, wrong)

    party(status="working", building={"player": "Ada", "wish": "<b>falling snow</b>!", "t": now + 2})
    code, out = said("building", now + 2)
    check("a wish is said while it is built", out.get("text") == "Ada from Pune wishes for bfalling snow/b!", out.get("text"))
    check("no angle brackets ever reach the voice", "<" not in json.loads(calls[-1][2])["text"], calls[-1][2][:80])

    party(last={"kind": "hit", "player": "Ada", "wish": "snow", "hit": 4, "next": "Ben", "t": now + 3})
    code, out = said("last", now + 3)
    check("a hit that held is said, and whose turn it is now", out.get("text") == "It held! That was hit number 4. Ben, your turn!", out.get("text"))
    party(last={"kind": "burst", "player": "Ada", "wish": "snow", "restore_s": 3.4, "t": now + 4})
    code, out = said("last", now + 4)
    check("a burst is said, with the rewind", out.get("text") == "Boom! Ada's wish burst the page. Ada wins the round! "
          "The whole computer went back in time in 3 seconds.", out.get("text"))
    real = room.guests.brought                   # the test's turns never reach the real guest book
    room.guests.brought = lambda *a, **k: None
    r = party(status="working", building={"player": "Ada", "wish": "snow", "t": now + 4.5})
    room.write_down(r["opened"], "Ada", {"kind": "hit", "player": "Ada", "wish": "snow", "hit": 5, "t": time.time()}, ADA)
    nxt = (room.load().get("last") or {}).get("next")
    room.guests.brought = real
    check("when a wish ends, whose turn is next is written down for the voice", nxt == "Ben", nxt)
    party(last={"kind": "burst", "player": "Ada", "wish": "snow", "restored": False, "t": now + 5})
    code, out = said("last", now + 5)
    check("a rewind that did not work is said plainly", out.get("text", "").endswith("The rewind did not work this time."), out.get("text"))
    party(last={"kind": "miss", "player": "Ada", "wish": "snow", "why": "x", "t": now + 6})
    code, out = said("last", now + 6)
    check("a miss is not said", code == 409, code)

    before = len(calls)
    party(welcome={"name": "Ada", "who": "", "city": "Pune", "back": False, "t": now + 7})
    code, out = said("welcome", now + 7, quiet=True)
    check("a screen with its sound off gets the words only, for nothing", out.get("text") and out.get("audio") is None
          and len(calls) == before)

    # The recap
    party()
    code, out = ask("/api/host/say", {"about": "recap"}, host=True)
    text = out.get("text", "")
    print("    recap: " + text)
    check("the recap says the party and who came from where", text.startswith("What a party! Merry Christmas! 2 friends came, from Pune."), text[:90])
    check("the recap counts this party's wishes only, a wiped one too", "You made 5 wishes. The page held 2 of them and burst 3 times." in text)
    check("the recap says who burst it, never a wiped guest", "Ada burst it, asking for a dancing cat." in text
          and "Ben burst it, asking for a rocket." in text and text.count("burst it") == 2)
    check("the recap says the rewind of the Tree's Sprite", "Then, the whole computer went back in time, in about 3 seconds." in text)
    check("a rewind that did not work is not counted as one", "Once, the rewind did not work." in text and "about 49" not in text)
    check("a rewind still running is not called a failure", "rewinds did not work" not in text)
    check("the recap thanks everyone", text.endswith("Thank you for coming, Ada and Ben!"))
    check("the recap is spoken too", bool(out.get("audio")))
    keep = open(room.STATE, encoding="utf-8").read()
    long_wish = "a very long wish about a giant golden reindeer pulling a sleigh full of"
    json.dump({"events": [{"t": "2099-02-01T00:00:%02dZ" % i, "round": 20 + i, "hit": 1, "ok": False, "player": "Maximiliana%d" % i,
                           "wish": long_wish, "name": "x", "restore_s": 3.0} for i in range(6)]}, open(room.STATE, "w"))
    many = [{"id": "p%d" % i, "name": "Maximiliana%d" % i, "seen": time.time(), "wins": 0, "book": "M%d" % i,
             "city": "Thiruvananthapuram %d" % i, "place": {"lat": 8.5, "lon": 76.9}} for i in range(8)]
    party(players=many, sign="Happy Diwali and New Year Ma")
    code, out = ask("/api/host/say", {"about": "recap", "quiet": True}, host=True)
    text = out.get("text", "")
    check("a long party's recap fits in one line, cut at a whole sentence", len(text) <= voice.LINE_CHARS
          and text.endswith("Maximiliana7!") and text.count("burst it") == 2, "%d chars" % len(text))
    open(room.STATE, "w").write(keep)
    party(players=[], opened=time.time() + 4 * 10 ** 9)      # opened after every pretend turn (year 2099)
    code, out = ask("/api/host/say", {"about": "recap", "quiet": True}, host=True)
    check("an empty party gets a kind recap", "Nobody has joined yet" in out.get("text", "") and "Nobody has made a wish yet" in out.get("text", ""), out.get("text"))
    with room.LOCK:
        room.save(dict(room.load(), open=False))
    code, out = ask("/api/host/say", {"about": "recap"}, host=True)
    check("no recap when no party is on", code == 409, code)

    # Forgotten with the party
    party(welcome={"name": "Ada", "who": "", "city": "Pune", "back": False, "t": now + 8})
    said("welcome", now + 8)
    check("a spoken line is kept during the party", len(voice.kept) > 0, len(voice.kept))
    room.close_room()
    check("closing the room forgets every spoken line", len(voice.kept) == 0, len(voice.kept))
    party(welcome={"name": "Ada", "who": "", "city": "Pune", "back": False, "t": now + 9})
    said("welcome", now + 9)
    room.forget(hit_list=False)
    check("wiping the guest book forgets them too", len(voice.kept) == 0, len(voice.kept))
    party(welcome={"name": "Cleo", "who": "", "city": "", "back": False, "t": now + 12})
    deepgram["wait"] = 1.5
    slow = threading.Thread(target=said, args=("welcome", now + 12))
    slow.start()
    time.sleep(0.6)
    room.close_room()                                   # the party ends while the line is being made
    slow.join()
    deepgram["wait"] = 0
    check("a line made while the party ended is not kept", "Say hello to Cleo!" not in voice.kept, list(voice.kept)[:2])
    party(welcome={"name": "Dev", "who": "", "city": "", "back": False, "t": now + 13})
    said("welcome", now + 13)
    with room.LOCK:
        room.save(dict(room.load(), open=False))        # as if another process closed the room
    ask("/api/host/room", host=True)
    check("a party closed by another process is forgotten too", len(voice.kept) == 0, len(voice.kept))
    party(welcome={"name": "Eve", "who": "", "city": "", "back": False, "t": now + 15},
          building={"player": "Ada", "wish": "a kite", "t": now + 16}, status="working")
    deepgram["wait"] = 1.5
    calls.clear()
    first = threading.Thread(target=said, args=("building", now + 16))
    first.start()
    time.sleep(0.4)
    answers = []
    second = threading.Thread(target=lambda: answers.append(said("welcome", now + 15)))
    second.start()                                       # its words are made now, then it waits its turn to speak
    time.sleep(0.4)
    room.forget(hit_list=False)                          # the host wipes the book meanwhile
    first.join(); second.join()
    deepgram["wait"] = 0
    out = answers[0][1] if answers else {}
    check("a line made before a wipe is not paid for or said after it", out.get("audio") is None
          and "passed" in out.get("why", "") and len(calls) == 1 and not voice.kept, (out.get("why"), len(calls)))

    # A guest's recording
    party()
    calls.clear()
    code, out = ask("/api/listen", {"audio": recording(), "type": "audio/webm"}, token="nobody")
    check("a stranger cannot make Deepgram listen", code == 409 and not calls, out.get("error"))
    code, out = ask("/api/listen", {"audio": recording(), "type": "audio/webm"}, token=BEN)
    check("a guest whose turn it is not cannot either", code == 409 and "not your turn" in out.get("error", "") and not calls, out.get("error"))
    code, v = ask("/api/room", token=ADA)
    check("the guest whose turn it is may say a wish", v.get("ear") is True and v.get("your_turn") is True, v.get("ear"))
    audio = recording()
    code, out = ask("/api/listen", {"audio": audio, "type": "audio/webm;codecs=opus"}, token=ADA)
    check("their words come back to check", code == 200 and out.get("text") == "A disco ball, please.", out)
    sent = calls[-1] if calls else ("", "", b"")
    check("Deepgram is asked with Nova-3, with the recording as it was", sent[0] == "/v1/listen?model=nova-3&smart_format=true&language=en"
          and sent[1] == "audio/webm" and sent[2] == base64.b64decode(audio), sent[0])
    check("a spoken wish is not sent onto the page by itself", room.load()["status"] == "idle" and room.load()["wishes_used"] == 0)
    code, out = ask("/api/listen", {"audio": recording(), "type": "audio/webm"}, token=ADA)
    check("one moment between two recordings", code == 409 and "One moment" in out.get("error", ""), out.get("error"))
    ungap()
    n = room.load()["listens"]
    code, out = ask("/api/listen", {"audio": recording(), "type": "video/mp4"}, token=ADA)
    check("a kind of sound Burst cannot read is refused and not counted", code == 409 and "cannot read" in out.get("error", "")
          and room.load()["listens"] == n, out.get("error"))
    code, out = ask("/api/listen", {"audio": recording(), "type": 123}, token=ADA)
    check("a kind that is not words is refused, not a crash", code == 409, code)
    code, out = ask("/api/listen", {"audio": "not base64!!", "type": "audio/webm"}, token=ADA)
    check("a broken recording is refused", code == 400, code)
    code, out = ask("/api/listen", raw=b"{" + b" " * (web.LISTEN_MAX + 10) + b"}", token=ADA)
    check("a recording that is far too long is refused", code in (413, 0), code)
    big = base64.b64encode(os.urandom(voice.AUDIO_MAX + 1)).decode()
    code, out = ask("/api/listen", {"audio": big, "type": "audio/webm"}, token=ADA)
    check("one just over the size is refused too", code == 409 and "too long" in out.get("error", ""), out.get("error"))
    began = time.time()
    s1 = raw("nobody", 200000)                           # says it is big, sends one byte: a server that read first would wait
    got = s1.recv(64)
    s1.close()
    check("a stranger's big upload is turned away unread, at once", b" 409 " in got[:20] and time.time() - began < 3, got[:20])
    ungap()
    s1, s2 = raw(ADA, 100000), raw(ADA, 100000)          # two recordings being taken in, slowly
    time.sleep(0.5)
    s3 = raw(ADA, 100000)
    third = s3.recv(64)
    for x in (s1, s2, s3):
        x.close()
    time.sleep(0.5)
    check("only two recordings are taken in at once", b" 429 " in third[:20] and web.EARS._value == 2, (third[:20], web.EARS._value))
    deepgram["words"] = "   "
    ungap()
    code, out = ask("/api/listen", {"audio": recording(), "type": "audio/mp4"}, token=ADA)
    check("silence is said kindly", code == 409 and "could not hear any words" in out.get("error", ""), out.get("error"))
    deepgram["words"] = "A disco ball, please."
    with room.LOCK:
        r = room.load(); r["ears"]["ada"] = {"n": room.MAX_LISTENS_EACH, "t": 0}; room.save(r)
    code, v = ask("/api/room", token=ADA)
    code2, out = ask("/api/listen", {"audio": recording(), "type": "audio/webm"}, token=ADA)
    check("a guest's share of listening runs out", v.get("ear") is False and code2 == 409 and "enough talking" in out.get("error", ""), out.get("error"))
    with room.LOCK:                                    # Ada joins again (as join() would write her: "Ada 2", book "Ada")
        r = room.load()
        r["players"].append({"id": "ada-again-token", "name": "Ada 2", "book": "Ada", "seen": time.time(), "wins": 0})
        r["turn"] = 2; r["players"][0]["seen"] = r["players"][1]["seen"] = 0
        room.save(r)
    code, v = ask("/api/room", token="ada-again-token")
    check("joining again under the same name does not start the count over", v.get("your_turn") is True and v.get("ear") is False, v.get("ear"))
    check("the names recordings are counted by are kept during the party", "ada" in room.load().get("ears", {}))
    room.forget(hit_list=False)
    check("wiping the guest book forgets those names", "ears" not in room.load())
    with room.LOCK:
        r = room.load(); r["ears"] = {"ada": {"n": 1, "t": 0}}; room.save(r)
    room.close_room()
    check("so does closing the room", "ears" not in room.load())
    s = voice.spent()
    check("the day's spend is written down, put right with what was heard", s["listens"] == 2 and abs(s["seconds"] - 5.0) < 0.01
          and s["chars"] > 100, s)
    json.dump(dict(s, seconds=voice.DAY_SECONDS - 30), open(voice.SPEND, "w"))
    party()
    calls.clear()
    code, out = ask("/api/listen", {"audio": base64.b64encode(os.urandom(60000)).decode(), "type": "audio/ogg"}, token=ADA)
    check("a recording that could be longer than the day has left is not sent", code == 409 and "enough voices" in out.get("error", "")
          and not calls, out.get("error"))
    check("and it uses up nobody's share", room.load().get("listens", 0) == 0 and not ears(), room.load().get("ears"))
    code, v = ask("/api/room", token=ADA)
    check("and the phone stops offering the microphone when a phone's recording cannot fit", v.get("ear") is False, v.get("ear"))
    json.dump(dict(s), open(voice.SPEND, "w"))
    party()
    deepgram["duration"] = 120.0
    code, out = ask("/api/listen", {"audio": recording(), "type": "audio/ogg"}, token=ADA)
    deepgram["duration"] = 2.5
    check("a recording that lasted minutes is refused and closes the day's listening", code == 409 and "too long" in out.get("error", "")
          and voice.spent()["seconds"] >= voice.DAY_SECONDS, (out.get("error"), voice.spent()["seconds"]))
    json.dump(dict(s), open(voice.SPEND, "w"))
    party()
    voice.LISTEN_WAIT, deepgram["wait"] = 1, 2
    code, out = ask("/api/listen", {"audio": recording(), "type": "audio/ogg"}, token=ADA)
    voice.LISTEN_WAIT, deepgram["wait"] = 30, 0
    time.sleep(1.5)                                      # the stand-in finishes its slow answer
    check("when Deepgram is too slow, the worst is counted: listening closes for today", code == 409
          and voice.spent()["seconds"] >= voice.DAY_SECONDS, (out.get("error"), voice.spent()["seconds"]))
    json.dump(dict(s), open(voice.SPEND, "w"))
    calls.clear()
    party(welcome={"name": "Ada", "who": "", "city": "Pune", "back": False, "t": now + 14}, spoken=room.MAX_SPOKEN - 5)
    code, out = said("welcome", now + 14)
    check("one party cannot use up the day's voice", out.get("audio") is None and "this party" in out.get("why", "") and not calls, out.get("why"))

    # The day's budget, and a rest after Deepgram says no
    party(welcome={"name": "Ada", "who": "", "city": "Pune", "back": False, "t": now + 10})
    json.dump({"day": voice.today(), "chars": voice.DAY_CHARS, "listens": 0, "seconds": 0}, open(voice.SPEND, "w"))
    calls.clear()
    code, out = said("welcome", now + 10)
    check("a day that has said enough says no more", out.get("audio") is None and "enough for today" in out.get("why", "") and not calls, out.get("why"))
    open(voice.SPEND, "w").write("{broken")
    code, out = said("welcome", now + 10)
    check("a broken spend file counts as a full day", out.get("audio") is None and not calls, out.get("why"))
    os.utime(voice.SPEND, (now - 86400, now - 86400))
    check("but only that day: the next day starts from nothing", voice.spent()["chars"] == 0, voice.spent())
    os.remove(voice.SPEND)
    deepgram["speak"] = 402
    code, out = said("welcome", now + 10)
    check("when Deepgram says no credit, the words still come", out.get("text") and out.get("audio") is None, out.get("why"))
    code, v = ask("/api/host/room", host=True)
    party(welcome={"name": "Ben", "who": "", "city": "", "back": False, "t": now + 11})
    before = len(calls)
    code, out = said("welcome", now + 11)
    check("and the voice rests: no more calls for a while", out.get("audio") is None and "resting" in out.get("why", "")
          and len(calls) == before and v.get("voice") is False, out.get("why"))
    check("the rest lasts 15 minutes", 890 < voice.resting["until"] - time.time() <= 900, voice.resting["until"] - time.time())
    deepgram["speak"] = 200
    voice.resting["until"] = 0


def browser_checks():
    from playwright.sync_api import sync_playwright
    now = time.time()
    party()
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required",
                                          "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream"])
        broken = []
        # The very first press on "Tap for sound" turns the sound on, never off; the next press turns it off.
        fresh = browser.new_context(viewport={"width": 390, "height": 800}).new_page()
        fresh.on("pageerror", lambda e: broken.append("fresh: " + str(e)[:120]))
        fresh.goto(BASE + "/play")
        fresh.wait_for_selector("#mute")
        first = fresh.inner_text("#mute")
        fresh.click("#mute")
        fresh.wait_for_timeout(400)
        on = fresh.evaluate("!muted") and fresh.inner_text("#mute") == "Sound is on"
        fresh.click("#mute")
        fresh.wait_for_timeout(300)
        off = fresh.evaluate("muted") and fresh.inner_text("#mute") == "Sound is off"
        check("the first press on 'Tap for sound' turns it on; the next turns it off", first == "Tap for sound" and on and off,
              "%s / on %s / off %s" % (first, on, off))
        fresh.context.close()
        # The same with the keyboard, holding the space bar down a little long (the key repeats).
        held = browser.new_context(viewport={"width": 390, "height": 800}).new_page()
        held.goto(BASE + "/play")
        held.wait_for_selector("#mute")
        held.focus("#mute")
        for _ in range(4):
            held.keyboard.down(" ")
        held.keyboard.up(" ")
        held.wait_for_timeout(400)
        check("holding the space bar on it turns the sound on, not off", held.evaluate("!muted") and held.inner_text("#mute") == "Sound is on",
              held.inner_text("#mute"))
        held.context.close()

        host = browser.new_context(viewport={"width": 1280, "height": 800}).new_page()
        host.on("pageerror", lambda e: broken.append("host: " + str(e)[:120]))
        host.goto(BASE + "/host#" + room.host_key())
        host.wait_for_selector("#opened:not([hidden])", timeout=15000)
        host.evaluate("localStorage.setItem('burst_mute', '0')")
        host.mouse.click(5, 5)                   # a tap: the browser lets the page make sound
        host.wait_for_function("canHear()", timeout=8000)
        calls.clear()
        party(welcome={"name": "Ada", "who": "granddaughter", "city": "Pune", "back": False, "t": time.time()})
        try:
            host.wait_for_function("document.getElementById('said').textContent.includes('Say hello to Ada, the granddaughter from Pune!')", timeout=15000)
            host.wait_for_function("soundLog.includes('voice')", timeout=8000)
            ok = True
        except Exception:
            ok = False
        check("the host screen says a new guest out loud, with a caption", ok, host.inner_text("#said") if host.locator("#said").count() else "")
        if ok:
            picture(host, "party-voice.jpg")
        check("it asked Deepgram once", sum(1 for c in calls if c[0].startswith("/v2/speak")) == 1, len(calls))

        host.click("#recap")
        try:
            host.wait_for_selector("#recapBox:not([hidden])", timeout=15000)
            recap = host.inner_text("#recapBox")
        except Exception:
            recap = ""
        check("the recap button shows the recap and says it", "What a party! Merry Christmas!" in recap, recap[:80])
        host.wait_for_function("voiceNow === null", timeout=15000)
        deepgram["sound"] = LONG
        party(welcome={"name": "Cleo", "who": "", "city": "", "back": False, "t": time.time()})
        try:
            host.wait_for_function("voiceNow !== null", timeout=15000)
            playing = True
        except Exception:
            playing = False
        calls.clear()
        with room.LOCK:                          # a wish starts while Cleo's line plays: its line waits its turn
            r = room.load(); r["status"] = "working"; r["building"] = {"player": "Ada", "wish": "a snowman", "t": time.time()}; room.save(r)
        time.sleep(3)
        host.click("#mute")                      # the sound goes off, in the middle of a line
        time.sleep(0.6)
        check("the mute button stops a line in the middle", playing and host.evaluate("voiceNow === null && !canHear()"))
        try:
            host.wait_for_function("document.getElementById('said').textContent.includes('Ada from Pune wishes for a snowman!')", timeout=10000)
            shown = True
        except Exception:
            shown = False
        check("a line that waited while the sound went off is asked for as words only", shown and not calls,
              (host.inner_text("#said"), len(calls)))
        deepgram["sound"] = None
        calls.clear()
        party(welcome={"name": "Ben", "who": "", "city": "", "back": False, "t": time.time()})
        try:
            host.wait_for_function("document.getElementById('said').textContent.includes('Say hello to Ben!')", timeout=10000)
            shown = True
        except Exception:
            shown = False
        time.sleep(1)
        check("a screen with its sound off still writes the words", shown, host.inner_text("#said"))
        check("and asks Deepgram for nothing", not calls, len(calls))

        # A phone with a pretend microphone: Ada's turn
        phone = browser.new_context(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True, permissions=["microphone"])
        ada = phone.new_page()
        ada.on("pageerror", lambda e: broken.append("ada: " + str(e)[:120]))
        ada.goto(BASE + "/play")
        ada.evaluate("localStorage.setItem('burst_token', '%s')" % ADA)
        party()
        ada.reload()
        try:
            ada.wait_for_selector("#talk:not([hidden])", timeout=10000)
            shown = True
        except Exception:
            shown = False
        check("on her turn the phone offers to say the wish", shown)
        calls.clear()
        ada.evaluate("""() => { const md = navigator.mediaDevices, g = md.getUserMedia.bind(md);
            window.gumCalls = 0; window.gumStreams = [];
            md.getUserMedia = c => { window.gumCalls++; return g(c).then(s => { window.gumStreams.push(s); return s; }); }; }""")
        ada.evaluate("document.getElementById('talk').click(); document.getElementById('talk').click()")   # a double tap
        ada.wait_for_function("document.getElementById('talk').classList.contains('on')", timeout=8000)
        time.sleep(1.5)
        ada.click("#talk")
        try:
            ada.wait_for_function("document.getElementById('wish').value === 'A disco ball, please.'", timeout=15000)
            got = True
        except Exception:
            got = False
        check("she says it, and the words land in her wish box", got, ada.input_value("#wish"))
        if got:
            picture(ada, "phone-mic.jpg")
        heard = [c for c in calls if c[0].startswith("/v1/listen")]
        check("the phone sent a real recording", len(heard) == 1 and heard[0][1] in voice.KINDS and len(heard[0][2]) > 500,
              (heard[0][1], len(heard[0][2])) if heard else "")
        check("the microphone is let go after", ada.evaluate(
            "rec === null && gumStreams.every(s => s.getTracks().every(t => t.readyState === 'ended'))"))
        check("nothing went on the page without her pressing Send", room.load()["status"] == "idle")
        check("a double tap asked for the microphone once and recorded once", len(heard) == 1 and ada.evaluate("gumCalls") == 1,
              (len(heard), ada.evaluate("gumCalls")))

        ada.evaluate("() => { window.realGum = navigator.mediaDevices.getUserMedia; navigator.mediaDevices.getUserMedia = () => new Promise(() => {}); }")
        ada.click("#talk")
        waiting = ada.evaluate("document.getElementById('talk').disabled")
        time.sleep(21)
        check("a phone that never answers about the microphone frees the button after 20 s", waiting
              and ada.evaluate("!document.getElementById('talk').disabled") and "microphone" in ada.inner_text("#wishErr"),
              ada.inner_text("#wishErr"))
        ada.evaluate("() => { navigator.mediaDevices.getUserMedia = window.realGum; }")

        time.sleep(2.5)
        calls.clear()
        ada.click("#talk")
        ada.wait_for_function("document.getElementById('talk').classList.contains('on')", timeout=8000)
        with room.LOCK:
            r = room.load(); r["turn"] = 1; r["players"][1]["seen"] = time.time(); room.save(r)   # Ben's turn, mid-recording
        try:
            ada.wait_for_function("rec === null", timeout=8000)
            stopped = True
        except Exception:
            stopped = False
        time.sleep(2)
        check("when the turn passes mid-recording, it stops and sends nothing", stopped and not calls
              and ada.inner_text("#wishErr") == "", (len(calls), ada.inner_text("#wishErr")))
        party()

        ada.wait_for_selector("#talk:not([hidden])", timeout=10000)
        time.sleep(2.5)
        ada.evaluate("document.getElementById('wish').value = ''")
        calls.clear()
        ada.click("#talk")
        ada.wait_for_function("document.getElementById('talk').classList.contains('on')", timeout=8000)
        ada.evaluate("""() => { const real = call; let once = true;
            call = async (path, body) => {
              if (path === '/api/room' && once) {        // one poll answer comes back late, from before her turn
                once = false; const r = await real(path, body); await new Promise(ok => setTimeout(ok, 3000));
                return {ok: true, status: 200, data: Object.assign({}, r.data, {your_turn: false, turn_name: 'Ben'})};
              }
              return real(path, body);
            }; }""")
        time.sleep(5.2)
        still_on = ada.evaluate("rec !== null && rec.state === 'recording'")
        ada.click("#talk")
        try:
            ada.wait_for_function("document.getElementById('wish').value === 'A disco ball, please.' && rec === null && !hearing", timeout=15000)
            back = True
        except Exception:
            back = False
        check("a late answer from an old poll does not stop her recording", still_on and back
              and len([c for c in calls if c[0].startswith("/v1/listen")]) == 1, (still_on, back))
        party()

        ben = browser.new_context(viewport={"width": 390, "height": 800}, is_mobile=True, has_touch=True,
                                  permissions=["microphone"]).new_page()
        ben.goto(BASE + "/play")
        ben.evaluate("localStorage.setItem('burst_token', '%s')" % BEN)
        ben.reload()
        ben.wait_for_selector("#game:not([hidden])", timeout=10000)
        time.sleep(2.5)
        check("a guest whose turn it is not sees no microphone", ben.locator("#talk").is_hidden())
        check("no page errors", not broken, broken[:3])
        browser.close()


if __name__ == "__main__":
    main()
