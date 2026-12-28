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
import subprocess
import sys
import time
import urllib.request

import decorators
import memory

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
SHOTS = os.path.join(DATA, "shots")
STATE = os.path.join(DATA, "state.json")
LOCK = os.path.join(DATA, "turn.lock")
ROOM = os.path.join(DATA, "room.json")

TREE = "burst-tree"
TREE_URL = os.environ.get("BURST_TREE_URL", "http://http--burst-tree.sprite.internal/")
SITE = "/home/sprite/tree/site"


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sprite_env(*args, timeout=180, tries=6):
    """Run sprite-env. Right after a rewind the tree is busy for a few seconds, so try again."""
    for attempt in range(tries):
        r = subprocess.run(["sprite-env", *args], capture_output=True, text=True, timeout=timeout)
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


def page_answers():
    try:
        with urllib.request.urlopen(TREE_URL, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def tree_hash():
    """A fingerprint of every file in the tree's site folder."""
    code, out = tree_exec("cd %s && find . -type f | sort | xargs sha256sum | sha256sum | cut -c1-16" % SITE)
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
    back, secs, tries = rewind(state)
    state["stuck"] = not back
    state["events"].append({"t": now(), "kind": "note", "round": state["round"], "hit": state["hits"],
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
    state["base_checkpoint"], state["base_hash"] = party["home_checkpoint"], party["home_hash"]
    back, secs, tries = rewind(state)
    state["stuck"] = not back
    state.pop("party", None)
    state.pop("sign", None)
    state["events"].append({"t": now(), "kind": "note", "round": state["round"], "hit": state["hits"],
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
    if code != 0 or "dressed" not in out or not make_base(state):
        print("could not dress the tree:", out[-200:])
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


def turn(wish=None, player=None, city=None):
    """One turn. With a wish it is a party turn; without one the AI plays alone."""
    os.makedirs(SHOTS, exist_ok=True)
    if wish is None and party_is_on():
        print("a party is on: the AI does not play alone right now")
        return 0
    state = load_state()
    if wish is None and state.get("party"):
        undress(state)          # a party ended without saying goodbye: put the Christmas tree back first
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
        save_state(state)
        print("the tree is clean again after %.1f s" % secs)

    # Ask the memory first: the closest things ever tried, and what they did to the tree.
    # For a wish, close to the wish. Alone, close to what is on the tree now.
    on_tree = [e["name"] for e in state["events"]
               if e["round"] == state["round"] and e["ok"] and e.get("kind") != "note"]
    past = memory.recall(wish or " ".join(on_tree[-3:]) or "christmas tree decoration")

    code, page_html = tree_exec("cat " + SITE + "/index.html")
    try:
        deco = decorators.next_decoration(state, page_html if code == 0 else "", wish, past, player)
    except Exception as e:
        # Nothing could be built at all. That is a miss, not a burst.
        state["last_miss"] = {"t": now(), "why": str(e)[:200]}
        save_state(state)
        print("MISS: no decoration this turn (%s)" % str(e)[:200])
        return 0

    # Add the decoration to the live page.
    payload = base64.b64encode(json.dumps(deco).encode()).decode()
    code, applied = tree_exec("echo %s | base64 -d > /tmp/deco.json && python3 /home/sprite/tree/tools/apply.py /tmp/deco.json" % payload)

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
    seen = memory.odds(found=past) if wish else memory.odds(deco["name"])
    if seen:
        event["memory"] = seen

    if result["ok"]:
        state["hits"] += 1
        state["total_hits"] += 1
        state["record"] = max(state["record"], state["hits"])
        print("HIT %d of round %d: %s (by %s)" % (state["hits"], state["round"], deco["name"], deco.get("by", "?")))
    else:
        # The piñata bursts. Rewind the whole tree to the start of the round.
        back, secs, tries = rewind(state)
        event["restore_s"] = secs
        event["restored"] = back
        event["restore_tries"] = tries
        state["stuck"] = not back
        event["survived"] = state["hits"]
        state["last_restore_s"] = event["restore_s"]
        state["bursts"] += 1
        print("BURST in round %d after %d hits: %s (%s). %s in %.1f s."
              % (state["round"], state["hits"], deco["name"], result.get("reason"),
                 "Rewound and proven clean" if back else "REWIND FAILED", event["restore_s"]))
        state["round"] += 1
        state["hits"] = 0

    state["events"].append(event)
    state["remembered"] = state.get("remembered", 0) + memory.remember([event])
    save_state(state)
    return 0


def locked():
    return os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < 600


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--wish")
    ap.add_argument("--player")
    ap.add_argument("--city")
    ap.add_argument("--reset", metavar="REASON")
    ap.add_argument("--dress", metavar="SIGN")
    ap.add_argument("--emoji", default="\U0001F384")
    ap.add_argument("--undress", action="store_true")
    ap.add_argument("--newbase", metavar="PAGE", help="a new clean page for the Tree, from this file")
    ap.add_argument("--why", default="the page got a new look")
    args = ap.parse_args()

    os.makedirs(DATA, exist_ok=True)
    # One turn at a time. A party turn waits for a turn that is already running; the AI alone just skips.
    waited = 0
    while locked() and (args.wish or args.reset or args.dress or args.undress or args.newbase) and waited < 240:
        time.sleep(2)
        waited += 2
    if locked():
        print("another turn is running")
        sys.exit(0 if not args.wish else 1)
    open(LOCK, "w").write(str(os.getpid()))
    try:
        if args.reset:
            sys.exit(reset_round(args.reset))
        if args.dress:
            sys.exit(dress(args.dress, args.emoji))
        if args.undress:
            sys.exit(0 if undress(load_state()) else 1)
        if args.newbase:
            sys.exit(new_base(args.newbase, args.why))
        sys.exit(turn(args.wish, args.player, args.city))
    finally:
        os.remove(LOCK)
