"""Person screens: rendering, query cost, and the audit trail they leave."""

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.accounts.models import AccessLog
from peopleos.apps.people.factories import ContactDetailFactory, PersonFactory
from peopleos.apps.people.models import Person

pytestmark = pytest.mark.django_db


class TestListView:
    def test_it_lists_people_by_name(self, client):
        PersonFactory(legal_name="Bola Example")
        PersonFactory(legal_name="Ada Example")
        client.force_login(UserFactory(role=roles.HR))

        response = client.get(reverse("people.PersonListView"))
        names = [p.legal_name for p in response.context["people"]]

        assert names == ["Ada Example", "Bola Example"]

    def test_the_query_count_does_not_grow_with_the_number_of_people(self, client):
        """A fixed number would pass an N+1 that happens to equal it."""
        client.force_login(UserFactory(role=roles.HR))
        for _ in range(3):
            ContactDetailFactory()

        with CaptureQueriesContext(connection) as small:
            client.get(reverse("people.PersonListView"))

        for _ in range(20):
            ContactDetailFactory()

        with CaptureQueriesContext(connection) as large:
            client.get(reverse("people.PersonListView"))

        assert Person.objects.count() == 23
        assert len(large) == len(small)

    def test_it_says_how_many_people_are_on_the_register(self, client):
        """The first version of this said "0 people" above twenty rows."""
        PersonFactory.create_batch(3)
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.PersonListView")).content.decode()
        assert "3 people on the register" in body

    def test_the_count_is_singular_for_one_person(self, client):
        user = UserFactory(role=roles.EMPLOYEE)
        PersonFactory(user=user)
        client.force_login(user)

        body = client.get(reverse("people.PersonListView")).content.decode()
        assert "1 person on the register" in body

    def test_the_count_covers_every_page_not_just_this_one(self, client):
        PersonFactory.create_batch(55)
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.PersonListView")).content.decode()
        assert "55 people on the register" in body

    def test_someone_who_has_left_is_still_listed_and_marked(self, client):
        PersonFactory(legal_name="Former Colleague", is_active=False)
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.PersonListView")).content.decode()
        assert "Former Colleague" in body
        assert "Left" in body


class TestDetailViewLeavesATrail:
    def test_opening_a_record_writes_one_access_log_row(self, client):
        person = PersonFactory()
        hr = UserFactory(role=roles.HR)
        client.force_login(hr)

        client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk}))

        entry = AccessLog.objects.for_object(person).get()
        assert entry.user == hr
        assert entry.view_name == "PersonDetailView"

    def test_opening_it_twice_leaves_two_rows(self, client):
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.HR))
        url = reverse("people.PersonDetailView", kwargs={"pk": person.pk})

        client.get(url)
        client.get(url)

        assert AccessLog.objects.for_object(person).count() == 2

    def test_a_refused_read_is_not_recorded_as_a_read(self, client):
        """Nothing was disclosed, so nothing belongs in the log."""
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk}))

        assert AccessLog.objects.for_object(person).count() == 0

    def test_hr_can_reach_the_log_for_one_person_from_their_page(self, client):
        person = PersonFactory()
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("people.PersonDetailView", kwargs={"pk": person.pk})).content.decode()

        assert f"type=people.person&amp;id={person.pk}" in body


class TestWriting:
    def test_hr_can_add_someone_to_the_register(self, client):
        client.force_login(UserFactory(role=roles.HR))

        client.post(
            reverse("people.PersonCreateView"),
            {"legal_name": "Ada Example", "preferred_name": "Ada", "gender": "F", "is_active": "on"},
        )

        person = Person.objects.get(legal_name="Ada Example")
        assert person.display_name == "Ada"

    def test_a_person_needs_a_legal_name(self, client):
        client.force_login(UserFactory(role=roles.HR))

        response = client.post(reverse("people.PersonCreateView"), {"legal_name": "", "gender": "F"})

        assert response.status_code == 200
        assert Person.objects.count() == 0

    def test_hr_can_correct_a_record(self, client):
        person = PersonFactory(legal_name="Ada Exmaple")
        client.force_login(UserFactory(role=roles.HR))

        client.post(
            reverse("people.PersonUpdateView", kwargs={"pk": person.pk}),
            {"legal_name": "Ada Example", "preferred_name": "Ada", "gender": "F", "is_active": "on"},
        )

        person.refresh_from_db()
        assert person.legal_name == "Ada Example"


class TestNavigation:
    def test_people_appears_in_the_sidebar_for_someone_who_may_see_it(self, client):
        client.force_login(UserFactory(role=roles.HR))
        body = client.get(reverse("core.HomeView")).content.decode()
        assert f'href="{reverse("people.PersonListView")}"' in body

    def test_the_register_appears_for_finance_but_holds_only_themselves(self, client):
        """Finance signs in as an employee too, and sees its own record like one.

        Matched on the exact href: /people/ is a prefix of /people/org-chart/,
        so a substring check would pass by accident.
        """
        user = UserFactory(role=roles.FINANCE)
        PersonFactory(user=user, legal_name="Ada Example")
        PersonFactory(legal_name="Somebody Else")
        client.force_login(user)

        body = client.get(reverse("core.HomeView")).content.decode()
        assert f'href="{reverse("people.PersonListView")}"' in body

        register = client.get(reverse("people.PersonListView")).content.decode()
        assert "Ada Example" in register
        assert "Somebody Else" not in register

    def test_the_reporting_structure_report_is_only_offered_to_hr_and_the_ed(self, client):
        for role, expected in (
            (roles.HR, True),
            (roles.EXECUTIVE_DIRECTOR, True),
            (roles.FINANCE, False),
            (roles.TEAM_LEAD, False),
            (roles.EMPLOYEE, False),
        ):
            client.force_login(UserFactory(role=role))
            body = client.get(reverse("core.HomeView")).content.decode()
            assert (f'href="{reverse("people.DataQualityView")}"' in body) is expected, role
