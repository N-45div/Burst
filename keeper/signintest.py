#!/usr/bin/env python3
"""Host sign-in test. Runs ON THE KEEPER, against the running web server. No AI turn, no real WorkOS.

A small stand-in WorkOS runs inside this test. It plays AuthKit's sign-in page and checks the PKCE
secret the way WorkOS does, so the whole path is tried: the claim link, the sign-in, the cookies, a
code or state used twice, a sign-in from another browser, a wrong secret, a second person, a flood of
strangers, a forged or expired cookie, a reset host, signing out, and a sign-in that was never set up.
The real sign-in settings are set aside while the test runs and put back after it, even if it is killed.
"""
import base64
import hashlib
import http.client
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import proc
import room
import signin

STAND_IN = 8098
bad = 0
codes = {}            # code -> what the stand-in WorkOS knows about that sign-in
asked = []            # every body the stand-in was sent
authkit = {}          # who signs in on the stand-in's sign-in page, and what it was asked


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-64s %s %s" % (what, "PASS" if ok else "FAIL", detail))


def b64(raw):
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def token_with(sid):
    claims = b64(json.dumps({"sid": sid, "sub": "user"}).encode())
    return "eyJhbGciOiJub25lIn0.%s.sig" % claims


class WorkOS(BaseHTTPRequestHandler):
    """Answers like WorkOS: the sign-in page sends the browser back with a code, and the code must be
    known, unused, and match the PKCE secret."""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        asked.append(body)
        c = codes.pop(body.get("code"), None)
        good = (c and body.get("client_id") == "client_test" and body.get("grant_type") == "authorization_code"
                and "client_secret" not in body
                and b64(hashlib.sha256((body.get("code_verifier") or "").encode()).digest()) == c["challenge"])
        out = ({"user": {"id": c["user"], "email": "host@example.test", "email_verified": c.get("verified", True)},
                "access_token": token_with(c["sid"]), "refresh_token": "r"} if good else {"error": "invalid_grant"})
        if good and c.get("impersonator"):
            out["impersonator"] = {"email": "admin@example.test", "reason": "support"}
        self.answer(200 if good else 400, json.dumps(out).encode(), "application/json")

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/user_management/authorize":        # AuthKit's page: the person signs in, then goes back
            code = "code-authkit-%d" % len(codes) + str(time.time())
            codes[code] = {"challenge": q.get("code_challenge"), "user": authkit["user"], "sid": authkit["sid"]}
            authkit["max_age"] = q.get("max_age")
            self.send_response(302)
            self.send_header("Location", q["redirect_uri"] + "?" + urllib.parse.urlencode({"code": code, "state": q["state"]}))
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.answer(200, b"<p>signed out of WorkOS</p>", "text/html")

    def answer(self, code, raw, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def get(path, cookie="", host="", method="GET", body=None, caller=""):
    """One request, redirects NOT followed. Returns (status, headers, body). headers["set-cookie"] is a list."""
    c = http.client.HTTPConnection("localhost", 8080, timeout=30)
    headers = {"Cookie": cookie} if cookie else {}
    if host:
        headers["X-Burst-Host"] = host
    if caller:
        headers["Fly-Client-IP"] = caller          # what Fly's proxy says about who is calling
    if body is not None:
        headers["Content-Type"] = "application/json"
    c.request(method, path, body=json.dumps(body).encode() if body is not None else None, headers=headers)
    r = c.getresponse()
    data = r.read()
    h = dict((k.lower(), v) for k, v in r.getheaders())
    h["set-cookie"] = r.msg.get_all("Set-Cookie") or []
    return r.status, h, data


def cookie(h, name):
    """(value, whole Set-Cookie line) for one cookie the server set, or ("", "")."""
    for line in h.get("set-cookie", []):
        if line.startswith(name + "="):
            return line.split(";")[0].partition("=")[2], line
    return "", ""


def login(claim=""):
    """Start a sign-in. Returns (status, state, challenge, where the browser was sent, its query, the flow cookie)."""
    st, h, _ = get("/auth/login" + ("?claim=" + claim if claim else ""))
    where = h.get("location", "")
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(where).query))
    return st, q.get("state", ""), q.get("code_challenge", ""), where, q, cookie(h, signin.FLOW)


def back(code, state, flow, caller=""):
    """The browser coming back from WorkOS, with its flow cookie."""
    return get("/auth/callback?" + urllib.parse.urlencode({"code": code, "state": state}),
               cookie=signin.FLOW + "=" + flow if flow else "", caller=caller)


def signed_in_as(user, sid, claim="", caller="", **extra):
    """The whole path for one person. Returns (status of the callback, the host cookie, headers, body, state, code, flow)."""
    _, state, challenge, _, _, (flow, _) = login(claim)
    code = "code-%s-%d" % (user, len(asked))
    codes[code] = dict({"challenge": challenge, "user": user, "sid": sid}, **extra)
    st, h, body = back(code, state, flow, caller)
    return st, cookie(h, signin.COOKIE)[0], h, body, state, code, flow


def main():
    for _ in range(30):                   # the web server may still be starting after a restart
        try:
            get("/")
            break
        except OSError:
            time.sleep(1)
    server = HTTPServer(("127.0.0.1", STAND_IN), WorkOS)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    setup = {"client_id": "client_test", "base": "http://localhost:8080", "api": "http://127.0.0.1:%d" % STAND_IN}
    signin.write(signin.CONFIG, setup)
    claim = signin.new_claim(setup).partition("claim=")[2]
    key = room.host_key()

    st, _, body = get("/api/host/room")
    check("a stranger gets no host screen, and is offered sign-in", st == 403 and json.loads(body).get("signin") is True)

    st, state, challenge, where, q, (flow, flow_line) = login()
    check("'Sign in' sends the browser to WorkOS's sign-in page", st == 303 and where.startswith("http://127.0.0.1:%d/user_management/authorize?" % STAND_IN), where[:90])
    check("with this Burst's client, its own return address and AuthKit",
          q.get("client_id") == "client_test" and q.get("redirect_uri") == "http://localhost:8080/auth/callback"
          and q.get("response_type") == "code" and q.get("provider") == "authkit")
    check("and a one-time state and a PKCE challenge (S256)", len(state) >= 30 and len(challenge) == 43 and q.get("code_challenge_method") == "S256")
    check("WorkOS is told to ask for the password every time", q.get("max_age") == "0")
    check("the sign-in waits in this browser: a 10-minute HttpOnly cookie",
          flow.startswith(state + ".") and all(f in flow_line for f in ("HttpOnly", "Secure", "SameSite=Lax", "Max-Age=600")), flow_line[-60:])
    check("the challenge is not the secret: the secret never goes to WorkOS", flow.split(".")[1] not in where)
    before = sorted(os.listdir(signin.DATA))
    for _ in range(50):
        login()
    check("strangers starting 50 sign-ins write nothing on the Keeper", sorted(os.listdir(signin.DATA)) == before)

    st, cookie_x, _, body, _, _, _ = signed_in_as("user_X", "sess_x")
    check("without the claim link, nobody becomes the first host", st == 403 and not cookie_x and not signin.read(signin.OWNER) and b"claim link" in body)
    st, cookie_x, _, _, _, _, _ = signed_in_as("user_X", "sess_x", claim="x" * 32)
    check("nor with a made-up claim", st == 403 and not cookie_x and not signin.read(signin.OWNER))
    st, cookie_x, _, _, _, _, _ = signed_in_as("user_A", "sess_0", claim=claim, impersonator=True)
    check("a WorkOS dashboard impersonation cannot become the host", st == 403 and not cookie_x and not signin.read(signin.OWNER))
    st, cookie_x, _, _, _, _, _ = signed_in_as("user_A", "sess_0", claim=claim, verified=False)
    check("nor someone whose email is not checked yet", st == 403 and not cookie_x and not signin.read(signin.OWNER))
    signin.write(signin.CONFIG, dict(signin.config(), claim_until=time.time() - 1))
    st, cookie_x, _, _, _, _, _ = signed_in_as("user_A", "sess_0", claim=claim)
    check("an old claim link (past 30 minutes) makes nobody the host", st == 403 and not cookie_x and not signin.read(signin.OWNER))
    signin.write(signin.CONFIG, dict(signin.config(), claim_until=time.time() + 600))

    st, host_cookie, h, _, state, code, flow = signed_in_as("user_A", "sess_1", claim=claim)
    check("the owner signs in with the claim link: a cookie, then the host screen", st == 303 and h.get("location") == "/host" and len(host_cookie) > 30, "status %s" % st)
    line = cookie(h, signin.COOKIE)[1]
    check("the cookie is HttpOnly, SameSite=Strict, Secure, for 12 hours",
          all(f in line for f in ("HttpOnly", "SameSite=Strict", "Secure", "Max-Age=43200")), line[60:])
    check("and the finished sign-in's own cookie is cleared", "Max-Age=0" in cookie(h, signin.FLOW)[1])
    check("the code was traded with the PKCE secret and no client secret",
          asked and "code_verifier" in asked[-1] and "client_secret" not in asked[-1])
    check("the claim link works once: it is gone from the settings", "claim" not in signin.config())
    check("only a hash of the cookie is kept on the Keeper", host_cookie not in json.dumps(signin.read(signin.SESSIONS)))
    jar = signin.COOKIE + "=" + host_cookie
    st, _, body = get("/api/host/room", cookie=jar)
    check("with the cookie, the host screen opens", st == 200 and json.loads(body).get("signed_in") is True)
    st, _, body = get("/api/host/ask", cookie=jar, method="POST", body={"q": "who came?"})
    check("and the host can ask the guest book", st == 200)

    st, _, body = back(code, state, flow)
    check("the same sign-in cannot be used twice", st == 403 and b"already used" in body)
    _, state2, _, _, _, (flow2, _) = login()
    st, _, body = back("made-up", "made-up-state-that-nobody-started", flow2)
    check("a made-up state is refused", st == 403)
    st, _, body = back("made-up", state2, "")
    check("a sign-in started in another browser is refused", st == 403 and b"another browser" in body)

    _, state3, _, _, _, (flow3, _) = login()
    codes["code-wrong"] = {"challenge": b64(hashlib.sha256(b"somebody else's secret").digest()), "user": "user_A", "sid": "s"}
    st, h, body = back("code-wrong", state3, flow3)
    check("a code made for another PKCE secret is refused by WorkOS", st == 403 and not cookie(h, signin.COOKIE)[0] and b"did not accept" in body)

    st, cookie_b, _, _, _, _, _ = signed_in_as("user_B", "sess_2", claim=claim)
    check("a second person cannot become the host, even with the old claim link", st == 403 and not cookie_b, "status %s" % st)
    check("the host stays the first person", signin.read(signin.OWNER).get("user") == "user_A")

    refused = []
    for _ in range(signin.MAX_TRADES_EACH + 1):            # a stranger spends sign-ins with junk codes
        _, s, _, _, _, (f, _) = login()
        refused.append(back("junk", s, f, caller="203.0.113.9")[2])
    check("a stranger who keeps trying is stopped after %d tries a minute" % signin.MAX_TRADES_EACH, b"Too many" in refused[-1] and b"Too many" not in refused[0])
    st, other, _, _, _, _, _ = signed_in_as("user_A", "sess_5", caller="198.51.100.7")
    check("but the host, calling from elsewhere, still signs in", st == 303 and other)

    st, _, _ = get("/api/host/room", cookie=signin.COOKIE + "=" + "x" * 43)
    check("a forged cookie is refused", st == 403)
    st, h, body = get("/auth/callback?error=access_denied&error_description=" + urllib.parse.quote("Your account is locked. Visit evil.example"))
    check("when WorkOS says no, a fixed page says so, never the sender's words", st == 400 and b"evil.example" not in body and b"access_denied" in body)
    st, h, body = get("/auth/callback?error=" + urllib.parse.quote("<b>no</b>"))
    check("and a strange error name is not shown at all", st == 400 and b"<b>" not in body and b"&lt;b&gt;" not in body)

    signin.write(signin.OWNER, {"user": "user_Z"})
    check("a host reset ends every older cookie at once", get("/api/host/room", cookie=jar)[0] == 403)
    signin.write(signin.OWNER, {"user": "user_A"})

    st, cookie_c, _, _, _, _, _ = signed_in_as("user_A", "sess_3")      # the host on a second screen
    st, h, body = get("/auth/logout", cookie=jar, method="POST", body={})
    nxt = json.loads(body).get("next", "")
    check("signing out ends the WorkOS session too", st == 200 and nxt.startswith("http://127.0.0.1:%d/user_management/sessions/logout?" % STAND_IN)
          and "session_id=sess_1" in nxt and urllib.parse.quote("http://localhost:8080/host", safe="") in nxt, nxt[:100])
    check("and clears the cookie in the browser", "Max-Age=0" in cookie(h, signin.COOKIE)[1])
    check("after signing out, that cookie opens nothing", get("/api/host/room", cookie=jar)[0] == 403)
    check("the host's other screen stays signed in", get("/api/host/room", cookie=signin.COOKIE + "=" + cookie_c)[0] == 200)

    live = signin.read(signin.SESSIONS)
    for v in live.values():
        v["until"] = time.time() - 1
    signin.write(signin.SESSIONS, live)
    check("a cookie past its 12 hours opens nothing", get("/api/host/room", cookie=signin.COOKIE + "=" + cookie_c)[0] == 403)
    check("the secret link still works", get("/api/host/room", host=key)[0] == 200)

    browser_checks()

    os.remove(signin.CONFIG)
    st, _, body = get("/api/host/room")
    check("with no sign-in set up, nobody is offered it", st == 403 and json.loads(body).get("signin") is False)
    check("and 'Sign in' says it is not set up", get("/auth/login")[0] == 409)
    server.shutdown()
    a_killed_test()


def browser_checks():
    """The host screen in a real browser, through the stand-in's sign-in page, the way a real sign-in goes."""
    from playwright.sync_api import sync_playwright
    authkit.update(user="user_A", sid="sess_4")
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto("http://localhost:8080/host")
        page.wait_for_timeout(2500)
        check("a stranger's browser shows 'Sign in to host'", page.is_visible("#signin") and not page.is_visible("#bookBox"))
        page.click("#signinGo")
        page.wait_for_timeout(3000)
        check("'Sign in', WorkOS's page, and back: the browser lands on the host screen",
              urllib.parse.urlsplit(page.url).path == "/host" and "code" not in page.url, page.url[:60])
        check("and is signed in: the screen and 'Sign out' show",
              page.is_visible("#bookBox") and page.is_visible("#signout") and not page.is_visible("#signin"))
        check("the browser asked WorkOS for a fresh password", authkit.get("max_age") == "0")
        page.click("#signout")
        page.wait_for_timeout(1500)
        check("'Sign out' goes to WorkOS to end its session too", page.url.startswith("http://127.0.0.1:%d/user_management/sessions/logout" % STAND_IN), page.url[:70])
        page.goto("http://localhost:8080/host")
        page.wait_for_timeout(2500)
        check("and back on the host screen, sign-in is asked again", page.is_visible("#signin") and not page.is_visible("#bookBox"))
        check("no script errors on the host screen", not errors, "; ".join(errors)[:120])
        b.close()


def a_killed_test():
    """A sign-in test that is killed leaves the real settings aside: they are put back. Tried in a folder of its own."""
    real = (signin.CONFIG, signin.OWNER, signin.SESSIONS, signin.TEST_MARK)
    d = tempfile.mkdtemp()
    signin.CONFIG, signin.OWNER, signin.SESSIONS, signin.TEST_MARK = (os.path.join(d, n) for n in
                                                                      ("workos.json", "host-owner.json", "sessions.json", "mark.json"))
    try:
        open(signin.CONFIG + ".real", "w").write('{"client_id": "real"}')
        open(signin.OWNER + ".real", "w").write('{"user": "the real host"}')
        open(signin.CONFIG, "w").write('{"client_id": "client_test"}')
        open(signin.SESSIONS, "w").write("{}")                       # the test's own: there was no real one
        signin.write(signin.TEST_MARK, {"pid": os.getppid(), "had": ["workos.json", "host-owner.json"]})
        check("while that test still runs, nothing is put back", signin.heal() is False and signin.read(signin.CONFIG)["client_id"] == "client_test")
        dead = subprocess.Popen(["true"])
        dead.wait()
        signin.write(signin.TEST_MARK, {"pid": dead.pid, "had": ["workos.json", "host-owner.json"]})
        check("once it is dead, the real settings come back", signin.heal() is True and signin.read(signin.CONFIG)["client_id"] == "real"
              and signin.read(signin.OWNER)["user"] == "the real host")
        check("and the test's own files go", not os.path.exists(signin.SESSIONS) and not os.path.exists(signin.TEST_MARK))
        # The same number, but another program now (after a restart its start time differs): a dead test's.
        os.replace(signin.CONFIG, signin.CONFIG + ".real")
        open(signin.CONFIG, "w").write('{"client_id": "client_test"}')
        parent = os.getppid()
        signin.write(signin.TEST_MARK, {"pid": parent, "start": "1", "had": ["workos.json", "host-owner.json"]})
        check("a mark whose number now belongs to another program is put right",
              signin.heal() is True and signin.read(signin.CONFIG)["client_id"] == "real")
        # A test paused for hours is still that test: nothing is put back under it.
        os.replace(signin.CONFIG, signin.CONFIG + ".real")
        open(signin.CONFIG, "w").write('{"client_id": "client_test"}')
        signin.write(signin.TEST_MARK, {"pid": parent, "start": proc.started(parent), "had": ["workos.json"]})
        old = time.time() - 7200
        os.utime(signin.TEST_MARK, (old, old))
        check("a test that is only paused, however long, keeps the settings aside",
              signin.heal() is False and signin.read(signin.CONFIG)["client_id"] == "client_test")
        # A mark left empty by a sudden stop: the set-aside settings come back, nothing else is removed.
        open(signin.TEST_MARK, "w").close()
        open(signin.SESSIONS, "w").write("{}")
        check("an empty mark (a sudden stop) puts the real settings back and removes nothing else",
              signin.heal() is True and signin.read(signin.CONFIG)["client_id"] == "real"
              and os.path.exists(signin.SESSIONS) and not os.path.exists(signin.TEST_MARK))
    finally:
        signin.CONFIG, signin.OWNER, signin.SESSIONS, signin.TEST_MARK = real


def kept(test):
    """Set the real sign-in settings aside, run the test, put them back. A mark says which test set them
    aside, so the web server (signin.heal) puts them back if this test is killed."""
    global bad
    signin.heal()                         # an earlier run that was killed is put right first
    files = (signin.CONFIG, signin.OWNER, signin.SESSIONS)
    me = os.getpid()
    with signin.files_lock():             # never in the middle of a real sign-in or a setup
        if os.path.exists(signin.TEST_MARK) or any(os.path.exists(f + ".real") for f in files):
            print("another sign-in test is running, or the real settings are still set aside. Run the tests one at a time.")
            print("signintest: NOT RUN")
            sys.exit(2)
        signin.write(signin.TEST_MARK, {"pid": me, "start": proc.started(me),
                                        "had": [os.path.basename(f) for f in files if os.path.exists(f)]})
        for f in files:
            if os.path.exists(f):
                os.replace(f, f + ".real")
    try:
        return test()
    finally:
        with signin.files_lock():
            if signin.read(signin.TEST_MARK).get("pid") != me:
                # Someone already put the real settings back: these files are the real ones now. Touch nothing.
                print("the real sign-in settings were put back during this test: nothing was changed at the end. FAIL")
                bad += 1
            else:
                for f in files:
                    if os.path.exists(f):
                        os.remove(f)
                    if os.path.exists(f + ".real"):
                        os.replace(f + ".real", f)
                os.remove(signin.TEST_MARK)


if __name__ == "__main__":
    kept(main)
    print("signintest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    sys.exit(1 if bad else 0)
