"""Setting assignments through the screen, and the helpers the chart needs."""

import datetime as dt

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.core.models import Department, Entity
from peopleos.apps.people import services
from peopleos.apps.people.factories import AssignmentFactory, PersonFactory
from peopleos.apps.people.models import Assignment
from peopleos.apps.people.templatetags.people_tags import dict_get

pytestmark = pytest.mark.django_db


@pytest.fixture
def hr_client(client):
    client.force_login(UserFactory(role=roles.HR))
    return client


def _post(client, person, rows, effective_from="2026-04-01"):
    data = {
        "effective_from": effective_from,
        "form-TOTAL_FORMS": str(len(rows)),
        "form-INITIAL_FORMS": "0",
        "form-MIN_NUM_FORMS": "0",
        "form-MAX_NUM_FORMS": "5",
    }
    for i, row in enumerate(rows):
        for key, value in row.items():
            data[f"form-{i}-{key}"] = value
    return client.post(reverse("people.SetAssignmentsView", kwargs={"pk": person.pk}), data)


class TestSettingAssignmentsThroughTheScreen:
    def test_the_form_offers_entities_departments_and_people(self, hr_client):
        response = hr_client.get(reverse("people.SetAssignmentsView", kwargs={"pk": PersonFactory().pk}))
        allocation = response.context["formset"].forms[0]

        assert allocation.fields["entity"].queryset.count() == 4  # the Group included
        assert allocation.fields["department"].queryset.count() >= 8
        assert response.status_code == 200

    def test_hr_can_split_someone_across_two_entities(self, hr_client):
        person = PersonFactory()
        gx, sw = Entity.objects.get(code="GX"), Entity.objects.get(code="SW")

        _post(
            hr_client,
            person,
            [
                {"entity": str(gx.pk), "percentage": "60"},
                {"entity": str(sw.pk), "percentage": "40"},
            ],
        )

        assert {a.entity.code: a.allocation_percentage for a in person.assignments.current()} == {
            "GX": 60,
            "SW": 40,
        }

    def test_shares_that_do_not_total_100_are_refused_with_the_figure(self, hr_client):
        person = PersonFactory()
        gx, sw = Entity.objects.get(code="GX"), Entity.objects.get(code="SW")

        response = _post(
            hr_client,
            person,
            [
                {"entity": str(gx.pk), "percentage": "60"},
                {"entity": str(sw.pk), "percentage": "50"},
            ],
        )

        assert response.status_code == 200
        assert "come to 110" in response.content.decode()
        assert Assignment.objects.count() == 0

    def test_an_empty_set_is_refused(self, hr_client):
        response = _post(hr_client, PersonFactory(), [])
        assert response.status_code == 200
        assert "at least one assignment" in response.content.decode()

    def test_blank_rows_are_refused_field_by_field(self, hr_client):
        """The extra rows carry an initial allocation, so an untouched one is not
        "empty" to Django - it is incomplete. The user gets the missing fields
        named rather than a single message about the total, which is the more
        useful of the two.
        """
        response = _post(hr_client, PersonFactory(), [{}, {}])
        formset = response.context["formset"]

        assert response.status_code == 200
        assert formset.is_valid() is False
        assert "entity" in formset.forms[0].errors
        assert "percentage" in formset.forms[0].errors
        assert Assignment.objects.count() == 0

    def test_a_department_and_reporting_line_are_recorded(self, hr_client):
        person = PersonFactory()
        lead = PersonFactory(legal_name="Their Lead")
        department = Department.objects.get(name="Research & Data")

        _post(
            hr_client,
            person,
            [
                {
                    "entity": str(Entity.objects.get(code="CISD").pk),
                    "department": str(department.pk),
                    "reports_to": str(lead.pk),
                    "percentage": "100",
                }
            ],
        )

        assignment = person.assignments.current().get()
        assert assignment.department == department
        assert assignment.reports_to == lead

    def test_a_refusal_from_the_service_is_shown_rather_than_raised(self, hr_client):
        """Replacing with a date before the current set is a message, not a 500."""
        person = PersonFactory()
        services.set_assignments(
            person=person,
            allocations=[{"entity": Entity.objects.get(code="CISD"), "percentage": 100}],
            effective_from=dt.date(2026, 6, 1),
        )

        response = _post(
            hr_client,
            person,
            [{"entity": str(Entity.objects.get(code="GX").pk), "percentage": "100"}],
            effective_from="2026-04-01",
        )

        assert response.status_code == 200
        assert "must start after" in response.content.decode()
        assert person.assignments.current().get().entity.code == "CISD"

    def test_a_bad_date_is_a_form_error(self, hr_client):
        response = _post(
            hr_client,
            PersonFactory(),
            [{"entity": str(Entity.objects.get(code="CISD").pk), "percentage": "100"}],
            effective_from="not-a-date",
        )
        assert response.status_code == 200
        assert Assignment.objects.count() == 0


class TestPersonPageShowsAssignments:
    def test_the_record_lists_assignments_and_direct_reports(self, hr_client):
        lead = PersonFactory(legal_name="The Lead")
        AssignmentFactory(person=lead, entity=Entity.objects.get(code="SW"))
        report = PersonFactory(legal_name="Their Report")
        AssignmentFactory(person=report, reports_to=lead)

        body = hr_client.get(reverse("people.PersonDetailView", kwargs={"pk": lead.pk})).content.decode()

        assert "Assignments" in body
        assert "Direct reports" in body
        assert "Their Report" in body

    def test_a_missing_reporting_line_is_flagged_on_the_record(self, hr_client):
        person = PersonFactory()
        AssignmentFactory(person=person, reports_to=None)

        body = hr_client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()
        assert "no reporting line" in body


class TestDictGet:
    def test_it_looks_a_key_up(self):
        assert dict_get({"a": 1}, "a") == 1

    def test_a_missing_key_is_none(self):
        assert dict_get({}, "a") is None

    def test_something_that_is_not_a_dict_is_none(self):
        """Templates fail silently; returning None keeps that true."""
        assert dict_get("not a dict", "a") is None


class TestAssignmentVisibility:
    def test_it_follows_the_visibility_of_the_person(self):
        AssignmentFactory()
        assert Assignment.objects.visible_to(UserFactory(role=roles.HR)).count() == 1
        assert Assignment.objects.visible_to(UserFactory(role=roles.EMPLOYEE)).count() == 0


class TestAssignmentValidation:
    def test_an_assignment_with_a_different_supervisor_validates(self):
        """The self-reporting guard must not refuse an ordinary reporting line."""
        AssignmentFactory(person=PersonFactory(), reports_to=PersonFactory()).clean()

    def test_an_assignment_with_no_supervisor_validates(self):
        AssignmentFactory(reports_to=None).clean()
