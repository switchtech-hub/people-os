"""Assignments: where work goes, and who it reports to."""

import datetime as dt

from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.core.models import Department, Entity
from peopleos.apps.people import services
from peopleos.apps.people.factories import AssignmentFactory, PersonFactory
from peopleos.apps.people.models import Assignment

pytestmark = pytest.mark.django_db

JAN = dt.date(2026, 1, 1)
MAR_31 = dt.date(2026, 3, 31)
APR = dt.date(2026, 4, 1)


@pytest.fixture
def entities():
    return {code: Entity.objects.get(code=code) for code in ("CISD", "GX", "SW", "GRP")}


class TestSettingAssignments:
    def test_a_person_may_be_assigned_across_two_entities(self, entities):
        """Four people on the roster straddle entities; the prototype could only
        express that by duplicating them into two lists."""
        person = PersonFactory()
        services.set_assignments(
            person=person,
            allocations=[
                {"entity": entities["GX"], "percentage": 60},
                {"entity": entities["SW"], "percentage": 40},
            ],
            effective_from=JAN,
        )

        current = person.assignments.current()
        assert current.count() == 2
        assert {a.entity.code: a.allocation_percentage for a in current} == {"GX": 60, "SW": 40}

    def test_shares_that_do_not_total_100_are_refused_with_the_figure(self, entities):
        with pytest.raises(ValidationError) as exc:
            services.set_assignments(
                person=PersonFactory(),
                allocations=[
                    {"entity": entities["GX"], "percentage": 60},
                    {"entity": entities["SW"], "percentage": 50},
                ],
                effective_from=JAN,
            )
        assert exc.value.code == "allocations_not_100"
        assert "110" in str(exc.value)

    def test_an_empty_set_is_refused(self):
        with pytest.raises(ValidationError) as exc:
            services.set_assignments(person=PersonFactory(), allocations=[], effective_from=JAN)
        assert exc.value.code == "no_allocations"

    def test_the_same_entity_twice_is_refused(self, entities):
        with pytest.raises(ValidationError) as exc:
            services.set_assignments(
                person=PersonFactory(),
                allocations=[
                    {"entity": entities["GX"], "percentage": 50},
                    {"entity": entities["GX"], "percentage": 50},
                ],
                effective_from=JAN,
            )
        assert exc.value.code == "duplicate_entity"

    def test_somebody_cannot_report_to_themselves(self, entities):
        person = PersonFactory()
        with pytest.raises(ValidationError) as exc:
            services.set_assignments(
                person=person,
                allocations=[{"entity": entities["CISD"], "percentage": 100, "reports_to": person}],
                effective_from=JAN,
            )
        assert exc.value.code == "self_reporting"

    def test_work_may_be_assigned_to_the_group_even_though_it_employs_nobody(self, entities):
        """The Executive Director's work is group-level; his employment is not."""
        person = PersonFactory()
        services.set_assignments(
            person=person,
            allocations=[{"entity": entities["GRP"], "percentage": 100}],
            effective_from=JAN,
        )
        assert person.assignments.current().get().entity.code == "GRP"


class TestReplacingAssignments:
    def test_the_previous_set_is_closed_the_day_before_the_new_one_begins(self, entities):
        person = PersonFactory()
        services.set_assignments(
            person=person,
            allocations=[{"entity": entities["CISD"], "percentage": 100}],
            effective_from=JAN,
        )
        services.set_assignments(
            person=person,
            allocations=[
                {"entity": entities["GX"], "percentage": 70},
                {"entity": entities["SW"], "percentage": 30},
            ],
            effective_from=APR,
        )

        assert person.assignments.count() == 3
        assert person.assignments.as_of(MAR_31).count() == 1
        assert person.assignments.as_of(APR).count() == 2

    def test_no_date_falls_in_both_sets_or_in_neither(self, entities):
        person = PersonFactory()
        services.set_assignments(
            person=person, allocations=[{"entity": entities["CISD"], "percentage": 100}], effective_from=JAN
        )
        services.set_assignments(
            person=person, allocations=[{"entity": entities["GX"], "percentage": 100}], effective_from=APR
        )

        for day in (MAR_31, APR):
            assert person.assignments.as_of(day).count() == 1

    def test_a_replacement_must_start_after_the_set_it_replaces(self, entities):
        person = PersonFactory()
        services.set_assignments(
            person=person, allocations=[{"entity": entities["CISD"], "percentage": 100}], effective_from=APR
        )
        with pytest.raises(ValidationError) as exc:
            services.set_assignments(
                person=person, allocations=[{"entity": entities["GX"], "percentage": 100}], effective_from=JAN
            )
        assert exc.value.code == "not_after_current"

    def test_a_refused_replacement_leaves_the_old_set_open(self, entities):
        person = PersonFactory()
        services.set_assignments(
            person=person, allocations=[{"entity": entities["CISD"], "percentage": 100}], effective_from=JAN
        )
        with pytest.raises(ValidationError):
            services.set_assignments(
                person=person,
                allocations=[{"entity": entities["GX"], "percentage": 60}],
                effective_from=APR,
            )

        assert person.assignments.current().count() == 1
        assert Assignment.objects.count() == 1


class TestAssignmentBasics:
    def test_it_reads_as_person_entity_and_share(self, entities):
        assignment = AssignmentFactory(
            person=PersonFactory(legal_name="Ada Example"), entity=entities["GX"], allocation_percentage=60
        )
        assert str(assignment) == "Ada Example · GX Media House (60%)"

    def test_the_reporting_line_is_a_foreign_key_not_a_name(self):
        lead = PersonFactory(legal_name="Team Lead")
        assignment = AssignmentFactory(reports_to=lead)
        assert assignment.reports_to == lead
        assert lead.direct_reports.count() == 1

    def test_a_department_is_optional(self):
        assert AssignmentFactory(department=None).department is None

    def test_a_department_may_be_recorded(self):
        department = Department.objects.get(name="Research & Data")
        assert AssignmentFactory(department=department).department == department

    def test_self_reporting_is_refused_on_validation(self):
        person = PersonFactory()
        assignment = AssignmentFactory.build(person=person, reports_to=person)
        with pytest.raises(ValidationError) as exc:
            assignment.clean()
        assert "reports_to" in exc.value.error_dict

    def test_the_database_refuses_a_share_over_100(self):
        from django.db import IntegrityError

        with pytest.raises(IntegrityError):
            AssignmentFactory(allocation_percentage=150)
