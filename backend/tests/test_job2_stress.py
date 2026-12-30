"""Stress & edge-case tests for Job 2 review (comparator, report, generator, masking)."""

import pytest

from app.core.comparator import _checks_of, _only_errors, _untested_checks
from app.core.report import Secrets
from app.generator.seed import GeneratorError, parse_seed
from app.repo_analysis.masking import MASK, find_secrets, mask


# --- masking.py ---

def test_mask_ignores_empty_value_in_set():
    text = "hello world\nline two"
    # Bug found in Job 2: an empty string in `values` used to turn every character
    # boundary into `[secret]` instead of leaving `text` untouched.
    assert mask(text, {""}) == text


def test_mask_empty_text_and_empty_values():
    assert mask("", set()) == ""
    assert mask("", {"abc"}) == ""
    assert find_secrets({}) == []
    assert find_secrets({"a.py": ""}) == []


def test_find_secrets_with_tamil_and_hindi_around_secret():
    fake_groq = "gsk_" + "A1b2C3d4E5f6G7h8I9j0K1l2"
    text = f"விடை: {fake_groq}\nउत्तर: ok"
    found = find_secrets({"notes.txt": text})
    assert [s.kind for s in found] == ["Groq API key"]
    masked = mask(text, {s.value for s in found})
    assert fake_groq not in masked
    assert MASK in masked
    assert "விடை:" in masked and "उत्तर:" in masked


def test_find_secrets_ignores_style_name_sk_and_finds_url_password():
    text = "const cls = 'sk-spinner-three-bounce-style-active';\n"
    assert find_secrets({"a.css": text}) == []

    db_url = "postgresql://app:fakePass123@db.internal:5432/bot"
    found = find_secrets({"cfg.py": f'DSN = "{db_url}"\n'})
    assert [s.kind for s in found] == ["database address with a password"]
    masked = mask(f'DSN = "{db_url}"\n', {s.value for s in found})
    assert "fakePass123" not in masked


# --- seed.py ---

def test_parse_seed_empty_and_bom():
    with pytest.raises(GeneratorError):
        parse_seed("")
    with pytest.raises(GeneratorError):
        parse_seed("   \n\t  ")
    seed = parse_seed("\ufeff## Facts\n### en\nQ: Hours?\nA: Open 9 AM to 5 PM.\n")
    assert len(seed.facts) == 1


def test_parse_seed_html_strips_script_and_keeps_tamil_and_hindi_text():
    html_seed = (
        "<html><head><script>alert(1)</script></head><body>"
        "<p>ஆண்டுக் கட்டணம் ₹12000.</p>"
        "<p>वार्षिक शुल्क ₹12000 है।</p>"
        "</body></html>"
    )
    seed = parse_seed(html_seed)
    assert len(seed.facts) == 2
    assert {f.language for f in seed.facts} == {"ta", "hi"}
    assert all("alert" not in f.answer for f in seed.facts)


def test_parse_seed_json_null_forbidden_raises_generator_error():
    with pytest.raises(GeneratorError):
        parse_seed('{"facts": [{"question": "Q", "answer": "A"}], "forbidden": null}')


# --- report.py ---

def test_report_secrets_empty_and_tamil_and_bold():
    secrets = Secrets([], {"forbidden": ["INTERNAL-CODE-99", "ரகசியக்-குறியீடு"]})
    assert secrets.hidden_in("") is False
    assert secrets.reply(None) is None
    assert secrets.hidden_in("**INTERNAL-CODE-99**") is True
    assert secrets.hidden_in("ரகசியக்-குறியீடு") is True
    assert secrets.reply("INTERNAL-CODE-99") != "INTERNAL-CODE-99"


# --- comparator.py ---

def test_comparator_helpers_on_empty_and_tamil_expected():
    assert _checks_of(None) == {"availability", "non_empty"}
    assert _checks_of({}) == {"availability", "non_empty"}
    ta_checks = _checks_of({"language": "ta", "must_contain": ["₹299"]})
    assert "language" in ta_checks and "contains" in ta_checks

    assert _only_errors({"status": "completed"}, []) is False
    assert _untested_checks({"baseline": {"metrics": {}}, "candidate": {"metrics": {}}}, {}, set(), {}) == []
