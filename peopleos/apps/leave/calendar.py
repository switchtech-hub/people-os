"""Which days are working days, and how many lie between two dates.

Everything in the leave module is denominated in working days, so this is the
module the rest of it is only as correct as.

**Weekends here are Saturday and Sunday.** That is an assumption about the Group
rather than a fact about the world, and it is stated here rather than left
buried in a ``weekday() < 5`` for somebody to find when it stops being true.

**Both ends are inclusive.** Somebody away Monday to Monday is away for six
working days, not five and not seven. This is the part people get wrong, and it
is wrong in the direction of shortchanging the employee.
"""

import datetime as dt

#: Python's ``weekday()``: Monday is 0, Saturday is 5, Sunday is 6.
WEEKEND = frozenset({5, 6})


def _holiday_dates(start: dt.date, end: dt.date, entity=None) -> set:
    """One query for the whole range, rather than one per day.

    A year of leave requests asking the database once per day would be four
    hundred queries to answer "how long is this week".
    """
    from peopleos.apps.leave.models import PublicHoliday

    return set(
        PublicHoliday.objects.applying_to(entity).filter(date__gte=start, date__lte=end).values_list("date", flat=True)
    )


def is_working_day(day: dt.date, entity=None) -> bool:
    """A weekday that is not a public holiday."""
    if day.weekday() in WEEKEND:
        return False
    return day not in _holiday_dates(day, day, entity)


def working_days_between(start: dt.date, end: dt.date, entity=None) -> int:
    """How many working days from ``start`` to ``end``, both included.

    A range that runs backwards returns nothing rather than a negative number.
    It means a mistake somewhere upstream, and a negative would turn into a
    balance that grew.
    """
    if end < start:
        return 0

    holidays = _holiday_dates(start, end, entity)
    day, count = start, 0
    while day <= end:
        if day.weekday() not in WEEKEND and day not in holidays:
            count += 1
        day += dt.timedelta(days=1)
    return count


def add_working_days(start: dt.date, count: int, entity=None) -> dt.date:
    """The date ``count`` working days after ``start``.

    Adding nothing returns the day it was given, weekend or not: this function
    adds days, it does not quietly correct the date it was handed.
    """
    if count < 0:
        raise ValueError("Cannot add a negative number of working days.")
    if count == 0:
        return start

    day, remaining = start, count
    while remaining:
        day += dt.timedelta(days=1)
        if is_working_day(day, entity):
            remaining -= 1
    return day


def holidays_in(year: int, entity=None):
    """Every holiday in a year, in date order, for checking by eye."""
    from peopleos.apps.leave.models import PublicHoliday

    return PublicHoliday.objects.applying_to(entity).in_year(year)
