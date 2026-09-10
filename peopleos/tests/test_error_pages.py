"""The pages people actually see when something goes wrong.

An error page is part of the product. A colleague who hits one needs to know
whether they did something wrong, whether anything was saved, and what to do
next - none of which Django's defaults tell them.
"""

from pathlib import Path

from django.test import RequestFactory
from django.views.csrf import csrf_failure
from django.views.defaults import bad_request, page_not_found, server_error

import pytest

from peopleos.apps.accounts.factories import UserFactory

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


class TestNotFound:
    @pytest.mark.django_db
    def test_it_explains_without_confirming_what_exists(self, client):
        """A 404 is also what a signed-in user gets for another entity's record.

        Saying "removed" or "no permission" would leak which. It says neither.
        """
        client.force_login(UserFactory())
        response = client.get("/no-such-page/")

        assert response.status_code == 404
        body = response.content.decode()
        assert "does not exist" in body
        assert "cannot see" in body

    @pytest.mark.django_db
    def test_it_offers_the_dashboard_to_someone_signed_in(self, client):
        client.force_login(UserFactory())
        assert "Back to the dashboard" in client.get("/no-such-page/").content.decode()

    def test_it_offers_sign_in_to_a_visitor(self, client):
        assert "Sign in" in client.get("/no-such-page/").content.decode()

    def test_the_handler_renders_without_a_signed_in_user(self):
        request = RequestFactory().get("/missing/")
        response = page_not_found(request, Exception("missing"))
        assert response.status_code == 404


class TestBadRequest:
    def test_it_says_nothing_was_changed(self):
        response = bad_request(RequestFactory().get("/"), Exception("bad"))
        assert response.status_code == 400
        assert "Nothing has been changed" in response.content.decode()


class TestCsrfFailure:
    def test_it_reads_as_an_expired_session_not_an_accusation(self):
        """People meet this by leaving a tab open, not by attacking us."""
        response = csrf_failure(RequestFactory().post("/"), reason="")
        body = response.content.decode()

        assert response.status_code == 403
        assert "session expired" in body.lower()
        assert "nothing was saved" in body.lower()


class TestServerError:
    def test_it_renders_with_no_request_and_no_context(self):
        """Django renders 500.html bare. Anything needing context would fail."""
        response = server_error(RequestFactory().get("/"))
        assert response.status_code == 500
        assert "Something went wrong at our end" in response.content.decode()

    def test_it_is_self_contained(self):
        """It must not depend on a template chain or a staticfiles lookup.

        This page renders when the application is already failing. A missing
        entry in the manifest, or a broken base template, would raise a second
        error on top of the first and the user would get nothing at all.
        """
        source = (TEMPLATE_DIR / "500.html").read_text()

        assert "{% extends" not in source
        assert "{% static" not in source
        assert "{% url" not in source
        assert "<!doctype html>" in source.lower()

    def test_it_tells_people_to_check_whether_their_work_saved(self):
        body = server_error(RequestFactory().get("/")).content.decode()
        assert "check whether it saved" in body
