"""Half-days, carry-over, lapsing, and leaving.

The edges, and edges are where the complaints come from. Every one of these is
somebody's actual week off. All dates are real 2026 and 2027 dates written down.
"""

import datetime as dt
from decimal import Decimal

from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.leave import ledger, workflow
from peopleos.apps.leave.choices import HalfDay, LedgerEntryKind
from peopleos.apps.leave.factories import LeaveTypeFactory, PublicHolidayFactory
from peopleos.apps.leave.models import LeaveLedgerEntry
from peopleos.apps.people.factories import AssignmentFactory, EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

JANUARY = dt.date(2026, 1, 1)
MONDAY = dt.date(2026, 6, 15)
WEDNESDAY = dt.date(2026, 6, 17)
FRIDAY = dt.date(2026, 6, 19)
SATURDAY = dt.date(2026, 6, 20)
DECEMBER = dt.date(2026, 12, 31)


@pytest.fixture(autouse=True)
def _an_empty_calendar():
    from peopleos.apps.leave.models import PublicHoliday

    PublicHoliday.objects.all().delete()


def _team(balance="20.0", **type_kwargs):
    manager = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
    person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
    EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
    AssignmentFactory(person=person, reports_to=manager)
    type_kwargs.setdefault("name", "Annual leave")
    leave_type = LeaveTypeFactory(**type_kwargs)
    if balance:
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal(balance),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )
    return person, manager, leave_type


class TestHalfDays:
    def test_a_single_morning_costs_half_a_day(self):
        """How a colleague takes a morning for a clinic appointment without
        spending a day. A system that cannot do it gets worked around with
        unrecorded absence, which is worse than not having the system."""
        person, _manager, leave_type = _team()

        request = workflow.submit(
            person=person,
            leave_type=leave_type,
            start=WEDNESDAY,
            end=WEDNESDAY,
            half_day_start=HalfDay.MORNING,
        )

        assert request.days == Decimal("0.5")

    def test_a_week_starting_at_lunchtime_costs_four_and_a_half(self):
        person, _manager, leave_type = _team()

        request = workflow.submit(
            person=person,
            leave_type=leave_type,
            start=MONDAY,
            end=FRIDAY,
            half_day_start=HalfDay.AFTERNOON,
        )

        assert request.days == Decimal("4.5")

    def test_half_days_at_both_ends_take_a_whole_day_off_the_total(self):
        person, _manager, leave_type = _team()

        request = workflow.submit(
            person=person,
            leave_type=leave_type,
            start=MONDAY,
            end=FRIDAY,
            half_day_start=HalfDay.AFTERNOON,
            half_day_end=HalfDay.MORNING,
        )

        assert request.days == Decimal("4.0")

    def test_a_half_day_on_a_weekend_costs_nothing_rather_than_minus_a_half(self):
        """Asking for the morning of a Saturday is a mistake somebody will make,
        and it must not credit them half a day.

        Friday the 19th to Saturday the 20th is one working day. Marking the
        Saturday as a half must leave it at one, not take it to a half.
        """
        person, _manager, leave_type = _team()

        request = workflow.submit(
            person=person,
            leave_type=leave_type,
            start=FRIDAY,
            end=SATURDAY,
            half_day_end=HalfDay.MORNING,
        )

        assert request.days == Decimal("1.0")

    def test_a_type_that_forbids_half_days_refuses_one(self):
        person, _manager, leave_type = _team(allows_half_days=False)

        with pytest.raises(ValidationError, match="cannot be taken in half days"):
            workflow.submit(
                person=person,
                leave_type=leave_type,
                start=WEDNESDAY,
                end=WEDNESDAY,
                half_day_start=HalfDay.MORNING,
            )

    def test_the_balance_moves_by_the_half(self):
        person, manager, leave_type = _team()
        request = workflow.submit(
            person=person,
            leave_type=leave_type,
            start=WEDNESDAY,
            end=WEDNESDAY,
            half_day_start=HalfDay.MORNING,
        )

        workflow.approve(request=request, decided_by=manager)

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("19.5")


class TestLeaveAcrossAWeekendOrAHoliday:
    def test_friday_to_monday_costs_two(self):
        person, _manager, leave_type = _team()

        request = workflow.submit(person=person, leave_type=leave_type, start=FRIDAY, end=dt.date(2026, 6, 22))

        assert request.days == Decimal("2.0")

    def test_a_week_over_a_holiday_costs_four_and_says_so_before_submission(self):
        """The number is on the request the moment it is created, not worked out
        afterwards - which is what "says so before, not after" means."""
        person, _manager, leave_type = _team()
        PublicHolidayFactory(date=WEDNESDAY, name="A Wednesday holiday")

        quoted = workflow.cost_of(person, leave_type, MONDAY, FRIDAY)
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert quoted == Decimal("4.0")
        assert request.days == quoted

    def test_a_holiday_and_a_weekend_together(self):
        """Friday holiday, then the weekend, then Monday. Friday to Monday costs
        one, not four."""
        person, _manager, leave_type = _team()
        PublicHolidayFactory(date=FRIDAY, name="A Friday holiday")

        request = workflow.submit(person=person, leave_type=leave_type, start=FRIDAY, end=dt.date(2026, 6, 22))

        assert request.days == Decimal("1.0")


class TestCarryOver:
    def test_it_closes_the_year_and_reopens_with_what_is_carried(self):
        """Two entries, so the ledger reads as a year-end roll rather than as a
        number that mysteriously changed overnight."""
        person, _manager, leave_type = _team(balance="8.0")

        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("0.0")
        assert ledger.balance_for(person, leave_type, on=dt.date(2027, 1, 1)) == Decimal("5.0")

    def test_the_closing_entry_says_how_much_was_unused(self):
        person, _manager, leave_type = _team(balance="8.0")

        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))
        closing = LeaveLedgerEntry.objects.get(person=person, effective_date=DECEMBER)

        assert closing.days == Decimal("-8.0")
        assert "8.0 days unused" in closing.reason

    def test_with_no_limit_everything_carries(self):
        person, _manager, leave_type = _team(balance="8.0")

        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=None)

        assert ledger.balance_for(person, leave_type, on=dt.date(2027, 1, 1)) == Decimal("8.0")

    def test_running_it_twice_changes_nothing(self):
        person, _manager, leave_type = _team(balance="8.0")
        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))

        run = ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))

        assert run.posted == 0
        assert ledger.balance_for(person, leave_type, on=dt.date(2027, 1, 1)) == Decimal("5.0")

    def test_somebody_with_nothing_left_carries_nothing(self):
        person, _manager, leave_type = _team(balance=None)

        run = ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31))

        assert run.posted == 0
        assert LeaveLedgerEntry.objects.filter(person=person).count() == 0

    def test_the_carried_entry_carries_its_lapse_date(self):
        person, _manager, _type = _team(balance="8.0")

        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))
        carried = LeaveLedgerEntry.objects.get(person=person, effective_date=dt.date(2027, 1, 1))

        assert carried.expires_on == dt.date(2027, 3, 31)
        assert "lapses 31 Mar 2027" in carried.reason

    def test_a_policy_of_carrying_nothing_still_closes_the_year(self):
        """Use it or lose it is a real policy. The closing entry is what makes
        it visible - a balance that silently went to zero over new year is the
        version people find out about in February."""
        person, _manager, leave_type = _team(balance="8.0")

        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("0.0"))

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("0.0")
        assert ledger.balance_for(person, leave_type, on=dt.date(2027, 1, 1)) == Decimal("0.0")
        closing = LeaveLedgerEntry.objects.get(person=person, effective_date=DECEMBER)
        assert "8.0 days unused" in closing.reason


class TestLapsing:
    def _carried(self, balance="8.0", limit="5.0"):
        person, _manager, leave_type = _team(balance=balance)
        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal(limit))
        return person, leave_type

    def test_days_not_used_by_the_date_are_taken_away(self):
        person, leave_type = self._carried()

        ledger.lapse_expired(on=dt.date(2027, 4, 1))

        assert ledger.balance_for(person, leave_type, on=dt.date(2027, 12, 31)) == Decimal("0.0")

    def test_nothing_lapses_before_the_date(self):
        person, leave_type = self._carried()

        run = ledger.lapse_expired(on=dt.date(2027, 3, 30))

        assert run.posted == 0
        assert ledger.balance_for(person, leave_type, on=dt.date(2027, 3, 31)) == Decimal("5.0")

    def test_days_already_spent_are_not_taken_twice(self):
        """Somebody who carried five and has since spent three loses two, not
        five. Charging the carried days again would be taking days twice."""
        person, leave_type = self._carried()
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("-3.0"),
            kind=LedgerEntryKind.TAKEN,
            effective_date=dt.date(2027, 2, 1),
        )

        ledger.lapse_expired(on=dt.date(2027, 4, 1))

        assert ledger.balance_for(person, leave_type, on=dt.date(2027, 12, 31)) == Decimal("0.0")
        assert LeaveLedgerEntry.objects.get(kind=LedgerEntryKind.LAPSED).days == Decimal("-2.0")

    def test_running_it_twice_lapses_once(self):
        person, leave_type = self._carried()
        ledger.lapse_expired(on=dt.date(2027, 4, 1))

        run = ledger.lapse_expired(on=dt.date(2027, 4, 2))

        assert run.posted == 0
        assert LeaveLedgerEntry.objects.filter(kind=LedgerEntryKind.LAPSED).count() == 1

    def test_nothing_lapses_when_the_carried_days_were_all_spent(self):
        """Somebody who carried five and spent all five loses nothing more.
        Posting a zero entry would be noise in an account people read."""
        person, leave_type = self._carried()
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("-5.0"),
            kind=LedgerEntryKind.TAKEN,
            effective_date=dt.date(2027, 2, 1),
        )

        run = ledger.lapse_expired(on=dt.date(2027, 4, 1))

        assert run.posted == 0
        assert LeaveLedgerEntry.objects.filter(kind=LedgerEntryKind.LAPSED).count() == 0

    def test_a_carry_over_that_loses_a_race_is_not_an_error(self):
        """Two schedulers overlapping. The constraint has already done its job
        and the second run has nothing to add."""
        person, _manager, leave_type = _team(balance="8.0")
        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))
        # Put the closing balance back so the second run gets past its own guard
        # and reaches the write, which is what a concurrent run would do.
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("8.0"),
            kind=LedgerEntryKind.CORRECTION,
            effective_date=dt.date(2026, 12, 30),
            reason="race",
        )

        run = ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))

        assert run.posted == 0
        assert run.already_posted == 1


class TestWarningBeforeTheyLapse:
    def test_carried_days_about_to_go_are_findable(self):
        """What lets the Stage 3 alert engine say so in advance. Days that
        quietly lapse are the single most resented thing in a leave system."""
        person, _manager, _type = _team(balance="8.0")
        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))

        found = ledger.carried_days_expiring(on=dt.date(2027, 3, 15), within_days=30)

        assert len(found) == 1
        assert found[0].person == person

    def test_nothing_is_returned_when_the_date_is_far_off(self):
        _person, _manager, _type = _team(balance="8.0")
        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))

        assert ledger.carried_days_expiring(on=dt.date(2027, 1, 1), within_days=30) == []


class TestLeaving:
    def test_a_leaver_stops_accruing_at_their_last_month(self):
        """Their final balance has to be right on their last working day - it is
        what a final payment is calculated from."""
        person = PersonFactory()
        EmploymentFactory(person=person, start_date=JANUARY, end_date=dt.date(2026, 6, 30))
        leave_type = LeaveTypeFactory(name="Annual leave", entitlement_days=Decimal("24.0"))

        ledger.accrue(today=DECEMBER)

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("12.0")

    def test_the_months_after_they_left_are_not_accrued(self):
        person = PersonFactory()
        EmploymentFactory(person=person, start_date=JANUARY, end_date=dt.date(2026, 6, 30))
        LeaveTypeFactory(name="Annual leave", entitlement_days=Decimal("24.0"))

        ledger.accrue(today=DECEMBER)
        periods = sorted(LeaveLedgerEntry.objects.filter(person=person).values_list("period", flat=True))

        assert periods[-1] == dt.date(2026, 6, 1)


class TestTheLapseDateIsShownBesideTheBalance:
    def test_it_is_findable_for_a_person(self):
        """The number on its own does not say that five of it goes in March."""
        from peopleos.apps.leave import balances

        person, _manager, leave_type = _team(balance="8.0")
        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))

        found = balances.carried_expiry_for(person, on=dt.date(2027, 1, 15))

        assert found[leave_type.pk] == dt.date(2027, 3, 31)

    def test_nothing_is_shown_once_the_date_has_gone(self):
        from peopleos.apps.leave import balances

        person, _manager, _type = _team(balance="8.0")
        ledger.carry_over(year=2026, expires_on=dt.date(2027, 3, 31), limit=Decimal("5.0"))

        assert balances.carried_expiry_for(person, on=dt.date(2027, 4, 1)) == {}
