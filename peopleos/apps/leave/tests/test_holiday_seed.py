"""The seeded calendar, and the distinction it is built to preserve.

A date the Federal Government has gazetted and a date we have estimated are
different things. A calendar that cannot tell them apart treats a guess as a
fact, which is the same failure as hard-coding the calendar arriving by a longer
route.
"""

import datetime as dt
from io import StringIO

from django.core.management import call_command

import pytest

from peopleos.apps.leave import calendar as cal
from peopleos.apps.leave.models import PublicHoliday

pytestmark = pytest.mark.django_db


class TestWhatWasSeeded:
    def test_both_years_are_there(self):
        assert PublicHoliday.objects.in_year(2026).exists()
        assert PublicHoliday.objects.in_year(2027).exists()

    @pytest.mark.parametrize(
        "date,name",
        [
            (dt.date(2026, 1, 1), "New Year's Day"),
            (dt.date(2026, 4, 3), "Good Friday"),
            (dt.date(2026, 4, 6), "Easter Monday"),
            (dt.date(2026, 6, 12), "Democracy Day"),
            (dt.date(2026, 10, 1), "Independence Day"),
            (dt.date(2026, 12, 25), "Christmas Day"),
            (dt.date(2027, 3, 26), "Good Friday"),
            (dt.date(2027, 3, 29), "Easter Monday"),
        ],
    )
    def test_the_certain_dates_are_marked_certain(self, date, name):
        """Easter is computable years ahead; the fixed ones do not move."""
        assert PublicHoliday.objects.get(date=date, name=name).is_confirmed is True

    def test_the_moon_dependent_dates_are_marked_as_estimates(self):
        """Eid and Maulud are declared days ahead. Seeding them as fact would
        look right and be wrong, and nobody would check."""
        estimates = PublicHoliday.objects.filter(is_confirmed=False)

        assert estimates.count() == 10
        for holiday in estimates:
            assert any(word in holiday.name for word in ("Eid", "Maulud"))
            assert "gazetted days ahead" in holiday.note

    def test_nothing_is_seeded_as_belonging_to_one_entity(self):
        """Everything here is national. A local holiday is somebody's deliberate
        entry, never something that arrived with the migration."""
        for holiday in PublicHoliday.objects.all():
            assert holiday.entities.count() == 0

    def test_a_holiday_cannot_be_deleted(self):
        """A holiday that was in force when leave was approved is part of why
        that leave cost what it did."""
        assert PublicHoliday.objects.first().can_be_deleted() is False

    def test_it_reads_as_a_name_and_a_date(self):
        holiday = PublicHoliday.objects.get(date=dt.date(2026, 10, 1), name="Independence Day")

        assert str(holiday) == "Independence Day, 01 Oct 2026"


class TestTheSeededCalendarCountsCorrectly:
    def test_independence_day_week_2026(self):
        """Independence Day is Thursday 1 October 2026. Mon to Fri is four."""
        assert cal.working_days_between(dt.date(2026, 9, 28), dt.date(2026, 10, 2)) == 4

    def test_easter_week_2026_loses_two_days(self):
        """Good Friday the 3rd and Easter Monday the 6th. Mon 30 March to Fri 10
        April is ten weekdays and costs eight."""
        assert cal.working_days_between(dt.date(2026, 3, 30), dt.date(2026, 4, 10)) == 8

    def test_the_christmas_fortnight_2026(self):
        """Mon 21 Dec to Fri 1 Jan 2027. Christmas Day is the Friday, Boxing Day
        the Saturday, New Year's Day the following Friday - so Boxing Day costs
        nothing extra."""
        assert cal.working_days_between(dt.date(2026, 12, 21), dt.date(2027, 1, 1)) == 8


class TestTheListingCommand:
    def _run(self, *args):
        out = StringIO()
        call_command("show_holidays", *args, stdout=out)
        return out.getvalue()

    def test_it_lists_a_year_in_date_order(self):
        output = self._run("2026")

        assert "Thu 01 Jan  New Year's Day" in output
        assert output.index("New Year's Day") < output.index("Christmas Day")

    def test_it_marks_the_dates_that_are_not_gazetted(self):
        output = self._run("2026")

        assert "NOT YET GAZETTED" in output
        assert "still estimates" in output

    def test_it_says_when_a_holiday_falls_on_a_weekend_anyway(self):
        """Boxing Day 2026 is a Saturday. Somebody checking the calendar should
        not have to work out for themselves that it costs nothing."""
        assert "Boxing Day (a weekend anyway)" in self._run("2026")

    def test_a_year_with_nothing_in_it_says_so_loudly(self):
        """Silence would look identical to a year with no holidays, and leave
        would be counted as though none existed."""
        output = self._run("2030")

        assert "None recorded" in output
        assert "as though none exist" in output

    def test_with_no_year_it_uses_this_one(self):
        """Deliberately asserts nothing date-dependent: the answer is the same
        whichever year this runs in."""
        assert "Public holidays in" in self._run()

    def test_a_year_where_everything_has_been_gazetted_says_nothing_extra(self):
        """The state we are trying to reach. Once the Eid dates are announced and
        corrected, the command should stop nagging rather than nag quietly for
        ever until somebody learns to ignore it."""
        PublicHoliday.objects.in_year(2026).update(is_confirmed=True)

        output = self._run("2026")

        assert "NOT YET GAZETTED" not in output
        assert "0 still estimates" in output
        assert "move with the moon" not in output
