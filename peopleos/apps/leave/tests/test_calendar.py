"""The working calendar.

Written before the code it tests, because this is where the stage's worst bug
lives and the cases are easier to think about honestly before there is an
implementation to agree with.

**Every date here is a real 2026 or 2027 date, written down.** A test built on
``date.today()`` passes the day it is written and fails later, in CI, with nobody
having touched the code - and the whole point of this module is that a date is
not something to be clever about.

Dates used repeatedly, worked out by hand rather than derived:

    Thu 1 Jan 2026    New Year's Day
    Fri 3 Apr 2026    Good Friday        Mon 6 Apr 2026   Easter Monday
    Fri 1 May 2026    Workers' Day
    Fri 12 Jun 2026   Democracy Day
    Thu 1 Oct 2026    Independence Day
    Fri 25 Dec 2026   Christmas Day      Sat 26 Dec 2026  Boxing Day
    Thu 31 Dec 2026   an ordinary Thursday
    Fri 1 Jan 2027    New Year's Day
"""

import datetime as dt

import pytest

from peopleos.apps.core.factories import EntityFactory
from peopleos.apps.leave import calendar as cal
from peopleos.apps.leave.factories import PublicHolidayFactory

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _an_empty_calendar():
    """Start from no holidays at all.

    A data migration seeds the real 2026 and 2027 calendar, and these tests are
    about the arithmetic rather than about that calendar - a week chosen as
    "plain" stops being plain the moment somebody adds a holiday to it, and the
    test then fails for a reason that has nothing to do with the code.

    The seeded calendar is asserted separately, in test_holiday_seed.py, where
    the real dates are the point. The first version of this file did not do
    this, and Democracy Day - Friday 12 June 2026 - broke a week I had called
    ordinary.
    """
    from peopleos.apps.leave.models import PublicHoliday

    PublicHoliday.objects.all().delete()


NEW_YEAR = dt.date(2026, 1, 1)
GOOD_FRIDAY = dt.date(2026, 4, 3)
EASTER_MONDAY = dt.date(2026, 4, 6)
WORKERS_DAY = dt.date(2026, 5, 1)
INDEPENDENCE = dt.date(2026, 10, 1)
CHRISTMAS = dt.date(2026, 12, 25)
BOXING_DAY = dt.date(2026, 12, 26)


class TestWeekends:
    """Saturday and Sunday, and that is an assumption worth stating rather than
    leaving buried in a `weekday() < 5`."""

    def test_a_saturday_is_not_a_working_day(self):
        assert cal.is_working_day(dt.date(2026, 6, 6)) is False

    def test_a_sunday_is_not_a_working_day(self):
        assert cal.is_working_day(dt.date(2026, 6, 7)) is False

    def test_an_ordinary_monday_is(self):
        assert cal.is_working_day(dt.date(2026, 6, 8)) is True

    def test_a_plain_working_week_is_five_days(self):
        """Mon 8 June to Fri 12 June 2026, with no holiday in it."""
        assert cal.working_days_between(dt.date(2026, 6, 8), dt.date(2026, 6, 12)) == 5

    def test_a_week_counted_from_monday_to_the_next_monday_is_six(self):
        """Both ends are inclusive. Somebody away Monday to Monday is away for
        six working days, not five, and not seven."""
        assert cal.working_days_between(dt.date(2026, 6, 8), dt.date(2026, 6, 15)) == 6


class TestHolidays:
    def test_a_week_containing_a_tuesday_holiday_is_four_days(self):
        """The case the roadmap names. Somebody asking for Monday to Friday
        expects to be told it costs four before they submit, not after."""
        PublicHolidayFactory(date=dt.date(2026, 6, 9), name="A Tuesday holiday")

        assert cal.working_days_between(dt.date(2026, 6, 8), dt.date(2026, 6, 12)) == 4

    def test_a_single_day_that_is_itself_a_holiday_costs_nothing(self):
        PublicHolidayFactory(date=WORKERS_DAY, name="Workers' Day")

        assert cal.working_days_between(WORKERS_DAY, WORKERS_DAY) == 0
        assert cal.is_working_day(WORKERS_DAY) is False

    def test_a_holiday_falling_on_a_saturday_takes_nothing_extra_away(self):
        """Boxing Day 2026 is a Saturday. It was not a working day to begin with,
        so the week costs exactly what it would have cost without it.

        My first version of this test expected four. That is the mistake this
        test exists to catch, made by the person writing the test rather than
        the code - which is the ordinary way it happens.
        """
        PublicHolidayFactory(date=BOXING_DAY, name="Boxing Day")

        assert cal.working_days_between(dt.date(2026, 12, 21), dt.date(2026, 12, 27)) == 5

    def test_christmas_week_2026(self):
        """Mon 21 to Fri 25 December. Christmas Day is the Friday."""
        PublicHolidayFactory(date=CHRISTMAS, name="Christmas Day")

        assert cal.working_days_between(dt.date(2026, 12, 21), CHRISTMAS) == 4


class TestAwkwardEnds:
    def test_a_request_starting_on_a_saturday(self):
        """People submit these. Sat 6 June to Fri 12 June 2026 is five working
        days, and the Saturday costs nothing."""
        assert cal.working_days_between(dt.date(2026, 6, 6), dt.date(2026, 6, 12)) == 5

    def test_a_request_that_is_only_a_weekend_costs_nothing(self):
        assert cal.working_days_between(dt.date(2026, 6, 6), dt.date(2026, 6, 7)) == 0

    def test_a_single_ordinary_day_is_one(self):
        assert cal.working_days_between(dt.date(2026, 6, 8), dt.date(2026, 6, 8)) == 1

    def test_an_end_before_the_start_is_nothing_rather_than_negative(self):
        """A backwards range is a mistake somewhere upstream. Returning a
        negative number would let it become a balance that grew."""
        assert cal.working_days_between(dt.date(2026, 6, 12), dt.date(2026, 6, 8)) == 0

    def test_the_boundary_at_the_end_of_december(self):
        """Thu 31 Dec 2026 to Fri 1 Jan 2027, across the year end. New Year's
        Day is a holiday; the Thursday is not."""
        PublicHolidayFactory(date=dt.date(2027, 1, 1), name="New Year's Day")

        assert cal.working_days_between(dt.date(2026, 12, 31), dt.date(2027, 1, 1)) == 1


class TestHolidaysThatApplyToSomeEntitiesAndNotOthers:
    def test_a_holiday_for_one_entity_does_not_shorten_leave_at_another(self):
        first = EntityFactory()
        second = EntityFactory()
        holiday = PublicHolidayFactory(date=dt.date(2026, 6, 9), name="A local holiday")
        holiday.entities.add(first)

        assert cal.working_days_between(dt.date(2026, 6, 8), dt.date(2026, 6, 12), entity=first) == 4
        assert cal.working_days_between(dt.date(2026, 6, 8), dt.date(2026, 6, 12), entity=second) == 5

    def test_a_holiday_with_no_entities_applies_everywhere(self):
        """The common case, and it saves whoever enters a national holiday from
        listing all three companies."""
        second = EntityFactory()
        PublicHolidayFactory(date=dt.date(2026, 6, 9), name="Democracy Day")

        assert cal.working_days_between(dt.date(2026, 6, 8), dt.date(2026, 6, 12), entity=second) == 4

    def test_with_no_entity_given_only_national_holidays_count(self):
        """Asking without saying for whom can only answer nationally, and it
        must not quietly pick up somebody else's local holiday."""
        first = EntityFactory()
        local = PublicHolidayFactory(date=dt.date(2026, 6, 9), name="A local holiday")
        local.entities.add(first)

        assert cal.working_days_between(dt.date(2026, 6, 8), dt.date(2026, 6, 12)) == 5


class TestAddingWorkingDays:
    def test_it_skips_the_weekend(self):
        """Three working days from Thursday 11 June 2026 is Tuesday the 16th."""
        assert cal.add_working_days(dt.date(2026, 6, 11), 3) == dt.date(2026, 6, 16)

    def test_it_skips_a_holiday(self):
        PublicHolidayFactory(date=dt.date(2026, 6, 15), name="A Monday holiday")

        assert cal.add_working_days(dt.date(2026, 6, 11), 3) == dt.date(2026, 6, 17)

    def test_adding_nothing_returns_the_day_itself(self):
        assert cal.add_working_days(dt.date(2026, 6, 11), 0) == dt.date(2026, 6, 11)

    def test_adding_nothing_to_a_weekend_still_returns_that_day(self):
        """It is the caller's date. This function adds days; it does not
        silently correct the one it was given."""
        assert cal.add_working_days(dt.date(2026, 6, 6), 0) == dt.date(2026, 6, 6)

    def test_a_negative_count_is_refused_rather_than_guessed_at(self):
        with pytest.raises(ValueError, match="negative"):
            cal.add_working_days(dt.date(2026, 6, 11), -1)


class TestListingHolidays:
    def test_holidays_in_a_year_come_back_in_date_order(self):
        for date, name in [(CHRISTMAS, "Christmas Day"), (NEW_YEAR, "New Year's Day"), (WORKERS_DAY, "Workers' Day")]:
            PublicHolidayFactory(date=date, name=name)

        assert [h.date for h in cal.holidays_in(2026)] == [NEW_YEAR, WORKERS_DAY, CHRISTMAS]

    def test_another_year_is_not_included(self):
        PublicHolidayFactory(date=dt.date(2027, 1, 1), name="New Year's Day")

        assert list(cal.holidays_in(2026)) == []
