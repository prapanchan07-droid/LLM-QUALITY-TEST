"""Made-up secrets for the tests of repository analysis.

They are put together when the tests run, so that no file of the repository holds
text that looks like a key. None of them works anywhere. conftest.py takes them
out of failure reports.
"""

_BODY = "FAKEfake0123" * 4

FAKE = {
    "openai": "sk-proj-" + _BODY,
    "anthropic": "sk-ant-" + _BODY,
    "openrouter": "sk-or-v1-" + _BODY,
    "google": "AIza" + _BODY,
    "groq": "gsk_" + _BODY,
    "nvidia": "nvapi-" + _BODY,
    "huggingface": "hf_" + _BODY,
    "github": "ghp_" + _BODY,
    "aws": "AKIA" + "FAKE" * 4,
    "slack": "xoxb-" + "000000-FAKEfake",
    "stripe": "sk_live_" + _BODY,
    "supabase": "sb_secret_" + _BODY,
    "jwt": ".".join(["eyJ" + _BODY[:20], "eyJ" + _BODY[:20], _BODY[:20]]),
    "db_password": "Fk-" + "Pass-9876!",
    "generic": "Zq7" + "madeUpValue" + "42",
    "key_body": "FAKEfake0123456789" * 3,
}


def shown(text: str) -> list[str]:
    """The names of the fake secrets that are in `text`. A test asserts on this,
    so that its failure names the kind and not the value."""
    return sorted(name for name, value in FAKE.items() if value in text)


def scrub(text: str) -> str:
    for name, value in FAKE.items():
        text = text.replace(value, f"<fake {name}>")
    return text
