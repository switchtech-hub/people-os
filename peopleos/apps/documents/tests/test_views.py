"""What the "coming up" page shows."""

import datetime as dt

from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.documents import alerts
from peopleos.apps.documents.factories import DocumentFactory, DocumentTypeFactory
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

URL = "documents.UpcomingExpiryView"


def _three_kinds(today):
    """One of each, so the page has something of every sort to order."""
    permit_holder = PersonFactory(legal_name="Ada Example")
    EmploymentFactory(person=permit_holder, end_date=None, probation_end_date=None)
    DocumentFactory(
        person=permit_holder,
        expires_on=today + dt.timedelta(days=40),
        document_type=DocumentTypeFactory(name="Work permit", expires=True),
    )

    EmploymentFactory(
        person=PersonFactory(legal_name="Bola Example"),
        end_date=today + dt.timedelta(days=10),
        probation_end_date=None,
    )
    EmploymentFactory(
        person=PersonFactory(legal_name="Chidi Example"),
        end_date=None,
        probation_end_date=today + dt.timedelta(days=70),
    )


class TestWhatIsListed:
    def test_all_three_kinds_appear_together_in_date_order(self):
        """One page, not three. Somebody planning the month should not have to
        remember that contract ends live somewhere else."""
        today = dt.date(2026, 6, 1)
        _three_kinds(today)

        listed = alerts.upcoming(today=today)

        assert [d.person.display_name for d in listed] == ["Bola Example", "Ada Example", "Chidi Example"]
        assert [d.expires_on for d in listed] == [
            dt.date(2026, 6, 11),
            dt.date(2026, 7, 11),
            dt.date(2026, 8, 10),
        ]

    def test_nothing_beyond_the_horizon(self):
        today = dt.date(2026, 6, 1)
        EmploymentFactory(person=PersonFactory(), end_date=today + dt.timedelta(days=91))

        assert alerts.upcoming(today=today) == []

    def test_something_exactly_on_the_horizon_is_included(self):
        today = dt.date(2026, 6, 1)
        EmploymentFactory(person=PersonFactory(), end_date=today + dt.timedelta(days=90))

        assert len(alerts.upcoming(today=today)) == 1

    def test_the_page_renders_them(self, client):
        _three_kinds(dt.date.today())
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse(URL)).content.decode()

        assert "Work permit" in body
        assert "Probation decision due" in body
        assert "Fixed-term contract" in body

    def test_an_empty_list_says_so_rather_than_showing_a_bare_table(self, client):
        client.force_login(UserFactory(role=roles.HR))

        assert "Nothing due." in client.get(reverse(URL)).content.decode()


class TestItDoesNotGrowAQueryPerRow:
    def test_the_query_count_does_not_grow_with_the_number_of_people(self, client, django_assert_num_queries):
        """Three sources, a fixed number of queries. The acceptance criterion,
        and the thing that quietly stops being true the first time somebody adds
        an attribute lookup inside the loop."""
        today = dt.date.today()
        for index in range(3):
            person = PersonFactory(legal_name=f"Person {index}")
            EmploymentFactory(person=person, end_date=today + dt.timedelta(days=20))
            DocumentFactory(
                person=person,
                expires_on=today + dt.timedelta(days=30),
                document_type=DocumentTypeFactory(expires=True),
            )
        client.force_login(UserFactory(role=roles.HR))
        baseline = _count_queries(client)

        for index in range(3, 15):
            person = PersonFactory(legal_name=f"Person {index}")
            EmploymentFactory(person=person, end_date=today + dt.timedelta(days=20))
            DocumentFactory(
                person=person,
                expires_on=today + dt.timedelta(days=30),
                document_type=DocumentTypeFactory(expires=True),
            )

        assert _count_queries(client) == baseline


def _count_queries(client) -> int:
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(connection) as captured:
        assert client.get(reverse(URL)).status_code == 200
    return len(captured)


class TestItCanBeFound:
    def test_the_menu_offers_it_to_hr(self, client):
        """A page nobody can find is not a feature."""
        client.force_login(UserFactory(role=roles.HR))

        body = client.get(reverse("core.HomeView")).content.decode()

        assert f'href="{reverse(URL)}"' in body

    def test_the_menu_does_not_offer_it_to_somebody_who_would_be_refused(self, client):
        """Offering a link that answers 403 teaches people to distrust the menu."""
        client.force_login(UserFactory(role=roles.EMPLOYEE))

        body = client.get(reverse("core.HomeView")).content.decode()

        assert f'href="{reverse(URL)}"' not in body
