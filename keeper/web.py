#!/usr/bin/env python3
"""The Keeper's web server. Runs ON THE KEEPER, port 8080.

/        the show page. It only reads saved results. Nothing a visitor does there calls a model.
/play    the phone page for friends in a party room (needs the room code)
/host    the host's screen (needs the host's secret link)
/tree/   the live piñata, passed through from the private Tree Sprite
"""
import html
import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import guests
import room

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
STATE = os.path.join(DATA, "state.json")
SHOTS = os.path.join(DATA, "shots")
PAGES = os.path.join(HERE, "pages")
TREE_URL = os.environ.get("BURST_TREE_URL", "http://http--burst-tree.sprite.internal/")

CSS = """
*{box-sizing:border-box} body{margin:0;background:#12060a;color:#fff3d6;font-family:Georgia,serif}
header{padding:22px 18px 10px;text-align:center;background:repeating-linear-gradient(45deg,#b31212 0 18px,#0b3d2e 18px 36px)}
h1{margin:0;font-size:clamp(48px,11vw,110px);letter-spacing:.06em;color:#ffe14d;text-shadow:4px 4px 0 #000}
.pitch{max-width:760px;margin:10px auto 0;padding:10px 14px;background:#000a;font-size:18px;line-height:1.4}
main{max-width:1100px;margin:0 auto;padding:18px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:14px 0}
.stat{background:#0b3d2e;border:3px dashed #ffe14d;padding:12px;text-align:center}
.stat b{display:block;font-size:40px;color:#ffe14d} .stat span{font-size:14px;text-transform:uppercase;letter-spacing:.08em}
h2{color:#ffe14d;border-bottom:3px double #b31212;padding-bottom:4px;margin-top:30px}
iframe{width:100%;height:440px;border:6px ridge #ffe14d;background:#0b3d2e}
.album{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px}
.card{background:#2a0d12;border:2px solid #b31212;padding:8px} .card img{width:100%;display:block}
.card p{margin:8px 2px 2px;font-size:15px;line-height:1.35} .card small{color:#ffb3b3}
table{width:100%;border-collapse:collapse;font-size:15px} td,th{padding:6px 8px;border-bottom:1px solid #4a1a22;text-align:left}
.ok{color:#8dff9a}.burst{color:#ff6b6b;font-weight:bold} footer{padding:26px;text-align:center;color:#c9a;font-size:14px}
"""


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {"round": 1, "hits": 0, "record": 0, "bursts": 0, "total_hits": 0, "last_restore_s": None, "events": []}


def rewind_note(x):
    if x.get("restored") is False:
        return "The rewind did not work this time. " + html.escape(x.get("note", ""))
    return "The whole computer went back in time in %s s." % x.get("restore_s", "?")


def memory_note(x):
    """What the piñata's memory knew before this one was built."""
    m = x.get("memory")
    if not m:
        return ""
    return " The memory had seen %d things like it: %d of them burst." % (m["seen"], m["burst"])


def seen_note(x):
    """How much of the sign was showing when it was measured, if that is why it burst."""
    seen = (x.get("metrics", {}).get("sign") or {}).get("seen")
    if "sign" in x.get("reason", "") and seen is not None:
        return " (only %d%% of its letters were showing when measured)" % round(seen * 100)
    return ""


def shot_img(x):
    """The picture of the burst, or a note when the page was too frozen to photograph."""
    if x.get("shot") and os.path.isfile(os.path.join(SHOTS, x["shot"])):
        return '<img loading="lazy" src="/shots/%s" alt="the page at the moment it burst">' % html.escape(x["shot"])
    return '<p><small>No picture: the page was too frozen to photograph.</small></p>'


def page():
    s = load_state()
    e = html.escape
    events = s["events"]
    bursts = [x for x in events if not x["ok"]][::-1]
    restore = ("%.1f s" % s["last_restore_s"]) if s.get("last_restore_s") else "none yet"

    cards = "".join(
        '<div class="card">%s'
        '<p><b>Round %d burst after %d hits.</b><br>The last hit was %s.<br>'
        '<small>Why: %s%s. %s</small></p></div>'
        % (shot_img(x), x["round"], x.get("survived", x["hit"] - 1),
           e(x["name"]) + (" (%s asked for \u201c%s\u201d and won the round)" % (e(x["player"]), e(x.get("wish", ""))) if x.get("player") else ""),
           e(x["reason"]), seen_note(x), rewind_note(x) + memory_note(x))
        for x in bursts[:24]) or "<p>No bursts yet. Give it time.</p>"

    def who(x):
        if x.get("player"):
            return "%s asked: \u201c%s\u201d" % (x["player"], x.get("wish", ""))
        return x.get("by", "")

    def result(x):
        if x.get("kind") == "note":
            return "", "\u2014"
        return ("ok", "survived") if x["ok"] else ("burst", "BURST: " + x["reason"])

    rows = "".join(
        "<tr><td>%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td class='%s'>%s</td></tr>"
        % (e(x["t"].replace("T", " ").replace("Z", "")), x["round"], "" if x.get("kind") == "note" else x["hit"],
           e(x["name"]), e(who(x)), result(x)[0], e(result(x)[1]))
        for x in events[::-1][:40])

    house = bool(events) and events[-1].get("by") == "the house"
    note = "Right now the decorations are hand-written ones (by \"the house\"), because no AI connector is connected." if house else ""

    return """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>BURST</title><style>%s</style></head><body>
<header><h1>BURST</h1>
<p class="pitch">Every turn, an AI must add <b>one more decoration</b> to a live web page. Nothing is ever removed.
When the page finally breaks, the piñata bursts and <b>the whole computer goes back in time</b>.</p></header>
<main>
<div class="stats">
<div class="stat"><b>%d</b><span>round</span></div>
<div class="stat"><b>%d</b><span>hits this round</span></div>
<div class="stat"><b>%d</b><span>record</span></div>
<div class="stat"><b>%d</b><span>bursts</span></div>
<div class="stat"><b>%s</b><span>last rewind</span></div>
</div>
<h2>The piñata, live</h2>
<iframe src="/tree/" sandbox="allow-scripts" title="the live page being decorated" loading="lazy"></iframe>
<p>Playing with friends? <a href="/play" style="color:#ffe14d">Join a room</a> with the code from your host.</p>
<h2>The album of bursts</h2><div class="album">%s</div>
<h2>Every hit</h2>
<table><tr><th>When (UTC)</th><th>Round</th><th>Hit</th><th>Decoration</th><th>By</th><th>Result</th></tr>%s</table>
</main>
<footer>%s Two Fly.io Sprites. One gets wrecked, one keeps the score. Nothing on this page calls a model.</footer>
</body></html>""" % (CSS, s["round"], s["hits"], s["record"], s["bursts"], e(restore), cards, rows, note)


def tree_page(path):
    """Fetch a file from the private Tree and pass it on.

    The Tree's page is AI-written code. The "sandbox" header makes a browser treat it
    as a stranger even here, so it can never read anything that belongs to this site.
    """
    try:
        with urllib.request.urlopen(TREE_URL.rstrip("/") + "/" + path.lstrip("/"), timeout=10) as r:
            return 200, r.read(), r.headers.get("Content-Type", "text/html")
    except Exception:
        return 502, b"<body style='background:#0b3d2e;color:#fff;font-family:sans-serif'><p>The tree is being rewound...</p></body>", "text/html"


class Handler(BaseHTTPRequestHandler):
    def send(self, code, body, ctype, sandbox=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=86400" if ctype.startswith("image") and not sandbox else "no-store")
        if sandbox:
            self.send_header("Content-Security-Policy", "sandbox allow-scripts")
        self.end_headers()
        self.wfile.write(body)

    def json(self, code, data):
        self.send(code, json.dumps(data).encode(), "application/json")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self.send(200, page().encode(), "text/html; charset=utf-8")
        if path in ("/play", "/host"):
            return self.send(200, open(os.path.join(PAGES, path[1:] + ".html"), "rb").read(), "text/html; charset=utf-8")
        if path in ("/qr.js", "/sound.js"):
            return self.send(200, open(os.path.join(PAGES, path[1:]), "rb").read(), "text/javascript; charset=utf-8")
        if path.startswith("/tree/"):
            return self.send(*tree_page(path[6:]), sandbox=True)
        if path == "/api/room":
            view = room.view(self.headers.get("X-Burst-Token", ""))
            return self.json(200, view) if view else self.json(401, {"error": "You are not in a room."})
        if path == "/api/host/room":
            if not room.is_host(self.headers.get("X-Burst-Host", "")):
                return self.json(403, {"error": "That is not the host link."})
            return self.json(200, room.host_view())
        if path == "/state.json":
            return self.send(200, json.dumps(load_state()).encode(), "application/json")
        if path.startswith("/shots/"):
            name = os.path.basename(path)
            full = os.path.join(SHOTS, name)
            if os.path.isfile(full):
                kind = "image/jpeg" if name.endswith(".jpg") else "image/png"
                return self.send(200, open(full, "rb").read(), kind)
        self.send(404, b"not found", "text/plain")

    def do_POST(self):
        path = self.path.split("?")[0]
        try:
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size) or b"{}") if 0 < size <= 4096 else {}
            if not isinstance(body, dict):
                body = {}
        except Exception:
            return self.json(400, {"error": "That request could not be read."})
        try:
            if path == "/api/join":
                return self.json(200, room.join(body.get("code"), body.get("name"), body.get("city"), body.get("who")))
            if path == "/api/hint":
                return self.json(200, room.hint(self.headers.get("X-Burst-Token", ""), body.get("wish")))
            if path == "/api/wish":
                room.wish(self.headers.get("X-Burst-Token", ""), body.get("wish"))
                return self.json(200, {"ok": True})
            if path in ("/api/host/ask", "/api/host/forget"):
                if not room.is_host(self.headers.get("X-Burst-Host", "")):
                    return self.json(403, {"error": "That is not the host link."})
                if path.endswith("ask"):
                    return self.json(200, guests.ask(str(body.get("q") or "")))
                return self.json(200, {"forgotten": guests.forget_all()})
            if path in ("/api/host/open", "/api/host/close", "/api/host/skip"):
                if not room.is_host(self.headers.get("X-Burst-Host", "")):
                    return self.json(403, {"error": "That is not the host link."})
                if path.endswith("open"):
                    room.open_room(body.get("sign"), body.get("picture"))
                else:
                    {"close": room.close_room, "skip": room.skip}[path.rsplit("/", 1)[1]]()
                return self.json(200, room.host_view())
        except room.Refused as no:
            return self.json(409, {"error": str(no)})
        self.json(404, {"error": "not found"})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    room.host_key()
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
