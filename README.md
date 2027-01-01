# Burst

**Decorate a web page with your friends until it breaks. Then its whole computer goes back in time.**

### [▶ Play it now](https://burst-keeper-bizim.sprites.app) (no sign-up)

Source: [github.com/N-45div/Burst](https://github.com/N-45div/Burst)

![The public page on a computer, and on a phone just after a burst](docs/show-page.jpg)

*The public page on 31 Dec, played by one of our own tests. On the computer it still holds. On the phone it has just burst, and its computer is back.*

Burst is a **personal party agent**. It does the work around a party for the host:

- **Before:** the host gives it one chore, like "Get the page ready for Maya's birthday. Ben and Rose are coming too." It decorates the page by itself, with something each person likes.
- **During:** friends join from their own phones with a 4-letter code and no account. They take turns adding decorations. When the sign (the big words on the page) is covered or the page gets too slow, it bursts, and **whoever broke it wins the round**.
- **After each burst:** the computer the page runs on, a Fly.io Sprite, goes back to its checkpoint in about 3 seconds. A fingerprint of its files proves it.

![Six moments from our AI test rounds, three of them bursts](docs/model-rounds.jpg)

*Written by AI models in our test rounds on 26 Dec. Every decoration here is code that a model wrote into the live page. The AI's allowance ran out on 28 Dec. While it is out, Burst's own hand-written party box builds the decorations, and the page says so. A stranger on the public page can ask the AI for one of six ideas when it is back. [What is not real yet](#what-is-not-real-yet).*

Burst is an entry for the Fly.io [Hack-mas](https://fly.io/hackmas/) (26 Dec 2026 to 1 Jan 2027). It lives on two Fly.io Sprites and uses three Sprites connectors: Ollama, Pinecone and Deepgram. [Why it needs Sprites](#why-this-needs-sprites).

## Try it: two minutes, no sign-up

1. **Break the page.** Press "Add a decoration" again and again, until too much of the sign is covered. It usually takes 4 or 5. Then watch the whole computer go back in time.
2. **Give it a chore.** Press "Get the page ready for Maya's birthday". It works alone for about half a minute, then you open the gifts it wrapped.
3. **See and hear a party.** Look at the pictures under "What a party looks like", then press "Hear the big screen".

Are the buttons grey? Right after your own press that is normal: wait a few seconds. If they stay grey, a party is on, or somebody else is using the page. The page says which.

On our live copy the host is us. So you can break the page and try a ready-made chore there, but not open a room of your own or ask the guest book. The host's sign-in is at [/host](https://burst-keeper-bizim.sprites.app/host): anyone can look, only the host gets in. [Set it up yourself](#set-it-up-yourself) to be the host.

| What it uses | What for | Where in the code |
|---|---|---|
| **Fly.io Sprites** | Two. The **Tree** holds the party page, gets wrecked and goes back to a checkpoint. The **Keeper** runs the agent and checks the page. Neither one holds a partner key. | [turn.py](keeper/turn.py), [chore.py](keeper/chore.py) |
| **Ollama** (connector) | The AI. It writes decorations as code when it can be reached. Grok is used when that custom API is connected, else Ollama. It is also built to plan the host's chores, but that part has only been tried with a pretend AI | [decorators.py](keeper/decorators.py), [chore.py](keeper/chore.py) |
| **Pinecone** (connector) | The guest book answers by meaning: "who brought something cold?" finds the snowman | [memory.py](keeper/memory.py) |
| **Deepgram** (connector) | The big screen speaks, with captions. A guest can say a wish instead of typing it | [voice.py](keeper/voice.py) |
| **WorkOS** | Only the host signs in. No WorkOS secret is stored anywhere | [signin.py](keeper/signin.py) |

### What is not real yet

- **A stranger on the public page picks one of six ideas.** The AI writes that decoration when it can be reached, up to 40 times a UTC day. After that, or when the AI is away, the house builds it from its own party box. A stranger never types free words onto the page. The public chores are still planned and built by the house. The check, the burst and the rewind are real.
- **No real party has been played.** Every guest so far is made up and played by our own tests. The public page calls them "a test guest".
- **The host's AI ran out of allowance on 28 Dec, and a check on 1 Jan still found it used up.** Before that it wrote the decorations as real code: in its first night alone it took 55 turns, and 8 of them broke the page. Chores were built later, so the AI's part in a chore has only been tried with a pretend AI. Until the allowance is back, the house does the host's work and the visitors' hits too, and the page says so.
- **"Make it real", a button on each gift, is a rehearsal.** The shops are real places on a map, but no shop is contacted. The payment goes to Burst's own practice till, not to a payment company.

## How it is built

```text
Phones, TV and public visitors
              |
        Keeper Sprite
   Host, memory, score, checks
   Ollama · Pinecone · Deepgram
              |
    Four named service grants
              |
         Tree Sprite
    Private website and files
    No keys · Internet denied
              |
       Checkpoint restore
```

The Keeper's page is public; the Tree it shows stays private, and the Keeper passes its page on. The host screen (`/host`) needs the host's WorkOS sign-in or the secret host link. This README says what works today. The notes, day by day, are in [PLAN.md](PLAN.md).

## Give it a chore

![Burst in the middle of a chore, just after a mistake was taken back (a test, with made-up guests)](docs/host-chore.jpg)

*The host's own screen, in the middle of a chore. A decoration hid the sign, so the whole computer went back to its checkpoint in 2.3 seconds. This is a test, and the guests are made up.*

The host types a chore in plain words, for now or for tomorrow at 7 in the morning. Then Burst does this, with nobody watching:

1. **It looks at the taste cards.** One small card for each person: what they like, what to keep away from them, and how they play ("goes big: broke the page 2 of 2 times"). Nothing on a card is guessed. It is counted from what the person brought to earlier parties, or it is what the host said. "She loves tigers" in a chore goes on Maya's card, and is still there next time. When a chore names nobody, Pinecone looks for the closest thing in the guest book by meaning.
2. **It writes its own to-do list,** with something for each person it is about.
3. **It does the list on the Tree,** one step at a time. Only the real check can tick a decoration, never the AI's word. If a decoration hides the sign or slows the page down, the whole Tree Sprite goes back to its checkpoint, the parts that passed go on again, and that one is tried again, smaller. After three tries it is left out, and the report says so.
4. **It wraps a gift for each person,** eight at most. A birthday gets a cake, somebody who loves an animal gets it as a pet, and everyone else gets a cookie of the thing they love. Each gift is checked against its owner's card before it is wrapped, and has its own secret link. You tap the box and it bursts open.
5. **It reports back:** how long it took, what broke, what it left out. It keeps the finished page and puts the Tree back.

The host can send the page and the gifts, and sees who opened theirs. Or the host opens a party on that page: when Ben joins, Ben's gift is on Ben's phone.

A chore that is cut off goes on from its last ticked step, because the list is on the Keeper and nothing of it is only on the Tree. A party always comes first: the chore lets go, waits, and finishes afterwards.

**What the AI does here.** When its allowance is there, the AI plans the chore, chooses the gifts (only from what is really on the card) and writes the code of each decoration, and hears why a try broke the page. Its allowance has been used up since 28 Dec, so today the house does all of that with plain rules, and the screens say so. Chores were built after that day: the AI's part in them has only been tried with a pretend AI. The chore's own words go to the AI, and what the people in it like. Burst does not tell the AI whose taste it is, unless the host typed that name in the chore. A wish is sent as it was typed, so a name inside a wish goes with it.

**The gifts are on a screen.** Nothing is bought, and nothing is sent to anybody's house.

**"Make it real" is a rehearsal of the next step.** Every gift has that button. Burst looks at the map of the person's own city, picks up to three real shops that could make it (small ones before chains), and writes what the host could say to them, with the foods to leave out ("Please, no nuts."). Anything on the card that it does not take for a food is shown to the host, not to the shop. When Burst notices a warning about food in the chore, the host's own sentence is shown next to the words. It does not know every way to say it, so a person must check the words before anything goes to a shop. The host picks a shop, sets a limit, and says yes. Then a **test** payment goes through. Every screen of it says "Test: nothing is ordered", because that is true: no real money can move, no shop is contacted, and no order exists. The host can copy the words and ask the shop themselves.

- The agent proposes, a person decides. Burst never picks the limit and never says yes.
- The amount is the host's limit, not a price. It is in the money of that city (rupees in Pune, pounds in Leeds). The map knows no prices, and it does not know what a shop sells today.
- The test payment runs through Burst's own practice till. For shops in India the code can also use Razorpay’s test mode, through Fly's connector for custom APIs, so the key would stay with Fly. It first asks Razorpay something that only a test key is refused, and it works with no other key. **That path has only been tried with a pretend Razorpay, not yet with a real test key.**
- The map gets a spot rounded to about 10 km and the kind of shop, never a name or an address. Burst would send Razorpay an amount, a random number and a line that says it is a test, but no name. Razorpay's own test page then asks whoever pays for a phone and an email. Those go to Razorpay, not to Burst.
- Shops come from OpenStreetMap, © OpenStreetMap contributors, through the free Overpass service of private.coffee, with overpass-api.de as a backup. The answers are kept for 30 days, so one city is asked for once.
- A visitor on the public page can try it for the made-up people. Those shops are real too, and nothing a visitor chooses is kept.

**Nobody peeks.** While Burst works on the host's chore, the public page shows a wrapped box instead of the live page. Only the host's screen sees it, until the host sends the link or opens a party on it.

**On the public page** anybody can press one of three ready-made chores. They are about three made-up people, are always planned and built by the house, cost nothing, and never open the real guest book.

## How a party works

1. The host opens a room and types what the party celebrates: "Happy Birthday Maya", "Happy New Year". Those words go on the page.
2. Friends join on their phones: scan the QR code, open the invite link, or type the 4-letter code. They can add their city, and it lights up on a map.
3. On your turn you tell the AI one thing to add: balloons, a marching band, falling snow.
4. The AI writes real code into the live page. A real browser then checks the page: does it load, is it fast, can the sign still be read (at least 70% of its letters must show), is it made only of its own things?
5. If the check fails, the page **bursts**, and the one whose wish broke it wins the round. The Tree's Sprite is restored from a checkpoint in about 3 seconds. Then its page files and its attic are checked against the clean copy. The big screen and the public page show it happen: "Going back in time" with a running clock and the photo of the page as it burst, then "Back in 3.1 s" and the fingerprint that proves it.

**If the AI cannot be reached** (no allowance left, no answer), the party does not stop. The house builds the wish from its own party box: hand-written pictures and moves, chosen by the words of the wish. The screen says "the house built this". The same check still decides a burst. While the AI's allowance is used up, the public page says so next to the chores and in the footer, all the time.

**A burst is never faked.** A Sprite that was asleep takes a few seconds to wake. So the Keeper waits for the Tree's page to answer before it adds a decoration. If the check could not load the page at all, it looks once more after the Tree answers. A page that still cannot be checked does not count: nobody wins, and the page is put back as it was. If even that cannot be done, the whole Tree goes back to the start of the round, still with no winner.

## Why this needs Sprites

- **Whole-computer rewind.** Every hit leaves some mess outside the page: scraps of wrapping paper, real files in the Tree's attic folder, more with every hit. Burst leaves these scraps on purpose, so there is always something outside the page to take back. Git could put the page back; a checkpoint puts the whole machine back (its files come back and its services start again). A fingerprint of the page's files and of the attic proves each rewind, and the burst card says how many files outside the page the rewind took away. The self-test also runs a command on the Tree that leaves a file outside the page's folder, and checks that the rewind takes it away. The AI itself only writes the page: it is never given a shell on the Tree. At 06:24 UTC on 31 Dec the public score held the last 50 of 112 bursts, the ones in our own tests too. It keeps only the newest entries, so the numbers move on. All 50 were restored, in 2.6 s at the median (2.3 s fastest, 3.7 s slowest). One of them, round 144, was not a fair burst: the Tree was only still waking up. Since 30 Dec a page that could not be loaded no longer counts.
- **Two Sprites, no keys.** The *Tree* serves the page that gets wrecked. It has no keys, no connectors and no internet. The *Keeper* runs the agent and controls the Tree through four service grants (`sprite.exec`, `sprite.checkpoint`, `sprite.restore` and `http`). Neither Sprite holds a partner key or a Fly token; the Keeper keeps only its own host link and the hashes of sign-ins.
- **Where AI-written code runs.** On the Tree, in a sandboxed frame in each viewer's browser, and in the check's browser on the Keeper. That browser may load the Tree's own address and nothing else. A page that asks any other address for a picture, a script or a new page **bursts**, because a viewer's browser would not refuse it. The self-test has a page that tries to leave, and proves it cannot and that it bursts.
- **Connectors.** The model is reached through the Ollama connector, so the key never sits on a Sprite. The Pinecone memory and the Deepgram voice go through their connectors too, so no Sprite holds any of those keys.
- **The host signs in with WorkOS, and no secret is on the Sprite for that either.** Guests never sign in. The host does, because the host screen controls the guest book. The Keeper uses WorkOS AuthKit with PKCE. Each sign-in makes a one-time random secret. The sign-in link carries only its hash; the browser keeps the secret in a short cookie, and the Keeper sends it to WorkOS once, when it trades the code. So no WorkOS client secret is needed: the Keeper holds the public Client ID and nothing else. Setup prints a one-time claim link: whoever signs in with it, within 30 minutes, becomes the host, and after that nobody else can, unless the owner resets it on the Keeper. Each browser keeps its own sign-in in a short cookie, so strangers starting sign-ins fill nothing on the Keeper. WorkOS asks for the password at every sign-in, because the host screen is often a shared TV.
- **Sleep and schedule.** Both Sprites sleep when idle. A Sprite automation wakes the Keeper for a lone turn every 15 minutes. One turn runs at a time, under a lock the system lets go of when the turn ends.

## No room code? Play alone

A visitor who is alone can break the page too. The big button at the top adds a decoration for you. Beside the live page you can choose one of six yourself, and see the last real burst: its photo, why it burst, how fast the Tree came back, and the fingerprint of its files. The AI writes each one when it can; else the house. Keep going until the page bursts and the computer goes back in time. A visitor may ask the AI at most 40 times a UTC day, and no words typed by a stranger ever reach the page.

When a page bursts, the last version that survived is kept. The burst card links to it, so the people who built it can keep it.

## The guest book

Some people do not always remember who came last time. So the big screen does the remembering, kindly:

> 👋 **Maya** is back! Granddaughter, from Pune. Last time: "Happy Birthday Rose". Maya brought "a snowman wearing sunglasses".

A guest can say who they are when they join. The next time, a first name is enough. The host can ask the book things like "who brought the snowman?" or "who came last time?".

**Pinecone finds the answer by meaning.** Each moment of a party (who came, who they are, from where, what they asked for and what was built) is saved as one sentence in a Pinecone index through the Sprites connector. Pinecone searches it by words and by meaning at once, so "who brought something cold?" finds the snowman. The closest answer is shown first, the others smaller. If Pinecone does not answer in time, the book answers by matching words and says so. A second shelf remembers the decorations of the Tree's own turns, when no party is on, and whether they burst (not the public page's visitor hits, and never a party guest's wish); before a wish, a guest's phone can ask it for the closest things the Tree has seen, and how many of those burst.

What it asks for: a first name, what the guest says they are, a city, and it keeps what they asked for. It also keeps the party's sign words, the day, what was built, whether it broke the page, and what the host said a person likes or does not like. The taste cards are made from exactly that. Only the host sees them, never while a party is on the screen, and the host can take back anything they said. A second guest with a name already in the room ("Maya 2") is someone else: the book is not asked about them, and nothing of theirs is written under the first Maya's name. It never asks for a family name, an address or a photo, and it never asks a guest about health. The host can write that somebody cannot eat a food. Burst may ask the host to say that more clearly, and keeps it on that person's card ("no nuts") until the host takes it back or wipes the book. It keeps only the first word of the name, and no city with numbers in it. It cannot check everything people type.

A guest's name is shown only inside the party room. The public page says "a guest asked". Only the host can ask the book. One button wipes it (close the room first), with the taste cards, the host's chores, their finished pages and the gifts, and the same button takes the guests' wishes, photos, kept pages and the party's sign words out of the public hit list. If that is cut off halfway, the next turn outside a party finishes it, always before a new party starts. When a party ends, its page comes off the live page: nobody else adds to it.

When no party is on and there is no chore to do, the Christmas tree gets one decoration every 15 minutes. While the AI has allowance, it builds one of them an hour and the house builds the others, so the allowance is kept for chores and parties. The AI is asked at most 150 times a day in all; after that the house builds everything until the next day. Of those, a stranger on the public page may ask at most 40. The footer of the public page says how many of today's turns the AI built, or that its allowance has run out.

## The voice (Deepgram)

![The big screen greets a guest, in our own test, with made-up guests](docs/party-voice.jpg)

A party screen is hard for some guests: small text across a room, a phone keyboard, tired eyes. So Burst talks and listens, with Deepgram through the Sprites connector:

- **The big screen speaks.** It greets each guest, with who they are ("Say hello to Ada, the granddaughter from Pune!", "Ben is back, the neighbour! Last time, on 28 December, Ben brought a snowman."), says each wish while it is built ("Ada from Pune wishes for falling snow!"), how it ended and whose turn it is now ("Boom! Ada's wish burst the page. Ada wins the round! The whole computer went back in time in 3 seconds. Ben, your turn!"). Every line is also written on the screen as a big caption, sound or no sound, for anyone who cannot hear it. What a guest typed as who they are is said with care: "her daughter" becomes "the daughter", and an answer that is not a relation (a name alone, "me", "nobody") is left out, so only the name and the town are said.
- **The phone helps too.** It stays awake while the guest is in the room, buzzes when it is their turn, and a screen reader hears the turn and the result.
- **Say your wish.** On their turn, a guest can tap the microphone and say the wish instead of typing it. The words come back into the wish box to check and change. Nothing goes onto the page by voice alone.
- **The party recap.** One button on the host screen says the party so far: who came and from where, how many wishes, who burst it, and how fast the Tree's Sprite went back in time. It is made from the Keeper's own score, with no AI.

The voice is Deepgram's newest, Flux TTS (`/v2/speak`, the featured voice `flux-sienna-en`); the ear is Nova-3 (`/v1/listen`). Both go through the connector, so the Deepgram key is never on a Sprite.

What it keeps: Burst keeps no recording, ever, and writes no words that were said or heard into its logs. The last 40 spoken lines stay in the Keeper's memory, for the party only, so a line said again is free; they are gone when the party ends or the guest book is wiped. What Deepgram itself keeps is Deepgram's rules; Burst leaves Deepgram's model-improvement setting (`mip_opt_out`) at its default, because Deepgram says turning it off changes the price. Guests are told on the join page that the big screen may say their name, who they are to the host, their city and their wish, and that the voice is Deepgram's.

<details>
<summary><b>What the voice costs, and who can make it work</b></summary>

Only the host screen (signed in, or opened with the host's secret link) can make Burst speak, and only the guest whose turn it is can send a recording. The Keeper checks that before it takes in the recording, so nobody else can make it take in a big upload, and it takes in two at most at once. The public page cannot reach either: its "Hear the big screen" button plays three lines that were made once, with made-up guests. While its sound is off, the screen asks for the words only, which cost nothing. Each line is made from what the room knows (no screen can make it say other words), and a line is paid for once per party. A guest gets 12 recordings a party (counted by name), a party 80 recordings and 12,000 spoken characters, and a day has a budget of 25,000 spoken characters (a line that would go past it is not said), 200 recordings and 20 minutes of listening. Before a recording is sent, it is counted at the longest a phone's recording of that size could be; afterwards the count is put right with what Deepgram heard. (A strange recording made by hand could go past the day's budget once: one that lasts over 30 seconds, or that Deepgram is too slow to hear, closes the day's listening.) When Deepgram says no (no credit, too many calls), the voice rests for 15 minutes and the party carries on in text.

</details>

## What is in this repository

| Folder | What it is |
|---|---|
| `tree/` | The page that gets decorated, and the small tool that applies one decoration |
| `keeper/turn.py` | One turn: ask the AI, apply, check, burst and rewind |
| `keeper/chore.py` | A chore: the to-do list, its steps on the Tree, going on after a cut, and the report |
| `keeper/taste.py` | The taste cards: what each person likes, from the guest book and from the host's own words |
| `keeper/gifts.py`, `keeper/pages/gift.html` | The gifts: the right cake, cookie or pet for each person, each with its own page |
| `keeper/real.py`, `keeper/pages/real.js` | "Make it real": real shops from the map, the host's limit and yes, and a payment that is only a test |
| `keeper/decorators.py` | Asks the AI for one decoration (the page only, never a shell), through a connector: Grok when it is connected, else Ollama |
| `keeper/housekit.py` | The house's party box: builds a wish with no AI, when the AI cannot be reached |
| `keeper/check.py` | The check, in a real headless browser |
| `keeper/room.py`, `keeper/pages/` | The party room, the phone page and the host screen |
| `keeper/web.py` | The web server on port 8080: the show page, `/play`, `/host` and the `/tree/` pass-through |
| `keeper/visitors.py` | The corner of the show page where a visitor with no room code can hit it, with one of six ideas |
| `keeper/pages/qr.js`, `sound.js`, `rewind.js`, `chore.js` | A small QR code maker, the game sounds (no libraries, no audio files), the rewind panel over the live page, and Burst's face with its to-do list |
| `keeper/pages/look.css` | The look of every screen |
| `keeper/places.py` | A typed city becomes a spot on the map |
| `keeper/guests.py` | The guest book: who came, who they are, what they brought |
| `keeper/memory.py` | The Pinecone memory: one shelf for decorations, one for the guest book (wiped with it), one for test guests |
| `keeper/signin.py` | The host's WorkOS sign-in, with PKCE, so no WorkOS secret is stored anywhere |
| `keeper/voice.py` | The voice, through the Deepgram connector: the big screen speaks, a guest's spoken wish becomes words, with caps and a day's budget |
| `keeper/samples.py` | Makes the three voice samples for the public page, once, with made-up guests |
| `keeper/proc.py` | Tells whether a test that set real files aside is still running (its number and its start time) |
| `keeper/*test.py` | Tests that run on the real Sprites, with the real AI when it can be reached. `selftest.py` breaks the page on purpose. `wipetest.py` runs anywhere, with a pretend Pinecone, and so does the first part of `choretest.py`, with a pretend Tree |
| `scripts/` | Small `curl` scripts that drive Sprites through the Sprites API |

## Set it up yourself

<details>
<summary><b>The 13 steps</b></summary>

These are the calls that set up the live one. They were run once, by hand. Nobody has replayed them from zero yet.

1. Clone [github.com/N-45div/Burst](https://github.com/N-45div/Burst). Put a Sprites token in `.env` (see `scripts/sp.sh`). It stays on your own computer. No token goes onto a Sprite.
2. Make the two Sprites and label them:
   `bash scripts/sp.sh POST /sprites '{"name":"burst-tree"}'`, the same for `burst-keeper`, then
   `bash scripts/sp.sh PUT /sprites/burst-tree '{"labels":["tree"]}'` and `bash scripts/sp.sh PUT /sprites/burst-keeper '{"labels":["keeper"]}'`.
3. Copy the code: `bash scripts/push.sh burst-tree tree /home/sprite/tree` and `bash scripts/push.sh burst-keeper keeper /home/sprite/keeper`.
4. Register the two web servers:
   `bash scripts/sp.sh PUT /sprites/burst-tree/services/http '{"endpoint":{"port":8080,"protocol":"http"},"process":{"argv":["python3","-m","http.server","8080","--bind","0.0.0.0","--directory","/home/sprite/tree/site"]}}'`
   `bash scripts/sp.sh PUT /sprites/burst-keeper/services/http '{"endpoint":{"port":8080,"protocol":"http"},"process":{"argv":["/bin/sh","-lc","cd /home/sprite/keeper && exec python3 web.py"]}}'`
5. Let the Keeper drive the Tree. Four grants, one for each of `sprite.exec`, `sprite.checkpoint`, `sprite.restore` and `http` (the same call four times, with the `id` and `service_name` changed):
   `bash scripts/sp.sh POST /service-grants '{"id":"keeper-tree","service_name":"sprite.exec","source":{"labels_all":["keeper"]},"target":{"labels_all":["tree"]}}'`
6. Cut the Tree off from the internet: `bash scripts/sp.sh POST /sprites/burst-tree/policy/network '{"rules":[{"domain":"*","action":"deny"}]}'`
7. Give the Keeper its browser: `bash scripts/ex.sh burst-keeper "pip install --quiet playwright pillow && playwright install --with-deps chromium" 600000`
8. In the Fly dashboard, add the Ollama, Pinecone and Deepgram connectors for Sprites whose name starts with `burst-keeper`. Each key is typed into Fly's form and nowhere else. Then make the voice samples once: `bash scripts/ex.sh burst-keeper "cd /home/sprite/keeper && python3 samples.py"`.
9. Make the Pinecone index once: `bash scripts/ex.sh burst-keeper "cd /home/sprite/keeper && python3 memory.py setup"`. Make the Keeper's address public, so phones and WorkOS can reach it: `bash scripts/sp.sh PUT /sprites/burst-keeper '{"url_settings":{"auth":"public"}}'`.
10. Make the first clean checkpoint and play one turn: `bash scripts/ex.sh burst-keeper "cd /home/sprite/keeper && python3 turn.py" 300000`
11. The schedule, one lone turn every 15 minutes:
    `bash scripts/ex.sh burst-keeper "sprite-env automation create turn --cron '*/15 * * * *' --exec --timeout 300 --after sleep_if_woken -- /bin/sh -lc 'cd /home/sprite/keeper && python3 turn.py >> data/turn.log 2>&1'"`
12. The host's secret link: `bash scripts/hostlink.sh https://YOUR-KEEPER-ADDRESS` (it prints the link; never paste it anywhere public).
13. Host sign-in (optional). Make a free WorkOS account and use its **staging** environment (no card needed). Take the Client ID from Applications, then:
    `bash scripts/ex.sh burst-keeper "cd /home/sprite/keeper && python3 signin.py setup CLIENT_ID https://YOUR-KEEPER-ADDRESS"`
    It prints the three addresses to add in WorkOS (Applications, Default app, Redirects), and a one-time claim link. Open the claim link within 30 minutes and sign in: that makes you the host. Then turn sign-up off in WorkOS. `python3 signin.py reset-host` ends every host cookie and prints a new claim link.

</details>

## Known limits, said plainly

- No real phone has played yet, and no real party. All tests so far use pretend phones on the Keeper, and their guests are marked as test guests in the score. The hits our tests made as a visitor are marked only since 31 Dec, 06:00 UTC.
- A burst clears the whole round. Going back only one step is not built yet. The last page that survived is kept as a page to look at.
- The house's party box knows English words only, and the same wish always looks the same. The spoken "who you are" line knows English family words only; other words are said as typed.
- When the house plans a chore, it reads English words by plain rules: who, which occasion, what they love. It says so when it has no picture for a word, and it turns down a chore that has nothing to do with a page. A person is known by their first name, so two different Bens share one card. An allergy that is written in an unusual way may not be understood. Burst asks about many of these, but not all. So write it plainly ("Maya is allergic to peanuts"), and always read the words before sending them to a shop. When it is not clear who "she" or "he" is, the wish goes on the page but on nobody's card, and the note says so.
- "Make it real" is a test from end to end. The shops come from a map that people edit by hand, so a shop may be closed or gone, and Burst has not talked to any of them. Buying for real would need a street address and a phone number, and Burst promises never to ask for an address.
- A gift is for whoever has its link, or joins the party under that first name. Burst does not check who that is.
- The check looks at one screen size (1280 by 720).
- The check looks at a page for about 4 seconds. A page that waits longer and then sends its own frame to another address is not caught. It can load nothing from there into the party's page: every viewer's browser is told to load the page's own files only. That limit was tried in Chromium, not in Safari or Firefox.
- While a wish is being checked, the open `/tree/` view already shows it for a few seconds. The big screen and the phones load the live view again only when the turn has finished.
- Wrong room codes, and sign-in tries, are counted for each caller because Fly's proxy tells the Keeper who is calling (the `Fly-Client-IP` header). Checked on the public page on 30 Dec: `/api/show` says `caller_seen: true`. Without that header there would be one shared limit.
- A wish that is still being built at the moment a party runs out of time is not written in the guest book.
- Pinecone answers by meaning, so a question always gets its closest few moments, even when none is a good match.
- The host sign-in was tested with a stand-in WorkOS on the Keeper, which checks the PKCE secret the way WorkOS does, and then once for real: on 29 Dec the owner signed in through the real WorkOS (staging, with Google) and landed on the host screen. The real WorkOS took the code trade with no secret, as its reference says. Self sign-up is now off in WorkOS.
- While a sign-in test runs, the real sign-in settings are set aside, so the host signs in with the secret link for those two minutes. The same link is the way in if someone floods the sign-in.

## Built with AI help

This project was built during Hack-mas with Claude Code as the coding assistant.

## Licence

The code is under the [MIT licence](LICENSE): use it, change it, share it, and keep the notice. The shops that "Make it real" shows are not part of it. They come from OpenStreetMap while Burst runs, © OpenStreetMap contributors, under [their own licence](https://www.openstreetmap.org/copyright).
