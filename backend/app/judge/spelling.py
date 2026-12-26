"""Ways of spelling one Tamil or Hindi word (T34).

Only variants that are one and the same word. Nothing here is fuzzy: a rule
either applies to the letters or it does not, and loanwords are a fixed list.
A general rule for them would not be safe: मेल and मैल, राज and राज़, कॉफी and
काफी are different words.
"""

import re
import unicodedata

# A nasal joined to a consonant of its own group is also written with the dot:
# हिन्दी and हिंदी, सम्पर्क and संपर्क. Not in अन्य, where the groups differ.
_NASALS = re.compile(r"(?:ङ्(?=[कखगघ])|ञ्(?=[चछजझ])|ण्(?=[टठडढ])|न्(?=[तथदध])|म्(?=[पफबभ]))")
# पाँच and पांच. Not after a short अ or उ: हँस (laugh) and हंस (swan) differ.
_MOON_DOT = re.compile(r"(?<=[आईऊएऐओऔािीूेैोौ])ँ")
# गये and गए, नयी and नई, जायें and जाएं, at the end of a word.
_YE = re.compile(r"(?<=[\u0904-\u094C])(ये|यी)(?=[ंँ]?(?![\u0900-\u0963]))")
# Tamil doubles the next word's first letter in some places: அந்தப் பணம், அந்த பணம்.
_DOUBLED = re.compile(r"([கசதப])்(?=\s+\1)")

# Loanwords and names. The first spelling stands for the others. A Tamil word
# that can take an ending is listed without its last dot: பாரிஸில்.
_LOANWORDS = (
    "पेरिस पैरिस", "कैनबरा कॅनबरा केनबरा", "डॉक्टर डाक्टर", "कॉलेज कालेज",
    "ऑफिस ऑफ़िस आफिस आफ़िस", "हॉस्टल होस्टल", "सेमेस्टर सैमेस्टर", "लाइब्रेरी लायब्रेरी",
    "फीस फ़ीस", "फोन फ़ोन", "रिफंड रिफ़ंड रीफंड रीफ़ंड", "जरूरी ज़रूरी", "जरूरत ज़रूरत",
    "ज्यादा ज़्यादा",
    "பாரிஸ பாரீஸ", "கான்பெரா கேன்பெரா கான்பரா கேன்பரா", "ஆபீஸ ஆஃபீஸ ஆபிஸ ஆஃபிஸ",
    "ஹாஸ்டல ஹோஸ்டல", "செமஸ்டர செமெஸ்டர",
)


def _listed() -> tuple[re.Pattern, dict[str, str]]:
    # NFKC, as the texts are: it writes फ़ as फ and a dot.
    words = [unicodedata.normalize("NFKC", group).split() for group in _LOANWORDS]
    stands_for = {other: first for first, *others in words for other in others}
    longest = sorted(stands_for, key=len, reverse=True)
    # Only at the start of a word. Endings may follow.
    return re.compile(r"(?<![\u0900-\u097F\u0B80-\u0BFF])(?:" + "|".join(map(re.escape, longest)) + ")"), stands_for


_LOANWORD, _STANDS_FOR = _listed()


def one_spelling(text: str) -> str:
    """`text`, already through NFKC, with each word written one way."""
    text = text.replace("\u200c", "").replace("\u200d", "")
    text = _LOANWORD.sub(lambda word: _STANDS_FOR[word[0]], text)
    text = _NASALS.sub("ं", text)
    text = _MOON_DOT.sub("ं", text)
    text = _YE.sub(lambda end: "ए" if end[1] == "ये" else "ई", text)
    return _DOUBLED.sub("", text)
