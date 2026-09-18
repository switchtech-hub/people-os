"""The expiry alert engine.

Every date here is written down. A test built on ``date.today()`` passes on the
day it is written and fails sixty days later, in CI, with nobody having touched
the code - which is exactly the failure mode this step exists to avoid, so it
would be a poor way to test it.
"""

import datetime as dt

from django.core import mail
from django.test import override_settings

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.documents import alerts
from peopleos.apps.documents.factories import DocumentFactory, DocumentTypeFactory
from peopleos.apps.documents.models import ExpiryAlert
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

#: The expiry every test counts back from. Chosen, not derived.
EXPIRY = dt.date(2026, 12, 31)

#: EXPIRY minus each threshold, worked out once by hand so the tests do not
#: reimplement the thing they are testing.
SIXTY_DAYS_BEFORE = dt.date(2026, 11, 1)
THIRTY_DAYS_BEFORE = dt.date(2026, 12, 1)
SEVEN_DAYS_BEFORE = dt.date(2026, 12, 24)


def _employed_person():
    """Somebody still on the register. A leaver raises nothing."""
    person = PersonFactory()
    EmploymentFactory(person=person, end_date=None)
    return person


def _document(**kwargs):
    kwargs.setdefault("person", _employed_person())
    kwargs.setdefault("expires_on", EXPIRY)
    kwargs.setdefault("document_type", DocumentTypeFactory(expires=True))
    return DocumentFactory(**kwargs)


def _hr(email="hr@example.test"):
    return UserFactory(email=email, role=roles.HR)


class TestWhenAWarningIsOwed:
    def test_nothing_before_the_first_threshold(self):
        _hr()
        _document()

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE - dt.timedelta(days=1))

        assert run.emailed == 0
        assert mail.outbox == []

    def test_on_the_day_the_threshold_falls(self):
        _hr()
        _document()

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.emailed == 1
        assert len(mail.outbox) == 1

    def test_the_day_after_the_threshold_still_fires(self):
        """The bug this whole step exists to avoid.

        `days_until_expiry == 60` fires only if something ran on exactly that
        day. A deploy, an outage or a skipped hour and the warning does not
        arrive late - it never arrives, and the first anybody knows is the day
        the document expired.
        """
        _hr()
        _document()

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE + dt.timedelta(days=5))

        assert run.emailed == 1

    def test_a_document_that_has_already_expired_still_warns(self):
        """Somebody has to be told, and "it expired last week" is the most
        urgent version of the message, not a reason to go quiet."""
        _hr()
        _document()

        run = alerts.send_expiry_alerts(today=EXPIRY + dt.timedelta(days=3))

        assert run.emailed == 1
        assert "That date has passed." in mail.outbox[0].body


class TestRunningItAgain:
    def test_twice_in_a_day_sends_once(self):
        _hr()
        _document()

        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)
        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.emailed == 0
        assert len(mail.outbox) == 1

    def test_every_hour_for_a_week_sends_once(self):
        """What the scheduler will actually do."""
        _hr()
        _document()

        for day in range(7):
            for _hour in range(24):
                alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE + dt.timedelta(days=day))

        assert len(mail.outbox) == 1

    def test_the_next_threshold_warns_again(self):
        """Once each, not once ever. Thirty days out is new information."""
        _hr()
        _document()

        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)
        alerts.send_expiry_alerts(today=THIRTY_DAYS_BEFORE)
        alerts.send_expiry_alerts(today=SEVEN_DAYS_BEFORE)

        assert len(mail.outbox) == 3
        assert set(ExpiryAlert.objects.values_list("threshold_days", flat=True)) == {60, 30, 7}

    def test_the_database_refuses_a_second_row_at_the_same_threshold(self):
        """Belt and braces: not a convention in the code that somebody can
        route around later, a constraint the database enforces."""
        from django.db import IntegrityError, transaction

        _hr()
        _document()
        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)
        existing = ExpiryAlert.objects.first()

        with pytest.raises(IntegrityError), transaction.atomic():
            ExpiryAlert.objects.create(
                content_type=existing.content_type,
                object_id=existing.object_id,
                threshold_days=existing.threshold_days,
                expires_on=existing.expires_on,
            )


class TestCatchingUp:
    def test_a_document_filed_late_gets_one_email_not_three(self):
        """Filed a week before it expires: sixty, thirty and seven are all owed
        at once. Three emails about one document is how somebody learns to
        filter the sender."""
        _hr()
        _document()

        run = alerts.send_expiry_alerts(today=SEVEN_DAYS_BEFORE)

        assert len(mail.outbox) == 1
        assert run.recorded == 3

    def test_the_one_email_is_the_most_urgent_threshold(self):
        _hr()
        _document()

        alerts.send_expiry_alerts(today=SEVEN_DAYS_BEFORE)

        emailed = ExpiryAlert.objects.filter(emailed=True)
        assert emailed.count() == 1
        assert emailed.get().threshold_days == 7

    def test_the_overtaken_thresholds_are_recorded_so_they_do_not_resurface(self):
        _hr()
        _document()
        alerts.send_expiry_alerts(today=SEVEN_DAYS_BEFORE)
        mail.outbox.clear()

        alerts.send_expiry_alerts(today=SEVEN_DAYS_BEFORE + dt.timedelta(days=1))

        assert mail.outbox == []
        assert ExpiryAlert.objects.filter(emailed=False).count() == 2


class TestWhatIsDeliberatelySilent:
    def test_a_superseded_document_raises_nothing(self):
        """The replacement is the live document. Warning about the one it
        replaced is warning about the past."""
        from peopleos.apps.documents import services

        _hr()
        person = _employed_person()
        old = _document(person=person)
        new = _document(person=person, expires_on=dt.date(2027, 12, 31))
        services.supersede(old=old, new=new)

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.considered == 1
        assert mail.outbox == []

    def test_somebody_who_has_left_raises_nothing(self):
        """Their passport expiring is not the Group's business, and a stream of
        alerts about leavers is how a real one gets missed."""
        _hr()
        person = PersonFactory()
        EmploymentFactory(person=person, end_date=dt.date(2026, 6, 30))
        _document(person=person)

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.considered == 0
        assert mail.outbox == []

    def test_a_document_with_no_expiry_raises_nothing(self):
        """A degree certificate does not expire. There is nothing to count to."""
        _hr()
        _document(expires_on=None, document_type=DocumentTypeFactory(expires=False))

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.considered == 0

    def test_a_person_with_no_employment_at_all_raises_nothing(self):
        """On the register but never employed - a joiner half set up.

        This caught a real bug. `filter(person__employments__end_date__isnull=True)`
        reads as "has an employment that has not ended" and is not: Django turns
        it into a LEFT JOIN, so it matches when there is no employment either.
        """
        _hr()
        _document(person=PersonFactory())

        assert alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE).considered == 0


class TestWhenTheMailFails:
    def test_nothing_is_recorded_so_the_next_run_tries_again(self, monkeypatch):
        """Recording first and emailing second would turn one unreachable mail
        server into a warning that never arrives and looks, in the table, as
        though it did."""
        _hr()
        _document()

        def explode(*args, **kwargs):
            raise OSError("the mail server is not answering")

        monkeypatch.setattr(alerts, "send_mail", explode)
        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.failed == 1
        assert run.emailed == 0
        assert ExpiryAlert.objects.count() == 0

        # The mail server comes back.
        monkeypatch.undo()
        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.emailed == 1
        assert len(mail.outbox) == 1

    def test_a_failure_for_one_document_does_not_stop_the_others(self):
        """One bad address must not silence every other warning in the run."""
        _hr()
        _document()
        _document()
        calls = {"n": 0}
        real = alerts.send_mail

        def explode_once(*args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("transient")
            return real(*args, **kwargs)

        alerts.send_mail = explode_once
        try:
            run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)
        finally:
            alerts.send_mail = real

        assert run.failed == 1
        assert run.emailed == 1


class TestConfiguration:
    def test_the_thresholds_are_settings(self):
        assert alerts.thresholds() == (60, 30, 7)

        with override_settings(DOCUMENT_EXPIRY_ALERT_DAYS=[90, 14]):
            assert alerts.thresholds() == (90, 14)

    @override_settings(DOCUMENT_EXPIRY_ALERT_DAYS=[90])
    def test_changing_them_needs_no_code_change(self):
        _hr()
        _document()

        # 90 days before 31 December 2026 is 2 October, worked out by hand.
        assert alerts.send_expiry_alerts(today=dt.date(2026, 10, 1)).emailed == 0
        assert alerts.send_expiry_alerts(today=dt.date(2026, 10, 2)).emailed == 1

    def test_duplicates_and_disorder_in_the_setting_are_tolerated(self):
        with override_settings(DOCUMENT_EXPIRY_ALERT_DAYS=[7, 60, 7, 30]):
            assert alerts.thresholds() == (60, 30, 7)


class TestWhoIsTold:
    def test_everybody_in_hr(self):
        _hr("first@example.test")
        _hr("second@example.test")
        UserFactory(email="employee@example.test", role=roles.EMPLOYEE)
        _document()

        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert sorted(mail.outbox[0].to) == ["first@example.test", "second@example.test"]

    def test_a_suspended_hr_account_is_not_written_to(self):
        _hr("active@example.test")
        UserFactory(email="gone@example.test", role=roles.HR, is_active=False)
        _document()

        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert mail.outbox[0].to == ["active@example.test"]

    def test_nobody_in_hr_means_nothing_is_recorded_either(self):
        """Otherwise the warning is marked as handled and never sent again."""
        _document()

        run = alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert run.skipped_no_recipient == 1
        assert ExpiryAlert.objects.count() == 0
        assert mail.outbox == []


class TestTheEmailItself:
    def test_it_says_what_expires_when_and_how_long_is_left(self):
        _hr()
        document = _document()

        alerts.send_expiry_alerts(today=THIRTY_DAYS_BEFORE)
        message = mail.outbox[0]

        assert document.document_type.name in message.subject
        assert document.person.display_name in message.subject
        assert "31 December 2026" in message.body
        assert "30 days away" in message.body

    def test_one_day_left_reads_as_one_day(self):
        """Nobody should ever receive "1 days"."""
        _hr()
        _document()

        alerts.send_expiry_alerts(today=EXPIRY - dt.timedelta(days=1))

        assert "1 day away" in mail.outbox[0].body

    def test_it_never_names_the_file(self):
        """A filename can name a disciplinary process, and this goes to a
        mailbox, through a relay, into somebody's archive."""
        _hr()
        _document()

        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert "filed.pdf" not in mail.outbox[0].body
        assert "filed.pdf" not in mail.outbox[0].subject


class TestTheRecordItself:
    def test_it_reads_as_a_threshold_and_a_date_and_nothing_else(self):
        """It reaches logs and the admin. A person's name and a document type
        together say more about somebody than a log line should."""
        _hr()
        document = _document()
        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        text = str(ExpiryAlert.objects.get(emailed=True))

        assert text == "a document expiring: 60-day warning, 2026-12-31"
        assert document.person.display_name not in text

    def test_it_cannot_be_deleted(self):
        """Deleting one would send the same warning again, and would erase the
        evidence that somebody was told."""
        _hr()
        _document()
        alerts.send_expiry_alerts(today=SIXTY_DAYS_BEFORE)

        assert ExpiryAlert.objects.first().can_be_deleted() is False
