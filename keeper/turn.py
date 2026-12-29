#!/usr/bin/env python3
"""One turn of Burst. Runs ON THE KEEPER.

  1. Get the next decoration.
  2. Add it to the live page on the tree.
  3. Run the check.
  4. Pass: the hit counts. Fail: the piñata bursts and the tree is rewound.

The keeper holds no Fly token. It drives the tree with `sprite-env sprite ...`,
which works because of three grants: sprite.exec, sprite.checkpoint, sprite.restore.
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
import housekit
import memory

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
        for _ in range(20):
            time.sleep(1)
            if page_answers():
                break
        if tree_hash() == state.get("base_hash"):
            return True, round(time.time() - start, 1), attempt
        print("restore try %d: the tree is not clean yet" % attempt)
        time.sleep(3)
    return False, round(time.time() - start, 1), 4


def settled(state, secs):
    """The tree is proven clean again. A burst whose own rewind was cut off now says so on its card."""
    for e in state["events"]:
        if e.pop("rewinding", None):
            e["restored"], e["restore_s"], e["fingerprint"] = True, secs, state.get("base_hash")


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
    if (party_round(state) or state.get("party")) and state.get("base_checkpoint") and not party_is_on():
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
    print("the guests were taken out of the hit list")
    return 0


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
    if not state.get("base_checkpoint") or (state["hits"] == 0 and not state.get("stuck")):
        print("the tree is already clean")
        return 0
    kept = "" if state.get("stuck") else keep_page(state)
    back, secs, tries = rewind(state)
    state["stuck"] = not back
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


def dress(sign, emoji):
    """A party gets its own page: the host's words on the sign. That page becomes the party's clean start."""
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
    script = base64.b64encode(DRESS.encode()).decode()
    words = base64.b64encode(json.dumps({"sign": html.escape(sign), "emoji": emoji}).encode()).decode()
    code, out = tree_exec("echo %s | base64 -d > /tmp/dress.py && python3 /tmp/dress.py %s" % (script, words))
    dressed = code == 0 and "dressed" in out
    # The new sign must pass the same check as any turn. A sign the check cannot read would burst every hit.
    os.makedirs(SHOTS, exist_ok=True)
    seen = run_check("dress.jpg", sign) if dressed else {"ok": False, "reason": "the page could not be changed"}
    try:
        os.remove(os.path.join(SHOTS, "dress.jpg"))      # nobody is shown this photo, so it is not kept
    except OSError:
        pass
    if not seen["ok"] or not make_base(state):
        print("could not dress the tree (%s): %s" % (seen.get("reason") or "its checkpoint could not be proven", out[-200:]))
        state["base_checkpoint"], state["base_hash"] = home
        state["stuck"] = not rewind(state)[0]
        save_state(state)
        return 1
    state["party"] = {"sign": sign, "emoji": emoji, "home_checkpoint": home[0], "home_hash": home[1]}
    state["sign"] = sign
    save_state(state)
    print("the page now says: %s %s" % (sign, emoji))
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


def turn(wish=None, player=None, city=None, visitor=False):
    """One turn. With a wish it is a party turn; without one the AI plays alone.

    A visitor's turn is a hit from the public page: one of the house's own ideas, always built
    by the house. It never asks the AI or the memory, so a stranger cannot spend anything.
    """
    os.makedirs(SHOTS, exist_ok=True)
    alone = wish is None or visitor          # nobody in a party room asked for this turn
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
        settled(state, secs)
        save_state(state)
        print("the tree is clean again after %.1f s" % secs)

    # Ask the memory first: the closest things ever tried, and what they did to the tree.
    # For a wish, close to the wish. Alone, close to what is on the tree now.
    on_tree = [e["name"] for e in state["events"]
               if e["round"] == state["round"] and e["ok"] and e.get("kind") != "note"]
    past = [] if visitor else memory.recall(wish or " ".join(on_tree[-3:]) or "christmas tree decoration")

    page_code, page_html = tree_exec("cat " + SITE + "/index.html")
    code = page_code
    try:
        if visitor:
            deco = housekit.wish_decoration(wish, state, player, bolder=2)
            deco["fallback"] = "a visitor's hit is always built by the house"
        else:
            deco = decorators.next_decoration(state, page_html if code == 0 else "", wish, past, player)
    except Exception as e:
        # Nothing could be built at all. That is a miss, not a burst.
        state["last_miss"] = {"t": now(), "why": str(e)[:200]}
        save_state(state)
        print("MISS: no decoration this turn (%s)" % str(e)[:200])
        return 0

    # Add the decoration to the live page. Once it is on, the hit leaves its scraps in the attic (no words of
    # anyone's in them: only the round and hit numbers).
    payload = base64.b64encode(json.dumps(deco).encode()).decode()
    scraps = " && mkdir -p %s && for i in $(seq 1 %d); do echo 'a scrap of wrapping paper' > %s/r%03d-h%03d-$i.txt; done" % (
        ATTIC, SCRAPS * (state["hits"] + 1), ATTIC, state["round"], state["hits"] + 1)
    code, applied = tree_exec("echo %s | base64 -d > /tmp/deco.json && python3 /home/sprite/tree/tools/apply.py /tmp/deco.json" % payload + scraps)
    if code != 0:
        # The decoration may never have reached the page. If the page is proven unchanged, it is a miss, not a hit.
        again, after = tree_exec("cat " + SITE + "/index.html")
        if page_code == 0 and again == 0 and after == page_html:
            state["last_miss"] = {"t": now(), "why": "the decoration could not be added to the page"}
            save_state(state)
            print("MISS: the decoration was not added (%s)" % applied[-200:].strip())
            return 0

    stamp = "r%03d-h%03d" % (state["round"], state["hits"] + 1)
    result = run_check(stamp + ".jpg", state.get("sign"))
    event = {"t": now(), "round": state["round"], "hit": state["hits"] + 1, "name": deco["name"],
             "by": deco.get("by", ""), "ok": result["ok"], "reason": result.get("reason", ""),
             "metrics": result.get("metrics", {}), "shot": stamp + ".jpg"}

    if deco.get("ai"):
        event["ai"] = deco["ai"]
    if deco.get("fallback"):
        event["fallback"] = deco["fallback"]       # why the house built this one, not the AI
    if player:
        event["player"], event["wish"] = player, wish
    if city:
        event["city"] = city
    # What the memory knew before this turn, kept with the result so anyone can see if it was right.
    seen = None if visitor else memory.odds(found=past) if wish else memory.odds(deco["name"])
    if seen:
        event["memory"] = seen

    if result["ok"]:
        state["hits"] += 1
        state["total_hits"] += 1
        state["record"] = max(state["record"], state["hits"])
        print("HIT %d of round %d: %s (by %s)" % (state["hits"], state["round"], deco["name"], deco.get("by", "?")))
    else:
        # The piñata bursts. The page as it was before this hit is the last one that survived: keep it.
        event["keep"] = keep_page(state, page_html if page_code == 0 else "")
        # Write the burst down first. If this turn is cut off during the rewind, the burst still counts,
        # and the next turn knows the tree is not clean yet.
        burst_round, survived = state["round"], state["hits"]
        event["survived"], event["restored"], event["rewinding"] = survived, False, True
        state["events"].append(event)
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
        state["stuck"] = not back
        state["last_restore_s"] = event["restore_s"]
        save_state(state)          # the screens wait for this to show the clean page: say it before the memory is asked
        print("BURST in round %d after %d hits: %s (%s). %s in %.1f s."
              % (burst_round, survived, deco["name"], result.get("reason"),
                 "Rewound and proven clean" if back else "REWIND FAILED", event["restore_s"]))

    if result["ok"]:
        state["events"].append(event)
    if not visitor:
        state["remembered"] = state.get("remembered", 0) + memory.remember([event])
    save_state(state)
    return 0


def locked():
    """True while another turn is running. A lock left behind by a turn that was killed does not count."""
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
    ap.add_argument("--reset", metavar="REASON")
    ap.add_argument("--dress", metavar="SIGN")
    ap.add_argument("--emoji", default="\U0001F384")
    ap.add_argument("--undress", action="store_true")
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
    lone = not (args.wish or args.visitor or args.reset or args.dress or args.undress or args.newbase or args.forget)
    while locked() and not lone and waited < 240:
        time.sleep(2)
        waited += 2
    if locked():
        print("another turn is running")
        sys.exit(0 if lone else 1)       # only the AI playing alone may skip its turn quietly
    open(LOCK, "w").write(str(os.getpid()))
    try:
        if args.reset:
            sys.exit(reset_round(args.reset))
        if args.dress:
            sys.exit(dress(args.dress, args.emoji))
        if args.undress:
            sys.exit(0 if undress(load_state()) else 1)
        if args.forget:
            sys.exit(forget_people())
        if args.newbase:
            sys.exit(new_base(args.newbase, args.why))
        if args.visitor:
            sys.exit(turn(args.visitor, "A visitor", visitor=True))
        sys.exit(turn(args.wish, args.player, args.city))
    finally:
        try:
            os.remove(LOCK)
        except OSError:
            pass
