"""Driving self-service through the screens, end to end."""

from django.core import mail
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.people import services
from peopleos.apps.people.factories import BankAccountFactory, ContactDetailFactory, PersonFactory
from peopleos.apps.people.models import ChangeRequestStatus, ProfileChangeRequest

pytestmark = pytest.mark.django_db

CONTACT_FORM = {
    "personal_email": "",
    "phone": "0803 000 0000",
    "alternative_phone": "",
    "residential_address": "",
}


@pytest.fixture
def employee(client):
    user = UserFactory(role=roles.EMPLOYEE)
    person = PersonFactory(user=user, legal_name="Ada Example")
    # personal_email blank so the form below changes exactly one field.
    contact = ContactDetailFactory(person=person, phone="0803 000 0000", residential_address="", personal_email="")
    client.force_login(user)
    return user, person, contact


class TestAskingForAChange:
    def test_the_employee_is_told_their_record_is_unchanged_for_now(self, client, employee):
        response = client.post(
            reverse("people.RequestProfileChangeView", kwargs={"section": "contact"}),
            {**CONTACT_FORM, "phone": "0805 111 2222"},
            follow=True,
        )
        body = response.content.decode()

        assert "1 change sent to HR" in body
        assert "unchanged until they accept it" in body

    def test_the_message_counts_correctly_for_more_than_one(self, client, employee):
        """It read "2 change sent to HR" until this was pluralised."""
        response = client.post(
            reverse("people.RequestProfileChangeView", kwargs={"section": "contact"}),
            {**CONTACT_FORM, "phone": "0805 111 2222", "residential_address": "12 Example Crescent"},
            follow=True,
        )
        assert "2 changes sent to HR" in response.content.decode()

    def test_it_lands_in_the_queue_as_pending(self, client, employee):
        client.post(
            reverse("people.RequestProfileChangeView", kwargs={"section": "contact"}),
            {**CONTACT_FORM, "phone": "0805 111 2222"},
        )
        change = ProfileChangeRequest.objects.get()
        assert change.status == ChangeRequestStatus.PENDING
        assert change.requested_value == "0805 111 2222"

    def test_submitting_nothing_changed_is_shown_as_a_form_error(self, client, employee):
        response = client.post(reverse("people.RequestProfileChangeView", kwargs={"section": "contact"}), CONTACT_FORM)
        assert response.status_code == 200
        assert "Nothing was changed" in response.content.decode()
        assert ProfileChangeRequest.objects.count() == 0

    def test_the_bank_section_works_the_same_way(self, client, employee):
        _, person, _ = employee
        BankAccountFactory(person=person, bank_name="Old Bank", account_name="", account_number="")

        client.post(
            reverse("people.RequestProfileChangeView", kwargs={"section": "bank"}),
            {"bank_name": "New Bank", "account_name": "", "account_number": ""},
        )
        assert ProfileChangeRequest.objects.get().requested_value == "New Bank"

    def test_a_section_with_nothing_recorded_yet_says_so(self, client):
        user = UserFactory(role=roles.EMPLOYEE)
        PersonFactory(user=user)
        client.force_login(user)

        response = client.get(reverse("people.RequestProfileChangeView", kwargs={"section": "bank"}))
        assert response.status_code == 404

    def test_an_anonymous_visitor_is_sent_to_sign_in(self, client):
        response = client.get(reverse("people.RequestProfileChangeView", kwargs={"section": "contact"}))
        assert response.status_code == 302
        assert reverse("accounts.LoginView") in response.url


class TestDecidingOnIt:
    def _pending(self, employee):
        user, person, contact = employee
        return services.request_profile_changes(
            person=person, requested_by=user, instance=contact, changes={"phone": "0805 111 2222"}
        )[0]

    def test_hr_approves_and_the_record_changes(self, client, employee):
        _, _, contact = employee
        change = self._pending(employee)
        client.force_login(UserFactory(role=roles.HR))

        response = client.post(reverse("people.ApproveChangeRequestView", kwargs={"pk": change.pk}), follow=True)

        contact.refresh_from_db()
        assert contact.phone == "0805 111 2222"
        assert "Change applied and the employee told" in response.content.decode()

    def test_approving_something_already_decided_is_a_message_not_a_500(self, client, employee):
        change = self._pending(employee)
        hr = UserFactory(role=roles.HR)
        client.force_login(hr)
        url = reverse("people.ApproveChangeRequestView", kwargs={"pk": change.pk})
        client.post(url)

        response = client.post(url, follow=True)
        assert response.status_code == 200
        assert "already been decided" in response.content.decode()

    def test_hr_rejects_with_a_reason_and_the_employee_is_told(self, client, employee):
        _, _, contact = employee
        change = self._pending(employee)
        client.force_login(UserFactory(role=roles.HR))
        mail.outbox.clear()

        response = client.post(
            reverse("people.RejectChangeRequestView", kwargs={"pk": change.pk}),
            {"reason": "Confirm with your line manager first."},
            follow=True,
        )

        contact.refresh_from_db()
        change.refresh_from_db()
        assert contact.phone == "0803 000 0000"
        assert change.status == ChangeRequestStatus.REJECTED
        assert "the employee has been told why" in response.content.decode()
        assert "line manager" in mail.outbox[0].body

    def test_rejecting_without_a_reason_is_refused(self, client, employee):
        change = self._pending(employee)
        client.force_login(UserFactory(role=roles.HR))

        response = client.post(reverse("people.RejectChangeRequestView", kwargs={"pk": change.pk}), {"reason": ""})
        change.refresh_from_db()
        assert response.status_code == 200
        assert change.status == ChangeRequestStatus.PENDING

    def test_rejecting_something_already_decided_is_a_form_error(self, client, employee):
        change = self._pending(employee)
        hr = UserFactory(role=roles.HR)
        client.force_login(hr)
        services.approve_profile_change(request_obj=change, reviewed_by=hr)

        response = client.post(
            reverse("people.RejectChangeRequestView", kwargs={"pk": change.pk}),
            {"reason": "Too late."},
        )
        assert response.status_code == 200
        assert "already been decided" in response.content.decode()

    def test_the_queue_shows_hr_what_is_waiting(self, client, employee):
        self._pending(employee)
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(reverse("people.ChangeRequestListView"))
        body = response.content.decode()

        assert response.context["pending_count"] == 1
        assert "Ada Example" in body
        assert "0805 111 2222" in body


class TestOwnRecordAffordances:
    def test_the_own_record_page_offers_a_change_link(self, client, employee):
        body = client.get(reverse("people.MyRecordView")).content.decode()
        assert reverse("people.RequestProfileChangeView", kwargs={"section": "contact"}) in body

    def test_someone_elses_record_does_not_offer_it(self, client):
        hr = UserFactory(role=roles.HR)
        somebody = PersonFactory()
        ContactDetailFactory(person=somebody)
        client.force_login(hr)

        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": somebody.pk})).content.decode()
        assert reverse("people.RequestProfileChangeView", kwargs={"section": "contact"}) not in body
