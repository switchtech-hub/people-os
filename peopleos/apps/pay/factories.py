"""Test factories for payroll records.

Never use real staff data here - ``scripts/guardrails.py`` scans for it.
"""

import datetime as dt
from decimal import Decimal

import factory
import factory.django

from peopleos.apps.core.factories import LegalEmployerFactory
from peopleos.apps.pay.choices import CalculationBasis, PayrollRunStatus, PayslipLineType
from peopleos.apps.pay.models import (
    AuditExport,
    Benefit,
    BenefitType,
    Deduction,
    DeductionType,
    Payslip,
    PayslipLine,
    PayrollRun,
    SalaryStructure,
    SalaryStructureLine,
)
from peopleos.apps.people.factories import EmploymentFactory


class SalaryStructureFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = SalaryStructure

    name = factory.Sequence(lambda n: f"Structure {n}")
    is_active = True


class SalaryStructureLineFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = SalaryStructureLine

    salary_structure = factory.SubFactory(SalaryStructureFactory)
    name = "Basic Pay"
    code = factory.Sequence(lambda n: f"CODE{n}")
    percentage_of_gross = Decimal("40.00")
    is_taxable = True
    is_pensionable = False
    display_order = 0


class DeductionTypeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = DeductionType

    name = factory.Sequence(lambda n: f"Deduction Type {n}")
    code = factory.Sequence(lambda n: f"DED{n}")
    is_statutory = False
    calculation_basis = CalculationBasis.PERCENTAGE_OF_BASIC
    default_rate = Decimal("8.00")
    is_employer_contribution = False
    is_active = True


class BenefitTypeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = BenefitType

    name = factory.Sequence(lambda n: f"Benefit Type {n}")
    code = factory.Sequence(lambda n: f"BEN{n}")
    is_active = True


class DeductionFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Deduction

    employment = factory.SubFactory(EmploymentFactory)
    deduction_type = factory.SubFactory(DeductionTypeFactory)
    effective_from = dt.date(2026, 1, 1)


class BenefitFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Benefit

    employment = factory.SubFactory(EmploymentFactory)
    benefit_type = factory.SubFactory(BenefitTypeFactory)
    monthly_amount = Decimal("50000.00")
    effective_from = dt.date(2026, 1, 1)


class PayrollRunFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = PayrollRun

    entity = factory.SubFactory(LegalEmployerFactory)
    period_year = 2026
    period_month = 1
    status = PayrollRunStatus.DRAFT


class PayslipFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Payslip

    payroll_run = factory.SubFactory(PayrollRunFactory)
    person = factory.SubFactory("peopleos.apps.people.factories.PersonFactory")
    employment = factory.SubFactory(EmploymentFactory)
    annual_gross = Decimal("6000000.00")
    monthly_gross = Decimal("500000.00")
    total_earnings = Decimal("500000.00")
    total_deductions = Decimal("40000.00")
    total_benefits = Decimal("0.00")
    net_pay = Decimal("460000.00")


class PayslipLineFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = PayslipLine

    payslip = factory.SubFactory(PayslipFactory)
    line_type = PayslipLineType.EARNING
    name = "Basic Pay"
    code = "BASIC"
    amount = Decimal("200000.00")
    display_order = 0


class AuditExportFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = AuditExport

    payroll_run = factory.SubFactory(PayrollRunFactory)
    exported_by = factory.SubFactory("peopleos.apps.accounts.factories.UserFactory")
    export_type = "SCHEDULE"
