"""Balances for a team, and the calendar.

The calendar is where a scoping mistake becomes visible. A colleague seeing that
somebody was away is ordinary; a colleague seeing that they took eight separate
single days of sick leave is not.
"""

import datetime as dt
from decimal import Decimal

from django.test.utils import CaptureQueriesContext
from django.urls import reverse

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.leave import balances, workflow
from peopleos.apps.leave.choices import LedgerEntryKind
from peopleos.apps.leave.factories import LeaveTypeFactory
from peopleos.apps.leave.models import LeaveLedgerEntry
from peopleos.apps.people.factories import AssignmentFactory, EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

JANUARY = dt.date(2026, 1, 1)
MONDAY = dt.date(2026, 6, 15)
FRIDAY = dt.date(2026, 6, 19)


@pytest.fixture(autouse=True)
def _an_empty_calendar():
    from peopleos.apps.leave.models import PublicHoliday

    PublicHoliday.objects.all().delete()


def _person_with(days, leave_type, manager=None, role=roles.EMPLOYEE):
    person = PersonFactory(user=UserFactory(role=role))
    EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
    AssignmentFactory(person=person, reports_to=manager)
    if days:
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal(days),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )
    return person


class TestTheArithmetic:
    def test_a_balance_is_the_sum_of_the_entries(self):
        leave_type = LeaveTypeFactory(name="Annual leave")
        person = _person_with("20.0", leave_type)
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("-5.5"),
            kind=LedgerEntryKind.TAKEN,
            effective_date=dt.date(2026, 3, 1),
        )

        found = balances.balances_for([person], on=dt.date(2026, 12, 31))

        assert found[person.pk][leave_type.pk] == Decimal("14.5")

    def test_nothing_later_than_the_date_asked_for_is_counted(self):
        leave_type = LeaveTypeFactory(name="Annual leave")
        person = _person_with("20.0", leave_type)
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("-5.0"),
            kind=LedgerEntryKind.TAKEN,
            effective_date=dt.date(2026, 8, 1),
        )

        found = balances.balances_for([person], on=dt.date(2026, 6, 30))

        assert found[person.pk][leave_type.pk] == Decimal("20.0")

    def test_somebody_with_nothing_shows_zero_rather_than_disappearing(self):
        """An empty table reads as a page still loading. Somebody with no days
        left needs to see that they have none."""
        leave_type = LeaveTypeFactory(name="Annual leave")
        person = _person_with(None, leave_type)

        rows = balances.balance_rows([person], on=dt.date(2026, 12, 31))

        assert len(rows) == 1
        assert rows[0]["days"] == Decimal("0.0")

    def test_nobody_asked_about_costs_no_query(self, django_assert_num_queries):
        with django_assert_num_queries(0):
            assert balances.balances_for([], on=JANUARY) == {}


class TestItDoesNotGrowAQueryPerPerson:
    def test_the_query_count_holds_as_people_are_added(self):
        """The obvious implementation asks once per person per leave type, which
        is fine for one person and is a hundred queries for a team."""
        from django.db import connection

        leave_type = LeaveTypeFactory(name="Annual leave")
        few = [_person_with("20.0", leave_type) for _ in range(2)]

        with CaptureQueriesContext(connection) as first:
            balances.balance_rows(few, on=dt.date(2026, 12, 31))

        many = few + [_person_with("20.0", leave_type) for _ in range(12)]

        with CaptureQueriesContext(connection) as second:
            balances.balance_rows(many, on=dt.date(2026, 12, 31))

        assert len(second) == len(first)

    def test_the_team_page_holds_too(self, client):
        from django.db import connection

        leave_type = LeaveTypeFactory(name="Annual leave")
        manager = PersonFactory(user=UserFactory(role=roles.HR))
        for _ in range(3):
            _person_with("20.0", leave_type, manager=manager)
        client.force_login(manager.user)
        url = reverse("leave.TeamBalancesView")

        with CaptureQueriesContext(connection) as first:
            assert client.get(url).status_code == 200

        for _ in range(10):
            _person_with("20.0", leave_type, manager=manager)

        with CaptureQueriesContext(connection) as second:
            assert client.get(url).status_code == 200

        assert len(second) == len(first)


class TestWhoSeesWhatOnTheCalendar:
    def _away(self, person, leave_type, manager):
        request = workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)
        workflow.approve(request=request, decided_by=manager)
        return request

    def test_the_kind_of_leave_is_never_shown(self, client):
        """Somebody being away is ordinary. Eight separate single days of sick
        leave is not, and a calendar is exactly where that leaks.

        The page reads from "today", so this one cannot use a fixed date - but
        "today plus seven days" is a Saturday one week in seven, and this test
        duly broke the day after it was written. It now asks the calendar for a
        day that is definitely a working day, which is the only honest way to
        write a relative date in this module.

        Everything about the dates themselves is pinned in
        `test_only_leave_in_the_window_appears`.
        """
        from django.utils import timezone

        from peopleos.apps.leave import calendar as cal

        sick = LeaveTypeFactory(name="Sick leave")
        manager = PersonFactory(user=UserFactory(role=roles.HR))
        person = _person_with("20.0", sick, manager=manager)
        soon = cal.add_working_days(timezone.localdate(), 5)
        request = workflow.submit(person=person, leave_type=sick, start=soon, end=soon)
        workflow.approve(request=request, decided_by=manager)
        client.force_login(manager.user)

        body = client.get(reverse("leave.TeamCalendarView")).content.decode()

        assert person.display_name in body
        assert "Sick leave" not in body

    def test_only_leave_in_the_window_appears(self):
        """Fixed dates, because a calendar tested against "today" passes the day
        it is written and goes quiet later - the one failure a calendar must not
        have."""
        leave_type = LeaveTypeFactory(name="Annual leave")
        manager = PersonFactory(user=UserFactory(role=roles.HR))
        person = _person_with("20.0", leave_type, manager=manager)
        self._away(person, leave_type, manager)

        inside = balances.away_between([person], dt.date(2026, 6, 1), dt.date(2026, 6, 30))
        before = balances.away_between([person], dt.date(2026, 1, 1), dt.date(2026, 1, 31))

        assert inside.count() == 1
        assert before.count() == 0

    def test_a_team_lead_sees_their_reports_and_not_their_peers(self):
        """Scope, on the function, with the dates pinned."""
        from peopleos.apps.people.models import Person

        leave_type = LeaveTypeFactory(name="Annual leave")
        hr = PersonFactory(user=UserFactory(role=roles.HR))
        lead = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        EmploymentFactory(person=lead, start_date=JANUARY, end_date=None)
        mine = _person_with("20.0", leave_type, manager=lead)
        theirs = _person_with("20.0", leave_type, manager=hr)
        self._away(mine, leave_type, lead)
        self._away(theirs, leave_type, hr)

        visible = balances.away_between(Person.objects.visible_to(lead.user), dt.date(2026, 6, 1), dt.date(2026, 6, 30))

        assert [r.person_id for r in visible] == [mine.pk]

    def test_only_approved_leave_appears(self):
        """A request nobody has decided is not a plan anybody can arrange cover
        around."""
        leave_type = LeaveTypeFactory(name="Annual leave")
        manager = PersonFactory(user=UserFactory(role=roles.HR))
        person = _person_with("20.0", leave_type, manager=manager)
        workflow.submit(person=person, leave_type=leave_type, start=MONDAY, end=FRIDAY)

        assert balances.away_between([person], dt.date(2026, 6, 1), dt.date(2026, 6, 30)).count() == 0


class TestMyBalanceView:
    URL = "leave.MyBalanceView"

    def test_an_employee_sees_their_own_balance_and_the_entries_behind_it(self, client):
        leave_type = LeaveTypeFactory(name="Annual leave")
        person = _person_with("20.0", leave_type)
        client.force_login(person.user)

        body = client.get(reverse(self.URL)).content.decode()

        assert "20.0" in body
        assert "Every day added and taken" in body

    def test_they_see_nobody_elses_entries(self, client):
        leave_type = LeaveTypeFactory(name="Annual leave")
        person = _person_with("20.0", leave_type)
        other = _person_with("99.0", leave_type)
        LeaveLedgerEntry.objects.filter(person=other).update(reason="somebody else's line")
        client.force_login(person.user)

        body = client.get(reverse(self.URL)).content.decode()

        assert "somebody else's line" not in body


class TestTeamBalancesView:
    URL = "leave.TeamBalancesView"

    def test_hr_sees_everybody(self, client):
        leave_type = LeaveTypeFactory(name="Annual leave")
        hr = PersonFactory(user=UserFactory(role=roles.HR))
        somebody = _person_with("20.0", leave_type)
        client.force_login(hr.user)

        body = client.get(reverse(self.URL)).content.decode()

        assert somebody.display_name in body

    def test_a_team_lead_sees_their_reports_and_not_their_peers(self, client):
        leave_type = LeaveTypeFactory(name="Annual leave")
        lead = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        hr = PersonFactory(user=UserFactory(role=roles.HR))
        mine = _person_with("20.0", leave_type, manager=lead)
        theirs = _person_with("20.0", leave_type, manager=hr)
        client.force_login(lead.user)

        body = client.get(reverse(self.URL)).content.decode()

        assert mine.display_name in body
        assert theirs.display_name not in body

    def test_somebody_split_across_two_entities_shows_for_both_managers(self, client):
        """The register is built around shared-service people existing, and a
        balance page that only one of their managers can see is a balance page
        that is wrong for the other."""
        leave_type = LeaveTypeFactory(name="Annual leave")
        first = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        second = PersonFactory(user=UserFactory(role=roles.TEAM_LEAD))
        person = PersonFactory(user=UserFactory(role=roles.EMPLOYEE))
        EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
        AssignmentFactory(person=person, reports_to=first, allocation_percentage=60)
        AssignmentFactory(person=person, reports_to=second, allocation_percentage=40)
        LeaveLedgerEntry.objects.create(
            person=person,
            leave_type=leave_type,
            days=Decimal("20.0"),
            kind=LedgerEntryKind.OPENING,
            effective_date=JANUARY,
        )

        for manager in (first, second):
            client.force_login(manager.user)
            assert person.display_name in client.get(reverse(self.URL)).content.decode()
