"""The accrual command: what it prints, and what it refuses to do by accident."""

import datetime as dt
from decimal import Decimal
from io import StringIO

from django.core.management import call_command

import pytest

from peopleos.apps.leave.choices import AccrualMethod, ProrationRounding
from peopleos.apps.leave.factories import LeaveTypeFactory
from peopleos.apps.leave.models import LeaveLedgerEntry
from peopleos.apps.people.factories import EmploymentFactory, PersonFactory

pytestmark = pytest.mark.django_db

JANUARY = dt.date(2026, 1, 1)


def _run(*args):
    out = StringIO()
    call_command("accrue_leave", *args, stdout=out)
    return out.getvalue()


def _setup():
    person = PersonFactory(legal_name="Ada Example")
    EmploymentFactory(person=person, start_date=JANUARY, end_date=None)
    LeaveTypeFactory(
        name="Annual leave",
        entitlement_days=Decimal("24.0"),
        accrual_method=AccrualMethod.MONTHLY,
        proration_rounding=ProrationRounding.NEAREST,
    )
    return person


def test_with_no_accruing_type_it_says_so_rather_than_doing_nothing_quietly():
    """The state the system actually ships in: LeaveType is empty until Phibi
    confirms the list. Silence here would look identical to a working system
    with nothing owed."""
    output = _run("--today", "2026-03-31")

    assert "No leave type accrues yet" in output
    assert "/admin/leave/leavetype/" in output
    assert LeaveLedgerEntry.objects.count() == 0


def test_it_says_what_it_posted():
    _setup()

    output = _run("--today", "2026-03-31")

    assert "Annual leave for Ada Example" in output
    assert "3 entries posted" in output


def test_a_dry_run_posts_nothing():
    _setup()

    output = _run("--today", "2026-03-31", "--dry-run")

    assert "would post" in output
    assert "Nothing was written" in output
    assert LeaveLedgerEntry.objects.count() == 0


def test_running_it_again_posts_nothing_and_says_so():
    _setup()
    _run("--today", "2026-03-31")

    output = _run("--today", "2026-03-31")

    assert "0 entries posted" in output
    assert "3 were already there" in output


def test_without_a_date_it_uses_today():
    """Deliberately asserts nothing date-dependent - there is no accruing leave
    type, so the answer is the same whichever day this ever runs."""
    assert "Leave accrual to" in _run()


def test_a_long_list_is_truncated_rather_than_filling_the_screen():
    """Twenty-six people times three months is seventy-eight lines nobody
    reads. The count is the useful part."""
    LeaveTypeFactory(
        name="Annual leave",
        entitlement_days=Decimal("24.0"),
        accrual_method=AccrualMethod.MONTHLY,
        proration_rounding=ProrationRounding.NEAREST,
    )
    for _ in range(8):
        EmploymentFactory(person=PersonFactory(), start_date=JANUARY, end_date=None)

    output = _run("--today", "2026-03-31")

    assert "... and" in output
    assert "more" in output
