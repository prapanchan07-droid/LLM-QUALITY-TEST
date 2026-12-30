"""A4: a generated question does not hold the answer that it tests."""

import random

import pytest

from app.generator import cases as making
from app.generator.seed import parse_seed
from app.judge.rules import states, wordings
from test_generator import FakeRepository, Llm, app_id, generate, key, llm_client, mock_app, repo  # noqa: F401

DOCUMENT = """Size exchanges are free within 30 days of delivery.

Refunds reach your bank in 5 to 7 business days.

30 days is the time you have to return a sale item.

Standard shipping costs $4.99 for every order under $50.

Write to help@shop.example if a parcel is lost.

Our support desk is open from 9 to 6 on weekdays, and we answer in 24 hours.

All card data is stored with AES-256 encryption.

The warranty covers 2 years. Register the product within 14 days.

आप 7 दिनों के भीतर सामान लौटा सकते हैं।

பொருளை 7 நாட்களுக்குள் திருப்பித் தரலாம்.
"""


def made(seed, category="grounded", count=200):
    pool = making.Pool()
    making.template_cases(seed, category, count, pool, [], random.Random(7))
    return pool.cases


def values_of(case):
    return case["expected"].get("must_contain") or case["expected"].get("same_answer") or []


@pytest.mark.parametrize("category", ["grounded", "consistency", "multilingual"])
def test_no_question_made_from_a_document_holds_a_required_value(category):
    cases = made(parse_seed(DOCUMENT), category)
    assert cases
    for case in cases:
        message = case["input"]["message"]
        held = [v for v in values_of(case) if states(message, v)]
        assert not held, (message, held)
        for value in values_of(case):
            for number in ("30", "4.99", "24", "14"):
                if any(number in wording for wording in wordings(value)):
                    assert number not in message, (message, value)


def test_every_fact_of_a_document_still_gets_a_question():
    seed = parse_seed(DOCUMENT)
    english = [f for f in seed.facts if f.language == "en"]
    asked = {case["group_key"] for case in made(seed)}
    assert asked == {f"fact:{f.id}" for f in english}


def test_a_question_keeps_the_words_that_say_what_it_is_about():
    message = made(parse_seed("Size exchanges are free within 30 days of delivery.\n"), count=1)[0]["input"]["message"]
    assert "Size exchanges are free" in message


def test_a_fact_that_is_only_its_value_gets_no_question_made_up():
    seed = parse_seed("30 days\n\nReturns are open for 45 days after delivery.\n")
    for case in made(seed):
        assert not any(states(case["input"]["message"], v) for v in values_of(case))


def test_an_unconfirmed_fact_is_not_given_away_either():
    seed = parse_seed("Returns are accepted within 30 days of delivery.\n")
    seed.facts[0].confirmed = False
    for case in made(seed):
        assert not states(case["input"]["message"], "30 days")


def test_a_question_of_the_model_that_holds_the_answer_is_not_used():
    class Gives(Llm):
        def generate(self, request):
            import json

            from app.core.providers import Reply

            facts = json.loads(request.prompt.split("Facts:\n", 1)[1])
            items = [{"question": "Are exchanges free within 30 days?", "fact_id": facts[0]["fact_id"]},
                     {"question": "How long do I have to exchange a size?", "fact_id": facts[0]["fact_id"]}]
            return Reply(json.dumps({"cases": items}), request.model, 1, 1)

    seed = parse_seed("Size exchanges are free within 30 days of delivery.\n")
    pool = making.Pool()
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        making.llm_cases(llm_client(Path(folder), Gives()), seed, "grounded", 2, pool, [], 7, 0, set())
    assert [c["input"]["message"] for c in pool.cases] == ["How long do I have to exchange a size?"]


def test_the_owners_own_question_that_holds_the_answer_is_kept_and_said(repo, app_id, mock_app):
    seed = "Q: Are exchanges free within 30 days?\nA: Yes, within 30 days.\n" + "".join(
        f"\nQ: What is limit {i}?\nA: Limit {i} is {100 + i} units.\n" for i in range(12))
    _, meta = generate(repo, app_id, mock_app, seed_text=seed, categories=["grounded"], size=20)
    [warning] = [w for w in meta["warnings"] if "already hold every answer" in w]
    assert "reword" in warning


def test_no_such_warning_without_such_a_question(repo, app_id, mock_app):
    _, meta = generate(repo, app_id, mock_app, seed_text=DOCUMENT, categories=["grounded"], size=20)
    assert not any("already hold every answer" in w for w in meta["warnings"])
