"""Taste cards. Runs ON THE KEEPER.

Burst keeps one small card for each person: what they like, what to keep away from them, and how they play.
A chore for Maya uses Maya's card. A chore for everyone puts up something for each of them, on one page.

Nothing here is guessed. A card is filled from two places only:
  - what the person really brought to a party, and whether it broke the page (the guest book);
  - what the host said: "She loves tigers", "Ben hates clowns".
When it is not clear who "she" is, nothing goes on any card: the page still gets the tigers, and Burst says it was not sure.
The cards are part of the guest book, so "Forget everyone" wipes them too, and they are the host's alone.
A visitor on the public page meets three made-up people instead.
"""
import re
import time

import guests
import housekit

LIKES = 4            # things shown on one card
TOLD = 12            # things kept that the host said about one person
THING_CHARS = 40

FAMILY = set("""mum mom mama mummy mommy dad daddy papa grandma grandpa granny grandad granddad nana nani nanu dadi dada
amma appa ammamma thatha auntie aunty aunt uncle sister brother son daughter mother father wife husband grandmother grandfather""".split())
# What a guest may say they are, and be found by. "Friend" is not here: "my friend Maya" is Maya, not every friend in the book.
RELATIONS = FAMILY | set("granddaughter grandson cousin niece nephew".split())
NOT_NAMES = set("""get make give put set the a an my our your his her their its new year years eve happy merry please can could would
welcome thank party page sign ready for and with she he they we i you it on in at to of from this that tomorrow today tonight
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october
november december thanksgiving halloween easter hanukkah pongal onam lohri ramadan valentine valentines christmas xmas diwali deepavali eid holi birthday baby home house best add bring let who what here there
navratri dussehra janmashtami raksha rakhi ganesh chaturthi ugadi baisakhi independence republic back law nobody someone somebody anyone people
everyone everybody friend friends kid kids child children guest guests family neighbour neighbours neighbor neighbors both all
avoid skip nothing decorate invite celebrate surprise also but no not only just some
arrange plan organise organize prepare design build create start help remember wish see do throw host send show write draw print share check
finish keep use have order buy find our dear congratulations congrats thanks goodbye farewell good well great today's when if then because so as after before
cheer memorial memory loving condolences dr mr mrs ms miss prof sir shri smt
remembering celebrating planning throwing organising organizing making getting having hosting exam exams results school college office team india class grade alzheimer parkinson covid""".split())
EXAMS = set("JEE NEET UPSC GCSE GCSEs SAT SATs GATE CAT".split())              # in capitals only: Neet is a name too
TITLES = set("dr mr mrs ms miss prof sir shri smt".split())
HE = set("dad daddy papa grandpa grandad granddad nanu dada appa thatha uncle brother son father grandson nephew husband grandfather".split())
SHE = set("mum mom mama mummy mommy grandma granny nani dadi amma ammamma auntie aunty aunt sister daughter mother granddaughter niece wife grandmother".split())
# Names that are everyday words too. Will and Hope are guests; "it will be fun, I hope" is not about them.
EVERYDAY = set("will may hope joy grace faith mark art bill june summer dawn star bear sky pat rob".split())
LIKE = r"loved?s?|liked?s?|adores?d?|enjoy(?:s|ed)?|(?:an?\s+)?(?:big\s+|huge\s+|great\s+)?fan of"
HATE = r"hate[sd]?|dislike[sd]?|detest(?:s|ed)?|loathe[sd]?|can(?:no|['’]?)t\s+(?:stand|bear)|(?:scared|afraid|terrified|frightened) of|allergic to|(?:an?\s+)?phobia of"
AWAY = r"avoid|skip|no more|leave out"
ASK = r"wants?|needs?|add|include|put(?: up)?|use|have|full of|with|lots of|bring"
VERB = "%s|%s|%s|%s" % (LIKE, HATE, AWAY, ASK)
# A new clause starts after a stop, after "but", and after a comma or "and" when somebody new follows ("..., and Ben
# hates clowns"; ", Rose is coming") or something else to do (", make it big"). "A cake with candles" stays one thing.
STEP = r"(?:(?!(?:and|but)\b)[\w’'-]+\s+)"
CLAUSE = re.compile(r"[.!?;\n]|,?\s+but\s+|,?\s+so\s+(?=(?:(?:can|could)\s+(?:you|we)|(?:we|i)\s+(?:want|need)|add|put|bring|make|keep|let|get|use|avoid|skip|no|without|do(?:n['’]?t|\s+not)|be|an?|the)\b)|(?:,|,?\s+(?:and|while)\b)\s*(?=%s{0,4}(?:%s|%s|wants?|needs?)\b|%s{0,2}(?:is|are|will)\s"
                    r"|(?:add|put|bring|make|keep|let|get|use|avoid|skip|no|without)\b)" % (STEP, LIKE, HATE, STEP), re.I)
# Food with no picture of its own still has to stay away: "No nuts please". real.py uses the same list for the words to the baker.
FOODS = r"\b(?:pea|hazel|wal|coco|ground|chest)?nuts?\b|\bkaju\b|\bbadam\b|\bpista\b|nutella|\bnon[ -]?veg\b|seafood|shellfish|prawn|shrimp|lobster|onion|garlic|almond|pistachio|cashew|pecan|macadamia|sesame|\beggs?\b|eggless|\bmilk\b|dairy|lactose|cheese|paneer|\bghee\b|khoya|mawa|\bcurd|yogh?urt|butter(?!f)" \
        r"|\bcream|gluten|wheat|flour|maida|\bcorn\b|\boats?\b|barley|\brye\b|yeast|sugar|jaggery|honey|caramel|chocolate|cocoa|marzipan|\bsoya?\b|coconut|fruit|berr(?:y|ies)|raisin|cherr(?:y|ies)|\bdates\b" \
        r"|\bfigs?\b|lemon|\blimes?\b|citrus|orange|mango|banana|apple|peach|apricot|\bplums?\b|kiwi|grape|melon|papaya|avocado|cinnamon|cardamom|saffron|vanilla|ginger|mustard|spic[ey]|coffee|caffeine|alcohol" \
        r"|\brum\b|\bwine\b|gelatin|\bbeef\b|\bpork\b|\bmeat\b|colou?ring|\bdyes?\b|preservative"
TURNS = r"n['’]t$|^(?:dont|doesnt|didnt|isnt|arent|wasnt|wont|wouldnt|not|never|nothing|nobody|no-one|cannot)$"          # these words turn the meaning round
EVERYONE = re.compile(r"\b(?:everyone|everybody|each of (?:us|them)|all of (?:us|them)|(?:whole|the|my|our) family|(?:my|our|the) (?:friends|guests|kids|gang))\b", re.I)

# Three made-up people, for a visitor's chore. The same shape as the real book, read by the same code.
EXAMPLE = {
    "maya": {"name": "Maya", "who": "granddaughter", "city": "Pune", "visits": [{"day": "2026-12-25", "party": "Merry Christmas"}],
             "told": [{"what": "tigers", "day": "2026-12-20"}, {"what": "clowns", "day": "2026-12-20", "no": True}],
             "brought": [{"day": "2026-12-25", "party": "Merry Christmas", "wish": "balloons", "held": True}]},
    "ben": {"name": "Ben", "who": "neighbour", "city": "Leeds", "visits": [{"day": "2026-12-25", "party": "Merry Christmas"}],
            "brought": [{"day": "2026-12-25", "party": "Merry Christmas", "wish": "a giant disco ball", "held": False},
                        {"day": "2026-12-25", "party": "Merry Christmas", "wish": "a snowman wearing sunglasses", "held": False}]},
    "rose": {"name": "Rose", "who": "grandma", "city": "Lisbon", "visits": [{"day": "2026-12-24", "party": "Merry Christmas"}],
             "told": [{"what": "roses", "day": "2026-12-20"}],
             "brought": [{"day": "2026-12-24", "party": "Merry Christmas", "wish": "a cup of tea", "held": True},
                         {"day": "2026-12-24", "party": "Merry Christmas", "wish": "candles", "held": True}]},
}


# ---- reading the host's words --------------------------------------------

def is_name(word):
    return word.lower() in FAMILY or (word[:1].isupper() and re.sub(r"['’-]", "", word).isalpha() and word.lower() not in NOT_NAMES and word not in EXAMS)


def proper(word):
    return word[:1].upper() + word[1:]


WORD = r"(?:[DO]['’](?=[A-Z])|Ma['’](?=am\b))?[^\W\d_][\w-]*"
THEIRS = re.compile(r"(?:(?<!\bit)(?<!\bthat)(?<!\btoday)(?<!\btomorrow)['’]s|\b(?:her|his|their|your|whose))\s+$", re.I)              # "Ben's mum", "her brother": not the host's own


AFTER = {"uncle", "aunty", "auntie", "aunt"}                                      # "Rajesh uncle" is Rajesh


def ending(text, hurry=False):
    """The person, or the two, whose names end this text: "for Sai Kiran" -> [("Sai", "Sai Kiran")], "Mum and Dad" -> two.
    The first is what they are called by at a party (the first word), the second goes on a sign. hurry: "maya" is a name too."""
    run, at = [], len(text)
    for m in reversed(list(re.finditer(WORD, text))):
        w = m.group(0)
        ok = is_name(w) or (hurry and not run and w.isalpha() and w.lower() not in NOT_NAMES)
        if text[m.end():at].strip() or len(run) == 3 or not ok or (run and (w.lower() in FAMILY or run[0].lower() in FAMILY - AFTER)):
            break
        run, at = [w] + run, m.start()
    if not run or (run[0].lower() in FAMILY and THEIRS.search(text[:at])):
        return []
    title = re.search(r"\b(\w+)\.?\s+$", text[:at])
    full = " ".join(([proper(title.group(1))] if title and title.group(1).lower() in TITLES else []) + [proper(w) for w in run])
    pair = re.search(r"\s+(?:and|&)\s+$", text[:at])
    return (ending(text[:pair.start()])[-1:] if pair else []) + [(proper(run[0]), full)]


TITLE = r"(?i:%s)\.?\s+" % "|".join(sorted(TITLES))


def starting(text):
    """The person, or the two, whose names start this text: "my son Vivaan turns 5", "to Mum and Dad"."""
    text = re.sub(r"^\s*(?:(?:my|our|dear|to|back|home|baby|little|girl|boy|twins|(?-i:best|elder|older|younger|big|beloved|princess|prince))\s+)*", "", text, flags=re.I)
    m = re.match(r"(?:(?i:friend|%s)|(?:girl|boy)friend|colleague|neighbou?r|teacher|principal|coach|boss|dog|cat|puppy|kitten)(?:\s+(?=(?:%s)?(%s))|,\s+(?=(?:%s)?(%s)\s*(?:[,.!]|$)))" % ("|".join(sorted(RELATIONS)), TITLE, WORD, TITLE, WORD), text)
    if m and (m.group(1) or m.group(2))[0].isupper() and is_name(m.group(1) or m.group(2)):                    # "my mum Asha" is Asha, "Grandma Home" is Grandma
        text = text[m.end():]
    m = re.match(r"(?:(?:%s)\.?\s+)?((?:%s)(?:\s+(?=(?-i:[^\W\d_a-z]))%s){0,2})" % ("|".join(TITLES), WORD, WORD), text, re.I)
    if not m:
        return []
    words = m.group(1).split()
    while words and not is_name(words[-1]):
        words.pop()
    if not words or not all(is_name(w) for w in words):
        return []
    end = text.index(words[-1], m.start(1) + len(" ".join(words[:-1]))) + len(words[-1])
    if re.match(r"['’]s\s+(?:%s|day|puja|bandhan)\b" % "|".join(sorted(RELATIONS)), text[end:], re.I):              # "for Ben's mum" is not for Ben
        return []
    more = re.match(r"\s+(?:and|&)\s+", text[end:])
    first = ending(text[:end])
    return first + (starting(text[end + more.end():])[:1] if more and first else [])


COUPLE = r"\b(?=(?:{0})\s+(?:{1})\b|(?:{1})\s+(?:{0})\b)(\w+)\s+(\w+)".format("mum|mom|mama|mummy|mommy|mumma|amma|nani|dadi|grandma|granny|ammamma", "dad|daddy|papa|appa|nana|nanu|dada|grandpa|grandad|thatha")          # "Mummy Papa" are two


def called(text):
    """Who a chore is about: "Maya's birthday", "for my son Vivaan", "Happy birthday Sai Kiran!", "Mum and Dad's anniversary"."""
    text = re.sub(COUPLE, r"\1 and \2", text, flags=re.I)
    place = []
    day = r"['’]s\s+(?:\d+\w*\s+)?(?:birthday|b-?day|party|wedding|page|graduation|anniversary|baby|new|big)\b|\s+(?:turns|is turning|will be|is)\s+\d"
    for m in re.finditer(day, text, re.I):
        who = ending(text[:m.start()], hurry=m.group(0)[0] in "'’")
        if who:
            return who
    for lead in (r"\b(?:happy\s+(?:[\w-]+\s+){0,2}(?:birthday|b-?day|anniversary|retirement)|best\s+of\s+luck|all\s+the\s+best|(?:birthday|anniversary|wedding)\s+of|get\s+well\s+soon|(?:miss|missing)\s+you|congratulations|congrats|well done|good luck|goodbye|farewell|welcome(?:\s+(?:home|back))?|thanks?(?:\s+you)?)\b\s*[,!:]?\s+",
                 r"['’]s\b|\b(?:for|surprise)\s+", r"\b[Mm]y\s+(?=(?:friend|%s)\s+[^\W\d_a-z])" % "|".join(sorted(RELATIONS))):
        for m in re.finditer(lead, text, re.I if "Mm" not in lead else 0):
            if m.group(0)[0] in "'’":
                who = [] if re.match(r"\s+(?:%s|day|puja|bandhan)\b" % "|".join(sorted(RELATIONS)), text[m.end():], re.I) else ending(text[:m.start()])
                if who and re.search(r"\b(?:at|from)\s+(?:(?:my|our)\s+)?%s$" % re.escape(who[-1][1]), text[:m.start()], re.I):
                    place, who = place or who, []                              # "dinner at Luigi's for Mum" is for Mum
            else:
                who = starting(text[m.end():])
                owns = re.search(r"['’]s\b", text[m.end():])
                full = ending(text[:m.end() + owns.start()]) if who and owns else []
                who = full if [n for n, _ in full] == [n for n, _ in who] else who             # "for Rajesh uncle's promotion"
            if who:
                return who
    return place


def name_in(text):
    """The same, as they are called: "Maya", "Mum and Dad", or ""."""
    return " and ".join(dict.fromkeys(short for short, _ in called(text)[:2]))


def mentions(text):
    """Everybody these words name, in order: (name, "she", "he" or ""). "Ben's mum" is somebody, but not a name: ("", "she")."""
    out, gender, seen = [], "", -1
    for m in re.finditer(WORD, text):
        w, low, rest = m.group(0), m.group(0).lower(), text[m.end():]
        if low in AFTER and seen >= 0 and not text[seen:m.start()].strip():
            out = [o for o in out if o[0] != name] + [(name, "he" if low in HE else "she")]
            continue
        if low in RELATIONS:
            in_law = re.match(r"[\s-]+in[\s-]+law\b", rest)
            gender = "she" if low in SHE else "he" if low in HE else ""
            if not re.match(r"\s+[^\W\d_a-z]", rest) or not is_name(re.match(r"\s+(%s)" % WORD, rest).group(1)):
                out.append(("" if in_law or THEIRS.search(text[:m.start()]) or low not in FAMILY else proper(w), gender))
                gender = ""
            continue
        acts = re.match(r"\s*(?:['’]s\b|,|(?:is|are|was|will|has|had|got|gets|comes?|turns|turned|passed|finished|won|moved|started|lost|died|and|can|does|really|also|wants?|needs?|%s|%s)\b|&)" % (LIKE, HATE), rest, re.I)
        unclear = re.search(r"(?:^|[.!?;\n])\s*$", text[:m.start()]) or low in EVERYDAY or housekit.read(w)[0]       # "Balloons for all", "Rose is coming"
        if w[:1].isupper() and is_name(w) and (acts or gender or not unclear) and not (seen >= 0 and not text[seen:m.start()].strip()):
            out.append((w, gender))
        seen, gender, name = m.end() if is_name(w) else -1, "", w
    return out


def on_a_sign(text):
    """Their names as a sign may say them, the fullest first: "Priya Rao and Rahul", "Priya Rao & Rahul", "Priya and Rahul", ..."""
    two = called(text)[:2]
    names = [" and ".join(dict.fromkeys(n[i] for n in two)) for i in (1, 0)]
    return list(dict.fromkeys(x for n in names for x in (n, n.replace(" and ", " & ")) if x))


def tidy_thing(words):
    while words and words[0].lower().strip(",") in ("to", "have", "see", "some", "the", "of", "lots", "many", "be", "it", "up", "really",
                                                    "also", "her", "his", "their", "my", "any", "anything", "all", "kinds"):
        words = words[1:]
    thing = " ".join("".join(c for c in " ".join(words) if c.isprintable() and c not in "<>").split())
    thing = re.sub(r"^for (?:example|instance)\b,?\s*|\s+for\s.*$", "", thing, flags=re.I)          # "candles for Maya's birthday" are candles
    if re.match(r"(?:something|anything|everything|nothing)\b", thing, re.I):
        return ""
    return re.sub(r"(?<=\w)\s*\(.*$|[()]", "", thing)[:THING_CHARS + 10].strip(" ,:\"'“”")


# Where a food ends: "nuts in the cake", "nuts because she is allergic", "nuts at all".
ENDS = r"[()]|\s+(?:in|on|to|at|of\s+(?:any|all)|so|if|since|because|as|which|that|when|allowed|either|whatsoever|thanks?|pls|plz|with|she|he|they|we)\b"
WITH = r"^\s*(?:an?\s+|any\s+|the\s+)*(?:cakes?|cupcakes?|cookies?|biscuits?|sweets|food|things?|dish(?:es)?|snacks?)\s+(?:with|containing|that (?:has|have|contains?))\s+(?=(?:[\w-]+\s+)?(?:%s))" % FOODS      # "no cake with nuts" is about the nuts
WISHED = r"^\s*(?:just|only|extra|some|an?|lots|plenty)\b|\b(?:icing|frosting|flavou?r(?:ed)?|cakes?|filling|toppings?)\s*$"          # "without nuts, chocolate flavour" asks for chocolate


KIND = r"(?:food|known|severe|serious|major|other|dietary|her|his|their|our|the|all|any)"            # "Food allergies: nuts": Food is nobody

# The same thing in other words, before anything is read.
SAME_AS = [(r"[\"“][^\"“”]*[\"”]|\bplease\b", " "),                                      # words in quotes are for the sign
           (r"\b(she|he)['’]?s\s+(?=allergic|scared|afraid|terrified|frightened|an?\b|not\b|got\b)", r"\1 is "), (r"\bis got\b", "has"),
           (r"\(\s*((?:no|without|allergic|hates?|loves?|likes?|she|he)\b[^()]*)\)(?=\s*(?:[.!?,;\n]|$))", r". \1"),                 # "She loves tigers (no nuts)"
           (r"\b(?:can(?:no|['’]?)t\s+(?:(?:live|survive|do|go a day)\s+without|say\s+no\s+to|resist)|never\s+says?\s+no\s+to|(?:won['’]?t|doesn['’]?t|does\s+not)\s+eat\s+anything\s+(?:but|except)|eats?\s+nothing\s+but)\b", "loves"),
           (r"(?:['’]s|\s+is|\s+are)?\s+(?:so\s+|absolutely\s+|totally\s+|completely\s+)?(?:crazy|mad|nuts)\s+about\b", " loves"),
           (r"\bneither\s+([\w’'-]+)\s+nor\s+([\w’'-]+)\s+(?:likes?|loves?|enjoys?|wants?)\b", r"\1 and \2 hate"),
           (r"\b(?:neither|none) of (?:(?:the|my|our) )?\w+\s+(?:likes?|loves?|enjoys?|wants?)\b", "nobody likes"),
           (r"\b(?:(?:is|are)\s+not|(?:is|are)n['’]?t)\s+(?:(?:really|so|very|too|that)\s+)*(?:fond of|into|keen on)\b", "hates"),
           (r"\bcan(?:no|['’]?)t\s+(?:get|eat|have)\s+enough(?:\s+of)?\b", "loves"), (r"\b(?:has|have)\s+(?:an?\s+)?(?:\w+\s+)?(?:fear|phobia) of\b|\bcan(?:no|['’]?)t\s+(?:eat|drink|have|touch|tolerate|digest|stomach)\b", "is allergic to"),
           (r"\b(no|without|avoid|skip|(?:scared|afraid) of|hates?|(?:do|does)(?:n['’]?t| not) (?:like|want))\s+(?:(?:loud|noisy|any)\s+)*(?:fire ?)?crackers?\b", r"\1 fireworks"),
           (r"\b(?:should|must|may)(?:n['’]?t|\s+not)\s+(?:eat|drink|have(?=\s+(?:it|them|any)\b))\b(?!\s+(?:too|much|many|a lot|enough|the)\b)|\bis(?:n['’]?t|\s+not)\s+(?:(?:allowed|supposed)\s+to\s+(?:eat|drink|have(?=\s+(?:(?:it|them|any)\b|(?:[\w-]+\s+)?(?:%s))))\b|allowed(?=\s+(?:any|it|them)\b))" % FOODS, "is allergic to"),
           (r"\bbut\s+(?:it|they)\s+(?:makes?\s+(?:her|him|them)\s+(?:very\s+|really\s+)?(?:sick|ill|unwell|sneeze|itch)|gives?\s+(?:her|him|them)\s+(?:an?\s+)?(?:rash|hives|headaches?)|upsets?\s+(?:her|his|their)\s+(?:tummy|stomach|belly|skin))\b", "but is allergic to it"),
           (r"\b(?:minus|ditch|stay away from|no need (?:for|of))\b", "avoid"), (r"\bcareful\s+with\s+(?=(?:the\s+|any\s+)?(?:[\w-]+\s+)?(?:%s))" % FOODS, "avoid "), (r"\b(?:%s\s+)*allerg(?:y|ies)\s*:" % KIND, "allergic to"),
           (r"\b(?:has|have)\s+(?:an?\s+)?(?:[\w-]+\s+){0,2}allerg(?:y|ies)\s+to\b", "is allergic to"),
           (r"\b(?:has|have)\s+(?:an?\s+)?(?:(?:very|severe|serious|bad|strong)\s+)*(?!(?:no|an?|any|some|her|his|very|severe|serious|bad|strong|food|known)\b)([\w-]+(?:\s[\w-]+)?)\s+allerg(?:y|ies)\b", r"is allergic to \1"),
           (r"(?<!\bno )(?:\bwith\s+)?(?:\ban?\s+)?\b(?:%s\s+)*allerg(?:y|ies)\s+to\b" % KIND, "allergic to"),
           (r"(?:^|(?<=[.!?;,:\n]))\s*(?!(?:no|any|her|his|the|an?)\b)([\w-]+)\s+allergy\b", r" no \1"), (r"\b(\w+)[- ]intolerant\b", r"allergic to \1"),
           (r"\b(?:does|do)(?:n['’]?t|\s+not)\s+(?:eat|drink)\b(?!\s+(?:much|a lot|enough|well)\b)|\bnever\s+(?:eats?|drinks?)\b", "is allergic to"),
           (r",?\s*\b(?:and|with)\s+an?\s+([\w-]+)\s+allergy\b", r". No \1"), *[(r"\b(?:an?\s+)?(egg|nut|peanut|gluten|wheat|dairy|milk|lactose|soya?|sugar|alcohol|caffeine)[ -]?(?:less|free)\b([^.!?;\n]*)", r"\2. No \1")] * 3,       # "dairy-free and nut-free"
           (r"\bkeep\s+([^.!?;,]{2,30}?)\s+away\b(?:\s+from\s+\w+)?", r"no \1"), (r"\s*,?\s*\b(?:except(?:\s+for)?|(?:any|every)thing but)\s+", ". No "),
           (r"\b(?:don['’]?t|do not)\s+forget\b", "add"), (r"\bcan['’]?t\s+wait\s+(?:for|to\s+see)\b", "wants"), (r"\bnot\s+(?:only|just)\b", " ")]


def said(text):
    """Everything the words say about taste, in order: {what, who, no, like}.

    who: whose taste it is, or "" when nobody is named ("we want fireworks"), or when it is not clear who "she" is (unsure).
    no: something to keep away. asked: it was really asked for, so the report says when it could not be made. like: it is somebody's taste (kept on their card), not only a wish for this page.
    """
    out, hero, last, about, it = [], name_in(text), "", "", ""             # about: who the last taste was about. it: the last thing named
    bound, before_now, with_them, liked = {}, "", [], None                 # who "she" and "he" are, once that was clear

    def note(what, who, no, like, short, asked, unsure=False):
        who = who if like else ""
        if no and re.search(FOODS, what, re.I):                              # "nuts in the cake", "especially almonds": the food alone, as a baker reads it
            what = next((bit for bit in re.split(ENDS, what, flags=re.I) if re.search(FOODS, bit, re.I)), what).strip()
            what = re.sub(r"^(?:especially|particularly|mainly|even|have|has|contain\w*)\s+", "", what, flags=re.I)
        for o in out:
            if no and not o["no"] and (o["who"], o["what"].lower()) == (who, what.lower()):
                o.update(no=True, like=like)                                # "loves strawberries but is allergic to them": the no counts
        if re.search(r"[^\W\d_]{2}", what) and (who, what.lower()) not in [(o["who"], o["what"].lower()) for o in out]:
            out.append({"what": what, "who": who, "no": no, "like": like, "short": short, "asked": asked, "unsure": unsure})

    def meant(word):
        """(who "she", "he", "they" or "who" is, is that sure)"""
        people = mentions(before_now)
        if word == "who":
            return (people[-1][0], bool(people[-1][0])) if people else (hero, bool(hero))
        if word == "they":
            return (hero, True) if " and " in hero or (hero and len(set(people)) < 2) else ("", False)
        if word in bound:
            return bound[word], True
        others = [n for w, n in bound.items() if w != word]
        could = {n: g for n, g in people if n not in others and g in ("", word)}
        for n in hero.split(" and "):
            if n and n not in could and n not in others and n not in dict(people):
                could[n] = ""
        if len(could) == 1 and "" not in could:
            bound[word] = next(iter(could))
            return bound[word], True
        return "", False

    text = re.sub(r"\s{2,}", lambda m: "\n" if "\n" in m.group(0) else " ", text)
    for pattern, better in SAME_AS:
        text = re.sub(pattern, better, text, flags=re.I)
    for sentence in re.findall(r"[^.!?;\n]+[.!?;\n]*", text):
        if "?" in sentence and re.match(r"\s*(?:(?:does|did|do|is|are|was|were|has|have|should)(?:n['’]?t)?|why|who|what|how|which)\s", sentence, re.I):
            before_now += sentence                                         # "Does Ben like clowns?" says nothing about Ben
            continue
        rest = sentence.rstrip(".!?;\n ")
        for clause in filter(str.strip, CLAUSE.split(rest)):
            seen = before_now
            read = len(out)
            names = [n.strip() for n in clause.split(",")]
            if all(is_name(n) for n in names):
                with_them += [proper(n) for n in names]                    # "Isha, Tara" in "Isha, Tara and Om hate clowns"
                before_now += " " + clause + ","
                continue
            too, with_them = with_them, []
            m = re.search(r"\b(%s)(?!\w)(.*)" % VERB, clause, re.I | re.S)
            bare = re.search(r"\b(?:no|without)\s+(.*)", clause, re.I | re.S)
            nor = re.match(r"\s*not\s+(.*)", clause, re.I | re.S)
            if nor and liked is not None:                                   # "loves dogs but not balloons"
                for part in re.split(r",|&|\band\b|\bor\b", nor.group(1), flags=re.I):
                    note(tidy_thing(part.split()), about, liked, True, len(part.split()) <= 3, True)
            elif bare and (not m or bare.start() < m.start()) and not re.match("no more", bare.group(0), re.I):     # "No balloons please." "a party for Ben, no balloons"
                away = True
                for part in re.split(r",|&|\band\b|\bor\b|(?=\bno\b)", re.sub(WITH, "", bare.group(1), flags=re.I), flags=re.I):
                    if re.search(DIET, re.split(ENDS, part, flags=re.I)[0], re.I):
                        continue                                           # "no nuts, vegan cake please": the cake is wanted
                    away = bool(re.match(r"\s*no\b", part, re.I)) or away and not re.match(r"\s*(?:just|only|extra|with|(?:lots|plenty)\s+of)\b", part, re.I)       # "no clowns, just balloons and candles"
                    words = [w for w in part.split() if w.lower() not in ("no", "just", "only", "with", "extra", "plenty")]
                    thing = " ".join(tidy_thing(words).split()[:3])
                    if re.search(FOODS, thing, re.I):
                        thing = re.split(r"\s+(?:in|on|inside|at|because|as|she|he|they)\b", thing)[0].lower()
                    if housekit.read(thing)[0] or away and re.search(FOODS, thing, re.I):
                        note(thing, "", away, False, True, True)
                last = ""
            elif not m:
                last = ""
            else:
                verb, before = m.group(1).lower(), clause[:m.start()]
                no, used, unsure = bool(re.fullmatch("%s|%s" % (HATE, AWAY), verb)), bool(re.search(r"\bused\s+to\s*$", before, re.I)), False
                while True:
                    w = re.search(r"([\w’'-]+)[\s,]*$", before)
                    if not w or not (re.search(TURNS, w.group(1).lower()) or w.group(1).lower() in
                                     ("really", "also", "just", "still", "both", "is", "are", "was", "so", "does", "do", "did", "always", "absolutely", "now", "to", "used", "very", "has", "severely", "highly", "seriously", "extremely", "badly")):
                        break
                    no, before = no != bool(re.search(TURNS, w.group(1).lower())), before[:w.start()]
                low = w.group(1).lower() if w else ""
                if low in ("she", "he", "they", "who"):
                    before_now = seen + " " + before
                    who, sure = meant(low)
                    unsure = not sure
                elif low:
                    who = " and ".join(short for short, _ in ending(before.rstrip(" ,"))[-1:])
                else:
                    who = last
                last = who
                like = bool(re.fullmatch("%s|%s" % (LIKE, HATE), verb))
                if like:
                    about, liked = who, not no
                bits, left_out = re.split(r"(,|&|\band\b|\bor\b|\bplus\b|\bwith\b%s)" % ("" if no else r"|(?=\bwithout\b)"), re.sub(WITH, "", m.group(2), flags=re.I) if no else m.group(2), flags=re.I), False
                for sep, part in zip([""] + bits[1::2], bits[::2]):
                    words = part.lstrip(" :-").split()
                    away = no
                    if words and words[0].lower() in ("no", "not", "without"):
                        if words[0].lower() == "without" and not housekit.read(part)[0] and not re.search(FOODS, part, re.I):
                            continue                                       # "a party without any fuss"
                        away, words, left_out = True, words[1:], True
                    elif left_out and (sep.lower() == "or" or sep.lower() in (",", "&", "and") and re.search(FOODS, part, re.I) and not re.search(WISHED, part, re.I)):
                        away = True                                        # "a cake with no nuts, eggs or milk": all three stay away
                    else:
                        left_out = False
                    if words and words[0].lower() in ("them", "it", "those") and len(words) <= 2 or [w.lower() for w in words] == ["any"]:
                        words = it.split()                                 # "used to love clowns but now hates them"
                    elif words and words[0].lower() in ("they", "he", "she", "it", "which", "that", "because", "as", "since", "so", "i", "we"):
                        break                                              # "hates balloons, they scare him"
                    thing = tidy_thing(words)
                    if re.search(r"\b(?:is|are|will|%s|%s)\b" % (LIKE, HATE), thing, re.I):
                        continue                                           # still a whole sentence: nobody likes "Ben is coming"
                    it = thing or it
                    for one in ([] if used else (too if who and low not in ("she", "he", "they", "who") else []) + (who.split(" and ") if who else [""])):
                        note(thing, one, away, like, len(words) <= 3, like or bool(re.fullmatch("wants?|needs?|add|bring|include|%s" % AWAY, verb)), unsure)
            # "Balloons are not welcome", "clowns scare her"
            m = re.search(r"(%s)\s+(?:(?:(?:is|are)(?:n['’]?t|\s+not)|not)\s+(?:welcome|allowed|ok|okay|wanted|good|a\s+good|safe|nice)|(?:is|are)\s+(?:very\s+|so\s+)?(?:banned|dangerous|deadly|poison|bad\s+for)|makes?\s+(?:her|him|them)\s+(?:very\s+|really\s+)?(?:cry|sick|ill|unwell|scared|nervous|sneeze)|(?:really\s+)?(?:scares?|upsets?|frightens?|terrif(?:y|ies)|bothers?))\b" % WORD, clause, re.I)
            if m and len(out) == read and (housekit.read(m.group(1))[0] or re.search(FOODS, m.group(1), re.I)):
                note(m.group(1).lower(), "", True, False, True, True)
            before_now = seen + " " + clause + ","
    return out


DIET = r"\bveg(?:an|etarian)s?\b|\bjain\b|\bhalal\b|\bkosher\b|\bdiabet\w*|\bcoeliac|\bceliac|\ballerg\w*|\w*intoleran\w*|\brash\b"
CAREFUL = r"\b(?:allerg|intoler|careful|avoid|danger|sick|ill\b|dies?\b|dying|hospital|rash|react|poison|hurt|itch|unless|no\b|not\b|never\b|without|cannot|(?:do|does|did|is|are|ca|wo|should|must|could|would)nt\b)|n['’]t\b"
HARM = r"\b(?:allerg|(?:gets?|makes?|feels?|be)\s+(?:\w+\s+){0,2}(?:sick|ill|unwell)\b|rash|hives|itch|sneez|react|hurts|headache|tummy|stomach|upset|agree|doctor|allowed|(?:bad|good|safe) for)"
# "She does not do well with dairy": "with" makes the dairy look like a wish.
WARY = r"(?:\bnot\b|\b(?:do|does|is|ca)nt\b|n['’]t\b|\bproblems?\b|\btrouble\b|\bissues?\b|\bsick\b|\bill\b)(?:(?!\b(?:but|and|so)\b)[^,])*\b(?:with|have\s+too\s+(?:much|many))\s+(?:[\w-]+(?:\s[\w-]+)?\s*(?:,|&|\band\b|\bor\b)\s*)*(?:[\w-]+\s+)?$"


def half_heard(text):
    """(the foods in these words that were read neither as a like nor as a "no", True when they sound like a warning).

    People say "she is allergic" in a thousand ways, and no list of rules knows them all. So what was not understood is
    never dropped in silence: the report asks, and the words for a baker say what is missing."""
    heard = said(text)
    text = re.sub(r"\b(?:nuts (?:about|over)|(?:don['’]?t|do not) forget|can(?:no|['’]?)t (?:wait|(?:have|get|eat) enough)|not (?:only|just))\b", " ", text, flags=re.I)
    text = re.sub(r"\b(pure|only|strictly|all|eats?|is|are|she['’]s|he['’]s)[ -]+veg\b(?!\s*(?:and|&|or)\s+non)|\bveg(?=\s+(?:cake|family|only|(?:food|cake) only)\b)", r"\1 vegetarian", text, flags=re.I)        # in India, "pure veg" also means no egg
    text = re.sub(r",?\s+so\s+(?=(?:make|get|bake|an?|the)\b)", ". ", text, flags=re.I)                    # "allergic to nuts so make a chocolate cake": no warning about chocolate
    stems = lambda words: {x for w in re.findall(r"[^\W\d_][\w-]*", words.lower()) for x in housekit.stems(re.sub(r"[- ]?(?:free|less)$", "", w))}          # whole words: the nut in "doughnuts" is no nut
    shut, open_ = (stems(" ".join(s["what"] for s in heard if s["no"] == no)) for no in (True, False))
    out, warn, kept_out = [], False, any(s["no"] and re.search(FOODS, s["what"], re.I) for s in heard)
    names = [n.lower() for n in name_in(text).split(" and ")]
    for part in re.split(r"[.!?;\n]", re.sub(r"[\"“][^\"“”]*[\"”]", " ", text)):
        clear = kept_out or any(s["no"] and s["what"].lower() in part.lower() for s in heard)        # "allergic to flowers" was understood
        for m in re.finditer(r"[^\W\d_][\w-]*", part):
            w = m.group(0).lower()
            ill, before, after = re.match("allerg|.*intoler|rash", w), part[:m.start()], part[m.end():]
            if re.search(DIET, w) and not (clear and ill) and not re.search(r"\b(?:no|not|any|never|without)\b(?:(?!\b(?:because|as|since|so|she|he|we|they|i%s)\b)[^,])*$" % ("" if ill else "|and"), before, re.I):
                out, warn = out + [w], True                                # "no eggs because she is vegan": vegan is news
            elif re.search(FOODS, w) and w not in names and not stems(w) & shut:
                if not stems(w) & open_:
                    out, warn = out + [w], warn or bool(re.search(CAREFUL, part, re.I))
                elif re.search(r"\bbut\b.*" + HARM, after, re.I) and not any(s["no"] and s["what"].lower() in after.lower() for s in heard) or re.search(WARY, before, re.I):
                    out, warn = out + [w], True                            # "loves chocolate but the doctor said no", "be careful with nuts"
    return list(dict.fromkeys(out))[:20], warn


def warnings(text):
    """The host's own sentences that warn about a food. The window with the words for a baker shows them as they were
    written, understood or not: a person reads them again before anything goes to a shop."""
    out = [s.strip() for s in re.findall(r"[^.!?;\n]+[.!?]*", text)
           if re.search(DIET, s, re.I) or re.search(CAREFUL, s, re.I) and re.search(FOODS + r"|\beats?\b|\bfood\b|\bfish\b|\bcrab\b|\bchicken\b", s, re.I)]
    return [s if len(s) <= 160 else s[:157] + "..." for s in out[:4]]


# ---- the cards -------------------------------------------------------------

def learn(text):
    """What the host just said about somebody goes on that person's card. Returns what was written, in plain words."""
    new = [s for s in said(text) if s["like"] and s["who"] and s["short"]]
    if not new:
        return ""
    today, wrote = time.strftime("%Y-%m-%d", time.gmtime()), {}
    with guests.book_lock():             # the chore writes from a process of its own
        book = guests.load()
        for s in new:
            g = find(s["who"], book)
            if not g:
                g = book[guests.key(s["who"])] = {"name": s["who"][:16], "who": "", "city": "", "visits": [], "brought": []}
            told = [t for t in g.get("told", []) if t["what"].lower() != s["what"].lower()]      # the newest word on it counts
            g["told"] = (told + [dict({"what": s["what"][:THING_CHARS], "day": today}, **({"no": True} if s["no"] else {}))])[-TOLD:]
            wrote.setdefault(g["name"], []).append(("no " if s["no"] else "") + s["what"][:THING_CHARS])
        guests.save(book)
    return "; ".join("%s: %s" % (n, ", ".join(w)) for n, w in wrote.items())


def at_rest(names):
    """A page was made in memory of them. Their card stays, but a party "for everyone" does not count them in any more."""
    with guests.book_lock():
        book = guests.load()
        for g in filter(None, [find(n, book) for n in names]):
            g["rest"] = True
        guests.save(book)


def unlearn(name, what):
    """The host takes something they said off a card again."""
    with guests.book_lock():
        book = guests.load()
        g = book.get(guests.key(name))
        if not g:
            return False
        left = [t for t in g.get("told", []) if t["what"] != what]
        gone = len(left) != len(g.get("told", []))
        g["told"] = left
        if not left and not g["visits"] and not g["brought"]:
            del book[guests.key(name)]             # a card with nothing on it is no card
        guests.save(book)
        return gone


def find(name, book):
    """The person with this first name, or the one who said that is what they are ("grandma")."""
    k = guests.key(name)
    return book.get(k) or next((g for g in book.values() if g["who"].lower() == k), None)


def same(a, b):
    """Two wordings of one thing: "tigers" and "a giant tiger" have the same picture."""
    pa, pb = housekit.read(a)[0], housekit.read(b)[0]
    return a.lower() == b.lower() or bool(pa and pb and pa[0] == pb[0])


def card(g):
    """One person's card. Plain counting: the host's word first, then what they brought most, then the newest."""
    likes, avoid = [], [t["what"] for t in g.get("told", []) if t.get("no")]
    for t in sorted(g.get("told", []), key=lambda t: t["day"], reverse=True):      # the newest day first, in the order it was said
        if not t.get("no"):
            likes.append({"what": t["what"], "told": True, "n": 1, "how": "you told me"})
    gifts = []
    for b in reversed(g["brought"]):
        one = next((x for x in gifts if same(x["what"], b["wish"])), None)
        if one:
            one["n"] += 1
        else:
            gifts.append({"what": b["wish"][:80], "told": False, "n": 1, "how": "brought it on " + guests.nice_day(b["day"])})
    for x in sorted(gifts, key=lambda x: -x["n"]):
        if x["n"] > 1:
            x["how"] = "brought it %d times" % x["n"]
        if not any(same(x["what"], y["what"]) for y in likes) and not any(same(x["what"], a) for a in avoid):
            likes.append(x)
    played, broke = len(g["brought"]), sum(1 for b in g["brought"] if not b.get("held", True))
    style = "" if played < 2 else "big" if broke * 2 >= played else "gentle"
    return {"name": g["name"], "who": g["who"], "city": g["city"], "rest": bool(g.get("rest")), "likes": likes[:LIKES], "avoid": avoid, "style": style,
            "plays": {"": "", "big": "goes big: broke the page %d of %d times" % (broke, played),
                      "gentle": "plays gently: broke the page %d of %d times" % (broke, played)}[style],
            "last": g["visits"][-1]["day"] if g["visits"] else ""}


def cards(book=None):
    """Every card with something on it, the people who came last first."""
    every = [card(g) for g in (guests.load() if book is None else book).values()]
    return sorted((c for c in every if c["likes"] or c["avoid"]), key=lambda c: c["last"], reverse=True)


def people(text, book=None):
    """Whose cards a chore should look at: the ones it names, in its own order, then all of them if it is for everyone."""
    every, named, heroes = cards(book), [], name_in(text).lower().split(" and ")
    for c in every:
        at = []
        word = c["name"].lower()
        for m in re.finditer(r"\b%s\b" % re.escape(c["name"]), text, re.I):
            # Rose is a guest and a rose is a flower: a name that is also a thing, or an everyday word, counts only with its capital letter.
            if m.group(0)[:1].isupper() or not (word in EVERYDAY or housekit.read(word)[0]):
                if not (word in EVERYDAY and (re.match(r"\s+(?:you|we|i|it|be|the|this|\d)\b", text[m.end():], re.I)
                                              or re.search(r"\b(?:in|on|this|next|of|\d+)\s+$", text[:m.start()], re.I))):       # "in May", "Will you ..."
                    at.append(m.start())
        if c["who"].lower() in RELATIONS:
            for m in re.finditer(r"\b(?i:%s)s?\b(?!\s+[A-Z])" % re.escape(c["who"]), text):       # "my sister Maya" is Maya, "Ben's mum" is Ben's
                if not THEIRS.search(text[:m.start()]):
                    at.append(m.start())
        if at:
            named.append((not (word in heroes or c["who"].lower() in heroes), min(at), c))             # the one it is all about comes first
    first = [c for _, _, c in sorted(named, key=lambda n: n[:2])]
    return first + [c for c in every if c not in first and not c["rest"]] if EVERYONE.search(text) else first


def in_words(c):
    """One card in one plain sentence, for the to-do list."""
    likes = [x["what"] for x in c["likes"][:2]]
    say = "%s likes %s" % (c["name"], " and ".join(likes)) if likes else c["name"]
    if c["avoid"]:
        say += (", but" if likes else " wants") + " no " + c["avoid"][0]
    return say + (", and goes big" if c["style"] == "big" else "") + "."
