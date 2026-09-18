"""Filing a document, and replacing one without losing it."""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext_lazy as _

from peopleos.apps.documents.models import Document, checksum_of
from peopleos.apps.documents.validators import validate_upload


@transaction.atomic
def file_document(*, person, document_type, upload, uploaded_by, **fields) -> Document:
    """Put a file in the vault.

    Validation happens here rather than only in the form, because a form is one
    way in and a service is the only one everything shares. The content type and
    size stored are the ones this code worked out, never the ones the browser
    declared.
    """
    content_type = validate_upload(upload)

    return Document.objects.create(
        person=person,
        document_type=document_type,
        file=upload,
        original_filename=(upload.name or "")[:255],
        content_type=content_type,
        size_bytes=upload.size,
        checksum=checksum_of(upload),
        created_user=uploaded_by,
        **fields,
    )


@transaction.atomic
def supersede(*, old: Document, new: Document) -> Document:
    """Point an existing document at the one that replaces it.

    The old file stays exactly where it was, readable, with its own checksum and
    its own access history. That is the difference between a vault and a folder:
    "this is the current contract" and "this was the contract in March" are both
    answerable afterwards.
    """
    if old.pk == new.pk:
        raise ValidationError(_("A document cannot supersede itself."), code="self_supersede")
    if old.person_id != new.person_id:
        raise ValidationError(
            _("A document can only be superseded by another about the same person."),
            code="different_person",
        )
    if old.superseded_by_id is not None:
        raise ValidationError(
            _("That document has already been superseded."),
            code="already_superseded",
        )

    old.superseded_by = new
    old.save(update_fields=["superseded_by", "modified_date", "modified_user"])
    return old
