"""Asking for leave, and what happens to the balance.

Every date is a real 2026 date written down.
"""

import datetime as dt
from decimal import Decimal

from django.core import mail
from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.leave import approval, ledger, workflow
from peopleos.apps.leave.choices import LeaveRequestStatus, LedgerEntryKind
from peopleos.apps.leave.factories import LeaveTypeFactory, PublicHolidayFactory
from peopleos.apps.leave.models import ApprovalDelegation, LeaveLedgerEntry
from peopleos.apps.people.factories import AssignmentFactory, EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

JANUARY = dt.date(2026, 1, 1)
MONDAY = dt.date(2026, 6, 15)
FRIDAY = dt.date(2026, 6, 19)
DECEMBER = dt.date(2026, 12, 31)


@pytest.fixture(autouse=True)
def _an_empty_calendar():
    """The seeded 2026 calendar has holidays in it; these tests choose their own."""
    from peopleos.apps.leave.models import PublicHoliday

    PublicHoliday.objects.all().delete()


def _team(balance=Decimal("20.0")):
    """An employee with a manager, a balance, and somebody to approve."""
    manager = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
    person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
    EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
    AssignmentFactory(person=person, reports_to=manager)
    leave_type = LeaveTypeFactory(name="Annual leave", entitlement_days=Decimal("24.0"))
    if balance:
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=balance,
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )
    return person, manager, leave_type


class TestWhatARequestCosts:
    def test_it_is_the_working_days_between_the_dates(self):
        person, _manager, leave_type = _team()

        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert request.days == Decimal("5.0")

    def test_a_public_holiday_in_the_middle_is_not_charged_for(self):
        """Somebody asking Monday to Friday over a Wednesday holiday expects to
        be told it costs four before they submit, not after."""
        person, _manager, leave_type = _team()
        PublicHolidayFactory(date=dt.date(2026, 6, 17), name="A Wednesday holiday")

        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert request.days == Decimal("4.0")

    def test_leave_spanning_a_weekend_costs_only_the_weekdays(self):
        """Friday to Monday is four calendar days and two working ones. Charging
        four is the mistake that takes two days of somebody's year."""
        person, _manager, leave_type = _team()

        request = workflow.submit(
            person=person,
            leave_type=leave_type,
            start=dt.date(2026, 6, 19),
            end=dt.date(2026, 6, 22),
        )

        assert request.days == Decimal("2.0")

    def test_dates_that_are_all_weekend_are_refused(self):
        person, _manager, leave_type = _team()

        with pytest.raises(ValidationError, match="nothing to book"):
            workflow.submit(
                person=person,
                leave_type=leave_type,
                start=dt.date(2026, 6, 13),
                end=dt.date(2026, 6, 14),
            )

    def test_a_backwards_range_is_refused(self):
        person, _manager, leave_type = _team()

        with pytest.raises(ValidationError, match="cannot be before"):
            workflow.submit(person=person, leave_type=leave_type, start=FRIDAY, end=MONDAY)


class TestTheBalanceIsChecked:
    def test_more_days_than_they_have_is_refused_with_the_figure(self):
        """Being told "no" without being told the number is being told nothing
        they can act on."""
        person, _manager, leave_type = _team(balance=Decimal("2.0"))

        with pytest.raises(ValidationError) as caught:
            workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert "5" in caught.value.messages[0]
        assert "2" in caught.value.messages[0]

    def test_exactly_the_balance_is_allowed(self):
        person, _manager, leave_type = _team(balance=Decimal("5.0"))

        assert workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

    def test_approval_spends_the_days(self):
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        workflow.approve(request=request, decided_by=manager)

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("15.0")

    def test_two_approvals_cannot_overdraw_the_balance(self):
        """Each affordable on its own; both together are not. Reading the
        balance and then writing is the bug this exists to avoid."""
        person, manager, leave_type = _team(balance=Decimal("6.0"))
        first = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        second = workflow.submit(
            person=person,
            leave_type=leave_type,
            start=dt.date(2026, 7, 6),
            end=dt.date(2026, 7, 10),
        )

        workflow.approve(request=first, decided_by=manager)
        with pytest.raises(ValidationError, match="no longer enough"):
            workflow.approve(request=second, decided_by=manager)

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("1.0")


class TestWhoMayDecide:
    def test_the_line_manager_may(self):
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert approval.may_decide(manager.user, request) is True

    def test_the_person_themselves_may_not(self):
        """Not even if they are HR, and not even if they are somebody's
        delegate. The check is on the person, not the role."""
        person, _manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert approval.may_decide(person.user, request) is False

    def test_a_stranger_may_not(self):
        person, _manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        stranger = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))

        assert approval.may_decide(stranger.user, request) is False

    def test_hr_may_unstick_anything(self):
        """Not a normal route. It is there because the alternative is a request
        nothing will ever pick up."""
        person, _manager, leave_type = _team()
        hr = PersonFactory(user=UserFactory(role=roles.HR))
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert approval.may_decide(hr.user, request) is True

    def test_somebody_split_across_two_entities_can_be_approved_by_either(self):
        """ADR-0011, and the case the whole register is built around. Requiring
        both would turn one person's holiday into a quorum."""
        first = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        second = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
        AssignmentFactory(person=person, reports_to=first, allocation_percentage=60)
        AssignmentFactory(person=person, reports_to=second, allocation_percentage=40)
        leave_type = LeaveTypeFactory(name="Annual leave")
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("20.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )

        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert approval.may_decide(first.user, request) is True
        assert approval.may_decide(second.user, request) is True

    def test_a_delegate_may_while_the_delegation_is_in_force(self):
        """The commonest reason a request sits for a week is that the person who
        should answer it is themselves away."""
        person, manager, leave_type = _team()
        stand_in = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        ApprovalDelegation.objects.create(
            approver=manager,
            delegate=stand_in,
            start_date=dt.date(2026, 1, 1),
            end_date=dt.date(2026, 12, 31),
        )

        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert approval.may_decide(stand_in.user, request) is True

    def test_a_delegation_that_has_expired_confers_nothing(self):
        person, manager, leave_type = _team()
        stand_in = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        ApprovalDelegation.objects.create(
            approver=manager,
            delegate=stand_in,
            start_date=dt.date(2025, 1, 1),
            end_date=dt.date(2025, 12, 31),
        )

        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert approval.may_decide(stand_in.user, request) is False

    def test_somebody_with_nobody_above_them_cannot_submit(self):
        """Told to speak to HR rather than left with a request nothing will
        ever pick up."""
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
        AssignmentFactory(person=person, reports_to=None)
        leave_type = LeaveTypeFactory(name="Annual leave")
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("20.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )

        with pytest.raises(ValidationError, match="nobody recorded who can approve"):
            workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

    def test_the_approvers_are_fixed_at_submission(self):
        """A manager who moves on afterwards should not lose the ability to
        finish deciding what they were asked, and a new one should not silently
        inherit it."""
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        person.assignments.current().update(reports_to=PersonFactory(user=UserFactory()))

        assert approval.may_decide(manager.user, request) is True


class TestRefusing:
    def test_a_refusal_without_a_reason_is_refused(self):
        """The thing employees complain about most in every HR system ever
        built, so it is not possible here."""
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        with pytest.raises(ValidationError, match="Say why"):
            workflow.refuse(request=request, decided_by=manager, reason="   ")

    def test_a_refusal_keeps_the_reason_and_spends_nothing(self):
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        workflow.refuse(request=request, decided_by=manager, reason="We need cover that week.")

        request.refresh_from_db()
        assert request.status == LeaveRequestStatus.REFUSED
        assert request.decision_reason == "We need cover that week."
        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("20.0")

    def test_a_refused_request_cannot_then_be_approved(self):
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        workflow.refuse(request=request, decided_by=manager, reason="No.")

        with pytest.raises(ValidationError, match="cannot become"):
            workflow.approve(request=request, decided_by=manager)


class TestCancelling:
    def test_cancelling_before_it_starts_gives_the_days_back(self):
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        workflow.approve(request=request, decided_by=manager)
        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("15.0")

        workflow.cancel(request=request, cancelled_by=person, on=dt.date(2026, 6, 1))

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("20.0")

    def test_cancelling_leave_already_taken_does_not(self):
        """A different act from cancelling next month's holiday. Calling both
        "cancel" without the distinction is how a balance quietly grows."""
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        workflow.approve(request=request, decided_by=manager)

        workflow.cancel(request=request, cancelled_by=person, on=dt.date(2026, 7, 1))

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("15.0")

    def test_cancelling_something_never_approved_moves_no_days(self):
        person, _manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        workflow.cancel(request=request, cancelled_by=person, on=dt.date(2026, 6, 1))

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("20.0")
        assert LeaveLedgerEntry.objects.filter(kind=LedgerEntryKind.RETURNED).count() == 0

    def test_it_cannot_be_cancelled_twice(self):
        person, _manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        workflow.cancel(request=request, cancelled_by=person, on=dt.date(2026, 6, 1))

        with pytest.raises(ValidationError, match="cannot become"):
            workflow.cancel(request=request, cancelled_by=person, on=dt.date(2026, 6, 1))


class TestCertificates:
    def test_a_type_that_needs_one_refuses_a_request_without_it(self):
        person, _manager, _annual = _team()
        sick = LeaveTypeFactory(
            name="Sick leave", requires_certificate=True, certificate_required_after_days=Decimal("2.0")
        )
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=sick,
            days=Decimal("10.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )

        with pytest.raises(ValidationError, match="needs a certificate"):
            workflow.submit(person=person, leave_type=sick, start=MONDAY, end=FRIDAY)

    def test_a_short_absence_under_the_threshold_needs_nothing(self):
        person, _manager, _annual = _team()
        sick = LeaveTypeFactory(
            name="Sick leave", requires_certificate=True, certificate_required_after_days=Decimal("2.0")
        )
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=sick,
            days=Decimal("10.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )

        assert workflow.submit(person=person, leave_type=sick, start=MONDAY, end=dt.date(2026, 6, 16))


class TestEverybodyIsTold:
    def test_the_approvers_hear_about_a_submission(self):
        person, manager, leave_type = _team()
        mail.outbox.clear()

        workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert manager.user.email in mail.outbox[0].to

    def test_the_employee_hears_about_a_decision(self):
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        mail.outbox.clear()

        workflow.approve(request=request, decided_by=manager)

        assert mail.outbox[0].to == [person.user.email]
        assert "approved" in mail.outbox[0].body

    def test_a_mail_failure_does_not_undo_the_decision(self, monkeypatch):
        """The decision is made and recorded by this point. A mail server being
        unreachable is worth shouting about and nothing more."""
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        def explode(*args, **kwargs):
            raise OSError("the mail server is not answering")

        monkeypatch.setattr(workflow, "send_mail", explode)
        workflow.approve(request=request, decided_by=manager)

        request.refresh_from_db()
        assert request.status == LeaveRequestStatus.APPROVED
        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("15.0")


class TestTheRecordOfWhatHappened:
    def test_every_decision_records_who_and_when(self):
        person, manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        workflow.approve(request=request, decided_by=manager)

        request.refresh_from_db()
        assert request.decided_by == manager
        assert request.decided_at is not None
        assert request.submitted_at is not None

    def test_a_request_cannot_be_deleted(self):
        person, _manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert request.can_be_deleted() is False

    def test_it_reads_without_naming_anybody(self):
        """It reaches logs, and "sick leave for Ada" in a log line says more
        about somebody than it should."""
        person, _manager, leave_type = _team()
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert str(request) == "5 days from 2026-06-15"
        assert person.display_name not in str(request)


class TestThingsThatTurnedOutToMatter:
    def test_somebody_who_is_both_your_manager_and_in_hr_appears_once(self):
        """Small, and it would have sent them two emails about one request."""
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        manager = PersonFactory(user=UserFactory(role=roles.HR))
        EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
        AssignmentFactory(person=person, reports_to=manager)

        approvers = approval.approvers_for(person, on=MONDAY)

        assert [a.pk for a in approvers].count(manager.pk) == 1

    def test_nobody_is_emailed_when_nobody_has_an_address(self):
        """A person can exist on the register without a login. Sending to an
        empty list is an error worth not raising."""
        person = PersonFactory(user=None)
        manager = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
        AssignmentFactory(person=person, reports_to=manager)
        leave_type = LeaveTypeFactory(name="Annual leave")
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("20.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        mail.outbox.clear()

        workflow.approve(request=request, decided_by=manager)

        assert mail.outbox == []
        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("15.0")

    def test_a_delegation_reads_as_the_period_it_covers(self):
        """It appears in the admin. The two names are already the columns."""
        delegation = ApprovalDelegation.objects.create(
            approver=PersonFactory(),
            delegate=PersonFactory(),
            start_date=dt.date(2026, 6, 1),
            end_date=dt.date(2026, 6, 30),
        )

        assert str(delegation) == "2026-06-01 to 2026-06-30"
