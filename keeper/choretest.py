#!/usr/bin/env python3
"""Chore test. A chore is given, done alone, checked, and told about.

  python3 choretest.py          the rules, with a pretend Tree and a pretend AI. Runs anywhere, touches nothing real.
  python3 choretest.py live     ON THE KEEPER, with the real Tree, the real check, a real browser and the web server.
                                It asks the AI only if the web server's own AI is awake.
  python3 choretest.py live visitor | host | party     one part of it. Not at the same time: there is one Tree.
"""
import base64
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chore
import decorators
import gifts
import guests
import housekit
import memory
import places
import real
import room
import taste
import turn

bad = 0


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-76s %s %s" % (what, "PASS" if ok else "FAIL", detail if not ok or len(str(detail)) < 110 else str(detail)[:110]))


# ---- part 1: a pretend Tree --------------------------------------------------

CLEAN = '<h1 id="sign">Merry Christmas</h1><div id="tree">T</div></body>'


class Tree:
    """The Tree, as far as a chore can tell: one page, a clean copy, and a check that can say no."""

    def __init__(self):
        self.page, self.rewinds, self.looks, self.broken, self.cut, self.answers = CLEAN, 0, 0, lambda page: "", None, True

    def exec(self, cmd, timeout_ms=0):
        m = re.search(r"echo (\S+) \| base64 -d > /tmp/deco.json", cmd)
        if m:
            deco = json.loads(base64.b64decode(m.group(1)))
            self.page = self.page.replace("</body>", deco["html"] + "</body>")
            return 0, "inserted"
        return (0, self.page) if cmd.startswith("cat ") else (0, "")

    def sign(self, sign, emoji):
        self.page = self.page.replace(">Merry Christmas<", ">%s<" % sign)
        return True

    def rewind(self, state):
        self.page, self.rewinds = CLEAN, self.rewinds + 1
        return True, 2.9, 1

    def check(self, shot, sign=None):
        self.looks += 1
        if self.cut and self.looks == self.cut:
            raise KeyboardInterrupt()              # the worker is killed in the middle of a step
        why = self.broken(self.page)
        os.makedirs(os.path.dirname(shot), exist_ok=True)
        open(shot, "w").close()
        ok = not why and ">%s<" % sign in self.page
        return {"ok": ok, "failed": [] if ok else ["sign"], "reason": why, "metrics": {"status": 200, "fps": 60, "sign": {"seen": 0.97 if ok else 0.4}}}


def pretend():
    d = tempfile.mkdtemp()
    turn.DATA = room.DATA = d
    turn.STATE = room.STATE = os.path.join(d, "state.json")
    turn.SHOTS = room.SHOTS = os.path.join(d, "shots")
    turn.KEEPS, turn.ROOM, room.ROOM = os.path.join(d, "keeps"), os.path.join(d, "room.json"), os.path.join(d, "room.json")
    guests.FILE = os.path.join(d, "guests.json")
    guests.SPARE, guests.OWNER = guests.FILE + ".real", guests.FILE + ".real.pid"
    memory._base[:] = [None, time.time() + 9e9]
    tree = Tree()
    turn.tree_exec, turn.write_sign, turn.rewind, turn.run_check = tree.exec, tree.sign, tree.rewind, tree.check
    turn.wake_tree = lambda secs=0: tree.answers
    json.dump({"round": 5, "hits": 0, "record": 3, "bursts": 2, "total_hits": 9, "base_checkpoint": "base-1", "last_restore_s": 2.0,
               "base_hash": "02d78df006a179a8", "stuck": False, "events": []}, open(turn.STATE, "w"))
    chore.start = lambda slot: None           # the test runs the worker itself, one run at a time
    os.environ["BURST_DECORATOR"] = "house"
    return tree


def give(text, **how):
    chore.ask(text, **how)
    chore.work("host")
    return chore.load("host")


def states(c):
    return [s["state"] for s in c["steps"]]


def refused(f, *a):
    try:
        f(*a)
        return ""
    except (chore.Refused, real.Refused) as no:
        return str(no)


def rules():
    tree = pretend()
    guests.came("Ben", "neighbour", "", "Happy New Year", "2026-12-28")
    guests.brought("Ben", "neighbour", "", "Happy New Year", "a snowman wearing sunglasses", "x", False, "2026-12-28")
    guests.brought("Ben", "neighbour", "", "Happy New Year", "a giant disco ball", "x", False, "2026-12-28")
    cards_and_gifts()
    make_real()

    # ---- it finishes a chore, and says what it did
    c = give("Get the page ready for Maya's birthday. She loves tigers and jasmine. Ben is coming too.")
    s = turn.load_state()
    check("a chore is finished alone, every step ticked", c["status"] == "done" and set(states(c)) == {"done"}, states(c))
    check("it wrote its own sign and list from the host's words", c["sign"] == "Happy Birthday Maya" and c["picture"] == "cake"
          and [x["idea"] for x in c["steps"] if x["k"] == "deco"][:2] == ["tigers", "jasmine"], c["sign"])
    check("it looked at the cards of the people in the chore, and kept what it just learned", "I learned something new. Maya: tigers, jasmine" in c["steps"][0]["note"]
          and "Ben likes a giant disco ball" in c["steps"][0]["note"] and [t["what"] for t in guests.load()["maya"]["told"]] == ["tigers", "jasmine"], c["steps"][0]["note"])
    check("there is something for each of them", [(x["idea"], "for Ben" in x["what"]) for x in c["steps"] if x["k"] == "deco"] == [("tigers", False), ("jasmine", False), ("a giant disco ball", True)],
          [x["what"] for x in c["steps"] if x["k"] == "deco"])
    mine = {g["name"]: g for g in c["gifts"]}
    check("each person gets the right gift: a tiger cake for the birthday, a giant cookie for Ben who goes big", mine["Maya"]["what"] == "a tiger cake"
          and mine["Ben"]["what"] == "a giant disco ball cookie", [g["what"] for g in c["gifts"]])
    check("the boxes are on the page, with no name on them", b'id="gifts"' in chore.finished_page(c["id"]) and b"Ben" not in chore.finished_page(c["id"]))
    v = chore.view("host")
    check("the host has a link for each person, and sees who opened theirs", [g["opened"] for g in v["gifts"]] == [False, False] and gifts.open_it(v["gifts"][1]["url"][6:])
          and [g["opened"] for g in chore.view("host")["gifts"]] == [False, True])
    check("the finished page is kept, with the sign and every decoration", (chore.finished_page(c["id"]) or b"").count(b'<div id="hk') == 3
          and b">Happy Birthday Maya<" in chore.finished_page(c["id"]))
    check("then the Tree is clean again and nothing is owed", tree.page == CLEAN and "chore" not in s and not s["stuck"] and s["hits"] == 0)
    check("the score did not move: a chore is not a hit and not a burst", (s["record"], s["bursts"], s["total_hits"]) == (3, 2, 9))
    said = json.dumps(s["events"])
    check("the public hit list says a chore was done, never what it was about", "a chore for the host: done" in said and not re.search("Maya|tiger|Ben|disco", said), said[-120:])
    check("the report comes from the ticked steps", c["report"].startswith("Done in") and "3 decorations" in c["report"], c["report"])
    v = chore.view("host")
    check("the host sees the page's own link, and no code", v["page"] == "/chore/" + c["id"] and "decos" not in v and "<div" not in json.dumps(v))

    # ---- only the check ticks a step
    tree.broken = lambda page: "the sign could not be read" if re.search(r"B=([4-9]|1\d),", page) else ""     # anything too bold
    n = tree.rewinds
    c = give("New Year's Eve. We want fireworks and a giant disco ball.")
    ball = next(x for x in c["steps"] if x.get("idea") == "a giant disco ball")
    check("a decoration that breaks the page is tried again, smaller, until it passes", c["status"] == "done" and ball["state"] == "done" and ball["tries"] == 1, ball["note"])
    check("each mistake took the whole computer back once (and once more at the end)", len(c["rewinds"]) == 1 and tree.rewinds - n == 2, tree.rewinds - n)
    check("the parts that had passed went on again", chore.finished_page(c["id"]).count(b'<div id="hk') == 3)
    check("the report owns up to it", "broke the page once" in c["report"] and "smaller" in c["report"], c["report"])
    check("the rewind is kept for the screens, with its proof", c["rewinds"][0]["restored"] and c["rewinds"][0]["fingerprint"] and not c["rewinds"][0]["rewinding"])
    tree.broken = lambda page: "the page got too slow" if "\\ud83d\\udc2f" in page else ""      # tigers never pass
    taste.unlearn("Maya", "jasmine")
    c = give("Maya's birthday, she loves tigers")
    tiger = next(x for x in c["steps"] if x.get("idea") == "tigers")
    check("after three tries it leaves that one out, says so, and finishes the rest", c["status"] == "done" and tiger["state"] == "left" and "left out" in c["report"].lower()
          and len(chore.put_up(c)) == 2 and b"\\ud83d\\udc2f" not in chore.finished_page(c["id"]), tiger["note"])
    tree.broken = lambda page: "the sign could not be read" if page.count('<div id="hk') >= 3 and tree.looks % 2 else ""
    tree.broken = lambda page: ""

    # ---- what it cannot do, it says
    c = give("book me a flight to Pune")
    check("a chore it cannot do ends at once, with a plain reason", c["status"] == "failed" and "cannot" in c["why"], c["why"])
    check("and leaves nothing behind", tree.page == CLEAN and not chore.view("host")["page"] and "chore" not in turn.load_state())
    check("an empty chore is refused", "first" in refused(chore.ask, "  "))
    chore.ask("Maya's birthday")
    check("one chore at a time", "One chore" in refused(chore.ask, "New Year"))

    # ---- it can be cut off anywhere, and goes on
    tree.looks, tree.cut = 0, 3
    try:
        chore.work("host")
    except KeyboardInterrupt:
        pass
    c, s = chore.load("host"), turn.load_state()
    ticked = [x["what"] for x in c["steps"] if x["state"] == "done"]
    check("a worker that is killed leaves its list, and a mark that the Tree is not clean", c["status"] == "working" and s.get("chore") == c["id"] and tree.page != CLEAN and len(ticked) == 4, ticked)
    turn.chore_cut_off()
    check("the next turn then rewinds before anything else", turn.load_state()["stuck"] and tree.page != CLEAN)
    check("and nobody else sees the host's page before that", chore.private() == c["id"])
    tree.cut, asked = None, []
    real = chore.guests.ask
    chore.guests.ask = lambda q: asked.append(q) or real(q)
    check("the quarter-hour turn sees the chore that was left", chore.due())
    chore.work("host")
    chore.guests.ask = real
    c = chore.load("host")
    check("it goes on from its last ticked step, and does none of them twice", c["status"] == "done" and not asked and len(chore.put_up(c)) == 3 and len(c["gifts"]) == 1 and tree.page == CLEAN, states(c))
    chore.ask("Maya's birthday")
    chore.LONGEST, long = -1, chore.LONGEST
    chore.work("host")
    check("a run that has had its time stops between two steps, with the Tree clean", chore.load("host")["status"] == "working" and tree.page == CLEAN)
    chore.LONGEST = long
    chore.work("host")
    check("and the next run finishes it", chore.load("host")["status"] == "done")

    tree.broken = lambda page: "the page got too slow" if "\\ud83d\\udc2f" in page else ""
    chore.ask("Maya's birthday, she loves tigers")
    looks, slow = tree.rewind, []
    def slowly(state):                         # every rewind takes a long time: the run is over after the first try
        slow.append(1)
        chore.LONGEST = -1
        return looks(state)
    c = chore.load("host")
    turn.rewind = slowly
    chore.work("host")
    c = chore.load("host")
    tiger = next(x for x in c["steps"] if x.get("idea") == "tigers")
    check("a slow step stops between two tries, and remembers the tries it had", c["status"] == "working" and tiger["tries"] == 1 and tree.page == CLEAN, tiger["note"])
    turn.rewind, chore.LONGEST = looks, long
    chore.work("host")
    c = chore.load("host")
    check("the next run has only the tries that were left", c["status"] == "done" and len(c["rewinds"]) == 3, len(c["rewinds"]))
    tree.broken = lambda page: ""

    # ---- a party comes first
    chore.ask("Maya's birthday")
    chore.pause()
    chore.work("host")
    c = chore.load("host")
    check("a chore lets go when a party is about to start, and waits", c["status"] == "waiting" and "party" in c["why"].lower() and tree.page == CLEAN, c["why"])
    chore.unpause()
    chore.work("host")
    done = chore.load("host")
    check("after the party it goes on by itself", done["status"] == "done")
    calls = []
    room.run_turn = lambda *a: calls.append(a) or type("R", (), {"returncode": 0, "stdout": "", "stderr": ""})()
    r = room.open_room(done=done["id"])
    check("the host can open a party on the finished page", r["sign"] == "Happy Birthday Maya" and calls[-1][0] == "--dress" and calls[-1][-2:] == ("--with-chore", done["id"]), calls[-1])
    check("while a party is on, a visitor's chore is refused", "party" in refused(chore.ask_sample, 0).lower())
    room.save(dict(room.load(), open=False))
    check("the party's page really gets the chore's decorations", turn.write_chore(done["id"]) and tree.page.count('<div id="hk') == 3)
    check("a made-up chore puts nothing on a party's page", not turn.write_chore("h-nothing-here-00") and chore.record("../state") is None)
    tree.page = CLEAN

    # ---- the host stops it, or sets it for the morning
    chore.ask("New Year")
    chore.stop()
    check("a chore can be stopped", chore.load("host")["status"] == "stopped" and not chore.due())
    chore.ask("New Year", when="morning", tz=-330)
    c = chore.load("host")
    clock = time.gmtime(c["due"] + 330 * 60)
    check("a chore for the morning is due at seven on the host's own clock", clock.tm_hour == 7 and clock.tm_min == 0 and 0 < c["due"] - time.time() <= 86400, time.strftime("%H:%M", clock))
    chore.work("host")
    check("until then it is in nobody's way", chore.load("host")["status"] == "waiting" and not chore.due() and not chore.busy())
    c["due"] = time.time() - 1
    chore.save(c)
    chore.work("host")
    check("when it is due, the quarter-hour turn does it", chore.load("host")["status"] == "done")

    check("then the live page is everybody's again", chore.private() == "" and tree.page == CLEAN)

    # ---- the host's page is the host's while it is being made, and Stop always works
    seen, look = [], chore.look
    chore.look = lambda c: seen.append(chore.private() == c["id"]) or look(c)
    give("Maya's birthday")
    chore.look = look
    check("while the host's chore is on the Tree, only who knows its name may see it", len(seen) > 4 and all(seen) and chore.private() == "", len(seen))
    chore.ask("Maya's birthday")
    long, chore.LONGEST = chore.LONGEST, -1
    chore.work("host")
    chore.LONGEST = long
    begun = []
    starts, chore.start = chore.start, begun.append
    chore.stop()
    chore.start = starts
    chore.work("host")
    check("a chore that is between two runs can be stopped too", begun == ["host"] and chore.load("host")["status"] == "stopped" and not chore.busy())
    c = give("Get a page ready for Grandpa, who passed away last year. He loved roses.")
    check("a page to remember somebody is quiet: no confetti, no gifts", c["sign"] == "In Memory of Grandpa" and not c["gifts"] and [d["idea"] for d in c["decos"]] == ["roses", "flowers falling", "glowing candles"], c["report"])
    check("its candles glow and never burst, and its message has no party in it", housekit.read("glowing candles")[1] == "twinkle" and chore.view("host")["words"] == "In Memory of Grandpa. A quiet page, made with love.", chore.view("host")["words"])
    c = give("New Year's Eve for everyone. Maya loves tigers.")
    check("and the next party for everyone does not count them in", "Grandpa" not in json.dumps(c["steps"]) and "Maya" in [g["name"] for g in c["gifts"]] and not taste.find("Grandpa", guests.load()), [g["name"] for g in c["gifts"]])
    book = guests.load()
    book["grandpa"] = {"name": "Grandpa", "who": "", "city": "", "visits": [], "brought": [], "told": [{"what": "roses", "day": "2026-12-20"}]}
    guests.save(book)
    taste.at_rest(["Grandpa"])
    names = lambda text: [x["name"] for x in taste.people(text)]
    quiet_book = "Grandpa" not in names("A party for everyone") and "Grandpa" in names("A page for Grandpa")
    guests.came("Grandpa", "", "", "Test party", "2026-12-28")
    check("a card at rest counts only by name, until that person comes to a party", quiet_book and "Grandpa" in names("A party for everyone"))
    c = give("Om's birthday. Om is diabetic, so no cakes please.")
    check("no cakes please is true for the gift too", [(g["name"], g["kind"]) for g in c["gifts"]] == [("Om", "cookie")], c["report"])
    c = give("Om's birthday. No gifts please.")
    check("no gifts please means no gifts", c["status"] == "done" and not c["gifts"] and not any(s["k"] == "gifts" for s in c["steps"]))
    c = give("Maya's birthday. She loves tigers. Zed hates cakes and cookies. Zed hates tigers. Zed is coming.")
    check("who got nothing is said, and Maya keeps her tiger cake", [g["what"] for g in c["gifts"]] == ["a tiger cake"] and "nothing for Zed" in c["report"], c["report"])
    c = give("Pia's birthday. Rohan is coming too. She loves kites.")
    check("when it is not clear who she is, no card is written, and it is said", not any(taste.find(n, guests.load()) for n in ("Pia", "Rohan")) and "not sure whose taste" in c["steps"][0]["note"], c["steps"][0]["note"])
    c = give("Ben's birthday. Ben hates cakes.")
    check("nobody gets a cake who does not like cake", c["gifts"][0]["kind"] == "cookie", c["gifts"][0]["what"])
    taste.unlearn("Ben", "cakes")
    guests.save({k: g for k, g in guests.load().items() if k == "ben"})

    # ---- when the Tree does not answer
    tree.answers = False
    chore.ask("New Year")
    for _ in range(chore.SETBACKS):
        chore.work("host")
    c = chore.load("host")
    check("a Tree that never answers does not hold a chore for ever, and nothing false is ticked", c["status"] == "failed" and "does not answer" in c["why"] and states(c)[2] == "todo", c["why"])
    tree.answers = True

    # ---- the AI's part: its plan is checked, and its mistakes are its own to mend
    plan = chore.read_plan('Sure!\n```json\n{"sign": "Happy Birthday Maya", "picture": "cake", "decorations": ["a tiger", "", 7, "jasmine", "c d", "e f", "g h"], "words": "Come <b>soon</b>!"}\n```')
    check("the AI's plan is cut to what a chore may hold", len(plan["ideas"]) == 4 and "<" not in plan["words"] and plan["picture"] == "cake", [i["idea"] for i in plan["ideas"]])
    def broken_plan(t):
        try:
            chore.read_plan(t)
        except ValueError:
            return True
        return False
    check("a plan with a sign too long, no list, or no JSON is not used", all(map(broken_plan, [
        '{"sign": "%s", "decorations": ["a b c"]}' % ("x" * 40), '{"sign": "Hello there"}', "no", '{"sign": "Hello there", "decorations": []}', '["a"]', "{oops}"])))
    del os.environ["BURST_DECORATOR"]
    asked, answers = [], ['{"sign": "Happy Birthday Maya", "picture": "cake", "decorations": [{"what": "a tiger", "person": 1}], "gifts": [{"person": 2, "kind": "pet", "like": "a giant disco ball"}, {"person": 1, "kind": "pet", "like": "tigers"}], "words": "Come and see!"}',
                          "NAME: a tiger\n```html\n<b>HUGE</b>\n```", "NAME: a tiger\n```html\n<i>small</i>\n```"]
    decorators.available = lambda: ("http://pretend", None)
    decorators.chat = lambda base, request, timeout: asked.append(request["messages"][1]["content"]) or {"message": {"content": answers[len(asked) - 1]}}
    tree.broken = lambda page: "the sign could not be read" if "HUGE" in page else ""
    c = give("Maya's birthday. She loves tigers. Ben is coming.")
    check("the AI plans and builds, and hears why its try broke the page", c["status"] == "done" and len(asked) == 3 and "could not be read" in asked[2]
          and b"<i>small</i>" in chore.finished_page(c["id"]) and b"HUGE" not in chore.finished_page(c["id"]), c["report"])
    check("the AI hears what people like, and a name only when the host typed it", "Person 2 (Ben) likes: a giant disco ball" in asked[0] and "neighbour" not in asked[0], asked[0][-160:])
    mine = {g["name"]: g for g in c["gifts"]}
    check("the AI may choose a gift that fits its owner, and only that", mine["Maya"]["what"] == "a little tiger" and mine["Ben"]["kind"] == "cookie", [g["what"] for g in c["gifts"]])
    check("the host's screen says who planned and built it", decorators.MODEL in c["steps"][1]["note"] and any("built by the AI" in x["note"].lower() or "built by the ai" in x["note"].lower() for x in c["steps"]))
    asked[:] = []
    decorators.chat = lambda base, request, timeout: asked.append(request["messages"][1]["content"]) or {"message": {"content": "no"}}
    c = give("New Year for everyone")
    check("somebody the host did not name is only another guest to the AI", "another guest" in asked[0] and not re.search("Ben|Maya", asked[0]) and c["status"] == "done", asked[0][-160:])
    tree.broken = lambda page: ""
    def out(*a):
        raise decorators.Unreachable("the AI service says its allowance is used up")
    decorators.chat = out
    c = give("Maya's birthday. She loves tigers.")
    check("when the AI has no allowance, the house does the whole chore, and says so", c["status"] == "done" and "planned by the house" in c["steps"][1]["note"] and "allowance" in c["steps"][1]["note"], c["steps"][1]["note"])

    # ---- a visitor's chore spends nothing and learns nothing
    asked = []
    decorators.chat = lambda *a: asked.append(1) or {}
    chore.guests.ask = lambda q: asked.append(q) or {"by": "words", "answers": []}
    book = guests.load()
    for i in range(3):
        chore.visits["ready_at"] = 0
        chore.ask_sample(i)
        if i == 0:
            check("a visitor waits for the one before", "One chore" in refused(chore.ask_sample, 1))
        chore.work("visitor")
        c = chore.load("visitor")
        check("visitor's chore %d is finished by the house" % (i + 1), c["status"] == "done" and len(chore.put_up(c)) >= 3 and c["gifts"], c["sign"] + ": " + ", ".join(d["idea"] for d in c["decos"]) + " | " + ", ".join(g["name"] + " " + g["what"] for g in c["gifts"]))
    check("on a finished page nothing is piled on top of anything: each decoration moves in its own way", len({d["move"] for d in chore.put_up(c)}) == len(chore.put_up(c)), [d["move"] for d in chore.put_up(c)])
    check("no visitor's chore asked the AI, opened the guest book or wrote in it", not asked and "closed to visitors" in c["steps"][0]["note"] and book == guests.load())
    check("a visitor may only pick, never type", all(refused(chore.ask_sample, x) for x in ("Get the page ready", 3, -1, None, True, 1.0)))
    chore.visits.update(n=0, by={})
    for i in range(chore.EACH):
        chore.visits["ready_at"] = 0
        chore.ask_sample(0, "1.2.3.4")
        chore.gone(chore.path("visitor"))
    chore.visits["ready_at"] = 0
    check("one visitor cannot use up everybody's chores", "chores today" in refused(chore.ask_sample, 0, "1.2.3.4") and not refused(chore.ask_sample, 0, "5.6.7.8"))
    chore.gone(chore.path("visitor"))
    room.save({"open": False})
    chore.ask("New Year")
    check("a visitor sees that the host's chore is on, not what it is", "for its host" in refused(chore.ask_sample, 0) and "New Year" not in refused(chore.ask_sample, 0))
    chore.stop()

    # ---- the wipe
    kept = [f for f in os.listdir(chore.shelf()) if f.startswith("h-")]
    chore.forget()
    left = os.listdir(chore.shelf())
    check("wiping the guest book takes every chore of the host's with it", kept and chore.load("host") is None and not [f for f in left if f.startswith("h-")] and [f for f in left if f.startswith("v-")], "%d files" % len(kept))
    left = os.listdir(gifts.place())
    check("and every gift that has a guest's name", left and all(f.startswith("v-") for f in left), "%d of the visitors' stay" % len(left))
    chore.KEEP["visitor"] = 1
    chore.clear_out("visitor")
    check("only the newest chores are kept", len([f for f in os.listdir(chore.shelf()) if f.endswith(".json")]) == 1 and len({gifts.load(f[:-5])["chore"] for f in os.listdir(gifts.place())}) == 1)
    shutil.rmtree(turn.DATA, ignore_errors=True)


def cards_and_gifts():
    """The taste cards and the gifts, by themselves."""
    def heard(text):
        return [(s["who"], s["what"], s["no"]) for s in taste.said(text) if s["like"]]
    check("it hears whose taste it is, and what to keep away", heard("Ben's party. He doesn't like roses but loves penguins and hates clowns") ==
          [("Ben", "roses", True), ("Ben", "penguins", False), ("Ben", "clowns", True)] and heard("Ben loves tea and Maya loves tigers") == [("Ben", "tea", False), ("Maya", "tigers", False)])
    # What a host may really type: (the words, whose taste is heard, who it is about, the sign the house puts up).
    for text, tastes, hero, sign in [
            ("Maya loves tigers, Ben hates clowns.", "Maya tigers, Ben -clowns", "", ""),
            ("Maya loves dancing, hates clowns", "Maya dancing, Maya -clowns", "", None),
            ("Maya's birthday, she loves tigers, make it big", "Maya tigers", "Maya", "Happy Birthday Maya"),
            ("She loves tigers and jasmine and Ben hates clowns", " tigers,  jasmine, Ben -clowns", "", ""),
            ("Maya's birthday. Ben is coming too. He hates cats.", " -cats", "Maya", "Happy Birthday Maya"),        # Maya may be a he: not on a guess
            ("Maya's birthday. Her brother Rohan loves cars. She loves tigers.", "Rohan cars, Maya tigers", "Maya", "Happy Birthday Maya"),
            ("Maya's birthday. Rohan is coming too. She loves tigers.", " tigers", "Maya", "Happy Birthday Maya"),
            ("Maya's birthday. My mum, who loves roses, is coming.", "Mum roses", "Maya", "Happy Birthday Maya"),
            ("Maya's mum hates tea and loves snakes", " -tea,  snakes", "", ""),
            ("Can you make a page for Maya, who loves tigers?", "Maya tigers", "Maya", ""),
            ("Ben hates balloons, they scare him. Ben's birthday.", "Ben -balloons", "Ben", "Happy Birthday Ben"),
            ("Maya loves clowns but Ben hates them.", "Maya clowns, Ben -clowns", "", ""),
            ("Welcome Grandma Home", "", "Grandma", "Welcome Home Grandma"),
            ("Plan Maya's birthday", "", "Maya", "Happy Birthday Maya"),
            ("Does Ben like clowns?", "", "", None),
            ("Isha, Tara and Om hate clowns", "Isha -clowns, Tara -clowns, Om -clowns", "", None),
            ("Birthday party for my son Vivaan. He loves dinosaurs.", "Vivaan dinosaurs", "Vivaan", "Happy Birthday Vivaan"),
            ("Sai Kiran's birthday. He loves dinosaurs.", "Sai dinosaurs", "Sai", "Happy Birthday Sai Kiran"),
            ("Happy birthday Maya! She loves tigers.", "Maya tigers", "Maya", "Happy Birthday Maya"),
            ("Welcome home, Maya!", "", "Maya", "Welcome Home Maya"),
            ("Our son Kabir turns 5. He loves dinosaurs", "Kabir dinosaurs", "Kabir", "Happy Birthday Kabir"),
            ("Thank you page for Dr Rao", "", "Rao", "Thank You Dr Rao"),
            ("Welcome baby Kabir home", "", "Kabir", "Welcome Baby Kabir"),
            ("Priya's baby shower. She loves roses", "Priya roses", "Priya", "Welcome Baby"),
            ("Tina loves dogs but not balloons. Tina's birthday.", "Tina dogs, Tina -balloons", "Tina", "Happy Birthday Tina"),
            ("Nina used to love clowns but now hates them. Nina's birthday.", "Nina -clowns", "Nina", "Happy Birthday Nina"),
            ("Om has a nut allergy. Om's birthday.", "Om -nut", "Om", "Happy Birthday Om"),
            ("Maya's birthday. She loves chocolate but is allergic to it", "Maya -chocolate", "Maya", "Happy Birthday Maya"),
            ("Maya's birthday. She's got a nut allergy", "Maya -nut", "Maya", "Happy Birthday Maya"),
            ("Maya's birthday. She can't eat chocolate", "Maya -chocolate", "Maya", "Happy Birthday Maya"),
            ("Neha's birthday. She doesnt like balloons", "Neha -balloons", "Neha", "Happy Birthday Neha"),
            ("Maya's birthday. Neither Maya nor Ben likes clowns", "Maya -clowns, Ben -clowns", "Maya", "Happy Birthday Maya"),
            ("Neha got engaged to Karan! She loves butterflies", " butterflies", "", "Congratulations"),
            ("Ben's birthday. His mum Rose died last year. She loved roses", " roses", "Ben", "Happy Birthday Ben"),
            ("Thank You Mrs D'Souza", "", "D'Souza", "Thank You Mrs D'Souza"),
            ("Conor O'Brien's birthday", "", "Conor", "Happy Birthday Conor O'Brien"),
            ("Anne-Marie's birthday", "", "Anne-Marie", "Happy Birthday Anne-Marie"),
            ("Birthday party for my son, Aarav", "", "Aarav", "Happy Birthday Aarav"),
            ("Good luck Arjun for your board exams", "", "Arjun", "Good Luck Arjun"),
            ("Congratulations on your promotion, Sam!", "", "", "Congratulations"),
            ("Maya loves cats. Ben hates cats.", "Maya cats, Ben -cats", "", ""),
            ("Ben and Rose love tea.", "Ben tea, Rose tea", "", ""),
            ("Nobody likes clowns. Ben's birthday.", " -clowns", "Ben", "Happy Birthday Ben"),
            ("Mum and Dad's anniversary. They love roses.", "Mum roses, Dad roses", "Mum and Dad", "Happy Anniversary Mum & Dad"),
            ("Priya and Rahul's wedding", "", "Priya and Rahul", "Priya & Rahul"),
            ("My mother in law's birthday. She loves roses.", " roses", "", "Happy Birthday"),
            ("Ben's mum is turning 60. She loves roses.", " roses", "", "Happy Birthday"),
            ("My cousin Arjun passed his exam! He likes cricket", "Arjun cricket", "Arjun", "Congratulations Arjun"),
            ("Goodbye page for Ben. He won't be back", "", "Ben", "Farewell Ben"),
            ("Put up something nice for Ben, for example balloons", "", "Ben", ""),
            ("Get the page ready for Raksha Bandhan", "", "", "Happy Raksha Bandhan"),
            ("Get the page ready for Mother's Day", "", "", "Happy Mother's Day"),
            ("Welcome my sister home", "", "Sister", "Welcome Home Sister"),
            ("Zoë's birthday. She loves unicorns", "Zoë unicorns", "Zoë", "Happy Birthday Zoë")]:
        got = ", ".join("%s %s%s" % (who, "-" if no else "", what) for who, what, no in heard(text))
        try:
            up = chore.house_plan(text)["sign"]
        except chore.Cannot:
            up = None
        check("read right: " + text[:52], (got, taste.name_in(text)) == (tastes, hero) and (up == sign or sign == "" and up == "Let’s Celebrate"), (got, taste.name_in(text), up))
    for text, never in [("Maya's birthday. No balloons please.", "balloon"), ("New Year's Eve. No fireworks please, the dog is scared.", "firework"), ("Maya's birthday. Avoid balloons.", "balloon"),
                        ("Sunita can't stand balloons, they scare her. Sunita's birthday.", "balloon"), ("Om is terrified of balloons. Om's birthday.", "balloon"), ("Raj detests balloons. Raj's birthday.", "balloon"),
                        ("Sunita isn't a fan of balloons. Sunita's birthday.", "balloon"), ("Maya's birthday. Everything except balloons.", "balloon"), ("Maya's birthday. Keep balloons away from her.", "balloon"),
                        ("Maya's birthday. Balloons are not welcome.", "balloon"),
                        ("Diwali party at home, no crackers please, our dog is scared", "firework"), ("Neha's birthday. Balloons make her cry", "balloon"), ("Maya's birthday. She is not fond of balloons", "balloon"), ("Neha's birthday. She has a fear of balloons", "balloon"),
                        ("Maya's birthday. Nothing with clowns or snakes.", "clown"), ("Do not add clowns. Maya's birthday.", "clown"), ("Christmas party. No snow please", "falling snow")]:
        ideas = [i["idea"] for i in chore.house_plan(text)["ideas"]]
        check("kept away: " + text[:52], ideas and not any(never in i for i in ideas), ideas)
    # Whose page it is: only a page for the one who died is quiet.
    for text, sign in [("Maya's birthday. Her hamster died last week, so please cheer her up. She loves tigers.", "Happy Birthday Maya"), ("Maya's birthday. Her grandpa passed away in June, so make it extra cheerful", "Happy Birthday Maya"),
                       ("Ben's birthday. It is his first one since Grandpa passed away.", "Happy Birthday Ben"), ("Maya's birthday party at the Memorial Hall", "Happy Birthday Maya"), ("Maya's birthday. She loves Death Note", "Happy Birthday Maya"),
                       ("Arjun passed his driving test. A page for Arjun", "Congratulations Arjun"), ("New Year party. We lost the match, cheer us up", "Happy New Year"),
                       ("Nana passed on Monday. Make a page for Nana. He loved mangoes.", "In Memory of Nana"), ("My grandfather is no more. A page for Grandpa, he loved roses.", "In Memory of Grandfather"), ("We lost Dadi last week", "In Memory of Dadi"),
                       ("My uncle Suresh expired last week. A page for him", "In Memory of Suresh"), ("A tribute to my late father", "In Memory of Father"), ("Condolence page for Meera", "Thinking of Meera"), ("Meera's cat died. Make a page for Meera", "Thinking of Meera"),
                       ("A page for Maya in memory of her grandma", "Thinking of Maya"), ("A page for Grandpa's birthday. He died last year.", "In Memory of Grandpa"), ("A page in memory of Mr Rao", "In Memory of Mr Rao"),
                       ("Maya's birthday, a party to remember!", "Happy Birthday Maya"),
                       ('Happy 50th birthday Dad', 'Happy Birthday Dad'), ("Birthday lunch for Mum at Nando's", 'Happy Birthday Mum'), ("Birthday dinner at Luigi's for Mum", 'Happy Birthday Mum'), ('Happy retirement Dad!', 'Happy Retirement Dad'), ('Birthday page for my best friend Tanya', 'Happy Birthday Tanya'), ('Happy heavenly birthday Dad', 'In Memory of Dad'), ("Dad's no longer with us. A page for Dad", 'In Memory of Dad'), ('Mum lost her battle with cancer. A page for Mum', 'In Memory of Mum'), ('Dad is dead serious about cricket. A party page for Dad', None), ('We lost to Australia. A page for the team', None), ('Grandma passed on her recipes to me. A page for Grandma', None), ('A page to remember his life and work. He loved chess', 'In Loving Memory'), ('We lost our newborn son. A page for him', 'In Loving Memory'), ("Riya's exams start tomorrow", 'Good Luck Riya'), ('Riya did well in her exams. Dinner tomorrow', 'Congratulations'), ('Grandma is in hospital. A page for Grandma', 'Get Well Soon Grandma'), ('Mum works in the hospital. A page for Mum, she loves roses', None), ('Thanksgiving dinner for the family', 'Happy Thanksgiving'), ('Anniversary page for Mummy Papa', 'Mummy & Papa'),
                       ("Remember Grandpa on his birthday. He died in 2019", "In Memory of Grandpa"), ("We miss you Dad. A page for him", "Thinking of Dad"), ("Karan is 40 today!", "Happy Birthday Karan"), ("House warming for Asha and Dev", "Happy New Home Asha and Dev"),
                       ("Leo's first day of school tomorrow", "Good Luck Leo"), ("Birthday party for twins Aanya and Arya", "Happy Birthday Aanya & Arya"), ("Farewell Ben, we will miss you", "Farewell Ben"), ("Get well soon Ben", "Get Well Soon Ben"),
                       ("Maya's birthday. Don't miss her party", "Happy Birthday Maya"), ("Birthday of Maya tomorrow. She turns 6", "Happy Birthday Maya"), ("Maya lost her baby tooth! A page for Maya", None), ("Going away party for Ben. We'll miss you", None),
                       ("We lost Grandpa to Covid. A page for Grandpa", "In Memory of Grandpa"), ("Mum's birthday. We lost her to Covid", "In Memory of Mum"), ("Remembering Grandpa's life. He loved roses", "In Memory of Grandpa"),
                       ("Ben passed on Monday. He was a proud father. A page for Ben", "In Memory of Ben"), ("My friend Ben passed last year, a page for him please!", "In Memory of Ben"), ("Ben passed on last Sunday. Farewell page for Ben", "In Memory of Ben"),
                       ("Ben is no longer with us. He loved every party. A page for Ben", "In Memory of Ben"), ("In memory of Grandpa. He loved Christmas and roses", "In Memory of Grandpa"), ("We lost our teacher Meera last week. A page for her", "In Memory of Meera"),
                       ("Mum and Dad died in 2020. A page for Mum and Dad", "In Memory of Mum and Dad"), ("Mum and Dad's anniversary. They both died in 2020", "In Memory of Mum and Dad"), ("A page for Maya and Grandpa, who died last year", "In Memory of Grandpa"),
                       ("Dad died last year. Our wedding is on Sunday, make a page", "Congratulations"), ("Mum died in May. A page for our new house please", "Happy New Home"), ("Our guests left us on Sunday. Thank you page for them", "Thank You"),
                       ("It's Asha's birthday. She would have been 10 minutes late", "Happy Birthday Asha"), ("A page to remember Maya's first birthday", "Happy Birthday Maya"), ("Priya is no longer with us, she joined Google. Farewell page for Priya", "Farewell Priya"),
                       ("Diwali page with best wishes for everyone", "Happy Diwali"), ("Merry Christmas and all the best to everyone", "Merry Christmas"), ("Thank you Mrs Rao for everything, all the best", "Thank You Mrs Rao"),
                       ("Thank you Sunita Ma'am for everything", "Thank You Sunita Ma'am"), ("Planning Maya's birthday. She loves tigers", "Happy Birthday Maya"),
                       ("Mum and Dad's anniversary. Dad died in 2020", "In Memory of Dad"), ("Ben and Rose's anniversary. Rose died last year", "In Memory of Rose"), ("In loving memory of Ben and Rose", "In Memory of Ben and Rose"),
                       ("Nani's birthday. Nana died last year", "Happy Birthday Nani"), ("Dada's birthday. Nana expired last month", "Happy Birthday Dada"), ("Suresh uncle's birthday. Rajesh uncle died last month", "Happy Birthday Suresh Uncle"),
                       ("Riya passed last week! She loves pandas. A page for Riya", None), ("Arjun passed this year with 90%. A page for him, he loves cricket", None), ("Maya's birthday. We lost Maya's favourite toy tiger, so cheer her up", "Happy Birthday Maya"),
                       ("Farewell for Priya. We lost Priya to Google!", None), ("A page remembering our Goa trip", None), ("We lost Grandpa to cancer. A page for him", "In Memory of Grandpa"),
                       ("In memory of our baby girl Isla", "In Memory of Isla"), ("Our baby Noah died last month. A page for him", "In Memory of Noah"), ("In memory of my father, a champion swimmer", "In Memory of Father"),
                       ("In memory of Grandma, who passed away on New Year's Eve", "In Memory of Grandma"), ("Grandpa passed away on Diwali. A page to remember him. He loved lanterns", "In Memory of Grandpa"),
                       ("A page for Meera. Her father died on Christmas Day", "Thinking of Meera"), ("Dadi passed away. She was married to Dada for 60 years", "In Memory of Dadi"),
                       ("Christmas party for everyone. We lost Grandpa this year", "Merry Christmas"), ("Our wedding on Sunday. We lost Dad last year", "Congratulations"), ("Welcome baby Kabir. His grandpa passed away last month", "Welcome Baby Kabir"),
                       ("Mum's birthday. We lost her in May", "In Memory of Mum"), ("It's Dad's birthday. He died last year. He loved roses", "In Memory of Dad"), ("Today would have been Mum's 70th birthday", "In Memory of Mum"), ("It's Mum's 70th birthday", "Happy Birthday Mum"),
                       ("A page for my dad, who passed two years ago", "In Memory of Dad"), ("A page for Grandpa who is in heaven now", "In Memory of Grandpa"), ("Punyatithi page for my father", "In Memory of Father"),
                       ("Thinking of you page for Priya, she lost her dad", "Thinking of Priya"), ("Sorry for your loss page for Anita", "Thinking of Anita"), ("Rip open the presents, it is Maya's birthday", "Happy Birthday Maya"), ("New Year's Eve. We visit the Lincoln Memorial after", "Happy New Year"),
                       ("Celebration of life for Grandpa. He loved roses.", "In Memory of Grandpa"), ("A page for Grandpa, who is no longer with us. He loved roses.", "In Memory of Grandpa"), ("A page to remember Grandpa. We lost him last month.", "In Memory of Grandpa"),
                       ("A page in remembrance of Grandpa.", "In Memory of Grandpa"), ("A page for Grandpa, who passed away last year. He loved roses.", "In Memory of Grandpa"), ("Grandpa's death anniversary", "In Memory of Grandpa"), ("A memorial page", "In Loving Memory")]:
        got = chore.house_plan(text)
        loud = [i["idea"] for i in got["ideas"] if re.search(chore.LOUD, i["idea"])]
        check("whose page it is: " + text[:52], got["sign"] == sign and (not sign.startswith(("In ", "Thinking")) or not loud and got["picture"] == "heart") if sign else not got["sign"].startswith(("In ", "Thinking")), (got["sign"], loud))
    for text, want in [("She's allergic to nuts so bring a chocolate cake", ['nuts']), ("Don't put nuts in the cake", ['nuts']), ('She wants a cake without eggs', ['eggs']), ('The cake should have no nuts or eggs', ['nuts', 'eggs']), ('She loves chocolate but it makes her sick', ['chocolate']), ('Food allergies: eggs, milk and nuts', ['eggs', 'milk', 'nuts']), ('No kaju or badam please', ['kaju', 'badam']), ('Dietary needs: no nuts', ['nuts']), ("She can't live without chocolate", []), ('We want a cake without nuts, balloons and music', ['nuts'])]:
        away = [s["what"].lower() for s in taste.said("Neha's birthday. " + text) if s["no"]]
        check("just these stay away: " + text, away == want, away)
    check("a warning about food is always shown as it was written", [taste.warnings("Neha's birthday. " + t) for t in ("She gets sick if she eats fish. She loves tigers!", "She loves chocolate cake.", "No nuts please", "She is vegan", "No clowns please.")] ==
          [["She gets sick if she eats fish."], [], ["No nuts please"], ["She is vegan"], []], [taste.warnings("Neha's birthday. " + t) for t in ("She gets sick if she eats fish. She loves tigers!", "No clowns please.")])
    for text, want in [("She will die if she eats nuts", (["nuts"], True)), ("Careful, nuts", (["nuts"], True)), ("Nut trouble for her, so be careful", (["nut"], True)), ("She is vegan", (["vegan"], True)), ("She has an allergy", (["allergy"], True)), ("She's allergic to flowers", ([], False)), ("She is vegetarian", (["vegetarian"], True)),
                       ("She is allergic to nuts", ([], False)), ("She has no allergies", ([], False)), ("She loves chocolate cake", ([], False)), ("We want lots of fruit", ([], False)), ("Dairy-free and nut-free please", ([], False)), ("She loves tigers. Ben is coming too", ([], False))]:
        got = taste.half_heard("Neha's birthday. " + text)
        check("a food that was not understood is asked about: " + text, got == want, got)
    for text in ("Nuts are dangerous for her", "Nuts make her ill", "She cannot tolerate nuts", "no nuts no balloons", "No nuts please, she is allergic", "She doesn't eat nuts", "Nut allergy!", "Nut-free cake please", "She has a serious allergy to nuts", "She can't eat nuts"):
        away = [s["what"].lower() for s in taste.said("Neha's birthday. " + text) if s["no"]]
        check("a food to keep out is heard: " + text, away in (["nuts"], ["nut"], ["nuts", "balloons"]), away)
    ben_big = {"name": "Ben", "who": "", "likes": [], "avoid": [], "style": "big", "plays": ""}
    calm = chore.read_plan('{"sign": "For Ben", "decorations": [{"what": "a giant disco ball", "person": 1}, {"what": "a confetti cannon"}, {"what": "candles", "person": 1}]}', [ben_big], "A page in memory of Ben, who died last week.")
    check("the AI's page for somebody who died is quiet too", ([i["idea"] for i in calm["ideas"]], calm["ideas"][0]["bold"], calm["picture"]) == (["candles"], 0, "heart"), calm)
    check("and the AI's plan is held to the same words", [i["idea"] for i in chore.read_plan('{"sign": "Hello", "decorations": ["balloons", "a tiger"]}', (), "A party. No balloons please.")["ideas"]] == ["a tiger"])
    crowd = {n.lower(): {"name": n, "who": who, "city": "", "visits": [], "brought": [], "told": [{"what": what, "day": "2026-12-20"}]}
             for n, who, what in [("Will", "friend", "snakes"), ("Hope", "the", "ghosts"), ("Asha", "sister", "robots"), ("Maya", "", "tigers")]}
    check("everyday words are not guests, and my sister Maya is Maya", [c["name"] for c in taste.people("My sister Maya will be 8, I hope it is fun. Maya's birthday, with my friend Lee", crowd)] == ["Maya"]
          and [c["name"] for c in taste.people("Will is coming, and my sister too", crowd)] == ["Will", "Asha"])
    def wrapped(like, birthday=False, avoid=()):
        c = {"name": "X", "likes": [{"what": like, "told": True, "n": 1, "how": ""}], "avoid": list(avoid), "style": ""}
        g = gifts.pick(c, birthday)
        return g and gifts.right_owner(g, c) and g["what"]
    said = [wrapped("baby elephants"), wrapped("unicorns", True), wrapped("chicken biryani"), wrapped("a huge birthday cake", True), wrapped("a cool dragon"), wrapped("fries"),
            wrapped("tigers", True, ["chocolate cake"]), wrapped("roses", False, ["cookies"]), wrapped("roses", False, ["cookies", "cake"])]
    check("a gift is named after the thing itself", said == ["a little elephant", "a unicorn cake", "a chicken cookie", "a birthday cake", "a little dragon", "a cookie with fries on it", "a tiger cookie", "a rose cake", None], said)
    check("nobody's taste is made up", heard("We love fireworks. I like tea.") == [("", "fireworks", False), ("", "tea", False)] and not taste.learn("We love fireworks. I like tea.") and list(guests.load()) == ["ben"])
    ben = taste.cards()[0]
    check("a card is counted from what was brought, and how it ended", ben["style"] == "big" and [x["what"] for x in ben["likes"]] == ["a giant disco ball", "a snowman wearing sunglasses"], ben["plays"])
    check("the host can teach a card, and take it back", taste.learn("Ben loves penguins. Ben hates disco balls.") and taste.cards()[0]["likes"][0]["what"] == "penguins"
          and not any("disco" in x["what"] for x in taste.cards()[0]["likes"]) and taste.unlearn("Ben", "penguins") and taste.unlearn("Ben", "disco balls") and taste.cards()[0]["likes"][0]["what"] == "a giant disco ball")
    ex = {c["name"]: c for c in taste.cards(taste.EXAMPLE)}
    check("a chore finds its people by name, or by what they are", [c["name"] for c in taste.people("Welcome Grandma home, Ben is coming", taste.EXAMPLE)] == ["Rose", "Ben"]
          and len(taste.people("New Year for the whole family", taste.EXAMPLE)) == 3 and not taste.people("a page with roses", taste.EXAMPLE))
    got = {n: gifts.pick(c, birthday=False)["what"] for n, c in ex.items()}
    check("an animal lover gets a pet, everyone else a cookie, and a birthday a cake", got == {"Maya": "a little tiger", "Ben": "a giant snowman cookie", "Rose": "a rose cookie"}
          and gifts.pick(ex["Maya"], birthday=True)["what"] == "a tiger cake", got)
    check("nobody gets what they want kept away", gifts.pick(dict(ex["Maya"], avoid=["tigers"]))["what"] == "a balloon cookie")
    check("a gift for the wrong person never passes its check", all(gifts.right_owner(gifts.pick(c), c) for c in ex.values()) and not gifts.right_owner(gifts.pick(ex["Ben"]), ex["Maya"])
          and not gifts.right_owner(dict(gifts.pick(ex["Ben"]), name="Maya"), ex["Maya"]))
    check("the AI cannot give a cup of tea as a pet, or something that is not on the card", gifts.pick(ex["Rose"], choice=("pet", "roses"))["kind"] == "cookie" and gifts.pick(ex["Rose"], choice=("cake", "a gold watch"))["what"] == "a rose cookie")
    check("a gift's page has a name nobody can guess", gifts.load("../state") is None and gifts.load("h-") is None and not gifts.open_it("h-aaaaaaaaaaaaaaaa"))


# ---- part 2: the real thing ----------------------------------------------------

BASE = "http://localhost:8080"


def make_real():
    """"Make it real", with a pretend map and a pretend Razorpay."""
    def shop(n, name, kind="bakery", **tags):
        return {"type": "node", "id": n, "lat": 18.5, "lon": 73.9 + n / 1000, "tags": dict({k.replace("_", ":"): v for k, v in tags.items()}, name=name, shop=kind)}

    asked, sent, down = [], [], [False]
    bakers = [shop(1, "Big Chain", brand="Big Chain", opening_hours="24/7"), shop(2, "Many"), shop(3, "Many"), shop(4, "Many"), shop(5, "Lane Bakery"),
              dict(shop(6, "Kind <b>Oven</b>"), tags={"shop": "bakery", "name": "Kind <b>Oven</b>", "opening_hours": "Mo-Su", "website": "x"}),
              shop(7, "Cake Corner", "pastry"), shop(8, "x"), {"type": "node", "id": 9}, shop(10, "Shoes", "shoes")]
    toys = [shop(20, "Toy Box", "toys"), shop(21, "Gift Hut", "gift"), shop(22, "Play Barn", "toys")]

    def pretend_map(q):
        asked.append(q)
        if down[0]:
            real.map_rests["until"] = time.time() + 60
            raise real.Refused("The map does not answer right now. Try again in a minute.")
        return toys if "toys" in q else bakers

    pay = {"key": "test", "status": "created", "paid": 0, "n": 0}

    def pretend_razorpay(base, method, path, body=None, timeout=20):
        sent.append((method, path, body))
        if body and body.get("upi_link"):
            return (400, {"error": {"description": "UPI Payment Links is not supported in Test Mode. Please experience the product in Live Mode."}}) if pay["key"] == "test" \
                else (200, {"id": "plink_LIVE1234"}) if pay["key"] == "live" else (401, {"error": {"description": "The api key provided is invalid"}})
        if method == "GET":
            return 200, {"status": pay["status"], "amount_paid": pay["paid"]}
        if path.endswith("/cancel"):
            return 200, {}
        pay["n"] += 1
        return 200, {"id": "plink_ABC%05d" % pay["n"], "short_url": "https://rzp.io/i/abc%d" % pay["n"], "amount": body["amount"]}

    def key(kind):
        """A connector with this kind of key, or none."""
        pay["key"] = kind
        real.proven.clear()
        base, why = None, ""
        if kind:
            try:
                base = "http://gateway" if real.is_test_key("http://gateway") else None
                why = "" if base else "not a test key"
            except real.Refused as no:
                why = str(no)
        real.till_state.update(at=time.time() + 9999, base=base, why=why)

    was = real.ask_map, real.talk
    real.ask_map, real.talk = pretend_map, pretend_razorpay
    try:
        taste.learn("Asha loves snowmen. Asha does not like nuts or clowns. Neel loves tigers.")
        book = guests.load()
        book["asha"]["city"], book["neel"]["city"] = "Pune", ""
        guests.save(book)
        def gift(name, slot="host", kind="cookie", like="snowmen", what="a giant snowman cookie"):
            return gifts.wrap({"name": name, "kind": kind, "what": what, "like": like, "picture": "x", "big": True, "why": ""}, slot, "h-test")["id"]
        a, n, v = gift("Asha"), gift("Neel", kind="pet", like="tigers", what="a giant tiger"), gift("Ben", "visitor")
        key(None)
        p = real.look(a, True)
        names = [s["name"] for s in p["shops"]]
        check("real shops from the map: small ones first, no markup, no chain while there are others", p["status"] == "choose" and p["city"] == "Pune"
              and names == ["Kind bOven/b", "Lane Bakery", "Cake Corner"], names)
        check("it says why, from what the map really says", p["shops"][0]["why"] == "A bakery, not a chain, as far as the map knows, its opening hours are on the map", p["shops"][0]["why"])
        check("the words fit a real shop: not giant, with the nuts kept out and the clowns left out",
              p["words"] == "Hello! I would like a big snowman cookie, for Asha. I can pay up to {LIMIT}. Please, no nuts. Can you make it?", p["words"])
        n_asked = len(asked)
        real.look(a, True)
        check("a city is asked for once, and only its rough spot leaves", len(asked) == n_asked == 1 and "18.5,73.9" in asked[0] and not re.search("Asha|Pune|snow", asked[0]), asked[0])
        q = real.look(n, True)
        check("no city on the card: it asks, and a street address is no city", q["status"] == "city" and real.look(n, True, "12 Hill Road")["status"] == "city")
        q = real.look(n, True, "leeds")
        check("a pet is a soft toy from a toy shop, never a live animal", q["shops"][0]["name"] == "Toy Box" and "a soft toy tiger" in q["words"] and "Leeds" == q["city"], q["words"])
        check("a yes needs a shop and a limit from the screen", all(refused(real.yes, a, True, s, l) for s, l in
              (("node/999", 500), ("node/6", 400), ("node/6", "500"), ("node/6", True), (None, 500), ("node/6", 1000000))))
        check("the host's gifts are closed to visitors, and a bad name finds nothing", all(refused(real.look, g, m) for g, m in ((a, False), (v, True), ("../x", False), ("", True))))
        r = real.yes(a, True, "node/5", 300)
        check("with no key it ends at the practice till, and is written down", r["status"] == "paid" and r["by"] == "practice" and r["picked"]["name"] == "Lane Bakery" and r["limit"] == 300 and not r["pay"]
              and real.look(a, True)["status"] == "paid" and not sent)
        check("start again: the plan is new, the city is kept", real.no(a, True)["status"] == "choose" and real.look(a, True)["city"] == "Pune")
        q = real.look(v, False)
        check("a shop in Leeds is paid in pounds, in Lisbon in euros, in Boston in dollars", (q["money"], list(q["limits"]), q["limit"]) == ("£", [10, 20, 30], 20) and refused(real.yes, v, False, "node/6", 500)
              and [real.money(places.find(c)["tz"])[0] for c in ("Lisbon", "Boston", "Kochi", "Dubai")] == ["€", "$", "₹", "US$"], q["money"])
        r = real.yes(v, False, "node/6", 20, "Mumbai")
        check("a visitor plays it through for a made-up person, and nothing is kept", r["status"] == "paid" and r["by"] == "practice" and r["city"] == "Leeds" and r["made_up"]
              and not os.path.exists(gifts.place(v + ".real")) and real.look(v, False)["status"] == "choose")

        key("live")
        check("a real key is found out: its link is cancelled and the key is not used", real.till_state["base"] is None and sent[-1][1] == "/payment_links/plink_LIVE1234/cancel")
        r = real.yes(a, True, "node/6", 500)
        check("then no payment link is ever made", r["by"] == "practice" and pay["n"] == 0 and "not a test key" in r["why"])
        real.no(a, True)
        key("broken")
        check("a key that cannot be proven is not used either", real.till_state["base"] is None and real.yes(a, True, "node/6", 500)["by"] == "practice" and pay["n"] == 0)
        real.no(a, True)

        key("test")
        del sent[:]
        r = real.yes(a, True, "node/6", 500)
        check("with a test key: one test link, for the limit the host said yes to", r["status"] == "paying" and r["pay"] == "https://rzp.io/i/abc1" and [x[2]["amount"] for x in sent] == [100, 50000] and "TEST" in sent[1][2]["description"])
        check("Razorpay hears no name, no wish and no city", not re.search("asha|pune|snow|oven", json.dumps(sent).lower()))
        check("a second yes changes nothing", real.yes(a, True, "node/5", 1000)["pay"] == r["pay"] and pay["n"] == 1)

        def later(status, paid=0):
            pay.update(status=status, paid=paid)
            real.write(real.path(a), dict(real.load(a), asked=0))
            return real.look(a, True)

        check("a payment that is too small is no payment", later("paid", 100)["status"] == "paying")
        check("only Razorpay's own answer ends it", later("paid", 50000)["status"] == "paid" and real.look(a, True)["by"] == "razorpay")
        real.no(a, True)
        real.yes(a, True, "node/6", 300)
        r = later("expired")
        check("a link that ran out: the host may say yes again", r["status"] == "choose" and "closed" in r["why"], r["why"])
        real.yes(a, True, "node/6", 300)
        real.no(a, True)
        check("taking the yes back closes the link", sent[-1][1].endswith("/cancel") and real.look(a, True)["status"] == "choose")
        real.write(os.path.join(turn.DATA, "till.json"), {"links": real.LINKS})
        made = pay["n"]
        check("it stops before Razorpay's own limit on test links", real.yes(a, True, "node/6", 300)["by"] == "practice" and pay["n"] == made)

        os.remove(os.path.join(turn.DATA, "till.json"))
        real.no(a, True)
        pay["key"] = "live"                           # somebody puts a real key behind the same connector
        r, r2 = real.yes(a, True, "node/6", 300), (real.no(a, True), real.yes(a, True, "node/6", 300))[1]
        probes = [x for x in sent if x[2] and x[2].get("upi_link")]
        check("a key that was changed to a real one is found out before the link, and only asked once", r["by"] == r2["by"] == "practice" and "not a test key" in r["why"] and pay["n"] == made
              and sent[-1][1] == "/payment_links/plink_LIVE1234/cancel" and sent[-2] == probes[-1], sent[-2:])
        check("a visitor never reaches Razorpay", real.yes(v, False, "node/6", 20)["by"] == "practice" and pay["n"] == made)
        down[0] = True
        real.no(a, True)
        check("the map is down: a city that is known still works, a new one says so", real.look(a, True)["status"] == "choose" and "map does not answer" in refused(real.look, n, True, "Mumbai"))
        many = len(asked)
        refused(real.look, n, True, "Delhi")
        check("and the map is left in peace for a minute", len(asked) == many)
        real.map_rests["until"] = 0.0
        down[0] = False

        # ---- the words for the baker, a map that gives up, a wipe in the middle, a town that is not in the list
        def told(*avoid):
            say, unsaid = real.words({"kind": "cake", "what": "a rose cake", "like": "roses", "name": "Om"}, {"avoid": list(avoid)})
            return (say.split("{LIMIT}.")[1].replace(" Can you make it?", "") + "".join(" (%s)" % u for u in unsaid)).strip()
        for avoid, want in [(["cashews"], "Please, no cashews."), (["almonds", "cashews"], "Please, no almonds and no cashews."), (["cheese"], "Please, no cheese."), (["clowns", "balloons"], ""), (["food colouring", "paneer"], "Please, no food colouring and no paneer."),
                            (["cookies"], ""), (["jackfruit"], "Please, no jackfruit."), (["needles"], "(needles)"), (["nut", "loud music in the evening"], "Please, no nut."), (["unicorns", "butterflies"], ""), (["grapes", "the dark"], "Please, no grapes. (the dark)")]:
            check("the baker hears: " + ", ".join(avoid), told(*avoid) == want, told(*avoid))
        one, answers, rest = real.one_map, [], real.time.sleep
        try:
            real.one_map = lambda url, q, t: (answers.append(url), {"elements": [], "remark": "runtime error: Query timed out"} if len(answers) == 1 else {"elements": bakers})[1]
            real.time.sleep = lambda s: None
            check("a map that ran out of time is asked again, somewhere else", was[0]("x") == bakers and len(set(answers)) == 2, answers)
        finally:
            real.one_map, real.time.sleep = one, rest
        nothing, real.ask_map = real.ask_map, lambda q: []
        spot = places.find("Chennai")
        empty = real.shops(spot, "sweet")
        shelf = real.kept()
        shelf["13.1,80.3,sweet"]["t"] -= 700
        real.write(real.shelf(), shelf)
        real.ask_map = nothing
        check("no shop there is only believed for ten minutes", empty == [] and len(real.shops(spot, "sweet")) > 2)

        def wiped_meanwhile(q):
            real.forget()
            return bakers
        real.ask_map = wiped_meanwhile
        real.shops(places.find("Kochi"), "sweet")
        check("a wipe while the map is thinking leaves no city behind", not [k for k in real.kept() if k.startswith("10.0,76.3")], list(real.kept()))
        real.ask_map = nothing
        find, looked = places.find, []
        try:
            places.find = lambda c: (looked.append(c), {"name": "Tirur", "lat": 10.9, "lon": 75.9, "tz": "Asia/Kolkata"} if c == "Tirur" and len(looked) == 1 else find(c) if c != "Tirur" else None)[1]
            ok = real.look(n, True, "Tirur")["status"] == "choose" and real.yes(n, True, "node/20", 500, "Tirur")["status"] == "paid"
            check("a town that is not in the list is looked up once", ok and looked == ["Tirur"], looked)
        finally:
            places.find = find
        real.no(n, True)
        real.write(real.path(n), {})
        check("a yes with no city says so", "Which city" in refused(real.yes, n, True, "node/20", 500))
        real.map_rests["until"] = 0.0
        real.yes(a, True, "node/6", 300)
        chore.forget()
        left = os.listdir(gifts.place())
        check("a wipe takes the plans and the cities, and leaves the made-up people", not [f for f in left if f.startswith("h-")] and v + ".json" in left and list(real.kept()) and
              all(k.startswith(("18.5,73.9", "53.8,-1.5", "38.7,-9.1")) for k in real.kept()), left)
    finally:
        real.ask_map, real.talk = was
        real.map_rests["until"] = 0.0


def call(path, body=None, host=""):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "X-Burst-Host": host})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read()
            return r.status, json.loads(raw) if "json" in r.headers.get("Content-Type", "") else raw.decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw or b"{}")
        except ValueError:
            return e.code, {}


def wait_for(look, secs):
    end = time.time() + secs
    while time.time() < end:
        got = look()
        if got:
            return got
        time.sleep(1)
    return None


def on_the_tree(part):
    from playwright.sync_api import sync_playwright
    key, out = room.host_key(), "/tmp/phonetest"
    os.makedirs(out, exist_ok=True)
    if call("/api/host/room", host=key)[1].get("open"):
        print("a party is on: run this another time")
        return
    over = lambda: (lambda c: c if c and c["status"] not in chore.LIVE else None)(call("/api/host/room", host=key)[1].get("chore"))
    if not wait_for(lambda: not chore.busy(), 200) or chore.live("host"):
        print("the host has a chore of their own: run this another time")
        return
    wait_for(lambda: call("/api/show")[1]["status"] == "idle", 60)

    for path in ("/api/host/chore", "/api/host/chore/stop"):
        check("a stranger cannot use %s" % path, call(path, {"text": "a birthday"}, host="nope")[0] == 403)
    check("a visitor cannot type a chore", call("/api/chore", {"n": "a birthday"})[0] == 409 and call("/api/chore", {})[0] == 409)
    before = os.path.getmtime(decorators.REST) if os.path.exists(decorators.REST) else 0
    score = {k: turn.load_state()[k] for k in ("record", "bursts", "total_hits")}

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        errors = []
        if part in ("", "visitor"):
            # ---- a judge alone, on the public page: one press
            page = browser.new_context(viewport={"width": 1280, "height": 1000}).new_page()
            page.on("pageerror", lambda e: errors.append(str(e)[:120]))
            page.goto(BASE + "/")
            page.wait_for_function("[...document.querySelectorAll('#cPick button')].length === 3 && seenOnce", timeout=20000)
            page.screenshot(path=out + "/chore-before.jpg", type="jpeg", quality=80)
            t = time.time()
            page.click("#cPick button >> nth=0")
            page.wait_for_function("document.getElementById('cStatus').textContent.includes('working')", timeout=15000)
            st, r = call("/api/hit", {"idea": "fireworks"})
            check("while a chore is on, nobody else touches the page", st == 409 and "chore" in r.get("error", ""), r.get("error", ""))
            shown = 0
            while time.time() - t < 260 and choreish(page):
                if shown < 3 and page.locator("#cList li.done").count() >= 3 + shown * 2:
                    shown += 1
                    page.screenshot(path=out + "/chore-during-%d.jpg" % shown, type="jpeg", quality=80)
                page.wait_for_timeout(1000)
            page.wait_for_timeout(2500)
            c = call("/api/show")[1]["chore"]
            check("one press, and the chore is finished alone", c["status"] == "done", "%.0f s, %d rewinds. %s" % (time.time() - t, c["rewinds"], c["report"] or c["why"]))
            print("   " + "\n   ".join("%-5s %s | %s" % (s["state"], s["what"], s["note"]) for s in c["steps"]))
            check("the page shows the list, the gifts, the report and the finished page", page.locator("#cList .chSteps li").count() == len(c["steps"]) and page.locator("#cList .gifts li").count() == len(c["gifts"]) == 3 and page.locator("#cList .chPhoto img").count() == 1)
            page.screenshot(path=out + "/chore-after.jpg", type="jpeg", quality=80, full_page=False)
            spots = page.evaluate("['#cList .gifts', '#cPick'].map(q => Math.round(document.querySelector(q).getBoundingClientRect().top)).concat(document.querySelector('#cList details').open)")
            check("what came out of it is above the buttons, and the steps are folded away", 0 < spots[0] < spots[1] and spots[2] is False, spots)
            check("the live page is clean again on the screen too", "Maya" not in page.frames[1].evaluate("document.body.innerText"))
            check("no visitor's chore asked the AI", (os.path.getmtime(decorators.REST) if os.path.exists(decorators.REST) else 0) == before)
            s = turn.load_state()
            check("the Tree is proven clean, and the score did not move", not s.get("chore") and not s["stuck"] and turn.tree_hash() == s["base_hash"] and {k: s[k] for k in score} == score)

            # ---- the finished page, as a friend opens it
            phone = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2).new_page()
            phone.on("pageerror", lambda e: errors.append("phone: " + str(e)[:120]))
            phone.goto(BASE + c["page"])
            phone.wait_for_timeout(2500)
            inside = phone.frames[1].evaluate("[document.getElementById('sign').textContent, document.querySelectorAll('[id^=hk]').length]")
            check("a friend with the link sees the finished page on a phone", inside[0] == c["sign"] and inside[1] >= 3 and phone.evaluate("document.documentElement.scrollWidth") <= 390, inside)
            phone.screenshot(path=out + "/chore-friend.jpg", type="jpeg", quality=80)
            with urllib.request.urlopen(BASE + c["page"] + "/page", timeout=20) as r:
                check("the page itself only ever runs in the sandbox", r.headers.get("Content-Security-Policy", "").startswith("sandbox"))
            check("a made-up page name finds nothing", call("/chore/v-aaaaaaaaaaaa")[0] == 404 and call("/chore/..%2Fstate")[0] == 404 and call("/chore/h-x/page")[0] == 404)
            # ---- the gifts: the right one for each, and each bursts open
            for g in c["gifts"]:
                phone.goto(BASE + g["url"])
                phone.wait_for_timeout(700)
                sealed = phone.inner_text("main")
                if g is c["gifts"][0]:
                    phone.screenshot(path=out + "/gift-closed.jpg", type="jpeg", quality=80)
                phone.click("#it")
                phone.wait_for_timeout(1300)
                phone.screenshot(path=out + "/gift-burst-%s.jpg" % g["name"], type="jpeg", quality=80)
                head = phone.inner_text("#head")
                for _ in range(3):
                    phone.click("#it")
                    phone.wait_for_timeout(150)
                check("the gift for %s stays a secret until it bursts open" % g["name"], g["what"] not in sealed and head == "%s, it is %s!" % (g["name"], g["what"]) and phone.inner_text("#tip") and phone.evaluate("document.documentElement.scrollWidth") <= 390, head + " " + phone.inner_text("#why"))
            phone.screenshot(path=out + "/gift-played.jpg", type="jpeg", quality=80)
            fits = []
            for w, h in ((1280, 600), (375, 553), (640, 300)):          # a small laptop, a small phone, a phone held sideways
                small = browser.new_context(viewport={"width": w, "height": h}).new_page()
                small.goto(BASE + c["gifts"][1]["url"])
                small.click("#it")
                small.wait_for_timeout(1300)
                fits.append(small.evaluate("""() => { const b = q => document.querySelector(q).getBoundingClientRect(), y = scrollY;
                    return b('#why').bottom <= b('footer').top + 1 && b('#head').top + y >= 0 && b('footer').bottom + y <= document.documentElement.scrollHeight + 1 && document.documentElement.scrollWidth <= innerWidth; }"""))
                small.screenshot(path=out + "/gift-%dx%d.jpg" % (w, h), type="jpeg", quality=80)
                small.close()
            check("every word of a giant gift can be read on a small screen", all(fits), fits)
            # ---- "Make it real": a real shop on the map, and a payment that is only a test
            gid = c["gifts"][0]["url"][6:]
            page.click('#cList button[data-real="%s"]' % gid)
            page.wait_for_function("document.querySelector('#real') && !/One moment/.test(document.querySelector('#real').textContent)", timeout=90000)
            page.wait_for_timeout(500)
            page.screenshot(path=out + "/real-choose.jpg", type="jpeg", quality=80)
            real_shops = page.locator("#real input[name=realShop]").count()
            check("a gift for a made-up person finds real shops in their city", 1 <= real_shops <= real.SHOWN and "OpenStreetMap" in page.inner_text("#real") and c["gifts"][0]["name"] in page.inner_text("#real h2"), page.inner_text("#real h2") + " | " + "; ".join(page.locator("#real fieldset >> nth=0 >> b:not(.good)").all_inner_texts()))
            page.click("#real .limits label >> nth=2")
            check("the limit is the visitor's own, in the words and on the button", "1,000" in page.inner_text("#realWords") and "1,000" in page.inner_text("#realYes") and "(test)" in page.inner_text("#realYes"), page.inner_text("#realWords"))
            page.click("#realYes")
            page.wait_for_function("/went through/.test(document.querySelector('#real h2').textContent)", timeout=30000)
            paid = page.inner_text("#real")
            page.screenshot(path=out + "/real-paid.jpg", type="jpeg", quality=80)
            check("a yes is a test, and the window says so", "nothing was ordered" in paid and "No real money moved" in paid and "Test: nothing is ordered" in paid and not re.search(r"on its way|delivered|order number", paid, re.I))
            check("a visitor's yes is kept nowhere", not os.path.exists(gifts.place(gid + ".real")))
            page.keyboard.press("Escape")
            check("the window closes with Escape", not page.locator("#real[open]").count())
            phone.goto(BASE + "/")
            phone.wait_for_selector('#cList button[data-real="%s"]' % c["gifts"][1]["url"][6:], timeout=15000)
            phone.click('#cList button[data-real="%s"]' % c["gifts"][1]["url"][6:])
            phone.wait_for_selector("#realYes", timeout=90000)
            phone.wait_for_timeout(500)
            phone.screenshot(path=out + "/real-phone.jpg", type="jpeg", quality=80)
            box = phone.locator("#real").bounding_box()
            check("on a phone the window fits the screen, and its button can be reached", box["x"] >= 0 and box["x"] + box["width"] <= 390 and phone.locator("#realYes").bounding_box()["height"] >= 40, box)
            check("nobody makes a gift real that is not there", call("/api/real", {"id": "v-aaaaaaaaaaaaaaaa"})[0] in (404, 409) and call("/api/real", {"id": "../state"})[0] in (404, 409) and call("/api/host/real", {"id": gid}, host="nope")[0] == 403)
            check("a made-up gift name finds nothing", call("/gift/v-aaaaaaaaaaaaaaaa")[0] == 404 and call("/api/gift/open", {"id": "../state"})[0] == 404)
            phone.goto(BASE + "/")
            phone.wait_for_timeout(2500)
            check("on a phone the show page is not wider than the screen", phone.evaluate("document.documentElement.scrollWidth") <= 390)
            phone.screenshot(path=out + "/chore-show-phone.jpg", type="jpeg", quality=80)

        if part in ("", "host"):
            # ---- the host's own chore, on the host's screen
            host = browser.new_context(viewport={"width": 1280, "height": 1000}).new_page()
            host.on("pageerror", lambda e: errors.append("host: " + str(e)[:120]))
            host.goto(BASE + "/host#" + key)
            host.wait_for_selector("#choreBox:not([hidden])", timeout=15000)
            host.wait_for_timeout(1500)
            host.screenshot(path=out + "/chore-host-before.jpg", type="jpeg", quality=80)
            away = host.inner_text("#away")
            check("the host is told what it did while they were away", "by myself" in away or "allowance" in away, away[:100])
            host.fill("#chore", "Get the page ready for Maya's birthday. She loves tigers and jasmine. Ben is coming too.")
            t = time.time()
            host.click("#choreNow")
            host.wait_for_function("document.getElementById('choreList').textContent.includes('Working on it')", timeout=20000)
            show = json.dumps(call("/api/show")[1])
            check("the public page says a host's chore is on, and nothing of what it is", '"chore_host": true' in show and "Maya's birthday. She loves tigers and jasmine" not in show)
            wait_for(lambda: host.locator("#choreList li.done").count() >= 6, 90)
            host.wait_for_timeout(2500)
            picture(host, "host-chore.jpg")
            cid = chore.load("host")["id"]
            peek, mine = str(call("/tree/")[1]), str(call("/tree/?chore=" + cid)[1])
            framed = host.frames[1].evaluate("(document.getElementById('sign') || {}).textContent || document.body.innerText")
            check("everybody else sees a wrapped box, and the host sees the page", "No peeking" in peek and "Maya" not in peek and "Maya" in mine and "Maya" in framed, framed[:60])
            check("the host can still open a room", host.locator("#open").is_visible() and host.locator("#choreYields").is_visible())
            check("a wipe waits for the chore", call("/api/host/forget", {}, host=key)[0] == 409)
            c = wait_for(over, 420) or {}
            host.wait_for_timeout(2500)
            check("the host's chore is finished alone", c.get("status") == "done", "%.0f s. %s" % (time.time() - t, c.get("report") or c.get("why")))
            print("   " + "\n   ".join("%-5s %s | %s" % (s["state"], s["what"], s["note"]) for s in c.get("steps", [])))
            host.screenshot(path=out + "/chore-host-after.jpg", type="jpeg", quality=80, full_page=True)
            check("there is something for each of them, and a gift each", "for Ben" in json.dumps(c) and [g["name"] for g in c["gifts"]] == ["Maya", "Ben"], [g["what"] for g in c["gifts"]])
            check("the card it just learned is on the host's screen", "tigers" in host.inner_text("#tastes") and "Ben" in host.inner_text("#tastes"))

            # ---- the host makes a gift real: they say the city first, then they choose
            hid = c["gifts"][0]["url"][6:]
            check("a stranger cannot make the host's gift real", call("/api/real", {"id": hid})[0] in (404, 409) and call("/api/host/real", {"id": hid}, host="nope")[0] == 403)
            host.click('#choreList button[data-real="%s"]' % hid)
            host.wait_for_selector("#realCity", timeout=20000)
            host.screenshot(path=out + "/real-city.jpg", type="jpeg", quality=80)
            host.fill("#realCity", "Pune")
            host.keyboard.press("Enter")
            host.wait_for_selector("#realYes", timeout=90000)
            host.wait_for_timeout(500)
            host.screenshot(path=out + "/real-host.jpg", type="jpeg", quality=80)
            second = host.locator("#real input[name=realShop]").count() > 1
            picked = host.locator("#real fieldset >> nth=0 >> label.pick >> nth=%d >> b >> nth=0" % second).inner_text()
            host.locator("#real fieldset >> nth=0 >> label.pick >> nth=%d >> input" % second).check()
            host.click("#realYes")
            host.wait_for_function("/went through|Now you pay/.test(document.querySelector('#real h2').textContent)", timeout=60000)
            check("the host picks the shop, and the yes is for that shop", picked in host.inner_text("#real") and "nothing was ordered" in host.inner_text("#real"), picked)
            host.reload()
            host.wait_for_selector('#choreList button[data-real="%s"]' % hid, timeout=15000)
            host.click('#choreList button[data-real="%s"]' % hid)
            host.wait_for_function("/went through/.test((document.querySelector('#real h2') || {}).textContent)", timeout=20000)
            check("the host's yes is still there after a reload", picked in host.inner_text("#real"))
            host.keyboard.press("Escape")

            # ---- a party on the page it got ready
            host.click("#choreActs button[data-do=party]")
            opened = wait_for(lambda: (lambda v: v if v.get("open") else None)(call("/api/host/room", host=key)[1]), 120) or {}
            body = call("/tree/")[1]
            check("a party opens on that page: its sign, and its decorations already up", opened.get("sign") == "Happy Birthday Maya" and str(body).count('<div id="hk') + str(body).count("animation") >= 3, opened.get("sign"))
            guest = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2).new_page()
            guest.on("pageerror", lambda e: errors.append("guest: " + str(e)[:120]))
            guest.goto(BASE + "/play#" + opened.get("code", ""))
            guest.fill("#name", "Ben")
            guest.click("#join")
            guest.wait_for_selector("#gift:not([hidden])", timeout=15000)
            guest.screenshot(path=out + "/gift-phone.jpg", type="jpeg", quality=80)
            check("Ben joins, and Ben's own gift is on the phone", guest.get_attribute("#gift", "href") == c["gifts"][1]["url"])
            host.wait_for_timeout(4000)
            guest.goto(BASE + c["gifts"][1]["url"])
            guest.click("#it")
            guest.wait_for_timeout(1300)
            picture(guest, "gift.jpg")
            check("the host sees that Ben opened it", [g["opened"] for g in chore.view("host")["gifts"]] == [False, True])
            check("the big screen says there is a gift, not what it is", "There is a gift for Ben" in host.inner_text("#hello") and "cookie" not in host.inner_text("#hello"), host.inner_text("#hello").replace("\n", " "))
            check("taste cards are never on a party's screen", not host.locator("#tasteBox").is_visible())
            host.screenshot(path=out + "/chore-party.jpg", type="jpeg", quality=80)
            check("the chore box makes room for the party", not host.locator("#choreBox").is_visible())
            call("/api/host/close", {}, host=key)
            clean = wait_for(lambda: not turn.locked() and not turn.load_state().get("party"), 120)
            s = turn.load_state()
            check("after the party the Christmas tree is back, proven", clean and turn.tree_hash() == s["base_hash"] and not s["stuck"])

        if part in ("", "party"):
            # ---- a party interrupts a chore, and the chore finishes afterwards
            call("/api/host/chore", {"text": "New Year page. We love stars, balloons and penguins."}, host=key)
            wait_for(lambda: sum(x["state"] == "done" for x in (call("/api/host/room", host=key)[1].get("chore") or {}).get("steps", [])) >= 4, 120)
            st, v = call("/api/host/open", {"sign": "Happy Birthday Rose", "picture": "cake"}, host=key)
            c = chore.load("host")
            check("a party can start in the middle of a chore, on its own page", st == 200 and v.get("sign") == "Happy Birthday Rose" and "New Year" not in str(call("/tree/")[1]).split("DECORATIONS")[0], c["status"] + ": " + c["why"])
            call("/api/host/close", {}, host=key)
            wait_for(lambda: not turn.locked() and not turn.load_state().get("party"), 120)
            room.run_turn()                       # the quarter-hour turn comes by
            c = chore.load("host")
            check("and the next quarter-hour turn finishes the chore", c["status"] == "done", c.get("report") or c["why"])
            s = turn.load_state()
            check("the Tree is clean at the end", turn.tree_hash() == s["base_hash"] and not s["stuck"] and not s.get("chore"))
        check("no page had a script error", not errors, "; ".join(errors[:3]))
        browser.close()


def picture(page, name):
    """A screen for the public page (web.PICTURES), with made-up guests: replaced only when BURST_PICTURES=1, and then checked by eye."""
    page.screenshot(path="/tmp/phonetest/" + name, type="jpeg", quality=82)
    if os.environ.get("BURST_PICTURES") == "1":
        shutil.copy("/tmp/phonetest/" + name, os.path.join(turn.DATA, "pics", name))


def choreish(page):
    return page.evaluate("document.getElementById('cPick').hidden")


def live_test(part=""):
    """The real guest book and the host's own chores are set aside, and put back whatever happens."""
    real_chore, spare = chore.path("host"), chore.path("host") + ".kept"
    if os.path.exists(real_chore):
        os.replace(real_chore, spare)
    mine = set(os.listdir(chore.shelf())) if os.path.isdir(chore.shelf()) else set()
    guests.save({})
    guests.came("Ben", "neighbour", "", "Happy New Year", "2026-12-28")
    guests.brought("Ben", "neighbour", "", "Happy New Year", "a snowman wearing sunglasses", "a snowman", False, "2026-12-28")
    guests.brought("Ben", "neighbour", "", "Happy New Year", "a giant disco ball", "a disco ball", False, "2026-12-28")
    try:
        on_the_tree(part)
    finally:
        if room.current():
            room.close_room()
            if room.undressing:
                room.undressing.join()
        chore.gone(real_chore)
        if os.path.exists(spare):
            os.replace(spare, real_chore)
        for f in os.listdir(chore.shelf()) if os.path.isdir(chore.shelf()) else []:
            if f.startswith("h-") and f not in mine:
                chore.gone(chore.shelf(f))
        gifts.forget(keep=lambda g: g["id"].startswith("v-") or chore.record(g["chore"]))
    return 0


if __name__ == "__main__":
    if "live" in sys.argv[1:]:
        ran = guests.kept(lambda: live_test(next((a for a in sys.argv[1:] if a != "live"), "")))
        bad += ran                            # not in one line: the checks count up while it runs
    else:
        rules()
    print("choretest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    sys.exit(1 if bad else 0)
