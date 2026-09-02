"""Thread-local access to the requesting user.

The audit fields on every model are populated from this, so that models never need a
request passed down to them. Set by ``CurrentUserMiddleware`` and cleared after every
response - and, in tests, by the autouse fixture in the root ``conftest.py``.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

from django.http import HttpRequest, HttpResponse

if TYPE_CHECKING:  # pragma: no cover
    from django.contrib.auth.models import AbstractBaseUser

_state = threading.local()


def set_current_user(user: "AbstractBaseUser | None") -> None:
    """Record the user for this thread."""
    _state.user = user


def get_current_user() -> "AbstractBaseUser | None":
    """Return the user for this thread, or None outside a request."""
    return getattr(_state, "user", None)


def clear_current_user() -> None:
    """Forget the user for this thread. Always called after a response."""
    _state.user = None


class CurrentUserMiddleware:
    """Publish the authenticated user to the thread for the life of the request."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)
        set_current_user(user if user is not None and user.is_authenticated else None)
        try:
            return self.get_response(request)
        finally:
            # Threads are reused. Leaking a user between requests would attribute one
            # person's edits to another.
            clear_current_user()
