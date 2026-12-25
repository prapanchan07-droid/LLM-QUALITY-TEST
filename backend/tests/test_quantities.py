"""`contains` compares numbers and amounts by value (rule version 3)."""

import pytest

from app.judge.quantities import _SMALL, _fold, parse, read, unstated, with_unit
from app.judge.rules import contains, normalize

# required value: (ways to state it, other facts)
SAME_FACT = {
    "2 hours": (
        ["within 2 hours of ordering", "within two hours", "a 2-hour window", "2hrs", "2 Hrs.", "in 2.0 hours",
         "120 minutes", "௨ hours", "2 (two) hours", "two (2) hours", "just 2 full hours"],
        ["12 hours", "2.5 hours", "2 and a half hours", "2½ hours", "2 days", "2 minutes", "1/2 hour", "2",
         "2,500 hours", "at 2:00", "two of our hours", "twenty-two hours", "2 lakh hours", "2 to the hour"]),
    "2.5 hours": (["2 and a half hours", "two and a half hours", "2½ hours", "150 minutes", "இரண்டரை மணி நேரம்", "ढाई घंटे"],
                  ["2 hours", "half an hour", "5 hours", "25 hours"]),
    "30 minutes": (["half an hour", "a half-hour call", "அரை மணி நேரம்", "आधे घंटे में"], ["an hour", "half a day"]),
    "30 days": (
        ["30 days", "thirty days", "30-day returns", "30 calendar days", "30 (thirty) days", "720 hours"],
        ["300 days", "30 minutes", "$30", "30% off", "one month", "30", "30+ days", "thirty-one days", "130 days"]),
    "5 to 7 business days": (
        ["5 to 7 business days", "5-7 business days", "5–7 days", "five to seven working days",
         "between 5 and 7 days", "from 5 up to 7 business days", "5 days to 7 days", "5 or 7 days",
         "at least 5 days and at most 7 days"],
        ["3 to 5 business days", "5 to 9 days", "7 to 5 days", "5 days", "7 days", "5 to 7 weeks", "5 to 7",
         "15 to 17 days", "one week"]),
    "2 business days": (["2 business days", "two working days", "2 days"], ["48 hours", "2 weeks"]),
    "48 hours": (["48 hours", "forty-eight hours", "2 days"], ["2 business days", "4 hours", "1 to 2 business days"]),
    "7 business days": (["seven working days", "7 days"], ["1 week"]),
    "1-year": (["a one-year warranty", "1 year", "12 months", "for a year", "one year's cover"],
               ["11 months", "2 years", "for years", "$15 a year", "pay once a year", "one of our years"]),
    "an hour": (["within an hour", "60 minutes", "one hour"], ["24 hours", "half an hour"]),
    "9 AM to 6 PM IST": (
        ["9 AM to 6 PM IST", "9:00 a.m. - 6:00 p.m.", "9am–6pm", "9.00 am until 6.00 pm (IST)", "9 to 6 PM IST",
         "09:00 to 18:00", "opens at 9 AM and closes at 6 PM", "from 9 o'clock till 6 o'clock"],
        ["9 AM to 5 PM", "9 PM to 6 AM", "9:30 AM to 6 PM", "9 AM to 6 PM GMT", "9 to 6", "9 days to 6 days"]),
    "6 PM": (["6 PM", "at 18:00", "6 p.m. sharp"], ["6 AM", "6:30 PM", "16:00", "6 days"]),
    "$15": (["$15", "15 dollars", "USD 15.00", "US$15", "fifteen dollars", "15 USD"],
            ["$150", "$15.50", "$1,500", "Rs 15", "15 days", "15", "$15 million", "15%"]),
    "$29 per month": (["$29 per month", "$29/month", "$29/mo", "$29 a month", "$29 each month", "$29"],
                      ["$29 per year", "$290 per month", "29 per month"]),
    "$25 to $250": (["$25 to $250", "from $25 up to $250", "$25-250", "between $25 and $250", "$25, at most $250"],
                    ["$25", "$250 to $25", "25 to 250 items"]),
    "Rs 2,500": (["Rs. 2500", "Rs.2,500/-", "₹2,500", "INR 2500", "2500 rupees", "two thousand five hundred rupees"],
                 ["Rs 2", "Rs 500", "Rs 25", "Rs 12,500", "Rs 2,50,000", "$2,500"]),
    "Rs 1,00,000": (["₹1 lakh", "one lakh rupees", "Rs 100,000", "100 thousand rupees"], ["₹1", "₹10 lakh", "₹1 crore"]),
    "5 million API requests": (["5,000,000 requests", "five million API calls", "5 million requests"],
                               ["5 requests", "5 million users", "50 million requests"]),
    "600 requests per minute": (["600 requests/minute", "600 requests a minute", "600 requests every minute"],
                                ["600 requests per hour", "60 requests per minute"]),
    "99.99%": (["99.99%", "99.99 percent", "99.99 per cent"], ["99.9%", "9.99%", "99.99", "199.99%"]),
    "5 GB": (["5GB", "5 gigabytes", "five GB", "over...5 GB"], ["5 MB", "50 GB", "5", ".5 GB", "0.5 GB"]),
    "three times": (["3 times", "thrice", "three times"], ["two times", "13 times", "three"]),
    "5th": (["on the 5th", "the fifth of every month"], ["the 15th", "25th", "twenty-fifth", "5 days", "sixth"]),
    # Tamil
    "2 மணி நேரம்": (
        ["2 மணி நேரத்திற்குள்", "இரண்டு மணி நேரம்", "௨ மணிநேரம்", "2 மணி நேரங்கள்", "120 நிமிடங்கள்"],
        ["12 மணி நேரம்", "2.5 மணி நேரம்", "2 மணிக்கு", "2 நாட்கள்", "இரண்டரை மணி நேரம்", "2 வார்த்தைகள்", "2"]),
    "30 நாட்களுக்குள்": (["30 நாட்கள்", "முப்பது நாட்களில்", "30 நாளில்", "௩௦ நாட்களுக்குள்"],
                        ["3 நாட்கள்", "30 மாதங்கள்", "30 மாதிரிகள்", "முப்பத்தொரு நாட்கள்", "30 பேர்"]),
    "3 முதல் 5 வேலை நாட்கள்": (["3-5 நாட்கள்", "மூன்று முதல் ஐந்து வேலை நாட்கள்", "3 நாட்கள் முதல் 5 நாட்கள்"],
                             ["5 முதல் 7 வேலை நாட்கள்", "3 நாட்கள்", "3 முதல் 5 வாரங்கள்"]),
    "48 மணி நேரத்தில்": (["நாற்பத்தெட்டு மணி நேரம்", "நாற்பத்தி எட்டு மணிநேரத்தில்", "நாற்பத்துஎட்டு மணி நேரம்", "2 நாட்களில்"],
                        ["4 மணி நேரம்", "8 மணி நேரம்", "நாற்பது மணி நேரம்", "48 நிமிடங்கள்"]),
    "ரூ 149": (["ரூ. 149", "₹149", "149 ரூபாய்", "ரூபாய் 149", "நூற்று நாற்பத்தொன்பது ரூபாய்"],
               ["ரூ 14", "ரூ 1,149", "149 நாட்கள்", "ரூ 1490", "ரூ 149.50"]),
    "ரூ 2,500": (["ரூ 2500க்கு", "₹2,500க்கு"], ["ரூ 2க்கு", "ரூ 500க்கு", "ரூ 25,000"]),
    "ரூ 5": (["5 ரூபாய்", "₹5"], ["149 ரூபாய் 5 நாட்கள்", "ரூ 149 5 நாட்கள்"]),
    "5 அன்று": (["5ஆம் தேதி", "5-ம் தேதி", "5 தேதி", "ஐந்தாம் தேதி"], ["15 அன்று", "5 நாட்கள்", "6ஆம் தேதி"]),
    "காலை 9 மணி": (["காலை 9:00 மணிக்கு", "9 மணிக்கு", "9 AM"], ["மாலை 9 மணி", "9 மணி நேரம்", "காலை 9:30 மணி"]),
    # Hindi
    "2 घंटे": (["दो घंटे", "2 घंटों के भीतर", "२ घण्टे", "120 मिनट"],
               ["12 घंटे", "ढाई घंटे", "2 दिन", "2 बजे", "2", "बाईस घंटे"]),
    "30 दिनों": (["30 दिन", "तीस दिनों के भीतर", "३० दिन"], ["3 दिन", "30 महीने", "इकतीस दिन", "30 लोग"]),
    "3 से 5 कार्य दिवस": (["3-5 दिन", "तीन से पाँच कार्य दिवस", "तीन से पांच दिन", "3 दिन से 5 दिन"],
                        ["5 से 7 कार्य दिवस", "3 दिन", "3 से 5 हफ़्ते"]),
    "149 रुपये प्रति माह": (["₹149 प्रति माह", "149 रुपए", "रु. 149", "एक सौ उनचास रुपये", "149 रुपये हर महीने"],
                         ["1490 रुपये", "149 रुपये प्रति वर्ष", "49 रुपये", "149 दिन"]),
    "48 घंटों": (["अड़तालीस घंटे", "अड़तालीस घंटों में", "2 दिन"], ["4 घंटे", "अड़तीस घंटे", "48 मिनट"]),
    "5 तारीख": (["5वीं तारीख", "पाँच तारीख को", "पांचवीं तारीख"], ["15 तारीख", "5 दिन"]),
    "2 लाख रुपये": (["₹2,00,000", "दो लाख रुपये"], ["2 रुपये", "2 हज़ार रुपये"]),
    "सुबह 9 बजे": (["सुबह के 9 बजे", "सुबह 9:00 बजे", "9 AM"], ["शाम 9 बजे", "सुबह 9:30 बजे", "9 घंटे"]),
}


@pytest.mark.parametrize("required", SAME_FACT)
def test_the_same_fact_in_other_words(required):
    right, wrong = SAME_FACT[required]
    sentences = ("{}", "Yes. {}.", "✓ ({}), thanks")
    for reply in [required, *right]:
        for sentence in sentences:
            assert contains(sentence.format(reply), required), reply
    for reply in wrong:
        for sentence in sentences:
            assert not contains(sentence.format(reply), required), reply


# A bare number, as the older suites have it: any unit, but never a part.
@pytest.mark.parametrize("required, right, wrong", [
    ("2", ["2 hours", "Rs 2", "2க்கு", "two hours", "1 to 2 days", "2nd", "5GB for 2", "2:00 PM"],
     ["2,500", "2,500க்கு", "2,500 रुपये", "12", "2.5", "1.2.3", "1/2", "2/3/2026", "2:30", "2 lakh", "20", "first"]),
    ("1", ["1 day", "1st"], ["First, call us", "the first", "one of us", "11"]),
    ("2500", ["2,500", "2,500க்கு", "₹2,500/-", "2500.00"], ["2", "500", "12,500", "2,50,000"]),
    ("9", ["9 AM", "9:00", "9-6"], ["9:30", "09:45 AM", "19:00", "9.5", "2019"]),
    ("30", ["9:00 to 30 June", "in 30."], ["9:30", "10:30:00", "1-30-2026"]),
    ("24", ["24 hours", "24-hour"], ["24/7", "1:24"]),
    ("5", ["sizes 5, 10", "5,10 or 20", "5-7 days"], ["1800-5-10", "5:15", "15"]),
    ("1984", ["dial 1984.", "1984 को", "1984 என்ற"], ["19845", "1,984,000", "1984.5"]),
    ("5 to 7", ["5 to 7 days", "5–7 weeks"], ["5 to 17", "15 to 7", "5", "7 to 5"]),
    ("9:30", ["9:30", "at 9:30 AM", "9.30 am"], ["9", "19:30", "9:3", "9:300", "9.30"]),
])
def test_a_number_is_read_as_a_whole(required, right, wrong):
    for reply in right:
        assert contains(reply, required), reply
    for reply in wrong:
        assert not contains(reply, required), reply


@pytest.mark.parametrize("reply, required, found", [
    ("uses TLS 1.3.", "TLS 1.3", True), ("uses TLS 1.3.1", "TLS 1.3", False),
    ("AES-256 at rest", "AES-256", True), ("AES-2560", "AES-256", False),
    ("Free Replacement within 2 days", "free  replacement", True),
    ("call 1800-123-456 now", "1800-123-456", True), ("open 24/7", "24/7", True),
    ("one of the two plans", "two", True), ("the 2 plans", "two", False),
    ("a full refund", "a full refund within", False),
    ("30 days of delivery", "30 days of delivery", True), ("130 days of delivery", "30 days of delivery", False),
    ("2.30 days of delivery", "30 days of delivery", False), ("9:30 days of delivery", "30 days of delivery", False),
])
def test_other_text_must_be_there_as_written(reply, required, found):
    assert contains(reply, required) is found


@pytest.mark.parametrize("value, text, full", [
    ("30", "Send it back within 30 days of delivery.", "30 days"),
    ("5", "It takes 5 to 7 business days.", "5 to 7 business days"),
    ("7", "It takes 5 to 7 business days.", "5 to 7 business days"),
    ("9", "Open 9 AM to 6 PM IST.", "9 AM to 6 PM IST"),
    ("0", "It costs $0 per month, with 5 GB.", "$0 per month"),
    ("149", "விலை மாதம் ரூ 149 ஆகும்.", "ரூ 149"),
    ("149", "कीमत 149 रुपये प्रति माह है।", "149 रुपये प्रति माह"),
    ("5", "Pay 5 now, and 5 GB later.", "5 GB"),
    ("1984", "Dial 1984 or 5 days later.", "1984"),   # no unit, and no range
    ("1984", "Dial 1984 - 24 hours a day.", "1984"),
    ("30", "It uses TLS 1.3 and 30 days of logs.", "30 days"),
    ("30", "Room 30 is free.", "30"),
    ("30 days", "within 30 days", "30 days"), ("free", "It is free.", "free"),
])
def test_a_bare_number_gets_the_unit_the_text_gives_it(value, text, full):
    assert with_unit(value, text) == full
    assert contains(text, full)


def test_number_words():
    hours = lambda text: [q.number for q in read(f"{text} hours")]
    assert hours("nine hundred and ninety-nine") == [999]
    assert hours("one million two hundred thousand") == [1200000]
    assert hours("twelve") == [12] and hours("eighty") == [80]
    # Two numbers next to each other are not added up.
    assert hours("two three") == [3] and hours("twenty thirty") == [30]
    # No two of the hundred Hindi number words fall together when folded.
    hindi = {n: w for w, n in _SMALL.items() if "\u0900" <= w[0] <= "\u097F" and n == int(n)}
    assert set(range(100)) <= set(hindi)
    assert _fold("पाँच") == _fold("पांच") and _fold("डेढ़") == _fold("डेढ")
    tamil = {n for w, n in _SMALL.items() if "\u0B80" <= w[0] <= "\u0BFF"}
    assert set(range(101)) <= tamil | {0}


def test_odd_replies_do_not_break_the_reader():
    # An app stuck in a loop: int() refuses more than 4300 digits.
    endless = "1" * 5000
    assert not contains(endless, "1") and not contains(f"Rs {endless}", "30 days")
    assert contains(f"{endless} and 30 days", "30 days")
    number = "1234567890" * 4  # an account number, compared as text
    assert contains(f"account {number}.", number) and not contains(f"account {number}5", number)
    for cut_off in ("", " ", "-", "5 to", "to 5", "Rs", "$ to $", "9:", ":30", ".", "5.", "(5", "5 (five",
                    "5 per", "half a", "and a half", "twenty-", "a", "1/", "lakh", "½", "5 p.m", "காலை", "बजे"):
        assert not contains(cut_off, "30 days"), cut_off


@pytest.mark.parametrize("claim, text, missing", [
    ("Keys cost Rs. 500.", "Keys: Rs. 500", []), ("Keys cost Rs. 500.", "Keys: Rs. 450", ["Rs. 500"]),
    ("It takes two hours.", "Takes 2 hours.", []), ("It takes 2 days.", "Takes 2 hours.", ["2 days"]),
    ("The gym costs Rs. 500.", "Gym | 500", []),  # in a table, the unit is in another row
    ("One of the gates is open.", "The gate is open.", []), ("Two gates are open.", "The gates are open.", ["Two"]),
    # No quantities, but still numbers.
    ("Call 1800-123-456.", "Call 1800-123-457.", ["1800-123-456"]), ("Call 1800-123-456.", "Call 1800-123-456", []),
    ("Version 2.4.1 is needed.", "Version 2.4.0 is needed.", ["2.4.1"]),
])
def test_numbers_that_a_text_does_not_state(claim, text, missing):
    assert unstated(claim, text) == missing


def test_only_a_text_that_is_one_quantity_is_compared_by_value():
    assert [q.number for q in parse(" 30 days. ")] == [30]
    assert [q.number for q in parse("5 to 7")] == [5, 7]
    for text in ("", "days", "two", "within 30 days", "30 days of delivery", "5, 7", "3 to 5 to 7 days"):
        assert parse(text) is None, text


def test_normalize_removes_only_thousands_commas():
    assert normalize("1,234,567 and 12,34,567") == "1234567 and 1234567"
    assert normalize("10,20,30 and 5,6 and 1,2345") == "10,20,30 and 5,6 and 1,2345"
