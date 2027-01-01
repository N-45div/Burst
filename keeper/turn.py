#!/usr/bin/env python3
"""One turn of Burst. Runs ON THE KEEPER.

  1. Get the next decoration.
  2. Add it to the live page on the tree.
  3. Run the check.
  4. Pass: the hit counts. Fail: the piñata bursts and the tree is rewound.

The keeper holds no Fly token. It drives the tree with `sprite-env sprite ...`,
which works because of its grants: sprite.exec, sprite.checkpoint and sprite.restore (and http, to look at the page).
"""
import base64
import datetime
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

import decorators
import guests
import housekit
import memory

try:
    import fcntl                      # the Keeper (Linux): a real lock, which the system lets go when a turn ends
except ImportError:
    fcntl = None

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
SHOTS = os.path.join(DATA, "shots")
STATE = os.path.join(DATA, "state.json")
LOCK = os.path.join(DATA, "turn.lock")
ROOM = os.path.join(DATA, "room.json")
KEEPS = os.path.join(DATA, "keeps")

TREE = "burst-tree"
TREE_URL = os.environ.get("BURST_TREE_URL", "http://http--burst-tree.sprite.internal/")
SITE = "/home/sprite/tree/site"
# Every hit also leaves some mess outside the page: scraps of wrapping paper in the Tree's attic, a real folder
# next to the site. Git could put the page back; only the Sprite's rewind takes the attic back too.
ATTIC = "/home/sprite/attic"
SCRAPS = 10              # files a hit leaves, times its number in the round
BEFORE = "/tmp/burst-before-%s.html"   # on the Tree: the page as it was before this hit, to put back a hit that cannot be checked


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sprite_env(*args, timeout=180, tries=6):
    """Run sprite-env. Right after a rewind the tree is busy for a few seconds, so try again."""
    for attempt in range(tries):
        try:
            r = subprocess.run(["sprite-env", *args], capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            return 124, "", "sprite-env gave no answer"
        busy = "bridge request failed" in (r.stdout + r.stderr) and args[:2] != ("sprite", "restore")
        if not busy:
            break
        time.sleep(4)
    return r.returncode, r.stdout, r.stderr


def tree_exec(cmd, timeout_ms=120000):
    """Run a shell command on the tree. Returns (exit_status, stdout)."""
    code, out, err = sprite_env("sprite", "exec", TREE, "--no-stream", "--timeout-ms", str(timeout_ms),
                                "--", "/bin/sh", "-lc", cmd, timeout=timeout_ms / 1000 + 30)
    for line in reversed(out.strip().splitlines()):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("type") == "exec":
            return d.get("exit_status"), (d.get("stdout") or "") + (d.get("stderr") or "")
        if d.get("type") == "error":
            return -1, json.dumps(d.get("error"))
    return -1, (out + err)[-500:]


def attic_count(timeout_ms=120000):
    """How many files the party has left in the attic."""
    code, out = tree_exec("find %s -type f 2>/dev/null | wc -l" % ATTIC, timeout_ms)
    try:
        return int(out.strip()) if code == 0 else None
    except ValueError:
        return None


def page_answers():
    try:
        with urllib.request.urlopen(TREE_URL, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def wake_tree(secs=20):
    """True once the Tree's page answers. A Sprite that was asleep takes a few seconds to wake up."""
    end = time.time() + secs
    while True:
        if page_answers():
            return True
        if time.time() >= end:
            return False
        time.sleep(1)


def undecided(result):
    """True when the check did not really get to judge the page: it never loaded, or the check itself broke.
    A Tree that is still waking up looks like that too, so it is looked at again before anything counts."""
    if result.get("ok"):
        return False
    if result.get("reason") in ("the check could not run", "the page froze"):
        return True
    status = (result.get("metrics") or {}).get("status")
    return "loads" in (result.get("failed") or []) and status in (None, 0, 502, 503, 504)


def public_metrics(m):
    """What the check measured, without the sign's own words (a party's sign may name someone)."""
    m = dict(m or {})
    if isinstance(m.get("sign"), dict):
        m["sign"] = {k: v for k, v in m["sign"].items() if k != "text"}
    return m


def tree_hash():
    """A fingerprint of every file in the tree's site folder, and of every file in the attic.
    A clean tree has no attic, and then the fingerprint is the site folder's alone."""
    code, out = tree_exec("cd %s && { find . -type f | sort | xargs sha256sum; find %s -type f 2>/dev/null | sort | xargs -r sha256sum; }"
                          " | sha256sum | cut -c1-16" % (SITE, ATTIC))
    return out.strip() if code == 0 and out.strip() else None


def rewind(state):
    """Put the whole tree back to the clean checkpoint.

    It only counts when the tree's files match the clean ones exactly.
    "The page answers" is not proof: a tree that was never rewound answers too.
    Returns (really back, seconds, tries).
    """
    start = time.time()
    for attempt in range(1, 5):
        page_answers()   # wake the tree first: a sleeping Sprite refuses a restore
        code, out, err = sprite_env("sprite", "restore", TREE, state["base_checkpoint"])
        if code != 0:
            print("restore try %d failed: %s" % (attempt, (out + err)[-300:].strip()))
        answered = False
        for _ in range(20):
            time.sleep(1)
            if page_answers():
                answered = True
                break
        # Back means both: the page answers again, and every file matches the clean copy.
        if answered and tree_hash() == state.get("base_hash"):
            return True, round(time.time() - start, 1), attempt
        print("restore try %d: the tree is %s" % (attempt, "not clean yet" if answered else "not answering yet"))
        time.sleep(3)
    return False, round(time.time() - start, 1), 4


def settled(state, secs):
    """The tree is proven clean again. A burst whose own rewind was cut off now says so on its card."""
    for e in state["events"]:
        if e.pop("rewinding", None):
            e["restored"], e["restore_s"], e["fingerprint"] = True, secs, state.get("base_hash")
    state.pop("chore", None)          # and nothing of a chore is on it


def make_base(state):
    """Checkpoint the clean tree, then prove the checkpoint by rewinding to it."""
    clean = tree_hash()
    cp = "base-" + str(int(time.time()))
    code, out, err = sprite_env("sprite", "checkpoint", TREE, cp)
    if code != 0 or not clean:
        print("could not checkpoint the tree:", (out + err)[-300:])
        return False
    time.sleep(5)
    state["base_checkpoint"], state["base_hash"] = cp, clean
    ok, secs, tries = rewind(state)
    if not ok:
        print("the new checkpoint does not bring back the clean tree")
        state["base_checkpoint"] = state["base_hash"] = None
        return False
    save_state(state)
    print("new clean checkpoint %s, proven by a rewind in %.1f s" % (cp, secs))
    return True


def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE, encoding="utf-8"))
    return {"round": 1, "hits": 0, "record": 0, "bursts": 0, "total_hits": 0,
            "base_checkpoint": None, "last_restore_s": None, "events": []}


def save_state(state):
    state["events"] = state["events"][-400:]
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, STATE)


def run_check(shot_name, sign=None):
    """Look at the live page in a real browser. `sign` is the words that must stay readable."""
    shot = os.path.join(SHOTS, shot_name)
    try:
        r = subprocess.run([sys.executable, os.path.join(HERE, "check.py"), TREE_URL, shot, sign or ""],
                           capture_output=True, text=True, timeout=75)
        return json.loads(r.stdout.strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {"ok": False, "failed": ["fast"], "reason": "the page froze", "metrics": {}}
    except Exception as e:
        return {"ok": False, "failed": ["loads"], "reason": "the check could not run", "metrics": {"error": str(e)[:200]}}


def keep_page(state, page_html=None):
    """Save the last page that survived, so the people who built it can keep it.

    Only the page itself is kept, as one file. It is later shown inside the same sandbox as the live page.
    Returns the name it is kept under, or "" when there is nothing to keep.
    """
    if not state.get("hits") or any(e.get("guest") for e in state["events"] if e["round"] == state["round"]):
        return ""              # nothing to keep, or the host wiped the guest book in this round: its page goes too
    try:
        if page_html is None:
            code, page_html = tree_exec("cat " + SITE + "/index.html")
            if code != 0:
                return ""
        if not page_html or len(page_html) > 600000:
            return ""
        os.makedirs(KEEPS, exist_ok=True)
        name = "r%03d" % state["round"]
        with open(os.path.join(KEEPS, name + ".html"), "w", encoding="utf-8") as f:
            f.write(page_html)
        kept = sorted((os.path.join(KEEPS, f) for f in os.listdir(KEEPS)), key=os.path.getmtime)
        for old in kept[:-60]:                 # the 60 newest pages are kept
            os.remove(old)
        return name
    except Exception as e:
        print("could not keep the page: %s" % repr(e)[:160])
        return ""


def forget_people():
    """The host wiped the guest book. Take the guests out of the hit list too.

    Names, wishes and cities leave every saved turn. Pages and photos from party turns are deleted,
    because a decoration may show a guest's name. Runs as a turn, so no running turn can write them back.
    """
    state = load_state()
    events = state["events"]
    # A party's round is any round a guest played in. The mark "guest" stays on a wiped turn, so a later
    # wipe, and a page kept later, still know that the round was a party's.
    party_rounds = {e["round"] for e in events if guest_turn(e)}
    known_rounds = {e["round"] for e in events}
    for e in events:
        if e.get("metrics"):
            e["metrics"] = public_metrics(e["metrics"])     # a party's sign may name a guest
        if e.get("player") and e["player"] != "A visitor":
            e["name"], e["guest"] = "a guest's wish", True
            for k in ("player", "wish", "city"):
                e.pop(k, None)
        if e["round"] in party_rounds:
            # Every photo and kept page of that round goes, whoever took the turn: a later hit by a visitor
            # or by the AI still shows the guests' decorations.
            e.pop("keep", None)
            if e.get("shot"):
                e["shot"], e["wiped"] = "", True
    for folder, pattern in ((SHOTS, r"r(\d+)-h\d+\.jpg"), (KEEPS, r"r(\d+)\.html")):
        for f in os.listdir(folder) if os.path.isdir(folder) else []:
            m = re.fullmatch(pattern, f)
            number = int(m.group(1)) if m else None
            # A file nobody can place goes too. So does the photo of a party's own sign.
            if number in party_rounds or (m and number not in known_rounds) or f == "dress.jpg":
                try:
                    os.remove(os.path.join(folder, f))
                except OSError:
                    pass
    if (party_round(state) or state.get("party") or state.get("stuck")) and state.get("base_checkpoint") and not party_is_on():
        # The guests' decorations, or the party's own sign, are still on the live page. The Christmas tree
        # comes back, and the old page is not kept.
        party = state.pop("party", None)
        if party:
            state["base_checkpoint"], state["base_hash"] = party["home_checkpoint"], party["home_hash"]
            state.pop("sign", None)
        back, secs, tries = rewind(state)
        state["stuck"] = not back
        if back:
            settled(state, secs)
        events.append({"t": now(), "kind": "note", "round": state["round"], "hit": state["hits"], "guest": True,
                       "name": "the guest book was wiped: a fresh page", "by": "the keeper", "ok": True,
                       "reason": "", "metrics": {}, "shot": ""})
        state["round"] += 1
        state["hits"] = 0
    state.pop("last_miss", None)
    save_state(state)
    try:
        open(os.path.join(DATA, "turn.log"), "w").close()      # the log names the decorations too
    except OSError:
        pass
    try:
        os.remove(owed_path())                # done: nothing is owed any more
    except OSError:
        pass
    print("the guests were taken out of the hit list")
    return 0


def owed_path():
    """Where the note "a wipe of the hit list is still owed" lives (found when used: the tests point DATA elsewhere)."""
    return os.path.join(DATA, "forget.owed")


def owe_forget():
    """Written down before the hit list forgets the guests. If that is cut off, the next turn while no party
    is on (or the web server, when it starts with no party on) does it again."""
    try:
        os.makedirs(DATA, exist_ok=True)
        with open(owed_path(), "w") as f:
            f.write(now())
    except OSError:
        pass


def forget_owed():
    return os.path.exists(owed_path())


def guest_turn(e):
    """A turn a party guest asked for, also after the host's wipe took the name off it."""
    return bool(e.get("guest") or (e.get("player") and e["player"] != "A visitor"))


def party_round(state):
    """True when a party guest played in the round that is on the Tree now."""
    return any(e["round"] == state["round"] and guest_turn(e) for e in state["events"])


def party_is_on():
    try:
        room = json.load(open(ROOM, encoding="utf-8"))
        return bool(room.get("open")) and time.time() < room["closes"]
    except Exception:
        return False


def reset_round(reason):
    """End the round early and hang a fresh piñata. Used when a party starts."""
    state = load_state()
    if not state.get("base_checkpoint") or (state["hits"] == 0 and not state.get("stuck") and not state.get("pending")):
        print("the tree is already clean")
        return 0
    kept = "" if state.get("stuck") or state.get("pending") else keep_page(state)
    back, secs, tries = rewind(state)
    state["stuck"] = not back
    state.pop("pending", None)          # a hit that was cut off is gone with the rest
    if back:
        settled(state, secs)
    state["events"].append({"t": now(), "kind": "note", "round": state["round"], "hit": state["hits"], "keep": kept,
                            "name": reason, "by": "the keeper", "ok": True, "reason": "", "metrics": {}, "shot": ""})
    state["round"] += 1
    state["hits"] = 0
    save_state(state)
    print("round ended (%s). %s in %.1f s." % (reason, "Rewound and proven clean" if back else "REWIND FAILED", secs))
    return 0 if back else 1


# Runs on the tree: writes the party's own words on the sign and its own picture in the middle.
DRESS = r'''import base64, json, re, sys
d = json.loads(base64.b64decode(sys.argv[1]))
p = "/home/sprite/tree/site/index.html"
s = open(p, encoding="utf-8").read()
s = re.sub(r'(<h1 id="sign">).*?(</h1>)', lambda m: m.group(1) + d["sign"] + m.group(2), s, count=1, flags=re.S)
s = re.sub(r'(<div id="tree"[^>]*>).*?(</div>)', lambda m: m.group(1) + d["emoji"] + m.group(2), s, count=1, flags=re.S)
open(p, "w", encoding="utf-8").write(s)
print("dressed")
'''


def write_sign(sign, emoji):
    """Put these words on the Tree's sign, and this picture under it. True when it was written."""
    script = base64.b64encode(DRESS.encode()).decode()
    words = base64.b64encode(json.dumps({"sign": html.escape(sign), "emoji": emoji}).encode()).decode()
    code, out = tree_exec("echo %s | base64 -d > /tmp/dress.py && python3 /tmp/dress.py %s" % (script, words))
    return code == 0 and "dressed" in out


def write_chore(cid):
    """Put the decorations of a finished chore on the page too. True when all of them went on."""
    import chore
    try:
        for d in (chore.record(cid) or {})["decos"]:
            chore.put_on(d["html"])
        return True
    except (KeyError, chore.HeldUp):
        return False


def undress(state, why="the party is over"):
    """The tree goes back to its own clean page and its own checkpoint."""
    party = state.get("party")
    if not party:
        return True
    kept = "" if state.get("stuck") else keep_page(state)      # the party's page, as it was when the party ended
    state["base_checkpoint"], state["base_hash"] = party["home_checkpoint"], party["home_hash"]
    back, secs, tries = rewind(state)
    state["stuck"] = not back
    if back:
        settled(state, secs)
    state.pop("party", None)
    state.pop("sign", None)
    state["events"].append({"t": now(), "kind": "note", "round": state["round"], "hit": state["hits"], "keep": kept,
                            "name": why + ": the Christmas tree is back", "by": "the keeper", "ok": True,
                            "reason": "", "metrics": {}, "shot": ""})
    state["round"] += 1
    state["hits"] = 0
    save_state(state)
    print("%s. The tree is %s in %.1f s." % (why, "back and proven clean" if back else "NOT BACK", secs))
    return back


def dress(sign, emoji, cid=None):
    """A party gets its own page: the host's words on the sign. That page becomes the party's clean start.
    With the name of a finished chore, its decorations are on it from the start."""
    state = load_state()
    if state.get("party"):
        undress(state, "a new party started")
    elif state["hits"] or state.get("stuck"):
        reset_round("round ended early: a party started")
        state = load_state()
    if state.get("stuck") or not state.get("base_checkpoint"):
        print("the tree is not clean, so it cannot be dressed")
        return 1
    home = (state["base_checkpoint"], state["base_hash"])
    dressed = write_sign(sign, emoji) and (not cid or write_chore(cid))
    # The new sign must pass the same check as any turn. A sign the check cannot read would burst every hit.
    os.makedirs(SHOTS, exist_ok=True)
    seen = run_check("dress.jpg", sign) if dressed else {"ok": False, "reason": "the page could not be changed"}
    try:
        os.remove(os.path.join(SHOTS, "dress.jpg"))      # nobody is shown this photo, so it is not kept
    except OSError:
        pass
    if not seen["ok"] or not make_base(state):
        print("could not dress the tree (%s)" % (seen.get("reason") or "its checkpoint could not be proven"))
        state["base_checkpoint"], state["base_hash"] = home
        state["stuck"] = not rewind(state)[0]
        save_state(state)
        return 1
    state["party"] = {"sign": sign, "emoji": emoji, "home_checkpoint": home[0], "home_hash": home[1]}
    state["sign"] = sign
    save_state(state)
    print("the page now has the party's own sign (%d characters) and %s" % (len(sign), emoji))
    return 0


def new_base(path, why):
    """Give the Tree a new clean page, such as a new look, and make it the start of every round.

    The new page must pass the same check as any decoration, and its checkpoint must be proven
    by a rewind. If either fails, the old page and the old checkpoint come back.
    """
    state = load_state()
    if party_is_on() or state.get("party"):
        print("a party is on: the clean page cannot be changed now")
        return 1
    if not state.get("base_checkpoint") or state.get("stuck"):
        print("the tree is not clean, so its page cannot be changed")
        return 1
    old = (state["base_checkpoint"], state["base_hash"])
    if not rewind(state)[0]:                 # start from the old clean page, so nothing from a round is kept
        state["stuck"] = True
        save_state(state)
        print("the tree could not be rewound, so nothing was changed")
        return 1
    page = base64.b64encode(open(path, "rb").read()).decode()
    code, out = tree_exec("echo %s | base64 -d > %s/index.html && echo written" % (page, SITE))
    result = run_check("newbase.jpg") if code == 0 and "written" in out else {"ok": False, "reason": "the page could not be written"}
    if not result["ok"] or not make_base(state):
        print("the new page was not accepted (%s). The old page is coming back." % (result.get("reason") or "its checkpoint could not be proven"))
        state["base_checkpoint"], state["base_hash"] = old
        state["stuck"] = not rewind(state)[0]
        save_state(state)
        return 1
    state["events"].append({"t": now(), "kind": "note", "round": state["round"], "hit": state["hits"],
                            "name": why, "by": "the keeper", "ok": True, "reason": "", "metrics": {}, "shot": ""})
    state["round"] += 1
    state["hits"] = 0
    save_state(state)
    print("the tree has a new clean page: %s" % why)
    return 0


def put_back(page_html, stamp):
    """Undo a hit that could not be checked: the page as it was before it, and no scraps of it in the attic.
    True only when the page is proven to be as it was."""
    # The copy made on the Tree just before this hit (a long page would not fit in one command). cmp proves the
    # page is that copy again; when the Keeper read the page before the hit, it checks against that too.
    before = BEFORE % stamp
    code, out = tree_exec("cp {b} {site}/index.html && rm -f {attic}/{s}-*.txt && cmp -s {b} {site}/index.html && echo put"
                          .format(b=before, site=SITE, attic=ATTIC, s=stamp))
    back = code == 0 and out.strip().endswith("put")
    if back and page_html:
        again, after = tree_exec("cat " + SITE + "/index.html")
        back = again == 0 and after == page_html
    if back:
        try:
            os.remove(os.path.join(SHOTS, stamp + ".jpg"))      # no turn is written down, so its photo goes too
        except OSError:
            pass
    return back


def no_contest(state, page_html, stamp, why="the page could not be checked"):
    """A hit that could not be checked, and not even put back (or a Tree whose page stopped answering). Nobody
    wins on that either: the round ends here, with no winner, and the whole Tree goes back to its start."""
    if state["hits"]:
        kept = keep_page(state, page_html) if page_html else ""
        state["events"].append({"t": now(), "kind": "note", "round": state["round"], "hit": state["hits"], "keep": kept,
                                "name": why, "by": "the keeper", "ok": True, "reason": "", "metrics": {}, "shot": ""})
        state["round"] += 1
        state["hits"] = 0
    state["last_miss"] = {"t": now(), "why": why}
    state["stuck"] = True          # if this turn is cut off now, the next one rewinds first
    state.pop("pending", None)
    state.pop("unanswered", None)
    save_state(state)
    if stamp:
        try:
            os.remove(os.path.join(SHOTS, stamp + ".jpg"))
        except OSError:
            pass
    back, secs, tries = rewind(state)       # a restore also starts the Tree's own services again
    state["stuck"] = not back
    if back:
        state["last_restore_s"] = secs
        settled(state, secs)
    save_state(state)
    print("NO CONTEST: %s, so this hit does not count. Nobody won: the Tree went back to the start of the round "
          "(%s in %.1f s)." % (why, "proven clean" if back else "REWIND FAILED", secs))


def still_asleep(state):
    """The Tree's page did not answer again. True once that has gone on too long (3 turns in a row, or 10
    minutes): then it is not just waking up, and the whole Tree is put back, which starts its services again."""
    u = state.setdefault("unanswered", {"since": time.time(), "n": 0})
    u["n"] += 1
    return u["n"] >= 3 or time.time() - u["since"] > 600


def visitor_decoration(state, page_html, wish, player):
    """A stranger's hit: the AI writes one of the house ideas when it can, else the house."""
    if decorators.visitor_ready() and decorators.take_visitor():
        deco = decorators.next_decoration(state, page_html, wish, None, player)
        if not deco.get("fallback"):
            return deco
        why = deco["fallback"]
    elif decorators.visitor_left() <= 0:
        why = "visitors have used today's share of the AI"
    elif decorators.allowance_out():
        why = "the AI's allowance is used up"
    else:
        why = decorators.available()[1] or "the AI was not asked"
    deco = housekit.wish_decoration(wish, state, player, bolder=2)
    deco["fallback"] = why
    return deco


def turn(wish=None, player=None, city=None, visitor=False, test=False):
    """One turn. With a wish it is a party turn; without one the AI plays alone.

    A visitor's turn is a hit from the public page: one of the house's own ideas. The AI writes
    it when it can be reached and the visitor's daily share is left. Else the house builds it.
    A visitor never types free words, and never asks the memory.
    `test`: the Keeper's own test asked for it. The score says so, and so does the public page.
    """
    os.makedirs(SHOTS, exist_ok=True)
    alone = wish is None or visitor          # nobody in a party room asked for this turn
    # While a test has the guest book set aside, its guests are made up. Asked now: at the end that test may be over.
    test = test or not alone and guests.testing()
    if alone and party_is_on():
        print("a party is on: the AI does not play alone right now, and visitors wait")
        return 0
    state = load_state()
    if alone and state.get("party"):
        undress(state)          # a party ended without saying goodbye: put the Christmas tree back first
        state = load_state()
    if alone and state.get("hits") and party_round(state):
        reset_round("the party is over")      # nobody else adds to a party's page: its round ends with the party
        state = load_state()

    # A round starts from a checkpoint of the clean tree.
    if not state.get("base_checkpoint") or not state.get("base_hash"):
        if not make_base(state):
            return 1

    # If the last rewind did not work, nothing else happens until one does.
    if state.get("stuck"):
        ok, secs, tries = rewind(state)
        if not ok:
            print("STUCK: the tree could not be rewound. No turn played.")
            return 1
        state["stuck"] = False
        state.pop("pending", None)
        settled(state, secs)
        save_state(state)
        print("the tree is clean again after %.1f s" % secs)

    # A hit that was cut off before it was written down is still on the page, unchecked: put it back first.
    if state.get("pending"):
        stamp = state["pending"]
        if put_back(None, stamp):
            state.pop("pending", None)
            save_state(state)
            print("a hit that was cut off (%s) was put back" % stamp)
        else:
            no_contest(state, None, stamp, "a hit was cut off before it could be checked")
            if state.get("stuck"):
                return 1

    # Ask the memory first: the closest things ever tried, and what they did to the tree.
    # For a wish, close to the wish. Alone, close to what is on the tree now.
    on_tree = [e["name"] for e in state["events"]
               if e["round"] == state["round"] and e["ok"] and e.get("kind") != "note"]
    # Alone, only the AI reads it: when the house builds this turn, nothing is asked.
    ask = not visitor and (wish or decorators.may_ask())
    past = memory.recall(wish or " ".join(on_tree[-3:]) or "christmas tree decoration") if ask else []

    page_code, page_html = tree_exec("cat " + SITE + "/index.html")
    code = page_code
    try:
        if visitor:
            deco = visitor_decoration(state, page_html if code == 0 else "", wish, player)
        else:
            deco = decorators.next_decoration(state, page_html if code == 0 else "", wish, past, player)
    except Exception as e:
        # Nothing could be built at all. That is a miss, not a burst.
        state["last_miss"] = {"t": now(), "why": str(e)[:200]}
        save_state(state)
        print("MISS: no decoration this turn (%s)" % str(e)[:200])
        return 0

    # A Tree that is still waking up would fail the check for that alone. Its page must answer first.
    if not wake_tree():
        if still_asleep(state):
            no_contest(state, None, None, "the Tree's page stopped answering")
            return 0
        state["last_miss"] = {"t": now(), "why": "the Tree is waking up"}
        save_state(state)
        print("WAKING: the Tree's page does not answer yet. No turn played.")
        return 0
    state.pop("unanswered", None)

    # Add the decoration to the live page. Once it is on, the hit leaves its scraps in the attic (no words of
    # anyone's in them: only the round and hit numbers).
    payload = base64.b64encode(json.dumps(deco).encode()).decode()
    stamp = "r%03d-h%03d" % (state["round"], state["hits"] + 1)
    scraps = " && mkdir -p %s && for i in $(seq 1 %d); do echo 'a scrap of wrapping paper' > %s/r%03d-h%03d-$i.txt; done" % (
        ATTIC, SCRAPS * (state["hits"] + 1), ATTIC, state["round"], state["hits"] + 1)
    state["pending"] = stamp          # if this turn is cut off before the hit is written down, the next one puts it back
    save_state(state)
    code, applied = tree_exec(("cp %s/index.html %s && " % (SITE, BEFORE % stamp)) +
                              "echo %s | base64 -d > /tmp/deco.json && python3 /home/sprite/tree/tools/apply.py /tmp/deco.json" % payload + scraps)
    if code != 0:
        # The decoration may never have reached the page. If the page is proven unchanged, it is a miss, not a hit.
        again, after = tree_exec("cat " + SITE + "/index.html")
        if page_code == 0 and again == 0 and after == page_html:
            state["last_miss"] = {"t": now(), "why": "the decoration could not be added to the page"}
            state.pop("pending", None)
            save_state(state)
            print("MISS: the decoration was not added (%s)" % applied[-200:].strip())
            return 0

    result = run_check(stamp + ".jpg", state.get("sign"))
    if undecided(result):
        # Maybe the page was only slow to wake. Once the Tree answers, look once more: a page that still
        # does not load or freezes was broken by the decoration, and that is a real burst.
        print("the check could not decide (%s): looking again" % result.get("reason"))
        answers = wake_tree()
        if answers:
            result = run_check(stamp + ".jpg", state.get("sign"))
        m = result.get("metrics") or {}
        status, err = m.get("status"), str(m.get("load_error") or "")
        # A refused or reset connection is the Tree's own server: a decoration only writes the page. (A page
        # that takes too long, or leaves by itself, is the decoration's doing: that still bursts.)
        cut = status == 0 and "net::ERR_" in err and not any(x in err for x in ("ERR_ABORTED", "ERR_FAILED")) \
            and not m.get("refused")
        if not answers or result.get("reason") == "the check could not run" or (undecided(result) and (status in (502, 503, 504) or cut)):
            # Still no real look at the page. Nobody wins or loses on that: the page goes back as it was.
            if put_back(page_html if page_code == 0 else None, stamp):
                state["last_miss"] = {"t": now(), "why": "the page could not be checked"}
                state.pop("pending", None)
                if not answers:
                    still_asleep(state)          # counted: the next turn that finds it still asleep may rewind
                save_state(state)
                print("WAKING: the page could not be checked, so this hit does not count. The page is as it was.")
                return 0
            no_contest(state, page_html if page_code == 0 else None, stamp)
            return 0
    event = {"t": now(), "round": state["round"], "hit": state["hits"] + 1, "name": deco["name"],
             "by": deco.get("by", ""), "ok": result["ok"], "reason": result.get("reason", ""),
             "metrics": public_metrics(result.get("metrics")), "shot": stamp + ".jpg"}

    if deco.get("ai"):
        event["ai"] = deco["ai"]
    if deco.get("fallback"):
        event["fallback"] = deco["fallback"]       # why the house built this one, not the AI
    if player:
        event["player"], event["wish"] = player, wish
        if test:
            event["test"] = True
    if city:
        event["city"] = city
    # What the memory knew before this turn, kept with the result so anyone can see if it was right.
    seen = None if visitor else memory.odds(found=past) if wish else memory.odds(deco["name"])
    if seen:
        event["memory"] = seen

    # The log (data/turn.log) never names a guest's wish: it is kept apart from the guest book.
    said = "a guest's wish" if player and not visitor else deco["name"]
    if result["ok"]:
        state["hits"] += 1
        state["total_hits"] += 1
        state["record"] = max(state["record"], state["hits"])
        print("HIT %d of round %d: %s (by %s)" % (state["hits"], state["round"], said, deco.get("by", "?")))
    else:
        # The piñata bursts. The page as it was before this hit is the last one that survived: keep it.
        event["keep"] = keep_page(state, page_html if page_code == 0 else "")
        # Write the burst down first. If this turn is cut off during the rewind, the burst still counts,
        # and the next turn knows the tree is not clean yet.
        burst_round, survived = state["round"], state["hits"]
        event["survived"], event["restored"], event["rewinding"] = survived, False, True
        state["events"].append(event)
        state.pop("pending", None)        # written down: the rewind below takes the hit away
        state["bursts"] += 1
        state["round"] += 1
        state["hits"] = 0
        state["stuck"] = True
        save_state(state)
        # How many files the party left outside the page, which the rewind is about to take away. A quick
        # look: a Tree too broken to answer in seconds is not waited for.
        mess = attic_count(timeout_ms=8000)
        if mess:
            event["undid"] = mess
        # The screens show the rewind while it runs: which checkpoint, and since when.
        event["checkpoint"], event["rewind_from"] = state["base_checkpoint"], round(time.time(), 1)
        save_state(state)
        # Then rewind the whole tree to the start of the round.
        back, secs, tries = rewind(state)
        event.pop("rewinding", None)
        event["restore_s"] = secs
        event["restored"] = back
        event["restore_tries"] = tries
        if back:
            event["fingerprint"] = state["base_hash"]     # the Tree's files, proven equal to the clean copy's
            state["last_restore_s"] = event["restore_s"]
        state["stuck"] = not back
        save_state(state)          # the screens wait for this to show the clean page: say it before the memory is asked
        print("BURST in round %d after %d hits: %s (%s). %s in %.1f s."
              % (burst_round, survived, said, result.get("reason"),
                 "Rewound and proven clean" if back else "REWIND FAILED", event["restore_s"]))

    if result["ok"]:
        state["events"].append(event)
        state.pop("pending", None)
        save_state(state)                 # the hit is written down before the memory is asked (it can be slow)
    if not visitor:
        state["remembered"] = state.get("remembered", 0) + memory.remember([event])
    save_state(state)
    return 0


def chore_cut_off():
    """This process holds the lock, so no chore is being done now. If the score says one is, it was cut off and
    left its work on the Tree: the Tree counts as not clean, and is rewound before anything else."""
    state = load_state()
    if state.get("chore") and not state.get("stuck"):          # its name stays until the Tree is clean: chore.private()
        state["stuck"] = True
        save_state(state)


HELD = []          # the lock this process holds, while it runs its turn


def take_lock():
    """One turn at a time. True when this process now holds the lock, for its whole turn.

    On the Keeper it is a real file lock: the system lets go of it when the turn ends, however it ends, so
    a killed turn never leaves it behind, and two turns can never both get it. The file is never deleted.
    Elsewhere (a test on another computer) a file with this process's number stands in for it."""
    if fcntl is None:
        if locked():
            return False
        with open(LOCK, "w") as f:
            f.write(str(os.getpid()))
        HELD.append(None)
        return True
    f = open(LOCK, "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return False
    f.seek(0)
    f.truncate()
    f.write(str(os.getpid()))
    f.flush()
    HELD.append(f)
    return True


def let_go():
    while HELD:
        f = HELD.pop()
        if f is None:
            try:
                os.remove(LOCK)
            except OSError:
                pass
        else:
            f.close()                 # closing it lets the next turn in


def locked():
    """True while another turn is running. A lock left behind by a turn that was killed does not count."""
    if fcntl is not None:
        if not os.path.exists(LOCK):
            return False
        try:
            with open(LOCK, "a") as f:
                try:
                    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)      # free: let go at once
                    return False
                except OSError:
                    return True
        except OSError:
            return True
    try:
        if time.time() - os.path.getmtime(LOCK) >= 600:
            return False
        pid = int(open(LOCK).read().strip() or 0)
    except (OSError, ValueError):
        return os.path.exists(LOCK)
    if pid <= 0 or os.name != "posix":
        return True
    try:
        os.kill(pid, 0)               # asks only whether that turn is still alive
    except ProcessLookupError:
        return False
    except OSError:
        pass
    return True


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--wish")
    ap.add_argument("--player")
    ap.add_argument("--city")
    ap.add_argument("--visitor", metavar="IDEA", help="a hit from the public page: one of the house's own ideas")
    ap.add_argument("--test", action="store_true", help="with --visitor: this hit comes from one of our own tests")
    ap.add_argument("--reset", metavar="REASON")
    ap.add_argument("--dress", metavar="SIGN")
    ap.add_argument("--emoji", default="\U0001F384")
    ap.add_argument("--with-chore", metavar="ID", help="with --dress: start from the page of this finished chore")
    ap.add_argument("--undress", action="store_true")
    ap.add_argument("--chore", choices=["host", "visitor"], help="work on the chore the host, or a visitor, gave")
    ap.add_argument("--forget", action="store_true", help="take the guests out of the hit list (the host's wipe)")
    ap.add_argument("--newbase", metavar="PAGE", help="a new clean page for the Tree, from this file")
    ap.add_argument("--why", default="the page got a new look")
    args = ap.parse_args()

    os.makedirs(DATA, exist_ok=True)
    # One turn at a time. A party turn waits for a turn that is already running; the AI alone just skips.
    waited = 0
    if args.visitor and args.visitor not in housekit.IDEAS:
        print("that is not one of the house's ideas")
        sys.exit(2)
    lone = not (args.wish or args.visitor or args.reset or args.dress or args.undress or args.newbase or args.forget or args.chore)
    got = take_lock()
    while not got and not lone and waited < 240:
        time.sleep(2)
        waited += 2
        got = take_lock()
    if not got:
        print("another turn is running")
        sys.exit(0 if lone else 1)       # only the AI playing alone may skip its turn quietly
    try:
        chore_cut_off()
        if not (args.wish or args.forget) and forget_owed() and not party_is_on():
            # A wipe of the hit list that was cut off is finished first: by any turn while no party is on. The
            # turns that open a room run before it opens, so a new party never starts with a wipe still owed.
            forget_people()
        if args.reset:
            sys.exit(reset_round(args.reset))
        if args.dress:
            sys.exit(dress(args.dress, args.emoji, args.with_chore))
        if args.undress:
            sys.exit(0 if undress(load_state()) else 1)
        if args.forget:
            sys.exit(forget_people())
        if args.newbase:
            sys.exit(new_base(args.newbase, args.why))
        if args.visitor:
            sys.exit(turn(args.visitor, "A visitor", visitor=True, test=args.test))
        if args.chore or lone:
            import chore                  # only now: it reads this same file again as a module
            if args.chore or (chore.due() and not party_is_on()):
                sys.exit(chore.work(args.chore or "host"))      # a chore that was left, or is due, comes before playing alone
        sys.exit(turn(args.wish, args.player, args.city))
    finally:
        let_go()
