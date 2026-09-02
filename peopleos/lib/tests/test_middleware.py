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
