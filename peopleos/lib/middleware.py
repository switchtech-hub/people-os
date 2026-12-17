"""Thread-local access to the requesting user.

The audit fields on every model are populated from this, so that models never need a
request passed down to them. Set by ``CurrentUserMiddleware`` and cleared after every
response - and, in tests, by the autouse fixture in the root ``conftest.py``.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect
from django.utils.translation import gettext_lazy as _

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


class ForcePasswordChangeMiddleware:
    """Redirect users who must change their password before using the application."""

    ALLOWED_URLS = frozenset((
        "accounts.PasswordChangeView",
        "accounts.PasswordChangeDoneView",
        "accounts.LogoutView",
    ))

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)
        if (
            user is not None
            and user.is_authenticated
            and getattr(user, "must_change_password", False)
        ):
            from django.urls import resolve

            match = resolve(request.path)
            if match.url_name not in self.ALLOWED_URLS and not request.path.startswith("/admin/"):
                return redirect("accounts.PasswordChangeView")
        return self.get_response(request)


class SessionTimeoutMiddleware:
    """Cap the total length of a session, however active the user is.

    ``SESSION_COOKIE_AGE`` with ``SESSION_SAVE_EVERY_REQUEST`` gives a sliding
    *idle* timeout: the clock restarts on every request. It never caps the whole
    session, so someone working all day is never signed out. For a system holding
    salary and disciplinary records we want both limits, so this enforces the
    absolute one.

    Both values are settings, not constants: ``SESSION_COOKIE_AGE`` for idle and
    ``SESSION_ABSOLUTE_TIMEOUT`` for the cap.
    """

    SESSION_START_KEY = "_session_started_at"

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            started_at = request.session.get(self.SESSION_START_KEY)
            now = time.time()
            if started_at is None:
                request.session[self.SESSION_START_KEY] = now
            elif now - started_at > settings.SESSION_ABSOLUTE_TIMEOUT:
                logout(request)
                messages.info(
                    request,
                    _("You were signed out because your session reached its maximum length."),
                )
                return redirect(settings.LOGIN_URL)
        return self.get_response(request)
