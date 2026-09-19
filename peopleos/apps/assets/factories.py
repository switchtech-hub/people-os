"""Test factories for the asset register. Never real staff data."""

import datetime as dt

import factory
import factory.django

from peopleos.apps.assets.choices import AssetCategory, Condition
from peopleos.apps.assets.models import Asset, AssetIssue


class AssetFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Asset

    entity = factory.SubFactory("peopleos.apps.core.factories.EntityFactory")
    category = AssetCategory.LAPTOP
    description = factory.Sequence(lambda n: f"Laptop {n}")
    identifier = factory.Sequence(lambda n: f"TAG-{n:05d}")
    condition_when_registered = Condition.GOOD


class AssetIssueFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = AssetIssue

    asset = factory.SubFactory(AssetFactory)
    person = factory.SubFactory("peopleos.apps.people.factories.PersonFactory")
    issued_on = dt.date(2026, 3, 2)
    condition_at_issue = Condition.GOOD
