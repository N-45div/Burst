"""A visitor with no room code may hit the piñata too. Runs inside the Keeper's web server.

A visitor picks one of the house's own ideas: no words typed by a stranger ever reach the page.
The AI writes that hit when it can be reached and the visitor's daily share is left. Else the
house builds it from its party box. A visitor never asks the memory.

One hit at a time, a short wait between hits, and a cap for each day. A party always comes first.
"""
import json
import math
import subprocess
import threading
import time

import chore
import decorators
import housekit
import room

PLAYER = "A visitor"
GAP = 3            # seconds to wait after one hit before the next
DAILY = 500        # visitor hits in one day (UTC), so an open page cannot keep the Sprites busy for ever

LOCK = threading.Lock()
now = {"status": "idle", "building": None, "last": None, "ready_at": 0.0, "day": "", "today": 0}


class Refused(Exception):
    """Something a visitor asked for is not allowed. The message is shown to them."""


def hit(idea, test=False):
    """A visitor picked one of the house's ideas. The Keeper starts building it.
    `test`: the hit came from the Keeper itself, so from one of our own tests, and it is written down as one."""
    with LOCK:
        if idea not in housekit.IDEAS:
            raise Refused("Pick one of the ideas on the page.")
        if room.current():
            raise Refused("A party is on right now. The page belongs to the party.")
        if chore.busy():
            raise Refused("Burst is busy with a chore right now. Watch it, then hit the page.")
        if now["status"] != "idle":
            raise Refused("Wait: the last hit is still being checked.")
        t = time.time()
        if t < now["ready_at"]:
            raise Refused("Wait a few seconds, then hit it again.")
        day = time.strftime("%Y-%m-%d", time.gmtime(t))
        if day != now["day"]:
            now["day"], now["today"] = day, 0
        if now["today"] >= DAILY:
            raise Refused("That is all for today. It starts again at midnight UTC.")
        now["today"] += 1
        now["status"] = "working"
        now["building"] = {"idea": idea, "t": t}
    threading.Thread(target=play, args=(idea, test), daemon=True).start()


def play(idea, test=False):
    """Runs one real turn for a visitor, then writes down what happened."""
    started = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    last = {"kind": "miss", "idea": idea, "t": time.time(), "why": "The page was not ready. Press again in a moment."}
    try:
        try:
            room.run_turn("--visitor", idea, *(["--test"] if test else []))
        except subprocess.TimeoutExpired:
            print("visitor turn ran out of time", flush=True)     # its burst may still be written down: look
        events = json.load(open(room.STATE, encoding="utf-8"))["events"]
        mine = [e for e in events if e.get("player") == PLAYER and e.get("wish") == idea and e["t"] >= started]
        if mine:
            e = mine[-1]
            last = {"kind": "hit" if e["ok"] else "burst", "idea": idea, "t": time.time(), "name": e["name"],
                    "hit": e["hit"], "round": e["round"], "reason": e.get("reason", ""), "shot": e.get("shot", ""),
                    "restore_s": e.get("restore_s"), "restored": e.get("restored"), "survived": e.get("survived"),
                    "keep": e.get("keep", ""), "undid": e.get("undid") or 0, "by": e.get("by", ""),
                    "fallback": e.get("fallback", ""), "fingerprint": e.get("fingerprint") or ""}
    except Exception as e:
        print("visitor turn failed:", repr(e)[:200], flush=True)
    finally:
        with LOCK:
            now.update(status="idle", building=None, last=last, ready_at=time.time() + GAP)


def view():
    """What the show page needs to draw the visitor's corner and the score."""
    with LOCK:
        out = {"status": now["status"], "building": now["building"], "last": now["last"],
               "wait": max(0, math.ceil(now["ready_at"] - time.time())),
               "left_today": max(0, DAILY - now["today"]) if now["day"] == time.strftime("%Y-%m-%d", time.gmtime()) else DAILY}
    out["party"] = bool(room.current())
    # A visitor's chore is shown whole. The host's is only said to be going on: never what it is about.
    out["chore"], out["chore_host"], out["closed"] = chore.view(chore.VISITOR), chore.due(), bool(chore.private())
    out["ai_ready"] = decorators.visitor_ready()
    out["ai_left"] = decorators.visitor_left()
    try:
        s = json.load(open(room.STATE, encoding="utf-8"))
        # "stuck" is true while the Tree is being rewound, and after a rewind that did not work.
        out.update(round=s["round"], hits=s["hits"], record=s["record"], bursts=s["bursts"],
                   last_restore_s=s.get("last_restore_s"), stuck=bool(s.get("stuck")),
                   rewinding=any(e.get("rewinding") for e in s["events"][-5:]), rewind=room.rewind_of(s["events"]),
                   burst=room.last_burst(s["events"]))
    except Exception:
        out.update(round=1, hits=0, record=0, bursts=0, last_restore_s=None, stuck=False, rewinding=False, rewind=None, burst=None)
    return out
