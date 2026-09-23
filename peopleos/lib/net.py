"""Where a request came from.

One definition, used by the access log and by the sign-in lockout.

They disagreed until 23 September 2026, and the disagreement was invisible in
development. The access log read ``X-Forwarded-For``; django-axes was left on
its default, which is ``REMOTE_ADDR``. Behind Railway's edge ``REMOTE_ADDR`` is
one of several proxy addresses in ``100.64.0.0/10`` and it differs from request
to request, so every failed sign-in was filed under a fresh ``(username, ip)``
pair. Six deliberate failures produced five rows of one failure each and the
lockout never fired. Locally, where the app is the only thing on the socket, it
worked perfectly - which is why 2,252 tests and a hand walkthrough all agreed it
was fine.

The lesson is narrow and worth keeping: a lockout keyed on an address needs one
answer to "which address", and that answer belongs in a single place that
everything asks.
"""

from typing import Any

from django.http import HttpRequest


def client_ip(request: HttpRequest | Any | None) -> str | None:
    """The caller's address, preferring the proxy's account of it.

    Railway's edge replaces any ``X-Forwarded-For`` the caller supplies rather
    than appending to it - verified by sending a forged header and finding the
    real address recorded - so the leftmost entry is the client and not
    something they chose for themselves. Where no proxy sits in front the header
    is absent and ``REMOTE_ADDR`` is the honest answer.

    Tolerant of a request that is not one: django-axes calls this from paths
    where the request may be missing, and a lockout that raises is a lockout
    that lets everybody in.
    """
    meta = getattr(request, "META", None)
    if not meta:
        return None
    forwarded = meta.get("HTTP_X_FORWARDED_FOR", "")
    if forwarded:
        return forwarded.split(",")[0].strip() or None
    return meta.get("REMOTE_ADDR") or None
