"""Authentication flows, end to end."""

import re

from django.conf import settings
from django.core import mail
from django.urls import reverse

import pytest

from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.accounts.models import User

pytestmark = pytest.mark.django_db

PASSWORD = "a-long-enough-test-password"


class TestSignIn:
    def test_a_user_can_sign_in_and_reach_the_dashboard(self, client):
        UserFactory(email="ada@example.test", password=PASSWORD)
        response = client.post(
            reverse("accounts.LoginView"),
            {"username": "ada@example.test", "password": PASSWORD},
            follow=True,
        )
        assert response.status_code == 200
        assert response.redirect_chain[-1][0] == reverse("core.HomeView")

    def test_email_is_case_insensitive(self, client):
        UserFactory(email="ada@example.test", password=PASSWORD)
        response = client.post(
            reverse("accounts.LoginView"),
            {"username": "ADA@Example.TEST", "password": PASSWORD},
            follow=True,
        )
        assert response.redirect_chain[-1][0] == reverse("core.HomeView")

    def test_a_wrong_password_is_refused_without_saying_which_field_was_wrong(self, client):
        UserFactory(email="ada@example.test", password=PASSWORD)
        response = client.post(
            reverse("accounts.LoginView"),
            {"username": "ada@example.test", "password": "not-the-password"},
        )
        assert response.status_code == 200
        body = response.content.decode().lower()
        assert "correct email address and password" in body
        # The message must not distinguish "no such account" from "wrong password".
        assert "no account" not in body

    def test_an_unknown_address_gets_the_same_message(self, client):
        response = client.post(
            reverse("accounts.LoginView"),
            {"username": "nobody@example.test", "password": PASSWORD},
        )
        assert "correct email address and password" in response.content.decode().lower()

    def test_an_inactive_user_cannot_sign_in(self, client):
        UserFactory(email="ada@example.test", password=PASSWORD, is_active=False)
        response = client.post(
            reverse("accounts.LoginView"),
            {"username": "ada@example.test", "password": PASSWORD},
        )
        assert response.status_code == 200
        assert "_auth_user_id" not in client.session

    def test_signing_out_ends_the_session(self, client):
        user = UserFactory()
        client.force_login(user)
        assert "_auth_user_id" in client.session

        client.post(reverse("accounts.LogoutView"))
        assert "_auth_user_id" not in client.session

    def test_logout_rejects_get(self, client):
        """Django 5 requires POST so a prefetching browser cannot sign people out."""
        user = UserFactory()
        client.force_login(user)
        assert client.get(reverse("accounts.LogoutView")).status_code == 405


class TestPasswordReset:
    def test_a_registered_address_receives_a_link(self, client):
        UserFactory(email="ada@example.test")
        client.post(reverse("accounts.PasswordResetView"), {"email": "ada@example.test"})

        assert len(mail.outbox) == 1
        assert "set a new password" in mail.outbox[0].subject.lower()

    def test_an_unregistered_address_gets_the_same_page_and_no_email(self, client):
        """Account enumeration: the response must not differ."""
        registered = client.post(reverse("accounts.PasswordResetView"), {"email": "ada@example.test"}, follow=True)
        UserFactory(email="ada@example.test")
        unregistered = client.post(reverse("accounts.PasswordResetView"), {"email": "nobody@example.test"}, follow=True)

        assert registered.status_code == unregistered.status_code == 200
        assert registered.redirect_chain == unregistered.redirect_chain
        assert len(mail.outbox) == 0  # neither call had a matching active user yet

    def test_the_link_sets_a_new_password_and_can_only_be_used_once(self, client):
        UserFactory(email="ada@example.test", password=PASSWORD)
        client.post(reverse("accounts.PasswordResetView"), {"email": "ada@example.test"})
        link = re.search(r"https?://[^\s]+/accounts/password/reset/[^\s]+", mail.outbox[0].body)
        assert link, "reset email contained no link"
        path = link.group(0).split("testserver")[-1]

        # Django validates the token, then redirects to a set-password URL that
        # carries the token in the session instead of the address bar.
        landing = client.get(path, follow=True)
        assert landing.status_code == 200
        set_password_url = landing.request["PATH_INFO"]

        new_password = "a-completely-different-password"
        client.post(
            set_password_url,
            {"new_password1": new_password, "new_password2": new_password},
            follow=True,
        )
        user = User.objects.get(email="ada@example.test")
        assert user.check_password(new_password)

        # The same link a second time must not work.
        second = client.get(path, follow=True)
        assert "expired" in second.content.decode().lower()

    def test_a_tampered_link_is_refused(self, client):
        user = UserFactory(email="ada@example.test")
        bad = reverse(
            "accounts.PasswordResetConfirmView",
            kwargs={"uidb64": "AAAA", "token": "not-a-real-token"},
        )
        response = client.get(bad, follow=True)
        assert "expired" in response.content.decode().lower()
        assert User.objects.get(pk=user.pk).check_password(PASSWORD) is True


class TestPasswordChange:
    def test_a_signed_in_user_can_change_their_password(self, client):
        user = UserFactory(password=PASSWORD)
        client.force_login(user)
        new_password = "another-long-enough-password"

        client.post(
            reverse("accounts.PasswordChangeView"),
            {"old_password": PASSWORD, "new_password1": new_password, "new_password2": new_password},
        )
        user.refresh_from_db()
        assert user.check_password(new_password)

    def test_the_old_password_is_required(self, client):
        user = UserFactory(password=PASSWORD)
        client.force_login(user)

        client.post(
            reverse("accounts.PasswordChangeView"),
            {"old_password": "wrong", "new_password1": "xxxxxxxxxxxxxx", "new_password2": "xxxxxxxxxxxxxx"},
        )
        user.refresh_from_db()
        assert user.check_password(PASSWORD)

    def test_a_short_password_is_rejected(self, client):
        user = UserFactory(password=PASSWORD)
        client.force_login(user)

        response = client.post(
            reverse("accounts.PasswordChangeView"),
            {"old_password": PASSWORD, "new_password1": "short1", "new_password2": "short1"},
        )
        assert "at least 12 characters" in response.content.decode()


class TestSessionPolicy:
    def test_idle_and_absolute_limits_are_settings_not_constants(self):
        assert isinstance(settings.SESSION_COOKIE_AGE, int)
        assert isinstance(settings.SESSION_ABSOLUTE_TIMEOUT, int)
        assert settings.SESSION_ABSOLUTE_TIMEOUT > settings.SESSION_COOKIE_AGE
        assert settings.SESSION_SAVE_EVERY_REQUEST is True


class TestLoginRateLimiting:
    """django-axes locks the (username, IP) pair, not the address alone.

    Everyone in the hub shares an outbound address; IP-only lockout would take
    the whole office offline when one person mistypes a password.
    """

    @pytest.fixture(autouse=True)
    def _axes_on(self, settings):
        from axes.utils import reset

        settings.AXES_ENABLED = True
        settings.AXES_FAILURE_LIMIT = 3
        reset()
        yield
        reset()

    def _fail(self, client, email="ada@example.test"):
        return client.post(reverse("accounts.LoginView"), {"username": email, "password": "wrong-password"})

    def test_repeated_failures_lock_the_account_out(self, client):
        UserFactory(email="ada@example.test", password=PASSWORD)

        # The lockout engages on the attempt that reaches the limit, not after it.
        assert self._fail(client).status_code == 200
        assert self._fail(client).status_code == 200
        assert self._fail(client).status_code == 429

        # Even the correct password is refused while the lockout stands.
        response = client.post(
            reverse("accounts.LoginView"),
            {"username": "ada@example.test", "password": PASSWORD},
        )
        assert response.status_code == 429
        assert "_auth_user_id" not in client.session

    def test_failures_count_while_another_account_is_signed_in(self, client):
        """These attempts used to be redirected away before the form ran.

        Somebody signed in as one account, trying a second account's address
        with the wrong password, must still be counted. Otherwise the sign-in
        page is a place where the lockout quietly does not apply, and the way
        to find that out is to sign in as anybody first.
        """
        UserFactory(email="ada@example.test", password=PASSWORD)
        client.force_login(UserFactory(email="already@example.test"))

        assert self._fail(client).status_code == 200
        assert self._fail(client).status_code == 200
        assert self._fail(client).status_code == 429

    def test_a_rotating_proxy_address_does_not_reset_the_count(self, client):
        """Railway's edge answers from a different address each request.

        REMOTE_ADDR is one of several proxies in 100.64.0.0/10, so keying on it
        filed every failure under a bucket of its own and the limit was never
        reached. Six deliberate failures on staging produced five rows of one.
        The person is the same person; X-Forwarded-For says so.
        """
        UserFactory(email="ada@example.test", password=PASSWORD)

        codes = [
            client.post(
                reverse("accounts.LoginView"),
                {"username": "ada@example.test", "password": "wrong-password"},
                HTTP_X_FORWARDED_FOR=f"41.58.0.9, 100.64.0.{11 + attempt}",
                REMOTE_ADDR=f"100.64.0.{11 + attempt}",
            ).status_code
            for attempt in range(3)
        ]

        assert codes == [200, 200, 429]

    def test_the_lockout_page_explains_itself(self, client):
        UserFactory(email="ada@example.test", password=PASSWORD)
        for _ in range(2):
            self._fail(client)
        response = self._fail(client)

        body = response.content.decode()
        assert "Too many attempts" in body
        assert "30 minutes" in body

    def test_a_different_account_from_the_same_address_is_unaffected(self, client):
        UserFactory(email="ada@example.test", password=PASSWORD)
        UserFactory(email="bola@example.test", password=PASSWORD)

        for _ in range(3):
            self._fail(client, "ada@example.test")

        response = client.post(
            reverse("accounts.LoginView"),
            {"username": "bola@example.test", "password": PASSWORD},
            follow=True,
        )
        assert response.redirect_chain[-1][0] == reverse("core.HomeView")

    def test_varying_the_case_of_the_address_does_not_buy_more_attempts(self, client):
        """Otherwise an attacker gets a fresh allowance for every casing."""
        UserFactory(email="ada@example.test", password=PASSWORD)

        self._fail(client, "ada@example.test")
        self._fail(client, "ADA@EXAMPLE.TEST")
        response = self._fail(client, "Ada@Example.Test")

        assert response.status_code == 429

    def test_the_lockout_is_recorded_against_the_account_not_just_the_address(self, client):
        """An IP-only lockout would take the whole hub offline over one person's typo."""
        from axes.models import AccessAttempt

        UserFactory(email="ada@example.test", password=PASSWORD)
        self._fail(client)

        attempt = AccessAttempt.objects.get()
        assert attempt.username == "ada@example.test"
        assert attempt.ip_address is not None
