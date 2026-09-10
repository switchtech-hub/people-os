"""Driving employment through the screens, including when a service refuses."""

import datetime as dt
from decimal import Decimal

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.core.models import Entity
from peopleos.apps.people import services
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.factories import PersonFactory
from peopleos.apps.people.models import Employment, SalaryRecord

pytestmark = pytest.mark.django_db

JAN = dt.date(2026, 1, 1)


@pytest.fixture
def hr_client(client):
    client.force_login(UserFactory(role=roles.HR))
    return client


class TestStartingAnEmployment:
    def test_hr_can_take_someone_on(self, hr_client):
        person = PersonFactory()
        cisd = Entity.objects.get(code="CISD")

        hr_client.post(
            reverse("people.StartEmploymentView", kwargs={"pk": person.pk}),
            {
                "employer": str(cisd.pk),
                "contract_type": ContractType.FULL_TIME,
                "start_date": "2026-01-01",
                "notice_period_days": "30",
                "annual_gross": "6000000",
            },
        )

        employment = person.employments.get()
        assert employment.employer == cisd
        assert employment.salary_records.get().annual_gross == Decimal("6000000")

    def test_only_real_employers_are_offered(self, hr_client):
        """Greenswitch Group employs nobody and must not appear in the list."""
        person = PersonFactory()
        response = hr_client.get(reverse("people.StartEmploymentView", kwargs={"pk": person.pk}))

        offered = {e.code for e in response.context["form"].fields["employer"].queryset}
        assert offered == {"CISD", "GX", "SW"}

    def test_a_refusal_from_the_service_is_shown_as_a_form_error(self, hr_client):
        """A service saying no is a message to the user, not a 500."""
        person = PersonFactory()
        services.start_employment(
            person=person,
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
        )

        response = hr_client.post(
            reverse("people.StartEmploymentView", kwargs={"pk": person.pk}),
            {
                "employer": str(Entity.objects.get(code="GX").pk),
                "contract_type": ContractType.FULL_TIME,
                "start_date": "2026-04-01",
                "notice_period_days": "0",
            },
        )

        assert response.status_code == 200
        assert "already has a current employment" in response.content.decode()
        assert person.employments.count() == 1


class TestEndingAnEmployment:
    def test_hr_can_end_one_and_nothing_is_deleted(self, hr_client):
        person = PersonFactory()
        employment = services.start_employment(
            person=person,
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
            annual_gross=Decimal("6000000"),
        )

        hr_client.post(
            reverse(
                "people.EndEmploymentView",
                kwargs={"pk": person.pk, "employment_pk": employment.pk},
            ),
            {"end_date": "2026-06-30", "reason": "Resigned"},
        )

        employment.refresh_from_db()
        assert employment.end_date == dt.date(2026, 6, 30)
        assert Employment.objects.count() == 1
        assert SalaryRecord.objects.count() == 1

    def test_ending_one_that_already_ended_is_a_form_error(self, hr_client):
        person = PersonFactory()
        employment = services.start_employment(
            person=person,
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
        )
        services.end_employment(employment=employment, end_date=dt.date(2026, 6, 30))

        response = hr_client.post(
            reverse(
                "people.EndEmploymentView",
                kwargs={"pk": person.pk, "employment_pk": employment.pk},
            ),
            {"end_date": "2026-07-31"},
        )
        assert response.status_code == 200
        assert "already ended" in response.content.decode()

    def test_an_employment_belonging_to_someone_else_is_a_404(self, hr_client):
        """The employment id is checked against the person in the URL."""
        somebody_elses = services.start_employment(
            person=PersonFactory(),
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
        )
        response = hr_client.post(
            reverse(
                "people.EndEmploymentView",
                kwargs={"pk": PersonFactory().pk, "employment_pk": somebody_elses.pk},
            ),
            {"end_date": "2026-06-30"},
        )
        assert response.status_code == 404


class TestChangingSalary:
    def _employment(self, with_salary=True):
        person = PersonFactory()
        return person, services.start_employment(
            person=person,
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
            annual_gross=Decimal("6000000") if with_salary else None,
        )

    def test_hr_can_change_it_and_the_old_record_is_closed_not_overwritten(self, hr_client):
        person, employment = self._employment()

        hr_client.post(
            reverse(
                "people.ChangeSalaryView",
                kwargs={"pk": person.pk, "employment_pk": employment.pk},
            ),
            {"annual_gross": "7200000", "effective_from": "2026-04-01"},
        )

        assert employment.salary_records.count() == 2
        assert employment.salary_records.current().get().annual_gross == Decimal("7200000")

    def test_the_first_salary_can_be_set_on_an_employment_that_had_none(self, hr_client):
        """No record to close - just one to open."""
        person, employment = self._employment(with_salary=False)

        hr_client.post(
            reverse(
                "people.ChangeSalaryView",
                kwargs={"pk": person.pk, "employment_pk": employment.pk},
            ),
            {"annual_gross": "5000000", "effective_from": "2026-01-01"},
        )

        record = employment.salary_records.get()
        assert record.annual_gross == Decimal("5000000")
        assert record.superseded_by is None

    def test_a_backdated_change_is_refused_as_a_form_error(self, hr_client):
        person, employment = self._employment()

        response = hr_client.post(
            reverse(
                "people.ChangeSalaryView",
                kwargs={"pk": person.pk, "employment_pk": employment.pk},
            ),
            {"annual_gross": "7200000", "effective_from": "2026-01-01"},
        )

        assert response.status_code == 200
        assert "must start after" in response.content.decode()
        assert employment.salary_records.count() == 1

    def test_a_salary_record_reads_as_an_amount_from_a_date(self):
        person, employment = self._employment()
        assert str(employment.salary_records.get()) == "6000000.00 from 2026-01-01"
