"""Setting names that look like a secret.

In a module without other imports, because scripts/qe_gate.py needs it and the
gate action installs only httpx.
"""

import re

SECRET_NAME = re.compile(
    r"(^|[-_])((api)?key|token|secret|password|auth|authorization|cookies?)([-_]|$)", re.I)
