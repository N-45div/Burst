"""The house's party box: decorations with no AI. Runs ON THE KEEPER.

When the AI cannot be reached (no connector, no allowance left, no answer), a wish is still built.
This file turns a friend's words into a decoration with hand-written rules:

  - words such as "snowman" or "balloons" choose the pictures,
  - words such as "falling" or "parade" choose how they move,
  - every hit of a round is bolder than the one before: more of it, bigger, and from the
    third hit on, in front of everything.

Nothing here decides a burst. The same real check judges the page, so a round still ends
only when the page really breaks.

Usage: python3 housekit.py "a snowman wearing sunglasses" [hit number]
"""
import hashlib
import html
import json
import random
import re
import sys
import unicodedata

# word -> picture. Two-word names are looked for first.
PICTURES = {
    # animals
    "cat": "\U0001F431", "kitten": "\U0001F431", "dog": "\U0001F436", "puppy": "\U0001F436", "unicorn": "\U0001F984",
    "horse": "\U0001F434", "pony": "\U0001F434", "cow": "\U0001F42E", "pig": "\U0001F437", "sheep": "\U0001F411",
    "goat": "\U0001F410", "chicken": "\U0001F414", "hen": "\U0001F414", "rooster": "\U0001F413", "duck": "\U0001F986",
    "penguin": "\U0001F427", "bird": "\U0001F426", "owl": "\U0001F989", "eagle": "\U0001F985", "parrot": "\U0001F99C",
    "flamingo": "\U0001F9A9", "peacock": "\U0001F99A", "fish": "\U0001F41F", "shark": "\U0001F988", "whale": "\U0001F433",
    "dolphin": "\U0001F42C", "octopus": "\U0001F419", "crab": "\U0001F980", "turtle": "\U0001F422", "frog": "\U0001F438",
    "snake": "\U0001F40D", "dragon": "\U0001F409", "dinosaur": "\U0001F996", "dino": "\U0001F996", "monkey": "\U0001F435",
    "gorilla": "\U0001F98D", "elephant": "\U0001F418", "lion": "\U0001F981", "tiger": "\U0001F42F", "bear": "\U0001F43B",
    "panda": "\U0001F43C", "koala": "\U0001F428", "rabbit": "\U0001F430", "bunny": "\U0001F430", "mouse": "\U0001F42D",
    "fox": "\U0001F98A", "wolf": "\U0001F43A", "deer": "\U0001F98C", "reindeer": "\U0001F98C", "camel": "\U0001F42B",
    "giraffe": "\U0001F992", "zebra": "\U0001F993", "bee": "\U0001F41D", "butterfly": "\U0001F98B", "ladybug": "\U0001F41E",
    "snail": "\U0001F40C", "bat": "\U0001F987", "llama": "\U0001F999", "hedgehog": "\U0001F994", "kangaroo": "\U0001F998",
    # sky and garden
    "snow": "\u2744\uFE0F", "snowflake": "\u2744\uFE0F", "blizzard": "\u2744\uFE0F", "snowman": "\u26C4", "rain": "\U0001F4A7",
    "cloud": "\u2601\uFE0F", "sun": "\u2600\uFE0F", "sunshine": "\u2600\uFE0F", "moon": "\U0001F319", "star": "\u2B50",
    "sparkle": "\u2728", "glitter": "\u2728", "rainbow": "\U0001F308", "lightning": "\u26A1", "fire": "\U0001F525",
    "flame": "\U0001F525", "flower": "\U0001F338", "blossom": "\U0001F338", "rose": "\U0001F339", "sunflower": "\U0001F33B",
    "tulip": "\U0001F337", "jasmine": "\U0001F33C", "daisy": "\U0001F33C", "marigold": "\U0001F33C", "lily": "\U0001F338", "lotus": "\U0001F338", "tree": "\U0001F333", "palm": "\U0001F334", "cactus": "\U0001F335", "leaf": "\U0001F342",
    "mushroom": "\U0001F344", "wave": "\U0001F30A", "ocean": "\U0001F30A", "sea": "\U0001F30A", "volcano": "\U0001F30B",
    "planet": "\U0001FA90", "earth": "\U0001F30D", "world": "\U0001F30D", "globe": "\U0001F30D", "comet": "\u2604\uFE0F",
    # party things
    "balloon": "\U0001F388", "confetti": "\U0001F38A", "party": "\U0001F389", "popper": "\U0001F389", "gift": "\U0001F381",
    "present": "\U0001F381", "cake": "\U0001F382", "cupcake": "\U0001F9C1", "candle": "\U0001F56F\uFE0F",
    "firework": "\U0001F386", "diyas": "\U0001FA94", "sparkler": "\U0001F387", "disco": "\U0001FAA9", "mirrorball": "\U0001FAA9",
    "crown": "\U0001F451", "ribbon": "\U0001F380", "bow": "\U0001F380", "medal": "\U0001F3C5", "trophy": "\U0001F3C6",
    "lantern": "\U0001F3EE", "pinata": "\U0001FA85", "bell": "\U0001F514", "music": "\U0001F3B5", "song": "\U0001F3B5",
    "note": "\U0001F3B5", "band": "\U0001F941", "drum": "\U0001F941", "guitar": "\U0001F3B8", "trumpet": "\U0001F3BA",
    "saxophone": "\U0001F3B7", "violin": "\U0001F3BB", "piano": "\U0001F3B9", "microphone": "\U0001F3A4",
    "karaoke": "\U0001F3A4", "dancer": "\U0001F483", "clown": "\U0001F921", "magic": "\U0001FA84", "wand": "\U0001FA84",
    "kite": "\U0001FA81", "dice": "\U0001F3B2", "bubble": "\U0001FAE7",
    # winter and Christmas
    "santa": "\U0001F385", "elf": "\U0001F9DD", "bauble": "\U0001F534", "ornament": "\U0001F534", "stocking": "\U0001F9E6",
    "sleigh": "\U0001F6F7", "sled": "\U0001F6F7", "gingerbread": "\U0001F36A", "candy": "\U0001F36C", "lollipop": "\U0001F36D",
    "chocolate": "\U0001F36B", "angel": "\U0001F47C", "mitten": "\U0001F9E4", "scarf": "\U0001F9E3", "ice": "\U0001F9CA",
    # food and drink
    "pizza": "\U0001F355", "burger": "\U0001F354", "fries": "\U0001F35F", "taco": "\U0001F32E", "popcorn": "\U0001F37F",
    "donut": "\U0001F369", "doughnut": "\U0001F369", "cookie": "\U0001F36A", "biscuit": "\U0001F36A", "pie": "\U0001F967",
    "bread": "\U0001F35E", "cheese": "\U0001F9C0", "egg": "\U0001F95A", "noodle": "\U0001F35C", "ramen": "\U0001F35C",
    "sushi": "\U0001F363", "curry": "\U0001F35B", "dumpling": "\U0001F95F", "samosa": "\U0001F95F", "mango": "\U0001F96D",
    "banana": "\U0001F34C", "apple": "\U0001F34E", "orange": "\U0001F34A", "lemon": "\U0001F34B", "strawberry": "\U0001F353",
    "cherry": "\U0001F352", "grape": "\U0001F347", "watermelon": "\U0001F349", "pineapple": "\U0001F34D",
    "coconut": "\U0001F965", "avocado": "\U0001F951", "carrot": "\U0001F955", "corn": "\U0001F33D", "chilli": "\U0001F336\uFE0F",
    "tea": "\U0001F375", "chai": "\U0001F375", "coffee": "\u2615", "milk": "\U0001F95B", "champagne": "\U0001F37E",
    "bubbly": "\U0001F37E", "cheers": "\U0001F942", "toast": "\U0001F942", "cocktail": "\U0001F379",
    # people, feelings and make-believe
    "heart": "\U0001F496", "love": "\U0001F496", "kiss": "\U0001F48B", "hug": "\U0001F917", "smile": "\U0001F600",
    "smiley": "\U0001F600", "laugh": "\U0001F602", "sunglasses": "\U0001F60E", "shades": "\U0001F60E", "cool": "\U0001F60E",
    "ghost": "\U0001F47B", "alien": "\U0001F47D", "robot": "\U0001F916", "pumpkin": "\U0001F383", "baby": "\U0001F476",
    "king": "\U0001F934", "queen": "\U0001F478", "princess": "\U0001F478", "wizard": "\U0001F9D9", "fairy": "\U0001F9DA",
    "mermaid": "\U0001F9DC", "superhero": "\U0001F9B8", "hero": "\U0001F9B8",
    # things that go, and other things
    "rocket": "\U0001F680", "spaceship": "\U0001F680", "ufo": "\U0001F6F8", "plane": "\u2708\uFE0F", "airplane": "\u2708\uFE0F",
    "helicopter": "\U0001F681", "car": "\U0001F697", "taxi": "\U0001F695", "bus": "\U0001F68C", "train": "\U0001F682",
    "tractor": "\U0001F69C", "bike": "\U0001F6B2", "bicycle": "\U0001F6B2", "scooter": "\U0001F6F4", "boat": "\u26F5",
    "ship": "\u26F5", "football": "\u26BD", "soccer": "\u26BD", "ball": "\u26BD", "basketball": "\U0001F3C0",
    "cricket": "\U0001F3CF", "tennis": "\U0001F3BE", "teddy": "\U0001F9F8", "toy": "\U0001F9F8", "book": "\U0001F4DA",
    "pencil": "\u270F\uFE0F", "paint": "\U0001F3A8", "camera": "\U0001F4F8", "clock": "\u23F0", "diamond": "\U0001F48E",
    "gem": "\U0001F48E", "jewel": "\U0001F48E", "ring": "\U0001F48D", "key": "\U0001F511", "bulb": "\U0001F4A1",
    "light": "\U0001F4A1", "lamp": "\U0001F4A1", "umbrella": "\u2602\uFE0F", "hat": "\U0001F3A9", "shoe": "\U0001F45F",
    "sock": "\U0001F9E6", "glasses": "\U0001F453", "house": "\U0001F3E1", "home": "\U0001F3E1", "castle": "\U0001F3F0",
    "tent": "\u26FA", "flag": "\U0001F6A9",
}
PAIRS = {"disco ball": "\U0001FAA9", "mirror ball": "\U0001FAA9", "ice cream": "\U0001F366", "hot dog": "\U0001F32D",
         "teddy bear": "\U0001F9F8", "rubber duck": "\U0001F986", "christmas tree": "\U0001F384", "candy cane": "\U0001F36C",
         "santa claus": "\U0001F385", "shooting star": "\U0001F320", "fairy lights": "\u2728", "party hat": "\U0001F973",
         "birthday cake": "\U0001F382", "marching band": "\U0001F941", "polar bear": "\U0001F43B\u200D\u2744\uFE0F",
         "hot air": "\U0001F388", "new year": "\U0001F386"}
PLAIN = ["\U0001F388", "\u2728", "\U0001F389"]        # when no word is known: balloons, sparkles, a party popper

# word -> how it moves. The first such word in the wish wins.
MOVES = {
    "fall": "fall rain shower drop pour drizzle storm blizzard snow avalanche waterfall",
    "rise": "float fly rise balloon bubble lift lantern soar hover",
    "parade": "parade march run race walk drive train band conga convoy stampede cross ride swim chase",
    "pile": "bounce jump hop dance pile stack heap mountain trampoline wobble",
    "spin": "spin disco rotate twirl whirl wheel carousel hang chandelier mirrorball mirror",
    "twinkle": "twinkle blink flash glow light sparkle shimmer shine star fairy glitter",
    "pop": "firework explode explosion boom pop confetti burst bang cannon volcano erupt popper",
}
MOVE_OF = {w: move for move, words in MOVES.items() for w in words.split()}
BIG = set("giant huge enormous massive gigantic colossal biggest big jumbo mega".split())
MANY = set("everywhere lots many hundred thousand million tons loads full cover covered swarm army flood".split())
SMALL = set("tiny small little mini single".split())
WEARS = set("wearing with holding in on riding and".split())     # "a snowman wearing sunglasses": one thing, dressed up
SAYS = {"fall": "falling from the sky", "rise": "floating up", "parade": "on parade", "pile": "bouncing along the floor",
        "spin": "spinning overhead", "twinkle": "twinkling all over", "pop": "popping like fireworks",
        "giant": "as big as the house could make it"}
# What the house asks for when it plays alone.
IDEAS = ["falling snow", "a parade of penguins", "balloons floating up", "a giant disco ball", "twinkling fairy lights",
         "fireworks", "a pile of presents", "dancing gingerbread", "a marching band", "a confetti cannon",
         "butterflies flying everywhere", "stars everywhere", "a giant snowman", "reindeer running", "bouncing baubles",
         "a rainbow of hearts", "rockets racing", "a huge cake", "lanterns rising", "a shower of candy"]


def plain(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z ]", " ", text.lower()).split()


def stems(word):
    """The word itself and its likely plain forms: balloons -> balloon, falling -> fall, dancing -> dance."""
    out = [word]
    if word.endswith("ies") and len(word) > 4:
        out.append(word[:-3] + "y")
    if word.endswith("es") and len(word) > 3:
        out.append(word[:-2])
    if word.endswith("s") and len(word) > 3:
        out.append(word[:-1])
    if word.endswith("ing") and len(word) > 5:
        out += [word[:-3], word[:-3] + "e"]
        if word[-4] == word[-5]:
            out.append(word[:-4])               # running -> run
    return out


def lookup(word, table):
    return next((table[s] for s in stems(word) if s in table), None)


def read(wish):
    """A wish -> (pictures, move, how much bolder than usual)."""
    words = plain(wish)
    found = []
    skip = set()
    for i in range(len(words) - 1):
        pair = PAIRS.get(words[i] + " " + words[i + 1]) or PAIRS.get(words[i] + " " + (stems(words[i + 1])[-1]))
        if pair:
            found.append((i, pair))
            skip.update((i, i + 1))
    for i, w in enumerate(words):
        pic = None if i in skip else lookup(w, PICTURES)
        if pic:
            found.append((i, pic))
    pictures = []
    for _, pic in sorted(found):
        if pic not in pictures:
            pictures.append(pic)
    move = next((lookup(w, MOVE_OF) for w in words if lookup(w, MOVE_OF)), None)
    sizes = [s for w in words for s in stems(w)]
    extra = (2 if BIG & set(sizes) else 0) + (2 if MANY & set(sizes) else 0) - (1 if SMALL & set(sizes) else 0)
    if not move:
        if BIG & set(sizes) or (len(pictures) > 1 and WEARS & set(words)):
            move = "giant"
        else:                                   # no moving word: the same wish always moves the same way
            move = sorted(SAYS)[int(hashlib.md5(" ".join(words).encode()).hexdigest(), 16) % len(SAYS)]
    return pictures[:3], move, extra


# Each piece is the JavaScript that places the pictures. add(css, text) puts one on the page;
# r() is a number from 0 to 1 that is the same every time for the same wish. B is how bold, from 1 to 12.
BUILD = {
    "fall": ("to{transform:translateY(140vh) rotate(360deg)}",
             "for(var i=0;i<10+8*B;i++)add('left:'+(r()*104-2)+'vw;top:-20vh;font-size:'+((26+9*B)*(.7+r()*.6))+'px;"
             "animation:U 0s linear infinite;animation-duration:'+(6+r()*6)+'s;animation-delay:'+(-r()*12)+'s');"),
    "rise": ("50%{transform:translate(4vw,-75vh)}to{transform:translate(-3vw,-150vh)}",
             "for(var i=0;i<8+6*B;i++)add('left:'+(r()*98)+'vw;top:104vh;font-size:'+((30+10*B)*(.7+r()*.6))+'px;"
             "animation:U 0s ease-in infinite;animation-duration:'+(7+r()*7)+'s;animation-delay:'+(-r()*14)+'s');"),
    "parade": ("from{transform:translateX(-100%)}to{transform:translateX(100vw)}",
               "var tops=[82,66,6,50,20,34],line='';for(var k=0;k<3+B;k++)line+=P[k%P.length]+' ';"
               "for(var i=0;i<Math.min(6,1+(B>>1));i++){var d=14+r()*10;add('left:0;top:'+tops[i]+'vh;font-size:'+(34+8*B)+'px;"
               "white-space:nowrap;animation:U '+d+'s linear '+(-r()*d)+'s infinite'+(i%2?' reverse':''),line)}"),
    "pile": ("to{transform:translateY(-45%)}",
             "var s=40+4*B,n=Math.ceil(1280/(s*1.15));for(var k=0;k<Math.min(B,9);k++)for(var i=0;i<n;i++)"
             "add('left:'+(i*s*1.15+(k%2?s*.5:0)-10)+'px;bottom:'+(k*s*.9)+'px;font-size:'+s+'px;"
             "animation:U '+(.5+r()*.7)+'s ease-in-out '+(-r())+'s infinite alternate');"),
    "spin": ("to{transform:rotate(360deg)}",
             "var s=70+34*B;add('left:calc(50% - '+s/2+'px);top:3vh;font-size:'+s+'px;animation:U 5s linear infinite',P[0]);"
             "for(var i=0;i<4+2*B;i++){var a=i/(4+2*B)*6.283;add('left:calc(50% + '+(Math.cos(a)*s*.85-s*.12)+'px);"
             "top:calc(3vh + '+(s*.5+Math.sin(a)*s*.85-s*.12)+'px);font-size:'+s*.24+'px;"
             "animation:U '+(2+r()*3)+'s linear infinite')}"),
    "twinkle": ("from{opacity:.15;transform:scale(.7)}to{opacity:1;transform:scale(1.15)}",
                "for(var i=0;i<8+7*B;i++)add('left:'+(r()*96)+'vw;top:'+(r()*92)+'vh;font-size:'+((22+7*B)*(.7+r()*.6))+'px;"
                "animation:U '+(.8+r()*1.6)+'s ease-in-out '+(-r()*2)+'s infinite alternate');"),
    "pop": ("0%{transform:translate(0,0) scale(.2);opacity:0}8%{opacity:1}70%{opacity:1}"
            "100%{transform:translate(var(--x),var(--y)) scale(1.1);opacity:0}",
            "for(var c=0;c<Math.min(6,1+(B>>1));c++){var x=10+r()*80,y=8+r()*62,d=1.6+r()*1.6,w=-r()*3;"
            "for(var i=0;i<10+3*B;i++){var a=i/(10+3*B)*6.283,q=(120+40*B)*(.6+r()*.5);"
            "add('left:'+x+'vw;top:'+y+'vh;font-size:'+(24+6*B)+'px;--x:'+Math.cos(a)*q+'px;--y:'+Math.sin(a)*q+'px;"
            "animation:U '+d+'s ease-out '+w+'s infinite')}}"),
    "giant": ("from{transform:translate(-50%,-50%) scale(.94)}to{transform:translate(-50%,-50%) scale(1.06) rotate(3deg)}",
              "var s=14+7*B;add('left:50%;top:58%;font-size:'+s+'vh;animation:U 1.6s ease-in-out infinite alternate',P[0]);"
              "if(P[1])add('left:50%;top:calc(58% - '+s*.18+'vh);font-size:'+s*.42+'vh;"
              "animation:U 1.6s ease-in-out infinite alternate',P[1]);"),
}


def build(pictures, move, bold, seed, uid):
    frames, body = BUILD[move]
    front = "z-index:5;" if bold >= 3 else ""           # from the third hit on, in front of everything
    script = ("(function(){var b=document.getElementById('%s');if(!b)return;var P=%s,B=%d,z=%d;"
              "function r(){z=z+0x6D2B79F5|0;var t=Math.imul(z^z>>>15,1|z);t=t+Math.imul(t^t>>>7,61|t)^t;"
              "return((t^t>>>14)>>>0)/4294967296}"
              "function add(css,t){var e=document.createElement('span');e.textContent=t||P[b.childNodes.length%%P.length];"
              "e.style.cssText=css;b.appendChild(e)}%s})();"
              % (uid, json.dumps(pictures), bold, seed, body.replace("animation:U", "animation:" + uid)))
    return ('<div id="%s" style="position:fixed;inset:0;%spointer-events:none;overflow:hidden"></div>\n'
            '<style>#%s span{position:absolute;display:block;line-height:1}@keyframes %s{%s}</style>\n<script>%s</script>'
            % (uid, front, uid, uid, frames, script))


def ribbon(words, hit):
    """A small label with the wish in the friend's own words. The labels stack up as the round goes on."""
    return ('<div style="position:fixed;left:14px;bottom:%dpx;z-index:6;max-width:300px;padding:6px 14px;border-radius:999px;'
            'background:#FFD23F;color:#14122B;font:700 16px system-ui,sans-serif;white-space:nowrap;overflow:hidden;'
            'text-overflow:ellipsis;pointer-events:none">%s</div>' % (14 + 40 * (hit - 1), html.escape(words)))


def named(wish, move):
    """What the house calls its decoration: the wish, and how it moves when no word of the wish says so already.
    "a rainbow of hearts, on parade", but only "falling snow" and "a giant snowman"."""
    words = plain(wish)
    says = any(lookup(w, MOVE_OF) == move for w in words) or move == "giant" and BIG & {s for w in words for s in stems(w)}
    return wish if says else "%s, %s" % (wish, SAYS[move])


def wish_decoration(wish, state, player=None, bolder=0, label=True, beside=None):
    """Build a friend's wish with no AI. The words are only ever used as text: they are never run as code.

    `bolder` starts the decoration some steps bolder. A visitor on the public page gets that,
    so someone who is alone for a minute still sees a real burst. A chore's page has no labels (label=False).
    `beside`: how the decorations already on that page move. Then this one moves in another way, and a big one stands
    at the side, so nothing is piled on top of anything and the picture under the sign stays in sight.
    """
    wish = " ".join((wish or "").split())[:200]
    hit = state.get("hits", 0) + 1
    pictures, move, extra = read(wish)
    bold = max(1, min(12, hit + extra + bolder))
    if beside is not None and move in beside:
        move = next((m for m in ("rise", "twinkle", "fall", "parade", "pile", "pop") if m not in beside), move)
    token = hashlib.md5(("%s|%s|%s" % (wish, state.get("round", 0), hit)).encode()).hexdigest()
    uid = "hk%d%s" % (hit, token[:5])
    piece = build(pictures or PLAIN, move, bold, int(token[5:12], 16), uid)
    if beside is not None:
        piece = piece.replace("left:50%", "left:18%").replace("calc(50% ", "calc(84% ")        # giant: at the left. spin: at the right
    short = wish[:60] + ("..." if len(wish) > 60 else "")
    return {"name": named(short, move), "by": "the house", "files": [], "shell": "",
            # the label says the wish only: the page is public, so a guest's name is never written on it
            "html": piece + ("\n" + ribbon(wish[:80], hit) if label else ""),
            "kit": {"move": move, "bold": bold, "pictures": len(pictures)}}


def lone_decoration(state):
    """The house plays alone: it picks an idea it has not used this round and builds it."""
    used = " ".join(e.get("name", "") for e in state.get("events", []) if e.get("round") == state.get("round"))
    fresh = [i for i in IDEAS if i not in used] or IDEAS
    return wish_decoration(random.choice(fresh), state, "The house")


if __name__ == "__main__":
    words = sys.argv[1] if len(sys.argv) > 1 else "a snowman wearing sunglasses"
    made = wish_decoration(words, {"hits": int(sys.argv[2]) - 1 if len(sys.argv) > 2 else 0, "round": 1})
    print(made["name"], made["kit"], len(made["html"]), "characters")
    print(made["html"])
