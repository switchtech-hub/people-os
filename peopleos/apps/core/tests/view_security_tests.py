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
