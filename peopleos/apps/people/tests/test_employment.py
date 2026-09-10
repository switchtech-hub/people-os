"""Employment and salary as records over time.

The effective-dating boundary set from docs/04-TESTING.md, applied to salary:
the answer to "what were we paying on this date" must be exactly one row on
every date the employment covers, and none outside it.
"""

import datetime as dt
from decimal import Decimal

import pytest

from peopleos.apps.core.models import Entity
from peopleos.apps.people.choices import ContractType
from peopleos.apps.people.factories import EmploymentFactory, SalaryRecordFactory
from peopleos.apps.people.models import Employment

pytestmark = pytest.mark.django_db

JAN = dt.date(2026, 1, 1)
MAR_31 = dt.date(2026, 3, 31)
APR = dt.date(2026, 4, 1)
JUN_30 = dt.date(2026, 6, 30)
AUG = dt.date(2026, 8, 1)


@pytest.fixture
def with_a_gap():
    """Jan-Mar at one rate, nothing in Apr-Jul, then Aug onward at another."""
    employment = EmploymentFactory(start_date=JAN)
    first = SalaryRecordFactory(
        employment=employment,
        annual_gross=Decimal("6000000"),
        effective_from=JAN,
        effective_to=MAR_31,
    )
    second = SalaryRecordFactory(employment=employment, annual_gross=Decimal("7200000"), effective_from=AUG)
    return employment, first, second


class TestSalaryBoundaries:
    def test_before_the_first_period_there_is_nothing(self, with_a_gap):
        employment, *_ = with_a_gap
        assert employment.salary_records.as_of(dt.date(2025, 12, 31)).count() == 0

    def test_the_day_a_period_opens_returns_that_period(self, with_a_gap):
        employment, first, _ = with_a_gap
        assert list(employment.salary_records.as_of(JAN)) == [first]

    def test_a_date_inside_a_period_returns_one_row(self, with_a_gap):
        employment, first, _ = with_a_gap
        assert list(employment.salary_records.as_of(dt.date(2026, 2, 14))) == [first]

    def test_the_day_a_period_closes_is_inclusive(self, with_a_gap):
        employment, first, _ = with_a_gap
        assert list(employment.salary_records.as_of(MAR_31)) == [first]

    def test_the_day_after_it_closes_returns_nothing(self, with_a_gap):
        employment, *_ = with_a_gap
        assert employment.salary_records.as_of(APR).count() == 0

    def test_a_date_in_the_gap_returns_nothing_and_does_not_crash(self, with_a_gap):
        employment, *_ = with_a_gap
        assert employment.salary_records.as_of(JUN_30).count() == 0

    def test_the_open_period_runs_indefinitely(self, with_a_gap):
        employment, _, second = with_a_gap
        assert list(employment.salary_records.as_of(dt.date(2030, 1, 1))) == [second]

    def test_current_returns_only_the_open_record(self, with_a_gap):
        employment, _, second = with_a_gap
        assert list(employment.salary_records.current()) == [second]


class TestSalaryOn:
    def test_it_answers_what_we_were_paying_on_a_date(self, with_a_gap):
        employment, first, second = with_a_gap
        assert employment.salary_on(dt.date(2026, 2, 1)) == first
        assert employment.salary_on(dt.date(2026, 9, 1)) == second

    def test_it_returns_none_for_a_date_nothing_covers(self, with_a_gap):
        employment, *_ = with_a_gap
        assert employment.salary_on(JUN_30) is None


class TestEmploymentBasics:
    def test_it_reads_as_person_at_employer(self):
        employment = EmploymentFactory()
        assert str(employment) == f"{employment.person} at {employment.employer}"

    def test_a_current_employment_has_no_end_date(self):
        assert EmploymentFactory().is_current is True

    def test_an_ended_one_is_not_current(self):
        assert EmploymentFactory(end_date=JUN_30).is_current is False

    @pytest.mark.parametrize(
        "contract_type,expected",
        [
            (ContractType.INTERN, True),
            (ContractType.NYSC, True),
            (ContractType.FULL_TIME, False),
            (ContractType.CONSULTANT, False),
        ],
    )
    def test_fixed_term_types_are_flagged(self, contract_type, expected):
        """Interns and corps members always run to a date somebody must chase."""
        assert EmploymentFactory(contract_type=contract_type).is_fixed_term is expected

    def test_the_person_and_employer_cannot_be_changed_after_the_fact(self):
        """Correcting who employed someone is a new employment, not an edit."""
        from peopleos.lib.models import ImmutableFieldError

        employment = EmploymentFactory()
        reloaded = Employment.objects.get(pk=employment.pk)
        reloaded.employer = Entity.objects.get(code="GX")
        with pytest.raises(ImmutableFieldError):
            reloaded.save()

    def test_the_database_refuses_an_end_date_before_the_start(self):
        from django.db import IntegrityError

        with pytest.raises(IntegrityError):
            EmploymentFactory(start_date=APR, end_date=JAN)


class TestEmploymentVisibility:
    def test_it_follows_the_visibility_of_the_person(self):
        from peopleos.apps.accounts import roles
        from peopleos.apps.accounts.factories import UserFactory

        EmploymentFactory()
        assert Employment.objects.visible_to(UserFactory(role=roles.HR)).count() == 1
        assert Employment.objects.visible_to(UserFactory(role=roles.EMPLOYEE)).count() == 0
