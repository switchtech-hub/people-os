"""The org chart, the data-quality report, and the scope that follows from them."""

import datetime as dt

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.core.models import Entity
from peopleos.apps.people import services
from peopleos.apps.people.factories import AssignmentFactory, PersonFactory
from peopleos.apps.people.models import Person

pytestmark = pytest.mark.django_db

JAN = dt.date(2026, 1, 1)


def _chain(depth: int):
    """A reporting line `depth` levels deep, returned top first."""
    people = [PersonFactory(legal_name=f"Level {i}") for i in range(depth)]
    for i, person in enumerate(people):
        AssignmentFactory(person=person, reports_to=people[i - 1] if i else None, effective_from=JAN)
    return people


class TestOrgChart:
    def test_it_renders_the_reporting_structure(self, client):
        top, middle, bottom = _chain(3)
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(reverse("people.OrgChartView"))
        body = response.content.decode()

        assert response.status_code == 200
        for person in (top, middle, bottom):
            assert person.legal_name in body

    def test_the_query_count_does_not_grow_with_the_depth(self, client):
        """Walking the reporting line in the database would cost a query per
        level, and the whole point is that you do not know the depth up front.
        """
        client.force_login(UserFactory(role=roles.HR))

        _chain(3)
        with CaptureQueriesContext(connection) as shallow:
            client.get(reverse("people.OrgChartView"))

        Person.objects.exclude(user__isnull=False).delete() if False else None
        _chain(6)
        with CaptureQueriesContext(connection) as deep:
            client.get(reverse("people.OrgChartView"))

        assert len(deep) == len(shallow)

    def test_someone_with_no_reporting_line_appears_at_the_top(self, client):
        orphan = PersonFactory(legal_name="Nobody Above Them")
        AssignmentFactory(person=orphan, reports_to=None)
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(reverse("people.OrgChartView"))
        assert [row["person"] for row in response.context["roots"]] == [orphan]

    def test_it_says_so_when_nobody_is_assigned(self, client):
        client.force_login(UserFactory(role=roles.HR))
        body = client.get(reverse("people.OrgChartView")).content.decode()
        assert "Nobody is assigned yet" in body


class TestDataQuality:
    def test_it_flags_a_missing_reporting_line(self, client):
        person = PersonFactory(legal_name="Unattached Person")
        AssignmentFactory(person=person, reports_to=None)
        client.force_login(UserFactory(role=roles.HR))

        kinds = [e["kind"] for e in client.get(reverse("people.DataQualityView")).context["exceptions"]]
        assert "no_reporting_line" in kinds

    def test_it_flags_a_reporting_line_that_crosses_an_entity(self):
        """Four do on the current roster. None is wrong; each was a decision."""
        supervisor = PersonFactory(legal_name="Cross Entity Lead")
        AssignmentFactory(person=supervisor, entity=Entity.objects.get(code="SW"))
        junior = PersonFactory(legal_name="Reports Across")
        AssignmentFactory(person=junior, entity=Entity.objects.get(code="CISD"), reports_to=supervisor)

        kinds = [e["kind"] for e in services.data_quality_exceptions()]
        assert "cross_entity_reporting" in kinds

    def test_it_does_not_flag_a_reporting_line_inside_one_entity(self):
        supervisor = PersonFactory()
        AssignmentFactory(person=supervisor, entity=Entity.objects.get(code="CISD"))
        AssignmentFactory(person=PersonFactory(), entity=Entity.objects.get(code="CISD"), reports_to=supervisor)

        kinds = [e["kind"] for e in services.data_quality_exceptions()]
        assert "cross_entity_reporting" not in kinds

    def test_it_flags_a_span_of_control_over_five(self):
        """One lead on the roster has six, three of them interns."""
        lead = PersonFactory(legal_name="Busy Lead")
        AssignmentFactory(person=lead)
        for _ in range(6):
            AssignmentFactory(person=PersonFactory(), reports_to=lead)

        exceptions = [e for e in services.data_quality_exceptions() if e["kind"] == "wide_span_of_control"]
        assert len(exceptions) == 1
        assert exceptions[0]["person"] == lead
        assert "6 people" in str(exceptions[0]["detail"])

    def test_five_reports_is_not_flagged(self):
        lead = PersonFactory()
        AssignmentFactory(person=lead)
        for _ in range(5):
            AssignmentFactory(person=PersonFactory(), reports_to=lead)

        kinds = [e["kind"] for e in services.data_quality_exceptions()]
        assert "wide_span_of_control" not in kinds

    def test_it_flags_someone_on_the_register_with_no_assignment(self):
        PersonFactory(legal_name="Not Assigned Anywhere")
        kinds = [e["kind"] for e in services.data_quality_exceptions()]
        assert "unassigned" in kinds

    def test_it_flags_an_allocation_that_does_not_total_100(self):
        """The service refuses these, but an import can still create them."""
        person = PersonFactory()
        AssignmentFactory(person=person, allocation_percentage=60)

        exceptions = [e for e in services.data_quality_exceptions() if e["kind"] == "allocation_not_100"]
        assert exceptions and exceptions[0]["person"] == person

    def test_every_exception_links_to_the_record(self, client):
        person = PersonFactory(legal_name="Unattached Person")
        AssignmentFactory(person=person, reports_to=None)
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.DataQualityView")).content.decode()
        assert reverse("people.PersonDetailView", kwargs={"pk": person.pk}) in body

    def test_it_says_grades_are_not_available_yet(self, client):
        client.force_login(UserFactory(role=roles.HR))
        body = client.get(reverse("people.DataQualityView")).content.decode()
        assert "Stage 8" in body


class TestScopeNowFollowsTheStructure:
    def test_a_team_lead_sees_their_direct_reports(self):
        """Their scope follows the reporting line, not the entity - because
        reporting lines cross entities."""
        user = UserFactory(role=roles.TEAM_LEAD)
        lead = PersonFactory(user=user)
        AssignmentFactory(person=lead, entity=Entity.objects.get(code="SW"))
        report = PersonFactory(legal_name="Their Report")
        AssignmentFactory(person=report, entity=Entity.objects.get(code="CISD"), reports_to=lead)
        PersonFactory(legal_name="Nothing To Do With Them")

        visible = set(Person.objects.visible_to(user))
        assert visible == {lead, report}

    def test_hr_sees_people_in_the_entities_they_can_reach(self):
        user = UserFactory(role=roles.HR)
        assigned = PersonFactory(legal_name="Assigned Person")
        AssignmentFactory(person=assigned)

        assert assigned in Person.objects.visible_to(user)

    def test_hr_still_sees_someone_not_yet_assigned_anywhere(self):
        """Otherwise the person you just added is invisible to you."""
        user = UserFactory(role=roles.HR)
        fresh = PersonFactory(legal_name="Just Added")

        assert fresh in Person.objects.visible_to(user)

    def test_an_employee_still_sees_only_themselves(self):
        user = UserFactory(role=roles.EMPLOYEE)
        me = PersonFactory(user=user)
        AssignmentFactory(person=me)
        AssignmentFactory(person=PersonFactory())

        assert list(Person.objects.visible_to(user)) == [me]

    def test_a_team_lead_loses_sight_of_someone_reassigned_away(self):
        user = UserFactory(role=roles.TEAM_LEAD)
        lead = PersonFactory(user=user)
        AssignmentFactory(person=lead)
        report = PersonFactory()
        AssignmentFactory(person=report, reports_to=lead, effective_from=JAN)

        assert report in Person.objects.visible_to(user)

        services.set_assignments(
            person=report,
            allocations=[{"entity": Entity.objects.get(code="GX"), "percentage": 100}],
            effective_from=dt.date(2026, 6, 1),
        )
        assert report not in Person.objects.visible_to(user)
