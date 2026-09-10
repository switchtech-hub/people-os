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
from peopleos.apps.people.models import Employment, Person, SalaryRecord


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
