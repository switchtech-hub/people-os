"""Self-service: what an employee may ask to change, and what happens next.

HR confirmed employees may update certain details "subject to HR approval".
That is a queue with a state machine, not an editable form - and the difference
is the whole of this step.
"""

from django.core import mail
from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.people import self_service, services
from peopleos.apps.people.factories import (
    BankAccountFactory,
    ContactDetailFactory,
    PersonFactory,
    StatutoryIdentityFactory,
)
from peopleos.apps.people.models import ChangeRequestStatus, ProfileChangeRequest

pytestmark = pytest.mark.django_db


@pytest.fixture
def employee():
    user = UserFactory(role=roles.EMPLOYEE)
    person = PersonFactory(user=user, legal_name="Ada Example")
    contact = ContactDetailFactory(person=person, phone="0803 000 0000")
    return user, person, contact


class TestTheAllowlist:
    def test_contact_fields_are_allowed(self):
        contact = ContactDetailFactory()
        assert self_service.is_allowed(contact, "phone") is True
        assert self_service.is_allowed(contact, "residential_address") is True

    def test_statutory_identifiers_are_not(self):
        """Nobody edits their own NIN or TIN, however convenient it would be."""
        identity = StatutoryIdentityFactory()
        for field in ("nin", "tin", "state_of_residence", "rsa_pin"):
            assert self_service.is_allowed(identity, field) is False

    def test_a_person_record_is_not_editable_this_way(self):
        person = PersonFactory()
        for field in ("legal_name", "date_of_birth", "is_active"):
            assert self_service.is_allowed(person, field) is False


class TestRequestingAChange:
    def test_the_record_is_not_touched(self, employee):
        user, person, contact = employee

        services.request_profile_changes(
            person=person,
            requested_by=user,
            instance=contact,
            changes={"phone": "0805 111 2222"},
        )

        contact.refresh_from_db()
        assert contact.phone == "0803 000 0000"
        assert ProfileChangeRequest.objects.get().status == ChangeRequestStatus.PENDING

    def test_it_keeps_what_the_record_said_at_the_time(self, employee):
        user, person, contact = employee
        services.request_profile_changes(
            person=person, requested_by=user, instance=contact, changes={"phone": "0805 111 2222"}
        )

        change = ProfileChangeRequest.objects.get()
        assert change.current_value == "0803 000 0000"
        assert change.requested_value == "0805 111 2222"

    def test_each_field_becomes_its_own_request(self, employee):
        """So HR can accept the phone number and query the address separately."""
        user, person, contact = employee
        services.request_profile_changes(
            person=person,
            requested_by=user,
            instance=contact,
            changes={"phone": "0805 111 2222", "residential_address": "2 Example Way"},
        )
        assert ProfileChangeRequest.objects.count() == 2

    def test_a_field_outside_the_allowlist_is_refused(self, employee):
        user, person, _ = employee
        identity = StatutoryIdentityFactory(person=person)

        with pytest.raises(ValidationError) as exc:
            services.request_profile_changes(
                person=person, requested_by=user, instance=identity, changes={"nin": "99999999999"}
            )
        assert exc.value.code == "field_not_allowed"
        assert ProfileChangeRequest.objects.count() == 0

    def test_a_mixed_request_is_refused_whole(self, employee):
        """One disallowed field poisons the batch rather than being dropped quietly."""
        user, person, contact = employee
        with pytest.raises(ValidationError) as exc:
            services.request_profile_changes(
                person=person,
                requested_by=user,
                instance=contact,
                changes={"phone": "0805 111 2222", "person": "somebody else"},
            )
        assert exc.value.code == "field_not_allowed"
        assert ProfileChangeRequest.objects.count() == 0

    def test_submitting_unchanged_values_is_refused(self, employee):
        user, person, contact = employee
        with pytest.raises(ValidationError) as exc:
            services.request_profile_changes(
                person=person, requested_by=user, instance=contact, changes={"phone": contact.phone}
            )
        assert exc.value.code == "no_changes"

    def test_a_second_request_for_the_same_field_is_refused(self, employee):
        user, person, contact = employee
        services.request_profile_changes(
            person=person, requested_by=user, instance=contact, changes={"phone": "0805 111 2222"}
        )
        with pytest.raises(ValidationError) as exc:
            services.request_profile_changes(
                person=person, requested_by=user, instance=contact, changes={"phone": "0805 333 4444"}
            )
        assert exc.value.code == "already_pending"

    def test_asking_about_a_record_that_does_not_exist_yet(self, employee):
        user, person, _ = employee
        with pytest.raises(ValidationError) as exc:
            services.request_profile_changes(person=person, requested_by=user, instance=None, changes={"phone": "x"})
        assert exc.value.code == "no_record"


class TestApproval:
    def _pending(self, employee):
        user, person, contact = employee
        return services.request_profile_changes(
            person=person, requested_by=user, instance=contact, changes={"phone": "0805 111 2222"}
        )[0]

    def test_it_applies_the_change_and_records_who_and_when(self, employee):
        _, _, contact = employee
        change = self._pending(employee)
        hr = UserFactory(role=roles.HR)

        services.approve_profile_change(request_obj=change, reviewed_by=hr)

        contact.refresh_from_db()
        change.refresh_from_db()
        assert contact.phone == "0805 111 2222"
        assert change.status == ChangeRequestStatus.APPROVED
        assert change.reviewed_by == hr
        assert change.reviewed_at is not None

    def test_the_employee_is_told(self, employee):
        change = self._pending(employee)
        mail.outbox.clear()

        services.approve_profile_change(request_obj=change, reviewed_by=UserFactory(role=roles.HR))

        assert len(mail.outbox) == 1
        assert "approved" in mail.outbox[0].subject.lower()

    def test_a_request_cannot_be_decided_twice(self, employee):
        change = self._pending(employee)
        hr = UserFactory(role=roles.HR)
        services.approve_profile_change(request_obj=change, reviewed_by=hr)

        with pytest.raises(ValidationError) as exc:
            services.approve_profile_change(request_obj=change, reviewed_by=hr)
        assert exc.value.code == "already_decided"

    def test_a_field_dropped_from_the_allowlist_is_refused_on_the_way_out(self, employee, monkeypatch):
        """A request written before the rules changed must not sneak through."""
        change = self._pending(employee)
        monkeypatch.setitem(self_service.ALLOWED_FIELDS, "people.contactdetail", ("residential_address",))

        with pytest.raises(ValidationError) as exc:
            services.approve_profile_change(request_obj=change, reviewed_by=UserFactory(role=roles.HR))
        assert exc.value.code == "field_not_allowed"

    def test_an_invalid_value_is_refused_rather_than_written(self, employee):
        user, person, contact = employee
        change = services.request_profile_changes(
            person=person, requested_by=user, instance=contact, changes={"phone": "nonsense"}
        )[0]

        with pytest.raises(ValidationError):
            services.approve_profile_change(request_obj=change, reviewed_by=UserFactory(role=roles.HR))
        contact.refresh_from_db()
        assert contact.phone == "0803 000 0000"

    def test_a_mail_failure_does_not_undo_the_decision(self, employee, monkeypatch, caplog):
        """The change is made and recorded; an unreachable mail server is a log line."""
        _, _, contact = employee
        change = self._pending(employee)

        def explode(*args, **kwargs):
            raise RuntimeError("smtp down")

        monkeypatch.setattr("peopleos.apps.people.services.send_mail", explode)

        with caplog.at_level("ERROR", logger="peopleos.apps.people.services"):
            services.approve_profile_change(request_obj=change, reviewed_by=UserFactory(role=roles.HR))

        contact.refresh_from_db()
        assert contact.phone == "0805 111 2222"
        assert "failed to send change request decision" in caplog.text

    def test_nothing_is_sent_to_someone_with_no_address(self, employee):
        user, person, contact = employee
        change = self._pending(employee)
        user.email = ""
        user.save()
        mail.outbox.clear()

        services.approve_profile_change(request_obj=change, reviewed_by=UserFactory(role=roles.HR))
        assert mail.outbox == []


class TestRejection:
    def _pending(self, employee):
        user, person, contact = employee
        return services.request_profile_changes(
            person=person, requested_by=user, instance=contact, changes={"phone": "0805 111 2222"}
        )[0]

    def test_it_records_the_reason_and_leaves_the_record_alone(self, employee):
        _, _, contact = employee
        change = self._pending(employee)

        services.reject_profile_change(
            request_obj=change,
            reviewed_by=UserFactory(role=roles.HR),
            reason="Please confirm this with your line manager first.",
        )

        contact.refresh_from_db()
        change.refresh_from_db()
        assert contact.phone == "0803 000 0000"
        assert change.status == ChangeRequestStatus.REJECTED
        assert "line manager" in change.decision_note

    def test_the_reason_reaches_the_employee(self, employee):
        change = self._pending(employee)
        mail.outbox.clear()

        services.reject_profile_change(
            request_obj=change, reviewed_by=UserFactory(role=roles.HR), reason="Wrong format."
        )

        assert len(mail.outbox) == 1
        assert "Wrong format." in mail.outbox[0].body

    def test_a_reason_is_required(self, employee):
        change = self._pending(employee)
        with pytest.raises(ValidationError) as exc:
            services.reject_profile_change(request_obj=change, reviewed_by=UserFactory(role=roles.HR), reason="   ")
        assert exc.value.code == "reason_required"

    def test_it_cannot_be_decided_twice(self, employee):
        change = self._pending(employee)
        hr = UserFactory(role=roles.HR)
        services.reject_profile_change(request_obj=change, reviewed_by=hr, reason="No.")

        with pytest.raises(ValidationError) as exc:
            services.reject_profile_change(request_obj=change, reviewed_by=hr, reason="Still no.")
        assert exc.value.code == "already_decided"


class TestVisibility:
    def test_hr_sees_the_whole_queue(self, employee):
        user, person, contact = employee
        services.request_profile_changes(
            person=person, requested_by=user, instance=contact, changes={"phone": "0805 111 2222"}
        )
        assert ProfileChangeRequest.objects.visible_to(UserFactory(role=roles.HR)).count() == 1

    def test_an_employee_sees_only_their_own(self, employee):
        user, person, contact = employee
        services.request_profile_changes(
            person=person, requested_by=user, instance=contact, changes={"phone": "0805 111 2222"}
        )

        assert ProfileChangeRequest.objects.visible_to(user).count() == 1
        somebody_else = UserFactory(role=roles.EMPLOYEE)
        assert ProfileChangeRequest.objects.visible_to(somebody_else).count() == 0

    def test_an_anonymous_visitor_sees_none(self, employee):
        from django.contrib.auth.models import AnonymousUser

        assert ProfileChangeRequest.objects.visible_to(AnonymousUser()).count() == 0

    def test_a_request_reads_as_person_field_and_value(self, employee):
        user, person, contact = employee
        change = services.request_profile_changes(
            person=person, requested_by=user, instance=contact, changes={"phone": "0805 111 2222"}
        )[0]
        assert "Ada Example" in str(change)
        assert "0805 111 2222" in str(change)

    def test_a_bank_account_change_is_also_offered(self, employee):
        user, person, _ = employee
        account = BankAccountFactory(person=person, bank_name="Old Bank")

        services.request_profile_changes(
            person=person, requested_by=user, instance=account, changes={"bank_name": "New Bank"}
        )
        assert ProfileChangeRequest.objects.get().field_label == "bank"
