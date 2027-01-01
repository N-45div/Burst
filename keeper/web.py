#!/usr/bin/env python3
"""The Keeper's web server. Runs ON THE KEEPER, port 8080.

/        the show page. A visitor may hit the piñata there, but only with the house's own ideas.
         The AI writes that hit when it can; else the house. Deepgram is never called from this page.
/play    the phone page for friends in a party room (needs the room code)
/host    the host's screen (the host signs in with WorkOS, or uses the secret link)
/auth/   the host's WorkOS sign-in and sign-out (see signin.py)
/tree/   the live piñata, passed through from the private Tree Sprite
/chore/  a page that a chore got ready, for anyone the host sends its link to (see chore.py)

The voice (see voice.py) is only for the host screen (/api/host/say) and for the guest whose turn it is
(/api/listen). Nothing on the public show page can make Deepgram work.
"""
import base64
import html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import chore
import decorators
import gifts
import guests
import housekit
import memory
import real
import room
import samples
import signin
import taste
import turn
import visitors
import voice

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
STATE = os.path.join(DATA, "state.json")
SHOTS = os.path.join(DATA, "shots")
KEEPS = os.path.join(DATA, "keeps")
PAGES = os.path.join(HERE, "pages")
PICS = os.path.join(DATA, "pics")      # pictures the Keeper's own tests take of real screens, with made-up guests
# The pictures on the public page, what each one shows, and whose work it is.
PICTURES = [("host-chore.jpg", "Burst at work", "The host's own screen, in the middle of a chore. Every decoration is ticked by the real check, and the live page fills up beside it."),
            ("gift.jpg", "The gifts", "Each guest opens their own on a phone: tap the box and it bursts. Ben always goes big, so this cookie is a giant one."),
            ("party-voice.jpg", "Deepgram", "The big screen greets each guest out loud, says each wish and how it ended, with a big caption for anyone who cannot hear it."),
            ("phone-mic.jpg", "Deepgram", "On their turn, a guest who finds a phone keyboard hard can say the wish. The words come back to check before sending."),
            ("book-meaning.jpg", "Pinecone", "The guest book remembers who came and what they brought. The host asks it in plain words, and Pinecone finds the answer by meaning."),
            ("rewind.jpg", "Fly.io Sprites", "After a burst, the Tree Sprite goes back to its checkpoint in seconds, and its files are checked against the clean copy.")]
TREE_URL = os.environ.get("BURST_TREE_URL", "http://http--burst-tree.sprite.internal/")

CSS = """
header{padding:24px 20px 0;max-width:1100px;margin:0 auto}
.top{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:10px 18px}
header h1{margin:26px 0 0;font-size:clamp(34px,5.2vw,58px);line-height:1.05}
.pitch{max-width:820px;margin:12px 0 0;font-size:20px;line-height:1.45}
.goRow{display:flex;flex-wrap:wrap;align-items:center;gap:10px 18px;margin:20px 0 0} #go{min-height:64px;padding:0 30px;border-radius:20px;font-size:24px}
#goSay{flex:1;min-width:230px;font-size:18px;font-weight:700;color:var(--muted)} #goSay b{color:var(--sun)}
main{max-width:1100px;margin:0 auto;padding:20px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:20px 0 20px}
@media(max-width:600px){.stats{grid-template-columns:repeat(3,1fr);gap:8px}.stat{padding:10px 4px;border-radius:16px}.stat b{font-size:26px}.stat span{font-size:11px;letter-spacing:.04em}.pitch{font-size:17px} header{padding-top:16px} header h1{margin-top:18px} .goRow{margin-top:14px} #go{width:100%}}
.stat{background:var(--panel);border-radius:22px;padding:16px;text-align:center}
.stat b{display:block;font-family:'Fredoka',sans-serif;font-size:40px;color:var(--sun)} .stat span{font-size:14px;font-weight:800;text-transform:uppercase;letter-spacing:.08em;color:var(--muted)}
main h2{margin-top:28px;font-size:28px} main h2:first-child{margin-top:0}
.playrow{display:grid;grid-template-columns:minmax(0,1.7fr) minmax(280px,1fr);gap:16px;align-items:start}
.left{position:sticky;top:16px;display:flex;flex-direction:column;gap:16px;min-width:0} #knows{margin:16px 0} #knows .taste small{margin-right:6px} #chores{margin:16px 0}
@media(max-width:820px){.playrow{grid-template-columns:minmax(0,1fr)} .left{display:contents} .side{order:1}}
#corner,.side{display:flex;flex-direction:column;gap:12px} .side{gap:16px;min-width:0}
#corner .big,#chores .big{font-size:26px} #chores .ideas{margin:12px 0} #chores .ideas button{border-radius:18px;padding:10px 14px;text-align:left;line-height:1.3}
.ideas{display:flex;flex-wrap:wrap;gap:8px}
.ideas button{border-radius:999px;min-height:44px;padding:0 14px;font-size:15px}
#vLast p{margin:0 0 6px}
.album{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:14px}
.album .card{padding:10px} .album .card img{width:100%;display:block;border-radius:14px}
.album .card p{margin:10px 4px 4px;font-size:15px;line-height:1.4}
.scroll{overflow-x:auto}
table{width:100%;border-collapse:collapse;font-size:15px} td,th{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left}
th{color:var(--muted);font-size:13px;text-transform:uppercase;letter-spacing:.08em}
.how{display:flex;flex-wrap:wrap;gap:6px 14px;align-items:baseline;margin:0 0 16px}
.how b{color:var(--sun)}
.party{display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:14px}
.party figure{margin:0;background:var(--panel);border-radius:22px;padding:10px;display:flex;flex-direction:column;gap:8px}
.party img{width:100%;display:block;border-radius:14px;background:var(--ground);max-height:560px;object-fit:contain}
.party figure.wide{grid-column:1/-1} .party figure.wide img{max-height:none}
.party figcaption{font-size:15px;line-height:1.4;padding:0 4px 4px} .party figcaption b{display:block;color:var(--sun);font-size:13px;letter-spacing:.08em;text-transform:uppercase}
#hearRow{display:flex;flex-wrap:wrap;align-items:center;gap:12px;margin:14px 0 4px} #heard{font-size:20px;font-weight:800;color:var(--sun)}
.links{display:flex;flex-wrap:wrap;gap:8px 18px;margin:0;font-weight:800;font-size:16px} .links a{color:var(--sun)}
.hits>summary{cursor:pointer;font-family:'Fredoka','Nunito',sans-serif;font-weight:600;font-size:24px;margin:28px 0 10px}
.ok{color:var(--mint)} td.burst{background:none;color:var(--coral);font-weight:800;animation:none} footer{padding:28px 20px;text-align:center;color:var(--muted);font-size:14px}
"""


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {"round": 1, "hits": 0, "record": 0, "bursts": 0, "total_hits": 0, "last_restore_s": None, "events": []}


def rewind_note(x):
    if x.get("rewinding"):
        return "The whole computer is going back in time right now."
    if x.get("restored") is False:
        return "The rewind did not work this time. " + html.escape(x.get("note", ""))
    mess = (" It also took away the %d files the party had left in the attic, outside the page." % x["undid"]) if x.get("undid") else ""
    proof = (" Its files match the clean copy: fingerprint %s." % html.escape(str(x["fingerprint"])[:8])) if x.get("fingerprint") else ""
    return "The whole computer went back in time in %s s.%s%s" % (x.get("restore_s", "?"), mess, proof)


def memory_note(x):
    """What the piñata's memory knew before this one was built. It looks at the few closest things only."""
    m = x.get("memory")
    if not m:
        return ""
    return " Of the %d closest things in its memory, %d had burst." % (m["seen"], m["burst"])


def seen_note(x):
    """How much of the sign was showing when it was measured, if that is why it burst."""
    seen = (x.get("metrics", {}).get("sign") or {}).get("seen")
    if "sign" in x.get("reason", "") and seen is not None:
        return " (only %d%% of its letters were showing when measured)" % round(seen * 100)
    return ""


def shot_img(x):
    """The picture of the burst, or a note when there is none."""
    if x.get("shot") and os.path.isfile(os.path.join(SHOTS, x["shot"])):
        return '<img loading="lazy" src="/shots/%s" alt="the page at the moment it burst">' % html.escape(x["shot"])
    if x.get("wiped"):
        return '<p><small>No picture: it was wiped together with the guest book.</small></p>'
    return '<p><small>No picture: the page did not load, or was too frozen to photograph.</small></p>'


def keep_link(x, words):
    """A link to the last page of that round that survived, if it was kept."""
    name = x.get("keep") or ""
    if re.fullmatch(r"r\d{3,6}", name) and os.path.isfile(os.path.join(KEEPS, name + ".html")):
        return '<a href="/keep/%s" target="_blank" rel="noopener">%s</a>' % (name, words)
    return ""


def asker(x):
    """Who asked for a decoration, as the public page may say it. A guest's name stays inside the party room, and
    whoever one of the Keeper's own tests plays is called that."""
    return "a %s%s" % ("test " if x.get("test") else "", "visitor" if x.get("player") == "A visitor" else "guest")


MARKED_SINCE = "2026-12-31T06:00:00Z"       # from here on a visitor's hit made by one of our own tests is marked as one


def who_played(events):
    """One plain line under the list: who the guests and visitors in it are. Counted, never typed in by hand."""
    asked = [x for x in events if x.get("player") or x.get("guest")]
    real = any(turn.guest_turn(x) and x.get("kind") != "note" and not x.get("test") for x in asked)
    early = any(x.get("player") == "A visitor" and not x.get("test") and x["t"] < MARKED_SINCE for x in asked)
    return (("" if real or not asked else "No real party is in this list yet. ") +
            "“A test guest” or “a test visitor” is made up: one of our own tests played that turn. “A visitor” pressed a button on this page. " +
            ("Before 31 Dec, 06:00 UTC, our tests of those buttons were not marked, so some of the visitors up to then are us. " if early else "") +
            "The turns with nobody’s wish are Burst playing alone.")


def won(x):
    """Whose wish burst the page, for the album."""
    if not x.get("player"):
        return ""
    wish = x.get("wish", "")
    return " (%s asked for %s and won the round)" % (asker(x), "it" if wish == x["name"] else "\u201c%s\u201d" % html.escape(wish))


def party_part():
    """What a party looks like, for a visitor or a judge who only opens this page: real screens (taken by the
    Keeper's own tests, with made-up guests), whose work each part is, and the voice, as samples made once."""
    # The big screen gets a whole row, so its words can be read; the phone and the rest share the next ones.
    figs = "".join('<figure%s><img loading="lazy" src="/pics/%s?v=%d" alt="%s"><figcaption><b>%s</b>%s</figcaption></figure>'
                   % (' class="wide"' if name in ("host-chore.jpg", "party-voice.jpg") else "", name, int(os.path.getmtime(os.path.join(PICS, name))),
                      html.escape(words), who, html.escape(words))
                   for name, who, words in PICTURES if os.path.isfile(os.path.join(PICS, name)))
    figs += ('<figure><figcaption><b>WorkOS</b>Only the host signs in, with WorkOS, to run the party and keep the guest book. '
             'Guests never make an account: a room code and a first name are enough.</figcaption></figure>')
    hear = ('<div id="hearRow"><button class="quiet" id="hear" type="button">🔊 Hear the big screen</button><span id="heard" aria-live="polite"></span></div>'
            if samples.ready() else "")
    return ('<h2 id="party">What a party looks like</h2><div class="party">%s</div>%s'
            '<p><small>The pictures are real screens, taken by the Keeper\'s own tests with made-up guests.%s</small></p>'
            % (figs, hear, " The voice samples were made once, so playing them costs nothing." if hear else ""))


def page(host=""):
    s = load_state()
    e = html.escape
    events = s["events"]
    bursts = [x for x in events if not x["ok"]][::-1]
    restore = ("%.1f s" % s["last_restore_s"]) if s.get("last_restore_s") else "none yet"

    cards = "".join(
        '<div class="card">%s'
        '<p><b>Round %d burst after %s.</b><br>The last hit was %s.<br>'
        '<small>Why: %s%s. %s</small></p>%s</div>'
        % (shot_img(x), x["round"], (lambda n: "%d hit%s" % (n, "" if n == 1 else "s"))(x.get("survived", x["hit"] - 1)),
           e(x["name"]) + won(x),
           e(x["reason"]), seen_note(x), rewind_note(x) + memory_note(x),
           "<p>" + keep_link(x, "See the last page that survived") + "</p>" if keep_link(x, "x") else "")
        for x in bursts[:9]) or "<p>No bursts yet. Give it time.</p>"

    def who(x):
        if x.get("player"):
            return "%s asked: \u201c%s\u201d%s" % (asker(x).capitalize(), x.get("wish", ""), " (built by the house)" if x.get("fallback") else "")
        return x.get("by", "")

    def result(x):
        if x.get("kind") == "note":
            return "", "\u2014"
        return ("ok", "survived") if x["ok"] else ("burst", "BURST: " + x["reason"])

    rows = "".join(
        "<tr><td>%s</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td><td class='%s'>%s</td></tr>"
        % (e(x["t"].replace("T", " ").replace("Z", "")), x["round"], "" if x.get("kind") == "note" else x["hit"],
           e(x["name"]), e(who(x)), result(x)[0],
           (keep_link(x, "the page as it was") if x.get("kind") == "note" else "") or e(result(x)[1]))
        for x in events[::-1][:40])

    # Who built today's turns, said plainly: the AI, or the house from its own party box.
    day = time.strftime("%Y-%m-%d", time.gmtime())
    turns = [x for x in events if x.get("kind") != "note" and str(x.get("t", "")).startswith(day)]
    by_ai = sum(1 for x in turns if x.get("ai"))
    why = decorators.resting()
    out = decorators.allowance_out()
    aside = ""
    if out:
        try:
            since = time.strftime("%d %b", time.strptime(out, "%Y-%m-%d")).lstrip("0")
        except ValueError:
            since = out
        note = ("The AI's allowance ran out on %s. Until it is topped up, the house builds every wish from its own "
                "party box. The same real check and rewind still run." % since)
        aside = (" The AI's allowance ran out on %s. Until it is back, the house does the host's chores and the guests' wishes too." % e(since))
    elif why:
        note = "The AI is resting right now (%s), so the house builds every turn from its own party box." % why
    elif turns:
        # The score keeps the newest 400 turns: on a very busy day, say "the last N" and not "today".
        when = ("Of the last %d turns, the AI built %d." % (len(turns), by_ai) if len(events) >= 400 and str(events[0].get("t", "")).startswith(day)
                else "Today the AI built %d of the %d turns." % (by_ai, len(turns)))
        note = when + " A visitor picks one of six ideas: the AI writes it while today's visitor share is left. The lone turns between the AI's hourly ones come from the house's own party box."
    else:
        note = ""

    # A card for links to this page in a post, as a full address: the party screen with made-up guests. Never a
    # burst photo: a chat app keeps its own copy, and a party's photo must go when the host wipes the book.
    site = "https://" + host if re.fullmatch(r"[A-Za-z0-9.-]{1,200}", host or "") else ""
    pic = next((name for name, _, _ in PICTURES if os.path.isfile(os.path.join(PICS, name))), "")
    card = ('<meta property="og:title" content="Burst"><meta property="og:description" content="%s">' % e(PITCH)) + (
        '<meta property="og:image" content="%s/pics/%s?v=%d">' % (site, pic, int(os.path.getmtime(os.path.join(PICS, pic))))
        if site and pic else "")

    return """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Burst</title>""" + card + """
<link href="https://fonts.googleapis.com/css2?family=Fredoka:wght@500;600;700&family=Nunito:wght@400;600;700;800&display=swap" rel="stylesheet">
<link href="/look.css" rel="stylesheet"><style>%s</style></head><body>
<header><div class="top"><a class="brand" href="/">Burst</a>
<nav class="links"><a href="#chores">Give it a chore</a><a href="#party">See a party</a><a href="https://github.com/N-45div/Burst" rel="noopener">Source</a></nav></div>
<h1>Decorate this page until it breaks.</h1>
<p class="pitch">Then its whole computer goes back in time. Keep adding decorations until the big words are covered. Whoever breaks the page wins.</p>
<div class="goRow"><button id="go" type="button">Add a decoration</button><span id="goSay" aria-live="polite">It breaks when the big words are covered.</span></div></header>
<main>
<div class="playrow">
<div class="left"><div class="stage"><span class="live"><i></i>LIVE</span><iframe id="live" src="/tree/" sandbox="allow-scripts" title="the live page being decorated"></iframe></div></div>
<div class="side">
<section class="card" id="corner" aria-live="polite">
<div class="label">Or choose the decoration yourself</div>
<div class="big" id="vStatus">Pick a decoration. Try to cover the big words!</div>
<div class="ideas" id="vIdeas"></div>
<p class="err" id="vErr"></p>
<div id="vLast"></div>
<small id="vWho">Pick one of six ideas. The AI writes it when it can; else the house. The same real check decides if the page bursts. No words you type reach the page.</small>
</section>
</div>
</div>
<div class="stats">
<div class="stat"><b id="sRound">%d</b><span>round</span></div>
<div class="stat"><b id="sHits">%d</b><span>hits this round</span></div>
<div class="stat"><b id="sRecord">%d</b><span>record</span></div>
<div class="stat"><b id="sBursts">%d</b><span>bursts</span></div>
<div class="stat"><b id="sRewind">%s</b><span>last rewind</span></div>
</div>
<p class="card how"><b>Two Fly.io Sprites.</b><span>The Tree: the page that gets decorated and wrecked, with no keys and no way out to the internet.</span>
<span>The Keeper: the agent, this page and three Sprites connectors (Ollama, Pinecone, Deepgram), with no keys either.</span>
<span>%d bursts so far, the ones in our own tests too. A rewind only counts when the Tree's files match the clean copy.</span></p>
<p>Playing with friends? <a href="/play">Join a room</a> with the code from your host.</p>
<section class="card" id="chores">
<div class="label">Give it a chore</div>
<div class="say"><span id="face"></span><div class="big" id="cStatus" aria-live="polite">Hi, I am Burst. Pick a chore for me!</div></div>
<div class="ideas chores" id="cPick">%s</div>
<p class="err" id="cErr" role="alert"></p>
<div id="cList"></div>
<small>Your chore here is about made-up people. “The house” does it: Burst's own plain rules and pictures, not the AI.%s “Make it real” is only practice: nothing is bought.</small>
</section>
<div class="card" id="knows"><small>I keep a taste card for everyone. These three people are made up:</small><ul class="tastes" id="tastes"></ul></div>
%s
<h2>The album of bursts</h2><div class="album" id="album">%s</div>
<details class="hits"><summary>Every hit</summary>
<p id="whoPlayed"><small>%s</small></p>
<div class="scroll"><table id="rows"><tr><th>When (UTC)</th><th>Round</th><th>Hit</th><th>Decoration</th><th>By</th><th>Result</th></tr>%s</table></div></details>
</main>
<footer>%s Two Fly.io Sprites. One gets wrecked, one keeps the score. A visitor's decoration may call the AI. Deepgram is not called from this page.</footer>
<script src="/rewind.js"></script><script src="/chore.js"></script><script src="/real.js"></script>
<script>%s</script>
</body></html>""" % (CSS, s["round"], s["hits"], s["record"], s["bursts"], e(restore), s["bursts"],
                     "".join('<button class="quiet" type="button" data-n="%d">%s</button>' % (n, e(t)) for n, t in enumerate(chore.SAMPLES)), aside,
                     party_part(), cards, e(who_played(events)), rows, e(note),
                     SHOW_JS.replace("__IDEAS__", json.dumps(housekit.IDEAS)).replace("__SAID__", json.dumps(samples.LINES)).replace("__TASTES__", json.dumps(taste.cards(taste.EXAMPLE))))


PITCH = ("Decorate the page until it breaks. Then its whole computer goes back in time. "
         "Whoever breaks it wins. On Fly.io Sprites.")

SHOW_JS = r"""
const IDEAS = __IDEAS__;
const $ = id => document.getElementById(id);
// The voice samples: three lines made once with Deepgram (made-up guests). Pressing play costs nothing.
const SAID = __SAID__;
// One player, made inside the tap: a phone only lets a page play sound that a tap started. If a phone stops it
// anyway, the next tap goes on from that line.
let hearAt = 0;
if ($('hear')) $('hear').onclick = async () => {
  $('hear').disabled = true;
  const a = new Audio();
  for (; hearAt < SAID.length; hearAt++) {
    $('heard').textContent = '“' + SAID[hearAt] + '”';
    const n = hearAt;
    const played = await new Promise(done => { a.onended = () => done(true); a.onerror = () => done(false); a.onpause = () => { if (!a.ended) done(false); }; a.src = '/samples/' + (n + 1) + '.mp3'; a.play().catch(() => done(false)); });
    if (!played) { $('hear').textContent = '🔊 Tap to hear the next line'; $('hear').disabled = false; return; }
  }
  hearAt = 0; $('hear').textContent = '🔊 Hear the big screen'; $('hear').disabled = false;
};
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// The check judges the page on a 1280 by 720 screen. Show exactly that picture, shrunk to fit.
function fit() { document.querySelectorAll('.stage').forEach(s => { const f = s.querySelector('iframe'); if (f) f.style.transform = 'scale(' + s.clientWidth / 1280 + ')'; }); }
addEventListener('resize', fit); fit();
let goErr = '', goLine = '', goNew = -1e9, goTimer = 0, lastT = 0, score = '', seenOnce = false, sending = false;
// The album and the table are drawn again; the live page too, but never while the Tree is being put back.
function fresh(stuck) { if (!stuck) $('live').src = '/tree/?t=' + Date.now(); redraw(); }
function deal() {      // six of the house's ideas; a new hand after every hit
  const pool = IDEAS.slice(); let h = '';
  for (let i = 0; i < 6 && pool.length; i++) h += '<button class="quiet" type="button">' + esc(pool.splice(Math.floor(Math.random() * pool.length), 1)[0]) + '</button>';
  $('vIdeas').innerHTML = h;
}
$('vIdeas').onclick = async e => {
  const b = e.target.closest('button'); if (!b || sending) return;
  sending = true; $('vErr').textContent = goErr = '';
  try {
    const r = await fetch('/api/hit', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({idea: b.textContent})});
    if (!r.ok) $('vErr').textContent = goErr = ((await r.json().catch(() => ({}))).error) || 'That did not work.';
  } catch (err) { $('vErr').textContent = goErr = 'The page lost its connection. Try again.'; }
  clearTimeout(goTimer);
  if (goErr) { $('goSay').textContent = goErr; goLine = ''; goTimer = setTimeout(() => { goErr = ''; }, 8000); }      // said at once, also with no connection
  sending = false; tick();
};
// The big button at the top takes one of the six ideas below, so a first press needs no choosing.
$('go').onclick = () => { const b = $('vIdeas').querySelector('button:not([disabled])'); if (b) b.click(); };
function sayGo(v, working, chores, full) {       // one line beside it: what is happening, or how the last one ended
  const l = performance.now() - goNew < 120000 && v.last || {}, n = v.hits;
  const back = v.rewind && v.rewind.rewinding || working && v.rewinding;
  const on = v.stuck ? 'The page is not clean yet. The next turn puts it back first.'
    : (n ? n + (n === 1 ? ' decoration is' : ' decorations are') + ' on it. ' : 'The page is clean right now. ') +
      'It breaks when the big words are covered' + (n < 5 ? ', usually after 4 or 5 decorations.' : '. Any moment now!');
  const line = v.party ? 'A party is on right now. Watch it live.' : chores ? 'Burst is doing a chore. Your turn comes after.'
    : back ? '<b>BURST!</b> The whole computer is going back in time...'
    : working ? 'Adding “' + esc(v.building.idea) + '”. Then a real browser checks the page.'
    : goErr ? esc(goErr)
    : full ? 'That is all for today. It starts again at midnight UTC.'
    : l.kind === 'burst' ? '<b>BURST!</b> “' + esc(l.name) + '” broke the page. Whoever added it wins!' +
      (l.restored === false ? ' The rewind did not work this time. The next turn tries again.' : ' The whole computer went back in time in ' + esc(l.restore_s) + ' s.')
    : l.kind === 'hit' && l.round === v.round && !v.stuck ? '<b>Not broken yet.</b> ' + on
    : l.why ? '<b>Nothing was added.</b> ' + esc(l.why)
    : on;
  if (line !== goLine) $('goSay').innerHTML = goLine = line;
}
// A chore: one press, then Burst works through its own list, alone. The list is the Keeper's, step by step.
let choreMine = '', choreOn = '';
$('face').innerHTML = burstFace('idle');
realButtons($('cList'), '/api/real', {});
$('tastes').innerHTML = tasteHtml(__TASTES__, false);
$('cPick').onclick = async e => {
  const b = e.target.closest('button'); if (!b || sending) return;
  sending = true; $('cErr').textContent = '';
  try {
    const r = await fetch('/api/chore', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({n: +b.dataset.n})});
    if (!r.ok) $('cErr').textContent = ((await r.json().catch(() => ({}))).error) || 'That did not work.';
  } catch (err) { $('cErr').textContent = 'The page lost its connection. Try again.'; }
  sending = false; tick();
};
function drawChore(v) {
  const c = v.chore, on = choreLive(c);
  // A stranger's finished chore stays as an example of what one looks like. After your own, what came out of it is above the buttons.
  choreInto($('cList'), c, false);
  if (on) choreMine = c.id;
  $('chores').classList.toggle('after', !!c && !on && c.id === choreMine);
  $('cStatus').textContent = v.party ? 'A party is on. Chores wait.' : v.chore_host ? 'I am doing a chore for my host right now.' : on ? (c.rewind && c.rewind.rewinding ? 'Oops, I broke it. One moment...' : 'I am working. You can just watch.') : c && c.status === 'done' && c.id === choreMine ? 'Done! Open the gifts, or give me another chore.' : 'Hi, I am Burst. Pick a chore for me!';
  const mood = v.chore_host ? 'busy' : !on && c && c.id !== choreMine ? 'idle' : choreMood(c);       // proud of a chore you saw, not of a stranger's
  if ($('face').dataset.mood !== mood) { $('face').dataset.mood = mood; $('face').innerHTML = burstFace(mood); }
  $('cPick').hidden = on;
  $('cPick').querySelectorAll('button').forEach(b => { b.disabled = !!(v.party || v.chore_host || v.status === 'working'); });
  if (choreBack(c)) return false;                  // the page is on its way back: look at it when it is there
  const mark = choreMark(c) + ':' + v.chore_host + v.closed, moved = choreOn && mark !== choreOn;
  choreOn = mark;
  return moved;
}
function builtBy(l) {
  const who = String(l.by || '');
  if (who.indexOf('the AI') === 0) return 'The AI built “' + esc(l.name) + '”';
  if (l.fallback) return 'The house built “' + esc(l.name) + '”, because ' + esc(l.fallback);
  return (who ? esc(who[0].toUpperCase() + who.slice(1)) : 'The house') + ' built “' + esc(l.name) + '”';
}
function spriteProof(l) {
  const fp = String(l.fingerprint || '');
  return ' The Tree Sprite has no keys and no way out to the internet.' +
    (fp ? ' Fingerprint <code>' + esc(fp.slice(0, 8)) + '</code>.' : '');
}
function drawLast(l) {
  const box = $('vLast');
  if (l.kind === 'burst') {
    box.className = 'card burst';
    box.innerHTML = '<div class="big">BURST!</div><p>“' + esc(l.name) + '” was one too many: ' + esc(l.reason) + '. The page had survived ' + esc(l.survived) + (l.survived === 1 ? ' hit' : ' hits') + '. ' + builtBy(l) + '.</p>' +
      (l.shot ? '<img src="/shots/' + esc(l.shot) + '" alt="the page at the moment it burst" onerror="this.remove()">' : '') +
      '<p><small>' + (l.restored === false ? 'The rewind did not work this time. The next turn tries again.'
        : 'The whole computer went back in time in ' + esc(l.restore_s) + ' s.' + (l.undid ? ' The ' + esc(l.undid) + ' files the party left in the attic, outside the page, are gone too.' : '') +
          ' Its files were compared with the clean copy: they match.' + spriteProof(l)) + '</small></p>' +
      (/^r\d{3,6}$/.test(l.keep || '') ? '<p><a href="/keep/' + l.keep + '" target="_blank" rel="noopener" style="color:inherit;font-weight:800">See the last page that survived</a></p>' : '');
  } else {
    box.className = '';
    box.innerHTML = l.kind === 'hit' ? '<p><b class="good">Hit ' + esc(l.hit) + ' held.</b> ' + builtBy(l) + '. Go again: every hit is bolder.</p>'
                                     : '<p><b>Nothing was added.</b> ' + esc(l.why) + '</p>';
  }
}
function drawBurst(b) {     // nothing has happened here yet: the newest real burst, so a first look shows what one is
  const when = String(b.when || ''), today = new Date().toISOString().slice(0, 10);
  const at = when.length >= 16 ? (when.slice(0, 10) === today ? '' : when.slice(8, 10).replace(/^0/, '') + ' ' +
    ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'][+when.slice(5, 7) - 1] + ', ') + when.slice(11, 16) + ' UTC' : '';
  const fp = String(b.fingerprint || '');
  const box = $('vLast');
  box.className = 'card burst';
  box.innerHTML = '<div class="label">The last real burst' + (at ? ', ' + esc(at) : '') + '</div>' +
    '<p>“' + esc(b.name) + '” was one too many: ' + esc(b.reason) + '.' + (b.survived != null ? ' The page had survived ' + esc(b.survived) + (b.survived === 1 ? ' hit.' : ' hits.') : '') + '</p>' +
    (b.shot ? '<img src="/shots/' + esc(b.shot) + '" alt="the page at the moment it burst" onerror="this.remove()">' : '') +
    '<p><small>' + (b.restored === false ? 'The rewind did not work that time. The next turn tried again.'
      : 'The whole computer went back in time in ' + esc(b.restore_s) + ' s' + (b.undid ? '. The ' + esc(b.undid) + ' files left in the attic, outside the page, are gone too' : '') +
        '. Its files match the clean copy' + (fp ? ': fingerprint <code>' + esc(fp.slice(0, 8)) + '</code>' : '') +
        '. The Tree Sprite has no keys and no way out to the internet.') + '</small></p>';
}
async function redraw() {     // the album and the table, fresh from this same page
  try {
    const doc = new DOMParser().parseFromString(await (await fetch('/')).text(), 'text/html');
    for (const id of ['album', 'whoPlayed', 'rows']) if (doc.getElementById(id)) $(id).innerHTML = doc.getElementById(id).innerHTML;
  } catch (e) { /* the next change tries again */ }
}
async function tick() {
  if (document.hidden) return;          // a tab nobody looks at does not keep the Keeper awake
  let v, look = false;
  try { v = await (await fetch('/api/show')).json(); } catch (e) { return; }
  $('sRound').textContent = v.round; $('sHits').textContent = v.hits; $('sRecord').textContent = v.record; $('sBursts').textContent = v.bursts;
  $('sRewind').textContent = v.last_restore_s ? Number(v.last_restore_s).toFixed(1) + ' s' : 'none yet';
  drawRewind(document.querySelector('.stage'), v.chore && v.chore.rewind || v.rewind);
  if (drawChore(v)) look = true;
  if (!seenOnce && v.burst && !(v.last && Date.now() / 1000 - v.last.t < 120)) drawBurst(v.burst);
  if (v.last && v.last.t !== lastT) {
    lastT = v.last.t;
    if (seenOnce || Date.now() / 1000 - v.last.t < 120) { drawLast(v.last); goNew = performance.now(); }     // not a stranger's result from hours ago
    if (seenOnce) { deal(); look = true; }
  }
  const working = v.status === 'working' && v.building, full = v.left_today === 0;
  const chores = v.chore_host || choreLive(v.chore);
  $('vStatus').textContent = v.party ? 'A party is on. Watch it live.' : chores ? 'It is doing a chore. Your turn comes after.' : working ? (v.ai_ready ? 'The AI is building “' : 'The house is building “') + v.building.idea + '”...'
    : full ? 'That is all the visitor hits for today. They start again at midnight UTC.'
    : v.wait ? 'Next hit in ' + v.wait + ' s' : 'Pick a decoration. Try to cover the big words!';
  if ($('vWho')) $('vWho').textContent = v.ai_ready
    ? 'Pick one of six ideas. The AI writes the next one. The same real check decides if the page bursts. No words you type reach the page.'
    : 'Pick one of six ideas. The house builds them while the AI cannot be asked. The same real check decides if the page bursts. No words you type reach the page.';
  $('vIdeas').querySelectorAll('button').forEach(b => { b.disabled = !!(v.party || chores || working || v.wait || full); });
  $('go').disabled = !!(v.party || chores || working || v.wait || full);
  sayGo(v, working, chores, full);
  // A burst is counted before its rewind is done. "stuck" and "rewinding" are part of the score here, so the
  // page looks once when the burst is counted (the album), and once more when the rewind has ended: the
  // live page too if the Tree is clean, only the album if the rewind did not work.
  const now = v.round + ':' + v.hits + ':' + v.bursts + ':' + (v.stuck ? 1 : 0) + (v.rewinding ? 1 : 0);
  if (now !== score) { look = look || seenOnce; score = now; }
  if (look) fresh(v.stuck);
  seenOnce = true;
}
deal(); tick(); setInterval(tick, 2000);
"""


# The page a chore got ready, for the people the host sends it to. The page is made for a 1280 by 720 screen: this
# shows exactly that picture, shrunk to fit any phone. The page itself stays in the sandbox.
CHORE_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex"><meta name="referrer" content="no-referrer"><title>A page made for you</title>
<style>html,body{margin:0;height:100%;background:#14122B;overflow:hidden} #all{position:fixed;inset:0;overflow:hidden}
iframe{position:absolute;left:50%;top:50%;width:1280px;height:720px;border:0;transform-origin:0 0}
a{position:fixed;right:12px;bottom:10px;font:700 14px system-ui,sans-serif;color:#C4C1E6;text-decoration:none}</style></head><body>
<div id="all"><iframe id="p" src="/chore/__ID__/page" sandbox="allow-scripts" title="a page made for you"></iframe></div><a href="/">Made with Burst</a>
<script>function fit(){var a=document.getElementById('all'),s=Math.min(a.clientWidth/1280,a.clientHeight/720);
document.getElementById('p').style.transform='scale('+s+') translate(-50%,-50%)'}addEventListener('resize',fit);fit()</script>
</body></html>"""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None          # the Tree may not send the Keeper anywhere else


TREE = urllib.request.build_opener(NoRedirect)
TREE_MAX = 5000000
BODY_MAX = 4096                                   # what any request may send
LISTEN_MAX = voice.AUDIO_MAX * 4 // 3 + 1024      # a guest's recording, as base64 inside the request
EARS = threading.BoundedSemaphore(2)              # recordings taken in at once


def tree_page(path):
    """Fetch a file from the private Tree and pass it on.

    The Tree's page is AI-written code. The "sandbox" header makes a browser treat it
    as a stranger even here, so it can never read anything that belongs to this site.
    """
    try:
        with TREE.open(TREE_URL.rstrip("/") + "/" + path.lstrip("/"), timeout=10) as r:
            body = r.read(TREE_MAX + 1)
            if len(body) > TREE_MAX:
                raise ValueError("the Tree's answer is too big")
            return 200, body, r.headers.get("Content-Type", "text/html")
    except Exception:
        if path not in ("", "index.html"):
            return 502, b"", "text/plain"
        words = "The Tree is being rewound..." if load_state().get("stuck") else "Waking the Tree..."
        return 502, WAKING.replace("__WORDS__", words).encode(), "text/html; charset=utf-8"


# The live page could not be fetched: a Sprite that was asleep takes a few seconds to wake. This page says so,
# and looks again by itself every 3 s, a few times.
WAKING = """<!doctype html><meta charset="utf-8"><body style="margin:0;height:100vh;display:grid;place-items:center;
background:#241B5C;color:#fff;font:700 44px system-ui,sans-serif"><p>__WORDS__</p>
<script>var q = new URLSearchParams(location.search), n = +(q.get('w') || 0);
if (n < 6) setTimeout(function () { q.set('w', n + 1); location.replace('?' + q); }, 3000);</script></body>"""

# What everybody else sees while Burst works on the host's own chore: a guest's name may be on the page.
CLOSED = """<!doctype html><meta charset="utf-8"><body style="margin:0;height:100vh;display:grid;place-content:center;text-align:center;
background:#241B5C;color:#fff;font:700 44px system-ui,sans-serif"><p style="font-size:150px;margin:0">&#127873;</p>
<p style="margin:0">Burst is wrapping something<br>for its host. No peeking!</p></body>"""


def public_state():
    """The score and the hit list, as anyone may read them. A guest's name and city are never in it."""
    s = load_state()
    keep = ("round", "hits", "record", "bursts", "total_hits", "last_restore_s")
    out = {k: s.get(k) for k in keep}
    out["events"] = [{k: (asker(x) if k == "player" else turn.public_metrics(v) if k == "metrics" else v)
                      for k, v in x.items() if k not in ("city", "ai", "memory", "rewinding")} for x in s["events"]]
    return out


def caller_of(handler):
    """Who is asking, if the proxy in front says so. Only used to count wrong room codes.

    Only the header Fly's proxy writes itself is used. X-Forwarded-For is a list the caller can start
    himself, so it is not trusted. With no such header everybody looks the same: "" is returned and
    only the shared limit counts.
    """
    return (handler.headers.get("Fly-Client-IP") or "").strip()[:60]


def sandbox_rules(handler):
    """What a viewer's browser may do with the Tree's page, which is AI-written code.

    "sandbox" makes the page a stranger to this site. The rest lets it load its own files and nothing
    from any other address: the check's browser refuses those too, so everybody sees the page the check saw.
    A page can still send its own frame to another address. No header stops that, so the check bursts it.
    """
    host = handler.headers.get("Host") or ""
    here = " http://%s https://%s" % (host, host) if re.fullmatch(r"[A-Za-z0-9.-]{1,200}(:\d{1,5})?", host) else ""
    return "sandbox allow-scripts; default-src 'self'%s 'unsafe-inline' 'unsafe-eval' data: blob:" % here


def host_ok(handler):
    """The host: signed in with WorkOS (a cookie), or holding the secret link (a header the page sends)."""
    return room.is_host(handler.headers.get("X-Burst-Host", "")) or signin.signed_in(handler)


def not_host(handler):
    """The answer to anyone else. It says whether the host can sign in here, so the screen can offer it."""
    return handler.json(403, {"error": "That is not the host link.", "signin": bool(signin.config())})


def signin_page(message):
    """A small page for a sign-in that did not work."""
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>Burst sign-in</title><link rel=stylesheet href='/look.css'><main style='max-width:560px;margin:60px auto;padding:20px'>"
            "<h1>Sign-in did not work</h1><p>%s</p><p><a href='/host'>Back to the host screen</a></p></main>" % html.escape(message))


class Handler(BaseHTTPRequestHandler):
    timeout = 20          # a connection that sends nothing is closed, so idle sockets cannot pile up

    def go(self, where, cookies=()):
        """Send the browser somewhere else, maybe setting cookies (whole Set-Cookie values)."""
        self.send_response(303)
        self.send_header("Location", where)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")     # the one-time code and the claim never leave in a Referer
        for c in cookies:
            self.send_header("Set-Cookie", c)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def send(self, code, body, ctype, sandbox=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=86400" if ctype.startswith("image") and not sandbox else "no-store")
        if sandbox:
            self.send_header("Content-Security-Policy", sandbox_rules(self))
        self.end_headers()
        self.wfile.write(body)

    def json(self, code, data):
        self.send(code, json.dumps(data).encode(), "application/json")

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/":
            return self.send(200, page(self.headers.get("Host") or "").encode(), "text/html; charset=utf-8")
        if path in ("/play", "/host"):
            return self.send(200, open(os.path.join(PAGES, path[1:] + ".html"), "rb").read(), "text/html; charset=utf-8")
        if path == "/look.css":
            return self.send(200, open(os.path.join(PAGES, "look.css"), "rb").read(), "text/css; charset=utf-8")
        if path in ("/qr.js", "/sound.js", "/rewind.js", "/chore.js", "/real.js"):
            return self.send(200, open(os.path.join(PAGES, path[1:]), "rb").read(), "text/javascript; charset=utf-8")
        if path.startswith("/tree/"):
            theirs = chore.private()           # the host's chore is on the page: only a screen that knows its name sees it
            if theirs and urllib.parse.parse_qs(self.path.partition("?")[2]).get("chore") != [theirs]:
                return self.send(200, CLOSED.encode(), "text/html; charset=utf-8", sandbox=True)
            return self.send(*tree_page(path[6:]), sandbox=True)
        if path.startswith("/keep/"):
            # A page that survived its round, kept for the people who built it. Shown in the same sandbox as the live page.
            name = path[6:]
            full = os.path.join(KEEPS, name + ".html")
            if re.fullmatch(r"r\d{3,6}", name) and os.path.isfile(full):
                return self.send(200, open(full, "rb").read(), "text/html; charset=utf-8", sandbox=True)
        if path.startswith("/chore/"):
            # A finished chore's page. Its name cannot be guessed, so only people with the link find it.
            name, _, part = path[7:].partition("/")
            page_html = chore.finished_page(name)
            if page_html and part == "page":
                return self.send(200, page_html, "text/html; charset=utf-8", sandbox=True)
            if page_html and part == "photo" and os.path.isfile(chore.shelf(name + ".jpg")):
                return self.send(200, open(chore.shelf(name + ".jpg"), "rb").read(), "image/jpeg")
            if page_html and not part:
                return self.send(200, CHORE_PAGE.replace("__ID__", name).encode(), "text/html; charset=utf-8")
        if path.startswith("/gift/"):
            gift = gifts.load(path[6:])            # its name cannot be guessed: only the person with the link finds it
            if gift:
                safe = json.dumps({k: gift[k] for k in ("id", "name", "kind", "what", "picture", "big", "why")}).replace("<", "\\u003c").replace(">", "\\u003e")
                body = open(os.path.join(PAGES, "gift.html"), encoding="utf-8").read().replace("__GIFT__", safe)
                return self.send(200, body.encode(), "text/html; charset=utf-8")
        if path == "/api/room":
            view = room.view(self.headers.get("X-Burst-Token", ""))
            return self.json(200, view) if view else self.json(401, {"error": "You are not in a room."})
        if path == "/api/host/room":
            if not host_ok(self):
                return not_host(self)
            return self.json(200, dict(room.host_view(), signed_in=signin.signed_in(self), chore=chore.view(chore.HOST)))
        if path in ("/auth/login", "/auth/callback"):
            q = urllib.parse.parse_qs(self.path.partition("?")[2])
            one = lambda k: (q.get(k) or [""])[0]
            if path == "/auth/login":
                try:
                    where, flow = signin.start(one("claim"))
                    return self.go(where, [signin.flow_cookie(flow)])
                except signin.No as no:
                    return self.send(409, signin_page(str(no)).encode(), "text/html; charset=utf-8")
            if one("error"):
                # Only a short fixed text is shown: the description is anybody's text, on this site's own address.
                # %r: anybody can send this, so it is logged as one quoted line, never as lines of its own
                print("signin: WorkOS sent back %r: %r" % (one("error")[:80], one("error_description")[:200]), flush=True)
                said = " (%s)" % one("error") if re.fullmatch(r"[a-z_]{1,40}", one("error")) else ""
                return self.send(400, signin_page("WorkOS did not finish the sign-in%s. Start again from the host screen." % said).encode(),
                                 "text/html; charset=utf-8")
            try:
                token = signin.finish(one("code"), one("state"), signin.flow_of(self), caller_of(self))
                return self.go("/host", [signin.set_cookie(token), signin.flow_cookie("")])
            except signin.No as no:
                return self.send(403, signin_page(str(no)).encode(), "text/html; charset=utf-8")
        if path.startswith("/pics/") and path[6:] in [name for name, _, _ in PICTURES]:
            full = os.path.join(PICS, path[6:])
            if os.path.isfile(full):
                return self.send(200, open(full, "rb").read(), "image/jpeg")
        if path in ("/samples/%d.mp3" % n for n in range(1, len(samples.LINES) + 1)):
            full = os.path.join(samples.FOLDER, path[9:])
            if os.path.isfile(full):
                return self.send(200, open(full, "rb").read(), "audio/mpeg")
        if path == "/api/show":
            # caller_seen: whether Fly's proxy said who is asking. Wrong room codes are counted per caller with it.
            return self.json(200, dict(visitors.view(), caller_seen=bool(caller_of(self))))
        if path == "/state.json":
            return self.send(200, json.dumps(public_state()).encode(), "application/json")
        if path.startswith("/shots/"):
            name = os.path.basename(path)
            full = os.path.join(SHOTS, name)
            if os.path.isfile(full):
                kind = "image/jpeg" if name.endswith(".jpg") else "image/png"
                return self.send(200, open(full, "rb").read(), kind)
        self.send(404, b"not found", "text/plain")

    def listen(self):
        """The guest whose turn it is said their wish. The words go back to their phone to check.

        The recording is read only after the room says this guest may send one now, so a stranger cannot
        make the Keeper take in big uploads, and only two are taken in at once."""
        token = self.headers.get("X-Burst-Token", "")
        try:
            size = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            size = -1
        try:
            room.may_listen(token)
        except room.Refused as r:
            if 0 < size <= 16384:
                self.rfile.read(size)                 # a small one is read and dropped, so the answer arrives whole
            else:
                self.close_connection = True          # a big one is never read: this connection ends here
            return self.json(409, {"error": str(r)})
        if not 0 < size <= LISTEN_MAX:
            self.close_connection = True
            if size > LISTEN_MAX:
                return self.json(413, {"error": "That was too long. Say your wish in a few words."})
            return self.json(400, {"error": "That recording could not be read."})
        if not EARS.acquire(blocking=False):
            self.close_connection = True
            return self.json(429, {"error": "One moment, then try again."})
        try:
            try:
                body = json.loads(self.rfile.read(size))
                audio = base64.b64decode(str(body.get("audio") or ""), validate=True)
                kind = body.get("type")
            except Exception:
                return self.json(400, {"error": "That recording could not be read."})
            try:
                return self.json(200, {"text": room.listen(token, audio, kind)})
            except room.Refused as r:
                return self.json(409, {"error": str(r)})
        finally:
            EARS.release()

    def do_POST(self):
        path = self.path.split("?")[0]
        # Only real callers say "application/json". A page inside the sandboxed frame cannot send that
        # across to this site, so AI-written code can never join a room or hit the page by itself.
        if not (self.headers.get("Content-Type") or "").lower().startswith("application/json"):
            return self.json(415, {"error": "That request could not be read."})
        if path == "/api/listen":
            return self.listen()
        try:
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size) or b"{}") if 0 < size <= BODY_MAX else {}
            if not isinstance(body, dict):
                body = {}
        except Exception:
            return self.json(400, {"error": "That request could not be read."})
        try:
            if path == "/api/join":
                return self.json(200, room.join(body.get("code"), body.get("name"), body.get("city"), body.get("who"),
                                                 caller_of(self)))
            if path == "/api/hint":
                return self.json(200, room.hint(self.headers.get("X-Burst-Token", ""), body.get("wish")))
            if path == "/api/hit":
                # Fly's proxy says who is calling. A call it did not pass on comes from the Keeper itself: a test.
                visitors.hit(body.get("idea"), test=not caller_of(self))
                return self.json(200, {"ok": True})
            if path == "/api/gift/open":
                return self.json(200 if gifts.open_it(str(body.get("id") or "")) else 404, {"ok": True})
            if path in ("/api/real", "/api/host/real"):
                # "Make it real": a shop on the map, a limit, a yes, and a test payment. Never a real one (real.py).
                mine = path == "/api/host/real"
                if mine and not host_ok(self):
                    return not_host(self)
                gid, do, city = str(body.get("id") or ""), body.get("do"), body.get("city")
                if do == "yes":
                    return self.json(200, real.yes(gid, mine, body.get("shop"), body.get("limit"), city))
                return self.json(200, real.no(gid, mine) if do == "no" else real.look(gid, mine, city))
            if path == "/api/chore":
                chore.ask_sample(body.get("n"), caller_of(self))
                return self.json(200, {"ok": True})
            if path == "/api/wish":
                room.wish(self.headers.get("X-Burst-Token", ""), body.get("wish"))
                return self.json(200, {"ok": True})
            if path == "/api/host/say":
                # The big screen says one moment of the party, or the recap. The room makes every line itself.
                if not host_ok(self):
                    return not_host(self)
                about, t = body.get("about"), body.get("t")
                make = lambda: voice.plain(room.recap() if about == "recap" else room.line(about, t))
                text = make()
                if body.get("quiet"):                 # a screen with its sound off wants the words only
                    return self.json(200, {"text": text, "audio": None})
                try:
                    def still():
                        try:
                            return make() == text
                        except room.Refused:
                            return False
                    def charge(n):
                        with room.LOCK:               # still true, and counted, in one step: no wipe can come between
                            if not still():
                                raise voice.Quiet("That moment has passed.")
                            room.spoke(n)
                    mp3 = voice.speak(text, charge=charge, still=still)   # a new line counts against the party's share
                    return self.json(200, {"text": text, "audio": base64.b64encode(mp3).decode()})
                except voice.Quiet as q:
                    return self.json(200, {"text": text, "audio": None, "why": str(q)})
            if path == "/auth/logout":
                where = signin.sign_out(self)
                self.send_response(200)
                self.send_header("Set-Cookie", signin.set_cookie(""))
                body = json.dumps({"next": where}).encode()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return self.wfile.write(body)
            if path in ("/api/host/chore", "/api/host/chore/stop"):
                if not host_ok(self):
                    return not_host(self)
                if path.endswith("stop"):
                    chore.stop()
                else:
                    chore.ask(body.get("text"), body.get("when"), body.get("tz"))
                return self.json(200, {"chore": chore.view(chore.HOST)})
            if path == "/api/host/taste":
                if not host_ok(self):
                    return not_host(self)
                if body.get("drop"):
                    taste.unlearn(str(body.get("who") or ""), str(body.get("drop")))
                elif not taste.learn(str(body.get("text") or "")[:300]):
                    return self.json(409, {"error": "Say it like this: Ben loves penguins. Or: Maya does not like clowns."})
                return self.json(200, {"tastes": taste.cards()[:60]})
            if path in ("/api/host/ask", "/api/host/forget"):
                if not host_ok(self):
                    return not_host(self)
                if path.endswith("ask"):
                    return self.json(200, guests.ask(str(body.get("q") or "")))
                if room.current():
                    # The guests in the room are in the middle of their turns: the party ends first.
                    return self.json(409, {"error": "Close the room first, then wipe."})
                if chore.due():
                    return self.json(409, {"error": "I am in the middle of your chore. Stop it first, then wipe."})
                with guests.book_lock():              # also against a test setting the book aside right now
                    # While a test has the real book set aside, only that test may wipe: the host's wipe
                    # would empty the test's copy and leave the real guests in place.
                    guests.heal()                     # a dead test's copy is put away first, then the book is decided once
                    owner = guests.test_owner()
                    if owner and self.headers.get("X-Burst-Test", "") != owner:
                        return self.json(409, {"error": "A test is using the guest book right now. Try again in a few minutes."})
                    space = memory.TEST_PEOPLE if owner else memory.PEOPLE   # the file and the shelf are the same book
                    memory.owe(space)                 # written down with the book's own wipe: a crash after this loses nothing
                    if not owner:
                        turn.owe_forget()             # the same for the public hit list
                        chore.forget()                # a chore may name people: its list and its pages go too
                    count = guests.forget_all(heal_first=False)
                # The room and the public hit list forget the guests first, then the slower Pinecone copy.
                # A test wipes only test guests, so the real hit list is left alone then.
                room.forget(hit_list=not owner)
                copy = guests.forget_memory(space)
                return self.json(200, {"forgotten": count, "memory": copy})
            if path in ("/api/host/open", "/api/host/close", "/api/host/skip"):
                if not host_ok(self):
                    return not_host(self)
                if path.endswith("open"):
                    if caller_of(self) and guests.testing():     # a real party must never land in a test's guest book
                        return self.json(409, {"error": "A test is using the guest book right now. Try again in a few minutes."})
                    room.open_room(body.get("sign"), body.get("picture"), body.get("tz"), body.get("chore"))
                else:
                    {"close": room.close_room, "skip": room.skip}[path.rsplit("/", 1)[1]]()
                return self.json(200, room.host_view())
        except (room.Refused, visitors.Refused, chore.Refused, real.Refused) as no:
            return self.json(409, {"error": str(no)})
        self.json(404, {"error": "not found"})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    room.host_key()
    guests.heal()           # a test that was killed may have left the real guest book aside
    signin.heal()           # or the real sign-in settings
    room.recover()          # a turn that was cut off by a restart has nobody left to finish it
    room.forget_again()     # and a wipe of the hit list that was cut off is done now
    chore.recover()         # a chore that was cut off goes on from its last ticked step
    real.warm()             # and the made-up people's shops are looked up before the first visitor asks
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
