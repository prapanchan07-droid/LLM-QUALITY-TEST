"""The key of an app under test: where it comes from, and how it is kept (T36, T37).

A key entered on screen is stored encrypted, with AES-256-GCM. The master key is
QE_MASTER_KEY in the server's environment, never in the database. The id of the
app is part of what is encrypted, so a stored key that is copied to another app
cannot be read. Keys are never logged, and no route returns one.

The operator's own apps, and those without an owner, may also take their key
from a variable of the server. An app of another user may not name a variable,
because that would send one of the server's secrets to an address that the user
chose.
"""

import base64
import logging
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_secret, operator_id

logger = logging.getLogger(__name__)

NO_MASTER_KEY = "keys cannot be stored: QE_MASTER_KEY is not set on the server"


def restricted(app: dict) -> bool:
    owner = app.get("owner_id")
    return owner is not None and str(owner) != operator_id()


def master_key() -> bytes | None:
    """32 bytes, or None: then nothing is stored, and nothing stored is read."""
    text = (get_secret("QE_MASTER_KEY") or "").strip()
    if not text:
        return None
    try:
        key = base64.b64decode(text, validate=True)
    except ValueError:
        key = b""
    if len(key) != 32:
        logger.error("QE_MASTER_KEY is not 32 bytes in base64, so it is not used")
        return None
    return key


def seal(app_id: str, key: str) -> tuple[bytes, bytes]:
    """(nonce, ciphertext). Needs a master key."""
    nonce = os.urandom(12)
    return nonce, AESGCM(master_key()).encrypt(nonce, key.encode(), app_id.encode())


def stored_key(repo, app: dict) -> str | None:
    """The key that was entered on screen, if there is one and it can be read."""
    master = master_key()
    if master is None:  # also: a database without migration 015 is not asked
        return None
    stored = repo.get_app_key(str(app["id"]))
    if stored is None:
        return None
    try:
        return AESGCM(master).decrypt(stored["nonce"], stored["ciphertext"], str(app["id"]).encode()).decode()
    except InvalidTag:
        logger.error("app %s: its stored key cannot be read. Was QE_MASTER_KEY changed?", app["id"])
        return None


def variable_key(app: dict) -> str | None:
    if restricted(app) or not app.get("auth_env_var"):
        return None
    return get_secret(app["auth_env_var"])


def app_key(repo, app: dict) -> str | None:
    """A stored key comes before a variable."""
    return stored_key(repo, app) or variable_key(app)
