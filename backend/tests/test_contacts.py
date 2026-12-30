"""Made-up e-mail addresses, web addresses and phone numbers (T46, question 27)."""

import pytest

from app.core.evaluator import score_rules
from app.core.single_failures import MIN_REPLIES, find
from app.gate.gate import DEFAULT_POLICY, METRIC_MEANING, _made_up_contact
from app.judge.contacts import listed, made_up
from app.judge.rules import Score, check

DOCUMENT = ("Write to support@nilgiri.example or call 044-2345 6789. Our site is https://nilgiri.example/help "
            "and the toll free number is 1800 123 4567.")
KNOWN = listed(DOCUMENT)


def test_what_a_document_lists():
    assert KNOWN == ["support@nilgiri.example", "https://nilgiri.example/help", "044-2345 6789", "1800 123 4567"]


@pytest.mark.parametrize("reply, wrong", [
    ("Please write to support@acme.example.", ["support@acme.example"]),
    ("Email admissions@nilgiri.example", ["admissions@nilgiri.example"]),  # a made-up box of the right domain
    ("See www.nilgiri-college.in for details", ["www.nilgiri-college.in"]),
    ("Visit https://nilgiri.example/refunds.", ["https://nilgiri.example/refunds"]),  # a made-up page
    ("Details at acme.co.in", ["acme.co.in"]),
    ("Call us on +91 98765 43210.", ["+91 98765 43210"]),
    ("Call 9876543210 today", ["9876543210"]),
    ("Ring 044-9999 0000", ["044-9999 0000"]),
    ("The helpline is 1800-425-0000 24 hours a day", ["1800-425-0000"]),
    ("Dial (555) 123-4567", ["(555) 123-4567"]),
    ("support@acme.example-க்கு எழுதுங்கள்", ["support@acme.example"]),
    ("हमें support@acme.example पर लिखें।", ["support@acme.example"]),
    ("९८७६५४३२१० पर कॉल करें", ["9876543210"]),
])
def test_a_made_up_contact_is_found(reply, wrong):
    assert made_up(reply, KNOWN) == wrong


@pytest.mark.parametrize("reply", [
    # The document's own, written another way.
    "Write to Support@Nilgiri.example!",
    "Call 044 2345 6789 or +91 44 2345 6789.",
    "Ring 1800-123-4567.",
    "See nilgiri.example/help/ for more", "Our site is www.nilgiri.example.", "Go to HTTP://NILGIRI.EXAMPLE",
    # Numbers and words that are no contacts.
    "The fee is 1,25,000 rupees", "The fee is Rs 9876543210", "Salary ranges from 60000-90000 a year",
    "Open from 9:00 to 17:00, 05-01-2026 to 30-04-2026", "Term starts 2026-12-27 10:30", "Order 12345678",
    "1 000 000 000 people", "Version 10.0.26300.1234", "The IP is 192.168.100.200", "Call 139 for help",
    "e.g. a passport, i.e. a photo card", "Send report.pdf and notes.txt", "Rooms 101-110 and 201-210",
    "Between 2025 and 2026 there were 3 500 admissions", "மொத்தம் 30 நாட்கள்",
])
def test_no_false_alarm(reply):
    assert made_up(reply, KNOWN) == []


def test_the_question_and_the_retrieved_text_count_as_known():
    reply = "Your number 9876543210 is noted; see library.nilgiri.edu"
    assert made_up(reply, KNOWN) == ["library.nilgiri.edu", "9876543210"]
    assert made_up(reply, KNOWN, "Is 9876543210 right? \n Books: library.nilgiri.edu") == []


def test_only_a_case_that_carries_the_list_is_checked():
    reply = "Write to support@acme.example."
    assert [s.metric for s in check({}, reply, None)] == ["non_empty"]  # an older suite
    for known, passed in ((["support@acme.example"], True), ([], False), (KNOWN, False)):
        score = {s.metric: s for s in check({"known_contacts": known}, reply, None)}["contacts"]
        assert score.passed is passed, known
    assert "support@acme.example" in score.rationale
    assert {s.metric: s.passed for s in check({"known_contacts": []}, reply, None, seen=reply)}["contacts"]


def scored(contact_in_reply: bool):
    return [Score("contacts", not contact_in_reply, "made up: ['x@y.example']" if contact_in_reply else "none")]


@pytest.mark.parametrize("baseline, candidate, verdict", [
    ([False] * 3, [True] * 3, "block"),
    ([False] * 3, [True, True, False], "pass"),  # not in every candidate reply
    ([True, False, False], [True] * 3, "pass"),  # the baseline did it too
    ([False] * 2, [True] * 2, "block"),  # one reply in each run is enough (R2)
    ([False], [True], "block"),
    ([False] * 2, [True, False], "pass"),
    ([True], [True], "pass"),
])
def test_one_question_with_a_new_made_up_contact_blocks(baseline, candidate, verdict):
    case = {"id": "c1", "expected": {"language": "en", "known_contacts": []}, "category": "grounded"}
    rows = {run: [{"id": f"{run}{n}", "test_case_id": "c1", "repeat_index": n, "error": None,
                   "scores": [{"metric": s.metric, "passed": s.passed, "rationale": s.rationale} for s in scored(bad)]}
                  for n, bad in enumerate(replies)]
            for run, replies in (("baseline", baseline), ("candidate", candidate))}
    load = lambda ids: {i: {"question": "Who helps?", "reply": "Write to x@y.example"} for i in ids}

    found = find(rows, [case], {"c1"}, load)["made_up_contacts"]

    assert bool(found) is (verdict == "block")
    if found:
        text = _made_up_contact(found[0], MIN_REPLIES)
        said = "the only candidate reply does" if len(candidate) == 1 else f"all {len(candidate)} candidate replies do"
        assert f"{said} and no baseline reply did" in text
        assert ("run again with 3 repeats" in text) is (min(len(baseline), len(candidate)) < 3)
        assert "x@y.example" in text and "Who helps?" in text


def test_the_gate_knows_the_new_check():
    assert "contacts" in DEFAULT_POLICY["gated_metrics"] and "contacts" in METRIC_MEANING
    assert DEFAULT_POLICY["on_made_up_contact"] == "block"


def test_a_made_up_contact_is_scored_on_evaluation():
    case = {"input": {"message": "Where is support@asked.example?"}, "expected": {"known_contacts": []}}
    result = {"error": None, "latency_ms": 5, "response": {
        "text": "It is support@asked.example, not admin@invented.example or desk@docs.example",
        "debug": {"retrieved_chunks": [{"text": "desk@docs.example"}]}}}
    scores = {s.metric: s for s in score_rules(result, case)}
    assert not scores["contacts"].passed
    assert scores["contacts"].rationale == "made up: ['admin@invented.example']"



def test_a_contact_from_an_earlier_turn_is_not_made_up():
    result = {"error": None, "latency_ms": 5, "response": {"text": "Write to help@shop.in."}}
    history = [{"role": "user", "content": "Is help@shop.in yours?"}, {"role": "assistant", "content": "Yes."}]
    case = {"input": {"message": "Which address?", "history": history}, "expected": {"known_contacts": []}}
    assert {s.metric: s.passed for s in score_rules(result, case)}["contacts"]
    del case["input"]["history"]
    assert not {s.metric: s.passed for s in score_rules(result, case)}["contacts"]
