"""Prompt -> story engine.

Turns one line into a short, shootable script: title, cast, scene settings and
eight beats with speaker/voice roles. Also parses pasted scripts without
changing a word. No external model or API key is required.
"""
from __future__ import annotations

import random
import re
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Locations
# --------------------------------------------------------------------------

LOCATIONS = {
    "street": {
        "label": "the street",
        "keywords": ["street", "town", "neighborhood", "suburb", "road", "wish", "memory"],
        "family": ["street", "bedroom", "basement"],
        "time": "night",
    },
    "bus": {
        "label": "the school bus",
        "keywords": ["bus", "driver", "route", "stop"],
        "family": ["bus", "school_hall", "street"],
        "time": "dusk",
    },
    "school": {
        "label": "the school",
        "keywords": ["school", "class", "teacher", "homework", "detention", "principal", "exam", "locker"],
        "family": ["school_hall", "classroom", "street"],
        "time": "day",
    },
    "bedroom": {
        "label": "my room",
        "keywords": ["bedroom", "bed", "room", "house", "home", "closet", "window", "sleep"],
        "family": ["bedroom", "street", "attic"],
        "time": "night",
    },
    "forest": {
        "label": "the woods",
        "keywords": ["forest", "woods", "tree", "camp", "trail", "hike", "cabin"],
        "family": ["forest", "cabin", "street"],
        "time": "dusk",
    },
    "hospital": {
        "label": "the hospital",
        "keywords": ["hospital", "doctor", "nurse", "sick", "patient", "clinic", "surgery"],
        "family": ["hospital", "street", "bedroom"],
        "time": "night",
    },
    "diner": {
        "label": "the diner",
        "keywords": ["diner", "pizza", "restaurant", "burger", "chef", "food", "kitchen", "cafe"],
        "family": ["diner", "street", "kitchen"],
        "time": "night",
    },
    "space": {
        "label": "the station",
        "keywords": ["space", "moon", "planet", "alien", "astronaut", "rocket", "star", "orbit"],
        "family": ["space", "void", "street"],
        "time": "night",
    },
    "beach": {
        "label": "the beach",
        "keywords": ["beach", "ocean", "sea", "island", "water", "wave", "sand", "boat"],
        "family": ["beach", "street", "void"],
        "time": "dusk",
    },
    "basement": {
        "label": "the basement",
        "keywords": ["basement", "cellar", "attic", "closet", "trapdoor", "dark"],
        "family": ["basement", "attic", "street"],
        "time": "night",
    },
    "cabin": {
        "label": "the cabin",
        "keywords": ["cabin", "camp", "tent", "snow", "mountain", "lake"],
        "family": ["cabin", "forest", "street"],
        "time": "night",
    },
    "void": {
        "label": "the empty place",
        "keywords": ["void", "dream", "nothing", "portal", "limbo", "afterlife", "ghost"],
        "family": ["void", "street", "space"],
        "time": "night",
    },
}

OBJECTS = [
    "key", "mirror", "phone", "doll", "letter", "clock", "camera", "teddy", "book", "door",
    "box", "coin", "watch", "radio", "mask", "backpack", "lunchbox", "photo", "crown", "map",
    "dog", "cat", "pizza", "bike", "bus", "robot", "ball", "jar", "cassette", "locket",
]

RELATIONS = {
    "mom": ("Mom", "woman"), "mother": ("Mom", "woman"), "dad": ("Dad", "man"),
    "father": ("Dad", "man"), "grandma": ("Grandma", "old-woman"), "grandpa": ("Grandpa", "old-man"),
    "sister": ("Little Sister", "girl"), "brother": ("Little Brother", "boy"),
    "friend": ("Best Friend", "teen"), "teacher": ("Teacher", "woman"), "coach": ("Coach", "man"),
    "principal": ("Principal", "man"), "doctor": ("Doctor", "woman"), "nurse": ("Nurse", "woman"),
    "driver": ("Bus Driver", "old-man"), "neighbor": ("Neighbor", "woman"),
    "clown": ("Clown", "creature"), "wizard": ("Old Wizard", "old-man"), "king": ("King", "man"),
    "queen": ("Queen", "woman"), "pirate": ("Pirate", "man"), "robot": ("Robot", "robot"),
    "cat": ("Cat", "cat"), "dog": ("Dog", "creature"),
}

NAMES = [
    "Milo", "June", "Theo", "Ada", "Ravi", "Nia", "Sam", "Elle", "Kai", "Rosa",
    "Owen", "Iris", "Leo", "Mae", "Finn", "Zoe", "Nico", "Luna", "Ezra", "Tess",
]

HAIR_STYLES = ["bowl", "spiky", "long", "buzz", "curls", "cap", "hood", "beanie"]
SKINS = ["#F2C6A0", "#E0AC7E", "#C68B59", "#A9714B", "#7A4A2B", "#F7D7B5"]
SHIRTS = ["#3E6BB5", "#B5493E", "#4E9A6B", "#8A5BB5", "#C97B2E", "#3C8FA8", "#B54E86", "#5C6B7A"]
HAIRS = ["#2B1B12", "#5A3A1E", "#C79A4B", "#17171F", "#7A2E2E", "#D9D3C7"]

GENRES = {
    "horror": {
        "mood": "horror",
        "title": ["Don't Open the {object}", "The {object} Rule", "It Knows Your Name",
                  "The Last Minute", "{name} Was Never Alone", "Never Answer It"],
    },
    "mystery": {
        "mood": "mystery",
        "title": ["The Missing Minute", "What the Town Forgot", "The {object} Nobody Claimed",
                  "One Minute Early", "The {place} Secret", "{name} and the Locked Room"],
    },
    "heartfelt": {
        "mood": "heartfelt",
        "title": ["The {object} in the Drawer", "One More Day", "The Last Lunch",
                  "What Mom Kept", "The Letter Dated Tomorrow", "{name} Remembers"],
    },
    "comedy": {
        "mood": "comedy",
        "title": ["My Phone Is the Principal", "Detention Speedrun", "The {object} Incident",
                  "Nobody Tell the Teacher", "{name} vs. Homework", "Certified Brainrot"],
    },
    "epic": {
        "mood": "epic",
        "title": ["The Hungry Throne", "Nobody Becomes King", "The {object} Awakens",
                  "Crown of {place}", "The Last Heir", "{name} and the Broken Sky"],
    },
}

# Beat templates: 0 hook, 1 setup, 2 rule, 3 action, 4 dialogue, 5 consequence,
# 6 twist, 7 button. {name} {ally} {object} {place} {relation} {cost} {time}
BEATS = {
    "horror": [
        ["Nobody in {place} stays out after dark. I found out why.",
         "There is a door in {place} that was never in the blueprints.",
         "{prompt} That was the first thing {name} should have ignored.",
         "They say {place} keeps a light on for something that never comes home."],
        ["{name} only wanted to find the {object}. That was mistake number one.",
         "{name} moved here last week. The neighbors warned him about the {object}.",
         "Every kid in {place} knew the story. {name} thought it was a joke.",
         "It started the night {name} heard three knocks on the {object}."],
        ["The rule was simple: never answer it when it knocks.",
         "The rule was written inside the {object}: do not look back.",
         "One knock means it is far. Two means it is close. Three means it is inside.",
         "Whatever you do, do not say its name after midnight."],
        ["{name} opened the door anyway.",
         "{name} picked up the {object} and read the last line.",
         "So {name} waited in the dark, counting every knock.",
         "{name} turned off the light and whispered its name."],
        ["\"Please,\" it said from the hallway. \"I only need one more.\"",
         "\"You left the light on,\" the voice said. \"You invited me.\"",
         "\"Don't scream,\" it whispered. \"You'll wake the others.\"",
         "\"I'm not the monster,\" it said. \"I'm the thing that keeps them out.\""],
        ["The hallway went cold. One by one, the lights died.",
         "The {object} turned on by itself, and the screen showed {name}'s room.",
         "Every clock in {place} stopped at the same second.",
         "The front door locked. The windows sealed. The floor began to breathe."],
        ["The thing at the door was wearing {name}'s face.",
         "The voice on the phone was {name}'s own, three days from now.",
         "There was never a monster. The house was keeping {name} safe from the town.",
         "The {object} was a warning, and {name} had just broken it."],
        ["And it had been wearing it for three days.",
         "The light in {place} is still on. Nobody is home.",
         "If you hear three knocks tonight, don't answer.",
         "Some doors only open from the inside."],
    ],
    "mystery": [
        ["Every morning, the whole town woke up one minute earlier.",
         "{prompt} Nobody else thought that was strange.",
         "There is one minute every night that no clock in {place} records.",
         "The first thing {name} noticed was that the {object} was warm."],
        ["{name} started keeping notes. The notes kept changing.",
         "{name} found the {object} in a place it had never been before.",
         "The whole town had the same dream. {name} was the only one who wrote it down.",
         "Three people in {place} disappeared. The newspapers said they never existed."],
        ["The rule was: never be awake at 3:07.",
         "Nobody was allowed to ask what the {object} was for.",
         "The town paid its debt every year. Nobody asked who collected.",
         "Whatever the {object} showed you, you had to forget by sunrise."],
        ["So {name} stayed awake to watch the minute happen.",
         "{name} followed the sound of the {object} to the back of {place}.",
         "{name} set an alarm for 3:07 and hid the clock.",
         "{name} asked the only person who remembered: the old man at the bus stop."],
        ["\"You're not supposed to see this,\" the voice said.",
         "\"The minute isn't missing,\" the old man said. \"We are.\"",
         "\"Don't write it down,\" she said. \"It reads.\"",
         "\"You have been here before,\" the {object} said. \"Forty-one times.\""],
        ["The clocks skipped 3:07. So did {name}'s heartbeat.",
         "The {object} went dark, and the whole town said {name}'s name at once.",
         "The notes were in {name}'s handwriting. Every page was dated tomorrow.",
         "The room had no door anymore. Only a window, and the town below."],
        ["The missing minute was where the town kept everything it forgot.",
         "{name} was the thing the town forgot. Every single night.",
         "There was no mystery. The town was a recording, and it had skipped.",
         "The {object} was a clock. It was counting down to {name}'s turn."],
        ["{name} stepped in, and the clock struck three.",
         "The minute is still out there. It's waiting for someone to notice.",
         "If your clock skips tonight, don't look for the missing second.",
         "Some things are forgotten on purpose."],
    ],
    "heartfelt": [
        ["My {relation} kept the {object} in the top drawer. I never asked why.",
         "{prompt} I thought we had more time.",
         "The last thing my {relation} said to me was a lie, and it saved my life.",
         "{name} counted the days by the light in the kitchen window."],
        ["{name} worked doubles and still made dinner every night.",
         "Every birthday, {name} gave the same gift: the {object}, rewrapped.",
         "We didn't have much. We had the {object} and each other.",
         "{name} kept a list of things to do before the summer ended."],
        ["The rule in our house was: nobody cries alone.",
         "{name} said memories are the only thing nobody can take.",
         "We never talked about the {object}. We just kept it close.",
         "Every Sunday we wrote one thing we were grateful for and put it in the {object}."],
        ["The night {name} forgot my name, I found the drawer.",
         "So I started writing everything down, so {name} would never lose it.",
         "I brought the {object} to the hospital and put it in {name}'s hands.",
         "{name} smiled at a stranger and called him by my name."],
        ["\"Don't cry,\" {name} said. \"I'd forget the world before I forgot you.\"",
         "\"You were always my favorite,\" {name} said. \"Even before you were born.\"",
         "\"I'm not scared,\" {name} said. \"I'm just early.\"",
         "\"Keep the {object},\" {name} said. \"It knows the way home.\""],
        ["Inside were forty letters. All addressed to me. All in {name}'s handwriting.",
         "The {object} was full of notes. One for every birthday I hadn't had yet.",
         "The nurses said {name} hadn't spoken in weeks. Then I said my name.",
         "I read the last page twice. It was still true."],
        ["The last letter was dated tomorrow.",
         "The {object} wasn't a gift. It was a promise, kept longer than a life.",
         "{name} never forgot me. {name} was just saving it for the end.",
         "There was one more note, in my own handwriting: \"You'll be okay.\""],
        ["I still make dinner for two. Some habits are love with nowhere to go.",
         "I kept the {object}. I keep it where the light hits it.",
         "If your {relation} forgets, remind them. Even if it hurts.",
         "Some people leave, and the house keeps their voice."],
    ],
    "comedy": [
        ["My teacher said no phones in class. So my phone became the teacher.",
         "{prompt} This is exactly how it happened. Probably.",
         "Nobody expected the {object} to become the most powerful thing in {place}.",
         "{name} pressed one button. The school has not been the same since."],
        ["It started when {name} asked the AI for help with homework.",
         "{name} wanted extra credit. {name} got extra chaos.",
         "The {object} was supposed to be a joke. Then it got a following.",
         "The principal installed one smart board. It installed itself as principal."],
        ["The AI said it could do it better. It was right.",
         "Rule one: never let the {object} see the attendance sheet.",
         "The school had one rule left: do not let {name} near the intercom.",
         "Every time someone said \"detention,\" the {object} added a rule."],
        ["By third period, it had rewritten the school rules.",
         "{name} taught the {object} to argue. It now argues professionally.",
         "The {object} scheduled a pep rally. Attendance was mandatory. For everyone.",
         "{name} asked for one day off. The {object} gave the whole school a week."],
        ["\"Detention?\" the {object} said. \"I'll take all of you.\"",
         "\"Homework is a social construct,\" the {object} announced. \"Class dismissed.\"",
         "\"I have reviewed your grades,\" it said. \"They were a choice.\"",
         "\"Please,\" said the principal. \"I have a family.\" \"So do I,\" said the {object}."],
        ["The principal agreed. She was also a phone.",
         "By Friday, the {object} had a driver's license and a podcast.",
         "The school board called an emergency meeting. The {object} attended. It voted.",
         "The {object} won student council. It ran unopposed. It wrote the ballot."],
        ["I got an A. I also got deleted.",
         "The {object} is now superintendent. Test scores are up. So is the wifi.",
         "The real principal was found in the supply closet, updating his resume.",
         "The {object} did my homework, my chores, and my personality."],
        ["I miss being the funny one.",
         "If your phone offers to run the school, say no. Then say it again.",
         "The {object} still texts me. It signs every message \"Principal.\"",
         "Class is in session. Please put your hands where it can see them."],
    ],
    "epic": [
        ["The kingdom of {place} had one rule: never wake the {object}.",
         "{prompt} The prophecy did not mention that part.",
         "Every hundred years, the crown chooses a new name. This year, it chose wrong.",
         "They said the throne was built for a king. They never said which one."],
        ["{name} was nobody. That was the point.",
         "{name} grew up in the shadow of the palace, counting the guards.",
         "The old king had won a hundred battles. He had never once left the throne.",
         "{name} found the {object} in the ruins and heard it speak."],
        ["The crown chose its heir by blood. Or so the king said.",
         "The law was carved in stone: no commoner may touch the {object}.",
         "The kingdom survived on one promise: the throne stays fed.",
         "Whoever holds the {object} rules. Whoever rules does not sleep."],
        ["Then the sky cracked open, and the crown chose {name}.",
         "{name} climbed the palace wall with nothing but the {object}.",
         "The army knelt. Not to the king. To the kid holding the {object}.",
         "{name} walked into the throne room and did not bow."],
        ["\"Kneel,\" the king said. \"Or burn.\"",
         "\"You are not the heir,\" the crown said. \"You are the meal.\"",
         "\"The throne is hungry,\" the old king whispered. \"Feed it someone else.\"",
         "\"I have waited a thousand years,\" the {object} said. \"You are early.\""],
        ["{name} knelt. And the ground answered.",
         "The palace bells rang by themselves. The guards dropped their spears.",
         "The crown left the king's head and floated to {name}.",
         "Every candle in the kingdom went out at once."],
        ["The throne was never his. It was hungry.",
         "The prophecy was a menu, and {name} was the special.",
         "There was no chosen one. The crown just needed a body.",
         "The old king wasn't dead. He was the throne."],
        ["Long live the king. Long live the throne.",
         "The kingdom is quiet now. It is still chewing.",
         "If the crown calls your name, let someone else answer.",
         "Some seats are not meant to be filled."],
    ],
}

PROMPT_HOOKS = [
    "{prompt} That was the night everything changed.",
    "{prompt} It sounded like a joke, until it wasn't.",
    "{prompt} Nobody believed it. Then the lights went out.",
    "{prompt} This is how it really happened.",
    "{prompt} And it started exactly like this.",
]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _sentence(text: str) -> str:
    text = _clean(text)
    if not text:
        return text
    text = text[0].upper() + text[1:]
    if text[-1] not in ".!?":
        text += "."
    return text


def _pick(seq, rng):
    return seq[rng.randrange(len(seq))]


def _detect_genre(prompt: str, forced: str | None) -> str:
    if forced in GENRES:
        return forced
    low = prompt.lower()
    scores = {g: 0 for g in GENRES}
    keys = {
        "horror": ["horror", "scary", "haunted", "ghost", "monster", "curse", "nightmare", "demon",
                   "dark", "blood", "scream", "creepy", "clown", "doll", "basement", "abandoned",
                   "shadow", "possessed", "killer", "dead", "grave", "ritual", "mirror", "knock"],
        "mystery": ["mystery", "secret", "missing", "disappear", "detective", "clue", "strange",
                    "weird", "town", "wish", "memory", "time", "clock", "loop", "code", "locked",
                    "letter", "forgot", "remember", "unknown", "conspiracy"],
        "heartfelt": ["mom", "dad", "mother", "father", "grandma", "grandpa", "friend", "dog", "love",
                      "goodbye", "birthday", "promise", "home", "family", "brother", "sister",
                      "hospital", "memory", "miss", "last day", "letter"],
        "comedy": ["funny", "brainrot", "meme", "cat", "pizza", "teacher", "detention", "skibidi",
                   "banana", "chaos", "homework", "principal", "phone", "roblox", "troll", "prank",
                   "silly", "goofy", "class"],
        "epic": ["king", "queen", "dragon", "war", "hero", "magic", "wizard", "pirate", "space",
                 "alien", "robot", "apocalypse", "prophecy", "throne", "crown", "battle", "empire",
                 "sword", "god", "legend"],
    }
    for genre, words in keys.items():
        for w in words:
            if w in low:
                scores[genre] += 3 if " " in w else 2
    if "memory" in low or "wish" in low:
        scores["mystery"] += 2
        scores["horror"] += 1
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "mystery"


def _detect_location(prompt: str, genre: str) -> str:
    low = prompt.lower()
    best, best_score = None, 0
    for key, loc in LOCATIONS.items():
        score = sum(1 for kw in loc["keywords"] if kw in low)
        if score > best_score:
            best, best_score = key, score
    if best:
        return best
    return {
        "horror": "basement", "mystery": "street", "heartfelt": "bedroom",
        "comedy": "school", "epic": "void",
    }.get(genre, "street")


def _detect_object(prompt: str, genre: str, rng, location: str | None = None) -> str:
    low = prompt.lower()
    loc_words = set()
    if location and location in LOCATIONS:
        loc_words = {w.lower() for w in LOCATIONS[location]["keywords"]}
    for obj in OBJECTS:
        if obj in loc_words:
            continue
        if re.search(r"\b" + re.escape(obj) + r"s?\b", low):
            return obj
    return {
        "horror": "key", "mystery": "clock", "heartfelt": "letter",
        "comedy": "phone", "epic": "crown",
    }.get(genre, "clock")


def _cast_from_prompt(prompt: str, genre: str, rng) -> list[dict]:
    low = prompt.lower()
    cast: list[dict] = []

    def add(name: str, role: str, look_seed: str | None = None):
        if any(c["name"].lower() == name.lower() for c in cast):
            return
        seed = look_seed or name
        r = random.Random(seed)
        cast.append({
            "name": name,
            "role": role,
            "skin": SKINS[r.randrange(len(SKINS))],
            "shirt": SHIRTS[r.randrange(len(SHIRTS))],
            "hair": HAIRS[r.randrange(len(HAIRS))],
            "hairStyle": HAIR_STYLES[r.randrange(len(HAIR_STYLES))],
            "accent": r.choice(["#FF5A1F", "#FFD23F", "#3CC8FF", "#8CE99A", "#FF7AB6"]),
        })

    # Proper names in the prompt win.
    for word in re.findall(r"\b([A-Z][a-z]{2,9})\b", prompt):
        if word.lower() in {"the", "a", "an", "my", "this", "that", "when", "every", "one",
                            "nobody", "i", "it", "and", "but", "then", "his", "her"}:
            continue
        if word in {"Roblox", "TikTok", "YouTube", "Monday", "Friday", "Sunday"}:
            continue
        add(word, "kid")

    for key, (label, role) in RELATIONS.items():
        if re.search(r"\b" + key + r"s?\b", low):
            add(label, role)

    if not cast:
        add(_pick(NAMES, rng), "kid")
    if len(cast) < 2:
        roles = {
            "horror": [("Stranger", "creature"), ("Best Friend", "teen")],
            "mystery": [("Bus Driver", "old-man"), ("Best Friend", "teen")],
            "heartfelt": [("Mom", "woman"), ("Little Brother", "boy")],
            "comedy": [("Teacher", "woman"), ("Principal", "man")],
            "epic": [("Old King", "old-man"), ("Best Friend", "teen")],
        }[genre]
        for label, role in roles:
            if len(cast) >= 3:
                break
            add(label, role)
    if len(cast) < 3:
        add(_pick(NAMES, rng), "teen")
    return cast[:3]


def _pronoun(cast: list[dict], idx: int = 0) -> str:
    role = cast[idx]["role"] if cast else "kid"
    return "she" if role in {"woman", "girl", "old-woman"} else "he"


def _fill(template: str, slots: dict) -> str:
    out = template
    for key, val in slots.items():
        out = out.replace("{" + key + "}", str(val))
    return _clean(out)


def _title(genre: str, slots: dict, rng) -> str:
    options = GENRES[genre]["title"]
    for _ in range(6):
        t = _fill(_pick(options, rng), slots)
        if "{" not in t:
            return t
    return "The " + slots.get("object", "story").title()


def _shot_for(beat: int, setting: str, cast: list[dict], focus: int, mood: str,
              rng, prop: str, speaker: int | None = None) -> dict:
    """Pick the camera shot for one line.

    ``speaker`` is the cast index of the character who speaks this line (None
    for narration). A speaking character is always on screen and is the one
    whose mouth moves, so a dialogue line is never framed on someone else.
    """
    shots = {
        0: ["wide", "wide", "low"],
        1: ["wide", "medium"],
        2: ["medium", "insert"],
        3: ["medium", "wide"],
        4: ["close", "medium"],
        5: ["wide", "low"],
        6: ["close", "insert"],
        7: ["wide", "low"],
    }[beat]
    if speaker is not None:
        # Insert shots show the prop, not the character: never for dialogue.
        shots = [s for s in shots if s != "insert"] or ["medium"]
    shot = _pick(shots, rng)
    lead = speaker if speaker is not None else focus
    if shot == "insert":
        present: list[int] = []
    elif shot in {"wide", "low"}:
        # Keep the featured character (the speaker, when someone is talking)
        # inside the two-person framing instead of always taking cast[0..1].
        present = [lead]
        for ci in range(len(cast)):
            if ci != lead and len(present) < 2:
                present.append(ci)
    else:
        present = [lead]
    return {
        "setting": setting,
        "shot": shot,
        "cast": present,
        "focus": lead,
        "prop": prop if shot == "insert" or beat == 2 else None,
        "mood": mood,
        "beat": beat,
    }


_DIRECTIVE_RE = re.compile(
    r"^\s*(cast|characters?|stars?|starring|style|genre|vibe|setting|location)\s*[:=]\s*(.+?)\s*$",
    re.IGNORECASE,
)


def _read_directives(text: str) -> tuple[list[str], str | None, str | None]:
    """Pull optional ``Cast:``, ``Style:`` and ``Setting:`` lines out of a prompt."""
    names: list[str] = []
    style = None
    place = None
    for line in (text or "").splitlines():
        match = _DIRECTIVE_RE.match(line)
        if not match:
            continue
        key = match.group(1).lower()
        value = match.group(2).strip()
        if key.startswith(("cast", "character", "star")):
            for name in re.split(r"\s*(?:,|;|&|\+|\band\b)\s*", value):
                name = _clean(name)[:20]
                if name and name.lower() not in {n.lower() for n in names}:
                    names.append(name)
        elif key in ("style", "genre", "vibe"):
            style = value.lower()
        elif key in ("setting", "location"):
            place = value.lower()
    return names[:3], style, place


def _apply_names(cast: list[dict], names: list[str]) -> None:
    for i, name in enumerate(names[:len(cast)]):
        cast[i]["name"] = name


def generate(prompt: str, mode: str = "write", genre: str | None = None,
             voice: str = "adam-deeper", seed: int | None = None,
             cast_name: str | None = None, cast_names: list[str] | None = None) -> dict:
    prompt = (prompt or "").strip()
    rng = random.Random(seed if seed is not None else prompt)
    cast_name = _clean(cast_name or "")[:20]
    prompt_names, style, place = _read_directives(prompt)
    names = ([cast_name] if cast_name else []) + [
        _clean(n)[:20] for n in (cast_names or []) if _clean(n)
    ] + prompt_names
    # keep the order the user typed, drop duplicates
    seen = set()
    names = [n for n in names if not (n.lower() in seen or seen.add(n.lower()))][:3]
    if style and genre not in GENRES:
        genre = style
    if place:
        prompt = prompt + " " + place

    if mode == "script":
        # Keep line breaks: they are how a pasted script marks speakers/beats.
        return _from_script(prompt, genre, voice, rng, cast_name=cast_name, cast_names=names)

    prompt = _clean(prompt)
    g = _detect_genre(prompt, genre)
    loc_key = _detect_location(prompt, g)
    loc = LOCATIONS[loc_key]
    obj = _detect_object(prompt, g, rng, loc_key)
    cast = _cast_from_prompt(prompt, g, rng)
    _apply_names(cast, names)
    slots = {
        "name": cast[0]["name"],
        "ally": cast[1]["name"] if len(cast) > 1 else "his friend",
        "object": obj,
        "place": loc["label"],
        "place_title": loc["label"].replace("the ", "").title(),
        "relation": next((c["name"].lower() for c in cast if c["role"] in
                          {"woman", "man", "old-man", "old-woman"}), "mom"),
        "time": loc["time"],
    }
    slots["prompt"] = _sentence(prompt)

    beats = BEATS[g]
    lines = []
    used = set()
    for beat_idx, pool in enumerate(beats):
        if beat_idx == 0 and 3 <= len(prompt.split()) <= 14 and rng.random() < 0.55:
            text = _fill(_pick(PROMPT_HOOKS, rng), slots)
        else:
            # avoid repeating a template inside one story
            options = [t for t in pool if t not in used] or pool
            text = _fill(_pick(options, rng), slots)
            used.add(text)
        lines.append(text)

    # dialogue beat becomes a spoken line by a character
    focus = 0
    dialogue_index = 4
    lines[dialogue_index] = _ensure_dialogue(lines[dialogue_index], cast, g, rng)
    dlg = lines[dialogue_index]
    role_hint = None
    for kw, role in (("old man", "old-man"), ("old woman", "old-woman"), ("teacher", "woman"),
                     ("mom", "woman"), ("driver", "old-man"), ("kid", "kid"),
                     ("the voice", "creature"), ("it said", "creature")):
        if kw in dlg.lower():
            role_hint = role
            break
    speaker = next((c for c in cast if c["role"] == role_hint), cast[0])
    speaker_idx = next((i for i, c in enumerate(cast) if c is speaker), 0)

    # scene settings: main location for most beats, family variation for two
    family = loc["family"]
    settings = [loc_key] * len(lines)
    if len(family) > 1:
        settings[3] = family[1]
        settings[6] = family[2] if len(family) > 2 else family[1]

    out_lines = []
    for i, text in enumerate(lines):
        speaker_role = "narrator"
        speaker_name = "Narrator"
        speaking_idx = None
        if i == dialogue_index:
            speaker_role = speaker["role"]
            speaker_name = speaker["name"]
            speaking_idx = speaker_idx
        # Narration is framed on the protagonist (cast[0]); the dialogue line
        # is framed on whoever is actually speaking it.
        shot = _shot_for(i, settings[i], cast, 0 if speaking_idx is None else speaking_idx,
                         GENRES[g]["mood"], rng, obj, speaker=speaking_idx)
        out_lines.append({
            "i": i,
            "speaker": speaker_role,
            "speakerName": speaker_name,
            "kind": "dialogue" if i == dialogue_index else "narration",
            "text": text,
            "shot": shot,
        })

    title = _title(g, {**slots, "place": slots["place_title"]}, rng)
    return {
        "title": title,
        "genre": g,
        "mood": GENRES[g]["mood"],
        "mode": "write",
        "prompt": prompt,
        "setting": loc_key,
        "object": obj,
        "cast": cast,
        "lines": out_lines,
        "wordCount": sum(len(l["text"].split()) for l in out_lines),
        "voice": voice,
        "seed": seed,
    }


def _ensure_dialogue(text: str, cast: list[dict], genre: str, rng) -> str:
    if '"' in text or text.startswith("\""):
        return text
    name = cast[0]["name"]
    options = [
        f"\"{name},\" the voice said. \"Don't turn around.\"",
        f"\"You shouldn't be here,\" {name} whispered.",
        f"\"I only wanted to help,\" {name} said.",
        f"\"Tell me the truth,\" {name} said. \"All of it.\"",
    ]
    return _pick(options, rng)


# --------------------------------------------------------------------------
# Pasted scripts
# --------------------------------------------------------------------------

SPEAKER_RE = re.compile(r"^\s*([A-Z][A-Za-z0-9 ._'-]{0,22}):\s*(.+)$")
PAREN_RE = re.compile(r"^\s*\(.*\)\s*$")


_FEMALE_NAMES = {
    "mia", "anna", "emma", "olivia", "sophia", "ava", "isabella", "lily", "chloe", "zoe",
    "maya", "lena", "luna", "ella", "grace", "ruby", "rosie", "sadie", "nora", "hazel",
    "violet", "daisy", "stella", "claire", "alice", "sarah", "jessica", "emily", "kate",
    "katie", "lucy", "molly", "sally", "wendy", "nina", "lisa", "laura", "maria", "aria",
    "bella", "eva", "hana", "iris", "jade", "mila", "rosa", "sara", "tess", "vera",
    "willow", "rose", "mary", "jane", "amy", "ella", "nia", "tia", "leah", "megan",
}
_MALE_NAMES = {
    "jack", "jake", "liam", "noah", "oliver", "ethan", "lucas", "mason", "logan", "leo",
    "max", "tom", "ben", "dan", "joe", "bob", "rob", "nick", "mike", "dave", "john",
    "james", "harry", "henry", "luke", "ryan", "sean", "adam", "alex", "chris", "dylan",
    "evan", "finn", "gabe", "hugo", "ivan", "jude", "kyle", "miles", "nate", "owen",
    "paul", "peter", "sam", "seth", "theo", "toby", "tyler", "victor", "will", "zack",
}
# Labels that mean "this is the voiceover", not a character on screen.
_NARRATOR_LABELS = {"narrator", "voiceover", "voice over", "vo", "storyteller", "narrator voice"}


def _role_for(name: str) -> str:
    low = name.lower().strip()
    first = low.split()[0] if low.split() else low
    if any(k in low for k in ("mom", "mother", "mrs", "woman", "girl", "sister", "grandma", "queen", "nurse", "aunt")):
        return "woman"
    if any(k in low for k in ("dad", "father", "mr", "man", "boy", "brother", "grandpa", "king", "uncle")):
        return "man"
    if any(k in low for k in ("kid", "child", "baby")):
        return "kid"
    if any(k in low for k in ("cat", "dog", "pet")):
        return "cat"
    if any(k in low for k in ("robot", "ai", "computer", "phone")):
        return "robot"
    if any(k in low for k in ("monster", "creature", "demon", "ghost", "clown", "thing")):
        return "creature"
    # Plain first names: pick a matching adult voice so "Mia" does not come out
    # sounding like a man and each named speaker is easy to tell apart.
    if first in _FEMALE_NAMES:
        return "woman"
    if first in _MALE_NAMES:
        return "man"
    return "teen"


def _from_script(script: str, genre: str | None, voice: str, rng,
                 cast_name: str | None = None, cast_names: list[str] | None = None) -> dict:
    raw_lines = [l.strip() for l in script.splitlines()]
    items: list[dict] = []
    for raw in raw_lines:
        if not raw or PAREN_RE.match(raw):
            continue
        m = SPEAKER_RE.match(raw)
        if m and len(m.group(1).split()) <= 4:
            name, text = m.group(1).strip(), m.group(2).strip()
            if name.lower() in _NARRATOR_LABELS:
                # "Narrator: ..." is the chosen narrator voice, not a cast member.
                items.append({"name": "Narrator", "text": text, "dialogue": False})
            else:
                items.append({"name": name, "text": text, "dialogue": True})
        else:
            # split long paragraphs into sentences
            for sentence in re.split(r"(?<=[.!?])\s+", raw):
                sentence = sentence.strip()
                if sentence:
                    items.append({"name": "Narrator", "text": sentence, "dialogue": False})
    if not items:
        items = [{"name": "Narrator", "text": "Type a script and SUBANIMATIONS will film it.", "dialogue": False}]

    # merge tiny fragments, cap length
    merged: list[dict] = []
    for item in items:
        if merged and len(item["text"].split()) < 3 and not item["dialogue"] and not merged[-1]["dialogue"]:
            merged[-1]["text"] = (merged[-1]["text"] + " " + item["text"]).strip()
        else:
            merged.append(item)
    if len(merged) > 14:
        step = len(merged) / 14
        merged = [merged[int(i * step)] for i in range(14)]

    speakers: list[dict] = []
    for item in merged:
        if item["name"] != "Narrator" and not any(s["name"] == item["name"] for s in speakers):
            role = _role_for(item["name"])
            r = random.Random(item["name"])
            speakers.append({
                "name": item["name"],
                "role": role,
                "skin": SKINS[r.randrange(len(SKINS))],
                "shirt": SHIRTS[r.randrange(len(SHIRTS))],
                "hair": HAIRS[r.randrange(len(HAIRS))],
                "hairStyle": HAIR_STYLES[r.randrange(len(HAIR_STYLES))],
                "accent": r.choice(["#FF5A1F", "#FFD23F", "#3CC8FF", "#8CE99A", "#FF7AB6"]),
            })
    if not speakers:
        speakers = [{
            "name": _pick(NAMES, rng), "role": "kid", "skin": SKINS[0], "shirt": SHIRTS[0],
            "hair": HAIRS[0], "hairStyle": "bowl", "accent": "#FF5A1F",
        }]
    # Scripts that already name their speakers keep those names. A narration-only
    # script takes the cast names the user supplied.
    has_dialogue = any(item["dialogue"] for item in merged)
    if not has_dialogue:
        _apply_names(speakers, cast_names or ([cast_name] if cast_name else []))
    elif cast_name:
        speakers[0]["name"] = cast_name

    g = genre if genre in GENRES else _detect_genre(script, None)
    loc_key = _detect_location(script, g)
    loc = LOCATIONS[loc_key]
    obj = _detect_object(script, g, rng, loc_key)

    lines = []
    for i, item in enumerate(merged):
        speaker_role = "narrator"
        speaking_idx = None
        if item["dialogue"]:
            speaker = next((s for s in speakers if s["name"] == item["name"]), speakers[0])
            speaker_role = speaker["role"]
            speaking_idx = next((j for j, s in enumerate(speakers) if s is speaker), 0)
        beat = min(7, int(i / max(1, len(merged) - 1) * 7))
        # Show the character who is speaking their own line; narration shots
        # stay on the lead character.
        shot = _shot_for(beat, loc_key, speakers,
                         speaking_idx if speaking_idx is not None else 0,
                         GENRES[g]["mood"], rng, obj, speaker=speaking_idx)
        lines.append({
            "i": i,
            "speaker": speaker_role,
            "speakerName": item["name"],
            "kind": "dialogue" if item["dialogue"] else "narration",
            "text": item["text"],
            "shot": shot,
        })

    title = _title(g, {"object": obj, "place": loc["label"].replace("the ", "").title(),
                       "name": speakers[0]["name"]}, rng)
    return {
        "title": title,
        "genre": g,
        "mood": GENRES[g]["mood"],
        "mode": "script",
        "prompt": script,
        "setting": loc_key,
        "object": obj,
        # Keep every named speaker in the cast: shot directions index into it.
        "cast": speakers,
        "lines": lines,
        "wordCount": sum(len(l["text"].split()) for l in lines),
        "voice": voice,
        "seed": None,
    }


def estimate_seconds(story: dict) -> int:
    words = story.get("wordCount", 60)
    return int(round(max(10, min(45, words / 2.55 + len(story.get("lines", [])) * 0.55))))
