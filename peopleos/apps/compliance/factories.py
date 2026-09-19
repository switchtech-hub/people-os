"""Test factories for compliance. Never real staff data."""

import datetime as dt

import factory
import factory.django

from peopleos.apps.compliance.models import Policy, PolicyVersion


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
