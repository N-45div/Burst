#!/usr/bin/env python3
"""The piñata's memory. Runs ON THE KEEPER.

Every decoration ever tried goes into one Pinecone index, with what happened to the tree.
Before a new one is built, the Keeper asks: have we seen things like this, and did they burst?

The search is a hybrid one: by the words themselves and by their meaning, fused by Pinecone.
Pinecone also makes the embeddings, so this file never handles a vector.

Pinecone is reached through the Sprites connector, so no key is on this Sprite.
With no Pinecone connection, everything here quietly does nothing. The game never waits on its memory.

Party guests' turns are left out of that shelf. They go on a second shelf, "people": who came to a
party and what they brought. That one does keep first names, on purpose, so the host can ask
"who brought the train?" (see guests.py), and the host's wipe button empties it. Test guests get a
shelf of their own, "people-test", emptied when the test ends.

Usage: python3 memory.py status | setup | backfill | rebuild | ask "falling snow" | who "something cold"
"""
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.request

try:
    import fcntl                     # on the Keeper: the list of owed wipes is locked across processes too
except ImportError:
    fcntl = None

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "data", "state.json")
GATEWAY_LIST = "http://sprite.internal/v1/gateway/list?provider=pinecone"
INDEX = os.environ.get("BURST_MEMORY_INDEX", "burst-memory")
SPACE = "tree"                      # the namespace inside the index
API_VERSION = "2026-10"             # the first version with search fusion
CLOSEST = 6                         # how many past decorations one question looks at
FIELDS = ["text", "name", "wish", "outcome", "reason", "by", "round", "hit"]
PEOPLE = "people"                   # the namespace for who came and what they brought
TEST_PEOPLE = "people-test"         # the same for test guests, wiped when a test ends
MOMENT_FIELDS = ["text", "who", "relation", "city", "party", "day", "wish", "built", "held"]
WIPES = os.path.join(HERE, "data", "memory-wipes.json")   # wipes Pinecone has not done yet
RETRY_SECS = 60                     # after a slow failed wipe, the next try waits this long
SLOW_SECS = 3                       # a failed wipe that took this long counts as slow
WIPE_LOCK = threading.Lock()
quiet_until = {}                    # shelf -> no new wipe before this time, in this process (after a slow failure)

_base = []


def base():
    """The connector's address, or None when Pinecone is not connected. A "no" is asked again after a minute."""
    if _base and not _base[0] and time.time() - _base[1] > 60:
        _base.clear()
    if not _base:
        found = None
        try:
            with urllib.request.urlopen(GATEWAY_LIST, timeout=6) as r:
                for c in json.load(r).get("connections") or []:
                    if c.get("provider") == "pinecone" and c.get("gateway_base_url"):
                        found = c["gateway_base_url"].rstrip("/")
        except Exception:
            pass
        _base.extend([found, time.time()])
    return _base[0]


def call(method, path, body=None, timeout=10):
    req = urllib.request.Request(base() + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", "X-Pinecone-Api-Version": API_VERSION})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"error": raw[:300].decode("utf-8", "replace")}


def docs(path, space=SPACE):
    """Where the documents of our index live, behind the connector."""
    return "/indexes/%s/namespaces/%s/documents/%s" % (INDEX, space, path)


def setup():
    """Create the index if it is not there. One text field, searchable by words and by meaning."""
    code, found = call("GET", "/indexes/" + INDEX)
    if code == 200:
        return "the index is already there"
    code, made = call("POST", "/indexes", {
        "name": INDEX,
        "deployment": {"deployment_type": "managed", "cloud": "aws", "region": "us-east-1"},
        "schema": {"fields": {"text": {"type": "string",
                                       "full_text_search": {"language": "en"},
                                       "embed": {"model": "llama-text-embed-v2"}}}}}, timeout=60)
    return "created" if code in (200, 201, 202) else "could not create it: %s %s" % (code, json.dumps(made)[:300])


def doc_of(event):
    """One decoration and what it did to the tree. Players' names are left out on purpose."""
    wish = (event.get("wish") or "").strip()
    text = (wish + ". " if wish else "") + event["name"]
    doc = {"_id": "r%03d-h%03d-%s" % (event["round"], event["hit"], re.sub(r"\D", "", event["t"])),
           "text": text[:600], "name": event["name"][:120], "outcome": "held" if event["ok"] else "burst",
           "reason": event.get("reason", "")[:120], "by": event.get("by", "")[:60],
           "round": event["round"], "hit": event["hit"], "t": event["t"]}
    if wish:
        doc["wish"] = wish[:300]
    return doc


def guest(event):
    """A turn a party guest asked for. The same rule as turn.guest_turn."""
    return bool(event.get("guest") or (event.get("player") and event["player"] != "A visitor"))


def remember(events):
    """Save decorations. Returns how many were saved. Never raises.

    A party guest's turn is never sent: what a guest asked for lives only in the guest book and on
    its own shelf, which the host's wipe button clears. This shelf keeps the lone and visitor turns.
    """
    todo = [doc_of(e) for e in events if e.get("kind") != "note" and e.get("name") and not guest(e)]
    if not todo or not base():
        return 0
    saved = 0
    try:
        for i in range(0, len(todo), 90):                 # Pinecone embeds at most 96 texts per request
            code, out = call("POST", docs("upsert"), {"documents": todo[i:i + 90]}, timeout=30)
            if code not in (200, 201, 202):
                print("memory: could not save (%s %s)" % (code, json.dumps(out)[:200]), flush=True)
                break
            saved += len(todo[i:i + 90])
    except Exception as e:
        print("memory: could not save (%s)" % repr(e)[:200], flush=True)
    return saved


def search(text, space, fields, must_have, top_k, status=None):
    """The closest documents on one shelf, by words and by meaning. Never raises.
    status, a dict, gets "down": True when Pinecone did not answer (in time), so a caller can say so."""
    query = " ".join(re.sub(r"[^\w\s'-]", " ", text or "").split())[:300]
    if not base() or not query:
        return []
    try:
        code, out = call("POST", docs("search", space), {
            "top_k": top_k, "include_fields": fields,
            "score_by": [{"type": "text", "fields": ["text"], "query": query},
                         {"type": "embed", "fields": ["text"], "query": query}],
            "fusion": {"type": "rrf"}}, timeout=8)
        if code != 200:
            print("memory: could not search (%s %s)" % (code, json.dumps(out)[:200]), flush=True)
            if status is not None:
                status["down"] = True
            return []
        found = []
        for m in out.get("matches") or []:
            f = dict(m.get("fields") or {}, **{k: v for k, v in m.items() if k in fields})
            if f.get(must_have):
                found.append({k: f[k] for k in fields if k in f and k != "text"})
        return found
    except Exception as e:
        if "timed out" in repr(e).lower():
            print("memory: the search got no answer from Pinecone within 8 s, so it found nothing this time", flush=True)
        else:
            print("memory: could not search (%s)" % repr(e)[:200], flush=True)
        if status is not None:
            status["down"] = True
        return []


def recall(text, top_k=CLOSEST):
    """The past decorations closest to these words."""
    return search(text, SPACE, FIELDS, "name", top_k)


def owed():
    """Each shelf a wipe is still owed on, with the number of the latest time it was owed. A list that
    cannot be read owes every guest shelf: it fails closed. (An older plain list counts as owed too.)"""
    try:
        d = json.load(open(WIPES, encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except Exception:
        return {PEOPLE: 0, TEST_PEOPLE: 0}
    if isinstance(d, list):
        return {s: 0 for s in d if isinstance(s, str)}
    if isinstance(d, dict):
        return {s: n for s, n in d.items() if isinstance(n, int)}
    return {PEOPLE: 0, TEST_PEOPLE: 0}


def waiting():
    """The shelves a wipe is still owed on."""
    return set(owed())


def owing(change):
    """Change the owed wipes in one step, locked against other threads and processes. `change` gets
    {shelf: number} and gives back the new one. Returns the new one, or None when it could not be written."""
    with WIPE_LOCK:
        try:
            os.makedirs(os.path.dirname(WIPES), exist_ok=True)
            with open(WIPES + ".lock", "a") as lock:
                if fcntl:
                    fcntl.flock(lock, fcntl.LOCK_EX)          # let go when the file closes
                now = change(owed())
                tmp = "%s.%d.%d.tmp" % (WIPES, os.getpid(), threading.get_ident())
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(now, f, sort_keys=True)
                os.replace(tmp, WIPES)
            return now
        except OSError as e:
            print("memory: could not write down a wipe (%s)" % repr(e)[:120], flush=True)
            return None


def owe(space):
    """Write down that this shelf must be wiped. Until a wipe succeeds it is not read or written.
    Returns this mark's number (0 when it could not be written). A wipe takes off only its own mark,
    so a mark made while that wipe was on its way (a moment that came in late) stays owed."""
    now = owing(lambda d: dict(d, **{space: d.get(space, 0) + 1}))
    return now[space] if now else 0


def done(space, mark):
    """A wipe that began with this mark succeeded: take the mark off, unless the shelf was owed again since."""
    return owing(lambda d: {s: n for s, n in d.items() if not (s == space and n == mark)})


def wipe(space, timeout=30):
    """Delete every document on one shelf. Never raises.

    The wipe is written down as owed before Pinecone is asked, so a crash in between loses nothing.
    True when Pinecone took it (or the shelf was never there): the mark is then taken off. False when
    Pinecone said no, None when Pinecone is not connected right now: the mark stays.
    Pinecone finishes a wipe in the background, so a search just after it may still find old moments.
    guests.ask only believes moments that are still in the guest book.
    """
    marked = owe(space)
    if not base():
        return None
    began = time.time()
    try:
        code, out = call("POST", docs("delete", space), {"delete_all": True}, timeout=timeout)
    except Exception as e:
        code, out = 0, {"error": repr(e)[:200]}
    if code in (200, 202, 204, 404):           # 404: the shelf, or the whole index, was never made
        quiet_until.pop(space, None)
        if marked:
            done(space, marked)
        return True
    if time.time() - began >= SLOW_SECS:       # Pinecone hangs: do not hold up turns and questions with it again soon
        quiet_until[space] = time.time() + RETRY_SECS
    print("memory: could not wipe %s (%s %s)" % (space, code, json.dumps(out)[:200]), flush=True)
    return False


def clear(space):
    """True when no wipe is owed on this shelf. An owed wipe is tried again first, with a short wait.
    After a slow failure it is not tried again for a minute, so a hanging Pinecone never holds up
    a turn or a question for long. A quick failure (a passing gateway error) is tried again at once."""
    if space not in waiting():
        return True
    if time.time() < quiet_until.get(space, 0):
        return False
    return wipe(space, timeout=10) is True


def remember_moment(m, space=PEOPLE):
    """Save one moment of a party: who came and what they brought. Returns 1 when saved. Never raises."""
    if not base() or not clear(space):
        return 0
    text = "%s%s%s came to the party \"%s\" on %s and asked for: %s. The AI built: %s. It %s." % (
        m["who"], " (" + m["relation"] + ")" if m.get("relation") else "", " from " + m["city"] if m.get("city") else "",
        m["party"], m["day"], m["wish"], m.get("built", ""), "held" if m.get("held") else "burst the page")
    # The id is random: a guest's name is in the moment's own fields, which the wipe takes, and never in its id.
    doc = {"_id": "m-%d-%s" % (int(time.time() * 1000), secrets.token_hex(4)), "text": text[:700],
           "who": m["who"][:40], "relation": (m.get("relation") or "")[:40], "city": (m.get("city") or "")[:40],
           "party": m["party"][:60], "day": m["day"], "wish": m["wish"][:300], "built": (m.get("built") or "")[:120],
           "held": bool(m.get("held"))}
    try:
        code, out = call("POST", docs("upsert", space), {"documents": [doc]}, timeout=30)
        if code in (200, 201, 202):
            return 1
        print("memory: could not save a moment (%s %s)" % (code, json.dumps(out)[:200]), flush=True)
    except Exception as e:
        print("memory: could not save a moment (%s)" % repr(e)[:200], flush=True)
    return 0


def moments(question, top_k=5, space=PEOPLE, status=None):
    """The party moments closest in meaning to a question, such as "who brought something cold?".

    Nothing while a wipe of that shelf is still owed: a wiped guest is never an answer.
    """
    if not base() or not clear(space):
        return []
    return search(question, space, MOMENT_FIELDS, "who", top_k, status)


def odds(text=None, found=None):
    """What the memory says about these words: the closest past decorations and how many burst.

    None when the memory is off or empty. This is a count over the closest few, not a promise.
    """
    if found is None:
        found = recall(text)
    if not found:
        return None
    return {"seen": len(found), "burst": sum(1 for f in found if f.get("outcome") == "burst"),
            "like": [{"name": f["name"], "outcome": f.get("outcome", "")} for f in found[:3]]}


def backfill():
    return remember(json.load(open(STATE, encoding="utf-8"))["events"])


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "status"
    if not base():
        print("Pinecone is not connected to this Sprite. Add the Pinecone connector on Fly first.")
        sys.exit(1)
    if what == "setup":
        print(setup())
    elif what == "backfill":
        print("saved %d decorations" % backfill())
    elif what == "rebuild":                  # empty the decorations shelf, then fill it again from the saved turns
        events = json.load(open(STATE, encoding="utf-8"))["events"]     # read first: stop here if it cannot be read
        if len(events) >= 400 and "--force" not in sys.argv:
            print("only the last 400 turns are saved, so older decorations would be lost. Add --force to do it anyway.")
            sys.exit(1)
        for _ in range(3):
            if wipe(SPACE) is True:
                break
            time.sleep(5)
        else:
            # Pinecone may have done it all the same (an answer that never came back), so the shelf may be empty.
            print("could not wipe it, or could not hear back: the shelf may be empty now. Run rebuild again.")
            sys.exit(1)
        time.sleep(10)                       # let the wipe finish before new documents arrive
        print("saved %d decorations" % remember(events))
    elif what == "ask":
        started = time.time()
        for f in recall(" ".join(sys.argv[2:])):
            print("%-5s  %s%s" % (f.get("outcome"), f.get("name"), "  (asked: %s)" % f["wish"] if f.get("wish") else ""))
        print(json.dumps(odds(" ".join(sys.argv[2:]))), "in %.1f s" % (time.time() - started))
    elif what == "who":
        for m in moments(" ".join(sys.argv[2:])):
            print(json.dumps(m))
    else:
        print("connected:", base())
        print(json.dumps(call("GET", "/indexes/" + INDEX))[:600])
