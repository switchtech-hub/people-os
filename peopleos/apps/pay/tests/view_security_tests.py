"""Who may reach the pay screens, and who may not.

Team leads NEVER see salary or pay data. Employees see only their own payslips.
HR and Finance run payroll. These are the rules confirmed in the architecture.
"""

from decimal import Decimal

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import EntityMembershipFactory, UserFactory
from peopleos.apps.core.factories import LegalEmployerFactory
from peopleos.apps.pay.choices import PayrollRunStatus
from peopleos.apps.pay.factories import PayrollRunFactory, PayslipFactory
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db


def _hr_user_with_entity(entity):
    user = UserFactory(role=roles.HR)
    EntityMembershipFactory(user=user, entity=entity)
    return user


def _finance_user_with_entity(entity):
    user = UserFactory(role=roles.FINANCE)
    EntityMembershipFactory(user=user, entity=entity)
    return user


def _employee_with_payslip(entity):
    user = UserFactory(role=roles.EMPLOYEE)
    person = PersonFactory(user=user)
    employment = EmploymentFactory(person=person, employer=entity)
    EntityMembershipFactory(user=user, entity=entity)
    run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.CALCULATED)
    payslip = PayslipFactory(
        payroll_run=run,
        person=person,
        employment=employment,
    )
    return user, person, payslip


class TestPayrollRunListView:
    URL = "pay.PayrollRunListView"

    def test_anonymous_is_redirected_to_login(self, client):
        response = client.get(reverse(self.URL))
        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_hr_can_list_runs(self, client):
        entity = LegalEmployerFactory()
        user = _hr_user_with_entity(entity)
        client.force_login(user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_finance_can_list_runs(self, client):
        entity = LegalEmployerFactory()
        user = _finance_user_with_entity(entity)
        client.force_login(user)

        assert client.get(reverse(self.URL)).status_code == 200

    def test_team_lead_is_refused(self, client):
        client.force_login(UserFactory(role=roles.TEAM_LEAD))
        assert client.get(reverse(self.URL)).status_code == 403

    def test_employee_is_refused(self, client):
        client.force_login(UserFactory(role=roles.EMPLOYEE))
        assert client.get(reverse(self.URL)).status_code == 403


class TestPayrollRunCreateView:
    URL = "pay.PayrollRunCreateView"

    def test_anonymous_is_redirected(self, client):
        response = client.get(reverse(self.URL))
        assert response.status_code == 302

    def test_hr_can_access(self, client):
        entity = LegalEmployerFactory()
        user = _hr_user_with_entity(entity)
        client.force_login(user)
        assert client.get(reverse(self.URL)).status_code == 200

    def test_team_lead_is_refused(self, client):
        client.force_login(UserFactory(role=roles.TEAM_LEAD))
        assert client.get(reverse(self.URL)).status_code == 403


class TestPayrollRunDetailView:
    def test_anonymous_is_redirected(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity)
        response = client.get(reverse("pay.PayrollRunDetailView", args=[run.pk]))
        assert response.status_code == 302

    def test_hr_can_view(self, client):
        entity = LegalEmployerFactory()
        user = _hr_user_with_entity(entity)
        run = PayrollRunFactory(entity=entity)
        client.force_login(user)

        assert client.get(reverse("pay.PayrollRunDetailView", args=[run.pk])).status_code == 200

    def test_team_lead_is_refused(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity)
        client.force_login(UserFactory(role=roles.TEAM_LEAD))

        assert client.get(reverse("pay.PayrollRunDetailView", args=[run.pk])).status_code == 403


class TestCalculateRunView:
    def test_anonymous_is_redirected(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity)
        response = client.post(reverse("pay.CalculateRunView", args=[run.pk]))
        assert response.status_code == 302
        assert "/accounts/login/" in response["Location"]

    def test_team_lead_is_refused(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity)
        client.force_login(UserFactory(role=roles.TEAM_LEAD))

        assert client.post(reverse("pay.CalculateRunView", args=[run.pk])).status_code == 403


class TestReviewRunView:
    def test_team_lead_is_refused(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.CALCULATED)
        client.force_login(UserFactory(role=roles.TEAM_LEAD))

        assert client.post(reverse("pay.ReviewRunView", args=[run.pk])).status_code == 403


class TestApproveRunView:
    def test_team_lead_is_refused(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.REVIEWED)
        client.force_login(UserFactory(role=roles.TEAM_LEAD))

        assert client.post(reverse("pay.ApproveRunView", args=[run.pk])).status_code == 403


class TestDisburseRunView:
    def test_team_lead_is_refused(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.APPROVED)
        client.force_login(UserFactory(role=roles.TEAM_LEAD))

        assert client.post(reverse("pay.DisburseRunView", args=[run.pk])).status_code == 403


class TestRecalculateRunView:
    def test_team_lead_is_refused(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity, status=PayrollRunStatus.CALCULATED)
        client.force_login(UserFactory(role=roles.TEAM_LEAD))

        assert client.post(reverse("pay.RecalculateRunView", args=[run.pk])).status_code == 403


class TestExportScheduleView:
    def test_team_lead_is_refused(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity)
        client.force_login(UserFactory(role=roles.TEAM_LEAD))

        assert client.get(reverse("pay.ExportScheduleView", args=[run.pk])).status_code == 403


class TestExportStatutoryView:
    def test_team_lead_is_refused(self, client):
        entity = LegalEmployerFactory()
        run = PayrollRunFactory(entity=entity)
        client.force_login(UserFactory(role=roles.TEAM_LEAD))

        assert client.get(reverse("pay.ExportStatutoryView", args=[run.pk])).status_code == 403


class TestPayslipDetailView:
    def test_anonymous_is_redirected(self, client):
        payslip = PayslipFactory()
        response = client.get(reverse("pay.PayslipDetailView", args=[payslip.pk]))
        assert response.status_code == 302

    def test_employee_can_see_own_payslip(self, client):
        entity = LegalEmployerFactory()
        user, person, payslip = _employee_with_payslip(entity)
        client.force_login(user)

        assert client.get(reverse("pay.PayslipDetailView", args=[payslip.pk])).status_code == 200

    def test_employee_cannot_see_another_persons_payslip(self, client):
        entity = LegalEmployerFactory()
        other_payslip = PayslipFactory(payroll_run=PayrollRunFactory(entity=entity))
        user = UserFactory(role=roles.EMPLOYEE)
        PersonFactory(user=user)
        EntityMembershipFactory(user=user, entity=entity)
        client.force_login(user)

        assert client.get(reverse("pay.PayslipDetailView", args=[other_payslip.pk])).status_code == 404

    def test_team_lead_is_refused(self, client):
        payslip = PayslipFactory()
        client.force_login(UserFactory(role=roles.TEAM_LEAD))

        assert client.get(reverse("pay.PayslipDetailView", args=[payslip.pk])).status_code == 403


class TestMyPayslipsView:
    URL = "pay.MyPayslipsView"

    def test_anonymous_is_redirected(self, client):
        response = client.get(reverse(self.URL))
        assert response.status_code == 302

    def test_employee_sees_their_own(self, client):
        entity = LegalEmployerFactory()
        user, _, _ = _employee_with_payslip(entity)
        client.force_login(user)

        response = client.get(reverse(self.URL))
        assert response.status_code == 200

    def test_team_lead_is_refused(self, client):
        client.force_login(UserFactory(role=roles.TEAM_LEAD))
        assert client.get(reverse(self.URL)).status_code == 403
