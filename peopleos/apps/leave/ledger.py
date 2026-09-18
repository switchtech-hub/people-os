"""Balances, accrual and pro-rata.

A balance is a sum over entries and is never stored. That is the whole design:
a number kept somewhere drifts, and the drift is invisible until somebody
disputes it and nobody can reconstruct how it got there.

**Days are held to the half.** Not to the tenth, whatever the column allows. A
quarter of a day is not something anybody takes, and allowing one produces
balances that cannot be reconciled against a timesheet.

**Accrual is idempotent, and the database is what makes it so.** The command may
be run every hour, twice in a minute, or after a month of not running at all,
and each month is posted exactly once. Same rule as the expiry alerts in Step
3.2: the state belongs in the database rather than in the calendar.
"""

import datetime as dt
from dataclasses import dataclass, field
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.utils import timezone

from peopleos.apps.leave.choices import HALF, AccrualMethod, LedgerEntryKind, ProrationRounding
from peopleos.apps.leave.models import LeaveLedgerEntry, LeaveType
from peopleos.lib.log import getLogger

logger = getLogger(__name__)

MONTHS_IN_YEAR = 12


def to_half_day(days: Decimal, rounding: str) -> Decimal:
    """Round to the nearest half, in the direction the policy says.

    The policy is a field on the leave type and has no default, because nine and
    a bit days becomes nine, nine and a half or ten depending on a rule nobody
    has written down, and the difference is a day of somebody's holiday.
    """
    modes = {
        ProrationRounding.DOWN: ROUND_FLOOR,
        ProrationRounding.NEAREST: ROUND_HALF_UP,
        ProrationRounding.UP: ROUND_CEILING,
    }
    if rounding not in modes:
        raise ValueError(f"{rounding!r} is not a rounding rule. The leave type must name one.")
    return (Decimal(days) / HALF).quantize(Decimal("1"), rounding=modes[rounding]) * HALF


def balance_for(person, leave_type, on: dt.date | None = None) -> Decimal:
    """What somebody has, on a date. A sum, every time it is asked."""
    on = on or timezone.localdate()
    return LeaveLedgerEntry.objects.filter(person=person, leave_type=leave_type).up_to(on).total_days()


def entries_for(person, leave_type, on: dt.date | None = None):
    """The account of how a balance came about.

    "You have 14.5 days" invites an argument. "You have 14.5 days, and here is
    every day added and taken since January" ends one.
    """
    on = on or timezone.localdate()
    return (
        LeaveLedgerEntry.objects.filter(person=person, leave_type=leave_type)
        .up_to(on)
        .order_by("effective_date", "created_date")
    )


def months_entitled_in(year: int, employment) -> list:
    """The months of a year somebody was employed for, as first-of-month dates.

    Somebody who joined in September is entitled to September onwards and not to
    the eight months before they arrived, and somebody who left in June stops in
    June. Both ends matter: the second is how a leaver's final balance comes out
    right in Step 4.6.
    """
    start = max(employment.start_date, dt.date(year, 1, 1))
    end = min(employment.end_date or dt.date(year, 12, 31), dt.date(year, 12, 31))
    if end < start:
        return []
    months, month = [], dt.date(start.year, start.month, 1)
    while month <= end:
        months.append(month)
        month = dt.date(month.year + (month.month == 12), (month.month % MONTHS_IN_YEAR) + 1, 1)
    return months


def annual_entitlement(leave_type: LeaveType, employment, year: int) -> Decimal:
    """What somebody is owed for a year, pro-rated for a part year.

    A full year is the type's entitlement. A part year is that share of it,
    rounded the way the type says - never the way that seemed natural at the
    time of writing.
    """
    months = len(months_entitled_in(year, employment))
    if months >= MONTHS_IN_YEAR:
        return Decimal(leave_type.entitlement_days)
    share = Decimal(leave_type.entitlement_days) * Decimal(months) / Decimal(MONTHS_IN_YEAR)
    return to_half_day(share, leave_type.proration_rounding)


@dataclass
class AccrualRun:
    """What one run did, for the command to print and the tests to assert on."""

    considered: int = 0
    posted: int = 0
    already_posted: int = 0
    days_posted: Decimal = Decimal("0.0")
    postings: list = field(default_factory=list)


def _monthly_share(leave_type: LeaveType, employment, year: int) -> Decimal:
    """A twelfth of the year's entitlement, rounded to the half.

    Rounded per month rather than at the end, so that the balance shown in March
    is the balance somebody can act on rather than a figure that only becomes
    true in December.
    """
    return to_half_day(
        Decimal(leave_type.entitlement_days) / Decimal(MONTHS_IN_YEAR),
        leave_type.proration_rounding,
    )


def accrue(*, today: dt.date | None = None, dry_run: bool = False) -> AccrualRun:
    """Post whatever accrual is owed and has not been posted.

    Not "post this month's". A month that went by while nothing was running is
    still owed, and posting it late is right where posting it never is not.
    """
    from peopleos.apps.people.models import Employment

    today = today or timezone.localdate()
    run = AccrualRun()
    types = list(LeaveType.objects.active().filter(accrues=True))
    if not types:
        return run

    employments = (
        Employment.objects.filter(start_date__lte=today)
        .exclude(end_date__lt=dt.date(today.year, 1, 1))
        .select_related("person")
    )

    for employment in employments:
        for leave_type in types:
            if employment.contract_type not in (leave_type.applies_to or [employment.contract_type]):
                continue
            run.considered += 1
            for period, days in _owed(leave_type, employment, today):
                if LeaveLedgerEntry.objects.filter(
                    person=employment.person,
                    leave_type=leave_type,
                    kind=LedgerEntryKind.ACCRUAL,
                    period=period,
                ).exists():
                    run.already_posted += 1
                    continue
                run.postings.append((employment.person, leave_type, period, days))
                if not dry_run:
                    _post(employment.person, leave_type, period, days)
                run.posted += 1
                run.days_posted += days

    return run


def _owed(leave_type: LeaveType, employment, today: dt.date) -> list:
    """Every period up to today that this person is owed, posted or not."""
    year = today.year
    months = [m for m in months_entitled_in(year, employment) if m <= today]
    if not months:
        return []

    if leave_type.accrual_method == AccrualMethod.ANNUAL_UPFRONT:
        # One posting, dated the first month they were entitled in - which for a
        # September joiner is September and not January, so the pro-rata figure
        # and the date it appears agree with each other.
        return [(months[0], annual_entitlement(leave_type, employment, year))]

    share = _monthly_share(leave_type, employment, year)
    return [(month, share) for month in months]


@transaction.atomic
def _post(person, leave_type: LeaveType, period: dt.date, days: Decimal) -> None:
    """Write one entry, and shrug if another run got there first.

    Two runs overlapping is not an error worth failing on - the constraint has
    already done its job, and the second run has nothing to add.
    """
    try:
        with transaction.atomic():
            LeaveLedgerEntry.objects.create(
                person=person,
                leave_type=leave_type,
                days=days,
                kind=LedgerEntryKind.ACCRUAL,
                effective_date=period,
                period=period,
                reason=f"Accrued for {period:%B %Y}",
            )
    except IntegrityError:
        logger.info(
            "accrual already posted person_id=%s leave_type_id=%s period=%s",
            person.pk,
            leave_type.pk,
            period,
        )


def correct(*, person, leave_type: LeaveType, days: Decimal, reason: str, on: dt.date | None = None):
    """Put right an entry that was wrong, without touching the entry that was.

    The mistake stays where it is. That is the point of a ledger: somebody
    asking why their balance changed gets both the error and the correction
    rather than a number that was quietly different yesterday.
    """
    if not reason:
        raise ValueError("A correction without a reason is a balance nobody can explain.")
    return LeaveLedgerEntry.objects.create(
        person=person,
        leave_type=leave_type,
        days=Decimal(days),
        kind=LedgerEntryKind.CORRECTION,
        effective_date=on or timezone.localdate(),
        reason=reason,
    )
