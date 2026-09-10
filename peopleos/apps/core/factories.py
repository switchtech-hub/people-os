"""Test factories for reference data."""

import factory
import factory.django

from peopleos.apps.core.choices import NigerianState
from peopleos.apps.core.models import Department, Entity, Location


class EntityFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Entity

    name = factory.Sequence(lambda n: f"Entity {n}")
    code = factory.Sequence(lambda n: f"E{n}")
    is_legal_employer = False
    is_active = True


class LegalEmployerFactory(EntityFactory):
    is_legal_employer = True
    paye_state = NigerianState.FCT


class DepartmentFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Department

    name = factory.Sequence(lambda n: f"Department {n}")


class LocationFactory(factory.django.DjangoModelFactory):
    class Meta:
        model = Location

    name = factory.Sequence(lambda n: f"Location {n}")
    state = NigerianState.FCT
