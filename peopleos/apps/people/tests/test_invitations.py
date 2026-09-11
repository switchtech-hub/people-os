"""Giving a joiner a way in.

The property that matters most here is a negative one: at no point does anybody
other than the employee know their password. HR creates the account, the
employee sets the password from a link, and the link stops working once used.
"""

import re

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.exceptions import ValidationError
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.accounts.models import Invitation, User
from peopleos.apps.people import services
from peopleos.apps.people.factories import PersonFactory

pytestmark = pytest.mark.django_db

BASE = "https://people.example.test/"


def _issue(person, email="new.joiner@example.test", role=roles.EMPLOYEE, by=None):
    return services.issue_login(
        person=person, email=email, role=role, issued_by=by or UserFactory(role=roles.HR), base_url=BASE
    )


class TestIssuingALogin:
    def test_the_account_has_no_usable_password(self):
        """The whole point. Nobody types a colleague's password, so there is
        never a temporary one to be spoken aloud, messaged or reused."""
        person = PersonFactory()

        _issue(person)

        person.refresh_from_db()
        assert person.user.has_usable_password() is False

    def test_the_person_and_the_account_are_linked(self):
        person = PersonFactory(legal_name="Ada Example")

        _issue(person)

        person.refresh_from_db()
        assert person.user.email == "new.joiner@example.test"
        assert person.user.role == roles.EMPLOYEE
        assert person.user.full_name == "Ada Example"

    def test_an_email_goes_out_with_a_link_that_works(self):
        person = PersonFactory()

        _issue(person)

        assert len(mail.outbox) == 1
        message = mail.outbox[0]
        assert message.to == ["new.joiner@example.test"]
        assert BASE in message.body

        person.refresh_from_db()
        link = re.search(r"https://\S+", message.body).group(0)
        uidb64, token = link.rstrip("/").split("/")[-2:]
        assert default_token_generator.check_token(person.user, token) is True
        assert uidb64

    def test_the_link_stops_working_once_the_password_is_set(self):
        """Django derives the token from the password hash, so setting one
        invalidates it. An invitation forwarded to somebody else after the fact
        is worth nothing."""
        person = PersonFactory()
        _issue(person)
        person.refresh_from_db()
        token = default_token_generator.make_token(person.user)

        person.user.set_password("a-long-enough-chosen-password")
        person.user.save()

        assert default_token_generator.check_token(person.user, token) is False

    def test_the_invitation_is_recorded_with_who_sent_it_and_where(self):
        person = PersonFactory()
        hr = UserFactory(role=roles.HR)

        _issue(person, by=hr)

        invitation = Invitation.objects.get()
        assert invitation.sent_to == "new.joiner@example.test"
        assert invitation.created_user == hr
        assert invitation.can_be_deleted() is False

    def test_somebody_who_already_has_a_login_cannot_be_given_a_second(self):
        person = PersonFactory(user=UserFactory())

        with pytest.raises(ValidationError, match="already has a login"):
            _issue(person)

    def test_an_address_already_in_use_is_refused(self):
        """Two people cannot share a sign-in, and the error has to say so
        rather than surfacing a database constraint."""
        UserFactory(email="taken@example.test")

        with pytest.raises(ValidationError, match="already belongs to an account"):
            _issue(PersonFactory(), email="taken@example.test")

    def test_a_group_wide_role_cannot_be_granted_this_way(self):
        for role in (roles.HR, roles.FINANCE, roles.EXECUTIVE_DIRECTOR):
            with pytest.raises(ValidationError, match="not a role that can be granted"):
                _issue(PersonFactory(), role=role)

        assert not User.objects.filter(email="new.joiner@example.test").exists()

    def test_the_address_is_normalised_before_anything_else_happens(self):
        person = PersonFactory()

        _issue(person, email="  New.Joiner@Example.Test  ")

        person.refresh_from_db()
        assert person.user.email == "new.joiner@example.test"


class TestResending:
    def test_resending_writes_another_row_rather_than_replacing_the_first(self):
        """How many times somebody was asked is the answer to 'I never got it'."""
        person = PersonFactory()
        _issue(person)
        person.refresh_from_db()

        services.send_invitation(user=person.user, issued_by=UserFactory(role=roles.HR), base_url=BASE)

        assert Invitation.objects.filter(user=person.user).count() == 2
        assert len(mail.outbox) == 2

    def test_a_mail_failure_does_not_undo_the_account(self, monkeypatch):
        """The account exists and the invitation is recorded either way.
        Unwinding it would lose the record that access was granted at all."""
        person = PersonFactory()

        def explode(*args, **kwargs):
            raise OSError("the mail server is not answering")

        monkeypatch.setattr(services, "send_mail", explode)
        _issue(person)

        person.refresh_from_db()
        assert person.user is not None
        assert Invitation.objects.filter(user=person.user).count() == 1
        assert mail.outbox == []


class TestThroughTheViews:
    def test_hr_issues_a_login_and_the_record_shows_it(self, client):
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.HR))

        response = client.post(
            reverse("people.IssueLoginView", kwargs={"pk": person.pk}),
            {"email": "new.joiner@example.test", "role": roles.EMPLOYEE},
        )

        assert response.status_code == 302
        person.refresh_from_db()
        assert person.user is not None

        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()
        assert "new.joiner@example.test" in body
        assert "not yet" in body  # never signed in

    def test_a_record_with_no_account_says_so(self, client):
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()

        assert "They cannot sign in" in body

    def test_resending_through_the_view_sends_again(self, client):
        person = PersonFactory()
        _issue(person)
        person.refresh_from_db()
        mail.outbox.clear()
        client.force_login(UserFactory(role=roles.HR))

        response = client.post(reverse("people.ResendInvitationView", kwargs={"pk": person.pk}))

        assert response.status_code == 302
        assert len(mail.outbox) == 1

    def test_resending_for_somebody_with_no_account_is_404(self, client):
        client.force_login(UserFactory(role=roles.HR))

        url = reverse("people.ResendInvitationView", kwargs={"pk": PersonFactory().pk})
        assert client.post(url).status_code == 404

    def test_the_form_offers_no_password_field(self, client):
        """If it is not on the form it cannot be set by anyone but the employee."""
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.IssueLoginView", kwargs={"pk": PersonFactory().pk})).content.decode()

        assert 'type="password"' not in body

    def test_an_address_already_in_use_comes_back_as_a_form_error(self, client):
        """Not a 500. HR typing an address that is already somebody's login is
        an ordinary mistake and has to read like one."""
        UserFactory(email="taken@example.test")
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.HR))

        response = client.post(
            reverse("people.IssueLoginView", kwargs={"pk": person.pk}),
            {"email": "taken@example.test", "role": roles.EMPLOYEE},
        )

        assert response.status_code == 200
        assert "already belongs to an account" in response.content.decode()
        person.refresh_from_db()
        assert person.user_id is None

    def test_an_invitation_reads_as_an_address_and_a_date(self):
        """It appears in the admin and in logs; it should say something."""
        person = PersonFactory()
        _issue(person)

        assert "new.joiner@example.test on " in str(Invitation.objects.get())
