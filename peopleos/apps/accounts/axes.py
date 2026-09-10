"""How django-axes identifies the account being attacked.

Axes needs to key a lockout on the username. Left to its defaults with a custom
user model whose ``USERNAME_FIELD`` is ``email``, it records attempts with a null
username and then looks them up *with* one - so the record and the lookup never
match, the lockout silently degrades to IP-only, and one person's typos would
take out everyone sharing the office connection.

Normalising to lowercase also matters: without it ``Ada@...`` and ``ada@...``
are separate buckets, and an attacker gets a fresh allowance for every casing of
the same address.
"""

from typing import Any

from django.http import HttpRequest


def get_username(request: HttpRequest, credentials: dict[str, Any] | None = None) -> str:
    """Return the normalised address the sign-in attempt was made against."""
    value = ""
    if credentials:
        value = credentials.get("username") or credentials.get("email") or ""
    if not value and request is not None and request.method == "POST":
        value = request.POST.get("username", "")
    return value.strip().lower()
