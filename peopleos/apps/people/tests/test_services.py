"""Employment operations.

These run inside a transaction because the failure they guard against is a
half-applied change - a salary record closed with nothing opened to replace it,
which reads as "paid nothing from today" and surfaces on a payslip.
"""

import datetime as dt
from decimal import Decimal

from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.core.models import Entity
from peopleos.apps.people import services
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory
from peopleos.apps.people.models import Employment, SalaryRecord

pytestmark = pytest.mark.django_db

JAN = dt.date(2026, 1, 1)
APR = dt.date(2026, 4, 1)
JUN_30 = dt.date(2026, 6, 30)


@pytest.fixture
def employer():
    return Entity.objects.get(code="CISD")


class TestStartEmployment:
    def test_it_takes_someone_on(self, employer):
        person = PersonFactory()
        employment = services.start_employment(
            person=person,
            employer=employer,
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
        )
        assert employment.is_current is True
        assert person.employments.count() == 1

    def test_it_can_record_the_opening_salary_at_the_same_time(self, employer):
        employment = services.start_employment(
            person=PersonFactory(),
            employer=employer,
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
            annual_gross=Decimal("6000000"),
        )
        salary = employment.salary_records.get()
        assert salary.effective_from == JAN
        assert salary.effective_to is None

    def test_a_second_current_employment_is_refused(self, employer):
        person = PersonFactory()
        services.start_employment(
            person=person, employer=employer, contract_type=ContractType.FULL_TIME, start_date=JAN
        )
        with pytest.raises(ValidationError) as exc:
            services.start_employment(
                person=person, employer=employer, contract_type=ContractType.FULL_TIME, start_date=APR
            )
        assert exc.value.code == "already_employed"

    def test_someone_may_be_re_employed_after_leaving(self, employer):
        """An intern becoming staff is two employments, not an edited one."""
        person = PersonFactory()
        first = services.start_employment(
            person=person, employer=employer, contract_type=ContractType.INTERN, start_date=JAN
        )
        services.end_employment(employment=first, end_date=JUN_30)

        second = services.start_employment(
            person=person,
            employer=employer,
            contract_type=ContractType.FULL_TIME,
            start_date=dt.date(2026, 7, 1),
        )

        assert person.employments.count() == 2
        assert person.employments.current().get() == second

    def test_the_group_cannot_employ_anyone(self):
        with pytest.raises(ValidationError) as exc:
            services.start_employment(
                person=PersonFactory(),
                employer=Entity.objects.get(code="GRP"),
                contract_type=ContractType.FULL_TIME,
                start_date=JAN,
            )
        assert exc.value.code == "not_a_legal_employer"

    def test_the_database_refuses_two_current_employments_even_without_the_service(self, employer):
        """Two overlapping employments would double someone in every headcount."""
        from django.db import IntegrityError

        person = PersonFactory()
        EmploymentFactory(person=person, employer=employer)
        with pytest.raises(IntegrityError):
            EmploymentFactory(person=person, employer=employer)


class TestEndEmployment:
    def test_it_records_the_last_day_and_deletes_nothing(self):
        employment = EmploymentFactory()
        services.end_employment(employment=employment, end_date=JUN_30, reason="Resigned")

        employment.refresh_from_db()
        assert employment.end_date == JUN_30
        assert employment.end_reason == "Resigned"
        assert Employment.objects.count() == 1

    def test_it_closes_the_salary_that_ran_with_it(self):
        employment = services.start_employment(
            person=PersonFactory(),
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
            annual_gross=Decimal("6000000"),
        )
        services.end_employment(employment=employment, end_date=JUN_30)

        assert employment.salary_records.get().effective_to == JUN_30
        assert employment.salary_records.current().count() == 0

    def test_ending_it_twice_is_refused(self):
        employment = EmploymentFactory()
        services.end_employment(employment=employment, end_date=JUN_30)
        with pytest.raises(ValidationError) as exc:
            services.end_employment(employment=employment, end_date=JUN_30)
        assert exc.value.code == "already_ended"

    def test_it_cannot_end_before_it_began(self):
        employment = EmploymentFactory(start_date=APR)
        with pytest.raises(ValidationError) as exc:
            services.end_employment(employment=employment, end_date=JAN)
        assert exc.value.code == "ends_before_it_starts"

    def test_the_salary_history_survives_the_person_leaving(self):
        """The questions asked after someone leaves are about what was true then."""
        employment = services.start_employment(
            person=PersonFactory(),
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
            annual_gross=Decimal("6000000"),
        )
        services.change_salary(employment=employment, annual_gross=Decimal("7200000"), effective_from=APR)
        services.end_employment(employment=employment, end_date=JUN_30)

        assert employment.salary_records.count() == 2
        assert employment.salary_records.as_of(dt.date(2026, 2, 1)).get().annual_gross == Decimal("6000000")


class TestChangeSalary:
    def _employment(self):
        return services.start_employment(
            person=PersonFactory(),
            employer=Entity.objects.get(code="CISD"),
            contract_type=ContractType.FULL_TIME,
            start_date=JAN,
            annual_gross=Decimal("6000000"),
        )

    def test_it_closes_the_old_record_and_opens_the_new_one(self):
        employment = self._employment()
        new = services.change_salary(employment=employment, annual_gross=Decimal("7200000"), effective_from=APR)

        old = employment.salary_records.exclude(pk=new.pk).get()
        assert old.effective_to == dt.date(2026, 3, 31)  # the day before, inclusive
        assert new.effective_from == APR
        assert new.effective_to is None

    def test_no_date_falls_in_both_records_or_in_neither(self):
        employment = self._employment()
        services.change_salary(employment=employment, annual_gross=Decimal("7200000"), effective_from=APR)

        for day in (dt.date(2026, 3, 31), APR):
            assert employment.salary_records.as_of(day).count() == 1

    def test_the_old_record_points_at_the_one_that_replaced_it(self):
        employment = self._employment()
        new = services.change_salary(employment=employment, annual_gross=Decimal("7200000"), effective_from=APR)
        assert employment.salary_records.get(superseded_by=new).annual_gross == Decimal("6000000")

    def test_a_new_salary_must_start_after_the_one_it_replaces(self):
        employment = self._employment()
        with pytest.raises(ValidationError) as exc:
            services.change_salary(employment=employment, annual_gross=Decimal("7200000"), effective_from=JAN)
        assert exc.value.code == "not_after_current"

    def test_it_cannot_start_before_the_employment(self):
        employment = self._employment()
        with pytest.raises(ValidationError) as exc:
            services.change_salary(
                employment=employment,
                annual_gross=Decimal("7200000"),
                effective_from=dt.date(2025, 12, 1),
            )
        assert exc.value.code == "before_employment"

    def test_an_ended_employment_cannot_have_its_salary_changed(self):
        employment = self._employment()
        services.end_employment(employment=employment, end_date=JUN_30)
        with pytest.raises(ValidationError) as exc:
            services.change_salary(
                employment=employment, annual_gross=Decimal("7200000"), effective_from=dt.date(2026, 8, 1)
            )
        assert exc.value.code == "employment_ended"

    def test_a_refused_change_leaves_the_old_record_open(self):
        """The half-applied case: closed with nothing to replace it."""
        employment = self._employment()
        with pytest.raises(ValidationError):
            services.change_salary(employment=employment, annual_gross=Decimal("7200000"), effective_from=JAN)

        assert employment.salary_records.current().count() == 1
        assert SalaryRecord.objects.count() == 1
