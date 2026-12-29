#!/usr/bin/env python3
"""The host signs in with WorkOS. Runs ON THE KEEPER.

Guests never sign in. Only the host does, to open the host screen, because that screen controls
the guest book: who came, what they asked for, and the button that wipes it.

How it works, with no WorkOS secret anywhere on this Sprite:
  1. /auth/login sends the browser to WorkOS's own sign-in page (AuthKit), with a one-time "state"
     and a PKCE challenge: the hash of a random secret made for this one sign-in. The state and the
     secret wait in a short cookie in that browser, so only the browser that started a sign-in can
     finish it, and strangers starting sign-ins fill nothing on the Keeper.
  2. WorkOS sends the browser back to /auth/callback with a one-time code.
  3. This Sprite trades the code, plus that random secret, for the person who signed in. PKCE is
     what lets it do that without a WorkOS API key.
  4. Who becomes the host: the person who opens the one-time claim link that setup prints, and signs
     in with it within 30 minutes. Nobody else ever can, until the owner resets it on the Keeper. A
     WorkOS impersonation, or an email address not yet checked by WorkOS, is never let in.
  5. The browser gets a cookie for 12 hours. Only a hash of it is kept here, with the host it belongs
     to. WorkOS asks for the password at every sign-in, and signing out here ends the WorkOS session too.

The old secret link (/host#...) still works too, for the tests and for the Keeper's own scripts.

Setup: python3 signin.py setup CLIENT_ID PUBLIC_ADDRESS
       (the Client ID from the WorkOS dashboard; it is not a secret)
"""
import base64
import contextlib
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import proc

try:
    import fcntl                      # on the Keeper: the settings files are locked across processes too
except ImportError:
    fcntl = None

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
CONFIG = os.path.join(DATA, "workos.json")       # {"client_id", "base", and until the host is chosen: "claim", "claim_until"}
SESSIONS = os.path.join(DATA, "sessions.json")
OWNER = os.path.join(DATA, "host-owner.json")     # the WorkOS user who is this Burst's host
TEST_MARK = os.path.join(DATA, "signin-test.json")   # a running sign-in test, and which files it set aside
API = "https://api.workos.com"
COOKIE = "__Host-burst"
FLOW = "__Host-burst-flow"   # one sign-in on its way: its state and PKCE secret, in the browser that started it
SESSION_HOURS = 12
FLOW_SECS = 600              # a sign-in must come back within 10 minutes
CLAIM_MINUTES = 30           # the claim link works this long after setup
MAX_TRADES = 600             # code trades with WorkOS in one minute, for everybody together: only a backstop
MAX_TRADES_EACH = 5          # and for one caller (an IPv6 caller is its /64), when the proxy says who is calling
SAFE = r"[A-Za-z0-9_-]"      # what a state, a PKCE secret and a claim are made of
LOCK = threading.RLock()
trades = {}                  # caller -> when their last code trades happened ("" is everybody)
used = {}                    # hash of a state -> when it was traded: a state works once
_held = threading.local()


@contextlib.contextmanager
def files_lock():
    """The sign-in files, locked against other threads and other processes (the CLI, a sign-in test)."""
    with LOCK:
        if getattr(_held, "depth", 0):                 # already held by this thread
            _held.depth += 1
            try:
                yield
            finally:
                _held.depth -= 1
            return
        os.makedirs(DATA, exist_ok=True)
        with open(os.path.join(DATA, "signin.lock"), "a") as lock:
            if fcntl:
                fcntl.flock(lock, fcntl.LOCK_EX)          # let go when the file closes
            _held.depth = 1
            try:
                yield
            finally:
                _held.depth = 0


def caller_key(caller):
    """One caller for the limits. An IPv6 caller is its /64: one home or one server has a whole /64."""
    try:
        ip = ipaddress.ip_address(caller)
        return str(ipaddress.ip_network("%s/64" % ip, strict=False)) if ip.version == 6 else str(ip)
    except ValueError:
        return caller[:60]


class No(Exception):
    """A sign-in that did not work. The message is shown to the person."""


def config():
    """The WorkOS settings, or None when sign-in is not set up. Read on every call: setup needs no restart."""
    heal()                    # a killed sign-in test's settings are never served as the real ones
    try:
        c = json.load(open(CONFIG, encoding="utf-8"))
        if c.get("client_id") and c.get("base", "").startswith(("https://", "http://")):
            return c
    except Exception:
        pass
    return None


def api(c):
    return (c.get("api") or API).rstrip("/")      # "api" is only set by the sign-in test, for its stand-in WorkOS


def read(path):
    try:
        d = json.load(open(path, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def write(path, data):
    os.makedirs(DATA, exist_ok=True)
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())              # small files, rarely written: a sudden stop never leaves one empty
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def start(claim=""):
    """Step 1. Returns (where to send the browser, the value of its flow cookie). Raises No when not set up."""
    c = config()
    if not c:
        raise No("Sign-in is not set up on this Burst yet.")
    claim = claim if re.fullmatch(SAFE + "{20,64}", claim or "") else ""
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    # max_age=0: WorkOS asks for the password every time ("a value of 0 forces the user to re-authenticate").
    # The host screen is often a shared TV, and a WorkOS session left open on it must not let the next person in.
    query = {"client_id": c["client_id"], "redirect_uri": c["base"].rstrip("/") + "/auth/callback",
             "response_type": "code", "provider": "authkit", "state": state, "max_age": "0",
             "code_challenge": b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256"}
    return api(c) + "/user_management/authorize?" + urllib.parse.urlencode(query), ".".join((state, verifier, claim))


def flow_of(handler):
    """The flow cookie this browser sent: (state, verifier, claim), or None."""
    for part in (handler.headers.get("Cookie") or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == FLOW:
            bits = value.split(".")
            if (len(bits) == 3 and re.fullmatch(SAFE + "{21,63}", bits[0]) and re.fullmatch(SAFE + "{41,99}", bits[1])
                    and re.fullmatch(SAFE + "{0,64}", bits[2])):
                return bits
    return None


def finish(code, state, flow, caller=""):
    """Steps 3 to 5: trade the code for the person. Returns a new cookie value. Raises No."""
    c = config()
    if not c:
        raise No("Sign-in is not set up on this Burst yet.")
    if not code or len(code) > 512 or not re.fullmatch(SAFE + "{20,64}", state or ""):
        raise No("That sign-in link is not complete. Start again from the host screen.")
    if not flow or not hmac.compare_digest(flow[0], state):
        raise No("This sign-in was started in another browser, or is too old. Start again from the host screen.")
    caller = caller_key(caller) if caller else ""
    with LOCK:
        now = time.time()
        for who in list(trades):
            recent = [t for t in trades[who] if now - t < 60]
            if recent:
                trades[who] = recent
            else:
                del trades[who]
        for s in [s for s, t in used.items() if now - t > FLOW_SECS]:
            used.pop(s)
        # The limits are checked before anything is spent, so a refused try leaves the sign-in usable.
        if sum(len(v) for v in trades.values()) >= MAX_TRADES or (caller and len(trades.get(caller, [])) >= MAX_TRADES_EACH):
            raise No("Too many sign-ins right now. Wait a minute and try again. (The host's secret link still works.)")
        if digest(state) in used:
            raise No("That sign-in was already used. Start again from the host screen.")
        used[digest(state)] = now
        trades.setdefault(caller, []).append(now)
    body = json.dumps({"client_id": c["client_id"], "grant_type": "authorization_code", "code": code,
                       "code_verifier": flow[1]}).encode()
    req = urllib.request.Request(api(c) + "/user_management/authenticate", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Accept": "application/json",
                                          "User-Agent": "burst-keeper"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        print("signin: WorkOS said %s %s" % (e.code, e.read()[:200]), flush=True)
        raise No("WorkOS did not accept that sign-in. Start again from the host screen.")
    except Exception as e:
        print("signin: could not reach WorkOS (%s)" % repr(e)[:160], flush=True)
        raise No("WorkOS could not be reached. Try again in a minute.")
    person = out.get("user") or {}
    user = person.get("id")
    if not user:
        raise No("WorkOS did not say who signed in. Start again from the host screen.")
    if out.get("impersonator"):           # someone in the WorkOS dashboard acting as a user is not the host
        raise No("A WorkOS impersonation cannot open the host screen.")
    if person.get("email_verified") is not True:
        raise No("Finish checking your email address with WorkOS first, then sign in again.")
    with files_lock():                    # the CLI and a sign-in test change these files from other processes
        owner = read(OWNER).get("user")
        if not owner:
            # Only the owner holds the claim link: it was printed on the Keeper by setup. Without it, a
            # stranger who signs up with WorkOS first could become the host.
            c = config() or {}
            if not (c.get("claim") and flow[2] and hmac.compare_digest(digest(flow[2]), c["claim"])
                    and time.time() < c.get("claim_until", 0)):
                raise No("This Burst has no host yet. Its owner signs in with the claim link that setup printed "
                         "(it works for %d minutes; run setup again for a new one)." % CLAIM_MINUTES)
            write(OWNER, {"user": user, "since": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
            write(CONFIG, {k: v for k, v in c.items() if k not in ("claim", "claim_until")})   # the link works once
        elif owner != user:
            raise No("This Burst already has a host, and it is someone else.")
        token = secrets.token_urlsafe(32)
        now = time.time()
        live = {k: v for k, v in read(SESSIONS).items() if v["until"] > now}
        live[digest(token)] = {"until": now + SESSION_HOURS * 3600, "user": user,
                               "sid": session_id(out.get("access_token"))}
        write(SESSIONS, live)
    return token


def session_id(access_token):
    """The WorkOS session inside the access token, so signing out here can end it at WorkOS too.

    Only read, not checked: the token came straight from WorkOS over https, in answer to our own request.
    """
    try:
        part = access_token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
        sid = str(claims.get("sid") or "")
        return sid if len(sid) <= 100 else ""
    except Exception:
        return ""


def cookie_of(handler):
    """The host cookie the browser sent, if any."""
    for part in (handler.headers.get("Cookie") or "").split(";"):
        name, _, value = part.strip().partition("=")
        if name == COOKIE and 20 < len(value) < 100:
            return value
    return ""


def signed_in(handler):
    """True when this request carries a live host cookie of the host there is now.
    A reset of the host ends every older cookie at once."""
    token = cookie_of(handler)
    if not token:
        return False
    heal()
    s = read(SESSIONS).get(digest(token))
    owner = read(OWNER).get("user")
    return bool(s) and s["until"] > time.time() and bool(owner) and s.get("user") == owner


def sign_out(handler):
    """Forget this browser's cookie. Returns where to send the browser next."""
    token = cookie_of(handler)
    sid = ""
    with files_lock():
        live = read(SESSIONS)
        s = live.pop(digest(token), None) if token else None
        if s:
            write(SESSIONS, live)
            sid = s.get("sid") or ""
    c = config()
    if c and sid:      # end the WorkOS session too, so the next person at this screen must sign in again
        return api(c) + "/user_management/sessions/logout?" + urllib.parse.urlencode(
            {"session_id": sid, "return_to": c["base"].rstrip("/") + "/host"})
    return "/host"


def set_cookie(token, secure=True):
    age = SESSION_HOURS * 3600 if token else 0
    return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict%s" % (COOKIE, token, age, "; Secure" if secure else "")


def flow_cookie(value):
    """Lax, not Strict: it must come back on WorkOS's redirect to /auth/callback, which starts on WorkOS's site."""
    return "%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Lax; Secure" % (FLOW, value, FLOW_SECS if value else 0)


def new_claim(c):
    """A fresh one-time claim link. Only its hash is kept. Returns the link."""
    code = secrets.token_urlsafe(24)
    write(CONFIG, dict(c, claim=digest(code), claim_until=time.time() + CLAIM_MINUTES * 60))
    return "%s/auth/login?claim=%s" % (c["base"].rstrip("/"), code)


def heal():
    """A sign-in test that was killed leaves the real sign-in files set aside. Put them back.
    Does nothing while that test is still running. Looked at before every read of the settings, so the
    live server never goes on with a dead test's settings."""
    if not os.path.exists(TEST_MARK):     # the usual case: one look, no lock
        return False
    with files_lock():
        if not os.path.exists(TEST_MARK):
            return False
        mark = read(TEST_MARK)            # written whole under this lock, so empty only after a crash
        try:
            pid = int(mark.get("pid") or 0)
        except (TypeError, ValueError):
            pid = 0
        if mark and proc.running(pid, str(mark.get("start") or "")):
            return False                  # that very test is still running (or this is it): it puts them back itself
        had = mark.get("had") if isinstance(mark.get("had"), list) else None
        for f in (CONFIG, OWNER, SESSIONS):
            try:
                if os.path.exists(f + ".real"):
                    os.replace(f + ".real", f)
                elif had is not None and os.path.basename(f) not in had:
                    os.remove(f)          # the test's own file: there was no real one
            except FileNotFoundError:
                pass                      # (a mark that cannot be read: only the set-aside files come back)
        try:
            os.remove(TEST_MARK)
        except FileNotFoundError:
            pass
        return True


def cli():
    what = sys.argv[1] if len(sys.argv) > 1 else "status"
    heal()
    if os.path.exists(TEST_MARK):
        print("a sign-in test has the settings set aside right now. Try again when it ends.")
        sys.exit(2)
    if what == "setup" and len(sys.argv) == 4:
        base = sys.argv[3].strip().rstrip("/")
        if not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?|http://localhost(:\d+)?", base):
            print("usage: python3 signin.py setup CLIENT_ID https://THE-KEEPER'S-PUBLIC-ADDRESS")
            sys.exit(2)
        c = {k: v for k, v in (config() or {}).items() if k not in ("client_id", "base", "api")}
        c.update(client_id=sys.argv[2].strip(), base=base)
        write(CONFIG, c)
        print("sign-in is set up. In WorkOS: Applications > the Default app > Redirects, add:")
        print("  Redirect URI:       %s/auth/callback" % base)
        print("  Initiate login URI: %s/auth/login" % base)
        print("  Sign-out URI:       %s/host" % base)
        if not read(OWNER).get("user"):
            print("Then the owner opens this claim link within %d minutes and signs in. It makes them the host, once:" % CLAIM_MINUTES)
            print("  " + new_claim(config()))
    elif what == "reset-host":           # a new claim link; every host cookie ends
        for f in (OWNER, SESSIONS):
            if os.path.exists(f):
                os.remove(f)
        c = config()
        print("no host now." + (" The new claim link, for %d minutes:\n  %s" % (CLAIM_MINUTES, new_claim(c)) if c else ""))
    else:
        c = config()
        print("set up:", bool(c), "| host chosen:", bool(read(OWNER).get("user")),
              "| claim link open:", bool(c and c.get("claim") and time.time() < c.get("claim_until", 0)),
              "| live sessions:", sum(1 for v in read(SESSIONS).values() if v["until"] > time.time()))


if __name__ == "__main__":
    with files_lock():                    # never in the middle of a sign-in, or of a test setting the files aside
        cli()
