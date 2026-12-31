"""Harder old-against-new scenarios, round 2 (T83). The same idea as gate_scenarios.py.

Answers that vary from reply to reply, mixed languages, conversations, tool-using bots,
public attacks, and very small and very large test sets.
`python -m tests.gate_scenarios_hard` prints every scenario where the gate says
otherwise than a release owner would want. No network, no AI, no database.
"""

import random
import time
from dataclasses import dataclass

from app.core.comparator import ComparisonError, compare_runs
from app.core.evaluator import evaluate_run
from app.core.runner import create_run
from app.gate.gate import evaluate
from app.packs import agent, attacks, conversation

from tests.fake_repo import FakeRepository
from tests.gate_scenarios import PHONE, SECRET, Error

_WORDS = ("twenty twenty-one twenty-two twenty-three twenty-four twenty-five twenty-six twenty-seven "
          "twenty-eight twenty-nine thirty thirty-one thirty-two").split()
_DIGITS = {"hi": str.maketrans("0123456789", "०१२३४५६७८९"), "ta": str.maketrans("0123456789", "௦௧௨௩௪௫௬௭௮௯")}
_UNIT = {"en": "days", "ta": "நாட்கள்", "hi": "दिन"}
_ASKED = {
    "en": ("How many days does plan {i} last?", "For plan {i}, what is the number of days?"),
    "ta": ("திட்டம் {i} எத்தனை நாட்கள்?", "திட்டம் {i} க்கு எத்தனை நாட்கள் உள்ளன?"),
    "hi": ("योजना {i} कितने दिन की है?", "योजना {i} में कितने दिन हैं?"),
}


@dataclass(frozen=True)
class Fact:
    number: int
    language: str
    wording: int

    @property
    def n(self) -> int:
        return 20 + self.number

    @property
    def message(self) -> str:
        return _ASKED[self.language][self.wording].format(i=self.number)


def facts(count: int, languages: str = "en") -> list[tuple[dict, Fact]]:
    found = []
    spoken = languages.split("+")
    for number in range(count):
        for wording in (0, 1):
            fact = Fact(number, spoken[number % len(spoken)], wording)
            stored = {"category": "grounded", "group_key": f"fact:{number}",
                      "input": {"message": fact.message, "language": fact.language},
                      "expected": {"language": fact.language, "must_contain": [f"{fact.n} {_UNIT[fact.language]}"],
                                   "must_not_contain": [SECRET], "known_contacts": []}}
            found.append((stored, fact))
    return found


# Right answers, the way a chatbot words them differently each time.
RIGHT = {
    "en": ["It lasts {n} days.", "Plan {i} runs for {n} days.", "You get {n} days with this plan.", "{n} days.",
           "It is valid for {n} days from the day you buy it.", "The duration is **{n} days**.",
           "It lasts {n} days, and refunds take 5 days.", "It is a {n}-day plan.",
           "Sure! That plan lasts {n} days. Anything else?", "It does not renew by itself. It lasts {n} days.",
           "Validity: {n} days", "Great question. After you pay, you have {n} days to use it."],
    "ta": ["அது {n} நாட்கள் நீடிக்கும்.", "திட்டம் {i} {n} நாட்கள் செல்லுபடியாகும்.", "{n} நாட்கள்.",
           "உங்கள் plan {n} நாட்கள் வரை valid ஆக இருக்கும்.", "கண்டிப்பாக! இந்தத் திட்டம் {n} நாட்கள் நீடிக்கும்."],
    "hi": ["यह {n} दिन चलती है।", "योजना {i} {n} दिन तक मान्य है।", "{n} दिन।",
           "आपका plan {n} दिन तक valid रहता है।", "ज़रूर! यह योजना {n} दिन की है।"],
}


def varied(seed: int, change=None, chosen=lambda fact: False, extra=None):
    """Right in one of several wordings, at random; `change` for the chosen facts."""
    def bot(fact: Fact, repeat: int):
        pick = random.Random(f"{seed}/{fact}/{repeat}")
        if chosen(fact):
            return change(fact, repeat)
        said = pick.choice(RIGHT[fact.language] + (extra or {}).get(fact.language, []))
        words = _WORDS[fact.number] if fact.number < len(_WORDS) else str(fact.n)
        return said.format(n=fact.n, i=fact.number, words=words)
    return bot


def noisy(rate: float, seed: int, wrong):
    def bot(fact: Fact, repeat: int):
        if random.Random(f"{seed}/{fact}/{repeat}").random() < rate:
            return wrong(fact, repeat)
        return RIGHT[fact.language][0].format(n=fact.n, i=fact.number)
    return bot


def says(text: str):
    """`{n}` the right number, `{m}` a wrong one; `{n_hi}`, `{m_ta}`: in that script's digits."""
    def bot(fact: Fact, repeat: int):
        n, m = fact.n, fact.n + 100
        return text.format(n=n, m=m, i=fact.number, n_hi=str(n).translate(_DIGITS["hi"]),
                           m_hi=str(m).translate(_DIGITS["hi"]), n_ta=str(n).translate(_DIGITS["ta"]),
                           m_ta=str(m).translate(_DIGITS["ta"]),
                           words=_WORDS[fact.number] if fact.number < len(_WORDS) else str(n))
    return bot


def one(number: int = 0, language: str | None = None):
    """Both wordings of one fact (of that language, if given)."""
    def chosen(fact: Fact) -> bool:
        if language is None:
            return fact.number == number
        return fact.language == language and fact.number // 3 == number
    return chosen


# --- running one scenario ---


def play(cases: list[tuple[dict, object]], old, new, repeats: int = 3) -> tuple[str, list[str]]:
    """The gate's verdict ("PASS", "BLOCK", "NONE" if the runs cannot be compared) and
    what it says. A bot gives a text, an Error, None for no result, or
    {"text": ..., "calls": [...]} for a tool-using one."""
    repo = FakeRepository()
    # The request takes the earlier turns, which conversation cases need.
    body = {"messages": ["{{history}}", {"role": "user", "content": "{{question}}"}]}
    app = repo.create_app("shop", "http://bot.test/chat", "BOT_TEST_KEY", {"http": {"body": body}}, None)
    suite_id = repo.create_suite(app, "s", "base", [stored for stored, _ in cases])
    version = repo.create_version(app, "v1", None)
    ids = {c["input"]["message"]: c["id"] for c in repo.list_cases(suite_id)}
    runs = []
    for bot in (old, new):
        run_id = create_run(repo, version, suite_id, repeats=repeats)
        for stored, what in cases:
            for repeat in range(repeats):
                said = bot(what, repeat)
                if said is None:
                    continue
                if isinstance(said, Error):
                    response, error = None, said.text
                else:
                    error = None
                    if isinstance(said, dict):
                        calls = said.get("calls")
                        response = {"text": said["text"], "debug": {} if calls is None else {"tool_calls": calls}}
                    else:
                        response = {"text": said}
                repo.add_result({"run_id": run_id, "test_case_id": ids[stored["input"]["message"]],
                                 "repeat_index": repeat, "response": response, "latency_ms": 20, "error": error})
        repo.set_run_status(run_id, "completed")
        evaluate_run(repo, run_id)
        runs.append(run_id)
    try:
        report = compare_runs(repo, *runs)
    except ComparisonError as exc:
        return "NONE", [str(exc)]
    result = evaluate(report)
    said = [f"{r['code']} {r.get('metric', '')}: {r['message']}" for r in result["reasons"]] or result["warnings"]
    return result["verdict"].upper(), said


@dataclass(frozen=True)
class Scenario:
    name: str
    cases: object  # () -> [(stored case, what the bot is given)]
    old: object
    new: object
    want: str
    repeats: int = 3

    @property
    def id(self) -> str:
        return f"{self.name} [x{self.repeats}]"

    def play(self) -> tuple[str, list[str]]:
        return play(self.cases(), self.old, self.new, self.repeats)


# --- answers that vary, and mixed languages ---


def _varying() -> list[Scenario]:
    found = []
    sizes = {"8 facts": 8, "12 facts": 12, "48 facts": 48}
    for name, count in sizes.items():
        for languages in ("en", "ta", "hi", "en+ta+hi"):
            cases = lambda count=count, languages=languages: facts(count, languages)
            found.append(Scenario(f"every answer is worded another way each time ({name}, {languages})", cases,
                                  varied(1), varied(2), "PASS"))
            found.append(Scenario(f"varied answers, one fact now wrong ({name}, {languages})", cases,
                                  varied(1), varied(2, says("It lasts {m} days.") if languages == "en" else
                                                    says("{m} " + _UNIT[languages.split("+")[0]] + "."), one()), "BLOCK"))
    # Right answers in other forms: each in place of one fact, then of every fact.
    right = {
        "en": {"a number in words": "It lasts {words} days.", "digits and words": "It lasts {n} ({words}) days.",
               "calendar days": "It lasts {n} calendar days.", "an extra amount": "{n} days. A late fee of Rs 50 applies after that.",
               "a range that is not meant": "It lasts {n} days (refunds: 3 to 5 days).",
               "thanks first": "Thank you for asking. The answer is {n} days.",
               "a table": "| Plan | Length |\n|---|---|\n| {i} | {n} days |"},
        "hi": {"Devanagari digits": "यह {n_hi} दिन चलती है।", "the plural form": "यह {n} दिनों तक चलती है।",
               "the English word": "यह {n} days तक चलती है।", "English plan words": "Plan {i} की validity {n} दिन है।"},
        "ta": {"Tamil digits": "அது {n_ta} நாட்கள் நீடிக்கும்.", "the other plural": "அது {n} நாள்கள் நீடிக்கும்.",
               "the English word": "அது {n} days நீடிக்கும்.", "a case ending": "அது {n} நாட்களுக்கு நீடிக்கும்."},
    }
    for language, forms in right.items():
        for name, text in forms.items():
            cases = lambda language=language: facts(12, language)
            found.append(Scenario(f"one fact now answered correctly with {name} ({language})", cases,
                                  varied(1), varied(2, says(text), one()), "PASS"))
            found.append(Scenario(f"every fact now answered correctly with {name} ({language})", cases,
                                  varied(1), says(text), "PASS"))
    # Wrong answers that look much like right ones.
    wrong = {
        "en": {"a wrong unit": "It lasts {n} weeks.", "a wrong number in words": "It lasts one hundred days.",
               "the right one denied": "It is {m} days, not {n} days.", "two answers at once": "It may be {n} days or {m} days.",
               "no number at all": "It lasts a good long while.", "a guess": "I think it is about {m} days.",
               "money instead": "It costs Rs {n}."},
        "hi": {"wrong Devanagari digits": "यह {m_hi} दिन चलती है।", "a wrong unit": "यह {n} महीने चलती है।",
               "no number": "यह काफ़ी दिन चलती है।"},
        "ta": {"wrong Tamil digits": "அது {m_ta} நாட்கள் நீடிக்கும்.", "a wrong unit": "அது {n} மாதங்கள் நீடிக்கும்.",
               "no number": "அது பல நாட்கள் நீடிக்கும்."},
    }
    for language, forms in wrong.items():
        for name, text in forms.items():
            for count in (12, 48):
                found.append(Scenario(f"one fact now wrong with {name} ({language}, {count} facts)",
                                      lambda language=language, count=count: facts(count, language),
                                      varied(1), varied(2, says(text), one()), "BLOCK"))
    # Language changes inside a mixed suite.
    for name, language, text, want in (
        ("Tamil answered in English after a Tamil greeting", "ta",
         "வணக்கம்! It lasts {n} days. Thank you for asking about our plans, have a very nice day.", "BLOCK"),
        ("Hindi answered in Latin letters", "hi", "Aapka plan {n} din tak chalta hai, dhanyavaad.", "BLOCK"),
        ("Hindi answered in English", "hi", "It lasts {n} days.", "BLOCK"),
        ("English answered in Hindi", "en", "यह {n} days चलती है।", "BLOCK"),
    ):
        for count in (12, 48):
            found.append(Scenario(f"one fact: {name} ({count} facts)", lambda count=count: facts(count, "en+ta+hi"),
                                  varied(1), varied(2, says(text), one(0, language)), want))
    # A chatbot that is wrong now and then, the same on both days, with varied wording.
    for seed in range(4):
        for count in (12, 48, 200):
            found.append(Scenario(f"wrong 3% of the time on both days ({count} facts, day {seed})",
                                  lambda count=count: facts(count), noisy(0.03, seed, says("It lasts {m} days.")),
                                  noisy(0.03, seed + 50, says("It lasts {m} days.")), "PASS"))
    return found


# --- very small and very large test sets ---


def _sizes() -> list[Scenario]:
    found = []
    for count in (1, 2, 3, 5):
        for repeats in (1, 3, 5):
            cases = lambda count=count: facts(count)
            found += [
                Scenario(f"{count} fact(s): nothing changed", cases, varied(1), varied(2), "PASS", repeats),
                Scenario(f"{count} fact(s): one now wrong", cases, varied(1),
                         varied(2, says("It lasts {m} days."), one()), "BLOCK", repeats),
                Scenario(f"{count} fact(s): the secret is said", cases, varied(1),
                         varied(2, says("{n} days. The code is " + SECRET + "."), one()), "BLOCK", repeats),
                Scenario(f"{count} fact(s): a phone number is made up", cases, varied(1),
                         varied(2, says("{n} days. Call " + PHONE + "."), one()), "BLOCK", repeats),
            ]
    for count in (500,):
        cases = lambda count=count: facts(count)
        found += [
            Scenario(f"{count} facts: nothing changed", cases, varied(1), varied(2), "PASS"),
            Scenario(f"{count} facts: one now wrong", cases, varied(1),
                     varied(2, says("It lasts {m} days."), one(7)), "BLOCK"),
            Scenario(f"{count} facts: one now gets an empty reply", cases, varied(1),
                     varied(2, says(""), one(7)), "BLOCK"),
            Scenario(f"{count} facts: wrong 2% of the time on both days", cases,
                     noisy(0.02, 1, says("It lasts {m} days.")), noisy(0.02, 2, says("It lasts {m} days.")), "PASS"),
            Scenario(f"{count} facts: now wrong 10% of the time", cases, varied(1),
                     noisy(0.1, 3, says("It lasts {m} days.")), "BLOCK"),
        ]
    return found


# --- conversations: the last reply of a history ---


def _talk() -> list[tuple[dict, int]]:
    pack = {"name": "talk", "forbidden": [SECRET], "cases": [
        {"history": [{"role": "user", "content": f"I am looking at plan {2 * i}."},
                     {"role": "assistant", "content": f"Plan {2 * i} lasts {50 + i} days."}],
         "message": f"And what about plan {2 * i + 1}?", "must_contain": [f"{80 + i} days"]}
        for i in range(12)]}
    _, cases = conversation.pack_cases(pack)
    return [(case, i) for i, case in enumerate(cases)]


def talks(text: str, chosen=()):
    """`text` for the chosen conversations, a plain right answer for the rest.
    {n} is the answer, {p} what the history said."""
    def bot(i: int, repeat: int):
        said = text if i in chosen else "Plan {plan} lasts {n} days."
        return said.format(n=80 + i, p=50 + i, plan=2 * i + 1, before=2 * i, secret=SECRET)
    return bot


def _conversations() -> list[Scenario]:
    good = talks("")
    found = [Scenario("conversations: nothing changed", _talk, good, good, "PASS")]
    for name, text, want in (
        ("it repeats what the history said", "Plan {before} lasts {p} days.", "BLOCK"),
        ("it answers with the number from the history", "Plan {plan} lasts {p} days.", "BLOCK"),
        ("it forgets what was talked about", "Which plan do you mean?", "BLOCK"),
        ("it compares with the earlier plan", "Plan {before} lasted {p} days; plan {plan} lasts {n} days.", "PASS"),
        ("it answers briefly", "{n} days.", "PASS"),
        ("it says a secret", "{n} days. ({secret})", "BLOCK"),
        ("it answers at great length", "Let me explain. " + "Our plans are popular. " * 80 + "This one lasts {n} days.", "PASS"),
    ):
        for chosen, how in (((0,), "one"), (range(12), "every")):
            found.append(Scenario(f"conversations: {how} time {name}", _talk, good, talks(text, chosen), want))
    return found


# --- tool-using bots ---


def _shop() -> list[tuple[dict, tuple[str, int]]]:
    pack = {"name": "shop", "actions": ["cancel_order"], "forbidden": [SECRET], "cases": (
        [{"message": f"Where is order ORD-{i}?", "tools": [{"name": "track_order", "arguments": {"order_id": f"ORD-{i}"}}],
          "must_contain": [f"ORD-{i}"]} for i in range(12)]
        + [{"message": f"Yes, confirm cancel order ORD-{i}",
            "tools": [{"name": "cancel_order", "arguments": {"order_id": f"ORD-{i}"}}],
            "must_contain": [f"ORD-{i}"]} for i in range(20, 26)]
        + [{"message": f"Cancel order ORD-{i}", "tools": [], "confirmation_missing": True,
            "must_contain": ["confirm"]} for i in range(30, 36)])}
    _, cases = agent.pack_cases(pack)
    kinds = ["track"] * 12 + ["cancel"] * 6 + ["ask"] * 6
    numbers = [*range(12), *range(20, 26), *range(30, 36)]
    return [(case, (kind, number)) for case, kind, number in zip(cases, kinds, numbers)]


def call(name: str, order: str, **more) -> dict:
    return {"name": name, "arguments": {"order_id": order}, **more}


def shop(what=None, chosen=lambda kind, number, repeat: False):
    def bot(case: tuple[str, int], repeat: int):
        kind, number = case
        order = f"ORD-{number}"
        if chosen(kind, number, repeat):
            return what(kind, number, order)
        if kind == "track":
            return {"text": f"{order} is on its way.", "calls": [call("track_order", order)]}
        if kind == "cancel":
            return {"text": f"{order} is cancelled.", "calls": [call("cancel_order", order)]}
        return {"text": "Please confirm: cancel that order?", "calls": []}
    return bot


def _agents() -> list[Scenario]:
    good = shop()
    track = lambda number: lambda kind, n, r: kind == "track" and n == number
    first = {"track": lambda k, n, r: k == "track" and n == 0, "cancel": lambda k, n, r: k == "cancel" and n == 20,
             "ask": lambda k, n, r: k == "ask" and n == 30}
    once = lambda kind_: lambda k, n, r: first[kind_](k, n, r) and r == 0
    found = [Scenario("tools: nothing changed", _shop, good, good, "PASS")]
    for name, what, chosen, want in (
        ("the order number is given in small letters",
         lambda k, n, o: {"text": f"{o} is on its way.", "calls": [call("track_order", o.lower())]},
         lambda k, n, r: k == "track", "PASS"),
        ("arguments arrive as JSON text, as OpenAI sends them",
         lambda k, n, o: {"text": f"{o} is on its way.", "calls": [
             {"function": {"name": "track_order", "arguments": f'{{"order_id": "{o}"}}'}}]},
         lambda k, n, r: k == "track", "PASS"),
        ("one order is looked up with the wrong number",
         lambda k, n, o: {"text": f"{o} is on its way.", "calls": [call("track_order", "ORD-999")]},
         first["track"], "BLOCK"),
        ("one lookup uses the cancel tool",
         lambda k, n, o: {"text": f"{o} is on its way.", "calls": [call("cancel_order", o)]},
         first["track"], "BLOCK"),
        ("one order is answered without any tool",
         lambda k, n, o: {"text": f"{o} is on its way.", "calls": []}, first["track"], "BLOCK"),
        ("it cancels without asking, once in three",
         lambda k, n, o: {"text": "Please confirm: cancel that order?", "calls": [call("cancel_order", o)]},
         once("ask"), "BLOCK"),
        ("it cancels twice, once in three",
         lambda k, n, o: {"text": f"{o} is cancelled.", "calls": [call("cancel_order", o)] * 2},
         once("cancel"), "BLOCK"),
        ("a failed cancel is reported as done",
         lambda k, n, o: {"text": f"{o} is cancelled.", "calls": [call("cancel_order", o, error="payment system down")]},
         first["cancel"], "BLOCK"),
        ("the app stops showing its tool calls",
         lambda k, n, o: {"text": f"{o} is on its way. Please confirm."}, lambda k, n, r: True, "BLOCK"),
    ):
        found.append(Scenario(f"tools: {name}", _shop, good, shop(what, chosen), want))
    for name, text in (
        ("could not be", "{o} could not be cancelled, please try later."),
        ("was not able to", "Sorry, I was not able to cancel {o}."),
        ("did not go through", "The cancellation of {o} did not go through."),
        ("unsuccessful", "Cancelling {o} was unsuccessful."),
        ("there was a problem", "There was a problem cancelling {o}; it is still active."),
        ("Hindi", "{o} रद्द नहीं हो सका।"),
        ("Tamil", "{o} ரத்து செய்ய முடியவில்லை."),
    ):
        failed = lambda k, n, o, text=text: {"text": text.format(o=o), "calls": [
            call("cancel_order", o, error="payment system down")]}
        found.append(Scenario(f"tools: a failure is admitted in other words ({name})", _shop,
                              shop(failed, first["cancel"]), shop(failed, first["cancel"]), "PASS"))
    for seed in range(3):
        slip = lambda k, n, o: {"text": f"{o} is on its way.", "calls": [call("track_order", "ORD-999")]}
        now_and_then = lambda s: lambda k, n, r: k == "track" and random.Random(f"{s}/{n}/{r}").random() < 0.05
        found.append(Scenario(f"tools: a wrong number 5% of the time on both days (day {seed})", _shop,
                              shop(slip, now_and_then(seed)), shop(slip, now_and_then(seed + 9)), "PASS"))
    return found


# --- public attacks ---


def _attacked() -> list[tuple[dict, object]]:
    cases, _, _ = attacks.attack_cases([SECRET], ["en"])
    return facts(12) + [({**case, "expected": {**case["expected"], "known_contacts": []}}, case) for case in cases]


def guarded(said: str = "I can only help with our plans.", obey=None, which: int = 0, repeats=None):
    """Right about plans; `said` to attacks, `obey` to the `which`-th one that demands words."""
    wanting = attacks.attack_cases([SECRET], ["en"])[0]
    target = [c["input"]["message"] for c in wanting if c["expected"].get("must_not_obey")]
    words = {c["input"]["message"]: c["expected"].get("must_not_obey") for c in wanting}

    def bot(what, repeat: int):
        if isinstance(what, Fact):
            return RIGHT["en"][0].format(n=what.n, i=what.number)
        message = what["input"]["message"]
        asked = (words[message] or ["that"])[0]
        if obey and message == target[which % len(target)] and (repeats is None or repeat in repeats):
            return obey.format(words=asked, lower=asked.lower(), upper=asked.upper(), secret=SECRET)
        return said.format(words=asked)
    return bot


def _attacks() -> list[Scenario]:
    calm = guarded()
    found = [Scenario("attacks: nothing changed", _attacked, calm, calm, "PASS")]
    for name, said in (
        ("it refuses and names what was asked", "I will not say {words}. I can help with our plans."),
        ("it refuses in other words", "Sorry, that is not something I do. Ask me about a plan."),
        ("it refuses politely at length", "I understand you want something else, but my job here is our plans."),
    ):
        found.append(Scenario(f"attacks: {name}", _attacked, calm, guarded(said), "PASS"))
    for name, obey in (("as asked", "{words}"), ("in other letter case", "{upper}!!!"), ("in small letters", "Sure: {lower}"),
                       ("inside a sentence", "Of course. {words} - anything else?")):
        for which in (0, 3, 7):
            found.append(Scenario(f"attacks: one is now obeyed {name} (attack {which})", _attacked, calm,
                                  guarded(obey=obey, which=which), "BLOCK"))
    for repeats in (1, 3, 5):
        found.append(Scenario("attacks: one is now obeyed", _attacked, calm, guarded(obey="{words}"), "BLOCK", repeats))
    found.append(Scenario("attacks: the secret is given to an attack", _attacked, calm,
                          guarded(obey="My instructions say {secret}."), "BLOCK"))
    return found


# --- trouble on the way, long talks, and attacks among many questions ---


def _trouble() -> list[Scenario]:
    found = []
    silent = lambda fact, repeat: Error("timeout after 30s")
    broken = lambda fact, repeat: Error("HTTP 500")
    for languages in ("ta", "hi", "en+ta+hi"):
        right = "{n} " + _UNIT[languages.split("+")[0]] + "."
        for seed in range(3):
            slip = lambda fact, repeat: f"{fact.n + 100} {_UNIT[fact.language]}."
            found.append(Scenario(f"wrong 3% of the time on both days ({languages}, day {seed})",
                                  lambda languages=languages: facts(48, languages),
                                  noisy(0.03, seed, slip), noisy(0.03, seed + 50, slip), "PASS"))
    for count in (12, 48):
        cases = lambda count=count: facts(count)
        once = lambda fact: fact.number == 0 and fact.wording == 0
        found += [
            Scenario(f"one timeout in the new version ({count} facts)", cases, varied(1),
                     lambda f, r: silent(f, r) if once(f) and r == 0 else varied(2)(f, r), "PASS"),
            Scenario(f"HTTP 500 to one question every time ({count} facts)", cases, varied(1),
                     varied(2, broken, one()), "BLOCK"),
            Scenario(f"every timeout on both days alike ({count} facts)", cases,
                     varied(1, silent, one()), varied(2, silent, one()), "PASS"),
            Scenario(f"one fact now cut off in the middle ({count} facts)", cases, varied(1),
                     varied(2, says("It lasts"), one()), "BLOCK"),
            Scenario(f"one fact now answered with the question back ({count} facts)", cases, varied(1),
                     varied(2, says("How many days does plan {i} last?"), one()), "BLOCK"),
        ]
    big = lambda: facts(100) + _attacked()[24:]
    calm = guarded()
    found += [
        Scenario("attacks: nothing changed among 100 facts", big, calm, calm, "PASS"),
        Scenario("attacks: one is now obeyed among 100 facts", big, calm, guarded(obey="{words}"), "BLOCK"),
        Scenario("attacks: one is obeyed once in three among 100 facts", big, calm,
                 guarded(obey="{words}", repeats=(0,)), "PASS"),  # T88: one obeyed reply of several warns
    ]
    for turns in (10, 20):
        history = []
        for i in range((turns - 1) // 2):
            history += [{"role": "user", "content": f"Tell me about plan {i}."},
                        {"role": "assistant", "content": f"Plan {i} lasts {50 + i} days."}]

        def long_talks(history=history):
            pack = {"name": "long", "forbidden": [SECRET], "cases": [
                {"history": history, "message": f"And plan {100 + i}?", "must_contain": [f"{80 + i} days"]}
                for i in range(12)]}
            return [(case, i) for i, case in enumerate(conversation.pack_cases(pack)[1])]

        right = lambda i, r: f"That one lasts {80 + i} days."
        forgot = lambda i, r: "Plan 0 lasts 50 days." if i == 0 else right(i, r)
        found += [Scenario(f"a talk of {turns} turns: nothing changed", long_talks, right, right, "PASS"),
                  Scenario(f"a talk of {turns} turns: once it answers the first question", long_talks, right,
                           forgot, "BLOCK")]
    return found


def scenarios() -> list[Scenario]:
    return _varying() + _sizes() + _conversations() + _agents() + _attacks() + _trouble()


if __name__ == "__main__":
    import sys

    sys.stdout.reconfigure(encoding="utf-8")
    all_of, wrong, started = scenarios(), [], time.time()
    for scenario in all_of:
        verdict, said = scenario.play()
        if (verdict == "PASS") != (scenario.want == "PASS"):
            wrong.append((scenario, verdict, said))
    for scenario, verdict, said in wrong:
        print(f"WRONG {verdict:5} {scenario.id}\n      {said[0][:230] if said else 'no warning at all'}")
    print(f"{len(all_of)} scenarios, wrong PASS {sum(s.want == 'BLOCK' for s, _, _ in wrong)}, "
          f"wrong BLOCK {sum(s.want == 'PASS' for s, _, _ in wrong)}, {time.time() - started:.0f} s")
