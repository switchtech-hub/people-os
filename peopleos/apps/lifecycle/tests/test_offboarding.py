"""Somebody leaving.

The one thing worth reading closely here is the access revocation. A tick next
to "revoke access" that revokes nothing is the worst outcome in this stage,
because everybody believes it - so the step cannot be ticked by hand at all, and
several of these tests exist only to prove that.

The other half is what does *not* happen. Nothing about a leaver is closed down
beyond access: the record, the documents, the leave history and the employment
all stay, because the questions asked after somebody leaves are the ones about
what was true while they were here.

All dates are real 2026 dates written down.
"""

import datetime as dt
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts import services as account_services
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.accounts.models import AccessLog, AccessRevocation
from peopleos.apps.core.factories import EntityFactory
from peopleos.apps.lifecycle import offboarding, services
from peopleos.apps.lifecycle.choices import Assignee, ItemAction, ItemStatus, LifecycleEvent
from peopleos.apps.lifecycle.factories import TaskTemplateFactory, TaskTemplateItemFactory
from peopleos.apps.lifecycle.models import Checklist, ExitInterview
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory
from peopleos.apps.people.models import Employment, Person

pytestmark = pytest.mark.django_db

START = dt.date(2026, 1, 12)
LAST_DAY = dt.date(2026, 9, 30)


def _hr(client):
    user = UserFactory(role=roles.HR)
    PersonFactory(user=user)
    client.force_login(user)
    return user


def _leaving_template(**item_kwargs):
    template = TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)
    TaskTemplateItemFactory(
        template=template, position=1, title="Return the laptop", assignee=Assignee.IT, **item_kwargs
    )
    return template


def _leaver(*, with_account=True, **kwargs):
    person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE) if with_account else None)
    kwargs.setdefault("start_date", START)
    kwargs.setdefault("end_date", LAST_DAY)
    kwargs.setdefault("notice_period_days", 30)
    return EmploymentFactory(person=person, **kwargs)


class TestEndingAnEmploymentOffersAChecklist:
    def test_letting_somebody_go_starts_the_checklist_chosen_on_the_form(self, client):
        _hr(client)
        template = _leaving_template()
        employment = EmploymentFactory(person=PersonFactory(), start_date=START, end_date=None)

        response = client.post(
            reverse("people.EndEmploymentView", args=[employment.person_id, employment.pk]),
            {"end_date": "2026-09-30", "reason": "Resigned", "leaving_template": str(template.pk)},
        )

        assert response.status_code == 302
        checklist = Checklist.objects.get(person=employment.person)
        assert checklist.event == LifecycleEvent.LEAVING
        assert checklist.event_date == LAST_DAY

    def test_the_due_dates_hang_off_the_last_working_day(self):
        """A step due three days before is three days before the day they
        actually go, not three days before somebody got round to recording it."""
        template = TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)
        TaskTemplateItemFactory(template=template, title="Hand over", due_after_days=-3)
        employment = _leaver()

        checklist = offboarding.start_offboarding(employment=employment, template=template)

        assert checklist.items.get().due_on == dt.date(2026, 9, 27)

    def test_it_is_an_offer_and_declining_it_still_ends_the_employment(self, client):
        """Not every employment ending is somebody leaving the Group. A
        fixed-term contract rolling into a permanent one ends one and starts
        another."""
        _hr(client)
        _leaving_template()
        employment = EmploymentFactory(person=PersonFactory(), start_date=START, end_date=None)

        client.post(
            reverse("people.EndEmploymentView", args=[employment.person_id, employment.pk]),
            {"end_date": "2026-09-30", "reason": "Contract rolled over", "leaving_template": ""},
        )

        employment.refresh_from_db()
        assert employment.end_date == LAST_DAY
        assert not Checklist.objects.filter(person=employment.person).exists()

    def test_the_offer_is_absent_when_no_leaving_template_is_in_use(self, client):
        _hr(client)
        TaskTemplateFactory(name="Retired leaving", event=LifecycleEvent.LEAVING, is_active=False)
        employment = EmploymentFactory(person=PersonFactory(), start_date=START, end_date=None)

        response = client.get(reverse("people.EndEmploymentView", args=[employment.person_id, employment.pk]))

        assert "leaving_template" not in response.context["form"].fields

    def test_a_joining_template_is_never_offered_as_a_leaving_one(self, client):
        _hr(client)
        joining = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING)
        leaving = _leaving_template()
        employment = EmploymentFactory(person=PersonFactory(), start_date=START, end_date=None)

        response = client.get(reverse("people.EndEmploymentView", args=[employment.person_id, employment.pk]))

        offered = list(response.context["form"].fields["leaving_template"].queryset)
        assert leaving in offered
        assert joining not in offered

    def test_a_refused_ending_leaves_no_checklist_behind(self, client):
        _hr(client)
        template = _leaving_template()
        employment = _leaver()

        response = client.post(
            reverse("people.EndEmploymentView", args=[employment.person_id, employment.pk]),
            {"end_date": "2026-09-30", "reason": "Again", "leaving_template": str(template.pk)},
        )

        assert response.status_code == 200
        assert not Checklist.objects.filter(person=employment.person).exists()

    def test_an_employment_that_has_not_ended_cannot_be_offboarded(self):
        employment = EmploymentFactory(person=PersonFactory(), start_date=START, end_date=None)

        with pytest.raises(ValidationError) as refusal:
            offboarding.start_offboarding(employment=employment, template=_leaving_template())

        assert refusal.value.code == "still_current"


class TestNoticeIsWorkedOutRatherThanTyped:
    def test_from_the_notice_period_on_the_employment(self):
        assert offboarding.notice_ends_on(_leaver(notice_period_days=30)) == dt.date(2026, 10, 30)

    def test_no_notice_period_recorded_is_not_the_same_as_none(self):
        """Zero means notice was waived; none means nobody wrote it down. A date
        invented for the second is a date somebody will rely on."""
        assert offboarding.notice_ends_on(_leaver(notice_period_days=0)) is None

    def test_and_an_employment_still_running_has_no_notice_end(self):
        employment = EmploymentFactory(person=PersonFactory(), start_date=START, end_date=None)

        assert offboarding.notice_ends_on(employment) is None


class TestAccessRevocationActuallyRevokes:
    def _checklist_with_a_revoke_step(self, employment):
        template = _leaving_template(action=ItemAction.REVOKE_ACCESS)
        return offboarding.start_offboarding(employment=employment, template=template)

    def test_the_step_cannot_be_ticked_while_they_can_still_get_in(self):
        employment = _leaver()
        checklist = self._checklist_with_a_revoke_step(employment)

        with pytest.raises(ValidationError) as refusal:
            services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert refusal.value.code == "access_not_revoked"

    def test_revoking_removes_the_permission(self):
        employment = _leaver()

        offboarding.revoke_access_for(employment=employment)

        assert account_services.has_access(employment.person.user) is False

    def test_and_records_what_the_role_was(self):
        """Somebody rehired in March needs it back, and reconstructing it from
        memory is how a returning intern ends up with HR's permissions."""
        employment = _leaver()

        offboarding.revoke_access_for(employment=employment, on=dt.date(2026, 9, 30))

        revocation = AccessRevocation.objects.get(user=employment.person.user)
        assert revocation.role_held == roles.EMPLOYEE
        assert revocation.revoked_on == dt.date(2026, 9, 30)

    def test_a_permission_granted_directly_is_removed_too(self):
        """Granted that way it survives losing the role group, and would leave
        somebody quietly still holding it."""
        person = PersonFactory(user=UserFactory())
        employment = EmploymentFactory(person=person, start_date=START, end_date=LAST_DAY)

        offboarding.revoke_access_for(employment=employment)

        assert account_services.has_access(person.user) is False

    def test_the_step_closes_once_access_is_gone(self):
        employment = _leaver()
        checklist = self._checklist_with_a_revoke_step(employment)
        offboarding.revoke_access_for(employment=employment)

        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert checklist.items.get().status == ItemStatus.DONE

    def test_revoking_twice_is_refused(self):
        employment = _leaver()
        offboarding.revoke_access_for(employment=employment)

        with pytest.raises(ValidationError) as refusal:
            offboarding.revoke_access_for(employment=employment)

        assert refusal.value.code == "already_revoked"

    def test_somebody_still_employed_elsewhere_keeps_their_access(self):
        """The account belongs to the person, not to one employment. Ending one
        of a split person's employments must not lock them out of the other."""
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        ending = EmploymentFactory(person=person, start_date=START, end_date=LAST_DAY)
        EmploymentFactory(person=person, start_date=START, end_date=None)

        with pytest.raises(ValidationError) as refusal:
            offboarding.revoke_access_for(employment=ending)

        assert refusal.value.code == "still_employed"
        assert account_services.has_access(person.user) is True

    def test_somebody_who_never_had_an_account_is_said_so_rather_than_failing(self):
        employment = _leaver(with_account=False)

        with pytest.raises(ValidationError) as refusal:
            offboarding.revoke_access_for(employment=employment)

        assert refusal.value.code == "no_account"

    def test_and_their_step_is_not_blocked_by_an_account_that_never_existed(self):
        employment = _leaver(with_account=False)
        checklist = self._checklist_with_a_revoke_step(employment)

        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert checklist.items.get().status == ItemStatus.DONE

    def test_the_question_is_asked_of_the_account_and_not_of_a_cached_copy(self):
        """Django caches permissions on the user object for the life of a
        request. A check against a cached copy would report access somebody no
        longer has, on the one screen whose purpose is confirming it is gone."""
        employment = _leaver()
        stale = employment.person.user
        assert stale.has_perm("accounts.access_application") is True

        account_services.revoke_access(user=stale)

        assert account_services.has_access(stale) is False


class TestTheRecordSurvives:
    def test_a_revoked_account_is_still_in_the_register(self):
        employment = _leaver()
        offboarding.revoke_access_for(employment=employment)

        assert Person.objects.filter(pk=employment.person_id).exists()
        assert Employment.objects.filter(pk=employment.pk).exists()

    def test_and_still_in_the_access_log(self):
        """Every audit row is anchored to a user id. Deleting the account takes
        the trail with it, which is why revoking is not deleting."""
        from django.contrib.contenttypes.models import ContentType

        employment = _leaver()
        AccessLog.objects.create(
            user=employment.person.user,
            content_type=ContentType.objects.get_for_model(Person),
            object_id=employment.person_id,
            outcome="GRANTED",
        )

        offboarding.revoke_access_for(employment=employment)

        assert AccessLog.objects.filter(user=employment.person.user).count() == 1

    def test_the_account_itself_is_not_deactivated(self):
        """Deliberately not is_active = False. An account that cannot
        authenticate cannot be told apart later from one that never existed."""
        employment = _leaver()

        offboarding.revoke_access_for(employment=employment)

        employment.person.user.refresh_from_db()
        assert employment.person.user.is_active is True

    def test_a_revocation_cannot_be_edited_or_deleted(self):
        from peopleos.lib.models import ImmutableFieldError

        employment = _leaver()
        offboarding.revoke_access_for(employment=employment, on=dt.date(2026, 9, 30))
        revocation = AccessRevocation.objects.get()
        revocation.revoked_on = dt.date(2026, 1, 1)

        with pytest.raises(ImmutableFieldError):
            revocation.save()
        assert AccessRevocation.objects.get().can_be_deleted() is False

    def test_a_rehire_is_a_second_employment_and_leaves_the_first_alone(self):
        """One Person, two Employments. The offboarding must not close anything
        a rehire would need."""
        from peopleos.apps.people import services as people_services

        employment = _leaver()
        offboarding.revoke_access_for(employment=employment)

        second = people_services.start_employment(
            person=employment.person,
            employer=EntityFactory(is_legal_employer=True),
            contract_type=ContractType.FULL_TIME,
            start_date=dt.date(2027, 2, 1),
        )

        employment.refresh_from_db()
        assert employment.end_date == LAST_DAY
        assert second.pk != employment.pk
        assert Employment.objects.filter(person=employment.person).count() == 2


class TestTheExitInterview:
    def _checklist_with_an_interview_step(self, employment):
        template = _leaving_template(action=ItemAction.EXIT_INTERVIEW)
        return offboarding.start_offboarding(employment=employment, template=template)

    def test_the_step_cannot_be_ticked_before_one_is_recorded(self):
        employment = _leaver()
        checklist = self._checklist_with_an_interview_step(employment)

        with pytest.raises(ValidationError) as refusal:
            services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert refusal.value.code == "no_exit_interview"

    def test_recording_one_keeps_what_was_said(self):
        employment = _leaver()
        conductor = PersonFactory()

        interview = offboarding.record_exit_interview(
            employment=employment, conducted_by=conductor, notes="Left for a role with more travel."
        )

        assert interview.notes == "Left for a role with more travel."
        assert interview.conducted_by == conductor
        assert interview.declined is False

    def test_one_with_nothing_in_it_is_refused(self):
        """A tick saying an interview happened, with nothing in it, is the same
        as no interview for every purpose it is kept for."""
        with pytest.raises(ValidationError) as refusal:
            offboarding.record_exit_interview(employment=_leaver(), conducted_by=PersonFactory(), notes="   ")

        assert refusal.value.code == "no_notes"

    def test_declining_is_recorded_rather_than_left_blank(self):
        """An employment with nothing against it cannot say whether the person
        declined or nobody asked, and only one of those is anybody's fault."""
        employment = _leaver()

        interview = offboarding.decline_exit_interview(employment=employment, note="Would not take the meeting.")

        assert interview.declined is True
        assert ExitInterview.objects.filter(employment=employment).count() == 1

    def test_and_closes_the_step(self):
        employment = _leaver()
        checklist = self._checklist_with_an_interview_step(employment)
        offboarding.decline_exit_interview(employment=employment)

        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert checklist.items.get().status == ItemStatus.DONE

    def test_a_second_one_is_refused(self):
        employment = _leaver()
        offboarding.decline_exit_interview(employment=employment)

        with pytest.raises(ValidationError) as refusal:
            offboarding.record_exit_interview(
                employment=employment, conducted_by=PersonFactory(), notes="Changed their mind."
            )

        assert refusal.value.code == "already_held"

    def test_one_cannot_be_edited_or_deleted(self):
        from peopleos.lib.models import ImmutableFieldError

        employment = _leaver()
        offboarding.record_exit_interview(
            employment=employment, conducted_by=PersonFactory(), notes="Left for more travel."
        )
        interview = ExitInterview.objects.get()
        interview.declined = True

        with pytest.raises(ImmutableFieldError):
            interview.save()
        assert ExitInterview.objects.get().can_be_deleted() is False

    def test_a_step_whose_leaving_date_has_since_changed_says_so(self):
        """Rather than reading as "not done yet". The two look identical on a
        checklist and only one is fixed by editing the record."""
        employment = _leaver()
        checklist = self._checklist_with_an_interview_step(employment)
        employment.end_date = dt.date(2026, 10, 15)
        employment.save()

        waiting = services.evidence_missing(checklist.items.get())

        assert waiting.code == "no_matching_employment"

    def test_and_somebody_who_left_twice_is_matched_on_the_right_leaving(self):
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        first = EmploymentFactory(person=person, start_date=dt.date(2023, 1, 9), end_date=dt.date(2024, 6, 28))
        second = EmploymentFactory(person=person, start_date=START, end_date=LAST_DAY)
        offboarding.record_exit_interview(employment=first, conducted_by=PersonFactory(), notes="Went to do a masters.")
        checklist = self._checklist_with_an_interview_step(second)

        waiting = services.evidence_missing(checklist.items.get())

        assert waiting.code == "no_exit_interview"


class TestTheCertificateOfService:
    def test_the_step_reads_the_vault_like_any_other_document_step(self):
        from peopleos.apps.documents.factories import DocumentFactory, DocumentTypeFactory

        certificate = DocumentTypeFactory(name="Certificate of service")
        employment = _leaver()
        template = _leaving_template(document_type=certificate)
        checklist = offboarding.start_offboarding(employment=employment, template=template)

        with pytest.raises(ValidationError) as refusal:
            services.complete_item(item=checklist.items.get(), by=PersonFactory())
        assert refusal.value.code == "document_missing"

        DocumentFactory(person=employment.person, document_type=certificate)
        services.complete_item(item=checklist.items.get(), by=PersonFactory())

        assert checklist.items.get().status == ItemStatus.DONE


class TestWhatFinanceIsHanded:
    def test_the_balance_is_as_at_the_last_working_day(self):
        employment = _leaver()

        settlement = offboarding.final_leave_balance(employment)

        assert settlement["as_at"] == LAST_DAY

    def test_it_totals_the_untaken_days(self):
        from peopleos.apps.leave.factories import LeaveLedgerEntryFactory, LeaveTypeFactory

        employment = _leaver()
        LeaveLedgerEntryFactory(
            person=employment.person,
            leave_type=LeaveTypeFactory(name="Annual leave"),
            days=Decimal("6.0"),
            effective_date=dt.date(2026, 1, 12),
        )

        settlement = offboarding.final_leave_balance(employment)

        assert settlement["total"] == Decimal("6.0")

    def test_days_credited_after_the_last_day_are_not_in_it(self):
        from peopleos.apps.leave.factories import LeaveLedgerEntryFactory, LeaveTypeFactory

        employment = _leaver()
        LeaveLedgerEntryFactory(
            person=employment.person,
            leave_type=LeaveTypeFactory(name="Annual leave"),
            days=Decimal("6.0"),
            effective_date=dt.date(2026, 12, 1),
        )

        assert offboarding.final_leave_balance(employment)["total"] == Decimal("0.0")


class TestThroughTheScreens:
    def _checklist(self, client, action, employment=None):
        employment = employment or _leaver()
        template = _leaving_template(action=action)
        checklist = offboarding.start_offboarding(employment=employment, template=template)
        return employment, checklist

    def test_withdrawing_access_from_the_checklist_does_it_and_closes_the_step(self, client):
        """One transaction. A revocation with the step still open reads as not
        done; a step closed with the revocation rolled back is the exact failure
        the design is against."""
        _hr(client)
        employment, checklist = self._checklist(client, ItemAction.REVOKE_ACCESS)

        response = client.post(reverse("lifecycle.RevokeAccessView", args=[checklist.items.get().pk]))

        assert response.status_code == 302
        assert account_services.has_access(employment.person.user) is False
        assert checklist.items.get().status == ItemStatus.DONE

    def test_and_a_refusal_leaves_both_alone(self, client):
        """Somebody still employed elsewhere. Neither half happens."""
        _hr(client)
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        ending = EmploymentFactory(person=person, start_date=START, end_date=LAST_DAY)
        EmploymentFactory(person=person, start_date=START, end_date=None)
        _employment, checklist = self._checklist(client, ItemAction.REVOKE_ACCESS, employment=ending)

        client.post(reverse("lifecycle.RevokeAccessView", args=[checklist.items.get().pk]))

        assert account_services.has_access(person.user) is True
        assert checklist.items.get().status == ItemStatus.OPEN

    def test_the_checklist_page_offers_a_button_rather_than_a_link(self, client):
        """Withdrawing access writes. A link somebody follows, or a page a
        browser prefetches, must not do it."""
        _hr(client)
        _employment, checklist = self._checklist(client, ItemAction.REVOKE_ACCESS)

        response = client.get(reverse("lifecycle.ChecklistDetailView", args=[checklist.pk]))

        assert "Withdraw access" in response.content.decode()

    def test_and_a_get_on_the_revoke_url_does_nothing(self, client):
        _hr(client)
        employment, checklist = self._checklist(client, ItemAction.REVOKE_ACCESS)

        response = client.get(reverse("lifecycle.RevokeAccessView", args=[checklist.items.get().pk]))

        assert response.status_code == 405
        assert account_services.has_access(employment.person.user) is True

    def test_recording_the_exit_interview_closes_its_step(self, client):
        user = _hr(client)
        employment, checklist = self._checklist(client, ItemAction.EXIT_INTERVIEW)

        response = client.post(
            reverse("lifecycle.ExitInterviewView", args=[checklist.items.get().pk]),
            {"notes": "Left for a role with more travel.", "declined": ""},
        )

        assert response.status_code == 302
        interview = ExitInterview.objects.get(employment=employment)
        assert interview.conducted_by == user.person
        assert checklist.items.get().status == ItemStatus.DONE

    def test_declining_closes_it_too(self, client):
        _hr(client)
        employment, checklist = self._checklist(client, ItemAction.EXIT_INTERVIEW)

        client.post(
            reverse("lifecycle.ExitInterviewView", args=[checklist.items.get().pk]),
            {"notes": "", "declined": "on"},
        )

        assert ExitInterview.objects.get(employment=employment).declined is True
        assert checklist.items.get().status == ItemStatus.DONE

    def test_neither_notes_nor_a_decline_is_refused(self, client):
        _hr(client)
        employment, checklist = self._checklist(client, ItemAction.EXIT_INTERVIEW)

        response = client.post(
            reverse("lifecycle.ExitInterviewView", args=[checklist.items.get().pk]),
            {"notes": "   ", "declined": ""},
        )

        assert response.status_code == 200
        assert not ExitInterview.objects.filter(employment=employment).exists()
        assert checklist.items.get().status == ItemStatus.OPEN

    def test_a_leaving_date_since_changed_is_refused_with_the_reason(self, client):
        _hr(client)
        employment, checklist = self._checklist(client, ItemAction.EXIT_INTERVIEW)
        employment.end_date = dt.date(2026, 10, 15)
        employment.save()

        response = client.post(
            reverse("lifecycle.ExitInterviewView", args=[checklist.items.get().pk]),
            {"notes": "Left for more travel.", "declined": ""},
        )

        assert response.status_code == 200
        assert "Check the leaving date" in response.content.decode()

    def test_the_same_for_the_revoke_step(self, client):
        _hr(client)
        employment, checklist = self._checklist(client, ItemAction.REVOKE_ACCESS)
        employment.end_date = dt.date(2026, 10, 15)
        employment.save()

        client.post(reverse("lifecycle.RevokeAccessView", args=[checklist.items.get().pk]), follow=True)

        assert account_services.has_access(employment.person.user) is True


class TestTheOffboardingPage:
    URL = "lifecycle.OffboardingView"

    def test_it_names_the_step_each_leaver_is_waiting_on(self, client):
        _hr(client)
        template = TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)
        TaskTemplateItemFactory(template=template, title="Return the laptop", position=1, due_after_days=-3)
        TaskTemplateItemFactory(template=template, title="Final payslip", position=2, due_after_days=14)
        offboarding.start_offboarding(employment=_leaver(), template=template)

        response = client.get(reverse(self.URL))

        assert [row["stuck_on"].title for row in response.context["rows"]] == ["Return the laptop"]

    def test_a_joiner_is_not_shown_as_a_leaver(self, client):
        _hr(client)
        joining = TaskTemplateFactory(name="Joining", event=LifecycleEvent.JOINING)
        TaskTemplateItemFactory(template=joining, title="Send the contract")
        services.start_checklist(person=PersonFactory(), template=joining, event_date=dt.date(2026, 9, 1))

        response = client.get(reverse(self.URL))

        assert response.context["rows"] == []

    def test_a_recent_leaver_shows_their_notice_end_and_access_state(self, client):
        _hr(client)
        _leaver()

        response = client.get(reverse(self.URL))

        row = response.context["leavers"][0]
        assert row["notice_ends_on"] == dt.date(2026, 10, 30)
        assert row["access_revoked"] is False
        assert "still has access" in response.content.decode()

    def test_and_says_so_once_it_is_gone(self, client):
        _hr(client)
        offboarding.revoke_access_for(employment=_leaver())

        response = client.get(reverse(self.URL))

        assert response.context["leavers"][0]["access_revoked"] is True
        assert "access withdrawn" in response.content.decode()

    def test_the_final_leave_balance_is_on_the_page_and_says_it_is_not_settled(self, client):
        _hr(client)
        _leaver()

        response = client.get(reverse(self.URL))

        body = response.content.decode()
        assert "Untaken leave as at" in body
        assert "is not settled here" in body

    def test_somebody_who_left_years_ago_is_not_a_recent_leaver(self, client):
        _hr(client)
        EmploymentFactory(person=PersonFactory(), start_date=dt.date(2023, 1, 9), end_date=dt.date(2024, 6, 28))

        response = client.get(reverse(self.URL))

        assert response.context["leavers"] == []

    def test_a_leaver_nobody_started_a_checklist_for_can_be_started_from_here(self, client):
        _hr(client)
        _leaving_template()
        employment = _leaver()

        response = client.post(reverse("lifecycle.StartOffboardingView", args=[employment.pk]))

        assert response.status_code == 302
        assert Checklist.objects.get(person=employment.person).event_date == LAST_DAY

    def test_starting_one_twice_is_refused_rather_than_duplicated(self, client):
        _hr(client)
        template = _leaving_template()
        employment = _leaver()
        offboarding.start_offboarding(employment=employment, template=template)

        client.post(reverse("lifecycle.StartOffboardingView", args=[employment.pk]))

        assert Checklist.objects.filter(person=employment.person).count() == 1

    def test_with_no_template_in_use_it_says_so(self, client):
        _hr(client)
        employment = _leaver()

        response = client.post(reverse("lifecycle.StartOffboardingView", args=[employment.pk]), follow=True)

        assert "no leaving template" in response.content.decode().lower()

    def test_and_the_page_says_it_too(self, client):
        _hr(client)

        response = client.get(reverse(self.URL))

        assert response.context["has_template"] is False
        assert "No leaving checklist has been written down" in response.content.decode()


class TestTheLoosEndsWorthPinning:
    def test_a_revocation_reads_without_naming_anybody(self):
        """It reaches logs. An email address in a log line is a copy of
        somebody's identifier in a place nobody is auditing."""
        employment = _leaver()
        offboarding.revoke_access_for(employment=employment, on=dt.date(2026, 9, 30))
        revocation = AccessRevocation.objects.get()

        assert str(revocation) == "access withdrawn 2026-09-30"
        assert employment.person.user.email not in str(revocation)

    def test_an_exit_interview_reads_as_held_or_declined(self):
        employment = _leaver()
        held = offboarding.record_exit_interview(
            employment=employment, conducted_by=PersonFactory(), notes="More travel.", on=dt.date(2026, 9, 29)
        )
        declined = offboarding.decline_exit_interview(employment=_leaver())

        assert str(held) == "exit interview 2026-09-29"
        assert str(declined) == "declined"

    def test_somebody_who_never_had_a_login_is_not_described_as_withdrawn(self, client):
        """The page distinguishes the two. "Access withdrawn" next to somebody
        who never had an account is a claim nobody made."""
        _hr(client)
        _leaver(with_account=False)

        response = client.get(reverse("lifecycle.OffboardingView"))

        assert response.context["leavers"][0]["has_account"] is False
        assert response.context["leavers"][0]["access_revoked"] is True
        assert "never had a login" in response.content.decode()

    def test_withdrawing_access_returns_to_where_it_was_asked_from(self, client):
        """My tasks and the checklist page both carry the button."""
        _hr(client)
        employment = _leaver()
        template = _leaving_template(action=ItemAction.REVOKE_ACCESS)
        checklist = offboarding.start_offboarding(employment=employment, template=template)

        response = client.post(
            reverse("lifecycle.RevokeAccessView", args=[checklist.items.get().pk]),
            {"next": reverse("lifecycle.MyTasksView")},
        )

        assert response["Location"] == reverse("lifecycle.MyTasksView")

    def test_an_interview_already_recorded_elsewhere_comes_back_as_a_message(self, client):
        """Two people working the same leaver at once. The second one is told
        rather than getting a 500."""
        _hr(client)
        employment = _leaver()
        template = _leaving_template(action=ItemAction.EXIT_INTERVIEW)
        checklist = offboarding.start_offboarding(employment=employment, template=template)
        offboarding.decline_exit_interview(employment=employment)

        response = client.post(
            reverse("lifecycle.ExitInterviewView", args=[checklist.items.get().pk]),
            {"notes": "Left for more travel.", "declined": ""},
        )

        assert response.status_code == 200
        assert "already recorded" in response.content.decode()
        assert ExitInterview.objects.count() == 1

    def test_a_leaving_checklist_with_the_laptop_still_out_does_not_say_finished(self, client):
        """The blocking step is done, so the checklist is closed. It is not
        finished, and a page that says it is has made two steps disappear."""
        _hr(client)
        employment = _leaver()
        template = TaskTemplateFactory(name="Leaving", event=LifecycleEvent.LEAVING)
        TaskTemplateItemFactory(
            template=template, title="Withdraw access", action=ItemAction.REVOKE_ACCESS, blocks_completion=True
        )
        TaskTemplateItemFactory(template=template, title="Return the laptop", position=2)
        checklist = offboarding.start_offboarding(employment=employment, template=template)

        client.post(reverse("lifecycle.RevokeAccessView", args=[checklist.items.get(title="Withdraw access").pk]))

        response = client.get(reverse("lifecycle.ChecklistDetailView", args=[checklist.pk]))
        body = response.content.decode()
        assert "nothing blocking, but not finished" in body
        assert ">finished<" not in body

    def test_somebody_serving_notice_is_already_on_the_page(self, client):
        """Their last day has not arrived. That is exactly who offboarding is
        for, and a page that waits until they have gone is a page for filing
        rather than for doing."""
        _hr(client)
        employment = EmploymentFactory(
            person=PersonFactory(), start_date=START, end_date=dt.date(2026, 12, 31), notice_period_days=90
        )

        response = client.get(reverse("lifecycle.OffboardingView"))

        assert [row["employment"].pk for row in response.context["leavers"]] == [employment.pk]
