"""Everything held about one person.

Two properties carry this module and the tests are mostly about them.

**Completeness.** An export that misses a module is worse than no export,
because it is handed over as though it were everything. So the export refuses to
build when it meets a model it has no instruction for - not at test time, at run
time, on the screen somebody is about to send from.

**Other people's data.** A leave approval names the approver; a checklist step
names who did it. Rows where somebody only acted on a colleague's record are
counted and never listed.

All dates are real 2026 dates written down.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile

import pytest

from peopleos.apps.compliance import subject_access
from peopleos.apps.compliance.models import SubjectAccessRequest
from peopleos.apps.compliance.retention import RECORD_TYPE_OF
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory
from peopleos.lib.models import ImmutableFieldError

pytestmark = pytest.mark.django_db

PDF = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"
TODAY = dt.date(2026, 9, 19)


def _leave_for(person, **kwargs):
    """A leave request without a factory, because leave has none for requests."""
    from decimal import Decimal

    from peopleos.apps.leave.factories import LeaveTypeFactory
    from peopleos.apps.leave.models import LeaveRequest

    return LeaveRequest.objects.create(
        person=person,
        leave_type=LeaveTypeFactory(name="Annual leave"),
        start_date=dt.date(2026, 6, 1),
        end_date=dt.date(2026, 6, 3),
        days=Decimal("3.0"),
        **kwargs,
    )


def _employed(**kwargs):
    person = PersonFactory(**kwargs)
    EmploymentFactory(person=person, start_date=dt.date(2026, 1, 5), end_date=None)
    return person


class TestItRefusesToBeIncomplete:
    def test_every_model_on_the_retention_schedule_has_an_export_instruction(self):
        """The chain: a new model fails the retention test, then this one.

        Add a model that holds personal data and Step 6.4's test fails until it
        is on the schedule; put it on the schedule and this fails until somebody
        has said how it appears in an export.
        """
        missing = sorted(set(RECORD_TYPE_OF) - set(subject_access.EXPORTS))

        assert missing == [], f"No export instruction for: {', '.join(missing)}"

    def test_the_export_names_no_model_that_is_not_on_the_schedule(self):
        """The other direction. An instruction for something not on the
        schedule means the two lists have drifted."""
        stray = sorted(set(subject_access.EXPORTS) - set(RECORD_TYPE_OF))

        assert stray == []

    def test_it_raises_rather_than_handing_over_something_partial(self, monkeypatch):
        """At run time, not only in a test. The screen somebody is about to
        send from is where this has to fail."""
        monkeypatch.setitem(RECORD_TYPE_OF, "people.Person2", "STAFF_RECORD")

        with pytest.raises(subject_access.ExportIncomplete, match="people.Person2"):
            subject_access.export_for(_employed())

    def test_and_says_which_model_it_does_not_know_about(self, monkeypatch):
        """The message has to name it. "Something is missing" sends somebody
        reading twenty-eight lines to work out which."""
        monkeypatch.setitem(RECORD_TYPE_OF, "something.Unknown", "STAFF_RECORD")

        with pytest.raises(subject_access.ExportIncomplete) as raised:
            subject_access.check_complete()

        assert "something.Unknown" in str(raised.value)


class TestWhatIsInIt:
    def test_the_person_is_in_their_own_export(self):
        person = _employed(legal_name="Ada Example")

        export = subject_access.export_for(person)

        record = next(s for s in export["sections"] if s["model"] == "people.Person")
        assert record["rows"][0]["legal_name"] == "Ada Example"

    def test_their_employment_is_too(self):
        person = _employed()

        export = subject_access.export_for(person)

        assert any(s["model"] == "people.Employment" and s["rows"] for s in export["sections"])

    def test_and_records_reached_through_a_parent(self):
        """Salary hangs off employment, not off the person. A path rather than
        a field name, and it has to be walked or the export is short by a
        module nobody notices."""
        from decimal import Decimal

        from peopleos.apps.people.models import SalaryRecord

        person = _employed()
        SalaryRecord.objects.create(
            employment=person.employments.first(), annual_gross=Decimal("5400000"), effective_from=dt.date(2026, 1, 5)
        )

        export = subject_access.export_for(person)

        assert any(s["model"] == "people.SalaryRecord" and s["rows"] for s in export["sections"])

    def test_a_section_with_nothing_in_it_is_left_out(self):
        """Twenty-eight empty headings help nobody read their own record."""
        person = _employed()

        export = subject_access.export_for(person)

        assert all(s["rows"] or s["acted_on_others"] for s in export["sections"])

    def test_every_field_is_included_without_anybody_listing_them(self):
        """A field added to a model later is in the export without somebody
        remembering. Enumerated from the model, not written down twice."""
        person = _employed(legal_name="Ada Example", preferred_name="Ada")

        export = subject_access.export_for(person)

        record = next(s for s in export["sections"] if s["model"] == "people.Person")
        assert "preferred_name" in record["rows"][0]

    def test_audit_columns_are_not(self):
        """Who typed a row and when is not what the row is about."""
        person = _employed()

        export = subject_access.export_for(person)

        record = next(s for s in export["sections"] if s["model"] == "people.Person")
        assert "created_user" not in record["rows"][0]
        assert "modified_date" not in record["rows"][0]

    def test_a_password_hash_is_never_in_anybody_s_export(self):
        """Not even their own."""
        from peopleos.apps.accounts.factories import UserFactory

        person = _employed(user=UserFactory())

        export = subject_access.export_for(person)

        account = next(s for s in export["sections"] if s["model"] == "accounts.User")
        assert "password" not in account["rows"][0]

    def test_choices_are_shown_as_words_rather_than_codes(self):
        person = _employed()

        export = subject_access.export_for(person)

        employment = next(s for s in export["sections"] if s["model"] == "people.Employment")
        assert employment["rows"][0]["contract_type"] != "FULL_TIME"

    def test_files_are_listed_with_their_checksum_and_handed_over_alongside(self):
        from peopleos.apps.documents import services as document_services
        from peopleos.apps.documents.factories import DocumentTypeFactory

        person = _employed()
        document_services.file_document(
            person=person,
            document_type=DocumentTypeFactory(name="Signed contract"),
            upload=SimpleUploadedFile("contract.pdf", PDF, content_type="application/pdf"),
            uploaded_by=None,
        )

        export = subject_access.export_for(person)

        assert export["attachments"][0]["filename"] == "contract.pdf"
        assert len(export["attachments"][0]["checksum"]) == 64

    def test_the_path_on_disk_is_not_in_the_export(self):
        """An implementation detail, and not the document."""
        from peopleos.apps.documents import services as document_services
        from peopleos.apps.documents.factories import DocumentTypeFactory

        person = _employed()
        document_services.file_document(
            person=person,
            document_type=DocumentTypeFactory(name="Signed contract"),
            upload=SimpleUploadedFile("contract.pdf", PDF, content_type="application/pdf"),
            uploaded_by=None,
        )

        export = subject_access.export_for(person)

        documents = next(s for s in export["sections"] if s["model"] == "documents.Document")
        assert "file" not in documents["rows"][0]


class TestOtherPeoplesDataStaysOut:
    def test_leave_they_asked_for_is_theirs(self):
        person = _employed()
        _leave_for(person)

        export = subject_access.export_for(person)

        leave = next(s for s in export["sections"] if s["model"] == "leave.LeaveRequest")
        assert len(leave["rows"]) == 1

    def test_leave_they_approved_for_somebody_else_is_counted_and_not_listed(self):
        """A leave approval names the approver, and the request itself is the
        other person's. "You approved fourteen" is their data; whose, is not."""
        approver = _employed()
        _leave_for(_employed(), decided_by=approver)

        export = subject_access.export_for(approver)

        leave = next(s for s in export["sections"] if s["model"] == "leave.LeaveRequest")
        assert leave["rows"] == []
        assert leave["acted_on_others"] == 1

    def test_a_checklist_step_they_did_for_somebody_else_is_counted_too(self):
        from peopleos.apps.lifecycle import services as lifecycle_services
        from peopleos.apps.lifecycle.choices import Assignee, LifecycleEvent
        from peopleos.apps.lifecycle.factories import TaskTemplateFactory, TaskTemplateItemFactory

        doer = _employed()
        template = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING)
        TaskTemplateItemFactory(template=template, title="A step", assignee=Assignee.EMPLOYEE)
        checklist = lifecycle_services.start_checklist(
            person=_employed(), template=template, event_date=dt.date(2026, 3, 2)
        )
        lifecycle_services.complete_item(item=checklist.items.get(), by=doer)

        export = subject_access.export_for(doer)

        steps = next(s for s in export["sections"] if s["model"] == "lifecycle.ChecklistItem")
        assert steps["rows"] == []
        assert steps["acted_on_others"] == 1

    def test_who_read_their_file_is_theirs_and_names_the_reader(self):
        """The half of the access log the subject is entitled to. The names are
        part of the answer to "who has been through my file"."""
        from django.contrib.contenttypes.models import ContentType

        from peopleos.apps.accounts.factories import UserFactory
        from peopleos.apps.accounts.models import AccessLog
        from peopleos.apps.people.models import Person

        person = _employed()
        reader = UserFactory()
        AccessLog.objects.create(
            user=reader,
            content_type=ContentType.objects.get_for_model(Person),
            object_id=person.pk,
            outcome="GRANTED",
        )

        export = subject_access.export_for(person)

        log = next(s for s in export["sections"] if s["model"] == "accounts.AccessLog")
        assert len(log["rows"]) == 1
        assert reader.email in str(log["rows"][0]["user"])

    def test_and_whose_files_they_read_is_counted_rather_than_listed(self):
        """The other half. What Ada read is her activity; whose records those
        were belongs to those people."""
        from django.contrib.contenttypes.models import ContentType

        from peopleos.apps.accounts.factories import UserFactory
        from peopleos.apps.accounts.models import AccessLog
        from peopleos.apps.people.models import Person

        reader = _employed(user=UserFactory())
        AccessLog.objects.create(
            user=reader.user,
            content_type=ContentType.objects.get_for_model(Person),
            object_id=_employed().pk,
            outcome="GRANTED",
        )

        export = subject_access.export_for(reader)

        log = next(s for s in export["sections"] if s["model"] == "accounts.AccessLog")
        assert log["rows"] == []
        assert log["acted_on_others"] == 1

    def test_the_export_says_so_in_words(self):
        """Somebody reading it should not have to infer why a number appears
        where they expected a list."""
        export = subject_access.export_for(_employed())

        assert "not yours" in export["note"]

    def test_nobody_else_s_record_appears_anywhere_in_it(self):
        person = _employed(legal_name="Ada Example")
        other = _employed(legal_name="Chidi Example")
        _leave_for(other, decided_by=person)

        export = subject_access.export_for(person)

        assert "Chidi Example" not in str(export["sections"])


class TestTheRequestItself:
    def test_the_thirty_days_run_from_the_day_they_asked(self):
        """Not from the day somebody got round to entering it."""
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        assert request.due_on == dt.date(2026, 9, 2)

    def test_a_request_dated_in_the_future_is_refused(self):
        with pytest.raises(ValidationError) as refusal:
            subject_access.record_request(person=_employed(), requested_on=dt.date(2030, 1, 1))

        assert refusal.value.code == "in_the_future"

    def test_a_second_unanswered_request_for_the_same_person_is_refused(self):
        person = _employed()
        subject_access.record_request(person=person, requested_on=dt.date(2026, 8, 3))

        with pytest.raises(ValidationError) as refusal:
            subject_access.record_request(person=person, requested_on=dt.date(2026, 8, 10))

        assert refusal.value.code == "already_outstanding"

    def test_but_a_new_one_can_be_recorded_once_the_first_is_answered(self):
        person = _employed()
        first = subject_access.record_request(person=person, requested_on=dt.date(2026, 8, 3))
        subject_access.mark_answered(request=first, answered_on=dt.date(2026, 8, 20))

        second = subject_access.record_request(person=person, requested_on=dt.date(2026, 9, 1))

        assert second.pk != first.pk

    def test_answering_it_twice_is_refused(self):
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))
        subject_access.mark_answered(request=request, answered_on=dt.date(2026, 8, 20))

        with pytest.raises(ValidationError) as refusal:
            subject_access.mark_answered(request=request, answered_on=dt.date(2026, 8, 21))

        assert refusal.value.code == "already_answered"

    def test_it_cannot_be_answered_before_it_was_asked(self):
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        with pytest.raises(ValidationError) as refusal:
            subject_access.mark_answered(request=request, answered_on=dt.date(2026, 7, 1))

        assert refusal.value.code == "before_it_was_asked"

    def test_the_model_refuses_it_too(self):
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))
        request.answered_on = dt.date(2026, 7, 1)

        with pytest.raises(ValidationError, match="before it was asked"):
            request.clean()

    def test_an_unanswered_one_past_thirty_days_is_overdue_and_says_how_late(self):
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        assert SubjectAccessRequest.objects.overdue(on=TODAY).count() == 1
        assert request.days_late(TODAY) == 17

    def test_and_does_not_age_off(self):
        subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        assert SubjectAccessRequest.objects.overdue(on=dt.date(2028, 1, 1)).count() == 1

    def test_an_answered_one_is_not_late_however_late_it_was(self):
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))
        subject_access.mark_answered(request=request, answered_on=TODAY)

        assert request.days_late(TODAY) == 0
        assert SubjectAccessRequest.objects.overdue(on=TODAY).count() == 0

    def test_it_cannot_be_edited_or_deleted(self):
        subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))
        request = SubjectAccessRequest.objects.get()
        request.requested_on = dt.date(2026, 1, 1)

        with pytest.raises(ImmutableFieldError):
            request.save()
        assert SubjectAccessRequest.objects.get().can_be_deleted() is False

    def test_it_reads_without_naming_anybody(self):
        """That a named person asked what is held about them is not a log
        line's business."""
        person = _employed(legal_name="Ada Example")
        request = subject_access.record_request(person=person, requested_on=dt.date(2026, 8, 3))

        assert str(request) == "asked 2026-08-03"
        assert "Ada" not in str(request)

    def test_the_request_appears_in_the_export_it_produces(self):
        """Somebody asking what is held about them is entitled to know that
        they asked, and when the Group answered."""
        person = _employed()
        subject_access.record_request(person=person, requested_on=dt.date(2026, 8, 3))

        export = subject_access.export_for(person)

        assert any(s["model"] == "compliance.SubjectAccessRequest" and s["rows"] for s in export["sections"])


class TestTheAlertEngine:
    def test_an_outstanding_request_warns_through_the_engine_that_already_exists(self):
        from peopleos.apps.documents.alerts import subject_access_requests_due

        subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 9, 1))

        assert len(subject_access_requests_due(dt.date(2026, 9, 10))) == 1

    def test_an_answered_one_stops(self):
        from peopleos.apps.documents.alerts import subject_access_requests_due

        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 9, 1))
        subject_access.mark_answered(request=request, answered_on=dt.date(2026, 9, 10))

        assert subject_access_requests_due(dt.date(2026, 9, 11)) == []

    def test_a_late_one_goes_on_warning(self):
        from peopleos.apps.documents.alerts import subject_access_requests_due

        subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        assert len(subject_access_requests_due(dt.date(2027, 1, 1))) == 1

    def test_the_warning_names_the_person_it_is_about(self):
        from peopleos.apps.documents.alerts import subject_access_requests_due

        subject_access.record_request(person=_employed(legal_name="Ada Example"), requested_on=dt.date(2026, 9, 1))

        assert subject_access_requests_due(dt.date(2026, 9, 10))[0].about == "Ada Example"


class TestThroughTheScreens:
    def _hr(self, client):
        from peopleos.apps.accounts import roles
        from peopleos.apps.accounts.factories import UserFactory

        user = UserFactory(role=roles.HR)
        PersonFactory(user=user)
        client.force_login(user)
        return user

    def test_recording_a_request_and_building_the_export(self, client):
        from django.urls import reverse

        self._hr(client)
        person = _employed(legal_name="Ada Example")

        client.post(
            reverse("compliance.RecordSubjectAccessRequestView"),
            {
                "person": str(person.pk),
                "requested_on": "2026-08-03",
                "how_it_arrived": "By email",
                "note": "",
            },
        )

        request = SubjectAccessRequest.objects.get(person=person)
        assert request.due_on == dt.date(2026, 9, 2)
        page = client.get(reverse("compliance.SubjectAccessExportView", args=[request.pk]))
        assert "Ada Example" in page.content.decode()

    def test_the_page_says_it_will_not_build_a_partial_export(self, client):
        """Somebody about to send this needs to know what it guarantees."""
        from django.urls import reverse

        self._hr(client)
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        body = client.get(reverse("compliance.SubjectAccessExportView", args=[request.pk])).content.decode()

        assert "will not build a partial export" in body

    def test_the_page_explains_why_a_count_appears_instead_of_a_list(self, client):
        from django.urls import reverse

        self._hr(client)
        approver = _employed()
        _leave_for(_employed(), decided_by=approver)
        request = subject_access.record_request(person=approver, requested_on=dt.date(2026, 8, 3))

        body = client.get(reverse("compliance.SubjectAccessExportView", args=[request.pk])).content.decode()

        assert "belonging to somebody else" in body or "belonging to other people" in body

    def test_an_overdue_request_leads_the_list_and_says_how_late(self, client):
        from django.urls import reverse

        self._hr(client)
        subject_access.record_request(person=_employed(), requested_on=dt.date(2020, 8, 3))

        response = client.get(reverse("compliance.SubjectAccessListView"))

        assert len(response.context["overdue"]) == 1
        assert "days late" in response.content.decode()

    def test_marking_it_answered_takes_it_off(self, client):
        from django.urls import reverse

        self._hr(client)
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        client.post(reverse("compliance.MarkSubjectAccessAnsweredView", args=[request.pk]))

        response = client.get(reverse("compliance.SubjectAccessListView"))
        assert response.context["overdue"] == []
        assert response.context["outstanding"] == []
        assert len(response.context["answered"]) == 1

    def test_a_second_request_for_the_same_person_comes_back_as_a_message(self, client):
        from django.urls import reverse

        self._hr(client)
        person = _employed()
        subject_access.record_request(person=person, requested_on=dt.date(2026, 8, 3))

        response = client.post(
            reverse("compliance.RecordSubjectAccessRequestView"),
            {"person": str(person.pk), "requested_on": "2026-08-10", "how_it_arrived": "", "note": ""},
        )

        assert response.status_code == 200
        assert "already an unanswered request" in response.content.decode()
        assert SubjectAccessRequest.objects.count() == 1

    def test_marking_one_answered_twice_comes_back_as_a_message(self, client):
        from django.urls import reverse

        self._hr(client)
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))
        client.post(reverse("compliance.MarkSubjectAccessAnsweredView", args=[request.pk]))

        response = client.post(reverse("compliance.MarkSubjectAccessAnsweredView", args=[request.pk]), follow=True)

        assert "already answered" in response.content.decode()

    def test_the_sections_come_in_the_order_a_person_would_tell_it(self, client):
        """Who they are, then their job, then what hung off it. Not sorted by
        the name of a database table."""
        from django.urls import reverse

        from peopleos.apps.accounts.factories import UserFactory

        self._hr(client)
        # With an account, so the section exists to be ordered against. An empty
        # section is left out, which is why this cannot use a bare person.
        person = _employed(user=UserFactory())
        request = subject_access.record_request(person=person, requested_on=dt.date(2026, 8, 3))

        response = client.get(reverse("compliance.SubjectAccessExportView", args=[request.pk]))

        models = [s["model"] for s in response.context["export"]["sections"]]
        assert models.index("people.Person") < models.index("people.Employment")
        assert models.index("people.Employment") < models.index("accounts.User")

    def test_nothing_waiting_says_so(self, client):
        from django.urls import reverse

        self._hr(client)

        assert "Nothing waiting" in client.get(reverse("compliance.SubjectAccessListView")).content.decode()


class TestWhoCanSeeARequest:
    def test_an_anonymous_visitor_sees_none(self):
        from django.contrib.auth.models import AnonymousUser

        subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        assert SubjectAccessRequest.objects.visible_to(AnonymousUser()).count() == 0

    def test_an_inactive_account_sees_none(self):
        from peopleos.apps.accounts.factories import UserFactory

        subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        assert SubjectAccessRequest.objects.visible_to(UserFactory(is_active=False)).count() == 0

    def test_a_superuser_sees_everything(self):
        from peopleos.apps.accounts.factories import SuperUserFactory

        subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))

        assert SubjectAccessRequest.objects.visible_to(SuperUserFactory()).count() == 1

    def test_one_answered_on_the_day_it_was_asked_passes_the_model_check(self):
        request = subject_access.record_request(person=_employed(), requested_on=dt.date(2026, 8, 3))
        request.answered_on = dt.date(2026, 8, 3)

        request.clean()  # does not raise

        assert request.is_answered is True
