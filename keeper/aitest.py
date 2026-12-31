#!/usr/bin/env python3
"""The AI's day budget. Runs anywhere: nothing reaches the real AI (its address here is a closed port).

Usage: python3 aitest.py
"""
import http.server
import json
import os
import sys
import tempfile
import threading
import time

import decorators
import places

bad = 0


def check(what, ok, detail=""):
    global bad
    bad += 0 if ok else 1
    print("%-66s %s %s" % (what, "PASS" if ok else "FAIL", detail))


class Pretend(http.server.BaseHTTPRequestHandler):
    """Fly's gateway and Grok in one small pretend server. It keeps what it was asked."""
    connections, asked, answer = [], [], (200, {})

    def reply(self, code, data):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())

    def do_GET(self):
        self.reply(200, {"connections": Pretend.connections, "available": [{"provider": "custom_api"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Pretend.asked.append((self.path, body, {k.lower() for k in self.headers}))
        self.reply(*Pretend.answer)

    def log_message(self, *a):
        pass


def grok_says(text, **more):
    return dict({"status": "completed", "usage": {"input_tokens": 900, "output_tokens": 300}, "output": [
        {"type": "reasoning", "summary": [{"type": "summary_text", "text": "SECRET THOUGHT"}]},
        {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": text}]}]}, **more)


def grok(folder):
    """Grok, through Fly's connector for custom APIs. Only a pretend one: nothing here reaches the real Grok."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Pretend)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = "http://127.0.0.1:%d" % server.server_port
    decorators.GATEWAY_LIST = here + "/list"
    ollama = {"provider": "ollama", "display_name": "Ollama", "gateway_base_url": here + "/ollama/c1"}
    till = {"provider": "custom_api", "provider_account_name": "razorpay", "gateway_base_url": here + "/custom_api/c2"}
    mine = {"provider": "custom_api", "provider_account_name": "burst-ai", "upstream_host": "api.grok.com", "gateway_base_url": here + "/custom_api/c3/"}
    state = {"round": 1, "hits": 0, "events": []}

    def fresh():
        for f in (decorators.REST, decorators.SPEND):
            if os.path.exists(f):
                os.remove(f)
        del Pretend.asked[:]
    fresh()
    Pretend.connections = [ollama, till]
    check("a till behind a custom connector is not taken for the AI", decorators.connected() == (here + "/ollama/c1", "glm-5.4"), decorators.connected())
    Pretend.connections = [till]
    check("with no AI connected, the reason says so", decorators.available() == (None, "no AI connector is connected"))
    Pretend.connections = [ollama, till, mine]
    check("Grok is used when it is connected, before Ollama", decorators.connected() == (here + "/custom_api/c3", "grok-4.7"), decorators.connected())
    decorators.CHOSEN = "kimi-k3.1-pro"
    check("a model named by hand still goes to Ollama", decorators.connected() == (here + "/ollama/c1", "kimi-k3.1-pro"), decorators.connected())
    decorators.CHOSEN = ""

    decorators.rest(decorators.ALLOWANCE, -1)                    # it ran out some time ago: the screens still say so
    was_out = bool(decorators.allowance_out())
    Pretend.answer = (200, grok_says("NAME: A snowman in a hat\n```html\n<div>snowman</div>\n```"))
    deco = decorators.next_decoration(state, "<html></html>", wish="a snowman", player="Ada")
    path, body, headers = Pretend.asked[-1]
    check("Grok builds a guest's wish, and the page names the model", deco["html"] == "<div>snowman</div>" and deco["name"] == "A snowman in a hat"
          and deco["by"] == "the AI (grok-4.7)" and deco["ai"]["in_tok"] == 900 and deco["ai"]["out_tok"] == 300 and "fallback" not in deco, deco)
    check("it is asked at its own address, and no key leaves this Sprite", path == "/custom_api/c3/responses" and "authorization" not in headers, path)
    check("Grok may not keep the guest's words, and thinks only a little while they wait", body["store"] is False
          and body["reasoning"] == {"effort": "low"} and body["max_output_tokens"] == decorators.MAX_TOKENS and "a snowman" in body["input"][1]["content"])
    check("the first answer ends the note that the allowance was out", was_out and not decorators.allowance_out())
    decorators.next_decoration(state, "<html></html>")
    check("alone, it may think longer", Pretend.asked[-1][1]["reasoning"] == {"effort": "medium"})

    Pretend.answer = (200, grok_says('{"lat": 18.5, "lon": 73.9}'))
    spot = places.ask_ai("Punawale")
    check("a town is found too, with room to think first", spot == {"lat": 18.5, "lon": 73.9} and Pretend.asked[-1][1]["max_output_tokens"] >= 4000, spot)
    Pretend.answer = (200, grok_says("", status="incomplete", incomplete_details={"reason": "max_output_tokens"}))
    deco = decorators.next_decoration(state, "", wish="a snowman", player="Ada")
    check("an answer that was cut off: the house builds the wish", deco["by"] == "the house" and deco["fallback"] == "the AI sent no decoration", deco["fallback"])
    n = len(Pretend.asked)
    Pretend.answer = (403, {"error": "no credits left"})
    deco = decorators.next_decoration(state, "", wish="a snowman", player="Ada")
    decorators.next_decoration(state, "", wish="a second wish", player="Ada")
    check("no money left at Grok: the house builds, and Grok is left alone for a while", deco["by"] == "the house" and len(Pretend.asked) == n + 1
          and decorators.allowance_out(), deco["fallback"])
    server.shutdown()
    fresh()


def main():
    folder = tempfile.mkdtemp()
    decorators.SPEND = os.path.join(folder, "ai_spend.json")
    decorators.REST = os.path.join(folder, "ai_rest.json")
    real_connected = decorators.connected
    decorators.connected = lambda: ("http://127.0.0.1:9", "glm-5.4")   # nothing listens there: every question fails fast
    os.environ.pop("BURST_DECORATOR", None)
    state = {"round": 1, "hits": 0, "events": []}

    check("a fresh day has asked nothing", decorators.spent()["calls"] == 0 and decorators.lone_due())
    deco = decorators.next_decoration(state, "")
    s = decorators.spent()
    check("alone, the AI is asked (and counted) once the hour has passed", s["calls"] == 1 and time.time() - s["lone_at"] < 5,
          json.dumps(s))
    check("when it does not answer, the house builds the turn and says why", deco.get("by") == "the house" and "did not answer" in deco.get("fallback", ""),
          deco.get("fallback"))
    os.remove(decorators.REST)                                     # the AI's short rest is over
    deco = decorators.next_decoration(state, "")
    check("alone again within the hour: the house builds it, the AI is not asked",
          decorators.spent()["calls"] == 1 and "one turn an hour" in deco.get("fallback", ""), deco.get("fallback"))
    deco = decorators.next_decoration(state, "", wish="a snowman", player="Ada")
    check("a party wish still asks the AI in that hour", decorators.spent()["calls"] == 2 and "did not answer" in deco.get("fallback", ""),
          deco.get("fallback"))
    os.remove(decorators.REST)
    decorators.spend(calls=decorators.DAY_CALLS)
    deco = decorators.next_decoration(state, "", wish="a snowman", player="Ada")
    check("after the day's share, nothing more is asked: the house builds", decorators.spent()["calls"] == decorators.DAY_CALLS
          and "today's share" in deco.get("fallback", ""), deco.get("fallback"))
    check("and the screens are told the AI is resting until the day turns", "today's share" in (decorators.resting() or ""))
    with open(decorators.SPEND, "w") as f:
        f.write("{broken")
    check("a broken count is a full day, never a free one", decorators.spent()["calls"] == decorators.DAY_CALLS and not decorators.lone_due())
    yesterday = time.time() - 86400
    os.utime(decorators.SPEND, (yesterday, yesterday))
    check("but only that day: the next day starts from nothing", decorators.spent()["calls"] == 0 and decorators.lone_due())
    with decorators.counting():
        decorators.spend(add_calls=1)
    check("and its first count writes a good file again", json.load(open(decorators.SPEND))["calls"] == 1)
    with open(decorators.SPEND, "w") as f:
        json.dump({"day": "2000-01-01", "calls": decorators.DAY_CALLS, "lone_at": 0}, f)
    check("a new day starts from nothing", decorators.spent()["calls"] == 0 and decorators.lone_due())

    # Many asking at once (towns being found while a turn runs): never more than the day's share.
    decorators.spend(calls=decorators.DAY_CALLS - 1)
    reached = []

    def ask():
        try:
            decorators.chat("http://127.0.0.1:9", {}, 2)
        except decorators.Unreachable as e:
            reached.append("share" not in str(e))
    threads = [threading.Thread(target=ask) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    check("eight asking at once with one question left: only one is asked", reached.count(True) == 1
          and decorators.spent()["calls"] == decorators.DAY_CALLS, "%d asked" % reached.count(True))
    os.remove(decorators.REST)

    # A count that can be read but not written down (a full disk) never lets the AI be asked.
    decorators.spend(calls=0)

    def full_disk(*a):
        raise OSError(28, "No space left on device")
    replace, decorators.os.replace = decorators.os.replace, full_disk
    try:
        decorators.chat("http://127.0.0.1:9", {}, 2)
        why = "it was asked"
    except decorators.Unreachable as e:
        why = str(e)
    finally:
        decorators.os.replace = replace
    check("a count that cannot be written down: the AI is not asked", "could not be written" in why
          and decorators.spent()["calls"] == 0, why)
    check("and leaves no half-written count behind", not [n for n in os.listdir(folder) if n.startswith("ai_spend.json.")
                                                          and n.endswith(".tmp")], os.listdir(folder))
    if os.path.exists(decorators.REST):               # its rest note could not be written either: the disk was "full"
        os.remove(decorators.REST)

    # Alone, the hourly turn keeps its slot even when this hour's turn starts a few seconds sooner.
    decorators.spend(calls=0, lone_at=time.time() - 3598)
    check("the hourly turn keeps its slot a few seconds early", decorators.lone_due())
    decorators.spend(lone_at=time.time() - 20 * 60)
    os.environ["BURST_LONE"] = "always"
    deco = decorators.next_decoration(state, "")
    del os.environ["BURST_LONE"]
    check("a model tried by hand (round.sh) is asked every turn, and takes no hourly slot",
          "did not answer" in deco.get("fallback", "") and time.time() - decorators.spent()["lone_at"] > 19 * 60, deco.get("fallback"))
    decorators.connected = real_connected
    grok(folder)
    print("aitest:", "ALL PASS" if not bad else "%d FAILED" % bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
