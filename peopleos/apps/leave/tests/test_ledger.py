"""Balances, accrual and pro-rata.

Every date is a real 2026 date written down. A test built on ``date.today()``
passes the day it is written and fails later, in CI, with nobody having touched
the code.
"""

import datetime as dt
from decimal import Decimal

import pytest

from peopleos.apps.leave import ledger
from peopleos.apps.leave.choices import AccrualMethod, LedgerEntryKind, ProrationRounding
from peopleos.apps.leave.factories import LeaveTypeFactory
from peopleos.apps.leave.models import LeaveLedgerEntry
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

JANUARY = dt.date(2026, 1, 1)
MARCH = dt.date(2026, 3, 31)
SEPTEMBER = dt.date(2026, 9, 1)
DECEMBER = dt.date(2026, 12, 31)


def _employed(start=JANUARY, end=None):
    person = PersonFactory()
    EmploymentFactory(person=person, start_date=start, end_date=end)
    return person


def _annual(**kwargs):
    kwargs.setdefault("name", "Annual leave")
    kwargs.setdefault("entitlement_days", Decimal("24.0"))
    kwargs.setdefault("accrual_method", AccrualMethod.MONTHLY)
    kwargs.setdefault("proration_rounding", ProrationRounding.NEAREST)
    return LeaveTypeFactory(**kwargs)


class TestABalanceIsAlwaysASum:
    def test_somebody_with_no_entries_has_nothing(self):
        assert ledger.balance_for(PersonFactory(), _annual()) == Decimal("0.0")

    def test_it_is_the_sum_of_the_entries(self):
        person, leave_type = PersonFactory(), _annual()
        for days in (Decimal("10.0"), Decimal("-2.5"), Decimal("0.5")):
            LeaveLedgerEntry.objects.create(
                person=person,
                leave_type=leave_type,
                days=days,
                kind=LedgerEntryKind.CORRECTION,
                effective_date=JANUARY,
                reason="x",
            )

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("8.0")

    def test_an_entry_dated_later_does_not_count_yet(self):
        """A balance is asked for on a date. December's accrual is not March's
        balance, and showing it would be telling somebody they can book leave
        they have not earned."""
        person, leave_type = PersonFactory(), _annual()
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("5.0"),
            kind=LedgerEntryKind.ACCRUAL,
            effective_date=dt.date(2026, 6, 1),
            period=dt.date(2026, 6, 1),
        )

        assert ledger.balance_for(person, leave_type, on=MARCH) == Decimal("0.0")
        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("5.0")

    def test_balances_are_correct_to_the_half_day(self):
        person, leave_type = PersonFactory(), _annual()
        for days in (Decimal("0.5"), Decimal("0.5"), Decimal("0.5")):
            LeaveLedgerEntry.objects.create(
                person=person,
                leave_type=leave_type,
                days=days,
                kind=LedgerEntryKind.CORRECTION,
                effective_date=JANUARY,
                reason="x",
            )

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("1.5")

    def test_another_persons_entries_are_not_in_it(self):
        leave_type = _annual()
        mine, theirs = PersonFactory(), PersonFactory()
        LeaveLedgerEntry.objects.create(
            person=theirs,
            leave_type=leave_type,
            days=Decimal("20.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )

        assert ledger.balance_for(mine, leave_type, on=DECEMBER) == Decimal("0.0")


class TestAccrualIsIdempotent:
    def test_running_it_twice_posts_one_set(self):
        person = _employed()
        _annual()

        ledger.accrue(today=MARCH)
        second = ledger.accrue(today=MARCH)

        assert second.posted == 0
        assert LeaveLedgerEntry.objects.filter(person=person, kind=LedgerEntryKind.ACCRUAL).count() == 3

    def test_running_it_every_hour_for_a_month_posts_one_set(self):
        """What the scheduler will actually do."""
        person = _employed()
        _annual()

        for day in range(1, 29):
            for _hour in range(3):
                ledger.accrue(today=dt.date(2026, 3, day))

        assert LeaveLedgerEntry.objects.filter(person=person).count() == 3

    def test_a_month_that_was_missed_is_still_posted(self):
        """Nothing ran until March. January and February are owed, and posting
        them late is right where posting them never is not."""
        person = _employed()
        _annual()

        run = ledger.accrue(today=MARCH)

        periods = set(LeaveLedgerEntry.objects.filter(person=person).values_list("period", flat=True))
        assert periods == {dt.date(2026, 1, 1), dt.date(2026, 2, 1), dt.date(2026, 3, 1)}
        assert run.posted == 3

    def test_the_database_refuses_a_second_entry_for_the_same_month(self):
        """Not a convention in the code that a later change can route around.
        A double-posted accrual is a balance nobody trusts again, and nobody can
        tell afterwards which half was real."""
        from django.db import IntegrityError, transaction

        person = _employed()
        leave_type = _annual()
        ledger.accrue(today=JANUARY)
        existing = LeaveLedgerEntry.objects.get(person=person)

        with pytest.raises(IntegrityError), transaction.atomic():
            LeaveLedgerEntry.objects.create(
                person=person,
                leave_type=leave_type,
                days=Decimal("2.0"),
                kind=LedgerEntryKind.ACCRUAL,
                effective_date=JANUARY,
                period=existing.period,
            )

    def test_a_dry_run_writes_nothing(self):
        _employed()
        _annual()

        run = ledger.accrue(today=MARCH, dry_run=True)

        assert run.posted == 3
        assert LeaveLedgerEntry.objects.count() == 0


class TestWhatAccruesAndWhatDoesNot:
    def test_a_type_that_does_not_accrue_produces_no_entries_at_all(self):
        _employed()
        LeaveTypeFactory(name="Compassionate leave", accrues=False, entitlement_days=Decimal("5.0"))

        run = ledger.accrue(today=MARCH)

        assert run.posted == 0
        assert LeaveLedgerEntry.objects.count() == 0

    def test_a_retired_type_stops_accruing(self):
        _employed()
        _annual(is_active=False)

        assert ledger.accrue(today=MARCH).posted == 0

    def test_a_type_limited_to_other_contract_types_is_skipped(self):
        from peopleos.apps.people.choices import ContractType

        person = PersonFactory()
        EmploymentFactory(person=person, start_date=JANUARY, contract_type=ContractType.FULL_TIME)
        _annual(applies_to=[ContractType.NYSC])

        assert ledger.accrue(today=MARCH).posted == 0

    def test_somebody_who_has_not_started_accrues_nothing(self):
        PersonFactory()
        EmploymentFactory(person=PersonFactory(), start_date=dt.date(2026, 11, 1))
        _annual()

        assert ledger.accrue(today=MARCH).posted == 0


class TestProRata:
    def test_a_full_year_is_the_whole_entitlement(self):
        person = _employed()
        leave_type = _annual(accrual_method=AccrualMethod.ANNUAL_UPFRONT)

        ledger.accrue(today=JANUARY)

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("24.0")

    def test_somebody_who_joined_in_september_gets_four_twelfths(self):
        """September to December is four months of twelve. Four twelfths of
        twenty-four is eight."""
        person = _employed(start=SEPTEMBER)
        leave_type = _annual(accrual_method=AccrualMethod.ANNUAL_UPFRONT)

        ledger.accrue(today=dt.date(2026, 9, 15))

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("8.0")

    def test_the_upfront_posting_is_dated_when_they_arrived(self):
        """Not January. A September joiner's entitlement appearing in January
        would say they had it before they were employed."""
        person = _employed(start=SEPTEMBER)
        leave_type = _annual(accrual_method=AccrualMethod.ANNUAL_UPFRONT)

        ledger.accrue(today=dt.date(2026, 9, 15))
        entry = LeaveLedgerEntry.objects.get(person=person)

        assert entry.effective_date == SEPTEMBER
        assert ledger.balance_for(person, leave_type, on=dt.date(2026, 8, 31)) == Decimal("0.0")

    @pytest.mark.parametrize(
        "rounding,expected",
        [
            (ProrationRounding.DOWN, Decimal("8.0")),
            (ProrationRounding.NEAREST, Decimal("8.5")),
            (ProrationRounding.UP, Decimal("8.5")),
        ],
    )
    def test_the_fraction_goes_where_the_policy_says(self, rounding, expected):
        """Five months of twenty days is 8.33. Which of 8, 8.5 or 9 that becomes
        is a policy nobody had written down, so the type has to say."""
        person = _employed(start=dt.date(2026, 8, 1))
        leave_type = _annual(
            entitlement_days=Decimal("20.0"),
            accrual_method=AccrualMethod.ANNUAL_UPFRONT,
            proration_rounding=rounding,
        )

        ledger.accrue(today=dt.date(2026, 8, 15))

        assert ledger.balance_for(person, leave_type, on=DECEMBER) == expected

    def test_a_type_with_no_rounding_rule_refuses_to_guess(self):
        """It has no default on purpose. Guessing would be choosing somebody's
        policy for them, and it would look right in the admin for ever."""
        leave_type = LeaveTypeFactory.build(proration_rounding="")

        with pytest.raises(ValueError, match="not a rounding rule"):
            ledger.to_half_day(Decimal("8.33"), leave_type.proration_rounding)


class TestCorrections:
    def test_a_correction_is_another_entry_and_leaves_the_mistake_alone(self):
        """The point of a ledger. Somebody asking why their balance changed gets
        both the error and the correction, not a number that was quietly
        different yesterday."""
        person, leave_type = PersonFactory(), _annual()
        mistake = LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("-2.0"),
            kind=LedgerEntryKind.CORRECTION,
            effective_date=JANUARY,
            reason="taken in error",
        )

        ledger.correct(
            person=person,
            leave_type=leave_type,
            days=Decimal("2.0"),
            reason="put back - the request was cancelled",
            on=dt.date(2026, 2, 1),
        )

        assert LeaveLedgerEntry.objects.filter(person=person).count() == 2
        assert LeaveLedgerEntry.objects.filter(pk=mistake.pk).exists()
        assert ledger.balance_for(person, leave_type, on=DECEMBER) == Decimal("0.0")

    def test_a_correction_without_a_reason_is_refused(self):
        """A balance nobody can explain is a balance nobody can defend."""
        with pytest.raises(ValueError, match="without a reason"):
            ledger.correct(person=PersonFactory(), leave_type=_annual(), days=Decimal("1.0"), reason="")

    def test_an_entry_cannot_be_deleted(self):
        assert (
            LeaveLedgerEntry.objects.create(
                person=PersonFactory(),
                leave_type=_annual(),
                days=Decimal("1.0"),
                kind=LedgerEntryKind.CORRECTION,
                effective_date=JANUARY,
            ).can_be_deleted()
            is False
        )

    @pytest.mark.parametrize("field,value", [("days", Decimal("99.0")), ("effective_date", DECEMBER)])
    def test_an_entry_cannot_be_edited_after_it_is_written(self, field, value):
        """Editing one rewrites a balance and leaves nothing to say it happened.

        Reloaded with a fresh fetch rather than refresh_from_db: the snapshot
        the check compares against is taken in `from_db`, and that is the shape
        every other immutability test in this codebase uses.
        """
        from peopleos.lib.models import ImmutableFieldError

        entry = LeaveLedgerEntry.objects.create(
            person=PersonFactory(),
            leave_type=_annual(),
            days=Decimal("1.0"),
            kind=LedgerEntryKind.CORRECTION,
            effective_date=JANUARY,
        )
        reloaded = LeaveLedgerEntry.objects.get(pk=entry.pk)
        setattr(reloaded, field, value)

        with pytest.raises(ImmutableFieldError, match=field):
            reloaded.save()


class TestTheAccountOfHowABalanceCameAbout:
    def test_the_entries_come_back_in_the_order_they_took_effect(self):
        """ "You have 14.5 days" invites an argument. "You have 14.5 days, and
        here is every day added and taken since January" ends one."""
        person = _employed()
        _annual()
        ledger.accrue(today=MARCH)

        dates = [e.effective_date for e in ledger.entries_for(person, _annual(), on=DECEMBER)]

        assert dates == sorted(dates)
        assert len(dates) == 3


class TestPeopleWhoWereNotThere:
    def test_somebody_whose_employment_ended_before_the_year_accrues_nothing(self):
        person = _employed(start=dt.date(2024, 1, 1), end=dt.date(2025, 6, 30))
        _annual()

        assert ledger.accrue(today=MARCH).posted == 0
        assert ledger.months_entitled_in(2026, person.employments.first()) == []

    def test_somebody_who_left_in_june_stops_in_june(self):
        """Both ends matter. This is how a leaver's final balance comes out
        right, and it is the half of the rule that is easy to forget."""
        person = _employed(end=dt.date(2026, 6, 30))
        _annual()

        months = ledger.months_entitled_in(2026, person.employments.first())

        assert len(months) == 6
        assert months[-1] == dt.date(2026, 6, 1)

    def test_somebody_who_starts_later_this_year_is_owed_nothing_yet(self):
        person = _employed(start=dt.date(2026, 11, 1))
        leave_type = _annual()

        assert ledger._owed(leave_type, person.employments.first(), MARCH) == []


class TestTwoRunsAtOnce:
    def test_a_posting_that_loses_the_race_is_not_an_error(self):
        """Two schedulers overlapping is not worth failing on. The constraint
        has already done its job and the second run has nothing to add."""
        person = _employed()
        leave_type = _annual()
        ledger.accrue(today=JANUARY)
        assert LeaveLedgerEntry.objects.count() == 1

        ledger._post(person, leave_type, JANUARY, Decimal("2.0"))

        assert LeaveLedgerEntry.objects.count() == 1


class TestWhatAnEntryReadsAs:
    def test_it_names_the_movement_and_not_the_person(self):
        """It reaches logs and the admin, and a leave type beside a name says
        more about somebody than a log line should."""
        entry = LeaveLedgerEntry.objects.create(
            person=PersonFactory(legal_name="Ada Example"),
            leave_type=_annual(),
            days=Decimal("2.0"),
            kind=LedgerEntryKind.ACCRUAL,
            effective_date=JANUARY,
        )

        assert str(entry) == "accrued +2.0 on 2026-01-01"
        assert "Ada Example" not in str(entry)
