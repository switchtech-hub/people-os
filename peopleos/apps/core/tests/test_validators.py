"""The rule Employment.employer will hang off from Step 2.2."""

import uuid

from django.core.exceptions import ValidationError

import pytest

from peopleos.apps.core.factories import EntityFactory, LegalEmployerFactory
from peopleos.apps.core.models import Entity
from peopleos.apps.core.validators import validate_legal_employer

pytestmark = pytest.mark.django_db


def test_a_legal_employer_is_accepted():
    validate_legal_employer(LegalEmployerFactory().pk)  # no exception


def test_the_group_is_refused():
    """Nobody is employed by Greenswitch Group - it employs no one."""
    group = Entity.objects.get(code="GRP")
    with pytest.raises(ValidationError) as exc:
        validate_legal_employer(group.pk)
    assert exc.value.code == "not_a_legal_employer"
    assert "Greenswitch Group" in str(exc.value)


def test_any_non_employer_is_refused():
    with pytest.raises(ValidationError) as exc:
        validate_legal_employer(EntityFactory(is_legal_employer=False).pk)
    assert exc.value.code == "not_a_legal_employer"


def test_an_unknown_entity_is_refused():
    with pytest.raises(ValidationError) as exc:
        validate_legal_employer(uuid.uuid4())
    assert exc.value.code == "missing_entity"
