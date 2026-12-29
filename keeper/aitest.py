#!/usr/bin/env python3
"""The AI's day budget. Runs anywhere: nothing reaches the real AI (its address here is a closed port).

Usage: python3 aitest.py
"""
import json
import os
import sys
import tempfile
import threading
import time

import decorators

bad = 0


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-66s %s %s" % (what, "PASS" if ok else "FAIL", detail))


def main():
    folder = tempfile.mkdtemp()
    decorators.SPEND = os.path.join(folder, "ai_spend.json")
    decorators.REST = os.path.join(folder, "ai_rest.json")
    decorators.ollama_base = lambda: "http://127.0.0.1:9"        # nothing listens there: every question fails fast
    os.environ.pop("BURST_DECORATOR", None)
    state = {"round": 1, "hits": 0, "events": []}

    check("a fresh day has asked nothing", decorators.spent()["calls"] == 0 and decorators.lone_due())
    deco = decorators.next_decoration(state, "")
    s = decorators.spent()
    check("alone, the AI is asked (and counted) once the hour has passed", s["calls"] == 1 and time.time() - s["lone_at"] < 5,
          json.dumps(s))
    check("when it does not answer, the house builds the turn and says why", deco.get("by") == "the house" and "did not answer" in deco.get("fallback", ""),
          deco.get("fallback"))
    os.remove(decorators.REST)                                     # the AI's short rest is over
    deco = decorators.next_decoration(state, "")
    check("alone again within the hour: the house builds it, the AI is not asked",
          decorators.spent()["calls"] == 1 and "one turn an hour" in deco.get("fallback", ""), deco.get("fallback"))
    deco = decorators.next_decoration(state, "", wish="a snowman", player="Ada")
    check("a party wish still asks the AI in that hour", decorators.spent()["calls"] == 2 and "did not answer" in deco.get("fallback", ""),
          deco.get("fallback"))
    os.remove(decorators.REST)
    decorators.spend(calls=decorators.DAY_CALLS)
    deco = decorators.next_decoration(state, "", wish="a snowman", player="Ada")
    check("after the day's share, nothing more is asked: the house builds", decorators.spent()["calls"] == decorators.DAY_CALLS
          and "today's share" in deco.get("fallback", ""), deco.get("fallback"))
    check("and the screens are told the AI is resting until the day turns", "today's share" in (decorators.resting() or ""))
    with open(decorators.SPEND, "w") as f:
        f.write("{broken")
    check("a broken count is a full day, never a free one", decorators.spent()["calls"] == decorators.DAY_CALLS and not decorators.lone_due())
    yesterday = time.time() - 86400
    os.utime(decorators.SPEND, (yesterday, yesterday))
    check("but only that day: the next day starts from nothing", decorators.spent()["calls"] == 0 and decorators.lone_due())
    with decorators.counting():
        decorators.spend(add_calls=1)
    check("and its first count writes a good file again", json.load(open(decorators.SPEND))["calls"] == 1)
    with open(decorators.SPEND, "w") as f:
        json.dump({"day": "2000-01-01", "calls": decorators.DAY_CALLS, "lone_at": 0}, f)
    check("a new day starts from nothing", decorators.spent()["calls"] == 0 and decorators.lone_due())

    # Many asking at once (towns being found while a turn runs): never more than the day's share.
    decorators.spend(calls=decorators.DAY_CALLS - 1)
    reached = []

    def ask():
        try:
            decorators.chat("http://127.0.0.1:9", {}, 2)
        except decorators.Unreachable as e:
            reached.append("share" not in str(e))
    threads = [threading.Thread(target=ask) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check("eight asking at once with one question left: only one is asked", reached.count(True) == 1
          and decorators.spent()["calls"] == decorators.DAY_CALLS, "%d asked" % reached.count(True))
    os.remove(decorators.REST)

    # A count that can be read but not written down (a full disk) never lets the AI be asked.
    decorators.spend(calls=0)

    def full_disk(*a):
        raise OSError(28, "No space left on device")
    replace, decorators.os.replace = decorators.os.replace, full_disk
    try:
        decorators.chat("http://127.0.0.1:9", {}, 2)
        why = "it was asked"
    except decorators.Unreachable as e:
        why = str(e)
    finally:
        decorators.os.replace = replace
    check("a count that cannot be written down: the AI is not asked", "could not be written" in why
          and decorators.spent()["calls"] == 0, why)
    check("and leaves no half-written count behind", not [n for n in os.listdir(folder) if n.startswith("ai_spend.json.")
                                                          and n.endswith(".tmp")], os.listdir(folder))
    if os.path.exists(decorators.REST):               # its rest note could not be written either: the disk was "full"
        os.remove(decorators.REST)

    # Alone, the hourly turn keeps its slot even when this hour's turn starts a few seconds sooner.
    decorators.spend(calls=0, lone_at=time.time() - 3598)
    check("the hourly turn keeps its slot a few seconds early", decorators.lone_due())
    decorators.spend(lone_at=time.time() - 20 * 60)
    os.environ["BURST_LONE"] = "always"
    deco = decorators.next_decoration(state, "")
    del os.environ["BURST_LONE"]
    check("a model tried by hand (round.sh) is asked every turn, and takes no hourly slot",
          "did not answer" in deco.get("fallback", "") and time.time() - decorators.spent()["lone_at"] > 19 * 60, deco.get("fallback"))
    print("aitest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
