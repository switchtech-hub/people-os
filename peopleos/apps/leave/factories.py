"""Test factories for leave.

Never real staff data - ``scripts/guardrails.py`` scans for it, because anything
committed to a factory travels with every clone of this repository.
"""

from decimal import Decimal

import factory
import factory.django

from peopleos.apps.leave.choices import AccrualMethod, LedgerEntryKind, ProrationRounding
from peopleos.apps.leave.models import LeaveLedgerEntry, LeaveType, PublicHoliday


class LeaveTypeFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = LeaveType
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Leave type {n}")
    is_paid = True
    accrues = True
    accrual_method = AccrualMethod.MONTHLY
    proration_rounding = ProrationRounding.NEAREST
    is_annual_entitlement = False
    entitlement_days = Decimal("20.0")
    applies_to = factory.List([])
    requires_certificate = False
    allowed_before_probation_ends = False
    allows_half_days = True
    is_active = True


class AnnualLeaveFactory(LeaveTypeFactory):
    """The statutory annual leave, which carries the floor."""

    name = "Annual leave"
    is_annual_entitlement = True
    entitlement_days = Decimal("20.0")


class PublicHolidayFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = PublicHoliday

    date = factory.Sequence(lambda n: __import__("datetime").date(2026, 1, 1))
    name = factory.Sequence(lambda n: f"Holiday {n}")
    is_confirmed = True


class LeaveLedgerEntryFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = LeaveLedgerEntry

    person = factory.SubFactory("peopleos.apps.people.factories.PersonFactory")
    leave_type = factory.SubFactory(LeaveTypeFactory)
    days = Decimal("1.0")
    kind = LedgerEntryKind.CORRECTION
    effective_date = factory.LazyFunction(lambda: __import__("datetime").date(2026, 1, 1))
