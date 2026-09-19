"""Contract ends and probation ends, through the same engine as documents.

Every date is written down. A test built on ``date.today()`` passes the day it
is written and fails sixty days later, in CI, with nobody having touched the
code - which is the failure this whole stage exists to prevent.
"""

import datetime as dt

from django.core import mail

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.documents import alerts
from peopleos.apps.documents.choices import ExpiryKind
from peopleos.apps.documents.models import ExpiryAlert
from peopleos.apps.people.factories import AssignmentFactory, EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

ENDS = dt.date(2026, 12, 31)
SIXTY_DAYS_BEFORE = dt.date(2026, 11, 1)
THIRTY_DAYS_BEFORE = dt.date(2026, 12, 1)


def _hr(email="hr@example.test"):
    return UserFactory(email=email, role=roles.HR)


class TestContractEnds:
    def test_a_fixed_term_nearing_its_end_warns(self):
        """A contract that ends without anyone noticing is not an administrative
        slip: the person keeps working and nobody knows what their status is."""
        _hr()
        EmploymentFactory(person=PersonFactory(legal_name="Ada Example"), end_date=ENDS)

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.emailed == 1
        assert "Ada Example" in mail.outbox[0].subject
        assert ExpiryAlert.objects.get().kind == ExpiryKind.CONTRACT_END

    def test_an_employment_with_no_end_date_raises_nothing_ever(self):
        """A permanent employment has no deadline. Not on the day it is created,
        not sixty days later, not at all."""
        _hr()
        EmploymentFactory(person=PersonFactory(), end_date=None, probation_end_date=None)

        for today in (dt.date(2026, 1, 1), SIXTY_DAYS_BEFORE, dt.date(2030, 1, 1)):
            assert alerts.send_expiry_alerts(today=today).emailed == 0

        assert mail.outbox == []

    def test_an_end_that_has_already_passed_raises_nothing(self):
        """Once the date is gone the employment is over and the person has left.

        This matters most on the first run after deployment: without it, day one
        is a wave of alerts about every fixed term the Group has ever had.
        """
        _hr()
        EmploymentFactory(person=PersonFactory(), end_date=dt.date(2026, 6, 30))

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.considered == 0
        assert mail.outbox == []

    def test_the_line_manager_is_told_as_well_as_hr(self):
        _hr("hr@example.test")
        manager = PersonFactory(user=UserFactory(email="manager@example.test", role=roles.TEAM_LEAD))
        person = PersonFactory()
        AssignmentFactory(person=person, reports_to=manager)
        EmploymentFactory(person=person, end_date=ENDS)

        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert sorted(mail.outbox[0].to) == ["hr@example.test", "manager@example.test"]

    def test_a_manager_with_no_login_is_simply_not_written_to(self):
        """Somebody can supervise without having an account yet."""
        _hr()
        person = PersonFactory()
        AssignmentFactory(person=person, reports_to=PersonFactory(user=None))
        EmploymentFactory(person=person, end_date=ENDS)

        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert mail.outbox[0].to == ["hr@example.test"]


class TestProbationEnds:
    def test_a_probation_end_warns_the_line_manager_and_hr(self):
        """The decision is the manager's to make, so a warning that goes only to
        HR is a warning sent to somebody who cannot act on it."""
        _hr("hr@example.test")
        manager = PersonFactory(user=UserFactory(email="manager@example.test", role=roles.TEAM_LEAD))
        person = PersonFactory()
        AssignmentFactory(person=person, reports_to=manager)
        EmploymentFactory(person=person, end_date=None, probation_end_date=ENDS)

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.emailed == 1
        assert sorted(mail.outbox[0].to) == ["hr@example.test", "manager@example.test"]
        assert ExpiryAlert.objects.get().kind == ExpiryKind.PROBATION_END

    def test_a_probation_that_has_passed_still_warns(self):
        """Unlike a contract end. A probation that goes by without a decision has
        in practice been passed, with nothing written down to say so - which is
        exactly the thing worth chasing."""
        _hr()
        EmploymentFactory(person=PersonFactory(), end_date=None, probation_end_date=dt.date(2026, 6, 30))

        assert alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE).emailed == 1

    def test_a_leaver_raises_no_probation_alert(self):
        _hr()
        EmploymentFactory(person=PersonFactory(), end_date=dt.date(2026, 6, 30), probation_end_date=dt.date(2026, 3, 1))

        assert alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE).considered == 0


class TestTwoDeadlinesOnOneRow:
    def test_a_contract_end_and_a_probation_end_both_warn(self):
        """They hang off the same Employment. Before `kind` existed, the first
        warning to be recorded occupied the only slot and silenced the other -
        which surfaces months later as "nobody told us about his probation",
        with nothing in the table to explain it.
        """
        _hr()
        EmploymentFactory(person=PersonFactory(), end_date=ENDS, probation_end_date=dt.date(2026, 12, 15))

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.emailed == 2
        assert set(ExpiryAlert.objects.values_list("kind", flat=True)) == {
            ExpiryKind.CONTRACT_END,
            ExpiryKind.PROBATION_END,
        }

    def test_the_database_allows_one_of_each_kind_and_no_more(self):
        from django.db import IntegrityError, transaction

        _hr()
        EmploymentFactory(person=PersonFactory(), end_date=ENDS, probation_end_date=dt.date(2026, 12, 15))
        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)
        existing = ExpiryAlert.objects.filter(kind=ExpiryKind.CONTRACT_END).first()

        with pytest.raises(IntegrityError), transaction.atomic():
            ExpiryAlert.objects.create(
                content_type=existing.content_type,
                object_id=existing.object_id,
                kind=existing.kind,
                threshold_days=existing.threshold_days,
                expires_on=existing.expires_on,
            )


class TestAddingAKindChangesNoSendingCode:
    def test_the_engine_only_knows_about_deadlines(self):
        """The acceptance criterion, as a test.

        A source is a function returning Deadlines. Everything that sends,
        records, deduplicates and handles failure is written once and shared, so
        a new kind cannot quietly get a worse version of any of it.
        """
        _hr()
        person = PersonFactory(legal_name="Ada Example")
        EmploymentFactory(person=person, end_date=None, probation_end_date=None)

        def a_fourth_kind(today):
            return [
                alerts.Deadline(
                    subject=person,
                    kind=ExpiryKind.DOCUMENT,
                    expires_on=ENDS,
                    about=person.display_name,
                    label="Something else entirely",
                    recipients=alerts.hr_recipients(),
                )
            ]

        original = alerts.SOURCES
        alerts.SOURCES = (a_fourth_kind,)
        try:
            run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)
        finally:
            alerts.SOURCES = original

        assert run.emailed == 1
        assert "Something else entirely" in mail.outbox[0].subject
        assert ExpiryAlert.objects.count() == 1


class TestSomebodySplitAcrossTwoEntities:
    def test_both_of_their_managers_are_told(self):
        """Telling only the first is telling the wrong one half the time.

        The obvious implementation takes `.first()` of their assignments, which
        is fine until somebody works across two entities - and the whole register
        is built around the fact that several do.
        """
        _hr("hr@example.test")
        first = PersonFactory(user=UserFactory(email="first@example.test", role=roles.TEAM_LEAD))
        second = PersonFactory(user=UserFactory(email="second@example.test", role=roles.TEAM_LEAD))
        person = PersonFactory()
        AssignmentFactory(person=person, reports_to=first, allocation_percentage=60)
        AssignmentFactory(person=person, reports_to=second, allocation_percentage=40)
        EmploymentFactory(person=person, end_date=None, probation_end_date=ENDS)

        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert sorted(mail.outbox[0].to) == [
            "first@example.test",
            "hr@example.test",
            "second@example.test",
        ]

    def test_the_lookup_costs_one_query_however_many_people(self, django_assert_num_queries):
        """It runs inside a command that will one day sweep everybody hourly."""
        people = [PersonFactory() for _ in range(10)]
        for person in people:
            AssignmentFactory(person=person, reports_to=PersonFactory(user=UserFactory()))

        with django_assert_num_queries(1):
            alerts.line_managers_for({p.pk for p in people})

    def test_one_manager_over_both_halves_is_told_once(self):
        """Somebody split across two entities under the same supervisor. Two
        assignments, one manager, one line in the To field - not two."""
        _hr("hr@example.test")
        manager = PersonFactory(user=UserFactory(email="manager@example.test", role=roles.TEAM_LEAD))
        person = PersonFactory()
        AssignmentFactory(person=person, reports_to=manager, allocation_percentage=60)
        AssignmentFactory(person=person, reports_to=manager, allocation_percentage=40)
        EmploymentFactory(person=person, end_date=None, probation_end_date=ENDS)

        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert sorted(mail.outbox[0].to) == ["hr@example.test", "manager@example.test"]
