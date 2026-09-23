"""Permission tests for every view in accounts.

The auth screens are deliberately public - you cannot sign in from behind a
sign-in wall. What is tested here is that the *authenticated-only* screens are
closed, and that the public ones leak nothing.
"""

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory

PASSWORD = "a-long-enough-test-password"

pytestmark = pytest.mark.django_db

PUBLIC = [
    "accounts.LoginView",
    "accounts.PasswordResetView",
    "accounts.PasswordResetDoneView",
    "accounts.PasswordResetCompleteView",
    "accounts.LockedOutView",
]

AUTHENTICATED_ONLY = [
    "accounts.PasswordChangeView",
    "accounts.PasswordChangeDoneView",
]


@pytest.mark.parametrize("name", PUBLIC)
def test_public_auth_screens_are_reachable_anonymously(client, name):
    assert client.get(reverse(name)).status_code == 200


@pytest.mark.parametrize("name", AUTHENTICATED_ONLY)
def test_password_screens_require_a_session(client, name):
    response = client.get(reverse(name))
    assert response.status_code == 302
    assert reverse("accounts.LoginView") in response.url


@pytest.mark.parametrize("name", AUTHENTICATED_ONLY)
def test_password_screens_open_for_a_signed_in_user(client, name):
    client.force_login(UserFactory())
    assert client.get(reverse(name)).status_code == 200


def test_the_sign_in_page_renders_for_somebody_already_signed_in(client):
    """It used to redirect, and ``redirect_authenticated_user`` catches POST too.

    So a signed-in person submitting a colleague's address and a wrong password
    was sent to their own dashboard before the form ran: nothing said, nothing
    counted, no lockout. A tester spent ten minutes on 23 September 2026 making
    five failed attempts that were never attempts at all.
    """
    client.force_login(UserFactory(email="ada@example.test"))

    response = client.get(reverse("accounts.LoginView"))

    assert response.status_code == 200
    assert "ada@example.test" in response.content.decode()


def test_signing_in_as_a_second_account_ends_the_first_session(client):
    """The page is honest about this, because the alternative is worse.

    Somebody who means to switch accounts gets what they asked for rather than
    a silent no-op that leaves them holding the first account.
    """
    client.force_login(UserFactory(email="ada@example.test"))
    bola = UserFactory(email="bola@example.test", password=PASSWORD)

    client.post(
        reverse("accounts.LoginView"),
        {"username": "bola@example.test", "password": PASSWORD},
    )

    assert client.session["_auth_user_id"] == str(bola.pk)


def test_a_wrong_password_while_signed_in_is_refused_rather_than_ignored(client):
    """The first account stays signed in, and is told the attempt failed."""
    ada = UserFactory(email="ada@example.test")
    UserFactory(email="bola@example.test", password=PASSWORD)
    client.force_login(ada)

    response = client.post(
        reverse("accounts.LoginView"),
        {"username": "bola@example.test", "password": "wrong-password"},
    )

    assert response.status_code == 200
    assert client.session["_auth_user_id"] == str(ada.pk)


def test_a_suspended_user_can_still_reach_their_password_page(client):
    """access_application gates the product, not the ability to fix your own login."""
    client.force_login(UserFactory(can_access=False))
    assert client.get(reverse("accounts.PasswordChangeView")).status_code == 200


class TestAccessLogPermissions:
    """Who may see who has been reading files.

    HR and the Executive Director only. Finance is explicitly excluded: it holds
    pay data but has no business in personal files or in who has read them.
    """

    URL_NAME = "accounts.AccessLogListView"

    def test_hr_may_read_it(self, client):
        client.force_login(UserFactory(role=roles.HR))
        assert client.get(reverse(self.URL_NAME)).status_code == 200

    def test_the_executive_director_may_read_it(self, client):
        client.force_login(UserFactory(role=roles.EXECUTIVE_DIRECTOR))
        assert client.get(reverse(self.URL_NAME)).status_code == 200

    @pytest.mark.parametrize("role", [roles.EMPLOYEE, roles.TEAM_LEAD, roles.FINANCE])
    def test_no_other_role_may(self, client, role):
        client.force_login(UserFactory(role=role))
        assert client.get(reverse(self.URL_NAME)).status_code == 403

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse(self.URL_NAME))
        assert response.status_code == 302
        assert reverse("accounts.LoginView") in response.url
