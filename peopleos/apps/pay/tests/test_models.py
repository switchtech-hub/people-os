"""Payroll model tests.

Tests that the data model enforces its own invariants: uniqueness, the state
machine, immutability, and the business rule that nothing is ever deleted.
"""

from decimal import Decimal

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

import pytest

from peopleos.apps.core.factories import LegalEmployerFactory
from peopleos.apps.pay.choices import ALLOWED_RUN_TRANSITIONS, PayrollRunStatus
from peopleos.apps.pay.factories import (
    BenefitFactory,
    BenefitTypeFactory,
    DeductionFactory,
    DeductionTypeFactory,
    PayrollRunFactory,
    PayslipFactory,
    SalaryStructureFactory,
    SalaryStructureLineFactory,
)

pytestmark = pytest.mark.django_db


class TestSalaryStructure:
    def test_str_is_name(self):
        s = SalaryStructureFactory(name="Standard full-time")
        assert str(s) == "Standard full-time"

    def test_active_filter(self):
        active = SalaryStructureFactory(is_active=True)
        SalaryStructureFactory(is_active=False)

        from peopleos.apps.pay.models import SalaryStructure
        assert list(SalaryStructure.objects.active()) == [active]

    def test_total_percentage_sums_lines(self):
        s = SalaryStructureFactory()
        SalaryStructureLineFactory(salary_structure=s, code="BASIC", percentage_of_gross=Decimal("40.00"))
        SalaryStructureLineFactory(salary_structure=s, code="HOUSING", percentage_of_gross=Decimal("20.00"))

        assert s.total_percentage() == Decimal("60.00")

    def test_can_be_deleted_is_false(self):
        assert SalaryStructureFactory().can_be_deleted() is False


class TestSalaryStructureLine:
    def test_duplicate_code_within_structure_is_refused(self):
        s = SalaryStructureFactory()
        SalaryStructureLineFactory(salary_structure=s, code="BASIC")

        with pytest.raises(IntegrityError), transaction.atomic():
            SalaryStructureLineFactory(salary_structure=s, code="BASIC")

    def test_same_code_in_different_structures_is_fine(self):
        SalaryStructureLineFactory(salary_structure=SalaryStructureFactory(), code="BASIC")
        SalaryStructureLineFactory(salary_structure=SalaryStructureFactory(), code="BASIC")


class TestDeductionType:
    def test_str_is_name(self):
        dt = DeductionTypeFactory(name="Pension (Employee)")
        assert str(dt) == "Pension (Employee)"

    def test_unique_name(self):
        DeductionTypeFactory(name="Pension")

        with pytest.raises(IntegrityError), transaction.atomic():
            DeductionTypeFactory(name="Pension")

    def test_unique_code(self):
        DeductionTypeFactory(code="PENSION_EE")

        with pytest.raises(IntegrityError), transaction.atomic():
            DeductionTypeFactory(code="PENSION_EE")


class TestBenefitType:
    def test_str_is_name(self):
        bt = BenefitTypeFactory(name="Health Insurance")
        assert str(bt) == "Health Insurance"


class TestDeduction:
    def test_effective_rate_returns_override_when_set(self):
        d = DeductionFactory(rate_override=Decimal("10.00"))
        assert d.effective_rate == Decimal("10.00")

    def test_effective_rate_falls_back_to_default(self):
        dt_type = DeductionTypeFactory(default_rate=Decimal("8.00"))
        d = DeductionFactory(deduction_type=dt_type, rate_override=None)
        assert d.effective_rate == Decimal("8.00")


class TestBenefit:
    def test_str_includes_code_and_date(self):
        b = BenefitFactory()
        assert b.benefit_type.code in str(b)


class TestPayrollRun:
    def test_str_includes_entity_and_period(self):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity, period_year=2026, period_month=3)
        assert str(run) == f"{entity.code} 2026-03"

    def test_one_run_per_entity_per_month(self):
        entity = LegalEmployerFactory()
        PayrollRunFactory(entity=entity, period_year=2026, period_month=6)

        with pytest.raises(IntegrityError), transaction.atomic():
            PayrollRunFactory(entity=entity, period_year=2026, period_month=6)

    def test_month_must_be_between_1_and_12(self):
        run = PayrollRunFactory.build(period_month=13)
        with pytest.raises(ValidationError):
            run.full_clean()

    def test_may_become_respects_transitions(self):
        for from_status, allowed in ALLOWED_RUN_TRANSITIONS.items():
            run = PayrollRunFactory.build(status=from_status)
            for to_status in PayrollRunStatus.values:
                expected = to_status in allowed
                assert run.may_become(to_status) is expected, (
                    f"{from_status} -> {to_status} should be {expected}"
                )

    def test_period_label(self):
        run = PayrollRunFactory.build(period_year=2026, period_month=3)
        assert run.period_label == "March 2026"

    def test_can_be_deleted_is_false(self):
        assert PayrollRunFactory.build().can_be_deleted() is False


class TestPayslip:
    def test_one_payslip_per_person_per_run(self):
        payslip = PayslipFactory()

        with pytest.raises(IntegrityError), transaction.atomic():
            PayslipFactory(
                payroll_run=payslip.payroll_run,
                person=payslip.person,
            )

    def test_can_be_deleted_is_false(self):
        assert PayslipFactory.build().can_be_deleted() is False
