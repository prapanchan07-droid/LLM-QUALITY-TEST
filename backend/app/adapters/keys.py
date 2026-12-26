"""Which apps are restricted, and where the key of an app comes from (T36).

The operator's own apps, and those without an owner, may be on any address and
take their key from a variable of the server. An app of another user may not
name a variable, because that would send one of the server's secrets to an
address that the user chose.
"""

from app.config import get_secret, operator_id


def restricted(app: dict) -> bool:
    owner = app.get("owner_id")
    return owner is not None and str(owner) != operator_id()


def app_key(app: dict) -> str | None:
    if restricted(app) or not app.get("auth_env_var"):
        return None
    return get_secret(app["auth_env_var"])
