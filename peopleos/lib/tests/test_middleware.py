from django.http import HttpResponse
from django.test import RequestFactory

import pytest

from peopleos.lib.middleware import CurrentUserMiddleware, clear_current_user, get_current_user, set_current_user


def test_current_user_is_none_outside_a_request():
    assert get_current_user() is None


def test_set_and_clear(user):
    set_current_user(user)
    assert get_current_user() == user
    clear_current_user()
    assert get_current_user() is None


@pytest.mark.django_db
def test_middleware_publishes_the_authenticated_user(user):
    seen = {}

    def view(request):
        seen["user"] = get_current_user()
        return HttpResponse("ok")

    request = RequestFactory().get("/")
    request.user = user
    CurrentUserMiddleware(view)(request)

    assert seen["user"] == user


@pytest.mark.django_db
def test_middleware_clears_the_user_after_the_response(user):
    request = RequestFactory().get("/")
    request.user = user
    CurrentUserMiddleware(lambda r: HttpResponse("ok"))(request)

    # Threads are reused. A leaked user would attribute one person's edits to another.
    assert get_current_user() is None


def test_anonymous_request_publishes_nothing():
    from django.contrib.auth.models import AnonymousUser

    seen = {}

    def view(request):
        seen["user"] = get_current_user()
        return HttpResponse("ok")

    request = RequestFactory().get("/")
    request.user = AnonymousUser()
    CurrentUserMiddleware(view)(request)

    assert seen["user"] is None


def test_request_without_a_user_attribute_publishes_nothing():
    seen = {}

    def view(request):
        seen["user"] = get_current_user()
        return HttpResponse("ok")

    CurrentUserMiddleware(view)(RequestFactory().get("/"))

    assert seen["user"] is None


def test_middleware_clears_the_user_even_when_the_view_raises(user):
    def exploding_view(request):
        raise ValueError("boom")

    request = RequestFactory().get("/")
    request.user = user
    with pytest.raises(ValueError):
        CurrentUserMiddleware(exploding_view)(request)

    assert get_current_user() is None


class TestSessionTimeoutMiddleware:
    """The absolute cap on session length, on top of Django's sliding idle timeout."""

    def _request(self, user, client):
        from django.contrib.messages.middleware import MessageMiddleware
        from django.contrib.sessions.middleware import SessionMiddleware

        request = RequestFactory().get("/")
        SessionMiddleware(lambda r: HttpResponse()).process_request(request)
        MessageMiddleware(lambda r: HttpResponse()).process_request(request)
        request.user = user
        return request

    @pytest.mark.django_db
    def test_a_first_request_records_when_the_session_started(self, user):
        from peopleos.lib.middleware import SessionTimeoutMiddleware

        request = self._request(user, None)
        SessionTimeoutMiddleware(lambda r: HttpResponse("ok"))(request)

        assert SessionTimeoutMiddleware.SESSION_START_KEY in request.session

    @pytest.mark.django_db
    def test_a_session_within_the_cap_is_left_alone(self, user):
        import time as _time

        from peopleos.lib.middleware import SessionTimeoutMiddleware

        request = self._request(user, None)
        request.session[SessionTimeoutMiddleware.SESSION_START_KEY] = _time.time() - 60

        response = SessionTimeoutMiddleware(lambda r: HttpResponse("ok"))(request)
        assert response.content == b"ok"

    @pytest.mark.django_db
    def test_a_session_past_the_cap_is_signed_out(self, user, settings):
        import time as _time

        from peopleos.lib.middleware import SessionTimeoutMiddleware

        settings.SESSION_ABSOLUTE_TIMEOUT = 100
        request = self._request(user, None)
        request.session[SessionTimeoutMiddleware.SESSION_START_KEY] = _time.time() - 500

        response = SessionTimeoutMiddleware(lambda r: HttpResponse("ok"))(request)

        # Signed out and sent back to the login page, whatever they were doing.
        assert response.status_code == 302
        assert request.user.is_anonymous

    def test_an_anonymous_request_is_untouched(self):
        from django.contrib.auth.models import AnonymousUser

        from peopleos.lib.middleware import SessionTimeoutMiddleware

        request = RequestFactory().get("/")
        request.user = AnonymousUser()
        response = SessionTimeoutMiddleware(lambda r: HttpResponse("ok"))(request)

        assert response.content == b"ok"

    def test_a_request_without_a_user_is_untouched(self):
        from peopleos.lib.middleware import SessionTimeoutMiddleware

        response = SessionTimeoutMiddleware(lambda r: HttpResponse("ok"))(RequestFactory().get("/"))
        assert response.content == b"ok"
