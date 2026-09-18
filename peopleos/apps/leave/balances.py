"""Balances for a group of people, in a fixed number of queries.

The obvious implementation asks the ledger once per person per leave type, which
is fine for a page showing one person and is a hundred queries for a page showing
the team. Everything here aggregates in one query and maps afterwards.
"""

import datetime as dt
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone

from peopleos.apps.leave.choices import LeaveRequestStatus, LedgerEntryKind
from peopleos.apps.leave.models import LeaveLedgerEntry, LeaveRequest, LeaveType


def balances_for(people, on: dt.date | None = None) -> dict:
    """``{person_id: {leave_type_id: days}}`` for everybody given, in one query."""
    on = on or timezone.localdate()
    person_ids = [p.pk for p in people]
    if not person_ids:
        return {}

    rows = (
        LeaveLedgerEntry.objects.filter(person_id__in=person_ids, effective_date__lte=on)
        .values("person_id", "leave_type_id")
        .annotate(total=Sum("days"))
    )
    found: dict = {}
    for row in rows:
        found.setdefault(row["person_id"], {})[row["leave_type_id"]] = row["total"] or Decimal("0.0")
    return found


def balance_rows(people, on: dt.date | None = None) -> list:
    """One row per person and accruing leave type, ready to render.

    Zero is shown rather than omitted. Somebody with no days left needs to see
    that they have none, not an empty table that reads as a page still loading.
    """
    on = on or timezone.localdate()
    people = list(people)
    types = list(LeaveType.objects.active().order_by("name"))
    found = balances_for(people, on)

    return [
        {
            "person": person,
            "leave_type": leave_type,
            "days": found.get(person.pk, {}).get(leave_type.pk, Decimal("0.0")),
        }
        for person in people
        for leave_type in types
    ]


def away_between(people, start: dt.date, end: dt.date):
    """Approved leave overlapping a window, soonest first.

    A separate function rather than a queryset inside the view so that the dates
    can be pinned in a test. A calendar tested against "today" passes on the day
    it is written and goes quiet later, which is the one failure a calendar must
    not have.

    Only approved leave. A request nobody has decided is not a plan anybody can
    arrange cover around.
    """
    return (
        LeaveRequest.objects.filter(
            status=LeaveRequestStatus.APPROVED,
            person__in=people,
            end_date__gte=start,
            start_date__lte=end,
        )
        .select_related("person")
        .order_by("start_date", "person__legal_name")
    )


def carried_expiry_for(person, on: dt.date | None = None) -> dict:
    """``{leave_type_id: date}`` for carried days that have not lapsed yet.

    Shown beside the balance rather than known only to whoever wrote the policy.
    Days that quietly lapse are the single most resented thing in a leave system,
    and the number on its own does not say that five of it goes in March.
    """
    on = on or timezone.localdate()
    found: dict = {}
    for entry in LeaveLedgerEntry.objects.filter(
        person=person,
        kind=LedgerEntryKind.CARRY_OVER,
        days__gt=Decimal("0.0"),
        expires_on__gte=on,
    ).order_by("expires_on"):
        found.setdefault(entry.leave_type_id, entry.expires_on)
    return found
