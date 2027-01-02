"""Reads the quantities in a text: numbers with their units, in digits or words.

"2 hours", "two hours", "2-hour", "120 minutes", "२ घंटे" and "இரண்டு மணி நேரம்"
are one quantity; "12 hours", "2.5 hours" and "2 days" are others. The tables
hold common ways of writing in English, Tamil and Hindi. A number whose unit is
not in them is a bare number; one written in words then counts as plain text.
"""

import re
import unicodedata
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache
from typing import NamedTuple

# 1,234,567 and 12,34,567. In "10,20,30" the commas separate three numbers.
GROUPED = r"(?<!\d)(?<!\d[.,])(?:\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})+,\d{3})(?!,?\d)"

_LETTER = (r"[^\W\d_]|[\u0300-\u036F\u0900-\u0963\u0970-\u097F"
           r"\u0B82-\u0BE5\u0BF0-\u0BF8\u0BFA\u200C\u200D]")
_TOKENS = re.compile(rf"""
    (?P<whole>  \d+(?:\.\d+){{2,}} | \d+(?:/\d+)+ | \d+(?:[-\u2011]\d+){{2,}} | \d+(?::\d+){{2,}} )
  | (?P<clock>  (?:[01]?\d|2[0-4]):[0-5]\d(?!\d) )
  | (?P<ratio>  \d+:\d+ )
  | (?P<number> {GROUPED}(?:\.\d+)? | \d+(?:\.\d+)? | (?<![\w.])\.\d+ )(?P<part>[¼½¾])?
  | (?P<half>   [ap]\.?m\b\.? )
  | (?P<oclock> o['’]clock )
  | (?P<word>   (?:{_LETTER})+ )
  | (?P<symbol> \S )
""", re.VERBOSE | re.IGNORECASE)


class _Token(NamedTuple):
    kind: str
    key: str  # folded text, to look up in the tables
    start: int
    end: int


# One word can be spelled with or without the dot below, with either nasal sign.
_SPELLING = str.maketrans({"\u093C": None, "\u200C": None, "\u200D": None, "ँ": "ं", "ई": "इ"})


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).casefold().translate(_SPELLING)
    text = re.sub(r"[ङञणनम]्(?=[क-ह])", "ं", text)
    return re.sub(r"[\u2010-\u2015\u2212]", "-", text)


def _table(entries: dict) -> dict:
    """{"word word": value} as {folded word: value}."""
    return {_fold(word): value for words, value in entries.items() for word in words.split()}


# --- numbers in words --------------------------------------------------------

_ENGLISH = """zero one two three four five six seven eight nine ten eleven twelve thirteen
fourteen fifteen sixteen seventeen eighteen nineteen""".split()
_HINDI = """शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पन्द्रह सोलह सत्रह
अठारह उन्नीस बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस
तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चौवालीस
पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास इक्यावन बावन तिरेपन चौवन पचपन छप्पन सत्तावन
अट्ठावन उनसठ साठ इकसठ बासठ तिरेसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर
तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी
छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानबे बानबे तिरानबे चौरानबे पंचानबे छियानबे सत्तानबे
अट्ठानबे निन्यानबे""".split()
_TAMIL = """பூஜ்யம் ஒன்று இரண்டு மூன்று நான்கு ஐந்து ஆறு ஏழு எட்டு ஒன்பது பத்து பதினொன்று
பன்னிரண்டு பதின்மூன்று பதினான்கு பதினைந்து பதினாறு பதினேழு பதினெட்டு பத்தொன்பது""".split()

_SMALL = {_fold(w): n for words in (_ENGLISH, _HINDI, _TAMIL) for n, w in enumerate(words)}
_SMALL |= {w: n * 10 for n, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), 2)}
_SMALL |= {_fold(w).replace("नबे", "नवे"): n for n, w in enumerate(_HINDI) if n > 90}
_SMALL |= _table({
    "ஒரு ஓர்": 1, "ரெண்டு": 2, "மூணு": 3, "நாலு": 4, "அஞ்சு": 5, "பதினொரு": 11, "பதிமூன்று": 13,
    "छः छे": 6, "अट्ठारह": 18, "अठाईस अठ्ठाईस": 28, "उन्तीस": 29, "उन्तालीस": 39, "चवालीस": 44,
    "तिरपन": 53, "उन्यासी": 79, "पचानवे पचानबे": 95,
    "half ½ அரை आधा आधे आधी": Fraction(1, 2), "¼": Fraction(1, 4), "¾": Fraction(3, 4),
    "ஒன்றரை डेढ़": Fraction(3, 2), "இரண்டரை ढाई": Fraction(5, 2),
})
# Tamil joins tens and ones: இருபத்தி நான்கு, இருபத்துநான்கு, இருபத்தைந்து. The
# vowel that starts the second word then becomes a vowel sign.
_SIGNS = {"ஒ": "ொ", "இ": "ி", "ஐ": "ை", "ஆ": "ா", "ஏ": "ே", "எ": "ெ"}
for _n, (_word, _stem) in enumerate((
    ("இருபது", "இருபத்த"), ("முப்பது", "முப்பத்த"), ("நாற்பது", "நாற்பத்த"), ("ஐம்பது", "ஐம்பத்த"),
    ("அறுபது", "அறுபத்த"), ("எழுபது", "எழுபத்த"), ("எண்பது", "எண்பத்த"), ("தொண்ணூறு", "தொண்ணூற்ற"),
), 2):
    _SMALL |= {_fold(w): _n * 10 for w in (_word, _stem + "ு", _stem + "ி")}
    for _one, _end in [*enumerate(_TAMIL[1:10], 1), (1, "ஒரு")]:
        for _joined in (_stem + "ு" + _end, _stem + "ி" + _end,
                        _stem + _SIGNS.get(_end[0], "ு" + _end[0]) + _end[1:]):
            _SMALL[_fold(_joined)] = _n * 10 + _one
for _stem, _n in {"நூ": 1, "இருநூ": 2, "முந்நூ": 3, "முன்னூ": 3, "நானூ": 4, "ஐநூ": 5, "ஐந்நூ": 5,
                  "அறுநூ": 6, "எழுநூ": 7, "எண்ணூ": 8, "எண்நூ": 8}.items():
    _SMALL |= {_fold(_stem + "று"): _n * 100, _fold(_stem + "ற்று"): _n * 100}

_SCALES = _table({
    "hundred सौ": 100, "thousand k ஆயிரம் ஆயிரத்து हज़ार": 1000,
    "lakh lakhs lac லட்சம் லட்சத்து இலட்சம் लाख": 10**5, "million mn மில்லியன் मिलियन": 10**6,
    "crore crores கோடி करोड़": 10**7, "billion bn பில்லியன் बिलियन": 10**9,
})

# A number and its unit in one word.
_WHOLE = {w: (n, "nth") for n, w in enumerate(
    """first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth
    thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth""".split(), 1)}
_WHOLE |= {"thirtieth": (30, "nth"), "twice": (2, "times"), "thrice": (3, "times")}
_ORDINAL_ENDINGS = [(_fold(end), rest) for end, rest in (
    ("वाँ", ""), ("वीं", ""), ("वें", ""), ("ாம்", "ு"), ("ாவது", "ு"))]  # पाँचवीं, ஐந்தாம்

# --- units -------------------------------------------------------------------

# Units of one kind convert into each other. A month is not a number of days.
_UNITS = _table({
    "sec secs second seconds सेकंड सेकेंड": ("time", 1),
    "min mins minute minutes मिनट मिनटों": ("time", 60),
    "h hr hrs hour hours घंटा घंटे घंटों": ("time", 3600),
    "day days दिन दिनों दिवस दिवसों कार्यदिवस": ("time", 86400),
    "week weeks wk wks सप्ताह सप्ताहों हफ़्ता हफ़्ते हफ़्तों": ("time", 604800),
    "month months mo महीना महीने महीनों माह": ("month", 1),
    "year years yr yrs साल सालों वर्ष वर्षों": ("month", 12),
    "% percent pct प्रतिशत फ़ीसदी": ("percent", 1),
    "kb केबी கேபி": ("kb", 1), "mb एमबी எம்பி": ("mb", 1),
    "gb gigabyte gigabytes जीबी गीगाबाइट ஜிபி ஜிகாபைட்": ("gb", 1), "tb टीबी டிபி": ("tb", 1),
    "times बार": ("times", 1), "request requests call calls अनुरोध": ("request", 1),
    "o'clock o’clock बजे": ("clock", 1),
    "st nd rd th அன்று ஆம் ம் ந் வது ஆவது तारीख वां वीं वें वी": ("nth", 1),
})
_MONEY = _table({
    "$ dollar dollars usd டாலர் டாலர்கள் डॉलर": ("usd", 1), "€ eur euro euros": ("eur", 1),
    "£ gbp": ("gbp", 1),
    "₹ ₨ rs inr rupee rupees ரூ ௹ ரூபாய் ரூபா रु रुपये रुपए रुपया रुपयों रूपये": ("inr", 1),
})
_UNITS |= _MONEY
# Tamil adds endings: நாள், நாளில், நாட்கள், நாட்களுக்குள். Each start is long
# enough to leave out other words (வாரம் is a week, வார்த்தை is a word).
_TAMIL_STARTS = tuple((_fold(start), unit) for starts, unit in {
    "வினாடி விநாடி நொடி": ("time", 1), "நிமிட நிமிஷ": ("time", 60),
    "மணிநேர மணித்தியால": ("time", 3600), "நாள நாட்க தினங வேலைநா": ("time", 86400),
    "வாரம வாரங வாரத": ("time", 604800), "மாதம மாதங மாதத": ("month", 1),
    "வருட வருஷ ஆண்ட": ("month", 12), "ரூபாய": ("inr", 1), "டாலர": ("usd", 1),
    "சதவீத சதவிகித விழுக்கா": ("percent", 1), "முறை தடவை": ("times", 1),
    "கோரிக்கை": ("request", 1), "தேதி திகதி": ("nth", 1),
}.items() for start in starts.split())

# May stand between a number and its unit. A business day is not 24 hours.
_BUSINESS = _table({"""business working வேலை வணிக பணி அலுவலக
    कार्य कामकाजी कारोबारी व्यावसायिक वर्किंग बिज़नेस""": 1})
_BETWEEN = _BUSINESS | _table({"""- calendar consecutive full whole more additional extra api
    காலண்டர் முழு कैलेंडर पूरे""": 1})
_ZONES = set("ist gmt utc est edt cst cdt pst pdt cet cest bst".split())
# Words for the time of day. "noon" is after 12 but holds the late morning too,
# and what "night" means depends on the hour: see _half.
_DAYPARTS = _table({
    """morning காலை காலையில் காலையிலே காலைல முற்பகல் முற்பகலில் அதிகாலை அதிகாலையில் விடியற்காலை
    सुबह सवेरे प्रातः प्रातःकाल पूर्वाह्न भोर तड़के""": "am",
    """afternoon evening மாலை மாலையில் மாலையிலே மாலைல சாயங்காலம் சாயந்தரம் பிற்பகல் பிற்பகலில்
    शाम सांय सायं अपराह्न""": "pm",
    "noon நண்பகல் மதியம் மதியத்தில் दोपहर": "noon",
    "night tonight midnight இரவு இரவில் ராத்திரி ராத்திரியில் நள்ளிரவு रात रात्रि मध्यरात्रि": "night",
})
# May stand between such a word and the time: "सुबह के ठीक 9 बजे".
_NEARLY = _table({"at about around exactly के को में ठीक करीब लगभग சரியாக சுமார்": 1})
# In English the words may follow the time: "9 at night", "9 in the evening".
_AFTER = tuple(tuple(words.split()) for words in (
    "in the morning", "in the afternoon", "in the evening", "at night", "at noon", "at midnight",
    "this morning", "this afternoon", "this evening", "tonight", "noon", "midnight"))
# What may follow a bare number that a Tamil or Hindi word made a time: the end,
# punctuation, or one of these. In "सुबह 2 गोलियां" it is no time.
_TIME_GOES_ON = _table({"to until till and or से तक को के या और முதல் வரை வரைக்கும் அல்லது மற்றும்": 1})
_MONTHS = _table({
    "january jan जनवरी": 1, "february feb फरवरी": 2, "march mar मार्च": 3, "april apr अप्रैल": 4,
    "may मई மே மேயில் மேயின்": 5, "june jun जून": 6, "july jul जुलाई": 7, "august aug अगस्त": 8,
    "september sep sept सितंबर": 9, "october oct अक्टूबर अक्तूबर": 10, "november nov नवंबर": 11,
    "december dec दिसंबर": 12,
})
# Tamil adds endings: ஏப்ரலில், ஜூன்.
_TAMIL_MONTHS = tuple((_fold(start), month) for month, starts in enumerate((
    "ஜனவரி", "பிப்ரவரி பெப்ரவரி", "மார்ச", "ஏப்ரல", "", "ஜூன", "ஜூலை", "ஆகஸ்ட", "செப்டம்பர",
    "அக்டோபர", "நவம்பர", "டிசம்பர"), 1) for start in starts.split())
_VERBS = {"may", "march"}  # a month only if written "May", or behind "6th"
# Between a month and the day: "May the 6th", "मई महीने की 6 तारीख", "மே மாதம் 6".
_AFTER_MONTH = _table({"the की महीने माह மாதம் மாதத்தின்": 1})
_PER = _table({"per a an each every / प्रति हर": 1})
_BEFORE_A = set("within in for after takes take lasts last than under about around only".split())
_TO = _table({"to - until till through up முதல் லிருந்து இலிருந்து से लेकर": 1})
_OR = _table({"or அல்லது या": 1})


@dataclass(frozen=True)
class Quantity:
    number: Fraction | None  # as written, None for 9:30
    unit: str | None         # None for a bare number
    amount: Fraction         # in the base of the unit: seconds, months, minutes since 12
    start: int               # place in the text
    end: int
    detail: tuple = ()       # AM or PM, time zone, "per month", business days
    range_end: int | None = None  # place of the end of the range that starts here


class _Found(NamedTuple):
    quantity: Quantity
    first: int   # tokens
    after: int
    spelled: bool


def _tokens(text: str) -> list[_Token]:
    found = []
    for m in _TOKENS.finditer(text):
        kind = m.lastgroup if m.lastgroup != "part" else "number"
        if kind == "number":
            key = m["number"].replace(",", "")
            if len(key) > 30:  # not an amount, and int() refuses very long ones
                kind = "whole"
        elif kind == "half":
            key = m["half"][0].lower() + "m"
        else:
            key = _fold(m[0])
        found.append(_Token(kind, key, m.start(), m.end()))
    # The end of the text, so that looking one or two tokens ahead is safe.
    return found + [_Token("end", "", len(text), len(text))] * 3


def _spelled(tokens: list[_Token], i: int) -> tuple[Fraction, int] | None:
    """The value of the number words at `i`, and the index after them."""
    def fits(n) -> bool:
        return current is None or (current >= 100 and current % 100 == 0 and n < 100) or (
            current % 10 == 0 and 20 <= current % 100 and 0 < n < 10)

    start, total, current = i, 0, None
    while True:
        key, following = tokens[i].key, tokens[i + 1].key
        if key in _SMALL and fits(_SMALL[key]):
            current = (current or 0) + _SMALL[key]
        elif _SCALES.get(key) == 100 and (current or 1) < 100:
            current = (current or 1) * 100
        elif _SCALES.get(key, 0) > 100 and (current is not None or not total):
            total, current = total + (current or 1) * _SCALES[key], None
        elif not (key in ("and", "-") and i > start and following in _SMALL
                  and fits(_SMALL[following]) and tokens[i + 1].kind == "word"):
            break
        i += 1
        if tokens[i].kind == "end":
            break
    return (Fraction(total + (current or 0)), i) if i > start else None


def _number(text: str, tokens: list[_Token], i: int) -> tuple[Fraction, int] | None:
    """The value of the number at `i`, in digits or words, and the index after it."""
    token = tokens[i]
    if token.kind == "number":
        value, i = Fraction(token.key), i + 1
        part = text[token.end - 1]
        if part in "¼½¾":
            value += _SMALL[_fold(part)]
        while tokens[i].key in _SCALES:
            value, i = value * _SCALES[tokens[i].key], i + 1
    else:
        spelled = _spelled(tokens, i) if token.kind == "word" else None
        if spelled is None:
            return None
        value, i = spelled
        if token.key == "half" and tokens[i].key in ("a", "an"):  # half an hour
            i += 1
    if [t.key for t in tokens[i:i + 3]] == ["and", "a", "half"]:
        value, i = value + Fraction(1, 2), i + 3
    return value, i


def _unit(tokens: list[_Token], i: int) -> tuple[str, int, int] | None:
    """Unit, factor and the index after the unit that follows a number."""
    for _ in range(3):
        if tokens[i].key in _BETWEEN:
            i += 1
    key, following = tokens[i].key, tokens[i + 1].key
    if key == "per" and following == "cent":
        return "percent", 1, i + 2
    unit = _UNITS.get(key) or next((u for s, u in _TAMIL_STARTS if key.startswith(s)), None)
    if unit is None and key.startswith("மணி"):  # மணி is o'clock, மணி நேரம் is hours
        unit = ("clock", 1)
        if following.startswith("நேர"):
            unit, i = ("time", 3600), i + 1
    if unit is None:
        return None
    if unit[0] == "nth" and tokens[i + 1].key.startswith(("தேதி", "திகதி", "तारीख")):
        i += 1
    return *unit, i + 1


def _whole(tokens: list[_Token], i: int) -> tuple[int, str, int] | None:
    """Value, unit and the index after a word such as "fifth" or "twice"."""
    key = tokens[i].key
    if _SMALL.get(key) in (20, 30) and tokens[i + 1].key == "-":  # twenty-fifth
        value, unit = _WHOLE.get(tokens[i + 2].key, (10, ""))
        return (_SMALL[key] + value, unit, i + 3) if value < 10 and unit == "nth" else None
    if key in _WHOLE:
        return *_WHOLE[key], i + 1
    for ending, rest in _ORDINAL_ENDINGS:
        if key.endswith(ending) and key[:-len(ending)] + rest in _SMALL:
            return _SMALL[key[:-len(ending)] + rest], "nth", i + 1
    return None


def _amount(number: Fraction, unit: str | None, factor: int) -> Fraction:
    return number % 12 * 60 if unit == "clock" else number * factor


def _half(part: str, hour: Fraction) -> str | None:
    """"am" or "pm" for an hour of 12 or less with a word for the time of day."""
    if part == "night":  # 9 at night is 21:00, 2 at night is 02:00
        return "pm" if 6 <= hour % 12 <= 11 else "am"
    if part == "noon":  # "दोपहर 11" is just before noon
        return "am" if 10 <= hour % 12 <= 11 else "pm"
    return part


def _daypart(tokens: list[_Token], first: int, after: int, floor: int) -> tuple[str, int, int] | None:
    """The word for the time of day that belongs to the number from `first` to
    `after`, as (part, first token, token after), both widened to hold it."""
    for back in (first - 1, first - 2, first - 3):
        near = back > first - 3 or all(t.key in _NEARLY for t in tokens[back + 1:first])
        # Not from another sentence: "Good evening! 9:00 is when we open."
        near = near and not any(t.key in (".", "!", "?", "।", ";") for t in tokens[back + 1:first])
        if back >= floor and near and tokens[back].key in _DAYPARTS:
            return _DAYPARTS[tokens[back].key], back, after
    for words in _AFTER:
        if tuple(t.key for t in tokens[after:after + len(words)]) == words:
            return _DAYPARTS[words[-1]], first, after + len(words)
    # "9 बजे रात को", "9 மணி காலை": only behind a written o'clock, and not if the
    # word opens the next time, as in "9 बजे रात 10 बजे".
    word = tokens[after]
    if (tokens[after - 1].key.startswith(("बजे", "மணி")) and word.key in _DAYPARTS
            and not word.key.isascii() and tokens[after + 1].kind != "number"):
        return _DAYPARTS[word.key], first, after + 1
    return None


def _month(text: str, tokens: list[_Token], i: int, ordinal: bool) -> int | None:
    key = tokens[i].key
    if key in _VERBS and not (ordinal or text[tokens[i].start] == "M"):
        return None
    return _MONTHS.get(key) or next((m for start, m in _TAMIL_MONTHS if key.startswith(start)), None)


# May stand between a year and the date after it: "1947 ஆம் ஆண்டு ஆகஸ்ட் 15".
_YEAR_LINKS = _table({", - ஆம் ம் ல் இல் में की के": 1})
_YEAR_WORDS = tuple(_fold(start) for start in "ஆண்ட வருட वर्ष साल".split())


def _year_before(tokens: list[_Token], i: int) -> str | None:
    """The year written before the date that starts at `i` (T92)."""
    for token in reversed(tokens[max(0, i - 4):i]):
        if token.kind == "number":
            return token.key if re.fullmatch(r"(?:19|20)\d\d", token.key) else None
        if token.key not in _YEAR_LINKS and not token.key.startswith(_YEAR_WORDS):
            return None
    return None


def _date(text: str, tokens: list[_Token], first: int, after: int, floor: int,
          ordinal: bool) -> tuple[int, int, int, str | None] | None:
    """The month that belongs to the day from `first` to `after`, as (month,
    first token, token after, year), both widened to hold them. "6 May" and
    "May 6" are one date."""
    j = after + (tokens[after].key == "of")
    following = _month(text, tokens, j, ordinal)
    k = first - 1
    if k > floor and tokens[k].key == "." and len(tokens[k - 1].key) <= 4:  # "Jan. 6"
        k -= 1
    while k >= floor and tokens[k].key in _AFTER_MONTH:
        k -= 1
    preceding = _month(text, tokens, k, ordinal) if k >= floor else None
    # In "मई 6 जून 9" the second month opens the next date.
    if following and not (preceding and tokens[j + 1].kind == "number"):
        month, after = following, j + 1
    elif preceding:
        month, first = preceding, k
    else:
        return None
    y = after + (tokens[after].key == ",")
    year = tokens[y].key
    if not (tokens[y].kind == "number" and re.fullmatch(r"(?:19|20)\d\d", year) and not _unit(tokens, y + 1)):
        return month, first, after, _year_before(tokens, first)
    return month, first, y + 1, year


def _dated(tokens: list[_Token], value: Fraction, found: tuple, spelled: bool) -> _Found:
    month, first, after, year = found
    return _Found(Quantity(
        value, "date", month * 100 + value, tokens[first].start, tokens[after - 1].end,
        (("year", year),) if year else ()), first, after, spelled)


def _quantity(text: str, tokens: list[_Token], i: int, floor: int) -> _Found | None:
    """The quantity whose number starts at `i`. `floor` ends the one before."""
    first, token, detail = i, tokens[i], {}
    whole = _whole(tokens, i) if token.kind == "word" else None
    if whole:  # no `number`: "first" does not state a bare 1
        value, unit, i = whole
        date = _date(text, tokens, first, i, floor, True) if unit == "nth" and value <= 31 else None
        if date:
            return _dated(tokens, Fraction(value), date, False)
        return _Found(Quantity(None, unit, Fraction(value), token.start, tokens[i - 1].end),
                      first, i, False)
    unit, factor, minutes = None, 1, 0
    if token.kind == "clock":
        hour, minutes = (int(part) for part in token.key.split(":"))
        value, unit, i = Fraction(hour), "clock", i + 1
    elif token.key in ("a", "an"):
        if i and tokens[i - 1].kind != "symbol" and tokens[i - 1].key not in _BEFORE_A:
            return None  # "once a month" is not one month
        value, i = Fraction(1), i + 1
    else:
        read = _number(text, tokens, i)
        if read is None:
            return None
        value, i = read
        if tokens[i].key == "(":  # 30 (thirty) days
            again = _number(text, tokens, i + 1)
            if again and again[0] == value and tokens[again[1]].key == ")":
                i = again[1] + 1

    before = first - 1 - (tokens[first - 1].key == ".")  # Rs. 149
    if unit is None and before >= floor and tokens[before].key in _MONEY:
        (unit, factor), first = _MONEY[tokens[before].key], before
    elif tokens[i].kind != "half":
        after, number_end = _unit(tokens, i), i
        if after and (unit is None or after[0] == "clock"):
            unit, factor, i = after
            if unit == "time" and any(t.key in _BUSINESS or t.key.startswith(("வேலைநா", "कार्यदि"))
                                      for t in tokens[number_end:i]):
                detail["days"] = "business"

    if tokens[i].kind == "half" and unit in (None, "clock"):
        written = text[token.start:token.end]
        if re.fullmatch(r"\d{1,2}\.[0-5]\d", written):  # 9.30 am
            value, minutes = Fraction(written.split(".")[0]), int(written.split(".")[1])
        unit, detail["half"], i = "clock", tokens[i].key, i + 1
    bracket = tokens[i].key == "("  # 6 PM IST, 6 PM (IST)
    if tokens[i + bracket].key in _ZONES and unit in (None, "clock"):
        unit, detail["zone"], i = "clock", tokens[i + bracket].key, i + 1 + 2 * bracket
    if unit == "clock" and (value > 24 or value.denominator > 1):
        unit, detail = None, {}
    if unit in (None, "nth") and not minutes and value.denominator == 1 and 1 <= value <= 31:
        date = _date(text, tokens, first, i, floor, unit == "nth")
        if date:
            return _dated(tokens, value, date, token.kind == "word")
    part = None
    if unit in (None, "clock") and value.denominator == 1 and value <= 24:
        part = _daypart(tokens, first, i, floor)
    if part and unit is None:  # "रात 9 तक" and "9 at night" are times without "बजे"
        if part[2] > i:  # the word follows: "9 at night"
            is_time = True
        elif tokens[part[1]].key.isascii():  # "every evening at 9", not "tonight 9 people"
            is_time = tokens[first - 1].key == "at"
        else:
            is_time = tokens[i].kind in ("end", "symbol") or tokens[i].key in _TIME_GOES_ON
        if is_time and 0 < value <= 12:
            unit = "clock"
        else:
            part = None
    if unit == "clock":
        if part:
            _, first, i = part
        if value > 12 or value == 0:  # 24-hour writing says it already
            detail["half"] = "pm" if 12 < value < 24 else "am"
        elif part and "half" not in detail:  # "PM" written out goes first
            detail["half"] = _half(part[0], value)
    elif unit and tokens[i].key in _PER:
        period = _unit(tokens, i + 1)
        if period and period[0] in ("time", "month"):
            detail["per"], i = f"{period[0]} {period[1]}", period[2]
    quantity = Quantity(
        None if minutes else value, unit, _amount(value, unit, factor) + minutes,
        tokens[first].start, tokens[i - 1].end, tuple(detail.items()))
    return _Found(quantity, first, i, token.kind == "word")


def _all(text: str) -> list[_Found]:
    """Every number of a text, in order, also "one" in "one of us"."""
    tokens = _tokens(text)
    found: list[_Found] = []
    i = floor = 0
    while tokens[i].kind != "end":
        one = _quantity(text, tokens, i, floor)
        if one:
            found.append(one)
            floor = one.after
        i = one.after if one else i + 1

    # "5 to 7 days": the ends share the unit that is written once.
    for n, (one, two) in enumerate(zip(found, found[1:])):
        link = [t.key for t in tokens[one.after:two.first] if t.key != "the"]
        a, b = one.quantity, two.quantity
        if {a.unit, b.unit} == {"date", "nth"}:  # "May 6th to the 22nd": a day, like a bare number
            a, b = (q if q.unit == "date" else replace(q, unit=None, number=q.amount) for q in (a, b))
        joined = 1 <= len(link) <= 2 and all(k in _TO for k in link)
        shared = a.unit is None and b.unit is not None
        if shared and len(link) == 1:
            joined |= link[0] in _OR or (
                link[0] == "and" and one.first > 0 and tokens[one.first - 1].key == "between")
        # "Call 1984 - 24 hours a day" is no range.
        rising = not shared or b.unit == "clock" or a.number < (b.number or 0)
        # "May 6 to 22": the month is written once, at the start.
        later = a.unit == "date" and b.unit is None and a.number < (b.number or 0)
        if not joined or not rising or (a.unit and b.unit and a.unit != b.unit):
            continue
        if shared:
            a = _with_unit(a, b)
        elif later or (b.unit is None and a.unit in {u for u, _ in _MONEY.values()}):
            b = _with_unit(b, a)
        found[n] = one._replace(quantity=replace(a, range_end=b.end), spelled=False)
        found[n + 1] = two._replace(quantity=b, spelled=False)
    return found


@lru_cache(maxsize=1024)
def read(text: str) -> tuple[Quantity, ...]:
    """The quantities of a text, in order. "One of us" is not a quantity."""
    return tuple(f.quantity for f in _all(text) if f.quantity.unit or not f.spelled)


def _with_unit(bare: Quantity, other: Quantity) -> Quantity:
    if other.unit == "date":  # the same month
        day = bare.number
        if day is None or day.denominator != 1 or not 1 <= day <= 31:
            return bare
        return replace(bare, unit="date", amount=other.amount // 100 * 100 + day)
    factor = other.amount / other.number if other.number else 1
    return replace(bare, unit=other.unit, amount=_amount(bare.number, other.unit, factor))


def parse(text: str) -> tuple[Quantity, ...] | None:
    """The quantity, or the two ends of the range, that `text` consists of."""
    found = read(text)
    stripped = text.rstrip(" .")
    if not found or stripped[:found[0].start].strip():
        return None
    end = found[0].range_end if len(found) == 2 else found[0].end if len(found) == 1 else None
    return found if end is not None and end >= len(stripped) else None


def _label(q: Quantity) -> bool:
    """A number that names a year or a place in a row, not an amount: "1947 ஆம்",
    "5वाँ", "21st", "1947 ஆண்டு". Its ending is no unit (T92)."""
    if q.number is None:
        return False
    year = q.unit == "month" and 1800 <= q.number <= 2099 and q.amount == q.number * 12
    return q.unit == "nth" or year


def _same(wanted: Quantity, found: Quantity) -> bool:
    if wanted.unit is None:  # also the day or the year of a date
        return wanted.number == found.number or str(wanted.number) == dict(found.detail).get("year")
    if wanted.unit == "nth" and found.unit == "date" and wanted.amount == found.number:
        return True  # "the 6th" in "May 6th"
    if _label(wanted):  # the reply may write the number without the ending
        if wanted.number == found.number and (found.unit is None or _label(found)):
            return True
        if found.unit == "date" and str(wanted.number) == dict(found.detail).get("year"):
            return True
    ours, theirs = dict(wanted.detail), dict(found.detail)
    if "days" in ours | theirs and wanted.number != found.number:
        return False  # 2 business days are 2 days, but not 48 hours
    # A reply may leave out "PM", "IST" or "per month", but not state another.
    return (wanted.unit, wanted.amount) == (found.unit, found.amount) and all(
        theirs.get(name, value) == value for name, value in ours.items())


def states(text: str, wanted: tuple[Quantity, ...]) -> bool:
    """Does the text state this quantity, or both ends of this range in a row?"""
    found = read(text)
    if len(wanted) == 1:
        return any(_same(wanted[0], q) for q in found)
    return any(_same(wanted[0], a) and _same(wanted[1], b) for a, b in zip(found, found[1:]))


def unstated(claim: str, text: str) -> list[str]:
    """The numbers of `claim`, as it writes them, that `text` does not hold. If
    the text has a number without a unit, as in a table row, the unit is not
    compared. A single "one" is left out: it is also an article or a pronoun."""
    known, missing = [f.quantity for f in _all(text)], []
    for found in _all(claim):
        ours = found.quantity
        if found.spelled and ours.unit is None and ours.number == 1:
            continue
        if not any(_same(ours, q) or (q.unit is None and None is not q.number == ours.number)
                   for q in known):
            missing.append(claim[ours.start:ours.end])
    # Dates, phone numbers and versions are no quantities, so they are compared as written.
    written = {t.key for t in _tokens(text)}
    return missing + [claim[t.start:t.end] for t in _tokens(claim)
                      if t.kind in ("whole", "ratio") and t.key not in written]


def alike(text: str, wanted: tuple[Quantity, ...]) -> tuple[str, ...]:
    """The amounts in a text that have the unit of the wanted one."""
    return tuple(sorted({str(q.amount) for q in read(text) if q.unit == wanted[0].unit}))


def with_unit(value: str, text: str) -> str:
    """A bare number as `text` writes it: "30" as "30 days", "5" as "5 to 7 days"."""
    wanted = parse(value)
    if not wanted or len(wanted) > 1 or wanted[0].unit:
        return value
    found = read(text)
    for n, q in enumerate(found):
        if q.number != wanted[0].number:
            continue
        starts = found[n - 1] if n and found[n - 1].range_end == q.end else q
        # A year keeps no ending: "1947 ஆம்" is "1947" (T92).
        if not starts.range_end and _label(q) and 1800 <= q.number <= 2099:
            return value
        if starts.range_end or q.unit:
            return text[starts.start:starts.range_end or q.end]
    return value


def written_as_one(text: str) -> list[tuple[int, int]]:
    """(start, end) of what is read as one thing although it holds several numbers:
    a time such as "9:30 AM", a date such as "30 June 2026", a date or phone number
    in digits, a version, "24/7", a ratio. A part of one of them alone does not do."""
    times = [(q.start, q.end) for q in read(text) if q.unit == "date" or (q.unit == "clock" and q.number is None)]
    return times + [(t.start, t.end) for t in _tokens(text) if t.kind in ("whole", "clock", "ratio")
                    and not any(start <= t.start < end for start, end in times)]


def words(text: str) -> list[str]:
    """The words of a text that are neither numbers nor units."""
    return [text[t.start:t.end] for t in _tokens(text)
            if t.kind == "word" and t.key not in _SMALL and _unit([t] + [_Token("end", "", 0, 0)] * 5, 0) is None]
