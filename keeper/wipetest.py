#!/usr/bin/env python3
"""The owed-wipe rules of the memory, with a pretend Pinecone. Runs anywhere, sends nothing.

A wipe is written down before Pinecone is asked; an owed shelf gives no answers and takes no new
moments; it is tried again at most once a minute; a broken list of owed wipes owes everything.
"""
import os, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import memory
bad = 0
def check(what, ok):
    global bad; bad += 0 if ok else 1; print("%-66s %s" % (what, "PASS" if ok else "FAIL"))
d = tempfile.mkdtemp()
memory.WIPES = d + "/w.json"
calls = []
answer = {"code": 500}
seen_owed = []
def fake(method, path, body=None, timeout=10):
    calls.append((method, path, body))
    if path.endswith("/documents/search"):
        return 200, {"matches": [{"fields": {"who": "Maya", "wish": "x"}}]}
    if path.endswith("/documents/delete"):
        seen_owed.append(set(memory.waiting()))
    return answer["code"], {}
memory.call = fake
memory._base[:] = ["http://fake", time.time()]
check("a failed wipe is owed", memory.wipe("people") is False and memory.waiting() == {"people"})
check("the wipe was written down before Pinecone was asked", seen_owed and "people" in seen_owed[-1])
check("an owed shelf gives no answers", memory.moments("snow") == [])
check("and takes no new moments", memory.remember_moment({"who": "A", "party": "p", "day": "d", "wish": "w"}) == 0)
check("the other shelves still work", memory.moments("snow", space="people-test") != [])
n = len(calls)
memory.moments("snow")
check("a quick failure (a passing gateway error) is tried again at once", len(calls) > n)
memory.SLOW_SECS = 0                       # now every failure counts as slow, as if Pinecone hung
memory.wipe("people")
answer["code"] = 200
n = len(calls)
check("after a slow failure, it is not tried again within a minute", memory.moments("snow") == [] and len(calls) == n)
memory.SLOW_SECS = 3
memory.quiet_until.clear()                 # the minute is over
check("after that, the owed wipe is done first, then answers", memory.moments("snow") != [] and memory.waiting() == set())
check("404 counts as wiped (the shelf was never made)", (answer.update(code=404) or memory.wipe("x")) is True and memory.waiting() == set())
memory._base[:] = [None, time.time()]
check("not connected: the wipe is owed, not forgotten", memory.wipe("people") is None and "people" in memory.waiting())
check("a guest turn is never sent", memory.remember([{"name": "n", "player": "Maya", "round": 1, "hit": 1, "t": "t", "ok": True}]) == 0)
check("nor a wiped one", memory.remember([{"name": "n", "guest": True, "round": 1, "hit": 1, "t": "t", "ok": True}]) == 0)
memory._base[:] = ["http://fake", time.time()]; answer["code"] = 200; calls.clear()
n = memory.remember([{"name": "n", "player": "A visitor", "round": 1, "hit": 1, "t": "2026-12-29T00:00:00Z", "ok": True},
                     {"name": "m", "round": 1, "hit": 2, "t": "2026-12-29T00:00:01Z", "ok": False}])
check("a visitor's and a lone turn are sent", n == 2 and calls and calls[-1][1].endswith("/namespaces/tree/documents/upsert"))
open(memory.WIPES, "w").write("[\"peo")
check("a broken list of owed wipes owes every guest shelf (fails closed)", memory.waiting() == {memory.PEOPLE, memory.TEST_PEOPLE})
check("and the next try mends it", memory.moments("snow", space="people") != [] and memory.waiting() == {memory.TEST_PEOPLE})
os.remove(memory.WIPES)
check("no list at all owes nothing", memory.waiting() == set())
import threading
memory.owing(lambda d: {})
ts = [threading.Thread(target=memory.owe, args=("s%d" % i,)) for i in range(40)]
[t.start() for t in ts]; [t.join() for t in ts]
check("40 wipes written down at once are all kept", memory.waiting() == {"s%d" % i for i in range(40)})
# A guest's moment comes in late: the shelf is owed again while a wipe is on its way to Pinecone.
memory.owing(lambda d: {})
late = {"on": True}
def late_owe(method, path, body=None, timeout=10):
    if path.endswith("/documents/delete") and late["on"]:
        late["on"] = False
        memory.owe("people")
    return 200, {}
memory.call = late_owe
check("a wipe that succeeds leaves a mark made while it was on its way", memory.wipe("people") is True and memory.waiting() == {"people"})
check("and the next wipe takes that one off", memory.wipe("people") is True and memory.waiting() == set())
open(memory.WIPES, "w").write('["people"]')
check("an older plain list of owed wipes still counts", memory.waiting() == {"people"} and memory.wipe("people") is True
      and memory.waiting() == set())
print("wipetest:", "ALL PASS" if not bad else "%d FAILED" % bad)
