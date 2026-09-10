"""Permission tests for every view in core."""

from django.urls import reverse

import pytest

from peopleos.apps.accounts.factories import UserFactory

pytestmark = pytest.mark.django_db


class TestHomeViewPermissions:
    def test_anonymous_is_sent_to_login(self, client):
        response = client.get(reverse("core.HomeView"))
        assert response.status_code == 302
        assert reverse("accounts.LoginView") in response.url

    def test_signed_in_user_with_access_may_open_it(self, client):
        user = UserFactory()
        client.force_login(user)
        assert client.get(reverse("core.HomeView")).status_code == 200

    def test_suspended_user_is_refused(self, client):
        """access_application is the switch that suspends someone without
        deleting the account their audit trail is anchored to."""
        user = UserFactory(can_access=False)
        client.force_login(user)
        assert client.get(reverse("core.HomeView")).status_code == 403

    def test_inactive_user_cannot_sign_in_at_all(self, client):
        user = UserFactory(is_active=False)
        client.force_login(user)
        response = client.get(reverse("core.HomeView"))
        assert response.status_code == 302


class TestForbiddenPage:
    """A refusal is something a colleague reads, not just a status code."""

    def test_a_suspended_user_gets_an_explanation_not_a_bare_403(self, client):
        client.force_login(UserFactory(can_access=False))
        response = client.get(reverse("core.HomeView"))

        assert response.status_code == 403
        body = response.content.decode()
        assert "do not have access" in body
        assert "ask HR" in body

    def test_the_page_does_not_leak_what_was_being_protected(self, client):
        client.force_login(UserFactory(can_access=False))
        body = client.get(reverse("core.HomeView")).content.decode()

        assert "access_application" not in body

    def test_it_offers_a_way_out_rather_than_a_loop(self, client):
        """A link to sign-in would bounce an authenticated user straight back."""
        client.force_login(UserFactory(can_access=False))
        body = client.get(reverse("core.HomeView")).content.decode()

        assert reverse("accounts.LogoutView") in body
        assert "Sign out and use a different account" in body

    def test_an_anonymous_visitor_is_offered_sign_in_instead(self, client, settings):
        from django.template.loader import render_to_string

        body = render_to_string("403.html", request=None)
        assert "Sign in" in body
