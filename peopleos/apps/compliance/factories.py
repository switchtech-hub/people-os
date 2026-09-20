"""Test factories for compliance. Never real staff data."""

import datetime as dt

import factory
import factory.django

from peopleos.apps.compliance.choices import BreachCategory, Cadence, DeadlineRule, RecordType
from peopleos.apps.compliance.models import (
    Breach,
    ObligationInstance,
    Policy,
    PolicyVersion,
    RetentionRule,
    StatutoryObligation,
    SubjectAccessRequest,
)


class PolicyFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Policy
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Policy {n}")
    is_active = True


class PolicyVersionFactory(factory.django.DjangoModelFactory):
    """Builds a version directly. Tests about publishing should go through
    ``services.publish_version`` instead, which is the only path that closes the
    version it replaces."""

    class Meta:
        model = PolicyVersion

    policy = factory.SubFactory(PolicyFactory)
    label = factory.Sequence(lambda n: f"1.{n}")
    file = factory.django.FileField(filename="policy.pdf", data=b"%PDF-1.4\n")
    original_filename = "policy.pdf"
    content_type = "application/pdf"
    size_bytes = 10
    checksum = "0" * 64
    effective_from = dt.date(2026, 1, 1)


def _last_day_of_month(day: dt.date) -> dt.date:
    following = day.replace(day=28) + dt.timedelta(days=4)
    return following.replace(day=1) - dt.timedelta(days=1)


class StatutoryObligationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = StatutoryObligation
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Filing {n}")
    authority = "Some authority"
    cadence = Cadence.MONTHLY
    rule = DeadlineRule.DAY_OF_NEXT_MONTH
    rule_value = 10
    is_active = True


class ObligationInstanceFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = ObligationInstance

    obligation = factory.SubFactory(StatutoryObligationFactory)
    entity = factory.SubFactory("peopleos.apps.core.factories.EntityFactory", is_legal_employer=True)
    period_start = dt.date(2026, 8, 1)
    # Derived, so that overriding the start alone cannot produce a period that
    # ends before it begins - which the check constraint rightly refuses.
    period_end = factory.LazyAttribute(lambda o: _last_day_of_month(o.period_start))
    due_on = factory.LazyAttribute(lambda o: _last_day_of_month(o.period_start) + dt.timedelta(days=10))


class RetentionRuleFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = RetentionRule
        django_get_or_create = ("record_type",)

    record_type = RecordType.LEAVE


class SubjectAccessRequestFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = SubjectAccessRequest

    person = factory.SubFactory("peopleos.apps.people.factories.PersonFactory")
    requested_on = dt.date(2026, 8, 3)
    due_on = factory.LazyAttribute(lambda o: o.requested_on + dt.timedelta(days=30))


class BreachFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Breach

    reference = factory.Sequence(lambda n: f"BR-2026-{n:03d}")
    discovered_at = factory.LazyFunction(lambda: dt.datetime(2026, 9, 1, 9, 0, tzinfo=dt.UTC))
    notify_by = factory.LazyAttribute(lambda o: o.discovered_at + dt.timedelta(hours=72))
    what_happened = "A spreadsheet was emailed to the wrong address."
    categories = factory.List([BreachCategory.CONTACT])
