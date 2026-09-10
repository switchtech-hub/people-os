"""Operations that touch more than one row, or that must be all-or-nothing.

Views call services; services call models. Anything here runs inside a
transaction, because the failure these guard against is a half-applied change -
a salary record closed with nothing opened to replace it, which reads as
"this person is paid nothing from today" and is very hard to notice.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from peopleos.apps.core.models import Entity
from peopleos.apps.people.models import Assignment, Employment, Person, SalaryRecord


@transaction.atomic
def start_employment(
    *,
    person: Person,
    employer: Entity,
    contract_type: str,
    start_date: dt.date,
    probation_end_date: dt.date | None = None,
    notice_period_days: int = 0,
    annual_gross: Decimal | None = None,
) -> Employment:
    """Take someone on.

    Refuses if the person already has an employment that has not ended. A person
    may hold several over a lifetime - a rehire, or an intern converting to
    staff - but only one at a time, and the second must not silently overlap the
    first.
    """
    if Employment.objects.filter(person=person, end_date__isnull=True).exists():
        raise ValidationError(
            _("%(person)s already has a current employment. End it before starting another.") % {"person": person},
            code="already_employed",
        )
    if not employer.is_legal_employer:
        raise ValidationError(
            _("%(entity)s is not a legal employer, so nobody can be employed by it.") % {"entity": employer.name},
            code="not_a_legal_employer",
        )

    employment = Employment.objects.create(
        person=person,
        employer=employer,
        contract_type=contract_type,
        start_date=start_date,
        probation_end_date=probation_end_date,
        notice_period_days=notice_period_days,
    )
    if annual_gross is not None:
        SalaryRecord.objects.create(employment=employment, annual_gross=annual_gross, effective_from=start_date)
    return employment


@transaction.atomic
def end_employment(*, employment: Employment, end_date: dt.date, reason: str = "") -> Employment:
    """Close an employment, and the salary that ran with it.

    Nothing is deleted. The employment keeps its dates, its salary history and
    everything that hung off it - which is the point, because the questions that
    get asked after someone leaves are exactly the ones about what was true
    while they were here.
    """
    if employment.end_date is not None:
        raise ValidationError(
            _("That employment already ended on %(date)s.") % {"date": employment.end_date},
            code="already_ended",
        )
    if end_date < employment.start_date:
        raise ValidationError(_("An employment cannot end before it began."), code="ends_before_it_starts")

    employment.end_date = end_date
    employment.end_reason = reason
    employment.save()

    current = employment.salary_records.current().first()
    if current is not None:
        current.effective_to = end_date
        current.save()
    return employment


@transaction.atomic
def change_salary(*, employment: Employment, annual_gross: Decimal, effective_from: dt.date) -> SalaryRecord:
    """Close the salary in force and open its replacement, as one operation.

    Both halves or neither. A close without an open would read as "paid nothing
    from this date", and the report that surfaces it is the payslip.

    ``effective_to`` is inclusive, so the outgoing record ends the day before the
    new one begins and no date falls in both or in neither.
    """
    if employment.end_date is not None:
        raise ValidationError(_("That employment has ended; its salary cannot be changed."), code="employment_ended")
    if effective_from < employment.start_date:
        raise ValidationError(_("A salary cannot start before the employment does."), code="before_employment")

    current = employment.salary_records.current().first()
    if current is not None:
        if effective_from <= current.effective_from:
            raise ValidationError(
                _("The new salary must start after the one it replaces (%(date)s).") % {"date": current.effective_from},
                code="not_after_current",
            )
        current.effective_to = effective_from - dt.timedelta(days=1)
        current.save()

    replacement = SalaryRecord.objects.create(
        employment=employment, annual_gross=annual_gross, effective_from=effective_from
    )
    if current is not None:
        current.superseded_by = replacement
        current.save()
    return replacement


@transaction.atomic
def set_assignments(*, person: Person, allocations: list[dict], effective_from: dt.date) -> list[Assignment]:
    """Replace where a person's work goes, as one operation.

    Allocations are set as a whole rather than added one at a time, because the
    rule that matters is about the set: concurrent shares must total 100. Adding
    a second assignment without adjusting the first would leave a person at 160%
    of themselves, and the moment that becomes possible is the moment it starts
    happening in an import.

    Each entry is ``{"entity": ..., "percentage": int, "department": ...,
    "reports_to": ...}``. The assignments in force are closed the day before the
    new ones begin, so no date falls in both or in neither.
    """
    if not allocations:
        raise ValidationError(_("Give at least one assignment."), code="no_allocations")

    total = sum(int(a["percentage"]) for a in allocations)
    if total != 100:
        raise ValidationError(
            _("Assignments must total 100%%. These come to %(total)s%%.") % {"total": total},
            code="allocations_not_100",
        )

    entities = [a["entity"] for a in allocations]
    if len(set(e.pk for e in entities)) != len(entities):
        raise ValidationError(
            _("The same entity appears twice. Combine them into one share."),
            code="duplicate_entity",
        )

    for allocation in allocations:
        reports_to = allocation.get("reports_to")
        if reports_to is not None and reports_to.pk == person.pk:
            raise ValidationError(_("Somebody cannot report to themselves."), code="self_reporting")

    current = list(person.assignments.current())
    for assignment in current:
        if effective_from <= assignment.effective_from:
            raise ValidationError(
                _("New assignments must start after the ones they replace (%(date)s).")
                % {"date": assignment.effective_from},
                code="not_after_current",
            )

    for assignment in current:
        assignment.effective_to = effective_from - dt.timedelta(days=1)
        assignment.save()

    return [
        Assignment.objects.create(
            person=person,
            entity=allocation["entity"],
            department=allocation.get("department"),
            reports_to=allocation.get("reports_to"),
            allocation_percentage=int(allocation["percentage"]),
            effective_from=effective_from,
        )
        for allocation in allocations
    ]


def org_chart_rows(*, when: dt.date | None = None) -> list[dict]:
    """Every current assignment, flat, with its reporting line resolved.

    Returned flat and assembled into a tree by the caller so that the whole
    chart costs a fixed number of queries however deep it goes. Walking the
    reporting line in the database would cost one query per level, and the point
    of an org chart is that you do not know the depth in advance.
    """
    when = when or dt.date.today()
    assignments = (
        Assignment.objects.as_of(when)
        .select_related("person", "entity", "department", "reports_to")
        .order_by("person__legal_name")
    )
    return [
        {
            "person": assignment.person,
            "entity": assignment.entity,
            "department": assignment.department,
            "reports_to": assignment.reports_to,
            "percentage": assignment.allocation_percentage,
        }
        for assignment in assignments
    ]


#: How many direct reports is worth flagging. Six is not wrong - one lead on the
#: current roster has six, three of them interns - but it is worth seeing.
SPAN_OF_CONTROL_LIMIT = 5


def _exception(kind: str, label, person: Person, detail) -> dict:
    return {"kind": kind, "label": label, "person": person, "detail": detail}


def _missing_reporting_lines(rows: list[dict]) -> list[dict]:
    return [
        _exception(
            "no_reporting_line",
            _("No reporting line recorded"),
            row["person"],
            _("Assigned to %(entity)s with nobody to report to.") % {"entity": row["entity"]},
        )
        for row in rows
        if row["reports_to"] is None
    ]


def _cross_entity_reporting(rows: list[dict], when: dt.date) -> list[dict]:
    found = []
    for row in rows:
        supervisor = row["reports_to"]
        if supervisor is None:
            continue
        supervisor_entities = {a.entity_id for a in supervisor.assignments.as_of(when)}
        if supervisor_entities and row["entity"].pk not in supervisor_entities:
            found.append(
                _exception(
                    "cross_entity_reporting",
                    _("Reports across an entity boundary"),
                    row["person"],
                    _("Assigned to %(entity)s but reports to %(supervisor)s, who is not.")
                    % {"entity": row["entity"], "supervisor": supervisor},
                )
            )
    return found


def _wide_spans_of_control(rows: list[dict]) -> list[dict]:
    counts: dict = {}
    for row in rows:
        if row["reports_to"] is not None:
            counts[row["reports_to"]] = counts.get(row["reports_to"], 0) + 1
    return [
        _exception(
            "wide_span_of_control",
            _("More than %(limit)s direct reports") % {"limit": SPAN_OF_CONTROL_LIMIT},
            supervisor,
            _("%(count)s people report to them.") % {"count": count},
        )
        for supervisor, count in counts.items()
        if count > SPAN_OF_CONTROL_LIMIT
    ]


def _unassigned_people(when: dt.date) -> list[dict]:
    return [
        _exception(
            "unassigned",
            _("Not assigned anywhere"),
            person,
            _("On the register with no current assignment."),
        )
        for person in Person.objects.active()
        if not person.assignments.as_of(when).exists()
    ]


def _allocations_not_totalling_100(rows: list[dict]) -> list[dict]:
    totals: dict = {}
    for row in rows:
        totals[row["person"]] = totals.get(row["person"], 0) + row["percentage"]
    return [
        _exception(
            "allocation_not_100",
            _("Allocation does not total 100%"),
            person,
            _("Currently %(total)s%%.") % {"total": total},
        )
        for person, total in totals.items()
        if total != 100
    ]


def data_quality_exceptions(*, when: dt.date | None = None) -> list[dict]:
    """Things about the reporting structure that somebody should have decided.

    None of these is an error. They are the shape of a group that grew quickly,
    and the point of surfacing them is that a system storing a supervisor as a
    name never could.

    Same-grade supervision is missing from this list because grades arrive with
    the cadre framework in Stage 8. It is the one exception in the roadmap's
    list that cannot be computed yet.
    """
    when = when or dt.date.today()
    rows = org_chart_rows(when=when)
    return [
        *_missing_reporting_lines(rows),
        *_cross_entity_reporting(rows, when),
        *_wide_spans_of_control(rows),
        *_unassigned_people(when),
        *_allocations_not_totalling_100(rows),
    ]
