"""Effective dating.

The convention under test: ``effective_to`` is INCLUSIVE. A record ending 31 March
applies on 31 March and not on 1 April.
"""

import datetime as dt
from decimal import Decimal

import pytest

from peopleos.lib.tests.support.models import DatedRate

pytestmark = pytest.mark.django_db

JAN = dt.date(2026, 1, 1)
MAR_31 = dt.date(2026, 3, 31)
APR = dt.date(2026, 4, 1)
JUN_30 = dt.date(2026, 6, 30)
AUG = dt.date(2026, 8, 1)


@pytest.fixture
def closed_then_current():
    """One closed period (Jan-Mar), a gap (Apr-Jun), then a current period from Aug."""
    first = DatedRate.objects.create(amount=Decimal("100.00"), effective_from=JAN, effective_to=MAR_31)
    second = DatedRate.objects.create(amount=Decimal("200.00"), effective_from=AUG)
    return first, second


class TestCurrent:
    def test_current_returns_only_open_records(self, closed_then_current):
        _, second = closed_then_current
        assert list(DatedRate.objects.current()) == [second]

    def test_is_current_reflects_the_end_date(self, closed_then_current):
        first, second = closed_then_current
        assert first.is_current() is False
        assert second.is_current() is True


class TestAsOfBoundaries:
    """The five cases every effective-dated model must pass."""

    def test_before_the_first_period_returns_nothing(self, closed_then_current):
        assert DatedRate.objects.as_of(dt.date(2025, 12, 31)).count() == 0

    def test_the_day_a_period_opens_returns_that_period(self, closed_then_current):
        first, _ = closed_then_current
        assert list(DatedRate.objects.as_of(JAN)) == [first]

    def test_a_date_inside_a_period_returns_one_row(self, closed_then_current):
        first, _ = closed_then_current
        assert list(DatedRate.objects.as_of(dt.date(2026, 2, 14))) == [first]

    def test_the_day_a_period_closes_is_inclusive(self, closed_then_current):
        first, _ = closed_then_current
        assert list(DatedRate.objects.as_of(MAR_31)) == [first]

    def test_the_day_after_a_period_closes_returns_nothing(self, closed_then_current):
        assert DatedRate.objects.as_of(APR).count() == 0

    def test_a_date_in_a_gap_returns_nothing_and_does_not_crash(self, closed_then_current):
        assert DatedRate.objects.as_of(JUN_30).count() == 0

    def test_a_date_in_the_open_period_returns_it(self, closed_then_current):
        _, second = closed_then_current
        assert list(DatedRate.objects.as_of(dt.date(2027, 1, 1))) == [second]

    def test_adjacent_periods_never_overlap(self):
        first = DatedRate.objects.create(amount=Decimal("1"), effective_from=JAN, effective_to=MAR_31)
        DatedRate.objects.create(amount=Decimal("2"), effective_from=APR)

        # The whole point: exactly one answer to "what applied on this date".
        assert list(DatedRate.objects.as_of(MAR_31)) == [first]
        assert DatedRate.objects.as_of(MAR_31).count() == 1
        assert DatedRate.objects.as_of(APR).count() == 1


class TestAppliesOn:
    def test_before_the_start(self):
        rate = DatedRate(amount=Decimal("1"), effective_from=JAN, effective_to=MAR_31)
        assert rate.applies_on(dt.date(2025, 12, 31)) is False

    def test_on_the_start(self):
        rate = DatedRate(amount=Decimal("1"), effective_from=JAN, effective_to=MAR_31)
        assert rate.applies_on(JAN) is True

    def test_on_the_end(self):
        rate = DatedRate(amount=Decimal("1"), effective_from=JAN, effective_to=MAR_31)
        assert rate.applies_on(MAR_31) is True

    def test_after_the_end(self):
        rate = DatedRate(amount=Decimal("1"), effective_from=JAN, effective_to=MAR_31)
        assert rate.applies_on(APR) is False

    def test_an_open_record_applies_indefinitely(self):
        rate = DatedRate(amount=Decimal("1"), effective_from=JAN)
        assert rate.applies_on(dt.date(2099, 1, 1)) is True


class TestSupersession:
    def test_a_record_can_point_at_the_one_that_replaced_it(self):
        first = DatedRate.objects.create(amount=Decimal("1"), effective_from=JAN, effective_to=MAR_31)
        second = DatedRate.objects.create(amount=Decimal("2"), effective_from=APR)
        first.superseded_by = second
        first.save()

        assert DatedRate.objects.get(pk=second.pk).supersedes.get() == first
