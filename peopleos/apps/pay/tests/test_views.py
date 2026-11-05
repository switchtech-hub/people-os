"""Payroll view tests: query counts, workflow actions, and export behaviour."""

from decimal import Decimal

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import EntityMembershipFactory, UserFactory
from peopleos.apps.core.factories import LegalEmployerFactory
from peopleos.apps.pay.choices import PayrollRunStatus
from peopleos.apps.pay.factories import (
    PayrollRunFactory,
    PayslipFactory,
    SalaryStructureFactory,
    SalaryStructureLineFactory,
)
from peopleos.apps.pay.models import PayrollRun
from peopleos.apps.people.factories import (
    EmploymentFactory,
    PersonFactory,
    SalaryRecordFactory,
)

pytestmark = pytest.mark.django_db


def _hr_with_entity():
    entity = LegalEmployerFactory()
    user = UserFactory(role=roles.HR)
    EntityMembershipFactory(user=user, entity=entity)
    return user, entity


class TestPayrollRunListQueryCount:
    def test_query_count_does_not_grow_with_number_of_runs(self, client):
        user, entity = _hr_with_entity()
        for month in range(1, 7):
            PayrollRunFactory(entity=entity, period_year=2026, period_month=month)
        client.force_login(user)

        with CaptureQueriesContext(connection) as ctx:
            response = client.get(reverse("pay.PayrollRunListView"))
            assert response.status_code == 200
            baseline = len(ctx)

        PayrollRunFactory(entity=entity, period_year=2026, period_month=7)
        PayrollRunFactory(entity=entity, period_year=2026, period_month=8)

        with CaptureQueriesContext(connection) as ctx:
            response = client.get(reverse("pay.PayrollRunListView"))
            assert response.status_code == 200
            assert len(ctx) == baseline


class TestPayrollRunCreateView:
    def test_creates_a_draft_run(self, client):
        user, entity = _hr_with_entity()
        client.force_login(user)

        response = client.post(
            reverse("pay.PayrollRunCreateView"),
            {"entity": entity.pk, "period_year": 2026, "period_month": 6},
        )
        assert response.status_code == 302
        run = PayrollRun.objects.get(entity=entity, period_year=2026, period_month=6)
        assert run.status == PayrollRunStatus.DRAFT

    def test_duplicate_run_shows_error(self, client):
        user, entity = _hr_with_entity()
        PayrollRunFactory(entity=entity, period_year=2026, period_month=6)
        client.force_login(user)

        response = client.post(
            reverse("pay.PayrollRunCreateView"),
            {"entity": entity.pk, "period_year": 2026, "period_month": 6},
        )
        assert response.status_code == 200
        assert response.context["form"].errors


class TestCalculateRunView:
    def test_calculate_transitions_to_calculated(self, client):
        user, entity = _hr_with_entity()
        structure = SalaryStructureFactory(entity=entity)
        SalaryStructureLineFactory(salary_structure=structure, code="BASIC", name="Basic", percentage_of_gross=Decimal("40.00"))
        SalaryStructureLineFactory(salary_structure=structure, code="HOUSING", name="Housing", percentage_of_gross=Decimal("20.00"))
        SalaryStructureLineFactory(salary_structure=structure, code="TRANSPORT", name="Transport", percentage_of_gross=Decimal("15.00"))
        SalaryStructureLineFactory(salary_structure=structure, code="OTHER", name="Other", percentage_of_gross=Decimal("25.00"))

        person = PersonFactory()
        employment = EmploymentFactory(person=person, employer=entity)
        SalaryRecordFactory(employment=employment, annual_gross=Decimal("6000000.00"))

        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.DRAFT)
        client.force_login(user)

        response = client.post(reverse("pay.CalculateRunView", args=[run.pk]))
        assert response.status_code == 302

        run.refresh_from_db()
        assert run.status == PayrollRunStatus.CALCULATED
        assert run.headcount == 1
        assert run.total_gross == Decimal("500000.00")


class TestWorkflowTransitions:
    def test_full_lifecycle(self, client):
        user, entity = _hr_with_entity()
        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.CALCULATED)
        client.force_login(user)

        response = client.post(reverse("pay.ReviewRunView", args=[run.pk]))
        assert response.status_code == 302
        run.refresh_from_db()
        assert run.status == PayrollRunStatus.REVIEWED

        response = client.post(reverse("pay.ApproveRunView", args=[run.pk]))
        assert response.status_code == 302
        run.refresh_from_db()
        assert run.status == PayrollRunStatus.APPROVED

        response = client.post(reverse("pay.DisburseRunView", args=[run.pk]))
        assert response.status_code == 302
        run.refresh_from_db()
        assert run.status == PayrollRunStatus.DISBURSED

    def test_recalculate_sends_back_to_draft(self, client):
        user, entity = _hr_with_entity()
        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.CALCULATED)
        client.force_login(user)

        response = client.post(reverse("pay.RecalculateRunView", args=[run.pk]))
        assert response.status_code == 302
        run.refresh_from_db()
        assert run.status == PayrollRunStatus.DRAFT


class TestExportViews:
    def test_export_schedule_returns_csv(self, client):
        user, entity = _hr_with_entity()
        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.CALCULATED)
        PayslipFactory(payroll_run=run, employment=EmploymentFactory(employer=entity))
        client.force_login(user)

        response = client.get(reverse("pay.ExportScheduleView", args=[run.pk]))
        assert response.status_code == 200
        assert response["Content-Type"] == "text/csv"

    def test_export_statutory_returns_csv(self, client):
        user, entity = _hr_with_entity()
        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.CALCULATED)
        PayslipFactory(payroll_run=run, employment=EmploymentFactory(employer=entity))
        client.force_login(user)

        response = client.get(reverse("pay.ExportStatutoryView", args=[run.pk]))
        assert response.status_code == 200
        assert response["Content-Type"] == "text/csv"


class TestMyPayslipsView:
    def test_shows_own_payslips(self, client):
        entity = LegalEmployerFactory()
        user = UserFactory(role=roles.EMPLOYEE)
        person = PersonFactory(user=user)
        employment = EmploymentFactory(person=person, employer=entity)
        EntityMembershipFactory(user=user, entity=entity)
        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.CALCULATED)
        PayslipFactory(payroll_run=run, person=person, employment=employment)
        client.force_login(user)

        response = client.get(reverse("pay.MyPayslipsView"))
        assert response.status_code == 200
        assert len(response.context["payslips"]) == 1
