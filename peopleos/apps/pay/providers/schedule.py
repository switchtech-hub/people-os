"""The schedule-export provider.

Produces the payment schedule and statutory returns for a third party to
execute. This is sufficient to run payroll and commits us to neither the
in-platform nor the vendor answer — see ADR-0003.

It breaks down gross pay using the salary structure, applies deductions that
can be computed from configuration (pension, NHF), and marks PAYE as external.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING

from peopleos.apps.pay.choices import CalculationBasis, PayslipLineType
from peopleos.apps.pay.models import (
    Benefit,
    Deduction,
    SalaryStructure,
    SalaryStructureLine,
)
from peopleos.apps.pay.providers.base import LineData, PayrollProvider, PayslipData
from peopleos.apps.people.models import Employment, SalaryRecord
from peopleos.lib.log import getLogger

if TYPE_CHECKING:
    from peopleos.apps.pay.models import PayrollRun

logger = getLogger(__name__)

TWO_PLACES = Decimal("0.01")


def _round(value: Decimal) -> Decimal:
    return value.quantize(TWO_PLACES, rounding=ROUND_HALF_UP)


class ScheduleExportProvider(PayrollProvider):
    """Breaks down salaries and produces export files for a third-party payroll house."""

    def calculate(self, payroll_run: "PayrollRun") -> list[PayslipData]:
        period_date = dt.date(payroll_run.period_year, payroll_run.period_month, 1)
        employments = (
            Employment.objects.filter(
                employer=payroll_run.entity,
                start_date__lte=period_date,
            )
            .filter(models_q_current())
            .select_related("person")
            .prefetch_related(
                "salary_records",
                "deductions__deduction_type",
                "benefits__benefit_type",
            )
        )

        results: list[PayslipData] = []
        for employment in employments:
            payslip_data = self._calculate_one(employment, period_date)
            if payslip_data is not None:
                results.append(payslip_data)
        return results

    def _calculate_one(self, employment: Employment, period_date: dt.date) -> PayslipData | None:
        salary = employment.salary_records.current().first()
        if salary is None:
            logger.info("no current salary for employment %s, skipping", employment.id)
            return None

        annual_gross = salary.annual_gross
        monthly_gross = _round(annual_gross / Decimal("12"))

        earnings = self._earnings_from_structure(employment, monthly_gross)
        pensionable_pay = self._pensionable_pay(earnings)
        deductions = self._calculate_deductions(employment, period_date, monthly_gross, pensionable_pay)
        benefits = self._calculate_benefits(employment, period_date)

        total_earnings = sum((e.amount for e in earnings), Decimal("0.00"))
        total_employee_deductions = sum(
            (d.amount for d in deductions if not self._is_employer_deduction(d)),
            Decimal("0.00"),
        )
        total_benefits = sum((b.amount for b in benefits), Decimal("0.00"))
        net_pay = _round(total_earnings - total_employee_deductions)

        return PayslipData(
            person_id=str(employment.person_id),
            employment_id=str(employment.id),
            annual_gross=annual_gross,
            monthly_gross=monthly_gross,
            earnings=earnings,
            deductions=deductions,
            benefits=benefits,
            total_earnings=total_earnings,
            total_deductions=total_employee_deductions,
            total_benefits=total_benefits,
            net_pay=net_pay,
        )

    def _earnings_from_structure(self, employment: Employment, monthly_gross: Decimal) -> list[LineData]:
        structure = SalaryStructure.objects.active().filter(
            models_q_entity_or_global(employment.employer),
        ).first()
        if structure is None:
            return [LineData(name="Gross Pay", code="GROSS", amount=monthly_gross, display_order=0)]

        lines = structure.lines.order_by("display_order")
        earnings: list[LineData] = []
        for line in lines:
            amount = _round(monthly_gross * line.percentage_of_gross / Decimal("100"))
            earnings.append(LineData(
                name=line.name,
                code=line.code,
                amount=amount,
                display_order=line.display_order,
            ))
        return earnings

    def _pensionable_pay(self, earnings: list[LineData]) -> Decimal:
        pensionable_codes = {"BASIC", "HOUSING", "TRANSPORT"}
        return sum(
            (e.amount for e in earnings if e.code in pensionable_codes),
            Decimal("0.00"),
        )

    def _calculate_deductions(
        self,
        employment: Employment,
        period_date: dt.date,
        monthly_gross: Decimal,
        pensionable_pay: Decimal,
    ) -> list[LineData]:
        deductions = Deduction.objects.filter(
            employment=employment,
        ).select_related("deduction_type")

        current_deductions = [d for d in deductions if d.applies_on(period_date)]
        results: list[LineData] = []
        order = 0
        for ded in current_deductions:
            amount = self._compute_deduction_amount(ded, monthly_gross, pensionable_pay)
            if amount is not None and amount > Decimal("0.00"):
                results.append(LineData(
                    name=ded.deduction_type.name,
                    code=ded.deduction_type.code,
                    amount=amount,
                    display_order=order,
                ))
            order += 1
        return results

    def _compute_deduction_amount(
        self,
        deduction: Deduction,
        monthly_gross: Decimal,
        pensionable_pay: Decimal,
    ) -> Decimal | None:
        basis = deduction.deduction_type.calculation_basis
        if basis == CalculationBasis.EXTERNAL:
            return None
        if basis == CalculationBasis.FIXED_AMOUNT:
            return _round(deduction.fixed_amount or Decimal("0.00"))
        if basis == CalculationBasis.PERCENTAGE_OF_BASIC:
            rate = deduction.effective_rate
            if rate is None:
                return None
            return _round(pensionable_pay * rate / Decimal("100"))
        return None

    def _calculate_benefits(self, employment: Employment, period_date: dt.date) -> list[LineData]:
        benefits = Benefit.objects.filter(
            employment=employment,
        ).select_related("benefit_type")

        current_benefits = [b for b in benefits if b.applies_on(period_date)]
        results: list[LineData] = []
        for idx, ben in enumerate(current_benefits):
            results.append(LineData(
                name=ben.benefit_type.name,
                code=ben.benefit_type.code,
                amount=ben.monthly_amount,
                display_order=idx,
            ))
        return results

    def _is_employer_deduction(self, line: LineData) -> bool:
        from peopleos.apps.pay.models import DeductionType

        try:
            dt_obj = DeductionType.objects.get(code=line.code)
            return dt_obj.is_employer_contribution
        except DeductionType.DoesNotExist:
            return False

    def export_schedule(self, payroll_run: "PayrollRun") -> bytes:
        payslips = payroll_run.payslips.select_related(
            "person", "employment__employer",
        ).prefetch_related("lines").order_by("person__legal_name")

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Employee Name",
            "Bank Name",
            "Account Number",
            "Account Name",
            "Net Pay (NGN)",
            "Annual Gross",
            "Monthly Gross",
        ])
        for payslip in payslips:
            bank = getattr(payslip.person, "bank_account", None)
            writer.writerow([
                payslip.person.legal_name,
                getattr(bank, "bank_name", ""),
                getattr(bank, "account_number", ""),
                getattr(bank, "account_name", ""),
                str(payslip.net_pay),
                str(payslip.annual_gross),
                str(payslip.monthly_gross),
            ])
        return output.getvalue().encode("utf-8")

    def export_statutory_returns(self, payroll_run: "PayrollRun") -> bytes:
        payslips = payroll_run.payslips.select_related(
            "person",
        ).prefetch_related("lines").order_by("person__legal_name")

        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow([
            "Employee Name",
            "Pension (Employee)",
            "Pension (Employer)",
            "NHF",
            "PAYE (External)",
        ])
        for payslip in payslips:
            lines_by_code = {line.code: line.amount for line in payslip.lines.all()}
            writer.writerow([
                payslip.person.legal_name,
                str(lines_by_code.get("PENSION_EE", "")),
                str(lines_by_code.get("PENSION_ER", "")),
                str(lines_by_code.get("NHF", "")),
                str(lines_by_code.get("PAYE", "")),
            ])
        return output.getvalue().encode("utf-8")


def models_q_current():
    """Employment is current if it has no end date."""
    from django.db.models import Q

    return Q(end_date__isnull=True)


def models_q_entity_or_global(entity):
    """Match a structure for this entity or a group-wide one."""
    from django.db.models import Q

    return Q(entity=entity) | Q(entity__isnull=True)
