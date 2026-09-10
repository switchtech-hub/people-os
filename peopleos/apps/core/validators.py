"""Validators for reference data."""

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


def validate_legal_employer(entity_id) -> None:
    """Reject an entity that does not employ people.

    Used by ``Employment.employer`` from Step 2.2. It lives here rather than in
    ``apps.people`` because the rule is a fact about entities, and because it
    must hold wherever an employer is chosen - forms, imports and the admin
    alike, not only the one place the field is declared.
    """
    from peopleos.apps.core.models import Entity

    entity = Entity.objects.filter(pk=entity_id).first()
    if entity is None:
        raise ValidationError(_("That entity does not exist."), code="missing_entity")
    if not entity.is_legal_employer:
        raise ValidationError(
            _("%(entity)s is not a legal employer, so nobody can be employed by it.") % {"entity": entity.name},
            code="not_a_legal_employer",
        )
