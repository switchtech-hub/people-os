"""Payroll services: creating runs, calculating, advancing the workflow.

Views call services. Services call models and providers. No business logic
in views.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _

from peopleos.apps.pay.choices import PayrollRunStatus, PayslipLineType
from peopleos.apps.pay.models import (
    AuditExport,
    Payslip,
    PayslipLine,
    PayrollRun,
)
from peopleos.apps.pay.providers.base import PayslipData
from peopleos.apps.pay.providers.schedule import ScheduleExportProvider
from peopleos.lib.log import getLogger

if TYPE_CHECKING:
    from peopleos.apps.accounts.models import User
    from peopleos.apps.core.models import Entity

logger = getLogger(__name__)


def get_provider() -> ScheduleExportProvider:
    return ScheduleExportProvider()


@transaction.atomic
def create_run(*, entity: "Entity", year: int, month: int, user: "User") -> PayrollRun:
    """Create a draft payroll run for an entity and period."""
    if not entity.is_legal_employer:
        raise ValidationError(
            _("%(entity)s is not a legal employer.") % {"entity": entity.name},
            code="not_employer",
        )
    if PayrollRun.objects.filter(entity=entity, period_year=year, period_month=month).exists():
        raise ValidationError(
            _("A payroll run already exists for %(entity)s %(year)s-%(month)02d.")
            % {"entity": entity.name, "year": year, "month": month},
            code="duplicate_run",
        )
    return PayrollRun.objects.create(
        entity=entity,
        period_year=year,
        period_month=month,
        status=PayrollRunStatus.DRAFT,
    )


@transaction.atomic
def calculate_run(*, payroll_run: PayrollRun, user: "User") -> PayrollRun:
    """Calculate payslips for every eligible employee in the run."""
    if not payroll_run.may_become(PayrollRunStatus.CALCULATED):
        raise ValidationError(
            _("This run cannot be calculated from its current status (%(status)s).")
            % {"status": payroll_run.get_status_display()},
            code="invalid_transition",
        )

    payroll_run.payslips.all().delete()

    provider = get_provider()
    payslip_data_list = provider.calculate(payroll_run)

    total_gross = Decimal("0.00")
    total_deductions = Decimal("0.00")
    total_net = Decimal("0.00")

    for data in payslip_data_list:
        payslip = Payslip.objects.create(
            payroll_run=payroll_run,
            person_id=data.person_id,
            employment_id=data.employment_id,
            annual_gross=data.annual_gross,
            monthly_gross=data.monthly_gross,
            total_earnings=data.total_earnings,
            total_deductions=data.total_deductions,
            total_benefits=data.total_benefits,
            net_pay=data.net_pay,
        )
        _create_payslip_lines(payslip, data)

        total_gross += data.monthly_gross
        total_deductions += data.total_deductions
        total_net += data.net_pay

    payroll_run.status = PayrollRunStatus.CALCULATED
    payroll_run.calculated_at = timezone.now()
    payroll_run.calculated_by = user
    payroll_run.total_gross = total_gross
    payroll_run.total_deductions = total_deductions
    payroll_run.total_net = total_net
    payroll_run.headcount = len(payslip_data_list)
    payroll_run.save()

    logger.info("payroll run %s calculated: %d payslips", payroll_run.id, len(payslip_data_list))
    return payroll_run


def _create_payslip_lines(payslip: Payslip, data: PayslipData) -> None:
    lines = []
    for earning in data.earnings:
        lines.append(PayslipLine(
            payslip=payslip,
            line_type=PayslipLineType.EARNING,
            name=earning.name,
            code=earning.code,
            amount=earning.amount,
            display_order=earning.display_order,
        ))
    for deduction in data.deductions:
        lines.append(PayslipLine(
            payslip=payslip,
            line_type=PayslipLineType.DEDUCTION,
            name=deduction.name,
            code=deduction.code,
            amount=deduction.amount,
            display_order=deduction.display_order,
        ))
    for benefit in data.benefits:
        lines.append(PayslipLine(
            payslip=payslip,
            line_type=PayslipLineType.BENEFIT,
            name=benefit.name,
            code=benefit.code,
            amount=benefit.amount,
            display_order=benefit.display_order,
        ))
    PayslipLine.objects.bulk_create(lines)


@transaction.atomic
def review_run(*, payroll_run: PayrollRun, user: "User") -> PayrollRun:
    """Mark a calculated run as reviewed."""
    if not payroll_run.may_become(PayrollRunStatus.REVIEWED):
        raise ValidationError(
            _("This run cannot be reviewed from its current status (%(status)s).")
            % {"status": payroll_run.get_status_display()},
            code="invalid_transition",
        )
    payroll_run.status = PayrollRunStatus.REVIEWED
    payroll_run.reviewed_at = timezone.now()
    payroll_run.reviewed_by = user
    payroll_run.save()
    return payroll_run


@transaction.atomic
def approve_run(*, payroll_run: PayrollRun, user: "User") -> PayrollRun:
    """Approve a reviewed run for disbursement."""
    if not payroll_run.may_become(PayrollRunStatus.APPROVED):
        raise ValidationError(
            _("This run cannot be approved from its current status (%(status)s).")
            % {"status": payroll_run.get_status_display()},
            code="invalid_transition",
        )
    payroll_run.status = PayrollRunStatus.APPROVED
    payroll_run.approved_at = timezone.now()
    payroll_run.approved_by = user
    payroll_run.save()
    return payroll_run


@transaction.atomic
def disburse_run(*, payroll_run: PayrollRun, user: "User") -> PayrollRun:
    """Mark an approved run as disbursed."""
    if not payroll_run.may_become(PayrollRunStatus.DISBURSED):
        raise ValidationError(
            _("This run cannot be marked as disbursed from its current status (%(status)s).")
            % {"status": payroll_run.get_status_display()},
            code="invalid_transition",
        )
    payroll_run.status = PayrollRunStatus.DISBURSED
    payroll_run.disbursed_at = timezone.now()
    payroll_run.disbursed_by = user
    payroll_run.save()
    return payroll_run


@transaction.atomic
def recalculate_run(*, payroll_run: PayrollRun, user: "User") -> PayrollRun:
    """Send a calculated or reviewed run back to draft for recalculation."""
    if payroll_run.status not in (PayrollRunStatus.CALCULATED, PayrollRunStatus.REVIEWED):
        raise ValidationError(
            _("Only a calculated or reviewed run can be sent back for recalculation."),
            code="invalid_transition",
        )
    payroll_run.payslips.all().delete()
    payroll_run.status = PayrollRunStatus.DRAFT
    payroll_run.calculated_at = None
    payroll_run.calculated_by = None
    payroll_run.reviewed_at = None
    payroll_run.reviewed_by = None
    payroll_run.total_gross = Decimal("0.00")
    payroll_run.total_deductions = Decimal("0.00")
    payroll_run.total_net = Decimal("0.00")
    payroll_run.headcount = 0
    payroll_run.save()
    return payroll_run


def record_export(*, payroll_run: PayrollRun, user: "User", export_type: str) -> AuditExport:
    """Record that somebody exported payroll data."""
    return AuditExport.objects.create(
        payroll_run=payroll_run,
        exported_by=user,
        export_type=export_type,
    )


def export_payment_schedule(*, payroll_run: PayrollRun, user: "User") -> bytes:
    """Generate and record a payment schedule export."""
    provider = get_provider()
    data = provider.export_schedule(payroll_run)
    record_export(payroll_run=payroll_run, user=user, export_type="SCHEDULE")
    return data


def export_statutory_returns(*, payroll_run: PayrollRun, user: "User") -> bytes:
    """Generate and record a statutory returns export."""
    provider = get_provider()
    data = provider.export_statutory_returns(payroll_run)
    record_export(payroll_run=payroll_run, user=user, export_type="STATUTORY")
    return data
