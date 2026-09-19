"""Working out when a filing is due.

Each rule here is a fact of Nigerian law rather than a Group preference, which
is why they can be written down at all - unlike a probation length, which is
Phibi's to state. What is **not** written down here is who files each one for
each entity; that is a fact about the Group and it is Victory's.

"Within 7 working days" is not seven days. The calendar built in Stage 4 already
knows which days are working days, including the gazetted public holidays, so
this asks it rather than counting.
"""

import datetime as dt

from django.core.exceptions import ValidationError
from django.utils.translation import gettext as _

from peopleos.apps.compliance.choices import Cadence, DeadlineRule


def period_for(cadence: str, day: dt.date) -> tuple:
    """The period containing ``day``, as an inclusive pair of dates."""
    if cadence == Cadence.MONTHLY:
        start = day.replace(day=1)
        return start, _last_day_of(start)
    return dt.date(day.year, 1, 1), dt.date(day.year, 12, 31)


def next_period_after(cadence: str, period_start: dt.date) -> tuple:
    if cadence == Cadence.MONTHLY:
        start = _add_months(period_start, 1)
        return start, _last_day_of(start)
    start = dt.date(period_start.year + 1, 1, 1)
    return start, dt.date(start.year, 12, 31)


def due_date(*, rule: str, value: int, month: int | None, period_end: dt.date, entity=None) -> dt.date:
    """When the filing covering a period has to be in.

    ``entity`` is passed through to the calendar because a public holiday can in
    principle be observed by one company and not another. Today they are the
    same everywhere, and the day that stops being true this will already be
    right.
    """
    if rule == DeadlineRule.DAY_OF_NEXT_MONTH:
        following = _add_months(period_end.replace(day=1), 1)
        return _clamp_day(following, value)
    if rule == DeadlineRule.WORKING_DAYS_AFTER:
        from peopleos.apps.leave.calendar import add_working_days

        return add_working_days(period_end, value, entity)
    if rule == DeadlineRule.MONTHS_AFTER:
        return _add_months(period_end, value)
    if rule == DeadlineRule.FIXED_DATE_NEXT_YEAR:
        if month is None:
            raise ValidationError(_("A fixed date needs a month as well as a day."), code="no_month")
        return dt.date(period_end.year + 1, month, value)
    raise ValidationError(_("%(rule)s is not a deadline rule.") % {"rule": rule}, code="unknown_rule")


def _add_months(day: dt.date, count: int) -> dt.date:
    """Calendar months, clamped to the end of a shorter one.

    31 January plus one month is 28 February, not 3 March. A filing deadline
    that drifts into the next month because the month it started in was longer
    is a filing deadline nobody can rely on.
    """
    month_index = day.month - 1 + count
    year = day.year + month_index // 12
    month = month_index % 12 + 1
    return _clamp_day(dt.date(year, month, 1), day.day)


def _clamp_day(month_start: dt.date, day: int) -> dt.date:
    return month_start.replace(day=min(day, _last_day_of(month_start).day))


def _last_day_of(month_start: dt.date) -> dt.date:
    if month_start.month == 12:
        return month_start.replace(day=31)
    return month_start.replace(month=month_start.month + 1, day=1) - dt.timedelta(days=1)
