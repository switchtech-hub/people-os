"""Reference data, and the rule that keeps employers honest."""

from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.core.choices import NigerianState
from peopleos.apps.core.factories import EntityFactory, LegalEmployerFactory
from peopleos.apps.core.models import Department, Entity, Location
from peopleos.lib.models import ImmutableFieldError

pytestmark = pytest.mark.django_db


class TestSeededEntities:
    """The four entities the group actually has, created by migration."""

    def test_four_entities_exist_on_a_fresh_database(self):
        assert Entity.objects.count() == 4

    def test_the_three_companies_are_legal_employers(self):
        assert sorted(Entity.objects.legal_employers().values_list("code", flat=True)) == [
            "CISD",
            "GX",
            "SW",
        ]

    def test_the_group_exists_and_is_not_an_employer(self):
        group = Entity.objects.get(code="GRP")
        assert group.name == "Greenswitch Group"
        assert group.is_legal_employer is False
        assert group not in Entity.objects.legal_employers()

    def test_every_employer_files_paye_with_a_state(self):
        for entity in Entity.objects.legal_employers():
            assert entity.paye_state == NigerianState.FCT

    def test_registration_numbers_are_blank_rather_than_invented(self):
        """Finance holds the real values. A placeholder would look like an answer."""
        for entity in Entity.objects.legal_employers():
            assert entity.employer_tin == ""
            assert entity.pension_employer_code == ""

    def test_the_seed_is_idempotent(self):
        """Re-running it must not duplicate or disturb anything.

        Migrations get re-run against restored databases and rebuilt
        environments; a seed that duplicates on a second pass is a slow-burning
        data problem rather than an immediate error.
        """
        import importlib

        from django.apps import apps as django_apps

        seed = importlib.import_module("peopleos.apps.core.migrations.0002_seed_reference_data").seed

        before = (Entity.objects.count(), Department.objects.count(), Location.objects.count())
        seed(django_apps, None)
        seed(django_apps, None)

        assert (Entity.objects.count(), Department.objects.count(), Location.objects.count()) == before

    def test_departments_and_a_location_are_seeded(self):
        assert Department.objects.count() >= 8
        assert Location.objects.filter(name="Na-aka Hub").exists()


class TestEmployerInvariant:
    def test_a_non_employer_may_not_hold_registration_details(self):
        entity = EntityFactory.build(is_legal_employer=False, employer_tin="12345678-0001")
        with pytest.raises(ValidationError) as exc:
            entity.full_clean()
        assert "employer_tin" in exc.value.error_dict

    def test_an_employer_may_hold_them(self):
        entity = LegalEmployerFactory.build(employer_tin="12345678-0001")
        entity.full_clean()  # no exception

    def test_flipping_the_flag_is_all_it_takes_to_change_who_employs(self):
        """The structural question was settled by changing seed data, not code."""
        entity = EntityFactory(is_legal_employer=False)
        assert entity not in Entity.objects.legal_employers()

        entity.is_legal_employer = True
        entity.save()

        assert entity in Entity.objects.legal_employers()


class TestEntityBasics:
    def test_the_code_cannot_be_changed_once_set(self):
        """It ends up in exports and filenames; renaming it would break the trail."""
        entity = EntityFactory(code="ABC")
        reloaded = Entity.objects.get(pk=entity.pk)
        reloaded.code = "XYZ"
        with pytest.raises(ImmutableFieldError):
            reloaded.save()

    def test_active_excludes_deactivated_entities(self):
        live, retired = EntityFactory(), EntityFactory(is_active=False)
        active = Entity.objects.active()
        assert live in active and retired not in active

    def test_a_non_employer_with_no_registration_details_validates(self):
        EntityFactory.build(is_legal_employer=False).full_clean()  # no exception

    def test_department_and_location_str_are_their_names(self):
        from peopleos.apps.core.factories import DepartmentFactory, LocationFactory

        assert str(DepartmentFactory(name="Internal Audit")) == "Internal Audit"
        assert str(LocationFactory(name="Na-aka Hub Annexe")) == "Na-aka Hub Annexe"

    def test_an_inactive_entity_is_not_a_legal_employer_for_new_work(self):
        entity = LegalEmployerFactory(is_active=False)
        assert entity not in Entity.objects.legal_employers()

    def test_str_is_the_name(self):
        assert str(EntityFactory(name="Example Holdings")) == "Example Holdings"

    def test_entity_names_are_unique(self):
        """Two entities called Switch would make every report ambiguous."""
        from django.db import IntegrityError

        with pytest.raises(IntegrityError):
            EntityFactory(name="Switch")
