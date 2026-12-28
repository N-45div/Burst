# Burst

**Friends in different places decorate one page together, to celebrate anything. Tell the AI what to add. If the page breaks, the whole computer goes back in time.**

Burst is an entry for the Fly.io [Hack-mas](https://fly.io/hackmas/) hackathon (26 Dec 2026 to 1 Jan 2027). It is an agent that runs on Fly.io Sprites and uses Sprites connectors.

> Work in progress. This README says what works today. The full notes, day by day, are in [PLAN.md](PLAN.md).

## How a party works

1. The host opens a room and types what the party celebrates: "Happy Birthday Maya", "Happy New Year". Those words go on the page.
2. Friends join on their phones: scan the QR code, open the invite link, or type the 4-letter code. They can add their city, and it lights up on a map.
3. On your turn you tell the AI one thing to add: balloons, a marching band, falling snow.
4. The AI writes real code into the live page. A real browser then checks the page: does it load, is it fast, can the sign still be read?
5. If the check fails, the page **bursts**. The whole computer is restored from a checkpoint in about 3 seconds, and proven clean.

**If the AI cannot be reached** (no allowance left, no answer), the party does not stop. The house builds the wish from its own party box: hand-written pictures and moves, chosen by the words of the wish. The screen says "the house built this". The same check still decides a burst.

## The guest book

Some people do not always remember who came last time. So the big screen does the remembering, kindly:

> 👋 **Maya** is back! Granddaughter, from Pune. Last time: "Happy Birthday Rose". Maya brought "a snowman wearing sunglasses".

A guest can say who they are when they join. The next time, a first name is enough. The host can ask the book things like "who brought the snowman?". It keeps a first name, what the guest says they are, a city and what they asked for. No family names, no addresses, no photos, nothing about health. One button wipes it.

When no party is on, the AI plays alone on a Christmas tree, one decoration every 15 minutes.

![The host screen during a birthday party](docs/birthday-host.jpg)

## Why this needs Sprites

- **Whole-computer rewind.** The AI may write files and run commands, not only HTML. A checkpoint puts the whole machine back, and a file fingerprint proves it.
- **Two Sprites, no keys.** The *Tree* serves the page that gets wrecked. It has no keys, no connectors and no internet. The *Keeper* runs the agent and controls the Tree through Sprite grants. No Fly token is on either Sprite.
- **Connectors.** The model is reached through the Ollama connector, so the key never sits on a Sprite. A Pinecone memory is written but not switched on yet.
- **Sleep and schedule.** Both Sprites sleep when idle. A Sprite automation wakes the Keeper for each turn.

## What is in this repository

| Folder | What it is |
|---|---|
| `tree/` | The page that gets decorated, and the small tool that applies one decoration |
| `keeper/turn.py` | One turn: ask the AI, apply, check, burst and rewind |
| `keeper/decorators.py` | Asks the AI for one decoration, through the Ollama connector |
| `keeper/housekit.py` | The house's party box: builds a wish with no AI, when the AI cannot be reached |
| `keeper/check.py` | The check, in a real headless browser |
| `keeper/room.py`, `keeper/pages/` | The party room, the phone page and the host screen |
| `keeper/pages/qr.js`, `sound.js` | A small QR code maker and the game sounds. No libraries, no audio files |
| `keeper/pages/look.css` | The look of every screen |
| `keeper/places.py` | A typed city becomes a spot on the map |
| `keeper/guests.py` | The guest book: who came, who they are, what they brought |
| `keeper/memory.py` | The Pinecone memory, for decorations and for people (not live yet) |
| `keeper/*test.py` | Tests that run on the real Sprites, with the real AI when it can be reached |
| `scripts/` | Small `curl` scripts that drive Sprites through the Sprites API |

## Known limits, said plainly

- No real phone has played yet. All tests so far use pretend phones on the Keeper.
- A burst clears the whole round. Going back only one step is not built yet.
- The check looks at one screen size (1280 by 720).
- The Pinecone memory has never run against Pinecone.

## Built with AI help

This project is built during Hack-mas with Claude Code as the coding assistant.
