"""The command wrapper: what it prints, and what it refuses to do by accident."""

import datetime as dt
from io import StringIO

from django.core import mail
from django.core.management import call_command

import pytest

from peopleos.apps.accounts import roles
from peopleos.apps.accounts.factories import UserFactory
from peopleos.apps.documents.factories import DocumentFactory, DocumentTypeFactory
from peopleos.apps.documents.models import ExpiryAlert
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

EXPIRY = dt.date(2026, 12, 31)
SIXTY_DAYS_BEFORE = dt.date(2026, 11, 1)


def _setup():
    UserFactory(email="hr@example.test", role=roles.HR)
    person = PersonFactory(legal_name="Ada Example")
    EmploymentFactory(person=person, end_date=None)
    return DocumentFactory(
        person=person,
        expires_on=EXPIRY,
        document_type=DocumentTypeFactory(name="Work permit", expires=True),
    )


def _run(*args):
    out = StringIO()
    call_command("send_expiry_alerts", *args, stdout=out)
    return out.getvalue()


def test_a_dry_run_sends_nothing_and_records_nothing():
    """So somebody can see what a threshold change would do before it does it."""
    _setup()

    output = _run("--today", "2026-11-01", "--dry-run")

    assert "would warn" in output
    assert "Nothing was sent and nothing recorded" in output
    assert mail.outbox == []
    assert ExpiryAlert.objects.count() == 0


def test_it_says_what_it_warned_about():
    _setup()

    output = _run("--today", "2026-11-01")

    assert "Work permit for Ada Example" in output
    assert "31 Dec 2026" in output
    assert "60-day threshold" in output
    assert len(mail.outbox) == 1


def test_it_names_the_thresholds_it_is_working_to():
    _setup()

    assert "thresholds: 60, 30, 7 days" in _run("--today", "2026-11-01")


def test_running_it_again_says_it_sent_nothing():
    _setup()
    _run("--today", "2026-11-01")

    output = _run("--today", "2026-11-01")

    assert "0 sent" in output
    assert len(mail.outbox) == 1


def test_it_says_when_there_is_nobody_to_tell():
    """Silently doing nothing because the HR group is empty is the kind of
    failure that is discovered the day somebody needed the warning."""
    person = PersonFactory()
    EmploymentFactory(person=person, end_date=None)
    DocumentFactory(person=person, expires_on=EXPIRY, document_type=DocumentTypeFactory(expires=True))

    output = _run("--today", "2026-11-01")

    assert "had nobody to send to" in output
    assert "Is anybody in the HR role?" in output


def test_with_nothing_due_it_still_says_what_it_looked_at():
    _setup()

    output = _run("--today", "2026-01-01")

    assert "1 documents with an expiry date" in output
    assert "0 sent" in output


def test_it_reports_a_send_that_failed(monkeypatch):
    from peopleos.apps.documents import alerts

    _setup()

    def explode(*args, **kwargs):
        raise OSError("the mail server is not answering")

    monkeypatch.setattr(alerts, "send_mail", explode)
    output = _run("--today", "2026-11-01")

    assert "could not be sent" in output
    assert "run again" in output
    assert ExpiryAlert.objects.count() == 0


def test_without_a_date_it_uses_today_in_lagos():
    """The ordinary case: a scheduler calls it with no arguments at all.

    Deliberately asserts nothing date-dependent — the register is empty, so the
    answer is the same on every day this ever runs. A test that asserted a
    warning had fired would pass today and fail in sixty days.
    """
    output = _run()

    assert "0 documents with an expiry date" in output
    assert mail.outbox == []
